"""Print runs and repo checks the shared Job Radar view doesn't have yet, as compact database writes.

    .venv/bin/python -m radar.export_sync              -> {"runs": [{"stamp", "batches": [[op, ...]]}], "audits": [[op, ...]]}
    .venv/bin/python -m radar.export_sync --mark-done  (after every batch is written)

Runs go oldest first (up to 4), so a run fetched by hand between syncs isn't skipped.

A scheduled Claude task reads this and sends each batch with db_write. Kept small on purpose:
only the fields the page shows, so each upload costs little Claude usage.
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHUNK = 40
SYNCED = ROOT / "state" / "audits_synced.json"
RUNS_SYNCED = ROOT / "state" / "runs_synced.json"
PENDING = ROOT / "state" / "sync_pending.json"
TOP = ("at", "name", "input", "github", "yc", "site", "open_source", "best", "summary", "error")
REPO = ("repo", "url", "stars", "lang", "truncated", "outsiders_ever", "outsider_merged_ever", "outsiders_merged_60d",
        "merges_per_week", "median_days_to_merge", "last_outsider_merge", "top_outsiders", "lane", "ours", "error")


def audit_ops() -> list:
    """Repo checks the shared view doesn't have yet: one new doc per check, so no overwrites."""
    audits = json.loads((ROOT / "state" / "audits.json").read_text()) if (ROOT / "state" / "audits.json").exists() else {}
    done = set(json.loads(SYNCED.read_text())) if SYNCED.exists() else set()
    ops = []
    for key, a in audits.items():
        doc = re.sub(r"[^a-z0-9-]", "-", f"{key}-{re.sub(r'[^0-9]', '', str(a.get('at', '')))[:14]}".lower())[:80]
        if doc in done:
            continue
        a = {k: a.get(k) for k in TOP if a.get(k) not in (None, "")}
        a["repos"] = [{k: (r[k][:3] if k == "top_outsiders" else r[k]) for k in REPO if r.get(k) not in (None, "", {})}
                      for r in (audits[key].get("repos") or [])][:8]
        ops.append({"op": "set", "path": f"audits/{doc}", "data": a})
    return ops


def compact(j: dict) -> dict:
    o = j.get("oss") or {}
    out = {
        "id": j.get("id"), "title": j.get("title"), "company": j.get("company"), "url": j.get("url"),
        "location": (j.get("location") or "")[:80], "workplace": j.get("workplace") or "", "job_type": j.get("job_type") or "",
        "min_years": j.get("min_years"), "visa": j.get("visa") or "", "salary": (j.get("salary") or "")[:40],
        "posted": j.get("posted") or "", "tier": j.get("tier"), "source": j.get("source"),
        "company_tags": list(dict.fromkeys(j.get("company_tags") or []))[:4],
        "scores": {p: {"score": s.get("score"), "why": (s.get("why") or "")[:120]} for p, s in (j.get("scores") or {}).items()},
    }
    if o.get("active") or o.get("first_mover"):
        out["oss"] = {"active": bool(o.get("active")), "stars": o.get("stars"), "first_mover": bool(o.get("first_mover"))}
    return {k: v for k, v in out.items() if v not in ("", None, [], {})}


def run_batches(d: dict) -> list:
    stamp = d["run"]
    at = int(datetime.strptime(stamp, "%Y-%m-%d-%H%M").timestamp() * 1000) if stamp else int(time.time() * 1000)
    ops = []
    for person, rows in (d.get("matches") or {}).items():
        rows = [compact(r) for r in rows]
        for i in range(0, len(rows), CHUNK):
            ops.append({"op": "set", "path": f"jobs/{stamp}-{person}-{i // CHUNK}",
                        "data": {"stamp": stamp, "at": at, "person": person, "jobs": rows[i:i + CHUNK]}})
    raised = [{**{k: r.get(k) for k in ("name", "amount", "round", "date", "feed", "link") if r.get(k)}, **({"headline": r["headline"][:140]} if r.get("headline") else {})} for r in d.get("just_raised", [])[:30]]
    ops.append({"op": "set", "path": f"runs/{stamp}", "data": {
        "stamp": stamp, "at": at, "both": d.get("both", {}), "just_raised": raised, "x_posts": d.get("x_posts", [])[:20],
        "stats": {"counts": (d.get("stats") or {}).get("counts", {}), "x_note": (d.get("stats") or {}).get("x_note", "")}}})
    # the runs doc goes last, so the page only shows a run once its jobs are in
    body = ops[:-1]
    return [body[i:i + 4] for i in range(0, len(body), 4)] + [[ops[-1]]]


def unsynced_runs() -> list:
    """Run digests the shared view doesn't have, oldest first (at most 4)."""
    files = sorted((ROOT / "digests").glob("20*.json"))
    if not RUNS_SYNCED.exists():
        return files[-1:]
    done = set(json.loads(RUNS_SYNCED.read_text()))
    return [f for f in files[-8:] if f.stem not in done][-4:]


def main() -> int:
    if "--mark-done" in sys.argv or "--mark-audits" in sys.argv:
        pend = json.loads(PENDING.read_text()) if PENDING.exists() else {"runs": [], "audits": []}
        done = set(json.loads(SYNCED.read_text())) if SYNCED.exists() else set()
        SYNCED.write_text(json.dumps(sorted(done | set(pend.get("audits", [])))))
        runs = set(json.loads(RUNS_SYNCED.read_text())) if RUNS_SYNCED.exists() else set()
        RUNS_SYNCED.write_text(json.dumps(sorted(runs | set(pend.get("runs", [])))[-60:]))
        PENDING.unlink(missing_ok=True)
        print(f"marked {len(pend.get('runs', []))} runs and {len(pend.get('audits', []))} repo checks as synced")
        return 0
    runs = []
    for f in unsynced_runs():
        d = json.loads(f.read_text())
        if d.get("run"):
            runs.append({"stamp": d["run"], "batches": run_batches(d)})
    aops = audit_ops()
    PENDING.write_text(json.dumps({"runs": [r["stamp"] for r in runs], "audits": [o["path"].split("/", 1)[1] for o in aops]}))
    print(json.dumps({"runs": runs, "audits": [aops[i:i + 3] for i in range(0, len(aops), 3)]}, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
