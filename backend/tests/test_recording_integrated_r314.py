"""R314, recording-led videos, slice 1: the PLAN half and the RENDER half together (the integration of `rec-slice1-plan` and `rec-slice1-render` on main with the R321 price floor).

Deterministic: moto, a fake translation answer, a synthetic source made by ffmpeg in a temp folder (a test pattern and a tone), invented neutral text (a talk in Spanish about baking bread,
tests/rec_helpers.py). No model, no network, no AWS, USD 0.

  1. The halves meet: an invented Transcribe document -> the words -> `recording.json` exactly as the understand step writes it (library item, `library_video_raw.original_key`) -> the real
     Plan step -> `plan_r1.json` -> the state the Beats map leaves (`beats: []`) -> the real Timeline, Render chunk and Audio steps -> `media.mux_final`. Frames, length, burned-in English
     cues, sound.
  2. Where the source lies: what the plan half writes for a library video (kept or transient) is what the render half may read; a clip that is not a whole recording never reaches the
     recording route (story video and the line that says why).
  3. The R321 price floor and the recording route compose: a recording-led video is priced per started minute of the recording, never at a look's floor; the quote carries `edit_route`,
     a sketch video that keeps no recording still carries `price_look`.
  4. The first tap: with the reading kept by the question step BEFORE the quote, the first Create goes through at the price shown; without it (what the three apps do today on a first
     tap) Create answers the existing 409 `price_changed` once and the second tap goes through.
"""
import json
import os
import re
import subprocess
import types
from decimal import Decimal

import boto3
import numpy as np
import pytest

from common import edit_intent as EI, edit_memo, library as lib, library_video_raw as raw, plans, understand as U
from engine import format_options, media
from engine import recording_plan as RP
from engine import recording_render as rr
from lv import stt as lvstt
from tests import rec_helpers as RH
from tests.test_hardening import _event, launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import A, world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import sent, video_row, wf  # noqa: F401  (fixture: wf)
from tests.test_quote_api import qev
from tests.test_recording_create_r314 import KEEP, KEEP_CLEAN, PROMPT, REC, create, quote, raw_item, rec  # noqa: F401  (fixture: rec)

FF = media.ffmpeg_bin()
USER = "11111111-aaaa-4bbb-8ccc-222222222222"
MID = "0123456789abcdef"
W, H, SECONDS = 720, 1280, 20.0
TALK = RH.BREAD_ES[:4]                                   # 16.9 s of speech in a 20 s recording
ENGLISH = "Warm bread rests on the table while the oven is hot and the kitchen stays calm for a quiet hour today".split()


def _ff(*args, binary=False):
    proc = subprocess.run([FF, "-hide_banner", *args], capture_output=True)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr.decode("utf-8", "replace")[-600:])
    return proc.stdout if binary else proc.stderr.decode("utf-8", "replace")


def _frames(path):
    return int(re.findall(r"frame=\s*(\d+)", _ff("-i", path, "-map", "0:v:0", "-c", "copy", "-f", "null", "-"))[-1])


def _frame(path, n):
    data = _ff("-loglevel", "error", "-i", path, "-vf", f"select=eq(n\\,{n})", "-fps_mode", "passthrough", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True)
    return np.frombuffer(data, np.uint8).reshape(H, W, 3).astype(np.int16)


def _luma(path, n):
    data = _ff("-loglevel", "error", "-i", path, "-vf", f"select=eq(n\\,{n})", "-fps_mode", "passthrough", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-", binary=True)
    return np.frombuffer(data, np.uint8).reshape(H, W).astype(np.int16)


def _pcm(path, sr=44100):
    return np.frombuffer(_ff("-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-", binary=True), np.int16).astype(np.float32) / 32768.0


def english(system, user, max_tokens):
    """The translation call's double: one neutral English line per cue, about as long as the line it stands for."""
    req = json.loads(user)
    rows = []
    for r in req["lines"]:
        out, i = [], r["n"]
        while len(" ".join(out)) < 0.8 * len(r["text"]):
            out.append(ENGLISH[i % len(ENGLISH)])
            i += 1
        rows.append({"n": r["n"], "text": " ".join(out).capitalize() + "."})
    return json.dumps({"lines": rows})


def quote_of(rec, **body):  # noqa: F811
    """The quote with exactly this body (the helper of the Create tests always names a library video)."""
    r = rec.launcher.handler(qev(A, body), None)
    return r["statusCode"], json.loads(r["body"])


# ================================================================================================ 1. the halves meet
@pytest.fixture
def source(tmp_path):
    p = str(tmp_path / "recording.mp4")   # 20 s, 720x1280, a moving test pattern and a 440 Hz tone
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=30:d={SECONDS:g}", "-f", "lavfi", "-i", f"sine=f=440:d={SECONDS:g}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-g", "30", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-c:a", "aac", "-b:a", "128k", p)
    return p


@pytest.fixture
def engine(aws, monkeypatch, source):
    from engine import awsio, costs, edit_progress, llm, making_progress
    from engine.handlers import plan_handler
    boto3.client("s3", region_name="us-west-2").create_bucket(Bucket="videomk.com", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    monkeypatch.setenv("READY_ASPECTS", "16:9,9:16,1:1,4:5")
    monkeypatch.setenv("READY_RESOLUTIONS", "720p,1080p")
    calls = []

    def complete(system, user, **kw):
        calls.append(kw)
        return english(system, user, kw.get("max_tokens")), {"model": kw.get("model"), "tokens_in": 400, "tokens_out": 300, "cost_usd": 0.004, "stop_reason": "end_turn"}
    monkeypatch.setattr(llm, "complete", complete)

    def never(*a, **k):
        raise AssertionError("the script planner must not run for a recording-led video")
    monkeypatch.setattr(plan_handler.v3_director, "direct", never)
    asked = []

    def presign(key, bkt=None, expires=3600):
        asked.append((bkt, key))
        return source   # the "signed link" is the local test source
    monkeypatch.setattr(awsio, "presign", presign)
    # the render functions read the original with the S3 client (a copy in /tmp), never through a link: their ffmpeg cannot look a host name up (live check, 1 Dec 2026)
    s3 = boto3.client("s3", region_name="us-west-2")
    if "media-bucket" not in [b["Name"] for b in s3.list_buckets()["Buckets"]]:
        s3.create_bucket(Bucket="media-bucket", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    s3.upload_file(source, "media-bucket", f"v/{USER}/{MID}/original.mp4")
    monkeypatch.setattr(awsio, "_s3", None)
    monkeypatch.setenv("RECORDING_CACHE_DIR", os.path.join(os.path.dirname(source), "recsrc"))
    for mod, names in ((making_progress, ("render_started", "chunk_started", "chunk_done")), (edit_progress, ("chunk_done", "set_phase"))):
        for n in names:
            monkeypatch.setattr(mod, n, lambda *a, **k: None)
    monkeypatch.setattr(edit_progress, "count_new", lambda *a, **k: 0)
    monkeypatch.setattr(costs, "check_total", lambda *a, **k: None)
    monkeypatch.setattr(costs, "add_render", lambda *a, **k: 0.0)
    aws.calls, aws.asked = calls, asked
    return aws


def recording_json():
    """`recording.json` as the understand step keeps it: the library item's facts, the place `library_video_raw.original_key` gives, the words of the Transcribe document."""
    words = lvstt.parse_transcribe(RH.transcribe_doc(TALK), word_list=True)
    item = {"kind": "video", "raw": True, "st": "ready", "ext": "mp4", "dur": SECONDS, "w": W, "h": H, "rot": 0, "aud": True, "hash": "ab" * 32}
    doc = {"schema": U.WORDS_SCHEMA, "language": words["language"], "duration_s": SECONDS, "has_speech": True, "complete": True, "text_checked": True, "words": words["word_list"]}
    assert U.words_usable(doc)
    return U.recording_doc(MID, item, lib.bucket(), raw.original_key(USER, MID, "mp4"), doc, digest_id="dg" + "0" * 30, gist="A person talks to the camera in a kitchen.")


def test_a_recording_plan_goes_through_the_plan_timeline_render_and_audio_steps_and_is_joined(engine, source, tmp_path):
    from engine import assets, awsio
    from engine.handlers import audio_handler, plan_handler, render_chunk_handler, timeline_handler
    rec_doc = recording_json()
    assert rec_doc["source"]["s3"] == {"bucket": "media-bucket", "key": f"v/{USER}/{MID}/original.mp4"} and len(rec_doc["words"]) == sum(len(s.split()) for s, _ in TALK)
    key = "generation/v2/vid-int/assets/recording.json"
    awsio.put_json(key, rec_doc)
    engine.Table("Videos").put_item(Item={"video_id": "vid-int", "user_id": USER, "status": "STARTED_PROCESSING", "credits_charged": 1})
    route = {"route": "recording", "source_id": MID, "captions": "en"}
    ev = {"user_id": USER, "video_id": "vid-int", "prompt": "Conserva mi grabación con mi propia voz y añade subtítulos en inglés", "usage_day": "2026-12-01", "target_minutes": round(SECONDS / 60, 4), "locale": "es",
          "resolution": "720p", "edit_route": route, "recording": {"key": key, "words": len(rec_doc["words"]), "has_speech": True}}

    # ---- Plan: what the state machine is handed
    out = plan_handler.handler(ev, None)
    assert out == {"video_id": "vid-int", "user_id": USER, "usage_day": "2026-12-01", "plot": {"legit": True}, "plan_key": "generation/v2/vid-int/plan_r1.json", "rev": 1, "mode": "final", "cost_field": "cost_usd", "beat_ids": []}
    assert "cut_moments" not in out                                                              # the cut step's choice (`$.cut_moments[0]` present) goes straight to the Beats map
    plan = awsio.get_json(out["plan_key"])
    caps = plan["layers"]["captions"]
    assert RP.validate(plan) == [] and plan["kind"] == "recording" and plan["beats"] == [] and plan["frame"]["aspect"] == "9:16" and (plan["frame"]["width"], plan["frame"]["height"]) == (W, H)
    assert caps["language"] == "en" and caps["from"] == "translation" and len(caps["cues"]) >= 4 and len(engine.calls) == 1 and plan["spoken_language"] == "es" and plan["duration"] == SECONDS
    assert all(set(c) == {"t0", "t1", "text"} and c["text"][0].isupper() for c in caps["cues"])
    src = plan["sources"][0]
    assert src["s3"] == rec_doc["source"]["s3"] and rr.source_ref(src, "vid-int", USER) == ("media-bucket", f"v/{USER}/{MID}/original.mp4")   # the plan half's place is one the render half may read
    with pytest.raises(rr.RecordingError):
        rr.source_ref(src, "vid-int", "99999999-aaaa-4bbb-8ccc-222222222222")                    # and only for the person whose video it is

    # ---- the Beats map over `beat_ids: []` leaves `beats: []`; Timeline
    state = {**out, "beats": []}
    res = timeline_handler.handler(state, None)
    tl = awsio.get_json(res["timeline_key"])
    assert set(res) == {"video_id", "user_id", "usage_day", "plan_key", "rev", "mode", "timeline_key", "duration", "chunks", "mark_fanout"} and res["rev"] == 1 and res["mode"] == "final"
    assert res["duration"] == pytest.approx(SECONDS) and [(c["k"], c["frames"], c["big"]) for c in res["chunks"]] == [(0, 300, False), (1, 300, False)] and res["mark_fanout"] is False
    assert tl["kind"] == "recording" and tl["sources"] == [] and assets.credits_block(tl["ledger"], tl["sources"], "en") == "" and tl["recording"]["sources"]["R1"]["probed"] is True
    assert tl["title"] == plan["title"] and tl["language"] == "en" and tl["music"] is None
    pages = tl["recording"]["captions"]["pages"]
    assert pages and " ".join(w[0] for p in pages for w in p["words"]) == " ".join(c["text"] for c in caps["cues"])   # every English word of the plan's cues is on a page, in order
    assert engine.asked and all(b == "media-bucket" and k == f"v/{USER}/{MID}/original.mp4" for b, k in engine.asked)

    # ---- Render{Chunks, Audio} with the payloads the state machine sends
    ctx = types.SimpleNamespace(memory_limit_in_mb=4096, aws_request_id="r", get_remaining_time_in_millis=lambda: 500000)
    segs = [render_chunk_handler.handler(dict(c), ctx) for c in res["chunks"]]
    assert [s["frames"] for s in segs] == [300, 300] and all(s["cached"] is False for s in segs) and segs[0]["caption_states"] >= 2 and "cover" in segs[0]
    audio = audio_handler.handler({"video_id": res["video_id"], "timeline_key": res["timeline_key"], "rev": res["rev"], "mode": res["mode"]}, ctx)
    assert audio["key"] == "generation/v2/vid-int/audio/mix_r1_final.m4a"

    # ---- the join (what Finalize does with them)
    paths = []
    for i, s in enumerate(segs):
        p = tmp_path / f"s{i}.ts"
        p.write_bytes(awsio.get_bytes(s["key"]))
        paths.append(str(p))
    (tmp_path / "a.m4a").write_bytes(awsio.get_bytes(audio["key"]))
    final = str(tmp_path / "final.mp4")
    media.mux_final(paths, str(tmp_path / "a.m4a"), final, fps=tl["fps"])
    assert _frames(final) == 600 == int(SECONDS * 30)
    assert abs(media.ffprobe_duration(final) - float(tl["duration"])) < 1 / 30
    probe = subprocess.run([FF, "-hide_banner", "-v", "error", "-xerror", "-i", final, "-f", "null", "-"], capture_output=True)
    assert probe.returncode == 0 and not probe.stderr.strip()                                   # plays through, across the chunk join

    # captions: the English cue is burned into the caption band; the rest of the picture is the recording's own frame at the same time
    strip = rr.CaptionStrip(tl, pages, (W, H))
    band = slice(strip.y, strip.y + strip.h)
    outside = np.r_[0:strip.y - 4, strip.y + strip.h + 4:H]
    page = pages[0]
    n = int(round((float(page["t0"]) + min(float(page["t1"]), float(page["t0"]) + 1.6)) / 2 * 30))
    got, own = _frame(final, n), _frame(source, n)
    box = np.abs(got[band] - own[band]).sum(axis=2) > 90
    assert box.sum() > 8000                                                                      # a caption box over the picture (one short line is about a sixth of the band)
    white = lambda f: int((f[band].min(axis=2) > 215).sum())   # noqa: E731
    assert white(got) > 150                                                                      # its white words
    assert np.abs(_luma(final, n)[outside] - _luma(source, n)[outside]).mean() < 2.0             # nothing else was drawn on the recording: outside the band it is the source's frame, level for level
    quiet = int(18.6 * 30)                                                                       # after the last cue, before the closing fade: no caption
    assert float(pages[-1]["t1"]) < 18.0 and np.abs(_luma(final, quiet)[band] - _luma(source, quiet)[band]).mean() < 2.0
    rows = np.nonzero(box.sum(axis=1) > 0.2 * W)[0]
    assert rows.size and rows.min() > 2 and rows.max() < strip.h - 1                             # the box sits inside the band (the 9:16 safe area)

    # sound: the person's own sound, whole
    text = subprocess.run([FF, "-hide_banner", "-i", final], capture_output=True).stderr.decode("utf-8", "replace")
    assert "Audio: aac" in text and "44100 Hz, stereo" in text
    x = _pcm(final)
    assert abs(len(x) / 44100.0 - SECONDS) < 0.08
    win = 2205
    rms = np.array([np.sqrt(np.mean(x[i:i + win] ** 2)) for i in range(0, len(x) - win, win)])
    assert rms[2:-6].min() > 0.02 and rms[2:-6].min() > 0.5 * rms[2:-6].max()                    # no gap anywhere, also not at 10.0 s where the chunks meet
    seg = x[int(9.0 * 44100):int(11.0 * 44100)]
    assert float(np.fft.rfftfreq(len(seg), 1 / 44100.0)[np.argmax(np.abs(np.fft.rfft(seg)))]) == pytest.approx(440, abs=3)

    # the row: what the list and the editor read
    item = engine.Table("Videos").get_item(Key={"video_id": "vid-int"})["Item"]
    assert item["plan_kind"] == "recording" and int(item["n_beats"]) == 0 and float(item["c_script"]) == pytest.approx(0.004)


# ================================================================================================ 2. where the source lies
def test_what_the_understand_step_writes_is_a_place_the_render_half_reads_for_every_container(monkeypatch):
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    for ext in raw.EXT_TYPE:                                                                     # every container the library stores an original in
        key = raw.original_key(USER, MID, ext)
        doc = U.recording_doc(MID, {"dur": 30.0, "w": 720, "h": 1280, "aud": True}, lib.bucket(), key, {"language": "es-ES", "words": [[0.5, 0.9, "Hola.", "S1"]]})
        assert rr.source_ref(RP.source_of(doc), "vid", USER) == ("media-bucket", key)
    assert lib.USER_RE.match(USER) and rr._LIB_KEY.match(raw.original_key(USER, MID, "mov")).group(1) == USER and lib.ID_RE.pattern == r"^[0-9a-f]{16}$"
    clip = {"id": "R1", "s3": {"bucket": "vidup-bucket", "key": f"clips/{USER}/abcdef/clip.mp4"}}   # a prepared clip is not an original: the render half would refuse it ...
    with pytest.raises(rr.RecordingError):
        rr.source_ref(clip, "vid", USER)


def test_a_clip_that_is_not_a_whole_recording_never_takes_the_recording_route(rec):
    """... so the route must never send one: only a library video stored whole (`raw`) with its original is a recording. Anything else is today's story video and one calm line."""
    import quote_api
    facts = quote_api.Facts()
    facts.videos.append({"id": "c1", "origin": "clip", "source_s": 12.0, "used_s": 6.0, "ready": True})     # a short phone clip (vidup): no `whole`
    r = quote_api.edit_route(KEEP, facts, {"captions": True}, {}, fixed_s=None, understands=True)
    assert r["route"] == EI.ROUTE_STORY and r["note"] == "from_library" and r["source_id"] is None
    facts.videos[0].update(origin="declared", id="declared1")                                                # still uploading: not known to be whole yet
    assert quote_api.edit_route(KEEP, facts, {"captions": True}, {}, fixed_s=None, understands=True)["route"] == EI.ROUTE_STORY
    # at Create: a ready phone clip (vidup bucket, `video_assets`) with "keep my recording": today's video and the line, the request is not refused and nothing is routed as a recording
    from tests.test_media_videos import make_clip
    cid = make_clip(A, seed="short-phone-clip")
    code, q = quote_of(rec, prompt=PROMPT, target_minutes="auto", video_assets=[cid])
    edit_memo.put(A, PROMPT, KEEP)
    code2, q2 = quote_of(rec, prompt=PROMPT, target_minutes="auto", video_assets=[cid])
    assert code == code2 == 200 and q2["credits"] == q["credits"] and q2["minutes"] == q["minutes"] and q2["edit_route"] == {"route": "story", "note": "from_library"}   # the same price with and without the reading
    code, body = create(rec, library=(), video_assets=[cid], price_token=q["price_token"])
    st = sent(rec)
    row = video_row(rec, st["video_id"])
    assert code == 202 and body["note"] == "To keep the whole recording, add it from My media." and "edit_route" not in body and "edit_route" not in st and "understand_media" not in st
    assert row["edit_route"] == {"route": "story", "note": "from_library"} and row["rec_note"] == "from_library" and [c["clip"] for c in st["video_assets"]] == [cid]


# ================================================================================================ 3. the price floor (R321) and the recording route
def test_a_recording_led_video_is_priced_by_its_length_never_at_a_looks_floor(rec, monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    plans.set_config({"price_floor": "on"})

    def ask(**body):
        return quote_of(rec, **body)
    try:
        edit_memo.put(A, PROMPT, KEEP)                                                           # the question step read the request
        code, q = quote(rec, look="whiteboard")                                                  # the picker says sketch, the words say "keep my recording": the recording wins the video, and the price
        assert code == 200 and q["edit_route"] == {"route": "recording"} and q["minutes"] == 1.4177 and q["credits"] == 2 and "price_look" not in q and q["auto"]["reason"] == "recording"
        code, body = create(rec, look="whiteboard", price_token=q["price_token"])
        st = sent(rec)
        assert code == 202 and st["edit_route"]["route"] == "recording" and int(video_row(rec, st["video_id"])["credits_charged"]) == 2
        other = "Explain how tides work as a whiteboard video"
        code, q2 = ask(prompt=other, look="whiteboard", target_minutes=1)     # no recording kept: the sketch floor and its name, and no route
        assert code == 200 and q2["price_look"] == "whiteboard" and q2["credits"] == 3 and "edit_route" not in q2
        edit_memo.put(A, other + " with my own voice", {"spine": "recording", "voice": "own"})
        code, q3 = ask(prompt=other + " with my own voice", look="whiteboard", target_minutes=1)   # asked to keep a recording but none attached: a story video, the sketch price, and the line
        assert code == 200 and q3["price_look"] == "whiteboard" and q3["credits"] == 3 and q3["edit_route"] == {"route": "story", "note": "attach"} and q3["edit_note"]
    finally:
        plans.set_config(None)


# ================================================================================================ 4. the first tap
def test_with_the_question_step_before_the_quote_the_first_create_goes_through_at_the_price_shown(rec, monkeypatch):
    import video_brief
    monkeypatch.setenv("SAFETY_TABLE", "")
    r = video_brief.handler({"pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}, "body": json.dumps({"prompt": PROMPT, "options": {}, "library_media": [REC]})}, None,
                            ask=lambda system, user: json.dumps({"block": None, "unsupported": None, "look": None, "edit": KEEP, "questions": []}))
    assert r["statusCode"] == 200 and edit_memo.get(A, PROMPT) == (True, KEEP_CLEAN)
    code, q = quote(rec)
    assert code == 200 and q["credits"] == 2 and q["edit_route"] == {"route": "recording"}
    code, body = create(rec, price_token=q["price_token"])                                       # Create's own check answers nothing here: the kept reading is the one it uses
    assert code == 202 and body["edit_route"] == {"route": "recording"} and int(video_row(rec, sent(rec)["video_id"])["credits_charged"]) == 2
    code, q_fixed = quote(rec, target_minutes=2)                                                 # a fixed length longer than the recording: shown at 2 minutes or at the recording's, charged the recording's
    assert code == 200 and q_fixed["edit_route"] == {"route": "recording"} and q_fixed["credits"] == 2


def test_the_order_the_apps_use_today_costs_one_price_changed_and_the_second_tap_goes_through(rec, monkeypatch):
    """Web, iOS and Android (read 1 Dec 2026): the quote is asked while the form changes, the question step only on the Create tap, and Create is sent with the token of the quote already on
    screen. So on the FIRST tap of a recording longer than the Auto length the token is a story price: the existing 409 `price_changed` (nothing charged), the app asks the quote again and
    the second tap goes. A recording that costs no more than the story price shown never sees it."""
    import video_brief
    monkeypatch.setenv("SAFETY_TABLE", "")
    code, q0 = quote(rec)                                                                        # while typing: no reading yet
    assert code == 200 and q0["credits"] == 1 and "edit_route" not in q0
    video_brief.handler({"pathParameters": {"user_id": A}, "headers": {}, "requestContext": {"authorizer": {"claims": {"sub": A}}}, "body": json.dumps({"prompt": PROMPT, "options": {}, "library_media": [REC]})}, None,
                        ask=lambda system, user: json.dumps({"block": None, "unsupported": None, "look": None, "edit": KEEP, "questions": []}))   # the tap: the question step, then Create with the old token
    code, body = create(rec, price_token=q0["price_token"])
    assert code == 409 and body["code"] == "price_changed" and body["credits"] == 2 and body["quoted"] == 1 and rec.launcher.fake.calls == []
    code, q1 = quote(rec)                                                                        # every app asks the quote again on that answer
    code, body = create(rec, price_token=q1["price_token"])
    assert q1["credits"] == 2 and code == 202 and int(video_row(rec, sent(rec)["video_id"])["credits_charged"]) == 2
    # a recording no longer than the story length shown: the first tap goes (12 s against a 30 s Auto video, one credit both ways)
    short_words = "Keep my short recording as the video with my own voice"
    code, s0 = quote(rec, library=("cd" * 8,), prompt=short_words)
    rec.read({"spine": "recording", "voice": "own"})
    code2, body = create(rec, library=("cd" * 8,), prompt=short_words, price_token=s0["price_token"])
    assert code == 200 and s0["credits"] == 1 and code2 == 202 and body["edit_route"] == {"route": "recording"} and int(video_row(rec, sent(rec)["video_id"])["credits_charged"]) == 1


# ================================================================================================ 5. a dub read by mistake
def test_a_request_for_translated_subtitles_read_as_a_dub_still_gets_the_right_subtitles_and_a_calm_line():
    media_ = {"videos": [{"id": REC, "duration": 85.0, "has_audio": True, "raw": True}], "photos": 0, "understands": True}
    wrong = EI.clean({"spine": "recording", "voice": "own", "captions": {"language": "en"}, "dub": {"language": "en"}})   # eval #8 at Create: the subtitles AND a dub
    r = EI.resolve(wrong, {"length_s": None, "captions": True, "deck": None, "first_video": False}, media_)
    assert r["route"] == EI.ROUTE_RECORDING and r["layers"]["captions"] == {"language": "en"} and r["note"] == "dub_later" and r["length_s"] == 85.0
    assert EI.note_text("dub_later", "en") == "A second voice is not available yet; subtitles were added." and "no está disponible" in EI.note_text("dub_later", "es")
    only_dub = EI.clean({"dub": {"language": "en"}})                                             # eval #9: a dub with no spine named keeps the recording
    r2 = EI.resolve(only_dub, {"length_s": None, "captions": False, "deck": None, "first_video": False}, media_)
    assert EI.wants_recording(only_dub) and r2["route"] == EI.ROUTE_RECORDING and r2["layers"]["captions"] == {"language": "en"} and r2["note"] == "dub_later"
