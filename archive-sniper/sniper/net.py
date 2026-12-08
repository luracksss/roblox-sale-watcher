"""HTTP for the scanners: one polite session per marketplace (a few seconds between its requests),
retries on 429/5xx, and a note of every failure for the site's status chips and the debug file."""
from __future__ import annotations

import random
import time

import requests

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")

# Pages that are a bot check rather than the page we asked for.
_BLOCK_MARKS = ("pardon our interruption", "just a moment...", "attention required!", "captcha-delivery.com",
                "px-captcha", "access denied", "are you a robot", "request unsuccessful. incapsula")


class Blocked(Exception):
    """The site refused us (401/403 or a bot check). Stop asking it for the rest of this scan."""


def looks_blocked(r: requests.Response) -> bool:
    if "html" not in r.headers.get("content-type", ""):
        return False
    head = r.text[:4000].lower()
    return any(m in head for m in _BLOCK_MARKS)


class Fetcher:
    def __init__(self, name: str, gap: float = 2.5, lang: str = "en-US,en;q=0.9", debug: list | None = None):
        self.name = name
        self.gap = gap
        self.debug = debug  # a list to append failure notes to, or None
        self.count = 0
        self._last = 0.0
        self.s = requests.Session()
        self.s.headers.update({
            "User-Agent": UA,
            "Accept-Language": lang,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
        })

    def _pace(self) -> None:
        wait = self._last + self.gap + random.uniform(0, 1.2) - time.time()
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()

    def note(self, url: str, r: requests.Response | None, err: str, keep: int = 3000) -> None:
        if self.debug is None:
            return
        entry = {"source": self.name, "url": url[:300], "error": err}
        if r is not None:
            entry.update(status=r.status_code, type=r.headers.get("content-type", ""), body=r.text[:keep])
        self.debug.append(entry)

    def get(self, url: str, **kw) -> requests.Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw) -> requests.Response:
        return self.request("POST", url, **kw)

    def request(self, method: str, url: str, *, ok_statuses: tuple[int, ...] = (), **kw) -> requests.Response:
        kw.setdefault("timeout", 25)
        for attempt in range(3):
            self._pace()
            self.count += 1
            try:
                r = self.s.request(method, url, **kw)
            except requests.RequestException as e:
                if attempt == 2:
                    self.note(url, None, f"{type(e).__name__}: {e}")
                    raise
                time.sleep(4 * (attempt + 1))
                continue
            if r.status_code in ok_statuses:
                return r
            if (r.status_code == 429 or r.status_code >= 500) and attempt < 2:
                time.sleep(8 * (attempt + 1))
                continue
            if r.status_code in (401, 403) or looks_blocked(r):
                self.note(url, r, "blocked")
                raise Blocked(f"HTTP {r.status_code}: the site refused the scanner")
            if r.status_code >= 400:
                self.note(url, r, f"HTTP {r.status_code}")
                r.raise_for_status()
            return r
        raise RuntimeError("unreachable")
