package org.freeagent.app

import android.content.Context

/**
 * Delivers a chat-originated task's graded reports into its
 * originating chat (v0.13). The composition and dedup rules
 * are the pure [ChatTaskLink]; this class owns only the two
 * stores.
 *
 * Called from TaskWorker with the state a run settled at:
 * the message is appended to the chat's durable store (so it
 * survives process death and rides the backup), the task
 * record is stamped so the state is never reported twice,
 * and a backup is requested. MainActivity re-renders from
 * the store on resume (the renderedMtime mechanism), so a
 * report that lands while the user is elsewhere in the app
 * is simply there when they come back to the chat.
 */
class ChatTaskReporter(private val context: Context) {

    /** Returns true when the report verifiably landed
     *  in chat (or had already). A completed chat task
     *  whose report cannot land is downgraded to PAUSED
     *  with the reason — completion without its final
     *  report delivered is the false-completion shape,
     *  and it must never stand or notify. */
    fun deliver(taskId: String, newState: String): Boolean {
        val taskStore = TaskStore(context)
        val task = taskStore.get(taskId) ?: return false
        val text = ChatTaskLink.reportFor(task, newState)
        if (text == null) {
            // Already reported this state: delivery stands.
            return task.optString(
                ChatTaskLink.REPORTED_FIELD
            ) == newState
        }
        val chatId = task.optString(ChatTaskLink.ORIGIN_FIELD)
        val delivered = ChatStore(context)
            .appendMessage(chatId, "assistant", text)
        if (delivered) {
            taskStore.update(taskId) {
                it.put(ChatTaskLink.REPORTED_FIELD, newState)
                it.put(
                    ChatTaskLink.REPORTED_SIG_FIELD,
                    ChatTaskLink.reportSignature(it, newState)
                )
                if (newState == TaskStates.COMPLETED) {
                    it.put(
                        TaskPlanning.REPORT_DELIVERED_FIELD,
                        System.currentTimeMillis()
                    )
                }
            }
            BackupManager.requestBackup(context)
            return true
        }
        if (newState == TaskStates.COMPLETED) {
            taskStore.update(taskId, TaskStates.PAUSED) {
                it.put(
                    "note",
                    "Not finished — the final report could " +
                        "not be delivered into this chat, so " +
                        "the completion does not stand. " +
                        TaskPlanning.remainingText(it) +
                        " Resume to retry delivery."
                )
            }
        }
        return false
    }
}
