"""R346: the extra scenes of a split layout come back in full when no board is made (the same machinery as the director's pictures: common/edit_refund.supplement, once, retryable), and only then.
moto, the real wallet, USD 0."""
from decimal import Decimal

from common import wallet
from engine.handlers import plan_handler
from tests.test_stage_cancel_r264 import _item, clean, video36  # noqa: F401
from tests.test_video_retry import USER, env  # noqa: F401


def test_the_boards_extra_scenes_come_back_in_full_when_no_board_is_made_and_only_then(env, monkeypatch):  # noqa: F811
    vid = video36(env, edit_supplement=Decimal("2"))   # (ledger credits; scale 1 here, the x10 case is tests/test_refund_unit_r361.py)
    before = wallet.balance(USER)["balance"]
    made = {"layers": {"split": {"boards": [1]}}, "note": ""}
    assert plan_handler._split_refund(made, {"layout": "split_left"}, vid, "en") is False and wallet.balance(USER)["balance"] == before          # a board was made: nothing returned
    none = {"layers": {}, "note": "Your recording is kept whole."}
    assert plan_handler._split_refund(none, {"layout": "full"}, vid, "en") is False                                                                  # no split was asked
    real = wallet.refund
    monkeypatch.setattr(wallet, "refund", lambda *a, **k: 1 / 0)
    assert plan_handler._split_refund(dict(none), {"layout": "split_left"}, vid, "en") is False and wallet.balance(USER)["balance"] == before    # a failed return says nothing
    monkeypatch.setattr(wallet, "refund", real)
    p = dict(none)
    assert plan_handler._split_refund(p, {"layout": "split_left"}, vid, "en") is True
    assert wallet.balance(USER)["balance"] == before + 2 and "extra credits were returned" in p["note"] and _item(env, vid)["edit_scenes_refunded"] is True
    assert plan_handler._split_refund(dict(none), {"layout": "split_left"}, vid, "en") is False and wallet.balance(USER)["balance"] == before + 2   # once
