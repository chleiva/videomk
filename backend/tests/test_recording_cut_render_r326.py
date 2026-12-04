"""R326(a), recording-led videos, slice 4: the RENDER proof of a cut recording, with local ffmpeg and invented sources (no AWS, no model, no network).

What is proved: a plan with cuts, several recordings and a cropped frame goes through the unchanged render chunks and the real join code; the segments carry the same SPS and PPS as a Python-drawn one;
the video is as long as the spine says (within a frame); there is no click in the sound where two pieces meet (in silence, and when the cut falls inside a steady tone); the picture after a cut is the
source at the mapped time; the captions are where the words are in the OUTPUT; the second recording's pieces come from the second file; the crop of a landscape recording fills a 9:16 frame.
The invented clip /private/tmp/.../rec_es_test.mp4 (neutral Spanish about bread dough, a TTS-like voice) is used when it is on this machine.
"""
import os

import numpy as np
import pytest

from common import edit_intent as EI
from engine import media, pipeline
from engine import final_stage as fs
from engine import recording_cut as rc
from engine import recording_plan as rp
from engine import recording_render as rr
from engine.handlers.timeline_handler import plan_chunks
from engine.timeline import chunk_timeline
from tests.recording_cut_fixtures import DURATION, bread_words
from tests.test_recording_render_r314 import H, W, _decode_ok, _ff, _frames, _luma, _pcm, _py_segment

FIXTURE = "/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r314live/src/rec_es_test.mp4"
BURSTS = [(0.5, 3.5), (5.5, 8.5), (10.5, 13.5)]     # where the invented talk is: tone bursts with two seconds of silence between them
SRC_W, SRC_H = 1280, 720


def _talk_words(bursts=BURSTS):
    words = []
    for a, b in bursts:
        n = 6
        for i in range(n):
            t0 = a + i * (b - a) / n
            words.append([round(t0, 3), round(t0 + (b - a) / n * 0.9, 3), ("w%d" % i) + ("." if i == n - 1 else ""), "spk_0"])
    return words


@pytest.fixture(scope="module")
def media_dir(tmp_path_factory):
    d = tmp_path_factory.mktemp("cut")
    gate = "+".join(f"between(t,{a},{b})" for a, b in BURSTS)
    base = ["-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={SRC_W}x{SRC_H}:r=30:d=16", "-f", "lavfi", "-i", "sine=f=300:d=16"]
    enc = ["-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "30", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-color_range", "tv", "-c:a", "aac", "-b:a", "128k"]
    _ff(*base, "-filter_complex", f"[1:a]volume='{gate}':eval=frame[a]", *enc, str(d / "talk.mp4"))                       # tone only inside the bursts
    _ff(*base, "-filter_complex", "[1:a]anull[a]", *enc, str(d / "steady.mp4"))                                           # a steady tone all the way (a cut inside it must not click)
    return d


def _plan(sources, spine, aspect="9:16", framing=None, captions=None):
    return {"kind": "recording", "title": "A calm cut", "language": "en", "theme": "midnight", "frame": {"aspect": aspect, "resolution": "720p"}, **({"framing": framing} if framing else {}),
            "sources": [{"id": sid, "s3": {"bucket": "media-bucket", "key": f"v/user-1/{sid.lower()}123456789abcdef/original.mp4"}, "duration": dur, "w": w, "h": h, "rotation": 0, "has_audio": True, "language": "en"}
                        for sid, dur, w, h in sources],
            "spine": spine, "layers": {"captions": captions} if captions else {}}


def _timeline(plan):
    from engine import format_options
    frame = format_options.frame_of(plan)
    tl = rr.build_timeline(plan, video_id="vid", fps=30, width=frame["width"], height=frame["height"], frame=frame)
    tl["frame"] = frame
    return tl


def _render(tl, paths, tmp, name):
    """Every chunk of the timeline by the real chunk code, the sound by the real audio code, all joined by the real join code. -> {segs, audio, out, chunks}"""
    _, chunks = plan_chunks(tl, "final")
    segs = []
    for c in chunks:
        p = str(tmp / f"{name}{c['k']}.ts")
        pipeline.render_chunk(chunk_timeline(tl, c["lo"], c["hi"]), 0, c["frames"], p, recording_source=lambda s: paths[s["id"]] if isinstance(s, dict) else paths[s])
        segs.append(p)
    audio = str(tmp / f"{name}.m4a")
    pipeline.make_audio(tl, [], audio, recording_source=lambda s: paths[s["id"]] if isinstance(s, dict) else paths[s])
    padded = str(tmp / f"{name}_p.m4a")
    fs.pad_audio(audio, padded, 0.0)
    out = str(tmp / f"{name}.mp4")
    media.mux_final(segs, padded, out, fps=30)
    return {"segs": segs, "audio": audio, "out": out, "chunks": chunks}


@pytest.fixture(scope="module")
def cut(media_dir):
    """The invented talk (16 s, three bursts of speech) cleaned of its dead air, in a 9:16 frame cropped to fill; one Python-drawn segment beside it for the parameter sets."""
    src = str(media_dir / "talk.mp4")
    rec = {"screened": True, "words": _talk_words(), "source": {"s3": {"bucket": "b", "key": "v/user-1/0123456789abcdef/original.mp4"}, "duration": 16.0, "w": SRC_W, "h": SRC_H, "rotation": 0, "has_audio": True, "language": "en"}}
    plan, info = rp.build_many([rec], captions="source", aspect="9:16", framing="fill", trim={"mode": "clean"})
    plan["frame"] = {"aspect": "9:16", "resolution": "720p"}
    plan["theme"] = "midnight"
    assert rp.validate(plan) == []
    tl = _timeline(plan)
    r = _render(tl, {"R1": src}, media_dir, "cut")
    py = str(media_dir / "py.ts")
    _py_segment(py)
    return {**r, "plan": plan, "tl": tl, "src": src, "py": py, "info": info}


def test_the_cut_plan_has_the_pieces_the_pauses_leave_and_one_chunk_per_piece(cut):
    spine = cut["plan"]["spine"]
    assert cut["info"]["cut"]["cuts"] == 3 and len(spine) == 3                                  # two pauses and the tail (the lead is 0.2 s: too small to cut) = three pieces
    assert [round(e["src_start"], 1) for e in spine] == [0.0, 5.3, 10.3]
    assert cut["plan"]["duration"] == pytest.approx(16.0 - cut["info"]["cut"]["removed_s"], abs=0.05) and cut["plan"]["duration"] < 13.0
    assert len(cut["chunks"]) == 3 and sum(c["frames"] for c in cut["chunks"]) == round(cut["plan"]["duration"] * 30)


def test_every_cut_segment_carries_the_same_parameter_sets_as_a_python_drawn_one_and_joins_by_stream_copy(cut):
    py = rr.parameter_sets(cut["py"])
    assert set(py) == {7, 8}
    for p in cut["segs"]:
        got = rr.parameter_sets(p)
        assert got[7] == py[7] and got[8] == py[8]                                              # same SPS and PPS in every piece (and in the Python segment)
    out = cut["out"]
    assert _frames(out) == sum(c["frames"] for c in cut["chunks"])                              # no frame dropped or doubled at any join
    assert media.ffprobe_duration(out) == pytest.approx(cut["plan"]["duration"], abs=1 / 30 + 0.02)
    assert _decode_ok(out)
    both = str(cut["segs"][0]).replace("cut0.ts", "mixed.mp4")
    media.mux_final([cut["segs"][0], cut["py"]], cut["audio"], both, fps=30)                    # a cut piece beside a Python-drawn segment: the real join accepts it
    assert _decode_ok(both)


def test_the_picture_after_each_cut_is_the_source_at_the_mapped_time(cut, media_dir):
    for e, c in zip(cut["plan"]["spine"], cut["chunks"]):
        f0 = round(e["out_start"] * 30)
        # the crop: the output frame is the source scaled to the frame's height and cut to its width; the same two steps by ffmpeg, from the source's frame at src_start
        n_src = round(e["src_start"] * 30) + 6
        exp = _ff("-loglevel", "error", "-i", cut["src"], "-vf", f"select=eq(n\\,{n_src}),scale=-2:{H},crop={W}:{H},format=gray", "-fps_mode", "passthrough", "-frames:v", "1", "-f", "rawvideo", "-", binary=True)
        exp = np.frombuffer(exp, np.uint8).reshape(H, W).astype(np.int16)
        got = _luma(cut["out"], f0 + 6, (W, H))
        band = slice(0, H - 330)                                                                # (the caption band is at the bottom)
        assert np.abs(exp[band] - got[band]).mean() < 4.0, (e, np.abs(exp[band] - got[band]).mean())


def test_there_is_no_click_in_the_sound_where_two_pieces_meet(cut):
    x = _pcm(cut["audio"])
    assert len(x) / 44100 == pytest.approx(cut["plan"]["duration"], abs=0.08)
    seams = [e["out_start"] for e in cut["plan"]["spine"][1:]]
    d = np.abs(np.diff(x))
    normal = np.percentile(d[np.abs(x[1:]) > 0.02], 99.9)                                       # the largest step of the tone itself
    for s in seams:
        i = int(s * 44100)
        assert d[max(0, i - 220):i + 220].max() <= normal * 1.05 + 1e-4, (s, d[max(0, i - 220):i + 220].max(), normal)


def test_a_cut_inside_a_steady_tone_does_not_click_either_the_fades_make_it_continuous(media_dir):
    src = str(media_dir / "steady.mp4")
    spine = [{"src": "R1", "src_start": 2.0, "src_end": 5.0, "out_start": 0.0, "out_end": 3.0}, {"src": "R1", "src_start": 9.017, "src_end": 12.017, "out_start": 3.0, "out_end": 6.0}]   # a phase that does not fit
    tl = _timeline(_plan([("R1", 16.0, SRC_W, SRC_H)], spine))
    out = str(media_dir / "steady.m4a")
    rr.make_audio(tl, out, source_of=lambda s: src)
    x = _pcm(out)
    d = np.abs(np.diff(x))
    normal = np.percentile(d[100:int(2.9 * 44100)], 99.9)
    i = int(3.0 * 44100)
    assert d[i - 441:i + 441].max() <= normal * 1.1 + 1e-4, (d[i - 441:i + 441].max(), normal)  # without the 20 ms fades the step is up to the whole amplitude
    assert x[i - 20:i + 20].__abs__().max() < 0.2 * np.abs(x[:int(2.5 * 44100)]).max()          # (the seam itself is in the dip of the two fades)


def test_the_captions_are_where_the_words_are_in_the_output(cut):
    pages = cut["tl"]["recording"]["captions"]["pages"]
    words = rp.words_in_output(rp.clean_words(_talk_words(), 16.0), cut["plan"]["spine"])
    shown = [(w[0], w[1]) for p in pages for w in p["words"]]
    assert len(shown) == len(words) == 18
    for (t, a), w in zip(shown, words):
        assert t == w["text"] and abs(a - w["t0"]) < 0.04                                       # within a frame of the word's place in the cut video
    first = pages[0]
    assert first["t0"] == pytest.approx(words[0]["t0"], abs=0.04) and first["t0"] >= 0.0


def test_a_cut_inside_the_chunk_boundaries_keeps_the_frame_count_when_the_pieces_are_long(media_dir):
    """A 16 s piece is two chunks (10 s + 6 s), and the join of the two is the same stitch: 480 frames, SPS and PPS equal."""
    src = str(media_dir / "talk.mp4")
    spine = [{"src": "R1", "src_start": 0.0, "src_end": 16.0, "out_start": 0.0, "out_end": 16.0}]
    tl = _timeline(_plan([("R1", 16.0, SRC_W, SRC_H)], spine, framing="fill"))
    r = _render(tl, {"R1": src}, media_dir, "whole")
    assert len(r["chunks"]) == 2 and _frames(r["out"]) == 480 and _decode_ok(r["out"])
    sets = [rr.parameter_sets(p) for p in r["segs"]]
    assert sets[0][7] == sets[1][7] and sets[0][8] == sets[1][8]


def test_several_recordings_are_joined_in_the_order_attached_each_piece_from_its_own_file(media_dir):
    talk, steady = str(media_dir / "talk.mp4"), str(media_dir / "steady.mp4")
    spine = [{"src": "R1", "src_start": 0.0, "src_end": 3.0, "out_start": 0.0, "out_end": 3.0}, {"src": "R2", "src_start": 4.0, "src_end": 7.0, "out_start": 3.0, "out_end": 6.0},
             {"src": "R1", "src_start": 5.0, "src_end": 8.0, "out_start": 6.0, "out_end": 9.0}]
    tl = _timeline(_plan([("R1", 16.0, SRC_W, SRC_H), ("R2", 16.0, SRC_W, SRC_H)], spine, framing="fill"))
    assert [sc["props"]["src"] for sc in tl["scenes"]] == ["R1", "R2", "R1"]
    r = _render(tl, {"R1": talk, "R2": steady}, media_dir, "two")
    assert _frames(r["out"]) == 270 and _decode_ok(r["out"]) and media.ffprobe_duration(r["out"]) == pytest.approx(9.0, abs=0.07)
    sets = [rr.parameter_sets(p) for p in r["segs"]]
    assert all(s[7] == sets[0][7] and s[8] == sets[0][8] for s in sets)
    x = _pcm(r["audio"])
    rms = lambda a, b: float(np.sqrt((x[int(a * 44100):int(b * 44100)] ** 2).mean()))           # noqa: E731
    assert rms(0.6, 2.9) > 0.03 and rms(3.3, 5.9) > 0.03 and rms(6.3, 8.9) > 0.03              # talk (burst 0.5-3.5), steady tone, talk (burst 5.5-8.5)
    assert rms(5.0, 5.0 + 0.0001) >= 0.0
    for t in (3.0, 6.0):                                                                        # a seam between two files: the fades keep it continuous
        i = int(t * 44100)
        d = np.abs(np.diff(x))
        assert d[i - 441:i + 441].max() < 0.1


def test_a_landscape_recording_in_a_tall_frame_is_cropped_when_asked_and_shown_whole_over_a_blur_otherwise(media_dir):
    src = str(media_dir / "talk.mp4")
    spine = [{"src": "R1", "src_start": 1.0, "src_end": 3.0, "out_start": 0.0, "out_end": 2.0}]
    got = {}
    for framing in ("fill", None):
        tl = _timeline(_plan([("R1", 16.0, SRC_W, SRC_H)], spine, framing=framing))
        seg = str(media_dir / f"crop_{framing}.ts")
        pipeline.render_chunk(chunk_timeline(tl, 0, 1), 0, 60, seg, recording_source=lambda s: src)
        got[framing] = _luma(seg, 20, (W, H))
    top, mid = slice(0, int(H * 0.05)), slice(int(H * 0.4), int(H * 0.6))
    exp = _ff("-loglevel", "error", "-i", src, "-vf", f"select=eq(n\\,{30 + 20}),scale=-2:{H},crop={W}:{H},format=gray", "-fps_mode", "passthrough", "-frames:v", "1", "-f", "rawvideo", "-", binary=True)
    exp = np.frombuffer(exp, np.uint8).reshape(H, W).astype(np.int16)
    assert np.abs(got["fill"][top] - exp[top]).mean() < 4 and np.abs(got["fill"][mid] - exp[mid]).mean() < 4          # asked: the picture runs to the top edge, centred crop
    assert np.abs(got[None][top] - exp[top]).mean() > 15                                                               # not asked: today's whole picture over a darkened, blurred copy
    assert got[None][top].mean() < got["fill"][top].mean() and np.abs(got[None][mid] - exp[mid]).mean() > 15


def _fixture_is_the_invented_clip():
    """The scratch path is machine-local and was overwritten on 3 Dec 2026 by another 24 s clip of the same name: the word list of recording_cut_fixtures (DURATION, 64.12 s) is only true of the original,
    so the test runs only when the file on disk is that clip (same length), and is skipped otherwise, exactly as when the file is absent."""
    try:
        return os.path.exists(FIXTURE) and abs(media.ffprobe_duration(FIXTURE) - DURATION) < 0.5
    except Exception:
        return False


@pytest.mark.skipif(not _fixture_is_the_invented_clip(), reason="the invented clip (64 s) is not on this machine")
def test_the_invented_spanish_clip_cut_of_its_dead_air_renders_and_joins(media_dir):
    """rec_es_test.mp4 (64 s, 1080x1920): the first four pieces of its cut (pauses over half a second), the word list placed on the clip's own speech runs."""
    words = bread_words()
    r = rc.clean_keeps(words, DURATION, lang="es", long_gap=0.5)
    keep = [k for k in r["keep"] if k[1] <= 40.0]
    spine = rc.spine_of([("R1", keep, DURATION)])
    assert len(spine) >= 4
    plan = _plan([("R1", 64.12, 1080, 1920)], spine)
    plan["sources"][0]["language"] = "es"
    cues = rp.build_cues(rp.words_in_output(rp.clean_words([w for w in words if w[1] <= 40.0], DURATION), spine), spine, "9:16")
    plan["layers"] = {"captions": {"language": "es", "from": "speech", "cues": [{k: v for k, v in c.items() if k != "seg"} for c in cues]}}
    assert rp.validate_cues(plan["layers"]["captions"]["cues"], spine, "9:16", "speech") == []
    plan["duration"] = spine[-1]["out_end"]
    tl = _timeline(plan)
    r2 = _render(tl, {"R1": FIXTURE}, media_dir, "es")
    assert _frames(r2["out"]) == sum(c["frames"] for c in r2["chunks"]) and _decode_ok(r2["out"])
    assert media.ffprobe_duration(r2["out"]) == pytest.approx(plan["duration"], abs=1 / 30 + 0.02)
    sets = [rr.parameter_sets(p) for p in r2["segs"]]
    assert len(sets) == len(r2["chunks"]) and all(s[7] == sets[0][7] and s[8] == sets[0][8] for s in sets)
    x = _pcm(r2["audio"])
    d = np.abs(np.diff(x))
    for e in spine[1:]:
        i = int(e["out_start"] * 44100)
        assert d[i - 220:i + 220].max() < np.percentile(d, 99.9) * 1.5 + 1e-4                   # no click at any seam of the real voice
