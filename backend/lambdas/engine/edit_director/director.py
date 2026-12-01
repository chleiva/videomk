"""R328, the edit director: `direct(words, wish, source_info, available_renderers) -> EDL`.

A pure function (the only impure thing is the injected `ask`, at most ONE call, for the cutaway choice). It reads the words and the typed wish and returns an edit decision list: typed operations on the
OUTPUT timeline, each with the skill it comes from, a reason, its parameters and a status (`ready` when the skill's renderer is in `available_renderers`, else `planned`).

THE NO-OP GUARD. A wish is OPEN when it asks for improvement without naming what ("make it professional / world class", "add anything that helps": the request check types that as `illustrate: true`
alone, or `polish: "open"`). An open wish never gives an empty or pass-through list: it gets the baseline polish bundle (captions, pause tightening, title, chapters, colour, loudness and light cleanup,
music bed, end card) and cutaways chosen from the speech. If the list would still hold fewer than `MIN_VISIBLE` visible operations, the guard adds the visible ones that need no speech. A SPECIFIC wish is
respected exactly (only what was asked); `polish: "as_is"` gives an empty list on purpose (`pass_through: true`, `reason: "asked"`), and the quote then charges nothing (pricing.quote).

Typed wish = `common/edit_intent.clean` output (spine, voice, captions, dub, illustrate, trim, music) plus three optional keys the request check should add: `polish` ("open" | "only" | "as_is"),
`speaker_name` and `title` (text the person supplied; a name is never invented). `voice: "own"` is always honoured: this director never narrates or dubs by itself.
"""
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, Tuple

from . import cutaways as cw
from . import skills, speech

SCHEMA = "vmk.edl.v1"
CAPTION_LANGUAGES = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")   # = engine/voices.READY (the renderer's fonts)
MIN_VISIBLE = 3                     # an open wish gives at least this many visible operations (2 when the recording has no speech and no title was given)
MIN_VISIBLE_NO_SPEECH = 2
VISIBLE = {"cold_open", "captions", "pause_tighten", "filler_cut", "title_overlay", "lower_third", "chapter_title", "cutaway", "colour_correct", "end_card", "punch_in"}
AUDIBLE = {"loudness_normalize", "denoise", "music_bed"}
RENDERERS_ON_MAIN = frozenset({"captions", "loudness", "closing_card"})   # what the recording-led path can render today (slice 1); the caller passes the real set
PAUSE_CUT_MIN_S, PAUSE_KEEP_S, MIN_REMOVED_S, LEAD_KEEP_S, TAIL_KEEP_S, MAX_REMOVED_SHARE = 0.6, 0.4, 0.2, 0.4, 0.6, 0.15
FILLERS = frozenset(skills.params("pacing")["filler_tokens_safe"])
TITLE_START_S, TITLE_S, TITLE_CHARS = 0.3, 3.5, 110   # 110: a whole sentence of the person (the card shrinks and wraps to hold it; it never drops words)
CHAPTER_MIN_VIDEO_S, CHAPTER_MIN_COUNT, CHAPTER_MIN_S, CHAPTER_CARD_S = 40.0, 3, 10.0, 2.0
END_CARD_S, END_CARD_MIN_VIDEO_S = 5.0, 10.0
MUSIC_LEVEL_DB, MUSIC_DUCK_DB = -22, 8
LOUDNESS_LUFS, TRUE_PEAK_DB = -14, -1.5


def _intro_word(language: Any) -> str:
    """The first chapter's name in the video's own language (it lands in the share/YouTube description): 'Introducción' for Spanish, never a fixed English 'Intro'."""
    from .. import assets
    return assets.labels(language or "en")["intro"]
_TAIL_WORDS = frozenset({"y", "e", "o", "de", "del", "la", "el", "los", "las", "un", "una", "en", "a", "que", "se", "su", "con", "por", "para", "al", "and", "or", "of", "the", "a", "an", "in", "to", "that", "with", "for"})
WISH_CLASSES = ("open", "specific", "as_is")
COLD_MIN_S, COLD_MAX_S, COLD_PAD_S, COLD_MIN_VIDEO_S = 3.0, 9.0, 0.12, 20.0   # R333: the cold open plays ONE sentence of 3 to 9 s first, in the person's own words


def cold_open_piece(ws: Sequence[speech.Word], sents: Sequence[Dict[str, Any]], duration: float) -> Optional[Dict[str, Any]]:
    """The best moment to show first, in SOURCE time: the sentence of 3 to 9 s (not the first one, no question) with the most signals (concept, number, list, process...), the earliest on a tie; whole words only.
    -> {src_start, src_end, sentence, signals} or None."""
    sg = {c["s"]: c for c in speech.candidates(ws, sents)}
    best = None
    for k, st in enumerate(sents):
        d = st["t1"] - st["t0"]
        if k == 0 or st["mark"] == "?" or not COLD_MIN_S <= d <= COLD_MAX_S or st["n_words"] < 5 or st["t0"] < 3.0:
            continue
        score = sg.get(st["i"], {}).get("score", 0)
        if best is None or score > best[0]:
            best = (score, st)
    if best is None:
        return None
    st = best[1]
    a = max(0.0, st["t0"] - COLD_PAD_S)
    b = min(duration, st["t1"] + COLD_PAD_S)
    prev_end = ws[st["a"] - 1][1] if st["a"] > 0 else 0.0
    nxt = ws[st["b"]][0] if st["b"] < len(ws) else duration
    return {"src_start": round(max(a, (prev_end + st["t0"]) / 2.0), 3), "src_end": round(min(b, (st["t1"] + nxt) / 2.0), 3), "sentence": st["i"], "signals": sg.get(st["i"], {}).get("signals", [])}


# ------------------------------------------------------------------------------------------------ the wish
def classify(wish: Any) -> Tuple[str, str]:
    """-> (class, why). `polish` wins; else a wish with only `illustrate: true` (the typed form of "make it better / add anything that helps") or nothing explicit is open; any explicit ask
    (captions, music, dub, trim, illustrate with another ask) makes it specific."""
    w = wish if isinstance(wish, dict) else {}
    p = w.get("polish")
    if p == "as_is":
        return "as_is", "polish_as_is"
    if p == "only":
        return "specific", "polish_only"
    if p == "open":
        return "open", "polish_open"
    explicit = [k for k in ("captions", "dub", "trim") if w.get(k)] + (["music"] if w.get("music") is True else [])   # False is a refusal (a constraint in either class), not an ask
    if w.get("illustrate") is True and not explicit:
        return "open", "illustrate_only"
    if not explicit and w.get("illustrate") is not False:
        return "open", "nothing_named"
    return "specific", "explicit:" + ",".join(explicit + (["illustrate"] if w.get("illustrate") is True else []))


# ------------------------------------------------------------------------------------------------ the spine (cuts) and time mapping
def spine_of(duration: float, cuts: Sequence[Tuple[float, float]]) -> List[Dict[str, Any]]:
    out, t, o = [], 0.0, 0.0
    for a, b in sorted(cuts):
        if a > t + 1e-6:
            out.append({"src_start": round(t, 3), "src_end": round(a, 3), "out_start": round(o, 3), "out_end": round(o + a - t, 3)})
            o += a - t
        t = max(t, b)
    if duration > t + 1e-6:
        out.append({"src_start": round(t, 3), "src_end": round(duration, 3), "out_start": round(o, 3), "out_end": round(o + duration - t, 3)})
    return out


def to_out(spine: Sequence[Dict[str, Any]], t: float) -> Optional[float]:
    for e in spine:
        if e["src_start"] - 1e-6 <= t <= e["src_end"] + 1e-6:
            return round(e["out_start"] + (t - e["src_start"]), 3)
    return None


def _pause_cuts(words: Sequence[speech.Word], duration: float, protected_gaps: Set[int]) -> List[Dict[str, Any]]:
    cuts: List[Dict[str, Any]] = []
    if words and words[0][0] > LEAD_KEEP_S + MIN_REMOVED_S:
        cuts.append({"a": 0.0, "b": round(words[0][0] - LEAD_KEEP_S, 3), "why": "leading_silence"})
    for k in range(len(words) - 1):
        gap = words[k + 1][0] - words[k][1]
        if gap >= PAUSE_CUT_MIN_S and k not in protected_gaps and gap - PAUSE_KEEP_S >= MIN_REMOVED_S:
            half = PAUSE_KEEP_S / 2
            cuts.append({"a": round(words[k][1] + half, 3), "b": round(words[k + 1][0] - half, 3), "why": "pause"})
    if words and duration - words[-1][1] > TAIL_KEEP_S + MIN_REMOVED_S:
        cuts.append({"a": round(words[-1][1] + TAIL_KEEP_S, 3), "b": round(duration, 3), "why": "trailing_silence"})
    budget = MAX_REMOVED_SHARE * duration
    kept: List[Dict[str, Any]] = []
    total = 0.0
    for c in sorted(cuts, key=lambda c: -(c["b"] - c["a"])):
        if total + (c["b"] - c["a"]) <= budget:
            kept.append(c)
            total += c["b"] - c["a"]
    return sorted(kept, key=lambda c: c["a"])


def _filler_cuts(words: Sequence[speech.Word]) -> List[int]:
    return [k for k, w in enumerate(words) if speech.norm(w[2]) in FILLERS]


# ------------------------------------------------------------------------------------------------ small text helpers
def _head(text: str, chars: int, max_words: Optional[int] = None) -> str:
    """The start of `text` that fits: whole words, preferably ending at a comma; first letter upper case."""
    t = " ".join(text.split()).rstrip(" ,;:-.…!?")
    ws = t.split()
    if max_words and len(ws) > max_words:
        t = " ".join(ws[:max_words])
    if len(t) > chars:
        cut = t[:chars]
        comma = cut.rfind(",")
        t = cut[:comma] if comma >= 20 else (cut.rsplit(" ", 1)[0] or cut)
        t = t.rstrip(" ,;:-")
    ws = t.split()
    while len(ws) > 2 and speech.norm(ws[-1]) in _TAIL_WORDS:
        ws.pop()
    t = " ".join(ws).rstrip(" ,;:-")
    return t[:1].upper() + t[1:] if t else ""


def hook_text(sents: Sequence[Dict[str, Any]], window_s: float = 20.0) -> str:
    """The first sentence of 4 or more words in the first seconds, the person's own words (a greeting is skipped); '' when there is none."""
    for s in sents:
        if s["t0"] > window_s:
            break
        if s["n_words"] >= 4 and s["mark"] != "?":
            return _head(s["text"], TITLE_CHARS)
    return ""


# ------------------------------------------------------------------------------------------------ the director
def direct(words: Any, wish: Any, source_info: Optional[Dict[str, Any]] = None, available_renderers: Optional[Sequence[str]] = None, *, ask: Optional[cw.Ask] = None,
           screen: Optional[Callable[[str], Any]] = None) -> Dict[str, Any]:
    """-> the EDL (see the module doc and docs/EDIT_DIRECTOR_R328.md for the format). Never raises on bad words or a bad wish: garbage gives fewer operations plus a `skipped` line, and an open wish still
    gets its visible baseline."""
    info = source_info if isinstance(source_info, dict) else {}
    w = wish if isinstance(wish, dict) else {}
    avail = set(RENDERERS_ON_MAIN if available_renderers is None else available_renderers)
    try:
        duration = max(0.0, float(info.get("duration") or 0.0))
    except (TypeError, ValueError):
        duration = 0.0
    ws = speech.clean_words(words, duration or None)
    if not duration and ws:
        duration = ws[-1][1]
    klass, why = classify(w)
    skills.load()
    ops: List[Dict[str, Any]] = []
    skipped: List[Dict[str, str]] = []

    def status(renderer: str) -> str:
        return "ready" if renderer in avail else "planned"

    def add(op: str, skill: str, renderer: str, t0: float, t1: float, reason: str, params: Optional[Dict[str, Any]] = None, usd: float = 0.0, **extra: Any) -> Dict[str, Any]:
        o = {"op": op, "skill": skill, "renderer": renderer, "status": status(renderer), "t0": round(t0, 2), "t1": round(t1, 2), "visible": op in VISIBLE, "audible": op in AUDIBLE, "reason": reason,
             "params": params or {}, "usd_p90": usd}
        o.update(extra)
        ops.append(o)
        return o

    def skip(skill: str, why_: str) -> None:
        skipped.append({"skill": skill, "why": why_})

    base: Dict[str, Any] = {"schema": SCHEMA, "wish": {"class": klass, "why": why, "typed": {k: w.get(k) for k in ("spine", "voice", "captions", "dub", "illustrate", "trim", "music", "polish", "cold_open") if w.get(k) is not None}},
                            "source": {"duration": round(duration, 2), "language": str(info.get("language") or ""), "w": info.get("w"), "h": info.get("h")}}
    if klass == "as_is":
        return {**base, "spine": spine_of(duration, []), "duration_out": round(duration, 2), "duration_total": round(duration, 2), "ops": [], "skipped": [], "pass_through": True, "pass_through_reason": "asked",
                "counts": _counts([]), "cutaways": {"source": "none", "why": "as_is", "dropped": [], "model": {"calls": 0, "est_usd": 0.0}}, "usd_p90": 0.0}

    open_ = klass == "open"
    only = set(w.get("only") or []) if w.get("polish") == "only" else None

    def wants(skill: str, explicit: bool = False) -> bool:
        if only is not None:
            return skill in only
        return open_ or explicit

    has_speech = bool(ws)
    spoken = str(info.get("language") or "").lower()[:2]
    sents = speech.sentences(ws) if has_speech else []

    # ---- pacing: the cut list (source time); everything after works on output time
    cuts: List[Dict[str, Any]] = []
    filler_idx: List[int] = []
    if wants("pacing", bool(isinstance(w.get("trim"), dict) and w["trim"].get("mode") == "clean")) and has_speech and duration > 0:
        prot_src = speech.protected(ws, sents, duration, info.get("reaction_moments") or ())
        gaps = {k for k in range(len(ws) - 1) if sents and any(s["b"] - 1 == k and s["mark"] in ("?", "!") for s in sents)}
        gaps |= {k for k in range(len(ws) - 1) if speech.overlaps(ws[k][1], ws[k + 1][0], [p for p in prot_src if p[2] in ("reaction", "held_pause")])}
        cuts = _pause_cuts(ws, duration, gaps)
        filler_idx = _filler_cuts(ws)
        for k in filler_idx:
            a, b = ws[k][0] - 0.03, ws[k][1] + 0.03
            if not any(c["a"] < b and c["b"] > a for c in cuts):
                cuts.append({"a": round(max(0.0, a), 3), "b": round(min(duration, b), 3), "why": "filler", "word": ws[k][2]})
        cuts.sort(key=lambda c: c["a"])
    elif wants("pacing") and not has_speech:
        skip("pacing", "no speech found")
    spine = spine_of(duration, [(c["a"], c["b"]) for c in cuts])
    out_dur = spine[-1]["out_end"] if spine else duration
    removed = round(duration - out_dur, 2)
    if cuts:
        n_f = sum(1 for c in cuts if c["why"] == "filler")
        add("pause_tighten", "pacing", "pause_cut", 0.0, out_dur, f"removes {removed} s of silence in {len(cuts) - n_f} places, never inside a word, keeping 0.4 s of every pause", {"cuts": cuts, "removed_s": removed, "keep_pause_s": PAUSE_KEEP_S})
        if n_f:
            add("filler_cut", "pacing", "pause_cut", 0.0, out_dur, f"{n_f} filler sounds (um, eh) cut as whole words; discourse markers are kept", {"count": n_f})

    # ---- the words and sentences on the OUTPUT timeline
    gone = {k for k in filler_idx if any(c.get("word") and abs(c["a"] + 0.03 - ws[k][0]) < 1e-3 for c in cuts)}
    wo: List[speech.Word] = []
    for k, x in enumerate(ws):
        if k in gone:
            continue
        a, b = to_out(spine, x[0]), to_out(spine, x[1])
        if a is not None and b is not None and b > a:
            wo.append([a, b, x[2], x[3]])
    so = speech.sentences(wo) if wo else []
    prot = speech.protected(wo, so, out_dur, info.get("reaction_moments") or ()) if wo else []

    # ---- captions
    want_cap = w.get("captions")
    cap_lang = (want_cap.get("language") if isinstance(want_cap, dict) else None) or "source"
    if w.get("captions") is False or (isinstance(want_cap, dict) and want_cap.get("language") is False):
        skip("captions", "refused")
    elif wants("captions", bool(want_cap)):
        lang = spoken if cap_lang == "source" else cap_lang
        if not wo:
            skip("captions", "no speech found")
        elif lang and lang not in CAPTION_LANGUAGES:
            skip("captions", f"language {lang} has no font in the renderer")
        else:
            add("captions", "captions", "captions", wo[0][0], wo[-1][1], "the spoken words as readable cues (two lines, reading speed) so the video works muted", {"language": lang or "source", "from": "speech" if lang == spoken or not lang else "translation",
                "builder": "engine/recording_plan.build_cues"})

    # ---- cutaways (the one model call lives here)
    cut_info: Dict[str, Any] = {"source": "none", "why": "not_wanted", "dropped": [], "model": {"calls": 0, "est_usd": 0.0}}
    chapters_anchor = speech.chapter_anchors(wo, so, out_dur, CHAPTER_MIN_S) if wo else []
    titles_from_model: Dict[int, str] = {}
    want_cut = (only is None and ((open_ and w.get("illustrate") is not False) or w.get("illustrate") is True)) or (only is not None and any(k in only for k in ("cutaway_picture", "cutaway_sketchboard", "callout_chart_timeline")))
    if want_cut and not wo:
        skip("cutaway", "no speech found: nothing to illustrate")
        cut_info.update(why="no_speech")
    elif want_cut:
        res = cw.choose(wo, so, out_dur, prot, spoken or "source", chapters_anchor, ask, screen, allowed=cw.ready_kinds(avail) or cw.KINDS)   # R339: only kinds whose renderer is ready are offered and accepted; with none ready the cutaways stay "planned" (said in the note as not available yet)
        cut_info = {k: res[k] for k in ("source", "why", "dropped", "model")}
        titles_from_model = res["chapter_titles"]
        sk_of = {"picture": "cutaway_picture", "board": "cutaway_sketchboard", "chart": "callout_chart_timeline", "timeline": "callout_chart_timeline"}
        for c in res["cutaways"]:
            add("cutaway", sk_of[c["kind"]], cw.RENDERER_OF[c["kind"]], c["t0"], c["t1"], f"sentence {c['s']} ({', '.join(c['signals']) or 'chosen by the model'}): shows it while the speaker keeps talking",
                {"kind": c["kind"], "scene": cw.SCENE_OF[c["kind"]], "subject": c["subject"], "sentence": c["s"], "keep_original_audio": True, "return_to_speaker": True}, cw.USD_P90[c["kind"]])
        if not res["cutaways"]:
            skip("cutaway", "no sentence passed the limits")

    # ---- title, hook (and lower third when a real name is given)
    titled = False
    if wants("titles_lower_thirds", False) or wants("hook"):
        text = str(w.get("title") or "")[:TITLE_CHARS] or hook_text(so)
        name = str(w.get("speaker_name") or "").strip()[:40]
        if out_dur < END_CARD_MIN_VIDEO_S:
            skip("title", "video too short")
        elif not text:
            skip("title", "no spoken sentence of 4 or more words in the first 20 s and no title given: nothing true to show")
        elif name:
            add("lower_third", "titles_lower_thirds", "lower_third", TITLE_START_S, TITLE_START_S + 4.5, "introduces the speaker with the topic line; the name was given, never guessed", {"name": name, "line": text, "animate_in_s": 0.4})
            titled = True
        else:
            add("title_overlay", "hook", "title_overlay", TITLE_START_S, TITLE_START_S + TITLE_S, "opens on the topic in the person's own words instead of a greeting or a logo", {"text": text, "position": "upper_third", "animate_in_s": 0.4})
            titled = True

    # ---- chapters
    if wants("chapters"):
        if out_dur < CHAPTER_MIN_VIDEO_S:
            skip("chapters", f"under {int(CHAPTER_MIN_VIDEO_S)} s")
        elif len(chapters_anchor) < CHAPTER_MIN_COUNT:
            skip("chapters", f"only {len(chapters_anchor)} topic change(s) 10 s or more apart; YouTube needs 3")
        else:
            marks = []
            for i, a in enumerate(chapters_anchor):
                title = titles_from_model.get(i) or (_intro_word(spoken) if i == 0 else _head(a["head"], 40, 6))
                marks.append({"t": a["t"], "title": title})
            add("chapter_markers", "chapters", "chapters", 0.0, out_dur, f"{len(marks)} chapters, first at 0:00, each 10 s or more, for the description and the progress bar", {"chapters": marks, "title_source": "model" if titles_from_model else "deterministic"})
            busy = [(o["t0"], o["t1"]) for o in ops if o["op"] in ("cutaway", "title_overlay", "lower_third")]
            for m in marks[1:]:
                if not any(m["t"] < b and m["t"] + CHAPTER_CARD_S > a for a, b in busy):
                    add("chapter_title", "chapters", "title_overlay", m["t"], m["t"] + CHAPTER_CARD_S, "names the new topic on screen", {"title": m["title"], "position": "upper_third"})
                    busy.append((m["t"], m["t"] + CHAPTER_CARD_S))

    # ---- picture and sound
    if wants("colour", bool(w.get("colour"))) and out_dur > 0:
        add("colour_correct", "colour", "colour", 0.0, out_dur, "corrects exposure, white balance and contrast conservatively; no creative grade", {"mode": "auto", "strength": "conservative", "grade": False})
    if (open_ and only is None) or (only is not None and "sound_cleanup" in only):
        add("loudness_normalize", "sound_cleanup", "loudness", 0.0, out_dur, "one constant gain to the YouTube reference loudness, peaks held", {"lufs": LOUDNESS_LUFS, "true_peak_db": TRUE_PEAK_DB})
        if info.get("has_audio", True):
            add("denoise", "sound_cleanup", "denoise", 0.0, out_dur, "light noise reduction, only if the noise floor is audible; the voice is never replaced", {"strength": "conservative"})
    music_ok = w.get("music") is not False and w.get("voice") != "narrator"
    if wants("music_bed", w.get("music") is True) and has_speech and music_ok and (w.get("music") is True or open_ or (only is not None)):
        add("music_bed", "music_bed", "music_bed", 0.0, out_dur, "a quiet bed under the voice, ducked by the recording, no swell on pauses", {"level_under_voice_db": MUSIC_LEVEL_DB, "duck_db": MUSIC_DUCK_DB, "key_on": "recording_voice", "fade_in_s": 1.5, "fade_out_s": 2.0})
    elif wants("music_bed") and not music_ok:
        skip("music_bed", "refused")

    # ---- end card (appended after the last word, never over speech)
    total = out_dur
    if wants("end_card") and out_dur >= END_CARD_MIN_VIDEO_S:
        add("end_card", "end_card", "closing_card", out_dur, out_dur + END_CARD_S, "one call to action after the last word, leaving the area for YouTube end-screen elements", {"cta": "subscribe_and_next", "appended": True, "duration_s": END_CARD_S})
        total = out_dur + END_CARD_S
    elif wants("end_card"):
        skip("end_card", "video too short")

    # ---- other things asked
    if isinstance(w.get("dub"), dict):
        add("dub", "dub", "dub", 0.0, out_dur, "a second-language voice was asked; the original stays, ducked", {"language": w["dub"].get("language")})
    tr = w.get("trim")
    if isinstance(tr, dict) and tr.get("mode") == "highlights":
        add("highlights", "pacing", "highlights", 0.0, out_dur, "a shorter cut of the best parts was asked", {"target_s": tr.get("target_s")})

    # ---- cold open (R333, owner decision: OFF unless the person asked; shown as a toggle in Create). It adds seconds, so it is made only when the finished video stays inside the started minutes quoted
    if w.get("cold_open") is True:
        piece = cold_open_piece(ws, sents, duration) if has_speech and duration > 0 else None
        if not has_speech:
            skip("cold_open", "no speech found")
        elif piece is None:
            skip("cold_open", "no sentence of 3 to 9 s with something worth showing first")
        elif out_dur < COLD_MIN_VIDEO_S:
            skip("cold_open", "video too short")
        else:
            plen = round(piece["src_end"] - piece["src_start"], 3)
            if int((out_dur + plen) // 60 + (1 if (out_dur + plen) % 60 > 1e-6 else 0)) > int(duration // 60 + (1 if duration % 60 > 1e-6 else 0)):
                skip("cold_open", "it would make the video longer than the minutes quoted")
            else:
                spine = [{"src_start": piece["src_start"], "src_end": piece["src_end"], "out_start": 0.0, "out_end": plen}] + [{**e, "out_start": round(e["out_start"] + plen, 3), "out_end": round(e["out_end"] + plen, 3)} for e in spine]
                for o in ops:
                    if o["t0"] > 0.0:
                        o["t0"] = round(o["t0"] + plen, 2)
                    o["t1"] = round(o["t1"] + plen, 2)
                    if o["op"] == "chapter_markers":
                        for m in o["params"]["chapters"]:
                            if m["t"] > 0:
                                m["t"] = round(m["t"] + plen, 2)
                out_dur = round(out_dur + plen, 3)
                total = round(total + plen, 3)
                add("cold_open", "hook", "cold_open", 0.0, plen, "the best sentence first, then the video from the start (asked for)", {"src_start": piece["src_start"], "src_end": piece["src_end"], "sentence": piece["sentence"], "signals": piece["signals"], "seconds": plen})

    # ---- the no-op guard
    guard: List[str] = []
    if open_:
        need = MIN_VISIBLE if (has_speech or w.get("title") or info.get("title_hint")) else MIN_VISIBLE_NO_SPEECH
        for op, skill, renderer, t0, t1, reason, params in (
                ("colour_correct", "colour", "colour", 0.0, out_dur, "guard: an open wish must change something visible: conservative colour correction", {"mode": "auto", "strength": "conservative", "grade": False}),
                ("end_card", "end_card", "closing_card", out_dur, out_dur + END_CARD_S, "guard: a call to action after the last word", {"cta": "subscribe_and_next", "appended": True, "duration_s": END_CARD_S})):
            if sum(1 for o in ops if o["visible"]) >= need:
                break
            if not any(o["op"] == op for o in ops) and not (op == "end_card" and out_dur < 5):
                add(op, skill, renderer, t0, t1, reason, params)
                guard.append(op)
                if op == "end_card":
                    total = out_dur + END_CARD_S

    ops.sort(key=lambda o: (o["t0"], 0 if o["op"] in ("pause_tighten", "filler_cut") else 1))
    for i, o in enumerate(ops, 1):
        o["id"] = f"op{i}"
    usd = round(sum(o["usd_p90"] for o in ops) + cut_info["model"]["est_usd"], 4)
    return {**base, "spine": spine, "duration_out": round(out_dur, 2), "duration_total": round(total, 2), "ops": ops, "skipped": skipped, "pass_through": not any(o["visible"] for o in ops), "pass_through_reason": "" if any(o["visible"] for o in ops) else "nothing_visible",
            "counts": _counts(ops), "cutaways": cut_info, "guard_added": guard, "usd_p90": usd}


def _counts(ops: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    vis = [o for o in ops if o["visible"]]
    return {"ops": len(ops), "visible": len(vis), "visible_ready": sum(1 for o in vis if o["status"] == "ready"), "visible_planned": sum(1 for o in vis if o["status"] != "ready"), "audible": sum(1 for o in ops if o["audible"]),
            "cutaways": sum(1 for o in ops if o["op"] == "cutaway")}


def validate(edl: Any, duration: Optional[float] = None) -> List[str]:
    """The EDL's own invariants (a test runs them on every case): ids unique, times in range, cutaway limits, no cut inside a word is checked by the caller with the words."""
    errs: List[str] = []
    if not isinstance(edl, dict) or edl.get("schema") != SCHEMA:
        return ["schema"]
    total = float(edl.get("duration_total") or 0)
    seen = set()
    cut_ops = []
    for o in edl.get("ops", []):
        if o["id"] in seen:
            errs.append("duplicate id " + o["id"])
        seen.add(o["id"])
        if not (0 <= o["t0"] <= o["t1"] <= total + 1e-6):
            errs.append(f"{o['id']} time out of range")
        if o["status"] not in ("ready", "planned"):
            errs.append(f"{o['id']} status")
        if not o.get("reason"):
            errs.append(f"{o['id']} no reason")
        if o["op"] == "cutaway":
            cut_ops.append(o)
            if not o["params"].get("keep_original_audio"):
                errs.append(f"{o['id']} mutes the voice")
    out_dur = float(edl.get("duration_out") or 0)
    lim = cw.limits_for(out_dur)
    if len(cut_ops) > lim["max_count"]:
        errs.append("too many cutaways")
    for a, b in zip(cut_ops, cut_ops[1:]):
        if b["t0"] - a["t0"] < cw.MIN_START_GAP_S - 1e-6:
            errs.append("cutaways closer than 20 s")
    for o in cut_ops:
        k = o["params"]["kind"]
        if o["t0"] < cw.FIRST_ALLOWED_S - 1e-6 or o["t1"] > out_dur - lim["end_zone_s"] + 1e-6:
            errs.append(f"{o['id']} in a banned zone")
        if not cw.MIN_S[k] - 1e-6 <= o["t1"] - o["t0"] <= cw.MAX_S[k] + 1e-6:
            errs.append(f"{o['id']} length")
    if cut_ops and sum(o["t1"] - o["t0"] for o in cut_ops) > cw.MAX_SHARE * out_dur + 1e-6:
        errs.append("cutaway share")
    return errs
