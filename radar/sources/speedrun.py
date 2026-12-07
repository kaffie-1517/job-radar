"""a16z speedrun portfolio, read from its public companies page (one request per cohort)."""
from __future__ import annotations

import json
import re
from typing import List

from ..http import get_text


def companies(cohorts: List[str]) -> List[dict]:
    out = []
    for c in cohorts:
        try:
            t = get_text(f"https://speedrun.a16z.com/companies?cohort={c}", browser=True)
            m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', t, re.S)
            data = json.loads(m.group(1)) if m else {}
            rows = data.get("props", {}).get("pageProps", {}).get("list", {}).get("companies", [])
        except Exception:
            continue
        for r in rows:
            out.append({"name": r.get("name", ""), "tag": f"speedrun {r.get('cohort', c)}",
                        "one_liner": r.get("oneLiner", ""), "location": r.get("location", "")})
    return out
