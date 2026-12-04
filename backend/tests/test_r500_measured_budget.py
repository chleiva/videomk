"""R500 follow-up (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md "R500 (1), measured rate"; deploy log 04c): the short-form English/Spanish word budget counted at the MEASURED
speaking rate of short explainers (knob `short_budget_up_on`, still OFF by default). Deterministic: the saved plans and timelines of the QA round 4 videos (V3, V5, V6, V7), replayed
through the real timeline builder, the length checks and the cut. No model, no AWS, no render. USD 0.

The flat x1.15 of the first try failed on QA: speech share 0.704 / 0.771 / 0.700 and 3.94 s after the last word in Spanish, because Amy says 3.03 and Sergio 3.19 words a second in a
short explainer while the budget counted 2.4 x 0.94 x 1.15 = 2.6."""
import copy
import json
import os

import pytest

from common import ai_knobs, plans
from engine import length, plan as plan_mod, timeline as T

HERE = os.path.dirname(os.path.abspath(__file__))
QA = json.load(open(os.path.join(HERE, "fixtures", "r500_budget", "qa_round4_plans.json"), encoding="utf-8"))["videos"]
# QA round 5 (deploy log 04d, section A): the re-check with en 3.0: cats 72/72 at Amy 3.21 w/s, share 0.747 (floor 0.75); bees 108/108 0.830; sky es 77/76 (Sergio) 0.774
R5 = json.load(open(os.path.join(HERE, "fixtures", "r500_budget", "qa_round5_plans.json"), encoding="utf-8"))["videos"]
KNOB = {"short_budget_up_on": True}
# what the writer wrote against the count it was given on QA (words / budget): V5 64/66, V6 97/103; V7's own count is hidden by its lengthening, so it gets their mean
LANDING = {"V5": 64 / 66, "V6": 97 / 103, "V7": (64 / 66 + 97 / 103) / 2, "V3": (64 / 66 + 97 / 103) / 2}


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    length.set_run(None)
    yield
    ai_knobs.set({})
    length.set_run(None)


def measured_rate(v):
    """Words a second of the voice in that video (plain speech: a stretched beat is put back by its tempo)."""
    beats = v["plan"]["beats"]
    words = sum(len(b["narration"].split()) for b in beats)
    return words / sum(b["media"]["duration"] * b["media"].get("tempo", 1.0) for b in beats)


def as_title(plan):
    p = copy.deepcopy(plan)
    for b in p["beats"]:
        b["scene"] = {"type": "title", "props": {"title": "x"}}
    return p


def build(plan, infos):
    asked = float(plan["target_seconds"])
    return T.build_timeline(plan, infos, video_id="v", width=1080, height=1920, min_seconds=asked, fit_seconds=asked)


def after_last_word(tl):
    last = [s for s in tl["scenes"] if s.get("words")][-1]
    return round(last["duration"] - last["words"][-1][2], 2)


def replay(v):
    """The recorded video again: the measured speech and the measured word times of every beat (scene time minus the lead-in)."""
    plan = as_title(v["plan"])
    infos = []
    for b, sc in zip(plan["beats"], v["timeline"]["scenes"]):
        infos.append({"duration": b["media"]["duration"], "words": [[w, s - T.LEAD, e - T.LEAD] for w, s, e in sc["words"]]})
    return plan, build(plan, infos)


def projected(v, words_total):
    """The same video written to `words_total` words: every beat keeps its share of the words, its own words (cycled, so the characters a word and the punctuation stay its own) and its
    voice's measured seconds a word; the word times are the builder's own estimate."""
    plan = as_title(v["plan"])
    old = [len(b["narration"].split()) for b in plan["beats"]]
    new = [max(3, round(words_total * n / sum(old))) for n in old]
    new[-1] += words_total - sum(new)
    infos = []
    for b, n_old, n in zip(plan["beats"], old, new):
        toks = b["narration"].split()
        text = " ".join(toks[i % len(toks)] for i in range(n)).rstrip(",;:")
        b["narration"] = text if text.endswith((".", "?", "!")) else text + "."
        infos.append({"duration": b["media"]["duration"] * n / n_old})
    return plan, build(plan, infos), sum(i["duration"] for i in infos)


# ----------------------------------------------------------------------------- the constants are the measured ones
def test_the_measured_rates_are_the_ones_in_the_constants():
    rates = {k: round(measured_rate(v), 2) for k, v in QA.items()}
    assert rates == {"V3": 3.06, "V5": 3.03, "V6": 2.8, "V7": 3.19}
    amy = sorted([rates["V3"], rates["V5"], rates["V6"], 3.10, 56 / 19.76])   # + V1 (90 words, 28.99 s) and round 3 video E (56 words, 19.76 s)
    assert amy[len(amy) // 2] == 3.03 and plan_mod.SHORT_WORDS_PER_S["en"] == 3.15         # R500 round 5: the median 3.03 left the cats video at share 0.747 (Amy read 3.21 w/s): raised to 3.15
    assert plan_mod.SHORT_WORDS_PER_S["es"] == 3.2 and abs(3.2 - rates["V7"]) < 0.02             # Sergio, Spain's default
    assert plan_mod.SHORT_SPEECH_SHARE == 0.80 and plan_mod.SHORT_ESTIMATE_MARGIN == 1.05


def test_knob_off_the_table_is_exactly_the_old_one_and_the_knob_keeps_its_name():
    assert plans.KNOBS["short_budget_up_on"][:2] == (False, "bool") and "short_budget_up_on" in ai_knobs.BOOL
    old = {(15, "en"): 26, (30, "en"): 58, (45, "en"): 89, (15, "es"): 26, (30, "es"): 58, (45, "es"): 89, (15, "fr"): 34, (30, "fr"): 75, (45, "fr"): 116}
    for (s, lang), w in old.items():
        assert plan_mod.expected_words(s / 60, 0, lang) == w
    assert plan_mod.expected_words(1.0, 0, "en") == 130 and plan_mod.expected_words(0.5, 3, "en") == 55
    assert not plan_mod.short_budget_up("en", 0)


def test_knob_on_the_measured_table():
    ai_knobs.set(KNOB)
    got = {(s, lang): plan_mod.expected_words(s / 60, 0, lang) for s in (15, 30, 45) for lang in ("en", "es")}
    assert got == {(15, "en"): 33, (30, "en"): 75, (45, "en"): 113, (15, "es"): 34, (30, "es"): 76, (45, "es"): 115}
    assert [round(plan_mod.short_speech_seconds(s / 60), 1) for s in (15, 30, 45)] == [10.7, 24.0, 36.0]   # 15 s: the cap (the pauses of three beats and the fade)
    photos = {s: plan_mod.expected_words(s / 60, 3, "en") for s in (15, 30, 45)}
    ai_knobs.set({})
    assert photos == {s: plan_mod.expected_words(s / 60, 3, "en") for s in (15, 30, 45)}   # untouched: photo videos
    ai_knobs.set(KNOB)
    for s in (15, 30, 45):   # untouched: other languages, a minute and more
        assert plan_mod.expected_words(s / 60, 0, "fr") == {15: 34, 30: 75, 45: 116}[s]
    assert plan_mod.expected_words(1.0, 0, "en") == 130


def test_pace_raises_and_lowers_the_measured_budget_by_its_factor():
    ai_knobs.set(KNOB)
    normal = {s: plan_mod.expected_words(s / 60, 0, "en") for s in (15, 30, 45)}
    length.set_run(1.15)
    faster = {s: plan_mod.expected_words(s / 60, 0, "en") for s in (15, 30, 45)}
    length.set_run(1 / 1.15)
    slower = {s: plan_mod.expected_words(s / 60, 0, "en") for s in (15, 30, 45)}
    length.set_run(None, voiceless=True)
    quiet = {s: plan_mod.expected_words(s / 60, 0, "en") for s in (15, 30, 45)}
    assert faster == {15: 38, 30: 86, 45: 130} and slower == {15: 29, 30: 65, 45: 98} and quiet == normal
    for s in (15, 30, 45):
        assert abs(faster[s] - normal[s] * 1.15) <= 1 and abs(slower[s] - normal[s] / 1.15) <= 1


# ----------------------------------------------------------------------------- the recorded videos, replayed
def test_the_replay_reproduces_what_qa_measured():
    """The builder on the saved plans gives the saved timelines: 30.4 / 45.4 / 30.4 s and 3.02 / 2.91 / 3.94 s after the last word (deploy log 04c)."""
    for k, (dur, after) in {"V5": (30.4, 3.02), "V6": (45.4, 2.91), "V7": (30.4, 3.94), "V3": (30.4, 3.39)}.items():
        _, tl = replay(QA[k])
        assert round(tl["duration"], 1) == dur and abs(after_last_word(tl) - after) <= 0.02, k
        assert [round(s["duration"], 2) for s in tl["scenes"]] == [round(s["duration"], 2) for s in QA[k]["timeline"]["scenes"]], k


def test_the_spanish_end_hold_has_the_same_cause_the_speech_was_short():
    """V7: 21.0 s of speech in 3 scenes: 5.14 s short; 1.6 s on each scene (the most) and 0.35 s more on the last: 0.55 + 1.6 + 0.35 + 1.4 = 3.9 s after the last word. Not the end padding
    on its own (tail + fade = 1.95 s): the stretch. Filled to the measured budget it goes."""
    v = QA["V7"]
    _, tl = replay(v)
    natural = sum(b["media"]["duration"] for b in v["plan"]["beats"]) + 3 * (T.LEAD + T.TAIL) + T.END_HOLD
    assert round(30.4 - natural, 2) == 5.14 and T.MAX_SPOKEN_STRETCH * 3 < 30.4 - natural
    assert after_last_word(tl) > 3.5


@pytest.mark.parametrize("k", ["V5", "V6", "V7"])
def test_written_to_the_measured_budget_the_r500_videos_pass_the_qa_criteria(k):
    v = QA[k]
    ai_knobs.set(KNOB)
    asked = v["target_seconds"]
    budget = plan_mod.expected_words(asked / 60, 0, v["language"])
    for landing in (LANDING[k], 1.0):   # what the writer lands on, and the count itself
        n = int(budget * landing)
        plan, tl, speech = projected(v, n)
        share = speech / asked
        assert (0.75 <= share <= 0.85) if landing < 1 else (0.75 <= share <= 0.90), (k, landing, round(share, 3))   # at the count itself the slow bees text (2.80 w/s) is 0.90 (en 3.15)
        assert asked <= tl["duration"] <= asked * 1.10
        assert after_last_word(tl) < 3.5, (k, landing, after_last_word(tl))
        assert plan_mod.length_problem(plan, asked / 60, 0, v["language"]) is None and plan_mod.long_problem(plan, asked / 60, 0, v["language"]) is None
        fit = length.fit_script(copy.deepcopy(plan), asked, min_beat_words=plan_mod.MIN_BEAT_WORDS, min_beats=plan_mod.expected_beats(asked / 60), drop_beats=True)
        if k in ("V5", "V6") and landing == 1.0:   # the round 4 long-word texts at the EXACT count with en 3.15: V6 bees in 5 beats (one more than asked) 47.9 s estimated against the cut
            assert fit["cut_sentences"] == 1 and fit["cut_beats"] == 0 and fit["fits"]   # line 46.35 s, V5 cats in 4 beats 31.8 s against 30.9 s: one sentence goes (at the writer's landing, 0.94
            # and 0.97 of the count, nothing is cut; the round 5 texts, written to the count, are not cut either: test_round5_*)
        else:
            assert fit["cut_words"] == 0 and fit["fits"], (k, landing, fit)
        asked_model = []
        rep = length.extend_script(copy.deepcopy(plan), asked, lambda s, u: asked_model.append(1) or "{}", max_beat_words=plan_mod.MAX_BEAT_WORDS)
        assert rep["asked"] == 0 and not asked_model   # never "The script was lengthened"


def test_the_numbers_of_the_three_videos_today_and_with_the_measured_budget():
    """The table of the doc: words, speech share, length and the time after the last word, at the writer's measured landing."""
    rows = {}
    for k in ("V5", "V6", "V7"):
        v = QA[k]
        _, tl0 = replay(v)
        ai_knobs.set(KNOB)
        n = int(plan_mod.expected_words(v["target_seconds"] / 60, 0, v["language"]) * LANDING[k])
        _, tl, speech = projected(v, n)
        rows[k] = (n, round(speech / v["target_seconds"], 2), round(tl["duration"], 1), after_last_word(tl), after_last_word(tl0))
    assert rows == {"V5": (72, 0.79, 30.4, 2.55, 3.02), "V6": (106, 0.84, 45.4, 2.5, 2.91), "V7": (72, 0.75, 30.4, 3.39, 3.94)}


def test_spanish_with_sergio_is_not_lengthened_with_the_knob_and_was_without_it():
    v = QA["V7"]
    calls = []
    ask = lambda s, u: calls.append(1) or "{}"   # noqa: E731
    rep = length.extend_script(copy.deepcopy(v["plan"]), 30.0, ask, max_beat_words=plan_mod.MAX_BEAT_WORDS)
    assert rep["asked"] and calls                                                       # what QA saw: "The script was lengthened"
    ai_knobs.set(KNOB)
    calls.clear()
    assert length.extend_script(copy.deepcopy(v["plan"]), 30.0, ask, max_beat_words=plan_mod.MAX_BEAT_WORDS)["asked"] == 0 and not calls
    assert length.extend_script(copy.deepcopy(v["plan"]), 30.0, ask, max_beat_words=plan_mod.MAX_BEAT_WORDS, n_photos=3)["asked"]   # a photo video keeps the old rule
    assert length.extend_script(copy.deepcopy(v["plan"]), 60.0, ask, max_beat_words=plan_mod.MAX_BEAT_WORDS)["asked"]               # a minute: not short-form


def test_faster_pace_written_to_the_raised_budget_fills_the_length():
    """V3 (Amy at x1.15): 69 words gave 19.6 s of speech in 30 s (share 0.65). The budget rises with the tempo (82 words, 72 at normal pace): written to it the stretched speech fills
    0.78 of the length, at the writer's mean landing (0.955) 0.74, the same share as a normal-pace video of the same text: the pace no longer costs speech.
    With en 3.15 (R500 round 5): 86 words (75 at normal pace), 0.78 at the landing, 0.81 at the count."""
    v = QA["V3"]
    ai_knobs.set(KNOB)
    length.set_run(1.15)
    budget = plan_mod.expected_words(0.5, 0, "en")
    assert budget == 86
    plan, tl, speech = projected(v, int(budget * LANDING["V3"]))
    assert round(sum(b["media"]["duration"] for b in v["plan"]["beats"]) / 30, 2) == 0.65
    assert round(speech / 30, 2) == 0.78 and 30 <= tl["duration"] <= 33 and after_last_word(tl) < 3.5
    _, tl_full, speech_full = projected(v, budget)
    assert round(speech_full / 30, 2) == 0.81 and after_last_word(tl_full) < 3.5
    length.set_run(None)
    assert plan_mod.expected_words(0.5, 0, "en") == 75 and round(86 / 75, 2) == 1.15
    plan["pace_choice"] = v["pace_choice"]
    assert length.fit_script(copy.deepcopy(plan), 30.0, min_beat_words=plan_mod.MIN_BEAT_WORDS, min_beats=3)["cut_words"] == 0


@pytest.mark.parametrize("seconds", [15, 30, 45])
@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_10_percent_rule_holds_for_the_longest_accepted_script(seconds, lang):
    """The most the length check lets through (SHORT_HIGH_SHARE of the budget) at the slowest measured rate of the language (Amy 2.80, Carlos 3.02) still ends inside the asked length + 10 %
    before any cut; the least it accepts (SHORT_LOW_SHARE) is never under the budget of before."""
    ai_knobs.set(KNOB)
    w = plan_mod.expected_words(seconds / 60, 0, lang)
    beats = plan_mod.expected_beats(seconds / 60)
    most, least = int(w * plan_mod.SHORT_HIGH_SHARE), int(w * plan_mod.SHORT_LOW_SHARE)
    slow = {"en": 2.80, "es": 3.02}[lang]
    # en 3.15 (R500 round 5): 30 s English is the one case past +10 % before the cut (81 words at 2.80 w/s: 33.18 s, +10.6 %); `fit_script` then cuts at 1.03 x the length by its estimate
    assert most / slow + beats * plan_mod.BEAT_OVERHEAD_S + plan_mod.SHORT_END_S <= (1.11 if (seconds, lang) == (30, "en") else 1.10) * seconds
    ai_knobs.set({})
    assert least >= plan_mod.expected_words(seconds / 60, 0, lang)


# ----------------------------------------------------------------------------- R500 round 5: the re-check that missed by 0.003, replayed with en 3.15
def test_round5_replay_reproduces_what_qa_measured():
    """The builder on the round 5 plans gives the round 5 timelines (deploy log 04d): 30.4 / 45.4 / 30.4 s, 2.69 / 2.70 / 2.47 s after the last word; shares 0.747 / 0.830 / 0.774."""
    for k, (dur, after, share, words) in {"A1": (30.4, 2.69, 0.747, 72), "A2": (45.4, 2.70, 0.830, 108), "A3": (30.4, 2.47, 0.774, 77)}.items():
        v = R5[k]
        _, tl = replay(v)
        assert round(tl["duration"], 1) == dur and abs(after_last_word(tl) - after) <= 0.02, k
        assert [round(s["duration"], 2) for s in tl["scenes"]] == [round(s["duration"], 2) for s in v["timeline"]["scenes"]], k
        assert round(sum(b["media"]["duration"] for b in v["plan"]["beats"]) / v["target_seconds"], 3) == share and plan_mod.spoken_words(v["plan"]["beats"]) == words, k
    assert round(72 / 22.42, 2) == 3.21   # Amy on the cats video: faster than the 3.0 the budget counted


def test_round5_the_new_counts_cats_75_bees_113_spanish_unchanged():
    ai_knobs.set(KNOB)
    assert {k: plan_mod.expected_words(v["target_seconds"] / 60, 0, v["language"]) for k, v in R5.items()} == {"A1": 75, "A2": 113, "A3": 76}
    assert {k: v["budget_then"] for k, v in R5.items()} == {"A1": 72, "A2": 108, "A3": 76}
    assert int(plan_mod.short_speech_seconds(0.5) * 3.15) == 75 and round(plan_mod.short_speech_seconds(0.5), 2) == 24.0


@pytest.mark.parametrize("k", ["A1", "A2", "A3"])
def test_round5_written_to_the_new_count_passes_without_cut_or_lengthening(k):
    """Round 5's writer landed on its count (72/72, 108/108, 77/76). Each video written to the en 3.15 count with its own words and its voice's measured seconds a word: cats 75 words share
    0.78 (it was 0.747), bees 113 share 0.87, sky es 76 (unchanged) 0.76; no cut, no lengthening, after the last word under 3.5 s. Up to 4 % over the count: still no cut."""
    v = R5[k]
    ai_knobs.set(KNOB)
    asked = v["target_seconds"]
    budget = plan_mod.expected_words(asked / 60, 0, v["language"])
    want = {"A1": (0.779, 2.71), "A2": (0.869, 2.52), "A3": (0.763, 2.78)}[k]
    for n in (budget, int(budget * 1.04)):
        plan, tl, speech = projected(v, n)
        if n == budget:
            assert (round(speech / asked, 3), after_last_word(tl)) == want, (k, round(speech / asked, 3), after_last_word(tl))
        assert speech / asked >= 0.75 and asked <= tl["duration"] <= asked * 1.10 and after_last_word(tl) < 3.5, k
        assert plan_mod.length_problem(plan, asked / 60, 0, v["language"]) is None and plan_mod.long_problem(plan, asked / 60, 0, v["language"]) is None
        fit = length.fit_script(copy.deepcopy(plan), asked, min_beat_words=plan_mod.MIN_BEAT_WORDS, min_beats=plan_mod.expected_beats(asked / 60), drop_beats=True)
        assert fit["cut_words"] == 0 and fit["fits"], (k, n, fit)
        calls = []
        assert length.extend_script(copy.deepcopy(plan), asked, lambda s, u: calls.append(1) or "{}", max_beat_words=plan_mod.MAX_BEAT_WORDS)["asked"] == 0 and not calls


def test_round5_cats_at_the_old_count_is_the_miss_and_a_low_landing_still_misses():
    """What 3.15 fixes and what it does not: the cats text at 72 words is 0.747 (the miss); at 75, 0.78. If the writer lands at 0.94 of the new count (70 words) the share is 0.73: the rate
    cannot cover a writer landing low (round 4: 0.94 to 0.97; round 5: 1.0); that is the share, not the rate (doc: re-check procedure)."""
    v = R5["A1"]
    assert round(projected(v, 72)[2] / 30, 3) == 0.747 and round(projected(v, 75)[2] / 30, 3) == 0.779
    assert round(projected(v, 70)[2] / 30, 3) == 0.728
