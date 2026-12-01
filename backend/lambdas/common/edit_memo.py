"""R314: the request check's reading of the EDIT INTENT of one request, remembered for half an hour, so that the quote and Create agree on the route (and so on the length and the price).

Why: the route of a recording-led request comes from a model's reading of the request (`common/intake.py`, `edit`), and the QUOTE makes no model call (owner rule R182: it runs on every change of the form). The
length of a recording-led video is the recording's own, so a quote that does not know the route shows the price of a short story video and Create would then answer 409 `price_changed` every time. The first
reading of a request (the question step, or Create's own gate) is kept here; the quote reads it, and Create uses the SAME reading for the same words, so the number the person saw is the number charged.

One row per (person, words) in the usage table: {user_id: "edit:<user>", day: sha1 of the words, edit: the TYPED object as compact JSON ("null" when the request says nothing about editing), ttl}. No words are
stored, only their hash; the object is `edit_intent.clean`ed on the way in and on the way out. Never raises: with no memo the quote prices today's video and Create reads the request itself.
"""
import hashlib
import json
import logging
import time
from typing import Any, Dict, Optional, Tuple

from common import edit_intent

logger = logging.getLogger()
TTL_S = 1800
PROMPT_CHARS = 1500   # the quote sends at most this much of the request (the apps cut it there): the hash is of the same part


def key_of(user: str, prompt: Any) -> Dict[str, str]:
    words = " ".join(str(prompt or "").split()).lower()[:PROMPT_CHARS]
    return {"user_id": f"edit:{user}", "day": hashlib.sha1(words.encode("utf-8")).hexdigest()}


def _table() -> Any:
    from common import usage
    return usage._table()


def put(user: str, prompt: Any, edit: Any, *, now: Optional[float] = None, table: Any = None, overwrite: bool = False) -> None:
    """Keeps the reading (also "nothing asked": None) unless one is already kept for these words (the FIRST reading stands until it expires). `overwrite` (R338): the person's ANSWERS to the questions
    change the reading on purpose, so that one replaces it."""
    n = int(time.time() if now is None else now)
    try:
        item = {**key_of(user, prompt), "edit": json.dumps(edit_intent.clean(edit), separators=(",", ":")), "until": n + TTL_S, "ttl": n + TTL_S + 3600}
        if overwrite:
            (table or _table()).put_item(Item=item)
            return
        (table or _table()).put_item(Item=item, ConditionExpression="attribute_not_exists(user_id) OR #u < :now", ExpressionAttributeNames={"#u": "until"}, ExpressionAttributeValues={":now": n})
    except Exception as e:   # noqa: BLE001
        if getattr(e, "response", {}).get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            logger.warning("EDIT_MEMO_NOT_WRITTEN %s", type(e).__name__)


def get(user: str, prompt: Any, *, now: Optional[float] = None, table: Any = None) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """(a reading is kept for these words, the reading). (False, None) when none is kept, it expired, or it cannot be read."""
    n = int(time.time() if now is None else now)
    try:
        it = (table or _table()).get_item(Key=key_of(user, prompt)).get("Item")
        if not it or int(it.get("until") or 0) < n:
            return False, None
        return True, edit_intent.clean(json.loads(str(it.get("edit") or "null")))
    except Exception as e:   # noqa: BLE001
        logger.warning("EDIT_MEMO_NOT_READ %s", type(e).__name__)
        return False, None


def settle(user: str, prompt: Any, read: bool, edit: Any, *, now: Optional[float] = None, table: Any = None) -> Optional[Dict[str, Any]]:
    """What Create uses: the reading kept for these words when there is one (the one the quote priced); else Create's own (`read`: its check answered), which is then kept; else None."""
    kept, memo = get(user, prompt, now=now, table=table)
    if kept:
        return memo
    if read:
        put(user, prompt, edit, now=now, table=table)
        return edit_intent.clean(edit)
    return None
