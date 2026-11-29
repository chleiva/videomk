"""R220: a line said twice in a row (docs/CHART_LABELS_DUP_BEATS_2026-11-29.md). No model: the saved planner answers of the QA cartoon 29aecd74 (R219): the beat sheet (S1) and the patch round (S1r)
that wrote the fox's line over the turtle's beat 14."""
import copy
import json
import logging
import os

import pytest

from engine import dup_beats as db
from engine.v3 import prompts as P, stages

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "dup_beats")


def load(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return json.load(f)


CK = load("r219_checkpoint.json")
SHEET = json.loads(CK["s1"])
PATCH = json.loads(CK["s1r"])
PLAN = load("r219_plan_beats.json")["beats"]
TURTLE = "Into honeycomb, Paco. It's made of beeswax, with hundreds or thousands of six-sided cells."
FOX = "Six sides! Like tiny wax rooms, each one a little honey pot. I like that."


def beat(text, speaker=None, **kw):
    return {"narration": text, "speaker": speaker, **kw} if speaker else {"narration": text, **kw}


# ----------------------------------------------------------------------------------------------- the real case
def test_the_saved_patch_wrote_the_foxs_line_over_the_turtles_beat():
    """The cause: beat 14 was patched with (an enlarged copy of) beat 15's line."""
    assert SHEET["beats"][13]["narration"] == TURTLE and SHEET["beats"][14]["narration"] == FOX
    e14 = next(e for e in PATCH["beats"] if e["n"] == 14)
    assert e14["narration"].startswith("Six sides! Like tiny wax rooms in a big apartment house")
    assert db.is_repeat(e14["narration"], SHEET["beats"][14]["narration"])


def test_the_patch_is_not_applied_when_it_repeats_the_next_beat(caplog):
    caplog.set_level(logging.WARNING)
    out = stages.apply_beat_patch(SHEET, PATCH, [1, 3, 6, 10, 13, 14, 16, 20])
    assert out["beats"][13]["narration"] == TURTLE and out["beats"][14]["narration"] == FOX      # the turtle keeps its answer
    assert any("V3_PATCH_ECHO beat=14" in r.getMessage() for r in caplog.records)
    assert out["beats"][12]["narration"].startswith("So the bee puts the honey somewhere to store it. Tula")    # the other rewrites still go in
    assert out["beats"][15]["narration"].startswith("But the honey is still runny at first, Tula. It pours like juice")
    texts = [b["narration"] for b in out["beats"]]
    assert not any(db.is_repeat(a, b) for a, b in zip(texts, texts[1:]))


def test_without_the_guard_the_same_patch_makes_the_repeat(monkeypatch):
    monkeypatch.setattr(db, "patch_is_echo", lambda *a, **k: False)
    out = stages.apply_beat_patch(SHEET, PATCH, [14])
    assert db.is_repeat(out["beats"][13]["narration"], out["beats"][14]["narration"])


def test_the_saved_plan_loses_the_second_beat_and_keeps_the_rest_in_order(caplog):
    caplog.set_level(logging.WARNING)
    run = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), minutes=3.0)
    raw = [{"narration": b["narration"], "speaker": b["speaker"], "scene": {"type": "title", "props": {"title": "Honey"}}} for b in PLAN]
    plan, warns, _ = stages.assemble(run, {"title": "T", "voices": {"parrot": {}, "turtle": {}, "fox": {}}}, copy.deepcopy(raw), 3.0)
    texts = [b["narration"] for b in plan["beats"]]
    assert len(PLAN) == 20 and len(texts) == 19
    assert texts.count(FOX) == 0 and texts.count(PLAN[13]["narration"]) == 1       # the second of the two is gone (the first, enlarged one stays: it is what the saved plan has at 14)
    assert [t for t in texts] == [b["narration"] for k, b in enumerate(PLAN) if k != 14]
    assert [b.get("speaker") for b in plan["beats"]][12:16] == ["parrot", "turtle", "parrot", "turtle"]     # no two in a row the same: the turns go on
    assert any("V3_DUP_BEAT_DROPPED beat=15 repeats beat=14" in r.getMessage() for r in caplog.records)
    assert run.calls.ledger.events == {"v3_dup_beat_dropped": 1}
    assert any("beat 14: repeats beat 13, dropped" in w for w in warns)


# ----------------------------------------------------------------------------------------------- the rule
CASES = [
    # (name, a, b, repeat?)
    ("the real pair", "Six sides! Like tiny wax rooms in a big apartment house, each one a little honey pot. I like that.", FOX, True),
    ("the same text", "Water slowly evaporates in the hive and the honey gets thick.", "Water slowly evaporates in the hive and the honey gets thick.", True),
    ("case and punctuation only", "Water slowly evaporates in the hive, and the honey gets thick!", "water slowly evaporates in the hive and the honey gets THICK", True),
    ("one word different of ten", "Bees fly from flower to flower and collect sweet nectar.", "Bees fly from flower to flower and collect sweet juice.", False),    # 8/10 words: not 0.9
    ("one word different of twenty", "Bees fly from flower to flower all day long and collect the sweet nectar for the hive today.",
     "Bees fly from flower to flower all day long and collect the sweet nectar for the hive tonight.", True),
    ("accents", "El panal tiene seis lados y cada celda guarda un poco de miel.", "El panal tiene seis lados y cada celda guarda un poco de miél.", True),
    ("a refrain is short", "Hola!", "Hola!", False),
    ("a five word line", "Yes, exactly! Well said.", "Yes, exactly! Well said.", False),
    ("five words twice", "I like that a lot", "I like that a lot", False),
    ("six words twice", "I like that a lot, Tula.", "I like that a lot, Tula.", True),
    ("a different answer to the same question", "Into honeycomb, Paco. It's made of beeswax, with hundreds of cells.", "The bees store it in jars that a farmer gives them every spring.", False),
    ("a short echo of the first half", "Honey is made from nectar that bees collect from flowers all day long.", "Honey is made from nectar.", False),      # 5 words: a refrain-size echo
    ("a shorter line inside a much longer one", "Honey is made from nectar that bees collect from flowers.", "Honey is made from nectar that bees collect from flowers in the spring meadows near the old hive "
     "where the farmer keeps them every year.", False),
    ("German", "Die Bienen sammeln den Nektar und tragen ihn zurück in den Bienenstock.", "Die Bienen sammeln den Nektar und tragen ihn zurück in den Bienenstock!", True),
    ("Spanish different", "Las abejas llevan el néctar a la colmena para hacer miel.", "La colmena guarda la miel en celdas de cera durante el invierno.", False),
]


@pytest.mark.parametrize("name,a,b,expected", CASES, ids=[c[0] for c in CASES])
def test_what_counts_as_a_repeat(name, a, b, expected):
    assert db.is_repeat(a, b) is expected


def test_a_refrain_said_by_two_characters_is_never_dropped():
    beats = [beat("Hola!", "parrot"), beat("Hola!", "turtle"), beat("Hola, hola, hola!", "fox"), beat("Hola!", "parrot")]
    kept, drops = db.drop_repeats(beats)
    assert kept == beats and drops == []


def test_the_second_is_dropped_by_default_and_a_pause_between_does_not_hide_a_repeat():
    a, b = "The honey is thick and sticky because the water has gone away.", "The honey is thick and sticky because the water has gone away."
    beats = [beat(a, "turtle"), {"narration": "", "silent": True, "hold": 2.0}, beat(b, "fox"), beat("Why does it keep for so many years, Tula?", "parrot")]
    kept, drops = db.drop_repeats(beats)
    assert kept == [beats[0], beats[1], beats[3]] and drops == [{"index": 2, "of": 0, "similarity": 1.0, "words": 12, "kept": "first"}]


def test_when_dropping_the_second_would_make_one_speaker_talk_twice_the_first_goes():
    a, b = "The honey is thick and sticky because the water has gone away.", "The honey is thick and sticky because the water has gone away!"
    beats = [beat("Where does it go, Tula? Is there a pantry?", "parrot"), beat(a, "fox"), beat(b, "turtle"), beat("Is that why honey keeps for years and years?", "fox")]
    kept, drops = db.drop_repeats(beats)
    assert [x["speaker"] for x in kept] == ["parrot", "turtle", "fox"] and drops[0]["kept"] == "second" and drops[0]["index"] == 1


def test_a_chapter_title_on_the_dropped_beat_moves_to_the_one_that_stays():
    a = "The honey is thick and sticky because the water has gone away."
    beats = [beat("Where does it go, Tula? Is there a pantry?", "parrot"), beat(a, "fox", chapter="Thick honey"), beat(a, "turtle"), beat("Is that why honey keeps for years and years?", "fox")]
    kept, drops = db.drop_repeats(beats)
    assert kept[1]["speaker"] == "turtle" and kept[1]["chapter"] == "Thick honey" and "chapter" not in beats[2]


def test_three_in_a_row_leave_one():
    a = "The honey is thick and sticky because the water has gone away."
    kept, drops = db.drop_repeats([beat(a), beat(a), beat(a)])
    assert len(kept) == 1 and len(drops) == 2


def test_a_plan_without_repeats_is_returned_as_it_is():
    beats = [beat(b["narration"], b["speaker"]) for b in SHEET["beats"] if True]
    kept, drops = db.drop_repeats(beats[:14] + beats[15:])      # the saved sheet without its own beat 15 ("Six sides!") has no repeat
    assert drops == [] and len(kept) == 19
    kept, drops = db.drop_repeats(beats)
    assert drops == [] and len(kept) == 20                      # and the sheet as the model wrote it has none either: the repeat came from the patch
