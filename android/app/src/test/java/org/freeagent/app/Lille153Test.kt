package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.53: steering grounding, transcript
 *  RecyclerView math, native-lane evaluation, live
 *  vision opt-in gate. Phone shapes unproven. */
class Lille153Test {

    @Test fun steeringDescriptionGrounded() {
        val d = TaskSteer.description()
        assertTrue(d.contains("pendingSteers"))
        assertTrue(d.contains("next step"))
        assertTrue(d.contains("nothing is restarted"))
        assertTrue(d.contains("not a new task"))
    }

    @Test fun transcriptMathNearBottom() {
        assertTrue(TranscriptMath.isNearBottom(99, 100))
        assertTrue(TranscriptMath.isNearBottom(96, 100))
        assertFalse(TranscriptMath.isNearBottom(50, 100))
        assertTrue(TranscriptMath.isNearBottom(-1, 0))
        assertEquals(99, TranscriptMath.scrollTarget(100))
        assertEquals(-1, TranscriptMath.scrollTarget(0))
        assertEquals(16,
            TranscriptMath.attachedBound(1000, 10))
    }

    @Test fun visionGateAllConditions() {
        assertFalse(AttachmentSense
            .visionRouteGate(false, true).first)
        assertFalse(AttachmentSense
            .visionRouteGate(true, false).first)
        assertFalse(AttachmentSense.visionRouteGate(
            true, true, privateContent = true).first)
        val (ok, line) =
            AttachmentSense.visionRouteGate(true, true)
        assertTrue(ok)
        assertTrue(line.contains("llama-4-scout"))
    }

    @Test fun nativeLaneHonest() {
        assertFalse(PrivateMode.ENGINE_SHIPPED)
        val line = PrivateMode.nativeLaneLine()
        assertTrue(line.contains("pinned-NDK"))
        assertTrue(line.contains("dispatch-proven"))
        assertTrue(line.contains("banned"))
        assertTrue(PrivateMode.statusLine(
            4, 2L * 1024 * 1024 * 1024)
            .contains("not in this build yet"))
    }
}
