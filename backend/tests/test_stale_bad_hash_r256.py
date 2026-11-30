"""R256 (stale-bad-hash): a file whose hash is marked bad was refused on the hash alone for every account, for 30 days, with no paid call. Under the old 0.2 score rule that marked benign family clips (3 of the owner's 16 on
30 Nov, the ranger clip of the live checks). Now (code, no data change): a mark refuses on the hash alone ONLY when it is a CONFIRMED refusal under today's rules (the provider's own `flagged`, or a confirmed vision
verdict category). Rows written before this change cannot say (no `confirmed`, no stage, no flagged marker): `policy:<category>` reasons are confirmed verdicts, everything else (`moderation:*`, transcripts, library
marks without a reason) is NOT confirmed and the file is judged again with today's rules as if it were new: allowed -> the mark is cleared; refused -> the mark is rewritten as confirmed (a re-judged refusal is final:
no loop). `VIDBAD_REJUDGED hash= old_reason= outcome=` (a 12-character hash prefix and a category: no content). New marks store `confirmed` and `rule` (2). moto, real ffmpeg on tiny files, every model stubbed."""
import logging
import time

import pytest

import vidup_analyse as W
from common import vidup as V
from tests.test_video_upload import USER, call, clip_bytes, env, plans_on, rec, upload  # noqa: F401  (fixtures and helpers)


def old_row(digest, reason=None, code="rejected", **extra):
    """A `vidbad` row as it was written before this change: code, an optional reason, the TTL. No `confirmed`, no `rule`."""
    V._table().put_item(Item={"user_id": "vidbad", "day": digest, "code": code, **({"reason": reason} if reason else {}), "ttl": int(time.time()) + V.TTL_BAD_S, **extra})


def mark(digest):
    return V.bad_hash_mark(digest)


def rejudged(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("VIDBAD_REJUDGED")]


# ======================================================================================== what a mark says
@pytest.mark.parametrize("item,confirmed", [
    ({"code": "rejected", "reason": "policy:graphic_gore"}, True),             # an old confirmed verdict (sure, and a second reading agreed): the rule has not changed
    ({"code": "rejected", "reason": "policy:minors_sexual"}, True),
    ({"code": "rejected", "reason": "policy:unsure"}, False),                  # not a category
    ({"code": "rejected", "reason": "policy:unreadable"}, False),
    ({"code": "rejected", "reason": "policy:check failed (RuntimeError)"}, False),
    ({"code": "rejected", "reason": "moderation:violence"}, False),            # old: the provider's flag OR its score of 0.2 refused: cannot be told apart
    ({"code": "rejected", "reason": "moderation:sexual/minors"}, False),
    ({"code": "rejected", "reason": "transcript:moderation:violence"}, False),
    ({"code": "rejected", "reason": "transcript:hate_harassment"}, False),
    ({"code": "rejected"}, False),                                             # a library mark stored no reason
    ({"code": "rejected", "reason": "policy:graphic_gore", "confirmed": False, "rule": 2}, False),   # a new row says so itself
    ({"code": "rejected", "reason": "moderation:violence", "confirmed": True, "rule": 2}, True),
    (None, False),
])
def test_which_marks_are_confirmed_refusals_old_row_shapes_and_new(item, confirmed):
    assert V.mark_confirmed(item) is confirmed


def test_new_marks_store_confirmed_and_the_rule_version_and_can_be_cleared(env):
    d = "a" * 64
    V.mark_bad_hash(d, "rejected", "policy:graphic_gore", confirmed=True)
    m = mark(d)
    assert m["confirmed"] is True and m["rule"] == V.BAD_HASH_RULE == 2 and m["reason"] == "policy:graphic_gore" and V.is_bad_hash(d)
    V.mark_bad_hash(d, "rejected", "transcript:x")                                                            # the default: not confirmed
    assert mark(d)["confirmed"] is False and not V.is_bad_hash(d)
    V.clear_bad_hash(d)
    assert mark(d) is None and not V.is_bad_hash(d) and V.bad_hash_mark("not-a-hash") is None


# ======================================================================================== new refusals write the right mark
def test_a_provider_flag_and_a_confirmed_verdict_are_written_confirmed_a_transcript_refusal_is_not(env, clip_bytes, monkeypatch):
    env["m"].mod = "moderation:violence"                                                                      # the provider's own flag
    upload(env, clip_bytes["wide"])
    m = mark(V.sha256(clip_bytes["wide"]))
    assert m["confirmed"] is True and m["rule"] == 2 and m["reason"] == "moderation:violence"
    env["m"].mod = None
    env["m"].verdict = (False, "policy:graphic_gore", {"policy": "graphic_gore", "sure": True}, 0.0006)
    upload(env, clip_bytes["other"])
    assert mark(V.sha256(clip_bytes["other"]))["confirmed"] is True


def test_a_transcript_refusal_is_written_unconfirmed(env, clip_bytes):
    env["m"].block = ("hate_harassment", "model")
    upload(env, clip_bytes["wide"], use_audio=True)
    m = mark(V.sha256(clip_bytes["wide"]))
    assert m["confirmed"] is False and m["reason"] == "transcript:hate_harassment" and m["rule"] == 2         # the words, not the picture: a later try (without the sound) is judged again


# ======================================================================================== the branches
def test_a_confirmed_mark_refuses_on_the_hash_alone_with_no_paid_call_at_the_door_and_in_the_worker(env, clip_bytes, caplog):
    d = V.sha256(clip_bytes["wide"])
    old_row(d, "policy:graphic_gore")                                                                         # an OLD row, but a confirmed verdict
    c, b = call("POST", body={"size_bytes": 4000, "content_type": "video/mp4", "use_audio": False, "sha256": d})
    assert c == 400 and b["code"] == "rejected"                                                               # refused at the door: no slot, no count
    cid = upload(env, clip_bytes["wide"])                                                                     # (a client that did not send the hash): the worker refuses on the hash
    r = rec(cid)
    assert r["status"] == V.REJECTED and r["reason"] == "known_bad_hash" and r["stage"] == "hash" and env["m"].mod_img == 0 and env["m"].vision == 0
    assert rejudged(caplog) == []


def test_an_unconfirmed_old_mark_passes_the_door_is_judged_again_and_when_allowed_the_mark_is_cleared(env, clip_bytes, caplog):
    d = V.sha256(clip_bytes["wide"])
    old_row(d, "moderation:violence")                                                                         # what the 0.2 score rule wrote for a calm clip
    c, b = call("POST", body={"size_bytes": 4000, "content_type": "video/mp4", "use_audio": False, "sha256": d})
    assert c == 201                                                                                            # the door lets it through
    with caplog.at_level(logging.WARNING):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.READY and env["m"].mod_img == 1 and env["m"].vision == 1 and env["m"].strikes == []   # one normal analysis
    assert mark(d) is None and not V.is_bad_hash(d)                                                           # cleared
    ev = rejudged(caplog)
    assert len(ev) == 1 and f"hash={d[:12]} " in ev[0] and "old_reason=moderation:violence" in ev[0] and ev[0].endswith("outcome=allowed") and d not in ev[0]
    cid2 = upload(env, clip_bytes["wide"])                                                                    # the same file again: the clip is already known, nothing re-judged
    assert rec(cid2)["status"] == V.READY and len(rejudged(caplog)) == 1


@pytest.mark.parametrize("old_reason", ["moderation:violence", "transcript:moderation:violence", None, "policy:unsure"])
def test_every_old_unconfirmed_shape_is_judged_again(env, clip_bytes, caplog, old_reason):
    d = V.sha256(clip_bytes["wide"])
    old_row(d, old_reason)
    with caplog.at_level(logging.WARNING):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.READY and mark(d) is None
    assert f"old_reason={old_reason or 'rejected'}" in rejudged(caplog)[0]


def test_a_re_judged_refusal_is_rewritten_as_confirmed_and_never_judged_a_third_time(env, clip_bytes, caplog):
    d = V.sha256(clip_bytes["wide"])
    old_row(d, "moderation:violence")
    env["m"].mod = "moderation:violence"                                                                      # today the provider's own flag refuses it: really bad
    with caplog.at_level(logging.WARNING):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.REJECTED and rec(cid)["stage"] == "moderation"
    m = mark(d)
    assert m["confirmed"] is True and m["rule"] == 2 and V.is_bad_hash(d)
    ev = rejudged(caplog)
    assert len(ev) == 1 and "old_reason=moderation:violence" in ev[0] and ev[0].endswith("outcome=refused")
    calls = (env["m"].mod_img, env["m"].vision)
    cid2 = upload(env, clip_bytes["wide"])                                                                    # now refused on the hash alone: no paid call, no second judgement
    r2 = rec(cid2)
    assert r2["reason"] == "known_bad_hash" and (env["m"].mod_img, env["m"].vision) == calls and len(rejudged(caplog)) == 1


def test_a_re_judged_refusal_for_the_words_is_confirmed_too_so_there_is_no_loop(env, clip_bytes, caplog):
    d = V.sha256(clip_bytes["wide"])
    old_row(d, "transcript:moderation:violence")
    env["m"].block = ("minors_sexual", "model")
    with caplog.at_level(logging.WARNING):
        upload(env, clip_bytes["wide"], use_audio=True)
    assert mark(d)["confirmed"] is True and rejudged(caplog)[0].endswith("outcome=refused")


def test_a_failure_of_the_checks_leaves_the_old_mark_alone_for_the_next_try(env, clip_bytes, caplog):
    d = V.sha256(clip_bytes["wide"])
    old_row(d, "moderation:violence")
    env["m"].vision_error = RuntimeError("bedrock down")
    with caplog.at_level(logging.WARNING):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.FAILED and mark(d)["reason"] == "moderation:violence" and mark(d).get("confirmed") is None
    assert rejudged(caplog)[0].endswith("outcome=error")
    env["m"].vision_error = None
    cid2 = upload(env, clip_bytes["wide"])
    assert rec(cid2)["status"] == V.READY and mark(d) is None


def test_a_score_only_refusal_no_longer_marks_anything_for_an_own_clip(env, clip_bytes):
    env["m"].mod, env["m"].mod_score = None, 0.4                                                              # the ranger's frame: a score, not a flag
    cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.READY and mark(V.sha256(clip_bytes["wide"])) is None


# ======================================================================================== the library: My media ingest (the 0.2 rule stays) and the clips made from it
from tests.test_media_videos_raw import A, add_raw, clips, lcall, prepare, run_clip, world  # noqa: E402,F401
from tests.test_digest_moments_r251 import needs_ffmpeg  # noqa: E402,F401
from tests.test_media_videos import venv  # noqa: E402,F401
import tests.test_media_videos_raw as RAW  # noqa: E402


@needs_ffmpeg
def test_the_library_ingest_judges_an_old_mark_again_with_its_own_rule_and_a_score_only_refusal_is_not_confirmed(world, clips, caplog):
    d = RAW.sha_of(clips["end"])
    old_row(d, "moderation:violence")
    with caplog.at_level(logging.WARNING):
        mid, _ = add_raw(world, A, clips["end"])                                                               # the clean file: judged again, allowed
    assert RAW.row(A, mid)["st"] == "ready" and mark(d) is None and rejudged(caplog)[0].endswith("outcome=allowed")
    d2 = RAW.sha_of(clips["fast"])
    world.m.mod, world.m.mod_flagged = "moderation:violence", False                                           # the library's own rule: the 0.2 SCORE refuses (the provider did not flag)
    mid2, _ = add_raw(world, A, clips["fast"])
    assert RAW.row(A, mid2)["st"] == "rejected"
    m = mark(d2)
    assert m is not None and m["confirmed"] is False and m["rule"] == 2 and m["reason"] == "moderation:violence"   # refused, but not a confirmed refusal: an own clip of the same bytes is judged on its own rule
    world.m.mod_flagged = True                                                                                 # the provider's own flag: confirmed
    mid3, _ = add_raw(world, A, clips["other"])
    assert mark(RAW.sha_of(clips["other"]))["confirmed"] is True


@needs_ffmpeg
def test_a_clip_made_from_a_library_video_with_an_old_mark_is_judged_again_and_the_mark_cleared(world, clips, caplog):
    mid, _ = add_raw(world, A, clips["end"])                                                                   # ready in My media
    d = RAW.sha_of(clips["end"])
    old_row(d)                                                                                                 # an old library mark: no reason at all
    code, b = prepare(A, mid, start=0)
    assert code in (200, 202)                                                                                  # the prepare door does not refuse an unconfirmed mark
    with caplog.at_level(logging.WARNING):
        run_clip(b["clip"]["id"])
    assert V.get_record(A, b["clip"]["id"])["status"] == V.READY and mark(d) is None
    assert rejudged(caplog)[0].endswith("outcome=allowed")
    old_row(d, "policy:graphic_gore")                                                                          # a confirmed one: refused at once
    code, b = prepare(A, mid, start=1)
    assert code == 400 and b["code"] == "rejected"


# ======================================================================================== the report script (read only, counts only)
def test_the_report_counts_unconfirmed_rows_by_shape_and_week_and_prints_no_hash():
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location("vidbad_report", os.path.join(os.path.dirname(__file__), "..", "scripts", "vidbad_report.py"))
    R = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(R)
    now = time.time()
    rows = [{"reason": "moderation:violence", "code": "rejected", "ttl": now + 10 * 86400}, {"reason": "moderation:sexual", "ttl": now + 10 * 86400}, {"reason": "policy:graphic_gore", "ttl": now + 20 * 86400},
            {"reason": "policy:unsure", "ttl": now + 20 * 86400}, {"reason": "transcript:hate_harassment", "ttl": now + 25 * 86400}, {"code": "rejected", "ttl": now + 25 * 86400},
            {"reason": "moderation:violence", "confirmed": True, "rule": 2, "ttl": now + 29 * 86400}, {"reason": "transcript:x", "confirmed": False, "rule": 2, "ttl": now + 29 * 86400}]
    s = R.summarise(rows)
    assert (s["total"], s["confirmed"], s["unconfirmed"]) == (8, 2, 6)
    assert s["unconfirmed_by_shape"]["moderation:* / rule old"] == 2 and s["unconfirmed_by_shape"]["no reason (library) / rule old"] == 1 and s["by_shape"]["policy:<category> / rule old"] == 1
    assert s["by_shape"]["moderation:* / rule 2"] == 1 and sum(s["unconfirmed_by_week"].values()) == 6
    assert R.week_written({"ttl": now + 30 * 86400}).startswith(str(time.gmtime(now).tm_year)) and R.week_written({}) == "unknown"
    src = open(R.__file__).read()
    assert "put_item" not in src and "delete_item" not in src and "update_item" not in src                    # read only
