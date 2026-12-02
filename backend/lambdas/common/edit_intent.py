"""R314, recording-led videos (docs/RECORDING_LED_EDIT_ANALYSIS_2026-12-01.md section 4a, docs/RECORDING_LED_SLICE1_PLAN.md): the typed EDIT INTENT of a request and the route it gives.

The request check returns one more typed object next to its verdict (`edit`); nothing of it is free text and nothing of it reaches a planner prompt. This module is the code side of it, pure (no model, no AWS, no network):

  clean(raw)                        the object as the engine trusts it: known keys, known values, everything else dropped; None when it says nothing.
  resolve(edit, options, media)     the ROUTE of the video ("recording": the person's recording IS the video, own voice, subtitles; "story": today's narrated video), the layers to make and the key of the ONE line that
                                    tells the person what was done differently. Decided at Create, from the request and from facts known at Create (the length, and so the credits, are fixed there).
  state helpers                     where the decision travels: `edit_route` in the workflow input (and on the video row), read by the understand and the plan steps.

Slice 4 (R326a, docs/RECORDING_LED_SLICE4_CUT.md): the same typed object also asks for a CUT of the recording (`trim`: clean = dead air and, with `fillers`, filler sounds out; highlights = the best parts,
to `target_s`), for SEVERAL recordings joined in the order attached, and for how a recording of another shape fills the frame (`crop`: fill = cropped, fit = whole over a blurred copy). The length, and so the
credits, are fixed here from the sources: a cut is never longer than them (clean: the recordings' own length at most; highlights: the target, never more than the recordings).

Slice 1 (lead decisions, 1 Dec 2026): the route follows the REQUEST alone (a request that says nothing about keeping the recording gets today's story video); ONE subtitle row (the language asked, the spoken language when none
is asked); recordings up to 12 minutes; a longer one, or a fixed length shorter than the recording, gets today's story video and a note; the length (and the credits) of a recording-led video are the recording's own.
"""
import re
from typing import Any, Dict, List, Optional

from common import edit_split   # R337

SPINES = ("recording", "story")
VOICES = ("own", "narrator", "both")
TRIM_MODES = ("clean", "highlights")
SOURCE = "source"                                    # captions in the language that is spoken
CAPTION_LANGUAGES = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")   # = engine/voices.READY (fonts and word rules exist; a test keeps the two equal). Korean has no font in the render package yet.
MAX_RECORDING_S = 720.0                              # 12 minutes: the product's longest video (sf_launcher.MAX_MINUTES)
MIN_RECORDING_S = 3.0                                # shorter than this is not a video
LENGTH_SLACK_S = 1.0                                 # a fixed length this close under the recording's still counts as "the whole recording" (a 60 s chip for a 60.4 s file)
MAX_TRIM_TARGET_S = 4 * 3600.0
CROPS = ("fill", "fit")
ORIENTATIONS = edit_split.ORIENTATIONS     # R338 + R337: one set of names (common/edit_split.py)
LAYOUTS = edit_split.LAYOUTS               # split_left | split_right | full (R338's answer "split" is read as split_left)
MAX_RECORDINGS = 5                                   # recordings joined in one video (a render chunk per cut and per ten seconds; the digests are read in parallel)
HIGHLIGHT_MIN_SOURCE_S = 25.0                        # a shorter recording has no "best parts" (= engine/recording_cut.MIN_HIGHLIGHT_SOURCE_S; a test keeps them equal)
HIGHLIGHT_SHARE, HIGHLIGHT_MIN_S, HIGHLIGHT_MAX_S = 0.4, 20.0, 60.0   # no target named: 40 % of the recordings, 20 to 60 s (= engine/recording_cut.default_target; a test keeps them equal)
ROUTE_RECORDING, ROUTE_STORY = "recording", "story"
STATE_KEY = "edit_route"                             # the workflow input / video row field that carries the decision
_LANG = re.compile(r"^[a-z]{2}$")

# note keys (texts: common/i18n.py, `rec.note.<key>`, en + es). ONE note per video: the first that applies, in this order.
NOTE_ATTACH = "attach"                   # asked to keep a recording, none attached
NOTE_FROM_LIBRARY = "from_library"       # the video was cut on the phone (only its first seconds exist here)
NOTE_ONE_ONLY = "one_only"               # more recordings than can be joined (MAX_RECORDINGS)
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
NOTE_NOTHING_CUT = "nothing_cut"         # (plan time) a cut was asked and there was nothing to take out (or no speech to find it by): the recording is kept whole
NOTE_SPLIT_DONE = "split_done"                 # (plan time, R337b) the split layout was made: the line is composed from the row (common/edit_note.split_line)
NOTE_SPLIT_UNAVAILABLE = "split_unavailable"   # (plan time, R337) a split layout was asked and could not be made (not landscape, no speech, too short): the recording is kept whole
NOTE_FIELDS_NO_RECORDING = "fields_no_recording"   # (R364) the person chose a cut-out or a split layout and no video is attached: ignored, nothing charged
NOTE_DUB_NOT_MADE = "dub_not_made"                  # (R365, plan or audio time) the second voice could not be made: the person's own voice stays, its credits are returned
NOTE_CUTOUT_NEEDS_SPLIT = "cutout_needs_split"      # (R364) a cut-out was chosen with no split layout (chosen or read from the words): ignored, nothing charged
NOTE_CUTOUT_OFF = "cutout_off"                      # (R374) the person cut-out `person` is switched off (knob `cutout_person_enabled`): the plain panel is made, nothing charged for it
NOTE_CUTOUT_NOT_MADE = "cutout_not_made"            # (R374, finalize time) the cut-out could not be made while rendering: the plain panel was drawn and its credits were returned
NOTE_FALLBACK_STORY = "fallback_story"   # (understand time) the recording could not be read: today's story video
NOTE_DIRECTED = "directed"               # (plan time, R333) the edit director made the video: the line says what was added and what is not available yet (common/edit_note.py composes it from the row)
NOTES = (NOTE_ATTACH, NOTE_FROM_LIBRARY, NOTE_ONE_ONLY, NOTE_TOO_LONG, NOTE_TOO_SHORT, NOTE_FIXED_LENGTH, NOTE_DUB_LATER, NOTE_CAPTION_LANGUAGE, NOTE_WHOLE_ONLY, NOTE_PHOTOS_UNUSED, NOTE_NO_SPEECH,
         NOTE_NOT_TRANSLATED, NOTE_NO_CAPTIONS, NOTE_NOTHING_CUT, NOTE_SPLIT_UNAVAILABLE, NOTE_SPLIT_DONE, NOTE_FIELDS_NO_RECORDING, NOTE_CUTOUT_NEEDS_SPLIT, NOTE_FALLBACK_STORY, NOTE_DIRECTED, NOTE_DUB_NOT_MADE, NOTE_CUTOUT_OFF, NOTE_CUTOUT_NOT_MADE)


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
        if _flag(trim.get("fillers")) is True:
            t["fillers"] = True
        out["trim"] = t
    if raw.get("crop") in CROPS:   # (a key only when set: an object that never spoke of it is what it was before slice 4)
        out["crop"] = raw["crop"]
    if raw.get("polish") is True:   # R378: "Polish my voice" (typed `voice_polish` on): the audio step cleans and evens the person's own sound; a key only when true (an object that never said it is what it was before)
        out["polish"] = True
    if raw.get("soften") is True:   # R392: "Soften skin" (typed `soften` on): the picture step softens the skin of the person's own recording; a key only when true
        out["soften"] = True
    if _flag(raw.get("cold_open")) is not None:   # R333: start with the best moment (true), or refused (false); a key only when said (structure only: the director honours it, off unless true)
        out["cold_open"] = raw["cold_open"]
    from common import edit_finish
    edit_finish.clean_into(raw, out)                 # R326: `grade` and `overlays`, present only when said
    edit_split.clean_into(raw, out)                  # R337 + R338: `layout` (split_left | split_right | full), `orientation`, `motion`, present only when said (also what an answer of common/ask_effect writes)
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
    if len(vids) > MAX_RECORDINGS:
        return _story("too_many_videos", NOTE_ONE_ONLY)
    if any(not v.get("raw") for v in vids):
        return _story("not_whole", NOTE_FROM_LIBRARY)
    if m.get("understands", True) is False:
        return _story("cannot_hear")
    durs = [_num(v.get("duration")) or 0.0 for v in vids]
    if min(durs) < MIN_RECORDING_S:
        return _story("too_short", NOTE_TOO_SHORT)
    dur = sum(durs)
    if dur > MAX_RECORDING_S:
        return _story("too_long", NOTE_TOO_LONG)
    trim = e.get("trim")
    fixed = _num(opts.get("length_s"))
    length = dur                                     # the most the video can be: what the credits are counted on (a cut is never longer; cleaning is only known once the words are)
    if fixed is not None and fixed < dur - LENGTH_SLACK_S:
        if not (trim and trim["mode"] == "highlights"):
            return _story("fixed_length", NOTE_FIXED_LENGTH)
    if trim and trim["mode"] == "highlights":
        target = fixed if fixed is not None else trim.get("target_s")
        length = highlight_length(dur, target, [d for d in durs])
    # ---- recording-led: the layers this route can make, and the first thing it cannot
    notes: List[str] = []
    cap, dub = e.get("captions"), e.get("dub")
    lang: Optional[str] = None
    if cap:
        lang = cap["language"]
    elif dub:
        lang = dub["language"]                       # a second voice was asked: its words are shown as subtitles instead
    elif opts.get("captions", True) is not False:
        lang = SOURCE                                # the form's subtitles switch (on by default), as for every video
    make_dub = bool(dub) and opts.get("dub") is True and dub["language"] in CAPTION_LANGUAGES   # R365: the stage makes a second voice (plans knob `dub_enabled`, passed by the quote and Create); else today's line: subtitles only
    if dub and not make_dub:
        notes.append(NOTE_DUB_LATER)
    if lang not in (None, SOURCE) and lang not in CAPTION_LANGUAGES:
        lang = SOURCE
        notes.append(NOTE_CAPTION_LANGUAGE)
    director = director_of(e, opts, len(vids))
    split = edit_split.is_split(e.get("layout"))
    if ((e.get("illustrate") is True and not split) or e.get("music") is True) and not director or (e.get("voice") in ("narrator", "both") and not make_dub):   # R366: a made dub is a second voice, never the whole_only note; R337: a split layout IS the sketchboard that was asked for
        notes.append(NOTE_WHOLE_ONLY)
    if int(m.get("photos") or 0) > 0:
        notes.append(NOTE_PHOTOS_UNUSED)
    ids = [str(v.get("id") or "") for v in vids]
    return {"route": ROUTE_RECORDING, "why": "asked", "source_id": ids[0], **({"source_ids": ids} if len(ids) > 1 else {}), "length_s": round(length, 2), "layers": _layers(lang, e), "note": notes[0] if notes else None,
            **({"trim": trim} if trim else {}), **({"crop": e["crop"]} if e.get("crop") else {}), **({"director": director} if director else {}), **({"dub": dub} if make_dub else {}), **({"polish": True} if e.get("polish") is True and opts.get("polish") is True else {}), **({"soften": True} if e.get("soften") is True and opts.get("soften") is True else {}), **edit_split.fields_of(e)}   # R378: the stage makes the voice polish (plans knob `voice_polish_enabled`, passed by the quote and Create); free, never a line of the price. R337 hook: layout, orientation, motion (R325: look)


DIRECTOR_WISH_KEYS = ("illustrate", "music", "cold_open")
MAX_SUPPLEMENT = 20


def director_of(e: Dict[str, Any], opts: Dict[str, Any], n_recordings: int) -> Optional[Dict[str, Any]]:
    """R333: does the edit director make this request? Only when the plans knob `edit_director` is on (`opts["director"]`, set by the launcher and the quote from the plans config), ONE recording is kept, no cut
    (`trim`: the earlier cut path stays authoritative), no second voice and no narrator, and the request asks for pictures over it (`illustrate`), music, or the cold open. -> {on, cutaways, wish} or None.
    `cutaways`: pictures may be shown over the recording (the knob `edit_director_cutaways` and the request did not refuse them). `wish`: the three typed flags the director reads."""
    if not opts.get("director") or n_recordings != 1:
        return None
    if e.get("trim") or e.get("dub") or e.get("voice") in ("narrator", "both"):
        return None
    split = edit_split.is_split(e.get("layout"))
    if not ((e.get("illustrate") is True and not split) or e.get("music") is True or e.get("cold_open") is True):   # a split layout carries its own sketchboard: pictures over the recording are not added to it
        return None
    wish = {k: e[k] for k in DIRECTOR_WISH_KEYS if isinstance(e.get(k), bool)}
    return {"on": True, "cutaways": bool(opts.get("director_cutaways")) and e.get("illustrate") is True and not split, "wish": wish}   # R346: never pictures over a split layout (its boards are the extra scenes): one supplement only


def clean_director(raw: Any) -> Optional[Dict[str, Any]]:
    """The director block of a stored route state, re-cleaned: {on: True, cutaways, wish: {illustrate?, music?, cold_open?}, supplement?: whole credits 0..MAX_SUPPLEMENT}. None when absent or off."""
    if not isinstance(raw, dict) or raw.get("on") is not True:
        return None
    wish = raw.get("wish") if isinstance(raw.get("wish"), dict) else {}
    out: Dict[str, Any] = {"on": True, "cutaways": raw.get("cutaways") is True, "wish": {k: wish[k] for k in DIRECTOR_WISH_KEYS if isinstance(wish.get(k), bool)}}
    sup = raw.get("supplement")
    if isinstance(sup, (int, float)) and not isinstance(sup, bool) and 0 < int(sup) <= MAX_SUPPLEMENT:
        out["supplement"] = int(sup)
    return out


def _layers(lang, e):
    from common import edit_finish   # R326: the finish layers (grade, overlays) travel with the route, only when the request said them
    layers = {"captions": {"language": lang}} if lang else {}
    layers.update(edit_finish.layers_of(e))
    return layers


def highlight_length(total_s: float, target_s: Optional[float], durations: Optional[List[float]] = None) -> float:
    """The length of a highlights video, at most: the target (a fixed length of the form, else the one in the request, else 40 % of the recordings, 20 to 60 s), never more than the recordings. A
    recording shorter than HIGHLIGHT_MIN_SOURCE_S has no best parts and is kept whole inside a joined video, and every longer one keeps at least 3 s: the bound allows for both. This is the number
    the credits are counted on; the plan never makes a video longer than it (engine/recording_plan._cut_parts)."""
    t = float(target_s) if target_s else min(total_s, max(HIGHLIGHT_MIN_S, min(HIGHLIGHT_MAX_S, total_s * HIGHLIGHT_SHARE)))
    ds = list(durations or [])
    short = sum(d for d in ds if d < HIGHLIGHT_MIN_SOURCE_S)
    longer = sum(1 for d in ds if d >= HIGHLIGHT_MIN_SOURCE_S)
    return float(min(max(t, short + 3.0 * longer), total_s))


# ------------------------------------------------------------------------------------------------ the decision as it travels (workflow input, video row)
def state_of(resolved: Dict[str, Any]) -> Dict[str, Any]:
    """What Create stores and the workflow carries (`edit_route`): small, typed, no text. {route, source_id?, captions?, note?}."""
    out: Dict[str, Any] = {"route": resolved.get("route") if resolved.get("route") in (ROUTE_RECORDING, ROUTE_STORY) else ROUTE_STORY}
    if out["route"] == ROUTE_RECORDING:
        out["source_id"] = str(resolved.get("source_id") or "")
        ids = [str(x) for x in (resolved.get("source_ids") or []) if x]
        if len(ids) > 1:
            out["source_ids"] = ids
        if resolved.get("trim"):
            out["trim"] = clean({"trim": resolved["trim"]})["trim"]
        if resolved.get("crop") in CROPS:
            out["crop"] = resolved["crop"]
        if clean_director(resolved.get("director")):
            out["director"] = clean_director(resolved["director"])
        cap = (resolved.get("layers") or {}).get("captions")
        if isinstance(cap, dict) and cap.get("language"):
            out["captions"] = str(cap["language"])
        if resolved.get("polish") is True:   # R378
            out["polish"] = True
        if resolved.get("soften") is True:   # R392
            out["soften"] = True
        d = clean({"dub": resolved.get("dub")}) if resolved.get("dub") else None   # R365: a second voice the route makes
        if d and d.get("dub"):
            out["dub"] = d["dub"]["language"]
        from common import edit_finish   # R326
        out.update(edit_finish.layers_of(resolved.get("layers")))
        out.update(edit_split.fields_of(resolved))   # R337 hook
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
    ids = [x for x in (r.get("source_ids") or []) if isinstance(x, str) and x] if isinstance(r.get("source_ids"), list) else []
    if len(ids) > 1 and len(ids) <= MAX_RECORDINGS and ids[0] == out.get("source_id"):
        out["source_ids"] = ids
    c = clean({"trim": r.get("trim"), "crop": r.get("crop")}) if r["route"] == ROUTE_RECORDING else None
    if c and c.get("trim"):
        out["trim"] = c["trim"]
    if c and c.get("crop"):
        out["crop"] = c["crop"]
    if r["route"] == ROUTE_RECORDING and clean_director(r.get("director")):
        out["director"] = clean_director(r["director"])
    if r.get("captions") == SOURCE or r.get("captions") in CAPTION_LANGUAGES:
        out["captions"] = r["captions"]
    if r["route"] == ROUTE_RECORDING and r.get("polish") is True:   # R378
        out["polish"] = True
    if r["route"] == ROUTE_RECORDING and r.get("soften") is True:   # R392
        out["soften"] = True
    if r["route"] == ROUTE_RECORDING and isinstance(r.get("dub"), str) and _language(r["dub"], False) in CAPTION_LANGUAGES:   # R365
        out["dub"] = _language(r["dub"], False)
    if r.get("note") in NOTES:
        out["note"] = r["note"]
    from common import edit_finish   # R326: re-cleaned on the way out, like everything else read from a stored state
    out.update(edit_finish.layers_of(r))
    if r["route"] == ROUTE_RECORDING:
        out.update(edit_split.fields_of(r))   # R337 hook
    return out


def source_ids(state: Any) -> List[str]:
    """The recordings of a recording-led state, in the order attached ([] for a story video)."""
    r = route_of(state)
    return list(r.get("source_ids") or ([r["source_id"]] if r.get("source_id") else []))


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
    return i18n.t(f"rec.note.{key}", locale or "en", minutes=int(MAX_RECORDING_S // 60), recordings=MAX_RECORDINGS)
