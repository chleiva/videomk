"""Pay metrics (R276): CloudWatch Embedded Metric Format lines on stdout, so no function needs PutMetricData. Namespace `videomk/Pay` (`videomk/<stage>/Pay` where the stage is not legacy:
the same METRIC_STAGE rule as the other namespaces). One line per call; never raises."""
import json
import os
import time
from typing import Dict, Optional


def namespace() -> str:
    stage = os.environ.get("METRIC_STAGE")
    return f"videomk/{stage}/Pay" if stage else "videomk/Pay"


def emit(name: str, value: float = 1, *, unit: str = "Count", dims: Optional[Dict[str, str]] = None) -> None:
    try:
        dims = {k: str(v) for k, v in (dims or {}).items()}
        line = {"_aws": {"Timestamp": int(time.time() * 1000), "CloudWatchMetrics": [{"Namespace": namespace(), "Dimensions": [list(dims)] if dims else [[]], "Metrics": [{"Name": name, "Unit": unit}]}]},
                name: value, **dims}
        print(json.dumps(line, separators=(",", ":")))
    except Exception:   # noqa: BLE001 - a metric never stops a payment
        pass
