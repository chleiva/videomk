"""R424 S0 (docs/MEDIA_SOURCING_FALLBACK_R422.md part 4): what the picture search of ONE beat did, in numbers, so the fallback rate can be seen.

The beat step calls `begin()` before it looks for a picture or a clip and `end()` after; the sourcing code in between (catalog, stock providers, the reviewer, the clip search) calls
`note(source, ...)` with plain numbers. The summary is stored in the beat's media (`media["search"]`) and the timeline step rolls every beat up into the video's `media_stats`
(engine/media_contract.py). Nothing here changes what is searched, chosen or paid: every call is a no-op when no trace is open, and no call can raise.

Shape of a summary (small, JSON, a few hundred characters at most):
    {"att": 3, "src": {"catalog": {"calls": 1, "cands": 3, "best": 0.255, "floor": 0.35, "out": "none"},
                       "openverse": {"calls": 1, "cands": 2}, "unsplash": {"calls": 1, "cands": 0},
                       "review": {"calls": 1, "out": "rejected_all"}},
     "out": "lost", "q": ["indian subcontinent from space"]}
`att` is the number of searches made (one per source call), `out` the final state of the beat's picture: found | lost.
"""
import threading
from typing import Any, Dict, Optional

_local = threading.local()
MAX_QUERIES = 6   # R427: a search with the sourcing waterfall tries up to three variants (the legacy search never wrote more than two)
MAX_SOURCES = 12


def begin() -> Dict[str, Any]:
    """Open a trace for the current thread (replacing any earlier one) and return it."""
    t: Dict[str, Any] = {"att": 0, "src": {}, "q": []}
    _local.t = t
    return t


def bind(t: Optional[Dict[str, Any]]) -> None:
    """Make `t` the trace of the current thread (a worker thread of a gallery shares the beat's trace)."""
    _local.t = t


def current() -> Optional[Dict[str, Any]]:
    return getattr(_local, "t", None)


def note(source: str, *, search: bool = True, **facts: Any) -> None:
    """Record one search (or one check) at `source`. Numbers are summed when `cands`/`calls`, the best score is kept as the highest, other facts keep the last value."""
    try:
        t = current()
        if t is None:
            return
        src = t["src"].get(source)
        if src is None:
            if len(t["src"]) >= MAX_SOURCES:
                return
            src = t["src"][source] = {"calls": 0}
        src["calls"] += 1
        if search:
            t["att"] += 1
        for k, v in facts.items():
            if v is None:
                continue
            if k == "cands":
                src["cands"] = int(src.get("cands", 0)) + int(v)
            elif k == "best":
                src["best"] = round(max(float(src.get("best", v)), float(v)), 3)
            elif isinstance(v, float):
                src[k] = round(v, 3)
            elif isinstance(v, (int, str, bool)):
                src[k] = v if not isinstance(v, str) else v[:40]
    except Exception:   # noqa: BLE001 - a counter never touches a video
        pass


def query(text: str) -> None:
    """Remember a query that was tried (at most MAX_QUERIES, 60 characters each)."""
    try:
        t = current()
        if t is not None and text and text[:60] not in t["q"] and len(t["q"]) < MAX_QUERIES:
            t["q"].append(text[:60])
    except Exception:   # noqa: BLE001
        pass


def end(found: Optional[bool] = None) -> Dict[str, Any]:
    """Close the trace of this thread and return its summary ({} when none was open). `found`: the final state of the picture (written as `out`)."""
    t = getattr(_local, "t", None)
    _local.t = None
    if not t:
        return {}
    out = {"att": t["att"], "src": t["src"], "q": t["q"]}
    if found is not None:
        out["out"] = "found" if found else "lost"
    return out
