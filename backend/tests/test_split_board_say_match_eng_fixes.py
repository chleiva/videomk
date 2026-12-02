"""A model board is not thrown away for how the model SPELLS a word the speaker said (accent, plural, a phrase): such a board used to fall back to the keyword board (invented, neutral rows; no model, no cost)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lambdas"))
from engine import split_boards as sb  # noqa: E402
from engine.whiteboard import library  # noqa: E402

WORDS = "primero mezclamos la harina con agua y luego la levadura come azúcares y suelta dióxido de carbono".split()
ROWS = [{"text": w, "t0": 1.0 + i * 0.4, "t1": 1.3 + i * 0.4} for i, w in enumerate(WORDS)]


def board(items):
    return {"n": 1, "title": "Cómo sube", "kind": "list", "items": [{"write": w, "draw": "", "say": s} for w, s in items]}


def test_the_board_survives_a_plural_an_accent_and_a_phrase_in_say():
    ans = board([("Harina", "harinas"), ("Azúcares", "azucares"), ("Dióxido de carbono", "dioxido de carbono"), ("Levadura", "levadura")])
    got = sb.checked_board(ans, ROWS, 1.0, "es")
    assert got is not None and got["n_items"] == 4
    times = [got["when"][f"k{i}"] for i in range(1, 5)]
    assert times == sorted(times) and times[0] == ROWS[WORDS.index("harina")]["t0"]   # tied to the moment each word was really said


def test_a_phrase_is_tied_to_the_first_word_of_it_that_was_said_and_a_word_never_said_is_still_dropped():
    assert sb.spoken_key("harina de trigo", {"harina": 2.0, "agua": 3.0}) == "harina"
    assert sb.spoken_key("trigo", {"harina": 2.0}) is None
    ans = board([("Harina", "harina"), ("Trigo", "trigo"), ("Agua", "agua"), ("Levadura", "levadura")])
    got = sb.checked_board(ans, ROWS, 1.0, "es")
    assert got is not None and [i["write"] for i in got["items"] if i["id"].startswith("k") and "write" in i] == ["Harina", "Agua", "Levadura"]


def test_the_drawing_lookup_accepts_a_spanish_plural_and_accents():
    assert library.by_name("panes") == library.by_name("pan") and library.by_name("pan")
    assert library.by_name("Barra de pan") == library.by_name("pan")
    assert sb.exact_drawer("Panes") == sb.exact_drawer("pan")
