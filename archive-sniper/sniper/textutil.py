"""Reading listing titles in Japanese and English: brand matching, junk and look-alike filters,
item category, season codes (AW05, 05SS, 2005年秋冬) and how "archive" a piece looks."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

_SPACE = re.compile(r"\s+")
_SQUASH = re.compile(r"[\s\-_/.,:;!?'\"()\[\]{}・･｡、。「」『』【】〔〕（）＜＞<>《》〈〉~〜*×+&|#♪☆★◆◇■□●○※!]")


def norm(s: str | None) -> str:
    """Full-width → half-width (ＵＮＤＥＲＣＯＶＥＲ → undercover), lower case, single spaces."""
    s = unicodedata.normalize("NFKC", s or "").lower().replace("’", "'").replace("‘", "'")
    return _SPACE.sub(" ", s).strip()


def squash(s: str) -> str:
    """Normalised text without spaces or punctuation, for matching Japanese words."""
    return _SQUASH.sub("", norm(s))


def _ascii(s: str) -> bool:
    return all(ord(c) < 128 for c in s)


_RE_CACHE: dict[str, re.Pattern | None] = {}


def _term_re(t: str) -> re.Pattern | None:
    """English terms match as whole words with any separator between their parts, so
    "number (n)ine" matches "NUMBER (N)INE", "number nine" and "numbernine"; "gu" doesn't match "gucci".
    A leading * drops the start boundary: "*coat" also matches "raincoat"."""
    if t in _RE_CACHE:
        return _RE_CACHE[t]
    loose = t.startswith("*")
    tokens = re.findall(r"[a-z0-9]+", t)
    rx = None
    if tokens:
        body = r"[^a-z0-9]*".join(map(re.escape, tokens))
        rx = re.compile(("" if loose else r"(?<![a-z0-9])") + body + r"(?![a-z0-9])")
    _RE_CACHE[t] = rx
    return rx


class Text:
    """A listing title (plus any brand/extra field) prepared for matching."""

    __slots__ = ("raw", "n", "sq")

    def __init__(self, *parts: str | None):
        self.raw = " ".join(p for p in parts if p)
        self.n = norm(self.raw)
        self.sq = squash(self.raw)

    def has(self, term: str) -> bool:
        return self.find(term) is not None

    def find(self, term: str) -> tuple[str, int] | None:
        """Where the term ends: ("n", index in .n) for English terms, ("sq", index in .sq) otherwise."""
        t = norm(term)
        if not t:
            return None
        if _ascii(t):
            rx = _term_re(t)
            m = rx.search(self.n) if rx else None
            return ("n", m.end()) if m else None
        st = squash(t)
        i = self.sq.find(st) if st else -1
        return ("sq", i + len(st)) if i >= 0 else None

    def any(self, terms) -> str | None:
        for t in terms or ():
            if self.has(t):
                return t
        return None


# ---- look-alikes and keyword spam -------------------------------------------------------------

# "アンダーカバー好きに" (for Undercover fans), "ナンバーナイン風" (Number Nine style), "系" (type) …
_JP_AFTER = ("系", "風", "っぽ", "ぽい", "ライク", "調", "好き", "タイプ", "みたい", "テイスト", "ファン", "感")
_JP_SPAM = re.compile(r"(好きに|好きな方|好きの方|好きさん|好きにも|好き必見|ファン必見|好きな人|お好きな|系統|系好き|好き向け)")
_EN_AFTER = re.compile(r"^[^a-z0-9]{0,3}(vibes?|style|styled|inspired|esque|aesthetic|type|look ?alike|core)(?![a-z0-9])")
_EN_SPAM = re.compile(r"(?<![a-z0-9])(if you like|fans? of|similar to|in the style of|inspired by|not (?:actually |real )?authentic|dupe|lookalike)(?![a-z0-9])")


def lookalike(text: Text, aliases) -> bool:
    if _JP_SPAM.search(text.n) or _EN_SPAM.search(text.n):
        return True
    for a in aliases or ():
        hit = text.find(a)
        if not hit:
            continue
        where, end = hit
        if where == "n":
            if _EN_AFTER.search(text.n[end:end + 16]):
                return True
            tail = squash(text.n[end:end + 6])
        else:
            tail = text.sq[end:end + 4]
        if tail.startswith(_JP_AFTER):
            return True
    return False


# ---- categories -------------------------------------------------------------------------------

LEATHER = ("leather", "lambskin", "cowhide", "horsehide", "calfskin", "sheepskin", "レザー", "本革", "羊革", "牛革", "馬革",
           "ラムレザー", "カウレザー", "ホースハイド", "カウハイド", "シープスキン", "ラムスキン")

# (category, terms). The longest matching term wins; on a tie the earlier category wins, so clothing
# beats accessories ("ベルト付きコート" is a coat) and "Tシャツ" beats "シャツ".
CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    ("setup", ("setup", "set up", "suit", "セットアップ", "スーツ", "上下セット", "上下")),
    ("leather jacket", ("leather jacket", "riders jacket", "rider jacket", "biker jacket", "riders", "レザージャケット",
                        "ライダースジャケット", "ライダース", "シングルライダース", "ダブルライダース", "レザーブルゾン")),
    ("coat", ("coat", "*coat", "trench", "peacoat", "duffle", "chesterfield", "overcoat", "parka coat", "コート", "トレンチ",
              "ダッフル", "チェスター", "モッズコート", "ピーコート", "pコート")),
    ("jacket", ("jacket", "blouson", "bomber", "ma-1", "m-65", "anorak", "windbreaker", "track top", "trucker", "ジャケット",
                "ブルゾン", "ボンバー", "ma1", "アノラック", "ジャージ", "gジャン", "カバーオール", "トラックジャケット")),
    ("vest", ("vest", "gilet", "ベスト", "ジレ")),
    ("knit", ("knit", "sweater", "cardigan", "jumper", "mohair", "ニット", "セーター", "カーディガン", "モヘア", "モヘヤ")),
    ("hoodie", ("hoodie", "hooded", "sweatshirt", "crewneck", "zip up", "zip-up", "パーカー", "パーカ", "フーディ", "フーディー",
                "スウェット", "スエット", "トレーナー", "ジップアップ")),
    ("tee", ("t-shirt", "tshirt", "tee", "tees", "longsleeve", "tank top", "tシャツ", "ティーシャツ", "カットソー", "ロンt",
             "ロンティー", "タンクトップ", "半袖tシャツ", "長袖tシャツ")),
    ("shirt", ("shirt", "blouse", "flannel", "シャツ", "ブラウス", "ネルシャツ")),
    ("dress", ("dress", "ワンピース", "ドレス")),
    ("shorts", ("shorts", "short pants", "ショーツ", "ハーフパンツ", "ショートパンツ")),
    ("denim", ("jeans", "denim", "denim pants", "selvedge", "ジーンズ", "デニム", "デニムパンツ", "ジーパン")),
    ("pants", ("pants", "trousers", "slacks", "bondage", "cargo", "chinos", "joggers", "sweatpants", "flares",
               "パンツ", "スラックス", "トラウザー", "トラウザーズ", "ボンテージ", "ボンデージ", "カーゴ", "チノ",
               "フレアパンツ", "スウェットパンツ", "スエットパンツ")),
    ("skirt", ("skirt", "スカート")),
    ("boots", ("boots", "boot", "ブーツ", "エンジニアブーツ", "ロングブーツ")),
    ("shoes", ("sneakers", "sneaker", "shoes", "loafers", "loafer", "derby", "creepers", "creeper", "sandals", "スニーカー",
               "シューズ", "ローファー", "クリーパー", "サンダル", "靴", "ダービー", "革靴")),
    ("bag", ("bag", "tote", "backpack", "rucksack", "messenger", "pouch", "clutch", "バッグ", "トート", "リュック",
             "ショルダーバッグ", "ショルダーポーチ", "ポーチ", "クラッチ", "サコッシュ", "ボストンバッグ", "ボディバッグ")),
    ("wallet", ("wallet", "card case", "coin case", "財布", "ウォレット", "カードケース", "コインケース", "長財布")),
    ("belt", ("belt", "ベルト")),
    ("hat", ("hat", "cap", "beanie", "bucket hat", "ハット", "キャップ", "帽子", "ビーニー", "ニット帽", "ニットキャップ")),
    ("accessory", ("necklace", "ring", "bracelet", "pendant", "earring", "earrings", "keychain", "sunglasses", "glasses",
                   "scarf", "muffler", "bandana", "gloves", "socks", "tie", "ネックレス", "リング", "指輪", "ブレスレット",
                   "ペンダント", "ピアス", "イヤリング", "キーホルダー", "キーリング", "サングラス", "メガネ", "眼鏡", "マフラー",
                   "ストール", "スカーフ", "バンダナ", "手袋", "グローブ", "ソックス", "靴下", "ネクタイ")),
]
CATEGORY_NAMES = [c for c, _ in CATEGORIES] + ["other"]


# Cut names that contain another item's name: "bootcut jeans" are jeans, not boots.
_CUTS = re.compile(r"(?<![a-z0-9])boot[^a-z0-9]?cut(?![a-z0-9])|ブーツカット")


def category(text: Text) -> str:
    if _CUTS.search(text.n):
        rest = Text(_CUTS.sub(" ", text.n))
        found = category(rest)
        return "pants" if found == "other" else found
    best, best_key = "other", (0, 0)
    for rank, (cat, terms) in enumerate(CATEGORIES):
        for t in terms:
            if text.has(t):
                key = (len(squash(t.lstrip("*"))), -rank)
                if key > best_key:
                    best, best_key = cat, key
    if best == "jacket" and text.any(LEATHER):
        return "leather jacket"
    return best


# Grailed files every listing under a category path such as "outerwear.leather_jackets";
# that beats guessing from the title. Checked in order: "denim_jackets" is a jacket, not denim.
_HINTS: list[tuple[str, tuple[str, ...]]] = [
    ("leather jacket", ("leather_jackets",)),
    ("coat", ("heavy_coats", "parkas", "raincoats", "cloaks", "coats", "trench")),
    ("jacket", ("bombers", "denim_jackets", "light_jackets", "blazers", "jackets")),
    ("vest", ("vests",)),
    ("knit", ("sweaters", "knitwear", "cardigans")),
    ("hoodie", ("sweatshirts", "hoodies")),
    ("tee", ("short_sleeve", "long_sleeve", "t_shirts", "tank_tops", "jerseys", "tees")),
    ("shirt", ("button_ups", "polos", "shirting", "blouses", "shirts")),
    ("shorts", ("shorts",)),
    ("denim", ("denim", "jeans")),
    ("skirt", ("skirts",)),
    ("dress", ("dresses",)),
    ("pants", ("pants", "trousers", "joggers", "leggings", "overalls", "jumpsuits")),
    ("setup", ("suits", "tuxedos")),
    ("boots", ("boots",)),
    ("shoes", ("sneakers", "shoes", "sandals", "slip_ons", "loafers", "heels", "flats", "mules")),
    ("bag", ("bags", "luggage")),
    ("wallet", ("wallets",)),
    ("belt", ("belts",)),
    ("hat", ("hats",)),
    ("accessory", ("jewelry", "watches", "glasses", "sunglasses", "gloves", "scarves", "socks", "ties", "keychains")),
]


def category_from_hint(hint) -> str | None:
    """Our item type from a marketplace's own category, or None when it doesn't say."""
    if not hint or not isinstance(hint, str):
        return None
    h = re.sub(r"[\s&/-]+", "_", norm(hint))
    for cat, keys in _HINTS:
        if any(k in h for k in keys):
            return cat
    return None


# ---- seasons and archive signals --------------------------------------------------------------

_SEASON_CODE = {"aw": "AW", "fw": "AW", "a/w": "AW", "f/w": "AW", "秋冬": "AW", "ss": "SS", "s/s": "SS", "春夏": "SS"}
_SEASON_RES = (
    re.compile(r"(?<![a-z0-9])(aw|fw|ss|a/w|s/s|f/w)\s?'?((?:19|20)?\d{2})(?![0-9])"),
    re.compile(r"(?<![0-9])((?:19|20)?\d{2})\s?'?(aw|fw|ss|a/w|s/s|f/w)(?![a-z])"),
    re.compile(r"(?<![0-9])((?:19|20)?\d{2})\s?年?\s?(秋冬|春夏)"),
)
_YEAR = re.compile(r"(?<![0-9])(19[89]\d|20[0-3]\d)(?:年|s)?(?![0-9])")
_DECADE = re.compile(r"(?<![0-9a-z])(80|90|00)(?:'?s|年代)(?![a-z])")

ARCHIVE_STRONG = ("archive", "アーカイブ", "初期", "本人期", "名作", "傑作")
ARCHIVE_WEAK = ("vintage", "ヴィンテージ", "ビンテージ", "old", "オールド", "y2k", "rare", "レア", "希少", "激レア",
                "デッドストック", "deadstock", "dead stock")


def _full_year(y: str) -> int:
    n = int(y)
    if len(y) == 4:
        return n
    return 1900 + n if n >= 80 else 2000 + n


def season(text: Text) -> tuple[str, int] | None:
    """("AW05", 2005) from "AW05", "05aw", "2005年秋冬" …"""
    this_year = datetime.now().year
    for i, rx in enumerate(_SEASON_RES):
        for m in rx.finditer(text.n):
            code, yr = (m.group(1), m.group(2)) if i == 0 else (m.group(2), m.group(1))
            year = _full_year(yr)
            if 1980 <= year <= this_year + 1:
                return f"{_SEASON_CODE[code]}{year % 100:02d}", year
    return None


def archive_signal(text: Text, brand: dict, found_season: tuple[str, int] | None) -> str | None:
    """"yes" for a dated or named archive piece, "maybe" for weaker hints, None for nothing or a recent season."""
    until = int(brand.get("archive_until") or 2012)
    if found_season:
        return "yes" if found_season[1] <= until else None
    if brand.get("always_archive"):
        return "yes"
    if text.any(brand.get("archive_words")) or text.any(ARCHIVE_STRONG):
        return "yes"
    years = [int(y) for y in _YEAR.findall(text.n)]
    if any(1985 <= y <= until for y in years):
        return "maybe"
    if _DECADE.search(text.n) or text.any(ARCHIVE_WEAK):
        return "maybe"
    return None
