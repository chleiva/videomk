"""R499 and R500 (docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md; lead decisions of 4 Dec 2026). Deterministic: no model, no AWS, no network, local rendering of invented pictures. USD 0.

R499 (c): (1) no picture name line in a script-mode video or a product-marketing video (the "Illustrative image" notice stays); (2) a clip's name line is held to the clip's own record
(its ledger title: Pixabay's tags, Pexels' or NASA's title) with the R487 check, and dropped when the record does not support it.
R500: (1) knob `short_budget_up_on` (OFF by default): the short-form English/Spanish word budget about 15 % higher, bounded so the video still lands inside the asked length + 10 % and the
length checks agree with it; (2) the last caption of a video clears 0.6 s after its last word (the timeline marks the last spoken scene `cap_clear`); every other scene, and every timeline
without the mark, renders byte for byte as before (the calm golden pins are untouched)."""
import copy
import hashlib
import json
import os

import pytest

from common import ai_knobs, plans
from engine import length, plan as plan_mod, style_plan, timeline as T
from engine.renderer import release_caches
from engine.scenes import captions
from tests.test_calm_golden_r341 import WORDS, renderer as tl_renderer, timeline as tl_of

HERE = os.path.dirname(os.path.abspath(__file__))
VIDEO_D = os.path.join(HERE, "fixtures", "script_mode", "video_d_r498.json")
INDIA = os.path.join(HERE, "fixtures", "media_invariant_r424", "india_plan.json")


@pytest.fixture(autouse=True)
def reset():
    ai_knobs.set({})
    release_caches()
    yield
    ai_knobs.set({})
    release_caches()


# ============================================================================= R499: picture name lines
def d_scenes():
    """Video D's three scenes as the timeline wrote them (QA cf3bc217, docs/DEPLOY_LOG_2026-12-04b.md): the first clip, the gallery, the coffee picture under its big word."""
    beats = json.load(open(VIDEO_D))["plan"]["beats"]
    return [{"id": beats[0]["id"], "type": "clip", "start": 0.0, "duration": 10.4, "props": {"asset": "clip_a.mp4", "alt": beats[0]["scene"]["props"]["alt"], "credit": "Video: Pixabay"}},
            {"id": beats[1]["id"], "type": "gallery", "start": 10.4, "duration": 14.0, "props": {"assets": ["g1", "g2"], "credits": ["", ""], "alt": beats[1]["scene"]["props"]["alt"]}},
            {"id": beats[2]["id"], "type": "image", "start": 24.4, "duration": 8.7, "props": {"asset": "p", "alt": beats[2]["scene"]["props"]["alt"], "word": "Mill Street"}}]


def d_plan(**extra):
    p = json.load(open(VIDEO_D))["plan"]
    p = {**p, "visual_style": "editorial", "look": {}, **extra}
    p["beats"] = copy.deepcopy(p["beats"])
    p["beats"][0]["media"] = {"ledger": {"source": "pixabay", "id": "1", "title": "dough, woman, working, kneading, baker, bakery"}}
    return p


def lt_of(sc):
    return ((sc["props"].get("overlay") or {}).get("lt") or {}).get("a")


def test_video_d_today_shows_the_planners_words_on_the_clip_without_script_mode():
    ai_knobs.set({"sourcing_v2_on": True})
    p = d_plan()
    p.pop("script_mode")
    sc = d_scenes()
    style_plan.assign(sc, p)
    assert lt_of(sc[0]) == "bakery worker shaping dough"   # what the QA video showed (a lowercase phrase names nothing, so the record check leaves it)


@pytest.mark.parametrize("knobs", [{}, {"sourcing_v2_on": True}])
def test_video_d_script_mode_has_no_name_line(knobs):
    ai_knobs.set(knobs)
    p = d_plan()
    assert p["script_mode"]["mode"] == "creator_text" and style_plan.no_name_lines(p)
    sc = d_scenes()
    style_plan.assign(sc, p)
    assert lt_of(sc[0]) is None and lt_of(sc[2]) is None


def test_script_mode_keeps_the_illustrative_notice_and_only_drops_the_name():
    ai_knobs.set({"sourcing_v2_on": True})
    sc = [{"id": "a", "type": "image", "start": 0.0, "duration": 6.0, "props": {"asset": "x", "alt": "Harbour of Valparaíso at dawn", "pic_kind": "illustrative"}}]
    style_plan.assign(sc, {"visual_style": "editorial", "look": {}, "language": "en", "beats": [{"id": "a"}], "script_mode": {"mode": "creator_text"}})
    assert lt_of(sc[0]) == "Illustrative image" and "b" not in sc[0]["props"]["overlay"]["lt"]


@pytest.mark.parametrize("skills,named", [(["product-marketing"], False), (["news-explainer", "product-marketing"], False), (["news-explainer"], True), ([], True)])
def test_a_promo_has_no_name_lines_and_other_guides_keep_them(skills, named):
    ai_knobs.set({"sourcing_v2_on": True})
    sc = [{"id": "a", "type": "image", "start": 0.0, "duration": 6.0, "props": {"asset": "x", "alt": "Croissants on a bakery shelf"}}]
    style_plan.assign(sc, {"visual_style": "editorial", "look": {}, "language": "en", "beats": [{"id": "a"}], "skills": skills})
    assert (lt_of(sc[0]) == "Croissants on a bakery shelf") is named and (lt_of(sc[0]) is None) is (not named)


def test_a_script_mode_record_that_is_not_the_creators_text_keeps_the_names():
    assert not style_plan.no_name_lines({"script_mode": {"mode": "ours"}}) and not style_plan.no_name_lines({}) and not style_plan.no_name_lines({"skills": "product-marketing"})


def clip_case(alt, ledger_title=None, ledgers=None):
    sc = [{"id": "c", "type": "clip", "start": 0.0, "duration": 6.0, "props": {"asset": "c.mp4", "alt": alt, "credit": "Video: someone / Pixabay"}}]
    media = {}
    if ledger_title is not None:
        media["ledger"] = {"source": "pixabay", "id": "9", "title": ledger_title}
    if ledgers is not None:
        media["ledgers"] = [{"source": "pixabay", "id": str(i), "title": t} for i, t in enumerate(ledgers)]
    return sc, {"visual_style": "editorial", "look": {}, "language": "en", "beats": [{"id": "c", "media": media}]}


def test_a_clip_name_its_own_record_does_not_support_is_dropped():
    ai_knobs.set({"sourcing_v2_on": True})
    sc, p = clip_case("Eiffel Tower at night, Paris", "paris, night, city, lights")
    style_plan.assign(sc, p)
    assert lt_of(sc[0]) is None   # dropped, never swapped for the record's tags ("Paris" would be the R487 swap of a photograph)


def test_a_clip_name_its_record_supports_is_kept():
    ai_knobs.set({"sourcing_v2_on": True})
    sc, p = clip_case("Golden Gate Bridge in fog", "golden gate bridge, san francisco, fog")
    style_plan.assign(sc, p)
    assert lt_of(sc[0]) == "Golden Gate Bridge in fog"


def test_a_montage_is_judged_on_all_its_clips_and_a_clip_without_a_record_is_not_judged():
    ai_knobs.set({"sourcing_v2_on": True})
    sc, p = clip_case("Eiffel Tower at night", ledgers=["paris, night", "eiffel tower, illuminated"])
    style_plan.assign(sc, p)
    assert lt_of(sc[0]) == "Eiffel Tower at night"
    sc, p = clip_case("Eiffel Tower at night")
    style_plan.assign(sc, p)
    assert lt_of(sc[0]) == "Eiffel Tower at night"   # no record: nothing to compare with (as for a photograph without pic_meta)


def test_the_clip_check_rides_on_sourcing_v2_like_the_photograph_checks():
    sc, p = clip_case("Eiffel Tower at night, Paris", "paris, night, city, lights")
    style_plan.assign(sc, p)   # knob off: the label of before
    assert lt_of(sc[0]) == "Eiffel Tower at night"


def test_a_photograph_keeps_its_own_checks_and_never_reads_the_clip_record():
    ai_knobs.set({"sourcing_v2_on": True})
    sc = [{"id": "c", "type": "image", "start": 0.0, "duration": 6.0, "props": {"asset": "x", "alt": "Lunar Module Eagle", "pic_meta": "Final checkout of Apollo 11 Lunar Module"}}]
    style_plan.assign(sc, {"visual_style": "editorial", "look": {}, "language": "en", "beats": [{"id": "c", "media": {"ledger": {"title": "nothing alike"}}}]})
    assert lt_of(sc[0]) == "Lunar Module"   # the R487 swap, as before


def test_india_timeline_in_script_mode_has_only_notices_and_without_it_is_unchanged():
    base = json.load(open(INDIA))
    base["visual_style"] = "editorial"
    knobs = {"media_invariant_on": True, "text_backdrops_on": True, "sourcing_v2_on": True}
    ai_knobs.set(knobs)
    before = T.build_timeline(copy.deepcopy(base), T.beat_info_from_plan(base), video_id="v", width=1080, height=1920)
    named = [lt_of(s) for s in before["scenes"] if lt_of(s)]
    assert named and any(a not in ("Illustrative image",) for a in named)
    sm = {**copy.deepcopy(base), "script_mode": {"mode": "creator_text", "words": 300}}
    ai_knobs.set(knobs)
    after = T.build_timeline(sm, T.beat_info_from_plan(sm), video_id="v", width=1080, height=1920)
    assert all(lt_of(s) in (None, "Illustrative image") for s in after["scenes"])
    strip = lambda tl: [{k: v for k, v in s["props"].items() if k != "overlay"} for s in tl["scenes"]]   # noqa: E731
    assert strip(before) == strip(after)   # only the name lines went


# ============================================================================= R500 (1): the short-form word budget
TODAY = {(15, "en"): 26, (15, "es"): 26, (30, "en"): 58, (30, "es"): 58, (45, "en"): 89, (45, "es"): 89, (15, "fr"): 34, (30, "fr"): 75, (45, "fr"): 116}
RAISED = {(15, "en"): 30, (15, "es"): 30, (30, "en"): 66, (30, "es"): 66, (45, "en"): 103, (45, "es"): 103}
# Words a second of real Polly speech: the median of 174 QA videos (engine/length.WORDS_PER_S["en"], also Lucia's for Spanish) and video E (56 words in 19.76 s), the fastest seen
RATES = (length.WORDS_PER_S["en"], 56 / 19.76)


def test_the_knob_exists_is_off_by_default_and_travels_with_the_ai_knobs():
    assert plans.KNOBS["short_budget_up_on"][:2] == (False, "bool") and "short_budget_up_on" in ai_knobs.BOOL
    assert "short_budget_up_on" not in ai_knobs.from_config(plans.clean_config({}))
    assert ai_knobs.from_config({"short_budget_up_on": True}) == {"short_budget_up_on": True}


def test_knob_off_the_budget_is_the_budget_of_before():
    for (s, lang), w in TODAY.items():
        assert plan_mod.expected_words(s / 60, 0, lang) == w
    assert plan_mod.expected_words(1.0, 0, "en") == 130 and plan_mod.expected_words(0.5, 3, "en") == 55


def test_knob_on_raises_only_short_english_and_spanish_without_photos_by_about_15_percent():
    ai_knobs.set({"short_budget_up_on": True})
    for key, w in RAISED.items():
        got = plan_mod.expected_words(key[0] / 60, 0, key[1])
        assert got == w and 1.13 <= got / TODAY[key] <= 1.16
    for s in (15, 30, 45):
        assert plan_mod.expected_words(s / 60, 0, "fr") == TODAY[(s, "fr")]   # lengthened by extend_script, not here
    assert plan_mod.expected_words(1.0, 0, "en") == 130 and plan_mod.expected_words(2.0, 0, "es") == plan_mod.expected_words(2.0, 0, "es")
    assert plan_mod.expected_words(0.5, 3, "en") == 55   # a video of the person's photos: paced by its photos


def natural_length(seconds: int, words: int, rate: float) -> float:
    """What the timeline builds before stretching: the speech, a lead-in and tail per beat, the outro (engine/plan.expected_words' own arithmetic)."""
    return words / rate + plan_mod.expected_beats(seconds / 60) * plan_mod.BEAT_OVERHEAD_S + plan_mod.SHORT_END_S


@pytest.mark.parametrize("seconds", [15, 30, 45])
@pytest.mark.parametrize("lang", ["en", "es"])
def test_the_raised_budget_fills_the_length_and_never_runs_past_it_by_more_than_10_percent(seconds, lang):
    ai_knobs.set({"short_budget_up_on": True})
    w = plan_mod.expected_words(seconds / 60, 0, lang)
    most = int(w * plan_mod.SHORT_HIGH_SHARE)   # the longest script the length check lets through
    for rate in RATES:
        assert natural_length(seconds, w, rate) >= 0.90 * seconds                              # the budget itself: the stretch makes up less than 10 %
        assert natural_length(seconds, most, min(RATES)) <= 1.10 * seconds                       # the longest accepted script at the slower rate: inside + 10 %
    assert natural_length(seconds, TODAY[(seconds, lang)], max(RATES)) < 0.90 * seconds or seconds == 15   # what R500 saw: today's budget leaves more than 10 % to the stretch


def test_e_numbers_today_and_with_the_knob():
    """Video E (30 s, 3 beats): 56 words, 19.76 s of speech, 24.0 s before the stretch. With the knob the same writer aim gives about 66 words, about 23.3 s of speech."""
    assert round(natural_length(30, 56, 56 / 19.76), 1) == 24.0
    ai_knobs.set({"short_budget_up_on": True})
    w = plan_mod.expected_words(0.5, 0, "en")
    assert w == 66 and round(w / (56 / 19.76), 1) == 23.3 and natural_length(30, w, 56 / 19.76) >= 27.0


def beats_of(n_words: int, n_beats: int = 3):
    text = ("Cats purr when they are calm and also when they are hurt or scared, because the same low hum "
            "helps them heal and tells their mother where they are in the dark nest every single day of the week").split()
    per = [n_words // n_beats + (1 if i < n_words % n_beats else 0) for i in range(n_beats)]
    out, k = [], 0
    for i, c in enumerate(per):
        words = [text[(k + j) % len(text)] for j in range(c)]
        k += c
        out.append({"id": f"b{i}", "narration": " ".join(words).rstrip(",") + ".", "scene": {"type": "title", "props": {"title": "x"}}})
    return out


def test_the_length_checks_and_the_cut_agree_with_the_raised_budget():
    ai_knobs.set({"short_budget_up_on": True})
    w = plan_mod.expected_words(0.5, 0, "en")
    on_budget = {"language": "en", "beats": beats_of(w)}
    assert plan_mod.length_problem(on_budget, 0.5) is None and plan_mod.long_problem(on_budget, 0.5) is None
    assert plan_mod.length_problem({"language": "en", "beats": beats_of(50)}, 0.5)   # far under: sent back for more words, as before
    est = length.estimate_total(on_budget)
    assert est <= length.CUT_ABOVE * 30   # fit_script does not cut a script written to the budget
    ai_knobs.set({})
    assert plan_mod.length_problem({"language": "en", "beats": beats_of(56)}, 0.5) is None   # E's script, knob off: accepted as before


# ============================================================================= R500 (2): the last caption clears after its last word
def india_tl(**extra):
    p = {**json.load(open(INDIA)), **extra}
    ai_knobs.set({"media_invariant_on": True, "text_backdrops_on": True})
    return T.build_timeline(p, T.beat_info_from_plan(p), video_id="v", width=1080, height=1920)


def test_only_the_last_spoken_scene_is_marked():
    tl = india_tl()
    marked = [i for i, s in enumerate(tl["scenes"]) if s.get("cap_clear")]
    assert marked == [len(tl["scenes"]) - 1]


def test_a_silent_last_scene_moves_the_mark_to_the_last_spoken_one_and_nothing_speaks_nothing_is_marked():
    sc = [{"id": "a", "words": [["x", 0.4, 0.8]]}, {"id": "b", "words": [["y", 0.4, 0.8]]}, {"id": "c", "words": [], "silent": True}]
    assert T.mark_caption_clear(sc, {}) == 1 and "cap_clear" not in sc[0] and sc[1]["cap_clear"] is True and "cap_clear" not in sc[2]
    quiet = [{"id": "a", "words": [["x", 0.4, 0.8]], "voiceless": True}]
    assert T.mark_caption_clear(quiet, {}) is None and "cap_clear" not in quiet[0]
    assert T.mark_caption_clear([{"id": "a", "words": [["x", 0.4, 0.8]]}], {"kind": "recording"}) is None


def test_the_mark_changes_only_the_marked_scenes_chunk_hash():
    tl = india_tl()
    plain = copy.deepcopy(tl)
    for s in plain["scenes"]:
        s.pop("cap_clear", None)
    a, b = T.chunk_plan(tl), T.chunk_plan(plain)
    assert [c["hash"] for c in a[:-1]] == [c["hash"] for c in b[:-1]] and a[-1]["hash"] != b[-1]["hash"]


def test_the_video_length_is_unchanged():
    tl = india_tl()
    plain = copy.deepcopy(tl)
    for s in plain["scenes"]:
        s.pop("cap_clear", None)
    assert tl["duration"] == plain["duration"] and [s["duration"] for s in tl["scenes"]] == [s["duration"] for s in plain["scenes"]]


def e_last_scene(clear: bool, words=True):
    """Video E's last scene (17.59 to 30.40 s, 12.8 s long, its words over by about 7.6 s; docs/END_HOLD_AND_PICTURE_LABELS_2026-12-04.md) on an invented title over the golden pins' picture."""
    w = [[t, a + 0.4, b + 0.4] for t, a, b in (("Same", 4.8, 5.2), ("sound,", 5.2, 5.8), ("different", 5.8, 6.4), ("messages.", 6.4, 7.2))] if words else []
    tl = tl_of("9:16", [("image", {"asset": "P2", "ken_burns": "in"}, 12.8, w)])
    if clear:
        tl["scenes"][0]["cap_clear"] = True
    return tl


def frame_sha(tl, t):
    release_caches()
    return hashlib.sha256(tl_renderer(tl).frame_at(t).tobytes()).hexdigest()


def test_the_caption_shows_while_spoken_and_is_gone_from_0_8_s_after_the_last_word():
    last = 7.6
    assert frame_sha(e_last_scene(True), 6.5) == frame_sha(e_last_scene(False), 6.5)                 # while spoken: the same frame as before
    assert frame_sha(e_last_scene(True), last + 0.3) == frame_sha(e_last_scene(False), last + 0.3)   # inside the 0.6 s linger: still the same
    for t in (last + 0.9, last + 3.0, 12.0):
        got = frame_sha(e_last_scene(True), t)
        assert got == frame_sha(e_last_scene(False, words=False), t)                                 # gone: the picture alone, exactly
        assert got != frame_sha(e_last_scene(False), t)                                              # before: the caption was still up


def test_the_fade_is_monotonic_and_bounded():
    w = [("a", 0.0, 1.0), ("b", 1.0, 2.0)]
    vals = [captions.clear_fade(w, t) for t in (0.0, 2.0, 2.6, 2.7, 2.85, 3.0)]
    assert vals[0] == vals[1] == vals[2] == 1.0 and 0.0 < vals[3] < 1.0 and vals[4] == vals[5] == 0.0
    assert captions.CLEAR_AFTER_S == 0.6 and captions.CLEAR_FADE_S == 0.2


def test_a_scene_without_the_mark_draws_the_caption_to_its_end_as_before():
    tl = tl_of("9:16", [("title", {"title": "A calm title", "subtitle": "sub"}, 6.0, [list(w) for w in WORDS])])
    bare = tl_of("9:16", [("title", {"title": "A calm title", "subtitle": "sub"}, 6.0, [])])
    assert frame_sha(tl, 5.0) != frame_sha(bare, 5.0)
