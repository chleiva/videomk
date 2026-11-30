"""Experimental looks (R275, docs/EXPERIMENTAL_FEATURES_2026-11-30.md): a look the owner has not signed off yet carries a small "Experimental" tag in the apps.

Label only. Nothing here changes a price, a credit, the planner, a prompt or the flow of Create; the person is never asked anything. The list is the runtime knob
`experimental_looks` (common/plans.KNOBS; `scripts/plans_admin.py config set experimental_looks cartoon`; an empty value removes every label with no app release).

Two places read it, both pure:
  * `capabilities(loc)`: `capabilities.experimental = {"looks": [ids], "label": "Experimental", "notes": {id: one calm line}, "note": the first look's line}`, and
    `experimental: true` on the matching tile of `capabilities.looks.look.options` (see look_choice.capabilities);
  * `of_item(item)`: `experimental: true` in the video record answers (GET .../videos and .../videos/{id}) when the look the video got is in the list.
    The look is read from the record's own `look.applied` (stamped by the planner, so a look picked by "auto" counts); the list is read when the record is READ, so
    taking the label off also takes it off videos already made. No new table, no new policy, no change to the engine.
A read problem on the knob never stops anything: it answers "nothing is experimental" (the label is information).
"""
import logging
from typing import Any, Dict, List, Optional

from common import i18n, plans

logger = logging.getLogger()


def looks(cfg: Optional[Dict[str, Any]] = None) -> List[str]:
    """The look ids marked experimental now (a sorted list, maybe empty). Fails open to the empty list."""
    try:
        raw = (cfg if cfg is not None else plans.config()).get("experimental_looks")
        return [x for x in (raw if isinstance(raw, list) else plans.KNOBS["experimental_looks"][0]) if x in plans.LOOK_IDS]
    except Exception:   # noqa: BLE001 - a label is never a reason to fail a request
        logger.exception("EXPERIMENTAL_LOOKS_READ_FAILED")
        return []


def note(look: str, loc: Optional[str]) -> str:
    """The one calm line shown under the picker while `look` is selected."""
    return i18n.t("cap.experimental.note", loc, look=i18n.t(f"cap.pick.{look}", loc))


def capabilities(loc: Optional[str], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    ids = looks(cfg)
    notes = {x: note(x, loc) for x in ids}
    return {"looks": ids, "label": i18n.t("cap.experimental.label", loc), "notes": notes, "note": notes[ids[0]] if ids else None}


def of_item(item: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`{"experimental": True}` when the look this video got is experimental now, else {} (the field is absent, never false)."""
    lk = item.get("look") if isinstance(item, dict) else None
    applied = lk.get("applied") if isinstance(lk, dict) else None
    return {"experimental": True} if applied and applied in looks(cfg) else {}
