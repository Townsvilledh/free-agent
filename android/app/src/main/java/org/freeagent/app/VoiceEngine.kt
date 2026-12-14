package org.freeagent.app

import android.content.Context
import android.content.Intent
import android.media.MediaPlayer
import android.media.MediaRecorder
import android.os.Build
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import org.json.JSONObject
import java.io.File
import java.util.Locale
import java.util.concurrent.TimeUnit

/**
 * VOICE GLUE (v1.0.52): recorder (OGG/Opus, API 29+),
 * player, live dictation (SpeechRecognizer), voice-out
 * (TextToSpeech), background transcription via the
 * user's own Groq key (vault slot apikey.groq) when
 * present. No key + no local engine = the note stays
 * sent-and-saved with an honest label; nothing is
 * uploaded anywhere by default. Phone-unproven on A12.
 */
object VoiceEngine {
    fun voiceDir(ctx: Context): File =
        File(ctx.filesDir, "voice").apply { mkdirs() }

    class Recorder(private val ctx: Context) {
        private var rec: MediaRecorder? = null
        val file: File = File(voiceDir(ctx),
            "note-${System.currentTimeMillis()}.ogg")
        private var startedAt = 0L

        fun start(): Boolean = try {
            val r = if (Build.VERSION.SDK_INT >= 31)
                MediaRecorder(ctx) else
                @Suppress("DEPRECATION") MediaRecorder()
            r.setAudioSource(MediaRecorder.AudioSource.MIC)
            r.setOutputFormat(MediaRecorder.OutputFormat.OGG)
            r.setAudioEncoder(MediaRecorder.AudioEncoder.OPUS)
            r.setAudioSamplingRate(16000)
            r.setAudioEncodingBitRate(20000)
            r.setAudioChannels(1)
            r.setOutputFile(file.absolutePath)
            r.prepare(); r.start()
            rec = r; startedAt = System.currentTimeMillis()
            true
        } catch (e: Exception) { false }

        /** Returns seconds recorded, or -1 on failure. */
        fun stop(): Int = try {
            rec?.stop(); rec?.release(); rec = null
            ((System.currentTimeMillis() - startedAt) / 1000)
                .toInt()
        } catch (e: Exception) {
            try { rec?.release() } catch (_: Exception) {}
            rec = null; -1
        }

        fun cancel() {
            try { rec?.stop() } catch (_: Exception) {}
            try { rec?.release() } catch (_: Exception) {}
            rec = null; file.delete()
        }
    }

    private var player: MediaPlayer? = null
    fun play(file: File, onDone: () -> Unit) {
        stopPlayback()
        try {
            val p = MediaPlayer()
            p.setDataSource(file.absolutePath)
            p.setOnCompletionListener { onDone() }
            p.setOnErrorListener { _, _, _ -> onDone(); true }
            p.prepare(); p.start(); player = p
        } catch (e: Exception) { onDone() }
    }
    fun stopPlayback() {
        try { player?.stop(); player?.release() }
        catch (_: Exception) {}
        player = null
    }

    private var tts: TextToSpeech? = null
    fun speak(ctx: Context, text: String) {
        val chunks = VoiceNotes.ttsChunks(text)
        if (chunks.isEmpty()) return
        val engine = tts ?: TextToSpeech(ctx.applicationContext) { st ->
            if (st == TextToSpeech.SUCCESS) {
                tts?.language = Locale.getDefault()
                chunks.forEachIndexed { i, c ->
                    tts?.speak(c,
                        if (i == 0) TextToSpeech.QUEUE_FLUSH
                        else TextToSpeech.QUEUE_ADD,
                        null, "lille-$i")
                }
            }
        }.also { tts = it }
        if (engine.defaultEngine != null) {
            chunks.forEachIndexed { i, c ->
                engine.speak(c,
                    if (i == 0) TextToSpeech.QUEUE_FLUSH
                    else TextToSpeech.QUEUE_ADD,
                    null, "lille-$i")
            }
        }
    }

    /** Live dictation into the composer. Partial results
     *  stream; the caller merges. A12: may use network. */
    fun dictate(ctx: Context, onPartial: (String) -> Unit,
        onFinal: (String) -> Unit,
        onError: (String) -> Unit): SpeechRecognizer? {
        if (!SpeechRecognizer.isRecognitionAvailable(ctx)) {
            onError("No speech recognizer on this phone.")
            return null
        }
        val sr = SpeechRecognizer.createSpeechRecognizer(ctx)
        sr.setRecognitionListener(object : RecognitionListener {
            override fun onResults(b: Bundle?) {
                val t = b?.getStringArrayList(
                    SpeechRecognizer.RESULTS_RECOGNITION)
                    ?.firstOrNull() ?: ""
                onFinal(t); sr.destroy()
            }
            override fun onPartialResults(b: Bundle?) {
                val t = b?.getStringArrayList(
                    SpeechRecognizer.RESULTS_RECOGNITION)
                    ?.firstOrNull() ?: ""
                if (t.isNotEmpty()) onPartial(t)
            }
            override fun onError(code: Int) {
                onError("Dictation stopped (recognizer " +
                    "error $code). " +
                    VoiceNotes.recognizerNote(
                        Build.VERSION.SDK_INT))
                sr.destroy()
            }
            override fun onReadyForSpeech(p: Bundle?) {}
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(v: Float) {}
            override fun onBufferReceived(b: ByteArray?) {}
            override fun onEndOfSpeech() {}
            override fun onEvent(t: Int, p: Bundle?) {}
        })
        val intent = Intent(
            RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE,
                Locale.getDefault().toLanguageTag())
        }
        sr.startListening(intent)
        return sr
    }

    /**
     * Background transcription. Route order: own-key
     * Groq Whisper (user's key, user's account) when a
     * key is in the vault; otherwise honest failure —
     * the local Whisper engine is not shipped yet and
     * audio is never uploaded by default. Callback on
     * a background thread; caller hops to UI.
     */
    fun transcribe(ctx: Context, file: File,
        done: (transcript: String?, error: String?) -> Unit) {
        Thread {
            val key = try {
                DeviceVault(ctx).getSecret("apikey.groq")
            } catch (e: Exception) { null }
            if (key.isNullOrBlank()) {
                done(null, "no transcription route set up: " +
                    "add your own Groq key in Settings " +
                    "(Whisper), or wait for the optional " +
                    "on-device model. The note is saved " +
                    "on this phone and was not uploaded.")
                return@Thread
            }
            try {
                val body = MultipartBody.Builder()
                    .setType(MultipartBody.FORM)
                    .addFormDataPart("model",
                        "whisper-large-v3-turbo")
                    .addFormDataPart("file", file.name,
                        file.asRequestBody(
                            "audio/ogg".toMediaType()))
                    .build()
                val req = Request.Builder()
                    .url("https://api.groq.com/openai/v1/" +
                        "audio/transcriptions")
                    .header("Authorization", "Bearer $key")
                    .post(body).build()
                val client = OkHttpClient.Builder()
                    .connectTimeout(20, TimeUnit.SECONDS)
                    .readTimeout(120, TimeUnit.SECONDS)
                    .build()
                client.newCall(req).execute().use { resp ->
                    val text = resp.body?.string() ?: ""
                    if (!resp.isSuccessful) {
                        done(null, "transcription route " +
                            "answered ${resp.code}")
                    } else {
                        val t = JSONObject(text)
                            .optString("text").trim()
                        if (t.isEmpty())
                            done(null, "empty transcript")
                        else done(t, null)
                    }
                }
            } catch (e: Exception) {
                done(null, "transcription failed: " +
                    (e.message ?: "network"))
            }
        }.start()
    }
}
