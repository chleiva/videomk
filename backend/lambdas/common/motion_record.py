"""R530 (dynamic motion v2, item 4): the "what we did" line of the dynamic motion style in the delivery record (common/delivery.py), from the REAL counts of the plan's scenes
(engine/dynamic_scope.py, the same families the renderer uses). Pure: no model, no AWS. Calm (or no choice) adds nothing; the price is not touched (no credit change).

Entry: {"field": "motion", "status": "applied" | "not_available", "asked": "dynamic", "delivered": "dynamic" | "calm", "source": "form", "n": scenes moved, "scenes": all scenes,
        "by": {family: n}, "steady": own clips kept as filmed, "captions": bool, "reason": "motion_dynamic" | "motion_own_recording" | "motion_own_clips_only"}
"""
from typing import Any, Dict, List, Optional

# family -> (en, es) words for "<what> on <n>"
FAMILY_WORDS = {
    "type": ("kinetic text", "texto cinético"),
    "list": ("lists and text springing in", "listas y textos que entran con rebote"),
    "data": ("camera and highlights on charts, maps and diagrams", "cámara y destellos en gráficos, mapas y diagramas"),
    "photo": ("photos as moving stickers", "fotos como pegatinas en movimiento"),
    "gallery": ("photo stacks on the beat", "fotos apiladas al ritmo"),
    "clip": ("footage with camera moves and speed ramps", "vídeos con movimientos de cámara y cambios de velocidad"),
    "board": ("cuts and finish on drawn scenes", "cortes y acabado en escenas dibujadas"),
}
ORDER = ("type", "list", "data", "photo", "gallery", "clip", "board")
TITLE = {"en": "Motion", "es": "Movimiento"}


def entry(event: Optional[Dict[str, Any]], plan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """The record entry of a dynamic video, or None (calm, or Dynamic not asked)."""
    ev, plan = event or {}, plan or {}
    asked = ev.get("motion_style") == "dynamic" or plan.get("motion_style") == "dynamic"
    if not asked or ev.get("reduced_motion") is True:
        return None
    from engine import dynamic_scope

    rec = plan.get("kind") == "recording"
    s = dynamic_scope.summary(dynamic_scope.plan_scenes(plan), recording=rec)
    e: Dict[str, Any] = {"field": "motion", "asked": "dynamic", "source": "form", "n": int(s["n"]), "scenes": int(s["of"]), "by": dict(s["by"]), "steady": int(s["steady"]),
                         "captions": bool(plan.get("captions", True))}
    if s.get("not_applied"):
        e.update(status="not_available", delivered="calm", reason="motion_" + str(s["not_applied"]))
    else:
        e.update(status="applied", delivered="dynamic", reason="motion_dynamic")
    return e


def line(e: Dict[str, Any], loc: str) -> str:
    """One plain sentence in English or Spanish."""
    es = loc == "es"
    reason = str(e.get("reason") or "")
    if reason == "motion_own_recording":
        return ("No aplicamos el movimiento dinámico: un video guiado por tu propia grabación se mantiene tal como la filmaste."
                if es else "Dynamic motion was not applied: a video led by your own recording keeps it as you filmed it.")
    if reason in ("motion_own_clips_only", "motion_no_scenes"):
        return ("No aplicamos el movimiento dinámico: este video solo tiene tus propios clips, que se mantienen tal como los filmaste."
                if es else "Dynamic motion was not applied: this video only has your own clips, which stay as you filmed them.")
    if reason != "motion_dynamic":
        return ""
    by = e.get("by") if isinstance(e.get("by"), dict) else {}
    parts: List[str] = []
    for f in ORDER:
        n = int(by.get(f) or 0)
        if n > 0:
            parts.append("%s (%d)" % (FAMILY_WORDS[f][1 if es else 0], n))
    n, of = int(e.get("n") or 0), int(e.get("scenes") or 0)
    if es:
        out = "Movimiento dinámico en %d de %d escenas: %s" % (n, of, ", ".join(parts))
        out += "; subtítulos con palabras grandes que aparecen al hablar" if e.get("captions") else ""
        steady = int(e.get("steady") or 0)
        out += (". Sin cambios: tus propios clips (%d)." % steady) if steady else "."
        return out
    out = "Dynamic motion on %d of %d scenes: %s" % (n, of, ", ".join(parts))
    out += "; captions as bold words that pop in as they are spoken" if e.get("captions") else ""
    steady = int(e.get("steady") or 0)
    out += (". Kept steady: your own clips (%d)." % steady) if steady else "."
    return out
