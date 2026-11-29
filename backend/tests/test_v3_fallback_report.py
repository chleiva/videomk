"""scripts/v3_fallback_report.py: the grouping and the printout, on fixtures (no AWS)."""
import importlib.util
import os

HERE = os.path.dirname(__file__)
spec = importlib.util.spec_from_file_location("v3_fallback_report", os.path.join(HERE, "..", "..", "scripts", "v3_fallback_report.py"))
rep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rep)

ITEMS = [
    {"video_id": "a", "created_at": "2026-11-29T10:00:00Z", "planner": "v3", "c_script": "0.9"},
    {"video_id": "b", "created_at": "2026-11-29T11:00:00Z", "planner": "v2-fallback", "v3_fallback_reason": "[s1] ValueError: narration 4 is empty after 2 round(s)", "v3_fallback_cost": "0.40"},
    {"video_id": "c", "created_at": "2026-11-29T12:00:00Z", "planner": "v2-fallback", "v3_fallback_reason": "[s1] ValueError: narration 7 is empty after 2 round(s)", "v3_fallback_cost": "0.35"},
    {"video_id": "d", "created_at": "2026-11-28T12:00:00Z", "planner": "v2-fallback", "v3_fallback_reason": "[s2] TimeoutError: the API timed out", "v3_fallback_cost": "0.10"},
    {"video_id": "e", "created_at": "2026-11-20T12:00:00Z", "planner": "v2"},   # too old
    {"video_id": "f", "created_at": "2026-11-29T09:00:00Z"},                    # before the stamp
    {"video_id": "g", "created_at": "2026-11-29T08:00:00Z", "planner": "v2-fallback"},   # fell back before the reason was stored
]


def test_counts_groups_and_wasted_cost():
    s = rep.summarise(ITEMS, "2026-11-25T00:00:00Z")
    assert s["by_planner"] == {"v3": 1, "v2-fallback": 4, "(none: before the stamp)": 1}
    assert s["reasons"]["[s1] ValueError: narration N is empty after N round(s)"] == {"n": 2, "cost": 0.75}   # numbers collapse: the same reason, one row
    assert s["reasons"]["(no reason stored)"]["n"] == 1
    assert abs(s["wasted"] - 0.85) < 1e-9


def test_the_printout_names_no_video_user_or_email():
    text = rep.render(rep.summarise(ITEMS, "2026-11-25T00:00:00Z"), 7)
    assert "v3 fallback rate: 4 of 5" in text and "$0.8500" in text and "narration N is empty" in text
    assert "@" not in text and "user" not in text.lower() and "video_id" not in text


def test_the_scan_asks_for_the_small_projection_only_and_pages():
    pages = [{"Items": [{"video_id": "a"}], "LastEvaluatedKey": {"video_id": "a"}}, {"Items": [{"video_id": "b"}]}]
    seen = []

    class T:
        def scan(self, **kw):
            seen.append(kw)
            return pages[len(seen) - 1]
    assert [i["video_id"] for i in rep.scan(T())] == ["a", "b"]
    assert all("user_id" not in kw["ProjectionExpression"] and "title" not in kw["ProjectionExpression"] for kw in seen) and "ExclusiveStartKey" in seen[1]
