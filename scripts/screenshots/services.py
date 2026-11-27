"""Start / stop / check the three demo services the screenshots need.

    python scripts/screenshots/services.py start    # ML :8001, API :8000 (demo DB), web :3000
    python scripts/screenshots/services.py status
    python scripts/screenshots/services.py stop

Output goes to logs/screenshots/{ml,api,web}.log; Fig 3.4 is drawn from those logs.
Uses demo_screenshots.db and data/gallery_demo only - your real app.db is never touched.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time

from common import API, ML, ROOT, WEB, log, up

LOGS = ROOT / "logs" / "screenshots"
STATE = LOGS / "services.json"
NPM = "npm.cmd" if os.name == "nt" else "npm"

SERVICES = {
    "ml": dict(port=8001, url=f"{ML}/docs", cwd=ROOT,
               env={"ML_GALLERY_DIR": "data/gallery_demo"},
               cmd=[sys.executable, "-m", "uvicorn", "src.app.main:app", "--host", "127.0.0.1", "--port", "8001"],
               shown='$env:ML_GALLERY_DIR = "data\\gallery_demo"; python -m uvicorn src.app.main:app --host 127.0.0.1 --port 8001'),
    "api": dict(port=8000, url=f"{API}/docs", cwd=ROOT,
                env={"DATABASE_URL": "sqlite:///./demo_screenshots.db"},
                cmd=[sys.executable, "-m", "uvicorn", "src.api.main:app", "--host", "127.0.0.1", "--port", "8000"],
                shown='$env:DATABASE_URL = "sqlite:///./demo_screenshots.db"; python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000'),
    "web": dict(port=3000, url=WEB, cwd=ROOT / "frontend", env={},
                cmd=[NPM, "run", "dev"], shown="cd frontend; npm run dev"),
}


def status() -> dict:
    return {k: up(s["url"], 3) for k, s in SERVICES.items()}


def start(wait=True) -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    running = status()
    for name in ("ml", "api", "web"):  # ML first: it takes longest to load models
        s = SERVICES[name]
        if running[name]:
            log(f"{name}: already running on :{s['port']} (not restarted; Fig 3.4 needs it started from here)")
            continue
        logf = open(LOGS / f"{name}.log", "w", encoding="utf-8")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1", **s["env"]}
        flags = 0x00000200 if os.name == "nt" else 0  # NEW_PROCESS_GROUP
        p = subprocess.Popen(s["cmd"], cwd=s["cwd"], env=env, stdout=logf, stderr=subprocess.STDOUT, creationflags=flags)
        state[name] = {"pid": p.pid, "shown": s["shown"]}
        log(f"{name}: started (pid {p.pid}) -> logs/screenshots/{name}.log")
    STATE.write_text(json.dumps(state, indent=2))
    if not wait:
        return
    end = time.time() + 600
    while time.time() < end:
        st = status()
        if all(st.values()):
            log("all three services are up")
            # first page compile in `next dev` is slow; warm the pages the passes use
            for path in ("/", "/login", "/staff/login", "/report/found", "/search", "/browse", "/map", "/reports"):
                try:
                    import urllib.request
                    urllib.request.urlopen(WEB + path, timeout=180)
                except Exception:
                    pass
            log("pages pre-compiled")
            return
        time.sleep(3)
    raise SystemExit(f"Services did not come up in time: {status()} (see logs/screenshots/*.log)")


def stop() -> None:
    for name, s in SERVICES.items():
        if os.name == "nt":
            out = subprocess.run(["powershell", "-NoProfile", "-Command",
                                  f"(Get-NetTCPConnection -LocalPort {s['port']} -State Listen -ErrorAction SilentlyContinue).OwningProcess"],
                                 capture_output=True, text=True).stdout.split()
            for pid in set(out):
                subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True)
                log(f"{name}: stopped pid {pid}")
    if STATE.exists():
        STATE.unlink()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "start":
        start()
    elif cmd == "stop":
        stop()
    else:
        for k, v in status().items():
            print(f"{k:4} {'up' if v else 'down'}")
