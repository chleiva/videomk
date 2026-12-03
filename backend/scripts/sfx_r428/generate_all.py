#!/usr/bin/env python3
"""R428: generate ALL candidate clips of the taxonomy with Stable Audio 3 Small SFX and score each with LAION-CLAP (Apache-2.0). Runs once, offline, on a short-lived EC2 instance.

  python generate_all.py OUT_DIR --bucket B --prefix P [--seeds 4] [--batch 12] [--limit-concepts N]

Per concept: 3 prompt wordings x `seeds` seeds are generated in batches (one `generate` call per wording: batch_size = seeds; the seed of a clip is the batch seed, its place in the batch is its index, so a clip can
be regenerated exactly by repeating the batch). Every candidate is stored as mono 44.1 kHz FLAC. CLAP gives every candidate an audio embedding; the text embeddings of all concepts are computed once, so the
local selection can rank "does this clip sound like ITS concept among all 500" (a recognisability score). Writes OUT_DIR/{clips/*.flac, gen_log.jsonl, clap_audio.npy (float16), clap_text.npy, clap_concepts.json}.
"""
import argparse
import json
import math
import os
import sys
import tarfile
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import taxonomy  # noqa: E402

MODEL = "stabilityai/stable-audio-3-small-sfx"
STEPS = 8


def _no_final_clamp() -> None:
    """Stable Audio 3's `generate` hard-clamps its output to [-1, 1]; the model's own example peak-normalises instead, because the raw level is arbitrary: a clip whose raw peak is above 1 comes out as saturated noise (this
    was found on the first run: every clip of 0.2 to 0.9 s was square-wave noise). The only clamp(-1, 1) on the audio is that one (model.py), so it is made a no-op here and every clip is peak-normalised below."""
    import torch
    orig = torch.Tensor.clamp

    def clamp(self, *a, **k):
        if len(a) == 2 and not k and a[0] == -1 and a[1] == 1:
            return self
        return orig(self, *a, **k)
    torch.Tensor.clamp = clamp


def _emb(x):
    import torch
    if hasattr(x, "pooler_output"):
        x = x.pooler_output
    x = x.detach().float().cpu()
    return torch.nn.functional.normalize(x, dim=-1).numpy()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--bucket")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--seeds", type=int, default=4)
    ap.add_argument("--limit-concepts", type=int, default=0)
    a = ap.parse_args()
    import soundfile as sf
    import torch
    import torchaudio
    from stable_audio_3 import StableAudioModel
    from transformers import ClapModel, ClapProcessor

    clips = os.path.join(a.out_dir, "clips")
    os.makedirs(clips, exist_ok=True)
    _no_final_clamp()
    s3 = None
    if a.bucket:
        import boto3
        s3 = boto3.client("s3", region_name="eu-west-1")
    t0 = time.time()
    model = StableAudioModel.from_pretrained("small-sfx")
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    cm = ClapModel.from_pretrained("laion/clap-htsat-unfused").eval().to(dev)
    cp = ClapProcessor.from_pretrained("laion/clap-htsat-unfused")
    print(f"models loaded in {time.time() - t0:.1f}s on {model.device}", flush=True)

    concepts = taxonomy.concepts()
    if a.limit_concepts:
        concepts = concepts[: a.limit_concepts]
    # text embeddings of all concepts, once ("the sound of ..."), the reference for the recognisability rank
    with torch.inference_mode():
        texts = [f"the sound of {c['source']}" for c in concepts]
        tv = []
        for i in range(0, len(texts), 64):
            inp = cp(text=texts[i:i + 64], return_tensors="pt", padding=True).to(dev)
            tv.append(_emb(cm.get_text_features(**inp)))
    text_emb = np.concatenate(tv)
    np.save(os.path.join(a.out_dir, "clap_text.npy"), text_emb.astype(np.float16))
    json.dump([c["id"] for c in concepts], open(os.path.join(a.out_dir, "clap_concepts.json"), "w"))

    log_path = os.path.join(a.out_dir, "gen_log.jsonl")
    emb_path = os.path.join(a.out_dir, "clap_audio_parts")
    os.makedirs(emb_path, exist_ok=True)
    done = set()
    n = 0
    seed_of = {}
    for ci, c in enumerate(concepts):
        t1 = time.time()
        recs, embs = [], []
        gen_s = math.ceil(c["seconds"])   # WHOLE seconds only: found on the first two runs that Stable Audio 3 Small SFX returns noise of amplitude ~20 (or silence) for any duration that is not a whole number of seconds (0.3, 0.5, 1.2, 1.6 ...) and a clean sound for 1, 2, 3; the clip is trimmed to its sound afterwards
        for pi, prompt in enumerate(taxonomy.phrasings(c)):
            seed = 100000 + ci * 100 + pi * 10
            audio = model.generate(prompt=[prompt] * a.seeds, duration=float(gen_s), steps=STEPS, seed=seed, batch_size=a.seeds)
            xr = torch.nan_to_num(audio.detach().float().cpu())
            raw_peak = [round(float(v), 3) for v in xr.abs().amax(dim=(1, 2))]
            x = xr   # (b, 2, n), raw level
            x = x / x.abs().amax(dim=(1, 2), keepdim=True).clamp(min=1e-6) * 0.89   # peak-normalise each clip (as the model card does)
            mono = x.mean(1)
            ws = []
            for k in range(a.seeds):   # cut each clip to its sound: from 10 ms before the first sample above -50 dB (of its peak) to 40 ms after the last
                w = mono[k].numpy()
                idx = np.where(np.abs(w) > 0.89 * 10 ** (-50 / 20))[0]
                ws.append(w[max(0, idx[0] - 441): min(w.size, idx[-1] + 1764)] if idx.size else w[:0])
            ok = [k for k in range(a.seeds) if ws[k].size >= 441]
            e = {}
            if ok:
                m48 = [torchaudio.functional.resample(torch.from_numpy(ws[k]).float()[None], 44100, 48000)[0].numpy() for k in ok]
                with torch.inference_mode():
                    inp = cp(audio=m48, sampling_rate=48000, return_tensors="pt", padding=True).to(dev)
                    ee = _emb(cm.get_audio_features(**inp))
                e = {k: ee[j] for j, k in enumerate(ok)}
            for k in range(a.seeds):
                cid = f"{c['id']}__p{pi + 1}_s{k + 1}"
                w = ws[k] if ws[k].size else np.zeros(441, dtype=np.float32)   # a silent candidate stays in the log (it is rejected as empty later)
                sf.write(os.path.join(clips, cid + ".flac"), np.ascontiguousarray((w.clip(-1, 1) * 32767.0).astype(np.int16)), 44100, subtype="PCM_16")
                recs.append({"id": cid, "concept": c["id"], "group": c["group"], "prompt": prompt, "prompt_index": pi + 1, "seed": seed, "batch_size": a.seeds, "batch_index": k, "seconds": c["seconds"], "gen_seconds": gen_s,
                             "model": MODEL, "steps": STEPS, "sample_rate": 44100, "samples": int(w.shape[0]), "raw_peak": raw_peak[k]})
                embs.append(e.get(k, np.zeros(512, dtype=np.float32)))
        with open(log_path, "a") as f:
            for r in recs:
                f.write(json.dumps(r) + "\n")
        np.save(os.path.join(emb_path, f"{ci:04d}.npy"), np.stack(embs).astype(np.float16))
        n += len(recs)
        print(f"[{ci + 1}/{len(concepts)}] {c['id']} {len(recs)} clips in {time.time() - t1:.1f}s (elapsed {time.time() - t0:.0f}s)", flush=True)
        if s3 and (ci + 1) % 10 == 0:
            s3.upload_file(log_path, a.bucket, a.prefix + "gen_log.jsonl")
    parts = sorted(os.listdir(emb_path))
    np.save(os.path.join(a.out_dir, "clap_audio.npy"), np.concatenate([np.load(os.path.join(emb_path, p)) for p in parts]))
    if s3:
        tgz = a.out_dir.rstrip("/") + ".tar.gz"
        with tarfile.open(tgz, "w:gz") as t:
            for f in ("gen_log.jsonl", "clap_audio.npy", "clap_text.npy", "clap_concepts.json"):
                t.add(os.path.join(a.out_dir, f), arcname=f)
            t.add(clips, arcname="clips")
        s3.upload_file(tgz, a.bucket, a.prefix + "clips.tar.gz")
        s3.put_object(Bucket=a.bucket, Key=a.prefix + "DONE", Body=f"{n} clips in {time.time() - t0:.0f}s".encode())
    print(f"done: {n} clips in {time.time() - t0:.0f}s", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
