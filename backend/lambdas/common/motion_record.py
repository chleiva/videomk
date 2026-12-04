"""R530 (dynamic motion v2, item 4): the "what we did" line of the dynamic motion style in the delivery record (common/delivery.py), from the REAL counts of the plan's scenes
(engine/dynamic_scope.py, the same families the renderer uses). Pure: no model, no AWS. Calm (or no choice) adds nothing; the price is not touched (no credit change).

Entry: {"field": "motion", "status": "applied" | "not_available", "asked": "dynamic", "delivered": "dynamic" | "calm", "source": "form", "n": scenes moved, "scenes": all scenes,
        "by": {family: n}, "steady": own clips kept as filmed, "captions": bool, "reason": "motion_dynamic" | "motion_own_recording" | "motion_own_recording_captions" | "motion_own_clips_only" | "motion_no_scenes"}
A recording-led video (R314) in the dynamic style gets its captions as pop captions and nothing else (engine/recording_render.pop_captions): status "adapted", delivered "captions".
Lines in English, Spanish, Korean and Japanese (the record's locales, common/delivery._loc).
"""
from typing import Any, Dict, List, Optional

ORDER = ("type", "list", "data", "photo", "gallery", "clip", "board")
FAMILY_WORDS = {
    "en": {"type": "kinetic text", "list": "lists springing in and text with camera moves", "data": "camera and highlights on charts, maps and diagrams", "photo": "photos as moving stickers",
           "gallery": "photo stacks on the beat", "clip": "footage with camera moves and speed ramps", "board": "cuts and finish on drawn scenes"},
    "es": {"type": "texto cinético", "list": "listas que entran con rebote y textos con cámara en movimiento", "data": "cámara y destellos en gráficos, mapas y diagramas", "photo": "fotos como pegatinas en movimiento",
           "gallery": "fotos apiladas al ritmo", "clip": "vídeos con movimientos de cámara y cambios de velocidad", "board": "cortes y acabado en escenas dibujadas"},
    "ko": {"type": "키네틱 텍스트", "list": "튀어나오는 목록과 카메라가 움직이는 텍스트", "data": "차트·지도·도표의 카메라와 강조", "photo": "움직이는 스티커 사진",
           "gallery": "박자에 맞춘 사진 스택", "clip": "카메라 이동과 속도 변화가 있는 영상", "board": "그린 장면의 컷과 마감"},
    "ja": {"type": "キネティックテキスト", "list": "弾んで現れるリストとカメラが動くテキスト", "data": "グラフ・地図・図のカメラとハイライト", "photo": "動くステッカー写真",
           "gallery": "ビートに合わせた写真の重なり", "clip": "カメラの動きと速度変化のある映像", "board": "描いた場面のカットと仕上げ"},
}
TEXT = {
    "en": {"head": "Dynamic motion on {n} of {of} scenes: {parts}", "caps": "; captions as bold words that pop in as they are spoken", "steady": ". Kept steady: your own clips ({k}).", "end": ".",
           "own_recording_captions": "Dynamic motion on your own recording: only the captions, as bold words that pop in as they are spoken. Your film stays as you filmed it.",
           "own_recording": "Dynamic motion was not applied: a video led by your own recording keeps it as you filmed it.",
           "own_clips": "Dynamic motion was not applied: this video only has your own clips, which stay as you filmed them."},
    "es": {"head": "Movimiento dinámico en {n} de {of} escenas: {parts}", "caps": "; subtítulos con palabras grandes que aparecen al hablar", "steady": ". Sin cambios: tus propios clips ({k}).", "end": ".",
           "own_recording_captions": "Movimiento dinámico en tu propia grabación: solo los subtítulos, con palabras grandes que aparecen al hablar. Tu video se mantiene tal como lo filmaste.",
           "own_recording": "No aplicamos el movimiento dinámico: un video guiado por tu propia grabación se mantiene tal como la filmaste.",
           "own_clips": "No aplicamos el movimiento dinámico: este video solo tiene tus propios clips, que se mantienen tal como los filmaste."},
    "ko": {"head": "{of}개 장면 중 {n}개에 다이내믹 모션: {parts}", "caps": "; 자막은 말할 때 크게 튀어나오는 단어로", "steady": ". 그대로 유지: 직접 찍은 클립({k}).", "end": ".",
           "own_recording_captions": "직접 녹화한 영상의 다이내믹 모션: 자막만 말할 때 크게 튀어나오는 단어로 바뀝니다. 영상은 촬영한 그대로 유지됩니다.",
           "own_recording": "다이내믹 모션은 적용되지 않았습니다: 직접 녹화한 영상이 이끄는 동영상은 촬영한 그대로 유지됩니다.",
           "own_clips": "다이내믹 모션은 적용되지 않았습니다: 이 동영상에는 직접 찍은 클립만 있으며 촬영한 그대로 유지됩니다."},
    "ja": {"head": "{of}場面のうち{n}場面にダイナミックモーション：{parts}", "caps": "；字幕は話すときに大きく弾む言葉で", "steady": "。そのまま：ご自身のクリップ（{k}）。", "end": "。",
           "own_recording_captions": "ご自身の録画のダイナミックモーション：字幕だけが、話すときに大きく弾む言葉になります。映像は撮影したままです。",
           "own_recording": "ダイナミックモーションは適用されませんでした：ご自身の録画が中心の動画は撮影したままです。",
           "own_clips": "ダイナミックモーションは適用されませんでした：この動画にはご自身のクリップしかなく、撮影したままです。"},
}
TITLE = {"en": "Motion", "es": "Movimiento", "ko": "모션", "ja": "モーション"}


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
    if rec and recording_pops(plan):
        e.update(status="adapted", delivered="captions", reason="motion_own_recording_captions")
    elif s.get("not_applied"):
        e.update(status="not_available", delivered="calm", reason="motion_" + str(s["not_applied"]))
    else:
        e.update(status="applied", delivered="dynamic", reason="motion_dynamic")
    return e


LATIN_CAPTIONS = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi")   # = engine/recording_plan.CAPTION_LANGUAGES: the caption languages a recording-led video writes, all in a Latin script


def recording_pops(plan: Dict[str, Any]) -> bool:
    """A recording-led plan whose captions the dynamic style turns into pop captions: captions on, no split layout, a Latin-script caption language (engine/recording_render.pop_captions
    and CaptionStrip, which keeps the calm drawer for any other script)."""
    layers = plan.get("layers") if isinstance(plan.get("layers"), dict) else {}
    cap = layers.get("captions") if isinstance(layers.get("captions"), dict) else {}
    lang = str(cap.get("language") or plan.get("language") or "")[:2].lower()
    return bool(plan.get("captions")) and bool(cap.get("cues")) and not layers.get("split") and lang in LATIN_CAPTIONS


def title(loc: str) -> str:
    return TITLE.get(loc, TITLE["en"])


def line(e: Dict[str, Any], loc: str) -> str:
    """One plain sentence in the record's locale ('en', 'es', 'ko', 'ja')."""
    tx = TEXT.get(loc, TEXT["en"])
    words = FAMILY_WORDS.get(loc, FAMILY_WORDS["en"])
    reason = str(e.get("reason") or "")
    if reason == "motion_own_recording":
        return tx["own_recording"]
    if reason == "motion_own_recording_captions":
        return tx["own_recording_captions"]
    if reason in ("motion_own_clips_only", "motion_no_scenes"):
        return tx["own_clips"]
    if reason != "motion_dynamic":
        return ""
    by = e.get("by") if isinstance(e.get("by"), dict) else {}
    parts: List[str] = ["%s (%d)" % (words[f], int(by.get(f) or 0)) for f in ORDER if int(by.get(f) or 0) > 0]
    sep = "、" if loc == "ja" else ", "
    out = tx["head"].format(n=int(e.get("n") or 0), of=int(e.get("scenes") or 0), parts=sep.join(parts))
    if e.get("captions"):
        out += tx["caps"]
    steady = int(e.get("steady") or 0)
    return out + (tx["steady"].format(k=steady) if steady else tx["end"])
