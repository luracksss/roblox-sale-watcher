"""What every marketplace reader shares: the Source base class and small parsing helpers.

A reader returns plain dicts:
  id, title, url, image, price (in the site's currency), currency,
  and when known: listed_at, sold_at, ends_at (ISO UTC), auction (bool), bids, buy_now, free_ship,
  brand_field (the site's own brand tag), size.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from ..net import Fetcher

JST = timezone(timedelta(hours=9))


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime | None) -> str | None:
    return d.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def from_epoch(v) -> str | None:
    """Epoch seconds or milliseconds (number or digit string) → ISO."""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    if n <= 0:
        return None
    if n > 1e12:
        n /= 1000
    return iso(datetime.fromtimestamp(n, timezone.utc))


def to_iso(v) -> str | None:
    """Epoch or ISO text → ISO UTC."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().isdigit()):
        return from_epoch(v)
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    return iso(d if d.tzinfo else d.replace(tzinfo=timezone.utc))


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def money(v) -> float | None:
    """"12,000円", "$1,234.00", "45.0", {"amount": "45.0"} or 12000 → number."""
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get("amount") or v.get("value") or v.get("price")
    if isinstance(v, (int, float)):
        return float(v)
    m = _NUM.search(str(v))
    return float(m.group(0).replace(",", "")) if m else None


def json_blobs(html: str) -> list:
    """JSON embedded in a page: __NEXT_DATA__, application/json and ld+json scripts, window.__X__ = {...}."""
    out = []
    for m in re.finditer(r"<script[^>]*type=\"application/(?:ld\+)?json\"[^>]*>(.*?)</script>", html, re.S | re.I):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    for m in re.finditer(r"window\.__[A-Za-z0-9_]+__\s*=\s*(\{.*?\});?\s*</script>", html, re.S):
        try:
            out.append(json.loads(m.group(1)))
        except ValueError:
            pass
    return out


def walk(obj):
    """Every dict inside a JSON value."""
    stack = [obj]
    while stack:
        o = stack.pop()
        if isinstance(o, dict):
            yield o
            stack.extend(o.values())
        elif isinstance(o, list):
            stack.extend(o)


def first(d: dict, *keys):
    for k in keys:
        v = d.get(k)
        if v not in (None, "", [], {}):
            return v
    return None


def image_of(d: dict) -> str | None:
    """The first picture URL in a listing-like dict, wherever the site keeps it."""
    for k in ("thumbnailImageUrl", "thumbnailUrl", "thumbnail", "imageUrl", "image", "img", "cover_photo", "photo", "photos",
              "thumbnails", "images", "imageUrls", "itemImage"):
        v = d.get(k)
        while isinstance(v, list) and v:
            v = v[0]
        if isinstance(v, dict):
            v = first(v, "url", "imageUrl", "thumbnail", "src", "full_size_url")
        if isinstance(v, str) and v.startswith(("http", "//")):
            return "https:" + v if v.startswith("//") else v
    return None


class Source:
    key = ""
    label = ""
    region = "US"          # where the listing is: JP listings get proxy-buying costs added
    currency = "USD"
    active = True          # finds listings for sale
    sold = False           # finds sold prices for the market comparison
    market = ""            # which market those sold prices count for: "grailed", "us" or "jp" (default: by region)
    gap = 2.5              # seconds between requests to this site
    lang = "en-US,en;q=0.9"

    def __init__(self, debug: list | None = None):
        self.market = self.market or ("jp" if self.region == "JP" else "us")
        self.debug = debug
        self.http = Fetcher(self.key, self.gap, self.lang, debug)

    def queries(self, brand: dict) -> list[str]:
        if self.region == "JP":
            q = brand.get("search_jp") or brand.get("search_en")
        else:
            q = brand.get("search_en")
        return list(q or [brand["name"]])

    def search(self, query: str) -> list[dict]:
        """Newest listings for sale."""
        raise NotImplementedError

    def ending_soon(self, query: str) -> list[dict]:
        """Auctions about to end (only auction sites)."""
        return []

    def search_sold(self, query: str) -> list[dict]:
        """Recently sold listings, with sold_at when the site shows it."""
        raise NotImplementedError

    def sample(self, what: str, text: str) -> None:
        """Keep a piece of a page we couldn't read, for debugging (test runs only)."""
        if self.debug is not None:
            self.debug.append({"source": self.key, "error": what, "body": text[:20000]})
