"""R416 helper: local stills of the recording layouts from an INVENTED clip (no person, no model, no network, USD 0).

`make_clip(path, w, h)` draws a flat sky-blue clip with a white "shirt" block at the bottom edge, a skin-coloured square "head", a red frame line on its four edges (so the tests can find the picture's edges in the render) and a
moving square. `still(...)` plans a recording of the invented bread transcript (tests/fixtures/edit_director), renders ONE chunk with the engine's own `render_chunk` in draft size and returns one frame as an RGB array.
`dhash(img)` is the perceptual hash the golden pins compare with a tolerance (exact hashes are not used: the machine's encoder differs from the deployed one).
"""
import copy
import json
import os
import subprocess
from typing import Any, Dict, Optional, Tuple

import numpy as np

from engine import media
from engine import recording_plan as rp
from engine import recording_render as rr

HERE = os.path.dirname(__file__)
FF = media.ffmpeg_bin()
REC = json.load(open(os.path.join(HERE, "fixtures", "edit_director", "recording_bread_es.json"), encoding="utf-8"))
SHAPES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}


def make_clip(path: str, w: int, h: int, seconds: int = 22, kind: str = "sky") -> str:
    """kind "sky": a sky-blue backdrop with a red frame line on the four edges; kind "green": a flat chroma-key green backdrop, a white torso that reaches the bottom edge and a skin-coloured head (no frame line)."""
    if os.path.exists(path):
        return path
    base = "0x6a8caf" if kind == "sky" else "0x00b140"
    edge = ",drawbox=x=0:y=0:w=iw:h=ih:color=red:t=6" if kind == "sky" else ""
    vf = (f"drawbox=x=0:y=ih*0.62:w=iw:h=ih*0.38:color=white:t=fill,drawbox=x=iw*0.36:y=ih*0.22:w=iw*0.28:h=ih*0.2:color=0xd9a37e:t=fill,"
          f"drawbox=x='20+mod(t*40,iw*0.6)':y=ih*0.5:w=iw*0.06:h=iw*0.06:color=0x2b8a3e:t=fill{edge}")
    if kind == "green":   # a torso narrower than the frame (shoulders), so the keyed backdrop is on both sides of it
        vf = ("drawbox=x=iw*0.2:y=ih*0.62:w=iw*0.6:h=ih*0.38:color=white:t=fill,drawbox=x=iw*0.36:y=ih*0.22:w=iw*0.28:h=ih*0.2:color=0xd9a37e:t=fill,drawbox=x=iw*0.44:y=ih*0.42:w=iw*0.12:h=ih*0.2:color=0xd9a37e:t=fill")
    subprocess.run([FF, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c={base}:s={w}x{h}:r=30:d={seconds}", "-f", "lavfi", "-i", f"sine=f=330:r=48000:d={seconds}", "-vf", vf,
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path], check=True)
    return path


def rec(duration: float, w: int, h: int) -> Dict[str, Any]:
    r = copy.deepcopy(REC)
    r["screened"] = True
    r["source"] = {**r["source"], "item": "x", "s3": {"bucket": "b", "key": "k"}, "rotation": 0, "w": w, "h": h}
    r["words"] = [x for x in r["words"] if x[1] <= duration - 0.2]
    r["source"]["duration"] = duration
    return r


def still(work: str, *, aspect: str, src: Tuple[int, int], layout: Optional[str] = None, captions: str = "source", cutout: Optional[str] = None, t: float = 3.0, duration: float = 20.0, look: Optional[str] = None,
          board_ask: Any = None, kind: str = "sky") -> np.ndarray:
    """One frame (RGB uint8, draft size) at second `t` of the first chunk of a recording of an invented clip `src` = (w, h) laid out as `layout` (None = a plain recording) in frame `aspect`."""
    os.environ.setdefault("WHITEBOARD_DIR", os.path.join(HERE, "fixtures", "whiteboard"))
    clip = make_clip(os.path.join(work, f"clip_{kind}_{src[0]}x{src[1]}.mp4"), *src, kind=kind)
    kw: Dict[str, Any] = {"aspect": aspect}
    if layout:
        kw.update(layout=layout)
    if cutout:
        kw.update(cutout=cutout)
    if look:
        kw.update(look=look)
    p, _info = rp.build_many([rec(duration, *src)], captions=captions, board_ask=board_ask, **kw)
    p = copy.deepcopy(p)
    w, h = SHAPES[aspect]
    p["frame"] = {"aspect": aspect, "resolution": "1080p"}
    tl = rr.build_timeline(p, video_id="v", width=w, height=h, frame=p["frame"])
    c = rr.chunk_plan(tl)[0]
    ct = rr.chunk_timeline(tl, c["lo"], c["hi"])
    out = os.path.join(work, f"chunk_{aspect.replace(':', 'x')}_{layout or 'plain'}_{kind}_{src[0]}x{src[1]}_{captions or 'nocap'}_{cutout or 'nocut'}.ts")
    rr.render_chunk(ct, 0, min(c["frames"], int(t * 30) + 2), out, source=clip, draft=True)
    size = rr.out_size_of(ct, True)
    raw = subprocess.run([FF, "-v", "error", "-i", out, "-vf", f"select=eq(n\\,{int(t * 30)}),format=rgb24", "-vframes", "1", "-f", "rawvideo", "-"], capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.uint8).reshape(size[1], size[0], 3).copy()


def dhash(img: np.ndarray, n: int = 16) -> int:
    """Difference hash of an RGB frame: grey, box-resized to (n + 1) x n, one bit per left-right gradient."""
    from PIL import Image

    g = Image.fromarray(img).convert("L").resize((n + 1, n), Image.BILINEAR)
    a = np.asarray(g, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def is_red(img: np.ndarray) -> np.ndarray:
    """The pixels of the clip's red frame line (the picture's edge marker)."""
    r, g, b = (img[..., i].astype(np.int16) for i in range(3))
    return (r > 200) & (g < 40) & (b < 40)   # (not the headline's own red rule, 222 / 74 / 52)
