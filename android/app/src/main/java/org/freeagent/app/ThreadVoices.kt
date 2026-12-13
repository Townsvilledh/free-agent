package org.freeagent.app

/**
 * Five-voice thread (v1.0.47 UX queue, following build).
 * The thread stops being two bubbles: each content kind
 * gets a distinct, learnable treatment, classified from
 * the record's own fields — never from guessing at text
 * the record does not label:
 *
 * 1. USER — right-aligned deep-orange bubble.
 * 2. LILLE — flat reply surface, mascot gutter side.
 * 3. TASK — the task's living status card (full-width
 *    card surface, needs-you edge when parked).
 * 4. SYSTEM — centred pill (date pills, system lines).
 * 5. RECEIPT — verified-finish receipt chip, evidence
 *    only (UxChips.receiptChip decides existence).
 *
 * Attachments render in-thread as a file chip under the
 * user bubble (name + size when known) instead of only
 * the "[attachment: name]" text marker; the marker stays
 * in the stored record, the chip is render chrome.
 *
 * Composer depth landed here: per-chat draft persistence
 * keys and the attachment size label shown before send
 * (data cost is user money). Voice dictation/notes and
 * steering sends remain named remainder — no fake mic.
 *
 * Ember wiring: [isMajor] is the verified-major signal's
 * magnitude half. The verified half is the SAME gate
 * that authorises the completion notification
 * (LilleNotify.shouldNotify) — animation, notification
 * and "Done" copy share one gate, per the motion spec's
 * honesty law. Routine replies and small tasks are
 * never major; partial/failed/unverified never reach
 * the ember renderer at all.
 */
object ThreadVoices {

    enum class Voice { USER, LILLE, TASK, SYSTEM, RECEIPT }

    /** Classify one stored message from its record
     *  fields. [isTaskStatus] is the task-status link
     *  field's presence; [isReceipt] marks a verified
     *  receipt line the caller composed from evidence. */
    fun classify(
        role: String,
        isTaskStatus: Boolean,
        isReceipt: Boolean = false
    ): Voice = when {
        isReceipt -> Voice.RECEIPT
        isTaskStatus -> Voice.TASK
        role == "user" -> Voice.USER
        role == "system" -> Voice.SYSTEM
        else -> Voice.LILLE
    }

    private val ATTACHMENT_RE =
        Regex("""\[attachment:\s*([^\]]+)\]""")

    /** Attachment name carried in a stored display text,
     *  or null. The stored marker is the record; the
     *  chip is how it renders. */
    fun attachmentName(display: String): String? =
        ATTACHMENT_RE.find(display ?: "")
            ?.groupValues?.get(1)?.trim()
            ?.ifEmpty { null }

    /** Display text with the attachment marker lifted
     *  out (the chip carries it instead). A message that
     *  was only an attachment keeps an honest empty
     *  bubble text — the chip is the content. */
    fun stripAttachmentMarker(display: String): String =
        (display ?: "").replace(ATTACHMENT_RE, "")
            .replace(Regex("[ \\t]+\\n"), "\n")
            .trim()

    /** File-chip label: name, plus size when the picker
     *  reported one. Unknown size is stated as unknown,
     *  never guessed. */
    fun attachmentChipLabel(
        name: String,
        sizeBytes: Long?
    ): String =
        if (sizeBytes != null && sizeBytes >= 0) {
            "Attachment · $name · ${sizeLabel(sizeBytes)}"
        } else {
            "Attachment · $name"
        }

    /** Human size for the composer/attachment surfaces. */
    fun sizeLabel(bytes: Long): String = when {
        bytes < 1024 -> "$bytes B"
        bytes < 1024 * 1024 ->
            String.format("%.0f KB", bytes / 1024.0)
        else -> String.format(
            "%.1f MB", bytes / (1024.0 * 1024.0))
    }

    /** Per-chat composer draft key (draft persistence:
     *  process death must not lose a typed message). */
    fun draftKey(chatId: String): String = "draft:$chatId"

    /**
     * Major-completion magnitude: a planned multi-item
     * job or a long tool run. A chat reply, a one-step
     * task, or a small unplanned job is routine and
     * never earns embers, however verified. The caller
     * ANDs this with the verified gate; this function
     * alone never celebrates anything.
     */
    fun isMajor(planItems: Int, toolSteps: Int): Boolean =
        planItems >= 3 || toolSteps >= 8
}
