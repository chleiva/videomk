"""R417: a drawing must belong to the label written beside it (engine/whiteboard/coherence.py) and a search pick needs a minimum score.
Owner case, 3 Dec 2026: a loaf of bread beside 'Tostar semillas', a tooth beside 'Diente de ajo'. Deterministic, invented boards, no model, no network, USD 0."""
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard_cards")

import pytest  # noqa: E402

from common import drawing_misses as dm  # noqa: E402
from engine.scenes.elements import whiteboard as wbe  # noqa: E402
from engine.whiteboard import coherence, library  # noqa: E402


@pytest.fixture(autouse=True)
def _no_search(monkeypatch):
    monkeypatch.setattr(library, "search", lambda phrase, k=3, embed=None: [])      # no model, ever
    monkeypatch.delenv("WB_LABEL_GUARD", raising=False)
    monkeypatch.delenv("DRAWING_MIN_SCORE", raising=False)


def _board():
    """The owner's board (invented copy): a pot with 'Cocinar la pasta', a boxed 'Preparar la salsa', bread with 'Tostar semillas'."""
    return {"items": [
        {"id": "h", "write": "Cocinar y preparar", "zone": "top", "size": "l", "say": "Muy"},
        {"id": "k1", "draw": "pot", "zone": "left", "size": "m", "say": "cocinar"},
        {"id": "k1t", "write": "Cocinar la pasta", "near": "k1", "side": "below", "size": "s", "say": "cocinar"},
        {"id": "k2", "write": "Preparar la salsa", "zone": "right", "size": "l", "say": "salsa"},
        {"id": "a1", "connect": "arrow", "from": "k1", "to": "k2"},
        {"id": "k3", "draw": "bread", "zone": "bottom", "size": "m", "say": "tostar"},
        {"id": "k3t", "write": "Tostar semillas", "near": "k3", "side": "below", "size": "s", "say": "tostar"},
        {"id": "a2", "connect": "arrow", "from": "k2", "to": "k3"}]}


def _by(props, iid):
    return next(i for i in props["items"] if i["id"] == iid)


def test_owner_board_bread_for_seeds_becomes_the_label_in_a_box():
    p = wbe._sanitize(_board())
    assert _by(p, "k1")["draw"] == "pot"                                       # 'Cocinar la pasta' keeps its pot
    assert any(i["id"] == "k1t" and i["write"] == "Cocinar la pasta" for i in p["items"])
    k3 = _by(p, "k3")
    assert "draw" not in k3 and k3["write"] == "Tostar semillas" and k3["boxed"] is True       # no bread: the label, in a box
    assert not any(i["id"] == "k3t" for i in p["items"])                          # not written twice
    assert k3["pick_miss"] == {"label": "Tostar semillas", "object": "bread", "score": 1.0}
    assert [i for i in p["items"] if i.get("connect")]                           # the arrows still have both ends
    assert {(i["from"], i["to"]) for i in p["items"] if i.get("connect")} == {("k1", "k2"), ("k2", "k3")}


def test_garlic_clove_is_not_a_tooth():
    p = wbe._sanitize({"items": [{"id": "g", "draw": "tooth", "zone": "left", "say": "ajo"}, {"id": "gt", "write": "Diente de ajo", "near": "g", "side": "below"}]})
    assert "draw" not in _by(p, "g") and _by(p, "g")["write"] == "Diente de ajo"


def test_sanitize_is_idempotent_on_the_owner_board_and_keeps_the_miss():
    once = wbe._sanitize(_board())
    twice = wbe._sanitize(once)
    assert _by(twice, "k3")["pick_miss"] == _by(once, "k3")["pick_miss"] and _by(twice, "k3")["write"] == "Tostar semillas"
    assert _by(twice, "k1")["draw"] == "pot"


def test_knob_off_restores_the_old_board(monkeypatch):
    monkeypatch.setenv("WB_LABEL_GUARD", "0")
    p = wbe._sanitize(_board())
    assert _by(p, "k3")["draw"] == "bread" and any(i["id"] == "k3t" for i in p["items"])


def test_no_label_beside_means_nothing_to_compare():
    p = wbe._sanitize({"items": [{"id": "b", "draw": "bread", "zone": "left"}, {"id": "t", "write": "Tostar semillas", "zone": "right"}]})
    assert _by(p, "b")["draw"] == "bread"          # the label is not beside this drawing (no `near`): the planner's choice stands


@pytest.mark.parametrize("label,oid,ok", [
    ("Tostar semillas", "bread", False), ("Toast the seeds", "bread", False), ("Semillas tostadas", "bread", False),
    ("Cocinar la pasta", "pot", True),          # the verb itself is a word of the pot
    ("Cocinar la pasta", "bread", False), ("Cook the pasta", "pot", True),
    ("Tostar pan", "bread", True), ("Pan tostado", "bread", True), ("Brot rösten", "bread", True), ("Pain grillé", "bread", True), ("Pão torrado", "bread", True), ("Pane tostato", "bread", True),
    ("Diente de ajo", "tooth", False), ("Clove of garlic", "tooth", False), ("Zahn", "tooth", True), ("Dent", "tooth", True), ("Dentista", "tooth", True),
    ("Queso parmesano", "cheese", True), ("Käse", "cheese", True), ("Fromage", "cheese", True), ("Queijo", "cheese", True), ("Formaggio", "cheese", True),
    ("Taza de café", "cup", True), ("Kaffee", "cup", True), ("Vaso de agua", "glass_water", True),
    ("Preparar la salsa", "pot", True),         # an abstract/unknown word: the symbolic drawing stays (planner's choice)
    ("memoria", "book", True), ("rápido", "brain", True), ("Zinsen", "piggy_bank", True), ("back wall", "water_drop", True),
    ("", "bread", True), ("1000 €", "coin_stack", True),
])
def test_label_fit_table(label, oid, ok):
    assert coherence.check(label, oid)["ok"] is ok, coherence.check(label, oid)


def test_verbs_are_not_objects():
    nouns, verbs, _ = coherence.content("Tostar semillas")
    assert verbs == ["tostar"] and nouns == ["semillas"]
    nouns, verbs, _ = coherence.content("Cocinar la pasta")
    assert verbs == ["cocinar"] and nouns == ["pasta"]
    nouns, verbs, _ = coherence.content("Hervir agua")
    assert verbs == ["hervir"] and nouns == ["agua"]
    assert coherence.content("Ahorrar dinero")[1] == ["ahorrar"] and coherence.content("Ahorrar dinero")[0] == ["dinero"]
    assert coherence.is_verb("mezclar") and coherence.is_verb("preparare")
    assert not coherence.is_verb("mujer") and not coherence.is_verb("pasta") and not coherence.is_verb("tomate")


def test_aliases_are_multilingual_and_not_stem_traps():
    for line in coherence.ALIASES:
        assert len(line.split()) >= 4 and line == line.lower() and all(w.isascii() for w in line.split()), line
    seeds = next(l for l in coherence.ALIASES if l.startswith("semilla")).split()
    assert {"seed", "samen", "graine", "semente", "seme"} <= set(seeds)
    assert coherence._thing("semillas") and coherence._thing("ajo") and coherence._thing("garlic")
    assert not coherence._thing("back") and not coherence._thing("rapido") and not coherence._thing("vapor")      # 'back' is not a 'backen'


def test_drawing_min_score_floor_with_synthetic_scores(monkeypatch):
    monkeypatch.setattr(library, "shares_keyword", lambda asked, oid: True)
    monkeypatch.setattr(coherence, "fits", lambda label, oid: True)
    hit = lambda s: {"id": "x", "score": s}      # noqa: E731
    assert library.accepts("cheese", hit(0.56))                      # sure: always
    assert library.accepts("cheese", hit(0.45))                      # shares a word and over the floor
    assert not library.accepts("cheese", hit(0.35))                  # shares a word but under the floor 0.40
    monkeypatch.setenv("DRAWING_MIN_SCORE", "0")
    assert library.accepts("cheese", hit(0.35))                      # knob 0: the old rule
    monkeypatch.setenv("DRAWING_MIN_SCORE", "0.5")
    assert not library.accepts("cheese", hit(0.45)) and library.accepts("cheese", hit(0.55))
    monkeypatch.setattr(library, "shares_keyword", lambda asked, oid: False)
    monkeypatch.delenv("DRAWING_MIN_SCORE")
    assert not library.accepts("honeycomb", hit(0.5)) and library.accepts("honeycomb", hit(0.55))      # unchanged R215 rule


def test_floor_is_calibrated_on_the_librarys_own_vectors():
    """Unrelated drawings of the library are the model of a wrong pick: their cosine (median 0.33, 90th percentile 0.41) sits under the sure score; the floor 0.40 is the 90th percentile."""
    from engine.whiteboard import retrieval

    M = np.stack([retrieval.vector_of(it) for it in library.index()["items"]])
    M /= np.linalg.norm(M, axis=1, keepdims=True)
    S = (M @ M.T)[np.triu_indices(len(M), 1)]
    assert 0.30 < float(np.percentile(S, 50)) < 0.36 and 0.38 < float(np.percentile(S, 90)) < 0.44
    assert coherence.min_score() == 0.40 < library.SURE_SCORE


def test_miss_log_notes_label_and_object_on_boards_and_split_boards():
    p = wbe._sanitize(_board())
    plan = {"language": "es", "beats": [{"scene": {"type": "whiteboard", "props": p}}]}
    found = dm.collect(plan, match=lambda *a: None)
    assert ("pick", "tostar semillas ~ bread") in found["t"]
    split_plan = {"language": "es", "beats": [], "layers": {"split": {"boards": [{"props": p}]}}}
    assert ("pick", "tostar semillas ~ bread") in dm.collect(split_plan, match=lambda *a: None)["t"]
    assert "pick" in dm.SOURCES
    row = dm.row(found, "es", "vid")
    assert "pick|es|tostar semillas ~ bread" in row["t"]
    assert dm.pick_term({"label": "Mr Smith", "object": "bread"}) is None        # personal wording is still dropped


def test_existing_boards_are_barely_touched():
    """Every `draw` of the saved boards in tests/fixtures that has a label beside it: the guard may drop only a handful (audit R417: 5 of 594)."""
    import glob

    boards = []

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("items"), list) and any(isinstance(i, dict) and i.get("draw") for i in o["items"]):
                boards.append(o["items"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for f in glob.glob(os.path.join(HERE, "fixtures", "**", "*.json"), recursive=True):
        try:
            walk(json.load(open(f, encoding="utf-8")))
        except ValueError:
            pass
    total = dropped = 0
    for items in boards:
        try:
            os.environ["WB_LABEL_GUARD"] = "0"
            a = wbe._sanitize({"items": items})
            os.environ["WB_LABEL_GUARD"] = "1"
            b = wbe._sanitize({"items": items})
        except ValueError:
            continue
        finally:
            os.environ.pop("WB_LABEL_GUARD", None)
        da = {i["id"] for i in a["items"] if i.get("draw")}
        db = {i["id"] for i in b["items"] if i.get("draw")}
        total += len(da)
        dropped += len(da - db)
    assert total > 300 and dropped / total < 0.02


def _swap_one_drawing(plan, with_marker):
    """What the label guard does to ONE drawing of beat 1: its `draw` item goes, its label stays as a boxed item (and, with the marker, carries `pick_miss`)."""
    items = plan["beats"][0]["scene"]["props"]["items"]
    drawn = next(i for i in items if i.get("draw") and any(x.get("write") and x.get("near") == i["id"] for x in items))
    label = next(x for x in items if x.get("write") and x.get("near") == drawn["id"])
    items.remove(drawn)
    label["id"] = drawn["id"]            # the boxed label takes the drawing's id (arrows keep both ends), as `_sanitize` does
    for k in ("near", "side"):
        label.pop(k, None)
    label.update(boxed=True, zone="centre", size="m")
    if with_marker:
        label["pick_miss"] = {"label": label["write"], "object": drawn["draw"], "score": 1.0}


def test_guard_swap_never_fails_a_board_for_count_so_no_paid_review(monkeypatch):
    """Risk of R417: a swapped drawing (picture + label -> one boxed label) lowers the board's solid count by one. The score counts it as before, so the board does not
    fail for 'count' (a director kind) and the paid director re-review is not triggered by the guard."""
    import copy
    from engine.whiteboard import score
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.setattr(score, "COUNT_PASS_COVERAGE", 9.0)      # the 'one short but well covered' pass is off: the bare count decides
    monkeypatch.setattr(score, "MIN_SOLID", 5)                  # the bar of this 10.8 s board is exactly its 5 things
    d = json.load(open(os.path.join(HERE, "fixtures", "whiteboard_plans", "review_cost_qa_2026-11-28.json")))["p5_it_mutuo"]
    base = copy.deepcopy(d["plan"])
    b0 = score.score_plan(base, d["aspect"])[0]
    assert b0["ok"] and "count" not in b0["kinds"]
    marked, plain = copy.deepcopy(base), copy.deepcopy(base)
    _swap_one_drawing(marked, True)
    _swap_one_drawing(plain, False)
    sm, sp = score.score_plan(marked, d["aspect"])[0], score.score_plan(plain, d["aspect"])[0]
    assert sm["solid"] == sp["solid"] == b0["solid"] - 1
    assert "count" not in sm["kinds"] and not sm.get("needs_director")           # guard swap: no director complaint
    assert "count" in sp["kinds"] and sp["needs_director"]                       # control: the same board without the marker WOULD be sent to the director
