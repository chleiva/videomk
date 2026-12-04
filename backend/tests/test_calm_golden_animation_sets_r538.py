"""R538 calm pins of the two animation sets (docs/ANIMATION_SETS_R536.md 5.6: "two new pins are added (a fox on a children's topic, Amara on a business topic)").

Each pin runs the REAL decision with the knob `animation_sets_on` on (engine/art_direction.decide + policies: the set, the cast, the place the cast stands on) and then renders the presenter
scene of that decision through the real `Renderer` (invented, deterministic content, no model, no network): the fox on a children's topic on the drawn forest the creator picked
(tall_forest_clearing, shipped in the code), and Amara, cast by herself in a Presenters video about a sales meeting, in the glass meeting room the topic chose (shipped in the code).
The decision and the SHA-256 of every frame are pinned (a tolerant perceptual hash on another rendering stack, as tests/test_calm_golden_sketchboard_r434.py).

To re-record on purpose (only when the look of the sets may change, with the owner's say): `python tests/test_calm_golden_animation_sets_r538.py --write`.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "calm_golden_animation_sets_r538.json")
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, ".."))
os.environ["PRESENTERS"] = "1"

from tests.test_calm_golden_r341 import env_tag   # noqa: E402
from tests.test_calm_golden_sketchboard_r434 import POINTS, _ahash, _dist, _pres, _renderer, _scene, _timeline   # noqa: E402

KNOBS = {"animation_sets_on": True, "presenter_humans_on": True, "presenter_backdrops_on": True}
CASES = (
    # id, prompt, skills, options, timestamps
    ("fox_children_forest_9x16", "Explain to kids how bees make honey", ["kids-family"],
     {"look": "cartoon", "cast": ["fox"], "cast_set": "cartoon", "aspect": "9:16", "backdrop": {"id": "forest", "scene": "tall_forest_clearing"}}, [0.6, 3.2]),
    ("amara_business_room_16x9", "How to run a good sales meeting with a new client", ["finance-business"],
     {"look": "cartoon", "cast_set": "presenters", "aspect": "16:9"}, [0.6, 3.2]),
)


def decision(case) -> dict:
    from common import ai_knobs
    from engine import art_direction
    cid, prompt, skills, opts, _ = case
    ai_knobs.set(KNOBS)
    try:
        d = art_direction.decide(prompt, options=opts, skill_ids=skills, minutes=1.0, language="en", ask=None)
        v, _w, _p = art_direction.policies(d, prompt, options=opts, skill_ids=skills, minutes=1.0, expected_beats=8, language="en", vector_search=lambda q, a, k: [], ask=None)
        return {"summary": d.summary(), "stand": v.backdrop_ids()}
    finally:
        ai_knobs.set({})


def frame_records(case) -> dict:
    from common import ai_knobs
    from engine.renderer import release_caches
    cid, _prompt, _skills, opts, ts = case
    dec = decision(case)
    ai_knobs.set(KNOBS)
    try:
        release_caches()
        sc = _scene("presenter", _pres(list(dec["summary"]["cast"]), POINTS, dec["stand"][0]))
        r = _renderer(_timeline(opts["aspect"], sc, "720p", "v2"))
        out = {f"{cid}#decision": {"sha": hashlib.sha256(json.dumps(dec, sort_keys=True).encode()).hexdigest(), "ph": None}}
        for t in ts:
            im = r.frame_at(t)
            out["%s@%.2f" % (cid, t)] = {"sha": hashlib.sha256(im.tobytes()).hexdigest(), "ph": _ahash(im)}
        return out
    finally:
        ai_knobs.set({})


def all_records() -> dict:
    out = {}
    for c in CASES:
        out.update(frame_records(c))
    return out


def test_the_decisions_are_the_two_worlds():
    fox, amara = (decision(c) for c in CASES)
    assert fox["summary"]["cast"] == ["fox"] and fox["summary"]["cast_set"]["set"] == "cartoon" and fox["stand"] == ["tall_forest_clearing"]
    assert amara["summary"]["cast"] == ["amara"] and amara["summary"]["cast_set"] == {"set": "presenters", "by": "form", "why": "you"}
    assert amara["stand"][0] == "meeting_glass_16x9" and all(s.split("_")[0] in ("meeting", "studio", "office", "home", "coworking") for s in amara["stand"])


def test_the_two_set_pins_are_unchanged():
    gold = json.load(open(FIXTURE))
    got = all_records()
    assert set(got) == set(gold["frames"]), "the pinned case list changed"
    exact = gold["env"] == env_tag()
    bad = []
    for k, rec in got.items():
        g = gold["frames"][k]
        if rec["ph"] is None or exact:
            if rec["sha"] != g["sha"]:
                bad.append(k)
        else:
            bits, col = _dist(rec["ph"], g["ph"])
            if bits > 6 or col > 6:
                bad.append("%s (bits %d, colour %d)" % (k, bits, col))
    assert not bad, "the look of the animation sets changed for: %s" % ", ".join(bad)


if __name__ == "__main__":
    if "--write" in sys.argv:
        json.dump({"env": env_tag(), "frames": all_records()}, open(FIXTURE, "w"), indent=0, sort_keys=True)
        print("wrote", FIXTURE)
