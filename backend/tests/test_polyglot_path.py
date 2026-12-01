"""The whole path of a multilingual conversation through the director with fixture plans (no real model, no network): the request's intent is extracted, the cast takes its
languages, the writer is told them, and the plan that comes out has a voice of the right language per speaker, every line in its speaker's language, voice language equal to line
language, a translation row, and a length in seconds. A plan of today (switch off, or one language) comes out the same."""
import json
import re

import pytest

from engine import length, plan_langs, polyglot as pg, research, voices
from engine.v3 import director as v3
from engine.v3.stages import Reply
from tests import polyglot_fixtures as fx
from tests.v3_fake import TRACKS, fixture

NINE = "en,es,fr,de,it,pt,nl,pl,fi"
LANGUAGE_IDS = {"English": "en", "Italian": "it", "Spanish": "es", "French": "fr", "German": "de"}
PROPS = {"presenter": lambda t: {"heading": t[:48]}, "title": lambda t: {"title": t[:48]}}


@pytest.fixture(autouse=True)
def stage(monkeypatch):
    monkeypatch.setenv("VIDEO_LANGUAGES", NINE)
    monkeypatch.setenv("PRESENTERS", "1")
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.setenv("VECTOR_SCENES", "0")
    monkeypatch.delenv("BG_ANIMATED", raising=False)
    monkeypatch.delenv("BG_LOOPS", raising=False)
    monkeypatch.setattr(research, "gather_notes", lambda *a, **k: ("Sea water is salty because rivers carry salts from rocks.", []))
    from engine.whiteboard import library as wb_library
    monkeypatch.setattr(wb_library, "search", lambda name, k=1: [])


class Chat:
    """The model (Engine v3's `chat` seam, recorded answers): the script model returns the fixture dialogue as a beat sheet (speaker and translation per beat) and its scene props, the small calls
    are answered by `extra` (None: nothing to say, a plain reply), the translator of lines the length fit cut says "<line> (translated)". `seen` keeps every request."""

    def __init__(self, rows, cast, translation_index=2, lang_of=None, extra=None, language="en", board_fixture=None):
        self.rows, self.cast, self.translation_index, self.lang_of, self.extra, self.language, self.board_fixture = rows, cast, translation_index, lang_of, extra, language, board_fixture
        self.seen, self.sheet = [], []

    def text(self, kind):
        return [c["system"] + c["messages"][0]["content"] for c in self.seen if c["kind"] == kind]

    def __call__(self, system, messages, *, schema=None, model=None, effort="medium", thinking=None, max_tokens=4000):
        user = messages[0]["content"]
        kind = self.kind(system, thinking)
        self.seen.append({"kind": kind, "system": system, "messages": messages, "schema": schema})
        out = self.answer(kind, system, user, schema)
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        return Reply(text, {"model": model, "cost_usd": 0.0, "tokens_in": 1000, "tokens_out": 500, "cache_read_tokens": 0, "cache_write_tokens": 0, "stop_reason": "end_turn"})

    @staticmethod
    def kind(system, thinking):
        if "Three small decisions" in system:
            return "s0"
        if "background music" in system:
            return "music"
        if system.startswith("You fill in the PROPS"):
            return "s2"
        if system.startswith("You draw the boards"):
            return "board"
        return "small" if thinking == "off" else "s1"

    def types(self, schema):
        return schema["properties"]["beats"]["items"]["properties"]["scene_type"]["enum"]

    def answer(self, kind, system, user, schema):
        if kind == "s0":
            return {"language": self.language, "variant": "", "skills": ["explainer-education"], "visual": False}
        if kind == "music":
            return {"track": TRACKS[0]["id"]}
        if kind == "board":
            return self.board_fixture["s2"][0]
        if kind == "small":
            if self.extra:
                r = self.extra(system, user)
                if r is not None:
                    return r
            if system.startswith("You translate lines"):   # lines the length fit cut lose their translation: a fake translator says "<line> (translated)"
                rows = [l.split(". ", 1)[1].split("] ", 1)[1] for l in user.split("\n")]
                return {str(k + 1): f"{r.split('.')[0]} (translated)." for k, r in enumerate(rows)}
            return "en"
        if self.board_fixture:
            return self.board_fixture["s1"][0]
        if kind == "s2":
            return {"beats": [{"n": i + 1, "scene_type": b["scene_type"], "props": PROPS.get(b["scene_type"], PROPS["title"])(b["narration"].split(".")[0].split("!")[0])} for i, b in enumerate(self.sheet)]}
        ids = {}
        if self.lang_of:   # the writer reads who speaks which language from the paragraph it was shown and gives each fixture line to that character
            ids = {LANGUAGE_IDS[m.group(2)]: m.group(1) for m in re.finditer(r'\* "(\w+)" \([^)]*\) speaks ONLY (\w+)', user)}
        scene_type = self.types(schema)[0]
        self.sheet = []
        for row in self.rows:
            b = {"narration": row[1], "scene_type": scene_type, "intent": row[1].split(".")[0].split("!")[0][:40]}
            if schema["properties"]["beats"]["items"]["properties"].get("speaker"):
                b["speaker"] = ids.get(self.lang_of[row[0]], row[0]) if self.lang_of else row[0]
            if len(row) > self.translation_index and self.translation_index is not None and "translation" in schema["properties"]["beats"]["items"]["properties"]:
                b["translation"] = row[self.translation_index]
            self.sheet.append(b)
        return {"legit": True, "sources_used": [], "title": "T", "description": "d", "mood": "bright", "theme": "sunrise", "voices": [{"id": c} for c in self.cast], "beats": self.sheet}


CARTOON = {"look": "cartoon"}   # R323: the cartoon style is selected in the form; the words of the request never make a cartoon video


def run(prompt, rows, cast, *, minutes=1.0, options=None, small_ask=None, translation_index=2, language="en", lang_of=None, board_fixture=None):
    chat = Chat(rows, cast, translation_index, lang_of, small_ask, language, board_fixture)
    out = v3.direct(prompt, minutes=minutes, language=language, options=options, music_tracks=TRACKS, chat=chat, ask_small=lambda s, u, n=120: "", ask_big=lambda s, u, **k: "{}")
    assert out["legit"], out
    return out, chat


def lang_of_voice(plan, sid):
    return voices.language_of(plan["voices"][sid])


def check_plan(plan, speakers):
    assert plan["polyglot"]["speakers"] == speakers and plan["language"] in ("en", "es")
    for sid, lang in speakers.items():
        assert lang_of_voice(plan, sid) == lang                                   # a voice of the speaker's language
    assert len({plan["voices"][s] for s in speakers}) == len(speakers)           # nobody shares a voice
    for b in plan["beats"]:
        if b.get("silent"):
            continue
        assert voices.language_of(plan["voices"][b["speaker"]]) == plan_langs.beat_lang(plan, b) == speakers[b["speaker"]]
        assert plan_langs.heuristic_lang(b["narration"]) in (None, speakers[b["speaker"]])   # every line in its speaker's language
    assert plan["polyglot"]["audit"] == {"ok": True, "problems": []}


def test_the_sea_request_three_characters_three_languages(monkeypatch):
    monkeypatch.setenv("POLYGLOT", "1")
    out, big = run(fx.SEA_REQUEST, fx.SEA, ["fox", "bear", "owl"], options=CARTOON)
    plan = out["plan"]
    assert out["research"]["polyglot"]["speakers"] == fx.SEA_LANGS and out["research"]["polyglot"]["audit_ok"] is True
    check_plan(plan, fx.SEA_LANGS)
    told = big.text("s1")[0]
    assert "MULTILINGUAL CONVERSATION" in told and "speaks ONLY French" in told and "speaks ONLY German" in told and "speaks ONLY Italian" in told
    assert plan["beats"][0]["translation"].startswith("Hello friends")
    assert plan_langs.shows_translation(plan) and all(plan_langs.translation_for(plan, b) for b in plan["beats"])
    extras = plan_langs.scene_extras(plan, plan["beats"][1])
    assert extras["lang"] == "de" and extras["translation"].startswith("That is a great question")
    secs = length.estimate_total(plan)
    assert 45 <= secs <= 90, secs
    assert plan["language"] == "en" and plan["title"]


def test_the_owner_s_request_five_languages_become_three_with_a_note(monkeypatch):
    monkeypatch.setenv("POLYGLOT", "1")
    asked = []

    def extra(system, user):
        if system.startswith("You read a request for a children's cartoon video"):
            asked.append(user)
            return json.dumps({"polyglot": True, "speakers": [], "mode": "conversation", "learning": False})
        return None
    rows = [(r[0], r[1], r[3]) for r in fx.FRIENDS]   # translations into Spanish: this plan's main language is Spanish
    out, big = run(fx.OWNER_REQUEST, rows, ["fox", "owl", "bear"], minutes=1.0, small_ask=extra, language="es", lang_of=fx.FRIENDS_LANGS, options={"look": "cartoon"})   # R319: Cartoon is chosen in the form
    plan = out["plan"]
    assert len(asked) == 1                                                     # one small call, because the words alone did not settle it
    rec = plan["polyglot"]
    assert len(rec["speakers"]) == 3 and set(rec["speakers"].values()) == {"en", "it", "es"}
    assert rec["notes"] and any("French" in n or "francés" in n or "Alemán" in n or "alemán" in n or "German" in n for n in rec["notes"])
    assert plan["language"] == "es"
    speakers = rec["speakers"]
    for sid, lang in speakers.items():
        assert lang_of_voice(plan, sid) == lang
    assert rec["audit"]["ok"] is True
    assert sorted(speakers.values()) == ["en", "es", "it"]   # the app chose the characters (the request named none) and gave each a language
    check_plan(plan, speakers)
    assert 40 <= length.estimate_total(plan) <= 90


def test_several_languages_without_a_cartoon_wish_are_not_a_cartoon_video(monkeypatch):
    """R319: the same multilingual request with no look chosen and no cartoon word is a normal video: no polyglot call (its prompt speaks of characters), no cast, no cartoon scene."""
    monkeypatch.setenv("POLYGLOT", "1")
    asked = []

    def extra(system, user):
        if system.startswith("You read a request for a children's cartoon video"):
            asked.append(user)
            return json.dumps({"polyglot": True, "speakers": [], "mode": "conversation", "learning": False})
        return None
    rows = [("narrator", r[3]) for r in fx.FRIENDS]
    out, big = run(fx.OWNER_REQUEST, rows, ["narrator"], minutes=1.0, small_ask=extra, language="es")
    plan = out["plan"]
    assert asked == [] and not any("children's cartoon video" in c["system"] for c in big.seen)   # the polyglot extract step is not called
    assert plan["look"]["recipe"] in ("footage", "whiteboard") and not plan["look"].get("cast") and plan["look"]["applied"] in ("real", "whiteboard")
    assert "polyglot" not in plan and "polyglot" not in out["research"] and "MULTILINGUAL" not in big.text("s1")[0]
    assert not {b["scene"]["type"] for b in plan["beats"]} & {"presenter", "vector_scene"}


def test_characters_and_languages_named_in_words_do_not_make_a_cartoon_video(monkeypatch):
    """R323: "a French fox, a German bear and an Italian owl explain ..." with the cartoon style NOT selected is a normal video: no cartoon, no cast, no polyglot step, no character scene."""
    monkeypatch.setenv("POLYGLOT", "1")
    asked = []

    def extra(system, user):
        if system.startswith("You read a request for a children's cartoon video"):
            asked.append(user)
            return json.dumps({"polyglot": True, "speakers": [], "mode": "conversation", "learning": False})
        return None
    for options in (None, {}, {"style": "auto"}, {"look": "auto"}):
        out, big = run(fx.SEA_REQUEST, [("narrator", r[2]) for r in fx.SEA], ["narrator"], small_ask=extra, options=options)
        plan = out["plan"]
        assert asked == [] and not any("children's cartoon video" in c["system"] for c in big.seen)
        assert plan["look"]["applied"] in ("real", "whiteboard") and plan["look"]["by"] == "auto" and not plan["look"].get("cast")
        assert "polyglot" not in plan and "polyglot" not in out["research"] and "MULTILINGUAL" not in big.text("s1")[0]
        assert not {b["scene"]["type"] for b in plan["beats"]} & {"presenter", "vector_scene"}


def test_the_form_wins_over_the_words(monkeypatch):
    monkeypatch.setenv("POLYGLOT", "1")
    opts = {"cast": ["fox", "bear", "owl"], "cast_languages": {"fox": "fr", "bear": "de", "owl": "it"}, "look": "cartoon"}
    out, _ = run("why the sea is salty", fx.SEA, ["fox", "bear", "owl"], options=opts)
    assert out["research"]["polyglot"]["by"] == "form"
    check_plan(out["plan"], fx.SEA_LANGS)


def test_a_wrong_language_line_is_rewritten_once_and_voices_stay_right(monkeypatch):
    monkeypatch.setenv("POLYGLOT", "1")
    rows = [list(r) for r in fx.SEA]
    rows[1][1] = "C'est une très belle question ! La mer n'a pas toujours été salée, et son histoire est très ancienne."   # the bear speaks French (a line of its own: an exact repeat of the fox's would be dropped as a repeat, R220)
    good = "Das ist eine gute Frage! Das Meer ist nicht immer salzig gewesen, und die Geschichte ist sehr alt."

    def extra(system, user):
        if "WRONG LINE" in user:
            return json.dumps({"1": good})
        return None
    out, _ = run(fx.SEA_REQUEST, rows, ["fox", "bear", "owl"], small_ask=extra, options=CARTOON)
    assert out["plan"]["beats"][1]["narration"] == good
    check_plan(out["plan"], fx.SEA_LANGS)


def test_with_the_switch_off_the_same_request_is_a_plan_of_today(monkeypatch):
    monkeypatch.delenv("POLYGLOT", raising=False)
    out, big = run(fx.SEA_REQUEST, fx.SEA, ["fox", "bear", "owl"])
    assert "polyglot" not in out["plan"] and "polyglot" not in out["research"] and "MULTILINGUAL" not in big.text("s1")[0]
    assert plan_langs.scene_extras(out["plan"], out["plan"]["beats"][0]) == {}


def test_one_language_request_is_untouched_even_with_the_switch_on(monkeypatch):
    monkeypatch.setenv("POLYGLOT", "1")
    out, big = run("why the sea is salty", [("narrator",) + r[1:2] for r in fx.SEA[:4]], ["narrator"])
    assert "polyglot" not in out["plan"] and "MULTILINGUAL" not in big.text("s1")[0]


def test_a_whiteboard_request_stays_a_board_and_says_why(monkeypatch):
    monkeypatch.setenv("POLYGLOT", "1")
    out, big = run(fx.SEA_REQUEST, fx.SEA, ["fox", "bear", "owl"], options={"look": "whiteboard"}, board_fixture=fixture("whiteboard_1min"))
    assert "polyglot" not in out["plan"] and "MULTILINGUAL" not in big.text("s1")[0]
    assert out["plan"]["look"]["recipe"] == "whiteboard"
    # R319: the polyglot step is the cartoon conversation's and is not called for a look that is not cartoon (so the director no longer gives the "polyglot:" warning here);
    # the reason for a chosen whiteboard is still `shape_options`' note (test_polyglot.py: needs_cartoon)
    assert not any("children's cartoon video" in c["system"] for c in big.seen) and "polyglot" not in out["research"]
    assert pg.shape_options({"look": "whiteboard"}, pg.extract(fx.SEA_REQUEST, {}, main="en"), fx.SEA_REQUEST, skill_ids=[], language="en", minutes=1.0)[1] == {"code": "needs_cartoon"}


def test_the_timeline_carries_the_translation_and_a_plan_of_today_gets_none(monkeypatch):
    from engine.timeline import build_timeline, _scene_fingerprint
    from engine.renderer import Renderer
    monkeypatch.setenv("POLYGLOT", "1")
    out, _ = run(fx.SEA_REQUEST, fx.SEA, ["fox", "bear", "owl"], options=CARTOON)
    plan = out["plan"]
    tl = build_timeline(plan, [{"duration": 4.0} for _ in plan["beats"]], video_id="v")
    spoken = [sc for sc in tl["scenes"] if sc["id"] != "endcard"]
    assert all(sc.get("translation") and sc.get("lang") in ("fr", "de", "it") for sc in spoken)
    assert _scene_fingerprint(spoken[0])["translation"] == spoken[0]["translation"]
    plain = json.loads(json.dumps(plan))
    plain.pop("polyglot")
    tl2 = build_timeline(plain, [{"duration": 4.0} for _ in plain["beats"]], video_id="v")
    assert all("translation" not in sc and "lang" not in sc for sc in tl2["scenes"]) and "translation" not in _scene_fingerprint(tl2["scenes"][0])
    r = Renderer(tl, draft=True)   # a frame with the translation row draws (and with captions off it still does)
    img = r._draw_spec(spoken[0], 1.0)
    assert img.size[0] > 0
    tl["captions"] = False
    assert Renderer(tl, draft=True)._draw_spec(spoken[0], 1.0).size[0] > 0
