"""Reading listing titles in Japanese and English: brand matching, junk and look-alike filters,
item category, season codes (AW05, 05SS, 2005年秋冬) and how "archive" a piece looks."""
from __future__ import annotations

import re
import unicodedata
from datetime import datetime

_SPACE = re.compile(r"\s+")
_KANA_LETTER = re.compile(r"[\u30a1-\u30fa\u30fc]")  # katakana letters and ー, but not the ・ separator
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

    __slots__ = ("raw", "n", "sq", "_at")

    def __init__(self, *parts: str | None):
        self.raw = " ".join(p for p in parts if p)
        self.n = norm(self.raw)
        self.sq = squash(self.raw)
        self._at: list[int] | None = None

    def _sq_index(self, i: int) -> int:
        """The place in .sq of the character at .n[i] (.sq is .n without spaces and punctuation)."""
        if self._at is None:
            at, k = [], 0
            for ch in self.n:
                at.append(k)
                if not _SQUASH.fullmatch(ch):
                    k += 1
            self._at = at + [k]
        return self._at[i]

    def _hit(self, term: str, name: bool = False) -> tuple[str, int, int] | None:
        """(where, start, end) of the first place the term is: "n" for English terms, matched as whole
        words in .n, "sq" for Japanese ones, matched in .sq. With name, a Japanese name in katakana must
        start a word, so "アンダーカバー" in "エンジンアンダーカバー" (a car's engine undercover) or "スウェア" in
        "テニスウェア" (tennis wear) isn't the brand; it's looked for in .n first, where spaces still split words."""
        t = norm(term)
        if not t:
            return None
        if _ascii(t):
            rx = _term_re(t)
            m = rx.search(self.n) if rx else None
            return ("n", m.start(), m.end()) if m else None
        st = squash(t)
        if not st:
            return None
        kana = name and bool(_KANA_LETTER.match(st[0]))
        for where, hay in ((("n", self.n), ("sq", self.sq)) if kana else (("sq", self.sq),)):
            i = hay.find(st)
            while i >= 0:
                if not kana or i == 0 or not _KANA_LETTER.match(hay[i - 1]):
                    return where, i, i + len(st)
                i = hay.find(st, i + 1)
        return None

    def has(self, term: str) -> bool:
        return self._hit(term) is not None

    def find(self, term: str) -> tuple[str, int] | None:
        """Where the term ends: ("n", index in .n) for English terms, ("sq", index in .sq) otherwise."""
        h = self._hit(term)
        return (h[0], h[2]) if h else None

    def find_name(self, term: str) -> tuple[str, int] | None:
        """Like find, for a brand's name: in katakana it must start a word (see _hit)."""
        h = self._hit(term, name=True)
        return (h[0], h[2]) if h else None

    def any(self, terms) -> str | None:
        for t in terms or ():
            if self.has(t):
                return t
        return None

    def any_name(self, terms) -> str | None:
        for t in terms or ():
            if self.find_name(t):
                return t
        return None

    def first_at(self, names) -> int | None:
        """Where the earliest of these names starts, in .sq characters, so English and Japanese compare."""
        best = None
        for t in names or ():
            h = self._hit(t, name=True)
            if h:
                at = self._sq_index(h[1]) if h[0] == "n" else h[1]
                best = at if best is None else min(best, at)
        return best

    def spans(self, term: str) -> list[tuple[int, int]]:
        """Every place the term is, as (start, end) in .sq characters."""
        t = norm(term)
        if not t:
            return []
        if _ascii(t):
            rx = _term_re(t)
            return [(self._sq_index(m.start()), self._sq_index(m.end())) for m in rx.finditer(self.n)] if rx else []
        st = squash(t)
        out, i = [], self.sq.find(st) if st else -1
        while i >= 0:
            out.append((i, i + len(st)))
            i = self.sq.find(st, i + 1)
        return out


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
        hit = text.find_name(a)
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


# Brands sellers put in titles as search words. With the other brands being watched, they show when a
# title is a list of search words rather than this brand's piece (see stuffed). Each entry is one brand's
# spellings; short katakana that hides in ordinary words (ソフ in ソフト, カラー for kolor) is left out.
OTHER_BRANDS: tuple[tuple[str, ...], ...] = (
    ("lounge lizard", "ラウンジリザード"), ("crimie", "クライミー"), ("ron herman", "ロンハーマン"), ("edifice", "エディフィス"),
    ("frapbois", "フラボア"), ("bedwin", "ベドウィン"), ("roark", "ロアーク"), ("old joe", "オールドジョー"), ("calee",),
    ("remi relief", "レミレリーフ"), ("nepenthes", "ネペンテス"), ("needles", "ニードルス", "ニードルズ"),
    ("sasquatchfabrix", "サスクワッチ"), ("soloist", "ソロイスト"), ("hysteric glamour", "ヒステリックグラマー"),
    ("neighborhood", "ネイバーフッド"), ("wtaps", "ダブルタップス"), ("wacko maria", "ワコマリア"), ("visvim", "ビズビム"),
    ("kapital", "キャピタル"), ("nonnative", "ノンネイティブ"), ("uniform experiment", "ユニフォームエクスペリメント"),
    ("fragment design", "フラグメント"), ("tenderloin", "テンダーロイン"), ("bounty hunter", "バウンティハンター", "バウンティーハンター"),
    ("lad musician", "ラッドミュージシャン"), ("julius", "ユリウス"), ("14th addiction", "フォーティーンスアディクション"),
    ("ifsixwasnine", "イフシックスワズナイン"), ("roen", "ロエン"), ("mihara yasuhiro", "miharayasuhiro", "ミハラヤスヒロ"),
    ("junya watanabe", "ジュンヤワタナベ"), ("comme des garcons", "コムデギャルソン"), ("yohji yamamoto", "ヨウジヤマモト"),
    ("issey miyake", "イッセイミヤケ"), ("rick owens", "リックオウエンス"), ("margiela", "マルジェラ"),
    ("helmut lang", "ヘルムートラング"), ("raf simons", "ラフシモンズ"), ("saint laurent", "サンローラン"), ("celine", "セリーヌ"),
    ("chrome hearts", "クロムハーツ"), ("supreme", "シュプリーム"), ("stussy", "ステューシー"),
    ("a bathing ape", "bape", "アベイシングエイプ"), ("sacai", "サカイ"), ("glad hand", "グラッドハンド"), ("cootie", "クーティー"),
    ("diesel", "ディーゼル"), ("vivienne westwood", "ヴィヴィアンウエストウッド", "ヴィヴィアンウェストウッド"),
    ("jean paul gaultier", "ゴルチエ"), ("balenciaga", "バレンシアガ"), ("givenchy", "ジバンシィ", "ジバンシー"),
    ("prada", "プラダ"), ("gucci", "グッチ"), ("louis vuitton", "ルイヴィトン"), ("hermes", "エルメス"),
    ("burberry", "バーバリー"), ("ralph lauren", "ラルフローレン"), ("rrl",), ("patagonia", "パタゴニア"),
    ("the north face", "ノースフェイス"), ("beams", "ビームス"), ("united arrows", "ユナイテッドアローズ"),
    ("mastermind", "マスターマインド"), ("shellac", "シェラック"), ("rip van winkle", "ripvanwinkle", "リップヴァンウィンクル"),
    ("pledge", "プレッジ"), ("l.g.b", "ルグランブルー"), ("wjk",), ("akm",), ("junhashimoto", "ジュンハシモト"),
    ("1piu1uguale3",), ("kmrii",),
)

# "Supreme × UNDERCOVER", "NUMBER (N)INE x KEI", "BEAMS別注": two brands' names on one piece.
COLLAB = re.compile(r"×|(?<![a-z0-9])x(?![a-z0-9])|コラボ|collab|別注")


def stuffed(text: Text, names, others) -> bool:
    """A title that lists brands as search words isn't this brand's piece. Two kinds: two or more other
    brands, one of them before this brand's name ("ラウンジリザード チェックシャツ フラボア RRL ナンバーナイン ロアーク …"
    is a Lounge Lizard shirt), or this brand's name only in the second half, next to another brand, with no
    collab mark ("ヴィンテージ オンブレチェックジャケット ニルバーナ ナンバーナイン ワコマリア").
    `others` holds one tuple of spellings per brand."""
    mine = text.first_at(names)
    if mine is None:  # only the site's brand tag named it
        return False
    seen = [at for at in (text.first_at(o) for o in others) if at is not None]
    if len(seen) >= 2 and min(seen) < mine:
        return True
    return bool(seen) and mine > len(text.sq) / 2 and not COLLAB.search(text.n)


def other_brands(brand: dict, brands: list[dict]) -> list[tuple[str, ...]]:
    """Spellings of every brand but this one: the other watched brands, then OTHER_BRANDS. A brand named
    in this one's name or searches is its own maker ("Craig Morrison" for "Craig Morrison Bug Bag"), not another."""
    mine = {norm(a) for a in brand.get("match") or [brand.get("name", "")]}
    own = Text(brand.get("name"), *(brand.get("search_en") or []), *(brand.get("search_jp") or []))
    groups = [tuple(b.get("match") or [b.get("name", "")]) for b in brands if b.get("name") != brand.get("name")]
    return [g for g in groups + list(OTHER_BRANDS) if g and not mine & {norm(x) for x in g} and not own.any(g)]


def tag_fits(tag: str, brand: dict, brands: list[dict]) -> bool:
    """Whether a site's brand tag can be this brand: it names the brand, or the brand's maker (a Craig
    Morrison Bug Bag is tagged Craig Morrison), or is a short form of its name ("Swear" for Swear London)."""
    t = Text(tag)
    if t.any(brand.get("match") or [brand.get("name", "")]):
        return True
    own = Text(brand.get("name"), *(brand.get("match") or []), *(brand.get("search_en") or []),
               *(brand.get("search_jp") or []))
    if own.any([tag]):
        return True
    makers = (b.get("match") or [b.get("name", "")] for b in brands if b.get("name") != brand.get("name"))
    return any(t.any(g) for g in makers if own.any(g))


# ---- categories -------------------------------------------------------------------------------

LEATHER = ("leather", "lambskin", "cowhide", "horsehide", "calfskin", "sheepskin", "レザー", "本革", "羊革", "牛革", "馬革",
           "ラムレザー", "カウレザー", "ホースハイド", "カウハイド", "シープスキン", "ラムスキン")

# (category, terms). The longest matching term wins; on a tie the earlier category wins, so clothing
# beats accessories ("ベルト付きコート" is a coat) and "Tシャツ" beats "シャツ". A term right before another
# item's term only describes it (see category).
CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    ("setup", ("setup", "set up", "suit", "セットアップ", "スーツ", "上下セット", "上下")),
    ("leather jacket", ("leather jacket", "riders jacket", "rider jacket", "biker jacket", "riders", "レザージャケット",
                        "ライダースジャケット", "ライダース", "シングルライダース", "ダブルライダース", "レザーブルゾン")),
    ("coat", ("coat", "*coat", "trench", "peacoat", "duffle", "chesterfield", "overcoat", "parka coat", "コート", "トレンチ",
              "ダッフル", "チェスター", "モッズコート", "ピーコート", "pコート")),
    ("jacket", ("jacket", "blouson", "bomber", "ma-1", "m-65", "anorak", "windbreaker", "track top", "trucker", "ジャケット",
                "ブルゾン", "ボンバー", "ma1", "アノラック", "ジャージ", "gジャン", "カバーオール", "トラックジャケット",
                "アノラックパーカー", "マウンテンパーカー", "マウンテンパーカ", "ナイロンパーカー")),
    ("vest", ("vest", "gilet", "ベスト", "ジレ")),
    ("knit", ("knit", "sweater", "cardigan", "jumper", "mohair", "ニット", "セーター", "カーディガン", "モヘア", "モヘヤ")),
    ("hoodie", ("hoodie", "hooded", "sweatshirt", "crewneck", "zip up", "zip-up", "パーカー", "パーカ", "フーディ", "フーディー",
                "スウェット", "スエット", "トレーナー", "ジップアップ", "スウェットシャツ", "スエットシャツ")),
    ("tee", ("t-shirt", "tshirt", "tee", "tees", "tee shirt", "longsleeve", "tank top", "tシャツ", "ティーシャツ", "カットソー", "ロンt",
             "ロンティー", "タンクトップ", "半袖tシャツ", "長袖tシャツ")),
    ("shirt", ("shirt", "blouse", "flannel", "シャツ", "ブラウス", "ネルシャツ")),
    ("dress", ("dress", "ワンピース", "ドレス")),
    ("shorts", ("shorts", "short pants", "ショーツ", "ハーフパンツ", "ショートパンツ")),
    ("denim", ("jeans", "denim", "denim pants", "selvedge", "ジーンズ", "デニム", "デニムパンツ", "ジーパン")),
    ("pants", ("pants", "trousers", "slacks", "bondage", "cargo", "chinos", "joggers", "sweatpants", "flares",
               "パンツ", "スラックス", "トラウザー", "トラウザーズ", "ボンテージ", "ボンデージ", "カーゴ", "チノ",
               "フレアパンツ", "スウェットパンツ", "スエットパンツ", "ボトム", "ボトムス")),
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


_JUST_DENIM = ("denim", "デニム")
_ATTACHED = re.compile(r".{0,3}?(付|つき)")  # "ベルト付き", "ブーツカバー付き": comes with it


def category(text: Text) -> str:
    if _CUTS.search(text.n):
        rest = Text(_CUTS.sub(" ", text.n))
        found = category(rest)
        return "pants" if found == "other" else found
    hits = [(cat, rank, len(squash(t.lstrip("*"))), start, end, t)
            for rank, (cat, terms) in enumerate(CATEGORIES) for t in terms for start, end in text.spans(t)]
    if not hits:
        return "other"

    def describes(h) -> bool:
        # In "ニット パンツ" (knit pants), "デニムジャケット" or "denim jacket" the last word is the item and the one
        # just before it describes it, unless the later one comes with it ("パンツ ベルト付き" are pants).
        # Denim pants stay denim.
        return any(o[0] != h[0] and 0 <= o[3] - h[4] <= 2 and not (h[0] == "denim" and o[0] == "pants")
                   and not _ATTACHED.match(text.sq, o[4]) for o in hits)

    items = [h for h in hits if not describes(h)] or hits
    top = max(items, key=lambda h: (h[2], -h[1]))
    if top[5] in _JUST_DENIM:
        # "Denim" alone may be a line ("NUMBER (N)INE DENIM … プルオーバーパーカー" is a hoodie): any other
        # item word but pants beats it.
        rest = [h for h in items if h[0] not in ("denim", "pants")]
        top = max(rest, key=lambda h: (h[2], -h[1])) if rest else top
    best = top[0]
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
