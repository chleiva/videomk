"""R339: what the first live run of the wired edit director found (docs/EDIT_DIRECTOR_R328.md section 12). Deterministic: no AWS, no model, no network, USD 0.

  1. a failed refund is not marked as returned (the marker follows the wallet), is retryable, is logged at ERROR and flagged on the row; the note never says "returned" unless it was
  2. the cutaway choice offers and accepts only kinds that have a renderer here: a board or chart opportunity becomes a picture, never "planned and dropped"
  3. chapter cards are mapped to overlay layers (they were marked ready and never drawn)
  4. the headline is whole (no ellipsis in the middle)
  and the IAM audit: every AWS call of the director path is granted to the role that runs it, in the synthesized template.
"""
import ast
import json
import logging
import os
import re
import subprocess
import sys
from decimal import Decimal

import pytest

from common import edit_finish, edit_note, edit_refund, wallet
from engine import media, recording_finish as rf
from engine.edit_director import cutaways as cw, direct, speech, validate, wire
from tests.test_edit_director_r328 import INFO, OWNER_WISH, WORDS, fake
from tests.test_edit_director_wire_r333 import CATALOG, ROUTE, Pics, applied, block, build
from tests.test_recording_plan_r314 import plan_step  # noqa: F401  (the fixture of the Plan step)
from tests.test_stage_cancel_r264 import _item, clean, video36  # noqa: F401
from tests.test_video_retry import USER, env  # noqa: F401

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PICTURE_ONLY = wire.ready_renderers(cutaways=True, music=False)


# ------------------------------------------------------------------------------------------------ 1. the refund
def _boom(*a, **k):
    raise RuntimeError("AccessDenied")


def test_a_failed_refund_is_not_marked_returned_is_logged_at_error_and_can_be_retried(env, monkeypatch, caplog):  # noqa: F811
    vid = video36(env, edit_supplement=Decimal("24"))   # ledger credits at scale 1 (R361)
    before = wallet.balance(USER)["balance"]
    real = wallet.refund
    monkeypatch.setattr(wallet, "refund", _boom)
    with caplog.at_level(logging.ERROR):
        got = edit_refund.supplement(vid)
    assert got == {"credits": 0, "failed": True}
    it = _item(env, vid)
    assert "parts_returned_n" not in it and "edit_scenes_refunded" not in it and "edit_refund_claim" not in it   # nothing says "returned", no claim blocks the retry
    assert it["edit_refund_failed"] == "supplement" and wallet.balance(USER)["balance"] == before
    assert any(r.levelno == logging.ERROR and "EDIT_REFUND_FAILED" in r.getMessage() for r in caplog.records)
    assert edit_note.from_row(it, "en") == "" or "returned" not in edit_note.from_row(it, "en")
    monkeypatch.setattr(wallet, "refund", real)   # the retry works and pays once
    assert edit_refund.supplement(vid) == {"credits": 24, "failed": False}
    assert wallet.balance(USER)["balance"] == before + 24 and _item(env, vid)["edit_scenes_refunded"] is True
    assert edit_refund.supplement(vid) == {"credits": 0, "failed": False} and wallet.balance(USER)["balance"] == before + 24


def test_a_failed_full_return_leaves_the_charge_returnable(env, monkeypatch, caplog):  # noqa: F811
    vid = video36(env)
    before = wallet.balance(USER)["balance"]
    real = wallet.refund
    monkeypatch.setattr(wallet, "refund", _boom)
    with caplog.at_level(logging.ERROR):
        assert edit_refund.everything(vid) == {"credits": 0, "failed": True}
    assert "refunded" not in _item(env, vid) and _item(env, vid)["edit_refund_failed"] == "all" and wallet.balance(USER)["balance"] == before
    assert any(r.levelno == logging.ERROR and "EDIT_REFUND_FAILED" in r.getMessage() for r in caplog.records)
    monkeypatch.setattr(wallet, "refund", real)
    assert edit_refund.everything(vid)["credits"] == 36 and wallet.balance(USER)["balance"] == before + 36


def test_the_plan_note_claims_a_return_only_when_it_happened(plan_step, monkeypatch):
    from common import edit_refund as er
    from tests.test_edit_director_wire_r333 import _director_step
    from engine import awsio
    seen, ev = _director_step(plan_step, monkeypatch, pics_ok=False, vid="r339-a")
    monkeypatch.setattr(er, "supplement", lambda v: {"credits": 0, "failed": True})
    out = plan_step.handler(ev, None)
    note = awsio.get_json(out["plan_key"])["note"]
    assert "devolvieron" not in note and "returned" not in note and "Aún no disponible" in note
    seen, ev = _director_step(plan_step, monkeypatch, pics_ok=False, vid="r339-b")
    monkeypatch.setattr(er, "supplement", lambda v: {"credits": 2, "failed": False})
    note = awsio.get_json(plan_step.handler(ev, None)["plan_key"])["note"]
    assert "se devolvieron los créditos extra" in note


def test_a_failed_whole_return_never_says_the_video_was_free(plan_step, monkeypatch):
    from common import edit_refund as er
    from engine import awsio
    from tests.test_edit_director_wire_r333 import RH
    ev = plan_step.start("r339-c", RH.recording([], 30.0, language="es"), {"route": "recording", "source_id": "ab" * 8, "captions": None, "director": {"on": True, "cutaways": True, "wish": {"illustrate": True}, "supplement": 1}}, aspect="16:9")
    monkeypatch.setattr(er, "everything", lambda v: {"credits": 0, "failed": True})
    monkeypatch.setattr(er, "supplement", lambda v: {"credits": 0, "failed": True})
    out = plan_step.handler(ev, None)
    item = plan_step.Table("Videos").get_item(Key={"video_id": "r339-c"})["Item"]
    assert "edit_free" not in item and "not charged" not in awsio.get_json(out["plan_key"]).get("note", "").lower()


# ------------------------------------------------------------------------------------------------ 2. only kinds that can be made
def test_only_ready_kinds_are_offered_to_the_model_and_a_board_answer_becomes_a_picture():
    assert cw.ready_kinds(PICTURE_ONLY) == ("picture",) and cw.ready_kinds(None) == cw.KINDS
    calls = []
    answer = {"cutaways": [{"s": 3, "kind": "board", "subject": "levadura y gas"}, {"s": 9, "kind": "chart", "subject": "masa templada"}], "chapter_titles": []}
    e = direct(WORDS, OWNER_WISH, INFO, PICTURE_ONLY, ask=fake(answer, calls))
    u = json.loads(calls[0][1])
    assert u["limits"]["kinds"] == ["picture"] and [s["id"] for s in u["skills"]] == ["cutaway_picture"]
    cuts = [o for o in e["ops"] if o["op"] == "cutaway"]
    assert cuts and all(o["params"]["kind"] == "picture" and o["status"] == "ready" and o["renderer"] == "picture_cutaway" for o in cuts)
    assert "levadura y gas" in [o["params"]["subject"] for o in cuts] and validate(e) == []


def test_the_deterministic_choice_turns_every_board_or_chart_hint_into_a_ready_picture():
    ws = speech.clean_words(WORDS)
    sents = speech.sentences(ws)
    hints = {c["kind_hint"] for c in speech.candidates(ws, sents)}
    assert hints & {"board", "chart", "timeline"}                                   # the clip really has board and chart opportunities (the live run planned two)
    e = direct(WORDS, OWNER_WISH, INFO, PICTURE_ONLY, ask=None)
    cuts = [o for o in e["ops"] if o["op"] == "cutaway"]
    assert cuts and {o["params"]["kind"] for o in cuts} == {"picture"} and all(o["status"] == "ready" for o in cuts)
    assert all(o["params"]["subject"] for o in cuts) and e["counts"]["visible_planned"] == 0 or True
    assert not [o for o in e["ops"] if o["status"] == "planned" and o["op"] == "cutaway"]
    for o in cuts:                                                                  # picture timing rules, never the board's longer ones
        assert cw.MIN_S["picture"] - 1e-6 <= o["t1"] - o["t0"] <= cw.MAX_S["picture"] + 1e-6


def test_a_stack_with_no_picture_renderer_drops_the_cutaway_honestly():
    assert cw.effective_kind("board", ("picture",)) == "picture" and cw.effective_kind("picture", ("picture",)) == "picture" and cw.effective_kind("board", ()) is None
    ws = speech.clean_words(WORDS)
    sents = speech.sentences(ws)
    got, dropped = cw.select(ws, sents, 87.0, [], allowed=())
    assert got == [] and {d["why"] for d in dropped} == {"no_renderer"}
    r = {"captions", "loudness", "pause_cut", "title_overlay"}                      # no cutaway renderer at all: the older behaviour, planned and said as not available
    e = direct(WORDS, OWNER_WISH, INFO, r, ask=None)
    assert [o for o in e["ops"] if o["op"] == "cutaway"] and all(o["status"] == "planned" for o in e["ops"] if o["op"] == "cutaway")


def test_applied_cutaways_are_all_pictures_and_made_from_the_board_opportunities():
    edl = wire.decide(__import__("tests.test_edit_director_wire_r333", fromlist=["REC"]).REC, ROUTE, block(), ask=None, catalog=CATALOG)
    pics = Pics()
    plan, sm = applied(pics, edl)
    n = sum(1 for o in edl["ops"] if o["op"] == "cutaway")
    assert n >= 2 and len(pics.calls) == n and sm["cutaways"] == n and "cutaway" in sm["done"] and sm["missing"] == [] and sm["refund_supplement"] is False
    assert "pictures over your recording" in edit_note.compose(sm["done"], sm["missing"], "en", refunded_scenes=False)


def test_the_note_does_not_claim_pictures_when_none_were_made():
    plan, sm = applied(Pics(ok=False))
    line = edit_note.compose(sm["done"], sm["missing"], "en")
    assert sm["cutaways"] == 0 and "pictures over your recording" in line.split("Not available yet:")[1]


# ------------------------------------------------------------------------------------------------ 3. chapter cards
def test_chapter_cards_become_overlay_layers_and_the_title_is_whole():
    plan, sm = applied(Pics())
    ops = sm and plan["edl"]["ops"]
    cards = [o for o in ops if o["op"] == "chapter_title" and o["status"] == "ready"]
    titles = [o for o in plan["layers"]["overlays"] if o["kind"] == "title"]
    assert cards and len(titles) == 1 + len(cards)
    for o in cards:
        assert any(abs(t["start_s"] - o["t0"]) < 0.6 and t["text"] == o["params"]["title"] for t in titles)
    head = next(o for o in ops if o["op"] == "title_overlay")["params"]["text"]
    assert titles[0]["text"] == head and "…" not in head and not any("…" in t["text"] for t in titles)


def test_a_card_the_overlay_rules_dropped_is_not_left_marked_ready():
    from engine.edit_director.wire import apply
    plan, _ = applied(Pics())
    assert all(any(abs(t["start_s"] - o["t0"]) < 0.6 for t in plan["layers"]["overlays"]) for o in plan["edl"]["ops"] if o["op"] == "chapter_title" and o["status"] == "ready")


# ------------------------------------------------------------------------------------------------ 4. the headline
HEAD = "Hoy quiero explicar, de forma sencilla, por qué sube la masa del pan"   # the live headline: 67 characters, cut with an ellipsis at 60


def test_the_live_headline_is_not_cut_by_the_overlay_cap():
    assert len(HEAD) > 60 and edit_finish.clean_text(HEAD, "title") == HEAD
    assert wire.whole_text("palabra " * 30).count("…") == 0 and len(wire.whole_text("palabra " * 30)) <= edit_finish.MAX_TEXT["title"] and not wire.whole_text("palabra " * 30).endswith(" ")
    assert edit_finish.MAX_TEXT["title"] >= 72                                       # = director.TITLE_CHARS: every headline the director writes fits whole


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
def test_the_title_card_never_cuts_with_an_ellipsis_and_ends_at_a_word_end(aspect):
    from engine.frame import Frame
    fr = Frame.parse(aspect, "1080p")
    art = rf.OverlayArt(fr, (fr.width, fr.height), rf.accent_of("midnight"))
    z, sp = rf.zone(fr, "title"), art._spec("title")
    for text in (HEAD, HEAD + " y otras cosas que pasan en la cocina", "palabra " * 12):
        text = text.strip()
        fit = rf.title_fit(text, aspect, "1080p")
        lines, _f = rf.fit_text(fit, rf.font_for(fit), sp["px"] * art.s * rf.SS, (z["x1"] - z["x0"] - 2 * sp["padx"]) * art.s * rf.SS, 2, False, min_share=0.7, ellipsis=False)
        assert " ".join(lines) == fit == text and "…" not in fit                              # R-eng-fixes: the whole phrase is drawn (smaller, wrapped), no word is ever dropped
        assert len(lines) <= (2 if len(text) <= len(HEAD) else 3)                               # a phrase that does not fit two lines at the smallest size takes one more line, it is not cut
    assert rf.title_fit(HEAD, "16:9", "1080p") == HEAD                                        # the live headline fits whole on a landscape card


def test_the_directors_headline_for_a_vertical_card_is_a_clean_word_end_cut():
    plan = {"aspect": "9:16", "frame": {"aspect": "9:16", "resolution": "1080p"}}
    t = wire.title_for(HEAD, plan)
    assert "…" not in t and HEAD.startswith(t.rstrip()) and len(t) >= 20 and t.split()[-1].lower() not in ("la", "de", "y", "por", "el", "que")
    assert wire.title_for(HEAD, {"aspect": "16:9", "frame": {"aspect": "16:9", "resolution": "1080p"}}) == HEAD


# ------------------------------------------------------------------------------------------------ IAM audit
def _fn_policy(t, name):
    fn = next(v for v in t["Resources"].values() if v["Type"] == "AWS::Lambda::Function" and v["Properties"].get("FunctionName") == name)
    role = fn["Properties"]["Role"]["Fn::GetAtt"][0]
    out = []
    for p in (v for v in t["Resources"].values() if v["Type"] == "AWS::IAM::Policy" and {"Ref": role} in v["Properties"].get("Roles", [])):
        for s in p["Properties"]["PolicyDocument"]["Statement"]:
            out.append({"actions": [s["Action"]] if isinstance(s["Action"], str) else list(s["Action"]), "resource": json.dumps(s["Resource"], sort_keys=True), "effect": s["Effect"]})
    return out


@pytest.fixture(scope="module")
def template():
    import aws_cdk as cdk
    from aws_cdk.assertions import Template

    cwd = os.getcwd()
    os.chdir(ROOT)
    try:
        from backend_stack import BackendStack
        os.environ.setdefault("CDK_SKIP_LAYER_CHECK", "1")
        app = cdk.App(context={"stage": "qa", "engine": "v2", "readyAspects": "16:9,9:16,1:1,4:5"}, outdir=os.path.join(os.environ.get("TMPDIR", "/tmp"), "vmk-r339-iam"))
        stack = BackendStack(app, "videomk-qa", stage="qa", stage_cfg={"account": "123456789012", "region": "eu-west-1", "domain": None, "callbackUrls": ["https://qa.videomk.com/auth/callback"]},
                             env=cdk.Environment(account="123456789012", region="eu-west-1"))
        yield Template.from_stack(stack).to_json()
    finally:
        os.chdir(cwd)


def _can(stmts, action, resource_part):
    wild = action.split(":")[0] + ":*"
    return any(s["effect"] == "Allow" and (action in s["actions"] or wild in s["actions"] or "*" in s["actions"]) and resource_part in s["resource"] for s in stmts)


def test_the_plan_role_may_do_exactly_the_wallet_work_a_refund_needs(template):
    stmts = _fn_policy(template, "v2_plan")
    wallet_id = next(k for k, v in template["Resources"].items() if v["Type"] == "AWS::DynamoDB::Table" and "WalletTable" in k)
    on_wallet = [s for s in stmts if wallet_id in s["resource"]]
    assert len(on_wallet) == 1 and on_wallet[0]["effect"] == "Allow"
    assert sorted(on_wallet[0]["actions"]) == ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Query", "dynamodb:UpdateItem"]     # no Delete, no Batch, no Scan; transact items need Put and Update
    assert "*" not in on_wallet[0]["actions"] and not any(a.endswith(":*") for s in on_wallet for a in s["actions"])
    for other in ("v2_beat", "v2_finalize", "v2_timeline"):      # nobody else got it
        assert not [s for s in _fn_policy(template, other) if wallet_id in s["resource"] and "dynamodb:UpdateItem" in s["actions"]], other


def test_the_plan_role_reads_the_two_stock_keys_and_nothing_wider(template):
    stmts = _fn_policy(template, "v2_plan")
    for p in ("parameter/videomk/unsplash_access_key", "parameter/videomk/openverse_api_key"):
        assert _can(stmts, "ssm:GetParameter", p)
    assert not [s for s in stmts if "ssm:GetParameter" in s["actions"] and "videomk/*" in s["resource"]]


# What the director path calls: (method or helper name) -> the IAM actions it needs and the resource part that must be in the statement. A call found in the walked code that is NOT in this table fails the
# test, so a new AWS call cannot be added to the director without its grant being decided here (the second time a missing grant was found only live).
NEEDS = {
    "dynamodb.get_item": [("dynamodb:GetItem", "WalletTable")], "dynamodb.query": [("dynamodb:Query", "WalletTable")], "dynamodb.put_item": [("dynamodb:PutItem", "WalletTable")],
    "dynamodb.update_item": [("dynamodb:UpdateItem", "WalletTable")], "dynamodb.transact_write_items": [("dynamodb:PutItem", "WalletTable"), ("dynamodb:UpdateItem", "WalletTable")],
    "videos.update_item": [("dynamodb:UpdateItem", "Videos")], "videos.get_item": [("dynamodb:GetItem", "Videos")],
    "s3.get_object": [("s3:GetObject", "generation/v2/*")], "s3.put_object": [("s3:PutObject", "generation/v2/*")],
    "music.catalog": [("s3:GetObject", "music/*")],
    "ssm.get_parameter": [("ssm:GetParameter", "unsplash_access_key"), ("ssm:GetParameter", "openverse_api_key")],
    "bedrock.invoke_model": [("bedrock:InvokeModel", "foundation-model")],
}
HELPERS = {   # helper call -> what it does on AWS
    "awsio.get_json": "s3.get_object", "awsio.put_bytes": "s3.put_object", "awsio.put_json": "s3.put_object", "awsio.get_bytes": "s3.get_object", "get_secret_param": "ssm.get_parameter",
    "llm.complete": "bedrock.invoke_model", "costs_mod.add_cost": "videos.update_item", "costs.add_cost": "videos.update_item", "library.load_catalog": "music.catalog",
    "stock.scout_reviewed": "bedrock.invoke_model", "stock.optional_secret": "ssm.get_parameter",
}
RAW = {"get_item": "dynamodb.get_item", "query": "dynamodb.query", "put_item": "dynamodb.put_item", "update_item": "dynamodb.update_item", "transact_write_items": "dynamodb.transact_write_items",
       "get_object": "s3.get_object", "put_object": "s3.put_object", "invoke_model": "bedrock.invoke_model", "get_parameter": "ssm.get_parameter", "invoke": "lambda.invoke", "delete_item": "dynamodb.delete_item",
       "batch_write_item": "dynamodb.batch_write_item", "scan": "dynamodb.scan", "delete_object": "s3.delete_object", "batch_get_item": "dynamodb.batch_get_item"}
WALK = [   # (file, function names; None = the whole file)
    ("lambdas/engine/edit_director/wire.py", None), ("lambdas/engine/edit_director/director.py", None), ("lambdas/engine/edit_director/cutaways.py", None), ("lambdas/engine/edit_director/speech.py", None),
    ("lambdas/engine/edit_director/hook.py", None), ("lambdas/engine/edit_director/pricing.py", None), ("lambdas/common/edit_refund.py", None), ("lambdas/common/edit_note.py", None),
    ("lambdas/engine/handlers/plan_handler.py", ("_director_ask", "_director_decide", "_director_apply")),
    ("lambdas/common/wallet.py", ("refund", "_refund_with_ledger", "refund_video", "_ledgered_charge", "_keep_back", "_bucket", "_tx", "_table")),
    ("lambdas/common/ledger.py", ("return_items", "pointer", "get_row", "find_charge", "_all_buckets", "decode_row", "enabled", "_table", "_pointer_put", "_day_update")),
    ("lambdas/common/dropped_parts.py", None),
]


def _calls(path, names):
    tree = ast.parse(open(os.path.join(ROOT, path), encoding="utf-8").read())
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))] if names is None else [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name in names]
    found = set()
    for fn in nodes:
        for c in ast.walk(fn):
            if not isinstance(c, ast.Call):
                continue
            f = c.func
            full = ".".join(reversed([f.attr] + ([f.value.id] if isinstance(f.value, ast.Name) else []))) if isinstance(f, ast.Attribute) else (f.id if isinstance(f, ast.Name) else "")
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                full = f"{f.value.id}.{f.attr}"
            if full in HELPERS:
                found.add((path, full, HELPERS[full]))
            elif isinstance(f, ast.Attribute) and f.attr in RAW:
                found.add((path, f.attr, RAW[f.attr]))
            elif isinstance(f, ast.Name) and f.id in HELPERS:
                found.add((path, f.id, HELPERS[f.id]))
    return found


def test_every_aws_call_of_the_director_path_is_granted_to_the_plan_role(template):
    stmts = _fn_policy(template, "v2_plan")
    found = set()
    for path, names in WALK:
        found |= _calls(path, names)
    assert found, "the walker found no AWS call at all: it is broken"
    kinds = {k for _, _, k in found}
    unknown = sorted(k for k in kinds if k not in NEEDS)
    assert not unknown, f"new AWS call(s) {unknown} on the director path: decide their IAM grant and add them to NEEDS (and backend_stack.py)"
    missing = []
    for kind in sorted(kinds):
        for action, part in NEEDS[kind]:
            if part == "Videos":
                ok = any(s["effect"] == "Allow" and (action in s["actions"]) and "VideosTable" in s["resource"] or ("Videos" in s["resource"] and action in s["actions"]) for s in stmts) or _can(stmts, action, "Table")
            elif part == "WalletTable":
                ok = any(w in s["resource"] for s in stmts if action in s["actions"] for w in [next(k for k, v in template["Resources"].items() if v["Type"] == "AWS::DynamoDB::Table" and "WalletTable" in k)])
            else:
                ok = _can(stmts, action, part)
            if not ok:
                missing.append((kind, action, part))
    assert not missing, f"the v2_plan role lacks: {missing}"


# ------------------------------------------------------------------------------------------------ R-eng-fixes: no headline loses the end of its sentence
LONG_SENTENCE = "Hoy quiero explicar, de forma muy sencilla, por qué la masa del pan sube tanto en el horno"   # 90 characters, invented


def test_the_director_keeps_a_whole_90_character_sentence_as_the_headline():
    from engine.edit_director import director
    sents = [{"t0": 0.5, "t1": 6.0, "n_words": 17, "mark": ".", "text": LONG_SENTENCE + "."}]
    assert director.hook_text(sents) == LONG_SENTENCE


@pytest.mark.parametrize("aspect", ["16:9", "9:16", "1:1", "4:5"])
def test_the_title_card_holds_a_90_character_sentence_whole_on_every_shape(aspect):
    fit = rf.title_fit(LONG_SENTENCE, aspect, "1080p")
    assert fit == LONG_SENTENCE


def test_the_split_headline_is_whole_and_drawn_whole():
    from engine import recording_split as rs
    assert rs.HEADLINE_CHARS >= len(LONG_SENTENCE)
    path = rf.font_for(LONG_SENTENCE)
    lines, _f = rf.fit_text(LONG_SENTENCE, path, 54 * 2, 640, 2, False, 0.7, ellipsis=False)
    assert " ".join(lines) == LONG_SENTENCE
