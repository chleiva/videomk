"""R530 (dynamic motion v2, item 1 for recording-led videos): Dynamic on a video led by the person's own recording changes ONLY its captions, into the bold pop captions of every other
dynamic video (engine/recording_render.CaptionStrip + pop_captions). The film, its sound and its cuts are never touched, and a calm recording-led video is byte for byte what it was.

Deterministic: no AWS, no model, no network, no ffmpeg; invented neutral caption text only."""
import numpy as np

from common import delivery, motion_record, motion_style
from engine import format_options
from engine import recording_render as rr
from engine.frame import Frame
from engine.renderer import output_size

TEXT = "This is a neutral line of test words about a quiet street and a small shop that opens early every day."


def _cue(t0=0.6, step=0.42, text=TEXT):
    toks = text.split()
    words = [[w, round(t0 + i * step, 3), round(t0 + i * step + step * 0.85, 3)] for i, w in enumerate(toks)]
    return {"t0": t0, "t1": round(words[-1][2] + 0.1, 3), "text": text, "words": words}


def _plan(**extra):
    d = 30.0
    return {"kind": "recording", "title": "A note from the garden", "language": "en", "theme": "midnight", "frame": {"aspect": "9:16", "resolution": "1080p"}, "beats": [], "captions": True,
            "sources": [{"id": "R1", "s3": {"bucket": "media-bucket", "key": "v/user-1/0123456789abcdef/original.mp4"}, "duration": d, "w": 1080, "h": 1920, "rotation": 0, "has_audio": True}],
            "spine": [{"src": "R1", "src_start": 0.0, "src_end": d, "out_start": 0.0, "out_end": d}],
            "layers": {"captions": {"language": "en", "from": "speech", "cues": [_cue()]}}, **extra}


def _tl(plan):
    frame = format_options.frame_of(plan)
    tl = rr.build_timeline(plan, video_id="vid", fps=30, width=frame["width"], height=frame["height"], frame=frame)
    tl["frame"] = frame
    return tl


def _strip(dynamic, t0=0.0, text=TEXT, draft=False):
    fr = Frame.parse("9:16", "1080p")
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "theme": "midnight", "frame": {"aspect": "9:16", "resolution": "1080p"}, **({"motion_style": "dynamic"} if dynamic else {})}
    pages = rr.caption_pages({"language": "en", "from": "speech", "cues": [_cue(text=text)]}, fr, 60.0)
    return rr.CaptionStrip(tl, pages, output_size(tl, draft), t0=t0, draft=draft), pages


def test_a_calm_recording_timeline_and_its_chunk_hashes_do_not_change():
    calm = _tl(_plan())
    assert "motion_style" not in calm
    asked = _tl(_plan(motion_style="dynamic"))
    assert asked["motion_style"] == "dynamic"
    hc, hd = [c["hash"] for c in rr.chunk_plan(calm)], [c["hash"] for c in rr.chunk_plan(asked)]
    assert hc[0] != hd[0]                                   # the chunk with captions is a new segment
    assert "motion_style" not in rr.chunk_timeline(calm, 0, 1) and rr.chunk_timeline(asked, 0, 1)["motion_style"] == "dynamic"
    off = _plan(motion_style="dynamic", captions=False, layers={})
    assert "motion_style" not in _tl(off)                 # captions off: nothing to pop, nothing written
    assert "motion_style" not in _tl(_plan(motion_style="dynamic", reduced_motion=True))


def test_the_calm_strip_imports_nothing_dynamic_and_is_unchanged_by_the_new_code():
    calm, pages = _strip(False)
    assert calm.popped == {}
    explicit = rr.CaptionStrip({"fps": 30, "width": 1080, "height": 1920, "theme": "midnight", "frame": {"aspect": "9:16", "resolution": "1080p"}}, pages, (1080, 1920), pop=False)
    for n in (20, 45, 90, 150):
        assert calm.frame_bytes(n) == explicit.frame_bytes(n)
    assert (calm.top, calm.h, calm.y) == (explicit.top, explicit.h, explicit.y)


def test_pop_captions_on_a_recording_are_big_words_that_pop_and_stay_in_the_band():
    dyn, pages = _strip(True)
    calm, _ = _strip(False)
    assert set(dyn.popped) == set(range(len(pages)))
    t = 1.5
    n = int(round(t * 30))
    a, b = np.frombuffer(dyn.frame_bytes(n), np.uint8).reshape(dyn.h, dyn.w, 4), np.frombuffer(calm.frame_bytes(n), np.uint8).reshape(calm.h, calm.w, 4)
    assert (a[..., 3] > 0).sum() > 2000 and (a.shape != b.shape or not np.array_equal(a, b))
    assert dyn.y <= calm.y and dyn.y + dyn.h <= 1920      # the band reaches the taller pop box, inside the frame
    # 1 to 3 words on screen at once, the spring moves frame by frame and then settles into one drawing
    st = [dyn.state(t0) for t0 in np.arange(0.5, 4.0, 1 / 30.0)]
    chunks = {(s[1], s[2]) for s in st if s}
    assert len(chunks) >= 4 and all(1 <= len(dyn.popped[i][j]["tokens"]) <= 3 for i, j in chunks)
    assert any(s and s[3] == -1.0 for s in st) and any(s and 0 <= s[3] < rr.POP_SETTLE_S for s in st)


def test_chunk_frames_equal_whole_video_frames_for_pop_captions():
    whole, _ = _strip(True)
    part, _ = _strip(True, t0=2.0)
    for n in range(0, 90, 7):
        assert part.frame_bytes(n) == whole.frame_bytes(60 + n)


def test_another_script_keeps_the_calm_caption_drawer():
    dyn, _ = _strip(True, text="Это нейтральная строка тестовых слов о тихой улице и маленьком магазине")
    calm, _ = _strip(False, text="Это нейтральная строка тестовых слов о тихой улице и маленьком магазине")
    assert dyn.popped == {}
    assert dyn.frame_bytes(40) == calm.frame_bytes(40)


def test_the_split_layouts_caption_column_keeps_the_calm_drawer():
    fr = Frame.parse("9:16", "1080p")
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "theme": "midnight", "frame": {"aspect": "9:16", "resolution": "1080p"}, "motion_style": "dynamic"}
    pages = rr.caption_pages({"language": "en", "from": "speech", "cues": [_cue()]}, fr, 60.0)
    assert rr.CaptionStrip(tl, pages, (1080, 1920), frame=fr).popped == {}
    assert not rr.pop_captions({"motion_style": "dynamic"}, pages, split={"side": "left"})


def test_the_record_says_only_the_captions_changed_on_a_recording():
    e = motion_record.entry({"motion_style": "dynamic"}, _plan(motion_style="dynamic"))
    assert e["status"] == "adapted" and e["delivered"] == "captions" and e["reason"] == "motion_own_recording_captions"
    assert "only the captions" in delivery.line(e, "en") and "solo los subtítulos" in delivery.line(e, "es")
    assert "자막만" in delivery.line(e, "ko") and "字幕だけ" in delivery.line(e, "ja")
    off = motion_record.entry({"motion_style": "dynamic"}, _plan(motion_style="dynamic", captions=False, layers={}))
    assert off["status"] == "not_available" and "own recording" in delivery.line(off, "en")


def test_the_picker_greys_dynamic_only_for_reduced_motion_and_says_a_recording_gets_captions():
    caps = motion_style.capabilities("en", {"motion_dynamic_enabled": True})["motion_style"]
    assert caps["disabled_when"] == ["reduced_motion"] and "reduced motion" in caps["reduced_note"]
    note = next(o["note"] for o in caps["options"] if o["id"] == "dynamic")
    assert "recording gets only the pop captions" in note and "beat" not in note.lower()
    for loc in ("es", "ko", "ja"):
        c = motion_style.capabilities(loc, {"motion_dynamic_enabled": True})["motion_style"]
        assert c["reduced_note"] and c["reduced_note"] != caps["reduced_note"]
