"""Roblox sale watcher: runs on GitHub Actions every 15 minutes, even when your PC is off.

Keeps the sale status of every Roblox-made accessory in sale_state.json. When an item that was offsale
for a long time (MIN_OFFSALE_DAYS, default 90) can be bought again, it's added to "returns" and posted
to Discord (DISCORD_WEBHOOK secret). The Leak Tracker on your PC reads this file for its Sale items tab.

Uses only Roblox's public catalog: no API key or account needed. Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.environ.get("SALE_STATE") or os.path.join(HERE, "sale_state.json")
MIN_OFFSALE_DAYS = int(os.environ.get("MIN_OFFSALE_DAYS") or 90)
KEEP_RETURNS_DAYS = 60
KEEP_EVENTS_DAYS = 3  # recent drops/returns for the Leak Tracker's desktop notifications
WEBHOOK = os.environ.get("DISCORD_WEBHOOK", "").strip()
UA = {"User-Agent": "Mozilla/5.0 (sale-watcher)", "Accept": "application/json"}
TYPES = {8: "Hat", 41: "Hair", 42: "Face", 43: "Neck", 44: "Shoulder", 45: "Front", 46: "Back", 47: "Waist",
         64: "T-Shirt", 65: "Shirt", 66: "Pants", 67: "Jacket", 68: "Sweater", 69: "Shorts", 70: "Left Shoe",
         71: "Right Shoe", 72: "Dress & Skirt", 76: "Eyebrow", 77: "Eyelash"}
SEARCH = ("https://catalog.roblox.com/v2/search/items/details?CreatorTargetId=1&CreatorType=1"
          "&SalesTypeFilter=1&Limit=120&IncludeNotForSale=true&SortType=3")
DETAILS = "https://catalog.roblox.com/v1/catalog/items/details"


def now() -> datetime:
    return datetime.now(timezone.utc)


def iso(d: datetime | None = None) -> str:
    return (d or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        try:
            d = datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


_last_call = [0.0]


def http(url, body=None, headers=None, gap=6.5):
    """One request, paced to Roblox's ~10/min catalog limit, with backoff on 429/5xx.
    Returns (status, json, headers)."""
    h = dict(UA, **(headers or {}))
    for attempt in range(6):
        wait = _last_call[0] + gap - time.time()
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.time()
        req = urllib.request.Request(url, data=body, headers=h, method="POST" if body is not None else "GET")
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"null"), r.headers
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(min(60, 10 * (attempt + 1)))
                continue
            try:
                data = json.loads(e.read() or b"null")
            except ValueError:
                data = None
            return e.code, data, e.headers
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            time.sleep(5 * (attempt + 1))
    return 0, None, {}


_token = [""]


def details(ids: list[int]) -> dict[int, dict]:
    body = json.dumps({"items": [{"itemType": "Asset", "id": i} for i in ids]}).encode()
    for _ in range(3):
        s, d, h = http(DETAILS, body, {"Content-Type": "application/json", "x-csrf-token": _token[0]})
        if s == 403 and h.get("x-csrf-token"):  # anti-forgery handshake
            _token[0] = h["x-csrf-token"]
            continue
        if s == 200 and d:
            return {int(it["id"]): it for it in d.get("data", [])}
        break
    return {}


def roblox_made(it: dict) -> bool:
    return str(it.get("creatorTargetId")) == "1" and str(it.get("creatorType") or "User") == "User"


def is_offsale(it: dict) -> bool:
    if it.get("isOffSale") or it.get("priceStatus") == "Off Sale":
        return True
    total = it.get("totalQuantity") or 0
    return bool(total and not it.get("unitsAvailableForConsumption"))


def confirmed_for_sale(iid: int) -> bool:
    """Second opinion from a different Roblox API before announcing a return."""
    s, d, _ = http(f"https://economy.roblox.com/v2/assets/{iid}/details", gap=0.3)
    return s == 200 and bool(d) and d.get("IsForSale") is not False


def thumb(iid: int) -> str:
    s, d, _ = http(f"https://thumbnails.roblox.com/v1/assets?assetIds={iid}&size=150x150&format=Png", gap=0.3)
    for t in (d or {}).get("data", []) if s == 200 else []:
        if t.get("imageUrl"):
            return t["imageUrl"]
    return ""


def load() -> dict:
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    return {"items": {}, "returns": []}


def save(st: dict) -> None:
    # one item per line so each commit's diff stays small
    items = st["items"]
    lines = [f"{json.dumps(k)}: {json.dumps(items[k], ensure_ascii=False, sort_keys=True)}" for k in sorted(items, key=int)]
    out = ('{\n"checked": ' + json.dumps(st.get("checked")) + ',\n"min_offsale_days": ' + str(MIN_OFFSALE_DAYS) +
           ',\n"events": ' + json.dumps(st.get("events", []), ensure_ascii=False, indent=1) +
           ',\n"returns": ' + json.dumps(st["returns"], ensure_ascii=False, indent=1) +
           ',\n"items": {\n' + ",\n".join(lines) + "\n}\n}\n")
    with open(STATE, "w", encoding="utf-8", newline="\n") as f:
        f.write(out)


def add_new_items(st: dict) -> int:
    """Newest catalog pages: pick up Roblox items released since the last run."""
    added, cursor = 0, ""
    for _ in range(3):
        s, d, _ = http(SEARCH + (f"&Cursor={urllib.parse.quote(cursor)}" if cursor else ""))
        if s != 200 or not d:
            break
        for it in d.get("data") or []:
            if it.get("assetType") not in TYPES or not roblox_made(it):
                continue
            k = str(it["id"])
            if k in st["items"]:
                continue
            off = is_offsale(it)
            st["items"][k] = {"n": it.get("name"), "t": TYPES[it["assetType"]], "off": int(off),
                              "since": (it.get("itemCreatedUtc") or iso())[:19] + "Z" if off else None, "est": 1}
            added += 1
            st.setdefault("events", []).insert(0, {
                "kind": "new", "id": k, "name": it.get("name"), "type": TYPES[it["assetType"]], "at": iso(),
                "offsale": int(off), "price": it.get("price"), "price_status": it.get("priceStatus"),
                "created": it.get("itemCreatedUtc"), "thumb": thumb(int(k))})
        cursor = d.get("nextPageCursor") or ""
        if not cursor:
            break
    return added


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    st = load()
    stamp = iso()
    added = add_new_items(st)
    ids = [int(k) for k in st["items"]]
    returned, went_off, dropped, failed = [], 0, 0, 0
    for i in range(0, len(ids), 120):
        chunk = ids[i:i + 120]
        got = details(chunk)
        if not got:
            failed += len(chunk)
            continue
        for iid in chunk:
            it = got.get(iid)
            if it is None:
                continue
            k = str(iid)
            row = st["items"][k]
            if not roblox_made(it):
                del st["items"][k]
                dropped += 1
                continue
            row["n"] = it.get("name") or row.get("n")
            off = is_offsale(it)
            if row["off"] and not off and not confirmed_for_sale(iid):
                off = True
            if row["off"] and not off:  # back on sale
                since = row.get("since") or stamp
                days = (now() - (parse(since) or now())).days
                rec = {"id": k, "name": row["n"], "type": row.get("t"), "offsale_from": since,
                       "offsale_from_est": row.get("est", 1), "offsale_days": days, "back": stamp,
                       "price": it.get("price"), "price_status": it.get("priceStatus"),
                       "sale_ends": it.get("offSaleDeadline"), "favorites": it.get("favoriteCount")}
                row.update(off=0, since=None, est=0)
                st.setdefault("events", []).insert(0, {
                    "kind": "back" if days >= MIN_OFFSALE_DAYS else "onsale", "id": k, "name": row["n"],
                    "type": row.get("t"), "at": stamp, "offsale_days": days, "est": rec["offsale_from_est"],
                    "price": it.get("price"), "price_status": it.get("priceStatus"), "thumb": thumb(iid)})
                if days >= MIN_OFFSALE_DAYS:
                    rec["thumb"] = st["events"][0]["thumb"]
                    st["returns"].insert(0, rec)
                    returned.append(rec)
            elif off and not row["off"]:  # just went offsale: exact date
                row.update(off=1, since=stamp, est=0)
                went_off += 1
            for r in st["returns"]:  # keep returns' live status current (still on sale / offsale again)
                if r["id"] == k:
                    r["now_offsale"] = int(off)
                    r["price"], r["price_status"] = it.get("price"), it.get("priceStatus")
                    r["sale_ends"] = it.get("offSaleDeadline")
    cut = now() - timedelta(days=KEEP_RETURNS_DAYS)
    st["returns"] = [r for r in st["returns"] if (parse(r["back"]) or now()) > cut]
    ecut = now() - timedelta(days=KEEP_EVENTS_DAYS)
    st["events"] = [e for e in st.get("events", []) if (parse(e["at"]) or now()) > ecut][:200]
    if failed < len(ids):
        st["checked"] = stamp
    save(st)
    print(f"{len(ids)} Roblox items checked ({failed} failed) · {added} new · {went_off} went offsale · "
          f"{len(returned)} back on sale · {dropped} non-Roblox dropped")
    for r in returned:
        print(f"BACK ON SALE: {r['name']} (offsale ~{r['offsale_days']} days) https://www.roblox.com/catalog/{r['id']}")
    if WEBHOOK and returned:
        embeds = [{"title": f"Back on sale: {r['name']}"[:250], "url": f"https://www.roblox.com/catalog/{r['id']}",
                   "description": (f"Offsale for {'~' if r['offsale_from_est'] else ''}{r['offsale_days']} days · "
                                   f"{r['price_status'] or ('R$ ' + str(r['price']))}"
                                   + (f"\nSale ends {r['sale_ends'][:10]}" if r.get("sale_ends") else "")),
                   "color": 0x38BDF8, **({"thumbnail": {"url": r["thumb"]}} if r.get("thumb") else {})}
                  for r in returned[:10]]
        http(WEBHOOK, json.dumps({"username": "Roblox Sale Watcher", "embeds": embeds}).encode(),
             {"Content-Type": "application/json"}, gap=0)
    return 0 if failed < len(ids) else 1


if __name__ == "__main__":
    sys.exit(main())
