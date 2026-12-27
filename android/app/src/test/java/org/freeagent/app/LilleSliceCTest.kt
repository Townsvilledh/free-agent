package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Slice C mirrors: fresh probe verdict governs
 *  health (auth-rejected/degraded never READY),
 *  disabled names re-enable, future-dated probe /
 *  proof evidence is stale. */
class LilleSliceCTest {

    private val m = Connectors.TELEGRAM

    @Test fun freshAuthRejectedDemotesReady() {
        val h = Connectors.healthVerdict(
            m, Connectors.State.ENABLED,
            listOf("bot_token"), setOf("bot_token"),
            probeAgeS = 60, probeVerdict = "NOT_CONNECTED")
        assertEquals("NOT_CONNECTED", h.first)
        assertTrue("reconnect" in h.second)
        assertTrue("secure box" in h.second)
    }

    @Test fun freshDegradedDemotesReady() {
        val h = Connectors.healthVerdict(
            m, Connectors.State.WRITE_ENABLED,
            listOf("bot_token"), setOf("bot_token"),
            probeAgeS = 60, probeVerdict = "DEGRADED")
        assertEquals("DEGRADED", h.first)
        assertTrue("no success is claimed" in h.second)
    }

    @Test fun staleAuthRejectedIsStaleProbe() {
        val h = Connectors.healthVerdict(
            m, Connectors.State.ENABLED,
            listOf("bot_token"), setOf("bot_token"),
            probeAgeS = 25 * 3600,
            probeVerdict = "NOT_CONNECTED")
        assertEquals("STALE_PROBE", h.first)
    }

    @Test fun disabledNamesReenableNotInstall() {
        val h = Connectors.healthVerdict(
            m, Connectors.State.DISABLED,
            listOf("bot_token"), emptySet())
        assertEquals("NOT_CONNECTED", h.first)
        assertTrue("re-enable" in h.second)
        assertTrue("bot_token" in h.second)
        assertFalse("install and enable" in h.second)
    }

    @Test fun futureProbeIsStale() {
        val h = Connectors.healthVerdict(
            m, Connectors.State.ENABLED,
            listOf("bot_token"), setOf("bot_token"),
            probeAgeS = -365L * 86400,
            probeVerdict = "CONNECTED")
        assertEquals("STALE_PROBE", h.first)
        assertEquals("STALE_PROBE", Connectors.probeVerdict(
            m, Connectors.State.ENABLED,
            listOf("bot_token"), setOf("bot_token"),
            "ok", probeAgeS = -365L * 86400).first)
    }

    @Test fun futureProofDoesNotProve() {
        val full = PrivateMode.PROOF_STEPS
            .associateWith { true }
        val now = 1_800_000_000L
        val future = PrivateMode.PROOF_STEPS
            .associateWith { now + 365L * 86400 }
        assertFalse(PrivateMode.proofChecklistFresh(
            full, future, now).second)
        val fresh = PrivateMode.PROOF_STEPS
            .associateWith { now - 60 }
        assertTrue(PrivateMode.proofChecklistFresh(
            full, fresh, now).second)
    }
}
