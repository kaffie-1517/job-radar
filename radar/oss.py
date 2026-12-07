"""Is the company open source? Find its GitHub org, check activity, flag first-mover repos.

Uses GITHUB_TOKEN if set (Actions provides one; locally `gh auth token`), else 60 req/hour.
Results are cached for 14 days in state/oss_cache.json.
"""
from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from .http import HTTPError, get_json


def _h() -> dict:
    t = os.environ.get("GITHUB_TOKEN", "").strip()
    h = {"Accept": "application/vnd.github+json"}
    if t:
        h["Authorization"] = f"Bearer {t}"
    return h


def _domain(url: str) -> str:
    m = re.search(r"https?://(?:www\.)?([^/]+)", url or "")
    return m.group(1).lower() if m else ""


def _candidates(name: str, site: str) -> list:
    base = re.sub(r"\(.*?\)", "", name).strip().lower()
    c = [re.sub(r"[^a-z0-9]+", "", base), re.sub(r"[^a-z0-9]+", "-", base).strip("-")]
    d = _domain(site).split(".")[0] if site else ""
    if d:
        c += [d, d + "-hq", d + "hq", d + "-ai", d + "-dev"]
    c += [x + "hq" for x in c[:1]] + [x + "-ai" for x in c[:1]]
    out = []
    for x in c:
        if x and x not in out:
            out.append(x)
    return out


def check(name: str, site: str = "") -> Optional[dict]:
    site_dom = _domain(site)
    norm = re.sub(r"[^a-z0-9]", "", name.lower())
    for slug in _candidates(name, site):
        try:
            org = get_json(f"https://api.github.com/orgs/{slug}", headers=_h(), retries=0)
        except HTTPError as e:
            if e.status == 403:
                return None  # rate limited; try again next run
            continue
        except Exception:
            continue
        blog = _domain(org.get("blog") or "")
        oname = re.sub(r"[^a-z0-9]", "", (org.get("name") or "").lower())
        if site_dom and blog:
            if blog != site_dom and not blog.endswith("." + site_dom) and not site_dom.endswith("." + blog):
                continue
        elif not (oname and (oname == norm or norm in oname)):
            continue
        repos = get_json(f"https://api.github.com/orgs/{slug}/repos?sort=pushed&per_page=30&type=public", headers=_h(), retries=0)
        repos = [r for r in repos if not r.get("fork") and not r.get("archived")]
        if not repos:
            return {"org": slug, "active": False}
        top = max(repos, key=lambda r: r.get("stargazers_count", 0))
        now = datetime.now(timezone.utc)
        pushed = datetime.fromisoformat(top["pushed_at"].replace("Z", "+00:00"))
        created = datetime.fromisoformat(top["created_at"].replace("Z", "+00:00"))
        try:
            contrib = get_json(f"https://api.github.com/repos/{slug}/{top['name']}/contributors?per_page=100", headers=_h(), retries=0)
            n_contrib = len(contrib) if isinstance(contrib, list) else None
        except Exception:
            n_contrib = None
        stars = top.get("stargazers_count", 0)
        return {
            "org": slug, "repo": top["name"], "stars": stars, "url": top["html_url"],
            "active": (now - pushed) < timedelta(days=60) and stars >= 20,
            "contributors": n_contrib,
            "first_mover": (now - created) < timedelta(days=730) and n_contrib is not None and n_contrib <= 10 and stars >= 20,
        }
    return {"org": None, "active": False}
