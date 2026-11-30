#!/usr/bin/env python3
"""Usage: cdk deploy -c stage=qa  (or use scripts/deploy.sh). The stage selects account, region and names from stages.json."""
import json
import os

import aws_cdk as cdk

from backend_stack import BackendStack
from social_auth import flag as social_flag, missing_values

app = cdk.App()
cdk.Tags.of(app).add("project", "videomk")   # cost allocation: lets the AWS bill be split per project (activate the tag in Billing)
# R265: the launch flags of a stage live in stages.json ("context": {...}) so that ONE command deploys the same stack every time; a `-c key=value` on the command line still wins.
_ctx_stage = app.node.try_get_context("stage")
if _ctx_stage:
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as _f:
        _stage_cfg = json.load(_f).get(str(_ctx_stage)) or {}
    for _k, _v in (_stage_cfg.get("context") or {}).items():
        if app.node.try_get_context(_k) is None:
            app.node.set_context(_k, _v)
    if _stage_cfg.get("production"):   # R265: cost allocation: the guard stack's budget filters on this tag (qa gets none: its resources are not touched)
        cdk.Tags.of(app).add("stage", str(_ctx_stage))
    if _stage_cfg.get("deletionProtection"):   # production-like stage: retained DynamoDB tables also refuse delete-table (prod_guards.py)
        from prod_guards import DeletionProtect
        cdk.Aspects.of(app).add(DeletionProtect())
if app.node.try_get_context("site"):  # the public website (videomk.com): scripts/site.sh
    from site_stack import SiteStack
    SiteStack(app, "videomk-site", domain="videomk.com", phase=app.node.try_get_context("sitePhase") or "zone",
              site_dir=os.path.join(os.path.dirname(__file__), "build", "site"), env=cdk.Environment(account="464863885161", region="us-east-1"))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("appSite"):  # the web app (app.videomk.com, docs/WEB_REDESIGN_2026.md): scripts/site.sh app
    from app_site_stack import AppSiteStack
    AppSiteStack(app, "videomk-app-site", app_dir=os.path.join(os.path.dirname(__file__), "build", "app"), env=cdk.Environment(account="464863885161", region="us-east-1"))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("mail"):  # email forwarding for videomk.com (docs/EMAIL_FORWARDING.md): prod account, us-east-1, like the site
    from mail_forward import MailForwardStack, PROD_ACCOUNT, REGION, DEFAULT_FROM, DEFAULT_TO, ZONE_ID, _ctx_email
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != PROD_ACCOUNT:
        raise SystemExit(f"Refusing: the mail stack belongs to account {PROD_ACCOUNT} but credentials are for {_cli}.")
    _res = app.node.try_get_context("mailReservedConcurrency")
    MailForwardStack(app, "videomk-mail", forward_to=_ctx_email(app.node, "forwardTo", DEFAULT_TO), forward_from=_ctx_email(app.node, "forwardFrom", DEFAULT_FROM),
                     zone_id=str(app.node.try_get_context("mailZoneId") or ZONE_ID), reserved=int(_res) if _res else None, env=cdk.Environment(account=PROD_ACCOUNT, region=REGION))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("clipsAlarms"):  # the two alarms of library clips on demand (docs/CLIPS_ON_DEMAND.md): a tiny stack of its own, because the main one is near 500 resources
    from clips_obs import ClipsObsStack
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    ClipsObsStack(app, f"videomk-{_stage}-clips-obs", day_budget_usd=float(app.node.try_get_context("clipsDayBudgetUsd") or 10), stage=_stage, env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("objectTracer"):  # the whiteboard tracer function (docs/LIBRARY_ON_DEMAND.md part D): a small stack of its own, for the same reason
    from object_tracer import ObjectTracerStack
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != _cfg["account"]:
        raise SystemExit(f"Refusing: stage '{_stage}' belongs to account {_cfg['account']} but credentials are for {_cli}.")
    ObjectTracerStack(app, f"videomk-{_stage}-wb-tracer", stage=_stage, plan_model_id=str(app.node.try_get_context("planModelId") or ""),
                      env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("guard"):   # R265: the production safety net (docs/PRODUCTION_STAGE_PLAN_2026-11-30.md section 5): alerts topic, budget, API firewall, extra alarms, trail
    from guard_stack import GuardStack
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != _cfg["account"]:
        raise SystemExit(f"Refusing: stage '{_stage}' belongs to account {_cfg['account']} but credentials are for {_cli}.")
    _api_id = app.node.try_get_context("guardApiId")
    if not _api_id and not app.node.try_get_context("guardNoApi"):   # the REST API id is in the main stack's ApiUrl output (https://<id>.execute-api...); `-c guardNoApi=1` deploys everything but the firewall association
        import boto3
        from urllib.parse import urlsplit
        _out = boto3.Session(profile_name=_cfg["profile"], region_name=_cfg["region"]).client("cloudformation").describe_stacks(StackName=f"videomk-{_stage}")["Stacks"][0]["Outputs"]
        _api_id = urlsplit(next(o["OutputValue"] for o in _out if o["OutputKey"] == "ApiUrl")).netloc.split(".")[0]
    GuardStack(app, f"videomk-{_stage}-guard", stage=_stage, api_id=str(_api_id) if _api_id else None, budget_usd=float(app.node.try_get_context("budgetUsd") or 400),
               waf_rate_limit=int(app.node.try_get_context("wafRateLimit") or 4000), trail=str(app.node.try_get_context("guardTrail") or "1").lower() in ("1", "true"),
               lambda_concurrency_limit=int(app.node.try_get_context("lambdaConcurrencyLimit") or 400), env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("share"):  # share links for videos (docs/SHARE_PREVIEWS_2026-11-28.md): a small stack of its own, the main one is near 500 resources
    from share_stack import ShareStack
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != _cfg["account"]:
        raise SystemExit(f"Refusing: stage '{_stage}' belongs to account {_cfg['account']} but credentials are for {_cli}.")
    _pool, _clients = app.node.try_get_context("sharePoolId"), app.node.try_get_context("shareClientIds")
    if not _pool or not _clients or not app.node.try_get_context("shareVideosTable"):
        raise SystemExit("Pass -c sharePoolId=<Cognito user pool id> -c shareClientIds=<app client ids, comma separated> -c shareVideosTable=<the main stack's videos table name> (see the main stack's outputs and the doc).")
    ShareStack(app, f"videomk-{_stage}-share", stage=_stage, videos_table_name=str(app.node.try_get_context("shareVideosTable") or ""), assets_bucket=f"videomk-{_stage}-{_cfg['account']}",
               user_pool_id=str(_pool), client_ids=[c for c in str(_clients).split(",") if c], share_host=app.node.try_get_context("shareHost"), cert_arn=app.node.try_get_context("shareCertArn"),
               feedback_table_name=str(app.node.try_get_context("shareFeedbackTable") or "") or None,   # R269: the main stack's FeedbackTableName output; turns on "Report this video" on the public page
               env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("pay"):   # payments slice 1 (R279, docs/PAYMENTS_SLICE1_2026-11-30.md): Stripe on the web, a stack of its own; the main stack is at 483 of 500 resources and is not built here, so this flag cannot change it
    from backend_stack import _web_origins
    from pay_stack import PayStack, main_stack_values as _pay_main
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != _cfg["account"]:
        raise SystemExit(f"Refusing: stage '{_stage}' belongs to account {_cfg['account']} but credentials are for {_cli}.")
    _given = app.node.try_get_context("payMainValues")
    if _given:
        _main = json.loads(_given) if isinstance(_given, str) else _given
    else:
        import boto3
        _main = _pay_main(boto3.Session(profile_name=_cfg["profile"], region_name=_cfg["region"]), _stage)
    _live = app.node.try_get_context("payLivemode")
    PayStack(app, f"videomk-{_stage}-pay", stage=_stage, main=_main, web_origins=_web_origins(_cfg), is_prod=_stage == "prod",
             return_origin=str(app.node.try_get_context("payReturnOrigin") or ("https://app.videomk.com" if _stage == "prod" else "https://app.videomk.com")),
             stripe_secret_name=str(app.node.try_get_context("payStripeSecret") or "") or None, google_secret_name=str(app.node.try_get_context("payGoogleSecret") or "") or None,
             apple=str(app.node.try_get_context("payApple") or "") in ("1", "true"), apple_secret_name=str(app.node.try_get_context("payAppleSecret") or "") or None,   # R281: needs the layer built first (layers/build_layer.sh apple_deps)
             apple_environment=str(app.node.try_get_context("payAppleEnvironment") or "") or None, alert_email=str(app.node.try_get_context("payAlertEmail") or "") or None,
             livemode=None if _live is None else str(_live).lower() in ("1", "true"), duplicate_action=str(app.node.try_get_context("payDuplicateAction") or "alert"),
             silent_alarm=str(app.node.try_get_context("paySilentAlarm") or "") in ("1", "true"), env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("vidupStack"):   # video upload (docs/VIDEO_UPLOAD_2026-11-28.md): a stack of its own, near-500-resource main stack
    from backend_stack import _web_origins
    from vidup_stack import VideoUploadStack, main_stack_values as _vidup_main
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != _cfg["account"]:
        raise SystemExit(f"Refusing: stage '{_stage}' belongs to account {_cfg['account']} but credentials are for {_cli}.")
    _given = app.node.try_get_context("vidupMainValues")
    if _given:
        _main = json.loads(_given) if isinstance(_given, str) else _given
    else:
        import boto3
        _main = _vidup_main(boto3.Session(profile_name=_cfg["profile"], region_name=_cfg["region"]), _stage)
    # R243: the analysis worker's reserved concurrency is 20 on QA (100 clips: about 3 minutes instead of 4.5 at 5; QA has 345 unreserved of 400) and stays 5 on prod until its account limit is checked (a new account may have 10 in all)
    VideoUploadStack(app, f"videomk-{_stage}-vidup", stage=_stage, main=_main, web_origins=_web_origins(_cfg), is_prod=_stage == "prod",
                     plan_model_id=str(app.node.try_get_context("planModelId") or ""), review_model_id=str(app.node.try_get_context("reviewModelId") or ""),
                     analyse_concurrency=int(app.node.try_get_context("vidupConcurrency") or (5 if _stage == "prod" else 20)), env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("longVideo"):   # long-video summarization (docs/LONG_VIDEO_SUMMARIZATION_SLICE3_2026-11-29.md): a stack of its own, the main one is at 491 of 500 resources. The main stack is not built, so this flag cannot change it.
    from backend_stack import _web_origins
    from lv_stack import LongVideoStack, main_stack_values as _lv_main
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != _cfg["account"]:
        raise SystemExit(f"Refusing: stage '{_stage}' belongs to account {_cfg['account']} but credentials are for {_cli}.")
    _given = app.node.try_get_context("lvMainValues")
    if _given:
        _main = json.loads(_given) if isinstance(_given, str) else _given
    else:
        import boto3
        _main = _lv_main(boto3.Session(profile_name=_cfg["profile"], region_name=_cfg["region"]), _stage)
    LongVideoStack(app, f"videomk-{_stage}-lv", stage=_stage, main=_main, web_origins=_web_origins(_cfg), is_prod=_stage == "prod", credits_off=str(app.node.try_get_context("lvCreditsOff") or "") in ("1", "true"),
                   daily_usd_ceiling=float(app.node.try_get_context("lvDailyUsdCeiling") or 25), plan_model_id=str(app.node.try_get_context("planModelId") or ""),
                   customer_api=str(app.node.try_get_context("lvCustomerApi") or "") in ("1", "true"), jobs_per_day=(int(app.node.try_get_context("lvJobsPerDay")) if app.node.try_get_context("lvJobsPerDay") else None), sweep_hours=float(app.node.try_get_context("lvSweepHours") or 4),
                   env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
if app.node.try_get_context("lvDigest"):   # the video digest (R247, docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md): understands a source video as a few hundred tokens of text; internal, a stack of its own next to the lv one. The main stack is not built.
    from lv_digest_stack import DEFAULT_CALLERS, VideoDigestStack, main_stack_values as _lvd_main
    _stage = str(app.node.try_get_context("stage") or "")
    with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
        _cfg = json.load(f)[_stage]
    _cli = os.getenv("CDK_DEFAULT_ACCOUNT")
    if _cli and _cli != _cfg["account"]:
        raise SystemExit(f"Refusing: stage '{_stage}' belongs to account {_cfg['account']} but credentials are for {_cli}.")
    _given = app.node.try_get_context("lvdMainValues")
    if _given:
        _main = json.loads(_given) if isinstance(_given, str) else _given
    else:
        import boto3
        _callers = app.node.try_get_context("lvdCallers")   # the names of the main-stack functions that may invoke the digest API (their roles go in its resource policy); default the launcher
        _callers = json.loads(_callers) if isinstance(_callers, str) else (_callers or list(DEFAULT_CALLERS))
        _main = _lvd_main(boto3.Session(profile_name=_cfg["profile"], region_name=_cfg["region"]), _callers, _stage)
    VideoDigestStack(app, f"videomk-{_stage}-lvd", stage=_stage, main=_main, is_prod=_stage == "prod", daily_usd=float(app.node.try_get_context("lvdDailyUsd") or 5), user_daily_usd=float(app.node.try_get_context("lvdUserDailyUsd") or 3),
                     max_active=int(app.node.try_get_context("lvdMaxActive") or 8), cache_days=int(app.node.try_get_context("lvdCacheDays") or 30), plan_model_id=str(app.node.try_get_context("planModelId") or ""),
                     env=cdk.Environment(account=_cfg["account"], region=_cfg["region"]))
    app.synth()
    raise SystemExit(0)
stage = app.node.try_get_context("stage")
with open(os.path.join(os.path.dirname(__file__), "stages.json")) as f:
    stages = json.load(f)
if stage not in stages:
    raise SystemExit(f"Pass -c stage=<{'|'.join(stages)}> (see stages.json)")
cfg = stages[stage]
cli_account = os.getenv("CDK_DEFAULT_ACCOUNT")
if cli_account and cli_account != cfg["account"]:
    raise SystemExit(f"Refusing: stage '{stage}' belongs to account {cfg['account']} but credentials are for {cli_account}.")

if app.node.try_get_context("admin"):  # the owner console (docs/ADMIN_CONSOLE_DESIGN_2026-11-28.md), its own stack per stage: scripts/admin_console.sh <stage> diff|deploy
    from admin_stack import DEFAULT_ALERT_EMAIL, AdminStack, main_stack_values
    _given = app.node.try_get_context("adminMainValues")   # the main stack's names as JSON (tests, or a machine without credentials); else read from the deployed launcher
    if _given:
        _main = json.loads(_given)
    else:
        import boto3
        _main = main_stack_values(boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"]), stage)
    AdminStack(app, f"videomk-admin-{stage}", stage=stage, main=_main, host=app.node.try_get_context("adminHost") or cfg.get("adminHost"),
               alert_email=str(app.node.try_get_context("adminAlertEmail") or DEFAULT_ALERT_EMAIL), cli_profile=cfg["profile"], env=cdk.Environment(account=cfg["account"], region=cfg["region"]))
    app.synth()
    raise SystemExit(0)

_google, _apple = social_flag(app.node, "socialGoogle"), social_flag(app.node, "socialApple")
if (_google or _apple) and not app.node.try_get_context("socialSkipCheck"):
    import boto3
    _missing = missing_values(boto3.Session(profile_name=cfg["profile"], region_name=cfg["region"]), _google, _apple)
    if _missing:
        raise SystemExit("Social sign-in is switched on but these values are missing in account %s (%s):\n  - %s\nCreate them first (docs/AUTH_SOCIAL.md, section 'Owner steps'), or drop -c socialGoogle / -c socialApple." % (cfg["account"], cfg["region"], "\n  - ".join(_missing)))

BackendStack(
    app, f"videomk-{stage}", stage=stage, stage_cfg=cfg,
    env=cdk.Environment(account=cfg["account"], region=cfg["region"]),
)
app.synth()
