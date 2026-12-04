"""Deploy round 4 (docs/DEPLOY_LOG_2026-12-04c.md, QA video V2 ac962ba1 "no voiceover, just music and text, upbeat"): the delivery record of a video without narration
said "Music: music." and "The video is narrated in English.", and the Spanish lines put English switch words in Spanish sentences ("Música: none.", "Subtítulos: off.",
"Narración: none."). Recorded record of V2 (as stored on QA, lines and titles removed) plus every entry the record can hold. No model, USD 0."""
import json
import re

import pytest

from common import delivery
from tests.test_delivery_defects_r493 import _every_entry

# the stored record of QA video V2 (ac962ba1-a531-5ef7-8086-e7d1083e3ce8), without the API's line and title
V2_RECORD = [
    {"field": "music", "status": "applied", "asked": "music", "source": "words", "delivered": "music", "evidence": "Just music and text"},
    {"field": "narration", "status": "applied", "asked": "none", "source": "words", "delivered": "none", "evidence": "no voiceover"},
    {"field": "music_mood", "status": "applied", "asked": "upbeat", "source": "words", "delivered": "Bright plucks, morning", "evidence": "Upbeat music"},
    {"field": "language", "status": "applied", "asked": "en", "source": "form", "delivered": "en"},
]


def _view(rec, loc):
    return delivery.view({"status": "COMPLETE", "delivery": json.dumps(rec)}, loc)


def test_the_recorded_no_narration_video_reads_naturally_in_english_and_spanish():
    en = _view(V2_RECORD, "en")
    assert [(e["title"], e["line"]) for e in en["delivery"]] == [
        ("No narration", "Narration: none."),
        ("Upbeat music", "Upbeat music: “Bright plucks, morning”."),
        ("Language: English", "The captions and the words on screen are in English."),
    ] and en["delivery_state"] == "as_asked"
    es = _view(V2_RECORD, "es")
    assert [(e["title"], e["line"]) for e in es["delivery"]] == [
        ("Sin narración", "Narración: ninguna."),
        ("Música alegre", "Música alegre: “Bright plucks, morning”."),
        ("Idioma: inglés", "Los subtítulos y los textos en pantalla están en inglés."),
    ]


def test_music_on_without_a_named_mood_has_its_own_sentence():
    rec = [V2_RECORD[0], V2_RECORD[3]]
    assert [e["line"] for e in _view(rec, "en")["delivery"]] == ["The video has background music.", "The video is narrated in English."]
    assert [e["line"] for e in _view(rec, "es")["delivery"]] == ["El video tiene música de fondo.", "El video está narrado en inglés."]


def test_a_new_voiceless_record_marks_its_language_entry():
    ev = {"language": "es"}
    narrated = [e for e in delivery.from_request(ev, {"beats": [{}], "language": "es"}) if e["field"] == "language"]
    voiceless = [e for e in delivery.from_request(ev, {"beats": [{}], "language": "es", "narration": "none"}) if e["field"] == "language"]
    assert "voiceless" not in narrated[-1] and voiceless[-1] == {"field": "language", "status": "applied", "asked": "es", "delivered": "es", "source": "form", "voiceless": True}
    assert delivery.line(narrated[-1], "en") == "The video is narrated in Spanish."
    assert delivery.line(voiceless[-1], "en") == "The captions and the words on screen are in Spanish."
    assert delivery.line(voiceless[-1], "es") == "Los subtítulos y los textos en pantalla están en español."


@pytest.mark.parametrize("loc", ["en", "es"])
def test_no_line_repeats_its_field_or_mixes_languages(loc):
    entries = _every_entry() + V2_RECORD + [
        {"field": "narration", "status": "applied", "asked": "none", "delivered": "none", "source": "words"},
        {"field": "captions", "status": "applied", "asked": "on", "delivered": "on", "source": "words"},
        {"field": "background_colour", "status": "applied", "asked": "white", "delivered": "light", "source": "words"},
        {"field": "background_motion", "status": "applied", "asked": "still", "delivered": "still", "source": "words"},
        {"field": "pace", "status": "applied", "asked": "faster", "delivered": "faster", "source": "words"},
        {"field": "source", "status": "applied", "asked": "url", "delivered": "web page, Wikipedia", "source": "words"},
    ]
    out = []
    for i in range(0, len(entries), 20):
        out += _view(entries[i:i + 20], loc)["delivery"]
    for e in out:
        assert e.get("line") and e.get("title"), e
        assert not re.match(r"^([\w ]+): \1\.$", e["line"], re.I), e["line"]           # "Music: music."
        if loc == "es" and e.get("field") in ("music", "captions", "narration", "background_colour", "background_motion", "pace", "pictures", "source", "music_mood"):
            assert not re.search(r"\b(none|off|on|music|light|dark|warm|still|moving|faster|slower|web page|own media only)\b", e["line"]), e["line"]


def test_a_voiceless_video_never_claims_a_narration():
    rec = [{"field": "narration", "status": "applied", "asked": "none", "delivered": "none", "source": "words"}, {"field": "language", "status": "applied", "asked": "fi", "delivered": "fi", "source": "form"}]
    for loc in ("en", "es"):
        lines = " ".join(e["line"] for e in _view(rec, loc)["delivery"])
        assert "narrated" not in lines and "narrado" not in lines
