package org.freeagent.app

/**
 * VOICE NOTES, WhatsApp method (v1.0.52) — pure logic
 * mirroring free_agent/voice.py. Release the mic and
 * the note is SENT: bubble first, upload/transcribe in
 * the background, act on the transcript.
 * Transcribe-before-send is structurally impossible:
 * canSend does not consult transcription state.
 * Whisper models are download-on-demand, optional,
 * deletable — never bundled. Android 12 (Galaxy A12
 * floor) has no on-device file transcription (13+);
 * live dictation there may use the network. Named.
 */
object VoiceNotes {
    private val TRANSITIONS = mapOf(
        "recording" to setOf("recorded", "cancelled"),
        "recorded" to setOf("sent", "cancelled"),
        "sent" to setOf("transcribing", "transcribed", "failed"),
        "transcribing" to setOf("transcribed", "failed", "sent"),
        "transcribed" to emptySet(),
        "failed" to setOf("transcribing"),
        "cancelled" to emptySet())

    data class Model(val id: String, val label: String,
        val bytes: Long, val ramMb: Int)

    val WHISPER_MODELS = listOf(
        Model("whisper-tiny-q5_1", "Whisper tiny",
            31L * 1024 * 1024, 220),
        Model("whisper-base-q5_1", "Whisper base",
            57L * 1024 * 1024, 420))

    const val MAX_SECONDS = 600
    const val MIN_SECONDS = 1

    fun canSend(state: String): Boolean = state == "recorded"

    fun transition(state: String, to: String): Boolean =
        to in (TRANSITIONS[state] ?: emptySet())

    fun onDeviceFileTranscription(sdkInt: Int): Boolean =
        sdkInt >= 33

    fun recognizerNote(sdkInt: Int): String =
        if (sdkInt >= 33)
            "On-device file transcription available."
        else
            "Android 12 has no on-device file " +
            "transcription; voice notes transcribe via " +
            "your own Groq key or the optional " +
            "downloaded Whisper model, and live " +
            "dictation may use the network."

    /** Consent gate before any model byte moves. */
    fun downloadGate(model: Model, freeBytes: Long,
        metered: Boolean, meteredConsent: Boolean
    ): Pair<Boolean, String> {
        val need = (model.bytes * 1.1).toLong()
        if (freeBytes < need) return false to
            "Not enough free space: ${model.label} needs " +
            "${need / (1024 * 1024)} MB free (model " +
            "${model.bytes / (1024 * 1024)} MB + headroom); " +
            "this phone has ${freeBytes / (1024 * 1024)} MB. " +
            "Nothing downloaded."
        if (metered && !meteredConsent) return false to
            "${model.label} is ${model.bytes / (1024 * 1024)} MB " +
            "and this connection is metered — confirm " +
            "before downloading. Nothing downloaded yet."
        return true to
            "Downloading ${model.label} " +
            "(${model.bytes / (1024 * 1024)} MB). " +
            "Optional and deletable in Settings."
    }

    fun dictationMerge(existing: String, partial: String): String {
        val base = existing.trimEnd()
        val piece = partial.trim()
        if (piece.isEmpty()) return existing
        return if (base.isEmpty()) piece else "$base $piece"
    }

    fun ttsChunks(text: String, cap: Int = 350): List<String> {
        val clean = text.split(Regex("\\s+"))
            .joinToString(" ").trim()
        if (clean.isEmpty()) return emptyList()
        val chunks = mutableListOf<String>()
        var cur = ""
        for (part in clean.replace(". ", ".\n").split("\n")) {
            if (cur.isNotEmpty() &&
                cur.length + part.length + 1 > cap) {
                chunks.add(cur.trim()); cur = part
            } else cur = (cur + " " + part).trim()
        }
        if (cur.isNotEmpty()) chunks.add(cur.trim())
        return chunks
    }

    fun noteLabel(state: String, seconds: Int,
        transcript: String = ""): String {
        val dur = "${seconds / 60}:" +
            (seconds % 60).toString().padStart(2, '0')
        return when {
            state == "transcribed" && transcript.isNotEmpty() ->
                "Voice note $dur — $transcript"
            state == "failed" ->
                "Voice note $dur — sent; transcription " +
                "failed, tap to retry. The note itself " +
                "is saved on this phone."
            else ->
                "Voice note $dur — sent; transcribing " +
                "in the background…"
        }
    }

    fun turnContent(transcript: String): String =
        if (transcript.isNotBlank())
            "[voice note transcript] " + transcript.trim()
        else
            "[voice note, not yet transcribed — do not " +
            "claim to have heard it]"

    // 1.0.78 transcription retry, mirrors voice.py
    const val MAX_TRANSCRIBE_RETRIES = 5
    fun transcribeRetryDelaySeconds(retries: Int): Int =
        minOf(300, 10 * (1 shl retries.coerceIn(0, 5)))
    fun mayRetryTranscription(state: String, retries: Int): Boolean =
        state == "failed" && retries < MAX_TRANSCRIBE_RETRIES
    fun mayActOn(state: String, transcript: String): Boolean =
        state == "transcribed" && transcript.isNotBlank()

}
