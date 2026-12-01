"""The main stack's side of the video digest (R247, docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md): ONE direct invoke of the digest stack's API function per operation, the mirror of `lv/credits.py` (which is how the lv stack calls the
launcher). For the planner / launcher functions that understand a person's sources before a video is planned. No credits are touched by the digest: the real cost of each digest comes back as `cost` (c_digest) for the CALLER to
attribute to the video row.

    from common import digest_client
    r = digest_client.start(user_id, [{"ref": "V1", "library_item_id": id}, {"ref": "V2", "upload_id": up}])   # up to 500; every source answers on its own (R314: `"words": True` on a source keeps its spoken words)
    r = digest_client.status(user_id, [d["digest_id"] for d in r["results"] if "digest_id" in d])               # poll
    r = digest_client.get(user_id, ids, inline=True, max_tokens=900)                                              # the digests, cut to the planner's budget

The function name is the environment variable DIGEST_FUNCTION (`videomk-<stage>-lvd-api`); the calling function's ROLE must be in the stack's `lvdCallers` (the API's resource policy lets only those roles call it). An unset name,
an unreachable function or an answer that is not the contract's is `DigestUnavailable`: the caller carries on WITHOUT the digest (the producer then plans from what it has) and never fails the video for it.
"""
import json
import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger()


class DigestUnavailable(Exception):
    pass


def enabled() -> bool:
    return bool(os.environ.get("DIGEST_FUNCTION"))


def _invoke(payload: Dict[str, Any], client: Any = None) -> Dict[str, Any]:
    name = os.environ.get("DIGEST_FUNCTION", "")
    if not name:
        raise DigestUnavailable("DIGEST_FUNCTION is not set")
    if client is None:
        import boto3
        client = boto3.client("lambda")
    try:
        r = client.invoke(FunctionName=name, InvocationType="RequestResponse", Payload=json.dumps(payload).encode("utf-8"))
    except Exception as e:   # noqa: BLE001
        raise DigestUnavailable(f"the digest function could not be called: {type(e).__name__}") from e
    body = r["Payload"].read().decode("utf-8") if hasattr(r.get("Payload"), "read") else str(r.get("Payload"))
    if r.get("FunctionError"):
        raise DigestUnavailable("digest error: " + body[:200])
    try:
        out = json.loads(body)
    except ValueError:
        raise DigestUnavailable("the digest function answered with something that is not JSON")
    if not isinstance(out, dict) or "ok" not in out:
        raise DigestUnavailable("the digest function answered with something that is not the contract's")
    return out


def start(user_id: str, sources: List[Dict[str, Any]], client: Any = None) -> Dict[str, Any]:
    return _invoke({"op": "start", "user_id": user_id, "sources": sources}, client)


def status(user_id: str, digest_ids: List[str], client: Any = None) -> Dict[str, Any]:
    return _invoke({"op": "status", "user_id": user_id, "digest_ids": digest_ids}, client)


def get(user_id: str, digest_ids: List[str], *, inline: bool = False, max_moments: Optional[int] = None, max_tokens: Optional[int] = None, words: bool = False, client: Any = None) -> Dict[str, Any]:
    """`words` (R314, with `inline`, at most 4 ids): each ready digest that was started with `words: true` on its source also answers `words` (schema vmk.words.v1: every spoken word with its times)."""
    p: Dict[str, Any] = {"op": "get", "user_id": user_id, "digest_ids": digest_ids}
    if words:
        p["words"] = True
    if inline:
        p["inline"] = True
    if max_moments:
        p["max_moments"] = int(max_moments)
    if max_tokens:
        p["max_tokens"] = int(max_tokens)
    return _invoke(p, client)


def estimate(user_id: str, sources: List[Dict[str, Any]], client: Any = None) -> Dict[str, Any]:
    return _invoke({"op": "estimate", "user_id": user_id, "sources": sources}, client)


def purge(user_id: str, *, ref: Optional[str] = None, digest_ids: Optional[List[str]] = None, all: bool = False, client: Any = None) -> Dict[str, Any]:
    p: Dict[str, Any] = {"op": "purge", "user_id": user_id}
    if all:
        p["all"] = True
    elif ref:
        p["ref"] = ref
    elif digest_ids:
        p["digest_ids"] = digest_ids
    return _invoke(p, client)
