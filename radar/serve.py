"""Local Job Radar app: serves app/index.html on http://localhost:8787 with a small JSON API.

    .venv/bin/python -m radar.serve            (the LaunchAgent starts this at login)

Everything stays on this Mac: it binds to 127.0.0.1 only, accepts only localhost Host headers,
and every POST must carry the X-Radar header (a page on another site can't send it).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import rank, state

ROOT = Path(__file__).resolve().parent.parent
DIGESTS, STATE, APP = ROOT / "digests", ROOT / "state", ROOT / "app"
PORT = int(os.environ.get("RADAR_PORT", "8787"))
LOCK = threading.Lock()
PEOPLE = ("jasmeet", "anshika")


def _json(path: Path, default):
    try:
        return json.loads(path.read_text())
    except Exception:
        return default


def _stamp_time(stamp: str) -> float:
    try:
        return datetime.strptime(stamp, "%Y-%m-%d-%H%M").timestamp() * 1000
    except Exception:
        return 0


def data(days: int = 0) -> dict:
    """Runs and jobs in the same shape the artifact keeps in its database. days=0: everything."""
    cut = datetime.now() - timedelta(days=days) if days > 0 else datetime.min
    runs, jobs, profiles = [], [], {}
    for f in sorted(DIGESTS.glob("20*.json"), reverse=True):
        stamp = f.stem
        at = _stamp_time(stamp)
        if not at or datetime.fromtimestamp(at / 1000) < cut:
            continue
        d = _json(f, {})
        profiles = profiles or d.get("profiles", {})
        runs.append({"stamp": stamp, "at": at, "stats": d.get("stats", {}), "both": d.get("both", {}),
                     "just_raised": d.get("just_raised", [])[:60], "x_posts": d.get("x_posts", [])[:40]})
        for person, rows in (d.get("matches") or {}).items():
            jobs.append({"stamp": stamp, "at": at, "person": person,
                         "jobs": [{k: v for k, v in r.items() if k != "description"} for r in rows]})
    audits = list(_json(STATE / "audits.json", {}).values())
    me = os.environ.get("RADAR_ME", "jasmeet").strip().lower()
    try:
        cfg = state.load_profiles()["profiles"]
        profiles = {k: {"name": p.get("name", k), "summary": p.get("summary", ""), "keywords": p.get("boost_keywords", [])}
                    for k, p in cfg.items()}
    except Exception:
        pass
    return {"runs": runs, "jobs": jobs, "profiles": profiles, "status": _json(STATE / "marks.json", {}), "audits": audits,
            "me": me if me in PEOPLE else "jasmeet", "rank": _json(STATE / "rank.json", {}), "claude": bool(rank.claude_bin())}


def run_status() -> dict:
    log = ""
    try:
        log = (STATE / "last_run.log").read_text()[-5000:]
    except Exception:
        pass
    alive = False
    try:
        os.kill(int((STATE / "run.pid").read_text().strip()), 0)
        alive = True
    except Exception:
        pass
    code = (STATE / "last_run.exit").read_text().strip() if (STATE / "last_run.exit").exists() else ""
    return {"alive": alive, "exit": code, "log": log}


def start_run() -> dict:
    out = subprocess.run(["/bin/zsh", "-lc", str(ROOT / "scripts" / "run-detached.sh")], capture_output=True, text=True, timeout=30)
    return {"ok": out.returncode == 0, "message": (out.stdout or out.stderr).strip()}


def run_audit(url: str) -> dict:
    if not re.match(r"^https?://[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]+$", url):
        return {"error": "That doesn't look like a link."}
    env = dict(os.environ)
    if not env.get("GITHUB_TOKEN"):
        try:
            env["GITHUB_TOKEN"] = subprocess.run(["/bin/zsh", "-lc", "gh auth token"], capture_output=True, text=True, timeout=15).stdout.strip()
        except Exception:
            pass
    out = subprocess.run([sys.executable, "-m", "radar.audit", "--json", url], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
    try:
        return json.loads(out.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": (out.stderr or out.stdout or "no output")[-400:]}


def set_mark(job_id: str, mark: dict) -> dict:
    if not re.match(r"^[a-z0-9-]{1,80}$", job_id):
        return {"error": "bad id"}
    with LOCK:
        marks = _json(STATE / "marks.json", {})
        clean = {k: str(v)[:20] for k, v in mark.items() if k in ("jasmeet", "anshika") and v}
        clean["at"] = int(time.time() * 1000)
        marks[job_id] = clean
        STATE.mkdir(exist_ok=True)
        (STATE / "marks.json").write_text(json.dumps(marks, indent=1))
    return {"ok": True}


def set_profile(person: str, summary, keywords) -> dict:
    if person not in PEOPLE:
        return {"error": "unknown person"}
    summary = str(summary or "").strip()[:6000]
    kws = keywords if isinstance(keywords, list) else re.split(r"[,\n]", str(keywords or ""))
    kws = [k.strip().lower()[:40] for k in kws if str(k).strip()][:80]
    if len(summary) < 40:
        return {"error": "Write at least a couple of lines about yourself."}
    with LOCK:
        edits = state.load("profiles_local.json", {})
        edits[person] = {"summary": summary, "keywords": kws, "at": int(time.time() * 1000)}
        state.save("profiles_local.json", edits)
    return {"ok": True}


def rank_jobs(person: str, ids) -> dict:
    if person not in PEOPLE or not isinstance(ids, list):
        return {"error": "bad request"}
    want = [i for i in ids if isinstance(i, str)][:30]
    found = {}
    for f in sorted(DIGESTS.glob("20*.json"), reverse=True):
        for j in (_json(f, {}).get("matches") or {}).get(person, []):
            if j.get("id") in want and j["id"] not in found:
                found[j["id"]] = j
        if len(found) == len(want):
            break
    jobs = [found[i] for i in want if i in found]
    if not jobs:
        return {"error": "Those roles aren't in the saved runs."}
    summary = state.load_profiles()["profiles"].get(person, {}).get("summary", "")
    return rank.rank(person, jobs, summary)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok_host(self) -> bool:
        host = (self.headers.get("Host") or "").split(":")[0]
        return host in ("localhost", "127.0.0.1")

    def _send(self, code: int, body, ctype="application/json"):
        raw = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not self._ok_host():
            return self._send(403, {"error": "localhost only"})
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            return self._send(200, (APP / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/data":
            m = re.search(r"days=(\d+)", self.path)
            return self._send(200, data(int(m.group(1)) if m else 0))
        if path == "/api/status":
            return self._send(200, run_status())
        if path == "/digest":
            p = DIGESTS / "latest.md"
            return self._send(200, p.read_bytes() if p.exists() else b"No digest yet.", "text/plain; charset=utf-8")
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._ok_host() or self.headers.get("X-Radar") != "1":
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0) or 2) or b"{}")
        except Exception:
            body = {}
        if self.path == "/api/fetch":
            return self._send(200, start_run())
        if self.path == "/api/audit":
            return self._send(200, run_audit(str(body.get("url", "")).strip()))
        if self.path == "/api/profile":
            return self._send(200, set_profile(str(body.get("person", "")), body.get("summary"), body.get("keywords")))
        if self.path == "/api/rank":
            return self._send(200, rank_jobs(str(body.get("person", "")), body.get("ids")))
        if self.path == "/api/marks":
            return self._send(200, set_mark(str(body.get("id", "")), body.get("mark") or {}))
        self._send(404, {"error": "not found"})


def main() -> int:
    from .main import load_env
    load_env()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Job Radar on http://localhost:{PORT}", flush=True)
    srv.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
