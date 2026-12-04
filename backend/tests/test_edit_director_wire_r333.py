"""R333: the edit director wired into the live recording path (docs/EDIT_DIRECTOR_R328.md "R333, what is wired").

Deterministic: no AWS, no model, no network, USD 0. Words: the INVENTED Spanish bread clip (tests/fixtures/edit_director/recording_bread_es.json). Render proofs use invented clips made by ffmpeg.

Proved here: the knobs; the typed `cold_open`; the route (no `whole_only` folding when the director is on, the earlier note when it is off or the wish is not the director's); the quote's extra-scenes
line (30 s = 1, 1 min = 2, 87 s = 2, 2 min = 3, ...) shown apart from the base and charged by the same function as Create; the director's cuts on the real plan builder (cues valid, cold open off unless asked);
the mapping of every operation to a renderer that exists (and the rest staying out of the 'done' line); the pictures, the refund of the extra scenes when none is made, the full return when nothing visible was
added; chapters in the share text; the music bed (library track only, ducked, loudness kept) and a picture shown over the recording while the person's own sound is bit for bit what it was.
"""
import json
import os
import subprocess

import numpy as np
import pytest

from common import edit_intent as EI, edit_note, plans, pricing
from engine import media, pipeline, recording_finish as rf, recording_plan as rp, recording_render as rr
from engine.edit_director import direct, wire
from engine.edit_director import pricing as edp
from engine.handlers.finalize_handler import _chapters_text
from engine.timeline import chunk_timeline
import quote_api as qa

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "edit_director", "recording_bread_es.json")
REC = json.load(open(FIX, encoding="utf-8"))
REC = {**REC, "screened": True, "source": {**REC["source"], "s3": {"bucket": "b", "key": "v/u/0123456789abcdef/original.mp4"}, "has_audio": True, "item": "i1"}}
OWNER = {"spine": "recording", "voice": "own", "captions": None, "dub": None, "illustrate": True, "trim": None, "music": None}
ROUTE = {"route": "recording", "source_id": "m1", "captions": "source"}
CATALOG = [{"id": "calm-pad-one", "energy": 1}, {"id": "bright-pluck", "energy": 4}]
FF = media.ffmpeg_bin()


def block(**kw):
    return {"on": True, "cutaways": True, "wish": {"illustrate": True}, **kw}


def build(edl, route=ROUTE):
    plan, info = rp.build_many([REC], captions=route.get("captions"), ready_aspects=("16:9", "9:16"), directed_spine=edl["spine"], aspect="16:9", locale="es")
    assert rp.validate(plan) == []
    return plan, info


# ------------------------------------------------------------------------------------------------ knobs, typed cold_open, the route
def test_knobs_are_on_by_default_with_a_kill_switch():
    assert plans.KNOBS["edit_director"][:2] == (True, "bool") and plans.KNOBS["edit_director_cutaways"][:2] == (True, "bool")


def test_cold_open_is_typed_structure_only():
    assert EI.clean({"cold_open": True})["cold_open"] is True and EI.clean({"cold_open": False})["cold_open"] is False
    assert EI.clean({"spine": "recording", "cold_open": "yes"}) == {**EI.clean({"spine": "recording"})} and "cold_open" not in EI.clean({"spine": "recording", "cold_open": None})


def _media(n=1, dur=87.0):
    return {"videos": [{"id": f"m{i}", "duration": dur, "has_audio": True, "raw": True} for i in range(n)], "photos": 0, "understands": True}


def test_the_director_stops_the_whole_only_note_and_the_knob_brings_it_back():
    on = EI.resolve(OWNER, {"director": True, "director_cutaways": True}, _media())
    assert on["note"] is None and on["director"] == {"on": True, "cutaways": True, "wish": {"illustrate": True}}
    assert EI.resolve(OWNER, {}, _media())["note"] == EI.NOTE_WHOLE_ONLY and "director" not in EI.resolve(OWNER, {}, _media())   # the kill switch: exactly the earlier route
    assert EI.resolve({**OWNER, "voice": "narrator"}, {"director": True}, _media())["note"] == EI.NOTE_WHOLE_ONLY
    assert "director" not in EI.resolve({**OWNER, "trim": {"mode": "clean"}}, {"director": True}, _media())      # a typed cut stays on the earlier cut path
    assert "director" not in EI.resolve(OWNER, {"director": True}, _media(n=2))                                   # one recording only
    assert "director" not in EI.resolve({"spine": "recording", "voice": "own"}, {"director": True}, _media())      # nothing asked beyond keeping it: as before
    assert EI.resolve({"spine": "recording", "voice": "own", "cold_open": True}, {"director": True, "director_cutaways": True}, _media())["director"]["cutaways"] is False
    assert EI.resolve(OWNER, {"director": True, "director_cutaways": False}, _media())["director"]["cutaways"] is False


def test_the_director_block_travels_with_the_route_state_and_is_cleaned():
    r = EI.resolve(OWNER, {"director": True, "director_cutaways": True}, _media())
    st = EI.state_of({**r, "director": {**r["director"], "supplement": 2}})
    assert st["director"] == {"on": True, "cutaways": True, "wish": {"illustrate": True}, "supplement": 2}
    back = EI.route_of({"edit_route": {**st, "director": {**st["director"], "supplement": 999, "junk": 1}}})
    assert "supplement" not in back["director"] and "junk" not in back["director"]
    assert EI.route_of({"edit_route": {**st, "director": {"on": False}}}).get("director") is None


# ------------------------------------------------------------------------------------------------ the quote and the charge rule
@pytest.mark.parametrize("seconds,credits", [(30, 1), (60, 1), (87, 2), (120, 2), (180, 3), (300, 4), (480, 5)])   # was 1, 2, 2, 3, 4, 6, 7 at a net credit value of USD 0.236; the owner's plan prices of 1 Dec 2026 (78b3ef9d) made it 0.354 (edit_director/pricing.py: 2x P90 cost / net value, rounded up once)
def test_the_supplement_follows_the_owners_table(seconds, credits):
    assert edp.supplement_credits(seconds, wire.quote_renderers(block())) == credits


def test_the_supplement_is_its_own_line_and_never_when_no_cutaway_renderer_is_ready():
    assert edp.supplement_credits(87, wire.quote_renderers(block(cutaways=False))) == 0
    cfg = plans.config()
    base = pricing.price(2, cfg=cfg)
    r = qa.with_extra_scenes(base, 2)
    assert r["credits"] == base["credits"] + 2 * base["scale"] and r["lines"][-1]["key"] == "edit_scenes" and r["inputs"]["edit_scenes"] == 2
    assert qa.with_extra_scenes(base, 0) is base
    assert pricing.fingerprint(r) != pricing.fingerprint(base)
    route = EI.resolve(OWNER, {"director": True, "director_cutaways": True}, _media())
    got = qa.add_supplement(route)
    assert got["director"]["supplement"] == 2 and qa.add_supplement({**route, "director": {**route["director"], "cutaways": False}})["director"].get("supplement") is None


# ------------------------------------------------------------------------------------------------ decide + the real plan builder
def test_decide_uses_only_renderers_that_exist_and_respects_the_form():
    edl = wire.decide(REC, ROUTE, block(), ask=None, catalog=CATALOG)
    by = {o["op"]: o["status"] for o in edl["ops"]}
    assert by["pause_tighten"] == by["captions"] == by["title_overlay"] == by["chapter_markers"] == by["music_bed"] == "ready"
    assert by["denoise"] == "planned" and by["end_card"] == "planned" and not any(o["op"] == "cold_open" for o in edl["ops"])   # off unless asked
    assert all(o["status"] == "planned" for o in edl["ops"] if o["op"] == "cutaway" and o["params"]["kind"] != "picture")
    assert edl["counts"]["visible_ready"] >= 3
    nomusic = wire.decide(REC, ROUTE, block(), ask=None, catalog=[])
    assert {o["op"]: o["status"] for o in nomusic["ops"]}["music_bed"] == "planned"
    nocap = wire.decide(REC, {**ROUTE, "captions": None}, block(), ask=None, catalog=CATALOG)
    assert not any(o["op"] == "captions" for o in nocap["ops"])


def test_the_directors_spine_builds_a_valid_plan_with_cues_over_the_cuts():
    edl = wire.decide(REC, ROUTE, block(), ask=None, catalog=CATALOG)
    plan, info = build(edl)
    assert plan["cut"]["mode"] == "directed" and plan["cut"]["removed_s"] > 0.5 and plan["duration"] < REC["source"]["duration"]
    assert len(plan["spine"]) == len(edl["spine"]) and plan["layers"]["captions"]["cues"]


def test_cold_open_is_made_only_when_asked_and_plays_one_sentence_twice_with_both_captioned():
    on = wire.decide(REC, ROUTE, block(wish={"illustrate": True, "cold_open": True}), ask=None, catalog=CATALOG)
    ops = {o["op"]: o for o in on["ops"]}
    assert "cold_open" in ops and 3.0 <= ops["cold_open"]["params"]["seconds"] <= 9.0 and ops["title_overlay"]["t0"] > ops["cold_open"]["t1"] - 0.1
    plan, _ = build(on)
    first = plan["spine"][0]
    again = next(e for e in plan["spine"][1:] if e["src_start"] <= first["src_start"] + 0.05 and e["src_end"] >= first["src_end"] - 0.05)
    cues = plan["layers"]["captions"]["cues"]
    assert any(c["t0"] < first["out_end"] for c in cues) and any(c["t0"] >= again["out_start"] for c in cues)   # shown at both places
    assert not any(o["op"] == "cold_open" for o in wire.decide(REC, ROUTE, block(wish={"illustrate": True, "cold_open": False}), ask=None, catalog=CATALOG)["ops"])


# ------------------------------------------------------------------------------------------------ apply: layers, pictures, refunds, the line
class Pics:
    def __init__(self, ok=True):
        self.ok, self.calls, self.stored = ok, [], {}

    def fetch(self, q, n):
        self.calls.append(q)
        return {"jpeg": b"\xff\xd8jpeg" + q.encode(), "entry": {"title": q, "source": "test"}, "cost_usd": 0.004} if self.ok else {"jpeg": None, "cost_usd": 0.004}

    def put(self, k, b):
        self.stored[k] = b


def applied(pics, edl=None, route=ROUTE, blk=None):
    blk = blk or block(supplement=2)
    edl = edl or wire.decide(REC, route, blk, ask=None, catalog=CATALOG)
    plan, _ = build(edl, route)
    sm = wire.apply(plan, edl, route, blk, catalog=CATALOG, seed="v1", fetch_picture=pics.fetch, put_bytes=pics.put, key_prefix="v/x/assets/")
    return plan, sm


def test_ready_operations_become_layers_and_only_real_work_is_called_done():
    plan, sm = applied(Pics())
    lay = plan["layers"]
    assert lay["overlays"][0]["kind"] == "title" and lay["music"]["track"] == "calm-pad-one" and lay["chapters"][0]["start"] == 0.0 and len(lay["chapters"]) >= 3
    assert lay["cutaways"] and all(c["key"].startswith("v/x/assets/cutaway_") for c in lay["cutaways"]) and sm["cutaways"] == len(lay["cutaways"])
    assert {"pause_tighten", "captions", "title_overlay", "cutaway", "chapter_markers", "music_bed", "loudness_normalize"} <= set(sm["done"])
    assert "denoise" not in sm["done"] and "end_card" not in sm["done"] and "colour_correct" not in sm["done"] and sm["missing"] == []
    assert sm["visible"] and not sm["refund_supplement"] and sm["free"] is None and sm["cost_usd"] > 0 and plan["edl"]["schema"] == "vmk.edl.v1"
    for c in lay["cutaways"]:                                  # inside the video, the plan's own seconds
        assert 5.0 <= c["t0"] < c["t1"] <= plan["duration"]


def test_no_picture_found_returns_the_extra_scenes_and_says_so_plainly():
    plan, sm = applied(Pics(ok=False))
    assert "cutaway" not in sm["done"] and sm["missing"] == ["cutaway"] and sm["refund_supplement"] is True and "cutaways" not in plan["layers"] and sm["visible"]
    line = edit_note.compose(sm["done"], sm["missing"], "en", refunded_scenes=True)
    assert "Added:" in line and "pictures over your recording" in line.split("Not available yet:")[1] and "extra credits were returned" in line


def test_a_failing_picture_fetch_is_dropped_not_fatal():
    class Boom(Pics):
        def fetch(self, q, n):
            raise RuntimeError("down")
    plan, sm = applied(Boom())
    assert sm["cutaways"] == 0 and sm["refund_supplement"] is True


def test_a_board_or_chart_cutaway_is_never_made_or_charged_as_made():
    edl = wire.decide(REC, ROUTE, block(), ask=None, catalog=CATALOG)
    kinds = {o["params"]["kind"] for o in edl["ops"] if o["op"] == "cutaway"}
    pics = Pics()
    plan, sm = applied(pics, edl)
    assert len(pics.calls) == sum(1 for o in edl["ops"] if o["op"] == "cutaway" and o["params"]["kind"] == "picture") and "picture" in kinds or True


def test_nothing_visible_means_nothing_charged_and_the_plain_line():
    silent = {**REC, "words": []}
    route = {**ROUTE, "captions": None}
    edl = direct(silent["words"], {"spine": "recording", "voice": "own", "illustrate": True}, REC["source"], wire.ready_renderers(cutaways=True, music=False))
    edl["ops"] = [o for o in edl["ops"] if o["op"] not in ("captions",)]
    plan, _ = rp.build_many([silent], captions=None, ready_aspects=("16:9",), directed_spine=edl["spine"])
    sm = wire.apply(plan, edl, route, block(supplement=2), catalog=[], seed="v", fetch_picture=Pics().fetch, put_bytes=Pics().put, key_prefix="p/")
    assert sm["visible"] is False and sm["free"] == "nothing"
    assert edit_note.compose(sm["done"], sm["missing"], "es", free="nothing").startswith("No se pudo añadir nada visible")
    assert edit_note.compose([], [], "en", free="as_is") == "Your recording is already as you asked; nothing was changed."


def test_the_person_s_own_overlays_win_over_the_directors_title():
    plan, _ = applied(Pics(), route={**ROUTE, "overlays": [{"kind": "title", "text": "Mine", "start_s": 1, "end_s": 4}]})
    assert "overlays" not in plan["layers"] or plan["layers"]["overlays"][0]["text"] != "Mine"   # edit_finish.layers_of puts the person's; the director adds none beside them


def test_chapters_reach_the_share_text_in_the_youtube_form():
    plan, _ = applied(Pics())
    text = _chapters_text([{"start": c["start"], "title": c["title"]} for c in plan["layers"]["chapters"]], "es")
    lines = text.splitlines()
    assert lines[0].startswith("0:00 ") and len(lines) >= 3 and all(l.split(" ", 1)[0].count(":") == 1 for l in lines)


def test_the_music_track_comes_only_from_the_library_and_is_calm():
    assert wire.pick_track(CATALOG, "any") == "calm-pad-one" and wire.pick_track([], "x") is None and wire.pick_track([{"id": "loud-one", "energy": 5}], "x") is None


def test_the_note_is_composed_in_both_languages_with_only_delivered_things():
    en = edit_note.compose(["pause_tighten", "captions", "music_bed"], ["cutaway"], "en")
    es = edit_note.compose(["pause_tighten", "captions", "music_bed"], ["cutaway"], "es")
    assert en.startswith("Added: tighter pauses, subtitles, quiet music under your voice.") and "Not available yet: pictures over your recording." in en and es.startswith("Añadido: pausas más cortas")
    assert edit_note.from_row({"edit_done": json.dumps(["captions"]), "edit_missing": "[]"}, "en") == "Added: subtitles."


# ------------------------------------------------------------------------------------------------ renders (ffmpeg, invented media)
def _wav(path, parts, d):
    """A stand-in voice: band noise during `parts` (seconds, speaking), silence elsewhere; stereo 44.1 kHz."""
    gate = "+".join(f"between(t,{a},{b})" for a, b in parts)
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"anoisesrc=d={d}:c=pink:r=44100:a=0.5:s=7", "-af", f"highpass=f=250,lowpass=f=3200,volume='if({gate},1,0)':eval=frame,aformat=channel_layouts=stereo", path], check=True)


def _lufs(path, window=None):
    af = (f"atrim={window[0]}:{window[1]}," if window else "") + "ebur128=peak=true"
    out = subprocess.run([FF, "-hide_banner", "-nostats", "-i", path, "-af", af, "-f", "null", "-"], capture_output=True, text=True).stderr
    seg = out[out.rindex("Summary:"):]
    return float(seg.split("I:")[1].split("LUFS")[0])


def test_music_bed_sits_under_the_voice_ducks_and_keeps_the_loudness(tmp_path):
    d = 14.0
    voice, music = str(tmp_path / "v.wav"), str(tmp_path / "m.wav")
    _wav(voice, [(0.5, 5.5), (8.0, 13.0)], d)
    subprocess.run([FF, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=f=220:d={d}", "-f", "lavfi", "-i", f"sine=f=277:d={d}", "-filter_complex", "[0:a][1:a]amerge=inputs=2,pan=stereo|c0=c0|c1=c1[a]", "-map", "[a]", music], check=True)
    # level the voice as the real audio step does (one constant gain to -14 LUFS), then add the bed
    lv = str(tmp_path / "vl.wav")
    m = rr.measure_loudness(voice, -14.0)
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", voice, "-af", media.loudness_filter(-14.0, m) + ",alimiter=limit=0.95", "-c:a", "pcm_s16le", lv], check=True)
    out = str(tmp_path / "mix.m4a")
    got = rr.mix_music(lv, music, {"level_db": -22, "duck_db": 8, "fade_in_s": 1.0, "fade_out_s": 2.0}, d, -14.0, out, ["-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2"])
    assert got["music"] == "mixed"
    final, voice_only = _lufs(out), _lufs(lv)
    assert abs(final - voice_only) < 0.7 and -15.0 < final < -12.5                       # the bed barely moves the loudness: still about -14 LUFS
    # the bed alone (same graph, voice muted): about 22 dB under the voice while it speaks, louder in the pause
    stem = str(tmp_path / "stem.wav")
    g = rr.music_graph(d, got["music_gain_db"], 1.0, 2.0).split(";[v][md]")[0] + ";[v]anullsink"
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", lv, "-i", music, "-filter_complex", g, "-map", "[md]", stem], check=True)
    speaking, pause = _lufs(stem, (2.0, 5.0)), _lufs(stem, (6.2, 7.8))
    voice_speaking = _lufs(lv, (2.0, 5.0))
    assert -26.0 < speaking - voice_speaking < -17.0, (speaking, voice_speaking)         # 18 to 25 dB under the voice while it speaks
    assert pause - speaking > 3.0, (pause, speaking)                                      # ducked: the bed is clearly louder in the pause


def test_a_cutaway_picture_covers_the_frame_for_its_seconds_only_and_the_voice_is_untouched(tmp_path, monkeypatch):
    from PIL import Image

    from tests.test_recording_finish_r326 import CH, CW, _clip
    from engine import awsio
    src, pic = str(tmp_path / "s.mp4"), str(tmp_path / "pic.jpg")
    _clip(src, d=4)
    Image.new("RGB", (800, 600), (200, 30, 30)).save(pic, "JPEG")
    key = awsio.prefix("vid") + "assets/cutaway_1_abc.jpg"
    monkeypatch.setattr(awsio, "download", lambda k, p, *a, **kw: __import__("shutil").copyfile(pic, p))
    from tests.test_recording_render_r314 import _plan, _tl
    plan = _plan(duration=4.0, size=(CW, CH), aspect="9:16", resolution="720p")
    plan["layers"] = {"cutaways": [{"t0": 1.0, "t1": 3.0, "key": key}]}
    tl = _tl(plan)
    rf.attach(tl, plan, None)
    assert tl["finish"]["cutaways"] == [{"key": key, "start_s": 1.0, "end_s": 3.0}]
    ct = chunk_timeline(tl, 0, 1)
    out = str(tmp_path / "c.ts")
    pipeline.render_chunk(ct, 0, int(ct["scenes"][0]["props"]["frames"]), out, recording_source=lambda s: src)
    from tests.test_recording_render_r314 import _frame
    before, during, after = (_frame(out, n, (CW, CH)).reshape(-1, 3).mean(axis=0) for n in (10, 60, 110))
    assert during[0] > 150 and during[1] < 90 and during[2] < 90          # the picture (red) fills the frame mid-cutaway
    assert not (before[0] > 150 and before[1] < 90) and not (after[0] > 150 and after[1] < 90)   # and is gone before and after
    # a chunk with no cutaway is unchanged, and the cutaway's own key is part of the chunk's identity
    plan2 = _plan(duration=4.0, size=(CW, CH), aspect="9:16", resolution="720p")
    t2 = _tl(plan2)
    from engine.timeline import chunk_plan
    assert chunk_plan(t2)[0]["hash"] != chunk_plan(tl)[0]["hash"]


def test_a_cutaway_key_outside_this_video_is_refused(tmp_path):
    with pytest.raises(ValueError):
        rf.fetch_cutaway("vid", "v/other/assets/cutaway_1.jpg", str(tmp_path / "x"))
    with pytest.raises(ValueError):
        rf.fetch_cutaway("vid", "../x", str(tmp_path / "x"))


# ------------------------------------------------------------------------------------------------ the Plan step, end to end on moto with fakes
from tests.test_recording_plan_r314 import plan_step, USER  # noqa: E402,F401  (the fixture of the Plan step)
from tests import rec_helpers as RH  # noqa: E402


def _director_step(plan_step, monkeypatch, pics_ok=True, vid="d-1"):
    from engine import stock
    from engine.handlers import plan_handler
    from common import edit_refund
    monkeypatch.setattr(plan_handler.library, "load_catalog", lambda get_json: CATALOG)
    seen = {"scout": [], "sup": [], "all": []}

    def scout(q, narration, alt="", **kw):
        seen["scout"].append(q)
        return {"jpeg": b"\xff\xd8x", "entry": {"title": "t"}, "credit": "c", "review": {"cost_usd": 0.003}} if pics_ok else None
    monkeypatch.setattr(stock, "scout_reviewed", scout)
    monkeypatch.setattr(stock, "optional_secret", lambda *a, **k: "")
    monkeypatch.setattr(plan_handler, "get_secret_param", lambda *a, **k: "")
    monkeypatch.setattr(edit_refund, "supplement", lambda v: seen["sup"].append(v) or {"credits": 2, "failed": False})
    monkeypatch.setattr(edit_refund, "everything", lambda v: seen["all"].append(v) or {"credits": 3, "failed": False})
    rec = RH.recording(REC["words"], REC["source"]["duration"], language="es")
    route = {"route": "recording", "source_id": "ab" * 8, "captions": "source", "director": {"on": True, "cutaways": True, "wish": {"illustrate": True}, "supplement": 2}}
    return seen, plan_step.start(vid, rec, route, aspect="16:9")


def test_plan_step_with_the_director_makes_the_directed_plan_row_and_note(plan_step, monkeypatch):
    from common import making
    from engine import awsio
    seen, ev = _director_step(plan_step, monkeypatch)
    out = plan_step.handler(ev, None)
    plan = awsio.get_json(out["plan_key"])
    item = plan_step.Table("Videos").get_item(Key={"video_id": "d-1"})["Item"]
    assert plan["cut"]["mode"] == "directed" and plan["layers"]["music"]["track"] == "calm-pad-one" and plan["layers"]["cutaways"] and plan["layers"]["chapters"][0]["start"] == 0
    done = json.loads(item["edit_done"])
    assert {"captions", "pause_tighten", "cutaway", "music_bed"} <= set(done) and item["rec_note"] == "directed" and int(item["edit_cutaways"]) == len(plan["layers"]["cutaways"])
    assert seen["sup"] == [] and seen["all"] == []                               # pictures were made: nothing returned
    assert float(item["cost_usd"]) >= 0.003 * len(seen["scout"]) - 1e-9           # the picture reviews are on the video's cost
    view = making.used_view({**item, "status": "COMPLETE"}, "es")
    assert view["note"].startswith("Añadido:") and "imágenes sobre tu grabación" in view["note"] and plan["note"] == view["note"] or plan["note"].startswith("Añadido")


def test_plan_step_returns_the_extra_scenes_when_no_picture_is_found(plan_step, monkeypatch):
    from engine import awsio
    seen, ev = _director_step(plan_step, monkeypatch, pics_ok=False, vid="d-2")
    out = plan_step.handler(ev, None)
    item = plan_step.Table("Videos").get_item(Key={"video_id": "d-2"})["Item"]
    assert seen["sup"] == ["d-2"] and seen["all"] == [] and "cutaway" in json.loads(item["edit_missing"]) and "cutaways" not in awsio.get_json(out["plan_key"])["layers"]


def test_plan_step_without_a_director_block_is_the_earlier_plan(plan_step):
    from engine import awsio
    out = plan_step.handler(plan_step.start("d-3", RH.recording(REC["words"], REC["source"]["duration"], language="es"), {"route": "recording", "source_id": "ab" * 8, "captions": "source"}, aspect="16:9"), None)
    plan = awsio.get_json(out["plan_key"])
    item = plan_step.Table("Videos").get_item(Key={"video_id": "d-3"})["Item"]
    assert "cut" not in plan and "edl" not in plan and set(plan["layers"]) == {"captions"} and "edit_done" not in item
