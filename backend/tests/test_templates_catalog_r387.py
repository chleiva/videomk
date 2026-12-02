"""R387: schema check of docs/templates_catalog.json (design draft). Pure stdlib, no engine import."""
import json
import os

P = os.path.join(os.path.dirname(__file__), "..", "..", "docs", "templates_catalog.json")
D = json.load(open(P, encoding="utf-8"))
F = D["fields"]
LOOKS, SK = ("auto", "real", "whiteboard", "cartoon"), ("paper", "night", "neon")
ASPECTS = ("16:9", "9:16", "1:1", "4:5")


def test_count_and_ids():
    ts = D["templates"]
    assert 4 <= len(ts) <= 8
    assert len({t["id"] for t in ts}) == len(ts)
    assert sorted(t["order"] for t in ts) == list(range(1, len(ts) + 1))


def test_each_template_is_complete_and_bilingual():
    for t in D["templates"]:
        for k in ("name", "promise", "scaffold", "keywords"):
            assert t[k]["en"] and t[k]["es"], (t["id"], k)
        assert t["status"] in ("ready", "gated")
        assert t["golden"] and t["checks"] and t["risks"]
        assert t["slots"] and any(s["required"] for s in t["slots"])
        assert len(t["changeable"]) <= 3, "'Change this' is at most three rows"
        assert set(t["changeable"]) <= set(t["settings"])


def test_setting_values_are_typed():
    for t in D["templates"]:
        s = t["settings"]
        assert s["look"] in LOOKS and s["aspect"] in ASPECTS
        assert s["structure"] in F["structure"] and s["titles"]["mode"] in F["titles"]
        n = s["narration"]
        assert n["who"] in F["narration_who"]
        if n["who"] == "narrator":
            assert n["voice"]["gender"] in F["gender"] and n["voice"]["pace"] in F["pace"]
            assert n["tone"] in F["tone"] and n["pov"] in F["pov"]
        if "sketch_style" in s:
            assert s["sketch_style"] in SK and s["look"] == "whiteboard"
        if s.get("cutout") == "person":
            assert s["layout"] == "split" and any(x["kind"] == "video_own" for x in t["slots"])
        if "card_style" in s:
            assert s["card_style"] in F["card_style"]


def test_slot_kinds_known():
    for t in D["templates"]:
        for sl in t["slots"]:
            assert sl["kind"] in ("video_own", "photos_clips", "deck", "text", "number")
            assert sl["label"]["en"] and sl["label"]["es"]
