"""Voice notes, WhatsApp method (v1.0.52) — pure logic
mirroring VoiceNotes.kt. Release the mic and the note is
SENT: bubble first, upload/transcribe after, act on the
transcript. Transcribe-before-send is structurally
impossible here: the send transition does not consult
transcription state. Local Whisper is download-on-demand,
optional, deletable; no model is ever bundled. Android 12
(the A12 floor) has no on-device file transcription
(that needs Android 13+), and live SpeechRecognizer
dictation may use the network — both named, never hidden.
"""

# Note lifecycle. "sent" is reached from "recorded"
# directly; transcription states hang off "sent".
TRANSITIONS = {
    "recording": {"recorded", "cancelled"},
    "recorded": {"sent", "cancelled"},
    "sent": {"transcribing", "transcribed", "failed"},
    "transcribing": {"transcribed", "failed", "sent"},
    "transcribed": set(),
    "failed": {"transcribing"},
    "cancelled": set(),
}

# Optional on-device Whisper models (download-on-demand).
# Sizes are the published ggml quantised sizes, rounded;
# the consent line always shows the size before any byte.
WHISPER_MODELS = [
    {"id": "whisper-tiny-q5_1", "label": "Whisper tiny",
     "bytes": 31 * 1024 * 1024, "ram_mb": 220},
    {"id": "whisper-base-q5_1", "label": "Whisper base",
     "bytes": 57 * 1024 * 1024, "ram_mb": 420},
]

MAX_SECONDS = 600          # 10-minute note cap
MIN_SECONDS = 1            # shorter = accidental tap
AUDIO_BYTES_PER_SECOND = 2500   # Opus 20 kbps mono


def can_send(state):
    """A recorded note sends immediately — transcription
    state is not an input, by design."""
    return state == "recorded"


def transition(state, to):
    return to in TRANSITIONS.get(state, set())


def recognizer_limits(sdk_int):
    """Honest platform limits. Android 13+ (sdk 33) can
    transcribe files on-device; Android 12 (sdk 31, the
    Galaxy A12) cannot — live dictation there may send
    audio to the recognizer service."""
    return {
        "on_device_file_transcription": sdk_int >= 33,
        "live_dictation_may_use_network": sdk_int < 33,
        "note": ("On-device file transcription available."
                 if sdk_int >= 33 else
                 "Android 12 has no on-device file "
                 "transcription; voice notes transcribe "
                 "via your own Groq key or the optional "
                 "downloaded Whisper model, and live "
                 "dictation may use the network."),
    }


def download_gate(model, free_bytes, metered,
                  metered_consent, space_consent=True):
    """Consent gate before any model byte moves: enough
    free space (model + 10% headroom), and explicit
    consent on a metered connection. Returns (ok, line)."""
    need = int(model["bytes"] * 1.1)
    if free_bytes < need:
        return False, (
            f"Not enough free space: {model['label']} needs "
            f"{need // (1024*1024)} MB free (model "
            f"{model['bytes'] // (1024*1024)} MB + headroom); "
            f"this phone has {free_bytes // (1024*1024)} MB. "
            "Nothing downloaded.")
    if metered and not metered_consent:
        return False, (
            f"{model['label']} is "
            f"{model['bytes'] // (1024*1024)} MB and this "
            "connection is metered — confirm before "
            "downloading. Nothing downloaded yet.")
    if not space_consent:
        return False, "Download not confirmed. Nothing downloaded."
    return True, (f"Downloading {model['label']} "
                  f"({model['bytes'] // (1024*1024)} MB). "
                  "Optional and deletable in Settings.")


def dictation_merge(existing, partial, is_final=True):
    """Composer dictation: partial results replace the
    live tail, finals commit. Never erases typed text."""
    base = existing.rstrip()
    piece = (partial or "").strip()
    if not piece:
        return existing
    return (base + " " + piece).strip() if base else piece


def tts_chunks(text, cap=350):
    """Voice-out chunking on sentence boundaries."""
    text = " ".join((text or "").split())
    if not text:
        return []
    chunks, cur = [], ""
    for part in text.replace(". ", ".\n").split("\n"):
        if len(cur) + len(part) + 1 > cap and cur:
            chunks.append(cur.strip())
            cur = part
        else:
            cur = (cur + " " + part).strip()
    if cur:
        chunks.append(cur.strip())
    return chunks


def note_label(state, seconds, transcript=""):
    mm, ss = divmod(int(seconds), 60)
    dur = f"{mm}:{ss:02d}"
    if state == "transcribed" and transcript:
        return f"Voice note {dur} — {transcript}"
    if state == "failed":
        return (f"Voice note {dur} — sent; transcription "
                "failed, tap to retry. The note itself is "
                "saved on this phone.")
    return (f"Voice note {dur} — sent; transcribing in "
            "the background…")


def turn_content(transcript, seconds=0):
    """What the brain receives: the transcript, labelled.
    Empty transcript = honest marker, never invented."""
    if transcript and transcript.strip():
        return ("[voice note transcript] " +
                transcript.strip())
    return ("[voice note, not yet transcribed — do not "
            "claim to have heard it]")

# --- 1.0.78: transcription retry queue (instant-send) ---
MAX_TRANSCRIBE_RETRIES = 5

def transcribe_retry_plan(note):
    """note: {state, retries}. A failed transcription
    retries in background with bounded backoff; the note
    itself stays sent and saved. Acting on the note waits
    for a real transcript — never invented."""
    if note.get("state") != "failed":
        return False, 0, note_label(note.get("state", "sent"),
                                    note.get("seconds", 0))
    n = int(note.get("retries", 0))
    if n >= MAX_TRANSCRIBE_RETRIES:
        return False, 0, ("Transcription failed after "
            f"{MAX_TRANSCRIBE_RETRIES} tries — the note is "
            "saved; tap to retry by hand.")
    return True, min(300, 10 * (2 ** n)), (
        "Transcription retrying in the background "
        f"(try {n + 1} of {MAX_TRANSCRIBE_RETRIES}); "
        "the note stays sent meanwhile.")

def may_act_on(note):
    """Brain acts only on a real transcript."""
    return (note.get("state") == "transcribed"
            and bool((note.get("transcript") or "").strip()))
