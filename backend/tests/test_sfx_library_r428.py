"""R428 (docs/SFX_LIBRARY_R428.md): the sound-effects library. Offline, deterministic, no model, no network, no Bedrock (the search test uses a tiny recorded embedding fixture).

What is pinned: the restraint policy per style (editorial silent, documentary chapter starts only, social the sparse set, reduced motion and "effects off" always silent), the sparse placement (first and
last seconds, spacing, gap, one per 12 s, loud speech), the deterministic never-twice-in-a-row choice, the text search (cosine over a recorded index, filters, keyword fallback), ducking and level, the knob (off
by default everywhere) and that with the knob OFF the audio mix is exactly what it was (same sfx file bytes, same mix call)."""
import json
import os
import subprocess

import numpy as np
import pytest

from common import ai_knobs, plans
from engine import audio, media, pipeline
from engine import sfx_library as S

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "sfx_r428", "embedding_fixture.json")


# ----------------------------------------------------------------------------- policy
def test_policy_editorial_is_silence():
    for style in ("editorial", "Editorial", "formal"):
        p = S.sfx_policy(style)
        assert p["enabled"] is False and p["events"] == ()


def test_policy_reduced_motion_and_effects_off_always_silence():
    for style in (None, "", "editorial", "documentary", "social", "anything"):
        assert S.sfx_policy(style, reduced_motion=True)["enabled"] is False
        assert S.sfx_policy(style, effects_off=True)["enabled"] is False
        assert S.sfx_policy(style, reduced_motion=True, effects_off=True)["reason"] == "reduced_motion"


def test_policy_documentary_chapter_starts_only_social_the_sparse_set():
    d = S.sfx_policy("documentary")
    assert d["enabled"] and d["events"] == ("chapter_start",)
    assert S.sfx_policy(None)["events"] == ("chapter_start",)     # no style row yet: the most careful one
    assert S.sfx_policy("unknown-style")["events"] == ("chapter_start",)
    s = S.sfx_policy("social")
    assert s["enabled"] and set(s["events"]) == set(S.EVENT_PRIORITY)


def test_policy_numbers_are_the_restraint_numbers():
    p = S.sfx_policy("social")
    assert (p["spacing_s"], p["min_gap_s"], p["first_s"], p["duck_db"]) == (12.0, 3.0, 2.0, -12.0)
    assert p["ambience"] is False and p["loops"] is False   # no beds, no loops


def test_policy_is_pure():
    assert S.sfx_policy("social", False, False, 60.0) == S.sfx_policy("social", False, False, 60.0)


# ----------------------------------------------------------------------------- events and placement
def timeline(types, dur=10.0):
    return {"duration": dur * len(types), "scenes": [{"type": t, "start": i * dur, "duration": dur} for i, t in enumerate(types)]}


def test_events_from_timeline_skips_the_first_scene_and_marks_kinds():
    ev = S.events_from_timeline(timeline(["title", "title", "bullets", "image", "map", "counter", "code", "quote"]))
    kinds = [(e["scene"], e["kind"]) for e in ev]
    assert (0, "chapter_start") not in kinds and all(e["scene"] > 0 for e in ev)
    assert (1, "chapter_start") in kinds and (2, "list_item") in kinds and (3, "photo") in kinds and (4, "map_pin") in kinds and (5, "counter") in kinds and (6, "typing") in kinds
    assert (7, "scene_cut") in kinds and not any(k == (7, "chapter_start") for k in kinds)


def test_place_respects_first_last_gap_and_one_per_12s():
    pol = S.sfx_policy("social")
    ev = [{"t": 1.0, "kind": "chapter_start"}, {"t": 1.9, "kind": "photo"}, {"t": 5.0, "kind": "photo"}, {"t": 6.5, "kind": "scene_cut"}, {"t": 20.0, "kind": "counter"}, {"t": 29.0, "kind": "photo"}, {"t": 59.0, "kind": "chapter_start"}]
    out = S.place(ev, 60.0, pol)
    assert all(2.0 <= e["t"] <= 58.5 for e in out)                       # nothing in the first 2 s, nothing in the last 1.5 s
    assert all(b["t"] - a["t"] >= 3.0 for a, b in zip(out, out[1:]))      # never two within 3 s
    assert len(out) <= 5                                                  # 60 s -> at most one per 12 s
    assert S.place(ev, 20.0, pol) == [e for e in S.place(ev, 20.0, pol)] and len(S.place(ev, 20.0, pol)) <= 1


def test_place_prefers_important_events_when_there_is_no_room():
    pol = S.sfx_policy("social")
    ev = [{"t": 4.0, "kind": "scene_cut"}, {"t": 4.5, "kind": "chapter_start"}, {"t": 5.0, "kind": "list_item"}]
    out = S.place(ev, 15.0, pol)   # room for one
    assert [e["kind"] for e in out] == ["chapter_start"]


def test_place_documentary_only_chapter_starts_and_disabled_is_empty():
    ev = [{"t": 5.0, "kind": "photo"}, {"t": 20.0, "kind": "chapter_start"}, {"t": 40.0, "kind": "scene_cut"}]
    assert [e["kind"] for e in S.place(ev, 60.0, S.sfx_policy("documentary"))] == ["chapter_start"]
    assert S.place(ev, 60.0, S.sfx_policy("editorial")) == []
    assert S.place(ev, 60.0, S.sfx_policy("social", reduced_motion=True)) == []


def test_place_moves_out_of_loud_speech_or_drops():
    pol = S.sfx_policy("social")
    loud = np.zeros(1000, dtype=bool)          # 20 s of 20 ms frames
    loud[int(9.5 / 0.02): int(10.6 / 0.02)] = True   # loud speech from 9.5 s to 10.6 s
    out = S.place([{"t": 10.0, "kind": "photo"}], 20.0, pol, loud, lambda k: 0.4)
    assert len(out) == 1 and not (9.5 - 0.4 < out[0]["t"] < 10.6) and abs(out[0]["t"] - 10.0) <= S.SHIFT_S + 1e-6
    loud[int(8.0 / 0.02): int(12.0 / 0.02)] = True    # loud everywhere within reach: dropped, not forced
    assert S.place([{"t": 10.0, "kind": "photo"}], 20.0, pol, loud, lambda k: 0.4) == []


def test_loud_frames_marks_only_the_louder_part_of_speech():
    sr = 24000
    t = np.arange(sr * 3) / sr
    x = np.where(t < 1.5, 0.05, 0.4) * np.sin(2 * np.pi * 200 * t)
    lf = S.loud_frames(x.astype(np.float32), sr)
    assert not lf[: int(1.4 / 0.02)].any() and lf[int(1.7 / 0.02): int(2.8 / 0.02)].all()


# ----------------------------------------------------------------------------- the library files, choice and search
def make_lib(tmp_path, with_index=True):
    d = tmp_path / "sfx"
    d.mkdir()
    fx = json.load(open(FIXTURE))
    clips = []
    for c in fx["clips"]:
        sr = 44100
        t = np.arange(int(0.3 * sr)) / sr
        w = (np.sin(2 * np.pi * 300 * t) * 0.3).astype(np.float32)
        audio.write_wav(str(d / (c["id"] + ".wav")), w, sr)
        clips.append({**c, "file": c["id"] + ".wav"})
    json.dump({"clips": clips}, open(d / "manifest.json", "w"))
    if with_index:
        np.save(d / "index.npy", np.array([c["vector"] for c in fx["clips"]], dtype=np.float16))
    S.reset()
    return str(d), fx


def test_search_cosine_over_recorded_index(tmp_path):
    d, fx = make_lib(tmp_path)
    emb = lambda q: fx["queries"][q]   # noqa: E731 - the recorded embeddings of the query texts
    top = S.search("a soft tap on a desk", k=2, embed=emb, asset_dir=d)
    assert [r["id"] for r in top][0] == "ui_wood_tap__1" and top[0]["score"] > top[1]["score"]
    assert S.search("paper being turned", k=1, embed=emb, asset_dir=d)[0]["group"] == "paper"
    assert S.search("a soft tap on a desk", k=5, filters={"group": "paper"}, embed=emb, asset_dir=d)[0]["group"] == "paper"
    assert S.search("a soft tap on a desk", k=5, filters={"max_seconds": 0.2}, embed=emb, asset_dir=d) == [] or all(r["seconds"] <= 0.2 for r in S.search("a soft tap on a desk", k=5, filters={"max_seconds": 0.2}, embed=emb, asset_dir=d))
    assert len(S.search("a soft tap on a desk", k=2, embed=emb, asset_dir=d)) == 2


def test_search_falls_back_to_keywords_when_the_embedder_fails_or_the_index_is_missing(tmp_path):
    d, fx = make_lib(tmp_path)

    def boom(q):
        raise RuntimeError("bedrock down")
    r = S.search("tap on a wooden desk", k=1, embed=boom, asset_dir=d)
    assert r and r[0]["id"] == "ui_wood_tap__1"
    d2, _ = make_lib(tmp_path / "x" if (tmp_path / "x").mkdir() is None else tmp_path, with_index=False)
    assert S.search("tap on a wooden desk", k=1, asset_dir=d2)[0]["id"] == "ui_wood_tap__1"      # no index and no embedder needed
    assert S.search("zzz qqq", k=2, asset_dir=d2)                                               # still answers, by manifest order
    S.reset()
    assert S.search("anything", asset_dir=str(tmp_path / "nowhere")) == []                       # no library at all: empty, never an error


def test_choose_is_deterministic_and_never_the_same_clip_twice_in_a_row(tmp_path):
    d, fx = make_lib(tmp_path)
    lib = S.load(d)
    S.EVENT_CONCEPTS["list_item"] = ("ui_wood_tap", "ui_soft_tick")
    prev = None
    seq = []
    for i in range(60):
        c = S.choose("list_item", "plan-1", i, prev, lib)
        assert c["id"] != prev
        prev = c["id"]
        seq.append(prev)
    assert seq == [S.choose("list_item", "plan-1", i, seq[i - 1] if i else None, lib)["id"] for i in range(60)]   # same plan, same sounds
    other = []
    prev = None
    for i in range(60):
        prev = S.choose("list_item", "plan-2", i, prev, lib)["id"]
        other.append(prev)
    assert other != seq
    assert S.choose("photo", "plan-1", 0, None, lib) is None or S.choose("photo", "plan-1", 0, None, lib)["concept"] in S.EVENT_CONCEPTS["photo"]


# ----------------------------------------------------------------------------- rendering: level and ducking
def test_render_track_is_quiet_and_ducked_under_narration(tmp_path):
    d, fx = make_lib(tmp_path)
    lib = S.load(d)
    placed = [{"t": 2.0, "kind": "list_item", "clip": "ui_wood_tap__1"}]
    sr = 44100
    free = S.render_track(placed, 6.0, sr, None, lib=lib)
    nar = np.zeros(6 * 24000, dtype=np.float32)
    nar[: 4 * 24000] = (0.1 * np.sin(2 * np.pi * 180 * np.arange(4 * 24000) / 24000)).astype(np.float32)
    ducked = S.render_track(placed, 6.0, sr, nar, 24000, lib=lib)
    assert free.shape == (6 * sr, 2) and np.max(np.abs(free)) <= 0.5
    a, b = int(2.1 * sr), int(2.25 * sr)
    ratio_db = 20 * np.log10(np.max(np.abs(ducked[a:b])) / np.max(np.abs(free[a:b])))
    assert -14.0 < ratio_db < -9.0      # about 12 dB under speech (eased by the 30 ms attack)
    assert S.render_track([], 6.0, sr, None, lib=lib) is None


def test_build_track_silence_for_editorial_reduced_motion_and_empty_library(tmp_path):
    d, fx = make_lib(tmp_path)
    lib = S.load(d)
    tl = timeline(["title", "title", "title", "title"], 20.0)
    for blk in ({"style": "editorial"}, {"style": "social", "reduced_motion": True}, {"style": "social", "effects_off": True}):
        assert S.build_track({**tl, "sfx_library": {**blk, "plan_id": "p"}}, None, tl["duration"], 44100, lib=lib) is None
    S.EVENT_CONCEPTS["chapter_start"] = ("ui_wood_tap",)
    t = S.build_track({**tl, "sfx_library": {"style": "documentary", "plan_id": "p"}}, None, tl["duration"], 44100, lib=lib)
    assert t is not None and t.shape == (int(tl["duration"] * 44100), 2)
    assert S.build_track({**tl, "sfx_library": {"style": "social", "plan_id": "p"}}, None, tl["duration"], 44100, lib={"clips": [], "by_id": {}, "vectors": None, "dir": d}) is None


# ----------------------------------------------------------------------------- the knob and the mix
def test_knob_is_off_everywhere_by_default():
    assert "sfx_library_on" in ai_knobs.BOOL
    assert plans.KNOBS["sfx_library_on"][0] is False
    cfg = plans.clean_config({})
    assert cfg["sfx_library_on"] is False
    assert "sfx_library_on" not in ai_knobs.from_config(cfg)           # nothing is written into a request while it is off
    assert ai_knobs.clean({"sfx_library_on": True}) == {"sfx_library_on": True}


def test_timeline_block_is_plain_data():
    b = S.timeline_block({"visual_style": "social", "reduced_motion": True}, "vid1")
    assert b == {"v": 1, "plan_id": "vid1", "style": "social", "reduced_motion": True, "effects_off": False}
    assert S.timeline_block({"sound_effects": "off"}, "v")["effects_off"] is True
    json.dumps(b)


def _tl(n=4):
    return {"duration": 12.0, "scenes": [{"type": "title", "start": 3.0 * i, "duration": 3.0, "sfx": None} for i in range(n)], "mode": "calm"}


def _capture(monkeypatch):
    got = {}

    def fake_mix(nar, music, sfx, out, **kw):
        got.update({"nar": open(nar, "rb").read(), "music": music, "sfx": None if sfx is None else open(sfx, "rb").read(), "kw": {k: v for k, v in kw.items()}})
    monkeypatch.setattr(media, "mix_audio", fake_mix)
    monkeypatch.setattr(media, "peak_db", lambda p: 0.0)
    return got


def test_mix_is_byte_identical_with_the_knob_off(monkeypatch, tmp_path):
    """No `sfx_library` block (the knob is off): the sfx file make_audio hands to the mix is the very file the old code wrote, and the mix call is the same."""
    got = _capture(monkeypatch)
    tl = _tl()
    beats = [np.zeros(1, dtype=np.float32)] * 4
    pipeline.make_audio(tl, [None] * 4, str(tmp_path / "o.m4a"), music_path=None)
    expected = tmp_path / "expected.wav"
    audio.write_wav(str(expected), audio.build_sfx_track(pipeline.sfx_events(tl), 12.0), audio.MIX_SR, channels=2)
    assert got["sfx"] == open(expected, "rb").read()
    assert set(got["kw"]) == {"duration", "music_volume", "swells", "loudness_lufs", "clip_wav"} and got["kw"]["duration"] == 12.0 and got["kw"]["clip_wav"] is None
    assert beats  # (the beats are silent: only the sfx track and the call are under test)


def test_with_the_knob_on_but_silent_policy_the_mix_gets_no_effects_input(monkeypatch, tmp_path):
    got = _capture(monkeypatch)
    for blk in ({"style": "editorial"}, {"style": "social", "reduced_motion": True}):
        tl = {**_tl(), "sfx_library": {**blk, "plan_id": "x"}}
        pipeline.make_audio(tl, [None] * 4, str(tmp_path / "o.m4a"), music_path=None)
        assert got["sfx"] is None          # not even the old per-scene whooshes: silence means silence


def test_with_the_knob_on_the_library_track_replaces_the_old_whooshes(monkeypatch, tmp_path):
    d, fx = make_lib(tmp_path)
    monkeypatch.setattr(S, "ASSET_DIR", d)
    S.reset()
    S.EVENT_CONCEPTS["chapter_start"] = ("ui_wood_tap",)
    got = _capture(monkeypatch)
    tl = {**_tl(8), "duration": 40.0, "scenes": [{"type": "title", "start": 5.0 * i, "duration": 5.0} for i in range(8)], "sfx_library": {"style": "documentary", "plan_id": "x"}}
    pipeline.make_audio(tl, [None] * 8, str(tmp_path / "o.m4a"), music_path=None)
    assert got["sfx"] is not None
    old = tmp_path / "old.wav"
    audio.write_wav(str(old), audio.build_sfx_track(pipeline.sfx_events(tl), 40.0), audio.MIX_SR, channels=2)
    assert got["sfx"] != open(old, "rb").read()
