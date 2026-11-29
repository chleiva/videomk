"""Long-video slice 2: the pipeline with the new parts (split entries, transcript in the selection prompt, language plan, chunked speech to text, chunk store). Fakes and recorded replies only."""
import json
import os

import pytest

from lv import pipeline, stt
from lv.ledger import Ledger
from tests import lv_helpers as H
from tests.test_lv_pipeline import SEGMENTS, Seq


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    d = tmp_path_factory.mktemp("lv_pipe2")
    return H.concat_video(str(d / "a.mp4"), audio=True)


def test_timeline_is_split_and_the_selection_prompt_carries_the_transcript(video, tmp_path):
    fake, llm = stt.FakeStt(segments=SEGMENTS), Seq()
    res = pipeline.run(video, str(tmp_path), "a 20 second summary", 20, stt=fake, llm_call=llm, ledger=Ledger(cap_usd=1.0), do_render=False, max_entry_s=4.0, log=lambda m: None)
    assert res["ok"]
    tl = json.load(open(tmp_path / "timeline.json"))
    assert tl["schema"] == "vmk.timeline.slice2" and tl["max_entry_s"] == 4.0 and tl["model_entries"] < len(tl["entries"])
    assert all(e["end_s"] - e["start_s"] <= 4.0 + 1e-6 for e in tl["entries"]) and tl["entries"][0]["start_s"] == 0
    sel_user = llm.calls[1][0]
    assert "Transcript by scene (seconds):" in sel_user and "S1 [0.5-5.5]: Welcome to the show." in sel_user and "Timeline:" in sel_user
    assert "[e1" in sel_user and "(1/" not in sel_user and "cut points" in sel_user      # slice 5a: the parts of a split entry share one text, so the prompt shows ONE line with the cut points; timeline.json keeps the parts


def test_default_limit_is_45_seconds(video, tmp_path):
    res = pipeline.run(video, str(tmp_path), "", 20, stt=stt.FakeStt(segments=SEGMENTS), llm_call=Seq(), ledger=Ledger(cap_usd=1.0), do_render=False, log=lambda m: None)
    assert res["ok"] and json.load(open(tmp_path / "timeline.json"))["max_entry_s"] == 45.0


def test_the_language_plan_reaches_the_speech_to_text(video, tmp_path):
    fake = stt.FakeStt(segments=SEGMENTS)
    pipeline.run(video, str(tmp_path / "a"), "", 20, stt=fake, llm_call=Seq(), ledger=Ledger(cap_usd=1.0), do_render=False, log=lambda m: None)
    assert fake.calls[0]["plan"]["mode"] == "identify" and fake.calls[0]["language"] is None             # nothing known: slice 1 behaviour
    fake = stt.FakeStt(segments=SEGMENTS)
    pipeline.run(video, str(tmp_path / "b"), "", 20, stt=fake, llm_call=Seq(), ledger=Ledger(cap_usd=1.0), do_render=False, app_language="es", log=lambda m: None)
    assert fake.calls[0]["plan"]["mode"] == "fixed" and fake.calls[0]["plan"]["language_code"] == "es-US"
    fake = stt.FakeStt(segments=SEGMENTS)
    pipeline.run(video, str(tmp_path / "c"), "", 20, stt=fake, llm_call=Seq(), ledger=Ledger(cap_usd=1.0), do_render=False, app_language="es", mixed_languages=True, log=lambda m: None)
    assert fake.calls[0]["plan"]["mode"] == "multi" and fake.calls[0]["plan"]["options"] == ["es-US", "en-US"]
    fake = stt.FakeStt(segments=SEGMENTS)
    pipeline.run(video, str(tmp_path / "d"), "", 20, stt=fake, llm_call=Seq(), ledger=Ledger(cap_usd=1.0), do_render=False, language="de", app_language="es", log=lambda m: None)
    assert fake.calls[0]["plan"]["language_code"] == "de-DE"


def test_chunked_speech_to_text_in_the_pipeline_with_a_per_chunk_cache(video, tmp_path):
    fake, led = stt.FakeStt(segments=SEGMENTS), Ledger(cap_usd=1.0)
    res = pipeline.run(video, str(tmp_path), "", 20, stt=fake, llm_call=Seq(), ledger=led, do_render=False, stt_chunked=True, app_language="en", log=lambda m: None)
    assert res["ok"] and len(fake.calls) == 1 and not os.path.exists(tmp_path / "audio.flac")        # no whole-file audio in chunked mode
    tr = json.load(open(tmp_path / "transcript.json"))
    assert tr["speakers_scope"] == "chunk" and all(s["chunk"] == 0 for s in tr["segments"]) and tr["segments"][0]["text"] == "Welcome to the show."
    assert fake.calls[0]["plan"]["language_code"] == "en-US" and os.path.isdir(tmp_path / "stt_work") and os.listdir(tmp_path / "stt_work") == []
    L = json.load(open(tmp_path / "ledger.json"))
    assert L["by_kind"]["transcribe"] == pytest.approx(stt.estimate_cost(28.0), abs=1e-4)


def test_the_scene_chunks_are_stored_under_the_run(video, tmp_path):
    pipeline.run(video, str(tmp_path), "", 20, stt=stt.FakeStt(segments=SEGMENTS), llm_call=Seq(), ledger=Ledger(cap_usd=1.0), do_render=False, log=lambda m: None)
    assert any(f.endswith(".json") for f in os.listdir(tmp_path / "chunks")) and json.load(open(tmp_path / "scenes.json"))["chunks"]["computed"] == [0]
