"""Grailed sold listings: the first-choice market price for archive pieces.

Grailed's website searches through Algolia with a search-only key that Grailed rotates, so each time
sold prices are due the scanner reads the current key from Grailed's own pages (never stored), then
asks the sold-listings index the same way the website does."""
from __future__ import annotations

import re
from urllib.parse import urlencode, urljoin

from .base import Source, first, image_of, money, to_iso

BASE = "https://www.grailed.com"
SOLD_INDEX = "Listing_sold_production"
APP_ID = "MNRWEFSS2Q"  # Grailed's Algolia application; the key is read live because Grailed rotates it
_APP = re.compile(r"""["']?(?:algolia_?)?app(?:lication)?_?id["']?\s*[:=]\s*["']([A-Z0-9]{10})["']""", re.I)
_KEY = re.compile(r"""["']?(?:algolia_?)?(?:search_?only_?|search_?)?(?:api_?)?key["']?\s*[:=]\s*["']([A-Za-z0-9+/=_-]{24,})["']""", re.I)
_CALL = re.compile(r"""algoliasearch\)?\s*\(\s*["']([A-Z0-9]{10})["']\s*,\s*["']([A-Za-z0-9+/=_-]{24,})["']""")
# Minified code often calls the client as (0,x.default)("APPID","KEY"): Grailed's id, then a key.
_PAIR = re.compile(r"""["'](""" + APP_ID + r""")["']\s*,\s*["']([A-Za-z0-9+/=_-]{24,})["']""")
_SCRIPT = re.compile(r"""<script[^>]+src=["']([^"']+\.js)["']""", re.I)
MAX_SCRIPTS = 20  # the most of Grailed's own scripts read while looking for the key


def find_credentials(text: str) -> tuple[str, str] | None:
    """(application id, search key) from a page or script, looking only near the word "algolia"
    or Grailed's application id."""
    m = _CALL.search(text) or _PAIR.search(text)
    if m:
        return m.group(1), m.group(2)
    for hit in re.finditer(r"algolia|" + APP_ID, text, re.I):
        window = text[max(0, hit.start() - 800):hit.end() + 800]
        app, key = _APP.search(window), _KEY.search(window)
        if key and (app or APP_ID in window.upper()):
            return (app.group(1).upper() if app else APP_ID), key.group(1)
    return None


def _designers(hit: dict) -> str | None:
    d = hit.get("designers") or hit.get("designer_names") or hit.get("designer")
    if isinstance(d, list):
        d = ", ".join(x.get("name", "") if isinstance(x, dict) else str(x) for x in d)
    elif isinstance(d, dict):
        d = d.get("name")
    return d or None


def read_hit(hit: dict) -> dict | None:
    lid = first(hit, "id", "objectID")
    title = hit.get("title") or hit.get("name")
    price = money(first(hit, "sold_price", "soldPrice")) or money(first(hit, "price", "price_i"))
    if not lid or not title or not price:
        return None
    category = hit.get("category_path") or hit.get("category")
    if isinstance(category, dict):
        category = category.get("path") or category.get("name")
    return {"id": str(lid), "title": title, "url": f"{BASE}/listings/{lid}", "image": image_of(hit), "price": price,
            "currency": "USD", "brand_field": _designers(hit), "size": hit.get("size") or None,
            "category_hint": category if isinstance(category, str) else None,
            "sold_at": to_iso(first(hit, "sold_at", "soldAt", "sold_at_i", "updated_at"))}


class GrailedSold(Source):
    key = "grailed"
    label = "Grailed sold"
    region = "US"
    currency = "USD"
    active = False
    sold = True
    market = "grailed"
    gap = 2.0

    def __init__(self, debug=None):
        super().__init__(debug)
        self._creds: tuple[str, str] | None = None
        self._lookup_failed: str | None = None

    def _credentials(self) -> tuple[str, str]:
        if self._creds:
            return self._creds
        if self._lookup_failed:  # looked once this scan already: don't download Grailed's scripts again per brand
            raise RuntimeError(self._lookup_failed)
        scripts: list[str] = []
        for path in ("/", "/sold"):
            r = self.http.get(BASE + path, ok_statuses=(404,))
            if r.status_code != 200:
                continue
            if found := find_credentials(r.text):
                self._creds = found
                return found
            scripts += [urljoin(BASE, s) for s in _SCRIPT.findall(r.text) if urljoin(BASE, s) not in scripts]
        # Not in the page: look through the site's own scripts, app and search bundles first.
        scripts.sort(key=lambda s: (not re.search(r"_app|main|search|algolia|common|shared", s), len(s)))
        own = [s for s in scripts if s.startswith(BASE) or "grailed" in s][:MAX_SCRIPTS]
        for src in own:
            r = self.http.get(src, ok_statuses=(404,))
            if r.status_code == 200 and (found := find_credentials(r.text)):
                self._creds = found
                return found
        self.sample("no search key found; scripts looked at: " + " ".join(own), "")
        self._lookup_failed = f"couldn't find Grailed's search key (looked at the home page and {len(own)} scripts)"
        raise RuntimeError(self._lookup_failed)

    def search_sold(self, query: str) -> list[dict]:
        """The same multi-index query Grailed's website sends, against the sold-listings index."""
        app, key = self._credentials()
        body = {"requests": [{"indexName": SOLD_INDEX,
                              "params": urlencode({"query": query, "hitsPerPage": 200, "page": 0, "filters": ""})}]}
        r = self.http.post(f"https://{app.lower()}-dsn.algolia.net/1/indexes/*/queries", json=body,
                           headers={"X-Algolia-Application-Id": app, "X-Algolia-API-Key": key,
                                    "Accept": "application/json", "Origin": BASE, "Referer": BASE + "/"})
        results = r.json().get("results") or [{}]
        hits = results[0].get("hits")
        if hits is None:
            self.sample(f"no hits for {query!r}", r.text)
            return []
        return [x for x in (read_hit(h) for h in hits) if x]
