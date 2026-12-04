"""Long-video summarization in a stack of its own (R189 slice 3, docs/LONG_VIDEO_STACK_PLAN.md):

    backend/layers/build_layer.sh lv_deps
    cdk deploy videomk-<stage>-lv -c stage=<stage> -c longVideo=1 [-c lvMainValues='{...}'] [-c lvCreditsOff=1]

Why its own stack: the main stack is at 491 of 500 resources. Nothing here is a cross-stack reference: the main stack's names (flags table, plans parameter, customer pool, the launcher function) are read from the DEPLOYED launcher's
settings at synth time (like the video-upload and admin stacks; `-c lvMainValues` gives them as JSON on a machine without credentials). The main stack gains 0 resources and this stack can be deleted alone.
The customer (B2B) API of the design is NOT here: it stays a skeleton behind a flag (`-c lvCustomerApi=1`, off, creates nothing in this slice).

What it creates:
  * one private work bucket, S3-managed encryption, SSL only; lifecycle: originals (orig/) 7 days, work files (work/) 7 days, results (res/) 30 days, Transcribe scratch (lv-scratch/) and per-segment files (render/) 1 day, incomplete multipart 1 day;
  * the jobs table `lv-jobs` (HASH job_id, TTL, on demand);
  * the layer `lv_deps` (static ffmpeg, numpy, Pillow) and 12 functions: api, probe, scenes (chunk), stt_start, stt_parse, light (merge / reduce / result / fail), timeline, select, safety, render_segment, render_join, settle (also the hourly sweeper);
  * the Standard state machine: Map over videos (max 4) -> per video: probe -> Map over chunks (max 10: scene pass IN PARALLEL with speech to text start + poll + parse) -> merge -> Map over windows -> reduce -> select ->
    [if a cut is asked] Map over segments (max 10) -> join -> result; a failure inside a video is caught per video (the others go on); settle at the end (refunds, state, cost metric); an EventBridge rule runs settle when an execution fails, times out or is aborted;
  * the consumer HTTP API (POST /long-videos/quote, /long-videos/upload-slot (+ /parts, /complete: multipart for files over 5 GB), /long-videos, GET /long-videos (R222: the person's list), GET /long-videos/{id}, POST /long-videos/{id}/cancel, /{id}/resume) behind the customer pool's token;
  * slice 4: the Safety function (the create flow's own check on the request text and the chosen words, before the render), the hourly orphan sweeper (an EventBridge schedule into the settle function), the settle dead-letter queue and its alarm;
  * alarms (Lambda errors, throttles, executions failed or timed out, API 5xx, the daily USD ceiling on the cost metric) and a dashboard. Metrics: namespace VideoMK/LongVideo (JobCostUSD, SourceMinutes, CreditsReserved, Jobs by Stage/Outcome),
    written by the settle step as embedded metrics.
Least privilege is asserted from the synthesized template (tests/test_lv_stack_cdk.py).
"""
import os
import shutil
from typing import Any, Dict, List, Optional

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Size, Stack
from aws_cdk import aws_apigatewayv2 as apigw2
from aws_cdk import aws_apigatewayv2_authorizers as authorizers
from aws_cdk import aws_apigatewayv2_integrations as integrations
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_dynamodb as ddb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as _lambda
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_sqs as sqs
from aws_cdk import aws_stepfunctions as sfn
from aws_cdk import aws_stepfunctions_tasks as tasks
from constructs import Construct

import alarm_actions
import stage_names

HERE = os.path.dirname(os.path.abspath(__file__))
LAUNCHER_FUNCTION = "VideoGenerationSFLauncher"
MAIN_KEYS = ("flags_table", "customer_pool_id", "client_ids")
ORIGINAL_DAYS, WORK_DAYS, RESULT_DAYS = 7, 7, 30
CHUNK_CONCURRENCY, WINDOW_CONCURRENCY, SEGMENT_CONCURRENCY, VIDEO_CONCURRENCY = 13, 4, 10, 4   # R213: chunks 10 -> 13 (a 123.6-minute video is 13 chunks, one wave); lv/eta.py has the same number
SCENES_RESERVED = 30          # R213: 13 chunks of one 2-hour video at once, so two such jobs side by side need 26 (it was 20 for 2 x 10); the retry of a throttled call lasts only about 75 s
TIMELINE_MEMORY_MB = 3008     # R213: peak memory measured 236 MB (10 runs, QA), but the frame grab is CPU-bound ffmpeg and Lambda CPU follows memory: 3008 MB (1.7 vCPU) costs +8 s per window against 6144, 2048 +21 s, 1536 +34 s (docs/LONG_VIDEO_SLICE6_CUTS_CONCURRENCY_2026-11-29.md)
STT_POLL_SECONDS = 20
BEDROCK_PROFILE_NOTE = "global inference profile of the timeline and selection model"


def bucket_name(stage: str, account: str) -> str:
    return f"videomk-{stage}-lv-{account}"


def main_stack_values(session: Any, stage: Optional[str] = None) -> Dict[str, Any]:
    """The main stack's names this stack needs, from the deployed launcher's settings (and the customer pool's app clients, for the token audience)."""
    env = session.client("lambda").get_function_configuration(FunctionName=stage_names.launcher(stage))["Environment"]["Variables"]
    pool = env["USER_POOL_ID"]
    idp = session.client("cognito-idp")
    clients = [c["ClientId"] for c in idp.list_user_pool_clients(UserPoolId=pool, MaxResults=20)["UserPoolClients"]]
    return {"flags_table": env["FLAGS_TABLE"], "customer_pool_id": pool, "client_ids": clients, "safety_table": env.get("SAFETY_TABLE", ""), "media_bucket": env.get("MEDIA_BUCKET", ""),
            **({"guardrail_id": env["GUARDRAIL_ID"], "guardrail_version": env["GUARDRAIL_VERSION"], "plans_param": env.get("PLANS_CONFIG_PARAM", "")} if env.get("GUARDRAIL_ID") and env.get("GUARDRAIL_VERSION") else {})}   # R523


def media_bucket_name(stage: str, account: str) -> str:
    """The My media bucket of the main stack (backend/media_library.py names it the same way). R237: the long-video functions READ the person's library videos in place, so they need its name, not a reference to the main stack."""
    return f"videomk-{stage}-media-{account}"


def bundle(out_dir: Optional[str] = None) -> str:
    """The code folder: the handler modules, the `lv` library, the shared `common` package (ffmpeg locator, i18n, failure kinds, wallet-free) and the model client. Rebuilt every time, so it always matches the working tree."""
    out = out_dir or os.path.join(HERE, "build", "lv")
    shutil.rmtree(out, ignore_errors=True)
    ign = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(os.path.join(HERE, "lambdas", "common"), os.path.join(out, "common"), ignore=ign)
    shutil.copytree(os.path.join(HERE, "lambdas", "lv"), os.path.join(out, "lv"), ignore=ign)
    for name in ("lv_handlers.py", "lv_api.py"):
        shutil.copyfile(os.path.join(HERE, "lambdas", name), os.path.join(out, name))
    os.makedirs(os.path.join(out, "engine"), exist_ok=True)
    shutil.copyfile(os.path.join(HERE, "lambdas", "engine", "llm.py"), os.path.join(out, "engine", "llm.py"))
    with open(os.path.join(out, "engine", "__init__.py"), "w") as f:
        f.write('"""The model client of the engine (llm.py), bundled for the long-video functions."""\n')
    return out


class LongVideoStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, stage: str, main: Dict[str, Any], web_origins: List[str], is_prod: bool = False, credits_off: bool = False, daily_usd_ceiling: float = 25.0,
                 plan_model_id: str = "", bundle_dir: Optional[str] = None, customer_api: bool = False, jobs_per_day: Optional[int] = None, sweep_hours: float = 4.0, **kw: Any) -> None:
        super().__init__(scope, cid, description=f"VideoMK long-video summarization ({stage}): work bucket, jobs table, state machine, consumer API. Owns no customer account data.", **kw)
        alarm_actions.attach(self, stage)   # R403: guard-topic action on this stack's alarms (prod only; no resource)
        missing = [k for k in MAIN_KEYS if not main.get(k)]
        if missing:
            raise ValueError(f"long video needs these names of the main stack: {', '.join(missing)}")
        if customer_api:
            raise NotImplementedError("the customer (B2B) API is slice 5: a skeleton behind this flag, off, creates nothing yet")
        if credits_off and is_prod:
            raise ValueError("lvCreditsOff is for QA only: production always charges and refunds through the launcher")
        layer_dir = os.path.join(HERE, "layers", "lv_deps")
        if not os.path.isdir(os.path.join(layer_dir, "python")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
            raise ValueError("Long-video layer not built. Run `backend/layers/build_layer.sh lv_deps` first (or set CDK_SKIP_LAYER_CHECK=1 for a synth-only check).")
        name = f"videomk-{stage}-lv"
        arn = lambda service, rest: f"arn:aws:{service}:{self.region}:{self.account}:{rest}"   # noqa: E731
        destroy = RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY

        self.bucket = bucket = s3.Bucket(
            self, "Work", bucket_name=bucket_name(stage, self.account), block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True,
            removal_policy=destroy, auto_delete_objects=not is_prod,
            lifecycle_rules=[s3.LifecycleRule(id="abort-partial-uploads", abort_incomplete_multipart_upload_after=Duration.days(1)),
                             s3.LifecycleRule(id="originals-7-days", prefix="orig/", expiration=Duration.days(ORIGINAL_DAYS)),
                             s3.LifecycleRule(id="work-7-days", prefix="work/", expiration=Duration.days(WORK_DAYS)),
                             s3.LifecycleRule(id="results-30-days", prefix="res/", expiration=Duration.days(RESULT_DAYS)),
                             s3.LifecycleRule(id="scratch-1-day", prefix="lv-scratch/", expiration=Duration.days(1)),
                             s3.LifecycleRule(id="segments-1-day", prefix="render/", expiration=Duration.days(1))],
            cors=[s3.CorsRule(allowed_methods=[s3.HttpMethods.POST], allowed_origins=web_origins, allowed_headers=["*"], max_age=3600),
                  s3.CorsRule(allowed_methods=[s3.HttpMethods.PUT], allowed_origins=web_origins, allowed_headers=["*"], exposed_headers=["ETag"], max_age=3600),   # the parts of a multipart upload (the page needs each part's ETag)
                  s3.CorsRule(allowed_methods=[s3.HttpMethods.GET, s3.HttpMethods.HEAD], allowed_origins=web_origins, allowed_headers=["*"], max_age=3600)])
        self.jobs = jobs = ddb.Table(self, "Jobs", table_name=f"{name}-jobs", partition_key=ddb.Attribute(name="job_id", type=ddb.AttributeType.STRING), billing_mode=ddb.BillingMode.PAY_PER_REQUEST,
                                     time_to_live_attribute="ttl", removal_policy=destroy)
        # R222: "my long videos" list: a person's jobs newest first (GET /long-videos). Counter (DAY#), upload (UP#) rows carry no user_id, so they stay out of the index. Projection ALL: the rows are small and the list shows the same fields as the status route
        jobs.add_global_secondary_index(index_name="by_user", partition_key=ddb.Attribute(name="user_id", type=ddb.AttributeType.STRING), sort_key=ddb.Attribute(name="created_at", type=ddb.AttributeType.STRING),
                                        projection_type=ddb.ProjectionType.ALL)

        # the dead-letter queue of the settle path: a settle (refunds, final state) that fails after its retries (EventBridge status change, hourly sweep) lands here and the alarm fires: a person looks at the job
        self.settle_dlq = settle_dlq = sqs.Queue(self, "SettleDlq", queue_name=f"{name}-settle-dlq", retention_period=Duration.days(14), enforce_ssl=True, encryption=sqs.QueueEncryption.SQS_MANAGED, removal_policy=RemovalPolicy.DESTROY)

        layer = _lambda.LayerVersion(self, "LvDepsLayer", code=_lambda.Code.from_asset(layer_dir), compatible_runtimes=[_lambda.Runtime.PYTHON_3_12], compatible_architectures=[_lambda.Architecture.X86_64],
                                     description="Long video: static ffmpeg, numpy, Pillow")
        code = _lambda.Code.from_asset(bundle(bundle_dir))
        library_bucket = main.get("media_bucket") or media_bucket_name(stage, self.account)   # R237: a My media video as the footage is read in place (no copy): read-only, `v/` originals only
        env = {"LV_BUCKET": bucket.bucket_name, "LV_LIBRARY_BUCKET": library_bucket, "LV_JOBS_TABLE": jobs.table_name, "LV_STAGE": stage, **stage_names.metric_env(stage), "LV_THREADS": "3", "LAUNCHER_FUNCTION": stage_names.launcher(stage), "LV_CREDITS": "off" if credits_off else "launcher",
               "FLAGS_TABLE": main["flags_table"], "ALLOW_UNLIMITED_ACCOUNTS": "0" if is_prod else "1", **({"PLAN_MODEL_ID": plan_model_id} if plan_model_id else {}),
               "VIDEO_RECOVERY": "1", "MAX_VIDEO_RESUMES": "2", **({"LV_JOBS_PER_DAY": str(int(jobs_per_day))} if jobs_per_day else {}), "LV_SWEEP_HOURS": str(sweep_hours), **({"SAFETY_TABLE": main["safety_table"]} if main.get("safety_table") else {})}

        def fn(fid: str, handler: str, *, memory: int = 1024, timeout: int = 60, storage: int = 512, reserved: Optional[int] = None, lyr: bool = True, desc: str = "") -> _lambda.Function:
            return _lambda.Function(
                self, f"{fid}Fn", function_name=f"{name}-{fid.lower()}", runtime=_lambda.Runtime.PYTHON_3_12, architecture=_lambda.Architecture.X86_64, handler=handler, code=code, layers=[layer] if lyr else [],
                memory_size=memory, ephemeral_storage_size=Size.mebibytes(storage), timeout=Duration.seconds(timeout), environment=env,
                **({"retry_attempts": 2, "dead_letter_queue": settle_dlq} if fid == "Settle" else {}), **({"reserved_concurrent_executions": reserved} if reserved else {}),
                log_group=logs.LogGroup(self, f"{fid}Logs", log_group_name=f"/aws/lambda/{name}-{fid.lower()}", retention=logs.RetentionDays.ONE_MONTH, removal_policy=RemovalPolicy.DESTROY), description=desc[:250])

        # sizes: the heavy functions are the ones the plan measured (6 GB = about 3.4 vCPU, 3 ffmpeg threads); a chunk or a segment is bounded work, the Lambda maximum is 900 s
        self.api_fn = fn("Api", "lv_api.handler", memory=1024, timeout=60, desc="Long video API: upload slot, quote, start, status")
        self.probe_fn = fn("Probe", "lv_handlers.probe", memory=1024, timeout=120, desc="Long video: facts of the original and the chunk plan")
        self.scenes_fn = fn("Scenes", "lv_handlers.scenes", memory=6144, timeout=900, storage=1024, reserved=SCENES_RESERVED, desc="Long video: scene pass of one 10-minute chunk (keyframe-first)")
        self.stt_start_fn = fn("SttStart", "lv_handlers.stt_start", memory=3008, timeout=300, storage=2048, desc="Long video: audio of one chunk and its Transcribe job")
        self.stt_parse_fn = fn("SttParse", "lv_handlers.stt_parse", memory=1024, timeout=120, desc="Long video: Transcribe output of one chunk to segments")
        self.light_fn = fn("Light", "lv_handlers.light", memory=1024, timeout=120, desc="Long video: merge, reduce, result writer, per-video failure")
        self.timeline_fn = fn("Timeline", "lv_handlers.timeline", memory=TIMELINE_MEMORY_MB, timeout=900, storage=1024, desc="Long video: frames, mosaics and ONE timeline model call for a window")
        self.select_fn = fn("Select", "lv_handlers.select", memory=1024, timeout=300, desc="Long video: ONE selection model call, validators, cut list")
        self.render_segment_fn = fn("RenderSegment", "lv_handlers.render_segment", memory=6144, timeout=900, storage=2048, reserved=20, desc="Long video: one cut segment")
        self.render_join_fn = fn("RenderJoin", "lv_handlers.render_join", memory=3008, timeout=900, storage=6144, desc="Long video: join the segments, audio pass, upload")
        self.settle_fn = fn("Settle", "lv_handlers.settle", memory=512, timeout=120, desc="Long video: refunds, final state, cost metric; the hourly sweeper of orphan reservations")
        self.safety_fn = fn("Safety", "lv_handlers.safety", memory=1024, timeout=120, desc="Long video: the safety check of the request text and of the words of the chosen parts (the create flow's own check)")

        # ---- least privilege (tests/test_lv_stack_cdk.py reads this from the synthesized template)
        def allow(f: _lambda.Function, actions: List[str], resources: List[str]) -> None:
            f.add_to_role_policy(iam.PolicyStatement(actions=actions, resources=resources))

        orig, work, res, scratch, seg = (bucket.arn_for_objects(p) for p in ("orig/*", "work/*", "res/*", "lv-scratch/*", "render/*"))
        row_write = ["dynamodb:UpdateItem", "dynamodb:GetItem"]
        for f in (self.probe_fn, self.scenes_fn, self.stt_start_fn, self.stt_parse_fn, self.light_fn, self.timeline_fn, self.select_fn, self.render_segment_fn, self.render_join_fn, self.safety_fn):
            allow(f, row_write, [jobs.table_arn])
        bedrock = ["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:::foundation-model/*", arn("bedrock", "inference-profile/*")]
        for f in (self.probe_fn, self.scenes_fn, self.stt_start_fn, self.timeline_fn, self.render_segment_fn, self.render_join_fn):
            allow(f, ["s3:GetObject"], [orig])                        # the original, by ranged reads through a signed link made with this role
        # R237: My media videos as footage, READ IN PLACE (a signed link made with the role, ranged reads; nothing is copied, so a 10 GB video costs no second copy). Only the six functions that read the source, only GetObject (no list,
        # no write, no delete), only the video originals of the media bucket (`v/<user>/<id>/original.<ext>` of a raw video, `v/<user>/<id>.mp4` of a legacy kept clip; never a poster, a thumbnail or a photo). IAM cannot say "this
        # person's prefix": the code does (lv/library_source.key_ok in every stage). The API function gets NO media rights: the main stack's launcher looks the item up (ownership, kind, state, duration) for it.
        library_originals = [f"arn:aws:s3:::{library_bucket}/v/*/original.*", f"arn:aws:s3:::{library_bucket}/v/*.mp4"]
        for f in (self.probe_fn, self.scenes_fn, self.stt_start_fn, self.timeline_fn, self.render_segment_fn, self.render_join_fn):
            allow(f, ["s3:GetObject"], library_originals)
        for f in (self.probe_fn, self.scenes_fn, self.stt_start_fn, self.stt_parse_fn, self.light_fn, self.timeline_fn, self.select_fn, self.render_segment_fn, self.render_join_fn):
            allow(f, ["s3:GetObject", "s3:PutObject"], [work])        # chunk results, transcript, timeline, selection, cut list
        allow(self.stt_start_fn, ["s3:PutObject", "s3:GetObject"], [scratch])   # the audio of the chunk (and what Transcribe reads, with this role's rights)
        allow(self.stt_start_fn, ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob", "transcribe:DeleteTranscriptionJob"], ["*"])   # Transcribe jobs have no useful ARN condition: the adapter only names jobs `lv-<chunk key>`
        allow(self.stt_start_fn, ["transcribe:GetVocabulary"], [f"arn:aws:transcribe:{self.region}:{self.account}:vocabulary/vmk-*"])   # R370: the static vocabulary of a fixed language is looked up by name (vmk-<language>-<hash>) and used only when READY; resource-scoped, read only
        allow(self.stt_parse_fn, ["s3:GetObject", "s3:DeleteObject"], [scratch])
        allow(self.stt_parse_fn, ["transcribe:GetTranscriptionJob", "transcribe:DeleteTranscriptionJob"], ["*"])
        allow(self.timeline_fn, ["bedrock:InvokeModel"], bedrock)
        # the safety check is the create flow's own (common/intake.py): the small model through its profile (Anthropic models only, as in the main stack), the job row for the cap, the job's work prefix for the stored verdicts,
        # the main stack's stop table (a real verdict is recorded against the account) and the flags table, READ only
        allow(self.safety_fn, ["bedrock:InvokeModel"], bedrock)
        allow(self.safety_fn, ["s3:GetObject", "s3:PutObject"], [work])
        allow(self.safety_fn, ["dynamodb:GetItem"], [arn("dynamodb", "table/" + main["flags_table"])])
        if main.get("safety_table"):
            allow(self.safety_fn, ["dynamodb:PutItem", "dynamodb:Query"], [arn("dynamodb", "table/" + main["safety_table"])])
        if main.get("guardrail_id") and main.get("guardrail_version"):   # R523 (docs/GUARDRAILS_DESIGN.md): the request text and the chosen words are read by the main stack's guardrail; knobs from the plans parameter
            from guardrail import grant_imported
            grant_imported([self.safety_fn], account=self.account, region=self.region, guardrail_id=main["guardrail_id"], version=main["guardrail_version"])
            if main.get("plans_param"):
                self.safety_fn.add_environment("PLANS_CONFIG_PARAM", main["plans_param"])
                allow(self.safety_fn, ["ssm:GetParameter"], [arn("ssm", "parameter" + main["plans_param"])])
        allow(self.select_fn, ["bedrock:InvokeModel"], bedrock)
        allow(self.render_segment_fn, ["s3:PutObject", "s3:GetObject"], [seg])
        allow(self.render_join_fn, ["s3:GetObject", "s3:DeleteObject"], [seg])
        allow(self.render_join_fn, ["s3:PutObject"], [res])
        allow(self.light_fn, ["s3:PutObject", "s3:GetObject"], [res])
        allow(self.timeline_fn, ["s3:PutObject"], [work])
        # S3 answers 403 (not 404) for a key that is not there unless the caller may list the bucket: every function that reads or heads a key that may be missing gets ListBucket, for its own prefixes only
        # (the condition keys are the ones the main stack already uses for the same reason: backend_stack.py, "a missing one must answer 404, not 403")
        for f, prefixes in ((self.api_fn, ["orig/*", "res/*"]), (self.probe_fn, ["orig/*", "work/*"]), (self.scenes_fn, ["work/*"]), (self.stt_start_fn, ["work/*", "lv-scratch/*"]), (self.stt_parse_fn, ["work/*", "lv-scratch/*"]),
                            (self.safety_fn, ["work/*"]), (self.light_fn, ["work/*", "res/*"]), (self.timeline_fn, ["work/*"]), (self.select_fn, ["work/*"]), (self.render_segment_fn, ["work/*", "render/*"]), (self.render_join_fn, ["work/*", "render/*"])):
            f.add_to_role_policy(iam.PolicyStatement(actions=["s3:ListBucket"], resources=[bucket.bucket_arn], conditions={"StringLike": {"s3:prefix": prefixes}}))
        launcher_arn = arn("lambda", f"function:{stage_names.launcher(stage)}")
        if not credits_off:
            allow(self.settle_fn, ["lambda:InvokeFunction"], [launcher_arn])         # THE one main-stack function the lv stack may call (credits)
            allow(self.api_fn, ["lambda:InvokeFunction"], [launcher_arn])
        allow(self.settle_fn, ["dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:Scan"], [jobs.table_arn])   # Scan: the sweeper looks for jobs nobody will settle (a small table: jobs expire after 90 days)
        allow(self.api_fn, ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem"], [jobs.table_arn])
        allow(self.api_fn, ["dynamodb:Query"], [f"{jobs.table_arn}/index/by_user"])   # R222: the list of the person's own jobs (the user index only)
        allow(self.api_fn, ["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"], [orig])   # the upload slot (presigned POST, multipart create/parts/complete), the facts of an upload, the signed read of an original, "delete my originals" on cancel
        allow(self.api_fn, ["s3:GetObject"], [res])                                   # the signed links of the result
        allow(self.api_fn, ["dynamodb:GetItem"], [arn("dynamodb", "table/" + main["flags_table"])])   # the kill switch `stop_long_video` (item ops:switches), read only; also `safety:<sub>` (staff hold / cleared_at) for the account pause (slice 4b)
        if main.get("safety_table"):   # slice 4b: the account pause of the normal create flow (3 stops in 24 h) is READ when a long video starts or resumes; the API never writes a stop
            allow(self.api_fn, ["dynamodb:Query"], [arn("dynamodb", "table/" + main["safety_table"])])

        # ---- the state machine
        def inv(sid: str, f: _lambda.Function, payload: Any = None, result_path: Optional[str] = None, op: Optional[str] = None) -> tasks.LambdaInvoke:
            body = sfn.TaskInput.from_object({"op": op, "event": sfn.JsonPath.entire_payload}) if op else payload   # no payload: the state's own input is what the function gets
            t = tasks.LambdaInvoke(self, sid, lambda_function=f, **({"payload": body} if body is not None else {}), payload_response_only=True, result_path=result_path if result_path else sfn.JsonPath.DISCARD, retry_on_service_exceptions=False)
            t.add_retry(errors=["Lambda.TooManyRequestsException", "Lambda.ServiceException", "Lambda.AWSLambdaException", "Lambda.SdkClientException"], interval=Duration.seconds(5), max_attempts=4, backoff_rate=2.0)
            return t

        J = sfn.JsonPath
        ctx_fields = ("job_id", "user_id", "locale", "prompt", "target_s", "language", "app_language", "mixed_languages", "render", "cap_usd", "credit_mode", "video_id", "key", "credits")

        def item_of(extra: Dict[str, Any]) -> Dict[str, Any]:
            """The video's context copied into every item of an inner Map, plus the item itself."""
            return {**{k: J.string_at(f"$.{k}") for k in ctx_fields}, **extra}

        # speech to text of one chunk: start (audio + job), poll by the SDK integration (no compute while waiting), parse
        stt_start = inv("SttStart", self.stt_start_fn, result_path="$.stt")
        stt_parse = inv("SttParse", self.stt_parse_fn)
        wait = sfn.Wait(self, "SttWait", time=sfn.WaitTime.duration(Duration.seconds(STT_POLL_SECONDS)))
        poll = tasks.CallAwsService(self, "SttPoll", service="transcribe", action="getTranscriptionJob", parameters={"TranscriptionJobName": J.string_at("$.stt.job_name")}, iam_resources=["*"], result_path="$.poll")
        poll.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(10), max_attempts=3, backoff_rate=2.0)
        status = sfn.Choice(self, "SttStatus").when(sfn.Condition.string_equals("$.poll.TranscriptionJob.TranscriptionJobStatus", "IN_PROGRESS"), wait).when(
            sfn.Condition.string_equals("$.poll.TranscriptionJob.TranscriptionJobStatus", "QUEUED"), wait).otherwise(stt_parse)
        wait.next(poll)
        poll.next(status)
        stt_done = sfn.Choice(self, "SttDone").when(sfn.Condition.boolean_equals("$.stt.done", True), sfn.Pass(self, "SttCached")).otherwise(wait)
        stt_start.next(stt_done)
        has_audio = sfn.Choice(self, "HasAudio").when(sfn.Condition.boolean_equals("$.has_audio", True), stt_start).otherwise(sfn.Pass(self, "NoAudio"))
        chunk_work = sfn.Parallel(self, "ChunkWork", result_path=J.DISCARD)
        chunk_work.branch(inv("Scenes", self.scenes_fn))
        chunk_work.branch(has_audio)
        chunks = sfn.Map(self, "Chunks", items_path="$.probe.chunks", max_concurrency=CHUNK_CONCURRENCY, result_path=J.DISCARD,
                         item_selector=item_of({"chunk": J.object_at("$$.Map.Item.Value"), "fingerprint": J.string_at("$.probe.fingerprint"), "method": J.string_at("$.probe.method"), "has_audio": J.string_at("$.probe.has_audio")}))
        chunks.item_processor(chunk_work)
        windows = sfn.Map(self, "Windows", items_path="$.probe.windows", max_concurrency=WINDOW_CONCURRENCY, result_path=J.DISCARD, item_selector=item_of({"window": J.object_at("$$.Map.Item.Value")}))
        windows.item_processor(inv("Timeline", self.timeline_fn))
        render_map = sfn.Map(self, "RenderSegments", items_path="$.select.render_items", max_concurrency=SEGMENT_CONCURRENCY, result_path=J.DISCARD,
                             item_selector=item_of({"item": J.object_at("$$.Map.Item.Value"), "fps": J.string_at("$.select.fps")}))
        render_map.item_processor(inv("RenderSegment", self.render_segment_fn))
        render_join = inv("RenderJoin", self.render_join_fn, result_path="$.rendered")
        write_result = inv("WriteResult", self.light_fn, result_path="$.result", op="write_result")
        safety_prompt = inv("SafetyPrompt", self.safety_fn, op="prompt")
        safety_words = inv("SafetyTranscript", self.safety_fn, op="transcript")
        render_choice = sfn.Choice(self, "CutAsked").when(sfn.Condition.boolean_equals("$.render", True), render_map.next(render_join).next(write_result)).otherwise(write_result)
        chain = (safety_prompt.next(inv("Probe", self.probe_fn, result_path="$.probe")).next(chunks).next(inv("Merge", self.light_fn, result_path="$.merge", op="merge")).next(windows).next(inv("Reduce", self.light_fn, op="reduce_timeline"))
                 .next(inv("Select", self.select_fn, result_path="$.select")).next(safety_words).next(render_choice))
        video = sfn.Parallel(self, "Video", result_path=J.DISCARD)
        video.branch(chain)
        video.add_catch(inv("FailVideo", self.light_fn, result_path=J.DISCARD, op="fail_video"), errors=["States.ALL"], result_path="$.error")
        videos = sfn.Map(self, "Videos", items_path="$.videos", max_concurrency=VIDEO_CONCURRENCY, result_path=J.DISCARD,
                         item_selector={**{k: J.string_at(f"$.{k}") for k in ("job_id", "user_id", "locale", "prompt", "target_s", "language", "app_language", "mixed_languages", "render", "cap_usd", "credit_mode")},
                                        "video_id": J.string_at("$$.Map.Item.Value.video_id"), "key": J.string_at("$$.Map.Item.Value.key"), "credits": J.string_at("$$.Map.Item.Value.credits")})
        videos.item_processor(video)
        settle = inv("Settle", self.settle_fn, result_path=J.DISCARD)
        videos.add_catch(settle, errors=["States.ALL"], result_path="$.error")
        definition = videos.next(settle).next(sfn.Succeed(self, "Done"))
        sm_logs = logs.LogGroup(self, "MachineLogs", log_group_name=f"/aws/vendedlogs/states/{name}", retention=logs.RetentionDays.ONE_MONTH, removal_policy=RemovalPolicy.DESTROY)
        self.machine = sfn.StateMachine(self, "Machine", state_machine_name=name, definition_body=sfn.DefinitionBody.from_chainable(definition), timeout=Duration.hours(3),
                                        logs=sfn.LogOptions(destination=sm_logs, level=sfn.LogLevel.ERROR))
        self.api_fn.add_environment("STATE_MACHINE_ARN", self.machine.state_machine_arn)
        allow(self.api_fn, ["states:StartExecution"], [self.machine.state_machine_arn])
        executions = arn("states", f"execution:{name}:*")   # a resume's execution is named `<job id>-r<n>`
        allow(self.api_fn, ["states:StopExecution"], [executions])                       # cancel
        allow(self.settle_fn, ["states:DescribeExecution"], [executions])                # the sweeper asks whether an execution still runs
        events.Rule(self, "ExecutionEndedBadly", event_pattern=events.EventPattern(source=["aws.states"], detail_type=["Step Functions Execution Status Change"],
                                                                                   detail={"status": ["FAILED", "TIMED_OUT", "ABORTED"], "stateMachineArn": [self.machine.state_machine_arn]}),
                    targets=[targets.LambdaFunction(self.settle_fn, retry_attempts=2, dead_letter_queue=settle_dlq)])
        events.Rule(self, "OrphanSweeper", schedule=events.Schedule.rate(Duration.hours(1)), description="Long video: settle the jobs that nobody will (queued or running for more than the sweep hours with no running execution): all credits back, once",
                    targets=[targets.LambdaFunction(self.settle_fn, retry_attempts=2, dead_letter_queue=settle_dlq)])

        # ---- the API: every route behind the customer pool's token, checked by API Gateway before any of our code runs
        jwt = authorizers.HttpJwtAuthorizer("CustomerToken", f"https://cognito-idp.{self.region}.amazonaws.com/{main['customer_pool_id']}", jwt_audience=list(main["client_ids"]), identity_source=["$request.header.Authorization"])
        api = apigw2.HttpApi(self, "Api", api_name=name, default_authorizer=jwt, create_default_stage=True,
                             cors_preflight=apigw2.CorsPreflightOptions(allow_origins=web_origins, allow_methods=[apigw2.CorsHttpMethod.GET, apigw2.CorsHttpMethod.POST, apigw2.CorsHttpMethod.OPTIONS],
                                                                        allow_headers=["Content-Type", "Authorization", "X-Locale", "X-Timezone", "Idempotency-Key"], max_age=Duration.hours(1)))
        integ = integrations.HttpLambdaIntegration("Api", self.api_fn)
        for path, method in (("/long-videos/quote", apigw2.HttpMethod.POST), ("/long-videos/upload-slot", apigw2.HttpMethod.POST), ("/long-videos/upload-slot/parts", apigw2.HttpMethod.POST), ("/long-videos/upload-slot/complete", apigw2.HttpMethod.POST),
                             ("/long-videos", apigw2.HttpMethod.POST), ("/long-videos", apigw2.HttpMethod.GET), ("/long-videos/{id}", apigw2.HttpMethod.GET), ("/long-videos/{id}/cancel", apigw2.HttpMethod.POST), ("/long-videos/{id}/resume", apigw2.HttpMethod.POST)):
            api.add_routes(path=path, methods=[method], integration=integ)
        api.default_stage.node.default_child.default_route_settings = apigw2.CfnStage.RouteSettingsProperty(throttling_burst_limit=20, throttling_rate_limit=10)

        # ---- alarms (no action attached: the owner decides where they go) and one dashboard
        fns = [self.probe_fn, self.scenes_fn, self.stt_start_fn, self.stt_parse_fn, self.light_fn, self.timeline_fn, self.select_fn, self.render_segment_fn, self.render_join_fn, self.settle_fn]   # 10: a math alarm takes at most 10 metrics (the Safety function has the per-video failure path and the DLQ/executions alarms)
        period = Duration.hours(1)

        def total(metric: str) -> cw.MathExpression:
            return cw.MathExpression(expression="SUM(METRICS())", using_metrics={f"m{i}": getattr(f, f"metric_{metric}")(period=period) for i, f in enumerate(fns)}, period=period)

        cw.Alarm(self, "LambdaErrorsAlarm", metric=total("errors"), threshold=5, evaluation_periods=1, comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description="Long-video stage functions failed 5 or more times in an hour (the 10 stage functions together; the API has its own alarm). No action attached.")
        cw.Alarm(self, "LambdaThrottlesAlarm", metric=total("throttles"), threshold=10, evaluation_periods=1, comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description="Long-video functions were throttled 10 or more times in an hour: the account's concurrency is short. No action attached.")
        cw.Alarm(self, "ExecutionsFailedAlarm", metric=cw.MathExpression(expression="f + t + a", using_metrics={"f": self.machine.metric_failed(period=period), "t": self.machine.metric_timed_out(period=period), "a": self.machine.metric_aborted(period=period)}, period=period),
                 threshold=1, evaluation_periods=1, comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description="A long-video job failed, timed out or was aborted as a whole (a failed single video is not this: it is caught and refunded). No action attached.")
        cw.Alarm(self, "SettleDlqAlarm", metric=settle_dlq.metric_approximate_number_of_messages_visible(period=Duration.minutes(5), statistic="Maximum"), threshold=1, evaluation_periods=1, comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD,
                 treat_missing_data=cw.TreatMissingData.NOT_BREACHING, alarm_description="A long-video settle (refunds and final state of a job) failed after its retries and is in the dead-letter queue: look at the job and settle it by hand. No action attached.")
        cost = cw.Metric(namespace="VideoMK/LongVideo", metric_name="JobCostUSD", dimensions_map={"Stage": stage}, statistic="Sum", period=Duration.days(1))
        cw.Alarm(self, "DailyCostAlarm", metric=cost, threshold=daily_usd_ceiling, evaluation_periods=1, comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description=f"Long-video jobs cost USD {daily_usd_ceiling:g} or more today (sum of the jobs' JobCostUSD). Each job also has its own hard cap in code. No action attached.")
        cw.Alarm(self, "Api5xxAlarm", metric=cw.Metric(namespace="AWS/ApiGateway", metric_name="5xx", dimensions_map={"ApiId": api.api_id}, statistic="Sum", period=period), threshold=5, evaluation_periods=1,
                 comparison_operator=cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD, treat_missing_data=cw.TreatMissingData.NOT_BREACHING, alarm_description="The long-video API answered 5 or more server errors in an hour. No action attached.")
        dash = cw.Dashboard(self, "Dashboard", dashboard_name=name)
        dash.add_widgets(cw.GraphWidget(title="Job cost (USD) and source minutes", left=[cost], right=[cw.Metric(namespace="VideoMK/LongVideo", metric_name="SourceMinutes", dimensions_map={"Stage": stage}, statistic="Sum", period=Duration.days(1))]),
                         cw.GraphWidget(title="Executions", left=[self.machine.metric_started(period=period), self.machine.metric_succeeded(period=period), self.machine.metric_failed(period=period)]))

        CfnOutput(self, "LvApiUrl", value=api.api_endpoint)
        CfnOutput(self, "LvBucket", value=bucket.bucket_name)
        CfnOutput(self, "LvJobsTable", value=jobs.table_name)
        CfnOutput(self, "LvStateMachine", value=self.machine.state_machine_arn)
        CfnOutput(self, "LvApiFunction", value=self.api_fn.function_name)
        CfnOutput(self, "LvSettleDlq", value=settle_dlq.queue_url)
