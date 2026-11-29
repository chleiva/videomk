"""The cost ledger of one run, with a hard cap.

Every paid or metered step is one entry: kind "transcribe" (minutes billed), "bedrock" (tokens in/out, images), "compute" (seconds of local work, priced as the Lambda that would run it: 6 GB, list price).
`guard(stage, estimate_usd)` is called BEFORE each paid step: if spent so far + the step's estimate would pass the cap (env LV_MAX_USD, default 0.40) it raises CapExceeded and the step is not started.
The ledger is saved as JSON next to the other results of the run and printed as a table.
"""
import json
import os
import time
from contextlib import contextmanager
from typing import Any, Dict, List, Optional

DEFAULT_CAP_USD = 0.40
LAMBDA_USD_PER_GB_S = 0.0000166667
COMPUTE_GB = 6.0


class CapExceeded(Exception):
    def __init__(self, stage: str, spent: float, estimate: float, cap: float):
        super().__init__(f"cost cap: step '{stage}' would cost about {estimate:.4f} on top of {spent:.4f} spent; cap {cap:.2f} USD")
        self.stage, self.spent, self.estimate, self.cap = stage, spent, estimate, cap


def cap_from_env() -> float:
    try:
        return float(os.environ.get("LV_MAX_USD", DEFAULT_CAP_USD))
    except ValueError:
        return DEFAULT_CAP_USD


class Ledger:
    def __init__(self, cap_usd: Optional[float] = None, run_id: str = ""):
        self.cap = cap_from_env() if cap_usd is None else float(cap_usd)
        self.run_id = run_id
        self.entries: List[Dict[str, Any]] = []
        self.stages: Dict[str, float] = {}   # stage -> wall seconds

    def total(self) -> float:
        return round(sum(e["usd"] for e in self.entries), 6)

    def guard(self, stage: str, estimate_usd: float) -> None:
        if self.total() + float(estimate_usd) > self.cap + 1e-12:
            raise CapExceeded(stage, self.total(), float(estimate_usd), self.cap)

    def add(self, stage: str, kind: str, usd: float, **detail: Any) -> Dict[str, Any]:
        e = {"stage": stage, "kind": kind, "usd": round(float(usd), 6), **detail}
        self.entries.append(e)
        return e

    def add_transcribe(self, stage: str, billed_seconds: float, usd: float, **detail: Any) -> Dict[str, Any]:
        return self.add(stage, "transcribe", usd, billed_minutes=round(billed_seconds / 60.0, 3), **detail)

    def add_bedrock(self, stage: str, meta: Dict[str, Any], images: int = 0, **detail: Any) -> Dict[str, Any]:
        return self.add(stage, "bedrock", meta.get("cost_usd", 0.0), model=meta.get("model"), tokens_in=meta.get("tokens_in", 0), tokens_out=meta.get("tokens_out", 0),
                        cache_read=meta.get("cache_read_tokens", 0), cache_write=meta.get("cache_write_tokens", 0), images=images, **detail)

    @contextmanager
    def timed(self, stage: str, compute: bool = True):
        """Wall time of a stage; local work (compute=True) is also priced as the Lambda it would run on."""
        t0 = time.time()
        try:
            yield
        finally:
            dt = time.time() - t0
            self.stages[stage] = round(self.stages.get(stage, 0.0) + dt, 3)
            if compute:
                self.add(stage, "compute", dt * COMPUTE_GB * LAMBDA_USD_PER_GB_S, seconds=round(dt, 3), equivalent=True)

    def summary(self) -> Dict[str, Any]:
        by_kind: Dict[str, float] = {}
        for e in self.entries:
            by_kind[e["kind"]] = round(by_kind.get(e["kind"], 0.0) + e["usd"], 6)
        return {"run_id": self.run_id, "cap_usd": self.cap, "total_usd": self.total(), "by_kind": by_kind,
                "transcribe_minutes": round(sum(e.get("billed_minutes", 0.0) for e in self.entries if e["kind"] == "transcribe"), 3),
                "bedrock_tokens_in": sum(e.get("tokens_in", 0) for e in self.entries if e["kind"] == "bedrock"),
                "bedrock_tokens_out": sum(e.get("tokens_out", 0) for e in self.entries if e["kind"] == "bedrock"),
                "bedrock_images": sum(e.get("images", 0) for e in self.entries if e["kind"] == "bedrock"),
                "compute_seconds": round(sum(e.get("seconds", 0.0) for e in self.entries if e["kind"] == "compute"), 2),
                "wall_seconds_by_stage": dict(self.stages), "entries": self.entries}

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.summary(), f, indent=2, sort_keys=True)

    def table(self) -> str:
        s = self.summary()
        lines = [f"cost ledger  run={self.run_id or '-'}  total={s['total_usd']:.4f} USD  cap={self.cap:.2f}"]
        for e in self.entries:
            extra = {k: v for k, v in e.items() if k not in ("stage", "kind", "usd")}
            lines.append(f"  {e['stage']:<14}{e['kind']:<11}{e['usd']:>10.4f}  " + " ".join(f"{k}={v}" for k, v in extra.items() if k != "equivalent"))
        lines.append(f"  by kind: {s['by_kind']}   transcribe_min={s['transcribe_minutes']} images={s['bedrock_images']} tokens_in={s['bedrock_tokens_in']} out={s['bedrock_tokens_out']} compute_s={s['compute_seconds']}")
        return "\n".join(lines)
