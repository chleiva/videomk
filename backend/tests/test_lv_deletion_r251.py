"""R251, the privacy gap R247 found: the customer long-video stack (videomk-<stage>-lv) keeps a person's originals (`orig/<user>/`), account-level work files (`work/<user>/`) and, per JOB, work files, results and
per-segment renders (`work/<job>/`, `res/<job>/`, `render/<job>/`) plus the job row (with the prompt). Account deletion now removes all of it, one person only, idempotently, and the recheck sees what is left.
moto, no network."""
import boto3
import pytest

from common import deletion
from tests.test_account_deletion import A, B, REGION, VA1, VB1, finish, seed, snapshot, world  # noqa: F401  (world is the fixture)

LV, JOBS = "lv-test-bucket", "lv-test-jobs"


@pytest.fixture
def lvw(world, monkeypatch):  # noqa: F811
    w = world
    w.s3.create_bucket(Bucket=LV, CreateBucketConfiguration={"LocationConstraint": REGION})
    boto3.resource("dynamodb", region_name=REGION).create_table(
        TableName=JOBS, KeySchema=[{"AttributeName": "job_id", "KeyType": "HASH"}],
        AttributeDefinitions=[{"AttributeName": "job_id", "AttributeType": "S"}, {"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "created_at", "AttributeType": "S"}],
        GlobalSecondaryIndexes=[{"IndexName": "by_user", "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "created_at", "KeyType": "RANGE"}], "Projection": {"ProjectionType": "ALL"}}],
        BillingMode="PAY_PER_REQUEST")
    monkeypatch.setenv("LV_BUCKET", LV)
    monkeypatch.setenv("LV_JOBS_TABLE", JOBS)
    return w


def keys(w):
    return sorted(o["Key"] for o in w.s3.list_objects_v2(Bucket=LV).get("Contents", []))


def seed_lv(w, user, jobs=("job-a1", "job-a2")):
    for rest in ("orig/%s/up1", "orig/%s/up2", "work/%s/fp1/probe.json"):
        w.s3.put_object(Bucket=LV, Key=rest % user, Body=b"x")
    t = boto3.resource("dynamodb", region_name=REGION).Table(JOBS)
    for i, j in enumerate(jobs):
        for pre in ("work", "res", "render"):
            w.s3.put_object(Bucket=LV, Key=f"{pre}/{j}/v1/file", Body=b"x")
        t.put_item(Item={"job_id": j, "user_id": user, "created_at": f"2026-11-30T0{i}:00:00Z", "prompt": "my private prompt"})
    t.put_item(Item={"job_id": f"DAY#{user}#20261130", "n": 1})   # the daily counter has no user_id attribute: it is not in the index and holds no text


def rows(w):
    return boto3.resource("dynamodb", region_name=REGION).Table(JOBS).scan()["Items"]


def test_the_prefixes_cover_every_place_the_lv_code_writes():
    assert deletion.LV_USER_PREFIXES == ("orig/{u}/", "work/{u}/") and deletion.LV_JOB_PREFIXES == ("work/{j}/", "res/{j}/", "render/{j}/")


def test_deleting_an_account_removes_its_originals_work_files_results_renders_and_job_rows_and_only_its_own(lvw):
    w = lvw
    seed_lv(w, A)
    seed_lv(w, B, jobs=("job-b1",))
    inv = deletion.inventory(A)
    assert inv["lv_files"] == 3 + 6 and inv["lv_jobs"] == 2
    out = deletion.step_vidup(A, deletion.Budget())
    assert out["lv_files"] == 9 and out["lv_jobs"] == 2
    assert deletion.step_vidup(A, deletion.Budget()) == {"lv_files": 0, "lv_jobs": 0}                      # again: nothing left, no error
    left = keys(w)
    assert not any(f"/{A}/" in k or "job-a" in k for k in left) and sum(1 for k in left if f"/{B}/" in k) == 3 and sum(1 for k in left if "job-b1" in k) == 3
    assert sorted(r["job_id"] for r in rows(w)) == [f"DAY#{A}#20261130", f"DAY#{B}#20261130", "job-b1"]    # the jobs (and their prompts) of A are gone; B untouched


def test_the_whole_deletion_recheck_catches_a_job_that_finished_late(lvw):
    w = lvw
    seed(w, A, VA1)
    seed(w, B, VB1)
    seed_lv(w, A)
    deletion.create_job(A, A, now=1_800_000_000)
    seed_lv(w, A, jobs=("job-a3",))                                                                        # a long-video job that wrote after the data steps ran
    assert finish(A).status == "done"
    assert not any(f"/{A}/" in k or "job-a" in k for k in keys(w)) and all(v == 0 for v in snapshot(w, A).values())


def test_without_the_lv_stack_the_step_is_unchanged(world, monkeypatch):
    for k in ("LV_BUCKET", "LV_JOBS_TABLE", "VIDUP_BUCKET", "LVD_BUCKET"):
        monkeypatch.delenv(k, raising=False)
    assert deletion.step_vidup(A, deletion.Budget()) == {"skipped": 1} and "lv_files" not in deletion.inventory(A)


def test_with_the_bucket_but_no_jobs_table_the_account_level_files_still_go(lvw, monkeypatch):
    monkeypatch.delenv("LV_JOBS_TABLE")
    seed_lv(lvw, A)
    assert deletion.step_vidup(A, deletion.Budget()) == {"lv_files": 3}
    assert not any(f"/{A}/" in k for k in keys(lvw)) and sum(1 for k in keys(lvw) if "job-a" in k) == 6    # (the stack always names both; this is the guarded case)
