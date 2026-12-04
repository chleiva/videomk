"""R537 (docs/LANGUAGES.md "Numbers on screen" and "Captions"): numbers the planner wrote as free text are drawn the way the video's language writes them, and a
caption page never ends on an abbreviation, an initial or a number before its unit.

The German hero QA video (6a84c0dd, 4 Dec 2026) drew '1.2 km³' while the voice said '1,2', and a caption ended on 'Mount St.'. Zero model calls: pure functions,
the saved plan of that video replayed through the timeline builder, and the scene registry read in place."""
import copy
import json
import os
import re

import pytest

from common import ai_knobs
from engine import number_localise, numfmt, timeline as T
from engine.scenes import ELEMENTS, SCENE_TYPES
from engine.scenes import captions as cap

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "..", "lambdas", "engine")
PLAN_DE = os.path.join(HERE, "fixtures", "number_localise_r537", "hero_de_plan.json")
NB, NN = " ", " "

# (language, text as the planner wrote it, as it must be drawn)
CASES = [
    # the German finding, and the comma languages
    ("de", "1.2 km³", "1,2 km³"),
    ("de", "1,2 km³", "1,2 km³"),
    ("de", "12%", "12" + NN + "%"),
    ("de", "12 %", "12" + NN + "%"),
    ("de", "3.5%", "3,5" + NN + "%"),
    ("de", "1,234,567 Menschen", "1" + NB + "234" + NB + "567 Menschen"),
    ("de", "1,234.5 t", "1234,5 t"),
    ("de", "1.234,5 t", "1.234,5 t"),
    ("de", "12" + NB + "345,6", "12" + NB + "345,6"),
    ("de", "12" + NB + "345.6", "12" + NB + "345,6"),
    ("de", "$4.2B", "$4,2B"),
    ("de", "0.500 mm", "0,500 mm"),
    ("de", "-3.5 °C", "-3,5 °C"),
    ("de", "1.5–2.5 m", "1,5–2,5 m"),
    ("de", "1.2km", "1,2km"),
    ("fr", "3.5%", "3,5" + NN + "%"),
    ("fr", "1,234,567.89 €", "1" + NB + "234" + NB + "567,89 €"),
    ("es", "3.5%", "3,5%"),
    ("es", "3,5 %", "3,5 %"),
    ("es", "1,250.5 millones", "1250,5 millones"),
    ("it", "2.75 miliardi", "2,75 miliardi"),
    ("pt", "4.5 milhões", "4,5 milhões"),
    ("nl", "7.25 euro", "7,25 euro"),
    ("pl", "0.8 mln", "0,8 mln"),
    ("fi", "9.81 m/s²", "9,81 m/s²"),
    # the point languages: English, Korean, Japanese
    ("en", "1.2 km³", "1.2 km³"),
    ("en", "3.5%", "3.5%"),
    ("en", "1,234,567", "1,234,567"),
    ("en", "1.234,5", "1,234.5"),
    ("en", "1.234.567", "1,234,567"),
    ("en", "3,5 km", "3.5 km"),
    ("en", "12" + NB + "345,6", "12,345.6"),
    ("ko", "1.234,5", "1,234.5"),
    ("ko", "3.5%", "3.5%"),
    ("ja", "2,5 km", "2.5 km"),
    ("ja", "1,200", "1,200"),
]
# never changed in any language: years, dates, addresses, versions, codes, times, phone numbers
UNTOUCHED = ["1980", "Mount St. Helens 1980", "18.05.1980", "93.184.216.34", "Web 2.0", "iOS 17.2", "v1.2", "A4.5", "#3.5", "Kapitel 3.1", "10.30 Uhr",
             "+49 30 1234567", "030.1234.5678", "1.2.3", "Am 18. Mai", "2024–2025", "COVID-19", "x_1.5", "user@3.5", "12:30"]
LANGS = ("en", "es", "fr", "de", "it", "pt", "nl", "pl", "fi", "ko", "ja")


@pytest.mark.parametrize("lang,text,want", CASES)
def test_localise_text_per_language(lang, text, want):
    got, notes = numfmt.localise_text(text, lang)
    assert got == want and notes == []


@pytest.mark.parametrize("lang", LANGS)
def test_idempotent_and_digits_intact(lang):
    for _, text, _ in CASES:
        once, _ = numfmt.localise_text(text, lang)
        twice, _ = numfmt.localise_text(once, lang)
        assert twice == once, (lang, text)
        assert re.sub(r"\D", "", once) == re.sub(r"\D", "", text), (lang, text, once)   # only separators move, never a digit


@pytest.mark.parametrize("lang", LANGS)
def test_never_changed(lang):
    for text in UNTOUCHED:
        assert numfmt.localise_text(text, lang)[0] == text, (lang, text)


def test_ambiguous_left_and_noted_unless_the_voice_settles_it():
    assert numfmt.localise_text("10,000 Besucher", "de") == ("10,000 Besucher", ["ambiguous number '10,000' left as written"])
    assert numfmt.localise_text("1.234 m", "de")[0] == "1.234 m"
    # the voice says the same digits: its reading decides
    assert numfmt.localise_text("10,000 Besucher", "de", "Es kamen 10.000 Besucher")[0] == "10" + NB + "000 Besucher"
    assert numfmt.localise_text("3,300", "de", "rund 3.300 Meter")[0] == "3300"
    assert numfmt.localise_text("1.234", "de", "genau 1,234 Sekunden")[0] == "1,234"
    assert numfmt.localise_text("1.234", "de", "genau 1.234 Sekunden")[0] == "1.234"
    # English-style video: the English reading is the convention, nothing is noted (no record on an English timeline)
    assert numfmt.localise_text("3,300 feet", "en") == ("3,300 feet", [])
    assert numfmt.localise_text("1.234 s", "en", "it took 1,234 seconds")[0] == "1,234 s"


def test_not_a_string_or_no_digit_is_returned_as_it_is():
    for v in (None, 3.5, 12, ["1.2"], "Mount St. Helens", ""):
        assert numfmt.localise_text(v, "de") == (v, [])


# ---------------------------------------------------------------- every scene type goes through the one function

def test_every_scene_type_is_classified():
    """A new scene type fails here until engine/number_localise.SCENES says whether its text is localised (and which keys are machine form) or why not."""
    missing = [t for t in SCENE_TYPES if t not in number_localise.SCENES]
    assert not missing, f"add these scene types to engine/number_localise.SCENES: {missing}"
    for t, spec in number_localise.SCENES.items():
        assert spec[0] == number_localise.WALK or (spec[0] is None and spec[1]), t


def test_static_one_shared_function():
    """The timeline builder calls the walk behind the knob, and no scene module rewrites decimal marks on its own (numfmt is the one place)."""
    src = open(os.path.join(ENGINE, "timeline.py"), encoding="utf-8").read()
    assert 'ai_knobs.on("number_localise_on")' in src and "number_localise.assign(scenes" in src
    nl = open(os.path.join(ENGINE, "number_localise.py"), encoding="utf-8").read()
    assert "numfmt.localise_text(" in nl
    bad = []
    for root, _, files in os.walk(os.path.join(ENGINE, "scenes")):
        for f in files:
            if f.endswith(".py"):
                s = open(os.path.join(root, f), encoding="utf-8").read()
                if re.search(r"""\.replace\(\s*["']\.["']\s*,\s*["'],["']\s*\)""", s):
                    bad.append(f)
    assert not bad, f"decimal marks rewritten outside engine/numfmt.py: {bad}"


# per scene type: a drawn field that must change in German, and a machine field that must not
SCENE_FIXTURES = [
    ("stat", {"value": "1.2 km³", "label": "Material 1980"}, "value", "1,2 km³"),
    ("image", {"asset": "a/img_1.2.jpg", "word": "1.2 km³", "overlay": {"style": "documentary", "kicker": "3.5%", "lt": {"v": "strap", "a": "Höhe 2.5 km"}}}, "word", "1,2 km³"),
    ("clip", {"asset": "a/c.mp4", "overlay": {"style": "editorial", "ch": {"v": "full", "n": 1, "k": "Kapitel 1", "t": "Die 1.5 Grad"}}}, None, None),
    ("chart", {"title": "Wachstum 2.5%", "labels": ["2019", "Q1 2.5"], "values": [1.5, 2.5], "unit": "%"}, "title", "Wachstum 2,5" + NN + "%"),
    ("table", {"columns": ["Plan", "Preis"], "rows": [["Basis", "$7.50"], ["Pro", "$11.99"]], "title": "Preise"}, None, None),
    ("timeline", {"title": "Zeitleiste", "events": [{"date": "1980", "label": "1.2 km³ Material"}, {"date": "2004", "label": "Neue Kuppel"}]}, None, None),
    ("versus", {"a": {"name": "A", "tagline": "0.5 s"}, "b": {"name": "B", "tagline": "2 s"}, "rows": [{"label": "Zeit", "a": "1.5 h", "b": "3 h"}]}, None, None),
    ("ranking", {"items": [{"label": "Frankreich", "value": "100.5M"}, {"label": "Spanien", "value": "85M"}], "title": "Top"}, None, None),
    ("funnel", {"title": "Weg", "stages": [{"label": "Besuch", "value": "1,234,567"}, {"label": "Kauf", "value": "90"}]}, None, None),
    ("map", {"mode": "focus", "title": "Portugal", "caption": "92.2 tausend km²", "focus": ["Portugal"]}, "caption", "92,2 tausend km²"),
    ("chapter_card", {"title": "Tag 2", "subtitle": "", "kicker": "Etappe 2.5", "photo": "P1"}, "kicker", "Etappe 2,5"),
    ("whiteboard", {"items": [{"id": "n", "write": "1.2 km³", "zone": "top", "say": "1.2"}]}, None, None),
    ("counter", {"value": "4.2", "decimals": 1, "prefix": "$", "unit": "B", "label": "Umsatz 3.5 Mrd."}, "label", "Umsatz 3,5 Mrd."),
]


@pytest.mark.parametrize("stype,props,field,want", SCENE_FIXTURES)
def test_scene_fields_in_german(stype, props, field, want):
    sc = {"type": stype, "props": copy.deepcopy(props), "words": [["Ausgeworfen", 0, 1], ["wurden", 1, 2]]}
    number_localise.localise_scene(sc, "de", 0)
    p = sc["props"]
    if field:
        assert p[field] == want
    flat = json.dumps(p, ensure_ascii=False)
    assert "1.2 km³" not in flat and "3.5%" not in flat and "$7.50" not in flat and "0.5 s" not in flat and "1.5 h" not in flat and "100.5M" not in flat
    if stype == "image":
        assert p["asset"] == "a/img_1.2.jpg" and p["overlay"]["kicker"] == "3,5" + NN + "%" and p["overlay"]["lt"]["a"] == "Höhe 2,5 km"
    if stype == "clip":
        assert p["overlay"]["ch"]["t"] == "Die 1,5 Grad" and p["overlay"]["ch"]["n"] == 1
    if stype == "chart":
        assert p["values"] == [1.5, 2.5] and p["labels"] == ["2019", "Q1 2,5"]
    if stype == "table":
        assert p["rows"] == [["Basis", "$7,50"], ["Pro", "$11,99"]]
    if stype == "timeline":
        assert p["events"][0] == {"date": "1980", "label": "1,2 km³ Material"}
    if stype == "funnel":
        assert p["stages"][0]["value"] == "1" + NB + "234" + NB + "567"
    if stype == "whiteboard":
        assert p["items"][0]["write"] == "1,2 km³" and p["items"][0]["say"] == "1.2"   # the sync anchor is never touched
    if stype == "counter":
        assert p["value"] == "4.2" and p["decimals"] == 1   # machine form: the scene formats it in the language itself


@pytest.mark.parametrize("stype", [t for t in SCENE_TYPES if t in ELEMENTS])
def test_samples_keep_every_value(stype):
    """Every element's own samples, cleaned and localised for German: no number leaf changes, no string's digits change, a machine key of the type is untouched."""
    el = ELEMENTS[stype]
    for smp in el.samples:
        try:
            clean = el.sanitize(copy.deepcopy(smp))
        except Exception:   # noqa: BLE001 - a sample that needs prepared data
            continue
        sc = {"type": stype, "props": copy.deepcopy(clean)}
        number_localise.localise_scene(sc, "de", 0)

        def leaves(o, path=""):
            if isinstance(o, dict):
                for k, v in o.items():
                    yield from leaves(v, f"{path}.{k}")
            elif isinstance(o, list):
                for i, v in enumerate(o):
                    yield from leaves(v, f"{path}[{i}]")
            else:
                yield path, o
        before, after = dict(leaves(clean)), dict(leaves(sc["props"]))
        assert before.keys() == after.keys()
        for k, v in before.items():
            if isinstance(v, str):
                assert re.sub(r"\D", "", v) == re.sub(r"\D", "", after[k]), (stype, k)
            else:
                assert after[k] == v, (stype, k)
        for key in number_localise.SCENES[stype][1] if number_localise.SCENES[stype][0] else ():
            assert sc["props"].get(key) == clean.get(key)


# ---------------------------------------------------------------- the German hero, replayed

def _replay(knob_on: bool):
    p = json.load(open(PLAN_DE, encoding="utf-8"))
    ai_knobs.set({**(p.get("ai") or {}), **({"number_localise_on": True} if knob_on else {})})
    try:
        return T.build_timeline(copy.deepcopy(p), T.beat_info_from_plan(p), video_id="6a84c0dd-268d-558d-a132-4a8bd2082f01")
    finally:
        ai_knobs.set({})


def test_german_hero_replay_number_card_reads_comma(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    on, off = _replay(True), _replay(False)
    assert [s["props"].get("word") for s in off["scenes"]][-1] == "1.2 km³" and "number_localise" not in off   # knob off: as the QA video was made
    assert [s["props"].get("word") for s in on["scenes"]][-1] == "1,2 km³"
    assert on["number_localise"] == {"lang": "de", "changed": ["3:word"]}
    assert [w[0] for w in on["scenes"][-1]["words"]] == [w[0] for w in off["scenes"][-1]["words"]]   # what is said (and captioned) is never touched
    rest_on = {k: v for k, v in on.items() if k not in ("number_localise", "scenes")}
    rest_off = {k: v for k, v in off.items() if k != "scenes"}
    assert json.dumps(rest_on, sort_keys=True) == json.dumps(rest_off, sort_keys=True)


def test_knob_plumbing(monkeypatch):
    assert "number_localise_on" in ai_knobs.BOOL and ai_knobs.clean({"number_localise_on": True}) == {"number_localise_on": True}
    from common import plans
    assert plans.KNOBS["number_localise_on"] == (None, "bool", None, None)   # None = the stage default
    monkeypatch.delenv("PLANS_NUMBER_LOCALISE_DEFAULT", raising=False)
    src = open(os.path.join(HERE, "..", "plans_feature.py"), encoding="utf-8").read()
    assert 'env["PLANS_NUMBER_LOCALISE_DEFAULT"] = "0" if is_prod else "1"' in src   # ON on QA, OFF in production until the lead flips it


def test_nothing_written_when_nothing_changes():
    scenes = [{"type": "stat", "props": {"value": "1,2 km³", "label": "x"}}, {"type": "image", "props": {"word": "1980"}}]
    snap = copy.deepcopy(scenes)
    assert number_localise.assign(scenes, "de") is None and scenes == snap
    en = [{"type": "stat", "props": {"value": "1.2 km³", "label": "x"}}, {"type": "chart", "props": {"labels": ["1,200", "3.5%"], "values": [1, 2]}}]
    snap = copy.deepcopy(en)
    assert number_localise.assign(en, "en") is None and en == snap


# ---------------------------------------------------------------- captions

def _old_paginate(words, max_words=cap.MAX_WORDS):
    """The page rule before R537, kept here to prove pages without a glued word are unchanged."""
    pages, cur = [], []
    for w in words:
        cur.append(w)
        end_sentence = w[0].rstrip().endswith((".", "!", "?"))
        end_clause = w[0].rstrip().endswith((",", ";", ":", "—"))
        if end_sentence and len(cur) >= 3 or len(cur) >= max_words or (end_clause and len(cur) >= max_words - 3):
            pages.append(cur)
            cur = []
    if cur:
        if pages and len(cur) <= 2:
            pages[-1].extend(cur)
        else:
            pages.append(cur)
    return pages


def _w(text):
    return [(t, float(i), float(i) + 0.9) for i, t in enumerate(text.split())]


def _pages(text, n=cap.MAX_WORDS):
    return [" ".join(x[0] for x in p) for p in cap.paginate(_w(text), n)]


def test_mount_st_helens_stays_on_one_page():
    text = "Am 18. Mai 1980 explodierte der Mount St. Helens, nachdem seine ganze Nordflanke abgerutscht war."
    for n in (5, 6, 8, 11):
        for p in _pages(text, n):
            assert not p.endswith(("St.", " 18.")), (n, p)
    assert [" ".join(x[0] for x in p) for p in _old_paginate(_w(text), 8)][0].endswith("Mount St.")   # the QA finding, with the old rule


@pytest.mark.parametrize("text,bad_end", [
    ("Then Dr. Smith and Mrs. Jones met Prof. Brown at the old station today.", ("Dr.", "Mrs.", "Prof.")),
    ("The author J. R. R. Tolkien wrote the book in the old house nearby.", ("J.", "R.")),
    ("Er sagte z. B. dass Hr. Meier um 18. Mai kommt und so weiter geht.", ("z.", "B.", "Hr.")),
    ("La Sra. García y el Sr. López llegaron muy temprano a la reunión.", ("Sra.", "Sr.")),
    ("Ausgeworfen wurden 1,2 Kubikkilometer Material. Nicht Lava, sondern Druck.", ("1,2",)),
    ("It weighs about 3.5 tonnes vs. the old model etc. and more.", ("3.5", "vs.")),
])
def test_no_page_ends_on_a_glued_word(text, bad_end):
    for n in range(3, 12):
        pages = _pages(text, n)
        assert " ".join(pages) == text
        for p in pages[:-1]:
            assert not p.endswith(bad_end), (n, p)
            assert len(p.split()) <= n + cap.GLUE_EXTRA


def test_pages_without_glued_words_are_unchanged():
    texts = ["Gas und Dampf im Magma dehnten sich aus, wie in einer Sprudelflasche.",
             "Zwei Monate lang stieg Magma auf, der Berg wölbte sich, Erdbeben und Dampf warnten.",
             "The sky looks blue because air scatters blue light more than red light. At sunset the light travels further, so the reds win.",
             "En 1980 la montaña explotó. Nadie lo esperaba así; todos miraban al norte, hacia el valle.",
             "It ended in 1980. Then everything changed, and nobody went back."]
    for t in texts:
        for n in range(3, 12):
            assert cap.paginate(_w(t), n) == _old_paginate(_w(t), n), (t, n)


def test_korean_pages_keep_the_old_rule():
    t = "화산은 1.2 km³ 의 물질을 뿜었다. 그리고 St. Helens 는 조용해졌다 오늘 다시."
    for n in range(3, 9):
        assert cap.paginate(_w(t), n) == _old_paginate(_w(t), n)


def test_glued_rules():
    assert cap.glued("St.", "Helens,") and cap.glued("Dr.", "Müller") and cap.glued("J.", "R.") and cap.glued("1,2", "Kubikkilometer") and cap.glued("18.", "Mai")
    assert not cap.glued("1980.", "Danach") and not cap.glued("18.", "Danach") and not cap.glued("no.", "Then") and cap.glued("No.", "5") and not cap.glued("St.", "")
    assert not cap.glued("Helens,", "nachdem") and not cap.glued("12,", "dann")
