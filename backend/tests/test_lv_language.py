"""Long-video slice 2: the language of the speech to text (plan, Transcribe arguments, multi-language output, per-chunk jobs with a cache). Fakes and stub clients only: no AWS call."""
import json
import os

import pytest

from lv import chunks as C, stt, stt_chunks


# ---- plan: a pure choice
def test_normalize():
    assert stt.normalize_language("es") == "es-US" and stt.normalize_language("ES_es") == "es-ES" and stt.normalize_language("pt-br") == "pt-BR" and stt.normalize_language("en") == "en-US"
    assert stt.normalize_language("es-MX") == "es-US"         # not a Transcribe code: by its language part
    assert stt.normalize_language("xx") is None and stt.normalize_language("") is None and stt.normalize_language(None) is None


def test_the_language_of_the_request_wins_then_a_detected_one_then_the_app_language():
    assert stt.language_plan("es", "en", "fr")["language_code"] == "es-US" and stt.language_plan("es", "en", "fr")["source"] == "request"
    p = stt.language_plan(None, "en", "es")
    assert p["mode"] == "fixed" and p["language_code"] == "es-US" and p["source"] == "detected"
    p = stt.language_plan(None, "de-DE")
    assert p == {"mode": "fixed", "language_code": "de-DE", "options": [], "source": "app", "notes": []}
    assert stt.language_plan(None, "xx", "yy")["mode"] == "identify" and len(stt.language_plan(None, "xx")["notes"]) == 1


def test_unknown_language_identifies_one_language_optionally_among_given_ones():
    assert stt.language_plan() == {"mode": "identify", "language_code": None, "options": [], "source": "none", "notes": []}
    assert stt.language_plan(extra_options=["en", "es"])["options"] == ["en-US", "es-US"]
    assert stt.language_plan(extra_options=["en"])["options"] == []          # Transcribe needs two options or none


def test_mixed_languages_use_multi_language_identification_with_at_least_two_supported_options():
    p = stt.language_plan(None, "es", mixed=True)
    assert p["mode"] == "multi" and p["options"] == ["es-US", "en-US"]
    p = stt.language_plan("es", mixed=True, extra_options=["en-GB", "fr"])
    assert p["mode"] == "multi" and p["options"] == ["es-US", "en-GB", "fr-FR"]
    p = stt.language_plan(None, "pl", mixed=True)                           # Polish is not in the multi-language list: dropped; the rest (en-US only) is not enough, so a fixed language is used
    assert p["mode"] == "fixed" and p["language_code"] == "pl-PL" and any("not supported" in n for n in p["notes"])
    p = stt.language_plan(None, "en", mixed=True)
    assert p["options"] == ["en-US", "es-US"]


def test_start_job_arguments():
    assert stt.language_args(stt.language_plan("es")) == {"LanguageCode": "es-US"}
    assert stt.language_args(stt.language_plan(None, "es", mixed=True)) == {"IdentifyMultipleLanguages": True, "LanguageOptions": ["es-US", "en-US"]}
    assert stt.language_args(stt.language_plan()) == {"IdentifyLanguage": True}
    assert stt.language_args(stt.language_plan(extra_options=["en", "fr"])) == {"IdentifyLanguage": True, "LanguageOptions": ["en-US", "fr-FR"]}


class _Tc:
    def __init__(self, doc_):
        self.started, self.doc = None, doc_

    def start_transcription_job(self, **kw):
        self.started = kw

    def get_transcription_job(self, TranscriptionJobName):
        return {"TranscriptionJob": {"TranscriptionJobStatus": "COMPLETED"}}

    def delete_transcription_job(self, **kw):
        pass


class _S3:
    def __init__(self, doc_):
        self.doc = doc_

    def upload_file(self, *a, **k):
        pass

    def get_object(self, **kw):
        import io
        return {"Body": io.BytesIO(json.dumps(self.doc).encode())}

    def delete_object(self, **kw):
        pass


def _multi_doc():
    items = []
    for i, (w, lang) in enumerate([("Hello", "en-US"), ("everyone", "en-US"), ("hola", "es-US"), ("a", "es-US"), ("todos", "es-US")]):
        items.append({"start_time": f"{i * 0.5:.2f}", "end_time": f"{i * 0.5 + 0.4:.2f}", "type": "pronunciation", "language_code": lang, "alternatives": [{"content": w}]})
    return {"results": {"items": items, "language_codes": [{"language_code": "en-US", "duration_in_seconds": 1.0}, {"language_code": "es-US", "duration_in_seconds": 1.5}]}}


def test_the_adapter_sends_the_plan_and_the_parser_reads_multi_language_output(tmp_path):
    audio = tmp_path / "a.flac"
    audio.write_bytes(b"x")
    d = _multi_doc()
    tc = _Tc(d)
    a = stt.TranscribeBatch(bucket="b", transcribe_client=tc, s3_client=_S3(d), poll_s=0.0)
    out = a.transcribe(str(audio), plan=stt.language_plan(None, "es", mixed=True), speakers=True, duration_s=60.0)
    k = tc.started
    assert k["IdentifyMultipleLanguages"] is True and k["LanguageOptions"] == ["es-US", "en-US"] and "LanguageCode" not in k and "IdentifyLanguage" not in k and k["Settings"]["ShowSpeakerLabels"] is True
    assert out["languages"] == [{"code": "en-US", "seconds": 1.0}, {"code": "es-US", "seconds": 1.5}] and out["language"] == "es-US"
    assert [(s["language"], s["text"]) for s in out["segments"]] == [("en-US", "Hello everyone"), ("es-US", "hola a todos")]       # a change of language starts a new segment


def test_the_adapter_keeps_the_old_arguments_without_a_plan(tmp_path):
    audio = tmp_path / "a.flac"
    audio.write_bytes(b"x")
    tc = _Tc(_multi_doc())
    stt.TranscribeBatch(bucket="b", transcribe_client=tc, s3_client=_S3(_multi_doc()), poll_s=0.0, language_options=["en-US"]).transcribe(str(audio))
    assert tc.started["IdentifyLanguage"] is True and "LanguageOptions" not in tc.started       # one option is not allowed by the service: none is sent
    tc2 = _Tc(_multi_doc())
    stt.TranscribeBatch(bucket="b", transcribe_client=tc2, s3_client=_S3(_multi_doc()), poll_s=0.0).transcribe(str(audio), language="es-US")
    assert tc2.started["LanguageCode"] == "es-US"


# ---- per chunk
class ChunkStt:
    """A fake that answers by the chunk it is given: the audio 'file' holds the chunk start; every chunk has speech at 1 s, 4 s and (in the overlap) at 598-600 s."""
    name = "chunk-fake"

    def __init__(self, language_by_start=None):
        self.calls, self.lang = [], language_by_start or {}

    def transcribe(self, audio_path, language=None, speakers=True, duration_s=None, plan=None):
        start = float(open(audio_path).read())
        self.calls.append({"start": start, "plan": plan, "speakers": speakers, "duration": duration_s})
        lang = plan.get("language_code") if plan and plan["mode"] == "fixed" else self.lang.get(start, "en-US")
        segs = [{"start": 1.0, "end": 3.0, "speaker": "S1", "text": f"first {start:g}"}, {"start": 4.0, "end": 6.0, "speaker": "S2", "text": f"second {start:g}"}]
        if duration_s and duration_s > 599:
            segs.append({"start": 598.5, "end": 599.9, "speaker": "S1", "text": f"tail {start:g}"})   # inside the 2 s the next chunk repeats
        return {"segments": segs, "language": lang, "words": 6, "speakers": 2, "billed_seconds": max(15.0, duration_s or 0), "cost_usd": stt.estimate_cost(duration_s or 0), "provider": self.name}


def fake_extract(src, out, start=0.0, duration=None):
    with open(out, "w") as f:
        f.write(f"{start:g}")
    return True


def test_each_chunk_gets_its_own_language_global_times_overlap_deduplicated_and_a_retry_skips_finished_chunks(tmp_path):
    ch = C.plan_chunks(1300.0)                          # (0,600) (598,1300): the middle of the overlap is 599
    plans = stt_chunks.chunk_plans(ch, app_language="en", detected={0: "en", 1: "es"})
    assert [plans[0]["language_code"], plans[1]["language_code"]] == ["en-US", "es-US"]
    f = ChunkStt()
    store = C.MemoryStore()
    r = stt_chunks.transcribe_chunks("video.mp4", ch, f, plans, str(tmp_path), store, "fp", extract=fake_extract)
    assert [c["plan"]["language_code"] for c in f.calls] == ["en-US", "es-US"] and [c["start"] for c in f.calls] == [0.0, 598.0]
    starts = [s["start"] for s in r["segments"]]
    assert starts == sorted(starts) and 1.0 in starts and 599.0 in starts and 602.0 in starts           # chunk 1's 1.0 s is 599.0 s in the video, its 4.0 is 602.0
    # the tail of chunk 0 at 598.5-599.9 (middle 599.2) belongs to chunk 1's stretch, and chunk 1's own copy of it is the one kept: no duplicates
    assert len([s for s in r["segments"] if 598.4 < s["start"] < 600.0]) == 1
    assert all(s["chunk"] in (0, 1) for s in r["segments"]) and r["speakers_scope"] == "chunk"
    assert r["languages"] == [{"chunk": 0, "language": "en-US"}, {"chunk": 1, "language": "es-US"}] and r["computed"] == [0, 1]
    assert r["cost_usd"] == pytest.approx(stt.estimate_cost(600) + stt.estimate_cost(702)) and os.listdir(tmp_path) == []        # the chunk audio files are removed
    again = stt_chunks.transcribe_chunks("video.mp4", ch, f, plans, str(tmp_path), store, "fp", extract=fake_extract)
    assert len(f.calls) == 2 and again["skipped"] == [0, 1] and again["segments"] == r["segments"] and again["cost_usd_this_run"] == 0.0
    plans2 = stt_chunks.chunk_plans(ch, app_language="en", detected={0: "en", 1: "fr"})                    # a changed language is a different job
    stt_chunks.transcribe_chunks("video.mp4", ch, f, plans2, str(tmp_path), store, "fp", extract=fake_extract)
    assert len(f.calls) == 3 and f.calls[-1]["plan"]["language_code"] == "fr-FR" and f.calls[-1]["start"] == 598.0      # only chunk 1 again


def test_an_explicit_request_language_applies_to_every_chunk_whatever_was_detected():
    ch = C.plan_chunks(1300.0)
    plans = stt_chunks.chunk_plans(ch, request_language="de", app_language="en", detected={0: "es", 1: "fr"})
    assert {p["language_code"] for p in plans.values()} == {"de-DE"}


def test_the_cost_guard_runs_before_every_job(tmp_path):
    ch = C.plan_chunks(1300.0)
    seen = []

    def guard(est):
        seen.append(est)
        if len(seen) == 2:
            raise RuntimeError("cap")
    f = ChunkStt()
    with pytest.raises(RuntimeError):
        stt_chunks.transcribe_chunks("v", ch, f, stt_chunks.chunk_plans(ch, app_language="en"), str(tmp_path), C.MemoryStore(), "fp", extract=fake_extract, guard=guard)
    assert len(f.calls) == 1 and seen[0] == pytest.approx(stt.estimate_cost(600))


def test_probe_language_costs_its_seconds_and_cleans_up(tmp_path):
    f = ChunkStt({300.0: "es-US"})
    r = stt_chunks.probe_language("v", 300.0, f, options=["en", "es"], workdir=str(tmp_path), extract=fake_extract)
    assert r["language"] == "es-US" and r["cost_usd"] == pytest.approx(stt.estimate_cost(45)) and f.calls[0]["plan"]["mode"] == "identify" and f.calls[0]["speakers"] is False and os.listdir(tmp_path) == []
    assert stt_chunks.probe_language("v", 0.0, f, workdir=str(tmp_path), extract=lambda *a, **k: False)["language"] is None
