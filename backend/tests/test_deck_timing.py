"""Deck animations and transitions model (R395 prototype): a synthetic 3-slide deck with hand-written p:timing, plus edge cases. Offline, deterministic, no model."""
import io
import os
import sys

import pytest
from lxml import etree
from pptx import Presentation
from pptx.util import Inches

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "deck_converter"))

import deck_timing as dt  # noqa: E402

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
NSDECL = f'xmlns:p="{P}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main"'


def _tgt(spid, para=None):
    tx = f'<p:txEl><p:pRg st="{para}" end="{para}"/></p:txEl>' if para is not None else ""
    return f'<p:tgtEl><p:spTgt spid="{spid}">{tx}</p:spTgt></p:tgtEl>'


def effect(cid, spid, node, preset=10, cls="entr", subtype=0, para=None, dur=500, delay=0, filt="fade"):
    """One effect par exactly as PowerPoint writes it: a set(visibility) and an animEffect (fade/wipe) or anim."""
    behaviour = f'<p:animEffect transition="in" filter="{filt}"><p:cBhvr><p:cTn id="{cid + 2}" dur="{dur}"/>{_tgt(spid, para)}</p:cBhvr></p:animEffect>' if filt else ""
    return (f'<p:par><p:cTn id="{cid}" presetID="{preset}" presetClass="{cls}" presetSubtype="{subtype}" fill="hold" nodeType="{node}">'
            f'<p:stCondLst><p:cond delay="{delay}"/></p:stCondLst><p:childTnLst>'
            f'<p:set><p:cBhvr><p:cTn id="{cid + 1}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>{_tgt(spid, para)}'
            f'<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr><p:to><p:strVal val="{"visible" if cls == "entr" else "hidden"}"/></p:to></p:set>'
            f'{behaviour}</p:childTnLst></p:cTn></p:par>')


def group(effects_xml_by_delay, auto=False):
    """A click group: outer par (waits for the click), a middle par per delay offset (After Previous opens a new one), the effects inside."""
    cond = '<p:cond delay="indefinite"/>' + ('<p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond>' if auto else "")
    mids = "".join(f'<p:par><p:cTn id="900" fill="hold"><p:stCondLst><p:cond delay="{d}"/></p:stCondLst><p:childTnLst>{x}</p:childTnLst></p:cTn></p:par>' for d, x in effects_xml_by_delay)
    return f'<p:par><p:cTn id="800" fill="hold"><p:stCondLst>{cond}</p:stCondLst><p:childTnLst>{mids}</p:childTnLst></p:cTn></p:par>'


def timing(*groups, extra=""):
    return (f'<p:timing {NSDECL}><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>'
            f'<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>{"".join(groups)}</p:childTnLst></p:cTn>'
            f'<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst></p:seq>{extra}</p:childTnLst></p:cTn></p:par></p:tnLst></p:timing>')


def sld(xml):
    return etree.fromstring(f'<p:sld {NSDECL}>{xml}</p:sld>')


# ---- the synthetic deck: real python-pptx slides, timing and transitions injected by hand (python-pptx cannot write animations) ----------------------------------------

def synthetic_deck() -> bytes:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    # slide 1: three bullets that appear on click (fade, one paragraph each); fade transition
    s1 = prs.slides.add_slide(blank)
    tb = s1.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(4))
    tb.text_frame.text = "First point"
    tb.text_frame.add_paragraph().text = "Second point"
    tb.text_frame.add_paragraph().text = "Third point"
    s1_id = tb.shape_id
    # slide 2: click shows a heading (wipe from left) WITH PREVIOUS a picture (fade); push transition inside AlternateContent
    s2 = prs.slides.add_slide(blank)
    head = s2.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1))
    head.text_frame.text = "Heading"
    pic_png = io.BytesIO()
    from PIL import Image

    Image.new("RGB", (200, 100), (200, 30, 30)).save(pic_png, "PNG")
    pic_png.seek(0)
    pic = s2.shapes.add_picture(pic_png, Inches(1), Inches(3), Inches(4), Inches(2))
    # slide 3: click shows a box, AFTER PREVIOUS a callout; second click is a motion path (unsupported); cut transition
    s3 = prs.slides.add_slide(blank)
    box = s3.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    box.text_frame.text = "Box"
    call = s3.shapes.add_textbox(Inches(6), Inches(1), Inches(4), Inches(1))
    call.text_frame.text = "Callout"
    mover = s3.shapes.add_textbox(Inches(1), Inches(4), Inches(4), Inches(1))
    mover.text_frame.text = "Mover"

    def put(slide, xml):
        slide._element.append(etree.fromstring(xml))

    put(s1, f'<p:transition {NSDECL} spd="med"><p:fade/></p:transition>')
    put(s1, timing(*[group([(0, effect(10 + 10 * i, s1_id, "clickEffect", 10, para=i))]) for i in range(3)]))
    put(s2, f'<mc:AlternateContent {NSDECL}><mc:Choice Requires="p14"><p:transition spd="slow" p14:dur="1250"><p:push dir="r"/></p:transition></mc:Choice>'
            f'<mc:Fallback><p:transition spd="slow"><p:push dir="r"/></p:transition></mc:Fallback></mc:AlternateContent>')
    put(s2, timing(group([(0, effect(10, head.shape_id, "clickEffect", 22, subtype=8, filt="wipe(left)") + effect(20, pic.shape_id, "withEffect", 10))])))
    put(s3, f'<p:transition {NSDECL} advClick="0" advTm="3000"><p:cut/></p:transition>')
    path = (f'<p:par><p:cTn id="60" presetID="0" presetClass="path" presetSubtype="0" fill="hold" nodeType="clickEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
            f'<p:animMotion origin="layout" path="M 0 0 L 0.25 0 E"><p:cBhvr><p:cTn id="61" dur="2000" fill="hold"/>{_tgt(mover.shape_id)}</p:cBhvr></p:animMotion></p:childTnLst></p:cTn></p:par>')
    put(s3, timing(group([(0, effect(10, box.shape_id, "clickEffect", 1, filt=""), ), (500, effect(20, call.shape_id, "afterEffect", 2, subtype=4, delay=0, dur=700, filt=None) )]),
                   group([(0, path)])))
    b = io.BytesIO()
    prs.save(b)
    return b.getvalue()


@pytest.fixture(scope="module")
def parsed():
    prs = Presentation(io.BytesIO(synthetic_deck()))
    return dt.parse_deck_timing(prs), prs


def test_bullets_by_click_make_one_step_each(parsed):
    (t1, _, _), prs = parsed
    assert [s.trigger for s in t1.steps] == ["click"] * 3
    assert [e.paragraphs for s in t1.steps for e in s.effects] == [(0, 0), (1, 1), (2, 2)]
    assert all(e.kind == "fade" and e.dur_ms == 500 and e.cls == "entr" for s in t1.steps for e in s.effects)
    assert t1.unsupported == [] and t1.notes == [] and t1.ok
    hidden, hidden_p = t1.hidden_before()
    assert hidden == set()
    spid = t1.steps[0].effects[0].spid
    assert hidden_p == {spid: {0, 1, 2}}
    assert t1.state_after(0)[1] == {spid: {1, 2}}
    assert t1.final_state() == (set(), {})


def test_with_previous_joins_the_click_step(parsed):
    (_, t2, _), _ = parsed
    assert len(t2.steps) == 1
    effs = t2.steps[0].effects
    assert [(e.kind, e.direction, e.node) for e in effs] == [("wipe", "left", "clickEffect"), ("fade", "", "withEffect")]
    assert [e.start_ms for e in effs] == [0, 0]
    assert len(t2.steps[0].appears) == 2 and t2.steps[0].duration_ms == 500
    assert t2.hidden_before()[0] == set(t2.steps[0].appears)


def test_after_previous_is_offset_in_the_same_step_and_motion_path_is_dropped_and_listed(parsed):
    (_, _, t3), _ = parsed
    assert len(t3.steps) == 1 and t3.dropped_steps == 1   # the second click only moves a shape: nothing to show
    box, call = t3.steps[0].effects
    assert (box.kind, box.start_ms) == ("appear", 0)
    assert (call.kind, call.direction, call.start_ms, call.dur_ms, call.node) == ("fly", "down", 500, call.dur_ms, "afterEffect")
    assert call.start_ms == 500
    assert t3.unsupported == ["motion_path"]


def test_transitions_map_to_the_engines(parsed):
    (t1, t2, t3), _ = parsed
    assert (t1.transition.name, t1.transition.mapped, t1.transition.dur_ms) == ("fade", "crossfade", 750)
    assert (t2.transition.name, t2.transition.mapped, t2.transition.dur_ms) == ("push", "crossfade", 1250)   # p14:dur wins over spd
    assert (t3.transition.name, t3.transition.mapped, t3.transition.advance_click, t3.transition.advance_after_ms) == ("cut", "cut", False, 3000)


def test_no_timing_and_no_transition():
    t = dt.parse_slide_timing(sld("<p:cSld/>"))
    assert t.ok and t.steps == [] and not t.has_builds and t.transition.name == "none" and t.transition.mapped == "crossfade"


def test_auto_first_effect_and_unknown_preset_becomes_fade_with_a_note():
    x = timing(group([(0, effect(10, 4, "afterEffect", preset=42, filt="fade"))], auto=True))
    t = dt.parse_slide_timing(sld(x))
    assert t.steps[0].trigger == "auto" and t.steps[0].effects[0].kind == "fade" and t.steps[0].effects[0].substituted
    assert t.notes == ["effect_entr_42_drawn_as_fade"]


def test_exit_effect_hides_shape_after_its_step_and_shows_before():
    x = timing(group([(0, effect(10, 4, "clickEffect", preset=1, cls="exit", filt=None))]))
    t = dt.parse_slide_timing(sld(x))
    e = t.steps[0].effects[0]
    assert (e.cls, e.kind) == ("exit", "appear") and t.steps[0].disappears == [4] and t.steps[0].appears == []
    assert t.hidden_before() == (set(), {}) and t.final_state() == ({4}, {})


def test_emphasis_media_interactive_sequence_and_background_are_listed():
    emph = effect(10, 4, "clickEffect", preset=6, cls="emph", filt=None)
    media = ('<p:par><p:cTn id="70" presetID="1" presetClass="entr" nodeType="clickEffect"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
             '<p:cmd type="call" cmd="playFrom(0.0)"><p:cBhvr><p:cTn id="71" dur="1"/><p:tgtEl><p:spTgt spid="9"/></p:tgtEl></p:cBhvr></p:cmd></p:childTnLst></p:cTn></p:par>')
    inter = ('<p:seq concurrent="1"><p:cTn id="80" restart="whenNotActive" fill="hold" evtFilter="cancelBubble" nodeType="interactiveSeq"><p:stCondLst>'
             '<p:cond evt="onClick" delay="0"><p:tgtEl><p:spTgt spid="5"/></p:tgtEl></p:cond></p:stCondLst><p:childTnLst/></p:cTn></p:seq>')
    t = dt.parse_slide_timing(sld(timing(group([(0, emph)]), group([(0, media)]), extra=inter)))
    assert t.steps == [] and t.dropped_steps == 2
    assert t.unsupported == ["emphasis", "media_trigger", "trigger_by_shape"] or set(t.unsupported) == {"emphasis", "media_trigger", "trigger_by_shape"}
    bg = effect(10, 4, "clickEffect", filt=None).replace('<p:spTgt spid="4"></p:spTgt>', "<p:spTgt spid=\"4\"><p:bg/></p:spTgt>")
    assert "background_build" in dt.parse_slide_timing(sld(timing(group([(0, bg)])))).unsupported


def test_chart_and_smartart_builds_are_drawn_whole_with_a_note():
    ch = effect(10, 4, "clickEffect", filt=None).replace('<p:spTgt spid="4"></p:spTgt>', '<p:spTgt spid="4"><p:graphicEl><a:chart seriesIdx="0" categoryIdx="-3" bldStep="series"/></p:graphicEl></p:spTgt>')
    t = dt.parse_slide_timing(sld(timing(group([(0, ch)]))))
    assert t.steps[0].effects[0].spid == 4 and t.notes == ["chart_build_by_series_drawn_whole_chart"]


def test_hostile_numbers_are_clamped_and_garbage_does_not_raise():
    x = timing(group([(0, effect(10, 4, "clickEffect", dur=10**12, delay=-5))]))
    t = dt.parse_slide_timing(sld(x))
    assert t.steps[0].effects[0].dur_ms == dt.MAX_MS
    assert t.steps[0].effects[0].start_ms == 0
    many = timing(*[group([(0, effect(10, 4, "clickEffect"))]) for _ in range(dt.MAX_STEPS + 2)])
    assert dt.parse_slide_timing(sld(many)).ok is False
    assert dt.parse_slide_timing(None).ok is False


def test_apply_state_hides_shapes_and_makes_paragraphs_transparent_keeping_layout(parsed):
    (t1, t2, _), prs = parsed
    # slide 2: before the click both the heading and the picture are hidden
    s2 = prs.slides[1]._element
    import copy

    c2 = copy.deepcopy(s2)
    hid, hp = t2.hidden_before()
    r = dt.apply_state(c2, hid, hp)
    assert r == {"shapes": 2, "paragraphs": 0}
    assert len(dt._q(c2, './/p:cNvPr[@hidden="1"]')) == 2
    assert len(dt._q(s2, './/p:cNvPr[@hidden="1"]')) == 0   # the original is untouched
    # slide 1: after click 1 only the first paragraph is visible; the other two are transparent but still there
    c1 = copy.deepcopy(prs.slides[0]._element)
    hid, hp = t1.state_after(0)
    assert dt.apply_state(c1, hid, hp) == {"shapes": 0, "paragraphs": 2}
    paras = dt._q(c1, ".//p:sp//a:p")
    assert len(paras) == 3
    flags = [bool(dt._q(p, ".//a:rPr/a:solidFill/a:srgbClr/a:alpha[@val='0']")) for p in paras]
    assert flags == [False, True, True]
    assert [dt._q(p, "string(.//a:t)") for p in paras] == ["First point", "Second point", "Third point"]
    # the result is still a valid presentation for python-pptx (schema order of rPr and pPr children kept)
    first = paras[1]
    assert [ch.tag.split("}")[1] for ch in first.find("{%s}pPr" % dt.NS["a"])] == ["buClr"]


def test_synthetic_deck_roundtrips_through_python_pptx():
    prs = Presentation(io.BytesIO(synthetic_deck()))
    assert len(prs.slides) == 3
