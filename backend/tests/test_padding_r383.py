"""R383, flat padding around a recording (engine/padding.py, matting guard, panel crop; docs/VIDEO_MATTING_R344.md section 9).

Deterministic, no model, no AWS, no real person, USD 0. Synthetic frames only: a branded card (saturated frame, header, inner picture rectangle with a moving disc "person", a flat band below) and normal
frames (a textured wall and a moving disc, a table edge, a still slide). Nothing here may crop a normal picture; the card's inner rectangle is found and its live content is always inside it.
"""
import numpy as np
import pytest

from engine import matting, padding
from engine import recording_split as rs

W, H = 270, 480
RECT = (15, 100, 255, 400)   # x0, y0, x1, y1 of the inner picture


def _noise(rng, shape, amp):
    return rng.integers(-amp, amp + 1, shape).astype(np.int16)


def card(k: int, rng=None) -> np.ndarray:
    """A branded card: flat blue frame (a gentle diagonal gradient, static), a white header block, the inner rectangle with a textured dark wall and a disc 'person' that moves with k, a flat blue band below."""
    rng = rng or np.random.default_rng(k)
    yy, xx = np.mgrid[0:H, 0:W]
    img = np.zeros((H, W, 3), np.float32)
    img[...] = (20, 90, 255)
    img[..., 1] += (xx + yy) * 0.02
    img[40:70, 40:200] = (250, 250, 250)                                   # header text block (static)
    x0, y0, x1, y1 = RECT
    wall = np.array((30, 30, 120), np.float32) + _noise(rng, (y1 - y0, x1 - x0, 3), 18)   # live, noisy
    img[y0:y1, x0:x1] = wall
    cx, cy = 130 + 18 * np.sin(k), 250 + 10 * np.cos(k * 1.3)
    d = np.hypot(xx - cx, yy - cy)
    person = (d < 70) & (yy >= y0) & (yy < y1) & (xx >= x0) & (xx < x1)
    img[person] = np.array((200, 150, 120), np.float32) + _noise(rng, (int(person.sum()), 3), 6)
    return np.clip(img, 0, 255).astype(np.uint8)


def selfie(k: int) -> np.ndarray:
    """A normal frame: a textured wall everywhere (static pattern + sensor noise), a disc person that moves, a still desk edge at 70 % of the height."""
    rng = np.random.default_rng(100 + k)
    yy, xx = np.mgrid[0:H, 0:W]
    img = np.zeros((H, W, 3), np.float32)
    img[...] = (150, 140, 120)
    img += (np.sin(xx / 7.0) * np.cos(yy / 9.0) * 25)[..., None]
    img[int(H * 0.7):] = (90, 70, 50)
    img += _noise(rng, (H, W, 3), 6)   # a camera's noise (std ~3.5)
    cx, cy = 135 + 40 * np.sin(k * 0.7), 230 + 25 * np.cos(k)
    d = np.hypot(xx - cx, yy - cy)
    img[d < 90] = (205, 160, 130)
    return np.clip(img, 0, 255).astype(np.uint8)


# ----------------------------------------------------------------------------------------------- the rectangle
def test_a_branded_card_gives_its_inner_rectangle_and_the_live_picture_is_inside_it():
    frames = [card(k) for k in range(5)]
    c = padding.content_rect(frames)
    assert c and set(c["found"]) == {"top", "bottom", "left", "right"}
    x, y, w, h = round(c["x"] * W), round(c["y"] * H), round(c["w"] * W), round(c["h"] * H)
    assert abs(x - RECT[0]) <= 3 and abs(y - RECT[1]) <= 3 and abs(x + w - RECT[2]) <= 3 and abs(y + h - RECT[3]) <= 3
    assert x >= RECT[0] and y >= RECT[1] and x + w <= RECT[2] and y + h <= RECT[3]   # rounded INWARD: the edge line is not kept
    # never a face: every pixel that moves between the frames is inside the rectangle
    stack = np.stack([f.astype(np.int16) for f in frames])
    moving = (stack.max(0) - stack.min(0)).sum(2) > 30
    ys, xs = np.nonzero(moving)
    assert xs.min() >= RECT[0] and xs.max() < RECT[2] and ys.min() >= RECT[1] and ys.max() < RECT[3]   # all live pixels are inside the true picture ...
    inner = moving[y:y + h, x:x + w].sum() / moving.sum()
    assert inner > 0.97   # ... and the crop keeps all but its one-pixel edge line of them (the only thing lost: the picture's own outermost row/column)


def test_normal_pictures_are_never_cropped():
    assert padding.content_rect([selfie(k) for k in range(5)]) is None                     # a wall, a desk edge, a person: no padding
    assert padding.content_rect([selfie(0)] * 5) is None                                    # a still image: cannot tell padding from content
    assert padding.content_rect([card(0)] * 5) is None                                      # even the card, when nothing moves
    assert padding.content_rect([selfie(0), selfie(1)]) is None                             # too few frames
    assert padding.content_rect([selfie(0), selfie(1), np.zeros((10, 10, 3), np.uint8)]) is None   # different sizes


def test_a_moving_thing_in_the_padding_strip_means_do_nothing():
    frames = []
    for k in range(5):
        f = card(k)
        f[10:60, 100 + 40 * k:140 + 40 * k] = (255, 0, 0) if k % 2 else (0, 255, 0)      # an animated burned-in sticker in the header strip
        frames.append(f)
    c = padding.content_rect(frames)
    assert c is None or "top" not in c["found"]   # the header strip is not static any more: it is not padding, nothing is cut from the top
    frames = [selfie(k) for k in range(5)]
    for k, f in enumerate(frames):
        f[:, :14] = (20, 90, 255)      # a flat static strip at the side but the picture itself is a normal one
    c = padding.content_rect(frames)
    assert c is None or (c["x"] * W <= 20 and set(c["found"]) <= {"left"})


def test_crop_box_is_even_inside_the_frame_and_shared():
    c = {"x": 0.05926, "y": 0.2125, "w": 0.88148, "h": 0.61875}
    x, y, w, h = padding.crop_box(1080, 1920, c)
    assert (x, y, w, h) == (64, 408, 950, 1188) and w % 2 == 0 and h % 2 == 0
    assert padding.crop_filter(1080, 1920, c) == "crop=950:1188:64:408" and padding.crop_filter(1080, 1920, None) == ""
    assert padding.crop_box(1080, 1920, {**c, "box": [60, 404, 960, 1190]}) == (60, 404, 960, 1190)


# ----------------------------------------------------------------------------------------------- the panel
def test_the_panel_has_the_cards_shape_and_the_graph_crops_the_same_pixels():
    c = {"x": 0.05926, "y": 0.2125, "w": 0.88148, "h": 0.61875}
    sh = rs.content_aspect(1080, 1920, c)
    assert sh == (64, 408, 950, 1188)
    geo = rs.geometry("left", True, "neon", sh[2] / sh[3])
    pn = geo["panel"]
    crop = rs.panel_crop(1080, 1920, pn["w"], pn["h"], c)
    assert crop["mode"] == "fill" and crop["box"] == [64, 408, 950, 1188]
    g = rs.panel_graph({}, crop, pn["w"], pn["h"], 30)
    assert "crop=950:1188:64:408," in g and f"scale={pn['w']}:{pn['h']}" in g
    plain = rs.panel_crop(1080, 1920, 568, 1008)
    assert plain == {"mode": "fill", "x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0} and "crop=" not in rs.panel_graph({}, plain, 568, 1008, 30)   # no content: exactly as before


# ----------------------------------------------------------------------------------------------- the zone
def test_flat_saturated_band_is_padding_but_people_and_walls_are_not():
    f = card(0)
    z = padding.padding_zone(f)
    assert z[RECT[3] + 6:].mean() > 0.97                                   # the band below the picture
    assert z[RECT[1]:RECT[3], RECT[0]:RECT[2]].mean() < 0.01              # nothing inside the picture
    d = np.hypot(*(np.mgrid[0:H, 0:W] - np.array([250, 130])[:, None, None]))
    assert not z[(d < 60)].any()
    assert not padding.padding_zone(selfie(0)).any()                       # a normal frame: no zone
    grey = np.full((H, W, 3), 128, np.uint8)
    assert not padding.padding_zone(grey).any()                            # a grey/white/black flat wall is not saturated: left to the model (R344 keeps those)


def test_a_flat_shirt_that_shades_is_not_padding():
    yy, xx = np.mgrid[0:H, 0:W]
    img = selfie(0).copy()
    shade = (yy - 200) * 0.25 + 100
    img[200:] = np.stack([np.clip(shade[200:], 0, 255), np.full((H - 200, W), 20.0), np.full((H - 200, W), 30.0)], 2).astype(np.uint8)   # a red shirt filling the lower half, 70 grey levels of shading
    assert not padding.padding_zone(img).any()


# ----------------------------------------------------------------------------------------------- the mask
class _EverythingIsPerson:
    """A bad model: calls the whole frame a person (what the 256 px model does with a flat saturated band under a torso)."""
    size = (256, 256)

    def __init__(self, kind, threads=2):
        pass

    def fit(self, w, h):
        return w, h

    def small(self, rgb):
        return rgb

    def confidence(self, small):
        return np.ones(small.shape[:2], np.float32)


def _video(path, frames):
    import subprocess

    from engine import media

    p = subprocess.Popen([media.ffmpeg_bin(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", "25", "-i", "-", "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", str(path)], stdin=subprocess.PIPE)
    for f in frames:
        p.stdin.write(f.tobytes())
    p.stdin.close()
    assert p.wait() == 0


def _alpha_of(mp4, size, n=3):
    import subprocess

    from engine import media

    r = subprocess.run([media.ffmpeg_bin(), "-v", "error", "-i", str(mp4), "-vf", f"select=eq(n\\,{n})", "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(size[1], size[0])


def test_the_guard_drops_padding_from_the_mask_and_the_crop_gives_the_panel_shape(tmp_path, monkeypatch):
    monkeypatch.setattr(matting, "Segmenter", _EverythingIsPerson)
    monkeypatch.setattr(matting, "unavailable_reason", lambda mode: None)
    src = tmp_path / "card.mp4"
    _video(src, [card(k) for k in range(12)])
    out = tmp_path / "a.mp4"
    st = matting.alpha_video(str(src), str(out), duration=0.4, edge_choke_px=0.01, edge_decontam=0.01)
    a = _alpha_of(out, st["size"]).astype(float) / 255
    band = a[int(a.shape[0] * (RECT[3] + 8) / H):]
    assert band.mean() < 0.02 and st["padding_cut"] > 0.1 and not st["cropped"]           # the bad model's band is gone
    assert a[int(a.shape[0] * 0.3):int(a.shape[0] * 0.7), int(a.shape[1] * 0.3):int(a.shape[1] * 0.7)].mean() > 0.9   # the picture's middle (it called person) is kept
    off = matting.alpha_video(str(src), str(tmp_path / "b.mp4"), duration=0.4, padding_guard=False)
    assert _alpha_of(tmp_path / "b.mp4", off["size"]).astype(float).mean() / 255 > 0.95   # (guard off: the old behaviour, all person)
    c = padding.content_rect([card(k) for k in range(5)])
    crop = {**c, "box": list(padding.crop_box(W, H, c))}
    cr = matting.alpha_video(str(src), str(tmp_path / "c.mp4"), duration=0.4, crop=crop)
    assert cr["cropped"] and cr["size"][0] / cr["size"][1] == pytest.approx(crop["box"][2] / crop["box"][3], abs=0.01)   # the mask has exactly the panel's shape


def test_a_mask_that_is_only_padding_is_refused_with_a_typed_reason(tmp_path, monkeypatch):
    class OnlyBand(_EverythingIsPerson):
        def confidence(self, small):
            c = np.zeros(small.shape[:2], np.float32)
            c[int(small.shape[0] * 0.85):] = 1.0
            return c

    monkeypatch.setattr(matting, "Segmenter", OnlyBand)
    src = tmp_path / "card.mp4"
    _video(src, [card(k) for k in range(12)])
    with pytest.raises(matting.MattingError) as e:
        matting.alpha_video(str(src), str(tmp_path / "a.mp4"), duration=0.4)
    assert "CUTOUT_MASK_PADDING_ONLY" in matting.reason_of(e.value)


def test_a_normal_video_is_untouched_by_the_guard(tmp_path, monkeypatch):
    class Disc(_EverythingIsPerson):
        def confidence(self, small):
            yy, xx = np.mgrid[0:small.shape[0], 0:small.shape[1]]
            return (np.hypot(xx - small.shape[1] / 2, yy - small.shape[0] * 0.48) < small.shape[1] * 0.33).astype(np.float32)

    monkeypatch.setattr(matting, "Segmenter", Disc)
    src = tmp_path / "selfie.mp4"
    _video(src, [selfie(k) for k in range(12)])
    on = matting.alpha_video(str(src), str(tmp_path / "on.mp4"), duration=0.4)
    off = matting.alpha_video(str(src), str(tmp_path / "off.mp4"), duration=0.4, padding_guard=False)
    assert on["padding_cut"] == 0.0
    a, b = _alpha_of(tmp_path / "on.mp4", on["size"]).astype(int), _alpha_of(tmp_path / "off.mp4", off["size"]).astype(int)
    assert np.abs(a - b).max() <= 2   # identical (h264 noise only)
