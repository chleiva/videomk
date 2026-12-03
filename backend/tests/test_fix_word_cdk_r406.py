"""R406 on the infrastructure (real synth of the main stack, USD 0, no AWS): the editor's apply function (which serves the fix-a-word op and saves the person's own spelling) gets ONE variable and ONE statement
(Get, Put and Delete of a single item of the library table: no Query, no Scan), and the main stack gets no new resource (it was at 496 of 500). Run with the repo .venv."""
import json

from tests.test_plans_cdk import env, fn, of, statements, synth  # noqa: F401  (synth is a fixture)

FLAGS = dict(deckToVideo="1", imageCatalog="1", socialGoogle="1", socialApple="1", intakeEnabled="1")


def test_the_editor_apply_function_can_save_one_spelling_row_and_nothing_more(synth):  # noqa: F811
    t = synth(**FLAGS)
    assert env(t, "v2_editor_apply")["MEDIA_TABLE"]
    media = [s for s in statements(t, "v2_editor_apply") if "dynamodb:PutItem" in s["actions"] and "Media" in s["resources"]]
    assert len(media) == 1 and sorted(media[0]["actions"]) == ["dynamodb:DeleteItem", "dynamodb:GetItem", "dynamodb:PutItem"]
    for s in statements(t, "v2_editor_apply"):
        if "Media" in s["resources"]:
            assert not {"dynamodb:Query", "dynamodb:Scan", "dynamodb:UpdateItem"} & set(s["actions"]), s


def test_the_gateway_lets_a_word_fix_leave_the_revision_out_and_the_handler_still_requires_it_for_every_other_edit(synth):  # noqa: F811
    t = synth(**FLAGS)
    model = next(v for v in of(t, "AWS::ApiGateway::Model").values() if v["Properties"].get("Name") == "EditRequest")
    assert "required" not in model["Properties"]["Schema"] and "base_rev" in model["Properties"]["Schema"]["properties"]
    assert model["Properties"]["Schema"]["properties"]["ops"]["maxItems"] == 40 and model["Properties"]["Schema"]["properties"]["quote"]["type"] == "boolean"


def test_the_main_stack_has_no_new_resource_for_it(synth):  # noqa: F811
    t = synth(**FLAGS)
    assert len(t["Resources"]) <= 500, len(t["Resources"])
    assert not [k for k in t["Resources"] if "FixWord" in k or "Spelling" in k]
    assert "fix_word" not in json.dumps([v for v in of(t, "AWS::ApiGateway::Resource").values()])
