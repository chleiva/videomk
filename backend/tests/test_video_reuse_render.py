"""W3.2 (docs/MAKE_ANOTHER.md), deploy round 4 (docs/DEPLOY_LOG_2026-12-04c.md): a 9:16 reuse of a stock-clip video rendered both clip scenes EMPTY and came out
26.3 s instead of 30.4 s. These tests run the reuse through the real Plan (reuse_run), Beat (beat_handler), Timeline (timeline_handler) steps and the real render
clip loader (render_chunk_handler.make_clip_loader), with storage, speech and the clip decoder stubbed:

  * the recorded QA plans of 4 Dec 2026 (tests/fixtures/reuse/qa_v5_cats_source_plan.json, the source video 04da4955; qa_r1_shape_reuse_plan.json, the failed reuse
    929c1299, and both their timelines),
  * the recorded German translation of the lighthouse plan (tests/fixtures/reuse/translation_calls.json, replayed strictly),

so every clip scene is proven to load, the expired-clip path never leaves a clip scene without footage, the length is the first video's, and the language reuse
re-times its captions on the new speech, runs the safety check and takes the nearest voice. No model, no render, no network: USD 0.00."""
import copy
import json
import os
import re

import pytest

from engine import reuse, reuse_run, voices
from tests.test_video_reuse import CALLS, FX, Store, Strict, _deps, load

V5 = "04da4955-d212-59f1-aefa-6a2e83a394bf"   # QA video V5 "Why do cats purr? 30 seconds" (16:9, 720p, two stock clips)


def _read(rel):
    with open(os.path.join(FX, "reuse", rel), encoding="utf-8") as f:
        return json.load(f)


def _src_prefix(plan):
    return re.search(r"generation/v2/([^/]+)/", json.dumps(plan)).group(0)


def _store_of(plan, drop=()):
    pfx = _src_prefix(plan)
    keys = set(reuse.stored_keys(plan, pfx))
    keys |= {k[:-4] + ".words.json" for k in keys if k.endswith(".wav")}
    return Store(keys - set(drop))


class Bucket:
    """The video bucket as the steps see it through engine.awsio: JSON files, other files, `head`."""

    def __init__(self, store, files=None):
        self.store, self.json = store, dict(files or {})

    def get_json(self, k):
        if k in self.json:
            return copy.deepcopy(self.json[k])
        raise KeyError(k)

    def put_json(self, k, v):
        self.json[k] = copy.deepcopy(v)
        self.store.keys.add(k)

    def head(self, k):
        return {"Metadata": {}} if k in self.store.keys else None

    def get_bytes(self, k):
        if k in self.store.keys:
            return b"\x00mp4"
        raise KeyError(k)


@pytest.fixture
def bucket(monkeypatch):
    from engine import awsio
    holder = {}

    def use(store, files=None):
        b = Bucket(store, files)
        for name in ("get_json", "put_json", "head", "get_bytes"):
            monkeypatch.setattr(awsio, name, getattr(b, name))
        monkeypatch.setattr(awsio, "prefix", lambda vid: f"generation/v2/{vid}/")
        holder["b"] = b
        return b
    return use


def _timeline(video_id, plan_key, beats=()):
    from engine.handlers import timeline_handler
    out = timeline_handler.handler({"video_id": video_id, "plan_key": plan_key, "rev": 1, "mode": "final", "beats": list(beats)}, None)
    from engine import awsio
    return out, awsio.get_json(out["timeline_key"])


def _clip_scenes_load(monkeypatch, tmp_path, video_id, tl):
    """Every clip scene of the timeline through the RENDER's own clip loader (the decoder stubbed): {scene id: loaded or None}."""
    from engine import clips
    from engine.handlers import render_chunk_handler
    monkeypatch.setattr(clips, "ClipFrames", lambda path: ("frames", os.path.basename(path)))
    load = render_chunk_handler.make_clip_loader(video_id, str(tmp_path))
    got = {s["id"]: load(str((s.get("props") or {}).get("asset") or "")) for s in tl["scenes"] if s["type"] == "clip"}
    assert got, "no clip scene in this timeline"
    return got


# ============================================================================= 1. a new shape: every clip scene has its footage
def test_the_failed_qa_reuse_is_the_defect_this_fixes(monkeypatch, tmp_path):
    """The recorded reuse of round 4 (929c1299): its clip scenes point at the FIRST video's folder, which the render refuses: empty scenes. Kept as the proof that the
    loader check below catches it."""
    tl = _read("qa_r1_shape_reuse_timeline.json")
    got = _clip_scenes_load(monkeypatch, tmp_path, "929c1299-5fd7-5493-a9af-943aa422cc25", tl)
    assert list(got.values()) == [None, None]
    assert tl["duration"] == pytest.approx(26.326) and _read("qa_v5_cats_source_timeline.json")["duration"] == pytest.approx(30.4)


def test_a_shape_reuse_of_the_qa_stock_clip_video_loads_every_clip_and_keeps_its_length(bucket, monkeypatch, tmp_path):
    src = _read("qa_v5_cats_source_plan.json")
    store = _store_of(src)
    deps, put = _deps({f"generation/v2/{V5}/plan_r1.json": src}, store)
    out = reuse_run.run({"reuse": {"from": V5, "kind": "shape", "aspect": "9:16", "plan_key": f"generation/v2/{V5}/plan_r1.json", "src_date": "2026-12-04", "seconds": 30.4}},
                        "r1new", deps)
    p = out["plan"]
    assert out["beat_ids"] == [] and out["stats"]["clips_copied"] == 2 and out["stats"]["missing"] == 0
    assert len(store.working) == 2 and all(k.startswith("generation/v2/r1new/assets/clip_") for k in store.working)
    assert p["target_seconds"] == 30 and p["reuse"]["target_seconds"] == 30 and p["reuse"]["src_duration"] == 30.4
    assert (p["frame"]["width"], p["frame"]["height"]) == (720, 1280)   # same quality as the first video (720p): the rule of docs/MAKE_ANOTHER.md
    bucket(store, put)
    res, tl = _timeline("r1new", out["plan_key"])
    assert tl["duration"] == pytest.approx(_read("qa_v5_cats_source_timeline.json")["duration"])   # 30.4 s, as the first video (was 26.3 s)
    got = _clip_scenes_load(monkeypatch, tmp_path, "r1new", tl)
    assert len(got) == 2 and all(v is not None for v in got.values())   # both stock-clip scenes have their footage


def test_a_reuse_never_cuts_its_speech(bucket, monkeypatch):
    from engine.handlers import timeline_handler
    src = _read("qa_v5_cats_source_plan.json")
    store = _store_of(src)
    deps, put = _deps({f"generation/v2/{V5}/plan_r1.json": src}, store)
    out = reuse_run.run({"reuse": {"from": V5, "kind": "shape", "aspect": "1:1", "plan_key": f"generation/v2/{V5}/plan_r1.json"}}, "r1sq", deps)
    monkeypatch.setattr(timeline_handler, "fit_speech", lambda *a, **k: pytest.fail("a reused video's speech was cut"))
    bucket(store, put)
    _timeline("r1sq", out["plan_key"])


def test_an_expired_stock_clip_is_found_again_and_no_clip_scene_renders_empty(bucket, monkeypatch, tmp_path):
    """The source's clip expired (7 days) or the source was deleted: the copy fails, the beat's picture is cleared (its speech kept), the beat step searches the
    scene's stored query again and the record says so. The clip that comes back is the new video's own and loads."""
    from engine import plan as plan_mod
    from engine.handlers import beat_handler
    src = _read("qa_v5_cats_source_plan.json")
    gone = src["beats"][0]["media"]["clip_asset"]
    store = _store_of(src, drop=[gone])
    deps, put = _deps({f"generation/v2/{V5}/plan_r1.json": src}, store)
    out = reuse_run.run({"reuse": {"from": V5, "kind": "shape", "aspect": "9:16", "plan_key": f"generation/v2/{V5}/plan_r1.json", "src_date": "2026-12-04"}}, "r1exp", deps)
    p = out["plan"]
    b0 = p["beats"][0]
    assert out["beat_ids"] == [b0["id"]] and "clip_asset" not in b0["media"] and b0["media"]["audio_key"].startswith("generation/v2/r1exp/audio/")
    assert plan_mod.needs_media(p, b0) and not reuse.picture_kept(p, b0)
    assert [e["reason"] for e in out["record"][:2]] == ["reuse_shape", "reuse_pictures_found_again"]
    from common import delivery
    assert delivery.line(out["record"][1], "en") == "One picture of the first video had expired and was found again."
    bucket(store, put)
    searched = []

    def make_clip(plan, beat, vid, cf, dur, began):
        searched.append(beat["scene"]["props"].get("clip_query"))
        key = f"generation/v2/{vid}/assets/clip_{beat['id']}_0badc0de.mp4"
        store.keys.add(key)
        return {"query": plan_mod.clip_signature(beat["scene"]["props"]), "clip_asset": key, "credit": "Video: x / Pixabay"}
    monkeypatch.setattr(beat_handler, "make_clip", make_clip)
    monkeypatch.setattr(beat_handler, "make_audio", lambda plan, b, vid, cf: {k: v for k, v in b["media"].items() if k in reuse.AUDIO_FIELDS})
    monkeypatch.setattr(beat_handler.making_progress, "record_beat", lambda *a, **k: None)
    made = beat_handler.handler({"video_id": "r1exp", "beat_id": b0["id"], "plan_key": out["plan_key"]}, None)
    assert searched == [src["beats"][0]["scene"]["props"]["clip_query"]]   # found again from the scene's own stored search
    _, tl = _timeline("r1exp", out["plan_key"], [made])
    got = _clip_scenes_load(monkeypatch, tmp_path, "r1exp", tl)
    assert len(got) == 2 and all(v is not None for v in got.values())


def test_a_clip_outside_the_videos_own_folder_is_never_rendered_as_an_empty_scene(bucket):
    """The pre-render media check (knob media_invariant_on, on in QA and production) counts a file the render cannot load as missing, so the repair runs before any
    render money is spent: the recorded failed reuse would have been repaired instead of shipped with two empty clip scenes."""
    from engine import media_contract
    from engine.timeline import beat_info_from_plan
    p = _read("qa_r1_shape_reuse_plan.json")
    store = Store(set(reuse.stored_keys(p, f"generation/v2/{V5}/")) | set(reuse.stored_keys(p, "generation/v2/929c1299-5fd7-5493-a9af-943aa422cc25/")))
    infos = beat_info_from_plan(p)
    own = "generation/v2/929c1299-5fd7-5493-a9af-943aa422cc25/assets/"
    assert media_contract.missing_assets(infos, store.head) == []   # existence alone did not see it (the files were there)
    missing = media_contract.missing_assets(infos, store.head, own=own)
    assert missing == [p["beats"][0]["media"]["clip_asset"], p["beats"][3]["media"]["clip_asset"]]
    assert [v["code"] for v in media_contract.check(p, infos, missing)] == ["asset_missing", "asset_missing"]


# ============================================================================= 2. a new language, end to end with the recorded German translation
def test_a_language_reuse_end_to_end_clips_load_captions_follow_the_new_speech_safety_ran_nearest_voice(bucket, monkeypatch, tmp_path):
    from engine.handlers import beat_handler
    run = CALLS["runs"][1]   # the lighthouse plan into German (3 stock clips)
    src = load(run["plan"])
    pfx = _src_prefix(src)
    sid = pfx.split("/")[2]
    store = _store_of(src)
    seen = []
    deps, put = _deps({f"{pfx}plan_r1.json": src}, store, complete=Strict([run]), safety=lambda words: (seen.append(words) or (False, 0.0004)))
    out = reuse_run.run({"reuse": {"from": sid, "kind": "language", "language": "de", "plan_key": f"{pfx}plan_r1.json", "src_date": "2026-12-02", "seconds": 180.4}}, "lnew", deps)
    p = out["plan"]
    assert p["language"] == "de" and out["spend"]["calls"] == 1
    # the safety gate read the translated words
    assert seen and p["title"] in seen[0] and p["beats"][0]["narration"] in seen[0]
    # the nearest voice: Amy (en-GB, woman) -> a German woman's voice
    nv = p["voices"]["narrator"]
    assert voices.language_of(nv) == "de" and voices.CATALOG[nv][2] == voices.CATALOG["Amy"][2] == "female"
    assert p["target_seconds"] == 180 and p["reuse"]["src_duration"] == 180.4
    clip_beats = [b["id"] for b in p["beats"] if b["scene"]["type"] == "clip"]
    assert len(clip_beats) == 3 and all(p["beats"][i]["media"]["clip_asset"].startswith("generation/v2/lnew/assets/") for i, b in enumerate(p["beats"]) if b["id"] in clip_beats)
    # the beat step: new speech with its own measured words; every picture kept, none searched
    bucket(store, put)
    new_words = {}

    def make_audio(plan, b, vid, cf):
        toks = b["narration"].split()
        dur = round(0.4 * len(toks) + 0.3, 3)
        words = [[t, round(0.4 * i, 3), round(0.4 * i + 0.35, 3)] for i, t in enumerate(toks)]
        wk = f"generation/v2/{vid}/audio/{b['id']}.words.json"
        from engine import awsio
        awsio.put_json(wk, {"words": words})   # the measured word times, beside the new speech
        store.keys.add(f"generation/v2/{vid}/audio/{b['id']}.wav")
        new_words[b["id"]] = words
        return {"tts_hash": "h" + b["id"], "audio_key": f"generation/v2/{vid}/audio/{b['id']}.wav", "duration": dur, "voice": voices.beat_voice(plan, b), "words_key": wk}
    monkeypatch.setattr(beat_handler, "make_audio", make_audio)
    for name in ("make_photo", "make_clip", "make_gallery"):
        monkeypatch.setattr(beat_handler, name, lambda *a, **k: pytest.fail("a picture was searched in a language reuse"))
    monkeypatch.setattr(beat_handler.making_progress, "record_beat", lambda *a, **k: None)
    made = [beat_handler.handler({"video_id": "lnew", "beat_id": bid, "plan_key": out["plan_key"]}, None) for bid in out["beat_ids"]]
    assert {m["media"]["voice"] for m in made} == {nv}
    res, tl = _timeline("lnew", out["plan_key"], made)
    # captions are re-timed on the NEW speech: each scene's words are the German words at their measured times (shifted by the scene's lead-in)
    by_id = {s["id"]: s for s in tl["scenes"]}
    for bid, words in new_words.items():
        sc = by_id[bid]
        assert [w[0] for w in sc["words"]] == [w[0] for w in words]
        lead = sc["words"][0][1] - words[0][1]
        assert all(abs((g[1] - lead) - w[1]) < 2e-3 and abs((g[2] - lead) - w[2]) < 2e-3 for g, w in zip(sc["words"], words))   # (times are kept to the millisecond)
    assert tl["language"] == "de"
    # every clip scene loads through the render's own loader
    got = _clip_scenes_load(monkeypatch, tmp_path, "lnew", tl)
    assert len(got) == 3 and all(v is not None for v in got.values())


# ============================================================================= 3. Finnish: one voice (Suvi), no picker, a normal language
@pytest.mark.parametrize("first_voice", ["Amy", "Matthew", "Brian"])
def test_a_finnish_reuse_takes_suvi_the_one_finnish_voice(first_voice):
    src = _read("qa_v5_cats_source_plan.json")
    src["voices"] = {"narrator": first_voice}
    req = reuse.translation_request(src, "fi")
    answer = {"title": "Miksi kissat kehräävät?", "description": "", "beats": [{"n": b["n"], "narration": "Suomeksi: " + b["narration"], "screen": [{"k": s["k"], "t": "FI " + s["t"]} for s in b["screen"]]} for b in req["beats"]]}
    store = _store_of(src)
    deps, _ = _deps({f"generation/v2/{V5}/plan_r1.json": src}, store, complete=lambda system, user, **kw: (json.dumps(answer), {"cost_usd": 0.0}), safety=lambda w: (False, 0.0))
    out = reuse_run.run({"reuse": {"from": V5, "kind": "language", "language": "fi", "plan_key": f"generation/v2/{V5}/plan_r1.json"}}, "fnew", deps)
    p = out["plan"]
    assert p["language"] == "fi" and p["voices"] == {"narrator": "Suvi"}
    assert voices.beat_voice(p, p["beats"][0]) == "Suvi" and "generative" in (p.get("tts") or {}).get("engine", "generative")
    assert all(reuse.picture_kept(p, b) for b in p["beats"])


def test_finnish_is_offered_like_any_language_and_the_api_carries_no_dimmed_flag():
    from tests.test_video_reuse import _offer
    src = _read("qa_v5_cats_source_plan.json")
    item = {"video_id": V5, "user_id": "u1", "status": "COMPLETE", "video_uri": "s3://x", "plan_key": f"generation/v2/{V5}/plan_r1.json", "duration_s": 30.4}
    off = _offer(item, src, {"video_reuse_on": True})
    opts = off["language"]["options"]
    assert "fi" in [o["id"] for o in opts]
    assert all(set(o) == {"id", "label"} for o in opts)   # nothing that could be shown greyed: a language is offered (and works) or it is not in the list
