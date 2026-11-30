"""R285 (docs/LAZY_MEDIA_ANALYSIS_2026-11-30.md sections 5 and 6): the quote's price does not depend on the mode (credits follow what is attached); the ETA's analysis phase counts only the videos that will be read
now, each with the first-reading seconds, and is exactly today's when the knob is eager. moto, fixtures, no model, no network, USD 0."""
import json
import shutil

import pytest

from common import media_state as MS
from common import plans, pricing
from tests.test_lazy_media_analysis_r285 import knob  # noqa: F401
from tests.test_lazy_read_at_create_r285 import add_all, many  # noqa: F401
from tests.test_media_videos import venv  # noqa: F401
from tests.test_media_videos_raw import A, row, world  # noqa: F401
from tests.test_plans import plans_on  # noqa: F401
from tests.test_hardening import launcher  # noqa: F401
from tests.test_prepare_after_create import wf  # noqa: F401
from tests.test_quote_api import funded, qev

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


def asked(launcher, ids, minutes=0.5):  # noqa: F811
    r = launcher.handler(qev(A, {"library_media": ids, "target_minutes": minutes}), None)
    assert r["statusCode"] == 200, r["body"]
    return json.loads(r["body"])


def test_eta_without_lazy_arguments_is_untouched_and_with_them_adds_the_first_reading_per_wave():
    base = pricing.eta(3, n_short_videos=10, concurrency=5)
    assert base == pricing.eta(3, n_short_videos=10, concurrency=5, first_read_s=None, n_read_now=None) and "first_read" not in base["model"]
    lazy = pricing.eta(3, n_short_videos=10, concurrency=5, first_read_s=pricing.LAZY_FIRST_READ_S, n_read_now=10)
    assert lazy["expected"] >= base["expected"] and lazy["high"] > base["high"] and "first_read" in lazy["model"]
    assert pricing.LAZY_FIRST_READ_S == (3.0, 8.0)
    none_now = pricing.eta(3, n_short_videos=10, concurrency=5, first_read_s=pricing.LAZY_FIRST_READ_S, n_read_now=0)
    assert none_now["high"] <= base["high"]                                                            # everything already read: no analysis wave at all
    many_now = pricing.eta(12, n_short_videos=400, concurrency=5, first_read_s=pricing.LAZY_FIRST_READ_S, n_read_now=MS.read_budget(12, {}))
    every_one = pricing.eta(12, n_short_videos=400, concurrency=5)
    assert many_now["high"] < every_one["high"]                                                        # 204 reads instead of 400 clip analyses


def test_the_quote_charges_the_same_in_both_modes_and_the_eta_counts_only_the_reads(wf, many):   # noqa: F811
    vids = add_all(wf, many)                                                                           # (added under eager: legacy rows, verified at add but never described)
    funded()
    eager = asked(wf.launcher, vids)
    knob(media_analysis_mode="lazy", lazy_read_min=2, lazy_read_factor=1.0)
    lazy = asked(wf.launcher, vids)
    assert lazy["credits"] == eager["credits"] and lazy["credits_parts"] == eager["credits_parts"] and lazy["attachments"] == eager["attachments"]
    assert "first_read" in lazy["eta_model"] and "first_read" not in eager["eta_model"]
    assert lazy["eta_seconds"]["high"] <= eager["eta_seconds"]["high"] + 2 * (pricing.ETA_CLIP_S[1])   # 4 reads in one wave, never more than the 10 videos' two waves plus the first reading


def test_a_lazy_item_that_was_never_used_counts_as_a_read_to_do_in_the_quote(wf, many):   # noqa: F811
    knob(media_analysis_mode="lazy", lazy_read_min=2, lazy_read_factor=1.0)
    vids = add_all(wf, many, 6)
    funded()
    import quote_api
    facts = quote_api.collect_facts(A, {"library_media": vids}, None, plans.config())
    assert [v["unread"] for v in facts.videos] == [True] * 6
    for v in vids[:3]:
        MS.record_safety(A, v, MS.VERIFIED, 1)
        MS.record_analysis(A, v, 0.001)
    facts = quote_api.collect_facts(A, {"library_media": vids}, None, plans.config())
    assert [v["unread"] for v in facts.videos] == [False] * 3 + [True] * 3
    unread_eta = asked(wf.launcher, vids, 0.5)["eta_seconds"]["high"]
    for v in vids[3:]:                                                                                 # the rest read by a video: no analysis wave is left for the next quote
        MS.record_safety(A, v, MS.VERIFIED, 1)
        MS.record_analysis(A, v, 0.001)
    assert asked(wf.launcher, vids, 0.5)["eta_seconds"]["high"] < unread_eta
    knob(media_analysis_mode="eager")
    assert all("unread" not in v for v in quote_api.collect_facts(A, {"library_media": vids}, None, plans.config()).videos)   # eager facts are exactly what they were
