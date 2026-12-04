"""R314 (recording-led videos, slice 1): the render chunk functions, the audio step and the timeline step may read a person's ORIGINAL video in the media bucket, and nothing else changes:
no new resource (the prod stack is near the 500-resource limit), no change of memory or time limit, read only, originals only."""
import json
import os
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
MEDIA = "videomk-qa-media-123456789012"
FUNCTIONS = ("v2_render_chunk", "v2_render_chunk_hd", "v2_audio", "v2_timeline")
READY = "16:9,9:16,1:1,4:5"   # what QA is deployed with (-c readyAspects=...)
LAUNCHER = "VideoGenerationSFLauncher"   # stage_names.LAUNCHER
FORMAT_SETTINGS = ("READY_ASPECTS", "BETA_ASPECTS", "READY_LANGUAGES", "READY_RESOLUTIONS")


@pytest.fixture(scope="module")
def template():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        app = cdk.App(context={"stage": "qa", "engine": "v2"}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-r314-rec"))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                             env=cdk.Environment(account="123456789012", region="eu-west-1"))
        yield Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)


def _fn(t, name):
    return next(v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == name)


def _policies(t, name):
    role = _fn(t, name)["Properties"]["Role"]["Fn::GetAtt"][0]
    return [v for v in t["Resources"].values() if v["Type"] == "AWS::IAM::Policy" and {"Ref": role} in v["Properties"].get("Roles", [])]


def _statements(t, name):
    return [s for p in _policies(t, name) for s in p["Properties"]["PolicyDocument"]["Statement"]]


@pytest.mark.parametrize("name", FUNCTIONS)
def test_the_function_reads_originals_of_the_media_bucket_and_only_reads(template, name):
    assert _fn(template, name)["Properties"]["Environment"]["Variables"]["MEDIA_BUCKET"] == MEDIA
    want = [f"arn:aws:s3:::{MEDIA}/v/*/original.*", f"arn:aws:s3:::{MEDIA}/v/*.mp4"]
    on_media = [s for s in _statements(template, name) if MEDIA in json.dumps(s["Resource"])]
    assert len(on_media) == 1 and on_media[0]["Effect"] == "Allow" and on_media[0]["Action"] == "s3:GetObject" and on_media[0]["Resource"] == want   # no write, no delete, no listing, no poster
    assert len(_policies(template, name)) == 1                                   # the statement went into the role's existing policy: no new resource


def test_memory_and_time_limits_of_the_render_path_are_untouched(template):
    got = {n: (_fn(template, n)["Properties"]["MemorySize"], _fn(template, n)["Properties"]["Timeout"]) for n in ("v2_render_chunk", "v2_render_chunk_hd", "v2_audio", "v2_finalize")}
    assert got["v2_render_chunk"] == (10240, 600) and got["v2_render_chunk_hd"] == (4096, 600) and got["v2_audio"] == (10240, 300) and got["v2_finalize"][0] == 10240


def test_no_other_engine_function_got_the_right(template):
    for name in ("v2_beat", "v2_finalize", "v2_editor_get", "v2_editor_apply", "v2_edit_prep"):
        assert not [s for s in _statements(template, name) if f"{MEDIA}/v/*/original.*" in json.dumps(s["Resource"])], name


@pytest.fixture(scope="module")
def template_with_video_upload():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        app = cdk.App(context={"stage": "qa", "engine": "v2", "videoUpload": "1", "readyAspects": READY, "readyResolutions": "720p,1080p"}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-r314-rec-vu"))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://example.invalid"]},
                             env=cdk.Environment(account="123456789012", region="eu-west-1"))
        yield Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)


def test_the_launcher_may_write_the_recording_file_the_understand_step_keeps(template_with_video_upload):
    """The live check on QA found `assets/recording.json` could not be written by the launcher (AccessDenied), so every recording-led request fell back and was rejected."""
    hits = []
    for v in template_with_video_upload["Resources"].values():
        if v["Type"] != "AWS::IAM::Policy":
            continue
        for st in v["Properties"]["PolicyDocument"]["Statement"]:
            acts = st["Action"] if isinstance(st["Action"], list) else [st["Action"]]
            res = json.dumps(st.get("Resource"))
            if "s3:PutObject" in acts and "assets/recording.json" in res:
                hits.append(v["Properties"].get("PolicyName"))
    assert hits, "no policy lets a function write generation/v2/<video>/assets/recording.json"


def _env(t, name):
    return _fn(t, name)["Properties"]["Environment"]["Variables"]


def test_the_plan_step_knows_the_ready_shapes_the_launcher_and_capabilities_know(template, template_with_video_upload):
    """The live check on QA: a 9:16 request with a 1080x1920 recording was planned 16:9, because `v2_plan` had no READY_ASPECTS (the launcher and capabilities had all four shapes), so
    `format_options.ready_aspects()` answered 16:9 only and `recording_plan.pick_aspect` could not choose 9:16. One source for the three functions (request_options.py)."""
    t = template_with_video_upload
    assert _env(t, "v2_plan")["READY_ASPECTS"] == READY == _env(t, LAUNCHER)["READY_ASPECTS"] == _env(t, "capabilities_api")["READY_ASPECTS"]
    for t in (template, template_with_video_upload):   # a stack without the switch (16:9 only) and QA's: the same values everywhere, whatever they are
        for k in FORMAT_SETTINGS:
            assert _env(t, "v2_plan")[k] == _env(t, LAUNCHER)[k] == _env(t, "capabilities_api")[k], k
    assert _env(template, "v2_plan")["READY_ASPECTS"] == "16:9"


def test_every_function_that_reads_the_ready_formats_has_them(template_with_video_upload):
    """Which code asks `format_options` for the ready formats (read from the files, so a new reader cannot be forgotten), and that its function has the settings."""
    import re
    lam = os.path.join(ROOT, "lambdas")
    readers = set()
    for folder, _, files in os.walk(lam):
        for f in files:
            if f.endswith(".py") and f != "format_options.py":
                text = open(os.path.join(folder, f), encoding="utf-8").read()
                if re.search(r"format_options\.(ready_aspects|beta_aspects|ready_resolutions|ready_languages|capabilities)\(", text):
                    readers.add(os.path.relpath(os.path.join(folder, f), lam))
    # Two readers were added on purpose after this test was written, each with EVERY function that runs it (the stack already gives all of them the settings: backend_stack.py, RequestOptions and
    # "R346: the request check prices the request in-process"):
    #   quote_api.py (R346, commit 1dca4b59: the split rule asks the ready shapes) runs in the launcher (POST .../videos/quote and Create) and in the request check (video_brief prices in-process);
    #   common/templates.py (R393, commit 15538cf5: a template whose shape is not ready on the stage is hidden) runs in capabilities, the launcher and the request check.
    brief = "video_brief"
    owner = {"sf_launcher.py": (LAUNCHER,), "capabilities_api.py": ("capabilities_api",), os.path.join("engine", "handlers", "plan_handler.py"): ("v2_plan",),
             "quote_api.py": (LAUNCHER, brief), os.path.join("common", "templates.py"): ("capabilities_api", LAUNCHER, brief)}
    assert readers == set(owner), f"a new reader of the ready formats: give its function the settings (request_options.py `also`) and name it here: {sorted(readers - set(owner))}"
    for name in sorted({n for names in owner.values() for n in names}):
        assert all(k in _env(template_with_video_upload, name) for k in FORMAT_SETTINGS), name
    for k in FORMAT_SETTINGS:   # and the same values as the launcher's (one source), not just the names
        assert _env(template_with_video_upload, brief)[k] == _env(template_with_video_upload, LAUNCHER)[k], k


def test_the_render_functions_have_the_room_the_copy_of_a_small_original_counts_on(template):
    """engine/recording_source.py copies an original of up to 600 MB to /tmp and keeps 300 MB free beside it: the render functions have 1024 MB there (a larger original is read in ranges)."""
    sys.path.insert(0, os.path.join(ROOT, "lambdas"))
    from engine import recording_source as rs
    for name in ("v2_render_chunk", "v2_render_chunk_hd"):
        fn = _fn(template, name)["Properties"]
        assert fn["EphemeralStorage"]["Size"] == 1024 and rs.FILE_MAX_BYTES + rs.FILE_RESERVE_BYTES <= fn["EphemeralStorage"]["Size"] * rs.MB
