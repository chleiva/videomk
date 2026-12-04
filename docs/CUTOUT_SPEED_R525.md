# Cut-out v2 speed and safety net (R525 brief): PAUSED, work in progress

Status 4 Dec 2026: paused by the lead (the owner is short of credits). Branch `wip-cutout-speed-r525`, NOT merged to main. `cutout_v2_on` stays OFF on QA and prod.
USD 0 spent (local only). Tracker note: the ID R525 on main is the enumeration check, so this work needs its own tracker row when it resumes.

## Done (in this branch)

- `backend/lambdas/engine/matting.py`, v2 path only:
  - the multiclass model (three runs on an upright frame) runs on every 2nd frame (`V2_KEY_EVERY = 2`, the last frame of a span is always a key frame); a frame between two keys
    takes their answers blended in time, plus the small model's change where the picture moves (`between`);
  - the v2 mask is made at most at 30 fps (`V2_MAX_FPS`, `v2_fps`): a 60 fps phone clip no longer pays the model twice per output frame;
  - model threads follow the Lambda CPU share (`v2_threads`: memory / 1,769 MB, so 4,096 MB -> 2, 10,240 MB -> 4; `CUTOUT_V2_THREADS` overrides). R524 ran 4 threads on 2.3 vCPU;
  - the safety net's v1 file gets its edge step only when the chunk really falls back (second decode, `_write_refs`), not on every frame;
  - safety net recalibrated: flicker bar 1.25 x v1 + 0.1 (was 1.75), plus a new `core_full` rule: v2 drops part of v1's sure core over the person's whole height on at least
    50 % of frames while not calmer than v1 -> v1's mask.
- `backend/lambdas/engine/recording_render.py`: a v2 cut-out plan gets 5 s render chunks (`CHUNK_S_CUTOUT_V2`, last piece joins only under 2 s); every other plan unchanged.
- `backend/tests/test_cutout_speed_r525.py` (threads, 30 fps cap, key frames, between-frames, fallback file = v1 bytes, v1 byte-identical, calibrated bar on the
  face-free fixture `backend/tests/fixtures/cutout_net_r525.npz`, 5 s chunks, bench script) and an updated `test_cutout_v2_gate_r517.py`: 30 passed locally (not yet recorded in test-evidence).
- `backend/scripts/cutout_speed_bench.py`: per-chunk time and per-stage profile for v1 and v2 on local clips.
- v1 checked byte-identical to the previous code on three real clips (chair, upright 4K60 HEVC, cropped Davos webm): same sha256.

## Measurements so far (local Mac, one model thread; the 4 Dec afternoon run was on a loaded machine, load about 13 on 8 cores, so absolute times are noisy)

Per 10 s chunk, mask only, seconds:

| clip | v1 | v2 old (K=1, every frame) | v2 new (K=2) | net verdict (new) |
|---|---|---|---|---|
| new_rot (upright proxy, R524 chunk A) | 7.5 | 178 | 181 (quiet run earlier: 107) | v2 |
| up4k60 (real upright 4K 60 fps HEVC) | 38 (quiet: 18) | 143 | 167 (quiet: 110) | v1_safety extra_region |
| call | 8.3 | 65 | 51 (quiet: 73) | v1_safety extra_region |
| chair | 7.5 | 345 | 137 (quiet: 104) | v2 |
| drawn | 11.6 | 203 | 125 | v2 |
| davos_orig (real cropped original) | 8.3 | 131 | 83 | v1_safety flicker (now caught) |

- Big-model runs per frame: 3.08 -> 1.55 on upright clips. Remaining per-frame cost besides the model: guided edge + to_alpha_v2 about 75-90 ms, refine_edge 15-45, notch fill 10-20,
  safety frame 7-16 (quiet run). The model is still about 60-70 % of v2's time.
- Decode of upright 4K60 HEVC to the 720 px mask size: about 20 CPU-s per 10 s chunk (4-12 s wall).
- Safety net on the real Davos original in 5 s and 10 s chunks (`scratchpad/speed_r525/windows.md`): v2 flicker 1.65-3.0 x v1 on chunks 0-40 s, everywhere v2 is right at most 0.70 x.
  New rules catch 11 of 12 Davos 5 s chunks; the last 5 s (v2 calmer, jacket lost on 25 % of frames) stays v2. No new fallback on call, chair, drawn, new_rot.
- Quality K=2 vs K=1 (`scratchpad/speed_r525/qual.log`): mask IoU mean 0.995-1.000, min 0.978; K=3 min 0.951 (rejected).

## Left to do

1. Re-run the bench on a quiet machine (`tools/bench_all.sh` below), incl. the 2-thread (`--lambda-mb 4096`) row that was not reached.
2. Decide whether this is enough: rough Lambda estimate for v2 new is still about 2-3x v1's chunk time at 10 s chunks (5 s chunks halve the wall time per chunk, not the cost).
   Next lever if needed: fewer tiles (one tile pass + whole frame only when needed) or a cheaper guided edge.
3. Write the costed comparison (Lambda 4 GB / 10 GB, mask once per video on Lambda 10 GB or Fargate, g4dn.xlarge at USD 0.587/h) and the GPU break-even (tracker R527).
4. Run the R491/R515/R517/R344/R377/R383 suites and the calm pins (each in its own pytest process) through `scripts/record_test_run.py --cwd backend`, commit the evidence.
5. New tracker row (R525 is taken), rebase on main, push to main. Second live check after that: one upright 4K60 phone clip + the Davos clip at 1080p, cap USD 0.50.

## Commands

```
cd backend && PATH=/opt/homebrew/bin:$PATH /Users/chleiva/code/videomk/.venv/bin/python -m pytest -q tests/test_cutout_speed_r525.py tests/test_cutout_v2_gate_r517.py
bash <scratchpad>/speed_r525/tools/bench_all.sh > <scratchpad>/speed_r525/bench.log 2>&1      # needs PYTHONPATH=<scratchpad>/speed_r525/litert, about 60 min
python <scratchpad>/speed_r525/tools/ident.py base|new SRC START DUR v1 OUT                     # v1 byte identity vs the old code
```

Scratch (not in the repo, contains faces): `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/speed_r525`
(bench.log, bench_partial.log = the quiet run, windows.md, calib/, qual.log, tools/) and the five proxies in `.../scratchpad/cutreg/src`; the Davos original is `.../scratchpad/review_r520/b/davos_orig.webm`.
