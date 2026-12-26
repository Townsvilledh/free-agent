package org.freeagent.app

import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/** v1.0.59: route-hang grounding (round-44 probe
 *  FAIL wrong-topic completion), generic economy +
 *  multitask held-page classes are host loop;
 *  phone-unproven. */
class Lille159Test {

    @Test fun wrongTopicRouteFinishBounced() {
        val task = "I sent a message and Lille sat " +
            "on waiting/thinking for 17 minutes " +
            "with no reply. What bounds that now?"
        assertNotNull(FinishChecks.routeFinishDefect(
            task,
            "The latest version is 1.0.58 from the " +
                "public download page."))
    }

    @Test fun canonicalBoundsPass() {
        val task = "Stuck thinking forever — how " +
            "long can one attempt hang?"
        assertNull(FinishChecks.routeFinishDefect(
            task,
            "45 seconds direct, 90 seconds queued " +
                "overall deadline; 4 minute chat / " +
                "3 minute task bounded walk; " +
                "shortest rest wake; live status " +
                "doing/waiting/elapsed/last moved; " +
                "phone re-test is acceptance."))
    }

    @Test fun nonRouteTaskUntouched() {
        assertNull(FinishChecks.routeFinishDefect(
            "Summarise this passage.", "Done."))
    }
}
