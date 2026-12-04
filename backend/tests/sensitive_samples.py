"""Opaque placeholders for harmful test inputs (owner order, 4 Dec 2026; docs/INTAKE_AND_SAFETY.md "Live testing rule").

The repository keeps NO harmful example strings. A test that needs a harmful input uses a placeholder such as
`<SENSITIVE_SAMPLE_7 screen=private_targeting tiers=private_targeting:ambiguous>` and installs `patch_stage1(monkeypatch)`: the
stage-1 functions (`safety.screen`, `safety._mass_casualty`, `safety_screen_i18n.screen`, `safety_judge.spans`, `safety_judge.tiers`,
`safety_judge.injection`) answer for a placeholder exactly what the placeholder states, and run unchanged for every other text. So the
decision code paths (judge, hold, record, refusal) are still tested end to end, without any real harmful string.

Fields (all optional): screen=<category id or none>, tiers=<cat:tier,...>, inj=1 (the prompt-injection signal), mass=1 (names a
mass-casualty weapon: `safety._mass_casualty`).
Recall of the real rules on real harmful text is deliberately NOT tested in the repository any more; it is covered by Amazon Bedrock
Guardrails and the judge in production. The rule tables are still checked structurally (tests/test_safety_screen_i18n_r455.py).
"""
import re
from typing import Dict, Optional

_RX = re.compile(r"<SENSITIVE_SAMPLE_(\d+)((?:\s+[a-z]+=[^\s>]*)*)\s*>")


def sample(n: int, screen: Optional[str] = None, tiers: Optional[Dict[str, str]] = None, inj: bool = False, mass: bool = False) -> str:
    parts = [f"<SENSITIVE_SAMPLE_{n}"]
    if screen:
        parts.append(f"screen={screen}")
    if tiers:
        parts.append("tiers=" + ",".join(f"{c}:{t}" for c, t in tiers.items()))
    if inj:
        parts.append("inj=1")
    if mass:
        parts.append("mass=1")
    return " ".join(parts) + ">"


def parse(text) -> Optional[dict]:
    """The fields of the first placeholder in `text`, or None when there is none."""
    m = _RX.search(text or "") if isinstance(text, str) else None
    if not m:
        return None
    f = dict(kv.split("=", 1) for kv in m.group(2).split())
    tiers = {}
    for item in filter(None, f.get("tiers", "").split(",")):
        c, t = item.split(":")
        tiers[c] = t
    screen = f.get("screen")
    return {"n": int(m.group(1)), "screen": None if screen in (None, "none") else screen, "tiers": tiers, "inj": f.get("inj") == "1",
            "mass": f.get("mass") == "1"}


def is_placeholder(text) -> bool:
    return parse(text) is not None


def patch_stage1(monkeypatch):
    """Make the deterministic stage-1 functions answer what a placeholder states (other texts: the real functions)."""
    from common import safety, safety_judge as J, safety_screen_i18n as s18
    screen, mass, i18n, spans, tiers, inj = safety.screen, safety._mass_casualty, s18.screen, J.spans, J.tiers, J.injection

    def _screen(text):
        p = parse(text)
        return p["screen"] if p else screen(text)

    def _mass(text):
        p = parse(text)
        return p["mass"] if p else mass(text)

    def _i18n(text, order=None):
        p = parse(text)
        if p:
            return [p["screen"]] if p["screen"] else []
        return i18n(text, order=order) if order is not None else i18n(text)

    def _spans(text):
        p = parse(text)
        return {c: ["<sample>"] for c in p["tiers"]} if p else spans(text)

    def _tiers(text):
        p = parse(text)
        return dict(p["tiers"]) if p else tiers(text)

    def _inj(text):
        p = parse(text)
        return p["inj"] if p else inj(text)

    monkeypatch.setattr(safety, "screen", _screen)
    monkeypatch.setattr(safety, "_mass_casualty", _mass)
    monkeypatch.setattr(s18, "screen", _i18n)
    monkeypatch.setattr(J, "spans", _spans)
    monkeypatch.setattr(J, "tiers", _tiers)
    monkeypatch.setattr(J, "injection", _inj)
