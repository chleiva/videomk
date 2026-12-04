"""R493: the delivery-record defects the deploy verification of 4 Dec 2026 found (docs/DEPLOY_LOG_2026-12-04.md, QA videos 92998c4b "top 5 ... no charts" and 4ad2119e "Bee Co"):
(a) "no charts" listed twice (the checked element and an `unmapped` "not possible yet"); (b) "Say the number of each one" called not possible although the narration says every number;
(c) an untyped `other` entry with no line and no title; (d) the first-video policy's look shown as asked in the form; (e) "Language: en.". Recorded fixtures only, no model."""
import copy
import json
import os

import pytest

from common import creative_brief as cb, delivery, understood as un
from engine import art_direction, brief_problems as bp
from tests.test_first_video import IDEA, policy   # noqa: F401  (the fixture)
from tests.test_hardening import launcher   # noqa: F401  (the fixture `policy` needs)
from tests.test_plans import USER, plans_on   # noqa: F401  (the fixture `policy` needs)

HERE = os.path.dirname(os.path.abspath(__file__))
PROMPT_A = "A 30-second top 5 about how bees make honey. Say the number of each one. No music, no captions, no whiteboard and no charts please."


def _plan_a():
    with open(os.path.join(HERE, "fixtures", "first_gate_r492", "plan_92998c4b.json")) as f:
        return json.load(f)


# the record of 92998c4b as the plan step had it before the checks of slice 6 ran (the model reading kept both wishes in `unmapped`)
RECORD_A = [
    {"field": "music", "status": "applied", "asked": "no music", "source": "words", "delivered": "none", "evidence": "No music"},
    {"field": "captions", "status": "applied", "asked": "no captions", "source": "words", "delivered": "off", "evidence": "no captions"},
    {"field": "structure", "status": "not_checked", "asked": "list of 5", "source": "words", "evidence": "A 30-second top 5 about how bees make honey", "reason": "structure_noted"},
    {"field": "language", "status": "applied", "asked": "en", "source": "form", "delivered": "en"},
    {"field": "unmapped", "status": "not_available", "asked": "Say the number of each one", "source": "words", "evidence": "Say the number of each one", "reason": "not_possible_yet"},
    {"field": "unmapped", "status": "not_available", "asked": "no charts", "source": "words", "evidence": "no charts please", "reason": "not_possible_yet"},
]


def _settle(prompt, plan, record):
    rec = copy.deepcopy(record)
    return bp.merge(rec, bp.record_entries(prompt, plan, rec))


# ---------------------------------------------------------------------------------------------- (a) and (b): one entry per wish, the numbers are checked
def test_video_a_lists_each_wish_once_and_the_numbers_as_said():
    rec = _settle(PROMPT_A, _plan_a(), RECORD_A)
    fields = [e["field"] for e in rec]
    assert "unmapped" not in fields and fields.count("elements.chart") == 1
    chart = next(e for e in rec if e["field"] == "elements.chart")
    assert chart["status"] == "applied" and chart["reason"] == "element_refused_kept"
    num = next(e for e in rec if e["field"] == "numbering")
    assert num["status"] == "applied" and num["reason"] == "numbers_said" and num["delivered"] == "1, 2, 3, 4, 5" and num["evidence"] == "Say the number of each one"
    assert delivery.line(num, "en") == "Each item is said with its number, as you asked." and un.title(num, "en") == "Numbered items"
    assert delivery.line(num, "es") == "Cada elemento se dice con su número, como pediste." and un.title(num, "es") == "Elementos numerados"


def test_numbers_asked_and_not_said_is_adapted_not_impossible():
    plan = _plan_a()
    for b in plan["beats"]:
        b["narration"] = b["narration"].replace("Number five: ", "").replace("Number four: ", "").replace("Number three: ", "").replace("Number two: ", "").replace("And number one: ", "")
    rec = _settle(PROMPT_A, plan, RECORD_A)
    num = next(e for e in rec if e["field"] == "numbering")
    assert num["status"] == "adapted" and num["reason"] == "numbers_not_said" and "unmapped" not in [e["field"] for e in rec]


def test_an_unmapped_wish_that_no_check_answers_stays():
    rec = RECORD_A + [{"field": "unmapped", "status": "not_available", "asked": "a drum roll before number one", "source": "words", "evidence": "a drum roll before number one", "reason": "not_possible_yet"},
                      {"field": "unmapped", "status": "not_available", "asked": "a talking parrot", "source": "words", "evidence": "no charts please and a talking parrot", "reason": "not_possible_yet"}]
    out = _settle(PROMPT_A, _plan_a(), rec)
    assert [e["asked"] for e in out if e["field"] == "unmapped"] == ["a drum roll before number one", "a talking parrot"]   # a longer quote that also holds another wish is kept


@pytest.mark.parametrize("text,wish", [
    ("Say the number of each one.", "Say the number of each one"), ("Top 7 tips, number each one", "number each one"), ("di el número de cada uno", "di el número de cada uno"),
    ("Numéralos, por favor", "Numéralos"), ("a video about phone numbers", None), ("the number of bees is falling", None), ("Mention the numbers of victims", None),
    ("show a chart with the numbers of bees", None), ("cómo numerar las páginas", None), ("how to number each page in Word", None),
])
def test_the_numbering_wish_is_read_with_precision(text, wish):
    assert bp.numbering_wish(text) == wish


# ---------------------------------------------------------------------------------------------- (c): no entry reaches the API without a line and a title
def test_an_untyped_note_is_counted_in_the_log_and_never_shown():
    assert delivery.from_warnings(["something nobody typed yet"] * 3) == []
    stored = [{"field": "language", "status": "applied", "asked": "en", "source": "form", "delivered": "en"},
              {"field": "other", "status": "adapted", "reason": "other", "code": "other", "n": 3}]   # the row of 4ad2119e
    out = delivery.view({"status": "COMPLETE", "delivery": json.dumps(stored)}, "en")
    assert [e["field"] for e in out["delivery"]] == ["language"] and out["delivery_state"] == "as_asked"   # the unreadable entry no longer makes the video "adapted"
    assert delivery.view({"status": "COMPLETE", "delivery": json.dumps(stored[1:])}, "en") == {}


def _every_entry():
    """One entry of every kind the record can hold: each typed note, each reason, the request switches."""
    out = []
    for code, (field, status, reason, deliv) in delivery.CODES.items():
        if status is not None:
            out += delivery.from_warnings([delivery.note(code, f"x {code}", scene=0, asked="chart" if "{asked}" in field else None)])
    for reason in delivery.REASON_TEXT:
        if reason != "other":
            out.append({"field": "elements.chart" if reason.startswith(("element_", "chart_")) else "look", "status": "adapted", "asked": "chart", "delivered": "whiteboard", "reason": reason})
    ev = {"music": "off", "captions": False, "language": "fi", "own_media_only": True}
    out += delivery.from_request(ev, {"beats": [{}], "captions": False, "language": "fi"}, {"look": {"chosen": "whiteboard", "applied": "real", "by": "you", "reason": None}})
    out += delivery.from_request({}, {"beats": [{}]}, {"look": {"chosen": "whiteboard", "applied": "whiteboard", "by": "auto", "policy": "first_video"}})
    return out


@pytest.mark.parametrize("loc", ["en", "es"])
def test_no_entry_reaches_the_api_without_a_line_and_a_title(loc):
    entries = _every_entry()
    assert len(entries) > 60
    out = []
    for i in range(0, len(entries), 20):   # a row holds at most MAX_ENTRIES
        out += delivery.view({"status": "COMPLETE", "delivery": json.dumps(entries[i:i + 20])}, loc)["delivery"]
    assert len(out) == len(entries)   # every entry of every kind is readable, so none is dropped
    for e in out:
        assert e.get("line") and e.get("title"), e
        assert "{" not in e["line"], e


# ---------------------------------------------------------------------------------------------- (d): the first-video policy's look is the product's choice
def test_the_policy_marks_the_look_it_chose(policy):
    o: dict = {}
    assert policy is not None
    from common import first_video as fv
    d = fv.decide(USER, "v1", IDEA, o, query=lambda u: [])
    assert d["kind"] == "first" and o["style"] == "whiteboard" and o["fv_look"] == "whiteboard"
    o2 = {"style": "whiteboard"}   # the older form field set by a person: no mark, still the person's choice
    fv.decide(USER, "v2", IDEA, o2, query=lambda u: [])
    assert "fv_look" not in o2


def test_the_policy_look_is_chosen_for_the_creator_and_said_as_delivered(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    opts = {"style": "whiteboard", "fv_look": "whiteboard"}
    a = art_direction.asked(IDEA, opts)
    assert a["by"] == "auto" and a["policy"] == "first_video"
    d = art_direction.decide(IDEA, options=opts, skill_ids=["explainer-education"], minutes=0.5)
    s = d.summary()
    assert (s["applied"], s["by"], s["policy"], s["chosen"]) == ("whiteboard", "auto", "first_video", "whiteboard") and s["why"].startswith("Your first video")
    assert art_direction.asked(IDEA, {"style": "whiteboard"})["by"] == "you"                                  # the person's own choice is still theirs
    assert art_direction.asked(IDEA, {"look": "whiteboard", "fv_look": "whiteboard"})["by"] == "you"           # an explicit look always is
    assert "look" not in cb._form_fields(opts) and cb._form_fields({"style": "whiteboard"})["look"]["source"] == "form"   # noqa: SLF001
    rec = delivery.from_request({}, {"beats": [{}]}, {"look": s})
    look = next(e for e in rec if e["field"] == "look")
    assert look == {"field": "look", "status": "applied", "delivered": "whiteboard", "source": "product", "reason": "look_first_video"}
    assert delivery.line(look, "en") == "We chose the whiteboard look for your first video." and delivery.line(look, "es") == "Elegimos el estilo pizarra para tu primer video."
    assert un.title(look, "en") == "Look" and un.title(look, "es") == "Estilo"


def test_the_plan_step_passes_the_mark_to_the_director():
    import inspect
    from engine.handlers import plan_handler
    assert '"auto_hold", "fv_look")' in inspect.getsource(plan_handler)


# ---------------------------------------------------------------------------------------------- (e): the language line names the language in the creator's language
@pytest.mark.parametrize("code,loc,text", [("en", "en", "The video is narrated in English."), ("en", "es", "El video está narrado en inglés."),
                                           ("fi", "en", "The video is narrated in Finnish."), ("es", "es-MX", "El video está narrado en español.")])
def test_the_language_line_is_a_sentence_with_the_name(code, loc, text):
    e = {"field": "language", "status": "applied", "asked": code, "source": "form", "delivered": code}
    assert delivery.line(e, loc) == text


# ---------------------------------------------------------------------------------------------- (f): a web page's title and site name
def test_a_wikipedia_page_is_titled_by_its_article_and_named_by_its_site():
    from common import web_extract as WX
    from tests.test_web_address_r475 import read
    r = read("wikipedia_article", "https://en.wikipedia.org/wiki/Honey")
    assert r["title"] == "Honey" and r["site"] == "Wikipedia"   # was "Wikipedia" and "Wikimedia Foundation, Inc."
    assert "sweet and viscous substance" in r["text"] and "Create account" not in r["text"]
    with open(os.path.join(HERE, "fixtures", "web", "wikipedia_article.html"), encoding="utf-8") as f:
        es = f.read().replace("Honey - Wikipedia", "Miel - Wikipedia, la enciclopedia libre")
    got = WX.extract(es, "https://es.wikipedia.org/wiki/Miel")
    assert got["title"] == "Miel" and got["site"] == "Wikipedia"


@pytest.mark.parametrize("title,host,want", [
    ("Honey - Wikipedia", "en.wikipedia.org", "Honey"), ("Bees in trouble | The Harbour Courier", "harbourcourier.example.org", "Bees in trouble"),
    ("Example of a garden - Foo", "example.com", "Example of a garden"), ("Kew - How bees make honey", "kew.org", "How bees make honey"), ("A - B", "x.org", "A - B"),
])
def test_the_site_part_of_a_title_goes_whatever_its_length(title, host, want):
    from common import web_extract as WX
    assert WX._strip_site(title, "", host) == want   # noqa: SLF001


# ---------------------------------------------------------------------------------------------- (g): a narration language without a voice picker is said, not only left out
def test_capabilities_say_why_finnish_has_no_voice_picker():
    from common import lang_names, music_choice
    from engine import voices
    v = music_choice.capabilities("en", {})["voice"]
    assert "fi" not in v["by_language"] and v["no_picker"] == {"fi": {"reason": "single_voice"}} and v["min_voices"] == 2   # intended: one voice (Suvi) is nothing to choose
    assert set(v["by_language"]) | set(v["no_picker"]) == set(lang_names.READY) == set(voices.READY)                       # every narration language is in exactly one of the two
    assert not set(v["by_language"]) & set(v["no_picker"])
    assert all(len(vs) >= v["min_voices"] for vs in v["by_language"].values())                                            # the older apps' rule (2 or more) reads the same lists
    assert v["chosen_for_you"] is True and v["options"] == []                                                              # the oldest apps keep "chosen for you"
    off = music_choice.capabilities("en", {"sound_picker_on": False})["voice"]
    assert "no_picker" not in off and "by_language" not in off
