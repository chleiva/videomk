#!/usr/bin/env python3
"""R428 benchmark (runs on the instance for a few minutes): clips per hour of Stable Audio 3 Small SFX on this machine, and the speed of the LAION-CLAP prompt-to-audio check.
Writes /lab/bench.json and uploads it to S3 (argument: bucket, prefix)."""
import json
import os
import sys
import time

import numpy as np


def main() -> None:
    bucket, prefix = sys.argv[1], sys.argv[2]
    import torch
    from stable_audio_3 import StableAudioModel

    out = {"device_cuda": bool(torch.cuda.is_available()), "threads": torch.get_num_threads()}
    t = time.time()
    m = StableAudioModel.from_pretrained("small-sfx")
    out["load_s"] = round(time.time() - t, 1)
    out["device"] = str(m.device)
    p = "A soft dry tap on a wooden desk, one short knock, no reverb, no pitch."
    m.generate(prompt=p, duration=0.5, steps=8, seed=1)   # warm-up
    res = {}
    for dur in (0.3, 1.0, 2.0):
        ts = []
        for k in range(4):
            t = time.time()
            a = m.generate(prompt=p, duration=dur, steps=8, seed=10 + k)
            if torch.cuda.is_available():
                torch.cuda.synchronize()
            ts.append(time.time() - t)
        res[f"batch1_{dur}s"] = round(float(np.mean(ts)), 3)
    for bs in (4, 8):
        t = time.time()
        a = m.generate(prompt=[p] * bs, duration=1.0, steps=8, seed=5, batch_size=bs)
        res[f"batch{bs}_1.0s_total"] = round(time.time() - t, 3)
        res[f"batch{bs}_shape"] = list(a.shape)
    out["gen"] = res
    # CLAP
    from transformers import ClapModel, ClapProcessor
    t = time.time()
    cm = ClapModel.from_pretrained("laion/clap-htsat-unfused").eval()
    cp = ClapProcessor.from_pretrained("laion/clap-htsat-unfused")
    out["clap_load_s"] = round(time.time() - t, 1)
    wav = a[0].mean(0).cpu().numpy()
    import torchaudio
    w48 = torchaudio.functional.resample(torch.from_numpy(wav).float(), 44100, 48000).numpy()
    t = time.time()
    with torch.inference_mode():
        for _ in range(8):
            inp = cp(text=[p], audio=[w48], return_tensors="pt", sampling_rate=48000, padding=True)
            o = cm(**inp)
    out["clap_per_clip_s"] = round((time.time() - t) / 8, 3)
    out["clap_sim"] = float(o.logits_per_audio[0, 0])
    print(json.dumps(out), flush=True)
    json.dump(out, open("/lab/bench.json", "w"))
    import boto3
    boto3.client("s3", region_name="eu-west-1").upload_file("/lab/bench.json", bucket, prefix + "bench.json")
    boto3.client("s3", region_name="eu-west-1").put_object(Bucket=bucket, Key=prefix + "DONE", Body=b"bench")


if __name__ == "__main__":
    main()
