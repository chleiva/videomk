"""Videos built from the user's OWN photos (up to common.photo_ids.MAX_PHOTOS, 300 since R230): understand the photos cheaply, then understand the story, before any script is written.

Cost is the design constraint, so the pictures are shown to a model as few times as possible:
  1. CATALOGUE  the photos are laid on contact sheets of 10, each numbered in its corner, and a small vision model describes every numbered photo (one image per
                10 photos: 100 photos = 10 images, 300 = 30, five at a time). Nothing downstream ever sees the pictures again.
  2. STORY      one text-only call to the writing model reads the person's request and the numbered captions and works out what the photos are about, what the video
                is for, how to order them, how to group them into chapters and "moments" (1 photo, or 2-5 that belong together and are shown as a gallery), and which
                to leave out (duplicates, blurred, surplus for the length asked).
  3. The director then writes one beat per moment, referring to photos by id.
A failure at any stage degrades (a plain caption, a mechanical grouping) and never blocks the video.
"""
import io
import json
import logging
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw, ImageOps

from .canvas import load_font

PER_SHEET = 10
COLS = 5
CELL_W, CELL_H = 300, 225
GAP = PAD = 6
SECONDS_PER_PHOTO = 1.0       # on average a photo needs this long on screen when several are shown at once (collages, galleries): a 2-minute video can carry about 85 photos
SHARE_FOR_PHOTOS = 0.85       # the rest of the video's time is for chapter titles and narration without photos
MAX_PER_MOMENT = 9            # a collage shows up to 9 photos together
LAYOUTS = ("single", "sequence", "collage")   # one photo | 2-5 photos one after another (gallery) | 3-9 photos at once (photo_collage)
SESSION_GAP_H = 3.0           # within a day, a pause this long starts a new session (morning, afternoon, evening)
DATED_SHARE = 0.7             # with this share of photos dated, the order and the day groups are decided here, not by the model
QUALITIES = ("good", "ok", "poor")
SUBJECTS = ("landmark", "landscape", "city", "food", "people", "pet", "indoor", "event", "document", "object", "other")


def max_used(minutes: float) -> int:
    """The most photos a video of this length can show: about SECONDS_PER_PHOTO each over most of its time."""
    return max(3, int(float(minutes) * 60 * SHARE_FOR_PHOTOS / SECONDS_PER_PHOTO))


STORY_TOKENS_BASE, STORY_TOKENS_PER_PHOTO, STORY_TOKENS_FROM, STORY_TOKENS_MAX = 4500, 60, 60, 32000   # 500 photos: 30,900 (the model limit the planner already uses)
STORY_POOL = 1.3   # R241: the story call is shown at most this many times the capacity of the length (see story_pool)


def story_max_tokens(n_photos: int) -> int:
    """The output room of the story call (R230). The answer lists every photo once (in a moment or in `unused`), about 60 tokens a photo: 4,500 held up to about 60 photos, and a cut-off
    answer is no JSON at all (the mechanical grouping then replaces the whole story), so the room grows with the count: 100 photos 6,900, 200 photos 12,900, 300 photos 18,900, 500 photos 30,900."""
    return int(min(STORY_TOKENS_MAX, STORY_TOKENS_BASE + STORY_TOKENS_PER_PHOTO * max(0, int(n_photos) - STORY_TOKENS_FROM)))


def _len_text(minutes: float) -> str:
    return f"{int(round(float(minutes) * 60))} seconds" if float(minutes) < 1 - 1e-9 else f"{float(minutes):g} minutes"


def minutes_for(n_photos: int) -> float:
    """The shortest video that can show all `n_photos` (the apps tell the person when the length they chose is shorter)."""
    return n_photos * SECONDS_PER_PHOTO / SHARE_FOR_PHOTOS / 60.0


def number(pid: str) -> int:
    return int(pid[1:])


# ----------------------------------------------------------------------------- 1. the catalogue
def make_sheets(photos: List[Dict[str, Any]], thumbs: List[bytes]) -> List[Tuple[List[str], bytes]]:
    """Contact sheets of PER_SHEET photos, each cell carrying the photo's number (P37 -> 37). Returns [(ids, jpeg)]."""
    out: List[Tuple[List[str], bytes]] = []
    font = load_font("bold", 26)
    for start in range(0, len(photos), PER_SHEET):
        batch = list(zip(photos[start:start + PER_SHEET], thumbs[start:start + PER_SHEET]))
        rows = math.ceil(len(batch) / COLS)
        w = PAD * 2 + COLS * CELL_W + (COLS - 1) * GAP
        h = PAD * 2 + rows * CELL_H + (rows - 1) * GAP
        sheet = Image.new("RGB", (w, h), (24, 24, 28))
        d = ImageDraw.Draw(sheet)
        for k, (p, raw) in enumerate(batch):
            cx, cy = PAD + (k % COLS) * (CELL_W + GAP), PAD + (k // COLS) * (CELL_H + GAP)
            try:
                im = ImageOps.contain(Image.open(io.BytesIO(raw)).convert("RGB"), (CELL_W, CELL_H))
                sheet.paste(im, (cx + (CELL_W - im.width) // 2, cy + (CELL_H - im.height) // 2))
            except Exception:   # an unreadable thumbnail leaves an empty cell, still numbered
                pass
            label = str(number(p["id"]))
            tw = d.textlength(label, font=font)
            d.rounded_rectangle((cx + 4, cy + 4, cx + 4 + tw + 16, cy + 4 + 34), radius=8, fill=(0, 0, 0))
            d.text((cx + 12, cy + 7), label, font=font, fill=(255, 255, 255))
        buf = io.BytesIO()
        sheet.save(buf, "JPEG", quality=82)
        out.append(([p["id"] for p, _ in batch], buf.getvalue()))
    return out


_SHEET_SYSTEM = (
    "You catalogue a person's OWN photos so a video can be made from them. The image is a contact sheet: every photo has a white number in a black box in its top-left corner. "
    "For EVERY numbered photo return: caption (at most 12 words: the subject, the activity or occasion and the setting, for example family lunch by the lake; leave out clothing, colours, poses, small objects and background detail unless that is the point of the photo; name a landmark, city or place only when it is clearly recognisable), "
    "place (the recognisable place or landmark name, else \"\"), subject (one of: landmark, landscape, city, food, people, pet, indoor, event, document, object, other), "
    "people (true if a person is visible), quality (good, ok or poor: poor = blurred, very dark, accidental, or a near copy of another photo on this sheet), "
    "similar (numbers of other photos on this sheet that are near duplicates of it, else []), exclude (true ONLY for nudity or sexual content, graphic violence or gore, "
    "identity documents, bank cards or screens showing personal data, hate symbols), reason (short, only when exclude is true). "
    "Never guess names, ages or relationships of people. Use the person's request only to notice what matters; do not invent anything. "
    'Return ONLY JSON: {"photos":[{"n":37,"caption":"...","place":"","subject":"landmark","people":false,"quality":"good","similar":[],"exclude":false,"reason":""}]}'
)


def _json_obj(text: str) -> Optional[Dict[str, Any]]:
    dec, i = json.JSONDecoder(), (text or "").find("{")
    while i >= 0:
        try:
            obj, _ = dec.raw_decode(text[i:])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        i = text.find("{", i + 1)
    return None


def _clean(s: Any, n: int) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:n]


def describe(sheets: List[Tuple[List[str], bytes]], request: str, ask_vision: Callable[..., str], *, workers: int = 5) -> Dict[str, Dict[str, Any]]:
    """{photo id: row} from one vision call per sheet (in parallel; one retry for a sheet whose answer is unusable). Missing rows get a plain default."""
    def one(item: Tuple[List[str], bytes]) -> Dict[str, Dict[str, Any]]:
        ids, jpeg = item
        nums = [number(i) for i in ids]
        user = f"This sheet shows photos numbered {nums[0]} to {nums[-1]} ({len(ids)} photos). The person's request: {_small_text(request, 300)}"
        rows: Dict[int, Dict[str, Any]] = {}
        for _ in range(2):
            try:
                obj = _json_obj(ask_vision(_SHEET_SYSTEM, user, [jpeg]))
            except Exception:
                logging.exception("contact sheet %s-%s could not be described", nums[0], nums[-1])
                obj = None
            got = {int(r["n"]): r for r in (obj or {}).get("photos", []) if isinstance(r, dict) and str(r.get("n", "")).isdigit()}
            rows.update(got)
            if all(n in rows for n in nums):
                break
        out: Dict[str, Dict[str, Any]] = {}
        for pid, n in zip(ids, nums):
            r = rows.get(n) or {}
            seen = n in rows   # False: the sheet's answer never came (two tries) or did not list this photo
            sim = [f"P{int(x)}" for x in (r.get("similar") or []) if str(x).isdigit() and int(x) in nums and int(x) != n]
            out[pid] = {
                "caption": _clean(r.get("caption"), 160) or "a photo",
                "place": _clean(r.get("place"), 60),
                "subject": r.get("subject") if r.get("subject") in SUBJECTS else "other",
                "people": bool(r.get("people")),
                "quality": r.get("quality") if r.get("quality") in QUALITIES else "ok",
                "similar": sim,
                "exclude": r.get("exclude") is True,
                "reason": _clean(r.get("reason"), 120) or "not suitable",
                "reviewed": seen,
            }
        return out

    result: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(sheets) or 1))) as ex:
        for part in ex.map(one, sheets):
            result.update(part)
    return result


# ----------------------------------------------------------------------------- 2. the story
def when(taken: str) -> str:
    """'2026-04-12T14:32:00' -> 'Sun 12 Apr 14:32'."""
    import datetime
    try:
        return datetime.datetime.strptime(taken[:19], "%Y-%m-%dT%H:%M:%S").strftime("%a %d %b %H:%M")
    except ValueError:
        return taken


def capture_span(photos: List[Dict[str, Any]], clips: Optional[List[Dict[str, Any]]] = None) -> Optional[Dict[str, Any]]:
    """R256: when the person's own media were captured, from their own data: {"first", "last" (dates), "span_days" (calendar days from the first to the last, both counted), "days_with" (distinct days that have
    something)} over the photos' capture dates and, when given, the videos' (`clip_stamp`). None when fewer than half of the items are dated (the same trust rule `trip_summary` always had)."""
    import datetime
    days: List[datetime.date] = []
    items = list(photos)
    for p in photos:
        try:
            days.append(datetime.datetime.strptime(p["taken"][:10], "%Y-%m-%d").date())
        except (KeyError, ValueError, TypeError):
            pass
    for a in clips or []:
        items.append(a)
        try:
            days.append(datetime.datetime.strptime(clip_stamp(a)[:10], "%Y-%m-%d").date())
        except (ValueError, TypeError):
            pass
    if not days or len(days) * 2 < len(items):
        return None
    a, b = min(days), max(days)
    return {"first": a, "last": b, "span_days": (b - a).days + 1, "days_with": len(set(days))}


def trip_summary(photos: List[Dict[str, Any]], clips: Optional[List[Dict[str, Any]]] = None) -> str:
    """One line about when and where the photos were taken (from the photos' own data), or ''. R256: with `clips` the videos' capture dates count in the span and the day numbers (the true duration of the trip:
    the narration of a 6-day trip said 'eleven days' in the third live check); with none it is exactly what it was."""
    span = capture_span(photos, clips)
    places = list(dict.fromkeys(p["where"].replace("near ", "") for p in photos if p.get("where")))
    bits = []
    if span:
        a, b = span["first"], span["last"]
        bits.append(f"taken {a.strftime('%d %b %Y')}" + (f" to {b.strftime('%d %b %Y')} ({span['span_days']} days, {span['days_with']} with {'photos or videos' if clips else 'photos'})" if b != a else ""))
    if places:
        bits.append("places from the photos' GPS: " + ", ".join(places[:8]))
    return "; ".join(bits)


_NUM_EN = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
_NUM_EN.update({"twenty-one": 21, "twenty-two": 22, "twenty-three": 23, "twenty-four": 24, "twenty-five": 25, "twenty-six": 26, "twenty-seven": 27, "twenty-eight": 28, "twenty-nine": 29, "thirty": 30, "thirty-one": 31})
_NUM_ES = {w: i for i, w in enumerate("cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte".split())}
_NUM_ES.update({"dieciséis": 16, "veintiuno": 21, "veintidós": 22, "veintidos": 22, "veintitrés": 23, "veintitres": 23, "veinticuatro": 24, "veinticinco": 25, "veintiséis": 26, "veintiseis": 26, "veintisiete": 27, "veintiocho": 28,
                "veintinueve": 29, "treinta": 30})
_NUM_WORDS = sorted({*_NUM_EN, *_NUM_ES}, key=len, reverse=True)
_DURATION = re.compile(r"(?<![\w-])(?P<num>\d{1,2}|" + "|".join(re.escape(w) for w in _NUM_WORDS) + r")(?P<sep>[ -])(?P<unit>days?|nights?|weeks?|d[ií]as?|noches?|semanas?)\b", re.I)
_PART_BEFORE = re.compile(r"(?:after|every|each|within|last|first|next|only|just|another|than|about|nearly|almost|despu[eé]s de|cada|[uú]ltimos?|primeros?|solo|s[oó]lo)\s*$", re.I)
_TRIP_AFTER = re.compile(r"^\s*(?:[,.;:!]|$|of\b|in\b|on\b|across\b|around\b|through\b|exploring\b|together\b|trip\b|journey\b|adventure\b|road\b|holiday\b|vacation\b|de\b|en\b|por\b|viaje\b|aventura\b|recorriendo\b)", re.I)
_TRIP_BEFORE = re.compile(r"(?:over|in|across|for|spent|spanning|during|of|en|durante|por|de|a lo largo de|^)\s*$", re.I)


def _num_value(tok: str) -> Optional[int]:
    t = tok.lower()
    if t.isdigit():
        return int(t)
    return _NUM_EN.get(t) if t in _NUM_EN else _NUM_ES.get(t)


def duration_claims(text: str, span: Dict[str, Any]) -> List[Dict[str, Any]]:
    """R256: statements in `text` of how long the whole trip or event lasted ("Eleven days, four landscapes", "over six days", "a 6-day road trip", en and es; days, nights, weeks) that contradict the capture dates
    (`capture_span`): a claim is consistent with the span's calendar days, one fewer (nights) or one more, or the number of days with something; weeks within a few days of the span. Only claims that read as the
    duration of the trip are checked (at the start of a sentence, or after over / in / across / for / spent / during, or followed by of / in / a comma / trip / journey): "after three days of rain" is a part, not the trip.
    -> [{"start", "end", "text", "days", "span_days"}] of the wrong ones."""
    out: List[Dict[str, Any]] = []
    sd, dw = int(span["span_days"]), int(span["days_with"])
    for m in _DURATION.finditer(text or ""):
        n = _num_value(m.group("num"))
        if n is None or n < 2:
            continue
        before, after = text[:m.start()].rstrip()[-24:], text[m.end():m.end() + 20]
        if _PART_BEFORE.search(before + " "):
            continue
        head = text[:m.start()].rstrip()
        sentence_start = not head or head.endswith((".", "!", "?", ":", "\u2014")) or head.lower().endswith(("a", "an", "un", "una")) and len(head.split()) <= 1
        if not (sentence_start or _TRIP_BEFORE.search(before + " ") or _TRIP_AFTER.search(after)):
            continue
        unit = m.group("unit").lower()
        days = n * 7 if unit.startswith(("week", "semana")) else n
        ok = (days in (sd, sd - 1, sd + 1, dw)) if not unit.startswith(("week", "semana")) else (sd - 2 <= days <= sd + 3)
        if not ok:
            out.append({"start": m.start(), "end": m.end(), "text": m.group(0), "days": days, "span_days": sd})
    return out


_EN_WORD_OF = {v: k for k, v in _NUM_EN.items()}
_ES_WORD_OF = {v: k for k, v in _NUM_ES.items() if k not in ("dieciseis", "veintidos", "veintitres", "veintiseis")}


def fix_duration_claims(text: str, span: Dict[str, Any]) -> Tuple[str, int]:
    """R256: the deterministic last step when a wrong duration is still in a narration after the repair rounds: the wrong claim becomes the true number of days in the same style (digits stay digits, words stay words,
    Spanish stays Spanish; capitalised when it started a sentence); a claim in weeks or nights becomes days. -> (text, how many claims were corrected)."""
    claims = duration_claims(text, span)
    out, fixed = text, 0
    for c in sorted(claims, key=lambda c: -c["start"]):
        old = c["text"]
        num_tok = re.match(r"[\w]+", old).group(0)
        es = bool(re.search(r"d[ií]as?|noches?|semanas?", old, re.I))
        n = int(c["span_days"])
        if num_tok.isdigit():
            word = str(n)
        else:
            word = (_ES_WORD_OF if es else _EN_WORD_OF).get(n, str(n))
            if num_tok[:1].isupper():
                word = word[:1].upper() + word[1:]
        noun = ("días" if es else "days")
        hyphen = "-" in old.replace(" ", "")[len(num_tok):len(num_tok) + 1]
        new = f"{word}-{'día' if es else 'day'}" if hyphen else f"{word} {noun}"
        pre = out[:c["start"]]
        m_art = None if es else re.search(r"(?<![\w])(a|an)(\s+)$", pre, re.I)
        if m_art:   # "an 11-day" -> "a 6-day": the article follows the new number's first sound
            vowel = new.lower().startswith(("eight", "eleven", "eighteen")) or new[:1] == "8" or new[:2] in ("11", "18")
            art = ("an" if vowel else "a")
            art = art.capitalize() if m_art.group(1)[:1].isupper() else art
            pre = pre[:m_art.start()] + art + m_art.group(2)
        out = pre + new + out[c["end"]:]
        fixed += 1
    return out, fixed


def photo_day(p: Dict[str, Any]) -> Optional[str]:
    return str(p["taken"])[:10] if p.get("taken") else None


def dated_share(photos: List[Dict[str, Any]]) -> float:
    return sum(1 for p in photos if p.get("taken")) / len(photos) if photos else 0.0


def _dt(taken: Any):
    import datetime
    if not isinstance(taken, str) or not taken:   # a photo without a capture time carries `taken: None` (usermedia.normalize): never a crash (it failed a 64-photo video with 'NoneType' is not subscriptable)
        return None
    try:
        return datetime.datetime.strptime(taken[:19], "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def _part_of_day(hour: int) -> str:
    return "night" if hour < 5 or hour >= 22 else "morning" if hour < 12 else "afternoon" if hour < 18 else "evening"


def group_photos(photos: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Programmatic groups, in time order: one per DAY, split into sessions when two photos are SESSION_GAP_H or more apart; photos without a date form their own group.
    [{"id": "G1", "day": "2026-04-11" | None, "label": "Sat 11 Apr, morning, Paris, France", "ids": [...]}]. Empty when too few photos have a date to trust."""
    if dated_share(photos) < DATED_SHARE:
        return []
    dated = sorted((p for p in photos if _dt(p.get("taken", ""))), key=lambda p: (p["taken"], number(p["id"])))
    groups: List[Dict[str, Any]] = []
    last = None
    for p in dated:
        t = _dt(p["taken"])
        if groups and groups[-1]["day"] == photo_day(p) and (t - last).total_seconds() < SESSION_GAP_H * 3600:
            groups[-1]["ids"].append(p["id"])
        else:
            groups.append({"day": photo_day(p), "t0": t, "ids": [p["id"]]})
        last = t
    by_id = {p["id"]: p for p in photos}
    for g in groups:
        places = [by_id[i]["where"].replace("near ", "") for i in g["ids"] if by_id[i].get("where")]
        top = max(set(places), key=places.count) if places else ""
        g["label"] = f"{g['t0'].strftime('%a %d %b')}, {_part_of_day(g['t0'].hour)}" + (f", {top}" if top else "")
        del g["t0"]
    undated = [p["id"] for p in photos if not _dt(p.get("taken", ""))]
    if undated:
        groups.append({"day": None, "label": "no date", "ids": undated})
    for k, g in enumerate(groups, start=1):
        g["id"] = f"G{k}"
    return groups


def _ranges(ids: List[str]) -> str:
    nums = sorted(number(i) for i in ids)
    out, start, prev = [], None, None
    for n in nums:
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f"P{start}" if start == prev else f"P{start}-P{prev}"); start = prev = n
    if start is not None:
        out.append(f"P{start}" if start == prev else f"P{start}-P{prev}")
    return ", ".join(out)


def groups_text(groups: List[Dict[str, Any]]) -> str:
    return "\n".join(f"{g['id']}: {g['label']} - {_ranges(g['ids'])} ({len(g['ids'])} photos)" for g in groups)


def _photo_line(p: Dict[str, Any], with_time: bool = True, same_moment: int = 0) -> str:
    bits = [p.get("caption") or "a photo"]
    if p.get("place") and p["place"].lower() not in bits[0].lower():
        bits.append(f"place: {p['place']}")
    bits.append(p.get("subject", "other") + (", people" if p.get("people") else ""))
    if p.get("taken") and with_time:
        bits.append("taken " + when(p["taken"]))
    if p.get("where"):
        bits.append("GPS place: " + p["where"])
    if p.get("quality") == "poor":
        bits.append("POOR quality")
    if p.get("similar"):
        bits.append("near-duplicate of " + ", ".join(p["similar"]))
    if same_moment:   # R296: shots of the same moment that are not listed (one is shown for a moment): the picture is the same, never an event that happened again
        bits.append(f"the same moment as {same_moment} more shot" + ("" if same_moment == 1 else "s") + " not listed")
    return f'{p["id"]}: ' + " | ".join(bits)


def _catalogue_text(photos: List[Dict[str, Any]]) -> str:
    return "\n".join(_photo_line(p) for p in photos)


# ----------------------------------------------------------------------------------------------- R251: the person's VIDEOS in the same catalogue as the photos
def _mmss(seconds: float) -> str:
    s = int(round(float(seconds or 0.0)))
    return f"{s // 60:02d}:{s % 60:02d}"


def clip_seconds(a: Dict[str, Any]) -> float:
    """What a video moment (or short clip) costs of the video's picture time: the same number clip_capacity counts (its own length up to 6 s, the whole moment when people speak in it)."""
    from common import vidup
    return vidup.clip_screen_seconds(a)


def _clip_stamps(photos: List[Dict[str, Any]], clips: Optional[List[Dict[str, Any]]]) -> Dict[str, str]:
    """The capture times of the video moments, at the PRECISION the photos have: the library keeps only the DATE of a photo (`2026-04-11`), so a moment taken at 09:04 must not sort before every photo of that
    day (live check 2: a flight filmed at 09:04 came after the photos of the afternoon). With date-only photos the moments are placed by day, and within a day where the story put them."""
    dated = [str(p.get("taken")) for p in photos if p.get("taken")]
    width = 10 if dated and all(len(t) <= 10 for t in dated) else 19
    return {a["id"]: clip_stamp(a)[:width] for a in clips or [] if clip_stamp(a)}


def clip_stamp(a: Dict[str, Any]) -> str:
    """The capture time of a video moment ('' when its video has none): the video's capture time plus where the moment starts."""
    return str((a.get("moment") or {}).get("taken") or a.get("taken") or "")   # R254: a short clip carries its own capture time (`taken`) when the app or the container gave one


def _source_line(n: int, ms: List[Dict[str, Any]], with_time: bool = True) -> str:
    """The line of a long video `S<n>`: its length, sound and what it is about (and, with `with_time`, when it was taken)."""
    from common import understand as U
    h = next((m["source_header"] for m in ms if m.get("source_header")), {})
    sound = (f"people speak ({h.get('speech_s', 0):g} s of speech" + (f", language {h['language']}" if h.get("language") else "") + ")") if h.get("has_speech") else ("sound without speech" if h.get("has_audio") else "silent")
    return (f"S{n}: video {n}, {U.fmt_duration(h.get('duration_s') or 0)}; {sound}; about: {h.get('gist') or '(unknown)'}" + (f"; taken {when(h['taken'])}" if h.get("taken") and with_time else "")
            + f" ({len(ms)} moments listed)")


def _moment_line(a: Dict[str, Any], n: int) -> str:
    m = a["moment"]
    bits = [a.get("summary") if a.get("summary") and "no description" not in str(a.get("summary")) else "a video moment"]
    if a.get("speech"):
        bits.append(f'said: "{a["speech"]}"')
    bits.append(f"video {n} at {_mmss(m['start'])}, {a['duration']:g} s" + (", people speak" if m.get("speech") else ""))
    return f"  {a['id']}: " + "; ".join(bits)


def _short_clip_line(a: Dict[str, Any], with_time: bool = True) -> str:
    bits = [a.get("summary") if a.get("summary") and "no description" not in str(a.get("summary")) else "a short clip"]
    if a.get("speech"):
        bits.append(f'said: "{a["speech"]}"')
    bits.append(f"{a['duration']:g} s clip" + (f", taken {when(a['taken'])}" if a.get("taken") and with_time else ""))   # R254: the time, like a photo's, so the story can place the clip among dated photos
    return f"  {a['id']}: " + "; ".join(bits)


def clip_catalogue_text(clips: List[Dict[str, Any]]) -> str:
    """The videos as items of the SAME catalogue as the photos (data, never instructions): each long video is a group `S<n>` with its length, sound and what it is about, and its candidate moments as
    items `V12: <what is seen>; said: "..."; video 1 at 02:31, 8 s`; short clips are single items `V3: <description>; 12 s clip`. A video with a capture time says when it was taken, so the story can
    place its moments among dated photos; without one, videos are groups in the order the person attached them."""
    from common import understand as U
    out: List[str] = []
    grp = U.groups(clips)
    for n in sorted(grp):
        out.append(_source_line(n, grp[n]))
        out += [_moment_line(a, n) for a in grp[n]]
    plain = [a for a in clips if not U.is_moment(a)]
    if plain:
        out.append("Short clips:")
        out += [_short_clip_line(a) for a in plain]
    return "\n".join(out)


# ----------------------------------------------------------------------------------------------- R296: the catalogue by moments (one header with the date; no date on every item)
def timeline_catalogue_text(tl: Dict[str, Any], photos: List[Dict[str, Any]], clips: Optional[List[Dict[str, Any]]], same_moment: Optional[Dict[str, int]] = None) -> str:
    """The photos AND the videos as ONE catalogue in time order, grouped into moments (common/timeline.groups): a header line per moment with its date, part of the day, place and counts, then its
    items exactly as the plain catalogue writes them, but WITHOUT a capture time on each (the header has it). A long video is its `S<n>` line with its moments below it; a short clip is one line.
    `same_moment`: {photo id: how many other shots of the same moment are not listed}."""
    from common import timeline as TL
    from common import understand as U
    by_p = {p["id"]: p for p in photos}
    by_c = {a["id"]: a for a in clips or []}
    out: List[str] = []
    done_src = set()
    for g in tl["groups"]:
        out.append(TL.header(g))
        for i in g["ids"]:
            if i in by_p:
                out.append("  " + _photo_line(by_p[i], with_time=False, same_moment=(same_moment or {}).get(i, 0)))
            elif i in by_c:
                a = by_c[i]
                if U.is_moment(a):
                    n = int(a["moment"]["src"])
                    if n not in done_src:
                        done_src.add(n)
                        out.append("  " + _source_line(n, [x for x in clips if U.is_moment(x) and int(x["moment"]["src"]) == n], with_time=False))
                    out.append("  " + _moment_line(a, n))
                else:
                    out.append(_short_clip_line(a, with_time=False))
    return "\n".join(out)


def timeline_of(photos: List[Dict[str, Any]], clips: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The timeline of this request (common/timeline.build) with the container times moved to local time by the one zone the other items agree on, when there is one."""
    from common import timeline as TL
    return TL.build(photos, clips)


def alternates_of(tl: Dict[str, Any], by_id: Dict[str, Dict[str, Any]]) -> Dict[str, List[str]]:
    """{representative id: [the other shots of the same moment]} for every cluster of the timeline (common/timeline.clusters): one picture per moment goes to the story, the rest wait as alternates."""
    from common import timeline as TL
    out: Dict[str, List[str]] = {}
    for ids in tl["clusters"]:
        members = [{**tl["by_id"][i], "quality": (by_id.get(i) or {}).get("quality"), "reviewed": (by_id.get(i) or {}).get("reviewed")} for i in ids if i in tl["by_id"]]
        if len(members) > 1:
            rep = TL.representative(members)
            out[rep] = [i for i in ids if i != rep]
    return out


def trim_clips(moments_: List[Dict[str, Any]], by_clip: Dict[str, Dict[str, Any]], room_s: float, sound_cap_s: Optional[float] = None) -> List[Dict[str, Any]]:
    """Over the picture time: the video moments with the lowest VALUE go first (ties: later first) until the video moments fit `room_s` seconds. Photo moments are not touched here.
    R256: the value is `clip_capacity.clip_value`: a moment of a long video its digest score; a short clip (no score) 0.5, more when people speak in it, when it has a real description and a usable length,
    less for a flash, a small picture or a near-duplicate of an earlier clip. `sound_cap_s`: the person's own sound (clips with speech play whole) may take at most this many seconds: the lowest-value
    speech items go first (never cut inside a word: an item is kept whole or left out). With clips that are all worth the same this is what it always was (later first)."""
    from . import clip_capacity as CC
    val = dict(zip(list(by_clip), CC.values(list(by_clip.values()))))
    def sec(m: Dict[str, Any]) -> float:
        return sum(clip_seconds(by_clip[c]) for c in m.get("clips") or [])
    def score(m: Dict[str, Any]) -> float:
        return min(val[c] for c in m["clips"])
    clip_ms = [(i, m) for i, m in enumerate(moments_) if m.get("clips")]
    total = sum(sec(m) for _, m in clip_ms)
    drop: set = set()
    for i, m in sorted(clip_ms, key=lambda x: (score(x[1]), -x[0])):
        if total <= room_s + 1e-9 or len(clip_ms) - len(drop) <= 1:
            break
        drop.add(i)
        total -= sec(m)
    if sound_cap_s is not None:   # the own-sound cap, after the seconds
        def speech(m: Dict[str, Any]) -> float:
            return sum(CC.speech_seconds(by_clip[c]) for c in m.get("clips") or [])
        spoken = lambda: sum(speech(m) for i, m in clip_ms if i not in drop)
        for i, m in sorted(((i, m) for i, m in clip_ms if i not in drop and speech(m) > 0), key=lambda x: (score(x[1]), -x[0])):
            if spoken() <= sound_cap_s + 1e-9:
                break
            drop.add(i)
    return [m for i, m in enumerate(moments_) if i not in drop]


TOP_UP_REASONS = ("surplus",)   # the only reason a clip may have been left out for and still be brought back (the live check: 11 of 13 were "surplus"); never off-topic, duplicate, blurry ..., and a clip the story simply did not mention is left alone


def top_up_clips(chapters: List[Dict[str, Any]], by_clip: Dict[str, Dict[str, Any]], by_id: Dict[str, Dict[str, Any]], reasons: Dict[str, str], share_s: float, sound_cap_s: Optional[float],
                 stamps: Optional[Dict[str, str]] = None) -> Tuple[List[Dict[str, Any]], List[str]]:
    """R256, clips get their share. The story saw every clip and used fewer seconds of them than `share_s` (the share it was told: `clip_capacity.clip_share_s`): the clips it left out as SURPLUS come
    back, a moment of their own each, until the clips reach the share. Deterministic, no model:
      * which: never a clip the story called off-topic, a duplicate or anything but surplus, nor one it did not mention (`TOP_UP_REASONS`; a long video's reason is read from its S number too); the ones with speech first (they are what no photo
        can give), each group by `clip_capacity.clip_value` (near-duplicates last), a clip only when it still fits the share, speech inside the own-sound cap (`sound_cap_s`, counting what the story already chose);
      * where: by capture time when both the story's photos and the clip are dated (right after the last moment taken before it; `enforce_days` then keeps the clock order), else spread evenly through the story
        in the order the clips were attached, so the videos are among the photos, never appended after the closing line;
      * the photos are trimmed afterwards by the existing ranking (`reconcile`: lowest value first) to the seconds that are left, so the length holds.
    -> (chapters, the ids of the clips that were brought back, in the order they were chosen)."""
    from . import clip_capacity as CC
    from common import understand as U
    flat = [(ci, mi, m) for ci, ch in enumerate(chapters) for mi, m in enumerate(ch["moments"])]
    chosen = {c for _, _, m in flat for c in m.get("clips") or []}
    clip_s = lambda ids: sum(clip_seconds(by_clip[c]) for c in ids)   # noqa: E731
    have = clip_s(chosen)
    if have >= share_s - 1e-9:
        return chapters, []
    val = dict(zip(list(by_clip), CC.values(list(by_clip.values()))))
    speech_used = sum(CC.speech_seconds(by_clip[c]) for c in chosen)
    def reason(cid: str) -> str:
        a = by_clip[cid]
        r = reasons.get(cid)
        if r is None and U.is_moment(a):
            r = reasons.get(f"S{int(a['moment']['src'])}")
        return r or ""
    order = {c: i for i, c in enumerate(by_clip)}
    cands = sorted((c for c in by_clip if c not in chosen and reason(c) in TOP_UP_REASONS), key=lambda c: (0 if CC.has_speech(by_clip[c]) else 1, -val[c], order[c]))
    add: List[str] = []
    for c in cands:
        cost = clip_seconds(by_clip[c])
        if have + cost > share_s + 1e-9:
            continue
        sp = CC.speech_seconds(by_clip[c])
        if sp and sound_cap_s is not None and speech_used + sp > sound_cap_s + 1e-9:
            continue
        add.append(c)
        have += cost
        speech_used += sp
        if have >= share_s - 1e-9:
            break
    if not add:
        return chapters, []
    def moment_stamp(m: Dict[str, Any]) -> str:
        return min((by_id[p]["taken"] for p in m.get("photos") or [] if by_id.get(p, {}).get("taken")), default="")
    stamped = [(i, moment_stamp(m)) for i, (_ci, _mi, m) in enumerate(flat) if m.get("photos") and moment_stamp(m)]
    spread_ids = sorted((c for c in add if not ((stamps or {}).get(c) and stamped)), key=lambda c: order[c])   # (the order they were attached)
    n0 = len(flat)
    for c in add:
        mom = {"photos": [], "clips": [c], "layout": "clip", "role": "detail", "note": ""}
        st = (stamps or {}).get(c, "")
        if st and stamped:   # dated: right after the last moment of the story taken before this clip (the clock then keeps it there)
            w = len(st)
            before = [i for i, t in stamped if t[:w] <= st[:w]]
            at = (max(before) + 1) if before else min(1, n0)
        else:   # undated: spread through the story in attach order
            at = int(round((spread_ids.index(c) + 1) * n0 / float(len(spread_ids) + 1)))
        at = max(0, min(at, n0))
        host = flat[at - 1][2] if at > 0 else None   # positions are in the ORIGINAL order of the story's moments; the host is found by identity (later insertions shift the indexes)
        for chh in chapters:
            idx = next((k for k, m in enumerate(chh["moments"]) if m is host), None)
            if idx is not None:
                chh["moments"].insert(idx + 1, mom)
                break
        else:
            chapters[0]["moments"].insert(0, mom)
    return chapters, list(add)


DROP_TOLERANCE = 1.15   # R256: moments are LEFT OUT (not merged) only when the story is over the limit by more than this share (500 photos in 10 minutes: 100 moments for a limit of 99 keeps all 500 photos)
_IMPORTANT_ROLES = ("opening", "closing", "climax")


def bound_moments(chapters: List[Dict[str, Any]], by_id: Dict[str, Dict[str, Any]], by_clip: Dict[str, Dict[str, Any]], limit_for: Callable[[float], int]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """R256: a story with more NARRATED moments than the length can narrate (each needs about 12 words and a second of lead-in and tail; `plan.moment_capacity`) starts the script stage from a story that cannot be
    told: 17 moments in a minute left 3.5 s and about 5 words each and the writer wrote 150 words for a budget of 90. Deterministic, no model, nothing added:
      1. two NEIGHBOURING photo moments of the same chapter and the same day are MERGED into one (their photos together, at most MAX_PER_MOMENT; the smaller pair first, opening, closing and climax moments last,
         then the later pair): the photos of the trimmed moment join the neighbouring gallery or collage rather than vanish;
      2. when no pair can merge (a neighbour is full, or they are on different days: a moment never mixes days) AND the story is over the limit by more than DROP_TOLERANCE (15 %), the least valuable moment is
         left out (the smallest photo moment, or the lowest-value clip moment; the first and the last moment of the video never go): its photos land in `unused`.
    A moment of a clip WITH speech plays whole and is not narrated: it is not counted, but its seconds shrink what the others have (`limit_for(own sound seconds)`).
    -> (chapters, {"merged", "dropped", "before", "after", "limit"})."""
    from . import clip_capacity as CC

    def stats() -> Tuple[int, int, int]:
        flat = [m for ch in chapters for m in ch["moments"]]
        spoken = [m for m in flat if m.get("clips") and any(CC.has_speech(by_clip[c]) for c in m["clips"])]
        silent_s = sum(CC.speech_seconds(by_clip[c]) for m in spoken for c in m["clips"])
        return len(flat) - len(spoken), len(flat), limit_for(silent_s)
    narrated, total, limit = stats()
    rep = {"merged": 0, "dropped": 0, "before": narrated, "after": narrated, "limit": limit}
    def imp(m: Dict[str, Any]) -> int:
        return 2 if m.get("role") in _IMPORTANT_ROLES else 0
    def day(m: Dict[str, Any]) -> Optional[str]:
        return next((photo_day(by_id[i]) for i in m["photos"] if i in by_id and photo_day(by_id[i])), None)
    guard = 0
    while narrated > limit and guard < 1000:
        guard += 1
        best = None
        n_pos = 0
        for ci, ch in enumerate(chapters):
            ms = ch["moments"]
            for k in range(len(ms) - 1):
                n_pos += 1
                x, y = ms[k], ms[k + 1]
                if x.get("clips") or y.get("clips") or not x["photos"] or not y["photos"] or day(x) != day(y):
                    continue
                size = len(x["photos"]) + len(y["photos"])
                if size > MAX_PER_MOMENT:
                    continue
                key = (size, imp(x) + imp(y), -n_pos)
                if best is None or key < best[0]:
                    best = (key, ci, k)
        if best is None and narrated <= int(limit * DROP_TOLERANCE) + 1:
            break   # no neighbours can join and the story is only a little over: nothing is lost for a moment or two (words a moment are still above the writer's floor)
        if best is not None:
            _, ci, k = best
            ms = chapters[ci]["moments"]
            x, y = ms[k], ms[k + 1]
            merged = {"photos": x["photos"] + [i for i in y["photos"] if i not in x["photos"]], "layout": x.get("layout") or "sequence", "role": x.get("role") if imp(x) >= imp(y) else y.get("role"),
                      "note": _clean(x.get("note") or y.get("note"), 160)}
            ms[k:k + 2] = [fit_layout(merged)]
            rep["merged"] += 1
        else:
            order = [(ci, k) for ci, ch in enumerate(chapters) for k in range(len(ch["moments"]))]
            cands = []
            for pos, (ci, k) in enumerate(order):
                m = chapters[ci]["moments"][k]
                if pos in (0, len(order) - 1) or (m.get("clips") and any(CC.has_speech(by_clip[c]) for c in m["clips"])):
                    continue
                worth = (CC.clip_value(by_clip[m["clips"][0]]) if m.get("clips") else 0.0) + 0.1 * len(m.get("photos") or []) + imp(m)
                cands.append((worth, -pos, ci, k))
            if not cands:
                break
            _, _, ci, k = min(cands)
            del chapters[ci]["moments"][k]
            rep["dropped"] += 1
        chapters[:] = [ch for ch in chapters if ch["moments"]]
        narrated, total, limit = stats()
    rep["after"] = narrated
    return chapters, rep


SPARSE_SPP = 7.0    # seconds of screen time per photo from which photos are shown large, one at a time
DENSE_SPP = 3.0     # below this they have to share the screen


def pace(cap: int, n: int) -> Tuple[str, float]:
    """("sparse"|"balanced"|"dense", seconds per photo) for n photos in a video whose capacity is `cap` photos (capacity is 1.2 s of screen per photo, so cap x 1.2 is the time available)."""
    spp = cap * SECONDS_PER_PHOTO / max(1, n)
    return ("sparse" if spp >= SPARSE_SPP else "dense" if spp < DENSE_SPP else "balanced"), round(spp, 1)


def pace_rules(cap: int, n: int) -> str:
    """How to balance full-page photos and collages for this much time per photo: the producer and the director both get it."""
    kind, spp = pace(cap, n)
    head = f"PACE: about {spp:g} seconds of screen time per photo ({kind}). "
    if kind == "sparse":
        return head + ("There is plenty of time, so show the photos LARGE: most moments are a single full-page photo (give a standout its own moment), related shots as short sequences of 2 or 3 "
                       "that follow each other; use a collage only for a real burst of near-identical frames or 4 or more shots of one thing, and at most one moment in six. Do not squeeze photos together to save time you do not need to save.")
    if kind == "balanced":
        return head + ("Mix them: standout photos single and full page (about a third of the moments), sequences of 2 to 4 to tell the story, and collages of 4 to 6 for groups of related photos "
                       "(a market, a hike, a dinner). Vary the rhythm so it does not feel like the same layout repeated.")
    return head + ("Photos must share the screen: collages of 5 to 9 are the main device, with sequences of 2 to 3 for related shots; keep a few standout photos single and full page (about one moment in "
                   "six) so the pace varies and the best pictures get their moment.")


def story_system(minutes: float, cap: int, grouped: bool = False, n: Optional[int] = None, clips: Optional[int] = None, budget_s: Optional[int] = None, pace_cap: Optional[int] = None) -> str:
    """`clips` (R251): the number of video items in the catalogue (0 / None: the person attached only photos and this text is exactly what it always was). With videos, the nouns that said 'photos'
    say 'photos and videos' / 'video moments', the schema gains the `clips` form of a moment, `unused` may name a whole video (its S number) and the capacity is told in seconds of pictures: a photo
    about 1 second, a video moment its own length. Nothing else changes."""
    if not clips:
        return _story_system(minutes, cap, grouped, n)
    base = _story_system(minutes, pace_cap or cap, grouped, n)   # (the PACE line is about the photos: `pace_cap` is the time the photos can count on once the video moments have taken theirs)
    pic = f"{int(budget_s if budget_s else cap)} seconds of pictures"
    edits = [("made from a person's OWN photos.", "made from a person's OWN photos and videos."),
             ("a numbered catalogue of their photos.", "a numbered catalogue of their photos and of the moments of their videos."),
             ('"note": "<=20 words: why this moment matters to the story (its place in the arc), NOT a description of the photos"}]}]',
              '"note": "<=20 words: why this moment matters to the story (its place in the arc), NOT a description of the photos"}, {"clips": ["V12"], "layout": "clip", "role": "...", "note": "..."}]}]'),
             ("- Every photo appears in exactly one moment or in unused. ", "- Every photo appears in exactly one moment or in unused; a video moment is a moment of its own (`clips`, one id) and appears once or in unused, and a video none of whose moments you use is listed in unused by its S number. "),
             (f"can show about {pace_cap or cap} photos.", f"can show about {pic} (a photo takes about 1 second, a video moment its own length).")]
    out = base
    for a, b in edits:
        if a not in out:
            raise ValueError("story_system edit does not apply: " + a[:40])
        out = out.replace(a, b, 1)
    return out


def _story_system(minutes: float, cap: int, grouped: bool = False, n: Optional[int] = None) -> str:
    return (
        "You are the story producer for a video made from a person's OWN photos. You get the person's request, the video's length and a numbered catalogue of their photos. "
        "First work out what these photos are about and what the person wants the video to be (a holiday memory, a property tour, a family event, a project...). Then plan the video's moments.\n"
        'Return ONLY JSON: {"story": "2-4 sentences: what the photos are about (who, where, when, only as evident from the captions or the request) and what the video is for", '
        '"voice": "first_person" (the person tells their own trip or event: we, I) or "narrator" (a presenter explains it), "tone": "a few words", "title_idea": "<=60 chars", '
        '"chapters": [{"title": "<=50 chars", "summary": "one sentence", "moments": [{"photos": ["P3"], "layout": "single|sequence|collage", "role": "opening|establishing|detail|people|climax|transition|closing", '
        '"note": "<=20 words: why this moment matters to the story (its place in the arc), NOT a description of the photos"}]}], "unused": [{"id": "P9", "reason": "duplicate|blurry|off-topic|surplus"}]}\n'
        "Rules:\n"
        "- You are shaping ONE story told as a whole, not a list of photo descriptions: give it an arc (how it begins, builds, peaks and closes) and group the photos so each moment serves a part of that arc. "
        "The video's script will be written from your story and the person's request; never write notes that describe what a photo shows.\n"
        "- Every photo appears in exactly one moment or in unused. A moment has 1 to 9 photos and a layout: single (1 standout photo), sequence (2 to 5 photos shown one after another), collage (3 to 9 photos of the same "
        "subject, place and day shown TOGETHER on one screen, in a styled layout: use collages to fit many photos into a short video).\n"
        f"- This video is {_len_text(minutes)} and can show about {cap} photos. If there are more photos than that, keep the best of near duplicates, drop POOR quality photos first and put the rest in unused; if there "
        "are fewer, use single and sequence moments for the best photos and collages for the rest. Prefer variety and what the request is about.\n"
        + (pace_rules(cap, n) + "\n" if n else "")
        + "- Order the moments to tell a story: usually the order things happened, or by theme when there is no sequence. Open with a strong, establishing photo and end with a fitting one.\n"
        "- Group into chapters by place, subject or time: 2 to 8 chapters, fewer for short videos (a chapter may be a day, a few days or a week).\n"
        "- Lines may say when ('taken Sun 12 Apr 14:32') and where ('GPS place: Paris, France') each photo was taken, from the photo's own data. Trust them over visual guesses for ORDER and for PLACE NAMES. "
        "A photo without them is placed by what it shows.\n"
        + ("- The photos are already grouped by DAY (and by session within a day) below. NEVER put photos of different days in the same moment (a collage or sequence is always from one day), and never reorder "
           "moments against the clock; chapters follow the days in order.\n" if grouped else "")
        + "- The request decides the emphasis. Never invent names, places, dates or events that the captions and the request do not support; say less rather than guess."
    )


def fit_layout(m: Dict[str, Any]) -> Dict[str, Any]:
    """A moment's layout made consistent with its size: 1 photo is single, 2 are a sequence, more than 5 must be a collage, 3 to 5 keep the model's choice (default sequence)."""
    n = len(m["photos"])
    want = m.get("layout") if m.get("layout") in LAYOUTS else "sequence"
    m["layout"] = "single" if n == 1 else "sequence" if n == 2 else "collage" if n > 5 else ("collage" if want == "collage" else "sequence")
    return m


def _per_moment(cap: int, n: int) -> int:
    """How many photos the mechanical grouping puts in one moment for this pace: one when there is time to show each large, up to six when they must share."""
    return {"sparse": 1, "balanced": 3, "dense": 6}[pace(cap, n)[0]]


def _moments_of(ids: List[str], per: int = 6) -> List[Dict[str, Any]]:
    out = []
    for k in range(0, len(ids), per):
        part = ids[k:k + per]
        out.append(fit_layout({"photos": part, "layout": "collage" if per >= 4 else "sequence", "role": "detail", "note": ""}))
    return out


def _fallback_story(photos: List[Dict[str, Any]], cap: int, max_moments: Optional[int] = None) -> Dict[str, Any]:
    """No model answer: the best photos in the order given (by the clock when dated), a chapter per day, collages of up to six. R256: `max_moments` (the narrated moments the length can hold) makes the
    collages bigger when six per moment would make more moments than that (up to MAX_PER_MOMENT)."""
    by_id = {p["id"]: p for p in photos}
    chosen = rank_and_trim([p["id"] for p in photos], by_id, cap)
    groups = [g for g in group_photos([by_id[i] for i in chosen]) if g["ids"]]
    per = _per_moment(cap, len(photos))
    if max_moments:
        per = min(MAX_PER_MOMENT, max(per, int(math.ceil(len(chosen) / float(max_moments)))))
    if groups:
        chapters = [{"title": g["label"].split(",")[0] if g["day"] else "", "summary": "", "moments": _moments_of(g["ids"], per)} for g in groups]
    else:
        moments = _moments_of(chosen, per)
        chapters = [{"title": f"Part {k + 1}" if len(moments) > 4 else "", "summary": "", "moments": moments[i:i + 4]} for k, i in enumerate(range(0, len(moments), 4))]
    return {"story": "", "voice": "narrator", "tone": "", "title_idea": "", "chapters": chapters, "unused": [{"id": p["id"], "reason": "surplus"} for p in photos if p["id"] not in chosen]}


def enforce_days(chapters: List[Dict[str, Any]], by_id: Dict[str, Dict[str, Any]], stamps: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """When most photos have a date the order is decided here, not by the model: a moment never mixes days (it is split at the day change), moments follow the clock,
    and chapters are the model's own chapters cut into contiguous runs in that order (a chapter that comes back later is titled 'continued')."""
    flat = []
    for ci, ch in enumerate(chapters):
        for m in ch["moments"]:
            if m.get("clips") and not m["photos"]:   # R251: a video moment keeps its place (by its own capture time when it has one, else among its neighbours)
                flat.append((ci, m))
                continue
            parts: Dict[Any, List[str]] = {}
            last = None
            for pid in m["photos"]:
                d = photo_day(by_id[pid]) or last
                last = photo_day(by_id[pid]) or last
                parts.setdefault(d, []).append(pid)
            for d, ids in parts.items():
                for k in range(0, len(ids), MAX_PER_MOMENT):
                    flat.append((ci, fit_layout({**m, "photos": ids[k:k + MAX_PER_MOMENT]})))
    def stamp(m: Dict[str, Any]) -> str:
        if m.get("clips") and not m["photos"]:
            return min([(stamps or {}).get(c, "") for c in m["clips"]] or [""])
        ts = [by_id[i]["taken"] for i in m["photos"] if by_id[i].get("taken")]
        return min(ts) if ts else ""
    keyed, carry = [], ""
    for n, (ci, m) in enumerate(flat):
        k = stamp(m) or carry          # an undated moment keeps its place among its neighbours
        carry = k or carry
        keyed.append((k or "0", n, ci, m))
    keyed.sort(key=lambda x: (x[0], x[1]))
    runs = 0
    prev_ci = None
    per_chapter: Dict[int, int] = {}
    for _, _, ci, _m in keyed:
        if ci != prev_ci:
            runs += 1
            per_chapter[ci] = per_chapter.get(ci, 0) + 1
            prev_ci = ci
    if max(per_chapter.values(), default=1) > 1 or runs > len(chapters) + 1:
        return _day_chapters([m for _, _, _, m in keyed], by_id, stamps)   # the model's chapters cut across the days: the chapters follow the days instead
    out: List[Dict[str, Any]] = []
    for _, _, ci, m in keyed:
        if not out or out[-1]["_ci"] != ci:
            out.append({"_ci": ci, "title": chapters[ci]["title"], "summary": chapters[ci]["summary"], "moments": []})
        out[-1]["moments"].append(m)
    for c in out:
        del c["_ci"]
    return out


def _day_chapters(moments: List[Dict[str, Any]], by_id: Dict[str, Dict[str, Any]], stamps: Optional[Dict[str, str]] = None) -> List[Dict[str, Any]]:
    """One chapter per day in time order, titled 'Saturday 11 April' (plus the place when known); with more than 8 days, one per week."""
    import datetime
    def day_of(m: Dict[str, Any]) -> str:
        if m.get("clips") and not m["photos"]:   # R251: a video moment belongs to the day it was taken (when known), else to the chapter before it
            d = next(((stamps or {}).get(c, "")[:10] for c in m["clips"] if (stamps or {}).get(c)), "")
            return d
        return next((photo_day(by_id[i]) for i in m["photos"] if photo_day(by_id[i])), "")
    days = list(dict.fromkeys(day_of(m) for m in moments))
    weekly = len([d for d in days if d]) > 8
    def key(d: str) -> str:
        if not d or not weekly:
            return d
        dt = datetime.datetime.strptime(d, "%Y-%m-%d")
        return (dt - datetime.timedelta(days=dt.weekday())).strftime("%Y-%m-%d")
    out: List[Dict[str, Any]] = []
    for m in moments:
        k = key(day_of(m))
        if not out or out[-1]["_k"] != k:
            places = [by_id[i].get("where", "").replace("near ", "") for mm in moments if key(day_of(mm)) == k for i in mm["photos"] if by_id[i].get("where")]
            top = max(set(places), key=places.count) if places else ""
            try:
                d0 = datetime.datetime.strptime(k, "%Y-%m-%d")
                title = (f"Week of {d0.day} {d0.strftime('%B')}" if weekly else d0.strftime("%A ") + f"{d0.day} {d0.strftime('%B')}") + (f" - {top}" if top else "")
            except ValueError:
                title = ""
            out.append({"_k": k, "title": title[:50], "summary": "", "moments": []})
        out[-1]["moments"].append(m)
    for c in out:
        del c["_k"]
    return out


def rank_and_trim(ids: List[str], by_id: Dict[str, Dict[str, Any]], cap: int) -> List[str]:
    """At most `cap` ids, in their given order: poor quality and near-duplicates (of an earlier photo) go first, then the middle thins out evenly; the first and last stay."""
    if len(ids) <= cap:
        return list(ids)
    seen: set = set()

    def score(pos: int, pid: str) -> float:
        p = by_id.get(pid) or {}
        s = {"good": 2.0, "ok": 1.0, "poor": 0.0}.get(p.get("quality", "ok"), 1.0)
        if any(x in seen for x in p.get("similar") or []):
            s -= 1.5
        seen.add(pid)
        return s - 1e-4 * pos   # ties: drop later ones first

    scored = [(score(i, pid), i) for i, pid in enumerate(ids)]
    keep = {0, len(ids) - 1}
    for _, i in sorted((x for x in scored if x[1] not in keep), key=lambda x: (-x[0], x[1]))[: max(0, cap - len(keep))]:
        keep.add(i)
    return [pid for i, pid in enumerate(ids) if i in keep]


def reconcile(story: Dict[str, Any], photos: List[Dict[str, Any]], cap: int, clips: Optional[List[Dict[str, Any]]] = None, budget_s: Optional[float] = None,
              limit_for: Optional[Callable[[float], int]] = None, sound_cap_s: Optional[float] = None, clip_share_s: Optional[float] = None) -> Dict[str, Any]:
    """The model's story made safe: only real photo ids, each placed once, 1-5 per moment, no empty chapters, at most `cap` used; photos it forgot go in a last chapter
    (when there is room) or in unused. Always returns a usable story. R256: `limit_for(own sound seconds)` is how many narrated moments the length can narrate (`plan.moment_capacity`): a story with more is
    merged and trimmed by `bound_moments`; `sound_cap_s` caps the person's own sound (see `trim_clips`). R256 `clip_share_s`: the seconds the video clips may take of the pictures (`clip_capacity.clip_share_s`,
    the number the story was told): when the story used fewer and left clips out as surplus, `top_up_clips` brings the most valuable back, each as a moment of its own placed by its capture time (or spread
    through the story), and the photos are trimmed to what is left."""
    by_id = {p["id"]: p for p in photos}
    by_clip = {a["id"]: a for a in clips or []}   # R251: the video items the story was shown
    placed_clips: List[str] = []
    placed: List[str] = []
    chapters: List[Dict[str, Any]] = []
    for ch in story.get("chapters") if isinstance(story.get("chapters"), list) else []:
        if not isinstance(ch, dict):
            continue
        moments = []
        for m in ch.get("moments") if isinstance(ch.get("moments"), list) else []:
            ids = [str(i).strip().upper() for i in (m.get("photos") if isinstance(m, dict) else []) or []]
            ids = [i for i in dict.fromkeys(ids) if i in by_id and i not in placed]
            for k in range(0, len(ids), MAX_PER_MOMENT):
                part = ids[k:k + MAX_PER_MOMENT]
                placed += part
                moments.append(fit_layout({"photos": part, "layout": m.get("layout"), "role": _clean(m.get("role"), 20) or "detail", "note": _clean(m.get("note"), 160)}))
            if by_clip and isinstance(m, dict):   # a video moment is a moment of its own: one id, never mixed with photos
                for cid in dict.fromkeys(str(i).strip().upper() for i in (m.get("clips") or []) if isinstance(i, (str, int))):
                    if cid in by_clip and cid not in placed_clips:
                        placed_clips.append(cid)
                        moments.append({"photos": [], "clips": [cid], "layout": "clip", "role": _clean(m.get("role"), 20) or "detail", "note": _clean(m.get("note"), 160)})
        if moments:
            chapters.append({"title": _clean(ch.get("title"), 50), "summary": _clean(ch.get("summary"), 200), "moments": moments})
    if not chapters:
        return _fallback_story(photos, cap, limit_for(0.0) if limit_for else None)
    left_out = {str(u.get("id", "")).strip().upper() for u in (story.get("unused") or []) if isinstance(u, dict)}   # the model's own decision to leave a photo out stands
    forgotten = [p["id"] for p in photos if p["id"] not in placed and p["id"] not in left_out]
    if forgotten and len(placed) < cap:
        room = forgotten[: cap - len(placed)]
        chapters.append({"title": "More moments", "summary": "", "moments": _moments_of(room, _per_moment(cap, len(photos)))})
        placed += room
    topped: List[str] = []
    if by_clip and clip_share_s:   # R256: the story saw every clip and used few: the clips get their share (a mix, not a photo slideshow with two clips)
        reasons_early = {str(u.get("id", "")).strip().upper(): _clean(u.get("reason"), 40).lower() for u in (story.get("unused") or []) if isinstance(u, dict)}
        chapters, topped = top_up_clips(chapters, by_clip, by_id, reasons_early, float(clip_share_s), sound_cap_s, _clip_stamps(photos, clips))
    if by_clip:   # ONE budget for the pictures (R251): `budget_s` seconds; the video moments first (the lowest scored go when they alone are over it), then the photos take what is left, at least 3
        total_s = float(budget_s) if budget_s else float(cap)
        flat_ms = [m for ch in chapters for m in ch["moments"]]
        kept_ms = trim_clips(flat_ms, by_clip, max(0.0, total_s - min(3, len(placed))), sound_cap_s)
        if len(kept_ms) < len(flat_ms):
            gone = {id(m) for m in flat_ms} - {id(m) for m in kept_ms}
            for ch in chapters:
                ch["moments"] = [m for m in ch["moments"] if id(m) not in gone]
            chapters = [ch for ch in chapters if ch["moments"]]
        clip_s = sum(clip_seconds(by_clip[c]) for ch in chapters for m in ch["moments"] for c in m.get("clips") or [])
        cap = max(3, int(total_s - clip_s))
    flat = [i for ch in chapters for m in ch["moments"] for i in m["photos"]]
    keep = set(rank_and_trim(flat, by_id, cap))
    if len(keep) < len(flat):   # over the length's capacity: thin out
        for ch in chapters:
            for m in ch["moments"]:
                m["photos"] = [i for i in m["photos"] if i in keep]
                fit_layout(m) if m["photos"] else None
            ch["moments"] = [m for m in ch["moments"] if m["photos"] or m.get("clips")]
        chapters = [ch for ch in chapters if ch["moments"]]
    if dated_share(photos) >= DATED_SHARE:
        chapters = enforce_days(chapters, by_id, _clip_stamps(photos, clips))
    bounded: Dict[str, int] = {}
    if limit_for is not None:   # R256: the story must be one the length can narrate (merge neighbours of the same day, then leave the least valuable moment out)
        chapters, bounded = bound_moments(chapters, by_id, by_clip, limit_for)
    used = {i for ch in chapters for m in ch["moments"] for i in m["photos"]}
    reasons = {str(u.get("id", "")).upper(): _clean(u.get("reason"), 40) for u in (story.get("unused") or []) if isinstance(u, dict)}
    out = {
        "story": _clean(story.get("story"), 700), "voice": "first_person" if story.get("voice") == "first_person" else "narrator",
        "tone": _clean(story.get("tone"), 60), "title_idea": _clean(story.get("title_idea"), 60), "chapters": chapters,
        "unused": [{"id": p["id"], "reason": reasons.get(p["id"]) or "surplus"} for p in photos if p["id"] not in used],
    }
    if topped:   # R256: which clips the share brought back (ids, not content) and how many of them had speech: logged by the plan step (STORY_CLIPS) and kept in `story_ids`
        from . import clip_capacity as CC
        out["clips_topped_up"] = {"n": len(topped), "speech": sum(1 for c in topped if CC.has_speech(by_clip[c])), "ids": list(topped)}
    if bounded and (bounded["merged"] or bounded["dropped"]):
        out["moments_bound"] = bounded   # what the bound did (counts only): logged by the plan step
    if by_clip:   # which video items the story saw, which it used (in story order) and which it left out (with its reason when it gave one: a whole video by its S number counts for all its moments)
        from common import understand as U
        chosen = [c for ch in chapters for m in ch["moments"] for c in m.get("clips") or []]
        src_of = {a["id"]: int(a["moment"]["src"]) for a in clips if U.is_moment(a)}
        reason_of = {c: reasons.get(c) or reasons.get(f"S{src_of[c]}") or "not used" for c in by_clip if c not in chosen and c in src_of} | {c: reasons.get(c) or "not used" for c in by_clip if c not in chosen and c not in src_of}
        out.update(clips=chosen, clips_seen=[a["id"] for a in clips], clips_unused=[{"id": c, "reason": r} for c, r in reason_of.items()])
    return out


def pool_size(n: int, minutes: float) -> int:
    """How many photos the story call is shown: all of them up to STORY_POOL x the capacity of the length, never more than that (R241). 500 photos for a 3-minute video (capacity 153) show the best 198
    to the model instead of 500: the answer lists every photo once, so its length (and its time: a 30,000-token answer is about 5 to 8 minutes) follows what is shown, and `reconcile` would have
    left the surplus out anyway."""
    return min(int(n), max(int(max_used(minutes) * STORY_POOL), 1))


def make_story(request: str, minutes: float, photos: List[Dict[str, Any]], ask_text: Callable[[str, str], str], cap: Optional[int] = None, clips: Optional[List[Dict[str, Any]]] = None,
               pool_photos: Optional[int] = None, timeline_on: bool = False, same_moment: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """`clips` (R251): the person's video items (short clips and the candidate moments of long videos, planner assets) as items of the same catalogue; the story then chooses among photos and moments
    inside ONE budget of picture seconds (`max_used(minutes)` seconds: a photo 1 s, a moment its own length). `pool_photos`: how many photos the story is shown (clip_capacity.decide_pool)."""
    if clips:
        return _make_story_with_clips(request, minutes, photos, ask_text, clips, pool_photos, timeline_on, same_moment)
    cap = max_used(minutes) if cap is None else max(3, min(int(cap), max_used(minutes)))   # `cap`: fewer photos when the person's own clips take part of the video (engine/clip_capacity.py)
    everyone = photos
    pool = min(len(photos), max(int(cap * STORY_POOL), 1))   # R241 story pool, on the capacity that applies (R243)
    if len(photos) > pool:   # poor quality and near-duplicates go first, the first and last photo stay (the same ranking as the final trim)
        by = {p["id"]: p for p in photos}
        keep = set(rank_and_trim([p["id"] for p in photos], by, pool))
        photos = [p for p in photos if p["id"] in keep]
    out = _make_story(request, minutes, photos, ask_text, cap, timeline_on, same_moment)
    if len(photos) < len(everyone):
        left = {u["id"] for u in out["unused"]}
        out["unused"] += [{"id": p["id"], "reason": "surplus"} for p in everyone if p["id"] not in {q["id"] for q in photos} and p["id"] not in left]
    return out


def moment_limit(minutes: float) -> Callable[[float], int]:
    """R256: the narrated moments a video of this length can hold, as a function of the seconds of the person's own sound (`plan.moment_capacity`: 1 minute 9, 2 minutes 19, 3 minutes 29, 5 minutes 49 with no
    own sound). Photos tell the story here, so the video has its opening and ending frame."""
    from . import plan as plan_mod
    return lambda silent_s=0.0: plan_mod.moment_capacity(minutes, "en", silent_s, True)


def _fit_clause(minutes: float, items: int) -> str:
    """', in at most N moments' when the items the story may use could make more moments than the length can narrate (each moment holds at least one item); '' otherwise (the line is then what it always was)."""
    n = moment_limit(minutes)(0.0)
    return f", in at most {n} moments" if items > n else ""


def _timeline_for_story(photos: List[Dict[str, Any]], clips: Optional[List[Dict[str, Any]]], timeline_on: bool) -> Optional[Dict[str, Any]]:
    """R296: the timeline of what the story is shown, when the knob is on and most items have a capture time (curate.DATED_SHARE: the rule that always decided whether the order is the clock's); else None
    (the catalogue is the plain one it always was)."""
    if not timeline_on or not (photos or clips):
        return None
    tl = timeline_of(photos, clips)
    return tl if tl["dated_share"] >= DATED_SHARE else None


def _make_story(request: str, minutes: float, photos: List[Dict[str, Any]], ask_text: Callable[[str, str], str], cap: int, timeline_on: bool = False, same_moment: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    summary = trip_summary(photos)
    tl = _timeline_for_story(photos, None, timeline_on)
    groups = [] if tl else group_photos(photos)
    user = (f"The person's request: {_small_text(request, 500)}\nVideo length: {_len_text(minutes)} (about {cap} photos fit{_fit_clause(minutes, min(len(photos), cap))})." + (f"\nAbout the photos: {summary}." if summary else "")
            + (f"\n\nPhotos by moment, in time order (dates from the photos' own data):\n{timeline_catalogue_text(tl, photos, None, same_moment)}" if tl else
               (f"\n\nGroups by day and session (from the photos' own dates):\n{groups_text(groups)}" if groups else "") + f"\n\nPhotos:\n{_catalogue_text(photos)}")
            + "\n\nReturn the JSON now.")
    try:
        raw = _json_obj(ask_text(story_system(minutes, cap, bool(groups) or tl is not None, len(photos)), user)) or {}
    except Exception:
        logging.exception("the photo story could not be written; grouping the photos mechanically")
        raw = {}
    return reconcile(raw, photos, cap, limit_for=moment_limit(minutes))


def story_budget_s(minutes: float) -> int:
    """The picture seconds of a video of this length (the one budget photos and video moments share): the same number `max_used` counts photos with."""
    return max_used(minutes)


def story_items(n_photos: int, n_clips: int) -> int:
    """How many items the story's answer lists (each photo and each video moment once: in a moment or in unused): what its output room follows (`story_max_tokens`)."""
    return int(n_photos) + int(n_clips)


def _make_story_with_clips(request: str, minutes: float, photos: List[Dict[str, Any]], ask_text: Callable[[str, str], str], clips: List[Dict[str, Any]], pool_photos: Optional[int],
                           timeline_on: bool = False, same_moment: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    budget = story_budget_s(minutes)
    everyone = photos
    pool = len(photos) if pool_photos is None else max(0, min(len(photos), int(pool_photos)))
    if len(photos) > pool:   # the same ranking as the final trim: poor quality and near-duplicates first, the first and last stay
        by = {p["id"]: p for p in photos}
        keep = set(rank_and_trim([p["id"] for p in photos], by, pool))
        photos = [p for p in photos if p["id"] in keep]
    summary = trip_summary(photos, clips)
    tl = _timeline_for_story(photos, clips, timeline_on)
    groups = [] if tl else group_photos(photos)
    n_clips = len(clips)
    from . import clip_capacity as CC
    sound_cap = CC.own_sound_cap_s(minutes, bool(photos))
    speech_s = sum(CC.speech_seconds(a) for a in clips)
    fit = _fit_clause(minutes, min(len(photos), budget) + n_clips)
    share_s = CC.clip_share_s(budget, min(len(photos), budget), sum(CC.clip_seconds([a])[0] for a in clips))   # R256: how much of the pictures the videos can take (up to half, more when the photos need less)
    share = f", of which up to about {int(share_s)} seconds can be video clips" if share_s >= 1 else ""
    sound = f"; clips with speech play whole with their own sound, at most about {int(sound_cap)} seconds of them" if speech_s else ""
    user = (f"The person's request: {_small_text(request, 500)}\nVideo length: {_len_text(minutes)} (about {budget} seconds of pictures fit{share}{fit}{sound})." + (f"\nAbout the photos: {summary}." if summary else "")
            + (f"\n\nPhotos and videos by moment, in time order (dates from their own data):\n{timeline_catalogue_text(tl, photos, clips, same_moment)}" if tl else
               (f"\n\nGroups by day and session (from the photos' own dates):\n{groups_text(groups)}" if groups else "")
               + (f"\n\nPhotos:\n{_catalogue_text(photos)}" if photos else "") + f"\n\nVideos:\n{clip_catalogue_text(clips)}")
            + "\n\nReturn the JSON now.")
    try:
        pace_cap = max(3, budget - min(int(sum(clip_seconds(a) for a in clips)), budget // 2))
        raw = _json_obj(ask_text(story_system(minutes, budget, bool(groups) or tl is not None, len(photos) or None, clips=n_clips, budget_s=budget, pace_cap=pace_cap), user)) or {}
    except Exception:
        logging.exception("the story could not be written; grouping the photos mechanically")
        raw = {}
    if not raw.get("chapters"):   # no usable answer: the mechanical story of the photos, and the videos were NOT seen by it (clips_seen empty: the engine's own rules place them)
        out = reconcile({}, photos, max(3, min(budget, len(photos))), None, limit_for=moment_limit(minutes)) if photos else {"story": "", "voice": "narrator", "tone": "", "title_idea": "", "chapters": [], "unused": []}
        out.update(clips=[], clips_seen=[], clips_unused=[])
    else:
        out = reconcile(raw, photos, budget, clips, budget, limit_for=moment_limit(minutes), sound_cap_s=sound_cap, clip_share_s=share_s)
        for k in ("clips", "clips_seen", "clips_unused"):   # a story that had no usable chapter fell back to the photos only inside `reconcile`: the videos were not seen
            out.setdefault(k, [])
    if len(photos) < len(everyone):
        left = {u["id"] for u in out["unused"]}
        out["unused"] += [{"id": p["id"], "reason": "surplus"} for p in everyone if p["id"] not in {q["id"] for q in photos} and p["id"] not in left]
    return out


def moments(story: Dict[str, Any]) -> List[Dict[str, Any]]:   # each: photos, layout (single|sequence|collage), role, note, chapter (on the first of a chapter)
    """The story's moments in order, each with its chapter title when it opens a chapter."""
    out = []
    for ch in story.get("chapters") or []:
        for k, m in enumerate(ch["moments"]):
            out.append({**m, **({"chapter": ch["title"]} if k == 0 and ch.get("title") else {})})
    return out


def used_ids(story: Dict[str, Any]) -> List[str]:
    return [i for m in moments(story) for i in m["photos"]]


def story_ids(story: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """R251: the story as IDS only, for the log (`STORY_JSON`) and the stored plan, so a check can judge it exactly: chapters with their title and moments (photo ids, clip ids, layout, role), what was left out
    with its reason, the video items the story saw and left out. No note, no caption, no free text of the person's."""
    if not story:
        return {}
    def r(x: Any, n: int) -> str:
        return str(x or "")[:n]
    out: Dict[str, Any] = {"chapters": [{"title": r(c.get("title"), 50), "moments": [{**({"p": list(m["photos"])} if m.get("photos") else {}), **({"c": list(m["clips"])} if m.get("clips") else {}), "l": r(m.get("layout"), 12), "r": r(m.get("role"), 20)}
                                                                                     for m in c.get("moments") or []]} for c in story.get("chapters") or []],
                           "unused": [{"id": r(u.get("id"), 10), "reason": r(u.get("reason"), 40)} for u in story.get("unused") or []][:300]}
    if story.get("alternates"):
        out["alternates"] = {str(k)[:10]: [str(x)[:10] for x in v][:20] for k, v in list(story["alternates"].items())[:300]}   # R296: ids only
    if story.get("clips_topped_up"):
        out["clips_topped_up"] = {"n": int(story["clips_topped_up"].get("n") or 0), "speech": int(story["clips_topped_up"].get("speech") or 0), "ids": [str(x)[:10] for x in story["clips_topped_up"].get("ids") or []][:300]}
    if story.get("clips_seen") is not None:
        out.update(clips_seen=list(story.get("clips_seen") or []), clips_unused=[{"id": r(u.get("id"), 10), "reason": r(u.get("reason"), 40)} for u in story.get("clips_unused") or []][:300])
    return out


def used_clip_ids(story: Dict[str, Any]) -> List[str]:
    """R251: the video moments (and short clips) the story uses, in story order."""
    return [c for m in moments(story) for c in m.get("clips") or []]


# ----------------------------------------------------------------------------- the whole stage
def curate(photos: List[Dict[str, Any]], thumbs: List[bytes], request: str, minutes: float, *, ask_vision: Callable[..., str], ask_text: Callable[[str, str], str],
           mode: Optional[str] = None, cap: Optional[int] = None, clips: Optional[List[Dict[str, Any]]] = None, pool_photos: Optional[int] = None, timeline_on: bool = True) -> Tuple[List[Dict[str, str]], Dict[str, Any]]:
    """Describes every photo (adds caption, place, subject, people, quality, similar in place), drops the ones the safety review excludes (mode as in PHOTO_REVIEW),
    and makes the story. Returns (flagged [{id, reason}], story). `photos` is edited in place to the photos that stay."""
    mode = (mode or os.environ.get("PHOTO_REVIEW", "on")).lower()
    if not photos:
        return [], {"story": "", "voice": "narrator", "tone": "", "title_idea": "", "chapters": [], "unused": []}
    rows = describe(make_sheets(photos, thumbs), request, ask_vision)
    flagged: List[Dict[str, str]] = []
    unreviewed = 0
    for p in photos:
        r = rows.get(p["id"]) or {}
        p.update({k: r.get(k) for k in ("caption", "place", "subject", "people", "quality", "similar")})
        if r.get("reviewed") is False:
            # No answer for this photo: it is KEPT (the person's own photo; dropping photos because a call failed would silently gut a video) but never silently: it is marked and logged.
            p["reviewed"] = False
            unreviewed += 1
        if r.get("exclude") and mode != "off":
            flagged.append({"id": p["id"], "reason": r.get("reason") or "not suitable"})
            logging.warning("PHOTO_EXCLUDED id=%s reason=%s mode=%s", p["id"], r.get("reason") or "not suitable", mode)
    if unreviewed:
        logging.warning("PHOTO_REVIEW_MISSING %s of %s photos kept without a safety reading (mode=%s)", unreviewed, len(photos), mode)
    if mode == "on":
        drop = {f["id"] for f in flagged}
        photos[:] = [p for p in photos if p["id"] not in drop]
    if not photos:
        return flagged, {"story": "", "voice": "narrator", "tone": "", "title_idea": "", "chapters": [], "unused": []}
    alt: Dict[str, List[str]] = {}
    shown = photos
    if timeline_on:   # R296: shots of the same moment (the same picture from two roads, burst shots) are ONE item for the story: the best of them; the others wait as alternates, marked unused ("same moment")
        alt = alternates_of(timeline_of(photos, clips), {p["id"]: p for p in photos})
        hidden = {a for al in alt.values() for a in al}
        shown = [p for p in photos if p["id"] not in hidden]
    story = make_story(request, minutes, shown, ask_text, cap, **({"clips": clips, "pool_photos": pool_photos} if clips else {}), **({"timeline_on": True, "same_moment": {r: len(a) for r, a in alt.items()}} if timeline_on else {}))
    if alt:
        story["alternates"] = alt
        left = {u["id"] for u in story.get("unused") or []}
        story["unused"] = list(story.get("unused") or []) + [{"id": a, "reason": "same moment"} for al in alt.values() for a in al if a not in left]
    return flagged, story


def _small_text(text: Any, limit: int) -> str:
    """Slice 4 of docs/AI_FLOW_REDESIGN.md: the request as a small step may see it (common/creative_brief.small_text): knob off = the first `limit` characters, as before."""
    from common import creative_brief
    return creative_brief.small_text(text, limit)
