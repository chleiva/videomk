"""R246: R256's `clips get their share` on the cartoon path. The story step (curate.make_story, the plan step's `story`) does not know the look, so the clips the story left out as SURPLUS are brought back
(`curate.top_up_clips`) in a cartoon request too; the director then puts every chosen clip on the SCREEN of a presenter scene (a moment of its own), a clip with speech keeps its own sound and nobody talks over it.
Clips the story calls OFF-TOPIC stay out (the live check's NASA and street clips in a trip story were: that is the story's editorial choice, not a loss). Recorded story answers, no model, USD 0."""
import copy
import json

import pytest

from common import understand as U
from engine import clip_capacity as CC, curate, media_plan as MP, plan as plan_mod
from tests import test_v3_director as TD
from tests.test_media_any_look_m0 import stage   # noqa: F401  (autouse: the stage's look switches)
from tests.test_story_sees_moments_r251 import ask_with, ch, mom, photos, story_answer


def four_clips():
    base = {"w": 720, "h": 1280, "audio": True, "lines": [], "speech": ""}
    return [{**base, "id": "V1", "duration": 5.5, "summary": "A castle ruin on a hill in spring light", "key": "k1", "audio_key": None, "audio": False},
            {**base, "id": "V2", "duration": 5.0, "summary": "A street at dusk with a band playing music", "key": "k2", "audio_key": "a2"},
            {**base, "id": "V3", "duration": 5.0, "summary": "A night street with people walking and shops lit", "key": "k3", "audio_key": "a3"},
            {**base, "id": "V4", "duration": 5.5, "summary": "Astronauts in red hats greeting the camera", "key": "k4", "audio_key": "a4", "speech": "Greetings to planet Earth all of our friends and family"}]


def one_clip_story(reason):
    """The story used V2 only and says why it left the other three out."""
    return story_answer([ch("A", mom(["P1", "P2"], layout="sequence"), mom(clips=["V2"], note="the street"), mom(["P3", "P4"], layout="sequence"), mom(["P5"], role="closing"))],
                        unused=[{"id": c, "reason": reason} for c in ("V1", "V3", "V4")])


def test_the_clips_the_story_called_surplus_come_back_for_their_share_in_any_look():
    a = four_clips()
    share = CC.clip_share_s(51.0, 44.0, sum(CC.clip_seconds([x])[0] for x in a))               # the live shape: 1 minute, 44 photos, 4 clips
    assert share >= 18.0
    st = curate.make_story("trip", 1.0, photos(30, True), ask_with(one_clip_story("surplus")), clips=a, pool_photos=None)
    kept = st["clips"]
    assert len(kept) >= 3 and "V2" in kept                                                         # the share is filled from the surplus ones: the speech clip first (what no photo can give)
    assert "V4" in kept                                                                             # speech first
    assert sum(CC.clip_seconds([x])[0] for x in a if x["id"] in kept) <= share + 6.0
    off = curate.make_story("trip", 1.0, photos(30, True), ask_with(one_clip_story("off-topic")), clips=a, pool_photos=None)
    assert off["clips"] == ["V2"]                                                                   # an off-topic clip is the story's editorial choice: it stays out


def _cartoon(story, assets, n_photos=12, aspect="9:16"):
    fx = copy.deepcopy(TD.fixture("cartoon_2min"))
    fx["request"]["options"] = {"look": "cartoon", "cast": ["david", "mateo"], "extras": ["board"], "aspect": aspect, "own_media_only": True}
    fx["s1"][0]["voices"] = [{"id": "david"}, {"id": "mateo"}]
    for i, b in enumerate(fx["s1"][0]["beats"]):
        b["speaker"] = ["david", "mateo"][i % 2]
    ph = [{"id": f"P{i}", "key": f"generation/v2/x/assets/user_P{i}.jpg", "w": 1200, "h": 800, "orientation": "landscape", "caption": f"neutral caption {i}"} for i in range(1, n_photos + 1)]
    return TD.run(fx, photos=ph, story=story, video_assets=assets)


def test_a_topped_up_clip_lands_on_a_screen_scene_of_its_own_and_the_speech_one_plays_alone(monkeypatch):
    a = four_clips()
    st = curate.make_story("trip", 1.0, photos(12, True), ask_with(one_clip_story("surplus")), clips=a, pool_photos=None)
    chosen = U.chosen_view(a, st["clips"])
    assert {x["id"] for x in chosen} >= {"V2", "V4"}
    res, _ = _cartoon(st, copy.deepcopy(chosen))
    plan = res["plan"]
    assert res["legit"] and plan["look"]["recipe"] == "conversation_board" and all(b["scene"]["type"] == "presenter" for b in plan["beats"])
    shown = MP.shown_ids(plan)
    assert shown >= {x["id"] for x in chosen}                                                       # every chosen clip is on a screen scene (a presenter), none as a full-frame clip
    assert not any(b["scene"]["type"] == "clip" for b in plan["beats"])
    speech = [b for b in plan["beats"] if b["scene"]["props"].get("user_clip") == "V4" and b.get("silent")]
    assert speech and all(b["narration"] == "" and b["hold"] >= 5.4 for b in speech)                # the speech clip: its own beat, silent for its whole length, its own sound, nobody talks over it
    assert not any(b["scene"]["props"].get("user_clip") == "V4" and b.get("narration") and not b["scene"]["props"].get("held") and "freeze" not in b["scene"]["props"] for b in plan["beats"])
    assert MP.fit_photo_sequences(plan) is not None


def test_the_story_and_the_capacity_clause_do_not_depend_on_the_look():
    import inspect
    from engine.handlers import plan_handler
    assert "clip_share_s" in inspect.getsource(curate) and "top_up_clips" in inspect.getsource(curate) and "cartoon" not in inspect.getsource(curate)
    src = inspect.getsource(plan_handler)
    calls = [line for line in src.splitlines() if "make_story(" in line or "story_capacity(" in line or "curate.curate(" in line]
    assert calls and not any("look" in line for line in calls)                                        # the story step is called without the look: the same for every look
