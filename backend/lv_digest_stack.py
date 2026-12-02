"""The video DIGEST service (R247, docs/VIDEO_DIGEST_CONTRACT_2026-11-30.md): UNDERSTAND a source video of any length as a few hundred tokens of text, for the producer (the main stack's planner) to read. Internal only, no render, no customer
credits, no HTTP route:

    backend/layers/build_layer.sh lv_deps
    cdk deploy videomk-<stage>-lvd -c stage=<stage> -c lvDigest=1 [-c lvdCallers='["VideoGenerationSFLauncher"]'] [-c lvdMainValues='{...}']

Why a SIBLING stack and not more functions in `videomk-<stage>-lv`: the lv stack's tests pin its exact inventory (12 functions, 5 lifecycle rules, which functions may call the model or the launcher), the digest has its own bucket (a 30-day
rule under `dg/<user>/`, so account deletion has ONE prefix to remove), its own jobs table (the digest rows, counters and the daily money ceiling) and its own alarms; and it can be deployed, rolled back and deleted without touching the
customer long-video API. The CODE is the lv code: the probe, the scene pass and the speech-to-text stages are `lv_handlers` unchanged (two switches in the event: `digest`, `speech_gate`), the new stages are `lv_digest_handlers`.
Nothing here is a cross-stack reference: the names of the main stack (flags table, launcher, safety table, media bucket) are read from the DEPLOYED launcher's settings at synth time, like the lv stack does; the lv upload bucket's name
is derived (`lv_stack.bucket_name`).

What it creates:
  * ONE private bucket (S3-managed encryption, SSL only): `dg/<user>/<digest>/` = the digest (`digest.json`), its posters (`poster/`) and the run's work files (`c/`, `w/`, deleted when the digest is ready); lifecycle: `dg/` 30 days (the cache
    window), Transcribe scratch (`lv-scratch/`) 1 day, incomplete multipart 1 day;
  * the table `<name>-jobs` (HASH job_id, TTL): one row per digest (a job row of lv/jobs.py + the cache fields), the global concurrency counter, the daily money counters;
  * an SQS queue (+ dead-letter queue and alarm) that holds the digests waiting for a free slot, and the STARTER function that starts one execution per message while fewer than DIGEST_MAX_ACTIVE digests run (the global concurrency cap);
  * 10 functions (api, starter, probe, screen, scenes, sttstart, sttparse, light, describe, settle), the layer `lv_deps`, the Standard state machine (probe -> screen -> chunks [scenes in parallel with GATED speech to text] -> merge ->
    describe -> finish; a failure is caught and recorded: the slot and the day's reservation are given back), the EventBridge rule for executions that end badly and the hourly sweeper;
  * the API function's RESOURCE POLICY: only the named main-stack roles may invoke it (`lvdCallers`, function names resolved to their roles at synth);
  * alarms (errors, throttles, executions failed, the daily cost on the metric, the dead-letter queue) and a dashboard. Metrics: namespace VideoMK/VideoDigest (DigestCostUSD, Digests, SourceMinutes).
Least privilege is asserted from the synthesized template (tests/test_lv_digest_stack_cdk.py).
"""
import os
import shutil
from typing import Any, Dict, List, Optional

from aws_cdk import CfnOutput, Duration, RemovalPolicy, Size, Stack
from aws_cdk import aws_cloudwatch as cw
from aws_cdk import aws_dynamodb as ddb
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as _lambda
from aws_cdk import aws_lambda_event_sources as sources
from aws_cdk import aws_logs as logs
from aws_cdk import aws_s3 as s3
from aws_cdk import aws_sqs as sqs
from aws_cdk import aws_stepfunctions as sfn
from aws_cdk import aws_stepfunctions_tasks as tasks
from constructs import Construct

import lv_stack
import alarm_actions
import stage_names
from lv_stack import LAUNCHER_FUNCTION, media_bucket_name

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_DAYS = 30
MAX_ACTIVE = 8                # digests running at once (global): see the contract for the arithmetic
CHUNK_CONCURRENCY = 4         # chunks of ONE digest at a time: 8 x 4 = 32 scene passes at most, against SCENES_RESERVED (a 2-hour source: 12 chunks = 3 waves)
SCENES_RESERVED = 32
STARTER_RESERVED = 3
STT_POLL_SECONDS = 20
MAIN_KEYS = ("flags_table",)
DEFAULT_CALLERS = (LAUNCHER_FUNCTION,)


def bucket_name(stage: str, account: str) -> str:
    return f"videomk-{stage}-lvd-{account}"


def main_stack_values(session: Any, caller_functions: Optional[List[str]] = None, stage: Optional[str] = None) -> Dict[str, Any]:
    """The main stack's names this stack needs, from the deployed launcher's settings, and the ROLE ARNS of the functions that may call the digest API (`caller_functions`, default the launcher)."""
    lam = session.client("lambda")
    env = lam.get_function_configuration(FunctionName=stage_names.launcher(stage))["Environment"]["Variables"]
    roles = [lam.get_function_configuration(FunctionName=stage_names.scoped(stage, n))["Role"] for n in (caller_functions or list(DEFAULT_CALLERS))]   # base names; the stage scopes them
    return {"flags_table": env["FLAGS_TABLE"], "safety_table": env.get("SAFETY_TABLE", ""), "media_bucket": env.get("MEDIA_BUCKET", ""), "caller_roles": roles}


def bundle(out_dir: Optional[str] = None) -> str:
    """The code folder: the lv bundle (common, lv, lv_handlers, the model client) plus the two digest modules. Rebuilt every time."""
    out = lv_stack.bundle(out_dir or os.path.join(HERE, "build", "lvd"))
    for name in ("lv_digest_handlers.py", "lv_digest_api.py"):
        shutil.copyfile(os.path.join(HERE, "lambdas", name), os.path.join(out, name))
    return out


class VideoDigestStack(Stack):
    def __init__(self, scope: Construct, cid: str, *, stage: str, main: Dict[str, Any], is_prod: bool = False, caller_roles: Optional[List[str]] = None, daily_usd: float = 5.0, user_daily_usd: float = 3.0,
                 max_active: int = MAX_ACTIVE, cache_days: int = CACHE_DAYS, plan_model_id: str = "", bundle_dir: Optional[str] = None, **kw: Any) -> None:
        super().__init__(scope, cid, description=f"VideoMK video digest ({stage}): understands a source video as a few hundred tokens of text for the planner. Internal, no HTTP, no credits.", **kw)
        alarm_actions.attach(self, stage)   # R403: guard-topic action on this stack's alarms (prod only; no resource)
        missing = [k for k in MAIN_KEYS if not main.get(k)]
        if missing:
            raise ValueError(f"the video digest needs these names of the main stack: {', '.join(missing)}")
        layer_dir = os.path.join(HERE, "layers", "lv_deps")
        if not os.path.isdir(os.path.join(layer_dir, "python")) and not os.environ.get("CDK_SKIP_LAYER_CHECK"):
            raise ValueError("Long-video layer not built. Run `backend/layers/build_layer.sh lv_deps` first (or set CDK_SKIP_LAYER_CHECK=1 for a synth-only check).")
        callers = list(caller_roles if caller_roles is not None else main.get("caller_roles") or [])
        name = f"videomk-{stage}-lvd"
        arn = lambda service, rest: f"arn:aws:{service}:{self.region}:{self.account}:{rest}"   # noqa: E731
        destroy = RemovalPolicy.RETAIN if is_prod else RemovalPolicy.DESTROY

        self.bucket = bucket = s3.Bucket(
            self, "Digests", bucket_name=bucket_name(stage, self.account), block_public_access=s3.BlockPublicAccess.BLOCK_ALL, encryption=s3.BucketEncryption.S3_MANAGED, enforce_ssl=True, removal_policy=destroy,
            auto_delete_objects=not is_prod,
            lifecycle_rules=[s3.LifecycleRule(id="abort-partial-uploads", abort_incomplete_multipart_upload_after=Duration.days(1)),
                             s3.LifecycleRule(id="digests-cache-window", prefix="dg/", expiration=Duration.days(cache_days)),
                             s3.LifecycleRule(id="scratch-1-day", prefix="lv-scratch/", expiration=Duration.days(1))])
        self.jobs = jobs = ddb.Table(self, "Jobs", table_name=f"{name}-jobs", partition_key=ddb.Attribute(name="job_id", type=ddb.AttributeType.STRING), billing_mode=ddb.BillingMode.PAY_PER_REQUEST,
                                     time_to_live_attribute="ttl", removal_policy=destroy)
        self.dlq = dlq = sqs.Queue(self, "Dlq", queue_name=f"{name}-dlq", retention_period=Duration.days(14), enforce_ssl=True, encryption=sqs.QueueEncryption.SQS_MANAGED, removal_policy=RemovalPolicy.DESTROY)
        self.queue = queue = sqs.Queue(self, "Queue", queue_name=f"{name}-queue", visibility_timeout=Duration.seconds(60), retention_period=Duration.days(2), enforce_ssl=True, encryption=sqs.QueueEncryption.SQS_MANAGED,
                                       removal_policy=RemovalPolicy.DESTROY, dead_letter_queue=sqs.DeadLetterQueue(max_receive_count=500, queue=dlq))
        self.settle_dlq = settle_dlq = sqs.Queue(self, "SettleDlq", queue_name=f"{name}-settle-dlq", retention_period=Duration.days(14), enforce_ssl=True, encryption=sqs.QueueEncryption.SQS_MANAGED, removal_policy=RemovalPolicy.DESTROY)

        layer = _lambda.LayerVersion(self, "LvDepsLayer", code=_lambda.Code.from_asset(layer_dir), compatible_runtimes=[_lambda.Runtime.PYTHON_3_12], compatible_architectures=[_lambda.Architecture.X86_64],
                                     description="Video digest: static ffmpeg, numpy, Pillow")
        code = _lambda.Code.from_asset(bundle(bundle_dir))
        originals_bucket = lv_stack.bucket_name(stage, self.account)
        library_bucket = main.get("media_bucket") or media_bucket_name(stage, self.account)
        env = {"LV_BUCKET": bucket.bucket_name, "LV_ORIGINALS_BUCKET": originals_bucket, "LV_LIBRARY_BUCKET": library_bucket, "LV_JOBS_TABLE": jobs.table_name, "LV_STAGE": stage, **stage_names.metric_env(stage), "LV_THREADS": "3", "LAUNCHER_FUNCTION": stage_names.launcher(stage),
               "LV_CREDITS": "launcher", "FLAGS_TABLE": main["flags_table"], "DIGEST_QUEUE_URL": queue.queue_url, "DIGEST_MAX_ACTIVE": str(int(max_active)), "DIGEST_GLOBAL_DAILY_USD": str(daily_usd), "DIGEST_USER_DAILY_USD": str(user_daily_usd),
               "DIGEST_CACHE_DAYS": str(int(cache_days)), **({"PLAN_MODEL_ID": plan_model_id} if plan_model_id else {}), **({"SAFETY_TABLE": main["safety_table"]} if main.get("safety_table") else {})}

        def fn(fid: str, handler: str, *, memory: int = 1024, timeout: int = 60, storage: int = 512, reserved: Optional[int] = None, desc: str = "") -> _lambda.Function:
            return _lambda.Function(
                self, f"{fid}Fn", function_name=f"{name}-{fid.lower()}", runtime=_lambda.Runtime.PYTHON_3_12, architecture=_lambda.Architecture.X86_64, handler=handler, code=code, layers=[layer], memory_size=memory,
                ephemeral_storage_size=Size.mebibytes(storage), timeout=Duration.seconds(timeout), environment=env, **({"retry_attempts": 2, "dead_letter_queue": settle_dlq} if fid == "Settle" else {}),
                **({"reserved_concurrent_executions": reserved} if reserved else {}), log_group=logs.LogGroup(self, f"{fid}Logs", log_group_name=f"/aws/lambda/{name}-{fid.lower()}", retention=logs.RetentionDays.ONE_MONTH, removal_policy=RemovalPolicy.DESTROY),
                description=desc[:250])

        self.api_fn = fn("Api", "lv_digest_api.handler", memory=1024, timeout=120, desc="Video digest API (internal, direct invoke): start, status, get, estimate, purge")
        self.starter_fn = fn("Starter", "lv_digest_handlers.starter", memory=256, timeout=30, reserved=STARTER_RESERVED, desc="Video digest: starts an execution per queued digest while a concurrency slot is free")
        self.probe_fn = fn("Probe", "lv_digest_handlers.probe", memory=1024, timeout=120, desc="Video digest: facts of the source, chunk plan, limits")
        self.screen_fn = fn("Screen", "lv_digest_handlers.screen", memory=3008, timeout=300, storage=1024, desc="Video digest: frames across the source and the clip path's safety reading")
        self.scenes_fn = fn("Scenes", "lv_handlers.scenes", memory=6144, timeout=900, storage=1024, reserved=SCENES_RESERVED, desc="Video digest: scene pass of one 10-minute chunk (the lv code)")
        self.stt_start_fn = fn("SttStart", "lv_handlers.stt_start", memory=3008, timeout=300, storage=2048, desc="Video digest: audio of one chunk, the speech gate, and its Transcribe job only when there is speech")
        self.stt_parse_fn = fn("SttParse", "lv_handlers.stt_parse", memory=1024, timeout=120, desc="Video digest: Transcribe output of one chunk to segments (the lv code)")
        self.light_fn = fn("Light", "lv_digest_handlers.light", memory=1024, timeout=300, desc="Video digest: merge, finish (gist, text check, the digest document), per-digest failure")
        self.describe_fn = fn("Describe", "lv_digest_handlers.describe", memory=3008, timeout=900, storage=1024, desc="Video digest: candidate moments, frames, contact sheets, the vision calls, posters")
        self.settle_fn = fn("Settle", "lv_digest_handlers.settle", memory=512, timeout=120, desc="Video digest: settles an execution that ended badly; the hourly sweeper (lost queue messages, stuck runs, the slot counter)")

        # ---- least privilege (tests/test_lv_digest_stack_cdk.py reads this from the synthesized template)
        def allow(f: _lambda.Function, actions: List[str], resources: List[str]) -> None:
            f.add_to_role_policy(iam.PolicyStatement(actions=actions, resources=resources))

        dg, scratch = bucket.arn_for_objects("dg/*"), bucket.arn_for_objects("lv-scratch/*")
        stage_fns = [self.probe_fn, self.screen_fn, self.scenes_fn, self.stt_start_fn, self.stt_parse_fn, self.light_fn, self.describe_fn]
        for f in stage_fns:
            allow(f, ["dynamodb:UpdateItem", "dynamodb:GetItem"], [jobs.table_arn])
            allow(f, ["s3:GetObject", "s3:PutObject"], [dg])            # the digest's own files (results, posters, work files) under dg/<user>/<digest>/
            f.add_to_role_policy(iam.PolicyStatement(actions=["s3:ListBucket"], resources=[bucket.bucket_arn], conditions={"StringLike": {"s3:prefix": ["dg/*"] + (["lv-scratch/*"] if f in (self.stt_start_fn, self.stt_parse_fn) else [])}}))
        allow(self.light_fn, ["s3:DeleteObject"], [dg])                 # the run's work files are removed when the digest is ready
        # the sources are read IN PLACE (a signed link made with the role, ranged reads, nothing copied): the person's lv uploads (`orig/`) and their My media videos (`v/`: originals only), read only, only the functions that read them.
        # IAM cannot say "this person's prefix": the code does (lv_handlers.src_bucket checks the key in EVERY stage).
        originals = [f"arn:aws:s3:::{originals_bucket}/orig/*", f"arn:aws:s3:::{library_bucket}/v/*/original.*", f"arn:aws:s3:::{library_bucket}/v/*.mp4"]
        for f in (self.probe_fn, self.screen_fn, self.scenes_fn, self.stt_start_fn, self.describe_fn):
            allow(f, ["s3:GetObject"], originals)
        allow(self.stt_start_fn, ["s3:PutObject", "s3:GetObject"], [scratch])
        allow(self.stt_parse_fn, ["s3:GetObject", "s3:DeleteObject"], [scratch])
        allow(self.stt_start_fn, ["transcribe:StartTranscriptionJob", "transcribe:GetTranscriptionJob", "transcribe:DeleteTranscriptionJob"], ["*"])   # Transcribe jobs have no useful ARN condition: the adapter only names jobs `lv-<chunk key>`
        allow(self.stt_start_fn, ["transcribe:GetVocabulary"], [f"arn:aws:transcribe:{self.region}:{self.account}:vocabulary/vmk-*"])   # R370: the static vocabulary of a fixed language is looked up by name (vmk-<language>-<hash>) and used only when READY; resource-scoped, read only
        allow(self.stt_parse_fn, ["transcribe:GetTranscriptionJob", "transcribe:DeleteTranscriptionJob"], ["*"])
        bedrock = ["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:::foundation-model/*", arn("bedrock", "inference-profile/*")]
        for f in (self.screen_fn, self.describe_fn, self.light_fn):   # the safety reading, the sheets, the gist and the text check
            allow(f, ["bedrock:InvokeModel"], bedrock)
        for f in (self.screen_fn, self.light_fn):   # the create flow's own checks: the flags table READ (switches), a real verdict is recorded in the main stack's safety table
            allow(f, ["dynamodb:GetItem"], [arn("dynamodb", "table/" + main["flags_table"])])
            if main.get("safety_table"):
                allow(f, ["dynamodb:PutItem", "dynamodb:Query"], [arn("dynamodb", "table/" + main["safety_table"])])
        # the API: rows (claim, status, purge), the digests it signs or reads or deletes, the originals it heads (a missing object answers 403 without the list right: both mean "not found"), the library lookup (the
        # launcher, ONE main-stack function: ownership is the main stack's), the queue, the kill switch (flags table, read only)
        allow(self.api_fn, ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:BatchGetItem", "dynamodb:Scan"], [jobs.table_arn])   # Scan: purge by source or by account (a small table: rows expire after 32 days)
        allow(self.api_fn, ["s3:GetObject", "s3:DeleteObject"], [dg])
        self.api_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:ListBucket"], resources=[bucket.bucket_arn], conditions={"StringLike": {"s3:prefix": ["dg/*"]}}))
        allow(self.api_fn, ["s3:GetObject"], [f"arn:aws:s3:::{originals_bucket}/orig/*"])
        allow(self.api_fn, ["lambda:InvokeFunction"], [arn("lambda", f"function:{stage_names.launcher(stage)}")])
        allow(self.api_fn, ["sqs:SendMessage"], [queue.queue_arn])
        allow(self.api_fn, ["dynamodb:GetItem"], [arn("dynamodb", "table/" + main["flags_table"])])
        allow(self.starter_fn, ["dynamodb:GetItem", "dynamodb:UpdateItem"], [jobs.table_arn])
        allow(self.settle_fn, ["dynamodb:GetItem", "dynamodb:UpdateItem", "dynamodb:Scan"], [jobs.table_arn])
        allow(self.settle_fn, ["sqs:SendMessage"], [queue.queue_arn])
        self.starter_fn.add_event_source(sources.SqsEventSource(queue, batch_size=10, max_concurrency=2, report_batch_item_failures=True))

        # ---- who may call the API: only the named main-stack roles (a resource policy; nothing else of the account is granted)
        for i, role_arn in enumerate(callers):
            self.api_fn.add_permission(f"Caller{i}", principal=iam.ArnPrincipal(role_arn), action="lambda:InvokeFunction")

        # ---- the state machine, one execution per source
        def inv(sid: str, f: _lambda.Function, result_path: Optional[str] = None, op: Optional[str] = None, throttle_retry: bool = False) -> tasks.LambdaInvoke:
            body = sfn.TaskInput.from_object({"op": op, "event": sfn.JsonPath.entire_payload}) if op else None
            t = tasks.LambdaInvoke(self, sid, lambda_function=f, **({"payload": body} if body is not None else {}), payload_response_only=True, result_path=result_path if result_path else sfn.JsonPath.DISCARD,
                                   retry_on_service_exceptions=False)
            errs = ["Lambda.TooManyRequestsException", "Lambda.ServiceException", "Lambda.AWSLambdaException", "Lambda.SdkClientException"]
            if throttle_retry:   # the scene pass has a reserved concurrency shared by all running digests: a throttled call waits (about 8 minutes in all) instead of failing the source
                t.add_retry(errors=errs, interval=Duration.seconds(10), max_attempts=8, backoff_rate=1.5)
            else:
                t.add_retry(errors=errs, interval=Duration.seconds(5), max_attempts=4, backoff_rate=2.0)
            return t

        J = sfn.JsonPath
        ctx_fields = ("job_id", "user_id", "locale", "prompt", "target_s", "language", "app_language", "mixed_languages", "render", "cap_usd", "credit_mode", "video_id", "key", "credits", "digest", "speech_gate")
        item = {**{k: J.string_at(f"$.{k}") for k in ctx_fields}, "chunk": J.object_at("$$.Map.Item.Value"), "fingerprint": J.string_at("$.probe.fingerprint"), "method": J.string_at("$.probe.method"),
                "has_audio": J.string_at("$.probe.has_audio"), "light": J.string_at("$.probe.light")}
        stt_start = inv("SttStart", self.stt_start_fn, result_path="$.stt")
        stt_parse = inv("SttParse", self.stt_parse_fn)
        wait = sfn.Wait(self, "SttWait", time=sfn.WaitTime.duration(Duration.seconds(STT_POLL_SECONDS)))
        poll = tasks.CallAwsService(self, "SttPoll", service="transcribe", action="getTranscriptionJob", parameters={"TranscriptionJobName": J.string_at("$.stt.job_name")}, iam_resources=["*"], result_path="$.poll")
        poll.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(10), max_attempts=3, backoff_rate=2.0)
        status = sfn.Choice(self, "SttStatus").when(sfn.Condition.string_equals("$.poll.TranscriptionJob.TranscriptionJobStatus", "IN_PROGRESS"), wait).when(
            sfn.Condition.string_equals("$.poll.TranscriptionJob.TranscriptionJobStatus", "QUEUED"), wait).otherwise(stt_parse)
        wait.next(poll)
        poll.next(status)
        stt_done = sfn.Choice(self, "SttDone").when(sfn.Condition.boolean_equals("$.stt.done", True), sfn.Pass(self, "SttCached")).otherwise(wait)   # done: cached, or no speech in the chunk (the gate): no job was started
        stt_start.next(stt_done)
        has_audio = sfn.Choice(self, "HasAudio").when(sfn.Condition.boolean_equals("$.has_audio", True), stt_start).otherwise(sfn.Pass(self, "NoAudio"))
        scenes_step = sfn.Choice(self, "NeedScenes").when(sfn.Condition.boolean_equals("$.light", True), sfn.Pass(self, "ShortClipOneScene")).otherwise(inv("Scenes", self.scenes_fn, throttle_retry=True))
        chunk_work = sfn.Parallel(self, "ChunkWork", result_path=J.DISCARD)
        chunk_work.branch(scenes_step)
        chunk_work.branch(has_audio)
        chunks = sfn.Map(self, "Chunks", items_path="$.probe.chunks", max_concurrency=CHUNK_CONCURRENCY, result_path=J.DISCARD, item_selector=item)
        chunks.item_processor(chunk_work)
        chain = (inv("Probe", self.probe_fn, result_path="$.probe", op=None).next(inv("Screen", self.screen_fn)).next(chunks).next(inv("Merge", self.light_fn, result_path="$.merge", op="merge"))
                 .next(inv("Describe", self.describe_fn, result_path="$.describe")).next(inv("Finish", self.light_fn, result_path="$.finish", op="finish")))
        body = sfn.Parallel(self, "Digest", result_path=J.DISCARD)
        body.branch(chain)
        body.add_catch(inv("FailDigest", self.light_fn, result_path=J.DISCARD, op="fail").next(sfn.Succeed(self, "Recorded")), errors=["States.ALL"], result_path="$.error")
        sm_logs = logs.LogGroup(self, "MachineLogs", log_group_name=f"/aws/vendedlogs/states/{name}", retention=logs.RetentionDays.ONE_MONTH, removal_policy=RemovalPolicy.DESTROY)
        self.machine = sfn.StateMachine(self, "Machine", state_machine_name=name, definition_body=sfn.DefinitionBody.from_chainable(body.next(sfn.Succeed(self, "Done"))), timeout=Duration.hours(3),
                                        logs=sfn.LogOptions(destination=sm_logs, level=sfn.LogLevel.ERROR))
        for f in (self.starter_fn, self.settle_fn):
            f.add_environment("DIGEST_STATE_MACHINE_ARN", self.machine.state_machine_arn)
        allow(self.starter_fn, ["states:StartExecution"], [self.machine.state_machine_arn])
        allow(self.settle_fn, ["states:DescribeExecution"], [arn("states", f"execution:{name}:*")])
        events.Rule(self, "ExecutionEndedBadly", event_pattern=events.EventPattern(source=["aws.states"], detail_type=["Step Functions Execution Status Change"],
                                                                                   detail={"status": ["FAILED", "TIMED_OUT", "ABORTED"], "stateMachineArn": [self.machine.state_machine_arn]}),
                    targets=[targets.LambdaFunction(self.settle_fn, retry_attempts=2, dead_letter_queue=settle_dlq)])
        events.Rule(self, "Sweeper", schedule=events.Schedule.rate(Duration.hours(1)), description="Video digest: queue again the digests whose message was lost, fail the runs nobody will end, make the slot counter equal to the rows that hold a slot",
                    targets=[targets.LambdaFunction(self.settle_fn, retry_attempts=2, dead_letter_queue=settle_dlq)])

        # ---- alarms (no action attached: the owner decides where they go) and one dashboard
        fns = [self.api_fn, self.starter_fn, self.probe_fn, self.screen_fn, self.scenes_fn, self.stt_start_fn, self.stt_parse_fn, self.light_fn, self.describe_fn, self.settle_fn]
        period = Duration.hours(1)

        def total(metric: str) -> cw.MathExpression:
            return cw.MathExpression(expression="SUM(METRICS())", using_metrics={f"m{i}": getattr(f, f"metric_{metric}")(period=period) for i, f in enumerate(fns)}, period=period)

        ge = cw.ComparisonOperator.GREATER_THAN_OR_EQUAL_TO_THRESHOLD
        cw.Alarm(self, "LambdaErrorsAlarm", metric=total("errors"), threshold=5, evaluation_periods=1, comparison_operator=ge, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description="Video digest functions failed 5 or more times in an hour. No action attached.")
        cw.Alarm(self, "LambdaThrottlesAlarm", metric=total("throttles"), threshold=10, evaluation_periods=1, comparison_operator=ge, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description="Video digest functions were throttled 10 or more times in an hour (the scene pass has a reserved concurrency). No action attached.")
        cw.Alarm(self, "ExecutionsFailedAlarm", metric=cw.MathExpression(expression="f + t + a", using_metrics={"f": self.machine.metric_failed(period=period), "t": self.machine.metric_timed_out(period=period), "a": self.machine.metric_aborted(period=period)}, period=period),
                 threshold=1, evaluation_periods=1, comparison_operator=ge, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description="A digest execution failed, timed out or was aborted as a whole (a failure inside a digest is caught and recorded: it is not this). No action attached.")
        cw.Alarm(self, "QueueDlqAlarm", metric=dlq.metric_approximate_number_of_messages_visible(period=Duration.minutes(5), statistic="Maximum"), threshold=1, evaluation_periods=1, comparison_operator=ge,
                 treat_missing_data=cw.TreatMissingData.NOT_BREACHING, alarm_description="A digest waited in the queue for about 8 hours without a free slot, or could not be started, and is in the dead-letter queue. No action attached.")
        cw.Alarm(self, "SettleDlqAlarm", metric=settle_dlq.metric_approximate_number_of_messages_visible(period=Duration.minutes(5), statistic="Maximum"), threshold=1, evaluation_periods=1, comparison_operator=ge,
                 treat_missing_data=cw.TreatMissingData.NOT_BREACHING, alarm_description="A digest settle failed after its retries and is in the dead-letter queue: look at the digest. No action attached.")
        cost = cw.Metric(namespace="VideoMK/VideoDigest", metric_name="DigestCostUSD", dimensions_map={"Stage": stage}, statistic="Sum", period=Duration.days(1))
        cw.Alarm(self, "DailyCostAlarm", metric=cost, threshold=daily_usd, evaluation_periods=1, comparison_operator=ge, treat_missing_data=cw.TreatMissingData.NOT_BREACHING,
                 alarm_description=f"Video digests cost USD {daily_usd:g} or more today (sum of DigestCostUSD). The code also reserves the worst case of every digest against this ceiling (DIGEST_GLOBAL_DAILY_USD) and pauses new ones. No action attached.")
        dash = cw.Dashboard(self, "Dashboard", dashboard_name=name)
        dash.add_widgets(cw.GraphWidget(title="Digest cost (USD) and source minutes", left=[cost], right=[cw.Metric(namespace="VideoMK/VideoDigest", metric_name="SourceMinutes", dimensions_map={"Stage": stage}, statistic="Sum", period=Duration.days(1))]),
                         cw.GraphWidget(title="Executions", left=[self.machine.metric_started(period=period), self.machine.metric_succeeded(period=period), self.machine.metric_failed(period=period)]),
                         cw.GraphWidget(title="Waiting for a slot", left=[queue.metric_approximate_number_of_messages_visible(period=Duration.minutes(5))]))

        CfnOutput(self, "DigestApiFunction", value=self.api_fn.function_name)
        CfnOutput(self, "DigestBucket", value=bucket.bucket_name)
        CfnOutput(self, "DigestJobsTable", value=jobs.table_name)
        CfnOutput(self, "DigestStateMachine", value=self.machine.state_machine_arn)
        CfnOutput(self, "DigestQueueUrl", value=queue.queue_url)
