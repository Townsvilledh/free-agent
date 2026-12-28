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
        freeBytes: Long, metered: Boolean?,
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
        if (metered != false && !meteredConsent)
            return false to
            (if (metered == true)
                "This connection is metered; "
             else "Metered state unknown, treated " +
                "as metered; ") +
            "downloading ${model.label} needs your " +
            "metered-data consent first."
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


    /** Deterministic preflight checks, mirroring
     *  miniagent.py: device tier, model-file state,
     *  metered/consent state. Unknown facts fail
     *  closed: unknown RAM fits nothing, unknown
     *  metered is treated as metered, an unhashed
     *  model file is not verified. */
    data class DeviceTier(
        val ramTierGb: Int, val ramClass: String,
        val storageFreeBytes: Long,
        val storageTier: String,
        val fitsModelIds: List<String>,
        val recommendedModelId: String?)

    /** Nominal RAM tier from totalMem, which
     *  understates marketed RAM: a tier is credited
     *  from half a GiB below it (4 GB phone at
     *  ~3.7 GiB is tier 4, not 3). Unknown = 0. */
    fun ramTierGb(totalRamBytes: Long): Int {
        if (totalRamBytes <= 0) return 0
        val gib = 1024L * 1024 * 1024
        var tier = 1
        for (nominal in listOf(2, 3, 4, 6, 8, 12,
            16, 24, 32)) {
            if (totalRamBytes * 2 >=
                (2L * nominal - 1) * gib) tier = nominal
        }
        return tier
    }

    fun deviceTier(ramGb: Int, freeBytes: Long,
        ramBytes: Long = 0L): DeviceTier {
        val tierGb = when {
            ramBytes > 0 -> ramTierGb(ramBytes)
            ramGb > 0 -> ramGb
            else -> 0 }
        val free = if (freeBytes > 0) freeBytes else 0L
        val needs = MODELS.map {
            (it.bytes * 1.1).toLong() }.sorted()
        val storageTier = when {
            free < needs[0] -> "insufficient"
            free < needs[1] -> "entry"
            free < needs.last() -> "standard"
            else -> "ample" }
        val ramClass = when {
            tierGb <= 0 -> "unknown"
            tierGb < 3 -> "below_minimum"
            tierGb == 3 -> "entry"
            tierGb < 6 -> "standard"
            else -> "high" }
        val fits = offered(tierGb, free)
        return DeviceTier(tierGb, ramClass, free,
            storageTier, fits.map { it.id },
            fits.maxByOrNull { it.bytes }?.id)
    }

    fun modelById(id: String?): Model? =
        MODELS.firstOrNull { it.id == id }

    /** Presence/hash state: only exact catalogue
     *  size + exact pinned SHA-256 is "verified". */
    fun modelFileState(model: Model?,
        present: Boolean, sizeBytes: Long?,
        sha256Hex: String?): String = when {
        !present -> "absent"
        model == null -> "unknown_model"
        sizeBytes == null -> "present_size_unknown"
        sizeBytes != model.bytes -> "size_mismatch"
        sha256Hex.isNullOrEmpty() -> "hash_unverified"
        !modelVerify(model, sha256Hex) ->
            "hash_mismatch"
        else -> "verified" }

    /** Metered-download consent state; metered is
     *  tri-state (null = unknown, treated as
     *  metered). Returns state to missing consents. */
    fun consentState(downloadBytes: Long,
        metered: Boolean?, downloadConsent: Boolean,
        meteredConsent: Boolean = false
    ): Pair<String, List<String>> {
        val meteredState = when (metered) {
            true -> "metered"
            false -> "unmetered"
            null -> "unknown" }
        val missing = mutableListOf<String>()
        if (downloadBytes > 0) {
            if (!downloadConsent)
                missing += "download_consent"
            if (meteredState != "unmetered" &&
                !meteredConsent)
                missing += "metered_consent"
        }
        val state = when {
            downloadBytes <= 0 -> "not_needed"
            "download_consent" in missing ->
                "download_consent_needed"
            "metered_consent" in missing ->
                if (meteredState == "unknown")
                    "metered_unknown_consent_needed"
                else "metered_consent_needed"
            else -> "granted" }
        return state to missing
    }

    fun meteredState(metered: Boolean?): String =
        when (metered) {
            true -> "metered"
            false -> "unmetered"
            null -> "unknown" }

    data class Preflight(
        val verdict: String, val gates: List<String>,
        val ramTierGb: Int, val storageTier: String,
        val recommendedModelId: String?,
        val installedModelId: String?,
        val modelFileState: String,
        val downloadBytes: Long,
        val meteredState: String,
        val consentState: String)

    /** Full preflight, mirrors miniagent.preflight:
     *  READY_PHONE_UNPROVEN only with an ABI-matching
     *  pack, exact engine files (when listed), and a
     *  catalogue model fitting the RAM tier at exact
     *  size with pinned SHA-256 verified (legacy
     *  verified flag only when no file facts given). */
    fun preflight(
        ramGb: Int, freeBytes: Long,
        deviceAbis: List<String>,
        metered: Boolean?, downloadConsent: Boolean,
        meteredConsent: Boolean = false,
        enginePackInstalled: Boolean = false,
        modelInstalledId: String = "",
        modelSha256Verified: Boolean = false,
        ramBytes: Long = 0L,
        modelFilePresent: Boolean? = null,
        modelFileBytes: Long? = null,
        modelFileSha256: String? = null,
        enginePackFiles: List<String>? = null
    ): Preflight {
        val tier = deviceTier(ramGb, freeBytes,
            ramBytes)
        val tierGb = tier.ramTierGb
        val free = tier.storageFreeBytes
        val pack = EnginePack.packFor(deviceAbis)
        val chosen = modelById(
            tier.recommendedModelId)
        val gates = mutableListOf<String>()
        if (tierGb <= 0) gates +=
            "device RAM unknown — no model tier " +
                "can be credited"
        if (pack == null) gates +=
            "no engine pack for this phone's ABI"
        else if (pack.sha256.length != 64) gates +=
            "engine pack checksum not pinned"
        if (chosen == null && tierGb > 0) gates +=
            "no catalogue model fits $tierGb GB RAM " +
                "tier / ${free / (1024 * 1024)} MB " +
                "free (storage tier " +
                "${tier.storageTier})"
        if (chosen != null &&
            chosen.sha256.length != 64) gates +=
            "${chosen.label} checksum not pinned"

        var engineInstalled = enginePackInstalled
        if (enginePackFiles != null) {
            val (state, detail) =
                EnginePack.installedState(
                    enginePackFiles)
            engineInstalled = state == "complete"
            if (enginePackInstalled &&
                !engineInstalled) gates +=
                "engine pack files $state" +
                    if (detail.isEmpty()) ""
                    else ": $detail"
        }

        val installed = modelById(
            modelInstalledId.ifEmpty { null })
        val fileFacts = modelFilePresent != null ||
            modelFileBytes != null ||
            modelFileSha256 != null
        val fstate = when {
            fileFacts -> modelFileState(installed,
                modelFilePresent
                    ?: modelInstalledId.isNotEmpty(),
                modelFileBytes, modelFileSha256)
            modelInstalledId.isNotEmpty() ->
                if (modelSha256Verified &&
                    installed != null) "verified"
                else "hash_unverified"
            else -> "absent" }
        val modelReady = installed != null &&
            fstate == "verified" &&
            installed.minRamGb <= tierGb
        when {
            modelInstalledId.isNotEmpty() &&
                installed == null -> gates +=
                "installed model " +
                    "'$modelInstalledId' is not in " +
                    "the catalogue — treated as absent"
            installed != null &&
                installed.minRamGb > tierGb -> gates +=
                "installed model ${installed.label} " +
                    "needs ${installed.minRamGb} GB " +
                    "RAM tier; this phone is " +
                    "$tierGb GB tier"
            modelInstalledId.isNotEmpty() &&
                fstate != "verified" -> gates +=
                "installed model file $fstate — " +
                    "treated as absent until exact " +
                    "size + pinned SHA-256 verify" }

        var total = 0L
        var needFree = 0L
        if (pack != null && !engineInstalled) {
            total += pack.bytes
            needFree += pack.bytes * 3 }
        if (chosen != null && !modelReady) {
            total += chosen.bytes
            needFree += (chosen.bytes * 1.1).toLong() }
        if (total > 0 && free < needFree) gates +=
            "insufficient free storage for " +
                "download + install headroom: need " +
                "${needFree / (1024 * 1024)} MB " +
                "free, have ${free / (1024 * 1024)} MB"
        val (consent, missing) = consentState(
            total, metered, downloadConsent,
            meteredConsent)
        if ("download_consent" in missing) gates +=
            "download consent not given " +
                "(${total / (1024 * 1024)} MB total, " +
                "optional and deletable)"
        if ("metered_consent" in missing) gates +=
            if (meteredState(metered) == "metered")
                "metered connection: metered-data " +
                    "consent not given"
            else "metered state unknown, treated " +
                "as metered: metered-data consent " +
                "not given"
        val ready = pack != null && engineInstalled &&
            modelReady && gates.isEmpty()
        return Preflight(
            when {
                ready -> "READY_PHONE_UNPROVEN"
                gates.isNotEmpty() -> "BLOCKED"
                else -> "DOWNLOAD_PLAN_READY" },
            gates, tierGb, tier.storageTier,
            chosen?.id, installed?.id, fstate, total,
            meteredState(metered), consent)
    }

    /** 1.0.80 phone proof path, mirrors miniagent.py
     *  preflight/fallback_honesty/proof_checklist.
     *  Legacy boolean form: READY still requires a
     *  fitting model — a verified flag alone on a
     *  phone no model fits is BLOCKED, never ready. */
    fun preflightVerdict(
        ramGb: Int, freeBytes: Long,
        enginePackInstalled: Boolean,
        modelInstalled: Boolean,
        modelSha256Verified: Boolean,
        downloadConsent: Boolean,
        metered: Boolean?, meteredConsent: Boolean
    ): Pair<String, List<String>> {
        val gates = mutableListOf<String>()
        val fits = offered(ramGb, freeBytes)
        if (fits.isEmpty()) gates +=
            "no catalogue model fits this phone"
        val needsDownload = !enginePackInstalled ||
            !modelInstalled ||
            (modelInstalled && !modelSha256Verified)
        if (needsDownload && !downloadConsent)
            gates += "download consent not given " +
                "(optional and deletable)"
        if (needsDownload && metered != false &&
            !meteredConsent)
            gates += if (metered == true)
                "metered-data consent not given"
            else "metered state unknown, treated " +
                "as metered: metered-data consent " +
                "not given"
        if (modelInstalled && !modelSha256Verified)
            gates += "installed model checksum not " +
                "verified — treated as absent"
        val ready = enginePackInstalled &&
            modelInstalled && modelSha256Verified &&
            fits.isNotEmpty()
        return when {
            ready && gates.isEmpty() ->
                "READY_PHONE_UNPROVEN" to gates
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

    data class ProofBoard(
        val passed: Int, val stale: Int,
        val failed: Int, val proven: Boolean,
        val nextStep: String?)

    /** Proof board parity with miniagent.py: stale
     *  (>30d, undated, or future beyond skew) and
     *  failing steps are counted and the exact next
     *  phone step is named, never a bare fraction. */
    fun proofBoard(
        observations: Map<String, Boolean>,
        observedAtS: Map<String, Long>,
        nowS: Long
    ): ProofBoard {
        var passed = 0; var stale = 0; var failed = 0
        var next: String? = null
        for (step in PROOF_STEPS) {
            val state = when {
                observations[step] == false -> "fail"
                observations[step] != true -> "not_run"
                observedAtS[step]?.let {
                    nowS - it in -300..30L * 24 * 3600
                } == true -> "pass"
                else -> "stale" }
            when (state) {
                "pass" -> passed++
                "stale" -> stale++
                "fail" -> failed++ }
            if (state != "pass" && next == null)
                next = "$step ($state)"
        }
        return ProofBoard(passed, stale, failed,
            passed == PROOF_STEPS.size, next)
    }

    /** Settings surface (1.0.92): the deterministic
     *  preflight verdict + proof board, shown where
     *  the user decides downloads. Never claims
     *  on-device answers: READY_PHONE_UNPROVEN and
     *  an unproven board say so in plain words, and
     *  every gate is named, not hidden behind a
     *  bare status line. */
    fun settingsSurface(
        pf: Preflight, board: ProofBoard): String {
        val head = when (pf.verdict) {
            "READY_PHONE_UNPROVEN" ->
                "Mini-agent: ready to prove on " +
                    "this phone — no local answer " +
                    "is claimed until the proof " +
                    "checklist passes here."
            "DOWNLOAD_PLAN_READY" ->
                "Mini-agent: download plan ready " +
                    "(${pf.downloadBytes / (1024 * 1024)} MB, " +
                    "optional and deletable)."
            else ->
                "Mini-agent: blocked on this " +
                    "phone for now."
        }
        val gates = if (pf.gates.isEmpty()) ""
            else "\nGates: " +
                pf.gates.joinToString("; ") + "."
        val proof = if (board.proven)
            "\nPhone proof: ${board.passed}/" +
                "${PROOF_STEPS.size} passed, fresh."
        else
            "\nPhone proof: ${board.passed}/" +
                "${PROOF_STEPS.size} passed" +
                (if (board.stale > 0)
                    ", ${board.stale} stale" else "") +
                (if (board.failed > 0)
                    ", ${board.failed} failed" else "") +
                (board.nextStep?.let {
                    "; next step $it" } ?: "") + "."
        return head + gates + proof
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
