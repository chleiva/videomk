"""A recorded-answer model behind Engine v3's `chat` seam, for tests that need the planner without a model (R210: planner v3 is the only planner). No model, no network, USD 0.00.

`Fake(fx, **over)` replays the answers of a fixture in tests/fixtures/v3 (`fx["s1"][0]` is the beat sheet, `fx["s2"][0]` the scene props): pass it as `chat=` to `engine.v3.director.direct`.
`over[kind]` = callable(kind) -> text, a dict (dumped as JSON) or an Exception (raised) replaces the answer of a kind of call (s0, music, background, small, s1, s1r, s2, s2r). Every call is kept in `calls`."""
import json
import os
from typing import Any, Dict, List

from engine import library
from engine.v3.stages import Reply

HERE = os.path.dirname(__file__)
FX = os.path.join(HERE, "fixtures", "v3")
TRACKS = library.clean_catalog(json.load(open(os.path.join(HERE, "fixtures", "v3_prompts", "music_catalog.json"), encoding="utf-8")))


def fixture(name: str) -> Dict[str, Any]:
    return json.load(open(os.path.join(FX, name + ".json"), encoding="utf-8"))


class Fake:
    def __init__(self, fx: Dict[str, Any], **over: Any) -> None:
        self.fx, self.over, self.calls = fx, over, []

    @staticmethod
    def kind(system: str, thinking: Any, many: bool) -> str:
        for key, k in (("Three small decisions", "s0"), ("background music", "music"), ("moving background", "background")):
            if key in system:
                return k
        if thinking == "off":
            return "small"
        if system.startswith("You fill in the PROPS"):
            return "s2r" if many else "s2"
        return "s1r" if many else "s1"

    def __call__(self, system, messages, *, schema=None, model=None, effort="medium", thinking=None, max_tokens=4000):
        kind = self.kind(system, thinking, len(messages) > 1)
        self.calls.append({"kind": kind, "system": system, "messages": messages})
        if kind in self.over:
            out = self.over[kind](kind)
        elif kind == "s0":
            out = {"language": self.fx["request"].get("language") or "en", "variant": "", "skills": ["explainer-education"], "visual": False}
        elif kind == "music":
            out = {"track": TRACKS[0]["id"]}
        elif kind in ("s1", "s2"):
            out = self.fx[kind][0]
        elif kind in ("s1r", "s2r"):
            out = {"beats": []}
        else:
            out = "{}"
        if isinstance(out, Exception):
            raise out
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        return Reply(text, {"model": model, "cost_usd": 0.0, "tokens_in": 1000, "tokens_out": 500, "cache_read_tokens": 0, "cache_write_tokens": 0, "stop_reason": "end_turn"})

    def of(self, kind: str) -> List[Dict[str, Any]]:
        return [c for c in self.calls if c["kind"] == kind]
