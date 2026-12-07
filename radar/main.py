"""Run the radar: fetch -> filter per person -> OSS check -> score -> digest.

    python -m radar                # normal run (X search at most once a day)
    python -m radar --no-llm       # keyword scores only, no xAI calls
    python -m radar --x            # force the X search this run
    python -m radar --quick        # skip YC job pages (fast test)
    python -m radar --all          # ignore what earlier digests already showed
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time
from datetime import date
from pathlib import Path

import yaml

from . import digest, grok, oss, state
from .filters import passes, rule_score
from .http import pmap
from .models import classify_location
from .sources import ats, boards, funding, hn, speedrun, yc

ROOT = Path(__file__).resolve().parent.parent


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def load_env() -> None:
    p = ROOT / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def probe_all(names: list, cache: dict, workers: int = 8) -> dict:
    """name -> 'ats/slug' or None, using a cache (found: 30 days, not found: 14 days)."""
    todo = []
    for n in names:
        e = cache.get(norm(n["name"]))
        if e and state.fresh(e, 30 if e.get("board") else 14):
            continue
        todo.append(n)
    res = pmap(lambda n: ats.probe(n["name"], n.get("site", "")), todo, workers=workers)
    today = date.today().isoformat()
    for n, b in zip(todo, res):
        b = b or {}
        cache[norm(n["name"])] = {"name": n["name"], "board": b.get("board"), "site": b.get("site", ""), "checked": today}
    return {norm(n["name"]): (cache.get(norm(n["name"])) or {}) for n in names}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="radar")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--no-x", action="store_true")
    ap.add_argument("--x", action="store_true", help="force X search this run")
    ap.add_argument("--quick", action="store_true", help="skip YC job pages")
    ap.add_argument("--all", action="store_true", help="ignore seen state")
    ap.add_argument("--max-llm", type=int, default=int(os.environ.get("RADAR_MAX_LLM", "240")), help="max jobs scored by Grok per person")
    args = ap.parse_args(argv)
    load_env()

    prof_cfg = yaml.safe_load(state.profiles_path().read_text())
    src = yaml.safe_load((ROOT / "config/sources.yaml").read_text())
    shared, profiles = prof_cfg["shared"], prof_cfg["profiles"]
    use_llm = bool(grok.key()) and not args.no_llm
    if not grok.key():
        log("No XAI_API_KEY: keyword scores only, no X search.")

    jobs: list = []
    counts: dict = {}
    funded_names: set = set()
    tags_by_company: dict = {}
    one_liner: dict = {}
    ats_cache = state.load("ats_cache.json", {})
    t0 = time.time()

    # 1. YC
    if src["yc"]["enabled"] and not args.quick:
        yj, ycs = yc.fetch(src["yc"].get("min_year", 2019), src["yc"].get("workers", 2), log=log)
        for c in ycs:
            funded_names.add(norm(c["name"]))
        jobs += yj
        counts["yc"] = len(yj)
        log(f"YC: {len(yj)} jobs from {len(ycs)} companies")
    else:
        try:
            for c in yc.companies(src["yc"].get("min_year", 2019)):
                funded_names.add(norm(c["name"]))
        except Exception:
            pass

    # 2. Funded names that need a board lookup: speedrun, funding news, extra companies
    to_probe = [{"name": n} for n in src.get("extra_companies") or []]
    if src["speedrun"]["enabled"]:
        sr = speedrun.companies(src["speedrun"]["cohorts"])
        for c in sr:
            funded_names.add(norm(c["name"]))
            tags_by_company[norm(c["name"])] = [c["tag"]]
            one_liner[norm(c["name"])] = c.get("one_liner", "")
        to_probe += sr
        log(f"speedrun: {len(sr)} companies")
    fn = src["funding_news"]
    items = funding.read_feeds(fn["feeds"], fn["days"]) + hn.funding_stories(fn.get("hn_queries", []), fn["days"])
    raised = funding.extract(items)
    raised_new = []
    for r in raised:
        k = norm(r["name"])
        funded_names.add(k)
        label = "raised " + " ".join(x for x in [r.get("amount", ""), r.get("round", "")] if x).strip()
        tags_by_company.setdefault(k, []).append(f"{label} · {r['date']}" if label != "raised " else f"raised · {r['date']}")
        one_liner.setdefault(k, r.get("headline", ""))
        raised_new.append(r)
    to_probe += raised_new
    counts["funding_news_companies"] = len(raised)
    log(f"funding news: {len(items)} stories -> {len(raised)} companies; probing job boards…")
    boards_found = probe_all(to_probe, ats_cache)
    state.save("ats_cache.json", ats_cache)

    specs = {s: s.split("/", 1)[1].replace("-", " ").title() if s.split("/", 1)[1].islower() else s.split("/", 1)[1]
             for s in src.get("extra_boards") or []}
    site_by_company = {}
    for n in to_probe:
        b = boards_found.get(norm(n["name"])) or {}
        if b.get("board"):
            specs.setdefault(b["board"], n["name"])
            site_by_company[norm(n["name"])] = b.get("site", "")
    log(f"ATS boards: {len(specs)} to read")

    def read(spec_name):
        spec, name = spec_name
        return ats.fetch_board(spec, name)
    board_jobs = [j for r in pmap(read, list(specs.items()), workers=8) if r for j in r]
    for j in board_jobs:
        j.funded = True
        k = norm(j.company)
        j.company_tags += tags_by_company.get(k, [])
        j.company_site = j.company_site or site_by_company.get(k, "")
        j.company_one_liner = j.company_one_liner or one_liner.get(k, "")
        funded_names.add(k)
    jobs += board_jobs
    counts["ats"] = len(board_jobs)

    yc_or_board = {norm(j.company) for j in jobs}
    just_raised = [r for r in raised_new if not (boards_found.get(norm(r["name"])) or {}).get("board")
                   and norm(r["name"]) not in yc_or_board]

    # 3. Remote boards + HN
    rb = src["remote_boards"]
    for name, fn_ in (("remoteok", boards.remoteok), ("remotive", boards.remotive), ("himalayas", boards.himalayas)):
        if rb.get(name):
            try:
                r = fn_()
                jobs += r
                counts[name] = len(r)
            except Exception as e:
                log(f"{name} failed: {e}")
    if rb.get("weworkremotely"):
        r = boards.weworkremotely(rb["weworkremotely"])
        jobs += r
        counts["wwr"] = len(r)
    if src.get("hn_whos_hiring"):
        try:
            r = hn.whos_hiring()
            jobs += r
            counts["hn"] = len(r)
        except Exception as e:
            log(f"HN failed: {e}")
    log(f"fetched {len(jobs)} jobs in {int(time.time() - t0)}s")

    # 4. Normalise + dedupe
    uniq = {}
    for j in jobs:
        classify_location(j)
        k = (norm(j.company), norm(j.title), norm(j.location)[:30])
        if k not in uniq or (uniq[k].source in ("remoteok", "remotive", "himalayas", "wwr") and j.source not in ("remoteok", "remotive", "himalayas", "wwr")):
            uniq[k] = j
    jobs = list(uniq.values())
    for j in jobs:
        if not j.funded and norm(j.company) in funded_names:
            j.funded = True
            j.company_tags += tags_by_company.get(norm(j.company), [])

    # 5. Filter per person
    seen = state.prune_seen(state.load("seen.json", {}))
    cands, other, reasons = {}, {}, {}
    for key, p in profiles.items():
        cands[key], other[key] = [], []
        rs = {}
        for j in jobs:
            ok, why, tier = passes(j, p, shared, funded_names)
            if ok:
                cands[key].append((j, tier))
            elif why == "unfunded" and tier == 1:
                other[key].append((j, tier))
            rs[why or "ok"] = rs.get(why or "ok", 0) + 1
        reasons[key] = rs
    new ={k: [(j, t) for j, t in v if args.all or j.id not in seen] for k, v in cands.items()}
    other = {k: [(j, t) for j, t in v if args.all or j.id not in seen] for k, v in other.items()}
    log("matches: " + ", ".join(f"{k} {len(v)} new of {len(cands[k])}" for k, v in new.items()))

    # 6. Open-source check for companies with new matches
    oss_cache = state.load("oss_cache.json", {})
    companies = {}
    for rows in new.values():
        for j, _ in rows:
            companies.setdefault(norm(j.company), (j.company, j.company_site))
    todo = [(k, n, s) for k, (n, s) in companies.items() if not state.fresh(oss_cache.get(k, {}), 14)][:200]
    res = pmap(lambda x: oss.check(x[1], x[2]), todo, workers=4)
    for (k, n, _), r in zip(todo, res):
        if r is not None:
            oss_cache[k] = dict(r, checked=date.today().isoformat())
    state.save("oss_cache.json", oss_cache)
    for rows in list(new.values()) + list(other.values()):
        for j, _ in rows:
            o = oss_cache.get(norm(j.company))
            if o and o.get("org"):
                j.oss = o

    # 7. Score
    for key, rows in list(new.items()) + list(other.items()):
        for j, t in rows:
            j.scores[key] = {"score": rule_score(j, profiles[key], t), "why": ""}
    for key, rows in new.items():
        rows.sort(key=lambda r: -r[0].scores[key]["score"])
        if use_llm and rows:
            pick = rows[: args.max_llm]
            for i in range(0, len(pick), 15):
                batch = [j for j, _ in pick[i:i + 15]]
                try:
                    got = grok.score_batch(batch, profiles[key])
                except Exception as e:
                    log(f"Grok scoring failed ({e}); keeping keyword scores")
                    break
                for j in batch:
                    if j.id in got:
                        j.scores[key] = got[j.id]
            scored_ids = {j.id for j, _ in pick}
            rows[:] = [r for r in rows if r[0].id not in scored_ids or r[0].scores[key]["score"] >= 35]
            rows.sort(key=lambda r: (r[0].id not in scored_ids, -r[0].scores[key]["score"]))
    for key, rows in other.items():
        rows.sort(key=lambda r: -r[0].scores[key]["score"])
    # "Both of you" uses this run's new matches that scored well for each person.
    both = digest.both_view({k: [(j, t) for j, t in v if j.scores[k]["score"] >= 55] for k, v in new.items()})

    # 8. X search (once a day unless forced)
    xs, x_posts, x_note = src.get("x_search", {}), [], "Skipped: no XAI_API_KEY."
    x_state = state.load("x_state.json", {})
    if grok.key() and xs.get("enabled") and not args.no_x:
        if args.x or x_state.get("last") != date.today().isoformat():
            try:
                x_posts = grok.x_hiring_posts(profiles, xs.get("days", 2), xs.get("max_views", 1500))
                seen_x = set(x_state.get("urls", []))
                x_posts = [p for p in x_posts if args.all or p["url"] not in seen_x]
                x_state = {"last": date.today().isoformat(), "urls": sorted(seen_x | {p["url"] for p in x_posts})[-2000:]}
                state.save("x_state.json", x_state)
                x_note = "No new low-reach hiring posts found."
            except Exception as e:
                x_note = f"X search failed: {e}"
                log(x_note)
        else:
            x_note = "Already ran today (use --x to force)."
    elif args.no_x:
        x_note = "Skipped (--no-x)."

    # 9. Digest + state
    raised_seen = state.load("raised_seen.json", {})
    jr = [r for r in just_raised if args.all or norm(r["name"]) not in raised_seen]
    stats = {"sources": counts, "x_note": x_note,
             "counts": {"jobs": len(jobs), **{f"{k}_new": len(v) for k, v in new.items()}, "filtered_out": reasons}}
    if grok.USAGE["calls"]:
        u = grok.USAGE
        stats["grok"] = f"{u['calls']} calls, {u['input_tokens']} in / {u['output_tokens']} out tokens, {u['x_posts']} X posts kept"
    path = digest.write(new, profiles, both, jr, x_posts, other, stats)
    today = date.today().isoformat()
    for rows in list(new.values()) + list(other.values()):
        for j, _ in rows:
            seen.setdefault(j.id, today)
    state.save("seen.json", seen)
    for r in jr:
        raised_seen[norm(r["name"])] = today
    state.save("raised_seen.json", raised_seen)
    log(f"digest: {path.relative_to(ROOT)} ({int(time.time() - t0)}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
