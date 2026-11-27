"""Shared helpers for the report-screenshot scripts.

* Chrome is driven over the DevTools protocol (no Playwright/Selenium needed): one persistent
  profile per person in ``scripts/screenshots/.profiles/<name>`` so each person stays signed in.
* Terminal, code and database figures are drawn with Pillow from REAL command output / files /
  database rows, styled like VS Code (Light Modern) so they sit well in the report.
* Every capture is written to ``report_screenshots/<file>`` and logged to ``_results.json``.

Account addresses are read from the git-ignored ``data/uploads/.demo_accounts.json``; they are
never hard-coded here. The staff password is only typed into the password field, never logged.
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = ROOT / "report_screenshots"
INPUTS = ROOT / "screenshot_inputs"
PROFILES = HERE / ".profiles"
RESULTS = OUT / "_results.json"
DEMO_DB = ROOT / "demo_screenshots.db"
ACCOUNTS_FILE = ROOT / "data" / "uploads" / ".demo_accounts.json"

WEB = "http://localhost:3000"
API = "http://127.0.0.1:8000"
ML = "http://127.0.0.1:8001"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
]
PORTS = {"anon": 9301, "staff": 9302, "finder": 9303, "owner": 9304, "api": 9305}

DESKTOP = dict(width=1920, height=1080, deviceScaleFactor=1, mobile=False)
MOBILE = dict(width=390, height=844, deviceScaleFactor=3, mobile=True)  # iPhone 12 Pro
MOBILE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
             "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

OUT.mkdir(exist_ok=True)
PROFILES.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- logging
def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def record(fig: str, file: str | None, ok: bool, note: str = "") -> None:
    data = {}
    if RESULTS.exists():
        try:
            data = json.loads(RESULTS.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data[fig] = {"file": file, "ok": ok, "note": note, "at": dt.datetime.now().isoformat(timespec="seconds")}
    RESULTS.write_text(json.dumps(data, indent=2), encoding="utf-8")
    log(("OK   " if ok else "FAIL ") + f"Fig {fig}" + (f" -> {file}" if file else "") + (f"  ({note})" if note else ""))


def figure(fig: str, file: str):
    """Decorator: run one figure, record success/failure, never stop the whole pass."""
    def wrap(fn):
        def run(*a, **kw):
            log(f"--- Fig {fig}: {file}")
            try:
                note = fn(*a, **kw)
                record(fig, file, True, note or "")
                return True
            except SystemExit:
                raise
            except Exception as e:  # keep going with the next figure
                record(fig, file, False, f"{type(e).__name__}: {e}")
                return False
        run.fig, run.file = fig, file
        return run
    return wrap


def only_selected(funcs, argv=None):
    """`python pass_x.py 5.3 5.5` runs just those figures; no args runs all of them."""
    want = {a for a in (argv if argv is not None else sys.argv[1:]) if not a.startswith("-")}
    return [f for f in funcs if not want or f.fig in want]


# --------------------------------------------------------------------------- accounts
def accounts() -> dict:
    if not ACCOUNTS_FILE.exists():
        raise SystemExit(f"Missing {ACCOUNTS_FILE.relative_to(ROOT)} (holds the demo account addresses).")
    return json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))


def expected_email(who: str) -> str:
    return accounts()[who]["email"].lower()


def staff_credentials() -> tuple[str, str]:
    d = accounts()["staff"]
    return d["email"], d["password"]


# --------------------------------------------------------------------------- services
def up(url: str, timeout: float = 2.0) -> bool:
    try:
        urllib.request.urlopen(url, timeout=timeout)
        return True
    except urllib.error.HTTPError:
        return True  # it answered
    except Exception:
        return False


def require_services(web=True, api=True, ml=True) -> None:
    missing = [n for n, u, need in (("frontend :3000", WEB, web), ("API :8000", f"{API}/docs", api),
                                     ("ML :8001", f"{ML}/docs", ml)) if need and not up(u, 5)]
    if missing:
        raise SystemExit("Not running: " + ", ".join(missing) +
                         "\nStart them first:  python scripts/screenshots/services.py start")


def http_json(method: str, url: str, body=None, timeout=120, headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


# --------------------------------------------------------------------------- chrome
def chrome_exe() -> str:
    for c in CHROME_CANDIDATES:
        if os.path.exists(c):
            return c
    raise SystemExit("Google Chrome not found.")


def _alive(port: int) -> bool:
    return up(f"http://127.0.0.1:{port}/json/version", 1)


def launch(name: str, headless: bool = True, url: str = "about:blank") -> int:
    port = PORTS[name]
    if _alive(port):
        return port
    args = [chrome_exe(), f"--remote-debugging-port={port}", f"--user-data-dir={PROFILES / name}",
            "--no-first-run", "--no-default-browser-check", "--disable-features=Translate,PasswordLeakDetection",
            "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
            "--disable-renderer-backgrounding", "--enable-unsafe-swiftshader", "--use-angle=swiftshader",
            "--enable-webgl", "--ignore-gpu-blocklist", "--force-color-profile=srgb", "--lang=en-GB",
            "--hide-scrollbars", "--window-size=1500,950"]
    if headless:
        args.append("--headless=new")
    flags = (0x00000008 | 0x00000200) if os.name == "nt" else 0  # DETACHED | NEW_PROCESS_GROUP
    subprocess.Popen(args + [url], creationflags=flags, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(80):
        if _alive(port):
            return port
        time.sleep(0.25)
    raise RuntimeError(f"Chrome ({name}) did not start")


def close(name: str) -> None:
    port = PORTS[name]
    if not _alive(port):
        return
    try:
        Tab(name).send("Browser.close", timeout=5)
    except Exception:
        pass
    for _ in range(40):
        if not _alive(port):
            return
        time.sleep(0.25)


class Tab:
    """One page of a running Chrome, controlled over CDP."""

    def __init__(self, name: str, set_viewport: bool = True):
        from websockets.sync.client import connect
        port = PORTS[name]
        pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
        page = next((p for p in pages if p["type"] == "page" and not p["url"].startswith("devtools")), None)
        if page is None:
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/json/new?about:blank", method="PUT"))
            pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{port}/json"))
            page = next(p for p in pages if p["type"] == "page")
        self.ws = connect(page["webSocketDebuggerUrl"], max_size=300 * 1024 * 1024, open_timeout=15,
                          ping_interval=None, max_queue=None)
        self.i = 0
        self.events: list[dict] = []
        for d in ("Page", "Runtime", "DOM"):
            self.send(f"{d}.enable")
        self.send("Network.enable", {"maxTotalBufferSize": 200 * 1024 * 1024, "maxResourceBufferSize": 60 * 1024 * 1024})
        if set_viewport:
            self.viewport()

    # -- protocol
    def _keep(self, msg):
        if "method" in msg and msg["method"].startswith("Network.response"):
            self.events.append(msg)
            if len(self.events) > 4000:
                del self.events[:2000]

    def send(self, method, params=None, timeout=120):
        self.i += 1
        my = self.i
        self.ws.send(json.dumps({"id": my, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(self.ws.recv(timeout=max(0.1, end - time.time())))
            if msg.get("id") == my:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})
            self._keep(msg)
        raise TimeoutError(method)

    def pause(self, seconds: float) -> None:
        """Sleep while draining protocol events, so the socket never backs up."""
        end = time.time() + seconds
        while time.time() < end:
            try:
                self._keep(json.loads(self.ws.recv(timeout=min(0.5, max(0.05, end - time.time())))))
            except TimeoutError:
                pass

    def js(self, expr: str, await_promise=True):
        r = self.send("Runtime.evaluate", {"expression": expr, "awaitPromise": await_promise, "returnByValue": True})
        if "exceptionDetails" in r:
            ex = r["exceptionDetails"]
            raise RuntimeError(ex.get("exception", {}).get("description") or ex.get("text"))
        return r.get("result", {}).get("value")

    def wait(self, cond: str, timeout=30, every=0.4, what: str | None = None):
        end = time.time() + timeout
        # DOM nodes come back as {} (falsy in Python) - turn them into true
        expr = f"(() => {{ const v = ({cond}); return (v && typeof v === 'object' && v.nodeType) ? true : v; }})()"
        while time.time() < end:
            try:
                v = self.js(expr)
                if v:
                    return v
            except Exception:
                pass
            self.pause(every)
        raise TimeoutError(what or cond)

    def wait_text(self, text: str, timeout=60):
        return self.wait(f"document.body && document.body.innerText.includes({json.dumps(text)})", timeout,
                         what=f"text {text!r} never appeared")

    def wait_any(self, texts: list[str], timeout=120) -> str:
        arr = json.dumps(texts)
        return self.wait(f"(() => {{ const b = document.body ? document.body.innerText : ''; "
                         f"return {arr}.find(t => b.includes(t)) || null; }})()", timeout,
                         what=f"none of {texts} appeared")

    # -- page
    def viewport(self, mobile=False):
        if mobile:
            self.send("Emulation.setDeviceMetricsOverride", MOBILE)
            self.send("Emulation.setUserAgentOverride", {"userAgent": MOBILE_UA})
            self.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})
        else:
            self.send("Emulation.setDeviceMetricsOverride", DESKTOP)
            self.send("Emulation.setUserAgentOverride", {"userAgent": ""})
            self.send("Emulation.setTouchEmulationEnabled", {"enabled": False})
        self.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "light"}]})

    def go(self, url: str, settle=2.5, wait_for: str | None = None, timeout=120):
        if not url.startswith("http"):
            url = WEB + url
        self.send("Page.bringToFront")
        self.send("Page.navigate", {"url": url})
        self.wait("document.readyState !== 'loading' && location.href !== 'about:blank'", timeout)
        if wait_for:
            self.wait_text(wait_for, timeout)
        self.pause(settle)

    def throttle(self, slow: bool):
        if slow:  # like DevTools "Slow 4G": keeps the loading screen up long enough to capture
            self.send("Network.emulateNetworkConditions", {"offline": False, "latency": 2000,
                      "downloadThroughput": 50 * 1024, "uploadThroughput": 20 * 1024})
        else:
            self.send("Network.emulateNetworkConditions", {"offline": False, "latency": 0,
                      "downloadThroughput": -1, "uploadThroughput": -1})

    def scroll_to(self, selector_or_text: str, block="start", offset=0):
        self.js(f"""(() => {{
            const q = {json.dumps(selector_or_text)};
            let e = null; try {{ e = document.querySelector(q); }} catch (_) {{}}
            if (!e) e = [...document.querySelectorAll('h1,h2,h3,h4,p,span,button,label,div')]
                         .find(x => x.childElementCount < 4 && x.innerText && x.innerText.trim().startsWith(q));
            if (!e) return false;
            e.scrollIntoView({{block: {json.dumps(block)}}}); window.scrollBy(0, {offset}); return true; }})()""")
        self.pause(0.8)

    def element_clip(self, js_element: str, pad=16, max_h=1800) -> dict:
        """Page-coordinate rectangle around an element (for shot(clip=...))."""
        r = self.js(f"(() => {{ const e = {js_element}; if (!e) return null; const b = e.getBoundingClientRect();"
                    f" return {{x: b.left + scrollX, y: b.top + scrollY, w: b.width, h: b.height}}; }})()")
        if not r:
            raise RuntimeError("element to capture not found")
        return {"x": max(0, r["x"] - pad), "y": max(0, r["y"] - pad), "width": r["w"] + 2 * pad,
                "height": min(r["h"] + 2 * pad, max_h)}

    def top(self):
        self.js("window.scrollTo(0, 0)")
        self.pause(0.5)

    def shot(self, file: str, full=False, clip: dict | None = None, max_h=7000) -> Path:
        self.send("Page.bringToFront")
        params = {"format": "png", "captureBeyondViewport": bool(full or clip)}
        if full:
            m = self.send("Page.getLayoutMetrics")
            css = m["cssContentSize"]
            params["clip"] = {"x": 0, "y": 0, "width": css["width"], "height": min(css["height"], max_h), "scale": 1}
        elif clip:
            params["clip"] = {**clip, "scale": 1}
        data = self.send("Page.captureScreenshot", params, timeout=180)["data"]
        path = OUT / file
        path.write_bytes(base64.b64decode(data))
        return path

    # -- interaction
    def click(self, selector: str):
        ok = self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return false;"
                     f" e.scrollIntoView({{block:'center'}}); e.click(); return true; }})()")
        if not ok:
            raise RuntimeError(f"nothing matches {selector!r}")
        self.pause(0.4)

    def click_text(self, text: str, tag="button, a, [role=tab], [role=button], label", exact=False):
        ok = self.js(f"""(() => {{
            const want = {json.dumps(text)}.toLowerCase();
            const els = [...document.querySelectorAll({json.dumps(tag)})].filter(e => e.getClientRects().length);
            const t = e => (e.innerText || e.value || '').trim().toLowerCase().replace(/\\s+/g, ' ');
            let e = els.find(e => t(e) === want);
            if (!e && !{str(exact).lower()}) e = els.filter(e => t(e).includes(want)).sort((a,b) => t(a).length - t(b).length)[0];
            if (!e) return false; e.scrollIntoView({{block:'center'}}); e.click(); return true; }})()""")
        if not ok:
            raise RuntimeError(f"no clickable element with text {text!r}")
        self.pause(0.5)

    def type(self, selector: str, text: str, clear=True):
        """Focus a field and type with real input events (works with React-controlled inputs)."""
        ok = self.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return false;"
                     f" e.scrollIntoView({{block:'center'}}); e.focus(); if ({str(clear).lower()} && e.select) e.select(); return true; }})()")
        if not ok:
            raise RuntimeError(f"no field {selector!r}")
        if clear:
            for t in ("keyDown", "keyUp"):
                self.send("Input.dispatchKeyEvent", {"type": t, "key": "Delete", "code": "Delete", "windowsVirtualKeyCode": 46})
        self.send("Input.insertText", {"text": text})
        self.pause(0.2)

    def upload(self, selector: str, path: Path):
        doc = self.send("DOM.getDocument", {"depth": -1, "pierce": True})
        node = self.send("DOM.querySelector", {"nodeId": doc["root"]["nodeId"], "selector": selector})
        if not node.get("nodeId"):
            raise RuntimeError(f"no file input {selector!r}")
        self.send("DOM.setFileInputFiles", {"nodeId": node["nodeId"], "files": [str(Path(path).resolve())]})
        self.pause(2.0)

    def set_date(self, input_id: str, y: int, mo: int, d: int, h: int, mi: int):
        """react-datepicker uses a read-only input; call the component's own onChange like a click would."""
        ok = self.js(f"""(() => {{
            const el = document.getElementById({json.dumps(input_id)});
            if (!el) return 'no input #{input_id}';
            const key = Object.keys(el).find(k => k.startsWith('__reactFiber$'));
            let f = el[key];
            while (f) {{
                const p = f.memoizedProps;
                if (p && typeof p.onChange === 'function' && 'selected' in p && ('showTimeInput' in p || 'dateFormat' in p)) {{
                    p.onChange(new Date({y}, {mo - 1}, {d}, {h}, {mi}));
                    return true;
                }}
                f = f.return;
            }}
            return 'no datepicker around #{input_id}';
        }})()""")
        if ok is not True:
            raise RuntimeError(f"set_date: {ok}")
        self.pause(0.5)
        self.js("document.activeElement && document.activeElement.blur && document.activeElement.blur()")

    def text(self) -> str:
        return self.js("document.body.innerText") or ""

    def signed_in_email(self) -> str | None:
        """Email of the Firebase user stored in this profile (IndexedDB), or None."""
        return self.js("""new Promise(res => {
            try {
              const r = indexedDB.open('firebaseLocalStorageDb');
              r.onerror = () => res(null);
              r.onsuccess = () => {
                const db = r.result;
                if (!db.objectStoreNames.contains('firebaseLocalStorage')) { res(null); return; }
                const q = db.transaction('firebaseLocalStorage').objectStore('firebaseLocalStorage').getAll();
                q.onsuccess = () => { const u = (q.result || []).map(x => x.value).find(v => v && v.email); res(u ? u.email : null); };
                q.onerror = () => res(null);
              };
            } catch (e) { res(null); }
        })""")

    def ensure_signed_in(self, who: str):
        """Stop early (with the fix) if this profile isn't signed in as the right person."""
        self.go("/", settle=1.0)
        email = (self.signed_in_email() or "").lower()
        if email != expected_email(who):
            raise SystemExit(f"The '{who}' browser profile is not signed in as the {who} account "
                             f"({'nobody' if not email else 'a different account'}).\n"
                             f"Run:  python scripts/screenshots/signin.py {who}")

    def response_bodies(self, url_part: str) -> list[dict]:
        """JSON bodies of finished responses whose URL contains `url_part` (oldest first)."""
        out = []
        ids = [e["params"]["requestId"] for e in self.events
               if e.get("method") == "Network.responseReceived" and url_part in e["params"]["response"]["url"]
               and e["params"]["response"].get("status") == 200]
        for rid in ids:
            try:
                b = self.send("Network.getResponseBody", {"requestId": rid})
                body = base64.b64decode(b["body"]).decode() if b.get("base64Encoded") else b["body"]
                out.append(json.loads(body))
            except Exception:
                pass
        return out


# --------------------------------------------------------------------------- drawing
# VS Code "Light Modern"-like palette
C = dict(bg="#FFFFFF", chrome="#F8F8F8", border="#E5E5E5", text="#3B3B3B", mute="#8B8B8B", tab="#FFFFFF",
         accent="#005FB8", green="#1F7A3E", red="#C72E0F", yellow="#8A6100", blue="#0451A5", purple="#AF00DB",
         lineno="#6E7681")
FONT_DIR = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def font(size=16, bold=False, ui=False):
    from PIL import ImageFont
    names = (["seguisb.ttf", "segoeuib.ttf"] if bold else ["segoeui.ttf"]) if ui else (["consolab.ttf"] if bold else ["consola.ttf"])
    for n in names + ["DejaVuSansMono.ttf"]:
        p = FONT_DIR / n
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


ANSI = re.compile(r"\x1b\[([0-9;]*)m")
ANSI_COL = {"31": C["red"], "91": C["red"], "32": C["green"], "92": C["green"], "33": C["yellow"], "93": C["yellow"],
            "34": C["blue"], "94": C["blue"], "35": C["purple"], "36": "#0E7C86", "96": "#0E7C86", "90": C["mute"]}


def _ansi_spans(line: str, default: str):
    spans, col, pos = [], default, 0
    for m in ANSI.finditer(line):
        if m.start() > pos:
            spans.append((line[pos:m.start()], col))
        for c in (m.group(1).split(";") if m.group(1) else ["0"]):
            if c in ("0", "39", ""):
                col = default
            elif c in ANSI_COL:
                col = ANSI_COL[c]
        pos = m.end()
    if pos < len(line):
        spans.append((line[pos:], col))
    return spans


def _auto_colour(s: str, col: str) -> str:
    if col != C["text"]:
        return col
    low = s.lower()
    if re.search(r"(\d+ passed|application startup complete|ready in|uvicorn running|\[auto-match\]|local:)", low):
        return C["green"]
    if re.search(r"(\d+ failed|\berror\b|traceback)", low):
        return C["red"]
    if re.search(r"(\d+ skipped|warning)", low):
        return C["yellow"]
    return col


def _window(img_w: int, img_h: int, title: str, tabs: list[str] | None = None):
    """Blank editor-style window with title bar and optional tab strip; returns (img, draw, content_top)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (img_w, img_h), C["bg"])
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img_w, 34], fill="#DDDDDD")
    if title:
        d.text((14, 8), title, font=font(14, ui=True), fill="#333333")
    y = 34
    if tabs:
        d.rectangle([0, y, img_w, y + 36], fill=C["chrome"])
        x = 0
        for i, t in enumerate(tabs):
            w = int(d.textlength(t, font=font(14, ui=True))) + 40
            d.rectangle([x, y, x + w, y + 36], fill=C["tab"] if i == 0 else C["chrome"], outline=C["border"])
            if i == 0:
                d.line([x, y, x + w, y], fill=C["accent"], width=2)
            d.text((x + 20, y + 9), t, font=font(14, ui=True), fill=C["text"] if i == 0 else C["mute"])
            x += w
        y += 36
    d.line([0, y, img_w, y], fill=C["border"])
    return img, d, y + 1


def _wrap_terminal(blocks, size, width, max_lines):
    lines: list[tuple[str, str]] = []
    for cmd, out in blocks:
        lines.append(("PS C:\\…\\LiveProject> " + cmd, "cmd"))
        body = [l.rstrip() for l in out.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        while body and not body[-1].strip():
            body.pop()
        if len(body) > max_lines:
            body = body[:12] + [f"… ({len(body) - max_lines + 13} lines omitted) …"] + body[-(max_lines - 13):]
        lines += [(l, "out") for l in body] + [("", "out")]
    cols = max(40, int((width - 48) / (size * 0.55)))
    wrapped = []
    for t, k in lines:
        plain = ANSI.sub("", t)
        if len(plain) <= cols:
            wrapped.append((t, k))
        else:
            parts = [plain[i:i + cols] for i in range(0, len(plain), cols)]
            wrapped += [(parts[0], k)] + [(x, "cmdc" if k == "cmd" else k) for x in parts[1:]]
    return wrapped


def _draw_terminal_lines(d, wrapped, x0, y, size):
    f, fb = font(size), font(size, bold=True)
    lh = int(size * 1.45)
    for t, k in wrapped:
        x = x0
        t = t.replace("✓", "√").replace("✔", "√")
        if k == "cmdc":
            d.text((x, y), t, font=fb, fill=C["text"])
        elif k == "cmd":
            prompt, _, rest = t.partition("> ")
            d.text((x, y), prompt + "> ", font=f, fill=C["accent"])
            x += d.textlength(prompt + "> ", font=f)
            d.text((x, y), rest, font=fb, fill=C["text"])
        else:
            for s, col in _ansi_spans(t, C["text"]):
                d.text((x, y), s, font=f, fill=_auto_colour(ANSI.sub("", t), col))
                x += d.textlength(s, font=f)
        y += lh
    return y


def render_terminal(file: str, blocks: list[tuple[str, str]], width=1600, size=17, max_lines=60) -> Path:
    """blocks = [(command, output), ...]  ->  a VS Code terminal-panel image of the real text."""
    wrapped = _wrap_terminal(blocks, size, width, max_lines)
    h = 34 + 36 + 36 + int(size * 1.45) * len(wrapped) + 24
    img, d, y = _window(width, h, "Visual Studio Code", ["TERMINAL", "PROBLEMS", "OUTPUT", "DEBUG CONSOLE"])
    _draw_terminal_lines(d, wrapped, 24, y + 18, size)
    path = OUT / file
    img.save(path)
    return path


def render_split_terminals(file: str, panes: list[tuple[str, str, str]], width=2400, size=15, max_lines=34) -> Path:
    """Side-by-side terminals. panes = [(tab_name, command, output), ...]"""
    from PIL import Image, ImageDraw
    pw = width // len(panes)
    wrapped = [_wrap_terminal([(cmd, out)], size, pw, max_lines) for _, cmd, out in panes]
    h = 34 + 36 + 30 + int(size * 1.45) * max(len(w) for w in wrapped) + 24
    img = Image.new("RGB", (width, h), C["bg"])
    for i, ((name, _, _), w) in enumerate(zip(panes, wrapped)):
        sub, d, y = _window(pw, h, "Visual Studio Code" if i == 0 else "", [f"{i + 1}: {name}"])
        _draw_terminal_lines(d, w, 18, y + 14, size)
        img.paste(sub, (i * pw, 0))
        if i:
            ImageDraw.Draw(img).line([i * pw, 34, i * pw, h], fill="#C8C8C8", width=2)
    path = OUT / file
    img.save(path)
    return path


def render_code(file: str, panes: list[tuple[str, str]], width=1800, size=17, max_lines=42) -> Path:
    """Side-by-side syntax-highlighted editors. panes = [(display_path, text), ...]."""
    from PIL import Image, ImageDraw
    from pygments import lex
    from pygments.lexers import BashLexer, TextLexer, get_lexer_for_filename
    from pygments.token import Token
    tok_col = {Token.Keyword: "#0000FF", Token.Name.Builtin: "#267F99", Token.Name.Function: "#795E26",
               Token.Name.Class: "#267F99", Token.String: "#A31515", Token.Number: "#098658",
               Token.Comment: "#008000", Token.Name.Tag: "#0451A5", Token.Name.Attribute: "#0451A5",
               Token.Literal: "#A31515", Token.Name.Variable: "#001080"}

    def colour(t):
        while t is not Token and t not in tok_col:
            t = t.parent
        return tok_col.get(t, C["text"])

    f = font(size)
    lh = int(size * 1.5)
    n = max(min(len(txt.splitlines()), max_lines) for _, txt in panes) + 1
    pw = width // len(panes)
    h = 34 + 36 + 24 + lh * n + 20
    img = Image.new("RGB", (width, h), C["bg"])
    for i, (name, txt) in enumerate(panes):
        sub, d, y0 = _window(pw, h, "Visual Studio Code" if i == 0 else "", [Path(name).name])
        d.text((pw - 16 - d.textlength(name, font=font(12, ui=True)), 34 + 11), name, font=font(12, ui=True), fill=C["mute"])
        if name.endswith(".example"):
            lexer = BashLexer()
        else:
            try:
                lexer = get_lexer_for_filename(name)
            except Exception:
                lexer = TextLexer()
        all_lines = txt.splitlines()
        y = y0 + 12
        for ln, line in enumerate(all_lines[:max_lines], 1):
            d.text((14, y), f"{ln:>3}", font=f, fill=C["lineno"])
            x = 70
            for ttype, val in lex(line, lexer):
                val = val.rstrip("\n")
                if val:
                    d.text((x, y), val, font=f, fill=colour(ttype))
                    x += d.textlength(val, font=f)
            y += lh
        if len(all_lines) > max_lines:
            d.text((70, y), f"… {len(all_lines) - max_lines} more lines", font=f, fill=C["mute"])
        img.paste(sub, (i * pw, 0))
        if i:
            ImageDraw.Draw(img).line([i * pw, 34, i * pw, h], fill=C["border"], width=2)
    path = OUT / file
    img.save(path)
    return path


def render_tree(file: str, root: Path, expand: set[str], hide: set[str], width=640, size=17) -> Path:
    """VS Code Explorer-style folder tree. `expand` = relative folder paths shown open."""
    from PIL import Image, ImageDraw
    f, fb = font(size, ui=True), font(size, bold=True, ui=True)
    lh = int(size * 1.6)
    rows: list[tuple[int, str, bool, bool]] = []

    def walk(p: Path, depth: int):
        kids = sorted(p.iterdir(), key=lambda q: (not q.is_dir(), q.name.lower()))
        for k in kids:
            if k.name in hide or k.name == "__pycache__" or (k.name.startswith(".") and k.name not in (".env.example", ".gitignore")):
                continue
            rel = k.relative_to(root).as_posix()
            is_open = k.is_dir() and rel in expand
            rows.append((depth, k.name, k.is_dir(), is_open))
            if is_open:
                walk(k, depth + 1)
    walk(root, 1)
    h = 34 + 40 + lh * (len(rows) + 1) + 20
    img = Image.new("RGB", (width, h), C["chrome"])
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width, 34], fill="#DDDDDD")
    d.text((14, 8), "Visual Studio Code", font=font(14, ui=True), fill="#333")
    d.text((20, 44), "EXPLORER", font=font(13, bold=True, ui=True), fill=C["text"])
    y = 34 + 40
    d.text((14, y), "v  " + root.name.upper(), font=fb, fill=C["text"])
    y += lh
    for depth, name, is_dir, is_open in rows:
        x = 14 + depth * 18
        if is_dir:
            d.text((x, y), "v" if is_open else ">", font=font(size - 2, bold=True), fill=C["mute"])
            d.text((x + 20, y), name, font=f, fill=C["text"])
        else:
            ext = Path(name).suffix.lower()
            col, tag = {".py": ("#3572A5", "py"), ".tsx": ("#0284C7", "tsx"), ".ts": ("#0284C7", "ts"),
                        ".json": ("#B7950B", "{}"), ".md": ("#6B7280", "md"), ".css": ("#7C3AED", "#"),
                        ".txt": ("#6B7280", "="), ".db": ("#6B7280", "db"), ".yml": ("#B91C1C", "!"),
                        ".yaml": ("#B91C1C", "!")}.get(ext, ("#9CA3AF", "."))
            d.text((x + 16, y + 2), tag, font=font(size - 5, bold=True), fill=col)
            d.text((x + 48, y), name, font=f, fill=C["text"])
        y += lh
    path = OUT / file
    img.save(path)
    return path


def render_table(file: str, title: str, headers: list[str], rows: list[list], subtitle="", size=16, max_col=40,
                 width_min=1200, sql: str | None = None) -> Path:
    """Grid of database rows, styled like a DB-browser result panel (optionally with the SQL above it)."""
    from PIL import Image, ImageDraw
    f, fb = font(size), font(size, bold=True)
    cells = [[("NULL" if v is None else str(v)) for v in r] for r in rows]
    cells = [[c if len(c) <= max_col else c[:max_col - 1] + "…" for c in r] for r in cells]
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    widths = [int(max([probe.textlength(h, font=fb)] + [probe.textlength(r[i], font=f) for r in cells])) + 28
              for i, h in enumerate(headers)]
    lh = int(size * 2.0)
    sql_lines = sql.strip("\n").splitlines() if sql else []
    sql_h = (int(size * 1.45) * len(sql_lines) + 40) if sql_lines else 0
    w = max(width_min, sum(widths) + 60)
    h = 34 + 70 + sql_h + lh * (len(cells) + 1) + 56
    img, d, y = _window(w, h, "DB Browser for SQLite - demo_screenshots.db (read only)")
    tf = font(18, bold=True, ui=True)
    d.text((24, y + 12), title, font=tf, fill=C["text"])
    if subtitle:
        d.text((24 + d.textlength(title, font=tf) + 16, y + 15), subtitle, font=font(14, ui=True), fill=C["mute"])
    y += 56
    if sql_lines:
        d.rectangle([30, y, w - 30, y + sql_h - 16], fill="#FBFBFB", outline=C["border"])
        from pygments import lex
        from pygments.lexers import SqlLexer
        from pygments.token import Token
        yy = y + 12
        for line in sql_lines:
            x = 46
            for tt, val in lex(line, SqlLexer()):
                val = val.rstrip("\n")
                col = "#0000FF" if tt in Token.Keyword else "#A31515" if tt in Token.String else "#098658" if tt in Token.Number else C["text"]
                d.text((x, yy), val, font=font(size - 1), fill=col)
                x += d.textlength(val, font=font(size - 1))
            yy += int(size * 1.45)
        y += sql_h
    x0 = 30
    top = y
    d.rectangle([x0, y, x0 + sum(widths), y + lh], fill="#F0F0F0", outline=C["border"])
    x = x0
    for hdr, cw in zip(headers, widths):
        d.text((x + 12, y + (lh - size) // 2 - 2), hdr, font=fb, fill=C["text"])
        x += cw
    y += lh
    for ri, r in enumerate(cells):
        if ri % 2:
            d.rectangle([x0, y, x0 + sum(widths), y + lh], fill="#FAFAFA")
        x = x0
        for c, cw in zip(r, widths):
            d.text((x + 12, y + (lh - size) // 2 - 2), c, font=f, fill=C["mute"] if c == "NULL" else C["text"])
            x += cw
        d.line([x0, y + lh, x0 + sum(widths), y + lh], fill=C["border"])
        y += lh
    x = x0
    for cw in [0] + widths:
        x += cw
        d.line([x, top, x, y], fill=C["border"])
    d.text((x0, y + 14), f"{len(cells)} row{'s' if len(cells) != 1 else ''} returned", font=font(14, ui=True), fill=C["mute"])
    path = OUT / file
    img.save(path)
    return path


def run_capture(cmd: list[str], env_extra: dict | None = None, env_drop: tuple = (), timeout=1800) -> str:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PY_COLORS": "1", **(env_extra or {})}
    for k in env_drop:
        env.pop(k, None)
    p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout)
    return (p.stdout or "") + (p.stderr or "")
