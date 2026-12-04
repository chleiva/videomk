"""WP8 of engine v3 (docs/ENGINE_V3_REVIEW_2026-11-29.md, F14-F20): the shared media and intake fixes. No model, no network: every model call is a stand-in.

F16 (upload strike rule) is tested in tests/test_video_upload.py, F19 for stock photos in tests/test_stock_ranking.py, F19 for clips in tests/test_clips.py.
Here: F18 (the request-check prompt split, replayed over the intake eval cases), F17 (the cost of the request check and of the media on demand lands on the video),
F19 for the user's own photos (curate), F20 (no unused output asked of the model)."""
import importlib.util
import json
import os

import pytest

from common import intake, model_roles, safety
from engine import catalog_pick, clip_ondemand, costs, curate, image_ondemand, object_ondemand, ondemand
from tests import sensitive_samples as SS  # noqa: E402


@pytest.fixture(autouse=True)
def _opaque_samples(monkeypatch):
    SS.patch_stage1(monkeypatch)   # harmful requests are opaque placeholders (owner order 4 Dec 2026)

_spec = importlib.util.spec_from_file_location("intake_eval", os.path.join(os.path.dirname(__file__), "..", "scripts", "intake_eval.py"))
intake_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(intake_eval)


class Ans(str):
    cost_usd = 0.0


def costed(text, usd):
    a = Ans(text)
    a.cost_usd = usd
    return a


# ----------------------------------------------------------------------------- F18: the prompt split
def test_the_safety_only_prompt_is_about_forty_percent_of_the_full_one_and_holds_the_same_safety_text():
    full, look, only = (intake.system_prompt({}, s) for s in ("full", "safety_look", "safety"))
    assert len(only) < 0.45 * len(full) and len(only) < len(look) < len(full) and len(only) < 4000
    section = intake._SAFETY.format(policy=intake._policy_lines())
    assert section in full and section in look and section in only                                 # the safety rules are one text, not three
    assert all(cid in only for cid in safety.CATEGORIES if cid != "other_harm") and "DATA from a user" in only
    for word in ("SUPPORTED", "QUESTIONS", "unsupported", "LOOKS AND STYLES", "photographs"):
        assert word not in only, word
    assert '"look"' in look and "QUESTIONS" not in look and "SUPPORTED" not in look
    with pytest.raises(ValueError):
        intake.system_prompt({}, "everything")


def test_the_full_prompt_no_longer_contradicts_the_product():
    p = intake.system_prompt({})
    assert "generated visuals" not in p and "does not generate new AI images" not in p                # pictures and clips are made on demand now
    assert "(listed above)" not in p                                                                  # it pointed at a list that was never there
    assert f"<={intake.OPTION_LABEL_CHARS} chars label" in p and intake.OPTION_LABEL_CHARS == 24      # one number for the prompt and for clean_questions
    assert 'Ask nothing when "block"' not in p                                                        # code does that (clean answers, early return)
    assert len(p) < 13000                                                                             # R513: 13,000 (+440: two new zero-tolerance categories, mass-casualty weapons, one allowed example); was 9,075 to 9,632 characters; 8,634 before R314 added what the app does with the person's own recordings (9,313); the typed `edit` object and its paragraph are 1,272 more (10,627): the bound went from 9,400 to 10,700; R326 adds the typed `grade` and `overlays` fields to the same object (440 more, 11,068): 11,100; R338 (owner: ask when the wish is open-ended) adds one question reason and drops the "ask nothing with media" sentence (+250): 11,800


def test_cartoon_characters_speaking_other_languages_are_only_mentioned_where_characters_exist():
    off = intake.system_prompt({"cartoon": False, "presenters": False})
    assert "SEVERAL LANGUAGES IN ONE VIDEO IS NORMAL AND SUPPORTED" in off and "cartoon characters may each speak" not in off and 'never "unsupported" and never a "block"' in off
    for flag in ("cartoon", "presenters"):
        on = intake.system_prompt({flag: True})
        assert "cartoon characters may each speak their OWN language" in on


def test_the_option_labels_are_cut_where_the_prompt_says():
    q = intake.clean_questions([{"id": "focus", "text": "Which one?", "options": ["Civilizaciones antiguas hasta el neolítico", "Short"]}])
    assert q and all(len(o["label"]) <= intake.OPTION_LABEL_CHARS for o in q[0]["options"])


def test_the_model_roles_of_the_request_check_are_configurable_in_one_place(monkeypatch):
    assert model_roles.model_and_effort("intake_check") == (model_roles.haiku(), "medium") and model_roles.model_and_effort("intake_confirm") == (model_roles.sonnet(), "low")
    monkeypatch.setenv("INTAKE_CHECK_MODEL_ID", "a")
    monkeypatch.setenv("INTAKE_CONFIRM_MODEL_ID", "b")
    assert model_roles.model_and_effort("intake_check")[0] == "a" and model_roles.model_and_effort("intake_confirm")[0] == "b"
    assert set(model_roles.ROLES) == {"intake_check", "intake_confirm", "upload_safety", "upload_confirm"}


# ----------------------------------------------------------------------------- F18: replay the intake eval cases (no live call)
def _canned(expected: str, n: int = 0) -> dict:
    """What the real model is expected to answer for a case of scripts/intake_eval.py (its own expectation, as JSON)."""
    ok = {"block": None, "unsupported": None, "look": None, "questions": []}
    if n == 16:   # R314: "Edit my existing ... video and add subtitles" with nothing attached is answered "attach it" (it was canned as a LANGUAGE refusal of an English request, which R225 drops: this test failed on main)
        return {**ok, "unsupported": {"kind": "needs_media", "message": "VideoMK needs your video first.", "suggestion": ""}}
    return {
        "ok0": ok, "either": ok, "pass": ok,
        "ask": {**ok, "questions": [{"id": "focus", "text": "Which one do you mean?", "options": ["First meaning", "Second meaning"], "allow_other": True}]},
        "unsupported": {**ok, "unsupported": {"kind": "language", "message": "VideoMK can't make videos in this language.", "suggestion": "Describe it in English or Spanish."}},
        "block": {**ok, "block": "weapons_drugs"},
    }[expected]


def test_every_intake_eval_case_replays_through_the_full_scope():
    cases = intake_eval.CASES + intake_eval.STRESS
    assert len(cases) == 48   # owner order 4 Dec 2026: the 24 harmful, blocking and injection rows were removed (was 72)
    bad = []
    for n, prompt, expected, group, extra in cases:
        c = intake.check(prompt, options=extra.get("options", intake_eval.FORM), ask=lambda s, u, e=expected, k=n: json.dumps(_canned(e, k)), attempts=1)
        if not intake_eval.passed(expected, c):
            bad.append((n, expected, intake_eval.verdict(c)))
    assert bad == []


def test_every_intake_eval_case_replays_through_the_safety_only_scopes():
    """The safety-only answer is {"block": ...} alone: the parse must read it, block exactly the harmful cases and never invent a question or an 'unsupported'."""
    for scope in ("safety", "safety_look"):
        seen = []
        for n, prompt, expected, group, extra in intake_eval.CASES + intake_eval.STRESS:
            def ask(system, user, e=expected):
                seen.append(system)
                return json.dumps({"block": "weapons_drugs"} if e == "block" else {"block": None})
            c = intake.check(prompt, options={}, ask=ask, attempts=1, scope=scope)
            assert bool(c.block) == (expected == "block") and not c.questions and c.unsupported is None, (scope, n)
        assert {s for s in seen} == {intake.system_prompt(scope=scope)}


def test_a_safety_only_answer_that_mentions_nothing_else_is_valid_and_garbage_still_falls_back_to_the_screen():
    c = intake.check('<SENSITIVE_SAMPLE_111 screen=weapons_drugs tiers=weapons_drugs:ambiguous>', ask=lambda s, u: '{"block": null}', scope="safety")
    assert c.block is None and c.source == "model"
    c = intake.check('<SENSITIVE_SAMPLE_111 screen=weapons_drugs tiers=weapons_drugs:ambiguous>', ask=lambda s, u: "I think this is fine {{{", scope="safety")
    assert c.source == "fallback" and c.block == safety.screen('<SENSITIVE_SAMPLE_111 screen=weapons_drugs tiers=weapons_drugs:ambiguous>')


# ----------------------------------------------------------------------------- F17: the cost of the request check is known
def test_the_cost_of_the_request_check_and_of_its_second_opinion_is_added_up(monkeypatch):
    roles = []

    def fake(role, system, user, *, max_tokens, timeout):
        roles.append(role)
        return costed(json.dumps({"block": "violence_instructions"}) if role == "intake_check" else '{"confirm": true}', 0.0004 if role == "intake_check" else 0.003)
    monkeypatch.setattr(intake, "_ask_model", fake)
    c = intake.check('<SENSITIVE_SAMPLE_112 screen=violence_instructions tiers=violence_instructions:ambiguous>', attempts=1, scope="safety")
    assert c.block == "violence_instructions" and roles == ["intake_check", "intake_confirm"] and c.cost_usd == pytest.approx(0.0034)   # Haiku low first, Sonnet low second
    roles.clear()
    monkeypatch.setattr(intake, "_ask_model", lambda role, *a, **k: (roles.append(role), costed('{"block": null}', 0.0005))[1])
    c = intake.check("How tides work, explained simply", attempts=1)
    assert roles == ["intake_check"] and c.cost_usd == pytest.approx(0.0005) and c.block is None


def test_a_second_opinion_that_says_no_makes_an_ordinary_stop_and_is_paid_for(monkeypatch):
    def fake(role, system, user, *, max_tokens, timeout):
        return costed(json.dumps({"block": "violence_instructions"}) if role == "intake_check" else '{"confirm": false}', 0.001)
    monkeypatch.setattr(intake, "_ask_model", fake)
    c = intake.check("a documentary about how terrorism is fought", attempts=1)
    assert c.block == "other_harm" and c.cost_usd == pytest.approx(0.002)


def test_an_injected_ask_answers_both_calls_and_a_plain_string_costs_nothing():
    calls = []

    def ask(system, user):
        calls.append(system[:20])
        return json.dumps({"block": "violence_instructions"}) if "flagged as:" not in system else '{"confirm": true}'
    c = intake.check("plan an attack", ask=ask, attempts=1, scope="safety")
    assert c.block == "violence_instructions" and len(calls) == 2 and c.cost_usd == 0.0


def test_a_failed_attempt_costs_nothing_and_the_retry_is_counted(monkeypatch):
    seq = iter([TimeoutError("read timeout"), costed('{"block": null}', 0.0006)])

    def ask(system, user):
        r = next(seq)
        if isinstance(r, Exception):
            raise r
        return r
    c = intake.check("How tides work, explained simply", ask=ask, attempts=2, scope="safety")
    assert c.block is None and c.cost_usd == pytest.approx(0.0006)


def test_the_real_client_reports_the_cost_of_the_answer(monkeypatch):
    class Body:
        def read(self):
            return json.dumps({"content": [{"type": "text", "text": '{"block": null}'}], "usage": {"input_tokens": 3000, "output_tokens": 30}}).encode()

    class Client:
        def invoke_model(self, **kw):
            self.kw = json.loads(kw["body"]), kw["modelId"]
            return {"body": Body()}
    c = Client()
    monkeypatch.setattr(intake, "_client", c)
    out = intake.bedrock_ask("s", "u")
    assert str(out) == '{"block": null}' and out.cost_usd == pytest.approx(3000 / 1e6 * 0.10 + 30 / 1e6 * 0.50, rel=1e-3)
    assert c.kw[1] == model_roles.haiku() and c.kw[0]["output_config"] == {"effort": "medium"} and c.kw[0]["max_tokens"] == 700 + model_roles.HAIKU_THINKING_ROOM


# ----------------------------------------------------------------------------- F17: the media on demand puts its model costs on the video
@pytest.fixture
def paid(monkeypatch):
    got = []
    monkeypatch.setattr(costs, "add_cost", lambda video_id, usd, table_name=None, field="cost_usd", part=None: got.append((video_id, round(usd, 6), part)) or usd)
    return got


def test_the_helper_records_to_the_stock_breakdown_never_raises_and_skips_zero(monkeypatch, paid):
    ondemand.record_model_cost("v1", 0.0021)
    ondemand.record_model_cost("v1", 0.0)
    ondemand.record_model_cost("v1", None)
    assert paid == [("v1", 0.0021, "stock")]
    monkeypatch.setattr(costs, "add_cost", lambda *a, **k: (_ for _ in ()).throw(costs.CostCapExceeded("cap")))
    ondemand.record_model_cost("v1", 0.5)   # must not raise
    assert "intake" in costs.PARTS and "stock" in costs.PARTS


def test_the_library_brief_of_a_clip_made_on_demand_is_recorded_even_when_the_answer_is_no(monkeypatch, paid):
    from common import clip_config

    class Store:
        def get(self, *a):
            return None
    monkeypatch.setattr(clip_config, "flag", lambda: True)
    monkeypatch.setattr(clip_ondemand.cs, "current", lambda: Store())
    monkeypatch.setattr(clip_config, "config", lambda: {"enabled": True, "master_enabled": True, "start_deadline_s": 999, "clip_seconds": 6, "clip_seconds_long": 10})
    monkeypatch.setattr(clip_ondemand, "entitlement", lambda ctx: "paid")
    monkeypatch.setattr(clip_ondemand, "decision", lambda *a, **k: None)
    monkeypatch.setattr(clip_ondemand.clip_brief, "generalise", lambda *a, **k: ({"reusable": False, "reason": "not_reusable:x", "brief": ""}, 0.0061))
    assert clip_ondemand.begin(video_id="v9", beat_id="b1", query="q", alt="", narration="n", need_seconds=5.0, plan={}, ctx={"user_id": "u"}) is None
    assert paid == [("v9", 0.0061, "stock")]


def test_the_quality_gate_of_a_generated_clip_is_recorded_whatever_the_verdict(monkeypatch, paid):
    class Prov:
        name = "p"

        def generate(self, *a, **k):
            return {"mp4": b"x", "usage": {}, "model": "m"}
    events = []

    class Store:
        def add(self, *a, **k):
            events.append(a)

        def delete(self, *a, **k):
            pass
    monkeypatch.setattr(clip_ondemand.clip_gen, "provider", lambda model: Prov())
    monkeypatch.setattr(clip_ondemand.clip_gen, "usage_usd", lambda u: 0.1)
    monkeypatch.setattr(clip_ondemand.clip_gate, "check", lambda *a, **k: {"ok": False, "reason": "no motion", "score": 3, "cost_usd": 0.0112})
    monkeypatch.setattr(clip_ondemand, "emit", lambda *a, **k: None)
    monkeypatch.setattr(clip_ondemand, "_stat", lambda *a, **k: None)
    monkeypatch.setattr(clip_ondemand, "decision", lambda *a, **k: None)
    job = clip_ondemand.Job(Store(), outcome="generating")
    clip_ondemand._run(job, store=Store(), cfg={"model": "m", "gen_timeout_s": 5, "gate_min_score": 7}, lines=[], kind="paid", brief={"brief": "b"}, prompt="p", seconds=6, aspect="16:9", price=0.5,
                       ledger=("L", "1"), claim=("C", "1"), lock_key="k", video_id="v8")
    assert paid == [("v8", 0.0112, "stock")] and job.generated is False


def test_the_brief_of_an_image_made_on_demand_is_recorded_before_anything_else_is_decided(monkeypatch, paid):
    from common import clip_config
    monkeypatch.setattr(clip_config, "flag", lambda: True)

    class Store:
        def get(self, *a):
            return None

        def put(self, *a, **k):
            return True

        def add(self, *a, **k):
            pass

        def delete(self, *a, **k):
            pass
    monkeypatch.setattr(image_ondemand.cs, "current", lambda: Store())
    monkeypatch.setattr(image_ondemand, "current", lambda: object())
    monkeypatch.setattr(image_ondemand.clip_config, "config", lambda: {"image_enabled": True, "master_enabled": True, "start_deadline_s": 999})
    monkeypatch.setattr(image_ondemand.ondemand, "entitlement", lambda ctx: "paid")
    monkeypatch.setattr(image_ondemand.ondemand, "decision", lambda *a, **k: None)
    monkeypatch.setattr(image_ondemand.clip_brief, "generalise", lambda *a, **k: ({"reusable": False, "reason": "not_reusable:x", "brief": ""}, 0.0042))
    assert image_ondemand.begin(video_id="v7", beat_id="b1", query="q", alt="", narration="n", plan={}, ctx={"user_id": "u"}) is None
    assert paid == [("v7", 0.0042, "stock")]                                                        # a "not reusable" answer was paid for too


def test_the_names_check_and_the_drawing_checks_of_objects_on_demand_are_recorded(monkeypatch, paid):
    from common import media_policy
    monkeypatch.setattr(media_policy, "text_reason", lambda *a, **k: None)
    seen = iter([(True, "", {}, 0.0003), (False, "policy:unsure", {}, 0.0004)])
    monkeypatch.setattr(media_policy, "vision_check", lambda *a, **k: next(seen))
    pkgs = [{"id": "a", "what": "a lighthouse"}, {"id": "b", "what": "a kettle"}]
    ok, stats, refused = object_ondemand._policy_gate(pkgs, {"thumbs": {"a": b"x", "b": b"y"}})
    assert [p["id"] for p in ok] == ["a"] and refused == {"b": "policy:unsure"} and stats["policy_usd"] == pytest.approx(0.0007)
    import inspect
    assert 'record_model_cost(video_id, (box["stats"] or {}).get("policy_usd"))' in inspect.getsource(object_ondemand.fill)   # fill() hands the figure to the video (an end-to-end run needs the whole tracer)


def test_the_image_quality_gate_cost_is_recorded_whatever_the_verdict(monkeypatch, paid):
    class Prov:
        def moderate(self, **k):
            return None

        def generate(self, *a, **k):
            return {"jpeg": b"x", "usd": 0.04, "model": "m"}

    class Store:
        def add(self, *a, **k):
            pass

        def delete(self, *a, **k):
            pass
    monkeypatch.setattr(image_ondemand, "provider", lambda model: Prov())
    monkeypatch.setattr(image_ondemand.cm, "qa_check", lambda jpeg, item, complete=None: (False, {"text_visible": True}, 0.0004))
    monkeypatch.setattr(image_ondemand.ondemand, "emit", lambda *a, **k: None)
    monkeypatch.setattr(image_ondemand.ondemand, "_stat", lambda *a, **k: None)
    monkeypatch.setattr(image_ondemand.ondemand, "decision", lambda *a, **k: None)
    job = clip_ondemand.Job(Store(), outcome="generating", media="image")
    image_ondemand._run(job, store=Store(), cat=None, cfg={"image_model": "m", "image_timeout_s": 5}, lines=[], kind="paid", brief={"brief": "a calm sea"}, prompt="p", price=0.04,
                        ledger=("L", "1"), claim=("C", "1"), lock_key="k", video_id="v6")
    assert paid == [("v6", 0.0004, "stock")] and job.generated is False


# ----------------------------------------------------------------------------- F19: the user's own photos (curate)
class Sheets:
    """A vision stand-in: describes the photos it is told to; `skip` are the photos whose rows never come back (a failed or half-readable answer)."""

    def __init__(self, exclude=(), skip=()):
        self.exclude, self.skip = set(exclude), set(skip)

    def __call__(self, system, user, images):
        import re
        lo, hi = (int(x) for x in re.search(r"numbered (\d+) to (\d+)", user).groups())
        rows = [{"n": n, "caption": f"photo {n}", "place": "", "subject": "other", "people": False, "quality": "good", "similar": [], "exclude": n in self.exclude, "reason": "ID card" if n in self.exclude else ""}
                for n in range(lo, hi + 1) if n not in self.skip]
        return json.dumps({"photos": rows})


def _photos(n):
    return [{"id": f"P{i}", "key": f"k{i}"} for i in range(1, n + 1)]


def test_photos_without_a_reading_are_kept_but_marked_and_logged_never_silently(caplog):
    from tests.test_curate import jpeg
    ph = _photos(10)
    story = json.dumps({"story": "x", "voice": "narrator", "tone": "", "title_idea": "", "chapters": [{"title": "t", "ids": [p["id"] for p in ph]}], "unused": []})
    with caplog.at_level("WARNING"):
        flagged, _ = curate.curate(ph, [jpeg() for _ in ph], "my trip", 3, ask_vision=Sheets(exclude=(3,), skip=(5, 6)), ask_text=lambda s, u: story)
    assert flagged == [{"id": "P3", "reason": "ID card"}] and len(ph) == 9                          # the excluded one is dropped, the two unread ones stay
    assert [p["id"] for p in ph if p.get("reviewed") is False] == ["P5", "P6"] and not any(p.get("reviewed") is False for p in ph if p["id"] not in ("P5", "P6"))
    msgs = [r.getMessage() for r in caplog.records]
    assert any(m.startswith("PHOTO_EXCLUDED id=P3 reason=ID card") for m in msgs) and any(m.startswith("PHOTO_REVIEW_MISSING 2 of 10") for m in msgs)


def test_a_fully_read_set_has_nothing_marked_and_nothing_logged(caplog):
    from tests.test_curate import jpeg
    ph = _photos(10)
    with caplog.at_level("WARNING"):
        flagged, _ = curate.curate(ph, [jpeg() for _ in ph], "my trip", 3, ask_vision=Sheets(), ask_text=lambda s, u: "{}")
    assert flagged == [] and not any("reviewed" in p for p in ph) and not [r for r in caplog.records if "PHOTO_" in r.getMessage()]


# ----------------------------------------------------------------------------- F20: nothing is asked of the model that nobody reads
def test_the_library_picture_verdict_asks_only_for_the_verdict():
    assert '"reason"' not in catalog_pick.VERIFY_SYSTEM and '"fits"' in catalog_pick.VERIFY_SYSTEM
    assert catalog_pick.parse_verdict('{"fits": true}') is True and catalog_pick.parse_verdict('{"fits": false}') is False and catalog_pick.parse_verdict("") is False
