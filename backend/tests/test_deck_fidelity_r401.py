"""R401: deck fidelity fixes, all offline and deterministic: the white last row, the facts read from the deck, the typed fidelity object, the status answer, the typed warning inputs."""
import io
import json
import os
import re
import sys

import pytest
from PIL import Image, ImageDraw

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "deck_converter"))
sys.path.insert(0, HERE)

import deck_extract  # noqa: E402
import deck_fidelity as fid  # noqa: E402
import deck_render  # noqa: E402
from common import deck_limits as L  # noqa: E402
from engine.scenes.elements import slide as slide_el  # noqa: E402


def dark_slide(w=2560, h=1441, white_last_row=True):
    im = Image.new("RGB", (w, h), (20, 24, 40))
    ImageDraw.Draw(im).rectangle((200, 200, 900, 400), fill=(240, 240, 240))
    if white_last_row:
        ImageDraw.Draw(im).rectangle((0, h - 1, w, h), fill=(255, 255, 255))
    return im


# ---------------------------------------------------------------- 1. the white last row
def test_trim_cuts_the_white_last_row_of_a_dark_slide():
    out = deck_render.trim_white_edge(dark_slide())
    assert out.size == (2560, 1440)
    assert out.getpixel((10, 1439)) == (20, 24, 40)


def test_trim_cuts_a_white_last_column_too_and_only_one_line():
    im = dark_slide(1000, 600)
    ImageDraw.Draw(im).rectangle((999, 0, 999, 600), fill=(255, 255, 255))
    ImageDraw.Draw(im).rectangle((0, 597, 1000, 597), fill=(255, 255, 255))   # a legitimate white line two rows above the artefact stays
    out = deck_render.trim_white_edge(im)
    assert out.size == (999, 599)


def test_trim_leaves_a_clean_picture_and_a_white_slide_alone():
    clean = dark_slide(white_last_row=False)
    assert deck_render.trim_white_edge(clean) is clean            # an old picture without the artefact (or one already cut) is unchanged
    white = Image.new("RGB", (800, 450), (255, 255, 255))
    assert deck_render.trim_white_edge(white) is white
    tiny = Image.new("RGB", (4, 4), (0, 0, 0))
    assert deck_render.trim_white_edge(tiny) is tiny


def test_trim_files_rewrites_in_place_and_survives_garbage(tmp_path):
    a, b, bad = tmp_path / "a.png", tmp_path / "b.png", tmp_path / "bad.png"
    dark_slide(800, 451).save(a)
    dark_slide(800, 450, white_last_row=False).save(b)
    bad.write_bytes(b"not a png")
    assert deck_render.trim_files([str(a), str(b), str(bad)]) == 1
    assert Image.open(a).size == (800, 450) and Image.open(b).size == (800, 450)
    assert bad.read_bytes() == b"not a png"


def test_the_slide_scene_cuts_old_pictures_when_it_draws_them():
    im = dark_slide(800, 451)
    assert slide_el.trim_white_edge(im).size == (800, 450)
    assert slide_el.trim_white_edge(im) is slide_el.trim_white_edge(im)         # cached: not re-cut every frame
    clean = dark_slide(800, 450, white_last_row=False)
    assert slide_el.trim_white_edge(clean) is clean


# ---------------------------------------------------------------- 3. facts read from the deck
@pytest.fixture(scope="module")
def deck():
    import test_deck_timing as tt
    from pptx import Presentation

    prs = Presentation(io.BytesIO(tt.synthetic_deck()))
    s1 = prs.slides[0]
    tb = [sh for sh in s1.shapes if sh.has_text_frame][0]
    for r in [p.runs[0] for p in tb.text_frame.paragraphs]:
        r.font.name = "Euclid Circular A"
    bp = tb.text_frame._txBody.bodyPr
    from lxml import etree

    ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    bp.append(etree.fromstring(f'<a:normAutofit xmlns:a="{ns}" fontScale="62500" lnSpcReduction="20000"/>'))
    s2 = prs.slides[1]
    head = [sh for sh in s2.shapes if sh.has_text_frame][0]
    head.text_frame.paragraphs[0].runs[0].font.name = "Calibri"
    head2 = s2.shapes.add_textbox(0, 0, 100, 100)
    head2.text_frame.text = "x"
    head2.text_frame.paragraphs[0].runs[0].font.name = "Wingdings"      # a symbol font is never reported
    b = io.BytesIO()
    prs.save(b)
    return deck_extract.extract_pptx(b.getvalue())


def test_extract_records_fonts_autofit_builds_and_transitions(deck):
    assert "Euclid Circular A" in deck["fonts_named"] and "Calibri" in deck["fonts_named"]
    assert not any(f.lower().startswith("wingdings") or f.startswith("+") for f in deck["fonts_named"])
    s1, s2, s3 = deck["slides"][:3]
    assert s1["fonts"] == ["Euclid Circular A"]
    assert s1["autofit"] == {"n": 1, "min_scale": 62.5} and s2["autofit"]["n"] == 0
    assert s1["builds"] == 3 and s1["transition"] == "fade"
    assert s2["builds"] == 1 and s3["builds"] == 1       # slide 3: one click build; its second click is a motion path, which deck_timing drops
    assert s3["transition"] in ("cut", "none")


def test_font_names_are_data_not_markup():
    assert deck_extract.font_name("Evil<script>alert(1)</script>Font") == "Evilscriptalert1scriptFont"[:40]
    assert deck_extract.font_name("+mj-lt") == "" and deck_extract.font_name("") == "" and deck_extract.font_name(None) == ""
    assert len(deck_extract.font_name("A" * 200)) == 40


def test_theme_fonts_are_read_from_the_package():
    import zipfile

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("ppt/theme/theme1.xml", '<a:theme xmlns:a="x"><a:fontScheme><a:majorFont><a:latin typeface="Gotham"/></a:majorFont><a:minorFont><a:latin typeface="Aptos"/></a:minorFont></a:fontScheme></a:theme>')
    assert deck_extract._theme_fonts(out.getvalue()) == ["Gotham", "Aptos"]
    assert deck_extract._theme_fonts(b"garbage") == []


# ---------------------------------------------------------------- the fidelity object
def fake_match(table):
    return lambda name: table.get(name, name)


def test_missing_fonts_are_those_the_container_replaces_but_metric_compatible_ones_are_fine():
    m = fake_match({"Calibri": "Carlito", "Arial": "Liberation Sans", "Aptos": "Inter", "Open Sans": "Open Sans", "Euclid Circular A": "Montserrat", "Brand Font": "Noto Sans"})
    assert fid.fonts_missing(["Calibri", "Arial", "Open Sans", "Aptos", "Euclid Circular A", "Brand Font"], m) == ["Aptos", "Euclid Circular A", "Brand Font"]
    assert fid.fonts_missing(["Whatever"], lambda n: None) == []               # no fontconfig (a laptop): no guess


def test_broken_words_found_by_joining_neighbours_on_the_next_line():
    known = fid.known_words(["Recuerda los puntos importantes", "Generación Aumentada"])
    words = [(10, 10, 60, 20, "Recuer"), (10, 30, 30, 40, "da"), (70, 10, 100, 20, "los"), (10, 50, 80, 60, "puntos")]
    assert fid.broken_words(words, known) == 1
    ok = [(10, 10, 80, 20, "Recuerda"), (10, 30, 60, 40, "puntos")]
    assert fid.broken_words(ok, known) == 0
    same_line = [(10, 10, 60, 20, "Recuer"), (62, 10, 80, 20, "da")]            # two tokens on one line are not a line break
    assert fid.broken_words(same_line, known) == 0
    hyph = [(10, 10, 60, 20, "Recuer-"), (10, 30, 30, 40, "da")]
    assert fid.broken_words(hyph, known) == 0


def test_bbox_parser_reads_pdftotext_output():
    xml = '<doc><page width="1" height="1"><word xMin="1.5" yMin="2" xMax="3" yMax="4">Caf&#233;</word><word xMin="5" yMin="6" xMax="7" yMax="8">a&amp;b</word></page><page><word xMin="0" yMin="0" xMax="1" yMax="1">x</word></page></doc>'
    pages = fid.bbox_pages(xml)
    assert [len(p) for p in pages] == [2, 1] and pages[0][0][4] == "Café" and pages[0][1][4] == "a&b"


def test_edge_contact_sees_text_on_the_edge_but_not_margins_or_full_bleed_pictures():
    margin = Image.new("RGB", (1280, 720), (10, 10, 30))
    ImageDraw.Draw(margin).rectangle((200, 200, 900, 300), fill=(250, 250, 250))
    assert not fid.edge_contact(margin)
    touching = margin.copy()
    ImageDraw.Draw(touching).rectangle((0, 300, 120, 330), fill=(250, 250, 250))    # a word cut by the left edge
    assert fid.edge_contact(touching)
    photo = Image.effect_noise((1280, 720), 80).convert("RGB")                       # a full-bleed picture: not text on the edge
    assert not fid.edge_contact(photo)
    bar = Image.new("RGB", (1280, 720), (10, 10, 30))
    ImageDraw.Draw(bar).rectangle((0, 0, 1280, 10), fill=(250, 250, 250))             # a plain bar across the whole top is a design element
    assert not fid.edge_contact(bar)


def test_build_makes_the_typed_object_and_the_small_status_copy(deck):
    f = fid.build(deck, ["Euclid Circular A"], midword_slides=[2], edge_slides=[2, 5])
    assert f["v"] == 1 and f["warn"] is True and f["fonts_missing"] == ["Euclid Circular A"]
    assert f["autofit_slides"] == [1] and f["autofit_min_scale"] == 62.5
    assert f["animations"]["builds"] >= 5 and f["animations"]["slides"][0] == 1 and f["animations"]["transitions"] >= 1
    assert f["slides"] == [{"n": 2, "flags": ["edge", "midword"]}, {"n": 5, "flags": ["edge"]}]
    st = fid.for_status(f)
    assert st == {"warn": True, "fonts_missing": ["Euclid Circular A"], "slides_at_risk": [2, 5], "animations": True}
    quiet = fid.for_status(fid.build(deck, []))
    assert quiet["warn"] is False and quiet["animations"] is True               # animations alone never raise the warning


def test_a_pdf_deck_never_warns():
    import app

    assert app.assess({"format": "pdf", "slides": []}, [], "x.pdf", "/tmp")["warn"] is False


# ---------------------------------------------------------------- the status answer
def test_clean_fidelity_forces_types_and_drops_markup():
    raw = {"warn": True, "fonts_missing": ["Euclid<b>", 5, "", "A" * 99, "B", "C", "D"], "slides_at_risk": [1, "2", True, 0, 700, 3], "animations": "yes"}
    out = L.clean_fidelity(raw)
    assert out["warn"] is True and out["fonts_missing"] == ["Euclidb", "A" * 40, "B"] and out["slides_at_risk"] == [1, 3] and out["animations"] is False
    assert L.clean_fidelity(None) == {"warn": False, "fonts_missing": [], "slides_at_risk": [], "animations": False}
    assert L.clean_fidelity({"warn": "true"})["warn"] is False


def test_the_status_answer_carries_fidelity_and_a_localized_message():
    import boto3
    import decks_api
    from moto import mock_aws

    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="bkt-r401")
        key = L.status_key("user-sub-1", "0123456789abcdef")
        s3.put_object(Bucket="bkt-r401", Key=key, Body=json.dumps({"status": "ready", "slides": 4, "format": "pptx", "roles": [],
                                                                "fidelity": {"warn": True, "fonts_missing": ["Euclid Circular A"], "slides_at_risk": [2], "animations": True}}).encode())
        body = json.loads(decks_api.get("user-sub-1", "0123456789abcdef", "bkt-r401", s3, "en")["body"])
        assert body["fidelity"]["fonts_missing"] == ["Euclid Circular A"]
        assert "font Euclid Circular A is missing" in body["fidelity_message"] and "PDF" in body["fidelity_message"] and "Animations are not included" in body["fidelity_message"]
        es = json.loads(decks_api.get("user-sub-1", "0123456789abcdef", "bkt-r401", s3, "es")["body"])
        assert "falta la fuente Euclid Circular A" in es["fidelity_message"]
        s3.put_object(Bucket="bkt-r401", Key=key, Body=json.dumps({"status": "ready", "slides": 4, "format": "pptx", "roles": []}).encode())   # a deck processed before R401
        old = json.loads(decks_api.get("user-sub-1", "0123456789abcdef", "bkt-r401", s3, "en")["body"])
        assert old["fidelity"]["warn"] is False and "fidelity_message" not in old


# ---------------------------------------------------------------- the converter end to end (no soffice: the extract and the storing parts)
def test_process_stores_fidelity_deletes_nothing_it_should_not_and_logs_no_slide_text(monkeypatch, caplog):
    import app

    import test_deck_timing as tt

    raw = tt.synthetic_deck()
    pngs = []

    def fake_pdf(pptx_path, work):
        p = os.path.join(work, "deck.pdf")
        open(p, "wb").write(b"%PDF-1.4")
        return p

    def fake_raster(pdf, work, max_pages, *a, **k):
        out = []
        for i in range(3):
            f = os.path.join(work, f"slide-{i + 1}.png")
            dark_slide(640, 361, white_last_row=False).save(f)
            out.append(f)
        return out

    monkeypatch.setattr(app.deck_render, "pptx_to_pdf", fake_pdf)
    monkeypatch.setattr(app.deck_render, "rasterize", fake_raster)
    monkeypatch.setattr(app.deck_render, "pdf_bbox", lambda pdf, work: "")
    monkeypatch.setattr(app.deck_fidelity, "fc_match", lambda name: "Noto Sans")
    store = {}
    with caplog.at_level("DEBUG"):
        res = app.process(raw, "pptx", lambda name, data, ct: store.__setitem__(name, data), 60)
    assert res["ok"] is True and res["fidelity"]["warn"] is True and res["fidelity"]["animations"] is True
    deck_json = json.loads(store["deck.json"])
    assert deck_json["fidelity"]["v"] == 1 and "Euclid" not in " ".join(deck_json["fidelity"]["fonts_missing"]) and deck_json["fidelity"]["fonts_missing"] == ["Calibri"]
    assert deck_json["fidelity"]["animations"]["builds"] >= 5
    text = " ".join(r.getMessage() for r in caplog.records)
    for word in ("First point", "Second point", "Heading", "Callout"):
        assert word not in text


def test_the_handler_still_deletes_the_original_and_writes_status_with_fidelity(monkeypatch):
    import boto3
    import app
    from moto import mock_aws

    import test_deck_timing as tt

    monkeypatch.setenv("ASSETS_BUCKET", "bkt-r401")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setattr(app.deck_render, "pptx_to_pdf", lambda p, w: (open(os.path.join(w, "d.pdf"), "wb").write(b"%PDF-1.4"), os.path.join(w, "d.pdf"))[1])

    def fake_raster(pdf, work, max_pages, *a, **k):
        f = os.path.join(work, "slide-1.png")
        dark_slide(640, 361, white_last_row=False).save(f)
        return [f]

    monkeypatch.setattr(app.deck_render, "rasterize", fake_raster)
    monkeypatch.setattr(app.deck_render, "pdf_bbox", lambda pdf, work: "")
    monkeypatch.setattr(app.deck_fidelity, "fc_match", lambda name: "Noto Sans")
    with mock_aws():
        s3 = boto3.client("s3", region_name="us-east-1")
        s3.create_bucket(Bucket="bkt-r401")
        prefix = "uploads/user-sub-1/decks/0123456789abcdef/"
        s3.put_object(Bucket="bkt-r401", Key=prefix + "original.pptx", Body=tt.synthetic_deck())
        monkeypatch.setattr(app, "_s3", lambda: s3)
        res = app.handler({"user_id": "user-sub-1", "deck_id": "0123456789abcdef", "ext": "pptx"}, None)
        assert res["ok"] is True
        keys = [o["Key"] for o in s3.list_objects_v2(Bucket="bkt-r401", Prefix=prefix).get("Contents", [])]
        assert prefix + "original.pptx" not in keys and prefix + "status.json" in keys and prefix + "deck.json" in keys
        st = json.loads(s3.get_object(Bucket="bkt-r401", Key=prefix + "status.json")["Body"].read())
        assert st["status"] == "ready" and st["fidelity"]["warn"] is True and "fonts_missing" in st["fidelity"]
        assert set(st["fidelity"]) == {"warn", "fonts_missing", "slides_at_risk", "animations"}


def test_dockerfile_and_fonts_are_consistent():
    root = os.path.join(HERE, "..", "deck_converter")
    df = open(os.path.join(root, "Dockerfile")).read()
    for pkg in ("fonts-open-sans", "fonts-roboto", "fonts-lato", "fonts-inter"):
        assert pkg in df
    # 38904ed9 (2 Dec 2026): Debian has no fonts-montserrat package (the apt install would fail the image build), so Montserrat is vendored like Poppins: the font files and
    # their OFL licence are in fonts/montserrat/ and the image copies them. The font is still in the image; only the way it gets there changed.
    assert "fonts-montserrat" not in df and "COPY fonts/montserrat/ /usr/share/fonts/truetype/montserrat/" in df and "COPY fonts/poppins/ /usr/share/fonts/truetype/poppins/" in df
    mont = os.listdir(os.path.join(root, "fonts", "montserrat"))
    assert "OFL-Montserrat.txt" in mont and any(f.startswith("Montserrat") and f.endswith(".ttf") for f in mont)
    assert sum(os.path.getsize(os.path.join(root, "fonts", "montserrat", f)) for f in mont) < 3 * 1024 * 1024
    for py in re.findall(r"^COPY ((?:\w+\.py ?)+) \./", df, re.M)[0].split():
        assert os.path.exists(os.path.join(root, py)), py                   # every module the image copies exists (deck_timing and deck_fidelity are needed by deck_extract and app)
    for mod in ("deck_timing.py", "deck_fidelity.py"):
        assert mod in df
    conf = open(os.path.join(root, "fonts", "30-videomk-deck.conf")).read()
    for src, dst in (("Aptos", "Inter"), ("Segoe UI", "Open Sans"), ("Gotham", "Montserrat"), ("Euclid", "Montserrat")):
        assert re.search(rf"<string>{src}</string></test>.*?<string>{dst}</string>", conf), src
    notice = open(os.path.join(root, "fonts", "NOTICE")).read()
    for fam in ("Open Sans", "Roboto", "Lato", "Montserrat", "Inter", "Poppins"):
        assert fam in notice
    assert "Apache" in notice and "OFL" in notice
    assert os.path.exists(os.path.join(root, "fonts", "poppins", "OFL-Poppins.txt"))
    total = sum(os.path.getsize(os.path.join(root, "fonts", "poppins", f)) for f in os.listdir(os.path.join(root, "fonts", "poppins")))
    assert total < 3 * 1024 * 1024                                             # vendored Poppins is small; the Debian packages are the bulk (test_image.sh measures the 120 MB budget)
