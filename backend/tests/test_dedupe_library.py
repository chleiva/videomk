"""R271: the clean-up script for files that were added twice before (or through a path that fingerprints differently). moto, neutral fixtures, no network, no model.
Dry run changes nothing; --apply keeps the oldest, re-points collections and same-file keys, deletes the extras; a person's files are only ever compared with their own."""
import importlib.util
import os

import boto3
import pytest

from common import library as lib
from tests.test_media_library import A, B, call, env, jpeg, sha, upload   # noqa: F401  (env: the media library on moto)
from tests.test_media_videos import venv   # noqa: F401  (venv: the same with a video bucket)

_spec = importlib.util.spec_from_file_location("dedupe_library", os.path.join(os.path.dirname(__file__), "..", "scripts", "dedupe_library.py"))
D = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(D)
S3 = lambda: boto3.client("s3", region_name="us-west-2")   # noqa: E731


def clone(user, mid, *, added="2030-01-01T00:00:00", body=None):
    """A second item holding the same bytes, as an older app (or a path with another fingerprint) would have left it: its own id, its own hash key, same file."""
    it = dict(lib.get_item(user, mid))
    data = body if body is not None else S3().get_object(Bucket="media-bucket", Key=lib.orig_key(user, mid))["Body"].read()
    new = "c" + mid[1:]
    S3().put_object(Bucket="media-bucket", Key=lib.orig_key(user, new), Body=data)
    S3().put_object(Bucket="media-bucket", Key=lib.thumb_key(user, new), Body=b"t")
    it.update({"sk": f"m#{new}", "hash": sha(data) if body is not None else "f" * 63 + mid[0], "added": added, "srt": f"{added}#{new}"})
    it.pop("cols", None)
    lib.table().put_item(Item=it)
    lib.table().put_item(Item={"user_id": user, "sk": f"h#{it['hash']}", "mid": new})
    lib.table().update_item(Key={"user_id": user, "sk": "stats"}, UpdateExpression="ADD used :b, n :one", ExpressionAttributeValues={":b": int(it["size_b"]), ":one": 1})
    return new


def test_a_dry_run_counts_and_changes_nothing(env):
    mid = upload(A, jpeg((10, 120, 200)))
    other = upload(A, jpeg((200, 10, 10)))
    twin = clone(A, mid)
    before = lib.stats(A)
    out = D.run(apply=False, only_user=A, log=lambda *_: None)
    assert out["groups"] == 1 and out["extra_items"] == 1 and out["extra_bytes"] == lib.get_item(A, mid)["size_b"] and out["items_scanned"] == 3 and out["deleted"] == 0
    assert lib.stats(A) == before and lib.get_item(A, twin) and lib.get_item(A, other)
    S3().head_object(Bucket="media-bucket", Key=lib.orig_key(A, twin))


def test_apply_keeps_the_oldest_moves_collections_and_keys_and_frees_the_space(env):
    first = upload(A, jpeg((10, 120, 200)), taken="2024-01-01T10:00:00")
    twin = clone(A, first, added="2031-01-01T00:00:00")
    keep_id = min((first, twin), key=lambda m: lib.get_item(A, m)["added"])
    extra = twin if keep_id == first else first
    col = call(A, "POST", "/collections", body={"name": "Trip"})[1]["id"]
    call(A, "POST", "/collections/{collection_id}/items", collection_id=col, body={"add": [extra]})
    twin_hash = lib.get_item(A, extra)["hash"]
    out = D.run(apply=True, only_user=A, log=lambda *_: None)
    assert out["deleted"] == 1 and out["collections_added"] == 1
    assert lib.get_item(A, extra, ready_only=False) is None and lib.get_item(A, keep_id)
    assert lib.get_item(A, keep_id)["cols"] == {col}
    assert call(A, "GET", "/collections")[1]["collections"][0]["count"] == 1
    assert lib.stats(A)["n"] == 1 and lib.stats(A)["used"] == lib.get_item(A, keep_id)["size_b"]
    with pytest.raises(Exception):
        S3().head_object(Bucket="media-bucket", Key=lib.orig_key(A, extra))
    # the removed copy's own key leads to the kept photo: adding that file again is still "already there"
    res = lib.create_slots(A, [{"size": int(lib.get_item(A, keep_id)["size_b"]), "sha256": twin_hash}], consume=lambda u: None)["uploads"][0]
    assert res == {"index": 0, "status": "duplicate", "duplicate_of": keep_id}
    assert D.run(apply=True, only_user=A, log=lambda *_: None)["groups"] == 0   # a second run finds nothing


def test_same_size_different_bytes_is_not_a_duplicate_and_another_person_is_never_compared(env):
    mid = upload(A, jpeg((10, 120, 200)))
    data = S3().get_object(Bucket="media-bucket", Key=lib.orig_key(A, mid))["Body"].read()
    changed = bytearray(data)
    changed[len(changed) // 2] ^= 0xFF
    clone(A, mid, body=bytes(changed))
    assert D.run(only_user=A, log=lambda *_: None)["groups"] == 0
    theirs = upload(B, jpeg((10, 120, 200)))
    assert lib.get_item(B, theirs)["size_b"] == len(data)
    out = D.run(log=lambda *_: None)
    assert out["groups"] == 0 and out["users"] == 2


def _multipart(key, data, part):
    c = S3()
    mpu = c.create_multipart_upload(Bucket="media-bucket", Key=key)["UploadId"]
    parts = []
    for n, off in enumerate(range(0, len(data), part), 1):
        parts.append({"ETag": c.upload_part(Bucket="media-bucket", Key=key, UploadId=mpu, PartNumber=n, Body=data[off:off + part])["ETag"], "PartNumber": n})
    c.complete_multipart_upload(Bucket="media-bucket", Key=key, UploadId=mpu, MultipartUpload={"Parts": parts})


def _video_row(user, mid, added, size, hash_):
    lib.table().put_item(Item={"user_id": user, "sk": f"m#{mid}", "kind": "video", "raw": True, "st": "ready", "size_b": size, "ext": "mp4", "ct": "video/mp4", "added": added,
                               "created": added, "srt": f"{added}#{mid}", "hash": hash_, "w": 1, "h": 1, "dur": 1})
    lib.table().put_item(Item={"user_id": user, "sk": f"h#{hash_}", "mid": mid})


def test_big_videos_uploaded_in_parts_of_different_sizes_are_matched_by_the_server_fingerprint(venv):
    import random

    rnd = random.Random(7)
    data = bytes(rnd.getrandbits(8) for _ in range(256)) * (13 * 1024 * 1024 // 256)   # 13 MiB: more than three sampled blocks
    other = bytearray(data)
    other[100] ^= 0xFF   # a different first block
    for mid, body, part, added, h in (("a" * 16, data, 5 * 1024 * 1024, "2030-01-01T00:00:00", "1" * 64), ("b" * 16, data, 6 * 1024 * 1024, "2031-01-01T00:00:00", "2" * 64),
                                       ("c" * 16, bytes(other), 6 * 1024 * 1024, "2032-01-01T00:00:00", "3" * 64)):
        _multipart(f"v/{A}/{mid}/original.mp4", body, part)
        _video_row(A, mid, added, len(body), h)
    objs = D.listing(A)
    assert "-" in objs[f"v/{A}/{'a' * 16}/original.mp4"][1] and objs[f"v/{A}/{'a' * 16}/original.mp4"][1] != objs[f"v/{A}/{'b' * 16}/original.mp4"][1]   # the ETags differ: that is why the fingerprint is needed
    groups = D.find_groups(A)
    assert groups == [["a" * 16, "b" * 16]]
    assert D.fingerprint_of(f"v/{A}/{'a' * 16}/original.mp4", len(data)) == D.fingerprint_of(f"v/{A}/{'b' * 16}/original.mp4", len(data))
    from common import library_video_raw as R

    assert D.fingerprint_of(f"v/{A}/{'a' * 16}/original.mp4", len(data)) == R.fingerprint(A, "a" * 16, {"ext": "mp4", "size_b": len(data)})   # the script and the server say the same fingerprint
    out = D.run(apply=True, only_user=A, log=lambda *_: None)
    assert out["deleted"] == 1
    assert lib.get_item(A, "b" * 16, ready_only=False) is None and lib.get_item(A, "a" * 16) and lib.get_item(A, "c" * 16)
    assert lib.table().get_item(Key={"user_id": A, "sk": f"h#{'2' * 64}"})["Item"]["mid"] == "a" * 16


def test_apply_needs_the_second_confirmation(monkeypatch):
    with pytest.raises(SystemExit):
        D.main(["--apply", "--table", "t", "--bucket", "b"])


def test_the_shared_fingerprint_test_vector_is_what_the_server_computes(venv):
    """The same two numbers are pinned in the Android, iOS and web tests: byte i = (i * 31 + 7) mod 251. A client that reads 12 MiB must send exactly this for such a file."""
    from common import library_video_raw as R

    for n, expected in ((13_000_000, "b656aa407ceb505ab1e72945a9eb49f1cfed183d0100cb10997c3bc29277cbee"), (1_000_000, "607bd71e7d4f5231b70d41a8f9d5f7bf343626ea63500ac2deefed9dd0e658b6")):
        S3().put_object(Bucket="media-bucket", Key=f"v/{A}/{'b' * 16}/original.mp4", Body=bytes(((i * 31 + 7) % 251) for i in range(n)))
        assert R.fingerprint(A, "b" * 16, {"ext": "mp4", "size_b": n}) == expected
