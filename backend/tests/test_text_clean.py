"""R212: deterministic text clean-up of planner text (engine/text_clean.py): list numbers next to a number badge, and the 'hHHallo!' heading."""
import pytest

from engine import text_clean as tc
from engine.scenes import ELEMENTS
from engine.scenes import list_scenes as ls


# ----------------------------------------------------------------------------- a single item: the ordinal pattern
@pytest.mark.parametrize("raw,clean", [
    # English
    ("1. Pick a topic", "Pick a topic"),
    ("2) Write the script", "Write the script"),
    ("(3) Record the voice", "Record the voice"),
    ("4 - Publish it", "Publish it"),
    ("5 – Share it", "Share it"),
    ("6 — Celebrate", "Celebrate"),
    ("  1.   Spaces around  ", "Spaces around"),
    ("10. Tenth step", "Tenth step"),
    # Spanish
    ("1. Elige un tema", "Elige un tema"),
    ("2) Escribe el guion", "Escribe el guion"),
    ("(3) Graba la voz", "Graba la voz"),
    ("1 - ¿Qué es el agua?", "¿Qué es el agua?"),
    # German
    ("1. Ein Thema wählen", "Ein Thema wählen"),
    ("2) Das Skript schreiben", "Das Skript schreiben"),
    ("(3) Die Stimme aufnehmen", "Die Stimme aufnehmen"),
    ("4 – Veröffentlichen", "Veröffentlichen"),
    # the real items of the QA video 3d2fd4e0 ('Three greetings')
    ("1. hello (English)", "hello (English)"),
    ("2. hola (Spanish)", "hola (Spanish)"),
    ("3. hallo (German)", "hallo (German)"),
])
def test_a_leading_ordinal_is_stripped(raw, clean):
    assert tc.strip_list_number(raw) == clean


@pytest.mark.parametrize("raw", [
    # real numbers inside the text stay
    "3 reasons to learn", "2026 plan", "5G networks", "1.5 million people", "3.14 is pi", "1-2 years", "5-star hotel", "100% sure", "24/7 help", "9 to 5",
    "Top 10 tips", "Sprint 2. Review", "COVID-19", "A1. Appendix", "1st place", "2nd step", "1.º premio", "Tres 3. veces",
    # German and Spanish dates and ordinals: content
    "3. Oktober", "1. Mai ist Feiertag", "24. Dezember", "5. Januar", "1. mayo",
    # nothing left after the number: keep it
    "1.", "(2)", "3 -",
    # not at the start
    "Step 1. Pick", "see (1) above",
    # three digits and more are not a list position
    "100. Hundred", "2026. Year",
    "", "plain item",
])
def test_real_numbers_and_dates_are_never_stripped(raw):
    assert tc.strip_list_number(raw) == raw


# ----------------------------------------------------------------------------- a list: every item must carry its own place
def test_a_list_is_cleaned_only_when_every_item_has_its_own_number_in_order():
    assert tc.clean_list_items(["1. a", "2. b", "3. c"]) == ["a", "b", "c"]
    assert tc.clean_list_items(["1) uno", "2) dos"]) == ["uno", "dos"]
    assert tc.clean_list_items(["(1) eins", "(2) zwei", "(3) drei", "(4) vier"]) == ["eins", "zwei", "drei", "vier"]
    assert tc.clean_list_items(["1 – one", "2 – two", "3 – three"]) == ["one", "two", "three"]   # the QA video's counting list: the badge says the number
    assert tc.clean_list_items(["1. only one"]) == ["only one"]
    # not a numbered list: untouched
    assert tc.clean_list_items(["1. a", "b", "3. c"]) == ["1. a", "b", "3. c"]          # mixed
    assert tc.clean_list_items(["1. a", "3. c", "2. b"]) == ["1. a", "3. c", "2. b"]    # out of order
    assert tc.clean_list_items(["2. b", "3. c"]) == ["2. b", "3. c"]                      # does not start at 1
    assert tc.clean_list_items(["2026", "2027"]) == ["2026", "2027"]
    assert tc.clean_list_items(["1. Mai", "2. Juni"]) == ["1. Mai", "2. Juni"]            # German dates
    assert tc.clean_list_items(["1. a", "2. b"], numbered=False) == ["1. a", "2. b"]      # no number badge drawn: leave it
    assert tc.clean_list_items([]) == []
    assert tc.clean_list_items(["1. a", 2]) == ["1. a", 2]                                 # not strings: left alone
    once = tc.clean_list_items(["1. a", "2. b"])
    assert tc.clean_list_items(once) == once                                                 # idempotent


# ----------------------------------------------------------------------------- where it is called: the presenter points and the numbered bullet looks
def test_the_presenter_drops_the_numbers_its_badges_already_show():
    out = ELEMENTS["presenter"].sanitize({"heading": "Three greetings", "points": ["1. hello (English)", "2. hola (Spanish)", "3. hallo (German)"], "character": "fox"})
    assert out["points"] == ["hello (English)", "hola (Spanish)", "hallo (German)"]
    assert out["heading"] == "Three greetings"
    keep = ELEMENTS["presenter"].sanitize({"heading": "Numbers", "points": ["3 reasons", "2026 plan", "5G"], "character": "fox"})
    assert keep["points"] == ["3 reasons", "2026 plan", "5G"]
    heading = ELEMENTS["presenter"].sanitize({"heading": "1. Picture + word: JUMP", "character": "fox"})
    assert heading["heading"] == "1. Picture + word: JUMP"   # a heading has no badge: untouched


def test_bullets_strip_numbers_only_in_the_looks_that_draw_a_number_badge(monkeypatch):
    seen = {}

    def fake(name):
        def look(cv, items, *a, **k):
            seen[name] = list(items)
        return look

    for name in list(ls._LOOKS):
        monkeypatch.setitem(ls._LOOKS, name, fake(name))
    monkeypatch.setattr(ls, "backdrop", lambda *a, **k: None)
    monkeypatch.setattr(ls, "title_block", lambda *a, **k: 100.0)
    monkeypatch.setattr(ls, "area", lambda ctx, y: (100.0, 900.0))
    items = ["1. one thing", "2. another", "3. and a third"]
    for style, expect_stripped in (("rail", True), ("spotlight", True), ("cards", True), ("keywords", False)):
        seen.clear()
        ls.draw(None, {"items": items, "style": style}, 0.0, 6.0, _theme(), None)
        assert seen[style] == (["one thing", "another", "and a third"] if expect_stripped else items), style


def _theme():
    from engine.theme import get_theme

    return get_theme("sunrise")


# ----------------------------------------------------------------------------- the 'hHHallo!' heading (QA video 3d2fd4e0, scenes 5 and 6)
def test_the_real_heading_hHHallo_is_collapsed_to_Hallo():
    # the planner wrote the heading from the narration "Bei \"hallo\" hört man das h ganz laut: hhhallo!"; the saved plan and the saved timeline carry it as 'hHHallo!'
    assert tc.collapse_stretched("hHHallo!") == "Hallo!"
    out = ELEMENTS["presenter"].sanitize({"heading": "  hHHallo!   ", "points": ["The h is loud in German"], "character": "fox"})
    assert out["heading"] == "Hallo!" and out["points"] == ["The h is loud in German"]


@pytest.mark.parametrize("raw,clean", [
    ("hHHallo!", "Hallo!"), ("hHallo", "Hallo"), ("hHHHello", "Hello"), ("sSSalud", "Salud"), ("Say hHHallo", "Say hallo"), ("Ready? hHHallo!", "Ready? Hallo!"),
    ("hHHallo! hHHello!", "Hallo! Hello!"), ("(hHHallo)", "(Hallo)"), ("áÁÁrbol", "Árbol"),
])
def test_a_stretched_first_letter_with_a_case_flip_collapses(raw, clean):
    assert tc.collapse_stretched(raw) == clean


@pytest.mark.parametrize("raw", [
    "Hallo!", "hallo", "Hhhallo!", "HHHALLO", "iPhone", "eBay", "YouTube", "McDonald", "pH", "mRNA", "DNA", "iOS 18", "eSports", "fMRI scan", "hHAllo",
    "Hello, Hola, Hallo", "The h is loud", "A", "", "ab", "x1",
])
def test_ordinary_words_and_brand_names_are_untouched(raw):
    assert tc.collapse_stretched(raw) == raw
