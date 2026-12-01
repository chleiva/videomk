"""R328, the skill pack of the edit director: one JSON file per skill in `skills/` (data, not prose in a prompt).

A skill says when it applies, its preconditions, typical parameters, hard limits (the ones code enforces), the research rule of thumb and its reason, which renderer can do it (`built`, `in_branch`,
`planned`) and a short failure checklist. The director reads the files; the one model call receives the cutaway skills as data. Pure: no AWS, no model.
"""
import json
import os
from typing import Any, Dict, List

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "skills")
REQUIRED = ("id", "title", "applies_when", "preconditions", "params", "hard_limits", "rule_of_thumb", "renderer", "failure_checklist", "director_ops", "sources")
STATUSES = ("built", "in_branch", "planned")
IDS = ("hook", "pacing", "captions", "titles_lower_thirds", "chapters", "cutaway_picture", "cutaway_sketchboard", "callout_chart_timeline", "music_bed", "sound_cleanup", "colour", "reframe", "end_card")
_cache: Dict[str, Any] = {}


def load() -> Dict[str, Dict[str, Any]]:
    """{skill id: skill}. Raises ValueError when a file breaks the contract (a test loads them all)."""
    if "skills" in _cache:
        return _cache["skills"]
    out: Dict[str, Dict[str, Any]] = {}
    for name in sorted(os.listdir(DIR)):
        if not name.endswith(".json") or name.startswith("_"):
            continue
        with open(os.path.join(DIR, name), encoding="utf-8") as fh:
            s = json.load(fh)
        problems = validate(s)
        if problems:
            raise ValueError(f"{name}: {problems}")
        out[s["id"]] = s
    _cache["skills"] = out
    return out


def sources() -> Dict[str, Any]:
    with open(os.path.join(DIR, "_sources.json"), encoding="utf-8") as fh:
        return json.load(fh)["sources"]


def validate(s: Any) -> List[str]:
    if not isinstance(s, dict):
        return ["not an object"]
    errs = [f"missing {k}" for k in REQUIRED if k not in s]
    r = s.get("renderer")
    if not isinstance(r, dict) or r.get("status") not in STATUSES or not r.get("where"):
        errs.append("renderer needs status and where")
    rule = s.get("rule_of_thumb")
    if not isinstance(rule, dict) or not rule.get("rule") or not rule.get("why"):
        errs.append("rule_of_thumb needs rule and why")
    if not s.get("failure_checklist"):
        errs.append("empty failure_checklist")
    return errs


def renderer_of(skill_id: str) -> str:
    return str(load()[skill_id]["renderer"].get("renderer") or "")


def limits(skill_id: str) -> Dict[str, Any]:
    return load()[skill_id]["hard_limits"]


def params(skill_id: str) -> Dict[str, Any]:
    return load()[skill_id]["params"]


def for_model(ids: List[str]) -> List[Dict[str, Any]]:
    """The compact form of some skills that goes into the model call as data: rule, limits and params only."""
    sk = load()
    return [{"id": i, "applies_when": sk[i]["applies_when"], "rule": sk[i]["rule_of_thumb"]["rule"], "limits": sk[i]["hard_limits"], "params": sk[i]["params"]} for i in ids]
