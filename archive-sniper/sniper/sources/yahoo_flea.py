"""Yahoo!フリマ (Yahoo! Flea Market, formerly PayPay Flea Market): newest fixed-price listings.
Tries the JSON the site's search page loads, then the search page itself."""
from __future__ import annotations

from urllib.parse import quote, urlencode

from .base import Source, first, image_of, json_blobs, money, to_iso, walk

BASE = "https://paypayfleamarket.yahoo.co.jp"


def item_url(item_id: str) -> str:
    return f"{BASE}/item/{item_id}"


def _items(blob) -> list[dict]:
    out = {}
    for d in walk(blob):
        iid = first(d, "id", "itemId")
        title = first(d, "title", "name", "itemName")
        price = money(first(d, "price", "itemPrice"))
        if not (iid and isinstance(title, str) and price) or isinstance(iid, (dict, list)):
            continue
        status = str(first(d, "itemStatus", "status") or "").upper()
        if status and status not in ("OPEN", "ON_SALE", "1"):
            continue
        out[str(iid)] = {"id": str(iid), "title": title, "url": item_url(str(iid)), "image": image_of(d),
                         "price": price, "currency": "JPY", "free_ship": True,
                         "listed_at": to_iso(first(d, "openTime", "createdAt", "created", "updateTime")),
                         "brand_field": first(d, "brandName") or None}
    return list(out.values())


class YahooFlea(Source):
    key = "yahoo_flea"
    label = "Yahoo! Flea Market"
    region = "JP"
    currency = "JPY"
    gap = 2.5
    lang = "ja-JP,ja;q=0.9,en;q=0.6"

    def search(self, query: str) -> list[dict]:
        api = f"{BASE}/api/v1/search?" + urlencode({"query": query, "results": 100, "imageShape": "square",
                                                   "sort": "openTime", "order": "desc", "webp": "false"})
        r = self.http.get(api, headers={"Accept": "application/json", "Referer": f"{BASE}/search/{quote(query)}"},
                          ok_statuses=(400, 404))
        if r.status_code == 200 and "json" in r.headers.get("content-type", ""):
            items = _items(r.json())
            if items:
                return items
            self.sample(f"api reply without items for {query!r}", r.text)
        page = f"{BASE}/search/{quote(query)}?" + urlencode({"sort": "openTime", "order": "desc", "open": 1})
        html = self.http.get(page).text
        items = [x for blob in json_blobs(html) for x in _items(blob)]
        if not items:
            self.sample(f"no items read from {page} (api said {r.status_code})", html)
        return items
