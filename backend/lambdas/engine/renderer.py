"""Timeline -> frames. Pure function of (timeline, t): any frame range can be rendered independently,
which is what makes chunk-parallel rendering on Lambda possible."""
import bisect
import os
import sys
import zlib
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from PIL import Image

from . import backdrop, card_style, cartoon_hero, cartoon_layout, numfmt, overlays, sketchboard_layout
from .canvas import Canvas
from .frame import Frame
from .scenes import SCENES
from .scenes.formats import draw_framed, is_native
from .scenes.base import SceneCtx
from .scenes.captions import draw_captions, draw_translation, translation_height
from .theme import SKETCH_THEMES, get_theme, theme_for


def _bg_anim(timeline: Dict[str, Any], theme: str):
    """The moving background the timeline asks for (`timeline["background"]`, cleaned), or None: a pre-rendered 3D loop (bg_loops.LoopSpec; BG_LOOPS=1, the id is in
    the index and the loop fits the theme, docs/HERO_LOOPS_3D.md), else the procedural one (bg_animated.BgSpec; BG_ANIMATED=1, docs/BACKGROUNDS_ANIMATED.md)."""
    bg = timeline.get("background")
    if not isinstance(bg, dict):
        return None
    if os.environ.get("BG_LOOPS", "0") == "1" and bg.get("loop"):
        from . import background as background_mod, bg_loops
        spec = bg_loops.sanitize(bg, bg_loops.load_index())
        if background_mod.loop_fits(spec, theme):   # the mode decides the text colour: a dark loop never sits under the paper theme
            return spec
    if os.environ.get("BG_ANIMATED", "0") != "1":
        return None
    from . import bg_animated
    return bg_animated.sanitize(bg, theme)

TRANSITION_S = 0.4
OUTRO_FADE_S = 0.7
BLACK = (0, 0, 0)
SS_4K = 4   # 4K supersampling: a canvas 4x the design size reduced 2x, i.e. the same 2x2 samples per output pixel as 1080p (measured against 2x and 3x in docs/FOUR_K.md)

# The dict caches that hold pictures (sprites, composed backgrounds, resized photos), by module: emptied by release_caches. Never clips._CACHE (a provider's search results).
_PICTURE_DICTS = (("canvas", "_BG_CACHE"), ("scenes.viz_scenes", "_BACKDROP"), ("scenes.viz_scenes", "_SCRIM"), ("scenes.viz_scenes", "_FOCUS"),
                  ("scenes.elements.people_media", "_PHOTO_CACHE"), ("scenes.elements._photo_kit", "_CACHE"),
                  ("backdrop", "_CACHE"),   # R424 S3: the blurred, darkened base of a backdrop picture
                  ("backdrop", "_SCRIM"),   # R541: the scrim of the diagram v3 picture treatment
                  ("dynamic_render", "_CACHE"), ("dynamic_kit", "_FINISH"))   # R341: the dynamic style's sprites and its grain/vignette layers (absent, so skipped, in a calm render)


def release_caches() -> int:
    """Empties the engine's picture caches (cached sprites, shadows, gradients, backgrounds, resized photos). At 4K each cached picture is 4 times the size it
    has at 1080p and a warm render function would carry them from chunk to chunk, so the 4K render starts every chunk with empty caches (docs/FOUR_K.md).
    Data that is loaded once (the map and icon indexes: caches of size 1 or without a limit) is kept. Returns how many caches were emptied."""
    pkg = __name__.rsplit(".", 1)[0]
    n = 0
    for name, mod in list(sys.modules.items()):
        if mod is None or not (name == pkg or name.startswith(pkg + ".")):
            continue
        for v in list(vars(mod).values()):
            params = getattr(v, "cache_parameters", None)
            if callable(params) and callable(getattr(v, "cache_clear", None)) and params().get("maxsize") not in (None, 1):
                v.cache_clear()
                n += 1
    loops_mod = sys.modules.get(f"{pkg}.bg_loops")
    if loops_mod is not None:   # the decoded frames of a background loop (up to 192 MB)
        loops_mod.release()
        n += 1
    for mod_name, attr in _PICTURE_DICTS:
        d = getattr(sys.modules.get(f"{pkg}.{mod_name}"), attr, None)
        if isinstance(d, dict):
            d.clear()
            n += 1
    return n


def output_size(timeline: Dict[str, Any], draft: bool = False) -> Tuple[int, int]:
    """The pixel size of the frames a timeline renders to (also what the final stage, engine/final_stage.py, needs to draw the watermark at the real size)."""
    W, H = int(timeline.get("width", 1920)), int(timeline.get("height", 1080))
    fr = timeline.get("frame")
    frame = Frame.parse(fr.get("aspect"), fr.get("resolution")) if isinstance(fr, dict) and fr.get("aspect") else Frame.from_size(W, H)
    dw, dh = (frame.design_w, frame.design_h) if frame.scale_factor > 1.0 else (W, H)   # a draft of a 4K video is the same small preview as a 1080p one
    return (max(2, dw // 4 * 2), max(2, dh // 4 * 2)) if draft else (W, H)   # draft: half size, kept even (yuv420p): 4:5 at 1080p is 540x674, not 675


_BRAND_SIG: Any = None   # the brand signature of the last Renderer made in this process (sprites cached by a theme's NAME must not outlive a change of its accent)


def _set_brand(r: "Renderer", raw: Any) -> None:
    """A timeline without a brand: nothing is imported, the bold face is Inter, the theme is the theme. With one: the theme's accent, second accent and title colour come from
    the brand colour through the contrast rule (engine/brand.py), and the bold weight is drawn in the brand's face."""
    global _BRAND_SIG
    from . import canvas as canvas_mod
    sig = None
    if isinstance(raw, dict):
        from . import brand as brand_mod

        sig = brand_mod.signature(raw)
        if sig is not None and r.tl.get("kind") != "recording":
            r.theme, r.brand_notes = brand_mod.themed(r.theme, raw)
            changed = brand_mod.use_font(raw)
        else:
            sig, changed = None, canvas_mod.set_bold_face(None)
    else:
        changed = canvas_mod.set_bold_face(None)
    if canvas_mod.set_script_face(r.tl.get("language")):   # a Korean or Japanese video is drawn in its Noto face; every other video in Inter (a warm function never keeps the last face)
        changed = True
    if changed or sig != _BRAND_SIG:
        release_caches()
    _BRAND_SIG = sig


class Renderer:
    def __init__(self, timeline: Dict[str, Any], image_loader: Optional[Callable[[str], Optional[Image.Image]]] = None, draft: bool = False,
                 clip_loader: Optional[Callable[[str], Any]] = None):
        self.tl = timeline
        self.draft = draft
        self.W = int(timeline.get("width", 1920))
        self.H = int(timeline.get("height", 1080))
        self.fps = int(timeline.get("fps", 30))
        fr = timeline.get("frame")
        # the shape: the timeline's `frame` (aspect, resolution), else inferred from its pixel size; scenes lay out in the frame's design units
        self.frame = Frame.parse(fr.get("aspect"), fr.get("resolution")) if isinstance(fr, dict) and fr.get("aspect") else Frame.from_size(self.W, self.H)
        self.big = self.frame.scale_factor > 1.0   # 4K: the output is larger than the design canvas
        self.ss = 1 if draft else (SS_4K if self.big else 2)  # draft: no supersampling, half-size output (the downscale antialiases)
        if cartoon_layout.norm(timeline.get("cartoon_layout")) == "v2":   # R306: the platform's own zones and the one-line captions of a 9:16 video (v2 timelines only)
            self.frame = cartoon_layout.stage_frame(self.frame, (fr or {}).get("platform") if isinstance(fr, dict) else None)
        if sketchboard_layout.norm(timeline.get(sketchboard_layout.FLAG)) == "v3":   # R434: a sketchboard video lays out against the platform's own zones with one-line captions, as cartoon layout v2 does (the same function)
            self.frame = cartoon_layout.stage_frame(self.frame, (fr or {}).get("platform") if isinstance(fr, dict) else None)
        self.out_w, self.out_h = output_size(timeline, draft)
        self.fallbacks: Dict[str, Dict[str, Any]] = {}   # scene id -> framed-fallback report (scale, min_text_px, readable), for the preview tooling
        self.theme = theme_for(timeline.get("theme", "midnight"), timeline.get("sketch_style"))   # R366: neon | night sketch style: the cards wear the board's dark theme
        _set_brand(self, timeline.get("brand"))   # docs/BRAND_KIT.md: a branded video's accent, title colour and bold face; a timeline without a brand clears the face a warm function may still hold
        self.bg_anim = None if timeline.get("sketch_style") in SKETCH_THEMES else _bg_anim(timeline, self.theme.name)   # (the board's sheet is plain: no moving background behind a neon or night card)
        self.scenes: List[Dict[str, Any]] = timeline["scenes"]
        self.lead: Optional[Dict[str, Any]] = timeline.get("lead")
        self.outro: bool = bool(timeline.get("outro", True))
        self.starts = [float(s["start"]) for s in self.scenes]
        last = self.scenes[-1]
        self.total = float(timeline.get("duration") or (float(last["start"]) + float(last["duration"])))
        self.total_frames = int(round(self.total * self.fps))
        self.ctx = SceneCtx(resolve_image=self._load_image, resolve_clip=self._load_clip, captions=bool(timeline.get("captions", True)), frame=self.frame, language=numfmt.norm_lang(timeline.get("language")),
                             cartoon_media_layout=cartoon_hero.norm(timeline.get("cartoon_media_layout")), cartoon_layout=cartoon_layout.norm(timeline.get("cartoon_layout")), sketchboard_layout=sketchboard_layout.norm(timeline.get(sketchboard_layout.FLAG)),
                             card_style=card_style.norm_style(timeline.get("card_style")) or None, media_invariant=bool(timeline.get("media_invariant")), text_contrast=bool(timeline.get("text_contrast")), scene_lang=str(timeline.get("scene_i18n") or ""))   # R447: the video's language for the words scenes draw themselves (only a timeline made with the knob on carries it)
        self._clip_loader = clip_loader
        self._clips: Dict[str, Any] = {}
        if timeline.get("stage_background"):   # R485: a creator's own background picture: where this container fetches it from (engine/stage_backdrop.py)
            from . import stage_backdrop
            stage_backdrop.bind(timeline)
        cv = timeline.get("cover")   # docs/SHARE_PREVIEWS_2026-11-28.md: the designed cover held over the first frames, dissolving into the real opening (first chunk of a final render only)
        self._cover_cfg: Optional[Dict[str, Any]] = cv if isinstance(cv, dict) and not draft and timeline.get("lead") is None else None
        self._cover_img: Optional[Image.Image] = None
        self._image_loader = image_loader
        self._images: Dict[str, Optional[Image.Image]] = {}
        self.dyn = None   # R341: the dynamic motion style, only when the timeline asks for it (and the person did not ask for reduced motion); a calm timeline never imports it
        if timeline.get("motion_style") == "dynamic" and not timeline.get("reduced_motion") and timeline.get("kind") != "recording":
            from . import dynamic_render
            self.dyn = dynamic_render.DynRender(self, timeline)

    # ----- assets
    def _load_image(self, key: str) -> Optional[Image.Image]:
        if key in self._images:
            return self._images[key]
        img = None
        if self._image_loader:
            try:
                img = self._image_loader(key)
            except Exception:
                img = None
        if img is not None:
            img = img.convert("RGB")
            limit = self.W * 2
            if max(img.size) > limit * 1.5:  # keep memory/resize cost bounded
                scale = limit * 1.5 / max(img.size)
                img = img.resize((int(img.width * scale), int(img.height * scale)), Image.LANCZOS)
        self._images[key] = img
        return img

    def _load_clip(self, key: str):
        if key not in self._clips:
            try:
                self._clips[key] = self._clip_loader(key) if self._clip_loader else None
            except Exception:  # an unreadable clip degrades to the placeholder instead of failing the whole video
                self._clips[key] = None
        return self._clips[key]

    # ----- frames
    @staticmethod
    def _ambient_phase(scene: Dict[str, Any]) -> float:
        """Background drift depends on the scene (not on absolute time), so a rendered chunk is identical wherever it sits."""
        return (zlib.crc32(str(scene.get("id", "")).encode()) % 97) * 3.7

    def _draw_scene(self, idx: int, lt: float, t_global: float = 0.0) -> Image.Image:
        return self._draw_spec(self.scenes[idx], lt)

    def _draw_spec(self, sc: Dict[str, Any], lt: float) -> Image.Image:
        draw = SCENES.get(sc["type"])
        fr = self.frame
        cv = Canvas(fr.W, fr.H, ss=self.ss)   # design units; the finished image is scaled to the real output size below
        # an animated background runs on the video's own clock (the scene's place in the loop, written by the timeline), so it never jumps at a scene change
        bg_t = max(0.0, lt) + (float(sc["bg_t0"]) if self.bg_anim is not None and "bg_t0" in sc else self._ambient_phase(sc))
        amb = sc["type"] != "image"
        th = self.theme
        bd = (sc.get("props") or {}).get("backdrop")
        if backdrop.valid(bd) and amb:   # R424 S3: a real, darkened background under a title-like scene (engine/backdrop.py); it replaces the ambient one and hands the scene its dark palette. Absent: the line below, as it always was
            th = backdrop.paint(cv, bd, self.theme, max(0.0, lt), self.ctx, float(sc["duration"]))
        else:
            cv.background(self.theme, bg_t, ambience=amb, anim=self.bg_anim)
        ov = (sc.get("props") or {}).get("overlay")
        if not overlays.valid(ov):
            ov = None
        if ov is not None:   # R426: the visual style's overlay vocabulary (engine/overlays.py): a glass panel behind a list, a title layout in place of the centred one, then kicker, lower third and chapter header on top. Absent: the lines below, as they always were
            overlays.paint_under(cv, ov, max(0.0, lt), float(sc["duration"]), th, self.ctx)
        if ov is not None and sc["type"] == "title" and ov.get("title") and backdrop.valid(bd) and amb and is_native(sc["type"], fr):
            with numfmt.language_scope(self.ctx.language):
                overlays.draw_title(cv, sc.get("props") or {}, ov, max(0.0, lt), float(sc["duration"]), th, self.ctx)
            ov = {k: v for k, v in ov.items() if k != "kicker"}   # the title layout draws its own kicker
        elif draw is None:
            cv.text(fr.W / 2, fr.H / 2, f"unknown scene type: {sc['type']}", "semibold", 48, (255, 255, 255, 255), anchor="mm")
        elif is_native(sc["type"], fr):
            with numfmt.language_scope(self.ctx.language):   # numbers follow the video's language (3,3 in Spanish)
                draw[0](cv, sc.get("props") or {}, max(0.0, lt), float(sc["duration"]), th, self.ctx)
        else:   # no layout for this shape yet: the landscape scene as a card on the themed frame (never fails, never blank)
            with numfmt.language_scope(self.ctx.language):
                rep = draw_framed(cv, draw[0], sc.get("props") or {}, max(0.0, lt), float(sc["duration"]), th, self.ctx, bg_t=bg_t, ambience=amb)
            self.fallbacks[str(sc.get("id", ""))] = dict(rep, type=sc["type"])
        if ov is not None:
            overlays.paint_over(cv, ov, max(0.0, lt), float(sc["duration"]), th, self.ctx, sc.get("props"))
        loc = (sc.get("props") or {}).get("locator")
        if loc and sc["type"] in ("image", "clip", "gallery") and not (sc.get("props") or {}).get("word"):   # R425 (maps v2): a small globe that says where the place of the narration is (a scene without the prop draws as before)
            from .scenes.elements import _locator
            _locator.draw_inset(cv, loc, max(0.0, lt), float(sc["duration"]), self.theme, self.ctx)
        words = sc.get("words") if self.ctx.captions else None
        tr = sc.get("translation")   # a line spoken in another language than the video's (engine/plan_langs.py): its translation row shows even with captions off
        if words:
            draw_captions(cv, self.theme, words, lt, fr, translation_height(cv, fr, tr) if tr else 0.0, **({"contrast": True} if self.ctx.text_contrast else {}), **({"clear": True} if sc.get("cap_clear") else {}))   # R440: the chip and word colours planned from the picture under them (knob text_contrast_on)
        if tr:
            draw_translation(cv, self.theme, tr, lt, fr, **({"contrast": True} if self.ctx.text_contrast else {}))
        if self.big and not self.draft:   # 4K: straight from the supersampled canvas to the output size (never through the 1080 design size)
            return cv.to_rgb((self.out_w, self.out_h))
        return cv.to_rgb()   # design size; frame_at scales it to the output size

    def scene_index(self, t: float) -> int:
        return max(0, min(len(self.scenes) - 1, bisect.bisect_right(self.starts, t) - 1))

    def _cover_frame(self) -> Image.Image:
        """The cover at the output size (made once per Renderer; the first scene at its settled moment, its title, the mark)."""
        if self._cover_img is None:
            from . import cover
            art = cover.render_art(self.tl, self._image_loader, self._clip_loader)
            if art.size != (self.out_w, self.out_h):
                art = art.resize((self.out_w, self.out_h), Image.LANCZOS)
            cfg = self._cover_cfg or {}
            self._cover_img = cover.in_frame(art, str(cfg.get("title") or ""), aspect=self.frame.aspect, theme=self.theme.name, layout=cfg.get("layout"), contrast=bool(self.tl.get("text_contrast")))
        return self._cover_img

    def frame_at(self, t: float) -> Image.Image:
        img = self._compose(t)
        if img.size != (self.out_w, self.out_h):   # draft (half size) or 720p: design units -> output pixels
            img = img.resize((self.out_w, self.out_h), Image.BILINEAR if self.draft else Image.LANCZOS)
        if self._cover_cfg is not None and t < float(self._cover_cfg.get("blend_s", 0.4)):   # frame 0 IS the cover; it dissolves into the opening (no flash, same length, audio untouched)
            a = max(0.0, t) / float(self._cover_cfg.get("blend_s", 0.4))
            img = Image.blend(self._cover_frame(), img, a * a * (3 - 2 * a))
        return img

    def _compose(self, t: float) -> Image.Image:
        if self.dyn is not None:   # R341: the dynamic style (docs/DYNAMIC_MODE_TRENDS_R341.md); calm timelines never get here
            return self.dyn.compose(t)
        idx = self.scene_index(t)
        sc = self.scenes[idx]
        lt = t - self.starts[idx]
        img = self._draw_spec(sc, lt)
        tr = min(TRANSITION_S, float(sc["duration"]) * 0.4)
        if lt < tr and sc.get("transition", "fade") != "none":
            prev = self.scenes[idx - 1] if idx > 0 else self.lead  # a chunk starts mid-crossfade using its lead scene
            if prev is not None:
                held = self._draw_spec(prev, float(prev["duration"]) + lt)  # outgoing scene holds its final state
                a = lt / tr
                kind = sc.get("transition", "fade")
                if kind == "fade":
                    img = Image.blend(held, img, a * a * (3 - 2 * a))
                else:   # R460: dip, push, wipe: the same two pictures composed another way (engine/transitions.py)
                    from . import transitions
                    img = transitions.blend(kind, held, img, a)
        if self.outro and t > self.total - OUTRO_FADE_S:
            k = max(0.0, min(1.0, (t - (self.total - OUTRO_FADE_S)) / OUTRO_FADE_S))
            img = Image.blend(img, Image.new("RGB", img.size, BLACK), k * k * (3 - 2 * k))   # eased like every other fade (it was linear: a hard-edged start and end)
        return img

    def frames(self, f0: int, f1: int) -> Iterator[bytes]:
        """Raw rgb24 bytes for frames [f0, f1)."""
        for f in range(f0, f1):  # exact count: past the last scene a frame simply holds its final state
            yield self.frame_at(f / self.fps).tobytes()
