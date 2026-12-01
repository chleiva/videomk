import json, os, subprocess, sys, tempfile
sys.path.insert(0, "/tmp/vmk-r333/backend/lambdas"); sys.path.insert(0, "/tmp/vmk-r333/backend")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")
from engine import media, recording_render as rr, recording_plan as rp, recording_finish as rf, pipeline
from engine.edit_director import wire
from engine.timeline import chunk_timeline
from tests.test_recording_render_r314 import _tl
from tests.test_edit_director_wire_r333 import REC, CATALOG, block, ROUTE, _lufs
SRC = "/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r314live/src/rec_es_test.mp4"
OUT = "/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r333"
FF = media.ffmpeg_bin()
pr = rr.probe(SRC); print("probe", {k: pr[k] for k in ("w", "h", "duration", "has_audio")})
rec = {**REC, "source": {**REC["source"], "duration": pr["duration"], "w": pr["w"], "h": pr["h"]}}
edl = wire.decide(rec, ROUTE, block(supplement=2), ask=None, catalog=CATALOG)
plan, info = rp.build_many([rec], captions="source", ready_aspects=("16:9", "9:16"), directed_spine=edl["spine"], aspect="16:9")
assert rp.validate(plan) == []
# stand-in library track (a soft chord): the real library is in S3, not touched here
music_src = os.path.join(OUT, "bed_src.wav")
subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=f=196:d=30", "-f", "lavfi", "-i", "sine=f=247:d=30", "-f", "lavfi", "-i", "sine=f=294:d=30", "-filter_complex", "[0:a][1:a][2:a]amix=inputs=3,aformat=channel_layouts=stereo,tremolo=f=0.3:d=0.2[a]", "-map", "[a]", music_src], check=True)
from engine import library
import numpy as np
from engine import audio
bed = os.path.join(OUT, "bed.wav")
audio.write_wav(bed, library.segment_audio(library.decode(music_src), plan["duration"]), audio.MIX_SR, channels=2)
plan["layers"]["music"] = {"track": "calm-pad-one", "level_db": -22, "duck_db": 8, "fade_in_s": 1.5, "fade_out_s": 2.0}
tl = _tl({**plan, "sources": [{**plan["sources"][0], "w": pr["w"], "h": pr["h"]}], "frame": None}) if False else None
from engine.handlers.timeline_handler import recording_timeline
from engine.format_options import frame_of
frame = frame_of(plan)
tl = rr.build_timeline(plan, video_id="vid", fps=30, width=frame["width"], height=frame["height"], frame=frame, probe_fn=None); tl["frame"] = frame
res = {}
for label, kw in (("voice_only", {}), ("with_music", {"music_wav": bed, "music": plan["layers"]["music"]})):
    out = os.path.join(OUT, f"{label}.m4a")
    info = rr.make_audio(tl, out, source_of=lambda s: SRC, lufs=-14.0, **kw)
    res[label] = {"lufs": _lufs(out), **{k: v for k, v in info.items() if k.startswith("music") or k == "levelled"}}
print(json.dumps(res, indent=1))
# stem check on the real voice
vo = os.path.join(OUT, "voice_only.m4a")
words = [w for w in rec["words"]]
