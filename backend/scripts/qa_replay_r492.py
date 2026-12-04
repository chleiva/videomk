"""R492 (docs/QA_DEFECTS6_R492.md): the offline replay of the R490 live Silk Road QA video (5b8125c7, docs/QA_VERIFY_R490.md) from what that run saved (tests/fixtures/qa_r490/silkroad_r490.json: its plan, its as-built
timeline and the seven candidate pools). No network, no model, no speech, no render service: USD 0. It reuses the replays of R451, R464 and R487 on this fixture.

  timeline(plan)         the real timeline builder on a plan with the live word timings
  Beats(...).run()       the real beat step on the saved pools. The reviewer is a STAND-IN (no model): it repeats the live choice with the live verdict and rejects a group that does not hold it (the two gallery
                         shots the live reviewer turned down stay turned down). With `also=True` it also names what the live reviewer named beside its choice: the second Colosseum photograph the live plan stored
                         as the gallery's spare, and, for the Hagia Sophia shot, the next picture of the same source (the live run downloaded a second Hagia Sophia picture as a spare and did not keep it; which
                         candidate it was is not saved). What the replay proves is what the CODE does around the reviewer, not what the model will say.
  remap(plan)            the map beats prepared again by the real `prepare` of the map element, offline (the Wikidata lookup is refused): what a fresh run stores for them
  stats(tl)              picture scenes, sharp seconds, the first picture, the longest stretch without one, the straps, the gallery, the maps (stops, caption, the share of the drawn route over land) and the
                         sync report of engine/sync.py
  build_fixture(dir)     how the fixture was made from the saved run (v1/s3/plan_r1.json, v1/s3/timeline_r1.json, cands/*.json), trimmed to the fields the code reads

Run: python backend/scripts/qa_replay_r492.py            (prints the before / after table)
"""
import copy
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import qa_replay_r451 as R  # noqa: E402
import qa_replay_r464 as R4  # noqa: E402
import qa_replay_r487 as R7  # noqa: E402

FIXTURE = os.path.join(HERE, "..", "tests", "fixtures", "qa_r490", "silkroad_r490.json")
NOTE = ("R490 live QA video 5b8125c7 (docs/QA_VERIFY_R490.md): the saved plan, the as-built timeline (with the sync record the timeline step added) and the candidate pools the live search stored "
        "(cands_*.json, trimmed to the fields the code reads). No account data. The signatures (`sig`) are the live run's own.")


def build_fixture(src: str) -> Dict[str, Any]:
    plan = json.load(open(os.path.join(src, "v1", "s3", "plan_r1.json")))
    tl = json.load(open(os.path.join(src, "v1", "s3", "timeline_r1.json")))
    pools: Dict[str, Any] = {}
    for f in sorted(os.listdir(os.path.join(src, "cands"))):
        p = json.load(open(os.path.join(src, "cands", f)))
        pools[f[len("cands_"):-len(".json")]] = {"query": p["query"], "candidates": [{k: c[k] for k in R7._CAND if c.get(k) not in (None, "")} for c in p["candidates"]]}   # noqa: SLF001
    return {"video_id": tl["video_id"], "note": NOTE, "plan": plan, "timeline": tl, "pools": pools}


def load() -> Dict[str, Any]:
    return json.load(open(FIXTURE))


def timeline(plan: Dict[str, Any], fx: Optional[Dict[str, Any]] = None, knobs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return R.timeline(plan, fx or load(), knobs)


class Beats(R4.Beats):
    """The beat step on the R490 pools (see the module text)."""

    def __init__(self, fx: Optional[Dict[str, Any]] = None, review: Any = None, also: bool = False):
        super().__init__(fx or load(), review, also)

    def live_of(self, slot: str) -> Dict[str, str]:
        query = self.fx["pools"][slot]["query"]
        for b in self.fx["plan"]["beats"]:
            m = b.get("media") or {}
            if b["id"] == slot:
                return {"chosen": str(m.get("chosen") or ""), "kind": str(m.get("pic_kind") or "")}
            if slot.startswith(b["id"] + "g"):   # the live gallery kept two of four shots: a shot is found by its question, not by its place
                g = next((g for g in m.get("gallery") or [] if g.get("query") == query), None)
                return {"chosen": str((g or {}).get("chosen") or ""), "kind": str((g or {}).get("pic_kind") or "")}
        return {"chosen": "", "kind": ""}

    def live_first(self, slot: str, group: List[Dict[str, Any]], live: Dict[str, str], query: str) -> Optional[int]:
        pick = next((i for i, c in enumerate(group) if live["chosen"] and R4.stock.candidate_key(c) == live["chosen"]), None)
        if pick is not None and self.also:
            spare = {str(((b.get("media") or {}).get("spare") or {}).get("chosen") or "") for b in self.fx["plan"]["beats"]} - {""}
            nxt = next((c for k, c in enumerate(group) if k != pick and R4.stock.candidate_key(c) in spare), None)
            if nxt is None and "g" in slot[8:]:
                nxt = next((c for k, c in enumerate(group) if k > pick and c.get("provider") == group[pick].get("provider")), None)
            if nxt is not None:
                nxt["_also"] = True
        return pick


def remap(plan: Dict[str, Any]) -> Dict[str, Any]:
    """A copy of the plan whose map beats carry what THIS code's `prepare` stores for them, offline."""
    from common import ai_knobs
    from engine.scenes.elements import _resolve as RS, maps
    from engine.scenes.registry import PrepareCtx

    plan = copy.deepcopy(plan)
    ai_knobs.set(plan["ai"])
    old = RS.wikidata_lookup

    def refuse(name: str, *a: Any, **k: Any) -> Any:
        raise RS.NotFound(name)

    RS.wikidata_lookup = refuse
    try:
        for b in plan["beats"]:
            if b["scene"]["type"] == "map":
                try:
                    ctx = PrepareCtx.__new__(PrepareCtx)
                    b["media"]["element"] = maps.prepare(dict(b["scene"]["props"]), ctx)
                except RS.ResolveError:
                    b["media"].pop("element", None)
                    b["media"]["element_failed"] = True
    finally:
        RS.wikidata_lookup = old
    return plan


def map_stats(tl: Dict[str, Any]) -> List[Dict[str, Any]]:
    from engine.scenes.elements import _searoute as SR

    out = []
    for sc in tl["scenes"]:
        if sc["type"] != "map":
            continue
        p = sc["props"]
        res = p.get("resolved") or {}
        pts = [(res[f"point|{s}"]["lon"], res[f"point|{s}"]["lat"]) for s in p.get("stops") or [] if f"point|{s}" in res]
        sea = p.get("sea") or [None] * max(0, len(pts) - 1)
        over = []
        for k, (a, b) in enumerate(zip(pts, pts[1:])):
            leg = sea[k] if k < len(sea) else None
            over.append(round(SR.land_share(leg), 2) if isinstance(leg, list) else "arc" if leg == "arc" else round(SR.crosses_land(a, b), 2))
        out.append({"id": sc["id"], "stops": list(p.get("stops") or []), "caption": p.get("caption"), "cues": p.get("cues"), "legs_over_land": over})
    return out


def stats(tl: Dict[str, Any]) -> Dict[str, Any]:
    from engine import sync

    st = R7.stats(tl)
    rep = sync.report(tl)
    gal = [{"id": sc["id"], "shots": len(sc["props"].get("assets") or []), "cuts": sc["props"].get("cuts"), "labels": [x.get("a") for x in sc["props"].get("labels") or []]} for sc in tl["scenes"] if sc["type"] == "gallery"]
    return {**{k: st[k] for k in ("scenes", "picture_scenes", "sharp_s", "files", "repeats", "first_picture_s", "longest_gap_s", "types", "straps", "spares_shown", "titles")},
            "gallery": gal, "backdrops": [(sc["id"], bd.get("kind"), os.path.basename(str(bd.get("asset") or ""))) for sc in tl["scenes"] for bd in [(sc.get("props") or {}).get("backdrop")] if isinstance(bd, dict)],
            "maps": map_stats(tl), "sync": {k: rep[k] for k in ("items", "anchored", "early", "late", "mean_abs_delta", "ok")},
            "sync_rows": [(r["item"], r["cue"], r["mention"], r["delta"]) for r in rep["rows"] if r["type"] == "map"],
            "media_pacing": tl.get("media_pacing"), "media_meaning": tl.get("media_meaning"), "maps_route": [{k: v for k, v in m.items()} for m in tl.get("maps_route") or []]}


def rows(fx: Optional[Dict[str, Any]] = None) -> List[Any]:
    fx = fx or load()
    as_live, with_also = Beats(fx).run(), Beats(fx, also=True).run()
    return [("live R490 (as built)", stats(fx["timeline"]), {}),
            ("saved plan, this code's timeline (the pictures and the spare the live run stored)", stats(timeline(copy.deepcopy(fx["plan"]), fx)), R7.spares_of(fx["plan"])),
            ("saved pools, this code's beat step, map step and timeline, reviewer as live (names no second picture)", stats(timeline(remap(as_live), fx)), R7.spares_of(as_live)),
            ("saved pools, this code's beat step, map step and timeline, reviewer also names the second pictures", stats(timeline(remap(with_also), fx)), R7.spares_of(with_also))]


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--build":
        os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
        json.dump(build_fixture(sys.argv[2]), open(FIXTURE, "w"), ensure_ascii=False, separators=(",", ":"))
        print("wrote", FIXTURE, os.path.getsize(FIXTURE))
        return
    for name, s, spares in rows():
        print(name)
        for k, v in s.items():
            print("   ", k, v)
        if spares:
            print("    spares stored", spares)


if __name__ == "__main__":
    main()
