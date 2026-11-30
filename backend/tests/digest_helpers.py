"""Shared fixtures of the digest tests (R247): moto S3 + DynamoDB, a real ffmpeg on synthetic videos, a fake Transcribe, a fake vision/text model that answers in the shape of the real prompts. No network, no model, USD 0."""
import json
import os
import re

import boto3
import pytest
from moto import mock_aws

import lv_digest_handlers as DH
import lv_handlers as H
from lv import digest as D, digest_passes as DP, digest_store as DS, jobs
from tests import lv_helpers as V
from tests.test_lv_handlers import FakeTranscribe, transcribe_doc

DBUCKET, OBUCKET, MEDIA, TABLE = "lvd-test-bucket", "lv-originals-test", "media-lib-test", "lvd-jobs-test"
USER, OTHER = "11111111-aaaa-4bbb-8ccc-222222222222", "99999999-aaaa-4bbb-8ccc-333333333333"
UP1, UP2, UP3 = ("a" * 32) + ".mp4", ("b" * 32) + ".mp4", ("c" * 32) + ".mp4"
TALK = [{"start": 0.5, "end": 5.5, "speaker": "S1", "text": "Welcome to the show."}, {"start": 6.2, "end": 10.7, "speaker": "S1", "text": "Today we talk about bees."},
        {"start": 11.4, "end": 17.4, "speaker": "S2", "text": "Thanks. Bees make honey."}, {"start": 22.3, "end": 27.4, "speaker": "S2", "text": "And they dance."}]


class FakeModel:
    """Answers the three digest prompts the way the real model would (JSON), from what the user text says; counts calls, images and what it was shown."""

    def __init__(self, interest=lambda n: 3, fail=False, quality=lambda n: "good", exclude=lambda n: False):
        self.calls, self.interest, self.fail, self.quality, self.exclude = [], interest, fail, quality, exclude

    def __call__(self, system, user, **kw):
        self.calls.append({"system": system, "user": user, "images": len(kw.get("images") or []), "model": kw.get("model"), "max_tokens": kw.get("max_tokens")})
        if self.fail:
            raise RuntimeError("throttled")
        meta = {"model": kw.get("model"), "tokens_in": 1500, "tokens_out": 300, "cost_usd": 0.0004 if kw.get("images") else 0.01, "stop_reason": "end_turn"}
        if system == DP.GIST_SYSTEM:
            starred = [int(m) for m in re.findall(r"^\*(\d+) ", user, flags=re.M)]
            return json.dumps({"gist": "A short talk about bees with a few views of a garden.", "language": "en", "why": [{"n": n, "why": f"reason for {n}"} for n in starred]}), meta
        ns = [int(x) for x in re.findall(r"^Moment (\d+) ", user, flags=re.M)]
        rows = [{"n": n, "seen": f"a scene number {n} with a garden and a table", "interest": self.interest(n), "quality": self.quality(n), "similar": [], "exclude": self.exclude(n)} for n in ns]
        body = {"moments": rows}
        if system == DP.LIGHT_SYSTEM:
            body["gist"] = "A short clip of a garden table."
        return json.dumps(body), meta


class World:
    pass


def make_world(monkeypatch, video_path, speech=True, key_name=UP1, model=None, library=False):
    """moto buckets and table, the original uploaded to the lv upload bucket (or to the media bucket for a library video), the stage functions wired to fakes."""
    s3 = boto3.client("s3", region_name="us-west-2")
    for b in (DBUCKET, OBUCKET, MEDIA):
        s3.create_bucket(Bucket=b, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    if library:
        key = f"v/{USER}/{'ab' * 8}/original.mp4"
        s3.upload_file(video_path, MEDIA, key)
    else:
        key = f"orig/{USER}/{key_name}"
        s3.upload_file(video_path, OBUCKET, key)
    db = boto3.resource("dynamodb", region_name="us-west-2")
    db.create_table(TableName=TABLE, KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}], AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
    t = db.Table(TABLE)
    for k, v in (("LV_BUCKET", DBUCKET), ("LV_ORIGINALS_BUCKET", OBUCKET), ("LV_LIBRARY_BUCKET", MEDIA), ("LV_JOBS_TABLE", TABLE), ("LV_CREDITS", "off"), ("LV_STAGE", "qa")):
        monkeypatch.setenv(k, v)
    H._clients.clear()
    w = World()
    w.s3, w.t, w.key, w.path, w.model = s3, t, key, video_path, model or FakeModel()
    w.tc = FakeTranscribe(s3, transcribe_doc(TALK))
    w.gate_calls = []

    def gate(path):
        w.gate_calls.append(path)
        return {"speech": speech, "reason": "speech" if speech else "steady_sound", "voiced_frac": 0.4 if speech else 0.0}
    w.verdicts = []

    def verdict(sheet):
        w.verdicts.append(len(sheet))
        return True, "", {"policy": "none", "sure": True}, 0.0006
    w.safety = []
    H._clients.update({"source": lambda ctx: video_path, "transcribe": w.tc, "table": t, "s3": s3, "llm": w.model, "speech_gate": gate, "screen_verdict": verdict,
                       "safety_check": lambda text: (w.safety.append(text), {"block": None, "source": "model", "cost_usd": 0.001})[1]})
    return w


def new_digest(w, duration_s, has_audio=True, ref=UP1, light=None, est=0.0, user=USER, kind="upload"):
    ident = D.source_ident(kind, ref, os.path.getsize(w.path), duration_s)
    did = D.digest_id(user, ident)
    row = DS.new_row(did, user, ident, w.key, duration_s=duration_s, has_audio=has_audio, light=D.is_light(duration_s) if light is None else light, est_usd=est)
    assert jobs.put_new(w.t, row)
    w.did, w.ident = did, ident
    return did, row


def ctx_of(w, did, user=USER):
    return {"job_id": did, "user_id": user, "video_id": "v1", "key": w.key, "credits": 0, "credit_mode": "off", "cap_usd": float(DS.num(w.t.get_item(Key={"job_id": did})["Item"]["cap_usd"])), "prompt": "", "target_s": 0, "language": "",
            "app_language": "", "mixed_languages": False, "render": False, "locale": "en", "digest": True, "speech_gate": True}


def run_digest(w, did, user=USER, until="finish"):
    """The state machine's order for one source; returns the state it would carry."""
    ctx = ctx_of(w, did, user)
    pr = DH.probe(ctx)
    st = {**ctx, "probe": pr}
    DH.screen(st)
    if until == "screen":
        return st
    for c in pr["chunks"]:
        item = {**ctx, "chunk": c, "fingerprint": pr["fingerprint"], "method": pr["method"], "has_audio": pr["has_audio"]}
        if not pr["light"]:
            H.scenes(item)
        if pr["has_audio"]:
            s = H.stt_start(item)
            if not s["done"]:
                poll = {"TranscriptionJob": w.tc.get_transcription_job(s["job_name"])["TranscriptionJob"]}
                H.stt_parse({**item, "stt": s, "poll": poll})
    st["merge"] = DH.light({"op": "merge", "event": st})
    if until == "merge":
        return st
    st["describe"] = DH.describe(st)
    if until == "describe":
        return st
    st["finish"] = DH.light({"op": "finish", "event": st})
    return st


def digest_doc(w, did, user=USER):
    return json.loads(w.s3.get_object(Bucket=DBUCKET, Key=D.prefix(user, did) + "digest.json")["Body"].read())
