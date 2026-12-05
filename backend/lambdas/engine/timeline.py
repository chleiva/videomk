"""Plan + measured audio durations -> timeline. Scene length comes from the narration, never from a guess."""
import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence

from common import ai_knobs

from . import cartoon_hero
from . import cartoon_layout
from . import sketchboard_layout
from . import length as length_mod
from . import own_media
from . import plan_langs
from . import scene_i18n
from . import sync as sync_mod
from . import watermark_spec
from .align import estimate_words
from . import card_style
from .theme import sketch_style_of_plan
from .scenes import ELEMENTS, SCENES


def _stage_background(plan: Dict[str, Any]) -> Dict[str, Any]:
    from . import stage_backdrop   # R485

    return stage_backdrop.timeline_entry(plan)

LEAD = 0.40     # silence before the first word of a beat
TAIL = 0.55     # breathing room after the last word
MIN_SCENE = 2.8
END_HOLD = 1.4  # extra on the final scene for the outro fade
GOP_SECONDS = 2
RENDER_VERSION = "6"  # bump (6: the hero stage pass 2, the group centred and the guides fitted, a media scene inherits the world R274; 5: the cartoon hero stage R274 and its receded world; 4: headline motion R190, sub-pixel headline text, eased outro fade) when scene/renderer code changes: invalidates every cached segment
CARTOON_V2_VERSION = "3"  # R306: the render version of cartoon layout + motion v2 (knob `cartoon_layout`); part of a chunk hash ONLY in a v2 timeline. Bump when v2 pixels change
MIN_TAIL_CHUNK_S = 8.0


MAX_SPOKEN_STRETCH = 1.6   # most seconds a spoken scene may be held longer to reach the length asked
MAX_END_FREEZE = 2.5       # the last scene is never held longer than this on top of its share to reach the length: more is spread over every spoken scene
MIN_VIDEO_MARGIN = 1.0     # aim this far past the asked length so rounding can never leave it short
CAPTION_CLEAR = "cap_clear"   # R500 (2): the scene key that clears its caption CLEAR_AFTER_S after its last word (engine/scenes/captions.py); written on the last spoken scene only
SHORT_VIDEO_MARGIN = 0.4   # under a minute (15, 30, 45 s) a whole second would be 7 percent of the video


def stretch_to(durs: List[float], silent: List[bool], min_seconds: float, max_hold: float = 8.0) -> List[float]:
    """A video must never be shorter than the length asked for (it may run over by a few seconds). Shortfall is spread as a longer hold at the END of scenes
    (so nothing already anchored to a word moves): first a little on every spoken scene, then longer pauses, then what is left on the last scene when it
    is a moment (MAX_END_FREEZE), else evenly over the spoken scenes again. It was always all put on the last scene: a script 11 s short froze the last
    picture and caption for 8 to 11 s with music only (the first French and Portuguese videos). The director lengthens such a script before it gets here
    (length.extend_script); this is what remains when it could not."""
    out = list(durs)
    short = min_seconds + (SHORT_VIDEO_MARGIN if min_seconds < 60 else MIN_VIDEO_MARGIN) - sum(out)
    if short <= 0:
        return out
    spoken = [i for i, s in enumerate(silent) if not s]
    if spoken:
        each = min(MAX_SPOKEN_STRETCH, short / len(spoken))
        for i in spoken:
            out[i] += each
        short -= each * len(spoken)
    for i, s in enumerate(silent):
        if short <= 0:
            break
        if s:
            add = min(short, max(0.0, max_hold - out[i]))
            out[i] += add
            short -= add
    if short > 0:
        if short <= MAX_END_FREEZE or not spoken:
            out[-1] += short
        else:
            for i in spoken:
                out[i] += short / len(spoken)
    return out


def shortest(plan: Dict[str, Any], speech: Sequence[float], fit_seconds: float) -> tuple:
    """(the length of the video with the silences around every spoken beat at their floors, the length the fit works towards). `speech`: the measured speech
    of each beat in seconds (a pause beat: how long it is held). The same arithmetic as `build_timeline`: the intro, the outro and the closing card count.
    A video whose first number is past the window above the second cannot be saved by shorter silences (length.overrun): sentences must come out."""
    intro = max(0.0, min(6.0, float(plan.get("intro_s") or 0.0)))
    outro = max(END_HOLD, min(8.0, float(plan.get("outro_s") or END_HOLD)))
    beats = plan.get("beats") or []
    total = 0.0
    for i, beat in enumerate(beats):
        sp = float(speech[i])
        total += max(MIN_SCENE, sp) if beat.get("silent") else max(MIN_SCENE, length_mod.LEAD_FLOOR + sp + length_mod.TAIL_FLOOR)
    if beats and not beats[0].get("silent"):
        total += intro
    return total + outro, (max(1.0, float(fit_seconds)) if fit_seconds else 0.0)   # the watermark and its closing card are added after all this (engine/final_stage.py): they never change the length fit


def end_card_timeline(timeline: Dict[str, Any]) -> Dict[str, Any]:
    """A one-scene timeline of the closing 'Made with VideoMK' card (silent, the video's own theme, shape and language), rendered by the final stage (engine/final_stage.py) and
    appended after the finished video: it is never part of the video's own timeline, scene times, length fit, audio or segment cache keys."""
    from . import language as lang_mod

    props = {"title": lang_mod.made_with(timeline.get("language")), "subtitle": "videomk.com"}
    d = watermark_spec.END_CARD_S
    sc = {"id": "endcard", "type": "title", "start": 0.0, "duration": d, "props": props, "words": [], "audio_key": None, "silent": True,
          "narration_offset": 0.0, "cues": [round(c, 3) for c in SCENES["title"][1](props, d)[:8]], "transition": "none"}
    return {"fps": timeline["fps"], "width": timeline["width"], "height": timeline["height"], "theme": timeline.get("theme", "midnight"), "captions": False,
            "language": timeline.get("language", "en"), "scenes": [sc], "lead": None, "outro": True, "duration": d,
            **({"sketch_style": timeline["sketch_style"]} if timeline.get("brand") and timeline.get("sketch_style") else {}),   # brand kit: the branded card wears the video's own theme (written only for a branded video)
            **({"brand": timeline["brand"]} if timeline.get("brand") else {}),   # docs/BRAND_KIT.md: the card of a branded video is drawn in the brand's colours and face (engine/final_stage.py draws the logo and the line)
            **({"frame": timeline["frame"]} if timeline.get("frame") else {})}


def plan_brand(plan: Dict[str, Any], scenes: List[Dict[str, Any]]) -> Any:
    """The timeline's `brand` entry (docs/BRAND_KIT.md), or None: a plan without a brand writes nothing anywhere (and never imports the brand module). The font is settled
    here against the words the video draws; the notes say what was adjusted so the video can be read (a colour moved for contrast, a face without a needed glyph)."""
    if not isinstance(plan.get("brand"), dict):
        return None
    from . import brand as brand_mod
    from .theme import theme_for

    rec = brand_mod.of_plan(plan, brand_mod.scene_strings(scenes, str(plan.get("title") or "")))
    if rec is None:
        return None
    if plan.get("kind") != "recording":   # (a recording-led video takes only the closing card from the brand)
        _theme, notes = brand_mod.themed(theme_for(plan.get("theme", "midnight"), sketch_style_of_plan(plan)), rec)
        if notes:
            rec["notes"] = [*rec.get("notes", []), *notes]
    return rec


def with_made_with(wm: Any, language: Any) -> Any:
    """R556 (docs/WATERMARK_MADE_WITH_R556.md): with the knob `watermark_made_with_on` the VideoMK watermark says 'Made with' over 'VideoMK', in the video's language. The lockup gets the small line
    over its word; the icon-only mark (style 'mark', which nobody could tell what it was: owner 5 Dec, a 9:16 LinkedIn video) becomes the same lockup, in the corner and margins it had. Knob off, any other mode
    (none, custom), or a spec that already has the line: `wm` as it is, so the output is exactly today's."""
    if not isinstance(wm, dict) or wm.get("mode") != "videomk" or wm.get("made_with") or not ai_knobs.on("watermark_made_with_on"):
        return wm
    from . import language as lang_mod

    return {**wm, "style": "lockup", "made_with": lang_mod.made_with_line(language)}


def plan_watermark(plan: Dict[str, Any], scenes: List[Dict[str, Any]], total: float, split_geo: Any = None) -> Any:
    """The timeline's `watermark` entry: the plan's option copied through (docs/WATERMARK.md): none/absent = nothing added anywhere (None). A mark that comes and goes gets its
    appearances fixed here, once, for the whole video (the content only: the closing card is appended after it by the final stage). Also the entry of a recording-led timeline
    (engine/recording_render.py), which has no beats but is watermarked like every other video."""
    wm = watermark_spec.parse(plan.get("watermark"), strict=False)
    if wm and wm["mode"] == "none":
        wm = None
    wm = with_made_with(wm, plan.get("language"))
    if wm and wm.get("mode") == "videomk" and wm.get("presence") == "moments":
        wm = {**wm, "windows": watermark_spec.moments(scenes, total, 0.0)}
    if wm and split_geo:   # R512 (5, docs/QA_DEFECTS7_R512.md): a split recording's mark keeps clear of the person's panel, its caption chip and the headline (QA R510: bottom right sat over the person with the panel on the right)
        zones = watermark_spec.split_zones(split_geo)
        if zones:
            wm = {**wm, "zones": zones}
    return wm


def build_timeline(
    plan: Dict[str, Any],
    beat_info: Sequence[Dict[str, Any]],
    *,
    video_id: str,
    fps: int = 30,
    width: int = 1920,
    height: int = 1080,
    min_seconds: float = 0.0,
    fit_seconds: float = 0.0,
    media_missing: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """beat_info[i] = {'duration': speech seconds, 'asset': optional key for image scenes}.
    `min_seconds`: the video is never shorter than this (scenes are held longer). `fit_seconds`: the length asked for; when the measured narration would run
    more than a few percent past it, the silences around every spoken beat are shortened (engine/length.py). Without `fit_seconds` the silences are the ones
    stored in the plan (`pace`, written by the first render) or the normal ones.
    `media_missing`: asset keys the caller found absent from storage (R424: only read when the knob `media_invariant_on` is on)."""
    orig_plan, media_rec = plan, None
    dedupe_rec = None
    meaning_rec: Dict[str, Any] = {}   # R492: what the meaning checks did (a repeat of one thing, a gallery cut to its labelled shots, a spare that was not shown); written only when something happened
    maps_rec: List[Dict[str, Any]] = []   # R492 (4): what was done to a route map (a stop put back or dropped, legs drawn by sea, a caption corrected)
    if ai_knobs.on("sourcing_v2_on") and plan.get("kind") != "recording":   # R451 (N1, docs/QA_DEFECTS3_R451.md): one sharp use per picture FILE in the video (the crew portrait was the opening picture and all three shots of the gallery); a beat that loses its copy is then a picture that was not found, like any other
        from . import qa_defects_r451

        beat_info, dedupe_rec = qa_defects_r451.dedupe_infos(plan, beat_info)
        try:   # R492 (2, 3; docs/QA_DEFECTS6_R492.md): one sharp use per THING too (the Colosseum twice, as two different files), and a gallery that lost shots its narration names is never an unlabelled pair
            from . import qa_defects_r492 as q92

            beat_info, things_rec = q92.dedupe_things(plan, beat_info)
            from . import qa_defects_r512 as q512   # R512 (1, 3, 4; docs/QA_DEFECTS7_R512.md): a gallery shot whose record does not name what it stands for, or shows a later era, goes (then the short-gallery rule); a vessel of an ancient beat with no era in its record is an illustration

            beat_info, shots_rec = q512.check_shots(plan, beat_info)
            beat_info, short_rec = q92.short_galleries(plan, beat_info, qa_defects_r451.notice(str(plan.get("language") or "en")[:2].lower(), ai_knobs.on("scene_i18n_on")))
            meaning_rec = {**({"repeats": things_rec["at"]} if things_rec.get("dropped") else {}), **shots_rec, **short_rec}
        except Exception:   # noqa: BLE001 - a check never loses the timeline
            import logging

            logging.exception("R492 media checks failed")
    invariant = ai_knobs.on("media_invariant_on")   # R424 (docs/MEDIA_INVARIANT_R424.md): a picture scene never becomes a bare text card; with the knob off none of this runs and the timeline is what it always was
    if invariant:
        from . import media_contract

        got = media_contract.enforce(plan, beat_info, missing=media_missing or ())   # lists every picture scene without verified media and repairs it; raises MediaContractViolation if one cannot be
        plan, beat_info, media_rec = got["plan"], got["infos"], got["record"]
    intro = max(0.0, min(6.0, float(plan.get("intro_s") or 0.0)))                    # music and pictures before the first word
    outro = max(END_HOLD, min(8.0, float(plan.get("outro_s") or END_HOLD)))          # music alone after the last word

    def lengths(ld: float, tl: float) -> List[float]:
        out = []
        for i, beat in enumerate(plan["beats"]):
            speech, silent = float(beat_info[i]["duration"]), bool(beat.get("silent"))
            out.append(max(MIN_SCENE, speech) if silent else max(MIN_SCENE, ld + speech + tl))
        out[0] += intro if not plan["beats"][0].get("silent") else 0.0
        out[-1] += outro
        return out

    if fit_seconds:   # a first render: the pace is worked out from the measured audio
        LEAD_S, TAIL_S = length_mod.tighten(sum(1 for b in plan["beats"] if not b.get("silent")), sum(lengths(LEAD, TAIL)), fit_seconds, LEAD, TAIL)
    else:             # an edit keeps the pace its video was made with
        LEAD_S, TAIL_S = length_mod.clean_pace(plan.get("pace"), LEAD, TAIL)
    base = lengths(LEAD_S, TAIL_S)
    durs = stretch_to(base, [bool(b.get("silent")) for b in plan["beats"]], min_seconds) if min_seconds else base
    scenes: List[Dict[str, Any]] = []
    sync_items = sync_anchored = 0
    t = 0.0
    chapters: List[Dict[str, Any]] = []
    for i, beat in enumerate(plan["beats"]):
        info = beat_info[i]
        speech = float(info["duration"])
        silent = bool(beat.get("silent"))
        lead = LEAD_S + (intro if i == 0 and not silent else 0.0)   # the first beat starts speaking after the intro
        dur = durs[i]   # the narration's length (+ lead and tail), a silent beat exactly as long as it is held, stretched at the end if the video would be shorter than asked
        stype = beat["scene"]["type"]
        props = dict(beat["scene"]["props"])
        el = ELEMENTS.get(stype)
        if el is not None:   # an element: merge what its prepare step fetched, or show its fallback when that failed
            if info.get("element_failed"):
                stype, props = el.fallback(props) if el.fallback else ("title", {"title": str(props.get("title") or props.get("heading") or props.get("label") or beat.get("narration", ""))[:60], "subtitle": ""})
            elif isinstance(info.get("element"), dict):
                props = {**props, **info["element"]}
                if stype == "map" and props.get("v2") is True and ai_knobs.on("maps_v2_on"):   # R492 (4): a sea route is drawn by sea, a dropped stop the gazetteer knows comes back, the caption names only what is drawn
                    try:
                        from . import qa_defects_r492 as q92

                        props, map_note = q92.map_fix(props, beat, orig_plan)
                        if map_note:
                            maps_rec.append({"id": str(beat.get("id") or f"s{i + 1}"), **map_note})
                    except Exception:   # noqa: BLE001 - never loses the map
                        import logging

                        logging.exception("R492 map fix failed")
        if stype == "gallery":
            shots = [g for g in (info.get("gallery") or []) if g.get("asset")]
            if len(shots) >= 2:
                queries = [g.get("query") for g in shots]
                if not all(queries):
                    queries = list(props.get("image_queries") or [])[: len(shots)]
                props = {"assets": [g["asset"] for g in shots], "credits": [g.get("credit") or "" for g in shots], "alt": props.get("alt", ""), "image_queries": queries, **({"word": props["word"]} if props.get("word") else {}), **({"user": True} if props.get("photos") else {}),
                         **({"pic_kinds": [g.get("pic_kind") or "" for g in shots]} if ai_knobs.on("sourcing_v2_on") and any(g.get("pic_kind") for g in shots) else {}),   # R449: which shots only illustrate (the notice, never a backdrop)
                         **({"labels": [{"a": str(g.get("label") or ""), **({"b": str(g["note"])} if g.get("note") else {})} for g in shots]} if info.get("short") and all(g.get("label") for g in shots) else {})}   # R492 (3): a gallery that lost shots names what each shot it still has shows
            elif len(shots) == 1:  # only one photograph could be found: a plain image scene (the image branch below attaches the asset and credit)
                info = {**info, "asset": shots[0]["asset"], "credit": shots[0].get("credit") or None, **({"pic_kind": shots[0]["pic_kind"]} if ai_knobs.on("sourcing_v2_on") and shots[0].get("pic_kind") else {})}
                stype, props = "image", {"alt": props.get("alt", ""), "ken_burns": "in", **({"photo": shots[0]["photo"]} if shots[0].get("photo") else {})}
                if info.get("short") and shots[0].get("label"):   # R492 (3): the one shot that is left of a gallery that lost the others is named by its own label (and checked against its own record like any picture), not by the gallery's
                    props["alt"] = str(shots[0]["label"])
                    info = {**info, **({"pic_meta": str((shots[0].get("ledger") or {}).get("title"))[:120]} if (shots[0].get("ledger") or {}).get("title") else {})}
            else:
                stype, props = "title", {"title": props.get("alt") or (props.get("image_queries") or [""])[0], "subtitle": ""}
        if stype == "clip":
            if info.get("clip_asset"):
                props = {"asset": info["clip_asset"], "alt": props.get("alt", ""), **({"word": props["word"]} if props.get("word") else {}), **({"credit": info["credit"]} if info.get("credit") else {}),
                         **({"pic_kind": "illustrative"} if props.get("pic_kind") == "illustrative" else {})}   # R521: generic footage of a web video with pictures On keeps its illustrative notice (absent: as before)
                if info.get("user_clip"):   # the person's own clip: how it is placed (fill / fit / card) and its own sound, when they chose it (docs/VIDEO_UPLOAD_2026-11-28.md)
                    uc = info["user_clip"]
                    fx = own_media.clip_fx(beat["scene"]["props"])   # a still frame, a start second, backwards or repeated: the clip's own sound would not match the picture, so it is left out
                    props = {**props, "fit": uc.get("fit") or "fill", **({"clip_audio": uc["audio_key"]} if uc.get("audio_key") and not fx else {}), "user_clip": True, **fx}
            elif info.get("asset"):  # no footage found: a still photo of the same subject keeps the beat visual
                stype, props = "image", {"asset": info["asset"], "alt": props.get("alt", ""), "ken_burns": "in", **({"credit": info["credit"]} if info.get("credit") else {})}
            else:
                stype, props = "title", {"title": props.get("alt") or props.get("clip_query", ""), "subtitle": ""}
        if stype == "image":
            if info.get("asset"):
                props["asset"] = info["asset"]
                if info.get("credit"):
                    props["credit"] = info["credit"]
                if info.get("pic_kind"):   # R430: an illustration, a diagram, a map or a drawing: never a backdrop under another scene (engine/backdrop_plan.py)
                    props["pic_kind"] = info["pic_kind"]
                if info.get("illustration"):   # R521: a generated picture of our catalog: the "Illustration" notice (engine/style_plan.py)
                    props["illustration"] = True
                if info.get("pic_meta"):   # R440 (D7): what the picture says about itself, for the label of its lower third (engine/style_plan.py)
                    props["pic_meta"] = info["pic_meta"]
                if info.get("pic_caption"):   # R451 (N5): the file's own caption (a "liftoff" label on a rollout photograph is corrected from it)
                    props["pic_caption"] = info["pic_caption"]
                if props.get("word") and not props.get("photo") and ai_knobs.on("sourcing_v2_on"):   # R451 (N3): a big number over a picture of people sits in the lower band, never across the faces (words only: no face is looked for)
                    from . import qa_defects_r451

                    if qa_defects_r451.people_picture(info.get("pic_meta"), info.get("pic_caption"), props.get("alt"), props.get("image_query")):
                        props["word_at"] = "low"
            else:  # scout found nothing usable: degrade to a clean title card instead of a hole
                stype, props = "title", {"title": props.get("alt") or props.get("image_query", ""), "subtitle": ""}
        if stype in ("image", "clip", "gallery") and beat["scene"]["props"].get("locator"):   # R425 (maps v2): the locator inset of a picture scene survives the rebuilds above (absent: nothing is added)
            props["locator"] = beat["scene"]["props"]["locator"]
        # words: measured from the audio when we have them (engine/align.py), else the proportional estimate; both in scene time (after the lead-in)
        if silent:
            words = []
        elif info.get("words"):
            words = [[w, round(lead + float(s), 3), round(lead + float(e), 3)] for w, s, e in info["words"]]
        else:
            words = [list(w) for w in estimate_words(beat["narration"], speech, lead=lead)]
        found = sync_mod.apply(stype, props, words, dur)   # anchor reveals to the words that name them (props.cues / props.cuts)
        if stype == "gallery" and info.get("short") and props.get("labels"):   # R492 (3): each shot that is left starts at the place the narration gives it in the planned list
            try:
                from . import qa_defects_r492 as q92

                q92.recut(props, info["short"], words, dur)
            except Exception:   # noqa: BLE001 - the cuts sync wrote stay
                pass
        if found:
            sync_items += found["items"]
            sync_anchored += found["anchored"]
        # reveal cues, as seconds from scene start, for sfx; scenes without cues get none
        cues = SCENES[stype][1](props, dur)
        scenes.append(
            {
                "id": beat.get("id") or f"s{i + 1}",
                "type": stype,
                "start": round(t, 4),
                "duration": round(dur, 4),
                "props": props,
                "words": words,
                "audio_key": info.get("audio_key"),
                **({"silent": True} if silent else {}),
                **({"voiceless": True} if info.get("voiceless") and not silent else {}),   # slice 8: no narration: the words are on screen (captions) and nothing is spoken
                "narration_offset": lead,
                "cues": [round(c, 3) for c in cues[:8]],
                "transition": "fade",
                **({"sfx": beat["sfx"]} if beat.get("sfx") else {}),
                **plan_langs.scene_extras(plan, beat),   # {} unless the plan has characters speaking different languages
            }
        )
        if beat.get("chapter"):
            chapters.append({"start": round(t, 3), "title": beat["chapter"]})
        t += dur
    if invariant:   # R424: the assertion behind the check: nothing that needs a picture leaves here as a bare card, a placeholder, or the alt text of a picture
        media_contract.mark_fallback_titles(scenes, orig_plan)   # a fallback title card (a map that could not be placed, a collage without photos, ...) is marked to carry a real backdrop
        bad = media_contract.check_scenes(scenes, orig_plan)
        if bad:
            raise media_contract.MediaContractViolation(bad)
    repair_rec = None
    if ai_knobs.on("sourcing_v2_on") and orig_plan.get("kind") != "recording":   # R449 (E3): a stretch of more than 10 s with no picture is repaired from the nearest picture of the video (a title scene whose own picture was lost becomes a picture scene); only the real-look video with the paper board
        from . import backdrop_plan as _bp
        from . import qa_defects_r449

        if _bp.applies(orig_plan):
            repair_rec = qa_defects_r449.repair_pacing(scenes, orig_plan)
            for sc in scenes:
                if str(sc.get("id")) in repair_rec["converted"]:
                    sc["cues"] = [round(c, 3) for c in SCENES[sc["type"]][1](sc["props"], sc["duration"])[:8]]
            from . import qa_defects_r487

            net = qa_defects_r487.no_repeat(scenes, orig_plan)   # R487 (2): the last net: no found picture is sharp in two scenes, whatever repaired it (a picture chosen by hand stays)
            for sc in scenes:
                if str(sc.get("id")) in net["retyped"]:
                    sc["cues"] = [round(c, 3) for c in SCENES[sc["type"]][1](sc["props"], sc["duration"])[:8]]
            if net["retyped"]:
                repair_rec = {**repair_rec, "no_repeat": net["retyped"]}
    media_backdrops = None
    if orig_plan.get("stage_background"):   # R485: a video without characters shows the creator's Background behind its text scenes (engine/stage_backdrop.py); before the automatic backdrops, which skip a scene that has one
        from . import stage_backdrop
        stage_backdrop.assign_text(scenes, orig_plan)
    if invariant or ai_knobs.on("text_backdrops_on"):   # R424 S3: a real backdrop under the scenes that fell back (always, with the invariant) and under every title-like scene (knob `text_backdrops_on`); chosen here, drawn by engine/backdrop.py
        from . import backdrop_plan

        bd_fits = None
        if ai_knobs.on("sourcing_v2_on") and orig_plan.get("kind") != "recording":   # R492 (1): the floor of a spare holds for a blurred backdrop too
            try:
                from . import qa_defects_r492 as q92

                bd_fits = q92.backdrop_fits(scenes, orig_plan)
            except Exception:   # noqa: BLE001 - the backdrops of before
                bd_fits = None
        media_backdrops = backdrop_plan.assign(scenes, orig_plan, all_text=ai_knobs.on("text_backdrops_on"), loops=_dark_loops() if ai_knobs.on("text_backdrops_on") or invariant else None, spread=ai_knobs.on("sourcing_v2_on"), **({"fits": bd_fits} if bd_fits else {}))   # R430: with the R427 knob a picture is not reused as a backdrop again and again
    pacing_rec = None
    if ai_knobs.on("sourcing_v2_on") and orig_plan.get("kind") != "recording":
        from . import qa_defects_r440

        pacing_rec = qa_defects_r440.pacing(scenes)
        if repair_rec and repair_rec["converted"]:   # R449: what was repaired (the scenes, the longest stretch before and after)
            pacing_rec = {**pacing_rec, "repaired": repair_rec["converted"], "before_s": repair_rec["before"]}
        if repair_rec and repair_rec.get("no_repeat"):
            pacing_rec = {**pacing_rec, "no_repeat": repair_rec["no_repeat"]}
        if repair_rec and repair_rec.get("spare_refused"):   # R492 (1, 2): the spares that were not shown (no shared meaning, another region or period, a second picture of one thing)
            meaning_rec = {**meaning_rec, "spares_refused": repair_rec["spare_refused"][:8]}
    style_rec = None
    if plan.get("visual_style") in ("editorial", "documentary", "social"):   # R426 (docs/STYLE_ROW_R426.md): the overlay vocabulary of the video's visual style (lower thirds, chapter headers, kickers, glass panels, title layouts), chosen here from what the planner wrote; the plan carries the style only where the knob `visual_style_on` was on when it was made
        from . import style_plan

        style_rec = style_plan.assign(scenes, orig_plan)
    i18n_rec = None
    if ai_knobs.on("scene_i18n_on") and orig_plan.get("kind") != "recording":   # R447 (docs/SCENE_I18N_R447.md): a definition's footer says what it is (an example only when it is one), and the scenes draw their own words in the video's language; knob off: nothing here runs
        i18n_rec = scene_i18n.assign(scenes, orig_plan)
    flow_rec = None
    if ai_knobs.on("flow_v2_on"):   # R431 (docs/FLOW_V2_R431.md): every diagram scene of a chain, star or loop is drawn as a journey, ribbon, staircase, hub or loop, story cards or glass chips (engine/flow_plan.py marks them, engine/scenes/flow_v2.py draws); knob off: nothing here runs
        from . import flow_plan

        flow_rec = flow_plan.assign(scenes, orig_plan, loops=_dark_loops(), spread=ai_knobs.on("sourcing_v2_on"))
    d3_rec = None
    if ai_knobs.on("diagram_v3_on") and orig_plan.get("kind") != "recording":   # R541 (docs/DIAGRAM_V3_R541.md): a diagram must earn its arrow (a list, a stack, dates, places or a pair becomes the right scene), then every diagram, versus, icon row and list is drawn as diagram v3 on a "photo2" backdrop (engine/diagram_v3_plan.py marks them, engine/scenes/diagram_v3.py draws); knob off: nothing here runs
        from . import diagram_v3_plan

        d3_rec = diagram_v3_plan.assign(scenes, orig_plan, loops=_dark_loops(), spread=ai_knobs.on("sourcing_v2_on"))
    numbers_rec = None
    if ai_knobs.on("number_localise_on"):   # R537 (docs/LANGUAGES.md "Numbers on screen"): every number in drawn free text in the video's language format ('1.2 km³' -> '1,2 km³' in German), after every repair above; knob off: nothing here runs
        from . import number_localise

        numbers_rec = number_localise.assign(scenes, plan.get("language"))
    dyn_grid = None
    if plan.get("motion_style") == "dynamic" and not plan.get("reduced_motion"):   # R341 (dynamic motion style): the beat grid, and the cuts between silent scenes snapped onto it (video length unchanged)
        from . import dynamic_kit

        dyn_grid = dynamic_kit.grid_of_plan(plan)
        dynamic_kit.snap_boundaries(scenes, dyn_grid)
    wm = plan_watermark(plan, scenes, t)
    brand_rec = plan_brand(orig_plan, scenes)   # docs/BRAND_KIT.md: None for a video without a brand
    if brand_rec is None:   # a warm function may have drawn the last video's cover in a brand face: this video's text is measured and drawn in Inter again
        from . import canvas as canvas_mod

        canvas_mod.set_bold_face(None)
    from . import canvas as _canvas_face   # Korean and Japanese: the words are measured in the Noto face they will be drawn in (Inter for every other language, as always)
    _canvas_face.set_script_face(plan.get("language"))
    cjk_font_note = None
    if _canvas_face.script_language(plan.get("language")):   # docs/BRAND_KIT.md fallback note: characters of the video's words its Noto face lacks (a rare kanji): drawn as a box, said in the timeline
        from . import brand as _brand_cjk
        cjk_font_note = _brand_cjk.script_face_note(plan.get("language"), _brand_cjk.scene_strings(scenes, str(plan.get("title") or "")))
    if any(sc["type"] == "whiteboard" for sc in scenes):   # the whiteboard look (docs/WHITEBOARD.md): consecutive boards are panels of one big board
        from . import whiteboard_policy

        whiteboard_policy.link(scenes)
    if any(sc["type"] == "presenter" for sc in scenes):   # presenter scenes (docs/PRESENTERS.md): each learns the words it speaks and when, for its gestures and mouth
        from . import presenter_policy

        presenter_policy.link(scenes, cartoon_hero.resolve(plan.get("cartoon_media_layout")), **({"stage_v2": True} if cartoon_layout.resolve(plan.get("cartoon_layout")) == "v2" else {}))   # (R274 pass 2: a media scene with no backdrop inherits the nearest one; the layout knob decides whether)
    # the director's animated background (engine/background.py; only in a plan made with BG_ANIMATED on): each scene knows where in the loop it starts, so the
    mark_caption_clear(scenes, orig_plan)
    # background flows on across scene changes and chunks instead of jumping
    transitions_rec = None
    if plan.get("transitions") and plan.get("motion_style") != "dynamic" and orig_plan.get("kind") != "recording":   # R460: the creator's choice of calm transitions (engine/transitions.py); absent = the crossfade, byte for byte
        from . import transitions as transitions_mod

        transitions_rec = transitions_mod.assign(scenes, plan.get("transitions"), [c["start"] for c in chapters]) or None
    bg = plan.get("background") if isinstance(plan.get("background"), dict) else None
    if bg:
        from . import background as background_mod

        for sc in scenes:
            sc["bg_t0"] = background_mod.phase(sc["start"], bg)
    # segment boundaries must be a multiple of the GOP so chunks start on an IDR frame
    from . import music as music_mod

    return {
        "music": None if plan.get("music_mode") == "off" else music_mod.resolve(plan.get("music"), [s["start"] for s in scenes], t),   # R363: Music = Off
        "version": 2,
        "video_id": video_id,
        "fps": fps,
        "width": width,
        "height": height,
        "theme": plan.get("theme", "midnight"),
        **({"sketch_style": sk} if (sk := sketch_style_of_plan(plan)) != "paper" else {}),   # R366: neon | night: the cards of the video use the board's dark theme (absent = paper: byte-identical timeline)
        **({"card_style": card_style.style_of_plan(plan)} if card_style.plan_has_cards(plan) else {}),   # R376: how the cards of an `icons` scene are illustrated; written ONLY for a video that has such a scene (every other timeline and chunk hash is byte-identical)
        **({"motion_style": "dynamic", "dyn": dyn_grid.to_dict()} if dyn_grid is not None else {}),   # R341: written ONLY for a dynamic video (a calm timeline and its chunk hashes are byte-identical)
        "mood": plan.get("mood", "calm"),
        "captions": bool(plan.get("captions", True)),
        **({"narration": "none"} if plan.get("narration") == "none" else {}),   # slice 8 (docs/NARRATION_PACE.md): written ONLY for a video with no narration (every other timeline and chunk hash is byte-identical)
        **({"transitions": {"choice": plan["transitions"], **transitions_rec}} if transitions_rec else {}),   # R460: written ONLY when the creator chose other transitions than the crossfade
        **({"thumbnail": plan["thumbnail"]} if isinstance(plan.get("thumbnail"), dict) else {}),   # R460: the creator's choice of the poster frame ({"scene": n} | {"time_s": s}); read by the Finalize step (engine/poster_frame.py)
        "language": str(plan.get("language") or "en"),   # numbers are written the way this language does (engine/numfmt.py)
        **({sketchboard_layout.FLAG: sketchboard_layout.MODE} if ai_knobs.on(sketchboard_layout.KNOB) and sketchboard_layout.wanted(scenes) else {}),   # R434: the sketchboard layout v3 (engine/sketchboard_layout.py), only for a video that is mostly boards and only with the knob on; absent = every frame is what it was
        **({"cartoon_layout": "v2"} if cartoon_layout.resolve(plan.get("cartoon_layout")) == "v2" else {}),   # R306: the cartoon layout table and motion v2 (engine/cartoon_layout.py). Written ONLY when v2, so a v1 timeline and its chunk hashes are byte for byte what they were
        "cartoon_media_layout": cartoon_hero.resolve(plan.get("cartoon_media_layout")),   # R274: how a cartoon scene stages the person's media ("hero" | "classic"): resolved ONCE here (plan knob, else CARTOON_MEDIA_LAYOUT, else hero), so a render never depends on the renderer's environment
        "sync": {"items": sync_items, "anchored": sync_anchored, "aligned_beats": sum(1 for b in beat_info if b.get("words"))},
        "duration": round(t, 4),
        "intro_s": round(intro, 3), "outro_s": round(outro, 3),
        "scenes": scenes,
        "chapters": chapters,
        "title": plan.get("title", ""),
        **({"watermark": wm} if wm else {}),
        **({"brand": brand_rec} if brand_rec else {}),   # docs/BRAND_KIT.md: written ONLY for a video made with a brand (every other timeline and chunk hash is byte-identical)
        **({"background": bg} if bg else {}),
        **({"pace": {"lead": LEAD_S, "tail": TAIL_S}} if (LEAD_S, TAIL_S) != (LEAD, TAIL) else {}),   # only when the silences were shortened to keep the length (engine/length.py)
        **({"media_invariant": True, "media_contract": media_rec} if invariant else {}),   # R424: written ONLY with the knob on (a knob-off timeline and its chunk hashes are byte-identical)
        **({"media_backdrops": media_backdrops} if media_backdrops is not None else {}),
        **({"media_pacing": pacing_rec} if pacing_rec else {}),   # R440 (D6): the longest stretch without a picture (only with the knob sourcing_v2_on)
        **({"media_dedupe": dedupe_rec} if dedupe_rec and dedupe_rec.get("dropped") else {}),   # R451 (N1): the repeated uses of a picture file that were removed (written only when there were some)
        **({"media_meaning": meaning_rec} if meaning_rec else {}),   # R492: written only when a check did something
        **({"maps_route": maps_rec} if maps_rec else {}),   # R492 (4): written only when a route map was changed
        **({"scene_i18n": scene_i18n.lang_code(plan.get("language"))} if i18n_rec is not None else {}),   # R447 (docs/SCENE_I18N_R447.md): the video's language for the words scenes draw themselves; written ONLY with the knob on (a knob-off timeline and its chunk hashes are byte-identical)
        **(_stage_background(orig_plan) if orig_plan.get("stage_background") else {}),   # R485: where a creator's own background picture is stored (written only for one)
        **({"text_contrast": True} if ai_knobs.on("text_contrast_on") else {}),   # R432 (docs/TEXT_CONTRAST_R432.md): written ONLY with the knob on (a knob-off timeline and its chunk hashes are byte-identical)
        **({"flow_v2": flow_rec} if flow_rec and flow_rec.get("scenes") else {}),
        **({"diagram_v3": d3_rec} if d3_rec and (d3_rec.get("scenes") or d3_rec.get("converted")) else {}),   # R541: how many scenes carry the diagram v3 mark, which diagrams were converted and why   # R431: the style and how many diagram scenes carry the flow v2 mark (written only when at least one does)
        **({"font_note": cjk_font_note} if cjk_font_note else {}),
        **({"number_localise": numbers_rec} if numbers_rec else {}),   # R537: which drawn texts got the language's number format and which numbers were left as written (ambiguous); written only when something happened   # Korean and Japanese only: characters the video's Noto face has no glyph for (never written for another language)
        **({"visual_style": style_rec} if style_rec and style_rec.get("style") else {}),   # R426: the style and how many overlays of each kind were placed (written only for a styled video)   # R424 S3: how many scenes got a backdrop and of which kind (written only with a knob on)
    }


def mark_caption_clear(scenes: List[Dict[str, Any]], plan: Dict[str, Any]) -> Optional[int]:
    """R500 (2) (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md, lead decision of 4 Dec 2026): the LAST caption of the video leaves the screen shortly after its last spoken word
    (engine/scenes/captions.CLEAR_AFTER_S, the recording path's LINGER_S), instead of staying up through the tail, the stretch, the end hold and the outro (E: about 8 s, music only for the last 5).
    The picture, the music and the video length are unchanged. Only the last scene that speaks gets the key (`cap_clear`), so every other scene, every timeline without such a scene
    (a silent or voiceless video, a recording-led one) and every chunk hash of them is byte for byte what it was. -> the index of the marked scene, or None."""
    if plan.get("kind") == "recording":
        return None
    for i in range(len(scenes) - 1, -1, -1):
        sc = scenes[i]
        if sc.get("words") and not sc.get("silent") and not sc.get("voiceless"):
            sc[CAPTION_CLEAR] = True
            return i
    return None


def _dark_loops() -> list:
    """The shipped 3D loops that may sit under a title-like scene: dark mode, a palette that fits the dark theme (engine/background.py `loops_for`). [] when the loops are off (BG_LOOPS) or the index cannot be read."""
    try:
        from . import background, bg_loops

        if not background.loops_enabled():
            return []
        return background.loops_for("midnight", [lp for lp in bg_loops.load_index() if lp.mode == "dark"])
    except Exception:   # noqa: BLE001 - no index, no loop: the procedural background
        return []


def beat_info_from_plan(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Per-beat measured media (written into the plan by the timeline step) in the shape build_timeline expects."""
    out = []
    for b in plan["beats"]:
        m = b.get("media") or {}
        out.append({"duration": m["duration"], "asset": m.get("asset"), "clip_asset": m.get("clip_asset"), "user_clip": m.get("user_clip"), "gallery": m.get("gallery"), "words_key": m.get("words_key"), "credit": m.get("credit"), "audio_key": m.get("audio_key"), "silent": bool(m.get("silent")), **({"voiceless": True} if m.get("voiceless") else {}), "element": m.get("element"), "element_failed": bool(m.get("element_failed")), **({"pic_kind": m["pic_kind"]} if m.get("pic_kind") else {}), **({"illustration": True} if m.get("illustration") else {}),
                    **({"pic_meta": str((m.get("ledger") or {}).get("title") or "")[:120]} if m.get("asset") and (m.get("ledger") or {}).get("title") and ai_knobs.on("sourcing_v2_on") else {}),
                    **({"pic_caption": str(m["caption"])[:240]} if m.get("asset") and m.get("caption") and ai_knobs.on("sourcing_v2_on") else {})})   # R440: the photograph's own title, read by the lower third (a label never names more than it)
    return out


def _dyn_version() -> str:
    from . import dynamic_kit

    return dynamic_kit.VERSION


def _scene_fingerprint(sc: Dict[str, Any]) -> Dict[str, Any]:
    return {**{k: sc.get(k) for k in ("id", "type", "duration", "props", "words", "transition")}, **({"bg_t0": sc["bg_t0"]} if "bg_t0" in sc else {}), **({CAPTION_CLEAR: True} if sc.get(CAPTION_CLEAR) else {}), **({"translation": sc["translation"]} if sc.get("translation") else {})}   # bg_t0: only with an animated background


def chunk_plan(timeline: Dict[str, Any], target_seconds: float = 30, draft: bool = False, max_frames: int = 0) -> List[Dict[str, Any]]:
    """Group whole scenes into ~target_seconds chunks. Each chunk is content-addressed:

    hash = f(renderer version, format, theme, draft, its scenes, the scene before it (crossfade), whether it ends the video).
    It deliberately excludes absolute time, so after an edit every chunk the edit didn't touch hashes the same and its cached
    segment is reused; a segment is rendered from t=0 and stitched purely by duration.

    `max_frames` (4K only, docs/FOUR_K.md; 0 = off, the plan is then exactly what it always was): a group with more frames is rendered as several pieces of
    at most that many frames, so one long scene can never take a render function past its time limit. A piece is {"f0": first frame within the group,
    "frames": how many}; its hash is the group's hash plus its frame range, so pieces are cached and reused like whole chunks.

    A recording-led timeline (`kind == "recording"`, R314) has its own chunks: one per spine scene, cut from the original by ffmpeg (engine/recording_render.py).
    """
    if timeline.get("kind") == "recording":
        from . import recording_render

        return recording_render.chunk_plan(timeline, draft=draft)
    scenes = timeline["scenes"]
    fps = int(timeline["fps"])
    groups: List[List[int]] = []
    cur: List[int] = []
    acc = 0.0
    for i, sc in enumerate(scenes):
        cur.append(i)
        acc += float(sc["duration"])
        if acc >= target_seconds:
            groups.append(cur)
            cur, acc = [], 0.0
    if cur:
        if groups and acc < MIN_TAIL_CHUNK_S:
            groups[-1].extend(cur)  # don't leave a sliver chunk
        else:
            groups.append(cur)
    out: List[Dict[str, Any]] = []
    prev_f1 = 0  # cumulative rounding: frame counts always sum to round(total*fps), so video and audio can't drift apart
    for k, g in enumerate(groups):
        lo, hi = g[0], g[-1] + 1
        f0 = prev_f1
        f1 = int(round((float(scenes[hi - 1]["start"]) + float(scenes[hi - 1]["duration"])) * fps))
        prev_f1 = max(f1, f0 + 1)
        h = hashlib.sha256(json.dumps({
            "v": RENDER_VERSION, "fps": fps, "w": timeline["width"], "h": timeline["height"], "theme": timeline.get("theme"),
            **({"sk": timeline["sketch_style"]} if timeline.get("sketch_style") else {}),
            **({"cs": timeline["card_style"], "csv": card_style.VERSION} if timeline.get("card_style") and any(x.get("type") == "icons" for x in scenes[lo:hi]) else {}),   # R376: only a chunk that draws cards depends on their style
            "captions": timeline.get("captions", True), "language": timeline.get("language", "en"), "draft": draft,
            "cml": timeline.get("cartoon_media_layout"),
            **({"tc": 1} if timeline.get("text_contrast") else {}),   # R432: text over pictures gets the contrast guarantee (only when on: every other chunk hash is unchanged)
            **({"brand": _brand_signature(timeline["brand"])} if timeline.get("brand") else {}),   # brand kit: the colour and the face a scene is drawn with (only for a branded video: every other chunk hash is unchanged)
            **({"i18n": timeline["scene_i18n"]} if timeline.get("scene_i18n") else {}),   # R447: scene words in the video's language (written only when on: every other chunk hash is unchanged)
            **({"sb": sketchboard_layout.VERSION} if timeline.get(sketchboard_layout.FLAG) == sketchboard_layout.MODE else {}),   # R434: a v3 sketchboard render has its own version (written only then: every other chunk hash is unchanged)
            **({"mi": 1} if timeline.get("media_invariant") else {}),   # R424: a render with the invariant never draws a placeholder card (written only when on: every other chunk hash is unchanged)
            **({"cl": "v2", "clv": CARTOON_V2_VERSION, "plat": (timeline.get("frame") or {}).get("platform")} if timeline.get("cartoon_layout") == "v2" else {}),   # R306: v2 renders have their own version; v1 hashes (and caches) are untouched
            **({"dynv": _dyn_version(), "dyn": timeline.get("dyn"), "t0": round(float(scenes[lo]["start"]), 4)} if timeline.get("motion_style") == "dynamic" else {}),   # R341: a dynamic chunk depends on the beat grid and on where it sits in the video (its beats and grain are global)
            "scenes": [_scene_fingerprint(x) for x in scenes[lo:hi]],
            "lead": _scene_fingerprint(scenes[lo - 1]) if lo > 0 else None, "outro": hi == len(scenes),
            **({"bg": timeline["background"]} if timeline.get("background") else {}),   # the animated background, when the plan has one
            **({"cover": timeline["cover"]} if timeline.get("cover") and lo == 0 else {}),   # the designed opening frames (engine/cover.py): the first chunk only
        }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:24]
        n = max(1, f1 - f0)
        if not max_frames or n <= max_frames:
            out.append({"k": len(out), "lo": lo, "hi": hi, "frames": n, "hash": h, "draft": draft})
            continue
        parts = -(-n // int(max_frames))   # even pieces: 400 frames with a limit of 180 are 133 + 133 + 134, never 180 + 180 + 40
        for j in range(parts):
            a, b = n * j // parts, n * (j + 1) // parts
            hj = hashlib.sha256(f"{h}:{a}:{b}".encode("utf-8")).hexdigest()[:24]
            out.append({"k": len(out), "lo": lo, "hi": hi, "f0": a, "frames": b - a, "hash": hj, "draft": draft})
    return out


def _brand_signature(brand: Any) -> Any:
    from . import brand as brand_mod

    return brand_mod.signature(brand)


def chunk_timeline(timeline: Dict[str, Any], lo: int, hi: int) -> Dict[str, Any]:
    """Self-contained timeline for scenes [lo, hi): offsets relative to the chunk start, plus the lead scene for the crossfade."""
    if timeline.get("kind") == "recording":   # R314: a recording chunk carries its source and its caption pages instead (engine/recording_render.py)
        from . import recording_render

        return recording_render.chunk_timeline(timeline, lo, hi)
    scenes = timeline["scenes"]
    base = float(scenes[lo]["start"])
    sub = [{**sc, "start": round(float(sc["start"]) - base, 6)} for sc in scenes[lo:hi]]
    return {
        "fps": timeline["fps"], "width": timeline["width"], "height": timeline["height"], "theme": timeline.get("theme", "midnight"),
        "captions": timeline.get("captions", True), "language": timeline.get("language", "en"), "scenes": sub, "lead": scenes[lo - 1] if lo > 0 else None,
        **({"cartoon_media_layout": timeline["cartoon_media_layout"]} if timeline.get("cartoon_media_layout") else {}),
        **({"cartoon_layout": "v2"} if timeline.get("cartoon_layout") == "v2" else {}),
        **({"media_invariant": True} if timeline.get("media_invariant") else {}),   # R424
        **({"text_contrast": True} if timeline.get("text_contrast") else {}),   # R432
        **({"brand": {k: timeline["brand"][k] for k in ("colour", "font") if k in timeline["brand"]}} if isinstance(timeline.get("brand"), dict) else {}),   # brand kit: a chunk needs the colour and the face, never the logo or the card
        **({"scene_i18n": timeline["scene_i18n"]} if timeline.get("scene_i18n") else {}),   # R447
        **({sketchboard_layout.FLAG: sketchboard_layout.MODE} if timeline.get(sketchboard_layout.FLAG) == sketchboard_layout.MODE else {}),   # R434
        **({"sketch_style": timeline["sketch_style"]} if timeline.get("sketch_style") else {}),   # R376: the chunk renderer never received it (R366's neon | night cards only showed in whole-timeline renders); the chunk hash already carries `sk`
        **({"card_style": timeline["card_style"]} if timeline.get("card_style") else {}),   # R376: how the cards of an `icons` scene are illustrated
        **({"motion_style": "dynamic", "dyn": timeline.get("dyn"), "t0": round(base, 4)} if timeline.get("motion_style") == "dynamic" else {}),   # R341: the beat grid and this chunk's place in the video (frames are a function of global time)
        "outro": hi == len(scenes), "duration": round(sum(float(x["duration"]) for x in sub), 6),
        **({"frame": timeline["frame"]} if timeline.get("frame") else {}),
        **({"background": timeline["background"]} if timeline.get("background") else {}),
        **({"cover": timeline["cover"]} if timeline.get("cover") and lo == 0 else {}),   # the designed opening frames: the first chunk only
    }
