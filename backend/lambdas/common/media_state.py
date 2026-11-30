"""R285 LAZY MEDIA ANALYSIS (docs/LAZY_MEDIA_ANALYSIS_2026-11-30.md): what the library row of a video says about whether it was READ, and which of many unread videos a request reads.

The row (`m#<id>` of the library table) is the source of truth, atomic and queryable (never S3 object tags). Two optional attributes, written ONLY for items added under the knob `media_analysis_mode` = lazy:
  analysis  {v, at, cost}     v = 0 at add ("not read yet": the file, its facts, a poster and one picture embedding are all there is), 1 once a video made from it has read it (description kept)
  safety    {v, verdict, at, why}   v = the policy version the verdict was given under (knob `media_safety_version`), verdict = verified | refused | unsure, why = the category only (internal, never shown)
A row with NEITHER attribute was added under eager (or before this existed): the safety verdict was given at add, under version 1, so it counts as `verified` at version 1 and nothing is written to it (eager is
byte-for-byte what it always was). Raising `media_safety_version` makes every older verdict stale: the item is read again at its NEXT USE, never earlier.

Pure functions plus three small writes. No model here; the readers are in vidup_analyse.py.
"""
import datetime
import logging
import math
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from botocore.exceptions import ClientError

from common import library as lib

logger = logging.getLogger()

EAGER, LAZY = "eager", "lazy"
VERIFIED, REFUSED, UNSURE, UNREAD = "verified", "refused", "unsure", "unread"
LEGACY_V = 1                 # an item checked at add under eager: the policy of the day was version 1
LOCK_STALE_S = 180           # a read in progress that has not finished in this long is taken as lost (the worker died)
SLOT_S = 6.0                 # = vidup.CLIP_SLOT_S: the screen time a short clip is counted at
SHARE = 0.85                 # = engine.clip_capacity.SHARE: of a video's seconds, pictures may fill this much


# ----------------------------------------------------------------------------- the knobs
def _cfg(cfg: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if cfg is not None:
        return cfg
    from common import plans
    return plans.config()


def mode(cfg: Optional[Dict[str, Any]] = None) -> str:
    try:
        return LAZY if _cfg(cfg).get("media_analysis_mode") == LAZY else EAGER
    except Exception:   # noqa: BLE001 - an unreadable config is today's behaviour
        return EAGER


def lazy(cfg: Optional[Dict[str, Any]] = None) -> bool:
    return mode(cfg) == LAZY


def safety_version(cfg: Optional[Dict[str, Any]] = None) -> int:
    try:
        return max(1, int(_cfg(cfg).get("media_safety_version") or 1))
    except Exception:   # noqa: BLE001
        return 1


def read_factor(cfg: Optional[Dict[str, Any]] = None) -> float:
    try:
        return max(1.0, float(_cfg(cfg).get("lazy_read_factor") or 2.0))
    except Exception:   # noqa: BLE001
        return 2.0


def read_min(cfg: Optional[Dict[str, Any]] = None) -> int:
    try:
        n = _cfg(cfg).get("lazy_read_min")
        return max(0, int(8 if n is None else n))
    except Exception:   # noqa: BLE001
        return 8


# ----------------------------------------------------------------------------- what a row says
def is_lazy_row(row: Optional[Dict[str, Any]]) -> bool:
    return bool(row) and isinstance(row.get("analysis"), dict)


def safety_state(row: Optional[Dict[str, Any]], want_v: int = 1) -> str:
    """verified | refused | unsure | unread for the policy version `want_v`. A verdict given under an older version is `unread` (stale); one given under a NEWER version still counts."""
    if not row:
        return UNREAD
    s = row.get("safety")
    if isinstance(s, dict):
        try:
            v = int(s.get("v") or 0)
        except (TypeError, ValueError):
            v = 0
        verdict = str(s.get("verdict") or "")
        return verdict if v >= int(want_v) and verdict in (VERIFIED, REFUSED, UNSURE) else UNREAD
    if row.get("analysis") is None:   # legacy: the verdict was given at add, under version 1
        return VERIFIED if LEGACY_V >= int(want_v) else UNREAD
    return UNREAD


def analysis_current(row: Optional[Dict[str, Any]]) -> bool:
    """A video made from this item has described it already (nothing left to read for the planner). Legacy items: their description, when one was kept."""
    if not row:
        return False
    a = row.get("analysis")
    if isinstance(a, dict):
        try:
            return int(a.get("v") or 0) >= 1
        except (TypeError, ValueError):
            return False
    return bool(row.get("desc"))


def needs_read(row: Optional[Dict[str, Any]], want_v: int = 1) -> bool:
    """True when using this item would cost a first reading (a safety verdict or a description). Refused and unsure items are NOT unread: they are known, and stay out."""
    st = safety_state(row, want_v)
    if st in (REFUSED, UNSURE):
        return False
    return st == UNREAD or not analysis_current(row)


def known_out(row: Optional[Dict[str, Any]], want_v: int = 1) -> bool:
    return safety_state(row, want_v) in (REFUSED, UNSURE)


# ----------------------------------------------------------------------------- the writes (conditional, idempotent)
def _iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def lazy_add_fields() -> Dict[str, Any]:
    """The attribute a LAZY add writes with the ready row: `analysis.v = 0` (not read yet)."""
    return {"analysis": {"v": 0}}


def record_safety(user: str, mid: str, verdict: str, v: int, why: str = "") -> None:
    """Write the verdict on the item (and release the read lock). A newer or equal version already there is never overwritten by an older one."""
    s = {"v": int(v), "verdict": verdict, "at": _iso(), **({"why": str(why)[:60]} if why else {})}
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET safety = :s REMOVE read_lock",
                                ConditionExpression="attribute_exists(sk) AND (attribute_not_exists(safety.v) OR safety.v <= :v)", ExpressionAttributeValues={":s": s, ":v": int(v)})
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def record_analysis(user: str, mid: str, cost: float) -> None:
    """A video made from the item has read it: `analysis.v = 1`. Only for items that carry the attribute (lazy adds); legacy items are left exactly as they are."""
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET analysis = :a",
                                ConditionExpression="attribute_exists(analysis) AND analysis.v < :one", ExpressionAttributeValues={":a": {"v": 1, "at": _iso(), "cost": __import__("decimal").Decimal(str(round(float(cost), 6)))}, ":one": 1})
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise


def claim_read(user: str, mid: str, now: Optional[float] = None) -> bool:
    """One reader at a time per item (two moments of one video, two videos at once): False when another read is in progress (and not stale)."""
    now = time.time() if now is None else now
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="SET read_lock = :t", ConditionExpression="attribute_exists(sk) AND (attribute_not_exists(read_lock) OR read_lock < :stale)",
                                ExpressionAttributeValues={":t": int(now), ":stale": int(now) - LOCK_STALE_S})
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def release_read(user: str, mid: str) -> None:
    try:
        lib.table().update_item(Key={"user_id": user, "sk": f"m#{mid}"}, UpdateExpression="REMOVE read_lock", ConditionExpression="attribute_exists(sk)")
    except ClientError:
        pass


def sibling_state(user: str, mid: str, row: Dict[str, Any], want_v: int) -> Tuple[str, Optional[Dict[str, Any]]]:
    """The same file under another id of this person (a transient copy and a kept one): its verdict, when it has one, is this item's. -> (state, the sibling's `safety`)."""
    digest = row.get("hash")
    if not digest:
        return UNREAD, None
    ptr = lib.table().get_item(Key={"user_id": user, "sk": f"h#{digest}"}).get("Item")
    other = str((ptr or {}).get("mid") or "")
    if not other or other == mid:
        return UNREAD, None
    sib = lib.table().get_item(Key={"user_id": user, "sk": f"m#{other}"}).get("Item")
    st = safety_state(sib, want_v)
    if st == UNREAD:
        return UNREAD, None
    s = (sib or {}).get("safety")
    return st, (s if isinstance(s, dict) else {"v": LEGACY_V, "verdict": VERIFIED})


# ----------------------------------------------------------------------------- how many unread videos a request reads (input selection in data, not a prompt rule)
def read_budget(minutes: float, cfg: Optional[Dict[str, Any]] = None) -> int:
    """The most UNREAD videos one video of `minutes` reads: what its length can show (minutes x 60 x 0.85 / 6 s a clip) times the knob `lazy_read_factor`, and never fewer than `lazy_read_min`."""
    fit = max(1, int(float(minutes) * 60.0 * SHARE / SLOT_S))
    return max(read_min(cfg), int(math.ceil(fit * read_factor(cfg))))


def _even(items: List[Any], n: int) -> List[Any]:
    """`n` items spread evenly over the list (first and last included when n >= 2): the capture-date spread when the list is sorted by date."""
    if n <= 0 or not items:
        return []
    if n >= len(items):
        return list(items)
    if n == 1:
        return [items[len(items) // 2]]
    return [items[round(i * (len(items) - 1) / (n - 1))] for i in range(n)]


def shortlist(cands: Sequence[Dict[str, Any]], budget: int, scores: Optional[Dict[str, float]] = None) -> Tuple[List[str], List[str]]:
    """Which of the unread videos are read. `cands`: [{id, taken (ISO text or None), pinned}] in the order the person chose them. -> (read, left), both in priority order.
    1 every PINNED item (the person made a choice for it: a start moment or its sound), always, even above the budget;
    2 half of what is left of the budget by how well the picture (embedding) fits the request text, when scores exist;
    3 the rest evenly over the capture dates (so the video is not made of one afternoon).
    Deterministic: ties by the order given. Nothing here calls a model."""
    order = {c["id"]: i for i, c in enumerate(cands)}
    pins = [c["id"] for c in cands if c.get("pinned")]
    rest = [c for c in cands if not c.get("pinned")]
    room = max(0, int(budget) - len(pins))
    if len(rest) <= room:
        return pins + [c["id"] for c in rest], []
    chosen: List[str] = []
    if scores and room:
        n_rel = room // 2
        ranked = sorted((c for c in rest if c["id"] in scores), key=lambda c: (-float(scores[c["id"]]), order[c["id"]]))
        chosen += [c["id"] for c in ranked[:n_rel]]
    left_over = [c for c in rest if c["id"] not in set(chosen)]
    by_date = sorted(left_over, key=lambda c: (str(c.get("taken") or "9999"), order[c["id"]]))
    chosen += [c["id"] for c in _even(by_date, room - len(chosen))]
    read = pins + chosen
    in_read = set(read)
    return read, [c["id"] for c in cands if c["id"] not in in_read]


def relevance_scores(user: str, text: str, ids: Sequence[str], *, embed_text: Optional[Callable[[str], List[float]]] = None, get_vectors: Optional[Callable[[List[str]], Dict[str, List[float]]]] = None) -> Optional[Dict[str, float]]:
    """Cosine of the request text against each video's poster embedding (the one vector it was given at add). None when the text is empty or anything fails: the shortlist then spreads by date alone.
    Costs one text embedding (Cohere Embed v4, an estimated USD 0.00002) and reads vectors from S3 Vectors (no model)."""
    if not str(text or "").strip() or not ids:
        return None
    try:
        if embed_text is None:
            from common import library_search as search
            embed_text = search.embed_text
        q = embed_text(str(text)[:300])
        vecs: Dict[str, List[float]] = {}
        if get_vectors is None:
            def get_vectors(mids: List[str]) -> Dict[str, List[float]]:   # noqa: F811
                out: Dict[str, List[float]] = {}
                keys = {lib.vec_key(user, m): m for m in mids}
                klist = list(keys)
                for i in range(0, len(klist), 100):
                    res = lib.vectors().get_vectors(**lib.vector_target(), keys=klist[i:i + 100], returnData=True)
                    for v in res.get("vectors") or []:
                        data = (v.get("data") or {}).get("float32")
                        if data and v.get("key") in keys:
                            out[keys[v["key"]]] = [float(x) for x in data]
                return out
        vecs = get_vectors(list(ids))
        nq = math.sqrt(sum(x * x for x in q)) or 1.0
        scores: Dict[str, float] = {}
        for m, v in vecs.items():
            nv = math.sqrt(sum(x * x for x in v)) or 1.0
            scores[m] = sum(a * b for a, b in zip(q, v)) / (nq * nv)
        return scores or None
    except Exception:   # noqa: BLE001 - a failed relevance reading is only a weaker shortlist
        logger.warning("LAZY_RELEVANCE_FAILED")
        return None
