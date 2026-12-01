"""R333: the edit director wired into the live recording path (docs/EDIT_DIRECTOR_R328.md "R333, what is wired").

`engine/handlers/plan_handler._recording_result` calls, when the plans knob `edit_director` is on and the route carries a director block (common/edit_intent.director_of):
  1. `decide`   BEFORE the plan is built: runs the director on the words and the typed wish with the renderers that really exist; its spine (pause and filler cuts, cold open) is what the plan is cut by.
  2. `apply`    AFTER the plan is built and checked: maps the ready operations onto the plan's layers (overlays, chapters, music, cutaways), fetches the pictures of the cutaways (injected, nothing here
                touches the network), and returns what was really delivered, what is missing, and whether the extra-scenes credits and the whole charge are to be returned.
Pure except for the injected `ask`, `fetch_picture`, `put_bytes`. Nothing the director could not render is ever listed as done.
"""
import hashlib
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

from common import edit_finish

from . import cutaways as cw
from . import director

BASE_RENDERERS = ("captions", "loudness", "pause_cut", "colour", "title_overlay", "lower_third", "chapters", "cold_open")   # built: subtitles, levelling, the cut (r326-cut), colour (r326-finish), overlay text, chapters in the share text, the cold open
VISIBLE_DONE = {"cold_open", "pause_tighten", "filler_cut", "captions", "title_overlay", "lower_third", "cutaway"}   # what a person can SEE (colour and sound do not count: they may change nothing)
ASKED_BY = {"cutaway": "illustrate", "music_bed": "music", "cold_open": "cold_open"}
MUSIC_ENERGY_MAX = (2, 3)
MIN_REMOVED_S = 0.2


def ready_renderers(*, cutaways: bool, music: bool, watermark_card: bool = False) -> Set[str]:
    r = set(BASE_RENDERERS)
    if cutaways:
        r.add("picture_cutaway")
    if music:
        r.add("music_bed")
    if watermark_card:
        r.add("closing_card")
    return r


def quote_renderers(director_block: Optional[Dict[str, Any]]) -> Set[str]:
    """What is known at Create and in the quote (no catalogue read there): the cutaway renderer when the block allows it."""
    r = ready_renderers(cutaways=bool((director_block or {}).get("cutaways")), music=False)
    if "picture_cutaway" in r:   # the owner's table (R332, pricing.supplement_credits) is sized for every cutaway kind (worst P90, the board's); only pictures are made today, so the real cost is lower: the quote follows the owner's numbers
        r |= {"board_cutaway", "chart_cutaway"}
    return r


def pick_track(catalog: Sequence[Dict[str, Any]], seed: str) -> Optional[str]:
    """One calm track of the existing music library (engine/library.py catalogue): the lowest energy band that has one, chosen by the seed. None without a catalogue: then no music is made or claimed."""
    for top in MUSIC_ENERGY_MAX:
        pool = sorted([t["id"] for t in catalog or [] if isinstance(t, dict) and t.get("id") and int(t.get("energy") or 3) <= top])
        if pool:
            return pool[int(hashlib.sha256(str(seed).encode()).hexdigest(), 16) % len(pool)]
    return None


def wish_of(route: Dict[str, Any], block: Dict[str, Any]) -> Dict[str, Any]:
    w: Dict[str, Any] = {"spine": "recording", "voice": "own", **(block.get("wish") or {})}
    if not block.get("cutaways"):
        w["illustrate"] = False if w.get("illustrate") is None else w["illustrate"]
    return w


def decide(rec: Dict[str, Any], route: Dict[str, Any], block: Dict[str, Any], *, ask: Optional[cw.Ask], catalog: Sequence[Dict[str, Any]] = (), watermark_card: bool = False,
           screen: Optional[Callable[[str], Any]] = None) -> Dict[str, Any]:
    """-> the EDL. `rec`: recording.json. Captions follow the route (a form with subtitles off gets none)."""
    src = dict(rec.get("source") or {})
    renderers = ready_renderers(cutaways=bool(block.get("cutaways")), music=bool(catalog), watermark_card=watermark_card)
    wish = wish_of(route, block)
    if not block.get("cutaways"):
        renderers -= {"picture_cutaway"}
    edl = director.direct(rec.get("words"), wish, src, renderers, ask=ask if block.get("cutaways") else None, screen=screen)
    if not route.get("captions"):
        edl["ops"] = [o for o in edl["ops"] if o["op"] != "captions"]   # the person's form said no subtitles
        edl["counts"] = director._counts(edl["ops"])
    if not block.get("cutaways"):
        edl["ops"] = [o for o in edl["ops"] if o["op"] != "cutaway"]
        edl["counts"] = director._counts(edl["ops"])
    return edl


def whole_text(text: Any) -> str:
    """R339: overlay text that clean_text will not cut with an ellipsis: whole words up to the cap of a title (edit_finish.MAX_TEXT)."""
    t = " ".join(str(text or "").split())
    cap = edit_finish.MAX_TEXT["title"]
    if len(t) <= cap:
        return t
    return (t[:cap].rsplit(" ", 1)[0] or t[:cap]).rstrip(" ,;:-")


def title_for(text: Any, plan: Dict[str, Any]) -> str:
    """The headline as the card at this frame shows it: whole when it fits two lines, else the longest whole-word start with no dangling little word and no ellipsis."""
    t = whole_text(text)
    try:
        from .. import recording_finish as rf
        fr = plan.get("frame") or {}
        fit = rf.title_fit(t, plan.get("aspect") or fr.get("aspect"), fr.get("resolution"))
        if fit and fit != t:
            fit = director._head(fit, len(fit)) or fit
        return fit or t
    except Exception:   # noqa: BLE001 - the text rules alone then apply
        return t


def _index(spine: Sequence[Dict[str, Any]], t: float) -> int:
    for i, e in enumerate(spine):
        if t < float(e["out_end"]) - 1e-9:
            return i
    return len(spine) - 1


def make_remap(dspine: Sequence[Dict[str, Any]], final: Sequence[Dict[str, Any]]) -> Callable[[float], float]:
    """Director output time -> the plan's output time (the plan put every cut on the frame grid). Entry by entry; identity when the entry counts differ."""
    if not dspine or len(dspine) != len(final):
        return lambda t: float(t)

    def remap(t: float) -> float:
        i = _index(dspine, float(t))
        off = float(t) - float(dspine[i]["out_start"])
        e = final[i]
        return round(min(float(e["out_start"]) + max(0.0, off), float(e["out_end"])), 3)
    return remap


def apply(plan: Dict[str, Any], edl: Dict[str, Any], route: Dict[str, Any], block: Dict[str, Any], *, catalog: Sequence[Dict[str, Any]] = (), seed: str = "",
          fetch_picture: Optional[Callable[[str, str], Optional[Dict[str, Any]]]] = None, put_bytes: Optional[Callable[[str, bytes], None]] = None, key_prefix: str = "") -> Dict[str, Any]:
    """Adds the director's layers to `plan["layers"]` (the plan is already checked: this only adds `overlays`, `chapters`, `music`, `cutaways`) and stores `plan["edl"]`.
    -> {done: [op names really delivered], missing: [asked but not delivered], visible: bool, cutaways: n, cost_usd, free: None|"nothing", refund_supplement: bool, credits: [ledger entries]}"""
    layers = plan["layers"]
    remap = make_remap(edl.get("spine") or [], plan["spine"])
    ops = edl["ops"]
    done: List[str] = []
    wish = block.get("wish") or {}
    cost = 0.0
    if (plan.get("cut") or {}).get("removed_s", 0) >= MIN_REMOVED_S and any(o["op"] == "pause_tighten" and o["status"] == "ready" for o in ops):
        done.append("pause_tighten")
    if any(o["op"] == "filler_cut" and o["status"] == "ready" for o in ops) and (plan.get("cut") or {}).get("removed_s", 0) >= MIN_REMOVED_S:
        done.append("filler_cut")
    if any(o["op"] == "cold_open" and o["status"] == "ready" for o in ops) and len(plan["spine"]) >= 2:
        done.append("cold_open")
    if layers.get("captions"):
        done.append("captions")
    # overlay text (a title or a name): the person's own overlays win
    if not route.get("overlays"):
        ov: List[Dict[str, Any]] = []
        for o in ops:
            if o["status"] != "ready":
                continue
            if o["op"] == "title_overlay":
                ov.append({"kind": "title", "text": title_for(o["params"]["text"], plan), "start_s": remap(o["t0"]), "end_s": remap(o["t1"])})
            elif o["op"] == "chapter_title":   # R339: the card that names a new topic. It was marked ready but never mapped to a layer, so no title was ever drawn
                ov.append({"kind": "title", "text": title_for(o["params"]["title"], plan), "start_s": remap(o["t0"]), "end_s": remap(o["t1"])})
            elif o["op"] == "lower_third":
                ov.append({"kind": "lower_third", "text": o["params"]["name"], "start_s": remap(o["t0"]), "end_s": remap(o["t1"])})
        ov = edit_finish.clean_overlays(ov) or []
        if ov:
            layers["overlays"] = ov
            done.append("title_overlay" if ov[0]["kind"] == "title" else "lower_third")
            for o in ops:   # a chapter card that did not survive the overlay rules (too many, overlapping) is not a delivered card: its op says so
                if o["op"] == "chapter_title" and o["status"] == "ready" and not any(abs(x["start_s"] - remap(o["t0"])) < 0.05 for x in ov):
                    o["status"] = "planned"
    # chapters (the share text), first at 0:00
    for o in ops:
        if o["op"] == "chapter_markers" and o["status"] == "ready":
            marks = [{"start": 0.0 if i == 0 else remap(m["t"]), "title": str(m["title"])[:60]} for i, m in enumerate(o["params"]["chapters"])]
            if len(marks) >= 3:
                layers["chapters"] = marks
                done.append("chapter_markers")
    # music bed from the existing library
    for o in ops:
        if o["op"] == "music_bed" and o["status"] == "ready":
            track = pick_track(catalog, seed)
            if track:
                layers["music"] = {"track": track, "level_db": o["params"]["level_under_voice_db"], "duck_db": o["params"]["duck_db"], "fade_in_s": o["params"]["fade_in_s"], "fade_out_s": o["params"]["fade_out_s"]}
                done.append("music_bed")
    done.append("loudness_normalize")
    # cutaways: pictures only (a board or chart stays planned); a picture that cannot be found is simply not shown
    delivered: List[Dict[str, Any]] = []
    credits: List[Dict[str, Any]] = []
    if fetch_picture and put_bytes and block.get("cutaways"):
        for o in ops:
            if o["op"] != "cutaway" or o["status"] != "ready" or o["params"].get("kind") != "picture":
                continue
            try:
                got = fetch_picture(o["params"]["subject"], o["params"]["subject"])
            except Exception:   # noqa: BLE001 - a picture that cannot be fetched is dropped, never a failed video
                got = None
            if not got or not got.get("jpeg"):
                cost += float((got or {}).get("cost_usd") or 0.0)
                continue
            cost += float(got.get("cost_usd") or 0.0)
            key = f"{key_prefix}cutaway_{len(delivered) + 1}_{hashlib.sha1(got['jpeg']).hexdigest()[:8]}.jpg"
            put_bytes(key, got["jpeg"])
            delivered.append({"t0": remap(o["t0"]), "t1": remap(o["t1"]), "key": key, "subject": o["params"]["subject"]})
            if got.get("entry"):
                credits.append(got["entry"])
        if delivered:
            layers["cutaways"] = delivered
            layers["cutaway_credits"] = credits
            done.append("cutaway")
    plan["edl"] = {k: edl[k] for k in ("schema", "wish", "source", "duration_out", "duration_total", "ops", "skipped", "counts", "cutaways", "guard_added")}
    missing: List[str] = []
    for op, key in ASKED_BY.items():
        if wish.get(key) is True and op not in done:
            missing.append(op)
    visible = any(d in VISIBLE_DONE for d in done)
    sup = int(block.get("supplement") or 0)
    return {"done": done, "missing": missing, "visible": visible, "cutaways": len(delivered), "cost_usd": round(cost, 6), "free": None if visible else "nothing",
            "refund_supplement": sup > 0 and not delivered, "credits": credits}
