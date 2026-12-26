package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** v1.0.61 phone-defect top priority (Ethuram
 *  17 Dec): copy/reply long-press, browser
 *  multitasking 5-10, stuck-thinking bounds,
 *  technical-over-echo, first-principles generic.
 *  Phone re-test is acceptance, not claimed. */
class Lille161Test {

    @Test fun fluidPostNaming() {
        val task = "Draft one X post announcing " +
            "that a wallet app now supports " +
            "sending Bitcoin over Lightning."
        assertNotNull(FinishChecks.fluidPostDefect(
            task, "Our wallet now supports " +
                "Lightning!"))
        assertNull(FinishChecks.fluidPostDefect(
            task, "Fluid now supports Lightning!"))
        assertNull(FinishChecks.fluidPostDefect(
            "Draft a post about Phantom wallet.",
            "Phantom wallet news."))
    }

    @Test fun browserCapacityFloorFive() {
        // Healthy A12 readings carry 5-10 pages;
        // only genuine low memory queues below 5.
        assertTrue(BrowserResources.capacity(
            350, false, 0).pages >= 5)
        assertTrue(BrowserResources.capacity(
            500, false, 0).pages >= 6)
        assertEquals(10, BrowserResources.capacity(
            1000, false, 0).pages)
        assertTrue(BrowserResources.capacity(
            500, true, 0).reason != null)
    }

    @Test fun routeDeadlinesCanonical() {
        assertEquals(45_000L,
            RouteDeadline.KEYLESS_ROUTE_MS)
        assertEquals(90_000L,
            RouteDeadline.HORDE_ROUTE_MS)
    }

    @Test fun copyTouchFallbackPinned() {
        val candidates = listOf(
            "src/main/java/org/freeagent/app/" +
                "MainActivity.kt",
            "app/src/main/java/org/freeagent/app/" +
                "MainActivity.kt",
            "android/app/src/main/java/org/" +
                "freeagent/app/MainActivity.kt")
        val f = candidates.map { File(it) }
            .firstOrNull { it.isFile }
        assertNotNull(f)
        val src = f!!.readText()
        assertTrue(src.contains("performLongClick()"))
        assertTrue(src.contains("550L"))
        assertTrue(src.contains(
            "showMessageMenu(chatId, index"))
        assertTrue(!src.contains(
            "setTextIsSelectable(true)"))
    }
}
