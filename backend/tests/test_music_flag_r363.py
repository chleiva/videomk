"""R363: the typed request field `music` (auto | off), its capabilities answer and its honouring in the plan step, the timeline, the editor and the recording-led route.
Deterministic: no model, no AWS spend (moto), no network. docs/MUSIC_FLAG_R363.md. Needs numpy for the real-timeline test: /tmp/vmk-w/v311/bin/python."""
import os
import subprocess
import tempfile

import numpy as np
import pytest

from common import i18n, music_choice, plans, pricing
from engine import audio, edits, first_gate as g, media, pipeline, timeline
from engine import awsio
from engine.handlers import plan_handler
from tests.test_engine_e2e import env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)


# ---------------------------------------------------------------------------------------------- the typed field
def test_music_parse_auto_is_nothing_and_off_is_stored():
    assert music_choice.parse({}) == {} and music_choice.parse({"music": None}) == {} and music_choice.parse({"music": "auto"}) == {}
    assert music_choice.parse({"music": "off"}) == {"music": "off"}


@pytest.mark.parametrize("bad", ["on", "OFF", "", True, False, 0, ["off"], {"music": "off"}])
def test_music_parse_rejects_anything_else_with_the_allowed_values(bad):
    with pytest.raises(music_choice.Invalid, match="auto, off"):
        music_choice.parse({"music": bad})


def test_the_launcher_validates_music_and_stores_only_off():
    import sf_launcher
    assert "music" not in sf_launcher.validate_options({"prompt": "How do rainbows form in the sky?", "music": "auto"})
    assert sf_launcher.validate_options({"prompt": "How do rainbows form in the sky?", "music": "off"})["music"] == "off"
    with pytest.raises(sf_launcher.BadRequest, match="'music' must be one of: auto, off"):
        sf_launcher.validate_options({"prompt": "How do rainbows form in the sky?", "music": "loud"})


def test_a_draft_keeps_the_music_choice():
    import video_retry
    assert "music" in video_retry.DRAFT_OPTIONS


# ---------------------------------------------------------------------------------------------- capabilities
def test_capabilities_music_and_voice_in_english_and_spanish():
    en, es = music_choice.capabilities("en"), music_choice.capabilities("es")
    for caps, title in ((en, "Music"), (es, "Música")):
        m = caps["music"]
        assert m["param"] == "music" and m["default"] == "auto" and m["title"] == title
        assert [o["id"] for o in m["options"]] == ["auto", "off"] and all(o["label"] and o["note"] for o in m["options"])
        assert caps["voice"]["chosen_for_you"] is True and caps["voice"]["options"] == [] and caps["voice"]["title"] and caps["voice"]["note"]
    assert en["music"]["options"][1]["label"] == "Off" and es["music"]["options"][1]["label"] == "Sin música"
    assert es["voice"]["title"] == "Voz" and en["voice"]["title"] == "Voice"
    assert i18n.t("cap.music.off", "es") != i18n.t("cap.music.off", "en")


def test_capabilities_endpoint_carries_music_and_voice():
    import json
    import capabilities_api
    from tests.test_create_options import cap_event
    body = json.loads(capabilities_api.handler(cap_event(), None)["body"])
    assert body["music"]["default"] == "auto" and [o["id"] for o in body["music"]["options"]] == ["auto", "off"]
    assert body["voice"] == {**body["voice"], "chosen_for_you": True, "options": []}


# ---------------------------------------------------------------------------------------------- the plan step
def _plan_of(aws, state):
    return awsio.get_json(state["plan_key"])


def test_the_plan_step_with_music_off_asks_for_no_catalogue_and_keeps_no_music(env, monkeypatch):
    seen = {"n": 0}
    track = {"id": "calm-one", "title": "Calm", "description": "", "energy": 1, "seconds": 120}

    def catalogue(*a, **k):
        seen["n"] += 1
        return [track]
    monkeypatch.setattr(plan_handler.library, "load_catalog", catalogue)
    off = plan_handler.handler({**start_video(env, "m-off"), "music": "off"}, None)
    p = _plan_of(env, off)
    assert seen["n"] == 0 and p.get("music_mode") == "off" and "music" not in p                    # no catalogue read, so no music call and no track
    auto = plan_handler.handler(start_video(env, "m-auto"), None)
    q = _plan_of(env, auto)
    assert seen["n"] >= 1 and "music_mode" not in q                                                # auto: exactly today's path


def test_the_timeline_of_a_plan_with_music_off_has_no_music_even_if_a_track_is_in_the_plan():
    plan = {"music_mode": "off", "music": {"track": "calm-one"}, "beats": [{"id": "b0", "narration": "x", "scene": {"type": "clip", "props": {}}}]}
    tl = timeline.build_timeline(plan, [{"duration": 3.0}], video_id="v")
    assert tl["music"] is None
    on = timeline.build_timeline({k: v for k, v in plan.items() if k != "music_mode"}, [{"duration": 3.0}], video_id="v")
    assert on["music"] and on["music"]["segments"][0]["track"] == "calm-one"                        # auto is unchanged


def test_picking_a_track_in_the_editor_turns_the_bed_back_on():
    plan = {"music_mode": "off", "beats": [{"id": "b0", "narration": "x", "scene": {"type": "clip", "props": {}}}]}
    new, _ = edits.apply_ops(plan, [{"op": "set_music", "music": {"track": "calm-one"}}])
    assert "music_mode" not in new and new["music"]["track"] == "calm-one"


# ---------------------------------------------------------------------------------------------- the recording-led path
def test_music_off_refuses_the_bed_of_a_recording_even_when_the_director_would_add_one():
    import sf_launcher
    from common import edit_intent
    e = {"spine": "recording", "voice": "own", "music": None}
    # the launcher folds the typed field into the typed edit intent: edit.music False is a refusal (a constraint) for the edit director
    folded = {**e, "music": False}
    assert edit_intent.clean(folded)["music"] is False
    assert edit_intent.director_of(edit_intent.clean(folded), {"director": True}, 1) is None       # no wish to add music: no director block for it
    src = open(sf_launcher.__file__).read()
    assert 'music_choice.is_off(options.get("music"))' in src and '"music": False' in src


# ---------------------------------------------------------------------------------------------- the first gate on the real timeline
def test_a_music_less_video_passes_the_first_gate_on_the_real_timeline():
    plan = {"music_mode": "off", "music": {"track": "calm-one"}, "beats": [{"id": f"b{i}", "narration": "x", "scene": {"type": "clip", "props": {}}} for i in range(4)]}
    durs = (6.8, 6.5, 5.6, 3.4)
    tl = timeline.build_timeline(plan, [{"duration": d} for d in durs], video_id="v", fit_seconds=30)
    assert tl["music"] is None
    rng = np.random.default_rng(1)
    beats = [(0.2 * np.sin(2 * np.pi * 180 * np.arange(int(d * audio.SR)) / audio.SR) + 0.01 * rng.standard_normal(int(d * audio.SR))).astype(np.float32) for d in durs]
    loaded = []
    with tempfile.TemporaryDirectory() as tmp:
        out, padded = os.path.join(tmp, "mix.m4a"), os.path.join(tmp, "padded.m4a")
        pipeline.make_audio(tl, beats, out, track_loader=lambda t: loaded.append(t))
        assert loaded == []                                                                        # no recording is even asked for
        full = tl["duration"] + 2.4
        subprocess.run([media.ffmpeg_bin(), "-y", "-loglevel", "error", "-i", out, "-af", "apad=pad_dur=2.4", "-t", f"{full:.3f}", padded], check=True)
        checks = {c["name"]: c for c in g.post_checks(padded, duration=full, target_seconds=30, tl=tl, black=lambda p: [], motion=lambda p: 1.0)}
    assert checks["audio_silence"]["ok"], checks["audio_silence"]["detail"]


# ---------------------------------------------------------------------------------------------- pricing (owner rule R358): music off is free, nothing moves
LIVE = {"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12, "credits_4k_per_minute_long": 60}


def test_music_off_changes_no_price_and_the_price_samples_are_unchanged():
    cfg = plans.clean_config(LIVE)
    got = [pricing.price(0.5, cfg=cfg)["credits"], pricing.price(3, cfg=cfg)["credits"], pricing.price(5, cfg=cfg)["credits"],
           pricing.price(1, cfg=cfg, source_seconds=[64])["credits"], pricing.price(1, cfg=cfg, multiplier=6.0)["credits"]]
    assert got == [10, 30, 54, 13, 60]                                                              # 30 s plain, 3 min, 5 min, 1 min from a 64 s recording, 4K 1 min
    from common import price_floor
    cfg_f = {"price_floor": "on"}
    for opts in ({}, {"music": "off"}, {"look": "whiteboard"}, {"look": "whiteboard", "music": "off"}):
        base = {k: v for k, v in opts.items() if k != "music"}
        assert price_floor.class_for_request("x", opts, cfg_f) == price_floor.class_for_request("x", base, cfg_f)   # the price class ignores the music
