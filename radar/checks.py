"""Run repo checks that people queued in the shared Job Radar view.

    GITHUB_TOKEN=$(gh auth token) .venv/bin/python -m radar.checks /tmp/job-radar-checks.json

The file holds the queued documents from the artifact's `checks` collection, as
[{"id": ..., "url": ...}, ...] (extra fields are ignored). Each link is checked to be a
plain public https URL before anything fetches it; at most 5 run per call.
Prints [{"id", "ok", "name", "summary" | "error"}] as JSON. Results are saved to
state/audits.json by radar.audit, and the next export_sync uploads them.
"""
from __future__ import annotations

import ipaddress
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

URL_RE = re.compile(r"^https://[A-Za-z0-9._~:/?#\[\]@!$&()*+,;=%-]{1,300}$")
ID_RE = re.compile(r"^[a-z0-9-]{1,80}$")
MAX = 5


def safe_url(u: str) -> bool:
    if not isinstance(u, str) or not URL_RE.match(u):
        return False
    host = (urlparse(u).hostname or "").lower()
    if not host or "." not in host or host == "localhost" or host.endswith((".local", ".localhost", ".internal")):
        return False
    try:
        ipaddress.ip_address(host)
        return False  # bare IPs: no
    except ValueError:
        return True


def main(argv=None) -> int:
    from .audit import audit
    from .main import load_env
    load_env()
    args = list(argv if argv is not None else sys.argv[1:])
    if not args:
        print(__doc__)
        return 2
    items = json.loads(Path(args[0]).read_text())
    out = []
    for it in items[:MAX]:
        cid, url = str(it.get("id", "")), str(it.get("url", "")).strip()
        if not ID_RE.match(cid):
            continue
        if not safe_url(url):
            out.append({"id": cid, "ok": False, "error": "not a public https link"})
            continue
        try:
            res = audit(url)
            out.append({"id": cid, "ok": True, "name": res.get("name", ""), "summary": res.get("summary", "")[:200]})
        except Exception as e:
            out.append({"id": cid, "ok": False, "error": str(e)[:200]})
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
