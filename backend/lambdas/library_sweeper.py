"""Hourly: slots that never got their file (the app was closed) give their reserved bytes back; a file that arrived but was never processed is processed now."""
import logging
import time
from typing import Any, Dict

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

import library_ingest
from common import library as lib
from common import library_video_raw as raw_video

logger = logging.getLogger()


def handler(event: Dict[str, Any], context: Any) -> Dict[str, int]:
    cutoff = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - lib.PENDING_MAX_AGE_S))
    released = processed = 0
    start = None
    while True:
        res = lib.table().query(IndexName="Pending", KeyConditionExpression=Key("pend").eq("1") & Key("created").lt(cutoff), **({"ExclusiveStartKey": start} if start else {}))
        for it in res.get("Items", []):
            user, mid = it["user_id"], it["sk"][2:]
            if raw_video.is_raw(it):   # a video stored as it is: abandoned uploads, a worker that died, failed and rejected rows (common/library_video_raw.sweep)
                try:
                    done = raw_video.sweep(user, mid, it)
                    released += 1 if done in ("abandoned", "removed") else 0
                except Exception:
                    logger.exception("sweeper could not handle a video")
                continue
            try:
                lib.s3().head_object(Bucket=lib.bucket(), Key=lib.orig_key(user, mid))
                exists = True
            except ClientError:
                exists = False
            if exists:
                try:
                    library_ingest.process(user, mid, attempt=library_ingest.FINAL_ATTEMPT)
                    processed += 1
                except Exception:
                    logger.exception("sweeper could not process a photo")
            else:
                lib.reject(user, mid)
                released += 1
        start = res.get("LastEvaluatedKey")
        if not start:
            break
    removed = 0
    tcut = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - raw_video.transient_days() * 86400))
    start = None
    while True:   # R251: transient videos (a phone video of any length attached to ONE Create) nobody used for N days: `created` is the time of last use
        res = lib.table().query(IndexName="Pending", KeyConditionExpression=Key("pend").eq(raw_video.TRANSIENT_PEND) & Key("created").lt(tcut), **({"ExclusiveStartKey": start} if start else {}))
        for it in res.get("Items", []):
            try:
                removed += 1 if raw_video.sweep(it["user_id"], it["sk"][2:], it) == "transient_removed" else 0
            except Exception:
                logger.exception("sweeper could not remove a transient video")
        start = res.get("LastEvaluatedKey")
        if not start:
            break
    logger.info("sweeper released=%s processed=%s transient_removed=%s", released, processed, removed)
    return {"released": released, "processed": processed, **({"transient_removed": removed} if removed else {})}
