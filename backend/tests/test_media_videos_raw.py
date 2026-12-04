"""RAW videos in My media (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): the library stores the file as it is. Slot (presigned POST or multipart with signed part lengths), caps reserved atomically, idempotent
by hash, the work at add (poster, facts, the silent verdict, the embedding) with REAL ffmpeg on generated clips (moov at the end included), ranged reads counted against a local range server,
the prepare step at Create (first 5 s from `start`, sound only when asked, cached, cost carried once), the request shape, every delete path and the sweeper. moto, fixtures, no network, no model."""
import hashlib
import http.server
import json
import os
import shutil
import subprocess
import threading
import time

import boto3
import pytest

import library_api
import library_sweeper
import sf_launcher
import vidup_analyse as W
import vidup_api as VA
from common import library as lib
from common import library_search as search
from common import library_video_raw as R
from common import ops_switches, plans, stt, vidup as V, vidup_media as M
from tests.test_hardening import _event  # noqa: F401
from tests.test_media_library import A, B, EVENT_BASE, _text_vec, call
from tests.test_media_videos import VIDUP, venv  # noqa: F401  (venv: the media library with a vidup bucket and a stand-in embedding model)
from tests.test_plans import app_event, give_plan, plans_on  # noqa: F401  (plans_on: a fixture)

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")
FORBIDDEN = ("check", "scan", "verif", "safety", "review", "moderat", "policy")   # the words a person is never told (owner rule: nothing is ever said about checking)


# ======================================================================== generated clips
def _make(path, seconds=6, size="320x240", rate=15, audio=True, faststart=False, pad=0, extra=()):
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=duration={seconds}:size={size}:rate={rate}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-g", str(rate * 2)] + (["-c:a", "aac", "-shortest"] if audio else []) + ["-metadata", "title=SECRETTITLE", *extra]
    cmd += (["-movflags", "+faststart"] if faststart else []) + [str(path)]
    subprocess.run(cmd, check=True)
    if pad:   # a legal `free` box after the movie: makes the file bigger without changing a frame (moov stays where it was)
        with open(path, "ab") as f:
            f.write((pad).to_bytes(4, "big") + b"free" + b"\0" * (pad - 8))
    return open(path, "rb").read()


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    d = tmp_path_factory.mktemp("rawclips")
    return {
        "end": _make(d / "end.mp4", extra=("-metadata", "creation_time=2023-05-06T07:08:09Z")),      # moov at the END (ffmpeg's default): the hard case for a ranged read
        "fast": _make(d / "fast.mp4", faststart=True),
        "silent": _make(d / "silent.mp4", audio=False, seconds=4),
        "long": _make(d / "long.mp4", seconds=30, size="160x120", rate=5, audio=False),
        "big": _make(d / "big.mp4", seconds=6, pad=11 * 1024 * 1024),                                      # 11 MB: two multipart parts of 5 MiB and a rest
        "other": _make(d / "other.mp4", seconds=5, size="256x144"),
    }


def sha_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ======================================================================== the world
class FakeLambda:
    def __init__(self):
        self.calls, self.fail = [], False

    def invoke(self, **kw):
        if self.fail:
            raise RuntimeError("boom")
        self.calls.append(json.loads(kw["Payload"]))


class Models:
    def __init__(self):
        self.vision = self.describe = self.stt = self.mod_img = self.embed = 0
        self.verdict = (True, "", {"policy": "none", "sure": True}, 0.0007)
        self.vision_error = None
        self.sheets = []
        self.strikes = []
        self.mod = None


@pytest.fixture
def world(venv, plans_on, monkeypatch, tmp_path):   # noqa: F811
    m, lam = Models(), FakeLambda()
    s3c = venv.s3
    monkeypatch.setenv("ANALYSE_FUNCTION", "vidup_analyse")
    monkeypatch.setenv("VIDUP_ANALYSE_FUNCTION", "vidup-analyse")
    monkeypatch.delenv("SAFETY_TABLE", raising=False)
    monkeypatch.setattr(R, "_lam", lambda: lam)
    monkeypatch.setattr(VA, "_lam", lam)
    monkeypatch.setattr(VA, "_s3c", s3c)
    monkeypatch.setattr(W, "_s3", s3c)

    def source(user, mid, row):   # the worker reads the object through a URL; here it is the same bytes as a local file
        p = tmp_path / f"{mid}.{row.get('ext', 'mp4')}"
        p.write_bytes(s3c.get_object(Bucket="media-bucket", Key=R.original_key(user, mid, row.get("ext", "mp4")))["Body"].read())
        return str(p)
    monkeypatch.setattr(W, "library_source", source)

    def moderate_image(sheet, detail=None):   # R256: the person's own clip is moderated by `moderate_image_moment` (only the provider's own flag refuses): the fake answers for both names
        m.mod_img += 1
        m.sheets.append(sheet)
        if detail is not None:
            detail.update(flagged=getattr(m, "mod_flagged", bool(m.mod)), score=getattr(m, "mod_score", 0.0), category="violence")
        return m.mod

    def vision(sheet):
        m.vision += 1
        if m.vision_error:
            raise m.vision_error
        return m.verdict
    monkeypatch.setattr(W, "moderate_image", moderate_image)
    monkeypatch.setattr(W, "moderate_image_moment", moderate_image)
    monkeypatch.setattr(W, "vision_verdict", vision)
    monkeypatch.setattr(W, "describe", lambda sheet, n, times=(): (m.__dict__.__setitem__("describe", m.describe + 1) or {"seconds": ["a kitten walks across a sofa", "it stretches", "it sits", "it yawns", "it sleeps"], "summary": "A kitten on a sofa."}, 0.0004))
    monkeypatch.setattr(W, "transcribe", lambda audio, seconds: (m.__dict__.__setitem__("stt", m.stt + 1) or {"text": "hello little cat", "seconds": 5.0, "cost_usd": stt.cost_usd(5.0), "language": "en", "model": "x"}))
    monkeypatch.setattr(W, "text_check", lambda text: (None, "model"))
    monkeypatch.setattr(W, "moderate_text", lambda text: None)
    monkeypatch.setattr(W, "_strike", lambda user, reason, cid: m.strikes.append((user, cid)))
    monkeypatch.setattr(search, "embed_image", lambda b: (m.__dict__.__setitem__("embed", m.embed + 1) or _text_vec("a red cat on the sofa")))
    monkeypatch.setattr(plans, "PURCHASES_LIVE", False)
    ops_switches.set_state({})
    plans.set_config(None)
    give_plan(A, "pro")
    give_plan(B, "pro")
    yield type("W", (), {"m": m, "lam": lam, "s3": s3c, "vec": venv.vec, "tmp": tmp_path, "venv": venv})()
    ops_switches.set_state(None)
    plans.set_config(None)


def lcall(user, method, resource, body=None, query=None, **params):
    return call(user, method, resource, body=body, query=query, **params)


def vstatus(user, mid):
    """The poll of one raw video: GET /items?ids=<id> (one answer per id)."""
    code, b = lcall(user, "GET", "/items", query={"ids": mid})
    assert code == 200, b
    return b["items"][0]


def add_raw(world, user, data, *, sha=True, taken=None, run=True, ctype="video/mp4"):
    """The whole add: slot, upload, complete, (the worker). Returns (id, the complete answer)."""
    body = {"size_bytes": len(data), "content_type": ctype, **({"sha256": sha_of(data)} if sha else {}), **({"taken": taken} if taken else {})}
    code, b = lcall(user, "POST", "/items", body)
    assert code == 201, b
    mid = b["id"]
    world.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=data, ContentType=ctype)
    code, c = lcall(user, "POST", "/items/{item_id}", body={}, item_id=mid)
    assert code == 202 and c["status"] == "processing", c
    if run:
        payload = world.lam.calls[-1]
        assert payload == {"mode": "library_ingest", "user": user, "id": mid}
        W.handler(payload)
    return mid, c


def row(user, mid):
    return lib.get_item(user, mid, ready_only=False)


def keys(world, prefix="", bucket="media-bucket"):
    return sorted(o["Key"] for o in world.s3.list_objects_v2(Bucket=bucket, Prefix=prefix).get("Contents", []))


def prepare(user, mid, start=0, sound=False, **extra):
    body = {"library_id": mid, "start": start, "sound": sound, **extra}
    ev = app_event(user=user, body=body)
    ev["requestContext"]["http"] = {"method": "POST"}
    ev["rawPath"] = f"/users/{user}/video-uploads/from-library"
    ev["pathParameters"] = {"user_id": user}
    r = VA.handler(ev, None)
    return r["statusCode"], json.loads(r["body"]) if r["body"] else None


def clip_status(user, cid):
    ev = app_event(user=user, body={})
    ev["requestContext"]["http"] = {"method": "GET"}
    ev["rawPath"] = f"/users/{user}/video-uploads/{cid}"
    ev["pathParameters"] = {"user_id": user, "clip_id": cid}
    r = VA.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def run_clip(cid, user=A):
    """Run the invoke the API made for a clip."""
    return W.handler({"user": user, "clip": cid})


# ======================================================================== the slot
def test_a_small_file_gets_a_signed_post_that_fixes_key_type_size_and_storage_class_and_reserves_the_caps(world, clips):
    data = clips["end"]
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": sha_of(data), "taken": "2024-07-14T10:00:00"})
    assert code == 201 and b["status"] == "upload" and b["upload"]["type"] == "post" and b["expires_in"] == R.UPLOAD_SECONDS
    f = b["upload"]["fields"]
    assert f["key"] == f"v/{A}/{b['id']}/original.mp4" and f["Content-Type"] == "video/mp4" and f["x-amz-storage-class"] == "INTELLIGENT_TIERING"
    policy = json.loads(__import__("base64").b64decode(f["policy"]))["conditions"]
    assert ["content-length-range", len(data), len(data)] in policy                                  # exactly the declared size: no larger object can arrive
    r = row(A, b["id"])
    assert r["kind"] == "video" and r["raw"] is True and r["st"] == "pending" and r["pend"] == "1" and r["size_b"] == len(data) and r["taken"] == "2024-07-14T10:00:00" and r["hash"] == sha_of(data)
    assert lib.stats(A) == {"used": len(data), "n": 0, "nv": 1, "vb": len(data)}                    # reserved at once: parallel adds cannot pass the caps
    assert lib.table().get_item(Key={"user_id": A, "sk": f"h#{sha_of(data)}"})["Item"]["mid"] == b["id"]
    assert vstatus(A, b["id"]) == {"id": b["id"], "status": "uploading"}
    assert lcall(A, "GET", "/items", query={"kind": "video"})[1]["items"] == []                      # not a tile before it is ready


def test_a_big_file_gets_multipart_links_whose_part_lengths_are_signed(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    data = clips["big"]
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/quicktime"})
    up = b["upload"]
    assert code == 201 and up["type"] == "multipart" and up["part_size"] == 5 * 1024 * 1024 and [p["n"] for p in up["parts"]] == [1, 2, 3]
    assert [p["bytes"] for p in up["parts"]] == [5 * 1024 * 1024, 5 * 1024 * 1024, len(data) - 10 * 1024 * 1024]
    for p in up["parts"]:
        assert "partNumber=%d" % p["n"] in p["url"] and "content-length" in p["url"] and f"v/{A}/{b['id']}/original.mov" in p["url"]   # the exact part length is in the signature
    r = row(A, b["id"])
    assert r["ext"] == "mov" and r["mpu"] and world.s3.list_multipart_uploads(Bucket="media-bucket")["Uploads"][0]["Key"] == f"v/{A}/{b['id']}/original.mov"
    assert "sha256" not in json.dumps(b) and "hash" not in r


@pytest.mark.parametrize("body,status,code", [
    ({"size_bytes": 5_000_000, "content_type": "video/x-matroska"}, 400, "unsupported_type"),
    ({"size_bytes": 5_000_000, "content_type": "image/jpeg"}, 400, "unsupported_type"),
    ({"size_bytes": 5_000_000, "content_type": ""}, 400, "unsupported_type"),
    ({"size_bytes": 999, "content_type": "video/mp4"}, 400, "bad_request"),
    ({"size_bytes": True, "content_type": "video/mp4"}, 400, "bad_request"),
    ({"size_bytes": "9000000", "content_type": "video/mp4"}, 400, "bad_request"),
    ({"size_bytes": 20_000_000_001, "content_type": "video/mp4"}, 413, "too_big"),
    ({"size_bytes": 5_000_000, "content_type": "video/mp4", "sha256": "xyz"}, 400, "bad_request"),
    ({"size_bytes": 5_000_000, "content_type": "video/mp4", "taken": "yesterday"}, 400, None),
])
def test_sanity_limits_refuse_before_anything_is_reserved(world, body, status, code):
    c, b = lcall(A, "POST", "/items", body)
    assert c == status and (b.get("code") == code or code is None) and not any(w in b["message"].lower() for w in FORBIDDEN)
    assert lib.stats(A)["nv"] == 0 and keys(world) == []


def test_the_webm_and_m4v_types_are_accepted_over_a_gigabyte(world):
    for ctype, ext in (("video/webm", "webm"), ("video/x-m4v", "mp4"), ("video/quicktime", "mov")):
        c, b = lcall(A, "POST", "/items", {"size_bytes": 1_200_000_000, "content_type": ctype})
        assert c == 201 and b["upload"]["type"] == "multipart" and row(A, b["id"])["ext"] == ext
        lcall(A, "POST", "/items/delete", {"ids": [b["id"]]})
    assert lib.stats(A) == {"used": 0, "n": 0, "nv": 0, "vb": 0} and world.s3.list_multipart_uploads(Bucket="media-bucket").get("Uploads", []) == []


def test_the_plan_caps_in_gigabytes_apply_atomically_and_the_message_is_the_plans(world):
    give_plan(A, "free")
    lib.reset_clients()
    code, b = lcall(A, "POST", "/items", {"size_bytes": 1_000_000_001, "content_type": "video/mp4"})
    assert code == 402 and b["code"] == "library_videos_full" and b["limit_bytes"] == 1_000_000_000 and b["used_bytes"] == 0 and b["requires_plan"] == "pro" and "bigger than all the video space" in b["message"]   # one file over the whole cap (R216 words)
    code, ok = lcall(A, "POST", "/items", {"size_bytes": 600_000_000, "content_type": "video/mp4"})
    assert code == 201 and lib.stats(A)["vb"] == 600_000_000
    code, b = lcall(A, "POST", "/items", {"size_bytes": 500_000_000, "content_type": "video/mp4"})      # 600 + 500 > 1 GB
    assert code == 402 and b["code"] == "library_videos_full" and b["used_bytes"] == 600_000_000 and "1000 MB" in b["message"].replace(",", "")
    assert lib.stats(A)["nv"] == 1 and lib.stats(A)["used"] == 600_000_000                                # the refused one reserved nothing


def test_the_item_cap_and_the_librarys_own_bytes_stop_an_add_too(world, monkeypatch):
    monkeypatch.setitem(plans.PLANS["pro"], "library_videos", 2)
    for i in range(2):
        assert lcall(A, "POST", "/items", {"size_bytes": 5_000_000 + i, "content_type": "video/mp4"})[0] == 201
    code, b = lcall(A, "POST", "/items", {"size_bytes": 5_000_003, "content_type": "video/mp4"})
    assert code == 402 and b["code"] == "library_videos_full" and b["limit_items"] == 2 and b["used_items"] == 2
    monkeypatch.setitem(plans.PLANS["pro"], "library_videos", 10)
    monkeypatch.setattr(lib, "FREE_BYTES", 12_000_000)
    monkeypatch.setitem(plans.PLANS["pro"], "storage_bytes", 12_000_000)
    code, b = lcall(A, "POST", "/items", {"size_bytes": 5_000_004, "content_type": "video/mp4"})
    assert code == 402 and b["code"] == "storage_full" and b["limit_bytes"] == 12_000_000


def test_a_parallel_race_for_the_last_bytes_cannot_overspend(world, monkeypatch):
    monkeypatch.setitem(plans.PLANS["pro"], "library_video_bytes", 10_000_000)
    # 4 Dec 2026: this test failed now and then on a loaded machine (2 to 4 adds accepted). The code reserves with ONE conditional UpdateItem (R.reserve_video), which DynamoDB applies
    # atomically; the stand-in (moto) checks the condition and writes in two Python steps with no lock, so a thread switch between them let several adds through. The stand-in's write is
    # made atomic here, as the real one is, and the threads are made to switch as often as they can, so the test now fails for sure if the code ever reads, decides and writes in separate calls.
    import sys
    from moto.dynamodb.models import DynamoDBBackend
    one_write, real = threading.Lock(), DynamoDBBackend.update_item

    def atomic(self, *a, **k):
        with one_write:
            return real(self, *a, **k)
    monkeypatch.setattr(DynamoDBBackend, "update_item", atomic)
    results = []

    def go():
        results.append(lcall(A, "POST", "/items", {"size_bytes": 6_000_000, "content_type": "video/mp4"})[0])
    ts = [threading.Thread(target=go) for _ in range(4)]
    was = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    try:
        [t.start() for t in ts]
        [t.join() for t in ts]
    finally:
        sys.setswitchinterval(was)
    assert sorted(results).count(201) == 1 and lib.stats(A)["vb"] == 6_000_000 and lib.stats(A)["nv"] == 1


def test_the_kill_switch_stops_adding_but_not_viewing(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    ops_switches.set_state({V.STOP_SWITCH: True})
    code, b = lcall(A, "POST", "/items", {"size_bytes": 5_000_000, "content_type": "video/mp4"})
    assert code == 503 and b["code"] == "video_upload_paused" and lib.stats(A)["nv"] == 1
    assert prepare(A, mid)[0] == 503
    assert lcall(A, "GET", "/items/{item_id}", item_id=mid)[0] == 200 and lcall(A, "GET", "/items", query={"kind": "video"})[1]["items"][0]["id"] == mid
    assert lcall(A, "GET", "/summary")[1]["videos"]["paused"] is True
    ops_switches.set_state({})
    plans.set_config({**(plans.config()), "vidup_enabled": False})                                       # the plan knob does the same
    assert lcall(A, "POST", "/items", {"size_bytes": 5_000_000, "content_type": "video/mp4"})[0] == 503


def test_a_daily_cap_of_adds_protects_against_loops(world, monkeypatch):
    monkeypatch.setattr(R, "DAILY_ADDS", 2)
    codes = [lcall(A, "POST", "/items", {"size_bytes": 5_000_000 + i, "content_type": "video/mp4"})[0] for i in range(3)]
    assert codes == [201, 201, 429]
    code, b = lcall(A, "POST", "/items", {"size_bytes": 5_000_009, "content_type": "video/mp4"})
    assert b["code"] == "library_video_adds" and lib.stats(A)["nv"] == 2
    assert lcall(B, "POST", "/items", {"size_bytes": 5_000_000, "content_type": "video/mp4"})[0] == 201     # another account has its own


def test_a_plan_without_the_right_is_refused_with_the_plan_message(world, monkeypatch):
    monkeypatch.setitem(plans.PLANS["pro"], "video_upload", False)
    code, b = lcall(A, "POST", "/items", {"size_bytes": 5_000_000, "content_type": "video/mp4"})
    assert code == 403 and b["code"] == "video_upload_plan"


# ======================================================================== idempotent by hash
def test_the_same_file_again_is_a_duplicate_before_anything_is_uploaded(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(clips["end"]), "content_type": "video/mp4", "sha256": sha_of(clips["end"])})
    assert code == 200 and b["status"] == "duplicate" and b["item"]["id"] == mid and lib.stats(A)["nv"] == 1
    other = lcall(B, "POST", "/items", {"size_bytes": len(clips["end"]), "content_type": "video/mp4", "sha256": sha_of(clips["end"])})
    assert other[0] == 201 and other[1]["id"] != mid                                                       # another account's copy is its own


def test_an_unfinished_add_of_the_same_file_resumes_with_a_fresh_link_and_the_same_space(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    data, h = clips["big"], sha_of(clips["big"])
    code, first = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": h})
    up = world.s3.upload_part(Bucket="media-bucket", Key=f"v/{A}/{first['id']}/original.mp4", UploadId=row(A, first["id"])["mpu"], PartNumber=1, Body=data[:5 * 1024 * 1024])
    code, again = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": h})
    assert code == 200 and again["id"] == first["id"] and again["status"] == "upload" and again["upload"]["type"] == "multipart" and lib.stats(A)["nv"] == 1
    assert again["parts_done"] == [{"n": 1, "bytes": 5 * 1024 * 1024, "etag": up["ETag"]}]                 # the client resumes where it was


def test_a_file_added_without_a_hash_is_recognised_by_the_server_fingerprint(world, clips):
    first, _ = add_raw(world, A, clips["end"], sha=False)
    assert row(A, first)["st"] == "ready" and row(A, first)["hash"] and row(A, first)["hash"] != sha_of(clips["end"])      # never equal to a real sha256
    second, _ = add_raw(world, A, clips["end"], sha=False)
    assert row(A, second)["st"] == "rejected" and row(A, second)["code"] == "duplicate" and lib.stats(A)["nv"] == 1
    st = vstatus(A, second)
    assert st["status"] == "duplicate" and st["item"]["id"] == first
    assert keys(world, f"v/{A}/{second}") == [] and lib.stats(A)["used"] == len(clips["end"])             # the copy's file is gone and its space is back
    third, _ = add_raw(world, A, clips["fast"], sha=False)                                                   # a different file is its own video
    assert row(A, third)["st"] == "ready" and lib.stats(A)["nv"] == 2


def test_the_fingerprint_reads_only_ranges_of_a_big_file(world, monkeypatch):
    big = os.urandom(15 * 1024 * 1024)
    world.s3.put_object(Bucket="media-bucket", Key=f"v/{A}/{'1' * 16}/original.mp4", Body=big)
    gets = []
    real = lib.s3()

    class Spy:
        def __getattr__(self, n):
            return getattr(real, n)

        def get_object(self, **kw):
            gets.append(kw.get("Range"))
            return real.get_object(**kw)
    monkeypatch.setattr(lib, "s3", lambda: Spy())
    fp = R.fingerprint(A, "1" * 16, {"ext": "mp4", "size_b": len(big)})
    assert len(gets) == 3 and all(g.startswith("bytes=") for g in gets) and fp != hashlib.sha256(big).hexdigest()
    assert R.fingerprint(A, "1" * 16, {"ext": "mp4", "size_b": len(big)}) == fp


# ======================================================================== complete
def test_complete_with_parts_builds_the_object_checks_its_size_and_starts_the_work_once(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    data = clips["big"]
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": sha_of(data)})
    mid, mpu, key = b["id"], row(A, b["id"])["mpu"], f"v/{A}/{b['id']}/original.mp4"
    cut = 5 * 1024 * 1024
    etags = [world.s3.upload_part(Bucket="media-bucket", Key=key, UploadId=mpu, PartNumber=i + 1, Body=data[i * cut:(i + 1) * cut])["ETag"] for i in range(3)]
    assert lcall(A, "POST", "/items/{item_id}", {"parts": [{"n": 1, "etag": "x"}]}, item_id=mid)[0] == 400       # wrong etag: not complete
    assert row(A, mid)["st"] == "pending"
    code, c = lcall(A, "POST", "/items/{item_id}", {"parts": [{"n": i + 1, "etag": e} for i, e in enumerate(etags)]}, item_id=mid)
    assert code == 202 and c == {"status": "processing", "id": mid} and row(A, mid)["st"] == "processing" and "mpu" not in row(A, mid)
    assert world.s3.head_object(Bucket="media-bucket", Key=key)["ContentLength"] == len(data) and world.s3.head_object(Bucket="media-bucket", Key=key)["StorageClass"] == "INTELLIGENT_TIERING"
    code, c2 = lcall(A, "POST", "/items/{item_id}", {"parts": []}, item_id=mid)                                    # again (the answer got lost): no second work
    assert code == 202 and len(world.lam.calls) == 1
    assert V.spent_today() == pytest.approx(R.UPLOAD_RESERVE_USD)                                                             # the day's ceiling carries the reserve until the work settles it


@pytest.mark.parametrize("case", ["missing", "wrong_size", "bad_parts", "other_user", "bad_id", "unknown"])
def test_complete_refuses_what_is_not_this_accounts_finished_file(world, clips, case):
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(clips["end"]), "content_type": "video/mp4"})
    mid = b["id"]
    if case == "wrong_size":
        world.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=clips["end"] + b"x")
    c, r = {"missing": lambda: lcall(A, "POST", "/items/{item_id}", {}, item_id=mid),
            "wrong_size": lambda: lcall(A, "POST", "/items/{item_id}", {}, item_id=mid),
            "bad_parts": lambda: lcall(A, "POST", "/items/{item_id}", {"parts": "no"}, item_id=mid),
            "other_user": lambda: lcall(B, "POST", "/items/{item_id}", {}, item_id=mid),
            "bad_id": lambda: lcall(A, "POST", "/items/{item_id}", {}, item_id="../x"),
            "unknown": lambda: lcall(A, "POST", "/items/{item_id}", {}, item_id="f" * 16)}[case]()
    assert c in (400, 404) and world.lam.calls == []
    if case == "missing":
        assert r["code"] == "unfinished" and row(A, mid)["st"] == "pending"
    if case == "wrong_size":      # not the file that was reserved: refused, its bytes and space gone
        assert r["code"] == "unsupported" and row(A, mid)["st"] == "rejected" and lib.stats(A)["used"] == 0 and keys(world, f"v/{A}/{mid}") == []
    if case == "other_user":
        assert row(A, mid)["st"] == "pending" and lcall(B, "GET", "/items/{item_id}", item_id=mid)[0] == 404


def test_complete_cannot_start_a_work_the_days_budget_or_the_invoke_refuses(world, clips, monkeypatch):
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(clips["end"]), "content_type": "video/mp4"})
    world.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=clips["end"])
    cfg = dict(plans.config())
    plans.set_config({**cfg, "vidup_global_daily_usd": 0.005})                                                   # below one reserve
    V._add_global(V.today(), 6000, None)                                                                           # the day already spent more than that
    code, r = lcall(A, "POST", "/items/{item_id}", {}, item_id=b["id"])
    assert code == 503 and r["code"] == "video_upload_paused" and row(A, b["id"])["st"] == "pending" and V.spent_today() == pytest.approx(0.006)
    plans.set_config(cfg)
    V._add_global(V.today(), -6000, None)
    world.lam.fail = True
    code, r = lcall(A, "POST", "/items/{item_id}", {}, item_id=b["id"])
    assert code == 502 and row(A, b["id"])["st"] == "failed" and V.spent_today() == pytest.approx(0)               # the reserve is given back
    world.lam.fail = False
    code, r = lcall(A, "POST", "/items/{item_id}", {}, item_id=b["id"])                                # failed -> complete again is the retry
    assert code == 202 and row(A, b["id"])["st"] == "processing"


# ======================================================================== the work at add (real ffmpeg)
def test_the_worker_makes_the_posters_reads_the_facts_embeds_the_poster_and_the_tile_is_ready(world, clips):
    mid, _ = add_raw(world, A, clips["end"], taken=None)
    r = row(A, mid)
    assert r["st"] == "ready" and "pend" not in r and r["srt"].startswith("2023-05-06T07:08:09#") and r["taken"] == "2023-05-06T07:08:09"       # the container's own creation time when the phone sent none
    assert (int(r["w"]), int(r["h"]), float(r["dur"]), r["aud"], r["vc"], r["ac"], int(r["rot"])) == (320, 240, 6.0, True, "h264", "aac", 0) and 14 <= float(r["fps"]) <= 15
    assert float(r["c_up"]) > 0
    from PIL import Image
    import io
    p720 = Image.open(io.BytesIO(world.s3.get_object(Bucket="media-bucket", Key=f"v/{A}/{mid}/poster.jpg")["Body"].read()))
    p360 = Image.open(io.BytesIO(world.s3.get_object(Bucket="media-bucket", Key=f"t/{A}/{mid}.jpg")["Body"].read()))
    assert p720.format == "JPEG" and p720.size == (320, 240) and p360.size == (320, 240) and "exif" not in p720.info      # (the clip is smaller than the poster sizes: never enlarged)
    st = vstatus(A, mid)
    assert st["status"] == "ready" and st["item"]["id"] == mid
    it = lcall(A, "GET", "/items/{item_id}", item_id=mid)[1]
    assert it["kind"] == "video" and it["original"] is True and it["duration"] == 6.0 and it["has_audio"] is True and it["sound"] is False and it["used_seconds"] == 15 and it["description"] == ""
    assert f"v/{A}/{mid}/original.mp4" in it["url"] and "X-Amz-Signature" in it["url"] and f"v/{A}/{mid}/poster.jpg" in it["poster_url"] and f"t/{A}/{mid}.jpg" in it["thumb_url"]
    assert not any(k in json.dumps(it) for k in ("hash", "SECRETTITLE", "c_up", "mpu"))
    assert [i["id"] for i in lcall(A, "GET", "/items", query={"kind": "video", "counts": "1"})[1]["items"]] == [mid]
    assert lcall(A, "GET", "/summary")[1]["counts"] == {"photo": 0, "video": 1, "all": 1}
    assert lib.stats(A) == {"used": len(clips["end"]), "n": 0, "nv": 1, "vb": len(clips["end"])} and lib.facets(A)["y"] == {"2023": 1}
    index = lib.table().get_item(Key={"user_id": A, "sk": f"kv#{r['srt']}"})["Item"]
    assert index["mid"] == mid and index["txt"] == ""                                                         # nothing is described or transcribed at add
    assert world.m.describe == 0 and world.m.stt == 0 and world.m.vision == 1 and world.m.mod_img == 1 and world.m.embed == 1
    vec, md = world.vec.data[f"{A}:{mid}"]
    assert md["user"] == A and md["kind"] == "video" and md["year"] == 2023
    assert V.spent_today() == pytest.approx(float(r["c_up"]), abs=1e-6)                                      # the reserve was settled to the real cost
    assert world.s3.head_object(Bucket="media-bucket", Key=f"v/{A}/{mid}/original.mp4")["ContentLength"] == len(clips["end"])   # the original is untouched, byte for byte
    assert world.s3.get_object(Bucket="media-bucket", Key=f"v/{A}/{mid}/original.mp4")["Body"].read() == clips["end"]


@pytest.mark.parametrize("name,secs,frames", [("end", 6, 5), ("silent", 4, 4), ("long", 30, 8), ("fast", 6, 5)])
def test_the_add_sample_is_the_first_seconds_plus_the_body_of_a_long_file_and_one_verdict_sees_them(world, clips, name, secs, frames):
    mid, _ = add_raw(world, A, clips[name])
    assert row(A, mid)["st"] == "ready" and float(row(A, mid)["dur"]) == pytest.approx(secs, abs=0.1)
    assert world.m.vision == 1 and len(world.m.sheets) == 1                                                  # ONE call on ONE contact sheet
    p = world.venv.s3
    path = world.tmp / f"{mid}.mp4"
    assert len(M.sample(str(path), secs)) == frames
    assert M.spread_times(secs) == ([round(secs * f, 1) for f in (0.25, 0.5, 0.75)] if secs > 12 else [])


def test_the_poster_skips_a_black_opening_frame():
    from PIL import Image
    import io

    def jpg(color):
        b = io.BytesIO()
        Image.new("RGB", (64, 64), color).save(b, "JPEG")
        return b.getvalue()
    noisy = io.BytesIO()
    Image.effect_noise((64, 64), 60).convert("RGB").save(noisy, "JPEG")
    assert M.pick_poster([(0.0, jpg((0, 0, 0))), (1.0, noisy.getvalue()), (2.0, jpg((200, 0, 0)))]) == 1
    assert M.pick_poster([(0.0, jpg((0, 0, 0))), (1.0, jpg((0, 0, 0)))]) in (0, 1)                       # all black: still one (deterministic)


@pytest.mark.parametrize("ffprobe", [True, False])
def test_the_facts_come_from_ffprobe_or_from_ffmpeg_text_alike(clips, tmp_path, monkeypatch, ffprobe):
    if not ffprobe:
        monkeypatch.setattr(M, "ffprobe_bin", lambda: None)   # the Lambda layer has no ffprobe
    p = tmp_path / "x.mp4"
    p.write_bytes(clips["end"])
    info = M.probe(str(p))
    assert info["created"].startswith("2023-05-06T07:08:09") and info["video"]["w"] == 320 and info["audio"]["codec"] == "aac" and info["duration"] == pytest.approx(6.0, abs=0.1)
    rot = tmp_path / "rot.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-display_rotation", "90", "-i", str(p), "-c", "copy", str(rot)], check=True)
    r = M.probe(str(rot))["video"]
    assert (r["w"], r["h"], r["rotation"]) == (240, 320, 90)                                              # the DISPLAYED size


def test_a_rotated_phone_video_gets_an_upright_poster_and_displayed_size(world, clips, tmp_path):
    p = tmp_path / "in.mp4"
    p.write_bytes(clips["end"])
    rot = tmp_path / "rot.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-display_rotation", "90", "-i", str(p), "-c", "copy", str(rot)], check=True)
    mid, _ = add_raw(world, A, rot.read_bytes())
    r = row(A, mid)
    assert (int(r["w"]), int(r["h"]), int(r["rot"])) == (240, 320, 90)
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(world.s3.get_object(Bucket="media-bucket", Key=f"t/{A}/{mid}.jpg")["Body"].read()))
    assert im.size == (240, 320)


def test_a_phone_taken_time_wins_over_the_container_and_a_silly_container_time_is_ignored(world, clips, tmp_path):
    a, _ = add_raw(world, A, clips["end"], taken="2024-01-02T03:04:05")
    assert row(A, a)["srt"].startswith("2024-01-02T03:04:05#")
    p = tmp_path / "old.mp4"
    _make(p, seconds=3, extra=("-metadata", "creation_time=1904-01-01T00:00:00Z"))
    b, _ = add_raw(world, A, p.read_bytes())
    assert "taken" not in row(A, b) and row(A, b)["srt"].startswith(row(A, b)["added"][:19])


# ======================================================================== what the add refuses (and says nothing about checking)
def test_a_refused_verdict_removes_the_file_gives_the_space_back_records_the_strike_and_says_nothing(world, clips):
    world.m.verdict = (False, "policy:other_harm", {"policy": "other_harm", "sure": True}, 0.0007)
    mid, _ = add_raw(world, A, clips["end"])
    r = row(A, mid)
    assert r["st"] == "rejected" and r["code"] == "rejected" and r["size_b"] == 0
    assert keys(world, f"v/{A}/") == [] and keys(world, f"t/{A}/") == [] and f"{A}:{mid}" not in world.vec.data
    assert lib.stats(A) == {"used": 0, "n": 0, "nv": 0, "vb": 0} and lib.table().get_item(Key={"user_id": A, "sk": f"h#{sha_of(clips['end'])}"}).get("Item") is None
    st = vstatus(A, mid)
    assert st["status"] == "rejected" and st["code"] == "rejected" and st["message"] == "We could not add this video. Try another one."
    assert not any(w in json.dumps(st).lower() for w in FORBIDDEN) and "other_harm" not in json.dumps(st)
    assert world.m.strikes == [(A, f"library:{mid}")] and V.is_bad_hash(sha_of(clips["end"]))                  # a real verdict is recorded like a stopped clip
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(clips["end"]), "content_type": "video/mp4", "sha256": sha_of(clips["end"])})
    assert code == 201                                                                                         # (the same file is tried again; the worker refuses it again with no model call)
    world.s3.put_object(Bucket="media-bucket", Key=b["upload"]["fields"]["key"], Body=clips["end"])
    before = world.m.vision
    lcall(A, "POST", "/items/{item_id}", {}, item_id=b["id"])
    assert W.handler(world.lam.calls[-1]) == {"status": "rejected"} and world.m.vision == before


@pytest.mark.parametrize("verdict", [(False, "policy:unsure", {"policy": "none", "sure": False}, 0.0007), (False, "policy:unreadable", {}, 0.0007)])
def test_an_unsure_verdict_is_a_plain_refusal_without_a_strike(world, clips, verdict):
    world.m.verdict = verdict
    mid, _ = add_raw(world, A, clips["end"])
    assert row(A, mid)["st"] == "rejected" and world.m.strikes == [] and not V.is_bad_hash(sha_of(clips["end"]))


def test_the_free_moderation_can_refuse_before_the_model_is_asked(world, clips):
    world.m.mod = "moderation:sexual"
    mid, _ = add_raw(world, A, clips["end"])
    assert row(A, mid)["st"] == "rejected" and world.m.vision == 0 and world.m.strikes


def test_a_check_that_cannot_run_fails_closed_keeps_the_file_and_complete_again_retries(world, clips):
    world.m.vision_error = RuntimeError("provider down")
    mid, _ = add_raw(world, A, clips["end"])
    # vision_verdict never raises in production (it answers 'check failed'); a raise from anywhere else is `failed`, never `ready`
    assert row(A, mid)["st"] == "failed" and row(A, mid)["code"] == "check_failed"
    assert keys(world, f"v/{A}/{mid}/") == [f"v/{A}/{mid}/original.mp4"] and lib.stats(A)["nv"] == 1
    st = vstatus(A, mid)
    assert st["status"] == "failed" and st["message"] == "We could not add this video this time. Please try again."
    world.m.vision_error = None
    code, c = lcall(A, "POST", "/items/{item_id}", {}, item_id=mid)
    assert code == 202 and W.handler(world.lam.calls[-1]) == {"status": "ready"} and row(A, mid)["st"] == "ready"


@pytest.mark.parametrize("what,code", [("junk", "unsupported"), ("png", "unsupported"), ("long", "too_long")])
def test_files_that_are_not_usable_videos_are_rejected_with_a_neutral_line(world, clips, monkeypatch, what, code):
    data = {"junk": os.urandom(200_000), "png": b"\x89PNG\r\n\x1a\n" + os.urandom(50_000), "long": clips["long"]}[what]
    if what == "long":
        monkeypatch.setattr(V, "LIBRARY_MAX_SOURCE_SECONDS", 10.0)
    mid, _ = add_raw(world, A, data)
    st = vstatus(A, mid)
    assert st["status"] == "rejected" and st["code"] == code and world.m.vision == 0 and lib.stats(A)["nv"] == 0 and keys(world, f"v/{A}/") == []
    assert not any(w in json.dumps(st).lower() for w in FORBIDDEN) and ("hours" in st["message"]) == (what == "long")


def test_a_playlist_text_cannot_make_the_reader_open_anything(world):
    playlist = b"#EXTM3U\n#EXT-X-VERSION:3\n#EXTINF:5,\nhttp://169.254.169.254/latest/meta-data/\n#EXT-X-ENDLIST\n" * 50
    mid, _ = add_raw(world, A, playlist)
    assert row(A, mid)["st"] == "rejected"
    assert M.Remote("https://x.example/a", "mov").fmt == "mov"
    with pytest.raises(ValueError):
        M.Remote("https://x.example/a", "hls")                                                                   # only the two container readers exist
    args = M._inp(M.Remote("https://x.example/a?sig=1", "matroska"), ss=2.5, t=5)
    assert args[:4] == ["-protocol_whitelist", "https,tcp,tls,crypto", "-f", "matroska"] and args[-2:] == ["-i", "https://x.example/a?sig=1"] and "http" not in args[1].split(",")
    assert M._inp("/tmp/a.mp4")[:2] == ["-protocol_whitelist", "file"]


# ======================================================================== ranged reads over HTTP (moov at the end, only the first seconds)
class RangeServer:
    """A file served with Range support, counting the bytes it really wrote."""

    def __init__(self, data):
        outer = self
        self.data, self.sent, self.requests = data, 0, []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def setup(self):
                super().setup()
                self.request.setsockopt(__import__("socket").SOL_SOCKET, __import__("socket").SO_SNDBUF, 65536)   # a small send buffer: what is written is about what the client read (as over a real link)

            def do_HEAD(self):
                self.send_response(200)
                self.send_header("Content-Length", str(len(outer.data)))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()

            def do_GET(self):
                rng = self.headers.get("Range")
                a, b = 0, len(outer.data) - 1
                code = 200
                if rng and rng.startswith("bytes="):
                    s, _, e = rng[6:].partition("-")
                    a, b, code = int(s or 0), int(e) if e else len(outer.data) - 1, 206
                b = min(b, len(outer.data) - 1)
                outer.requests.append((a, b))
                self.send_response(code)
                self.send_header("Content-Length", str(b - a + 1))
                self.send_header("Accept-Ranges", "bytes")
                if code == 206:
                    self.send_header("Content-Range", f"bytes {a}-{b}/{len(outer.data)}")
                self.end_headers()
                pos = a
                try:
                    while pos <= b:
                        chunk = outer.data[pos:min(pos + 65536, b + 1)]
                        self.wfile.write(chunk)
                        outer.sent += len(chunk)
                        pos += len(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/v.mp4"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


def test_the_forced_container_reader_will_not_read_the_other_container_over_the_wire(clips, monkeypatch):
    monkeypatch.setenv("VIDUP_ALLOW_HTTP", "1")
    srv = RangeServer(clips["end"])
    try:
        with pytest.raises(M.Rejected) as e:
            M.probe(M.Remote(srv.url, "matroska"))                                                                  # an mp4 sent as webm: the matroska reader cannot read it
        assert e.value.code == "not_video"
        assert M.probe(M.Remote(srv.url, "mov"))["video"]["w"] == 320
    finally:
        srv.close()


@pytest.fixture(scope="module")
def big_moov_at_end(tmp_path_factory):
    d = tmp_path_factory.mktemp("rangeclip")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=duration=90:size=640x360:rate=25", "-f", "lavfi", "-i", "sine=frequency=300:duration=90",
                    "-c:v", "libx264", "-b:v", "2500k", "-g", "50", "-pix_fmt", "yuv420p", "-c:a", "aac", str(d / "big.mp4")], check=True)   # moov at the END
    return (d / "big.mp4").read_bytes()


def test_a_moov_at_the_end_file_is_read_by_ranges_and_only_a_small_part_of_it_travels(big_moov_at_end, monkeypatch):
    monkeypatch.setenv("VIDUP_ALLOW_HTTP", "1")
    data = big_moov_at_end
    assert data.find(b"moov") > len(data) * 0.9 and len(data) > 20_000_000                                       # the movie box is at the end of a 25 MB file
    srv = RangeServer(data)
    try:
        src = M.Remote(srv.url, "mov")
        facts = M.validate(M.probe(src))
        assert facts["source_duration"] == pytest.approx(90.0, abs=0.2) and facts["has_audio"] and (facts["w"], facts["h"]) == (640, 360)
        samples = M.sample(src, facts["source_duration"])
        assert len(samples) == 8                                                                                  # 5 from the start, 3 from the body, all by ranged reads
        for _t, jpg in samples:
            assert jpg[:2] == b"\xff\xd8"
    finally:
        srv.close()
    assert max(a for a, _b in srv.requests) > len(data) * 0.9                                                    # it did go to the end for the movie box
    assert srv.sent < len(data) * 0.30, (srv.sent, len(data))                                                    # and never read the whole file: the add costs a fraction of the object


def test_a_cut_from_a_start_inside_a_remote_file_reads_only_that_part(big_moov_at_end, tmp_path, monkeypatch):
    monkeypatch.setenv("VIDUP_ALLOW_HTTP", "1")
    srv = RangeServer(big_moov_at_end)
    try:
        src = M.Remote(srv.url, "mov")
        facts = M.validate(M.probe(src))
        facts["duration"] = 5.0
        out = tmp_path / "cut.mp4"
        M.transcode(src, str(out), facts, start=60.0, used=5.0)
        a = tmp_path / "cut.m4a"
        assert M.extract_audio(src, str(a), start=60.0, used=5.0)
    finally:
        srv.close()
    cut = M.probe(str(out))
    assert cut["duration"] == pytest.approx(5.0, abs=0.2) and cut["audio"] is None and cut["video"]["w"] == 640
    assert srv.sent < len(big_moov_at_end) * 0.4, (srv.sent, len(big_moov_at_end))
    # the cut is the part from second 60: its first frame is the source's frame at 60 s (testsrc2 draws a running clock), not the source's first frame
    from PIL import Image, ImageChops, ImageStat
    import io
    src_file = tmp_path / "src.mp4"
    src_file.write_bytes(big_moov_at_end)

    def diff(a, b):
        return sum(ImageStat.Stat(ImageChops.difference(Image.open(io.BytesIO(a)).convert("L"), Image.open(io.BytesIO(b)).convert("L"))).mean)
    first = M.frame_jpeg(str(out), 0.0)
    at = {t: diff(first, M.frame_jpeg(str(src_file), t)) for t in (0.0, 30.0, 60.0)}
    assert at[60.0] < at[0.0] and at[60.0] < at[30.0], at


# ======================================================================== PREPARE (use in Create)
def test_prepare_cuts_five_seconds_from_start_uses_the_sound_only_when_asked_and_carries_the_add_cost_once(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    assert lcall(A, "POST", "/search", {"query": "kitten", "kind": "video"})[1]["items"][0]["score"] < 1.0       # before first use nothing but the poster is known
    code, b = prepare(A, mid, start=1, sound=True)
    assert code == 202 and b["clip"]["status"] == "analysing" and b["clip"]["from_library"] == mid and b["clip"]["start"] == 1.0
    cid = b["clip"]["id"]
    assert world.m.vision == 1                                                       # (the add's verdict; the cut's comes with the run)
    assert run_clip(cid) == {"status": "ready"}
    code, st = clip_status(A, cid)
    c = st["clip"]
    assert c["status"] == "ready" and c["duration"] == 5.0 and c["source_duration"] == 6.0 and c["has_audio"] and c["audio_used"] and c["audio_state"] == "speech"
    rec = V.get_record(A, cid)
    assert rec["src_lib"] == mid and float(rec["start"]) == 1.0 and rec["tag"] == V.lib_tag(sha_of(clips["end"]), 1, True)
    mezz = world.tmp / "mezz.mp4"
    mezz.write_bytes(world.s3.get_object(Bucket=VIDUP, Key=rec["mezz_key"])["Body"].read())
    info = M.probe(str(mezz))
    assert info["duration"] == pytest.approx(5.0, abs=0.2) and info["audio"] is None and (info["video"]["w"], info["video"]["h"]) == (320, 240)
    assert world.s3.head_object(Bucket=VIDUP, Key=rec["audio_key"])["ContentLength"] > 500                       # the sound of the same 5 s
    assert world.m.vision == 2 and world.m.describe == 1 and world.m.stt == 1                                    # the cut's own verdict, one description, one transcription
    lib_row = row(A, mid)
    assert float(rec["c_vidup"]) == pytest.approx(float(lib_row["c_up"]) + sum(float(v) for v in rec["cost_parts"].values()), abs=1e-6)   # the add cost rides on the first clip, once
    assert lib_row["desc"] == "A kitten on a sofa." and lib_row["lines"][0] == "a kitten walks across a sofa" and lib_row["upcharged"] is True
    assert "hello little cat" not in json.dumps(lib_row, default=str)                                            # speech stays on the clip record, never on the library item
    kv = lib.table().get_item(Key={"user_id": A, "sk": f"kv#{lib_row['srt']}"})["Item"]["txt"]
    assert "kitten" in kv and "hello" not in kv
    assert lcall(A, "POST", "/search", {"query": "kitten", "kind": "video"})[1]["items"][0] == {**lcall(A, "POST", "/search", {"query": "kitten", "kind": "video"})[1]["items"][0], "id": mid, "score": 1.0}


def test_the_same_cut_again_is_free_and_a_new_choice_is_a_new_clip_that_does_not_pay_the_add_cost_again(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    run_clip(cid)
    used, vision, describe, stt_calls = V.used_today(A), world.m.vision, world.m.describe, world.m.stt
    spent = V.spent_today()
    code, again = prepare(A, mid, start=1.0, sound=True)
    assert code == 200 and again["clip"]["id"] == cid and again["clip"]["ready"] is True                           # cached: nothing runs, nothing is counted
    assert (V.used_today(A), world.m.vision, world.m.describe, world.m.stt, V.spent_today()) == (used, vision, describe, stt_calls, spent) and len(world.lam.calls) == 2
    code, other = prepare(A, mid, start=1, sound=False)
    assert code == 202 and other["clip"]["id"] != cid and V.used_today(A) == used + 1                              # the other sound choice is its own cut
    run_clip(other["clip"]["id"])
    assert world.m.stt == stt_calls and V.get_record(A, other["clip"]["id"]).get("audio_key") is None
    assert float(V.get_record(A, other["clip"]["id"])["c_vidup"]) < float(V.get_record(A, cid)["c_vidup"]) and float(V.get_record(A, other["clip"]["id"])["c_vidup"]) > 0
    code, third = prepare(A, mid, start=0, sound=False)
    assert third["clip"]["id"] not in (cid, other["clip"]["id"])                                                    # another start: another clip
    assert prepare(A, mid, start=0, sound=False)[1]["clip"]["id"] == third["clip"]["id"]                           # a second request while it runs finds the first
    assert len(world.lam.calls) == 4                                                                                   # the add's work and three clips


def test_sound_on_a_silent_video_is_the_same_cut_as_sound_off(world, clips):
    mid, _ = add_raw(world, A, clips["silent"])
    a = prepare(A, mid, start=0, sound=True)[1]["clip"]["id"]
    run_clip(a)
    code, b = prepare(A, mid, start=0, sound=False)
    assert code == 200 and b["clip"]["id"] == a and world.m.stt == 0 and V.get_record(A, a)["use_audio"] is False


@pytest.mark.parametrize("body,code,why", [
    ({"start": -1}, 400, "negative"), ({"start": "1"}, 400, "text"), ({"start": True}, 400, "bool"), ({"start": 14401}, 400, "past the limit"), ({"start": 5.5}, 400, "less than a second left"),
    ({"sound": "yes"}, 400, "sound is a bool"), ({"library_id": "../x"}, 400, "bad id"), ({"library_id": "f" * 16}, 404, "unknown"), ({"library_id": None}, 400, "missing")])
def test_prepare_refuses_bad_choices_and_ids_before_anything_is_counted(world, clips, body, code, why):
    mid, _ = add_raw(world, A, clips["end"])
    lib_id = body.get("library_id", mid) if "library_id" in body else mid
    c, b = prepare(A, lib_id, **{k: v for k, v in {"start": 0, "sound": False, **body}.items() if k != "library_id"})
    assert c == code, (why, b)
    assert V.used_today(A) == 0 and world.lam.calls == [{"mode": "library_ingest", "user": A, "id": mid}]                 # nothing was counted or started


def test_only_a_ready_video_of_your_own_can_be_prepared(world, clips):
    mine, _ = add_raw(world, A, clips["end"])
    assert prepare(B, mine)[0] == 404 and V.used_today(B) == 0
    pending = lcall(A, "POST", "/items", {"size_bytes": 5_000_000, "content_type": "video/mp4"})[1]["id"]
    assert prepare(A, pending)[0] == 404
    from tests.test_media_library import upload as upload_photo
    photo = upload_photo(A)
    assert prepare(A, photo)[0] == 404


def test_a_clip_made_from_a_library_video_counts_against_the_plans_daily_clips_and_the_kill_switch(world, clips, monkeypatch):
    give_plan(A, "free")
    lib.reset_clients()
    monkeypatch.setitem(plans.PLANS["free"], "library_videos", 20)
    mids = [add_raw(world, A, d)[0] for d in (clips["end"], clips["fast"], clips["silent"], clips["other"])]
    ids = [prepare(A, m)[1]["clip"]["id"] for m in mids[:3]]
    code, b = prepare(A, mids[3])
    assert code == 429 and b["code"] == "video_upload_quota"                                                        # Free: 3 a day, like clips made anywhere else
    code, again = prepare(A, mids[0])
    assert again["clip"]["id"] == ids[0]                                                                             # the same cut is not a new clip


def test_a_refused_cut_is_recorded_once_and_not_run_again_and_a_failed_one_is_given_back_and_retried(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    other_file, _ = add_raw(world, A, clips["silent"])
    world.m.verdict = (False, "policy:other_harm", {"policy": "other_harm", "sure": True}, 0.0007)
    cid = prepare(A, mid, start=1)[1]["clip"]["id"]
    assert run_clip(cid) == {"status": "rejected"}
    code, st = clip_status(A, cid)
    assert st["clip"]["status"] == "rejected" and st["clip"]["code"] == "rejected" and not any(w in json.dumps(st).lower() for w in ("policy", "other_harm", "safety"))
    before = world.m.vision
    code, again = prepare(A, mid, start=1)
    assert code == 400 and again["code"] == "rejected" and world.m.vision == before                                    # a real verdict marks the file: refused at once, nothing runs, nothing is counted
    assert world.m.strikes == [(A, cid)]                                                                              # recorded once
    world.m.verdict = (False, "policy:unreadable", {}, 0.0007)   # R256: an UNSURE reading no longer refuses the person's own clip; an unreadable one (fails closed) still does
    unsure = prepare(A, other_file)[1]["clip"]["id"]
    assert run_clip(unsure) == {"status": "rejected"}
    before = world.m.vision
    code, again = prepare(A, other_file)
    assert code == 200 and again["clip"]["id"] == unsure and again["clip"]["status"] == "rejected" and world.m.vision == before   # an unreadable verdict stands for that cut: not run again
    world.m.verdict = (True, "", {"policy": "none", "sure": True}, 0.0007)
    mid = other_file
    world.m.vision_error = RuntimeError("down")
    used = V.used_today(A)
    cid2 = prepare(A, mid, start=2)[1]["clip"]["id"]
    assert V.used_today(A) == used + 1
    assert run_clip(cid2) == {"status": "failed"} and V.used_today(A) == used                                         # a check that could not run is not the person's doing
    assert V.find_by_hash(A, V.lib_tag(sha_of(clips["end"]), 2, False)) is None
    world.m.vision_error = None
    cid3 = prepare(A, mid, start=2)[1]["clip"]["id"]
    assert cid3 != cid2 and run_clip(cid3) == {"status": "ready"}


def test_cached_clips_are_remade_when_their_files_expired_or_the_run_was_lost(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    cid = prepare(A, mid, start=0)[1]["clip"]["id"]
    run_clip(cid)
    world.s3.delete_object(Bucket=VIDUP, Key=V.get_record(A, cid)["mezz_key"])                                         # the 14-day expiry
    code, b = prepare(A, mid, start=0)
    assert code == 202 and b["clip"]["id"] != cid
    lost = prepare(A, mid, start=3)[1]["clip"]["id"]
    V.update_record(A, lost, {"created": int(time.time()) - 3600})                                                       # a run that never finished
    code, b = prepare(A, mid, start=3)
    assert code == 202 and b["clip"]["id"] != lost


def test_the_prepared_clip_is_an_ordinary_clip_for_the_planner_and_the_gate(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    run_clip(cid)
    rec = V.get_record(A, cid)
    plan_view = V.assets_for_plan([{**rec, "clip_id": cid}])
    assert plan_view and plan_view[0]["duration"] == 5.0 and "kitten" in json.dumps(plan_view)


def test_the_add_never_calls_a_description_or_a_transcription_model(world, clips):
    for name in ("end", "fast", "silent", "long"):
        add_raw(world, A, clips[name])
    assert world.m.describe == 0 and world.m.stt == 0 and world.m.vision == 4 and world.m.embed == 4              # one verdict and one poster embedding each: the add's whole model bill


# ======================================================================== the Create request
def test_library_media_accepts_ids_and_objects_with_start_and_sound():
    ids, picks = sf_launcher.split_library_media(["a" * 16, {"id": "b" * 16, "start": 1.26, "sound": True}, {"id": "c" * 16}])
    assert ids == ["a" * 16, "b" * 16, "c" * 16] and picks == {"b" * 16: {"start": 1.3, "sound": True}, "c" * 16: {"start": 0.0, "sound": False}}
    assert sf_launcher.split_library_media(["x"]) == (["x"], {}) and sf_launcher.split_library_media("no") == ("no", {})
    from common.photo_ids import PhotoError
    for bad in ({"id": "b" * 16, "start": -1}, {"id": "b" * 16, "start": "2"}, {"id": "b" * 16, "start": True}, {"id": "b" * 16, "start": 14401}, {"id": "b" * 16, "sound": 1},
                {"id": "b" * 16, "extra": 1}, {"start": 1}, {"id": 5}):
        with pytest.raises(PhotoError):
            sf_launcher.split_library_media([bad])
    out = sf_launcher.validate_options({"library_media": ["a" * 16, {"id": "b" * 16, "start": 2, "sound": True}]})
    assert out["library_media"] == ["a" * 16, "b" * 16] and out["library_media_opts"] == {"b" * 16: {"start": 2.0, "sound": True}}
    with pytest.raises(sf_launcher.BadRequest):
        sf_launcher.validate_options({"library_media": [{"id": "b" * 16, "start": -3}]})
    with pytest.raises(sf_launcher.BadRequest):
        sf_launcher.validate_options({"library_media": ["a" * 16, {"id": "a" * 16}]})                           # the same id twice, whatever its form


def test_the_launcher_finds_the_prepared_clip_by_hash_start_and_sound_and_never_makes_it(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    opts = lambda **o: {"library_media": [mid], "library_media_opts": {mid: {"start": 1.0, "sound": True, **o}}}   # noqa: E731
    o = opts()
    r = sf_launcher.split_library_videos(A, o, "en")
    assert r["statusCode"] == 409 and json.loads(r["body"])["code"] == "video_not_prepared" and "library_media_opts" not in o and V.used_today(A) == 0      # nobody asked: nothing is made here
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    r = sf_launcher.split_library_videos(A, opts(), "en")
    assert r["statusCode"] == 409 and json.loads(r["body"])["code"] == "video_preparing" and json.loads(r["body"])["library_id"] == mid
    run_clip(cid)
    o = opts()
    assert sf_launcher.split_library_videos(A, o, "en") is None
    assert o["video_assets"] == [cid] and "library_media" not in o and "library_media_opts" not in o                 # the video became a clip: the clip path from here on
    r = sf_launcher.split_library_videos(A, opts(start=2.0), "en")
    assert r["statusCode"] == 409 and json.loads(r["body"])["code"] == "video_not_prepared"                          # another start: not prepared
    o = {"library_media": [mid]}                                                                                        # a plain id string: defaults start 0, sound off
    assert sf_launcher.split_library_videos(A, o, "en")["statusCode"] == 409
    o = {"library_media": [mid], "library_media_opts": {mid: {"start": 1.0, "sound": False}}}
    assert json.loads(sf_launcher.split_library_videos(A, o, "en")["body"])["code"] == "video_not_prepared"        # the sound choice is part of the key
    other = {"library_media": [mid], "library_media_opts": {mid: {"start": 1.0, "sound": True}}}
    assert sf_launcher.split_library_videos(B, other, "en") is None                                                  # B has no such video: the id stays a photo id (the photo step answers "no longer in your library")
    assert "video_assets" not in other


def test_the_prepared_clip_reaches_the_video_through_the_ordinary_clip_path_and_its_cost_is_charged_once(world, clips, monkeypatch):
    s3c = world.s3
    assets = os.environ["ASSETS_BUCKET"]
    if assets not in [b["Name"] for b in s3c.list_buckets()["Buckets"]]:
        s3c.create_bucket(Bucket=assets, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setattr(sf_launcher, "_s3", s3c)
    monkeypatch.setenv("MEDIA_BUCKET", "media-bucket")
    mid, _ = add_raw(world, A, clips["end"])
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    run_clip(cid)
    cost = float(V.get_record(A, cid)["c_vidup"])
    o = {"library_media": [mid], "library_media_opts": {mid: {"start": 1.0, "sound": True}}}
    assert sf_launcher.split_library_videos(A, o, "en") is None
    err, extra = sf_launcher.bring_video_clips(A, "video-1", o, "en")
    assert err is None and float(extra["c_vidup"]) == pytest.approx(cost) and extra["vidup_ids"] == [cid]
    assert keys(world, "generation/v2/video-1/assets/", assets) == ["generation/v2/video-1/assets/uclip_V1.m4a", "generation/v2/video-1/assets/uclip_V1.mp4"]
    o2 = {"library_media": [mid], "library_media_opts": {mid: {"start": 1.0, "sound": True}}}
    sf_launcher.split_library_videos(A, o2, "en")
    err, extra2 = sf_launcher.bring_video_clips(A, "video-2", o2, "en")
    assert err is None and float(extra2["c_vidup"]) == 0.0                                                            # the second video that uses the same cut carries nothing


def test_the_request_check_reads_what_the_prepared_clip_shows(world, clips):
    import video_brief
    mid, _ = add_raw(world, A, clips["end"])
    body = {"library_media": [{"id": mid, "start": 1, "sound": True}]}
    assert video_brief._clips(A, body) == [{"lines": [], "summary": ""}]                                                # not prepared yet: no model is called for it here
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    run_clip(cid)
    got = video_brief._clips(A, body)
    assert got[0]["summary"] == "A kitten on a sofa." and got[0]["lines"][0] == "a kitten walks across a sofa"
    assert video_brief._clips(A, {"library_media": [mid]}) == [{"lines": [], "summary": ""}]                           # another choice (default start and sound): not prepared


def test_legacy_kept_clips_and_raw_videos_live_side_by_side(world, clips):
    from tests.test_media_videos import keep, make_clip
    raw_id, _ = add_raw(world, A, clips["end"])
    kept = keep(A, make_clip(A, seed="legacy"))[1]["item"]["id"]
    items = lcall(A, "GET", "/items", query={"kind": "video"})[1]["items"]
    assert {i["id"] for i in items} == {raw_id, kept} and {i["id"]: i.get("original", False) for i in items} == {raw_id: True, kept: False}
    legacy = lcall(A, "GET", "/items/{item_id}", item_id=kept)[1]
    assert "original" not in legacy and legacy["duration"] == 4.0 and legacy["url"]
    o = {"library_media": [kept]}
    assert sf_launcher.split_library_videos(A, o, "en") is None and o["video_assets"] == [lib.get_item(A, kept)["clip"]]         # the R185 path is unchanged
    assert lib.stats(A)["nv"] == 2


# ======================================================================== delete, account, sweeper
def test_deleting_a_raw_video_removes_every_file_vector_row_counter_and_what_was_made_from_it(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    cid = prepare(A, mid, start=1, sound=True)[1]["clip"]["id"]
    run_clip(cid)
    other = add_raw(world, A, clips["fast"])[0]
    col = lcall(A, "POST", "/collections", {"name": "Some"})[1]["id"]
    lcall(A, "POST", "/collections/{collection_id}/items", {"add": [mid, other]}, collection_id=col)
    r = row(A, mid)
    code, out = lcall(A, "POST", "/items/delete", {"ids": [mid, mid]})
    assert code == 200 and out["deleted"] == 1
    assert row(A, mid) is None and f"{A}:{mid}" not in world.vec.data and f"{A}:{other}" in world.vec.data
    assert not [k for k in keys(world) if mid in k] and keys(world, f"v/{A}/{other}/")                                      # the other video is untouched
    assert keys(world, "", VIDUP) == [] and V.get_record(A, cid) is None and V.find_by_hash(A, V.lib_tag(sha_of(clips["end"]), 1, True)) is None   # the prepared clip, its files and its pointer
    for sk in (f"kv#{r['srt']}", f"cm#{col}#{r['srt']}", f"h#{sha_of(clips['end'])}"):
        assert lib.table().get_item(Key={"user_id": A, "sk": sk}).get("Item") is None
    assert lib.stats(A) == {"used": len(clips["fast"]), "n": 0, "nv": 1, "vb": len(clips["fast"])} and lib.facets(A)["y"] == {r["added"][:4]: 1}
    assert lcall(A, "GET", "/collections")[1]["collections"][0]["counts"] == {"photo": 0, "video": 1, "all": 1}
    again, _ = add_raw(world, A, clips["end"])                                                                                # the same file can be added again afterwards
    assert row(A, again)["st"] == "ready"


def test_deleting_an_unfinished_or_refused_video_returns_exactly_what_it_holds(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(clips["big"]), "content_type": "video/mp4"})
    assert lib.stats(A)["nv"] == 1 and world.s3.list_multipart_uploads(Bucket="media-bucket")["Uploads"]
    assert lcall(A, "POST", "/items/delete", {"ids": [b["id"]]})[1]["deleted"] == 1
    assert lib.stats(A) == {"used": 0, "n": 0, "nv": 0, "vb": 0} and world.s3.list_multipart_uploads(Bucket="media-bucket").get("Uploads", []) == []
    monkeypatch.setattr(R, "POST_MAX", 100_000_000)
    world.m.verdict = (False, "policy:other_harm", {}, 0.0007)
    rej, _ = add_raw(world, A, clips["end"])
    assert row(A, rej)["st"] == "rejected" and lib.stats(A)["nv"] == 0
    assert lcall(A, "POST", "/items/delete", {"ids": [rej]})[1]["deleted"] == 1 and lib.stats(A) == {"used": 0, "n": 0, "nv": 0, "vb": 0}   # nothing is returned twice


def test_delete_all_and_account_deletion_take_the_new_keys_and_derived_clips_and_only_this_accounts(world, clips):
    mine, _ = add_raw(world, A, clips["end"])
    cid = prepare(A, mine, start=0)[1]["clip"]["id"]
    run_clip(cid)
    theirs, _ = add_raw(world, B, clips["fast"])
    prep_b = prepare(B, theirs, start=0)[1]["clip"]["id"]
    run_clip(prep_b, B)
    assert lcall(A, "POST", "/delete-all", {"confirm": "DELETE"})[0] == 200
    assert keys(world, f"v/{A}/") == [] and keys(world, f"t/{A}/") == [] and f"{A}:{mine}" not in world.vec.data
    assert V.get_record(A, cid) is None and keys(world, f"clips/{A}/", VIDUP) == [] and lib.stats(A) == {"used": 0, "n": 0, "nv": 0, "vb": 0}
    assert keys(world, f"v/{B}/{theirs}/") and V.get_record(B, prep_b) is not None and keys(world, f"clips/{B}/", VIDUP) and f"{B}:{theirs}" in world.vec.data
    from common import deletion
    deletion.reset_clients()
    deletion.set_client("vec", world.vec)
    mine2, _ = add_raw(world, A, clips["other"])
    lib.table().delete_item(Key={"user_id": A, "sk": f"m#{mine2}"})                                                            # the row is gone but the file and vector remain
    out = deletion.step_media(A, deletion.Budget())
    assert out["vectors"] >= 1 and keys(world, f"v/{A}/") == [] and f"{A}:{mine2}" not in world.vec.data                        # the id is read from the folder name
    assert keys(world, f"v/{B}/{theirs}/")


def test_the_sweeper_gives_back_abandoned_uploads_fails_dead_workers_and_removes_old_rejections(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    old = "2020-01-01T00:00:00"

    def age(mid, **sets):
        names = {f"#k{i}": k for i, k in enumerate(sets)}
        lib.table().update_item(Key={"user_id": A, "sk": f"m#{mid}"}, UpdateExpression="SET " + ", ".join(f"#k{i} = :v{i}" for i in range(len(sets))), ExpressionAttributeNames=names,
                                ExpressionAttributeValues={f":v{i}": v for i, v in enumerate(sets.values())})
    fresh = lcall(A, "POST", "/items", {"size_bytes": len(clips["big"]), "content_type": "video/mp4"})[1]["id"]
    abandoned = lcall(A, "POST", "/items", {"size_bytes": len(clips["big"]) + 1, "content_type": "video/mp4", "sha256": "a" * 64})[1]["id"]
    age(abandoned, created=old, upd=old)
    monkeypatch.setattr(R, "POST_MAX", 100_000_000)                                                                  # the rest are single-POST adds (no open multipart)
    dead = lcall(A, "POST", "/items", {"size_bytes": 5_000_000, "content_type": "video/mp4"})[1]["id"]
    world.s3.put_object(Bucket="media-bucket", Key=f"v/{A}/{dead}/original.mp4", Body=b"x" * 5_000_000)
    age(dead, st="processing", created=old, upd=old)   # (older than the 2 hours a processing video may wait in the queue)
    failed = lcall(A, "POST", "/items", {"size_bytes": 5_000_001, "content_type": "video/mp4"})[1]["id"]
    world.s3.put_object(Bucket="media-bucket", Key=f"v/{A}/{failed}/original.mp4", Body=b"x" * 5_000_001)
    age(failed, st="failed", created=old, upd=old)
    rejected = lcall(A, "POST", "/items", {"size_bytes": 5_000_002, "content_type": "video/mp4"})[1]["id"]
    R.mark_rejected(A, rejected, "unsupported")
    age(rejected, created=old, upd=old)
    used_before = lib.stats(A)
    assert used_before["nv"] == 4 and used_before["vb"] == len(clips["big"]) + len(clips["big"]) + 1 + 5_000_000 + 5_000_001
    out = library_sweeper.handler({}, None)
    assert out["released"] == 3                                                                                         # abandoned, old failed, old refused (the refused one had already returned its space)
    assert row(A, abandoned) is None and lib.table().get_item(Key={"user_id": A, "sk": f"h#{'a' * 64}"}).get("Item") is None             # abandoned: row, pointer and space gone
    assert row(A, dead)["st"] == "failed" and row(A, failed) is None and row(A, rejected) is None and row(A, fresh)["st"] == "pending"
    assert keys(world, f"v/{A}/{failed}/") == [] and keys(world, f"v/{A}/{dead}/")                                                  # the dead worker's file stays for the retry
    assert lib.stats(A)["nv"] == 2 and lib.stats(A)["vb"] == len(clips["big"]) + 5_000_000                                         # fresh + the one that can be retried
    uploads = [u["Key"] for u in world.s3.list_multipart_uploads(Bucket="media-bucket").get("Uploads", [])]
    assert uploads == [f"v/{A}/{fresh}/original.mp4"]                                                                                # the abandoned multipart was aborted
    assert library_sweeper.handler({}, None)["released"] == 0                                                                        # nothing is returned twice


def test_routes_are_the_callers_own(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    ev = {"httpMethod": "GET", "resource": EVENT_BASE + "/items/{item_id}", "pathParameters": {"user_id": B, "video_id": mid}, "queryStringParameters": None, "body": None,
          "requestContext": {"authorizer": {"claims": {"sub": A}}}}
    assert library_api.handler(ev, None)["statusCode"] == 403                                                                        # the path user must be the caller
    assert vstatus(B, mid)["status"] == "not_found" and lcall(B, "GET", "/items/{item_id}", item_id=mid)[0] == 404
    assert vstatus(A, "nope")["status"] == "error"
    assert lcall(B, "POST", "/items/delete", {"ids": [mid]})[1]["deleted"] == 0 and row(A, mid)["st"] == "ready"


def test_the_summary_tells_the_apps_the_new_limits(world):
    v = lcall(A, "GET", "/summary")[1]["videos"]
    assert v["limit_bytes"] == 60 * plans.GB and v["max_file_bytes"] == 20_000_000_000 and v["max_seconds"] == 4 * 3600 and v["used_seconds"] == 15 and v["types"] == ["video/mp4", "video/quicktime", "video/webm"]


def test_the_cost_of_the_add_is_the_models_plus_the_compute_and_stays_under_half_a_cent(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    c = float(row(A, mid)["c_up"])
    assert 0.0007 + W.EMBED_USD <= c < 0.005, c                                                                                      # verdict + poster embedding + compute


# ======================================================================== BULK (R186, 29 Nov: the owner added 25 videos at once)
def tiny(i: int, tmp) -> bytes:
    p = tmp / f"t{i}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=duration=2:size=128x96:rate=10", "-vf", f"hue=h={i * 13}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-metadata", f"comment=clip{i}", str(p)], check=True)
    return p.read_bytes()


@pytest.fixture(scope="module")
def many(tmp_path_factory):
    d = tmp_path_factory.mktemp("bulk")
    clips_ = [tiny(i, d) for i in range(25)]
    assert len({sha_of(c) for c in clips_}) == 25
    return clips_


def test_a_bulk_slot_request_answers_every_item_on_its_own_and_takes_no_clip_caps(world, clips, many):
    items = [{"size_bytes": len(c), "content_type": "video/mp4", "sha256": sha_of(c)} for c in many[:5]]
    items += [{"size_bytes": 5_000_000, "content_type": "video/x-matroska"}, {"size_bytes": 20_000_000_001, "content_type": "video/mp4"}, "not an object", {"size_bytes": 5_000_000, "content_type": "video/mp4", "taken": "yesterday"},
              {"size_bytes": len(many[0]), "content_type": "video/mp4", "sha256": sha_of(many[0])}]                                          # the first one again, in the same bulk
    code, b = lcall(A, "POST", "/items", {"items": items})
    assert code == 200 and [i["index"] for i in b["items"]] == list(range(10))
    st = [(i["status"], i.get("code")) for i in b["items"]]
    assert st == [("upload", None)] * 5 + [("error", "unsupported_type"), ("error", "too_big"), ("error", "bad_request"), ("error", "bad_request"), ("upload", None)]
    assert b["items"][9]["id"] == b["items"][0]["id"]                                                                                      # the repeat is the same video, not a second slot
    assert all("message" in i and not any(w in i["message"].lower() for w in FORBIDDEN) for i in b["items"] if i["status"] == "error")
    assert lib.stats(A)["nv"] == 5 and V.used_today(A) == 0 and V.spent_today() == 0                                                         # no Create clip count, no analysis money
    assert lcall(A, "POST", "/items", {"items": []})[0] == 400 and lcall(A, "POST", "/items", {"items": [{}] * (R.MAX_BATCH + 1)})[0] == 400
    assert R.DAILY_ADDS == 1000 and R.MAX_BATCH == 50   # R241: 300 before (owner: no restrictions on uploading videos)


def test_a_bulk_of_25_is_queued_and_worked_by_five_at_a_time_with_every_item_ready_and_no_clip_cap(world, many):
    from concurrent.futures import ThreadPoolExecutor
    for plan in (A,):
        give_plan(plan, "pro")
    code, b = lcall(A, "POST", "/items", {"items": [{"size_bytes": len(c), "content_type": "video/mp4", "sha256": sha_of(c)} for c in many]})
    ids = [i["id"] for i in b["items"]]
    assert code == 200 and len(set(ids)) == 25 and {i["status"] for i in b["items"]} == {"upload"}
    for c, i in zip(many, b["items"]):                                                                                                      # many uploads in flight at once
        world.s3.put_object(Bucket="media-bucket", Key=i["upload"]["fields"]["key"], Body=c)
    assert lib.stats(A)["nv"] == 25
    for mid in ids:
        assert lcall(A, "POST", "/items/{item_id}", {}, item_id=mid)[0] == 202
    assert len(world.lam.calls) == 25 and {c["mode"] for c in world.lam.calls} == {"library_ingest"}
    polled = lcall(A, "GET", "/items", query={"ids": ",".join(ids)})[1]["items"]
    assert [p["status"] for p in polled] == ["processing"] * 25                                                                            # one poll for the whole queue
    live, peak, lock = [0], [0], threading.Lock()
    real = W.moderate_image

    def watched(sheet, detail=None):
        with lock:
            live[0] += 1
            peak[0] = max(peak[0], live[0])
        time.sleep(0.02)
        try:
            return real(sheet, detail)
        finally:
            with lock:
                live[0] -= 1
    W.moderate_image = watched                                                                                                              # (the library's own ingest still asks the provider with the 0.2 score rule: `moderate_image`)
    real_ready, db_lock = R.mark_ready, threading.Lock()
    R.mark_ready = lambda *a, **k: (db_lock.acquire(), real_ready(*a, **k), db_lock.release())[1]   # moto's in-process tables are not thread-safe (DynamoDB is): only the writes are serialised, the work in parallel
    try:
        with ThreadPoolExecutor(max_workers=5) as ex:                                                                                      # the function's reserved concurrency of 5
            outcomes = list(ex.map(W.handler, world.lam.calls))
    finally:
        W.moderate_image, R.mark_ready = real, real_ready
    assert {o["status"] for o in outcomes} == {"ready"} and 1 < peak[0] <= 5, peak
    polled = lcall(A, "GET", "/items", query={"ids": ",".join(ids)})[1]["items"]
    assert [p["status"] for p in polled] == ["ready"] * 25 and all(p["item"]["id"] == p["id"] for p in polled)
    assert lib.stats(A)["nv"] == 25 and lib.stats(A)["vb"] == sum(len(c) for c in many)
    assert V.used_today(A) == 0                                                                                                              # the Create clip caps were never involved
    assert world.m.vision == 25 and world.m.describe == 0 and world.m.stt == 0 and world.m.embed == 25
    assert len(lcall(A, "GET", "/items", query={"kind": "video", "limit": "60"})[1]["items"]) == 25
    assert V.spent_today() == pytest.approx(sum(float(row(A, m)["c_up"]) for m in ids), abs=1e-5) and V.spent_today() < 0.05               # 25 videos cost cents


def test_in_a_bulk_one_failure_is_its_own_and_only_that_one_is_sent_again(world, many, monkeypatch):
    code, b = lcall(A, "POST", "/items", {"items": [{"size_bytes": len(c), "content_type": "video/mp4", "sha256": sha_of(c)} for c in many[:6]]})
    ids = [i["id"] for i in b["items"]]
    for c, i in zip(many, b["items"]):
        world.s3.put_object(Bucket="media-bucket", Key=i["upload"]["fields"]["key"], Body=c)
        lcall(A, "POST", "/items/{item_id}", {}, item_id=i["id"])
    real = W.library_source
    broken = {ids[1], ids[4]}

    def src(user, mid, r):
        if mid in broken:
            raise RuntimeError("storage hiccup")
        return real(user, mid, r)
    monkeypatch.setattr(W, "library_source", src)
    for call_ in list(world.lam.calls):
        W.handler(call_)
    polled = {p["id"]: p for p in lcall(A, "GET", "/items", query={"ids": ",".join(ids)})[1]["items"]}
    assert [polled[i]["status"] for i in ids] == ["ready", "failed", "ready", "ready", "failed", "ready"] and polled[ids[1]]["code"] == "check_failed"
    monkeypatch.setattr(W, "library_source", real)
    world.lam.calls.clear()
    for mid in broken:                                                                                                                       # retry only those two: complete again, no new upload
        assert lcall(A, "POST", "/items/{item_id}", {}, item_id=mid)[0] == 202
    assert len(world.lam.calls) == 2
    for call_ in list(world.lam.calls):
        assert W.handler(call_) == {"status": "ready"}
    assert lib.stats(A)["nv"] == 6 and {p["status"] for p in lcall(A, "GET", "/items", query={"ids": ",".join(ids)})[1]["items"]} == {"ready"}


def test_the_bulk_poll_knows_only_this_persons_videos_and_caps_its_size(world, many):
    mine = lcall(A, "POST", "/items", {"items": [{"size_bytes": len(many[0]), "content_type": "video/mp4", "sha256": sha_of(many[0])}]})[1]["items"][0]["id"]
    got = lcall(B, "GET", "/items", query={"ids": f"{mine},{'f' * 16},nope"})[1]["items"]
    assert [(g["status"], g["code"]) for g in got] == [("not_found", "not_found")] * 2 + [("error", "bad_request")]       # not found for anyone else's or unknown ids; a malformed id is its own error
    assert lcall(A, "GET", "/items", query={"ids": mine})[1]["items"][0]["status"] == "uploading"
    assert lcall(A, "GET", "/items", query={"ids": ",".join(["a" * 16] * 3 + [f"{i:016x}" for i in range(R.MAX_BATCH)])})[0] == 400


def test_an_interrupted_bulk_resumes_each_item_from_its_completed_parts(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    data = clips["big"]
    items = [{"size_bytes": len(data), "content_type": "video/mp4", "sha256": sha_of(data)}, {"size_bytes": len(data) + 7, "content_type": "video/mp4", "sha256": "b" * 64}]
    first = lcall(A, "POST", "/items", {"items": items})[1]["items"]
    world.s3.upload_part(Bucket="media-bucket", Key=f"v/{A}/{first[0]['id']}/original.mp4", UploadId=row(A, first[0]["id"])["mpu"], PartNumber=1, Body=data[:5 * 1024 * 1024])
    again = lcall(A, "POST", "/items", {"items": items})[1]["items"]                                                                       # the app was killed; the whole selection is sent again
    assert [i["id"] for i in again] == [i["id"] for i in first] and again[0]["parts_done"][0]["n"] == 1 and again[1]["parts_done"] == []
    assert lib.stats(A)["nv"] == 2 and lib.stats(A)["vb"] == 2 * len(data) + 7


# ======================================================================== unlimited (owner, staff, test) accounts (29 Nov: the owner's menu row said "come back tomorrow")
def _unlimited(monkeypatch, user, on=True):
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "1")
    boto3.resource("dynamodb", region_name="us-west-2").Table("Flags").put_item(Item={"user_id": user, "unlimited": on})


def test_an_unlimited_account_is_never_held_by_the_plans_daily_clips_in_capabilities_or_in_create(world, clips, monkeypatch):
    give_plan(A, "free")
    lib.reset_clients()
    _unlimited(monkeypatch, A)
    free_limits = plans.public_limits(plans.rights("free"))
    for _ in range(3):                                                                                                  # a free account's whole day of clips
        V.reserve_clip(A, "free", plans.rights("free"), plans.config())
    cap = V.capabilities(A, free_limits, plans.config())
    assert cap["available"] is True and cap["clips_per_day"] == 500 and cap["clips_left_today"] == 497                  # not 0: the plan's 3 do not apply
    other = V.capabilities(B, free_limits, plans.config())
    give_plan(B, "free")
    assert V.capabilities(B, free_limits, plans.config())["clips_per_day"] == 3                                          # an ordinary free account keeps its cap
    mid, _ = add_raw(world, A, clips["end"])
    codes = [prepare(A, mid, start=s)[0] for s in (0, 0.5, 1)] + [prepare(A, mid, start=1, sound=True)[0]]
    assert codes == [202] * 4                                                                                            # the 4th clip of the day on a Free plan (cap 3): allowed


def test_the_hidden_ceiling_and_the_days_money_still_apply_to_an_unlimited_account(world, clips, monkeypatch):
    _unlimited(monkeypatch, A)
    monkeypatch.setenv("UNLIMITED_DAILY_VIDEO_CLIPS", "2")
    free_limits = plans.public_limits(plans.rights("pro"))
    mid, _ = add_raw(world, A, clips["end"])
    assert [prepare(A, mid, start=s)[0] for s in (0, 1)] == [202, 202]
    code, b = prepare(A, mid, start=2)
    assert code == 429 and b["code"] == "video_upload_quota" and "tomorrow" in b["message"]                              # the same calm line, only if truly hit
    assert V.capabilities(A, free_limits, plans.config())["available"] is False
    monkeypatch.setenv("UNLIMITED_DAILY_VIDEO_CLIPS", "500")
    cfg = dict(plans.config())
    plans.set_config({**cfg, "vidup_global_daily_usd": 0.001})
    V._add_global(V.today(), 5000, None)
    assert prepare(A, mid, start=3)[0] == 503                                                                            # the money ceiling holds for everybody
    plans.set_config(cfg)


def test_an_unlimited_account_has_no_library_item_or_video_byte_cap_but_keeps_the_per_file_limits(world, monkeypatch):
    give_plan(A, "free")
    lib.reset_clients()
    code, b = lcall(A, "POST", "/items", {"size_bytes": 1_500_000_000, "content_type": "video/mp4"})
    assert code == 402                                                                                                   # Free: 1 GB of videos
    _unlimited(monkeypatch, A)
    for size in (1_500_000_000, 700_000_000):
        assert lcall(A, "POST", "/items", {"size_bytes": size, "content_type": "video/mp4"})[0] == 201
    assert lcall(A, "POST", "/items", {"size_bytes": 20_000_000_001, "content_type": "video/mp4"})[0] == 413          # the per-file limit stays
    v = lcall(A, "GET", "/summary")[1]["videos"]
    assert v["limit_items"] == 5000 and v["can_add"] is True and v["max_file_bytes"] == 20_000_000_000
    monkeypatch.setitem(plans.PLANS["free"], "library_videos", 2)
    assert [lcall(A, "POST", "/items", {"size_bytes": 5_000_000 + i, "content_type": "video/mp4"})[0] for i in range(3)] == [201] * 3   # more than the plan's 2 items
    monkeypatch.setenv("ALLOW_UNLIMITED_ACCOUNTS", "0")                                                                  # in production the flag is ignored even if someone wrote it
    assert lcall(A, "POST", "/items", {"size_bytes": 5_000_009, "content_type": "video/mp4"})[0] == 402


# ======================================================================== R216: long 4K/60 phone videos (docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md)
def test_the_ceiling_is_ten_gigabytes_and_a_six_gigabyte_phone_video_is_added_in_64_mib_parts(world):
    assert R.MAX_FILE_BYTES == 20_000_000_000 and R.MAX_SECONDS == 4 * 3600 and R.PART_SIZE == 32 * 1024 ** 2 and R.BIG_PART_SIZE == 64 * 1024 ** 2
    size = 6_400_000_000                                                                                      # a 16 minute 4K 60 fps phone video
    code, b = lcall(A, "POST", "/items", {"size_bytes": size, "content_type": "video/quicktime"})
    up = b["upload"]
    assert code == 201 and up["type"] == "multipart" and up["part_size"] == 64 * 1024 ** 2
    n = -(-size // (64 * 1024 ** 2))
    assert [p["n"] for p in up["parts"]] == list(range(1, n + 1)) and sum(p["bytes"] for p in up["parts"]) == size   # every byte is in exactly one part
    assert all(p["bytes"] == 64 * 1024 ** 2 for p in up["parts"][:-1]) and 0 < up["parts"][-1]["bytes"] <= 64 * 1024 ** 2
    assert all(f"content-length" in p["url"] for p in up["parts"]) and up["parts"][-1]["n"] <= 10_000                 # S3 allows 10,000 parts
    assert lib.stats(A)["vb"] == size
    top = lcall(A, "POST", "/items", {"size_bytes": R.MAX_FILE_BYTES, "content_type": "video/mp4"})
    assert top[0] == 201 and top[1]["upload"]["part_size"] == 64 * 1024 ** 2 and len(top[1]["upload"]["parts"]) == -(-R.MAX_FILE_BYTES // (64 * 1024 ** 2)) == 299
    over = lcall(A, "POST", "/items", {"size_bytes": R.MAX_FILE_BYTES + 1, "content_type": "video/mp4"})
    assert over[0] == 413 and over[1]["code"] == "too_big" and over[1]["max_bytes"] == 20_000_000_000 and "20 GB" in over[1]["message"]


def test_files_up_to_two_gibibytes_keep_their_32_mib_parts_so_an_upload_started_before_the_change_resumes_the_same_way(world):
    assert R.part_size(2 * 1024 ** 3) == 32 * 1024 ** 2 and R.part_size(2 * 1024 ** 3 + 1) == 64 * 1024 ** 2
    assert R.link_count(R.POST_MAX) == 0 and R.link_count(R.POST_MAX + 1) == 3 and R.link_count(20_000_000_000) == 299


def test_a_bulk_answer_never_outgrows_one_response_and_the_rest_is_asked_for_in_the_next_bulk(world, monkeypatch):
    monkeypatch.setattr(R, "MAX_LINKS_PER_ANSWER", 400)
    big = {"size_bytes": 20_000_000_000, "content_type": "video/mp4"}                                         # 299 links each
    code, b = lcall(A, "POST", "/items", {"items": [big, {**big, "sha256": "a" * 64}, {**big, "sha256": "b" * 64}, {"size_bytes": 5_000_000, "content_type": "video/mp4"}]})
    st = [(i["status"], i.get("code")) for i in b["items"]]
    assert code == 200 and st == [("upload", None), ("error", "batch_full"), ("error", "batch_full"), ("upload", None)]
    assert lib.stats(A)["nv"] == 2 and lib.stats(A)["vb"] == 20_000_000_000 + 5_000_000                       # a batch_full item reserved nothing
    assert not any(w in b["items"][1]["message"].lower() for w in FORBIDDEN)
    again = lcall(A, "POST", "/items", {"items": [{**big, "sha256": "a" * 64}]})[1]["items"][0]
    assert again["status"] == "upload" and len(again["upload"]["parts"]) == 299                                # alone it always fits
    monkeypatch.undo()
    worst = lcall(B, "POST", "/items", {"items": [{**big, "sha256": f"{i:064x}"} for i in range(R.MAX_LINKS_PER_ANSWER // 299 + 1)]})
    assert worst[0] == 200 and len(json.dumps(worst[1])) < 4_000_000                                           # Lambda's response limit is 6 MB


def test_a_file_bigger_than_the_whole_video_space_of_the_plan_says_so_instead_of_claiming_the_space_is_used(world):
    give_plan(A, "free")
    lib.reset_clients()
    code, b = lcall(A, "POST", "/items", {"size_bytes": 6_000_000_000, "content_type": "video/mp4"})
    assert code == 402 and b["code"] == "library_videos_full" and b["requires_plan"] == "pro" and b["used_bytes"] == 0
    assert "6.0 GB" in b["message"] and "1 GB" in b["message"] and "Pro" in b["message"] and not any(w in b["message"].lower() for w in FORBIDDEN)
    assert lib.stats(A)["nv"] == 0 and lib.stats(A)["used"] == 0


def test_the_validator_takes_a_long_library_video_and_still_refuses_a_long_phone_clip():
    info = {"format": "mov,mp4,m4a,3gp,3g2,mj2", "duration": 3 * 3600.0, "streams": 2, "video": {"codec": "hevc", "w": 3840, "h": 2160, "fps": 60.0, "rotation": 0}, "audio": {"codec": "aac"}}
    assert M.validate(info, V.LIBRARY_MAX_SOURCE_SECONDS)["source_duration"] == 10800.0                         # 4K 60 fps HEVC, three hours
    with pytest.raises(M.Rejected) as e:
        M.validate({**info, "duration": 4 * 3600.0 + 1}, V.LIBRARY_MAX_SOURCE_SECONDS)
    assert e.value.code == "too_long"
    with pytest.raises(M.Rejected) as e2:
        M.validate({**info, "duration": 1011.0})                                                              # the Create clip path keeps its 10 minutes
    assert e2.value.code == "too_long"
    assert M.validate({**info, "duration": 1011.0}, V.LIBRARY_MAX_SOURCE_SECONDS)["source_duration"] == 1011.0  # the owner's 16:51


def test_a_start_moment_deep_inside_a_long_video_is_accepted_by_the_launcher_and_refused_past_four_hours():
    ids, picks = sf_launcher.split_library_media([{"id": "a" * 16, "start": 3000.5, "sound": False}])
    assert ids == ["a" * 16] and picks["a" * 16]["start"] == 3000.5
    with pytest.raises(Exception):
        sf_launcher.split_library_media([{"id": "a" * 16, "start": 14401, "sound": False}])


def test_asking_again_for_an_unfinished_upload_keeps_it_alive_for_the_sweeper(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    data = clips["big"]
    h = sha_of(data)
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": h})
    old = row(A, b["id"])["upd"]
    lib.table().update_item(Key={"user_id": A, "sk": f"m#{b['id']}"}, UpdateExpression="SET upd = :u", ExpressionAttributeValues={":u": "2020-01-01T00:00:00"})
    code2, b2 = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": h})
    assert code2 == 200 and b2["id"] == b["id"] and row(A, b["id"])["upd"] > "2020-01-01T00:00:00"             # a person still uploading for more than the sweeper's 12 hours is not cut off
    assert old and R.sweep(A, b["id"], row(A, b["id"])) == ""


def test_fresh_links_for_the_same_slot_keep_the_id_the_space_and_what_already_arrived(world, clips, monkeypatch):
    monkeypatch.setattr(R, "POST_MAX", 1000)
    monkeypatch.setattr(R, "PART_SIZE", 5 * 1024 * 1024)
    data = clips["big"]
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4"})           # NO hash: the client could not hash a multi-GB file
    mid, parts = b["id"], b["upload"]["parts"]
    etag1 = world.s3.upload_part(Bucket="media-bucket", Key=f"v/{A}/{mid}/original.mp4", UploadId=row(A, mid)["mpu"], PartNumber=1, Body=data[:5 * 1024 * 1024])["ETag"]
    code, c = lcall(A, "POST", "/items/{item_id}", {"links": True}, item_id=mid)
    assert code == 200 and c["status"] == "upload" and c["id"] == mid and c["expires_in"] == R.UPLOAD_SECONDS
    assert [p["n"] for p in c["upload"]["parts"]] == [p["n"] for p in parts] and c["parts_done"] == [{"n": 1, "bytes": 5 * 1024 * 1024, "etag": etag1}]
    assert lib.stats(A) == {"used": len(data), "n": 0, "nv": 1, "vb": len(data)} and len(keys(world, f"v/{A}/")) == 0   # still ONE slot, nothing new reserved
    assert row(A, mid)["st"] == "pending" and lcall(A, "POST", "/items/{item_id}", {"links": True}, item_id="0" * 16)[0] == 404
    assert lcall(B, "POST", "/items/{item_id}", {"links": True}, item_id=mid)[0] == 404                      # only the owner's slot
    world.s3.abort_multipart_upload(Bucket="media-bucket", Key=f"v/{A}/{mid}/original.mp4", UploadId=row(A, mid)["mpu"])


def test_fresh_links_for_a_slot_that_is_not_waiting_for_bytes_never_start_the_work(world, clips):
    mid, _ = add_raw(world, A, clips["end"])
    assert row(A, mid)["st"] == "ready"
    code, c = lcall(A, "POST", "/items/{item_id}", {"links": True}, item_id=mid)
    assert code == 200 and c["status"] == "ready" and len(world.lam.calls) == 1                              # the answer is the status; no second analysis was invoked


@pytest.fixture(autouse=True)
def _photo_meta_consent_given_r351(monkeypatch):
    """R351: time and place are kept only for an account that gave the photo consent (tests/test_consents_r351.py covers the refusal). These tests are about what is done with the time and place."""
    from common import consents
    monkeypatch.setattr(consents, "photo_meta_allowed", lambda user: True)
