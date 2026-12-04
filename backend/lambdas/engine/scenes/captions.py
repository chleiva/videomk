"""Karaoke-style captions: the sentence being spoken, current word highlighted."""
import re
from typing import Dict, List, Sequence, Tuple

from ..canvas import Canvas, with_alpha
from ..easing import ease_out_cubic, progress
from ..frame import DEFAULT_FRAME, Frame
from ..theme import Theme

Word = Tuple[str, float, float]  # text, start, end (scene-local seconds)

MAX_WORDS = 11
SIZE = 46
MAX_W = 1480
PAD_X, PAD_Y = 36, 22
BOTTOM = 1010
# The translation row (engine/plan_langs.translation_for): a smaller row under the caption row, in the same band, for lines spoken in another language than the video's
# (design doc 2.5). With it the caption is a little smaller and its pages shorter, so both rows fit the band the scenes already leave free (engine/frame.py).
TRANSLATION_SCALE = 0.62                                   # its type size, as a share of the caption's
TRANSLATION_MIN_SIZE = 24                                  # design px (frame.MIN_READABLE_PX is 22)
TRANSLATION_GAP = 8
BAND_SOFT_EDGE = 12                                        # how far the top pill's soft edge may reach into the content box (design px): the room the two rows are fitted to
WITH_TRANSLATION_SCALE = 0.9
WITH_TRANSLATION_WORDS = {"16:9": 8, "9:16": 5, "1:1": 6, "4:5": 6}

CLEAR_AFTER_S = 0.6   # R500 (2): a scene marked `cap_clear` (the last spoken scene of a video, engine/timeline.mark_caption_clear) clears its caption this long after its last word (engine/recording_plan.LINGER_S) ...
CLEAR_FADE_S = 0.2    # ... fading out over this long; a scene without the mark is drawn exactly as before

_pages_cache: Dict[Tuple[int, int], List[List[Word]]] = {}


# R537 (docs/LANGUAGES.md "Captions"): a page never ends on a word that is glued to the next one: an abbreviation or a title with its period ("Mount St. | Helens",
# "Dr. | Müller", "z. B."), an initial ("J. R. R. Tolkien"), a German or Finnish day number before its month ("18. | Mai"), or a bare number before its unit or noun
# ("1,2 | Kubikkilometer"). Such a word does not end a sentence, and at the page's word limit the page takes the next word too (at most GLUE_EXTRA words more). Korean and Japanese
# pages are not touched (Japanese has its own pages; a Korean page with Hangul keeps the old rule). Without such a word every page is what it was.
GLUE_EXTRA = 3
ABBREVIATIONS = frozenset("""st. sts. dr. drs. mr. mrs. ms. mx. prof. sr. sra. srta. sres. dra. hr. hrn. frl. bzw. ca. vgl. evtl. ggf. usw. inkl. exkl. str. approx. vs. etc.
e.g. i.e. cf. jr. lt. col. capt. sgt. gov. sen. rep. rev. mt. dept. inc. ltd. corp. bros. jan. feb. apr. jul. aug. sep. sept. oct. nov. dec. mme. mlle. env. av. bd.
sto. sta. aprox. ud. uds. dña. dott. avv. dhr. mevr. bijv. ong. ks. ul. np. tzn. tys. mln. mld. esim. jne. ym. núm.""".split())
BEFORE_NUMBER = frozenset("""no. nr. nº. n.º art. abs. p. pp. fig. vol. ch. s. bd. kap. cap. núm. tab.""".split())   # an abbreviation only before a number ("No. 5", "Art. 3"): "no." also ends a sentence
_MONTHS = frozenset("""januar jänner februar märz april mai juni juli august september oktober november dezember tammikuuta helmikuuta maaliskuuta huhtikuuta toukokuuta
kesäkuuta heinäkuuta elokuuta syyskuuta lokakuuta marraskuuta joulukuuta""".split())
_TRAIL = "\"'»“”’)]"
_NUMBER_WORD = re.compile(r"^[\(\[\"'„“«$€£¥+\-−]*\d(?:[\d.,\u00a0\u2009\u202f']*\d)?$")   # ends with a digit: "1980." ends a sentence
_INITIAL = re.compile(r"^(?:[A-ZÀ-ÖØ-Þ]\.)+$|^(?:[a-zà-öø-ÿ]\.){1,3}$|^(?:[A-Za-zÀ-ÿ]\.){2,}$")
_DAY = re.compile(r"^\d{1,2}\.$")


def glued(word: str, nxt: str = "") -> bool:
    """True when a caption page must not end after `word` (the next word is `nxt`): an abbreviation, an initial, a day number before its month, a bare number before its unit."""
    w = str(word).strip().rstrip(_TRAIL)
    if not w:
        return False
    lw = w.lower()
    if lw in BEFORE_NUMBER:
        return str(nxt).strip()[:1].isdigit()
    if lw in ABBREVIATIONS or _INITIAL.match(w):
        return bool(nxt)
    if _DAY.match(w):
        return str(nxt).strip().strip(_TRAIL + ".,").lower() in _MONTHS
    return bool(_NUMBER_WORD.match(str(word).strip())) and bool(nxt) and not str(nxt).strip()[:1].isdigit()


def _hangul(words: Sequence[Word]) -> bool:
    return any("\uac00" <= ch <= "\ud7a3" for w in words for ch in str(w[0]))


def paginate(words: Sequence[Word], max_words: int = MAX_WORDS) -> List[List[Word]]:
    """Split into pages <= max_words, preferring to break after sentence/clause punctuation; never after a glued word (`glued`: up to GLUE_EXTRA words more at the limit)."""
    pages: List[List[Word]] = []
    cur: List[Word] = []
    korean = _hangul(words)
    for i, w in enumerate(words):
        cur.append(w)
        if not korean and i + 1 < len(words) and glued(w[0], words[i + 1][0]) and len(cur) < max_words + GLUE_EXTRA:
            continue   # R537: "Mount St." / "1,2" never ends a page (at most GLUE_EXTRA words over the limit, for a chain such as "J. R. R. Tolkien")
        end_sentence = w[0].rstrip().endswith((".", "!", "?"))
        end_clause = w[0].rstrip().endswith((",", ";", ":", "—"))
        if end_sentence and len(cur) >= 3 or len(cur) >= max_words or (end_clause and len(cur) >= max_words - 3):
            pages.append(cur)
            cur = []
    if cur:
        if pages and len(cur) <= 2:
            pages[-1].extend(cur)
        else:
            pages.append(cur)
    return pages


# Japanese captions (knob `narration_cjk_on`, docs/LANGUAGES.md): the words are timing PIECES of a few characters (engine/cjk_text.ja_tokens) joined with NO space, and a page is counted
# in characters, not pieces: at most JA_PAGE_CHARS per page (two lines at most at the caption size of the shape: 16:9 fits 32 full-width characters a line at 46 px in 1,480, 9:16
# 14 at 58 px in 836, 1:1 and 4:5 17 at 50-52 px in 856; a page is kept shorter than two full lines so it reads in the time it is said). Lines break with kinsoku (engine/cjk_wrap.py).
# Korean keeps the word pages of every other language (an eojeol is a word with its spaces), wrapped by engine/cjk_wrap at spaces.
JA_PAGE_CHARS = {"16:9": 28, "9:16": 22, "1:1": 24, "4:5": 24}
_JA_END = ("。", "！", "？", "!", "?")
_JA_CLAUSE = ("、", "，", ",")


def is_ja_page(words: Sequence[Word]) -> bool:
    from .. import cjk_text
    return cjk_text.text_cjk("".join(str(w[0]) for w in words)) == "ja"


def paginate_ja(words: Sequence[Word], max_chars: int) -> List[List[Word]]:
    """Japanese pages: a new page after a sentence end, before a piece that would pass `max_chars`, or after a comma near the limit. A last page of one or two short pieces joins the page before."""
    from .. import cjk_wrap
    pages: List[List[Word]] = []
    cur: List[Word] = []
    n = 0
    for w in words:
        k = len(str(w[0]).strip())
        tail = str(w[0]).rstrip().endswith(_JA_END + _JA_CLAUSE) and n + k <= max_chars + 4   # the piece that ends a sentence or clause may pass the limit a little: never a page "う。"
        if cur and n + k > max_chars and str(w[0])[:1] not in cjk_wrap.NO_START and not tail:   # (a page never starts with a closing mark or a small kana: kinsoku)
            pages.append(cur)
            cur, n = [], 0
        cur.append(w)
        n += k
        t = str(w[0]).rstrip()
        if (t.endswith(_JA_END) and n >= 6) or (t.endswith(_JA_CLAUSE) and n >= max_chars - 8):
            pages.append(cur)
            cur, n = [], 0
    if cur:
        if pages and n <= 4 and sum(len(str(x[0])) for x in pages[-1]) + n <= max_chars + 4:
            pages[-1].extend(cur)
        else:
            pages.append(cur)
    return pages


def _active_page(pages: List[List[Word]], lt: float):
    chosen = None
    for pg in pages:
        if lt >= pg[0][1] - 0.08:
            chosen = pg
        else:
            break
    return chosen


def clear_fade(words: Sequence[Word], lt: float) -> float:
    """R500 (2): 1.0 while the caption of a `cap_clear` scene shows, falling to 0.0 over CLEAR_FADE_S from CLEAR_AFTER_S after its last word."""
    end = max(float(w[2]) for w in words) + CLEAR_AFTER_S
    return 1.0 - progress(lt, end, CLEAR_FADE_S)


def draw_captions(cv: Canvas, th: Theme, words: Sequence[Word], lt: float, frame: Frame = DEFAULT_FRAME, lift: float = 0.0, contrast: bool = False, clear: bool = False) -> None:
    """Karaoke captions in the frame's caption band (engine/frame.py): landscape bottom band as ever; 9:16 above the platform UI zone; at most 2 lines.
    `lift` (design units, 0 for every video without a translation row): the caption box sits that much higher, a little smaller and in shorter pages, to make room for the
    translation row under it (`draw_translation`). `contrast` (R440, the knob `text_contrast_on`): the chip and the three word colours are planned from the picture under the chip so every state reaches 4.5:1
    (engine/text_contrast.py `chip_plan_for`); False = the chip and colours of the theme, as always.
    `clear` (R500, the scene's `cap_clear`): the caption leaves the screen CLEAR_AFTER_S after the last word (a fade of CLEAR_FADE_S); False = it stays to the scene's end, as always."""
    if not words:
        return
    fade = clear_fade(words, lt) if clear else 1.0
    if fade <= 0.0:
        return
    cap = frame.caption
    size, max_w, bottom, max_words = cap["size"], cap["max_w"], cap["bottom"] - lift, int(cap["words"])
    if lift:
        size, max_words = size * WITH_TRANSLATION_SCALE, min(max_words, WITH_TRANSLATION_WORDS[frame.aspect])
    pad_x, pad_y = (PAD_X, PAD_Y) if frame.landscape else (32, 20)
    ja = is_ja_page(words)
    key = (id(words), max_words, ja)
    pages = _pages_cache.get(key)
    if pages is None:
        pages = paginate_ja(words, JA_PAGE_CHARS.get(frame.aspect, 24)) if ja else paginate(words, max_words)
        if len(_pages_cache) > 256:
            _pages_cache.clear()
        _pages_cache[key] = pages
    page = _active_page(pages, lt)
    if not page:
        return

    size = cap["size"] * WITH_TRANSLATION_SCALE if lift else cap["size"]
    avail = max_w - 2 * pad_x if not frame.landscape else max_w
    if ja:
        _draw_ja(cv, th, page, lt, frame, size, avail, pad_x, pad_y, bottom, contrast, fade, cap)
        return
    text = " ".join(w[0] for w in page)
    lines = cv.wrap(text, "semibold", size, avail, break_words=False)
    while not frame.landscape and len(lines) > cap["max_lines"] and size > 34:   # two lines at most: shrink a little before ever running to a third
        size -= 2
        lines = cv.wrap(text, "semibold", size, avail, break_words=False)
    while size > 24 and max(cv.measure(l, "semibold", size) for l in lines) > avail:   # R408 (engine/text_fit.py): a word wider than the box shrinks the page, never runs past the box or the frame
        size -= 2
        lines = cv.wrap(text, "semibold", size, avail, break_words=False)
    if max(cv.measure(l, "semibold", size) for l in lines) > avail:   # still wider at 24 px (a string with no spaces): cut between characters
        lines = cv.wrap(text, "semibold", size, avail)
    line_h = size * 1.32
    box_w = min(max(cv.measure(l, "semibold", size) for l in lines) + 2 * pad_x, frame.W - 16.0)
    box_h = len(lines) * line_h + 2 * pad_y - (line_h - size) * 0.4
    appear = ease_out_cubic(progress(lt, page[0][1] - 0.08, 0.18))
    x0 = (cap["x0"] + cap["x1"] - box_w) / 2
    y0 = bottom - box_h + (1 - appear) * 14
    if fade < 1.0:   # R500: fading out in place (never moved)
        appear *= fade

    chip, cur_rgb, up_alpha = th.caption_bg, th.accent2, 0.5
    if contrast and appear > 0.01:
        from .. import text_contrast as tcn
        ss = float(cv.ss)
        plan = tcn.chip_plan_for(cv.im, (x0 * ss, y0 * ss, (x0 + box_w) * ss, (y0 + box_h) * ss), ss, th.caption_bg, th.caption_text, th.accent2, up_alpha)
        chip, cur_rgb, up_alpha = (th.caption_bg[0], th.caption_bg[1], th.caption_bg[2], int(round(plan.chip_a * 255))), plan.current, plan.up_alpha
    cv.rrect(x0, y0, box_w, box_h, 22, fill=with_alpha(chip, appear))

    wi = 0
    for li, line in enumerate(lines):
        lw = cv.measure(line, "semibold", size)
        x = x0 + (box_w - lw) / 2
        y = y0 + pad_y + li * line_h
        for token in line.split():
            _, t0, t1 = page[wi] if wi < len(page) else (token, 1e9, 1e9)
            if lt >= t1:
                col = with_alpha(th.caption_text, appear)
            elif lt >= t0:
                col = with_alpha(cur_rgb, appear)
            else:
                col = with_alpha(th.caption_text, up_alpha * appear)
            cv.text(x, y, token, "semibold", size, col)
            x += cv.measure(token + " ", "semibold", size)
            wi += 1


def _draw_ja(cv: Canvas, th: Theme, page: Sequence[Word], lt: float, frame: Frame, size: float, avail: float, pad_x: float, pad_y: float, bottom: float, contrast: bool,
             fade: float, cap: Dict[str, float]) -> None:
    """A Japanese page: the pieces joined with no space, broken into lines with kinsoku (engine/cjk_wrap.wrap_spans, measured in the video's face), each piece coloured by its own
    timing (spoken, being spoken, still to come) even when a line break falls inside it. Same chip, colours and motion as every other caption."""
    from .. import cjk_wrap
    text = "".join(str(w[0]) for w in page)
    starts, pos = [], 0
    for w in page:
        starts.append(pos)
        pos += len(str(w[0]))

    def spans_at(z: float):
        font = cv.font("semibold", z)
        return cjk_wrap.wrap_spans(text, lambda t: font.getlength(t) / cv.ss, avail, "ja")

    spans = spans_at(size)
    while len(spans) > cap["max_lines"] and size > 30:   # two lines at most: shrink a little before a third
        size -= 2
        spans = spans_at(size)
    lines = [text[a:b].strip() for a, b in spans]
    line_h = size * 1.32
    box_w = min(max(cv.measure(l, "semibold", size) for l in lines) + 2 * pad_x, frame.W - 16.0)
    box_h = len(lines) * line_h + 2 * pad_y - (line_h - size) * 0.4
    appear = ease_out_cubic(progress(lt, page[0][1] - 0.08, 0.18))
    x0 = (cap["x0"] + cap["x1"] - box_w) / 2
    y0 = bottom - box_h + (1 - appear) * 14
    if fade < 1.0:
        appear *= fade
    chip, cur_rgb, up_alpha = th.caption_bg, th.accent2, 0.5
    if contrast and appear > 0.01:
        from .. import text_contrast as tcn
        ss = float(cv.ss)
        plan = tcn.chip_plan_for(cv.im, (x0 * ss, y0 * ss, (x0 + box_w) * ss, (y0 + box_h) * ss), ss, th.caption_bg, th.caption_text, th.accent2, up_alpha)
        chip, cur_rgb, up_alpha = (th.caption_bg[0], th.caption_bg[1], th.caption_bg[2], int(round(plan.chip_a * 255))), plan.current, plan.up_alpha
    cv.rrect(x0, y0, box_w, box_h, 22, fill=with_alpha(chip, appear))
    for li, (a, b) in enumerate(spans):
        raw = text[a:b]
        lead = len(raw) - len(raw.lstrip())
        a, b = a + lead, a + len(raw.rstrip())
        lw = cv.measure(text[a:b], "semibold", size)
        x = x0 + (box_w - lw) / 2
        y = y0 + pad_y + li * line_h
        for k, w in enumerate(page):
            s0, s1 = max(a, starts[k]), min(b, starts[k] + len(str(w[0])))
            if s1 <= s0:
                continue
            seg = text[s0:s1]
            _, t0, t1 = w
            col = with_alpha(th.caption_text, appear) if lt >= t1 else with_alpha(cur_rgb, appear) if lt >= t0 else with_alpha(th.caption_text, up_alpha * appear)
            cv.text(x, y, seg, "semibold", size, col)
            x += cv.measure(seg, "semibold", size)


def translation_layout(cv: Canvas, frame: Frame, text: str) -> Tuple[List[str], float, float, float]:
    """(lines, size, box width, box height) of the translation row: at most two lines, shrunk from 62 percent of the caption size down to 24 px before a second line is used."""
    cap = frame.caption
    pad_x, pad_y = 22, 12
    max_w = float(cap["max_w"]) - 2 * pad_x
    size = float(cap["size"]) * TRANSLATION_SCALE
    lines = cv.wrap(text, "regular", size, max_w)
    while len(lines) > 2 and size > TRANSLATION_MIN_SIZE:
        size = max(float(TRANSLATION_MIN_SIZE), size - 2)
        lines = cv.wrap(text, "regular", size, max_w)
    # A tight band (1:1 since its content box ends at 840 and not 780: frame._CONTENT_BOTTOM_CAP, titles clear of the corner mark): the row also shrinks, down to the same smallest size, until it and a
    # one-line caption above it fit the band the scenes leave free. The other shapes have the room at the full size, so nothing changes there; a video without a translation never comes here.
    cap_size = float(cap["size"]) * WITH_TRANSLATION_SCALE
    one_line_caption = cap_size * 1.32 + 2 * (PAD_Y if frame.landscape else 20) - (cap_size * 1.32 - cap_size) * 0.4
    room = float(cap["bottom"]) - frame.content_bottom(True) + BAND_SOFT_EDGE - TRANSLATION_GAP - one_line_caption
    while min(len(lines), 2) * size * 1.3 + 2 * pad_y - (size * 1.3 - size) * 0.4 > room and size > TRANSLATION_MIN_SIZE:
        size = max(float(TRANSLATION_MIN_SIZE), size - 2)
        lines = cv.wrap(text, "regular", size, max_w)
    if len(lines) > 2:   # still longer than two lines at the smallest size: the end is cut, never a third line
        lines = lines[:2]
        from .. import text_fit
        lines[1] = text_fit.ellipsize(lambda t, z: cv.measure(t, "regular", z), lines[1].rstrip(" ,.;:") + "...", size, max_w)   # R408: the cut line is never wider than the row
    line_h = size * 1.3
    box_w = max(cv.measure(l, "regular", size) for l in lines) + 2 * pad_x
    return lines, size, min(box_w, float(cap["max_w"])), len(lines) * line_h + 2 * pad_y - (line_h - size) * 0.4


def translation_height(cv: Canvas, frame: Frame, text: str) -> float:
    """How much of the band the translation row takes (with its gap): the caption row is lifted by this much."""
    return translation_layout(cv, frame, text)[3] + TRANSLATION_GAP


def draw_translation(cv: Canvas, th: Theme, text: str, lt: float, frame: Frame = DEFAULT_FRAME, contrast: bool = False) -> None:
    """The translation row: the line being spoken, in the video's main language, smaller than the captions, at the bottom of the caption band; it fades in with the line."""
    text = " ".join(str(text or "").split())
    if not text:
        return
    cap = frame.caption
    lines, size, box_w, box_h = translation_layout(cv, frame, text)
    pad_y = 12
    appear = ease_out_cubic(progress(lt, 0.1, 0.25))
    if appear <= 0:
        return
    x0 = (cap["x0"] + cap["x1"] - box_w) / 2
    y0 = cap["bottom"] - box_h + (1 - appear) * 10
    chip = th.caption_bg
    if contrast and appear > 0.01:   # R440: the same planned chip as the caption row
        from .. import text_contrast as tcn
        ss = float(cv.ss)
        plan = tcn.chip_plan_for(cv.im, (x0 * ss, y0 * ss, (x0 + box_w) * ss, (y0 + box_h) * ss), ss, th.caption_bg, th.caption_text, th.accent2, 0.92)
        chip = (th.caption_bg[0], th.caption_bg[1], th.caption_bg[2], int(round(plan.chip_a * 255)))
    cv.rrect(x0, y0, box_w, box_h, 18, fill=with_alpha(chip, appear))
    line_h = size * 1.3
    for i, line in enumerate(lines):
        lw = cv.measure(line, "regular", size)
        cv.text(x0 + (box_w - lw) / 2, y0 + pad_y + i * line_h, line, "regular", size, with_alpha(th.caption_text, 0.92 * appear))
