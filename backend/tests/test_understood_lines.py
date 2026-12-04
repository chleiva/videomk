"""Slice 5 of docs/AI_FLOW_REDESIGN.md (docs/UNDERSTOOD_LINES.md): the creator SEES what was understood (the review's `understood` lines) and what was delivered (the finished
video's `title` per delivery entry and `delivery_state`). Deterministic: NO model call anywhere here. The requests are the negation corpus and the readings are the recorded
answers of slice 3 (tests/fixtures/creative_brief/), replayed. Knobs: `creative_brief_on` (the lines) and `delivery_record_on` (the record); off: nothing changes."""
import json
import os

import pytest

from common import ai_knobs, brief_reading as br, creative_brief as cb, delivery, plans, understood as un

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "fixtures", "creative_brief")
CORPUS = json.load(open(os.path.join(FIX, "negation_corpus.json"), encoding="utf-8"))["rows"]
ANSWERS = json.load(open(os.path.join(FIX, "reading_recorded.json"), encoding="utf-8"))["answers"]
FLAGS = {"whiteboard": True, "cartoon": True, "presenters": True}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr,de,it,pt,nl,pl,fi")
    cb.use(True)
    yield
    cb.use(None)
    ai_knobs.set({})
    cb._model.clear()   # noqa: SLF001
    cb._alias.clear()   # noqa: SLF001


def L(prompt, options=None, loc="en", **kw):
    return un.lines(prompt, options or {}, loc, flags=kw.pop("flags", FLAGS), **kw)


def texts(prompt, options=None, loc="en", **kw):
    return [e["line"] for e in L(prompt, options, loc, **kw)]


def codes(prompt, options=None, **kw):
    return [e["code"] for e in L(prompt, options, **kw)]


# ================================================================================================ one line per field, in English and in Spanish
@pytest.mark.parametrize("prompt,code,en,es", [
    ("How tides work. No music please.", "music.off", "No music", "Sin música"),
    ("Cómo funcionan las mareas, sin subtítulos", "captions.off", "No captions", "Sin subtítulos"),
    ("Explain inflation on a plain white background", "background.still.light", "Plain light background", "Fondo liso claro"),
    ("explain taxes, plain background", "background.still", "Plain background", "Fondo liso"),
    ("Explain black holes on a dark background", "background.dark", "Dark background", "Fondo oscuro"),
    ("Explain photosynthesis. No whiteboard please.", "look.no_whiteboard", "No whiteboard", "Sin pizarra"),
    ("How a bill becomes law, as a whiteboard video", "look.whiteboard", "Whiteboard look", "Estilo pizarra"),
    ("5 tips for better sleep", "structure.list", "Made as a list of 5", "En formato de lista de 5"),
    ("The life of Marie Curie as a cartoon", "look.cartoon_in_style", "Cartoon is chosen from Style", "Dibujos animados se elige en Estilo"),
    ("How bees make honey. No narration.", "narration.unavailable", "A video without narration is not possible yet", "Un video sin narración aún no es posible"),
    ("How bees make honey, with a female voice", "voice.gender.female", "A woman's voice", "Voz de mujer"),   # slice 8: a voice in words is cast (was "chosen in Video settings")
    ("How bees make honey, with a British accent", "voice.accent", "British accent", "Acento británico"),
    ("How bees make honey. Speak slowly.", "pace.unavailable", "Changing the pace is not possible yet", "Cambiar el ritmo aún no es posible"),   # knob pace_on off
    ("How bees make honey, with a deep voice", "voice.timbre_unavailable", "Choosing a voice by how it sounds is not possible yet", "Elegir una voz por cómo suena aún no es posible"),
    ("How bees make honey, with upbeat music", "music_mood.upbeat", "Upbeat music", "Música alegre"),
    ("How bees make honey. No sound effects.", "sound_effects.fixed", "Sound effects cannot be turned off yet", "Los efectos de sonido aún no se pueden quitar"),
    ("Our company story. Use my text word for word.", "script.unavailable", "Word for word is not possible yet for typed text", "Palabra por palabra aún no es posible con texto escrito"),
    ("How tides work, for TikTok", "offer.platform.tiktok", "Make it for TikTok (9:16)?", "¿Hacerlo para TikTok (9:16)?"),
    ("A square video about how tides work", "offer.aspect.1:1", "Make it square (1:1)?", "¿Hacerlo cuadrado (1:1)?"),
])
def test_one_line_per_field_in_english_and_spanish(prompt, code, en, es):
    for loc, want in (("en", en), ("es", es)):
        got = L(prompt, None, loc, app_locale=loc)
        assert [(e["code"], e["line"]) for e in got] == [(code, want)], (loc, got)
        e = got[0]
        assert e["kind"] in un.KINDS and e["source"] == "words" and cb.norm(e["evidence"]).casefold() in cb.norm(prompt).casefold()


def test_the_language_the_words_ask_for_is_a_line_unless_it_is_the_apps_own():
    (e,) = L("Explica las mareas, con la narración en inglés", None, "es", app_locale="es")
    assert (e["code"], e["kind"], e["line"], e["evidence"]) == ("language.asked", "applied", "Idioma: inglés", "en inglés")
    (e,) = L("Explain how tides work, narrated in Spanish", None, "en", app_locale="en")
    assert (e["line"], e["evidence"]) == ("Language: Spanish", "in Spanish")
    assert L("Explain how tides work, narrated in English", None, "en", app_locale="en") == []             # the app's own language: nothing was understood in a non-default way
    assert L("A video about Spanish cuisine", None, "en", app_locale="en") == []                           # a language that is only the topic (the R394 rule decides, not this module)
    assert L("Explain tides, narrated in Klingon", None, "en", app_locale="en") == []


def test_every_text_exists_in_both_languages_short_and_without_a_full_stop():
    for code, t in un.TEXT.items():
        assert set(t) == {"en", "es", "ko", "ja"} and all(t.values()), code   # (ko/ja: common/lines_koja.py, tests/test_lines_koja.py)
        assert all(len(x) <= 60 and not x.endswith((".", "。")) for x in t.values()), code
    assert all(set(v) == {"en", "es", "ko", "ja"} for v in un.COLOURS.values()) and set(un.COLOURS) == set(cb.FIELDS["background_colour"])
    assert set(un._REASON_CODE.values()) <= set(un.TEXT)   # noqa: SLF001


# ================================================================================================ never a field without evidence, never an unsure reading, never a default
def test_nothing_is_said_for_a_plain_request_a_default_or_a_form_choice_nobody_contradicted():
    assert L("How tides work") == []
    assert L("How tides work, with music and with subtitles") == []                                        # music and captions are the default: asking for them is not a line
    assert codes("How tides work, with calm music and with subtitles") == ["music_mood.calm"]               # slice 8: a MOOD is not the default
    assert L("How tides work", {"music": "off", "captions": False, "theme": "paper", "language": "es"}) == []   # the summary row already shows the form's choices
    assert L("How tides work", {"platform": "tiktok", "aspect": "9:16"}) == []


@pytest.mark.parametrize("prompt", ["A world without music: how would we live", "A video about film music", "Films without subtitles: how to learn a language", "The history of the whiteboard",
                                    "No music in space: explain why sound needs air"])
def test_a_thing_that_is_only_the_topic_is_never_a_line(prompt):
    assert L(prompt) == [] and L(prompt, None, "es") == []


def test_a_reading_without_a_real_quote_or_without_confidence_is_never_a_line():
    prompt = "How tides work"
    invented = {"music": {"value": "music", "stance": "refuse", "source": "words", "evidence": "no music please", "confidence": "high"}}   # the quote is not in the request
    unsure = {"music": {"value": "music", "stance": "refuse", "source": "words", "evidence": "tides", "confidence": "low"}}
    for reading in (invented, unsure):
        assert un.from_brief(cb.resolve(prompt, {}, flags=FLAGS, reading=reading), "en", prompt=prompt) == []
    # a brief handed over with a field that lost its quote (it cannot come out of the resolver): still nothing
    hand = {"fields": {"music": {"value": "music", "stance": "refuse", "source": "words", "evidence": None, "confidence": "high", "status": "applied", "reason": None},
                       "captions": {"value": "captions", "stance": "refuse", "source": "words", "evidence": "x", "confidence": "high", "status": "ignored", "reason": "not_sure"}}}
    assert un.from_brief(hand, "en") == [] and un.from_brief(None) == [] and un.from_brief({"fields": "x"}) == []


def test_a_wish_that_fits_no_field_is_not_a_line_before_create():
    brief = cb.resolve("How tides work with a drum roll at the end", {}, flags=FLAGS, reading={"unmapped": [{"wish": "drum roll", "evidence": "a drum roll at the end"}]})
    assert brief["unmapped"] and un.from_brief(brief, "en") == []


# ================================================================================================ the form wins: one quiet line that says so
def test_when_the_words_and_the_form_disagree_the_forms_choice_is_the_line():
    got = L("Explain taxes, with subtitles please", {"captions": False})
    assert [(e["code"], e["kind"], e["source"], e["line"], e["evidence"]) for e in got] == [("captions.off.setting", "setting", "form", "No captions (your setting)", "with subtitles")]
    assert texts("Explain taxes, with subtitles please", {"captions": False}, "es") == ["Sin subtítulos (tu ajuste)"]
    assert texts("Explain taxes on a dark background", {"theme": "paper"}) == ["Light background (your setting)"]
    assert texts("Explain taxes, narrated in German", {"language": "fr"}, app_locale="en") == ["Language: French (your setting)"]
    assert texts("Explain taxes, narrated in German", {"language": "de"}, app_locale="en") == []            # the same thing twice is not a disagreement


# ================================================================================================ platform and shape in words: an offer, only when the tap changes the form
def test_a_platform_or_shape_in_words_is_an_offer_with_the_form_change_it_applies():
    (e,) = L("How tides work, for TikTok")
    assert e["kind"] == "offer" and e["apply"] == {"platform": "tiktok", "aspect": "9:16"} and e["action"] == "Use" and e["evidence"] == "for TikTok"
    assert L("How tides work, for TikTok", None, "es")[0]["action"] == "Usar"
    (e,) = L("A vertical video about how tides work")
    assert e["code"] == "offer.aspect.9:16" and e["apply"] == {"aspect": "9:16"} and e["line"] == "Make it vertical (9:16)?"
    (e,) = L("How tides work, a vertical video for Instagram Reels")                                       # both named: ONE offer, the platform (it carries the shape)
    assert e["apply"] == {"platform": "reels", "aspect": "9:16"}
    (e,) = L("How tides work, for TikTok", {"platform": "youtube"})                                        # the form names another platform: still an offer, never applied
    assert e["apply"]["platform"] == "tiktok"


def test_no_offer_when_the_tap_would_change_nothing_or_the_platform_is_not_one_we_have():
    assert L("How tides work, for TikTok", {"platform": "tiktok", "aspect": "9:16"}) == []
    assert L("A vertical video about how tides work", {"aspect": "9:16"}) == []
    assert L("A landscape video about how tides work") == []                                               # 16:9 is what the form says by default
    assert L("How tides work, for Facebook") == []                                                          # recorded by the brief, but no platform of ours: nothing to tap, so nothing is shown
    brief = cb.resolve("How tides work, for TikTok", {}, flags=FLAGS)
    assert brief["fields"]["platform"]["status"] == "not_available" and brief["fields"]["platform"]["reason"] == "platform_in_form"   # the resolver still does NOT apply it


# ================================================================================================ order and the cap of four
def test_at_most_four_lines_what_will_not_be_as_asked_first_kept_and_shown_in_a_fixed_order():
    prompt = "Explain photosynthesis. No music please, no captions, plain white background. Top 5 tips. As a cartoon. For TikTok."
    got = L(prompt)
    assert len(got) == un.MAX_LINES == 4
    assert [e["kind"] for e in got] == ["applied", "applied", "not_available", "offer"]                    # shown: what the video gets, then what is not possible, then the offer
    assert [e["code"] for e in got] == ["music.off", "captions.off", "look.cartoon_in_style", "offer.platform.tiktok"]   # kept: the two things that will NOT be as the words say, then the first applied ones
    assert codes("Explain photosynthesis. No music, no captions, plain white background, top 5 tips") == ["music.off", "captions.off", "background.still.light", "structure.list"]
    assert len({e["field"] for e in got}) == len(got) and L(prompt) == got                                 # one line per thing; the same request gives the same lines


def test_no_whiteboard_is_one_line_not_two():
    brief = cb.resolve("Explain photosynthesis. No whiteboard please.", {}, flags=FLAGS)
    assert {"look", "board_scenes"} <= set(brief["fields"]) and codes("Explain photosynthesis. No whiteboard please.") == ["look.no_whiteboard"]


def test_the_voice_line_follows_the_picker_and_a_whiteboard_wish_follows_the_stage():
    assert texts("How bees make honey, with a female voice", voice_picker=False) == ["A woman's voice"]   # slice 8: cast from the words, picker or not
    assert texts("How a bill becomes law, as a whiteboard video", flags={**FLAGS, "whiteboard": False}) == ["The whiteboard look is not available yet"]


# ================================================================================================ the corpus, with the keyword rules and with the recorded model readings
def _check(row, got):
    text = cb.norm(row["text"]).casefold()
    assert len(got) <= un.MAX_LINES
    assert len({e["code"] for e in got}) == len(got)
    for e in got:
        assert set(e) <= {"code", "field", "kind", "source", "line", "evidence", "action", "apply"} and e["kind"] in un.KINDS and e["source"] in ("words", "form")
        assert e["line"] and len(e["line"]) <= 60 and not e["line"].endswith(".")
        assert e.get("evidence") and cb.norm(e["evidence"]).casefold() in text, (row["id"], e)             # every line quotes the request
        assert ("apply" in e) == (e["kind"] == "offer") == ("action" in e)
    assert [un._KIND_ORDER[e["kind"]] for e in got] == sorted(un._KIND_ORDER[e["kind"]] for e in got)      # noqa: SLF001
    by_field = {e["field"]: e for e in got}
    for name in row["absent"]:                                                                              # a topic, or not mentioned: never a line about it
        bg = by_field.get("background", {}).get("code", "")
        if name == "background_motion":
            assert not any(m in bg.split(".") for m in ("still", "moving", "3d")), (row["id"], bg)
        elif name == "background_colour":
            assert not any(c in bg.split(".") for c in un.COLOURS), (row["id"], bg)
        else:
            assert name not in by_field, (row["id"], name, by_field[name])


@pytest.mark.parametrize("row", CORPUS, ids=[r["id"] for r in CORPUS])
def test_the_lines_of_every_corpus_request_keyword_reading(row):
    for loc in ("en", "es"):
        _check(row, L(row["text"], None, loc, app_locale=row["lang"]))


@pytest.mark.parametrize("row", CORPUS, ids=[r["id"] for r in CORPUS])
def test_the_lines_of_every_corpus_request_recorded_model_reading(row):
    raw = ANSWERS.get(row["id"])
    if raw is None:
        pytest.skip("no recorded answer")
    cb.use(True, model=True)
    br.bind(row["text"], br.Reading(fields=br.fields_of(raw, row["text"])["fields"], planner=br.planner_of(raw)))
    assert cb.reader_of(row["text"]) == "model"
    for loc in ("en", "es"):
        _check(row, L(row["text"], None, loc, app_locale=row["lang"]))


def test_the_corpus_refusals_become_lines_and_the_counts_are_on_file():
    """What the creator would read, over the whole corpus (keyword rules): every sure refusal of music or captions the corpus expects and the rules read is a line unless the cap cut it."""
    said = missed = cut = 0
    for row in CORPUS:
        got = {e["code"] for e in L(row["text"], None, "en", app_locale=row["lang"])}
        words = cb.read_words(row["text"])
        for name, code in (("music", "music.off"), ("captions", "captions.off")):
            if row["expect"].get(name, [None])[0] != "refuse":
                continue
            if not (cb.sure(words.get(name)) and words[name]["stance"] == "refuse"):
                missed += 1   # a known miss of the keyword rules (tests/test_creative_brief.py KNOWN_MISSES): nothing is claimed
                assert code not in got
            elif code in got:
                said += 1
            else:
                cut += 1
    assert said >= 100 and cut == 0 and missed <= 7, (said, missed, cut)


# ================================================================================================ the review endpoint
from tests.test_intake_safety import U, ev, tables   # noqa: E402,F401  (moto tables of the request check)

OKAY = lambda system, user: json.dumps({"block": None, "unsupported": None, "questions": []})   # noqa: E731  (the safety check's answer, stubbed: no model)
ASKED = "How tides work. No music please, no captions. For TikTok."


def _review(monkeypatch, knobs, prompt=ASKED, headers=None, **body):
    import video_brief
    orig = plans.config
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**orig(*a, **k), **knobs})
    event = ev(prompt, U, **body)
    event["headers"] = headers or {}
    r = video_brief.handler(event, None, ask=OKAY)
    return json.loads(r["body"])


def test_knob_off_the_review_answer_is_what_it_was(tables, monkeypatch):   # noqa: F811
    off = _review(monkeypatch, {})
    assert off["status"] == "ok" and "understood" not in off
    on = _review(monkeypatch, {cb.KNOB: True})
    assert {k: v for k, v in on.items() if k != "understood"} == off                                        # additive: one more key, nothing else moved


def test_knob_on_the_review_carries_the_lines_in_the_apps_language(tables, monkeypatch):   # noqa: F811
    body = _review(monkeypatch, {cb.KNOB: True})
    assert [(e["code"], e["line"], e["source"]) for e in body["understood"]] == [("music.off", "No music", "words"), ("captions.off", "No captions", "words"),
                                                                                 ("offer.platform.tiktok", "Make it for TikTok (9:16)?", "words")]
    es = _review(monkeypatch, {cb.KNOB: True}, headers={"X-Locale": "es"})
    assert [e["line"] for e in es["understood"]] == ["Sin música", "Sin subtítulos", "¿Hacerlo para TikTok (9:16)?"]
    assert "understood" not in _review(monkeypatch, {cb.KNOB: True}, prompt="How tides work")              # nothing understood in a non-default way: no key at all


def test_the_review_reads_the_form_it_was_sent(tables, monkeypatch):   # noqa: F811
    body = _review(monkeypatch, {cb.KNOB: True}, options={"platform": "tiktok", "aspect": "9:16", "captions": True, "music": "off"})
    assert [e["code"] for e in body["understood"]] == ["captions.off"]                                     # Music is already Off in the form, the platform is already TikTok: neither is a line
    body = _review(monkeypatch, {cb.KNOB: True}, prompt="Explain taxes, with subtitles please", options={"captions": False})
    assert [e["line"] for e in body["understood"]] == ["No captions (your setting)"]


def test_a_failure_while_wording_never_fails_the_review(tables, monkeypatch):   # noqa: F811
    monkeypatch.setattr(un, "lines", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    body = _review(monkeypatch, {cb.KNOB: True})
    assert body["status"] == "ok" and "understood" not in body


def test_questions_and_stops_carry_no_lines(tables, monkeypatch):   # noqa: F811
    import video_brief
    orig = plans.config
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**orig(*a, **k), cb.KNOB: True})
    q = {"block": None, "unsupported": None, "questions": [{"id": "audience", "text": "Who is it for?", "options": [{"id": "kids", "label": "Kids"}, {"id": "adults", "label": "Adults"}]}]}
    r = json.loads(video_brief.handler(ev(ASKED, U), None, ask=lambda s, u: json.dumps(q))["body"])
    if r["status"] == "questions":
        assert "understood" not in r
    r = json.loads(video_brief.handler(ev(ASKED, U), None, ask=lambda s, u: json.dumps({"block": None, "unsupported": {"kind": "other", "message": "m", "suggestion": "s"}, "questions": []}))["body"])
    assert "understood" not in r


# ================================================================================================ the finished video: titles and the state of "What we did with your request"
def _view(record, loc="en"):
    return delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(record)}, loc)


def test_made_as_asked_when_everything_was_applied():
    plan = {"music": None, "captions": False, "theme": "paper", "beats": [{"scene": {"type": "title"}}]}
    brief = cb.resolve("How tides work. No music, no captions, plain white background", {}, flags=FLAGS)
    rec = delivery.build(event={}, plan=plan, warnings=[], info={"grounding": {"checked": 1, "unchecked": 0}}, brief_entries=cb.delivery_entries(brief, plan))
    out = _view(rec)
    assert out["delivery_state"] == "as_asked" and {e["status"] for e in out["delivery"]} == {"applied"}
    # the video says the background exactly as Create said it: ONE row, "Plain light background" (the stored record keeps its two entries)
    assert [e["title"] for e in out["delivery"]] == ["No music", "No captions", "Plain light background"]
    assert [e["title"] for e in _view(rec, "es")["delivery"]] == ["Sin música", "Sin subtítulos", "Fondo liso claro"]
    assert out["delivery"][2]["field"] == "background" and out["delivery"][2]["line"] == "Made as you asked: plain light background." and [e["field"] for e in rec][2:4] == ["background_motion", "background_colour"]
    assert un.lines("How tides work. No music, no captions, plain white background", {}, "en", flags=FLAGS)[2]["line"] == out["delivery"][2]["title"]


def test_two_background_rows_stay_when_they_do_not_say_the_same_thing():
    plan = {"music": "x", "captions": True, "theme": "midnight", "media_items": [{"id": "a"}], "beats": [{"scene": {"type": "title"}}]}   # own media: the colour could not be shown
    brief = cb.resolve("My trip. Plain white background", {}, flags=FLAGS)
    rec = delivery.build(event={}, plan=plan, warnings=[], info={"grounding": {"checked": 1, "unchecked": 0}}, brief_entries=cb.delivery_entries(brief, plan))
    assert [e["field"] for e in _view(rec)["delivery"] if e["field"].startswith("background")] == ["background_motion", "background_colour"]
    only = delivery.build(event={}, plan={"theme": "paper", "beats": plan["beats"]}, warnings=[], info={"grounding": {"checked": 1, "unchecked": 0}},
                          brief_entries=cb.delivery_entries(cb.resolve("Tides, plain background", {}, flags=FLAGS), {"theme": "paper"}))
    assert [e["title"] for e in _view(only)["delivery"]] == ["Plain background"]


def test_the_structure_line_says_what_was_asked_in_plain_words():
    e = {"field": "structure", "status": "not_checked", "asked": "list of 5", "source": "words", "evidence": "top 5", "reason": "structure_noted"}
    assert delivery.line(e, "en") == "You asked for a list of 5; the writer was told."
    assert delivery.line(e, "es") == "Pediste una lista de 5; se lo dijimos al guionista."
    assert delivery.line({**e, "asked": "comparison"}, "en") == "You asked for a comparison; the writer was told."
    assert delivery.line({**e, "asked": "steps"}, "es") == "Pediste un video paso a paso; se lo dijimos al guionista."
    assert delivery.line({**e, "asked": "something else"}, "en") == "You asked for a structure; the writer was told."


def test_a_scene_type_inside_a_spanish_sentence_is_a_spanish_word():
    from engine import scenes
    for t in scenes.SCENE_TYPES:   # every scene type the engine has: never the engine's English name inside a Spanish sentence
        es = delivery.line({"field": f"elements.{t}", "status": "adapted", "asked": t, "reason": "scene_invalid"}, "es")
        assert t in delivery.SCENE_NAMES and delivery.SCENE_NAMES[t]["es"] in es and "_" not in es, t
    assert delivery.line({"field": "elements.chart", "status": "adapted", "asked": "chart", "reason": "scene_invalid"}, "es") == "Una escena de tipo gráfico no se pudo dibujar bien y se muestra como tarjeta de texto."
    assert delivery.line({"field": "elements.bar_race", "status": "adapted", "asked": "bar_race", "reason": "chart_simpler"}, "en").startswith("A bar race scene")
    assert delivery.line({"field": "elements.nueva", "status": "adapted", "asked": "nueva", "reason": "scene_invalid"}, "es").startswith("Una escena de tipo nueva")   # an unknown type is named as it is


def test_adapted_when_something_was_adapted_or_not_available_and_every_such_entry_has_a_title_and_a_reason_line():
    plan = {"music": {"id": "x"}, "captions": True, "beats": [{"scene": {"type": "title"}}] * 3, "look": {"applied": "real"}}
    brief = cb.resolve("The life of Marie Curie as a cartoon, top 5 moments, for TikTok", {}, flags=FLAGS)
    notes = [delivery.note("scene_replaced", "beat 1: scene replaced (chart: bad data)", scene=1, asked="chart"), delivery.note("length_extended", "length: script lengthened to reach the target")]   # (R498: typed where it is made)
    rec = delivery.build(event={}, plan=plan, warnings=notes, info={"grounding": {"checked": 3, "unchecked": 0}}, brief_entries=cb.delivery_entries(brief, plan))
    for loc, want in (("en", {"look": "Cartoon look", "platform": "For TikTok", "structure": "Made as a list of 5", "elements.chart": "Scenes", "length_s": "Length"}),
                      ("es", {"look": "Estilo dibujos animados", "platform": "Para TikTok", "structure": "En formato de lista de 5", "elements.chart": "Escenas", "length_s": "Duración"})):
        out = _view(rec, loc)
        assert out["delivery_state"] == "adapted"
        assert {e["field"]: e["title"] for e in out["delivery"]} == want
        assert all(e.get("line") for e in out["delivery"] if e["status"] != "applied")                      # the why, in the same language


def test_information_alone_does_not_open_the_section_and_no_record_is_no_state():
    rec = [{"field": "facts", "status": "not_checked", "reason": "fact_check_off"}, {"field": "structure", "status": "not_checked", "asked": "list of 5", "source": "words", "reason": "structure_noted"}]
    assert _view(rec)["delivery_state"] == "as_asked" and [e["title"] for e in _view(rec)["delivery"]] == ["Facts", "Made as a list of 5"]
    assert un.state([]) is None and un.state(None) is None
    assert delivery.view({"status": "COMPLETE"}, "en") == {} and delivery.view({"status": "COMPLETE", "delivery": "[]"}, "en") == {}   # an older video, or the knob off: nothing at all


@pytest.mark.parametrize("entry,en,es", [
    ({"field": "music", "status": "applied", "asked": "none", "delivered": "none", "source": "form"}, "No music", "Sin música"),
    ({"field": "captions", "status": "applied", "asked": "off", "delivered": "off", "source": "form"}, "No captions", "Sin subtítulos"),
    ({"field": "language", "status": "applied", "asked": "es", "delivered": "es", "source": "form"}, "Language: Spanish", "Idioma: español"),
    ({"field": "pictures", "status": "applied", "asked": "own media only", "delivered": "own media only", "source": "form"}, "Only your photos and videos", "Solo tus fotos y videos"),
    ({"field": "look", "status": "adapted", "asked": "whiteboard", "delivered": "real", "source": "words", "reason": "look_not_available"}, "Whiteboard look", "Estilo pizarra"),
    ({"field": "look", "status": "applied", "asked": "no whiteboard", "delivered": "real", "source": "words"}, "No whiteboard", "Sin pizarra"),
    ({"field": "board_scenes", "status": "applied", "asked": "no board scenes", "delivered": "none", "source": "words"}, "No board scenes", "Sin escenas de pizarra"),
    ({"field": "narration", "status": "not_available", "asked": "none", "source": "words", "reason": "no_narration_soon"}, "No narration", "Sin narración"),
    ({"field": "aspect", "status": "not_available", "asked": "9:16", "source": "words", "reason": "platform_in_form"}, "Vertical (9:16)", "Vertical (9:16)"),
    ({"field": "voice", "status": "adapted", "asked": "Lucia", "delivered": "Lupe", "source": "form", "reason": "voice_other_language"}, "Voice", "Voz"),
    ({"field": "pictures", "status": "adapted", "reason": "image_budget", "code": "gallery_trimmed"}, "Pictures", "Imágenes"),
    ({"field": "facts.unverified", "status": "not_checked", "reason": "claims_unverified", "n": 2}, "Facts", "Datos"),
    ({"field": "unmapped", "status": "not_available", "asked": "drum roll", "source": "words", "reason": "not_possible_yet"}, "Another wish", "Otro deseo"),
    ({"field": "brand", "status": "applied", "asked": "brand", "delivered": "colour and font", "source": "form"}, "Your brand", "Tu marca"),
    ({"field": "other", "status": "adapted", "reason": "other", "code": "other"}, "", ""),
])
def test_the_title_of_an_entry(entry, en, es):
    assert un.title(entry, "en") == en and un.title(entry, "es-MX") == es


def test_get_video_carries_the_titles_and_the_state_and_an_older_video_carries_neither():
    rec = [{"field": "music", "status": "applied", "asked": "no music", "delivered": "none", "source": "words", "evidence": "no music"}]
    out = _view(rec)
    assert out == {"delivery": [{**rec[0], "line": "Music: none.", "title": "No music"}], "delivery_state": "as_asked"}   # `line` is what it was (slice 1); `title` and the state are new keys
