package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** v1.0.65 (round-50 residuals): summary-table cells
 *  ground in their mapped source, report-file bodies
 *  ground figures/names in step evidence, and the
 *  phone-defect five keep-list stays pinned — copy/
 *  reply, multitask 5-10, route bounds, technical-
 *  over-echo, first-principles. Phone verdicts
 *  outstanding, NOT claimed. */
class Lille165Test {

    private val sources = mapOf(
        "alpha.txt" to "Plan Alpha is a hosted plan. " +
            "It covers Dakar, Accra and Abidjan, and " +
            "it charges a monthly fee.",
        "beta.txt" to "Plan Beta is self-hosted. It " +
            "covers Dakar only. It charges no fee of " +
            "its own - you only pay the server cost."
    )

    private fun table(alpha: String, beta: String) =
        "| Aspect | Plan Alpha | Plan Beta |\n" +
            "|---|---|---|\n" +
            "| Coverage | $alpha | $beta |\n" +
            "| Fees | Monthly fee | Server cost only |"

    @Test fun exclusivityOverListBounces() {
        val defect = FinishChecks
            .summaryTableGroundingDefect(
                table("Dakar only", "Dakar only"),
                sources
            )
        assertNotNull(defect)
        assertTrue(
            defect!!.contains("Dakar, Accra and Abidjan")
        )
    }

    @Test fun trueExclusivityAndFullListPass() {
        assertNull(
            FinishChecks.summaryTableGroundingDefect(
                table(
                    "Dakar, Accra and Abidjan",
                    "Dakar only"
                ),
                sources
            )
        )
    }

    @Test fun assertedNameAbsentBounces() {
        assertNotNull(
            FinishChecks.summaryTableGroundingDefect(
                table("Dakar and Nairobi", "Dakar only"),
                sources
            )
        )
    }

    @Test fun decoratedHeaderSwapBounces() {
        val defect = FinishChecks
            .summaryTableGroundingDefect(
                "| Difference | Plan Alpha (from " +
                    "alpha.txt) | Plan Beta (from " +
                    "beta.txt) |\n|---|---|---|\n" +
                    "| Coverage | Dakar, Accra and " +
                    "Mombasa | Dakar, Accra and " +
                    "Abidjan |",
                sources
            )
        assertNotNull(defect)
        assertTrue(defect!!.contains("Mombasa"))
    }

    @Test fun reportBodyGrounding() {
        val evidence = "FETCH_OK https://example.org" +
            "/data Price: 41.25 from ExampleSource. " +
            "Names ada and bola."
        assertNotNull(
            FinishChecks.reportBodyGroundingDefect(
                "Audit the topic and write findings.md",
                "findings.md",
                "# Findings\n**Source 1: " +
                    "InventedSource**\nPrice: **99.99**\n" +
                    "Names: `ada`, `zainab`\n",
                evidence
            )
        )
        assertNull(
            FinishChecks.reportBodyGroundingDefect(
                "Audit the topic and write findings.md",
                "findings.md",
                "# Findings\n**Source 1: " +
                    "ExampleSource**\nPrice: **41.25**\n" +
                    "Names: `ada`, `bola`\n" +
                    "Source: https://example.org/data\n",
                evidence
            )
        )
        // A filename alone is not a report demand.
        assertNull(
            FinishChecks.reportBodyGroundingDefect(
                "Draft a letter, save findings.md",
                "findings.md",
                "Dear team, the price is 99.99.",
                evidence
            )
        )
    }

    @Test fun phoneFiveKeepList() {
        assertTrue(
            BrowserResources.capacity(350, false, 0)
                .pages >= 5
        )
        assertEquals(
            10,
            BrowserResources.capacity(1000, false, 0)
                .pages
        )
        assertEquals(
            45_000L, RouteDeadline.KEYLESS_ROUTE_MS
        )
        assertEquals(
            90_000L, RouteDeadline.HORDE_ROUTE_MS
        )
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
        assertNotNull(
            FinishChecks.technicalEchoDefect(
                "Write a Python script that " +
                    "parses the CSV and run it",
                "Here is my plan: first you " +
                    "should write a script.",
                0, emptyList()
            )
        )
    }
}
