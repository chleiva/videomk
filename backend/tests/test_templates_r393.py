"""R393 slice 1 (docs/TEMPLATES_R387.md "slice 1 built"): the template catalog served by capabilities, the one server-side expansion (soft template values under the person's hard touched values), slots before pricing,
the price token binding, the decided-settings block, the template_hard_kept note, the video row and counts-only statistics, the runtime catalog (S3 copy, cache, fallback), and the publish script. Deterministic: no model, no
AWS (moto only for the launcher journeys), USD 0."""
import copy
import json
import os

import pytest

import quote_api
from common import edit_fields, i18n, intake, plans, pricing, templates
from tests.test_hardening import _event, launcher  # noqa: F401  (fixture)
from tests.test_media_videos import venv  # noqa: F401  (fixture)
from tests.test_media_videos_raw import A, world  # noqa: F401  (fixture)
from tests.test_plans import plans_on  # noqa: F401  (fixture)
from tests.test_prepare_after_create import sent, video_row, wf  # noqa: F401  (fixture)
from tests.test_quote_api import qev
from tests.test_recording_create_r314 import OTHER, REC, rec  # noqa: F401  (fixture)

ON = {"templates_enabled": True}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.setenv("DECKS_ENABLED", "1")
    monkeypatch.setenv("READY_ASPECTS", "16:9,9:16,1:1,4:5")
    templates.set_override(None)
    plans.set_config(None)
    yield
    templates.set_override(None)
    plans.set_config(None)


def cfg(**kw):
    return plans.clean_config({**ON, **kw})


def tpl(tid):
    return templates.find(tid)


# ------------------------------------------------------------------------------------------ catalog, validation, publish checks
def test_bundled_catalog_is_valid_and_every_active_setting_passes_the_existing_validators():
    cat = templates.bundled()
    assert templates.validate_catalog(cat) == []
    for t in cat["templates"]:
        assert templates._typed_errors(templates.settings_to_fields(t["settings"])) == [], t["id"]


def mut(fn):
    cat = copy.deepcopy(templates.bundled())
    fn(cat)
    return templates.validate_catalog(cat)


def mut_strict(fn):
    cat = copy.deepcopy(templates.bundled())
    fn(cat)
    return templates.validate_catalog(cat, strict_previews=True)


def test_validation_refuses_plain_mistakes():
    assert any("planned ones go under" in e for e in mut(lambda c: c["templates"][0]["settings"].update(structure="hook_first")))
    assert any("'look' must be one of" in e for e in mut(lambda c: c["templates"][0]["settings"].update(look="neon")))
    assert any("sketch_style" in e for e in mut(lambda c: c["templates"][1]["settings"].update(sketch_style="paper")))
    assert any("name needs non-empty text in en and es" in e for e in mut(lambda c: c["templates"][0]["name"].update(es="")))
    assert any("duplicate template ids" in e for e in mut(lambda c: c["templates"][1].update(id="lightboard")))
    assert any("duplicate order" in e for e in mut(lambda c: c["templates"][1].update(order=1)))
    assert any("length must be" in e for e in mut(lambda c: c["templates"][0]["settings"].update(length="forever")))
    assert any("length must be" in e for e in mut(lambda c: c["templates"][0]["settings"].update(length="20 min")))
    assert any("preview.image" in e for e in mut(lambda c: c["templates"][0].update(preview={"image": "../x.jpg", "loop": "a.mp4"})))
    assert any("label needs text" in e for e in mut(lambda c: c["templates"][0]["slots"][0].update(label={"en": "x"})))
    assert any("at least one slot must be required" in e for e in mut(lambda c: [s.update(required=False) for s in c["templates"][2]["slots"]]))
    assert any("changeable is at most three" in e for e in mut(lambda c: c["templates"][0].update(changeable=["look", "layout", "cutout", "aspect"])))
    assert any("aspect" in e for e in mut(lambda c: c["templates"][0]["settings"].update(aspect="3:2")))
    assert any("video_own" in e for e in mut(lambda c: c["templates"][2]["settings"].update(layout="split")))
    assert any("schema" in e for e in templates.validate_catalog({}))
    assert any("preview is still a placeholder" in e for e in mut_strict(lambda c: c["templates"][0]["preview"].update(image=None, loop=None, placeholder=True)))
    assert templates.validate_catalog(templates.bundled(), strict_previews=True) == []   # the golden previews are real (templates-golden, 2 Dec 2026)


def test_version_must_go_up_when_settings_or_slots_change_but_not_for_strings():
    old = templates.bundled()
    new = copy.deepcopy(old)
    new["templates"][0]["name"]["en"] = "Talking head"
    new["templates"][0]["order"], new["templates"][1]["order"] = 2, 1   # order and strings may change freely
    assert templates.version_problems(new, old) == []
    new["templates"][0]["settings"]["aspect"] = "1:1"
    assert any("version must go up" in e for e in templates.version_problems(new, old))
    new["templates"][0]["version"] = old["templates"][0]["version"] + 1
    assert templates.version_problems(new, old) == []
    new["templates"][0]["version"] = 0
    assert any("lower" in e for e in templates.version_problems(new, old))
    slot = copy.deepcopy(old)
    slot["templates"][1]["slots"][0]["min"] = 3
    assert any("version must go up" in e for e in templates.version_problems(slot, old))


def test_a_new_template_is_one_catalog_entry_no_code(monkeypatch):
    cat = copy.deepcopy(templates.bundled())
    t = copy.deepcopy(cat["templates"][3])   # a copy of the explainer
    t.update(id="recipe_card", order=len(cat["templates"]) + 1, version=1, name={"en": "Recipe", "es": "Receta"}, gated=False)
    t["settings"].update(sketch_style="night", length="30 s")
    t["changeable"] = ["sketch_style"]
    cat["templates"].append(t)
    cat["catalog_version"] += 1
    assert templates.validate_catalog(cat) == []
    templates.set_override(cat)
    body, info = templates.expand({"prompt": "x", "template": {"id": "recipe_card", "version": 1, "touched": []}}, cfg=cfg())
    assert info["id"] == "recipe_card" and body["sketch_style"] == "night" and body["target_minutes"] == 0.5
    assert "recipe_card" in [i["id"] for i in templates.capabilities("en", cfg())["items"]]


# ------------------------------------------------------------------------------------------ the runtime catalog
def test_runtime_catalog_reads_the_s3_copy_caches_60_s_and_falls_back(monkeypatch):
    monkeypatch.setenv("TEMPLATES_CATALOG_BUCKET", "b")
    good = copy.deepcopy(templates.bundled())
    good["catalog_version"] = 5
    calls = []
    state = {"data": json.dumps(good).encode()}

    def reader(bucket, key):
        calls.append((bucket, key))
        if state["data"] is None:
            raise RuntimeError("down")
        return state["data"]
    monkeypatch.setattr(templates, "_reader", reader)
    assert templates.catalog(now=1000)["catalog_version"] == 5 and templates.source() == "s3" and calls == [("b", "templates/catalog.json")]
    templates.catalog(now=1030)
    assert len(calls) == 1                                                    # cached
    bad = copy.deepcopy(good)
    bad["templates"][0]["settings"]["look"] = "nope"
    state["data"] = json.dumps(bad).encode()
    assert templates.catalog(now=1100)["catalog_version"] == 5                # an invalid copy: the last good one is kept
    state["data"] = None
    assert templates.catalog(now=1200)["catalog_version"] == 5                # a read failure: the last good one is kept
    templates._cache.update(at=0.0, cat=None, src="bundled")
    assert templates.catalog(now=2000)["catalog_version"] == templates.bundled()["catalog_version"] and templates.source() == "bundled"   # nothing good yet: the bundled copy
    monkeypatch.delenv("TEMPLATES_CATALOG_BUCKET")


# ------------------------------------------------------------------------------------------ visibility and capabilities
def test_gated_and_off_templates_are_hidden_by_the_server():
    ids = lambda c: [i["id"] for i in templates.capabilities("en", c)["items"]]   # noqa: E731
    assert ids(plans.clean_config({})) == [] and templates.capabilities("en", plans.clean_config({}))["available"] is False   # the master knob defaults OFF
    assert ids(cfg()) == ["lightboard", "family_trip", "slides", "explainer"]
    assert ids(cfg(templates_gated_on=["promo"])) == ["lightboard", "family_trip", "slides", "explainer", "promo"]
    assert ids(cfg(templates_gated_on=["quick_tips", "promo"], templates_off=["slides"])) == ["lightboard", "family_trip", "explainer", "quick_tips", "promo"]


def test_a_template_the_stage_cannot_make_is_not_listed(monkeypatch):
    ids = lambda: [i["id"] for i in templates.capabilities("en", cfg())["items"]]   # noqa: E731
    monkeypatch.delenv("WHITEBOARD")
    assert ids() == ["family_trip", "slides"]                                 # no whiteboard: neither the talking head nor the explainer
    monkeypatch.setenv("WHITEBOARD", "1")
    monkeypatch.delenv("DECKS_ENABLED")
    assert "slides" not in ids()
    assert "lightboard" not in [i["id"] for i in templates.capabilities("en", cfg(cutout_person_enabled=False))["items"]]


def test_capabilities_shape_in_both_languages_and_planned_fields_are_not_active():
    en, es = templates.capabilities("en", cfg()), templates.capabilities("es", cfg())
    assert en["available"] is True and en["catalog_version"] >= 1
    for a, b in zip(en["items"], es["items"]):
        assert a["id"] == b["id"] and a["version"] == b["version"] and a["name"] != b["name"] and a["promise"] != b["promise"]
        assert set(a) >= {"id", "version", "name", "promise", "slots", "settings", "changeable", "planned", "scaffold", "preview", "gated", "order", "request"}
        assert not (set(a["settings"]) & set(templates.PLANNED)) and a["planned_active"] is False and a["planned"]["structure"]
        assert a["preview"]["placeholder"] is False
        assert all(s["label"] for s in a["slots"])
    assert [i["order"] for i in en["items"]] == sorted(i["order"] for i in en["items"])
    assert next(i for i in en["items"] if i["id"] == "lightboard")["experimental"] is True
    assert "quick_tips" not in json.dumps(en) and "promo" not in [i["id"] for i in en["items"]]   # gated: nothing leaks


def test_preview_urls_follow_the_base_env(monkeypatch):
    monkeypatch.setenv("TEMPLATES_PREVIEW_BASE", "https://assets.example/templates/")
    cat = copy.deepcopy(templates.bundled())
    cat["templates"][0]["preview"] = {"image": "previews/a.jpg", "loop": "previews/a.mp4", "placeholder": False}
    templates.set_override(cat)
    assert templates.capabilities("en", cfg())["items"][0]["preview"] == {"image": "https://assets.example/templates/previews/a.jpg", "loop": "https://assets.example/templates/previews/a.mp4", "placeholder": False}


def test_capabilities_handler_carries_templates(launcher):   # noqa: F811
    import capabilities_api
    plans.set_config(ON)
    ev = {"resource": "/users/{user_id}/capabilities", "httpMethod": "GET", "pathParameters": {"user_id": A}, "headers": {"X-Locale": "es"}, "requestContext": {"authorizer": {"claims": {"sub": A}}}}
    r = capabilities_api.handler(ev, None)
    body = json.loads(r["body"])
    assert r["statusCode"] == 200 and body["templates"]["available"] is True and body["templates"]["items"][0]["name"] == "Tú hablando sobre negro"


# ------------------------------------------------------------------------------------------ expansion and precedence
def req(tid="lightboard", version=None, touched=(), **fields):
    version = version if version is not None else next((t["version"] for t in templates.bundled()["templates"] if t["id"] == tid), 1)   # the catalog's current version
    return {"template": {"id": tid, "version": version, "touched": list(touched)}, **fields}


def test_soft_values_fill_and_hard_touched_values_always_win():
    body, info = templates.expand(req(), cfg=cfg())
    assert "template" not in body and body["look"] == "whiteboard" and body["ingredients"] == ["sketch"] and body["sketch_style"] == "neon" and body["layout"] == "split" and body["cutout"] == "person"
    assert body["voice_polish"] == "on" and body["aspect"] == "16:9" and body["music"] == "off" and body["captions"] is True and "target_minutes" not in body   # length `recording`: nothing sent
    assert info["hard"] == {} and info["touched"] == [] and set(info["soft"]) == set(tpl("lightboard")["settings"])
    body, info = templates.expand(req(touched=["sketch_style", "cutout"], sketch_style="paper", cutout="key"), cfg=cfg())
    assert body["sketch_style"] == "paper" and body["cutout"] == "key" and body["layout"] == "split" and info["hard"] == {"sketch_style": "paper", "cutout": "key"} and "cutout" not in info["soft"]
    body, info = templates.expand(req(touched=["cutout"], cutout="off"), cfg=cfg())   # the person turned it off: HARD, and nothing is sent for it
    assert body["cutout"] == "off" and info["hard"]["cutout"] == "off"
    body, info = templates.expand(req(touched=["aspect"]), cfg=cfg())                 # touched, no value sent = the plain default: the template value is not used
    assert "aspect" not in body and "aspect" not in info["hard"]
    assert edit_fields.parse(body) == {"cutout": "person", "layout": "split", "voice_polish": "on"}   # the typed parsers accept the expansion as it is


def test_length_values_resolve_server_side():
    b, _ = templates.expand(req("explainer"), cfg=cfg())
    assert b["target_minutes"] == 1.0
    b, _ = templates.expand(req("family_trip"), cfg=cfg())
    assert b["target_minutes"] == "auto"
    b, _ = templates.expand(req("quick_tips"), cfg=cfg(templates_gated_on=["quick_tips"]))
    assert b["target_minutes"] == 0.75
    b, _ = templates.expand(req("promo", touched=["length"], target_minutes=2), cfg=cfg(templates_gated_on=["promo"]))
    assert b["target_minutes"] == 2


def test_a_hard_value_that_breaks_a_soft_one_drops_the_soft_one_never_the_persons():
    b, info = templates.expand(req(touched=["look"], look="real"), cfg=cfg())
    assert b["look"] == "real" and "sketch_style" not in b and "ingredients" not in b and {"sketch_style", "ingredients"} <= set(info["dropped"])
    b, info = templates.expand(req(touched=["layout"], layout="auto"), cfg=cfg())   # split off: no cut-out on a plain panel
    assert "cutout" not in b and "cutout" in info["dropped"]


@pytest.mark.parametrize("body,code", [
    ({"prompt": "x", "template": "lightboard"}, "template_invalid"),
    ({"prompt": "x", "template": {"id": "lightboard"}}, "template_invalid"),
    ({"prompt": "x", "template": {"id": "lightboard", "version": "1", "touched": []}}, "template_invalid"),
    ({"prompt": "x", "template": {"id": "lightboard", "version": 1, "touched": [], "x": 1}}, "template_invalid"),
    (req("nope"), "template_unknown"),
    (req("quick_tips"), "template_unknown"),                      # gated and not switched on: looks like an unknown id
    (req(version=3), "template_unknown"),                          # newer than the server
    (req(touched=["structure"]), "template_touched_invalid"),     # planned fields are not touchable yet
    (req(aspect="1:1"), "template_untouched_value"),              # a value for a setting that was not touched
    (req(target_minutes=2), "template_untouched_value"),
])
def test_bad_template_requests_are_plain_400s(body, code):
    with pytest.raises(templates.TemplateError) as e:
        templates.expand(body, cfg=cfg())
    assert e.value.code == code and e.value.body("en")["message"] and e.value.body("es")["message"] != e.value.body("en")["message"]


def test_master_knob_off_refuses_every_template_and_old_versions_have_a_documented_path():
    with pytest.raises(templates.TemplateError) as e:
        templates.expand(req(), cfg=plans.clean_config({}))
    assert e.value.code == "template_unknown"
    cat = copy.deepcopy(templates.bundled())
    cat["templates"][0]["version"] = 3
    templates.set_override(cat)
    with pytest.raises(templates.TemplateError) as e:
        templates.expand(req(version=2), cfg=cfg())
    assert e.value.code == "template_version_old" and e.value.body("en")["current_version"] == 3
    cat["templates"][0]["accepts"] = [2]                            # the catalog says old apps stay valid: configuration only
    assert templates.expand(req(version=2), cfg=cfg())[1]["version"] == 3


def test_no_template_means_the_body_is_untouched():
    b = {"prompt": "x", "look": "real"}
    assert templates.expand(b, cfg=cfg()) == (b, None)


# ------------------------------------------------------------------------------------------ slots
@pytest.mark.parametrize("tid,counts,code", [
    ("lightboard", dict(photos=0, library=0, videos=1, deck=0, total=1), None),
    ("lightboard", dict(photos=0, library=1, videos=0, deck=0, total=1), None),               # a library item may be the video
    ("lightboard", dict(photos=3, library=0, videos=0, deck=0, total=3), "template_slot_missing"),
    ("lightboard", dict(photos=0, library=0, videos=2, deck=0, total=2), "template_slot_too_many"),
    ("lightboard", dict(photos=0, library=0, videos=1, deck=1, total=1), "template_slot_kind"),
    ("family_trip", dict(photos=8, library=0, videos=0, deck=0, total=8), None),
    ("family_trip", dict(photos=7, library=0, videos=0, deck=0, total=7), "template_slot_missing"),
    ("family_trip", dict(photos=500, library=0, videos=1, deck=0, total=501), "template_slot_too_many"),
    ("slides", dict(photos=0, library=0, videos=0, deck=1, total=0), None),
    ("slides", dict(photos=0, library=0, videos=0, deck=0, total=0), "template_slot_missing"),
    ("slides", dict(photos=2, library=0, videos=0, deck=1, total=2), "template_slot_kind"),
    ("explainer", dict(photos=0, library=0, videos=0, deck=0, total=0), None),                # a text-only template needs no media
    ("promo", dict(photos=0, library=0, videos=0, deck=0, total=0), None),                    # the media slot is optional
    ("promo", dict(photos=21, library=0, videos=0, deck=0, total=21), "template_slot_too_many"),
])
def test_slots_are_checked_with_a_plain_code(tid, counts, code):
    if code is None:
        templates.check_slots(tid, counts)
        return
    with pytest.raises(templates.TemplateError) as e:
        templates.check_slots(tid, counts)
    assert e.value.code == code and e.value.body("es")["message"] and e.value.body("en")["message"] != e.value.body("es")["message"]


def test_slot_message_names_the_slot_in_the_persons_language():
    with pytest.raises(templates.TemplateError) as e:
        templates.check_slots("family_trip", dict(photos=3, library=0, videos=0, deck=0, total=3))
    assert "Photos and short clips" in e.value.message("en") and "Fotos y vídeos cortos" in e.value.message("es")
    assert templates.counts_of({"media": ["a"], "library_media": ["b", "c"], "video_assets": ["d"], "deck": "x"}, {"photos": 2, "videos": [10.0]}) == {"photos": 3, "library": 2, "videos": 2, "deck": 1, "total": 7}


# ------------------------------------------------------------------------------------------ price: no credit change, the token binds
def test_the_price_key_binds_id_version_touched_and_expanded_settings_and_changes_no_credits():
    c = plans.clean_config({"pricing_model": "v2", "credit_scale": 10, "credits_per_output_minute_long": 12})
    _, a = templates.expand(req(touched=["cutout"], cutout="key"), cfg=cfg())
    _, b = templates.expand(req(touched=["cutout"], cutout="person"), cfg=cfg())
    _, d = templates.expand(req(), cfg=cfg())
    assert a["key"].startswith("template=lightboard@2;touched=cutout;expanded=") and len({a["key"], b["key"], d["key"]}) == 3
    plain = quote_api.price_of(1, None, None, c)
    pa, pb = quote_api.price_of(1, None, None, c, fields=a["key"]), quote_api.price_of(1, None, None, c, fields=b["key"])
    assert plain["credits"] == pa["credits"] == pb["credits"]                       # NO credit change
    assert len({pricing.fingerprint(plain), pricing.fingerprint(pa), pricing.fingerprint(pb)}) == 3
    assert templates.join_key("cutout=person", a["key"]) == "cutout=person;" + a["key"] and templates.join_key("", "") == ""


# ------------------------------------------------------------------------------------------ decided block, HARD note, adaptation record
def test_decided_block_is_short_typed_and_never_holds_the_persons_words():
    _, info = templates.expand(req(touched=["sketch_style"], sketch_style="paper"), cfg=cfg())
    blk = templates.decided_block(info)
    assert len(blk) < 700 and blk.startswith('DECIDED SETTINGS (template "Talking head on black" v2)') and "locked by the person (never change): sketch_style=paper" in blk and "layout=split" in blk
    assert "prompt" not in blk and "x" != blk
    assert len(intake._EDIT_READ) < 2250                                              # the guard was not touched
    u = intake.build_user("a prompt", {}, 0, [], decided=blk)
    assert blk in u and intake.build_user("a prompt", {}, 0, []) != u and blk not in intake.system_prompt({}, "full")


def test_hard_kept_note_is_plain_in_both_languages_and_only_for_touched_fields():
    _, info = templates.expand(req(touched=["length", "cutout"], target_minutes=0.5, cutout="key"), cfg=cfg())
    edit = {"spine": "recording", "cutout": "person", "trim": {"mode": "clean", "target_s": 120}, "look": "paper"}
    n = templates.notes(info, edit, "en")
    assert [x["key"] for x in n] == ["template_hard_kept"] and n[0]["fields"] == ["cutout", "length"] and "the cut-out" in n[0]["text"] and "the length" in n[0]["text"]
    assert "el recorte" in templates.notes(info, edit, "es")[0]["text"] and templates.notes(info, edit, "es")[0]["text"] != n[0]["text"]
    assert templates.notes(info, {"cutout": "key", "trim": {"mode": "clean", "target_s": 30}}, "en") == []   # the words agree with what the person set
    assert templates.notes(info, {"look": "paper"}, "en") == []                                          # a SOFT field: slice 2 adapts it
    assert templates.notes(info, None, "en") == [] and templates.notes(None, edit, "en") == []
    _, soft = templates.expand(req(), cfg=cfg())
    assert templates.notes(soft, edit, "en") == []                                                       # nothing touched, nothing hard


def test_adaptation_record_shape_and_validation_ready_for_slice_2():
    _, info = templates.expand(req(touched=["cutout"], cutout="key"), cfg=cfg())
    ok, dropped = templates.validate_adaptations(info, [templates.adapted_record("sketch_style", "paper", "on a white board"), templates.adapted_record("cutout", "off", "no cutout"),
                                                        templates.adapted_record("sketch_style", "pink", "pink"), {"field": "layout", "to": "split", "quote": ""}, {"field": "structure", "to": "steps", "quote": "steps"}])
    assert ok == [{"field": "sketch_style", "to": "paper", "quote": "on a white board"}] and dropped == ["cutout", "sketch_style", "layout", "structure"]


# ------------------------------------------------------------------------------------------ the video row and the statistics
def test_row_fields_and_counts_only_statistics():
    _, info = templates.expand(req(touched=["cutout"], cutout="key"), cfg=cfg())
    assert templates.row_fields(info) == {"template_id": "lightboard", "template_version": 2, "template_touched": ["cutout"]} and templates.row_fields(None) == {}
    row = templates.stats_row(info, "create_started", "video-123", "es-ES", "ios", now=1_800_000_000)
    assert row["user_id"].startswith("tpl:20") and row["tpl"] == "lightboard" and row["tpl_v"] == 2 and row["touched"] == ["cutout"] and row["loc"] == "es" and row["pf"] == "ios" and row["ttl"] > 1_800_000_000
    assert "video-123" not in json.dumps(row)
    assert set(row) == {"user_id", "day", "ttl", "tpl", "tpl_v", "ev", "touched", "loc", "pf"}   # nothing else: no account, prompt, file names, name or role text
    put = []
    assert templates.record_stats(info, "create_started", "v1", "acct", put=lambda Item: put.append(Item), is_test=lambda u: False) is True and len(put) == 1
    assert templates.record_stats(info, "create_started", "v1", "test-acct", put=lambda Item: put.append(Item), is_test=lambda u: True) is False and len(put) == 1   # test accounts are not counted (R356/R385)
    assert templates.record_stats(None, "x", "v", "u", put=lambda Item: put.append(Item)) is False
    assert templates.record_stats(info, "create_started", "v1", "a", put=lambda Item: 1 / 0, is_test=lambda u: False) is False   # never raises


def test_i18n_keys_exist_in_both_languages():
    keys = [k for k in i18n.EN if k.startswith("tpl.")]
    assert len(keys) >= 17 and all(i18n.CATALOG["es"].get(k) and i18n.CATALOG["es"][k] != i18n.EN[k] for k in keys)


# ------------------------------------------------------------------------------------------ the launcher: quote, brief and Create agree
def ev_create(rec, body):
    rec.n[0] += 1
    r = rec.launcher.handler(_event(user=A, body={"client_request_id": f"tpl-client-{rec.n[0]:04d}", "prepare_after_create": True, **body}), None)
    return r["statusCode"], json.loads(r["body"])


def ev_quote(rec, body):
    r = rec.launcher.handler(qev(A, body), None)
    return r["statusCode"], json.loads(r["body"])


PROMPT = "Explain how rainbows form to my students, draw the key words beside me"


def test_quote_prices_the_template_as_the_same_settings_and_the_token_binds_it(rec):
    plans.set_config(ON)
    rec.read(None)
    code, via = ev_quote(rec, {"prompt": PROMPT, **req(touched=[], library_media=[REC])})
    assert code == 200, via
    code, typed = ev_quote(rec, {"prompt": PROMPT, "library_media": [REC], "look": "whiteboard", "ingredients": ["sketch"], "sketch_style": "neon", "layout": "split", "cutout": "person", "voice_polish": "on", "aspect": "16:9", "captions": True})
    assert code == 200, typed
    assert via["credits"] == typed["credits"] and via["credits_lines"] == typed["credits_lines"]          # NO credit change: what the same settings priced before
    assert via["price_token"] != typed["price_token"]                                                      # the token binds the template id and version too
    assert via["template"]["id"] == "lightboard" and via["template"]["version"] == 2 and via["template"]["notes"] == [] and via["template"]["adaptation"] == "planned" and "template_suggestion" not in via
    code, hard = ev_quote(rec, {"prompt": PROMPT, **req(touched=["cutout"], library_media=[REC], cutout="key")})
    assert code == 200 and hard["edit_cutout"]["mode"] == "key" and hard["credits"] == via["credits"] and hard["price_token"] != via["price_token"] and hard["template"]["touched"] == ["cutout"]


def test_quote_refuses_slots_and_bad_templates_before_pricing(rec):
    plans.set_config(ON)
    rec.read(None)
    code, bad = ev_quote(rec, {"prompt": PROMPT, **req()})                                                 # no video attached
    assert code == 400 and bad["code"] == "template_slot_missing" and "price_token" not in bad and bad["slot"] == "video"
    code, bad = ev_quote(rec, {"prompt": PROMPT, **req("quick_tips"), "library_media": [REC]})
    assert code == 400 and bad["code"] == "template_unknown"
    code, bad = ev_quote(rec, {"prompt": PROMPT, **req(version=0), "library_media": [REC]})
    assert code == 400 and bad["code"] == "template_version_old"
    code, bad = ev_quote(rec, {"prompt": PROMPT, **req(aspect="1:1"), "library_media": [REC]})
    assert code == 400 and bad["code"] == "template_untouched_value"
    plans.set_config({})                                                                                    # the master knob off
    code, bad = ev_quote(rec, {"prompt": PROMPT, **req(), "library_media": [REC]})
    assert code == 400 and bad["code"] == "template_unknown"


def test_quote_says_template_hard_kept_when_the_kept_reading_of_the_words_fights_a_touched_setting(rec):
    from common import edit_memo
    from tests.test_recording_create_r314 import A as USER
    plans.set_config(ON)
    edit_memo.put(USER, PROMPT, {"spine": "recording", "voice": "own", "layout": "split_left", "cutout": "person"})
    code, got = ev_quote(rec, {"prompt": PROMPT, **req(touched=["cutout"], library_media=[REC], cutout="key")})
    assert code == 200 and got["template"]["notes"][0]["key"] == "template_hard_kept" and got["template"]["notes"][0]["fields"] == ["cutout"] and got["edit_cutout"]["mode"] == "key"


def test_create_expands_once_records_the_row_charges_the_quote_and_keeps_template_out_of_the_engine(rec):
    plans.set_config(ON)
    rec.read(None)
    code, q = ev_quote(rec, {"prompt": PROMPT, **req(touched=["cutout"], library_media=[REC], cutout="key")})
    assert code == 200
    code, made = ev_create(rec, {"prompt": PROMPT, **req(touched=["cutout"], library_media=[REC], cutout="key"), "price_token": q["price_token"]})
    assert code == 202, made
    st = sent(rec)
    assert "template" not in st and "cutout" not in st and "layout" not in st and "voice_polish" not in st and st["look"] == "whiteboard" and st["sketch_style"] == "neon"
    row = video_row(rec, st["video_id"])
    assert row["template_id"] == "lightboard" and int(row["template_version"]) == 2 and list(row["template_touched"]) == ["cutout"]
    assert row["edit_cutout_mode"] == "key" and int(row["credits_charged"]) == q["credits"]                # the price shown is the price charged
    assert made["template"] == {"id": "lightboard", "version": 2, "touched": ["cutout"], "notes": [], "adaptation": "planned"}
    code, bad = ev_create(rec, {"prompt": PROMPT, **req()})
    assert code == 400 and bad["code"] == "template_slot_missing"
    code, bad = ev_create(rec, {"prompt": PROMPT, **req("nope", library_media=[REC])})
    assert code == 400 and bad["code"] == "template_unknown"


def test_create_without_template_is_exactly_as_before(rec):
    plans.set_config(ON)
    rec.read(None)
    code, made = ev_create(rec, {"prompt": PROMPT, "library_media": [REC], "target_minutes": "auto"})
    assert code == 202 and "template" not in made
    assert "template_id" not in video_row(rec, sent(rec)["video_id"])


def test_brief_expands_the_same_template_and_passes_the_decided_block(launcher, monkeypatch):   # noqa: F811
    import video_brief
    plans.set_config(ON)
    seen = {}

    def ask(system, user, **kw):
        seen["user"], seen["system"] = user, system
        return json.dumps({"block": None, "unsupported": None, "questions": [], "look": None, "edit": {"spine": "recording", "cutout": "person", "layout": "split_left"}})
    body = {"prompt": PROMPT, "options": {}, "template": {"id": "lightboard", "version": 1, "touched": ["cutout"]}, "media_count": 0, "credits_for": {"cutout": "key", "library_media": ["ab" * 8]}}
    ev = {"resource": "/users/{user_id}/videos/brief", "httpMethod": "POST", "pathParameters": {"user_id": A}, "headers": {}, "body": json.dumps(body), "requestContext": {"authorizer": {"claims": {"sub": A}}}}
    r = video_brief.handler(ev, None, ask=ask)
    got = json.loads(r["body"])
    assert r["statusCode"] == 200, got
    assert "DECIDED SETTINGS" in seen["user"] and "locked by the person (never change): cutout=key" in seen["user"] and "DECIDED SETTINGS" not in seen["system"]
    assert got["template"]["id"] == "lightboard" and got["template"]["notes"][0]["key"] == "template_hard_kept" and got["template"]["notes"][0]["fields"] == ["cutout"]
    bad = dict(body, template={"id": "nope", "version": 1, "touched": []})
    r = video_brief.handler({**ev, "body": json.dumps(bad)}, None, ask=ask)
    assert r["statusCode"] == 400 and json.loads(r["body"])["code"] == "template_unknown"
