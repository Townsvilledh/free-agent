# Lille native diffusion — 25 Dec 2026 (Ethuram 21:45 WAT)

Order: build Lille's own in-house native diffusion to Veo 3.1 Lite /
Seedance standard, not third-party dependence; exact replica/own
version of the Townsville Treep basketball scene in her own
diffusion, living background, lip-sync 100, character 100.

## Stack (open weights, external compute she controls)

| Stage | Tool | Licence | Runs |
|---|---|---|---|
| Identity plate | Qwen-Image-Edit-2511 / FLUX.1 schnell | Apache-2.0 | external GPU |
| Motion DiT | Wan 2.2 TI2V-5B / I2V-A14B | Apache-2.0 | external GPU |
| Lip-sync | MuseTalk (audio-conditioned, real vocal) | MIT | external GPU |
| Interpolation | RIFE | MIT | external GPU |
| Upscale | Real-ESRGAN | BSD-3-Clause | external GPU |
| Assembly/mux | FFmpeg LGPL build | LGPL-2.1+ | device/external |
| Landmarks/QA | MediaPipe | Apache-2.0 | on-device |

Sketch-only in her registry, never paid: FLUX dev, LatentSync
(detector terms), Hunyuan (EU/UK excluded), LTX (competitor
clause), free-tier closed platforms (proof only). Re-read primary
licence before first paid use.

Compute today is named plainly: free GPU notebook / ZeroGPU /
user's computer / rented GPU when revenue pays. That is compute,
not capability dependence — director, identity lock, prompt law,
lip stage and QA gates are hers and portable. No diffusion in APK;
phone directs, assembles, QA-checks.

## Laws in code (free_agent/diffusion.py)

Integrated living face/body (never still+moving mouth); living
background measured outside the subject box (frozen backdrop
fails); one verb per lyric phrase; static locked camera for
whole-body; his audio only voice (generated stripped, real muxed,
words exact); character/lip-sync measured gates vs the Veo
reference measurements (frame-diff mean 3.60, frozen 0/192,
identity drift 0.101 on the 25 Dec basketball take). Below the
measurements the standard is never claimed met.

## Basketball attempt, 25 Dec night — honest wall

Director prompt + pipeline plan built and licence-gated; plate =
full-body indigo court first frame. Wan motion stage attempted on
two free ZeroGPU Spaces running open Wan weights:
zerogpu-aoti-wan2-2-fp8da (SSE 404) and prithivmlmods-wan2-2-fast
("You have exceeded your ZeroGPU runs limit. Authenticate with a
Hugging Face token for more quota"). Anonymous quota is exhausted;
local VM has no GPU and 7GB RAM (Wan TI2V-5B needs 24GB VRAM
official / ~6GB GGUF quantised on GPU). No clip was produced and
none is claimed. Single unlock: a free Hugging Face token in her
vault (his one step), or a Kaggle/Modal workspace; then the staged
job runs unchanged. Until then Flow/Veo Lite free allowance stays
the reference production route, PixVerse the quality floor.
