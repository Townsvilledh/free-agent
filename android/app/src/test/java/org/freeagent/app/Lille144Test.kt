package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.44 pins: plan-item completion evidence, wallet
 * structured rows, table row-cards, address/hash
 * copyables, activity summary, ember spec/gate. Pure
 * record logic; device look/feel remain phone-proven.
 */
class Lille144Test {

    @Test
    fun doneWithoutArtifactRefused() {
        val task = JSONObject()
        TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "subgoals",
                JSONArray().put("Write audit-report.md")
            ),
            step = 8, evidence = emptyList()
        )
        val obs = TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "done",
                JSONArray().put("Write audit-report.md")
            ),
            step = 16, evidence = emptyList()
        )
        assertTrue(obs.contains("DONE REFUSED"))
        assertEquals(1, TaskPlanning.openItems(task).size)
    }

    @Test
    fun doneWithArtifactLands() {
        val task = JSONObject()
        val obs = TaskPlanning.applyPlanNote(
            task,
            JSONObject().put(
                "done",
                JSONArray().put("Write findings-summary.md")
            ),
            step = 8,
            evidence = listOf("notes/findings-summary.md")
        )
        assertFalse(obs.contains("DONE REFUSED"))
        assertEquals(0, TaskPlanning.openItems(task).size)
    }

    @Test
    fun completionGateRechecksArtifact() {
        val task = JSONObject().put(
            TaskPlanning.PLAN_STATE_FIELD,
            JSONObject().put(
                "subgoals",
                JSONArray().put(
                    JSONObject()
                        .put("text", "Write audit-report.md")
                        .put("status", "done")
                )
            )
        )
        val failures = TaskPlanning.completionFailures(
            task, "Report delivered.",
            evidence = emptyList()
        )
        assertTrue(
            failures.any { it.check == "done_without_artifact" }
        )
        assertTrue(
            TaskPlanning.completionFailures(
                task, "Report delivered.",
                evidence = listOf("audit-report.md")
            ).isEmpty()
        )
    }

    @Test
    fun tableRendersAsRowCardsNotPipes() {
        val rendered = ChatMarkdown.render(
            "| Name | Score |\n|---|---|\n" +
                "| Adaeze | 88 |\n| Musa | 74 |"
        )
        assertTrue(rendered.text.contains("Name: Adaeze"))
        assertTrue(rendered.text.contains("Score: 88"))
        assertTrue(rendered.text.contains("Name: Musa"))
        assertFalse(rendered.text.contains("|"))
    }

    @Test
    fun copyablesExtractAddressesAndHashes() {
        val addr = "0x" + "a".repeat(40)
        val hash = "0x" + "b".repeat(64)
        val found = ChatMarkdown.copyables(
            "Send to $addr, tx $hash, again $addr."
        )
        assertEquals(listOf(addr, hash), found)
        assertTrue(
            ChatMarkdown.copyables("no addresses here")
                .isEmpty()
        )
    }

    @Test
    fun emberSpecDeterministicAndGateHeld() {
        val spec = LilleMotion.emberSpec()
        assertEquals(14, spec.size)
        assertEquals(spec, LilleMotion.emberSpec())
        assertTrue(spec.all { it.xFraction in 0f..1f })
        // Gate: unverified/partial/open/routine never play.
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = false, partial = false,
                openItems = 0, major = true,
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
        assertTrue(
            LilleMotion.celebrationAllowed(
                verified = true, partial = false,
                openItems = 0, major = true,
                alreadyCelebrated = false
            )
        )
    }
}
