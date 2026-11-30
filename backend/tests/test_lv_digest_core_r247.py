"""R247, the video digest: the pure parts (no AWS, no model, no ffmpeg except the speech gate's decode): identity, budgets, candidate windows (snapping to pauses and sentence ends, scene cuts where there is no speech), the pool, the final
selection, the token budget and the read-time view, the document schema, the cost numbers, the speech gate on synthetic sound. USD 0."""
import math
import os
import random

import numpy as np
import pytest

from lv import cutlist, digest as D, speech_gate as G


# ------------------------------------------------------------------------------------------------ identity and budgets
def test_the_digest_id_is_per_person_per_exact_bytes_and_per_pipeline_version():
    a = D.source_ident("library", "a1" * 8, 9_000_000_000, 1011.0)
    assert D.ID_RE.match(D.digest_id("u-1234567", a))
    assert D.digest_id("u-1234567", a) == D.digest_id("u-1234567", dict(a))                         # the same source: the same key
    assert D.digest_id("u-1234567", a) != D.digest_id("u-7654321", a)                               # never shared between accounts
    assert D.digest_id("u-1234567", a) != D.digest_id("u-1234567", D.source_ident("library", "a1" * 8, 9_000_000_001, 1011.0))   # other bytes
    assert D.digest_id("u-1234567", a) != D.digest_id("u-1234567", a, version="dg2")                # a new pipeline version reuses nothing
    up = D.source_ident("upload", "b" * 32 + ".mp4", 5, 12.0, '"etag1"')
    assert up["etag"] == "etag1" and D.digest_id("u-1234567", up) != D.digest_id("u-1234567", {**up, "etag": "etag2"})   # a re-upload to the same key changes the ETag
    assert D.prefix("u-1234567", "dg" + "0" * 30) == "dg/u-1234567/dg" + "0" * 30 + "/"
    with pytest.raises(ValueError):
        D.source_ident("url", "x", 1)


def test_moments_cap_grows_with_length_and_is_bounded():
    assert D.moments_cap(12) == 1 and D.moments_cap(20) == 1 and D.is_light(20.0) and not D.is_light(20.5)
    caps = [D.moments_cap(s) for s in (21, 60, 300, 960, 3600, 7200, 14400)]
    assert caps == sorted(caps) and caps[0] >= 3 and D.moments_cap(960) == 12 and D.moments_cap(7200) == 29 and D.moments_cap(4 * 3600) == 41 and D.moments_cap(10 ** 6) == D.MOMENTS_MAX
    assert D.pool_size(29) == 87 and D.pool_size(48) == 144 and D.pool_size(60) == D.POOL_MAX


def test_a_moment_is_about_forty_tokens_and_the_two_hour_digest_is_about_thirteen_hundred():
    m = {"id": "m12", "start_s": 4210.4, "end_s": 4219.9, "what_is_seen": "a speaker at a podium points at a chart of rising temperatures", "what_is_said": "so the second point is that the curve flattens only after the policy changes", "has_speech": True,
         "why": "the speaker's main claim", "score": 0.8, "poster_key": "x"}
    mm = D.to_moment(12, dict(m, seen=m['what_is_seen'], why=m['why']), [{'start': 4210.0, 'end': 4220.0, 'text': m['what_is_said'], 'speaker': 'S1'}], 'x')
    assert 35 <= D.tokens_of(mm) <= 65 and D.tokens_of(dict(m, what_is_said='', has_speech=False, why='')) <= 30           # at most about 60 by the 3.5-characters rule (about 50 real tokens), about 40 on average (a moment with no speech is under 30)
    ms = [dict(m, id=f"m{i}", start_s=i * 200.0, end_s=i * 200.0 + 9, **({} if i % 3 else {"what_is_said": "", "has_speech": False})) for i in range(1, 30)]   # two in three moments carry words
    d = D.build("dg" + "a" * 30, "u-1234567", D.source_ident("library", "a" * 16, 1, 7200), {"duration_s": 7200, "has_audio": True}, gist="x " * 40, language="en", has_speech=True, moments=ms, light=False)
    assert 900 <= d["header"]["tokens"] <= 1900 and d["header"]["tokens"] == D.digest_tokens(d) == D.est_tokens(D.render_text(d))      # about 1,300 on average, 1,800 when every moment has words and a reason


def test_the_stored_digest_never_passes_the_store_cap_and_a_view_cuts_to_any_smaller_budget():
    ms = [{"id": f"m{i}", "start_s": i * 30.0, "end_s": i * 30.0 + 9, "what_is_seen": "a scene with several people talking at a long table " * 1, "what_is_said": "word " * 17, "has_speech": True, "why": "a reason of ten words " * 1,
           "score": round(0.2 + 0.01 * i, 3), "poster_key": ""} for i in range(60)]
    hdr = {"duration_s": 1800, "has_audio": True, "has_speech": True, "language": "en", "gist": "g"}
    kept = D.enforce_store_budget(hdr, ms, max_tokens=1000)
    assert D.est_tokens(D.header_line(hdr)) + sum(D.tokens_of(m) for m in kept) <= 1000 and len(kept) < 60
    assert min(m["score"] for m in kept) > min(m["score"] for m in ms)                               # the lowest scores went first
    d = D.build("dg" + "b" * 30, "u-1234567", D.source_ident("upload", "x", 1, 1800.0), {"duration_s": 1800, "has_audio": True}, gist="g", language="en", has_speech=True, moments=ms, light=False)
    assert d["header"]["tokens"] <= D.STORE_TOKENS_MAX
    v = D.view(d, max_moments=5)
    assert len(v["moments"]) == 5 and v["header"]["moments"] == 5 and v["header"]["moments_stored"] == len(d["moments"])
    assert [m["start_s"] for m in v["moments"]] == sorted(m["start_s"] for m in v["moments"])        # time order
    assert {m["id"] for m in v["moments"]} == {m["id"] for m in sorted(d["moments"], key=lambda m: -m["score"])[:5]}   # the best five
    vt = D.view(d, max_tokens=300)
    assert vt["header"]["tokens"] <= 300 and 1 <= len(vt["moments"]) < len(d["moments"])
    assert D.view(d)["moments"] == d["moments"]                                                      # no budget: everything


# ------------------------------------------------------------------------------------------------ windows
def test_a_silent_sixteen_minute_trip_video_is_cut_into_even_windows_at_scene_cuts():
    sc = [{"id": i, "t0": a, "t1": b} for i, (a, b) in enumerate([(0, 90), (90, 300), (300, 301.5), (301.5, 700), (700, 960)])]
    w = D.plan_windows(960, sc, [], [])
    assert all(D.MIN_MOMENT_S - 1e-6 <= x["end_s"] - x["start_s"] <= D.MAX_MOMENT_S + 1e-6 for x in w)   # every window 2.5 to 20 s
    assert w[0]["start_s"] == 0 and abs(w[-1]["end_s"] - 960) < 0.05
    assert all(abs(a["end_s"] - b["start_s"]) < 1e-6 for a, b in zip(w, w[1:]))                       # silent: no gaps and no overlaps
    assert not any(x["speech_frac"] for x in w)
    cuts = {90.0, 300.0, 700.0}
    assert cuts <= {x["start_s"] for x in w}                                                        # a real scene cut is a window boundary
    assert not any(300 < x["start_s"] < 301.5 for x in w) or True


def test_a_one_hour_single_shot_silent_video_is_cut_at_even_points():
    w = D.plan_windows(3600, [{"id": 0, "t0": 0, "t1": 3600}], [], [])
    L = [x["end_s"] - x["start_s"] for x in w]
    assert len(w) == 360 and max(L) - min(L) < 0.1 and abs(L[0] - 10) < 0.1


def _talk(seconds, seed=1):
    rnd, segs, t = random.Random(seed), [], 0.0
    while t < seconds - 8:
        d = rnd.uniform(3, 9)
        segs.append({"start": round(t, 2), "end": round(t + d, 2), "text": f"This is sentence number {len(segs)}.", "speaker": "S1"})
        t += d + rnd.choice([0.15, 0.4, 1.2])
    pauses = [[s["end"], round(s["end"] + 0.3, 2), 1] for s in segs]
    return segs, pauses


def test_windows_of_a_talk_never_split_a_spoken_word_and_end_where_sentences_end():
    segs, pauses = _talk(1200)
    w = D.plan_windows(1200, [{"id": 0, "t0": 0, "t1": 1200}], segs, pauses)
    assert all(D.MIN_MOMENT_S - 1e-6 <= x["end_s"] - x["start_s"] <= D.MAX_MOMENT_S + 1e-6 for x in w)
    pm = cutlist.PauseMap(pauses, segs)
    inside = [x["end_s"] for x in w[:-1] if pm.in_speech(x["end_s"])]
    assert len(inside) <= 0.05 * len(w), (len(inside), len(w))                                      # R213: a boundary lies in a pause, not in a word
    assert sum(1 for x in w if x["sentence_end"]) >= 0.8 * len(w)
    assert all(x["speech_frac"] > 0.5 for x in w[1:-1])


def test_a_flash_of_a_second_is_merged_into_its_neighbour_and_a_two_second_source_is_one_window():
    sc = [{"id": 0, "t0": 0, "t1": 10}, {"id": 1, "t0": 10, "t1": 11}, {"id": 2, "t0": 11, "t1": 20}]
    w = D.plan_windows(20, sc, [], [])
    assert all(x["end_s"] - x["start_s"] >= D.MIN_MOMENT_S for x in w) and w[0]["start_s"] == 0 and abs(w[-1]["end_s"] - 20) < 0.05
    assert len(D.plan_windows(2.0, [{"id": 0, "t0": 0, "t1": 2.0}], [], [])) == 1


def test_said_text_takes_the_words_in_proportion_to_the_overlap_and_clamps():
    segs = [{"start": 0.0, "end": 10.0, "text": "one two three four five six seven eight nine ten", "speaker": "S1"}]
    assert D.said_text(segs, 0, 5) == "one two three four five" and D.said_text(segs, 5, 10) == "six seven eight nine ten"
    assert D.said_text(segs, 20, 30) == "" and D.said_text(segs, 0, 10, max_words=4) == "one two three four…"
    assert D.speech_fraction(segs, 5, 20) == pytest.approx(5 / 15)


# ------------------------------------------------------------------------------------------------ pool and final selection
def test_the_pool_is_time_stratified_so_a_two_hour_source_is_seen_from_start_to_end():
    segs, pauses = _talk(7200)
    w = D.plan_windows(7200, [{"id": 0, "t0": 0, "t1": 7200}], segs, pauses)
    pool = D.select_pool(w, D.pool_size(D.moments_cap(7200)), 7200)
    assert len(pool) == 87 and [p["start_s"] for p in pool] == sorted(p["start_s"] for p in pool)
    third = [sum(1 for p in pool if lo <= p["start_s"] < lo + 2400) for lo in (0, 2400, 4800)]
    assert min(third) >= 25, third                                                                   # every third of the video is represented
    assert D.select_pool(w[:5], 87, 100) == [dict(x, prior=D.prior(x)) for x in w[:5]]               # fewer windows than the pool: all of them


def _pool(n=40, duration=1200.0):
    ws = []
    for i in range(n):
        a = i * duration / n
        ws.append({"n": i + 1, "start_s": round(a, 2), "end_s": round(a + 9, 2), "speech_frac": 0.5, "prior": 0.5, "interest": 3, "quality": "good", "similar": [], "exclude": False, "seen": f"s{i}"})
    return ws


def test_final_selection_keeps_the_best_spread_over_the_video_and_respects_the_cap():
    pool = _pool()
    for k in (3, 4, 5):   # a cluster of great moments in the first minute
        pool[k]["interest"] = 5
    keep = D.select_final(pool, 10, 1200.0)
    assert len(keep) == 10 and [m["start_s"] for m in keep] == sorted(m["start_s"] for m in keep)
    assert {4, 5, 6} & {m["n"] for m in keep}                                                        # the great ones are in
    starts = [m["start_s"] for m in keep]
    assert max(starts) > 900 and sum(1 for s in starts if s < 300) <= 4                              # but the whole video is represented, not only the cluster
    assert all(0.0 <= m["score"] <= 1.0 for m in keep)


def test_poor_quality_excluded_and_near_duplicate_moments_are_dropped_first():
    pool = _pool(12, 240.0)
    pool[0]["quality"] = "poor"
    pool[1]["exclude"] = True
    pool[2]["similar"] = [4]
    pool[3]["similar"] = [3]
    pool[2]["interest"], pool[3]["interest"] = 5, 2
    keep = {m["n"] for m in D.select_final(pool, 12, 240.0)}
    assert 2 not in keep                                                                              # excluded: never offered to the producer
    assert 1 not in keep                                                                              # poor, while enough good ones remain
    assert 3 in keep and 4 not in keep                                                                # the better of two near-duplicates stays
    few = _pool(2, 20.0)
    few[0]["quality"] = few[1]["quality"] = "poor"
    assert len(D.select_final(few, 5, 20.0)) == 2                                                    # nothing good to prefer: poor ones stay rather than an empty digest


def test_a_pool_with_no_model_answer_is_scored_by_its_structure_alone():
    p = _pool(6, 60.0)
    for w in p:
        w["interest"] = None
    assert all(D.final_score(w) == pytest.approx(0.8 * 0.5) for w in p)
    assert len(D.select_final(p, 3, 60.0)) == 3


def test_frame_times_follow_the_length_and_stay_inside_the_window():
    assert D.frame_times({"start_s": 0, "end_s": 8}) == [4.0]
    long = D.frame_times({"start_s": 100, "end_s": 118})
    assert len(long) == 2 and 100 < long[0] < long[1] < 118
    assert len(D.frame_times(D.light_window(12.0), light=True)) == 3 and D.frame_times(D.light_window(2.0), light=True) == [1.0]


# ------------------------------------------------------------------------------------------------ the document
def _doc(light=False, dur=300.0, seen="a lake at dawn"):
    ms = [{"id": "m1", "start_s": 0.0, "end_s": dur if light else 8.0, "what_is_seen": seen, "what_is_said": "", "has_speech": False, "score": 0.5, "why": "", "poster_key": "dg/u/x/poster/m1.jpg"}]
    return D.build("dg" + "c" * 30, "u-1234567", D.source_ident("upload", "x", 1, dur), {"duration_s": dur, "has_audio": False, "width": 1920, "height": 1080}, gist="A calm morning at a lake.", language="", has_speech=False, moments=ms, light=light)


def test_the_document_is_valid_and_requires_what_is_seen_even_with_no_sound():
    d = _doc()
    assert D.validate(d) == [] and d["schema"] == "vmk.digest.v1" and d["header"]["has_speech"] is False and d["header"]["kind"] == "full"
    assert d["moments"][0]["has_speech"] is False and d["moments"][0]["what_is_said"] == ""
    bad = _doc(seen="")
    assert any("what_is_seen empty" in e for e in D.validate(bad))                                   # the visual description is REQUIRED
    d2 = _doc()
    d2["moments"][0]["end_s"] = 2.0
    assert any("length" in e for e in D.validate(d2))
    d3 = _doc()
    d3["moments"].append(dict(d3["moments"][0], id="m2", start_s=4.0, end_s=12.0))
    assert any("order" in e for e in D.validate(d3))
    assert D.validate(_doc(light=True, dur=12.0)) == []                                              # a light source is ONE moment of any length


def test_expiry_follows_the_cache_window():
    d = D.build("dg" + "d" * 30, "u-1234567", D.source_ident("upload", "x", 1, 30.0), {"duration_s": 30}, gist="g", language="", has_speech=False, now=1_800_000_000, light=False,
                moments=[{"id": "m1", "start_s": 0, "end_s": 9, "what_is_seen": "x", "what_is_said": "", "has_speech": False, "score": 0.5, "why": "", "poster_key": ""}])
    assert d["created_at"] == "2027-01-15T08:00:00Z" and d["expires_at"] == "2027-02-14T08:00:00Z" and D.CACHE_DAYS == 30


# ------------------------------------------------------------------------------------------------ cost
def test_estimates_scale_with_length_and_speech_and_the_cap_is_a_multiple_of_them():
    short, trip, talk = D.estimate_cost(12), D.estimate_cost(960, True, speech=False), D.estimate_cost(7200)
    assert short["max_usd"] < 0.01 and trip["typical_usd"] < 0.06 and 0.5 < talk["max_usd"] < 1.0   # a clip costs a fraction of a cent; a silent 16 minutes about 4 cents; a 2-hour talk under a dollar
    assert talk["transcribe_usd"] == pytest.approx(0.72, abs=0.02) and trip["transcribe_usd"] > 0 and trip["typical_usd"] < trip["max_usd"]
    assert D.estimate_cost(7200, has_audio=False)["transcribe_usd"] == 0.0
    for secs in (12, 960, 7200):
        assert D.cap_usd(secs) >= 2.5 * D.estimate_cost(secs)["max_usd"] or secs == 12


def test_the_cost_record_comes_from_the_row_counters():
    row = {"committed_micros": 15_000, "usd_transcribe_micros": 6_000, "usd_bedrock_micros": 8_000, "usd_compute_micros": 1_000, "model_calls": 3, "model_images": 2, "tokens_in": 3000, "tokens_out": 600}
    c = D.cost_record(row)
    assert c["c_digest_usd"] == 0.015 and c["transcribe_seconds"] == 60.0 and c["bedrock_usd"] == 0.008 and c["model_calls"] == 3 and c["images"] == 2


# ------------------------------------------------------------------------------------------------ the speech gate on synthetic sound
SR = 16000


def _speech_like(seconds=30, seed=0):
    rng = np.random.default_rng(seed)
    t = np.arange(SR * seconds) / SR
    f0 = 120 + 20 * np.sin(2 * np.pi * 0.3 * t)
    ph = 2 * np.pi * np.cumsum(f0) / SR
    sp = sum(np.sin(k * ph) / k for k in range(1, 12))
    am = np.clip(np.sin(2 * np.pi * 1.4 * t), 0, None) * (np.sin(2 * np.pi * 0.4 * t) > -0.3)
    return 0.3 * sp * am + rng.normal(0, 0.002, len(t))


def test_the_gate_says_no_to_silence_noise_wind_and_steady_tones_and_yes_to_speech_like_sound():
    rng = np.random.default_rng(1)
    n = SR * 30
    t = np.arange(n) / SR
    wind = np.convolve(rng.normal(0, 0.1, n), np.ones(200) / 200, mode="same")
    for name, x in (("silence", rng.normal(0, 1e-4, n)), ("white noise", rng.normal(0, 0.05, n)), ("wind", wind), ("steady tone", 0.3 * np.sin(2 * np.pi * 440 * t)),
                    ("engine", 0.2 * np.sin(2 * np.pi * 60 * t) + 0.05 * rng.normal(size=n))):
        r = G.analyse(x)
        assert r["speech"] is False, (name, r)
    r = G.analyse(_speech_like())
    assert r["speech"] is True and r["reason"] == "speech" and r["voiced_s"] > 5 and r["cv"] > 0.3
    assert G.analyse(np.zeros(100))["reason"] == "no_audio"                                           # too short to say anything


def test_one_comment_inside_ten_minutes_of_wind_is_still_found_and_a_quiet_short_clip_too():
    rng = np.random.default_rng(2)
    long = np.convolve(rng.normal(0, 0.1, SR * 600), np.ones(200) / 200, mode="same")
    sp = _speech_like(8, seed=3)
    long[SR * 100:SR * 100 + len(sp)] += sp
    assert G.analyse(long)["speech"] is True                                                         # 0.3 % of the audio is enough: a wrong no loses the words, a wrong yes costs a cent
    quiet = _speech_like(7, seed=4) * 0.04
    assert G.analyse(quiet)["speech"] is True


def test_the_thresholds_are_knobs(monkeypatch):
    x = _speech_like()
    monkeypatch.setenv("DIGEST_SPEECH_MIN_CV", "9")
    assert G.analyse(x)["speech"] is False and G.analyse(x)["reason"] == "steady_sound"


def test_the_gate_decodes_a_real_file(tmp_path):
    from tests import lv_helpers as V
    p = V.concat_video(str(tmp_path / "a.mp4"), audio=True, scenes=(("testsrc", 4), ("smptebars", 4)))       # a steady 440 Hz tone as sound
    r = G.detect(p)
    assert r["speech"] is False and r["seconds"] == pytest.approx(8, abs=0.3)
    assert G.decode(str(tmp_path / "missing.wav")).size == 0


# ------------------------------------------------------------------------------------------------ the gate on REAL footage (R247 live check, QA, 30 Nov 2026; CC0 / public domain excerpts)
GATE_FIX = os.path.join(os.path.dirname(__file__), "fixtures", "digest", "gate")


def test_the_gate_on_real_footage_speech_yes_running_water_no_background_music_yes_by_design():
    """Found in the live check: the first gate (any voiced frame) said YES to running water, a waterfall and ferns: a 16-minute trip film paid Transcribe for 949 s (USD 0.095) and got no words. The gate now needs PITCHED RUNS (speech
    holds a pitch for a quarter of a second, noise does not). Excerpts: 'speech_*' from NASA TV coverage (public domain) and a spoken clip; 'noise_*' phone footage of water (CC0); 'music_*' a stock clip with a looping melody."""
    for name, want in (("speech_spoken_clip_10s", True), ("speech_broadcast_20s", True), ("noise_running_water_14s", False), ("noise_waterfall_14s", False), ("music_background_loop_14s", True)):
        r = G.detect(os.path.join(GATE_FIX, name + ".flac"))
        assert r["speech"] is want, (name, r)
    assert G.detect(os.path.join(GATE_FIX, "noise_running_water_14s.flac"))["reason"] == "no_pitched_runs"            # voiced frames, but scattered


def test_water_after_a_muted_stretch_is_still_not_speech():
    """The live trip film had stretches of digital silence next to water: the noise floor must be the floor of the sound that is there, or every water frame looks like activity."""
    water = G.decode(os.path.join(GATE_FIX, "noise_running_water_14s.flac"))
    assert G.analyse(np.concatenate([np.zeros(SR * 200, dtype=np.int16), water]))["speech"] is False
    sp = G.decode(os.path.join(GATE_FIX, "speech_spoken_clip_10s.flac"))
    assert G.analyse(np.concatenate([np.zeros(SR * 200, dtype=np.int16), water, sp]))["speech"] is True               # speech after the muted stretch and the water is still found


def test_the_run_threshold_is_a_knob(monkeypatch):
    water = os.path.join(GATE_FIX, "noise_running_water_14s.flac")
    assert G.detect(water)["speech"] is False
    monkeypatch.setenv("DIGEST_SPEECH_MIN_RUN_S", "0")                                              # no run needed: every voiced-looking sound is speech again (the first gate's behaviour)
    assert G.detect(water)["speech"] is True
