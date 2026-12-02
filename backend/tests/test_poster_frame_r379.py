"""R379: the poster is a frame of the finished render: deterministic moment, blank frames skipped, own aspect, no blur fill/overlay; backfill dry run."""
import os
import shutil
import subprocess
import sys

import pytest
from PIL import Image, ImageDraw

from engine import poster_frame as pf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))


def board(size=(360, 640), content=True):
    im = Image.new("RGB", size, (0, 0, 0))
    if content:
        d = ImageDraw.Draw(im)
        for i in range(8):
            d.rectangle((20 + i * 30, 40 + i * 50, 80 + i * 30, 70 + i * 50), fill=(0, 255, 200) if i % 2 else (255, 40, 200))
    return im


def test_target_time_window():
    assert pf.target_time(60) == 4.0 and pf.target_time(20) == 4.0 and pf.target_time(30) == 4.0
    assert pf.target_time(12) == 2.5          # 20 % is 2.4: lifted to the 2.5 s floor
    assert pf.target_time(4) == 1.6           # a short video: never past 40 %
    assert pf.target_time(0) == 0.0


def test_picks_target_when_populated():
    calls = []

    def grab(t):
        calls.append(t)
        return board()
    im, t = pf.choose(40, grab)
    assert t == 4.0 and calls == [4.0] and im.size == (360, 640)


def test_skips_blank_frames_then_takes_content():
    def grab(t):
        return board(content=t >= 5.0)   # black until 5 s
    im, t = pf.choose(40, grab)
    assert t == 5.5 and not pf.is_blank(im)
    assert pf.is_blank(Image.new("RGB", (64, 64), (255, 255, 255)))   # blank paper
    assert pf.is_blank(Image.new("RGB", (64, 64), (3, 3, 3)))


def test_all_blank_takes_most_contrast_and_none_when_unreadable():
    seq = {}

    def grab(t):
        im = Image.new("RGB", (64, 64), (0, 0, 0))
        im.putpixel((1, 1), (255, 255, 255)) if not seq else None
        seq[t] = 1
        return im
    got = pf.choose(20, grab)
    assert got is not None and got[1] == pf.candidates(20)[0]
    assert pf.choose(20, lambda t: None) is None


def test_deterministic():
    assert pf.candidates(33.3) == pf.candidates(33.3) and pf.candidates(33.3)[0] == 4.0
    assert all(t <= 33.3 - 0.5 for t in pf.candidates(33.3))
    assert pf.candidates(3)[-1] <= 2.5


@pytest.mark.parametrize("size,aspect", [((1080, 1920), "9:16"), ((1920, 1080), "16:9"), ((1080, 1080), "1:1"), ((864, 1080), "4:5")])
def test_own_aspect_and_size_no_fill(size, aspect):
    src = board((size[0] // 4, size[1] // 4))
    big = src.resize(size)
    out = pf.fit(big)
    assert max(out.size) == min(1280, max(size)) and abs(out.width / out.height - size[0] / size[1]) < 0.01
    built = pf.build(out, "A title", aspect=aspect)
    import io
    own = Image.open(io.BytesIO(built["own"]))
    assert own.size == out.size   # the poster is the frame itself: same shape, nothing added around it
    px = own.convert("RGB").getpixel((3, own.height - 3))
    assert px[0] < 40 and px[1] < 40 and px[2] < 40   # bottom edge still the board's black (no ribbon, scrim or blur fill)
    assert Image.open(io.BytesIO(built["og"])).size == (1200, 630)


def _ffmpeg():
    try:
        from engine import media
        return media.ffmpeg_bin()
    except Exception:
        return shutil.which("ffmpeg")


@pytest.mark.skipif(not _ffmpeg(), reason="no ffmpeg")
def test_real_clip_black_intro_then_board(tmp_path):
    ff = _ffmpeg()
    clip = str(tmp_path / "c.mp4")
    # 9:16 clip, 12 s: black for 5 s, then a bright test pattern (synthetic: no model, no render)
    cmd = [ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=270x480:r=10:d=5", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=10:d=7",
           "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]", "-map", "[v]", "-pix_fmt", "yuv420p", clip]
    subprocess.run(cmd, check=True)
    im, t = pf.from_video(ff, clip, 12.0)
    assert t >= 5.0 and not pf.is_blank(im) and im.size == (270, 480)


def test_finalize_make_poster_writes_both_and_falls_back(monkeypatch, tmp_path):
    from engine.handlers import finalize_handler as fh
    put = {}
    monkeypatch.setattr(fh.awsio, "put_bytes", lambda k, b, ct, bkt=None, **kw: put.setdefault(k, len(b)))
    monkeypatch.setattr(fh.media, "ffprobe_duration", lambda p: 30.0)
    monkeypatch.setattr(pf, "from_video", lambda ff, src, d: (board(), 4.0))
    out = fh.make_poster({"title": "T", "frame": {"aspect": "9:16"}}, "x.mp4", "videos/u/v/", 2)
    assert out["cover_uri"].endswith("videos/u/v/r2_poster.jpg") and out["cover_og_uri"].endswith("r2_poster_og.jpg") and out["poster_t"] == "4.0" and len(put) == 2
    monkeypatch.setattr(pf, "from_video", lambda ff, src, d: None)
    assert fh.make_poster({"title": "T"}, "x.mp4", "videos/u/v/", 2) == {}
    monkeypatch.setattr(pf, "from_video", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    assert fh.make_poster({"title": "T"}, "x.mp4", "videos/u/v/", 2) == {}


def test_backfill_dry_run_writes_nothing():
    import poster_backfill as pb

    class S3:
        def __getattr__(self, n):
            raise AssertionError("dry run touched S3: " + n)

    class T:
        def update_item(self, **k):
            raise AssertionError("dry run wrote the table")
    items = [{"video_id": "v1", "user_id": "u", "status": "COMPLETE", "video_uri": "s3://b/videos/u/v1/r1.mp4"},
             {"video_id": "v2", "user_id": "u", "status": "COMPLETE", "video_uri": "s3://b/videos/u/v2/r1.mp4", "poster_src": "final"},
             {"video_id": "v3", "user_id": "u", "status": "FAILED"},
             {"video_id": "v4", "user_id": "u", "status": "COMPLETE", "video_uri": "s3://b/videos/other/v4/r1.mp4"}]
    c = pb.run(iter(items), S3(), T(), apply=False, log=lambda s: None)
    assert c["would"] == 1 and c["unsafe"] == 1 and c["skipped"] == 2
    assert pb.process(items[3], S3(), T(), True, "ffmpeg") == "unsafe"
