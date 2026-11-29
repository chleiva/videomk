"""The planner's checkpoint (R210): a planner stage that failed can be resumed, and everything already paid for is reused.

With planner v2 gone nothing rescues a failed planner run, so the failure path matters. A video whose Plan step failed ("planning" in `failed_stage`) has no stored plan, so the old resume
("continue from the stored plan") could not start. This is what makes it start:

  * Every model call of the planner goes through `stages.Calls`. The checkpoint keeps each ANSWER under the sha256 of the whole request (model, effort, thinking, limit, system prompt, messages,
    schema). A repeated identical request is answered from the checkpoint at no cost; anything different (a stage that was never reached, a stage whose answer was forgotten) is asked as usual.
  * The research (the web agent, the encyclopedia notes) is kept the same way, under the sha256 of its request.
  * When a stage fails, the answers of THAT stage (the same unit and kind: `s2`, `s2r` and `s2r.fixN` of `.sec1.board`, say) are forgotten: a failure that came from reading an answer must not be
    read the same way again. Every earlier stage stays.
  * The object is written after every new answer (best effort, never raises) to `generation/v2/<video>/v3_checkpoint.json`, so a Lambda timeout is resumable too. It lives with the video's other
    working files and goes with them (retry, cancel, delete, account deletion all clear that prefix).

Deterministic, no model call here. A resumed run costs only what was never paid for: `Reply.meta` of a cached answer has cost_usd 0 and `cached` true.
"""
import dataclasses
import hashlib
import json
import logging
import re
import threading
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from .. import research, researcher

VERSION = 1
FILE = "v3_checkpoint.json"
_STAGE = re.compile(r"^s\d+[a-z]?r?")   # the kind of a stage name (s0, s1, s1r, s2, s2r ...); what follows is the unit and the part it belongs to


def key_of(path: str) -> str:
    return path + FILE


def _digest(*parts: Any) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def unit_of(stage: str) -> str:
    """`s2r.sec1.board` -> `.sec1.board`; `s2r.board.fix1` -> `.board.fix1` -> the part up to `.fix`: the stages of one piece of work, whatever their kind."""
    rest = _STAGE.sub("", str(stage or ""), count=1)
    return re.split(r"\.fix\d*|\.retry|\+retry", rest)[0]


class Checkpoint:
    """`load`/`save` are injectable (tests; the handler passes the S3 functions of engine/awsio.py)."""

    def __init__(self, key: str, load: Optional[Callable[[str], Any]] = None, save: Optional[Callable[[str, Any], None]] = None) -> None:
        self.key = key
        self._save = save
        self._lock = threading.Lock()
        self.replies: Dict[str, Dict[str, Any]] = {}
        self.research: Dict[str, Dict[str, Any]] = {}
        self.hits = {"calls": 0, "research": 0, "usd": 0.0}
        self.loaded = False
        if load is not None:
            try:
                data = load(key)
                if isinstance(data, dict) and data.get("v") == VERSION:
                    self.replies, self.research, self.loaded = dict(data.get("replies") or {}), dict(data.get("research") or {}), True
            except Exception:   # noqa: BLE001 - no checkpoint (the first run), or an unreadable one: start clean
                pass

    # ------------------------------------------------------------------------------------------ model answers
    def get(self, stage: str, request: Any) -> Optional[Tuple[str, Dict[str, Any]]]:
        with self._lock:
            hit = self.replies.get(_digest(request))
            if hit is None:
                return None
            self.hits["calls"] += 1
            self.hits["usd"] = round(self.hits["usd"] + float((hit.get("meta") or {}).get("cost_usd") or 0.0), 6)
            return hit["text"], dict(hit.get("meta") or {})

    def put(self, stage: str, request: Any, text: str, meta: Dict[str, Any]) -> None:
        slim = {k: meta[k] for k in ("model", "tokens_in", "tokens_out", "cache_read_tokens", "cache_write_tokens", "cost_usd", "stop_reason") if k in meta}
        with self._lock:
            self.replies[_digest(request)] = {"stage": stage, "text": text, "meta": slim}
        self.flush()

    def forget(self, stage: str) -> int:
        """A stage failed: the answers of its unit (and kinds) are forgotten so they are asked again, not read the same way again."""
        unit = unit_of(stage)
        with self._lock:
            gone = [k for k, v in self.replies.items() if unit_of(v.get("stage", "")) == unit]
            for k in gone:
                del self.replies[k]
        if gone:
            self.flush()
        return len(gone)

    # ------------------------------------------------------------------------------------------ research
    def get_research(self, kind: str, *request: Any) -> Optional[Any]:
        with self._lock:
            hit = self.research.get(_digest(kind, *request))
            if hit is None:
                return None
            self.hits["research"] += 1
            return hit["result"]

    def put_research(self, kind: str, request: Tuple[Any, ...], result: Any) -> None:
        with self._lock:
            self.research[_digest(kind, *request)] = {"kind": kind, "result": result}
        self.flush()

    @contextmanager
    def research_cached(self) -> Iterator["Checkpoint"]:
        """While v3 runs: a research that found something is kept; the same research again is answered from the checkpoint (no search, no read, no model). The two functions are put back always."""
        real_web, real_gather = researcher.research_web, research.gather_notes

        def web(brief: str, *a: Any, **kw: Any) -> Any:
            dec = kw.get("decision")
            req = (brief, kw.get("language"), kw.get("region"), list(getattr(dec, "queries", None) or []), getattr(dec, "topic", ""), dataclasses.asdict(kw["budget"]) if kw.get("budget") else None)
            hit = self.get_research("web", *req)
            if hit is not None:
                r = researcher.Research(**{**hit, "cost_usd": 0.0, "trace": []})
                return r
            r = real_web(brief, *a, **kw)
            if getattr(r, "sources", None) and not getattr(r, "error", ""):
                self.put_research("web", req, {k: v for k, v in dataclasses.asdict(r).items() if k != "trace"})
            return r

        def gather(topic: str, *a: Any, **kw: Any) -> Tuple[str, List[Dict[str, str]]]:
            req = (topic, kw.get("language", "en"))
            hit = self.get_research("gather", *req)
            if hit is not None:
                if kw.get("errors") is not None:
                    kw["errors"].extend(hit.get("errors") or [])
                return hit["notes"], hit["sources"]
            errors: List[Dict[str, Any]] = []
            notes, sources = real_gather(topic, *a, **{**kw, "errors": errors})
            if kw.get("errors") is not None:
                kw["errors"].extend(errors)
            if notes or sources:
                self.put_research("gather", req, {"notes": notes, "sources": sources, "errors": errors})
            return notes, sources

        researcher.research_web, research.gather_notes = web, gather
        try:
            yield self
        finally:
            researcher.research_web, research.gather_notes = real_web, real_gather

    # ------------------------------------------------------------------------------------------ storage
    def flush(self) -> None:
        if self._save is None:
            return
        try:
            with self._lock:
                body = {"v": VERSION, "replies": dict(self.replies), "research": dict(self.research)}
            self._save(self.key, body)
        except Exception:   # noqa: BLE001 - a checkpoint is a convenience: never stops a video
            logging.warning("V3_CHECKPOINT_NOT_SAVED key=%s", self.key)

    def summary(self) -> Dict[str, Any]:
        return {"answers": len(self.replies), "research": len(self.research), "reused_calls": self.hits["calls"], "reused_research": self.hits["research"], "reused_usd": self.hits["usd"],
                "resumed": self.loaded}
