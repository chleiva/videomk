"""R406, "fix a word" (docs/FIX_A_WORD_R406.md): the person says a word or name on a FINISHED video is spelled wrong (the speech recogniser wrote Matías, the name is Mattia) and gives wrong -> right.
This module is the pure engine of it: no AWS, no model, no network, USD 0.

  clean_term        the text the person typed, checked as untrusted input (letters, digits, space, hyphen, apostrophe and full stop only; at most MAX_TERM characters; the same word screen as a prompt)
  replace_text      one string: every whole-word occurrence of `wrong` (accent- and case-insensitive: Matías, MATÍAS, matias) becomes `right` (exactly as typed; ALL CAPS stays in capitals)
  apply             a saved plan (a beat plan or a recording-led plan) -> (new plan, report): the replacement everywhere the word is TEXT (title, description, narration, captions and their word rows, board
                    labels, headline, lower thirds, card text, chapters). Ids, file keys, voices, timings, `say` words, picture names and the translated dub text are never touched.
  undo_source       the revision the last fix started from (the old revision stays in the bucket: undo is a new revision whose plan is that old one)
  replace_words     the same replacement on transcript word rows [start, end, text, speaker] (the saved spelling of a person's later videos: understand_media)

Nothing here re-plans, asks a model or reads speech: the plan is edited as text and the existing edit path (POST .../edits, the edit workflow) re-renders only the chunks whose text changed.
"""
import copy
import re
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

MAX_TERM = 40
MAX_LOG = 20                      # fixes kept in a plan's own log (undo reads the last)
OP = "fix_word"
OP_UNDO = "fix_word_undo"

# keys whose strings are machine values or sound, never text on screen: they are left exactly as they are
DENY = frozenset({
    "id", "ids", "draw", "zone", "color", "ink", "fill", "chart", "icon", "hand", "tool", "type", "kind", "side", "layout", "motion", "cutout", "look", "theme", "mood", "language", "spoken_language",
    "src", "s3", "bucket", "key", "url", "uri", "asset", "audio_key", "words_key", "tts_hash", "voice", "voices", "speaker", "media", "sources", "say", "planner", "aspect", "framing", "reason", "from",
    "music", "edges", "pick", "match", "asked", "near", "connect", "mark", "on", "to", "describe", "tts", "fix_words", "note_key", "cut", "spine", "dub", "size", "align", "boxed", "credits", "cutaway_credits",
    "query", "image_query", "image_queries", "clip_query", "clip_queries", "photo", "photos", "origin", "style", "engine", "region", "provider",
})
# the category a string counts under in the preview (by the first key of its path)
_WORD_ROW_KEYS = ("words",)       # caption word rows follow their cue's text: never counted twice
CAPS = {"title": 70, "subtitle": 110, "heading": 50, "write": 70, "label": 60, "items": 80, "narration": 700, "headline": 110, "description": 400, "chapter": 60, "text": 84, "name": 60, "caption": 110}
ROOT_TITLE_CAP = 60


class FixWordError(ValueError):
    """`code` is the stable machine key an app shows a sentence for; `data` is extra facts for the answer."""

    def __init__(self, code: str, message: str = "", data: Optional[Dict[str, Any]] = None):
        super().__init__(message or code)
        self.code = code
        self.data = data or {}


# ------------------------------------------------------------------------------------------------ the typed words
_BAD = re.compile(r"[^\w .'’\-]|_", re.UNICODE)


def clean_term(raw: Any, what: str = "text") -> str:
    """The word or name as typed, checked: a string, 1 to MAX_TERM characters after collapsing spaces, only letters (any language), digits, space, hyphen, apostrophe and full stop, at least one letter, and not
    a thing the safety word screen stops. Anything else raises FixWordError (`fix_word_bad_text`, `fix_word_too_long_text`, `fix_word_blocked`). No markup, no path, no escape character can pass."""
    if not isinstance(raw, str):
        raise FixWordError("fix_word_bad_text", f"{what} must be text")
    t = " ".join(unicodedata.normalize("NFC", raw).split())
    if not t:
        raise FixWordError("fix_word_bad_text", f"{what} is empty")
    if len(t) > MAX_TERM:
        raise FixWordError("fix_word_too_long_text", f"{what} is limited to {MAX_TERM} characters")
    if _BAD.search(t) or not any(c.isalpha() for c in t) or t.strip(" .'’-") != t.strip():
        raise FixWordError("fix_word_bad_text", f"{what} may hold letters, digits, spaces, hyphens, apostrophes and full stops only")
    low = t.lower()
    if "http" in low or "www." in low or ".." in t:
        raise FixWordError("fix_word_bad_text", f"{what} cannot be an address")
    try:   # the same deterministic screen as a prompt (common/safety.py)
        from common import safety
        if safety.screen(t):
            raise FixWordError("fix_word_blocked", "this text cannot be used")
    except ImportError:   # pragma: no cover - a bundle without common
        pass
    return t


def fold(s: str) -> str:
    """Accent- and case-insensitive form: Matías, MATÍAS and matias are the same."""
    return "".join(c for c in unicodedata.normalize("NFD", s).casefold() if unicodedata.category(c) != "Mn")


def _folded_with_map(s: str) -> Tuple[str, List[int]]:
    chars: List[str] = []
    idx: List[int] = []
    for i, ch in enumerate(s):
        for c in fold(ch):
            chars.append(c)
            idx.append(i)
    return "".join(chars), idx


def _upper_case(matched: str) -> bool:
    letters = [c for c in matched if c.isalpha()]
    return len(letters) >= 2 and all(c.isupper() for c in letters)


def replace_text(text: str, wrong: str, right: str) -> Tuple[str, int]:
    """(new text, number of places). Whole words only (`Matías` is not found in `Matíasito`; `Mat` is not found in `Matías`), accent- and case-insensitive; `right` is written exactly as typed, in capitals where the word was
    in capitals. A text with no place comes back as the same object."""
    fw = fold(wrong).strip()
    if not fw or not isinstance(text, str) or not text:
        return text, 0
    t = unicodedata.normalize("NFC", text)
    ft, idx = _folded_with_map(t)
    out: List[str] = []
    pos = n = 0
    at = 0
    while True:
        k = ft.find(fw, at)
        if k < 0:
            break
        a = idx[k]
        b = idx[k + len(fw) - 1] + 1
        before = t[a - 1] if a > 0 else ""
        after = t[b] if b < len(t) else ""
        if (before and before.isalnum()) or (after and after.isalnum()) or (k > 0 and idx[k - 1] == a) or (k + len(fw) < len(idx) and idx[k + len(fw)] == idx[k + len(fw) - 1]):
            at = k + 1
            continue
        out.append(t[pos:a])
        out.append(right.upper() if _upper_case(t[a:b]) else right)
        pos = b
        n += 1
        at = k + len(fw)
    if not n:
        return text, 0
    out.append(t[pos:])
    return "".join(out), n


# ------------------------------------------------------------------------------------------------ walking a plan
def _is_machine_string(s: str) -> bool:
    """A value that looks like a file key, a link, an id or a hash is never text on screen."""
    if "/" in s and " " not in s:
        return True
    if re.fullmatch(r"[0-9a-f]{8,64}", s):
        return True
    return s.startswith(("s3://", "http://", "https://"))


class _Walker:
    def __init__(self, wrong: str, right: str):
        self.wrong, self.right = wrong, right
        self.counts: Dict[str, int] = {}
        self.overflow: List[Dict[str, Any]] = []
        self.beats: List[str] = []
        self.dub_skipped = 0
        self.cap_text = 84

    def cat(self, path: Tuple[Any, ...], beat_plan: bool) -> str:
        keys = [p for p in path if isinstance(p, str)]
        head = keys[0] if keys else ""
        if head == "layers":
            sub = keys[1] if len(keys) > 1 else ""
            if sub == "captions":
                return "captions"
            if sub == "split":
                if len(keys) > 2 and keys[2] == "headline":
                    return "titles"
                return "board"
            if sub in ("chapters", "titles", "lower_thirds", "overlay", "text"):
                return "titles"
            return "other"
        if head in ("title", "description"):
            return "titles"
        if head == "beats":
            if "narration" in keys:
                return "narration"
            if "chapter" in keys:
                return "titles"
            return "cards"
        return "other"

    def string(self, s: str, path: Tuple[Any, ...], beat_plan: bool, beat_id: Optional[str]) -> str:
        if _is_machine_string(s):
            return s
        new, n = replace_text(s, self.wrong, self.right)
        if not n:
            return s
        keys = [p for p in path if isinstance(p, str)]
        is_row = any(k in _WORD_ROW_KEYS for k in keys)
        c = self.cat(path, beat_plan)
        if not is_row:
            self.counts[c] = self.counts.get(c, 0) + n
        last = keys[-1] if keys else ""
        cap = ROOT_TITLE_CAP if (len(keys) == 1 and last == "title") else (self.cap_text if (c == "captions" and last == "text") else CAPS.get(last))
        if cap and len(new) > cap and len(new) > len(s) and not is_row:
            self.overflow.append({"where": c, "limit": cap, "text": new[:80]})
        if beat_id and c in ("narration", "cards", "titles") and beat_id not in self.beats:
            self.beats.append(beat_id)
        return new

    def node(self, x: Any, path: Tuple[Any, ...], beat_plan: bool, beat_id: Optional[str]) -> Any:
        if isinstance(x, str):
            return self.string(x, path, beat_plan, beat_id)
        if isinstance(x, list):
            return [self.node(v, path + (i,), beat_plan, beat_id) for i, v in enumerate(x)]
        if isinstance(x, dict):
            out: Dict[str, Any] = {}
            for k, v in x.items():
                if k in DENY:
                    out[k] = v
                else:
                    out[k] = self.node(v, path + (k,), beat_plan, beat_id)
            return out
        return x


def _count_dub(plan: Dict[str, Any], wrong: str) -> int:
    segs = ((plan.get("layers") or {}).get("dub") or {}).get("segments")
    n = 0
    for sg in segs if isinstance(segs, list) else []:
        if isinstance(sg, dict) and isinstance(sg.get("text"), str):
            n += replace_text(sg["text"], wrong, "x")[1]
    return n


def apply(plan: Dict[str, Any], wrong: Any, right: Any) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The saved plan with `wrong` replaced by `right` wherever it is text on screen or narration. -> (new plan, report). The report: {wrong, right, kind ("recording"|"beats"), places {category: n}, total, beats [ids whose
    narration or cards changed], spoken_same (a change of capitals only: the voice is not asked again), dub_skipped (places in a translated voice that stay as they are), warnings []}. Raises FixWordError:
    `fix_word_bad_text`, `fix_word_too_long_text`, `fix_word_blocked` (the typed words), `fix_word_same` (nothing to change), `fix_word_not_found` (no place), `fix_word_too_long` (the new text does not fit: `data.overflow`),
    `fix_word_invalid` (the edited plan fails its own checks)."""
    w, r = clean_term(wrong, "the wrong word"), clean_term(right, "the right word")
    if fold(w) == fold(r) and w == r:
        raise FixWordError("fix_word_same", "the two are the same")
    if not isinstance(plan, dict):
        raise FixWordError("fix_word_invalid", "no plan")
    recording = plan.get("kind") == "recording"
    wk = _Walker(w, r)
    if recording:
        from . import recording_plan as rp
        wk.cap_text = rp.MAX_CHARS.get(str(plan.get("aspect") or "16:9"), 84)
    new = copy.deepcopy(plan)
    top = ("title", "description", "layers") if recording else ("title", "description", "beats")
    for key in top:
        if key not in new:
            continue
        if key == "layers":
            lay = new["layers"]
            new["layers"] = {k: (v if k == "dub" else wk.node(v, ("layers", k), False, None)) for k, v in lay.items()}
        elif key == "beats":
            beats = []
            for b in new["beats"]:
                bid = b.get("id") if isinstance(b, dict) else None
                beats.append(wk.node(b, ("beats", "b"), True, bid) if isinstance(b, dict) else b)
            new["beats"] = beats
        else:
            new[key] = wk.node(new[key], (key,), not recording, None)
    if recording:
        wk.dub_skipped = _count_dub(plan, w)
    total = sum(wk.counts.values())
    if not total:
        raise FixWordError("fix_word_not_found", "that word is not in this video", {"dub_skipped": wk.dub_skipped})
    if wk.overflow:
        raise FixWordError("fix_word_too_long", "the new text does not fit", {"overflow": wk.overflow[:10]})
    if isinstance(new.get("say"), dict):   # a respelling kept for the voice (engine/pronounce.py) belongs to the OLD spelling: the voice is now given the right word as it is written
        new["say"] = {k: v for k, v in new["say"].items() if fold(str(k)) != fold(w)}
        if not new["say"]:
            new.pop("say")
    if not recording:
        from . import plan as plan_mod
        for b in new.get("beats") or []:
            if not isinstance(b, dict) or b.get("id") not in wk.beats:
                continue
            sc = b.get("scene") or {}
            try:
                b["scene"] = {"type": sc.get("type"), "props": plan_mod.sanitize_props(sc.get("type"), sc.get("props") if isinstance(sc.get("props"), dict) else {})}
            except (ValueError, TypeError, AttributeError, KeyError) as e:
                raise FixWordError("fix_word_invalid", f"a card could not hold the new text: {e}") from e
            if (sc.get("type") == "whiteboard") and b.get("narration"):
                try:
                    from . import whiteboard_policy
                    whiteboard_policy.retie(b["scene"]["props"], b["narration"])
                except Exception:   # noqa: BLE001 - a board that cannot be tied again keeps its own timing
                    pass
    else:
        from . import recording_plan as rp
        from . import recording_split
        cap = (new.get("layers") or {}).get("captions")
        errs: List[str] = []
        if isinstance(cap, dict) and cap.get("cues"):   # only what the text can break: the cue rules of the captions and the split layer's own checks (not the whole plan: a plan carries layers added later, e.g. voice_polish)
            errs += rp.validate_cues(cap["cues"], new.get("spine"), new.get("aspect"), str(cap.get("from") or "speech"))
        errs += recording_split.validate(new)
        if errs:
            raise FixWordError("fix_word_too_long" if any("cue" in str(e) for e in errs) else "fix_word_invalid", "the new text does not fit: " + "; ".join(map(str, errs[:3])),
                               {"overflow": [{"where": "captions", "limit": wk.cap_text, "text": r}]} if any("cue" in str(e) for e in errs) else {})
    log = [e for e in (new.get("fix_words") or []) if isinstance(e, dict)][-(MAX_LOG - 1):]
    new["fix_words"] = log + [{"wrong": w, "right": r}]
    report = {"wrong": w, "right": r, "kind": "recording" if recording else "beats", "places": dict(sorted(wk.counts.items())), "total": total, "beats": list(wk.beats),
              "spoken_same": w.casefold() == r.casefold(), "dub_skipped": wk.dub_skipped, "warnings": (["dub_not_changed"] if wk.dub_skipped else [])}
    return new, report


def with_from_rev(plan: Dict[str, Any], rev: int) -> Dict[str, Any]:
    """Records on the plan's last log entry which revision the fix started from (what undo goes back to)."""
    log = plan.get("fix_words")
    if isinstance(log, list) and log and isinstance(log[-1], dict):
        log[-1]["from_rev"] = int(rev)
    return plan


def undo_source(plan: Dict[str, Any]) -> int:
    """The revision the last fix started from. Raises FixWordError `fix_word_nothing_to_undo`."""
    log = plan.get("fix_words")
    if isinstance(log, list) and log and isinstance(log[-1], dict) and isinstance(log[-1].get("from_rev"), int) and log[-1]["from_rev"] >= 1:
        return int(log[-1]["from_rev"])
    raise FixWordError("fix_word_nothing_to_undo", "there is no fix to undo")


def undone(old_plan: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    """The plan of the revision the last fix started from, as a new plan: the text is the old one, the fix log is the current one without its last entry. (Media measured since stays: it is the same for the
    old text, which is why the re-render reuses every cached chunk.)"""
    new = copy.deepcopy(old_plan)
    log = [e for e in (current.get("fix_words") or []) if isinstance(e, dict)][:-1]
    if log:
        new["fix_words"] = log
    else:
        new.pop("fix_words", None)
    return new


def replace_words(rows: Any, wrong: str, right: str) -> Tuple[List[List[Any]], int]:
    """Transcript word rows [start, end, text, speaker] with the replacement (punctuation glued to a word stays). -> (rows, number of places)."""
    out: List[List[Any]] = []
    n = 0
    for row in rows if isinstance(rows, list) else []:
        r = list(row)
        if len(r) >= 3 and isinstance(r[2], str):
            r[2], k = replace_text(r[2], wrong, right)
            n += k
        out.append(r)
    return out, n


def replace_words_doc(doc: Dict[str, Any], pairs: List[Tuple[str, str]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """A words.json document with the person's saved spellings applied to its rows. -> (document, corrections [{i, t, original, replacement, reason: "saved"}]); the document is the same object when nothing changed."""
    rows = [list(r) for r in (doc.get("words") or [])]
    fixes: List[Dict[str, Any]] = []
    for wrong, right in pairs:
        for i, r in enumerate(rows):
            if len(r) >= 3 and isinstance(r[2], str):
                new, k = replace_text(r[2], wrong, right)
                if k:
                    fixes.append({"i": i, "t": r[0], "original": r[2], "replacement": new, "reason": "saved"})
                    r[2] = new
    return ({**doc, "words": rows} if fixes else doc), fixes
