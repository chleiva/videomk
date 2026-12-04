"""R447 (docs/SCENE_I18N_R447.md): the words the engine scenes draw by themselves are in the VIDEO'S language, and a definition's footer says what it is.

Pure data and pure functions: no model, no AWS, no canvas, no clock. Everything here runs only with the knob `scene_i18n_on` (the timeline carries `scene_i18n: <code>`); without it the scenes draw the English words they
always drew and nothing in this module is called.

  text(key, lang)               a fixed word or phrase of a scene (ORIGIN, EXAMPLE, Note, Total, "Source:", the map's footnote, a placeholder line ...), EN ES FR DE PT IT NL PL FI, English for any other language
  kicker(type, lang) / chapter  the small label of the R426 overlay (stat, counter, quote, definition) and the chapter word, in the same languages
  definition_footer(props)      what a definition scene's `origin` and `example` really are: ("origin"|"example"|"note"|"" per slot): an `example` is an example only when it uses the term (or a stem of it) or says "for
                                example"; an `origin` only when it looks like one (a year, a century, a language, "from", "coined"); anything else is a "note", and a footer that only repeats the meaning is dropped
  assign(scenes, plan)          the timeline pass: writes `props["footer"]` and removes the dropped texts from the definition scenes; -> counts
"""
import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

LANGS = ("en", "es", "fr", "de", "pt", "it", "nl", "pl", "fi", "ko", "ja")   # ko, ja: Korean and Japanese videos (knob `narration_cjk_on`)
_NAMES = {"engl": "en", "span": "es", "espa": "es", "fren": "fr", "fran": "fr", "germ": "de", "deut": "de", "port": "pt", "ital": "it", "dutc": "nl", "nede": "nl", "pols": "pl", "poli": "pl", "finn": "fi", "suom": "fi", "kore": "ko", "japa": "ja", "한국어": "ko", "日本語": "ja"}

# key -> {lang: text}. Sentence case; the scene upper-cases what it draws in capitals. "{a}" "{b}" are filled by the caller.
WORDS: Dict[str, Dict[str, str]] = {
    "origin": {"en": "Origin", "es": "Origen", "fr": "Origine", "de": "Herkunft", "pt": "Origem", "it": "Origine", "nl": "Herkomst", "pl": "Pochodzenie", "fi": "Alkuperä", "ko": "기원", "ja": "由来"},
    "example": {"en": "Example", "es": "Ejemplo", "fr": "Exemple", "de": "Beispiel", "pt": "Exemplo", "it": "Esempio", "nl": "Voorbeeld", "pl": "Przykład", "fi": "Esimerkki", "ko": "예시", "ja": "例"},
    "note": {"en": "Note", "es": "Nota", "fr": "Note", "de": "Hinweis", "pt": "Nota", "it": "Nota", "nl": "Opmerking", "pl": "Uwaga", "fi": "Huomio", "ko": "참고", "ja": "注"},
    "total": {"en": "Total", "es": "Total", "fr": "Total", "de": "Gesamt", "pt": "Total", "it": "Totale", "nl": "Totaal", "pl": "Razem", "fi": "Yhteensä", "ko": "합계", "ja": "合計"},
    "of": {"en": "{a} of {b}", "es": "{a} de {b}", "fr": "{a} sur {b}", "de": "{a} von {b}", "pt": "{a} de {b}", "it": "{a} su {b}", "nl": "{a} van {b}", "pl": "{a} z {b}", "fi": "{a} / {b}", "ko": "{b} 중 {a}", "ja": "{b}中{a}"},
    "one_in": {"en": "1 in {b}", "es": "1 de cada {b}", "fr": "1 sur {b}", "de": "1 von {b}", "pt": "1 em cada {b}", "it": "1 su {b}", "nl": "1 op de {b}", "pl": "1 na {b}", "fi": "1 / {b}", "ko": "{b}분의 1", "ja": "{b}分の1"},
    "source": {"en": "Source: ", "es": "Fuente: ", "fr": "Source : ", "de": "Quelle: ", "pt": "Fonte: ", "it": "Fonte: ", "nl": "Bron: ", "pl": "Źródło: ", "fi": "Lähde: ", "ko": "출처: ", "ja": "出典："},
    "borders": {"en": "Borders as of today", "es": "Fronteras actuales", "fr": "Frontières actuelles", "de": "Heutige Grenzen", "pt": "Fronteiras atuais", "it": "Confini attuali", "nl": "Huidige grenzen",
                "pl": "Granice obecne", "fi": "Nykyiset rajat", "ko": "현재 국경", "ja": "現在の国境"},
    "image_unavailable": {"en": "Image unavailable", "es": "Imagen no disponible", "fr": "Image indisponible", "de": "Bild nicht verfügbar", "pt": "Imagem indisponível", "it": "Immagine non disponibile",
                          "nl": "Afbeelding niet beschikbaar", "pl": "Obraz niedostępny", "fi": "Kuva ei saatavilla", "ko": "이미지를 표시할 수 없음", "ja": "画像を表示できません"},
    "images_unavailable": {"en": "Images unavailable", "es": "Imágenes no disponibles", "fr": "Images indisponibles", "de": "Bilder nicht verfügbar", "pt": "Imagens indisponíveis", "it": "Immagini non disponibili",
                           "nl": "Afbeeldingen niet beschikbaar", "pl": "Obrazy niedostępne", "fi": "Kuvat eivät ole saatavilla", "ko": "이미지를 표시할 수 없음", "ja": "画像を表示できません"},
    "video_unavailable": {"en": "Video unavailable", "es": "Vídeo no disponible", "fr": "Vidéo indisponible", "de": "Video nicht verfügbar", "pt": "Vídeo indisponível", "it": "Video non disponibile",
                          "nl": "Video niet beschikbaar", "pl": "Wideo niedostępne", "fi": "Video ei saatavilla", "ko": "영상을 표시할 수 없음", "ja": "動画を表示できません"},
    "illustrative": {"en": "Illustrative image", "es": "Imagen ilustrativa", "fr": "Image d'illustration", "de": "Symbolbild", "pt": "Imagem ilustrativa", "it": "Immagine illustrativa", "nl": "Illustratieve afbeelding",
                     "pl": "Zdjęcie poglądowe", "fi": "Kuvituskuva", "ko": "참고 이미지", "ja": "イメージ画像"},   # R451: the notice of a picture that only illustrates (the first six are the words of R440, engine/qa_defects_r440.ILLUSTRATIVE)
    "slide_unavailable": {"en": "Slide unavailable", "es": "Diapositiva no disponible", "fr": "Diapositive indisponible", "de": "Folie nicht verfügbar", "pt": "Slide indisponível", "it": "Diapositiva non disponibile",
                          "nl": "Dia niet beschikbaar", "pl": "Slajd niedostępny", "fi": "Dia ei saatavilla", "ko": "슬라이드를 표시할 수 없음", "ja": "スライドを表示できません"},
    # R521 (common/pictures_choice.py): a generated picture of our catalog, and generic footage in a web-researched video
    "illustration": {"en": "Illustration", "es": "Ilustración", "fr": "Illustration", "de": "Illustration", "pt": "Ilustração", "it": "Illustrazione", "nl": "Illustratie", "pl": "Ilustracja", "fi": "Kuvitus", "ko": "일러스트", "ja": "イラスト"},
    "illustrative_footage": {"en": "Illustrative footage", "es": "Imágenes ilustrativas", "fr": "Images d'illustration", "de": "Symbolbilder", "pt": "Imagens ilustrativas", "it": "Immagini illustrative",
                             "nl": "Illustratieve beelden", "pl": "Materiał poglądowy", "fi": "Kuvituskuvaa", "ko": "참고 영상", "ja": "イメージ映像"},
}
# the R426 overlay kickers and the chapter word (en and es are the words style_plan always had)
KICKERS: Dict[str, Dict[str, str]] = {
    "stat": {"en": "Key number", "es": "Dato clave", "fr": "Chiffre clé", "de": "Kennzahl", "pt": "Número-chave", "it": "Dato chiave", "nl": "Kerncijfer", "pl": "Kluczowa liczba", "fi": "Avainluku", "ko": "핵심 수치", "ja": "注目の数字"},
    "counter": {"en": "By the numbers", "es": "En cifras", "fr": "En chiffres", "de": "In Zahlen", "pt": "Em números", "it": "In numeri", "nl": "In cijfers", "pl": "W liczbach", "fi": "Luvuin", "ko": "숫자로 보기", "ja": "数字で見る"},
    "quote": {"en": "In their words", "es": "Sus palabras", "fr": "Leurs mots", "de": "In ihren Worten", "pt": "Nas palavras deles", "it": "Le loro parole", "nl": "In hun woorden", "pl": "Ich słowami", "fi": "Heidän sanoin", "ko": "그들의 말", "ja": "本人の言葉"},
    "definition": {"en": "Definition", "es": "Definición", "fr": "Définition", "de": "Definition", "pt": "Definição", "it": "Definizione", "nl": "Definitie", "pl": "Definicja", "fi": "Määritelmä", "ko": "정의", "ja": "定義"},
}
CHAPTER: Dict[str, str] = {"en": "Chapter", "es": "Capítulo", "fr": "Chapitre", "de": "Kapitel", "pt": "Capítulo", "it": "Capitolo", "nl": "Hoofdstuk", "pl": "Rozdział", "fi": "Luku", "ko": "챕터", "ja": "チャプター"}


def lang_code(raw: Any, default: str = "en") -> str:
    """'es', 'es-MX', 'Spanish', 'español' -> 'es'; any language without a table (and nothing) -> `default`, English (an honest English word beats a wrong one)."""
    s = str(raw or "").strip().lower()
    if not s:
        return default
    if s[:4] in _NAMES:
        return _NAMES[s[:4]]
    return s[:2] if s[:2] in LANGS and (len(s) == 2 or not s[2].isalpha()) else default


def text(key: str, lang: Any = "en") -> str:
    """The word or phrase `key` in `lang`; unknown language: English; unknown key: ''."""
    row = WORDS.get(key) or {}
    return row.get(lang_code(lang)) or row.get("en", "")


def kicker(typ: str, lang: Any) -> str:
    return (KICKERS.get(typ) or {}).get(lang_code(lang, ""), "")   # no table for the language: no kicker (never an English one in another language)


def chapter(lang: Any) -> str:
    return CHAPTER.get(lang_code(lang, ""), "")


# ============================================================================= the definition footer
_PLAIN = {ord("ß"): "ss", ord("ł"): "l", ord("Ł"): "l", ord("ø"): "o", ord("Ø"): "o", ord("đ"): "d", ord("æ"): "ae", ord("œ"): "oe", ord("ı"): "i"}   # letters that have no accent to strip


def fold(s: Any) -> str:
    """Lower case, no accents, single spaces: what two spellings of a word have in common."""
    raw = str(s or "").translate(_PLAIN)
    t = unicodedata.normalize("NFKD", raw).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


_CJK = re.compile(r"[가-힣぀-ヿ一-鿿]")
_STOP = frozenset("a an the of in on at to for with and or by from as is are was el la los las un una de del en y o con por para al the le les des du et ou der die das und von mit da di il lo gli i um uma os as e que que".split())


def _content(s: str) -> List[str]:
    return [w for w in fold(s).split() if len(w) >= 3 and w not in _STOP]


def _stem(w: str) -> str:
    """The part of a word that survives its endings (galopin -> galop, gato -> gato, serendipity -> serendipi)."""
    n = len(w)
    return w if n <= 4 else w[:-1] if n <= 6 else w[:-2]


# "for example" in the nine languages: a text that says so is an example whatever it contains
_E_CUE = re.compile(r"\b(?:e g|for example|for instance|such as|por ejemplo|p ej|par exemple|z b|zum beispiel|beispielsweise|por exemplo|ad esempio|per esempio|bijvoorbeeld|na przyklad|esimerkiksi)\b")


def uses_term(term: str, text_: str) -> bool:
    """True when `text_` contains the term, or a word that starts with the stem of one of the term's content words (never a 1-3 letter word as a part of another word)."""
    if _CJK.search(str(term or "")):   # Korean or Japanese: no spaces and no accents to fold; the term (or its first two characters, a stem of a Korean word) in the text
        t, x = "".join(str(term).split()), "".join(str(text_ or "").split())
        return bool(t and x and (t in x or (len(t) >= 3 and t[:2] in x)))
    tf, xf = fold(term), fold(text_)
    if not tf or not xf:
        return False
    if re.search(r"\b" + re.escape(tf) + r"\b", xf):
        return True
    words = _content(term) or [w for w in tf.split() if w]
    toks = xf.split()
    for w in words:
        if len(w) <= 3:
            if w in toks:
                return True
            continue
        st = _stem(w)
        if any(t.startswith(st) for t in toks):
            return True
    return False


def is_example(term: str, example: str) -> bool:
    """An example of use: it says "for example", or it uses the term (or a stem of it)."""
    return bool(_E_CUE.search(fold(example))) or uses_term(term, example)


_O_CUE = re.compile(
    r"\b(?:from|origin\w*|coin\w*|deriv\w*|etymolog\w*|latin\w*|greek|old english|middle english|french|german\w*|spanish|arabic|persian|sanskrit|hebrew|norse|dutch|italian|portuguese|turkish|japanese|"
    r"chinese|celtic|slavic|century|centuries|ancient|medieval|first used|first recorded|first appeared|borrow\w*|named after|nickname\w*|"
    r"del latin|del griego|del arabe|viene|vienen|proviene|procede|deriva\w*|acun\w*|etimolog\w*|origen\w*|siglo\w*|latin|griego|frances|aleman|ingles|arabe|italiano|portugues|"
    r"du latin|du grec|de l arabe|vient|emprunt\w*|siecle\w*|origine\w*|forge\w*|latin|grec|francais|allemand|anglais|arabe|"
    r"stammt|herkunft|abgeleitet|jahrhundert\w*|lateinisch\w*|griechisch\w*|ursprung\w*|aus dem|franzosisch\w*|englisch\w*|"
    r"do latim|origem|seculo\w*|vem do|vem de|grego|portugues|"
    r"dal latino|dal greco|secolo\w*|origine|deriva\w*|latino|greco|"
    r"afkomstig|oorsprong|eeuw\w*|afgeleid\w*|latijn\w*|grieks\w*|"
    r"pochodzi\w*|pochodzenie|wiek\w*|lacin\w*|grec\w*|"
    r"perai\w*|vuosisata\w*|latina\w*|kreikka\w*|alkuper\w*)\b")
_YEAR = re.compile(r"\b(?:1[0-9]{3}|20[0-4][0-9])\b|\b[1-9][0-9]{0,2} ?(?:bc|bce|ad|ce|a c|d c)\b")


def is_origin(origin: str) -> bool:
    """Looks like an origin: a year, a century, a language, or the words that introduce one ("from", "coined", "del latin", "stammt aus" ...)."""
    f = fold(origin)
    return bool(f) and bool(_YEAR.search(f) or _O_CUE.search(f))


def _repeats(a: str, b: str) -> bool:
    """`a` only says again what `b` says: one contains the other, or nearly all of a's content words are b's."""
    fa, fb = fold(a), fold(b)
    if not fa or not fb:
        return False
    if fa in fb or fb in fa:
        return True
    ca, cb = set(_content(a)), set(_content(b))
    return len(ca) >= 2 and len(ca & cb) / len(ca) >= 0.7


def definition_footer(props: Dict[str, Any]) -> Dict[str, Any]:
    """{"origin": text kept or "", "example": text kept or "", "kinds": {"origin": kind, "example": kind}} with kind in "origin" | "example" | "note". Slot order is kept (origin first); a text that is not what its slot
    says is shown as a note; a text that only repeats the meaning (or the other footer) is dropped."""
    term, meaning = str(props.get("term") or ""), str(props.get("definition") or "")
    origin, example = str(props.get("origin") or "").strip(), str(props.get("example") or "").strip()
    out: Dict[str, Any] = {"origin": "", "example": "", "kinds": {}}
    if origin and not _repeats(origin, meaning):
        out["origin"], out["kinds"]["origin"] = origin, "origin" if is_origin(origin) else "note"
    if example and not _repeats(example, meaning) and not (out["origin"] and _repeats(example, out["origin"])):
        if is_example(term, example):
            kind = "example"
        elif is_origin(example) and not out["origin"]:   # the planner put the origin in the example slot
            kind = "origin"
        else:
            kind = "note"
        out["example"], out["kinds"]["example"] = example, kind
    return out


def assign(scenes: Sequence[Dict[str, Any]], plan: Optional[Dict[str, Any]] = None) -> Dict[str, int]:
    """The timeline pass (knob on): every definition scene gets `props["footer"] = {"origin": kind, "example": kind}` and loses the footer texts that only repeat the meaning. -> {"definitions", "notes", "dropped"}."""
    stats = {"definitions": 0, "notes": 0, "dropped": 0}
    for sc in scenes:
        if sc.get("type") != "definition":
            continue
        props = dict(sc.get("props") or {})
        res = definition_footer(props)
        new = {k: v for k, v in props.items() if k not in ("origin", "example", "footer")}
        for slot in ("origin", "example"):
            if res[slot]:
                new[slot] = res[slot]
            elif props.get(slot):
                stats["dropped"] += 1
        stats["notes"] += sum(1 for k in res["kinds"].values() if k == "note")
        if res["kinds"]:
            new["footer"] = dict(res["kinds"])
        sc["props"] = new
        stats["definitions"] += 1
    return stats


def footer_labels(props: Dict[str, Any], lang: Any) -> Tuple[str, str]:
    """(origin label, example label) a definition scene draws, upper-cased, in the video's language; a scene without `footer` is the plain origin / example pair."""
    kinds = props.get("footer") if isinstance(props.get("footer"), dict) else {}
    return (text(str(kinds.get("origin") or "origin"), lang).upper(), text(str(kinds.get("example") or "example"), lang).upper())
