"""Many small S3 calls at once (R230): a video can have 500 photos, and 500 HEADs or copies one after another do not fit the time of an API request (the launcher's 10 s)."""
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Iterable, List

WORKERS = 16   # boto3 clients are thread-safe


def run(fn: Callable[[Any], Any], items: Iterable[Any], workers: int = WORKERS) -> List[Any]:
    """`[fn(item) for item in items]`, `workers` at a time, results in the order of the items. The first exception is raised after every call has finished. A short list runs in place."""
    items = list(items)
    if len(items) <= 2:
        return [fn(it) for it in items]
    with ThreadPoolExecutor(max_workers=min(workers, len(items))) as ex:
        futures = [ex.submit(fn, it) for it in items]
        return [f.result() for f in futures]
