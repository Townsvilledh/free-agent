package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.43 pins: false-completion gate, secure credential
 * box rules, notification honesty gate, motion celebration
 * gate, message timestamps. Pure record logic; device
 * delivery/look/feel remain phone-proven only.
 */
class Lille143Test {

    @Test
    fun planDedupeKeepsMostAdvancedStatus() {
        val (plan, removed) = TaskPlanning.dedupe(
            listOf(
                TaskPlanning.Subgoal(
                    "Audit wallet receive panels",
                    TaskPlanning.Subgoal.OPEN
                ),
                TaskPlanning.Subgoal(
                    "Audit the wallet receive panels",
                    TaskPlanning.Subgoal.DONE
                ),
                TaskPlanning.Subgoal(
                    "Check swap destinations",
                    TaskPlanning.Subgoal.OPEN
                )
            )
        )
        assertEquals(1, removed)
        assertEquals(2, plan.size)
        assertEquals(TaskPlanning.Subgoal.DONE, plan[0].status)
    }

    @Test
    fun dropWithoutReasonStaysOpen() {
        val task = JSONObject()
        TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "subgoals",
                JSONArray().put("Verify export path")
            ),
            step = 8
        )
        val obs = TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "dropped",
                JSONArray().put("Verify export path")
            ),
            step = 16
        )
        assertTrue(obs.contains("DROPS REFUSED"))
        assertEquals(1, TaskPlanning.openItems(task).size)
        assertTrue(
            TaskPlanning.remainingText(task)
                .contains("not finished")
        )
    }

    @Test
    fun duplicateDropNeedsKeptTwin() {
        val task = JSONObject()
        TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "subgoals",
                JSONArray().put("Check token rows")
            ),
            step = 8
        )
        val obs = TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "dropped",
                JSONArray().put(
                    "Check token rows — duplicate: same work"
                )
            ),
            step = 16
        )
        assertTrue(obs.contains("no kept twin"))
        assertEquals(1, TaskPlanning.openItems(task).size)
    }

    @Test
    fun massDecreeDropsAreCapped() {
        val task = JSONObject()
        val items = JSONArray()
        val drops = JSONArray()
        for (i in 1..12) {
            items.put("Inspect surface number $i")
            if (i <= 8) {
                drops.put(
                    "Inspect surface number $i — unsafe: " +
                        "would expose users"
                )
            }
        }
        TaskPlanning.applyPlanNote(
            task,
            JSONObject().put("subgoals", items),
            step = 8
        )
        val obs = TaskPlanning.applyPlanNote(
            task,
            JSONObject().put("dropped", drops),
            step = 16
        )
        assertTrue(obs.contains("drop cap"))
        val dropped = TaskPlanning.subgoals(task)
            .count { it.status == TaskPlanning.Subgoal.DROPPED }
        assertEquals(TaskPlanning.dropCap(12), dropped)
        assertTrue(TaskPlanning.openItems(task).isNotEmpty())
    }

    @Test
    fun completionFailuresCoverGateShapes() {
        val task = JSONObject()
        TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "subgoals",
                JSONArray().put("Write final report")
            ),
            step = 8
        )
        task.put(TaskPlanning.REPORT_WRITE_FAILED_FIELD, true)
        val names = TaskPlanning.completionFailures(task, "")
            .map { it.check }
        assertTrue("subgoals_open" in names)
        assertTrue("report_write_failed" in names)
        assertTrue("report_missing" in names)

        val clean = JSONObject()
        assertTrue(
            TaskPlanning.completionFailures(
                clean, "Final report body."
            ).isEmpty()
        )
    }

    @Test
    fun credentialRulesAndReceipts() {
        assertTrue(
            CredentialBox.validRequest(
                "Example Bank",
                CredentialBox.KIND_USERNAME_PASSWORD
            )
        )
        assertFalse(CredentialBox.validRequest("", "api_key"))
        assertFalse(
            CredentialBox.validRequest("Example", "seed_phrase")
        )
        assertEquals(
            "credbox.example-bank.password",
            CredentialBox.vaultKeyFor(
                "Example Bank!",
                CredentialBox.KIND_USERNAME_PASSWORD
            )
        )
        assertFalse(
            CredentialBox.storesValue(
                CredentialBox.KIND_ONE_TIME_CODE
            )
        )
        assertEquals(
            "Saved for Example Bank — stored securely.",
            CredentialBox.receiptLine(
                "Example Bank",
                CredentialBox.KIND_USERNAME_PASSWORD
            )
        )
        assertTrue(
            CredentialBox.receiptLine(
                "Example Bank",
                CredentialBox.KIND_USERNAME_PASSWORD,
                saved = false
            ).contains("Not saved")
        )
    }

    @Test
    fun dummyCredentialNeverInReceiptOrRequest() {
        val dummy = "dummy-secret-value-143"
        val task = JSONObject().put(
            CredentialBox.REQUEST_FIELD,
            JSONObject()
                .put("service", "Example Bank")
                .put(
                    "kind",
                    CredentialBox.KIND_USERNAME_PASSWORD
                )
                .put(
                    "vaultKey",
                    CredentialBox.vaultKeyFor(
                        "Example Bank",
                        CredentialBox.KIND_USERNAME_PASSWORD
                    )
                )
        )
        val receipt = CredentialBox.receiptLine(
            "Example Bank",
            CredentialBox.KIND_USERNAME_PASSWORD
        )
        assertFalse(task.toString().contains(dummy))
        assertFalse(receipt.contains(dummy))
        assertEquals(
            "Example Bank" to
                CredentialBox.KIND_USERNAME_PASSWORD,
            CredentialBox.pendingRequest(task)
        )
    }

    @Test
    fun oneTimeCodeConsumedOnce() {
        val key = CredentialBox.vaultKeyFor(
            "Example Bank", CredentialBox.KIND_ONE_TIME_CODE
        )
        CredentialBox.holdOneTimeCode(key, "123456")
        assertTrue(CredentialBox.hasOneTimeCode(key))
        assertEquals("123456", CredentialBox.consumeOneTimeCode(key))
        assertNull(CredentialBox.consumeOneTimeCode(key))
        assertFalse(CredentialBox.hasOneTimeCode(key))
    }

    @Test
    fun secretInChatDetector() {
        assertTrue(
            CredentialBox.asksSecretInChat(
                "Please paste your password here."
            )
        )
        assertTrue(
            CredentialBox.asksSecretInChat(
                "Send me the API key in chat."
            )
        )
        assertFalse(
            CredentialBox.asksSecretInChat(
                "A secure card will appear for the " +
                    "password; it goes to secure storage " +
                    "and I never see it in chat."
            )
        )
    }

    @Test
    fun notificationGateRefusesFalseCompletion() {
        val open = JSONObject()
            .put("summary", "Finished.")
        TaskPlanning.applyPlanNote(
            open,
            JSONObject().put(
                "subgoals",
                JSONArray().put("Still to check")
            ),
            step = 8
        )
        assertFalse(
            LilleNotify.shouldNotify(
                open, TaskStates.COMPLETED
            )
        )

        val failedWrite = JSONObject()
            .put("summary", "Finished.")
            .put(TaskPlanning.REPORT_WRITE_FAILED_FIELD, true)
        assertFalse(
            LilleNotify.shouldNotify(
                failedWrite, TaskStates.COMPLETED
            )
        )

        val blank = JSONObject().put("summary", " ")
        assertFalse(
            LilleNotify.shouldNotify(
                blank, TaskStates.COMPLETED
            )
        )

        val undelivered = JSONObject()
            .put("summary", "Finished.")
            .put(ChatTaskLink.ORIGIN_FIELD, "chat-1")
        assertFalse(
            LilleNotify.shouldNotify(
                undelivered, TaskStates.COMPLETED
            )
        )

        val delivered = JSONObject()
            .put("summary", "Finished.")
            .put(ChatTaskLink.ORIGIN_FIELD, "chat-1")
            .put(TaskPlanning.REPORT_DELIVERED_FIELD, 123L)
        assertTrue(
            LilleNotify.shouldNotify(
                delivered, TaskStates.COMPLETED
            )
        )
        assertNull(LilleNotify.eventFor(TaskStates.RUNNING))
        assertNull(LilleNotify.eventFor(TaskStates.QUEUED))
    }

    @Test
    fun celebrationGateNeedsVerifiedMajorCompletion() {
        assertTrue(
            LilleMotion.celebrationAllowed(
                verified = true, partial = false,
                openItems = 0, major = true,
                alreadyCelebrated = false
            )
        )
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = false, partial = false,
                openItems = 0, major = true,
                alreadyCelebrated = false
            )
        )
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = true, partial = true,
                openItems = 0, major = true,
                alreadyCelebrated = false
            )
        )
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = true, partial = false,
                openItems = 1, major = true,
                alreadyCelebrated = false
            )
        )
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = true, partial = false,
                openItems = 0, major = false,
                alreadyCelebrated = false
            )
        )
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = true, partial = false,
                openItems = 0, major = true,
                alreadyCelebrated = true
            )
        )
    }

    @Test
    fun messageTimestampsStoredAndLegacyUnknown() {
        val root = ChatData.emptyStore()
        ChatData.createChat(root, "c1", 100L)
        ChatData.appendMessage(
            root, "c1", "user", "Hello", null, 123456L
        )
        val msgs = ChatData.messages(root, "c1")
        assertEquals(123456L, msgs[0].optLong("ts", 0L))

        val legacy = JSONObject(
            """{"role":"user","content":"Old"}"""
        )
        assertEquals(0L, legacy.optLong("ts", 0L))
    }
}
