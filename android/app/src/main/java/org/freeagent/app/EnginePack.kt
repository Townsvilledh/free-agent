package org.freeagent.app

import android.content.Context
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import java.util.zip.ZipFile
import java.util.zip.ZipInputStream

/**
 * ENGINE DOWNLOAD PACK (v1.0.56) — mirrors
 * free_agent/miniagent.py. Size strategy proven by
 * measurement (run 9701564): stripped totals
 * arm64-v8a 8,604,320 B, armeabi-v7a 6,156,196 B;
 * both in the APK would add 14,760,516 B to every
 * download. So: per-ABI pack, arm64 first, only the
 * phone's ABI offered, explicit consent (space +
 * metered), SHA-256 pinned here and verified before
 * install, deletable, no .so in the APK, no bundled
 * model.
 *
 * Guard rationale: downloaded native code is the
 * sharpest surface in the app, so it installs only
 * from the pinned-checksum pack the user consented
 * to, only allowlisted file names, only under
 * filesDir/engine. The JNI glue is probe-only
 * (version/self-test, no inference claim); whether
 * Android lets this build load .so from filesDir,
 * and any local-model answer, are phone-unproven
 * until the Galaxy A12 run.
 */
object EnginePack {
    data class Pack(val abi: String, val bytes: Long,
        val url: String, val sha256: String)

    const val VERSION = "1.0.57"
    val FILES = listOf(
        "libggml-base.so", "libggml-cpu.so",
        "libggml.so", "libllama.so", "libwhisper.so",
        "liblille_engine_probe.so",
        "liblille_engine_inference.so")
    val PACKS = listOf(
        Pack("arm64-v8a", 3283849L,
            "https://bitcoin-or-nothing.pages.dev" +
            "/lille/engine/lille-engine-arm64-v8a-" +
            "1.0.57.zip",
            "10e6dd96a548c98b88132ccd0ae9ebde8a16b94fc3a4b389117c44128491303e"),
        Pack("armeabi-v7a", 2963849L,
            "https://bitcoin-or-nothing.pages.dev" +
            "/lille/engine/lille-engine-armeabi-v7a-" +
            "1.0.57.zip",
            "462e4fc390b8c7fe6605efbd93dde05f5a5f3fb578312db99ee40b2460a95c95"))

    fun packFor(deviceAbis: List<String>): Pack? =
        PACKS.firstOrNull { it.abi in deviceAbis }

    fun gate(deviceAbis: List<String>, freeBytes: Long,
        metered: Boolean?, downloadConsent: Boolean,
        meteredConsent: Boolean = false
    ): Pair<Boolean, String> {
        val pack = packFor(deviceAbis) ?: return false to
            "No engine pack matches this phone's ABI " +
            "(${deviceAbis.joinToString(", ")
                .ifEmpty { "unknown" }}); packs exist " +
            "for arm64-v8a and armeabi-v7a only."
        if (pack.sha256.length != 64) return false to
            "The ${pack.abi} engine pack checksum is " +
            "not pinned yet, so the download is not " +
            "offered — unverified native code never " +
            "installs."
        if (!downloadConsent) return false to
            "Engine pack (${pack.abi}, " +
            "${pack.bytes / (1024 * 1024)} MB) needs " +
            "your explicit consent before " +
            "downloading. Optional and deletable; no " +
            "model is bundled and no local answer is " +
            "claimed until the phone proves the " +
            "engine loads."
        val need = pack.bytes * 3 // download + installed
        if (freeBytes < need) return false to
            "Engine pack needs ${need / (1024 * 1024)}" +
            " MB free; this phone has " +
            "${freeBytes / (1024 * 1024)} MB."
        if (metered != false && !meteredConsent)
            return false to
            (if (metered == true)
                "This connection is metered; "
             else "Metered state unknown, treated " +
                "as metered; ") +
            "downloading the " +
            "${pack.bytes / (1024 * 1024)} MB " +
            "engine pack needs your metered-data " +
            "consent first."
        return true to
            "Engine pack ${pack.abi} " +
            "(${pack.bytes / (1024 * 1024)} MB) may " +
            "download; its SHA-256 is verified before " +
            "install and it can be deleted any time."
    }

    fun verify(pack: Pack, sha256Hex: String): Boolean =
        pack.sha256.length == 64 &&
            sha256Hex.lowercase() == pack.sha256

    /** 1.0.79 install plan, mirrors miniagent.py:
     *  entry list validated before extraction — only
     *  allowlisted .so basenames exactly once, no
     *  traversal/absolute/undeclared entries, size
     *  bounded. Any refusal deletes the whole pack. */
    fun installPlan(
        entries: List<Pair<String, Long>>,
        pack: Pack?
    ): Pair<Boolean, List<String>> {
        val reasons = mutableListOf<String>()
        val seen = mutableMapOf<String, Long>()
        var total = 0L
        for ((name, size) in entries) {
            val base = name.replace("\\", "/")
            when {
                base != base.substringAfterLast("/") ||
                    ".." in base ||
                    base.startsWith("/") ||
                    base.isEmpty() ->
                    reasons.add(
                        "entry escapes the pack dir: " +
                            name)
                base !in FILES ->
                    reasons.add(
                        "undeclared file in engine " +
                            "pack: $base — refused, " +
                            "whole pack deleted")
                base in seen ->
                    reasons.add("duplicate entry: $base")
                size <= 0 ->
                    reasons.add("bad size for $base")
                else -> { seen[base] = size
                    total += size }
            }
        }
        val missing = FILES.filter { it !in seen }
        if (missing.isNotEmpty()) reasons.add(
            "pack incomplete, missing: " +
                missing.joinToString(", "))
        val cap = (pack?.bytes ?: 0L) * 4
        if (cap > 0 && total > cap) reasons.add(
            "unpacked size $total exceeds 4x the " +
                "catalogue pack size — refused")
        return (reasons.isEmpty()) to reasons
    }

    /** Exact-file state of filesDir/engine/<abi>,
     *  mirrors miniagent.engine_pack_installed_state:
     *  complete only as the exact allowlisted set;
     *  missing/unknown files named in the detail. */
    fun installedState(
        files: List<String>
    ): Pair<String, String> {
        val missing = FILES.filter { it !in files }
        val unknown = files.filter {
            it !in FILES }.distinct().sorted()
        val state = when {
            files.isEmpty() -> "absent"
            missing.isNotEmpty() -> "incomplete"
            unknown.isNotEmpty() ->
                "unknown_files_present"
            else -> "complete" }
        val detail = listOfNotNull(
            if (missing.isEmpty()) null
            else "missing " + missing.joinToString(", "),
            if (unknown.isEmpty()) null
            else "unknown " + unknown.joinToString(", ")
        ).joinToString("; ")
        return state to detail
    }

    fun line(): String {
        val packs = PACKS.joinToString("; ") {
            "${it.abi} ${it.bytes / (1024 * 1024)} MB" +
            if (it.sha256.length == 64)
                " checksum pinned"
            else " checksum not yet pinned" }
        return "Engine download pack (per-ABI, arm64 " +
            "first, consent + space + metered gated, " +
            "deletable, SHA-256 verified before " +
            "install): $packs. Measured stripped " +
            "(run 9701564); both ABIs in the APK " +
            "would add 14,760,516 bytes to every " +
            "download, so no engine .so ships in " +
            "the APK. JNI probe + inference glue " +
            "(dlopen/dlsym llama/whisper) ride in " +
            "the pack; loading/inference on A12 is " +
            "phone-unproven and no local model " +
            "answer is claimed."
    }

    // --- store: filesDir/engine/<abi> ---
    fun dir(ctx: Context, abi: String): File =
        File(ctx.filesDir, "engine/$abi")
            .apply { mkdirs() }

    fun installed(ctx: Context, abi: String): Boolean =
        FILES.all {
            File(dir(ctx, abi), it).let { f ->
                f.exists() && f.length() > 0 } }

    fun installedBytes(ctx: Context, abi: String): Long =
        dir(ctx, abi).listFiles()
            ?.sumOf { it.length() } ?: 0L

    fun delete(ctx: Context, abi: String): Long {
        val n = installedBytes(ctx, abi)
        dir(ctx, abi).deleteRecursively()
        return n
    }

    private fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buf = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(buf)
                if (n < 0) break
                md.update(buf, 0, n)
            }
        }
        return md.digest().joinToString("") {
            "%02x".format(it) }
    }

    /** Download, verify pinned SHA-256, install only
     *  allowlisted .so names. Caller ran the gate. */
    fun download(ctx: Context, pack: Pack,
        progress: (Int) -> Unit,
        done: (String?) -> Unit) {
        Thread {
            val part = File(dir(ctx, pack.abi),
                "pack.zip.part")
            try {
                val client = OkHttpClient.Builder()
                    .connectTimeout(20, TimeUnit.SECONDS)
                    .readTimeout(120, TimeUnit.SECONDS)
                    .build()
                val req = Request.Builder()
                    .url(pack.url).build()
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        done("download answered " +
                            "${resp.code}")
                        return@Thread
                    }
                    val body = resp.body ?: run {
                        done("empty download")
                        return@Thread }
                    var got = 0L
                    body.byteStream().use { input ->
                        part.outputStream().use { out ->
                            val buf = ByteArray(64 * 1024)
                            while (true) {
                                val n = input.read(buf)
                                if (n < 0) break
                                out.write(buf, 0, n)
                                got += n
                                progress((got * 100 /
                                    pack.bytes).toInt()
                                    .coerceIn(0, 100))
                            }
                        }
                    }
                }
                if (!verify(pack, sha256(part))) {
                    part.delete()
                    done("engine pack checksum " +
                        "mismatch — refused, nothing " +
                        "installed")
                    return@Thread
                }
                // Entry list validated BEFORE anything
                // extracts (installPlan): an undeclared,
                // duplicate, traversing or oversized
                // entry refuses the whole pack, even
                // with a matching zip checksum.
                val entries = ZipFile(part).use { zip ->
                    zip.entries().toList().map {
                        it.name to it.size } }
                val (planOk, reasons) =
                    installPlan(entries, pack)
                if (!planOk) {
                    part.delete()
                    done("engine pack refused: " +
                        reasons.joinToString("; ") +
                        " — nothing installed")
                    return@Thread
                }
                ZipInputStream(part.inputStream()).use { zip ->
                    while (true) {
                        val entry = zip.nextEntry ?: break
                        if (entry.name in FILES) {
                            File(dir(ctx, pack.abi),
                                entry.name)
                                .outputStream().use { out ->
                                    zip.copyTo(out) }
                        }
                        zip.closeEntry()
                    }
                }
                part.delete()
                if (!installed(ctx, pack.abi)) {
                    done("engine pack incomplete — " +
                        "missing libraries")
                    return@Thread
                }
                done(null)
            } catch (e: Exception) {
                part.delete()
                done("engine pack download failed: " +
                    (e.message ?: "network"))
            }
        }.start()
    }
}

/** JNI probe glue declarations. The native side
 *  (android/app/src/main/cpp/engine_probe.cpp) is
 *  compiled in the pinned native lane into
 *  liblille_engine_probe.so inside the pack — never
 *  in the APK. Version/self-test only. */
object EngineProbe {
    external fun nativeVersion(): String
    external fun nativeSelfTest(): Int

    /** Load pack libraries in dependency order and
     *  run the probe; honest line either way. */
    fun probe(ctx: Context, abi: String): String {
        if (!EnginePack.installed(ctx, abi))
            return "Engine pack not installed for " +
                "$abi; nothing loaded, no local model " +
                "answer claimed."
        return try {
            for (name in EnginePack.FILES) {
                System.load(
                    File(EnginePack.dir(ctx, abi), name)
                        .absolutePath)
            }
            val version = nativeVersion()
            val selfTest = nativeSelfTest()
            "Engine probe loaded ($abi): $version; " +
                "self-test=$selfTest. Probe only — " +
                "no model inference is claimed."
        } catch (e: Throwable) {
            "Engine probe could not load on this " +
                "phone (${e.javaClass.simpleName}: " +
                "${e.message}); no local model " +
                "answer claimed."
        }
    }
}

/** JNI inference glue declarations (v1.0.57). Native
 *  side (cpp/engine_inference.cpp) compiles in the
 *  pinned native lane into
 *  liblille_engine_inference.so in the pack — never
 *  in the APK. dlopen/dlsym llama/whisper from the
 *  pack; honest unavailable/unproven until a
 *  checksum-verified model + Galaxy A12 proof. */
object EngineInference {
    external fun nativeInferenceVersion(): String
    external fun nativeInferenceStatus(
        llamaPath: String, whisperPath: String,
        modelInstalled: Boolean): String
    external fun nativeGenerate(
        llamaPath: String, whisperPath: String,
        modelPath: String, prompt: String): String
    external fun nativeTranscribe(
        llamaPath: String, whisperPath: String,
        modelPath: String, audioPath: String): String

    val LLAMA_SYMBOLS = listOf(
        "llama_model_load_from_file",
        "llama_load_model_from_file",
        "llama_init_from_model",
        "llama_new_context_with_model",
        "llama_tokenize", "llama_decode")
    val WHISPER_SYMBOLS = listOf(
        "whisper_init_from_file", "whisper_full",
        "whisper_full_get_segment_text")

    fun status(ctx: Context, abi: String,
        modelInstalled: Boolean): String {
        if (!EnginePack.installed(ctx, abi))
            return "ENGINE_UNAVAILABLE: engine pack " +
                "not installed for $abi; no local " +
                "model answer claimed."
        return try {
            for (name in EnginePack.FILES) {
                System.load(
                    File(EnginePack.dir(ctx, abi), name)
                        .absolutePath)
            }
            nativeInferenceStatus(
                File(EnginePack.dir(ctx, abi),
                    "libllama.so").absolutePath,
                File(EnginePack.dir(ctx, abi),
                    "libwhisper.so").absolutePath,
                modelInstalled)
        } catch (e: Throwable) {
            "ENGINE_UNAVAILABLE: inference glue could " +
                "not load on this phone " +
                "(${e.javaClass.simpleName}: " +
                "${e.message}); no local model " +
                "answer claimed."
        }
    }
}
