"""R528 item 2: the dynamic style's beat grid follows the music's REAL tempo and first beat when the track has no beat list (it was a fixed 120 BPM that drifted against a 112 BPM
track). Offline: synthetic click tracks, two 30 s excerpts of our own library tracks (tests/fixtures/tempo_r528), the cache shipped with the engine. No model, no AWS."""
import json
import os
import shutil

import numpy as np
import pytest

from engine import dynamic_kit as K, tempo as T

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, "fixtures", "tempo_r528")
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg decodes the excerpts")


def click_track(bpm, first, secs=30.0, noise=0.05, seed=1, offbeat=False):
    """Clicks on every beat (a low thump on the downbeat, every fourth beat), white noise under them; `offbeat` adds louder hi-hat-like clicks half a beat later (a strummed
    folk track: the loudest onsets are NOT the beat)."""
    sr = T.SR
    rng = np.random.default_rng(seed)
    y = rng.normal(0, noise, int(secs * sr)).astype(np.float32)
    n = int(0.03 * sr)
    env = np.exp(-np.arange(n) / (0.008 * sr))
    p, t, k = 60.0 / bpm, first, 0
    while t < secs - 0.1:
        i = int(t * sr)
        y[i:i + n] += (1.0 if k % 4 == 0 else 0.6) * np.sin(2 * np.pi * (70 if k % 4 == 0 else 110) * np.arange(n) / sr) * env
        if offbeat:
            j = int((t + p / 2) * sr)
            if j + n < y.size:
                y[j:j + n] += 1.2 * np.sin(2 * np.pi * 4000 * np.arange(n) / sr) * env
        t += p
        k += 1
    return y


def phase_err(a, b, period):
    d = (a - b) % period
    return min(d, period - d)


@pytest.mark.parametrize("bpm,first", [(112.0, 0.37), (124.5, 0.10), (96.0, 0.52), (140.0, 0.20), (75.0, 0.60)])
def test_click_track_tempo_and_first_beat(bpm, first):
    r = T.estimate(click_track(bpm, first))
    assert abs(r["bpm"] - bpm) <= 0.3, r
    assert phase_err(r["first"], first, 60.0 / bpm) <= 0.016, r        # within half a frame at 30 fps
    assert r["phase"] == 0 and r["src"] == "measured" and r["conf"] > 3.0


def test_offbeat_clicks_do_not_pull_the_grid_half_a_beat_off():
    bpm, first = 112.0, 0.30
    r = T.estimate(click_track(bpm, first, offbeat=True))
    assert abs(r["bpm"] - bpm) <= 0.3 and phase_err(r["first"], first, 60.0 / bpm) <= 0.02, r


def test_estimate_is_deterministic_and_noise_alone_has_no_confidence():
    y = click_track(118.0, 0.2)
    assert T.estimate(y) == T.estimate(y.copy())
    noise = np.random.default_rng(3).normal(0, 0.1, T.SR * 20).astype(np.float32)
    r = T.estimate(noise, catalog_bpm=100.0)
    assert r["conf"] < T.CONF_MIN and r["src"] == "catalog" and r["bpm"] == pytest.approx(100.0, abs=1.6)


@needs_ffmpeg
@pytest.mark.parametrize("track,catalog_bpm", [("travel-folk", 112), ("newsroom-pulse", 120)])
def test_real_tracks_match_the_catalogue_bpm_and_the_cached_full_track_phase(track, catalog_bpm):
    y = T.decode(os.path.join(FIX, "%s-30s.mp3" % track))
    r = T.estimate(y, catalog_bpm=catalog_bpm)
    assert abs(r["bpm"] - catalog_bpm) / catalog_bpm <= 0.015, r                # the owner's track is 112, never the old 120
    full = T.load_cache()[track]                                                 # measured on the whole track by scripts/music_tempo.py
    assert abs(full["bpm"] - catalog_bpm) / catalog_bpm <= 0.015
    assert phase_err(r["first"], full["first"], 60.0 / full["bpm"]) <= 0.03, (r, full)


def test_the_shipped_cache_covers_the_published_library_with_sane_values():
    c = T.load_cache()
    assert len(c) >= 40 and "travel-folk" in c
    for tid, e in c.items():
        assert 40.0 <= e["bpm"] <= 200.0 and 0.0 <= e["first"] < 60.0 / e["bpm"] + 1e-6 and e["phase"] in (0, 1, 2, 3), tid
        assert e["src"] in ("measured", "catalog_guided", "catalog"), tid
        if e.get("catalog_bpm") and e["src"] == "measured":
            ratio = e["bpm"] / e["catalog_bpm"]
            assert 0.9 <= ratio <= 1.1, (tid, e)                                  # a free estimate is kept only near the catalogue tempo


def test_the_plan_grid_uses_the_measured_tempo_not_120():
    g = K.grid_of_plan({"music": {"track": "travel-folk"}})
    e = T.load_cache()["travel-folk"]
    assert g.src == "tempo_measured" and g.bpm == pytest.approx(e["bpm"], abs=1e-6) and g.first == pytest.approx(e["first"] % (60.0 / e["bpm"]))
    assert abs(g.bpm - 112.0) < 1.0                                               # before R528: 120 (src fixed)
    beat_k = g.time(g.index(100.0))                                               # after 100 s a 120 BPM grid would be 5.4 beats off; this one is on the music's beat
    assert phase_err(beat_k, e["first"], 60.0 / e["bpm"]) < 1e-6


def test_grid_sources_in_order_beats_then_tempo_then_catalogue_then_fixed():
    beats = [0.25 + i * 0.5 for i in range(40)]
    assert K.grid_of_plan({"music": {"track": "travel-folk", "grid": {"beats": beats, "downbeats": beats[::4]}}}).src == "music"
    assert K.grid_of_plan({"music": {"track": "a-new-track", "bpm": 104}}).src == "catalog"
    assert K.grid_of_plan({"music": {"track": "a-new-track", "bpm": 104}}).bpm == pytest.approx(104.0)
    assert K.grid_of_plan({"music": {"track": "a-new-track"}}).src == "fixed"
    assert K.grid_of_plan({}).src == "fixed" and K.grid_of_plan({}).bpm == pytest.approx(120.0)                 # no music: the fixed visual grid
    assert K.grid_of_plan({"music": {"track": "travel-folk"}, "music_mode": "off"}).src == "fixed"
    assert T.grid_for({"track": "x", "bpm": 48})[0] == pytest.approx(60.0 / 96.0)                              # a drone at 48 pulses at 96
    assert T.grid_for({"track": "x", "bpm": "nonsense"}) is None and T.grid_for({"track": "x", "bpm": 0}) is None


def test_dynamic_music_pick_carries_the_catalogue_bpm_when_the_track_has_no_beats():
    from engine import music_pick
    tracks = [{"id": "fast-one", "title": "f", "description": "x", "mood": ["upbeat"], "energy": 5, "bpm": 126, "seconds": 120.0}]
    plan = {"music": {"track": "slow"}}
    music_pick.apply_to_plan(plan, "dynamic", "v1", tracks)
    assert plan["music"] == {"track": "fast-one", "bpm": 126}
    calm = {"music": {"track": "slow"}}
    assert music_pick.apply_to_plan(calm, "calm", "v1", tracks) is None and calm == {"music": {"track": "slow"}}


def test_cache_file_is_valid_json_and_sorted():
    with open(T.CACHE_PATH, encoding="utf-8") as fh:
        d = json.load(fh)
    assert d["version"] == T.VERSION and list(d["tracks"]) == sorted(d["tracks"])
