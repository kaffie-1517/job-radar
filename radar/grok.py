"""xAI (Grok) calls: batch job scoring and X search for hiring posts.

Needs XAI_API_KEY in the environment (.env locally, a GitHub secret in Actions).
Models are configurable with XAI_SCORE_MODEL / XAI_X_MODEL.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, timedelta
from typing import Dict, List

from .http import post_json
from .models import Job

API = "https://api.x.ai/v1"
SCORE_MODEL = os.environ.get("XAI_SCORE_MODEL", "grok-4.20-0309-non-reasoning")
X_MODEL = os.environ.get("XAI_X_MODEL", "grok-4.3")

USAGE = {"calls": 0, "input_tokens": 0, "output_tokens": 0, "x_posts": 0}


def key() -> str:
    return os.environ.get("XAI_API_KEY", "").strip()


def _headers() -> dict:
    return {"Authorization": f"Bearer {key()}"}


def _json_from(text: str):
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    raw = m.group(1) if m else text
    start = min([i for i in (raw.find("["), raw.find("{")) if i >= 0] or [0])
    return json.loads(raw[start:])


def _track(resp: dict) -> None:
    u = resp.get("usage") or {}
    USAGE["calls"] += 1
    USAGE["input_tokens"] += int(u.get("prompt_tokens") or u.get("input_tokens") or 0)
    USAGE["output_tokens"] += int(u.get("completion_tokens") or u.get("output_tokens") or 0)


def score_batch(jobs: List[Job], prof: dict) -> Dict[str, dict]:
    """Score up to ~15 jobs for one person. Returns {job_id: {"score": int, "why": str}}."""
    items = []
    for j in jobs:
        items.append({
            "id": j.id, "company": j.company, "title": j.title, "location": j.location,
            "workplace": j.workplace, "type": j.job_type, "min_years": j.min_years, "visa": j.visa,
            "salary": j.salary, "company_info": "; ".join(j.company_tags + ([j.company_one_liner] if j.company_one_liner else [])),
            "skills": j.skills[:12], "description": (j.description or "")[:900],
        })
    system = (
        "You screen job postings for one candidate. Score each job 0-100 for how worth applying it is: "
        "fit with the candidate's experience level and skills, whether they can realistically get it, "
        "and whether the location/work mode works for someone in India (remote open to India is best; "
        "on-site or hybrid abroad is good with visa sponsorship, still possible when visa isn't mentioned, "
        "out if it says no sponsorship). Be strict about seniority: roles that really need more years "
        "than the candidate has score under 30. Reply with JSON only: "
        '[{"id": "...", "score": 0-100, "why": "max 18 words, concrete"}]'
    )
    user = f"CANDIDATE ({prof['name']}):\n{prof['summary']}\n\nJOBS:\n{json.dumps(items, ensure_ascii=False)}"
    resp = post_json(f"{API}/chat/completions", {
        "model": SCORE_MODEL, "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }, headers=_headers())
    _track(resp)
    out = {}
    for r in _json_from(resp["choices"][0]["message"]["content"]):
        try:
            out[str(r["id"])] = {"score": int(r["score"]), "why": str(r.get("why", ""))[:200]}
        except Exception:
            continue
    return out


def x_hiring_posts(profiles: dict, days: int = 2, max_views: int = 1500) -> List[dict]:
    """Ask Grok to search X for recent, low-reach 'we're hiring' posts that fit either person."""
    since = (date.today() - timedelta(days=days)).isoformat()
    people = "\n".join(f"- {k}: {p['summary'][:700]}" for k, p in profiles.items())
    prompt = (
        f"Search X for posts from {since} to today where a founder, early employee or team member of a "
        "startup says they are hiring engineers (\"we're hiring\", \"hiring a founding engineer\", "
        "\"looking for an engineer\", \"join us\", \"DM me\"). Prefer small, funded startups (YC, accelerators, "
        "recently raised) and open-source companies. Skip recruiters, staffing agencies, job-aggregator "
        f"accounts, and posts with more than about {max_views} views. Skip roles that need 4+ years or are "
        "US-only/EU-only on-site without visa sponsorship.\n\n"
        f"Candidates:\n{people}\n\n"
        "Return JSON only, a list of up to 25 posts: "
        '[{"url": "https://x.com/...", "author": "@handle", "author_role": "founder|employee|other", '
        '"company": "", "roles": "", "location": "", "posted": "YYYY-MM-DD", "views": null or number, '
        '"likes": null or number, "fits": "jasmeet|anshika|both", "why": "max 15 words"}]'
    )
    body = {"model": X_MODEL, "input": [{"role": "user", "content": prompt}],
            "tools": [{"type": "x_search", "from_date": since}]}
    resp = post_json(f"{API}/responses", body, headers=_headers(), timeout=300)
    _track(resp)
    text = ""
    for o in resp.get("output") or []:
        for c in o.get("content") or []:
            if c.get("type") in ("output_text", "text"):
                text += c.get("text", "")
    if not text:
        text = resp.get("output_text", "")
    posts = _json_from(text) if text else []
    good = []
    for p in posts if isinstance(posts, list) else []:
        v = p.get("views")
        if isinstance(v, (int, float)) and v > max_views:
            continue
        if not str(p.get("url", "")).startswith(("https://x.com/", "https://twitter.com/")):
            continue
        good.append(p)
    USAGE["x_posts"] += len(good)
    return good
