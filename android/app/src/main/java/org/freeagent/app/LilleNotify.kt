package org.freeagent.app

import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import org.json.JSONObject

/**
 * Phone notifications (v1.0.43 — Ethuram: "I want her to
 * be able to send me notifications on my phone just like
 * you"). Real Android notifications for the events that
 * matter: a task finished (with its final report
 * delivered), a task failed, work blocked needing his
 * tap, a scheduled/watch result. Tap opens the relevant
 * chat. Quiet by construction: one notification per
 * event, deduplicated on task+state, same-ID updates,
 * no promo channel, lock-screen copy carries no private
 * content beyond the event line.
 *
 * NEVER notify a false completion: a COMPLETED event
 * notifies only when the completion gate's evidence
 * stands on the record — zero open plan items, no failed
 * report write, a summary present, and (for chat tasks)
 * the final report verifiably delivered into the chat.
 * [shouldNotify] is that pure gate, pinned by tests.
 *
 * Channels: "When a task finishes or needs you"
 * (task updates, default), "Lille needs you" (high —
 * the existing wall channel, reused), ongoing work
 * stays TaskWorker's low foreground channel.
 */
object LilleNotify {

    const val CHANNEL_TASKS = "lille_task_updates"
    const val CHANNEL_NEEDS_YOU = "lille_needs_you"
    const val EXTRA_CHAT_ID = "lille_chat_id"
    const val EXTRA_TASK_ID = "lille_task_id"

    enum class Event { COMPLETED, FAILED, BLOCKED, WATCH }

    /** Which event a settled state is, or null for states
     *  that resolve themselves (waiting/running/queued —
     *  silence is the honest report). */
    fun eventFor(state: String): Event? = when (state) {
        TaskStates.COMPLETED -> Event.COMPLETED
        TaskStates.FAILED -> Event.FAILED
        TaskStates.PARKED_AT_WALL, TaskStates.PAUSED,
        TaskStates.NEEDS_RUNNER -> Event.BLOCKED
        else -> null
    }

    /** The false-completion guard + materiality gate.
     *  Pure over the record. */
    fun shouldNotify(task: JSONObject, state: String): Boolean {
        val event = eventFor(state) ?: return false
        if (event != Event.COMPLETED) return true
        // Completion notifies only on gate evidence.
        if (TaskPlanning.openItems(task).isNotEmpty()) {
            return false
        }
        if (task.optBoolean(
                TaskPlanning.REPORT_WRITE_FAILED_FIELD
            )
        ) {
            return false
        }
        if (task.optString("summary").isBlank()) return false
        // A chat task's report must have landed in chat.
        if (ChatTaskLink.isChatTask(task) &&
            task.optLong(
                TaskPlanning.REPORT_DELIVERED_FIELD, 0L
            ) <= 0L
        ) {
            return false
        }
        return true
    }

    fun titleFor(event: Event): String = when (event) {
        Event.COMPLETED -> "Lille finished"
        Event.FAILED -> "Lille hit a failure"
        Event.BLOCKED -> "Lille needs you"
        Event.WATCH -> "Lille watch result"
    }

    /** Plain copy: the actual result/blocker line from
     *  the record, capped — never private content beyond
     *  the summary's first line. */
    fun bodyFor(task: JSONObject, event: Event): String {
        val raw = when (event) {
            Event.COMPLETED -> task.optString("summary")
            Event.BLOCKED -> task.optString("wallStep")
                .ifBlank { task.optString("note") }
            else -> task.optString("note")
                .ifBlank { task.optString("summary") }
        }.trim()
        val firstLine = raw.lineSequence()
            .firstOrNull { it.isNotBlank() } ?: ""
        return firstLine.take(160)
            .ifBlank { "Tap to open the chat." }
    }

    private fun dedupeKey(taskId: String, state: String) =
        "$taskId:$state"

    /** Stable notification identity (v1.0.48): the
     *  same event key always maps to the same tag +
     *  id, so a re-post UPDATES the existing
     *  notification in place instead of stacking a
     *  repeat beside it. */
    fun tagFor(key: String): String = "lille:$key"

    fun notificationIdFor(key: String): Int =
        4000 + (key.hashCode() and 0x3FF)

    /** Post once per task+state event. Returns true when
     *  a notification was posted (or already had been —
     *  the event is accounted for either way). */
    fun notifySettled(
        context: Context, task: JSONObject, state: String
    ): Boolean {
        val event = eventFor(state) ?: return false
        if (!shouldNotify(task, state)) return false
        val taskId = task.optString("id")
        val prefs = context.getSharedPreferences(
            "lille_notify", Context.MODE_PRIVATE
        )
        val key = dedupeKey(taskId, state)
        // A re-settle at the same state after new work
        // (updatedAt moved past the stamp) is a new event.
        val updatedAt = task.optLong("updatedAt", 0L)
        if (prefs.getLong(key, 0L) >= updatedAt &&
            updatedAt > 0L
        ) {
            return true
        }
        return try {
            val manager = context.getSystemService(
                NotificationManager::class.java
            ) ?: return false
            ensureChannels(manager)
            val chatId = task.optString(
                ChatTaskLink.ORIGIN_FIELD
            )
            val intent = Intent(context, MainActivity::class.java)
                .putExtra(EXTRA_CHAT_ID, chatId)
                .putExtra(EXTRA_TASK_ID, taskId)
                .addFlags(
                    Intent.FLAG_ACTIVITY_NEW_TASK or
                        Intent.FLAG_ACTIVITY_CLEAR_TOP
                )
            val pending = PendingIntent.getActivity(
                context, key.hashCode(), intent,
                PendingIntent.FLAG_UPDATE_CURRENT or
                    PendingIntent.FLAG_IMMUTABLE
            )
            val channel = if (event == Event.BLOCKED) {
                CHANNEL_NEEDS_YOU
            } else {
                CHANNEL_TASKS
            }
            val notification = NotificationCompat
                .Builder(context, channel)
                .setContentTitle(titleFor(event))
                .setContentText(bodyFor(task, event))
                .setStyle(
                    NotificationCompat.BigTextStyle()
                        .bigText(bodyFor(task, event))
                )
                .setSmallIcon(R.drawable.ic_stat_lille)
                .setContentIntent(pending)
                .setAutoCancel(true)
                .setVisibility(
                    NotificationCompat.VISIBILITY_PRIVATE
                )
                .build()
            manager.notify(
                tagFor(key), notificationIdFor(key),
                notification
            )
            prefs.edit().putLong(key, updatedAt).apply()
            true
        } catch (e: Exception) {
            // The report stands in chat regardless; a
            // failed doorbell never fails the task.
            false
        }
    }

    /** Scheduled/watch results (proactive passes, job
     *  watches): one notification per result id. */
    fun notifyWatch(
        context: Context, resultId: String, text: String,
        chatId: String = ""
    ): Boolean {
        val prefs = context.getSharedPreferences(
            "lille_notify", Context.MODE_PRIVATE
        )
        val key = "watch:$resultId"
        // Same result, same text: already notified —
        // silence. Same result, CHANGED text: update
        // the one notification in place (same tag/id).
        val textHash = text.trim().hashCode()
        if (prefs.getInt(key, 0) == textHash &&
            prefs.contains(key)
        ) {
            return true
        }
        return try {
            val manager = context.getSystemService(
                NotificationManager::class.java
            ) ?: return false
            ensureChannels(manager)
            val intent = Intent(context, MainActivity::class.java)
                .putExtra(EXTRA_CHAT_ID, chatId)
                .addFlags(
                    Intent.FLAG_ACTIVITY_NEW_TASK or
                        Intent.FLAG_ACTIVITY_CLEAR_TOP
                )
            val pending = PendingIntent.getActivity(
                context, key.hashCode(), intent,
                PendingIntent.FLAG_UPDATE_CURRENT or
                    PendingIntent.FLAG_IMMUTABLE
            )
            val body = text.trim().lineSequence()
                .firstOrNull { it.isNotBlank() }
                ?.take(160) ?: "Tap to open the chat."
            val notification = NotificationCompat
                .Builder(context, CHANNEL_TASKS)
                .setContentTitle(titleFor(Event.WATCH))
                .setContentText(body)
                .setSmallIcon(R.drawable.ic_stat_lille)
                .setContentIntent(pending)
                .setAutoCancel(true)
                .setVisibility(
                    NotificationCompat.VISIBILITY_PRIVATE
                )
                .build()
            manager.notify(
                tagFor(key), notificationIdFor(key),
                notification
            )
            prefs.edit().putInt(key, textHash).apply()
            true
        } catch (e: Exception) {
            false
        }
    }

    fun ensureChannels(manager: NotificationManager) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return
        }
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_TASKS,
                "When a task finishes or needs you",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Task completions, failures " +
                    "and watch results from Lille."
            }
        )
        manager.createNotificationChannel(
            NotificationChannel(
                CHANNEL_NEEDS_YOU, "Lille needs you",
                NotificationManager.IMPORTANCE_HIGH
            ).apply {
                description = "One step only you can take."
            }
        )
    }
}
