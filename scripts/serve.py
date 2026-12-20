"""Serve the dashboard on this PC and run the collectors when you press "دوّر الحين".

  python scripts/serve.py            # http://127.0.0.1:8765

Stage (stg) helper: until the project runs on GitHub Actions, this is how a fresh pull happens.
  GET  /api/refresh  → {"running", "step", "started_at", "finished_at", "new_items", "error"}
  POST /api/refresh  → starts a run (one at a time). Needs the header X-Radar: 1, which a page on
                       another site can't send without a CORS preflight we never answer, so only the
                       dashboard itself can trigger it. Listens on 127.0.0.1 only.
Apify and the chain-sites browser keep their own daily limits, so pressing often costs nothing extra.
"""
import functools
import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
DASHBOARD = ROOT / "dashboard"
from pipeline.pull import STEPS, check_choice, clean_term, focus_queries, prepare, where_from  # noqa: E402,F401 (tests use these)

state = {"running": False, "step": None, "started_at": None, "finished_at": None, "new_items": 0, "error": None}
lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_all(choice: dict) -> None:
    new_items = 0
    focus, sites, errors = prepare(choice, state)
    env = {**os.environ, "RADAR_FOCUS": "|".join(focus), "RADAR_SITES": "|".join(sites)}
    for name, label in STEPS:
        state["step"] = label
        cmd = [sys.executable, "-m", "pipeline.run"] + (["process"] if name == "process" else ["collect", name])
        p = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
        m = re.findall(r"%s: ok=\w+ found=\d+ new=(\d+)" % ("process" if name == "process" else name), p.stderr)
        if name != "process" and m:
            new_items += int(m[-1])
        if p.returncode != 0:
            errors.append(label)
    state.update(running=False, step=None, finished_at=_now(), new_items=new_items,
                 error=("تعثّر: " + "، ".join(errors)) if errors else None)
    lock.release()


SECURITY_HEADERS = {   # same as dashboard/vercel.json
    "X-Frame-Options": "SAMEORIGIN",
    "Content-Security-Policy": "frame-ancestors 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(self), payment=(), usb=()",
}


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        for k, v in SECURITY_HEADERS.items():
            self.send_header(k, v)
        super().end_headers()

    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.split("?")[0] == "/api/refresh":
            return self._json(200, state)
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?")[0]
        if path not in ("/api/refresh", "/api/screenshot"):
            return self._json(404, {"error": "not found"})
        if self.headers.get("X-Radar") != "1":
            return self._json(403, {"error": "forbidden"})
        if path == "/api/screenshot":
            return self.screenshot()
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if size > 2000:
                return self._json(400, {"error": "طلب غير صالح"})
            choice = json.loads(self.rfile.read(size) or b"{}") if size else {}
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "طلب غير صالح"})
        if check_choice(choice):
            return self._json(400, {"error": "طلب غير صالح"})
        if not lock.acquire(blocking=False):
            return self._json(409, state)           # already running
        state.update(running=True, step=STEPS[0][1], started_at=_now(), finished_at=None, new_items=0, error=None,
                     focus=focus_queries(choice), nearby=None, followed=None)
        threading.Thread(target=run_all, args=(choice,), daemon=True).start()
        return self._json(202, state)

    def screenshot(self):
        """An offer photo from the dashboard: the image is the body, an optional note in X-Note (URL-encoded)."""
        from urllib.parse import unquote
        from pipeline import screenshot
        size = int(self.headers.get("Content-Length") or 0)
        mime = (self.headers.get("Content-Type") or "").split(";")[0].strip()
        if size <= 0 or size > screenshot.MAX_BYTES:
            return self._json(413, {"error": "الصورة كبيرة (أكبر من 4 ميقا) أو فاضية"})
        if mime not in screenshot.MIME_EXT:
            return self._json(415, {"error": "ارفع صورة JPG أو PNG"})
        data = self.rfile.read(size)
        if not screenshot.looks_like(data, mime):
            return self._json(415, {"error": "ارفع صورة JPG أو PNG"})
        try:
            return self._json(200, screenshot.add(data, mime, unquote(self.headers.get("X-Note") or "")[:300]))
        except Exception as exc:  # noqa: BLE001 - tell the page, keep serving
            print("screenshot failed:", exc)
            return self._json(500, {"error": "ما قدرت أقرأ الصورة الحين، جرّب بعد شوي"})

    def log_message(self, fmt, *args):            # keep the console quiet except for runs
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    server = ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Handler, directory=str(DASHBOARD)))
    print(f"dashboard on http://127.0.0.1:{port}  (Ctrl+C to stop)")
    server.serve_forever()


if __name__ == "__main__":
    main()
