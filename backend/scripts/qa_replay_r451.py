"""R451 (docs/QA_DEFECTS3_R451.md): the offline replay of the R449 live Apollo 11 QA video (173d98c2, docs/QA_VERIFY_R449.md) from what that run saved: its plan, its as-built timeline and the candidate pools its
searches stored (tests/fixtures/qa_r449/apollo_r449.json). No network, no model, no speech, no render service: USD 0.

  timeline(plan)        the real timeline builder on a plan, with the word timings of the live timeline and the lengths of a first render (60 s asked): on the saved plan and the code of R449 it IS the live timeline
  Beats(...).run(plan)  the real beat step (`beat_handler.make_photo` / `make_gallery`, the sourcing waterfall, the guard) for every picture beat, fed from the saved pools instead of the web: the Commons group, the
                        NASA group, the related group, Openverse and Unsplash are the pool's candidates of that source in the pool's own order. The reviewer is a STAND-IN (no model): it takes the picture the LIVE
                        reviewer took for that beat (the plan's `chosen`) with the live verdict (exact, or only an illustration: the plan's `pic_kind`), and rejects a group that does not show it. A gallery shot
                        takes the first picture whose own title names the shot's person, else the live choice. What it proves is what the CODE does around the reviewer, not what the model will say.
  stats(tl)             the numbers of docs/QA_VERIFY_R449.md for a timeline: picture scenes, sharp seconds, distinct files, repeats, the longest stretch without a picture

Run: python backend/scripts/qa_replay_r451.py            (prints the before / after table)
"""
import contextlib
import copy
import hashlib
import io
import json
import os
import sys
from typing import Any, Dict, Iterator, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

from PIL import Image  # noqa: E402

from common import ai_knobs  # noqa: E402
from engine import media_trace, qa_defects_r451 as q51, query_rewrite as qr, stock, timeline as T  # noqa: E402
from engine.handlers import beat_handler  # noqa: E402

FIXTURE = os.path.join(HERE, "..", "tests", "fixtures", "qa_r449", "apollo_r449.json")
SHARP = ("image", "gallery", "clip", "photo_frame", "photo_collage")


def load() -> Dict[str, Any]:
    return json.load(open(FIXTURE))


def jpeg_for(url: str) -> bytes:
    """A small picture whose bytes depend on the address: the same file fetched twice has the same content hash, two files never do (the beat step names a stored picture by that hash)."""
    h = hashlib.sha1(str(url).encode()).digest()
    b = io.BytesIO()
    Image.new("RGB", (1920, 1080), (40 + h[0] % 160, 40 + h[1] % 160, 40 + h[2] % 160)).save(b, "JPEG")
    return b.getvalue()


def infos_of(plan: Dict[str, Any], live: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The beats' media as the timeline step reads them, with the word timings the live video measured (they live in S3; the live timeline carries them in scene time)."""
    infos = T.beat_info_from_plan(plan)
    by = {s["id"]: s for s in live["scenes"]}
    for b, info in zip(plan["beats"], infos):
        sc = by.get(b["id"])
        if sc:
            lead = float(sc["narration_offset"])
            info["words"] = [[w, round(s - lead, 3), round(e - lead, 3)] for w, s, e in sc["words"]]
    return infos


def timeline(plan: Dict[str, Any], fx: Optional[Dict[str, Any]] = None, knobs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    fx = fx or load()
    ai_knobs.set(plan["ai"] if knobs is None else knobs)
    return T.build_timeline(plan, infos_of(plan, fx["timeline"]), video_id=fx["video_id"], width=1920, height=1080, min_seconds=60.0, fit_seconds=60.0)


class Beats:
    """The beat step of the live video on its saved pools (see the module text). `review(slot, group, live_key, live_kind)` may replace the stand-in reviewer."""

    def __init__(self, fx: Optional[Dict[str, Any]] = None, review: Any = None):
        self.fx = fx or load()
        self.review = review or self.stand_in
        self.shown: List[Any] = []
        self.stored: Dict[str, Any] = {}
        self._undo: List[Any] = []

    # -- what the live reviewer did, per search slot
    def live_of(self, slot: str) -> Dict[str, str]:
        for b in self.fx["plan"]["beats"]:
            m = b.get("media") or {}
            if b["id"] == slot:
                return {"chosen": str(m.get("chosen") or ""), "kind": str(m.get("pic_kind") or "")}
            for k, g in enumerate(m.get("gallery") or []):
                if f"{b['id']}g{k}" == slot:
                    return {"chosen": str(g.get("chosen") or ""), "kind": str(g.get("pic_kind") or "")}
        return {"chosen": "", "kind": ""}

    @staticmethod
    def stand_in(slot: str, group: List[Dict[str, Any]], live: Dict[str, str], query: str) -> Optional[int]:
        if "g" in slot[8:]:   # a gallery shot: the first picture whose own title names the shot's person
            terms = [e.text for e in qr.entities(query, "", "", generic_last=True)]
            for i, c in enumerate(group):
                if q51.names_subject(terms, f"{c.get('alt') or ''} {c.get('id') or ''}"):
                    return i
        for i, c in enumerate(group):
            if stock.candidate_key(c) == live["chosen"]:
                return i
        return None

    def _groups(self, slot: str) -> Dict[str, List[Dict[str, Any]]]:
        pool = [dict(c) for c in self.fx["pools"][slot]["candidates"]]
        first_nasa = next((i for i, c in enumerate(pool) if c["provider"] == "nasa"), len(pool))
        last_nasa = max([i for i, c in enumerate(pool) if c["provider"] == "nasa"] or [-1])
        wiki = [c for c in pool[:first_nasa] if c["provider"] == "wikimedia"]
        for c in wiki:
            if str(c.get("entity") or "").startswith("Apollo 11 "):   # the mission's own Commons files (engine/wiki_media.mission_files marks them; the stored pool keeps only the question they answered)
                c["mission"] = True
        return {"wiki": wiki, "archive": [c for c in pool if c["provider"] == "nasa"], "related": [c for c in pool[last_nasa + 1:] if c["provider"] == "wikimedia"],
                "openverse": [c for c in pool if c["provider"] == "openverse"], "unsplash": [c for c in pool if c["provider"] == "unsplash"]}

    @contextlib.contextmanager
    def patched(self) -> Iterator[None]:
        saved: List[Any] = []

        def put(obj: Any, name: str, value: Any) -> None:
            saved.append((obj, name, getattr(obj, name)))
            setattr(obj, name, value)

        slot_of: Dict[str, str] = {}   # query -> slot (every query of this plan is asked once)
        for slot, p in self.fx["pools"].items():
            slot_of[p["query"]] = slot
        orig = stock.scout_reviewed

        def wrapped(query: str, narration: str, alt: str = "", **kw: Any) -> Any:
            slot = slot_of[query]
            groups = self._groups(slot)
            live = self.live_of(slot)

            def rev(group: List[Dict[str, Any]], narration: str, alt: str, q: str, **_kw: Any) -> Any:
                self.shown.append((slot, [stock.candidate_key(c) for c in group]))
                i = self.review(slot, group, live, q)
                if i is None:
                    return None, "stand-in: the live choice is not in this group", 0.0, []
                took_live = stock.candidate_key(group[i]) == live["chosen"]
                group[i]["_verdict"] = {"fit": "illustrative" if took_live and live["kind"] == "illustrative" else "exact", "kind": "photo"}
                return i, "stand-in", 0.0, list(range(len(group)))

            put(stock, "_wiki_group", lambda *a, **k: [dict(c) for c in groups["wiki"]])
            put(stock, "_archive_group", lambda *a, **k: [dict(c) for c in groups["archive"]])
            put(stock, "_related_group", lambda *a, **k: [dict(c) for c in groups["related"]])
            put(stock, "openverse_search", lambda *a, **k: [dict(c) for c in groups["openverse"]])
            put(stock, "unsplash_search", lambda *a, **k: [dict(c) for c in groups["unsplash"]])
            kw.update(fetch_json_fn=lambda *a, **k: {}, fetch_bytes_fn=lambda u, **k: jpeg_for(u), review=rev)
            try:
                return orig(query, narration, alt, **kw)
            finally:
                for _ in range(5):
                    obj, name, value = saved.pop()
                    setattr(obj, name, value)

        put(stock, "scout_reviewed", wrapped)
        put(stock, "track_download", lambda *a, **k: True)
        put(beat_handler, "get_secret_param", lambda *a, **k: "")
        put(beat_handler.catalog_pick.catalog, "enabled", lambda: False)
        put(beat_handler.clip_config, "flag", lambda: False)
        put(beat_handler.awsio, "prefix", lambda vid: f"generation/v2/{vid}/")
        put(beat_handler.awsio, "put_bytes", lambda k, b, *a, **kw: self.stored.__setitem__(k, b))
        put(beat_handler.awsio, "put_json", lambda k, d, *a, **kw: self.stored.__setitem__(k, d))
        put(beat_handler.costs, "add_cost", lambda *a, **k: None)
        try:
            yield
        finally:
            while saved:
                obj, name, value = saved.pop()
                setattr(obj, name, value)

    def beat(self, plan: Dict[str, Any], beat_id: str, knobs: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """The media the beat step writes for one picture beat (the gallery's shots run one after the other here: the worker threads of the real step share nothing but the trace)."""
        ai_knobs.set(plan["ai"] if knobs is None else knobs)
        beat = next(b for b in plan["beats"] if b["id"] == beat_id)
        with self.patched():
            media_trace.begin()
            if beat["scene"]["type"] == "gallery":
                import concurrent.futures as cf

                class Serial:   # the same code path, one shot at a time (the patches above are not thread-safe)
                    def __init__(self, *a: Any, **k: Any) -> None:
                        pass

                    def __enter__(self) -> "Serial":
                        return self

                    def __exit__(self, *a: Any) -> None:
                        return None

                    def map(self, fn: Any, it: Any) -> Any:
                        return [fn(x) for x in it]

                real = cf.ThreadPoolExecutor
                cf.ThreadPoolExecutor = Serial   # type: ignore[misc,assignment]
                try:
                    out = beat_handler.make_gallery(plan, beat, self.fx["video_id"], "cost_usd")
                finally:
                    cf.ThreadPoolExecutor = real   # type: ignore[misc]
            else:
                out = beat_handler.make_photo(plan, beat, self.fx["video_id"], "cost_usd")
            out["search"] = media_trace.end(bool(out.get("asset") or any(g.get("asset") for g in out.get("gallery") or [])))
        return out

    def run(self, plan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """A copy of the plan whose picture beats carry the media THIS code picks from the saved pools (speech and word timings stay the live ones)."""
        plan = copy.deepcopy(plan or self.fx["plan"])
        for b in plan["beats"]:
            if b["scene"]["type"] in ("image", "gallery"):
                keep = {k: v for k, v in (b.get("media") or {}).items() if k in ("tts_hash", "audio_key", "duration", "voice", "register", "words_key")}
                b["media"] = {**keep, **self.beat(plan, b["id"])}
        return plan


def stats(tl: Dict[str, Any]) -> Dict[str, Any]:
    """Picture scenes, sharp seconds, the files shown sharp and how often, the seconds the most-shown file is sharp in the first 20.4 s (the R449 finding: 14.5 s), and the blurred backdrops that repeat a file shown sharp in
    the two scenes before."""
    scenes = tl["scenes"]
    uses: Dict[str, List[int]] = {}
    secs: Dict[str, float] = {}
    for i, sc in enumerate(scenes):
        p = sc.get("props") or {}
        files = [p.get("asset")] if sc["type"] in ("image", "clip", "photo_frame") else list(p.get("assets") or []) if sc["type"] in ("gallery", "photo_collage") else []
        cuts = list(p.get("cuts") or []) + [float(sc["duration"])]
        for k, a in enumerate(f for f in files if f):
            f = q51.ident(a)
            uses.setdefault(f, []).append(i)
            end = min(float(sc["start"]) + float(sc["duration"]), 20.4)
            start = float(sc["start"]) + (float(cuts[k]) if len(files) > 1 and k < len(cuts) else 0.0)
            stop = float(sc["start"]) + (float(cuts[k + 1]) if len(files) > 1 and k + 1 < len(cuts) else float(sc["duration"]))
            secs[f] = secs.get(f, 0.0) + max(0.0, min(stop, end) - min(start, end))
    pic = [sc for sc in scenes if sc["type"] in SHARP]
    bad_bd = []
    for i, sc in enumerate(scenes):
        bd = (sc.get("props") or {}).get("backdrop")
        if isinstance(bd, dict) and bd.get("kind") == "photo" and any(0 < i - k <= 2 for k in uses.get(q51.ident(bd.get("asset")), [])):
            bad_bd.append(sc["id"])
    run = best = 0.0
    for sc in scenes:
        run = 0.0 if sc["type"] in SHARP or sc["type"] == "map" else run + float(sc["duration"])
        best = max(best, run)
    return {"scenes": len(scenes), "picture_scenes": len(pic), "sharp_s": round(sum(float(s["duration"]) for s in pic), 1), "files": len(uses),
            "repeats": {f: len(v) for f, v in uses.items() if len(v) > 1}, "top_file_first_20s": round(max(secs.values() or [0.0]), 1), "backdrop_after_sharp": bad_bd, "longest_gap_s": round(best, 1),
            "notices": sum(1 for sc in scenes if "Illustrative" in json.dumps((sc.get("props") or {}).get("overlay") or {})), "labels": [str(((sc.get("props") or {}).get("overlay") or {}).get("lt", {}).get("a") or "") for sc in scenes]}


def main() -> None:
    fx = load()
    rows = [("live R449 (as built)", stats(fx["timeline"])), ("saved plan, this code's timeline", stats(timeline(copy.deepcopy(fx["plan"]), fx))), ("saved pools, this code's beat step and timeline", stats(timeline(Beats(fx).run(), fx)))]
    for name, s in rows:
        print(name)
        for k, v in s.items():
            print("   ", k, v)


if __name__ == "__main__":
    main()
