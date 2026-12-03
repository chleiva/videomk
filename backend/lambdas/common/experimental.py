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


def cutouts(cfg: Optional[Dict[str, Any]] = None) -> List[str]:
    """R360: the person cut-out modes (`edit.cutout`: key, person) that carry the Experimental label now (the knob `experimental_cutouts`, default `person`: hair is weak). Fails open to the empty list."""
    try:
        raw = (cfg if cfg is not None else plans.config()).get("experimental_cutouts")
        return [x for x in (raw if isinstance(raw, list) else plans.KNOBS["experimental_cutouts"][0]) if x in ("key", "person")]
    except Exception:   # noqa: BLE001 - a label is never a reason to fail a request
        logger.exception("EXPERIMENTAL_CUTOUTS_READ_FAILED")
        return []


def cutout_is(mode: Any, cfg: Optional[Dict[str, Any]] = None) -> bool:
    """True when this cut-out mode carries the label (`person` by default, never `key`)."""
    return mode in cutouts(cfg)


def note(look: str, loc: Optional[str]) -> str:
    """The one calm line shown under the picker while `look` is selected."""
    return i18n.t("cap.experimental.note", loc, look=i18n.t(f"cap.pick.{look}", loc))


def capabilities(loc: Optional[str], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    ids = looks(cfg)
    notes = {x: note(x, loc) for x in ids}
    cuts = cutouts(cfg)
    return {"looks": ids, "label": i18n.t("cap.experimental.label", loc), "notes": notes, "note": notes[ids[0]] if ids else None,
            **({"cutouts": cuts, "cutout_note": i18n.t("cap.experimental.cutout_note", loc)} if cuts else {})}


def features_of_item(item: Any, cfg: Optional[Dict[str, Any]] = None) -> List[str]:
    """R412 (docs/EXPERIMENTAL_REFUND_AUDIT_R412.md): the experimental features this video REALLY used, read from its own record (never from a client). Ids, in this order:
      * the look it got (`look.applied`, stamped by the planner) when that look is in `experimental_looks` -> the look id (`cartoon`);
      * `cutout_person` / `cutout_key`: the person cut-out line was charged (`edit_cutout_mode`) in a mode the knob `experimental_cutouts` lists, and was not returned (`edit_scenes_refunded`);
      * `dub`: a second voice was routed (`edit_route.dub`), the knob `dub_experimental` is on, and the voice line was not returned (`edit_dub_refunded`);
      * `soften`: "Soften skin" was routed (`edit_route.soften`; always Experimental, `edit_fields.soften_capability`).
    Empty when none. A read problem answers empty (nothing is offered)."""
    try:
        if not isinstance(item, dict):
            return []
        out: List[str] = []
        lk = item.get("look")
        applied = lk.get("applied") if isinstance(lk, dict) else None
        if applied and applied in looks(cfg):
            out.append(str(applied))
        mode = item.get("edit_cutout_mode")
        if mode and cutout_is(mode, cfg) and not item.get("edit_scenes_refunded"):
            out.append(f"cutout_{mode}")
        route = item.get("edit_route") if isinstance(item.get("edit_route"), dict) else {}
        c = cfg if cfg is not None else plans.config()
        if route.get("dub") and not item.get("edit_dub_refunded") and c.get("dub_experimental", plans.KNOBS["dub_experimental"][0]) is True:
            out.append("dub")
        if route.get("soften") is True:
            out.append("soften")
        return out
    except Exception:   # noqa: BLE001 - information only
        logger.exception("EXPERIMENTAL_FEATURES_READ_FAILED")
        return []


_NAME_KEYS = {"cutout_person": "cap.cutout.title", "cutout_key": "cap.cutout.title", "dub": "cap.dub.title", "soften": "cap.soften.title"}


def feature_name(fid: str, loc: Optional[str]) -> str:
    """The feature's name in the person's language, from the catalog the pickers already use ("Cartoon", "Person cut-out", "Second voice", "Soften skin")."""
    return i18n.t(_NAME_KEYS.get(fid) or f"cap.pick.{fid}", loc)


def names_text(features: List[str], loc: Optional[str]) -> str:
    """"A", "A and B", "A, B and C" (Spanish "y"): the named features, no duplicates (key and person cut-out share one name)."""
    names: List[str] = []
    for f in features:
        n = feature_name(f, loc)
        if n not in names:
            names.append(n)
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " " + i18n.t("xref.and", loc) + " " + names[-1]


def of_item(item: Dict[str, Any], cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`{"experimental": True}` when this video used an experimental feature (the look it got, the person cut-out, a second voice, Soften skin), else {} (the field is absent, never false)."""
    return {"experimental": True} if features_of_item(item, cfg) else {}


# ----------------------------------------------------------------------------- R278: Auto never picks an experimental look unless the request asks for it
HOLDABLE = ("whiteboard", "cartoon")   # "auto" is not a look the planner picks and "real" is never held back


def asked_looks(prompt: Any, read: Optional[Dict[str, Any]] = None) -> List[str]:
    """The looks the person's own words ask for, from the one reading the product has (`common/looks.wishes` plus the request check's `look` reading, the same pair `looks.resolve` uses):
    `whiteboard`; `real`. Any supported language the two readers know (English, Spanish).
    R323 (owner, 1 Dec 2026): NEVER `cartoon`. The cartoon look is selected in the form (`chose`); a cartoon or characters wish in words or in the request check's reading asks for
    nothing here, so it never lifts the hold on cartoon."""
    from common import looks as _looks

    w = _looks.wishes(prompt)
    if read and read.get("wish") in ("whiteboard", "real") and "real" not in w:
        w = w + [read["wish"]]
    out: List[str] = []
    for look in w:
        if look in ("whiteboard", "real") and look not in out:
            out.append(look)
    return out


def chose(options: Optional[Dict[str, Any]]) -> bool:
    """True when the person made the look choice themselves in the request: the picker (`look`, `cast`, `extras`), the older `style` real/whiteboard/cartoon, or a presenter by name."""
    from common import look_choice

    o = options or {}
    if look_choice.from_legacy(o) or o.get("style") in ("cartoon", "real", "whiteboard") or o.get("cast") or o.get("extras") or o.get("ingredients"):
        return True
    return isinstance(o.get("presenter"), str) and o["presenter"] not in ("", "auto", "none")


def auto_hold(prompt: Any, options: Optional[Dict[str, Any]] = None, cfg: Optional[Dict[str, Any]] = None, read: Optional[Dict[str, Any]] = None) -> List[str]:
    """R278 (owner, 30 Nov 2026: "If the request explicitly asks for cartoon mode, yes. If not, don't auto pick it, because it is at the moment experimental"): the experimental looks the
    planner must NOT be offered for this request when the style is Auto. It is DATA for the planner (`options["auto_hold"]`, read by engine/art_direction.candidates), never a prompt rule.
    Empty when: the knob `experimental_looks` is empty (today's behaviour), the person chose a look in the picker or by name (nothing changes), or the words ask for that look. A look the words
    ask for is offered as before; the director still decides whether it suits the topic (a serious topic keeps its real pictures). R323: the words can ask for the whiteboard only; cartoon
    stays held whatever the request says (and Auto never offers it in any case: R319)."""
    try:
        if chose(options):
            return []
        held = [x for x in looks(cfg) if x in HOLDABLE]
        if not held:
            return []
        said = asked_looks(prompt, read)
        return [x for x in held if x not in said]
    except Exception:   # noqa: BLE001 - never stop a video over this; the knob's own default then applies at the engine (nothing held)
        logger.exception("EXPERIMENTAL_AUTO_HOLD_FAILED")
        return []
