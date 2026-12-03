#!/usr/bin/env python3
"""R428: package the selected clips into engine/assets/sfx/ (mono opus ~24 kbps, loudness-matched, faded), write manifest.json with a name and a description made from what each clip actually measures like, and
embed the descriptions with Cohere Embed v4 on Bedrock (never Titan) into index.npy.

  build_library.py CAND_DIR WORK_DIR OUT_DIR [--no-embed] [--limit N]

Cost of the embedding step: one search_document text per clip (about 70 tokens), batches of 96; for 2,000 clips about 140k tokens = well under USD 0.05 (Cohere Embed v4 on Bedrock is USD 0.12 per million text tokens).
The number of texts and an estimate of the tokens are printed and written to WORK_DIR/embed_cost.json.
"""
import json
import os
import subprocess
import sys
from typing import Any, Dict, List

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import measure as M  # noqa: E402
import taxonomy  # noqa: E402

LIBRARY_LUFS = -24.0
PEAK_CAP_DB = -3.0
BITRATE = "24k"
EMBED_MODEL = "eu.cohere.embed-v4:0"
SOURCE = "stabilityai/stable-audio-3-small-sfx"
LICENCE = "Output of Stable Audio 3 Small SFX (Stability AI Community License: we own the outputs; commercial use registered with Stability while revenue stays under USD 1M a year); text encoder T5Gemma under the Gemma Terms of Use (outputs are not Model Derivatives)"


DROP_PREFIX = {"ui", "home", "kitchen", "tools", "transport", "nature", "animal", "people", "sport", "money", "comms", "tech", "emotion", "perc", "sci", "travel", "typing", "confirm", "camera", "paper"}


def brightness(c: float) -> str:
    return "dark" if c < 700 else "warm" if c < 1600 else "neutral" if c < 3200 else "bright"


def describe(c: Dict[str, Any], m: Dict[str, Any], n: int) -> Dict[str, str]:
    """A title and a sentence from what the clip IS (its measured colour, weight, attack and length), not only from the prompt."""
    src = c["source"][0].upper() + c["source"][1:]
    bright = brightness(m["centroid"])
    weight = "deep and full" if m["lf200"] > 0.45 else "light" if m["lf200"] < 0.08 else "balanced"
    attack = "a crisp attack" if m["crest_db"] > 17 else "a soft attack" if m["crest_db"] < 11 else "a gentle attack"
    length = "very short" if m["dur_s"] < 0.3 else "short" if m["dur_s"] < 0.8 else "medium length" if m["dur_s"] < 1.8 else "long"
    toks = c["id"].split("_")
    if toks[0] in DROP_PREFIX and len(toks) > 1:
        toks = toks[1:]
    base = " ".join(toks)
    title = f"{base.capitalize()} ({bright}, {n})"
    khz = m["centroid"] / 1000.0
    desc = f"{src}. A {length} ({m['dur_s']:.1f} s), {bright}, {weight} sound with {attack}, centred around {khz:.1f} kHz. Use for: {c['event']}."
    return {"title": title, "description": desc}


def doc_text(row: Dict[str, Any]) -> str:
    return f"{row['title']}. {row['description']} Mood: {', '.join(row['mood'])}. Intensity: {row['intensity']}. Category: {taxonomy.GROUPS[row['group']][0]}."


def embed_all(texts: List[str]) -> np.ndarray:
    import boto3
    br = boto3.Session(profile_name="qa", region_name="eu-west-1").client("bedrock-runtime")
    out = []
    for i in range(0, len(texts), 96):
        body = {"input_type": "search_document", "texts": [t[:1000] for t in texts[i:i + 96]], "embedding_types": ["float"], "output_dimension": 1024}
        res = json.loads(br.invoke_model(modelId=EMBED_MODEL, body=json.dumps(body))["body"].read())
        out.extend(res["embeddings"]["float"])
    v = np.array(out, dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def main() -> None:
    cand, work, out_dir = sys.argv[1:4]
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0
    import soundfile as sf
    kept = json.load(open(os.path.join(work, "selected.json")))
    if limit:
        kept = kept[:limit]
    meas = {json.loads(l)["id"]: json.loads(l) for l in open(os.path.join(work, "measures.jsonl"))}
    log = {json.loads(l)["id"]: json.loads(l) for l in open(os.path.join(cand, "gen_log.jsonl")) if l.strip()}
    concepts = {c["id"]: c for c in taxonomy.concepts()}
    os.makedirs(out_dir, exist_ok=True)
    rows: List[Dict[str, Any]] = []
    count: Dict[str, int] = {}
    total = 0
    for k in kept:
        cid = k["id"]
        c = concepts[k["concept"]]
        m0 = meas[cid]
        x, sr = sf.read(os.path.join(cand, "clips", cid + ".flac"), dtype="float64")
        x = M.trim(x, sr)
        f_in, f_out = int(0.005 * sr), int(min(0.06, 0.25 * x.size / sr) * sr)
        x[:f_in] *= np.linspace(0, 1, f_in)
        x[-f_out:] *= np.linspace(1, 0, f_out)
        g = 10 ** ((LIBRARY_LUFS - M.lufs_short(x, sr)) / 20)
        peak = float(np.max(np.abs(x)) * g)
        if peak > 10 ** (PEAK_CAP_DB / 20):
            g *= 10 ** (PEAK_CAP_DB / 20) / peak
        y = (x * g).astype(np.float32)
        count[c["id"]] = count.get(c["id"], 0) + 1
        n = count[c["id"]]
        fid = f"{c['id']}__{n}"
        tmp = os.path.join(out_dir, "_tmp.wav")
        sf.write(tmp, y, sr, subtype="FLOAT")
        path = os.path.join(out_dir, fid + ".ogg")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", tmp, "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", BITRATE, "-application", "audio", "-vbr", "on", path], check=True)
        os.remove(tmp)
        size = os.path.getsize(path)
        total += size
        d = describe(c, {**m0, "dur_s": round(y.size / sr, 2), "lufs": M.lufs_short(y.astype(np.float64), sr)}, n)
        lg = log[cid]
        rows.append({
            "id": fid, "concept": c["id"], "group": c["group"], "group_name": taxonomy.GROUPS[c["group"]][0], "tier": c["tier"], "title": d["title"], "name": d["title"], "description": d["description"],
            "event": c["event"], "intensity": c["intensity"], "mood": c["mood"], "seconds": round(y.size / sr, 2), "lufs": round(M.lufs_short(y.astype(np.float64), sr), 1),
            "peak_db": round(20 * np.log10(float(np.max(np.abs(y))) + 1e-12), 1), "centroid_hz": int(m0["centroid"]), "sharpness": m0["sharp"], "bytes": size, "file": fid + ".ogg",
            "source": SOURCE, "licence": "stability-community-output", "prompt": lg["prompt"], "seed": lg["seed"], "batch_size": lg["batch_size"], "batch_index": lg["batch_index"],
            "candidate": cid, "clap_own_sim": round(k["own"], 3), "clap_rank": k["rank"],
        })
    for r in rows:
        r["embed_text"] = doc_text(r)
    est_tokens = int(sum(len(r["embed_text"].split()) * 1.4 for r in rows))
    json.dump({"texts": len(rows), "est_tokens": est_tokens, "est_usd": round(est_tokens / 1e6 * 0.12, 4)}, open(os.path.join(work, "embed_cost.json"), "w"))
    print("clips", len(rows), "bytes", total, "est tokens", est_tokens, "est usd", round(est_tokens / 1e6 * 0.12, 4))
    if "--no-embed" not in sys.argv:
        v = embed_all([r["embed_text"] for r in rows])
        np.save(os.path.join(out_dir, "index.npy"), v.astype(np.float16))
    for r in rows:
        del r["embed_text"]
    man = {"version": 1, "source": SOURCE, "licence": LICENCE, "library_lufs": LIBRARY_LUFS, "format": f"mono opus {BITRATE} 48 kHz", "embed_model": EMBED_MODEL, "clips": rows}
    json.dump(man, open(os.path.join(out_dir, "manifest.json"), "w"), ensure_ascii=False, indent=0)
    open(os.path.join(out_dir, "NOTICE.txt"), "w").write(
        "This library contains audio generated with Stable Audio 3 Small SFX.\n"
        "This Stability AI Model is licensed under the Stability AI Community License, Copyright (c) Stability AI Ltd. All Rights Reserved.\n"
        "Gemma is provided under and subject to the Gemma Terms of Use found at ai.google.dev/gemma/terms\n"
        "The files here are OUTPUTS of the model (not the model); the model and its text encoder are not distributed. See docs/SFX_LIBRARY_R428.md.\n")
    print("done", out_dir)


if __name__ == "__main__":
    main()
