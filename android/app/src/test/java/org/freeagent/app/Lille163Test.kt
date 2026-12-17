package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** v1.0.63 (round-48 classes): prose deliverables
 *  (plan, short-form draft, claim audit) exempt from
 *  the technical-echo gate, and the phone-defect
 *  five keep-list stays pinned — copy/reply,
 *  multitask 5-10, route bounds, technical-over-echo,
 *  first-principles. Phone verdicts outstanding,
 *  NOT claimed. */
class Lille163Test {

    @Test fun proseDeliverablesLand() {
        assertNull(
            FinishChecks.technicalEchoDefect(
                "I have two days to prepare a demo " +
                    "video, README and final build. " +
                    "Make a day-by-day plan.",
                "Day 1: build first. Day 2: record.",
                0, emptyList()
            )
        )
        assertNull(
            FinishChecks.technicalEchoDefect(
                "Evaluate this claim: a quick check " +
                    "means the app is guaranteed " +
                    "safe. Answer plainly.",
                "That claim is false; a quick " +
                    "check is weak evidence, never " +
                    "a guarantee.",
                0, emptyList()
            )
        )
        assertTrue(
            FinishChecks.proseDeliverableTask(
                "Compose a caption announcing our " +
                    "bakery now takes card payments"
            )
        )
        assertFalse(
            FinishChecks.proseDeliverableTask(
                "Audit this claim and save the " +
                    "report to audit.md"
            )
        )
    }

    @Test fun technicalEchoStillBounces() {
        assertNotNull(
            FinishChecks.technicalEchoDefect(
                "Write a Python script that " +
                    "parses the CSV and run it",
                "Here is my plan: first you " +
                    "should write a script that " +
                    "parses the CSV, then run it.",
                0, emptyList()
            )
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
