package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.math.BigInteger

/** v1.0.68 small fixes (Ethuram phone screenshots
 * 22 Dec): finish figure-missing park, WETH failed
 * reads, plan-ready waiting, browser flashing. */
class Lille168Test {

    @Test fun honestNoFigureCloseIsNotDegenerate() {
        val reason = FinishChecks.degenerateReason(
            "I could not verify a live minimum — checked " +
                "the route sources and no live quote answered.",
            emptyList(), emptyList(), emptyMap(),
            emptyList(), emptyList(),
            "what is the minimum amount to swap"
        )
        assertNull(reason)
    }

    @Test fun figureDemandedStillBouncesBareFinish() {
        val reason = FinishChecks.degenerateReason(
            "Done, all sorted.",
            emptyList(), emptyList(), emptyMap(),
            emptyList(), emptyList(),
            "what is the minimum amount to swap"
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("fetch the figure live"))
    }

    @Test fun trimmedUint256WordParses() {
        assertEquals(BigInteger.ZERO, RpcChain.parseUint256Word("0x0"))
        assertEquals(
            BigInteger.valueOf(0x1234),
            RpcChain.parseUint256Word("0x1234")
        )
    }

    @Test fun plainYesApprovesPlan() {
        assertTrue(PlanAct.isApprovalMessage("yes"))
        assertTrue(PlanAct.isApprovalMessage("run it"))
        assertTrue(
            PlanAct.parkNote("plan", "")
                .contains("not running yet")
        )
    }
}
