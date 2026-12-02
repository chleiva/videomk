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

# THE Transcribe batch price, one constant for the whole `lv` package (pricing.py, the ledger and the estimates all read it). 0.006 USD per minute (USD 0.0001 per second) is the AWS Price List value, read on
# 29 Nov 2026 (service code `transcribe`, usage type EU-TranscribeAudio, eu-west-1 and us-east-1, flat, no tiers, effective 2026-11-01). Slices 2 to 4 assumed 0.024 (4x too high) pending that check. Override with the env var.
LV_TRANSCRIBE_USD_PER_MIN = float(os.environ.get("LV_TRANSCRIBE_USD_PER_MIN", "0.006"))
RATE_PER_MINUTE_USD = LV_TRANSCRIBE_USD_PER_MIN                                       # old name, same value
MIN_BILLED_S = 15                                                                    # kept as a conservative floor per job (the pricing page says batch has no minimum: billed per second); matters for per-chunk jobs
GAP_SPLIT_S = 1.0          # a pause this long starts a new segment
MAX_SEGMENT_S = 20.0
SENTENCE_SPLIT_S = 6.0     # after this length, a sentence end starts a new segment
MAX_SPEAKERS = 10
PAUSE_MIN_S = 0.25         # R213: a gap between two spoken words this long is kept as a PAUSE (a place where a cut does not split a word)
SENTENCE_END_CHARS = (".", "?", "!", "。", "？", "！", "…")
WORD_GAP_MIN_S = 0.12      # R231: the smallest gap between two words that is stored (word gaps, the fallback cut points in continuous speech); a gap of 0.25 s or more is a PAUSE, the first-choice cut point


class SttError(Exception):
    pass


# ---- language (docs/LONG_VIDEO_SUMMARIZATION_SLICE2_2026-11-29.md section 4)
# Transcribe batch codes for the app's languages (engine/voices.py LANGUAGES). A regional code the caller passes (en-GB, es-ES, pt-PT, fr-CA ...) is used as it is.
APP_TO_TRANSCRIBE = {"en": "en-US", "es": "es-US", "fr": "fr-FR", "de": "de-DE", "it": "it-IT", "pt": "pt-BR", "nl": "nl-NL", "pl": "pl-PL", "fi": "fi-FI", "ko": "ko-KR"}
# languages Transcribe supports in MULTI-language identification (AWS docs, batch, read 29 Nov 2026); pl-PL and fi-FI are not in that list
MULTI_LANGUAGES = ("en-AB", "en-AU", "en-GB", "en-IE", "en-IN", "en-NZ", "en-US", "en-WL", "en-ZA", "es-ES", "es-US", "fr-CA", "fr-FR", "zh-CN", "zh-TW", "pt-BR", "pt-PT", "de-CH", "de-DE", "af-ZA", "ar-AE",
                   "da-DK", "he-IL", "hi-IN", "id-ID", "fa-IR", "it-IT", "ja-JP", "ko-KR", "ms-MY", "nl-NL", "ru-RU", "ta-IN", "te-IN", "th-TH", "tr-TR")
DEFAULT_SECOND_LANGUAGE = "en-US"


def normalize_language(code: Optional[str]) -> Optional[str]:
    """`es`, `es_MX`, `ES-es`, `pt-br` -> a Transcribe code (`es-US`, `es-MX` is not a Transcribe code so it maps by its language part, `es-ES`, `pt-BR`); None for empty or unknown."""
    if not code:
        return None
    raw = str(code).strip().replace("_", "-")
    if not raw:
        return None
    lang, _, region = raw.partition("-")
    lang = lang.lower()
    if region and len(region) == 2:
        full = f"{lang}-{region.upper()}"
        known = set(APP_TO_TRANSCRIBE.values()) | set(MULTI_LANGUAGES) | {"en-AU", "en-GB", "es-ES", "pt-PT", "fr-CA"}
        if full in known:
            return full
    return APP_TO_TRANSCRIBE.get(lang)


def language_plan(request_language: Optional[str] = None, app_language: Optional[str] = None, detected: Optional[str] = None, mixed: bool = False, extra_options: Sequence[str] = ()) -> Dict[str, Any]:
    """The language setting of one transcription job, decided by plain rules (no model, no extra charge for any of the three modes):
      precedence of the language: the language the person gave for THIS video (`request_language`) > a language detected beforehand (`detected`, e.g. from a short probe or an earlier chunk) > the app/UI language > unknown.
      known and not mixed  -> mode `fixed`    LanguageCode = that language (best accuracy, no identification step)
      mixed (the person says the video mixes languages, or detection found more than one) -> mode `multi`  IdentifyMultipleLanguages with options = that language + extra_options (at least two; padded with en-US)
      unknown              -> mode `identify` IdentifyLanguage (restricted to `extra_options` when there are at least two, else any language); ONE language for the whole file (what slice 1 did)
    Returns {mode, language_code, options, source, notes}."""
    notes: List[str] = []
    chosen, source = None, "none"
    for src_name, v in (("request", request_language), ("detected", detected), ("app", app_language)):
        c = normalize_language(v)
        if c:
            chosen, source = c, src_name
            break
        if v:
            notes.append(f"unknown {src_name} language {v!r}")
    extra = [c for c in (normalize_language(x) for x in extra_options) if c]
    if mixed:
        opts = list(dict.fromkeys(([chosen] if chosen else []) + extra))
        if len(opts) < 2:
            opts.append(DEFAULT_SECOND_LANGUAGE if DEFAULT_SECOND_LANGUAGE not in opts else "es-US")
        bad = [o for o in opts if o not in MULTI_LANGUAGES]
        if bad:
            notes.append("not supported by multi-language identification, dropped: " + ", ".join(bad))
            opts = [o for o in opts if o in MULTI_LANGUAGES]
        if len(opts) >= 2:
            return {"mode": "multi", "language_code": None, "options": opts, "source": source, "notes": notes}
        notes.append("multi-language identification needs two supported languages; using a fixed language")
    if chosen:
        return {"mode": "fixed", "language_code": chosen, "options": [], "source": source, "notes": notes}
    opts = list(dict.fromkeys(extra))
    return {"mode": "identify", "language_code": None, "options": opts if len(opts) >= 2 else [], "source": source, "notes": notes}


def language_args(plan: Dict[str, Any]) -> Dict[str, Any]:
    """The language part of StartTranscriptionJob for a plan."""
    if plan["mode"] == "fixed":
        return {"LanguageCode": plan["language_code"]}
    key = "IdentifyMultipleLanguages" if plan["mode"] == "multi" else "IdentifyLanguage"
    out: Dict[str, Any] = {key: True}
    if plan.get("options"):
        out["LanguageOptions"] = list(plan["options"])
    return out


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


def pauses_from_words(words: Sequence[Dict[str, Any]], min_gap: float = PAUSE_MIN_S) -> List[List[Any]]:
    """R213: the PAUSES of a word list (start, end, text): every gap between two consecutive words of at least `min_gap` seconds, as [gap_start, gap_end, sentence_end] with times rounded to 10 ms and sentence_end 1 when the
    word before the gap ends a sentence (. ? ! and the full-width forms), else 0. Compact (about 20 bytes a pause, a 10-minute chunk keeps a few hundred) so it travels in the chunk result and the transcript object in S3,
    never in a Step Functions payload. Words overlapping or touching (gap below `min_gap`, even negative) make no pause. Pure."""
    out: List[List[Any]] = []
    for a, b in zip(words, words[1:]):
        g0, g1 = float(a["end"]), float(b["start"])
        if g1 - g0 >= min_gap - 1e-9:
            out.append([round(g0, 2), round(g1, 2), 1 if str(a.get("text") or "")[-1:] in SENTENCE_END_CHARS else 0])
    return out


def gaps_from_words(words: Sequence[Dict[str, Any]], min_gap: float = WORD_GAP_MIN_S) -> List[List[Any]]:
    """R231: what is stored per chunk as `pauses` (same shape as pauses_from_words, so a transcript stored before R231 reads the same way): every gap of at least `min_gap` (0.12 s, a word gap) as [gap_start, gap_end, sentence_end],
    AND the end of every sentence (the word before ends with . ? ! and the full-width forms) even when the gap is smaller: a gap under `min_gap` (touching or overlapping words) is stored as a point [t, t, 1] with t the end of that word.
    The first choice for a cut stays a gap of 0.25 s or more (width test in lv.cutlist.PauseMap); the narrower gaps and the points are the fallback in dense speech. About 20 bytes each; the 2-hour run (19,000 words) keeps about 5,000
    to 6,000 entries (about 100 KB) in the S3 transcript object, never in a Step Functions payload or a DynamoDB row. Pure."""
    out: List[List[Any]] = []
    for a, b in zip(words, words[1:]):
        g0, g1 = float(a["end"]), float(b["start"])
        final = 1 if str(a.get("text") or "")[-1:] in SENTENCE_END_CHARS else 0
        if g1 - g0 >= min_gap - 1e-9:
            out.append([round(g0, 2), round(g1, 2), final])
        elif final:
            out.append([round(g0, 2), round(g0, 2), 1])
    return out


def parse_transcribe(doc: Dict[str, Any], word_list: bool = False) -> Dict[str, Any]:
    """Transcribe's output JSON -> {"segments": [...], "language": "en-US", "words": n, "speakers": n}.
    R314: with `word_list` the result also carries `word_list`, every spoken word as [start, end, text, speaker] (seconds rounded to 10 ms, the punctuation glued to its word, speaker `S1`.. or ""): what subtitles made
    from the speech need. Off by default: every caller of before gets exactly what it got.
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
                      "spk": it.get("speaker_label") or by_start.get(str(it["start_time"])), "lang": it.get("language_code"), "end_punct": False})
    segments: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for w in words:
        spk = speaker_id(w["spk"])
        if cur is not None:
            gap = w["start"] - cur["end"]
            long = cur["end"] - cur["start"]
            if spk != cur["speaker"] or gap >= GAP_SPLIT_S or long >= MAX_SEGMENT_S or (long >= SENTENCE_SPLIT_S and cur["_sent_end"]) or (w.get("lang") and cur.get("language") and w["lang"] != cur["language"]):
                segments.append(cur)
                cur = None
        if cur is None:
            cur = {"start": w["start"], "end": w["end"], "speaker": spk, "text": w["text"], "_sent_end": w["end_punct"]}
            if w.get("lang"):
                cur["language"] = w["lang"]       # only multi-language output labels each word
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
    out = {"segments": segments, "language": res.get("language_code"), "words": len(words), "speakers": spk_count, "pauses": gaps_from_words(words)}
    codes = res.get("language_codes")        # multi-language identification: [{language_code, duration_in_seconds}]
    if codes:
        out["languages"] = [{"code": c.get("language_code"), "seconds": round(float(c.get("duration_in_seconds") or 0.0), 2)} for c in codes]
        out["language"] = out["language"] or max(out["languages"], key=lambda c: c["seconds"])["code"]
    if word_list:
        out["word_list"] = word_rows(words)
    return out


def word_rows(words: Sequence[Dict[str, Any]]) -> List[List[Any]]:
    """R314: the parser's words as compact rows [start, end, text, speaker] (about 30 bytes a word: a 12-minute talk is about 60 KB; kept in S3, never in a Step Functions payload or a DynamoDB row). A word with no text is
    left out; an end before its start becomes the start. Pure."""
    out: List[List[Any]] = []
    for w in words:
        text = " ".join(str(w.get("text") or "").split())
        if not text:
            continue
        t0 = round(float(w["start"]), 2)
        out.append([t0, max(t0, round(float(w["end"]), 2)), text, speaker_id(w.get("spk")) or ""])
    return out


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

    def transcribe(self, audio_path: str, language: Optional[str] = None, speakers: bool = True, duration_s: Optional[float] = None, plan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """`language`: a Transcribe code (fixed language) or None; `plan`: a language_plan() result, which wins over `language` and over the adapter's `language_options` (mixed languages: mode multi)."""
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
        if plan is not None:
            args.update(language_args(plan))
            if plan["mode"] == "identify" and "LanguageOptions" not in args and len(self.language_options) >= 2:
                args["LanguageOptions"] = self.language_options
        elif language:
            args["LanguageCode"] = language
        else:
            args["IdentifyLanguage"] = True
            if len(self.language_options) >= 2:
                args["LanguageOptions"] = self.language_options
        if speakers:
            args["Settings"] = {"ShowSpeakerLabels": True, "MaxSpeakerLabels": MAX_SPEAKERS}
        try:
            from lv import stt_vocab   # R370: the static vocabulary of a fixed language, only when READY
            if stt_vocab.with_vocabulary(args, tc):
                try:
                    tc.start_transcription_job(**args)
                except Exception:   # noqa: BLE001 - refused over the vocabulary: today's call
                    tc.start_transcription_job(**stt_vocab.without_vocabulary(args))
            else:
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

    def transcribe(self, audio_path: str, language: Optional[str] = None, speakers: bool = True, duration_s: Optional[float] = None, plan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        self.calls.append({"audio": audio_path, "language": language, "speakers": speakers, "plan": plan})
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
