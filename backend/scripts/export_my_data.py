#!/usr/bin/env python3
"""Export ONE person's data from a stage as a zip (GDPR Art. 15 / 20; docs/gdpr/04_DATA_SUBJECT_REQUESTS_AND_BREACH_RUNBOOK.md). Needs AWS admin credentials for the stage's account; staff only,
after the person's request has been verified (the in-app route `GET /users/{user_id}/account` serves the signed-in person without staff).

  AWS_PROFILE=qa python backend/scripts/export_my_data.py you@example.com                 # export.json + files.json (names and sizes) -> videomk-export-<id8>.zip
  AWS_PROFILE=qa python backend/scripts/export_my_data.py <sub> --files --out /safe/dir    # also the picture and video FILES (can be large)
  python backend/scripts/export_my_data.py --self-test                                     # no AWS: builds an export from a fake world and checks the zip layout

Same document as the in-app export (common/data_export.py) plus: the Cognito profile (every attribute the pool holds, not only the token's claims), the pay stack's rows for the account when the stage
has `PAY_TABLE` (orders, subscriptions, checkout consent proof; provider ids only), and the file list. Never prints the content, only counts. Deliver the zip over a channel the person controls
(a time-limited link to an encrypted store); delete your copy afterwards. Defaults to stage qa; prod asks you to type prod. Read-only: nothing is written to AWS.
"""
import argparse
import io
import json
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

FILE_AREAS = (("ASSETS_BUCKET", ("videos/{u}/", "uploads/{u}/", "watermark/{u}/")), ("MEDIA_BUCKET", ("o/{u}/", "v/{u}/")))   # the person's own files: finished videos, uploads, saved watermark, My media originals and videos (thumbnails and working files are derived)


def pool_profile(idp, pool_id: str, user: str) -> dict:
    users = idp.list_users(UserPoolId=pool_id, Filter=f'sub = "{user}"', Limit=1)["Users"]
    if not users:
        return {}
    u = users[0]
    return {"username": u.get("Username"), "created": str(u.get("UserCreateDate")), "enabled": u.get("Enabled"), "status": u.get("UserStatus"), "attributes": {a["Name"]: a["Value"] for a in u.get("Attributes", [])}}


def pay_rows(user: str, ddb) -> list:
    """The pay stack's rows that carry this account (a filtered scan, like the deletion step: the table is small). Provider ids only; no card data exists here."""
    from boto3.dynamodb.conditions import Attr
    name = os.environ.get("PAY_TABLE")
    if not name:
        return []
    table, out, last = ddb.Table(name), [], None
    while True:
        res = table.scan(FilterExpression=Attr("user_id").eq(user) | Attr("pk").eq(f"USR#{user}") | Attr("pk").eq(f"LINK#USER#{user}"), **({"ExclusiveStartKey": last} if last else {}))
        out += res["Items"]
        last = res.get("LastEvaluatedKey")
        if not last:
            return out


def list_files(s3, user: str):
    for env, prefixes in FILE_AREAS:
        bucket = os.environ.get(env)
        if not bucket:
            continue
        for p in prefixes:
            token = None
            while True:
                res = s3.list_objects_v2(Bucket=bucket, Prefix=p.format(u=user), **({"ContinuationToken": token} if token else {}))
                for o in res.get("Contents", []):
                    yield bucket, o["Key"], int(o["Size"])
                token = res.get("NextContinuationToken")
                if not token:
                    break


def build_zip(user: str, profile: dict, ddb, s3, *, with_files: bool, out) -> dict:
    """Write the zip to the file object `out`; returns counts only."""
    from common import data_export
    doc = data_export.collect(user, profile)
    doc["payments"] = pay_rows(user, ddb)
    files = list(list_files(s3, user)) if s3 is not None else []
    counts = {k: (len(v) if isinstance(v, list) else len(v or {})) for k, v in doc.items() if k not in ("format", "user_id", "exported_at")}
    counts["files"] = len(files)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("export.json", json.dumps(doc, default=str, indent=2, sort_keys=True))
        z.writestr("files.json", json.dumps([{"bucket": b, "key": k, "bytes": n} for b, k, n in files], indent=2))
        z.writestr("README.txt", "Your VideoMK data.\nexport.json: profile, videos, media records, credit wallet and ledger, consents, payments (provider ids only).\n"
                                 "files.json: the list of your files; the folder files/ holds them when they were requested.\nTimes are UTC.\n")
        if with_files:
            for bucket, key, _ in files:
                z.writestr(f"files/{bucket}/{key}", s3.get_object(Bucket=bucket, Key=key)["Body"].read())
    return counts


def self_test() -> None:
    import boto3
    from moto import mock_aws
    with mock_aws():
        os.environ.update(AWS_DEFAULT_REGION="us-west-2", AWS_ACCESS_KEY_ID="testing", AWS_SECRET_ACCESS_KEY="testing", VIDEOS_TABLE="V", WALLET_TABLE="W", USAGE_TABLE="U", ASSETS_BUCKET="assets", PAY_TABLE="P")
        ddb = boto3.resource("dynamodb")
        for name, h, r in (("W", "user_id", "sk"), ("U", "user_id", "day"), ("P", "pk", "sk")):
            ddb.create_table(TableName=name, KeySchema=[{"AttributeName": h, "KeyType": "HASH"}, {"AttributeName": r, "KeyType": "RANGE"}], AttributeDefinitions=[{"AttributeName": h, "AttributeType": "S"}, {"AttributeName": r, "AttributeType": "S"}], BillingMode="PAY_PER_REQUEST")
        ddb.create_table(TableName="V", KeySchema=[{"AttributeName": "video_id", "KeyType": "HASH"}], BillingMode="PAY_PER_REQUEST", AttributeDefinitions=[{"AttributeName": "video_id", "AttributeType": "S"}, {"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "created_at", "AttributeType": "S"}],
                         GlobalSecondaryIndexes=[{"IndexName": "GSI_UserVideos", "KeySchema": [{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "created_at", "KeyType": "RANGE"}], "Projection": {"ProjectionType": "ALL"}}])
        s3 = boto3.client("s3")
        s3.create_bucket(Bucket="assets", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
        ddb.Table("V").put_item(Item={"video_id": "v1", "user_id": "me", "created_at": "2026-01-01T00:00:00Z", "prompt": "mine"})
        ddb.Table("V").put_item(Item={"video_id": "v2", "user_id": "you", "created_at": "2026-01-01T00:00:00Z", "prompt": "yours"})
        ddb.Table("P").put_item(Item={"pk": "ORD#web#o1", "sk": "META", "user_id": "me", "amount_minor": 499})
        s3.put_object(Bucket="assets", Key="videos/me/v1/final.mp4", Body=b"x")
        s3.put_object(Bucket="assets", Key="videos/you/v2/final.mp4", Body=b"y")
        buf = io.BytesIO()
        counts = build_zip("me", {"email": "me@example.com"}, ddb, s3, with_files=True, out=buf)
        z = zipfile.ZipFile(buf)
        names = sorted(z.namelist())
        doc = json.loads(z.read("export.json"))
        assert names == ["README.txt", "export.json", "files.json", "files/assets/videos/me/v1/final.mp4"], names
        assert [v["prompt"] for v in doc["videos"]] == ["mine"] and len(doc["payments"]) == 1 and "yours" not in z.read("export.json").decode() and counts["files"] == 1
    print("self-test ok", counts)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("who", nargs="?", help="the person's email or user id (the token `sub`)")
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--files", action="store_true", help="also download the files (large)")
    ap.add_argument("--out", default=".", help="folder for the zip")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.who:
        ap.error("who is required")
    if a.stage == "prod" and input("This reads a production account. Type prod to continue: ").strip() != "prod":
        sys.exit("cancelled")
    import account_admin   # the same stage and credential setup as the deletion tool (copies the deletion worker's environment, which names every table and bucket)
    import boto3
    session, out = account_admin.setup(a.stage)
    user = account_admin.find_user(session, os.environ["USER_POOL_ID"], a.who)
    profile = pool_profile(session.client("cognito-idp"), os.environ["USER_POOL_ID"], user)
    path = os.path.join(a.out, f"videomk-export-{user[:8]}.zip")
    with open(path, "wb") as f:
        counts = build_zip(user, profile, boto3.resource("dynamodb"), session.client("s3"), with_files=a.files, out=f)
    print(f"wrote {path}: {json.dumps(counts)}")   # counts only, never content


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    main()
