import json
import os
from typing import Any, Dict, List, Optional

from aws_cdk import (
    Duration,
    Size,
    Stack,
    RemovalPolicy,
    aws_dynamodb as dynamodb,
    aws_lambda as _lambda,
    aws_apigateway as apigw,
    aws_cognito as cognito,
    aws_s3 as s3,
    CfnOutput,
    aws_iam as iam,
    aws_logs as logs,
    aws_certificatemanager as acm,
    aws_route53 as route53,
    aws_route53_targets as targets,
    aws_events as events,
    aws_events_targets as event_targets,
)
from constructs import Construct

import alarm_actions
import stage_names
from account_deletion import AccountDeletion, TOKEN_VALID_SECONDS
from catalog import ImageCatalog
from deck import DeckToVideo
from media_library import MediaLibrary
from social_auth import SocialAuth, flag as social_flag
from login_branding import cdk as login_branding_cdk
from auth_cleanup import UnconfirmedCleanup, enabled as unconfirmed_cleanup_enabled, max_age_hours as unconfirmed_max_age_hours
from request_intake import RequestIntake
from request_options import RequestOptions, resolve_ready_languages
from feedback_loop import FeedbackLoop, enabled as feedback_enabled
from watermark_feature import WatermarkSettings, enabled as watermark_enabled, forced as watermark_forced
from plans_feature import Plans, enabled as plans_enabled, device_proof as plans_device_proof

from engine_v2 import EngineV2
from api_integration import lambda_integration

USAGE_DAY_INDEX = "GSI_UsageDay"
# what the day index carries beside its keys (usage_day, created_at, video_id): status, plan, account id, costs, length, shape, failure code. NOT the prompt, title or request.
USAGE_DAY_FIELDS = ("status", "plan", "user_id", "cost_usd", "c_speech", "c_script", "c_research", "c_photos", "c_stock", "c_deck", "duration_s", "aspect", "resolution",
                    "failure_code", "credits_charged", "credits_multiplier", "free_credits", "last_rendered_at", "retries", "deck")
OPENAI_SSM_PARAM = "/videomk/openai_api_key"  # standard SSM parameter: free (Secrets Manager costs ~$0.40/mo idle)


def _web_origins(stage_cfg) -> list:
    """Origins of the web app and public site that may POST an upload straight to S3 (derived from the sign-in callback URLs, plus the public domain and the local dev server)."""
    from urllib.parse import urlsplit
    urls = list((stage_cfg or {}).get("callbackUrls") or ["http://localhost:4321/auth/callback"])
    origins = {f"{u.scheme}://{u.netloc}" for u in map(urlsplit, urls) if u.scheme in ("http", "https") and u.netloc}
    origins |= {"https://videomk.com", "https://www.videomk.com", "https://app.videomk.com"}
    if not (stage_cfg or {}).get("production"):   # R265: a production stage never lists the local dev server (the sign-in callbacks of prod have none either)
        origins.add("http://localhost:4321")
    return sorted(origins)


class BackendStack(Stack):
    def __init__(self, scope: Construct, construct_id: str, *, stage: str, stage_cfg: Dict[str, Any], **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)
        alarm_actions.attach(self, stage)   # R403: guard-topic action on this stack's alarms (prod only; no resource)
        is_prod = stage == "prod"
        keep = RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY
        domain = stage_cfg.get("domain")  # e.g. "videomk.com": enables the API custom domain; None => default execute-api URL
        # `apiHost` names it (default api.<domain>). Prod uses backend.videomk.com: API Gateway refuses api.videomk.com ("domain name already exists"; another AWS account of the owner still holds it).
        api_host = stage_cfg.get("apiHost") or (f"api.{domain}" if domain else None)
        ASSETS_BUCKET = f"videomk-{stage}-{self.account}"

        # ============================
        # Data
        # ============================
        # Everything is created per stage and account: no resource is shared with, or imported from, any other account.
        videos_table = dynamodb.Table(
            self, "VideosTable",
            partition_key=dynamodb.Attribute(name="video_id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery_specification=dynamodb.PointInTimeRecoverySpecification(point_in_time_recovery_enabled=is_prod),
            removal_policy=keep,
        )
        videos_table.add_global_secondary_index(
            index_name="GSI_UserVideos",
            partition_key=dynamodb.Attribute(name="user_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="created_at", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.ALL,
        )

        # The videos of one day, for the owner console's hourly rollup (docs/ADMIN_CONSOLE_DESIGN_2026-11-28.md section 2.3): small fields only, never the prompt.
        # An index is part of the table: no new CloudFormation resource.
        videos_table.add_global_secondary_index(
            index_name=USAGE_DAY_INDEX,
            partition_key=dynamodb.Attribute(name="usage_day", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="created_at", type=dynamodb.AttributeType.STRING),
            projection_type=dynamodb.ProjectionType.INCLUDE, non_key_attributes=list(USAGE_DAY_FIELDS),
        )

        assets_bucket = s3.Bucket(
            self, "AssetsBucket",
            bucket_name=ASSETS_BUCKET,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            removal_policy=keep,
            auto_delete_objects=not is_prod,
            lifecycle_rules=[
                s3.LifecycleRule(abort_incomplete_multipart_upload_after=Duration.days(2)),
                # Re-creatable intermediates (video segments, audio mixes; tagged by the engine) go after a week: an edit later just re-renders them.
                s3.LifecycleRule(id="expire-working-files", tag_filters={"retention": "working"}, expiration=Duration.days(7)),
                # Finished videos: Intelligent-Tiering moves a video to cheaper tiers by itself when it isn't watched (no retrieval fees, still instant).
                # Originals the user uploaded are deleted as soon as the engine has made its clean copy; anything never used goes after two days.
                s3.LifecycleRule(id="expire-orphan-uploads", prefix="uploads/", expiration=Duration.days(2)),
                s3.LifecycleRule(id="tier-finished-videos", prefix="videos/", transitions=[s3.Transition(storage_class=s3.StorageClass.INTELLIGENT_TIERING, transition_after=Duration.days(0))]),
            ],
            # A browser upload (presigned POST: the web 'Add a presentation') needs POST from the web origins only; the signed policy still decides what may be written.
            cors=[s3.CorsRule(allowed_methods=[s3.HttpMethods.GET, s3.HttpMethods.HEAD], allowed_origins=["*"], allowed_headers=["*"], max_age=3600),
                  s3.CorsRule(allowed_methods=[s3.HttpMethods.POST], allowed_origins=_web_origins(stage_cfg), allowed_headers=["*"], max_age=3600)],
        )

        # Per-user daily quota counters. On-demand + TTL => zero idle cost.
        usage_table = dynamodb.Table(
            self,
            "UsageTable",
            partition_key=dynamodb.Attribute(name="user_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="day", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            removal_policy=keep,   # R265: it also holds the free budgets, clip budgets and cost-alert rows (partitions fbudget, clipgen:*, costalert:*): never destroyed in prod
        )

        # Credits wallet: buckets with their own expiry (see common/wallet.py). On-demand + TTL => zero idle cost. Never destroyed in prod.
        wallet_table = dynamodb.Table(
            self,
            "WalletTable",
            partition_key=dynamodb.Attribute(name="user_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            time_to_live_attribute="ttl",
            point_in_time_recovery=is_prod,
            removal_policy=RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY,
        )

        # Admin-only account flags (for example unlimited test accounts). Runtime Lambdas get READ access only; the only writer is a person with
        # AWS admin credentials running scripts/wallet_admin.py. Kept separate from the wallet table, which four runtime functions can write.
        flags_table = dynamodb.Table(
            self,
            "AccountFlagsTable",
            partition_key=dynamodb.Attribute(name="user_id", type=dynamodb.AttributeType.STRING),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            point_in_time_recovery=is_prod,
            removal_policy=RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY,
        )

        common_env = {
            "VIDEOS_TABLE": videos_table.table_name,
            "USAGE_TABLE": usage_table.table_name,
            "WALLET_TABLE": wallet_table.table_name,
            "FLAGS_TABLE": flags_table.table_name,
            "ALLOW_UNLIMITED_ACCOUNTS": "0" if is_prod else "1",  # production ignores the unlimited flag entirely
            "ASSETS_BUCKET": ASSETS_BUCKET,
            "OPENAI_SSM_PARAM": OPENAI_SSM_PARAM,
            **stage_names.metric_env(stage),   # R265: the metric namespaces carry the stage where the account is shared (none for qa: its template is unchanged)
        }
        # Video recovery (docs/VIDEO_RECOVERY_2026-11-29.md): "Try again from where it stopped", automatic recovery inside the workflow, the safety net for a workflow that ends
        # without marking its video. ON on QA, OFF elsewhere until the owner says; -c videoRecovery=1|0 decides.
        recovery_ctx = self.node.try_get_context("videoRecovery")
        video_recovery = str(recovery_ctx if recovery_ctx is not None else ("1" if stage == "qa" or stage_cfg.get("videoRecovery") else "")).lower() in ("1", "true")
        if video_recovery:
            common_env["VIDEO_RECOVERY"] = "1"
        # The first-video experience (R196, docs/FIRST_VIDEO_EXPERIENCE_DESIGN.md): the server policy (30 s, sketch, planner v3, no web research, own budget, Free 45 s cap, starters) and its quality gate
        # with one regeneration. ON on QA only, OFF elsewhere (production unchanged): `-c firstVideoPolicy=1|0` or stages.json "firstVideoPolicy". A variable on every function: no resource.
        fvp_ctx = self.node.try_get_context("firstVideoPolicy")
        first_video_policy = str(fvp_ctx if fvp_ctx is not None else ("1" if stage == "qa" or stage_cfg.get("firstVideoPolicy") else "")).lower() in ("1", "true")
        if first_video_policy and not video_recovery:   # the gate's one regeneration loops through the recovery states of the workflow (engine_v2.py `replan`)
            raise ValueError("firstVideoPolicy needs videoRecovery (-c videoRecovery=1): the first-video gate regenerates through the recovery steps of the workflow")
        if first_video_policy:
            common_env["FIRST_VIDEO_POLICY"] = "1"

        MEM_CAP = int(self.node.try_get_context("lambdaMemoryCap") or stage_cfg.get("lambdaMemoryCap") or (3008 if stage == "prod" else 10240))   # R265: prod now lives in the QA account (10240 allowed): stages.json says so
        MEM_FLOOR = int(self.node.try_get_context("lambdaMemoryFloor") or 3008)

        def make_fn(
            construct_id: str,
            name: str,
            handler: str,
            *,
            timeout: Duration,
            memory: int = 256,
            env: Optional[Dict[str, str]] = None,
            layers: Optional[List[_lambda.ILayerVersion]] = None,
            ephemeral_mb: Optional[int] = None,
            arm: bool = False,
        ) -> _lambda.Function:
            # Lambda memory is generous on purpose (the AI is the cost, not the compute): every function gets at least MEM_FLOOR MB, which also buys CPU,
            # and the heavy ones ask for more. The account's own cap wins: 10240 MB normally, 3008 MB in the prod account until its Lambda quota is raised.
            memory = min(MEM_CAP, max(memory, MEM_FLOOR))
            return _lambda.Function(
                self,
                construct_id,
                function_name=stage_names.scoped(stage, name),   # R265: account-wide name: the stage is in it except where stages.json says legacyNames (qa)
                runtime=_lambda.Runtime.PYTHON_3_12,
                architecture=_lambda.Architecture.ARM_64 if arm else _lambda.Architecture.X86_64,   # R295: only the render chunk functions ask for arm64 (engine_v2.py), with the arm64 copy of the engine layer
                handler=handler,
                code=_lambda.Code.from_asset("lambdas"),
                timeout=timeout,
                memory_size=memory,
                environment={**common_env, **(env or {})},
                layers=layers or [],
                **({"ephemeral_storage_size": Size.mebibytes(ephemeral_mb)} if ephemeral_mb else {}),
                log_retention=logs.RetentionDays.TWO_WEEKS,  # no unbounded log storage
            )

        # ----------------------------
        # API-facing Lambdas
        # ----------------------------
        list_videos_fn = make_fn("ListVideosFunction", "list_videos", "list_videos.handler", timeout=Duration.seconds(30), env={"GSI_USER_VIDEOS": "GSI_UserVideos"})
        get_video_fn = make_fn("GetVideoFunction", "get_video", "get_video.handler", timeout=Duration.seconds(30))
        wallet_fn = make_fn("WalletFunction", "wallet_api", "wallet_api.handler", timeout=Duration.seconds(10))
        uploads_fn = make_fn("UploadsFunction", "uploads_api", "uploads_api.handler", timeout=Duration.seconds(10))
        uploads_objects = f"arn:aws:s3:::{ASSETS_BUCKET}/uploads/*"
        uploads_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[uploads_objects]))  # presigned POSTs are signed with this role
        usage_table.grant_read_write_data(uploads_fn)
        # There is one planner (v3, since R210): `-c planner=v3` (the deploy scripts pass it) is accepted and does nothing; `-c planner=v2` is refused.
        planner_ctx = str(self.node.try_get_context("planner") or stage_cfg.get("planner") or "v3").strip().lower()
        if planner_ctx != "v3":
            raise ValueError(f"planner must be v3 (or unset): planner v2 was removed in R210, not {planner_ctx!r}")
        # Whether planner v3 writes a treatment before the beat sheet (docs/ENGINE_V3_TREATMENT.md): `-c treatment=on` or stages.json "treatment"; off where nothing is set. 
        treatment_default = str(self.node.try_get_context("treatment") or stage_cfg.get("treatment") or "off").strip().lower()
        if treatment_default not in ("on", "off"):
            raise ValueError(f"treatment must be on or off, not {treatment_default!r}")
        digest_flag = str(self.node.try_get_context("videoDigest") or "").lower() in ("1", "true") and str(self.node.try_get_context("videoUpload") or "").lower() in ("1", "true")   # R251: understand long library videos (needs the digest stack, -c videoDigest=1, and the clip path it falls back to, -c videoUpload=1)
        launcher_fn = make_fn(
            "VideoGenerationSFLauncher", stage_names.LAUNCHER, "sf_launcher.handler", timeout=Duration.seconds(60 if digest_flag else 10),   # R251: with the digest the workflow's understand / cut steps run on this function (500 library lookups, up to 100 cuts started in parallel); API Gateway still cuts a request at 29 s
            env={"DAILY_VIDEO_LIMIT": str(self.node.try_get_context("dailyVideoLimit") or 5), "TREATMENT_DEFAULT": treatment_default},
        )

        videos_table.grant_read_write_data(list_videos_fn)
        videos_table.grant_read_data(get_video_fn)
        videos_table.grant_read_write_data(launcher_fn)
        usage_table.grant_read_write_data(launcher_fn)
        launcher_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[uploads_objects]))  # HeadObject: are the photos really there?
        # "Try again" (lambdas/video_retry.py): give the video's photos back (read the kept originals and cleaned copies of THIS video's prefix, write the uploads), clear the failed attempt's working files, read the first run's input
        launcher_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:ListBucket"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}"], conditions={"StringLike": {"s3:prefix": ["uploads/*", "generation/v2/*"] + (["watermark/*"] if watermark_enabled(self.node) else [])}}))   # watermark/*: has the person a logo? (a missing one must answer 404, not 403)
        for fn in (launcher_fn, wallet_fn):
            wallet_table.grant_read_write_data(fn)
            flags_table.grant_read_data(fn)  # read only: nothing at runtime can grant itself unlimited credits
        wallet_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:BatchGetItem", "dynamodb:GetItem"], resources=[videos_table.table_arn]))   # R262: the usage API joins the title of the person's own videos by id; no Query, no Scan, never a write

        # Imported tables don't carry index ARNs: grant them explicitly for the GSI query.
        list_videos_fn.add_to_role_policy(
            iam.PolicyStatement(
                actions=["dynamodb:Query", "dynamodb:DescribeTable", "dynamodb:BatchGetItem"],
                resources=[videos_table.table_arn, f"{videos_table.table_arn}/index/*"],
            )
        )
        for fn in (list_videos_fn, get_video_fn):
            fn.add_to_role_policy(
                iam.PolicyStatement(
                    actions=["s3:GetObject", "s3:GetBucketLocation"],
                    resources=[f"arn:aws:s3:::{ASSETS_BUCKET}", f"arn:aws:s3:::{ASSETS_BUCKET}/videos/*"],
                )
            )
            # The Making screen (lambdas/common/making.py): the small scene pictures of a video being made live in that video's working folder under thumbs/.
            # Signing a short-lived URL for the owner needs the right to read exactly those objects: nothing else under generation/ (plans, photos, audio, clips).
            fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*/thumbs/*"]))

        # ----------------------------
        # Workflow Lambdas
        # ----------------------------
        mark_failed_fn = make_fn("MarkFailedFunction", "mark_failed_handler", "generate_video.handlers.mark_failed_handler.handler", timeout=Duration.seconds(10))
        mark_rejected_fn = make_fn("MarkRejectedFunction", "mark_rejected_handler", "generate_video.handlers.mark_rejected_handler.handler", timeout=Duration.seconds(10))

        for fn in (mark_failed_fn, mark_rejected_fn):
            videos_table.grant_read_write_data(fn)
        for fn in (mark_failed_fn, mark_rejected_fn):
            usage_table.grant_read_write_data(fn)
            wallet_table.grant_read_write_data(fn)
        mark_failed_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[uploads_objects]))   # a failed video keeps its uploads for "Try again": copied under its own prefix (handlers/mark_failed_handler.keep_uploads)
        mark_failed_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*"]))
        # the safety net for a workflow that ends without MarkFailed (its time limit, an abort): marks the video FAILED and refunds it (mark_failed_handler.guard; wired to the workflow below)
        guard_fn = None
        if video_recovery:
            guard_fn = make_fn("ExecutionGuardFunction", "execution_guard", "generate_video.handlers.mark_failed_handler.guard", timeout=Duration.seconds(30))
            videos_table.grant_read_write_data(guard_fn)
            usage_table.grant_read_write_data(guard_fn)
            wallet_table.grant_read_write_data(guard_fn)
            guard_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[uploads_objects]))
            guard_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*"]))

        # ----------------------------
        # The generation engine (the only one since R210; the legacy v1 workflow was removed, docs/ENGINE_V1_DECOMMISSION_2026-11-29.md).
        # `-c engine=v2` is still accepted (the deploy scripts pass it) and does nothing; any other value is refused.
        # ----------------------------
        engine = str(self.node.try_get_context("engine") or "v2")
        if engine != "v2":
            raise ValueError(f"engine must be v2 (or unset): the v1 engine was removed in R210, not {engine!r}")
        engine_dir = os.path.join(os.path.dirname(__file__), "layers", "engine_deps")
        if not os.path.isdir(os.path.join(engine_dir, "python")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
            raise ValueError("Engine layer not built. Run `backend/layers/build_layer.sh engine_deps` first.")
        engine_layer = _lambda.LayerVersion(
            self, "EngineDepsLayer",
            code=_lambda.Code.from_asset("layers/engine_deps"),
            compatible_runtimes=[_lambda.Runtime.PYTHON_3_12],
            compatible_architectures=[_lambda.Architecture.X86_64],
            description="Engine v2: numpy, Pillow, static ffmpeg (all manylinux wheels)",
        )
        # R295: the render chunk functions (v2_render_chunk, v2_render_chunk_hd; the per-segment watermark steps run on them too) run on Graviton (arm64): 20 % cheaper per GB-second, same memory.
        # stages.json "renderArch": "arm64" (qa, prod) or `-c renderArch=arm64` turns it on; `-c renderArch=x86_64` puts them back on x86 with the shared layer: no code, one deploy. It adds ONE resource (the arm64 LayerVersion), no function. The arm64 layer is the same four packages as engine_deps
        # (numpy 1.26.4, Pillow 10.4.0, imageio-ffmpeg 0.6.0 = ffmpeg 7.0.2 on both, resvg-py 0.5.0) from aarch64 wheels: `ARCH=arm64 backend/layers/build_layer.sh engine_deps`. Measured: docs/RENDER_RIGHTSIZE_2026-11-30.md
        render_arch = str(self.node.try_get_context("renderArch") or stage_cfg.get("renderArch") or "x86_64").strip().lower()   # stages.json says arm64 for qa and prod; a bare synth (the guard tests) stays x86: the arm64 layer is ONE more resource
        if render_arch not in ("arm64", "x86_64"):
            raise ValueError(f"renderArch must be arm64 or x86_64, not {render_arch!r}")
        engine_layer_arm = None
        if render_arch == "arm64":
            if not os.path.isdir(os.path.join(os.path.dirname(__file__), "layers", "engine_deps_arm64", "python")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
                raise ValueError("arm64 engine layer not built. Run `ARCH=arm64 backend/layers/build_layer.sh engine_deps` first (or deploy with -c renderArch=x86_64).")
            engine_layer_arm = _lambda.LayerVersion(
                self, "EngineDepsArmLayer",
                code=_lambda.Code.from_asset("layers/engine_deps_arm64"),
                compatible_runtimes=[_lambda.Runtime.PYTHON_3_12],
                compatible_architectures=[_lambda.Architecture.ARM_64],
                description="Engine v2 render functions on Graviton: numpy, Pillow, static ffmpeg (aarch64 manylinux wheels)",
            )
        # R360 (docs/VIDEO_MATTING_R344.md section 4, docs/LIGHTBOARD_R360.md): the person cut-out's runtime (LiteRT, 19 MB) must be on v2_render_chunk and v2_render_chunk_hd and on NO other function.
        #   arm64 (qa, prod): the arm64 engine layer is already render-only, and this stack sits AT the 500-resource limit (QA with the prod flags: 500), so the runtime is built INTO `engine_deps_arm64`
        #   (`ARCH=arm64 backend/layers/build_layer.sh engine_deps matting_deps`, merge_into_arm64): no new resource.
        #   x86_64 (renderArch=x86_64 only): engine_deps is shared by every x86 function, so the runtime is its own layer (ONE resource) attached by EngineV2 to the two render functions only.
        matting_layer = None
        if render_arch == "arm64":
            if os.path.isdir(os.path.join(os.path.dirname(__file__), "layers", "engine_deps_arm64", "python")) and not os.path.isdir(os.path.join(os.path.dirname(__file__), "layers", "engine_deps_arm64", "python", "ai_edge_litert")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
                raise ValueError("the arm64 engine layer has no cut-out runtime. Run `ARCH=arm64 backend/layers/build_layer.sh engine_deps matting_deps` (matting_deps merges into it).")
        else:
            if not os.path.isdir(os.path.join(os.path.dirname(__file__), "layers", "matting_deps", "python")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
                raise ValueError("matting layer not built. Run `backend/layers/build_layer.sh matting_deps` first (or deploy with renderArch=arm64).")
            matting_layer = _lambda.LayerVersion(
                self, "MattingDepsLayer",
                code=_lambda.Code.from_asset("layers/matting_deps"),
                compatible_runtimes=[_lambda.Runtime.PYTHON_3_12],
                compatible_architectures=[_lambda.Architecture.X86_64],
                description="Person cut-out runtime for the x86 render chunk functions: ai-edge-litert (LiteRT CPU interpreter), pruned",
            )
        video_languages = str(self.node.try_get_context("videoLanguages") or stage_cfg.get("videoLanguages") or "")
        engine_env = {
            "TTS_PROVIDER": str(self.node.try_get_context("ttsProvider") or "polly"),
            "MAX_VIDEO_COST_USD": str(self.node.try_get_context("maxVideoCostUsd") or "1.50"),   # the floor of the cap (videos up to 7.5 minutes); longer ones get more, see below
            "MAX_VIDEO_COST_PER_MIN_USD": str(self.node.try_get_context("maxVideoCostPerMinUsd") or "0.20"),   # R198: cap = min(ceiling, max(floor, this x the minutes asked)); 0 = the old flat cap
            "MAX_VIDEO_COST_CEILING_USD": str(self.node.try_get_context("maxVideoCostCeilingUsd") or "6.00"),   # the ceiling of the SOFT (alert) threshold
            # R199: both are on the video's TOTAL cost (cost_usd + c_render) in credit-minutes (minutes asked x 2 for 4K). The soft formula above only ALERTS (a video past it is recorded and the owner is told, never stopped); the video is STOPPED by the hard cap: min(ceiling, max(floor, this x credit-minutes))
            "HARD_VIDEO_COST_USD": str(self.node.try_get_context("hardVideoCostUsd") or "3.00"),
            "HARD_VIDEO_COST_PER_MIN_USD": str(self.node.try_get_context("hardVideoCostPerMinUsd") or "0.40"),   # 12 minutes: 4.80
            "HARD_VIDEO_COST_CEILING_USD": str(self.node.try_get_context("hardVideoCostCeilingUsd") or "10.00"),
            "CREDIT_VALUE_USD": str(self.node.try_get_context("creditValueUsd") or "0.354"),   # R248: what a paid credit NETS at worst after the store fee (Max yearly; it was the gross 0.278): a video whose total cost passes paid credits x this is flagged unprofitable. The row's own `net_credit_usd` (runtime knob net_credit_value_usd) wins when the launcher wrote one
            "DEFAULT_TARGET_MINUTES": str(self.node.try_get_context("defaultMinutes") or "3"),
            "CHUNK_SECONDS": str(self.node.try_get_context("chunkSeconds") or 10),   # about one scene per chunk: the render takes as long as its slowest chunk, so small chunks run in parallel
        }
        # animated backgrounds chosen by the director (docs/BACKGROUNDS_ANIMATED.md): on where the stage says so in stages.json (QA) or with -c bgAnimated=1; off everywhere else
        if str(self.node.try_get_context("bgAnimated") or ("1" if stage_cfg.get("bgAnimated") else "")).lower() in ("1", "true"):
            engine_env["BG_ANIMATED"] = "1"
        # the pre-rendered 3D background loops (docs/HERO_LOOPS_3D.md), the premium look the director may choose: same switch pattern (stages.json "bgLoops" or -c bgLoops=1)
        if str(self.node.try_get_context("bgLoops") or ("1" if stage_cfg.get("bgLoops") else "")).lower() in ("1", "true"):
            engine_env["BG_LOOPS"] = "1"
        # the cartoon vector scenes (docs/VECTOR_SCENE_POLICY.md): a special style the director may use only where the policy allows; same switch pattern (stages.json "vectorScenes" or -c vectorScenes=1).
        # Needs the catalog bucket (-c imageCatalog=1): the scene packages are read from it at render time.
        vector_scenes = str(self.node.try_get_context("vectorScenes") or ("1" if stage_cfg.get("vectorScenes") else "")).lower() in ("1", "true")
        if vector_scenes:
            if str(self.node.try_get_context("imageCatalog") or "").lower() not in ("1", "true"):
                raise ValueError("vectorScenes needs the catalog bucket: deploy with -c imageCatalog=1")
            engine_env["VECTOR_SCENES"] = "1"
        # the whiteboard look (docs/WHITEBOARD.md): a whole-video style; same switch pattern (stages.json "whiteboard" or -c whiteboard=1). Needs the catalog bucket
        # (-c imageCatalog=1): the drawing packages are read from it at render time (w/<id>.json). No new function or route: only this variable and one policy statement.
        whiteboard = str(self.node.try_get_context("whiteboard") or ("1" if stage_cfg.get("whiteboard") else "")).lower() in ("1", "true")
        if whiteboard:
            if str(self.node.try_get_context("imageCatalog") or "").lower() not in ("1", "true"):
                raise ValueError("whiteboard needs the catalog bucket: deploy with -c imageCatalog=1")
            engine_env["WHITEBOARD"] = "1"
        # presenter characters (docs/PRESENTERS.md): a cartoon presenter in a few scenes of a video; same switch pattern (stages.json "presenters" or -c presenters=1). The
        # characters are part of the engine code (no bucket, no new function, no new right): only this variable.
        if str(self.node.try_get_context("presenters") or ("1" if stage_cfg.get("presenters") else "")).lower() in ("1", "true"):
            engine_env["PRESENTERS"] = "1"
        # the languages a video may be made in (docs/LANGUAGES.md): stages.json "videoLanguages" or -c videoLanguages=en,es,fr; English and Spanish where nothing is set
        if video_languages:
            engine_env["VIDEO_LANGUAGES"] = video_languages
        # characters that speak different languages in one video (docs/MULTILINGUAL_CONVERSATIONS_DESIGN_2026-11-27.md): stages.json "polyglot" or -c polyglot=1; off where nothing is set
        if str(self.node.try_get_context("polyglot") or ("1" if stage_cfg.get("polyglot") else "")).lower() in ("1", "true"):
            engine_env["POLYGLOT"] = "1"
        for ctx_key, env_key in (("editDailyLimit", "EDIT_DAILY_LIMIT"), ("planModelId", "PLAN_MODEL_ID"), ("scriptEffort", "SCRIPT_EFFORT"), ("reviewModelId", "REVIEW_MODEL_ID"), ("unsplashAppName", "UNSPLASH_APP_NAME"), ("httpUserAgent", "HTTP_USER_AGENT"), ("ttsVoice", "TTS_VOICE"), ("pollyEngine", "POLLY_ENGINE"), ("pollyRegion", "POLLY_REGION")):
            if self.node.try_get_context(ctx_key):
                engine_env[env_key] = str(self.node.try_get_context(ctx_key))
        v2 = EngineV2(
            self, "EngineV2",
            make_fn=make_fn, engine_layer=engine_layer, engine_layer_arm=engine_layer_arm, matting_layer=matting_layer, videos_table=videos_table, assets_bucket=ASSETS_BUCKET,
            mark_failed_fn=mark_failed_fn, mark_rejected_fn=mark_rejected_fn, usage_table=usage_table, env=engine_env,
            account=self.account, region=self.region,
            hd_render_memory=int(self.node.try_get_context("hdRenderMemoryMb") if self.node.try_get_context("hdRenderMemoryMb") is not None else 4096),   # HD renders on a smaller function (docs/COST_LEVERS_2026-11-28.md); 0 = off
            recovery=video_recovery,
            prepare_media_fn_name=stage_names.launcher(stage) if str(self.node.try_get_context("videoUpload") or "").lower() in ("1", "true") else "",   # R192: library videos are prepared after Create, by the launcher function's steps (lambdas/prepare_media.py)
            understand=digest_flag,   # R251: UNDERSTAND before the plan and CUT after it, served by the same launcher function (lambdas/understand_media.py)
            launcher_fn_name=stage_names.launcher(stage),   # R264 (R265: stage-scoped name): the editor's limits, quote, charge and refund of an edit are served by the launcher (common/edit_pricing.py)
            render_concurrency=int(self.node.try_get_context("renderConcurrency") or 32),   # Step Functions inline Map allows at most 40; the account needs the Lambda concurrency
        )
        if str(self.node.try_get_context("videoUpload") or "").lower() in ("1", "true"):   # R264: the grace states of the workflow exist (engine_v2.py V2Graced?) only with the launcher's workflow steps: the launcher gives a window only then
            launcher_fn.add_environment("GRACE_WORKFLOW", "1")
        launcher_fn.add_environment("RENDER_CONCURRENCY", str(int(self.node.try_get_context("renderConcurrency") or 32)))   # R264: the staged cancel counts a render chunk as started when it is in flight (common/stage_cancel.chunk_counts)
        active_machine = v2.state_machine
        # R339: the edit director's returns (lambdas/common/edit_refund.py, called by the Plan step of a recording-led video) put credits back with wallet.refund / wallet.refund_video: read the buckets and the
        # charge row, update a bucket, put a make-good bucket and the ledger rows (the transaction needs Put and Update on the same table). No Delete, no BatchWrite, no other table. The first live run
        # found this missing (AccessDenied on UpdateItem).
        v2.plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:Query", "dynamodb:UpdateItem", "dynamodb:PutItem"], resources=[wallet_table.table_arn]))
        flags_table.grant_read_data(v2.plan_fn)   # R385: read only, to leave test and staff accounts out of the drawing miss log (common/drawing_misses.py); an existing role, no new resource
        # R339: the cutaway pictures are found in the Plan step (engine/handlers/plan_handler._director_apply -> stock.scout_reviewed): it reads the two stock-photo keys, exactly those two (the beat function has the
        # same right). Without them the Plan step silently had no stock provider key and made no picture.
        v2.plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["ssm:GetParameter"], resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter/videomk/unsplash_access_key", f"arn:aws:ssm:{self.region}:{self.account}:parameter/videomk/openverse_api_key"]))
        if guard_fn is not None:   # any generate execution that ends badly: the guard checks whether its video still waits (no cost while nothing fails)
            events.Rule(self, "GenerateEndedBadly", event_pattern=events.EventPattern(
                source=["aws.states"], detail_type=["Step Functions Execution Status Change"],
                detail={"status": ["FAILED", "TIMED_OUT", "ABORTED"], "stateMachineArn": [v2.state_machine.state_machine_arn]}),
                targets=[event_targets.LambdaFunction(guard_fn, retry_attempts=2)])

        # Library clips on demand (docs/CLIPS_ON_DEMAND.md): only with `-c clipsOnDemand=1` or stages.json "clipsOnDemand" (off everywhere by default). NO new resource:
        # variables on the beat function and statements on its existing policy. The clips live under cliplib/ in the assets bucket, the budgets and the index in the
        # usage table (partitions `clipgen:*`), the knobs in one SSM parameter the stack never creates (absent = every default, in which generation is off).
        if str(self.node.try_get_context("clipsOnDemand") or ("1" if stage_cfg.get("clipsOnDemand") else "")).lower() in ("1", "true"):
            clips_param = f"/videomk/{stage}/clips/config"
            for k, v in {"CLIPS_ON_DEMAND": "1", "CLIPS_CONFIG_PARAM": clips_param, "GSI_USER_VIDEOS": "GSI_UserVideos"}.items():
                v2.beat_fn.add_environment(k, v)
            v2.beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query"],
                                                              resources=[usage_table.table_arn], conditions={"ForAllValues:StringLike": {"dynamodb:LeadingKeys": ["clipgen:*"]}}))
            v2.beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject", "s3:PutObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/cliplib/*"]))
            v2.beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["ssm:GetParameter"], resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter{clips_param}"]))
            # whiteboard objects on demand run in the PLAN step (part B of docs/LIBRARY_ON_DEMAND.md): the same budgets, knobs and index rows, and the image provider's key
            for k, v in {"CLIPS_ON_DEMAND": "1", "CLIPS_CONFIG_PARAM": clips_param, "GSI_USER_VIDEOS": "GSI_UserVideos"}.items():
                v2.plan_fn.add_environment(k, v)
            v2.plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:Query"],
                                                              resources=[usage_table.table_arn], conditions={"ForAllValues:StringLike": {"dynamodb:LeadingKeys": ["clipgen:*"]}}))
            v2.plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["ssm:GetParameter"], resources=[f"arn:aws:ssm:{self.region}:{self.account}:parameter{clips_param}",
                                                                                                         f"arn:aws:ssm:{self.region}:{self.account}:parameter/videomk/openai_api_key"]))
            # the whiteboard tracer function lives in a stack of its own (backend/object_tracer.py): the plan step only knows its NAME and may invoke it. One variable and
            # one statement, no resource and no cross-stack reference; with that stack absent the call fails and the boards keep their labels.
            from object_tracer import function_name as tracer_name
            v2.plan_fn.add_environment("OBJECT_TRACER_FUNCTION", tracer_name(stage))
            v2.plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["lambda:InvokeFunction"], resources=[f"arn:aws:lambda:{self.region}:{self.account}:function:{tracer_name(stage)}"]))

        # videomk's own image catalog (docs/IMAGE_CATALOG.md): only with `-c imageCatalog=1` (default off) and the v2 engine, whose beat Lambda is the only reader.
        if str(self.node.try_get_context("imageCatalog") or "").lower() in ("1", "true"):
            self.catalog = ImageCatalog(self, "ImageCatalog", stage=stage, account=self.account, region=self.region, is_prod=is_prod, beat_fn=v2.beat_fn,
                                        min_score=str(self.node.try_get_context("catalogMinScore") or ""))
            if str(self.node.try_get_context("clipsOnDemand") or ("1" if stage_cfg.get("clipsOnDemand") else "")).lower() in ("1", "true"):
                # images on demand (docs/LIBRARY_ON_DEMAND.md part A): the beat function may ADD a picture to the catalog (three objects, one vector, one row). Statements only, no resource.
                v2.beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"{self.catalog.bucket.bucket_arn}/{p}/*" for p in ("o", "p", "t")]))
                v2.beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:PutItem"], resources=[self.catalog.table.table_arn]))
                v2.beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3vectors:PutVectors"], resources=[self.catalog.index_arn]))
                v2.plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"{self.catalog.bucket.bucket_arn}/w/*"]))   # a new whiteboard drawing's package
                v2.plan_fn.add_environment("CATALOG_BUCKET", self.catalog.bucket.bucket_name)   # where that package goes (object_ondemand._put_package reads it; without it every drawing was paid for and never stored)
            if vector_scenes:   # the functions that draw frames read one scene package at a time: v/<scene id>/* of the catalog bucket, nothing else, no listing, no write
                for fn in (*v2.chunk_fns, v2.selftest_fn):
                    fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"{self.catalog.bucket.bucket_arn}/v/*"]))
                    fn.add_environment("CATALOG_BUCKET", self.catalog.bucket.bucket_name)
            if whiteboard:   # the functions that draw frames read one drawing package at a time: w/<id>.json of the catalog bucket, nothing else, no listing, no write
                for fn in (*v2.chunk_fns, v2.selftest_fn):
                    fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"{self.catalog.bucket.bucket_arn}/w/*"]))
                    fn.add_environment("CATALOG_BUCKET", self.catalog.bucket.bucket_name)

        active_machine.grant_start_execution(launcher_fn)
        launcher_fn.add_environment("STATE_MACHINE_ARN", active_machine.state_machine_arn)
        # "Try again" (lambdas/video_retry.py), as ONE separate policy (statements added one by one to the launcher's default policy made CDK drop the tombstone's ListUsers and secret rights):
        # give a video's photos back (read the kept originals and cleaned copies under generation/v2/, write the uploads), clear the failed attempt's working files, and read the first run's input
        launcher_retry_policy = iam.Policy(self, "LauncherRetryPolicy", statements=[
            iam.PolicyStatement(actions=["s3:GetObject", "s3:DeleteObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*"]),
            iam.PolicyStatement(actions=["s3:PutObject", "s3:DeleteObject"], resources=[uploads_objects]),   # R255: a video copies its photos to its own ids and drops the shared originals
            iam.PolicyStatement(actions=["states:DescribeExecution"], resources=[f"arn:aws:states:{self.region}:{self.account}:execution:{active_machine.state_machine_name}:*"]),   # older videos: the request they were started with
            iam.PolicyStatement(actions=["states:StopExecution"], resources=[f"arn:aws:states:{self.region}:{self.account}:execution:{active_machine.state_machine_name}:*"]),       # cancel a video that is being made (POST .../cancel)
            iam.PolicyStatement(actions=["s3:DeleteObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/videos/*"]),                                                                   # delete a finished video: its MP4s, previews and GIF
            iam.PolicyStatement(actions=["s3:ListBucket"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}"], conditions={"StringLike": {"s3:prefix": ["videos/*"]}}),                      # ... found by listing that one video's folder
        ])
        launcher_fn.role.attach_inline_policy(launcher_retry_policy)

        # ============================
        # API Gateway + custom domain
        # ============================
        api = apigw.RestApi(
            self,
            "VideoMkApi",
            rest_api_name=stage_names.api_name(stage),
            cloud_watch_role=stage_names.legacy(stage),   # R265: `AWS::ApiGateway::Account` is ONE setting per account and region: only the stage that owns it (qa) creates it. No stage turns on execution logging, so nothing reads that role.
            deploy_options=apigw.StageOptions(
                stage_name="prod",
                throttling_rate_limit=60,   # req/s across the stage (per-user limits are the daily quota); the photo library adds many small requests
                throttling_burst_limit=120,
            ),
        )
        cors_headers = {
            "Access-Control-Allow-Origin": "'*'",
            "Access-Control-Allow-Headers": "'*'",
            "Access-Control-Allow-Methods": "'GET,POST,OPTIONS'",
        }
        api.add_gateway_response("Default4xxGatewayResponse", type=apigw.ResponseType.DEFAULT_4_XX, response_headers=cors_headers)
        api.add_gateway_response("Default5xxGatewayResponse", type=apigw.ResponseType.DEFAULT_5_XX, response_headers=cors_headers)

        if api_host and stage_cfg.get("externalDns") and not domain:
            # R265: the zone lives in ANOTHER account (the old production account): CloudFormation cannot write its records. The certificate is requested and validated BEFORE the deploy
            # (docs/PRODUCTION_STAGE_PLAN_2026-11-30.md section 4: `-c apiCertArn=<arn in this account and region>`), and the one CNAME to the target below is created by hand in the zone.
            api_cert_arn = self.node.try_get_context("apiCertArn")
            if not api_cert_arn:
                raise ValueError(f"stage {stage!r} serves the API on {api_host} with DNS outside this account: pass -c apiCertArn=<ISSUED ACM certificate for {api_host} in {self.region}> (plan, section 4)")
            api_domain = apigw.DomainName(
                self, "ApiDomain", domain_name=api_host, certificate=acm.Certificate.from_certificate_arn(self, "ApiCertificate", str(api_cert_arn)),
                endpoint_type=apigw.EndpointType.REGIONAL, security_policy=apigw.SecurityPolicy.TLS_1_2,
            )
            apigw.BasePathMapping(self, "ApiBasePathMapping", domain_name=api_domain, rest_api=api, stage=api.deployment_stage)
            CfnOutput(self, "ApiHost", value=api_host)
            CfnOutput(self, "ApiDomainTarget", value=api_domain.domain_name_alias_domain_name, description=f"Create in the DNS zone: {api_host} CNAME <this value>")
        if domain:
            hosted_zone = route53.HostedZone.from_lookup(self, "HostedZone", domain_name=domain)
            certificate = acm.Certificate(
                self, "ApiCertificate", domain_name=api_host, validation=acm.CertificateValidation.from_dns(hosted_zone)
            )
            api_domain = apigw.DomainName(
                self, "ApiDomain", domain_name=api_host, certificate=certificate,
                endpoint_type=apigw.EndpointType.REGIONAL, security_policy=apigw.SecurityPolicy.TLS_1_2,
            )
            apigw.BasePathMapping(self, "ApiBasePathMapping", domain_name=api_domain, rest_api=api, stage=api.deployment_stage)
            route53.ARecord(
                self, "ApiAliasRecord", zone=hosted_zone, record_name=api_host,
                target=route53.RecordTarget.from_alias(targets.ApiGatewayDomain(api_domain)),
            )

        users = api.root.add_resource("users")
        user_id = users.add_resource("{user_id}")
        videos = user_id.add_resource("videos")
        generate = videos.add_resource("generate")
        quote_res = videos.add_resource("quote")   # POST: ONE price before Create (lambdas/quote_api.py, served by the launcher; docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md). A static path wins over {video_id}
        video_item = videos.add_resource("{video_id}")
        cancel_res = video_item.add_resource("cancel")   # POST: stop a video that is being made, credits back (lambdas/video_retry.py cancel_handler, served by the launcher)
        resume_res = video_item.add_resource("resume")   # POST: "Try again from where it stopped" (lambdas/video_retry.py resume_handler, served by the launcher; docs/VIDEO_RECOVERY_2026-11-29.md)
        draft_res = video_item.add_resource("draft")   # GET: what "Edit and send again" opens Create with (lambdas/video_retry.py draft_handler, served by the launcher; R257, docs/NO_HARD_STOPS_2026-11-30.md)
        retry_res = video_item.add_resource("retry")   # POST: "Try again" reuses the failed video (lambdas/video_retry.py, served by the launcher)
        wallet_res = user_id.add_resource("wallet")
        usage_res = user_id.add_resource("usage")   # R262 (docs/CREDITS_LEDGER_AND_USAGE_API_2026-11-30.md): GET usage/{activity, receipt/{id}, summary}: ONE greedy child, served by the wallet function (wallet_api.py -> usage_api.py)
        usage_proxy = usage_res.add_resource("{proxy+}")
        consent_res = user_id.add_resource("ai-consent")   # R269 (docs/AI_CONSENT_AND_REPORT_2026-11-30.md): GET / PUT / DELETE the AI data consent, served by the wallet function (wallet_api.consent_route). One CORS preflight (OPTIONS) for the web app's sheet, added in the loop below
        uploads_res = user_id.add_resource("uploads")

        # R265: where a stage is production-like the pool cannot be deleted by a stack update or a console click, and its sign-up and reset e-mails go through SES from our own domain (Cognito's
        # built-in sender is limited to 50 e-mails a day for the whole account and says "no-reply@verificationemail.com"). Nothing changes for a stage without the key: qa keeps the built-in sender.
        pool_extra: Dict[str, Any] = {"deletion_protection": True} if is_prod else {}
        _ses_ctx = self.node.try_get_context("userPoolSesFrom")
        ses_from = str(_ses_ctx if _ses_ctx is not None else (stage_cfg.get("userPoolSesFrom") or "")).strip()
        # 3 Dec 2026: while the SES account is still in the sandbox (production access denied), a stage can ask for Cognito's built-in sender with `userPoolEmail: "cognito_default"` (stages.json or -c userPoolEmail=...).
        # Cap: about 50 e-mails a day for the whole account. Revert by removing the key once SES production access is granted (userPoolSesFrom stays in stages.json for that).
        if str(self.node.try_get_context("userPoolEmail") or stage_cfg.get("userPoolEmail") or "").strip().lower() == "cognito_default":
            ses_from = ""
        if ses_from:
            pool_extra["email"] = cognito.UserPoolEmail.with_ses(from_email=ses_from, from_name="VideoMK", reply_to=str(stage_cfg.get("userPoolReplyTo") or "hello@videomk.com"), ses_verified_domain=ses_from.split("@", 1)[1],
                                                                  ses_region=str(self.node.try_get_context("userPoolSesRegion") or self.region))
        user_pool = cognito.UserPool(
            self, "UserPool",
            user_pool_name=f"videomk-{stage}",
            self_sign_up_enabled=True,
            sign_in_aliases=cognito.SignInAliases(email=True),
            auto_verify=cognito.AutoVerifiedAttrs(email=True),
            password_policy=cognito.PasswordPolicy(min_length=10, require_digits=True, require_lowercase=True, require_uppercase=False, require_symbols=False),
            account_recovery=cognito.AccountRecovery.EMAIL_ONLY,
            removal_policy=keep,
            **pool_extra,
        )
        social_google, social_apple = social_flag(self.node, "socialGoogle"), social_flag(self.node, "socialApple")   # default OFF: docs/AUTH_SOCIAL.md
        client_idps = [cognito.UserPoolClientIdentityProvider.COGNITO] + ([cognito.UserPoolClientIdentityProvider.GOOGLE] if social_google else []) + ([cognito.UserPoolClientIdentityProvider.APPLE] if social_apple else [])
        callback_urls = list(stage_cfg.get("callbackUrls") or ["http://localhost:4321/auth/callback"])
        logout_urls = list(stage_cfg.get("logoutUrls") or ["http://localhost:4321/"])
        user_pool_client = user_pool.add_client(
            "WebClient",
            generate_secret=False,
            o_auth=cognito.OAuthSettings(
                flows=cognito.OAuthFlows(authorization_code_grant=True),
                scopes=[cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL, cognito.OAuthScope.PROFILE],
                callback_urls=callback_urls, logout_urls=logout_urls,
            ),
            supported_identity_providers=client_idps,
            prevent_user_existence_errors=True,
        )
        # Native iOS/Android apps: public client, authorization code + PKCE through the hosted UI, custom-scheme redirect.
        mobile_client = user_pool.add_client(
            "MobileClient",
            generate_secret=False,
            o_auth=cognito.OAuthSettings(
                flows=cognito.OAuthFlows(authorization_code_grant=True),
                scopes=[cognito.OAuthScope.OPENID, cognito.OAuthScope.EMAIL, cognito.OAuthScope.PROFILE],
                callback_urls=["com.videomk.app://auth/callback"], logout_urls=["com.videomk.app://auth/signout"],
            ),
            # Admin password auth needs IAM credentials, so it is not reachable by app users; QA scripts use it to get test tokens.
            auth_flows=cognito.AuthFlow(admin_user_password=(stage != "prod") or str(self.node.try_get_context("adminPasswordAuth") or "").lower() in ("1", "true")),   # R265: `-c adminPasswordAuth=1` only for the cut-over smoke test of a stage that is not prod-like (prod default OFF: the preflight fails while it is on)
            supported_identity_providers=client_idps,
            access_token_validity=Duration.hours(1), id_token_validity=Duration.hours(1), refresh_token_validity=Duration.days(60),
            prevent_user_existence_errors=True,
        )
        # Sign-in runs on our own host (`-c authDomain=login.videomk.com -c authCertArn=<ACM cert in us-east-1>`): Google and Apple show it on their consent screens.
        auth_host, auth_cert = self.node.try_get_context("authDomain"), self.node.try_get_context("authCertArn")
        if auth_host and auth_cert:
            hosted_ui = user_pool.add_domain("HostedUi", custom_domain=cognito.CustomDomainOptions(domain_name=auth_host, certificate=acm.Certificate.from_certificate_arn(self, "AuthCert", auth_cert)), managed_login_version=login_branding_cdk.domain_version(self.node))
            if self.node.try_get_context("authZoneId"):
                zone = route53.HostedZone.from_hosted_zone_attributes(self, "AuthZone", hosted_zone_id=self.node.try_get_context("authZoneId"), zone_name=auth_host.split(".", 1)[1])
                route53.ARecord(self, "AuthAlias", zone=zone, record_name=auth_host, target=route53.RecordTarget.from_alias(targets.UserPoolDomainTarget(hosted_ui)))
            else:   # R265: the zone is in another account: no record here; the alias to this CloudFront name is created by hand (plan, section 4)
                CfnOutput(self, "AuthDomainTarget", value=hosted_ui.cloud_front_endpoint, description=f"Create in the DNS zone: {auth_host} A (alias) / CNAME to this CloudFront name")
        else:
            hosted_ui = user_pool.add_domain("HostedUi", cognito_domain=cognito.CognitoDomainOptions(domain_prefix=f"videomk-{stage}-{self.account[-6:]}"), managed_login_version=login_branding_cdk.domain_version(self.node))
        login_branding_cdk.attach(self, user_pool=user_pool, clients=[user_pool_client, mobile_client], domain=hosted_ui)   # branded Managed Login page (login_branding/), docs/AUTH_SOCIAL.md
        social = SocialAuth(self, "SocialAuth", user_pool=user_pool, hosted_ui=hosted_ui, google=social_google, apple=social_apple, make_fn=make_fn)
        social.attach_clients(user_pool_client, mobile_client)
        if unconfirmed_cleanup_enabled(self.node):   # on by default; `-c unconfirmedCleanup=0` removes it
            UnconfirmedCleanup(self, "UnconfirmedCleanup", user_pool=user_pool, make_fn=make_fn, max_age_hours=unconfirmed_max_age_hours(self.node))
        CfnOutput(self, "ApiUrl", value=api.url)
        CfnOutput(self, "UserPoolId", value=user_pool.user_pool_id)
        CfnOutput(self, "UserPoolClientId", value=user_pool_client.user_pool_client_id)
        CfnOutput(self, "MobileClientId", value=mobile_client.user_pool_client_id)
        CfnOutput(self, "AuthDomain", value=hosted_ui.base_url())
        CfnOutput(self, "AssetsBucketName", value=assets_bucket.bucket_name)
        authorizer = apigw.CognitoUserPoolsAuthorizer(self, "ApiAuthorizer", cognito_user_pools=[user_pool])

        for resource, methods in ((users, ["GET", "POST", "OPTIONS"]), (user_id, ["GET", "POST", "OPTIONS"]), (videos, ["GET", "POST", "OPTIONS"]), (generate, ["POST", "OPTIONS"]), (quote_res, ["POST", "OPTIONS"]), (video_item, ["GET", "DELETE", "OPTIONS"]), (retry_res, ["POST", "OPTIONS"]), (resume_res, ["POST", "OPTIONS"]), (cancel_res, ["POST", "OPTIONS"]), (wallet_res, ["GET", "OPTIONS"]), (usage_proxy, ["GET", "OPTIONS"]), (uploads_res, ["POST", "OPTIONS"]), (consent_res, ["GET", "PUT", "DELETE", "OPTIONS"])):
            resource.add_cors_preflight(allow_origins=apigw.Cors.ALL_ORIGINS, allow_methods=methods, allow_headers=["Content-Type", "Authorization", "X-Region", "X-Timezone", "X-Locale"])

        cognito_auth = dict(authorization_type=apigw.AuthorizationType.COGNITO, authorizer=authorizer)
        videos.add_method("GET", lambda_integration(list_videos_fn), **cognito_auth)
        video_item.add_method("GET", lambda_integration(get_video_fn), **cognito_auth)
        wallet_res.add_method("GET", lambda_integration(wallet_fn), **cognito_auth)
        usage_proxy.add_method("GET", lambda_integration(wallet_fn), **cognito_auth)   # one permission for the function on this API, not one per method
        for consent_method in ("GET", "PUT", "DELETE"):   # one Lambda permission for the function on this API (scope_permission_to_method=False), not one per method: 1 resource + 3 methods
            consent_res.add_method(consent_method, lambda_integration(wallet_fn), **cognito_auth)
        uploads_res.add_method("POST", lambda_integration(uploads_fn), **cognito_auth)

        # The creation options (docs/CREATE_OPTIONS_FLOW.md): GET /capabilities, and the ready formats/languages the launcher enforces. `-c readyAspects=16:9,9:16 -c betaAspects=9:16` switches vertical on.
        # `-c readyResolutions=720p,1080p,2160p` switches 4K on (docs/FOUR_K.md). A 4K render chunk peaks near 5.5 GB (measured), so it is refused where the functions are capped below 10 GB.
        ready_resolutions = str(self.node.try_get_context("readyResolutions") or "720p,1080p")
        if "2160p" in [r.strip() for r in ready_resolutions.split(",")] and MEM_CAP < 10240:
            raise ValueError(f"4K (readyResolutions with 2160p) needs 10240 MB render functions; this stage caps Lambda memory at {MEM_CAP} MB (lambdaMemoryCap). See docs/FOUR_K.md.")
        # R454: the languages the create form may FORCE (`language` in the request, the `languages` list of capabilities) are the languages this stage narrates (videoLanguages), not only English and Spanish.
        # `-c readyLanguages=en,es` still narrows the list; a language the stage does not narrate is refused here, at synth, because the engine would ignore the choice without saying so.
        ready_languages = resolve_ready_languages(self.node.try_get_context("readyLanguages"), video_languages)
        req_options = RequestOptions(
            self, "RequestOptions", make_fn=make_fn, user_id_resource=user_id, cognito_auth=cognito_auth, launcher_fn=launcher_fn,
            ready_aspects=str(self.node.try_get_context("readyAspects") or "16:9"), beta_aspects=str(self.node.try_get_context("betaAspects") or ""),
            ready_languages=ready_languages, intake_enabled=str(self.node.try_get_context("intakeEnabled") or "").lower() in ("1", "true"),
            ready_resolutions=ready_resolutions,
            also=[v2.plan_fn],   # R314: the Plan step reads READY_ASPECTS (engine/format_options.ready_aspects) to shape a recording-led plan; without it a 9:16 recording was planned 16:9 (live check, 1 Dec 2026)
        )
        # what capabilities says about the looks of this stage (lambdas/capabilities_api.looks): the same three switches the engine functions get
        for ctx_key, env_key in (("vectorScenes", "VECTOR_SCENES"), ("bgAnimated", "BG_ANIMATED"), ("bgLoops", "BG_LOOPS"), ("whiteboard", "WHITEBOARD"), ("presenters", "PRESENTERS")):
            if str(self.node.try_get_context(ctx_key) or ("1" if stage_cfg.get(ctx_key) else "")).lower() in ("1", "true"):
                req_options.fn.add_environment(env_key, "1")

        # PowerPoint to video (docs/DECK_TO_VIDEO.md): only with `-c deckToVideo=1` (default off). Needs Docker on the deploying machine (the converter image).
        if str(self.node.try_get_context("deckToVideo") or "").lower() in ("1", "true"):
            self.deck = DeckToVideo(self, "DeckToVideo", make_fn=make_fn, assets_bucket=ASSETS_BUCKET, usage_table=usage_table, plan_fn=v2.plan_fn, launcher_fn=launcher_fn,
                                    capabilities_fn=req_options.fn, user_resource=user_id, auth=cognito_auth, cors_headers=["Content-Type", "Authorization", "X-Region", "X-Timezone", "X-Locale"],
                                    memory_mb=min(MEM_CAP, 3008), concurrency=int(self.node.try_get_context("deckConcurrency")) if self.node.try_get_context("deckConcurrency") else None)

        # Video upload (docs/VIDEO_UPLOAD_2026-11-28.md): only with `-c videoUpload=1` (default off). The feature lives in the stack videomk-<stage>-vidup (backend/vidup_stack.py);
        # here the launcher only learns the bucket's NAME and may read the kept copies of the account's clips: no resource, one variable, one statement, no cross-stack reference.
        quote_env: Dict[str, str] = {}   # R346: the names the in-process quote of the request check reads (names only, no right): the launcher's own values, applied to the brief function below
        if str(self.node.try_get_context("videoUpload") or "").lower() in ("1", "true"):
            from vidup_stack import bucket_name as vidup_bucket_name
            vidup_bucket = vidup_bucket_name(stage, self.account)
            launcher_fn.add_environment("VIDUP_BUCKET", vidup_bucket)
            quote_env.update(VIDUP_BUCKET=vidup_bucket, PREPARE_MEDIA_STEP="1")
            launcher_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{vidup_bucket}/clips/*"]))
            launcher_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*/assets/uclip_*"]))   # the copy of each clip (and its sound) into the video's own assets
            # R243 spilled the planner's data about many clips to `assets/video_assets.json` (vidup.spill_assets) and R251's steps also write `assets/understood.json` and the cut moments' keys into the stored plan:
            # three exact objects, in the separate policy (a longer default policy overflows into a new resource)
            launcher_retry_policy.add_statements(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*/assets/video_assets.json", f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*/assets/understood.json",
                                                                                                          f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*/plan_r1.json",
                                                                                                          f"arn:aws:s3:::{ASSETS_BUCKET}/generation/v2/*/assets/recording.json"]))   # R314: understand_media._keep_recording writes it (the live check found the grant missing)
            # R192 (docs/CREATE_FIRE_AND_FORGET_DESIGN.md): the launcher also runs the generate workflow's PrepareMedia steps (lambdas/prepare_media.py): it starts the analysis of a library video by the analysis
            # function's fixed NAME (the precedent of the media library) and the workflow calls the launcher by name. One variable per function and one statement, no resource. 
            analyse_name = f"videomk-{stage}-vidup-analyse"
            launcher_fn.add_environment("ANALYSE_FUNCTION", analyse_name)
            launcher_fn.add_environment("PREPARE_MEDIA_STEP", "1")
            launcher_fn.add_to_role_policy(iam.PolicyStatement(actions=["lambda:InvokeFunction"], resources=[f"arn:aws:lambda:{self.region}:{self.account}:function:{analyse_name}"]))
            if digest_flag:   # R251: the launcher (its UNDERSTAND steps) calls the digest API by name; least privilege: ONE function. The digest stack's resource policy lets the launcher's role in (-c lvdCallers, default the launcher). In the separate policy: one more statement on the default policy overflows it.
                digest_name = f"videomk-{stage}-lvd-api"
                launcher_fn.add_environment("DIGEST_FUNCTION", digest_name)
                launcher_fn.add_environment("UNDERSTAND_STEP", "1")
                quote_env.update(DIGEST_FUNCTION=digest_name, UNDERSTAND_STEP="1")   # names only: without them the in-process quote says the server cannot hear a recording (route story)
                launcher_retry_policy.add_statements(iam.PolicyStatement(actions=["lambda:InvokeFunction"], resources=[f"arn:aws:lambda:{self.region}:{self.account}:function:{digest_name}"]))
            if self.node.try_get_context("vidupApiUrl"):   # the apps learn where to send clips from GET .../capabilities (`video_upload.api_url`)
                req_options.fn.add_environment("VIDUP_API_URL", str(self.node.try_get_context("vidupApiUrl")))
                req_options.fn.add_environment("VIDUP_BUCKET", vidup_bucket)   # capabilities reports `enabled` from this variable (common/vidup.capabilities)
                req_options.fn.add_environment("PREPARE_MEDIA_STEP", "1")   # capabilities tells the apps this server prepares library videos after Create (`video_upload.prepare_after_create`)
                if digest_flag:   # R251: ... and understands long ones (`video_upload.understands_long_videos`); names only, no invoke right
                    req_options.fn.add_environment("DIGEST_FUNCTION", f"videomk-{stage}-lvd-api")
                    req_options.fn.add_environment("UNDERSTAND_STEP", "1")

        # Share links (docs/SHARE_PREVIEWS_2026-11-28.md): only with `-c shareBucket=<ShareBucketName output> -c shareDistributionId=<ShareDistributionId output>` of the share stack (deploy that first).
        # A deleted video must take its public link with it: the launcher (DELETE .../videos/{id}) learns the two names and may delete objects in that bucket and invalidate that one distribution,
        # as two more statements of the launcher's existing retry policy (no new resource); the account deleter gets the same from AccountDeletion below. Absent: nothing is added and nothing is called.
        share_bucket_ctx, share_dist_ctx = self.node.try_get_context("shareBucket"), self.node.try_get_context("shareDistributionId")
        if bool(share_bucket_ctx) != bool(share_dist_ctx):
            raise ValueError("Pass both -c shareBucket and -c shareDistributionId (the share stack's outputs ShareBucketName and ShareDistributionId), or neither.")
        share_bucket_ctx, share_dist_ctx = (str(share_bucket_ctx), str(share_dist_ctx)) if share_bucket_ctx else (None, None)
        if share_bucket_ctx:
            launcher_fn.add_environment("SHARE_BUCKET", share_bucket_ctx)
            launcher_fn.add_environment("DISTRIBUTION_ID", share_dist_ctx)
            launcher_retry_policy.add_statements(
                iam.PolicyStatement(actions=["s3:DeleteObject"], resources=[f"arn:aws:s3:::{share_bucket_ctx}/*"]),
                iam.PolicyStatement(actions=["cloudfront:CreateInvalidation"], resources=[f"arn:aws:cloudfront::{self.account}:distribution/{share_dist_ctx}"]))
        vidup_flag = str(self.node.try_get_context("videoUpload") or "").lower() in ("1", "true")

        # ----------------------------
        # The private photo library: storage, search and its routes (docs/MEDIA_LIBRARY.md). Needs the engine layer (Pillow, numpy).
        # ----------------------------
        model_env = {env_key: str(self.node.try_get_context(ctx_key)) for ctx_key, env_key in (("planModelId", "PLAN_MODEL_ID"), ("scriptEffort", "SCRIPT_EFFORT"), ("reviewModelId", "REVIEW_MODEL_ID")) if self.node.try_get_context(ctx_key)}
        media = MediaLibrary(
            self, "MediaLibrary", extra_env=model_env, stage=stage, account=self.account, region=self.region, is_prod=is_prod, make_fn=make_fn, engine_layer=engine_layer, flags_table=flags_table,
            usage_table=usage_table, user_id_resource=user_id, cognito_auth=cognito_auth, launcher_fn=launcher_fn, assets_bucket_name=ASSETS_BUCKET,
            # the web app's origins (no local dev server in prod): browser upload of library photos
            web_origins=[o for o in _web_origins(stage_cfg) if not (is_prod and "localhost" in o)],
            vidup_bucket_name=__import__("vidup_stack").bucket_name(stage, self.account) if vidup_flag else "", launcher_policy=launcher_retry_policy,   # videos in My media (docs/MEDIA_VIDEOS_2026-11-28.md)
        )

        if media is not None:   # R314: recording-led videos are cut by ffmpeg straight from the person's original in the media bucket (render chunks, audio, timeline): one statement on existing roles, no new resource
            v2.allow_recording_sources(media.media_bucket_name)

        # The watermark (docs/WATERMARK.md): saved settings and logo, and what the launcher, capabilities and the plan step need. On by default, `-c watermark=0` removes it; `-c forceWatermark=1` is the free-tier policy.
        watermark = None
        if watermark_enabled(self.node):
            watermark = WatermarkSettings(
                self, "Watermark", make_fn=make_fn, engine_layer=engine_layer, usage_table=usage_table, flags_table=flags_table, assets_bucket_name=ASSETS_BUCKET, user_id_resource=user_id,
                cognito_auth=cognito_auth, cors_headers=["Content-Type", "Authorization", "X-Region", "X-Timezone", "X-Locale"], launcher_fn=launcher_fn, capabilities_fn=req_options.fn,
                plan_fn=v2.plan_fn, force=watermark_forced(self.node) if self.node.try_get_context("forceWatermark") is not None else bool(stage_cfg.get("forceWatermark")),   # stages.json "forceWatermark": free accounts always carry the videomk name (docs/WATERMARK.md section 5); -c forceWatermark=0|1 overrides
            )

        # The request check (safety, clarity) and the per-account record of safety stops: docs/INTAKE_AND_SAFETY.md. Same small-model override as above.
        intake = RequestIntake(
            self, "RequestIntake", account=self.account, is_prod=is_prod, make_fn=make_fn, flags_table=flags_table, usage_table=usage_table, videos_resource=videos, cognito_auth=cognito_auth,
            launcher_fn=launcher_fn, extra_env={"REVIEW_MODEL_ID": str(self.node.try_get_context("reviewModelId"))} if self.node.try_get_context("reviewModelId") else {},
            stage=stage, region=str(stage_cfg.get("region") or self.region), guarded=[v2.plan_fn], guardrail=str(self.node.try_get_context("guardrailOff") or "") not in ("1", "true"),   # R523: the guardrail (docs/GUARDRAILS_DESIGN.md); `-c guardrailOff=1` leaves it out
        )
        # R346: the request check prices the request in-process (R340 `credits_for`: quote_api.handler), so it needs what the quote needs and nothing more. Environment: the format settings, the plans
        # settings (with the plans block below) and the launcher's names for the upload and understand steps. Rights: see plans_feature (read entitlements, the plans parameter, read the wallet, the signing key).
        for k, v in {**req_options.settings, **quote_env}.items():
            intake.brief_fn.add_environment(k, v)
        if getattr(self, "deck", None) is not None:   # templates.stage_missing("decks") runs in the brief too: without the flag the slides template answered template_unknown there
            from deck import enable_decks_flag
            enable_decks_flag(intake.brief_fn)
        # R399: the runtime template catalog (common/templates.py reads s3://<stage catalog bucket>/templates/catalog.json, cached 60 s; `scripts/templates_publish.py` writes it). Capabilities, the launcher (Create and the
        # quote) and the request check (brief) import it. One variable and ONE read-only statement (templates/* only: no listing, no write) per function; no new resource. Without the catalog bucket
        # (`-c imageCatalog=1` off) nothing is added and the Lambdas serve the copy bundled in the code. TEMPLATES_PREVIEW_BASE is NOT set: the bucket is private (no CloudFront/S3 path serves previews yet).
        # The `tpl:<day>` statistics row is written by the launcher only, which already has the usage table read-write (grant_read_write_data): no new LeadingKeys statement is needed.
        if getattr(self, "catalog", None) is not None:
            templates_read = iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"{self.catalog.bucket.bucket_arn}/templates/*"])
            for fn in (req_options.fn, launcher_fn, intake.brief_fn):
                fn.add_environment("TEMPLATES_CATALOG_BUCKET", self.catalog.bucket.bucket_name)
            req_options.fn.add_to_role_policy(templates_read)
            intake.brief_fn.add_to_role_policy(templates_read)
            launcher_retry_policy.add_statements(templates_read)   # the launcher's default policy is at its size limit (one more statement there makes CDK add an overflow policy = a new resource): the statement goes into this existing policy
        if first_video_policy:   # "is this still the person's first video?" reads the owner's rows by GSI_UserVideos (common/first_video.py): capabilities and the request check, read only. Policy statements only: no new resource
            for fn in (req_options.fn, intake.brief_fn):
                videos_table.grant_read_data(fn)
        if media is not None:   # the check also reads what a library video shows (stored on the item: lines and summary), so the questions fit it
            media.table.grant_read_data(intake.brief_fn)
            intake.brief_fn.add_environment("MEDIA_TABLE", media.table.table_name)
            # R406 ("Remember this spelling", common/my_spellings.py): the editor's apply function saves the person's own wrong -> right pair as one row of their partition (`sk = "vocab"`) of the library table, only when the
            # toggle was on. One variable and one statement (Get, Put and Delete of a single item: no Query, no Scan) on the EXISTING function's role: no new resource (docs/FIX_A_WORD_R406.md).
            v2.editor_apply_fn.add_environment("MEDIA_TABLE", media.table.table_name)
            v2.editor_apply_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:DeleteItem"], resources=[media.table.table_arn]))
        # The request check and the launcher know the looks of this stage (common/looks.py): the same switches as capabilities and the engine, so the check never claims
        # the product "cannot make cartoons" and a look wish that is adapted gets its note. Environment variables on existing functions only: no new resource.
        for ctx_key, env_key in (("vectorScenes", "VECTOR_SCENES"), ("bgAnimated", "BG_ANIMATED"), ("bgLoops", "BG_LOOPS"), ("whiteboard", "WHITEBOARD"), ("presenters", "PRESENTERS")):
            if str(self.node.try_get_context(ctx_key) or ("1" if stage_cfg.get(ctx_key) else "")).lower() in ("1", "true"):
                for fn in (intake.brief_fn, launcher_fn):
                    fn.add_environment(env_key, "1")
        # the request check names the languages a video can be made in on this stage (the same list the engine gets): a variable on existing functions only
        if str(self.node.try_get_context("videoLanguages") or stage_cfg.get("videoLanguages") or ""):
            for fn in (intake.brief_fn, launcher_fn):
                fn.add_environment("VIDEO_LANGUAGES", str(self.node.try_get_context("videoLanguages") or stage_cfg.get("videoLanguages")))

        # ----------------------------------------------------------------------------
        # Account deletion (docs/ACCOUNT_DELETION.md): POST /users/{user}/account/delete, an SQS worker that removes everything and then the Cognito user.
        # `-c appleRevoke=1` adds Sign in with Apple token revocation; `-c accountTombstone=1` keeps a salted hash of the verified email for `-c tombstoneDays` (default 90) so a deleted account
        # cannot collect a second welcome credit (an owner decision: privacy versus abuse; default OFF).
        # ----------------------------------------------------------------------------
        # User feedback (docs/FEEDBACK.md): on by default, `-c feedback=0` removes it.
        feedback_loop = None
        if feedback_enabled(self.node):
            feedback_loop = FeedbackLoop(self, "Feedback", is_prod=is_prod, make_fn=make_fn, usage_table=usage_table, user_id_resource=user_id, cognito_auth=cognito_auth,
                                         cors_headers=["Content-Type", "Authorization", "X-Region", "X-Timezone", "X-Locale"])
        apple_revoke, tombstone = social_flag(self.node, "appleRevoke"), social_flag(self.node, "accountTombstone")
        apple_layer = None
        if apple_revoke:
            apple_dir = os.path.join(os.path.dirname(__file__), "layers", "apple_deps")
            if not os.path.isdir(os.path.join(apple_dir, "python")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
                raise ValueError("Apple layer not built. Run `backend/layers/build_layer.sh apple_deps` first.")
            apple_layer = _lambda.LayerVersion(self, "AppleDepsLayer", code=_lambda.Code.from_asset("layers/apple_deps"), compatible_runtimes=[_lambda.Runtime.PYTHON_3_12],
                                               compatible_architectures=[_lambda.Architecture.X86_64], description="cryptography (ES256 client secret for Sign in with Apple revocation)")
        deletion = AccountDeletion(
            self, "AccountDeletion", stage=stage, is_prod=is_prod, make_fn=make_fn, user_pool=user_pool, api=api, user_id_resource=user_id, cognito_auth=cognito_auth,
            cors_headers=["Content-Type", "Authorization", "X-Region", "X-Timezone", "X-Locale"], common_env=common_env, videos_table=videos_table, usage_table=usage_table, wallet_table=wallet_table,
            flags_table=flags_table, safety_table=intake.table, feedback_table=feedback_loop.table if feedback_loop else None, assets_bucket_name=ASSETS_BUCKET, generate_machines=[active_machine], edit_machine=v2.edit_state_machine,
            media=media, tombstone=tombstone, tombstone_days=int(self.node.try_get_context("tombstoneDays") or 90), domain=api_host,
            web_return_url=callback_urls[0].rsplit("/auth/callback", 1)[0].rstrip("/") + "/delete-account", apple=apple_revoke, apple_layer=apple_layer,
            share_bucket=share_bucket_ctx, share_distribution_id=share_dist_ctx,
            vidup_bucket=__import__("vidup_stack").bucket_name(stage, self.account) if vidup_flag else None,
            lv_bucket=__import__("lv_stack").bucket_name(stage, self.account) if str(self.node.try_get_context("lvDeletion") or "").lower() in ("1", "true") else None,   # R251: the customer long-video stack's data: its originals, work files, results and jobs (-c lvDeletion=1, once that stack is deployed)
            pay_table=str(self.node.try_get_context("payTable")) if self.node.try_get_context("payTable") else None,   # R353: the pay stack's table name (its output PayTableName), by name only, so account deletion also covers payments data (-c payTable=<name> once the pay stack is deployed)
            pay_stripe_secret=str(self.node.try_get_context("payStripeSecret")) if self.node.try_get_context("payStripeSecret") else None,   # R554: the Stripe secret NAME the deletion worker may read to cancel web subscriptions (-c payStripeSecret=videomk/<stage>/pay/stripe, together with payTable)
            lv_jobs_table=f"videomk-{stage}-lv-jobs" if str(self.node.try_get_context("lvDeletion") or "").lower() in ("1", "true") else None,
            lvd_bucket=__import__("lv_digest_stack").bucket_name(stage, self.account) if str(self.node.try_get_context("videoDigest") or "").lower() in ("1", "true") else None,   # R247: the digest stack's bucket, by name only (-c videoDigest=1 once that stack is deployed)
        )
        for fn in (wallet_fn, launcher_fn):   # the wallet refuses a welcome credit to an account that is being deleted (and, with the tombstone on, to a returning one)
            deletion.table.grant_read_data(fn)
            for k in ("DELETION_TABLE", "USER_POOL_ID", "DELETION_KEY_SECRET", "TOMBSTONE_ENABLED", "TOMBSTONE_DAYS"):
                fn.add_environment(k, deletion.base_env[k])
            if tombstone:
                deletion.key_secret.grant_read(fn)
                fn.add_to_role_policy(iam.PolicyStatement(actions=["cognito-idp:ListUsers"], resources=[user_pool.user_pool_arn]))

        # Plans, phase 1 (docs/PLANS.md): entitlements, plan limits, the free plan's knobs and abuse controls, GET .../plan, GET /gallery, the purchase stubs, the daily metric.
        # Additive (two new tables, one SSM parameter, new functions and routes); `-c plans=0` removes it; `-c deviceProof=1` adds the device-proof routes (needs the apple_deps layer).
        if plans_enabled(self.node):
            device_layer = None
            if plans_device_proof(self.node):
                if apple_layer is None:
                    apple_dir = os.path.join(os.path.dirname(__file__), "layers", "apple_deps")
                    if not os.path.isdir(os.path.join(apple_dir, "python")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
                        raise ValueError("Apple layer not built (deviceProof needs `cryptography`). Run `backend/layers/build_layer.sh apple_deps` first.")
                    apple_layer = _lambda.LayerVersion(self, "AppleDepsLayer", code=_lambda.Code.from_asset("layers/apple_deps"), compatible_runtimes=[_lambda.Runtime.PYTHON_3_12],
                                                       compatible_architectures=[_lambda.Architecture.X86_64], description="cryptography (Sign in with Apple revocation, device proofs)")
                device_layer = apple_layer
            self.plans = Plans(
                self, "Plans", stage=stage, is_prod=is_prod, make_fn=make_fn, api=api, user_id_resource=user_id, cognito_auth=cognito_auth,
                cors_headers=["Content-Type", "Authorization", "X-Region", "X-Timezone", "X-Locale", "X-Platform"], assets_bucket_name=ASSETS_BUCKET, videos_table=videos_table,
                usage_table=usage_table, wallet_table=wallet_table, flags_table=flags_table, launcher_fn=launcher_fn, wallet_fn=wallet_fn, capabilities_fn=req_options.fn,
                watermark_fn=watermark.api_fn if watermark is not None else None, pricing_fns=[intake.brief_fn], library_fns=[media.api_fn, media.ingest_fn] if media is not None else [], deletion=deletion,
                tombstone=tombstone, user_pool_arn=user_pool.user_pool_arn, device_layer=device_layer, eta_fns=[list_videos_fn, get_video_fn] + ([self.deck.decks_fn] if getattr(self, "deck", None) is not None else []),   # R259: the cards read the self-calibrated time knobs; R475: the decks API reads the knob `web_address_on` (and the document page knobs) the same way: name + read access on its own default policy, no new resource
            )

        # Reject malformed/oversized prompts at the edge, before any Lambda runs.
        generate_model = api.add_model(
            "GenerateRequestModel",
            content_type="application/json",
            model_name="GenerateRequest",
            schema=apigw.JsonSchema(
                schema=apigw.JsonSchemaVersion.DRAFT4,
                type=apigw.JsonSchemaType.OBJECT,
                # no "required": a prompt is required unless a deck is given, and the launcher decides (a deck needs no description). An empty list is invalid in JSON Schema draft 4.
                properties={
                    "prompt": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, max_length=50000),   # R490: NO minimum at the edge. A minimum here answered "Invalid request body" (API Gateway's generic text) to a video made from own media with no or a short description, which the launcher accepts (it fills in a default) and to a too-short text, which the launcher answers in words (create.prompt_min). The launcher owns the minimum.   # R407: the edge only keeps the hard ceiling (= common/prompt_limits.MAX_ALLOWED, a test checks it); the real limit is the server knob PROMPT_MAX_CHARS (default 10,000), enforced by the launcher
                    "deck": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, pattern="^[0-9a-f]{16}$"),   # a prepared presentation (docs/DECK_TO_VIDEO.md); ownership and readiness: the launcher
                    "client_request_id": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, min_length=8, max_length=64),
                    "price_token": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, max_length=600),   # R248: the signed price the quote gave; checked by the launcher (common/pricing.py)
                    "grace": apigw.JsonSchema(type=apigw.JsonSchemaType.BOOLEAN),   # R264: true = the start window and the stop rules shown to the person; false = "Don't wait next time" (common/grace.py)
                    "target_minutes": apigw.JsonSchema(one_of=[   # a number of minutes, or the word "auto" (R283: the launcher picks the length; R287: this model refused the word, so every Auto request died here as "Invalid request body")
                        apigw.JsonSchema(type=apigw.JsonSchemaType.NUMBER, minimum=0.25, maximum=12),
                        apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, enum=["auto"])]),
                    "theme": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, enum=["midnight", "paper", "sunrise"]),
                    "max_images_per_minute": apigw.JsonSchema(type=apigw.JsonSchemaType.NUMBER, minimum=0, maximum=10),
                    "captions": apigw.JsonSchema(type=apigw.JsonSchemaType.BOOLEAN),
                    "language": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, pattern="^(auto|[a-z]{2})$"),   # which ones are ready is a server setting, checked by the launcher
                    "platform": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, enum=["youtube", "shorts", "tiktok", "reels", "instagram_feed", "linkedin", "x", "other"]),
                    "aspect": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, enum=["16:9", "9:16", "1:1", "4:5"]),   # readiness: the launcher
                    "resolution": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, enum=["720p", "1080p", "2160p"]),   # readiness (readyResolutions): the launcher
                    "web_address": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, min_length=10, max_length=2000, pattern="^[Hh][Tt][Tt][Pp][Ss]?://"),   # R475: a link already read by POST .../decks {format: "web"}; the launcher validates it in full (common/web_source.normalize) and never fetches
                    "brief": apigw.JsonSchema(type=apigw.JsonSchemaType.OBJECT),   # bounded and checked in full by the launcher (2 KB)
                    "media_meta": apigw.JsonSchema(type=apigw.JsonSchemaType.OBJECT),   # {media id: {taken, lat, lon}}, checked in full by the launcher
                    "media": apigw.JsonSchema(type=apigw.JsonSchemaType.ARRAY, min_items=1, max_items=500,   # = common.photo_ids.MAX_PHOTOS (R230: 100 before; tests/test_curate.py checks both lists)
                                              items=apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, pattern="^[0-9a-f]{16}$")),
                    "library_media": apigw.JsonSchema(type=apigw.JsonSchemaType.ARRAY, min_items=1, max_items=500,   # an id (a photo, or a video with the defaults) or {id, start, sound} (a video's choices made in Create: docs/MEDIA_VIDEOS_RAW_2026-11-29.md); the launcher checks it in full
                                                      items=apigw.JsonSchema(one_of=[
                                                          apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, pattern="^[0-9a-f]{16}$"),
                                                          apigw.JsonSchema(type=apigw.JsonSchemaType.OBJECT, required=["id"], additional_properties=False, properties={
                                                              "id": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, pattern="^[0-9a-f]{16}$"),
                                                              "start": apigw.JsonSchema(type=apigw.JsonSchemaType.NUMBER, minimum=0, maximum=600),
                                                              "sound": apigw.JsonSchema(type=apigw.JsonSchemaType.BOOLEAN)})])),
                    "video_assets": apigw.JsonSchema(type=apigw.JsonSchemaType.ARRAY, min_items=1, max_items=500,   # = vidup.MAX_IDS_PER_VIDEO = photo_ids.MAX_PHOTOS (R230: 6 before; photos and videos share one total);   # the person's own clips (docs/VIDEO_UPLOAD_2026-11-28.md): ready ids; ownership and readiness: the launcher
                                                     items=apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, pattern="^[0-9a-f]{32}$")),
                },
            ),
        )
        validator = api.add_request_validator("GenerateBodyValidator", validate_request_body=True, validate_request_parameters=False)
        generate.add_method(
            "POST",
            lambda_integration(launcher_fn),
            request_validator=validator,
            request_models={"application/json": generate_model},
            **cognito_auth,
        )
        # R248: the quote has the Create body's shape (same model and validator): ONE price, the plan's limits, the capacity and the time, before Create. Same function, same permissions as the launcher.
        quote_res.add_method("POST", lambda_integration(launcher_fn), request_validator=validator, request_models={"application/json": generate_model}, **cognito_auth)
        # R248: the price token is signed with a domain-separated HMAC of the deletion key (common/deletion.mac). The launcher already reads that key where plans are on (plans_feature.py `read_key`, the claim hashes); with `-c plans=0`
        # it cannot, and the quote then answers with `price_token: null` (Create charges the price at that time). No statement is added here: one more would overflow the launcher role's policy into a new resource.
        # "Try again" on a video that did not finish reuses that video (no second row): POST .../videos/{id}/retry; DELETE .../videos/{id} removes a failed one. Both are served by the launcher (lambdas/video_retry.py).
        retry_res.add_method("POST", lambda_integration(launcher_fn), **cognito_auth)
        draft_res.add_method("GET", lambda_integration(launcher_fn), **cognito_auth)   # the request of a failed, cancelled or refused video as it was (owner only, read only). Native apps only: no CORS preflight and one invoke permission, 3 resources in all (the stack is close to the 500 limit)
        resume_res.add_method("POST", lambda_integration(launcher_fn), **cognito_auth)   # the same video from where it stopped, no charge (video_retry.resume_handler)
        video_item.add_method("DELETE", lambda_integration(launcher_fn), **cognito_auth)
        cancel_res.add_method("POST", lambda_integration(launcher_fn), **cognito_auth)   # stop a video that is being made, credits back (lambdas/video_retry.py cancel_handler)

        # ----------------------------
        # Editor API: read the plan, submit validated edits.
        # ----------------------------
        plan_res = video_item.add_resource("plan")
        edits_res = video_item.add_resource("edits")
        plan_res.add_cors_preflight(allow_origins=apigw.Cors.ALL_ORIGINS, allow_methods=["GET", "OPTIONS"], allow_headers=["Content-Type", "Authorization", "X-Locale"])
        edits_res.add_cors_preflight(allow_origins=apigw.Cors.ALL_ORIGINS, allow_methods=["POST", "OPTIONS"], allow_headers=["Content-Type", "Authorization", "X-Locale"])
        plan_res.add_method("GET", lambda_integration(v2.editor_get_fn), **cognito_auth)
        edits_model = api.add_model(
            "EditRequestModel", content_type="application/json", model_name="EditRequest",
            schema=apigw.JsonSchema(
                schema=apigw.JsonSchemaVersion.DRAFT4, type=apigw.JsonSchemaType.OBJECT,   # (R406: `base_rev` is no longer required HERE: the fix-a-word op may leave it out, a recording-led video has no editor screen to read it from; the handler still answers 400 "base_rev is required" for every other edit)
                properties={
                    "base_rev": apigw.JsonSchema(type=apigw.JsonSchemaType.INTEGER, minimum=1),
                    "mode": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, enum=["preview", "final"]),
                    "ops": apigw.JsonSchema(type=apigw.JsonSchemaType.ARRAY, max_items=40, items=apigw.JsonSchema(type=apigw.JsonSchemaType.OBJECT)),
                    "quote": apigw.JsonSchema(type=apigw.JsonSchemaType.BOOLEAN),   # R264: a dry run: the price and the limits of a Publish of these ops, nothing written (engine/handlers/editor_apply.py)
                    "price_token": apigw.JsonSchema(type=apigw.JsonSchemaType.STRING, max_length=900),   # R264: the signed price that quote gave
                },
            ),
        )
        edits_validator = api.add_request_validator("EditBodyValidator", validate_request_body=True, validate_request_parameters=False)
        edits_res.add_method(
            "POST", lambda_integration(v2.editor_apply_fn),
            request_validator=edits_validator, request_models={"application/json": edits_model}, **cognito_auth,
        )
