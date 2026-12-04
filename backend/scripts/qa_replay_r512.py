"""R512 (docs/QA_DEFECTS7_R512.md): the offline replay of the R510 live Silk Road QA video (85cce69e, docs/QA_VERIFY_R510.md, video B) from what that run saved
(tests/fixtures/qa_r510/silkroad_r510.json: its plan, its as-built timeline and the seven candidate pools). No network, no model, no speech, no render service: USD 0. It reuses the replay of R492
(and through it R451, R464 and R487) on this fixture.

  timeline(plan)         the real timeline builder on a plan with the live word timings
  Beats(...).run()       the real beat step on the saved pools; the reviewer is a STAND-IN (no model) that repeats the live choice and turns down a group that does not hold it. What the replay proves is
                         what the CODE does around the reviewer, not what the model will say
  stats(tl)              the R492 numbers (picture scenes, sharp seconds, the first picture, the longest stretch without one, the straps, the gallery, the maps, the sync report)
  build_fixture(dir)     how the fixture was made from the saved run (s3/plan_r1.json, s3/timeline_r1.json, cands/*.json), trimmed to the fields the code reads

Run: python backend/scripts/qa_replay_r512.py            (prints the before / after table)
"""
import copy
import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

import qa_replay_r487 as R7  # noqa: E402
import qa_replay_r492 as R2  # noqa: E402

FIXTURE = os.path.join(HERE, "..", "tests", "fixtures", "qa_r510", "silkroad_r510.json")
NOTE = ("R510 live QA video 85cce69e (docs/QA_VERIFY_R510.md, video B): the saved plan, the as-built timeline (with the sync record the timeline step added) and the candidate pools the live search "
        "stored (cands_*.json, trimmed to the fields the code reads). No account data. The signatures (`sig`) are the live run's own.")


def build_fixture(src: str) -> Dict[str, Any]:
    plan = json.load(open(os.path.join(src, "s3", "plan_r1.json")))
    tl = json.load(open(os.path.join(src, "s3", "timeline_r1.json")))
    pools: Dict[str, Any] = {}
    for f in sorted(os.listdir(os.path.join(src, "cands"))):
        p = json.load(open(os.path.join(src, "cands", f)))
        pools[f[len("cands_"):-len(".json")]] = {"query": p["query"], "candidates": [{k: c[k] for k in R7._CAND if c.get(k) not in (None, "")} for c in p["candidates"]]}   # noqa: SLF001
    return {"video_id": tl["video_id"], "note": NOTE, "plan": plan, "timeline": tl, "pools": pools}


def load() -> Dict[str, Any]:
    return json.load(open(FIXTURE))


def timeline(plan: Dict[str, Any], fx: Optional[Dict[str, Any]] = None, knobs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return R2.timeline(plan, fx or load(), knobs)


class Beats(R2.Beats):
    """The beat step on the R510 pools (the gallery's shots are found by their question, as in R492)."""

    def __init__(self, fx: Optional[Dict[str, Any]] = None, review: Any = None, also: bool = False):
        super().__init__(fx or load(), review, also)


def stats(tl: Dict[str, Any]) -> Dict[str, Any]:
    st = R2.stats(tl)
    st["shots"] = [{"id": sc["id"], "assets": [os.path.basename(str(a)) for a in (sc.get("props") or {}).get("assets") or []]} for sc in tl["scenes"] if sc["type"] == "gallery"]
    return st


def rows(fx: Optional[Dict[str, Any]] = None) -> List[Any]:
    fx = fx or load()
    as_live = Beats(fx).run()
    return [("live R510 (as built)", stats(fx["timeline"]), {}),
            ("saved plan, this code's timeline (the pictures the live run stored)", stats(timeline(copy.deepcopy(fx["plan"]), fx)), R7.spares_of(fx["plan"])),
            ("saved pools, this code's beat step, map step and timeline, reviewer as live", stats(timeline(R2.remap(as_live), fx)), R7.spares_of(as_live))]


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
