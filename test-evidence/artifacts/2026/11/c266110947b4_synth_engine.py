import sys, json, importlib.util, os
sys.path.insert(0, "/tmp/vmk-r196b/backend")
import aws_cdk as cdk
from aws_cdk import assertions, aws_lambda as _lambda, aws_dynamodb as ddb, Stack, Duration
def build(modpath, name):
    spec = importlib.util.spec_from_file_location(name, modpath); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    app = cdk.App(); st = Stack(app, "T", env=cdk.Environment(account="123456789012", region="eu-west-1"))
    def make_fn(cid, nm, handler, *, timeout, memory=256, env=None, layers=None, ephemeral_mb=None):
        return _lambda.Function(st, cid, function_name=nm, runtime=_lambda.Runtime.PYTHON_3_12, handler=handler, code=_lambda.Code.from_inline("x"), timeout=timeout)
    vt = ddb.Table(st, "V", partition_key=ddb.Attribute(name="video_id", type=ddb.AttributeType.STRING))
    ut = ddb.Table(st, "U", partition_key=ddb.Attribute(name="user_id", type=ddb.AttributeType.STRING))
    mf = _lambda.Function(st, "MF", runtime=_lambda.Runtime.PYTHON_3_12, handler="x.y", code=_lambda.Code.from_inline("x"))
    mr = _lambda.Function(st, "MR", runtime=_lambda.Runtime.PYTHON_3_12, handler="x.y", code=_lambda.Code.from_inline("x"))
    layer = _lambda.LayerVersion(st, "L", code=_lambda.Code.from_asset("/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/layerdir"))
    m.EngineV2(st, "E", make_fn=make_fn, engine_layer=layer, videos_table=vt, assets_bucket="b", mark_failed_fn=mf, mark_rejected_fn=mr, usage_table=ut, env={}, account="123456789012", region="eu-west-1", recovery=True)
    t = assertions.Template.from_stack(st)
    tj = t.to_json()
    n = len(tj["Resources"])
    sm = [r for r in tj["Resources"].values() if r["Type"] == "AWS::StepFunctions::StateMachine"]
    return n, sm
n0, sm0 = build(sys.argv[1], "old"); n1, sm1 = build("/tmp/vmk-r196b/backend/engine_v2.py", "new")
print("resources old/new:", n0, n1)
def defn(sm):
    d = sm["Properties"]["DefinitionString"]
    return json.dumps(d) if not isinstance(d, str) else d
for label, sm in (("old", sm0), ("new", sm1)):
    txt = defn(sm[0]); print(label, "Gate?/Replan/Done occurrences:", txt.count("V2Gate?"), txt.count("V2Replan"), txt.count("V2Done"))
import re
d = defn(sm1[0])
# the definition is an Fn::Join; flatten the strings
def flat(x):
    if isinstance(x, str): return x
    if isinstance(x, dict) and "Fn::Join" in x: return "".join(flat(i) if not isinstance(i, dict) or "Fn::Join" in i else "<REF>" for i in x["Fn::Join"][1])
    if isinstance(x, list): return "".join(flat(i) for i in x)
    return "<REF>"
txt = flat(sm1[0]["Properties"]["DefinitionString"])
j = json.loads(txt.replace("<REF>", "arn:x"))
print(json.dumps(j["States"]["V2Gate?"], indent=1)[:900]); print(json.dumps(j["States"]["V2Replan"])[:400]); print(j["States"]["V2Finalize"].get("Next"), j["States"]["V2Finalize"].get("End"))
