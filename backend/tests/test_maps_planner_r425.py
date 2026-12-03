"""R425 (slice S3, maps v2), the planner half: the knob `maps_v2_on` (default OFF), the scene menu, the per-video map cap, and the director's hook.

With the knob OFF everything is what it was: the menu text and the allowed types of every case flavour are pinned by hashes of the text recorded from the commit before this change."""
import copy
import hashlib
import json
import os

import pytest

from common import ai_knobs, plans
from engine import place_nouns as PN, plan as plan_mod
from engine.v3 import prompts as P, stages
from engine.v3.prompts import case as C, menu as M

HERE = os.path.dirname(os.path.abspath(__file__))

CASES = {
    "long": C.Case(), "short": C.Case(short=True), "short_code": C.Case(short=True, keep=("code",)), "photos": C.Case(photos=True), "photos_short": C.Case(photos=True, short=True),
    "whiteboard": C.Case(look="whiteboard"), "cartoon": C.Case(look="cartoon", cast=("a",), cartoon_scenes=True), "board": C.Case(board_scenes=True), "noimg": C.Case(images=False, clips=False),
    "ownonly": C.Case(own_only=True, images=False, clips=False), "vertical": C.Case(aspect="9:16"),
}
# (sha256 prefix of scene_menu(case), number of types) recorded from the menu of the commit before R425 S3
TODAY = {
    "long": ("96d2258e968dc6e6", 36), "short": ("750438d5eaa8537d", 10), "short_code": ("da0eb8f925260089", 11), "photos": ("430ddee6a069a9dc", 39), "photos_short": ("430ddee6a069a9dc", 39),
    "whiteboard": ("5c35221b40c7aabb", 1), "cartoon": ("506929d4541e576f", 2), "board": ("0d0e71676a881921", 37), "noimg": ("fb3ec94b5fc1b732", 32), "ownonly": ("fb3ec94b5fc1b732", 32),
    "vertical": ("96d2258e968dc6e6", 36),
}


@pytest.fixture(autouse=True)
def knobs_off():
    ai_knobs.set({})
    yield
    ai_knobs.set({})


def on():
    ai_knobs.set({"maps_v2_on": True})


# ----------------------------------------------------------------------------- the knob
def test_the_knob_exists_defaults_off_and_travels_with_the_ai_knobs():
    assert plans.KNOBS["maps_v2_on"][:2] == (None, "bool")   # None: the stage default (QA on, production off)
    assert "maps_v2_on" in ai_knobs.BOOL
    assert ai_knobs.from_config({"maps_v2_on": True}) == {"maps_v2_on": True} and ai_knobs.from_config({"maps_v2_on": False}) == {}
    assert ai_knobs.set({"maps_v2_on": "yes"}) == {} and not ai_knobs.on("maps_v2_on")      # only True switches it on


def test_the_stage_default_of_the_knob_is_on_for_qa_and_off_for_production(monkeypatch):
    monkeypatch.delenv("PLANS_MAPS_V2_DEFAULT", raising=False)
    assert plans.clean_config({})["maps_v2_on"] is False                        # no variable at all (tests, scripts, a new stage): off
    monkeypatch.setenv("PLANS_MAPS_V2_DEFAULT", "1")
    assert plans.clean_config({})["maps_v2_on"] is True and plans.clean_config({"maps_v2_on": False})["maps_v2_on"] is False       # a stored value always wins
    monkeypatch.setenv("PLANS_MAPS_V2_DEFAULT", "0")
    assert plans.clean_config({})["maps_v2_on"] is False and plans.clean_config({"maps_v2_on": True})["maps_v2_on"] is True
    src = open(os.path.join(os.path.dirname(__file__), "..", "plans_feature.py")).read()
    assert 'env["PLANS_MAPS_V2_DEFAULT"] = "0" if is_prod else "1"' in src


def test_the_repair_path_makes_a_v2_map_only_with_the_knob():
    from engine import media_repair
    ai_knobs.set({})
    got = media_repair.map_scene({"image_query": "India from space", "alt": "Satellite view of India and South Asia"})
    assert got is not None and "v2" not in got[0] and "v2" not in got[1]
    on()
    got = media_repair.map_scene({"image_query": "India from space", "alt": "Satellite view of India and South Asia"})
    assert got[0]["v2"] is True and got[1]["v2"] is True


# ----------------------------------------------------------------------------- the menu
@pytest.mark.parametrize("name", sorted(CASES))
def test_menu_with_the_knob_off_is_exactly_the_menu_of_before(name):
    text = M.scene_menu(CASES[name])
    assert (hashlib.sha256(text.encode()).hexdigest()[:16], len(M.allowed_scene_types(CASES[name]))) == TODAY[name]


def test_short_form_menu_has_no_map_off_and_has_one_on():
    assert "map" not in M.allowed_scene_types(C.Case(short=True))
    on()
    types = M.allowed_scene_types(C.Case(short=True))
    assert "map" in types and set(types) - {"map"} == set(M.allowed_scene_types(C.Case(short=True))) - {"map"}
    off = copy.copy(types)
    off.remove("map")
    ai_knobs.set({})
    assert M.allowed_scene_types(C.Case(short=True)) == off                  # nothing else moved


def test_map_line_gets_its_extra_clause_only_with_the_knob_on_and_never_for_looks_without_maps():
    assert "where something is" not in M.scene_menu(C.Case())
    on()
    long_menu = M.scene_menu(C.Case())
    assert "where something is" in long_menu and "- map: named places, a route, a spread or connections;" in long_menu
    assert "- map:" in M.scene_menu(C.Case(short=True)) and "2 to 4 second" in M.scene_menu(C.Case(short=True))
    assert "map" not in M.allowed_scene_types(C.Case(look="whiteboard")) and "map" not in M.allowed_scene_types(C.Case(look="cartoon", cast=("a",)))
    assert "map" not in M.allowed_scene_types(C.Case(short=True, photos=True)) or "map" in M.allowed_scene_types(C.Case(photos=True))     # own-photo shorts keep their old rules


def test_every_other_menu_line_is_unchanged_with_the_knob_on():
    a = M._lines(C.Case())
    on()
    b = M._lines(C.Case())
    assert {k: v for k, v in a.items() if k != "map"} == {k: v for k, v in b.items() if k != "map"} and list(a) == list(b)


# ----------------------------------------------------------------------------- caps
def test_map_cap_values():
    assert plan_mod.map_cap(False) == plan_mod.map_cap(True) == 3
    on()
    assert plan_mod.map_cap(False) == 5 and plan_mod.map_cap(True) == 2


def beats_of(n_maps, words=30, v2=False):
    out = []
    for i in range(n_maps + 2):
        t = "map" if 0 < i <= n_maps else "title"
        props = {"mode": "focus", "focus": ["France"], **({"v2": True} if v2 else {})} if t == "map" else {"title": "T"}
        out.append({"id": str(i), "narration": " ".join(["word"] * words), "scene": {"type": t, "props": props}})
        if 0 < i <= n_maps and i < n_maps:    # keep maps apart so only the cap speaks
            out.append({"id": f"x{i}", "narration": " ".join(["word"] * words), "scene": {"type": "title", "props": {"title": "T"}}})
    return out


def n_maps(beats):
    return sum(1 for b in beats if b["scene"]["type"] == "map")


def test_enforce_elements_keeps_three_maps_with_the_knob_off_whatever_the_length():
    for short in (None, False, True):
        b = beats_of(5)
        plan_mod.enforce_elements(b, short=short)
        assert n_maps(b) == 3
    b = beats_of(5, words=200)
    plan_mod.enforce_elements(b)
    assert n_maps(b) == 3


def test_enforce_elements_with_the_knob_on_allows_five_long_two_short():
    on()
    b = beats_of(7, words=60)
    warns = plan_mod.enforce_elements(b, short=False)
    assert n_maps(b) == 5 and sum("at most 5 per video" in w for w in warns) == 2
    b = beats_of(4, words=60)
    plan_mod.enforce_elements(b, short=True)
    assert n_maps(b) == 2
    b = beats_of(4, words=10)                                   # no flag from the caller: a short script (under about 150 words) is short-form
    plan_mod.enforce_elements(b)
    assert n_maps(b) == 2
    b = beats_of(4, words=100)                                  # a long script: no cap beyond 5
    plan_mod.enforce_elements(b)
    assert n_maps(b) == 4


def test_v2_maps_survive_an_edit_with_the_knob_off_but_plain_maps_do_not():
    b = beats_of(5, v2=True)
    plan_mod.enforce_elements(b)
    assert n_maps(b) == 5                                       # an edit of a v2 video, run without the knob
    b = beats_of(5, v2=False)
    plan_mod.enforce_elements(b)
    assert n_maps(b) == 3


def _sheet_with_maps(k):
    sheet = copy.deepcopy(json.load(open(os.path.join(HERE, "fixtures", "v3", "en_3min.json")))["s1"][0])
    idx = list(range(1, len(sheet["beats"]) - 1, 3))[:k]        # every third beat: apart from each other
    for i in idx:
        sheet["beats"][i]["scene_type"] = "map"
    return sheet


def test_the_beat_sheet_check_uses_the_same_cap():
    case = C.Case()
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=case, minutes=3.0)
    unit = stages.Unit(minutes=3.0)

    def cap_problems(k):
        return [p for p in stages.sheet_problems(run_, unit, _sheet_with_maps(k)) if "`map` per video" in p["error"]]
    assert len(cap_problems(5)) == 2 and "at most 3" in cap_problems(5)[0]["error"]            # off: 3
    on()
    run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=case, minutes=3.0)
    assert cap_problems(5) == [] and len(cap_problems(6)) == 1 and "at most 5" in cap_problems(6)[0]["error"]


def test_with_the_knob_on_maps_are_not_counted_as_specialised_seasoning():
    base = json.load(open(os.path.join(HERE, "fixtures", "v3", "en_3min.json")))["s1"][0]
    sheet = copy.deepcopy(base)
    sheet["beats"] = sheet["beats"][:12]
    assert len(sheet["beats"]) == 12
    for i, b in enumerate(sheet["beats"]):
        b["scene_type"] = "map" if i in (1, 3, 5, 7, 9) else "bullets"          # 5 of 12 beats: the old 'one in four' rule says no, the map cap says yes
    unit = stages.Unit(minutes=3.0)

    def share_problems():
        run_ = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=C.Case(), minutes=3.0)
        return [p for p in stages.sheet_problems(run_, unit, sheet) if "specialised types" in p["error"]]
    assert share_problems()
    on()
    assert share_problems() == []


# ----------------------------------------------------------------------------- the director's hook (source-level and behaviour)
def test_the_director_hook_is_gated_by_the_knob_and_the_no_upload_real_look():
    src = open(os.path.join(HERE, "..", "lambdas", "engine", "v3", "director.py")).read()
    i = src.index("place_nouns.plan_places")
    gate = src[src.rindex("\n    if ", 0, i):i]
    for need in ('ai_knobs.on("maps_v2_on")', 'direction.look == "real"', "not photos", "not video_assets", "not own_only"):
        assert need in gate, need
    assert "MAPS_V2_PASS_FAILED" in src[i:i + 600]
