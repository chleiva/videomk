"""Chunk plan with ownership, a stable key per (source, stage, window, parameters), and resumable per-chunk results (the Step Functions Map of the `lv` stack, slice 2).

A chunk is the window one worker analyses: `start`..`end` (the span, which begins `overlap` seconds early so a cut near a join is seen whole by one of the two neighbours) and the stretch it OWNS:
`own_start`..`own_end`, whose borders are the middle of each overlap. A result for an event inside a chunk's own stretch is the one that counts; the neighbour's copy of the same event is dropped (see scenes.merge_chunk_cuts).
`fingerprint_file` is a cheap identity of a local file (size + four sampled blocks; for an S3 object the caller passes its ETag and version instead). `chunk_key` hashes (fingerprint, stage, pipeline version, parameters, window)
into the name of the chunk's result file, so a retry finds what is finished and skips it, and a changed parameter or a different file never reuses a stale result. Everything here is pure or touches only the store.
"""
import hashlib
import json
import os
import tempfile
from typing import Any, Callable, Dict, List, Optional, Sequence

from lv import media

PIPELINE_VERSION = "lv2"


def plan_chunks(duration: float, size: float = media.CHUNK_S, overlap: float = media.CHUNK_OVERLAP_S, start: float = 0.0) -> List[Dict[str, Any]]:
    """[{index, start, end, own_start, own_end}] covering start..start+duration (R227: `start` is the beginning of a trim, source seconds; 0 = the whole file). own_end of a chunk == own_start of the next (the middle of
    their overlap); first own_start = start, last own_end = start + duration. Nothing lies outside that range."""
    spans = media.shifted_spans(duration, size, overlap, start)
    end = float(start) + float(duration)
    out: List[Dict[str, Any]] = []
    for i, (a, b) in enumerate(spans):
        out.append({"index": i, "start": round(a, 3), "end": round(b, 3), "own_start": round(float(start), 3) if i == 0 else None, "own_end": round(end, 3) if i == len(spans) - 1 else None})
    for i in range(len(out) - 1):
        # the next span starts at out[i+1].start, the previous ends at out[i].end: the overlap is between them
        mid = round((out[i + 1]["start"] + out[i]["end"]) / 2.0, 3)
        out[i]["own_end"], out[i + 1]["own_start"] = mid, mid
    return out


def owner_index(chunks: Sequence[Dict[str, Any]], t: float) -> int:
    """The chunk that owns time t (the last chunk owns its end)."""
    for c in chunks:
        if t < c["own_end"] - 1e-9 or c is chunks[-1]:
            return int(c["index"])
    return 0


def fingerprint_file(path: str, block: int = 1 << 20) -> str:
    """sha256 over the size and four 1 MB blocks (start, one third, two thirds, end). A 20 GB file costs 4 MB of reads. Not a security hash: it tells two different uploads apart."""
    size = os.path.getsize(path)
    h = hashlib.sha256(str(size).encode())
    with open(path, "rb") as f:
        for off in sorted({0, size // 3, (2 * size) // 3, max(0, size - block)}):
            f.seek(off)
            h.update(f.read(block))
    return h.hexdigest()[:32]


def chunk_key(fingerprint: str, stage: str, chunk: Dict[str, Any], params: Optional[Dict[str, Any]] = None, version: str = PIPELINE_VERSION) -> str:
    """Name of a chunk's result: stable for the same file, stage, version, parameters and window; different for any change of one of them. 40 hex characters."""
    doc = {"fp": fingerprint, "stage": stage, "v": version, "p": params or {}, "w": [round(float(chunk["start"]), 3), round(float(chunk["end"]), 3)]}
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:40]


class MemoryStore:
    """Same interface as LocalStore (get/put/has); S3 gets the same three methods in the `lv` stack."""

    def __init__(self) -> None:
        self.data: Dict[str, Any] = {}

    def get(self, key: str) -> Optional[Any]:
        return json.loads(json.dumps(self.data[key])) if key in self.data else None

    def put(self, key: str, obj: Any) -> None:
        self.data[key] = json.loads(json.dumps(obj))

    def has(self, key: str) -> bool:
        return key in self.data


class LocalStore:
    """One JSON file per key under a directory; written to a temporary file and renamed, so a worker killed mid-write never leaves a half result that a retry would trust."""

    def __init__(self, root: str) -> None:
        self.root = root
        os.makedirs(root, exist_ok=True)

    def _p(self, key: str) -> str:
        return os.path.join(self.root, key + ".json")

    def has(self, key: str) -> bool:
        return os.path.exists(self._p(key))

    def get(self, key: str) -> Optional[Any]:
        try:
            with open(self._p(key)) as f:
                return json.load(f)
        except (OSError, ValueError):
            return None

    def put(self, key: str, obj: Any) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.root, suffix=".tmp")
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f)
        os.replace(tmp, self._p(key))


def run_chunks(chunks: Sequence[Dict[str, Any]], fn: Callable[[Dict[str, Any]], Any], store: Any, fingerprint: str, stage: str, params: Any = None,
               version: str = PIPELINE_VERSION) -> Dict[str, Any]:
    """Result of `fn(chunk)` for every chunk, in order; a chunk whose key is already in the store is not computed. If fn raises, the chunks done so far stay in the store (a retry resumes after them) and the error goes up.
    `params` is a dict (the same for every chunk) or a function chunk -> dict (a parameter that differs per chunk, such as its language: changing one chunk's parameter recomputes only that chunk).
    Returns {results, computed: [indexes], skipped: [indexes], keys}."""
    results: List[Any] = []
    computed: List[int] = []
    skipped: List[int] = []
    keys: List[str] = []
    for c in chunks:
        k = chunk_key(fingerprint, stage, c, params(c) if callable(params) else params, version)
        keys.append(k)
        got = store.get(k) if store is not None else None
        if got is not None:
            skipped.append(c["index"])
            results.append(got)
            continue
        r = fn(c)
        if store is not None:
            store.put(k, r)
        computed.append(c["index"])
        results.append(r)
    return {"results": results, "computed": computed, "skipped": skipped, "keys": keys}
