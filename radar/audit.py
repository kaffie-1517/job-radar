"""Repo check: is a company open source, do outsiders get PRs merged, and is there a first-mover lane?

    python -m radar.audit https://www.ycombinator.com/companies/runanywhere
    python -m radar.audit https://www.runanywhere.ai
    python -m radar.audit https://github.com/RunanywhereAI          (or org/repo)
    python -m radar.audit --json <url>                                (machine output for the Mac app)

Same method as the W26 scan in the kaffie vault:
- An outsider is a non-bot PR author whose PR came from a fork and who isn't an org owner or member.
- Full PR history (up to MAX_PAGES x 100 PRs per repo), not just the first page.
- "60d" means merged in the last 60 days.
Needs GITHUB_TOKEN (locally: export GITHUB_TOKEN=$(gh auth token)); without it GitHub allows 60 calls an hour.
"""
from __future__ import annotations

import html
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median
from typing import List, Optional

from . import oss, state
from .http import HTTPError, get_json, get_text

API = "https://api.github.com"
MAX_REPOS = 8
MAX_PAGES = 15
WINDOW = 60
NOT_ORGS = {"features", "sponsors", "about", "pricing", "topics", "orgs", "login", "marketplace", "apps", "settings",
            "collections", "explore", "enterprise", "team", "security", "readme", "site", "contact", "notifications"}
NOW = datetime.now(timezone.utc)


def _gh(path: str):
    return get_json(API + path, headers=oss._h(), retries=1)


def _t(s: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def _gh_from(text: str) -> Optional[str]:
    """The GitHub owner a page links to most (skipping GitHub's own product pages)."""
    owners = Counter()
    for m in re.finditer(r"github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})(?:/([A-Za-z0-9._-]+))?", text):
        if m.group(1).lower() not in NOT_ORGS:
            owners[m.group(1)] += 1
    return owners.most_common(1)[0][0] if owners else None


def _guess_org(name: str, site: str) -> Optional[str]:
    """Last resort: try org logins made from the name and domain; accept on a name or domain match."""
    dom = re.sub(r"^www\.", "", re.sub(r"https?://", "", site or "")).split("/")[0].lower()
    stem = dom.split(".")[0] if dom else ""
    norm = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    for login in dict.fromkeys(x for x in [stem, dom.replace(".", ""), norm, stem + "hq", stem + "-ai", stem + "ai"] if x):
        try:
            org = _gh(f"/orgs/{login}")
        except Exception:
            continue
        blog = re.sub(r"^www\.", "", re.sub(r"https?://", "", org.get("blog") or "")).split("/")[0].lower()
        oname = re.sub(r"[^a-z0-9]", "", (org.get("name") or "").lower())
        if (blog and stem and blog.split(".")[0] == stem) or (norm and oname == norm) or login == norm:
            return org["login"]
    return None


def resolve(url: str) -> dict:
    """Turn a YC page, a company site or a GitHub link into {name, site, github}."""
    url = url.strip()
    if not re.match(r"https?://", url):
        url = "https://" + url
    out = {"input": url, "name": "", "site": "", "github": None, "yc": ""}
    m = re.match(r"https?://(?:www\.)?github\.com/([^/?#]+)(?:/([^/?#]+))?", url)
    if m:
        out["github"] = m.group(1) + (f"/{m.group(2)}" if m.group(2) else "")
        out["name"] = m.group(1)
        return out
    m = re.match(r"https?://(?:www\.)?ycombinator\.com/companies/([^/?#]+)", url)
    if m:
        page = get_text(f"https://www.ycombinator.com/companies/{m.group(1)}", browser=True)
        d = re.search(r'data-page="([^"]+)"', page)
        c = json.loads(html.unescape(d.group(1))).get("props", {}).get("company", {}) if d else {}
        out.update(name=c.get("name", m.group(1)), site=c.get("website", ""), yc=f"YC {c.get('batch', '')}".strip())
        gh = c.get("github_url") or ""
        out["github"] = _gh_from(gh) if gh else None
        if not out["github"] and out["site"]:
            url = out["site"]
        else:
            return out
    out["site"] = out["site"] or url
    out["name"] = out["name"] or re.sub(r"^www\.", "", re.sub(r"https?://", "", url)).split(".")[0]
    try:
        out["github"] = out["github"] or _gh_from(get_text(out["site"], browser=True))
    except Exception:
        pass
    if not out["github"]:
        out["github"] = _guess_org(out["name"], out["site"])
    return out


def _repos(gh: str) -> List[dict]:
    if "/" in gh:
        r = _gh(f"/repos/{gh}")
        return [r]
    try:
        rs = _gh(f"/orgs/{gh}/repos?per_page=100&type=public&sort=pushed")
    except HTTPError:
        rs = _gh(f"/users/{gh}/repos?per_page=100&sort=pushed")
    year_ago = NOW - timedelta(days=365)
    rs = [r for r in rs if not r.get("fork") and not r.get("archived") and r.get("stargazers_count", 0) >= 3
          and (_t(r.get("pushed_at")) or NOW) > year_ago]
    return sorted(rs, key=lambda r: -r.get("stargazers_count", 0))[:MAX_REPOS]


def _our_logins() -> dict:
    """{github login: person name} from config/profiles.yaml, so the report shows your own progress."""
    try:
        import yaml
        profs = yaml.safe_load(state.profiles_path().read_text())["profiles"]
        return {p["github"]: p["name"] for p in profs.values() if p.get("github") and p["github"] != "your-github-login"}
    except Exception:
        return {}


def _is_bot(u: dict) -> bool:
    return (u or {}).get("type") == "Bot" or (u or {}).get("login", "").endswith("[bot]")


def repo_report(r: dict) -> dict:
    full = r["full_name"]
    prs, page = [], 1
    while page <= MAX_PAGES:
        batch = _gh(f"/repos/{full}/pulls?state=all&per_page=100&page={page}&sort=created&direction=desc")
        prs += batch
        if len(batch) < 100:
            break
        page += 1
    truncated = page > MAX_PAGES
    cut = NOW - timedelta(days=WINDOW)
    outsiders, merged_by, merged60_by = set(), Counter(), Counter()
    merged_ever = merged60 = all_merged60 = closed_unmerged = 0
    open_out, stuck, days_to_merge = 0, 0, []
    last_out_merge = None
    mine = {login.lower(): {"who": who, "merged": 0, "open": 0, "closed": 0} for login, who in _our_logins().items()}
    for p in prs:
        u = p.get("user") or {}
        merged = _t(p.get("merged_at"))
        if merged and merged >= cut:
            all_merged60 += 1
        if _is_bot(u):
            continue
        head = (p.get("head") or {}).get("repo")
        from_fork = head is None or head.get("full_name") != full
        if not from_fork or p.get("author_association") in ("OWNER", "MEMBER"):
            continue
        who = u.get("login", "?")
        outsiders.add(who)
        me = mine.get(who.lower())
        if me:
            me["merged" if merged else ("closed" if p.get("state") == "closed" else "open")] += 1
        if merged:
            merged_ever += 1
            merged_by[who] += 1
            days_to_merge.append((merged - _t(p["created_at"])).total_seconds() / 86400)
            last_out_merge = max(last_out_merge or merged, merged)
            if merged >= cut:
                merged60 += 1
                merged60_by[who] += 1
        elif p.get("state") == "closed":
            closed_unmerged += 1
        else:
            open_out += 1
            if _t(p["created_at"]) < NOW - timedelta(days=14):
                stuck += 1
    pushed = _t(r.get("pushed_at"))
    rep = {
        "repo": full, "url": r.get("html_url"), "stars": r.get("stargazers_count", 0), "lang": r.get("language") or "",
        "created": (r.get("created_at") or "")[:10], "pushed": (r.get("pushed_at") or "")[:10],
        "prs_read": len(prs), "truncated": truncated,
        "outsiders_ever": len(outsiders), "outsiders_merged_ever": len(merged_by), "outsider_merged_ever": merged_ever,
        "outsiders_merged_60d": len(merged60_by), "outsider_merges_60d": merged60,
        "all_merges_60d": all_merged60, "merges_per_week": round(all_merged60 / (WINDOW / 7), 1),
        "outsider_merge_rate": round(100 * merged_ever / (merged_ever + closed_unmerged)) if merged_ever + closed_unmerged else None,
        "median_days_to_merge": round(median(days_to_merge), 1) if days_to_merge else None,
        "open_outsider_prs": open_out, "stuck_outsider_prs": stuck,
        "last_outsider_merge": last_out_merge.date().isoformat() if last_out_merge else None,
        "top_outsiders": merged_by.most_common(5),
        "top_outsiders_60d": merged60_by.most_common(5),
        "ours": {m["who"]: {k: m[k] for k in ("merged", "open", "closed")} for m in mine.values() if m["merged"] or m["open"] or m["closed"]},
    }
    rep.update(verdict(rep, pushed))
    return rep


RANK = {"first-mover": 0, "early": 1, "spread-thin": 2, "slow": 3, "crowded": 4, "closed": 5, "dormant": 6}


def verdict(r: dict, pushed: Optional[datetime]) -> dict:
    active = bool(pushed and pushed > NOW - timedelta(days=WINDOW)) and r["all_merges_60d"] > 0
    top = [n for _, n in r["top_outsiders_60d"]]
    if not active:
        return {"lane": "dormant", "say": f"No merges in {WINDOW} days (last push {r['pushed']}). Skip."}
    if r["outsiders_ever"] == 0:
        return {"lane": "first-mover", "say": f"Nobody outside has opened a PR. The team merges {r['merges_per_week']}/week. "
                "First-mover lane: aim for 15–20 merged PRs, then reach out."}
    if r["outsider_merged_ever"] == 0:
        return {"lane": "closed", "say": f"{r['outsiders_ever']} outsiders tried, none merged. Ask before you invest, or skip."}
    if r["outsider_merges_60d"] == 0:
        return {"lane": "slow", "say": f"No outsider merge since {r['last_outsider_merge']}; {r['stuck_outsider_prs']} outsider PRs waiting 2+ weeks."}
    if r["outsiders_merged_ever"] <= 4:
        return {"lane": "early", "say": f"Only {r['outsiders_merged_ever']} outsiders ever merged, and they do merge them "
                f"(median {r['median_days_to_merge']} days). Room to become the top outsider."}
    if top and top[0] >= 30:
        return {"lane": "crowded", "say": f"Top outsider has {top[0]} merges in {WINDOW} days. Hard to stand out."}
    need = (top[1] if len(top) > 1 else top[0] if top else 0) + 1
    return {"lane": "spread-thin", "say": f"Outsiders are spread thin: about {need} merges puts you in the top 2."}


def audit(url: str) -> dict:
    who = resolve(url)
    res = {"at": NOW.isoformat(timespec="seconds"), **who, "open_source": False, "repos": [], "best": None}
    if not who.get("github"):
        res["summary"] = "No public GitHub found on their YC page or website. Not open source, as far as we can tell."
        return res
    try:
        repos = _repos(who["github"])
    except HTTPError as e:
        res["summary"] = f"GitHub said {e.status} for {who['github']}" + (" (rate limit: set GITHUB_TOKEN)" if e.status == 403 else ".")
        return res
    res["open_source"] = bool(repos)
    for r in repos:
        try:
            res["repos"].append(repo_report(r))
        except Exception as e:  # one bad repo shouldn't sink the report
            res["repos"].append({"repo": r.get("full_name"), "error": str(e)[:200], "lane": "dormant", "say": "Couldn't read PRs."})
    live = [r for r in res["repos"] if "error" not in r]
    if live:
        main_repo = max(live, key=lambda r: r["stars"])
        notable = [r for r in live if r["stars"] >= max(20, main_repo["stars"] * 0.05)] or live   # skip side repos nobody uses
        best = min(notable, key=lambda r: (RANK[r["lane"]], -r["stars"]))
        res["best"], res["main"] = best["repo"], main_repo["repo"]
        res["summary"] = f"Best lane: {best['repo']} ({best['lane']}). {best['say']}"
        if best is not main_repo:
            res["summary"] += f" Main repo {main_repo['repo']}: {main_repo['lane']}."
    else:
        res["summary"] = "Public org, but no active repos with 3+ stars pushed in the last year."
    key = re.sub(r"[^a-z0-9-]", "-", who["github"].lower())
    audits = state.load("audits.json", {})
    audits[key] = res
    state.save("audits.json", audits)
    return res


def _table(res: dict) -> str:
    lines = [f"# {res.get('name') or res['input']}  {res.get('yc', '')}", "", res.get("summary", ""), ""]
    if res["repos"]:
        lines += ["| Repo | ★ | Lang | Outsiders ever | Merged ever | Outsiders merged (60d) | Merges (60d) | All merges/wk | Last outsider merge | Stuck | Top outsiders (merges) | Lane |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in res["repos"]:
            if "error" in r:
                lines.append(f"| {r['repo']} | | | | | | | | | | | error |")
                continue
            top = ", ".join(f"{u} {n}" for u, n in r["top_outsiders"][:3]) or (f"({r['open_outsider_prs']} PR open)" if r["open_outsider_prs"] else "—")
            lines.append(f"| {r['repo']}{'*' if r.get('truncated') else ''} | {r['stars']} | {r['lang']} | {r['outsiders_ever']} | {r['outsider_merged_ever']} | "
                         f"{r['outsiders_merged_60d']} | {r['outsider_merges_60d']} | {r['merges_per_week']} | {r['last_outsider_merge'] or '—'} | "
                         f"{r['stuck_outsider_prs']} | {top} | {r['lane']} |")
        lines += ["", "Outsider = non-bot author of a PR from a fork, not an org owner or member. 60d = merged in the last 60 days."
                  + (f" * = only the newest {MAX_PAGES * 100} PRs read." if any(r.get("truncated") for r in res["repos"]) else "")]
        ours = [f"{who} in {r['repo']}: {v['merged']} merged, {v['open']} open, {v['closed']} closed"
                for r in res["repos"] for who, v in (r.get("ours") or {}).items()]
        if ours:
            lines += ["", "Your PRs: " + "; ".join(ours)]
    return "\n".join(lines)


def main(argv=None) -> int:
    from .main import load_env
    load_env()
    args = list(argv if argv is not None else sys.argv[1:])
    as_json = "--json" in args
    urls = [a for a in args if not a.startswith("--")]
    if not urls:
        print(__doc__)
        return 2
    for u in urls:
        try:
            res = audit(u)
        except Exception as e:
            res = {"input": u, "error": str(e)[:300], "repos": [], "summary": f"Check failed: {e}"}
        print(json.dumps(res, ensure_ascii=False) if as_json else _table(res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
