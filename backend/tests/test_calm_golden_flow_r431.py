"""R431 calm pin for the flow (diagram) scenes, recorded BEFORE the flow v2 work (owner order 3 Dec 2026): a diagram scene with no `flow_v2` prop (every timeline made before this build and every one made
with the knob `flow_v2_on` OFF) must stay byte-identical, and so must the other scenes of the same family that this work does not touch (flowchart, built-in timeline, steps, sequence, funnel, versus).

Same pattern as tests/test_calm_golden_text_scenes_r424.py: invented deterministic content (the Silk Road empires of the owner's QA video among it), the real `Renderer`, the SHA-256 of every frame
(tests/fixtures/calm_golden_flow_r431.json); where this machine's Pillow/numpy differ from the recording stack the TOLERANT perceptual hash is compared, so the pin is never skipped.
To re-record on purpose (only when calm may change, with the owner's say): `python -m tests.test_calm_golden_flow_r431 --write` (from backend/).
Re-recorded 4 Dec 2026 for R528 (owner's OK on the R522 plan, item 2): 33 diagram frames of 15 cases changed (no numbers without order, the short-word guard on every diagram, size from the
frame, the hub as hero; docs/DIAGRAMS_SMALL_FIXES_R528.md); every other frame is byte-identical.
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "calm_golden_flow_r431.json")
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from tests.test_calm_golden_r341 import renderer, timeline, env_tag   # noqa: E402
from tests.test_calm_golden_text_scenes_r424 import _ahash, _dist   # noqa: E402

ASPECTS = ("16:9", "9:16", "1:1")


def _chain(title, labels, style=None, accent=None, edge_labels=None, **kw):
    ids = ["n%d" % i for i in range(len(labels))]
    nodes = [{"id": i, "label": l} for i, l in zip(ids, labels)]
    edges = [[ids[k], ids[k + 1]] + ([edge_labels[k]] if edge_labels and edge_labels[k] else []) for k in range(len(ids) - 1)]
    p = {"title": title, "nodes": nodes, "edges": edges}
    if style:
        p["style"] = style
    if accent:
        p["accent"] = accent
    p.update(kw)
    return p


def diagram_props():
    from engine.plan import sanitize_props
    s = lambda p: sanitize_props("diagram", p)   # noqa: E731  (as the plan step cleans them)
    silk = ["Han", "Kushan", "Parthia", "Rome's eastern provinces", "Venice"]
    hub = {"title": "One source, many users", "nodes": [{"id": "core", "label": "Open data"}] + [{"id": "u%d" % i, "label": l} for i, l in enumerate(["Cities", "Farmers", "Schools", "Start-ups"])],
           "edges": [["core", "u%d" % i] for i in range(4)]}
    branch = {"title": "Divide and rule", "nodes": [{"id": "rule", "label": "Colonial rule"}, {"id": "a", "label": "Tribal identity A"}, {"id": "b", "label": "Tribal identity B"}],
              "edges": [["rule", "a", "sorted"], ["rule", "b", "sorted"], ["a", "b", "played against"]]}
    return [
        ("silk_pills", s(_chain("Empires along the Silk Road", silk, "pills"))),
        ("silk_cards", s(_chain("Empires along the Silk Road", silk, "cards", "teal"))),
        ("cause_cards_edges", s(_chain("How a drought becomes a famine", ["Rain fails", "Crops wither", "Prices rise", "Families go hungry"], "cards", "amber", ["then", "so", "and"]))),
        ("ladder4", s(_chain("Four steps up", ["Learn", "Practise", "Ship", "Teach"], "ladder", "emerald"))),
        ("stack4", s(_chain("Layers of the web", ["Browser", "Network", "Server", "Database"], "stack", "indigo"))),
        ("two_nodes", s(_chain("Cause and effect", ["Pressure", "Heat"], "cards", "coral", ["makes"]))),
        ("eight_snake", s(_chain("A long pipeline", ["Collect", "Clean", "Label", "Train", "Test", "Review", "Ship", "Monitor"], "pills", "violet"))),
        ("long_labels", s(_chain("Long words", ["Industrialisation of manufacturing", "Telecommunications infrastructure", "Internationalisation"], "cards", "rose"))),
        ("hub", s(hub)),
        ("branch", s(branch)),
    ]


def other_props():
    from engine.scenes import registry
    registry.load_all()
    el = registry.ELEMENTS
    s = lambda n, i=0: ("el:" + n, el[n].sanitize(dict(el[n].samples[i])))   # noqa: E731
    out = [s("flowchart"), s("sequence"), s("funnel"), s("versus"), s("steps")]
    out.append(("timeline", {"title": "How we learned about them", "events": [{"date": "1915", "label": "General relativity"}, {"date": "1971", "label": "Cygnus X-1"}, {"date": "2019", "label": "First image"}]}))
    return out


def cases():
    out = []
    for aspect in ASPECTS:
        a = aspect.replace(":", "x")
        for name, props in diagram_props():
            out.append(("diagram_%s_%s" % (name, a), aspect, [("diagram", props, 6.0, [])], [0.5, 2.0, 5.0]))
    for aspect in ("16:9", "9:16"):
        a = aspect.replace(":", "x")
        for name, props in other_props():
            typ = name.replace("el:", "")
            out.append(("%s_%s" % (typ, a), aspect, [(typ, props, 6.0, [])], [0.5, 4.5]))
    return out


def frame_records(case) -> dict:
    cid, aspect, scenes, ts = case
    from engine.renderer import release_caches
    release_caches()
    r = renderer(timeline(aspect, scenes))
    out = {}
    for t in ts:
        im = r.frame_at(t)
        out["%s@%.2f" % (cid, t)] = {"sha": hashlib.sha256(im.tobytes()).hexdigest(), "ph": _ahash(im)}
    return out


def all_records() -> dict:
    out = {}
    for c in cases():
        out.update(frame_records(c))
    return out


def test_flow_scenes_are_byte_identical_without_the_flow_v2_prop():
    gold = json.load(open(FIXTURE))
    got = all_records()
    assert set(got) == set(gold["frames"]), "the pinned case list changed"
    exact = gold["env"] == env_tag()
    bad = []
    for k, rec in got.items():
        g = gold["frames"][k]
        if exact:
            if rec["sha"] != g["sha"]:
                bad.append(k)
        else:   # another rendering stack: a frame may differ in anti-aliasing, never in structure or colour
            bits, col = _dist(rec["ph"], g["ph"])
            if bits > 6 or col > 6:
                bad.append("%s (bits %d, colour %d)" % (k, bits, col))
    assert not bad, "the calm look of the flow scenes changed for: %s" % ", ".join(bad)


if __name__ == "__main__":
    if "--write" in sys.argv:
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        json.dump({"env": env_tag(), "frames": all_records()}, open(FIXTURE, "w"), indent=0, sort_keys=True)
        print("wrote", FIXTURE)
