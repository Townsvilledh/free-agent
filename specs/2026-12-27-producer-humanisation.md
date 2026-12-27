# Producer humanisation spec — groove, velocity, swing, imperfection

Date: 2026-12-27. For `free_agent/producer_engine.py` (spec only; no code
changed by this document). Context: Ethuram graded boom-bap v1 "trash",
v2 drums "improved a little, not enough" — zeros-and-ones feel. Diagnosis
this spec attacks: hits that are (a) on a mathematically perfect grid,
(b) at near-identical velocity, (c) from an identical sample/synth voice,
(d) with swing applied as one constant delay to everything. A human
drummer is none of those, but is also not random: deviations are
*structured* — correlated within a bar, different per limb/instrument,
and locked to accents. Humanise = structured deviation, never white
noise sprinkled on a grid.

Reference data, licence-clean: Groove MIDI Dataset (Google Magenta,
CC BY 4.0) starter subset in `~/workspace/tra-ap/lille-sounds/midi/groove/`
— real drummers, expressive timing + velocity. Use it to *measure* the
distributions below per style before locking constants; the numbers here
are starting ranges from boom-bap/funk practice, to be fitted against
that corpus, not asserted as measured fact.

## 1. Timing model (per hit)

Final onset = grid time
  + instrument groove offset (constant per track, §3)
  + swing delay (position-dependent, §4)
  + phrase drift (slow, correlated, §2)
  + per-hit jitter (small, truncated, §2)
  + flam/drag offset where written (§6)

All offsets in milliseconds, converted at render: `samples = ms/1000*SR`.
Never quantise the result back to the step grid.

## 2. Jitter distributions — correlated, truncated, per instrument

Per-hit jitter: truncated normal, mean 0, hard clamp at ±2.5σ.
Uniform random is banned (it sounds like sloppiness, not feel, and has
no centre). σ by instrument and role (boom bap, 85–95 BPM):

| Voice | σ (ms) | Clamp | Notes |
|---|---|---|---|
| Kick (main) | 4 | ±10 | Tightest; kick is the anchor bass locks to |
| Snare backbeat (2 & 4) | 5 | ±12 | Plus laid-back offset, §3 |
| Ghost snare | 7 | ±16 | Looser than backbeat |
| Closed hat 8ths | 5 | ±12 | Accent pattern carries feel, §5 |
| Closed hat 16ths (offbeat) | 7 | ±16 | Swing does most of the work |
| Open hat | 6 | ±14 | |
| Shaker/perc 16ths | 8 | ±18 | Percussion breathes most |
| Ride | 6 | ±14 | |
| Crash | 8 | ±18 | Downbeat crash may push early, §3 |
| Tom fills | 7 | ±16 | Fills accelerate slightly, §6 |
| Bass note (locked) | = kick jitter of its step | — | Copy, don't re-roll: lock means same deviation |
| Chop/sample trigger | 6 | ±14 | Chops follow hat swing, own jitter |

Phrase drift: one slow random walk per bar, step σ 1.5 ms/bar, clamped
±6 ms, shared by all voices (the whole kit leans together), resetting
toward 0 at section boundaries (×0.5). This is the difference between
"human" and "quantised with noise": bar-level correlation.

Tempo feel: optional ±0.4% linear tempo ramp across a section
(verse drags, hook pushes). Off by default; plan field `tempo_feel`.

Seeded RNG only: same plan + seed ⇒ identical render (reproducibility
for grading). Jitter draws come from the plan seed, never wall clock.

## 3. Groove offsets — the pocket (constant per voice, per genre)

These are the signature. Boom bap starting pocket (ms, + = late):

- Snare backbeat: **+12 to +20** (laid back; v2 already does some —
  make it a named plan value, not a constant buried in code)
- Kick: 0 to +4 (on or a hair behind; never ahead of snare pocket)
- Hats: −4 to +2 (slightly ahead of snare = the classic Dilla/MPC lean:
  hats rush, snare drags, kick sits between)
- Ghosts: +8 to +16 (drag with the snare family)
- Crash on 1: −6 to 0 (push into the downbeat)
- Bass: follows its kick exactly; bass-only notes +4
- Shaker: −2 (shakers lead)

Genre pockets as data (plan `pocket` overrides): funk = snare +4,
hats −6, kick −2 (tighter, forward); afrobeat = hats 0, shaker −4,
kick +2, snare +6, high perc σ; soul/jazz = snare +10, ride swing-led;
trap = hats 0 jitter σ 2 (machine feel is the genre — humanise least,
velocity rolls instead). Never one pocket for every genre.

## 4. Swing curves — not one constant delay

Definition (MPC): swing % = position of the offbeat 16th within its
8th-note pair. 50% = straight, 66.7% = triplet, MPC boom-bap pocket
54–62%. Delay for offbeat 16th at step s (odd s):
`delay = (swing − 0.5) × step_duration × 2` — v2's formula; keep it,
but apply per-voice swing amount, not globally:

| Voice | Swing amount (× plan swing) |
|---|---|
| Hats/shaker/perc 16ths | 1.0 (full) |
| Ghost snare | 0.85 |
| Chops | 0.8 |
| Kick on odd 16th | 0.5 (kick resists swing) |
| Snare backbeat | 0 (backbeat is the reference; pocket offset instead) |
| Bass on odd 16th | matches its kick |

Curve shape options (plan `swing_curve`):
- `mpc` (default): only odd 16ths move (above).
- `triplet-lean`: odd 16ths move, and the following even 16th pulls
  back 15% of the delay (rolling triplet feel).
- `dilla`: swing amount itself drifts per bar, ±3 percentage points
  random walk (clamped 52–66%), hats and snare pocket drift in
  opposite phase. This is the "drunk" feel; use sparingly, it is a
  genre statement, not a default.
- Velocity coupling: softer offbeat hats swing *more* (+ up to 10% of
  delay at velocity < 50) — drummers lay soft notes back.

8th-note swing (shuffle/blues) is a different grid: plan field
`swing_grid: 16 | 8`; do not fake shuffle with 16th swing.

## 5. Velocity pools — accents are the groove

Velocity is MIDI 1–127 in the plan/humaniser; gain mapping at render:
`gain_dB = 40 × log10(v/127)` (≈ −6 dB at v=90, −12 dB at v=63,
−20 dB at v=40), then per-voice trim. Sample layer selection by
velocity band (starter library layers are named `vlN`): map v to the
nearest recorded layer, gain-trim the remainder — never pitch-shift a
loud layer down to fake a ghost.

Accent patterns (multipliers on base velocity, 16 steps, boom bap hats):
`1.00 .62 .82 .58 | .95 .60 .85 .66 | 1.00 .62 .82 .58 | .92 .68 .88 .72`
Downbeat strongest, the "e/a" 16ths ghosted, slight lift into the
snare. Rotate/vary per bar: pattern phase and depth (±20%) drift so
bar 4 ≠ bar 1.

Per-voice velocity pools (draw truncated normal around role centre):

| Role | Centre | σ | Range |
|---|---|---|---|
| Kick main | 112 | 7 | 96–127 |
| Kick pickup/ghost kick | 78 | 9 | 58–96 |
| Snare backbeat | 116 | 6 | 102–127 |
| Snare ghost | 34 | 9 | 16–54 |
| Snare flam grace | 48 | 8 | 32–66 |
| Hat closed accent | 96 | 8 | 78–114 |
| Hat closed offbeat | 58 | 10 | 38–80 |
| Hat open | 88 | 9 | 68–108 |
| Hat pedal/chik | 64 | 8 | 48–82 |
| Ride | 84 | 8 | 64–104 |
| Crash | 108 | 9 | 88–127 |
| Shaker down / off | 82 / 52 | 8/9 | — |
| Tom fill | 92→118 ramp | 7 | fills crescendo |
| Clap layer (on snare) | 70 | 10 | layer, §7 |

Bar-level dynamics: velocity centre walks ±6 per bar (clamped),
hook +6 vs verse, last bar before a drop +4 with fill, first bar
after drop −4 then recover. Identical velocity across a bar is a
gate failure (hat velocity CV ≥ 0.18; v2 measured 0.367 — keep ≥0.2).

## 6. Ghost notes, flams, drags, fills

- Ghost placement: candidate 16ths are the two steps before each
  backbeat and the step after it (e.g. steps 2,3,5 and 10,11,13 in
  0-based 16ths around snares on 4,12 — tune per pattern), probability
  0.35–0.6 each, never on a kick step, never two bars identical.
  Ghosts use the lowest snare layer (starter: `snare_center_vl1`),
  low-passed darker than backbeat, −14 to −20 dB under backbeat.
- Drag/ruff before backbeat: 2 grace hits at −70 ms and −38 ms,
  velocities 30/44, probability 0.25 on bar 4/8 endings.
- Flam on backbeat: grace hit −28 ms, v≈48, opposite pan 15%,
  probability 0.2, hook more than verse.
- Kick ghosts: soft kick (v 58–80) on the 16th before a main kick,
  probability 0.3 — the "heartbeat" push.
- Hat openings: open hat on the "a" before a downbeat (step 15) or
  before snare, probability by section; choke: closed hat or pedal
  chik cuts open hat (choke group, 30 ms fade) — an open hat ringing
  through the next closed hit is a synth tell.
- Fills: last bar of 4/8, tom/snare fill with velocity ramp and
  timing acceleration (each hit 2–4 ms earlier than grid trend),
  landing crash + kick on 1. Fill density follows section energy.

## 7. Layering — one sample is a tell

- Kick: recorded kick (starter Big Rusty) + synth sub sine 45–60 Hz,
  90–140 ms, gain tied to velocity, phase-aligned to sample transient;
  optional click layer (high-passed tick, −18 dB) for small speakers.
  Boom bap: tune sub to track root (D1≈36.7→use D2 73.4 Hz region,
  short). Mono below 120 Hz.
- Snare: recorded centre hit + body layer (180–220 Hz resonance,
  short) + optional clap/noise snap −10 dB, 8–15 ms late (clap smear),
  hook only. Ghosts: single layer only, darker.
- Hat: single recorded layer per hit, round-robin; tiny pitch jitter
  ±0.7% and high-pass variation per hit. Never layer two hats.
- Round-robin rule: never repeat the same RR sample twice in a row
  for any voice; cycle with seeded shuffle. Same-sample repetition
  ("machine gun") is the #1 zeros-and-ones tell after the grid.
- Per-hit variation on recorded samples: gain from velocity (§5),
  pitch ±0.5% kick/snare, ±1% hats/perc, filter cutoff ±8% — small
  enough to stay the same drum, large enough to kill repetition.
  Recorded velocity layers do most of this work; jitter is seasoning.
- Room: one shared generated room/plate send for kit (pre-delay
  12–25 ms, decay 0.9–1.6 s boom bap), snare > hats > kick send
  levels; dry one-shots in a void read as MIDI, not drums.
- Drum bus: gentle saturation + slow-attack glue compression;
  sidechain ducking of bass/chops by kick (already in v2) with
  release timed to tempo (release ≈ 0.4 × beat).

## 8. Plan fields (additive, backward-compatible)

```json
{
  "pocket_ms": {"snare": 16, "kick": 2, "hat": -3, "ghost": 12, "crash": -4},
  "humanise": {"amount": 1.0, "seed": 42069, "phrase_drift_ms": 6},
  "swing": 0.58, "swing_curve": "mpc", "swing_grid": 16,
  "ghost_density": 0.45, "flam_probability": 0.2,
  "kit": "big-rusty-starter", "tempo_feel": 0.0
}
```
`humanise.amount` scales σ and drift (0 = grid, for trap/machine
genres; 1 = spec values; cap 1.5). Pocket offsets are *not* scaled
by amount — pocket is composition, jitter is performance.

## 9. QA gates (measured, before presenting)

- Hat velocity CV ≥ 0.20; snare backbeat velocity σ ≥ 3.
- Onset deviation from grid: RMS 6–18 ms across kit (0 = machine,
  >25 = sloppy); snare mean offset within pocket ±6 ms.
- No identical RR sample adjacent; no two consecutive bars with
  identical (step, velocity-band, RR) drum pattern.
- Bar-to-bar waveform correlation 0.35–0.75 (related, not identical;
  v2 measured 0.536 — in range).
- Ghost count 2–8/bar in verse; backbeat present on 2 & 4 every
  non-breakdown bar; kick–snare collisions only where written.
- A/B honesty: render humanise amount 0 vs 1; if a listener can't
  tell, the humaniser isn't doing anything — fail internally.

## 10. What not to do

- No uniform-random timing/velocity. No humanising the backbeat off
  its pocket. No pitch-jittering a sample into a different drum.
- No "humanise" button that only adds jitter: pocket + accents +
  ghosts + RR + layers are the feel; jitter alone is noise on a grid.
- Trap/drill/machine genres: humanise amount 0–0.3 by design; forcing
  boom-bap feel on them is its own kind of wrong.
