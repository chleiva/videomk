"""Engine v2 infrastructure: serverless-only (Lambda + Step Functions + S3), zero cost at idle.

generate:  [Understand* ─▶] [Prepare* ─▶] [UnderstandMerge ─▶] Plan ─ legit? ─ no ─▶ MarkRejected ─▶ Succeed
                     └ yes ─▶ [Cut*] ─▶ TAIL      (R251, `understand=True`: the long library videos are understood before the plan and the moments the plan shows are cut after it: docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md)
edit:      EditPrep (which beats changed?) ─▶ TAIL
TAIL:      Beats (Map: TTS + photo scout, only what changed) ─▶ Timeline ─▶ Parallel{ Chunks (Map: ~30 s each, cached by content hash) | Audio } ─▶ Finalize
Any generate failure ─▶ MarkFailed (refunds the quota) ─▶ Fail.   Any edit failure ─▶ EditFailed (the video stays playable) ─▶ Fail.
Recovery (`recovery=True`, docs/VIDEO_RECOVERY_2026-11-29.md): a failure in the TAIL goes to Recover (bounded) and then ReEnter ─▶ the TAIL again with everything that exists reused, before it
goes to MarkFailed; an execution started with {resume: true} (POST .../resume) begins at ReEnter instead of Plan.
"""
from typing import Callable, Dict, Optional

from aws_cdk import Duration, aws_iam as iam, aws_lambda as _lambda, aws_stepfunctions as sfn, aws_stepfunctions_tasks as tasks
from constructs import Construct

import stage_names

TRANSIENT = ["Lambda.ServiceException", "Lambda.AWSLambdaException", "Lambda.SdkClientException", "Lambda.TooManyRequestsException"]


class EngineV2(Construct):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        make_fn: Callable[..., _lambda.Function],
        engine_layer: _lambda.ILayerVersion,
        engine_layer_arm: Optional[_lambda.ILayerVersion] = None,
        matting_layer: Optional[_lambda.ILayerVersion] = None,
        videos_table,
        assets_bucket: str,
        mark_failed_fn: _lambda.IFunction,
        mark_rejected_fn: _lambda.IFunction,
        usage_table,
        env: Dict[str, str],
        account: str,
        region: str,
        render_concurrency: int = 32,
        beat_concurrency: int = 12,
        hd_render_memory: int = 4096,
        recovery: bool = False,
        prepare_media_fn_name: str = "",
        understand: bool = False,
        launcher_fn_name: str = "",
    ) -> None:
        super().__init__(scope, construct_id)
        layers = [engine_layer]
        # R295: the render chunk functions run on arm64 with the arm64 copy of the layer when the stack made one (backend_stack `renderArch`); everything else stays on x86
        render_layers = [engine_layer_arm] if engine_layer_arm is not None else list(layers)
        if matting_layer is not None:   # R360: the person cut-out's runtime (LiteRT, layers/matting_deps[_arm64]: 19 MB) rides on the two render chunk functions ONLY (the arch of `matting_layer` is the render arch's): nothing else needs it
            render_layers = [*render_layers, matting_layer]
        render_arch = {"arm": True} if engine_layer_arm is not None else {}
        base = "engine.handlers"
        v2_objects = f"arn:aws:s3:::{assets_bucket}/generation/v2/*"
        videos_objects = f"arn:aws:s3:::{assets_bucket}/videos/*"

        plan_fn = make_fn("V2PlanFn", "v2_plan", f"{base}.plan_handler.handler", timeout=Duration.minutes(15), memory=4096, env=env, layers=layers)   # long videos: an outline, then sections with their own research, in parallel
        beat_fn = make_fn("V2BeatFn", "v2_beat", f"{base}.beat_handler.handler", timeout=Duration.minutes(5), memory=4096, env=env, layers=layers)
        timeline_fn = make_fn("V2TimelineFn", "v2_timeline", f"{base}.timeline_handler.handler", timeout=Duration.seconds(60), memory=512, env=env, layers=layers)
        chunk_fn = make_fn("V2RenderChunkFn", "v2_render_chunk", f"{base}.render_chunk_handler.handler", timeout=Duration.minutes(10), memory=10240, env=env, layers=render_layers, ephemeral_mb=1024, **render_arch)
        audio_fn = make_fn("V2AudioFn", "v2_audio", f"{base}.audio_handler.handler", timeout=Duration.minutes(5), memory=10240, env=env, layers=layers, ephemeral_mb=2048)
        # 8 GB of /tmp: the segments and the stitched MP4 are on disk together; a 12-minute 4K video is about 0.9 GB (measured), at most 2.2 GB at its bitrate ceiling, so up to 4.4 GB (docs/FOUR_K.md)
        finalize_fn = make_fn("V2FinalizeFn", "v2_finalize", f"{base}.finalize_handler.handler", timeout=Duration.minutes(15 if recovery else 10), memory=10240, env=env, layers=layers, ephemeral_mb=8192)   # recovery: the Lambda maximum (a 4K video with the mark took 183 s for 63 s of picture)
        edit_prep_fn = make_fn("V2EditPrepFn", "v2_edit_prep", f"{base}.edit_prep_handler.handler", timeout=Duration.seconds(30), memory=512, env=env, layers=layers)
        recover_fn = make_fn("V2RecoverFn", "v2_recover", f"{base}.recover_handler.decide", timeout=Duration.seconds(30), memory=512, env=env, layers=layers) if recovery else None
        reenter_fn = make_fn("V2ReEnterFn", "v2_reenter", f"{base}.recover_handler.prep", timeout=Duration.seconds(30), memory=512, env=env, layers=layers) if recovery else None
        edit_failed_fn = make_fn("V2EditFailedFn", "v2_edit_failed", f"{base}.edit_failed_handler.handler", timeout=Duration.seconds(10), memory=256, env=env, layers=layers)
        # A second render function for HD (720p, 1080p): the same code on less memory, because a render keeps about 1.4 cores busy and peaks at 1.4 GB (docs/COST_LEVERS_2026-11-28.md),
        # while a function of 10,240 MB bills 2.5 times the GB-seconds for the same seconds. 4K (chunks marked `big` by the timeline step) stays on the 10 GB function.
        # 0 (cdk context hdRenderMemoryMb=0) = one function for everything, as before.
        chunk_hd_fn = make_fn("V2RenderChunkHdFn", "v2_render_chunk_hd", f"{base}.render_chunk_handler.handler", timeout=Duration.minutes(10), memory=hd_render_memory, env=env, layers=render_layers, ephemeral_mb=1024, **render_arch) if 0 < hd_render_memory < 10240 else None
        self.chunk_fns = [f for f in (chunk_fn, chunk_hd_fn) if f is not None]   # every grant that chunk_fn has, the HD one has too
        self.chunk_fn = chunk_fn   # the cartoon scenes (backend_stack, `vectorScenes`) let it read scene packages from the catalog bucket
        self.audio_fn, self.timeline_fn = audio_fn, timeline_fn   # R314: recording-led videos read the person's original in the media bucket (allow_recording_sources)
        self.plan_fn = plan_fn   # the deck path (deck.py) switches it on
        self.beat_fn = beat_fn   # the image catalog (catalog.py) gives it read rights when `-c imageCatalog=1`
        self.editor_get_fn = make_fn("V2EditorGetFn", "v2_editor_get", f"{base}.editor_get.handler", timeout=Duration.seconds(28), memory=1024, env=env, layers=layers)
        self.editor_apply_fn = make_fn("V2EditorApplyFn", "v2_editor_apply", f"{base}.editor_apply.handler", timeout=Duration.seconds(20), memory=512, env=env, layers=layers)
        self.selftest_fn = make_fn("V2SelfTestFn", "engine_selftest", f"{base}.selftest_handler.handler", timeout=Duration.seconds(180), memory=10240, env=env, layers=layers)

        # R264 (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md): the editor asks the launcher function (which already holds the wallet, the plans and the ledger) for an edit's limits, quote, charge and refund,
        # by a direct invoke with an `edit_op` event (common/edit_pricing.py). The name is a plain string like the prepare steps': no resource depends on it. One IAM statement each on three existing roles, no new resource.
        if launcher_fn_name:
            for fn in (self.editor_get_fn, self.editor_apply_fn, edit_failed_fn, finalize_fn, audio_fn):   # R360: finalize asks it to return a cut-out line that fell back to the plain panel (edit_op cutout_refund); R365: the audio step asks it to return the second voice's line when the voice is not made (edit_op dub_refund)
                fn.add_environment("EDIT_PRICING_FN", launcher_fn_name)
                fn.add_to_role_policy(iam.PolicyStatement(actions=["lambda:InvokeFunction"], resources=[f"arn:aws:lambda:{region}:{account}:function:{launcher_fn_name}"]))

        # --- least-privilege IAM: the engine can only touch generation/v2/* (+ write videos/*)
        for fn in (plan_fn, beat_fn, finalize_fn):
            videos_table.grant_read_write_data(fn)
        for fn in (plan_fn, beat_fn):  # the beat Lambda runs the vision photo review
            fn.add_to_role_policy(iam.PolicyStatement(actions=["bedrock:InvokeModel"], resources=["arn:aws:bedrock:*::foundation-model/*", "arn:aws:bedrock:::foundation-model/*", f"arn:aws:bedrock:*:{account}:inference-profile/*"]))
        plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["ssm:GetParameter"], resources=[f"arn:aws:ssm:{region}:{account}:parameter/videomk/tavily_api_key"]))
        # the user's uploaded photos: read, then delete once the clean copy exists (the clean copy goes under generation/v2/, already allowed above)
        plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject", "s3:DeleteObject"], resources=[f"arn:aws:s3:::{assets_bucket}/uploads/*"]))
        for fn in (plan_fn, audio_fn, self.editor_get_fn):  # the curated music library: the planner reads the catalogue, the audio step the tracks
            fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{assets_bucket}/music/*"]))
        # the pre-rendered 3D background loops (docs/HERO_LOOPS_3D.md): the functions that draw frames read the loop files, the planner only the index. Read only, no listing.
        for fn in (*self.chunk_fns, self.selftest_fn):
            fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{assets_bucket}/backgrounds/loops/*"]))
        plan_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{assets_bucket}/backgrounds/loops/index.json"]))
        beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["polly:SynthesizeSpeech"], resources=["*"]))
        audio_fn.add_to_role_policy(iam.PolicyStatement(actions=["polly:SynthesizeSpeech"], resources=["*"]))   # R365: the second voice of a recording-led video is made in the audio step (engine/recording_dub, Polly only)
        beat_fn.add_to_role_policy(iam.PolicyStatement(actions=["ssm:GetParameter"], resources=[f"arn:aws:ssm:{region}:{account}:parameter/videomk/*_api_key", f"arn:aws:ssm:{region}:{account}:parameter/videomk/unsplash_access_key"]))
        for fn in (plan_fn, beat_fn, timeline_fn):
            fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject", "s3:PutObject"], resources=[v2_objects]))
        for fn in (*self.chunk_fns, audio_fn, beat_fn, plan_fn):  # they write segments, mixes and stock clips, which carry the "working" tag (plan_fn: W3.2, the copy of a stock clip for a video made again in another shape or language, docs/MAKE_ANOTHER.md)
            fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject", "s3:PutObject", "s3:PutObjectTagging"], resources=[v2_objects]))
        finalize_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject", "s3:PutObject", "s3:DeleteObject"], resources=[v2_objects]))
        finalize_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[videos_objects]))

        # HeadObject (the content-addressed cache lookups) answers 403 instead of 404 for a missing key unless the role may
        # list the prefix: grant exactly that, no more.
        for fn in (beat_fn, timeline_fn, *self.chunk_fns):   # R276: the timeline step of an edit counts which chunks are stored already (HeadObject), to tell the editor how many will really be rendered
            fn.add_to_role_policy(iam.PolicyStatement(
                actions=["s3:ListBucket"], resources=[f"arn:aws:s3:::{assets_bucket}"],
                conditions={"StringLike": {"s3:prefix": ["generation/v2/*"]}},
            ))
        if recover_fn is not None:
            videos_table.grant_read_write_data(recover_fn)
            videos_table.grant_read_data(reenter_fn)
            reenter_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[v2_objects]))
        edit_prep_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[v2_objects]))
        videos_table.grant_read_write_data(edit_failed_fn)
        videos_table.grant_read_data(self.editor_get_fn)
        videos_table.grant_read_write_data(self.editor_apply_fn)
        usage_table.grant_read_write_data(self.editor_apply_fn)
        # R199: a video past its soft cost threshold (or stopped at its hard cap) leaves one small row for the owner console in the usage table, partition `costalert:<day>`: no other partition can be written
        # R385: partition `drawmiss:<day>` is the drawing miss log (common/drawing_misses.py): one row per video written by the plan step, counts only, 90-day ttl; the same statement, one more partition
        for fn in (plan_fn, beat_fn, finalize_fn, *self.chunk_fns):
            fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:PutItem", "dynamodb:UpdateItem"], resources=[usage_table.table_arn], conditions={"ForAllValues:StringLike": {"dynamodb:LeadingKeys": ["costalert:*", "drawmiss:*"]}}))
        # R199: every render chunk adds its own compute to the video's c_render as it finishes and checks the video's TOTAL cost before it starts (engine/costs.py): it reads and updates the video's row
        for fn in self.chunk_fns:
            fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:GetItem", "dynamodb:UpdateItem"], resources=[videos_table.table_arn]))
        # R259b: the timeline step stamps how many render chunks there will be on the video's row (`making_rn`, engine/making_progress.render_started: one conditional update; it was swallowed as AccessDenied
        # on the first deploy, so the live time left never knew the total): update only, no read
        timeline_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:UpdateItem"], resources=[videos_table.table_arn]))
        # R276: the edit's progress note (engine/edit_progress.py: `edit_prog`, one conditional update per phase, no read) is written by the edit prep step too
        edit_prep_fn.add_to_role_policy(iam.PolicyStatement(actions=["dynamodb:UpdateItem"], resources=[videos_table.table_arn]))
        self.editor_get_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject", "s3:GetBucketLocation"], resources=[v2_objects, videos_objects, f"arn:aws:s3:::{assets_bucket}"]))
        self.editor_apply_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject", "s3:PutObject"], resources=[v2_objects]))
        # R260: the scene posters (engine/scene_posters.py) live in the video's own folder, videos/<user>/<video>/scenes/: the editor makes the missing ones of an older video (a few per request) from its final file,
        # the finalize step reads the previous index to keep the pictures of unchanged scenes. Existing roles and functions only: no new resource.
        self.editor_get_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[f"arn:aws:s3:::{assets_bucket}/videos/*/scenes/*"]))
        finalize_fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[f"arn:aws:s3:::{assets_bucket}/videos/*/scenes/index.json"]))

        def invoke(cid: str, fn: _lambda.IFunction, **kw) -> tasks.LambdaInvoke:
            t = tasks.LambdaInvoke(self, cid, lambda_function=fn, payload_response_only=True, **kw)
            t.add_retry(errors=TRANSIENT, interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
            return t

        def tail(p: str, failure: sfn.IChainable, recover: bool = False, replan: Optional[sfn.IChainable] = None):
            """Beats -> Timeline -> Parallel{Chunks, Audio} -> Finalize. Returns (first, last); state objects can't be shared across machines.
            `recover`: a failure goes to Recover (bounded, never the same error twice) and, when it says so, ReEnter and the tail again, before it goes to `failure`.
            `replan` (the first-video gate, R196, engine/first_gate.py; needs `recover`): Finalize may answer `gate_retry` (the finished video failed the checks: plan it ONCE more, back to the Plan step with
            its input rebuilt from the stored request by the ReEnter function) or `gate_failed` (refused: MarkFailed refunds). Any other answer ends the workflow as before. States only: no new resource."""
            beat_t = invoke(f"{p}Beat", beat_fn, result_path="$")
            beat_t.add_retry(errors=["CostHardCapExceeded"], max_attempts=0)   # R199: the hard cost cap is final: not even the provider-429 retries below run again (first matching retrier wins)
            beat_t.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(4), max_attempts=3, backoff_rate=2.0)  # TTS/provider 429s
            beats_map = sfn.Map(
                self, f"{p}Beats", items_path="$.beat_ids", max_concurrency=beat_concurrency, result_path="$.beats",
                item_selector={"video_id.$": "$.video_id", "plan_key.$": "$.plan_key", "cost_field.$": "$.cost_field", "beat_id.$": "$$.Map.Item.Value"},
            )
            beats_map.item_processor(beat_t)
            timeline_t = invoke(f"{p}Timeline", timeline_fn, result_path="$")
            chunk_t = invoke(f"{p}RenderChunk", chunk_fn)
            chunk_t.add_retry(errors=["Sandbox.Timedout"], max_attempts=0)   # R546: a chunk that ran out of its 10 minutes takes as long again: no identical retry (QA 4 Dec 2026: three of them, 30 minutes of the video's hour); Recover asks again with smaller pieces
            chunk_t.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(3), max_attempts=2, backoff_rate=2.0)
            chunks_map = sfn.Map(self, f"{p}Chunks", items_path="$.chunks", max_concurrency=render_concurrency)
            if chunk_hd_fn is None:
                chunks_map.item_processor(chunk_t)
            else:   # the timeline step marks every chunk `big` (4K final render) or not: HD chunks go to the smaller function
                chunk_hd_t = invoke(f"{p}RenderChunkHd", chunk_hd_fn)
                chunk_hd_t.add_retry(errors=["Sandbox.Timedout"], max_attempts=0)   # R546: as above
                chunk_hd_t.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(3), max_attempts=2, backoff_rate=2.0)
                pick = sfn.Choice(self, f"{p}ChunkSize?")
                pick.when(sfn.Condition.boolean_equals("$.big", True), chunk_t).otherwise(chunk_hd_t)
                chunks_map.item_processor(pick)
            audio_t = tasks.LambdaInvoke(
                self, f"{p}Audio", lambda_function=audio_fn, payload_response_only=True,
                payload=sfn.TaskInput.from_object({"video_id.$": "$.video_id", "user_id.$": "$.user_id", "timeline_key.$": "$.timeline_key", "rev.$": "$.rev", "mode.$": "$.mode"}),   # R365: user_id for the second voice's refund
            )
            audio_t.add_retry(errors=TRANSIENT + ["States.TaskFailed"], interval=Duration.seconds(3), max_attempts=2, backoff_rate=2.0)
            render = sfn.Parallel(self, f"{p}Render", result_path="$.render", result_selector={"segments.$": "$[0]", "audio.$": "$[1]"})
            render.branch(chunks_map)
            render.branch(audio_t)
            finalize_t = invoke(f"{p}Finalize", finalize_fn, result_path="$")
            # A Lambda time limit is deterministic: the same input takes the same time, so it is NEVER retried (QA 29 Nov: a 12-minute 4K video ran the 15-minute finalize twice, 30 minutes and
            # USD 0.30 for nothing). It ends the run at once with the failure code `FinalizeTimeout` (docs/LONG_RENDER_COST_AND_FINALIZE_2026-11-29.md); a person can still resume it once the cause is fixed.
            finalize_t.add_retry(errors=["Sandbox.Timedout"], interval=Duration.seconds(1), max_attempts=0)
            timeout_tag = sfn.Pass(self, f"{p}FinalizeTimedOut", parameters={"video_id.$": "$.video_id", "error": {"Error": "FinalizeTimeout", "Cause": "the finishing step ran past its time limit"},
                                                                              "failed_stage": "finishing", "failed_state": "Finalize"}, result_path="$")
            timeout_tag.next(failure)
            finalize_t.add_catch(timeout_tag, errors=["Sandbox.Timedout"], result_path="$.error")
            if recover and recover_fn is not None:
                finalize_t.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(5), max_attempts=1, backoff_rate=2.0)   # one more try of the last step before the recovery path
                decide = tasks.LambdaInvoke(self, f"{p}Recover", lambda_function=recover_fn, payload_response_only=True, result_path="$.recover",
                                            payload=sfn.TaskInput.from_object({"video_id.$": "$.video_id", "error.$": "$.error", "failed_state.$": "$.failed_state"}))
                decide.add_retry(errors=TRANSIENT, interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
                decide.add_catch(failure, errors=["States.ALL"], result_path="$.recover_error")   # a broken recovery step never hides the failure: MarkFailed still runs and refunds
                reenter = tasks.LambdaInvoke(self, f"{p}ReEnter", lambda_function=reenter_fn, payload_response_only=True, result_path="$",
                                             payload=sfn.TaskInput.from_object({"video_id.$": "$.video_id"}))
                reenter.add_retry(errors=TRANSIENT, interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
                reenter.add_catch(failure, errors=["States.ALL"], result_path="$.error")
                again = sfn.Choice(self, f"{p}Again?")
                backoff = sfn.Wait(self, f"{p}Backoff", time=sfn.WaitTime.seconds_path("$.recover.wait_s"))   # R257: incremental backoff (30 s, 2 min, 8 min: recover_handler.BACKOFF_S) before an automatic attempt; the video stays "being made"
                again.when(sfn.Condition.boolean_equals("$.recover.again", True), backoff).otherwise(failure)
                backoff.next(reenter)
                decide.next(again)
                reenter.next(beats_map)
                for t, stage, state in ((beats_map, "producing", "Beats"), (timeline_t, "producing", "Timeline"), (render, "producing", "Render"), (finalize_t, "finishing", "Finalize")):
                    tag = sfn.Pass(self, f"{p}FailedAt{state}", parameters={"video_id.$": "$.video_id", "error.$": "$.error", "failed_stage": stage, "failed_state": state}, result_path="$")
                    t.add_catch(tag, errors=["States.ALL"], result_path="$.error")
                    tag.next(decide)
            else:
                for t in (beats_map, timeline_t, render, finalize_t):
                    t.add_catch(failure, errors=["States.ALL"], result_path="$.error")
            # A long or 4K watermarked video draws its mark per cached segment, in parallel, before Finalize (engine/segment_mark.py; `mark_fanout` is set by the timeline step): one function cannot
            # decode and encode 12 minutes of 4K inside 15 minutes. Probe (brightness under the mark) -> Plan (ink schedule) -> Mark (re-encode only the segments that show the mark). A failure
            # of any of the three skips the mark: Finalize then delivers the video without it (a mark problem never loses a video). States only: no new resource.
            mark_fn = chunk_hd_fn if chunk_hd_fn is not None else chunk_fn   # decode and one small encode per segment: the smaller function is plenty
            probe_t = invoke(f"{p}MarkProbeOne", mark_fn)
            probe_t.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(3), max_attempts=2, backoff_rate=2.0)
            probe_map = sfn.Map(
                self, f"{p}MarkProbe", items_path="$.render.segments", max_concurrency=render_concurrency, result_path="$.probe",
                item_selector={"op": "mark_probe", "video_id.$": "$.video_id", "timeline_key.$": "$.timeline_key", "mode.$": "$.mode", "k.$": "$$.Map.Item.Value.k", "key.$": "$$.Map.Item.Value.key"},
            )
            probe_map.item_processor(probe_t)
            plan_mark_t = tasks.LambdaInvoke(
                self, f"{p}MarkPlan", lambda_function=mark_fn, payload_response_only=True, result_path="$.mark",
                payload=sfn.TaskInput.from_object({"op": "mark_plan", "video_id.$": "$.video_id", "timeline_key.$": "$.timeline_key", "rev.$": "$.rev", "mode.$": "$.mode", "probe.$": "$.probe"}),
            )
            plan_mark_t.add_retry(errors=TRANSIENT, interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
            mark_t = invoke(f"{p}MarkOne", mark_fn)
            mark_t.add_retry(errors=["States.TaskFailed"], interval=Duration.seconds(3), max_attempts=2, backoff_rate=2.0)
            mark_map = sfn.Map(
                self, f"{p}MarkSegments", items_path="$.render.segments", max_concurrency=render_concurrency, result_path="$.marked",
                item_selector={"op": "mark", "video_id.$": "$.video_id", "timeline_key.$": "$.timeline_key", "mode.$": "$.mode", "plan_key.$": "$.mark.plan_key",
                               "k.$": "$$.Map.Item.Value.k", "key.$": "$$.Map.Item.Value.key"},
            )
            mark_map.item_processor(mark_t)
            mark_skipped = sfn.Pass(self, f"{p}MarkSkipped", result=sfn.Result.from_boolean(True), result_path="$.mark_failed")
            for t in (probe_map, plan_mark_t, mark_map):
                t.add_catch(mark_skipped, errors=["States.ALL"], result_path="$.mark_error")
            mark_skipped.next(finalize_t)
            probe_map.next(plan_mark_t).next(mark_map).next(finalize_t)
            fan = sfn.Choice(self, f"{p}MarkFanOut?")
            fan.when(sfn.Condition.and_(sfn.Condition.is_present("$.mark_fanout"), sfn.Condition.boolean_equals("$.mark_fanout", True)), probe_map).otherwise(finalize_t)
            beats_map.next(timeline_t).next(render).next(fan)
            if replan is not None and reenter_fn is not None:
                replan_prep = tasks.LambdaInvoke(self, f"{p}Replan", lambda_function=reenter_fn, payload_response_only=True, result_path="$",
                                                 payload=sfn.TaskInput.from_object({"video_id.$": "$.video_id", "replan": True}))
                replan_prep.add_retry(errors=TRANSIENT, interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
                replan_prep.add_catch(failure, errors=["States.ALL"], result_path="$.error")
                replan_prep.next(replan)
                gate = sfn.Choice(self, f"{p}Gate?")
                gate.when(sfn.Condition.and_(sfn.Condition.is_present("$.gate_failed"), sfn.Condition.boolean_equals("$.gate_failed", True)), failure)
                gate.when(sfn.Condition.and_(sfn.Condition.is_present("$.gate_retry"), sfn.Condition.boolean_equals("$.gate_retry", True)), replan_prep)
                gate.otherwise(sfn.Succeed(self, f"{p}Done"))
                finalize_t.next(gate)
            return beats_map, finalize_t

        # ---- generate
        mark_failed = tasks.LambdaInvoke(self, "V2MarkFailed", lambda_function=mark_failed_fn, payload_response_only=True, result_path="$.error_result")
        failure = sfn.Chain.start(mark_failed).next(sfn.Fail(self, "V2Failed"))
        plan_t = invoke("V2Plan", plan_fn, result_path="$")
        plan_catch: sfn.IChainable = failure   # R257: with recovery and the launcher's steps, a TEMPORARY failure of the Plan step is retried by itself after a backoff (see below); anything else goes to MarkFailed as before
        if recovery and prepare_media_fn_name:
            plan_failed = sfn.Pass(self, "V2FailedAtPlan", parameters={"video_id.$": "$.video_id", "error.$": "$.error", "failed_stage": "planning", "failed_state": "Plan"}, result_path="$")
            plan_decide = tasks.LambdaInvoke(self, "V2PlanRecover", lambda_function=recover_fn, payload_response_only=True, result_path="$.recover",
                                             payload=sfn.TaskInput.from_object({"video_id.$": "$.video_id", "error.$": "$.error", "failed_state.$": "$.failed_state"}))
            plan_decide.add_retry(errors=TRANSIENT, interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
            plan_decide.add_catch(failure, errors=["States.ALL"], result_path="$.recover_error")   # a broken recovery step never hides the failure: MarkFailed still runs and refunds
            plan_wait = sfn.Wait(self, "V2PlanBackoff", time=sfn.WaitTime.seconds_path("$.recover.wait_s"))
            plan_again = sfn.Choice(self, "V2PlanAgain?")
            plan_failed.next(plan_decide)
            plan_decide.next(plan_again)
            plan_again.when(sfn.Condition.boolean_equals("$.recover.again", True), plan_wait).otherwise(failure)
            plan_catch = plan_failed
        plan_t.add_catch(plan_catch, errors=["States.ALL"], result_path="$.error")
        first, _ = tail("V2", failure, recover=recovery, replan=plan_t if recovery else None)
        mark_rejected = tasks.LambdaInvoke(self, "V2MarkRejected", lambda_function=mark_rejected_fn, payload_response_only=True, result_path="$.rejected")
        mark_rejected.add_catch(failure, errors=["States.ALL"], result_path="$.error")
        rejected = sfn.Chain.start(mark_rejected).next(sfn.Succeed(self, "V2Rejected"))
        legit = sfn.Choice(self, "V2PromptLegit?")
        after_plan: sfn.IChainable = first
        if understand and prepare_media_fn_name:   # R251: CUT (after the plan): only the moments the plan shows are cut from the originals. A step that breaks goes on with the plan as it is: a moment that was not cut plays as stock footage of what its scene says
            cut_fn = _lambda.Function.from_function_name(self, "CutMediaFn", prepare_media_fn_name)

            def cut_step(cid: str, step: str) -> tasks.LambdaInvoke:
                t = tasks.LambdaInvoke(self, cid, lambda_function=cut_fn, payload_response_only=True, result_path="$",
                                       payload=sfn.TaskInput.from_object({"cut_step": step, "state.$": "$"}))
                t.add_retry(errors=TRANSIENT + ["Lambda.Unknown", "Sandbox.Timedout"], interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
                t.add_catch(first, errors=["States.ALL"], result_path="$.cut_error")
                return t
            cut_start, cut_check = cut_step("V2CutStart", "start"), cut_step("V2CutCheck", "check")
            cut_wait = sfn.Wait(self, "V2CutWait", time=sfn.WaitTime.duration(Duration.seconds(10)))
            cut_done = sfn.Choice(self, "V2CutDone?")
            cut_done.when(sfn.Condition.boolean_equals("$.cut_done", True), first).otherwise(cut_wait)
            cut_start.next(cut_check)
            cut_wait.next(cut_check)
            cut_check.next(cut_done)
            needs_cut = sfn.Choice(self, "V2NeedsCut?")
            needs_cut.when(sfn.Condition.is_present("$.cut_moments[0]"), cut_start).otherwise(first)
            after_plan = needs_cut
        legit.when(sfn.Condition.boolean_equals("$.plot.legit", True), after_plan).otherwise(rejected)
        entry: sfn.IChainable = sfn.Chain.start(plan_t).next(legit)
        if prepare_media_fn_name:   # R192: library videos are prepared AFTER Create (lambdas/prepare_media.py): Start -> Check -> (Wait -> Check)* -> Plan. The launcher function serves the steps; it is imported by NAME, so the
            # workflow depends on no resource of the function (which itself holds this machine's ARN) and nothing is added to the stack but states.
            prep_fn = _lambda.Function.from_function_name(self, "PrepareMediaFn", prepare_media_fn_name)

            def understand_step(cid: str, step: str, catch: Optional[sfn.IChainable] = None) -> tasks.LambdaInvoke:
                t = tasks.LambdaInvoke(self, cid, lambda_function=prep_fn, payload_response_only=True, result_path="$",
                                       payload=sfn.TaskInput.from_object({"understand_step": step, "state.$": "$"}))
                t.add_retry(errors=TRANSIENT + ["Lambda.Unknown", "Sandbox.Timedout"], interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
                if catch is not None:
                    t.add_catch(catch, errors=["States.ALL"], result_path="$.understand_error")   # the digest never fails a video: the plan goes on with what it has
                return t
            u_merge = None
            if understand:   # R251: ONE merge state, reached after the prepare steps or straight from the digests
                u_merge = understand_step("V2UnderstandMerge", "merge", catch=plan_t)
                u_merge.next(plan_t)

            def prep_step(cid: str, step: str) -> tasks.LambdaInvoke:
                t = tasks.LambdaInvoke(self, cid, lambda_function=prep_fn, payload_response_only=True, result_path="$",
                                       payload=sfn.TaskInput.from_object({"prepare_media_step": step, "state.$": "$"}))
                t.add_retry(errors=TRANSIENT + ["Lambda.Unknown", "Sandbox.Timedout"], interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)   # both steps can run again without harm (a step that says "nothing usable" is not retried)
                t.add_catch(failure, errors=["States.ALL"], result_path="$.error")   # nothing usable left, or a broken step: MarkFailed refunds
                return t
            prep_start, prep_check = prep_step("V2PrepareStart", "start"), prep_step("V2PrepareCheck", "check")
            prep_wait = sfn.Wait(self, "V2PrepareWait", time=sfn.WaitTime.duration(Duration.seconds(10)))
            prep_done = sfn.Choice(self, "V2PrepareDone?")
            after_prepare: sfn.IChainable = plan_t
            if understand:   # R251: the digests are merged into the planner's clips after the prepare steps (understand_media.merge_step)
                post_prepare = sfn.Choice(self, "V2Understood?")
                post_prepare.when(sfn.Condition.and_(sfn.Condition.is_present("$.understand_done"), sfn.Condition.boolean_equals("$.understand_done", True)), u_merge).otherwise(plan_t)
                after_prepare = post_prepare
            prep_done.when(sfn.Condition.boolean_equals("$.prepare_done", True), after_prepare).otherwise(prep_wait)
            prep_start.next(prep_check)
            prep_wait.next(prep_check)
            prep_check.next(prep_done)
            needs_prep = sfn.Choice(self, "V2NeedsPrepare?")
            needs_prep.when(sfn.Condition.is_present("$.prepare_media[0]"), prep_start).otherwise(plan_t)
            entry = needs_prep
            if understand:   # R251: UNDERSTAND comes first: Start -> Check -> (Wait -> Check)* -> [Prepare for the sources that fall back and the short clips] -> Merge -> Plan
                u_fallback = understand_step("V2UnderstandFallback", "fallback")   # a broken start or poll: every source takes the clip path (the first seconds), exactly as without the digest
                u_fallback.add_catch(failure, errors=["States.ALL"], result_path="$.error")
                u_fallback.next(needs_prep)
                u_start = understand_step("V2UnderstandStart", "start", catch=u_fallback)
                u_check = understand_step("V2UnderstandCheck", "check", catch=u_fallback)
                u_wait = sfn.Wait(self, "V2UnderstandWait", time=sfn.WaitTime.seconds_path("$.understand.wait_s"))
                after_understand = sfn.Choice(self, "V2UnderstandDone?")
                after_understand.when(sfn.Condition.or_(sfn.Condition.is_present("$.prepare_media[0]"), sfn.Condition.is_present("$.video_assets[0]")), prep_start).otherwise(u_merge)
                u_done = sfn.Choice(self, "V2UnderstandReady?")
                u_done.when(sfn.Condition.boolean_equals("$.understand_done", True), after_understand).otherwise(u_wait)
                u_start.next(u_check)
                u_wait.next(u_check)
                u_check.next(u_done)
                needs_understand = sfn.Choice(self, "V2NeedsUnderstand?")
                needs_understand.when(sfn.Condition.is_present("$.understand_media[0]"), u_start).otherwise(needs_prep)
                entry = needs_understand
        if recovery and prepare_media_fn_name:   # R257: after the backoff the Plan step's own input is rebuilt from the stored request, with the photos given back (video_retry.plan_retry_input, served by the launcher), and the workflow goes round from its entry: nothing made is made twice
            plan_reprep = tasks.LambdaInvoke(self, "V2PlanRePrep", lambda_function=prep_fn, payload_response_only=True, result_path="$", payload=sfn.TaskInput.from_object({"plan_retry_step": True, "video_id.$": "$.video_id"}))
            plan_reprep.add_retry(errors=TRANSIENT + ["Lambda.Unknown", "Sandbox.Timedout"], interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
            plan_reprep.add_catch(failure, errors=["States.ALL"], result_path="$.reprep_error")   # the original error stays on the state: MarkFailed names it and refunds
            plan_wait.next(plan_reprep)
            plan_reprep.next(entry)
        if prepare_media_fn_name:   # R264 (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md): the grace window. A Create that said `grace: true` starts the workflow with `grace_s`; the first states wait on the video's row (common/grace.py)
            # until the window is over or the person said Start, BEFORE the first paid step: Graced? -> GraceCheck -> (Wait -> GraceCheck)* -> the entry below. A start without `grace_s` (every released app, a resume, a retry) goes
            # straight to the entry: no extra state, no delay. The check is served by the launcher function (imported by NAME like the prepare steps). States only: no new resource.
            grace_lambda = _lambda.Function.from_function_name(self, "GraceCheckFn", prepare_media_fn_name)
            g_check = tasks.LambdaInvoke(self, "V2GraceCheck", lambda_function=grace_lambda, payload_response_only=True, result_path="$",
                                         payload=sfn.TaskInput.from_object({"grace_step": True, "state.$": "$"}))
            g_check.add_retry(errors=TRANSIENT + ["Lambda.Unknown", "Sandbox.Timedout"], interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
            g_check.add_catch(failure, errors=["States.ALL"], result_path="$.error")   # a broken check: MarkFailed refunds (the whole charge: nothing had started)
            g_wait = sfn.Wait(self, "V2GraceWait", time=sfn.WaitTime.seconds_path("$.grace_wait_s"))   # 2 s while counting, 5 s while held (common/grace.CHECK_WAIT_*)
            g_done = sfn.Choice(self, "V2GraceDone?")
            g_done.when(sfn.Condition.and_(sfn.Condition.is_present("$.grace_cancelled"), sfn.Condition.boolean_equals("$.grace_cancelled", True)), sfn.Succeed(self, "V2GraceEnded"))   # cancelled in the window or by an expired hold: already refunded
            g_done.when(sfn.Condition.and_(sfn.Condition.is_present("$.grace_done"), sfn.Condition.boolean_equals("$.grace_done", True)), entry)
            g_done.otherwise(g_wait)
            g_check.next(g_done)
            g_wait.next(g_check)
            graced = sfn.Choice(self, "V2Graced?")
            graced.when(sfn.Condition.and_(sfn.Condition.is_present("$.grace_s"), sfn.Condition.number_greater_than("$.grace_s", 0)), g_check).otherwise(entry)
            entry = graced
        if recovery:   # {resume: true} (POST .../resume): the plan is stored, so start at the tail with the input the plan step would have given (no model, nothing made twice)
            resume_t = tasks.LambdaInvoke(self, "V2ResumeStart", lambda_function=reenter_fn, payload_response_only=True, result_path="$", payload=sfn.TaskInput.from_object({"video_id.$": "$.video_id"}))
            resume_t.add_retry(errors=TRANSIENT, interval=Duration.seconds(2), max_attempts=3, backoff_rate=2.0)
            resume_t.add_catch(failure, errors=["States.ALL"], result_path="$.error")
            resume_t.next(first)
            pick_entry = sfn.Choice(self, "V2Resume?")
            pick_entry.when(sfn.Condition.and_(sfn.Condition.is_present("$.resume"), sfn.Condition.boolean_equals("$.resume", True)), resume_t).otherwise(entry if prepare_media_fn_name else plan_t)
            entry = pick_entry
        self.state_machine = sfn.StateMachine(
            self, "GenerateVideoWorkflowV2", state_machine_name=stage_names.of(self, "generate_video_workflow_v2"),
            definition_body=sfn.DefinitionBody.from_chainable(entry), timeout=Duration.minutes(60 if recovery else 45),
        )

        # ---- edit (same tail; a failed edit never touches the video's own status)
        edit_failed = tasks.LambdaInvoke(self, "EditFailedMark", lambda_function=edit_failed_fn, payload_response_only=True, result_path="$.error_result")
        edit_failure = sfn.Chain.start(edit_failed).next(sfn.Fail(self, "EditFailed"))
        prep_t = invoke("EditPrep", edit_prep_fn, result_path="$")
        prep_t.add_catch(edit_failure, errors=["States.ALL"], result_path="$.error")
        efirst, _ = tail("Edit", edit_failure)
        self.edit_state_machine = sfn.StateMachine(
            self, "EditVideoWorkflowV2", state_machine_name=stage_names.of(self, "edit_video_workflow_v2"),
            definition_body=sfn.DefinitionBody.from_chainable(sfn.Chain.start(prep_t).next(efirst)), timeout=Duration.minutes(45),
        )
        self.edit_state_machine.grant_start_execution(self.editor_apply_fn)
        self.editor_apply_fn.add_environment("EDIT_STATE_MACHINE_ARN", self.edit_state_machine.state_machine_arn)

    def allow_recording_sources(self, media_bucket: str) -> None:
        """R314 (recording-led videos, engine/recording_render.py): the render chunk functions, the audio step and the timeline step read a person's ORIGINAL video where it lies in the
        media bucket (`v/<user>/<id>/original.<ext>`, or a legacy kept clip `v/<user>/<id>.mp4`: a My media video or a transient one of a Create), through a signed link made with their own
        role, by ranged requests: nothing is copied. Read only, originals only (never a poster or another object), no listing. One variable and one statement on each EXISTING role's
        policy: no new resource (the prod stack is near the 500-resource limit), no change of memory or time limit."""
        originals = [f"arn:aws:s3:::{media_bucket}/v/*/original.*", f"arn:aws:s3:::{media_bucket}/v/*.mp4"]
        for fn in (*self.chunk_fns, self.audio_fn, self.timeline_fn):
            fn.add_environment("MEDIA_BUCKET", media_bucket)
            fn.add_to_role_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=originals))
