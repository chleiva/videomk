#!/bin/bash
# R428 user data of the one-off sound-effects generation instance (CPU, Ubuntu 22.04, eu-west-1, account QA). Created ad hoc with the CLI (backend/scripts/sfx_r428/run_ec2.py), never with CDK.
# No token, no secret: the model files come from a private S3 prefix (copied from the owner's own Hugging Face download), the role reads and writes only s3://BUCKET/lab/avatars/sfx_r428/.
# Guardrails (each independent): (1) the machine powers off at the deadline and shutdown behaviour is TERMINATE, so nothing keeps billing; (2) a second timer does the same;
# (3) the script powers off at the end of the job; (4) the launcher terminates it explicitly and then sweeps every region.
shutdown -h +__MINUTES__ "sfx r428 deadline"
nohup bash -c 'sleep __SECONDS_PLUS__; shutdown -h now' >/dev/null 2>&1 &
exec > /var/log/sfx.log 2>&1
set -u
B=__BUCKET__
P=lab/avatars/sfx_r428/
export DEBIAN_FRONTEND=noninteractive
apt-get update -y && apt-get install -y python3-boto3 curl
mkdir -p /lab && cd /lab
cat > /lab/sync_log.py <<'EOF'
import boto3, sys
boto3.client("s3", region_name="eu-west-1").upload_file("/var/log/sfx.log", "__BUCKET__", "lab/avatars/sfx_r428/sfx.log")
EOF
( while true; do python3 /lab/sync_log.py; sleep 45; done ) &
cat > /lab/fetch.py <<'EOF'
import boto3, os, sys
b = boto3.client("s3", region_name="eu-west-1")
bucket = "__BUCKET__"
pre = "lab/avatars/sfx_r428/"
snap = "/lab/hf/hub/models--stabilityai--stable-audio-3-small-sfx/snapshots/model0"
os.makedirs(snap, exist_ok=True)
os.makedirs("/lab/hf/hub/models--stabilityai--stable-audio-3-small-sfx/refs", exist_ok=True)
open("/lab/hf/hub/models--stabilityai--stable-audio-3-small-sfx/refs/main", "w").write("model0")
pg = b.get_paginator("list_objects_v2")
for page in pg.paginate(Bucket=bucket, Prefix=pre + "model/"):
    for o in page.get("Contents", []):
        rel = o["Key"][len(pre + "model/"):]
        if not rel or rel.endswith("/"):
            continue
        dst = os.path.join(snap, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        b.download_file(bucket, o["Key"], dst)
        print("model", rel, os.path.getsize(dst), flush=True)
for name in ("sa3.tar.gz", "scripts.tar.gz"):
    b.download_file(bucket, pre + name, "/lab/" + name)
EOF
python3 /lab/fetch.py
tar xzf /lab/sa3.tar.gz -C /lab && tar xzf /lab/scripts.tar.gz -C /lab
curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin sh
cd /lab
uv venv --python 3.12 venv
uv pip install --python venv/bin/python torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/__TORCH_INDEX__
uv pip install --python venv/bin/python ./sa3 boto3 soundfile
echo "install done $(date -u +%T)"
HF_HOME=/lab/hf venv/bin/python -c "from huggingface_hub import snapshot_download; snapshot_download('laion/clap-htsat-unfused')"   # LAION-CLAP (Apache-2.0), public, no token
export HF_HOME=/lab/hf HF_HUB_OFFLINE=1
nproc; free -m | head -2
venv/bin/python /lab/sfx_r428/__JOB__ || { echo "GENERATION FAILED $(date -u +%T): waiting 20 minutes for a person to look (the deadline timer still applies)"; python3 /lab/sync_log.py; sleep 1200; }
echo "job finished $(date -u +%T)"
python3 /lab/sync_log.py
shutdown -h now "sfx r428 job done"
