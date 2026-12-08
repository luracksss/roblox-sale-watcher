"""One scan: every enabled marketplace × every enabled brand in brands.json → data/deals.json,
plus Discord alerts for the best new deals.

Runs on GitHub Actions every 15 minutes (see .github/workflows/archive-sniper.yml), or by hand:
    pip install -r requirements.txt && python -m sniper
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import market as mk
from . import notify
from .net import Blocked
from .sources import ALL_SOURCES
from .sources.base import iso, now
from .textutil import (COLLAB, Text, archive_signal, category, category_from_hint, lookalike, other_brands, season,
                       stuffed, tag_fits)

ROOT = Path(__file__).resolve().parent.parent
CONFIG = Path(os.environ.get("SNIPER_CONFIG") or ROOT / "brands.json")
OUT = Path(os.environ.get("SNIPER_OUT") or ROOT / "data" / "deals.json")
DEBUG_OUT = OUT.with_name("debug.json")
FALLBACK_USD_PER_JPY = 1 / 150
SOLD_RETRY_HOURS = 2  # after a site's sold-price lookup fails, wait this long before asking it again

DEFAULTS = {
    "min_price_usd": 15, "keep_days": 7, "max_per_brand": 300, "min_comps": 3, "comps_refresh_hours": 6,
    "market_order": ["grailed", "us", "jp"],
    "tiers": {"insane": 0.4, "great": 0.6, "good": 0.8},
    "alert_tier": "insane", "alert_auction_hours": 6, "max_alerts": 8,
    "fees": {"jp_domestic_shipping_jpy": 900, "proxy_fee_usd": 5, "payment_fee_pct": 4, "import_duty_pct": 15,
             "us_shipping_usd": 8, "intl_shipping_usd": {"default": 30}},
}
# Fields kept from a marketplace's reply, so every scan can re-read old listings with the current rules.
RAW_FIELDS = ("title", "url", "image", "price", "currency", "brand_field", "size", "auction", "bids", "buy_now",
              "ends_at", "listed_at", "sold_at", "free_ship", "fees_included", "shops", "category_hint")


def merged(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = merged(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def brand_sig(b: dict) -> str:
    keys = ("search_en", "search_jp", "match", "exclude", "yahoo_categories")
    return hashlib.sha1(json.dumps([b.get(k) for k in keys], ensure_ascii=False).encode()).hexdigest()[:10]


def short(e: Exception) -> str:
    return f"{type(e).__name__}: {e}"[:240]


# ---- reading a listing --------------------------------------------------------------------------

def read_item(raw: dict, src_key: str, region: str, brand: dict, cfg: dict, settings: dict, usd_per_jpy: float,
              rid: str) -> dict | None:
    """A marketplace result → a listing (or a sold comp), or None when it isn't the brand, is junk,
    a look-alike or too cheap to matter."""
    title = (raw.get("title") or "").strip()
    price = raw.get("price")
    if not title or not price:
        return None
    tag = raw.get("brand_field")
    full, only_title = Text(title, tag), Text(title)
    aliases = brand.get("match") or [brand["name"]]
    if not full.any_name(aliases):
        return None
    if full.any(brand.get("exclude")) or full.any(cfg.get("global_exclude")):
        return None
    if tag and not COLLAB.search(only_title.n) and not tag_fits(tag, brand, cfg.get("brands") or []):
        return None  # the site files it under another brand ("FILA" for "FILA テニスウェア")
    if lookalike(only_title, aliases):
        return None
    others = (cfg.get("_others") or {}).get(brand["name"])
    if stuffed(only_title, aliases, others if others is not None else other_brands(brand, cfg.get("brands") or [])):
        return None
    price_usd = price * usd_per_jpy if raw.get("currency") == "JPY" else float(price)
    if price_usd < settings["min_price_usd"]:
        return None
    found = season(only_title)
    item = {"id": f"{src_key}:{rid}", "source": src_key, "region": region, "brand": brand["name"]}
    item.update({k: raw[k] for k in RAW_FIELDS if raw.get(k) not in (None, "", False)})
    item.update(title=title, price_usd=round(price_usd, 2),
                category=category_from_hint(raw.get("category_hint")) or category(only_title),
                season=found[0] if found else None, archive=archive_signal(only_title, brand, found))
    return item


# ---- one marketplace ----------------------------------------------------------------------------

def scan_source(src, brands: list[dict], due) -> dict:
    res = {"listings": [], "comps": {}, "fetched": {},
           "status": {"label": src.label, "region": src.region, "ok": True, "error": None, "listings": 0, "sold": 0}}
    st = res["status"]
    failures = answered = 0
    last_ok = in_sold = sold_failed = False

    def attempt(fn, *args) -> list[dict]:
        nonlocal failures, answered, last_ok
        last_ok = False
        asked = src.http.count
        try:
            got = fn(*args)
            last_ok = True
            if src.http.count > asked:  # the site answered; a step with nothing to ask doesn't count
                failures = 0
                answered += 1
            return got
        except Blocked:
            raise
        except Exception as e:  # noqa: BLE001 - one bad query shouldn't stop the others
            failures += 1
            st["error"] = short(e)
            print(f"  {src.key}: {short(e)}")
            if src.debug is not None:
                src.debug.append({"source": src.key, "error": short(e), "trace": traceback.format_exc()[-3000:]})
            if failures >= 3:
                raise
            return []

    try:
        for b in brands:
            queries = src.queries(b)
            if src.active:
                for q in queries:
                    for it in attempt(src.search, q):
                        res["listings"].append((b, it))
                for it in attempt(src.ending_soon, queries[0]):
                    res["listings"].append((b, it))
            if src.sold and due(src.key, b):
                in_sold = True
                got = attempt(src.search_sold, queries[0])
                in_sold = False
                if last_ok:
                    res["comps"][b["name"]] = got
                    res["fetched"][b["name"]] = {"at": iso(now()), "sig": brand_sig(b)}
                else:
                    sold_failed = True
    except Blocked as e:
        st.update(ok=False, blocked=True, error=str(e))
        sold_failed = sold_failed or in_sold
    except Exception as e:  # noqa: BLE001
        st.update(ok=False, error=short(e))
        sold_failed = sold_failed or in_sold
    if st["ok"] and st["error"] and not answered:
        st["ok"] = False  # every request it made failed
    # Sold prices failed for every brand tried: the caller waits before asking this site for them again.
    res["sold_failed"] = sold_failed and not res["comps"]
    st["listings"] = len(res["listings"])
    st["sold"] = sum(len(v) for v in res["comps"].values())
    st["requests"] = src.http.count
    return res


# ---- the whole scan -----------------------------------------------------------------------------

def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def write_json(data: dict, path: Path) -> None:
    """Compact, one listing per line (small diffs, easy to skim)."""
    parts = []
    for k, v in data.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            rows = ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in v)
            parts.append(f'"{k}":[\n{rows}\n]')
        else:
            parts.append(f'"{k}":' + json.dumps(v, ensure_ascii=False, separators=(",", ":")))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text("{\n" + ",\n".join(parts) + "\n}\n", encoding="utf-8")
    tmp.replace(path)


def main() -> int:
    cfg = load_json(CONFIG)
    if not cfg.get("brands"):
        print(f"No brands in {CONFIG}")
        return 1
    prev = load_json(OUT)
    settings = merged(DEFAULTS, cfg.get("settings") or {})
    fees = settings["fees"]
    t = now()
    debug: list | None = [] if os.environ.get("SNIPER_DEBUG") == "1" else None
    brands = [b for b in cfg["brands"] if b.get("enabled", True) and b.get("name")]
    cfg["_others"] = {b["name"]: other_brands(b, cfg["brands"]) for b in brands}
    by_name = {b["name"]: b for b in brands}
    enabled = cfg.get("sources") or {}
    sources = [S(debug) for S in ALL_SOURCES if enabled.get(S.key, True)]
    labels = {S.key: S.label for S in ALL_SOURCES}

    # Exchange rate, refreshed twice a day.
    fx = prev.get("fx") or {}
    fx_at = parse_iso(fx.get("at"))
    if not fx.get("usd_per_jpy") or not fx_at or t - fx_at > timedelta(hours=12):
        got = mk.fetch_usd_per_jpy()
        if got:
            fx = {"usd_per_jpy": got[0], "jpy_per_usd": round(1 / got[0], 2), "at": iso(t), "from": got[1]}
    usd_per_jpy = fx.get("usd_per_jpy") or FALLBACK_USD_PER_JPY
    if not fx.get("usd_per_jpy"):
        fx = {"usd_per_jpy": usd_per_jpy, "jpy_per_usd": round(1 / usd_per_jpy, 2), "at": None, "from": "fallback"}

    meta = prev.get("meta") or {}
    fetched_meta = meta.get("comps_fetched") or {}
    sold_failed = meta.get("sold_failed") or {}

    def comps_due(src_key: str, b: dict) -> bool:
        failed_at = parse_iso(sold_failed.get(src_key))
        if failed_at and t - failed_at < timedelta(hours=SOLD_RETRY_HOURS) and debug is None:
            return False  # it failed a moment ago: don't hammer it every 15 minutes (test runs always retry)
        f = (fetched_meta.get(src_key) or {}).get(b["name"]) or {}
        at = parse_iso(f.get("at"))
        return not at or f.get("sig") != brand_sig(b) or t - at > timedelta(hours=settings["comps_refresh_hours"])

    print(f"Scanning {len(brands)} brands on {len(sources)} sites…")
    with ThreadPoolExecutor(max_workers=max(1, len(sources))) as pool:
        results = dict(zip([s.key for s in sources], pool.map(lambda s: scan_source(s, brands, comps_due), sources)))

    # Sold comps: replace what was fetched this scan, keep the rest.
    comps_raw = [c for c in prev.get("comps") or []
                 if c.get("brand") in by_name and enabled.get(c.get("source"), True)
                 and c.get("brand") not in results.get(c.get("source"), {}).get("comps", {})]
    for key, res in results.items():
        if res.get("sold_failed"):
            sold_failed[key] = iso(t)
        elif res["comps"]:
            sold_failed.pop(key, None)
        for brand_name, items in res["comps"].items():
            comps_raw += [{**{k: it.get(k) for k in RAW_FIELDS if k != "image"}, "id": f"{key}:{it['id']}",
                           "source": key, "brand": brand_name} for it in items[:120]]
            fetched_meta.setdefault(key, {})[brand_name] = res["fetched"][brand_name]
    region_of = {S.key: S.region for S in ALL_SOURCES}
    ref_of = {S.key: getattr(S, "market", "") or ("jp" if S.region == "JP" else "us") for S in ALL_SOURCES}
    comps, seen = [], set()
    for c in comps_raw:
        b = by_name.get(c["brand"])
        if not b or c["id"] in seen:
            continue
        item = read_item(c, c["source"], region_of.get(c["source"], "US"), b, cfg, settings, usd_per_jpy,
                         c["id"].split(":", 1)[1])
        if item:
            item["ref"] = ref_of.get(c["source"], "us")
            seen.add(c["id"])
            comps.append(item)
    market = mk.Market(comps)

    # Listings: this scan's results, plus earlier ones still within keep_days.
    old = {x["id"]: x for x in prev.get("listings") or []}
    fresh: dict[str, dict] = {}
    for key, res in results.items():
        for b, raw in res["listings"]:
            item = read_item(raw, key, region_of[key], b, cfg, settings, usd_per_jpy, str(raw["id"]))
            if not item or item["id"] in fresh:
                continue
            before = old.get(item["id"])
            item["first_seen"] = (before or {}).get("first_seen") or iso(t)
            item["last_seen"] = iso(t)
            was = max(filter(None, [(before or {}).get("was_price"), (before or {}).get("price")]), default=None)
            if was and item["price"] < was:
                item["was_price"] = was
            fresh[item["id"]] = item
    listings = list(fresh.values())
    keep = timedelta(days=settings["keep_days"])
    for lid, x in old.items():
        if lid in fresh or x.get("brand") not in by_name or not enabled.get(x.get("source"), True):
            continue
        first_seen, ends = parse_iso(x.get("first_seen")), parse_iso(x.get("ends_at"))
        if not first_seen or t - first_seen > keep or (ends and ends < t):
            continue
        item = read_item(x, x["source"], x["region"], by_name[x["brand"]], cfg, settings, usd_per_jpy,
                         lid.split(":", 1)[1])
        if item:
            item.update({k: x[k] for k in ("first_seen", "last_seen", "was_price") if x.get(k)})
            listings.append(item)

    for x in listings:
        x["landed_usd"] = mk.landed_usd(x, fees, usd_per_jpy)
        mk.score(x, market, settings)
    listings.sort(key=lambda x: x["first_seen"], reverse=True)
    capped, per_brand = [], {}
    for x in listings:
        per_brand[x["brand"]] = per_brand.get(x["brand"], 0) + 1
        if per_brand[x["brand"]] <= settings["max_per_brand"]:
            capped.append(x)
    listings = capped

    # Alerts: new deals at or above alert_tier; auctions only when they're about to end.
    alerted = {k: v for k, v in (meta.get("alerted") or {}).items()
               if (parse_iso(v) or t) > t - timedelta(days=14)}
    want = mk.TIER_RANK.get(settings["alert_tier"], 3)
    picks = []
    for x in listings:
        if x["id"] in alerted or mk.TIER_RANK.get(x.get("tier"), 0) < want:
            continue
        if x.get("auction"):
            ends = parse_iso(x.get("ends_at"))
            if not ends or ends - t > timedelta(hours=settings["alert_auction_hours"]):
                continue
        elif t - (parse_iso(x["first_seen"]) or t) > timedelta(hours=3):
            continue
        picks.append(x)
    picks.sort(key=lambda x: x["ratio"])
    webhook = os.environ.get("DISCORD_WEBHOOK", "").strip()
    first_scan = not prev.get("listings")
    sent = 0
    if webhook and picks and not first_scan:
        sent = notify.send(webhook, picks[:settings["max_alerts"]], labels)
    for x in picks:
        alerted[x["id"]] = iso(t)

    # Status per site, remembering when each last worked.
    old_status = prev.get("sources") or {}
    status = {}
    for s in sources:
        st = results[s.key]["status"]
        was = old_status.get(s.key) or {}
        if not s.active and not st["requests"] and s.key in sold_failed:
            # Not asked this time because it failed a moment ago: keep showing that failure.
            st.update({k: was[k] for k in ("ok", "error", "blocked") if k in was})
        st["checked"] = iso(t)
        st["last_ok"] = iso(t) if st["ok"] else was.get("last_ok")
        status[s.key] = st

    out = {
        "updated": iso(t),
        "fx": fx,
        "settings": {k: settings[k] for k in ("tiers", "fees", "min_comps", "keep_days", "min_price_usd", "alert_tier",
                                              "market_order")},
        "brands": [{"name": b["name"], "enabled": b.get("enabled", True)} for b in cfg["brands"]],
        "sources": status,
        "market": market.table(),
        "listings": listings,
        "comps": comps,
        "meta": {"comps_fetched": fetched_meta, "sold_failed": sold_failed, "alerted": alerted},
    }
    write_json(out, OUT)
    if debug is not None:
        DEBUG_OUT.write_text(json.dumps(debug, ensure_ascii=False, indent=1), encoding="utf-8")

    deals = sum(1 for x in listings if x.get("tier"))
    for key, st in status.items():
        print(f"  {st['label']:<20} {'ok' if st['ok'] else 'FAILED':<7} {st['listings']:>4} listings "
              f"{st['sold']:>4} sold  {st['requests']:>3} requests  {st.get('error') or ''}")
    print(f"{len(listings)} listings, {deals} scored deals, {len(comps)} sold comps, {sent} alerts sent")
    return 0


if __name__ == "__main__":
    sys.exit(main())
