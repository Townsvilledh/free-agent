# inference-economics

Study queue folded 28 Dec 2026 from RitOnchain
llm-inference-engineering (text/figures CC BY 4.0, code MIT per
its README; GitHub metadata NOASSERTION, so verify in-repo
before reuse). Own-written. Its hardware/speedup figures were
not re-measured by its author: every number is a lead to verify
against vendor pages or your own run, never a fact to quote.

## Route choice by unit economics
Choose an inference route by measured cost per finished unit —
per track, per clip, per answer — not by model size or launch
claims: weights + KV/activation memory vs available VRAM,
quantization level and its quality cost, batch/sequence shape,
tokens or frames per second on the actual GPU, quota and queue
time on free tiers, and failure/retry rate. A free GPU that
queues for hours or OOMs mid-render is not free.

## Quantization and speculative serving
Quantization trades precision for memory and bandwidth: check
what the format (GGUF Q4/Q5/Q8, FP8, INT8) does to output
quality on your own fixture before adopting it, and record the
exact quant in provenance. Speculative decoding and draft
models only help when acceptance rate is measured; serving
engines (continuous batching, paged KV) matter at concurrency,
not for a single phone-directed job. Kernels and MoE cluster
material is curriculum, not a reason to rent hardware.

## Fit to Lille routes
Apply the maths before rendering: ACE-Step/HeartMuLa companion
music, Wan motion, Z-Image/FLUX plates — estimate VRAM at the
chosen quant, steps x seconds-per-step on the target free GPU
(Kaggle T4, ZeroGPU), quota reset windows, and download size
against the user's data. Pick the smallest route that passes
the quality gate; label companion/model-rendered output plainly;
study is not shipped capability until measured on her routes.

## Optimisation tooling and free-GPU first route (28 Dec)
Model-optimisation toolkits (Microsoft Olive class: quantise,
fine-tune, ONNX export, per-hardware passes) are study routes
for shrinking ACE-Step/HeartMuLa/visual models to free-GPU and
small-hardware fit — audit licence, measure quality on own
fixtures, never ship a quant unmeasured. Future open model
stacks (Nemotron language, Cosmos world models class) are
curriculum only until licence, weights and hardware fit are
verified; nothing is installable on a post's say-so. First
route for GPU jobs is Kaggle free tier (30h/week, dual T4
16GB class, no card, weekly refresh — verify current terms at
run time): batch renders inside quota, checkpoint outputs,
and treat quota as a budget line in the route choice.
