"""Money: yen → dollars, what a piece costs you delivered, sold-price medians per brand and item type
(and per season when there are enough), and how far under that market a listing is."""
from __future__ import annotations

import statistics
from collections import defaultdict

import requests

TIER_RANK = {"good": 1, "great": 2, "insane": 3}


def fetch_usd_per_jpy() -> tuple[float, str] | None:
    """Today's rate from the European Central Bank (via Frankfurter), or another free source."""
    for url, name in (("https://api.frankfurter.app/latest?from=USD&to=JPY", "ECB via frankfurter.app"),
                      ("https://api.frankfurter.dev/v1/latest?base=USD&symbols=JPY", "ECB via frankfurter.dev"),
                      ("https://open.er-api.com/v6/latest/USD", "open.er-api.com")):
        try:
            jpy = float(requests.get(url, timeout=15).json()["rates"]["JPY"])
        except Exception:  # noqa: BLE001 - any failure: try the next source
            continue
        if 50 < jpy < 400:
            return 1 / jpy, name
    return None


def landed_usd(item: dict, fees: dict, usd_per_jpy: float) -> float:
    """Dollars to get it to your door. Japan: item + domestic shipping + payment and proxy fees +
    international shipping for that kind of item + US import duty. US: item (with the site's buyer fee
    when it shows one) + shipping."""
    if item["currency"] == "JPY":
        yen = item["price"] + (0 if item.get("free_ship") else fees["jp_domestic_shipping_jpy"])
        usd = yen * usd_per_jpy * (1 + fees["payment_fee_pct"] / 100) + fees["proxy_fee_usd"]
        ship = fees["intl_shipping_usd"]
        usd += ship.get(item.get("category"), ship.get("default", 30))
        usd += item["price"] * usd_per_jpy * fees["import_duty_pct"] / 100
        return round(usd, 2)
    base = item.get("fees_included") or item["price"]
    return round(base + (0 if item.get("free_ship") else fees["us_shipping_usd"]), 2)


def _stats(prices: list[float]) -> dict:
    xs = sorted(prices)
    n = len(xs)

    def q(p: float) -> float:
        return xs[min(n - 1, max(0, round(p * (n - 1))))]

    return {"median": round(statistics.median(xs)), "n": n, "low": round(q(0.25)), "high": round(q(0.75))}


MARKETS = {"grailed": "Grailed", "us": "US", "jp": "Japan"}


class Market:
    """Sold prices grouped by (brand, item type, market) and (brand, item type, season, market), where the
    market is "grailed", "us" (Mercari US, eBay) or "jp" (Yahoo! closed auctions, Mercari Japan)."""

    def __init__(self, comps: list[dict]):
        groups, seasons = defaultdict(list), defaultdict(list)
        for c in comps:
            if c["category"] == "other":
                continue
            groups[(c["brand"], c["category"], c["ref"])].append(c["price_usd"])
            if c.get("season"):
                seasons[(c["brand"], c["category"], c["season"], c["ref"])].append(c["price_usd"])
        self.groups = {k: _stats(v) for k, v in groups.items()}
        self.seasons = {k: _stats(v) for k, v in seasons.items() if len(v) >= 2}

    def reference(self, item: dict, min_comps: int, order=("grailed", "us", "jp")) -> tuple[str, dict, bool] | None:
        """The first market in `order` with enough sales: Grailed, then other US sales, then Japan's.
        Within a market, a season match (same brand, type and season) beats the type as a whole."""
        b, c, se = item["brand"], item["category"], item.get("season")
        if c == "other":
            return None
        for ref in order:
            if se and (st := self.seasons.get((b, c, se, ref))):
                return ref, st, True
            st = self.groups.get((b, c, ref))
            if st and st["n"] >= min_comps:
                return ref, st, False
        return None

    def table(self) -> dict:
        """{brand: {type: {"grailed": stats, "us": stats, "jp": stats}}} for the site's market page."""
        out: dict = {}
        for (b, c, r), st in sorted(self.groups.items()):
            out.setdefault(b, {}).setdefault(c, {})[r] = st
        return out


def score(item: dict, market: Market, settings: dict) -> None:
    """Sets item["market"], ["ratio"] (what you'd pay ÷ market median) and ["tier"]."""
    ref = market.reference(item, settings["min_comps"], settings.get("market_order") or ("grailed", "us", "jp"))
    item["market"] = item["ratio"] = item["tier"] = None
    item.pop("check", None)
    if not ref:
        return
    where, st, by_season = ref
    # Against US sold prices (Grailed or others) count what it costs you delivered; against Japan's,
    # compare like with like.
    cost = item["price_usd"] if where == "jp" else item["landed_usd"]
    if not st["median"]:
        return
    ratio = cost / st["median"]
    tiers = settings["tiers"]
    item["market"] = {"ref": where, "median": st["median"], "n": st["n"], "low": st["low"], "high": st["high"],
                      "season": by_season}
    item["ratio"] = round(ratio, 3)
    item["tier"] = next((t for t in ("insane", "great", "good") if ratio <= tiers[t]), None)
    if ratio < 0.12:
        item["check"] = True  # so cheap it may not be the real thing, or not the whole thing
