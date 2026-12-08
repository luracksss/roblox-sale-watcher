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
from sniper.sources import ebay_sold, grailed, yahoo_auctions
from sniper.sources.mercari_jp import API, MercariJP
from sniper.textutil import Text, archive_signal, category, category_from_hint, lookalike, season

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
            "【UNDERCOVER】 ニット 縮絨 パンツ 黒 2": "pants",
            "NUMBER (N)INE DENIM パンツ（その他）": "denim",
            "NUMBER (N)INE DENIM 両袖ロゴ プルオーバーパーカー M": "hoodie",
            "UNDERCOVER◆ボトム/2/コットン/BLK": "pants",
            "アンダーカバー スウェットシャツ": "hoodie",
            "undercover tee shirt": "tee",
            "ナンバーナイン パンツ ベルト付き": "pants",
            "Dior Homme denim jacket": "jacket",
            "アンダーカバー 1999-2000 Autumn Winter アノラックパーカー": "jacket",
            "UNDERCOVER スタッズ ヒール サンダル ブーツカバー付き": "shoes",
            "NUMBER(N)INE 03AWカート期 ベロアトラックジャケットセットアップ": "setup",
        }
        for title, want in cases.items():
            self.assertEqual(category(Text(title)), want, title)

    def test_real_titles_kept_or_dropped(self):
        """Titles from a real scan: car parts, other words that contain a brand's name, keyword lists,
        other lines and other brands' items tagged on the site."""
        settings = run.merged(run.DEFAULTS, CFG["settings"])
        cases = [
            ("NUMBER (N)INE ナンバーナイン 05AW カートコバーン期 モヘアニット", "Number (N)ine", None, True),
            ("NUMBER (N)INE × MIIXI ストライプ ヘンリーネック シャツL", "Number (N)ine", None, True),
            ("Supreme × UNDERCOVER ボックスロゴ パーカー", "Undercover", None, True),
            ("【新品】NIKE sacai UNDERCOVER LDWaffle", "Undercover", None, True),
            ("UNDERCOVER アンダーカバー 05SS ジャケット 検索用 ナンバーナイン ソロイスト ヒステリック", "Undercover", None, True),
            ("BEAMS別注 UNDERCOVER ジャケット", "Undercover", "BEAMS BEAMS", True),
            ("SWEAR スウェア ラバーソール ブーツ", "Swear London", None, True),
            ("Craig Morrison Gen2 bug bag lazydoll", "Craig Morrison Bug Bag", None, True),
            ("2UPJ-42142170]セルシオ(UCF31)エンジンアンダーカバー 中古", "Undercover", None, False),
            ("FILA テニスウェア グラフィック Tシャツ", "Swear London", "FILA FILA", False),
            ("kissmark スキースウェア スノーボードウェア 上下 ジャケット", "Swear London", None, False),
            ("美品 フィットネスウェア 【Wstudio】 ダブルスタジオ ダンスウェア", "Swear London", None, False),
            ("ラウンジリザード チェックシャツ フラボア RRL ナンバーナイン ロアーク オールドジョー CALEE", "Number (N)ine", None, False),
            ("ヴィンテージ オンブレチェックジャケット ニルバーナ ナンバーナイン ワコマリア", "Number (N)ine", None, False),
            ("Christian Dior MONSIEUR スウェット イエロー M", "Dior Homme", "Christian Dior", False),
            ("RE：NUMBER (N)INE ナンバーナイン 復刻 アーガイル ニット 4", "Number (N)ine", None, False),
            ("n(n) by NUMBER (N)INE ナンバーナイン オンブレチェックボアジャケット 3", "Number (N)ine", None, False),
            ("TAKAHIROMIYASHITA TheSoloist. ジャケット", "Number (N)ine", None, False),
            ("BUGBAG 装飾ツイードラメジャケット サテンリボン", "Craig Morrison Bug Bag", None, False),
            ("Craig Morrison Gen2 bug bag lazydoll", "Craig Morrison", None, False),  # it's the bug bag entry's
            ("Craig Morrison Gen2 bug bag lazydoll", "Craig Morrison Bug Bag", "クレイグモリソン Craig Morrison", True),
            ("SWEAR スウェア ラバーソール ブーツ", "Swear London", "Swear", True),
            ("UNDERCOVER ロゴ Tシャツ", "Undercover", "ZARA", False),
        ]
        for title, brand, tag, keep in cases:
            raw = {"title": title, "price": 30000, "currency": "JPY", "brand_field": tag}
            got = run.read_item(raw, "x", "JP", BRANDS[brand], CFG, settings, 1 / 150, "1")
            self.assertEqual(got is not None, keep, f"{brand}: {title}")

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


class GrailedReader(unittest.TestCase):
    def test_finds_the_search_key_in_page_config(self):
        page = '<script>window.__ENV__={"ALGOLIA_APP_ID":"MNRWEFSS2Q","ALGOLIA_SEARCH_API_KEY":"0123456789abcdef0123456789abcdef","STRIPE_KEY":"pk_live_zzzzzzzzzzzzzzzzzzzzzzzzzzzz"}</script>'
        self.assertEqual(grailed.find_credentials(page), ("MNRWEFSS2Q", "0123456789abcdef0123456789abcdef"))
        bundle = 'var c=(0,o.default)("MNRWEFSS2Q","fedcba9876543210fedcba9876543210");'
        self.assertEqual(grailed.find_credentials(bundle), ("MNRWEFSS2Q", "fedcba9876543210fedcba9876543210"))
        self.assertIsNone(grailed.find_credentials('x("OTHERAPPID","fedcba9876543210fedcba9876543210")'))
        bundle = 'const client=algoliasearch("MNRWEFSS2Q","fedcba9876543210fedcba9876543210")'
        self.assertEqual(grailed.find_credentials(bundle)[1], "fedcba9876543210fedcba9876543210")
        bundle = '{appId:"MNRWEFSS2Q",apiKey:"aaaabbbbccccddddeeeeffff00001111",indexName:"Listing_production"}'
        self.assertEqual(grailed.find_credentials(bundle), ("MNRWEFSS2Q", "aaaabbbbccccddddeeeeffff00001111"))
        self.assertIsNone(grailed.find_credentials('{"apiKey":"AIzaSyD-not-algolia-at-all-xxxxxxxx"}'))

    def test_looks_for_the_key_once_per_scan(self):
        src = grailed.GrailedSold()
        page = mock.Mock(status_code=200, text='<script src="/_next/static/chunks/app.js"></script>')
        src.http = mock.Mock(get=mock.Mock(return_value=page))
        for _ in range(3):  # three brands
            with self.assertRaises(RuntimeError):
                src.search_sold("undercover")
        # The home page, /sold and the one script, once: not again for every brand.
        self.assertEqual(src.http.get.call_count, 3)

    def test_reads_a_sold_hit(self):
        hit = {"id": 61234567, "title": "Undercover AW05 Arts & Crafts leather jacket", "price": 1400, "sold_price": 1150,
               "sold_at": "2026-11-30T18:02:11.000Z", "designers": [{"id": 1, "name": "Undercover"}],
               "category_path": "outerwear.leather_jackets", "size": "2", "cover_photo": {"url": "https://media-assets.grailed.com/x.jpg"}}
        x = grailed.read_hit(hit)
        self.assertEqual((x["id"], x["price"], x["brand_field"], x["size"]), ("61234567", 1150, "Undercover", "2"))
        self.assertEqual((x["url"], x["image"]), ("https://www.grailed.com/listings/61234567", "https://media-assets.grailed.com/x.jpg"))
        self.assertEqual(x["sold_at"], "2026-11-30T18:02:11Z")
        self.assertEqual(category_from_hint(x["category_hint"]), "leather jacket")
        x = grailed.read_hit({"id": 1, "title": "t", "price": 200, "sold_price": None, "designer_names": "Number (N)ine, Vintage", "sold_at_i": 1764547200})
        self.assertEqual((x["price"], x["brand_field"], x["sold_at"]), (200, "Number (N)ine, Vintage", "2025-12-01T00:00:00Z"))

    def test_grailed_categories(self):
        for hint, want in {"tops.short_sleeve_shirts": "tee", "tops.sweaters_knitwear": "knit", "outerwear.denim_jackets": "jacket",
                           "bottoms.denim": "denim", "bottoms.sweatpants_joggers": "pants", "footwear.boots": "boots",
                           "footwear.hi_top_sneakers": "shoes", "accessories.bags_luggage": "bag", "outerwear.heavy_coats": "coat",
                           "womens_bottoms.jeans": "denim", "tops": None, None: None}.items():
            self.assertEqual(category_from_hint(hint), want, hint)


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

    def test_score_prefers_grailed_then_us_then_japan(self):
        comps = [{"brand": "U", "category": "jacket", "ref": "grailed", "price_usd": p, "season": s}
                 for p, s in ((400, None), (500, None), (600, None), (900, "AW05"), (1100, "AW05"))]
        comps += [{"brand": "U", "category": "jacket", "ref": "us", "price_usd": 300} for _ in range(5)]
        comps += [{"brand": "U", "category": "jacket", "ref": "jp", "price_usd": 150} for _ in range(5)]
        comps += [{"brand": "U", "category": "knit", "ref": "us", "price_usd": 200} for _ in range(3)]
        comps += [{"brand": "U", "category": "tee", "ref": "grailed", "price_usd": 90} for _ in range(2)]
        comps += [{"brand": "U", "category": "tee", "ref": "jp", "price_usd": 40} for _ in range(4)]
        m = mk.Market(comps)
        settings = run.merged(run.DEFAULTS, CFG["settings"])
        item = {"brand": "U", "category": "jacket", "season": "AW05", "landed_usd": 300, "price_usd": 250}
        mk.score(item, m, settings)
        self.assertEqual((item["market"]["ref"], item["market"]["season"], item["market"]["median"]), ("grailed", True, 1000))
        self.assertEqual(item["tier"], "insane")
        item = {"brand": "U", "category": "jacket", "season": None, "landed_usd": 520, "price_usd": 400}
        mk.score(item, m, settings)
        self.assertEqual((item["market"]["ref"], item["market"]["median"], item["tier"]), ("grailed", 600, None))
        item = {"brand": "U", "category": "knit", "season": None, "landed_usd": 100, "price_usd": 80}
        mk.score(item, m, settings)
        self.assertEqual((item["market"]["ref"], item["ratio"], item["tier"]), ("us", 0.5, "great"))
        # Two Grailed sales aren't enough: Japan's sold prices are used, compared with the item price.
        item = {"brand": "U", "category": "tee", "season": None, "landed_usd": 60, "price_usd": 30}
        mk.score(item, m, settings)
        self.assertEqual((item["market"]["ref"], item["ratio"], item["tier"]), ("jp", 0.75, "good"))
        self.assertEqual(sorted(m.table()["U"]["jacket"]), ["grailed", "jp", "us"])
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


class FailingSold:
    """A sold-prices site that is down."""
    key, label, region, currency, active, sold = "fake_sold", "Fake sold", "US", "USD", False, True
    calls = 0

    def __init__(self, debug=None):
        self.debug = debug
        self.http = mock.Mock(count=0)

    def queries(self, brand):
        return brand.get("search_en") or [brand["name"]]

    def search_sold(self, q):
        FailingSold.calls += 1
        self.http.count += 1
        raise RuntimeError("down")


class SiteStatus(unittest.TestCase):
    def test_a_site_whose_every_request_fails_shows_as_failed(self):
        class Flaky:  # every search fails, and ending_soon has nothing to ask (as on Vinted)
            key, label, region, active, sold = "flaky", "Flaky", "US", True, False

            def __init__(self):
                self.http, self.debug = mock.Mock(count=0), None

            def queries(self, brand):
                return [brand["name"]]

            def search(self, q):
                self.http.count += 1
                raise RuntimeError("404")

            def ending_soon(self, q):
                return []

        res = run.scan_source(Flaky(), [{"name": n} for n in "abcdef"], lambda *a: False)
        self.assertFalse(res["status"]["ok"])
        self.assertEqual(res["status"]["requests"], 3)  # gives up after three failures in a row

    def test_yahoo_searches_a_brands_categories(self):
        src = yahoo_auctions.YahooAuctions()
        page = mock.Mock(text="<html>該当する商品はありません</html>")
        src.http = mock.Mock(get=mock.Mock(return_value=page))
        qs = src.queries({"name": "Undercover", "search_jp": ["アンダーカバー"], "yahoo_categories": [23000, 23140]})
        src.search(qs[0])
        urls = [c.args[0] for c in src.http.get.call_args_list]
        self.assertEqual(len(urls), 2)
        self.assertIn("auccat=23000", urls[0])
        self.assertIn("auccat=23140", urls[1])
        src.http.get.reset_mock()
        src.search(src.queries({"name": "Number (N)ine", "search_jp": ["ナンバーナイン"]})[0])
        self.assertNotIn("auccat", src.http.get.call_args.args[0])


class EndToEnd(unittest.TestCase):
    def scan(self, d: str, prev: dict, sources, env=None) -> dict:
        out = Path(d) / "deals.json"
        cfg = json.loads(json.dumps(CFG))
        cfg["sources"] = {}
        with mock.patch.object(run, "OUT", out), mock.patch.object(run, "DEBUG_OUT", Path(d) / "debug.json"), \
                mock.patch.object(run, "ALL_SOURCES", sources), \
                mock.patch.object(run, "load_json", side_effect=lambda p: cfg if p == run.CONFIG else prev), \
                mock.patch.object(mk, "fetch_usd_per_jpy", return_value=(1 / 150, "test")), \
                mock.patch.dict(os.environ, {"DISCORD_WEBHOOK": "", "SNIPER_DEBUG": "", **(env or {})}):
            self.assertEqual(run.main(), 0)
        return json.loads(out.read_text(encoding="utf-8"))

    def test_a_failing_price_site_is_asked_again_only_after_a_wait(self):
        with tempfile.TemporaryDirectory() as d:
            FailingSold.calls = 0
            first = self.scan(d, {}, [FailingSold])
            self.assertEqual(FailingSold.calls, 3)  # three brands fail, then the site is given up for this scan
            self.assertIn("fake_sold", first["meta"]["sold_failed"])
            self.assertFalse(first["sources"]["fake_sold"]["ok"])

            second = self.scan(d, first, [FailingSold])  # 15 minutes later: not asked, still shown as failing
            self.assertEqual(FailingSold.calls, 3)
            self.assertFalse(second["sources"]["fake_sold"]["ok"])
            self.assertEqual(second["sources"]["fake_sold"]["error"], first["sources"]["fake_sold"]["error"])

            self.scan(d, second, [FailingSold], {"SNIPER_DEBUG": "1"})  # test runs always ask again
            self.assertEqual(FailingSold.calls, 6)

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
        self.assertEqual(deal["market"]["ref"], "jp")
        self.assertEqual(deal["market"]["n"], 4)
        # Against Japanese sold prices the item price is compared as is: ¥15,000 / ¥105,000 median = 0.14
        self.assertAlmostEqual(deal["ratio"], 0.143, places=3)
        self.assertEqual(deal["tier"], "insane")
        self.assertEqual(data["sources"]["fake_jp"]["listings"], 3)
        self.assertIn("leather jacket", data["market"]["Undercover"])


if __name__ == "__main__":
    unittest.main()
