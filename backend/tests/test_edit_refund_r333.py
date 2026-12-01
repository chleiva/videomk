"""R333: the two returns of an edit-director video, on moto with the real wallet: the extra-scenes credits come back once when no picture was made, and the whole charge comes back when nothing visible
was added. A later failure returns only the rest (never twice). Deterministic, USD 0."""
from decimal import Decimal

from common import edit_refund, wallet
from generate_video.handlers import mark_failed_handler
from tests.test_stage_cancel_r264 import _item, clean, video36  # noqa: F401
from tests.test_video_retry import USER, env  # noqa: F401


def test_the_extra_scenes_come_back_once_and_a_later_failure_returns_only_the_rest(env):  # noqa: F811
    vid = video36(env, edit_supplement=Decimal("24"))   # ledger credits at scale 1 (R361)
    before = wallet.balance(USER)["balance"]
    assert edit_refund.return_supplement(vid) == 24
    assert edit_refund.return_supplement(vid) == 0 and wallet.balance(USER)["balance"] == before + 24
    it = _item(env, vid)
    assert it["edit_scenes_refunded"] is True and int(it["parts_returned_n"]) == 24 and "refunded" not in it
    mark_failed_handler.handler({"video_id": vid, "error": {"Error": "States.TaskFailed", "Cause": "x"}}, None)
    assert wallet.balance(USER)["balance"] == before + 36                            # 24 + the remaining 12: the whole charge once, not 60


def test_nothing_visible_returns_the_whole_charge_once(env):  # noqa: F811
    vid = video36(env)
    before = wallet.balance(USER)["balance"]
    assert edit_refund.return_all(vid) == 36 and edit_refund.return_all(vid) == 0
    assert wallet.balance(USER)["balance"] == before + 36 and _item(env, vid)["refunded"] is True


def test_a_row_without_a_supplement_or_charge_returns_nothing(env):  # noqa: F811
    vid = video36(env)
    assert edit_refund.return_supplement(vid) == 0 and edit_refund.return_supplement("no-such-video") == 0 and edit_refund.return_all("no-such-video") == 0
