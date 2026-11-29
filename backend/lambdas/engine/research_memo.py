"""A request that falls back from planner v3 to v2 does not pay for its research twice (R198, docs/COST_CAP_AND_FALLBACK_2026-11-29.md).

v3 researches first (the web agent once for the whole video, then once per section of a long one; or the encyclopedia) and writes second; when a writing stage fails the request is handed to v2's
director, which used to start again from the research: the 12-minute QA video of 29 November paid for 8 sections of web research twice (c_research 0.389, about half of it thrown away).

The memo sits on the two research FUNCTIONS (`researcher.research_web`, `research.gather_notes`), not inside v2's director (which stays byte-identical, tests/test_v3_director.py): while v3 runs
(`recording`) every research that found something is kept; while v2 runs (`replaying`) a research the memo can answer is answered from it instead of being paid for again.

Matching is deterministic and conservative:
  * the same text and language (v3 and v2 both research the request itself with the request's own words): the kept result is returned;
  * a section of a long video (v2's outline is written again and is not the same as v3's): the kept result of the section whose title, goal and search words share the most words with it (not
    counting the words of the request itself), when they share at least MIN_SHARED and a Jaccard score of MIN_JACCARD; every kept result answers at most one request;
  * nothing matches: the research is made and paid as before. A failed research (no source found) is never kept.
One video is made per process at a time (as the policies' scopes assume), so the two functions are replaced for the duration of a `with` block and always restored.
"""
import re
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import research, researcher

MIN_SHARED, MIN_JACCARD = 1, 0.10
_WORD = re.compile(r"\w{3,}", re.UNICODE)


class ResearchMemo:
    def __init__(self, prompt: str = "") -> None:
        self.prompt = str(prompt or "")
        self._skip = self._words(self.prompt)
        self._lock = threading.Lock()
        self._kept: List[Dict[str, Any]] = []
        self.reused = {"web": 0, "gather": 0, "usd": 0.0}

    @staticmethod
    def _words(*texts: Any) -> set:
        return {w.lower() for t in texts for w in _WORD.findall(str(t or ""))}

    def _distinct(self, *texts: Any) -> set:
        return self._words(*texts) - self._skip

    def keep(self, kind: str, text: str, language: str, extra: Any, result: Any) -> None:
        with self._lock:
            self._kept.append({"kind": kind, "text": str(text or "").strip(), "language": language, "words": self._distinct(text, extra), "result": result, "used": False})

    def claim(self, kind: str, text: str, language: str, extra: Any = "") -> Optional[Any]:
        """The kept result that answers this research, or None. Each kept result is handed out once."""
        text = str(text or "").strip()
        with self._lock:
            free = [e for e in self._kept if e["kind"] == kind and e["language"] == language and not e["used"]]
            hit = next((e for e in free if e["text"] == text), None)
            if hit is None:
                mine = self._distinct(text, extra)
                best, best_score = None, 0.0
                for e in free:
                    shared = len(mine & e["words"])
                    score = shared / len(mine | e["words"]) if (mine | e["words"]) else 0.0
                    if shared >= MIN_SHARED and score >= MIN_JACCARD and score > best_score:
                        best, best_score = e, score
                hit = best
            if hit is None:
                return None
            hit["used"] = True
            self.reused[kind] += 1
            if kind == "web":
                self.reused["usd"] = round(self.reused["usd"] + float(getattr(hit["result"], "cost_usd", 0.0) or 0.0), 6)
            return hit["result"]

    def summary(self) -> Dict[str, Any]:
        return {**self.reused, "kept": len(self._kept)}

    # ----------------------------------------------------------------------------------------------- the two functions
    @contextmanager
    def recording(self) -> Iterator["ResearchMemo"]:
        """v3's attempt: whatever the research functions find is kept (and returned unchanged)."""
        real_web, real_gather = researcher.research_web, research.gather_notes

        def web(brief: str, *a: Any, **kw: Any) -> Any:
            r = real_web(brief, *a, **kw)
            if getattr(r, "sources", None):
                dec = kw.get("decision")
                self.keep("web", brief, kw.get("language"), " ".join(getattr(dec, "queries", None) or []), r)
            return r

        def gather(topic: str, *a: Any, **kw: Any) -> Tuple[str, List[Dict[str, str]]]:
            errors: List[Dict[str, Any]] = []
            out = real_gather(topic, *a, **{**kw, "errors": errors})
            if kw.get("errors") is not None:
                kw["errors"].extend(errors)
            notes, sources = out
            if notes or sources:
                self.keep("gather", topic, kw.get("language"), "", (notes, sources, errors))
            return out

        researcher.research_web, research.gather_notes = web, gather
        try:
            yield self
        finally:
            researcher.research_web, research.gather_notes = real_web, real_gather

    @contextmanager
    def replaying(self) -> Iterator["ResearchMemo"]:
        """v2's attempt after v3 failed: a research the memo can answer is not made (nor paid) again; anything else runs as always."""
        real_web, real_gather = researcher.research_web, research.gather_notes

        def web(brief: str, *a: Any, **kw: Any) -> Any:
            dec = kw.get("decision")
            hit = self.claim("web", brief, kw.get("language"), " ".join(getattr(dec, "queries", None) or []))
            return hit if hit is not None else real_web(brief, *a, **kw)

        def gather(topic: str, *a: Any, **kw: Any) -> Tuple[str, List[Dict[str, str]]]:
            hit = self.claim("gather", topic, kw.get("language"))
            if hit is None:
                return real_gather(topic, *a, **kw)
            notes, sources, errors = hit
            if kw.get("errors") is not None:
                kw["errors"].extend(errors)
            return notes, sources

        researcher.research_web, research.gather_notes = web, gather
        try:
            yield self
        finally:
            researcher.research_web, research.gather_notes = real_web, real_gather
