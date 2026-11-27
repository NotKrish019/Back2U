# Keeps the Back2U stack running on Windows: backend API (8000), ML service (8001), frontend (3000).
# Every 15 s it health-checks each service and (re)starts any that are down.
#
# Start (runs hidden, independent of any terminal):
#   powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File scripts\windows\keep_services_alive.ps1
# Stop the watchdog:   create the file  logs\STOP   (services it started keep running; close them separately)
# Leave one service off: create  logs\DISABLE_ml  (or DISABLE_api / DISABLE_web); delete it to resume
# Logs:                logs\watchdog.log, logs\api.log, logs\ml.log, logs\web.log

$ErrorActionPreference = "Continue"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$logs = Join-Path $root "logs"
New-Item -ItemType Directory -Force $logs | Out-Null
$stopFile = Join-Path $logs "STOP"
if (Test-Path $stopFile) { Remove-Item $stopFile -Force }

# Only one watchdog at a time.
$mutex = New-Object System.Threading.Mutex($false, "Global\Back2UServiceWatchdog")
if (-not $mutex.WaitOne(0)) { exit 0 }

$python = Join-Path $root ".venv\Scripts\python.exe"
$services = @(
  @{ Name = "api"; Url = "http://127.0.0.1:8000/docs";       Grace = 60;
     File = $python; Args = "-m uvicorn src.api.main:app --host 127.0.0.1 --port 8000"; Dir = "$root" },
  @{ Name = "ml";  Url = "http://127.0.0.1:8001/api/health"; Grace = 240;   # model loading takes a while
     File = $python; Args = "-m uvicorn src.app.main:app --host 127.0.0.1 --port 8001"; Dir = "$root" },
  @{ Name = "web"; Url = "http://127.0.0.1:3000/";           Grace = 120;
     File = "cmd.exe"; Args = "/c npm run dev"; Dir = (Join-Path $root "frontend") }
)
$startedAt = @{}

function Write-Log($msg) { Add-Content -Path (Join-Path $logs "watchdog.log") -Value "$(Get-Date -Format s)  $msg" }

function Test-Up($url) {
  try { $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10; return $r.StatusCode -lt 500 } catch { return $false }
}

Write-Log "watchdog started (pid $PID)"
while (-not (Test-Path $stopFile)) {
  foreach ($s in $services) {
    if (Test-Path (Join-Path $logs "DISABLE_$($s.Name)")) { continue }  # deliberately switched off
    if (Test-Up $s.Url) { continue }
    $since = $startedAt[$s.Name]
    if ($since -and ((Get-Date) - $since).TotalSeconds -lt $s.Grace) { continue }  # still booting
    Write-Log "$($s.Name) not responding at $($s.Url); starting it"
    $log = Join-Path $logs "$($s.Name).log"
    Start-Process -FilePath $s.File -ArgumentList $s.Args -WorkingDirectory $s.Dir -WindowStyle Hidden `
      -RedirectStandardOutput $log -RedirectStandardError "$log.err" | Out-Null
    $startedAt[$s.Name] = Get-Date
  }
  Start-Sleep -Seconds 15
}
Write-Log "watchdog stopped (logs\STOP found)"
$mutex.ReleaseMutex()
