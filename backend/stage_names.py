"""Stage-scoped physical names (R265, docs/PRODUCTION_STAGE_PLAN_2026-11-30.md).

Two stages can live in ONE AWS account and region (the QA account holds `qa` and `prod`). Lambda functions, state machines and their log groups have account-wide names, so a
name without the stage in it belongs to whichever stage deployed first. Every name that did not carry the stage is built here:

    scoped("prod", "v2_plan") -> "videomk-prod-v2_plan"        scoped("qa", "v2_plan") -> "v2_plan"

The `qa` stage keeps its old names (stages.json `"legacyNames": true`): renaming a deployed function or state machine replaces it, and the QA data and executions stay where they are.
A new stage never has the flag, so a new stage is collision-free by construction. `tests/test_stage_names_r265.py` proves it by synthesizing both stages next to each other.
"""
import json
import os
from typing import Any, Dict, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCHER = "VideoGenerationSFLauncher"
_stages: Optional[Dict[str, Any]] = None


def stages() -> Dict[str, Any]:
    global _stages
    if _stages is None:
        with open(os.path.join(HERE, "stages.json")) as f:
            _stages = json.load(f)
    return _stages


def legacy(stage: Optional[str]) -> bool:
    """True where the stage keeps the names it had before stages shared an account (qa), and for an unknown or missing stage (tests that build a construct alone)."""
    if not stage:
        return True
    return bool((stages().get(stage) or {}).get("legacyNames", stage not in stages()))


def scoped(stage: Optional[str], name: str) -> str:
    """The physical name of a Lambda function or state machine (and so of its log group) in `stage`."""
    return name if legacy(stage) else f"videomk-{stage}-{name}"


def api_name(stage: Optional[str]) -> str:
    return "videomk-api" if legacy(stage) else f"videomk-{stage}-api"


def launcher(stage: Optional[str]) -> str:
    return scoped(stage, LAUNCHER)


def of(scope: Any, name: str) -> str:
    """`scoped` for a construct that only knows its scope: the stage comes from the CDK context (`-c stage=...`), which the main stack always has."""
    return scoped(scope.node.try_get_context("stage"), name)


def metric_ns(stage: Optional[str], base: str) -> str:
    """CloudWatch metric namespaces are one list per account and region too: `videomk/Plans` -> `videomk/prod/Plans` where the stage is not legacy. The functions get the same rule from the
    variable METRIC_STAGE (set only for such stages), so a stage's alarms read that stage's numbers and never the other one's."""
    return base if legacy(stage) else base.replace("videomk/", f"videomk/{stage}/", 1)


def metric_env(stage: Optional[str]) -> dict:
    return {} if legacy(stage) else {"METRIC_STAGE": str(stage)}
