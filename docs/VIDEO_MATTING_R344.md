# R344: Video background removal (person matting): licence audit, benchmark, cost model

Internal analysis (USD allowed here; customers only ever see credits). Date: 1 Dec 2026. Branch `r344-matting`. Nothing deployed, nothing wired in, USD 0 of AWS or model spend.

Terminology: what the owner called outpainting is **video matting / background removal** (a soft alpha per pixel for the person). Outpainting extends an image beyond its borders. Matting is the right term; "segmentation" gives a hard mask, "matting" gives soft edges (hair).

## 1. Summary in plain words

- The famous video-matting model, **Robust Video Matting (RVM), is GPL-3.0**, and its weights were trained on Adobe Image Matting and Distinctions-646 data that you must request from the authors. **Not free of constraints. RED/AMBER.** MatAnyone and MatAnyone 2 (best 2025-26 quality) are **non-commercial (S-Lab License 1.0): RED**. BRIA RMBG-2.0 is **CC BY-NC 4.0 plus a paid commercial agreement: RED**, and `rembg` uses it as its default model.
- Only two candidates are clean on paper for both code and weights: **MediaPipe Selfie Segmenter (Apache-2.0, Google)** and **Longpipe (MIT code and MIT weights, single author, 2026)**. Longpipe is GREEN on the text of its licences but has a provenance caveat (section 2.3). Both were benchmarked.
- Quality: the body, shoulders, arms, glasses-free faces and white-on-white edges are good. **Hair is not Zoom/Teams quality**; on the hardest clip I could licence-clean (floating hair in microgravity) hair is cut off or comes and goes. Small background leaks ("ghost blobs") appear near the person. It is a usable first product for lightboard/sketchboard looks over black or dark colour (hair loss is least visible against black), not a perfect cut-out.
- Cost: **about USD 0.011 (Longpipe-large) to 0.021 (Longpipe-xl) per video minute on Lambda arm64**, zero idle. EC2/Fargate Spot is 3-5x cheaper at volume (about 0.003-0.007) but needs a queue and has a boot overhead. In credits: floor about 0.25 credits per minute (2x real cost with retries, xl, Lambda). Propose 1 credit per video minute.
- On-device (iPhone Vision, Android ML Kit) is a free bonus path, with different edge quality per platform.

## 2. Licence audit (hard gate)

Method: fetched each repo LICENSE, README and model card on 1 Dec 2026 (WebFetch of GitHub raw / Hugging Face), plus the Longpipe weights licence file and the MediaPipe model card PDF read locally. Where I could not read something it says "not verified". I am not a lawyer; GPL and dataset points are for a lawyer.

Colours: GREEN = clean commercial code AND weights, no NC clause. AMBER = needs a legal read or provenance unclear. RED = non-commercial or restricted.

### 2.1 Table

| Candidate | (a) Code | (b) Weights | (c) Training data / NC | (d) Attribution | (e) Patents / field of use | (f) Commercial SaaS | (g) Redistribute in Lambda/container | Verdict |
|---|---|---|---|---|---|---|---|---|
| **RVM** (PeterL1n) | GPL-3.0 | Same repo release; no separate weights licence stated | VideoMatte240K; D646 and AIM "You need to contact their authors to acquire"; backgrounds crawled from Google and Flickr, "We will not publish these images" | GPL notices | GPLv3 s.11 patent grant, copyleft | Unclear: copyleft plus dataset terms | ONNX available (fp32/fp16); GPL obligations if bundled | **RED/AMBER** (see 3) |
| MODNet (ZHKKe) | Apache-2.0 | "code, models, and demos are released under the Apache License 2.0" (GIFs excluded) | "trained on the datasets mentioned in our paper"; datasets not named on the page; no dataset terms | Apache NOTICE | Apache patent grant | Probably yes, data unverified | Easy (ONNX) | **AMBER** (data provenance) |
| BackgroundMattingV2 | MIT (c) 2020 University of Washington | no separate statement | Adobe-type matting data; needs a clean background photo | MIT notice | none | Code yes; data unverified; also needs a clean plate, wrong product fit | Easy | **AMBER**, unfit |
| MediaPipe Selfie Segmenter | Apache-2.0 (mediapipe LICENSE) | Model card PDF: "LICENSED UNDER Apache License, Version 2.0" (HF page tag `apache-2.0`) | Google internal AR-app images, not published; card describes diversity, no NC | Apache NOTICE | Apache patent grant | Yes | TFLite, a few hundred KB, trivial | **GREEN** |
| **Longpipe** (Sam Bhattacharyya, 2026) | MIT (LICENSE) | WEIGHTS_LICENSE: "MIT License ... to deal in the Weights without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies" | Docs list P3M-10k (MIT per its README), AISegment (licence text not seen), COCO and OpenImages (CC BY 4.0), Z-Image synthetic (Apache-2.0), custom consented webcam video (faces blurred), pseudo-labels from BiRefNet (MIT), EfficientNet-Lite encoder (Apache-2.0) | Keep MIT notice with the weights | none stated | Yes on the text | ONNX 3.6 to 29 MB per tier, trivial | **GREEN on paper, provenance caveat** (2.3) |
| BiRefNet (ZhengPeng7) | MIT (c) 2024 ZhengPeng | README states no weights licence | DIS5K, COD10K, CAMO, DUTS, HRSOD, UHRSD, P3M-10k; "gives no license for any of them" | MIT notice | none | Code yes; weights and data unverified | Heavy (Swin, GPU) | **AMBER**; image model, not video |
| RMBG-2.0 (BRIA) | n/a | CC BY-NC 4.0 | BRIA data | CC BY | n/a | "Commercial use is subject to a commercial agreement with BRIA." | n/a | **RED** |
| RMBG-1.4 (BRIA) | not re-checked | BRIA non-commercial (not re-read this run; same family) | n/a | n/a | n/a | needs agreement | n/a | **RED** (assumed; verify if ever wanted) |
| U2-Net / U2-Netp | Apache-2.0 | no separate licence | DUTS-TR; u2net_human_seg trained on Supervisely Person Dataset; terms not stated | Apache NOTICE | Apache | Unverified for data | 4.7 MB (U2Netp) | **AMBER**; also image-only, no temporal model |
| rembg | MIT | "Model weights carry their own licenses, independent of rembg's MIT license" | per model; bria-rmbg is the default | MIT | none | only per underlying model | easy | wrapper only; **not a model** (default model is RED) |
| SAM / SAM 2 / 2.1 (Meta) | Apache-2.0 | "model checkpoints, SAM 2 demo code ... and SAM 2 training code are licensed under Apache 2.0" (SAM 2.1 not named separately) | SA-V dataset has its own README (not read) | Apache NOTICE, SIL OFL for demo fonts | Apache | Yes | 40-300+ MB, GPU-class, needs prompts | **GREEN licence, wrong tool** (hard masks, no alpha) |
| PaddleSeg / PP-Matting / PP-MattingV2 | Apache-2.0 (LICENSE file, release/2.9) | not stated on page | not specified; PPM-AIM-195 for metrics only | Apache NOTICE | Apache | unverified for weights | ok | **AMBER** (weights/data not stated); image matting, not benchmarked |
| MatAnyone / MatAnyone 2 (S-Lab, NTU) | S-Lab License 1.0 | same | n/a | name use restricted | n/a | "Redistribution and use for non-commercial purpose"; commercial: "please contact the contributor(s)" | n/a | **RED** (one third-party page claims MIT; the official repo says S-Lab, treat as NC) |
| Apple Vision person segmentation (iOS) | proprietary SDK | on-device, system-provided | n/a | per Apple developer terms (not read) | n/a | free on device; terms not read | cannot run server-side | **Bonus path, not audited** |
| Google ML Kit selfie segmentation | proprietary SDK | on-device, CPU-based | model card linked, not read | Google ML Kit terms (not read) | n/a | "offered in beta, and is not subject to any SLA or deprecation policy" | Android and iOS SDK, not server | **Bonus path, beta caveat** |
| VideoMaMa and SAM2Matting (2026 papers) | not checked | not checked | not checked | | | | | **Not verified** (surfaced only as citations) |

Quoted GPL source: RVM README News, 16 Sep 2021: "Code is re-released under GPL-3.0 license."

### 2.2 Models the owner might assume are free that are NOT

1. **RVM** (the best-known "free" video matting): GPL-3.0 and Adobe-derived training data. Not free of constraints.
2. **MatAnyone / MatAnyone 2**: non-commercial.
3. **BRIA RMBG-1.4 / 2.0 and everything built on them (`rembg` default)**: non-commercial / paid.
4. Anything "MIT" whose weights come from academic matting datasets (AIM, D646, DIS5K) has an unresolved data-licence question: MODNet, BackgroundMattingV2, U2-Net human seg, BiRefNet weights.
5. Apple Vision and ML Kit cost nothing but are proprietary SDKs under platform terms (and ML Kit selfie is beta).

### 2.3 Longpipe provenance caveat (why GREEN is "on paper")

- Single named individual, 2026 project, weights hosted on Hugging Face; no company, no indemnity.
- Pseudo-labels from BiRefNet as teacher: BiRefNet's own training sets (DIS5K, DUTS, ...) have no stated licences. Whether labels distilled from a teacher carry any restriction is a legal question (below).
- AISegment licence text and the P3M-10k agreement PDF were not read (README says "Agreement (MIT License)").
- Mitigation: MediaPipe selfie is the all-Google fallback; a swap behind one interface is cheap (both are per-frame ONNX/TFLite).

### 2.4 Exact questions for a lawyer (AMBER/RED items)

1. RVM: if we run GPL-3.0 RVM unmodified in a separate container that customers never download, is there any copyleft obligation (we do not distribute, SaaS)? And do its weights, trained on Adobe AIM and D646 (obtained by contacting the authors) and crawled Flickr/Google backgrounds, carry any dataset restriction that survives into model weights used commercially? (Recommendation: do not use; asking is moot while GREEN options exist.)
2. Longpipe: does distillation from a MIT-licensed teacher (BiRefNet) whose training sets have no stated licences taint the student weights? Is the P3M-10k agreement and AISegment licence compatible with commercial weights? Is a single-author MIT release adequate vendor due diligence, and should we ask the author for a written confirmation of the dataset terms?
3. MODNet / U2-Net human seg / BiRefNet weights: are "Apache/MIT" weights usable commercially when trained on academic-only datasets (Supervisely, DUTS, DIS5K, Adobe)?
4. Attribution: confirm that keeping MIT/Apache notices in our credits/legal page (not in the video) is enough.

## 3. Shortlist

| Rank | Model | Why |
|---|---|---|
| 1 | Longpipe large (640x400 canvas) | MIT, per-frame ONNX 14 MB, 20-50 ms/frame model time under load, good body edges; hair weak |
| 2 | Longpipe xl (1280x768) | Better hair/edges, about 2-3x slower; recommended for the "extra credits" tier |
| 3 | MediaPipe Selfie Segmenter (landscape 256x144) | Apache-2.0 from Google, fastest (about 6 ms) but blocky mask and wide halo; fallback or preview only |

Not shortlisted: RVM (GPL, data), MatAnyone (NC), RMBG (NC), SAM 2 (no alpha, GPU).

## 4. Benchmark

Setup: MacBook (Apple silicon, CPU only), ONNX Runtime 1.32 CPU, 4 threads, mediapipe 1.2.3 for the TFLite model. **Noisy: load average was 7 to 23 from other agents during the runs; treat as upper bounds and relative order only.** Not Graviton. Script: `backend/scripts/matting_proto.py`.

Test footage: Wikimedia Commons "NASA Astronaut Discusses Life In Space With KKTV-TV, July 8, 2025", licence **Public domain** (NASA / Johnson Space Center). 12 s cut, kept out of the repo, deleted after the run. The clip is hard on purpose: floating hair, white shirt against a white wall, dark trousers against dark equipment, a very busy background, a hand gesturing. Not tested for lack of licence-clean footage: glasses, motion blur, a second person in the background, fast hand, long-sleeve dark-on-dark at a desk.

Speed (ms per frame, 4 threads; "model" = network only; "total" = decode + resize + smoothing + full-res composite + two H.264 encodes in unoptimised numpy; RTF = realtime factor, higher is faster than real time at 30 fps):

| Model | 720p model ms | 720p total ms | 1080p model ms | 1080p total ms | RTF model-only (720p / 1080p) | Peak RSS MB (720p / 1080p) |
|---|---|---|---|---|---|---|
| Longpipe small (384x224) | 15.9 | 48 | 27.5 | 105 | 2.1 / 1.2 | 157 / 244 |
| Longpipe large (640x400) | 52.4 | 102 | 29.5 | 96 | 0.64 / 1.1 | 209 / 305 |
| Longpipe xl (1280x768) | 97.8 | 149 | 99.0 | 175 | 0.34 / 0.34 | 245 / 344 |
| MediaPipe selfie (256x144) | 5.9 | 36 | 5.7 | 56 | 5.6 / 5.8 | 197 / 291 |

Cleaner re-runs on the 8 s composite clips (less load): large model 22.9 ms and xl 60.8 ms per frame (total 53 and 99 ms at 720p). The network cost does not depend on video resolution (fixed canvas); only the resize and compositing do, and those can be moved to the render step (the render already composites). **Planning figures used below: large about 60 ms and xl about 120 ms per frame including decode/encode at 4 vCPU.**

Memory: well under 400 MB. Fits any Lambda size.

Quality (looked at stills and the 8 s clips myself; see 7):
- Body, shirt, arms, microphone: good, clean edges; white shirt on white wall works.
- Hair: **weak.** xl keeps most of the floating hair but it pops in and out between frames (clumps appear and disappear); large drops almost all of it; small leaks a background blob; MediaPipe gives a blocky wide halo that also keeps hair as dark noise.
- Background leaks: small ghost blobs (equipment near the person) appear for a few frames in large and xl.
- Dark trousers against dark equipment: acceptable.
- Temporal stability: motion-adaptive smoothing cut frame-to-frame alpha change by 33% (0.0015 to 0.0010 mean abs) and binary flips by 30%; visible flicker at edges remains in hair.
- Fingers and fast hand: not properly tested (hands mostly in front of the body). Honest gap.

Chunk join test (large, 720p; chunk B = 2 s to 4 s computed independently vs the same frames in a continuous run): mean absolute alpha difference on the first frames of the chunk, with no warm-up 0.0014, with 8 warm-up frames 0.0002 (then flat 0.0002). Invisible in practice; models are per-frame, so independent 10 s chunks only differ through the smoother state.

## 5. Where it can run and cost per video minute

Basis: 1 minute of 1080p30 = 1800 frames. Planning figures: large 60 ms/frame, xl 120 ms/frame at 4 vCPU, so 108 s and 216 s of 4-vCPU time per video minute (8 vCPU assumed 1.7x faster; not measured). Prices fetched 1 Dec 2026; the AWS pricing pages render only US East in the fetch tool, so the Ireland (eu-west-1) EC2 numbers come from instances.vantage.sh (which mirrors the AWS price list) and Lambda/Fargate per-unit prices are the published US East ones. **Lambda and Fargate list prices in eu-west-1 should be re-confirmed in the AWS calculator before any budget is signed off.**

Unit prices used: Lambda arm64 USD 0.0000133334 per GB-s (x86 0.0000166667, from the Lambda page); Lambda gets 1 vCPU per 1769 MB so 7 GB is about 4 vCPU; Fargate ARM USD 0.0324 per vCPU-hour and 0.0036 per GB-hour (x86 0.0405 and 0.0044); Fargate Spot "up to a 70% discount" (assumed 70%); EC2 eu-west-1 Linux: c7g.2xlarge on-demand 0.290, spot 0.192; c7i.2xlarge on-demand 0.357, spot 0.171; g5.xlarge on-demand 1.006, spot 0.907; g6.xlarge on-demand 0.805, spot 0.716 (USD per hour).

| Option | large per video min | xl per video min | Idle / overhead | Notes |
|---|---|---|---|---|
| (a) Lambda arm64, 7 GB, 10 s chunks | 0.0101 + chunk overhead 0.001 = **0.011** | 0.0202 + 0.001 = **0.021** | none idle; 2 s cold start per chunk; 4% warm-up frames | Zero ops, scales out per chunk, fits our chunked render; 10 s chunk takes 18 s (large) or 36 s (xl) |
| Lambda x86 | 0.014 | 0.027 | same | arm64 is 20% cheaper |
| (b) Fargate arm 4 vCPU / 8 GB, on-demand | 0.0047 | 0.0095 | task start about 45 s billed = 0.002 per task | Spot about 70% off: 0.0014 / 0.0029; Spot can be interrupted (retry) |
| (c) EC2 spot c7g.2xlarge (8 vCPU) | 0.0034 | 0.0068 | boot + model fetch + shutdown about 90 s billed = about 0.005 per boot | c7i spot is 0.171 per hour: 0.0030 / 0.0060; self-terminate timer mandatory |
| (c2) EC2 spot GPU g6.xlarge | about 0.007 (estimate) | about 0.007 | same boot overhead | Not cheaper: decode/encode on 4 vCPU is the bottleneck; the small models do not need a GPU. Not measured |
| (d) AWS Batch | same as the underlying EC2/Fargate | same | queue latency 1 to 3 min | No extra charge; useful as the queue manager for (b)/(c) |
| (e) On device (iPhone Vision, Android ML Kit) | 0 | n/a | n/a | Free, real-time, but quality, hair and edges differ per OS, and the cut-out has to be uploaded as alpha or pre-composited |

Which is cheapest:
- **Low volume (a few videos per day):** Lambda. About USD 0.01 to 0.02 per minute, no idle cost, no boot wait, no orchestration; 5 minutes per day costs about 10 cents. A spot instance would be a few cents per video once its boot overhead is counted, and slower to start.
- **High volume (hundreds to thousands of minutes per day, one queue):** EC2 spot (c7i/c7g) or Fargate Spot, 3 to 5x cheaper than Lambda, once the boot overhead is amortised over a few minutes of queued video. Crossover is roughly when a batch is 2 to 3 minutes of video or more per boot. Still pennies: 10,000 minutes per day is about USD 110 to 210 on Lambda against about USD 30 to 70 on spot.

Credits implication (rule: credits at least 2x real cost including retries; credit net value USD 0.236 on QA). Real cost with 30% retries and about USD 0.002 for S3 transfer: xl on Lambda 0.021 x 1.3 + 0.002 = 0.029 USD per minute; 2x = 0.058 USD = **0.25 credits per video minute (floor)**. On spot: 0.0068 x 1.3 + 0.002 = 0.011; 2x = 0.022 USD = about 0.09 credits per minute. **Proposal: 1 credit per video minute (rounded up per video) for background removal**, which is about 8x real cost on Lambda xl, absorbs a model upgrade and the extra render pass; reduce later if the owner wants it cheaper. The final render, upload and any dubbing are charged separately by their own rules.

## 6. Chunking approach (independent 10 s chunks)

- Both shortlisted models are per-frame with no recurrent state (Longpipe: "the matting networks are static, meaning one frame in and one alpha out"), so there is no state to carry. The only cross-frame state is the temporal smoother.
- Prototype: each chunk decodes 8 frames before its window, runs them through the model and smoother, discards them, then writes only its own window. Measured join error 0.0002 versus 0.0014 without warm-up (section 4).
- Our render already stitches independent chunks; the matting step can be a pre-pass per source video (alpha video stored on S3, then the render composites over any scene) so chunk boundaries of the render do not matter. Preferred over doing it inside each render chunk (avoids repeating the matting on retries).
- If a recurrent model (RVM style) were ever used: overlap 1 to 2 s, carry or warm the state, cross-fade 5 to 10 frames at the join.
- Improve edges: refine at full resolution with a guided filter on the alpha (not implemented, small cost), and use xl for hair-heavy footage.

## 7. Prototype verdict (honest, versus Zoom/Teams)

Prototype: `backend/scripts/matting_proto.py` (model choice, `--start/--duration/--warmup`, composite colour, alpha video, JSON speed/cost report). Examples in `/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/r344/final/` (2.4 MB): `clip_xl_black_8s.mp4`, `clip_large_navy_8s.mp4`, `clip_mediapipe_black_4s.mp4`, `contact_f50.jpg`, `contact_f100.jpg`, `contact_motion.jpg`, `stills/`, per-run JSON.

Verdict: **usable for the lightboard / split-layout look over black or a dark colour, not at Zoom/Teams level.** Zoom and Teams use heavily tuned, GPU/NPU, per-device models plus refinement; they still lose hair too, but they are steadier. Our CPU-only free models give a clean torso and acceptable face edge but unstable hair and occasional background blobs. Against black, losses are less visible than against bright scenes. Expect customer complaints about hair on a bright scene. Mitigations: dark/plain default scenes, an Experimental label (as for cartoon), xl for the paid tier, guided-filter refinement, and a try-before-you-pay still preview.

Not validated: normal-hair people at a desk (my test clip is the hardest case), glasses, a second person, fast hands, low light.

## 8. Recommended plan in slices

| Slice | What | Effort | Risk |
|---|---|---|---|
| 0 | Legal answers (section 2.4 questions 2 and 4); ask the Longpipe author for written dataset-terms confirmation | 1-2 days elapsed, little work | Medium: could force MediaPipe fallback |
| 1 | Lambda pre-pass: matte per source video in 10 s chunks (arm64, 7 GB, Longpipe large/xl ONNX, 8-frame warm-up), alpha video to S3, behind a feature flag; unit tests with recorded fixtures | 3-4 days | Low |
| 2 | Render integration: composite over black / neon sketchboard scene / split layout; credits line item (1 credit per minute); Experimental label | 3-4 days | Medium (edge look on bright scenes) |
| 3 | Quality: guided-filter edge refinement, small hysteresis on hair, validate with a licence-clean normal-hair test set and a golden-still gallery | 3-5 days | Medium |
| 4 | On-device bonus: iOS Vision and Android ML Kit person cut-out for the capture screen | 5-8 days per platform | Medium (terms to read: Apple, ML Kit) |
| 5 | Only if volume justifies: spot batch queue (EC2 c7i/c7g or Fargate Spot, self-terminating) | 4-6 days | Medium (ops, ghost instances rule) |

Open decisions for the owner: (1) accept Longpipe's single-author provenance after the lawyer's read, or ship MediaPipe only; (2) price (1 credit per minute proposed); (3) Experimental label; (4) whether to spend a live cloud benchmark: if wanted, one c7g.2xlarge spot for about 15 minutes in eu-west-1 is about USD 0.05 plus EBS (not run, waiting for approval); (5) whether the on-device bonus is worth the platform work.
