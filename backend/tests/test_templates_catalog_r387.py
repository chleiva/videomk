"""R387 (updated R393): schema check of the bundled template catalog (backend/lambdas/common/data/templates_catalog.json). Pure stdlib + the Lambda's own validator, no engine run, no AWS."""
import json
import os

from common import templates

P = templates.BUNDLED
D = json.load(open(P, encoding="utf-8"))
F = D["fields"]
LOOKS, SK = ("auto", "real", "whiteboard", "cartoon"), ("paper", "night", "neon")
ASPECTS = ("16:9", "9:16", "1:1", "4:5")


def test_catalog_file_is_where_the_code_ships_it_and_valid():
    assert os.path.basename(P) == "templates_catalog.json" and os.path.join("lambdas", "common", "data") in os.path.abspath(P)
    assert templates.validate_catalog(D) == []
    assert D["schema"] == "vmk.templates.v1" and D["catalog_version"] >= 1


def test_count_and_ids():
    ts = D["templates"]
    assert 4 <= len(ts) <= 12
    assert len({t["id"] for t in ts}) == len(ts)
    assert sorted(t["order"] for t in ts) == list(range(1, len(ts) + 1))
    assert {t["id"] for t in ts if t["gated"]} == {"quick_tips", "promo", "slideshow_recording"}, "owner 2 Dec 2026: 4 ungated, Quick tips and Product promo gated; R401: Slideshow recording gated until its golden sample passes"
    assert [t["id"] for t in ts if t.get("experimental")] == ["lightboard"]


def test_each_template_is_complete_and_bilingual():
    for t in D["templates"]:
        for k in ("name", "promise", "scaffold", "keywords"):
            assert t[k]["en"] and t[k]["es"], (t["id"], k)
        assert isinstance(t["gated"], bool)
        assert t["golden"] and t["checks"] and t["risks"]
        assert t["slots"] and any(s["required"] for s in t["slots"])
        assert len(t["changeable"]) <= 3, "'Change this' is at most three rows"
        assert set(t["changeable"]) <= set(t["settings"])


def test_active_settings_are_typed_and_planned_fields_are_reserved_not_active():
    for t in D["templates"]:
        s = t["settings"]
        assert set(s) <= set(templates.ACTIVE), "only fields the engine supports today are active"
        assert not (set(s) & set(templates.PLANNED))
        assert s.get("look", "auto") in LOOKS and s.get("aspect", "16:9") in ASPECTS   # R401: a recording-led template names neither (the recording is kept whole)
        p = t["planned"]
        assert set(p) <= set(templates.PLANNED)
        assert p["structure"] in F["structure"] and p["titles"]["mode"] in F["titles"]
        n = p["narration"]
        assert n["who"] in F["narration_who"]
        if n["who"] == "narrator":
            assert n["voice"]["gender"] in F["gender"] and n["voice"]["pace"] in F["pace"]
            assert n["tone"] in F["tone"] and n["pov"] in F["pov"]
        if "sketch_style" in s:
            assert s["sketch_style"] in SK and s["look"] == "whiteboard"
        if s.get("cutout") == "person":
            assert s["layout"] == "split" and any(x["kind"] == "video_own" for x in t["slots"])
        if "card_style" in p:
            assert p["card_style"] in F["card_style"]


def test_slot_kinds_known():
    for t in D["templates"]:
        for sl in t["slots"]:
            assert sl["kind"] in ("video_own", "photos_clips", "deck", "text", "number")
            assert sl["label"]["en"] and sl["label"]["es"]


# ---- R409 (owner, 3 Dec 2026): scaffolds are plain, general, never ask to fill a blank
def test_scaffolds_have_no_placeholders_and_are_short_in_both_languages():
    for t in D["templates"]:
        assert {"en", "es"} <= set(t["scaffold"]) <= {"en", "es", "ko", "ja"}   # ko, ja optional (4 Dec 2026)
        for lang, text in t["scaffold"].items():
            assert "[" not in text and "]" not in text, (t["id"], lang)
            assert 10 <= len(text) <= 160, (t["id"], lang, len(text))
            assert text.endswith("。" if lang == "ja" else "."), (t["id"], lang)


def test_scaffolds_do_not_bias_what_appears_beside_the_person():
    for t in D["templates"]:
        for text in t["scaffold"].values():
            assert "key words" not in text.lower() and "palabras y cifras" not in text.lower(), t["id"]


def test_names_and_calls_to_action_never_block_and_at_most_one_text_is_required():
    for t in D["templates"]:
        assert len([s for s in t["slots"] if s["kind"] == "text" and s["required"]]) <= 1, t["id"]
        for s in t["slots"]:
            if s["id"] in ("name", "cta", "role", "where"):
                assert s["required"] is False, (t["id"], s["id"])


def test_music_is_a_soft_typed_default_and_a_change_this_row_everywhere():
    by = {t["id"]: t for t in D["templates"]}
    for t in D["templates"]:
        assert t["settings"]["music"] in ("auto", "off"), t["id"]
        assert "music" in t["changeable"] and len(t["changeable"]) <= 3, t["id"]
    assert by["lightboard"]["settings"]["music"] == "off" and by["slideshow_recording"]["settings"]["music"] == "off"   # the person's own voice carries the video
    assert all(by[i]["settings"]["music"] == "auto" for i in ("family_trip", "slides", "explainer", "quick_tips", "promo"))
