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
        app = cdk.App(context={"stage": "qa", "engine": "v2", "videoUpload": "1"}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-r314-rec-vu"))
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
