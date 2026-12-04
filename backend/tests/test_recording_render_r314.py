"""R314, recording-led videos, slice 1, the render half (engine/recording_render.py; contract and decisions: docs/RECORDING_LED_SLICE1_RENDER.md).

Deterministic: no AWS, no model, no network. The sources are synthetic (a test pattern and tones made by ffmpeg in a temp folder); every caption text is invented neutral text.

What is proved here:
  * today's plans are untouched: the timelines, chunk plans and chunk timelines of 22 saved fixture plans hash to what the code before this work gave; the encoder and mix commands are
    byte for byte what they were;
  * a recording plan becomes a timeline of `recording` chunks cut on the spine, with a time mapping that holds for a spine of several entries (trims);
  * a recording chunk is ONE ffmpeg command with exactly the encoder arguments of every other segment, and the segment it writes carries the same SPS and PPS as a segment of the Python frame
    renderer: the two are joined by the real join code and play through (frames, duration within a frame, no decode error);
  * the caption strip is drawn by the engine's own caption code (box, alpha, word highlight), wraps, stays in the safe area and never shows more than two lines;
  * the picture under and around the captions is the source's (seek exact to the frame, rotation honoured, full range and BT.601 brought to BT.709 limited, HDR tone-mapped);
  * the sound is one continuous cut that follows the spine, in the final mix's format and loudness, with no dip where two chunks meet;
  * the later stages (cover, watermark and closing card, first-video gate, editor, recovery) work with a recording timeline.
"""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import types

import numpy as np
import pytest

from engine import final_stage as fs
from engine import first_gate, format_options, media, pipeline
from engine import recording_render as rr
from engine import segment_mark, watermark_spec as ws
from engine.frame import Frame
from engine.scenes import captions as cap_mod
from engine.theme import get_theme
from engine.timeline import build_timeline, chunk_plan, chunk_timeline, end_card_timeline
from engine.handlers.timeline_handler import plan_chunks

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
FF = media.ffmpeg_bin()
WORDS_TEXT = "This is a neutral line of test words about a quiet street and a small shop that opens early every day."
LONG_ES = "Esta es una frase neutral y bastante larga sobre un huerto pequeño, donde los tomates crecen despacio y nadie tiene prisa por recogerlos antes de tiempo."


# ----------------------------------------------------------------------------- helpers
def _ff(*args, binary=False, check=True):
    proc = subprocess.run([FF, "-hide_banner", *args], capture_output=True)
    if check and proc.returncode != 0:
        raise AssertionError(proc.stderr.decode("utf-8", "replace")[-600:])
    return proc.stdout if binary else proc.stderr.decode("utf-8", "replace")


def _frames(path):
    """How many video frames a file holds (packets counted by a stream copy)."""
    text = _ff("-i", path, "-map", "0:v:0", "-c", "copy", "-f", "null", "-")
    return int(re.findall(r"frame=\s*(\d+)", text)[-1])


def _decode_ok(path):
    proc = subprocess.run([FF, "-hide_banner", "-v", "error", "-xerror", "-i", path, "-f", "null", "-"], capture_output=True)
    return proc.returncode == 0 and not proc.stderr.strip()


def _frame(path, n, size):
    """Frame number `n` of a file as an (h, w, 3) RGB array."""
    raw = _ff("-loglevel", "error", "-i", path, "-vf", f"select=eq(n\\,{n})", "-fps_mode", "passthrough", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True)
    return np.frombuffer(raw, np.uint8).reshape(size[1], size[0], 3).astype(np.int16)


def _luma(path, n, size):
    """The luma plane of frame `n` (no colour matrix involved: a source that says BT.709 and a segment that says nothing compare value for value)."""
    raw = _ff("-loglevel", "error", "-i", path, "-vf", f"select=eq(n\\,{n})", "-fps_mode", "passthrough", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-", binary=True)
    return np.frombuffer(raw, np.uint8).reshape(size[1], size[0]).astype(np.int16)


def _pcm(path, sr=44100):
    raw = _ff("-loglevel", "error", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-", binary=True)
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def _speech_cue(t0=0.6, step=0.42, text=WORDS_TEXT):
    toks = text.split()
    words = [[w, round(t0 + i * step, 3), round(t0 + i * step + step * 0.85, 3)] for i, w in enumerate(toks)]
    return {"t0": t0, "t1": round(words[-1][2] + 0.1, 3), "text": text, "words": words}


def _plan(duration=85.06, size=(2160, 3840), aspect="9:16", resolution="1080p", spine=None, captions=None, has_audio=True, **extra):
    return {"kind": "recording", "title": "A note from the garden", "language": "en", "theme": "midnight", "frame": {"aspect": aspect, "resolution": resolution},
            "sources": [{"id": "R1", "s3": {"bucket": "media-bucket", "key": "v/user-1/0123456789abcdef/original.mp4"}, "duration": duration, "w": size[0], "h": size[1], "rotation": 0,
                         "has_audio": has_audio, "language": "es"}],
            "spine": spine or [{"src": "R1", "src_start": 0.0, "src_end": duration, "out_start": 0.0, "out_end": duration}],
            "layers": {"captions": captions} if captions else {}, **extra}


def _tl(plan, probe_fn=None):
    frame = format_options.frame_of(plan)
    tl = rr.build_timeline(plan, video_id="vid", fps=30, width=frame["width"], height=frame["height"], frame=frame, probe_fn=probe_fn)
    tl["frame"] = frame
    return tl


# ============================================================================= 1. nothing changes for today's plans
GOLDEN = {   # sha256 of {timeline, chunk plans (final and draft), every chunk timeline, plan_chunks} computed with the code of origin/main 50472bbd, before this work
    "clip_led/mattia_plan_r1.json": "c5679a878ac5d392", "first_video/moon_v3_30s_9x16.plan.json": "a80601a2940295e7", "first_video/rainbow_v3_30s_9x16.plan.json": "e31a3f67a18c3b3a",
    "first_video/sky_v3_30s_9x16.plan.json": "287b52706bedf75e", "first_video/sleep_v3_30s_9x16.plan.json": "175aa070201d7ff2", "first_video/vaccines_v3_30s_9x16.plan.json": "f7c67564fcaeda3b",
    "plans/cartoon_sea_lighthouse_9x16.json": "294105f274eb99bb", "plans/fr_sea_salt_plan.json": "094571581790c27f", "plans/pl_rainbow_wb_plan.json": "5a6add3b97fc291e",
    "plans/pt_moon_phases_plan.json": "52c97f896acb3948", "plans/self_evolving_boards_beats.json": "91ec6f8d73bbc87c", "v3/live_en_3min_plan.json": "b4a6899f22b84c87",   # was 1654ddd2a7fce019: R376 (commit 37a86a98) writes `card_style` into the timeline of a video that has an `icons` scene (this one has two) and into that chunk's hash; nothing else differs (compared key by key, 3 Dec 2026)
    "v3/live_wp7_en_lighthouse_3min.plan.json": "9169920f11ef5e2d", "v3/live_wp7_es_vacunas_916_whiteboard.plan.json": "b9e6bfef077c3ecc", "whiteboard_boards/langfix_fi.json": "3b3dc69217ebec79",
    "whiteboard_boards/langfix_fr.json": "80ce8dc3d19875da", "whiteboard_boards/langfix_nl.json": "06c85fedbe1f5939", "whiteboard_boards/langfix_pl.json": "7b61c05e78e3b952",
    "whiteboard_boards/langfix_pt.json": "b292c575da7bb2ce", "whiteboard_plans/es_vacuna_916_r2.json": "6f1f01cda29d2f8f", "whiteboard_plans/fr_sea_salt_r2.json": "d221a4a9dbd4b46f",
    "whiteboard_plans/vaccine_es_916_qa_2026-11-28.json": "4746e7b71d2bc611",
}


def _beat_digest(plan):
    infos = []
    for i, b in enumerate(plan["beats"]):
        m = b.get("media") or {}
        dur = float(m.get("duration") or round(0.38 * max(1, len(str(b.get("narration") or "").split())) + 0.5, 3))
        infos.append({"duration": dur, "asset": m.get("asset"), "clip_asset": m.get("clip_asset"), "user_clip": m.get("user_clip"), "gallery": m.get("gallery"), "credit": m.get("credit"),
                      "audio_key": m.get("audio_key") or f"generation/v2/vid/audio/b{i}.wav", "silent": bool(m.get("silent")), "element": m.get("element"), "element_failed": bool(m.get("element_failed"))})
    frame = format_options.frame_of(plan)
    tl = build_timeline(plan, infos, video_id="vid", fps=30, width=frame["width"], height=frame["height"])
    tl["frame"] = frame
    chunks = chunk_plan(tl, 10)
    blob = json.dumps({"tl": tl, "chunks": chunks, "draft": chunk_plan(tl, 10, draft=True), "ct": [chunk_timeline(tl, c["lo"], c["hi"]) for c in chunks], "pc": plan_chunks(tl, "final")},
                      sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


@pytest.mark.parametrize("name", sorted(GOLDEN))
def test_the_timeline_and_chunks_of_a_saved_beat_plan_are_what_they_were(name):
    plan = json.load(open(os.path.join(FIX, name), encoding="utf-8"))
    plan = plan["plan"] if isinstance(plan.get("plan"), dict) else plan
    assert "kind" not in plan
    assert _beat_digest(plan) == GOLDEN[name]


def _captured_commands():
    got, out = {}, {}

    class P:
        def __init__(self, cmd, **kw):
            got["enc"] = cmd[1:]
            self.stdin = types.SimpleNamespace(write=lambda b: None, close=lambda: None)
            self.stderr = types.SimpleNamespace(read=lambda: b"")

        def wait(self):
            return 0

    real_popen, real_run = subprocess.Popen, subprocess.run
    subprocess.Popen = P
    try:
        for name, kw in (("hd", dict(width=1080, height=1920, fps=30, start_time=0.0, gop=60)), ("uhd", dict(width=3840, height=2160, fps=30, start_time=0.0, gop=60, **media.encode_settings(3840, 2160))),
                         ("draft", dict(width=540, height=960, fps=30, start_time=0.0, gop=60, crf=28, preset="ultrafast"))):
            media.encode_segment(iter([b"x"]), "out.ts", **kw)
            out["enc_" + name] = list(got["enc"])

        def fake_run(cmd, **kw):
            if "mix" not in got:   # the FIRST ffmpeg call of a mix (a levelled mix is then measured and levelled by further calls); the staging file's random name is replaced
                got["mix"] = ["STAGE.wav" if os.path.dirname(str(c)) == tempfile.gettempdir() and str(c).endswith(".wav") else c for c in cmd[1:]]
            return types.SimpleNamespace(returncode=0, stderr="")

        subprocess.run = fake_run
        for name, a, kw in (("full", ("n.wav", "m.wav", "s.wav", "o.m4a"), dict(duration=31.25, music_volume=0.2, swells=[(3.0, 7.5)], loudness_lufs=-14.0, clip_wav="c.wav")),
                            ("plain", ("n.wav", None, "s.wav", "o.m4a"), dict(duration=12.0, loudness_lufs=-14.0)), ("noloud", ("n.wav", "m.wav", None, "o.m4a"), dict(duration=12.0))):
            got.pop("mix", None)
            media.mix_audio(*a, **kw)
            out["mix_" + name] = list(got["mix"])
    finally:
        subprocess.Popen, subprocess.run = real_popen, real_run
    return out


def test_the_encoder_and_mix_commands_of_every_other_video_are_byte_for_byte_what_they_were():
    want = {"enc_hd": "c68cb7f947eb2e45", "enc_uhd": "8d23297482b4c673", "enc_draft": "58cd6fc03127a0d6", "mix_full": "f4d07cbd6203b5bf", "mix_plain": "68aa5b6df91e91cf", "mix_noloud": "04f4bfc470b74ed0"}
    got = {k: hashlib.sha256(json.dumps(v).encode()).hexdigest()[:16] for k, v in _captured_commands().items()}   # digests of origin/main 50472bbd, except mix_full and mix_plain: R-eng-fixes made the loudness levelling two-pass (mix to PCM, measure, linear gain, AAC), so a levelled mix now has this first command; mix_noloud and the encoders are unchanged
    assert got == want
    assert media.loudness_filter(-14.0) == "loudnorm=I=-14:TP=-1.5:LRA=11,aresample=44100"


# ============================================================================= 2. encoder arguments
@pytest.mark.parametrize("size,draft", [((1080, 1920), False), ((720, 1280), False), ((3840, 2160), False), ((540, 960), True)])
def test_a_recording_chunk_is_encoded_with_exactly_the_arguments_of_every_other_segment(size, draft):
    enc = media.encode_settings(size[0], size[1], draft)
    shared = media.segment_encoder_args(gop=60, crf=enc["crf"], preset=enc["preset"], extra=enc["extra"], start_time=0.0)
    kw = dict(width=size[0], height=size[1], fps=30, start_time=0.0, gop=60, crf=enc["crf"], preset=enc["preset"], extra=enc["extra"])
    got = {}

    class P:
        def __init__(self, cmd, **k):
            got["cmd"] = cmd
            self.stdin = types.SimpleNamespace(write=lambda b: None, close=lambda: None)
            self.stderr = types.SimpleNamespace(read=lambda: b"")

        def wait(self):
            return 0

    real = subprocess.Popen
    subprocess.Popen = P
    try:
        media.encode_segment(iter([b"x"]), "py.ts", **kw)
    finally:
        subprocess.Popen = real
    py = got["cmd"]
    rec = rr.segment_command("src.mp4", "rec.ts", {"src_start": 12.5, "frames": 300, "fit": "fill"}, size, draft=draft, strip=(0, 100, size[0], 40), tags={k: "unknown" for k in ("range", "colorspace", "color_primaries", "color_trc")})
    assert py[py.index("-c:v"):-1] == shared == rec[rec.index("-c:v"):-1]              # from -c:v to -f mpegts, the same list
    assert rec[-1] == "rec.ts" and rec.count("-i") == 2 and rec[rec.index("-ss") + 1] == "12.500000" and rec.index("-ss") < rec.index("-i")   # ONE command: seek in the original, the strip on stdin
    assert rec[rec.index("-frames:v") + 1] == "300" and "-an" in rec
    assert "libx264" in shared and "-crf" in shared and shared[-2:] == ["-f", "mpegts"]


# ============================================================================= 3. the spine and its time mapping
def test_the_spine_is_put_on_the_frame_grid_and_time_maps_both_ways_through_several_entries():
    sources = {"R1": {"duration": 85.06}, "R2": {"duration": 30.0}}
    planned = [{"src": "R1", "src_start": 2.0, "src_end": 12.02, "out_start": 0.0, "out_end": 10.02},      # a trim at the start
               {"src": "R1", "src_start": 40.0, "src_end": 85.5, "out_start": 10.02, "out_end": 55.52},    # a jump, and an end past the source: clipped to 85.06
               {"src": "R2", "src_start": 5.0, "src_end": 5.01, "out_start": 55.52, "out_end": 55.53},     # shorter than a frame: dropped
               {"src": "R2", "src_start": 0.0, "src_end": 4.0, "out_start": 55.53, "out_end": 59.53}]
    sp = rr.quantize_spine(planned, sources)
    assert [e["frames"] for e in sp] == [300, 1351, 120]                       # 10.02 s -> 300 frames (down), 45.06 s -> 1351 frames (down), 4 s -> 120
    assert [e["f0"] for e in sp] == [0, 300, 1651] and sp[-1]["out_end"] == pytest.approx(1771 / 30, abs=1e-5)
    for a, b in zip(sp, sp[1:]):
        assert a["out_end"] == b["out_start"]                                  # contiguous: frames sum exactly
    assert all(e["src_end"] <= sources[e["src"]]["duration"] + 1e-6 for e in sp)   # nothing past the end of a source is read
    assert rr.src_time(sp, 0.0) == ("R1", 2.0) and rr.src_time(sp, 9.5) == ("R1", pytest.approx(11.5))
    assert rr.src_time(sp, 10.0) == ("R1", pytest.approx(40.0)) and rr.src_time(sp, 30.0) == ("R1", pytest.approx(60.0))
    assert rr.src_time(sp, 56.0)[0] == "R2" and rr.src_time(sp, 56.0)[1] == pytest.approx(56.0 - 1651 / 30)
    assert rr.src_time(sp, 999.0) == ("R2", pytest.approx(4.0))
    assert rr.out_time(sp, "R1", 2.0) == pytest.approx(0.0) and rr.out_time(sp, "R1", 60.0) == pytest.approx(30.0)
    assert rr.out_time(sp, "R1", 20.0) is None and rr.out_time(sp, "R1", 1.0) is None       # cut away
    assert rr.out_time(sp, "R2", 1.0) == pytest.approx(1651 / 30 + 1.0)
    for t in (0.0, 3.3, 9.99, 10.0, 25.0, 55.0, 55.1, 58.0):                    # out -> src -> out is the identity inside the video
        sid, ts = rr.src_time(sp, t)
        assert rr.out_time(sp, sid, ts) == pytest.approx(t, abs=1e-6)
    # a time written against the plan's own out clock lands on the quantized one: same entry, same offset
    assert rr.retime(5.0, planned[:2] + planned[3:], sp) == pytest.approx(5.0)
    assert rr.retime(12.02, planned[:2] + planned[3:], sp) == pytest.approx(10.0 + 2.0)
    assert rr.retime(56.53, planned[:2] + planned[3:], sp) == pytest.approx(1651 / 30 + 1.0)
    with pytest.raises(rr.RecordingError):
        rr.quantize_spine([{"src": "R9", "src_start": 0, "src_end": 5}], sources)
    with pytest.raises(rr.RecordingError):
        rr.quantize_spine([], sources)


# ============================================================================= 4. the timeline of a recording plan
def test_the_owners_case_becomes_recording_chunks_of_about_ten_seconds():
    tl = _tl(_plan(captions={"language": "en", "from": "translation", "cues": [{"t0": 1.0, "t1": 6.0, "text": "A first neutral line."}, {"t0": 42.0, "t1": 47.0, "text": "A second neutral line."}]}))
    assert tl["kind"] == "recording" and tl["fps"] == 30 and (tl["width"], tl["height"]) == (1080, 1920) and tl["music"] is None and tl["captions"] is True
    sc = tl["scenes"]
    assert [s["props"]["frames"] for s in sc] == [300] * 8 + [151]              # 85.06 s -> 2551 frames (never past the end of the source): 8 x 10 s + 5.03 s
    assert tl["duration"] == pytest.approx(2551 / 30) and sum(s["duration"] for s in sc) == pytest.approx(tl["duration"])
    assert all(s["type"] == "recording" and s["silent"] and s["audio_key"] is None and s["words"] == [] and s["transition"] == "none" for s in sc)
    assert [s["props"]["src_start"] for s in sc] == [pytest.approx(10.0 * i) for i in range(9)] and all(s["props"]["fit"] == "fill" for s in sc)   # a portrait source fills a 9:16 frame
    assert "beats" not in tl and tl["recording"]["sources"]["R1"]["s3"]["key"].startswith("v/user-1/")
    big, chunks = plan_chunks(tl, "final")
    assert big is False and [c["frames"] for c in chunks] == [300] * 8 + [151] and [(c["lo"], c["hi"]) for c in chunks] == [(i, i + 1) for i in range(9)]
    assert len({c["hash"] for c in chunks}) == 9 and all(re.fullmatch(r"[0-9a-f]{24}", c["hash"]) for c in chunks) and all("f0" not in c for c in chunks)
    assert chunk_plan(tl, 10) == chunks and [c["hash"] for c in chunk_plan(tl, 10, draft=True)] != [c["hash"] for c in chunks]
    # the caption pages a chunk does not show are not in its name: changing the second cue re-renders chunk 4 only
    tl2 = _tl(_plan(captions={"language": "en", "from": "translation", "cues": [{"t0": 1.0, "t1": 6.0, "text": "A first neutral line."}, {"t0": 42.0, "t1": 47.0, "text": "Another wording here."}]}))
    changed = [i for i, (a, b) in enumerate(zip(chunks, plan_chunks(tl2, "final")[1])) if a["hash"] != b["hash"]]
    assert changed == [4]
    ct = chunk_timeline(tl, 4, 5)
    assert ct["kind"] == "recording" and ct["t0"] == pytest.approx(40.0) and ct["outro"] is False and len(ct["recording"]["captions"]["pages"]) == 1 and ct["scenes"][0]["start"] == 0.0
    assert chunk_timeline(tl, 8, 9)["outro"] is True and chunk_timeline(tl, 0, 1)["recording"]["captions"]["pages"][0]["words"][0][0] == "A"
    assert segment_mark.spans(tl) == [{"k": i, "s": 300 * i, "n": 300 if i < 8 else 151} for i in range(9)]   # the per-segment watermark pass finds the same chunks


def test_chunk_lengths_short_recordings_4k_and_trims():
    assert [s["props"]["frames"] for s in _tl(_plan(duration=12.0))["scenes"]] == [360]            # no sliver: a 2 s tail joins the chunk before it
    assert [s["props"]["frames"] for s in _tl(_plan(duration=14.0))["scenes"]] == [300, 120]
    assert [s["props"]["frames"] for s in _tl(_plan(duration=3.0))["scenes"]] == [90]
    four_k = _tl(_plan(duration=20.0, resolution="2160p"))
    assert [s["props"]["frames"] for s in four_k["scenes"]] == [180, 180, 240] and plan_chunks(four_k, "final")[0] is True and plan_chunks(four_k, "preview")[0] is False
    trims = _tl(_plan(spine=[{"src": "R1", "src_start": 5.0, "src_end": 20.0, "out_start": 0.0, "out_end": 15.0}, {"src": "R1", "src_start": 50.0, "src_end": 62.0, "out_start": 15.0, "out_end": 27.0}]))
    assert [(s["props"]["src_start"], s["props"]["frames"], s["start"]) for s in trims["scenes"]] == [(5.0, 300, 0.0), (15.0, 150, 10.0), (50.0, 360, 15.0)]   # a chunk never crosses a cut
    with pytest.raises(ValueError):
        _tl({**_plan(), "spine": [{"src": "R1", "src_start": 5.0, "src_end": 5.0}]})
    with pytest.raises(rr.RecordingError):
        rr.build_timeline({"beats": []}, video_id="v")


def test_the_later_stages_take_a_recording_timeline():
    wm = {"mode": "videomk", "style": "lockup", "presence": "moments", "end_card": True, "position": "auto", "size": "small", "opacity": ws.DEFAULT_OPACITY}
    tl = _tl(_plan(watermark=wm))
    assert tl["watermark"]["windows"] and all(0 < a < b < tl["duration"] for a, b in tl["watermark"]["windows"])     # the mark's appearances are worked out from the recording scenes
    assert fs.spec_of(tl)["mode"] == "videomk" and len(fs.pieces(tl["scenes"], tl["duration"])) >= 9
    assert segment_mark.fanout_wanted({**tl, "duration": 120.0}) is True and segment_mark.fanout_wanted(tl) is False   # 85 s of 1080p: one pass; two minutes: per segment
    card = end_card_timeline(tl)
    assert card["scenes"][0]["type"] == "title" and (card["width"], card["height"]) == (1080, 1920)
    from engine import cover
    ks = cover.keys("generation/v2/vid/", tl)
    assert ks["own_key"].startswith("generation/v2/vid/cover_") and cover.aspect_of(tl) == "9:16"
    assert "watermark" not in _tl(_plan()) and "watermark" not in _tl(_plan(watermark={"mode": "none"}))


def test_the_fit_rule_is_the_rule_of_own_clips():
    from common import vidup
    for aspect, res in (("9:16", "1080p"), ("16:9", "1080p"), ("1:1", "720p"), ("4:5", "1080p"), ("9:16", "2160p")):
        fw, fh = vidup.frame_size(aspect, res)
        for cw, ch in ((2160, 3840), (1080, 1920), (720, 1280), (480, 854), (1920, 1080), (3840, 2160), (1280, 720), (640, 360), (1440, 1080), (1080, 1080), (1000, 1250)):
            theirs = vidup.placement_rule(cw, ch, aspect, res)["fit"]
            assert rr.placement(cw, ch, fw, fh) == ("fill" if theirs == "fill" else "fit"), (aspect, res, cw, ch)
    assert rr.placement(2160, 3840, 1080, 1920) == "fill" and rr.placement(1920, 1080, 1080, 1920) == "fit" and rr.placement(480, 854, 1080, 1920) == "fit"
    g = rr.picture_graph({"fit": "fit"}, 1080, 1920)
    assert "gblur" in g and "force_original_aspect_ratio=decrease" in g and "min(972,iw*1.5)" in g and "min(1804,ih*1.5)" in g   # whole, at most 90 x 94 % of the frame, never enlarged past 1.5x
    assert "crop=1080:1920" in rr.picture_graph({"fit": "fill"}, 1080, 1920) and "gblur" not in rr.picture_graph({"fit": "fill"}, 1080, 1920)


# ============================================================================= 5. caption pages
@pytest.mark.parametrize("aspect", ["9:16", "16:9", "1:1", "4:5"])
def test_speech_cues_become_pages_of_at_most_two_lines_with_every_word_kept(aspect):
    fr = Frame.parse(aspect, "1080p")
    cue = _speech_cue()
    pages = rr.caption_pages({"language": "en", "from": "speech", "cues": [cue]}, fr, 60.0)
    assert " ".join(w[0] for p in pages for w in p["words"]) == WORDS_TEXT                      # nothing lost, nothing reordered
    cv = rr._measure_canvas()
    for p in pages:
        assert rr.page_fits(cv, fr, p["words"]) and len(rr._layout(cv, fr, " ".join(w[0] for w in p["words"]))[0]) <= 2
        assert len(p["words"]) <= fr.caption["words"] + 2                                        # the engine's own pagination (a tail of two words joins its page)
        assert cap_mod.paginate(p["words"], int(fr.caption["words"])) == [p["words"]]            # the drawer will not page it again
        assert p["t0"] == p["words"][0][1] and p["t1"] > p["words"][-1][1] and all(a[1] <= a[2] for a in p["words"])
    for a, b in zip(pages, pages[1:]):
        assert a["t1"] <= b["t0"] - rr.APPEAR_LEAD_S + 1e-6                                     # one page at a time
    assert pages[-1]["t1"] == pytest.approx(cue["t1"] + rr.PAGE_HOLD_S, abs=0.01)               # the last page leaves shortly after the cue ends


def test_a_long_translated_cue_is_split_in_time_never_shrunk_or_run_to_a_third_line():
    fr = Frame.parse("9:16", "1080p")
    caps = {"language": "es", "from": "translation", "cues": [{"t0": 2.0, "t1": 11.0, "text": LONG_ES, "words": [["ignored", 2.0, 2.5]]}, {"t0": 11.2, "t1": 12.4, "text": "Y otra corta."}]}
    pages = rr.caption_pages(caps, fr, 60.0)
    first = [p for p in pages if p["t0"] < 11.0]
    assert len(first) >= 3 and " ".join(w[0] for p in first for w in p["words"]) == LONG_ES     # the cue's own text (word times of another language are not used)
    assert first[0]["t0"] == pytest.approx(2.0) and first[-1]["t1"] == pytest.approx(11.0, abs=0.01)
    cv = rr._measure_canvas()
    for p in pages:
        lines, size, _ = rr._layout(cv, fr, " ".join(w[0] for w in p["words"]))
        assert len(lines) <= 2 and size >= fr.caption["size"] * rr.MIN_SHRINK > 34              # two lines at most, type never under 80 % (today's floor is 34 px)
        assert all(w[2] < w[1] for w in p["words"])                                             # no word-by-word highlight in a translation: every word plain from the first frame
        assert p["t1"] - p["t0"] >= rr.MIN_PAGE_S - 0.01
    shares = [(p["t1"] - p["t0"]) for p in first]
    assert max(shares) / min(shares) < 3.0                                                      # time shared by length, none flashes by
    assert pages[-1]["words"][0][0] == "Y" and pages[-1]["t1"] == pytest.approx(12.4, abs=0.01)


def test_a_word_wider_than_the_box_is_cut_and_overlapping_or_empty_cues_are_settled():
    fr = Frame.parse("9:16", "1080p")
    cv = rr._measure_canvas()
    giant = "https://example.org/a-very-long-address-that-no-caption-box-could-ever-hold-on-one-line"
    pages = rr.caption_pages({"language": "en", "from": "translation", "cues": [{"t0": 0.0, "t1": 6.0, "text": f"See {giant} now"}]}, fr, 60.0)
    assert "".join(w[0] for p in pages for w in p["words"]) == f"See{giant}now"
    width = (fr.caption["max_w"] - 64)
    for p in pages:
        lines, size, _ = rr._layout(cv, fr, " ".join(w[0] for w in p["words"]))
        assert len(lines) <= 2 and all(cv.measure(ln, "semibold", size) <= width for ln in lines)      # the box never leaves the caption span
    pages = rr.caption_pages({"language": "en", "from": "translation", "cues": [{"t0": 5.0, "t1": 9.0, "text": "Second line here."}, {"t0": 1.0, "t1": 7.0, "text": "First line here."},
                                                                                {"t0": 9.5, "t1": 9.9, "text": "   "}, {"t0": 58.0, "t1": 70.0, "text": "Last one."}]}, fr, 60.0)
    assert [p["words"][0][0] for p in pages] == ["First", "Second", "Last"] and pages[0]["t1"] <= pages[1]["t0"] and pages[-1]["t1"] <= 60.0
    assert rr.caption_pages(None, fr, 10.0) == [] and rr.caption_pages({"cues": []}, fr, 10.0) == []
    assert _tl(_plan())["captions"] is False and _tl(_plan())["recording"]["captions"]["pages"] == []


# ============================================================================= 6. the caption strip
def _strip(aspect="9:16", resolution="1080p", draft=False, cue=None, theme="midnight", caps_from="speech"):
    fr = Frame.parse(aspect, resolution)
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "theme": theme, "frame": {"aspect": aspect, "resolution": resolution}}
    pages = rr.caption_pages({"language": "en", "from": caps_from, "cues": [cue or _speech_cue()]}, fr, 60.0)
    from engine.renderer import output_size
    return rr.CaptionStrip(tl, pages, output_size(tl, draft), draft=draft), fr, pages


@pytest.mark.parametrize("aspect,resolution,draft", [("9:16", "1080p", False), ("9:16", "720p", False), ("16:9", "1080p", False), ("1:1", "1080p", False), ("4:5", "720p", False),
                                                       ("9:16", "2160p", False), ("9:16", "1080p", True), ("9:16", "2160p", True)])
def test_the_strip_is_an_even_band_inside_the_frame_at_every_size(aspect, resolution, draft):
    strip, fr, pages = _strip(aspect, resolution, draft)
    from engine.renderer import output_size
    ow, oh = output_size({"width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": resolution}}, draft)
    assert strip.w == ow and strip.x == 0 and strip.w % 2 == 0 and strip.h % 2 == 0 and strip.y % 2 == 0 and 0 <= strip.y and strip.y + strip.h <= oh
    scale = ow / fr.W
    assert strip.y == pytest.approx(strip.top * scale, abs=1) and strip.h == pytest.approx(strip.band_h * scale, abs=1)
    arr = strip.rgba(pages[0]["t0"] + 0.5)
    assert arr.shape == (strip.h, strip.w, 4) and len(strip.frame_bytes(0)) == strip.w * strip.h * 4
    ys, xs = np.nonzero(arr[..., 3] > 8)
    assert ys.min() > 0 and ys.max() < strip.h - 1                                              # the band holds the whole box: nothing is cut at its edges
    cap = fr.caption
    assert xs.min() >= (cap["x0"] + (cap["x1"] - cap["x0"] - cap["max_w"]) / 2) * scale - 2 and xs.max() <= (cap["x0"] + (cap["x1"] - cap["x0"] + cap["max_w"]) / 2) * scale + 2   # inside the caption span (safe area)
    assert (strip.y + ys.max()) <= cap["bottom"] * scale + 2                                    # the box's bottom edge is where captions always end


def test_the_strip_is_the_engines_own_caption_box_alpha_and_word_highlight():
    strip, fr, pages = _strip()
    th = get_theme("midnight")
    p = pages[0]
    assert strip.state(p["t0"] - 0.5) is None and strip.frame_bytes(0) == strip.blank and strip.rgba(p["t0"] - 0.5) is None
    t = p["words"][2][1] + 0.05                                                                 # while the third word is spoken
    arr = strip.rgba(t)
    a = arr[..., 3].astype(int)
    ys, xs = np.nonzero(a > 8)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    pad = arr[(y0 + y1) // 2, x0 + 8]                                                           # inside the box, left of the text: the caption background, at its own opacity
    assert abs(int(pad[3]) - th.caption_bg[3]) <= 2 and np.abs(pad[:3].astype(int) - np.array(th.caption_bg[:3])).max() <= 3
    assert a[0, :].max() == 0 and a[(y0 + y1) // 2, 0] == 0 and a[(y0 + y1) // 2, -1] == 0      # transparent outside the box
    rgb = arr[..., :3].astype(int)
    solid = a >= 250

    def near(col, tol=28):
        return solid & (np.abs(rgb - np.array(col)).sum(axis=2) <= tol)

    assert near(th.accent2).sum() > 150                                                         # the word being spoken, in the highlight colour
    assert near(th.caption_text).sum() > 150                                                    # the words already spoken, plain
    assert strip.rgba(p["words"][0][1] - 0.01) is not None and near(th.accent2).sum() > 0
    before = strip.rgba(p["words"][0][1] - 0.02)                                                # the page is up, nothing spoken yet: no highlight anywhere
    assert (np.abs(before[..., :3].astype(int) - np.array(th.accent2)).sum(axis=2)[before[..., 3] >= 250] <= 28).sum() == 0
    # a translated cue has no highlight at any time
    strip2, _, pages2 = _strip(cue={"t0": 1.0, "t1": 5.0, "text": "A plain translated line."}, caps_from="translation")
    arr2 = strip2.rgba(2.5)
    assert (np.abs(arr2[..., :3].astype(int) - np.array(th.accent2)).sum(axis=2)[arr2[..., 3] >= 250] <= 28).sum() == 0 and (arr2[..., 3] >= 250).sum() > 500


@pytest.mark.parametrize("theme,grey", [("midnight", 128), ("paper", 60), ("sunrise", 200)])
def test_the_strip_laid_on_a_picture_is_what_the_caption_code_draws_on_that_picture(theme, grey):
    """The alpha worked out from the black and white drawings is exact: strip over grey == draw_captions on grey."""
    from engine.canvas import Canvas
    strip, fr, pages = _strip(theme=theme)
    t = pages[0]["words"][3][1] + 0.1
    arr = strip.rgba(t).astype(np.float32)
    comp = arr[..., :3] * (arr[..., 3:] / 255.0) + grey * (1.0 - arr[..., 3:] / 255.0)
    cv = Canvas(fr.W, strip.band_h, ss=2)
    cv.im.paste((grey, grey, grey), (0, 0, cv.im.width, cv.im.height))
    cap_mod.draw_captions(cv, get_theme(theme), pages[0]["words"], t, strip.band_frame)
    direct = np.asarray(cv.to_rgb(), dtype=np.float32)
    assert np.abs(comp - direct).max() <= 3.0 and np.abs(comp - direct).mean() < 0.6        # 8-bit rounding of the alpha and of the colour, nothing more


def test_only_frames_where_the_caption_changes_are_drawn():
    strip, fr, pages = _strip()
    frames = list(strip.frames(300))                                                            # ten seconds
    assert len(frames) == 300 and all(len(f) == strip.w * strip.h * 4 for f in frames)
    assert 0 < strip.drawn < 110 and len({id(f) for f in frames}) <= strip.drawn + 1            # runs of identical frames share one drawing (and one bytes object)
    assert frames[0] is strip.blank and strip.any_visible(300) and not strip.any_visible(5)
    hold = [i for i in range(1, 300) if frames[i] is frames[i - 1] and frames[i] is not strip.blank]
    assert len(hold) > 100
    # a page hands over to the next without fading; the last one fades out
    last = pages[-1]
    assert strip.state(last["t1"] - rr.PAGE_FADE_S / 2)[3] < 1.0 and strip.state(last["t1"] + 0.01) is None
    assert strip.state(pages[0]["t1"] - 0.01)[3] == 1.0


# ============================================================================= 7. sources: where they may lie, what ffmpeg says about them
def test_a_source_is_read_only_from_the_persons_library_original_or_the_videos_own_folder(monkeypatch):
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    monkeypatch.setenv("ASSETS_BUCKET", "assets-bucket")
    ok = {"s3": {"bucket": "media-bucket", "key": "v/user-1/0123456789abcdef/original.mov"}}
    assert rr.source_ref(ok, "vid", "user-1") == ("media-bucket", "v/user-1/0123456789abcdef/original.mov") and rr.source_ref(ok, "vid") == rr.source_ref(ok, "vid", "user-1")
    assert rr.source_ref({"s3": {"bucket": "media-bucket", "key": "v/user-1/0123456789abcdef.mp4"}}, "vid", "user-1")
    assert rr.source_ref({"s3": {"bucket": "assets-bucket", "key": "generation/v2/vid/assets/rec.mp4"}}, "vid", "user-1")
    for bad in ({"s3": {"bucket": "media-bucket", "key": "v/user-2/0123456789abcdef/original.mov"}},                # another person's
                {"s3": {"bucket": "other-bucket", "key": "v/user-1/0123456789abcdef/original.mov"}},                # another bucket
                {"s3": {"bucket": "media-bucket", "key": "v/user-1/0123456789abcdef/poster.jpg"}},                  # not an original
                {"s3": {"bucket": "media-bucket", "key": "v/user-1/../user-2/0123456789abcdef/original.mov"}},
                {"s3": {"bucket": "assets-bucket", "key": "generation/v2/other/assets/rec.mp4"}},                   # another video's folder
                {"s3": {"bucket": "assets-bucket", "key": "uploads/x.mp4"}}, {"s3": {}}, {}):
        with pytest.raises(rr.RecordingError):
            rr.source_ref(bad, "vid", "user-1")
    monkeypatch.delenv("MEDIA_BUCKET")
    with pytest.raises(rr.RecordingError):
        rr.source_ref(ok, "vid", "user-1")                                                       # no library bucket configured: nothing of it is read
    args = rr.input_args("https://media-bucket.s3.eu-west-1.amazonaws.com/v/u/x/original.mp4?X-Amz-Signature=abc")
    assert args[:4] == ["-protocol_whitelist", "https,tcp,tls,crypto", "-rw_timeout", "30000000"] and rr.input_args("/tmp/local.mp4") == [] and rr.input_args("http://plain/x.mp4") == []


def test_the_colour_facts_are_read_from_ffmpegs_own_text():
    line = "  Stream #0:0[0x1](und): Video: hevc (Main 10) (hvc1 / 0x31637668), yuv420p10le(tv, bt2020nc/bt2020/smpte2084), 3840x2160, 61276 kb/s, 30 fps"
    c = rr.parse_color(line)
    assert c == {"pix_fmt": "yuv420p10le", "range": "tv", "matrix": "bt2020nc", "primaries": "bt2020", "transfer": "smpte2084"} and rr.color_plan(c) == {"hdr": "pq", "matrix": None, "full": False}
    hlg = rr.parse_color("Stream #0:0: Video: hevc (Main 10) (hvc1 / 0x31637668), yuv420p10le(tv, bt2020nc/bt2020/arib-std-b67, progressive), 1920x1080")
    assert rr.color_plan(hlg)["hdr"] == "hlg"
    android = rr.parse_color("Stream #0:0(eng): Video: h264 (High) (avc1 / 0x31637661), yuvj420p(pc, bt470bg/bt470bg/smpte170m, progressive), 1920x1080, 30 fps")
    assert rr.color_plan(android) == {"hdr": None, "matrix": "bt601", "full": True}
    assert rr.color_plan(rr.parse_color("Stream #0:0: Video: h264 (High) (avc1 / 0x31637661), yuv420p(tv, bt709, progressive), 1920x1080")) == {"hdr": None, "matrix": None, "full": False}
    assert rr.parse_color("Stream #0:0: Video: h264 (High), yuv420p(progressive), 1280x720") == {"pix_fmt": "yuv420p"} and rr.color_plan(None) == {"hdr": None, "matrix": None, "full": False}
    assert rr.parse_color("no video here") == {}
    pq = rr.picture_graph({"fit": "fill", "hdr": "pq"}, 1080, 1920)
    assert pq.index("scale=1080:1920") < pq.index("zscale=t=linear") < pq.index("tonemap=tonemap=hable") < pq.index("zscale=t=bt709:m=bt709:r=tv") and "color_trc=smpte2084" in pq   # tone-mapped AFTER the resize
    assert "color_trc=arib-std-b67" in rr.picture_graph({"fit": "fill", "hdr": "hlg"}, 1080, 1920)
    sd = rr.picture_graph({"fit": "fill", "matrix": "bt601", "full": True}, 1080, 1920)
    assert "in_range=pc" in sd and "out_range=tv" in sd and "in_color_matrix=bt601:out_color_matrix=bt709" in sd and "zscale" not in sd


# ============================================================================= 8. real renders (synthetic sources)
W, H = 720, 1280   # the 9:16 frame at 720p: small enough for a quick test, the same code path as 1080p


@pytest.fixture(scope="module")
def media_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("rec")
    src = str(d / "portrait.mp4")   # 21 s, a moving test pattern; the sound is 330 Hz for the first 10.5 s and 880 Hz after
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=30:d=21", "-f", "lavfi", "-i", "sine=f=330:d=10.5", "-f", "lavfi", "-i", "sine=f=880:d=10.5",
        "-filter_complex", "[1:a][2:a]concat=n=2:v=0:a=1[a]", "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "30",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv", "-c:a", "aac", "-b:a", "128k", src)
    return d


def _rec_plan(spine=None, captions=None, duration=21.0, size=(W, H), has_audio=True):
    return _plan(duration=duration, size=size, aspect="9:16", resolution="720p", spine=spine, captions=captions, has_audio=has_audio)


def _py_segment(path, seconds=2.0):
    """A segment of the Python frame renderer in the same frame (a title scene with captions), by the real chunk code."""
    tl = {"fps": 30, "width": W, "height": H, "theme": "midnight", "captions": True, "duration": seconds, "frame": {"aspect": "9:16", "resolution": "720p"}, "outro": True,
          "scenes": [{"id": "a", "type": "title", "start": 0.0, "duration": seconds, "props": {"title": "A calm title", "subtitle": ""}, "words": [["Hello", 0.4, 0.8], ["there.", 0.8, 1.2]], "transition": "none"}]}
    return pipeline.render_chunk(tl, 0, int(seconds * 30), path)["frames"]


@pytest.fixture(scope="module")
def rendered(media_dir):
    """The owner's case in small: 20 s of the recording (from 0.5 s in), two chunks of ten seconds, speech captions; plus the same first chunk without captions, a Python-drawn segment,
    the sound, and all of it joined by the real join code."""
    src = str(media_dir / "portrait.mp4")
    cue = _speech_cue(t0=0.6)
    cue2 = {"t0": 10.3, "t1": 14.0, "text": "A plain line that sits across the second chunk."}
    spine = [{"src": "R1", "src_start": 0.5, "src_end": 20.5, "out_start": 0.0, "out_end": 20.0}]
    tl = _tl(_rec_plan(spine=spine, captions={"language": "en", "from": "speech", "cues": [cue, cue2]}))
    plain = _tl(_rec_plan(spine=spine))
    _, chunks = plan_chunks(tl, "final")
    segs, infos = [], []
    for c in chunks:
        p = str(media_dir / f"rec{c['k']}.ts")
        infos.append(pipeline.render_chunk(chunk_timeline(tl, c["lo"], c["hi"]), 0, c["frames"], p, recording_source=lambda s: src))
        segs.append(p)
    nocap = str(media_dir / "nocap0.ts")
    pipeline.render_chunk(chunk_timeline(plain, 0, 1), 0, 300, nocap, recording_source=lambda s: src)
    py = str(media_dir / "py.ts")
    py_frames = _py_segment(py)
    audio = str(media_dir / "mix.m4a")
    pipeline.make_audio(tl, [], audio, recording_source=lambda s: src)
    padded = str(media_dir / "mix_padded.m4a")
    fs.pad_audio(audio, padded, 2.0)
    out = str(media_dir / "joined.mp4")
    media.mux_final([*segs, py], padded, out, fps=30)                                           # the real join: concat by stream copy + the audio
    return {"src": src, "tl": tl, "chunks": chunks, "segs": segs, "infos": infos, "nocap": nocap, "py": py, "py_frames": py_frames, "audio": audio, "joined": out, "cue": cue}


def test_two_chunks_have_their_planned_frames_and_start_at_zero(rendered):
    assert [c["frames"] for c in rendered["chunks"]] == [300, 300] and [i["frames"] for i in rendered["infos"]] == [300, 300]
    for p in rendered["segs"]:
        assert _frames(p) == 300 and media.ffprobe_duration(p) == pytest.approx(10.0, abs=1 / 30) and _decode_ok(p)
        text = _ff("-i", p, check=False)
        assert "start: 1.4" in text or "start: 0." in text                                      # mpegts start as every other segment's (output_ts_offset 0, no mux delay)
        assert f"{W}x{H}" in text and "30 fps" in text and "yuv420p" in text and "Audio:" not in text
    assert rendered["infos"][0]["caption_states"] > 10


def test_a_recording_segment_carries_the_same_parameter_sets_as_a_python_drawn_one(rendered):
    py = rr.parameter_sets(rendered["py"])
    assert set(py) == {7, 8}
    for p in (*rendered["segs"], rendered["nocap"]):
        got = rr.parameter_sets(p)
        assert got[7] == py[7] and got[8] == py[8]                                              # same SPS (profile, level, size, timing, colour description, SAR) and PPS
    line = lambda path: next(ln for ln in _ff("-i", path, check=False).splitlines() if "Video:" in ln).split("Video:")[1].split(", 30 fps")[0]   # noqa: E731
    assert line(rendered["segs"][0]) == line(rendered["py"])                                    # and ffmpeg describes the two streams with the same words


def test_the_real_join_code_stitches_recording_and_python_segments_and_it_plays_through(rendered):
    out = rendered["joined"]
    assert _frames(out) == 300 + 300 + rendered["py_frames"] == 660                             # every frame of every segment, none dropped or doubled at a join
    assert media.ffprobe_duration(out) == pytest.approx(22.0, abs=1 / 30)                       # within one frame
    assert _decode_ok(out)                                                                      # decodes end to end with no error or warning-as-error
    text = _ff("-i", out, check=False)
    assert "Video: h264" in text and "Audio: aac" in text and "44100 Hz, stereo" in text
    # the picture really changes segment at the joins: last frame of chunk 0, first of chunk 1 (the recording goes on), first of the Python segment (another picture)
    a, b, c = _frame(out, 299, (W, H)), _frame(out, 300, (W, H)), _frame(out, 600, (W, H))
    assert np.abs(a - b).mean() < 12 and np.abs(b - c).mean() > 25


def test_the_picture_is_the_source_at_the_mapped_time_exact_to_the_frame(rendered):
    src = rendered["src"]
    for seg, n in ((rendered["nocap"], 0), (rendered["nocap"], 137), (rendered["segs"][1], 0), (rendered["segs"][1], 250)):
        k = 0 if seg == rendered["nocap"] else 1
        t_out = k * 10.0 + n / 30.0
        sid, t_src = rr.src_time(rendered["tl"]["recording"]["spine"], t_out)
        want = _luma(src, int(round(t_src * 30)), (W, H))
        got = _luma(seg, n, (W, H))
        band = slice(0, 760)                                                                    # above the caption band
        d0 = np.abs(got[band] - want[band]).mean()
        d_off = min(np.abs(got[band] - _luma(src, int(round(t_src * 30)) + off, (W, H))[band]).mean() for off in (-1, 1))
        assert d0 < 1.0 and d0 < d_off * 0.4, (seg, n, d0, d_off)                               # the right frame, not a neighbour: the seek is exact and no frame is lost at a chunk start


def test_the_captions_are_burned_in_and_the_picture_around_them_is_untouched(rendered):
    tl, cue = rendered["tl"], rendered["cue"]
    strip = rr.CaptionStrip(tl, tl["recording"]["captions"]["pages"], (W, H))
    th = get_theme("midnight")
    t = cue["words"][2][1] + 0.1
    n = int(round(t * 30))
    arr = strip.rgba(n / 30.0)
    ys, xs = np.nonzero(arr[..., 3] > 8)
    px, py = int(xs.min()) + 6, int((ys.min() + ys.max()) // 2)                                 # inside the caption box, left of the text
    with_cap, without = _frame(rendered["segs"][0], n, (W, H)), _frame(rendered["nocap"], n, (W, H))
    got, under = with_cap[strip.y + py, px], without[strip.y + py, px]
    a = th.caption_bg[3] / 255.0
    want = np.array(th.caption_bg[:3]) * a + under * (1 - a)
    assert np.abs(got - want).max() <= 14 and got.max() < 90 and under.max() > 150              # the box's colour at the box's opacity over the picture that is under it
    band = with_cap[strip.y:strip.y + strip.h]
    white = (band.min(axis=2) > 215).sum()
    cyan = ((np.abs(band - np.array(th.accent2)).sum(axis=2)) < 70).sum()
    assert white > 150 and cyan > 60                                                            # plain words and the word being spoken
    outside = np.r_[0:strip.y - 4, strip.y + strip.h + 4:H]
    assert np.abs(with_cap[outside] - without[outside]).mean() < 0.6                            # nothing outside the band differs (the overlay never touches the picture's levels)
    assert np.abs(_frame(rendered["segs"][0], 2, (W, H)) - _frame(rendered["nocap"], 2, (W, H))).mean() < 0.6   # and before the first caption the frames are the same
    # the levels of the picture are the source's: no range or matrix shift on the way
    src0, out0 = _luma(rendered["src"], 15 + 60, (W, H)), _luma(rendered["nocap"], 60, (W, H))
    assert abs(float(out0.mean()) - float(src0.mean())) < 0.5 and abs(float(out0.std()) - float(src0.std())) < 1.0 and np.abs(out0 - src0).mean() < 1.0


def test_the_video_ends_on_the_closing_fade_and_only_the_last_chunk_fades(rendered):
    last = rendered["segs"][1]
    assert _frame(last, 299, (W, H)).mean() < 12 and _frame(last, 270, (W, H)).mean() > 60      # black at the very end, the picture 0.9 s before it
    assert _frame(rendered["segs"][0], 299, (W, H)).mean() > 60                                 # chunk 0 ends on the picture
    cmd = rr.segment_command("s.mp4", "o.ts", {"src_start": 0.0, "frames": 300, "fit": "fill"}, (W, H), fade_at=9.3, tags=rr.reference_tags())
    assert "fade=t=out:st=9.300:d=0.7" in cmd[cmd.index("-filter_complex") + 1]


def test_the_sound_is_one_continuous_cut_in_the_final_mixs_format_with_no_dip_at_the_chunk_join(rendered):
    text = _ff("-i", rendered["audio"], check=False)
    assert "Audio: aac" in text and "44100 Hz, stereo" in text and re.search(r"(18\d|19\d|20\d) kb/s", text)   # 44.1 kHz stereo at 192 kbit/s, as mix_audio writes
    assert media.ffprobe_duration(rendered["audio"]) == pytest.approx(20.0, abs=0.06)
    x = _pcm(rendered["audio"])
    win = 2205                                                                                  # 50 ms
    rms = np.array([np.sqrt(np.mean(x[i:i + win] ** 2)) for i in range(0, len(x) - win, win)])
    body = rms[2:-6]                                                                            # all but the two ends of the whole video (a 30 ms fade in, 250 ms out)
    assert body.min() > 0.5 * body.max() and body.min() > 0.02                                  # no gap, no fade, no dip anywhere: not at 10.0 s where the chunks meet
    at_join = rms[int(9.8 / 0.05):int(10.2 / 0.05)]
    assert at_join.min() > 0.9 * np.median(body[:150])

    def tone(a, b):
        seg = x[int(a * 44100):int(b * 44100)]
        return float(np.fft.rfftfreq(len(seg), 1 / 44100.0)[np.argmax(np.abs(np.fft.rfft(seg)))])

    assert tone(2.0, 4.0) == pytest.approx(330, abs=3) and tone(12.0, 14.0) == pytest.approx(880, abs=3)   # the source's own sound at the mapped time (0.5 s in: the tone changes at 10.0 s)
    assert tone(9.0, 9.9) == pytest.approx(330, abs=3) and tone(10.1, 11.0) == pytest.approx(880, abs=3)
    m = rr.measure_loudness(rendered["audio"], -14.0)
    assert m and m["input_i"] == pytest.approx(-14.0, abs=1.5) and m["input_tp"] <= -1.0        # levelled to the final mix's target
    g = rr.audio_graph(rendered["tl"]["recording"]["spine"], "R1", 20.0)
    assert "afade" not in g and "amix" not in g and "sidechain" not in g and "atrim=start=0.500000:end=20.500000" in g   # one piece: no fade, no join, no ducking


def test_a_spine_of_several_entries_cuts_the_sound_and_the_picture_at_the_same_places(media_dir):
    src = str(media_dir / "portrait.mp4")
    spine = [{"src": "R1", "src_start": 2.0, "src_end": 5.0, "out_start": 0.0, "out_end": 3.0}, {"src": "R1", "src_start": 14.0, "src_end": 18.0, "out_start": 3.0, "out_end": 7.0}]
    tl = _tl(_rec_plan(spine=spine))
    assert [(s["props"]["src_start"], s["props"]["frames"]) for s in tl["scenes"]] == [(2.0, 90), (14.0, 120)]
    out = str(media_dir / "trim.m4a")
    info = rr.make_audio(tl, out, source_of=lambda s: src)
    assert info["sources"] == 1 and media.ffprobe_duration(out) == pytest.approx(7.0, abs=0.06)
    x = _pcm(out)
    f = lambda a, b: float(np.fft.rfftfreq(int((b - a) * 44100), 1 / 44100.0)[np.argmax(np.abs(np.fft.rfft(x[int(a * 44100):int(a * 44100) + int((b - a) * 44100)])))])   # noqa: E731
    assert f(0.5, 2.5) == pytest.approx(330, abs=3) and f(3.5, 6.5) == pytest.approx(880, abs=3)   # first entry from the 330 Hz part, second from the 880 Hz part
    seg = str(media_dir / "trim1.ts")
    pipeline.render_chunk(chunk_timeline(tl, 1, 2), 0, 120, seg, recording_source=lambda s: src)
    assert np.abs(_luma(seg, 10, (W, H)) - _luma(src, 14 * 30 + 10, (W, H))).mean() < 1.0       # the second chunk starts at 14 s of the source
    g = rr.audio_graph(tl["recording"]["spine"], "R1", 7.0)
    assert "asplit=2" in g and "adelay=3000" in g and "amix=inputs=2" in g


def test_a_recording_without_sound_gets_silence_of_the_right_length(media_dir):
    mute = str(media_dir / "mute.mp4")
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=360x640:r=30:d=3", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", mute)
    for flag in (False, True):                                                                  # the plan knows it, or the plan is wrong about it: silence either way, never a lost video
        tl = _tl(_rec_plan(duration=3.0, size=(360, 640), has_audio=flag))
        out = str(media_dir / f"mute_{flag}.m4a")
        info = rr.make_audio(tl, out, source_of=lambda s: mute)
        assert info["sources"] == 0 and media.ffprobe_duration(out) == pytest.approx(3.0, abs=0.06) and float(np.abs(_pcm(out)).max()) < 1e-3


def test_a_source_shorter_than_the_plan_says_still_gives_every_planned_frame(media_dir):
    short = str(media_dir / "short.mp4")
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=30:d=3", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", short)
    tl = _tl(_rec_plan(duration=5.0))
    seg = str(media_dir / "short.ts")
    info = rr.render_chunk(chunk_timeline(tl, 0, 1), 0, 150, seg, source=short)
    assert info["frames"] == 150 and _frames(seg) == 150 and _decode_ok(seg)                    # the last picture is held: the video and its sound keep their planned length


def test_rotation_metadata_is_honoured_and_the_probe_corrects_the_plans_facts(media_dir):
    flat, rot = str(media_dir / "flat.mp4"), str(media_dir / "rot.mp4")
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:s=640x720:r=30:d=2", "-f", "lavfi", "-i", "color=c=blue:s=640x720:r=30:d=2", "-filter_complex", "[0:v][1:v]hstack[v]", "-map", "[v]",
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", flat)                 # stored 1280x720: red on the left, blue on the right
    _ff("-y", "-loglevel", "error", "-display_rotation", "90", "-i", flat, "-c", "copy", rot)   # the way a phone stores a portrait recording
    facts = rr.probe(rot)
    assert (facts["w"], facts["h"]) == (720, 1280) and facts["rotation"] in (90, 270) and facts["has_audio"] is False
    tl = _tl(_rec_plan(duration=2.0, size=(1280, 720)), probe_fn=lambda s: rr.probe(rot))       # the plan says landscape with sound; ffmpeg says portrait without
    src = tl["recording"]["sources"]["R1"]
    assert (src["w"], src["h"], src["has_audio"], src["probed"]) == (720, 1280, False, True) and tl["scenes"][0]["props"]["fit"] == "fill"
    seg = str(media_dir / "rot.ts")
    rr.render_chunk(chunk_timeline(tl, 0, 1), 0, 60, seg, source=rot)
    im = _frame(seg, 5, (W, H))
    top, bottom = im[H // 4, W // 2], im[3 * H // 4, W // 2]
    assert {tuple((top > 128).astype(int)), tuple((bottom > 128).astype(int))} == {(1, 0, 0), (0, 0, 1)}   # the two colours are above each other, as the phone showed them
    assert np.abs(im[H // 4, W // 4] - im[H // 4, 3 * W // 4]).max() < 12                       # and each spans the whole width
    assert rr.probe(str(media_dir / "missing.mp4")) is None                                     # a source that cannot be asked: None, never an exception


def test_a_full_range_bt601_recording_keeps_its_colours(media_dir):
    """Many Android phones write full-range BT.601 (yuvj420p, bt470bg). Read as limited-range BT.709 without conversion, a colour comes out visibly wrong."""
    src = str(media_dir / "android.mp4")
    rgb = (200, 60, 40)
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=0x{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}:s={W}x{H}:r=30:d=1", "-vf", "scale=out_color_matrix=bt601:out_range=pc,format=yuvj420p",
        "-c:v", "libx264", "-preset", "ultrafast", "-color_range", "pc", "-colorspace", "bt470bg", "-color_primaries", "bt470bg", "-color_trc", "smpte170m", src)
    facts = rr.probe(src)
    assert rr.color_plan(facts["color"]) == {"hdr": None, "matrix": "bt601", "full": True}
    tl = _tl(_rec_plan(duration=1.0), probe_fn=lambda s: facts)
    assert tl["scenes"][0]["props"]["matrix"] == "bt601" and tl["scenes"][0]["props"]["full"] is True
    seg = str(media_dir / "android.ts")
    rr.render_chunk(chunk_timeline(tl, 0, 1), 0, 30, seg, source=src)
    raw = _ff("-loglevel", "error", "-i", seg, "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-f", "rawvideo", "-", binary=True)   # as a player shows an untagged HD stream
    got = np.frombuffer(raw, np.uint8).reshape(H, W, 3)[H // 2, W // 2].astype(int)
    assert np.abs(got - np.array(rgb)).max() <= 6, got
    wrong = dict(tl["scenes"][0]["props"])
    wrong.pop("matrix"), wrong.pop("full")
    seg2 = str(media_dir / "android_wrong.ts")
    rr._run(rr.segment_command(src, seg2, wrong, (W, H)))
    raw2 = _ff("-loglevel", "error", "-i", seg2, "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709:in_range=tv,format=rgb24", "-f", "rawvideo", "-", binary=True)
    assert np.abs(np.frombuffer(raw2, np.uint8).reshape(H, W, 3)[H // 2, W // 2].astype(int) - np.array(rgb)).max() > 10   # the conversion is what makes it right
    assert rr.parameter_sets(seg)[7] == rr.parameter_sets(seg2)[7]                              # and the stream's own description does not change with the source's


def test_an_hdr_recording_is_tone_mapped_and_still_joins(media_dir):
    filters = _ff("-filters", binary=True).decode()
    encoders = _ff("-encoders", binary=True).decode()
    if " zscale " not in filters or "libx265" not in encoders:
        pytest.skip("this ffmpeg has no zscale or no HEVC encoder to make the test source")
    src = str(media_dir / "hdr.mp4")
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={W}x{H}:r=30:d=1", "-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le",
        "-x265-params", "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc", "-tag:v", "hvc1", src)
    facts = rr.probe(src)
    assert facts["color"]["transfer"] == "smpte2084" and facts["color"]["pix_fmt"] == "yuv420p10le"
    tl = _tl(_rec_plan(duration=1.0), probe_fn=lambda s: facts)
    assert tl["scenes"][0]["props"]["hdr"] == "pq"
    seg, py = str(media_dir / "hdr.ts"), str(media_dir / "py_hdr.ts")
    rr.render_chunk(chunk_timeline(tl, 0, 1), 0, 30, seg, source=src)
    _py_segment(py, 1.0)
    assert _frames(seg) == 30 and _decode_ok(seg) and rr.parameter_sets(seg)[7] == rr.parameter_sets(py)[7]   # 8-bit SDR like every other segment
    assert 20 < _frame(seg, 3, (W, H)).mean() < 235


@pytest.mark.parametrize("resolution,draft", [("1080p", True), ("2160p", False)])
def test_a_preview_draft_and_a_4k_chunk_join_with_their_python_drawn_counterparts(media_dir, resolution, draft):
    """The draft of a preview (half size, its own encoder settings) and a 4K final (High 5.1 with a bitrate ceiling, 4x supersampled captions) have other encoder arguments than HD: the same proof."""
    from engine.renderer import output_size
    src = str(media_dir / "portrait.mp4")
    plan = _plan(duration=21.0, size=(W, H), resolution=resolution, spine=[{"src": "R1", "src_start": 1.0, "src_end": 1.5, "out_start": 0.0, "out_end": 0.5}],
                 captions={"language": "en", "from": "translation", "cues": [{"t0": 0.0, "t1": 0.5, "text": "A short neutral line."}]})
    tl = _tl(plan)
    size = output_size(tl, draft)
    assert size == ((540, 960) if draft else (2160, 3840))
    seg, py = str(media_dir / f"x_{resolution}_{draft}.ts"), str(media_dir / f"xpy_{resolution}_{draft}.ts")
    info = pipeline.render_chunk(chunk_timeline(tl, 0, 1), 0, 15, seg, draft=draft, recording_source=lambda s: src)
    ptl = {"fps": 30, "width": tl["width"], "height": tl["height"], "theme": "midnight", "captions": False, "duration": 0.2, "frame": tl["frame"], "outro": False,
           "scenes": [{"id": "a", "type": "title", "start": 0.0, "duration": 0.2, "props": {"title": "A calm title", "subtitle": ""}, "words": [], "transition": "none"}]}
    pipeline.render_chunk(ptl, 0, 6, py, draft=draft)
    assert info["frames"] == 15 and info["caption_states"] >= 1 and rr.parameter_sets(seg) == rr.parameter_sets(py)
    out = str(media_dir / f"x_{resolution}_{draft}.mp4")
    media.mux_final([seg, py], None, out, fps=30)
    assert _frames(out) == 21 and _decode_ok(out) and f"{size[0]}x{size[1]}" in _ff("-i", out, check=False)
    band = _frame(seg, 3, size)[int(size[1] * 0.70):int(size[1] * 0.86)]                        # (this half-second video is already on its closing fade: the white is a little under full)
    assert (band.min(axis=2) > 170).sum() > 40                                                  # the caption is there at this size too


def test_the_cover_is_a_frame_of_the_recording(media_dir):
    from PIL import Image
    import io
    src = str(media_dir / "portrait.mp4")
    tl = _tl(_rec_plan())
    art = rr.cover_art(tl, src)
    assert art.size == (W, H) and np.asarray(art).mean() > 60 and np.asarray(art).std() > 30   # a picture, not black, not a flat card
    assert rr.cover_time(tl) == 1.5 and rr.cover_time({"duration": 2.0}) == 0.5
    want = _frame(src, 45, (W, H))
    assert np.abs(np.asarray(art, dtype=np.int16) - want).mean() < 6                            # the frame 1.5 s in
    out = rr.build_cover(tl, src)
    own, og = Image.open(io.BytesIO(out["own"])), Image.open(io.BytesIO(out["og"]))
    assert own.size == (720, 1280) and og.size == (1200, 630) and out["aspect"] == "9:16"


def test_the_watermark_and_the_closing_card_go_on_a_recording_master_by_the_unchanged_final_stage(rendered, media_dir):
    wm = {"mode": "videomk", "style": "lockup", "presence": "always", "end_card": True, "position": "auto", "size": "small", "opacity": ws.DEFAULT_OPACITY}
    tl = {**rendered["tl"], "watermark": wm}
    master = str(media_dir / "master.mp4")
    media.mux_final(rendered["segs"], rendered["audio"], master, fps=30)
    assert media.ffprobe_duration(master) == pytest.approx(20.0, abs=1 / 30)
    out = str(media_dir / "final.mp4")
    info = fs.export(tl, master, rendered["audio"], out)
    assert info["end_card"] is True and "fallback" not in info and info["watermark"]["mode"] == "videomk"
    assert media.ffprobe_duration(out) == pytest.approx(20.0 + ws.END_CARD_S, abs=2 / 30) and _decode_ok(out)
    assert _frames(out) == 600 + int(round(ws.END_CARD_S * 30))
    assert np.abs(_frame(out, 150, (W, H)) - _frame(master, 150, (W, H))).mean() > 0.05         # the mark is on the picture
    probes = segment_mark.spans(tl)
    assert [p["n"] for p in probes] == [300, 300]


# ============================================================================= 9. the handlers, with storage and the video's row replaced by memory
class _Store(dict):
    pass


@pytest.fixture
def cloud(monkeypatch, media_dir):
    from engine import awsio, costs, edit_progress, making_progress
    store = _Store()
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    monkeypatch.setattr(awsio, "get_json", lambda key: json.loads(store[key]))
    monkeypatch.setattr(awsio, "put_json", lambda key, obj: store.__setitem__(key, json.dumps(obj)))
    monkeypatch.setattr(awsio, "head", lambda key: {"ok": True} if key in store else None)
    monkeypatch.setattr(awsio, "put_bytes", lambda key, data, content_type="", bkt=None, working=False: store.__setitem__(key, data))
    monkeypatch.setattr(awsio, "get_bytes", lambda key: store[key])
    monkeypatch.setattr(awsio, "upload", lambda path, key, content_type, bkt=None, working=False: store.__setitem__(key, open(path, "rb").read()))
    monkeypatch.setattr(awsio, "presign", lambda key, bkt=None, expires=3600: str(media_dir / "portrait.mp4"))   # the "signed link" is the local test source
    from tests.recording_fakes import FakeS3   # the render functions never hand ffmpeg a link (their ffmpeg cannot look a host name up): they read the original with the S3 client
    store.s3 = FakeS3({("media-bucket", "v/user-1/0123456789abcdef/original.mp4"): str(media_dir / "portrait.mp4")})
    monkeypatch.setattr(awsio, "s3", lambda: store.s3)
    monkeypatch.setenv("RECORDING_CACHE_DIR", str(media_dir / "recsrc"))
    for mod, names in ((making_progress, ("render_started", "chunk_started", "chunk_done")), (edit_progress, ("chunk_done", "set_phase"))):
        for n in names:
            monkeypatch.setattr(mod, n, lambda *a, **k: None)
    monkeypatch.setattr(edit_progress, "count_new", lambda *a, **k: 0)
    monkeypatch.setattr(costs, "check_total", lambda *a, **k: None)
    monkeypatch.setattr(costs, "add_render", lambda *a, **k: 0.0)
    return store


def test_the_timeline_render_and_audio_handlers_run_a_recording_plan_end_to_end(cloud, media_dir, tmp_path):
    from engine.handlers import audio_handler, render_chunk_handler, timeline_handler
    plan = _rec_plan(spine=[{"src": "R1", "src_start": 0.5, "src_end": 14.5, "out_start": 0.0, "out_end": 14.0}],
                     captions={"language": "en", "from": "translation", "cues": [{"t0": 0.5, "t1": 4.0, "text": "A neutral line for the handler test."}]})
    plan["sources"][0].update({"w": 9, "h": 9})                                                 # wrong on purpose: the timeline step asks ffmpeg
    plan["description"] = "A neutral description."
    cloud["generation/v2/vid/plan_r1.json"] = json.dumps(plan)
    ev = {"video_id": "vid", "user_id": "user-1", "usage_day": "2026-12-01", "plan_key": "generation/v2/vid/plan_r1.json", "rev": 1, "mode": "final", "beats": []}   # the Beats map of a plan without beats: an empty list
    res = timeline_handler.handler(ev, None)
    assert res["timeline_key"] == "generation/v2/vid/timeline_r1.json" and res["duration"] == pytest.approx(14.0) and res["mark_fanout"] is False and res["plan_key"] == ev["plan_key"]
    assert [(c["k"], c["frames"], c["big"], c["video_id"], c["timeline_key"]) for c in res["chunks"]] == [(0, 300, False, "vid", res["timeline_key"]), (1, 120, False, "vid", res["timeline_key"])]
    tl = json.loads(cloud[res["timeline_key"]])
    assert tl["kind"] == "recording" and tl["sources"] == [] and tl["ledger"] == [] and tl["description"] == "A neutral description." and tl["frame"]["aspect"] == "9:16"
    assert (tl["recording"]["sources"]["R1"]["w"], tl["recording"]["sources"]["R1"]["h"]) == (W, H) and tl["recording"]["sources"]["R1"]["probed"] is True
    from engine import assets
    assert assets.credits_block(tl["ledger"], tl["sources"], "en") == ""                        # the description's credits never see the recording's sources
    ctx = types.SimpleNamespace(memory_limit_in_mb=4096, aws_request_id="r", get_remaining_time_in_millis=lambda: 500000)
    segs = [render_chunk_handler.handler(dict(c), ctx) for c in res["chunks"]]
    assert all(s["cached"] is False and s["frames"] == c["frames"] and s["key"].startswith("generation/v2/vid/segments/f_") for s, c in zip(segs, res["chunks"]))
    assert segs[0]["cover"]["own_key"] in cloud and segs[0]["cover"]["og_key"] in cloud and "cover" not in segs[1]   # the first chunk makes the cover, from the recording
    again = render_chunk_handler.handler(dict(res["chunks"][1]), ctx)
    assert again["cached"] is True and again["key"] == segs[1]["key"]                           # same content: the stored segment is reused
    audio = audio_handler.handler({"video_id": "vid", "timeline_key": res["timeline_key"], "rev": 1, "mode": "final"}, ctx)
    assert audio["key"] == "generation/v2/vid/audio/mix_r1_final.m4a" and audio["key"] in cloud
    paths = []
    for i, s in enumerate(segs):
        p = tmp_path / f"s{i}.ts"
        p.write_bytes(cloud[s["key"]])
        paths.append(str(p))
    (tmp_path / "a.m4a").write_bytes(cloud[audio["key"]])
    out = str(tmp_path / "out.mp4")
    media.mux_final(paths, str(tmp_path / "a.m4a"), out, fps=tl["fps"])                         # what the finalize step does with them
    assert abs(media.ffprobe_duration(out) - float(tl["duration"])) < 1 / 30 and _frames(out) == 420 and _decode_ok(out)


def test_the_timeline_step_refuses_a_source_that_is_not_the_persons_own(cloud):
    from engine.handlers import timeline_handler
    plan = _rec_plan()
    plan["sources"][0]["s3"]["key"] = "v/user-2/0123456789abcdef/original.mp4"
    cloud["generation/v2/vid/plan_r1.json"] = json.dumps(plan)
    with pytest.raises(rr.RecordingError):
        timeline_handler.handler({"video_id": "vid", "user_id": "user-1", "plan_key": "generation/v2/vid/plan_r1.json", "rev": 1, "mode": "final", "beats": []}, None)
    assert "generation/v2/vid/timeline_r1.json" not in cloud
    long = _rec_plan(duration=14 * 60.0)
    cloud["generation/v2/vid/plan_r1.json"] = json.dumps(long)
    os.environ["RECORDING_PROBE"] = "0"
    try:
        with pytest.raises(ValueError, match="too long"):
            timeline_handler.handler({"video_id": "vid", "user_id": "user-1", "plan_key": "generation/v2/vid/plan_r1.json", "rev": 1, "mode": "final", "beats": []}, None)
    finally:
        del os.environ["RECORDING_PROBE"]


def test_the_stages_that_assumed_beats_are_safe_for_a_recording_plan(monkeypatch):
    from engine import awsio, edit_progress, edits
    from engine.handlers import edit_prep_handler
    plan = _plan()
    with pytest.raises(edits.EditError):
        edits.apply_ops(plan, [{"op": "delete", "id": "b1"}])                                   # the scene editor cannot change it
    monkeypatch.setattr(awsio, "get_json", lambda key: plan)
    monkeypatch.setattr(edit_progress, "set_phase", lambda *a, **k: None)
    out = edit_prep_handler.handler({"video_id": "vid", "plan_key": "k", "rev": 2}, None)
    assert out["beat_ids"] == [] and out["rev"] == 2                                             # a re-render has no beats to voice
    root = os.path.join(os.path.dirname(__file__), "..", "lambdas", "engine", "handlers")
    assert 'plan.get("beats") or []' in open(os.path.join(root, "recover_handler.py"), encoding="utf-8").read()   # a resumed run of a recording plan has no beat ids
    assert 'plan.get("kind") == "recording"' in open(os.path.join(root, "editor_get.py"), encoding="utf-8").read()
    assert 'tl.get("kind") != "recording"' in open(os.path.join(root, "finalize_handler.py"), encoding="utf-8").read()   # no scene posters of render chunks
    from common import i18n, making
    assert "recording" in i18n.t("edit.recording", "en") and "grabación" in i18n.t("edit.recording", "es")
    assert json.loads(making.manifest(plan))["scenes"] == []                                    # the Making screen's manifest: no scenes, no error


def test_the_first_video_gate_checks_what_the_engine_made_not_the_persons_recording():
    tl = _tl(_plan(duration=85.06))
    quiet = {"max_db": -1.2, "silences": [(20.0, 26.0)]}                                        # the person paused for six seconds: theirs to keep
    checks = first_gate.post_checks("x.mp4", duration=85.03 + 2.4, target_seconds=30, tl=tl, plan=_plan(), audio=lambda *a: quiet, black=lambda *a: [(30.0, 33.0)], motion=lambda *a: 0.0)
    assert {c["name"]: c["ok"] for c in checks} == {"duration": True, "audio_peak": True}
    assert not first_gate.post_checks("x.mp4", duration=60.0, target_seconds=30, tl=tl, audio=lambda *a: quiet)[0]["ok"]            # a file that lost 25 seconds is the engine's fault
    assert [c["name"] for c in first_gate.post_checks("x.mp4", duration=85.03, target_seconds=30, tl=tl, audio=lambda *a: None) if not c["ok"]] == ["audio_present"]
    assert not first_gate.post_checks("x.mp4", duration=85.03, target_seconds=30, tl=tl, audio=lambda *a: {"max_db": 0.0, "silences": []})[1]["ok"]


def test_the_self_check_of_the_render_function_passes_on_this_ffmpeg():
    res = rr.selftest(seconds=2.0, src_size=(360, 640), out=("9:16", "720p"))
    assert res["ok"] is True and res["sps_equal"] and res["pps_equal"] and res["joined_s"] == res["expected_s"] and res["caption_states"] > 0
    assert set(res["tags"]) == {"range", "colorspace", "color_primaries", "color_trc"}
    from engine.handlers import render_chunk_handler
    src = open(render_chunk_handler.__file__, encoding="utf-8").read()
    assert src.index('event.get("op") == "recording_selftest"') < src.index("mark_ops.run(event, context)")
