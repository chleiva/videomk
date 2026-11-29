"""Speech to text for long video: Amazon Transcribe batch (words with timestamps, speaker labels) behind a small interface, a fake for tests, the parser and the cost estimate.

This is a new INPUT service (owner decision D2, 29 Nov 2026); Polly stays the only speech OUTPUT provider and dictation stays on common/stt.py (OpenAI). The audio goes to the work bucket under a dedicated
prefix (LV_BUCKET, LV_PREFIX), Transcribe reads it with the caller's permissions and writes its JSON to the same bucket, the adapter downloads it, then deletes the job and both objects.
Interface (anything with this method works, see FakeStt):  transcribe(audio_path, language=None, speakers=True) -> {"segments": [...], "language", "duration_s", "billed_seconds", "cost_usd", "provider", "wall_s"}
A segment: {"start": s, "end": s, "speaker": "S1" or None, "text": str}.
"""
import json
import os
import time
import uuid
from typing import Any, Dict, List, Optional, Sequence

RATE_PER_MINUTE_USD = float(os.environ.get("LV_TRANSCRIBE_USD_PER_MIN", "0.0060"))   # list price used by the design (section 1, D2), AWS Price List API, read 29 Nov 2026
MIN_BILLED_S = 15                                                                    # Transcribe bills each job at least 15 s
GAP_SPLIT_S = 1.0          # a pause this long starts a new segment
MAX_SEGMENT_S = 20.0
SENTENCE_SPLIT_S = 6.0     # after this length, a sentence end starts a new segment
MAX_SPEAKERS = 10


class SttError(Exception):
    pass


def billed_seconds(duration_s: float) -> float:
    return max(float(MIN_BILLED_S), float(duration_s))


def estimate_cost(duration_s: float) -> float:
    return round(billed_seconds(duration_s) / 60.0 * RATE_PER_MINUTE_USD, 6)


def speaker_id(label: Optional[str]) -> Optional[str]:
    """Transcribe's `spk_0` -> `S1` (our ids start at 1)."""
    if not label:
        return None
    try:
        return f"S{int(str(label).split('_')[-1]) + 1}"
    except ValueError:
        return str(label)


def parse_transcribe(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Transcribe's output JSON -> {"segments": [...], "language": "en-US", "words": n, "speakers": n}.
    Words come from results.items (pronunciation items have start_time/end_time; punctuation items are glued to the word before). The speaker of a word is its own `speaker_label` if present, else the one the
    speaker_labels segments give for that start_time. Segments break on a change of speaker, on a pause of GAP_SPLIT_S, at a sentence end after SENTENCE_SPLIT_S, and at MAX_SEGMENT_S."""
    res = (doc or {}).get("results") or {}
    by_start: Dict[str, str] = {}
    for seg in ((res.get("speaker_labels") or {}).get("segments") or []):
        for it in seg.get("items") or []:
            if it.get("start_time") is not None and it.get("speaker_label"):
                by_start[str(it["start_time"])] = it["speaker_label"]
    words: List[Dict[str, Any]] = []
    for it in res.get("items") or []:
        alt = (it.get("alternatives") or [{}])[0]
        text = str(alt.get("content") or "")
        if it.get("type") == "punctuation":
            if words:
                words[-1]["text"] += text
                words[-1]["end_punct"] = text in (".", "?", "!", "。")
            continue
        if it.get("start_time") is None:
            continue
        words.append({"start": float(it["start_time"]), "end": float(it.get("end_time") or it["start_time"]), "text": text,
                      "spk": it.get("speaker_label") or by_start.get(str(it["start_time"])), "end_punct": False})
    segments: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for w in words:
        spk = speaker_id(w["spk"])
        if cur is not None:
            gap = w["start"] - cur["end"]
            long = cur["end"] - cur["start"]
            if spk != cur["speaker"] or gap >= GAP_SPLIT_S or long >= MAX_SEGMENT_S or (long >= SENTENCE_SPLIT_S and cur["_sent_end"]):
                segments.append(cur)
                cur = None
        if cur is None:
            cur = {"start": w["start"], "end": w["end"], "speaker": spk, "text": w["text"], "_sent_end": w["end_punct"]}
        else:
            cur["end"] = max(cur["end"], w["end"])
            cur["text"] += " " + w["text"]
            cur["_sent_end"] = w["end_punct"]
    if cur is not None:
        segments.append(cur)
    for s in segments:
        s.pop("_sent_end", None)
        s["start"], s["end"] = round(s["start"], 2), round(s["end"], 2)
    spk_count = len({s["speaker"] for s in segments if s["speaker"]})
    return {"segments": segments, "language": res.get("language_code"), "words": len(words), "speakers": spk_count}


class TranscribeBatch:
    name = "amazon-transcribe"

    def __init__(self, bucket: Optional[str] = None, prefix: Optional[str] = None, region: Optional[str] = None, transcribe_client: Any = None, s3_client: Any = None,
                 poll_s: float = 5.0, timeout_s: float = 1800.0, language_options: Optional[Sequence[str]] = None, cleanup: bool = True):
        self.bucket = bucket or os.environ.get("LV_BUCKET") or ""
        self.prefix = (prefix or os.environ.get("LV_PREFIX") or "lv-scratch/").strip("/") + "/"
        self.region = region or os.environ.get("LV_REGION") or os.environ.get("AWS_REGION") or "eu-west-1"
        self._tc, self._s3 = transcribe_client, s3_client
        self.poll_s, self.timeout_s, self.cleanup = poll_s, timeout_s, cleanup
        self.language_options = list(language_options or [])

    def clients(self):
        import boto3
        if self._tc is None:
            self._tc = boto3.client("transcribe", region_name=self.region)
        if self._s3 is None:
            self._s3 = boto3.client("s3", region_name=self.region)
        return self._tc, self._s3

    def transcribe(self, audio_path: str, language: Optional[str] = None, speakers: bool = True, duration_s: Optional[float] = None) -> Dict[str, Any]:
        if not self.bucket:
            raise SttError("LV_BUCKET is not set")
        tc, s3 = self.clients()
        t0 = time.time()
        job = "lv-" + uuid.uuid4().hex[:16]
        ext = os.path.splitext(audio_path)[1].lstrip(".") or "flac"
        in_key, out_key = f"{self.prefix}{job}/in.{ext}", f"{self.prefix}{job}/out.json"
        s3.upload_file(audio_path, self.bucket, in_key)
        args: Dict[str, Any] = {"TranscriptionJobName": job, "Media": {"MediaFileUri": f"s3://{self.bucket}/{in_key}"}, "MediaFormat": ext,
                                "OutputBucketName": self.bucket, "OutputKey": out_key}
        if language:
            args["LanguageCode"] = language
        else:
            args["IdentifyLanguage"] = True
            if self.language_options:
                args["LanguageOptions"] = self.language_options
        if speakers:
            args["Settings"] = {"ShowSpeakerLabels": True, "MaxSpeakerLabels": MAX_SPEAKERS}
        try:
            tc.start_transcription_job(**args)
            status, reason = "IN_PROGRESS", ""
            while time.time() - t0 < self.timeout_s:
                j = tc.get_transcription_job(TranscriptionJobName=job)["TranscriptionJob"]
                status, reason = j.get("TranscriptionJobStatus"), j.get("FailureReason", "")
                if status in ("COMPLETED", "FAILED"):
                    break
                time.sleep(self.poll_s)
            if status != "COMPLETED":
                raise SttError(f"transcription {status}: {reason[:200]}")
            doc = json.loads(s3.get_object(Bucket=self.bucket, Key=out_key)["Body"].read().decode("utf-8"))
        finally:
            if self.cleanup:
                for k in (in_key, out_key):
                    try:
                        s3.delete_object(Bucket=self.bucket, Key=k)
                    except Exception:   # noqa: BLE001 - a leftover object is swept by the bucket lifecycle rule
                        pass
                try:
                    tc.delete_transcription_job(TranscriptionJobName=job)
                except Exception:   # noqa: BLE001
                    pass
        parsed = parse_transcribe(doc)
        segs = parsed["segments"]
        dur = duration_s if duration_s else (segs[-1]["end"] if segs else 0.0)
        return {**parsed, "duration_s": dur, "billed_seconds": billed_seconds(dur), "cost_usd": estimate_cost(dur), "provider": self.name, "wall_s": round(time.time() - t0, 2)}


class FakeStt:
    """For tests and offline runs: returns the given segments (or a Transcribe JSON document through the real parser). Records its calls, takes no time, costs nothing (cost_usd is the estimate, so ledger tests are realistic)."""
    name = "fake"

    def __init__(self, segments: Optional[Sequence[Dict[str, Any]]] = None, transcribe_doc: Optional[Dict[str, Any]] = None, language: str = "en-US"):
        self._doc, self._segments, self.language = transcribe_doc, [dict(s) for s in (segments or [])], language
        self.calls: List[Dict[str, Any]] = []

    def transcribe(self, audio_path: str, language: Optional[str] = None, speakers: bool = True, duration_s: Optional[float] = None) -> Dict[str, Any]:
        self.calls.append({"audio": audio_path, "language": language, "speakers": speakers})
        parsed = parse_transcribe(self._doc) if self._doc else {"segments": self._segments, "language": self.language, "words": sum(len(s["text"].split()) for s in self._segments), "speakers": len({s.get("speaker") for s in self._segments if s.get("speaker")})}
        segs = parsed["segments"]
        dur = duration_s if duration_s else (segs[-1]["end"] if segs else 0.0)
        return {**parsed, "duration_s": dur, "billed_seconds": billed_seconds(dur), "cost_usd": estimate_cost(dur), "provider": self.name, "wall_s": 0.0}


def window_text(segments: Sequence[Dict[str, Any]], t0: float, t1: float) -> str:
    """The transcript lines of a window, one per segment: `[125] S1: text` (start second, speaker). Segments that overlap the window are included whole."""
    lines = []
    for s in segments:
        if s["end"] > t0 and s["start"] < t1:
            lines.append(f"[{int(s['start'])}] {(s.get('speaker') or '?')}: {s['text']}")
    return "\n".join(lines)
