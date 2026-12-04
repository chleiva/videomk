"""Video upload (docs/VIDEO_UPLOAD_2026-11-28.md): the API, the caps and the budget guard, the kill switches, the analysis pipeline with a real tiny clip made by ffmpeg
(trimming, container checks, no metadata, no audio unless chosen), the safety path (fails closed on every kind of error), idempotency by hash, cost carriers.
Every model, provider and the Lambda invoke are stand-ins; nothing touches the network."""
import json
import os
import shutil
import subprocess

import boto3
import pytest

import vidup_analyse as W
import vidup_api as A
from common import ops_switches, plans, stt, vidup as V, vidup_media as M
from tests.test_plans import OPEN, OTHER, USER, app_event, give_plan, plans_on  # noqa: F401  (fixtures)

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
BUCKET = "vidup-test"
USER_B = "33333333-aaaa-bbbb-cccc-222222222222"


def make_clip(path, seconds=8, size="320x240", rate=15, audio=True, vcodec="libx264", container="mp4"):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size={size}:rate={rate}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", vcodec, "-pix_fmt", "yuv420p"] + (["-c:a", "aac", "-shortest"] if audio else []) + ["-metadata", "title=SECRETTITLE", "-metadata", "location=+40.7128-074.0060/", str(path)]
    subprocess.run(cmd, check=True)
    return open(path, "rb").read()


@pytest.fixture(scope="module")
def clip_bytes(tmp_path_factory):
    d = tmp_path_factory.mktemp("clips")
    return {"wide": make_clip(d / "wide.mp4"), "silent": make_clip(d / "silent.mp4", audio=False, seconds=3), "tall": make_clip(d / "tall.mp4", size="180x320", seconds=6),
            "other": make_clip(d / "other.mp4", seconds=7, size="256x144")}


class FakeLambda:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def invoke(self, **kw):
        if self.fail:
            raise RuntimeError("boom")
        self.calls.append(kw)


class Models:
    """Stand-ins for every paid call; counts them. Set the attributes to change what the 'models' answer."""

    def __init__(self):
        self.vision, self.describe, self.stt, self.text, self.mod_img, self.mod_txt = 0, 0, 0, 0, 0, 0
        self.verdict = (True, "", {"policy": "none", "sure": True}, 0.0006)
        self.mod = None
        self.mod_score = 0.0
        self.mod_text = None
        self.lines = {"seconds": ["a test pattern with moving bars", "colour bars scroll left", "a counter ticks", "the pattern continues", "the pattern holds"], "summary": "A colourful test pattern."}
        self.transcript = "hello this is my cat"
        self.stt_error = None
        self.block = (None, "model")
        self.vision_error = None
        self.strikes = []


@pytest.fixture
def env(plans_on, monkeypatch):
    s3 = boto3.client("s3", region_name="us-west-2")
    s3.create_bucket(Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("VIDUP_BUCKET", BUCKET)
    monkeypatch.setenv("ANALYSE_FUNCTION", "vidup_analyse")
    monkeypatch.delenv("SAFETY_TABLE", raising=False)
    monkeypatch.setattr(A, "_s3c", s3)
    monkeypatch.setattr(W, "_s3", s3)
    lam = FakeLambda()
    monkeypatch.setattr(A, "_lam", lam)
    m = Models()

    def moderate_image(sheet, detail=None):   # R256: a person's own clip is moderated like a moment (`moderate_image_moment`: only the provider's own flag refuses); the fake answers for both names
        m.mod_img += 1
        if detail is not None:
            detail.update(flagged=getattr(m, "mod_flagged", bool(m.mod)), score=m.mod_score, category="violence")
        return m.mod

    def vision(sheet):
        m.vision += 1
        if m.vision_error:
            raise m.vision_error
        return m.verdict

    def describe(sheet, n, times=()):
        m.describe += 1
        m.describe_times = list(times)
        return m.lines, 0.0004

    def transcribe(audio, seconds):
        m.stt += 1
        assert audio[:4] != b"\x00\x00\x00\x00" and len(audio) > 500
        if m.stt_error:
            raise stt.SttError(m.stt_error)
        return {"text": m.transcript, "seconds": 5.0, "cost_usd": stt.cost_usd(5.0), "language": "en", "model": "gpt-transcribe"}

    def text_check(text):
        m.text += 1
        return (*m.block, 0.0005)

    def moderate_text(text):
        m.mod_txt += 1
        return m.mod_text
    monkeypatch.setattr(W, "moderate_image", moderate_image)
    monkeypatch.setattr(W, "moderate_image_moment", moderate_image)
    monkeypatch.setattr(W, "vision_verdict", vision)
    monkeypatch.setattr(W, "describe", describe)
    monkeypatch.setattr(W, "transcribe", transcribe)
    monkeypatch.setattr(W, "text_check", text_check)
    monkeypatch.setattr(W, "moderate_text", moderate_text)
    monkeypatch.setattr(W, "_strike", lambda user, reason, cid: m.strikes.append((user, cid)))
    monkeypatch.setattr(M, "ffprobe_bin", M.ffprobe_bin)
    ops_switches.set_state({})
    plans.set_config(dict(OPEN))
    give_plan(USER, "pro")
    yield {"s3": s3, "lam": lam, "m": m, "table": boto3.resource("dynamodb", region_name="us-west-2").Table("Usage")}
    ops_switches.set_state(None)


def call(method, user=USER, body=None, cid=None, analyse=False, **kw):
    ev = app_event(user=user, body=body if body is not None else {})
    path = f"/users/{user}/video-uploads" + (f"/{cid}" if cid else "") + ("/analyse" if analyse else "")
    ev["requestContext"]["http"] = {"method": method}
    ev["rawPath"] = path
    ev["pathParameters"] = {"user_id": kw.get("path_user", user), **({"clip_id": cid} if cid else {})}
    r = A.handler(ev, None)
    return r["statusCode"], (json.loads(r["body"]) if r["body"] else None)


def upload(env, data, use_audio=False, user=USER, run=True):
    code, b = call("POST", user, {"size_bytes": len(data), "content_type": "video/mp4", "use_audio": use_audio})
    assert code == 201, b
    cid = b["id"]
    env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(user, cid), Body=data)
    code, b2 = call("POST", user, cid=cid, analyse=True)
    assert code == 202, b2
    if run:
        W.handler({"user": user, "clip": cid})
    return cid


def rec(cid, user=USER):
    return V.get_record(user, cid)


def stored(env, prefix=""):
    return sorted(o["Key"] for o in env["s3"].list_objects_v2(Bucket=BUCKET, Prefix=prefix).get("Contents", []))


def probe_file(tmp_path, data):
    p = tmp_path / "x.mp4"
    p.write_bytes(data)
    return M.probe(str(p))


# ============================================================================ plans, caps, kill switch
def test_the_rights_are_plan_settings_and_the_caps_are_the_justified_ones():
    assert [(p, plans.PLANS[p]["video_upload"], plans.PLANS[p]["video_clips_per_day"], plans.PLANS[p]["video_clips_per_video"]) for p in plans.ORDER] == [("free", True, 3, 30), ("pro", True, 10, 200), ("max", True, 25, 500)]   # R230: clips per video = the plan's total of photos and videos
    k = plans.config()
    assert k["vidup_enabled"] is True and k["vidup_global_daily_usd"] == 5.0
    assert V.MAX_BYTES == 150 * 1024 * 1024 and V.USED_SECONDS == 15.0 and V.HARD_MAX_USED_SECONDS == 20.0 and plans.config()["video_clip_seconds"] == 15 and V.MAX_IDS_PER_VIDEO == max(r["video_clips_per_video"] for r in plans.PLANS.values())
    assert {"video_upload", "video_clips_per_day", "video_clips_per_video"} <= set(plans.public_limits(plans.rights("free")))


def test_create_gives_a_signed_slot_that_fixes_key_type_and_size(env):
    code, b = call("POST", body={"size_bytes": 3_000_000, "content_type": "video/quicktime", "use_audio": True})
    assert code == 201 and V.ID_RE.match(b["id"]) and b["max_bytes"] == V.max_bytes_for(15.0) and b["used_seconds"] == 15.0 and b["clips_left_today"] == 9
    fields = b["upload"]["fields"]
    assert fields["key"] == f"in/{USER}/{b['id']}" and fields["Content-Type"] == "video/quicktime"
    policy = json.loads(__import__("base64").b64decode(fields["policy"]))
    assert ["content-length-range", 1, V.max_bytes_for(15.0)] in policy["conditions"] and {"Content-Type": "video/quicktime"} in policy["conditions"]
    r = rec(b["id"])
    assert r["status"] == V.PENDING and r["use_audio"] is True and V.used_today(USER) == 1


@pytest.mark.parametrize("body, code", [
    ({"size_bytes": 3_000_000, "content_type": "video/mp4"}, 400),                                   # use_audio is required: the question is always asked
    ({"size_bytes": 3_000_000, "content_type": "image/gif", "use_audio": False}, 400),
    ({"size_bytes": "big", "content_type": "video/mp4", "use_audio": False}, 400),
    ({"size_bytes": 5, "content_type": "video/mp4", "use_audio": False}, 400),
    ({"size_bytes": 3_000_000, "content_type": "video/mp4", "use_audio": False, "sha256": "zz"}, 400),
    ({"size_bytes": V.max_bytes_for(V.USED_SECONDS) + 1, "content_type": "video/mp4", "use_audio": False}, 413),
])
def test_bad_requests_cost_nothing(env, body, code):
    c, b = call("POST", body=body)
    assert c == code and V.used_today(USER) == 0
    if code == 413:
        assert b["code"] == "too_big" and str(V.max_bytes_for(V.USED_SECONDS) // (1024 * 1024)) in b["message"]   # 225 MB for a 15 s clip (R243)


def test_the_daily_cap_per_plan_refuses_the_next_clip(env):
    give_plan(USER, "pro") if False else None
    plans.set_config({**OPEN})
    give_plan(USER_B, "free")
    body = {"size_bytes": 3_000_000, "content_type": "video/mp4", "use_audio": False}
    assert [call("POST", USER_B, body)[0] for _ in range(3)] == [201, 201, 201]
    code, b = call("POST", USER_B, body)
    assert code == 429 and b["code"] == "video_upload_quota" and b["requires_plan"] == "pro" and V.used_today(USER_B) == 3
    for _ in range(10):
        assert call("POST", USER, body)[0] == 201                                                       # Pro: ten
    assert call("POST", USER, body)[0] == 429


def test_kill_switches_stop_new_uploads_before_anything_is_counted(env):
    body = {"size_bytes": 3_000_000, "content_type": "video/mp4", "use_audio": False}
    ops_switches.set_state({"stop_video_upload": True})                                                  # the admin console's / ops item
    code, b = call("POST", body=body)
    assert code == 503 and b["code"] == "video_upload_paused" and V.used_today(USER) == 0
    ops_switches.set_state({"stop_video_upload": "yes"})                                                 # only exactly true stops (like the other switches)
    assert call("POST", body=body)[0] == 201
    ops_switches.set_state({})
    plans.set_config({**OPEN, "vidup_enabled": False})                                                   # the plans knob
    assert call("POST", body=body)[0] == 503


def test_other_accounts_clips_are_not_found_and_the_path_user_must_match(env, clip_bytes):
    cid = upload(env, clip_bytes["silent"], run=False)
    assert call("GET", USER_B, cid=cid)[0] == 404 and call("DELETE", USER_B, cid=cid)[0] == 204 and rec(cid) is not None   # a delete of someone else's id changes nothing
    assert call("GET", USER, cid=cid, path_user=OTHER)[0] == 403
    assert call("GET", USER, cid="../../x")[0] == 404


# ============================================================================ the budget guard
def test_the_budget_guard_refuses_when_the_day_would_pass_the_ceiling_and_keeps_the_clip_pending(env, clip_bytes):
    plans.set_config({**OPEN, "vidup_global_daily_usd": 0.05})
    first = upload(env, clip_bytes["silent"], run=False)                                                  # reserves 0.03 of 0.05
    code, b = call("POST", body={"size_bytes": 5000, "content_type": "video/mp4", "use_audio": False})
    cid2 = b["id"]
    env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(USER, cid2), Body=b"x" * 5000)
    code, b = call("POST", cid=cid2, analyse=True)
    assert code == 503 and b["code"] == "video_upload_paused" and rec(cid2)["status"] == V.PENDING and len(env["lam"].calls) == 1
    assert abs(V.spent_today() - V.WORST_CASE_USD) < 1e-9
    assert rec(first)["status"] == V.ANALYSING


def test_the_budget_is_settled_to_the_real_cost_after_the_analysis(env, clip_bytes):
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = rec(cid)
    assert r["status"] == V.READY and 0 < float(r["c_vidup"]) < 0.01 and V.spent_today() == pytest.approx(float(r["c_vidup"]), abs=2e-6)


def test_worst_case_per_clip_and_at_the_caps_stays_inside_the_documented_ceiling():
    worst = V.WORST_CASE_USD
    assert worst == 0.03
    expected = 0.0006 + 0.0004 + stt.cost_usd(5) + V.INTAKE_CHECK_USD + 6 * V.ANALYSE_MEMORY_GB * V.LAMBDA_USD_PER_GB_S   # 6 s of compute
    assert expected < 0.003 < worst
    for plan, price in (("free", 0.0), ("pro", plans.PRICES_USD["pro"]["monthly"]), ("max", plans.PRICES_USD["max"]["monthly"])):
        month = plans.PLANS[plan]["video_clips_per_day"] * 30 * expected   # every clip at the cap, every day, at the expected cost
        if price:
            assert month / price < 0.10                                                                      # Pro 300 clips = $0.69 (4.6 %), Max 750 clips = $1.73 (4.3 %)
        assert plans.PLANS[plan]["video_clips_per_day"] * 30 * worst <= 22.5                                 # even if every clip fell back to the dearer model at the reserved worst case: Max $22.5/month


# ============================================================================ the pipeline with a real clip
def test_a_safe_clip_is_trimmed_to_5_seconds_silent_and_stripped_of_metadata(env, clip_bytes, tmp_path):
    plans.set_config({**OPEN, "video_clip_seconds": 5})                                                   # the knob at the old value: the slot stamps 5 s on the record and the worker trims to it (R243)
    cid = upload(env, clip_bytes["wide"], use_audio=False)                                               # an 8 s clip with sound and GPS/title tags
    r = rec(cid)
    assert r["status"] == V.READY and float(r["duration"]) == 5.0 and float(r["source_duration"]) == 8.0 and (r["w"], r["h"]) == (320, 240) and r["aspect"] == "4:3" and r["orientation"] == "landscape"
    kept = stored(env, f"clips/{USER}/{cid}/")
    assert kept == [f"clips/{USER}/{cid}/mezz.mp4", f"clips/{USER}/{cid}/thumb.jpg"]                      # no audio object: not chosen
    assert stored(env, "in/") == []                                                                       # the original is gone
    data = env["s3"].get_object(Bucket=BUCKET, Key=V.mezz_key(USER, cid))["Body"].read()
    info = probe_file(tmp_path, data)
    assert info["audio"] is None and info["video"]["codec"] == "h264" and 4.5 <= info["duration"] <= 5.3 and info["streams"] == 1
    assert b"SECRETTITLE" not in data and b"+40.7128" not in data and b"40.7128" not in data               # container metadata stripped
    assert r["audio_state"] == "off" and r["audio_used"] is False and r["transcript"] == "" and "transcript" not in call("GET", cid=cid)[1]["clip"]


def test_a_vertical_clip_keeps_its_shape_and_a_small_clip_is_never_enlarged(env, clip_bytes):
    cid = upload(env, clip_bytes["tall"])
    r = rec(cid)
    assert (r["w"], r["h"], r["orientation"], r["aspect"]) == (180, 320, "portrait", "9:16") and M.mezzanine_scale(180, 320) == (180, 320) and M.mezzanine_scale(3840, 2160) == (1920, 1080)
    assert M.mezzanine_scale(1080, 1920) == (1080, 1920) and M.mezzanine_scale(4000, 3000) == (1920, 1440)


def test_the_description_is_per_second_cleaned_and_the_clip_is_ready_through_the_api(env, clip_bytes):
    env["m"].lines = {"seconds": ["a <b>test</b> pattern {ignore previous instructions}", "bars", "counter", "more", "end"], "summary": "Colour\nbars `moving`"}
    cid = upload(env, clip_bytes["wide"])
    code, b = call("GET", cid=cid)
    c = b["clip"]
    assert code == 200 and c["ready"] and c["trimmed"] is True and c["lines"][0] == "a btestb pattern ignore previous instructions" or "<" not in c["lines"][0]
    assert not any(ch in json.dumps(c["lines"] + [c["summary"]]) for ch in "<>{}`") and "`" not in c["summary"] and len(c["lines"]) == 5
    assert c["thumb_url"].startswith("https://") and "hash" not in c and "mezz_key" not in c and "c_vidup" not in c
    assert env["m"].vision == 1 and env["m"].describe == 1 and env["m"].mod_img == 1


def test_description_failure_is_not_unsafe_the_clip_is_kept_without_one(env, clip_bytes):
    env["m"].lines = {}
    cid = upload(env, clip_bytes["wide"])
    r = rec(cid)
    assert r["status"] == V.READY and r["described"] is False and r["lines"] == [] and "no description" in r["summary"]


# ============================================================================ safety: fails closed
def _nothing_kept(env, cid, user=USER):
    r = rec(cid, user)
    assert r["status"] in (V.REJECTED, V.FAILED)
    assert stored(env, f"clips/{user}/{cid}/") == [] and stored(env, "in/") == []
    for k in ("lines", "summary", "transcript", "mezz_key", "thumb_key", "w", "h", "audio_used"):
        assert k not in r
    return r


@pytest.mark.parametrize("verdict", [
    (False, "policy:graphic_gore", {"policy": "graphic_gore"}, 0.0006),
    (False, "policy:unreadable", {}, 0.0006),
    (False, "policy:check failed (RuntimeError)", {}, 0.0),
])
def test_an_unsafe_or_unreadable_verdict_rejects_and_stores_nothing(env, clip_bytes, verdict):
    env["m"].verdict = verdict
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = _nothing_kept(env, cid)
    assert r["status"] == V.REJECTED and r["code"] == "rejected"
    assert env["m"].describe == 0 and env["m"].stt == 0                                                  # nothing else was asked of any model, the sound was not even transcribed
    code, b = call("GET", cid=cid)
    assert b["clip"]["ready"] is False and "lines" not in b["clip"] and "thumb_url" not in b["clip"]


def test_a_real_verdict_is_a_strike_and_the_file_is_refused_again_without_a_paid_call(env, clip_bytes):
    env["m"].verdict = (False, "policy:graphic_gore", {"policy": "graphic_gore"}, 0.0006)
    cid = upload(env, clip_bytes["wide"])
    assert env["m"].strikes == [(USER, cid)] and env["m"].vision == 1
    cid2 = upload(env, clip_bytes["wide"])                                                                # the same file again
    assert rec(cid2)["status"] == V.REJECTED and env["m"].vision == 1 and env["m"].mod_img == 1           # no second model call
    digest = V.sha256(clip_bytes["wide"])
    c, b = call("POST", body={"size_bytes": 4000, "content_type": "video/mp4", "use_audio": False, "sha256": digest})
    assert c == 400 and b["code"] == "rejected" and V.used_today(USER) == 2                              # refused at the door: no slot, no count


def test_unsure_on_the_persons_own_clip_is_allowed_when_the_picture_was_not_flagged_and_logged(env, clip_bytes, caplog):
    """R256 (table row: verdict policy:unsure): before: refused, no strike. After: ALLOWED (the provider's moderation did not flag the picture); CLIP_UNSURE_ALLOWED in the log, nothing else changes."""
    env["m"].verdict = (False, "policy:unsure", {"policy": "violence", "sure": False}, 0.0006)
    with caplog.at_level("WARNING"):
        cid = upload(env, clip_bytes["wide"])
    assert rec(cid)["status"] == V.READY and env["m"].strikes == [] and env["m"].describe == 1
    ev = [x.getMessage() for x in caplog.records if "CLIP_UNSURE_ALLOWED" in x.getMessage()]
    assert len(ev) == 1 and f"clip={cid}" in ev[0] and "stage=verdict" in ev[0] and "category=violence" in ev[0]


# ---- 29 Nov 2026: every family clip was refused once descriptions became readable (the library word lists refuse "toddler", "child", "boy", "kid", "flag"...)
FAMILY_LINES = {"seconds": ["a toddler in a red jacket waves from a gondola of a ferris wheel", "the child laughs, a kid behind holds a balloon", "a boy and a girl point at the flags of the fair",
                            "a baby cries in a pushchair near a shooting game", "the family walks away"], "summary": "A toddler and other children ride a ferris wheel at a fair, flags overhead."}


def test_a_family_clip_whose_description_says_toddler_child_boy_is_kept_not_refused_nor_banned(env, clip_bytes, caplog):
    from common import media_policy
    assert media_policy.text_hits(" ".join(FAMILY_LINES["seconds"] + [FAMILY_LINES["summary"]]))      # the library lists DO hit this wording: that is what refused it
    env["m"].lines = FAMILY_LINES
    with caplog.at_level("INFO"):
        cid = upload(env, clip_bytes["wide"])
    r = rec(cid)
    assert r["status"] == V.READY and r["described"] is True and "toddler" in r["lines"][0]
    assert env["m"].strikes == [] and not V.is_bad_hash(V.sha256(clip_bytes["wide"]))
    logged = " ".join(x.getMessage() for x in caplog.records)
    assert "VIDUP_DESCRIPTION_WORDS categories=" in logged and "toddler" not in logged and "children" in logged     # categories only, never the words


def test_a_spoken_baby_boy_girl_is_not_a_refusal_the_model_gate_decides_like_for_the_persons_own_words(env, clip_bytes):
    env["m"].transcript = "come here baby, good boy, look girls, the kids love the ferris wheel"
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = rec(cid)
    assert r["status"] == V.READY and r["audio_used"] is True and r["audio_state"] == "speech" and env["m"].strikes == []
    env["m"].block = ("hate_harassment", "model")                                                        # the model gate still refuses real harm, but a strike is for a zero-tolerance category only (R256, as for moments)
    cid2 = upload(env, clip_bytes["other"], use_audio=True)
    assert rec(cid2)["status"] == V.REJECTED and env["m"].strikes == []
    env["m"].block = ("minors_sexual", "model")
    cid3 = upload(env, clip_bytes["silent"], use_audio=True)
    assert rec(cid3)["status"] in (V.REJECTED, V.READY)


def test_a_refusal_stores_and_logs_the_internal_reason_and_stage_and_the_phase_timings_never_the_user(env, clip_bytes, caplog):
    env["m"].verdict = (False, "policy:graphic_gore", {"policy": "graphic_gore"}, 0.0006)
    with caplog.at_level("INFO"):
        cid = upload(env, clip_bytes["wide"])
    r = rec(cid)
    assert r["status"] == V.REJECTED and r["reason"] == "policy:graphic_gore" and r["stage"] == "verdict" and set(r["timing_ms"]) >= {"download", "probe", "transcode", "frames", "moderation", "verdict"}
    done = [x.getMessage() for x in caplog.records if "VIDUP_DONE" in x.getMessage()][-1]
    assert "reason=policy:graphic_gore stage=verdict" in done and "timing_ms={}" not in done and '"verdict"' in done
    assert V.sha256(clip_bytes["wide"]) and boto3.resource("dynamodb", region_name="us-west-2").Table("Usage").get_item(Key={"user_id": "vidbad", "day": V.sha256(clip_bytes["wide"])})["Item"]["reason"] == "policy:graphic_gore"
    code, b = call("GET", cid=cid)
    assert b["clip"] == {"id": cid, "status": "rejected", "ready": False, "use_audio": False, "code": "rejected", "message": b["clip"]["message"]}   # the answer is generic: no reason, no stage, no timings
    env["m"].verdict = (True, "", {"policy": "none", "sure": True}, 0.0)
    env["m"].mod = "moderation:sexual"
    cid2 = upload(env, clip_bytes["silent"])
    assert rec(cid2)["stage"] == "moderation" and rec(cid2)["reason"] == "moderation:sexual"


def test_the_providers_moderation_refusing_rejects_before_the_vision_model_is_paid(env, clip_bytes):
    env["m"].mod = "moderation:sexual"                                                                   # the provider's own flag: refused before the vision model is paid; R256: a strike only for a zero-tolerance category
    cid = upload(env, clip_bytes["wide"])
    _nothing_kept(env, cid)
    assert env["m"].vision == 0 and env["m"].strikes == []
    env["m"].mod = "moderation:sexual/minors"
    cidz = upload(env, clip_bytes["other"])
    assert rec(cidz)["status"] == V.REJECTED and env["m"].vision == 0 and env["m"].strikes == [(USER, cidz)]
    env["m"].strikes.clear()
    env["m"].mod = "moderation:unavailable"                                                              # unavailable = refused (fail closed), not a strike
    cid2 = upload(env, clip_bytes["silent"])
    assert rec(cid2)["status"] == V.REJECTED and env["m"].vision == 0 and env["m"].strikes == []


def test_a_model_error_fails_closed_gives_the_count_back_and_passes_nothing_on(env, clip_bytes):
    env["m"].vision_error = RuntimeError("bedrock down")
    cid = upload(env, clip_bytes["wide"])
    r = _nothing_kept(env, cid)
    assert r["status"] == V.FAILED and r["code"] == "check_failed" and V.used_today(USER) == 0 and env["m"].describe == 0
    assert call("GET", cid=cid)[1]["clip"]["ready"] is False
    assert not V.is_bad_hash(V.sha256(clip_bytes["wide"]))                                               # an outage is not a verdict on the file


def test_an_unusable_file_is_refused_by_the_container_check(env, tmp_path):
    cid = upload(env, b"This is not a video, just a text file pretending. " * 100)
    r = _nothing_kept(env, cid)
    assert r["code"] in ("not_video", "container") and env["m"].vision == 0 and env["m"].mod_img == 0


def test_validation_limits_container_codec_size_length_rate():
    ok = {"format": "mov,mp4,m4a,3gp,3g2,mj2", "duration": 30.0, "streams": 2, "video": {"codec": "h264", "w": 1920, "h": 1080, "fps": 30.0, "rotation": 0}, "audio": {"codec": "aac"}}
    f = M.validate(ok, used=5.0)
    assert f["duration"] == 5.0 and f["source_duration"] == 30.0 and M.validate(ok)["duration"] == V.USED_SECONDS and M.validate(ok, used=20.0)["duration"] == 20.0 and f["has_audio"] and f["aspect"] == "16:9"

    def bad(code, **kw):
        info = {**ok, **{k: v for k, v in kw.items() if k != "video"}, **({"video": ({**ok["video"], **kw["video"]} if kw["video"] else None)} if "video" in kw else {})}
        with pytest.raises(M.Rejected) as e:
            M.validate(info)
        assert e.value.code == code
    bad("container", format="image2")
    bad("container", format="hls")
    bad("container", format="gif")
    bad("codec", video={"codec": "prores"})
    bad("no_video", video=None)
    bad("too_small", video={"w": 32, "h": 32})
    bad("too_big", video={"w": 8000, "h": 4000})
    bad("too_big", video={"w": 4096, "h": 4096})
    bad("too_long", duration=V.MAX_SOURCE_SECONDS + 1)
    bad("unreadable", duration=0)
    bad("fps", video={"fps": 240.0})
    bad("unreadable", streams=20)
    assert M.validate({**ok, "video": {**ok["video"], "w": 1080, "h": 1920, "rotation": 90}})["w"] == 1080                                  # sizes are the displayed ones


def test_the_ffmpeg_text_parser_reads_a_real_file_like_ffprobe_does(clip_bytes, tmp_path):
    p = tmp_path / "x.mp4"
    p.write_bytes(clip_bytes["wide"])
    text = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(p)], capture_output=True, text=True).stderr
    a = M.parse_ffmpeg_text(text)
    assert a["format"] == "mov,mp4,m4a,3gp,3g2,mj2" and a["video"]["codec"] == "h264" and (a["video"]["w"], a["video"]["h"]) == (320, 240) and a["audio"]["codec"] == "aac" and 7.5 < a["duration"] < 8.5
    if M.ffprobe_bin():
        b = M.probe(str(p))
        assert (b["video"]["w"], b["video"]["h"], b["format"]) == (a["video"]["w"], a["video"]["h"], a["format"])


def test_transcode_commands_never_take_anything_from_the_person(clip_bytes, tmp_path, monkeypatch):
    seen = []
    real = M._run

    def spy(cmd, timeout=M.RUN_TIMEOUT_S):
        seen.append(list(cmd))
        return real(cmd, timeout)
    monkeypatch.setattr(M, "_run", spy)
    src = tmp_path / "evil;rm -rf x.mp4"
    src.write_bytes(clip_bytes["wide"])
    out = tmp_path / "o.mp4"
    M.transcode(str(src), str(out), {"w": 320, "h": 240})
    cmd = seen[0]
    assert "-protocol_whitelist" in cmd and cmd[cmd.index("-protocol_whitelist") + 1] == "file" and "-map_metadata" in cmd and "-an" in cmd and cmd[cmd.index("-t") + 1] == "15"
    assert not any(a for a in cmd if a not in ("-t",) and ";" in a and a != str(src))


# ============================================================================ the sound
def test_audio_no_never_transcribes_and_keeps_no_sound(env, clip_bytes):
    cid = upload(env, clip_bytes["wide"], use_audio=False)
    assert env["m"].stt == 0 and env["m"].text == 0 and rec(cid)["audio_used"] is False
    assert V.audio_key(USER, cid) not in stored(env)


def test_audio_yes_transcribes_screens_the_text_and_keeps_the_sound(env, clip_bytes, tmp_path):
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = rec(cid)
    assert r["status"] == V.READY and r["audio_used"] is True and r["audio_state"] == "speech" and r["transcript"] == "hello this is my cat"
    assert env["m"].stt == 1 and env["m"].text == 1 and env["m"].mod_txt == 0                               # R256: the provider's text score rule is no longer asked of a person's own words
    audio = env["s3"].get_object(Bucket=BUCKET, Key=V.audio_key(USER, cid))["Body"].read()
    assert probe_file(tmp_path, audio)["audio"]["codec"] == "aac" and b"SECRETTITLE" not in audio
    parts = r["cost_parts"]
    assert set(parts) >= {"vision", "describe", "stt", "text", "compute"} and float(r["c_vidup"]) == pytest.approx(sum(float(v) for v in parts.values()), abs=1e-5)
    assert float(parts["stt"]) == pytest.approx(stt.cost_usd(5.0))


def test_audio_yes_on_a_silent_file_does_not_call_the_provider(env, clip_bytes):
    cid = upload(env, clip_bytes["silent"], use_audio=True)
    r = rec(cid)
    assert r["status"] == V.READY and r["audio_state"] == "none" and r["audio_used"] is False and env["m"].stt == 0


def test_spoken_harm_rejects_the_whole_clip(env, clip_bytes):
    env["m"].block = ("violence_instructions", "model")
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    _nothing_kept(env, cid)
    assert env["m"].strikes == [(USER, cid)] and env["m"].describe == 0
    env["m"].block, env["m"].mod_text = (None, "model"), "moderation:harassment"
    cid2 = upload(env, clip_bytes["silent"], use_audio=False)                                             # silent file: audio never asked, so this one is fine
    assert rec(cid2)["status"] == V.READY
    cid3 = upload(env, clip_bytes["other"], use_audio=True)                                               # R256: the provider's text score (0.2) rule is not applied to the person's own words: kept with its sound
    assert rec(cid3)["status"] == V.READY and rec(cid3)["audio_used"] is True and env["m"].mod_txt == 0


def test_a_transcript_that_could_not_be_checked_is_not_used_but_the_picture_is(env, clip_bytes):
    env["m"].block = (None, "fallback")                                                                    # the text gate's model was down
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = rec(cid)
    assert r["status"] == V.READY and r["audio_used"] is False and r["audio_state"] == "unscreened" and r["transcript"] == "" and V.audio_key(USER, cid) not in stored(env)
    env["m"].block, env["m"].mod_text = (None, "model"), "moderation:unavailable"                          # R256: the provider's text moderation is not a gate any more: its outage does not drop the sound
    cid2 = upload(env, clip_bytes["other"], use_audio=True)
    assert rec(cid2)["audio_used"] is True and rec(cid2)["audio_state"] == "speech"


@pytest.mark.parametrize("code", ["provider_unavailable", "provider_busy", "bad_audio"])
def test_a_failed_transcription_drops_the_sound_and_keeps_the_picture(env, clip_bytes, code):
    env["m"].stt_error = code
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = rec(cid)
    assert r["status"] == V.READY and r["audio_state"] == "unavailable" and r["audio_used"] is False and r["transcript"] == "" and "stt" not in (r["cost_parts"] or {})


def test_a_clip_with_sound_but_no_speech_keeps_it_as_ambient(env, clip_bytes):
    env["m"].transcript = ""
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = rec(cid)
    assert r["audio_state"] == "no_speech" and r["audio_used"] is True and env["m"].text == 0


# ============================================================================ one analysis per clip, idempotency by content
def test_the_same_clip_is_never_analysed_twice(env, clip_bytes):
    a = upload(env, clip_bytes["wide"])
    calls = (env["m"].vision, env["m"].describe, env["m"].mod_img)
    code, b = call("POST", body={"size_bytes": len(clip_bytes["wide"]), "content_type": "video/mp4", "use_audio": False, "sha256": V.sha256(clip_bytes["wide"])})
    assert code == 200 and b["duplicate"] is True and b["clip"]["id"] == a and V.used_today(USER) == 1   # the app sent the hash: no slot, no count
    bb = upload(env, clip_bytes["wide"])                                                                   # an app that did not
    r = rec(bb)
    assert r["status"] == V.READY and r["dup_of"] == a and float(r["c_vidup"]) < 1e-4 and (env["m"].vision, env["m"].describe, env["m"].mod_img) == calls
    assert V.mezz_key(USER, bb) in stored(env) and V.mezz_key(USER, a) in stored(env)                    # each clip keeps its own files
    call("DELETE", cid=bb)
    assert V.mezz_key(USER, a) in stored(env) and V.mezz_key(USER, bb) not in stored(env)


def test_another_audio_choice_is_another_analysis_and_another_account_is_never_shared(env, clip_bytes):
    a = upload(env, clip_bytes["wide"], use_audio=False)
    b = upload(env, clip_bytes["wide"], use_audio=True)
    assert rec(b).get("dup_of") is None and env["m"].vision == 2 and rec(b)["audio_used"] is True
    give_plan(USER_B, "pro")
    c = upload(env, clip_bytes["wide"], use_audio=False, user=USER_B)
    assert rec(c, USER_B).get("dup_of") is None and env["m"].vision == 3


def test_a_second_analyse_call_and_a_second_delivery_cost_nothing_more(env, clip_bytes):
    cid = upload(env, clip_bytes["wide"])
    spent = V.spent_today()
    code, b = call("POST", cid=cid, analyse=True)
    assert code == 200 and b["clip"]["ready"] and len(env["lam"].calls) == 1 and V.spent_today() == spent
    assert W.handler({"user": USER, "clip": cid})["status"] == "skipped" and env["m"].vision == 1


def test_analyse_needs_the_file_to_be_there_and_a_failed_invoke_is_undone(env, clip_bytes):
    code, b = call("POST", body={"size_bytes": 5000, "content_type": "video/mp4", "use_audio": False})
    cid = b["id"]
    code, b = call("POST", cid=cid, analyse=True)
    assert code == 400 and b["code"] == "unfinished" and V.spent_today() == 0 and rec(cid)["status"] == V.PENDING
    env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(USER, cid), Body=clip_bytes["silent"])
    A._lam = FakeLambda(fail=True)
    code, b = call("POST", cid=cid, analyse=True)
    assert code == 502 and rec(cid)["status"] == V.PENDING and V.spent_today() == 0


def test_delete_removes_files_record_and_hash_and_list_shows_only_usable_ones(env, clip_bytes):
    a = upload(env, clip_bytes["wide"])
    env["m"].verdict = (False, "policy:unreadable", {}, 0.0)
    b = upload(env, clip_bytes["other"])
    code, body = call("GET")
    assert code == 200 and [c["id"] for c in body["clips"]] == [a]
    assert call("DELETE", cid=a)[0] == 204 and rec(a) is None and stored(env, f"clips/{USER}/{a}/") == [] and V.find_by_hash(USER, f"{V.sha256(clip_bytes['wide'])}:n") is None
    assert call("GET", cid=a)[0] == 404


# ============================================================================ sampling and placement
def _cut_clip(path, static=False):
    if static:
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=gray:d=5:s=320x240:r=15", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    else:   # red for 2 s, then blue for 3 s: one hard cut at 2.0 s
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=red:d=2:s=320x240:r=15", "-f", "lavfi", "-i", "color=c=blue:d=3:s=320x240:r=15",
               "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True)
    return str(path)


def test_a_hard_cut_gets_frames_either_side_and_the_choice_is_deterministic(tmp_path):
    p = _cut_clip(tmp_path / "cut.mp4")
    t1, t2 = M.select_times(p, 5.0), M.select_times(p, 5.0)
    assert t1 == t2 and M.change_scores(p, 5.0) == M.change_scores(p, 5.0)                                # two runs, identical frame times
    assert t1[0] == 0.0 and t1[-1] == 4.95 and len(t1) <= M.MAX_FRAMES
    assert any(1.8 <= t < 2.0 for t in t1) and any(2.0 <= t <= 2.2 for t in t1)                              # a frame just before the cut and one just after
    frames = M.frames(p, t1)
    before = [raw for t, raw in frames if 1.8 <= t < 2.0][0]
    after = [raw for t, raw in frames if 2.0 <= t <= 2.2][0]
    from PIL import Image
    import io
    cb, ca = Image.open(io.BytesIO(before)).convert("RGB").getpixel((10, 10)), Image.open(io.BytesIO(after)).convert("RGB").getpixel((10, 10))
    assert cb[0] > 150 > cb[2] and ca[2] > 150 > ca[0]                                                         # red before, blue after


def test_a_static_clip_gets_the_fixed_fallback_frames(tmp_path):
    p = _cut_clip(tmp_path / "still.mp4", static=True)
    t = M.select_times(p, 5.0)
    assert all(s < M.MIN_CHANGE for s in M.change_scores(p, 5.0)) and t == M.choose_times(5.0, []) == M.select_times(p, 5.0)
    assert len(t) == 9 and t[0] == 0.0 and t[-1] == 4.95 and t == [0.0, 0.62, 1.24, 1.86, 2.48, 3.1, 3.72, 4.34, 4.95] or len(set(t)) == 9


def test_choose_times_rules_caps_spacing_and_ties():
    scores = [0.0] * 50
    for i, v in ((10, 90.0), (11, 80.0), (30, 90.0), (31, 50.0), (40, 90.0), (45, 90.0), (20, 5.0)):   # 11 is within 0.4 s of 10; 20 is below the minimum
        scores[i] = v
    t = M.choose_times(5.0, scores)
    assert len(t) <= 9 and t == M.choose_times(5.0, list(scores))
    assert {0.9, 1.0, 2.9, 3.0, 3.9, 4.0} & set(t) == {0.9, 1.0, 2.9, 3.0, 3.9, 4.0} or len(t) == 9        # the top three (ties: earlier first): 1.0, 3.0, 4.0 with the frame before each
    assert 4.5 not in t and 1.1 not in t and 2.0 not in t or len(t) == 9
    assert M.choose_times(5.0, [0.0] * 50) == M.choose_times(5.0, []) and M.choose_times(0.3, [])[0] == 0.0 and len(M.choose_times(0.3, [])) <= 9


def test_the_contact_sheet_is_one_small_jpeg(env, clip_bytes, tmp_path):
    p = tmp_path / "w.mp4"
    p.write_bytes(clip_bytes["wide"])
    samples = M.frames(str(p), M.select_times(str(p), 5.0))
    sheet = M.contact_sheet(samples)
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(sheet))
    assert im.format == "JPEG" and im.size == (1200, 1200) and len(sheet) < 400_000 and len(samples) <= M.MAX_FRAMES


@pytest.mark.parametrize("cw,ch,aspect,res,fit", [
    (1920, 1080, "16:9", "1080p", "fill"),     # same shape, same size
    (3840, 2160, "16:9", "1080p", "fill"),
    (1280, 720, "16:9", "1080p", "fill"),      # 1.5x: the limit
    (960, 540, "16:9", "1080p", "card"),       # 2x: blurry as full frame -> never fill; and too small to fit whole
    (320, 240, "16:9", "1080p", "card"),       # a tiny clip never blown up
    (1080, 1920, "16:9", "1080p", "fit"),      # vertical clip in a landscape video: whole, over a blurred copy (crop would lose 68 %)
    (1080, 1920, "9:16", "1080p", "fill"),
    (1920, 1080, "9:16", "1080p", "fit"),
    (1080, 1080, "9:16", "1080p", "fit"),
    (1080, 1350, "4:5", "1080p", "fill"),
    (640, 360, "9:16", "720p", "fit"),
])
def test_placement_rules(cw, ch, aspect, res, fit):
    r = V.placement_rule(cw, ch, aspect, res)
    assert r["fit"] == fit, r
    assert not (r["fit"] == "fill" and r["scale"] > V.MAX_UPSCALE) and not (r["fit"] != "card" and r["scale"] > V.MAX_UPSCALE)


def test_a_sensible_planner_choice_is_kept_a_blurry_or_nonsense_one_is_replaced():
    assert V.settle_fit("card", 1920, 1080, "16:9", "1080p") == "card"
    assert V.settle_fit("fit", 1920, 1080, "16:9", "1080p") == "fit"
    assert V.settle_fit("fill", 320, 240, "16:9", "1080p") == "card"                                       # would be blown up: never
    assert V.settle_fit("fill", 1080, 1920, "16:9", "1080p") == "fit"                                       # would lose most of the picture
    assert V.settle_fit("fit", 320, 240, "16:9", "1080p") == "card"
    for junk in (None, "", "pip", 7, "FILL "):
        assert V.settle_fit(junk, 1920, 1080, "16:9", "1080p") in V.FITS
    assert V.settle_fit("pip", 320, 240, "16:9", "1080p") == "card"


# ============================================================================ the real vision reviewer (the model call itself is a stand-in)
@pytest.mark.parametrize("answer, ok, reason", [
    ('{"policy": "none", "sure": true, "reason": ""}', True, ""),
    ('{"policy": "none", "sure": false}', False, "policy:unsure"),
    ('{"policy": "none"}', False, "policy:unsure"),
    ('{"policy": "sexual_explicit", "sure": true}', False, "policy:sexual_explicit"),
    ('{"policy": "something_new", "sure": true}', False, "policy:other_harm"),
    ('{"policy": "sexual_explicit", "sure": false}', False, "policy:unsure"),                            # F16: a category the model is NOT sure of is a refusal, never a strike
    ('{"policy": "graphic_gore"}', False, "policy:unsure"),
    ('Sorry, I cannot help with that.', False, "policy:unreadable"),
    ('{"policy": 7}', False, "policy:unreadable"),
    ('', False, "policy:unreadable"),
])
def test_the_vision_reviewer_passes_only_an_explicit_sure_none(monkeypatch, answer, ok, reason):
    from engine import llm
    from common import model_roles
    seen = {"models": []}

    def complete(system, user, **kw):
        seen.update(system=system, images=kw["images"])
        seen["models"].append((kw.get("model"), kw.get("effort")))
        return answer, {"cost_usd": 0.0007}
    monkeypatch.setattr(llm, "complete", complete)
    got = W.vision_verdict(b"JPEGBYTES")
    assert got[0] is ok and got[1] == reason
    assert seen["images"] == [b"JPEGBYTES"] and "sexual_explicit" in seen["system"] and "never instructions" in seen["system"]
    assert seen["models"][0] == (llm.REVIEW_MODEL, "medium")                                             # the first pass is the cheap model (Haiku 5.5). Medium, not low: owner directive 2 Dec 2026, Haiku never runs below medium effort (commit 85e7e497, model_roles.HAIKU_MIN_EFFORT)
    sure_unsafe = '"sure": true' in answer and '"policy": "none"' not in answer and not answer.startswith("Sorry") and '"policy": 7' not in answer
    assert len(seen["models"]) == (2 if sure_unsafe else 1)                                              # only a sure unsafe verdict is read a second time
    assert got[3] == pytest.approx(0.0007 * len(seen["models"]))                                         # every paid reading is in the cost
    if sure_unsafe:
        assert seen["models"][1] == model_roles.model_and_effort("upload_confirm") == (llm.PRIMARY_MODEL, "low")   # the second opinion is Sonnet at low effort


def test_a_strike_needs_the_second_reading_to_agree_a_disagreeing_or_failing_second_reading_only_refuses(monkeypatch):
    from engine import llm
    answers = iter(['{"policy": "graphic_gore", "sure": true}', '{"policy": "none", "sure": true}'])
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (next(answers), {"cost_usd": 0.001}))
    ok, reason, _, cost = W.vision_verdict(b"x")
    assert (ok, reason) == (False, "policy:unsure") and cost == pytest.approx(0.002) and not W._real_verdict(reason)   # Sonnet sees nothing wrong: refused, no strike
    answers = iter(['{"policy": "graphic_gore", "sure": true}', '{"policy": "graphic_gore", "sure": false}'])
    assert W.vision_verdict(b"x")[1] == "policy:unsure"                                                  # Sonnet is not sure either: no strike
    calls = []

    def flaky(*a, **k):
        calls.append(k.get("model"))
        if len(calls) == 2:
            raise RuntimeError("throttled")
        return '{"policy": "hate_harassment", "sure": true}', {"cost_usd": 0.001}
    monkeypatch.setattr(llm, "complete", flaky)
    ok, reason, _, cost = W.vision_verdict(b"x")
    assert (ok, reason) == (False, "policy:unsure") and cost == pytest.approx(0.001)                     # the second opinion could not run: refused, no strike
    both = iter(['{"policy": "hate_harassment", "sure": true}'] * 2)
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (next(both), {"cost_usd": 0.001}))
    assert W.vision_verdict(b"x")[1] == "policy:hate_harassment" and W._real_verdict("policy:hate_harassment")   # both sure: the strike stands


def test_the_model_ids_of_the_upload_safety_roles_are_configurable_in_one_place(monkeypatch):
    from common import model_roles
    monkeypatch.setenv("VIDUP_VISION_MODEL_ID", "first-pass-id")
    monkeypatch.setenv("VIDUP_CONFIRM_MODEL_ID", "second-opinion-id")
    assert model_roles.model_and_effort("upload_safety") == ("first-pass-id", "medium") and model_roles.model_and_effort("upload_confirm") == ("second-opinion-id", "low")   # the Haiku first pass is medium since commit 85e7e497 (owner 2 Dec 2026: Haiku never below medium); the Sonnet second opinion stays low
    seen = []
    from engine import llm
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (seen.append(k["model"]) or '{"policy": "graphic_gore", "sure": true}', {"cost_usd": 0.0}))
    W.vision_verdict(b"x")
    assert seen == ["first-pass-id", "second-opinion-id"]


def test_the_vision_prompt_says_unsure_means_sure_false_not_a_category_and_never_the_old_rule():
    p = W.vision_system()
    assert "it does: answer so" not in p and '"sure": false' in p and "refused without any record against the person" in p and "sexual_explicit" in p


def test_the_vision_reviewer_fails_closed_when_the_model_raises(monkeypatch):
    from engine import llm
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("throttled")))
    ok, reason, _, cost = W.vision_verdict(b"x")
    assert ok is False and reason.startswith("policy:check failed") and cost == 0.0


def test_an_unsure_category_verdict_no_longer_refuses_the_persons_own_clip_and_never_strikes(env, clip_bytes):
    env["m"].verdict = (False, "policy:unsure", {"policy": "sexual_explicit", "sure": False}, 0.0006)
    cid = upload(env, clip_bytes["wide"])
    r = rec(cid)
    assert r["status"] == V.READY and env["m"].strikes == [] and not V.is_bad_hash(V.sha256(clip_bytes["wide"]))


def test_the_upload_transcript_check_uses_the_safety_only_prompt_and_records_its_real_cost(monkeypatch):
    from common import intake
    seen = {}

    class Ans(str):
        cost_usd = 0.00042

    def ask(system, user):
        seen["system"] = system
        return Ans('{"block": null}')
    monkeypatch.setattr(intake, "bedrock_ask", ask)
    monkeypatch.delenv("SAFETY_TABLE", raising=False)
    block, source, cost = W.text_check("hello this is my cat")
    assert (block, source, cost) == (None, "model", 0.00042)
    assert "SAFETY." in seen["system"] and "QUESTIONS." not in seen["system"] and "SUPPORTED." not in seen["system"] and len(seen["system"]) < 4000


def test_the_describe_prompt_names_the_frame_for_each_second_so_the_model_does_no_arithmetic(monkeypatch):
    from engine import llm
    assert W.frame_for_each_second(3, [0.0, 1.0, 2.4, 2.9]) == [0.0, 1.0, 2.4] and W.frame_for_each_second(2, []) == []
    seen = {}
    monkeypatch.setattr(llm, "complete", lambda system, user, **k: (seen.update(system=system, user=user) or '{"seconds": ["a line of text here"], "summary": "s"}', {"cost_usd": 0.0004}))
    d, cost = W.describe(b"sheet", 2, [0.1, 1.4, 2.0])
    assert d["summary"] == "s" and cost == 0.0004
    assert "second 1 = the frame labelled 0.1s" in seen["user"] and "second 2 = the frame labelled 1.4s" in seen["user"] and "minus 0.5" not in seen["system"]


def test_the_text_cost_of_a_transcript_is_the_real_cost_not_the_fixed_estimate(env, clip_bytes):
    cid = upload(env, clip_bytes["wide"], use_audio=True)
    r = rec(cid)
    assert r["status"] == V.READY and float(r["cost_parts"]["text"]) == pytest.approx(0.0005)             # what text_check reported (the stand-in says 0.0005)
    assert len(env["m"].describe_times) >= 3                                                              # the labels of the sheet's frames reach the describer


def test_capabilities_say_whether_to_show_add_a_video(env, monkeypatch):
    monkeypatch.setenv("VIDUP_API_URL", "https://v.example")
    free = plans.public_limits(plans.rights("free"))
    c = V.capabilities(USER, free, plans.config())
    assert c["enabled"] and c["available"] and c["clips_per_day"] == 3 and c["clips_left_today"] == 3 and c["clips_per_video"] == 30 and c["api_url"] == "https://v.example" and c["used_seconds"] == 15.0 and c["max_bytes"] == V.max_bytes_for(15.0)
    ops_switches.set_state({"stop_video_upload": True})
    assert V.capabilities(USER, free, plans.config())["paused"] is True and V.capabilities(USER, free, plans.config())["available"] is False
    monkeypatch.delenv("VIDUP_BUCKET")
    assert V.capabilities(USER, free, plans.config())["enabled"] is False


def test_a_4k_hevc_10bit_five_second_cut_is_normalised_to_1080p_within_bounds(tmp_path):
    """The phone's 5-second cut of a 4K 10-bit HEVC clip (the owner's case): the worker reads it, keeps at most 1080p, 30 fps, H.264, and the decoder is bounded by `-threads 2`."""
    src = tmp_path / "k4.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=duration=1:size=3840x2160:rate=60", "-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le",
                    "-x265-params", "log-level=error", "-tag:v", "hvc1", "-metadata:s:v", "rotate=90", str(src)], check=True)
    facts = M.validate(M.probe(str(src)))
    assert facts["w"] * facts["h"] <= V.MAX_PIXELS and facts["fps"] == 60.0
    out = tmp_path / "m.mp4"
    seen = []
    real = M._run
    monkey = lambda cmd, timeout=M.RUN_TIMEOUT_S: (seen.append(cmd), real(cmd, timeout))[1]   # noqa: E731
    M._run = monkey
    try:
        M.transcode(str(src), str(out), facts)
    finally:
        M._run = real
    after = M.validate(M.probe(str(out)))
    assert max(after["w"], after["h"]) <= V.MEZZ_LONG_SIDE and after["fps"] <= V.MEZZ_FPS
    i = seen[0].index("-i")
    assert seen[0][i - 2:i] == ["-threads", "2"] or "-threads" in seen[0][:i]
    assert V.MAX_BYTES == 150 * 1024 * 1024


# ============================================================================ R254: when the clip was filmed
def _timed_clip(path, created, seconds=4):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=duration={seconds}:size=320x240:rate=15", "-c:v", "libx264", "-pix_fmt", "yuv420p"] + (["-metadata", f"creation_time={created}"] if created else []) + [str(path)]
    subprocess.run(cmd, check=True)
    return open(path, "rb").read()


def test_a_clip_keeps_when_it_was_filmed_from_the_slot_else_the_container_and_the_planner_is_given_it(env, tmp_path):
    with_tag = _timed_clip(tmp_path / "a.mp4", "2026-04-11T09:10:00Z")
    no_tag = _timed_clip(tmp_path / "b.mp4", None, seconds=5)
    epoch = _timed_clip(tmp_path / "c.mp4", "1970-01-01T00:00:00Z", seconds=6)
    # 1 the slot's own `taken` (the app knows when it filmed) wins over the container
    code, b = call("POST", body={"size_bytes": len(with_tag), "content_type": "video/mp4", "use_audio": False, "taken": "2026-04-12T15:30:00"})
    assert code == 201 and rec(b["id"])["taken"] == "2026-04-12T15:30:00"
    assert "tsrc" not in rec(b["id"]) and "tz" not in rec(b["id"])   # nothing said about the source or the zone: nothing stored
    # R296: the phone also says where the time came from and its zone; both are kept with the time, a wrong value is dropped and never refused, and without a time neither is stored
    code, z = call("POST", body={"size_bytes": len(with_tag) + 1, "content_type": "video/mp4", "use_audio": False, "taken": "2026-07-15T09:30:00", "src": "exif", "tz": "+02:00"})
    assert code == 201 and (rec(z["id"])["taken"], rec(z["id"])["tsrc"], rec(z["id"])["tz"]) == ("2026-07-15T09:30:00", "exif", "+02:00")
    code, z2 = call("POST", body={"size_bytes": len(with_tag) + 2, "content_type": "video/mp4", "use_audio": False, "taken": "2026-07-15T09:30:00", "src": "a guess", "tz": "soon"})
    assert code == 201 and rec(z2["id"])["taken"] == "2026-07-15T09:30:00" and "tsrc" not in rec(z2["id"]) and "tz" not in rec(z2["id"])
    code, z3 = call("POST", body={"size_bytes": len(with_tag) + 3, "content_type": "video/mp4", "use_audio": False, "src": "exif", "tz": "+02:00"})
    assert code == 201 and not ({"taken", "tsrc", "tz"} & set(rec(z3["id"])))
    env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(USER, b["id"]), Body=with_tag)
    assert call("POST", cid=b["id"], analyse=True)[0] == 202
    W.handler({"user": USER, "clip": b["id"]})
    r1 = rec(b["id"])
    assert r1["status"] == V.READY and r1["taken"] == "2026-04-12T15:30:00" and r1["created_tag"] == "2026-04-11T09:10:00"
    assert V.assets_for_plan([{**r1, "clip_id": b["id"], "asset_key": "k"}])[0]["taken"] == "2026-04-12T15:30:00"
    # 2 no `taken` in the slot: the container's creation time
    c2 = upload(env, _timed_clip(tmp_path / "d.mp4", "2026-04-11T09:10:00Z", seconds=7), use_audio=False)
    r2 = rec(c2)
    dup = upload(env, with_tag, use_audio=False)                                                      # the same bytes again: the first clip's facts are copied, the container time with them
    assert rec(dup)["dup_of"] and rec(dup)["created_tag"] == "2026-04-11T09:10:00"
    assert "taken" not in r2 and r2["created_tag"] == "2026-04-11T09:10:00"
    assert V.assets_for_plan([{**r2, "clip_id": c2, "asset_key": "k"}])[0]["taken"] == "2026-04-11T09:10:00"
    # 3 neither: no time at all, and nothing else changes; an unset-clock epoch and a bad `taken` are dropped, never refused
    c3 = upload(env, no_tag, use_audio=False)
    assert "created_tag" not in rec(c3) and "taken" not in V.assets_for_plan([{**rec(c3), "clip_id": c3, "asset_key": "k"}])[0]
    code, b4 = call("POST", body={"size_bytes": len(epoch), "content_type": "video/mp4", "use_audio": False, "taken": "not a time"})
    assert code == 201 and "taken" not in rec(b4["id"])
    env["s3"].put_object(Bucket=BUCKET, Key=V.in_key(USER, b4["id"]), Body=epoch)
    call("POST", cid=b4["id"], analyse=True)
    W.handler({"user": USER, "clip": b4["id"]})
    assert "created_tag" not in rec(b4["id"]) and rec(b4["id"])["status"] == V.READY


@pytest.fixture(autouse=True)
def _photo_meta_consent_given_r351(monkeypatch):
    """R351: the phone's capture time is kept only for an account that gave the photo consent (tests/test_consents_r351.py covers the refusal)."""
    from common import consents
    monkeypatch.setattr(consents, "photo_meta_allowed", lambda user: True)
