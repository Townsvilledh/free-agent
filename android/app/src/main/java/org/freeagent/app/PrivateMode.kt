package org.freeagent.app

/**
 * ON-DEVICE MINI-AGENT / PRIVATE MODE (v1.0.52 spike)
 * — pure logic mirroring free_agent/miniagent.py.
 * Verdict: models fit the A12 on paper; the native
 * lane is dispatch-proven green (run 9696023, pinned
 * NDK, both ABIs) and pinned llama.cpp/whisper.cpp
 * source (MIT) now builds in it per ABI, measured —
 * but no engine ships in this APK yet (JNI glue +
 * phone proof remain; vendored .so banned). Plumbing:
 * catalogue, RAM/storage/metered gates, deletable
 * downloads, Private routing (T0-only, escalation only
 * with exact-payload consent, never a gate on ordinary
 * chat). Never claims a local model answered.
 */
object PrivateMode {
    data class Model(val id: String, val label: String,
        val bytes: Long, val ramMb: Int, val minRamGb: Int,
        val url: String = "", val sha256: String = "")

    // v1.0.58: official HF GGUF at pinned revisions,
    // SHA-256 verified by streamed download hash on
    // host 2026-12-15; unpinned = not offered.
    val MODELS = listOf(
        Model("smollm2-360m-q8", "SmolLM2 360M",
            386404992L, 650, 3,
            "https://huggingface.co/HuggingFaceTB/" +
            "SmolLM2-360M-Instruct-GGUF/resolve/" +
            "593b5a2e04c8f3e4ee880263f93e0bd2901ad47f/" +
            "smollm2-360m-instruct-q8_0.gguf",
            "48ab3034d0dd401fbc721eb1df3217902" +
            "fee7dab9078992d66431f09b7750201"),
        Model("qwen2.5-0.5b-q4", "Qwen2.5 0.5B",
            491400032L, 800, 4,
            "https://huggingface.co/Qwen/" +
            "Qwen2.5-0.5B-Instruct-GGUF/resolve/" +
            "9217f5db79a29953eb74d5343926648285ec7e67/" +
            "qwen2.5-0.5b-instruct-q4_k_m.gguf",
            "74a4da8c9fdbcd15bd1f6d01d621410d31" +
            "c6fc00986f5eb687824e7b93d7a9db"),
        Model("qwen2.5-1.5b-q4", "Qwen2.5 1.5B",
            1117320736L, 1700, 6,
            "https://huggingface.co/Qwen/" +
            "Qwen2.5-1.5B-Instruct-GGUF/resolve/" +
            "91cad51170dc346986eccefdc2dd33a9da36ead9/" +
            "qwen2.5-1.5b-instruct-q4_k_m.gguf",
            "6a1a2eb6d15622bf3c96857206351ba97e1" +
            "af16c30d7a74ee38970e434e9407e"))

    const val ENGINE_SHIPPED = false
    const val LLAMA_COMMIT =
        "6db3c5787faacdde60a9701c62ee6f317bb6f673"
    const val WHISPER_COMMIT =
        "c331e9ca30b539cb5104150cabd654b6d6cd011c"
    const val ENGINE_NOTE =
        "The on-device engine is not in this build yet. " +
        "The native build lane is dispatch-proven " +
        "(run 9696023 green in the 10-minute cap, " +
        "pinned NDK 26.3.11579264, probe built " +
        "arm64-v8a + armeabi-v7a); llama.cpp and " +
        "whisper.cpp source is pinned by exact commit " +
        "(both MIT), built green both ABIs (run " +
        "9701564) and measured stripped per ABI. " +
        "The engine is a per-ABI download pack " +
        "(arm64 first, consent/space/metered gated, " +
        "SHA-256 verified, deletable), never in the " +
        "APK; JNI inference glue loads llama/whisper " +
        "from the pack by symbol, phone-unproven. " +
        "Private mode " +
        "currently routes private content only to " +
        "zero-retention own-key routes or keeps it " +
        "on the phone, and says so. No model is " +
        "bundled; downloads are optional and " +
        "deletable."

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

    /** Model download gate (v1.0.57): fit, pinned
     *  URL+SHA-256, explicit consent, metered. Empty
     *  checksum = not offered, never invented. */
    fun modelGate(model: Model, ramGb: Int,
        freeBytes: Long, metered: Boolean,
        downloadConsent: Boolean,
        meteredConsent: Boolean = false
    ): Pair<Boolean, String> {
        val (fits, line) = fit(model, ramGb, freeBytes)
        if (!fits) return false to line
        if (model.url.isEmpty() ||
            model.sha256.length != 64)
            return false to "${model.label} checksum " +
                "is not pinned yet, so the download " +
                "is not offered — unverified model " +
                "files never install."
        if (!downloadConsent) return false to
            "${model.label} needs your explicit " +
            "consent before downloading. Optional " +
            "and deletable; never bundled."
        if (metered && !meteredConsent) return false to
            "This connection is metered; downloading " +
            "${model.label} needs your metered-data " +
            "consent first."
        return true to "${model.label} may download; " +
            "its SHA-256 is verified before install " +
            "and it can be deleted any time."
    }

    fun modelVerify(model: Model,
        sha256Hex: String): Boolean =
        model.sha256.length == 64 &&
            sha256Hex.lowercase() == model.sha256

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

    /** Native-engine lane (v1.0.55): dispatch-proven
     *  green (run 9696023); pinned MIT source building
     *  per ABI, measured; engine not in APK yet. */
    fun nativeLaneLine(): String =
        "Native lane: separate pinned-NDK " +
        "(ndk;26.3.11579264) Forgejo job, " +
        "dispatch-proven green (run 9696023), " +
        "building .so from pinned llama.cpp/" +
        "whisper.cpp source (MIT) per ABI with " +
        "size/time measured. Vendored " +
        "prebuilt .so banned; pinned Maven AAR " +
        "rejected (APK bloat, one engine only). " +
        "Meanwhile: own-key Groq Whisper/vision " +
        "and Private T0 routing."


    /** 1.0.80 phone proof path, mirrors miniagent.py
     *  preflight/fallback_honesty/proof_checklist. */
    fun preflightVerdict(
        ramGb: Int, freeBytes: Long,
        enginePackInstalled: Boolean,
        modelInstalled: Boolean,
        modelSha256Verified: Boolean,
        downloadConsent: Boolean,
        metered: Boolean, meteredConsent: Boolean
    ): Pair<String, List<String>> {
        val gates = mutableListOf<String>()
        val fits = offered(ramGb, freeBytes)
        if (fits.isEmpty()) gates +=
            "no catalogue model fits this phone"
        val needsDownload = !enginePackInstalled ||
            !modelInstalled
        if (needsDownload && !downloadConsent)
            gates += "download consent not given " +
                "(optional and deletable)"
        if (needsDownload && metered &&
            !meteredConsent)
            gates += "metered-data consent not given"
        if (modelInstalled && !modelSha256Verified)
            gates += "installed model checksum not " +
                "verified — treated as absent"
        val ready = enginePackInstalled &&
            modelInstalled && modelSha256Verified
        return when {
            ready -> "READY_PHONE_UNPROVEN" to gates
            gates.isNotEmpty() -> "BLOCKED" to gates
            else -> "DOWNLOAD_PLAN_READY" to gates
        }
    }

    fun fallbackHonesty(
        claimedRoute: String, actualRoute: String,
        engineReady: Boolean, modelInstalled: Boolean
    ): Pair<Boolean, String> {
        val claim = claimedRoute.lowercase()
        val claimsLocal = listOf(
            "on-device", "on device", "private",
            "local model", "never left"
        ).any { it in claim }
        val reallyLocal = actualRoute == "on-device" &&
            engineReady && modelInstalled
        if (claimsLocal && !reallyLocal) {
            val label = when (actualRoute) {
                "t0-own-key" -> "Answered via your " +
                    "zero-retention own-key route " +
                    "(not on-device)."
                "escalated-consented" -> "Sent to a " +
                    "public route after you approved " +
                    "the exact text (not private, " +
                    "not on-device)."
                "held-on-phone" -> "Kept on this " +
                    "phone; nothing was sent and no " +
                    "local model answered."
                else -> "Not answered on-device; " +
                    "route was $actualRoute."
            }
            return false to label
        }
        return true to claimedRoute
    }

    val PROOF_STEPS = listOf(
        "pack_checksum", "model_checksum",
        "airplane_answer", "route_label",
        "held_when_removed", "delete_clean",
        "ram_headroom")

    fun proofChecklist(
        observations: Map<String, Boolean>
    ): Pair<Int, Boolean> {
        val passed = PROOF_STEPS.count {
            observations[it] == true }
        return passed to (passed == PROOF_STEPS.size)
    }

    /** 1.0.85 mirror: a pass observed over 30 days
     *  ago (or undated) is stale, not current proof.
     *  Slice C: future-dated beyond clock skew is
     *  stale too — it must not stay fresh forever. */
    fun proofChecklistFresh(
        observations: Map<String, Boolean>,
        observedAtS: Map<String, Long>,
        nowS: Long
    ): Pair<Int, Boolean> {
        val passed = PROOF_STEPS.count {
            observations[it] == true &&
                observedAtS[it]?.let { at ->
                    nowS - at in -300..30L * 24 * 3600
                } == true }
        return passed to (passed == PROOF_STEPS.size)
    }

    fun statusLine(ramGb: Int, freeBytes: Long): String {
        val names = offered(ramGb, freeBytes)
            .joinToString(", ") {
                "${it.label} (${it.bytes / (1024 * 1024)} MB" +
                if (it.sha256.length == 64)
                    ", checksum-pinned download, " +
                    "consent/metered gated, deletable)"
                else ", checksum not pinned, not offered)" }
            .ifEmpty { "none fit this phone yet" }
        return "Private mode: $ENGINE_NOTE Models that " +
            "fit this phone when the engine lands: " +
            "$names. " + nativeLaneLine() + " " +
            EnginePack.line()
    }
}
