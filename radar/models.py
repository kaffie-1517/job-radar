"""The job record every source produces, plus location/experience parsing."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from typing import List, Optional


@dataclass
class Job:
    source: str                  # yc, ashby, greenhouse, lever, workable, remoteok, remotive, himalayas, wwr, hn
    company: str
    title: str
    url: str
    location: str = ""
    workplace: str = ""          # remote | hybrid | onsite | ""
    job_type: str = ""           # full-time | internship | contract | part-time | ""
    description: str = ""        # plain text, trimmed
    posted: str = ""             # ISO date if known
    min_years: Optional[int] = None
    visa: str = ""               # sponsors | not-required | no | ""
    salary: str = ""
    skills: List[str] = field(default_factory=list)
    company_tags: List[str] = field(default_factory=list)   # e.g. "YC W26", "speedrun SR006", "raised $11M seed"
    company_site: str = ""
    company_one_liner: str = ""
    funded: bool = False
    # filled later
    remote_scope: str = ""       # worldwide | india | apac | us | europe | other | unknown | ""
    countries: List[str] = field(default_factory=list)
    oss: Optional[dict] = None
    scores: dict = field(default_factory=dict)   # profile -> {"score": int, "why": str}

    @property
    def id(self) -> str:
        key = (self.url or f"{self.company}|{self.title}|{self.location}").lower().strip()
        return hashlib.sha1(key.encode()).hexdigest()[:16]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        return d


INDIA = re.compile(r"\b(india|bangalore|bengaluru|mumbai|delhi|gurgaon|gurugram|noida|hyderabad|pune|chennai|kolkata|ahmedabad|jaipur|kochi|indore|chandigarh)\b", re.I)
APAC = re.compile(r"\b(apac|asia|asia[- ]pacific|south asia|ist\b|gmt\+5:30|utc\+5:30)", re.I)
WORLD = re.compile(r"\b(worldwide|anywhere|global|globally|world|any location|all countries|international)\b", re.I)
EUROPE = re.compile(r"\b(europe|emea|eu\b|european union|uk\b|united kingdom|germany|france|spain|netherlands|ireland|poland|portugal|sweden|denmark|cet|cest)\b", re.I)
US = re.compile(r"\b(us|usa|u\.s\.|united states|americas|north america|canada|est|pst|cst|us-only|us only)\b", re.I)
REMOTE = re.compile(r"\bremote\b|\bwork from home\b|\bwfh\b|\bdistributed\b|\banywhere\b|\bhome[- ]?based\b", re.I)
HYBRID = re.compile(r"\bhybrid\b", re.I)


def classify_location(job: Job) -> None:
    """Fill workplace (if blank) and remote_scope from the location text."""
    loc = job.location or ""
    if not job.workplace:
        if HYBRID.search(loc):
            job.workplace = "hybrid"
        elif REMOTE.search(loc):
            job.workplace = "remote"
        elif loc:
            job.workplace = "onsite"
    if job.workplace != "remote":
        job.remote_scope = ""
        if INDIA.search(loc):
            job.countries = ["India"]
        return
    if WORLD.search(loc):
        job.remote_scope = "worldwide"
    elif INDIA.search(loc):
        job.remote_scope = "india"
    elif APAC.search(loc):
        job.remote_scope = "apac"
    elif US.search(loc):
        job.remote_scope = "us"
    elif EUROPE.search(loc):
        job.remote_scope = "europe"
    elif re.fullmatch(r"\s*(fully\s+)?remote\s*\.?\s*", loc, re.I) or not loc.strip():
        job.remote_scope = "unknown"
    else:
        job.remote_scope = "other"


YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:-|–|to)?\s*(?:\d{1,2})?\s*\+?\s*years?", re.I)


def parse_min_years(text: str) -> Optional[int]:
    """Smallest 'N years' requirement that looks like an experience ask."""
    if not text:
        return None
    found = []
    for m in YEARS.finditer(text):
        ctx = text[max(0, m.start() - 60): m.end() + 60].lower()
        if any(w in ctx for w in ("experience", "exp.", "professional", "industry", "working", "track record")):
            n = int(m.group(1))
            if 0 < n < 25:
                found.append(n)
    return min(found) if found else None


SPONSOR_YES = re.compile(r"(visa sponsorship (is )?(available|provided|offered)|we (can|will|do) sponsor|sponsor(ship)? (your |a )?(work )?visa|relocation (and|&) visa|will sponsor)", re.I)
SPONSOR_NO = re.compile(r"(no visa sponsorship|not (able|able to|in a position to) (to )?sponsor|unable to sponsor|cannot sponsor|can't sponsor|does not (offer|provide) (visa )?sponsorship|will not sponsor|must (already )?(have|hold) (the )?(right|authori[sz]ation) to work)", re.I)


def detect_visa(text: str) -> str:
    if not text:
        return ""
    if SPONSOR_NO.search(text):
        return "no"
    if SPONSOR_YES.search(text):
        return "sponsors"
    return ""


TAG_RE = re.compile(r"<[^>]+>")


def html_to_text(s: str, limit: int = 6000) -> str:
    import html as _h
    s = _h.unescape(s or "")
    s = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</h\d>", "\n", s)
    s = TAG_RE.sub(" ", s)
    s = _h.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n", s)
    return s.strip()[:limit]
