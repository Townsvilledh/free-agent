package org.freeagent.app

import android.app.Notification
import android.app.PendingIntent
import android.app.RemoteInput
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

/**
 * WhatsApp on-phone assist (v1.0.51) — notification
 * access + RemoteInput reply, per-send approval.
 * Mirror of free_agent/whatsapp_assist.py.
 *
 * The only lawful on-phone shape: read WhatsApp
 * notifications the user already receives; a reply rides
 * the notification's own RemoteInput action. No
 * unofficial client, no WhatsApp Web automation, no
 * accessibility tapping. Reply-only limits are in the
 * manifest. Phone-unproven until the A12 verdict:
 * notification shapes vary by WhatsApp version.
 */
object WhatsAppAssist {
    val PACKAGES = setOf("com.whatsapp", "com.whatsapp.w4b")

    data class Record(
        val id: String, val pkg: String, val sender: String,
        val text: String, val replyable: Boolean,
        val limits: String = ""
    )

    data class Draft(
        val notificationId: String, val recipient: String,
        val content: String, val replyable: Boolean
    )

    fun isWhatsAppPackage(pkg: String): Boolean =
        pkg in PACKAGES

    fun parse(
        pkg: String, title: String, text: String,
        hasReplyAction: Boolean, id: String = ""
    ): Record? {
        if (!isWhatsAppPackage(pkg)) return null
        if (text.isBlank() && title.isBlank()) return null
        return Record(
            id, pkg, title.trim(), text.trim(),
            hasReplyAction,
            if (hasReplyAction) "" else
                "no reply action on this notification — " +
                    "draft only, you send it in WhatsApp"
        )
    }

    /** A draft sends nothing; it is the exact
     *  recipient/content the per-send card shows. */
    fun draftReply(record: Record?, draftText: String):
        Draft? {
        if (record == null || draftText.isBlank()) return null
        return Draft(
            record.id, record.sender, draftText.trim(),
            record.replyable
        )
    }

    /** Per-send gate; [remoteInput] is the notification's
     *  own reply action on device (fake in tests). */
    fun sendReply(
        state: Connectors.State, record: Record?,
        draft: Draft?, approved: Boolean,
        remoteInput: ((Record, String) -> Boolean)?
    ): String {
        if (record == null || draft == null)
            return "WHATSAPP_NO_DRAFT: nothing to send."
        val (allowed, reason) = Connectors.gate(
            Connectors.WHATSAPP, state, "wa_send_reply",
            approved, draft.recipient
        )
        if (!allowed) return reason
        if (!record.replyable) return (
            "WHATSAPP_NOT_REPLYABLE: this notification " +
                "has no reply action, so Lille cannot " +
                "send into that chat. The draft is yours " +
                "to send in WhatsApp. Nothing was sent.")
        if (remoteInput == null) return (
            "WHATSAPP_NOT_CONNECTED: notification access " +
                "is not granted on this phone yet " +
                "(Android Settings → Notifications → " +
                "Device & app notifications → Lille). " +
                "Nothing was sent.")
        if (!remoteInput(record, draft.content)) return (
            "WHATSAPP_SEND_FAILED: WhatsApp's reply " +
                "action refused; nothing was sent.")
        return "WHATSAPP_REPLY_SENT to ${draft.recipient} " +
            "via the notification reply action."
    }

    const val SETUP_STEP =
        "Your one step: Android Settings → Notifications " +
            "→ Device & app notifications → Lille → " +
            "Allow. Lille reads only WhatsApp " +
            "notifications and replies only where the " +
            "notification carries a reply action, with " +
            "your approval every send."
}

/**
 * Notification listener: captures WhatsApp notifications
 * + their RemoteInput reply actions in memory only.
 * Nothing is stored, forwarded or sent without the
 * per-send approval gate above.
 */
class WhatsAppNotificationService :
    NotificationListenerService() {

    companion object {
        @Volatile var latest: WhatsAppAssist.Record? = null
        @Volatile private var replyAction:
            Notification.Action? = null
        @Volatile private var appContext: Context? = null

        fun sendViaRemoteInput(
            record: WhatsAppAssist.Record, content: String
        ): Boolean {
            val action = replyAction ?: return false
            val ctx = appContext ?: return false
            val inputs = action.remoteInputs ?: return false
            if (inputs.isEmpty()) return false
            return try {
                val intent = Intent()
                val bundle = Bundle()
                for (input in inputs)
                    bundle.putCharSequence(
                        input.resultKey, content
                    )
                RemoteInput.addResultsToIntent(
                    inputs, intent, bundle
                )
                action.actionIntent.send(
                    ctx, 0, intent, null, null
                )
                true
            } catch (e: PendingIntent.CanceledException) {
                false
            } catch (e: Exception) {
                false
            }
        }
    }

    override fun onListenerConnected() {
        appContext = applicationContext
    }

    override fun onNotificationPosted(
        sbn: StatusBarNotification
    ) {
        if (!WhatsAppAssist.isWhatsAppPackage(
                sbn.packageName
            )
        ) return
        val extras = sbn.notification.extras
        val title = extras.getCharSequence(
            Notification.EXTRA_TITLE
        )?.toString() ?: ""
        val text = extras.getCharSequence(
            Notification.EXTRA_TEXT
        )?.toString() ?: ""
        val action = sbn.notification.actions?.firstOrNull {
            !it.remoteInputs.isNullOrEmpty()
        }
        replyAction = action
        latest = WhatsAppAssist.parse(
            sbn.packageName, title, text,
            action != null, sbn.key
        )
    }

    override fun onNotificationRemoved(
        sbn: StatusBarNotification
    ) {
        if (latest?.id == sbn.key) {
            latest = null
            replyAction = null
        }
    }
}
