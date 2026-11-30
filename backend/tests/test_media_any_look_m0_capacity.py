"""R246 follow-up: a photo or a video moment shown on a cartoon BOARD (a `presenter` scene with props photo / user_clip) counts as USED in R243's capacity accounting
(`engine/clip_capacity.used_media` / `accounting`, the `media_used` of the video row and the after-video line of `common/making.used_view`), and the capacity rule does not starve the cartoon case.
Model-free."""
import copy

import pytest

from common import making
from engine import clip_capacity as cc, media_plan
from tests.test_media_any_look_m0 import PHOTOS, _assets, _cartoon_fixture, stage   # noqa: F401  (the autouse stage fixture)
from tests import test_v3_director as TD


def _a(i, d, speech=""):
    return {"id": f"V{i}", "duration": d, "summary": f"clip {i} something different happens here number {i}", "speech": speech, "audio": bool(speech)}


def test_used_media_counts_a_photo_and_a_moment_on_the_board_and_a_moment_shown_twice_once():
    plan = {"beats": [{"scene": {"type": "presenter", "props": {"photo": "P1", "heading": "x"}}}, {"scene": {"type": "presenter", "props": {"user_clip": "V2", "freeze": 0.0}}},
                      {"scene": {"type": "presenter", "props": {"user_clip": "V2"}}}, {"scene": {"type": "image", "props": {"photo": "P3"}}}, {"scene": {"type": "clip", "props": {"user_clip": "V1"}}},
                      {"scene": {"type": "photo_collage", "props": {"photos": ["P4", "P5"]}}}, {"scene": {"type": "presenter", "props": {"heading": "no media"}}}]}
    got = cc.used_media(plan)
    assert got == {"photos": {"P1", "P3", "P4", "P5"}, "clips": {"V1", "V2"}}
    acc = cc.accounting(plan, ["P1", "P2", "P3", "P4", "P5"], ["V1", "V2", "V3"])
    assert acc == {"photos_used": 4, "clips_used": 2, "total": 8, "used": 6, "left_out": 2}


def test_a_finished_cartoon_video_reports_what_its_boards_showed_in_the_after_video_line():
    fx = _cartoon_fixture({1: ["P1"], 2: ["V1"], 4: ["V2"]})
    fx["request"]["minutes"] = 2.3                                                                              # room for the silent holds of the photos the writer left out
    res, _ = TD.run(fx, photos=copy.deepcopy(PHOTOS[:3]), video_assets=_assets())
    plan = res["plan"]
    acc = cc.accounting(plan, [p["id"] for p in PHOTOS[:3]], [a["id"] for a in _assets()])
    assert acc["clips_used"] == 2 and acc["photos_used"] == 3 and acc["left_out"] == 0                        # P2 and P3 were left to the unused-photo rule: still shown, on the board
    item = {"status": "COMPLETE", "media_used": {k: acc[k] for k in ("photos_used", "clips_used", "total")}}
    v = making.used_view(item, "en")
    assert v["used"] == {"photos": 3, "clips": 2, "total": 5} and v["left_out"] == {"count": 0} and "left_out_line" not in v


def test_nothing_placed_on_a_board_by_the_planner_is_still_counted_when_a_later_rule_shows_it():
    fx = _cartoon_fixture({})
    fx["request"]["minutes"] = 2.3
    res, _ = TD.run(fx, photos=copy.deepcopy(PHOTOS[:2]), video_assets=_assets()[:1])
    acc = cc.accounting(res["plan"], [p["id"] for p in PHOTOS[:2]], ["V1"])
    assert acc["clips_used"] == 1 and acc["photos_used"] == 2                                                   # silent board scenes added by the rules count as used


def test_the_capacity_rule_keeps_everything_for_a_45_second_cartoon_video_with_3_clips_of_5_s_and_6_photos():
    assets = [_a(1, 5.0, "we are here"), _a(2, 5.0), _a(3, 5.0)]
    d = cc.decide(0.75, 6, assets)
    assert d["fits_all"] and d["clip_ids"] == ["V1", "V2", "V3"] and d["left_out"] == [] and d["photo_cap"] is None
    assert d["total_s"] == 38.25 and d["clip_need_s"] == 15.0 and d["photo_need_s"] == 6.0               # 21 s of the 38.25 s pictures may fill


@pytest.mark.parametrize("n_clips,n_photos,keeps,cap", [(3, 60, 3, 23), (10, 6, 6, None), (3, 6, 3, None)])
def test_when_it_does_not_fit_the_cartoon_case_keeps_the_clips_first_then_trims_photos_never_to_nothing(n_clips, n_photos, keeps, cap):
    d = cc.decide(0.75, n_photos, [_a(i, 5.0) for i in range(1, n_clips + 1)])
    assert len(d["clip_ids"]) == keeps and d["photo_cap"] == cap and d["clip_ids"][0] == "V1"
    assert keeps >= 1 and (cap is None or cap >= cc.MIN_PHOTOS)


def test_with_no_room_left_the_unused_photos_are_left_out_and_the_accounting_says_so():
    res, _ = TD.run(_cartoon_fixture({1: ["P1"]}), photos=copy.deepcopy(PHOTOS[:3]), video_assets=[])   # a 2-minute script that already fills its 2 minutes
    acc = cc.accounting(res["plan"], [p["id"] for p in PHOTOS[:3]], [])
    assert acc["photos_used"] + acc["left_out"] == 3 and acc["photos_used"] >= 1
    assert any("left out for the length asked" in w for w in res["warnings"]) == (acc["left_out"] > 0)
