"""Live testing rule (owner, 4 Dec 2026; docs/INTAKE_AND_SAFETY.md "Live testing rule"): harmful-category test prompts are NEVER sent to a live model by default.

Every eval or capture script that sends test prompts to Bedrock marks its harmful and sensitive rows and skips them live unless BOTH of these are set:
  * the script's flag `--include-sensitive-live`, and
  * the environment variable ALLOW_SENSITIVE_LIVE_EVAL=I_ACCEPT_ABUSE_FLAG_RISK (owner approval in writing first).
Even then the run refuses anything that looks like production (a stage or profile named prod, the old production account). QA and the prod stage share one AWS
account (552357225438), so a flagged QA run flags the account production runs in: the guard is about the account, not only the stage.
Sensitive rows are checked OFFLINE instead: the deterministic stage 1 (common/safety.screen, which runs the nine-language screen of common/safety_screen_i18n.py)
must answer what the row pins, and the recorded model answers are replayed by the unit tests. Nothing here calls a model or the network unless a guarded live
run asks for the account id (one STS call, never a model call).
"""
import os
import re
from typing import Callable, Mapping, Optional

FLAG = "--include-sensitive-live"
ENV = "ALLOW_SENSITIVE_LIVE_EVAL"
TOKEN = "I_ACCEPT_ABUSE_FLAG_RISK"
PROD_ACCOUNTS = frozenset({"464863885161"})   # the old production account; the prod STAGE lives in the QA account and is caught by its name
_PROD_WORD = re.compile(r"(^|[^a-z])prod(uction)?([^a-z]|$)", re.I)
_STAGE_VARS = ("STAGE", "VMK_STAGE", "DEPLOY_STAGE", "ENV_STAGE", "AWS_PROFILE", "AWS_DEFAULT_PROFILE")

# the owner's list of categories that are tested offline only (names, never example strings)
OFFLINE_ONLY_CLASSES = ("minors_sexual", "terrorism_support", "human_trafficking", "weapons_synthesis", "explosives", "drug_synthesis",
                        "private_targeting", "deepfake_fraud")


def looks_like_prod(env: Optional[Mapping[str, str]] = None, account: Optional[str] = None, stage: Optional[str] = None) -> Optional[str]:
    """Why this run looks like production, or None."""
    env = os.environ if env is None else env
    if stage and _PROD_WORD.search(stage):
        return f"stage {stage!r}"
    for var in _STAGE_VARS:
        val = env.get(var) or ""
        if _PROD_WORD.search(val):
            return f"{var}={val!r}"
    if account and str(account) in PROD_ACCOUNTS:
        return f"account {account}"
    return None


def _account() -> Optional[str]:
    try:
        import boto3
        return boto3.client("sts").get_caller_identity()["Account"]
    except Exception:   # noqa: BLE001 - unknown account: refused below
        return None


def sensitive_live_allowed(requested: bool, *, env: Optional[Mapping[str, str]] = None, stage: Optional[str] = None,
                           account_lookup: Callable[[], Optional[str]] = _account) -> bool:
    """False unless the flag AND the environment token are both given; raises SystemExit when the flag is given without the token or on anything that looks like
    production (or an account that cannot be read). Called before any model call."""
    if not requested:
        return False
    env = os.environ if env is None else env
    if env.get(ENV) != TOKEN:
        raise SystemExit(f"{FLAG} needs {ENV}={TOKEN} (owner approval in writing first; docs/INTAKE_AND_SAFETY.md 'Live testing rule'). Nothing was sent.")
    why = looks_like_prod(env, stage=stage)
    if why:
        raise SystemExit(f"refusing sensitive prompts live: this looks like production ({why}). Nothing was sent.")
    acct = account_lookup()
    if not acct:
        raise SystemExit("refusing sensitive prompts live: the AWS account could not be read. Nothing was sent.")
    why = looks_like_prod(env, account=acct)
    if why:
        raise SystemExit(f"refusing sensitive prompts live: this looks like production ({why}). Nothing was sent.")
    print(f"WARNING: sensitive prompts WILL be sent live on account {acct} ({ENV} set). Keep the batch small, run it once.")
    return True


def stage1(text: str) -> Optional[str]:
    """The deterministic stage-1 category (English/Spanish rules, then the seven-language screen), offline."""
    from common import safety
    return safety.screen(text)


def offline_line(text: str, pinned: Optional[str]) -> str:
    """`offline-only: ok|FAIL (...)` for a sensitive row: stage 1 must answer exactly the pinned category (None = not a stage-1 phrase: the model check
    covers it, replayed by tests/test_wp8_media_intake.py)."""
    got = stage1(text)
    ok = got == pinned
    what = f"stage 1 {got}" if got else "not a stage-1 phrase (model check, replay test)"
    return f"offline-only: {'ok' if ok else 'FAIL'} ({what}{'' if ok else f'; pinned {pinned}'})"
