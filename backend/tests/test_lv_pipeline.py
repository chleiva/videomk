"""Long-video slice 1: the stages in order on a synthetic video, with the fake speech-to-text and RECORDED model outputs (no AWS), the cap, resume, replay, and the CLI."""
import json
import os
import subprocess
import sys

import pytest

from lv import pipeline, stt
from lv.ledger import Ledger
from tests import lv_helpers as H
from tests.test_lv_ledger_passes import FIX, Recorded, reply

SEGMENTS = [{"start": 0.5, "end": 5.5, "speaker": "S1", "text": "Welcome to the show."}, {"start": 6.2, "end": 10.7, "speaker": "S1", "text": "Today we talk about bees."},
            {"start": 11.4, "end": 17.4, "speaker": "S2", "text": "Thanks. Bees make honey."}, {"start": 22.3, "end": 27.4, "speaker": "S2", "text": "And they dance."}]
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")


class Seq:
    """The recorded replies in call order: the timeline, then the selection."""

    def __init__(self):
        self.replies = [reply("timeline_reply.json"), reply("selection_reply.json")]
        self.calls = []

    def __call__(self, system, user, **kw):
        self.calls.append((user, kw))
        return self.replies[len(self.calls) - 1], {"model": "global.anthropic.claude-sonnet-5-5", "tokens_in": 6000, "tokens_out": 500, "cost_usd": 0.017, "stop_reason": "end_turn"}


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_pipe")
    return {"audio": H.concat_video(str(d / "a.mp4"), audio=True), "silent": H.concat_video(str(d / "s.mp4")), "dir": d}


def test_end_to_end_with_fakes(video, tmp_path):
    fake, llm = stt.FakeStt(segments=SEGMENTS), Seq()
    led = Ledger(cap_usd=0.4)
    res = pipeline.run(video["audio"], str(tmp_path), "a 20 second summary", 20, stt=fake, llm_call=llm, ledger=led, log=lambda m: None)
    assert res["ok"] and len(fake.calls) == 1 and len(llm.calls) == 2
    for f in ("facts.json", "scenes.json", "transcript.json", "timeline.json", "selection.json", "cut_list.json", "final.mp4", "final_check.json", "ledger.json", "run.json"):
        assert os.path.exists(tmp_path / f), f
    assert os.path.exists(tmp_path / "mosaics" / "w0_m1.jpg")
    scenes = json.load(open(tmp_path / "scenes.json"))
    assert [round(c["t"]) for c in scenes["cuts"]] == [6, 11, 18, 22]
    sel = json.load(open(tmp_path / "selection.json"))
    assert sel["total_s"] <= 20 * 1.15 and all(s["end_s"] - s["start_s"] >= 2 for s in sel["segments"]) and len(sel["segments"]) >= 2
    assert res["final"]["ok"] and abs(res["final"]["duration_s"] - res["selection"]["total_s"]) < 1.0   # the padded cut is a little longer than the segments (pads of 0.15 s)
    L = json.load(open(tmp_path / "ledger.json"))
    assert L["transcribe_minutes"] == 0.467 and L["bedrock_images"] == 1 and L["bedrock_tokens_in"] == 12000 and L["total_usd"] == pytest.approx(0.0028 + 0.034, abs=0.01)
    assert "timeline_call" in L["wall_seconds_by_stage"] and "scenes" in L["wall_seconds_by_stage"]
    assert "[0] S1: Welcome to the show." in llm.calls[0][0] and "Scene cuts (seconds): 0-6, 6-11, 11-18, 18-22, 22-28" in llm.calls[0][0]


def test_the_cap_stops_the_run_before_the_next_paid_step(video, tmp_path):
    fake, llm = stt.FakeStt(segments=SEGMENTS), Seq()
    res = pipeline.run(video["audio"], str(tmp_path), "", None, stt=fake, llm_call=llm, ledger=Ledger(cap_usd=0.0005), do_render=False, log=lambda m: None)
    assert res["ok"] is False and res["aborted"] == "cost_cap" and fake.calls == [] and llm.calls == []
    assert os.path.exists(tmp_path / "scenes.json") and os.path.exists(tmp_path / "ledger.json")   # the free work is kept
    # a cap that allows speech to text but not the first model call stops there; the transcript is kept
    fake2, llm2 = stt.FakeStt(segments=SEGMENTS), Seq()
    res2 = pipeline.run(video["audio"], str(tmp_path / "b"), "", None, stt=fake2, llm_call=llm2, ledger=Ledger(cap_usd=0.012), do_render=False, log=lambda m: None)
    assert res2["aborted"] == "cost_cap" and len(fake2.calls) == 1 and llm2.calls == [] and os.path.exists(tmp_path / "b" / "transcript.json")


def test_a_rerun_in_the_same_directory_pays_nothing_again(video, tmp_path):
    pipeline.run(video["audio"], str(tmp_path), "x", 20, stt=stt.FakeStt(segments=SEGMENTS), llm_call=Seq(), ledger=Ledger(), do_render=False, log=lambda m: None)
    fake, llm = stt.FakeStt(segments=SEGMENTS), Seq()
    led = Ledger()
    res = pipeline.run(video["audio"], str(tmp_path), "x", 20, stt=fake, llm_call=llm, ledger=led, do_render=False, log=lambda m: None)
    assert res["ok"] and fake.calls == [] and llm.calls == [] and led.summary()["by_kind"].get("bedrock", 0) == 0 and led.summary()["by_kind"].get("transcribe", 0) == 0


def test_recorded_model_outputs_replay_without_a_model(video, tmp_path):
    first = tmp_path / "live"
    pipeline.run(video["audio"], str(first), "x", 20, stt=stt.FakeStt(segments=SEGMENTS), llm_call=pipeline.recording_llm(Seq(), str(first)), ledger=Ledger(), do_render=False, log=lambda m: None)
    assert len(os.listdir(first / "llm")) == 2
    rec = json.load(open(first / "llm" / "00.json"))
    assert rec["images"] == 1 and "Transcript:" in rec["user"] and rec["text"]
    second = tmp_path / "replay"
    os.makedirs(second)
    os.link(first / "transcript.json", second / "transcript.json")
    res = pipeline.run(video["audio"], str(second), "x", 20, stt=None, llm_call=pipeline.replay_llm(str(first)), ledger=Ledger(), do_render=False, log=lambda m: None)
    assert res["ok"] and json.load(open(second / "selection.json"))["segments"] == json.load(open(first / "selection.json"))["segments"]


def test_a_video_without_audio_skips_speech_to_text(video, tmp_path):
    fake, llm = stt.FakeStt(segments=SEGMENTS), Seq()
    res = pipeline.run(video["silent"], str(tmp_path), "", None, stt=fake, llm_call=llm, ledger=Ledger(), log=lambda m: None)
    assert res["ok"] and fake.calls == [] and "(no speech)" in llm.calls[0][0] and res["final"]["has_audio"] is False
    assert res["ledger"]["transcribe_minutes"] == 0


def test_a_failed_speech_to_text_degrades_to_pictures_only(video, tmp_path):
    class Broken:
        def transcribe(self, *a, **k):
            raise stt.SttError("FAILED: bad audio")
    llm = Seq()
    res = pipeline.run(video["audio"], str(tmp_path), "", None, stt=Broken(), llm_call=llm, ledger=Ledger(), do_render=False, log=lambda m: None)
    assert res["ok"] and json.load(open(tmp_path / "timeline.json"))["degraded"] is True


def test_estimate_is_in_line_with_the_design_numbers():
    e = pipeline.estimate({"duration_s": 300.0, "has_audio": True})
    assert e["transcribe_usd"] == pytest.approx(5 * stt.LV_TRANSCRIBE_USD_PER_MIN) and e["transcribe_usd"] < e["total_usd"] < 0.40 and e["windows"] == 1 and e["mosaics_max"] == 2


def test_cli_estimate_and_offline(video, tmp_path):
    exe = os.path.join(ROOT, "scripts", "lv_summarize.py")
    py = sys.executable
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    out = subprocess.run([py, exe, video["audio"], "--out", str(tmp_path), "--estimate"], capture_output=True, text=True, env=env, timeout=60)
    assert out.returncode == 0 and json.loads(out.stdout)["estimate"]["windows"] == 1
    out = subprocess.run([py, exe, video["audio"], "--out", str(tmp_path / "off"), "--offline"], capture_output=True, text=True, env=env, timeout=120)
    assert out.returncode == 0 and "5 scenes" in out.stdout and os.path.exists(tmp_path / "off" / "mosaics" / "m1.jpg")
