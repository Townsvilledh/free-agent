package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** v1.0.62 (round-47 classes): planning-deliverable
 *  sections satisfy plan items (Android mirror), and
 *  the phone-defect five keep-list stays pinned —
 *  copy/reply, multitask 5-10, route bounds,
 *  technical-over-echo, first-principles. Phone
 *  verdicts outstanding, NOT claimed. */
class Lille162Test {

    private fun taskWithOpenPlan(text: String): JSONObject {
        val goals = JSONArray()
            .put(JSONObject()
                .put("text", "Day 1: settle the build")
                .put("status", "open"))
            .put(JSONObject()
                .put("text", "Day 2: record and write")
                .put("status", "open"))
        return JSONObject()
            .put("text", text)
            .put(
                TaskPlanning.PLAN_STATE_FIELD,
                JSONObject().put("subgoals", goals)
            )
    }

    @Test fun planningSectionsSatisfyOpenItems() {
        val task = taskWithOpenPlan(
            "Outline a two-week revision schedule " +
                "for my exams, mornings only"
        )
        val summary = "## Day 1 — settle\n" +
            "Work the riskiest topic first while " +
            "recovery time remains, because a late " +
            "surprise costs the whole schedule. " +
            "Done when the past-paper set is marked " +
            "and every error is logged with its " +
            "cause, not just its answer.\n" +
            "**Day 2** — build\n" +
            "Second topic, same shape, buffer kept " +
            "before the deadline rather than after " +
            "it. Risk: fatigue; fallback is a " +
            "shorter high-yield set. Adjacent " +
            "angle: sleep is part of the schedule, " +
            "not what remains after it, because " +
            "recall collapses without it over " +
            "time."
        val failures = TaskPlanning
            .completionFailures(task, summary)
        assertTrue(
            failures.none { it.check == "subgoals_open" }
        )
    }

    @Test fun executionTaskKeepsFullGate() {
        val task = taskWithOpenPlan(
            "Make a plan and execute it today"
        )
        val summary = "## Day 1 — settle\n" +
            "x".repeat(200) + "\n## Day 2 — build\n" +
            "y".repeat(200)
        val failures = TaskPlanning
            .completionFailures(task, summary)
        assertTrue(
            failures.any { it.check == "subgoals_open" }
        )
    }

    @Test fun phoneFiveKeepList() {
        // Multitask floor 5, headroom to 10.
        assertTrue(
            BrowserResources.capacity(350, false, 0)
                .pages >= 5
        )
        assertEquals(
            10,
            BrowserResources.capacity(1000, false, 0)
                .pages
        )
        // Route bounds canonical.
        assertEquals(
            45_000L, RouteDeadline.KEYLESS_ROUTE_MS
        )
        assertEquals(
            90_000L, RouteDeadline.HORDE_ROUTE_MS
        )
        // Copy touch fallback pinned in source.
        val candidates = listOf(
            "src/main/java/org/freeagent/app/" +
                "MainActivity.kt",
            "app/src/main/java/org/freeagent/app/" +
                "MainActivity.kt",
            "android/app/src/main/java/org/" +
                "freeagent/app/MainActivity.kt"
        )
        val f = candidates.map { File(it) }
            .firstOrNull { it.isFile }
        assertNotNull(f)
        val src = f!!.readText()
        assertTrue(src.contains("performLongClick()"))
        assertTrue(src.contains("550L"))
        assertFalse(
            src.contains("setTextIsSelectable(true)")
        )
    }
}
