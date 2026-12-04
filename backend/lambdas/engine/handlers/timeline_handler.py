"""Step 3: merge measured media into the plan, build the timeline, and plan content-addressed chunks."""
import logging
import os
from typing import Any, Dict

from common import ai_knobs

from .. import awsio, edit_progress, format_options, media_contract, sfx_library
from .. import sync as sync_mod
from ..timeline import beat_info_from_plan, build_timeline, chunk_plan, shortest

MAX_DURATION_S = float(os.environ.get("MAX_VIDEO_SECONDS", str(13 * 60)))
CHUNK_SECONDS = int(os.environ.get("CHUNK_SECONDS", "10"))
# 4K (docs/FOUR_K.md): a frame takes about 2.5 times as long to draw and encode as at 1080p, so chunks are shorter and a long scene is cut into pieces:
# every render function then finishes in a few minutes of its 10. Previews of a 4K video are small drafts and are chunked like any other video.
CHUNK_SECONDS_4K = int(os.environ.get("CHUNK_SECONDS_4K", "6"))
CHUNK_MAX_FRAMES_4K = int(os.environ.get("CHUNK_MAX_FRAMES_4K", "180"))
# A cartoon scene (vector_scene) costs about a second a frame on Lambda (measured on QA: 1.3 s before it was drawn on twos): a video that has one is cut into pieces of
# at most 5 seconds, like 4K, so no render function works for more than a few minutes of its 10 whatever the scene's length.
CHUNK_MAX_FRAMES_VECTOR = int(os.environ.get("CHUNK_MAX_FRAMES_VECTOR", "150"))
# R545: an ordinary 1080p chunk is a whole scene or more, and a scene can run 35 s (1,048 frames). On the 4 GB render function a frame took 0.12 to 0.57 s (QA, 4 Dec 2026: a 35 s "versus"
# scene needed more than the 600 s of the function, three times in a row, and the video ran out of its hour). A chunk with more frames than this is drawn as even pieces, like 4K and
# cartoon videos already are, so the slowest frame seen (0.57 s) still ends in under 8 of the function's 10 minutes. 0 = off (the old plan). A chunk of at most this many frames, and so
# every video whose scenes are short, keeps its plan, its hash and its cached segments exactly.
CHUNK_MAX_FRAMES_HD = int(os.environ.get("CHUNK_MAX_FRAMES_HD", "800"))


def _save_delivery(video_id: str, plan: Dict[str, Any]) -> bool:
    """R521: the video row's delivery record after the picture line was rewritten from the timeline (the app reads the row). Best effort, never raises; no table (a script, a test): nothing."""
    table = os.environ.get("VIDEOS_TABLE")
    if not table or not isinstance(plan.get("delivery"), list):
        return False
    try:
        import boto3

        from common import delivery
        boto3.resource("dynamodb").Table(table).update_item(Key={"video_id": video_id}, UpdateExpression="SET delivery = :d", ExpressionAttributeValues={":d": delivery.dumps(plan["delivery"])})
        return True
    except Exception:   # noqa: BLE001
        logging.warning("PICTURES_DELIVERY_NOT_SAVED video=%s", video_id)
        return False


def _fanout(tl: Dict[str, Any], mode: str) -> bool:
    from ..segment_mark import fanout_wanted   # lazy: the watermark modules (Pillow) are not needed by the rest of this step
    return fanout_wanted(tl, mode)


def credits_ledger(plan: Dict[str, Any]) -> list:
    """Every licensed photograph or clip the video shows, for the credits in its description: image and clip scenes, each photo of a gallery, and the photo
    of any element that fetches one (its `prepare` patch carries a `ledger`, e.g. annotated_image)."""
    out = [b["media"]["ledger"] for b in plan["beats"] if b["scene"]["type"] in ("image", "clip") and (b.get("media") or {}).get("ledger") and not (b.get("media") or {}).get("ledgers")]
    out += [e for b in plan["beats"] if b["scene"]["type"] == "clip" for e in (b.get("media") or {}).get("ledgers") or [] if e]   # a montage: one line per clip
    out += [g["ledger"] for b in plan["beats"] if b["scene"]["type"] == "gallery" for g in (b.get("media") or {}).get("gallery") or [] if g.get("ledger")]
    out += [b["media"]["element"]["ledger"] for b in plan["beats"]
            if isinstance((b.get("media") or {}).get("element"), dict) and b["media"]["element"].get("ledger") and not (b.get("media") or {}).get("element_failed")]
    return out


def fixed_text(plan: Dict[str, Any]) -> bool:
    """Slice 7: the plan narrates the creator's own text, as written (engine/v3/director.settle_fixed)."""
    sm = plan.get("script_mode")
    return isinstance(sm, dict) and sm.get("mode") == "creator_text" and sm.get("verified") is True


def fit_speech(plan: Dict[str, Any], video_id: str, asked: float) -> list:
    """The guard on the length, for any voice (engine/speechcut.py): when the speech that was really made leaves the video past its window (the length asked
    plus 5 percent) even with the shortest silences, whole sentences are cut out of the stored audio at their pauses, the ones the lengthening step added
    first. The shorter audio is stored under the hash of the shorter text (what an edit of that text would look for), its words are measured again, and the
    plan says what went (`length_cut`). Nothing is read from storage when the video fits. -> the cuts."""
    import copy
    import io
    import wave

    import numpy as np

    from .. import align, audio, length, plan as plan_mod, speechcut

    beats = plan["beats"]
    durs = [float((b.get("media") or {}).get("duration") or 0.0) for b in beats]
    total, target = shortest(plan, durs, asked)
    if length.overrun(total, target) <= 0:
        return []
    pfx = awsio.prefix(video_id)
    audio_of: Dict[int, Any] = {}
    words_of: Dict[int, Any] = {}
    for i, b in enumerate(beats):
        m = b.get("media") or {}
        key = m.get("audio_key")
        if b.get("silent") or not isinstance(key, str) or not key.startswith(pfx + "audio/") or ".." in key or len(length.sentences(b.get("narration", ""))) < 2:
            continue
        with wave.open(io.BytesIO(awsio.get_bytes(key)), "rb") as w:
            if w.getframerate() != audio.SR or w.getnchannels() != 1:
                continue
            audio_of[i] = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        wkey = m.get("words_key")
        if isinstance(wkey, str) and wkey.startswith(pfx + "audio/") and ".." not in wkey:
            try:
                words_of[i] = awsio.get_json(wkey)["words"]
            except Exception:
                pass

    def total_with(changed: Dict[int, float]) -> float:
        return shortest(plan, [changed.get(i, d) for i, d in enumerate(durs)], asked)[0]

    work = copy.deepcopy(plan)   # the plan itself changes beat by beat, each only once its shorter audio is stored
    cuts = speechcut.fit(work, audio_of, audio.SR, total_with, target, words_of, min_beat_words=plan_mod.MIN_BEAT_WORDS)
    for i in sorted({c["beat"] for c in cuts}):
        b, samples = beats[i], audio_of[i]
        narration = work["beats"][i]["narration"]
        h = plan_mod.tts_hash(plan, {**b, "narration": narration})
        key, wkey, dur = f"{pfx}audio/{h}.wav", f"{pfx}audio/{h}.words.json", round(samples.size / audio.SR, 3)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(audio.SR)
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        awsio.put_bytes_meta(key, buf.getvalue(), "audio/wav", {"duration": str(dur)})
        media = {**(b.get("media") or {}), "tts_hash": h, "audio_key": key, "duration": dur}
        media.pop("words_key", None)
        try:
            words, conf = align.align_words(samples, audio.SR, narration)
            if words and conf >= 0.6:
                awsio.put_json(wkey, {"words": [list(x) for x in words], "conf": conf})
                media["words_key"] = wkey
        except Exception:
            logging.exception("word alignment failed after a cut")
        b["narration"], b["media"] = narration, media
    if cuts:
        ids = [beats[c["beat"]].get("id") for c in cuts]
        plan["length_cut"] = [{"beat": ids[k], "sentence": c["text"], "seconds": c["seconds"], "added": c["added"]} for k, c in enumerate(cuts)]
        after = total_with({i: audio_of[i].size / audio.SR for i in {c["beat"] for c in cuts}})
        logging.warning("LENGTH_CUT asked=%s shortest_before=%.1f shortest_after=%.1f sentences=%s added=%s seconds=%.1f", asked, total, after, len(cuts),
                        sum(1 for c in cuts if c["added"]), sum(c["seconds"] for c in cuts))
    if length.overrun(total_with({i: audio_of[i].size / audio.SR for i in audio_of}), target) > 0:
        logging.warning("LENGTH_OVER asked=%s: the speech is longer than the window and no sentence could be cut", asked)
    return cuts


def plan_chunks(tl: Dict[str, Any], mode: str = "final"):
    """(big, the render chunks) of a timeline: what the render step fans out over. Also how the final stage's re-export finds a video's cached segments (scripts/watermark_reexport.py)."""
    frame = tl.get("frame") or {}
    if tl.get("kind") == "recording":   # R314: one chunk per spine scene, cut by ffmpeg (a few hundred MB of memory): the HD function, except a 4K final (4K encode)
        return bool(format_options.is_4k(frame.get("resolution")) and mode != "preview"), chunk_plan(tl, CHUNK_SECONDS, draft=(mode == "preview"))
    big = bool(format_options.is_4k(frame.get("resolution")) and mode != "preview")   # the final render of a 4K video: the 10 GB render function; everything else may use the HD one (engine_v2.py)
    vector = any(sc.get("type") == "vector_scene" or (sc.get("type") == "presenter" and (sc.get("props") or {}).get("backdrop")) for sc in tl["scenes"])   # a character in front of a cartoon scene draws that scene too
    cap = hd_cap(tl, mode)
    chunks = chunk_plan(tl, CHUNK_SECONDS_4K, draft=False, max_frames=CHUNK_MAX_FRAMES_4K) if big else chunk_plan(tl, CHUNK_SECONDS, draft=(mode == "preview"), max_frames=min(x for x in (CHUNK_MAX_FRAMES_VECTOR if vector else 0, cap) if x) if (vector or cap) else 0)
    return big, chunks


def hd_cap(tl: Dict[str, Any], mode: str = "final") -> int:
    """R545: the most frames one ordinary (not 4K) chunk may have: the timeline's own `chunk_max_frames` when a recovery lowered it (a render step that ran out of time is asked again with
    smaller pieces: engine/handlers/recover_handler.py), else CHUNK_MAX_FRAMES_HD. 0 = no limit. Every caller of `plan_chunks` reads the same number from the stored timeline, so the
    watermark re-export and the segment mark find the segments the render made."""
    if mode == "preview":
        return 0
    own = int(tl.get("chunk_max_frames") or 0)
    return own if own > 0 else max(0, CHUNK_MAX_FRAMES_HD)


def recording_timeline(event: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """R314: the timeline step of a recording-led plan (`plan["kind"] == "recording"`, engine/recording_render.py). No beats, no narration to measure, no length fit: the video is as long
    as the spine. The sources are checked here (the person's own library original, or a file of this video) and asked what they really are (size as shown, rotation, sound, HDR): a source
    that cannot be asked keeps the facts the plan carries. The answer has the shape of every other timeline step's answer."""
    from .. import recording_render as rr

    video_id, rev, mode = str(event["video_id"]), int(event.get("rev", 1)), event.get("mode", "final")
    user_id = str(event.get("user_id") or "")
    frame = format_options.frame_of(plan)

    split = bool(((plan.get("layers") or {}).get("split")))   # R383: only a split layout shows the recording in a panel of its own shape

    def ask(src: Dict[str, Any]):
        url = rr.source_url(src, video_id, user_id)
        got = rr.probe(url)
        if got and split and os.environ.get("RECORDING_PADDING", "1") != "0":
            try:   # R383: flat static padding around the live picture (a branded card): fail-soft, None = the whole picture
                from .. import media, padding

                rect = padding.content_rect(padding.sample_frames(media.ffmpeg_bin(), url, got["duration"], rr.input_args(url)))
                if rect:
                    got["content"] = rect
                    logging.warning("PADDING_CROP source=%s rect=%s", src.get("id"), rect)
            except Exception as e:   # noqa: BLE001
                logging.warning("PADDING_CROP_SKIPPED %s", type(e).__name__)
        return got

    for src in rr.clean_sources(plan).values():
        rr.source_ref(src, video_id, user_id)   # a source outside the allowed places stops the video here, before anything is rendered
    tl = rr.build_timeline(plan, video_id=video_id, fps=30, width=frame["width"], height=frame["height"], frame=frame, probe_fn=ask if os.environ.get("RECORDING_PROBE", "1") != "0" else None)
    if tl["duration"] > MAX_DURATION_S:
        raise ValueError(f"video too long ({tl['duration']:.0f}s > {MAX_DURATION_S:.0f}s)")
    tl["frame"] = frame
    try:   # R326 hook: grade (auto by default) and overlay text (engine/recording_finish.py); a failure here never stops the video
        from .. import media, recording_finish as rf
        rf.attach(tl, plan, (lambda sid, times, props: rf.measure_source(rr.source_url(tl["recording"]["sources"][sid], video_id, user_id), times, props, ffmpeg=media.ffmpeg_bin(), input_args=rr.input_args))
                  if os.environ.get("RECORDING_GRADE", "1") != "0" else None)
    except Exception:   # noqa: BLE001
        logging.exception("RECORDING_FINISH_FAILED")
        tl.pop("finish", None)
    lay = plan.get("layers") if isinstance(plan.get("layers"), dict) else {}
    tl["ledger"] = [e for e in (lay.get("cutaway_credits") or []) if isinstance(e, dict)] if (tl.get("finish") or {}).get("cutaways") else []   # R333: the credit lines of the pictures that are really shown
    tl["chapters"] = [{"start": float(c["start"]), "title": str(c["title"])} for c in (lay.get("chapters") or []) if isinstance(c, dict) and c.get("title") is not None and c.get("start") is not None]   # R333: the share text's chapter list (finalize writes it)
    if isinstance(lay.get("music"), dict) and lay["music"].get("track"):   # R333: a quiet bed from the music library under the person's voice (the audio step mixes it)
        tl["recording"]["music"] = {k: lay["music"][k] for k in ("track", "level_db", "duck_db", "fade_in_s", "fade_out_s") if k in lay["music"]}
    if isinstance(lay.get("voice_polish"), dict) and lay["voice_polish"].get("on") is True:   # R378: "Polish my voice": the audio step cleans and evens the person's own sound (sound only: no picture chunk reads it, so no chunk hash changes)
        tl["recording"]["voice_polish"] = {"on": True}
    if isinstance(lay.get("soften"), dict) and lay["soften"].get("on") is True:   # R392: "Soften skin": the picture step softens the skin of the recording (part of the chunk's hash: a key only when on)
        tl["recording"]["soften"] = {"on": True, "strength": "natural"}
    tl["sources"] = []   # the web sources of the description's credits (a beat plan's `sources`); a recording plan's `sources` are its recordings and live in tl["recording"]
    tl["description"] = plan.get("description", "")
    logging.info("RECORDING_TIMELINE video=%s seconds=%.2f chunks=%s pages=%s fit=%s hdr=%s probed=%s", video_id, tl["duration"], len(tl["scenes"]), len(tl["recording"]["captions"]["pages"]),
                 tl["scenes"][0]["props"].get("fit"), tl["scenes"][0]["props"].get("hdr"), [bool(s.get("probed")) for s in tl["recording"]["sources"].values()])
    key = f"{awsio.prefix(video_id)}timeline_r{rev}.json"
    awsio.put_json(key, tl)
    big, chunks = plan_chunks(tl, mode)
    if rev == 1 and mode != "preview":
        try:
            from .. import making_progress
            making_progress.render_started(video_id, len(chunks))
        except Exception:   # noqa: BLE001
            pass
    edit = rev > 1
    if edit:
        new = edit_progress.count_new(video_id, chunks)
        edit_progress.set_phase(video_id, "rendering", n=0, ct=len(chunks), cn=new, scope=edit_progress.scope_of(len(chunks), new),
                                est=edit_progress.estimate(mode, frame.get("resolution"), tl["duration"], new, bool(tl.get("watermark"))))
    return {
        "video_id": video_id, "user_id": event.get("user_id"), "usage_day": event.get("usage_day"), "plan_key": event["plan_key"], "rev": rev, "mode": mode, "timeline_key": key,
        "duration": tl["duration"],
        "chunks": [{**c, "video_id": video_id, "timeline_key": key, "big": big, **({"edit": True} if edit else {})} for c in chunks],
        "mark_fanout": _fanout(tl, mode),
    }


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    video_id = str(event["video_id"])
    rev = int(event.get("rev", 1))
    mode = event.get("mode", "final")
    pfx = awsio.prefix(video_id)
    plan = awsio.get_json(event["plan_key"])
    if plan.get("kind") == "recording":   # R314: a recording-led plan has a spine and layers, no beats
        return recording_timeline(event, plan)

    new_media = {r["id"]: r["media"] for r in event.get("beats") or []}
    for b in plan["beats"]:
        if b["id"] in new_media:
            b["media"] = new_media[b["id"]]
        if not (b.get("media") or {}).get("duration"):
            raise ValueError(f"beat {b['id']} has no audio")
    if rev == 1 and float(plan.get("target_seconds") or 0) and os.environ.get("FIT_TO_TARGET", "1") != "0" and not fixed_text(plan) and not plan.get("reuse"):   # (slice 7: the creator's text is never cut out of the audio; W3.2: nor a reused video's: its speech is the first video's, already fitted, or a translation, never shortened)
        try:   # a first render is never longer than asked plus the window: if the voice took longer than every estimate, sentences come out of the audio
            fit_speech(plan, video_id, float(plan["target_seconds"]))
        except Exception:   # never a reason to lose the video: it is then longer than asked, as before this guard
            logging.exception("LENGTH_CUT failed")
    awsio.put_json(event["plan_key"], plan)  # the plan now carries its measured media (editor + future edits read it)

    ai_knobs.set(plan.get("ai"))   # R451: BEFORE the beats' media are read: `beat_info_from_plan` asks the knob `sourcing_v2_on` for the photograph's own title and caption (it ran before the knobs were set, so no live video ever carried them)
    infos = beat_info_from_plan(plan)
    for info in infos:  # word timings measured from each beat's audio (stored next to it); missing or unreadable ones fall back to the estimate
        key = info.pop("words_key", None)
        if isinstance(key, str) and key.startswith(pfx + "audio/") and ".." not in key:
            try:
                info["words"] = awsio.get_json(key)["words"]
            except Exception:
                pass
    ai_knobs.set(plan.get("ai"))   # R424: the plan's knobs (`media_invariant_on`, `text_backdrops_on`); a plan without them (made before, or on a stage that has them off) runs exactly as before
    invariant = ai_knobs.on("media_invariant_on")
    media_rec: Dict[str, Any] = {}
    try:   # R424 S0: how many picture scenes this video planned, found and lost, and what the searches did (log line, metric, video row). Reads only; never stops a video
        media_rec = media_contract.stats(plan, infos)
    except Exception:   # noqa: BLE001
        logging.exception("MEDIA_CONTRACT telemetry failed")
    missing: list = []
    if invariant:   # R424 S1: an asset the beats name that is no longer in storage counts as lost (the render would draw a placeholder for it)
        missing = media_contract.missing_assets(infos, awsio.head, own=pfx + "assets/")   # (a file outside the video's own folder cannot be loaded by the render either)
    frame = format_options.frame_of(plan)   # a plan made before formats existed has no frame: 16:9 1080p
    first = rev == 1   # only a first render is fitted to the length asked: an edit that removes scenes must be allowed to be shorter, and keeps the pace of its video
    asked = 0.0 if fixed_text(plan) else float(plan.get("target_seconds") or 0)   # slice 7 (docs/SCRIPT_MODE.md): the length of the creator's text is the length of its measured narration: neither stretched to nor fitted at an estimate
    try:
        tl = build_timeline(plan, infos, video_id=video_id, fps=30, width=frame["width"], height=frame["height"],
                            min_seconds=asked if rev == 1 and os.environ.get("STRETCH_TO_TARGET", "1") != "0" else 0.0,
                            fit_seconds=asked if rev == 1 and os.environ.get("FIT_TO_TARGET", "1") != "0" else 0.0,
                            **({"media_missing": missing} if invariant else {}))
    except media_contract.MediaContractViolation as e:   # R424 S1: the pre-render check failed: the video stops HERE, before any render money is spent, and the record says which scenes
        try:
            media_contract.report(video_id, {**media_rec, "mode": "violation", "violations": [{k: v[k] for k in ("id", "type", "code")} for v in e.violations][:media_contract.MAX_LOST_IDS]}, rev=rev)
        except Exception:   # noqa: BLE001
            pass
        raise
    if ai_knobs.on("sfx_library_on"):   # R428: the block that tells the audio step to use the sparse sound-effects library (docs/SFX_LIBRARY_R428.md). Absent (the knob is off): the timeline is exactly what it was
        tl["sfx_library"] = sfx_library.timeline_block(plan, video_id)
    try:
        media_rec.update(media_contract.repair_counts(tl.get("media_contract")))
        mb = tl.get("media_backdrops")   # R424 S3: the scenes that got a backdrop, of which kind (the repaired ones are counted as `backdropped`, the rest as `text_backdrops`)
        if isinstance(mb, dict):
            media_rec["text_backdrops"] = max(0, int(mb.get("assigned") or 0) - int(media_rec.get("backdropped") or 0))
            media_rec["backdrop_tiers"] = mb.get("tiers") or {}
        mp = tl.get("media_pacing")   # R440 (D6): the longest stretch without a picture, only when it is over the pacing bar
        if isinstance(mp, dict) and mp.get("over"):
            media_rec["max_gap_s"] = mp.get("longest_s")
        if first and ai_knobs.on("pictures_choice_on"):   # R521 (common/pictures_choice.py): what the video REALLY shows against what the creator asked; the plan's delivery line follows it (absent knob or rule: nothing)
            from common import pictures_choice
            got = pictures_choice.timeline_settle(plan, tl)
            if got is not None:
                media_rec["pictures"] = {"resolved": (plan.get("pictures") or {}).get("resolved"), **{k: got[k] for k in ("scenes", "of", "seconds_share", "short", "illustrations") if k in got}}
                awsio.put_json(event["plan_key"], plan)
                _save_delivery(video_id, plan)
        media_contract.report(video_id, media_rec, rev=rev)
    except Exception:   # noqa: BLE001
        logging.exception("MEDIA_CONTRACT telemetry failed")
    if first and tl.get("pace") != plan.get("pace"):   # the silences were shortened (or no longer are): the plan remembers, so every later render of this video has the same pace
        if tl.get("pace"):
            plan["pace"] = tl["pace"]
        else:
            plan.pop("pace", None)
        awsio.put_json(event["plan_key"], plan)
    if first and asked:
        logging.info("LENGTH asked=%s made=%.1f over=%.1f%% pace=%s", asked, tl["duration"], 100.0 * (tl["duration"] / asked - 1.0), tl.get("pace"))
    rep = sync_mod.report(tl)  # the free alignment check: is every reveal near the word that names it? (no model, a few ms)
    tl["sync"].update({k: rep[k] for k in ("anchored", "early", "late", "mean_abs_delta", "ok")})
    if not rep["ok"]:
        logging.warning("sync check: %s", {k: rep[k] for k in ("items", "anchored", "early", "late", "mean_abs_delta")} | {"worst": sorted((r for r in rep["rows"] if r["delta"] is not None), key=lambda r: -abs(r["delta"]))[:3]})
    if tl["duration"] > MAX_DURATION_S:
        raise ValueError(f"video too long ({tl['duration']:.0f}s > {MAX_DURATION_S:.0f}s)")
    tl["frame"] = frame
    if os.environ.get("COVER_IN_FRAME", "0") == "1" and mode != "preview":   # the designed cover over the first frames of the MP4 (off by default: docs/SHARE_PREVIEWS_2026-11-28.md)
        from .. import cover
        if cover.timeline_cover(tl):
            tl["cover"] = cover.timeline_cover(tl)
    tl["ledger"] = credits_ledger(plan)
    if ai_knobs.on("sourcing_v2_on"):   # R464 (D5): a spare picture the pacing repair shows is credited like any other
        from .. import qa_defects_r464
        tl["ledger"] = tl["ledger"] + qa_defects_r464.spare_ledgers(plan, tl.get("scenes") or [])
    tl["sources"] = plan.get("sources", [])
    tl["description"] = plan.get("description", "")
    tl["language"] = plan.get("language", "en")
    if int(event.get("chunk_cap") or 0) > 0:   # R545: a render step of this video ran out of time before: smaller pieces (written only then, so every other timeline is unchanged)
        tl["chunk_max_frames"] = int(event["chunk_cap"])
    key = f"{pfx}timeline_r{rev}.json"
    awsio.put_json(key, tl)
    big, chunks = plan_chunks(tl, mode)
    if rev == 1 and mode != "preview":   # R259: how many render chunks there will be (the live time left counts them as they finish); only while the video is being made, never raises
        try:
            from .. import making_progress
            making_progress.render_started(video_id, len(chunks))
        except Exception:   # noqa: BLE001
            pass
    edit = rev > 1   # R276: an edit (a retry of a first render is rev 1): its chunks are told apart, and the editor is told how many of them must really be rendered
    if edit:
        new = edit_progress.count_new(video_id, chunks)
        edit_progress.set_phase(video_id, "rendering", n=len(event.get("beats") or []), ct=len(chunks), cn=new, scope=edit_progress.scope_of(len(chunks), new),
                                est=edit_progress.estimate(mode, frame.get("resolution"), tl["duration"], new, bool(tl.get("watermark"))))
    return {
        "video_id": video_id,
        "user_id": event.get("user_id"),
        "usage_day": event.get("usage_day"),
        "plan_key": event["plan_key"],
        "rev": rev,
        "mode": mode,
        "timeline_key": key,
        "duration": tl["duration"],
        "chunks": [{**c, "video_id": video_id, "timeline_key": key, "big": big, **({"edit": True} if edit else {})} for c in chunks],
        "mark_fanout": _fanout(tl, mode),   # a long (or 4K) watermarked video draws the mark per cached segment, in parallel (engine/segment_mark.py): one function cannot do it in 15 minutes
    }
