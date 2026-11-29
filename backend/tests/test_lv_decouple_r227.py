"""R227 task 0: the long-video package no longer touches the 5-second clip path. The ffmpeg locator and the `ffmpeg -i` text parser live in common/ffmpeg_tools.py; common/vidup_media.py re-exports them unchanged.
What is proven: a fresh interpreter that imports every long-video module loads no clip module at all (so deleting the clip path later cannot break long videos), and the old names still work."""
import json
import os
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "lambdas"))
CLIP_MODULES = ("common.vidup", "common.vidup_media", "common.vidup_prepare", "common.library_video", "common.library_video_raw", "common.clip_config", "vidup_api", "vidup_analyse", "prepare_media", "video_brief")
LV_IMPORTS = ["lv", "lv.media", "lv.cutlist", "lv.chunks", "lv.scenes", "lv.frames", "lv.passes", "lv.pipeline", "lv.stt", "lv.stt_chunks", "lv.entries", "lv.jobs", "lv.pricing", "lv.eta", "lv.settle", "lv.trim", "lv.credits", "common.lv_credits",
              "common.ffmpeg_tools", "lv_handlers", "lv_api"]


def _loaded_after_importing(mods):
    code = ("import sys, json\nsys.path.insert(0, %r)\nimport importlib\nfor m in %r:\n    importlib.import_module(m)\nprint(json.dumps(sorted(sys.modules)))" % (ROOT, mods))
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "HOME", "TMPDIR", "LANG", "VIRTUAL_ENV")}
    env.update({"AWS_DEFAULT_REGION": "us-west-2", "AWS_ACCESS_KEY_ID": "test", "AWS_SECRET_ACCESS_KEY": "test", "PYTHONDONTWRITEBYTECODE": "1"})
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=120, env=env)
    assert out.returncode == 0, out.stderr[-600:]
    return set(json.loads(out.stdout.strip().splitlines()[-1]))


def test_importing_every_long_video_module_loads_no_clip_module():
    loaded = _loaded_after_importing(LV_IMPORTS)
    assert not [m for m in CLIP_MODULES if m in loaded], [m for m in CLIP_MODULES if m in loaded]
    assert "common.ffmpeg_tools" in loaded


def test_the_lv_sources_name_no_clip_module():
    """Belt and braces: no lv file, the two lv Lambdas or the credits module mentions a clip module in an import."""
    files = [os.path.join(ROOT, "lv", f) for f in os.listdir(os.path.join(ROOT, "lv")) if f.endswith(".py")] + [os.path.join(ROOT, p) for p in ("lv_api.py", "lv_handlers.py", os.path.join("common", "lv_credits.py"), os.path.join("common", "lv_plan.py"))]
    for p in files:
        for ln in open(p, encoding="utf-8"):
            s = ln.strip()
            if s.startswith(("import ", "from ")) or s.startswith("from common import") or "import vidup" in s:
                assert "vidup" not in s and "library_video" not in s and "clip_config" not in s, (p, s)


def test_vidup_media_re_exports_the_same_objects():
    from common import ffmpeg_tools as T, vidup_media as M
    assert M.ffmpeg_bin is T.ffmpeg_bin and M.ffprobe_bin is T.ffprobe_bin and M.parse_ffmpeg_text is T.parse_ffmpeg_text
    from lv import media
    assert media.VM is T


def test_the_text_parser_reads_ffmpeg_output():
    from common.ffmpeg_tools import parse_ffmpeg_text
    text = ("Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'a.mp4':\n  Duration: 01:02:03.50, start: 0.000000, bitrate: 900 kb/s\n"
            "  Stream #0:0(und): Video: h264 (High), yuv420p, 1920x1080, 900 kb/s, 29.97 fps, 29.97 tbr, 30k tbn\n"
            "  Stream #0:1(und): Audio: aac (LC), 48000 Hz, stereo, fltp, 128 kb/s\n")
    f = parse_ffmpeg_text(text)
    assert f["duration"] == 3723.5 and f["video"]["w"] == 1920 and f["video"]["h"] == 1080 and f["video"]["codec"] == "h264" and abs(f["video"]["fps"] - 29.97) < 1e-9 and f["audio"]["codec"] == "aac" and f["streams"] == 2
