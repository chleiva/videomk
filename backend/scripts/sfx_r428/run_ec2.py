#!/usr/bin/env python3
"""R428: launch the ONE short-lived instance that generates the sound-effects candidates (owner rule, 3 Dec 2026: generate on EC2, never on the Mac; USD 5 cap; self-terminating).

  run_ec2.py estimate                      print the worst-case cost and stop
  run_ec2.py up [--minutes 100]            upload sources, launch, print the instance id
  run_ec2.py wait [--minutes 100]          poll S3 until DONE (or the instance is gone), print progress; terminates on the deadline
  run_ec2.py fetch OUT_DIR                 download clips.tar.gz and the log
  run_ec2.py down                          terminate now (idempotent), delete the S3 working prefix
  run_ec2.py sweep                         list instances and volumes in EVERY region of the QA account

Guardrails: on-demand c7i.2xlarge (8 vCPU CPU, no GPU, no quota issue), instance-initiated-shutdown-behavior=terminate, `shutdown -h +N` as the first line of user data plus a second timer, tag expires=<UTC>,
no key pair, the default security group (no inbound rule from outside), the existing role `videomk-gpu-lab-instance` (SSM + S3 under lab/avatars/ only), root volume deleted on termination, no secret anywhere.
"""
import argparse
import datetime as dt
import io
import json
import os
import subprocess
import sys
import tarfile
import time

import boto3

PROFILE, REGION, ACCOUNT = "qa", "eu-west-1", "552357225438"
BUCKET = f"videomk-qa-{ACCOUNT}"
PREFIX = "lab/avatars/sfx_r428/"
ITYPE, USD_PER_HOUR = "c7i.2xlarge", 0.383   # on demand, eu-west-1, AWS price list 3 Dec 2026
DISK_GB, DISK_USD_GB_MONTH = 40, 0.08
INSTANCE_PROFILE = "videomk-gpu-lab-instance"
GPU_AMI_PARAM = "/aws/service/deeplearning/ami/x86_64/oss-nvidia-driver-gpu-pytorch-2.6-ubuntu-22.04/latest/ami-id"
JOB = {"gpu": False, "clear": True, "cmd": "generate_all.py /lab/out --bucket BUCKET --prefix PREFIX"}
AMI_PARAM = "/aws/service/canonical/ubuntu/server/22.04/stable/current/amd64/hvm/ebs-gp2/ami-id"
TAG = {"Key": "project", "Value": "videomk-sfx-r428"}
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(os.environ.get("SFX_STATE_DIR", "/tmp"), "sfx_r428_instance.json")
CAP_USD = 5.0


def session():
    s = boto3.Session(profile_name=PROFILE, region_name=REGION)
    if s.client("sts").get_caller_identity()["Account"] != ACCOUNT:
        sys.exit("refusing: not the QA account")
    return s


def worst_case(minutes: int) -> float:
    h = (minutes + 2) / 60
    return round(USD_PER_HOUR * h + DISK_GB * DISK_USD_GB_MONTH / 730 * h, 3)


def cmd_estimate(minutes: int) -> None:
    w = worst_case(minutes)
    print(f"{ITYPE} on demand {USD_PER_HOUR}/h, hard stop after {minutes} min: worst case USD {w} (cap {CAP_USD}); expected about 30-40 min = USD {worst_case(35)}")
    if w > CAP_USD:
        sys.exit("over the cap")


def sa3_tar() -> bytes:
    buf = io.BytesIO()
    src = os.environ["SA3_SRC"]   # a clean checkout of github.com/Stability-AI/stable-audio-3
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        t.add(src, arcname="sa3", filter=lambda ti: None if "/.git" in ti.name or ti.name.endswith("/.git") else ti)
    return buf.getvalue()


def scripts_tar() -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for f in sorted(x for x in os.listdir(HERE) if x.endswith(".py") and x != "run_ec2.py"):
            t.add(os.path.join(HERE, f), arcname="sfx_r428/" + f)
    return buf.getvalue()


def cmd_up(minutes: int) -> None:
    global ITYPE, USD_PER_HOUR
    if JOB["gpu"]:
        ITYPE, USD_PER_HOUR = "g4dn.xlarge", 0.587   # on demand, eu-west-1 (the G spot quota is 0 on this account; the on-demand G quota is 8 vCPUs)
    cmd_estimate(minutes)
    s = session()
    ec2, s3 = s.client("ec2"), s.client("s3")
    live = ghosts(s, REGION, tagged_only=True)
    if live:
        sys.exit(f"refusing: an R428 instance already exists: {live}")
    s3.put_object(Bucket=BUCKET, Key=PREFIX + "sa3.tar.gz", Body=sa3_tar())
    s3.put_object(Bucket=BUCKET, Key=PREFIX + "scripts.tar.gz", Body=scripts_tar())
    ud = open(os.path.join(HERE, "ec2_user_data.sh")).read().replace("__MINUTES_PLUS__", "").replace("__MINUTES__", str(minutes)).replace("__SECONDS_PLUS__", str((minutes + 5) * 60)).replace("__BUCKET__", BUCKET).replace("__TORCH_INDEX__", "cu126" if JOB["gpu"] else "cpu").replace("__JOB__", JOB["cmd"].replace("BUCKET", BUCKET).replace("PREFIX", PREFIX))
    ami = s.client("ssm").get_parameter(Name=GPU_AMI_PARAM if JOB["gpu"] else AMI_PARAM)["Parameter"]["Value"]
    if JOB["clear"]:   # a new run: no old DONE marker, log or results
        for k in ("DONE", "bench.json", "clips.tar.gz", "gen_log.jsonl", "sfx.log"):
            s3.delete_object(Bucket=BUCKET, Key=PREFIX + k)
    expires = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minutes + 5)).strftime("%Y-%m-%dT%H:%MZ")
    r = ec2.run_instances(
        ImageId=ami, InstanceType=ITYPE, MinCount=1, MaxCount=1, UserData=ud,
        IamInstanceProfile={"Name": INSTANCE_PROFILE},
        InstanceInitiatedShutdownBehavior="terminate",
        BlockDeviceMappings=[{"DeviceName": "/dev/sda1", "Ebs": {"VolumeSize": DISK_GB, "VolumeType": "gp3", "DeleteOnTermination": True}}],
        MetadataOptions={"HttpTokens": "required", "HttpEndpoint": "enabled"},
        TagSpecifications=[{"ResourceType": rt, "Tags": [TAG, {"Key": "expires", "Value": expires}, {"Key": "Name", "Value": "videomk-sfx-r428"}]} for rt in ("instance", "volume")])
    iid = r["Instances"][0]["InstanceId"]
    json.dump({"id": iid, "launched": time.time(), "minutes": minutes, "expires": expires}, open(STATE, "w"))
    print("launched", iid, "expires", expires)


def state() -> dict:
    return json.load(open(STATE))


def instance(s, iid):
    r = s.client("ec2").describe_instances(InstanceIds=[iid])["Reservations"]
    return r[0]["Instances"][0] if r else None


def cmd_wait(minutes: int) -> None:
    s = session()
    st = state()
    s3 = s.client("s3")
    last = ""
    while True:
        i = instance(s, st["id"])
        name = i["State"]["Name"] if i else "gone"
        try:
            s3.head_object(Bucket=BUCKET, Key=PREFIX + "DONE")
            print("DONE marker found; instance", name)
            return
        except Exception:   # noqa: BLE001
            pass
        try:
            log = s3.get_object(Bucket=BUCKET, Key=PREFIX + "sfx.log")["Body"].read().decode("utf-8", "replace").strip().splitlines()
            tail = log[-1] if log else ""
        except Exception:   # noqa: BLE001
            tail = "(no log yet)"
        if tail != last:
            print(f"[{int((time.time() - st['launched']) / 60)} min] {name}: {tail[:160]}", flush=True)
            last = tail
        if name in ("terminated", "shutting-down", "gone"):
            print("instance is gone without a DONE marker")
            return
        if time.time() - st["launched"] > (minutes + 3) * 60:
            print("deadline passed: terminating")
            cmd_down()
            return
        time.sleep(30)


def cmd_fetch(out_dir: str) -> None:
    s = session()
    os.makedirs(out_dir, exist_ok=True)
    s3 = s.client("s3")
    for k in ("clips.tar.gz", "gen_log.jsonl", "sfx.log"):
        s3.download_file(BUCKET, PREFIX + k, os.path.join(out_dir, k))
        print("fetched", k, os.path.getsize(os.path.join(out_dir, k)))


def cmd_down() -> None:
    s = session()
    ec2 = s.client("ec2")
    ids = [i["InstanceId"] for i in ghosts(s, REGION, tagged_only=True)]
    if ids:
        ec2.terminate_instances(InstanceIds=ids)
        print("terminating", ids)
        ec2.get_waiter("instance_terminated").wait(InstanceIds=ids)
        print("terminated")
    s3 = s.client("s3")
    pg = s3.get_paginator("list_objects_v2")
    for page in pg.paginate(Bucket=BUCKET, Prefix=PREFIX):
        for o in page.get("Contents", []):
            if "/model/" in o["Key"] and "--drop-model" not in sys.argv:   # the model copy stays until the whole job is over (re-uploading it takes about ten minutes)
                continue
            s3.delete_object(Bucket=BUCKET, Key=o["Key"])
    print("working prefix emptied")


def ghosts(s, region, tagged_only=False):
    ec2 = s.client("ec2", region_name=region)
    flt = [{"Name": "instance-state-name", "Values": ["pending", "running", "stopping", "stopped"]}]
    if tagged_only:
        flt.append({"Name": f"tag:{TAG['Key']}", "Values": [TAG["Value"]]})
    return [i for r in ec2.describe_instances(Filters=flt)["Reservations"] for i in r["Instances"]]


def cmd_sweep() -> None:
    s = session()
    bad = 0
    for reg in [r["RegionName"] for r in s.client("ec2").describe_regions(AllRegions=False)["Regions"]]:
        try:
            ec2 = s.client("ec2", region_name=reg)
            inst = ghosts(s, reg)
            vols = ec2.describe_volumes()["Volumes"]
            eips = ec2.describe_addresses()["Addresses"]
            snaps = ec2.describe_snapshots(OwnerIds=["self"])["Snapshots"]
        except Exception as e:   # noqa: BLE001
            print(reg, "cannot read:", str(e)[:80])
            continue
        bad += len(inst) + len(vols) + len(eips) + len(snaps)
        print(f"{reg}: instances={[i['InstanceId'] + ':' + i['State']['Name'] for i in inst]} volumes={len(vols)} addresses={len(eips)} snapshots={len(snaps)}")
    print("TOTAL things found:", bad)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["estimate", "up", "wait", "fetch", "down", "sweep"])
    ap.add_argument("arg", nargs="?")
    ap.add_argument("--minutes", type=int, default=100)
    ap.add_argument("--drop-model", action="store_true", help="down: also delete the model copy in S3")
    ap.add_argument("--gpu", action="store_true", help="g4dn.xlarge on demand with the CUDA build of torch")
    ap.add_argument("--job", help="the script line to run on the machine (default: the generation job); `bench.py BUCKET PREFIX` for the benchmark")
    a = ap.parse_args()
    JOB["gpu"] = a.gpu
    if a.job:
        JOB["cmd"] = a.job
    {"estimate": lambda: cmd_estimate(a.minutes), "up": lambda: cmd_up(a.minutes), "wait": lambda: cmd_wait(a.minutes), "fetch": lambda: cmd_fetch(a.arg or "."), "down": cmd_down, "sweep": cmd_sweep}[a.cmd]()
