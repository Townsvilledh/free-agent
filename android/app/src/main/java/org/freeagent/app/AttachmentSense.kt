package org.freeagent.app

/**
 * ATTACHMENT UNDERSTANDING + MEDIA VIEWER (v1.0.52) —
 * pure logic mirroring free_agent/attachments.py.
 * Text-family files are really read on the phone
 * (bounded); images/video/audio get metadata
 * derivatives + viewer/player. Picture content is
 * seen only via a vision route the user opted into —
 * media is private by default, never uploaded by
 * default. Derivatives delete with the local copy.
 */
object AttachmentSense {
    const val EXTRACT_CAP = 20000
    private val TEXT_EXTS = listOf(".txt", ".md", ".csv",
        ".json", ".xml", ".yaml", ".yml", ".log", ".py",
        ".kt", ".js", ".html", ".css")

    fun kindOf(mime: String?, name: String = ""): String {
        val m = mime?.lowercase() ?: ""
        return when {
            m.startsWith("image/") -> "image"
            m.startsWith("video/") -> "video"
            m.startsWith("audio/") -> "audio"
            m.startsWith("text/") ||
                m == "application/json" ||
                m == "application/xml" ||
                TEXT_EXTS.any { name.lowercase().endsWith(it) } ->
                "text"
            else -> "file"
        }
    }

    /** Bounded extraction; undecodable -> empty, never
     *  a guessed reading. Returns text to truncated. */
    fun extractText(bytes: ByteArray): Pair<String, Boolean> {
        val text = try {
            String(bytes, Charsets.UTF_8)
        } catch (e: Exception) { return "" to false }
        if (text.contains('\u0000')) return "" to false
        // Reject mostly-replacement garbage as undecodable.
        if (text.isNotEmpty() &&
            text.count { it == '\uFFFD' } * 10 > text.length)
            return "" to false
        return text.take(EXTRACT_CAP) to
            (text.length > EXTRACT_CAP)
    }

    fun understandingLabel(kind: String, chars: Int = 0,
        truncated: Boolean = false, width: Int = 0,
        height: Int = 0, seconds: Int = 0,
        vision: Boolean = false): String = when {
        kind == "text" && chars > 0 ->
            "Read on this phone ($chars characters" +
            (if (truncated) ", truncated" else "") + ")"
        kind == "image" && width > 0 ->
            "Image ${width}×$height saved on this phone; " +
            if (vision) "seen via your opted-in vision route"
            else "not seen — no vision route opted in"
        kind == "video" && seconds > 0 ->
            "Video ${seconds}s saved on this phone; not watched"
        kind == "audio" && seconds > 0 ->
            "Audio ${seconds}s saved on this phone"
        else -> "Saved on this phone with your caption"
    }

    fun visionGate(optedIn: Boolean,
        routeLabel: String = ""): Pair<Boolean, String> =
        if (!optedIn) false to
            "Pictures stay on this phone — no vision " +
            "route is opted in, so Lille has not seen " +
            "this image. Opt in under Settings to let a " +
            "named route see pictures you send."
        else true to
            "Pictures you send are uploaded to " +
            (routeLabel.ifEmpty { "the opted-in route" }) +
            " so Lille can see them."

    const val VISION_ROUTE_LABEL =
        "Groq vision (your key, " +
        "meta-llama/llama-4-scout-17b-16e-instruct)"
    const val VISION_MODEL =
        "meta-llama/llama-4-scout-17b-16e-instruct"

    /** Live vision opt-in gate (v1.0.53): explicit
     *  Settings opt-in + own Groq key + not private. */
    fun visionRouteGate(optedIn: Boolean,
        hasOwnKey: Boolean,
        privateContent: Boolean = false
    ): Pair<Boolean, String> = when {
        privateContent -> false to
            "Private content is never sent to a " +
            "vision route; the picture stays on " +
            "this phone, not seen."
        !optedIn -> visionGate(false)
        !hasOwnKey -> false to
            "Vision is opted in but no own Groq " +
            "key is set, so the picture stays on " +
            "this phone, not seen. Add your Groq " +
            "key in Settings."
        else -> true to
            "Opted in: a downscaled copy goes to " +
            VISION_ROUTE_LABEL + " in the " +
            "background after your bubble sends; " +
            "the description lands as a follow-up " +
            "naming that route."
    }

    data class Item(val name: String, val kind: String,
        val text: String = "", val visionDescription: String = "")

    fun turnContent(caption: String, items: List<Item>): String {
        val lines = mutableListOf<String>()
        if (caption.isNotEmpty()) lines.add(caption)
        items.forEachIndexed { i, it ->
            lines.add(when {
                it.kind == "text" && it.text.isNotEmpty() ->
                    "[file ${i + 1}: ${it.name} — read on " +
                    "this phone]\n${it.text}"
                it.kind == "image" &&
                    it.visionDescription.isNotEmpty() ->
                    "[image ${i + 1}: ${it.visionDescription}]"
                it.kind == "image" ->
                    "[image ${i + 1}: not seen — no vision " +
                    "route opted in]"
                it.kind == "video" -> "[video ${i + 1}: not watched]"
                it.kind == "audio" ->
                    "[audio ${i + 1}: saved, not transcribed yet]"
                else -> "[file ${i + 1}: ${it.name}]"
            })
        }
        lines.add("Note: only text marked 'read on this " +
            "phone' was actually read; do not claim to " +
            "have seen, watched, or heard anything else.")
        return lines.joinToString("\n")
    }

    fun retentionDue(mtimeMs: Long, nowMs: Long,
        keepDays: Long = 90): Boolean =
        mtimeMs < nowMs - keepDays * 86400 * 1000

    fun viewerKind(kind: String): String =
        if (kind in setOf("image", "video", "audio", "text"))
            kind else "file"
}
