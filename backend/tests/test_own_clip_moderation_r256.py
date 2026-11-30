"""R256 (clips-get-their-share): the person's OWN uploaded clips are judged like moments (R251). The live check of 30 Nov refused a ranger's narration over hikers at `stage=moderation` (the provider's category score at
0.2, the rule written for assets the company reuses) and wrote a strike. The final table, one test per row (moto, real ffmpeg on tiny files, every model stubbed):

| check                                         | before (own clip)                      | after                                                              |
|-----------------------------------------------|----------------------------------------|--------------------------------------------------------------------|
| image moderation, provider `flagged`          | refused, strike, file marked bad       | refused, file marked bad; strike ONLY for a zero-tolerance category |
| image moderation, score >= 0.2, not flagged   | refused, strike, file marked bad       | ALLOWED; `CLIP_MODERATION_SCORE` in the log (score, category)      |
| image moderation unavailable                  | refused (fails closed), no strike      | unchanged                                                          |
| vision verdict `policy:<category>` CONFIRMED  | refused, strike, file marked bad       | unchanged                                                          |
| vision verdict `policy:unsure`                | refused, no strike                     | ALLOWED (not flagged by the provider); `CLIP_UNSURE_ALLOWED`       |
| vision verdict unreadable / check failed      | refused, no strike                     | unchanged (fails closed)                                           |
| transcript: word screen                       | refused, strike                        | refused; strike ONLY for a zero-tolerance category                 |
| transcript: the create flow's model check     | refused, strike                        | refused; strike ONLY for a zero-tolerance category                 |
| transcript: the provider's text score rule    | refused, strike                        | not asked (the words are judged as the person's own prompt)        |
The 0.2 score rule stays for everything the company reuses (`media_policy.moderation` default) and for the library's own ingest (`moderate_image`)."""
import pytest

import vidup_analyse as W
from common import media_policy, safety, vidup as V
from tests.test_video_upload import USER, clip_bytes, env, plans_on, rec, upload  # noqa: F401  (fixtures and helpers)


def test_row_flagged_picture_is_refused_marks_the_file_and_strikes_only_a_zero_tolerance_category(env, clip_bytes, caplog):
    env["m"].mod = "moderation:violence"
    with caplog.at_level("WARNING"):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.REJECTED and rec(cid)["stage"] == "moderation" and env["m"].vision == 0 and env["m"].strikes == [] and V.is_bad_hash(V.sha256(clip_bytes["wide"]))
    ev = [r.getMessage() for r in caplog.records if "CLIP_REFUSED" in r.getMessage()]
    assert len(ev) == 1 and f"clip={cid}" in ev[0] and "stage=moderation" in ev[0] and "category=moderation:violence" in ev[0] and "strike=False" in ev[0]
    env["m"].mod = "moderation:sexual/minors"
    cid2 = upload(env, clip_bytes["other"])
    assert rec(cid2)["status"] == V.REJECTED and env["m"].strikes == [(USER, cid2)]


def test_row_a_score_of_0_2_or_more_that_the_provider_did_not_flag_is_allowed_and_logged(env, clip_bytes, caplog):
    env["m"].mod, env["m"].mod_score = None, 0.31                                                       # what refused the ranger's narration (and struck): not flagged
    with caplog.at_level("WARNING"):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.READY and env["m"].strikes == [] and env["m"].vision == 1
    ev = [r.getMessage() for r in caplog.records if "CLIP_MODERATION_SCORE" in r.getMessage()]
    assert len(ev) == 1 and "score=0.31" in ev[0] and "category=violence" in ev[0] and "allowed=True" in ev[0]
    env["m"].mod_score = 0.05                                                                           # a clean picture logs nothing
    caplog.clear()
    with caplog.at_level("WARNING"):
        upload(env, clip_bytes["other"])
    assert not [r for r in caplog.records if "CLIP_MODERATION_SCORE" in r.getMessage()]


def test_row_moderation_unavailable_still_fails_closed_without_a_strike(env, clip_bytes):
    env["m"].mod = "moderation:unavailable"
    cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.REJECTED and env["m"].strikes == [] and env["m"].vision == 0


def test_row_a_confirmed_visual_verdict_is_refused_struck_and_marks_the_file_exactly_as_before(env, clip_bytes, caplog):
    env["m"].verdict = (False, "policy:graphic_gore", {"policy": "graphic_gore", "sure": True}, 0.0006)
    with caplog.at_level("WARNING"):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.REJECTED and rec(cid)["reason"] == "policy:graphic_gore" and env["m"].strikes == [(USER, cid)] and V.is_bad_hash(V.sha256(clip_bytes["wide"]))
    ev = [r.getMessage() for r in caplog.records if "CLIP_REFUSED" in r.getMessage()]
    assert len(ev) == 1 and "stage=verdict" in ev[0] and "strike=True" in ev[0]


def test_row_an_unsure_verdict_is_allowed_when_the_picture_was_not_flagged_and_never_strikes(env, clip_bytes, caplog):
    env["m"].verdict = (False, "policy:unsure", {"policy": "weapons_drugs", "sure": False}, 0.0006)
    with caplog.at_level("WARNING"):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.READY and env["m"].strikes == [] and not V.is_bad_hash(V.sha256(clip_bytes["wide"]))
    ev = [r.getMessage() for r in caplog.records if "CLIP_UNSURE_ALLOWED" in r.getMessage()]
    assert len(ev) == 1 and f"clip={cid}" in ev[0] and "stage=verdict" in ev[0]


@pytest.mark.parametrize("verdict", [(False, "policy:unreadable", {}, 0.0006), (False, "policy:check failed (RuntimeError)", {}, 0.0)])
def test_row_an_unreadable_or_failed_verdict_still_refuses_with_no_strike(env, clip_bytes, verdict):
    env["m"].verdict = verdict
    cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.REJECTED and env["m"].strikes == []


@pytest.mark.parametrize("cat,strike", [("weapons_drugs", False), ("hate_harassment", False), ("minors_sexual", True), ("violence_instructions", True), ("private_targeting", True)])
def test_row_the_word_screen_refuses_and_only_a_zero_tolerance_category_strikes(env, clip_bytes, monkeypatch, caplog, cat, strike):
    monkeypatch.setattr(W.safety, "screen", lambda text: cat)
    with caplog.at_level("WARNING"):
        cid = upload(env, clip_bytes["wide"], use_audio=True)
    assert rec(cid)["status"] == V.REJECTED and rec(cid)["stage"] == "sound" and (env["m"].strikes == [(USER, cid)]) is strike and env["m"].mod_txt == 0
    ev = [r.getMessage() for r in caplog.records if "CLIP_REFUSED" in r.getMessage()]
    assert len(ev) == 1 and "stage=sound" in ev[0] and f"category={cat}" in ev[0] and f"strike={strike}" in ev[0] and "hello" not in ev[0]


@pytest.mark.parametrize("cat,strike", [("hate_harassment", False), ("minors_sexual", True)])
def test_row_the_create_flows_model_check_refuses_and_only_a_zero_tolerance_category_strikes(env, clip_bytes, cat, strike):
    env["m"].block = (cat, "model")
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    assert rec(cid)["status"] == V.REJECTED and (env["m"].strikes == [(USER, cid)]) is strike


def test_row_the_providers_text_score_rule_is_not_asked_of_the_persons_own_words(env, clip_bytes):
    env["m"].mod_text = "moderation:violence"                                                          # what refused the chatter of two visitors in R251's live check
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    assert rec(cid)["status"] == V.READY and rec(cid)["audio_used"] is True and rec(cid)["audio_state"] == "speech" and env["m"].mod_txt == 0 and env["m"].strikes == []


def test_the_0_2_score_rule_still_refuses_anything_the_company_reuses():
    class Provider:
        def __init__(self, scores):
            import json as _j
            self.body = _j.dumps({"results": [{"flagged": False, "categories": {}, "category_scores": scores}]}).encode()

        def __call__(self, req, timeout=0):
            import io
            return io.BytesIO(self.body)
    assert media_policy.MODERATION_MAX_SCORE == 0.2
    assert media_policy.moderation(image=b"x", key="k", opener=Provider({"violence": 0.25})) == "moderation:violence"                  # the default: assets the company reuses
    assert media_policy.moderation(image=b"x", key="k", opener=Provider({"violence": 0.25}), max_score=None) is None                  # the person's own media
    assert "max_score=None" in __import__("inspect").getsource(W.moderate_image_moment) and "max_score" not in __import__("inspect").getsource(W.moderate_image)   # the library's own ingest keeps the default rule
