"""The stages in order, for one video. Every stage writes its result under the run directory; a stage whose result is already there is skipped (a re-run or a redrive never pays twice).

  probe -> audio -> scenes -> mosaics (per window) -> speech to text (guarded) -> timeline pass per window (guarded) -> selection pass (guarded) -> validators -> cut list -> render
Paid steps (speech to text, the two model passes) call ledger.guard() first. The model calls are recorded under <run>/llm/ and can be replayed with replay_llm (no AWS, no cost).
"""
import glob
import json
import math
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from lv import cutlist, frames, media, passes, scenes as lvscenes, stt as lvstt
from lv.ledger import CapExceeded, Ledger


def _j(path: str) -> Any:
    with open(path) as f:
        return json.load(f)


def _w(path: str, obj: Any) -> None:
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)


def recording_llm(base: Callable[..., Tuple[str, Dict[str, Any]]], run_dir: str) -> Callable[..., Tuple[str, Dict[str, Any]]]:
    os.makedirs(os.path.join(run_dir, "llm"), exist_ok=True)

    def call(system: str, user: str, **kw: Any) -> Tuple[str, Dict[str, Any]]:
        text, meta = base(system, user, **kw)
        n = len(glob.glob(os.path.join(run_dir, "llm", "*.json")))
        _w(os.path.join(run_dir, "llm", f"{n:02d}.json"), {"system": system, "user": user, "images": len(kw.get("images") or []), "model": kw.get("model"), "effort": kw.get("effort"), "text": text, "meta": meta})
        return text, meta
    return call


def replay_llm(run_dir: str) -> Callable[..., Tuple[str, Dict[str, Any]]]:
    """Returns the recorded replies in order (the saved model outputs of an earlier live run)."""
    files = sorted(glob.glob(os.path.join(run_dir, "llm", "*.json")))
    it = iter(files)

    def call(system: str, user: str, **kw: Any) -> Tuple[str, Dict[str, Any]]:
        rec = _j(next(it))
        return rec["text"], rec["meta"]
    return call


def estimate(info: Dict[str, Any]) -> Dict[str, Any]:
    """What a run on this file is expected to cost, before anything is paid (design numbers; replaced by the measured ones in the slice-1 doc)."""
    dur = info["duration_s"]
    n_windows = len(media.window_plan(dur))
    frames_n = int(frames.FRAMES_PER_MIN_MAX * dur / 60.0)
    mosaics = max(1, math.ceil(frames_n / (frames.COLS * frames.ROWS)))
    from common import model_roles
    from engine import llm
    model, _ = model_roles.lv_model_and_effort("lv_timeline")
    tl = llm.estimate_cost(model, int(dur * 12) + mosaics * passes.IMG_TOKENS_EST + 800, 1500 * n_windows)
    sel = llm.estimate_cost(model, 3000, 800)
    stt = lvstt.estimate_cost(dur) if info.get("has_audio") else 0.0
    return {"transcribe_usd": stt, "timeline_usd": round(tl, 4), "selection_usd": round(sel, 4), "total_usd": round(stt + tl + sel, 4), "windows": n_windows, "mosaics_max": mosaics}


def run(src: str, out_dir: str, prompt: str = "", target_s: Optional[float] = None, *, stt: Any = None, llm_call: Optional[Callable[..., Tuple[str, Dict[str, Any]]]] = None,
        ledger: Optional[Ledger] = None, language: Optional[str] = None, do_render: bool = True, log: Callable[[str], None] = print) -> Dict[str, Any]:
    os.makedirs(out_dir, exist_ok=True)
    ledger = ledger or Ledger()
    result: Dict[str, Any] = {"source": os.path.basename(src), "prompt": prompt, "stages": {}}

    def save_ledger() -> None:
        ledger.save(os.path.join(out_dir, "ledger.json"))

    try:
        p = os.path.join(out_dir, "facts.json")
        with ledger.timed("probe"):
            info = _j(p) if os.path.exists(p) else media.probe(src)
        _w(p, info)
        dur = float(info["duration_s"])
        if not info.get("has_video") or dur <= 0:
            raise ValueError("no video track")
        result["facts"] = info
        log(f"probe: {dur:.1f} s, {info.get('width')}x{info.get('height')} {info.get('fps'):.1f} fps, audio={info['has_audio']}, vfr={info.get('vfr')}")

        # --- deterministic, free: scenes
        p = os.path.join(out_dir, "scenes.json")
        with ledger.timed("scenes"):
            sc = _j(p) if os.path.exists(p) else lvscenes.detect(src, dur)
        _w(p, sc)
        scenes_list = sc["scenes"]
        log(f"scenes: {len(scenes_list)} scenes, {len(sc['cuts'])} cuts, fallback chunks {sc['fallback_chunks']}")

        # --- speech to text (paid)
        tpath = os.path.join(out_dir, "transcript.json")
        tr: Dict[str, Any] = {"segments": [], "language": None, "degraded": False}
        if info["has_audio"]:
            if os.path.exists(tpath):
                tr = _j(tpath)
            else:
                audio = os.path.join(out_dir, "audio.flac")
                with ledger.timed("audio"):
                    ok = media.extract_audio(src, audio)
                if ok and stt is not None:
                    ledger.guard("transcribe", lvstt.estimate_cost(dur))
                    try:
                        tr = stt.transcribe(audio, language=language, speakers=True, duration_s=dur)
                        ledger.add_transcribe("transcribe", tr["billed_seconds"], tr["cost_usd"], provider=tr.get("provider"), words=tr.get("words"), speakers=tr.get("speakers"), language=tr.get("language"), provider_wall_s=tr.get("wall_s"))
                        ledger.stages["transcribe"] = tr.get("wall_s", 0.0)
                    except lvstt.SttError as e:
                        tr = {"segments": [], "language": None, "degraded": True, "error": str(e)[:200]}
                        log(f"speech to text failed ({e}); continuing from pictures only")
                else:
                    tr = {"segments": [], "language": None, "degraded": True, "error": "no audio extracted or no stt"}
                _w(tpath, tr)
        segments = tr.get("segments") or []
        log(f"transcript: {len(segments)} segments, {tr.get('speakers')} speakers, language {tr.get('language')}")

        # --- windows: mosaics + timeline
        wins = media.window_plan(dur)
        parts: List[Dict[str, Any]] = []
        mdir = os.path.join(out_dir, "mosaics")
        os.makedirs(mdir, exist_ok=True)
        for wi, (t0, t1) in enumerate(wins):
            wp = os.path.join(out_dir, f"timeline_w{wi}.json")
            if os.path.exists(wp):
                parts.append(_j(wp))
                continue
            with ledger.timed("mosaics"):
                pk = frames.sample_and_pack(src, scenes_list, dur, span=(t0, t1))
            moz = pk["mosaics"]
            for m in moz:
                with open(os.path.join(mdir, f"w{wi}_m{m['index']}.jpg"), "wb") as f:
                    f.write(m["jpeg"])
            log(f"window {wi} [{t0:g},{t1:g}]: {len(pk['samples'])} frames ({pk['dropped']} dropped) in {len(moz)} mosaics")
            _w(os.path.join(mdir, f"w{wi}.json"), {"samples": pk["samples"], "mosaics": [{k: v for k, v in m.items() if k != "jpeg"} for m in moz]})
            tl = passes.timeline_pass((t0, t1), segments, scenes_list, moz, ledger, wish=prompt, llm_call=llm_call)
            _w(wp, tl)
            parts.append(tl)
        entries = passes.merge_windows(parts)
        timeline = {"schema": "vmk.timeline.slice1", "duration_s": dur, "language": (parts[0]["language"] if parts else ""), "degraded": bool(tr.get("degraded")), "entries": entries}
        _w(os.path.join(out_dir, "timeline.json"), timeline)
        result["timeline_entries"] = len(entries)
        log(f"timeline: {len(entries)} entries")

        # --- selection
        sp = os.path.join(out_dir, "selection_raw.json")
        if os.path.exists(sp):
            sel = _j(sp)
        else:
            sel = passes.selection_pass(entries, dur, ledger, prompt=prompt, target_s=target_s, llm_call=llm_call)
            _w(sp, sel)
        with ledger.timed("validate"):
            val = cutlist.validate_selection(sel["segments"], dur, sel["target_s"], cuts=[c["t"] for c in sc["cuts"]], speech=segments, mode=sel["mode"])
            cl = cutlist.build_cut_list(val["segments"], dur)
        selection = {"schema": "vmk.selection.slice1", "mode": sel["mode"], "prompt": sel["prompt"], "target_s": sel["target_s"], "segments": val["segments"], "total_s": val["total_s"], "notes": val["notes"] + ([sel["notes"]] if sel.get("notes") else [])}
        _w(os.path.join(out_dir, "selection.json"), selection)
        _w(os.path.join(out_dir, "cut_list.json"), cl)
        result["selection"] = {"segments": len(val["segments"]), "total_s": val["total_s"], "target_s": sel["target_s"]}
        log(f"selection: {len(val['segments'])} segments, {val['total_s']:g} s (target {sel['target_s'] or 'none'})")

        # --- render
        if do_render and cl:
            out = os.path.join(out_dir, "final.mp4")
            with ledger.timed("render"):
                chk = cutlist.render(src, cl, out, info)
            _w(os.path.join(out_dir, "final_check.json"), chk)
            result["final"] = chk
            log(f"render: {chk['duration_s']} s (expected {chk['expected_s']}), a/v delta {chk['av_sync_delta_s']}, ok={chk['ok']}")
        result["ok"] = True
    except CapExceeded as e:
        result.update(ok=False, aborted="cost_cap", error=str(e))
        log(f"STOPPED: {e}")
    finally:
        save_ledger()
        result["ledger"] = {k: v for k, v in ledger.summary().items() if k != "entries"}
        _w(os.path.join(out_dir, "run.json"), result)
    return result
