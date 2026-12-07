"""Keep marks, Claude ranks and résumés in step between this Mac and the shared Job Radar view.

    python -m radar.websync need             -> {"read": [path, ...]}   documents to read from the shared view
    python -m radar.websync apply web.json   -> takes résumé edits made on the web; prints {"pulled", "batches"}
    python -m radar.websync done             -> after every batch is written

web.json is {"docs": [{"path", "version", "data"}]} for each document in "read" that exists.
rank/ documents need only their version (leave data out).

Marks and résumés: the newer edit wins. Ranks from this Mac go to rank/mac-<person>, which only
this Mac writes, so they never overwrite ranks made on the web.
"""
from __future__ import annotations

import json
import re
import sys
import time

from . import state

PEOPLE = ("jasmeet", "anshika")
ID = re.compile(r"^[a-z0-9-]{1,80}$")
SYNC = "websync.json"
MAX_MARKS = 40
RANK_KEEP = 60


def _ms() -> int:
    return int(time.time() * 1000)


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def need() -> dict:
    st = state.load(SYNC, {})
    since = _int(st.get("at"))
    marks = state.load("marks.json", {})
    changed = sorted((k for k, v in marks.items() if ID.match(k) and _int(v.get("at")) > since),
                     key=lambda k: _int(marks[k].get("at")))
    upto = _ms()
    if len(changed) > MAX_MARKS:  # the rest go next time
        changed = changed[:MAX_MARKS]
        upto = _int(marks[changed[-1]].get("at"))
    ranks = state.load("rank.json", {})
    rank_people = [p for p in PEOPLE if any(_int(v.get("at")) > since for v in (ranks.get(p) or {}).values())]
    read = ["config/profiles"] + [f"status/{k}" for k in changed] + [f"rank/mac-{p}" for p in rank_people]
    st["pending"] = {"at": upto, "read": read}
    state.save(SYNC, st)
    return {"read": read}


def _pull_profiles(doc: dict) -> dict:
    """Résumés saved on the web that are newer than this Mac's."""
    profs = doc.get("profiles") if isinstance(doc, dict) else None
    if not isinstance(profs, dict):
        return {}
    local = state.load("profiles_local.json", {})
    out = {}
    for person in PEOPLE:
        p = profs.get(person)
        if not isinstance(p, dict) or not p.get("summary"):
            continue
        at = _int(p.get("at") or doc.get("at"))
        if at <= _int((local.get(person) or {}).get("at")):
            continue
        r = state.save_profile(person, p.get("summary"), p.get("keywords") or (local.get(person) or {}).get("keywords") or [], at=at)
        out[person] = "updated" if r.get("ok") else r.get("error")
    return out


def _push_profiles(web: dict | None) -> list:
    """This Mac's résumé edits that are newer than the web's."""
    data = (web or {}).get("data") or {}
    profs = {k: v for k, v in (data.get("profiles") or {}).items() if k in PEOPLE and isinstance(v, dict)}
    names = {k: p.get("name", k.title()) for k, p in state.load_profiles()["profiles"].items()}
    newer = False
    for person, e in state.load("profiles_local.json", {}).items():
        if person not in PEOPLE or not e.get("summary"):
            continue
        w = profs.get(person) or {}
        if _int(e.get("at")) > _int(w.get("at") or data.get("at")):
            profs[person] = {**w, "name": names.get(person, person.title()), "summary": e["summary"],
                             "keywords": e.get("keywords") or [], "at": _int(e.get("at"))}
            newer = True
    if not newer:
        return []
    op = {"op": "set", "path": "config/profiles", "data": {"profiles": profs, "at": _ms()}}
    if web:
        op["ifVersion"] = _int(web.get("version"))
    return [op]


def apply(web: dict) -> dict:
    st = state.load(SYNC, {})
    read = (st.get("pending") or {}).get("read") or []
    docs = {}
    for d in (web.get("docs") or []) if isinstance(web, dict) else []:
        if isinstance(d, dict) and d.get("path") in read and _int(d.get("version")) > 0:
            docs[d["path"]] = d
    prof = docs.get("config/profiles")
    pulled = _pull_profiles((prof or {}).get("data") or {})
    ops = _push_profiles(prof)

    marks = state.load("marks.json", {})
    for path in read:
        if not path.startswith("status/"):
            continue
        m = marks.get(path[7:])
        if not m:
            continue
        w = docs.get(path)
        if w and _int((w.get("data") or {}).get("at")) >= _int(m.get("at")):
            continue  # changed on the web since
        op = {"op": "set", "path": path,
              "data": {**{p: str(m[p])[:20] for p in PEOPLE if m.get(p)}, "at": _int(m.get("at"))}}
        if w:
            op["ifVersion"] = _int(w["version"])
        ops.append(op)

    ranks = state.load("rank.json", {})
    for path in read:
        if not path.startswith("rank/mac-"):
            continue
        person = path[9:]
        items = sorted(((k, v) for k, v in (ranks.get(person) or {}).items() if ID.match(k)),
                       key=lambda kv: -_int(kv[1].get("at")))[:RANK_KEEP]
        op = {"op": "set", "path": path, "data": {"items": {
            k: {"score": max(0, min(100, _int(v.get("score")))), "why": str(v.get("why", ""))[:120], "at": _int(v.get("at"))}
            for k, v in items}}}
        if path in docs:
            op["ifVersion"] = _int(docs[path]["version"])
        ops.append(op)
    return {"pulled": pulled, "batches": [ops[i:i + 10] for i in range(0, len(ops), 10)]}


def done() -> dict:
    st = state.load(SYNC, {})
    pend = st.pop("pending", None)
    if pend:
        st["at"] = pend["at"]
        state.save(SYNC, st)
    return {"ok": bool(pend), "synced_until": st.get("at")}


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["need"]:
        out = need()
    elif argv[:1] == ["apply"] and len(argv) == 2:
        with open(argv[1]) as f:
            out = apply(json.load(f))
    elif argv[:1] == ["done"]:
        out = done()
    else:
        print(__doc__)
        return 2
    print(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
