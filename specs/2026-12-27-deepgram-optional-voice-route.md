# Deepgram optional voice route (design only, 2026-12-27)

Source lead: X batch2 2026-12-27 (@zefirium): $200 Deepgram credits,
no card, no expiry (corroborated in the research note). **Claim is in
progress elsewhere; this spec handles no key and claims nothing.**

## Route design

- Deepgram slots in as an **optional, own-key** candidate in the existing
  `voice_stt` / `voice_tts` route families (`free_agent/routes.py`),
  alongside groq-whisper (own-key), on-device Whisper, Android on-device
  TTS and edge-tts. It is a voice peripheral, never Lille's brain — the
  brain stays keyless, always.
- If the user claims the credits and chooses to use them, the key goes
  into Lille's encrypted vault as a personal vault entry: **never shipped**
  in the app, repo, prompts or logs, never pasted in chat. No key present
  = route simply absent from the ladder, no nagging, no degraded mode.
- Ladder order keeps free/keyless first (on-device Whisper/TTS), Deepgram
  only where its quality/latency earns it (long audio, noisy recordings,
  voice notes the local model mangles). Credits are finite even with no
  expiry: spend them on work that needs them, meter usage locally, and
  warn before exhaustion rather than failing mid-task.
- Privacy: cloud STT/TTS means audio/text leaves the device. That lane
  needs the user's standing consent for the task type, is named in the
  task record (route used, never content), and is never the silent
  default for private recordings. On-device remains the private default.
- Failure honesty: a Deepgram error falls through to the next route and
  is logged as a route failure; it never blocks the task or gets narrated
  as a capability Lille does not currently have.

## Rejected

- Shipping any Deepgram (or other provider) key in Lille, making voice
  depend on the credits, or counting the $200 as income — it is in-kind
  capacity, valuable only when actually used.
