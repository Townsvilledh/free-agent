package org.freeagent.app

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Bounded task concurrency + per-task browser lanes
 * (v1.0.39, Ethuram's multitasking ruling). Admission
 * never waits on a lane; each browser task drives its
 * own lane; identity passes are exclusive because the
 * lanes share one cookie store.
 */
class TaskGateTest {

    @Test
    fun twoTasksInterleaveToCompletion() {
        val gate = TaskGate()
        val progress = mutableMapOf("a" to 0, "b" to 0)
        assertTrue(gate.tryAcquire("a", needsBrowser = false))
        assertTrue(gate.tryAcquire("b", needsBrowser = false))
        repeat(3) {
            progress["a"] = progress.getValue("a") + 1
            progress["b"] = progress.getValue("b") + 1
        }
        assertEquals(3, progress.getValue("a"))
        assertEquals(3, progress.getValue("b"))
        gate.release("a")
        gate.release("b")
        assertEquals(0, gate.runningCount())
    }

    @Test
    fun runSlotsAreBounded() {
        // v1.0.58: admission bound is runaway
        // protection (10 runs, Ethuram 5-10 browser
        // multitask), not a browsing limit.
        val gate = TaskGate()
        for (id in listOf("a", "b", "c", "d", "e", "f",
                "g", "h", "i", "j")) {
            assertTrue(gate.tryAcquire(id, needsBrowser = false))
        }
        assertFalse(gate.tryAcquire("k", needsBrowser = false))
        gate.release("a")
        assertTrue(gate.tryAcquire("k", needsBrowser = false))
    }

    @Test
    fun twoBrowserTasksInDifferentChatsBothProgress() {
        // The multitasking defect: the second job sat
        // idle behind the first job's browser. Now both
        // are admitted AND both hold a lane at once.
        val gate = TaskGate()
        assertTrue(gate.tryAcquire("fluid-hunt", needsBrowser = true))
        assertTrue(gate.tryAcquire("mostro", needsBrowser = true))
        val laneA = gate.acquireLane("fluid-hunt")
        val laneB = gate.acquireLane("mostro")
        assertNotNull(laneA)
        assertNotNull(laneB)
        assertNotEquals(laneA, laneB)
        assertEquals(laneA, gate.laneOf("fluid-hunt"))
        assertEquals(laneB, gate.laneOf("mostro"))
        assertFalse(gate.allLanesBusyFor("fluid-hunt"))
        assertFalse(gate.allLanesBusyFor("mostro"))
    }

    @Test
    fun thirdBrowserTaskIsAdmittedAndWorksWhileQueued() {
        // Resource bound full (tight-memory reading):
        // the run is still admitted — its non-browser
        // steps proceed; only its browser step queues,
        // with the resource reason named.
        val gate = TaskGate {
            BrowserResources.capacity(300, true, 0)
        }
        // 1.0.58 floor is 3 even tight: fill all three.
        for (id in listOf("a", "b", "d")) {
            gate.tryAcquire(id, needsBrowser = true)
            assertNotNull(gate.acquireLane(id))
        }
        assertTrue(gate.tryAcquire("c", needsBrowser = true))
        assertTrue(gate.isRunning("c"))
        assertNull(gate.acquireLane("c"))
        assertTrue(gate.allLanesBusyFor("c"))
        assertTrue(
            gate.queueReason("c")!!.contains("memory"))
        // A page freeing admits its browser step.
        gate.release("a")
        assertNotNull(gate.acquireLane("c"))
        assertFalse(gate.allLanesBusyFor("c"))
    }

    @Test
    fun nonBrowserTaskNeverWaitsOnALane() {
        val gate = TaskGate()
        gate.tryAcquire("a", needsBrowser = true)
        gate.tryAcquire("b", needsBrowser = true)
        gate.acquireLane("a")
        gate.acquireLane("b")
        assertTrue(gate.tryAcquire("brain", needsBrowser = false))
        assertTrue(gate.isRunning("brain"))
    }

    @Test
    fun parkedTaskKeepsItsLaneReserved() {
        val gate = TaskGate()
        gate.tryAcquire("parked", needsBrowser = true)
        val lane = gate.acquireLane("parked")
        gate.release("parked", reserveLane = true)
        assertEquals(0, gate.runningCount())
        assertEquals(lane, gate.laneOf("parked"))
        // Another task takes the OTHER lane, never the
        // parked page's.
        gate.tryAcquire("other", needsBrowser = true)
        val otherLane = gate.acquireLane("other")
        assertNotNull(otherLane)
        assertNotEquals(lane, otherLane)
        // Resuming re-acquires its own lane.
        gate.tryAcquire("parked", needsBrowser = true)
        assertEquals(lane, gate.acquireLane("parked"))
        // Terminal settle releases it.
        gate.release("parked")
        assertNull(gate.laneOf("parked"))
    }

    @Test
    fun identityExclusiveWaitsForLanesAndBlocksNewOnes() {
        // Lanes share one cookie store: an account
        // switch / identity read never runs across
        // another task's lane, and no new lane is
        // handed out while it runs.
        val gate = TaskGate()
        gate.tryAcquire("browser-1", needsBrowser = true)
        gate.acquireLane("browser-1")
        assertNull(gate.acquireIdentityExclusive("session"))
        gate.release("browser-1")
        val lane = gate.acquireIdentityExclusive("session")
        assertNotNull(lane)
        gate.tryAcquire("browser-2", needsBrowser = true)
        assertNull(gate.acquireLane("browser-2"))
        assertTrue(gate.allLanesBusyFor("browser-2"))
        gate.release("session")
        assertNotNull(gate.acquireLane("browser-2"))
    }

    @Test
    fun identityExclusiveAllowsOwnReservedLaneOnly() {
        val gate = TaskGate()
        gate.tryAcquire("parked", needsBrowser = true)
        gate.acquireLane("parked")
        gate.release("parked", reserveLane = true)
        // Its own re-check may run on its reserved lane…
        assertNotNull(gate.acquireIdentityExclusive("parked"))
        gate.release("parked", reserveLane = true)
        // …but another task's session pass may not
        // switch the account under the parked page.
        assertNull(gate.acquireIdentityExclusive("session"))
    }

    @Test
    fun laneAffinityPrefersTheStampedLane() {
        val gate = TaskGate()
        gate.tryAcquire("a", needsBrowser = true)
        assertEquals(1, gate.acquireLane("a", preferredLane = 1))
        gate.release("a")
        gate.tryAcquire("b", needsBrowser = true)
        assertEquals(0, gate.acquireLane("b", preferredLane = 0))
    }

    @Test
    fun identityStampsStayPerLaneCorrect() {
        // Each stamp records the lane that read it; a
        // stamp from lane 0 is never rewritten as lane
        // 1's read, and freshness judges against
        // activity on ANY lane.
        val recA = JSONObject().put("id", "a")
        val recB = JSONObject().put("id", "b")
        SessionIdentity.stamp(recA, "alice", 1_000L, lane = 0)
        SessionIdentity.stamp(recB, "alice", 2_000L, lane = 1)
        assertEquals(0, recA.optInt(SessionIdentity.LANE_FIELD))
        assertEquals(1, recB.optInt(SessionIdentity.LANE_FIELD))
        // Lane 1 moved at t=3000: lane 0's stamp is
        // stale (shared identity), lane 1's own later
        // stamp is not.
        assertTrue(SessionIdentity.stampStale(recA, 3_000L))
        SessionIdentity.stamp(recB, "alice", 4_000L, lane = 1)
        assertFalse(SessionIdentity.stampStale(recB, 3_000L))
    }
}
