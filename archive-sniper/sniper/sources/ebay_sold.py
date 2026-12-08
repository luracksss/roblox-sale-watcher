"""eBay US sold listings: a market-price reference only (what pieces actually sold for)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from .base import Source, iso, money

BASE = "https://www.ebay.com"
ITEM = re.compile(r"/itm/(?:[^/?#]+/)?(\d{9,15})")
SOLD = re.compile(r"Sold\s+([A-Z][a-z]{2})\s+(\d{1,2}),\s+(\d{4})")
PRICE = re.compile(r"\$\s?([\d,]+\.\d{2})")


def _sold_at(text: str) -> str | None:
    m = SOLD.search(text)
    if not m:
        return None
    try:
        return iso(datetime.strptime(" ".join(m.groups()), "%b %d %Y").replace(tzinfo=timezone.utc))
    except ValueError:
        return None


def parse(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    out = {}
    for card in soup.select("li.s-item, li.s-card, li[data-listingid], div.s-item"):
        link = card.select_one("a[href*='/itm/']")
        m = ITEM.search(link.get("href", "")) if link else None
        if not m or m.group(1) == "123456":
            continue
        title_el = card.select_one(".s-item__title, .s-card__title, [role=heading]")
        title = (title_el.get_text(" ", strip=True) if title_el else link.get_text(" ", strip=True))
        title = re.sub(r"^(New Listing|NEW LISTING)\s*", "", title).replace("Opens in a new window or tab", "").strip()
        price_el = card.select_one(".s-item__price, .s-card__price")
        text = card.get_text(" ", strip=True)
        pm = PRICE.search(price_el.get_text(" ", strip=True) if price_el else text)
        if not title or not pm or title.lower().startswith("shop on ebay"):
            continue
        img = card.select_one("img")
        out[m.group(1)] = {"id": m.group(1), "title": title, "url": f"{BASE}/itm/{m.group(1)}",
                           "image": img and (img.get("src") or img.get("data-src")), "price": money(pm.group(1)),
                           "currency": "USD", "sold_at": _sold_at(text)}
    return list(out.values())


class EbaySold(Source):
    key = "ebay_sold"
    label = "eBay sold"
    region = "US"
    currency = "USD"
    active = False
    sold = True
    gap = 4.0

    def search_sold(self, query: str) -> list[dict]:
        url = f"{BASE}/sch/i.html?" + urlencode({"_nkw": query, "LH_Sold": 1, "LH_Complete": 1, "_sop": 13, "_ipg": 120})
        html = self.http.get(url).text
        items = parse(html)
        if not items:
            self.sample(f"no sold items read from {url}", html)
        return items
