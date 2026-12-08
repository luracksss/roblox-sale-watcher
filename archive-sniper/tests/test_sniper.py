"""Offline checks: python -m unittest discover -s tests (from the archive-sniper folder)."""
from __future__ import annotations

import base64
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from sniper import market as mk
from sniper import run
from sniper.sources import ebay_sold, yahoo_auctions
from sniper.sources.mercari_jp import API, MercariJP
from sniper.textutil import Text, archive_signal, category, lookalike, season

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads((ROOT / "brands.json").read_text(encoding="utf-8"))
BRANDS = {b["name"]: b for b in CFG["brands"]}


def matches(title: str, brand: str) -> bool:
    return Text(title).any(BRANDS[brand]["match"]) is not None


class TextRules(unittest.TestCase):
    def test_brand_names_in_any_spelling(self):
        self.assertTrue(matches("ＮＵＭＢＥＲ (Ｎ)ＩＮＥ 05AW ニット", "Number (N)ine"))
        self.assertTrue(matches("number nine kurt tee", "Number (N)ine"))
        self.assertTrue(matches("NUMBER(N)INE ナンバーナイン ジャケット", "Number (N)ine"))
        self.assertTrue(matches("UNDERCOVERアンダーカバー 03SS scab", "Undercover"))
        self.assertTrue(matches("クレイグ・モリソン ボンテージパンツ", "Craig Morrison"))
        self.assertFalse(matches("I swear this hoodie is warm london", "Swear London"))

    def test_short_words_need_whole_words(self):
        t = Text("GUCCI vintage bag")
        self.assertFalse(t.has("gu"))
        self.assertTrue(Text("GU × UNDERCOVER スウェット").has("gu"))
        self.assertTrue(Text("UNDERCOVER ジーユー コラボ").any(BRANDS["Undercover"]["exclude"]))

    def test_lookalikes_and_spam(self):
        al = BRANDS["Number (N)ine"]["match"]
        self.assertTrue(lookalike(Text("ナンバーナイン好きに グランジ ニット"), al))
        self.assertTrue(lookalike(Text("ナンバーナイン風 ダメージ ジャケット"), al))
        self.assertTrue(lookalike(Text("number nine style grunge flannel"), al))
        self.assertTrue(lookalike(Text("vintage grunge tee if you like undercover"), BRANDS["Undercover"]["match"]))
        self.assertFalse(lookalike(Text("NUMBER (N)INE 05AW カートコバーン期 ニット"), al))
        self.assertFalse(lookalike(Text("Number (N)ine military style jacket 2005"), al))

    def test_categories(self):
        cases = {
            "UNDERCOVER 05SS but beautiful レザージャケット": "leather jacket",
            "Number Nine leather riders": "leather jacket",
            "Dior Homme hedi 04aw leather zip jacket": "leather jacket",
            "ナンバーナイン ドロップショルダー Tシャツ": "tee",
            "アンダーカバー スウェットパンツ": "pants",
            "ディオールオム ベルト付きコート": "coat",
            "UNDERCOVER ニット帽": "hat",
            "number nine bootcut jeans": "denim",
            "ナンバーナイン ブーツカット": "pants",
            "number nine boot cut flared": "pants",
            "craig morrison bondage pants": "pants",
            "swear london platform boots": "boots",
            "Undercover scab tee": "tee",
            "アンダーカバー デニムジャケット": "jacket",
            "undercover sweatshirt": "hoodie",
            "アンダーカバー ボディバッグ": "bag",
            "dior homme 05aw raincoat": "coat",
            "ナンバーナイン": "other",
        }
        for title, want in cases.items():
            self.assertEqual(category(Text(title)), want, title)

    def test_seasons_and_archive(self):
        self.assertEqual(season(Text("UNDERCOVER AW05 jacket")), ("AW05", 2005))
        self.assertEqual(season(Text("アンダーカバー 03SS スキャブ")), ("SS03", 2003))
        self.assertEqual(season(Text("ナンバーナイン 2006年秋冬 ニット")), ("AW06", 2006))
        self.assertEqual(season(Text("number nine a/w 2004")), ("AW04", 2004))
        self.assertIsNone(season(Text("undercover size 2 tee")))
        nn = BRANDS["Number (N)ine"]
        self.assertEqual(archive_signal(Text("x"), nn, ("AW05", 2005)), "yes")
        self.assertIsNone(archive_signal(Text("x"), nn, ("SS21", 2021)))
        self.assertEqual(archive_signal(Text("ナンバーナイン 本人期 ニット"), nn, None), "yes")
        self.assertEqual(archive_signal(Text("number nine vintage tee"), nn, None), "maybe")
        self.assertEqual(archive_signal(Text("anything"), BRANDS["Craig Morrison"], None), "yes")


YAHOO_HTML = """
<ul>
<li class="Product">
  <div class="Product__image"><a class="Product__imageLink" href="https://auctions.yahoo.co.jp/jp/auction/x1122334455">
    <img class="Product__imageData" src="https://auc-pctr.c.yimg.jp/i/a.jpg" alt="t"></a></div>
  <div class="Product__detail">
    <h3 class="Product__title"><a class="Product__titleLink" href="https://auctions.yahoo.co.jp/jp/auction/x1122334455"
        data-auction-id="x1122334455" data-auction-title="UNDERCOVER アンダーカバー 05AW レザージャケット"
        data-auction-price="12000" data-auction-buynowprice="30000">UNDERCOVER アンダーカバー 05AW レザージャケット</a></h3>
    <div class="Product__priceInfo">
      <span class="Product__price"><span class="Product__label">現在</span><span class="Product__priceValue">12,000円</span></span>
      <span class="Product__price"><span class="Product__label">即決</span><span class="Product__priceValue">30,000円</span></span>
    </div>
    <div class="Product__otherInfo"><span class="Product__bid">3</span><span class="Product__time">5時間</span></div>
  </div>
</li>
<li class="Product">
  <h3 class="Product__title"><a class="Product__titleLink" href="https://page.auctions.yahoo.co.jp/jp/auction/1150123456">ナンバーナイン ニット 送料無料</a></h3>
  <span class="Product__price"><span class="Product__label">即決</span><span class="Product__priceValue">8,800円</span></span>
  <span class="Product__price"><span class="Product__label">現在</span><span class="Product__priceValue">8,800円</span></span>
  <span class="Product__time">2日</span> 送料無料
</li>
</ul>"""


class Parsers(unittest.TestCase):
    def test_yahoo_cards(self):
        items, how = yahoo_auctions.parse(YAHOO_HTML)
        self.assertEqual(how, "cards")
        a, b = items
        self.assertEqual(a["id"], "x1122334455")
        self.assertEqual((a["price"], a["buy_now"], a["bids"]), (12000, 30000, 3))
        self.assertTrue(a["auction"])
        self.assertIsNotNone(a["ends_at"])
        self.assertEqual(b["id"], "1150123456")
        self.assertTrue(b["free_ship"])
        self.assertFalse(b["auction"])  # buy-now price only, no bids: a fixed-price listing

    def test_yahoo_unfamiliar_markup(self):
        html = """<div><div class="card"><a href="https://auctions.yahoo.co.jp/jp/auction/k998877665">
        <img src="https://x/y.jpg" alt="SWEAR スウェア ブーツ"></a><a href="https://auctions.yahoo.co.jp/jp/auction/k998877665">SWEAR スウェア ブーツ</a>
        <span>現在 15,500円</span><span>残り 3時間</span></div></div>"""
        items, how = yahoo_auctions.parse(html)
        self.assertEqual(how, "links")
        self.assertEqual(items[0]["price"], 15500)
        self.assertEqual(items[0]["title"], "SWEAR スウェア ブーツ")

    def test_yahoo_closed(self):
        html = YAHOO_HTML.replace("5時間", "12/03 21:15").replace("現在", "落札")
        items, _ = yahoo_auctions.parse(html, sold=True)
        self.assertTrue(items[0]["sold_at"].endswith("12:15:00Z"))  # 21:15 Japan time

    def test_ebay_sold(self):
        html = """<ul><li class="s-item"><a class="s-item__link" href="https://www.ebay.com/itm/123456"><span>Shop on eBay</span></a>
        <span class="s-item__price">$20.00</span></li>
        <li class="s-item"><div class="s-item__caption--signal">Sold  Nov 28, 2026</div>
        <a class="s-item__link" href="https://www.ebay.com/itm/Undercover-scab/987654321012?hash=x">
        <div class="s-item__title"><span>New Listing</span>Undercover SS03 Scab Tee</div></a>
        <span class="s-item__price">$1,250.00</span></li></ul>"""
        items = ebay_sold.parse(html)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["id"], "987654321012")
        self.assertEqual(items[0]["price"], 1250.0)
        self.assertEqual(items[0]["title"], "Undercover SS03 Scab Tee")
        self.assertEqual(items[0]["sold_at"], "2026-11-28T00:00:00Z")


class MercariProof(unittest.TestCase):
    def test_dpop_is_a_valid_es256_jwt(self):
        src = MercariJP()
        token = src._dpop(API)
        head, body, sig = token.split(".")
        pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))  # noqa: E731
        header, payload = json.loads(pad(head)), json.loads(pad(body))
        self.assertEqual((header["typ"], header["alg"]), ("dpop+jwt", "ES256"))
        self.assertEqual((payload["htu"], payload["htm"]), (API, "POST"))
        self.assertIn("uuid", payload)
        raw = pad(sig)
        self.assertEqual(len(raw), 64)
        x, y = (int.from_bytes(pad(header["jwk"][k]), "big") for k in ("x", "y"))
        pub = ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
        der = encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
        pub.verify(der, f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256()))  # raises if the signature is wrong


class Money(unittest.TestCase):
    FEES = run.merged(run.DEFAULTS, CFG["settings"])["fees"]

    def test_landed_japan(self):
        item = {"currency": "JPY", "price": 20000, "category": "jacket", "free_ship": True}
        # 20000/150 = 133.33 → ×1.04 = 138.67 + 5 proxy + 40 shipping + 15% duty (20.00) = 203.67
        self.assertAlmostEqual(mk.landed_usd(item, self.FEES, 1 / 150), 203.67, places=1)

    def test_landed_us(self):
        self.assertEqual(mk.landed_usd({"currency": "USD", "price": 100}, self.FEES, 1 / 150), 108)
        self.assertEqual(mk.landed_usd({"currency": "USD", "price": 100, "fees_included": 105.7}, self.FEES, 1), 113.7)

    def test_score_prefers_us_and_season(self):
        comps = [{"brand": "U", "category": "jacket", "region": "US", "price_usd": p, "season": s}
                 for p, s in ((400, None), (500, None), (600, None), (900, "AW05"), (1100, "AW05"))]
        comps += [{"brand": "U", "category": "jacket", "region": "JP", "price_usd": 150} for _ in range(5)]
        m = mk.Market(comps)
        settings = run.merged(run.DEFAULTS, CFG["settings"])
        item = {"brand": "U", "category": "jacket", "season": "AW05", "landed_usd": 300, "price_usd": 250}
        mk.score(item, m, settings)
        self.assertEqual(item["market"]["region"], "US")
        self.assertTrue(item["market"]["season"])
        self.assertEqual(item["market"]["median"], 1000)
        self.assertEqual(item["tier"], "insane")
        item = {"brand": "U", "category": "jacket", "season": None, "landed_usd": 520, "price_usd": 400}
        mk.score(item, m, settings)
        self.assertEqual((item["market"]["median"], item["tier"]), (600, None))
        item = {"brand": "U", "category": "other", "season": None, "landed_usd": 10, "price_usd": 5}
        mk.score(item, m, settings)
        self.assertIsNone(item["tier"])


class FakeSource:
    """Stands in for a marketplace in the end-to-end test."""
    key, label, region, currency, active, sold = "fake_jp", "Fake JP", "JP", "JPY", True, True

    def __init__(self, debug=None):
        self.debug = debug
        self.http = mock.Mock(count=3)

    def queries(self, brand):
        return brand.get("search_jp") or [brand["name"]]

    def search(self, q):
        if q != "アンダーカバー":
            return []
        return [
            {"id": "a1", "title": "UNDERCOVER アンダーカバー 05AW レザージャケット", "url": "https://x/a1", "price": 15000,
             "currency": "JPY", "free_ship": True},
            {"id": "a2", "title": "アンダーカバー好きに レザージャケット", "url": "https://x/a2", "price": 3000, "currency": "JPY"},
            {"id": "a3", "title": "GU × UNDERCOVER スウェット", "url": "https://x/a3", "price": 1500, "currency": "JPY"},
        ]

    def ending_soon(self, q):
        return []

    def search_sold(self, q):
        if q != "アンダーカバー":
            return []
        return [{"id": f"s{i}", "title": f"UNDERCOVER レザージャケット {i}", "url": f"https://x/s{i}", "price": p,
                 "currency": "JPY", "sold_at": "2026-12-01T00:00:00Z"} for i, p in enumerate((90000, 110000, 120000, 100000))]


class EndToEnd(unittest.TestCase):
    def test_scan_writes_scored_listings(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "deals.json"
            cfg = json.loads(json.dumps(CFG))
            cfg["sources"] = {}
            with mock.patch.object(run, "OUT", out), mock.patch.object(run, "DEBUG_OUT", Path(d) / "debug.json"), \
                    mock.patch.object(run, "ALL_SOURCES", [FakeSource]), \
                    mock.patch.object(run, "load_json", side_effect=lambda p: cfg if p == run.CONFIG else {}), \
                    mock.patch.object(mk, "fetch_usd_per_jpy", return_value=(1 / 150, "test")), \
                    mock.patch.dict(os.environ, {"DISCORD_WEBHOOK": ""}):
                self.assertEqual(run.main(), 0)
            data = json.loads(out.read_text(encoding="utf-8"))
        ids = [x["id"] for x in data["listings"]]
        self.assertEqual(ids, ["fake_jp:a1"])  # the "fans of" spam and the GU collab are filtered out
        deal = data["listings"][0]
        self.assertEqual((deal["category"], deal["season"], deal["archive"]), ("leather jacket", "AW05", "yes"))
        self.assertEqual(deal["market"]["region"], "JP")
        self.assertEqual(deal["market"]["n"], 4)
        # Against Japanese sold prices the item price is compared as is: ¥15,000 / ¥105,000 median = 0.14
        self.assertAlmostEqual(deal["ratio"], 0.143, places=3)
        self.assertEqual(deal["tier"], "insane")
        self.assertEqual(data["sources"]["fake_jp"]["listings"], 3)
        self.assertIn("leather jacket", data["market"]["Undercover"])


if __name__ == "__main__":
    unittest.main()
