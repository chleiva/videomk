"""R378: "Polish my voice": the typed request field `voice_polish` (off | on), its separate slice `voice_polish_tighten`, the free route, and the deterministic audio chain (engine/voice_polish.py).
Deterministic: ffmpeg filters only, no model, no AWS, no network. Needs numpy and ffmpeg (/tmp/vmk-w/v311/bin/python). Docs: docs/VOICE_POLISH_R378.md."""
import hashlib
import json
import os
import subprocess

import pytest

from common import edit_fields, edit_intent, edit_memo, i18n, plans, pricing
import quote_api
from tests.test_hardening import launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import wf  # noqa: F401  (fixture)
from tests.test_recording_create_r314 import KEEP, REC, WHOLE, create, facts, quote, rec, sent, video_row  # noqa: F401  (fixtures)

np = pytest.importorskip("numpy")
from engine import media, pipeline, recording_render as rr, voice_polish as vp   # noqa: E402

FFMPEG = os.environ.get("FFMPEG_BIN") or "ffmpeg"
FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "speech", "steps_joanna.wav")
PROMPT = {"prompt": "How do rainbows form in the sky?"}
from tests.test_recording_create_r314 import PROMPT as WORDS   # noqa: E402  (the text of the quote and Create requests of the recording tests)
from tests.test_media_videos_raw import A   # noqa: E402


# ------------------------------------------------------------------------------------------ the typed field
def test_parse_off_and_absent_are_no_choice_and_on_is_kept():
    assert edit_fields.parse({}) == {} and edit_fields.parse({"voice_polish": "off", "voice_polish_tighten": "off"}) == {} and edit_fields.parse({"voice_polish": None}) == {}
    assert edit_fields.parse({"voice_polish": "on"}) == {"voice_polish": "on"}
    assert edit_fields.parse({"voice_polish": "on", "voice_polish_tighten": "on"}) == {"voice_polish": "on", "voice_polish_tighten": "on"}


@pytest.mark.parametrize("field", ["voice_polish", "voice_polish_tighten"])
@pytest.mark.parametrize("bad", ["ON", "yes", "", True, False, 1, ["on"], {"on": 1}])
def test_parse_rejects_anything_else_with_the_allowed_values(field, bad):
    with pytest.raises(edit_fields.Invalid, match=f"'{field}' must be one of: off, on"):
        edit_fields.parse({field: bad})


def test_the_launcher_validates_like_music_and_off_changes_nothing():
    import sf_launcher
    base = sf_launcher.validate_options(dict(PROMPT))
    assert sf_launcher.validate_options({**PROMPT, "voice_polish": "off"}) == base
    assert sf_launcher.validate_options({**PROMPT, "voice_polish": "on"})["voice_polish"] == "on"
    with pytest.raises(sf_launcher.BadRequest, match="'voice_polish' must be one of: off, on"):
        sf_launcher.validate_options({**PROMPT, "voice_polish": "loud"})


def test_the_brief_validates_it_in_options_and_in_credits_for():
    import video_brief
    from tests.test_quote_api import qev
    for where in ("options", "credits_for"):
        r = video_brief.handler(qev(A, {"prompt": "A calm video about my morning by the sea", where: {"voice_polish": "maybe"}}), None)
        assert r["statusCode"] == 400 and "'voice_polish' must be one of: off, on" in json.loads(r["body"])["message"]


# ------------------------------------------------------------------------------------------ precedence and the recording rule
def test_polish_needs_a_video_and_a_route_that_keeps_the_recording():
    e, note = edit_fields.overlay({"spine": "recording"}, {"voice_polish": "on"}, True)
    assert e["polish"] is True and note is None
    assert edit_fields.overlay({"spine": "recording"}, {"voice_polish": "on"}, False) == ({"spine": "recording"}, edit_intent.NOTE_FIELDS_NO_RECORDING)   # no video attached: ignored, one plain line
    e, note = edit_fields.overlay({"spine": "story"}, {"voice_polish": "on"}, True)                                 # a video is there but the words make a story video: no voice of the person's to polish; nothing changes
    assert e["spine"] == "story" and "polish" not in e and note is None
    assert edit_fields.overlay(None, {"voice_polish": "on"}, True) == (None, None)                                   # the words alone never switch a recording-led video on
    for k in edit_intent.NOTES[-4:]:
        assert edit_intent.note_text(k, "en") and edit_intent.note_text(k, "es")
    assert "voice polish" in edit_intent.note_text(edit_intent.NOTE_FIELDS_NO_RECORDING, "en") and "mejora de voz" in edit_intent.note_text(edit_intent.NOTE_FIELDS_NO_RECORDING, "es")


def test_the_route_carries_polish_only_when_the_stage_knob_is_on_and_it_is_free():
    cfg = plans.clean_config({})
    e = {"spine": "recording", "polish": True}
    r = quote_api.edit_route(e, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert r["route"] == "recording" and r["polish"] is True and edit_intent.state_of(r)["polish"] is True
    assert edit_intent.route_of({"edit_route": edit_intent.state_of(r)})["polish"] is True
    assert "polish" not in edit_intent.route_of({"edit_route": {"route": "story"}}) and "polish" not in edit_intent.state_of(quote_api.edit_route({"spine": "recording"}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True))
    off = plans.clean_config({"voice_polish_enabled": False})
    assert "polish" not in quote_api.edit_route(e, facts(WHOLE), {}, off, fixed_s=None, understands=True)
    assert plans.KNOBS["voice_polish_enabled"][0] is True and plans.KNOBS["voice_polish_tighten_enabled"][0] is True   # R388: the knob is on by default; the per-video choice stays off
    assert quote_api.route_supplement(r) == 0 and quote_api.route_cutout(r) == 0 and quote_api.route_dub(r) == 0       # no line of the price


def test_the_price_token_binds_to_the_choice_and_no_choice_keeps_todays_fingerprint():
    cfg = plans.clean_config({"pricing_model": "v2", "credit_scale": 10})
    route = {"route": "recording", "polish": True}
    assert edit_fields.price_key({"voice_polish": "on"}, route) == "voice_polish=on" and edit_fields.price_key({"voice_polish": "on"}, {"route": "recording"}) == ""
    assert edit_fields.price_key({"voice_polish": "on"}, {"route": "story", "polish": True}) == ""
    plain = quote_api.price_of(2, None, None, cfg)
    on = quote_api.price_of(2, None, None, cfg, fields="voice_polish=on")
    assert on["credits"] == plain["credits"] and pricing.fingerprint(on) != pricing.fingerprint(plain)               # same price, another choice: the review is asked again
    assert pricing.fingerprint(quote_api.price_of(2, None, None, cfg, fields="")) == pricing.fingerprint(plain)


def test_price_samples_are_unchanged():
    cfg = plans.clean_config({"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12, "credits_4k_per_minute_long": 60})
    got = {"30s": quote_api.price_of(0.5, None, None, cfg)["credits"], "3min": quote_api.price_of(3, None, None, cfg)["credits"]}
    assert got["3min"] == quote_api.price_of(3, None, None, cfg, fields="voice_polish=on")["credits"]


def test_the_quote_and_create_make_it_free_and_never_send_the_field_to_the_engine(rec):
    rec.read(KEEP)
    edit_memo.put(A, WORDS, KEEP)                                                                                      # the question step kept this reading before the quote
    code, plain = quote(rec)
    code, on = quote(rec, voice_polish="on")
    assert code == 200 and on["credits"] == plain["credits"] and on["voice_polish"] == {"requested": True, "applied": True, "credits": 0}
    assert on["price_token"] != plain["price_token"] and "edit_cutout" not in on and "edit_dub" not in on and "edit_extra_scenes" not in on
    code, off = quote(rec, voice_polish="off")
    assert off["credits"] == plain["credits"] and "voice_polish" not in off
    code, bad = quote(rec, voice_polish="maybe")
    assert code == 400 and "'voice_polish' must be one of: off, on" in bad["message"]
    code, made = create(rec, voice_polish="on")
    assert code == 202, made
    st = sent(rec)
    assert "voice_polish" not in st and "voice_polish_tighten" not in st and st["edit_route"]["polish"] is True and st["edit_route"]["route"] == "recording"
    row = video_row(rec, st["video_id"])
    assert int(row["credits_charged"]) == 2                                                                           # as without it: one credit per started minute of the recording


def test_polish_with_no_recording_route_is_applied_to_nothing_and_charged_nothing(rec):
    rec.read(None)                                                                                                     # the words say nothing about keeping the recording
    edit_memo.put(A, WORDS, None)
    code, plain = quote(rec)
    code, on = quote(rec, voice_polish="on")
    assert on["credits"] == plain["credits"] and "edit_route" not in on
    code, made = create(rec, voice_polish="on")
    assert code == 202 and "voice_polish" not in sent(rec) and "polish" not in (sent(rec).get("edit_route") or {})


def test_create_without_a_video_ignores_it_with_the_one_plain_note(rec):
    rec.read(None)
    code, made = create(rec, library=(), voice_polish="on")
    assert code == 202 and made["note"] == edit_intent.note_text(edit_intent.NOTE_FIELDS_NO_RECORDING, "en")


def test_the_knob_off_accepts_the_field_and_ignores_it(rec):
    plans.set_config({"voice_polish_enabled": False})
    rec.read(KEEP)
    edit_memo.put(A, WORDS, KEEP)
    code, on = quote(rec, voice_polish="on")
    assert code == 200 and on["voice_polish"]["applied"] is False
    code, made = create(rec, voice_polish="on")
    assert code == 202 and "polish" not in sent(rec)["edit_route"]


# ------------------------------------------------------------------------------------------ slice 2: tighten
def test_tighten_is_the_existing_clean_cut_with_fillers_and_off_by_default():
    e, _ = edit_fields.overlay({"spine": "recording"}, {"voice_polish_tighten": "on"}, True)
    plans.set_config({"voice_polish_tighten_enabled": False})
    try:
        e, _ = edit_fields.overlay({"spine": "recording"}, {"voice_polish_tighten": "on"}, True)
        assert not (e or {}).get("trim")                                                                               # knob off: nothing changes
    finally:
        plans.set_config(None)
    e, _ = edit_fields.overlay({"spine": "recording"}, {}, True)
    assert not (e or {}).get("trim")                                                                                   # R388: per-video default stays off: no choice, no cut
    plans.set_config({"voice_polish_tighten_enabled": True})
    try:
        e, _ = edit_fields.overlay({"spine": "recording"}, {"voice_polish_tighten": "on"}, True)
        assert e["trim"] == {"mode": "clean", "fillers": True}
        e, _ = edit_fields.overlay({"spine": "recording", "trim": {"mode": "highlights", "target_s": 30}}, {"voice_polish_tighten": "on"}, True)
        assert e["trim"]["mode"] == "highlights" and "fillers" not in e["trim"]                                        # what the words asked for stays
        e, _ = edit_fields.overlay({"spine": "story"}, {"voice_polish_tighten": "on"}, True)
        assert not e.get("trim")
        cfg = plans.clean_config({})
        r = quote_api.edit_route({"spine": "recording", "trim": {"mode": "clean", "fillers": True}}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
        assert edit_fields.price_key({"voice_polish_tighten": "on"}, r) == "voice_polish_tighten=on" and r["length_s"] == WHOLE["source_s"]   # priced on the recording's length: a cut is never dearer
    finally:
        plans.set_config(None)


def test_the_cut_takes_the_fillers_and_caps_long_pauses_and_the_words_stay_where_they_are():
    from engine import recording_cut as rc
    words = [[0.5, 0.8, "So"], [1.0, 1.3, "eh"], [1.45, 1.8, "this"], [1.9, 2.4, "works"], [2.5, 2.8, "um"], [3.0, 3.5, "fine"], [5.5, 5.8, "and"], [5.9, 6.4, "done."]]   # a 2 s pause after "fine"
    got = rc.clean_keeps(words, 8.0, lang="en", fillers=True)
    kept = got["keep"]
    assert got["cuts"] >= 1 and got["removed_s"] > 1.0
    for w in words:
        if w[2] not in ("eh", "um"):
            assert any(a - 1e-6 <= w[0] and w[1] <= b + 1e-6 for a, b in kept), w                                   # a word is never cut
    gaps = [round(c - b, 2) for (a, b), (c, d) in zip(kept, kept[1:])]
    assert any(abs(b - 3.5) < 0.45 for a, b in kept) and any(abs(a - 5.3) < 0.15 for a, b in kept)                    # the 2 s pause is cut inside itself: 0.2 s of it stays on each side (a pause of 0.4 s)
    assert len(gaps) == len(kept) - 1
    es = rc.clean_keeps([[0.5, 0.9, "Hola"], [1.1, 1.5, "ehh"], [1.7, 2.3, "amigos."], [2.5, 3.5, "hoy"], [3.6, 4.6, "vamos"], [4.7, 5.7, "a"], [5.8, 7.0, "empezar."]], 8.0, lang="es", fillers=True)
    assert es["fillers"] == 1
    assert rc.FILLERS["en"] and rc.FILLERS["es"] and "este" not in rc.FILLERS["es"]                                     # "este" has a meaning: never a filler


# ------------------------------------------------------------------------------------------ capabilities
def test_capabilities_in_english_and_spanish():
    en, es = edit_fields.capabilities("en")["voice_polish"], edit_fields.capabilities("es")["voice_polish"]
    for c in (en, es):
        assert c["param"] == "voice_polish" and c["default"] == "off" and c["needs_recording"] is True and c["free"] is True and c["available"] is True and c["options"] == ["off", "on"]
        assert c["tighten"]["param"] == "voice_polish_tighten" and c["tighten"]["available"] is True and c["tighten"]["default"] == "off"
    assert en["title"] == "Polish my voice" and en["note"] == "Cleaner, even, broadcast-level sound"
    assert es["title"] == "Mejorar mi voz" and es["note"] and es["title"] != en["title"]
    assert i18n.t("cap.voice_polish.tighten_title", "es") != i18n.t("cap.voice_polish.tighten_title", "en")


def test_capabilities_endpoint_carries_it_and_the_knob_switches_it_off():
    import capabilities_api
    from tests.test_create_options import cap_event
    body = json.loads(capabilities_api.handler(cap_event(), None)["body"])
    assert body["voice_polish"]["available"] is True
    plans.set_config({"voice_polish_enabled": False})
    try:
        assert json.loads(capabilities_api.handler(cap_event(), None)["body"])["voice_polish"]["available"] is False
    finally:
        plans.set_config(None)


# ------------------------------------------------------------------------------------------ the sound
def _ff(*args):
    return subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *args], capture_output=True, text=True, check=True)


def _pcm(path, sr=44100):
    raw = subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def _db(x):
    return 20 * np.log10(max(float(x), 1e-9))


def noise_floor_db(path, win=0.1):
    """RMS (dB) of the quietest tenth of 100 ms windows: the room, as heard between the words."""
    x = _pcm(path)
    n = int(44100 * win)
    rms = np.sqrt([np.mean(x[i:i + n] ** 2) for i in range(0, len(x) - n, n)])
    return _db(np.percentile(rms, 10))


def speech_db(path, win=0.1):
    x = _pcm(path)
    n = int(44100 * win)
    rms = np.sqrt([np.mean(x[i:i + n] ** 2) for i in range(0, len(x) - n, n)])
    return _db(np.percentile(rms, 90))


@pytest.fixture(scope="module")
def noisy(tmp_path_factory):
    """A real speech recording (the Polly fixture of the repo) made to sound like a bad take: quiet (-30 dB), a 50 Hz hum, a pink room noise, a bass knock. Fixed seeds."""
    d = tmp_path_factory.mktemp("polish")
    out = str(d / "noisy.wav")
    _ff("-i", FIXTURE, "-f", "lavfi", "-i", "anoisesrc=d=9:c=pink:r=44100:a=0.012:seed=7", "-f", "lavfi", "-i", "sine=f=50:d=9:r=44100", "-filter_complex",
        "[0:a]aresample=44100,volume=-12dB[s];[1:a]aresample=44100[n];[2:a]volume=-22dB[h];[s][n][h]amix=inputs=3:duration=first:normalize=0,aformat=channel_layouts=stereo[o]", "-map", "[o]", "-c:a", "pcm_s16le", out)
    return out


def _dur(path):
    return media.ffprobe_duration(path)


def _tl(src_dur, spine=None, polish=True):
    spine = spine or [{"src": "R1", "src_start": 0.0, "src_end": src_dur, "out_start": 0.0, "out_end": src_dur}]
    out = spine[-1]["out_end"]
    return {"duration": out, "kind": "recording", "recording": {"sources": {"R1": {"has_audio": True}}, "spine": spine, **({"voice_polish": {"on": True}} if polish else {})}}


def test_the_chain_is_deterministic_and_keeps_the_length(noisy, tmp_path):
    d = _dur(noisy)
    a, b = str(tmp_path / "a.wav"), str(tmp_path / "b.wav")
    ia = vp.apply(noisy, a, d, FFMPEG)
    vp.apply(noisy, b, d, FFMPEG)
    assert ia["denoiser"] == "arnndn"
    assert hashlib.sha256(open(a, "rb").read()).hexdigest() == hashlib.sha256(open(b, "rb").read()).hexdigest()   # bit for bit
    assert _dur(a) == pytest.approx(d, abs=0.002)


def test_the_polish_lowers_the_noise_floor_and_removes_the_hum_and_keeps_the_speech(noisy, tmp_path):
    d = _dur(noisy)
    out = str(tmp_path / "p.wav")
    vp.apply(noisy, out, d, FFMPEG)
    before, after = noise_floor_db(noisy), noise_floor_db(out)
    assert after < before - 6.0, (before, after)                                                                       # the room is at least 6 dB quieter
    assert speech_db(out) > speech_db(noisy) - 8.0                                                                     # the voice is still there (the levelling after it sets the final loudness)
    hum_before, hum_after = _band(noisy, 50), _band(out, 50)
    assert hum_after < hum_before - 8.0, (hum_before, hum_after)


def _band(path, f):
    p = subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-i", path, "-af", f"bandpass=f={f}:width_type=h:w=20,volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    for line in p.stderr.splitlines():
        if "mean_volume" in line:
            return float(line.split("mean_volume:")[1].split("dB")[0])
    return -91.0


def test_the_fallback_denoiser_is_used_without_the_model_file(noisy, tmp_path):
    d = _dur(noisy)
    out = str(tmp_path / "f.wav")
    got = vp.apply(noisy, out, d, FFMPEG, model=str(tmp_path / "missing.rnnn"))
    assert got["denoiser"] == "afftdn" and noise_floor_db(out) < noise_floor_db(noisy) - 3.0


def test_the_model_is_bundled_small_and_documented():
    assert os.path.isfile(vp.MODEL_PATH) and os.path.getsize(vp.MODEL_PATH) < 1_000_000
    info = open(vp.MODEL_PATH.replace(".rnnn", ".info.txt")).read()
    assert "librivox" in info.lower() and "rnnoise_contributions" in info


def test_a_failing_polish_gives_the_unpolished_audio_and_a_reason(noisy, tmp_path, monkeypatch):
    d = _dur(noisy)
    got, info = vp.polish_or_none(noisy, str(tmp_path / "x.wav"), d, "/bin/false")
    assert got is None and info["voice_polish"] == "unavailable" and info["voice_polish_reason"] == vp.UNAVAILABLE_FAILED
    plain, polished_off = str(tmp_path / "plain.m4a"), str(tmp_path / "failed.m4a")
    tl = _tl(d)
    rr.make_audio(_tl(d, polish=False), plain, source_of=lambda s: noisy)

    def boom(*a, **k):
        raise vp.Unavailable(vp.UNAVAILABLE_FILTER, "no arnndn")
    monkeypatch.setattr(vp, "apply", boom)
    info = rr.make_audio(tl, polished_off, source_of=lambda s: noisy)
    assert info["voice_polish"] == "unavailable" and info["voice_polish_reason"] == vp.UNAVAILABLE_FILTER
    assert hashlib.sha256(open(plain, "rb").read()).hexdigest() == hashlib.sha256(open(polished_off, "rb").read()).hexdigest()   # exactly the unpolished video


def test_an_output_that_erased_the_voice_is_refused(noisy, tmp_path, monkeypatch):
    monkeypatch.setattr(vp, "_mean_volume", lambda ffmpeg, wav: -30.0 if wav == noisy else -91.0)
    with pytest.raises(vp.Unavailable) as e:
        vp.apply(noisy, str(tmp_path / "s.wav"), _dur(noisy), FFMPEG)
    assert e.value.reason == vp.UNAVAILABLE_SILENT


def test_the_audio_step_levels_a_polished_video_to_the_target_with_one_gain(noisy, tmp_path):
    d = _dur(noisy)
    out = str(tmp_path / "pol.m4a")
    info = pipeline.make_audio(_tl(d), [], out, recording_source=lambda s: noisy)
    assert info["voice_polish"] == "applied" and info["levelled"] == "linear"
    m = rr.measure_loudness(out, pipeline.TARGET_LUFS)
    assert m["input_i"] == pytest.approx(pipeline.TARGET_LUFS, abs=1.0) and m["input_tp"] <= media.LOUDNESS_TP + 0.2   # the polished voice is limited at 0.82: the finished true peak honours the -1.5 dBTP of the brief
    plain = str(tmp_path / "plain.m4a")
    pipeline.make_audio(_tl(d, polish=False), [], plain, recording_source=lambda s: noisy)
    assert noise_floor_db(out) < noise_floor_db(plain)                                                                  # at the same loudness the room is quieter


def test_no_level_step_where_two_chunks_meet(noisy, tmp_path):
    """The sound is ONE track made from the whole cut: a spine of two pieces has the same level either side of the join (within 1 dB)."""
    d = _dur(noisy)
    spine = [{"src": "R1", "src_start": 0.0, "src_end": 4.0, "out_start": 0.0, "out_end": 4.0}, {"src": "R1", "src_start": 4.0, "src_end": d, "out_start": 4.0, "out_end": d}]
    out = str(tmp_path / "join.m4a")
    pipeline.make_audio(_tl(d, spine), [], out, recording_source=lambda s: noisy)
    x = _pcm(out)
    whole = str(tmp_path / "whole.m4a")
    pipeline.make_audio(_tl(d), [], whole, recording_source=lambda s: noisy)
    y = _pcm(whole)
    n = min(len(x), len(y))
    assert abs(_db(np.sqrt(np.mean(x[:n] ** 2))) - _db(np.sqrt(np.mean(y[:n] ** 2)))) < 0.5                            # one cut, one gain: the same level as the uncut video
    lo, hi = x[int(2.0 * 44100):int(4.0 * 44100)], x[int(4.0 * 44100):int(6.0 * 44100)]
    ref_lo, ref_hi = y[int(2.0 * 44100):int(4.0 * 44100)], y[int(4.0 * 44100):int(6.0 * 44100)]
    assert abs((_db(np.sqrt(np.mean(lo ** 2))) - _db(np.sqrt(np.mean(hi ** 2)))) - (_db(np.sqrt(np.mean(ref_lo ** 2))) - _db(np.sqrt(np.mean(ref_hi ** 2))))) < 0.5   # the level step across the join is exactly the source's own


def test_music_and_the_levels_of_the_mix_are_not_touched_by_the_polish_step(noisy, tmp_path):
    """The polish runs before the mix: with a bed present the mix still lands on the target (the existing rule), and the polish info is reported."""
    d = _dur(noisy)
    bed = str(tmp_path / "bed.wav")
    _ff("-f", "lavfi", "-i", f"sine=f=220:d={d}:r=44100", "-ac", "2", "-c:a", "pcm_s16le", bed)
    out = str(tmp_path / "mix.m4a")
    tl = _tl(d)
    tl["recording"]["music"] = {"track": "x", "level_db": -22, "duck_db": 8}
    info = pipeline.make_audio(tl, [], out, recording_source=lambda s: noisy, music_path=bed)
    assert info["voice_polish"] == "applied" and info.get("music") == "mixed"
    assert rr.measure_loudness(out, pipeline.TARGET_LUFS)["input_i"] == pytest.approx(pipeline.TARGET_LUFS, abs=1.0)


def test_a_plan_layer_for_the_polish_changes_no_picture_chunk():
    from tests.test_recording_render_r314 import _plan, _tl as build
    plain = build(_plan())
    plan = _plan()
    plan["layers"]["voice_polish"] = {"on": True}
    tl = build(plan)
    assert [s["props"] for s in tl["scenes"]] == [s["props"] for s in plain["scenes"]] and rr.chunk_plan(tl) == rr.chunk_plan(plain)   # sound only: the cached picture chunks stay valid


# ------------------------------------------------------------------------------------------ the Plan, Timeline and Audio steps together (moto, a synthetic source)
from tests.test_recording_integrated_r314 import MID, SECONDS, USER, engine, recording_json, source   # noqa: E402,F401  (fixtures)


@pytest.mark.parametrize("polish", [True, False])
def test_the_plan_timeline_and_audio_steps_carry_the_polish_and_the_video_row_says_what_happened(engine, source, polish):
    import types
    from engine import awsio
    from engine.handlers import audio_handler, finalize_handler, plan_handler, timeline_handler
    key = "generation/v2/vid-pol/assets/recording.json"
    rec_doc = recording_json()
    awsio.put_json(key, rec_doc)
    engine.Table("Videos").put_item(Item={"video_id": "vid-pol", "user_id": USER, "status": "STARTED_PROCESSING", "credits_charged": 1})
    route = {"route": "recording", "source_id": MID, "captions": "en", **({"polish": True} if polish else {})}
    ev = {"user_id": USER, "video_id": "vid-pol", "prompt": "Keep my recording", "usage_day": "2026-12-01", "target_minutes": round(SECONDS / 60, 4), "locale": "en", "resolution": "720p", "edit_route": route,
          "recording": {"key": key, "words": len(rec_doc["words"]), "has_speech": True}}
    out = plan_handler.handler(ev, None)
    plan = awsio.get_json(out["plan_key"])
    assert (plan["layers"].get("voice_polish") == {"on": True}) is polish
    res = timeline_handler.handler({**out, "beats": []}, None)
    tl = awsio.get_json(res["timeline_key"])
    assert (tl["recording"].get("voice_polish") == {"on": True}) is polish
    ctx = types.SimpleNamespace(memory_limit_in_mb=4096, aws_request_id="r", get_remaining_time_in_millis=lambda: 500000)
    audio = audio_handler.handler({"video_id": res["video_id"], "timeline_key": res["timeline_key"], "rev": res["rev"], "mode": res["mode"]}, ctx)
    assert audio["key"].endswith("mix_r1_final.m4a")
    assert (audio.get("voice_polish") == "applied") is polish and ("voice_polish" in audio) is polish
    finalize_handler._polish_row("vid-pol", {"render": {"audio": audio}})
    row = engine.Table("Videos").get_item(Key={"video_id": "vid-pol"})["Item"]
    assert (row.get("voice_polish") == "applied") is polish


# ------------------------------------------------------------------------------------------ R388: tighten as a toggle
def test_r388_tighten_capability_follows_the_knob_and_the_choice_binds_the_price_token():
    assert edit_fields.capabilities("en")["voice_polish"]["tighten"]["available"] is True                              # knob default on
    plans.set_config({"voice_polish_tighten_enabled": False})
    try:
        assert edit_fields.capabilities("en")["voice_polish"]["tighten"]["available"] is False
        assert edit_fields.capabilities("es")["voice_polish"]["available"] is True                                     # polish itself untouched
    finally:
        plans.set_config(None)
    cfg = plans.clean_config({})
    r = quote_api.edit_route({"spine": "recording", "trim": {"mode": "clean", "fillers": True}}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert edit_fields.price_key({"voice_polish_tighten": "on"}, r) == "voice_polish_tighten=on"
    assert edit_fields.price_key({}, r) != edit_fields.price_key({"voice_polish_tighten": "on"}, r)                  # a changed choice at the same price is asked again
    r2 = quote_api.edit_route({"spine": "story"}, facts(WHOLE), {}, cfg, fixed_s=None, understands=True)
    assert "voice_polish_tighten" not in (edit_fields.price_key({"voice_polish_tighten": "on"}, r2) or "")           # not made (story video): not bound
