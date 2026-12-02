"""R374: the person cut-out fails SOFT (a model runtime that cannot run never kills a render chunk: the plain panel, `CUTOUT_UNAVAILABLE`, the cut-out line returned once, a plain note), and the safety switch
`cutout_person_enabled`. The interpreter is simulated with the exact RuntimeError seen live (Step Functions execution 356bc620, 2 Dec 2026). USD 0, no model, no AWS."""
import logging

import pytest

from common import edit_fields, edit_intent, i18n, making, plans
from engine import matting, recording_split
from engine.handlers import finalize_handler

LIVE = ("Encountered unresolved custom op: Convolution2DTransposeBias. See instructions: https://www.tensorflow.org/lite/guide/ops_custom Node number 244 "
        "(Convolution2DTransposeBias) failed to prepare.")

pytestmark = pytest.mark.real_cutout_default


@pytest.fixture
def broken_runtime(monkeypatch):
    monkeypatch.setattr(matting, "_SESSIONS", {})
    monkeypatch.setattr(matting, "_PREFLIGHT", {})
    calls = []

    def boom(kind, threads):
        calls.append(kind)
        raise RuntimeError(LIVE)
    monkeypatch.setattr(matting, "_interpreter", boom)
    return calls


def test_a_model_that_cannot_run_never_escapes_and_the_chunk_keeps_the_plain_panel(broken_runtime, tmp_path, caplog):
    caplog.set_level(logging.WARNING)
    sv = {"cutout": "person"}
    for _ in range(3):   # every chunk of the video decides the same way
        assert recording_split.matte_for(sv, "/nonexistent.mp4", 0.0, 5.0, str(tmp_path)) is None
    msgs = [r.getMessage() for r in caplog.records if "CUTOUT_UNAVAILABLE" in r.getMessage()]
    assert len(msgs) == 3 and all(m.startswith("CUTOUT_UNAVAILABLE mode=person reason=RuntimeError Encountered unresolved custom op: Convolution2DTransposeBias") for m in msgs)
    assert all(len(m.split("reason=")[1]) <= len("RuntimeError ") + 120 for m in msgs)
    assert len(broken_runtime) == 1   # the pre-flight ran the interpreter once per process, not once per chunk
    assert matting.available("person") is False and matting.available("key") is True


def test_make_mask_only_ever_raises_matting_error(broken_runtime, monkeypatch, tmp_path):
    with pytest.raises(matting.MattingError, match="RuntimeError"):
        matting.make_mask("/x.mp4", str(tmp_path / "a.mp4"), "person")
    monkeypatch.setattr(matting, "_PREFLIGHT", {"person": None})   # the pre-flight passed but a later step breaks (numpy, decode...)
    monkeypatch.setattr(matting, "alpha_video", lambda *a, **k: 1 / 0)
    with pytest.raises(matting.MattingError, match="ZeroDivisionError"):
        matting.make_mask("/x.mp4", str(tmp_path / "a.mp4"), "person")
    sv = {"cutout": "person"}
    assert recording_split.matte_for(sv, "/x.mp4", 0.0, 5.0, str(tmp_path)) is None
    with pytest.raises(matting.MattingError):
        matting.make_mask("/x.mp4", str(tmp_path / "a.mp4"), "nonsense")


def test_the_panel_alpha_contract_raises_only_matting_error(broken_runtime, tmp_path):
    with pytest.raises(matting.MattingError):
        recording_split.panel_alpha("/x.mp4", "person", out=str(tmp_path / "a.mp4"))


def test_finalize_returns_the_cutout_line_once_and_adds_the_plain_note(monkeypatch):
    from engine import edit_gate
    asked, rows = [], []
    monkeypatch.setattr(edit_gate, "call", lambda payload: asked.append(payload) or {"refunded": 10})
    monkeypatch.setattr(finalize_handler, "set_attributes", lambda vid, attrs, **k: rows.append((vid, attrs)))
    tl = {"split": {"cutout": "person"}}
    plain = [{"k": 0, "split": True, "frames": 100}, {"k": 1, "split": True, "frames": 100}]   # every chunk came back without the cut-out
    assert finalize_handler._cutout_refund("v1", "u1", tl, plain) is True
    assert asked == [{"edit_op": "cutout_refund", "user_id": "u1", "video_id": "v1"}] and rows == [("v1", {"cutout_not_made": True})]
    item = {"status": "COMPLETE", "cutout_not_made": True, "rec_note": edit_intent.NOTE_SPLIT_DONE}
    en, es = making.note_view(item, "en"), making.note_view(item, "es")
    assert "credits for the cut-out were returned" in en["note"] and "credits for the cut-out were returned" in en["left_out_line"] and "recorte" in es["note"]
    assert making.note_view({"status": "COMPLETE", "cutout_not_made": True}, "en")["note"] == i18n.t("rec.note.cutout_not_made", "en")
    assert making.note_view({"status": "COMPLETE"}, "en") == {}


def _route(**kw):
    return {"route": "recording", "layout": "split_left", "length_s": 180.0, "split": {"supplement": 2}, "cutout": "person", "note": None, **kw}


def test_the_safety_switch_defaults_off_and_person_is_not_charged_or_offered():
    import quote_api
    assert plans.KNOBS["cutout_person_enabled"][0] is False
    cfg = plans.config()
    off = quote_api.add_cutout(_route(), cfg)
    assert off["cutout"] == "off" and "cutout_ref" not in off and quote_api.route_cutout(off) == 0 and off["note"] == edit_intent.NOTE_CUTOUT_OFF
    assert "not available" in edit_intent.note_text(off["note"], "en") and "no est" in edit_intent.note_text(off["note"], "es")
    assert quote_api.add_cutout(_route(note="split_done"), cfg)["note"] == "split_done"                       # one note per video: the first one stays
    key = quote_api.add_cutout(_route(cutout="key"), cfg)
    assert key["cutout"] == "key" and key["cutout_ref"] > 0                  # key is untouched
    for loc in ("en", "es"):
        assert [o["id"] for o in edit_fields.capabilities(loc)["cutout"]["options"]] == ["key", "off"]
    on = {**cfg, "cutout_person_enabled": True}
    assert quote_api.add_cutout(_route(), on)["cutout"] == "person" and quote_api.add_cutout(_route(), on)["cutout_ref"] > 0


def test_the_plain_price_does_not_move_with_the_switch():
    import quote_api
    cfg = plans.config()
    base = [quote_api.price_of(m, None, None, cfg)["credits"] for m in (0.5, 3, 5)]
    on = [quote_api.price_of(m, None, None, {**cfg, "cutout_person_enabled": True})["credits"] for m in (0.5, 3, 5)]
    assert base == on == [1, 3, 5]   # (test ledger scale 1; the x10 samples 10 / 30 / 54 / 13 / 60 are pinned by the pricing suites, which this change does not touch)
