"""Funding news feeds -> list of recently funded companies (name, round, amount, link)."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timedelta, timezone
from typing import List

from ..http import get_text

RAISE = re.compile(
    r"^(?P<co>[A-Z0-9][\w&.'’\- ]{1,50}?)(?:,| —| -| –)?\s+(?:raises|secures|lands|bags|closes|nabs|gets|picks up|snags|announces)\s+"
    r"(?P<amt>(?:[$€£₹]\s?[\d.,]+\s?(?:[mkb]n?|million|billion|crore|lakh)?|[\d.,]+\s?(?:million|crore|lakh)))?",
    re.I)
ROUND = re.compile(r"\b(pre-seed|seed|series [a-e]|angel|bridge)\b", re.I)
FUND = re.compile(r"^\W*(?:\S+\s+){0,4}?(?:for\s+(?:its\s+)?(?:\w+[- ])?(?:stage\s+)?(?:startups|fund|vc)|fund\b|funds\b|to back|to invest in)", re.I)
SKIP = re.compile(r"^(why|how|what|the|this|these|meet|exclusive|report|weekly|funding|startup|startups|top|here|inside|vc|investors?)\b", re.I)


def _date(s: str):
    try:
        return parsedate_to_datetime(s)
    except Exception:
        try:
            return datetime.fromisoformat(s[:19]).replace(tzinfo=timezone.utc)
        except Exception:
            return None


def read_feeds(feeds: List[str], days: int = 90) -> List[dict]:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    items = []
    for f in feeds:
        try:
            root = ET.fromstring(get_text(f, browser=True).encode("utf-8"))
        except Exception:
            continue
        name = "EU-Startups (via Google News)" if "eu-startups" in f else \
            re.split(r"[|:]", root.findtext("channel/title") or f)[0].strip()[:40]
        for it in root.iter("item"):
            d = _date(it.findtext("pubDate") or "")
            if d and d.tzinfo and d < cutoff:
                continue
            items.append({"title": (it.findtext("title") or "").strip(), "link": (it.findtext("link") or "").strip(),
                          "date": d.date().isoformat() if d else "", "feed": name})
    return items


def extract(items: List[dict]) -> List[dict]:
    """Pull 'Company raises $X seed' style headlines into company records. Deduped by name."""
    seen = {}
    for it in items:
        t = re.sub(r"\s+-\s+[^-]+$", "", it["title"]) if "news.google" in it.get("link", "") else it["title"]
        t = re.sub(r"^(exclusive|scoop|breaking)\s*[:|-]\s*", "", t, flags=re.I)
        m = RAISE.search(t)
        if not m or FUND.search(t[m.end():]):
            continue
        co = m.group("co").strip(" ,'’")
        co = re.sub(r"^[A-Z][a-z]+['’]s\s+", "", co)   # "Brazil's Fly Media" -> "Fly Media"
        # drop descriptor prefixes like "Bengaluru-based fintech startup Foo"
        co = re.sub(r"^.*?\b(?:startup|start-up|platform|company|firm|maker|developer|provider)\s+", "", co, flags=re.I)
        # keep the trailing run of capitalised words: "Berlin-based Thermosphr" -> "Thermosphr"
        toks = co.split()
        low = [i for i, w in enumerate(toks) if w[:1].islower() or w.lower().endswith("-based")]
        if low and low[-1] < len(toks) - 1:
            co = " ".join(toks[low[-1] + 1:])
        if re.search(r"\b(ventures|capital|partners|fund|vc)$", co, re.I):
            continue  # a fund raising a fund, not a startup
        if SKIP.match(co) or re.search(r"\bstartup\b", co, re.I) or len(co) < 2 or len(co.split()) > 5:
            continue
        key = re.sub(r"[^a-z0-9]", "", co.lower())
        rnd = ROUND.search(t)
        rec = {"name": co, "amount": (m.group("amt") or "").strip(), "round": rnd.group(1).title() if rnd else "",
               "date": it["date"], "link": it["link"], "feed": it["feed"], "headline": it["title"]}
        if key not in seen or (rec["date"] > seen[key]["date"]):
            seen[key] = rec
    return sorted(seen.values(), key=lambda r: r["date"], reverse=True)
