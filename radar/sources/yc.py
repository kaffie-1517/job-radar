"""YC companies (yc-oss open data, refreshed daily) and their public YC job pages."""
from __future__ import annotations

import html
import json
import re
import threading
import time
from datetime import date
from typing import List, Tuple

from ..http import HTTPError, get_json, get_text, pmap
from ..models import Job

ALL = "https://yc-oss.github.io/api/companies/hiring.json"
SEASON = {"Winter": "W", "Summer": "S", "Spring": "X", "Fall": "F"}


def short_batch(b: str) -> str:
    m = re.match(r"(Winter|Summer|Spring|Fall)\s+(\d{4})", b or "")
    return f"{SEASON[m.group(1)]}{m.group(2)[2:]}" if m else (b or "")


def batch_year(b: str) -> int:
    m = re.search(r"(\d{4})", b or "")
    return int(m.group(1)) if m else 0


def companies(min_year: int) -> List[dict]:
    out = []
    for c in get_json(ALL):
        if c.get("status") not in ("Active", None):
            continue
        if batch_year(c.get("batch", "")) < min_year:
            continue
        out.append(c)
    return out


def _jobs_for(c: dict) -> List[Job]:
    page = get_text(f"https://www.ycombinator.com/companies/{c['slug']}/jobs", browser=True, retries=0)
    m = re.search(r'data-page="([^"]+)"', page)
    if not m:
        return []
    props = json.loads(html.unescape(m.group(1))).get("props", {})
    jobs = []
    batch = f"YC {short_batch(c.get('batch', ''))}"
    tags = [batch] + (["YC open source"] if "Open Source" in (c.get("tags") or []) else [])
    for p in props.get("jobPostings") or []:
        loc = p.get("location") or ""
        typ = (p.get("type") or "").lower()
        jt = "internship" if "intern" in typ else ("contract" if "contract" in typ else ("full-time" if "full" in typ else typ))
        exp = p.get("minExperience") or ""
        my = None
        mm = re.search(r"(\d+)\+?\s*year", exp)
        if mm:
            my = int(mm.group(1))
        elif "new grad" in exp.lower() or exp.lower().startswith("any"):
            my = 0
        visa = (p.get("visa") or "").lower()
        v = "sponsors" if ("will sponsor" in visa or "sponsor" in visa and "not" not in visa and "only" not in visa) else (
            "not-required" if "not required" in visa else ("no" if "only" in visa else ""))
        jobs.append(Job(
            source="yc",
            company=p.get("companyName") or c.get("name", ""),
            title=p.get("title", ""),
            url="https://www.ycombinator.com" + (p.get("url") or ""),
            location=loc,
            workplace="remote" if re.search(r"\bremote\b", loc, re.I) else "",
            job_type=jt,
            description=" | ".join(x for x in [p.get("roleSpecificType") or "", exp, p.get("visa") or ""] if x),
            min_years=my,
            visa=v,
            salary=p.get("salaryRange") or "",
            skills=p.get("skills") or [],
            company_tags=tags,
            company_site=c.get("website", ""),
            company_one_liner=c.get("one_liner", ""),
            funded=True,
        ))
    return jobs


PAGE_DAYS = 7          # re-read a company's YC jobs page at most once a week
PER_RUN = 120          # pages per run (~8 min at one every 4 s); the rest wait for the next run


class _Pacer:
    """One request at a time with a gap, and a long pause after a 429."""
    def __init__(self, gap: float = 4.0):   # YC allows ~10 fast requests, then 429s; one per 3 s still hit 4 in 40
        self.gap, self.lock, self.next = gap, threading.Lock(), 0.0

    def wait(self):
        with self.lock:
            now = time.time()
            if now < self.next:
                time.sleep(self.next - now)
            self.next = time.time() + self.gap

    def backoff(self, s: float):
        with self.lock:
            self.next = max(self.next, time.time() + s)


def fetch(min_year: int = 2019, workers: int = 2, log=print) -> Tuple[List[Job], List[dict]]:
    from .. import state
    cs = companies(min_year)
    cache = state.load("yc_pages.json", {})
    stale = [c for c in cs if not state.fresh(cache.get(c["slug"], {}), PAGE_DAYS)]
    # never-read first (newest batches first), then the oldest reads
    stale.sort(key=lambda c: (cache.get(c["slug"], {}).get("checked", ""), -batch_year(c.get("batch", ""))))
    todo = stale[:PER_RUN]
    pacer, hits = _Pacer(), {"429": 0}

    def one(c):
        for attempt in range(3):
            pacer.wait()
            try:
                return c["slug"], [j.to_dict() for j in _jobs_for(c)]
            except HTTPError as e:
                if e.status == 404:
                    return c["slug"], []
                if e.status == 429:
                    hits["429"] += 1
                    pacer.backoff(30 * (attempt + 1))
                    continue
                raise
        return None

    log(f"YC: {len(cs)} hiring companies, reading {len(todo)} job pages ({len(stale) - len(todo)} more next run, rest cached)")
    today = date.today().isoformat()
    for r in pmap(one, todo, workers=workers):
        if r:
            cache[r[0]] = {"checked": today, "jobs": r[1]}
    live = {c["slug"] for c in cs}
    cache = {k: v for k, v in cache.items() if k in live}
    state.save("yc_pages.json", cache)
    if hits["429"]:
        log(f"YC: slowed down {hits['429']} times for rate limits")
    jobs = []
    for c in cs:
        for d in cache.get(c["slug"], {}).get("jobs", []):
            d = dict(d)
            d.pop("id", None)
            jobs.append(Job(**d))
    return jobs, cs
