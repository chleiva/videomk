"""R406, "fix a word" (engine/fix_word.py, engine/handlers/editor_apply.py op `fix_word`, common/my_spellings.py, common/pricing.edit_price; docs/FIX_A_WORD_R406.md).

Everything is invented: a Spanish recording plan whose speech recogniser wrote "Matías" for the invented name "Mattia", and a beat plan of an invented video. No model, no speech, no render, no network; moto for the
tables and the bucket. The paid steps (speech, re-planning, the person cut-out) are proved NOT to be touched by checking that nothing in the plan that drives them changed.
"""
import copy
import json
import os

import boto3
import pytest

from common import deletion, edit_pricing, library as lib, my_spellings, plans, pricing, wallet
from engine import edit_gate, fix_word, plan as plan_mod
from engine import recording_plan as rp
from engine.handlers import edit_failed_handler, editor_apply
from tests.tests_helpers import PLAN_WITH_IMAGE

HERE = os.path.dirname(__file__)
REC = json.load(open(os.path.join(HERE, "fixtures", "edit_director", "recording_bread_es.json"), encoding="utf-8"))
USER, VID = "11111111-2222-3333-4444-555555555555", "vid1"


def rec_plan(aspect_layout="split_left", name="Matías"):
    r = copy.deepcopy(REC)
    r["screened"] = True
    r["source"] = {**r["source"], "item": "x", "s3": {"bucket": "b", "key": "k"}, "rotation": 0}
    for w in r["words"]:
        if w[2].lower().strip(".,") in ("masa", "pan"):
            w[2] = w[2].replace("masa", name).replace("pan", name)
    plan, _ = rp.build_many([r], captions="source", layout=aspect_layout)
    return plan


def beat_plan(name="Matías"):
    plan = copy.deepcopy(PLAN_WITH_IMAGE)
    plan.update({"language": "es", "tts": {"provider": "polly", "voice": "Lucia", "engine": "generative", "region": "us-west-2"}, "voices": {"narrator": "Lucia"}, "captions": True})
    for i, b in enumerate(plan["beats"]):
        b["id"] = f"{i + 1:08x}"
    plan["beats"][0]["narration"] = f"Hoy conocemos a {name}, que tiene tres años y adora las nubes grandes del cielo."
    plan["beats"][1]["narration"] = f"Cuando {name} mira arriba, la luz se dobla dentro de cada gota de lluvia."
    plan["title"] = f"Preguntas a {name}"
    return plan


def texts(node, out=None):
    """Every string of a structure (to check what is left)."""
    out = [] if out is None else out
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, list):
        [texts(v, out) for v in node]
    elif isinstance(node, dict):
        [texts(v, out) for v in node.values()]
    return out


# ======================================================================================= the typed words
@pytest.mark.parametrize("text,ok", [("Mattia", True), ("Matías", True), ("Jean-Luc", True), ("O'Brien", True), ("St. John", True), ("Zoë 2", True), ("  Ana   María ", True)])
def test_clean_term_accepts_names(text, ok):
    assert fix_word.clean_term(text) == " ".join(text.split())


@pytest.mark.parametrize("text,code", [
    ("<b>x</b>", "fix_word_bad_text"), ("Mat%{eval}", "fix_word_bad_text"), ("a:b", "fix_word_bad_text"), ("a\\nb", "fix_word_bad_text"), ("\x00ab", "fix_word_bad_text"), ("a/b", "fix_word_bad_text"),
    ("a;b", "fix_word_bad_text"), ("'quoted'", "fix_word_bad_text"), ("\"x\"", "fix_word_bad_text"), ("http", "fix_word_bad_text"), ("a..b", "fix_word_bad_text"), ("", "fix_word_bad_text"), ("   ", "fix_word_bad_text"),
    ("123", "fix_word_bad_text"), ("a" * 41, "fix_word_too_long_text"), ("$(x)", "fix_word_bad_text"), ("a&b", "fix_word_bad_text"), ("a_b", "fix_word_bad_text"),
])
def test_clean_term_refuses_markup_escapes_and_length(text, code):
    with pytest.raises(fix_word.FixWordError) as e:
        fix_word.clean_term(text)
    assert e.value.code == code


def test_clean_term_refuses_what_a_prompt_would_be_stopped_for_and_non_text(monkeypatch):
    from common import safety
    real = safety.screen   # owner order 4 Dec 2026: no harmful term in the repository; an opaque token that the patched screen stops
    monkeypatch.setattr(safety, "screen", lambda t: "weapons_drugs" if "zzblockedtermzz" in (t or "") else real(t))
    with pytest.raises(fix_word.FixWordError) as e:
        fix_word.clean_term("zzblockedtermzz")
    assert e.value.code == "fix_word_blocked"
    for bad in (None, 5, ["a"], {"a": 1}, True):
        with pytest.raises(fix_word.FixWordError):
            fix_word.clean_term(bad)


# ======================================================================================= one string
def test_replace_is_accent_and_case_insensitive_and_keeps_capitals():
    assert fix_word.replace_text("Preguntas a Matías", "Matías", "Mattia") == ("Preguntas a Mattia", 1)
    assert fix_word.replace_text("matias dijo", "Matías", "Mattia") == ("Mattia dijo", 1)
    assert fix_word.replace_text("MATÍAS GRITÓ", "Matías", "Mattia") == ("MATTIA GRITÓ", 1)
    assert fix_word.replace_text("Matias, Matías y MATIAS.", "matias", "Mattia") == ("Mattia, Mattia y MATTIA.", 3)
    assert fix_word.replace_text("Matías's toy", "Matías", "Mattia") == ("Mattia's toy", 1)
    assert fix_word.replace_text("Matías-Luis", "Matías", "Mattia") == ("Mattia-Luis", 1)
    # the right text is exactly as typed (lower case stays when the person typed lower case)
    assert fix_word.replace_text("Hola Matías", "Matías", "mattia")[0] == "Hola mattia"
    # a decomposed accent (e + combining mark) is the same word
    assert fix_word.replace_text("Matías", "Matías", "Mattia") == ("Mattia", 1)


def test_replace_only_whole_words():
    for text in ("Matíasito", "tuMatías", "Matiasa", "amatias", "Mat", "Matí as", "Matías2"):
        new, n = fix_word.replace_text(text, "Matías", "Mattia")
        assert n == 0 and new is text
    assert fix_word.replace_text("Mat", "Mat", "Mattia") == ("Mattia", 1)
    assert fix_word.replace_text("Mattias", "Matías", "Mattia")[1] == 0                                                   # another word, not an accent slip
    assert fix_word.replace_text("Ana María y ana maría", "Ana María", "Anna Maria") == ("Anna Maria y Anna Maria", 2)  # a phrase of two words


def test_replace_words_rows_keeps_punctuation_and_times():
    rows = [[1.0, 1.4, "Matías,", "S1"], [1.5, 1.9, "dijo", "S1"], [2.0, 2.4, "MATÍAS.", "S2"]]
    new, n = fix_word.replace_words(rows, "Matías", "Mattia")
    assert n == 2 and new == [[1.0, 1.4, "Mattia,", "S1"], [1.5, 1.9, "dijo", "S1"], [2.0, 2.4, "MATTIA.", "S2"]] and rows[0][2] == "Matías,"
    doc, fixes = fix_word.replace_words_doc({"language": "es", "words": rows}, [("Matías", "Mattia")])
    assert [f["reason"] for f in fixes] == ["saved", "saved"] and doc["words"][0][2] == "Mattia," and doc["language"] == "es"
    same, none = fix_word.replace_words_doc({"words": [[0, 1, "hola", "S1"]]}, [("Matías", "Mattia")])
    assert none == [] and same["words"] == [[0, 1, "hola", "S1"]]


# ======================================================================================= a recording-led plan
def test_a_recording_plan_changes_text_and_nothing_else():
    plan = rec_plan()
    assert any("Matías" in t for t in texts(plan))
    before = copy.deepcopy(plan)
    new, rep = fix_word.apply(plan, "Matías", "Mattia")
    assert plan == before                                                                                                # the input is never changed
    assert rep["kind"] == "recording" and rep["total"] == sum(rep["places"].values()) and set(rep["places"]) <= {"captions", "board", "titles"} and rep["places"]["captions"] >= 1 and rep["places"]["board"] >= 1
    left = [t for t in texts({k: v for k, v in new.items() if k not in ("fix_words",)}) if "Mat" in t and "Matt" not in t]
    assert [t for t in left if "Matías" in t] == [b["props"]["items"][1]["say"] for b in new["layers"]["split"]["boards"][:1]]   # only the board item's spoken `say` word keeps the recogniser's spelling
    # structure that drives the paid, slow steps is byte-identical: sources (the recording), spine (the cut), times of captions and boards, the cutout, look, side, ids
    for key in ("sources", "spine", "duration", "aspect", "layout", "language", "kind", "planner", "framing"):
        assert new.get(key) == plan.get(key)
    assert [(c["t0"], c["t1"]) for c in new["layers"]["captions"]["cues"]] == [(c["t0"], c["t1"]) for c in plan["layers"]["captions"]["cues"]]
    assert [(b["t0"], b["t1"], [i["id"] for i in b["props"]["items"]], b["props"]["cues"]) for b in new["layers"]["split"]["boards"]] == [(b["t0"], b["t1"], [i["id"] for i in b["props"]["items"]], b["props"]["cues"]) for b in plan["layers"]["split"]["boards"]]
    assert rp.validate(new) == []
    assert new["fix_words"] == [{"wrong": "Matías", "right": "Mattia"}]
    # the karaoke word rows follow their cue
    for c in new["layers"]["captions"]["cues"]:
        assert ("Mattia" in c["text"]) == any("Mattia" in w[0] for w in c["words"])


def test_a_word_that_is_not_there_or_is_unchanged_is_refused():
    plan = rec_plan()
    with pytest.raises(fix_word.FixWordError) as e:
        fix_word.apply(plan, "Zorro", "Mattia")
    assert e.value.code == "fix_word_not_found"
    with pytest.raises(fix_word.FixWordError) as e:
        fix_word.apply(plan, "Matías", "Matías")
    assert e.value.code == "fix_word_same"
    with pytest.raises(fix_word.FixWordError) as e:
        fix_word.apply(plan, "Matías", "<script>")
    assert e.value.code == "fix_word_bad_text"


def test_the_translated_voice_is_not_touched_and_the_report_says_so():
    plan = rec_plan()
    plan["layers"]["dub"] = {"language": "en", "segments": [{"t0": 1.0, "t1": 3.0, "text": "Matías is here"}]}
    new, rep = fix_word.apply(plan, "Matías", "Mattia")
    assert new["layers"]["dub"] == plan["layers"]["dub"] and rep["dub_skipped"] == 1 and rep["warnings"] == ["dub_not_changed"]


def test_a_long_new_name_that_does_not_fit_is_reported_not_squeezed():
    plan = rec_plan()
    long_name = "Maximiliano Alejandro Fernandez Garcia"
    with pytest.raises(fix_word.FixWordError) as e:
        fix_word.apply(plan, "Matías", long_name)
    assert e.value.code == "fix_word_too_long" and e.value.data["overflow"]
    # a name of a similar length fits everywhere
    new, rep = fix_word.apply(plan, "Matías", "Gianfranco")
    assert rp.validate(new) == [] and rep["total"] >= 1


def test_ids_keys_and_picture_names_are_never_text():
    plan = rec_plan()
    plan["sources"][0]["s3"]["key"] = "v/u/matias/original.mp4"
    plan["layers"]["split"]["boards"][0]["props"]["items"][2]["draw"] = "matias"
    new, _ = fix_word.apply(plan, "matias", "Mattia")
    assert new["sources"][0]["s3"]["key"] == "v/u/matias/original.mp4"
    assert new["layers"]["split"]["boards"][0]["props"]["items"][2]["draw"] == "matias"


def test_undo_goes_back_to_the_plan_the_fix_started_from():
    plan = rec_plan()
    new, _ = fix_word.apply(plan, "Matías", "Mattia")
    fix_word.with_from_rev(new, 1)
    assert fix_word.undo_source(new) == 1
    back = fix_word.undone(plan, new)
    assert back == plan and "fix_words" not in back
    with pytest.raises(fix_word.FixWordError) as e:
        fix_word.undo_source(plan)
    assert e.value.code == "fix_word_nothing_to_undo"
    twice, _ = fix_word.apply(fix_word.with_from_rev(new, 1), "Mattia", "Matteo")
    fix_word.with_from_rev(twice, 2)
    assert fix_word.undo_source(twice) == 2 and fix_word.undone(new, twice)["fix_words"] == new["fix_words"]


def test_a_real_saved_qa_plan_with_extra_layers_and_a_person_cutout_changes_only_text():
    """The saved plan of the golden lightboard video (made on QA by the throwaway user, invented words: "Hi, I am Sam"). It carries layers a hand-built plan does not (voice_polish) and the person cut-out."""
    plan = json.load(open(os.path.join(HERE, "fixtures", "fix_word", "lightboard_qa_plan_r1.json"), encoding="utf-8"))
    new, rep = fix_word.apply(plan, "Sam", "Samuel")
    assert rep["places"]["captions"] == 1 and rep["places"]["titles"] >= 2 and rep["total"] >= 3
    assert new["title"] == "Hi, I am Samuel" and new["layers"]["split"]["headline"] == "Hi, I am Samuel" and new["layers"]["captions"]["cues"][0]["text"] == "Hi, I am Samuel."
    assert new["layers"]["voice_polish"] == plan["layers"]["voice_polish"] and new["layers"]["split"]["cutout"] == "person" and new["sources"] == plan["sources"] and new["spine"] == plan["spine"]
    assert [(b["t0"], b["t1"], b["props"]["cues"]) for b in new["layers"]["split"]["boards"]] == [(b["t0"], b["t1"], b["props"]["cues"]) for b in plan["layers"]["split"]["boards"]]
    # the same text in a different word (Samuel is not Sam) is not touched again, and a second fix chains
    again, rep2 = fix_word.apply(new, "Samuel", "Sam")
    assert again["title"] == "Hi, I am Sam" and len(again["fix_words"]) == 2 and rep2["places"]["captions"] == 1
    # "yeast" is a board label of this video: the board text changes, the pen timing does not
    new2, rep3 = fix_word.apply(plan, "yeast", "Levadura")
    assert rep3["places"]["board"] >= 1 and rep3["places"]["captions"] >= 1 and any(i.get("write") == "Levadura" for b in new2["layers"]["split"]["boards"] for i in b["props"]["items"])


# ======================================================================================= a beat plan (a voice made it)
def test_a_beat_plan_changes_narration_title_and_cards_and_the_voice_is_asked_again_for_those_lines_only():
    plan = beat_plan()
    plan["beats"][1]["scene"] = {"type": "bullets", "props": {"heading": "Todo sobre Matías", "items": ["Matías mira", "las nubes bajan"]}}
    plan["say"] = {"Matías": "Matías con acento", "Otra": "otra"}
    new, rep = fix_word.apply(plan, "Matías", "Mattia")
    assert rep["kind"] == "beats" and rep["places"].get("narration") == 2 and rep["places"].get("cards") == 2 and rep["places"].get("titles") == 1 and rep["spoken_same"] is False
    assert "Mattia" in new["beats"][0]["narration"] and new["title"] == "Preguntas a Mattia" and new["beats"][1]["scene"]["props"]["heading"] == "Todo sobre Mattia"
    assert new["say"] == {"Otra": "otra"}                                                                                 # a respelling kept for the OLD spelling is dropped: the voice reads the right word
    assert [b["id"] for b in new["beats"]] == [b["id"] for b in plan["beats"]]
    # the voice is asked again only for the lines that changed
    changed = [b["id"] for b, o in zip(new["beats"], plan["beats"]) if plan_mod.tts_hash(new, b) != plan_mod.tts_hash(plan, o)]
    assert changed == [plan["beats"][0]["id"], plan["beats"][1]["id"]] and all(plan_mod.tts_hash(new, b) == plan_mod.tts_hash(plan, o) for b, o in list(zip(new["beats"], plan["beats"]))[2:])


def test_a_change_of_capitals_only_sounds_the_same_and_keeps_the_audio(aws, monkeypatch):
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    boto3.client("s3", region_name="us-west-2").create_bucket(Bucket="videomk.com", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    from engine import awsio
    plan = beat_plan(name="mattia")
    old_hash = plan_mod.tts_hash(plan, plan["beats"][0])
    awsio.put_bytes_meta(f"generation/v2/{VID}/audio/{old_hash}.wav", b"RIFFxxxx", "audio/wav", {"duration": "4.5"})
    awsio.put_bytes_meta(f"generation/v2/{VID}/audio/{plan_mod.tts_hash(plan, plan['beats'][1])}.wav", b"RIFFyyyy", "audio/wav", {"duration": "3.5"})
    new, rep = fix_word.apply(plan, "mattia", "Mattia")
    assert rep["spoken_same"] is True
    kept = editor_apply._keep_audio(plan, new, set(rep["beats"]), f"generation/v2/{VID}/")
    nh = plan_mod.tts_hash(new, new["beats"][0])
    assert kept >= 1 and nh != old_hash and awsio.head(f"generation/v2/{VID}/audio/{nh}.wav")["Metadata"]["duration"] == "4.5" and awsio.get_bytes(f"generation/v2/{VID}/audio/{nh}.wav") == b"RIFFxxxx"
    assert editor_apply._revoice(plan, new, set(rep["beats"]), f"generation/v2/{VID}/")["lines"] == 0                        # nothing is spoken again


def test_the_cost_of_speaking_a_line_again_is_shown_from_the_characters():
    plan = beat_plan()
    new, rep = fix_word.apply(plan, "Matías", "Mattia")
    r = editor_apply._revoice(plan, new, set(rep["beats"]), "generation/v2/none/")
    assert r["lines"] == 2 and r["chars"] == sum(len(b["narration"]) for b in new["beats"][:2]) and 0 < r["usd"] < 0.02


# ======================================================================================= price (pure)
def price(facts, **knobs):
    cfg = {**{k: v[0] for k, v in plans.KNOBS.items()}, "credit_scale": 10, "pricing_model": "v2", "edit_pricing_on": True, **knobs}
    return pricing.edit_price(facts, cfg)


def test_the_first_fixes_of_a_video_and_every_undo_are_free_later_ones_pay_the_minimum():
    base = {"scenes_remade": 0, "scenes_total": 0, "now_s": 64, "original_s": 64, "resolution": "1080p"}
    for done in (0, 1, 2):
        assert price({**base, "fix_word": {"done": done}})["chargeable"] is False
    r = price({**base, "fix_word": {"done": 3}})
    assert r["chargeable"] and r["credits"] == 10 and [ln["key"] for ln in r["lines"]] == ["edit_minimum"]
    assert price({**base, "fix_word": {"done": 99, "undo": True}})["chargeable"] is False
    assert price({**base, "fix_word": {"done": 3}}, fix_word_free_per_video=5)["chargeable"] is False and price({**base, "fix_word": {"done": 5}}, fix_word_free_per_video=5)["chargeable"] is True
    assert price({**base, "fix_word": {"done": 0}}, fix_word_free_per_video=0)["chargeable"] is True
    # a voice that re-speaks lines pays what any edit pays (beat plans), after the free fixes
    beats = {"scenes_remade": 2, "scenes_total": 5, "now_s": 60, "original_s": 60, "resolution": "1080p"}
    assert price({**beats, "fix_word": {"done": 3}})["credits"] == 10 and price({**beats, "fix_word": {"done": 0}})["credits"] == 0


def test_the_quote_says_how_many_free_fixes_are_left():
    deletion.set_key(b"k" * 32)
    cfg = {**{k: v[0] for k, v in plans.KNOBS.items()}, "edit_pricing_on": True}
    q = edit_pricing.quote(USER, {"facts": {"now_s": 64, "published_s": 64, "original_s": 64, "fix_word": {"done": 1}}, "mode": "final", "video_id": VID, "rev": 2}, cfg)
    assert q["fix_word"] == {"free": True, "free_per_video": 3, "done": 1, "free_left": 1} and q["chargeable"] is False
    q3 = edit_pricing.quote(USER, {"facts": {"now_s": 64, "published_s": 64, "original_s": 64, "fix_word": {"done": 3}}, "mode": "final", "video_id": VID, "rev": 2}, cfg)
    assert q3["fix_word"]["free"] is False and q3["chargeable"] and q3["token"]
    q2 = edit_pricing.quote(USER, {"facts": {"now_s": 64, "published_s": 64, "original_s": 64, "fix_word": {"done": 4}}, "mode": "final", "video_id": VID, "rev": 2}, cfg)
    assert q2["token"] != q3["token"]                                                                                    # the token is bound to how many fixes the video has
    deletion.set_key(None)


# ======================================================================================= the editor call
@pytest.fixture
def flow(aws, monkeypatch):
    deletion.set_key(b"k" * 32)
    s3 = boto3.client("s3", region_name="us-west-2")
    s3.create_bucket(Bucket="videomk.com", CreateBucketConfiguration={"LocationConstraint": "us-west-2"})
    monkeypatch.setenv("ASSETS_BUCKET", "videomk.com")
    monkeypatch.setenv("EDIT_STATE_MACHINE_ARN", "arn:aws:states:us-west-2:123456789012:stateMachine:edit")
    monkeypatch.setenv("EDIT_PRICING_FN", "launcher")
    monkeypatch.setenv("MEDIA_TABLE", "Media")
    lib.reset_clients()
    aws.create_table(TableName="Media", BillingMode="PAY_PER_REQUEST", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
                     AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("user_id", "sk")])
    started = []
    monkeypatch.setattr(editor_apply, "_sfn", type("S", (), {"start_execution": staticmethod(lambda **kw: started.append(kw) or {})})())

    def call(payload):
        return json.loads(json.dumps(edit_pricing.handle(json.loads(json.dumps(payload, default=str))), default=str))
    monkeypatch.setattr(edit_gate, "call", call)
    from engine import awsio
    awsio.put_json(f"generation/v2/{VID}/plan_r1.json", rec_plan())
    aws.Table("Videos").put_item(Item={"video_id": VID, "user_id": USER, "status": "COMPLETE", "plan_key": f"generation/v2/{VID}/plan_r1.json", "plan_kind": "recording", "rev": 1, "final_rev": 1, "duration_s": 64,
                                       "title": "Preguntas a Matías", "video_uri": "s3://videomk.com/videos/u1/vid1/r1.mp4", "edit_state": "READY"})
    wallet.balance(USER)
    wallet.give_credits(USER, 50)
    plans.set_config({"ledger_on": True})

    class F:
        pass
    f = F()
    f.ddb, f.started, f.s3, f.awsio = aws, started, s3, awsio
    yield f
    plans.set_config(None)
    deletion.set_key(None)


def call(ops, base_rev=1, mode="final", locale=None, **body):
    ev = {"pathParameters": {"user_id": USER, "video_id": VID}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}, "headers": {"X-Locale": locale} if locale else {},
          "body": json.dumps({"base_rev": base_rev, "ops": ops, "mode": mode, **body})}
    r = editor_apply.handler(ev, None)
    return r["statusCode"], json.loads(r["body"])


def fix(wrong="Matías", right="Mattia", **kw):
    return {"op": "fix_word", "wrong": wrong, "right": right, **kw}


def row():
    return boto3.resource("dynamodb", region_name="us-west-2").Table("Videos").get_item(Key={"video_id": VID})["Item"]


def settle():
    boto3.resource("dynamodb", region_name="us-west-2").Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="SET edit_state = :r", ExpressionAttributeValues={":r": "READY"})


def test_the_preview_of_a_fix_counts_the_places_and_writes_nothing(flow):
    before = row()["rev"]
    status, body = call([fix()], quote=True)
    fw = body["fix_word"]
    assert status == 200 and fw["total"] >= 3 and fw["places"]["captions"] >= 1 and fw["free"] is True and fw["free_left"] == 2 and fw["free_per_video"] == 3 and fw["fixes_done"] == 0 and fw["wrong"] == "Matías"
    assert row()["rev"] == before and flow.started == []
    keys = [o["Key"] for o in flow.s3.list_objects_v2(Bucket="videomk.com", Prefix=f"generation/v2/{VID}/").get("Contents", [])]
    assert not any("plan_r2" in k for k in keys) and body["edit_quote"]["credits"] == 0


def test_a_fix_starts_the_edit_workflow_on_a_new_revision_and_keeps_the_old_one(flow):
    status, body = call([fix(remember=False)])
    assert status == 202 and body["rev"] == 2 and body["fix_word"]["total"] >= 3 and "charged" not in body
    it = row()
    assert it["rev"] == 2 and it["plan_key"].endswith("plan_r2.json") and int(it["fix_word_n"]) == 1 and int(it["fix_word_rev"]) == 2 and it["edit_state"] == "RENDERING"
    log = json.loads(it["fix_word_log"])
    assert log == [{"w": "Matías", "r": "Mattia", "rev": 2, "n": body["fix_word"]["total"], "at": log[0]["at"]}]
    assert json.loads(flow.started[0]["input"]) == {"user_id": USER, "video_id": VID, "plan_key": f"generation/v2/{VID}/plan_r2.json", "rev": 2, "mode": "final"}
    old, new = flow.awsio.get_json(f"generation/v2/{VID}/plan_r1.json"), flow.awsio.get_json(f"generation/v2/{VID}/plan_r2.json")
    assert any("Matías" in t for t in texts(old)) and not any("Matías" in t for t in texts(new["layers"]["captions"])) and new["fix_words"][-1]["from_rev"] == 1
    assert new["sources"] == old["sources"] and new["spine"] == old["spine"] and new["layers"]["split"]["boards"][0]["props"]["cues"] == old["layers"]["split"]["boards"][0]["props"]["cues"]   # the recording, its cut and the timing: unchanged
    assert my_spellings.listing(USER) == []                                                          # the toggle was off: nothing is remembered


def test_undo_makes_a_new_revision_from_the_old_text_and_is_free_and_not_counted(flow):
    call([fix()])
    settle()
    status, body = call([{"op": "fix_word_undo"}], base_rev=2)
    assert status == 202 and body["rev"] == 3 and body["fix_word"]["undo"] is True and "charged" not in body
    back = flow.awsio.get_json(f"generation/v2/{VID}/plan_r3.json")
    assert back == flow.awsio.get_json(f"generation/v2/{VID}/plan_r1.json") and int(row()["fix_word_n"]) == 1
    settle()
    status, body = call([{"op": "fix_word_undo"}], base_rev=3)
    assert status == 409 and body["code"] == "fix_word_nothing_to_undo"


def test_the_remember_toggle_saves_the_pair_only_when_on_and_the_person_can_list_and_delete_it(flow, monkeypatch):
    call([fix(remember=True)])
    assert my_spellings.listing(USER) == [{"wrong": "Matías", "right": "Mattia"}] and my_spellings.pairs(USER) == [("Matías", "Mattia")] and my_spellings.saved_text(USER) == "Mattia"
    from library_api import handler as lib_handler  # noqa: F401
    import library_api
    ev = {"resource": "/users/{user_id}/library/prefs", "httpMethod": "POST", "pathParameters": {"user_id": USER}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}, "headers": {},
          "body": json.dumps({"spellings": {"remove": "matias"}})}
    r = library_api.handler(ev, None)
    assert r["statusCode"] == 200 and json.loads(r["body"])["spellings"] == []
    my_spellings.add(USER, "Matías", "Mattia")
    my_spellings.add(USER, "Luís", "Luigi")
    assert [p["wrong"] for p in my_spellings.listing(USER)] == ["Luís", "Matías"] or len(my_spellings.listing(USER)) == 2
    ev["body"] = json.dumps({"spellings": {"clear": True}})
    assert json.loads(library_api.handler(ev, None)["body"])["spellings"] == [] and my_spellings.pairs(USER) == []
    ev["body"] = json.dumps({"spellings": {"remove": 5}})
    assert library_api.handler(ev, None)["statusCode"] == 400


def test_the_saved_spellings_correct_a_later_recording_before_it_is_used(flow):
    import understand_media
    my_spellings.add(USER, "Matías", "Mattia")
    words = {"language": "es", "words": [[1.0, 1.4, "Hola", "S1"], [1.5, 1.9, "Matías", "S1"]]}
    fixed, fixes = understand_media._apply_saved_spellings(USER, words, [])
    assert fixed["words"][1][2] == "Mattia" and fixes[0]["reason"] == "saved" and fixes[0]["original"] == "Matías"
    assert understand_media._hint_sources({"user_id": USER}, "v1") == [("saved", "Mattia")]
    other, none = understand_media._apply_saved_spellings("someone_else", words, [])
    assert other is words and none == []


def test_the_fourth_fix_asks_for_the_quote_and_the_token_binds_the_price(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = wallet.balance(USER)["balance"]
    for n, (a, b) in enumerate([("Matías", "Mattia"), ("Mattia", "Matteo"), ("Matteo", "Matthew")]):
        status, body = call([fix(a, b)], base_rev=n + 1)
        assert status == 202 and "charged" not in body, body
        settle()
    assert wallet.balance(USER)["balance"] == before and int(row()["fix_word_n"]) == 3
    status, body = call([fix("Matthew", "Mateo")], base_rev=4, quote=True)
    q = body["edit_quote"]
    assert status == 200 and body["fix_word"]["free"] is False and q["chargeable"] and q["credits"] == 1 and q["token"] and [ln["key"] for ln in q["lines"]] == ["edit_minimum"]
    status, refused = call([fix("Matthew", "Mateo")], base_rev=4)
    assert status == 409 and refused["code"] == "edit_quote_required" and wallet.balance(USER)["balance"] == before
    status, ok = call([fix("Matthew", "Mateo")], base_rev=4, price_token=q["token"])
    assert status == 202 and ok["charged"] == 1 and wallet.balance(USER)["balance"] == before - 1 and int(row()["fix_word_n"]) == 4


def test_a_failed_paid_fix_returns_the_credit_and_a_failed_free_fix_keeps_its_free_slot(flow):
    plans.set_config({"ledger_on": True, "edit_pricing_on": True})
    before = wallet.balance(USER)["balance"]
    call([fix()])
    assert int(row()["fix_word_n"]) == 1
    edit_failed_handler.handler({"video_id": VID, "rev": 2, "error": {"Error": "Boom"}}, None)
    assert int(row()["fix_word_n"]) == 0 and "fix_word_rev" not in row() and row()["edit_state"] == "FAILED" and wallet.balance(USER)["balance"] == before
    edit_failed_handler.handler({"video_id": VID, "rev": 2, "error": {"Error": "Boom"}}, None)                           # once only
    assert int(row()["fix_word_n"]) == 0
    # a paid one: three free fixes used, the fourth is paid and fails
    boto3.resource("dynamodb", region_name="us-west-2").Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="SET fix_word_n = :n, edit_state = :r", ExpressionAttributeValues={":n": 3, ":r": "READY"})
    q = call([fix("Mattia", "Matteo")], base_rev=2, quote=True)[1]["edit_quote"]
    status, ok = call([fix("Mattia", "Matteo")], base_rev=2, price_token=q["token"])
    assert status == 202 and wallet.balance(USER)["balance"] == before - 1
    edit_failed_handler.handler({"video_id": VID, "rev": 3, "error": {"Error": "Boom"}}, None)
    assert wallet.balance(USER)["balance"] == before and int(row()["fix_word_n"]) == 3


def test_the_typed_words_are_checked_before_anything_is_written(flow):
    for right in ("<img src=x>", "Mat%{x}", "a" * 50, "'; DROP", "http://x.y"):
        status, body = call([fix(right=right)])
        assert status == 400 and body["code"] in ("fix_word_bad_text", "fix_word_too_long_text") and body["message"]
    status, body = call([fix(right="Mattia")], locale="es", base_rev=1)
    assert status == 202
    status, body = call([fix(wrong="Zorro", right="Mattia")], base_rev=2, locale="es")
    assert status in (404, 409)
    settle()
    status, body = call([fix(wrong="Zorro", right="Mattia")], base_rev=2, locale="es")
    assert status == 404 and body["code"] == "fix_word_not_found" and body["message"] == "No encontramos esa palabra en este video."
    assert row()["rev"] == 2 and len(flow.started) == 1


def test_a_long_name_is_refused_with_the_places_that_overflow(flow):
    status, body = call([fix(right="Maximiliano Alejandro Fernandez Garcia")])
    assert status == 422 and body["code"] == "fix_word_too_long" and body["overflow"] and row()["rev"] == 1


def test_a_word_fix_may_leave_the_revision_out_every_other_edit_may_not(flow):
    ev = {"pathParameters": {"user_id": USER, "video_id": VID}, "requestContext": {"authorizer": {"claims": {"sub": USER}}}, "headers": {}}
    r = editor_apply.handler({**ev, "body": json.dumps({"ops": [fix()], "mode": "final", "quote": True})}, None)
    assert r["statusCode"] == 200 and json.loads(r["body"])["rev"] == 1                                                  # answers the revision the confirm must send back
    r = editor_apply.handler({**ev, "body": json.dumps({"base_rev": 5, "ops": [fix()], "mode": "final", "quote": True})}, None)
    assert r["statusCode"] == 409                                                                                        # a stale revision is still refused
    flow.awsio.put_json(f"generation/v2/{VID}/plan_r1.json", beat_plan())
    boto3.resource("dynamodb", region_name="us-west-2").Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="REMOVE plan_kind")
    r = editor_apply.handler({**ev, "body": json.dumps({"ops": [{"op": "set_meta", "title": "x"}], "mode": "final"})}, None)
    assert r["statusCode"] == 400 and "base_rev" in json.loads(r["body"])["message"]                                     # every other edit still needs it


def test_the_word_fix_must_stand_alone_and_other_ops_still_cannot_edit_a_recording(flow):
    status, body = call([fix(), {"op": "set_meta", "title": "x"}])
    assert status == 409 and body["code"] == "not_editable"
    status, body = call([fix(), fix("a", "b")])
    assert status == 400
    status, body = call([{"op": "set_meta", "title": "x"}])
    assert status == 409 and body["code"] == "not_editable"


def test_a_beat_video_is_fixed_through_the_same_call_and_the_old_revision_stays(flow):
    flow.awsio.put_json(f"generation/v2/{VID}/plan_r1.json", beat_plan())
    boto3.resource("dynamodb", region_name="us-west-2").Table("Videos").update_item(Key={"video_id": VID}, UpdateExpression="REMOVE plan_kind")
    status, body = call([fix()], quote=True)
    assert status == 200 and body["fix_word"]["places"]["narration"] == 2 and body["fix_word"]["revoice"]["lines"] == 2 and body["fix_word"]["free"] is True
    status, body = call([fix()])
    assert status == 202
    new = flow.awsio.get_json(f"generation/v2/{VID}/plan_r2.json")
    assert "Mattia" in new["beats"][0]["narration"] and "Matías" in flow.awsio.get_json(f"generation/v2/{VID}/plan_r1.json")["beats"][0]["narration"]


def test_the_row_log_is_the_leads_view_of_which_words_the_recogniser_misses_and_has_no_text_of_the_video(flow):
    call([fix()])
    log = json.loads(row()["fix_word_log"])
    assert set(log[0]) == {"w", "r", "rev", "n", "at"}


def test_account_deletion_and_export_cover_the_saved_spellings(flow):
    my_spellings.add(USER, "Matías", "Mattia")
    from common import data_export
    assert "vocab" not in getattr(data_export, "INTERNAL_MEDIA_PREFIXES", ())                                            # part of the person's own data export
    rows = flow.ddb.Table("Media").query(KeyConditionExpression=boto3.dynamodb.conditions.Key("user_id").eq(USER))["Items"]
    assert [r["sk"] for r in rows] == ["vocab"] and not any(str(r["sk"]).startswith(data_export.INTERNAL_MEDIA_PREFIXES) for r in rows)
