package org.freeagent.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.util.Base64
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.TimeUnit

/**
 * LIVE VISION, OPT-IN ONLY (v1.0.53): default off,
 * media private by default. Only when the user turned
 * vision on in Settings AND their own Groq key is in
 * the vault does a downscaled (max 1024px) JPEG copy
 * go to Groq's vision model, in the background AFTER
 * the bubble sends (send-first, like voice notes).
 * The description lands as a follow-up naming the
 * route; any failure leaves the honest not-seen
 * marker. Private-classified content never routes
 * here (AttachmentSense.visionRouteGate). Phone-
 * unproven on the Galaxy A12.
 */
object VisionEngine {
    private const val PREFS = "lille_vision"
    private const val KEY_OPT_IN = "vision_opt_in"

    fun optedIn(ctx: Context): Boolean =
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getBoolean(KEY_OPT_IN, false)

    fun setOptedIn(ctx: Context, on: Boolean) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_OPT_IN, on).apply()
    }

    fun hasOwnKey(ctx: Context): Boolean = try {
        !DeviceVault(ctx).getSecret("apikey.groq")
            .isNullOrBlank()
    } catch (e: Exception) { false }

    /** Describe [file] via the opted-in route.
     *  Callback: (description, errorLine) — exactly
     *  one non-null. Never claims seen on failure. */
    fun describe(ctx: Context, file: File,
        caption: String,
        done: (String?, String?) -> Unit) {
        val (ok, line) = AttachmentSense.visionRouteGate(
            optedIn(ctx), hasOwnKey(ctx))
        if (!ok) { done(null, line); return }
        Thread {
            try {
                val key = DeviceVault(ctx)
                    .getSecret("apikey.groq")
                    ?: throw IllegalStateException("no key")
                val jpeg = downscaleJpeg(file)
                    ?: throw IllegalStateException(
                        "could not read image")
                val b64 = Base64.encodeToString(
                    jpeg, Base64.NO_WRAP)
                // v1.0.67: caption is content too — redact
                // before it leaves the phone.
                val safeCaption = Privacy.redact(caption)
                val prompt = if (safeCaption.isNotBlank())
                    "Describe this image for the user, " +
                    "answering their caption: $safeCaption"
                else "Describe this image plainly: " +
                    "what is shown, any text visible."
                val body = JSONObject()
                    .put("model",
                        AttachmentSense.VISION_MODEL)
                    .put("messages", JSONArray().put(
                        JSONObject().put("role", "user")
                            .put("content", JSONArray()
                                .put(JSONObject()
                                    .put("type", "text")
                                    .put("text", prompt))
                                .put(JSONObject()
                                    .put("type", "image_url")
                                    .put("image_url",
                                        JSONObject().put(
                                            "url",
                                            "data:image/jpeg;" +
                                            "base64," + b64))))))
                    .put("max_tokens", 600)
                val client = OkHttpClient.Builder()
                    .connectTimeout(20, TimeUnit.SECONDS)
                    .readTimeout(90, TimeUnit.SECONDS)
                    .build()
                val req = Request.Builder()
                    .url("https://api.groq.com/openai/v1/" +
                        "chat/completions")
                    .header("Authorization", "Bearer $key")
                    .post(body.toString().toRequestBody(
                        "application/json".toMediaType()))
                    .build()
                client.newCall(req).execute().use { resp ->
                    val text = resp.body?.string() ?: ""
                    if (!resp.isSuccessful) {
                        done(null, "Vision route " +
                            "answered ${resp.code}; " +
                            "picture not seen.")
                        return@Thread
                    }
                    val content = JSONObject(text)
                        .optJSONArray("choices")
                        ?.optJSONObject(0)
                        ?.optJSONObject("message")
                        ?.optString("content")?.trim()
                    if (content.isNullOrEmpty()) done(null,
                        "Vision route returned no " +
                        "description; picture not seen.")
                    else done(content, null)
                }
            } catch (e: Exception) {
                done(null, "Vision route failed " +
                    "(${e.javaClass.simpleName}); " +
                    "picture not seen.")
            }
        }.start()
    }

    private fun downscaleJpeg(file: File): ByteArray? {
        val bounds = BitmapFactory.Options().apply {
            inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, bounds)
        if (bounds.outWidth <= 0) return null
        var sample = 1
        while (maxOf(bounds.outWidth, bounds.outHeight) /
            sample > 1024) sample *= 2
        val opts = BitmapFactory.Options().apply {
            inSampleSize = sample }
        val bmp = BitmapFactory.decodeFile(
            file.absolutePath, opts) ?: return null
        val out = ByteArrayOutputStream()
        bmp.compress(Bitmap.CompressFormat.JPEG, 80, out)
        bmp.recycle()
        return out.toByteArray()
    }
}
