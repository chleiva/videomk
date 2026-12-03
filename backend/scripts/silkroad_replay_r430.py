"""R430: replay the owner's Silk Road QA video OFFLINE (no network, no model, USD 0) through the real planner post-passes, the real map step and the real timeline builder, before and after the fixes.

Data: backend/tests/fixtures/silkroad_r430/silkroad_video.json (the saved plan, timeline and S0 trace of QA video "The Silk Road: From Xi'an to Venice", sanitised: no word timings, no audio keys).
Run: python backend/scripts/silkroad_replay_r430.py [--json]  (from the repository root; the repo's venv). What it cannot replay: the reviewer (paid, a model) and the live search APIs.
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import ai_knobs  # noqa: E402
from engine import plan as plan_mod, query_rewrite as qr, scene_checks_r430 as checks, timeline as timeline_mod  # noqa: E402
from engine.scenes.elements import _resolve as R, maps  # noqa: E402
from engine.scenes.registry import PrepareCtx  # noqa: E402

FIX = os.path.join(HERE, "..", "tests", "fixtures", "silkroad_r430", "silkroad_video.json")
KNOBS_QA = {"media_invariant_on": True, "text_backdrops_on": True, "maps_v2_on": True, "visual_style_on": True, "sourcing_v2_on": True}


def load():
    return json.load(open(FIX))


def _offline_wikidata_blocked():
    def boom(*a, **k):
        raise R.ResolveError("Wikidata is not called in a replay")
    R._http_json = boom


def prepare_maps(plan, *, fixed):
    """The beat step's map preparation for every map beat, with Wikidata blocked (the QA answer was 'ambiguous' for Xi'an and the Hexi Corridor). fixed=False: the code of main before R430 is
    reproduced by what QA stored (element_failed); fixed=True: the real `maps.prepare` runs."""
    for b in plan["beats"]:
        if b["scene"]["type"] != "map":
            continue
        media = b.setdefault("media", {})
        if not fixed:
            media["element_failed"] = True
            media.pop("element", None)
            continue
        try:
            ctx = PrepareCtx(video_id="replay", beat_id=b["id"], narration=b["narration"], duration=float(media.get("duration") or 8.0), sources=[], language="en", region=None, media_items=[], frame={}, video_assets=[])
            patch = maps.prepare(dict(b["scene"]["props"]), ctx)
            media["element"], media["element_failed"] = patch, False
        except Exception as e:  # noqa: BLE001
            media["element_failed"] = True
            media["error"] = "%s: %s" % (type(e).__name__, e)


def build(plan):
    infos = timeline_mod.beat_info_from_plan(plan)
    return timeline_mod.build_timeline(plan, infos, video_id="replay", width=1920, height=1080)


def summarize(tl):
    rows = []
    assets = set()
    backdrop_assets = []
    for sc in tl["scenes"]:
        p = sc.get("props") or {}
        bd = p.get("backdrop") or {}
        if sc["type"] == "image" and p.get("asset"):
            assets.add(p["asset"])
        if bd.get("kind") == "photo":
            assets.add(bd["asset"])
            backdrop_assets.append(bd["asset"])
        rows.append({"type": sc["type"], "title": str(p.get("title") or p.get("alt") or "")[:40], "backdrop": bd.get("kind") or "", "dur": round(float(sc["duration"]), 1)})
    kinds = {}
    for r in rows:
        kinds[r["backdrop"] or "-"] = kinds.get(r["backdrop"] or "-", 0) + 1
    return {"scenes": rows, "distinct_pictures": len(assets), "photo_backdrops": len(backdrop_assets), "backdrop_kinds": kinds,
            "maps": sum(1 for r in rows if r["type"] == "map"), "sharp_pictures": sum(1 for r in rows if r["type"] == "image"),
            "text_cards": sum(1 for r in rows if r["type"] in ("title", "timeline", "diagram"))}


def main():
    _offline_wikidata_blocked()
    data = load()
    base_plan = data["plan"]
    report = {}

    # BEFORE: main as it was on QA (every knob of the video on, the saved plan, both maps failed)
    ai_knobs.set({k: v for k, v in KNOBS_QA.items() if k != "sourcing_v2_on"})   # (the R430 backdrop policy rides on sourcing_v2_on: without it the timeline is the one QA built)
    before = copy.deepcopy(base_plan)
    prepare_maps(before, fixed=False)
    report["before"] = summarize(build(before))

    # AFTER, step by step
    ai_knobs.set(KNOBS_QA)
    after = copy.deepcopy(base_plan)
    s1 = checks.settle(after["beats"], short=False, route=True)
    report["scene_checks"] = s1
    report["beat_types_after"] = [b["scene"]["type"] for b in after["beats"]]
    prepare_maps(after, fixed=True)
    report["maps_failed_after"] = [b["id"] for b in after["beats"] if (b.get("media") or {}).get("element_failed")]
    # the dhow: the reviewer of R430 would call a hotel's dhow in Dubai an illustration (a replay cannot ask it): shown both ways
    for label, kind in (("after_dhow_exact", None), ("after_dhow_illustrative", "illustrative")):
        plan = copy.deepcopy(after)
        for b in plan["beats"]:
            if b["scene"]["type"] == "image" and (b.get("media") or {}).get("asset"):
                if kind:
                    b["media"]["pic_kind"] = kind
        report[label] = summarize(build(plan))

    # queries and expected beats
    qs = {}
    for b in base_plan["beats"]:
        if b["scene"]["type"] == "image":
            p = b["scene"]["props"]
            ents = qr.entities(p["image_query"], p.get("alt", ""), b["narration"])
            qs[b["id"]] = {"before": qr.variants(p["image_query"], p.get("alt", ""), b["narration"]), "after": qr.variants(p["image_query"], p.get("alt", ""), b["narration"], broaden=True),
                           "wiki_broader": qr.broader(ents[0]) if ents else []}
    report["queries"] = qs
    ai_knobs.set({})
    n_off = plan_mod.expected_beats(1.0)
    ai_knobs.set({"sourcing_v2_on": True})
    report["expected_beats_60s"] = {"before": n_off, "after": plan_mod.expected_beats(1.0)}
    ai_knobs.set({})
    return report


if __name__ == "__main__":
    rep = main()
    if "--json" in sys.argv:
        print(json.dumps(rep, indent=1))
    else:
        for k, v in rep.items():
            print("==", k)
            print(json.dumps(v, indent=1) if not isinstance(v, dict) or "scenes" not in v else json.dumps({kk: vv for kk, vv in v.items() if kk != "scenes"}, indent=1))
            if isinstance(v, dict) and "scenes" in v:
                for r in v["scenes"]:
                    print("   ", r)
