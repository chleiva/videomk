"""R314, recording-led videos (docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md section 4a, docs/RECORDING_LED_SLICE1_PLAN.md): the typed EDIT INTENT of a request and the route it gives.

The request check returns one more typed object next to its verdict (`edit`); nothing of it is free text and nothing of it reaches a planner prompt. This module is the code side of it, pure (no model, no AWS, no network):

  clean(raw)                        the object as the engine trusts it: known keys, known values, everything else dropped; None when it says nothing.
  resolve(edit, options, media)     the ROUTE of the video ("recording": the person's recording IS the video, own voice, subtitles; "story": today's narrated video), the layers to make and the key of the ONE line that
                                    tells the person what was done differently. Decided at Create, from the request and from facts known at Create (the length, and so the credits, are fixed there).
  state helpers                     where the decision travels: `edit_route` in the workflow input (and on the video row), read by the understand and the plan steps.

Slice 1 (lead decisions, 1 Dec 2026): the route follows the REQUEST alone (a request that says nothing about keeping the recording gets today's story video); ONE subtitle row (the language asked, the spoken language when none
is asked); recordings up to 12 minutes; a longer one, or a fixed length shorter than the recording, gets today's story video and a note; the length (and the credits) of a recording-led video are the recording's own.
"""
import re
from typing import Any, Dict, List, Optional

SPINES = ("recording", "story")
VOICES = ("own", "narrator", "both")
TRIM_MODES = ("clean", "highlights")
SOURCE = "source"                                    # captions in the language that is spoken
CAPTION_LANGUAGES = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")   # = engine/voices.READY (fonts and word rules exist; a test keeps the two equal). Korean has no font in the render package yet.
MAX_RECORDING_S = 720.0                              # 12 minutes: the product's longest video (sf_launcher.MAX_MINUTES)
MIN_RECORDING_S = 3.0                                # shorter than this is not a video
LENGTH_SLACK_S = 1.0                                 # a fixed length this close under the recording's still counts as "the whole recording" (a 60 s chip for a 60.4 s file)
MAX_TRIM_TARGET_S = 4 * 3600.0
ROUTE_RECORDING, ROUTE_STORY = "recording", "story"
STATE_KEY = "edit_route"                             # the workflow input / video row field that carries the decision
_LANG = re.compile(r"^[a-z]{2}$")

# note keys (texts: common/i18n.py, `rec.note.<key>`, en + es). ONE note per video: the first that applies, in this order.
NOTE_ATTACH = "attach"                   # asked to keep a recording, none attached
NOTE_FROM_LIBRARY = "from_library"       # the video was cut on the phone (only its first seconds exist here)
NOTE_ONE_ONLY = "one_only"               # several videos: joining them is a later slice
NOTE_TOO_LONG = "too_long"               # over 12 minutes
NOTE_TOO_SHORT = "too_short"
NOTE_FIXED_LENGTH = "fixed_length"       # a fixed length shorter than the recording
NOTE_DUB_LATER = "dub_later"             # a second voice was asked: subtitles are made instead
NOTE_CAPTION_LANGUAGE = "caption_language"   # subtitles asked in a language the renderer cannot write
NOTE_WHOLE_ONLY = "whole_only"           # trimming, music, pictures over it, a narrator: not yet
NOTE_PHOTOS_UNUSED = "photos_unused"
NOTE_NO_SPEECH = "no_speech"             # (plan time) nothing was said: no subtitles
NOTE_NOT_TRANSLATED = "not_translated"   # (plan time) the translation failed its checks: subtitles in the spoken language
NOTE_NO_CAPTIONS = "no_captions"         # (plan time) subtitles could not be made (a language the renderer cannot write, or cues that broke the rules)
NOTE_FALLBACK_STORY = "fallback_story"   # (understand time) the recording could not be read: today's story video
NOTES = (NOTE_ATTACH, NOTE_FROM_LIBRARY, NOTE_ONE_ONLY, NOTE_TOO_LONG, NOTE_TOO_SHORT, NOTE_FIXED_LENGTH, NOTE_DUB_LATER, NOTE_CAPTION_LANGUAGE, NOTE_WHOLE_ONLY, NOTE_PHOTOS_UNUSED, NOTE_NO_SPEECH,
         NOTE_NOT_TRANSLATED, NOTE_NO_CAPTIONS, NOTE_FALLBACK_STORY)


# ------------------------------------------------------------------------------------------------ clean
def _language(v: Any, allow_source: bool) -> Optional[str]:
    """`en`, `EN`, `es-MX`, `pt_BR` -> the two-letter language; `source` when allowed; anything else None."""
    if not isinstance(v, str):
        return None
    s = v.strip().lower().replace("_", "-")
    if allow_source and s == SOURCE:
        return SOURCE
    s = s.split("-")[0]
    return s if _LANG.match(s) else None


def _flag(v: Any) -> Optional[bool]:
    return v if isinstance(v, bool) else None


def clean(raw: Any) -> Optional[Dict[str, Any]]:
    """The typed edit intent, or None when the request said nothing about editing. Every field is one of a fixed set of values (or a two-letter language, or a number of seconds): an unknown key or value is dropped,
    a string is never kept as written. Idempotent."""
    if not isinstance(raw, dict):
        return None
    out: Dict[str, Any] = {"spine": raw.get("spine") if raw.get("spine") in SPINES else None, "voice": raw.get("voice") if raw.get("voice") in VOICES else None, "captions": None, "dub": None,
                           "illustrate": _flag(raw.get("illustrate")), "trim": None, "music": _flag(raw.get("music"))}
    cap = raw.get("captions")
    if cap is True:
        out["captions"] = {"language": SOURCE}
    elif isinstance(cap, dict):
        out["captions"] = {"language": _language(cap.get("language"), True) or SOURCE}
    dub = raw.get("dub")
    if isinstance(dub, dict) and _language(dub.get("language"), False):
        out["dub"] = {"language": _language(dub.get("language"), False)}
    trim = raw.get("trim")
    if isinstance(trim, dict) and trim.get("mode") in TRIM_MODES:
        t: Dict[str, Any] = {"mode": trim["mode"]}
        ts = trim.get("target_s")
        if isinstance(ts, (int, float)) and not isinstance(ts, bool) and 1.0 <= float(ts) <= MAX_TRIM_TARGET_S:
            t["target_s"] = round(float(ts), 1)
        out["trim"] = t
    from common import edit_finish
    edit_finish.clean_into(raw, out)                 # R326: `grade` and `overlays`, present only when said
    return out if any(v is not None for v in out.values()) else None


# ------------------------------------------------------------------------------------------------ resolve
def _num(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) > 0 else None


def wants_recording(edit: Optional[Dict[str, Any]]) -> bool:
    """Does the request ask to keep the recording as the video? `spine: recording`; or no spine named and `voice: own` (no generated narration is only possible with the recording as the video) or a `dub` (a second
    voice over what the person says is a voice over their recording; the live reading of "dub my recording" left the spine unnamed once in 24: backend/scripts/edit_intent_eval_r314.py). `spine: story` never."""
    return bool(edit) and (edit.get("spine") == "recording" or (edit.get("spine") is None and (edit.get("voice") == "own" or bool(edit.get("dub")))))


def _story(why: str, note: Optional[str] = None) -> Dict[str, Any]:
    return {"route": ROUTE_STORY, "why": why, "source_id": None, "length_s": None, "layers": {}, "note": note}


def resolve(edit: Any, options: Optional[Dict[str, Any]] = None, media: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The route of a request. -> {route, why, source_id, length_s, layers, note}.

    `edit`     the request's edit intent (cleaned here again).
    `options`  what the form says: `length_s` (None = Auto, else the fixed length asked, seconds), `captions` (the subtitles switch, default on), `deck` / `first_video` (those flows keep their own video).
    `media`    facts known at Create, no model: `videos` [{id, duration, has_audio, raw}] (`raw`: stored whole, as My media and Android's whole-file attach do; a video cut on the phone is not), `photos` (count),
               `understands` (this server can hear a recording: the understand step and the digest service are on; default true).

    The table of the design (4a), under the lead decisions: the request decides what to keep, the media decides what is possible, the difference is ONE line (`note`, a key of NOTES).
    `layers`: {"captions": {"language": "source" | "<xx>"}} or {} (slice 1 makes nothing else). `length_s`: the recording's length: what Auto and the price use for this route."""
    e = clean(edit)
    opts, m = options or {}, media or {}
    if not wants_recording(e):
        return _story("not_asked")
    if opts.get("deck") or opts.get("first_video"):
        return _story("other_flow")
    vids: List[Dict[str, Any]] = [v for v in (m.get("videos") or []) if isinstance(v, dict)]
    if not vids:
        return _story("no_video", NOTE_ATTACH)
    if len(vids) > 1:
        return _story("several_videos", NOTE_ONE_ONLY)
    v = vids[0]
    if not v.get("raw"):
        return _story("not_whole", NOTE_FROM_LIBRARY)
    if m.get("understands", True) is False:
        return _story("cannot_hear")
    dur = _num(v.get("duration")) or 0.0
    if dur < MIN_RECORDING_S:
        return _story("too_short", NOTE_TOO_SHORT)
    if dur > MAX_RECORDING_S:
        return _story("too_long", NOTE_TOO_LONG)
    fixed = _num(opts.get("length_s"))
    if fixed is not None and fixed < dur - LENGTH_SLACK_S:
        return _story("fixed_length", NOTE_FIXED_LENGTH)
    # ---- recording-led: the layers slice 1 can make, and the first thing it cannot
    notes: List[str] = []
    cap, dub = e.get("captions"), e.get("dub")
    lang: Optional[str] = None
    if cap:
        lang = cap["language"]
    elif dub:
        lang = dub["language"]                       # a second voice was asked: its words are shown as subtitles instead
    elif opts.get("captions", True) is not False:
        lang = SOURCE                                # the form's subtitles switch (on by default), as for every video
    if dub:
        notes.append(NOTE_DUB_LATER)
    if lang not in (None, SOURCE) and lang not in CAPTION_LANGUAGES:
        lang = SOURCE
        notes.append(NOTE_CAPTION_LANGUAGE)
    if e.get("trim") or e.get("illustrate") is True or e.get("music") is True or e.get("voice") in ("narrator", "both"):
        notes.append(NOTE_WHOLE_ONLY)
    if int(m.get("photos") or 0) > 0:
        notes.append(NOTE_PHOTOS_UNUSED)
    from common import edit_finish   # R326: the finish layers (grade, overlays) travel with the route, only when the request said them
    layers = {"captions": {"language": lang}} if lang else {}
    layers.update(edit_finish.layers_of(e))
    return {"route": ROUTE_RECORDING, "why": "asked", "source_id": str(v.get("id") or ""), "length_s": round(dur, 2), "layers": layers, "note": notes[0] if notes else None}


# ------------------------------------------------------------------------------------------------ the decision as it travels (workflow input, video row)
def state_of(resolved: Dict[str, Any]) -> Dict[str, Any]:
    """What Create stores and the workflow carries (`edit_route`): small, typed, no text. {route, source_id?, captions?, note?}."""
    out: Dict[str, Any] = {"route": resolved.get("route") if resolved.get("route") in (ROUTE_RECORDING, ROUTE_STORY) else ROUTE_STORY}
    if out["route"] == ROUTE_RECORDING:
        out["source_id"] = str(resolved.get("source_id") or "")
        cap = (resolved.get("layers") or {}).get("captions")
        if isinstance(cap, dict) and cap.get("language"):
            out["captions"] = str(cap["language"])
        from common import edit_finish   # R326
        out.update(edit_finish.layers_of(resolved.get("layers")))
    if resolved.get("note") in NOTES:
        out["note"] = resolved["note"]
    return out


def route_of(state: Any) -> Dict[str, Any]:
    """`edit_route` of a workflow state, an event or a video row, made safe to read ({} when absent or malformed)."""
    r = state.get(STATE_KEY) if isinstance(state, dict) else None
    if not isinstance(r, dict) or r.get("route") not in (ROUTE_RECORDING, ROUTE_STORY):
        return {}
    out: Dict[str, Any] = {"route": r["route"]}
    if isinstance(r.get("source_id"), str) and r["source_id"]:
        out["source_id"] = r["source_id"]
    if r.get("captions") == SOURCE or r.get("captions") in CAPTION_LANGUAGES:
        out["captions"] = r["captions"]
    if r.get("note") in NOTES:
        out["note"] = r["note"]
    from common import edit_finish   # R326: re-cleaned on the way out, like everything else read from a stored state
    out.update(edit_finish.layers_of(r))
    return out


def is_recording(state: Any) -> bool:
    r = route_of(state)
    return r.get("route") == ROUTE_RECORDING and bool(r.get("source_id"))


def downgraded(state: Dict[str, Any], note: str = NOTE_FALLBACK_STORY) -> Dict[str, Any]:
    """The state with the route turned back to today's story video (the recording could not be read): `edit_route` = {route: story, was: recording, note}."""
    return {**state, STATE_KEY: {"route": ROUTE_STORY, "was": ROUTE_RECORDING, "note": note}}


def note_text(key: Any, locale: Optional[str] = "en") -> str:
    """The one line for the person (en / es), composed by the server; '' for no key or an unknown one."""
    if key not in NOTES:
        return ""
    from common import i18n
    return i18n.t(f"rec.note.{key}", locale or "en", minutes=int(MAX_RECORDING_S // 60))
