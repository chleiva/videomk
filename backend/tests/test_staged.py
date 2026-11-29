import json

import pytest

from engine import staged


def outline_json(n, minutes, **extra):
    return json.dumps({"legit": True, "title": "All About Paris", "description": "A tour.", "mood": "bright", "theme": "sunrise", "voices": {"narrator": "Ruth"},
                       "music": {"track": "acoustic-warm"},
                       "sections": [{"title": f"Part {i + 1}", "goal": f"goal {i + 1}", "key_points": [f"point {i + 1}a", f"point {i + 1}b"], "queries": [f"paris part {i + 1}"], "minutes": minutes / n,
                                     **({"music": {"track": "soft-piano"}} if i == 2 else {})} for i in range(n)], **extra})


def test_long_videos_are_staged_and_short_ones_or_photo_ones_are_not():
    assert staged.is_staged(5) and staged.is_staged(4.0) and not staged.is_staged(3) and not staged.is_staged(5, n_photos=3)
    assert [staged.section_count(m) for m in (4, 5, 8, 12, 30)] == [3, 3, 5, 8, 8]


def test_the_outline_is_scaled_to_the_length_asked_and_made_safe():
    raw = json.loads(outline_json(4, 7.0))
    raw["sections"][0]["minutes"] = 99
    raw["sections"][1]["queries"] = []
    raw["sections"][2]["title"] = ""
    out = staged.parse_outline(raw, 5.0, 4)
    assert len(out["sections"]) == 3 and sum(s["minutes"] for s in out["sections"]) == pytest.approx(5.0, abs=0.03)
    assert out["sections"][1]["queries"] == [out["sections"][1]["title"]]                    # a section with no queries searches for its own title
    with pytest.raises(ValueError):
        staged.parse_outline({"sections": [{"title": "only one"}]}, 5.0, 3)
    with pytest.raises(ValueError):
        staged.parse_outline({"sections": "nope"}, 5.0, 3)
