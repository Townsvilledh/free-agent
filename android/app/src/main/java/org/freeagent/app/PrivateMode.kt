package org.freeagent.app

/**
 * ON-DEVICE MINI-AGENT / PRIVATE MODE (v1.0.52 spike)
 * — pure logic mirroring free_agent/miniagent.py.
 * Spike verdict: models fit the A12 on paper, but no
 * native engine ships in this build (no NDK in Forgejo
 * CI, 10-minute hosted job cap, vendored .so would
 * break pinned/no-remote-code). Plumbing ships:
 * catalogue, RAM/storage/metered gates, deletable
 * downloads, Private routing (T0-only, escalation only
 * with exact-payload consent, never a gate on ordinary
 * chat). Never claims a local model answered.
 */
object PrivateMode {
    data class Model(val id: String, val label: String,
        val bytes: Long, val ramMb: Int, val minRamGb: Int)

    val MODELS = listOf(
        Model("smollm2-360m-q4", "SmolLM2 360M",
            270L * 1024 * 1024, 520, 3),
        Model("qwen2.5-0.5b-q4", "Qwen2.5 0.5B",
            400L * 1024 * 1024, 700, 4),
        Model("qwen2.5-1.5b-q4", "Qwen2.5 1.5B",
            1100L * 1024 * 1024, 1700, 6))

    const val ENGINE_SHIPPED = false
    const val ENGINE_NOTE =
        "The on-device engine is not in this build yet " +
        "(native build spike: no NDK in CI, 10-minute " +
        "job cap) — Private mode currently routes " +
        "private content only to zero-retention " +
        "own-key routes or keeps it on the phone, and " +
        "says so. No model is bundled; downloads are " +
        "optional and deletable."

    fun fit(model: Model, ramGb: Int,
        freeBytes: Long): Pair<Boolean, String> {
        if (ramGb < model.minRamGb) return false to
            "${model.label} needs ${model.minRamGb} GB " +
            "RAM; this phone has $ramGb GB — not offered."
        val need = (model.bytes * 1.1).toLong()
        if (freeBytes < need) return false to
            "${model.label} needs ${need / (1024 * 1024)} MB " +
            "free; this phone has " +
            "${freeBytes / (1024 * 1024)} MB."
        return true to
            "${model.label}: ${model.bytes / (1024 * 1024)} MB " +
            "download, ~${model.ramMb} MB RAM while " +
            "answering. Optional, deletable, never bundled."
    }

    fun offered(ramGb: Int, freeBytes: Long): List<Model> =
        MODELS.filter { fit(it, ramGb, freeBytes).first }

    fun privateRoute(hasT0Route: Boolean,
        escalationConsent: Boolean,
        engineReady: Boolean = ENGINE_SHIPPED
    ): Pair<String, String> = when {
        engineReady -> "on-device" to "Answered on this phone."
        hasT0Route -> "t0-own-key" to
            "Answered via your zero-retention own-key route."
        escalationConsent -> "escalated-consented" to
            "Sent to a public route only after you " +
            "approved the exact text."
        else -> "held-on-phone" to
            "Kept on this phone: no on-device model or " +
            "zero-retention route is set up, and nothing " +
            "was sent. Add an own key in Settings or " +
            "approve the exact text to escalate."
    }

    /** Native-engine lane evaluation (v1.0.53):
     *  chosen lane + banned/rejected alternatives.
     *  Unproven until the pinned-NDK job runs green
     *  inside the 10-minute Forgejo cap. */
    fun nativeLaneLine(): String =
        "Native lane: separate pinned-NDK " +
        "(ndk;26.3.11579264) Forgejo job building " +
        ".so from pinned llama.cpp/whisper.cpp " +
        "source — chosen, unproven until it runs " +
        "green inside the 10-minute cap. Vendored " +
        "prebuilt .so banned; pinned Maven AAR " +
        "rejected (APK bloat, one engine only). " +
        "Meanwhile: own-key Groq Whisper/vision " +
        "and Private T0 routing."

    fun statusLine(ramGb: Int, freeBytes: Long): String {
        val names = offered(ramGb, freeBytes)
            .joinToString(", ") {
                "${it.label} (${it.bytes / (1024 * 1024)} MB)" }
            .ifEmpty { "none fit this phone yet" }
        return "Private mode: $ENGINE_NOTE Models that " +
            "fit this phone when the engine lands: " +
            "$names. " + nativeLaneLine()
    }
}
