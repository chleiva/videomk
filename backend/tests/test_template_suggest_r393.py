"""R393: suggest_template (docs/TEMPLATES_R387.md section g): rules A1-A4, A5 and T1 (lexical EN+ES) as table-driven vectors. Pure, deterministic, no model, no face detection. The apps can port these vectors."""
import inspect

import pytest

from common import template_suggest as S, templates

CAT = templates.bundled()
ALL = [t["id"] for t in CAT["templates"]]
V = lambda d, sp: {"duration_s": d, "has_speech": sp}   # noqa: E731


# (attachments, prompt, kwargs, expected template or None, expected rule)
VECTORS = [
    ({"decks": 1}, "", {}, "slides", "A1"),
    ({"decks": 1, "photos": 2}, "", {}, None, None),                                   # a deck with anything else: nothing
    ({"decks": 2}, "", {}, None, None),
    ({"videos": [V(45, True)]}, "", {}, "lightboard", "A2"),
    ({"videos": [V(14, True)]}, "", {}, None, None),                                   # under 15 s
    ({"videos": [V(601, True)]}, "", {}, None, None),                                  # over 10 min
    ({"videos": [V(45, None)]}, "", {}, None, None),                                   # not analysed yet: conservative
    ({"videos": [V(45, False)]}, "", {}, None, None),                                  # no speech
    ({"photos": 9}, "", {}, "family_trip", "A3"),
    ({"photos": 5, "videos": [V(10, False), V(8, False), V(7, False)]}, "", {}, "family_trip", "A3"),
    ({"photos": 6, "videos": [V(20, True), V(20, True), V(20, True)]}, "", {}, None, None),   # more than 2 videos with speech
    ({"photos": 4, "videos": [V(10, False)] * 4}, "", {}, None, None),                 # fewer than 5 photos
    ({"photos": 501}, "", {}, None, None),
    ({"photos": 3}, "", {}, None, None),                                               # A4: too few
    ({}, "", {}, None, None),                                                          # A5
    ({}, "make tips", {}, None, None),                                                 # under 4 words
    ({}, "top 5 tips and tricks to sleep better every night", {}, "quick_tips", "T1"),
    ({}, "consejos y trucos: cosas para ahorrar dinero cada mes", {}, "quick_tips", "T1"),
    ({}, "Our family trip to Italy, memories of the holiday", {}, "family_trip", "T1"),
    ({}, "viaje en familia: recuerdos de las vacaciones", {}, "family_trip", "T1"),
    ({}, "I want a talking head on black with neon drawings", {}, "lightboard", "T1"),
    ({}, "explícame cómo funciona la fotosíntesis en una pizarra", {}, "explainer", "T1"),
    ({}, "turn my powerpoint presentation slides into a video", {}, "slides", "T1"),
    ({}, "a new day, a good start, we add more", {}, None, None),                       # "ad" must not match "add"
    ({}, "hello there this is something completely unrelated", {}, None, None),
    ({}, "family trip holiday with tips tricks habits", {}, None, None),                    # a tie: no suggestion
    ({"photos": 3}, "top 5 tips and tricks to sleep better every night", {}, "quick_tips", "T1"),   # A4 then words, for a template the attachments can fill
    ({"photos": 3}, "turn my powerpoint presentation slides into a video", {}, None, None),    # slides needs a deck: not offered
    ({"decks": 1}, "top 5 tips and tricks to sleep better", {}, "slides", "A1"),           # attachments beat words
    ({}, "top 5 tips and tricks to sleep better every night", {"chosen": "slides"}, None, None),
    ({}, "top 5 tips and tricks to sleep better every night", {"touched": True}, None, None),
    ({}, "top 5 tips and tricks to sleep better every night", {"uploading": True}, None, None),
    ({}, "top 5 tips and tricks to sleep better every night", {"dismissed": ["quick_tips"]}, None, None),
    ({}, "top 5 tips and tricks to sleep better every night", {"available": ["slides"]}, None, None),   # not listed on this stage (gated)
    ({"decks": 1}, "", {"available": ["family_trip"]}, None, None),
]


@pytest.mark.parametrize("att,prompt,kw,tpl,rule", VECTORS)
def test_vectors(att, prompt, kw, tpl, rule):
    got = S.suggest_template(att, prompt, catalog=CAT, **kw)
    assert (got or {}).get("template") == tpl and (got or {}).get("rule") == rule
    if got:
        assert got["line"]["en"] and got["line"]["es"] and got["line"]["en"] != got["line"]["es"]


def test_deterministic_and_pure():
    a = ({"photos": 9}, "x")
    assert S.suggest_template(*a, catalog=CAT) == S.suggest_template(*a, catalog=CAT)
    src = inspect.getsource(S).lower()
    for banned in ("face", "boto3", "requests", "urllib", "bedrock"):
        assert banned not in src.replace("no face detection", "").replace("and no face", ""), banned


def test_speech_of_threshold():
    assert S.speech_of(None, None) is None and S.speech_of(20, None) is True and S.speech_of(19, 0.39) is False and S.speech_of(0, 0.4) is True
