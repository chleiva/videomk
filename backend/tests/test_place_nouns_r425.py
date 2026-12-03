"""R425 (slice S3, maps v2): the place-noun pass. Offline, deterministic, no model, no network.

What is pinned: which capitalised names count as places (and which never do: names of people, months, words that are also towns), the 'about where' cue, the locator and the full-map
decisions of `plan_places`, its caps and spacing, determinism, speed, and a hand-labelled precision floor over the beats of the saved no-upload QA plans (fixtures/maps_r425)."""
import copy
import json
import os
import time

import pytest

from common import ai_knobs
from engine import place_nouns as PN

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "maps_r425", "beats_fixture.json")


def names(text, lang="en"):
    return [m.surface for m in PN.find_places(text, lang)]


# ----------------------------------------------------------------------------- positives
@pytest.mark.parametrize("text,expected", [
    ("India borders Pakistan, Nepal and China.", ["India", "Pakistan", "Nepal", "China"]),
    ("The Netherlands is flat.", ["Netherlands"]),
    ("It is the capital of Portugal.", ["Portugal"]),
    ("We flew from Lisbon to Madrid and then on to Rio de Janeiro.", ["Lisbon", "Madrid", "Rio de Janeiro"]),
    ("The United Arab Emirates and Côte d'Ivoire are far apart.", ["United Arab Emirates", "Côte d'Ivoire"]),
    ("They left St. Petersburg for Moscow.", ["St. Petersburg", "Moscow"]),
    ("Ships crossed to South Asia from Europe.", ["South Asia", "Europe"]),
    ("Violence in Punjab lasted for months.", ["Punjab"]),
    ("Texas and Florida voted late.", ["Texas", "Florida"]),
    ("Bombs fell on Hiroshima and Nagasaki.", ["Hiroshima", "Nagasaki"]),
    ("Hong Kong is dense.", ["Hong Kong"]),
    ("It stretches across Brasil y Perú, cerca de Lima.", ["Brasil", "Perú", "Lima"]),
    ("El río cruza España, Francia y Alemania.", ["España", "Francia", "Alemania"]),
    ("Viajó desde México hasta Argentina.", ["México", "Argentina"]),
    ("Se encuentra en Jordan, no en Israel.", ["Jordan", "Israel"]),
    ("INDIA is large.", ["INDIA"]),
])
def test_places_that_must_be_found(text, expected):
    assert names(text) == expected


def test_a_mention_has_tier_entity_strength_and_position():
    text = "Kyoto lies near Osaka, in Japan."
    ms = PN.find_places(text)
    j = [m for m in ms if m.surface == "Japan"][0]
    assert (j.tier, j.entity["t"], j.entity["id"], j.strength) == ("country", "country", "JPN", 1.0) and text[j.start:j.end] == "Japan"
    assert [m.start for m in ms] == sorted(m.start for m in ms)


# ----------------------------------------------------------------------------- negatives (false positives that must never fire)
@pytest.mark.parametrize("text", [
    "Jordan said he would be late.",            # a person (sentence start, no cue)
    "Chad Smith plays drums.",                  # a first name
    "Michael Jordan lived there.",              # a surname beside a first name
    "Nice work, everyone.",                     # a word
    "May 2020 was warm and March 2021 cold.",   # months
    "I ate a turkey sandwich.",                 # lowercase
    "San Francisco Giants won.",                # 'San' alone is never a place and the city has a neighbour
    "Reading is good for you.",                 # sentence start, a word
    "Washington signed the order.",             # bare, ambiguous
    "Georgia is a surprise.",                   # bare, ambiguous
    "On Monday and Tuesday we left.",           # weekdays
    "President Lincoln spoke.",                 # a title
    "Shashi Tharoor wrote it.",                 # a person with a place-like first name
    "The Berlin Wall fell.",                    # a landmark, not the city
    "Victoria said no.",                        # a name
    "Mobile phones are everywhere.",            # a word
    "Orange juice is sweet.",                   # a word
    "El presidente Chad habló.",                # Spanish with a title word
])
def test_false_positives_never_fire(text):
    assert names(text) == [], names(text)


def test_deny_listed_words_never_fire_in_any_position():
    for w in ["January", "Monday", "The", "In", "He", "Mr", "San", "Santa", "Christmas", "Earth", "Mars", "Bay", "Valley", "Wall", "Ven"]:
        for text in (f"{w} is here.", f"We saw {w} there.", f"in {w}, they said"):
            assert names(text) == [], (text, names(text))


def test_ambiguous_and_unknown_names_are_skipped_not_guessed():
    assert names("They met in Springfield and in Atlantis.") == []        # ambiguous, unknown
    assert names("The Strait of Hormuz and the Nile are not in the data.") == []


def test_small_places_and_name_like_towns_need_a_locative_cue():
    assert names("Visit Reading today.") == []                              # no cue before it
    assert names("They went to Reading last year.") == ["Reading"]
    assert names("In Jordan, bread is cheap.") == ["Jordan"]
    assert names("Born in Nice, he loved the sea.") == ["Nice"]
    assert names("A flight from Chad to Niger.") == ["Chad", "Niger"]
    assert names("Chad, Niger and Mali.") == ["Niger", "Mali"]              # Chad has no cue here


# ----------------------------------------------------------------------------- about_where and the route cue
@pytest.mark.parametrize("text,yes", [
    ("India borders Pakistan and China.", True),
    ("The island lies between two seas, located in the north.", True),
    ("It travelled from Lisbon to Madrid.", True),
    ("Where is Bhutan on the map?", True),
    ("El país limita con Francia y se encuentra al norte de España.", True),
    ("Desde Lima hasta Cusco, la ruta cruza los Andes.", True),
    ("Profits rose by 40 percent in 2020.", False),
    ("The company hired three engineers in Lisbon.", False),
])
def test_about_where(text, yes):
    assert (PN.about_where(text) >= PN.WHERE_MIN) is yes


def test_route_cue():
    assert PN.wants_route("They sailed from Lisbon to Madrid.") and PN.wants_route("La ruta fue larga.")
    assert not PN.wants_route("India borders Pakistan.")


# ----------------------------------------------------------------------------- determinism and speed
def test_find_places_is_deterministic_and_fast():
    text = "We flew from Lisbon to Madrid and then on to Rio de Janeiro. India borders Pakistan, Nepal and China."
    a = [(m.surface, m.start, m.tier) for m in PN.find_places(text)]
    PN.find_places(text)
    t = time.perf_counter()
    for _ in range(40):
        b = [(m.surface, m.start, m.tier) for m in PN.find_places(text)]
    assert a == b and (time.perf_counter() - t) / 40 < 0.05


# ----------------------------------------------------------------------------- the fixture of saved plans
def _plans(lang="en"):
    return [p for p in json.load(open(FIXTURE))["plans"] if p["language"] == lang]


def test_the_fixture_has_the_237_style_english_beats():
    beats = [b for p in _plans() for b in p["beats"]]
    assert 200 <= len(beats) <= 260 and all("id" not in b for b in beats)


# (beat text fragment, place surface, is it a real place?): labelled by hand from the saved plans
LABELLED = [
    ("Poland", "Poland", True), ("Warsaw surrendered", "Warsaw", True), ("Treaty of Versailles", "Versailles", True), ("Hiroshima and Nagasaki", "Hiroshima", True),
    ("Nuremberg", "Nuremberg", True), ("Treaty of Allahabad", "Allahabad", True), ("Bengal, Bihar and Odisha", "Bihar", True), ("Violence in Punjab", "Punjab", True),
    ("Cape to Cairo", "Cairo", True), ("met in Cairo", "Cairo", True), ("Sailed from Liverpool", "Liverpool", True), ("Hamburg, Naples", "Hamburg", True), ("and Lisbon", "Lisbon", True),
    ("Berlin gave no answer", "Berlin", True), ("Overnight, Moscow", "Moscow", True), ("Tripartite Pact in Berlin", "Berlin", True), ("Japanese leaders in Tokyo", "Tokyo", True),
    ("like Kashmir", "Kashmir", True), ("India", "India", True), ("Pakistan", "Pakistan", True), ("Britain", "Britain", True), ("Germany", "Germany", True), ("Italy", "Italy", True),
    ("Japan", "Japan", True), ("China", "China", True), ("France", "France", True), ("Europe", "Europe", True), ("Africa", "Africa", True), ("United States", "United States", True),
    ("Rwanda", "Rwanda", True), ("Nigeria", "Nigeria", True), ("Ghana", "Ghana", True), ("Palestine", "Palestine", True), ("Somalia", "Somalia", True), ("Morocco", "Morocco", True),
    ("Estados Unidos", "Estados Unidos", True), ("Suiza", "Suiza", True), ("Polonia", "Polonia", True), ("Berlín", "Berlín", True), ("cerca de Nablus", "Nablus", True),
    ("Canada", "Canada", True), ("Australia", "Australia", True), ("New Zealand", "New Zealand", True), ("South Africa", "South Africa", True), ("Western Europe", "Western Europe", True),
    ("Central Asia", "Central Asia", True), ("Bangladesh", "Bangladesh", True), ("Myanmar", "Myanmar", True), ("Thailand", "Thailand", True), ("Indonesia", "Indonesia", True),
    ("Netherlands", "Netherlands", True), ("Belgium", "Belgium", True), ("Greece", "Greece", True), ("Missouri", "Missouri", True), ("Manhattan", "Manhattan", True),
    ("Leningrad", "Leningrad", True), ("Austria", "Austria", True), ("Spain", "Spain", True), ("Portugal", "Portugal", True), ("Argentina", "Argentina", True), ("Brazil", "Brazil", True),
    # the places a false positive used to be: they must NOT be reported
    ("Tokyo Bay", "Bay", False), ("Unity", "Unity", False), ("Shashi", "Shashi", False), ("Jewish", "Jewish", False), ("Somali", "Somali", False), ("Valley", "Valley", False),
    ("Islands", "Islands", False), ("Ven", "Ven", False),
]


def test_hand_labelled_sample_precision_and_recall():
    beats = [b["narration"] for lang in ("en", "es") for p in _plans(lang) for b in p["beats"]]
    found_all = [(text, {m.surface for m in PN.find_places(text)}) for text in beats]
    tp = fp = fn = 0
    for frag, surface, real in LABELLED:
        hits = [s for text, s in found_all if frag in text]
        if real:
            tp += 1 if any(surface in s for s in hits) else 0
            fn += 0 if any(surface in s for s in hits) else 1
        else:
            assert not hits or not any(surface in s for s in hits), (frag, surface)
            fp += 1 if any(surface in s for s in hits) else 0
    assert len([1 for _, _, r in LABELLED if r]) >= 60
    precision = tp / max(1, tp + fp)
    assert precision >= 0.9 and fn <= 4 and fp == 0, (precision, fn, fp)


def test_over_the_whole_fixture_no_deny_listed_word_fires_and_every_mention_is_capitalised():
    deny = PN.HARD_DENY
    for lang in ("en", "es"):
        for p in _plans(lang):
            for b in p["beats"]:
                for m in PN.find_places(b["narration"], lang):
                    assert m.surface[0].isupper(), m.surface
                    if " " not in m.surface:
                        assert m.surface.lower() not in deny, m.surface


def test_the_fixture_gives_a_third_of_the_beats_a_place_and_the_pass_keeps_to_a_few():
    beats = [b for p in _plans() for b in p["beats"]]
    with_place = sum(1 for b in beats if PN.find_places(b["narration"]))
    assert 0.2 * len(beats) <= with_place <= 0.5 * len(beats)       # R423 measured 34 percent with a looser heuristic


# ----------------------------------------------------------------------------- plan_places
def beat(text, typ="image", **props):
    p = {"image_query": "x", "alt": "x"} if typ == "image" else {"title": "T"} if typ in ("title",) else {}
    p.update(props)
    return {"id": "b", "narration": text, "scene": {"type": typ, "props": p}}


FILLER = "We now move on to another idea that has nothing to say about any particular place whatsoever."


def video(*middle, words_between=60):
    pad = " ".join(["word"] * words_between)
    out = [beat(FILLER, "title")]
    for m in middle:
        out.append(m)
        out.append(beat(pad, "bullets"))
    out.append(beat(FILLER, "title"))
    return out


def test_a_text_scene_about_where_becomes_a_full_map_with_everything_resolved_offline():
    beats = video(beat("India borders Pakistan, Nepal and China along the Himalayas.", "bullets"))
    rep = PN.plan_places(beats, short=False)
    sc = beats[1]["scene"]
    assert sc["type"] == "map" and rep["maps_added"] == 1 and sc["props"]["v2"] is True
    assert sc["props"]["mode"] == "regions" and sc["props"]["regions"] == ["India", "Pakistan", "Nepal", "China"] and sc["props"]["title"]
    from engine.scenes import ELEMENTS
    from engine.scenes.registry import load_all
    load_all()
    from engine.scenes.elements import maps
    assert len(sc["props"]["resolved"]) == len(maps.needed(ELEMENTS["map"].sanitize(sc["props"])))     # prepare is a no-op: nothing for Wikidata


def test_modes_follow_the_places_and_the_cue():
    route = video(beat("The ship sailed from Lisbon to Madrid and on to Paris.", "title"))
    PN.plan_places(route)
    assert route[1]["scene"]["props"]["mode"] == "route" and route[1]["scene"]["props"]["stops"][:2] == ["Lisbon", "Madrid"]
    one = video(beat("Bhutan is located high in the eastern Himalayas.", "definition"))
    PN.plan_places(one)
    assert one[1]["scene"]["props"]["mode"] == "focus" and one[1]["scene"]["props"]["focus"] == ["Bhutan"]
    cities = video(beat("The harbours of Liverpool, Hamburg and Naples are located far apart.", "icons"))
    PN.plan_places(cities)
    assert cities[1]["scene"]["type"] == "map" and cities[1]["scene"]["props"]["mode"] == "points"


def test_a_picture_scene_gets_a_locator_inset_not_a_map():
    beats = video(beat("The old town of Lisbon climbs seven hills above the river.", "image", image_query="Lisbon old town", alt="Lisbon"))
    rep = PN.plan_places(beats)
    sc = beats[1]["scene"]
    assert sc["type"] == "image" and rep["insets_added"] == 1 and rep["maps_added"] == 0
    loc = sc["props"]["locator"]
    assert loc["n"] == "Lisbon" and loc["e"]["t"] in ("admin1", "point") and sc["props"]["image_query"] == "Lisbon old town"


def test_a_picture_of_a_person_never_gets_an_inset_and_a_where_text_scene_off_the_list_is_left_alone():
    ppl = video(beat("Portrait of a woman from Lisbon smiling.", "image", image_query="portrait woman Lisbon", alt="woman"))
    PN.plan_places(ppl)
    assert "locator" not in ppl[1]["scene"]["props"]
    stat = video(beat("Brazil borders ten countries.", "stat"))
    rep = PN.plan_places(stat)
    assert stat[1]["scene"]["type"] == "stat" and rep["skipped"].get("scene_type") == 1


def test_no_place_no_change_and_the_counts_are_only_counts():
    beats = video(beat("Costs rose sharply, and nobody was surprised by the result at all.", "bullets"))
    before = copy.deepcopy(beats)
    rep = PN.plan_places(beats)
    assert beats == before and rep["maps_added"] == rep["insets_added"] == 0
    assert set(rep) == {"maps_added", "insets_added", "considered", "skipped"} and all(isinstance(v, int) for k, v in rep.items() if k != "skipped")


def test_never_the_first_or_last_beat_and_never_silent():
    b = [beat("India borders Pakistan and China.", "title"), beat(FILLER, "title"), beat("India borders Pakistan and China.", "title")]
    PN.plan_places(b)
    assert [x["scene"]["type"] for x in b] == ["title", "title", "title"]
    s = video(beat("India borders Pakistan and China.", "title"))
    s[1]["silent"] = True
    PN.plan_places(s)
    assert s[1]["scene"]["type"] == "title"


def test_caps_spacing_and_adjacency():
    place_lines = ["India borders Pakistan and China.", "Brazil borders Peru and Colombia.", "Egypt borders Libya and Sudan.", "France borders Spain and Italy.",
                   "Canada borders the United States and Alaska.", "Chile borders Peru and Bolivia.", "Kenya borders Uganda and Somalia.", "Norway borders Sweden and Finland."]
    long = video(*[beat(t, "bullets") for t in place_lines], words_between=80)     # 80 words is 32 s: clear of the 25 s spacing
    rep = PN.plan_places(long, short=False)
    maps = [i for i, b in enumerate(long) if b["scene"]["type"] == "map"]
    assert rep["maps_added"] == len(maps) == 5 and rep["skipped"].get("cap_maps") == 3
    assert all(b - a > 1 for a, b in zip(maps, maps[1:]))
    short = video(*[beat(t, "bullets") for t in place_lines], words_between=80)
    PN.plan_places(short, short=True)
    assert sum(1 for b in short if b["scene"]["type"] == "map") == 2
    tight = video(*[beat(t, "bullets") for t in place_lines], words_between=8)    # 3 s apart: spacing allows one
    rep = PN.plan_places(tight)
    assert rep["maps_added"] <= 2 and rep["skipped"].get("spacing", 0) >= 4


def test_existing_maps_count_against_the_cap_and_insets_are_capped_at_four():
    beats = video(*[beat("The old town of Lisbon climbs seven hills.", "image", image_query="Lisbon", alt="Lisbon") for _ in range(7)], words_between=80)
    rep = PN.plan_places(beats)
    assert rep["insets_added"] == PN.MAX_INSETS and rep["skipped"].get("cap_insets") == 3
    with_maps = video(*[beat("India borders Pakistan.", "bullets") for _ in range(3)], words_between=80)
    for i in (1, 3, 5, 7, 9):                                                    # fill the cap with existing maps where there is room
        pass
    rep = PN.plan_places(with_maps, short=False, existing_maps=5)
    assert rep["maps_added"] == 0 and rep["skipped"].get("cap_maps") == 3


def test_the_pass_is_deterministic_and_fast():
    def make():
        return video(*[beat(t, typ, **kw) for t, typ, kw in (("India borders Pakistan and China.", "bullets", {}), ("The old town of Lisbon.", "image", {"image_query": "Lisbon", "alt": "Lisbon"}),
                                                             ("Sailed from Liverpool to Naples.", "title", {}))], words_between=80)
    a, b = make(), make()
    PN.plan_places(a)
    t = time.perf_counter()
    PN.plan_places(b)
    assert a == b
    big = [beat("India borders Pakistan and China.", "bullets") for _ in range(40)]
    PN.plan_places(copy.deepcopy(big))
    t = time.perf_counter()
    PN.plan_places(big)
    assert time.perf_counter() - t < 0.05


def test_the_fixture_run_stays_inside_caps_and_spacing_and_is_repeatable():
    for p in _plans():
        beats = [{"id": str(i), "narration": b["narration"], "scene": {"type": b["type"], "props": {"image_query": "x", "alt": "x"} if b["type"] == "image" else {"title": "t"}}, **({"silent": True} if b.get("silent") else {})}
                 for i, b in enumerate(p["beats"])]
        a, b2 = copy.deepcopy(beats), copy.deepcopy(beats)
        rep = PN.plan_places(a, short=False)
        PN.plan_places(b2, short=False)
        assert a == b2
        maps = [i for i, x in enumerate(a) if x["scene"]["type"] == "map"]
        added = [i for i in maps if beats[i]["scene"]["type"] != "map"]
        assert len(added) == rep["maps_added"] and rep["insets_added"] <= PN.MAX_INSETS
        assert len(maps) <= max(5, sum(1 for x in beats if x["scene"]["type"] == "map"))
        assert all(not (x - 1 in maps or x + 1 in maps) for x in added)          # an added map never sits next to another map
        assert 0 not in added and len(a) - 1 not in added


def test_the_knob_gates_nothing_by_itself_here_but_map_cap_follows_it():
    ai_knobs.set({})
    assert PN.map_cap(False) == PN.map_cap(True) == 3
    ai_knobs.set({"maps_v2_on": True})
    try:
        assert PN.map_cap(False) == 5 and PN.map_cap(True) == 2
    finally:
        ai_knobs.set({})


def test_a_spread_of_three_countries_on_a_text_scene_is_a_map_even_without_where_words():
    beats = video(beat("Germany, Italy and Japan signed the pact.", "icons"), beat("Germany and Japan signed it.", "icons"))
    PN.plan_places(beats)
    assert beats[1]["scene"]["type"] == "map" and beats[1]["scene"]["props"]["mode"] == "regions"
    assert beats[3]["scene"]["type"] == "icons"                                  # two countries and no where-word: left as written
