"""R342: music for the dynamic mode: selection, looping on the beat grid, beat times in output seconds, and the mix level. No model, no AWS, synthetic audio only."""
import shutil
import subprocess

import numpy as np
import pytest

from engine import library, media, music, music_pick as mp

SR = 44100


def track(tid, energy, bpm, secs=20.0, mood=("upbeat",), good_for=(), grid=True, offset=0.1):
    t = {"id": tid, "title": tid, "description": "x", "mood": list(mood), "energy": energy, "bpm": bpm, "seconds": secs, "good_for": list(good_for)}
    if grid:
        step = 60.0 / bpm
        t["beats"] = [round(offset + i * step, 3) for i in range(int((secs - offset) / step))]
        t["downbeats"] = t["beats"][::4]
    return t


CAT = [track("calm-a", 1, 62, grid=False), track("calm-b", 2, 80, grid=False), track("mid-c", 3, 100),
       track("slow-hype", 5, 90), track("fast-calm", 3, 130)] + [track(f"dyn-{i:02d}", 4 + i % 2, 100 + 4 * i) for i in range(14)]


def test_dynamic_only_fast_and_energetic():
    ok = {t["id"] for t in mp.candidates("dynamic", CAT)}
    assert ok == {f"dyn-{i:02d}" for i in range(14)}          # energy >= 4 and bpm >= 100; the slow hype (90 bpm) and the calm ones are out
    for seed in range(40):
        t = mp.music_for("dynamic", "", 60, f"vid{seed}", CAT)
        assert t["energy"] >= 4 and t["bpm"] >= 100


def test_dynamic_is_deterministic_and_varied():
    assert mp.music_for("dynamic", "x", 60, "abc", CAT) == mp.music_for("dynamic", "x", 60, "abc", CAT)
    picks = {mp.music_for("dynamic", "", 60, f"video-{i}", CAT)["id"] for i in range(60)}
    assert len(picks) >= 9                                      # 60 videos spread over most of the 14 eligible tracks, not one favourite


def test_recent_tracks_are_avoided():
    seq = mp.pick_sequence("dynamic", [f"v{i}" for i in range(40)], CAT)
    for i, tid in enumerate(seq):
        assert tid not in seq[max(0, i - mp.RECENT_N): i]       # never one of the last N used
    seven = [x for x in CAT if x["id"].startswith("dyn-0") and x["id"] <= "dyn-06"]
    t = mp.music_for("dynamic", "", 60, "s", seven, recent=[x["id"] for x in seven[:-1]] + ["unrelated"])
    assert t["id"] == seven[-1]["id"]                           # only one of the last-N window is missing: that one is chosen
    only = [CAT[5]]
    assert mp.music_for("dynamic", "", 60, "s", only, recent=[only[0]["id"]])["id"] == only[0]["id"]   # nothing else exists: repeating beats silence


def test_mood_and_good_for_steer_the_choice():
    cat = [track("a-fast", 5, 120, good_for=["sports"]), track("b-fast", 5, 124, good_for=["comedy"]), track("c-fast", 4, 128, good_for=["photos"])]
    assert mp.music_for("dynamic", "comedy", 60, "any", cat)["id"] == "b-fast"
    assert mp.music_for("dynamic", "sports", 60, "other", cat)["id"] == "a-fast"


def test_calm_mode_keeps_calm_and_planner_choice():
    t = mp.music_for("calm", "", 60, "v", CAT)
    assert t["energy"] <= 3
    plan = {"music": {"track": "calm-a"}}
    assert mp.apply_to_plan(plan, "calm", "v", CAT) is None and plan == {"music": {"track": "calm-a"}}
    plan = {"music": {"track": "calm-a"}}
    tid = mp.apply_to_plan(plan, "dynamic", "v", CAT)
    assert plan["music"]["track"] == tid and tid.startswith("dyn-") and plan["music"]["grid"]["beats"]
    plan = {"music": {"track": "dyn-03"}}
    assert mp.apply_to_plan(plan, "dynamic", "v", CAT) == "dyn-03"      # an energetic choice of the planner stays
    assert mp.music_for("dynamic", "", 60, "v", [CAT[0]]) is None


def impulse_track(t, sr=SR):
    y = np.zeros((int(t["seconds"] * sr), 2), np.float32)
    for b in t["beats"]:
        i = int(round(b * sr))
        y[i: i + 200, :] = 0.8 * np.hanning(200).astype(np.float32)[:, None]
    return y


def peaks(y, sr=SR, thr=0.4):
    m = np.abs(y).max(axis=1)
    idx = np.where((m[1:-1] >= thr) & (m[1:-1] >= m[:-2]) & (m[1:-1] > m[2:]))[0] + 1
    out = []
    for i in idx:
        if not out or (i - out[-1]) / sr > 0.1:
            out.append(i)
    return np.array(out) / sr


def test_loop_layout_joins_are_on_bar_lines_and_beats_stay_even():
    t = track("loop", 5, 120, secs=20.0)
    lay = mp.loop_layout(t, 75.0)
    assert lay["grid"] and lay["loops"] >= 3
    bar = 4 * 60.0 / 120
    starts = [p["at"] for p in lay["passes"][1:]]
    period = starts[1] - starts[0] if len(starts) > 1 else None
    assert period and abs(period / bar - round(period / bar)) < 1e-6    # a whole number of bars
    for p in lay["passes"]:
        assert any(abs(p["src"][0] - d) < 1e-6 for d in t["downbeats"]) or p["src"][0] == 0.0
    d = np.diff(lay["beats"])
    assert abs(d.mean() - 0.5) < 1e-3 and d.max() - d.min() < 1e-3       # an even 120 bpm grid across every join
    assert lay["beats"][-1] < 75.0 and len(lay["beats"]) >= 140
    assert len(lay["downbeats"]) == len(lay["beats"]) // 4 or abs(len(lay["downbeats"]) * 4 - len(lay["beats"])) <= 4


def test_render_puts_the_audio_beats_where_the_grid_says():
    t = track("loop", 5, 120, secs=20.0)
    lay = mp.loop_layout(t, 61.0)
    out = mp.render_layout(impulse_track(t), lay, 61.0)
    assert out.shape[0] == int(61.0 * SR)
    heard = peaks(out)
    grid = np.array(lay["beats"])
    near = np.array([np.min(np.abs(grid - h)) for h in heard])
    assert (near < 0.004).mean() > 0.97                                  # the clicks heard sit on the grid within 4 ms, joins included
    assert len(heard) >= len(grid) - 3
    assert np.abs(np.diff(out[:, 0])).max() < 1.0 + 1e-6                 # no jump louder than the signal itself (no click at the joins)


def test_long_track_plays_straight_and_gridless_falls_back():
    t = track("long", 5, 120, secs=70.0)
    lay = mp.loop_layout(t, 30.0)
    assert lay["loops"] == 0 and lay["beats"][0] == pytest.approx(0.1) and lay["beats"][-1] < 30
    g = mp.loop_layout(track("nogrid", 5, 120, grid=False), 50.0)
    assert g["grid"] is False and g["beats"] == []
    assert mp.beat_times(track("nogrid", 5, 120, grid=False), 50.0) == {"beats": [], "downbeats": []}


def test_beat_times_shift_and_snap():
    t = track("loop", 5, 120, secs=20.0)
    bt = mp.beat_times(t, 40.0, offset_s=2.0)
    assert bt["beats"][0] == pytest.approx(2.1) and bt["beats"][-1] < 40.0
    assert mp.snap_to_beat(5.32, bt["beats"]) == pytest.approx(5.1) or mp.snap_to_beat(5.32, bt["beats"]) == pytest.approx(5.6)
    assert mp.snap_to_beat(5.35, bt["beats"], max_shift_s=0.05) == 5.35


def test_music_render_uses_the_grid_when_the_segment_has_one():
    t = track("loop", 5, 120, secs=20.0)
    spec = music.resolve({"track": "loop", "grid": mp.grid_of(t)}, [0.0], 50.0)
    assert spec["segments"][0]["grid"]["beats"]
    out = music.render(spec, 50.0, lambda tid: impulse_track(t))
    assert out.shape == (50 * SR, 2)
    assert music.resolve({"track": "loop"}, [0.0], 50.0)["segments"][0].get("grid") is None


def test_catalog_keeps_the_analysis_fields():
    raw = {"tracks": [{**track("fast-one", 5, 128), "description": "Fast.", "lufs": -12.3, "drops": [{"t": 9.5, "jump_db": 4.2}, {"bad": 1}], "bpm": 128}]}
    c = library.clean_catalog(raw)[0]
    assert c["beats"] and c["downbeats"] and c["drops"] == [{"t": 9.5, "jump_db": 4.2}] and c["lufs"] == -12.3 and c["good_for"] == []
    bad = library.clean_catalog({"tracks": [{**track("bad-one", 5, 128), "description": "x", "beats": [1, "a"]}]})[0]
    assert "beats" not in bad


def test_music_level_by_mode():
    assert mp.music_volume_for("calm") == 0.2 and mp.music_volume_for(None) == 0.2 and mp.music_volume_for("dynamic") > 0.2
    assert mp.music_volume_for("dynamic") <= 0.7


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_dynamic_mix_is_audible_but_speech_stays_on_top(tmp_path):
    """Synthetic speech (noise bursts, levelled like the pipeline's) over a loud synthetic track: the real `media.mix_audio` with the dynamic level."""
    from engine import audio

    rng = np.random.default_rng(1)
    D = 20.0
    n = int(D * SR)
    voice = np.zeros(n, np.float32)
    for a in range(0, 20, 5):                                          # 3.5 s of "speech" then 1.5 s of pause, four times
        i, j = int(a * SR), int((a + 3.5) * SR)
        voice[i:j] = rng.normal(0, 1, j - i).astype(np.float32) * (0.5 + 0.5 * np.sin(np.linspace(0, 40, j - i)) ** 2)
    voice = audio.level_speech(voice, SR) if hasattr(audio, "level_speech") else voice
    t = np.arange(n) / SR
    music_y = (0.5 * np.sin(2 * np.pi * 220 * t) * (1 + np.sign(np.sin(2 * np.pi * 2 * t))) / 2 + 0.2 * rng.normal(0, 1, n)).astype(np.float32)
    audio.write_wav(str(tmp_path / "v.wav"), voice, audio.MIX_SR, channels=1)
    audio.write_wav(str(tmp_path / "m.wav"), library.segment_audio(np.stack([music_y, music_y], 1), D), audio.MIX_SR, channels=2)

    def level_in_mix(vol):
        out = tmp_path / f"o{vol}.m4a"
        media.mix_audio(str(tmp_path / "v.wav"), str(tmp_path / "m.wav"), None, str(out), duration=D, music_volume=vol)
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(out), "-f", "f32le", "-ac", "1", "-ar", str(SR), "-"], capture_output=True).stdout
        mix = np.frombuffer(raw, dtype="<f4")
        return mix

    def rms_db(x):
        return 20 * np.log10(max(float(np.sqrt(np.mean(x ** 2))), 1e-9))

    calm, dyn = level_in_mix(mp.music_volume_for("calm")), level_in_mix(mp.music_volume_for("dynamic"))
    pause = slice(int(3.9 * SR), int(4.9 * SR))                        # a pause: only the music
    speech = slice(int(0.5 * SR), int(3.0 * SR))
    gain = rms_db(dyn[pause]) - rms_db(calm[pause])
    assert gain > 4.0                                                  # the dynamic music is clearly louder than the calm one in the pauses
    ratio_pause = rms_db(dyn[speech]) - rms_db(dyn[pause])
    assert ratio_pause > 3.0                                           # and the voice is still the loudest thing while it speaks (the music is ducked)
