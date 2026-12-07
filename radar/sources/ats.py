"""Public ATS job-board feeds: Ashby, Greenhouse, Lever, Workable. Plus slug probing."""
from __future__ import annotations

import re
from typing import List, Optional

from ..http import get_json, post_json
from ..models import Job, detect_visa, html_to_text, parse_min_years


def _type(s: str) -> str:
    s = (s or "").lower()
    if "intern" in s:
        return "internship"
    if "contract" in s or "freelance" in s:
        return "contract"
    if "part" in s:
        return "part-time"
    if "full" in s:
        return "full-time"
    return ""


def ashby(slug: str, company: str = "") -> List[Job]:
    d = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    out = []
    for j in d.get("jobs", []):
        if j.get("isListed") is False:
            continue
        desc = j.get("descriptionPlain") or html_to_text(j.get("descriptionHtml", ""))
        locs = [j.get("location") or ""] + [s.get("location", "") for s in (j.get("secondaryLocations") or [])]
        wt = (j.get("workplaceType") or "").lower()
        out.append(Job(
            source="ashby", company=company or slug, title=j.get("title", "").strip(),
            url=j.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{j.get('id')}",
            location="; ".join(x for x in locs if x) + (" (Remote)" if j.get("isRemote") and "remote" not in " ".join(locs).lower() else ""),
            workplace="remote" if j.get("isRemote") or wt == "remote" else ("hybrid" if wt == "hybrid" else ("onsite" if wt == "onsite" else "")),
            job_type=_type(j.get("employmentType", "")), description=desc[:6000],
            posted=(j.get("publishedAt") or "")[:10], min_years=parse_min_years(desc), visa=detect_visa(desc),
            salary=((j.get("compensation") or {}).get("compensationTierSummary") or ""),
        ))
    return out


def greenhouse(slug: str, company: str = "") -> List[Job]:
    d = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
    out = []
    for j in d.get("jobs", []):
        desc = html_to_text(j.get("content", ""))
        loc = (j.get("location") or {}).get("name", "")
        out.append(Job(
            source="greenhouse", company=company or j.get("company_name") or slug, title=j.get("title", "").strip(),
            url=j.get("absolute_url", ""), location=loc, description=desc,
            posted=(j.get("first_published") or j.get("updated_at") or "")[:10],
            min_years=parse_min_years(desc), visa=detect_visa(desc),
            job_type=_type(j.get("title", "")) or "",
        ))
    return out


def _lever_salary(sr) -> str:
    if not sr or not sr.get("min"):
        return ""
    return f"{sr.get('min')}-{sr.get('max')} {sr.get('currency', '')} {sr.get('interval', '')}".strip()


def lever(slug: str, company: str = "") -> List[Job]:
    d = get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    out = []
    for j in d:
        cat = j.get("categories") or {}
        desc = (j.get("descriptionPlain") or "") + "\n" + "\n".join(
            html_to_text(l.get("content", ""), 2000) for l in (j.get("lists") or []))
        locs = cat.get("allLocations") or [cat.get("location", "")]
        wt = (j.get("workplaceType") or "").lower()
        out.append(Job(
            source="lever", company=company or slug, title=j.get("text", "").strip(), url=j.get("hostedUrl", ""),
            location="; ".join(x for x in locs if x), workplace={"remote": "remote", "hybrid": "hybrid", "on-site": "onsite", "onsite": "onsite"}.get(wt, ""),
            job_type=_type(cat.get("commitment", "")), description=desc[:6000],
            min_years=parse_min_years(desc), visa=detect_visa(desc),
            salary=_lever_salary(j.get("salaryRange")),
        ))
    return out


def workable(slug: str, company: str = "") -> List[Job]:
    d = post_json(f"https://apply.workable.com/api/v3/accounts/{slug}/jobs", {"query": "", "location": [], "department": [], "worktype": [], "remote": []})
    out = []
    for j in d.get("results", []):
        loc = j.get("location") or {}
        locs = ", ".join(x for x in [loc.get("city"), loc.get("country")] if x)
        out.append(Job(
            source="workable", company=company or slug, title=j.get("title", "").strip(),
            url=f"https://apply.workable.com/{slug}/j/{j.get('shortcode')}/",
            location=locs + (" (Remote)" if j.get("remote") else ""),
            workplace="remote" if j.get("remote") else (j.get("workplace") or ""),
            job_type=_type(j.get("type", "")), posted=(j.get("published") or "")[:10],
        ))
    return out


FETCHERS = {"ashby": ashby, "greenhouse": greenhouse, "lever": lever, "workable": workable}


def fetch_board(spec: str, company: str = "") -> List[Job]:
    ats, slug = spec.split("/", 1)
    return FETCHERS[ats](slug, company)


def slug_candidates(name: str, site: str = "") -> List[str]:
    base = re.sub(r"\(.*?\)", "", name or "").strip()
    cands = []
    for s in (base, base.replace(".ai", "").replace(".io", "").replace(".com", "")):
        s1 = re.sub(r"[^a-z0-9]+", "", s.lower())
        s2 = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
        cands += [s1, s2]
    if site:
        m = re.search(r"https?://(?:www\.)?([^/.]+)", site)
        if m:
            cands.append(m.group(1).lower())
    seen, out = set(), []
    for c in cands:
        if c and len(c) > 2 and c not in seen:
            seen.add(c)
            out.append(c)
    return out


SUFFIX = re.compile(r"(inc|labs|lab|ai|hq|technologies|technology|tech|io|co|corp|gmbh|ltd|limited|app|dev|software|systems)$")
MAX_PROBED_JOBS = 150   # a just-funded startup with 400 openings is a different, bigger company


def _same(a: str, b: str) -> bool:
    a = re.sub(r"[^a-z0-9]", "", (a or "").lower())
    b = re.sub(r"[^a-z0-9]", "", (b or "").lower())
    if not a or not b:
        return False
    return a == b or SUFFIX.sub("", a) == SUFFIX.sub("", b)


def _dom(url: str) -> str:
    m = re.search(r"https?://(?:www\.)?([^/]+)", url or "")
    return m.group(1).lower() if m else ""


def probe(name: str, site: str = "") -> Optional[dict]:
    """Find a public board for a company name. Returns {"board": "ats/slug", "site": url} or None.
    Strict: the board's company name must equal ours (or its website must match ours), and the
    board must be small enough to be a startup. Lever gives no company name, so it needs a site match."""
    from ..http import get_text
    sd = _dom(site)
    for slug in slug_candidates(name, site):
        try:
            d = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", retries=0)
            jobs = d.get("jobs") or []
            if 0 < len(jobs) <= MAX_PROBED_JOBS:
                page = get_text(f"https://jobs.ashbyhq.com/{slug}", browser=True, retries=0)
                m = re.search(r'"organization":\{[^{}]*?"name":"([^"]+)"(?:,"publicWebsite":"([^"]*)")?', page)
                org, web = (m.group(1), m.group(2) or "") if m else ("", "")
                if (sd and _dom(web) == sd) or (not sd and _same(org, name)):
                    return {"board": f"ashby/{slug}", "site": web}
        except Exception:
            pass
        try:
            b = get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}", retries=0)
            if _same(b.get("name", ""), name):
                n = len(get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", retries=0).get("jobs", []))
                if 0 < n <= MAX_PROBED_JOBS:
                    return {"board": f"greenhouse/{slug}", "site": ""}
        except Exception:
            pass
        if sd:
            try:
                d = get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json", retries=0)
                if isinstance(d, list) and 0 < len(d) <= MAX_PROBED_JOBS and sd in " ".join(
                        (j.get("descriptionPlain") or "") + (j.get("additionalPlain") or "") for j in d[:5]).lower():
                    return {"board": f"lever/{slug}", "site": site}
            except Exception:
                pass
    return None
