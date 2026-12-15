package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.58: model checksum pinning (official HF GGUF,
 *  SHA-256 verified by streamed download hash on host
 *  2026-12-15), consent/space/metered gate, deletable;
 *  research/browser/planning/writing classes are host
 *  loop; phone-unproven, ENGINE_UNPROVEN. */
class Lille158Test {

    @Test fun pinnedModels() {
        val pinned = PrivateMode.MODELS.filter {
            it.sha256.length == 64 }
        assertTrue(pinned.size >= 2)
        for (m in pinned) {
            assertTrue(m.url.startsWith(
                "https://huggingface.co/"))
            assertTrue(m.url.contains("/resolve/"))
            assertTrue(PrivateMode.modelGate(
                m, 8, Long.MAX_VALUE / 4,
                false, true).first)
            assertFalse(PrivateMode.modelGate(
                m, 8, Long.MAX_VALUE / 4,
                false, false).first)
            assertFalse(PrivateMode.modelGate(
                m, 8, Long.MAX_VALUE / 4,
                true, true).first)
            assertTrue(PrivateMode.modelVerify(
                m, m.sha256.uppercase()))
        }
        val byId = PrivateMode.MODELS.associateBy { it.id }
        assertEquals(386404992L,
            byId["smollm2-360m-q8"]!!.bytes)
        assertEquals(491400032L,
            byId["qwen2.5-0.5b-q4"]!!.bytes)
        assertFalse(PrivateMode.ENGINE_SHIPPED)
    }


    @Test
    fun fiveConcurrentBrowserPagesProgress() {
        // A12-class reading that used to cap at 2.
        assertTrue(BrowserResources.capacity(400, false, 0).pages >= 5)
        assertTrue(BrowserResources.capacity(1200, false, 0).pages >= 8)
        val gate = TaskGate {
            BrowserResources.capacity(400, false, 0)
        }
        val lanes = mutableSetOf<Int>()
        for (i in 1..5) {
            assertTrue(gate.tryAcquire("job-$i", true))
            val lane = gate.acquireLane("job-$i")
            assertNotNull(lane)
            lanes.add(lane!!)
        }
        assertEquals(5, lanes.size)
        assertEquals(5, gate.drivingOwners().size)
        // Parked job releases its driving slot.
        gate.release("job-1", reserveLane = true)
        assertEquals(4, gate.drivingOwners().size)
        assertTrue(gate.isDormant(gate.laneOf("job-1")!!))
        // Identity separation per jar intact.
        assertTrue(BrowserPanel.queuedObservation("x")
            .contains("never a failure"))
    }
}
