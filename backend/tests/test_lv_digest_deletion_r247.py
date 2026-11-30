"""R247, the video digest and account deletion: EVERY file of a person's digests (the digest, its posters, the run's work files) is under ONE prefix, `dg/<user>/`, and the deletion worker removes exactly that prefix of the digest
bucket (idempotent, one person only, skipped when the digest stack is not wired). CDK: names-only wiring behind `-c videoDigest=1`, least privilege (list under dg/*, delete under dg/*), no new resource in the main stack.
moto/fake AWS, no network."""
import json
import os
import sys

import pytest

from common import deletion
from lv import digest as D
from tests.test_account_deletion import A, B, REGION, VA1, VB1, finish, seed, snapshot, world  # noqa: F401  (world is the fixture)

DIGEST = "lvd-test-bucket"


@pytest.fixture
def both(world, monkeypatch):  # noqa: F811
    w = world
    w.s3.create_bucket(Bucket=DIGEST, CreateBucketConfiguration={"LocationConstraint": REGION})
    monkeypatch.setenv("LVD_BUCKET", DIGEST)
    return w


def keys(w):
    return sorted(o["Key"] for o in w.s3.list_objects_v2(Bucket=DIGEST).get("Contents", []))


def seed_digests(w, user, n=2):
    for i in range(n):
        did = "dg" + ("%030x" % (i + 1))
        for rest in ("digest.json", "poster/m1.jpg", "poster/m2.jpg", "c/ffff/stt/x.json", "w/v1/transcript.json"):
            w.s3.put_object(Bucket=DIGEST, Key=D.prefix(user, did) + rest, Body=b"x")


def test_everything_of_a_digest_is_under_the_persons_prefix():
    assert deletion.DIGEST_PREFIXES == ("dg/{u}/",) and D.prefix("U", "dgX").startswith(deletion.DIGEST_PREFIXES[0].format(u="U"))
    import lv_digest_handlers as DH
    import lv_handlers as H
    ctx = {"digest": True, "user_id": "U-1234567", "job_id": "dgJ", "video_id": "v1"}
    for store in (H._store(ctx, "fp"), H._jobstore(ctx)):
        assert store.prefix.startswith("dg/U-1234567/dgJ/")                                                         # chunk results and work files: inside the digest's own folder
    assert not H._jobstore({**ctx, "digest": False}).prefix.startswith("dg/")                                       # the customer long-video path is unchanged


def test_account_deletion_removes_only_this_users_digest_files(both):
    w = both
    seed_digests(w, A)
    seed_digests(w, B)
    assert deletion.inventory(A)["digest_files"] == 10
    assert deletion.step_vidup(A, deletion.Budget()) == {"digest_files": 10}
    assert deletion.step_vidup(A, deletion.Budget()) == {"digest_files": 0}                                         # again: nothing left, no error
    assert all(k.startswith(f"dg/{B}/") for k in keys(w)) and len(keys(w)) == 10                                    # B untouched


def test_the_whole_account_deletion_covers_the_digest_bucket_and_the_recheck_catches_a_late_digest(both):
    w = both
    seed(w, A, VA1)
    seed(w, B, VB1)
    seed_digests(w, A)
    seed_digests(w, B)
    deletion.create_job(A, A, now=1_800_000_000)
    seed_digests(w, A, n=1)                                                                                           # a digest that finished after the data steps ran
    assert finish(A).status == "done"
    assert not any(k.startswith(f"dg/{A}/") for k in keys(w)) and len([k for k in keys(w) if k.startswith(f"dg/{B}/")]) == 10
    assert all(v == 0 for v in snapshot(w, A).values())


def test_without_the_digest_stack_the_step_is_unchanged(world, monkeypatch):
    monkeypatch.delenv("LVD_BUCKET", raising=False)
    monkeypatch.delenv("VIDUP_BUCKET", raising=False)
    assert deletion.step_vidup(A, deletion.Budget()) == {"skipped": 1} and "digest_files" not in deletion.inventory(A)


def test_with_only_the_digest_stack_the_vidup_part_is_not_reported(both, monkeypatch):
    monkeypatch.delenv("VIDUP_BUCKET", raising=False)
    seed_digests(both, A, n=1)
    assert deletion.step_vidup(A, deletion.Budget()) == {"digest_files": 5}


# ------------------------------------------------------------------ CDK
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


@pytest.fixture(scope="module")
def tpl():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template
    sys.path.insert(0, ROOT)
    sys.path.insert(0, os.path.join(ROOT, "lambdas"))
    cwd = os.getcwd()
    os.chdir(ROOT)
    os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
    try:
        from backend_stack import BackendStack
        out = {}
        for name, ctx in (("off", {}), ("on", {"videoDigest": "1"})):
            app = cdk.App(context={"stage": "qa", "engine": "v2", **ctx}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), f"vmk-lvd-wire-{name}"))
            st = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                              env=cdk.Environment(account="123456789012", region="eu-west-1"))
            out[name] = Template.from_stack(st).to_json()
        yield out
    finally:
        os.chdir(cwd)


def _flat(x):
    if isinstance(x, str):
        return [x]
    if isinstance(x, list):
        return [y for i in x for y in _flat(i)]
    return [json.dumps(x)]


def _worker(t):
    (k, v), = [(k, v) for k, v in t["Resources"].items() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("Handler") == "account_deleter.handler"]
    return v


def test_the_worker_is_wired_by_name_to_the_digest_bucket_only_with_the_flag(tpl):
    assert "LVD_BUCKET" not in _worker(tpl["off"])["Properties"]["Environment"]["Variables"]
    on = _worker(tpl["on"])
    assert on["Properties"]["Environment"]["Variables"]["LVD_BUCKET"] == "videomk-qa-lvd-123456789012"
    assert len(tpl["on"]["Resources"]) == len(tpl["off"]["Resources"])                                           # names only: no new resource in the main stack


def test_the_worker_can_list_and_delete_only_under_dg_in_the_digest_bucket(tpl):
    t = tpl["on"]
    role = _worker(t)["Properties"]["Role"]["Fn::GetAtt"][0]
    st = [s for p in t["Resources"].values() if p["Type"] == "AWS::IAM::Policy" and {"Ref": role} in p["Properties"]["Roles"] for s in p["Properties"]["PolicyDocument"]["Statement"]]
    mine = [s for s in st if "videomk-qa-lvd-123456789012" in json.dumps(s["Resource"])]
    assert sorted(a for s in mine for a in _flat(s["Action"])) == ["s3:DeleteObject", "s3:ListBucket"]
    dele = [s for s in mine if s["Action"] == "s3:DeleteObject"][0]
    assert _flat(dele["Resource"]) == ["arn:aws:s3:::videomk-qa-lvd-123456789012/dg/*"]
    lst = [s for s in mine if s["Action"] == "s3:ListBucket"][0]
    assert lst["Condition"] == {"StringLike": {"s3:prefix": ["dg/*"]}}
