"""Yahoo! Auctions Japan (auctions.yahoo.co.jp): newest listings, auctions ending soon, and ended
auctions (落札相場) for sold prices. Reads the public search pages; no account needed."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from .base import JST, Source, iso, json_blobs, money, now, to_iso, walk, first, image_of

BASE = "https://auctions.yahoo.co.jp"
AUCTION_ID = re.compile(r"/jp/auction/([a-zA-Z]?\d{6,12})")
LEFT = re.compile(r"(\d+)\s*(日|時間|分|秒)")
ENDED = re.compile(r"(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{2})")


def item_url(aid: str) -> str:
    return f"{BASE}/jp/auction/{aid}"


def _ends_from_left(text: str) -> str | None:
    m = LEFT.search(text or "")
    if not m:
        return None
    n, unit = int(m.group(1)), m.group(2)
    delta = {"日": timedelta(days=n), "時間": timedelta(hours=n), "分": timedelta(minutes=n), "秒": timedelta(seconds=n)}[unit]
    return iso(now() + delta)


def _ended_at(text: str) -> str | None:
    """"12/07 21:13" (Japan time, year left out) → ISO."""
    m = ENDED.search(text or "")
    if not m:
        return None
    mo, d, h, mi = map(int, m.groups())
    t = now().astimezone(JST)
    try:
        dt = datetime(t.year, mo, d, h, mi, tzinfo=JST)
    except ValueError:
        return None
    if dt > t + timedelta(days=1):
        dt = dt.replace(year=t.year - 1)
    return iso(dt)


def _prices(card) -> dict:
    """{"現在": 1000, "即決": 5000, "落札": 4200} from a result card's price blocks."""
    out = {}
    for block in card.select(".Product__price"):
        label = block.select_one(".Product__label")
        value = block.select_one(".Product__priceValue")
        v = money(value.get_text()) if value else None
        if v is not None:
            out[(label.get_text(strip=True) if label else "") or f"p{len(out)}"] = v
    return out


def _from_card(card, sold: bool) -> dict | None:
    link = card.select_one("a.Product__titleLink") or card.select_one("a[href*='/jp/auction/']")
    if not link:
        return None
    m = AUCTION_ID.search(link.get("href", ""))
    data = {}
    for el in [card, *card.select("[data-auction-id]")]:
        for k, v in el.attrs.items():
            if k.startswith("data-auction-"):
                data.setdefault(k[len("data-auction-"):], v)
    aid = data.get("id") or (m.group(1) if m else None)
    if not aid:
        return None
    title = data.get("title") or link.get("title") or link.get_text(" ", strip=True)
    img_el = card.select_one("img")
    image = data.get("img") or (img_el and (img_el.get("src") or img_el.get("data-src")))
    prices = _prices(card)
    current = money(data.get("price")) or prices.get("現在") or prices.get("落札") or next(iter(prices.values()), None)
    buy_now = money(data.get("buynowprice")) or prices.get("即決")
    bids_el = card.select_one(".Product__bid")
    time_el = card.select_one(".Product__time")
    time_text = time_el.get_text(" ", strip=True) if time_el else ""
    text = card.get_text(" ", strip=True)
    if current is None:
        return None
    item = {
        "id": aid, "title": title, "url": item_url(aid), "image": image, "price": current, "currency": "JPY",
        "auction": True, "buy_now": buy_now if buy_now and buy_now != current else None,
        "bids": int(money(bids_el.get_text()) or 0) if bids_el else None,
        "free_ship": "送料無料" in text,
    }
    if sold:
        item["sold_at"] = _ended_at(time_text) or to_iso(data.get("endtime"))
    else:
        item["ends_at"] = to_iso(data.get("endtime")) or _ends_from_left(time_text)
        if buy_now and buy_now == current and not item["bids"]:
            item["auction"] = False  # fixed-price listing (定額)
    return item


def _generic(soup, sold: bool) -> list[dict]:
    """Fallback for unfamiliar markup: every auction link, read from the smallest block around it."""
    out = {}
    for a in soup.select("a[href*='/jp/auction/']"):
        m = AUCTION_ID.search(a.get("href", ""))
        if not m or m.group(1) in out:
            continue
        aid, card = m.group(1), a
        for _ in range(6):
            if card.parent is None:
                break
            card = card.parent
            ids = {AUCTION_ID.search(x.get("href", "")).group(1) for x in card.select("a[href*='/jp/auction/']")
                   if AUCTION_ID.search(x.get("href", ""))}
            if len(ids) > 1:
                break
            if "円" in card.get_text():
                text = card.get_text(" ", strip=True)
                img = card.select_one("img")
                title = a.get_text(" ", strip=True) or (img.get("alt") if img else "")
                pm = re.search(r"(現在|即決|落札)?\s*([\d,]+)\s*円", text)
                if not title or not pm:
                    break
                out[aid] = {"id": aid, "title": title, "url": item_url(aid), "currency": "JPY", "auction": True,
                            "image": img and (img.get("src") or img.get("data-src")), "price": money(pm.group(2)),
                            "free_ship": "送料無料" in text,
                            ("sold_at" if sold else "ends_at"): _ended_at(text) if sold else _ends_from_left(text)}
                break
    return list(out.values())


def _from_json(html: str) -> list[dict]:
    out = {}
    for blob in json_blobs(html):
        for d in walk(blob):
            aid = first(d, "auctionId", "auctionID", "aID")
            title = first(d, "title", "auctionTitle", "name")
            price = money(first(d, "price", "currentPrice", "bidPrice", "winPrice"))
            if not (aid and title and price) or not AUCTION_ID.search(f"/jp/auction/{aid}"):
                continue
            out[aid] = {"id": str(aid), "title": title, "url": item_url(str(aid)), "currency": "JPY", "auction": True,
                        "image": image_of(d), "price": price, "buy_now": money(first(d, "buyNowPrice", "bidOrBuyPrice")),
                        "bids": first(d, "bids", "bidCount"), "ends_at": to_iso(first(d, "endTime", "endtime"))}
    return list(out.values())


def parse(html: str, sold: bool = False) -> tuple[list[dict], str]:
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select("li.Product")
    items = [x for x in (_from_card(c, sold) for c in cards) if x]
    if items:
        return items, "cards"
    items = _from_json(html)
    if items:
        return items, "json"
    return _generic(soup, sold), "links"


class YahooAuctions(Source):
    key = "yahoo_auctions"
    label = "Yahoo! Auctions"
    region = "JP"
    currency = "JPY"
    sold = True
    gap = 3.0
    lang = "ja-JP,ja;q=0.9,en;q=0.6"

    def __init__(self, debug=None):
        super().__init__(debug)
        self._cats: dict[str, list[str]] = {}

    def queries(self, brand: dict) -> list[str]:
        """A brand can keep its searches to Yahoo! categories ("yahoo_categories": [23000, 23140] is Fashion and
        Accessories & watches), for a name that also means something else: アンダーカバー is a car part too."""
        qs = super().queries(brand)
        for q in qs:
            self._cats[q] = [str(c) for c in brand.get("yahoo_categories") or []]
        return qs

    def _get(self, path: str, query: str, sort: str, order: str, sold: bool) -> list[dict]:
        items: dict[str, dict] = {}
        for cat in self._cats.get(query) or [None]:
            params = {"p": query, "ei": "utf-8", "n": 50, "s1": sort, "o1": order, "b": 1}
            if cat:
                params["auccat"] = cat
            url = f"{BASE}/{path}?" + urlencode(params)
            html = self.http.get(url).text
            got, how = parse(html, sold)
            if not got and "見つかりませんでした" not in html and "該当する商品はありません" not in html:
                self.sample(f"no items read ({how}) from {url}", html)
            for it in got:
                items.setdefault(it["id"], it)
        return list(items.values())

    def search(self, query: str) -> list[dict]:
        return self._get("search/search", query, "new", "d", False)

    def ending_soon(self, query: str) -> list[dict]:
        return self._get("search/search", query, "end", "a", False)

    def search_sold(self, query: str) -> list[dict]:
        return self._get("closedsearch/closedsearch", query, "end", "d", True)
