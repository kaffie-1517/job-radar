"""Remote job boards with public feeds: RemoteOK, Remotive, Himalayas, We Work Remotely."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import List

from ..http import get_json, get_text
from ..models import Job, detect_visa, html_to_text, parse_min_years


def remoteok() -> List[Job]:
    d = get_json("https://remoteok.com/api", browser=True)
    out = []
    for j in d[1:]:  # first item is the legal notice
        desc = html_to_text(j.get("description", ""))
        sal = f"${j['salary_min']}-{j['salary_max']}" if j.get("salary_min") else ""
        out.append(Job(
            source="remoteok", company=j.get("company", ""), title=j.get("position", ""),
            url=j.get("url", ""), location=(j.get("location") or "Remote") + " (Remote)", workplace="remote",
            description=desc, posted=(j.get("date") or "")[:10], min_years=parse_min_years(desc),
            visa=detect_visa(desc), salary=sal, skills=j.get("tags") or [],
        ))
    return out


def remotive() -> List[Job]:
    out = []
    for cat in ("software-dev", "devops", "data", "ai-ml"):
        try:
            d = get_json(f"https://remotive.com/api/remote-jobs?category={cat}")
        except Exception:
            continue
        for j in d.get("jobs", []):
            desc = html_to_text(j.get("description", ""))
            out.append(Job(
                source="remotive", company=j.get("company_name", ""), title=j.get("title", ""),
                url=j.get("url", ""), location=(j.get("candidate_required_location") or "") + " (Remote)",
                workplace="remote", job_type=(j.get("job_type") or "").replace("_", "-"),
                description=desc, posted=(j.get("publication_date") or "")[:10],
                min_years=parse_min_years(desc), visa=detect_visa(desc), salary=j.get("salary") or "",
                skills=j.get("tags") or [],
            ))
    return out


def himalayas() -> List[Job]:
    out = []
    offset = 0
    while offset < 1000:
        d = get_json(f"https://himalayas.app/jobs/api?limit=20&offset={offset}")
        jobs = d.get("jobs", [])
        if not jobs:
            break
        for j in jobs:
            desc = html_to_text(j.get("description") or j.get("excerpt") or "")
            locs = j.get("locationRestrictions") or []
            loc = ", ".join(locs) if locs else "Worldwide"
            out.append(Job(
                source="himalayas", company=j.get("companyName", ""), title=j.get("title", ""),
                url=j.get("applicationLink") or j.get("guid") or "", location=loc + " (Remote)", workplace="remote",
                job_type=(j.get("employmentType") or "").lower(), description=desc,
                posted=str(j.get("pubDate") or "")[:10], min_years=parse_min_years(desc), visa=detect_visa(desc),
                salary=f"{j.get('minSalary')}-{j.get('maxSalary')} {j.get('currency') or ''}" if j.get("minSalary") else "",
                skills=j.get("categories") or [],
            ))
        offset += 20
    return out


def weworkremotely(feeds: List[str]) -> List[Job]:
    out = []
    for f in feeds:
        try:
            root = ET.fromstring(get_text(f, browser=True))
        except Exception:
            continue
        for it in root.iter("item"):
            title = (it.findtext("title") or "").strip()
            company, _, role = title.partition(":")
            desc = html_to_text(it.findtext("description") or "")
            region = (it.findtext("region") or "").strip()
            out.append(Job(
                source="wwr", company=company.strip(), title=(role or title).strip(),
                url=(it.findtext("link") or "").strip(), location=(region or "Remote") + " (Remote)", workplace="remote",
                description=desc, posted=(it.findtext("pubDate") or "")[:16], min_years=parse_min_years(desc),
                visa=detect_visa(desc), job_type=(it.findtext("type") or "").lower(),
            ))
    return out
