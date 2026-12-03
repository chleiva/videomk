"""R464 (docs/QA_DEFECTS4_R464.md): the offline replay of the R457 live Apollo 11 QA video (bd3c0885, docs/QA_VERIFY_R457.md) from what that run saved (tests/fixtures/qa_r457/apollo_r457.json: its plan, its as-built
timeline, the seven candidate pools, and the grey signatures of the pictures it stored). No network, no model, no speech, no render service: USD 0. It reuses the replay of R451 (scripts/qa_replay_r451.py) on this fixture.

  timeline(plan)         the real timeline builder on a plan with the live word timings: on the saved plan and the code before R464 it IS the live timeline, scene for scene
  Beats(...).run()       the real beat step on the saved pools. Every download is a picture of the size the source states (a strip stays a strip), with its own pattern; the two scans of the crew portrait are the real
                         pictures, 96 pixels wide (fixture `thumbs`). The reviewer is a STAND-IN (no model): it repeats the live choice when that picture is in the group it is shown; else, for a gallery shot, the first
                         picture whose title names the shot's person; else nothing. With `also=True` it also names, as the real reviewer may since R464, the next picture of the group found for the same question as
                         its choice. What the replay proves is what the CODE does around the reviewer, not what the model will say.
  stats(tl)              the numbers of docs/QA_VERIFY_R457.md: picture scenes, sharp seconds, files, the longest stretch without a picture, the second the first picture comes

Run: python backend/scripts/qa_replay_r464.py            (prints the before / after table)
"""
import base64
import contextlib
import copy
import hashlib
import io
import json
import os
import random
import sys
from typing import Any, Dict, Iterator, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from PIL import Image  # noqa: E402

import qa_replay_r451 as R  # noqa: E402
from engine import qa_defects_r451 as q51, query_rewrite as qr, stock  # noqa: E402

FIXTURE = os.path.join(HERE, "..", "tests", "fixtures", "qa_r457", "apollo_r457.json")


def load() -> Dict[str, Any]:
    return json.load(open(FIXTURE))


def _sizes(fx: Dict[str, Any]) -> Dict[str, Any]:
    return {c["full_url"]: c for p in fx["pools"].values() for c in p["candidates"] if c.get("full_url")}


def jpeg_for(fx: Dict[str, Any]):
    """url -> the bytes the replay "downloads": the source's shape, 1920 on the long side at most, a pattern of its own (two files never look alike); a real small picture where the fixture has one."""
    by_url = _sizes(fx)

    def make(url: str) -> bytes:
        c = by_url.get(str(url)) or {}
        w, h = int(c.get("width") or 1920), int(c.get("height") or 1080)
        s = min(1.0, 1920.0 / max(w, h))
        w, h = max(8, round(w * s)), max(8, round(h * s))
        real = (fx.get("thumbs") or {}).get(stock.candidate_key(c)) if c else None
        if real:
            im = Image.open(io.BytesIO(base64.b64decode(real))).convert("RGB").resize((w, h), Image.BILINEAR)
        else:
            rnd = random.Random(hashlib.sha1(str(url).encode()).hexdigest())
            small = Image.new("L", (16, 9))
            small.putdata([rnd.randrange(256) for _ in range(16 * 9)])
            im = small.resize((w, h), Image.BILINEAR).convert("RGB")
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        return b.getvalue()

    return make


def timeline(plan: Dict[str, Any], fx: Optional[Dict[str, Any]] = None, knobs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return R.timeline(plan, fx or load(), knobs)


class Beats(R.Beats):
    """The beat step on the R457 pools (see the module text)."""

    def __init__(self, fx: Optional[Dict[str, Any]] = None, review: Any = None, also: bool = False):
        fx = fx or load()
        self.also = also
        super().__init__(fx, review or self.live_first)

    def live_first(self, slot: str, group: List[Dict[str, Any]], live: Dict[str, str], query: str) -> Optional[int]:
        pick = next((i for i, c in enumerate(group) if stock.candidate_key(c) == live["chosen"]), None)
        if pick is None and "g" in slot[8:]:
            terms = [e.text for e in qr.entities(query, "", "", generic_last=True)]
            pick = next((i for i, c in enumerate(group) if q51.names_subject(terms, f"{c.get('alt') or ''} {c.get('id') or ''}")), None)
        if pick is not None and self.also:
            nxt = next((c for k, c in enumerate(group) if k != pick and c.get("entity") and c.get("entity") == group[pick].get("entity")), None)
            if nxt is not None:
                nxt["_also"] = True
        return pick

    @contextlib.contextmanager
    def patched(self) -> Iterator[None]:
        old = R.jpeg_for
        R.jpeg_for = jpeg_for(self.fx)
        try:
            with super().patched():
                yield
        finally:
            R.jpeg_for = old


def stats(tl: Dict[str, Any]) -> Dict[str, Any]:
    st = R.stats(tl)
    first = next((round(float(sc["start"]), 1) for sc in tl["scenes"] if sc["type"] in R.SHARP), None)
    return {**st, "first_picture_s": first, "types": [sc["type"] for sc in tl["scenes"]],
            "credits": [str((sc.get("props") or {}).get("credit") or "|".join((sc.get("props") or {}).get("credits") or [])) for sc in tl["scenes"]]}


def rows(fx: Optional[Dict[str, Any]] = None) -> List[Any]:
    fx = fx or load()
    return [("live R457 (as built)", stats(fx["timeline"])),
            ("saved plan, this code's timeline (the pictures the live run chose)", stats(timeline(copy.deepcopy(fx["plan"]), fx))),
            ("saved pools, this code's beat step and timeline, reviewer as live (no second pictures named)", stats(timeline(Beats(fx).run(), fx))),
            ("saved pools, this code's beat step and timeline, reviewer also names a second picture", stats(timeline(Beats(fx, also=True).run(), fx)))]


def main() -> None:
    for name, s in rows():
        print(name)
        for k, v in s.items():
            print("   ", k, v)


if __name__ == "__main__":
    main()
