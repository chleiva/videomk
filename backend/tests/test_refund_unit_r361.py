"""R361: the extra-scenes supplement is kept on the video row in LEDGER credits (the unit of the wallet's breakdown), like the cut-out line, so a split layout with no board returns exactly what was charged for
it at EVERY ledger scale (1 and the live x10). Before: the row kept the quote's whole app credits and the return gave back 1/scale of the charge. moto + the real launcher + the real wallet, USD 0, no model."""
import pytest

from common import edit_memo, plans, wallet
from engine.handlers import plan_handler
from tests.test_hardening import launcher  # noqa: F401
from tests.test_video_retry import USER, env  # noqa: F401
from tests.test_media_videos import venv  # noqa: F401
from tests.test_media_videos_raw import world  # noqa: F401
from tests.test_plans import plans_on  # noqa: F401
from tests.test_prepare_after_create import sent, wf  # noqa: F401
from tests.test_r346_brief_grants import SPLIT, _funded  # noqa: F401  (fixtures)
from tests.test_recording_create_r314 import A, PROMPT, create, quote, rec, video_row  # noqa: F401


@pytest.mark.parametrize("scale", [1, 10])
def test_a_charged_supplement_comes_back_in_full_at_every_ledger_scale(rec, scale):  # noqa: F811
    plans.set_config({"credit_scale": scale})
    edit_memo.put(A, PROMPT, SPLIT)
    code, q = quote(rec)
    assert code == 200 and q["credit_scale"] == scale
    charged_supplement = int(q["credits"]) - int(q["edit_extra_scenes"]["base_credits"])    # ledger credits the person pays for the boards
    assert charged_supplement == q["edit_extra_scenes"]["credits"] * scale > 0
    code, made = create(rec)
    assert code == 202, made
    vid = sent(rec)["video_id"]
    row = video_row(rec, vid)
    assert int(row["credits_charged"]) == int(q["credits"]) and int(row["edit_supplement"]) == charged_supplement   # the row keeps ledger credits
    before = wallet.balance(A)["balance"]
    p = {"layers": {}, "note": "kept whole"}                 # a split layout, no board made
    assert plan_handler._split_refund(p, {"layout": "split_left"}, vid, "en") is True
    assert wallet.balance(A)["balance"] - before == charged_supplement                      # charged == returned


def test_a_supplement_and_a_cutout_in_ledger_credits_come_back_whole_at_scale_10(env):  # noqa: F811
    from decimal import Decimal
    from common import edit_refund
    from tests.test_stage_cancel_r264 import _item, video36
    wallet.balance(USER)
    wallet.give_credits(USER, 1000)
    vid = video36(env, credits=360, edit_supplement=Decimal("20"), edit_cutout=Decimal("100"))   # 87 s split at x10: boards 2 credits = 20 ledger, cut-out 100 ledger
    before = wallet.balance(USER)["balance"]
    p = {"layers": {}, "note": "kept whole"}
    assert plan_handler._split_refund(p, {"layout": "split_left"}, vid, "en") is True
    assert wallet.balance(USER)["balance"] - before == 120 and _item(env, vid)["edit_scenes_refunded"] is True
    whole = video36(env, credits=360)
    b = wallet.balance(USER)["balance"]
    assert edit_refund.return_all(whole) == 360 and wallet.balance(USER)["balance"] - b == 360       # the whole charge is already in ledger credits
