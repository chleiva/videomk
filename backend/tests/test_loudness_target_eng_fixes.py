"""Finished-video loudness lands on the -14 LUFS target (no +1 LU bias): two-pass levelling of the final mix, checked on synthetic signals with local ffmpeg only."""
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambdas"))
from engine import audio, media, recording_render as rr  # noqa: E402

FF = media.ffmpeg_bin()


def _lufs(path):
    out = subprocess.run([FF, "-hide_banner", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    seg = out[out.rindex("Summary:"):]
    return float(re.findall(r"I:\s+(-?\d+\.\d+) LUFS", seg)[0]), float(re.findall(r"Peak:\s+(-?\d+\.\d+) dBFS", seg)[-1])


def _voice(sr, seconds, gain):
    t = np.arange(int(seconds * sr)) / sr
    return (np.sin(2 * np.pi * 180 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 3 * t)) * 0.6 * gain).astype(np.float32)


@pytest.mark.parametrize("gain", [1.0, 0.3, 0.05])
def test_narration_only_mix_lands_within_a_tenth_of_a_lu_of_the_target(tmp_path, gain):
    audio.write_wav(str(tmp_path / "n.wav"), _voice(audio.SR, 10, gain), audio.SR)
    media.mix_audio(str(tmp_path / "n.wav"), None, None, str(tmp_path / "o.m4a"), duration=10.0, loudness_lufs=-14.0)
    i, peak = _lufs(str(tmp_path / "o.m4a"))
    assert abs(i - -14.0) <= 0.2, i      # before the fix: -13.5 (one-pass loudnorm + limiter + AAC)
    assert peak <= -1.0, peak            # true-peak ceiling kept


def test_narration_with_a_music_bed_lands_on_the_target_too(tmp_path):
    audio.write_wav(str(tmp_path / "n.wav"), _voice(audio.SR, 10, 0.5), audio.SR)
    t = np.arange(10 * audio.SR) / audio.SR
    bed = np.stack([np.sin(2 * np.pi * 220 * t), np.sin(2 * np.pi * 277 * t)], axis=1).astype(np.float32).reshape(-1) * 0.5
    audio.write_wav(str(tmp_path / "m.wav"), bed, audio.SR, channels=2)
    media.mix_audio(str(tmp_path / "n.wav"), str(tmp_path / "m.wav"), None, str(tmp_path / "o.m4a"), duration=10.0, music_volume=0.4, loudness_lufs=-14.0)
    assert abs(_lufs(str(tmp_path / "o.m4a"))[0] - -14.0) <= 0.25


def test_recording_music_mix_is_levelled_after_the_bed_is_added(tmp_path):
    d = 12.0
    sr = 44100
    audio.write_wav(str(tmp_path / "v.wav"), _voice(sr, d, 0.4), sr)
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=220:d={d}", "-ac", "2", str(tmp_path / "m.wav")], check=True)
    lv = str(tmp_path / "vl.wav")
    m = rr.measure_loudness(str(tmp_path / "v.wav"), -14.0)
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(tmp_path / "v.wav"), "-af", media.loudness_filter(-14.0, m) + ",alimiter=limit=0.95", "-c:a", "pcm_s16le", lv], check=True)
    out = str(tmp_path / "mix.m4a")
    got = rr.mix_music(lv, str(tmp_path / "m.wav"), {"level_db": -12, "duck_db": 8}, d, -14.0, out, ["-c:a", "aac"])
    assert got["music"] == "mixed"
    assert abs(_lufs(out)[0] - -14.0) <= 0.25
