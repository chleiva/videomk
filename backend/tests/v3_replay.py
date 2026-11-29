"""The planner in the pipeline tests (R210): planner v3 is the only planner, and the end-to-end tests (test_engine_e2e and the tests built on its `env`) used to stub `engine.llm.complete` with a
whole plan, which the v2 director read. `install` puts a recorded-answer model behind v3's own seam (`stages.llm_chat`) instead: it asks `llm.complete` (so a test that replaces it with ITS
plan keeps working) and plays that plan back as v3's answers, one stage at a time: the small decisions, the beat sheet, the scene props. No model, no network.

The toy plans of these tests are a few lines long for a length of minutes and say nothing like what their scenes list: the checks of the beat sheet and of the scene props (`stages.sheet_problems`, `length_problems`, the coverage check) are switched off here (the pipeline tests are about the
steps after the plan, and the length checks have their own tests)."""
import json
import re
import types
from typing import Any, Dict, List, Optional

from engine import llm, research
from engine.v3 import stages
from engine.v3.stages import Reply

META = {"model": "m", "cost_usd": 0.01, "tokens_in": 1, "tokens_out": 1, "stop_reason": "end_turn"}


def _kind(system: str, messages: List[Dict[str, Any]], thinking: Any) -> str:
    for key, k in (("Three small decisions", "s0"), ("background music", "music"), ("moving background", "background")):
        if key in system:
            return k
    if system.startswith("You are the head writer"):
        return "s1o"
    if system.startswith("You fill in the PROPS"):
        return "s2"
    if system.startswith("You draw the boards"):
        return "board"
    if thinking == "off":
        return "small"
    return "s1"


class Replay:
    def __init__(self) -> None:
        self.plan: Optional[Dict[str, Any]] = None
        self.answers: Dict[str, Any] = {}   # kind -> the reply text (or an Exception to raise) for the calls a test wants to steer (e.g. "background")

    def _plan(self) -> Dict[str, Any]:
        if self.plan is None:
            text, _ = llm.complete("", "")
            self.plan = json.loads(text)
        return self.plan

    @staticmethod
    def _props(beat: Dict[str, Any]) -> Dict[str, Any]:
        sc = beat.get("scene") or {}
        props = dict(sc.get("props") or {})
        if sc.get("type") == "diagram" and "title" not in props:   # v3's diagram schema asks for a title; the toy plans of v2's days had none
            props["title"] = "Diagram"
        return props

    @staticmethod
    def _sources() -> List[str]:
        """The writer cites the sources it was given (the plan of these tests names none): every source of the notes the test stubbed."""
        try:
            return [s["title"] for s in research.gather_notes("x")[1]]
        except Exception:   # noqa: BLE001
            return []

    def __call__(self, system: str, messages: List[Dict[str, Any]], *, schema: Any = None, model: Optional[str] = None, effort: str = "medium", thinking: Any = None, max_tokens: int = 4000) -> Reply:
        kind = _kind(system, messages, thinking)
        if kind in self.answers:
            ans = self.answers[kind]
            if isinstance(ans, Exception):
                raise ans
            return Reply(ans if isinstance(ans, str) else json.dumps(ans, ensure_ascii=False), dict(META))
        if kind == "s0":
            out: Any = {"language": "en", "variant": "", "skills": ["explainer-education"], "visual": False}
        elif kind in ("s1", "s1o"):
            plan = self._plan()
            if not plan.get("legit", True):
                out = {"legit": False, "reason": plan.get("reason", "")}
            else:
                beats = []
                for b in plan["beats"]:
                    sc = b.get("scene") or {}
                    row = {"narration": b.get("narration") or "", "scene_type": sc.get("type", "title"), "intent": "show it"}
                    for k in ("chapter", "speaker"):
                        if b.get(k):
                            row[k] = b[k]
                    if not b.get("narration"):
                        row["pause"] = {"hold": float(b.get("hold") or 4), "why": b.get("why") or "a pause"}
                    beats.append(row)
                out = {"legit": True, "sources_used": plan.get("sources_used") or self._sources(), "title": plan.get("title"), "description": plan.get("description"), "mood": plan.get("mood"), "theme": plan.get("theme"),
                       "voices": [{"id": k} for k in (plan.get("voices") or {"narrator": {}})], "beats": beats}
        elif kind == "s2":
            plan = self._plan()
            out = {"beats": [{"n": i + 1, "scene_type": (b.get("scene") or {}).get("type", "title"), "props": self._props(b)} for i, b in enumerate(plan["beats"])]}
        elif kind == "music":
            out = {"track": ""}
        else:
            out = {}
        return Reply(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False), dict(META))


def install(monkeypatch) -> Replay:
    replay = Replay()
    monkeypatch.setattr(stages, "llm_chat", replay)
    monkeypatch.setattr(stages, "length_problems", lambda *a, **k: [])
    monkeypatch.setattr(stages, "sheet_problems", lambda *a, **k: [])   # the beat sheet's checks (opening, budgets, the narration saying what a scene lists) have their own tests (test_v3_director)
    monkeypatch.setattr(stages, "sync_mod", types.SimpleNamespace(coverage_problems=lambda pseudo: []))
    return replay
