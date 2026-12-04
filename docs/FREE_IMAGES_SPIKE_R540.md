# Open-weights illustrations on our own GPU: spike resume note (R540)

Status 4 Dec 2026, 18:10 UTC: **stopped by the lead (owner wrap-up). No images produced.** All AWS resources deleted.

## What was done
- Goal: thousands of simple, consistent few-colour illustrations (manga line art on black, flat 3-colour, two-colour icons) with an
  open-weights model on one temporary g4dn.xlarge (T4 16 GB), owned by us, at a fraction of a cent each. Cap USD 1.00.
- Four instances in eu-west-1, all tagged `videomk-gpu-spike*`, shutdown behaviour terminate, self-shutdown in user data:
  `i-028f81a85740ff97d` g4dn.xlarge 16:07:24-16:40:07; `i-044cccdab8ed98def` g4dn.xlarge 16:42:46-16:59:40;
  `i-0739b2d01edf8334c` t3.small weight fetcher 17:05:55-17:16:59; `i-00ee4501c228ae900` g4dn.xlarge 17:33:07-18:01:24 (CloudTrail times).
- Every GPU run stalled on the **Hugging Face download** of the 5 GB SDXL UNet (unauthenticated, about 100 s per 100 MB at the end;
  the same file came down in 88 s once earlier). The last run had the LoRA and VAE from S3 in 2.6 s, then spent 25 minutes on the
  base snapshot and was terminated before generating.
- Cleaned up: instance profile and role `videomk-gpu-spike` (inline policy S3 put/get on one prefix), S3 prefix
  `spike/gpu-free-images/` (staged weights, logs) and one stale multipart upload. No key pairs, security groups (default SG was used),
  snapshots or volumes. All-region sweep: no running or stopped instances, no spike volumes.

## Real spend (upper bound, from CloudTrail launch/terminate times)
| Item | USD |
|---|---|
| g4dn.xlarge on-demand 0.587/h: 1963 s + 1014 s + 1697 s | 0.762 |
| t3.small 0.0228/h: 664 s | 0.004 |
| EBS gp3 60 GB / 20 GB for those seconds | 0.010 |
| Public IPv4, S3 storage and requests | 0.008 |
| **Total** | **about 0.78** (cap 1.00; no LLM or paid model call) |

## Licence verdicts (read 4 Dec 2026 from the Hugging Face repos; not legal advice)
| Model | Licence | Verdict |
|---|---|---|
| SDXL base 1.0 (`stabilityai/stable-diffusion-xl-base-1.0`) | CreativeML OpenRAIL++-M: "Licensor claims no rights in the Output You generate"; Attachment A use restrictions (minors, harassment, law breaking ...) | **Usable** commercially; pass the use restrictions to anyone we let use it |
| SDXL-Lightning (`ByteDance/SDXL-Lightning`, LoRA 394 MB) | OpenRAIL++ | **Usable**; chosen (8 steps, CFG 0) |
| LCM-LoRA SDXL (`latent-consistency/lcm-lora-sdxl`) | OpenRAIL++ | Usable; fallback |
| sdxl-fp16-fix VAE (`madebyollin`) | MIT | Usable |
| FLUX.1 [schnell] | Apache-2.0 ("personal, scientific, and commercial purposes") | Usable, but 12 B params: too slow on a T4, gated download needs an HF login (token); needs an L4/A10G |
| SDXL-Turbo, SD 3.5 Large / Turbo | Stability AI Community License (5 Jul 2024): commercial use free under USD 1 M annual revenue, **registration required**, licence ends above 1 M; "You own any outputs ... to the extent permitted by applicable law" | Usable only after registering; avoid for a lasting library |
| FLUX.1 [dev] | FLUX.1 dev non-commercial licence | **Excluded** |

Outputs: UK CDPA s.9(3) nominally protects computer-generated works (repeal under review); in the US there is no copyright without
human authorship. Our "ownership" is the licence (no claim by the licensor), the provenance record per image (prompt, repo and
revision, seed, steps, date, cost) and the curated selection (see docs/IMAGE_CATALOG.md section 1.4).

## What is left, and how to resume (next run should cost about USD 0.25 and produce about 200 images)
1. **Stage every weight in S3 first, from a Mac or a CPU box, before any GPU starts** (in-region S3 to EC2 took 2.6 s for 730 MB):
   SDXL base fp16 files at revision `462165984030d82259a11f4367a4eed129e94a7b` (unet, text_encoder, text_encoder_2 fp16, tokenizers,
   scheduler, configs), Lightning 8-step LoRA at `c9a24f48e1c025556787b0c58dd67a091ece2e44`, VAE fix at `207b116dae70ace3637169f1ddd2434b91b3a8cd`.
   Use an HF token if the download is slow. Only then launch the GPU, so it never waits on the internet.
2. Recreate a minimal instance profile (S3 get/put on one prefix), launch one g4dn.xlarge from the DLAMI SSM parameter
   `/aws/service/deeplearning/ami/x86_64/oss-nvidia-driver-gpu-pytorch-2.10-ubuntu-24.04/latest/ami-id`, shutdown behaviour terminate,
   `shutdown -h +40`, tags Name and kill-by; pip install diffusers transformers accelerate peft (about 2.5 min).
3. Scripts are ready in the session scratchpad `free_images_spike/job3/` (gen.py: 40 benign subjects x 5 seeds, 3 style templates,
   per-image JSON provenance, CLIP ViT-B/32 score as the free filter; build_userdata.py; sheets.py for contact sheets).
   Change gen.py to read the base from S3 instead of `snapshot_download`.
4. Then measure seconds per image, review the sheets, and decide against OpenAI low (USD 0.006) and FLUX schnell on fal/Replicate
   (about USD 0.003). Expected order: 4-6 s per image on a T4, so about USD 0.001 per image before rejects; unproven until run.
