"""Videos in My media (docs/MEDIA_VIDEOS_2026-11-28.md): keep a ready clip in the library, list photos and videos apart with counts, collections, search by what a video shows,
use a library video in Create without re-uploading or re-analysing it, the plan's caps, every delete path, and the infrastructure staying small. moto, fixtures, no network, no model."""
import hashlib
import io
import json
import os
import time

import boto3
import pytest
from PIL import Image

import library_api
import vidup_api
from common import library as lib
from common import library_search as search
from common import library_video as LV
from common import ops_switches, plans, vidup as V
from tests.test_hardening import _event, launcher  # noqa: F401  (launcher is a fixture)
from tests.test_media_library import A, B, EVENT_BASE, FakeVectors, _text_vec, _setup_media, call, jpeg, sha, upload

VIDUP = "vidup-test"
CLIP_BYTES = 3_000_000


def sha_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


@pytest.fixture
def venv(aws, monkeypatch):
    """The media library with a video-upload bucket next to it, a stand-in for the embedding model, and the clip/launcher world of the `aws` fixture."""
    fake = _setup_media(monkeypatch)
    s3c = boto3.client("s3", region_name="us-west-2")
    s3c.create_bucket(Bucket=VIDUP, CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("VIDUP_BUCKET", VIDUP)
    monkeypatch.setenv("ASSETS_BUCKET", "assets-bucket")
    s3c.create_bucket(Bucket="assets-bucket", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    embedded = []
    monkeypatch.setattr(search, "embed_document", lambda t: embedded.append(t) or _text_vec(t))
    ops_switches.set_state({})
    plans.set_config(None)
    yield type("E", (), {"vec": fake, "s3": s3c, "embedded": embedded})()
    ops_switches.set_state(None)
    plans.set_config(None)
    lib.reset_clients()


def make_clip(user, cid=None, *, summary="A red balloon floats over a park.", lines=None, audio=False, transcript="", has_audio=None, size=CLIP_BYTES, seed="a"):
    """A READY clip record with its files, as the analysis worker leaves them (clips/<user>/<id>/...). Returns the clip id."""
    cid = cid or hashlib.sha256(f"{user}{seed}".encode()).hexdigest()[:32]
    s3c = boto3.client("s3", region_name="us-west-2")
    base = f"clips/{user}/{cid}/"
    s3c.put_object(Bucket=VIDUP, Key=base + "mezz.mp4", Body=b"v" * size)
    s3c.put_object(Bucket=VIDUP, Key=base + "thumb.jpg", Body=jpeg((200, 30, 30), (360, 202)))
    if audio:
        s3c.put_object(Bucket=VIDUP, Key=base + "audio.m4a", Body=b"a" * 40_000)
    V.put_record(user, cid, {"status": V.READY, "use_audio": audio, "w": 1920, "h": 1080, "aspect": "16:9", "orientation": "landscape", "duration": 4.0, "source_duration": 4.0,
                             "has_audio": bool(audio if has_audio is None else has_audio), "audio_used": audio, "audio_state": "speech" if audio else "off", "transcript": transcript if audio else "",
                             "lines": lines if lines is not None else ["a red balloon rises", "it drifts over trees", "children watch it", "it keeps rising"], "summary": summary, "described": True,
                             "mezz_key": base + "mezz.mp4", "audio_key": base + "audio.m4a" if audio else None, "thumb_key": base + "thumb.jpg", "hash": sha_of(seed + user), "c_vidup": 0.0021,
                             "created": int(time.time())})
    V.remember_hash(user, f"{sha_of(seed + user)}:{'a' if audio else 'n'}", cid)
    return cid


def keep(user, cid, **body):
    return call(user, "POST", "/items", body={"clip_id": cid, **body})


def kept(user, **kw):
    code, b = keep(user, make_clip(user, **kw))
    assert code == 200 and b["status"] == "added", b
    return b["item"]["id"]


def keys(env, bucket="media-bucket", prefix=""):
    return sorted(o["Key"] for o in env.s3.list_objects_v2(Bucket=bucket, Prefix=prefix).get("Contents", []))


# ======================================================================== keeping a clip
def test_keeping_a_ready_clip_stores_the_copy_the_poster_the_rows_and_the_counters_and_calls_no_model(venv):
    cid = make_clip(A, audio=True, transcript="look at the balloon", seed="s1")
    code, b = keep(A, cid, taken="2024-07-14T10:00:00")
    assert code == 200 and b["status"] == "added"
    v = b["item"]
    assert v["kind"] == "video" and v["duration"] == 4.0 and v["has_audio"] and v["sound"] and v["description"] == "A red balloon floats over a park." and v["taken"] == "2024-07-14T10:00:00"
    assert (v["w"], v["h"]) == (1920, 1080) and v["bytes"] == CLIP_BYTES + 40_000 and "X-Amz-Signature" in v["thumb_url"] and f"t/{A}/" in v["thumb_url"]
    assert not any(k in json.dumps(v) for k in ("hash", "mezz", "clips/", "look at the balloon"))     # no key, hash or transcript ever leaves the server
    mid = v["id"]
    assert keys(venv, prefix="v/") == [f"v/{A}/{mid}.m4a", f"v/{A}/{mid}.mp4"] and keys(venv, prefix="t/") == [f"t/{A}/{mid}.jpg"]
    mp4 = venv.s3.head_object(Bucket="media-bucket", Key=f"v/{A}/{mid}.mp4")
    assert mp4["ContentType"] == "video/mp4" and mp4["StorageClass"] == "INTELLIGENT_TIERING" and mp4["ContentLength"] == CLIP_BYTES
    assert keys(venv, VIDUP, f"clips/{A}/") == []                                    # the working copy is gone: the library holds the clip
    st = lib.stats(A)
    assert st == {"used": CLIP_BYTES + 40_000, "n": 0, "nv": 1, "vb": CLIP_BYTES + 40_000} and lib.facets(A)["y"] == {"2024": 1}
    row = lib.get_item(A, mid)
    assert row["kind"] == "video" and row["srt"].startswith("2024-07-14T10:00:00#") and "pend" not in row and row["clip"] == cid and "lat" not in row
    index = lib.table().get_item(Key={"user_id": A, "sk": f"kv#{row['srt']}"})["Item"]
    assert index["mid"] == mid and "red balloon" in index["txt"] and "look at the balloon" in index["txt"]      # kept speech is searchable
    vec, md = venv.vec.data[f"{A}:{mid}"]
    assert md["user"] == A and md["kind"] == "video" and md["year"] == 2024 and len(venv.embedded) == 1 and "children watch it" in venv.embedded[0]
    r = V.get_record(A, cid)                                                         # the clip record is the cost carrier and now names the library copy; no expiry
    assert r["kept"] == mid and r["src"] == "media" and r["mezz_key"] == f"v/{A}/{mid}.mp4" and r["audio_key"] == f"v/{A}/{mid}.m4a" and "ttl" not in r and float(r["c_vidup"]) == 0.0021
    assert "ttl" not in V._table().get_item(Key={"user_id": f"vidhash:{A}", "day": f"{sha_of('s1' + A)}:a"})["Item"]


def test_the_sound_is_only_in_the_library_when_the_person_kept_it_and_the_speech_never_otherwise(venv):
    cid = make_clip(A, audio=False, has_audio=True, transcript="should never be here", seed="s2")
    mid = keep(A, cid)[1]["item"]["id"]
    assert keys(venv, prefix="v/") == [f"v/{A}/{mid}.mp4"]
    v = call(A, "GET", "/items/{item_id}", item_id=mid)[1]
    assert v["has_audio"] is True and v["sound"] is False
    assert "should never be here" not in json.dumps(lib.table().get_item(Key={"user_id": A, "sk": f"kv#{lib.get_item(A, mid)['srt']}"})["Item"], default=str)


def test_the_same_clip_or_the_same_file_again_is_a_duplicate_and_costs_nothing(venv):
    cid = make_clip(A, seed="dup")
    first = keep(A, cid)[1]
    assert first["status"] == "added"
    code, again = keep(A, cid)
    assert code == 200 and again["status"] == "duplicate" and again["item"]["id"] == first["item"]["id"]
    other = make_clip(A, cid="e" * 32, seed="dup")                                    # another clip record of the very same file
    code, same = keep(A, other)
    assert same["status"] == "duplicate" and same["item"]["id"] == first["item"]["id"]
    assert lib.stats(A)["nv"] == 1 and lib.stats(A)["used"] == CLIP_BYTES and len(venv.embedded) == 1 and keys(venv, prefix="v/") == [f"v/{A}/{first['item']['id']}.mp4"]


@pytest.mark.parametrize("case", ["missing", "other_user", "not_ready", "bad_id", "expired_files"])
def test_only_your_own_ready_clips_can_be_kept(venv, case):
    mine = make_clip(A, seed="own")
    cid = {"missing": "d" * 32, "other_user": make_clip(B, seed="theirs"), "not_ready": "c" * 32, "bad_id": "../x", "expired_files": mine}[case]
    if case == "not_ready":
        V.put_record(A, cid, {"status": V.REJECTED, "code": "rejected"})
    if case == "expired_files":
        venv.s3.delete_object(Bucket=VIDUP, Key=f"clips/{A}/{mine}/mezz.mp4")
    code, b = keep(A, cid)
    assert code == 400 and b["code"] == "clip_not_ready"
    assert lib.stats(A)["nv"] == 0 and keys(venv, prefix="v/") == [] and keys(venv, VIDUP, f"clips/{B}/") != []      # nothing copied, nothing of B's touched


def test_the_kill_switch_and_the_plan_right_stop_adding_but_not_viewing_or_deleting(venv, monkeypatch):
    mid = kept(A, seed="before")
    ops_switches.set_state({V.STOP_SWITCH: True})
    code, b = keep(A, make_clip(A, seed="late"))
    assert code == 503 and b["code"] == "video_upload_paused" and "paused" in b["message"].lower()
    assert call(A, "GET", "/items", query={"kind": "video"})[1]["items"][0]["id"] == mid                    # still listed and playable
    assert call(A, "GET", "/items/{item_id}", item_id=mid)[0] == 200
    assert call(A, "GET", "/summary")[1]["videos"]["paused"] is True and call(A, "GET", "/summary")[1]["videos"]["can_add"] is False
    assert call(A, "POST", "/items/delete", body={"ids": [mid]})[1]["deleted"] == 1
    ops_switches.set_state({})
    monkeypatch.setitem(plans.PLANS["free"], "video_upload", False)
    code, b = keep(A, make_clip(A, seed="noplan"))
    assert code == 403 and b["code"] == "video_upload_plan"


def test_the_plan_caps_the_number_and_the_bytes_of_videos_and_the_library_bytes_stay_shared(venv, monkeypatch):
    monkeypatch.setitem(plans.PLANS["free"], "library_videos", 2)
    kept(A, seed="c1"), kept(A, seed="c2")
    code, b = keep(A, make_clip(A, seed="c3"))
    assert code == 402 and b["code"] == "library_videos_full" and (b["limit_items"], b["used_items"]) == (2, 2) and "2 videos" in b["message"] and b["requires_plan"] == "pro"
    assert lib.stats(A)["nv"] == 2 and lib.stats(A)["used"] == 2 * CLIP_BYTES                                  # a refusal reserves nothing
    monkeypatch.setitem(plans.PLANS["free"], "library_videos", 50)
    monkeypatch.setitem(plans.PLANS["free"], "library_video_bytes", 7_000_000)
    code, b = keep(A, make_clip(A, seed="c4"))
    assert code == 402 and b["code"] == "library_videos_full" and b["limit_bytes"] == 7_000_000 and "7 MB" in b["message"]
    monkeypatch.setitem(plans.PLANS["free"], "library_video_bytes", 10**10)
    monkeypatch.setattr(lib, "FREE_BYTES", 2 * CLIP_BYTES + 100)                                               # the library's own bytes (photos and videos share them)
    code, b = keep(A, make_clip(A, seed="c5"))
    assert code == 402 and b["code"] == "storage_full" and b["limit_bytes"] == 2 * CLIP_BYTES + 100
    s = call(A, "GET", "/summary")[1]
    assert s["videos"]["used_items"] == 2 and s["videos"]["used_bytes"] == 2 * CLIP_BYTES and s["counts"] == {"photo": 0, "video": 2, "all": 2}


def test_a_higher_plan_has_higher_caps_and_the_caps_are_in_the_plan_limits(venv):
    assert [(p, plans.PLANS[p]["library_videos"], plans.PLANS[p]["library_video_bytes"]) for p in plans.ORDER] == [("free", 10, 1 * plans.GB), ("pro", 500, 60 * plans.GB), ("max", 1000, 200 * plans.GB)]   # raw originals (R186: 1 / 20 / 50 GB; R216: 1 / 60 / 200 GB so a few 6 GB phone videos fit)
    assert {"library_videos", "library_video_bytes"} <= set(plans.public_limits(plans.rights("pro")))
    s = call(A, "GET", "/summary")[1]["videos"]
    assert s["enabled"] is True and s["limit_items"] == 10 and s["limit_bytes"] == 1_000_000_000 and s["can_add"] is True and s["paused"] is False


def test_a_keep_that_cannot_copy_gives_the_reserved_bytes_back_and_leaves_nothing(venv, monkeypatch):
    cid = make_clip(A, seed="boom")
    real = lib.s3()

    class Failing:
        def __getattr__(self, name):
            return getattr(real, name)

        def copy_object(self, **kw):
            if kw["Key"].startswith("t/"):
                from botocore.exceptions import ClientError
                raise ClientError({"Error": {"Code": "InternalError"}}, "CopyObject")
            return real.copy_object(**kw)

    lib._cache["s3"] = Failing()
    code, b = keep(A, cid)
    assert code == 502 and b["code"] == "keep_failed"
    lib._cache["s3"] = real
    assert lib.stats(A) == {"used": 0, "n": 0, "nv": 0, "vb": 0} and keys(venv, prefix="v/") == [] and keys(venv, prefix="t/") == []
    assert V.get_record(A, cid)["status"] == V.READY and "kept" not in V.get_record(A, cid) and keys(venv, VIDUP, f"clips/{A}/") != []     # the clip is untouched: try again
    assert keep(A, cid)[1]["status"] == "added"


def test_a_failed_embedding_still_keeps_the_video_and_its_words_still_find_it(venv, monkeypatch):
    monkeypatch.setattr(search, "embed_document", lambda t: (_ for _ in ()).throw(RuntimeError("bedrock down")))
    mid = keep(A, make_clip(A, seed="noembed", summary="A tiny dragonfly on a reed."))[1]["item"]["id"]
    assert lib.get_item(A, mid).get("nov") is True and f"{A}:{mid}" not in venv.vec.data
    res = call(A, "POST", "/search", body={"query": "dragonfly", "kind": "video"})[1]
    assert [i["id"] for i in res["items"]] == [mid]


# ======================================================================== listing, kinds and counts
def seed_library(venv):
    p1 = upload(A, taken="2024-07-14T10:00:00", color=(200, 10, 10))
    p2 = upload(A, taken="2024-07-15T10:00:00", color=(10, 200, 10))
    p3 = upload(A, taken="2023-01-02T10:00:00", color=(10, 10, 200))
    v1 = kept(A, seed="v1", summary="Waves roll onto a beach.", lines=["waves roll in", "foam on sand", "a gull lands", "the sun glints"])
    v2 = keep(A, make_clip(A, seed="v2", summary="A cat sleeps on a sofa."), taken="2024-07-14T12:00:00")[1]["item"]["id"]
    return {"p": [p1, p2, p3], "v": [v1, v2]}


def ids(res):
    return [i["id"] for i in res["items"]]


def test_the_listing_separates_photos_and_videos_and_an_app_that_sends_no_kind_gets_only_photos(venv):
    s = seed_library(venv)
    code, none = call(A, "GET", "/items", query={"limit": "100"})
    assert code == 200 and set(ids(none)) == set(s["p"]) and all(i["kind"] == "photo" for i in none["items"])
    photos = call(A, "GET", "/items", query={"kind": "photo", "limit": "100"})[1]
    videos = call(A, "GET", "/items", query={"kind": "video", "limit": "100"})[1]
    both = call(A, "GET", "/items", query={"kind": "all", "limit": "100"})[1]
    assert ids(photos) == ids(none) and set(ids(videos)) == set(s["v"]) and all(i["kind"] == "video" for i in videos["items"])
    assert set(ids(both)) == set(s["p"] + s["v"]) and len(both["items"]) == 5
    assert [i["kind"] for i in both["items"]].count("video") == 2
    srt = [lib.get_item(A, i)["srt"] for i in ids(both)]
    assert srt == sorted(srt, reverse=True)                                                                     # one timeline, newest first, both kinds interleaved by day
    v = videos["items"][0]
    assert {"id", "kind", "added", "w", "h", "bytes", "duration", "has_audio", "sound", "description", "thumb_url", "collections"} <= set(v) and "url" not in v and "lines" not in v
    assert call(A, "GET", "/items", query={"kind": "movie"})[0] == 400


def test_counts_for_the_filter_chips_are_free_without_filters_and_exact_with_them(venv):
    seed_library(venv)
    s = call(A, "GET", "/summary")[1]
    assert s["count"] == 3 and s["counts"] == {"photo": 3, "video": 2, "all": 5}                                 # `count` stays the photos for old apps
    c = call(A, "GET", "/items", query={"counts": "1"})[1]["counts"]
    assert c == {"photo": 3, "video": 2, "all": 5, "exact": True}
    c = call(A, "GET", "/items", query={"counts": "1", "from": "2024-07-14", "to": "2024-07-14"})[1]["counts"]
    assert c == {"photo": 1, "video": 2 - 1, "all": 2, "exact": True}                                            # 14 July 2024: one photo, one video
    c = call(A, "GET", "/items", query={"counts": "1", "from": "2023-01-01", "to": "2023-12-31", "kind": "video"})[1]["counts"]
    assert c["video"] == 0 and c["photo"] == 1


def test_paging_works_for_each_kind_and_the_cursor_cannot_leave_the_callers_partition(venv):
    for n in range(5):
        kept(A, seed=f"p{n}")
    upload(A), upload(A, color=(1, 2, 3))
    got, cur = [], None
    for _ in range(4):
        r = call(A, "GET", "/items", query={"kind": "video", "limit": "2", **({"cursor": cur} if cur else {})})[1]
        got += ids(r)
        cur = r["cursor"]
        if not cur:
            break
    assert len(got) == 5 and len(set(got)) == 5
    got, cur = [], None
    for _ in range(6):
        r = call(A, "GET", "/items", query={"kind": "all", "limit": "3", **({"cursor": cur} if cur else {})})[1]
        got += ids(r)
        cur = r["cursor"]
        if not cur:
            break
    assert len(got) == 7 and len(set(got)) == 7
    forged = lib.encode_cursor(v=f"2024-01-01T00:00:00#{'a' * 16}")
    code, body = call(B, "GET", "/items", query={"kind": "video", "cursor": forged})
    assert code == 200 and body["items"] == []                                                                    # B's own (empty) partition
    assert call(A, "GET", "/items", query={"kind": "video", "cursor": "garbage"})[0] == 400


def test_nobody_sees_or_plays_or_deletes_somebody_elses_video(venv):
    mid = kept(A, seed="private")
    assert call(B, "GET", "/items", query={"kind": "all"})[1]["items"] == []
    assert call(B, "GET", "/items/{item_id}", item_id=mid)[0] == 404
    assert call(B, "POST", "/items/delete", body={"ids": [mid]})[1]["deleted"] == 0 and call(A, "GET", "/items/{item_id}", item_id=mid)[0] == 200
    assert call(B, "GET", "/summary")[1]["counts"]["video"] == 0
    assert call(A, "GET", "/items/{item_id}", item_id=mid, path_user=B)[0] == 403
    code, b = keep(B, make_clip(A, seed="a-clip"))                                                                 # B cannot keep A's clip
    assert code == 400 and b["code"] == "clip_not_ready"


def test_the_single_item_answer_plays_the_stored_copy_from_a_signed_link_and_says_what_is_seen(venv):
    mid = kept(A, audio=True, transcript="hi there", seed="detail")
    v = call(A, "GET", "/items/{item_id}", item_id=mid)[1]
    assert f"v/{A}/{mid}.mp4" in v["url"] and "X-Amz-Expires=600" in v["url"] and "video%2Fmp4" in v["url"]
    assert v["lines"] == ["a red balloon rises", "it drifts over trees", "children watch it", "it keeps rising"] and v["kind"] == "video"
    assert "hi there" not in json.dumps(v) and "clip" not in v
    p = upload(A)
    assert call(A, "GET", "/items/{item_id}", item_id=p)[1]["kind"] == "photo"


# ======================================================================== collections
def test_photos_and_videos_share_collections_with_separate_counts_and_filters(venv):
    s = seed_library(venv)
    cid = call(A, "POST", "/collections", body={"name": "July"})[1]["id"]
    code, r = call(A, "POST", "/collections/{collection_id}/items", collection_id=cid, body={"add": [s["p"][0], s["v"][0], s["v"][1]]})
    assert r["added"] == 3 and r["collection"]["counts"] == {"photo": 1, "video": 2, "all": 3} and r["collection"]["count"] == 1
    assert r["collection"]["cover_thumb_url"]
    for kind, expect in (("all", 3), ("video", 2), ("photo", 1), (None, 1)):
        q = {"collection": cid, **({"kind": kind} if kind else {})}
        items = call(A, "GET", "/items", query=q)[1]["items"]
        assert len(items) == expect, kind
    assert {c["id"]: c["counts"]["video"] for c in call(A, "GET", "/collections")[1]["collections"]} == {cid: 2}
    assert call(A, "GET", "/items/{item_id}", item_id=s["v"][0])[1]["collections"] == [cid]
    r = call(A, "POST", "/collections/{collection_id}/items", collection_id=cid, body={"remove": [s["v"][0]]})[1]
    assert r["removed"] == 1 and r["collection"]["counts"] == {"photo": 1, "video": 1, "all": 2}
    assert call(A, "POST", "/collections/{collection_id}/delete", collection_id=cid)[1] == {"deleted": True}      # the collection goes, the videos stay
    assert call(A, "GET", "/summary")[1]["counts"] == {"photo": 3, "video": 2, "all": 5} and not lib.get_item(A, s["v"][1]).get("cols")


def test_the_automatic_organiser_leaves_videos_alone(venv):
    s = seed_library(venv)
    for n in range(5):
        upload(A, taken=f"2024-07-1{n}T10:00:00", color=(n * 20, 5, 5))
    pre = call(A, "POST", "/organize/preview", body={})[1]
    assert pre["total"] == 8 and all(g["count"] <= 8 for g in pre["groups"])                                    # 3 + 5 photos; the two videos are not counted
    call(A, "POST", "/organize/apply", body={"mode": "auto"})
    assert all(not lib.get_item(A, v).get("cols") for v in s["v"])


# ======================================================================== search
def test_search_finds_a_video_by_a_word_in_its_description_by_meaning_and_by_what_is_said(venv):
    s = seed_library(venv)
    beach, cat = s["v"]
    r = call(A, "POST", "/search", body={"query": "cat on a sofa", "kind": "video"})[1]
    assert r["mode"] == "semantic" and ids(r)[0] == cat and r["items"][0]["kind"] == "video" and r["counts"]["video"] == 2 and r["counts"]["exact"] is True
    r = call(A, "POST", "/search", body={"query": "gull", "kind": "all"})[1]                                      # a word of the per-second lines
    assert ids(r)[0] == beach and r["items"][0]["score"] == 1.0
    r = call(A, "POST", "/search", body={"query": "red", "kind": "all"})[1]                                       # by meaning: the red photo and the red-balloon style vectors rank
    assert set(ids(r)) >= set(s["p"][:1])
    assert all(i["kind"] == "photo" for i in call(A, "POST", "/search", body={"query": "gull"})[1]["items"])       # no kind = photos only (an old app)
    only_p = call(A, "POST", "/search", body={"query": "red", "kind": "photo"})[1]
    assert all(i["kind"] == "photo" for i in only_p["items"]) and only_p["counts"]["video"] >= 1                    # the chip says how many videos also matched
    cid = make_clip(A, seed="talk", audio=True, transcript="we are launching the pumpkin boat", summary="People wave from a boat.")
    talk = keep(A, cid)[1]["item"]["id"]
    r = call(A, "POST", "/search", body={"query": "pumpkin", "kind": "video"})[1]
    assert ids(r)[0] == talk and r["items"][0]["score"] == 1.0                                                      # the kept speech is searchable (a literal match comes first)
    silent = keep(A, make_clip(A, seed="mute", audio=False, has_audio=True, transcript="turnip secret", summary="A quiet lake."))[1]["item"]["id"]
    r = call(A, "POST", "/search", body={"query": "turnip", "kind": "all"})[1]
    assert all(i["score"] < 1.0 for i in r["items"] if i["id"] == silent) and not any("turnip" in str(lib.table().get_item(Key={"user_id": A, "sk": f"kv#{lib.get_item(A, silent)['srt']}"})["Item"]).lower() for _ in [0])


def test_a_timeline_question_with_a_year_filters_both_kinds_and_counts_them(venv):
    s = seed_library(venv)
    r = call(A, "POST", "/search", body={"query": "my photos from 2024", "kind": "all"}, )[1]
    assert r["mode"] == "timeline" and set(ids(r)) == {s["p"][0], s["p"][1], s["v"][1]} | ({s["v"][0]} if lib.get_item(A, s["v"][0])["srt"].startswith("2024") else set())
    assert r["counts"]["photo"] == 2 and r["counts"]["video"] >= 1 and r["counts"]["all"] == r["counts"]["photo"] + r["counts"]["video"]
    v = call(A, "POST", "/search", body={"query": "videos from 2024", "kind": "video"})[1]
    assert all(i["kind"] == "video" for i in v["items"]) and v["counts"]["photo"] == 2


def test_no_search_can_return_another_persons_video_and_every_query_filter_names_the_caller(venv):
    mine = kept(A, seed="m", summary="A red kite.")
    theirs = kept(B, seed="t", summary="A red kite too.")
    r = call(A, "POST", "/search", body={"query": "red kite", "kind": "video"})[1]
    assert ids(r) == [mine] and theirs not in json.dumps(r)
    assert all(q["$and"][0] == {"user": {"$eq": A}} for q in venv.vec.queries)
    venv.vec.data[f"{B}:{theirs}"][1]["user"] = A                                                                 # even a vector that wrongly carries A's id is looked up under A's partition
    assert theirs not in ids(call(A, "POST", "/search", body={"query": "red kite", "kind": "all"})[1])


def test_a_video_embedding_is_a_document_in_the_same_space_and_costs_a_text_embedding_only(monkeypatch):
    sent = []

    class Body:
        def read(self):
            return json.dumps({"embeddings": {"float": [[0.1] * search.EMBED_DIM]}}).encode()

    class Bedrock:
        def invoke_model(self, modelId, body):
            sent.append((modelId, json.loads(body)))
            return {"body": Body()}

    monkeypatch.setattr(search, "_bedrock", lambda: Bedrock())
    search.embed_document("A red balloon floats over a park.")
    model, body = sent[0]
    assert "cohere.embed-v4" in model and body["input_type"] == "search_document" and body["texts"] == ["A red balloon floats over a park."] and "images" not in body and body["output_dimension"] == 1024
    tokens, price = 400, 0.12 / 1_000_000                                                                         # a description is about 300-400 tokens at Cohere's text price
    assert tokens * price < 0.0001
    assert search.query_words("a video of my cat on the sofa") == ["cat", "sofa"]


# ======================================================================== delete paths
def test_deleting_a_video_removes_the_file_the_poster_the_vector_the_rows_the_counters_and_the_clip_record(venv):
    s = seed_library(venv)
    cid = call(A, "POST", "/collections", body={"name": "Some"})[1]["id"]
    call(A, "POST", "/collections/{collection_id}/items", collection_id=cid, body={"add": [s["v"][0], s["p"][0]]})
    clip = lib.get_item(A, s["v"][0])["clip"]
    srt = lib.get_item(A, s["v"][0])["srt"]
    code, r = call(A, "POST", "/items/delete", body={"ids": [s["v"][0], s["v"][0]]})
    assert code == 200 and r["deleted"] == 1
    assert lib.get_item(A, s["v"][0], ready_only=False) is None and f"{A}:{s['v'][0]}" not in venv.vec.data
    assert not [k for k in keys(venv) if s["v"][0] in k]
    assert lib.table().get_item(Key={"user_id": A, "sk": f"kv#{srt}"}).get("Item") is None and lib.table().get_item(Key={"user_id": A, "sk": f"cm#{cid}#{srt}"}).get("Item") is None
    st = lib.stats(A)
    assert st["nv"] == 1 and st["n"] == 3 and st["vb"] == CLIP_BYTES and st["used"] == CLIP_BYTES + sum(lib.get_item(A, p)["size_b"] for p in s["p"])
    assert call(A, "GET", "/collections")[1]["collections"][0]["counts"] == {"photo": 1, "video": 0, "all": 1}
    assert V.get_record(A, clip) is None and V.find_by_hash(A, f"{sha_of('v1' + A)}:n") is None                  # the record that carried it, and the same-file pointer
    assert lib.table().get_item(Key={"user_id": A, "sk": f"h#{sha_of('v1' + A)}"}).get("Item") is None
    assert call(A, "GET", "/items", query={"kind": "video"})[1]["items"][0]["id"] == s["v"][1]
    again = keep(A, make_clip(A, seed="v1", summary="Waves roll onto a beach."))                                  # the same file can be added again afterwards
    assert again[1]["status"] == "added"
    assert call(A, "GET", "/summary")[1]["years"][0]["count"] >= 1


def test_a_mixed_batch_delete_and_delete_all_leave_nothing_of_the_account_and_nothing_of_others(venv):
    sa, sb = seed_library(venv), kept(B, seed="b-video")
    upload(B, color=(9, 9, 9))
    b_before = (keys(venv, prefix=f"v/{B}/"), lib.stats(B))
    assert call(A, "POST", "/items/delete", body={"ids": [sa["p"][0], sa["v"][1]]})[1]["deleted"] == 2
    assert lib.stats(A)["nv"] == 1 and lib.stats(A)["n"] == 2
    assert call(A, "POST", "/delete-all", body={"confirm": "DELETE"})[1]["photos"] == 3                            # 2 photos + 1 video rows are all `m#` rows
    assert keys(venv, prefix=f"v/{A}/") == [] and keys(venv, prefix=f"o/{A}/") == [] and keys(venv, prefix=f"t/{A}/") == []
    rows = lib.table().query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(A))["Items"]
    assert rows == [] and not [k for k in venv.vec.data if k.startswith(A)]
    assert not [r for r in V._table().query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(f"vidrec:{A}"))["Items"] if r.get("kept")]
    assert (keys(venv, prefix=f"v/{B}/"), lib.stats(B)) == b_before and V.get_record(B, lib.get_item(B, sb)["clip"])["kept"] == sb


def test_the_clip_api_never_deletes_a_clip_the_library_keeps_and_says_where_it_went(venv):
    from tests.test_video_upload import call as clip_call
    mid = kept(A, seed="viaapi")
    cid = lib.get_item(A, mid)["clip"]
    ev = {"requestContext": {"authorizer": {"claims": {"sub": A}}, "http": {"method": "GET"}}, "rawPath": f"/users/{A}/video-uploads/{cid}", "pathParameters": {"user_id": A, "clip_id": cid}, "headers": {}}
    out = json.loads(vidup_api.handler(ev, None)["body"])["clip"]
    assert out["kept"] is True and out["library_id"] == mid and out["ready"] and "thumb_url" not in out and "mezz" not in json.dumps(out)
    ev["requestContext"]["http"]["method"] = "DELETE"
    assert vidup_api.handler(ev, None)["statusCode"] == 204
    assert keys(venv, prefix=f"v/{A}/") == [f"v/{A}/{mid}.mp4"] and V.get_record(A, cid)["kept"] == mid and call(A, "GET", "/items/{item_id}", item_id=mid)[0] == 200


def test_the_same_file_added_in_create_after_it_was_kept_is_answered_as_a_duplicate_without_a_slot(venv, monkeypatch):
    mid = kept(A, seed="again")
    cid = lib.get_item(A, mid)["clip"]
    monkeypatch.setattr(vidup_api, "_s3c", venv.s3)
    ev = {"requestContext": {"authorizer": {"claims": {"sub": A}}, "http": {"method": "POST"}}, "rawPath": f"/users/{A}/video-uploads", "pathParameters": {"user_id": A}, "headers": {},
          "body": json.dumps({"size_bytes": 3_000_000, "content_type": "video/mp4", "use_audio": False, "sha256": sha_of("again" + A)})}
    r = vidup_api.handler(ev, None)
    b = json.loads(r["body"])
    assert r["statusCode"] == 200 and b["duplicate"] is True and b["clip"]["id"] == cid and b["clip"]["library_id"] == mid        # no upload, no analysis, no count
    assert V.used_today(A) == 0


# ======================================================================== using a library video in Create
def go(launcher, ids, rid, user=A, **extra):
    body = {"prompt": "My cat and the beach this summer", "target_minutes": 0.5, "client_request_id": rid, "library_media": ids, **extra}
    return launcher.handler(_event(user=user, body=body), None)


def test_a_library_video_is_attached_as_a_clip_with_its_stored_description_no_upload_and_no_second_model_cost(launcher, venv):
    s = seed_library(venv)
    r = go(launcher, [s["p"][0], s["v"][0], s["v"][1]], "attach-test-001")
    assert r["statusCode"] == 202, r["body"]
    sent = json.loads(launcher.fake.calls[0]["input"])
    from common.photo_ids import video_media_id
    own = video_media_id(sent["video_id"], s["p"][0])   # R255 (fa568624): the video takes ITS OWN copy of the photo, under an id no other video has (it was the library id, one shared key)
    assert own != s["p"][0] and sent["media"] == [own] and "library_media" not in sent                             # the photo went the photo way
    clips = sent["video_assets"]
    assert [c["id"] for c in clips] == ["V1", "V2"] and clips[0]["summary"] == "Waves roll onto a beach." and clips[0]["lines"][0] == "waves roll in" and clips[0]["audio"] is False
    assert clips[0]["clip"] == lib.get_item(A, s["v"][0])["clip"] and clips[1]["summary"] == "A cat sleeps on a sofa."
    pfx = f"generation/v2/{sent['video_id']}/assets/"
    assert [o for o in keys(venv, "assets-bucket", pfx)] == [pfx + "uclip_V1.mp4", pfx + "uclip_V2.mp4"]           # copied from the library copy into the video's own folder
    assert keys(venv, "assets-bucket", f"uploads/{A}/") == [f"uploads/{A}/{own}.jpg"]                              # R255: only the video's own copy, nothing under the library id
    assert not [k for k in keys(venv, VIDUP)]                                                                      # nothing was uploaded to or analysed by the clip pipeline
    sent_row = launcher._dynamodb.Table(os.environ.get("VIDEOS_TABLE", "Videos")).get_item(Key={"video_id": sent["video_id"]}).get("Item")
    assert float(sent_row["c_vidup"]) == pytest.approx(0.0042)                                                    # the analysis cost of the two clips, charged to this first video
    assert V.get_record(A, clips[0]["clip"])["charged_to"] == sent["video_id"]
    r2 = go(launcher, [s["v"][0]], "attach-test-002")
    row2 = launcher._dynamodb.Table("Videos").get_item(Key={"video_id": json.loads(launcher.fake.calls[1]["input"])["video_id"]}).get("Item")
    assert r2["statusCode"] == 202 and float(row2.get("c_vidup") or 0) == 0.0                                      # a later video using the same library video carries no cost


def test_the_same_clip_named_twice_is_one_clip_and_the_plan_counts_library_videos_as_clips(launcher, venv):
    s = seed_library(venv)
    cid = lib.get_item(A, s["v"][0])["clip"]
    assert go(launcher, [s["v"][0]], "attach-test-003", video_assets=[cid])["statusCode"] == 202
    assert len(json.loads(launcher.fake.calls[0]["input"])["video_assets"]) == 1                                  # one clip, named by id and by library id
    third = kept(A, seed="v3")
    opts = {"library_media": [s["v"][0], s["v"][1], third, s["p"][0]], "target_minutes": 0.25}
    assert launcher.split_library_videos(A, opts, "en") is None
    assert len(opts["video_assets"]) == 3 and opts["library_media"] == [s["p"][0]]                                 # videos left the photo list and became clips
    # R230/R231 (38ef6b6b, 30 Nov 2026): no separate cap on clips any more (Free had 2 per video, code `plan_video_clips`; the launcher refused more than 6). Photos and videos share ONE
    # total per video, the plan's (Free 30, Pro 200). The gate still sees library videos as clips: they count in that total, and the refusal names photos AND videos (`plan.media`).
    plans.check_create(dict(opts), "free", plans.config())                                                         # 3 clips + 1 library photo = 4 of 30
    full = dict(opts, media=[format(n, "016x") for n in range(26)])                                                # 3 + 1 + 26 = 30: exactly the Free total
    plans.check_create(dict(full), "free", plans.config())
    over = dict(opts, media=[format(n, "016x") for n in range(27)])                                                # 31
    with pytest.raises(plans.PlanError) as e:
        plans.check_create(dict(over), "free", plans.config())
    assert (e.value.code, e.value.key, e.value.requires_plan, e.value.limit, e.value.params["picked"]) == ("plan_photos", "plan.media", "pro", {"photos_per_video": 30}, 31)
    plans.check_create({**over, "video_assets": opts["video_assets"][:2]}, "free", plans.config())                 # one library video fewer and the same photos fit: the videos are what was counted
    plans.check_create(dict(over), "pro", plans.config())
    many = [kept(A, seed=f"m{n}") for n in range(7)]
    seven = {"library_media": many}
    assert launcher.split_library_videos(A, seven, "en") is None and len(seven["video_assets"]) == 7 and "library_media" not in seven   # R230: 7 library videos are fine (the backstop is the technical total, common/vidup.MAX_IDS_PER_VIDEO)
    assert V.MAX_IDS_PER_VIDEO == plans.TECHNICAL_MAX_PHOTOS
    only = {"library_media": [s["v"][0]]}
    assert launcher.split_library_videos(A, only, "en") is None and "library_media" not in only


def test_nobody_can_attach_somebody_elses_library_video_or_one_that_is_gone(launcher, venv):
    mine, theirs = kept(A, seed="mine"), kept(B, seed="theirs")
    assert go(launcher, [theirs], "attach-test-006")["statusCode"] == 400                                          # not in A's library: the photo step says so
    assert go(launcher, [mine, "e" * 16], "attach-test-007")["statusCode"] == 400
    call(A, "POST", "/items/delete", body={"ids": [mine]})
    assert go(launcher, [mine], "attach-test-008")["statusCode"] == 400
    assert launcher.fake.calls == [] and keys(venv, "assets-bucket") == []                                         # nothing copied, nothing started, nothing charged


def test_a_library_video_clip_survives_the_clip_record_losing_its_files_in_the_clip_bucket(launcher, venv):
    s = seed_library(venv)
    for k in keys(venv, VIDUP):
        venv.s3.delete_object(Bucket=VIDUP, Key=k)
    assert go(launcher, [s["v"][0]], "attach-test-009")["statusCode"] == 202                                       # it reads the library copy, never the clip bucket


def test_the_request_check_sees_what_a_library_video_shows(venv, monkeypatch):
    import video_brief
    s = seed_library(venv)
    got = video_brief._clips(A, {"library_media": [s["v"][0], s["p"][0], "z" * 16], "video_assets": []})
    assert got == [{"lines": ["waves roll in", "foam on sand", "a gull lands", "the sun glints"], "summary": "Waves roll onto a beach."}]


# ======================================================================== account deletion
def test_account_deletion_removes_the_videos_files_rows_vectors_and_clip_records_of_that_person_only(both):
    from tests.test_account_deletion import A as UA, B as UB, VA1, VB1, finish, seed

    w = both
    seed(w, UA, VA1)
    seed(w, UB, VB1)
    for u in (UA, UB):
        mid, cid = "0f0f0f0f0f0f0f0f", "9" * 32
        w.s3.put_object(Bucket=os.environ["MEDIA_BUCKET"], Key=f"v/{u}/{mid}.mp4", Body=b"x")
        w.s3.put_object(Bucket=os.environ["MEDIA_BUCKET"], Key=f"v/{u}/{mid}.m4a", Body=b"x")
        w.ddb.Table("Media").put_item(Item={"user_id": u, "sk": f"m#{mid}", "st": "ready", "kind": "video", "clip": cid})
        w.ddb.Table("Media").put_item(Item={"user_id": u, "sk": f"kv#2024-07-14T10:00:00#{mid}", "mid": mid, "txt": "x"})
        w.ddb.Table("Usage").put_item(Item={"user_id": f"vidrec:{u}", "day": cid, "status": "ready", "kept": mid})
    from common import deletion

    deletion.create_job(UA, UA, now=1_800_000_000)
    assert finish(UA).status == "done"
    media = os.environ["MEDIA_BUCKET"]
    left = sorted(o["Key"] for o in w.s3.list_objects_v2(Bucket=media).get("Contents", []))
    assert not [k for k in left if f"/{UA}/" in k] and f"v/{UB}/0f0f0f0f0f0f0f0f.mp4" in left and f"v/{UB}/0f0f0f0f0f0f0f0f.m4a" in left
    assert not w.ddb.Table("Media").query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(UA))["Items"]
    assert len(w.ddb.Table("Media").query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(UB))["Items"]) >= 3
    assert not w.ddb.Table("Usage").query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(f"vidrec:{UA}"))["Items"]
    assert w.ddb.Table("Usage").query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(f"vidrec:{UB}"))["Items"]
    assert f"{UA}:0f0f0f0f0f0f0f0f" in w.vec.deleted and f"{UB}:0f0f0f0f0f0f0f0f" not in w.vec.deleted


from tests.test_deletion_wiring import both, world  # noqa: E402,F401  (fixtures)


# ======================================================================== what it costs at the caps
def test_the_proposed_caps_cost_a_few_percent_of_the_plan_price_at_list_prices():
    """R186 (raw originals): S3 list prices (us/eu): Intelligent-Tiering frequent $0.023 per GB-month (the first 30 days), infrequent $0.0125, archive-instant $0.004 (after 90 days); monitoring $0.0025
    per 1,000 objects. The table of docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 5 is computed here."""
    first_month, at_rest, old = 0.023, 0.0125, 0.004
    expect = {"free": (0.023, 0.013, 0.004), "pro": (1.38, 0.75, 0.24), "max": (4.60, 2.50, 0.80)}   # R216: 60 and 200 GB
    for plan in plans.ORDER:
        r = plans.PLANS[plan]
        items, nbytes = r["library_videos"], r["library_video_bytes"]
        gb = nbytes / 1e9
        month, rest, cold = (gb * rate for rate in (first_month, at_rest, old))
        assert [round(x, 3) for x in (month, rest, cold)] == pytest.approx(expect[plan], abs=0.006)
        price = {"free": None, "pro": 20.00, "max": 100.00}[plan]
        if price:
            assert month / price < 0.12                                                                            # the first month at the byte cap, the dearest storage rate: 9.2 % and 11.5 % of the price (R216)
        assert items / 1000 * 0.0025 < 0.003                                                                       # monitoring of every object at the item cap: a third of a cent
    assert plans.PLANS["max"]["library_video_bytes"] / 1e9 * first_month < 4.7


@pytest.fixture(autouse=True)
def _photo_meta_consent_given_r351(monkeypatch):
    """R351: time and place are kept only for an account that gave the photo consent (tests/test_consents_r351.py covers the refusal). These tests are about what is done with the time and place."""
    from common import consents
    monkeypatch.setattr(consents, "photo_meta_allowed", lambda user: True)
