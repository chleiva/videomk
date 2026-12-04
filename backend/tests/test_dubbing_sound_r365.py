"""R365: the sound of a dub: the voice behind an interface (a tone fake of Polly), the track, the mix over the original, the audio step. Needs numpy (/tmp/vmk-w/v311/bin/python) and ffmpeg; no model, no Polly, USD 0."""
import json
import os
import subprocess
import tempfile

import pytest

from engine import recording_dub as RD

# ------------------------------------------------------------------------------------------ the voice behind an interface, the sound (needs numpy and ffmpeg)
np = pytest.importorskip("numpy")
SR = 24000
FFMPEG = os.environ.get("FFMPEG_BIN") or "ffmpeg"


class ToneVoice:
    """A recorded-style fake of Polly: a tone burst (2500 Hz) as long as natural speech of the text would be (15 characters a second). No network."""

    def __init__(self, cps=15.0, fail=()):
        self.cps, self.fail, self.calls = cps, set(fail), []

    def synth(self, text, voice=""):
        self.calls.append((text, voice))
        if text in self.fail:
            raise RuntimeError("polly down")
        n = int(len(text) / self.cps * SR)
        t = np.arange(n) / SR
        return (0.3 * np.sin(2 * np.pi * 2500 * t) * np.minimum(1.0, np.minimum(t / 0.02, (n / SR - t) / 0.02 + 0.0))).astype(np.float32)


def test_voice_segments_are_sequential_levelled_and_a_failed_line_is_skipped():
    v = ToneVoice(fail={"b"})
    samples, secs = RD.voice_segments([{"text": "a" * 30}, {"text": "b"}, {"text": "c" * 45}], v, "Ruth")
    assert [c[0][0] for c in v.calls] == ["a", "b", "c"] and all(c[1] == "Ruth" for c in v.calls)
    assert secs[0] == pytest.approx(2.0, abs=0.15) and secs[1] == 0.0 and secs[2] == pytest.approx(3.0, abs=0.15)
    with pytest.raises(RD.DubRejected) as e:
        RD.voice_segments([{"text": "b"}], ToneVoice(fail={"b"}), "Ruth")
    assert e.value.code == "voice_failed"


def test_the_voice_of_a_language_is_the_engines_own_polly_default():
    assert RD.voice_for("en") == "Ruth" and RD.voice_for("es") == "Lupe" and RD.voice_for("es", "ES") == "Sergio"


def _run(*args):
    return subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args], capture_output=True, text=True, check=True)


def _band_db(path, f, a, b):
    """Level (dB) of the `f` Hz component of `path` between a and b seconds."""
    p = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-ss", f"{a}", "-t", f"{b - a}", "-i", path, "-af", f"bandpass=f={f}:width_type=h:w=60,volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    for line in p.stderr.splitlines():
        if "mean_volume" in line:
            return float(line.split("mean_volume:")[1].split("dB")[0])
    return -91.0


@pytest.fixture(scope="module")
def clip():
    """An invented 12 s 'original voice': a 440 Hz tone for the whole clip (the person speaking all the time)."""
    d = tempfile.mkdtemp(prefix="dubtest_")
    orig = os.path.join(d, "orig.wav")
    _run("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100:duration=12", "-af", "volume=0.3", "-ac", "2", orig)
    return d, orig


@pytest.mark.skipif(subprocess.run(["which", FFMPEG], capture_output=True).returncode != 0, reason="no ffmpeg")
@pytest.mark.parametrize("keep", [True, False])
def test_the_translated_voice_is_placed_on_time_and_the_original_is_ducked_or_muted_under_it(clip, keep):
    d, orig = clip
    segs = [{"n": 1, "t0": 1.0, "t1": 3.0, "text": "a" * 30}, {"n": 2, "t0": 5.0, "t1": 7.0, "text": "b" * 60}, {"n": 3, "t0": 9.0, "t1": 11.0, "text": "c" * 30}]
    samples, secs = RD.voice_segments(segs, ToneVoice(), "Ruth")
    got = RD.fit(segs, secs, 12.0)
    assert [i["action"] for i in got["items"]] == ["place", "stretch", "place"]and got["items"][1]["tempo"] > 1.0
    track, out = os.path.join(d, f"track{keep}.wav"), os.path.join(d, f"mix{keep}.wav")
    RD.write_track(samples, got["items"], 12.0, track, d, FFMPEG, SR)
    RD.mix(orig, track, got["items"], 12.0, out, FFMPEG, keep_original=keep)
    spans = RD.spans_of(got["items"])
    assert len(spans) == 3
    for a, b in spans:                                                                                   # the new voice (2500 Hz) is there, inside each span
        assert _band_db(track, 2500, a + 0.15, b - 0.15) > -25.0 and _band_db(out, 2500, a + 0.15, b - 0.15) > -25.0
    assert _band_db(track, 2500, 3.6, 4.8) < -60.0 and _band_db(track, 2500, 0.0, 0.9) < -60.0             # and silent between them
    a, b = spans[1]
    quiet_orig = _band_db(out, 440, 3.5, 4.8)                                                            # the original, where the new voice is silent
    under = _band_db(out, 440, a + 0.4, b - 0.2)                                                         # the original under the new voice
    assert quiet_orig > -40.0 and abs(quiet_orig - _band_db(orig, 440, 3.5, 4.8)) < 1.0                  # untouched in the pauses (the person's own sound stays)
    assert quiet_orig - under >= (10.0 if keep else 15.0)                                               # ducked by at least 10 dB, or muted (the probe's own floor is the new voice leaking into the band)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True).stdout)
    assert dur == pytest.approx(12.0, abs=0.1)
    if keep:
        # The ducked mix must ALWAYS be the full length. sidechaincompress drops what its queues hold at the first end-of-stream, so the mix came out 0.05 to 1.2 s short in about
        # one run of four (this test failed with 11.86 s on 4 Dec 2026). mix_graph now pads both inputs with silence and trims it off: pinned in the graph and by repeated runs.
        g = RD.mix_graph(12.0, got["items"], True)
        assert RD.DUCK_TAIL_PAD_S >= 3.0 and g.count(f"apad=pad_dur={RD.DUCK_TAIL_PAD_S:.0f}") == 2 and g.index("apad=") < g.index("sidechaincompress") and g.endswith("atrim=0:12.000[out]")
        for _ in range(8):
            RD.mix(orig, track, got["items"], 12.0, out, FFMPEG, keep_original=True)
            again = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True).stdout)
            assert again == pytest.approx(12.0, abs=0.01)


@pytest.mark.skipif(subprocess.run(["which", FFMPEG], capture_output=True).returncode != 0, reason="no ffmpeg")
def test_make_audio_takes_the_dub_and_levels_the_whole_mix(clip, monkeypatch):
    """The recording audio step with a dub: one continuous cut of the original, the new voice added, the mix levelled once. A failed mix gives the original's own sound."""
    from engine import recording_render as RR
    d, orig = clip
    segs = [{"n": 1, "t0": 1.0, "t1": 3.0, "text": "a" * 30}, {"n": 2, "t0": 6.0, "t1": 8.0, "text": "b" * 30}]
    samples, secs = RD.voice_segments(segs, ToneVoice(), "Ruth")
    items = RD.fit(segs, secs, 12.0)["items"]
    track = os.path.join(d, "track_ma.wav")
    RD.write_track(samples, items, 12.0, track, d, FFMPEG, SR)
    tl = {"duration": 12.0, "recording": {"spine": [{"src": "R1", "src_start": 0.0, "src_end": 12.0, "out_start": 0.0, "out_end": 12.0}], "sources": {"R1": {"has_audio": True}}}}
    out = os.path.join(d, "final.m4a")
    os.makedirs(os.path.join(d, "w"), exist_ok=True)
    info = RR.make_audio(tl, out, source_of=lambda s: orig, tmp=os.path.join(d, "w"), dub={"wav": track, "items": items, "keep_original": True})
    assert info["dub"] == "mixed" and os.path.getsize(out) > 1000
    plain = os.path.join(d, "plain.m4a")
    info2 = RR.make_audio(tl, plain, source_of=lambda s: orig, tmp=os.path.join(d, "w"))
    assert "dub" not in info2
    assert _band_db(out, 2500, 1.2, 2.8) > -30.0 and _band_db(out, 2500, 1.2, 2.8) - _band_db(plain, 2500, 1.2, 2.8) > 15.0              # the voice is in the dubbed file only
    monkeypatch.setattr(RD, "mix", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    failed = os.path.join(d, "failed.m4a")
    info3 = RR.make_audio(tl, failed, source_of=lambda s: orig, tmp=os.path.join(d, "w"), dub={"wav": track, "items": items, "keep_original": True})
    assert info3["dub"] == "failed" and _band_db(failed, 440, 1.2, 2.8) > -30.0                          # the person's own voice, not a lost video


def test_the_audio_handler_makes_the_track_with_the_injected_voice_and_refunds_when_it_cannot(monkeypatch, tmp_path):
    from engine.handlers import audio_handler as AH
    layer = {"language": "en", "keep_original": True, "segments": [{"n": 1, "t0": 1.0, "t1": 3.0, "text": "a" * 30}, {"n": 2, "t0": 5.0, "t1": 7.0, "text": "b" * 30}]}
    tl = {"duration": 12.0, "recording": {"dub": layer}}
    got = AH._make_dub(tl, "vid-1", {"user_id": "u"}, str(tmp_path), speaker=ToneVoice())
    assert got and os.path.getsize(got["wav"]) > 1000 and [i["action"] for i in got["items"]] == ["place", "place"] and got["chars"] == 60 and got["keep_original"] is True
    assert AH._make_dub({"duration": 12.0, "recording": {}}, "vid-1", {}, str(tmp_path), speaker=ToneVoice()) is None
    calls = []
    import engine.edit_gate as EG
    monkeypatch.setattr(EG, "call", lambda payload: calls.append(payload) or {"refunded": 4})
    assert AH._make_dub(tl, "vid-1", {"user_id": "u"}, str(tmp_path), speaker=ToneVoice(fail={"a" * 30, "b" * 30})) is None
    assert calls == [{"edit_op": "dub_refund", "user_id": "u", "video_id": "vid-1"}]
    long_line = {**layer, "segments": [{"n": 1, "t0": 1.0, "t1": 2.0, "text": "x" * 300}]}   # 20 s of speech in a 1 s slot: skipped, the share is 0: not made, refunded
    calls.clear()
    assert AH._make_dub({"duration": 12.0, "recording": {"dub": long_line}}, "vid-2", {"user_id": "u"}, str(tmp_path), speaker=ToneVoice()) is None and len(calls) == 1



