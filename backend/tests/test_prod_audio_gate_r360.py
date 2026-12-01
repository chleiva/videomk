"""Production's first smoke video (1 Dec 2026, execution c69b185d) was refused twice by the first gate with fail=['audio_silence']: production had NO music library, so the video ends in
a quiet tail (breathing room + outro hold + closing card, about 4.4 s) that no bed fills. The gate now treats that tail as structural, and the audio step never reports a silent mix as done."""
import os
import subprocess
import tempfile

import numpy as np
import pytest

from engine import first_gate as g, media, pipeline, audio, timeline


def _post(silences, duration, tl=None):
    st = {"max_db": -8.0, "silences": silences}
    checks = g.post_checks("x.mp4", duration=duration, target_seconds=30, tl=tl, audio=lambda p, d: st, black=lambda p: [], motion=lambda p: 1.0)
    return {c["name"]: c for c in checks}


def test_the_quiet_tail_of_a_video_without_music_is_not_a_dropout():
    # measured shape of a narration-only mix: last word at 25.55 s, file ends at 29.9 s (tail 0.55 + outro 1.4 + closing card 2.4)
    assert _post([(25.55, 29.907)], 29.9, {"outro_s": 1.4})["audio_silence"]["ok"]
    assert _post([(25.55, 29.907)], 29.9)["audio_silence"]["ok"]


def test_a_gap_in_the_middle_or_a_tail_that_is_far_too_long_still_fails():
    assert not _post([(10.0, 12.0)], 29.9)["audio_silence"]["ok"]
    assert not _post([(10.0, 29.907)], 29.9)["audio_silence"]["ok"]       # the voice died at 10 s: not a structural tail
    assert not _post([(18.0, 21.0), (25.55, 29.907)], 29.9)["audio_silence"]["ok"]


def test_a_real_narration_only_mix_passes_the_gate_end_to_end():
    plan = {"beats": [{"id": f"b{i}", "narration": "x", "scene": {"type": "clip", "props": {}}} for i in range(4)]}
    durs = (6.8, 6.5, 5.6, 3.4)
    tl = timeline.build_timeline(plan, [{"duration": d} for d in durs], video_id="v", fit_seconds=30)   # no `music` in the plan, as in production
    rng = np.random.default_rng(1)
    beats = [(0.2 * np.sin(2 * np.pi * 180 * np.arange(int(d * audio.SR)) / audio.SR) + 0.01 * rng.standard_normal(int(d * audio.SR))).astype(np.float32) for d in durs]
    with tempfile.TemporaryDirectory() as tmp:
        out, padded = os.path.join(tmp, "mix.m4a"), os.path.join(tmp, "padded.m4a")
        pipeline.make_audio(tl, beats, out)
        full = tl["duration"] + 2.4
        subprocess.run([media.ffmpeg_bin(), "-y", "-loglevel", "error", "-i", out, "-af", "apad=pad_dur=2.4", "-t", f"{full:.3f}", padded], check=True)   # the silent closing card
        checks = {c["name"]: c for c in g.post_checks(padded, duration=full, target_seconds=30, tl=tl, black=lambda p: [], motion=lambda p: 1.0)}
    assert checks["audio_silence"]["ok"], checks["audio_silence"]["detail"]


def test_a_silent_mix_of_real_narration_fails_loudly(monkeypatch):
    plan = {"beats": [{"id": "b0", "narration": "x", "scene": {"type": "clip", "props": {}}}]}
    tl = timeline.build_timeline(plan, [{"duration": 3.0}], video_id="v")
    speech = (0.2 * np.sin(2 * np.pi * 180 * np.arange(3 * audio.SR) / audio.SR)).astype(np.float32)

    def silent_mix(nar, music, sfx, out_path, **kw):   # what a broken staging/levelling step would leave behind
        subprocess.run([media.ffmpeg_bin(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "3", "-c:a", "aac", out_path], check=True)
    monkeypatch.setattr(media, "mix_audio", silent_mix)
    with tempfile.TemporaryDirectory() as tmp, pytest.raises(RuntimeError, match="silent"):
        pipeline.make_audio(tl, [speech], os.path.join(tmp, "mix.m4a"))
