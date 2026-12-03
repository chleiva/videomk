"""Director LLM call (Bedrock) with model fallback and token accounting."""
import base64
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import boto3
from botocore.exceptions import ClientError

from common import model_roles   # the Haiku effort floor and thinking room live there (owner directive 2 Dec 2026: never below medium)

# Cross-region inference profiles are prefixed by geography (us./eu./apac.); derive it from the Bedrock region.
BEDROCK_REGION = os.environ.get("BEDROCK_REGION") or os.environ.get("AWS_REGION") or "us-west-2"
GEO = "eu" if BEDROCK_REGION.startswith("eu-") else "apac" if BEDROCK_REGION.startswith("ap-") else "us"
# Verify access to these in your account/region. Only Claude 5.x ids belong in this repo (backend/tests/test_no_legacy_claude_ids.py fails on any older one).
# Owner (2026-11-25): Sonnet 5.5 and Haiku 5.5 go through Amazon Bedrock's GLOBAL inference profiles (global.*), not the regional eu./us. ones. GEO remains for other models.
PRIMARY_MODEL = os.environ.get("PLAN_MODEL_ID", "global.anthropic.claude-sonnet-5-5")
# No fallback by default: a silent downgrade hides a broken primary (it already did once). Set PLAN_FALLBACK_MODEL_IDS to opt in.
FALLBACK_MODELS = [m for m in os.environ.get("PLAN_FALLBACK_MODEL_IDS", "").split(",") if m]

# $/1M tokens (input, output) for cost *estimates* only; override with PRICES_JSON={"model":[in,out]}.
# Claude 5.x: thinking is adaptive and temperature/top_p are rejected; depth is set with output_config.effort instead.
DEFAULT_PRICES = {"sonnet-5": (2.0, 10.0), "haiku-5": (0.10, 0.50)}


def is_claude5(model_id: str) -> bool:
    return re.search(r"claude-(sonnet|haiku|opus|fable|mythos)-5", model_id or "") is not None


# Prompt caching (docs/COST_LEVERS_2026-11-28.md). A 5-minute cache write costs 1.25x the input price, a read 0.1x (0.05x on Sonnet 5.5; Anthropic's pricing page, read 2026-11-28).
# `tokens_in` from Bedrock EXCLUDES cached tokens, so a cost that ignored them would read low: they are priced here and counted in the cost record.
CACHE_WRITE_MULT = 1.25
CACHE_READ_MULT = {"sonnet-5-5": 0.05}   # every other model: 0.1
PROMPT_CACHE = os.environ.get("PROMPT_CACHE", "on") != "off"
CACHE_BREAK = "\u2063\u2063CACHE-BREAK\u2063\u2063"   # in a system prompt: everything before it is the fixed part, cached; removed before the model sees it (system_blocks)
MIN_CACHE_CHARS = 3000                                 # about 800 tokens: under the model's minimum (512 on Sonnet/Haiku 5.5) a checkpoint is simply not used, but not worth a write
_cache_broken = False                                  # set when the model rejected a cache field: caching stays off in this container (the call is repeated without it)


def system_blocks(system: str, cache: bool, whole: bool = False) -> Any:
    """The `system` field. Text with CACHE_BREAK is sent as two blocks, the fixed first part marked as a cache checkpoint; without caching (or when the model rejected it) the pieces are
    joined and the marker is gone either way. A marker with NOTHING after it (a prompt that is fixed from end to end) is not cached, as v2 always had it, unless `whole` says that the whole
    prompt is the fixed part (Engine v3: the beat-sheet prompt and the music catalogue are; without this their cache write was always 0, docs/ENGINE_V3_REVIEW_2026-11-29.md section 4.4)."""
    if CACHE_BREAK not in system:
        return system
    head, tail = system.split(CACHE_BREAK, 1)
    if not cache or len(head) < MIN_CACHE_CHARS or (not tail.strip() and not whole):
        return head + tail
    blocks = [{"type": "text", "text": head, "cache_control": {"type": "ephemeral"}}]
    return blocks + [{"type": "text", "text": tail}] if tail.strip() else blocks


def estimate_cost(model_id: str, tokens_in: int, tokens_out: int, cache_read: int = 0, cache_write: int = 0) -> float:
    prices = json.loads(os.environ["PRICES_JSON"]) if os.environ.get("PRICES_JSON") else {}
    if model_id in prices:
        pin, pout = prices[model_id]
    else:
        key = next((k for k in ("sonnet-5", "haiku-5") if k in model_id), "sonnet-5")   # an unknown model is priced like the dearer one: an estimate must not read low
        pin, pout = DEFAULT_PRICES[key]
    rmult = next((m for k, m in CACHE_READ_MULT.items() if k in model_id), 0.1)
    return (tokens_in * pin + tokens_out * pout + cache_write * pin * CACHE_WRITE_MULT + cache_read * pin * rmult) / 1_000_000


def usage_of(res: Dict[str, Any]) -> Tuple[int, int, int, int]:
    """(input tokens not cached, output tokens, cache read, cache write) of a response."""
    u = res.get("usage") or {}
    return int(u.get("input_tokens", 0)), int(u.get("output_tokens", 0)), int(u.get("cache_read_input_tokens", 0) or 0), int(u.get("cache_creation_input_tokens", 0) or 0)


# ---------------------------------------------------------------------------------------------- Engine v3 (WP2): opt-in request features
# Everything below is reached ONLY through new optional keyword arguments that default to None/False; with them omitted the request body is byte-identical to before
# (tests/test_v3_schemas.py holds golden digests). Parameter names are the Bedrock/Anthropic ones for Claude 5.x (docs/ENGINE_V3_REVIEW_2026-11-29.md section 5):
#   structured output: output_config.format = {"type": "json_schema", "schema": {...}}   (the old top-level `output_format` is deprecated)
#   thinking off:      Haiku 5.5 / Sonnet 5 -> thinking {"type": "disabled"} (only at effort <= high); Sonnet 5.5 -> thinking {"type": "between_tools"} (a "disabled" is a 400)
#   thinking on:       thinking {"type": "adaptive"}
THINKING_OFF_MAX_EFFORT = ("low", "medium", "high")
STRUCTURED_OUTPUT_TOOL = "respond"
# "format": output_config.format (default). "tool": one tool carrying the schema, tool_choice auto on Claude 5.x (a forced tool_choice is a 400 on Sonnet 5.5) plus a line in the
# system prompt, the answer read from the tool input. Set STRUCTURED_OUTPUT_MODE or pass output_mode= if Bedrock rejects output_config.format.
STRUCTURED_OUTPUT_MODE = os.environ.get("STRUCTURED_OUTPUT_MODE", "format")


def thinking_param(model_id: str, thinking: Any, effort: Optional[str]) -> Optional[Dict[str, Any]]:
    """The `thinking` request field for a caller's wish, or None (send nothing). `thinking` is "off"/False, "on"/"adaptive"/True, or a dict that is sent as given.
    Only Claude 5.x takes the field here; on an older model it is ignored (they do not think unless a budget is set, which v3 never does)."""
    if thinking is None:
        return None
    if isinstance(thinking, dict):
        return dict(thinking)
    if not is_claude5(model_id):
        return None
    if thinking is True or str(thinking).lower() in ("on", "adaptive"):
        return {"type": "adaptive"}
    if thinking is False or str(thinking).lower() == "off":
        if effort and effort not in THINKING_OFF_MAX_EFFORT:
            raise ValueError(f"thinking off needs effort low, medium or high (got {effort!r})")
        if re.search(r"opus-5-5|fable|mythos", model_id):
            raise ValueError(f"thinking cannot be turned off on {model_id}: lower the effort instead")
        return {"type": "between_tools"} if "sonnet-5-5" in model_id else {"type": "disabled"}
    raise ValueError(f"unknown thinking value {thinking!r}")


def format_param(output_format: Dict[str, Any]) -> Dict[str, Any]:
    """output_config.format from a bare JSON schema or an already wrapped {"type": "json_schema", "schema": ...}."""
    if output_format.get("type") == "json_schema" and isinstance(output_format.get("schema"), dict):
        return dict(output_format)
    return {"type": "json_schema", "schema": output_format}


def structured_tool(output_format: Dict[str, Any]) -> Dict[str, Any]:
    return {"name": STRUCTURED_OUTPUT_TOOL, "description": "Return the answer here, as this tool's input.", "input_schema": format_param(output_format)["schema"], "strict": True}


STRUCTURED_TOOL_LINE = f"\n\nAnswer by calling the `{STRUCTURED_OUTPUT_TOOL}` tool exactly once, with the answer as its input. Do not answer in text."


def _apply_structured(body: Dict[str, Any], model_id: str, output_format: Dict[str, Any], mode: str) -> None:
    if mode == "tool":
        body["tools"] = list(body.get("tools") or []) + [structured_tool(output_format)]
        body["tool_choice"] = {"type": "auto"} if is_claude5(model_id) else {"type": "tool", "name": STRUCTURED_OUTPUT_TOOL}
        body["system"] = _append_system(body["system"], STRUCTURED_TOOL_LINE)
    else:
        body.setdefault("output_config", {})["format"] = format_param(output_format)


def _append_system(system: Any, extra: str) -> Any:
    if isinstance(system, str):
        return system + extra
    return list(system) + [{"type": "text", "text": extra.lstrip()}]


def structured_text(res: Dict[str, Any], text: str, mode: str) -> str:
    """The reply text of a structured call: in tool mode the tool input as JSON (the schema is the format), else the text as it came."""
    if mode == "tool":
        for part in res.get("content", []):
            if isinstance(part, dict) and part.get("type") == "tool_use" and part.get("name") == STRUCTURED_OUTPUT_TOOL:
                return json.dumps(part.get("input") or {}, ensure_ascii=False)
    return text


def history_checkpoint(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A copy of `messages` whose LAST block carries a cache checkpoint: the whole conversation so far is a cache read on the next turn of an append-only loop. The caller's list
    is never changed (a marker left on an old turn would use up one of the four checkpoints a request may carry). Thinking blocks cannot carry one: then no marker is added."""
    if not messages:
        return messages
    last = messages[-1]
    content = last.get("content")
    if isinstance(content, str):
        new_content: Any = [{"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}]
    elif isinstance(content, list) and content and isinstance(content[-1], dict) and content[-1].get("type") not in ("thinking", "redacted_thinking"):
        new_content = list(content[:-1]) + [{**content[-1], "cache_control": {"type": "ephemeral"}}]
    else:
        return messages
    return list(messages[:-1]) + [{**last, "content": new_content}]


_client = None


def _bedrock():
    global _client
    if _client is None:
        from botocore.config import Config
        # A long script (12 minutes, ~10k output tokens plus thinking) takes more than botocore's default 60 s to come back in one response: with the default, the call timed
        # out and was retried 5 times (5.5 minutes) before failing the video (2026-11-25). One patient attempt and one retry instead.
        _client = boto3.client("bedrock-runtime", region_name=BEDROCK_REGION, config=Config(read_timeout=int(os.environ.get("LLM_READ_TIMEOUT_S", "420")), connect_timeout=10, retries={"max_attempts": 2, "mode": "standard"}))
        from common import prompt_tap   # R305: the audit's record of each request as sent; off unless a handler armed it for an allow-listed test account (docs/PROMPT_TAP_2026-12-01.md)
        _client = prompt_tap.wrap(_client, estimate_cost)
    return _client


REVIEW_MODEL = os.environ.get("REVIEW_MODEL_ID", "global.anthropic.claude-haiku-5-5")
# The whiteboard self-check's rewrite of failing boards (docs/COST_LEVERS_2026-11-28.md): "" = the script model.
WB_REVIEW_MODEL = os.environ.get("WB_REVIEW_MODEL_ID", "")
WB_REVIEW_EFFORT = os.environ.get("WB_REVIEW_EFFORT", "") or None   # None = the same effort as before (medium); "low" measured worse, not shipped
# Research decides what the video says (owner, 2026-11-25: at least Sonnet 5.5 at medium effort): it follows the script model unless RESEARCH_MODEL_ID overrides it.
RESEARCH_MODEL = os.environ.get("RESEARCH_MODEL_ID", "") or PRIMARY_MODEL
RESEARCH_EFFORT = os.environ.get("RESEARCH_EFFORT", "medium")
SCRIPT_EFFORTS = ("low", "medium", "high", "xhigh", "max")


def script_effort() -> str:
    """R404: the effort of the PRIMARY script calls of planner v3 (the beat sheet `s1`, its repair `s1r`, the section writer `s2`/`s2r` and the outline `s1o`). Default medium (owner decision 2026-11-25).
    Set the environment variable SCRIPT_EFFORT (low, medium, high, xhigh, max) on the plan step's function, or the CDK context `scriptEffort`: read when each call is made, no code change. A value that is
    not one of these is ignored (medium). A cut-off answer is asked again one level lower (`stages._lower`), so `high` retries at medium."""
    v = (os.environ.get("SCRIPT_EFFORT") or "").strip().lower()
    return v if v in SCRIPT_EFFORTS else "medium"


def complete_tools(
    system: str,
    messages: List[Dict[str, Any]],
    tools: List[Dict[str, Any]],
    *,
    max_tokens: int = 900,
    model: Optional[str] = None,
    effort: str = "medium",
    tool_choice: Optional[Dict[str, Any]] = None,
    thinking: Any = None,
    output_format: Optional[Dict[str, Any]] = None,
    cache_history: bool = False,
) -> Tuple[List[Dict[str, Any]], str, Dict[str, Any]]:
    """One turn of a tool-using conversation (Bedrock native tool use). Returns (content blocks, stop_reason, meta{model, tokens, cost_usd}).
    No fallback model: an agent loop that silently changes model half-way is harder to reason about than one that fails and falls back at a higher level.

    Opt-in (Engine v3; omitted = the request is exactly as before): `thinking` ("off" | "on" | a dict, see thinking_param), `output_format` (a JSON schema for the final answer, see
    format_param), `cache_history=True` (a cache checkpoint on the last block of `messages` and the system prompt's CACHE_BREAK honoured, so each turn of an append-only loop reads the
    earlier turns from cache; the meta then also carries cache_read_tokens / cache_write_tokens and the cost counts them)."""
    global _cache_broken
    model_id = model or REVIEW_MODEL
    effort = model_roles.floor_effort(model_id, effort)
    body: Dict[str, Any] = {"anthropic_version": "bedrock-2023-05-31", "max_tokens": model_roles.haiku_max_tokens(model_id, max_tokens, thinking), "system": system_blocks(system, False), "messages": messages, "tools": tools}
    if tool_choice:
        body["tool_choice"] = tool_choice  # {"type": "none"} makes the model answer in text, used for the last turn of a loop
    if is_claude5(model_id):
        body["output_config"] = {"effort": effort}
    else:
        body["temperature"] = 0.2
    th = thinking_param(model_id, thinking, effort)
    if th is not None:
        body["thinking"] = th
    if output_format is not None:
        _apply_structured(body, model_id, output_format, STRUCTURED_OUTPUT_MODE)
    if not cache_history:
        res = json.loads(_bedrock().invoke_model(modelId=model_id, body=json.dumps(body))["body"].read())
    else:
        cached = dict(body, system=system_blocks(system, PROMPT_CACHE and not _cache_broken), messages=history_checkpoint(messages) if PROMPT_CACHE and not _cache_broken else messages)
        if output_format is not None and STRUCTURED_OUTPUT_MODE == "tool":
            cached["system"] = _append_system(cached["system"], STRUCTURED_TOOL_LINE)
        try:
            res = json.loads(_bedrock().invoke_model(modelId=model_id, body=json.dumps(cached))["body"].read())
        except ClientError as e:
            if e.response.get("Error", {}).get("Code", "") == "ValidationException" and "cache" in str(e).lower():
                _cache_broken = True
                logging.warning("PROMPT_CACHE_REJECTED model=%s: %s", model_id, str(e)[:200])
                res = json.loads(_bedrock().invoke_model(modelId=model_id, body=json.dumps(body))["body"].read())
            else:
                raise
    usage = res.get("usage") or {}
    tin, tout = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
    blocks = [b for b in res.get("content", []) if isinstance(b, dict) and b.get("type") in ("text", "tool_use", "thinking", "redacted_thinking")]   # thinking blocks go back unchanged in the next turn of a tool loop
    meta: Dict[str, Any] = {"model": model_id, "tokens_in": tin, "tokens_out": tout, "cost_usd": estimate_cost(model_id, tin, tout)}
    if cache_history:
        _, _, cread, cwrite = usage_of(res)
        meta.update(cache_read_tokens=cread, cache_write_tokens=cwrite, cost_usd=estimate_cost(model_id, tin, tout, cread, cwrite))
    return blocks, str(res.get("stop_reason") or ""), meta


def complete(
    system: str,
    user: str,
    *,
    max_tokens: int = 8000,
    temperature: float = 0.5,
    images: Sequence[bytes] = (),
    model: Optional[str] = None,
    effort: Optional[str] = None,
    thinking: Any = None,
    output_format: Optional[Dict[str, Any]] = None,
    output_mode: Optional[str] = None,
    cache_whole_system: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    """Returns (text, meta{model, tokens_in, tokens_out, cost_usd}). Tries the fallbacks on access/validation errors.

    `images` are JPEG bytes sent before the text as numbered image blocks (Bedrock accepts base64 sources only;
    keep each well under 5 MB: callers send ~512 px thumbnails).

    Opt-in (Engine v3; omitted = the request is exactly as before): `thinking` ("off" | "on" | a dict; "off" is what a one-word answer inside a tiny max_tokens needs on Haiku 5.5, which
    otherwise thinks first and can return nothing), `output_format` (a JSON schema: the reply text is then JSON that matches it) and `output_mode` ("format" or "tool", see
    STRUCTURED_OUTPUT_MODE). The fallback chain applies to both. `cache_whole_system`: a CACHE_BREAK at the very end of the system prompt marks all of it as the cached prefix (see system_blocks).
    """
    blocks: List[Dict[str, Any]] = []
    for n, raw in enumerate(images, start=1):
        blocks.append({"type": "text", "text": f"Image {n}:"})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(raw).decode("ascii")}})
    blocks.append({"type": "text", "text": user})
    def body_for(model_id: str, cache: bool = True) -> str:
        eff = model_roles.floor_effort(model_id, effort or "medium")
        body: Dict[str, Any] = {
            "anthropic_version": "bedrock-2023-05-31", "max_tokens": model_roles.haiku_max_tokens(model_id, max_tokens, thinking),
            "system": system_blocks(system, cache and PROMPT_CACHE and not _cache_broken, cache_whole_system), "messages": [{"role": "user", "content": blocks}],
        }
        if is_claude5(model_id):  # temperature is rejected on 5.x; effort bounds the (adaptive) thinking that counts against max_tokens
            body["output_config"] = {"effort": eff}
        else:
            body["temperature"] = temperature
        th = thinking_param(model_id, thinking, eff)
        if th is not None:
            body["thinking"] = th
        if output_format is not None:
            _apply_structured(body, model_id, output_format, mode)
        return json.dumps(body)

    mode = output_mode or STRUCTURED_OUTPUT_MODE
    last: Exception | None = None
    for model_id in [model or PRIMARY_MODEL] + [m for m in FALLBACK_MODELS if m != (model or PRIMARY_MODEL)]:
        model = model_id
        try:
            try:
                res = json.loads(_bedrock().invoke_model(modelId=model_id, body=body_for(model_id))["body"].read())
            except ClientError as e:
                # a model (or a gateway in front of it) that rejects the cache field must not fail a video: once, without it, and no more caching in this container
                if e.response.get("Error", {}).get("Code", "") == "ValidationException" and "cache" in str(e).lower() and CACHE_BREAK in system:
                    global _cache_broken
                    _cache_broken = True
                    logging.warning("PROMPT_CACHE_REJECTED model=%s: %s", model_id, str(e)[:200])
                    res = json.loads(_bedrock().invoke_model(modelId=model_id, body=body_for(model_id, cache=False))["body"].read())
                else:
                    raise
            text = "".join(p.get("text", "") for p in res.get("content", []) if isinstance(p, dict))
            if output_format is not None:
                text = structured_text(res, text, mode)
            tin, tout, cread, cwrite = usage_of(res)
            return text, {"model": model_id, "tokens_in": tin, "tokens_out": tout, "cache_read_tokens": cread, "cache_write_tokens": cwrite,
                          "cost_usd": estimate_cost(model, tin, tout, cread, cwrite), "stop_reason": res.get("stop_reason")}
        except ClientError as e:
            code = e.response.get("Error", {}).get("Code", "")
            if code in ("AccessDeniedException", "ValidationException", "ResourceNotFoundException", "ModelNotReadyException"):
                logging.warning("model %s unavailable (%s); trying next", model_id, code)
                last = e
                continue
            raise
    raise RuntimeError(f"no usable planning model (last error: {last})")
