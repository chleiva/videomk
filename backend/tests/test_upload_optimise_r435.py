"""R435 (docs/UPLOAD_OPTIMISE_R435.md): the phone sends a smaller COPY of a video attached to one Create; the server only records that it did.
Pinned here: the reference decision against the golden vectors (the same file the Android tests read), the knob and its stage default (QA on, production off), `capabilities.upload_optimise`, the
slot field (kept for a transient video, ignored for a library one so My media stays byte-identical), the support field of the video row, and that NOTHING that prices, plans or renders reads the
note: the billing inputs of a Create are equal with and without it. No model, no network, USD 0 (moto for the slot)."""
import importlib
import json
import os
import re
import shutil

import pytest

from common import plans, upload_optimise as U
from tests.test_media_videos import venv  # noqa: F401  (the media library with a vidup bucket and a stand-in embedding model)
from tests.test_media_videos_raw import A, clips, lcall, row, sha_of, world  # noqa: F401  (generated clips, the raw-video world)
from tests.test_plans import plans_on  # noqa: F401

HERE = os.path.dirname(os.path.abspath(__file__))
VECTORS = os.path.join(HERE, "fixtures", "upload_optimise_vectors.json")
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs ffmpeg")


# ----------------------------------------------------------------------------- the reference decision and the golden vectors
def test_the_golden_vectors_are_what_the_reference_says_and_the_generator_is_reproducible():
    doc = json.load(open(VECTORS))
    assert doc["version"] == U.VERSION and doc["tuning"] == json.loads(json.dumps(U.tuning()))
    assert len(doc["cases"]) >= 20
    for c in doc["cases"]:
        assert U.decide(c["facts"], c["resolution"], **c["options"]) == c["expect"], c["name"]
    spec = importlib.util.spec_from_file_location("vec", os.path.join(HERE, "..", "scripts", "upload_optimise_vectors_r435.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert json.loads(json.dumps(mod.build(), sort_keys=True)) == json.loads(json.dumps(doc, sort_keys=True))   # the committed file is what the script writes


def facts(w, h, fps, dur, mbps, **kw):
    return {"w": w, "h": h, "fps": fps, "duration_s": dur, "size_bytes": int(mbps * 1e6 * dur / 8), **kw}


def test_the_owners_recording_gets_a_1080p_copy_about_six_times_smaller_and_keeps_its_aspect():
    d = U.decide(facts(2160, 3840, 30, 85.06, 61.3), "1080p")
    assert d["action"] == "optimise" and (d["w"], d["h"]) == (1080, 1920) and d["codec"] == "hevc" and d["fps"] == 30
    assert 9.5e6 < d["bitrate"] < 10.5e6 and 5.5 < (85.06 * 61.3e6 / 8) / d["est_bytes"] < 6.5


@pytest.mark.parametrize("res,long_side", [("720p", 1280), ("1080p", 1920), ("2160p", 3840)])
def test_never_longer_than_the_frame_never_upscaled_never_below_the_short_side(res, long_side):
    short = {"720p": 720, "1080p": 1080, "2160p": 2160}[res]
    for w, h in ((3840, 2160), (2160, 3840), (4000, 3000), (3000, 4000), (1920, 1080), (1280, 720), (640, 480), (3440, 1440), (1080, 1080)):
        s = U.out_size(w, h, res)
        assert s["w"] <= w and s["h"] <= h                                  # never up
        assert abs(s["w"] / s["h"] - w / h) < 0.01                          # the aspect
        if min(w, h) >= short:
            assert min(s["w"], s["h"]) >= short - 2                         # a cover crop still has its pixels
            ar = max(w, h) / min(w, h)
            if ar <= long_side / short + 1e-6:
                assert max(s["w"], s["h"]) <= long_side + 2                 # and no more than the frame's long side
        assert s["w"] % 2 == 0 and s["h"] % 2 == 0


def test_the_frame_rate_is_kept_and_capped_at_60_and_hdr_ten_bit_small_and_efficient_files_are_skipped():
    assert U.decide(facts(3840, 2160, 120, 20, 90), "1080p")["fps"] == 60
    assert U.decide(facts(3840, 2160, 24, 20, 60), "1080p")["fps"] == 24
    assert U.decide(facts(3840, 2160, 30, 30, 80, hdr=True), "1080p") == {"action": "skip", "reason": "hdr"}
    assert U.decide(facts(1920, 1080, 30, 4, 12), "1080p") == {"action": "skip", "reason": "small"}
    assert U.decide(facts(1920, 1080, 30, 60, 12), "1080p") == {"action": "skip", "reason": "efficient"}
    assert U.decide(facts(3840, 2160, 30, 30, 60), "1080p", enabled_=False) == {"action": "skip", "reason": "off"}
    assert U.decide(facts(3840, 2160, 30, 30, 60), "1080p", hevc=False, avc=False)["reason"] == "no_encoder"


def test_the_copy_is_never_bigger_than_the_source_and_h264_costs_more_than_hevc():
    for mbps in (14, 20, 40, 60, 100):
        d = U.decide(facts(3840, 2160, 30, 60, mbps), "1080p")
        if d["action"] == "optimise":
            assert d["bitrate"] <= mbps * 1e6 * U.NEVER_BIGGER + 1
    h = U.decide(facts(3840, 2160, 30, 60, 60), "1080p")
    a = U.decide(facts(3840, 2160, 30, 60, 60), "1080p", hevc=False)
    assert a["bitrate"] == pytest.approx(h["bitrate"] * U.AVC_FACTOR, rel=0.01) and a["codec"] == "avc"


def test_a_fast_line_or_a_slow_encoder_or_a_full_phone_skips_and_a_slow_line_optimises():
    f = facts(3840, 2160, 30, 85, 61)
    assert U.decide(f, "1080p", uplink_bps=500e6)["reason"] == "no_gain"
    assert U.decide(f, "1080p", encode_realtime=0.4)["reason"] == "no_gain"
    assert U.decide(f, "1080p", uplink_bps=8e6)["action"] == "optimise"
    assert U.decide(f, "1080p", free_bytes=10 * 1024 * 1024)["reason"] == "space"


# ----------------------------------------------------------------------------- the knob, its stage default, the capabilities answer
def test_the_knob_follows_the_stage_default_and_a_stored_value_wins(monkeypatch):
    assert "upload_optimise_on" in plans.KNOBS and plans.KNOBS["upload_optimise_on"][:2] == (None, "bool")
    monkeypatch.delenv("PLANS_UPLOAD_OPTIMISE_DEFAULT", raising=False)
    assert plans.clean_config({})["upload_optimise_on"] is False                    # no variable at all (tests, scripts, a stage without it): off
    monkeypatch.setenv("PLANS_UPLOAD_OPTIMISE_DEFAULT", "1")
    assert plans.clean_config({})["upload_optimise_on"] is True                     # QA
    assert plans.clean_config({"upload_optimise_on": False})["upload_optimise_on"] is False
    monkeypatch.setenv("PLANS_UPLOAD_OPTIMISE_DEFAULT", "0")
    assert plans.clean_config({})["upload_optimise_on"] is False                    # production
    assert plans.clean_config({"upload_optimise_on": True})["upload_optimise_on"] is True


def test_the_stage_default_is_wired_in_the_cdk_construct_and_the_admin_script():
    feature = open(os.path.join(HERE, "..", "plans_feature.py")).read()
    assert re.search(r'env\["PLANS_UPLOAD_OPTIMISE_DEFAULT"\] = "0" if is_prod else "1"', feature)
    admin = open(os.path.join(HERE, "..", "scripts", "plans_admin.py")).read()
    assert admin.count('os.environ["PLANS_UPLOAD_OPTIMISE_DEFAULT"] = "0" if a.stage == "prod" else "1"') == 2   # `config` and `report`
    assert '"upload_optimise_on":' in admin                                                                       # described for `config list`


def test_capabilities_say_available_only_where_the_knob_is_on_and_carry_the_tuning_and_both_languages():
    off = U.capabilities("en", {"upload_optimise_on": False})["upload_optimise"]
    assert off["available"] is False and "tuning" not in off and off["default"] == "optimised"
    on = U.capabilities("es", {"upload_optimise_on": True})["upload_optimise"]
    assert on["available"] is True and on["tuning"]["version"] == U.VERSION and on["tuning"]["bpp_hevc"]["1080p"] == 0.16
    assert [o["id"] for o in on["options"]] == ["optimised", "original"] and on["title"] == "Calidad de subida" and on["options"][0]["label"] == "Optimizada"
    en = U.capabilities("en", {"upload_optimise_on": True})["upload_optimise"]
    assert en["title"] == "Upload quality" and "My media always keeps the original" in en["note"]
    assert U.capabilities("en", {})["upload_optimise"]["available"] is False                                       # a config without the key: off


# ----------------------------------------------------------------------------- the note and the row field
def test_the_note_is_cleaned_and_anything_odd_is_dropped_not_refused():
    ok = U.clean_note({"optimised": {"orig_bytes": 652_000_000, "profile": "1080p-hevc", "w": 1080, "h": 1920, "evil": "<script>"}})
    assert ok == {"orig_b": 652_000_000, "prof": "1080p-hevc", "w": 1080, "h": 1920}
    for bad in (None, {}, {"optimised": "yes"}, {"optimised": {"orig_bytes": -1, "profile": "1080p-hevc"}}, {"optimised": {"orig_bytes": True, "profile": "1080p-hevc"}},
                {"optimised": {"orig_bytes": 5, "profile": "8k-hevc"}}, {"optimised": {"orig_bytes": 5, "profile": "1080p-vp9"}}, {"optimised": {"orig_bytes": 5, "profile": "1080p-hevc-x"}},
                {"optimised": {"orig_bytes": "5", "profile": "1080p-hevc"}}):
        assert U.clean_note(bad) is None
    assert U.clean_note({"optimised": {"orig_bytes": 5, "profile": "720p-avc", "w": 99999, "h": 3}}) == {"orig_b": 5, "prof": "720p-avc"}   # a size out of range is dropped, the note stays


def test_the_row_field_sums_the_optimised_videos_and_is_absent_when_none_was():
    assert U.row_fields([]) == {} and U.row_fields(None) == {} and U.row_fields([{"foo": 1}]) == {}
    notes = [{"orig_b": 600, "b": 100, "prof": "1080p-hevc"}, {"orig_b": 400, "b": 90, "prof": "720p-hevc"}]
    assert U.row_fields(notes) == {"src_opt": {"n": 2, "orig_bytes": 1000, "bytes": 190, "profiles": ["1080p-hevc", "720p-hevc"]}}
    assert U.note_of({"opt": {"orig_b": 600, "prof": "1080p-hevc"}, "size_b": 100}) == {"orig_b": 600, "b": 100, "prof": "1080p-hevc"}
    assert U.note_of({"size_b": 100}) is None and U.note_of({"opt": {"prof": "x"}}) is None


# ----------------------------------------------------------------------------- the slot: transient keeps the note, a library upload never does
@needs_ffmpeg
def test_a_transient_slot_keeps_the_note_and_a_library_slot_ignores_it_and_the_answer_never_echoes_it(world, clips):   # noqa: F811
    data = clips["end"]
    note = {"orig_bytes": 123_456_789, "profile": "1080p-hevc", "w": 1080, "h": 1920}
    code, b = lcall(A, "POST", "/items", {"size_bytes": len(data), "content_type": "video/mp4", "sha256": sha_of(data), "transient": True, "optimised": note})
    assert code == 201 and "optimised" not in json.dumps(b) and "opt" not in b
    assert row(A, b["id"])["opt"] == {"orig_b": 123_456_789, "prof": "1080p-hevc", "w": 1080, "h": 1920}
    other = clips["other"]
    code, k = lcall(A, "POST", "/items", {"size_bytes": len(other), "content_type": "video/mp4", "sha256": sha_of(other), "optimised": note})   # My media: NOT transient
    assert code == 201 and "opt" not in row(A, k["id"])                                                                                          # the library keeps the original, whatever the client says
    third = clips["fast"]
    code, t = lcall(A, "POST", "/items", {"size_bytes": len(third), "content_type": "video/mp4", "sha256": sha_of(third), "transient": True, "optimised": {"orig_bytes": "x", "profile": 5}})
    assert code == 201 and "opt" not in row(A, t["id"])                                                                                          # a garbled note never refuses the upload


@needs_ffmpeg
def test_the_launcher_collects_the_notes_of_the_attached_phone_videos_for_the_row(world, clips, monkeypatch):   # noqa: F811
    import sf_launcher
    from tests.test_media_videos_raw import add_raw  # noqa: F401
    a = {"size_bytes": len(clips["end"]), "content_type": "video/mp4", "sha256": sha_of(clips["end"]), "transient": True, "optimised": {"orig_bytes": 99_000_000, "profile": "1080p-hevc"}}
    code, r = lcall(A, "POST", "/items", a)
    assert code == 201
    world.s3.put_object(Bucket="media-bucket", Key=r["upload"]["fields"]["key"], Body=clips["end"], ContentType="video/mp4")
    code, c = lcall(A, "POST", "/items/{item_id}", body={}, item_id=r["id"])
    assert code == 202
    import vidup_analyse as W
    W.handler(world.lam.calls[-1])
    notes = []
    o = {"library_media": [r["id"]]}
    sf_launcher.split_library_videos(A, o, "en", opt_notes=notes)
    assert len(notes) == 1 and notes[0]["orig_b"] == 99_000_000 and notes[0]["prof"] == "1080p-hevc" and notes[0]["b"] == len(clips["end"])
    assert U.row_fields(notes)["src_opt"]["n"] == 1
    plain = []
    sf_launcher.split_library_videos(A, {"library_media": [r["id"]]}, "en")                                                                      # the old call shape still works
    assert plain == []


# ----------------------------------------------------------------------------- billing and the engine do not see it
def test_billing_inputs_do_not_change_with_or_without_the_optimised_marker(monkeypatch):
    """The price follows the length, the output resolution and the counts. The facts the quote reads from a library video are `dur`, `aud`, `raw`, `hash`: an optimised copy has the SAME `dur` (the
    encoder keeps every frame's time), so the facts, the price fingerprint and the credits are equal. `size_b`, `w`, `h` and `opt` are not inputs."""
    import quote_api
    from common import library, pricing
    base = {"kind": "video", "raw": True, "st": "ready", "dur": 85.06, "aud": True, "hash": "a" * 64, "size_b": 652_000_000, "w": 2160, "h": 3840}
    opt = {**base, "size_b": 106_000_000, "w": 1080, "h": 1920, "opt": {"orig_b": 652_000_000, "prof": "1080p-hevc"}}
    cfg = plans.clean_config({})
    out = {}
    for name, item in (("plain", base), ("optimised", opt)):
        monkeypatch.setattr(library, "batch_get", lambda user, ids, _i=item: {i: _i for i in ids})
        f = quote_api.collect_facts("user-1", {"library_media": ["m1"]}, None, cfg)
        res = {r: pricing.price(1.0, multiplier=2 if r == "2160p" else 1, n_photos=f.photos, source_seconds=f.source_seconds, cfg=cfg) for r in ("720p", "1080p", "2160p")}
        out[name] = (f.videos, f.photos, f.source_seconds, json.dumps(res, sort_keys=True, default=str))
    assert out["plain"] == out["optimised"]
    assert out["plain"][2] == [85.06] and 85.06 > 20                                                                                           # a long source: its started source minutes are priced from `dur`


def test_nothing_that_prices_plans_or_renders_reads_the_note():
    root = os.path.join(HERE, "..", "lambdas")
    for rel in ("common/pricing.py", "common/price_floor.py", "common/auto_length.py", "quote_api.py", "common/plans.py", "common/plan_gate.py", "common/understand.py", "common/vidup.py", "common/vidup_prepare.py"):
        src = open(os.path.join(root, rel)).read() if os.path.exists(os.path.join(root, rel)) else ""
        code = "\n".join(line.split("#")[0] for line in src.splitlines())
        assert "upload_optimise" not in code.replace("upload_optimise_on", "").replace("PLANS_UPLOAD_OPTIMISE_DEFAULT", ""), rel
    for dirpath, _, files in os.walk(os.path.join(root, "engine")):
        for fn in files:
            if fn.endswith(".py"):
                assert "upload_optimise" not in open(os.path.join(dirpath, fn)).read(), fn                                                      # the engine never reads it
