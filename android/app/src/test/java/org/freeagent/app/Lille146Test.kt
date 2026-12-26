package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.46: UX chips + wallet skeleton/scoped retry.
 *  Chips state only what the record proves. */
class Lille146Test {

    @Test
    fun receiptOnlyForVerifiedFinish() {
        assertEquals(
            "Verified · report.md",
            UxChips.receiptChip(
                true, false, 0, listOf("report.md"))?.label)
        assertNull(UxChips.receiptChip(
            false, false, 0, listOf("report.md")))
        assertNull(UxChips.receiptChip(
            true, true, 0, listOf("report.md")))
        assertNull(UxChips.receiptChip(
            true, false, 2, listOf("report.md")))
    }

    @Test
    fun nextStepsNameRealMovesOnly() {
        assertEquals(
            listOf("resume"),
            UxChips.nextSteps(
                "waiting_route", emptyList(), true)
                .map { it.action })
        assertEquals(
            listOf("open_output", "follow_up"),
            UxChips.nextSteps(
                "completed", listOf("a.md"), false)
                .map { it.action })
        assertTrue(UxChips.nextSteps(
            "running", emptyList(), true).isEmpty())
    }

    @Test
    fun guardRetryNeverForHumanWalls() {
        assertEquals(
            "Retry", UxChips.guardRetry("failed_read")?.label)
        assertNull(UxChips.guardRetry("human_wall"))
        assertNull(UxChips.guardRetry("credential_gate"))
    }

    @Test
    fun walletSkeletonRowsAndScopedRetry() {
        val rows = WalletSkeleton.rows(
            "Base", listOf("ETH", "USDC"))
        assertTrue(rows.contains("ETH: —"))
        assertTrue(rows.contains("USDC: —"))
        val line = WalletSkeleton.scopedRetryLine(
            "Base", listOf("USDC"))!!
        assertTrue(line.contains("not a zero"))
        assertTrue(line.contains("retry Base only"))
        assertNull(WalletSkeleton.scopedRetryLine(
            "Base", emptyList()))
    }
}
