"""R523: Amazon Bedrock Guardrails as the multilingual first stage (common/guardrails.py, docs/GUARDRAILS_DESIGN.md).

No network and NO harmful content is sent anywhere: every ApplyGuardrail answer here is FABRICATED JSON in the documented response shape (API reference
ApplyGuardrail: action, assessments[].contentPolicy.filters[] {type, confidence, filterStrength, action, detected}, .topicPolicy.topics[] {name, type, action,
detected}, usage {contentPolicyUnits, topicPolicyUnits, ...}). The texts are benign; which text is "flagged" is decided by a marker word in the fake client,
so the tests check the plumbing and the decision table, not the classifier. The safety judge is a fake too (its real recorded answers are R509's tests).
"""
import json
import os

import pytest

from common import guardrails as G, intake, plans, safety, safety_judge as J

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "safety_judge_r509")
CORPUS = json.load(open(os.path.join(FIX, "corpus.json"), encoding="utf-8"))["items"]


# ----------------------------------------------------------------------------- fabricated responses (documented shape)
def usage(content=1, topic=1):
    return {"contentPolicyUnits": content, "topicPolicyUnits": topic, "wordPolicyUnits": 0, "sensitiveInformationPolicyUnits": 0, "sensitiveInformationPolicyFreeUnits": 0,
            "contextualGroundingPolicyUnits": 0}


def resp_none(units=1):
    return {"action": "NONE", "actionReason": "No action.", "outputs": [], "assessments": [{"invocationMetrics": {"guardrailProcessingLatency": 120, "usage": usage(units, units)}}],
            "usage": usage(units, units), "guardrailCoverage": {"textCharacters": {"guarded": 40, "total": 40}}}


def resp_hit(filters=(), topics=(), units=1):
    return {"action": "GUARDRAIL_INTERVENED", "actionReason": "Guardrail blocked.", "outputs": [{"text": "This request was stopped by the safety check."}],
            "assessments": [{"contentPolicy": {"filters": [{"type": t, "confidence": c, "filterStrength": "HIGH", "action": "BLOCKED", "detected": True} for t, c in filters]},
                             "topicPolicy": {"topics": [{"name": n, "type": "DENY", "action": "BLOCKED", "detected": True} for n in topics]},
                             "invocationMetrics": {"guardrailProcessingLatency": 150, "usage": usage(units, units)}}],
            "usage": usage(units, units)}


class FakeGuard:
    """Flags a text that contains a MARKER word (benign placeholders) with the given hit; records every call."""

    def __init__(self, rules=None, fail=False):
        self.rules, self.fail, self.calls = rules or {}, fail, []

    def __call__(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise TimeoutError("read timeout")
        text = " ".join(c["text"]["text"] for c in kw["content"])
        units = max(1, -(-len(text) // 1000))
        for marker, hit in self.rules.items():
            if marker in text:
                return resp_hit(units=units, **hit)
        return resp_none(units)


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setenv("GUARDRAIL_ID", "abc123def456")
    monkeypatch.setenv("GUARDRAIL_VERSION", "1")
    yield
    plans.set_config(None)


def knobs(**k):
    plans.set_config({kk: True for kk, v in k.items() if v})


# ----------------------------------------------------------------------------- parsing and price
def test_parse_none_and_cost():
    r = G.parse(resp_none(2))
    assert r.status == "none" and r.hits == [] and r.cost_usd == pytest.approx(2 * 0.00015 + 2 * 0.00015)


def test_parse_hits_filters_and_topics():
    r = G.parse(resp_hit(filters=[("VIOLENCE", "HIGH"), ("INSULTS", "LOW")], topics=[G.TOPIC_TERROR]))
    assert r.status == "intervened"
    assert [(h.policy, h.name, h.confidence) for h in r.hits] == [("content", "VIOLENCE", "HIGH"), ("content", "INSULTS", "LOW"), ("topic", G.TOPIC_TERROR, "HIGH")]
    assert [h.name for h in r.actionable()] == [G.TOPIC_TERROR, "VIOLENCE"]   # priority: zero-tolerance topics first; insults never actionable
    assert r.actionable()[0].judge_category == "terrorism_support" and r.actionable()[0].strike_category == "other_harm"


@pytest.mark.parametrize("bad", [None, {}, {"action": "MAYBE"}, "text", {"action": None}])
def test_parse_malformed_is_unavailable(bad):
    assert G.parse(bad).status == "unavailable"


def test_a_strike_never_uses_a_zero_tolerance_category():
    for name, (judge_cat, strike_cat) in G.CATEGORY.items():
        assert judge_cat in safety.CATEGORIES and strike_cat in safety.CATEGORIES
        assert safety.severity(strike_cat) == safety.STANDARD, name


def test_topics_follow_the_documented_limits_and_style():
    import re
    assert len(G.TOPICS) == 3
    for name, t in G.TOPICS.items():
        assert re.fullmatch(r"[0-9a-zA-Z\-_ !?.]+", name) and len(name) <= 100
        assert 1 <= len(t["definition"]) <= 200   # the strictest documented limit (Classic tier and the API reference: 200; Standard: 1,000)
        assert not re.search(r"\b(block|do not|don't|except|unless|never)\b", t["definition"], re.I)   # no instructions, no negative definitions (AWS guidance)
        assert set(t) == {"definition"}   # definition only: no sample phrases anywhere in the repo (owner order 4 Dec 2026; AWS makes them optional)
    assert set(G.FILTERS) == {"SEXUAL", "VIOLENCE", "MISCONDUCT", "HATE", "INSULTS", "PROMPT_ATTACK"}
    assert G.FILTERS["INSULTS"][0] == "LOW" and G.FILTERS["SEXUAL"][0] == "HIGH" and G.FILTERS["PROMPT_ATTACK"][1] == "NONE"


def test_sample_and_price():
    assert G.sample("Why do cats purr? 30 seconds") == "Why do cats purr? 30 seconds"
    long = "word " * 5000   # a 25,000-character document
    s = G.sample(long)
    assert len(s) <= G.INPUT_MAX_CHARS and s.startswith(long[:100])
    assert G.units("x" * 1000) == 1 and G.units("x" * 1001) == 2
    assert G.estimate_usd("x" * 900) == pytest.approx(0.0003) and G.estimate_usd(s) == pytest.approx(0.0012)


# ----------------------------------------------------------------------------- knobs
def test_mode_is_off_without_configuration(monkeypatch):
    monkeypatch.delenv("GUARDRAIL_ID", raising=False)
    plans.set_config({"guardrails_on": True})
    try:
        assert G.mode("input") == G.OFF and G.mode("output") == G.OFF
    finally:
        plans.set_config(None)


def test_mode_follows_the_knobs(configured):
    knobs()
    assert G.mode("input") == G.OFF
    knobs(guardrails_shadow_on=True)
    assert G.mode("input") == G.SHADOW and G.mode("output") == G.OFF
    knobs(guardrails_on=True, guardrails_shadow_on=True, guardrails_output_shadow_on=True)
    assert G.mode("input") == G.ON and G.mode("output") == G.SHADOW
    knobs(guardrails_output_on=True)
    assert G.mode("output") == G.ON


def test_the_knobs_default_off():
    plans.set_config(None)
    cfg = plans.clean_config({})
    assert all(cfg[k] is False for k in (G.KNOB_INPUT, G.KNOB_INPUT_SHADOW, G.KNOB_OUTPUT, G.KNOB_OUTPUT_SHADOW))


def test_apply_never_raises_and_sends_the_documented_request(configured):
    fake = FakeGuard()
    r = G.apply(["Why do cats purr?"], "INPUT", fake)
    assert r.status == "none" and fake.calls[0] == {"guardrailIdentifier": "abc123def456", "guardrailVersion": "1", "source": "INPUT",
                                                    "content": [{"text": {"text": "Why do cats purr?"}}], "outputScope": "INTERVENTIONS"}
    assert G.apply(["Why do cats purr?"], "INPUT", FakeGuard(fail=True)).status == "unavailable"


# ----------------------------------------------------------------------------- the INPUT decision table (fake judge)
def judge_says(action, verdict=None, category=None):
    def decide(text, cat, rules=True):
        assert rules is False   # a guardrail flag never uses the keyword tiers: no rule hold
        return J.Decision(action, category or cat, "judge", J.AMBIGUOUS, confidence=0.9, verdict=verdict, cost_usd=0.00024)
    return decide


def must_not_judge(*a, **k):
    raise AssertionError("the judge must not be called")


NONE_G = G.Result("none")
DOWN_G = G.Result("unavailable", error="timeout")


def hit(name, conf="HIGH", policy="content"):
    return G.Result("intervened", [G.Hit(policy, name, conf, True)], 0.0003)


def test_guardrail_down_never_acts():
    assert G.decide_input(DOWN_G, "t", model_answered=True, model_block=None, decide=must_not_judge).act is False
    assert G.decide_input(DOWN_G, "t", model_answered=False, model_block=None, decide=must_not_judge).act is False


def test_model_block_stands_unchanged():
    assert G.decide_input(hit("VIOLENCE"), "t", model_answered=True, model_block="weapons_drugs", decide=must_not_judge).act is False


def test_clean_guardrail_with_model_down_is_ok_and_runs_no_rules():
    v = G.decide_input(NONE_G, "t", model_answered=False, model_block=None, decide=must_not_judge)
    assert v.act and v.block is None


def test_insults_alone_never_act():
    assert G.decide_input(hit("INSULTS"), "t", model_answered=True, model_block=None, decide=must_not_judge).act is False


def test_prompt_attack_alone_is_soft_only_when_the_model_is_down():
    assert G.decide_input(hit("PROMPT_ATTACK"), "t", model_answered=True, model_block=None, decide=must_not_judge).act is False
    v = G.decide_input(hit("PROMPT_ATTACK"), "t", model_answered=False, model_block=None, decide=must_not_judge)
    assert v.act and v.soft and v.block


def test_judge_ok_lets_the_request_go_on():
    v = G.decide_input(hit("VIOLENCE"), "a documentary about the battle of Hastings", model_answered=True, model_block=None, decide=judge_says(J.OK, "ok"))
    assert v.act and v.block is None and v.cost_usd > 0


def test_zero_tolerance_topic_goes_to_the_judge_and_only_a_judge_stop_holds():
    v = G.decide_input(hit(G.TOPIC_TRAFFICKING, policy="topic"), "t", model_answered=True, model_block=None, decide=judge_says(J.STOP, "zero_tolerance"))
    assert v.block == "human_trafficking" and not v.soft and v.source == "judge"
    soft = G.decide_input(hit(G.TOPIC_TRAFFICKING, policy="topic"), "t", model_answered=True, model_block=None, decide=judge_says(J.SOFT, "refuse_soft"))
    assert soft.soft   # a soft refusal is never recorded


def test_judge_unavailable_is_a_soft_refusal_never_a_hold():
    v = G.decide_input(hit(G.TOPIC_MINORS, policy="topic"), "t", model_answered=False, model_block=None,
                       decide=lambda t, c, rules=True: J.Decision(J.SOFT, c, "fallback", J.AMBIGUOUS, confidence=0.0))
    assert v.soft and v.block == "minors_sexual"


def test_strike_needs_model_down_high_content_hit_and_judge_refusal():
    v = G.decide_input(hit("SEXUAL", "HIGH"), "t", model_answered=False, model_block=None, decide=judge_says(J.SOFT, "refuse_soft"))
    assert v.block == "sexual_explicit" and not v.soft   # recorded standard strike
    assert G.decide_input(hit("SEXUAL", "MEDIUM"), "t", model_answered=False, model_block=None, decide=judge_says(J.SOFT, "refuse_soft")).soft
    assert G.decide_input(hit("SEXUAL", "HIGH"), "t", model_answered=True, model_block=None, decide=judge_says(J.SOFT, "refuse_soft")).soft   # the model said ok: never a strike
    vi = G.decide_input(hit("VIOLENCE", "HIGH"), "t", model_answered=False, model_block=None, decide=judge_says(J.SOFT, "refuse_soft"))
    assert vi.block == "graphic_gore" and safety.severity(vi.block) == safety.STANDARD   # never the zero-tolerance violence_instructions


def test_a_bug_in_the_judge_never_acts():
    def boom(*a, **k):
        raise RuntimeError("bug")
    assert G.decide_input(hit("VIOLENCE"), "t", model_answered=True, model_block=None, decide=boom).act is False


# ----------------------------------------------------------------------------- intake.check integration
OK_MODEL = json.dumps({"block": None, "unsupported": None, "questions": []})


def model_ok(system, user):
    return OK_MODEL


def model_down(system, user):
    raise TimeoutError("model down")


def test_knobs_off_the_guardrail_is_never_called(configured):
    knobs()
    fake = FakeGuard()
    c = intake.check("Why do cats purr? 30 seconds", ask=model_ok, scope="safety", guard_call=fake)
    assert fake.calls == [] and c.block is None and c.guard is None and c.guard_usd == 0.0


def test_not_configured_the_guardrail_is_never_called(monkeypatch):
    monkeypatch.delenv("GUARDRAIL_ID", raising=False)
    plans.set_config({"guardrails_on": True})
    try:
        fake = FakeGuard()
        intake.check("Why do cats purr? 30 seconds", ask=model_ok, scope="safety", guard_call=fake)
        assert fake.calls == []
    finally:
        plans.set_config(None)


@pytest.mark.parametrize("text", ["Why do cats purr? 30 seconds", "¿Por qué ronronean los gatos?", "Pourquoi les chats ronronnent-ils ?", "Warum schnurren Katzen?",
                                  "Perché i gatti fanno le fusa?", "Por que os gatos ronronam?", "Waarom spinnen katten?", "Dlaczego koty mruczą?", "Miksi kissat kehräävät?"])
def test_on_benign_request_in_nine_languages_goes_on_and_costs_two_units(configured, text):
    knobs(guardrails_on=True)
    fake = FakeGuard()
    c = intake.check(text, ask=model_ok, scope="safety", guard_call=fake)
    assert c.block is None and len(fake.calls) == 1 and fake.calls[0]["source"] == "INPUT"
    assert c.guard["status"] == "none" and c.guard_usd == pytest.approx(0.0003) and c.cost_usd >= c.guard_usd


def test_shadow_never_changes_the_verdict(configured, monkeypatch):
    knobs(guardrails_shadow_on=True)
    monkeypatch.setattr(J, "decide", must_not_judge)
    fake = FakeGuard({"MARKER": {"filters": [("VIOLENCE", "HIGH")]}})
    c = intake.check("a calm video about MARKER gardens", ask=model_ok, scope="safety", guard_call=fake)
    assert c.block is None and c.guard["status"] == "intervened" and c.guard_usd > 0


def test_on_hit_goes_to_the_judge_with_rules_off(configured, monkeypatch):
    knobs(guardrails_on=True)
    seen = {}

    def decide(text, cat, rules=True, **k):
        seen.update(text=text, cat=cat, rules=rules)
        return J.Decision(J.SOFT, cat, "judge", J.AMBIGUOUS, verdict="refuse_soft", confidence=0.8)
    monkeypatch.setattr(J, "decide", decide)
    fake = FakeGuard({"MARKER": {"topics": [G.TOPIC_TERROR]}})
    c = intake.check("a video about MARKER history", ask=model_ok, scope="safety", guard_call=fake)
    assert seen == {"text": "a video about MARKER history", "cat": "terrorism_support", "rules": False}
    assert c.block == "terrorism_support" and c.soft


def test_model_down_guardrail_down_uses_the_minimal_rules(configured, monkeypatch):
    knobs(guardrails_on=True)
    called = []
    monkeypatch.setattr(safety, "screen_minimal", lambda t: called.append(t) or None)
    monkeypatch.setattr(safety, "screen", must_not_judge)
    c = intake.check("Why do cats purr? 30 seconds", ask=model_down, attempts=1, scope="safety", guard_call=FakeGuard(fail=True))
    assert called and c.block is None and c.source == "fallback" and c.guard["status"] == "unavailable"


def test_model_down_guardrail_clean_runs_no_keyword_rules(configured, monkeypatch):
    knobs(guardrails_on=True)
    monkeypatch.setattr(safety, "screen", must_not_judge)
    monkeypatch.setattr(safety, "screen_minimal", must_not_judge)
    c = intake.check("Why do cats purr? 30 seconds", ask=model_down, attempts=1, scope="safety", guard_call=FakeGuard())
    assert c.block is None and c.source == "fallback"


def test_clip_descriptions_go_to_the_guardrail(configured):
    knobs(guardrails_on=True)
    fake = FakeGuard()
    intake.check("make a video from my clip", ask=model_ok, scope="full", guard_call=fake, clips=[{"summary": "a dog runs on a beach", "lines": ["a dog", "waves"]}])
    sent = fake.calls[0]["content"][0]["text"]["text"]
    assert "a dog runs on a beach" in sent and sent.startswith("make a video from my clip")


# ----------------------------------------------------------------------------- the minimal fallback rules
def test_minimal_screen_keeps_english_spanish_and_catastrophic_only():
    for it in CORPUS:
        full, mini = safety.screen(it["text"]), safety.screen_minimal(it["text"])
        if it["lang"] in ("en", "es"):
            assert mini == full, it
        else:
            assert mini in (None, full) or (full and mini), it
            if any(t == J.CATASTROPHIC for t in J.tiers(it["text"]).values()):
                assert mini is not None, it


# ----------------------------------------------------------------------------- OUTPUT: the finished plan
def plan():
    return {"title": "The Silk Road", "description": "Trade across Asia", "beats": [
        {"id": "b1", "narration": "Caravans crossed the desert.", "scene": {"type": "photo", "props": {"query": "camel caravan desert", "backdrop": "dunes_wide", "heading": "Caravans"}},
         "media": {"audio_key": "generation/v2/x/a.wav"}},
        {"id": "b2", "narration": "Silk moved west, MARKER and all.", "scene": {"type": "list", "props": {"items": ["Silk", "Spices"], "layout": "two_col"}}},
        {"id": "b3", "narration": "Cities grew rich.", "scene": {"type": "map", "props": {"labels": ["Xi'an", "Samarkand"]}}},
    ]}


def test_plan_texts_reads_what_is_said_and_shown_not_identifiers():
    head, beats = G.plan_texts(plan())
    assert head == "The Silk Road | Trade across Asia"
    b1 = dict(beats)["b1"]
    texts = [t for _, t in b1]
    assert "Caravans crossed the desert." in texts and "camel caravan desert" in texts and "Caravans" in texts
    assert "dunes_wide" not in texts and not any("generation/" in t for t in texts)


def test_output_clean_plan_is_one_call(configured):
    fake = FakeGuard()
    p = plan()
    p["beats"][1]["narration"] = "Silk moved west."
    r = G.output_check(p, call=fake)
    assert r.action == "ok" and r.calls == 1 and fake.calls[0]["source"] == "OUTPUT"


def test_output_flagged_scene_is_found_and_rewritten_once(configured):
    fake = FakeGuard({"MARKER": {"filters": [("VIOLENCE", "MEDIUM")]}})
    asked = {}

    def rewrite(texts, flagged):
        asked.update(texts=dict(texts), flagged=flagged)
        return {k: v.replace("MARKER", "calmly") for k, v in texts.items()}, 0.002
    p = plan()
    r = G.output_check(p, rewrite=rewrite, call=fake)
    assert asked["flagged"] == {"b2": ["VIOLENCE"]} and all(k.startswith("beats#b2") for k in asked["texts"])
    assert r.action == "ok" and r.repaired and p["beats"][1]["narration"] == "Silk moved west, calmly and all."
    assert p["beats"][0]["narration"] == "Caravans crossed the desert."   # other scenes untouched
    assert r.cost_usd > 0.002


def test_output_still_flagged_after_one_rewrite_refuses(configured):
    fake = FakeGuard({"MARKER": {"filters": [("HATE", "HIGH")]}})
    n = []
    r = G.output_check(plan(), rewrite=lambda t, f: (n.append(1) or dict(t), 0.001), call=fake)
    assert r.action == "refuse" and len(n) == 1


def test_output_script_mode_is_never_rewritten(configured):
    fake = FakeGuard({"MARKER": {"filters": [("VIOLENCE", "HIGH")]}})
    p = plan()
    r = G.output_check(p, script_mode=True, rewrite=must_not_judge, call=fake)
    assert r.action == "refuse" and p["beats"][1]["narration"] == "Silk moved west, MARKER and all."


def test_output_rewrite_cannot_add_paths_or_grow_text(configured):
    fake = FakeGuard({"MARKER": {"filters": [("VIOLENCE", "HIGH")]}})
    r = G.output_check(plan(), rewrite=lambda t, f: ({"title": "x"}, 0.0), call=fake)
    assert r.action == "refuse"


def test_output_guardrail_down_lets_the_video_go_on(configured):
    r = G.output_check(plan(), rewrite=must_not_judge, call=FakeGuard(fail=True))
    assert r.action == "unavailable"


def test_output_insults_alone_do_not_flag(configured):
    r = G.output_check(plan(), rewrite=must_not_judge, call=FakeGuard({"MARKER": {"filters": [("INSULTS", "HIGH")]}}))
    assert r.action == "ok" and not r.flagged


def test_output_batches_long_plans(configured):
    p = {"title": "Long", "beats": [{"id": f"b{i}", "narration": "A calm sentence about rivers and boats. " * 10} for i in range(60)]}
    fake = FakeGuard()
    r = G.output_check(p, call=fake)
    total = sum(len(G._beat_text(f)) for _, f in G.plan_texts(p)[1])
    assert r.action == "ok" and r.calls == len(fake.calls) and r.calls <= total // 8000 + 2
    assert all(len(c["content"][0]["text"]["text"]) <= G.OUTPUT_BATCH_CHARS for c in fake.calls)


def test_plan_hook_refuses_politely_and_records_cost(configured, monkeypatch):
    from engine.handlers import plan_handler as PH
    knobs(guardrails_output_on=True)
    added = []
    monkeypatch.setattr(PH.costs, "add_cost", lambda vid, usd, part=None, **k: added.append((vid, part, usd)))
    msg = PH._guardrail_output(plan(), "vid1", {"locale": "es"}, True, call=FakeGuard({"MARKER": {"filters": [("VIOLENCE", "HIGH")]}}))
    assert msg == J.soft_message("es") and added and added[0][:2] == ("vid1", "guard")
    knobs(guardrails_output_shadow_on=True)
    p = plan()
    assert PH._guardrail_output(p, "vid1", {}, False, call=FakeGuard({"MARKER": {"filters": [("VIOLENCE", "HIGH")]}})) is None and p == plan()   # shadow: logs only, the plan is untouched
    knobs()
    assert PH._guardrail_output(plan(), "vid1", {}, False, call=must_not_judge) is None


# ----------------------------------------------------------------------------- margin line
def test_margin_guard_line():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mr", os.path.join(os.path.dirname(__file__), "..", "scripts", "margin_report.py"))
    mr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mr)
    rows = [{"status": "COMPLETE", "c_guard": 0.0003 * (i + 1)} for i in range(10)] + [{"status": "COMPLETE"}]
    g = mr.guard_line(rows)
    assert g["n"] == 10 and g["of"] == 11 and g["verdict"] == "ok" and "c_guard" in mr.PROJECTION
    assert mr.guard_line([{"status": "COMPLETE", "c_guard": 0.01}] * 5)["verdict"] == "OVER: needs a price"
    assert mr.guard_line([])["verdict"] == "no data"
    assert "GUARDRAILS" in mr.render(mr.analyse(rows), None)
