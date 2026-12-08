"""Vinted US (www.vinted.com): newest listings. Opens the home page first for the anonymous visitor
cookie the site's own catalog requests need. Vinted doesn't show sold items, so it gives no comps."""
from __future__ import annotations

from urllib.parse import quote

from .base import Source, from_epoch, money

BASE = "https://www.vinted.com"


class VintedUS(Source):
    key = "vinted_us"
    label = "Vinted US"
    region = "US"
    currency = "USD"
    gap = 3.0

    def __init__(self, debug=None):
        super().__init__(debug)
        self._warm = False

    def search(self, query: str) -> list[dict]:
        if not self._warm:
            self.http.get(BASE + "/")
            self._warm = True
        r = self.http.get(f"{BASE}/api/v2/catalog/items",
                          params={"page": 1, "per_page": 60, "search_text": query, "order": "newest_first"},
                          headers={"Accept": "application/json, text/plain, */*",
                                   "Referer": f"{BASE}/catalog?search_text={quote(query)}&order=newest_first"})
        data = r.json()
        if "items" not in data:
            self.sample(f"no 'items' for {query!r}", r.text)
        out = []
        for x in data.get("items") or []:
            price = money(x.get("price"))
            total = money(x.get("total_item_price"))
            if not x.get("id") or not price:
                continue
            photo = x.get("photo") or {}
            thumbs = {t.get("type"): t.get("url") for t in photo.get("thumbnails") or [] if isinstance(t, dict)}
            url = x.get("url") or f"/items/{x['id']}"
            out.append({
                "id": str(x["id"]), "title": x.get("title") or "", "url": url if url.startswith("http") else BASE + url,
                "image": thumbs.get("thumb310x430") or photo.get("url"), "price": price, "currency": "USD",
                "fees_included": total if total and total > price else None,
                "brand_field": x.get("brand_title") or None, "size": x.get("size_title") or None,
                "listed_at": from_epoch((photo.get("high_resolution") or {}).get("timestamp")),
            })
        return out
