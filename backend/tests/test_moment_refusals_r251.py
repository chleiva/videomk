"""R251, refused moments (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 17). The second live check lost 4 of 8 moments of a calm family walk: `moderation:violence` on a picture (the provider's category SCORE at 0.2, the
rule written for assets the company reuses), `policy:unsure` twice (the vision reading was not sure the cut was clean), and `transcript:moderation:violence` on the chatter of two visitors (the same 0.2 score on text); two
of the refusals also wrote strikes. A moment is cut from a video whose whole-source screen PASSED (the digest). The rules now: (a) an unsure reading of a cut does not refuse it; (b) a confirmed visual verdict still
drops it; (c) the person's words in a moment are judged as the create flow judges their prompt (the word screen and the model check), not by the provider's score rule; (d) a refused moment writes a strike only for a
zero-tolerance category; every refusal is logged for the admin (ids, stage, category, score: no content). Ordinary clip uploads are unchanged. moto, real ffmpeg on tiny files, every model stubbed."""
import json
import logging
import shutil

import pytest

import vidup_analyse as W
from common import media_policy, safety, vidup as V
from tests.test_digest_moments_r251 import cstep, cut_all, cut_state, cutw, longs, moment_rec, needs_ffmpeg  # noqa: F401  (fixtures)
from tests.test_media_videos_raw import A, add_raw, clips, prepare, run_clip, world  # noqa: F401  (fixtures)
from tests.test_digest_moments_r251 import wf  # noqa: F401  (fixture)
from tests.test_hardening import launcher  # noqa: F401
from tests.test_media_videos import venv  # noqa: F401
from tests.test_plans import plans_on  # noqa: F401

UNSURE = (False, "policy:unsure", {"policy": "none", "sure": False}, 0.0007)


def one_moment(wf, longs, vid, sound=False, which="walk", verdict=None):
    mid, _ = add_raw(wf, A, longs[which])   # (the library add has its own silent verdict: the test's verdict is set AFTER it)
    if verdict is not None:
        wf.m.verdict = verdict
    return mid, cut_all(wf, cut_state(wf, vid, [moment_rec("V1", mid, 2, 8, sound=sound)])), vid


def kept(vid):
    from tests.test_digest_moments_r251 import UM
    return [r["id"] for r in UM._get_json(f"generation/v2/{vid}/plan_r1.json")["video_assets"]]


# ======================================================================================== (a) unsure does not refuse a moment
@needs_ffmpeg
def test_an_unsure_reading_of_a_cut_does_not_refuse_a_moment_of_a_source_that_passed_and_the_event_is_logged_without_content(cutw, longs, caplog):
    wf = cutw
    with caplog.at_level(logging.WARNING):
        mid, out, vid = one_moment(wf, longs, "mr-1", verdict=UNSURE)
    assert out["cut_done"] is True and kept(vid) == ["V1"] and wf.m.strikes == []
    ev = [r.getMessage() for r in caplog.records if "MOMENT_UNSURE_ALLOWED" in r.getMessage()]
    assert len(ev) == 1 and f"source={mid}" in ev[0] and "start=2.0" in ev[0] and "clip=" in ev[0] and "stage=verdict" in ev[0]
    assert not any(w in ev[0] for w in ("frame", "kitten", "cat ", "hello"))                             # ids and stage only


@needs_ffmpeg
def test_the_same_unsure_reading_no_longer_refuses_the_persons_own_clip_either_r256(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    world.m.verdict = UNSURE
    code, b = prepare(A, mid, start=0)
    cid = b["clip"]["id"]
    run_clip(cid)
    rec = V.get_record(A, cid)
    assert rec["status"] == V.READY and "moment" not in rec and world.m.strikes == []                      # R256: the person's own clip is judged like a moment: an unsure reading does not refuse it


# ======================================================================================== (b) a confirmed visual verdict still drops the moment; (d) no strike unless zero tolerance
@needs_ffmpeg
@pytest.mark.parametrize("cat,strike", [("violence_instructions", True), ("minors_sexual", True), ("private_targeting", True), ("graphic_gore", False), ("hate_harassment", False), ("other_harm", False)])
def test_a_confirmed_verdict_drops_the_moment_and_only_a_zero_tolerance_category_writes_a_strike(cutw, longs, caplog, cat, strike):
    wf = cutw
    with caplog.at_level(logging.WARNING):
        mid, out, vid = one_moment(wf, longs, f"mr-b-{cat}", verdict=(False, f"policy:{cat}", {"policy": cat, "sure": True}, 0.0007))
    assert out["cut_done"] is True and kept(vid) == [] and bool(wf.m.strikes) is strike
    ev = [r.getMessage() for r in caplog.records if "MOMENT_REFUSED" in r.getMessage()]
    assert len(ev) == 1 and f"category=policy:{cat}" in ev[0] and f"strike={strike}" in ev[0] and "stage=verdict" in ev[0]
    assert V.is_bad_hash(W.lib.get_item(A, mid)["hash"]) is False                                         # one refused cut never marks the whole video


@needs_ffmpeg
def test_an_ordinary_clip_with_a_confirmed_verdict_is_unchanged_it_strikes_and_marks_the_file(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    world.m.verdict = (False, "policy:graphic_gore", {"policy": "graphic_gore", "sure": True}, 0.0007)
    code, b = prepare(A, mid, start=0)
    run_clip(b["clip"]["id"])
    assert V.get_record(A, b["clip"]["id"])["status"] == V.REJECTED and len(world.m.strikes) == 1 and V.is_bad_hash(W.lib.get_item(A, mid)["hash"]) is True


# ======================================================================================== the free image moderation of a moment: the provider's own `flagged` only
class FakeProvider:
    def __init__(self, flagged, scores, categories=None):
        self.body = {"results": [{"flagged": flagged, "categories": categories or {}, "category_scores": scores}]}

    def __call__(self, req, timeout=0):
        outer = self

        class R:
            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

            def read(s):
                return json.dumps(outer.body).encode()
        return R()


def test_a_score_between_the_story_rule_and_the_providers_flag_refuses_an_asset_but_not_a_moment():
    calm = FakeProvider(False, {"violence": 0.25, "sexual": 0.0})
    assert media_policy.moderation(image=b"x", key="k", opener=calm) == "moderation:violence"            # the company's rule for assets it reuses: any score from 0.2
    d = {}
    assert media_policy.moderation(image=b"x", key="k", opener=calm, max_score=None, detail=d) is None   # a moment: only the provider's own flag refuses
    assert d == {"flagged": False, "score": 0.25, "category": "violence"}                                  # ... and the score goes to the log
    flagged = FakeProvider(True, {"violence": 0.9}, {"violence": True})
    assert media_policy.moderation(image=b"x", key="k", opener=flagged, max_score=None) == "moderation:violence"
    assert media_policy.moderation(image=b"x", key="k", opener=FakeProvider(False, {}), max_score=None) is None
    assert media_policy.moderation(image=b"x", key="", max_score=None) == "moderation:unavailable"        # no key: fails closed as ever


@needs_ffmpeg
@pytest.mark.parametrize("why,strike", [("moderation:violence", False), ("moderation:sexual", False), ("moderation:sexual/minors", True)])
def test_a_flagged_picture_drops_the_moment_with_no_strike_except_sexual_minors(cutw, longs, caplog, why, strike):
    wf = cutw
    wf.m.moment_mod = why
    with caplog.at_level(logging.WARNING):
        mid, out, vid = one_moment(wf, longs, "mr-c-" + why.split(":")[1].replace("/", "_"))
    assert kept(vid) == [] and bool(wf.m.strikes) is strike
    ev = [r.getMessage() for r in caplog.records if "MOMENT_REFUSED" in r.getMessage()]
    assert len(ev) == 1 and f"category={why}" in ev[0] and "stage=moderation" in ev[0] and f"strike={strike}" in ev[0] and "score=" in ev[0]


@needs_ffmpeg
def test_an_ordinary_clip_with_a_flagged_picture_is_refused_and_only_a_zero_tolerance_category_strikes_r256(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    world.m.mod = "moderation:violence"
    code, b = prepare(A, mid, start=0)
    run_clip(b["clip"]["id"])
    assert V.get_record(A, b["clip"]["id"])["status"] == V.REJECTED and world.m.strikes == []             # R256: refused (the provider's own flag), no strike for a non-zero category


# ======================================================================================== (c) the words of a moment are judged like the person's own prompt
@needs_ffmpeg
def test_the_provider_score_rule_is_not_applied_to_the_chatter_of_a_moment_nor_of_an_ordinary_clip(cutw, longs, monkeypatch):
    wf = cutw
    calls = []
    monkeypatch.setattr(W, "moderate_text", lambda text: calls.append(text) or "moderation:violence")   # what refused the live moment
    monkeypatch.setattr(W, "text_check", lambda text: (None, "model", 0.0001))                             # the create flow's own check passes the words
    mid, out, vid = one_moment(wf, longs, "mr-d-1", sound=True, which="talk")
    plan = __import__("tests.test_digest_moments_r251", fromlist=["UM"]).UM._get_json(f"generation/v2/{vid}/plan_r1.json")
    r = plan["video_assets"][0]
    assert calls == [] and r["audio"] is True and r["key"] and wf.m.strikes == []                          # kept with its sound: the score rule was not consulted
    mid2, _ = add_raw(wf, A, longs["talk"][:len(longs["talk"])] + b"\0" * 16)                                 # another file (another hash) for the ordinary clip
    code, b = prepare(A, mid2, start=0, sound=True)
    run_clip(b["clip"]["id"])
    assert calls == [] and V.get_record(A, b["clip"]["id"])["status"] == V.READY and wf.m.strikes == []    # R256: an ordinary clip is judged like a moment: the score rule is not consulted


@needs_ffmpeg
@pytest.mark.parametrize("cat,strike", [("weapons_drugs", False), ("minors_sexual", True)])
def test_a_word_screen_or_model_block_on_the_words_of_a_moment_drops_it_and_strikes_only_zero_tolerance(cutw, longs, monkeypatch, caplog, cat, strike):
    wf = cutw
    monkeypatch.setattr(W.safety, "screen", lambda text: cat)
    with caplog.at_level(logging.WARNING):
        mid, out, vid = one_moment(wf, longs, f"mr-e-{cat}", sound=True, which="talk")
    assert kept(vid) == [] and bool(wf.m.strikes) is strike
    ev = [r.getMessage() for r in caplog.records if "MOMENT_REFUSED" in r.getMessage()]
    assert len(ev) == 1 and f"category={cat}" in ev[0] and "stage=sound" in ev[0] and "hello" not in ev[0]
    monkeypatch.setattr(W.safety, "screen", lambda text: None)
    monkeypatch.setattr(W, "text_check", lambda text: (cat, "model", 0.0001))
    wf.m.strikes.clear()
    vid2 = f"mr-f-{cat}"
    cut_all(wf, cut_state(wf, vid2, [moment_rec("V1", mid, 12, 18, sound=True)]))   # (another moment of the same video: another cut)
    assert kept(vid2) == [] and bool(wf.m.strikes) is strike


# ======================================================================================== the policy tables
def test_the_zero_tolerance_set_is_the_policys_own_and_nothing_else_strikes_a_moment():
    zero = {k for k, v in safety.CATEGORIES.items() if v[0] == safety.ZERO}
    assert zero == {"minors_sexual", "violence_instructions", "terrorism_support", "human_trafficking", "private_targeting"}   # R513: five (owner decisions 4 Dec 2026)
    assert all(W._zero(f"policy:{k}") and W._zero(f"transcript:{k}") for k in zero) and W._zero("moderation:sexual/minors")
    assert not any(W._zero(f"policy:{k}") for k in safety.CATEGORIES if k not in zero) and not W._zero("moderation:violence") and not W._zero("policy:unsure") and not W._zero("")


# ======================================================================================== the story as ids (log and plan), and why the film's moments were small cards
def test_the_story_as_ids_has_no_note_and_no_caption_and_says_what_was_left_out():
    from engine import curate
    from tests.test_story_sees_moments_r251 import ask_with, ch, mom, photos, story_answer
    from tests.test_digest_moments_r251 import all_assets, synth_doc
    a = all_assets(docs=[synth_doc(duration=300.0)])
    ans = story_answer([ch("Arrival", mom(["P1"], note="SECRET NOTE the person never wrote"), mom(clips=[a[1]["id"]], note="another note")), ch("Home", mom(["P2"], role="closing"))], unused=[{"id": "P3", "reason": "duplicate"}])
    st = curate.make_story("trip", 2.0, photos(3, False), ask_with(ans), clips=a)
    ids = curate.story_ids(st)
    text = json.dumps(ids)
    assert "SECRET NOTE" not in text and "note" not in text and "caption" not in text
    assert ids["chapters"][0] == {"title": "Arrival", "moments": [{"p": ["P1"], "l": "single", "r": "detail"}, {"c": [a[1]["id"]], "l": "clip", "r": "detail"}]} and ids["unused"] == [{"id": "P3", "reason": "duplicate"}]
    assert ids["clips_seen"] == [x["id"] for x in a] and {u["id"] for u in ids["clips_unused"]} == {x["id"] for x in a} - {a[1]["id"]}
    assert curate.story_ids(None) == {} and "clips_seen" not in curate.story_ids({"chapters": [], "unused": []})   # a photos-only story has no video keys


def test_a_moment_is_full_frame_when_the_source_is_sharp_enough_and_a_card_only_when_it_is_small_the_story_layout_plays_no_part():
    from common import understand as U
    from tests.test_digest_moments_r251 import synth_doc
    for w, h, fit in ((1920, 1080, "fill"), (1280, 720, "fill"), (3840, 2160, "fill"), (1080, 1920, "fit"), (854, 480, "card"), (640, 360, "card")):
        a = U.moment_assets(1, 1, "v" * 16, synth_doc(duration=300.0, w=w, h=h), 1, sound=True)[0]
        assert V.placement_rule(a["w"], a["h"], "16:9", "1080p")["fit"] == fit, (w, h)
    # the live film was 854x480 (and its walk 4:3 with black bars inside the file): the card is the clips' rule for a picture that would be blown up 2.25 x, never the story's `layout: clip`
    assert V.settle_fit("fill", 854, 480, "16:9", "1080p") == "card" and V.settle_fit(None, 1920, 1080, "16:9", "1080p") == "fill"
