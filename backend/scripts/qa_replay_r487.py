"""R487 (docs/QA_DEFECTS5_R487.md): the offline replay of the R464 live Apollo 11 QA video (6ed8337e, docs/QA_VERIFY_R464.md) from what that run saved (tests/fixtures/qa_r464/apollo_r464.json: its plan, its as-built
timeline and the nine candidate pools). No network, no model, no speech, no render service: USD 0. It reuses the replays of R451 and R464 on this fixture.

  timeline(plan)         the real timeline builder on a plan with the live word timings
  Beats(...).run()       the real beat step on the saved pools, as in scripts/qa_replay_r464.py. The reviewer is a STAND-IN (no model): it repeats the live choice when that picture is in the group it is shown, with
                         the live verdict: a SECOND choice where the live trace says `picked_second` (the launch picture, the Kennedy picture), exact otherwise; a gallery shot whose live choice is not in the group
                         takes the first picture whose title names the shot's person. With `also=True` it also names the next picture found for the same question as its choice, as the real reviewer may. What the
                         replay proves is what the CODE does around the reviewer, not what the model will say.
  stats(tl)              picture scenes, sharp seconds, files, repeats, the second the first picture comes, the longest stretch without a picture, the labels
  build_fixture(dir)     how the fixture was made from the saved run (plan_r1.json, timeline_r1.json, cands/*.json), trimmed to the fields the code reads

Run: python backend/scripts/qa_replay_r487.py            (prints the before / after table)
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

FIXTURE = os.path.join(HERE, "..", "tests", "fixtures", "qa_r464", "apollo_r464.json")
_CAND = ("provider", "id", "alt", "creator", "entity", "full_url", "width", "height", "landing_url", "license", "license_url", "rank", "desc")
NOTE = ("R464 live QA video 6ed8337e (docs/QA_VERIFY_R464.md): the saved plan, the as-built timeline and the candidate pools the live search stored (cands_*.json, trimmed to the fields the code reads). No account "
        "data. Not from the live run: the two captions the live plan kept (`media.caption`) are also written on their pool candidates as `desc` (the stored pools keep no captions). The signatures (`sig`) are the "
        "live run's own.")


def build_fixture(src: str) -> Dict[str, Any]:
    plan = json.load(open(os.path.join(src, "v2", "s3", "plan_r1.json")))
    tl = json.load(open(os.path.join(src, "v2", "s3", "timeline_r1.json")))
    caps = {}
    for b in plan["beats"]:
        m = b.get("media") or {}
        if m.get("caption") and m.get("chosen"):
            caps[m["chosen"]] = m["caption"]
    pools: Dict[str, Any] = {}
    for f in sorted(os.listdir(os.path.join(src, "cands"))):
        p = json.load(open(os.path.join(src, "cands", f)))
        cands = []
        for c in p["candidates"]:
            c2 = {k: c[k] for k in _CAND if c.get(k) not in (None, "")}
            cap = caps.get(f"{c['provider']}:{c['id']}")
            if cap:
                c2["desc"] = cap
            cands.append(c2)
        pools[f[len("cands_"):-len(".json")]] = {"query": p["query"], "candidates": cands}
    return {"video_id": tl["video_id"], "note": NOTE, "plan": plan, "timeline": tl, "pools": pools}


def load() -> Dict[str, Any]:
    return json.load(open(FIXTURE))


def timeline(plan: Dict[str, Any], fx: Optional[Dict[str, Any]] = None, knobs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return R.timeline(plan, fx or load(), knobs)


class Beats(R4.Beats):
    """The beat step on the R464 pools (see the module text)."""

    def __init__(self, fx: Optional[Dict[str, Any]] = None, review: Any = None, also: bool = False):
        super().__init__(fx or load(), review, also)

    def live_first(self, slot: str, group: List[Dict[str, Any]], live: Dict[str, str], query: str) -> Optional[int]:
        if not any(R4.stock.candidate_key(c) == live["chosen"] for p in [self.fx["pools"][slot]] for c in p["candidates"]):
            return super().live_first(slot, group, live, query)
        pick = next((i for i, c in enumerate(group) if R4.stock.candidate_key(c) == live["chosen"]), None)   # every live choice of this run is in its pool: the stand-in takes that picture and no other
        if pick is not None and self.also:
            nxt = next((c for k, c in enumerate(group) if k != pick and c.get("entity") and c.get("entity") == group[pick].get("entity")), None)
            if nxt is not None:
                nxt["_also"] = True
        return pick

    def live_of(self, slot: str) -> Dict[str, str]:
        live = super().live_of(slot)
        for b in self.fx["plan"]["beats"]:
            if b["id"] == slot and (((b.get("media") or {}).get("search") or {}).get("src") or {}).get("review", {}).get("out") == "picked_second":
                live["kind"] = "illustrative"   # the live reviewer called it a second choice (the code decides by itself whether it is a genuine picture of the mission and needs no notice)
        return live


def stats(tl: Dict[str, Any]) -> Dict[str, Any]:
    st = R4.stats(tl)
    by = {}
    for sc in tl["scenes"]:
        lt = ((sc.get("props") or {}).get("overlay") or {}).get("lt") or {}
        by[sc["id"]] = " / ".join(x for x in (str(lt.get("a") or ""), str(lt.get("b") or "")) if x)
    return {**st, "straps": [by[sc["id"]] for sc in tl["scenes"]], "spares_shown": [sc["id"] for sc in tl["scenes"] if (sc.get("props") or {}).get("spare_of")],
            "titles": [str((sc.get("props") or {}).get("title") or "") for sc in tl["scenes"] if sc["type"] == "title"]}


def spares_of(plan: Dict[str, Any]) -> Dict[str, str]:
    return {b["id"]: str(((b.get("media") or {}).get("spare") or {}).get("chosen") or "") for b in plan["beats"] if (b.get("media") or {}).get("spare")}


def rows(fx: Optional[Dict[str, Any]] = None) -> List[Any]:
    fx = fx or load()
    as_live, with_also = Beats(fx).run(), Beats(fx, also=True).run()
    return [("live R464 (as built)", stats(fx["timeline"]), {}),
            ("saved plan, this code's timeline (the pictures the live run chose; the saved plan holds no spare)", stats(timeline(copy.deepcopy(fx["plan"]), fx)), {}),
            ("saved pools, this code's beat step and timeline, reviewer as live (names no second picture)", stats(timeline(as_live, fx)), spares_of(as_live)),
            ("saved pools, this code's beat step and timeline, reviewer also names a second picture", stats(timeline(with_also, fx)), spares_of(with_also))]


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
