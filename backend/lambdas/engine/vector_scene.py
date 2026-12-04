"""Layered vector scenes: flat-cartoon art split into depth layers, each stored as an SVG, animated with parallax, sway and drift (docs/VECTOR_SCENES.md).

Only Pillow, numpy and resvg-py are needed (no OpenCV / SciPy): the scene is rasterised from its SVG layers at the size it is shown, so it is sharp at any
resolution, then each layer is moved by an affine map (parallax, push-in) or a sheared mesh (sway). Everything is a pure function of the time, so a chunk
rendered anywhere is identical.

A scene folder holds `manifest.json` and one SVG per layer, back to front. Layer keys: `z` (0 far .. 1 near: parallax and zoom weight), `drift` (share of the
frame width crossed over the scene, for clouds), `sway` {amp (share of width), period (s), phase}, `bob` {amp (share of height), period, phase}.
Manifest `motion`: `push` (zoom of the nearest layer over the scene) and `pan` (parallax travel of the nearest layer, share of the width).
A layer may also be a SPRITE (`sprite: true`, `kind`) with `tags` (engine/vector_motion.py): turbine blades rotate about the hub, fish swim and wiggle, boats bob, birds, trains and cars travel,
smoke rises and fades, flames flicker, lit windows and stars twinkle. A sprite is cut out of the picture offline (scripts/vector_sprites.py) and drawn at the depth of the object it belongs to.
The art is built offline with backend/scripts/vector_scene_build.py (depth model -> colour regions -> bands -> filled layers -> vtracer).
"""
import io
import json
import math
import os
from functools import lru_cache
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image

from . import vector_flag as vf
from . import vector_motion as vm

DIR = os.path.join(os.path.dirname(__file__), "assets", "vector_scenes")
PRESENTER_DIR = os.path.join(os.path.dirname(__file__), "assets", "presenter_backdrops")   # R437: business-casual backdrops for presenters, one raster picture per shape (docs/PRESENTER_BACKDROPS_R437.md); they ship with the code, nothing is fetched
TALL_DIR = os.path.join(os.path.dirname(__file__), "assets", "tall_backdrops")   # R458: six tall (9:16) cartoon backdrops drawn in code as SVG layers (docs/TALL_BACKDROPS_R458.md); they ship with the code, nothing is fetched
MARGIN = 1.12   # each layer is 12% larger than the frame: room for the parallax travel
RS = 1.08       # layers are rasterised 8% above the frame scale: room for the push-in at 1:1 sharpness


def scene_ids() -> List[str]:
    try:
        return sorted(d for d in os.listdir(DIR) if os.path.isfile(os.path.join(DIR, d, "manifest.json")))
    except OSError:
        return []


def ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


class VectorScene:
    def __init__(self, folder: str, width: int, height: int):
        import resvg_py   # lazy: the engine layer provides it; the element falls back to a plain card without it

        self.dir, self.W, self.H = folder, int(width), int(height)
        with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
            self.man: Dict[str, Any] = json.load(f)
        self.cw, self.ch = round(self.W * MARGIN * RS), round(self.H * MARGIN * RS)
        self.layers: List[Dict[str, Any]] = self.man["layers"]
        for lay in self.layers:   # motion tags of the catalog (vector_motion.py): validated here, so a bad manifest never reaches the renderer
            if "tags" in lay:
                lay["tags"] = vm.clean_tags(lay["tags"])
        self.rasters: List[Image.Image] = []
        for lay in self.layers:
            if lay.get("raster"):   # R437: a picture file (JPEG) instead of an SVG: covers the same canvas, so push-in, pan and the stand-zone maths are those of every other scene
                with Image.open(os.path.join(folder, lay["file"])) as src:
                    im = src.convert("RGBA")
                self.rasters.append(im if im.size == (self.cw, self.ch) else im.resize((self.cw, self.ch), Image.LANCZOS))
                continue
            with open(os.path.join(folder, lay["file"]), encoding="utf-8") as f:
                png = resvg_py.svg_to_bytes(svg_string=f.read(), width=self.cw, height=self.ch)
            im = Image.open(io.BytesIO(bytes(png))).convert("RGBA")
            self.rasters.append(im if im.size == (self.cw, self.ch) else im.resize((self.cw, self.ch), Image.BILINEAR))
        self._rig_flags()

    def _rig_flags(self) -> None:
        """Flags (R274, engine/vector_flag.py): the pole and the hoist stay put, the cloth waves, the flag sits at the depth of the layer that holds its pole. A flag that cannot be split
        with confidence is frozen: its (rotating) wiggle tag is dropped, never a broken flag."""
        self.rigs: Dict[int, vf.Rig] = {}
        idx = [i for i, lay in enumerate(self.layers) if lay.get("sprite") and lay.get("kind") == "flag"]
        if not idx:
            return
        under = None
        for lay, ras in zip(self.layers, self.rasters):
            if lay.get("sprite") or "drift" in lay or "cloud" in str(lay.get("name", "")):
                continue
            under = ras.copy() if under is None else Image.alpha_composite(under, ras)
        under_a = np.asarray(under.convert("RGB")) if under is not None else None
        for i in idx:
            lay = self.layers[i]
            tags = lay.get("tags") or []
            lay["tags"] = []           # the whole-sprite wiggle is what broke the flag
            try:
                rig = vf.build(np.asarray(self.rasters[i]), under_a)
            except Exception:  # noqa: BLE001 - a flag that cannot be rigged stays still
                rig = None
            if rig is None:           # frozen: still drawn, but at the depth of what it stands on so the pole and the flag cannot drift apart
                pr = vf.frozen_probe(np.asarray(self.rasters[i]))
                z = vf.depth_of_pole(self.layers, self.rasters, pr) if pr else None
                if z is not None:
                    lay["z"] = z
                continue
            self.rigs[i] = rig
            lay["_phase"] = float(tags[0].get("phase", 0.0)) if tags else 0.1 * i
            z = vf.depth_of_pole(self.layers, self.rasters, rig.probe)
            if z is not None:
                lay["z"] = z

    def frame(self, t: float, dur: float) -> Image.Image:
        W, H = self.W, self.H
        mo = self.man.get("motion", {})
        p = ease(t / max(dur, 1e-6))
        push, pan = float(mo.get("push", 0.07)), float(mo.get("pan", 0.025))
        out = Image.new("RGB", (W, H), (0, 0, 0))
        cx, cy = self.cw / 2, self.ch / 2
        for li, (lay, ras) in enumerate(zip(self.layers, self.rasters)):
            if li in self.rigs:
                ras = self.rigs[li].frame(t, dur, lay.get("_phase", 0.0))
            z = float(lay.get("z", 0.5))
            s = 1.0 + push * (0.25 + 0.75 * z) * p                       # near layers grow faster than far ones
            tx = -(p - 0.5) * 2 * pan * W * (0.2 + 0.8 * z)
            ty = 0.0
            if "drift" in lay:
                tx += lay["drift"] * W * (min(1.0, max(0.0, t / max(dur, 1e-6))) - 0.5) * 2
            bob = lay.get("bob")
            if bob:
                ty += bob["amp"] * H * math.sin(2 * math.pi * t / bob["period"] + bob.get("phase", 0.0))
            sway = lay.get("sway")
            a = RS / s

            def src(x: float, y: float, dx: float = 0.0) -> Tuple[float, float]:
                return (cx + (x - W / 2 - tx - dx) * a, cy + (y - H / 2 - ty) * a)

            tr = vm.layer_transform(lay.get("tags"), t, dur) if lay.get("tags") else None   # motion tags (vector_motion.py): rotate, wiggle, drift, flicker...
            if tr is not None:
                coef = vm.affine(tr, W=W, H=H, cw=self.cw, ch=self.ch, rs=RS, margin=MARGIN, s=s, tx=tx, ty=ty)
                fr = ras.transform((W, H), Image.AFFINE, coef, Image.BILINEAR)
                if tr["alpha"] < 0.999:
                    fr.putalpha(fr.getchannel("A").point(lambda v, k=tr["alpha"]: int(v * k)))
            elif not sway:
                fr = ras.transform((W, H), Image.AFFINE, (a, 0, cx - (W / 2 + tx) * a, 0, a, cy - (H / 2 + ty) * a), Image.BILINEAR)
            else:
                amp, per, ph = sway["amp"] * W, sway["period"], sway.get("phase", 0.0)
                k = max(8, H // 24)

                def dxy(y: float) -> float:   # the tops of plants move most, the roots stay put
                    w = (1 - y / H) ** 1.3
                    return amp * w * (math.sin(2 * math.pi * t / per + ph + y / H * 2.2) + 0.35 * math.sin(2 * math.pi * t / (per * 0.43) + ph * 1.7 + y / H * 4.1))

                ys = [H * i / k for i in range(k + 1)]
                mesh = []
                for i in range(k):
                    y0, y1 = ys[i], ys[i + 1]
                    nw, sw_, se, ne = src(0, y0, dxy(y0)), src(0, y1, dxy(y1)), src(W, y1, dxy(y1)), src(W, y0, dxy(y0))
                    mesh.append(((0, int(round(y0)), W, int(round(y1))), (*nw, *sw_, *se, *ne)))
                fr = ras.transform((W, H), Image.MESH, mesh, Image.BILINEAR)
            out.paste(fr, (0, 0), fr)
        return out


@lru_cache(maxsize=4)
def load(scene_id: str, width: int, height: int) -> VectorScene:
    """Rasterised layers are cached per (scene, size): a render chunk draws many frames from one load (about 1 s at 1080p)."""
    if scene_id not in scene_ids():
        raise ValueError(f"unknown vector scene {scene_id!r}")
    return VectorScene(os.path.join(DIR, scene_id), width, height)


@lru_cache(maxsize=4)
def load_folder(folder: str, width: int, height: int) -> VectorScene:
    """The same for a scene package anywhere on disk (a catalog scene fetched to /tmp)."""
    return VectorScene(folder, width, height)


ANIM_FPS = 15            # drawings per second of a cartoon scene (the video stays 30 fps: each drawing is held for two frames)
_LAST: Dict[str, Any] = {}   # the last drawing made (one scene is on screen at a time; a crossfade between two cartoon scenes simply redraws)
MAX_RASTER_SIDE = 2560   # the longest side a scene is rasterised and animated at; a 4K frame is enlarged from it (flat colour art: no visible loss, about a third of the time)


def cover_size(native: Tuple[int, int], w: int, h: int, max_side: int = MAX_RASTER_SIDE) -> Tuple[int, int, float]:
    """(render width, render height, enlargement): the size at which a scene drawn for the shape `native` (e.g. 16:9) is rendered so that it COVERS a w x h frame
    without being stretched (the frame then shows its centre), limited to `max_side` (the result is enlarged by the factor returned, 1.0 when no limit applies)."""
    nw, nh = max(1, int(native[0])), max(1, int(native[1]))
    k = max(w / nw, h / nh)
    rw, rh = nw * k, nh * k
    up = max(1.0, max(rw, rh) / float(max_side))
    return max(2, int(round(rw / up))), max(2, int(round(rh / up))), up


def frame_for(folder: str, w: int, h: int, t: float, dur: float) -> Image.Image:
    """The picture of a scene package for a w x h frame at time t: the scene in its own shape, covering the frame (centre crop for another aspect), never stretched."""
    try:
        with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as f:
            a = json.load(f).get("aspect") or [16, 9]
        native = (int(a[0]), int(a[1]))
    except (OSError, ValueError, TypeError, IndexError):
        native = (16, 9)
    rw, rh, up = cover_size(native, w, h)
    t = round(float(t) * ANIM_FPS) / ANIM_FPS   # drawn "on twos" like hand animation: a new drawing every second video frame (the motion is slow; half the work)
    key = (folder, w, h, t, round(float(dur), 4))
    if _LAST.get("key") == key:
        return _LAST["frame"]
    fr = load_folder(folder, rw, rh).frame(t, dur)
    cw, ch = min(rw, int(round(w / up))), min(rh, int(round(h / up)))   # the frame's share of the rendered scene
    if (cw, ch) != (rw, rh):
        x, y = (rw - cw) // 2, (rh - ch) // 2
        fr = fr.crop((x, y, x + cw, y + ch))
    fr = fr if fr.size == (w, h) else fr.resize((w, h), Image.BICUBIC)
    _LAST.update(key=key, frame=fr)
    return fr
