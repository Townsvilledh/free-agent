# local-asr-ears

Folded in 27 Dec 2026 from the Microsoft VibeVoice-ASR-BitNet lead:
CPU-only real-time speech recognition with speaker diarisation and
timestamps, hotword/terminology input, model compressed roughly
4.62GB to 1.58GB, real-time on a few CPU threads, no cloud upload.
Own-written; nothing adopted yet. This is the local-ears pattern:
transcription that never leaves the device or the companion machine,
serving the producer ear (who sang what, when) and the voice
interface. Licence audit first: read the repo licence and the model
weights licence separately — code and weights often differ, and a
weights licence that bars commercial use or redistribution cuts the
route however good the transcript. Verify both from the primary
source before any download is wired into a build.

## Where it runs
1.58GB of weights plus runtime is companion/server class, not a
primary route on a 4GB phone: test on the target handset before
claiming on-device, and default to the companion machine or a
user-owned server with the phone as capture. Say plainly where the
audio went; "local" means the user's own hardware, and any hop to
a machine the user does not own is named as such, never dressed as
on-device. Cloud ASR stays an explicitly labelled optional route,
never the silent fallback.

## Using diarised transcription well
- Diarisation labels speakers; it does not identify them. Map
  speaker labels to names only from evidence in the recording or
  the user's word, and keep the mapping revisable — a wrong name
  attached confidently is worse than "Speaker 2".
- Timestamps are the product: lyric timing, lip-sync, meeting
  actions and edit points all hang off them. Spot-check alignment
  against the waveform at phrase boundaries before building on it;
  drift at the end of a long file is the classic failure.
- Hotwords/terminology input earns its keep on names, project
  vocabulary and lyrics: feed the expected terms, then still verify
  the transcript against the audio for anything load-bearing.
- Confidence honesty: mark low-confidence spans instead of
  smoothing them into fluent invention. A transcript that hides
  its uncertain words poisons every downstream cut and caption.
- Long audio in bounded chunks with overlap, resumable, so an
  interruption never restarts from zero; keep chunk boundaries in
  the output so timestamps stay reconstructable.

## Adoption bar
Licence (code and weights) compatible with AGPL-3.0-or-later
distribution or kept as a clearly separate optional component the
user installs; measured accuracy on real recordings in the user's
languages and accents, not the vendor benchmark; measured speed
and memory on the actual target hardware; offline proof — run it
with networking off and confirm no upload, no telemetry, no
licence phone-home. Until those four are measured, this pack is a
pattern and a test plan, not a shipped ear.

## TinyASR candidate (28 Dec)
Telegram TinyASR (GPL-3.0 verified on HF, int4, ~34MB class,
streaming zipformer) is the A12-fit on-device voice candidate
where Whisper-class models do not fit: offline voice notes and
commands, keyless. Language tags include English but no
Nigerian Pidgin/Yoruba/Igbo/Hausa — Pidgin accuracy is unproven
until tested with a real voice sample; never claim it before
that test. GPL combination terms verified at install.
