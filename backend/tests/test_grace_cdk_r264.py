"""R264 on the infrastructure (real synth of the main stack): the grace window is STATES of the existing generate workflow served by the existing launcher function, the editor asks that function for the price of an edit by a direct
invoke, and nothing new is a resource: no function, role, table or route (docs/GRACE_CANCEL_EDIT_PRICING_2026-11-30.md section 7)."""
import json

from tests.test_plans_cdk import env, fn, of, statements, synth  # noqa: F401  (synth is a fixture)

FLAGS = dict(deckToVideo="1", imageCatalog="1", socialGoogle="1", socialApple="1", intakeEnabled="1")


def machine(t, name):
    return next(v for v in of(t, "AWS::StepFunctions::StateMachine").values() if v["Properties"].get("StateMachineName") == name)


def test_the_generate_workflow_has_the_grace_states_before_its_entry_when_the_launcher_steps_exist(synth):  # noqa: F811
    t = synth(videoUpload="1")
    text = json.dumps(machine(t, "generate_video_workflow_v2"))
    for state in ("V2Graced?", "V2GraceCheck", "V2GraceWait", "V2GraceDone?", "V2GraceEnded"):
        assert state in text, state
    assert "grace_step" in text
    assert "$.grace_s" in text and "$.grace_wait_s" in text and "$.grace_done" in text and "$.grace_cancelled" in text
    plain = json.dumps(machine(synth(), "generate_video_workflow_v2"))
    assert "V2GraceCheck" not in plain   # no launcher steps on a stack without video upload: no window can be opened there (the launcher only opens one when GRACE_WORKFLOW is set)


def test_the_launcher_knows_when_the_workflow_can_close_a_window_and_how_many_render_chunks_run_at_once(synth):  # noqa: F811
    on, off = env(synth(videoUpload="1"), "VideoGenerationSFLauncher"), env(synth(), "VideoGenerationSFLauncher")
    assert on["GRACE_WORKFLOW"] == "1" and "GRACE_WORKFLOW" not in off
    assert on["RENDER_CONCURRENCY"] == "32" and env(synth(videoUpload="1", renderConcurrency="20"), "VideoGenerationSFLauncher")["RENDER_CONCURRENCY"] == "20"


def test_the_editor_functions_may_invoke_only_the_launcher_for_the_edit_price_and_nothing_else_is_added(synth):  # noqa: F811
    t = synth(**FLAGS)
    for name in ("v2_editor_apply", "v2_editor_get", "v2_edit_failed"):
        assert env(t, name)["EDIT_PRICING_FN"] == "VideoGenerationSFLauncher", name
        inv = [s for s in statements(t, name) if "lambda:InvokeFunction" in s["actions"]]
        assert len(inv) == 1 and inv[0]["actions"] == ["lambda:InvokeFunction"] and "function:VideoGenerationSFLauncher" in inv[0]["resources"], name
    # Two steps of the workflow were given the same single grant on purpose, each to RETURN one paid line that was not delivered (engine_v2.py, the loop under `if launcher_fn_name`):
    #   v2_finalize: R360 (2b7608ed, 1 Dec 2026), edit_op cutout_refund: the person cut-out fell back to the plain panel;
    #   v2_audio:    R365 (b0f3f9ea, 2 Dec 2026), edit_op dub_refund: the second voice could not be made (audio_handler).
    # Exactly these two, exactly one statement each, the launcher only; every other function of the render path still cannot call it.
    launcher_calls = lambda n: [s for s in statements(t, n) if "lambda:InvokeFunction" in s["actions"] and "VideoGenerationSFLauncher" in s["resources"]]   # noqa: E731
    for name in ("v2_finalize", "v2_audio"):
        assert env(t, name)["EDIT_PRICING_FN"] == "VideoGenerationSFLauncher", name
        inv = launcher_calls(name)
        assert len(inv) == 1 and inv[0]["actions"] == ["lambda:InvokeFunction"] and json.loads(inv[0]["resources"]) == json.loads(statements_of_editor(t)), name
    other = [n for n in ("v2_plan", "v2_beat", "v2_timeline", "v2_render_chunk", "v2_render_chunk_hd", "v2_audio", "v2_finalize") if launcher_calls(n)]
    assert other == ["v2_audio", "v2_finalize"]   # the rest of the render path cannot call it
    for n in ("v2_plan", "v2_beat", "v2_timeline", "v2_render_chunk", "v2_render_chunk_hd"):
        assert "EDIT_PRICING_FN" not in env(t, n), n


def statements_of_editor(t):
    """The resource of the editor's one launcher grant (JSON text): the two workflow steps must hold exactly the same single function, nothing wider."""
    return next(s["resources"] for s in statements(t, "v2_editor_apply") if "lambda:InvokeFunction" in s["actions"])


def test_no_function_role_table_or_route_was_added_by_the_grace_window_and_edit_pricing(synth):  # noqa: F811
    t = synth(**FLAGS, deviceProof="1")
    names = {v["Properties"].get("FunctionName") for v in of(t, "AWS::Lambda::Function").values()}
    assert not {n for n in names if n and ("grace" in n.lower() or "edit_price" in n.lower() or "edit_quote" in n.lower())}
    paths = {r["Properties"]["PathPart"] for r in of(t, "AWS::ApiGateway::Resource").values()}
    assert not {p for p in paths if p in ("grace", "quote_edit", "edit_quote", "cancel_preview")} and {"cancel", "resume", "edits"} <= paths     # cancel preview, hold and start ride on the existing routes
    n = len(t["Resources"])
    assert n <= 495, n   # the guard of tests/test_plans_cdk.py: this branch adds none (R262 left 10 under 500 in this configuration; R269 took 4 for the consent routes and 1 for their web preflight)


def test_the_create_and_edit_request_models_declare_the_new_fields(synth):  # noqa: F811
    t = synth(**FLAGS)
    models = {m["Properties"]["Name"]: m["Properties"]["Schema"]["properties"] for m in of(t, "AWS::ApiGateway::Model").values() if m["Properties"].get("Name") in ("GenerateRequest", "EditRequest")}
    assert models["GenerateRequest"]["grace"] == {"type": "boolean"} and models["EditRequest"]["quote"] == {"type": "boolean"} and models["EditRequest"]["price_token"]["maxLength"] == 900
