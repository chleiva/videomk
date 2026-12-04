"""Guard (owner decision, 4 Dec 2026, firm): no user-facing text may relate credits to minutes or seconds of video.

Credits and minutes cannot be compared (length, look, quality, extras and attachments all change the price), so no surface says
"20 credits make up to a minute", "credits for each started minute", "+1 credit per minute", "1 min = 1 credit", "a 61-second video costs 2"
or the same in Spanish, Korean or Japanese. We explain credits without a rate ("the exact number depends on its length, look and quality,
and you see it before you start") and the app always shows the exact credits of a video before it starts. Plan allowances
("300 credits a month") stay: they relate credits to a plan, not to minutes.

What is scanned (every user-facing text catalog): the web catalogs (frontend/src/i18n/*.json), the public legal pages (frontend/src/data/legal/*.ts
string literals), the server's words (common/i18n.py, i18n_koja.py, pricing_labels.py, delivery.py, understood.py, plans_api.py,
capabilities_api.py string literals, docstrings and comments excluded), the iOS string catalog, the Android string files (res/values*/),
and the store listing draft (docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md). Internal engineering docs about the pricing model
(docs/PRICING_*.md, the margin report, knob names such as cutout_credits_per_minute) are not user-facing and are not scanned.

A text breaks the rule when ONE sentence holds a credit word (or a price word) and a time unit (minute, min, second; minuto, segundo;
N분, N초, 분당; N分, N秒, 分あたり, 分ごと). The allow-list below names the few sentences that mention time and credits without any rate
(an account deletion that "takes minutes", a countdown before a video starts) and why. Run: cd backend && python3 -m pytest tests/test_no_credit_minute_wording.py
"""
import ast
import glob
import json
import os
import re
import xml.etree.ElementTree as ET

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

CREDIT = re.compile(r"cr[eé]dit|크레딧|クレジット", re.I)
PRICE = re.compile(r"\bcosts?\b|\bcuestan?\b|\bprice\b|\bprecio\b|가격|料金", re.I)   # not 요금 alone: 요금제 is "plan"
TIME = re.compile(
    r"\b(?:minutes?|mins?|minutos?|seconds|secs?|segundos|segs?)\b"   # en, es (also "1 min", "/min", "per minute", "por minuto")
    r"|\b(?:\d+|\}|a|one|per|each|every|un|por|cada)[\s-]+(?:second|segundo)\b"   # a time "second", not the ordinal ("second voice", "segundo idioma")
    r"|(?:\d|\})\s*(?:분|초)|분당|분마다|매\s?분"                          # ko: N분, N초, per minute
    r"|(?:\d|\}|[一二三])\s*(?:分(?!け)|秒)|分あたり|毎分|分ごと",           # ja: N分, N秒, per minute (not 分け "split")
    re.I)
SPLIT = re.compile(r"(?<=[.!?。！？])\s+|(?<=[。！？])|\n|\s[·・]\s|·")

# (file glob, key or text fragment) -> why it is not a credits/minutes relation. Keep this list short and specific.
ALLOW = {
    ("*", "delete.next.data"): "deleting an account removes credits 'within minutes': a time to delete, not a price",
    ("frontend/src/data/legal/*.ts", "free credits being collected twice"): "free credits are not collected twice to one person: not a price ratio",
    ("frontend/src/data/legal/*.ts", "se obtengan dos veces"): "the Spanish twin: free credits are not collected twice",
    ("*", "lv.degraded"): "half of a degraded part's credits were RETURNED: a refund statement, not a price ratio",
    ("*", "settings.brand.card_hint"): "the brand end card adds about 2 seconds and uses NO credits: not a rate",
    ("*", "brandkit_card_hint"): "the Android twin of settings.brand.card_hint",
    ("docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md", "videos up to 12 minutes"): "the review account's plan limits (longest video) and its balance: no rate",
    ("*", "the data goes within minutes"): "the account deletion takes minutes: not a price",
    ("*", "desaparecen en pocos minutos"): "the account deletion takes minutes: not a price",
}


def _strip_placeholders(s: str) -> str:
    s = re.sub(r"\$\{[^}]*\}", "{}", s)                  # TS template expressions
    s = re.sub(r"\{\s*[A-Za-z_][\w.]*", "{", s)           # ICU / format argument NAMES ({seconds}, {count, plural, ...}), never the words inside
    return re.sub(r"%(?:\d+\$)?(?:lld|ld|d|@|s)", "{}", s)   # printf args


# Lead correction 4 Dec 2026: no numeric ratio between prices either ("4K uses 3 times the credits", "{n}x credits", "twice as much", 3배, 3倍):
# the real multipliers differ by server and by length (production v2 stores 6, long videos have their own rates), so a number misleads.
RATIO = re.compile(
    r"(?:\d|\})\s*(?:x|×)(?![\w])|(?<![\w])(?:x|×)\s*(?:\d|\{)"                       # 3x, {n}x, ×3, 4K = {}×
    r"|\b(?:times|veces|twice|double|doble|triple|thrice|half as|la mitad)\b"           # N times, twice, el doble
    r"|(?:\d|\})\s*(?:배|倍)|두\s?배|세\s?배|二倍|三倍|半分",                              # ko 3배, ja 3倍
    re.I)
COSTLY = re.compile(r"cr[eé]dit|크레딧|クレジット|\bcosts?\b|\bcuestan?\b|\bprice\b|\bprecio\b|가격|料金|4K(?![A-Za-z0-9])|\bcuesta\b", re.I)


def sentence_violations(text: str):
    """The sentences of `text` that relate credits (or a price) to a time unit, or state a numeric ratio between credit prices."""
    out = []
    for sent in SPLIT.split(_strip_placeholders(text or "")):
        if (TIME.search(sent) and (CREDIT.search(sent) or PRICE.search(sent))) or (RATIO.search(sent) and COSTLY.search(sent)):
            out.append(sent.strip())
    return out


# ---- extractors: (file, key, text) -------------------------------------------------------------------------------

def _rel(p):
    return os.path.relpath(p, ROOT)


def _json_catalogs():
    for p in sorted(glob.glob(os.path.join(ROOT, "frontend", "src", "i18n", "*.json"))):
        def walk(o, pre=""):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield from walk(v, f"{pre}{k}" if not pre else f"{pre}.{k}")
            elif isinstance(o, str):
                yield pre, o
        for k, v in walk(json.load(open(p, encoding="utf-8"))):
            yield _rel(p), k, v


_TS_STR = re.compile(r'"((?:[^"\\\n]|\\.)*)"|`((?:[^`\\]|\\.)*)`|\'((?:[^\'\\\n]|\\.)*)\'', re.S)


def _ts_strings(p):
    src = open(p, encoding="utf-8").read()
    src = re.sub(r"/\*.*?\*/", " ", src, flags=re.S)
    src = re.sub(r"(^|\s)//[^\n]*", r"\1", src)   # line comments (a URL's "https://" has no space before the slashes)
    for m in _TS_STR.finditer(src):
        s = next(g for g in m.groups() if g is not None)
        line = src.count("\n", 0, m.start()) + 1
        yield f"line {line}", s


def _legal_ts():
    for p in sorted(glob.glob(os.path.join(ROOT, "frontend", "src", "data", "legal", "*.ts"))):
        if p.endswith(".test.ts"):
            continue
        for k, v in _ts_strings(p):
            yield _rel(p), k, v


SERVER = ["backend/lambdas/common/i18n.py", "backend/lambdas/common/i18n_koja.py", "backend/lambdas/common/pricing_labels.py", "backend/lambdas/common/delivery.py",
          "backend/lambdas/common/understood.py", "backend/lambdas/plans_api.py", "backend/lambdas/capabilities_api.py"]


def _py_strings(p):
    tree = ast.parse(open(p, encoding="utf-8").read())
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr) \
                and isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
            docs.add(id(node.body[0].value))
    keyed = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and isinstance(k.value, str):
                    keyed[id(v)] = k.value
                    docs.add(id(k))   # a key ("credits.unit.minute") is a name, not words
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs:
            yield keyed.get(id(node), f"line {node.lineno}"), node.value
        elif isinstance(node, ast.JoinedStr):
            yield keyed.get(id(node), f"line {node.lineno}"), "".join(v.value if isinstance(v, ast.Constant) else "{}" for v in node.values)


def _server():
    for rel in SERVER:
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            for k, v in _py_strings(p):
                yield rel, k, v


def _ios():
    for p in glob.glob(os.path.join(ROOT, "mobile", "ios", "**", "*.xcstrings"), recursive=True):
        d = json.load(open(p, encoding="utf-8"))
        for key, entry in d.get("strings", {}).items():
            def walk(o, loc):
                if isinstance(o, dict):
                    if "stringUnit" in o:
                        yield loc, o["stringUnit"].get("value", "")
                    for v in o.values():
                        yield from walk(v, loc)
            for loc, l in entry.get("localizations", {}).items():
                for _, v in walk(l, loc):
                    yield _rel(p), f"{key} [{loc}]", v


def _android():
    for p in sorted(glob.glob(os.path.join(ROOT, "mobile", "android", "app", "src", "main", "res", "values*", "*.xml"))):
        try:
            root = ET.parse(p).getroot()
        except ET.ParseError:
            continue
        for el in root:
            if el.tag == "string":
                yield _rel(p), el.get("name"), "".join(el.itertext())
            elif el.tag in ("plurals", "string-array"):
                for i, it in enumerate(el):
                    yield _rel(p), f"{el.get('name')}[{it.get('quantity') or i}]", "".join(it.itertext())


STORE_DOCS = ["docs/STORE_SUBMISSION_PACKAGE_2026-11-30.md"]


def _store_docs():
    for rel in STORE_DOCS:
        p = os.path.join(ROOT, rel)
        if os.path.exists(p):
            inside = False   # only the blocks pasted into the stores (between "----8<----" lines); the notes around them are for us
            for i, line in enumerate(open(p, encoding="utf-8"), 1):
                if line.strip() == "----8<----":
                    inside = not inside
                elif inside:
                    yield rel, f"line {i}", line


SURFACES = {"web catalogs": _json_catalogs, "legal pages": _legal_ts, "server words": _server, "iOS strings": _ios, "Android strings": _android, "store listing": _store_docs}


def _allowed(rel, key, sent):
    import fnmatch
    for (g, frag), _why in ALLOW.items():
        if (g == "*" or fnmatch.fnmatch(rel, g)) and (frag == key.split(" [")[0] or frag in sent):
            return True
    return False


def unallowed_sentences(text, rel="", key=""):
    """The sentences of `text` that break the rule and are not on the allow-list (used on the built site pages too)."""
    return [s for s in sentence_violations(text) if not _allowed(rel, key, s)]


def find_all():
    hits = []
    for surface, fn in SURFACES.items():
        for rel, key, text in fn():
            for sent in sentence_violations(text):
                if not _allowed(rel, key, sent):
                    hits.append((surface, rel, key, sent[:160]))
    return hits


# ---- the rules themselves ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "20 credits make up to a minute of video.", "1 credit makes up to 1 minute of video, rounded up.", "1 min = 1 credit", "+3 credits per minute",
    "20 credits for each started minute", "A 10-second and a 60-second video cost the same. A 61-second video costs twice as much.", "4K: 3 credits/min",
    "1 minute costs 1 credit.", "20 créditos alcanzan para un minuto de video.", "20 créditos por cada minuto iniciado", "+2 créditos por minuto",
    "{unit, plural, other {#크레딧}}으로 최대 1분 길이의 동영상을 만들 수 있어요.", "분당 +{count, plural, other {#크레딧}}", "시작된 매 분마다 20 크레딧",
    "A 4K video uses {k4} times the credits of the same video in 1080p.", "4K costs %1$dx the credits.", "{n}x credits", "4K = {n}×", "4K cuesta {n} veces los créditos.",
    "A 61-second video costs twice as much.", "4K는 %lld배예요.", "4K는 크레딧이 {n}배 들어요.", "4Kはクレジットが{n}倍かかります。", "クレジット%lld倍",
    "1分あたり+{count, plural, other {#クレジット}}", "開始した分ごとに20クレジット", "20クレジットで最長1分の動画を作成できます。", "1分 = 1クレジット",
])
def test_the_rule_catches_every_form_of_a_rate(text):
    assert sentence_violations(text), text


@pytest.mark.parametrize("text", [
    "Pro. 300 credits a month, released every week. Videos up to 5 minutes.", "{credits} credits · starts in {seconds} s",
    "About {n} min left. Stopping now returns {returns} of {of, plural, one {# credit} other {# credits}}.",
    "Each video uses credits. The exact number depends on its length, look and quality, and you see it before you start.",
    "{count, plural, other {#크레딧}} · {seconds}초 후 시작", "内容の付与分のクレジット、毎週分けて付与されます。", "배경에서 인물을 분리하면 크레딧이 더 들어요.",
    "Pro。毎月300クレジット、毎週分けて付与されます。最長5分の動画。", "A 4K video uses more credits than the same video in 1080p.", "4K는 크레딧이 더 들어요.",
])
def test_plan_allowances_countdowns_and_plain_explanations_pass(text):
    assert not sentence_violations(text), sentence_violations(text)


def test_no_user_facing_text_relates_credits_to_minutes():
    hits = find_all()
    assert not hits, "credits related to minutes (owner decision 4 Dec 2026):\n" + "\n".join(f"  [{s}] {f} :: {k} :: {t}" for s, f, k, t in hits)


def test_every_surface_was_actually_scanned():
    """A moved or renamed catalog must not silently empty the scan."""
    for surface, fn in SURFACES.items():
        assert sum(1 for _ in fn()) > 20, surface
