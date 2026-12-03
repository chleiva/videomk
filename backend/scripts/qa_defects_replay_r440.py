"""R440: replay the two R438 QA videos (Silk Road, Apollo 11) OFFLINE (no network, no model, USD 0) through the real timeline builder, before and after the defect fixes.

Data: backend/tests/fixtures/qa_r438/{silkroad,apollo}_r438.json (the saved plans, timelines and S0 traces, sanitised). "Before" is the timeline QA stored; "after" is the same plan built by the code of this branch with the
knobs the video was made with. What a replay cannot show: the pictures a new search would find (paid reviewer, live APIs) and the planner's new density and pacing lines (a model): see docs/QA_DEFECTS_R440.md.
Run: python backend/scripts/qa_defects_replay_r440.py [--json]   (from the repository root, the repo's venv).
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from common import ai_knobs  # noqa: E402
from engine import flow_pick, qa_defects_r440 as qd, query_rewrite as qr, text_contrast as tcn, timeline as timeline_mod  # noqa: E402
from engine.theme import THEMES  # noqa: E402

FIX = os.path.join(HERE, "..", "tests", "fixtures", "qa_r438")


def load(name):
    return json.load(open(os.path.join(FIX, f"{name}_r438.json")))


def rebuild(plan):
    plan = copy.deepcopy(plan)
    ai_knobs.set(plan["ai"])
    return timeline_mod.build_timeline(plan, timeline_mod.beat_info_from_plan(plan), video_id="replay", width=1920, height=1080)


def sharp_at(scenes):
    out = {}
    for i, sc in enumerate(scenes):
        p = sc["props"]
        if sc["type"] in ("image", "clip") and p.get("asset"):
            out.setdefault(p["asset"], []).append(i)
        for a in p.get("assets") or []:
            out.setdefault(a, []).append(i)
    return out


def backdrops(tl):
    sharp = sharp_at(tl["scenes"])
    rows, near, repeat, prev = [], 0, 0, None
    for i, sc in enumerate(tl["scenes"]):
        bd = sc["props"].get("backdrop") or {}
        if bd.get("kind") in ("photo", "clip"):
            a = bd["asset"]
            d = min([abs(i - k) for k in sharp.get(a, [])] or [99])
            near += 1 if d <= 1 else 0
            repeat += 1 if prev == (i - 1, a) else 0
            prev = (i, a)
            rows.append((sc["id"], sc["type"], a.split("/")[-1][:18], d))
    return {"photo_backdrops": len(rows), "next_to_own_sharp_scene": near, "same_picture_two_in_a_row": repeat, "rows": rows}


def notices(tl):
    out = []
    for sc in tl["scenes"]:
        p = sc["props"]
        if p.get("pic_kind") == "illustrative":
            lt = (p.get("overlay") or {}).get("lt") or {}
            out.append({"id": sc["id"], "label": lt.get("a"), "notice": lt.get("b")})
    return out


def chapters(tl):
    starts = {c["start"]: c["title"] for c in tl.get("chapters", [])}
    out = []
    for sc in tl["scenes"]:
        ch = (sc["props"].get("overlay") or {}).get("ch")
        if ch:
            out.append({"id": sc["id"], "type": sc["type"], "n": ch["n"], "start_s": round(sc["start"], 1)})
    return {"chapter_starts_s": sorted(round(float(k), 1) for k in starts), "headers": out}


def guard(plan):
    topic = (str(plan.get("title") or "") + ". " + str(plan.get("description") or ""))[:400]
    out = []
    for b in plan["beats"]:
        led = (b.get("media") or {}).get("ledger")
        if not led or b["scene"]["type"] not in ("image", "clip"):
            continue
        p = b["scene"]["props"]
        why = qd.mismatch(" ".join([str(p.get("image_query") or p.get("clip_query") or ""), str(p.get("alt") or ""), b.get("narration", "")]), qd.candidate_text({"alt": led.get("title"), "id": led.get("id")}), topic)
        if why:
            out.append({"id": b["id"], "title": str(led.get("title"))[:60], "why": why})
    return out


def main(as_json=False):
    res = {}
    for name in ("silkroad", "apollo"):
        d = load(name)
        before = d["timeline"]
        after = rebuild(d["plan"])
        r = {"backdrops_before": backdrops(before), "backdrops_after": backdrops(after), "illustrative_notices_before": notices(before), "illustrative_notices_after": notices(after),
             "chapters_before": chapters(before), "chapters_after": chapters(after), "guard_would_demote": guard(d["plan"]),
             "pacing_before": qd.pacing(before["scenes"]), "pacing_after": after.get("media_pacing"),
             "picture_scenes": {"before": sum(1 for s in before["scenes"] if s["type"] in ("image", "clip", "gallery")), "scenes": len(before["scenes"])}}
        flows = [(s["id"], s["props"]) for s in after["scenes"] if s["type"] == "diagram"]
        r["flows"] = [{"id": i, "stack": (flow_pick.features(p) or {}).get("stack"), "icons_after": [n.get("icon") for n in p.get("nodes", [])]} for i, p in flows]
        marked = [(b["id"], b["scene"]["props"]) for b in d["plan"]["beats"] if b["scene"]["type"] == "diagram"]
        r["flows_before_icons"] = [{"id": i, "icons": [n.get("icon") for n in p.get("nodes", [])]} for i, p in marked]
        ledger_titles = [str((b.get("media") or {}).get("ledger", {}).get("title") or "") for b in d["plan"]["beats"]]
        r["markup_titles_before"] = sum(1 for t in ledger_titles if "<" in t)
        r["markup_titles_after"] = sum(1 for t in ledger_titles if "<" in qd.clean_text(t))
        res[name] = r
    ap = load("apollo")["plan"]
    b = ap["beats"][3]
    q, a, n = b["scene"]["props"]["image_query"], b["scene"]["props"]["alt"], b["narration"]
    topic = ap["title"] + ". " + ap["description"]
    res["lost_apollo_beat"] = {"variants_before": qr.variants(q, a, n, broaden=True) if False else qr.variants(q, a, n), "variants_after": qr.variants(q, a, n, broaden=True), "related": qr.related_phrases(q, a, n, topic)}
    th = THEMES["paper"]
    chip = {}
    for k, worst in (("pale map", (235, 240, 252)), ("snow", (240, 244, 248)), ("dark photo", (20, 20, 30))):
        before = tcn.chip_states(tcn._mix(worst, th.caption_bg, th.caption_bg[3] / 255.0), th.caption_text, th.accent2, 0.5)
        p = tcn.solve_chip(worst, th.caption_bg, th.caption_bg[3] / 255.0, th.caption_text, th.accent2)
        after = tcn.chip_states(tcn._mix(worst, th.caption_bg, p.chip_a), th.caption_text, p.current, p.up_alpha)
        chip[k] = {"chip_alpha": [round(th.caption_bg[3] / 255.0, 2), p.chip_a], "spoken": [round(before[0], 1), round(after[0], 1)], "current": [round(before[1], 1), round(after[1], 1)], "upcoming": [round(before[2], 1), round(after[2], 1)]}
    res["caption_chip_paper_theme_before_after"] = chip
    if as_json:
        print(json.dumps(res, indent=1, default=str))
    else:
        for k, v in res.items():
            print("==", k)
            print(json.dumps(v, indent=1, default=str)[:3500])
    return res


if __name__ == "__main__":
    main("--json" in sys.argv)
