"""Long-video slice 1: the speech-to-text adapter (Amazon Transcribe batch) with stub clients, the parser, the fake and the cost estimate. No AWS call."""
import json
import os

import pytest

from lv import stt

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "lv", "transcribe_two_speakers.json")


def doc():
    with open(FIX) as f:
        return json.load(f)


def test_parse_gives_segments_with_times_speakers_and_text():
    p = stt.parse_transcribe(doc())
    segs = p["segments"]
    assert p["language"] == "en-US" and p["speakers"] == 2 and p["words"] == 22
    assert [s["speaker"] for s in segs] == ["S1", "S2", "S2"]                    # spk_0 -> S1; the speaker change splits, a pause of 2.5 s splits, a pause of 0.2 s does not
    assert segs[0]["text"].startswith("Welcome to the show. Today we talk about bees.") and segs[1]["text"] == "Thanks for having me. Bees make honey in the hive."
    assert segs[0]["start"] == 0.5 and 0 < segs[0]["end"] < segs[1]["start"]
    assert segs[-1]["text"] == "And they dance."
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(segs, segs[1:]))


def test_parse_without_speaker_labels_and_with_a_long_monologue():
    d = doc()
    for it in d["results"]["items"]:
        it.pop("speaker_label", None)
    d["results"].pop("speaker_labels")
    p = stt.parse_transcribe(d)
    assert p["speakers"] == 0 and all(s["speaker"] is None for s in p["segments"])
    # 100 words at 0.4 s each without a pause: cut at MAX_SEGMENT_S
    items = [{"start_time": f"{i * 0.4:.2f}", "end_time": f"{i * 0.4 + 0.35:.2f}", "alternatives": [{"content": "word"}], "type": "pronunciation"} for i in range(100)]
    segs = stt.parse_transcribe({"results": {"items": items}})["segments"]
    assert len(segs) >= 2 and all(s["end"] - s["start"] <= stt.MAX_SEGMENT_S + 0.5 for s in segs)
    assert stt.parse_transcribe({})["segments"] == []


def test_cost_estimate_uses_the_single_price_constant_and_the_15_second_floor():
    rate = stt.LV_TRANSCRIBE_USD_PER_MIN                           # the single price constant (0.006 = the AWS Price List value, USD 0.0001 a second)
    assert rate == 0.006 and stt.RATE_PER_MINUTE_USD == rate
    assert stt.estimate_cost(300) == pytest.approx(5 * rate)
    assert stt.estimate_cost(5) == pytest.approx(15 / 60 * rate)
    assert stt.billed_seconds(5) == 15 and stt.billed_seconds(100) == 100


class StubTranscribe:
    def __init__(self, statuses, doc_):
        self.statuses, self.started, self.deleted = list(statuses), None, False
        self.doc = doc_

    def start_transcription_job(self, **kw):
        self.started = kw

    def get_transcription_job(self, TranscriptionJobName):
        s = self.statuses.pop(0)
        return {"TranscriptionJob": {"TranscriptionJobStatus": s, "FailureReason": "bad audio" if s == "FAILED" else ""}}

    def delete_transcription_job(self, TranscriptionJobName):
        self.deleted = True


class StubS3:
    def __init__(self, doc_):
        self.objects, self.doc = {}, doc_

    def upload_file(self, path, bucket, key):
        self.objects[key] = path

    def get_object(self, Bucket, Key):
        import io
        return {"Body": io.BytesIO(json.dumps(self.doc).encode())}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)


def test_transcribe_batch_starts_a_job_with_speaker_labels_polls_downloads_and_cleans_up(tmp_path):
    audio = tmp_path / "a.flac"
    audio.write_bytes(b"x" * 10)
    tc, s3 = StubTranscribe(["IN_PROGRESS", "IN_PROGRESS", "COMPLETED"], doc()), StubS3(doc())
    a = stt.TranscribeBatch(bucket="work-bucket", prefix="lv-scratch/", transcribe_client=tc, s3_client=s3, poll_s=0.0)
    out = a.transcribe(str(audio), language="en-US", speakers=True, duration_s=300.0)
    k = tc.started
    assert k["LanguageCode"] == "en-US" and k["Settings"]["ShowSpeakerLabels"] is True and k["OutputBucketName"] == "work-bucket"
    assert k["Media"]["MediaFileUri"].startswith("s3://work-bucket/lv-scratch/lv-") and k["OutputKey"].startswith("lv-scratch/lv-") and k["MediaFormat"] == "flac"
    assert out["provider"] == "amazon-transcribe" and out["cost_usd"] == pytest.approx(5 * stt.LV_TRANSCRIBE_USD_PER_MIN) and out["billed_seconds"] == 300.0 and len(out["segments"]) == 3
    assert tc.deleted and s3.objects == {}   # the job and both objects are gone


def test_language_is_identified_when_not_given_and_a_failed_job_raises(tmp_path):
    audio = tmp_path / "a.flac"
    audio.write_bytes(b"x")
    tc = StubTranscribe(["FAILED"], doc())
    a = stt.TranscribeBatch(bucket="b", transcribe_client=tc, s3_client=StubS3(doc()), poll_s=0.0, language_options=["en-US", "es-US"])
    with pytest.raises(stt.SttError, match="FAILED"):
        a.transcribe(str(audio))
    assert tc.started["IdentifyLanguage"] is True and tc.started["LanguageOptions"] == ["en-US", "es-US"] and "LanguageCode" not in tc.started
    assert tc.deleted   # cleaned up on failure too


def test_no_bucket_is_an_error_not_a_call(monkeypatch):
    monkeypatch.delenv("LV_BUCKET", raising=False)
    with pytest.raises(stt.SttError):
        stt.TranscribeBatch().transcribe("/nonexistent.flac")


def test_fake_stt_replays_segments_and_a_transcribe_document():
    f = stt.FakeStt(segments=[{"start": 0.0, "end": 3.0, "speaker": "S1", "text": "hello there"}])
    out = f.transcribe("/x.flac", duration_s=60.0)
    assert out["segments"][0]["text"] == "hello there" and out["cost_usd"] == pytest.approx(stt.LV_TRANSCRIBE_USD_PER_MIN) and f.calls[0]["speakers"] is True
    assert len(stt.FakeStt(transcribe_doc=doc()).transcribe("/x.flac")["segments"]) == 3


def test_window_text_lists_segments_with_start_second_and_speaker():
    segs = [{"start": 3.2, "end": 5.0, "speaker": "S1", "text": "a"}, {"start": 70.0, "end": 72.0, "speaker": None, "text": "b"}]
    assert stt.window_text(segs, 0, 60) == "[3] S1: a"
    assert stt.window_text(segs, 0, 100) == "[3] S1: a\n[70] ?: b"
