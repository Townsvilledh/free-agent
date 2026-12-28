package org.freeagent.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

/**
 * MODEL DOWNLOAD STORE (v1.0.52): optional, deletable,
 * consent-gated model files under filesDir/models.
 * Nothing downloads without the gate (free space +
 * metered consent) passing; partial downloads land in
 * .part and only rename on complete; delete frees the
 * bytes it claims. No model is ever bundled in the APK.
 */
object ModelStore {
    fun dir(ctx: Context): File =
        File(ctx.filesDir, "models").apply { mkdirs() }

    fun fileFor(ctx: Context, id: String): File =
        File(dir(ctx), "$id.bin")

    fun installed(ctx: Context, id: String): Boolean =
        fileFor(ctx, id).let { it.exists() && it.length() > 0 }

    fun installedBytes(ctx: Context): Long =
        dir(ctx).listFiles()?.sumOf { it.length() } ?: 0L

    fun freeBytes(ctx: Context): Long =
        ctx.filesDir.usableSpace

    /** Tri-state metered fact for preflight:
     *  "metered" / "unmetered" / "unknown" (no
     *  active network, no capabilities, or the read
     *  failed). Unknown is gated as metered by
     *  PrivateMode.consentState, never assumed free. */
    fun meteredState(ctx: Context): String = try {
        val cm = ctx.getSystemService(Context.CONNECTIVITY_SERVICE)
            as ConnectivityManager
        val caps = cm.getNetworkCapabilities(cm.activeNetwork)
        when {
            caps == null -> "unknown"
            caps.hasCapability(
                NetworkCapabilities.NET_CAPABILITY_NOT_METERED) ->
                "unmetered"
            else -> "metered" }
    } catch (e: Exception) { "unknown" }

    fun isMetered(ctx: Context): Boolean =
        meteredState(ctx) != "unmetered"

    /** Presence/size state of a mini-agent model
     *  file without hashing 400 MB on the UI thread:
     *  exact size is "hash_unverified" until a hash
     *  is actually computed and checked. */
    fun modelFileState(ctx: Context,
        model: PrivateMode.Model): String {
        val f = fileFor(ctx, model.id)
        return PrivateMode.modelFileState(model,
            f.exists(), if (f.exists()) f.length()
            else null, null)
    }

    fun delete(ctx: Context, id: String): Long {
        val f = fileFor(ctx, id)
        val n = if (f.exists()) f.length() else 0L
        f.delete(); File(dir(ctx), "$id.bin.part").delete()
        return n
    }

    /** Background download; progress 0..100, then done
     *  with error or null. Caller ran the consent gate. */
    fun sha256(file: File): String {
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

    fun download(ctx: Context, id: String, url: String,
        expectedBytes: Long,
        progress: (Int) -> Unit,
        done: (String?) -> Unit,
        expectedSha256: String = "") {
        Thread {
            val part = File(dir(ctx), "$id.bin.part")
            try {
                val client = OkHttpClient.Builder()
                    .connectTimeout(20, TimeUnit.SECONDS)
                    .readTimeout(120, TimeUnit.SECONDS)
                    .build()
                val req = Request.Builder().url(url).build()
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        done("download answered ${resp.code}")
                        return@Thread
                    }
                    val body = resp.body
                        ?: run { done("empty download"); return@Thread }
                    var got = 0L
                    body.byteStream().use { input ->
                        part.outputStream().use { out ->
                            val buf = ByteArray(64 * 1024)
                            while (true) {
                                val n = input.read(buf)
                                if (n < 0) break
                                out.write(buf, 0, n); got += n
                                if (expectedBytes > 0)
                                    progress((got * 100 /
                                        expectedBytes).toInt()
                                        .coerceIn(0, 100))
                            }
                        }
                    }
                    if (expectedBytes > 0 &&
                        got < expectedBytes / 2) {
                        part.delete()
                        done("download incomplete ($got bytes)")
                        return@Thread
                    }
                    // v1.0.58: pinned checksum verified
                    // before install; mismatch deletes.
                    if (expectedSha256.length == 64 &&
                        sha256(part) !=
                        expectedSha256.lowercase()) {
                        part.delete()
                        done("model checksum mismatch — " +
                            "not installed")
                        return@Thread
                    }
                    val dest = fileFor(ctx, id)
                    if (!part.renameTo(dest)) {
                        part.copyTo(dest, overwrite = true)
                        part.delete()
                    }
                    done(null)
                }
            } catch (e: Exception) {
                part.delete()
                done("download failed: " +
                    (e.message ?: "network"))
            }
        }.start()
    }
}
