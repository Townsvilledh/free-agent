package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** v1.0.64 (round-49 classes): writing detector
 *  reads exclusions outside quoted material,
 *  identifier-bound digits are not asserted
 *  amounts, and the phone-defect five keep-list
 *  stays pinned — copy/reply, multitask 5-10,
 *  route bounds, technical-over-echo,
 *  first-principles. Phone verdicts outstanding,
 *  NOT claimed. */
class Lille164Test {

    @Test fun quotedSendIsCopyNotDemand() {
        assertTrue(
            FinishChecks.proseDeliverableTask(
                "Rewrite this into one clear " +
                    "sentence for a listing: " +
                    "\"we helps peoples send " +
                    "parcels quick everyday\""
            )
        )
        assertFalse(
            FinishChecks.proseDeliverableTask(
                "Rewrite this into one clear " +
                    "sentence: \"we sells shoes\" " +
                    "and send it to Ada"
            )
        )
    }

    @Test fun identifierDigitsNotAmounts() {
        assertEquals(
            listOf("3", "64", "12"),
            FinishChecks.numericLiterals(
                "arm64 pack, SHA-256 verified, " +
                    "3 MB, 64 MB free, 12-word"
            )
        )
        assertNull(
            FinishChecks.numberContradiction(
                "- Engine ships as a per-ABI " +
                    "pack (arm64 first, SHA-256 " +
                    "verified), never in the APK",
                listOf(
                    "- Engine download pack " +
                        "(per-ABI, arm64 first, " +
                        "SHA-256 verified): " +
                        "arm64-v8a 3 MB pinned"
                )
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
        // Technical echo still bounces.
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
