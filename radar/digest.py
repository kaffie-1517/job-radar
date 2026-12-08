"""Write the run's results as a Markdown digest (plus a JSON file with every match)."""
from __future__ import annotations

import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Dict, List

from .filters import EXTRA_TIERS, TIER_LABEL
from .models import Job

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "digests"


def _cell(s: str, n: int = 90) -> str:
    s = re.sub(r"\s+", " ", str(s or "")).replace("|", "/").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def _company(j: Job) -> str:
    bits = list(dict.fromkeys(j.company_tags))
    o = j.oss or {}
    if o.get("active"):
        bits.append(f"OSS ★{o.get('stars')}")
    if o.get("first_mover"):
        bits.append("first-mover repo")
    return _cell(j.company, 40) + (f" ({_cell(' · '.join(bits), 70)})" if bits else "")


def _where(j: Job, tier) -> str:
    w = _cell(j.location or "not stated", 45)
    if j.visa == "sponsors":
        w += " · visa ✓"
    return w + (f" · {TIER_LABEL[tier]}" if tier and tier > 1 else "")


def _table(rows: List[tuple], profile: str) -> List[str]:
    lines = ["| Score | Role | Company | Where | Exp | Why | Link |", "|---|---|---|---|---|---|---|"]
    for j, tier in rows:
        s = j.scores.get(profile, {})
        exp = "new grad ok" if j.min_years == 0 else (f"{j.min_years}+ yrs" if j.min_years else "–")
        typ = f" ({j.job_type})" if j.job_type and j.job_type != "full-time" else ""
        lines.append(f"| {s.get('score', '')} | {_cell(j.title, 60)}{typ} | {_company(j)} | {_where(j, tier)} | {exp} | "
                     f"{_cell(s.get('why', ''), 110)} | [open]({j.url}) |")
    return lines


def write(results: Dict[str, List[tuple]], profiles: dict, both: dict, just_raised: List[dict],
          x_posts: List[dict], other_remote: Dict[str, List[tuple]], stats: dict, top: int = 30) -> Path:
    OUT.mkdir(exist_ok=True)
    now = datetime.now()
    md = [f"# Job radar · {now:%Y-%m-%d %H:%M}", ""]
    md.append("Only roles not shown in an earlier digest. Score is Grok's (0–100) when a key is set, otherwise a keyword score. "
              "Funded companies only: YC, a16z speedrun, recent funding news and the vault's list.")
    md.append("")
    md.append(f"Sources this run: {', '.join(f'{k} {v}' for k, v in stats.get('sources', {}).items())}.")
    md.append("")
    for key, rows in results.items():
        name = profiles[key]["name"]
        md += [f"## {name}: {len(rows)} new matches", ""]
        if rows:
            shown, per_co, extra = [], defaultdict(int), defaultdict(int)
            for j, t in rows:
                if per_co[j.company] < 3:
                    per_co[j.company] += 1
                    if len(shown) < top:
                        shown.append((j, t))
                else:
                    extra[j.company] += 1
            md += _table(shown, key)
            notes = [f"{c} +{n}" for c, n in sorted(extra.items(), key=lambda x: -x[1])[:8]]
            hidden = len(rows) - len(shown)
            if hidden > 0:
                md += ["", f"{hidden} more in this run's JSON file" + (f" (max 3 per company shown; more at: {', '.join(notes)})" if notes else "") + "."]
        else:
            md.append("Nothing new this run.")
        md.append("")

    md += ["## Both of you", ""]
    if both.get("companies"):
        md += ["Companies with a fitting open role for each of you:", "", "| Company | Jasmeet | Anshika |", "|---|---|---|"]
        for c, d in sorted(both["companies"].items())[:25]:
            md.append(f"| {_cell(c, 40)} | {_cell('; '.join(d['jasmeet']), 80)} | {_cell('; '.join(d['anshika']), 80)} |")
    else:
        md.append("No company has a fitting role for both of you in this run.")
    if both.get("cities"):
        md += ["", "Cities abroad (visa roles) with matches for both: " + ", ".join(f"{c} ({n})" for c, n in both["cities"].items())]
    md.append("")

    md += ["## Just raised, not posting on a public board yet", "",
           "Cold-email targets: fresh money, no hiring process yet. Check their site and the founders first.", ""]
    if just_raised:
        md += ["| Company | Round | Date | Source |", "|---|---|---|---|"]
        for r in just_raised[:40]:
            rnd = " ".join(x for x in [r.get("amount", ""), r.get("round", "")] if x) or "–"
            md.append(f"| {_cell(r['name'], 40)} | {_cell(rnd, 30)} | {r.get('date', '')} | [{_cell(r.get('feed', ''), 30)}]({r.get('link', '')}) |")
    else:
        md.append("None new.")
    md.append("")

    md += ["## X: hiring posts with low reach", ""]
    if x_posts:
        md += ["| Post | Company | Roles | Fits | Views | Why |", "|---|---|---|---|---|---|"]
        for p in x_posts:
            md.append(f"| [{_cell(p.get('author', 'post'), 30)}]({p.get('url')}) | {_cell(p.get('company'), 30)} | {_cell(p.get('roles'), 50)} | "
                      f"{_cell(p.get('fits'), 10)} | {p.get('views') if p.get('views') is not None else '?'} | {_cell(p.get('why'), 90)} |")
        md += ["", "Grok reads X for these; view counts can be missing or rough. Open each post before you reply."]
    else:
        md.append(stats.get("x_note", "Skipped this run."))
    md.append("")

    if any(other_remote.values()):
        md += ["## Other remote roles (funding not checked)", "",
               "From RemoteOK, Remotive, Himalayas and We Work Remotely, at companies not on the funded list. Keyword score only.", ""]
        for key, rows in other_remote.items():
            if rows:
                md += [f"**{profiles[key]['name']}**", ""] + _table(rows[:10], key) + [""]

    md += ["---", "", f"Run stats: {json.dumps(stats.get('counts', {}))}"]
    if stats.get("grok"):
        md.append(f"Grok usage: {stats['grok']}")
    text = "\n".join(md) + "\n"
    stamp = f"{now:%Y-%m-%d-%H%M}"
    path = OUT / f"{stamp}.md"
    path.write_text(text)
    (OUT / "latest.md").write_text(text)
    dump = {k: [dict(j.to_dict(), tier=t) for j, t in rows] for k, rows in results.items()}
    other_dump = {k: [dict(j.to_dict(), tier=t) for j, t in rows[:10]] for k, rows in other_remote.items()}
    payload = json.dumps({"run": stamp, "profiles": {k: {"name": p["name"], "summary": p["summary"]} for k, p in profiles.items()},
                          "matches": dump, "other_remote": other_dump, "both": both,
                          "just_raised": just_raised, "x_posts": x_posts, "stats": stats}, indent=1, ensure_ascii=False)
    (OUT / f"{stamp}.json").write_text(payload)
    (OUT / "latest.json").write_text(payload)   # the Mac app reads this after each run
    return path


def both_view(cands: Dict[str, List[tuple]]) -> dict:
    by_co: Dict[str, dict] = defaultdict(lambda: {"jasmeet": [], "anshika": []})
    cities: Dict[str, dict] = defaultdict(lambda: {"jasmeet": 0, "anshika": 0})
    for key, rows in cands.items():
        for j, tier in rows:
            if tier in EXTRA_TIERS:
                continue
            by_co[j.company][key].append(j.title)
            if tier in (2, 3):
                city = (j.location or "").split(";")[0].split(",")[0].strip()
                if city:
                    cities[city][key] += 1
    companies = {c: {k: sorted(set(v))[:3] for k, v in d.items()} for c, d in by_co.items() if d["jasmeet"] and d["anshika"]}
    both_cities = {c: d["jasmeet"] + d["anshika"] for c, d in cities.items() if d["jasmeet"] and d["anshika"]}
    return {"companies": companies, "cities": dict(sorted(both_cities.items(), key=lambda x: -x[1])[:10])}
