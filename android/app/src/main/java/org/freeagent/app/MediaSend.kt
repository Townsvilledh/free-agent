package org.freeagent.app

/**
 * MEDIA SEND, WhatsApp method Slice 1 (v1.0.50) — pure
 * logic mirroring free_agent/media_send.py. Pick, caption,
 * send instantly; copy/process after; composer never blocks.
 * Vision is a labelled gap: stored-and-noted, never a claim
 * to have seen. Media private by default (local-only).
 */
object MediaSend {
    const val BATCH_CAP = 10
    val SIZE_CAPS = mapOf(
        "image" to 25L * 1024 * 1024,
        "video" to 100L * 1024 * 1024,
        "file" to 50L * 1024 * 1024)
    private val TRANSITIONS = mapOf(
        "sent-local" to setOf("queued", "failed"),
        "queued" to setOf("processing", "failed"),
        "processing" to setOf("ready", "failed", "queued"),
        "ready" to emptySet(),
        "failed" to setOf("queued"))

    data class Item(
        val name: String, val mime: String?,
        val size: Long?, var state: String = "sent-local",
        var error: String = ""
    ) { val kind: String get() = kindOf(mime) }

    fun kindOf(mime: String?): String = when {
        mime?.lowercase()?.startsWith("image/") == true -> "image"
        mime?.lowercase()?.startsWith("video/") == true -> "video"
        else -> "file"
    }

    fun acceptBatch(items: List<Item>): Pair<List<Item>, List<String>> {
        val notes = mutableListOf<String>()
        var batch = items
        if (batch.size > BATCH_CAP) {
            notes.add("Keeping the first $BATCH_CAP items; " +
                "${batch.size - BATCH_CAP} not added.")
            batch = batch.take(BATCH_CAP)
        }
        val accepted = mutableListOf<Item>()
        for (it in batch) {
            val cap = SIZE_CAPS[it.kind] ?: Long.MAX_VALUE
            if (it.size != null && it.size > cap) {
                notes.add("${it.name} is over the " +
                    "${cap / (1024 * 1024)} MB ${it.kind} limit — " +
                    "skipped, the rest still send.")
                continue
            }
            accepted.add(it.copy(state = "sent-local"))
        }
        return accepted to notes
    }

    /** Send enabled whenever strip non-empty or text present. */
    fun canSend(text: String, items: List<Item>): Boolean =
        text.isNotBlank() || items.isNotEmpty()

    fun transition(item: Item, to: String): Boolean {
        if (to !in (TRANSITIONS[item.state] ?: emptySet()))
            return false
        item.state = to
        return true
    }

    fun reconcileOnLaunch(items: List<Item>): List<Item> {
        for (it in items)
            if (it.state == "processing") it.state = "queued"
        return items
    }

    fun itemLabel(item: Item): String = when (item.state) {
        "ready" -> when (item.kind) {
            "image" -> "Lille can't see pictures yet — saved " +
                "with your caption"
            "video" -> "Saved with your caption — not watched yet"
            else -> "Saved with your caption"
        }
        "failed" -> "Couldn't save this one " +
            "(${item.error.ifEmpty { "unknown" }}) — tap to retry"
        "queued" -> "Queued — will process in the background"
        "processing" -> "Processing in the background…"
        else -> "Sent"
    }

    fun turnContent(caption: String, items: List<Item>): String {
        val markers = items.mapIndexed { i, it ->
            when (it.kind) {
                "image" -> "[image ${i + 1}: not yet seen]"
                "video" -> "[video ${i + 1}: not watched]"
                else -> "[file ${i + 1}: ${it.name}, " +
                    "${it.mime ?: "unknown type"}]"
            }
        }
        val note = "Note: attachments are stored on this phone " +
            "and noted by name — do not claim to have seen, " +
            "watched, or read their contents."
        return (listOf(caption) + markers + note)
            .filter { it.isNotEmpty() }.joinToString("\n")
    }

    fun displayText(caption: String, items: List<Item>): String {
        val base = if (items.isEmpty()) "" else
            "[attachment: ${items.joinToString(", ") { it.name }}]"
        return if (caption.isEmpty()) base
            else "$caption $base".trim()
    }

    // 1.0.78 retry/dedupe hardening, mirrors media_send.py
    const val MAX_RETRIES = 5
    fun retryDelaySeconds(retries: Int): Int =
        minOf(300, 5 * (1 shl retries.coerceIn(0, 6)))
    fun mayRetry(state: String, retries: Int): Boolean =
        state == "failed" && retries < MAX_RETRIES

}
