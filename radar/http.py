"""Small stdlib HTTP helpers: polite user agent, retries, timeouts, a thread pool."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Iterable, Optional

UA = "job-radar/0.1 (personal job search tool)"
BROWSER_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) job-radar/0.1"


class HTTPError(Exception):
    def __init__(self, status: int, url: str):
        super().__init__(f"HTTP {status} for {url}")
        self.status = status


def fetch(url: str, *, headers: Optional[dict] = None, data: Optional[bytes] = None,
          timeout: int = 25, retries: int = 2, browser: bool = False) -> bytes:
    h = {"User-Agent": BROWSER_UA if browser else UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    last: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") if e.code == 308 else None   # urllib before 3.11 doesn't follow 308
            if loc and attempt < retries + 1:
                url = urllib.parse.urljoin(url, loc)
                continue
            if e.code in (404, 400, 401, 403, 410):
                raise HTTPError(e.code, url)
            last = HTTPError(e.code, url)
            if e.code == 429:
                time.sleep(5 * (attempt + 1))
        except Exception as e:  # timeouts, resets
            last = e
        time.sleep(1.5 * (attempt + 1))
    raise last if last else RuntimeError(url)


def get_json(url: str, **kw) -> Any:
    return json.loads(fetch(url, **kw).decode("utf-8", "replace"))


def get_text(url: str, **kw) -> str:
    return fetch(url, **kw).decode("utf-8", "replace")


def post_json(url: str, body: dict, headers: Optional[dict] = None, timeout: int = 180) -> Any:
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    raw = fetch(url, headers=h, data=json.dumps(body).encode(), timeout=timeout, retries=1)
    return json.loads(raw.decode("utf-8", "replace"))


def pmap(fn: Callable, items: Iterable, workers: int = 6) -> list:
    """Map in threads; failures come back as None."""
    def safe(x):
        try:
            return fn(x)
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(safe, items))
