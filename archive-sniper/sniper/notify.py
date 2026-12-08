"""Discord alerts for the best new deals (the ARCHIVE_DISCORD_WEBHOOK repository secret)."""
from __future__ import annotations

import requests

from .market import MARKETS

COLORS = {"insane": 0xE0201B, "great": 0x111111, "good": 0x8A8A8A}


def proxy_links(item: dict) -> list[tuple[str, str]]:
    """Proxy-buying pages for a Japanese listing (Buyee and ZenMarket), as (name, url)."""
    rid = item["id"].split(":", 1)[1]
    src = item["source"]
    if src == "yahoo_auctions":
        return [("Buyee", f"https://buyee.jp/item/jdirectitems/auction/{rid}"),
                ("ZenMarket", f"https://zenmarket.jp/en/auction.aspx?itemCode={rid}")]
    if src == "mercari_jp" and not item.get("shops"):
        return [("Buyee", f"https://buyee.jp/mercari/item/{rid}"),
                ("ZenMarket", f"https://zenmarket.jp/en/mercariproduct.aspx?itemCode={rid}")]
    if src == "yahoo_flea":
        return [("Buyee", f"https://buyee.jp/paypayfleamarket/item/{rid}")]
    return []


def _price(item: dict) -> str:
    if item["currency"] == "JPY":
        return f"¥{item['price']:,.0f} (${item['price_usd']:,.0f})"
    return f"${item['price']:,.2f}"


def _embed(item: dict, labels: dict) -> dict:
    m = item["market"]
    off = round((1 - item["ratio"]) * 100)
    links = " · ".join(f"[{n}]({u})" for n, u in [("Listing", item["url"]), *proxy_links(item)])
    tags = [x for x in (item.get("season"), "archive" if item.get("archive") == "yes" else None,
                        "season match" if m["season"] else None) if x]
    fields = [
        {"name": "Price" + (" (current bid)" if item.get("auction") else ""), "value": _price(item), "inline": True},
        {"name": "You pay ≈", "value": f"${item['landed_usd']:,.0f} delivered", "inline": True},
        {"name": "Sells for", "value": f"${m['median']:,.0f} · {m['n']} {MARKETS.get(m['ref'], m['ref'])} sales",
         "inline": True},
    ]
    if item.get("ends_at"):
        fields.append({"name": "Auction ends", "value": f"<t:{_epoch(item['ends_at'])}:R>", "inline": True})
    embed = {
        "title": f"{item['tier'].upper()} · {off}% under · {item['brand']} {item['category']}"[:250],
        "url": item["url"],
        "description": (item["title"][:300] + ("\n⚠ very cheap: check it's the real, whole item" if item.get("check") else "")
                        + "\n" + links),
        "color": COLORS.get(item["tier"], 0x111111),
        "fields": fields,
        "footer": {"text": " · ".join([labels.get(item["source"], item["source"]), *tags])},
    }
    if item.get("image"):
        embed["thumbnail"] = {"url": item["image"]}
    return embed


def _epoch(s: str) -> int:
    from datetime import datetime
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def send(webhook: str, items: list[dict], labels: dict) -> int:
    sent = 0
    for i in range(0, len(items), 10):
        chunk = items[i:i + 10]
        try:
            r = requests.post(webhook, json={"username": "Archive Sniper", "embeds": [_embed(x, labels) for x in chunk]},
                              timeout=20)
            if r.status_code < 300:
                sent += len(chunk)
            else:
                print(f"  Discord said HTTP {r.status_code}: {r.text[:200]}")
        except requests.RequestException as e:
            print(f"  Discord alert failed: {e}")
    return sent
