"""The prompt tap (R305, docs/PROMPT_TAP_2026-12-01.md): a private record of every model request exactly as it was sent, for the AI audit. OFF unless armed.

    wrap(client, cost=)      a Bedrock runtime client whose `invoke_model` is recorded while the tap is armed; with the tap off it is one attribute read and the original call
    allowed(user_id, cfg)    the plans knobs say so: `prompt_tap_on` is true AND the account is in `prompt_tap_users` (both default to "nobody")
    arm(on, video_id=, user_id=, phase=)   called at the start of a handler with the answer; `on` false DISARMS (a warm function never keeps the last request's answer)
    label(step, sections=)   the name of the call about to be made in this thread (a planner stage) and the sizes of the prompt's parts when the builder knows them
    disarm()

What one record holds (JSON, one object per call): call id, sequence number, time, video id, phase and step, model, the request parameters, the system prompt as blocks (which block carries the
cache checkpoint), the messages as sent (images replaced by their size and a short hash), the answer (thinking included when the API returns it), the stop reason, the usage (input, output,
cache read, cache write), the latency, the cost estimate and the sizes of the parts.

Where it goes: with a video id, `generation/v2/<video>/prompt_tap/<seq>-<step>.json` in the assets bucket, tagged `retention=working` where the function may tag (the bucket then deletes it after 7 days); a function that may not tag (the plan step) stores it untagged: it goes with the video or with `prompt_tap_report.py --delete`.
Without a video id (a check before the video exists), ONE log line `PROMPT_TAP {json}` capped at LOG_CAP bytes.

Rules it keeps: secrets are removed before anything is stored (`redact`); every text is capped (TEXT_CAP) and so is the record (RECORD_CAP); nothing here may fail or slow a model call
(every error is swallowed and counted); customers are never captured: only accounts on the allow list, checked by the launcher for each request.
"""
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional

VERSION = 1
TEXT_CAP = 400_000        # characters of ONE text (a system block, a message, the answer)
RECORD_CAP = 2_000_000    # bytes of one stored record
LOG_CAP = 200_000         # bytes of one log line (CloudWatch takes 256 kB per event)
KEY_DIR = "prompt_tap/"
TAG = "retention=working"   # engine/awsio.WORKING_TAG: the bucket's lifecycle rule deletes it after 7 days

_state: Dict[str, Any] = {"on": False, "video": "", "user": "", "phase": "", "seq": 0, "errors": 0}
_lock = threading.Lock()
_local = threading.local()
_s3 = None

# ---------------------------------------------------------------------------------------------- secrets never reach the store
_REDACTIONS = [
    (re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"), "[redacted:aws-key]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"), "[redacted:jwt]"),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"), "Bearer [redacted]"),
    (re.compile(r"\b(?:sk|pk|rk|tvly|xox[abprs]|ghp|gho|github_pat)[-_][A-Za-z0-9_-]{16,}\b"), "[redacted:key]"),
    (re.compile(r"(?i)(X-Amz-(?:Signature|Credential|Security-Token)=)[^&\s\"']+"), r"\1[redacted]"),
    (re.compile(r"(?i)((?:api[_-]?key|secret|password|passwd|token|authorization)[\"']?\s*[:=]\s*[\"']?)[^\s\"',;&]{8,}"), r"\1[redacted]"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[redacted:email]"),
]


def redact(text: Any) -> str:
    """`text` with keys, tokens, signed-address signatures, passwords and e-mail addresses replaced."""
    out = str(text or "")
    for rx, to in _REDACTIONS:
        out = rx.sub(to, out)
    return out


def _cap(text: Any) -> str:
    s = redact(text)
    return s if len(s) <= TEXT_CAP else s[:TEXT_CAP] + f"\n[cut: {len(s) - TEXT_CAP} more characters]"


# ---------------------------------------------------------------------------------------------- on and off
def allowed(user_id: Any, cfg: Optional[Dict[str, Any]] = None) -> bool:
    """True only when the knob is on AND this account is on the list. Any doubt is False."""
    try:
        if cfg is None:
            from common import plans
            cfg = plans.config()
        users = cfg.get("prompt_tap_users") or []
        return cfg.get("prompt_tap_on") is True and bool(user_id) and str(user_id) in users
    except Exception:   # noqa: BLE001
        return False


def arm(on: Any, *, video_id: Any = "", user_id: Any = "", phase: str = "") -> bool:
    """Set the tap for this request. `on` must be exactly True; anything else switches it off."""
    with _lock:
        _state.update(on=on is True, video=str(video_id or "") if on is True else "", user=str(user_id or "") if on is True else "", phase=str(phase or "")[:40], seq=0)
    _local.step, _local.sections = "", None
    return _state["on"]


def disarm() -> None:
    arm(False)


def armed() -> bool:
    return _state["on"] is True


def label(step: str, sections: Optional[Dict[str, int]] = None) -> None:
    """The next call made by THIS thread is `step`; `sections` are the builder's own part sizes in characters (name -> characters). Free when the tap is off."""
    if _state["on"]:
        _local.step = str(step or "")[:80]
        if sections is not None:
            _local.sections = {str(k)[:40]: int(v) for k, v in sections.items() if isinstance(v, (int, float))}


# ---------------------------------------------------------------------------------------------- one record
def _content(content: Any) -> Any:
    """A message's content as stored: text kept (redacted, capped), an image replaced by its size and a short hash."""
    if isinstance(content, str):
        return _cap(content)
    out: List[Any] = []
    for b in content if isinstance(content, list) else []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            out.append({"type": "text", "text": _cap(b.get("text")), **({"cache": True} if b.get("cache_control") else {})})
        elif t == "image":
            data = str((b.get("source") or {}).get("data") or "")
            out.append({"type": "image", "base64_chars": len(data), "bytes": len(data) * 3 // 4, "sha": hashlib.sha256(data.encode("ascii", "ignore")).hexdigest()[:12]})
        elif t == "tool_use":
            out.append({"type": "tool_use", "name": b.get("name"), "input": _cap(json.dumps(b.get("input"), ensure_ascii=False))})
        elif t == "tool_result":
            out.append({"type": "tool_result", "content": _content(b.get("content")), **({"cache": True} if b.get("cache_control") else {})})
        elif t in ("thinking", "redacted_thinking"):
            out.append({"type": t, "text": _cap(b.get("thinking") or "")})
        else:
            out.append({"type": str(t)})
    return out


def _chars(stored: Any) -> int:
    if isinstance(stored, str):
        return len(stored)
    n = 0
    for b in stored if isinstance(stored, list) else []:
        n += len(b.get("text") or "") + len(b.get("input") or "") + (_chars(b.get("content")) if b.get("type") == "tool_result" else 0)
    return n


def _images(stored: Any) -> List[int]:
    return [b["bytes"] for b in stored if isinstance(b, dict) and b.get("type") == "image"] if isinstance(stored, list) else []


def build_record(model: str, body: Dict[str, Any], response: Optional[Dict[str, Any]], *, latency_ms: int, error: str = "", cost: Optional[Callable[..., float]] = None,
                 step: str = "", sections: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """The record of one request (pure: no I/O). `body` is the request as sent (Anthropic messages format on Bedrock); `response` its parsed answer or None when the call raised."""
    system = body.get("system")
    sys_blocks = [{"text": _cap(system), "cache": False}] if isinstance(system, str) else [{"text": _cap(b.get("text")), "cache": bool(b.get("cache_control"))} for b in system or [] if isinstance(b, dict)]
    messages = [{"role": m.get("role"), "content": _content(m.get("content"))} for m in body.get("messages") or [] if isinstance(m, dict)]
    oc = body.get("output_config") or {}
    schema = (oc.get("format") or {}).get("schema")
    tools = body.get("tools") or []
    res = response or {}
    usage = res.get("usage") or {}
    u = {"input": int(usage.get("input_tokens") or 0), "output": int(usage.get("output_tokens") or 0), "cache_read": int(usage.get("cache_read_input_tokens") or 0),
         "cache_write": int(usage.get("cache_creation_input_tokens") or 0)}
    answer = _content(res.get("content") or [])
    last_user = next((m["content"] for m in reversed(messages) if m["role"] == "user"), "")
    cached_sys = sum(len(b["text"]) for b in sys_blocks if b["cache"])
    sizes = {"system_cached": cached_sys, "system_not_cached": sum(len(b["text"]) for b in sys_blocks) - cached_sys, "schema": len(json.dumps(schema)) if schema else 0,
             "tools": len(json.dumps(tools)) if tools else 0, "history": sum(_chars(m["content"]) for m in messages[:-1]), "last_message": _chars(messages[-1]["content"]) if messages else 0,
             "images": len([1 for m in messages for _ in _images(m["content"])]), "image_bytes": sum(b for m in messages for b in _images(m["content"])), "answer": _chars(answer)}
    rec: Dict[str, Any] = {
        "v": VERSION, "call_id": uuid.uuid4().hex, "ts": round(time.time(), 3), "video_id": _state["video"], "phase": _state["phase"], "step": step,
        "system_head": (sys_blocks[0]["text"][:80] if sys_blocks else ""),   # the first words of the (static) system prompt: names the call when no step was labelled
        "model": model, "params": {"max_tokens": body.get("max_tokens"), "effort": oc.get("effort"), "thinking": (body.get("thinking") or {}).get("type"), "temperature": body.get("temperature"),
                                   "structured": bool(schema), "tools": [t.get("name") for t in tools if isinstance(t, dict)], "tool_choice": (body.get("tool_choice") or {}).get("type")},
        "system": sys_blocks, "schema": schema, "messages": messages, "answer": answer, "stop_reason": res.get("stop_reason"), "usage": u, "latency_ms": int(latency_ms),
        "sizes": sizes, "sections": sections or {}, "last_user_chars": _chars(last_user),
    }
    if error:
        rec["error"] = redact(error)[:300]
    if cost is not None:
        try:
            rec["cost_usd"] = round(float(cost(model, u["input"], u["output"], u["cache_read"], u["cache_write"])), 6)
        except Exception:   # noqa: BLE001
            pass
    return rec


def fit(rec: Dict[str, Any], cap: int = RECORD_CAP) -> bytes:
    """The record as bytes within `cap`: the longest texts are cut first (the answer and the last message keep their beginning), `truncated` says so."""
    data = json.dumps(rec, ensure_ascii=False).encode("utf-8")
    if len(data) <= cap:
        return data
    rec = json.loads(data)
    rec["truncated"] = True
    keep = max(2000, cap // 8)

    def cut(v: Any) -> Any:
        if isinstance(v, str):
            return v if len(v) <= keep else v[:keep] + f"\n[cut for size: {len(v) - keep} more characters]"
        if isinstance(v, list):
            return [cut(x) for x in v]
        if isinstance(v, dict):
            return {k: cut(x) for k, x in v.items()}
        return v
    for k in ("messages", "system", "answer", "schema"):
        rec[k] = cut(rec.get(k))
    data = json.dumps(rec, ensure_ascii=False).encode("utf-8")
    if len(data) > cap:   # still too big (very many blocks): the texts go, the numbers stay
        for k in ("messages", "system", "answer", "schema"):
            rec[k] = "[dropped for size]"
        data = json.dumps(rec, ensure_ascii=False).encode("utf-8")
    return data


def _put(key: str, data: bytes) -> None:
    global _s3
    if _s3 is None:
        import boto3
        _s3 = boto3.client("s3")
    kw = dict(Bucket=os.environ.get("ASSETS_BUCKET", "videomk.com"), Key=key, Body=data, ContentType="application/json")
    try:
        _s3.put_object(**kw, Tagging=TAG)
    except Exception as e:   # noqa: BLE001 - a function that may write here but may not tag (the plan step, found on QA 1 Dec): stored without the 7-day tag; it goes with the video or with `prompt_tap_report.py --delete`
        if "AccessDenied" not in f"{type(e).__name__} {e}":
            raise
        _s3.put_object(**kw)


def key_for(video_id: str, seq: int, step: str) -> str:
    if not video_id or "/" in video_id or ".." in video_id:
        raise ValueError("bad video_id")
    name = re.sub(r"[^A-Za-z0-9._+-]", "_", step or "call")[:60]
    return f"generation/v2/{video_id}/{KEY_DIR}{_state['phase'] or 'x'}-{int(time.time() * 1000)}-{seq:04d}-{name}.json"


def store(rec: Dict[str, Any], put: Optional[Callable[[str, bytes], None]] = None) -> str:
    """Write one record: to the video's folder when there is a video, else one log line. Returns where it went ("" on a failure, which is counted and never raised)."""
    try:
        with _lock:
            _state["seq"] += 1
            seq = _state["seq"]
        rec["seq"] = seq
        if rec.get("video_id"):
            key = key_for(rec["video_id"], seq, rec.get("step") or "")
            (put or _put)(key, fit(rec))
            return key
        logging.warning("PROMPT_TAP %s", fit(rec, LOG_CAP).decode("utf-8"))
        return "log"
    except Exception as e:   # noqa: BLE001 - the tap never fails a model call
        _state["errors"] += 1
        if _state["errors"] <= 3:   # said (the kind of error only, never content), so a capture that stores nothing is not silent
            logging.warning("PROMPT_TAP_STORE_FAILED %s", type(e).__name__)
        return ""


# ---------------------------------------------------------------------------------------------- the client wrapper
class _Body:
    """What `invoke_model(...)["body"]` is to the caller: something with read()."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self, *_: Any, **__: Any) -> bytes:
        data, self._data = self._data, b""
        return data


class Tapped:
    """A Bedrock runtime client: `invoke_model` is recorded while the tap is armed; every other attribute is the client's own."""

    def __init__(self, client: Any, cost: Optional[Callable[..., float]] = None, put: Optional[Callable[[str, bytes], None]] = None) -> None:
        self._client, self._cost, self._put = client, cost, put

    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)

    def invoke_model(self, **kw: Any) -> Any:
        if not _state["on"]:
            return self._client.invoke_model(**kw)
        t0 = time.monotonic()
        step, sections = getattr(_local, "step", ""), getattr(_local, "sections", None)
        _local.step, _local.sections = "", None   # a label names ONE call: the next call of this thread that sets none is named by its system prompt (the first QA capture showed the pronounce call under the music stage's name)
        try:
            resp = self._client.invoke_model(**kw)
        except Exception as e:
            self._record(kw, None, t0, step, sections, f"{type(e).__name__}: {e}")
            raise
        try:
            data = resp["body"].read()
        except Exception:   # noqa: BLE001 - not ours to judge: hand the response back as it is
            return resp
        self._record(kw, data, t0, step, sections, "")
        return {**resp, "body": _Body(data)}

    def _record(self, kw: Dict[str, Any], data: Optional[bytes], t0: float, step: str, sections: Optional[Dict[str, int]], error: str) -> None:
        try:
            body = json.loads(kw.get("body") or "{}")
            if not isinstance(body, dict) or "messages" not in body:
                return   # not a chat request (an embedding): nothing to read
            res = json.loads(data) if data else None
            store(build_record(str(kw.get("modelId") or ""), body, res, latency_ms=int((time.monotonic() - t0) * 1000), error=error, cost=self._cost, step=step, sections=sections), self._put)
        except Exception:   # noqa: BLE001
            _state["errors"] += 1


def wrap(client: Any, cost: Optional[Callable[..., float]] = None) -> Any:
    return client if isinstance(client, Tapped) else Tapped(client, cost)
