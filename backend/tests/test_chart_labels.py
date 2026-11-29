"""R220: the labels and numbers of a hand-drawn chart never overlap and stay inside the chart (docs/CHART_LABELS_DUP_BEATS_2026-11-29.md).

Geometry only, no model, no render: every written word has a box (engine/whiteboard/hand.py `layout`), and the checks compare those boxes. The real case is scene 16 of the QA cartoon 29aecd74 (R219):
3 bars (5, 3, 1) with the labels 'runny nectar', 'water leaves', 'thick honey' in the chart rectangle the presenter's board gave it (197.6, 388.0, 531.9, 943.8): slot 111 units, the word 'nectar' 139 units
wide at the old size, the second line 75 units below the chart's box."""
import json
import os

import pytest

os.environ["WHITEBOARD_DIR"] = os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard")

from engine.scenes import ELEMENTS  # noqa: E402
from engine.whiteboard import chart_text as ct, spec  # noqa: E402

REAL = (197.55494303999996, 388.0212764986046, 531.8786928, 943.8254827200001)
WIDE = (100.0, 200.0, 1000.0, 800.0)
SMALL = (50.0, 50.0, 330.0, 360.0)
EL = ELEMENTS["whiteboard"]
FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "chart_labels", "scene16_board.json")


def chart(values, labels, rect=REAL, kind="bars"):
    return spec._chart({"id": "ch", "chart": kind, "values": values, "labels": labels}, rect, "neat", 1234)


def words_of(res):
    """(role, bar, box, size) of every written word of the chart."""
    out = []
    for blk, (ox, oy) in res["texts"]:
        for w in blk["words"]:
            x0, y0, x1, y1 = w["box"]
            out.append((blk["role"], blk["bar"], (ox + x0, oy + y0, ox + x1, oy + y1), blk["size"]))
    return out


def overlap(a, b):
    return min(a[2], b[2]) - max(a[0], b[0]) > 0.5 and min(a[3], b[3]) - max(a[1], b[1]) > 0.5


def check_geometry(res, rect, values, labels):
    x0, y0, x1, y1 = rect
    ws = words_of(res)
    # 1. inside the chart
    for role, bar, box, size in ws:
        assert x0 - 0.5 <= box[0] and box[2] <= x1 + 0.5 and y0 - 0.5 <= box[1] and box[3] <= y1 + 0.5, (role, bar, box, rect)
    # 2. no two words of different texts touch, and the words of one text do not overlap
    for i, a in enumerate(ws):
        for b in ws[i + 1:]:
            assert not overlap(a[2], b[2]), (a, b)
    # 3. neighbouring labels are at least half an em apart (they read as two labels)
    labs = [w for w in ws if w[0] == "label"]
    for a in labs:
        for b in labs:
            if b[1] == a[1] + 1:
                gap = max(b[2][0] - a[2][2], 0.0) if (a[2][3] > b[2][1] and b[2][3] > a[2][1]) else 1e9
                assert gap >= 0.45 * min(a[3], b[3]) - 1e-6, (a, b, gap)
    # 4. one label per bar, under its own bar, centred on it
    n = len(values)
    slot = (x1 - x0) / n
    per_bar = {}
    for blk, (ox, oy) in res["texts"]:
        if blk["role"] == "label":
            assert blk["bar"] not in per_bar, "two labels for one bar"
            per_bar[blk["bar"]] = (ox + blk["w"] / 2, blk)
    assert set(per_bar) <= set(range(n)) and len(per_bar) <= len([x for x in labels[:n] if x])
    for k, (cx, blk) in per_bar.items():
        assert abs(cx - (x0 + slot * (k + 0.5))) < 0.5
        assert blk["lines"] <= 2
    # 5. one shared size for all labels, never under the floor, never over the board's size
    sizes = {round(blk["size"], 3) for blk, _ in res["texts"] if blk["role"] == "label"}
    assert len(sizes) <= 1 and all(ct.HARD_FLOOR * 76.0 - 1e-6 <= s <= 96.0 for s in sizes)
    # 6. labels under the baseline, numbers above their bar
    base = float(res["strokes"][0][:, 1].mean())
    for role, bar, box, size in ws:
        if role == "label":
            assert box[1] >= base - 1.0, (box, base)
    for role, bar, box, size in [w for w in ws if w[0] == "value"]:
        top_of_bar = float(res["strokes"][1 + 3 * bar + 1][:, 1].mean())            # the bar's top stroke (a baseline, then left / top / right of each bar)
        assert box[3] <= top_of_bar + 1.0, (box, top_of_bar)


LONG_EN = ["Average yearly rainfall", "Maximum summer temperature", "Number of bees in the hive", "Honey made per season", "Visits to each flower", "Hours of sunshine", "Wax cells", "Queen"]
LONG_ES = ["Precipitación media anual", "Temperatura máxima en verano", "Número de abejas en la colmena", "Miel producida por temporada", "Visitas a cada flor", "Horas de sol", "Celdas", "Reina"]
LONG_DE = ["Durchschnittliche Niederschlagsmenge", "Höchsttemperatur im Sommer", "Anzahl der Bienen im Bienenstock", "Honigertrag pro Saison", "Besuche pro Blüte", "Sonnenstunden", "Wabenzellen", "Königin"]
CASES = [
    ("real: runny nectar / water leaves / thick honey", [5, 3, 1], ["runny nectar", "water leaves", "thick honey"], REAL),
    ("3 bars EN long", [5, 3, 1], LONG_EN[:3], REAL),
    ("3 bars ES long", [5, 3, 1], LONG_ES[:3], REAL),
    ("3 bars DE long", [5, 3, 1], LONG_DE[:3], REAL),
    ("4 bars EN", [4, 3, 2, 1], LONG_EN[:4], REAL),
    ("4 bars ES", [4, 3, 2, 1], LONG_ES[:4], REAL),
    ("4 bars DE", [4, 3, 2, 1], LONG_DE[:4], REAL),
    ("6 bars EN", [6, 5, 4, 3, 2, 1], LONG_EN[:6], REAL),
    ("6 bars ES", [6, 5, 4, 3, 2, 1], LONG_ES[:6], REAL),
    ("6 bars DE", [6, 5, 4, 3, 2, 1], LONG_DE[:6], REAL),
    ("8 bars EN", [8, 7, 6, 5, 4, 3, 2, 1], LONG_EN, REAL),
    ("8 bars ES", [8, 7, 6, 5, 4, 3, 2, 1], LONG_ES, REAL),
    ("8 bars DE", [8, 7, 6, 5, 4, 3, 2, 1], LONG_DE, REAL),
    ("8 bars DE, wide chart", [8, 7, 6, 5, 4, 3, 2, 1], LONG_DE, WIDE),
    ("6 bars ES, small chart", [6, 5, 4, 3, 2, 1], LONG_ES[:6], SMALL),
    ("2 bars", [5, 3], ["runny nectar", "thick honey"], REAL),
    ("2 bars long DE", [5, 3], LONG_DE[:2], REAL),
    ("2 bars, one long word of 28 letters", [5, 3], ["Donaudampfschifffahrtsgesell", "ab"], REAL),
    ("1 bar", [5], ["Wassertemperatur im Sommer"], REAL),
    ("1 bar, short", [5], ["honey"], REAL),
    ("big numbers, 6 bars", [1234567, 987654, 456789, 12345, 4321, 99], ["a", "b", "c", "d", "e", "f"], REAL),
    ("decimals, 6 bars", [1234.5678, 987.654321, 45.6789, 12.345, 4.321, 0.5], LONG_EN[6:] + ["x"] * 4, REAL),
    ("one empty label", [5, 3, 1], ["runny nectar", "", "thick honey"], REAL),
    ("no labels", [5, 3, 1], ["", "", ""], REAL),
    ("one word per label, 3 bars", [5, 3, 1], ["nectar", "water", "honey"], REAL),
    ("one long word", [5, 3, 1], ["Wassertemperatur", "Niederschlag", "Sonnenschein"], REAL),
]


@pytest.mark.parametrize("name,values,labels,rect", CASES, ids=[c[0] for c in CASES])
@pytest.mark.parametrize("kind", ["bars", "line"])
def test_no_text_of_a_chart_overlaps_another_or_leaves_the_chart(name, values, labels, rect, kind):
    res = chart(values, labels, rect, kind)
    if kind == "line":
        ws = words_of(res)
        assert not any(w[0] == "value" for w in ws)                  # a line has no numbers over its points
        x0, y0, x1, y1 = rect
        assert all(x0 - 0.5 <= b[0] and b[2] <= x1 + 0.5 and y0 <= b[1] and b[3] <= y1 + 0.5 for _, _, b, _ in ws)
        assert not any(overlap(a[2], b[2]) for i, a in enumerate(ws) for b in ws[i + 1:])
        return
    check_geometry(res, rect, values, labels)


def test_the_real_case_before_and_after():
    """Before: three 59-unit labels in a 111-unit slot ('nectar' 139 wide), the second lines 75 units under the chart's box. After: one size (37), two lines each, inside the box."""
    res = chart([5, 3, 1], ["runny nectar", "water leaves", "thick honey"])
    labs = [w for w in words_of(res) if w[0] == "label"]
    assert len(labs) == 6 and {w[1] for w in labs} == {0, 1, 2}                     # 3 labels of 2 words (the 6 'labels' of the report were the 6 words)
    assert max(w[2][3] for w in labs) <= REAL[3] and {round(w[3]) for w in labs} == {37}
    old_box_bottom = 860.0 + 159.0
    assert old_box_bottom > REAL[3] + 70                                            # what it was: the text block ended at 1019, 75 units below the chart
    assert res["box"] == REAL


def test_a_label_clearly_shorter_than_its_slot_is_not_touched():
    res = chart([5, 3], ["honey", "wax"], WIDE)
    lab = 0.13 * (WIDE[3] - WIDE[1])
    sizes = {round(blk["size"], 3) for blk, _ in res["texts"] if blk["role"] == "label"}
    assert sizes == {round(min(max(lab, 76.0), 96.0) * 0.9, 3)} and all(blk["lines"] == 1 for blk, _ in res["texts"])


def test_extra_labels_beyond_the_data_are_dropped_and_a_label_stays_with_its_bar():
    out = EL.sanitize({"items": [{"id": "ch", "chart": "bars", "values": [5, "x", 3, None, 1], "labels": ["a", "b", "c", "d", "e", "f", "g"], "zone": "centre", "say": "x"},
                                 {"id": "t", "write": "T", "zone": "top", "say": "t"}]})["items"]
    ch = next(i for i in out if i.get("chart"))
    assert ch["values"] == [5.0, 3.0, 1.0] and ch["labels"] == ["a", "c", "e"]      # the skipped values take their labels with them
    out = EL.sanitize({"items": [{"id": "ch", "chart": "bars", "values": [5, 3, 1], "labels": ["a", "b", "c", "d", "e", "f"], "zone": "centre", "say": "x"}, {"id": "t", "write": "T", "zone": "top", "say": "t"}]})["items"]
    assert next(i for i in out if i.get("chart"))["labels"] == ["a", "b", "c"]
    out = EL.sanitize({"items": [{"id": "ch", "chart": "bars", "values": [5, 3, 1], "labels": ["a"], "zone": "centre", "say": "x"}, {"id": "t", "write": "T", "zone": "top", "say": "t"}]})["items"]
    assert next(i for i in out if i.get("chart"))["labels"] == ["a", "", ""]


def test_a_very_long_label_is_cut_at_a_word_with_an_ellipsis_by_the_sanitizer_and_fitted_by_the_renderer():
    long = "Average yearly rainfall in the northern meadows of the valley"
    out = EL.sanitize({"items": [{"id": "ch", "chart": "bars", "values": [5, 3], "labels": [long, "x"], "zone": "centre", "say": "x"}, {"id": "t", "write": "T", "zone": "top", "say": "t"}]})["items"]
    lab = next(i for i in out if i.get("chart"))["labels"][0]
    assert len(lab) <= 29 and lab.endswith("…") and long.startswith(lab[:-1].rstrip())
    res = chart([5, 3], [lab, "x"])
    check_geometry(res, REAL, [5, 3], [lab, "x"])


def test_a_label_that_cannot_fit_is_abbreviated_with_an_ellipsis_never_overlapped():
    res = chart([5, 3, 1], ["Wassertemperatur", "Niederschlag", "Sonnenschein"])
    texts = ["".join(w["text"] for w in blk["words"]) for blk, _ in res["texts"] if blk["role"] == "label"]
    assert all(t.endswith("…") for t in texts)
    check_geometry(res, REAL, [5, 3, 1], ["x"] * 3)


def test_numbers_that_do_not_fit_become_compact_and_never_overlap():
    res = chart([1234567, 987654, 456789, 12345, 4321, 99], ["a"] * 6)
    vals = ["".join(w["text"] for w in blk["words"]) for blk, _ in res["texts"] if blk["role"] == "value"]
    assert vals and all(v[-1] in "kM" or v.isdigit() for v in vals) and "1234567" not in vals
    plain = chart([5, 3, 1], ["a", "b", "c"])
    assert ["".join(w["text"] for w in blk["words"]) for blk, _ in plain["texts"] if blk["role"] == "value"] == ["5", "3", "1"]


def test_the_chart_of_the_real_board_in_its_real_layout_has_nothing_over_its_labels():
    """The real board of scene 16, laid out the way the presenter does (668 x 700), the mark round the chart included: the mark (it fell back to an underline, no room for a loop) is under the
    labels, not through them (before: it ran through the second line of the labels), and nothing on the board collides."""
    from engine.scenes.elements import presenter as pe, whiteboard as wbe

    fx = json.load(open(FIXTURE))
    board = wbe._sanitize({"items": fx["board"]["items"]})
    rec = []
    orig = spec._chart
    spec._chart = lambda it, rect, hand, seed: (lambda r: (rec.append((rect, r)), r)[1])(orig(it, rect, hand, seed))
    try:
        _, _, _, rep = wbe.build({"items": board["items"], "cues": fx["cues"]}, fx["duration"], pe._Sub(668, 700, 0.045 * 668), 668, 700, layout_only=True)
    finally:
        spec._chart = orig
    (rect, res), = rec
    assert [round(v, 1) for v in rect] == [round(v, 1) for v in REAL]
    check_geometry(res, rect, [5, 3, 1], ["x"] * 3)
    lowest_label = max(b[3] for role, _, b, _ in words_of(res) if role == "label")
    mark = rep["boxes"]["em1_ch"]
    assert mark[1] >= lowest_label, (mark, lowest_label)                 # the mark is under the last line of the labels
    assert rep["overlaps"] == [] and rep["collisions"] == [] and rep["close_texts"] == []
