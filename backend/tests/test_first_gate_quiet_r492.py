"""R492: the first-video gate refused a finished video without music on `audio_silence` (QA video 92998c4b, 4 Dec 2026, "top 5 ... no music", refunded twice). The timeline padded the short
script to the length asked with a hold at the END of the scenes, so the quiet ending (last word to the end of the file) was 0.1 s longer than the fixed estimate the gate forgave. The gate
now measures the designed quiet from the timeline's own word times: the ending from the last spoken word, and (without a music bed only) the intro and the pauses between words. A silence
that covers a spoken word, a voice that dies before the end, a silent mix, or a timeline that stops talking far too early still fails."""
import json
import os
import subprocess

import numpy as np
import pytest

from engine import first_gate as g, media, timeline

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "first_gate_r492")
HAS_FFMPEG = bool(media.ffmpeg_bin()) if hasattr(media, "ffmpeg_bin") else False


def _plan_a():
    """The saved plan of video 92998c4b (four beats, music off, captions off), with the measured speech length of each beat."""
    with open(os.path.join(FIX, "plan_92998c4b.json")) as f:
        p = json.load(f)
    return p, [{"duration": d} for d in p.pop("speech_s")]


def _tl_a():
    plan, info = _plan_a()
    return timeline.build_timeline(plan, info, video_id="92998c4b", fit_seconds=30, min_seconds=30)


def _gate(silences, duration, tl, max_db=-3.0):
    st = {"max_db": max_db, "silences": silences}
    checks = g.post_checks("x.mp4", duration=duration, target_seconds=30, tl=tl, audio=lambda p, d: st, black=lambda p: [], motion=lambda p: 1.0)
    return {c["name"]: c for c in checks}["audio_silence"]


def _tl(words_per_scene, *, music=None, outro=1.4, duration=None, gap=0.0):
    """A synthetic timeline: one scene per entry, each scene `[(start, end), ...]` of words in scene time."""
    scenes, t = [], 0.0
    for ws in words_per_scene:
        d = (ws[-1][1] + 0.55 + gap) if ws else 3.0
        scenes.append({"id": f"s{len(scenes)}", "start": t, "duration": d, "words": [["w", s, e] for s, e in ws], **({} if ws else {"silent": True})})
        t += d
    t += outro
    scenes[-1]["duration"] += outro
    return {"music": music, "outro_s": outro, "duration": duration or round(t, 3), "scenes": scenes}


# ---------------------------------------------------------------------------------------------- video A, the case that was refused
def test_the_refused_video_passes_with_its_real_timeline():
    tl = _tl_a()
    assert tl["music"] is None and abs(tl["duration"] - 30.4) < 0.01
    # the measured silence of the saved mix (27.85 s to its end) runs on through the 2.4 s closing card of the 32.8 s file
    assert _gate([(27.853, 32.8)], 32.8, tl)["ok"]


def test_the_old_fixed_estimate_is_what_refused_it():
    assert not g._structural_tail(27.853, 32.8, 32.8, {"outro_s": 1.4})   # 27.95 s was the earliest start it forgave: 0.1 s short


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_the_saved_mix_of_the_refused_video_passes_end_to_end(tmp_path):
    tl = _tl_a()
    padded = str(tmp_path / "padded.m4a")
    full = tl["duration"] + 2.4
    subprocess.run([media.ffmpeg_bin(), "-y", "-loglevel", "error", "-i", os.path.join(FIX, "mix_92998c4b.m4a"), "-af", "apad=pad_dur=2.4", "-t", f"{full:.3f}", padded], check=True)
    st = g.audio_stats(padded, full)
    assert st and st["silences"] and abs(st["silences"][0][0] - 27.86) < 0.1   # the measured silence really is the one the gate refused
    checks = {c["name"]: c for c in g.post_checks(padded, duration=full, target_seconds=30, tl=tl, black=lambda p: [], motion=lambda p: 1.0)}
    assert checks["audio_silence"]["ok"], checks["audio_silence"]["detail"]


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_the_saved_mix_cut_silent_in_the_middle_fails(tmp_path):
    tl = _tl_a()
    path = str(tmp_path / "gap.m4a")
    full = tl["duration"] + 2.4
    subprocess.run([media.ffmpeg_bin(), "-y", "-loglevel", "error", "-i", os.path.join(FIX, "mix_92998c4b.m4a"),
                    "-af", "volume=enable='between(t,10,13)':volume=0,apad=pad_dur=2.4", "-t", f"{full:.3f}", path], check=True)
    checks = {c["name"]: c for c in g.post_checks(path, duration=full, target_seconds=30, tl=tl, black=lambda p: [], motion=lambda p: 1.0)}
    assert not checks["audio_silence"]["ok"] and "first at 9.9" in checks["audio_silence"]["detail"]


# ---------------------------------------------------------------------------------------------- broken videos still fail
def test_a_silent_whole_video_fails():
    tl = _tl_a()
    assert not _gate([(0.0, 32.8)], 32.8, tl)["ok"]


def test_a_silent_middle_that_covers_words_fails_with_or_without_music():
    tl = _tl_a()
    assert not _gate([(10.0, 13.0)], 32.8, tl)["ok"]
    assert not _gate([(10.0, 13.0)], 32.8, {**tl, "music": {"track": "calm-one"}})["ok"]


def test_a_voice_that_dies_before_the_last_word_fails():
    tl = _tl_a()
    assert not _gate([(20.0, 32.8)], 32.8, tl)["ok"]
    assert not _gate([(26.5, 32.8)], 32.8, tl)["ok"]   # the last scene's words are still being spoken at 26.5 s


def test_a_timeline_that_stops_talking_far_too_early_fails():
    # the last word ends at 12.0 s of a 30 s timeline: 18 s of nothing is not a designed ending, even though no word is covered
    tl = _tl([[(0.4, 5.0)], [(0.4, 6.0)]], duration=30.0)
    last = g._spoken(tl)[-1][1]
    assert last < 13.0
    assert not _gate([(last + 0.05, 32.4)], 32.4, tl)["ok"]


def test_the_tail_allowance_matches_what_the_timeline_can_design():
    # the longest quiet the timeline adds after the last word before its outro: breathing room + the stretch on a spoken scene + the end freeze (+ slack)
    assert g.THRESHOLDS["tail_max_s"] == pytest.approx(timeline.TAIL + timeline.MAX_SPOKEN_STRETCH + timeline.MAX_END_FREEZE + 0.5)
    assert g.THRESHOLDS["closing_card_s"] >= __import__("engine.watermark_spec", fromlist=["x"]).END_CARD_S


# ---------------------------------------------------------------------------------------------- designed quiet without a music bed
def test_the_quiet_ending_right_after_the_last_word_passes_within_the_allowance():
    tl = _tl([[(0.4, 8.0)], [(0.4, 8.0)], [(0.4, 6.0)]], gap=2.0)   # a long hold after the last word (padding)
    last = g._spoken(tl)[-1][1]
    end = tl["duration"] + 2.4
    assert _gate([(last + 0.05, end)], end, tl)["ok"]
    assert _gate([(last - 0.3, end)], end, tl)["ok"]          # the voice fades a little before the word time ends
    assert not _gate([(last - 1.0, end)], end, tl)["ok"]      # a second before the last word ends: the word is lost


def test_pauses_between_scenes_and_the_intro_are_designed_only_without_music():
    tl = _tl([[(2.2, 8.0)], [(0.4, 8.0)], [(0.4, 6.0)]], gap=1.6)   # a 2.55 s pause between scenes (tail + stretch + lead), an intro of 2.2 s
    ends = [s["start"] + s["words"][-1][2] for s in tl["scenes"]]
    starts = [s["start"] + s["words"][0][1] for s in tl["scenes"]]
    end = tl["duration"] + 2.4
    assert _gate([(ends[0] + 0.05, starts[1] - 0.05)], end, tl)["ok"]
    assert _gate([(0.0, starts[0] - 0.1)], end, tl)["ok"]
    with_bed = {**tl, "music": {"track": "calm-one"}}
    assert not _gate([(ends[0] + 0.05, starts[1] - 0.05)], end, with_bed)["ok"]   # with a bed the pause is never silent: the bed dropped out
    assert not _gate([(0.0, starts[0] - 0.1)], end, with_bed)["ok"]
    assert _gate([(g._spoken(with_bed)[-1][1] + 0.05, end)], end, with_bed)["ok"]   # the bed fades out at the end: the quiet ending is fine


def test_a_silent_pause_beat_without_music_is_designed():
    tl = _tl([[(0.4, 8.0)], [], [(0.4, 8.0)]])
    s1 = tl["scenes"][1]
    end = tl["duration"] + 2.4
    assert _gate([(s1["start"] - 0.3, s1["start"] + s1["duration"] + 0.3)], end, tl)["ok"]


def test_without_word_times_the_fixed_estimate_still_applies():
    assert _gate([(25.55, 29.907)], 29.9, {"outro_s": 1.4})["ok"]
    assert not _gate([(10.0, 29.907)], 29.9, {"outro_s": 1.4})["ok"]
    assert not _gate([(10.0, 29.907)], 29.9, None)["ok"]


def test_silence_inside_the_closing_card_is_never_counted():
    tl = _tl_a()
    assert _gate([(30.5, 32.8)], 32.8, tl)["ok"]
    assert np.isclose(32.8 - tl["duration"], 2.4)
