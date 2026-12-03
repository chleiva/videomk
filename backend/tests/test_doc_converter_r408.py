"""R408: the converter's glue for documents (app.process_document, app.triage_pdf) with poppler and the renderer faked: what is written, what status says, which PDFs are drawn."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "deck_converter"))
sys.path.insert(0, HERE)

import app as conv  # noqa: E402
from deck_safe import DeckError  # noqa: E402
from tests.test_doc_extract_r408 import A4, SCRIPT_PAGE, SLIDE_TEXT, WIDE  # noqa: E402

PDF = b"%PDF-1.4\n%%EOF"


def fake_pdf_world(monkeypatch, sizes, pages_text, producer=""):
    pdfinfo = "\n".join([f"Producer: {producer}", f"Pages: {len(sizes)}"] + [f"Page {i + 1:4d} size: {w} x {h} pts" for i, (w, h) in enumerate(sizes)])
    monkeypatch.setattr(conv.deck_render, "_run", lambda cmd, cwd, timeout, env: subprocess.CompletedProcess(cmd, 0, pdfinfo.encode(), b""))
    monkeypatch.setattr(conv.deck_render, "pdf_text", lambda pdf, work, n: pages_text[:n])
    calls = []
    monkeypatch.setattr(conv, "process", lambda raw, ext, put, max_slides: calls.append("rendered") or {"ok": True, "slides": len(sizes), "format": "pdf", "seconds": {}})
    out = {}
    return calls, out, (lambda name, data, ctype: out.__setitem__(name, data))


def test_process_document_writes_the_text_and_reports_it():
    out = {}
    res = conv.process_document(b"A story. " * 600, "txt", lambda n, d, c: out.__setitem__(n, d))
    assert res["ok"] and res["kind"] == "document" and res["slides"] == 0 and res["doc"]["role_suggested"] == "reference" and res["doc"]["pages"] == 3
    body = json.loads(out["text.json"])
    assert body["words"] == 1200 and body["text"].startswith("A story.")


def test_a_text_pdf_is_a_reference_with_no_pictures(monkeypatch):
    calls, out, put = fake_pdf_world(monkeypatch, [A4] * 6, [SCRIPT_PAGE] * 6, "Microsoft Word")
    res = conv.triage_pdf(PDF, put, 60)
    assert calls == [] and res["kind"] == "document" and res["slides"] == 0 and res["doc"]["role_suggested"] == "reference" and res["doc"]["can_deck"] is False and res["doc"]["chars"] > 1000
    assert json.loads(out["text.json"])["pages"] == 6


def test_a_slide_pdf_is_a_deck_and_keeps_its_text_for_the_script_choice(monkeypatch):
    calls, out, put = fake_pdf_world(monkeypatch, [WIDE] * 12, [f"{SLIDE_TEXT}\nSlide number {i} says something about the plan" for i in range(12)], "Microsoft PowerPoint")
    res = conv.triage_pdf(PDF, put, 60)
    assert calls == ["rendered"] and res["kind"] == "deck" and res["slides"] == 12 and res["doc"]["role_suggested"] == "deck" and res["doc"]["chars"] > 0 and "text.json" in out


def test_an_ask_pdf_gets_both_so_one_tap_can_switch(monkeypatch):
    calls, out, put = fake_pdf_world(monkeypatch, [A4] * 8, [("word " * 60 + "\n")] * 8, "Canva")
    res = conv.triage_pdf(PDF, put, 60)
    assert calls == ["rendered"] and res["kind"] == "document" and res["slides"] == 8 and res["doc"]["role_suggested"] == "ask" and res["doc"]["can_deck"] is True and "text.json" in out


def test_a_long_pdf_is_text_only_and_a_scan_is_refused(monkeypatch):
    calls, out, put = fake_pdf_world(monkeypatch, [WIDE] * 90, [f"{SLIDE_TEXT}\nSlide number {i} says something about the plan" for i in range(90)], "Microsoft PowerPoint")
    res = conv.triage_pdf(PDF, put, 60)
    assert calls == [] and res["doc"]["role_suggested"] == "reference" and res["slides"] == 0                          # over the deck limit: the text only
    calls, out, put = fake_pdf_world(monkeypatch, [A4] * 30, [""] * 30)
    with pytest.raises(DeckError) as e:
        conv.triage_pdf(PDF, put, 60)
    assert e.value.code == "doc_no_text" and calls == []
    calls, out, put = fake_pdf_world(monkeypatch, [A4] * 250, [SCRIPT_PAGE] * 250)
    with pytest.raises(DeckError) as e:
        conv.triage_pdf(PDF, put, 60)
    assert e.value.code == "doc_too_large"


def test_the_handler_accepts_the_document_types_and_writes_status(monkeypatch):
    class S3:
        def __init__(self):
            self.objects = {}

        def head_object(self, Bucket, Key):
            return {"ContentLength": len(self.objects[Key])}

        def get_object(self, Bucket, Key):
            import io
            return {"Body": io.BytesIO(self.objects[Key])}

        def put_object(self, Bucket, Key, Body, ContentType=""):
            self.objects[Key] = Body

        def delete_object(self, Bucket, Key):
            self.objects.pop(Key, None)
    s3 = S3()
    monkeypatch.setattr(conv, "_s3", lambda: s3)
    monkeypatch.setenv("ASSETS_BUCKET", "b")
    user, deck = "user-sub-1", "a" * 16
    base = f"uploads/{user}/decks/{deck}/"
    s3.objects[base + "original.md"] = b"# My trip\n\nWe went to the sea. " * 50
    r = conv.handler({"user_id": user, "deck_id": deck, "ext": "md"}, None)
    assert r["ok"] is True
    st = json.loads(s3.objects[base + "status.json"])
    assert st["status"] == "ready" and st["kind"] == "document" and st["slides"] == 0 and st["doc"]["words"] > 100 and (base + "original.md") not in s3.objects and (base + "text.json") in s3.objects
    s3.objects[base + "original.docx"] = b"PK\x03\x04not really"
    r = conv.handler({"user_id": user, "deck_id": deck, "ext": "docx"}, None)
    assert r["ok"] is False and json.loads(s3.objects[base + "status.json"]) == {"status": "failed", "code": "doc_corrupt"}
    assert conv.handler({"user_id": user, "deck_id": deck, "ext": "exe"}, None) == {"ok": False, "code": "deck_unsupported"}
