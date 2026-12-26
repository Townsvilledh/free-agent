# native-diffusion

Her own diffusion, not third-party dependence. Open weights run on
external compute she controls; rented or free GPU is compute, named
plainly, never capability dependence. The phone directs, assembles
and QA-checks; no diffusion in the APK.

## Stack (licence-verified, re-read primary before paid use)

- Identity plate: Qwen-Image-Edit-2511 (Apache-2.0) or FLUX.1
  schnell (Apache-2.0). FLUX dev is sketch-only, never paid.
- Motion: Wan 2.2 DiT (Apache-2.0), image-to-video from the locked
  plate. Whole clip denoised together, never frame by frame.
- Lip-sync: MuseTalk (MIT), audio-conditioned on the real vocal
  stem, phrase-split, silence muted so the mouth closes between
  phrases. LatentSync/Hunyuan/LTX are sketch-only in her registry.
- Interpolation RIFE (MIT), upscale Real-ESRGAN (BSD-3), assembly
  FFmpeg LGPL build, landmarks/QA MediaPipe (Apache-2.0).

## Laws (enforced in free_agent/diffusion.py, not prompt hope)

1. Integrated living face and body generated together. Never a
   still face with a moving mouth attached, never a pasted face.
2. Living background in every shot: clouds move, light breathes,
   atmosphere and environment move. A frozen backdrop behind a
   living character FAILS QA — background motion is measured
   outside the subject box, not eyeballed.
3. One verb per lyric phrase. Groove by phrase and section, never
   literal word-by-word gestures, never counting/hands-on-hips/
   prayer/held grin.
4. Whole-body shots: static locked camera, head-to-shoes entire
   shot. Push-in crops waist-up and fails framing.
5. His recording is the only voice. Generated audio is stripped,
   the real segment muxed, words verified exact. A mouth timed to
   generated audio but not to the real segment after mux is a fail.
6. Character consistency 100 is a measured gate: identity sampled
   first/middle/last plus contact sheet against the lock pack.
7. Standard is measured against the Veo 3.1 Lite / Seedance
   reference (frame-diff, frozen frames, identity drift, mouth
   correlation at lag 0). Below the measurements, never claim the
   standard met; name the gap and regenerate or re-time once.
8. Free-tier closed-platform output is proof only, never the
   deliverable and never commercial. Source ledger per clip.
9. Grade 2026-12-26: background only a little alive FAILS. Mean
   background change outside the subject box must clear the grade
   bar (Veo reference 1.735, alive 100% of steps); any frozen step
   fails however smooth the subject.
10. Exact word-timing lock through the ending: lyric dissected to
    per-word timestamps, mouth offset measured per word within
    80 ms, last word's error named. A lagging ending fails on its
    own; a good average never rescues it.
