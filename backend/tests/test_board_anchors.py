"""R215: a cartoon presenter's board items are tied to the word that names them, and a drawing is used only when it is the thing asked for
(docs/BOARD_ANCHORS_AND_DRAWINGS_2026-11-29.md). No model anywhere: the search is a stub that answers with the scores the real search gave (fixtures/board_anchors/search_probe_scores.json,
30 phrases, USD 0.00001) and the replays run on the saved plans and word timings of the QA videos af444f93 (R214) and 59952656."""
import copy
import json
import os

import pytest

os.environ["WHITEBOARD_DIR"] = os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard")

from engine import board_anchors as ba  # noqa: E402
from engine import sync  # noqa: E402
from engine.scenes import ELEMENTS  # noqa: E402
from engine.whiteboard import library  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "board_anchors")
EL = ELEMENTS["whiteboard"]


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


PROBE = load("search_probe_scores.json")


def words(text, step=0.45, start=0.4):
    out = []
    for k, w in enumerate(text.split()):
        out.append((w, round(start + k * step, 3), round(start + k * step + 0.3, 3)))
    return out


# ================================================================== problem 2: the drawing must be the thing asked for
@pytest.fixture
def lib(monkeypatch):
    """The shipped library plus the two drawings QA had made on demand (beehive, honey jar), and a search that answers like the real one did."""
    idx = library.index()
    n = len(idx["items"])
    idx["items"].extend([{"id": "beehive", "title": "Beehive", "title_es": "Colmena", "synonyms_en": ["hive", "bee house", "apiary"], "synonyms_es": ["colmena"], "tags": [], "v": "AAAA"},
                         {"id": "honey_jar", "title": "Honey jar", "title_es": "Tarro de miel", "synonyms_en": ["jar of honey", "honey pot"], "synonyms_es": ["miel"], "tags": [], "v": "AAAA"}])
    for attr in ("_t", "_m"):
        for fn in (library.by_name, library.search):
            if hasattr(fn, attr):
                delattr(fn, attr)
    monkeypatch.setattr(library, "search", lambda phrase, k=3, embed=None: [{"id": i, "score": s, "title": i} for i, s in PROBE.get(phrase, [])][:k])
    yield
    del idx["items"][n:]
    for attr in ("_t", "_m"):
        if hasattr(library.by_name, attr):
            delattr(library.by_name, attr)


def drawn(name, say="x"):
    """What the board does with a drawing the planner asked for by this name: ('draw', id) or ('written', text)."""
    it = EL.sanitize({"items": [{"id": "x", "draw": name, "zone": "left", "say": say}, {"id": "t", "write": "T", "zone": "top", "say": "t"}]})["items"][0]
    return ("draw", it["draw"]) if it.get("draw") else ("written", it["write"], bool(it.get("boxed")))


@pytest.mark.parametrize("asked,want", [
    ("hexagon", ("written", "hexagon", True)),        # R214: the search's best match was the stop sign (score 0.445, no shared word)
    ("honeycomb", ("written", "honeycomb", True)),    # the bee (0.31): a honeycomb is not a bee
    ("runny", ("written", "runny", True)),            # a running person (0.38)
    ("tulip", ("written", "tulip", True)),            # flower at 0.30: not sure and no shared word, so written (a plain flower would do, but a wrong picture is worse than none)
    ("pyramid", ("written", "pyramid", True)),
    ("water drop", ("draw", "water_drop")),           # R214 drew the TAP here: the tap lists "water drop" as a synonym, the water drop is the drawing called that
    ("bee", ("draw", "bee")),
    ("flower", ("draw", "flower")),
    ("sun", ("draw", "sun")),
    ("sunshine", ("draw", "sun")),
    ("hive", ("draw", "beehive")),
    ("honey jar", ("draw", "honey_jar")),
    ("water", ("draw", "water_drop")),
    ("faucet", ("draw", "tap")),
    ("cooking pot", ("draw", "pot")),                 # by meaning, sure (0.62)
    ("dollar bill", ("draw", "banknote")),            # by meaning, not sure (0.42) but "bill" is one of the banknote's own names
    ("puppy", ("draw", "dog")),
])
def test_a_drawing_is_used_only_when_it_is_what_was_asked(lib, asked, want):
    assert drawn(asked) == want


def test_every_library_name_resolves_to_its_own_drawing(lib):
    """27 ids and 1 title used to resolve to ANOTHER drawing (cell -> battery, milk -> cow, water drop -> tap) because the first synonym in the table won."""
    for it in library.index()["items"]:
        assert library.by_name(it["id"].replace("_", " ")) == it["id"], it["id"]


def test_the_rule_in_one_place():
    assert library.accepts("honeycomb", {"id": "stop_sign", "score": 0.4452}) is False
    assert library.accepts("hexagon", {"id": "stop_sign", "score": 0.4452}) is False
    assert library.accepts("road sign", {"id": "stop_sign", "score": 0.40}) is True        # shares "sign" and "road"
    assert library.accepts("anything", {"id": "stop_sign", "score": library.SURE_SCORE}) is True
    assert library.accepts("honeycomb", {"id": "nope", "score": 0.3}) is False


def test_the_same_missing_drawing_is_written_once_per_board(lib):
    items = [{"id": f"h{k}", "draw": "hexagon", "zone": z, "say": f"w{k}"} for k, z in enumerate(("left", "centre", "right"))] + [{"id": "t", "write": "Cells", "zone": "top", "say": "cells"}]
    out = EL.sanitize({"items": items})["items"]
    assert [i["write"] for i in out if i.get("boxed")] == ["hexagon"] and len(out) == 2


def test_replay_of_the_r214_video_raw_boards(lib):
    """The planner's own board answer of af444f93 (checkpoint), through the sanitizer as it is now, against the drawings the video was made with."""
    fx = load("af444f93.json")
    total = changed = 0
    for sc in fx["scenes"]:
        saved = {i["id"]: i for i in sc["board"]["items"]}
        got = {i["id"]: i for i in EL.sanitize({"items": copy.deepcopy(sc["raw_items"])})["items"]}
        for iid, old in saved.items():
            if old.get("draw"):
                total += 1
                changed += 1 if got.get(iid, {}).get("draw") != old["draw"] else 0     # 4 stop signs -> the word written once per board, 2 taps -> the water drop
    assert total == 34 and changed == 6
    assert not any(i.get("draw") == "stop_sign" or i.get("draw") == "tap" for sc in fx["scenes"] for i in EL.sanitize({"items": copy.deepcopy(sc["raw_items"])})["items"])


# ================================================================== problem 1: the item is tied to the word that names it
def board(*items):
    return {"items": [dict(i) for i in items]}


def said(b):
    return [(i["id"], i.get("say")) for i in b["items"]]


def test_the_bee_is_drawn_when_the_bee_is_named_not_at_a_name_before_it():
    w = words("Hello friends I'm Paco Tula how does a tiny bee turn a flower into sticky golden honey")
    b = board({"id": "title", "write": "From flower to honey", "zone": "top", "say": "Hello"}, {"id": "flower", "draw": "flower", "say": "Paco"}, {"id": "bee", "draw": "bee", "say": "Tula"})
    stats, pos = ba.reanchor(b, w)
    got = dict(said(b))
    assert got["bee"] == "bee" and got["flower"] == "flower"
    assert [i["id"] for i in b["items"]] == ["title", "bee", "flower"]            # narration order: the bee is named before the flower
    assert pos == sorted(pos) and stats["moved"] + stats["kept"] == 3


def test_a_say_that_already_names_the_item_is_kept():
    w = words("The sun warms the sea and the sea feeds the clouds")
    b = board({"id": "sun", "draw": "sun", "say": "sun"}, {"id": "sea", "draw": "sea_waves", "say": "sea"})
    stats, _ = ba.reanchor(b, w)
    assert said(b) == [("sun", "sun"), ("sea", "sea")] and stats["moved"] == 0 and stats["kept"] == 2


def test_repeated_names_go_to_the_first_and_second_saying():
    w = words("So the bee flies from flower to flower filling up")
    b = board({"id": "f1", "draw": "flower", "say": "flower"}, {"id": "f2", "draw": "flower", "say": "flower"})
    _, pos = ba.reanchor(b, w)
    assert pos == [5, 7]


def test_head_noun_and_plural_and_spanish_forms_match():
    w = words("las abejas viven en la colmena y hacen miel")
    b = board({"id": "b", "draw": "bee", "say": "x"}, {"id": "h", "draw": "beehive", "say": "y"})
    assert ba.stem("abejas") == ba.stem("abeja") and ba.stem("Bees") == "bee" and ba.stem("sipping") == "sip"
    w2 = words("The bees keep honey in the hive")
    b2 = board({"id": "h", "draw": "beehive", "say": "keep"})
    ba.reanchor(b2, w2)
    assert b2["items"][0]["say"] == "hive"                                          # the head noun of "beehive"


def test_a_written_phrase_is_finished_on_the_last_of_its_words_and_a_heading_stays_first():
    w = words("Because it has so little water and so much sugar Tiny germs cannot grow")
    b = board({"id": "title", "write": "Thick and sweet", "zone": "top", "say": "Because"}, {"id": "w", "write": "little water", "zone": "left", "say": "has"},
              {"id": "s", "write": "lots of sugar", "zone": "right", "say": "much"})
    ba.reanchor(b, w)
    got = dict(said(b))
    assert got["w"] == "water" and got["s"] == "sugar" and got["title"] == "because"   # the title names nothing: it keeps the planner's first word


def test_a_heading_named_late_still_comes_before_the_first_drawing():
    w = words("Inside the hive the nectar is not honey yet it needs refining")
    b = board({"id": "title", "write": "Not honey yet", "zone": "top", "say": "Inside"}, {"id": "hive", "draw": "beehive", "say": "hive"}, {"id": "n", "write": "nectar", "zone": "left", "say": "nectar"})
    _, pos = ba.reanchor(b, w)
    assert [i["id"] for i in b["items"]][0] == "title" and pos[0] < pos[1]


def test_an_arrow_or_mark_is_never_before_what_it_points_at():
    w = words("The nectar goes from the flower to the bee and stays with the bee")
    b = board({"id": "bee", "draw": "bee", "say": "goes"}, {"id": "flower", "draw": "flower", "say": "nectar"}, {"id": "a1", "connect": "arrow", "from": "flower", "to": "bee", "say": "goes"},
              {"id": "c", "mark": "circle", "on": "bee", "say": "nectar"})
    ba.reanchor(b, w)
    order = [i["id"] for i in b["items"]]
    assert order.index("a1") > order.index("bee") and order.index("a1") > order.index("flower") and order.index("c") > order.index("bee")


def test_an_item_the_narrator_never_names_keeps_the_planners_word_when_the_order_allows():
    w = words("The bee carries nectar home and the hive fills up")
    b = board({"id": "bee", "draw": "bee", "say": "bee"}, {"id": "x", "draw": "lamp", "say": "carries"}, {"id": "n", "write": "nectar", "zone": "left", "say": "nectar"})
    ba.reanchor(b, w)
    assert dict(said(b))["x"].startswith("carri")                                   # the say is stored as the engine normalises words


def test_a_held_board_is_left_alone():
    p = {"board": board({"id": "bee", "draw": "bee", "say": "Tula"}), "held": True}
    assert ba.reanchor_props(p, words("Tula the bee")) is None and p["board"]["items"][0]["say"] == "Tula"


def test_the_plan_is_not_changed_only_the_copy_in_the_timeline():
    original = board({"id": "bee", "draw": "bee", "say": "Tula"})
    p = {"board": original}
    ba.reanchor_props(p, words("Tula the bee"))
    assert original["items"][0]["say"] == "Tula" and p["board"]["items"][0]["say"] == "bee"


# ================================================================== the replay on the saved QA videos
def timeline(fx, new):
    scenes = []
    for sc in fx["scenes"]:
        props = {"board": copy.deepcopy(sc["board"]), **({"held": True} if sc.get("held") else {})}
        wds = [tuple(w) for w in sc["words"]]
        if new:
            sync.apply("presenter", props, wds, sc["duration"])
        else:
            props["cues"] = sc["cues"]
        scenes.append({"id": sc["id"], "type": "presenter", "props": props, "words": [list(w) for w in wds], "duration": sc["duration"]})
    return {"scenes": scenes}


def test_the_sync_check_is_reproduced_on_the_saved_r214_video():
    """The R214 run summary: 109 items, 26 more than 0.5 s early, mean gap 0.521 s, ok False."""
    rep = sync.report(timeline(load("af444f93.json"), new=False))
    assert rep["items"] == 109 and rep["early"] == 26 and rep["ok"] is False and abs(rep["mean_abs_delta"] - 0.507) < 0.02   # 0.521 with the old repeated-word rule, 0.507 with the one-word fix


@pytest.mark.parametrize("name,max_early,max_early_all", [("af444f93.json", 3, 6), ("59952656.json", 5, 12)])
def test_replay_on_the_saved_videos_nearly_nothing_appears_before_its_word(name, max_early, max_early_all):
    fx = load(name)
    old, new = timeline(fx, new=False), timeline(fx, new=True)
    b0, b1 = ba.board_report(old), ba.board_report(new)
    r0, r1 = sync.report(old), sync.report(new)
    assert r0["early"] >= 20 and b0["early"] >= 15                                   # the fault was there
    assert r1["early"] <= 3 and r1["late"] <= 3                                      # the check the owner's number came from
    assert b1["early"] <= max_early and b1["early_all"] <= max_early_all             # against the word that names each item; early_all counts the headings kept first on purpose
    assert b1["mean_abs_delta"] < 0.5 * b0["mean_abs_delta"]


def test_replay_keeps_every_cue_in_order_with_the_renderers_minimum_spacing_and_the_beats_start():
    for name in ("af444f93.json", "59952656.json"):
        for sc in timeline(load(name), new=True)["scenes"]:
            if sc["props"].get("held"):                                               # a board that repeats the previous beat's: no ties of its own
                continue
            cues = sc["props"]["cues"]
            assert all(b - a >= sync.MIN_GAP_S - 1e-6 for a, b in zip(cues, cues[1:])), (name, sc["id"], cues)
            assert all(c >= 0.1 for c in cues) and len(cues) == len([i for i in sc["props"]["board"]["items"] if i.get("say")])
            ids = [i["id"] for i in sc["props"]["board"]["items"]]
            for it in sc["props"]["board"]["items"]:                                  # an arrow or a mark after what it points at
                for t in ba._targets(it):
                    assert t not in ids or ids.index(t) < ids.index(it["id"]), (name, sc["id"], it["id"])


def test_the_first_item_of_a_board_is_not_held_back_past_a_late_first_word():
    p = {"board": board({"id": "w", "draw": "bee", "say": "x"}, {"id": "t", "write": "Late", "zone": "top", "say": "late"})}
    w = [("Well", 0.4, 0.8)] * 1 + [("then", 1.0, 1.2), ("hmm", 2.0, 2.2), ("so", 3.0, 3.2), ("anyway", 4.0, 4.4), ("late", 8.0, 8.4), ("bee", 8.6, 9.0)]
    sync.apply("presenter", p, w, 12.0)
    assert p["cues"][0] <= sync.BOARD_FIRST_S + 1e-6


# ================================================================== R220: a heading must not take the mention a later label names
R219 = None


def r219():
    global R219
    if R219 is None:
        with open(os.path.join(os.path.dirname(__file__), "fixtures", "late_label", "r219_video.json"), encoding="utf-8") as f:
            R219 = json.load(f)
    return R219


def r219_timeline(new):
    scenes = []
    for sc in r219()["scenes"]:
        if sc["type"] != "presenter":
            continue
        props = {"board": copy.deepcopy(sc["board"]), **({"held": True} if sc["held"] else {})}
        wds = [tuple(w) for w in sc["words"]]
        if new:
            sync.apply("presenter", props, wds, sc["duration"])
        else:
            props["cues"] = sc["cues"]
        scenes.append({"id": sc["id"], "type": "presenter", "props": props, "words": [list(w) for w in wds], "duration": sc["duration"]})
    return {"scenes": scenes}


def scene_of(tl, sid):
    return next(s for s in tl["scenes"] if s["id"] == sid)


def cue_of(sc, item):
    ids = [i["id"] for i in sc["props"]["board"]["items"] if i.get("say")]
    return sc["props"]["cues"][ids.index(item)]


def test_scene_15_the_label_runny_is_written_on_its_word_not_behind_the_drawing():
    """R219: 'Runny to thick?' took the only saying of 'runny', the label 'runny' fell back to the planner's 'turn' and came 3.17 s late (after the drawing and the '?')."""
    old, new = scene_of(r219_timeline(False), "564b0a2d"), scene_of(r219_timeline(True), "564b0a2d")
    words = {w[0]: w[1] for w in new["words"]}
    assert abs(cue_of(old, "r") - (words["turn"] - 0.15)) < 0.01 and abs((cue_of(old, "r") - words["runny"]) - 3.17) < 0.01      # what it was: on 'turn', 3.17 s after 'runny'
    assert abs(cue_of(new, "r") - (words["runny"] - 0.15)) < 0.01                                           # now: the cue before its word, like every other item
    assert cue_of(new, "title") < cue_of(new, "r")                                                          # the heading is up first (the beat's start: nothing of its words is free before the first drawing)
    heading = new["props"]["board"]["items"][0]
    assert heading["id"] == "title" and heading["say"] == "But"
    got = [(i["id"], i["say"]) for i in new["props"]["board"]["items"]]
    assert got == [("title", "But"), ("r", "runny"), ("q", "first"), ("d", "juice"), ("s", "sticky")]
    for k in ("q", "d", "s"):                                                                               # nothing else moved (the drawing stays on 'juice', the '?' on 'first')
        assert abs(cue_of(new, k) - cue_of(old, k)) < 0.01


def test_the_whole_real_video_does_not_get_worse():
    """board_report on the saved R219 video, before (the cues the deployed code wrote) and after: 67 labelled, 49 named; early 0 -> 0, late 1 -> 0, mean gap 0.527 -> 0.489 s; the one more
    heading kept first on purpose (early_all 6 -> 7) is scene 15's heading, now at the start of the beat."""
    b0, b1 = ba.board_report(r219_timeline(False)), ba.board_report(r219_timeline(True))
    assert (b0["labelled"], b0["named"], b0["early"], b0["early_all"], b0["late"], b0["mean_abs_delta"]) == (67, 49, 0, 6, 1, 0.527)
    assert (b1["labelled"], b1["named"], b1["early"], b1["early_all"], b1["late"]) == (67, 49, 0, 7, 0) and b1["mean_abs_delta"] <= 0.49
    keys = lambda rep: {(r["scene"], r["item"]): r for r in rep["rows"]}   # noqa: E731
    k0, k1 = keys(b0), keys(b1)
    changed = [k for k in k0 if abs(k0[k]["cue"] - k1[k]["cue"]) > 0.011]
    assert sorted(changed) == [("564b0a2d", "r"), ("564b0a2d", "title")]                                    # every other cue of the 20 scenes is exactly what it was
    rest = [r["delta"] for k, r in k1.items() if r["delta"] is not None and not r["heading_first"]]
    assert len(rest) == 36 and sum(1 for d in rest if abs(d) <= 0.3) == 36                                  # of the 36 named labels outside the headings: all within 0.3 s (was 35)


def test_replay_cues_stay_in_order_and_arrows_and_marks_after_their_targets_on_the_real_video():
    for sc in r219_timeline(True)["scenes"]:
        if sc["props"].get("held"):
            continue
        cues = sc["props"]["cues"]
        assert all(b - a >= sync.MIN_GAP_S - 1e-6 for a, b in zip(cues, cues[1:])), (sc["id"], cues)
        ids = [i["id"] for i in sc["props"]["board"]["items"]]
        for it in sc["props"]["board"]["items"]:
            for t in ba._after(it):
                assert t not in ids or ids.index(t) < ids.index(it["id"]), (sc["id"], it["id"])


def said_words(b):
    return {i["id"]: i["say"] for i in b["items"]}


def test_a_heading_still_keeps_its_word_when_no_later_label_needs_it():
    b = board({"id": "t", "write": "Honey", "zone": "top", "say": "honey"}, {"id": "b", "draw": "bee", "say": "bee"})
    narr = "Look at honey and the bee".split()
    wds = [(x, round(0.4 + 0.45 * k, 3), round(0.7 + 0.45 * k, 3)) for k, x in enumerate(narr)]
    ba.reanchor(b, wds)
    assert said_words(b) == {"t": "honey", "b": "bee"}


def test_a_heading_gives_up_the_only_saying_of_a_label_and_goes_to_the_beat_start():
    b = board({"id": "t", "write": "Bees", "zone": "top", "say": "bees"}, {"id": "f", "draw": "flower", "zone": "left", "say": "flower"}, {"id": "h", "write": "bees", "zone": "right", "say": "x"})
    narr = "Oh bees make honey from each flower".split()
    wds = [(x, round(0.4 + 0.45 * k, 3), round(0.7 + 0.45 * k, 3)) for k, x in enumerate(narr)]
    ba.reanchor(b, wds)
    assert [(i["id"], i["say"]) for i in b["items"]] == [("t", "Oh"), ("h", "bees"), ("f", "flower")]       # the label has the first (and only) 'bees', the heading is up at the start


def test_the_heading_takes_the_last_free_mention_of_its_own_words_before_the_first_drawing():
    b = board({"id": "t", "write": "Honey bees", "zone": "top", "say": "bees"}, {"id": "f", "draw": "flower", "zone": "left", "say": "flower"}, {"id": "h", "write": "bees", "zone": "right", "say": "x"})
    narr = "Bees make honey from the nectar of each flower and bees dance".split()
    wds = [(x, round(0.4 + 0.45 * k, 3), round(0.7 + 0.45 * k, 3)) for k, x in enumerate(narr)]
    ba.reanchor(b, wds)
    assert [(i["id"], i["say"]) for i in b["items"]] == [("h", "bees"), ("t", "honey"), ("f", "flower")]     # 'bees' (first) to the label, the heading on 'honey', before the flower


def test_a_written_label_is_not_held_behind_its_drawing_but_an_arrow_and_a_mark_are():
    items = [{"id": "d", "draw": "bee", "zone": "left", "say": "bee"}, {"id": "l", "write": "tiny", "near": "d", "side": "below", "say": "tiny"},
             {"id": "a", "connect": "arrow", "from": "d", "to": "l", "say": "bee"}, {"id": "m", "mark": "circle", "on": "d", "say": "bee"}]
    narr = "A tiny helper called the bee flies away".split()
    wds = [(x, round(0.4 + 0.45 * k, 3), round(0.7 + 0.45 * k, 3)) for k, x in enumerate(narr)]
    b = {"items": [dict(i) for i in items]}
    ba.reanchor(b, wds)
    order = [i["id"] for i in b["items"]]
    assert order.index("l") < order.index("d")                                                      # 'tiny' is said before 'bee': the label is written first
    assert order.index("d") < order.index("a") and order.index("l") < order.index("a") and order.index("d") < order.index("m")


# ================================================================== R384: the R376 confidence rule for board drawings
def test_r384_alarm_drawing_needs_words_that_ask_for_it(lib):
    """A red octagon beside 'Cheating with AI' (the planner asked for it as a metaphor): dropped. A stop sign for 'stop' / 'octagon' talk stays."""
    cheat = [{"id": "d", "draw": "stop_sign", "zone": "left", "say": "cheating"}, {"id": "l", "write": "Cheating with AI", "near": "d", "say": "AI"}, {"id": "t", "write": "Honesty", "zone": "top", "say": "honesty"}]
    out = EL.sanitize({"items": copy.deepcopy(cheat)})["items"]
    assert not any(i.get("draw") == "stop_sign" for i in out) and any(i.get("write") == "Cheating with AI" for i in out)
    kept = EL.sanitize({"items": [{"id": "d", "draw": "stop_sign", "zone": "left", "say": "stop"}, {"id": "t", "write": "Rule", "zone": "top", "say": "rule"}]})["items"]
    assert any(i.get("draw") == "stop_sign" for i in kept)
    beside = EL.sanitize({"items": [{"id": "d", "draw": "stop_sign", "zone": "left"}, {"id": "l", "write": "Octagon", "near": "d"}]})["items"]
    assert any(i.get("draw") == "stop_sign" for i in beside)
    assert drawn("octagon", say="octagon") == ("draw", "stop_sign")            # the stop sign is right for an octagon, when the words say octagon (R384)
    assert drawn("octagon", say="cheating")[0] == "written"


def test_r384_the_alarm_rule_knows_spanish_words_and_accents(lib):
    """A Spanish video about vaccines lost every virus it drew: the rule only knew English words (tests/fixtures/v3/live_wp7_es_vacunas_916_whiteboard.plan.json). The cue word or the label beside
    the drawing names it in Spanish too; a word that does not name it ('amenaza', 'sistema') still does not, and the stop sign beside 'Hacer trampa con IA' is still dropped."""
    import re

    from engine import card_style as cs
    assert set(cs.DRAWING_WORDS_ES) == set(cs.FORBIDDEN_DRAWINGS)
    assert all(w == w.lower() and re.fullmatch(r"[a-z]+", w) for ws in cs.DRAWING_WORDS_ES.values() for w in ws)       # folded: matched against words without accents
    assert drawn("virus", say="microbio") == ("draw", "virus") and drawn("virus", say="infección") == ("draw", "virus") and drawn("virus", say="microbe") == ("draw", "virus")
    assert drawn("virus", say="amenaza")[0] == "written" and drawn("virus", say="sistema")[0] == "written" and drawn("virus", say="threat")[0] == "written"
    beside = EL.sanitize({"items": [{"id": "vr", "draw": "virus", "zone": "left", "say": "real"}, {"id": "l", "write": "microbio real", "near": "vr", "say": "microbio"}]})["items"]
    assert any(i.get("draw") == "virus" for i in beside)
    assert drawn("warning", say="peligro") == ("draw", "warning") and drawn("warning", say="amenaza")[0] == "written"
    trampa = EL.sanitize({"items": [{"id": "d", "draw": "stop_sign", "zone": "left", "say": "trampa"}, {"id": "l", "write": "Hacer trampa con IA", "near": "d", "say": "IA"}, {"id": "t", "write": "Honestidad", "zone": "top", "say": "honestidad"}]})["items"]
    assert not any(i.get("draw") == "stop_sign" for i in trampa) and any(i.get("write") == "Hacer trampa con IA" for i in trampa)
    assert cs.drawing_allowed("virus", "Infección vírica") and cs.drawing_allowed("stop_sign", "Señal de stop") and not cs.drawing_allowed("stop_sign", "Los radiadores suenan")
