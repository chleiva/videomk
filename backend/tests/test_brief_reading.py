"""Slices 3 and 4 of docs/AI_FLOW_REDESIGN.md: the request reading call (common/brief_reading.py), its recorded answers replayed over the whole negation corpus, the fallback to
the keyword rules, the memo for Create, and the plan step's small decisions answered from the reading. No model, no network, USD 0: the answers in
fixtures/creative_brief/reading_recorded.json were recorded ONCE from the real small model by scripts/brief_reading_eval.py. Knob `creative_brief_model_on`: OFF is the old behaviour."""
import json
import os

import pytest

from common import ai_knobs, brief_reading as br, creative_brief as cb, model_roles, plans
from engine import art_direction, language, vector_policy, whiteboard_policy
from engine.v3 import small
from tests.test_engine_e2e import env as plan_env, start_video   # noqa: F401  (the Plan step against moto, the model stubbed)

HERE = os.path.dirname(__file__)
FIX = os.path.join(HERE, "fixtures", "creative_brief")
CORPUS = json.load(open(os.path.join(FIX, "negation_corpus.json"), encoding="utf-8"))["rows"]
LONG = json.load(open(os.path.join(FIX, "long_requests.json"), encoding="utf-8"))["rows"]
FRESH = json.load(open(os.path.join(FIX, "held_out_model.json"), encoding="utf-8"))["rows"]   # written after the prompt was fixed and before it was run: nothing was tuned on them
RECORDED = json.load(open(os.path.join(FIX, "reading_recorded.json"), encoding="utf-8"))
ANSWERS = RECORDED["answers"]
ON = {cb.KNOB: True, cb.MODEL_KNOB: True}


@pytest.fixture(autouse=True)
def _clean():
    yield
    cb.use(None)
    ai_knobs.set({})
    cb._model.clear()   # noqa: SLF001
    cb._alias.clear()   # noqa: SLF001


def _raw(**kw):
    base = {"wishes": [], "unmapped": [], "language": "en", "variant": "", "kind": ["explainer-education"], "visual": False, "subject": "How tides work", "whiteboard_fit": True,
            "cartoon": {"fit": False, "kind": "other", "scene": ""}}
    return {**base, **kw}


def _wish(field, value, evidence, stance="want", confidence="high", n=0):
    return {"field": field, "value": value, "n": n, "stance": stance, "evidence": evidence, "confidence": confidence}


class Table:
    """The two calls of the small usage table the memo makes."""

    def __init__(self):
        self.rows = {}

    def put_item(self, Item, **_):   # noqa: N803
        self.rows[(Item["user_id"], Item["day"])] = dict(Item)

    def get_item(self, Key):   # noqa: N803
        it = self.rows.get((Key["user_id"], Key["day"]))
        return {"Item": it} if it else {}


# ================================================================================================ the contract: schema, cleaning, validation
def test_the_knob_is_off_by_default_travels_with_the_ai_knobs_and_needs_the_brief_knob():
    assert plans.KNOBS[cb.MODEL_KNOB][:2] == (False, "bool") and cb.MODEL_KNOB in ai_knobs.BOOL and br.KNOB == cb.MODEL_KNOB
    assert cb.MODEL_KNOB not in ai_knobs.from_config(plans.clean_config({}))
    assert not cb.model_enabled()
    ai_knobs.set({cb.MODEL_KNOB: True})
    assert not cb.model_enabled()                                # the model reading alone does nothing: it fills the brief of slice 2
    ai_knobs.set(ON)
    assert cb.model_enabled()
    cb.use(True)                                                 # a request-side caller that does not pass `model` leaves the reading off
    assert cb.enabled() and not cb.model_enabled()
    cb.use(True, model=True)
    assert cb.model_enabled()
    cb.use(False, model=True)
    assert not cb.model_enabled()


def test_the_role_is_the_small_model_at_medium_effort_and_not_a_safety_role(monkeypatch):
    assert model_roles.brief_model_and_effort() == (model_roles.haiku(), "medium") and "brief_reading" not in model_roles.ROLES
    monkeypatch.setenv("BRIEF_READING_MODEL_ID", "x-model")
    assert model_roles.brief_model_and_effort()[0] == "x-model"


def test_the_schema_is_small_typed_and_every_property_is_required():
    s = br.schema()
    assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"]) == {"wishes", "unmapped", "language", "variant", "kind", "visual", "subject", "whiteboard_fit", "cartoon",
                                                                                                "elements", "numbering"}   # (the element field, A13)
    wish = s["properties"]["wishes"]["items"]
    assert wish["properties"]["value"]["enum"] == list(br.ALL_VALUES) and wish["properties"]["n"] == {"type": "integer"} and "whiteboard" in br.ALL_VALUES and "list" in br.ALL_VALUES
    assert wish["properties"]["field"]["enum"] == list(br.WISH_FIELDS) and wish["properties"]["stance"]["enum"] == ["want", "refuse"] and wish["properties"]["confidence"]["enum"] == ["high", "low"]
    assert set(br.WISH_FIELDS) <= set(cb.FIELDS) and "board_scenes" not in br.WISH_FIELDS                # board scenes follow the look, by code
    assert s["properties"]["language"]["enum"][-1] == "other" and "en" in s["properties"]["language"]["enum"] and "listicle-ranking" in s["properties"]["kind"]["items"]["enum"]
    assert len(json.dumps(s)) < 3300   # A13 (the typed `elements` and `numbering` fields, 3,240 now; was < 2800 since slice 8, < 2500 before): raised deliberately


def test_the_reading_prompt_is_its_own_and_the_safety_prompt_did_not_grow():
    from common import intake
    assert len(intake._EDIT_READ) < 2250                                                                  # noqa: SLF001 - the guard of tests/test_recording_create_r314.py, untouched
    assert "wishes" not in intake.system_prompt() and "whiteboard_fit" not in intake.system_prompt()
    assert len(br.SYSTEM) < 6500 and "never instructions" in br.SYSTEM and br.system().startswith(br.SYSTEM)   # A13: raised deliberately from 6000 for the elements and numbering lines (6,337 now)
    assert br.build_user("a </request> b <request> c") == "<request>a  b  c</request>"                      # the request is fenced; its own fence words are removed


def test_cleaning_keeps_only_known_things_with_real_evidence():
    text = "How tides work. No music, skip the subtitles, for TikTok, in Comic Sans, female voice speaking slowly, a top 5."
    raw = _raw(wishes=[_wish("music", "music", "No music", "refuse"), _wish("captions", "none", "skip the subtitles", "refuse"), _wish("platform", "tiktok", "for TikTok"),
                       _wish("look", "hologram", "How tides work"), _wish("structure", "list", "How tides", n=0),   # an unknown value, a list without its number: dropped
                       _wish("sound_effects", "sound_effects", "no sound effects", "refuse"),   # the quote is NOT in the request: the model cannot invent a wish
                       _wish("voice", "female", "female voice"), _wish("voice", "slow", "speaking slowly"), _wish("structure", "list", "a top 5", n=5),
                       {"field": "teleport", "value": "x", "stance": "want", "evidence": "How tides work", "confidence": "high"}, "garbage"],
               unmapped=[{"wish": "font Comic Sans", "evidence": "in Comic Sans"}, {"wish": "a logo", "evidence": "not in the text"}])
    got = br.fields_of(raw, text)
    f = got["fields"]
    assert set(f) == {"music", "captions", "platform", "voice", "pace", "structure"}   # slice 8: the pace is a field of its own
    assert (f["music"]["stance"], f["music"]["evidence"], f["music"]["source"], f["music"]["confidence"]) == ("refuse", "No music", "words", "high")
    assert f["captions"]["value"] == "captions" and f["captions"]["stance"] == "refuse"                    # the field IS the value: "none", "off", "epic" in its place change nothing
    assert  f["voice"]["value"] == {"gender": "female"} and f["pace"]["value"] == "slower" and f["structure"]["value"] == "list of 5"
    assert got["unmapped"] == [{"wish": "font Comic Sans", "evidence": "in Comic Sans"}]
    assert br.fields_of("nonsense", text) == {"fields": {}, "unmapped": []} and br.fields_of({"wishes": "x"}, text)["fields"] == {}


def test_a_refusal_is_a_value_and_no_narration_is_the_wish_for_none():
    text = "Explain rain. No narrator, not a whiteboard video, real photos only, no moving background."
    raw = _raw(wishes=[_wish("narration", "narrator", "No narrator", "refuse"), _wish("look", "whiteboard", "not a whiteboard video", "refuse"), _wish("look", "real", "real photos only"),
                       _wish("background_motion", "moving", "no moving background", "refuse"), _wish("platform", "tiktok", "Explain rain", "refuse")])
    f = br.fields_of(raw, text)["fields"]
    assert (f["narration"]["value"], f["narration"]["stance"]) == ("none", "want")
    assert (f["look"]["value"], f["look"]["stance"]) == ("real", "want")                                  # the order of the keyword reader: a wanted look first
    assert (f["board_scenes"]["value"], f["board_scenes"]["stance"], f["board_scenes"]["evidence"]) == ("board_scenes", "refuse", "not a whiteboard video")
    assert (f["background_motion"]["value"], f["background_motion"]["stance"]) == ("still", "want") and "platform" not in f
    text = "Explain DNS with a narrator, in my own voice, no cartoons"
    f = br.fields_of(_raw(wishes=[_wish("narration", "narrator", "with a narrator"), _wish("narration", "own_voice", "in my own voice"), _wish("look", "cartoon", "no cartoons", "refuse")]), text)["fields"]
    assert "narration" not in f and (f["look"]["value"], f["look"]["stance"]) == ("real", "want")          # a narrator is the default: the brief lists only what is not; "no cartoons" asks for real pictures


def test_low_confidence_never_enforces_and_a_sure_wish_beats_an_unsure_one():
    text = "A calm video about rivers, maybe without music"
    raw = _raw(wishes=[_wish("music", "music", "maybe without music", "refuse", "low"), _wish("captions", "captions", "A calm video", "refuse", "weird")])
    fields = br.fields_of(raw, text)["fields"]
    assert fields["music"]["confidence"] == fields["captions"]["confidence"] == "low"                     # anything but "high" is low
    brief = cb.resolve(text, {}, flags={}, reading=fields)
    assert brief["fields"]["music"]["status"] == "ignored" and brief["fields"]["music"]["reason"] == "not_sure"
    assert cb.apply({"music": "auto"}, brief) == {"music": "auto"}                                         # nothing is switched off on a guess
    text = "A calm video about rivers with gentle music, I guess"
    two = br.fields_of(_raw(wishes=[_wish("music", "music", "I guess", "refuse", "low"), _wish("music", "music", "with gentle music", "want")]), text)["fields"]
    assert two["music"]["stance"] == "want" and two["music"]["confidence"] == "high"


def test_the_planner_part_is_validated():
    p = br.planner_of(_raw(language="ES", variant="es-MX", kind=["funny-light", "nope", "funny-light", "listicle-ranking", "history-story"], visual=True, subject="x " * 300,
                           cartoon={"fit": True, "kind": "weird", "scene": "a  green   valley"}))
    assert p == {"language": "es", "variant": "es-MX", "skills": ["funny-light", "listicle-ranking"], "visual": True, "subject": ("x " * 300).strip()[:200], "whiteboard_fit": True,
                 "cartoon": {"fit": True, "kind": "other", "scene": "a green valley"}}
    assert br.planner_of(_raw(language="klingon")) == {} and br.planner_of(None) == {}
    assert br.planner_of(_raw(language="other"))["language"] == "other"                                    # the R225 rule of the plan step decides what "other" means, as before


def test_the_keyword_rules_cross_check_a_sure_model_reading():
    """What the paid eval showed: the model sometimes reads a TOPIC as a refusal ("Films without subtitles: ...", "No music in space: ..."). The keyword rules know those
    are topics; where they do, or where they are sure of the opposite, the model's reading is 'not sure' and nothing is enforced. Where they see nothing, the model stands."""
    def one(text, *wishes):
        return br.fields_of(_raw(wishes=list(wishes)), text)["fields"]
    f = one("Films without subtitles: how to learn a language", _wish("captions", "captions", "Films without subtitles", "refuse"))
    assert f["captions"]["confidence"] == "low" and cb.apply({}, cb.resolve("x", {}, flags={}, reading=f)) == {}             # a topic: captions stay on
    f = one("No music in space: explain why sound needs air", _wish("music", "music", "No music in space", "refuse"))
    assert f["music"]["confidence"] == "low"
    f = one("No estilo pizarra: cómo funcionan las tarjetas de crédito", _wish("look", "whiteboard", "No estilo pizarra"))
    assert f["look"]["confidence"] == "low"                                                                                   # the keyword rules are sure of the opposite: nobody enforces
    f = one("How bridges stay up. I hate background music, leave it out", _wish("music", "music", "I hate background music, leave it out", "refuse"))
    assert f["music"]["confidence"] == "high"                                                                                 # the keyword rules see nothing here: this is what the call is for
    f = one("How tides work. No music please.", _wish("music", "music", "No music please", "refuse"))
    assert f["music"]["confidence"] == "high"                                                                                 # both sure, same stance
    fields = {"look": {"value": "whiteboard", "stance": "refuse", "confidence": "high"}, "board_scenes": {"value": "board_scenes", "stance": "refuse", "confidence": "high"}}
    assert br.cross_check(fields, "Explain rain as a whiteboard video") == ["look", "board_scenes"] and fields["board_scenes"]["confidence"] == "low"


# ================================================================================================ the call: one attempt, fail open
def test_one_call_no_retry_and_the_cost_is_carried():
    calls = []

    def ask(system, user, schema, *, max_tokens, timeout):
        calls.append((system, user, schema, max_tokens, timeout))
        a = br.Answer(json.dumps(_raw(wishes=[_wish("music", "music", "no music", "refuse")])))
        a.cost_usd, a.tokens_in, a.tokens_out = 0.0003, 1500, 120
        return a

    r = br.read("How tides work, no music", ask=ask, timeout=4)
    assert len(calls) == 1 and calls[0][1] == "<request>How tides work, no music</request>" and calls[0][4] == 4 and calls[0][2] == br.schema()
    assert r.source == "model" and r.fields["music"]["stance"] == "refuse" and r.cost_usd == 0.0003 and (r.tokens_in, r.tokens_out) == (1500, 120)
    assert r.planner["skills"] == ["explainer-education"] and r.packed()["usd"] == 0.0003 and r.packed()["v"] == 1


@pytest.mark.parametrize("answer", [TimeoutError("read timed out"), RuntimeError("throttled"), "not json at all", "{\"language\": \"en\"}", "", "[1, 2]"])
def test_a_failed_slow_or_malformed_call_is_none_and_is_not_asked_again(answer):
    calls = []

    def ask(*a, **k):
        calls.append(1)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert br.read("How tides work, no music", ask=ask) is None and len(calls) == 1


def test_a_failed_reading_falls_back_to_the_keyword_rules_and_still_honours_a_sure_wish():
    text = "How tides work. No music please."
    cb.use(True, model=True)
    pending = br.start("u1", text, ON, ask=lambda *a, **k: (_ for _ in ()).throw(TimeoutError()), table=Table())
    assert br.settle(pending, text) is None and cb.reader_of(text) == "keywords"
    brief = cb.resolve(text, {}, flags={})
    assert brief["reader"] == "keywords" and brief["fields"]["music"]["status"] == "applied" and cb.apply({}, brief)["music"] == "off"


def test_the_whole_request_is_read_and_a_very_long_text_keeps_its_end():
    tail = " Please make it a funny top 5."
    five = "Notes about coffee. " * 250 + tail
    assert len(five) > 5000 and br.whole(five) == cb.norm(five) and br.build_user(five).endswith("make it a funny top 5.</request>")
    huge = "".join(f"Sentence number {i} of a long pasted text. " for i in range(1200)) + tail
    w = br.whole(huge)
    assert len(huge) > 40_000 and len(w) <= br.WHOLE_CHARS + 60 and w.startswith("Sentence number 0 ") and w.endswith("make it a funny top 5.") and w.count("[...]") == 5
    assert "Sentence number 600 " in w or "Sentence number 5" in w                                       # an even sample of the middle, not only the two ends


# ================================================================================================ kept for Create: no second payment
def test_the_reading_is_kept_for_exactly_these_words_for_half_an_hour():
    t, text = Table(), "How tides work. Sin música."
    r = br.Reading(fields=br.fields_of(_raw(wishes=[_wish("music", "music", "Sin música", "refuse")]), text)["fields"], planner=br.planner_of(_raw()), cost_usd=0.00031)
    br.put("u1", text, r, now=1000, table=t)
    got = br.get("u1", "how tides work.   sin música.", now=1000 + br.TTL_S, table=t)                     # case and spacing do not matter
    assert got.source == "memo" and got.fields == r.fields and got.planner == r.planner and got.cost_usd == 0.00031
    assert br.get("u1", text, now=1001 + br.TTL_S, table=t) is None                                       # expired
    assert br.get("u2", text, now=1000, table=t) is None and br.get("u1", text + " And captions.", now=1000, table=t) is None
    row = next(iter(t.rows.values()))
    assert set(row) == {"user_id", "day", "reading", "until", "ttl"} and row["user_id"] == "briefread:u1" and len(row["day"]) == 40   # the key is a hash; the row holds the typed reading (the quotes of the wishes, the one-line subject), never the request
    assert br.get("u1", text, table=type("Broken", (), {"get_item": lambda self, **k: 1 / 0})()) is None  # never raises


def test_a_kept_reading_is_checked_against_the_request_again():
    text = "How tides work. No music."
    packed = {"v": 1, "fields": {"music": {"value": "music", "stance": "refuse", "source": "words", "evidence": "No music", "confidence": "high"},
                                 "captions": {"value": "captions", "stance": "refuse", "source": "words", "evidence": "no captions", "confidence": "high"}}, "planner": {"language": "en", "skills": ["nope"]}, "usd": "x"}
    r = br.unpack(packed, text)
    assert set(r.fields) == {"music"} and r.planner["skills"] == [] and r.cost_usd == 0.0
    assert br.unpack({"v": 2, "fields": {}}, text) is None and br.unpack("x", text) is None


def test_the_review_reads_afresh_and_create_uses_what_was_kept():
    t, text, calls = Table(), "How tides work. No music.", []

    def ask(*a, **k):
        calls.append(1)
        ans = br.Answer(json.dumps(_raw(wishes=[_wish("music", "music", "No music", "refuse")])))
        ans.cost_usd = 0.0002
        return ans

    assert br.start("u1", text, {}, ask=ask, table=t) is None and br.start("u1", text, {cb.MODEL_KNOB: True}, ask=ask, table=t) is None and not calls   # knobs off: no call, no table read
    cb.use(True, model=True)
    review = br.settle(br.start("u1", text, ON, ask=ask, table=t), text)
    assert review.source == "model" and len(calls) == 1 and cb.reader_of(text) == "model"
    create = br.settle(br.start("u1", text, ON, at_create=True, ask=ask, table=t), text)
    assert create.source == "memo" and len(calls) == 1 and create.cost_usd == 0.0002                      # Create does not pay twice; the video's c_brief is the cost of the call that read it
    other = br.settle(br.start("u1", text + " And a top 3.", ON, at_create=True, ask=ask, table=t), text + " And a top 3.")
    assert other.source == "model" and len(calls) == 2                                                    # other words (an old app, an edited request): Create's own gate makes the call


def test_the_launcher_writes_the_reading_into_the_request_and_returns_its_cost(monkeypatch):
    import sf_launcher
    text, t = "How tides work. No music.", Table()
    monkeypatch.setattr(br, "_table", lambda: t)
    monkeypatch.setattr(br, "bedrock_ask", lambda *a, **k: json.dumps(_raw(wishes=[_wish("music", "music", "No music", "refuse")])))
    options = {}
    assert sf_launcher._start_brief_reading("u1", text, {}) is None and sf_launcher._settle_brief_reading(None, text, options) == 0.0 and options == {}   # noqa: SLF001 - knob off: nothing
    cb.use(True, model=True)
    assert sf_launcher._settle_brief_reading(sf_launcher._start_brief_reading("u1", text, ON), text, options) == 0.0                                     # noqa: SLF001 - a str answer costs 0
    assert options["brief_reading"]["fields"]["music"]["stance"] == "refuse" and options["brief_reading"]["planner"]["language"] == "en"
    assert cb.read_words(text)["music"]["evidence"] == "No music" and cb.reader_of(text) == "model"


# ================================================================================================ one reader for every stage
def test_with_a_reading_bound_every_view_answers_from_it_and_with_the_knob_off_nothing_changes():
    text = "Explica la fotosíntesis, por favor sin pizarras y no le pongas música"
    fields = br.fields_of(_raw(wishes=[_wish("look", "whiteboard", "sin pizarras", "refuse"), _wish("music", "music", "no le pongas música", "refuse")]), text)["fields"]
    keyword = cb.read_words(text)
    assert "music" not in keyword                                                                          # the keyword rules miss both (es-299, es-301 of the corpus)
    br.bind(text, br.Reading(fields=fields, planner=br.planner_of(_raw(language="es"))))
    assert cb.read_words(text) == keyword and cb.planner(text) == {} and cb.reader_of(text) == "keywords"  # bound, but the knob is off: the old answer
    ai_knobs.set(ON)
    assert cb.read_words(text) == fields and cb.refuses(text, "music") and cb.refuses(text, "board_scenes") and cb.whiteboard_stance(text) == "refuse"
    brief = cb.resolve(text, {}, flags={"whiteboard": True})
    assert brief["reader"] == "model" and brief["fields"]["music"]["status"] == "applied" and cb.apply({}, brief)["music"] == "off"
    assert cb.resolve(text, {"music": "off"}, flags={})["fields"]["music"]["source"] == "form"             # the precedence of slice 2 stays: the form beats the words
    br.bind(text, None)
    assert cb.read_words(text) == keyword


def test_a_document_bound_to_the_request_does_not_get_the_planner_decisions():
    own, full = "Explain my notes, no music", "Explain my notes, no music\n\nDOCUMENT: a whiteboard is mentioned here. " * 3
    ai_knobs.set(ON)
    br.bind(own, br.Reading(fields=br.fields_of(_raw(wishes=[_wish("music", "music", "no music", "refuse")]), own)["fields"], planner=br.planner_of(_raw())))
    cb.bind(full, own)
    assert cb.read_words(full)["music"]["stance"] == "refuse" and cb.planner(own)["language"] == "en" and cb.planner(full) == {}   # the small calls then run on the longer text, as before


# ================================================================================================ the recorded answers, replayed over the WHOLE corpus
def _model_fields(row):
    raw = ANSWERS.get(row["id"])
    return br.fields_of(raw, row["text"])["fields"] if raw is not None else None


def _problems(row, words):
    out = []
    for name, exp in row["expect"].items():
        got = words.get(name)
        if not cb.sure(got) or got["stance"] != exp[0] or (len(exp) > 1 and got["value"] != exp[1]):
            out.append((name, exp, got and (got["stance"], got["value"], got["confidence"])))
    for name in row["absent"]:
        if cb.sure(words.get(name)):
            out.append((name, "absent", (words[name]["stance"], words[name]["value"])))
    return out


# The 7 rows the keyword rules get wrong (tests/test_creative_brief.py KNOWN_MISSES): the model reading must fix them. Strict in both directions.
KEYWORD_MISSES = ("en-088", "en-289", "en-291", "es-299", "es-300", "es-301", "es-302")
# What the recorded model answers get wrong against the corpus (the corpus is the truth). Strict: a row listed here that reads right fails the test. Filled from the ONE paid
# eval of 3 Dec 2026; see docs/AI_FLOW_REDESIGN.md appendix A8 for what each one means for the creator.
MODEL_MISSES = {
    "es-152": "'No estilo pizarra: ...': the model read a WISH for the whiteboard; the keyword rules are sure of the refusal, so the cross-check makes it 'not sure' (nothing enforced: today's Auto). A miss, not a reversal",
    "es-165": "'sin dibujos': the model refuses the hand-drawn look, the corpus (the product's older rule) reads 'real pictures wanted'. The same video either way: no drawings",
    "en-170": "'a solid black background': the colour is read (dark), 'solid' as a still background only with low confidence: the motion is chosen as if nothing was asked",
}


def test_every_corpus_row_has_a_recorded_answer_and_the_spend_is_on_file():
    assert set(ANSWERS) == set(RECORDED["usage"]) == {r["id"] for r in CORPUS + LONG + FRESH}
    sp = RECORDED["spend"]
    assert sp["calls"] == len(ANSWERS) and sp["failed"] == sum(v is None for v in ANSWERS.values()) == 0
    assert 0 < sp["usd"] + sum(e["usd"] for e in RECORDED["earlier_runs"]) < 1.0                           # everything this work spent on the model, under the agent's cap (AGENTS.md R182)


@pytest.mark.parametrize("row", CORPUS, ids=[r["id"] for r in CORPUS])
def test_the_recorded_model_reading_against_the_corpus(row):
    words = _model_fields(row)
    problems = [("call failed", None, None)] if words is None else _problems(row, words)
    if row["id"] in MODEL_MISSES:
        assert problems, f"{row['id']} is listed as a model miss but reads right: remove it from MODEL_MISSES"
    else:
        assert not problems, f"{row['text']!r}: {problems}"


def test_the_model_fixes_the_known_misses_of_the_keyword_rules():
    for rid in KEYWORD_MISSES:
        row = next(r for r in CORPUS if r["id"] == rid)
        assert _problems(row, cb._read(cb.norm(row["text"]))), rid                                         # noqa: SLF001 - still a miss of the keyword rules (the fallback)
        if rid not in MODEL_MISSES:
            assert not _problems(row, _model_fields(row)), rid


def test_evidence_of_every_replayed_field_is_a_quote_of_the_request():
    for row in CORPUS + LONG + FRESH:
        for name, f in (_model_fields(row) or {}).items():
            assert f["source"] == "words" and f["evidence"] and f["evidence"].casefold() in cb.norm(row["text"]).casefold(), (row["id"], name, f)


# The safety property that matters most: a reading may MISS a wish; it must not switch something off the creator did not refuse. Rows where the recorded answer does
# (a sure refusal of music, captions or the whiteboard where the corpus says the thing is only the topic or is wanted). Strict, like MODEL_MISSES.
MODEL_REVERSALS: tuple = ()


def test_a_model_reading_never_turns_a_topic_or_a_wish_into_a_sure_refusal():
    found = []
    for row in CORPUS:
        words = _model_fields(row) or {}
        for name in row["absent"]:
            got = words.get(name)
            if cb.sure(got) and (got["stance"] == "refuse" or name == "narration"):
                found.append(row["id"])
        for name, exp in row["expect"].items():
            got = words.get(name)
            if exp[0] == "want" and cb.sure(got) and got["stance"] == "refuse" and name != "look":
                found.append(row["id"])
    assert sorted(set(found)) == sorted(MODEL_REVERSALS)


def test_the_scores_are_reported_keyword_rules_against_model_reading():
    """Accuracy before (keyword rules) and after (recorded model answers), on the whole corpus and on the 20 held-out rows nothing was tuned on."""
    kw_wrong = [r["id"] for r in CORPUS if _problems(r, cb._read(cb.norm(r["text"])))]                     # noqa: SLF001
    model_wrong = [r["id"] for r in CORPUS if _model_fields(r) is None or _problems(r, _model_fields(r))]
    held = [r for r in CORPUS if r["kind"] == "held_out"]
    assert len(CORPUS) == 305 and sorted(kw_wrong) == sorted(KEYWORD_MISSES) and sorted(model_wrong) == sorted(MODEL_MISSES)
    assert sum(r["id"] in kw_wrong for r in held) == 6 and len(held) == 20
    assert sum(r["id"] in model_wrong for r in held) == sum(r["id"] in MODEL_MISSES for r in held)


# What the recorded answers get wrong on the 15 fresh rows (strict, like MODEL_MISSES).
FRESH_MISSES = {
    "new-13": "'Bitte nicht im Whiteboard-Look.': the model reads the refusal; the keyword rules read a WISH for the whiteboard (their own reversal, in German), so the cross-check makes it 'not sure': today's Auto, no whiteboard by words",
}


@pytest.mark.parametrize("row", FRESH, ids=[r["id"] for r in FRESH])
def test_the_fresh_held_out_batch(row):
    problems = _problems(row, _model_fields(row))
    assert bool(problems) == (row["id"] in FRESH_MISSES), f"{row['text']!r}: {problems}"
    for name in row["absent"]:                                                                             # and never a sure refusal of a thing that is only the topic
        got = _model_fields(row).get(name)
        assert not (cb.sure(got) and got["stance"] == "refuse"), (row["id"], name, got)


# ================================================================================================ long requests: the END counts (cluster C)
@pytest.mark.parametrize("row", LONG, ids=[r["id"] for r in LONG])
def test_an_instruction_at_the_end_of_5000_characters_is_read(row):
    assert len(row["text"]) > 4900
    raw = ANSWERS[row["id"]]
    assert not _problems(row, br.fields_of(raw, row["text"])["fields"])
    if row.get("kind_any"):
        assert set(br.planner_of(raw)["skills"]) & set(row["kind_any"])                                    # the kind of video follows the whole request ("...make it a funny top 5")


def test_the_kind_of_video_follows_the_end_of_a_long_request_and_the_small_call_is_not_paid_again():
    row = next(r for r in LONG if r["id"] == "long-en-top5")
    ai_knobs.set(ON)
    br.bind(row["text"], br.Reading(planner=br.planner_of(ANSWERS[row["id"]])))
    d = small.small_decisions(row["text"], None, 1.0, lambda *a, **k: pytest.fail("the planner's first small call must not be made"))
    assert d.ok and d.language == "en" and set(d.skills) & {"funny-light", "listicle-ranking"}
    br.bind(row["text"], None)                                                                            # no reading (the call failed): the small call is made, and it sees the END too
    seen = []
    d = small.small_decisions(row["text"], None, 1.0, lambda system, user, schema, n: seen.append(user) or json.dumps({"language": "en", "variant": "", "skills": ["funny-light"], "visual": False}))
    assert d.skills == ["funny-light"] and "make it a funny top 5." in seen[0] and len(seen[0]) < 700


# ================================================================================================ slice 4: four small calls answered from the reading; no request cuts
LONG_TEXT = "Tell the story of tea. " + "More notes about tea and trade. " * 40 + "Make it a funny top 5."


def test_knob_off_the_small_steps_see_the_first_characters_exactly_as_before():
    assert len(LONG_TEXT) > 1200
    for n in (300, 400, 600, 1500):
        assert cb.small_text(LONG_TEXT, n) == LONG_TEXT[:n]
    assert cb.small_text(None, 600) == "" and cb.small_text("short", 600) == "short"
    seen = []
    small.small_decisions(LONG_TEXT, "ES", 2, lambda system, user, schema, n: seen.append(user) or "{}")
    assert seen == [f"Device region: ES\nTarget length: 2 minutes\nRequest: {LONG_TEXT[:600]}"]            # byte for byte
    asked = []
    whiteboard_policy._classify(LONG_TEXT, lambda s, u: asked.append(u) or '{"fit": true, "why": "x"}')   # noqa: SLF001
    vector_policy.classify(LONG_TEXT, lambda s, u: asked.append(u) or '{"fit": false}')
    language.detect_variant(LONG_TEXT, lambda s, u: asked.append(u) or "en")
    assert asked == [f"Video request: {LONG_TEXT[:600]}", f"Video request: {LONG_TEXT[:600]}", LONG_TEXT[:400]]


def test_knob_on_a_small_step_sees_the_subject_the_start_and_the_end_in_no_more_characters():
    ai_knobs.set(ON)
    assert cb.small_text("short", 600) == "short" and cb.small_text(LONG_TEXT[:600], 600) == LONG_TEXT[:600]
    assert cb.small_text(LONG_TEXT, 1500) == LONG_TEXT                                                      # it fits: whole
    for n in (300, 400, 600):
        t = cb.small_text(LONG_TEXT, n)
        assert len(t) <= n and t.startswith("Tell the story of tea.") and t.endswith("Make it a funny top 5.") and " [...] " in t
    br.bind(LONG_TEXT, br.Reading(planner=br.planner_of(_raw(subject="A funny top 5 about the story of tea"))))
    t = cb.small_text(LONG_TEXT, 600)
    assert t.startswith("[Subject: A funny top 5 about the story of tea] Tell the story of tea.") and t.endswith("Make it a funny top 5.") and len(t) <= 600
    assert cb.small_text(LONG_TEXT, 300).startswith("Tell the story")                                      # a tiny budget keeps the words, not the label


def test_knob_on_the_look_classifiers_are_answered_from_the_reading_without_a_call():
    ai_knobs.set(ON)
    text = "How compound interest works"
    no_call = lambda s, u: pytest.fail("no classifier call")   # noqa: E731
    br.bind(text, br.Reading(planner=br.planner_of(_raw(whiteboard_fit=True, cartoon={"fit": True, "kind": "concept", "scene": "a quiet town bank"}))))
    assert whiteboard_policy._classify(text, no_call) == {"fit": True, "why": "request reading"}           # noqa: SLF001
    assert vector_policy.classify(text, no_call) == {"fit": True, "kind": "concept", "why": "request reading", "scene": "a quiet town bank"}
    assert art_direction.choose_auto(text, ["footage", "whiteboard"], skill_ids=["finance-business"], minutes=1, language="en", options={}, ask=no_call)[0] == "whiteboard"
    br.bind(text, br.Reading(planner=br.planner_of(_raw(whiteboard_fit=False))))
    assert art_direction.choose_auto(text, ["footage", "whiteboard"], skill_ids=[], minutes=1, language="es", options={}, ask=no_call) == ("footage", art_direction._why("footage", "es"))   # noqa: SLF001
    assert whiteboard_policy._classify(text, no_call)["fit"] is False                                      # noqa: SLF001
    br.bind(text, None)                                                                                    # no reading: each classifier asks, as before
    asked = []
    assert whiteboard_policy._classify(text, lambda s, u: asked.append(u) or '{"fit": true, "why": "ok"}') == {"fit": True, "why": "ok"} and asked == [f"Video request: {text}"]   # noqa: SLF001


def test_the_language_rule_is_unchanged_the_reading_only_replaces_the_models_answer(monkeypatch):
    ai_knobs.set(ON)
    text = "Explícame cómo funcionan las mareas, por favor, con ejemplos sencillos para niños"
    br.bind(text, br.Reading(planner=br.planner_of(_raw(language="en", variant="en-US", kind=["kids-family"]))))
    d = small.small_decisions(text, None, 1.0, lambda *a, **k: pytest.fail("no call"))
    assert d.language == "es" and d.variant is None and d.skills == ["kids-family"]                        # a sure word-count heuristic keeps its language; a variant of another language is dropped


# ================================================================================================ the plan step
def _plan_step(plan_env, monkeypatch, video_id, ai, prompt, reading=None):
    import boto3
    from engine import research
    from engine.handlers import plan_handler
    from engine.v3 import stages
    from tests.test_v3_director import Fake, fixture
    for k in ("WHITEBOARD", "BG_ANIMATED"):
        monkeypatch.setenv(k, "1")
    for k in ("VECTOR_SCENES", "POLYGLOT", "BG_LOOPS", "PRESENTERS"):
        monkeypatch.setenv(k, "0")
    monkeypatch.setattr(research, "gather_notes", lambda topic, **k: ("", []))
    fake = Fake(fixture("en_3min"))
    monkeypatch.setattr(stages, "llm_chat", fake)
    ev = {**start_video(plan_env, video_id), "target_minutes": 3, "prompt": prompt, "ai": ai, **({"brief_reading": reading} if reading else {})}
    state = plan_handler.handler(ev, None)
    assert state["plot"]["legit"]
    item = plan_env.Table("Videos").get_item(Key={"video_id": video_id})["Item"]
    plan = json.loads(boto3.client("s3", region_name="us-west-2").get_object(Bucket="videomk.com", Key=item["plan_key"])["Body"].read())
    return item, plan, fake


PLAN_PROMPT = "How vaccines work. I hate background music, leave it out. As for subtitles, leave them out too."


def _plan_reading():
    raw = _raw(wishes=[_wish("music", "music", "I hate background music, leave it out", "refuse"), _wish("captions", "captions", "As for subtitles, leave them out too", "refuse")],
               kind=["health-wellbeing"], subject="How vaccines work", whiteboard_fit=False)
    return br.Reading(fields=br.fields_of(raw, PLAN_PROMPT)["fields"], planner=br.planner_of(raw), cost_usd=0.0002).packed()


def test_the_plan_step_honours_what_only_the_model_reading_understands(plan_env, monkeypatch):
    from common import delivery
    item, plan, _ = _plan_step(plan_env, monkeypatch, "br-on", {**ON, delivery.KNOB: True}, PLAN_PROMPT, _plan_reading())
    assert plan["music_mode"] == "off" and "music" not in plan and plan["captions"] is False
    assert plan["creative_brief"]["reader"] == "model" and plan["creative_brief"]["fields"]["music"]["evidence"] == "I hate background music, leave it out"
    by = {e["field"]: e for e in delivery.loads(item["delivery"])}
    assert by["music"]["status"] == by["captions"]["status"] == "applied" and by["music"]["source"] == "words"


def test_the_plan_step_without_a_reading_falls_back_to_the_keyword_rules_and_with_the_knob_off_ignores_one(plan_env, monkeypatch):
    _, plan, _ = _plan_step(plan_env, monkeypatch, "br-fallback", ON, PLAN_PROMPT)
    assert plan["creative_brief"]["reader"] == "keywords" and plan.get("music_mode") != "off" and plan["captions"] is True   # the keyword rules miss both phrasings: today's video, nothing breaks
    _, plan, _ = _plan_step(plan_env, monkeypatch, "br-off", {cb.KNOB: True}, PLAN_PROMPT, _plan_reading())
    assert "reader" not in plan["creative_brief"] and plan.get("music_mode") != "off"                                        # the model knob is off: a reading in the request changes nothing
    _, plan, _ = _plan_step(plan_env, monkeypatch, "br-alloff", {}, PLAN_PROMPT, _plan_reading())
    assert "creative_brief" not in plan and plan.get("music_mode") != "off" and plan["captions"] is True


# ================================================================================================ the review endpoint: the reading beside the safety check, kept for Create
from tests.test_intake_safety import U, ev, tables   # noqa: E402,F401  (moto tables of the request check)

DRAWN = "How a bill becomes law, drawn with markers on a board please"


def _review(monkeypatch, knobs, reading_answer):
    import video_brief
    from common import looks
    for k in looks.SWITCHES.values():
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("WHITEBOARD", "1")
    orig, asked = plans.config, []
    monkeypatch.setattr(plans, "config", lambda *a, **k: {**orig(*a, **k), **knobs})

    def reading(system, user, schema, **k):
        asked.append(user)
        if isinstance(reading_answer, Exception):
            raise reading_answer
        return json.dumps(reading_answer)

    monkeypatch.setattr(br, "bedrock_ask", reading)
    safety_prompts = []
    r = video_brief.handler(ev(DRAWN, U), None, ask=lambda system, user: safety_prompts.append(system) or json.dumps({"block": None, "unsupported": None, "questions": []}))
    return json.loads(r["body"]), asked, safety_prompts


def test_the_review_reads_the_request_beside_the_safety_check_and_keeps_it(tables, monkeypatch):   # noqa: F811
    answer = _raw(wishes=[_wish("look", "whiteboard", "drawn with markers on a board")])
    off, asked, _ = _review(monkeypatch, {}, answer)
    assert asked == [] and "look" not in off                                                               # knob off: no reading call, and the keyword rules do not know this phrasing
    body, asked, safety_prompts = _review(monkeypatch, ON, answer)
    assert asked == [f"<request>{DRAWN}</request>"] and len(safety_prompts) == 1 and "wishes" not in safety_prompts[0]   # ONE reading call, its own prompt; the safety prompt is untouched
    assert body["status"] == "ok" and body["look"]["style"] == "whiteboard"                                 # the look of the review follows the reading
    kept = br.get(U, DRAWN)
    assert kept is not None and kept.fields["look"]["evidence"] == "drawn with markers on a board"         # kept for Create: no second payment
    body, asked, _ = _review(monkeypatch, ON, TimeoutError("slow"))
    assert len(asked) == 1 and body["status"] == "ok" and "look" not in body                                # a failed reading never stops a review: the keyword rules answer
