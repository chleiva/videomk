"""Step 5: stitch segments (stream copy) + audio -> MP4, preview GIF, credits. Final or preview, initial or edit."""
import logging
import os
import tempfile
import time
from typing import Any, Dict, List, Optional

from generate_video.db import get_video_item, set_attributes, update_status

from common import making

from .. import assets, awsio, costs, edit_progress, final_stage, first_gate, making_progress, media, pipeline, scene_posters, segment_mark

OUTPUT_BUCKET = os.environ.get("ASSETS_BUCKET", "videomk.com")


def row_language(tl: Dict[str, Any]) -> str:
    """The video's language (two letters) as the row keeps it: the share page and its default description read it (nothing wrote it before: every share page said English)."""
    return str(tl.get("language") or "en")[:2].lower()


def _chapters_text(chapters: List[Dict[str, Any]], language: str = "en") -> str:
    """YouTube needs the first chapter at 0:00, 3+ chapters, each >= 10 s."""
    ch = list(chapters)
    if ch and ch[0]["start"] > 0.5:
        ch.insert(0, {"start": 0.0, "title": assets.labels(language)["intro"]})
    ch = [c for i, c in enumerate(ch) if i == 0 or c["start"] - ch[i - 1]["start"] >= 10]
    if len(ch) < 3:
        return ""
    fmt = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
    return "\n".join(f"{fmt(c['start'])} {c['title']}" for c in ch)


def copy_cover(event: Dict[str, Any], base: str, rev: int) -> Dict[str, str]:
    """The cover pictures the first chunk made (engine/cover.py) -> the video's own folder, next to the MP4: {cover_uri (the video's own shape), cover_og_uri (1200x630)}.
    Empty when there are none: a video without a cover is still complete, and the apps fall back to the GIF."""
    try:
        want = ((sorted(event["render"]["segments"], key=lambda s: int(s["k"]))[0]).get("cover")) or {}
        pre = awsio.prefix(str(event["video_id"]))
        out: Dict[str, str] = {}
        for src_key, name, attr in ((want.get("own_key"), f"r{rev}_cover.jpg", "cover_uri"), (want.get("og_key"), f"r{rev}_og.jpg", "cover_og_uri")):
            if not isinstance(src_key, str) or not src_key.startswith(pre + "cover_") or ".." in src_key:
                return {}
            awsio.put_bytes(base + name, awsio.get_bytes(src_key), "image/jpeg", bkt=OUTPUT_BUCKET)
            out[attr] = f"s3://{OUTPUT_BUCKET}/{base}{name}"
        return out
    except Exception:   # noqa: BLE001 - never worth a failed video
        import logging
        logging.exception("COVER_COPY_FAILED video=%s", event.get("video_id"))
        return {}


def first_video_gate(video_id: str, tl: Dict[str, Any], mp4: str, got: float) -> Optional[Dict[str, Any]]:
    """R196, engine/first_gate.py: the finished MP4 of a person's FIRST video is checked here, on disk, BEFORE it is uploaded and before the video turns COMPLETE. None = go on (not a first
    video, the checks passed, or a probe could not run: a broken check never refuses a video). Else the step's answer: `gate_retry` (the workflow plans it once more) or `gate_failed` (MarkFailed
    refunds the credit; `error.Error` becomes the failure code). The verdict and the checks stay on the row as `first_video_gate`."""
    item = get_video_item(video_id)
    if not first_gate.applies_item(item):
        return None
    attempt = int(item.get("fv_attempts") or 1)
    try:
        plan = awsio.get_json(str(item["plan_key"])) if item.get("plan_key") else {}
        target = float(plan.get("target_seconds") or 30)
        checks = first_gate.post_checks(mp4, duration=got, target_seconds=target, tl=tl, plan=plan)
    except Exception:   # noqa: BLE001 - the gate must never be the reason a video is lost
        logging.exception("FIRST_GATE_UNCHECKED video=%s", video_id)
        set_attributes(video_id, {"first_video_gate": first_gate.dumps({"stage": "video", "attempt": attempt, "action": "unchecked"})})
        return None
    verdict, rec = first_gate.post_render(checks, attempt=attempt, item=item, can_replan=bool(item.get("request_json")))
    set_attributes(video_id, {"first_video_gate": first_gate.dumps(rec), "fv_attempts": attempt})
    logging.warning("FIRST_GATE video=%s verdict=%s attempt=%s fail=%s", video_id, verdict, attempt, rec.get("fail"))
    if verdict == "regen":
        return {"video_id": video_id, "status": "GATE_RETRY", "gate_retry": True}
    if verdict == "refund":
        return {"video_id": video_id, "status": "GATE_FAILED", "gate_failed": True, "error": {"Error": first_gate.FAILURE_CODE, "Cause": ", ".join(rec.get("fail") or [])[:200]}}
    return None


def cutout_fell_back(tl: Dict[str, Any], segs: List[Dict[str, Any]]) -> bool:
    """R360: True when the timeline asked for the person cut-out (`split.cutout` key or person) and a chunk that was really rendered this run came back without it (`CUTOUT_UNAVAILABLE`: the plain panel was drawn).
    A chunk the cache returned has no render info and says nothing."""
    asked = (tl.get("split") or {}).get("cutout") in ("key", "person")
    return bool(asked and any(s.get("split") is True and not s.get("cutout") for s in segs if isinstance(s, dict) and not s.get("cached")))


def _cutout_refund(video_id: str, user_id: str, tl: Dict[str, Any], segs: List[Dict[str, Any]]) -> bool:
    """R360: the cut-out's own credit line goes back, once, when it was asked and not delivered. Through the launcher (it holds the wallet: `engine/edit_gate.call`, an `edit_op` invoke), never a wallet right on this
    function. Never raises."""
    try:
        if cutout_fell_back(tl, segs):
            from .. import edit_gate
            r = edit_gate.call({"edit_op": "cutout_refund", "user_id": user_id, "video_id": video_id})
            logging.warning("CUTOUT_REFUND video=%s answer=%s", video_id, r)
            try:   # R374: the row says it in plain words (common/making.note_view adds the line to the finished video)
                set_attributes(video_id, {"cutout_not_made": True})
            except Exception:   # noqa: BLE001
                logging.exception("CUTOUT_NOTE_FAILED video=%s", video_id)
            return True
    except Exception:   # noqa: BLE001 - money bookkeeping never loses the video
        logging.exception("CUTOUT_REFUND_FAILED video=%s", video_id)
    return False


def _illustrations_counts(video_id: str, tl: Dict[str, Any]) -> Dict[str, Any]:
    """R533 (common/illustrations_refund.py): {"illus_made": generated pictures the finished timeline shows, "illus_generated": paid for this video} for a row whose charge holds the illustrations
    line (`illus_line`); {} otherwise (no plan read, nothing written: every other video is exactly as before). Never raises."""
    try:
        item = get_video_item(video_id)
        if not int(item.get("illus_line") or 0) or not item.get("plan_key"):
            return {}
        from common import illustrations_refund
        got = illustrations_refund.made_in_video(awsio.get_json(str(item["plan_key"])), tl)
        return {"illus_made": int(got["shown"]), "illus_generated": int(got["generated"])}
    except Exception:   # noqa: BLE001 - bookkeeping never loses the video (no count: nothing is returned, the line stays charged; the log says so)
        logging.exception("ILLUSTRATIONS_COUNT_FAILED video=%s", video_id)
        return {}


def _illustrations_refund(video_id: str, user_id: str) -> None:
    """R533: the launcher (it holds the wallet: `engine/edit_gate.call`, an `edit_op` invoke) returns the unused part of the illustrations line, once. Never raises."""
    try:
        from .. import edit_gate
        r = edit_gate.call({"edit_op": "illustrations_refund", "user_id": user_id, "video_id": video_id})
        logging.info("ILLUSTRATIONS_REFUND video=%s answer=%s", video_id, r)
    except Exception:   # noqa: BLE001
        logging.exception("ILLUSTRATIONS_REFUND_CALL_FAILED video=%s", video_id)


def _dub_cost(video_id: str, event: Dict[str, Any]) -> None:
    """R365: the characters the audio step sent to Polly for the second voice (`render.audio.dub_chars`) are added to the video's own cost, once per result (`c_speech`). Never raises."""
    try:
        n = int(((event.get("render") or {}).get("audio") or {}).get("dub_chars") or 0)
        if n > 0:
            costs.add_cost(video_id, n * float(os.environ.get("TTS_POLLY_PER_CHAR_GENERATIVE", "0.00003")), part="speech")   # Polly generative list price, USD 30 per million characters
    except Exception:   # noqa: BLE001 - bookkeeping never loses the video
        logging.exception("DUB_COST_FAILED video=%s", video_id)


def _polish_row(video_id: str, event: Dict[str, Any]) -> None:
    """R378: what the audio step did with "Polish my voice" (applied, or unavailable and why: the unpolished sound was used) is kept on the video row. No charge exists, so nothing is refunded. Never raises."""
    try:
        a = (event.get("render") or {}).get("audio") or {}
        if a.get("voice_polish") in ("applied", "unavailable"):
            set_attributes(video_id, {"voice_polish": a["voice_polish"], **({"voice_polish_reason": str(a["voice_polish_reason"])[:60]} if a.get("voice_polish_reason") else {})})
    except Exception:   # noqa: BLE001
        logging.exception("VOICE_POLISH_ROW_FAILED video=%s", video_id)


def _soften_row(video_id: str, tl: Dict[str, Any], segs: List[Dict[str, Any]]) -> None:
    """R392: what the picture step did with "Soften skin" (applied, or unavailable and why: the plain recording was used) is kept on the video row. No charge exists, so nothing is refunded. Never raises."""
    try:
        if not (isinstance((tl.get("recording") or {}).get("soften"), dict) and tl["recording"]["soften"].get("on") is True):
            return
        made = [s for s in segs if isinstance(s, dict) and s.get("soften") in ("applied", "unavailable")]
        if not made:
            return
        bad = [s for s in made if s["soften"] == "unavailable"]
        set_attributes(video_id, {"soften": "unavailable" if bad else "applied", **({"soften_reason": str(bad[0].get("soften_reason") or "")[:60]} if bad else {})})
    except Exception:   # noqa: BLE001
        logging.exception("SOFTEN_ROW_FAILED video=%s", video_id)


def matte_row(segs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """R515: the v2 matte's delivery record from the chunks rendered this run: {"cutout_matte": "v2", "cutout_safety_chunks": n, "cutout_safety": first reason} when any chunk fell back to v1's mask; {} when no
    chunk used the v2 matte. Pure (tested)."""
    used = [s for s in segs if isinstance(s, dict) and s.get("cutout_matte") in ("v2", "v1_safety")]
    if not used:
        return {}
    bad = [s for s in used if s["cutout_matte"] == "v1_safety"]
    return {"cutout_matte": "v2", "cutout_safety_chunks": len(bad), **({"cutout_safety": str(bad[0].get("cutout_safety") or "")[:40]} if bad else {})}


def _matte_row(video_id: str, segs: List[Dict[str, Any]]) -> None:
    """R515: writes matte_row on the video row. Never raises."""
    try:
        row = matte_row(segs)
        if row:
            set_attributes(video_id, row)
            if row.get("cutout_safety_chunks"):
                logging.warning("CUTOUT_SAFETY_ROW video=%s chunks=%s why=%s", video_id, row["cutout_safety_chunks"], row.get("cutout_safety"))
    except Exception:   # noqa: BLE001
        logging.exception("CUTOUT_MATTE_ROW_FAILED video=%s", video_id)


def _billed(event: Dict[str, Any]) -> List[Any]:
    """[(what, gbs)] of the compute steps of this run that report their GB-seconds and are NOT render chunks (the chunks add their own, R199): (long watermarked videos) the probe, plan and mark steps."""
    out: List[Any] = []
    out += [(f"probe{p.get('k')}", float(p.get("gbs") or 0)) for p in event.get("probe") or [] if isinstance(p, dict)]
    out += [(f"mark{m.get('k')}", float(m.get("gbs") or 0)) for m in event.get("marked") or [] if isinstance(m, dict)]
    if isinstance(event.get("mark"), dict):
        out.append(("plan", float(event["mark"].get("gbs") or 0)))
    return out


POSTER_NAMES = (("own", "r{rev}_poster.jpg", "cover_uri"), ("og", "r{rev}_poster_og.jpg", "cover_og_uri"))


def make_poster(tl: Dict[str, Any], mp4: str, base: str, rev: int) -> Dict[str, str]:
    """R379: the poster is a frame of THIS finished MP4 (engine/poster_frame.py), written next to it; {cover_uri, cover_og_uri, poster_t}. Empty on any problem (copy_cover is the fallback)."""
    try:
        from .. import poster_frame
        dur = media.ffprobe_duration(mp4)
        asked = poster_frame.chosen_time(tl.get("thumbnail"), tl.get("scenes"), dur)   # R460: the creator's own choice of the poster frame (a scene or a time), None = automatic
        got = poster_frame.from_video(media.ffmpeg_bin(), mp4, dur, asked) if asked is not None else poster_frame.from_video(media.ffmpeg_bin(), mp4, dur)
        if got is None:
            return {}
        frame, t = got
        aspect = (tl.get("frame") or {}).get("aspect", "16:9")
        out = poster_frame.build(frame, str(tl.get("title") or ""), aspect=aspect, theme=str(tl.get("theme") or "midnight"), layout="scrim", contrast=bool(tl.get("text_contrast")))
        attrs: Dict[str, Any] = {"poster_t": str(t), **({"poster_chosen": "yes" if t == asked else "fallback"} if asked is not None else {})}
        for part, name, attr in POSTER_NAMES:
            awsio.put_bytes(base + name.format(rev=rev), out[part], "image/jpeg", bkt=OUTPUT_BUCKET)
            attrs[attr] = f"s3://{OUTPUT_BUCKET}/{base}{name.format(rev=rev)}"
        return attrs
    except Exception:   # noqa: BLE001 - never worth a failed video
        import logging
        logging.exception("POSTER_FAILED video=%s", tl.get("video_id"))
        return {}


def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    t_start = time.time()
    video_id, user_id = str(event["video_id"]), str(event["user_id"])
    rev, mode = int(event.get("rev", 1)), event.get("mode", "final")
    tl = awsio.get_json(event["timeline_key"])
    if rev == 1 and mode != "preview":
        making_progress.finishing(video_id)   # the Making screen: "Adding the finishing touches" (only while the video is being made; never raises)
    if rev > 1 and (not event.get("mark_fanout") or mode == "preview" or event.get("mark_failed")):   # R276: an edit with no per-segment watermark pass goes from the render straight to this step: "finishing" starts here (with the pass, the plan step said so)
        edit_progress.set_phase(video_id, "finishing")
    segs = sorted(event["render"]["segments"], key=lambda s: int(s["k"]))
    if rev == 1 and mode != "preview":
        _cutout_refund(video_id, user_id, tl, segs)
        _dub_cost(video_id, event)
        _polish_row(video_id, event)
        _soften_row(video_id, tl, segs)
        _matte_row(video_id, segs)
    if rev == 1 and mode != "preview":   # R199: the render chunks add their own compute to c_render as they finish (engine/costs, see render_chunk_handler); here the TOTAL cost is checked once more before the file is stitched and the console rows are refreshed
        costs.check_total(video_id, final=True)
        costs.add_render(video_id, sum(g for _, g in _billed(event)), token=costs.render_token(_billed(event)))   # the probe, plan and mark steps of a long watermarked video (the segments were added by their own chunks); once per result
    with tempfile.TemporaryDirectory() as tmp:
        audio_path = os.path.join(tmp, "mix.m4a")
        awsio.download(event["render"]["audio"]["key"], audio_path)
        mp4 = os.path.join(tmp, "out.mp4")
        fanned = bool(event.get("mark_fanout")) and mode != "preview"
        plan_key = (event.get("mark") or {}).get("plan_key") if isinstance(event.get("mark"), dict) else None
        if fanned and event.get("marked") and plan_key and not event.get("mark_failed"):
            # a long or 4K video whose mark was drawn per segment, in parallel (engine/segment_mark.py): this function only concatenates (stream copy), muxes the audio and adds the closing card
            from .render_chunk_handler import make_image_loader
            plan = awsio.get_json(plan_key)
            if not str(plan_key).startswith(awsio.prefix(video_id)):
                raise ValueError("bad mark plan key")
            paths = []
            for m in sorted(event["marked"], key=lambda x: int(x["k"])):
                p = os.path.join(tmp, f"seg_{int(m['k']):03d}.ts")
                awsio.download(m["key"], p)
                paths.append(p)
            segment_mark.assemble(tl, plan, paths, audio_path, mp4, image_loader=make_image_loader(video_id), tmp=tmp)
            got = media.ffprobe_duration(mp4)
            expected = float(tl["duration"]) + (segment_mark.CARD_S if plan.get("card") else 0.0)
            if abs(got - expected) > 1.0:
                raise RuntimeError(f"stitched duration {got:.2f}s != timeline {expected:.2f}s")
        else:
            paths = []
            for s in segs:
                p = os.path.join(tmp, f"seg_{int(s['k']):03d}.ts")
                awsio.download(s["key"], p)
                paths.append(p)
            media.mux_final(paths, audio_path, mp4, fps=tl["fps"])
            got = media.ffprobe_duration(mp4)
            if abs(got - float(tl["duration"])) > 1.0:
                raise RuntimeError(f"stitched duration {got:.2f}s != timeline {tl['duration']:.2f}s")
            if fanned and event.get("mark_failed"):   # the per-segment mark failed (it is retried inside the workflow first): the finished master without mark or closing card, never a lost video (as final_stage's own last fallback)
                logging.error("MARK_FANOUT_FAILED video=%s: delivering the video without the mark", video_id)
            elif tl.get("watermark"):   # the watermark and the closing card are the LAST step, on the finished watermark-free master (engine/final_stage.py; docs/WATERMARK_DECOUPLED_2026-11-28.md)
                from .render_chunk_handler import make_image_loader
                marked = os.path.join(tmp, "out_marked.mp4")
                final_stage.export(tl, mp4, audio_path, marked, draft=(mode == "preview"), image_loader=make_image_loader(video_id), tmp=tmp)
                mp4 = marked
                got = media.ffprobe_duration(mp4)
            elif final_stage.brand_card(tl) is not None:   # docs/BRAND_KIT.md: no watermark, but the creator's closing card: the segments as they are (stream copy) + the card
                from .render_chunk_handler import make_image_loader
                carded = os.path.join(tmp, "out_carded.mp4")
                final_stage.add_card(tl, paths, audio_path, carded, draft=(mode == "preview"), image_loader=make_image_loader(video_id), tmp=tmp)
                mp4 = carded
                got = media.ffprobe_duration(mp4)

        base = f"videos/{user_id}/{video_id}/"
        if mode == "preview":
            vkey = f"{base}preview_r{rev}.mp4"
            awsio.upload(mp4, vkey, "video/mp4", bkt=OUTPUT_BUCKET)
            set_attributes(video_id, {"preview_uri": f"s3://{OUTPUT_BUCKET}/{vkey}", "preview_rev": rev, "edit_state": "READY"}, remove=["edit_error", *edit_progress.ATTRS])
            return {"video_id": video_id, "status": "PREVIEW_READY", "rev": rev, "duration_s": got}

        if rev == 1:   # a person's first video is checked before anyone can see it (R196); edits (rev > 1) never are
            held = first_video_gate(video_id, tl, mp4, got)
            if held:
                return held
        gif = os.path.join(tmp, "preview.gif")
        have_gif = pipeline.preview_gif(mp4, gif, got)
        poster = make_poster(tl, mp4, base, rev)   # R379: a frame of the finished video
        vkey, gkey = f"{base}r{rev}.mp4", f"{base}r{rev}.gif"
        awsio.upload(mp4, vkey, "video/mp4", bkt=OUTPUT_BUCKET)
        if have_gif:
            awsio.upload(gif, gkey, "image/gif", bkt=OUTPUT_BUCKET)
        try:
            left_s = float(context.get_remaining_time_in_millis()) / 1000.0
        except Exception:   # noqa: BLE001 - tests and local runs have no Lambda context
            left_s = None
        if tl.get("kind") != "recording":   # (R314: a recording-led video has no scenes for the editor's list: its timeline scenes are render chunks)
            scene_posters.after_final(mp4, tl, user_id, video_id, rev, left_s)   # R260: one small and one large picture per scene for the editor's scene list, cut from this very file (unchanged scenes keep theirs); never raises

    covers = poster or copy_cover(event, base, rev)   # the chunk-0 cover (old design) only when no frame could be taken
    description = "\n\n".join(x for x in (tl.get("description", ""), _chapters_text(tl.get("chapters", []), tl.get("language", "en")), assets.credits_block(tl.get("ledger", []), tl.get("sources", []), tl.get("language", "en"))) if x)
    attrs = {
        "video_uri": f"s3://{OUTPUT_BUCKET}/{vkey}", "duration_s": int(got), "final_rev": rev, "edit_state": "READY",
        "aspect": (tl.get("frame") or {}).get("aspect", "16:9"), "resolution": (tl.get("frame") or {}).get("resolution", "1080p"),
        "youtube_description": description[:4800], "language": row_language(tl),   # the share page and its default description read the video's language from the row "title": tl.get("title") or "Untitled", "last_rendered_at": int(time.time()),
        **({"completed_at": int(time.time())} if rev == 1 else {}),   # R277: when the video FIRST finished (an edit changes `last_rendered_at`, not this): the window of the one-time experimental refund counts from it
        **({"preview_gif_uri": f"s3://{OUTPUT_BUCKET}/{gkey}"} if have_gif else {}),
        **covers,   # the designed cover (docs/SHARE_PREVIEWS_2026-11-28.md): poster in the apps and the web, og:image of a share page
    }
    try:   # this step's own compute (a long video's concatenation is minutes of a 10 GB function); once per invocation
        rid = str(getattr(context, "aws_request_id", "") or "")
        costs.add_render(video_id, (time.time() - t_start) * float(getattr(context, "memory_limit_in_mb", 0) or 0) / 1024.0, token=("fin" + rid) if rid else None)
    except Exception:   # noqa: BLE001
        pass
    if rev == 1:   # R259: the real seconds of each phase stay on the row (the daily calibration of the time estimate reads them); never raises, {} when the stamps do not allow it
        try:
            attrs.update(making_progress.actual(video_id))
        except Exception:   # noqa: BLE001
            pass
    if rev == 1:   # R533: how many generated illustrations the finished video shows (and how many were paid), on the row WITH the COMPLETE status: the launcher returns the unused part of their line
        attrs.update(_illustrations_counts(video_id, tl))
    update_status(video_id, "COMPLETE", extra_attributes=attrs)  # first render: flips status (no-op once COMPLETE)
    set_attributes(video_id, attrs, remove=["edit_error", *edit_progress.ATTRS, *making.ATTRS])   # edits: refresh the playable video on an already-COMPLETE item; the Making status is over
    if rev == 1 and "illus_made" in attrs:
        _illustrations_refund(video_id, user_id)
    return {"video_id": video_id, "status": "COMPLETE", "rev": rev, "duration_s": got}
