"""Per-profile hard filters (no LLM): role, seniority, years, job type, work mode, funded."""
from __future__ import annotations

import re
from typing import Optional, Tuple

from .models import INDIA, Job

TIER_LABEL = {1: "remote", 2: "hybrid abroad + visa", 3: "on-site abroad + visa", 4: "check location",
              5: "abroad, visa not stated", 6: "remote, other country only", 7: "on-site in India"}
EXTRA_TIERS = (6, 7)  # kept for their own filters in the app, left out of the main list and "Both of you"


def work_tier(job: Job, shared: dict) -> Optional[int]:
    """1 remote OK, 2 hybrid abroad with visa, 3 on-site abroad with visa, 4 unclear,
    5 hybrid/on-site abroad with visa not stated, 6 remote but only for another country,
    7 hybrid/on-site in India. None = reject (abroad and says no sponsorship)."""
    loc = job.location or ""
    in_india = bool(INDIA.search(loc))
    if job.workplace == "remote":
        if job.remote_scope in shared["remote_ok_scopes"] or job.visa == "not-required":
            return 1
        return 6  # remote, but tied to US/EU/other residency
    if job.workplace in ("hybrid", "onsite"):
        if in_india:
            return 1 if shared.get("include_india_onsite") else 7
        if job.visa == "sponsors" or not shared.get("abroad_needs_visa", True):
            return 2 if job.workplace == "hybrid" else 3
        if job.visa == "no":
            return None
        return 5  # visa not mentioned: worth a look
    return 4 if not loc else None


def passes(job: Job, prof: dict, shared: dict, funded_names: set) -> Tuple[bool, str, Optional[int]]:
    title = job.title or ""
    if not re.search(prof["include_title"], title, re.I):
        return False, "role", None
    if re.search(shared["exclude_title"], title, re.I):
        return False, "senior", None
    if shared.get("exclude_role") and re.search(shared["exclude_role"], title, re.I):
        return False, "role", None
    if job.min_years is not None and job.min_years > prof["max_years"]:
        return False, "years", None
    jt = job.job_type
    if jt and jt not in prof["job_types"] and not (jt == "internship" and "internship" in prof["job_types"]):
        return False, "type", None
    tier = work_tier(job, shared)
    if tier is None:
        return False, "location", None
    if shared.get("funded_only") and job.source not in ("hn",):
        key = re.sub(r"[^a-z0-9]", "", job.company.lower())
        if not (job.funded or key in funded_names):
            return False, "unfunded", tier
    return True, "", tier


def rule_score(job: Job, prof: dict, tier: Optional[int]) -> int:
    text = f"{job.title} {' '.join(job.skills)} {job.description[:3000]}".lower()
    s = 40
    for kw in prof["boost_keywords"]:
        k = str(kw).lower()
        if k in job.title.lower():
            s += 6
        elif re.search(r"(?<![a-z])" + re.escape(k) + r"(?![a-z])", text):
            s += 2
    s += {1: 12, 2: 6, 3: 3, 4: 0, 5: 1}.get(tier or 4, 0)
    if job.oss and job.oss.get("active"):
        s += 8
    if any(t.startswith("raised") for t in job.company_tags):
        s += 5
    if job.min_years == 0:
        s += 4
    return max(0, min(100, s))
