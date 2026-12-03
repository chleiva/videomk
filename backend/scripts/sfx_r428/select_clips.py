#!/usr/bin/env python3
"""R428: the quality filter. From the candidates (6,000+) to the few clean, recognisable clips that enter the library. When in doubt a clip is DROPPED: a smaller clean library beats a bigger one with weird clips.

  select_clips.py measure  CAND_DIR WORK_DIR        measure every candidate (numpy/scipy), write WORK_DIR/measures.jsonl
  select_clips.py stats    CAND_DIR WORK_DIR        print the distribution of every measure (to set the gates from data, not from taste)
  select_clips.py select   CAND_DIR WORK_DIR        apply the gates, rank, keep 1-4 per concept, write WORK_DIR/selected.json and WORK_DIR/filter_stats.json

Gates (all must pass), in the order they are reported in filter_stats.json:
  empty / short       the clip is silent or shorter than 40 ms after trimming
  clipping            peak above -0.5 dBFS or more than 0.05 % of the samples at full scale
  end                 a one-shot whose last 40 ms is not at least 18 dB under its loudest 40 ms (a cut-off or a noisy tail); a sustained sound is faded by us, so only a loose bound
  harsh               sharpness, share of energy above 10 kHz or above 5 kHz over the cap of its group (hiss, shrill, harsh)
  rough               amplitude-modulation energy of 40 to 150 Hz over the cap (buzz, rattle, distortion)
  glitch              a dropout inside a sustained sound
  tonal               a pitched sound (bell, beep, whistle, tone): a persistent narrow spectral peak above 250 Hz in a clip of 0.35 s or more (a short wooden "tok" has a pitch and is fine; the low body of a thud is not a pitch). Not for animals and nature
  unrecognised        LAION-CLAP: the clip's own concept is not among the 30 (of ~520) it is closest to AND fewer than 3 of its 5 closest concepts are of its own group, or its similarity to its own concept is in the lowest 15 % of its group: a person could not tell what it is.
                      The name and description are written from the concept plus what the clip measures like (brightness, weight, attack, length); `best_in_group` records the concept CLAP finds closest
  too_long / too_short a one-shot that rings far longer than its concept (over twice, plus 0.3 s), or a held sound much shorter than its concept
  duplicate           CLAP embedding closer than 0.96 to a clip already kept (same concept) or 0.975 (any concept)
"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Dict, List

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure as M  # noqa: E402
import taxonomy  # noqa: E402

MAX_PER_CONCEPT = 6
RANK_MAX = 30            # of ~520 concepts: the clip's own concept is among the 30 that CLAP finds most like it, or at least 3 of the 5 closest concepts are of its own group (a tick is "a UI sound" even when CLAP cannot say which tick)
SUSTAINED = {"nature", "transport", "animals", "people", "tech", "emotion"}   # groups whose clips are held sounds, not one-shots
RELAXED_TONAL = {"animals", "nature"}
# caps per group family; set from the measured distributions (docs/SFX_LIBRARY_R428.md section 4), then frozen
CAPS = {"sharp": 3.2, "hf10k": 0.12, "hf5k": 0.55, "rough": 0.30, "tonal_peak": 0.30, "peakiness": 0.28, "tail_db_oneshot": -18.0, "tail_db_sustained": -4.0, "dropout_db": -22.0, "clip_frac": 0.0005, "peak_db": -0.5}
DRY = {"ui", "paper", "drawing", "pop", "counting", "camera", "typing", "confirm", "percussive", "science", "money", "comms", "tools", "household", "kitchen", "sport", "travel"}
HF_BY_GROUP = {"transition": {"sharp": 3.3, "hf10k": 0.16, "hf5k": 0.62}, "riser": {"sharp": 3.0, "hf10k": 0.12, "hf5k": 0.58}, "paper": {"sharp": 3.4, "hf10k": 0.18, "hf5k": 0.7},
               "drawing": {"sharp": 3.4, "hf10k": 0.18, "hf5k": 0.7}, "kitchen": {"sharp": 3.4, "hf10k": 0.18, "hf5k": 0.7}, "nature": {"sharp": 3.2, "hf10k": 0.15, "hf5k": 0.65}}


def _caps(group: str) -> Dict[str, float]:
    c = dict(CAPS)
    c.update(HF_BY_GROUP.get(group, {}))
    return c


def _one(args):
    path, = args
    import soundfile as sf
    x, sr = sf.read(path, dtype="float64")
    if x.ndim > 1:
        x = x.mean(1)
    m = M.measure(x, sr)
    return os.path.basename(path)[:-5], m


def cmd_measure(cand: str, work: str) -> None:
    os.makedirs(work, exist_ok=True)
    clips = os.path.join(cand, "clips")
    files = sorted(os.path.join(clips, f) for f in os.listdir(clips) if f.endswith(".flac"))
    with ProcessPoolExecutor(max_workers=min(6, os.cpu_count() or 2)) as ex, open(os.path.join(work, "measures.jsonl"), "w") as out:
        for cid, m in ex.map(_one, [(f,) for f in files], chunksize=32):
            out.write(json.dumps({"id": cid, **m}) + "\n")
    print("measured", len(files))


def load_all(cand: str, work: str):
    meas = {}
    for line in open(os.path.join(work, "measures.jsonl")):
        r = json.loads(line)
        meas[r["id"]] = r
    log = [json.loads(line) for line in open(os.path.join(cand, "gen_log.jsonl")) if line.strip()]
    A = np.load(os.path.join(cand, "clap_audio.npy")).astype(np.float32)
    T = np.load(os.path.join(cand, "clap_text.npy")).astype(np.float32)
    cids = json.load(open(os.path.join(cand, "clap_concepts.json")))
    assert A.shape[0] == len(log), (A.shape, len(log))
    return meas, log, A, T, cids


def cmd_stats(cand: str, work: str) -> None:
    meas, log, A, T, cids = load_all(cand, work)
    keys = ["dur_s", "peak_db", "clip_frac", "lufs", "tail_db", "head_db", "hf5k", "hf10k", "centroid", "flatness", "peakiness", "tonal_peak", "flux", "sharp", "rough", "dropout_db", "crest_db"]
    print("candidates", len(log))
    for k in keys:
        v = np.array([meas[r["id"]].get(k, np.nan) for r in log], dtype=float)
        v = v[~np.isnan(v)]
        print(f"{k:12s} p5={np.percentile(v, 5):9.3f} p25={np.percentile(v, 25):9.3f} p50={np.percentile(v, 50):9.3f} p75={np.percentile(v, 75):9.3f} p90={np.percentile(v, 90):9.3f} p97={np.percentile(v, 97):9.3f}")
    S = A @ T.T
    idx = {c: i for i, c in enumerate(cids)}
    own = np.array([S[i, idx[r["concept"]]] for i, r in enumerate(log)])
    rank = np.array([int((S[i] > S[i, idx[r["concept"]]]).sum()) + 1 for i, r in enumerate(log)])
    print("clap own sim p10/p50/p90", np.percentile(own, [10, 50, 90]).round(3), "rank<=1", float(np.mean(rank <= 1)), "<=5", float(np.mean(rank <= 5)), "<=12", float(np.mean(rank <= 12)), "<=30", float(np.mean(rank <= 30)))


def evaluate(cand: str, work: str, ranks=None) -> Dict[str, Any]:
    meas, log, A, T, cids = load_all(cand, work)
    idx = {c: i for i, c in enumerate(cids)}
    cons = {c["id"]: c for c in taxonomy.concepts()}
    group_of = np.array([cons[c]["group"] for c in cids])
    S = A @ T.T
    # what each clip is closest to INSIDE its own group (the label it will carry: "from what the clip actually is"), and how many of the global top 5 are of its group
    top5 = np.argsort(-S, axis=1)[:, :5]
    rows = []
    label_sim_by_group: Dict[str, List[float]] = {}
    for i, r in enumerate(log):
        g = r["group"]
        gm = np.where(group_of == g)[0]
        j = int(gm[np.argmax(S[i, gm])])
        r["_label"], r["_label_sim"], r["_hits"] = r["concept"], float(S[i, idx[r["concept"]]]), int(sum(group_of[k] == g for k in top5[i]))
        r["_own"] = r["_label_sim"]
        r["_rank"] = int((S[i] > S[i, idx[r["concept"]]]).sum()) + 1
        r["_best_in_group"] = cids[j]
        if not meas[r["id"]].get("empty"):
            label_sim_by_group.setdefault(g, []).append(r["_label_sim"])
    floors = {g: float(np.percentile(v, 15)) for g, v in label_sim_by_group.items()}
    reasons: Dict[str, int] = {}
    cands: Dict[str, List[Dict[str, Any]]] = {}
    for i, r in enumerate(log):
        m = meas[r["id"]]
        g = r["group"]
        caps = _caps(g)
        lab = cons[r["_label"]]
        why = None
        if m.get("empty") or m.get("dur_s", 0) < 0.04:
            why = "empty_or_short"
        elif m["peak_db"] > caps["peak_db"] or m["clip_frac"] > caps["clip_frac"]:
            why = "clipping"
        elif m["tail_db"] > (caps["tail_db_sustained"] if g in SUSTAINED else caps["tail_db_oneshot"]):
            why = "end"
        elif m["dur_s"] > max(0.6, 2.0 * lab["seconds"]) + 0.3:
            why = "too_long"
        elif g in SUSTAINED and m["dur_s"] < 0.4 * lab["seconds"]:
            why = "too_short"
        elif m["sharp"] > caps["sharp"] or m["hf10k"] > caps["hf10k"] or m["hf5k"] > caps["hf5k"]:
            why = "harsh"
        elif m["rough"] > caps["rough"]:
            why = "rough"
        elif g in SUSTAINED and m["dropout_db"] < caps["dropout_db"]:
            why = "glitch"
        elif (m["tonal_peak"] > caps["tonal_peak"] or m["peakiness"] > caps["peakiness"]) and m.get("peak_hz", 1000) > 250 and m["dur_s"] >= 0.35 and g not in RELAXED_TONAL:
            why = "tonal"
        elif not (r["_rank"] <= RANK_MAX or r["_hits"] >= 3) or r["_label_sim"] < floors[g]:
            why = "unrecognised"
        reasons[why or "kept_for_ranking"] = reasons.get(why or "kept_for_ranking", 0) + 1
        rows.append({"i": i, "id": r["id"], "concept": r["_label"], "prompt_concept": r["concept"], "group": g, "reject": why, "own": r["_label_sim"], "hits": r["_hits"], "rank": r["_rank"], "best_in_group": r["_best_in_group"]})
        if why is None:
            cands.setdefault(r["_label"], []).append(rows[-1])
    kept: List[Dict[str, Any]] = []
    dup = 0
    kept_emb: List[np.ndarray] = []
    for c in taxonomy.concepts():
        lst = cands.get(c["id"], [])
        for x in lst:
            m = meas[x["id"]]
            x["score"] = 2.0 * x["own"] + 0.1 * x["hits"] - 0.12 * m["sharp"] - 0.5 * m["hf10k"] - 0.3 * m["rough"]
        lst.sort(key=lambda x: -x["score"])
        mine: List[Dict[str, Any]] = []
        for x in lst:
            if len(mine) >= MAX_PER_CONCEPT:
                break
            e = A[x["i"]]
            if any(float(e @ A[y["i"]]) > 0.96 for y in mine) or any(float(e @ k) > 0.975 for k in kept_emb):
                dup += 1
                continue
            mine.append(x)
            kept_emb.append(e)
        kept.extend(mine)
    stats = {"candidates": len(log), "rejected_by": {k: v for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])}, "duplicates_dropped": dup, "kept": len(kept),
             "concepts_total": len(taxonomy.concepts()), "concepts_with_clips": len({x["concept"] for x in kept}),
             "group_floors": {k: round(v, 3) for k, v in floors.items()}, "caps": CAPS}
    return {"kept": kept, "stats": stats, "rows": rows}


def cmd_select(cand: str, work: str) -> None:
    r = evaluate(cand, work)
    json.dump(r["kept"], open(os.path.join(work, "selected.json"), "w"))
    json.dump(r["stats"], open(os.path.join(work, "filter_stats.json"), "w"), indent=1)
    json.dump(r["rows"], open(os.path.join(work, "all_rows.json"), "w"))
    print(json.dumps(r["stats"], indent=1))


if __name__ == "__main__":
    {"measure": cmd_measure, "stats": cmd_stats, "select": cmd_select}[sys.argv[1]](sys.argv[2], sys.argv[3])
