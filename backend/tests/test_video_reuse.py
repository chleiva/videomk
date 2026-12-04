"""W3.2 / R480 (docs/MAKE_ANOTHER.md): the same finished video in another shape or language, made from its stored plan.

Deterministic: recorded QA plans (tests/fixtures/qa_r464, tests/fixtures/v3), the real answers of 3 translation calls (scripts/reuse_translation_capture.py, USD 0.0743)
replayed STRICTLY (the exact system prompt and user message, or the test fails), the board geometry laid out locally by the renderer's own score, moto for the
launcher. No model, no render, no network, USD 0.00."""
import copy
import json
import os
import uuid

import boto3
import pytest

import video_reuse_api
from common import delivery, plans, video_reuse, wallet
from engine import format_options, plan as plan_mod, reuse, reuse_run, voices, whiteboard_policy
from engine.whiteboard import score
from common import vidup
from tests.test_video_retry import BUCKET, env  # noqa: F401  (fixture)

HERE = os.path.dirname(__file__)
FX = os.path.join(HERE, "fixtures")
CALLS = json.load(open(os.path.join(FX, "reuse", "translation_calls.json"), encoding="utf-8"))
USER = "u1"


def load(rel):
    d = json.load(open(os.path.join(FX, rel), encoding="utf-8"))
    return copy.deepcopy(d.get("plan", d))


def apollo():
    return load("qa_r464/apollo_r464.json")


# ============================================================================= 1. the price (R358)
def test_the_knob_is_off_by_default_and_the_price_knobs_are_the_measured_numbers():
    k = plans.KNOBS
    assert k["video_reuse_on"][0] is False
    assert {n: k[n][0] for n in video_reuse.DEFAULTS} == video_reuse.DEFAULTS
    assert plans.clean_config({})["video_reuse_on"] is False


@pytest.mark.parametrize("seconds,res,scale,kind,credits", [
    (46.3, "1080p", 10, "shape", 4), (46.3, "1080p", 10, "language", 8), (60.0, "1080p", 10, "shape", 4), (61.0, "1080p", 10, "shape", 7),
    (129.3, "1080p", 10, "shape", 9), (129.3, "1080p", 10, "language", 20), (180.0, "1080p", 10, "language", 25), (720.0, "1080p", 10, "shape", 31),
    (60.0, "2160p", 10, "shape", 25), (60.0, "2160p", 10, "language", 56), (46.3, "1080p", 1, "shape", 1), (46.3, "1080p", 1, "language", 1), (300.0, "1080p", 1, "language", 5),
])
def test_price_table(seconds, res, scale, kind, credits):
    p = video_reuse.price(kind, seconds, res, {"credit_scale": scale})
    assert p["credits"] == credits
    assert round(sum(ln["credits"] for ln in p["lines"]), 4) == pytest.approx(p["units"] * scale / 10, abs=1e-3)
    assert all(ln["label_key"].startswith("credits.line.reuse_") for ln in p["lines"])


@pytest.mark.parametrize("kind", ["shape", "language"])
@pytest.mark.parametrize("res", ["1080p", "2160p"])
def test_the_price_covers_the_measured_p90_cost_at_the_typical_margin_for_every_length(kind, res):
    """R358: one reference credit covers USD 0.015 of real cost. The P90 cost of each part, per started minute (+ the fixed part), must be under what the price covers."""
    m = video_reuse.MEASURED
    for seconds in range(15, 721, 15):
        p = video_reuse.price(kind, seconds, res, {"credit_scale": 10})
        render = m["render_4k_p90"] if res == "2160p" else m["render_hd_p90"]
        per_min = render + m["pictures_p90"] + ((m["speech_p90"] + m["translation_per_min"] * m["translation_repair_factor"]) if kind == "language" else 0.0)
        cost = m["fixed_usd"] + (m["safety_p90"] if kind == "language" else 0.0) + p["minutes"] * per_min
        assert p["credits"] * video_reuse.USD_PER_REFERENCE_CREDIT >= cost - 1e-9, (seconds, p, cost)


def test_a_reuse_costs_far_less_than_a_new_video_of_the_same_length():
    """Against a NEW video of the same output length (a translation is up to 1.25 x longer when spoken: a new video of that length is what it is compared with)."""
    for seconds in (30, 46, 60, 120, 180, 400, 600):
        assert video_reuse.price("shape", seconds, "1080p", {"credit_scale": 10})["credits"] < 0.5 * video_reuse.started_minutes(seconds) * 10   # v1/v2 base: 10 a started minute
        assert video_reuse.price("language", seconds, "1080p", {"credit_scale": 10})["credits"] < video_reuse.started_minutes(seconds * 1.25) * 10


def test_the_language_price_counts_the_longer_spoken_translation():
    assert video_reuse.price("language", 50, "1080p", {"credit_scale": 10})["minutes"] == 2   # 50 s x 1.25 = 62.5 s: two started minutes
    assert video_reuse.price("shape", 50, "1080p", {"credit_scale": 10})["minutes"] == 1


def test_the_recorded_translation_calls_cost_what_the_price_assumes():
    assert CALLS["spend"]["calls"] == 3 and CALLS["spend"]["usd"] < 0.10
    for r in CALLS["runs"]:
        assert r["usable"] and r["problems"] == []
        per_started_min = r["meta"]["cost_usd"] / video_reuse.started_minutes(r["seconds"])
        assert per_started_min <= video_reuse.MEASURED["translation_per_min"] + 1e-4, r["plan"]


# ============================================================================= 2. what can be reused
def test_blockers_of_the_recorded_plans():
    a = apollo()
    assert reuse.shape_blockers(a, "9:16") == [] and reuse.language_blockers(a, "es") == []
    assert reuse.shape_blockers(a, "16:9") == ["same_shape"] and reuse.language_blockers(a, "en") == ["same_language"]
    assert reuse.language_blockers(a, "ko") == ["language_not_ready"]   # Korean has no voice: not one of the nine
    assert "characters" in reuse.common_blockers(load("plans/cartoon_sea_lighthouse_9x16.json"))
    assert "several_languages" in reuse.common_blockers(load("plans/cartoon_sea_lighthouse_9x16.json"))
    assert reuse.common_blockers(load("plans/pl_rainbow_wb_plan.json")) == ["plan_too_old"]   # no measured media in the plan
    assert reuse.common_blockers({"kind": "recording"}) == ["recording"]
    b = apollo()
    b["script_mode"] = {"mode": "as_written", "from": "words"}
    assert "own_script" in reuse.language_blockers(b, "es") and reuse.shape_blockers(b, "9:16") == []
    c = apollo()
    c["stage_background"] = {"id": "forest", "kind": "scene", "scene": "forest_wide", "shown": "stage"}
    assert "chosen_background" in reuse.shape_blockers(c, "9:16")


def test_row_blockers():
    ok = {"status": "COMPLETE", "video_uri": "s3://b/k.mp4", "plan_key": "generation/v2/x/plan_r1.json"}
    assert video_reuse.row_blockers(ok) == []
    assert video_reuse.row_blockers({**ok, "status": "FAILED"}) == ["not_finished"]
    assert "recording" in video_reuse.row_blockers({**ok, "edit_route": {"route": "recording"}})
    assert "characters" in video_reuse.row_blockers({**ok, "look": {"applied": "cartoon"}})
    assert video_reuse.row_blockers({k: v for k, v in ok.items() if k != "plan_key"}) == ["plan_too_old"]


def _offer(item, plan, cfg=None):
    return video_reuse.offer(item, plan, cfg=cfg or {"credit_scale": 10}, aspects=["16:9", "9:16", "1:1", "4:5"], languages=list(reuse.LANGUAGES),
                             labels=dict(format_options.LANGUAGE_LABELS), aspect_labels={a["id"]: a["label"] for a in format_options.ASPECTS})


def test_the_offer_of_a_real_video():
    item = {"status": "COMPLETE", "video_uri": "s3://b/k", "plan_key": "k", "duration_s": 46.3}
    o = _offer(item, apollo())
    assert o["shape"] == {"available": True, "credits": 4, "from": "16:9", "options": [{"id": "9:16", "label": "Vertical"}, {"id": "1:1", "label": "Square"}, {"id": "4:5", "label": "Portrait"}], "minutes": 1}
    assert o["language"]["available"] and o["language"]["credits"] == 8 and o["language"]["from"] == "en"
    assert [x["id"] for x in o["language"]["options"]] == ["es", "fr", "de", "it", "pt", "nl", "pl", "fi"]
    gone = _offer(item, None)
    assert gone["shape"] == {"available": False, "reason": "expired"} and gone["language"]["reason"] == "expired"
    long = _offer({**item, "duration_s": 700}, apollo())
    assert long["shape"]["available"] and long["language"] == {"available": False, "reason": "too_long"}
    cart = _offer({**item, "look": {"applied": "cartoon"}}, apollo())
    assert cart["shape"]["reason"] == "characters" and cart["language"]["reason"] == "characters"


# ============================================================================= 3. a new shape: the re-layout
def _relayout(p, aspect):
    return reuse.relayout(p, aspect, frame_dict=format_options.frame_dict, settle_fit=vidup.settle_fit, compose=whiteboard_policy.compose, untangle=whiteboard_policy.untangle, defects=score.defects)


@pytest.mark.parametrize("aspect", ["9:16", "1:1", "4:5"])
def test_a_real_video_gets_the_frame_of_the_new_shape_and_nothing_else_changes(aspect):
    src = apollo()
    before = json.dumps(src, sort_keys=True)
    p, st = _relayout(src, aspect)
    assert json.dumps(src, sort_keys=True) == before   # the source is never changed
    assert p["frame"] == format_options.frame_dict(aspect, "1080p", "other")
    assert [b["narration"] for b in p["beats"]] == [b["narration"] for b in src["beats"]]
    assert [b["media"] for b in p["beats"]] == [b["media"] for b in src["beats"]]   # the same audio and pictures
    assert all(not plan_mod.needs_media(p, b) for b in p["beats"])   # nothing to make again: render only


@pytest.mark.parametrize("aspect", ["16:9", "1:1", "4:5"])
def test_hand_drawn_boards_are_laid_out_again_for_the_new_shape_and_none_overlaps_or_leaves_the_board(aspect):
    src = load("v3/live_wp7_es_vacunas_916_whiteboard.plan.json")
    p, st = _relayout(src, aspect)
    assert st["boards"] >= 4
    captions = bool(p.get("captions", True))
    for group in reuse.board_groups(p["beats"]):
        d = score.defects(group, aspect, captions)
        assert not d["overlaps"] and not d["off_board"], (aspect, d)


def test_the_creators_own_clip_is_placed_whole_by_the_rule_of_the_new_shape():
    src = apollo()
    src["video_assets"] = [{"id": "c1", "w": 1920, "h": 1080, "key": "generation/v2/x/assets/uclip_c1.mp4"}, {"id": "c2", "w": 1080, "h": 1920, "key": "k"}]
    src["beats"][1]["scene"] = {"type": "clip", "props": {"user_clip": "c1", "fit": "fill", "alt": "my clip"}}
    src["beats"][2]["scene"] = {"type": "photo_collage", "props": {"slots": [{"user_clip": "c2", "fit": "fill"}]}}
    p, st = _relayout(src, "9:16")
    assert st["clips_refit"] == 2
    assert p["beats"][1]["scene"]["props"]["fit"] == vidup.placement_rule(1920, 1080, "9:16", "1080p")["fit"]
    assert p["beats"][2]["scene"]["props"]["slots"][0]["fit"] == vidup.placement_rule(1080, 1920, "9:16", "1080p")["fit"]
    assert p["beats"][1]["scene"]["props"]["fit"] != "fill"   # a landscape clip in a tall frame is never blown up to fill it (R459: never a crop of a face)


def test_a_board_that_cannot_be_laid_out_blocks_the_reuse_before_any_charge():
    src = load("v3/live_wp7_es_vacunas_916_whiteboard.plan.json")
    with pytest.raises(reuse.Blocked) as e:
        reuse.relayout(src, "16:9", frame_dict=format_options.frame_dict, settle_fit=vidup.settle_fit, compose=whiteboard_policy.compose, untangle=None,
                       defects=lambda g, a, c: {"overlaps": [["a", "b"]], "off_board": []})
    assert e.value.reason == "board_layout"


# ============================================================================= 4. a new language: the translation
class Strict:
    """The recorded answers, replayed only for exactly the request they answered."""

    def __init__(self, runs, mutate=None):
        self.runs, self.calls, self.mutate = list(runs), [], mutate

    def __call__(self, system, user, **kw):
        assert system == reuse.SYSTEM
        r = next((x for x in self.runs if x["user"] == user.split("\n\nYour last answer")[0]), None)
        assert r is not None, "no recorded answer for this exact request"
        assert kw["output_format"] == reuse.SCHEMA and kw["effort"] == "low" and kw["max_tokens"] == r["max_tokens"]
        self.calls.append(user)
        text = self.mutate(r["text"], len(self.calls)) if self.mutate else r["text"]
        return text, dict(r["meta"])


class Store:
    def __init__(self, keys):
        self.keys = set(keys)
        self.copied = []
        self.working = set()

    def head(self, k):
        return {"Metadata": {}} if k in self.keys else None

    def copy(self, src, dst, working=False):
        if src not in self.keys:
            raise KeyError(src)
        self.copied.append((src, dst))
        self.keys.add(dst)
        if working:
            self.working.add(dst)


def _deps(plans_by_key, store, *, complete=None, safety=None, costs=None):
    put = {}
    return reuse_run.Deps(get_json=lambda k: copy.deepcopy(plans_by_key[k]), put_json=lambda k, v: put.__setitem__(k, v), prefix=lambda vid: f"generation/v2/{vid}/",
                          io=reuse.Io(store.head, store.copy), frame_dict=format_options.frame_dict, settle_fit=vidup.settle_fit, needs_media=plan_mod.needs_media,
                          compose=whiteboard_policy.compose, untangle=whiteboard_policy.untangle, defects=score.defects, complete=complete, safety=safety,
                          voice_for=lambda v, lang, region, taken: voices.safe_voice(v, lang, region, taken), lang_name=lambda c: {"en": "English", "es": "Spanish", "de": "German"}.get(c, c),
                          add_cost=(costs.append if costs is not None else (lambda usd: None)), now=lambda: 1764806400.0), put


SRC = "6ed8337e-b917-542f-9c91-3d03df3c269d"   # the recorded QA video of the Apollo plan (its keys are in the plan)


def _src_store(p, drop=()):
    keys = set(reuse.stored_keys(p, f"generation/v2/{SRC}/"))
    keys |= {k[:-4] + ".words.json" for k in keys if k.endswith(".wav")}
    return Store(keys - set(drop))


def test_the_recorded_answers_replay_and_translate_every_word_on_screen():
    for r in CALLS["runs"]:
        p = load(r["plan"])
        req = reuse.translation_request(p, r["to"])
        assert reuse.user_message(req, lambda c: {"en": "English", "es": "Spanish", "de": "German"}[c]) == r["user"]
        ans, problems = reuse.check_answer(req, json.loads(r["text"]))
        assert ans is not None and problems == []
        q, st = reuse.apply_translation(p, req, ans, r["to"], voice_for=lambda v, taken: v)
        assert st["screen_kept"] == 0 and st["numbers_changed"] == 0
        assert st["scenes"] == sum(1 for b in p["beats"] if b.get("narration") and not b.get("silent"))
        for a, b in zip(p["beats"], q["beats"]):   # pictures, queries and ids never change
            assert reuse.AUDIO_FIELDS and {k: v for k, v in (a.get("media") or {}).items() if k not in reuse.AUDIO_FIELDS} == (b.get("media") or {})
            assert a["scene"]["type"] == b["scene"]["type"]
            for k in ("image_query", "image_queries", "clip_query", "user_clip", "photo"):
                assert (a["scene"]["props"] or {}).get(k) == (b["scene"]["props"] or {}).get(k)


def test_a_sequence_follows_its_translated_actor_names():
    r = CALLS["runs"][1]
    p = load(r["plan"])
    req = reuse.translation_request(p, "de")
    ans, _ = reuse.check_answer(req, json.loads(r["text"]))
    q, _ = reuse.apply_translation(p, req, ans, "de", voice_for=lambda v, taken: v)
    seq = next(b["scene"]["props"] for b in q["beats"] if b["scene"]["type"] == "sequence")
    for m in seq["messages"]:
        assert m["from"] in seq["actors"] and m["to"] in seq["actors"]
    dia = next(b["scene"]["props"] for b in q["beats"] if b["scene"]["type"] == "diagram")
    ids = {n["id"] for n in dia["nodes"]}
    assert all(e[0] in ids and e[1] in ids for e in dia["edges"])   # the two ids of every edge stay ids


def test_every_element_keeps_its_structure_and_ids_when_its_words_are_translated():
    from engine.scenes import registry
    registry.load_all()
    for name, el in registry.ELEMENTS.items():
        for sample in el.samples:
            props = copy.deepcopy(sample)
            texts = reuse.scene_texts({"type": name, "props": props})
            reuse.put_texts(props, [(k, t, "Ü" + t) for k, t in texts.items()])
            try:
                el.sanitize(copy.deepcopy(sample))
            except Exception:   # noqa: BLE001 - a sample the element itself refuses is not ours to judge
                continue
            el.sanitize(props)   # the translated props are as valid as the original
            for key in reuse.KEEP_KEYS - ({"from", "to"} if name == "sequence" else set()):   # a sequence's messages name their actors: those follow (tested above)
                def vals(n, out):
                    if isinstance(n, dict):
                        for kk, v in n.items():
                            if kk == key and isinstance(v, str):
                                out.append(v)
                            vals(v, out)
                    elif isinstance(n, list):
                        for v in n:
                            vals(v, out)
                    return out
                assert vals(props, []) == vals(sample, []), (name, key)


def test_numbers_are_the_same_whatever_the_separators():
    assert reuse.numbers("650 million people in 1969, 34.5 MN") == reuse.numbers("650 millones de personas en 1969, 34,5 MN")
    assert reuse.numbers("1,000 ships") == reuse.numbers("1.000 barcos") == reuse.numbers("1 000 navires")
    assert reuse.numbers("in 1969") != reuse.numbers("en 1968")


def test_a_language_reuse_end_to_end_in_the_plan_step():
    src = apollo()
    store = _src_store(src)
    costs = []
    seen = []
    deps, put = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, store, complete=Strict(CALLS["runs"][:1]), safety=lambda words: (seen.append(words) or (False, 0.0004)), costs=costs)
    ev = {"reuse": {"from": SRC, "kind": "language", "language": "es", "plan_key": f"generation/v2/{SRC}/plan_r1.json", "src_date": "2026-12-02"}}
    out = reuse_run.run(ev, "new1", deps)
    p = out["plan"]
    assert out["plan_key"] == "generation/v2/new1/plan_r1.json" and put[out["plan_key"]] is p
    assert p["language"] == "es" and voices.language_of(p["voices"]["narrator"]) == "es"
    assert out["beat_ids"] == [b["id"] for b in p["beats"]]   # every scene gets its new speech ...
    assert all(reuse.picture_kept(p, b) for b in p["beats"])   # ... and keeps its picture
    assert costs == [pytest.approx(CALLS["runs"][0]["meta"]["cost_usd"]), 0.0004] and out["spend"]["calls"] == 1
    assert "El Eagle ha aterrizado." in seen[0]   # the safety check read the translated words
    assert not any(SRC in json.dumps(b["media"]) for b in p["beats"])   # the pictures are the new video's own copies
    assert all(dst.startswith("generation/v2/new1/assets/") for _, dst in store.copied) and not any("/audio/" in s for s, _ in store.copied)   # no old speech is copied
    assert p["target_seconds"] == 60 and p["reuse"]["kind"] == "language" and p["reuse"]["to"] == "es" and p["reuse"]["target_seconds"] == 60   # the first video's asked length
    assert out["record"][0] == {"field": "made_from", "status": "applied", "reason": "reuse_language", "delivered": "es", "from_date": "2026-12-02", "source": "product"}
    assert out["record"][1] == {"field": "language", "status": "applied", "asked": "es", "delivered": "es", "source": "product"}   # R505: its own Language entry


def test_a_language_reuse_has_a_language_entry_like_a_shape_reuse_r505():
    """Deploy round 5 (deploy log 04d, B1/B2): the shape reuse showed "Language: English / The video is narrated in English." (the first video's entry, carried), the language reuse had none."""
    stats = {"refresh": []}
    lang = reuse.record("language", src_date="2026-12-04", to="es", stats=stats, src_record=[{"field": "language", "status": "applied", "asked": "en", "delivered": "en", "source": "form"}])
    assert [e["field"] for e in lang] == ["made_from", "language"]   # the first video's English entry is dropped, the new one says Spanish
    view_en = delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(lang)}, "en")
    view_es = delivery.view({"status": "COMPLETE", "delivery": delivery.dumps(lang)}, "es")
    row = lambda v: next(e for e in v["delivery"] if e["field"] == "language")   # noqa: E731
    assert row(view_en)["line"] == "The video is narrated in Spanish." and row(view_en)["title"] == "Language"
    assert row(view_es)["line"] == "El video está narrado en español."
    assert view_en["delivery_state"] == "as_asked"
    shape = reuse.record("shape", src_date="2026-12-04", to="9:16", stats=stats, src_record=[{"field": "language", "status": "applied", "asked": "en", "delivered": "en", "source": "form"}])
    assert [e["field"] for e in shape] == ["made_from", "language"] and shape[1]["delivered"] == "en"   # unchanged: the shape reuse carries the first video's
    quiet = reuse.record("language", src_date="2026-12-04", to="es", stats=stats, src_record=[{"field": "narration", "status": "applied", "delivered": "none", "source": "form"}])
    assert quiet[1]["voiceless"] is True and delivery.line(quiet[1], "en") == "The captions and the words on screen are in Spanish."   # a video without narration is not "narrated"


def test_a_shape_reuse_end_to_end_in_the_plan_step_copies_the_speech_and_makes_nothing_again():
    src = apollo()
    store = _src_store(src)
    deps, put = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, store)
    out = reuse_run.run({"reuse": {"from": SRC, "kind": "shape", "aspect": "9:16", "plan_key": f"generation/v2/{SRC}/plan_r1.json", "src_date": "2026-12-02"}}, "new2", deps)
    p = out["plan"]
    assert out["beat_ids"] == [] and out["spend"]["calls"] == 0   # no model call, no speech, no search: a render
    assert p["frame"]["aspect"] == "9:16"
    assert all(b["media"]["audio_key"].startswith("generation/v2/new2/audio/") for b in p["beats"])
    assert any(d.endswith(".words.json") for _, d in store.copied)   # the measured word times travel with the speech (captions)
    assert delivery.line(out["record"][0], "en") == "Made from your video of 2 Dec 2026: same pictures and script, new shape (vertical 9:16)."
    assert delivery.line(out["record"][0], "es") == "Hecho a partir de tu video del 2 dic 2026: mismas imágenes y guion, nuevo formato (vertical 9:16)."


def test_an_expired_stock_picture_is_found_again_and_said():
    src = apollo()
    gone = src["beats"][1]["media"]["asset"]
    store = _src_store(src, drop=[gone])
    deps, _ = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, store)
    out = reuse_run.run({"reuse": {"from": SRC, "kind": "shape", "aspect": "1:1", "plan_key": f"generation/v2/{SRC}/plan_r1.json", "src_date": "2026-12-02"}}, "new3", deps)
    assert out["beat_ids"] == [src["beats"][1]["id"]]
    b = out["plan"]["beats"][1]
    assert b["media"]["audio_key"].startswith("generation/v2/new3/audio/") and "asset" not in b["media"]
    assert not reuse.picture_kept(out["plan"], b)
    assert [e["reason"] for e in out["record"][:2]] == ["reuse_shape", "reuse_pictures_found_again"]
    assert delivery.line(out["record"][1], "en") == "One picture of the first video had expired and was found again."


def test_stock_clips_are_copied_into_the_new_videos_folder_as_working_files():
    src = apollo()
    clip = f"generation/v2/{SRC}/assets/clip_065a8eff_0a1b2c3d.mp4"
    src["beats"][1]["scene"] = {"type": "clip", "props": {"clip_query": "rocket launch", "alt": "launch"}}
    src["beats"][1]["media"] = {**{k: v for k, v in src["beats"][1]["media"].items() if k in reuse.AUDIO_FIELDS}, "query": "rocket launch", "clip_asset": clip}
    store = _src_store(src)
    deps, _ = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, store)
    out = reuse_run.run({"reuse": {"from": SRC, "kind": "shape", "aspect": "9:16", "plan_key": f"generation/v2/{SRC}/plan_r1.json"}}, "new4", deps)
    mine = "generation/v2/new4/assets/clip_065a8eff_0a1b2c3d.mp4"
    assert out["plan"]["beats"][1]["media"]["clip_asset"] == mine and out["stats"]["clips_copied"] == 1
    assert (clip, mine) in store.copied and store.working == {mine}   # the copy expires like the original (7 days); nothing else is a working file
    assert not reuse.stored_keys(out["plan"], f"generation/v2/{SRC}/")   # nothing of the plan names the first video's folder any more


def test_a_bad_answer_gets_one_repair_call_and_never_a_third():
    src = apollo()
    first = {"n": 0}

    def mutate(text, n):
        return "not json" if n == 1 else text
    deps, _ = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, _src_store(src), complete=Strict(CALLS["runs"][:1], mutate))
    out = reuse_run.run({"reuse": {"from": SRC, "kind": "language", "language": "es", "plan_key": f"generation/v2/{SRC}/plan_r1.json"}}, "n5", deps)
    assert out["spend"]["calls"] == 2 and out["plan"]["language"] == "es"
    s2 = Strict(CALLS["runs"][:1], lambda t, n: "{}")
    deps, put = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, _src_store(src), complete=s2)
    out = reuse_run.run({"reuse": {"from": SRC, "kind": "language", "language": "es", "plan_key": f"generation/v2/{SRC}/plan_r1.json"}}, "n6", deps)
    assert out == {"blocked": "translation_failed"} and len(s2.calls) == 2 and put == {}


def test_a_changed_number_asks_once_more_then_says_so():
    src = apollo()

    def change(text, n):
        return text.replace("650", "600")
    s = Strict(CALLS["runs"][:1], change)
    deps, _ = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, _src_store(src), complete=s)
    out = reuse_run.run({"reuse": {"from": SRC, "kind": "language", "language": "es", "plan_key": f"generation/v2/{SRC}/plan_r1.json", "src_date": "2026-12-02"}}, "n7", deps)
    assert len(s.calls) == 2 and "keep every number" in s.calls[1]
    facts = [e for e in out["record"] if e["field"] == "facts"]
    assert facts and facts[0]["reason"] == "reuse_numbers_changed" and facts[0]["n"] == 1


def test_the_safety_check_on_the_translated_words_stops_the_video():
    src = apollo()
    deps, put = _deps({f"generation/v2/{SRC}/plan_r1.json": src}, _src_store(src), complete=Strict(CALLS["runs"][:1]), safety=lambda w: (True, 0.0004))
    assert reuse_run.run({"reuse": {"from": SRC, "kind": "language", "language": "es", "plan_key": f"generation/v2/{SRC}/plan_r1.json"}}, "n8", deps) == {"rejected": "safety"}
    assert put == {}


def test_a_plan_of_another_video_or_a_gone_plan_is_never_read():
    src = apollo()
    deps, _ = _deps({}, _src_store(src))
    assert reuse_run.run({"reuse": {"from": SRC, "kind": "shape", "aspect": "9:16", "plan_key": "generation/v2/other/plan_r1.json"}}, "n9", deps) == {"blocked": "bad_request"}
    assert reuse_run.run({"reuse": {"from": SRC, "kind": "shape", "aspect": "9:16", "plan_key": f"generation/v2/{SRC}/plan_r1.json"}}, "n9", deps) == {"blocked": "expired"}
    assert reuse_run.run({"reuse": {"from": SRC, "kind": "shape", "aspect": "9:16", "plan_key": f"generation/v2/{SRC}/../x/plan_r1.json"}}, "n9", deps) == {"blocked": "bad_request"}


# ============================================================================= 5. the beat step keeps the pictures
def test_the_beat_step_of_a_translated_plan_makes_speech_and_never_searches_a_picture(monkeypatch):
    from engine.handlers import beat_handler
    src = apollo()
    req = reuse.translation_request(src, "es")
    ans, _ = reuse.check_answer(req, json.loads(CALLS["runs"][0]["text"]))
    p, _ = reuse.apply_translation(src, req, ans, "es", voice_for=lambda v, taken: "Lucia")
    p["reuse"] = {"kind": "language"}
    beat = p["beats"][1]
    monkeypatch.setattr(beat_handler.awsio, "get_json", lambda k: p)
    monkeypatch.setattr(beat_handler, "make_audio", lambda plan, b, vid, cf: {"tts_hash": "h", "audio_key": "generation/v2/v/audio/h.wav", "duration": 5.0})
    monkeypatch.setattr(beat_handler, "make_photo", lambda *a, **k: pytest.fail("a picture was searched again"))
    monkeypatch.setattr(beat_handler.making_progress, "record_beat", lambda *a, **k: None)
    out = beat_handler.handler({"video_id": "v", "beat_id": beat["id"], "plan_key": "k"}, None)
    assert out["media"]["asset"] == src["beats"][1]["media"]["asset"] and out["media"]["audio_key"].endswith("h.wav")


# ============================================================================= 6. the launcher: quote and Create
def _plan_to_s3(env, video_id, plan):
    key = f"generation/v2/{video_id}/plan_r3.json"
    env.s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(plan).encode())
    return key


def _done_video(env, plan=None, **extra):
    vid = str(uuid.uuid4())
    key = _plan_to_s3(env, vid, plan or apollo())
    item = {"video_id": vid, "user_id": USER, "prompt": "The Apollo 11 mission in one minute", "status": "COMPLETE", "video_uri": f"s3://{BUCKET}/videos/{USER}/{vid}/final.mp4",
            "plan_key": key, "duration_s": 46, "created_at": "2026-12-02T09:00:00Z", "title": "Apollo 11",
            "request_json": json.dumps({"options": {"target_minutes": 1, "aspect": "16:9", "language": "en", "voice": "en-amy", "music": "off", "captions": True}, "library_media": []}), **extra}
    env.ddb.Table("Videos").put_item(Item=item)
    return vid


def _ev(resource, body, user=USER):
    return {"resource": resource, "httpMethod": "POST", "pathParameters": {"user_id": user}, "headers": {}, "body": json.dumps(body), "requestContext": {"authorizer": {"claims": {"sub": user}}}}


@pytest.fixture
def launch(env, monkeypatch):
    monkeypatch.setattr(video_reuse_api, "_s3", env.s3)
    monkeypatch.setattr(video_reuse_api, "_sfn", env.sfn)
    monkeypatch.setenv("READY_ASPECTS", "16:9,9:16,1:1,4:5")
    monkeypatch.setenv("VIDEO_LANGUAGES", "en,es,fr,de")
    plans.set_config({"video_reuse_on": True, "credit_scale": 10})
    yield env
    plans.set_config(None)


def _call(env, resource, body, user=USER):
    r = env.sl.handler(_ev(resource, body, user), None)
    return r["statusCode"], json.loads(r["body"])


def test_the_quote_answers_null_while_the_knob_is_off(env, monkeypatch):
    monkeypatch.setattr(video_reuse_api, "_s3", env.s3)
    plans.set_config(None)
    vid = _done_video(env)
    assert _call(env, "/users/{user_id}/videos/quote", {"reuse_of": vid}) == (200, {"reuse": None, "reason": "off"})
    code, b = _call(env, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "shape", "aspect": "9:16"}})
    assert code == 409 and b["code"] == "reuse_unavailable" and env.sfn.calls == []


def test_the_quote_of_a_finished_video(launch):
    vid = _done_video(launch)
    code, b = _call(launch, "/users/{user_id}/videos/quote", {"reuse_of": vid})
    assert code == 200
    r = b["reuse"]
    assert r["video_id"] == vid and r["shape"]["credits"] == 4 and r["language"]["credits"] == 8
    assert [o["id"] for o in r["language"]["options"]] == ["es", "fr", "de"]   # the stage's languages with a voice, never the first video's own
    assert _call(launch, "/users/{user_id}/videos/quote", {"reuse_of": vid}, user="someone-else")[0] == 404   # another person's video is simply not found


def test_create_from_a_finished_video_charges_its_own_price_and_starts_without_planning(launch):
    vid = _done_video(launch)
    wallet.give_credits(USER, 50)
    before = wallet.balance(USER)["balance"]
    code, b = _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "shape", "aspect": "9:16"}, "credits": 4, "client_request_id": "abcdef123456"})
    assert code == 202 and b["credits"] == 4
    assert wallet.balance(USER)["balance"] == before - 4
    row = launch.ddb.Table("Videos").get_item(Key={"video_id": b["video_id"]})["Item"]
    assert row["reuse_kind"] == "shape" and row["reuse_of"] == vid and int(row["credits_charged"]) == 4 and row["aspect"] == "9:16"
    req = json.loads(row["request_json"])
    assert req["options"]["reuse"] == {"from": vid, "kind": "shape", "aspect": "9:16", "plan_key": f"generation/v2/{vid}/plan_r3.json", "src_date": "2026-12-02",
                                         "seconds": 46.0}   # the first video's measured length travels to the plan step (deploy round 4: the length)
    assert req["options"]["aspect"] == "9:16" and req["options"]["music"] == "off" and req["options"]["voice"] == "en-amy"
    sent = json.loads(launch.sfn.calls[-1]["input"])
    assert sent["reuse"]["kind"] == "shape" and "prompt" not in sent   # ids only in the workflow input (R353)
    again = _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "shape", "aspect": "9:16"}, "credits": 4, "client_request_id": "abcdef123456"})
    assert again[0] == 202 and again[1]["video_id"] == b["video_id"] and wallet.balance(USER)["balance"] == before - 4   # a second tap charges nothing
    import quote_api
    assert quote_api.retry_credits(row, 1.0, None, {"credit_scale": 10}) == 4   # "Try again" of a reuse pays its own price, never a new video's


def test_a_language_reuse_drops_the_voice_of_the_first_language(launch):
    vid = _done_video(launch)
    wallet.give_credits(USER, 50)
    code, b = _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "language", "language": "es"}, "credits": 8})
    assert code == 202
    row = launch.ddb.Table("Videos").get_item(Key={"video_id": b["video_id"]})["Item"]
    opts = json.loads(row["request_json"])["options"]
    assert opts["language"] == "es" and "voice" not in opts and "title" not in row


def test_refusals_of_create(launch):
    vid = _done_video(launch)
    wallet.give_credits(USER, 50)
    code, b = _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "shape", "aspect": "9:16"}, "credits": 3})
    assert code == 409 and b["code"] == "price_changed" and b["credits"] == 4
    assert _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "shape", "aspect": "16:9"}})[1]["code"] == "reuse_unavailable"   # its own shape
    assert _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "language", "language": "ko"}})[1]["code"] == "reuse_unavailable"
    assert _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "shape", "aspect": "9:16"}}, user="u2")[0] == 404
    cartoon = _done_video(launch, plan=load("plans/cartoon_sea_lighthouse_9x16.json"))
    assert _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": cartoon, "kind": "shape", "aspect": "16:9"}})[1]["reason"] == "characters"
    launch.s3.delete_object(Bucket=BUCKET, Key=f"generation/v2/{vid}/plan_r3.json")
    assert _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "shape", "aspect": "9:16"}})[1]["reason"] == "expired"
    assert launch.sfn.calls == []


def test_not_enough_credits(launch):
    vid = _done_video(launch)
    code, b = _call(launch, "/users/{user_id}/videos/generate", {"reuse": {"from": vid, "kind": "language", "language": "es"}})
    assert code == 402 and b["code"] == "insufficient_credits" and launch.sfn.calls == []


def test_the_draft_carries_the_brief_of_the_first_video(launch):
    from tests.test_video_retry import _event
    vid = _done_video(launch, request_json=json.dumps({"options": {"target_minutes": 1, "aspect": "16:9", "language": "en", "voice": "en-amy", "pace": "slower",
                                                                    "backdrop": {"id": "forest"}, "music_mood": "calm", "reuse": {"from": "x"}}, "library_media": []}))
    r = launch.vr.draft_handler(_event(vid, method="GET", resource="/users/{user_id}/videos/{video_id}/draft"))
    opts = json.loads(r["body"])["options"]
    assert opts["pace"] == "slower" and opts["backdrop"] == {"id": "forest"} and opts["voice"] == "en-amy" and "reuse" not in opts


# ============================================================================= 7. the margin report line
def test_the_margin_report_has_a_reuse_class_and_line():
    import sys
    sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
    import margin_report as mr
    rows = [{"status": "COMPLETE", "reuse_kind": "shape", "duration_s": 50, "cost_usd": 0.001, "c_render": 0.02, "reuse_units": 3.8, "credits_charged": 4, "credit_scale": 10},
            {"status": "COMPLETE", "reuse_kind": "language", "duration_s": 58, "cost_usd": 0.03, "c_render": 0.03, "c_reuse": 0.015, "reuse_units": 7.3, "credits_charged": 8, "credit_scale": 10}]
    assert mr.classify(rows[0]) == "reuse: shape" and mr.classify(rows[1]) == "reuse: language"
    line = mr.reuse_line(rows)
    assert line["shape"]["verdict"] == "ok" and line["language"]["verdict"] == "ok"
    over = mr.reuse_line([{**rows[0], "c_render": 0.2}])
    assert over["shape"]["verdict"].startswith("OVER")
    assert mr.reuse_line([])["shape"]["verdict"] == "no data"
    assert "SAME VIDEO, NEW SHAPE" in mr.render(mr.analyse(rows), None)
