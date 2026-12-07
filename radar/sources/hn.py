"""Hacker News: the monthly 'Who is hiring?' thread, plus funding stories."""
from __future__ import annotations

import re
import urllib.parse
from typing import List

from ..http import get_json
from ..models import Job, detect_visa, html_to_text, parse_min_years

ALGOLIA = "https://hn.algolia.com/api/v1"


def whos_hiring() -> List[Job]:
    q = urllib.parse.quote('"Ask HN: Who is hiring?"')
    d = get_json(f"{ALGOLIA}/search_by_date?query={q}&tags=story,author_whoishiring&hitsPerPage=1")
    hits = d.get("hits") or []
    if not hits:
        return []
    story = get_json(f"{ALGOLIA}/items/{hits[0]['objectID']}")
    out = []
    for c in story.get("children") or []:
        text = html_to_text(c.get("text") or "", 4000)
        if not text:
            continue
        first = text.split("\n", 1)[0]
        parts = [p.strip() for p in first.split("|")]
        if len(parts) < 2:
            continue
        company = parts[0][:80]
        title = next((p for p in parts[1:] if re.search(r"engineer|developer|sre|devops|founding|intern|scientist", p, re.I)), parts[1])[:140]
        loc = " | ".join(p for p in parts[1:] if re.search(r"remote|onsite|on-site|hybrid|[A-Z][a-z]+,|\b(US|EU|UK)\b", p))[:160]
        out.append(Job(
            source="hn", company=company, title=title,
            url=f"https://news.ycombinator.com/item?id={c.get('id')}", location=loc,
            description=text, posted=(c.get("created_at") or "")[:10],
            min_years=parse_min_years(text), visa=detect_visa(text),
            company_tags=["HN Who's hiring"],
        ))
    return out


def funding_stories(queries: List[str], days: int = 90) -> List[dict]:
    import time
    since = int(time.time()) - days * 86400
    out = []
    for q in queries:
        url = f"{ALGOLIA}/search_by_date?query={urllib.parse.quote(q)}&tags=story&numericFilters=created_at_i>{since}&hitsPerPage=100"
        try:
            d = get_json(url)
        except Exception:
            continue
        for h in d.get("hits") or []:
            out.append({"title": h.get("title") or "", "link": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}",
                        "date": (h.get("created_at") or "")[:10], "feed": "Hacker News"})
    return out
