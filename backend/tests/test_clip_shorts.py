"""W3.3 (docs/CLIP_SHORTS.md): "Make shorts" from a creator's recording. Deterministic: no model (the selection call is replayed from tests/fixtures/clip_shorts/select_calls.json,
recorded once by backend/scripts/clip_shorts_capture.py), no network, the AWS calls on moto, the picture proof by local ffmpeg on an invented clip."""
import copy
import json
import math
import os
import uuid

import numpy as np
import pytest

import clip_shorts_api
from common import clip_shorts as C
from common import delivery, plans, wallet
from engine import clip_shorts_plan as csp
from engine import recording_plan as rp
from tests.test_video_retry import BUCKET, env  # noqa: F401  (fixture)

HERE = os.path.dirname(os.path.abspath(__file__))
FX = os.path.join(HERE, "fixtures")
USER = "u1"
CALLS = json.load(open(os.path.join(FX, "clip_shorts", "select_calls.json"), encoding="utf-8"))


def _rec(rel="clip_shorts/interview_600s.json"):
    return json.load(open(os.path.join(FX, rel), encoding="utf-8"))


def _parts(rec):
    dur = float(rec["source"]["duration"])
    w = C.words_of(rec["words"], dur)
    return w, C.sentences_of(w), dur


def _replay(run):
    """A recorded call answered again: the system prompt and the user message must be exactly what was recorded (a changed prompt needs a new capture)."""
    def ask(system, user, max_tokens):
        assert system == CALLS["system"] and user == run["user"] and max_tokens == C.MAX_TOKENS
        return run["text"]
    return ask


def _no_word_cut(words, c, dur):
    """The clip holds its words whole and none of the neighbours' (within one frame of the grid)."""
    i0, i1 = c["first_word"], c["last_word"]
    f = 1.0 / C.FPS
    assert c["start_s"] <= words[i0][0] + 1e-6 and c["end_s"] >= min(words[i1][1], dur) - f - 1e-6
    if i0 > 0:
        assert c["start_s"] >= words[i0 - 1][1] - f - 1e-6
    if i1 + 1 < len(words):
        assert c["end_s"] <= words[i1 + 1][0] + f + 1e-6
    for t in (c["start_s"], c["end_s"]):
        assert abs(t * C.FPS - round(t * C.FPS)) < 1e-4 or t == dur   # on the 30 fps grid


# ------------------------------------------------------------------------------------------------ sentences and snapping
def test_sentences_start_and_end_on_words_and_cover_every_word_once():
    w, s, _ = _parts(_rec())
    assert s[0]["i0"] == 0 and s[-1]["i1"] == len(w) - 1
    for a, b in zip(s, s[1:]):
        assert b["i0"] == a["i1"] + 1
        assert a["ends"] or b["a"] - a["b"] >= C.SENTENCE_GAP_S
    assert {x["speaker"] for x in s} == {"S1", "S2", "S3"}


def test_snap_keeps_a_breath_but_never_touches_the_neighbouring_words():
    words = [[0.5, 0.9, "Hello.", "S1"], [0.95, 1.4, "Then", "S1"], [1.42, 2.0, "this.", "S1"], [3.0, 3.4, "Next", "S1"]]
    a, b = C.snap(words, 1, 2, 10.0)
    assert 0.925 <= a <= 0.95 and abs(a * 30 - round(a * 30)) < 1e-4   # half way into the 50 ms gap, on the grid, before "Then"
    assert 2.0 <= b <= 2.45 + 1e-9                                   # a breath after "this.", far from "Next"
    a, b = C.snap(words, 0, 0, 10.0)
    assert a == pytest.approx(round(0.25 * 30) / 30, abs=1 / 30) and b <= (0.9 + 0.95) / 2 + 1e-9
    a, b = C.snap(words, 3, 3, 3.5)
    assert b <= 3.5 + 1e-9                                           # never past the file


def test_every_clip_of_every_recorded_answer_and_of_the_fallback_cuts_no_word():
    for run in CALLS["runs"]:
        rec = _rec(run["fixture"])
        w, s, dur = _parts(rec)
        clips, _ = C.validate(run["text"], w, s, dur, want=C.want_for(dur))
        for c in clips + C.fallback(w, s, dur, lang=rec["source"]["language"], want=5):
            _no_word_cut(w, c, dur)
            assert C.MIN_S - 1e-6 <= c["seconds"] <= C.MAX_S + 1.0


# ------------------------------------------------------------------------------------------------ the validation corpus
def _corpus():
    return _parts(_rec())


@pytest.mark.parametrize("bad,reason", [
    ({"start": 0, "end": 4, "title": "x", "why": "", "hook": 50}, "ids"),            # outside the recording (ids start at 1)
    ({"start": 70, "end": 999, "title": "x", "why": "", "hook": 50}, "ids"),
    ({"start": 30, "end": 20, "title": "x", "why": "", "hook": 50}, "order"),
    ({"start": True, "end": 5, "title": "x", "why": "", "hook": 50}, "ids"),
    ({"start": "a", "end": 5, "title": "x", "why": "", "hook": 50}, "shape"),
    ({"start": 30, "end": 36, "title": "  ", "why": "", "hook": 50}, "title"),
    ("not an object", "shape"),
])
def test_a_bad_proposal_is_dropped_with_its_reason(bad, reason):
    w, s, dur = _corpus()
    clips, dropped = C.validate({"clips": [bad]}, w, s, dur)
    assert clips == [] and dropped == [{"n": 1, "reason": reason}]


def test_an_answer_that_is_not_json_or_has_no_clips_gives_nothing():
    w, s, dur = _corpus()
    assert C.validate("{oops", w, s, dur) == ([], [{"n": 0, "reason": "shape"}])
    assert C.validate({"items": []}, w, s, dur)[0] == []


def test_a_too_long_proposal_is_shortened_at_a_sentence_end_and_a_short_one_lengthened():
    w, s, dur = _corpus()
    clips, _ = C.validate({"clips": [{"start": 73, "end": 82, "title": "Long", "why": "", "hook": 60}]}, w, s, dur)
    assert len(clips) == 1 and clips[0]["adjusted"] == "shortened" and clips[0]["seconds"] <= C.MAX_S and clips[0]["first_sentence"] == 73
    one = next(x["id"] for x in s if x["b"] - x["a"] < 8 and 73 <= x["id"] <= 80)
    clips, _ = C.validate({"clips": [{"start": one, "end": one, "title": "Short", "why": "", "hook": 60}]}, w, s, dur)
    assert clips and clips[0]["seconds"] >= C.MIN_S and clips[0]["adjusted"] == "lengthened"


def test_one_sentence_longer_than_a_short_cannot_be_cut_inside_and_is_dropped():
    words = [[i * 0.5, i * 0.5 + 0.4, "word", "S1"] for i in range(150)] + [[75.0, 75.4, "end.", "S1"]]   # 75 s with no mark and no pause
    s = C.sentences_of(words)
    assert len(s) == 1
    assert C.validate({"clips": [{"start": 1, "end": 1, "title": "x", "why": "", "hook": 1}]}, words, s, 80.0) == ([], [{"n": 1, "reason": "length"}])


def test_overlapping_proposals_keep_the_stronger_and_extra_ones_are_dropped():
    w, s, dur = _corpus()
    ans = {"clips": [{"start": 12, "end": 16, "title": "A", "why": "", "hook": 40}, {"start": 13, "end": 17, "title": "B", "why": "", "hook": 90},
                     {"start": 40, "end": 44, "title": "C", "why": "", "hook": 50}, {"start": 56, "end": 60, "title": "D", "why": "", "hook": 50}]}
    clips, dropped = C.validate(ans, w, s, dur, want=2)
    assert [c["title"] for c in clips] == ["B", "C"]
    assert {"n": 1, "reason": "overlap"} in dropped and {"n": 4, "reason": "extra"} in dropped


def test_a_small_overlap_is_allowed_up_to_its_share():
    a = {"start_s": 0.0, "end_s": 30.0, "seconds": 30.0}
    assert C._overlap(a, {"start_s": 25.0, "end_s": 50.0, "seconds": 25.0}) <= C.OVERLAP_SHARE * 25.0
    assert C._overlap(a, {"start_s": 20.0, "end_s": 50.0, "seconds": 30.0}) > C.OVERLAP_SHARE * 30.0


def test_speaker_continuity():
    w = [[i, i + 0.5, "w", spk] for i, spk in enumerate("AAAAAAAAAB")]
    assert C.speakers_ok(w, 0, 9, "A")
    assert not C.speakers_ok(w, 0, 9, "B")                                       # opens on someone else's line
    w3 = [[i, i + 0.5, "w", spk] for i, spk in enumerate("AAAAAABBCC")]
    assert not C.speakers_ok(w3, 0, 9, "A")                                      # three people: a conversation fragment
    half = [[i, i + 0.5, "w", spk] for i, spk in enumerate("AAAAABBBBB")]
    assert not C.speakers_ok(half, 0, 9, "A")                                    # nobody leads it
    assert C.speakers_ok([[0, 1, "w", ""], [1, 2, "w", ""]], 0, 1, "")           # no labels: nothing to check


def test_a_title_is_cleaned_and_an_unsafe_one_is_dropped():
    w, s, dur = _corpus()
    ans = {"clips": [{"start": 30, "end": 36, "title": "‮#Space  farming\u0007 now " + "x" * 80, "why": "Good", "hook": 120}]}
    clips, _ = C.validate(ans, w, s, dur)
    assert clips[0]["title"].startswith("Space farming now") and len(clips[0]["title"]) <= C.TITLE_CHARS and "#" not in clips[0]["title"] and clips[0]["hook"] == 100
    clips, dropped = C.validate(ans, w, s, dur, screen=lambda t: "weapons" if "farming" in t else None)
    assert clips == [] and dropped == [{"n": 1, "reason": "unsafe"}]


# ------------------------------------------------------------------------------------------------ the recorded calls and the fallback
@pytest.mark.parametrize("i", range(len(CALLS["runs"])))
def test_the_recorded_answers_replay_through_propose(i):
    run = CALLS["runs"][i]
    rec = _rec(run["fixture"])
    out = C.propose(rec, ask=_replay(run), ui_language=run["ui_language"])
    assert out["status"] == "ready" and out["how"] == "model" and len(out["clips"]) == run["kept"] and out["dropped"] == run["dropped"]
    assert [c["id"] for c in out["clips"]] == [f"c{n}" for n in range(1, len(out["clips"]) + 1)]
    w, s, dur = _parts(rec)
    words_said = " ".join(x[2] for x in w)
    for c in out["clips"]:
        assert " ".join(x[2] for x in w[c["first_word"]:c["last_word"] + 1]) in words_said   # the creator's words, never rewritten: the clip IS a stretch of them


def test_the_sonnet_answer_on_the_interview_finds_five_shorts_and_costs_what_was_measured():
    run = next(r for r in CALLS["runs"] if r["fixture"].startswith("clip_shorts") and r["family"] == "sonnet")
    assert run["kept"] == 5 and run["meta"]["cost_usd"] <= 0.015
    assert C.MEASURED["select_per_source_min_usd"] * 10 >= run["meta"]["cost_usd"] - 1e-6
    assert sum(r["meta"]["cost_usd"] or 0 for r in CALLS["runs"]) == pytest.approx(CALLS["spend"]["usd"], abs=1e-6) and CALLS["spend"]["calls"] <= 6


def test_a_failed_call_or_an_unusable_answer_takes_the_deterministic_choice():
    rec = _rec()

    def boom(*a):
        raise TimeoutError("slow")
    out = C.propose(rec, ask=boom)
    assert out["status"] == "ready" and out["how"] == "fallback" and out["model_error"] == "TimeoutError" and 3 <= len(out["clips"]) <= 5
    out2 = C.propose(rec, ask=lambda *a: '{"clips": [{"start": 900, "end": 901, "title": "x", "why": "", "hook": 1}]}')
    assert out2["how"] == "fallback" and out2["clips"] == out["clips"]
    assert C.propose(rec)["clips"] == out["clips"]                                # no model at all: the same


def test_the_fallback_is_deterministic_never_overlaps_and_opens_after_a_sentence_mark():
    w, s, dur = _corpus()
    a = C.fallback(w, s, dur, lang="en", want=5)
    assert a == C.fallback(copy.deepcopy(w), copy.deepcopy(s), dur, lang="en", want=5) and len(a) == 5
    for x, y in zip(a, a[1:]):
        assert x["end_s"] <= y["start_s"]
    for c in a:
        assert c["first_sentence"] == 1 or s[c["first_sentence"] - 2]["ends"]
        assert s[c["last_sentence"] - 1]["ends"] and c["source"] == "fallback" and c["why"] == ""
        assert c["title"] and not w[c["first_word"]][2][0].islower()


def test_the_fallback_ranks_dense_clean_speech_above_filler():
    good = [[i * 0.4, i * 0.4 + 0.35, "word" + ("." if i % 10 == 9 else ""), "S1"] for i in range(80)]            # 32 s of steady sentences
    filler = [[40 + i * 0.9, 40 + i * 0.9 + 0.3, ("um" if i % 2 else "so") + ("." if i % 10 == 9 else ""), "S1"] for i in range(40)]   # slow, filled
    words = good + filler
    s = C.sentences_of(words)
    best = C.fallback(words, s, 80.0, lang="en", want=1)
    assert best and best[0]["start_s"] < 40


def test_a_recording_too_short_or_without_words_has_no_shorts():
    rec = _rec()
    assert C.propose({**rec, "source": {**rec["source"], "duration": 45.0}})["reason"] == "too_short"
    assert C.propose({**rec, "words": []})["reason"] == "no_speech"
    silence = {**rec, "words": [[1.0, 1.2, "hm", "S1"]]}
    out = C.propose(silence)
    assert out["status"] == "none" and out["reason"] == "not_found"


def test_to_output_is_the_recording_plans_own_rule():
    spine = [{"src": "R1", "src_start": 0.0, "src_end": 10.0, "out_start": 0.0, "out_end": 10.0}, {"src": "R1", "src_start": 20.0, "src_end": 30.0, "out_start": 10.0, "out_end": 20.0}]
    for t in (0.0, 5.0, 10.0, 12.0, 25.0, 29.9, 30.0, 31.0):
        assert C.to_output(spine, "R1", t) == rp.to_output(spine, "R1", t)


def test_how_many_are_looked_for():
    assert [C.want_for(d) for d in (60, 300, 600, 720)] == [3, 3, 5, 5]


# ------------------------------------------------------------------------------------------------ price (R358)
@pytest.mark.parametrize("res", ["1080p", "2160p"])
def test_the_price_covers_the_measured_cost_at_the_typical_margin(res):
    m = C.MEASURED
    render = m["render_4k_worst_per_min"] * m["safety_factor_small_n"] if res == "2160p" else m["render_hd_p90_per_min"]
    for n in range(1, C.MAX_CLIPS + 1):
        for secs in range(20, 61, 5):
            p = C.price([secs] * n, res, {"credit_scale": 10})
            cost = n * (render * C.started_minutes(secs) + m["fixed_usd"]) + m["select_12min_x1_3_usd"]
            assert p["credits"] * C.USD_PER_REFERENCE_CREDIT >= cost - 1e-9, (n, secs, p)
            assert p["credits"] == sum(p["per_clip"]) + p["select"]


def test_the_price_table_and_scale_one():
    p = C.price([30, 45, 59], "1080p", {"credit_scale": 10})
    assert p["per_clip"] == [3, 3, 3] and p["select"] == 2 and p["credits"] == 11
    assert C.price([40], "2160p", {"credit_scale": 10})["credits"] == 8 + 2
    one = C.price([30, 45], "1080p", {"credit_scale": 1})
    assert one["per_clip"] == [1, 1] and one["select"] == 0 and one["credits"] == 2   # a whole credit per short covers the call
    assert C.price([], "1080p", {"credit_scale": 10})["credits"] == 0


def test_a_short_costs_far_less_than_a_new_video_and_the_knobs_change_the_price():
    for secs in (20, 40, 60):
        assert C.price([secs], "1080p", {"credit_scale": 10})["credits"] < 10                     # a new 1080p video is 10 a started minute
    assert C.price([30], "1080p", {"credit_scale": 10, "shorts_render_units_per_minute": 5.0})["per_clip"] == [7]
    assert C.price([30], "1080p", {"credit_scale": 10, "shorts_render_units_per_minute": "bad"})["per_clip"] == [3]


def test_the_knobs_are_declared_with_the_code_defaults():
    for k, v in C.DEFAULTS.items():
        assert plans.KNOBS[k][0] == v
    assert plans.KNOBS[C.KNOB][0] is False


# ------------------------------------------------------------------------------------------------ the plan step
def _src_rec(dur=600.0, w=1920, h=1080):
    rec = _rec()
    rec["source"] = {**rec["source"], "duration": dur, "w": w, "h": h}
    return rec


def _store():
    files = {}
    return files, (lambda k: copy.deepcopy(files[k]) if k in files else (_ for _ in ()).throw(KeyError(k))), (lambda k, v: files.__setitem__(k, copy.deepcopy(v)))


def _key(v):
    return f"generation/v2/{v}/assets/recording.json"


def test_the_plan_of_a_short_is_the_recording_range_whole_in_a_tall_frame_with_its_own_words():
    files, read, write = _store()
    files[_key("src")] = _src_rec()
    w, s, dur = _parts(files[_key("src")])
    clip = C.fallback(w, s, dur, lang="en", want=1)[0]
    ev = {"shorts": {"from": "src", "clip": "c1", "start_s": clip["start_s"], "end_s": clip["end_s"], "title": "Space farming", "captions": True, "title_card": True, "src_date": "2026-12-03"}}
    plan, info, record = csp.build(ev, "short1", read_json=read, write_json=write, recording_key=_key, default_title="My short")
    assert rp.validate(plan) == [] and files[_key("short1")] == files[_key("src")]       # its own copy
    csp.finish_layers(plan, ev)
    assert plan["aspect"] == "9:16" and plan["framing"] == "fit" and plan["title"] == "Space farming"   # a 16:9 interview: whole, over a blurred copy
    (e,) = plan["spine"]
    assert (e["src"], e["src_start"], e["out_start"], e["reason"]) == ("R1", clip["start_s"], 0.0, "directed")
    assert e["src_end"] == pytest.approx(clip["end_s"], abs=1e-5) and e["out_end"] == pytest.approx(plan["duration"], abs=1e-3)   # the whole grid range, to its last frame
    assert abs(plan["duration"] - clip["seconds"]) < 1 / 30 + 1e-6
    said = [x[2] for x in w[clip["first_word"]:clip["last_word"] + 1]]
    cues = plan["layers"]["captions"]["cues"]
    assert " ".join(c["text"] for c in cues).split() == said                              # the captions are the creator's words, as spoken, all of them
    assert plan["layers"]["overlays"][0]["kind"] == "title" and plan["layers"]["overlays"][0]["end_s"] == csp.TITLE_CARD_S
    assert "music" not in plan["layers"] and plan["beats"] == [] and "note_key" not in plan
    assert record[0]["reason"] == "shorts_clip"
    line = delivery.line(record[0], "en")
    assert line.startswith("Cut from your video of 3 Dec 2026: ") and "shown whole" in line
    assert delivery.line(record[0], "es").startswith("Recortado de tu video del 3 dic 2026: de ")


def test_captions_off_and_no_title_card():
    files, read, write = _store()
    files[_key("src")] = _src_rec()
    ev = {"shorts": {"from": "src", "start_s": 113.6, "end_s": 151.2, "title": "T", "captions": False}}
    plan, _, _ = csp.build(ev, "s2", read_json=read, write_json=write, recording_key=_key)
    assert plan["captions"] is False and "captions" not in plan["layers"] and "overlays" not in plan["layers"]


def test_a_short_whose_recording_is_gone_or_whose_range_is_outside_fails():
    files, read, write = _store()
    with pytest.raises(csp.ShortUnavailable):
        csp.build({"shorts": {"from": "gone", "start_s": 1, "end_s": 30}}, "s3", read_json=read, write_json=write, recording_key=_key)
    files[_key("src")] = _src_rec()
    for a, b in ((500.0, 640.0), (10.0, 90.0), (30.0, 20.0)):
        with pytest.raises(csp.ShortUnavailable):
            csp.build({"shorts": {"from": "src", "start_s": a, "end_s": b}}, "s3", read_json=read, write_json=write, recording_key=_key)
    files[_key("s4")] = _src_rec()
    del files[_key("src")]
    plan, _, _ = csp.build({"shorts": {"from": "src", "start_s": 113.6, "end_s": 151.2}}, "s4", read_json=read, write_json=write, recording_key=_key)   # "Try again" after the first video was deleted: its own copy
    assert rp.validate(plan) == []


def test_a_portrait_recording_fills_the_tall_frame_and_a_wide_one_is_never_cropped():
    from engine import recording_render as rr
    assert rr.framing_for("fit", 1080, 1920, 1080, 1920) == "fit" and rr.framing_for("fit", 1920, 1080, 1080, 1920) == "fit"
    files, read, write = _store()
    files[_key("src")] = _src_rec(w=1080, h=1920)
    plan, _, _ = csp.build({"shorts": {"from": "src", "start_s": 113.6, "end_s": 151.2}}, "s5", read_json=read, write_json=write, recording_key=_key)
    assert "framing" not in plan and plan["aspect"] == "9:16" and rr.placement(1080, 1920, 1080, 1920) == "fill"   # 9:16 in 9:16: the whole picture IS the frame
    for w, h in ((1080, 1350), (1080, 1080), (1440, 1920), (1920, 1080)):          # near shapes too: never the render's "fill" (it may crop up to its limit)
        assert csp.framing_of({"source": {"w": w, "h": h}}) == "fit"


# ------------------------------------------------------------------------------------------------ the picture: whole frame by local ffmpeg (an invented clip, one 2 s chunk)
@pytest.mark.parametrize("src_w,src_h", [(1280, 720), (720, 1280)])
def test_the_rendered_short_shows_the_whole_recording(tmp_path, src_w, src_h):
    from engine import pipeline
    from engine.timeline import chunk_timeline
    from tests.test_recording_cut_render_r326 import _timeline
    from tests.test_recording_render_r314 import H, W, _ff, _luma
    src = str(tmp_path / "src.mp4")
    _ff("-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=s={src_w}x{src_h}:r=30:d=6", "-f", "lavfi", "-i", "sine=f=300:d=6", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", "-g", "30", "-c:a", "aac", "-shortest", src)
    rec = {"screened": True, "words": [[0.5, 1.0, "One", "S1"], [1.1, 1.6, "two.", "S1"], [2.5, 3.0, "Three", "S1"], [3.1, 3.5, "four.", "S1"]],
           "source": {"s3": {"bucket": "b", "key": "v/user-1/0123456789abcdef/original.mp4"}, "duration": 6.0, "w": src_w, "h": src_h, "rotation": 0, "has_audio": True, "language": "en"}}
    files, read, write = _store()
    files[_key("src")] = rec
    plan, _, _ = csp.build({"shorts": {"from": "src", "start_s": 1.0, "end_s": 3.0, "captions": False}}, "s6", read_json=read, write_json=write, recording_key=_key)
    plan["frame"] = {"aspect": "9:16", "resolution": "720p"}
    plan["theme"] = "midnight"
    tl = _timeline(plan)
    seg = str(tmp_path / "seg.ts")
    pipeline.render_chunk(chunk_timeline(tl, 0, 1), 0, 30, seg, recording_source=lambda s: src)
    got = _luma(seg, 10, (W, H))
    from engine import recording_render as rr
    if src_w * 16 == src_h * 9:                        # a 9:16 recording fills the 9:16 frame exactly
        pw, ph = W, H
    else:                                              # any other shape: the whole picture inside the fit box, scaled down to fit (never to cover)
        bw, bh = rr._even(W * rr.FIT_BOX[0]), rr._even(H * rr.FIT_BOX[1])
        k = min(bw / src_w, bh / src_h, rr.MAX_UPSCALE)
        pw, ph = int(src_w * k) // 2 * 2, int(src_h * k) // 2 * 2
    raw = _ff("-loglevel", "error", "-i", src, "-vf", f"select=eq(n\\,{30 + 10}),scale={pw}:{ph},format=gray", "-fps_mode", "passthrough", "-frames:v", "1", "-f", "rawvideo", "-", binary=True)
    exp = np.frombuffer(raw, np.uint8).reshape(ph, pw).astype(np.int16)
    y0, x0 = (H - ph) // 2, (W - pw) // 2
    inner = got[y0 + 4:y0 + ph - 4, x0 + 4:x0 + pw - 4]
    assert np.abs(inner - exp[4:-4, 4:-4]).mean() < 8   # every edge of the source is in the frame: nothing cropped
    if ph < H:
        band = got[: max(1, y0 - 8)]
        assert np.abs(np.diff(band, axis=1)).mean() < np.abs(np.diff(inner, axis=1)).mean()   # above it the blurred copy (smooth), not more picture


# ------------------------------------------------------------------------------------------------ the API (the launcher, moto)
def _done_rec_video(env, *, route="recording", status="COMPLETE", **extra):
    vid = str(uuid.uuid4())
    env.s3.put_object(Bucket=BUCKET, Key=_key(vid), Body=json.dumps(_rec()).encode())
    plan = {"kind": "recording", "spine": [{"src": "R1", "src_start": 0.0, "src_end": 600.0, "out_start": 0.0, "out_end": 600.0}]}
    env.s3.put_object(Bucket=BUCKET, Key=f"generation/v2/{vid}/plan_r1.json", Body=json.dumps(plan).encode())
    item = {"video_id": vid, "user_id": USER, "prompt": "Keep my interview, add subtitles", "status": status, "video_uri": f"s3://{BUCKET}/videos/{USER}/{vid}/final.mp4",
            "plan_key": f"generation/v2/{vid}/plan_r1.json", "duration_s": 600, "created_at": "2026-12-03T09:00:00Z", "title": "Interview", "edit_route": {"route": route, "source_id": "a" * 16}, **extra}
    env.ddb.Table("Videos").put_item(Item=item)
    return vid


def _ev(resource, body, user=USER):
    return {"resource": resource, "httpMethod": "POST", "pathParameters": {"user_id": user}, "headers": {}, "body": json.dumps(body), "requestContext": {"authorizer": {"claims": {"sub": user}}}}


def _call(env, resource, body, user=USER):
    r = env.sl.handler(_ev(resource, body, user), None)
    return r["statusCode"], json.loads(r["body"])


Q, G = "/users/{user_id}/videos/quote", "/users/{user_id}/videos/generate"


@pytest.fixture
def launch(env, monkeypatch):
    monkeypatch.setattr(clip_shorts_api, "_s3", env.s3)
    monkeypatch.setattr(clip_shorts_api, "_sfn", env.sfn)
    run = next(r for r in CALLS["runs"] if r["fixture"].startswith("clip_shorts") and r["family"] == "sonnet")
    asked = []

    def fake_select(spent):
        def ask(system, user, max_tokens):
            asked.append(user)
            spent["usd"] = run["meta"]["cost_usd"]
            return _replay(run)(system, user, max_tokens)
        return ask
    monkeypatch.setattr(clip_shorts_api, "ask_select", fake_select)
    plans.set_config({"clip_shorts_on": True, "credit_scale": 10})
    env.asked = asked
    yield env
    plans.set_config(None)


def test_the_knob_off_answers_null_and_refuses_to_make(env, monkeypatch):
    monkeypatch.setattr(clip_shorts_api, "_s3", env.s3)
    plans.set_config(None)
    vid = _done_rec_video(env)
    assert _call(env, Q, {"shorts_of": vid}) == (200, {"shorts": None, "reason": "off"})
    code, b = _call(env, G, {"shorts": {"from": vid, "clips": ["c1"]}})
    assert code == 409 and b["code"] == "shorts_unavailable" and env.sfn.calls == []


def test_peek_makes_no_call_then_the_offer_is_made_once_and_kept(launch):
    vid = _done_rec_video(launch)
    assert _call(launch, Q, {"shorts_of": vid, "peek": True}) == (200, {"shorts": {"video_id": vid, "status": "available"}})
    assert launch.asked == []
    code, b = _call(launch, Q, {"shorts_of": vid})
    sh = b["shorts"]
    assert code == 200 and sh["status"] == "ready" and len(sh["clips"]) == 5 and sh["select_credits"] == 2 and sh["captions"] is True
    assert all(c["credits"] == 3 and 20 <= c["seconds"] <= 60 and c["preview_t"] == pytest.approx(c["start_s"] + 0.6, abs=0.01) for c in sh["clips"])
    assert set(sh["clips"][0]) == {"id", "start_s", "end_s", "seconds", "title", "why", "hook", "source", "credits", "preview_t"}
    row = launch.ddb.Table("Videos").get_item(Key={"video_id": vid})["Item"]
    assert float(row["shorts_offer_usd"]) == pytest.approx(0.013686, abs=1e-6) and json.loads(row["shorts_offer"])["version"] == C.VERSION
    again = _call(launch, Q, {"shorts_of": vid})
    assert again == (200, b) and len(launch.asked) == 1                       # read back, never asked twice
    assert _call(launch, Q, {"shorts_of": vid, "peek": True})[1]["shorts"]["status"] == "ready"


@pytest.mark.parametrize("extra,reason", [({"route": "story"}, "not_recording"), ({"status": "FAILED"}, "not_finished"), ({"shorts_of": "x"}, "made_from_shorts")])
def test_what_cannot_give_shorts(launch, extra, reason):
    vid = _done_rec_video(launch, **extra)
    assert _call(launch, Q, {"shorts_of": vid}) == (200, {"shorts": None, "reason": reason})
    assert launch.asked == []


def test_another_persons_video_is_not_found_and_a_gone_recording_says_so(launch):
    vid = _done_rec_video(launch)
    assert _call(launch, Q, {"shorts_of": vid}, user="someone-else")[0] == 404
    launch.s3.delete_object(Bucket=BUCKET, Key=_key(vid))
    code, b = _call(launch, Q, {"shorts_of": vid})
    assert code == 200 and b["shorts"]["status"] == "none" and b["shorts"]["reason"] == "recording_gone" and launch.asked == []


def test_making_two_shorts_charges_each_its_own_price_and_starts_two_videos_without_planning(launch):
    vid = _done_rec_video(launch)
    offer = _call(launch, Q, {"shorts_of": vid})[1]["shorts"]
    wallet.give_credits(USER, 50)
    before = wallet.balance(USER)["balance"]
    ids = [offer["clips"][0]["id"], offer["clips"][2]["id"]]
    total = offer["select_credits"] + sum(c["credits"] for c in offer["clips"] if c["id"] in ids)
    body = {"shorts": {"from": vid, "clips": ids, "captions": True, "title_card": True}, "credits": total, "client_request_id": "abcdef123456"}
    code, b = _call(launch, G, body)
    assert code == 202 and b["credits"] == total == 8 and [v["clip"] for v in b["videos"]] == ids
    assert wallet.balance(USER)["balance"] == before - total
    rows = [launch.ddb.Table("Videos").get_item(Key={"video_id": v["video_id"]})["Item"] for v in b["videos"]]
    assert [int(r["credits_charged"]) for r in rows] == [5, 3] and all(r["shorts_of"] == vid and r["aspect"] == "9:16" and r["prompt"] == "" for r in rows)
    assert float(rows[0]["c_shorts_select"]) > 0 and "c_shorts_select" not in rows[1]
    opts = json.loads(rows[0]["request_json"])["options"]
    clip = offer["clips"][0]
    assert opts["shorts"] == {"from": vid, "clip": ids[0], "start_s": clip["start_s"], "end_s": clip["end_s"], "title": clip["title"], "captions": True, "title_card": True, "src_date": "2026-12-03"}
    assert opts["music"] == "off" and opts["aspect"] == "9:16"
    sent = json.loads(launch.sfn.calls[-1]["input"])
    assert sent["shorts"]["clip"] == ids[1] and "prompt" not in sent
    assert int(launch.ddb.Table("Videos").get_item(Key={"video_id": vid})["Item"]["shorts_made"]) == 2
    again = _call(launch, G, body)
    assert again[0] == 202 and [v["video_id"] for v in again[1]["videos"]] == [v["video_id"] for v in b["videos"]] and wallet.balance(USER)["balance"] == before - total   # a second tap charges nothing
    import quote_api
    assert quote_api.retry_credits(rows[1], 0.5, None, {"credit_scale": 10}) == 3   # "Try again" of a short pays its own price


def test_the_price_is_never_above_what_was_shown_and_credits_and_clips_are_checked(launch, monkeypatch):
    vid = _done_rec_video(launch)
    _call(launch, Q, {"shorts_of": vid})
    monkeypatch.setattr(clip_shorts_api.wallet, "balance", lambda user: {"balance": 3, "unlimited": False})
    code, b = _call(launch, G, {"shorts": {"from": vid, "clips": ["c1"]}, "credits": 2})
    assert code == 409 and b["code"] == "price_changed" and b["credits"] == 5
    code, b = _call(launch, G, {"shorts": {"from": vid, "clips": ["c1"]}, "credits": 5})
    assert code == 402 and b["code"] == "insufficient_credits" and launch.sfn.calls == []
    assert _call(launch, G, {"shorts": {"from": vid, "clips": ["c9"]}})[1]["code"] == "shorts_unavailable"
    for bad in ({"from": vid, "clips": []}, {"from": vid, "clips": ["c1", "c1"]}, {"from": vid, "clips": ["x"]}, {"from": vid, "clips": ["c1"] * 6}, {"clips": ["c1"]}, {"from": vid, "clips": ["c1"], "brand": "yes"}):
        assert _call(launch, G, {"shorts": bad})[0] == 400


def test_clips_are_only_ever_the_stored_offers_never_times_from_the_app(launch):
    vid = _done_rec_video(launch)
    assert _call(launch, G, {"shorts": {"from": vid, "clips": ["c1"], "start_s": 0, "end_s": 600}})[1]["code"] == "shorts_unavailable"   # no offer yet
    req, _ = clip_shorts_api.clean_request({"from": vid, "clips": ["c1"], "start_s": 0, "end_s": 600, "captions": False})
    assert req == {"from": vid, "clips": ["c1"], "captions": False, "title_card": False}


def test_the_server_words_are_in_english_and_spanish():
    from common import i18n, pricing_labels
    for k in ("shorts.unavailable", "shorts.title_default"):
        assert i18n.EN[k] and i18n.ES[k] and i18n.EN[k] != i18n.ES[k]
    for k in ("credits.line.shorts_clip", "credits.line.shorts_select"):
        assert pricing_labels.EN[k] and pricing_labels.ES[k]


# ------------------------------------------------------------------------------------------------ the margin report
def test_the_margin_report_has_a_shorts_class_and_line():
    import sys
    sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
    import margin_report as mr
    rows = [{"status": "COMPLETE", "shorts_of": "v", "duration_s": 40, "cost_usd": 0.0137, "c_render": 0.02, "shorts_units": 4.5, "credits_charged": 5, "credit_scale": 10,
             "edit_route": {"route": "recording", "shorts": True}},
            {"status": "COMPLETE", "shorts_of": "v", "duration_s": 55, "cost_usd": 0.0, "c_render": 0.024, "shorts_units": 3.0, "credits_charged": 3, "credit_scale": 10},
            {"status": "COMPLETE", "shorts_offer_usd": 0.0137, "shorts_made": 2, "edit_route": {"route": "recording", "source_id": "a"}, "duration_s": 600},
            {"status": "COMPLETE", "shorts_offer_usd": 0.012, "edit_route": {"route": "recording", "source_id": "a"}, "duration_s": 500}]
    assert mr.classify(rows[0]) == "shorts" and mr.classify({**rows[1], "resolution": "2160p"}) == "shorts 4K" and mr.classify(rows[2]) == "recording-led plain"
    line = mr.shorts_line(rows)
    assert line["n"] == 2 and line["verdict"] == "ok" and line["offers"] == 2 and line["unmade"] == 1 and line["unmade_usd"] == pytest.approx(0.012)
    assert mr.shorts_line([{**rows[1], "c_render": 0.5}])["verdict"].startswith("OVER")
    assert "SHORTS FROM A RECORDING" in mr.render(mr.analyse(rows), None)
    assert "shorts_of" in mr.PROJECTION and "shorts_offer_usd" in mr.PROJECTION
