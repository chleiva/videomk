"""Scene pictures for the debug fake server (R260): draws eight real scenes (title, gallery, list, chart, big number, quote, photo, diagram) with the engine's own renderer, takes the frame at the poster
   time (engine/scene_posters.rel_time) and writes N_s.jpg / N_l.jpg, the two sizes the server makes. Usage: python mobile/android/scripts/scene_preview_fixtures.py <out dir>; then scripts/scene-preview-shots.sh <out dir> <captures dir>."""
import sys, io, json
import os
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "backend", "lambdas"))
OUT = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "scene_posters")
os.makedirs(OUT, exist_ok=True)
from PIL import Image, ImageDraw
from engine.renderer import Renderer
from engine.scenes import SCENES
from engine import scene_posters as sp

def photo(w=2400, h=1400, top=(110, 160, 230), bottom=(70, 120, 60)):
    im = Image.new("RGB", (w, h)); d = ImageDraw.Draw(im)
    for y in range(h):
        k = y / h
        c = tuple(int(top[i] * (1 - k) + bottom[i] * k) for i in range(3)); d.line([(0, y), (w, y)], fill=c)
    d.polygon([(0, h * .7), (w * .25, h * .35), (w * .5, h * .65), (w * .75, h * .3), (w, h * .7), (w, h), (0, h)], fill=(70, 80, 95))
    d.ellipse([w * .8, h * .08, w * .88, h * .08 + w * .08], fill=(255, 240, 200))
    return im
photos = {"a": photo(), "b": photo(top=(240, 170, 120), bottom=(60, 90, 50)), "c": photo(top=(120, 120, 200), bottom=(40, 60, 70))}
specs = [
 ("title", {"title": "A weekend in the mountains", "subtitle": "Trails, lakes and views"}),
 ("gallery", {"assets": ["a", "b", "c"], "credits": ["", "", ""], "alt": "Mountain morning"}),
 ("bullets", {"heading": "The walk", "items": ["Lodge and viewpoints", "Up to the ridge", "Smiles along the way"]}),
 ("chart", {"kind": "bar", "labels": ["Mon", "Tue", "Wed", "Thu"], "values": [3, 7, 5, 9], "title": "Kilometres walked", "unit": ""}),
 ("stat", {"value": "400 m", "label": "down to the valley"}),
 ("quote", {"text": "The quiet of the ridge path", "attribution": "A hiker"}),
 ("image", {"asset": "b", "ken_burns": "left", "alt": "lookout platform"}),
 ("diagram", {"nodes": [{"id": "a", "label": "Lodge"}, {"id": "b", "label": "Valley"}, {"id": "c", "label": "Lake"}], "edges": [["a", "b", "down"], ["b", "c", "on"]]}),
]
scenes = []
t = 0.0
for i, (k, p) in enumerate(specs):
    d = 8.0
    scenes.append({"id": f"b{i:07d}", "type": k, "start": t, "duration": d, "props": p, "words": [["hello", 0.4, 0.8]], "cues": [round(c,3) for c in SCENES[k][1](p, d)[:8]], "transition": "fade"})
    t += d
tl = {"fps": 30, "width": 1920, "height": 1080, "theme": "midnight", "captions": False, "duration": t, "scenes": scenes, "mood": "calm", "language": "en"}
loader = lambda key: photos.get(key)
r = Renderer(tl, loader)
for i, sc in enumerate(scenes):
    im = r.frame_at(sc["start"] + sp.rel_time(sc)).convert("RGB")
    open(f"{OUT}/{i}_l.jpg", "wb").write(sp._jpeg(im, 1080, 82))
    open(f"{OUT}/{i}_s.jpg", "wb").write(sp._jpeg(im, 480, 78))
print("ok", len(scenes)); [print(sc["type"], sc["cues"], sp.rel_time(sc)) for sc in scenes]
