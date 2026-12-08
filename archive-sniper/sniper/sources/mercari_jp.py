"""Mercari Japan (jp.mercari.com): newest listings and sold listings, through the same search API
the Mercari website calls. Like the website, each request carries a DPoP proof signed with a key
made fresh for this scan; no account needed."""
from __future__ import annotations

import base64
import json
import time
import uuid

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from .base import Source, money, to_iso

API = "https://api.mercari.jp/v2/entities:search"


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def item_url(item_id: str, shops: bool = False) -> str:
    return f"https://jp.mercari.com/shops/product/{item_id}" if shops else f"https://jp.mercari.com/item/{item_id}"


class MercariJP(Source):
    key = "mercari_jp"
    label = "Mercari Japan"
    region = "JP"
    currency = "JPY"
    sold = True
    gap = 2.5
    lang = "ja-JP,ja;q=0.9,en;q=0.6"

    def __init__(self, debug=None):
        super().__init__(debug)
        self._key = ec.generate_private_key(ec.SECP256R1())
        self._uuid = str(uuid.uuid4())
        n = self._key.public_key().public_numbers()
        self._jwk = {"crv": "P-256", "kty": "EC", "x": _b64(n.x.to_bytes(32, "big")), "y": _b64(n.y.to_bytes(32, "big"))}
        self.http.s.headers.update({"X-Platform": "web", "Accept": "application/json, text/plain, */*",
                                    "Origin": "https://jp.mercari.com", "Referer": "https://jp.mercari.com/"})

    def _dpop(self, url: str, method: str = "POST") -> str:
        header = {"typ": "dpop+jwt", "alg": "ES256", "jwk": self._jwk}
        payload = {"iat": int(time.time()), "jti": str(uuid.uuid4()), "htu": url, "htm": method, "uuid": self._uuid}
        signing_input = ".".join(_b64(json.dumps(p, separators=(",", ":")).encode()) for p in (header, payload))
        r, s = decode_dss_signature(self._key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256())))
        return signing_input + "." + _b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))

    def _search(self, query: str, status: list[str]) -> list[dict]:
        body = {
            "userId": "", "config": {"responseToggles": ["QUERY_SUGGESTION_WEB_1"]}, "pageSize": 120, "pageToken": "",
            "searchSessionId": uuid.uuid4().hex, "source": "BaseSerp", "indexRouting": "INDEX_ROUTING_UNSPECIFIED",
            "thumbnailTypes": [],
            "searchCondition": {
                "keyword": query, "excludeKeyword": "", "sort": "SORT_CREATED_TIME", "order": "ORDER_DESC",
                "status": status, "sizeId": [], "categoryId": [], "brandId": [], "sellerId": [], "priceMin": 0,
                "priceMax": 0, "itemConditionId": [], "shippingPayerId": [], "shippingFromArea": [], "shippingMethod": [],
                "colorId": [], "hasCoupon": False, "attributes": [], "itemTypes": [], "skuIds": [], "shopIds": [],
                "excludeShippingMethodIds": [],
            },
            "serviceFrom": "suruga", "withItemBrand": True, "withItemSize": False, "withItemPromotions": True,
            "withItemSizes": True, "withShopname": False, "useDynamicAttribute": True, "withSuggestedItems": True,
            "withOfferPricePromotion": True, "withProductSuggest": True, "withParentProducts": False,
            "withProductArticles": True, "withSearchConditionId": False, "withAuction": True,
            "laplaceDeviceUuid": uuid.uuid4().hex,
        }
        r = self.http.post(API, json=body, headers={"DPoP": self._dpop(API), "Content-Type": "application/json"})
        data = r.json()
        raw = data.get("items")
        if raw is None:
            self.sample(f"no 'items' in reply for {query!r}", r.text)
            return []
        sold = "STATUS_SOLD_OUT" in status
        out = []
        for x in raw:
            price = money(x.get("price"))
            if not x.get("id") or not price or price >= 9_999_999 or x.get("isNoPrice"):
                continue
            shops = x.get("itemType") == "ITEM_TYPE_BEYOND"
            brand = x.get("itemBrand") or {}
            auction = x.get("auction") or None
            thumbs = x.get("thumbnails") or []
            sizes = x.get("itemSizes") or []
            item = {
                "id": x["id"], "title": x.get("name") or "", "url": item_url(x["id"], shops),
                "image": thumbs[0] if thumbs else None, "price": price, "currency": "JPY",
                "brand_field": " ".join(filter(None, (brand.get("name"), brand.get("subName")))) or None,
                "size": (sizes[0] or {}).get("name") if sizes else None,
                "free_ship": str(x.get("shippingPayerId")) == "2",
                "shops": shops,
            }
            if auction:
                item.update(auction=True, bids=int(money(auction.get("totalBid")) or 0),
                            price=money(auction.get("highestBid")) or price,
                            ends_at=to_iso(auction.get("bidDeadline")))
            if sold:
                item["sold_at"] = to_iso(x.get("updated"))
            else:
                item["listed_at"] = to_iso(x.get("created"))
            out.append(item)
        return out

    def search(self, query: str) -> list[dict]:
        return self._search(query, ["STATUS_ON_SALE"])

    def search_sold(self, query: str) -> list[dict]:
        return self._search(query, ["STATUS_SOLD_OUT", "STATUS_TRADING"])
