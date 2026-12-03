"""R447 (docs/SCENE_I18N_R447.md): stills of a definition scene before and after the knob `scene_i18n_on`, on INVENTED words (no owner material, no model, no network).

  python backend/scripts/scene_i18n_stills_r447.py --out <dir>

Writes, for 16:9 and 9:16: `before_<aspect>.png` (the knob off: English ORIGIN / EXAMPLE labels, the planner's loose text under EXAMPLE) and `after_<aspect>.png` (the knob on: the label in the video's
language, a text that is not an example shown as a note), then `de_<aspect>.png` for all four aspects with a German video (long labels) and an origin plus a real example.
"""
import argparse
import copy
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))

from engine import scene_i18n  # noqa: E402
from engine.frame import Frame  # noqa: E402
from engine.renderer import Renderer  # noqa: E402

# Invented: a Spanish kitchen word, its meaning, and a plot fact under `example` (what the planner wrote loosely).
ES = {"term": "Fregón", "definition": "Ayudante de cocina travieso, vigilado y regañado por los cocineros mayores.", "example": "En realidad es el Maestro de Cocina"}
DE = {"term": "Küchenjunge", "definition": "Ein junger Gehilfe, der in der Küche Töpfe spült und Gemüse putzt.", "origin": "Seit dem 16. Jahrhundert belegt, aus dem Mittelhochdeutschen.",
      "example": "Der Küchenjunge trug die schweren Töpfe in die Spülküche."}


def timeline(aspect, props, language, i18n):
    fr = Frame.parse(aspect, "720p")
    scenes = [{"id": "s0", "type": "definition", "start": 0.0, "duration": 8.0, "props": copy.deepcopy(props), "words": [], "cues": [], "transition": "fade"}]
    tl = {"fps": 30, "width": fr.width, "height": fr.height, "frame": {"aspect": aspect, "resolution": "720p"}, "theme": "midnight", "duration": 8.0, "captions": False,
          "language": language, "scenes": scenes, "mood": "calm"}
    if i18n:
        scene_i18n.assign(scenes, {"language": language})
        tl["scene_i18n"] = scene_i18n.lang_code(language)
    return tl


def still(aspect, props, language, i18n, path):
    Renderer(timeline(aspect, props, language, i18n), image_loader=lambda k: None).frame_at(7.0).save(path)
    print(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    for aspect in ("16:9", "9:16"):
        tag = aspect.replace(":", "")
        still(aspect, ES, "es", False, os.path.join(a.out, f"before_{tag}.png"))
        still(aspect, ES, "es", True, os.path.join(a.out, f"after_{tag}.png"))
    for aspect in ("16:9", "9:16", "1:1", "4:5"):
        still(aspect, DE, "de", True, os.path.join(a.out, f"de_{aspect.replace(':', '')}.png"))


if __name__ == "__main__":
    main()
