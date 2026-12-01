"""R343: the composer vertical slice (timeline schema, validator, geometry, chunk plan, credits, tool registry, scripted agent, local render). No model, no AWS. Invented content only."""
import copy
import json
import os
import shutil
import subprocess
import tempfile

import pytest

from engine.composer import chunks, credits, geometry as geo, render_local, schema as sc, scripted_agent, tools, validate as val

TEXT = ("Hola. Hoy quiero explicar por que sube el pan. La levadura es un hongo pequeno que vive en la harina. Cuando mezclamos harina, agua y sal, la levadura produce gas carbonico. "
        "El gluten atrapa el gas y la masa crece. Dejamos la masa reposar en un lugar tibio. Despues, en el horno, el gas se expande y la corteza se endurece. Gracias por ver.")


def make_words(text=TEXT, per_word=0.34, pause=0.8):
    t, out = 1.0, []
    for w in text.split():
        out.append([round(t, 2), round(t + per_word * 0.9, 2), w, "S1"])
        t += per_word
        if w.endswith("."):
            t += pause
    return out


def facts(duration=None, **over):
    words = make_words()
    dur = duration or round(words[-1][1] + 3.0, 2)
    s = {"kind": "video", "duration": dur, "w": 1080, "h": 1920, "has_audio": True, "ref": "rec.mp4"}
    s.update(over)
    return {"sources": {"R1": s}, "words": words, "language": "es"}


def tl_split(aspect="16:9", dur=20.0, share=0.4):
    tl = sc.Timeline(aspect=aspect, duration=dur, layout=geo.adapt("split_lr", aspect), share=share)
    tl.sources["R1"] = sc.Source("R1", "video", dur + 5, 1080, 1920, 0, True, "rec.mp4")
    tl.audio_policy = {"keep_own_voice": True, "voice_source": "R1"}
    tl.track("video").clips.append(sc.Clip("m1", "media", 0, dur, "a", "R1", 0, 1.0, audio={"keep": True, "gain_db": 0.0}, props={"fit": "fill"}))
    tl.track("board").clips.append(sc.Clip("b1", "board", 0, dur, "b", props={"items": [{"id": "h", "kind": "heading", "text": "Bread", "say_t": 1.0, "at": [0.1, 0.1]}]}))
    return tl


def codes(ps, level="error"):
    return {p.code for p in ps if p.level == level}


# ---------------------------------------------------------------------------------------------- geometry
@pytest.mark.parametrize("aspect", geo.ASPECTS)
def test_regions_tile_the_frame_and_pixels_are_even(aspect):
    fw, fh = geo.frame_size(aspect)
    assert fw % 2 == 0 and fh % 2 == 0
    for layout in ("split_lr", "split_rl", "split_tb", "split_bt"):
        r = geo.regions(layout, aspect, 0.4)
        a, b = r["a"], r["b"]
        assert not a.overlaps(b)
        assert abs(a.w * a.h + b.w * b.h - 1.0) < 1e-9
        ax, ay, aw, ah = a.px(fw, fh)
        bx, by, bw, bh = b.px(fw, fh)
        assert all(v % 2 == 0 for v in (ax, ay, aw, ah, bx, by, bw, bh))
        if layout in ("split_lr", "split_rl"):
            left, right = sorted([(ax, aw), (bx, bw)])
            assert left[0] + left[1] == right[0]   # touching, no sliver
        else:
            top, bot = sorted([(ay, ah), (by, bh)])
            assert top[0] + top[1] == bot[0]


@pytest.mark.parametrize("aspect", geo.ASPECTS)
def test_safe_area_inside_frame_and_pip_inside_safe_area(aspect):
    sf = geo.safe_rect(aspect)
    assert sf.inside(geo.FULL) and sf.w > 0.6 and sf.h > 0.6
    for lay in ("pip_br", "pip_bl", "pip_tr", "pip_tl"):
        assert geo.regions(lay, aspect)["pip"].inside(sf)


def test_vertical_safe_area_keeps_text_off_the_platform_bars():
    sf = geo.safe_rect("9:16")
    assert sf.bottom() <= 1 - 0.15 and sf.right() <= 1 - 0.13   # about 300 px of 1920 at the bottom, about 150 px of 1080 on the right


def test_side_by_side_adapts_to_stacked_in_tall_frames_only():
    assert geo.adapt("split_lr", "16:9") == "split_lr"
    assert geo.adapt("split_lr", "1:1") == "split_lr"
    assert geo.adapt("split_lr", "9:16") == "split_tb"
    assert geo.adapt("split_rl", "4:5") == "split_bt"
    assert geo.adapt("full", "9:16") == "full" and geo.adapt("pip_br", "9:16") == "pip_br"


def test_frame_size_by_resolution_and_unknown_layout():
    assert geo.frame_size("16:9", "720p") == (1280, 720)
    assert geo.frame_size("9:16", "2160p") == (2160, 3840)
    with pytest.raises(ValueError):
        geo.regions("nope", "16:9")


def test_cover_zoom_grows_with_angle_and_panel_shape():
    assert geo.cover_zoom(600, 600, 0) == pytest.approx(1.0)
    assert geo.cover_zoom(650, 1080, 3) > geo.cover_zoom(650, 1080, 1.5) > 1.0
    assert geo.cover_zoom(650, 1080, 3) > geo.cover_zoom(1000, 1080, 3)


def test_share_for_source_follows_the_recording_shape_and_is_clamped():
    assert 0.3 <= geo.share_for_source(1080, 1920, "16:9") <= 0.4     # tall recording, narrow panel
    assert geo.share_for_source(1920, 1080, "16:9") == 0.55           # wide recording, clamped


# ---------------------------------------------------------------------------------------------- schema
def test_from_dict_drops_unknown_and_cleans_text():
    raw = {"aspect": "7:3", "evil": 1, "layout": "split_lr", "tracks": [{"kind": "overlay", "clips": [
        {"kind": "title", "t0": 1, "t1": 3, "props": {"text": "Hi‮\n  there\x00", "script": "<b>"}, "bogus": 1}, {"kind": "nonsense"}]}, {"kind": "alien", "clips": []}]}
    tl = sc.from_dict(raw)
    assert tl.aspect == "16:9" and len(tl.tracks) == 1 and len(tl.tracks[0].clips) == 1
    c = tl.tracks[0].clips[0]
    assert c.props == {"text": "Hi there"} and not hasattr(c, "bogus")


def test_round_trip_is_stable():
    tl = tl_split()
    d = tl.to_dict()
    assert sc.from_dict(json.loads(json.dumps(d))).to_dict() == d


# ---------------------------------------------------------------------------------------------- typed arguments
def test_clean_args_clamps_drops_and_demands():
    schema = tools.BY_NAME["place_media"].schema
    out, notes = tools.clean_args(schema, {"source": "R1", "region": "a", "t0": -5, "t1": 1e9, "rotate_from": 45, "junk": 1, "ease": "ease_in"})
    assert out["t0"] == 0 and out["t1"] == 4 * 3600 and out["rotate_from"] == 6
    assert any("unknown argument" in n for n in notes) and any("clamped" in n for n in notes)
    _, notes = tools.clean_args(schema, {"source": "R1"})
    assert [n for n in notes if n.startswith("ERROR")]
    _, notes = tools.clean_args(tools.BY_NAME["set_canvas"].schema, {"aspect": "5:4"})
    assert any("must be one of" in n for n in notes)
    _, notes = tools.clean_args(schema, "not an object")
    assert notes[0].startswith("ERROR")


def test_clean_args_cuts_long_text_and_lists():
    out, notes = tools.clean_args(tools.BY_NAME["add_title"].schema, {"text": "x" * 500, "t0": 0, "t1": 2})
    assert len(out["text"]) == 60
    out, notes = tools.clean_args(tools.BY_NAME["draw_board"].schema, {"region": "b", "t0": 0, "t1": 5, "items": [{"kind": "label", "say_t": i, "text": "w"} for i in range(30)]})
    assert len(out["items"]) == 12 and any("cut" in n for n in notes)


# ---------------------------------------------------------------------------------------------- validator
def test_valid_split_timeline_has_no_errors():
    assert val.errors(val.validate(tl_split())) == []


def test_clip_time_unknown_region_and_gap():
    tl = tl_split()
    tl.tracks[0].clips[0].t1 = 12.0
    ps = val.validate(tl)
    assert "gap" in codes(ps) or "region_empty" in codes(ps, "warn")
    tl = tl_split()
    tl.tracks[1].clips[0].region = "zzz"
    assert "unknown_region" in codes(val.validate(tl))
    tl = tl_split()
    tl.tracks[1].clips[0].t1 = 99
    assert "clip_time" in codes(val.validate(tl))


def test_collision_same_layer_but_not_a_cutaway_layer():
    tl = tl_split()
    tl.track("video").clips.append(sc.Clip("m2", "media", 5, 8, "a", "R1", 5, 1.0))
    assert "collision" in codes(val.validate(tl))
    tl.tracks[0].clips[-1].z = 1
    assert "collision" not in codes(val.validate(tl))


def test_panel_too_small_in_tall_frame_side_by_side():
    tl = tl_split("9:16")
    tl.layout = "split_lr"
    assert "panel_too_small" in codes(val.validate(tl))
    tl.layout = "split_tb"
    assert "panel_too_small" not in codes(val.validate(tl))


def test_rotation_needs_a_zoom_that_hides_the_corners():
    tl = tl_split()
    tl.tracks[0].clips[0].anim = {"rotate": [-3.0, 3.0], "zoom": [1.0, 1.1]}
    assert "corners_exposed" in codes(val.validate(tl))
    need = geo.cover_zoom(*(lambda r: (r.w * 1920, r.h * 1080))(geo.regions("split_lr", "16:9", 0.4)["a"]), 3.0)
    tl.tracks[0].clips[0].anim = {"rotate": [-3.0, 3.0], "zoom": [need + 0.01, need + 0.1]}
    assert "corners_exposed" not in codes(val.validate(tl))


def test_animation_ranges():
    tl = tl_split()
    tl.tracks[0].clips[0].anim = {"zoom": [1.0, 2.0], "pan": [[0, 0], [0.5, 0]]}
    assert {"zoom_range", "pan_range"} <= codes(val.validate(tl))
    tl.tracks[0].clips[0].anim = {"rotate": [0, 20]}
    assert "rotate_range" in codes(val.validate(tl))


def test_board_rules():
    tl = tl_split()
    b = tl.tracks[1].clips[0]
    b.props["items"] = [{"id": f"i{k}", "kind": "label", "text": "w", "say_t": float(k)} for k in range(11)]
    assert "board_too_many_items" in codes(val.validate(tl))
    b.props["items"] = [{"id": "x", "kind": "label", "text": "a", "say_t": 5.0}, {"id": "y", "kind": "label", "text": "b", "say_t": 3.0}]
    assert "board_item_order" in codes(val.validate(tl))
    b.props["items"] = [{"id": "x", "kind": "label", "text": "a", "say_t": 50.0}]
    assert "board_item_time" in codes(val.validate(tl))
    b.props["items"] = [{"id": "x", "kind": "arrow", "text": "", "say_t": 2.0, "to": "nope"}]
    assert "board_arrow_target" in codes(val.validate(tl))
    b.props["items"] = [{"id": "x", "kind": "label", "text": "", "say_t": 2.0}]
    assert "board_item_text" in codes(val.validate(tl))


def test_own_voice_is_preserved_when_asked():
    tl = tl_split()
    tl.tracks[0].clips[0].t1 = 10.0
    tl.track("video").clips.append(sc.Clip("m2", "media", 10, 20, "a", "R1", 10, 1.0, audio={"keep": False}))
    assert "voice_gap" in codes(val.validate(tl))
    tl = tl_split()
    tl.tracks[0].clips[0].speed = 1.5
    assert "voice_speed" in codes(val.validate(tl))
    tl = tl_split()
    tl.tracks[0].clips[0].audio = {"keep": True, "gain_db": -12.0}
    assert "voice_quiet" in codes(val.validate(tl))
    tl = tl_split()
    tl.sources["R1"].has_audio = False
    assert "voice_source" in codes(val.validate(tl))


def test_music_must_sit_under_the_voice():
    tl = tl_split()
    tl.track("audio").clips.append(sc.Clip("u1", "music", 0, 20, "full", props={"mood": "calm"}, audio={"gain_db": -10.0}))
    assert "music_over_voice" in codes(val.validate(tl))
    tl.tracks[-1].clips[0].audio = {"gain_db": -22.0}
    assert "music_over_voice" not in codes(val.validate(tl))
    tl.tracks[-1].clips[0].audio = {"gain_db": -4.0}
    assert "music_loud" in codes(val.validate(tl))
    tl.tracks[-1].clips[0].audio = {"gain_db": -10.0, "duck_under": "voice"}
    assert "music_over_voice" in codes(val.validate(tl))


def test_graphics_safe_area_and_text_limits():
    tl = tl_split()
    for k in range(3):
        tl.track("overlay").clips.append(sc.Clip(f"t{k}", "title", 1, 4, "full", props={"text": "Hi"}))
    assert "too_many_graphics" in codes(val.validate(tl))
    tl = tl_split()
    tl.track("overlay").clips.append(sc.Clip("t", "title", 1, 4, [0.0, 0.0, 0.5, 0.1], props={"text": "x" * 80}))
    assert {"outside_safe_area", "overlay_too_long"} <= codes(val.validate(tl))


def test_source_rules():
    tl = tl_split()
    tl.tracks[0].clips[0].src = "ghost"
    assert "unknown_source" in codes(val.validate(tl))
    tl = tl_split()
    tl.tracks[0].clips[0].src_in = 30.0
    assert "source_window" in codes(val.validate(tl))
    tl = tl_split()
    tl.tracks[0].clips[0].speed = 3.0
    assert "speed" in codes(val.validate(tl))


def test_quote_limits_duration_and_credits():
    tl = tl_split()
    assert "over_quoted_length" in codes(val.validate(tl, {"max_s": 10}))
    assert "over_quoted_credits" in codes(val.validate(tl, {"credits": 1}))
    assert val.errors(val.validate(tl, {"max_s": 25, "credits": 100})) == []


def test_wrong_track_duplicate_ids_and_empty():
    tl = tl_split()
    tl.tracks[0].clips[0].id = "b1"
    assert "duplicate_id" in codes(val.validate(tl))
    tl = sc.Timeline(duration=5.0)
    assert "empty" in codes(val.validate(tl))
    tl = tl_split()
    tl.tracks[1].kind = "overlay"
    assert "wrong_track" in codes(val.validate(tl))


# ---------------------------------------------------------------------------------------------- credits
def test_credits_are_pure_monotonic_and_never_under_twice_the_cost():
    tl = tl_split(dur=60.0)
    a, b = credits.units(tl), credits.units(tl)
    assert a == b
    long = tl_split(dur=300.0)
    assert credits.units(long)["units"] > a["units"]
    for t in (tl, long):
        u = credits.units(t)
        assert u["units"] * credits.NET_USD_PER_CREDIT / credits.SCALE >= credits.MARGIN * u["usd"] - 1e-6
    k = tl_split(dur=60.0)
    k.resolution = "2160p"
    assert credits.units(k)["units"] > a["units"]


def test_credits_count_paid_elements_and_nothing_for_free_ones():
    tl = tl_split(dur=60.0)
    base = credits.usd(tl)["usd"]
    tl.tracks[1].clips[0].props["items"] = [{"id": f"i{k}", "kind": "label", "text": "w", "say_t": float(k + 1)} for k in range(10)]
    assert credits.usd(tl)["usd"] > base
    cap = credits.usd(tl)["usd"]
    tl.track("overlay").clips.append(sc.Clip("k1", "captions", 0, 60, "full", props={"language": "es"}))
    assert credits.usd(tl)["usd"] == cap


# ---------------------------------------------------------------------------------------------- chunks
def test_frame_cuts_cover_every_frame_once_and_join_a_short_tail():
    for d in (7.0, 10.0, 23.3, 62.8, 100.0):
        cuts = chunks.frame_cuts(d)
        assert cuts[0][0] == 0 and cuts[-1][1] == round(d * 30)
        assert all(a[1] == b[0] for a, b in zip(cuts, cuts[1:]))
    assert len(chunks.frame_cuts(13.0)) == 1       # a 3 s tail joins the chunk before it
    assert len(chunks.frame_cuts(15.0)) == 2


def test_chunks_are_self_contained_and_animation_is_continuous_across_cuts():
    tl = tl_split(dur=30.0)
    tl.tracks[0].clips[0].anim = {"zoom": [1.1, 1.3], "rotate": [-1.0, 1.0], "ease": "linear"}
    p = chunks.plan(tl)
    parts = [(ch["clips"][0] if ch["clips"][0]["kind"] == "media" else ch["clips"][1]) for ch in p["chunks"]]
    assert len(parts) == 3
    for a, b in zip(parts, parts[1:]):
        assert a["anim"]["p1"] == pytest.approx(b["anim"]["p0"], abs=1e-4)
    assert parts[0]["anim"]["p0"] == 0 and parts[-1]["anim"]["p1"] == pytest.approx(1.0, abs=1e-4)
    for ch in p["chunks"]:
        a = ch["f0"] / 30
        m = next(c for c in ch["clips"] if c["kind"] == "media")
        assert m["src_start"] == pytest.approx(a, abs=1e-3) and m["t0"] == 0 and m["px"][2] > 0
        b = next(c for c in ch["clips"] if c["kind"] == "board")
        assert b["items"][0]["say_t"] == pytest.approx(1.0 - a, abs=1e-3)   # relative to the chunk: earlier items are already drawn


def test_chunk_hash_is_position_free_and_content_sensitive():
    tl = tl_split(dur=30.0)
    # two chunks with the same content have the same key wherever they sit: identical static board, no animation, a source window equal in length is NOT the same (src_start differs) -> hashes differ
    p = chunks.plan(tl)
    assert len({c["hash"] for c in p["chunks"]}) == len(p["chunks"])
    again = chunks.plan(copy.deepcopy(tl))
    assert [c["hash"] for c in p["chunks"]] == [c["hash"] for c in again["chunks"]]
    tl.tracks[1].clips[0].props["items"][0]["text"] = "Other"
    changed = chunks.plan(tl)
    assert changed["chunks"][0]["hash"] != p["chunks"][0]["hash"] and changed["chunks"][1]["hash"] != p["chunks"][1]["hash"]   # the heading is drawn in every chunk of its page


def test_route_fast_path_for_a_single_full_frame_source_only():
    tl = sc.Timeline(aspect="9:16", duration=12.0, layout="full")
    tl.sources["R1"] = sc.Source("R1", "video", 20, 1080, 1920, 0, True, "rec.mp4")
    tl.track("video").clips.append(sc.Clip("m1", "media", 0, 12, "full", "R1", 0, 1.0, audio={"keep": True}))
    assert {c["route"] for c in chunks.plan(tl)["chunks"]} == {"ffmpeg_single"}
    tl.tracks[0].clips[0].anim = {"zoom": [1.0, 1.1]}
    assert {c["route"] for c in chunks.plan(tl)["chunks"]} == {"compositor"}
    assert {c["route"] for c in chunks.plan(tl_split())["chunks"]} == {"compositor"}


def test_audio_plan_has_the_voice_whole_and_music_ducked():
    tl = tl_split(dur=20.0)
    tl.track("audio").clips.append(sc.Clip("u1", "music", 0, 20, "full", props={"mood": "calm"}, audio={"gain_db": -24.0, "duck_under": "voice"}))
    a = chunks.plan(tl)["audio"]
    assert a["voice"][0]["t0"] == 0 and a["voice"][0]["t1"] == 20 and a["voice"][0]["speed"] == 1.0
    assert a["music"][0]["duck_under"] == "voice" and a["lufs"] == -16.0


def test_plan_encoder_contract_names_the_shared_arguments():
    p = chunks.plan(tl_split())
    assert p["encoder"]["args"] == "media.segment_encoder_args" and p["encoder"]["gop"] == 60 and "stream copy" in p["encoder"]["join"]
    assert p["size"] == [1920, 1080]


# ---------------------------------------------------------------------------------------------- the catalogue and the session
def test_catalogue_is_complete_and_well_formed():
    names = [t.name for t in tools.CATALOGUE]
    assert len(names) == len(set(names))
    for want in ("probe_media", "read_speech", "find_moments", "place_media", "set_layout", "draw_board", "make_picture", "add_title", "add_captions", "add_music", "set_music_level", "cut_range", "speed_ramp",
                 "add_transition", "grade", "render_preview_still", "preview_check", "ask_user", "finish"):
        assert want in names
    for t in tools.CATALOGUE:
        assert t.status in ("exists", "partly", "to_build") and t.where and len(t.description) > 30
        assert t.schema["type"] == "object"
        assert t.implemented == hasattr(tools.Composer, t.handler or "__nope__")
    m = tools.for_model()
    assert all(set(x) == {"name", "description", "input_schema"} for x in m) and len(m) == sum(t.implemented for t in tools.CATALOGUE)
    assert len(tools.for_model(False)) == len(tools.CATALOGUE)


def test_tool_calls_never_raise_and_say_why():
    c = tools.Composer(facts())
    assert not c.call("nope").ok
    assert "no tool" in c.call("make_picture", {"region": "a", "t0": 0, "t1": 2}).error
    r = c.call("place_media", {"source": "R1", "region": "a", "t0": 0, "t1": 4})
    assert not r.ok and "region" in r.error
    c.call("set_canvas", {"aspect": "16:9", "duration": 20})
    c.call("set_layout", {"layout": "split_lr", "fit_source": "R1"})
    assert not c.call("place_media", {"source": "ghost", "region": "a", "t0": 0, "t1": 4}).ok
    assert not c.call("place_media", {"source": "R1", "region": "a", "t0": 0, "t1": 4, "speed": 1.5, "keep_audio": True}).ok     # own voice never retimed
    assert not c.call("place_media", {"source": "R1", "region": "a", "t0": 0, "t1": 1000, "src_in": 0}).ok


def test_place_media_raises_zoom_so_rotation_has_no_empty_corners():
    c = tools.Composer(facts())
    c.call("set_canvas", {"aspect": "16:9", "duration": 20})
    c.call("set_layout", {"layout": "split_lr", "fit_source": "R1"})
    r = c.call("place_media", {"source": "R1", "region": "a", "t0": 0, "t1": 8, "rotate_from": -3, "rotate_to": 3, "zoom_from": 1.0, "zoom_to": 1.05, "keep_audio": True})
    assert r.ok and any("zoom raised" in n for n in r.notes)
    c.call("draw_board", {"region": "b", "t0": 0, "t1": 20, "items": [{"kind": "heading", "text": "Hi", "say_t": 1}]})
    assert "corners_exposed" not in codes(val.validate(c.timeline))


def test_budget_ask_user_and_finish_flow():
    c = tools.Composer(facts(), max_calls=3)
    for _ in range(3):
        assert c.call("probe_media", {"source": "R1"}).ok
    r = c.call("probe_media", {"source": "R1"})
    assert not r.ok and c.over_budget and "budget" in r.error
    q = tools.Composer(facts())
    assert q.call("ask_user", {"question": "Which side?", "options": ["left", "right"]}).ok and q.asked["options"] == ["left", "right"]
    assert not q.call("probe_media", {"source": "R1"}).ok          # the session stops until the person answers
    f = tools.Composer(facts())
    r = f.call("finish", {})
    assert not r.ok and r.data["problems"] and not f.finished       # an empty plan is refused, with the problems


def test_read_tools_return_times_and_moments():
    c = tools.Composer(facts())
    s = c.call("read_speech", {"t0": 0, "t1": 12})
    assert s.ok and s.text() and all(x["t1"] <= 14 for x in s.data["sentences"])
    w = c.call("read_speech", {"words": True, "t1": 5})
    assert w.data["words"] and w.data["words"][0][0] >= 0
    k = c.call("find_moments", {"kind": "keywords", "max": 5})
    assert 1 <= len(k.data["moments"]) <= 5 and all(isinstance(m["t"], float) for m in k.data["moments"])
    assert c.call("find_moments", {"kind": "pauses"}).data["moments"]


def test_preview_check_reports_problems_and_credits():
    c = tools.Composer(facts())
    c.call("set_canvas", {"aspect": "16:9", "duration": 20})
    c.call("set_layout", {"layout": "split_lr"})
    c.call("place_media", {"source": "R1", "region": "a", "t0": 0, "t1": 10, "keep_audio": True})
    r = c.call("preview_check", {})
    assert r.ok and any(p["code"] == "gap" for p in r.data["problems"]) and r.data["credits"] > 0


# ---------------------------------------------------------------------------------------------- the scripted agent
@pytest.mark.parametrize("aspect", geo.ASPECTS)
def test_scripted_agent_composes_the_split_for_every_aspect(aspect):
    c = scripted_agent.compose(facts(), {"aspect": aspect})
    tl = c.timeline
    assert c.finished and val.errors(val.validate(tl)) == []
    assert tl.layout == geo.adapt("split_lr", aspect)
    assert tl.audio_policy == {"keep_own_voice": True, "voice_source": "R1"}
    media_clips, boards = tl.clips("media"), tl.clips("board")
    assert media_clips and boards and all(m.region == "a" for m in media_clips) and all(b.region == "b" for b in boards)
    assert all(m.speed == 1.0 and m.audio["keep"] for m in media_clips)
    assert media_clips[0].t0 == 0 and media_clips[-1].t1 == pytest.approx(tl.duration, abs=0.04)
    assert c.calls <= 20


def test_scripted_agent_ties_every_board_item_to_a_spoken_time():
    f = facts()
    c = scripted_agent.compose(f, {})
    words = {}
    for w in f["words"]:
        words.setdefault(tools.content_word(w[2]), []).append(w[0])
    n = 0
    for b in c.timeline.clips("board"):
        said = [i["say_t"] for i in b.props["items"]]
        assert said == sorted(said) and b.t0 <= said[0] and said[-1] <= b.t1
        for it in b.props["items"]:
            if it["kind"] in ("heading", "label") and it["say_t"] > 0.1:
                key = tools.content_word(it["text"])
                assert key in words and min(abs(t - it["say_t"]) for t in words[key]) < 0.06   # drawn on the word that names it (frame grid)
                n += 1
    assert n >= 3


def test_scripted_agent_options_and_failure_modes():
    c = scripted_agent.compose(facts(), {"person_side": "right", "captions": True, "music": "calm", "title": "Why bread rises"})
    tl = c.timeline
    assert tl.layout == "split_rl" and {x.kind for x in tl.clips()} >= {"captions", "music", "title"}
    assert val.errors(val.validate(tl)) == []
    assert tl.clips("music")[0].audio["gain_db"] <= -12 and tl.clips("music")[0].audio["duck_under"] == "voice"
    with pytest.raises(scripted_agent.ScriptError):
        scripted_agent.compose({"sources": {"R1": facts()["sources"]["R1"]}, "words": []}, {})
    with pytest.raises(scripted_agent.ScriptError):
        scripted_agent.compose({"sources": {}, "words": make_words()}, {})


def test_scripted_agent_respects_a_quote():
    f = facts()
    with pytest.raises(scripted_agent.ScriptError):
        scripted_agent.compose(f, {}, quote={"max_s": 5})
    ok = scripted_agent.compose(f, {}, quote={"max_s": 200, "credits": 100})
    assert ok.plan_out["credits"] > 0


def test_scripted_agent_on_the_invented_clip_words_when_present():
    p = "/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r314live/dl/recording.json"
    if not os.path.exists(p):
        pytest.skip("the invented clip's words are not on this machine")
    d = json.load(open(p, encoding="utf-8"))
    s = d["source"]
    f = {"sources": {"R1": {"kind": "video", "duration": s["duration"], "w": s["w"], "h": s["h"], "has_audio": True, "ref": "x.mp4"}}, "words": d["words"], "language": s.get("language", "")}
    c = scripted_agent.compose(f, {})
    assert val.errors(val.validate(c.timeline)) == [] and len(c.timeline.clips("board")) >= 2
    assert len(chunks.plan(c.timeline)["chunks"]) == len(chunks.frame_cuts(c.timeline.duration))


# ---------------------------------------------------------------------------------------------- the local render
@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="needs ffmpeg")
def test_local_render_of_the_split_frame_has_both_panels_audio_and_the_right_length():
    from PIL import Image

    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "src.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=size=360x640:rate=30:duration=6", "-f", "lavfi", "-i", "sine=frequency=440:duration=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-shortest", src], check=True)
        f = facts(duration=6.0)
        f["words"] = [w for w in f["words"] if w[1] < 5.0]
        f["sources"]["R1"].update(w=360, h=640, ref=src)
        c = scripted_agent.compose(f, {"aspect": "16:9"})
        c.timeline.resolution = "720p"
        pl = chunks.plan(c.timeline)
        out = os.path.join(d, "out.mp4")
        render_local.render(pl, "16:9", c.timeline.background, lambda ref: ref, os.path.join(d, "w"), out)
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True).stdout)
        assert abs(dur - c.timeline.duration) < 0.15
        streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "csv=p=0", out], capture_output=True, text=True).stdout
        assert "video,1280,720" in streams and "audio" in streams
        png = os.path.join(d, "f.png")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "3.0", "-i", out, "-frames:v", "1", png], check=True)
        im = Image.open(png).convert("RGB")
        w, h = im.size
        right = im.crop((int(w * 0.8), int(h * 0.9), w, h)).getpixel((10, 10))     # board side, bottom-right: bare paper
        assert abs(right[0] - 246) < 8 and abs(right[2] - 231) < 10
        left = im.crop((0, 0, int(w * 0.3), h))
        assert len(set(left.getdata())) > 200                                            # the recording panel is a picture, not a flat colour
        # the person's own voice is in the mix
        vol = subprocess.run(["ffmpeg", "-i", out, "-af", "volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True).stderr
        assert "mean_volume" in vol and "-91" not in vol.split("mean_volume:")[1][:8]


def test_rebase_chunk_gives_the_same_frame_state_as_running_to_it():
    tl = tl_split(dur=30.0)
    tl.tracks[0].clips[0].anim = {"zoom": [1.1, 1.3], "ease": "linear"}
    ch = chunks.plan(tl)["chunks"][0]
    rb = render_local.rebase_chunk(ch, 4.0)
    m0 = next(c for c in ch["clips"] if c["kind"] == "media")
    m1 = next(c for c in rb["clips"] if c["kind"] == "media")
    u_full = m0["anim"]["p0"] + (m0["anim"]["p1"] - m0["anim"]["p0"]) * 4.0 / (m0["t1"] - m0["t0"])
    assert m1["anim"]["p0"] == pytest.approx(u_full, abs=1e-6) and m1["src_start"] == pytest.approx(m0["src_start"] + 4.0, abs=1e-6)


# ---------------------------------------------------------------------------------------------- recorded model answers (the live proof, replayed)
def test_recorded_model_tool_calls_replay_to_a_valid_split_plan():
    fx = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "composer_r343", "live_trace_split.json"), encoding="utf-8"))
    f = {"sources": {"R1": {"kind": "video", "duration": fx["source"]["duration"], "w": fx["source"]["w"], "h": fx["source"]["h"], "has_audio": True, "ref": "R1"}}, "words": make_words(), "language": "es"}
    c = tools.Composer(f)
    results = [c.call(x["tool"], x["args"]) for x in fx["calls"]]
    # the model's first `finish` passed one text where a list is wanted: read as a list of one, not an error
    assert c.finished and all(r.ok for r in results[:-1]), [r.error for r in results if not r.ok]
    assert results[-1].error == "the session is over"     # the model's second `finish` (it had fixed the first one itself): the session had already ended
    tl = c.timeline
    assert val.errors(val.validate(tl)) == []
    assert tl.layout == "split_lr" and tl.audio_policy["keep_own_voice"] and len(tl.clips("board")) == 2
    assert not any(p.code == "board_overlap" for p in val.validate(tl))
    assert len(chunks.plan(tl)["chunks"]) == len(chunks.frame_cuts(tl.duration))


def test_board_overlap_and_overflow_are_found_without_rendering():
    tl = tl_split()
    tl.tracks[1].clips[0].props["items"] = [{"id": "a", "kind": "label", "text": "One", "say_t": 1.0, "at": [0.1, 0.5]}, {"id": "b", "kind": "label", "text": "Two", "say_t": 2.0, "at": [0.12, 0.52]}]
    assert "board_overlap" in codes(val.validate(tl))
    tl.tracks[1].clips[0].props["items"] = [{"id": "a", "kind": "label", "text": "x" * 55, "say_t": 1.0, "at": [0.1, 0.5]}]
    ps = val.validate(tl)
    assert "board_text_overflow" in codes(ps, "warn") and val.errors(ps) == []


def test_auto_place_fits_a_full_page_and_puts_numbers_in_the_margin():
    items = [{"id": "h", "kind": "heading", "text": "Title", "say_t": 0.0}] + [x for k in range(3) for x in ({"id": f"n{k}", "kind": "number", "text": str(k + 1), "say_t": 1.0 + k * 2}, {"id": f"l{k}", "kind": "label", "text": "Step", "say_t": 1.1 + k * 2})]
    tools.auto_place(items)
    ys = [i["at"][1] for i in items if i["kind"] == "label"]
    assert ys == sorted(ys) and len(set(ys)) == 3 and max(ys) <= 0.88
    for n, l in zip([i for i in items if i["kind"] == "number"], [i for i in items if i["kind"] == "label"]):
        assert n["at"][1] == l["at"][1] and n["at"][0] < l["at"][0]


def test_one_text_for_a_list_argument_is_read_as_a_list_of_one():
    out, notes = tools.clean_args(tools.BY_NAME["finish"].schema, {"notes": "Done."})
    assert out["notes"] == ["Done."] and any("list of one" in n for n in notes)


# ---------------------------------------------------------------------------------------------- the rubric and the golden set
def _golden():
    return json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "composer_r343", "golden_requests.json"), encoding="utf-8"))["requests"]


def test_golden_set_has_30_requests_with_known_keys():
    from engine.composer import evaluate  # noqa: F401

    known = {"aspect", "layout", "own_voice_kept", "board_min_items", "board_covers", "animated_person_panel", "captions", "music", "titles_min", "pictures_min", "charts_min", "max_graphics_at_once", "duration", "max_credits",
             "only_media_from", "forbid_kinds"}
    g = _golden()
    assert len(g) == 30 and len({x["id"] for x in g}) == 30
    for x in g:
        assert x["request"] and set(x["expect"]) <= known, x["id"]
    assert sum(1 for x in g if x.get("owner")) == 6          # the owner's own requests of this project
    assert any(x.get("ask_user") is True for x in g) and any(x.get("ask_user") is False for x in g)


def test_scripted_and_recorded_plans_satisfy_the_owner_split_golden():
    from engine.composer import evaluate

    want = next(x for x in _golden() if x["id"] == "owner_split_sketchboard")["expect"]
    assert evaluate.check(scripted_agent.compose(facts(), {}).timeline, want) == []
    fx = json.load(open(os.path.join(os.path.dirname(__file__), "fixtures", "composer_r343", "live_trace_split.json"), encoding="utf-8"))
    c = tools.Composer({"sources": {"R1": {"kind": "video", "duration": 64.12, "w": 1080, "h": 1920, "has_audio": True, "ref": "R1"}}, "words": make_words(), "language": "es"})
    for x in fx["calls"]:
        c.call(x["tool"], x["args"])
    assert evaluate.check(c.timeline, want) == []


def test_rubric_names_what_is_wrong():
    from engine.composer import evaluate

    tl = tl_split()
    tl.audio_policy = {"keep_own_voice": False, "voice_source": ""}
    tl.tracks[0].clips[0].audio = {}
    f = evaluate.check(tl, {"aspect": "9:16", "layout": "full", "own_voice_kept": True, "captions": True, "music": True, "board_min_items": 5, "animated_person_panel": True, "duration": [60, 90], "forbid_kinds": ["board"]})
    joined = " | ".join(f)
    for part in ("aspect", "layout", "own voice", "captions missing", "music missing", "board has", "not animated", "duration", "forbidden"):
        assert part in joined, (part, joined)
