"""Mercari US (www.mercari.com): newest and sold listings. Gets an anonymous visitor token the way the
website does (/v1/initialize), then asks the site's search API; falls back to the search page."""
from __future__ import annotations

import json
from urllib.parse import urlencode

from .base import Source, first, image_of, json_blobs, money, to_iso, walk

BASE = "https://www.mercari.com"
QUERY = (
    "query searchFacetQuery($criteria: SearchInput!) { search(criteria: $criteria) { "
    "itemsList { id name status price originalPrice photos { imageUrl thumbnail } brand { name } "
    "itemSize { name } updated created } nextKey count } }"
)


def item_url(item_id: str) -> str:
    return f"{BASE}/us/item/{item_id}/"


def _cents(v) -> float | None:
    """Mercari US sends prices in cents."""
    n = money(v)
    return round(n / 100, 2) if n is not None else None


def _from_api(x: dict, sold: bool) -> dict | None:
    if not x.get("id") or x.get("price") is None:
        return None
    photos = x.get("photos") or []
    p0 = photos[0] if photos else {}
    item = {"id": x["id"], "title": x.get("name") or "", "url": item_url(x["id"]),
            "image": (p0.get("thumbnail") or p0.get("imageUrl")) if isinstance(p0, dict) else None,
            "price": _cents(x["price"]), "currency": "USD",
            "brand_field": (x.get("brand") or {}).get("name"), "size": (x.get("itemSize") or {}).get("name")}
    item["sold_at" if sold else "listed_at"] = to_iso(x.get("updated") if sold else x.get("created"))
    return item


def _from_page(html: str, sold: bool) -> list[dict]:
    out = {}
    for blob in json_blobs(html):
        for d in walk(blob):
            iid = first(d, "id", "itemId")
            name = first(d, "name", "title")
            if not (isinstance(iid, str) and iid.startswith("m") and isinstance(name, str)) or "price" not in d:
                continue
            price = d["price"]
            usd = _cents(price) if isinstance(price, int) else money(price)
            if not usd:
                continue
            out[iid] = {"id": iid, "title": name, "url": item_url(iid), "image": image_of(d), "price": usd,
                        "currency": "USD", "brand_field": (d.get("brand") or {}).get("name") if isinstance(d.get("brand"), dict) else None,
                        ("sold_at" if sold else "listed_at"): to_iso(first(d, "updated" if sold else "created"))}
    return list(out.values())


class MercariUS(Source):
    key = "mercari_us"
    label = "Mercari US"
    region = "US"
    currency = "USD"
    sold = True
    gap = 3.0

    def __init__(self, debug=None):
        super().__init__(debug)
        self._token = None
        self._api_ok = True

    def _auth(self) -> str | None:
        if self._token is None:
            r = self.http.get(f"{BASE}/v1/initialize", headers={"Accept": "application/json"}, ok_statuses=(404,))
            try:
                self._token = r.json().get("accessToken") or ""
            except ValueError:
                self._token = ""
                self.sample("initialize gave no JSON", r.text)
        return self._token or None

    def _api(self, query: str, sold: bool) -> list[dict] | None:
        token = self._auth()
        if not token or not self._api_ok:
            return None
        variables = {"criteria": {"offset": 0, "soldItemsOffset": 0, "promotedItemsOffset": 0, "sortBy": 2, "length": 60,
                                  "query": query, "itemConditions": [], "shippingPayerIds": [], "sizeGroupIds": [],
                                  "sizeIds": [], "itemStatuses": [2, 3] if sold else [1], "customFacets": [], "facets": [],
                                  "authenticities": [], "deliveryType": "all", "state": None, "locale": None,
                                  "shopPageUri": None, "withCouponOnly": None}}
        params = {"operationName": "searchFacetQuery", "variables": json.dumps(variables), "query": QUERY}
        r = self.http.get(f"{BASE}/v1/api?" + urlencode(params), ok_statuses=(400,),
                          headers={"Authorization": f"Bearer {token}", "apollo-require-preflight": "true",
                                   "Accept": "application/json", "Referer": f"{BASE}/search/"})
        try:
            data = r.json()
        except ValueError:
            data = {}
        found = ((data.get("data") or {}).get("search") or {}).get("itemsList")
        if found is None:
            self._api_ok = False  # don't repeat a request the site rejects
            self.sample(f"search API answered {r.status_code} without items", r.text)
            return None
        return [x for x in (_from_api(i, sold) for i in found) if x]

    def _page(self, query: str, sold: bool) -> list[dict]:
        params = {"keyword": query, "sortBy": 2}
        if sold:
            params["itemStatuses"] = "2"
        url = f"{BASE}/search/?" + urlencode(params)
        html = self.http.get(url).text
        items = _from_page(html, sold)
        if not items:
            self.sample(f"no items read from {url}", html)
        return items

    def search(self, query: str) -> list[dict]:
        found = self._api(query, False)
        return found if found is not None else self._page(query, False)

    def search_sold(self, query: str) -> list[dict]:
        found = self._api(query, True)
        return found if found is not None else self._page(query, True)
