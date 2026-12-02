"""R385: the drawing miss log (common/drawing_misses.py, scripts/drawing_misses_report.py). Deterministic, no model, no network, no AWS, USD 0."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
os.environ["WHITEBOARD_DIR"] = os.path.join(HERE, "fixtures", "whiteboard_cards")

import pytest  # noqa: E402

from common import drawing_misses as dm  # noqa: E402
import drawing_misses_report as rep  # noqa: E402


def _plan(lang="en-US"):
    return {"language": lang, "beats": [
        {"scene": {"type": "whiteboard", "props": {"items": [
            {"write": "honeycomb", "boxed": True},
            {"write": "Mr Smith", "boxed": True},
            {"draw": "cheese", "asked": "beehive", "match": 0.4},
            {"write": "A plain heading"},                      # written text is not a miss
            {"draw": "house"}]}}},
        {"scene": {"type": "icons", "props": {"items": [
            {"icon": "kettle", "label": "Kettles whistle"}, {"icon": "house", "label": "The house hums"}, {"icon": "radiator", "label": "Radiators tick"}]}}}]}


def _fake_match(label, hint, sem):
    return object() if "house" in (label + hint).lower() else None


@pytest.mark.parametrize("raw,want", [
    ("Honeycomb", "honeycomb"), ("alarm_clock", "alarm clock"), ("Paper Boat", "paper boat"),
    ("abeja", "abeja"), ("Maria sings", None),            # a first-word capital is fine only when it passes the name filter
    ("call me at 555", None), ("a@b.co", None), ("https://x.io/p", None), ("www.site.com", None), ("2024", None), ("room 7", None),
    ("my dog", None), ("Visit Maria", None), ("john", None), ("mom's car", None), ("x" * 41, None), ("one two three four five", None), ("", None), (None, None), ("a", None)])
def test_clean_term(raw, want):
    assert dm.clean_term(raw) == want


def test_collect_notes_misses_with_sources_and_drops_personal():
    f = dm.collect(_plan(), match=_fake_match)
    assert ("board", "honeycomb") in f["t"] and ("ondemand", "beehive") in f["t"]
    assert not any("smith" in t for _, t in f["t"]) and not any("plain heading" in t for _, t in f["t"])
    assert ("card", "kettle") in f["t"] and ("card", "radiator") in f["t"] and ("card", "house") not in f["t"]
    assert (f["cards"], f["cards_type_only"], f["scenes_type"]) == (3, 2, 1)       # 2 of 3 cards have no drawing: a type scene


def test_collect_uses_the_renderers_own_rule():
    from engine import card_style

    plan = {"language": "en", "beats": [{"scene": {"type": "icons", "props": {"items": [{"icon": "house", "label": "House"}, {"icon": "kettle", "label": "Kettles"}]}}}]}
    f = dm.collect(plan)
    want = [it for it in plan["beats"][0]["scene"]["props"]["items"] if card_style.match_illustration(it["label"], it["icon"], None) is None]
    assert f["cards_type_only"] == len(want)


def test_row_has_counts_only_a_hashed_video_and_a_90_day_ttl():
    f = dm.collect(_plan(), match=_fake_match)
    item = dm.row(f, "en", "video-123", now=1_700_000_000)
    assert item["user_id"] == "drawmiss:2023-11-14" and item["day"] == dm.video_hash("video-123") and len(item["day"]) == 16
    assert item["ttl"] == 1_700_000_000 + 90 * 86400
    blob = json.dumps(item)
    assert "video-123" not in blob and "Smith" not in blob and "smith" not in blob
    assert all(s.split("|")[0] in dm.SOURCES and s.split("|")[1] == "en" for s in item["t"])
    assert dm.row({"t": [], "cards": 0}, "en", "v") is None


def test_one_write_per_video_and_test_accounts_are_excluded():
    puts = []
    f = dm.collect(_plan(), match=_fake_match)
    os.environ["USAGE_TABLE"] = "t"
    assert dm.record(_plan(), "v1", "u1", found=f, put=lambda **kw: puts.append(kw), is_test=lambda u: False) is True
    assert len(puts) == 1 and puts[0]["Item"]["user_id"].startswith("drawmiss:")
    assert dm.record(_plan(), "v2", "staff", found=f, put=lambda **kw: puts.append(kw), is_test=lambda u: u == "staff") is False
    assert len(puts) == 1


def test_fail_soft_never_raises():
    def boom(**kw):
        raise RuntimeError("dynamodb down")

    def flags_boom(u):
        raise RuntimeError("flags unreadable")

    f = dm.collect(_plan(), match=_fake_match)
    os.environ["USAGE_TABLE"] = "t"
    assert dm.record(_plan(), "v", "u", found=f, put=boom, is_test=lambda u: False) is False
    assert dm.record(_plan(), "v", "u", found=f, put=lambda **kw: None, is_test=flags_boom) is False     # cannot tell if it is a test account: not counted
    assert dm.collect("not a plan") == {"t": [], "cards": 0, "cards_type_only": 0, "scenes_type": 0}
    assert dm.collect({"beats": [None, {"scene": None}, {"scene": {"type": "whiteboard", "props": None}}]})["t"] == []
    os.environ.pop("USAGE_TABLE", None)
    assert dm.record(_plan(), "v", "u", found=f) is False


def test_term_cap_per_video():
    plan = {"language": "en", "beats": [{"scene": {"type": "whiteboard", "props": {"items": [{"write": f"thing{chr(97 + i % 26)}{chr(97 + i // 26)}x".replace("thing", "wor"), "boxed": True} for i in range(200)]}}}]}
    assert len(dm.collect(plan, match=_fake_match)["t"]) <= dm.MAX_TERMS


def test_plan_handler_hook_is_in_place():
    src = open(os.path.join(HERE, "..", "lambdas", "engine", "handlers", "plan_handler.py"), encoding="utf-8").read()
    assert src.count("drawing_misses.collect(plan)") == 1 and src.count("drawing_misses.record(") == 1
    assert src.index("drawing_misses.collect(plan)") < src.index('os.environ.get("CLIPS_ON_DEMAND") == "1":   # the boards\' missing drawings') < src.index("drawing_misses.record(")


def test_iam_and_stack_need_no_new_resource():
    root = os.path.join(HERE, "..")
    eng = open(os.path.join(root, "engine_v2.py"), encoding="utf-8").read()
    assert '"costalert:*", "drawmiss:*"' in eng
    stack = open(os.path.join(root, "backend_stack.py"), encoding="utf-8").read()
    assert "flags_table.grant_read_data(v2.plan_fn)" in stack


ROWS = [
    {"t": ["board|en|honeycomb", "card|en|kettle", "card|en|cats"], "cards": 3, "cards_type_only": 2, "scenes_type": 1},
    {"t": ["board|en|honeycomb", "card|en|kettle"], "cards": 4, "cards_type_only": 1, "scenes_type": 0},
    {"t": ["card|en|kettle", "board|es|panal", "board|es|panal"], "cards": 0, "cards_type_only": 0, "scenes_type": 0},
    {"t": ["board|en|oneoff", "board|de|haus", "bad-entry", "web|en|x"], "cards": 0, "cards_type_only": 0, "scenes_type": 0},
]


def test_report_ranks_separates_synonyms_from_gaps_and_hides_rare_words():
    r = rep.build(ROWS, top=10, min_count=2)
    assert (r["videos"], r["cards"], r["cards_type_only"], r["card_scenes_type"]) == (4, 7, 3, 1)
    en = r["languages"]["en"]
    assert [m["term"] for m in en][:2] == ["kettle", "honeycomb"] and en[0]["count"] == 3 and en[0]["sources"] == {"card": 3}
    assert all(m["term"] != "oneoff" for m in en) and r["hidden_below_min_count"] >= 3
    lib = {m["term"]: m["library"] for lg in r["languages"].values() for m in lg}
    assert lib["honeycomb"] == "GAP"
    low = rep.build(ROWS, top=10, min_count=1, lang="en")
    cats = [m for m in low["languages"]["en"] if m["term"] == "cats"][0]
    assert cats["library"] == "SYNONYM" and cats["ids"] == ["cat"]      # a plural of a drawing the library has: a false miss


def test_report_with_a_fixed_library_hook_and_source_filter():
    hook = lambda term: ["house"] if term == "kettle" else []     # noqa: E731
    r = rep.build(ROWS, top=10, min_count=2, hits=hook, source="card")
    assert list(r["languages"]) == ["en"] and r["languages"]["en"][0]["library"] == "SYNONYM" and r["languages"]["en"][0]["ids"] == ["house"]
    assert "kettle" in rep.render(r) and "SYNONYM" in rep.render(r)


def test_report_cli_from_file_is_read_only(tmp_path, capsys):
    p = tmp_path / "rows.json"
    p.write_text(json.dumps(ROWS))
    assert rep.main(["--from-file", str(p), "--min-count", "2", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["videos"] == 4 and "en" in out["languages"]
