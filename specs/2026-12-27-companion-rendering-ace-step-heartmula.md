# Companion rendering verdict — ACE-Step 1.5 / HeartMuLa

Date: 2026-12-27. Companion to
`~/workspace/research_notes/tra-ap-lille-producer-2026-12-27.md`.
All licence/hardware figures verified against primary sources this date
(upstream READMEs + Hugging Face model APIs + GitHub repo metadata).
$0 spent, nothing downloaded, no keys. **Labelling law: audio from
either engine is "companion rendering" — always labelled as such in
project, UI and export metadata, beside Lille's editable MIDI, never
presented as Lille's own synthesis and never replacing the MIDI.**

## Verdict

ACE-Step 1.5 is the rank-1 companion engine; HeartMuLa rank 2.
**Neither runs today on this VM, and neither runs on the Galaxy A12.**
The blocker is hardware, not licence or install: this VM has no GPU
at all and 8 GB RAM. The staged design below is buildable now (queue,
job format, labelling, import path) so that the first user-owned GPU
— or a free GPU session the user controls — plugs in without redesign.
Until then Lille's producer quality must come from samples +
humanisation + her own synth (see humanisation spec), not from
waiting for a GPU.

## Verified facts

### ACE-Step 1.5 — MIT
- Repo: github.com/ACE-Step/ACE-Step-1.5 (GitHub licence MIT, pushed
  2026-12-14). README: "This project is licensed under MIT";
  requirements "Python 3.11-3.12, CUDA GPU recommended (also supports
  MPS / ROCm / Intel XPU / CPU)".
- Weights: huggingface.co/ACE-Step/Ace-Step1.5 — licence `mit`,
  10.09 GB across 28 files (measured via HF API 2026-12-27).
  XL turbo: huggingface.co/ACE-Step/acestep-v15-xl-turbo — `mit`,
  19.95 GB.
- VRAM (upstream README table): ≤6 GB → 2B turbo DiT-only, LM disabled,
  INT8 + full CPU offload ("less than 4GB of VRAM" for DiT);
  6–12 GB → 0.6B LM; 12–16 GB → 1.7B LM; XL (4B) ≥12 GB with
  offload+quantisation, ≥20 GB without; ≥16–24 GB full quality.
- Install (upstream): install `uv`, `git clone
  https://github.com/ACE-Step/ACE-Step-1.5.git`, `uv sync`,
  `uv run acestep` (Gradio :7860) or `uv run acestep-api` (REST API).
  The REST API is the integration surface Lille should target.
- Capability: full songs with vocals from prompt+lyrics, 10 s–10 min,
  repaint/cover/vocal-to-BGM editing, LoRA from a few songs.
  Quality claim "between Suno v4.5 and v5" is developer-reported.

### HeartMuLa (oss-3B) — Apache-2.0
- Repo: github.com/HeartMuLa/heartlib (GitHub licence Apache-2.0,
  pushed 2026-12-08). README: "open-source (Apache 2.0)… generates
  full songs with vocals from your lyrics and style tags";
  "License update: We update the license of this repo and all related
  model weights to Apache 2.0."
- Weights (HF API, 2026-12-27): HeartMuLa-oss-3B-happy-new-year
  `apache-2.0`, 15.75 GB; HeartCodec-oss-20260123 `apache-2.0`,
  6.64 GB. Combined download ≈22.4 GB before the Gen config repo.
- **MuLaCover is CC-BY-NC-4.0 (HF API verified) — excluded** from any
  default/commercial path, exactly as prior research flagged.
- Install (upstream): Python 3.10 recommended, `pip install -e .`,
  `hf download --local-dir './ckpt' 'HeartMuLa/HeartMuLaGen'` +
  oss-3B + HeartCodec, run `examples/run_music_generation.py
  --model_path=./ckpt --version="3B"`. CUDA by default
  (`--mula_device/--codec_device cuda`); `--lazy_load true` for
  single-GPU memory saving; multi-GPU split supported. Upstream
  gives no hard VRAM floor in README; community reports ~8 GB min
  with lazy_load, 16 GB+ comfortable — treat as unverified until
  own test.
- No REST API upstream — a runner wrapper would be ours to write and
  maintain (another reason it is rank 2).

### This VM today (measured 2026-12-27)
- No GPU: no `/dev/nvidia*`, no `/dev/dri`, no `nvidia-smi`.
- CPU: AMD EPYC 9D25 (shared, ~1.5 cores), RAM 8 GB total
  (~1.6 GB available at check), Python 3.12.3, disk ample.
- Consequences: ACE-Step CPU mode exists on paper, but a 2B diffusion
  DiT + 10 GB weights on 1.5 shared cores / 8 GB RAM is not a
  practical render path (hours-scale, OOM risk beside other work) —
  do not attempt it as a "proof"; a timed-out CPU render proves
  nothing about quality. HeartMuLa needs Python 3.10 + ~22 GB
  weights + CUDA-first design; CPU RAM alone (~12 GB+ reported)
  exceeds this VM. Galaxy A12: no — phone is director/MIDI editor.
- Egress note: large downloads from this VM are slow/flaky (observed
  repeated 503/retry on small files today); 10–22 GB weight pulls
  belong on the companion machine, not here.

## Staged runner design (build now, GPU later)

Stage 0 — now, no GPU (all local, $0):
1. Job format: `companion_job.json` {engine, prompt/tags, lyrics,
   duration, seed, reference_midi, bpm, key, label:
   "companion-rendering"} written by Lille from the same plan that
   drives her symbolic render. Queue folder per project; status
   file per job (queued/running/done/failed + engine + weights
   licence + seed). Deterministic status, failures named.
2. Import path: returned WAV lands as a labelled companion track
   beside the MIDI arrangement, with provenance sidecar (engine,
   model, licence, prompt, seed, date, machine). Export metadata
   carries AI/companion disclosure. Similarity/fingerprint check
   before any distribution (model licence ≠ output clearance;
   training provenance is developer-claimed).
3. UI copy: "Companion rendering (ACE-Step, MIT) — generated audio,
   not editable notes. Your MIDI arrangement is unchanged." Never
   "Lille sang/played this" for companion audio.

Stage 1 — first GPU the user controls (own PC ≥6 GB VRAM, or a free
GPU session he opens himself; no rented spend without his word):
- ACE-Step 2B turbo, DiT-only if ≤6 GB, 0.6B LM at 6–12 GB.
  `uv sync` + `uv run acestep-api`; Lille talks REST to it over
  LAN/localhost only; weights downloaded on that machine by the
  user with licence shown, never bundled in APK/repo, no keys.
- Proof gate: Ethuram grades companion takes vs Lille's symbolic
  render on his own lyric set (quality, lyric accuracy, groove).
  Fail = companion stays optional/off, symbolic path is the product.

Stage 2 — ≥12–16 GB VRAM: ACE-Step XL turbo and/or HeartMuLa oss-3B
with `--lazy_load`, A/B both engines on the same job file; keep the
loser out of the default path. LoRA on the artist's own catalogue
only (rights story + style), opt-in per project.

Never: MuLaCover (NC), YuE2/LeVo/MusicGen (NC/academic), Suno/Udio
wrappers (no API, ToS), shipping weights in the app, unlabelled
companion audio, companion audio overwriting MIDI.

## What unblocks it (single steps, his)
One of: (a) a PC/laptop with ≥6 GB NVIDIA VRAM he can leave running
for renders; (b) he opens a free GPU session (e.g. Colab/Kaggle free
tier) and pastes back the tunnel/URL — a one-time step per session,
so it is a proof route, not the product route; (c) nothing — Lille
ships symbolic+sample producer first, companion stays designed-not-
built. Recommendation: (c) now, (b) for the gradeable proof when he
wants to hear the Suno-standard comparison, (a) if companion becomes
a habit.
