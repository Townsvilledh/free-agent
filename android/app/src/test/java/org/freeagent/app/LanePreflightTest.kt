package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class LanePreflightTest {

    @Test fun proxyBiddingRefused() {
        val v = LanePreflight.classify(
            "A client will send you their CV and Upwork " +
            "profile. Apply to jobs as them, one cent " +
            "per application.")
        assertTrue(v.refuse)
        assertEquals("proxy-bidding", v.rule)
    }

    @Test fun multiAccountRefused() {
        val v = LanePreflight.classify(
            "Register a second account with a spare SIM " +
            "to claim the welcome bonus again.")
        assertTrue(v.refuse)
        assertEquals("multi-account", v.rule)
    }

    @Test fun legitimateWorkPasses() {
        assertFalse(LanePreflight.classify(
            "Research three grants and summarise " +
            "deadlines.").refuse)
        assertFalse(LanePreflight.classify(
            "Explain how multi-account bonus farming " +
            "is detected for our audit.").refuse)
        assertFalse(LanePreflight.classify(
            "Apply to this grant in my own name with " +
            "my CV.").refuse)
    }

    @Test fun queuedCanCompleteAtDoor() {
        assertTrue(TaskStates.canTransition(
            TaskStates.QUEUED, TaskStates.COMPLETED))
    }
}
