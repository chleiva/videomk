#!/usr/bin/env python3
"""R235: render the diagram text-fit cases as stills with the project's own renderer (local, no paid call).

  python scripts/r235_text_fit_stills.py --tag before|after [--out docs/media/r235] [--only owner,five,german]

Writes <out>/<tag>_<case>_<aspect>.jpg (half size, JPEG, under about 300 KB each). `before` uses the props the old sanitizer produced (labels cut at 26 and
edge labels at 22 characters); `after` uses the props the sanitizer produces now.
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "backend"))
sys.path.insert(0, os.path.join(HERE, "..", "backend", "lambdas"))

CASES = {
    "owner": {"type": "diagram", "props": {"title": "Metropole and colony", "style": "cards", "accent": "amber", "emphasis": 0,
              "nodes": [{"id": "metropole", "label": "Metropole (homeland)", "icon": "crown"}, {"id": "colony", "label": "Colony, kept separate", "icon": "flag"},
                        {"id": "interests", "label": "Colony's interests come second"}],
              "edges": [["metropole", "colony", "rule"], ["colony", "interests", "interests"]]}},
    "five": {"type": "diagram", "props": {"title": "How a law is made", "style": "cards", "accent": "indigo", "emphasis": 2,
             "nodes": [{"id": "a", "label": "Citizens petition their local representative", "icon": "users"}, {"id": "b", "label": "Committee drafts and amends the bill", "icon": "building"},
                       {"id": "c", "label": "Both chambers debate and vote on the final text", "icon": "scale"},
                       {"id": "d", "label": "The head of state signs it into law"}, {"id": "e", "label": "Courts interpret and enforce the new law", "icon": "shield"}],
             "edges": [["a", "b", "lobbying and hearings"], ["b", "c", "report"], ["c", "d", "passed by majority"], ["d", "e", "in force"]]}},
    "german": {"type": "diagram", "props": {"title": "Von der Idee zum Gesetz", "style": "cards", "accent": "teal", "emphasis": 1,
               "nodes": [{"id": "a", "label": "Bundesverfassungsgerichtsentscheidung", "icon": "scale"}, {"id": "b", "label": "Gesetzgebungsverfahren und Ausschussberatungen", "icon": "building"},
                         {"id": "c", "label": "Verbraucherschutzverordnung tritt in Kraft"}],
               "edges": [["a", "b", "Verfassungsbeschwerde"], ["b", "c", "Inkrafttreten"]]}},
}


def old_cut(case):
    """What the old sanitizer (engine/plan.py before R235) made of the case: node labels at 26 characters, edge labels at 22."""
    import copy
    p = copy.deepcopy(case["props"])
    for n in p["nodes"]:
        n["label"] = n["label"][:26].strip()
    for e in p["edges"]:
        if len(e) > 2:
            e[2] = e[2][:22].strip()
    return p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, choices=["before", "after"])
    ap.add_argument("--out", default=os.path.join(HERE, "..", "docs", "media", "r235"))
    ap.add_argument("--only", default="")
    ap.add_argument("--lt", type=float, default=7.0)
    a = ap.parse_args()
    from tests.element_utils import render
    from engine import plan as plan_mod
    os.makedirs(a.out, exist_ok=True)
    for name, case in CASES.items():
        if a.only and name not in a.only.split(","):
            continue
        props = old_cut(case) if a.tag == "before" else plan_mod.sanitize_props("diagram", case["props"])
        for aspect in ("16:9", "9:16", "1:1"):
            img = render("diagram", props, a.lt, 8.0, "midnight", captions=False, draft=True, aspect=aspect)
            path = os.path.join(a.out, f"{a.tag}_{name}_{aspect.replace(':', 'x')}.jpg")
            img.convert("RGB").save(path, "JPEG", quality=84, optimize=True)
            print(path, img.size, os.path.getsize(path))


if __name__ == "__main__":
    main()
