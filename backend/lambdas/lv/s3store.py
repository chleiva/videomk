"""S3 side of the long-video stack: the same `get/put/has` interface as chunks.LocalStore (so `chunks.run_chunks` and the stage handlers resume from S3 exactly as the library run resumes from disk), raw object helpers, and the
fingerprint of an object (the ETag stands in for the four sampled blocks of `chunks.fingerprint_file`).

Layout of the work bucket (lifecycle rules in backend/lv_stack.py):
  orig/<user>/<id>.<ext>                       the person's original (7 days)
  work/<user>/<fingerprint>/<stage>/<key>.json chunk results of one FILE (scenes, speech to text): shared by every job on the same file of the same person, so a second question about a video does not pay twice (7 days)
  work/<job>/<video>/...                       what depends on the job (timeline windows, transcript, selection, cut list, mosaics) (7 days)
  res/<job>/<video>/result.json, summary.mp4   the delivered result (30 days)
  lv-scratch/<job>/<name>/in.flac, out.json    Transcribe input and output (1 day; the parse step deletes them at once)
  render/<job>/<video>/seg/NNNN.mp4            per-segment video files (1 day; the join deletes them)
"""
import hashlib
import json
from typing import Any, Dict, List, Optional


def fingerprint(bucket: str, key: str, etag: str, size: int) -> str:
    """Identity of an uploaded original: bucket, key, ETag and size (a re-upload to the same key changes the ETag)."""
    return hashlib.sha256(f"{bucket}|{key}|{str(etag).strip(chr(34))}|{int(size)}".encode()).hexdigest()[:32]


def _missing(e: Exception) -> bool:
    code = getattr(e, "response", {}).get("Error", {}).get("Code")
    return code in ("NoSuchKey", "404", "NotFound")


class S3Store:
    """JSON objects under `<prefix><key>.json`."""

    def __init__(self, bucket: str, prefix: str = "", client: Any = None):
        self.bucket, self.prefix, self._c = bucket, prefix, client

    @property
    def c(self) -> Any:
        if self._c is None:
            import boto3
            self._c = boto3.client("s3")
        return self._c

    def _k(self, key: str) -> str:
        return f"{self.prefix}{key}.json"

    def has(self, key: str) -> bool:
        try:
            self.c.head_object(Bucket=self.bucket, Key=self._k(key))
            return True
        except Exception as e:   # noqa: BLE001
            if _missing(e):
                return False
            raise

    def get(self, key: str) -> Optional[Any]:
        try:
            return json.loads(self.c.get_object(Bucket=self.bucket, Key=self._k(key))["Body"].read().decode("utf-8"))
        except Exception as e:   # noqa: BLE001
            if _missing(e):
                return None
            raise

    def put(self, key: str, obj: Any) -> None:
        self.c.put_object(Bucket=self.bucket, Key=self._k(key), Body=json.dumps(obj, ensure_ascii=False).encode("utf-8"), ContentType="application/json")

    def sub(self, prefix: str) -> "S3Store":
        return S3Store(self.bucket, self.prefix + prefix, self._c)


def presign_get(client: Any, bucket: str, key: str, seconds: int = 3600, filename: Optional[str] = None) -> str:
    params: Dict[str, Any] = {"Bucket": bucket, "Key": key}
    if filename:
        params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
    return client.generate_presigned_url("get_object", Params=params, ExpiresIn=seconds)


def delete_prefix(client: Any, bucket: str, prefix: str) -> int:
    """Delete every object under a prefix (a few at a time); returns how many. Used for the per-segment files and the Transcribe scratch."""
    n = 0
    token = None
    while True:
        kw: Dict[str, Any] = {"Bucket": bucket, "Prefix": prefix}
        if token:
            kw["ContinuationToken"] = token
        r = client.list_objects_v2(**kw)
        keys: List[Dict[str, str]] = [{"Key": o["Key"]} for o in r.get("Contents", [])]
        if keys:
            client.delete_objects(Bucket=bucket, Delete={"Objects": keys, "Quiet": True})
            n += len(keys)
        if not r.get("IsTruncated"):
            return n
        token = r.get("NextContinuationToken")
