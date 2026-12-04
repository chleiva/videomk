"""Offline probe for the pictures-choice review (no model, no network, USD 0).

For each creator choice: what the look decision gives, what the prompt Case allows (stock photos, stock clips), whether the
beat-sheet prompt carries the picture-density rule (the R430 'VISUAL TOPIC' note) when S0 answers visual false / true,
and what the words reader makes of picture words. Run with the backend venv; argv[1] = the worktree's backend/lambdas.
"""
import json
import os
import sys

sys.path.insert(0, sys.argv[1])
os.environ.setdefault("WHITEBOARD", "1")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-west-2")

from common import ai_knobs, creative_brief, look_choice  # noqa: E402
from engine import art_direction, plan as plan_mod  # noqa: E402
from engine.v3 import small  # noqa: E402
from engine.v3.prompts import case as case_mod, genres  # noqa: E402

fixture = json.load(open(sys.argv[2]))
ai_knobs.set(fixture["ai"])          # the knobs of the AI-news video (every quality knob on)
creative_brief.use(True, False)      # keyword reader (no model)

NEWS = ["news-explainer", "explainer-education"]
HIST = ["history-story"]
PROMPT = "Explain everything that is happening to AI this week"
PHOTOS = [{"id": "P1"}, {"id": "P2"}]

rows = [
    ("Auto (no field), web research", {}, PROMPT, None, "web", NEWS),
    ("Auto, encyclopedia research", {}, PROMPT, None, "encyclopedia", NEWS),
    ("Real (look=real), web", {"look": "real"}, PROMPT, None, "web", NEWS),
    ("Real, ingredients stock_photo only, web", {"look": "real", "ingredients": ["stock_photo"]}, PROMPT, None, "web", NEWS),
    ("Real, ingredients stock_video only, encyclopedia", {"look": "real", "ingredients": ["stock_video"]}, PROMPT, None, "encyclopedia", NEWS),
    ("Real, max_images_per_minute 0", {"look": "real"}, PROMPT, None, "encyclopedia", NEWS),
    ("Sketch (look=whiteboard)", {"look": "whiteboard"}, PROMPT, None, "encyclopedia", NEWS),
    ("Mix (real + sketch ingredients), 1 min", {"look": "real", "ingredients": ["stock_photo", "stock_video", "sketch"], "target_minutes": 1.0}, PROMPT, None, "encyclopedia", NEWS),
    ("Words 'use real photos', Auto", {}, PROMPT + ", use real photos", None, "web", NEWS),
    ("Words 'with lots of photos', Auto", {}, PROMPT + ", with lots of photos", None, "web", NEWS),
    ("Words 'no pictures, only text', Auto", {}, PROMPT + ", no pictures, only text", None, "web", NEWS),
    ("Own photos attached, Auto", {}, PROMPT, PHOTOS, "encyclopedia", NEWS),
    ("Own photos attached, Real", {"look": "real"}, PROMPT, PHOTOS, "encyclopedia", NEWS),
    ("Own media only", {"own_media_only": True}, PROMPT, PHOTOS, "encyclopedia", NEWS),
    ("Auto, history topic (Silk Road kind)", {}, "The Silk Road", None, "encyclopedia", HIST),
]

out = []
for label, opts, prompt, photos, mode, skills in rows:
    d = art_direction.decide(prompt, options=opts, skill_ids=skills, photos=photos, research_mode=mode, minutes=float(opts.get("target_minutes", 1.0)), language="en", ask=None)
    rate = 0.0 if "max_images_per_minute 0" in label else None
    c = case_mod.case_from_v2(direction=d, options=opts, minutes=1.0, allow_clips=mode != "web", max_images_per_minute=rate, photos=photos)
    notes = {}
    for said in (False, True):
        vis = small.visual_topic(skills, said)
        g = genres.genre_guide(skills, c, visual_topic=vis)
        notes["S0 visual " + str(said).lower()] = "VISUAL TOPIC" in g
    words = creative_brief.read_words(prompt)
    out.append({"choice": label, "look_chosen": d.chosen, "recipe": d.recipe if hasattr(d, "recipe") else None, "direction_look": d.look,
                "case": {"look": c.look, "stock_photos": c.images, "stock_clips": c.clips, "own_photos": c.photos, "own_only": c.own_only},
                "density_rule_in_prompt": notes, "words_read": {k: (v["value"], v["stance"]) for k, v in words.items()},
                "photo_ceiling_per_min": plan_mod.image_rate(rate)})

# the honest-record check: the art-direction measure of the AI-news plan
m = art_direction.measure(fixture, look="real")
out.append({"measure_ai_news_plan": m})
print(json.dumps(out, indent=1))
