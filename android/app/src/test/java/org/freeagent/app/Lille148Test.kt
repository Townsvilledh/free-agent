package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.math.BigInteger

/**
 * v1.0.48 on-device defects (Ethuram's phone,
 * 2026-12-13): Chrome-tabs multitasking, duplicate
 * progress lines, wallet unknown≠0, paused-card
 * dedupe. Each test pins the exact shape his
 * screenshot showed.
 */
class Lille148Test {

    // ---- 1. Chrome-tabs multitasking ----

    @Test
    fun threeJobsBrowseInParallelOnHealthyPhone() {
        val gate = TaskGate()
        val pages = listOf("x-create", "github", "research")
            .map { id ->
                assertTrue(gate.tryAcquire(id, true))
                gate.acquireLane(id)
            }
        assertTrue(pages.all { it != null })
        assertEquals(3, pages.toSet().size)
        for (id in listOf("x-create", "github", "research")) {
            assertFalse(gate.allLanesBusyFor(id))
        }
    }

    @Test
    fun parkedHumanCheckReleasesDrivingSlotImmediately() {
        // Tight resources: one driving page. The X job
        // parks at a human check — its page rests as a
        // dormant tab and the next job drives at once.
        val gate = TaskGate {
            BrowserResources.capacity(300, true, 0)
        }
        gate.tryAcquire("x-create", true)
        val parkedPage = gate.acquireLane("x-create")
        assertNotNull(parkedPage)
        gate.release("x-create", reserveLane = true)
        assertTrue(gate.isDormant(parkedPage!!))
        gate.tryAcquire("github", true)
        val page = gate.acquireLane("github")
        assertNotNull(page)
        assertNotEquals(parkedPage, page)
        // The parked job resumes onto its own page.
        gate.release("github")
        gate.tryAcquire("x-create", true)
        assertEquals(parkedPage, gate.acquireLane("x-create"))
    }

    @Test
    fun twoParkedJobsNeverBlockANewJob() {
        // The 1.0.46 defect exactly: two resting jobs
        // held the whole fixed pool.
        val gate = TaskGate {
            BrowserResources.capacity(600, false, 0)
        }
        for (id in listOf("parked-a", "parked-b")) {
            gate.tryAcquire(id, true)
            assertNotNull(gate.acquireLane(id))
            gate.release(id, reserveLane = true)
        }
        gate.tryAcquire("new-job", true)
        assertNotNull(gate.acquireLane("new-job"))
        assertFalse(gate.allLanesBusyFor("new-job"))
    }

    @Test
    fun identityExclusiveIsPerProfileJar() {
        val gate = TaskGate()
        // Lille's own jar browsing does not block the
        // user's identity pass, and vice versa.
        gate.tryAcquire("x-create", true)
        assertNotNull(
            gate.acquireLane(
                "x-create", null, BrowserProfiles.LILLE_OWN))
        gate.tryAcquire("session", true)
        assertNotNull(
            gate.acquireIdentityExclusive(
                "session", BrowserProfiles.USER))
        // Same jar: a new user-profile page queues
        // while the identity pass holds it…
        gate.tryAcquire("user-job", true)
        assertNull(
            gate.acquireLane(
                "user-job", null, BrowserProfiles.USER))
        assertTrue(
            gate.queueReason("user-job", BrowserProfiles.USER)!!
                .contains("sign-in"))
        // …but Lille's own jar keeps browsing.
        gate.tryAcquire("own-job", true)
        assertNotNull(
            gate.acquireLane(
                "own-job", null, BrowserProfiles.LILLE_OWN))
        gate.release("session")
        assertNotNull(
            gate.acquireLane(
                "user-job", null, BrowserProfiles.USER))
    }

    @Test
    fun resourceBoundNamesItsReason() {
        val tight = BrowserResources.capacity(280, true, 0)
        assertEquals(3, tight.pages)  // 1.0.58 floor
        assertTrue(tight.reason!!.contains("memory"))
        val healthy = BrowserResources.capacity(1200, false, 0)
        assertTrue(healthy.pages >= 4)
        assertNull(healthy.reason)
        val hot = BrowserResources.capacity(1200, false, 3)
        assertEquals(5, hot.pages)  // 1.0.58 thermal floor
        assertTrue(hot.reason!!.contains("hot"))
        // Panel line carries the reason, not "busy".
        val line = BrowserPanel.waitingLine(
            listOf("Create Lille's X account"), tight.reason)
        assertTrue(line.contains("memory is tight"))
        assertFalse(line.contains("browser is busy"))
        assertTrue(
            BrowserPanel.queuedObservation(tight.reason)
                .contains("memory is tight"))
    }

    @Test
    fun dormantTabsEvictOldestBeyondBound() {
        val gate = TaskGate {
            BrowserResources.capacity(300, true, 0)
        }
        for (id in listOf("p1", "p2", "p3", "p4")) {
            gate.tryAcquire(id, true)
            gate.acquireLane(id)
            gate.release(id, reserveLane = true)
        }
        // Capacity 3: oldest dormant tab evicted.
        assertNull(gate.laneOf("p1"))
        assertNotNull(gate.laneOf("p4"))
        assertEquals(1, gate.drainEvictions().size)
    }

    // ---- 2. Duplicate progress lines ----

    @Test
    fun duplicatePairCollapsesWithCount() {
        val text = "Checked the X sign-in\n" +
            "Checked the X sign-in\n" +
            "Opened github.com\nOpened github.com"
        val out = TaskTransparency.collapseRepeatedLines(text)
        assertEquals(
            "Checked the X sign-in · ×2\n" +
                "Opened github.com · ×2",
            out)
        // Single lines untouched; stored text is the
        // caller's — render only.
        assertEquals(
            "one\ntwo",
            TaskTransparency.collapseRepeatedLines("one\ntwo"))
    }

    @Test
    fun stepListCountsConsecutiveRepeats() {
        val steps = listOf(
            TaskTransparency.Step("Checked the X sign-in"),
            TaskTransparency.Step("Checked the X sign-in"),
            TaskTransparency.Step("Opened github.com"),
            TaskTransparency.Step("Opened github.com"),
            TaskTransparency.Step("Opened github.com", ok = false)
        )
        assertEquals(
            listOf(
                "✓ Checked the X sign-in · ×2",
                "✓ Opened github.com · ×2",
                "✗ Opened github.com — didn't work"
            ),
            TaskTransparency.countedStepLines(steps))
    }

    // ---- 3. Wallet unknown ≠ 0 ----

    private fun balance(
        symbol: String, contract: String?, raw: BigInteger?
    ) = WalletEngine.AssetBalance(
        WalletGate.Token(symbol, contract, 18, "test"),
        raw, if (raw == null) null else "rpc")

    @Test
    fun failedReadsNamedTrueZeroStands() {
        val families = listOf(
            "Ethereum" to WalletSummary.Family.Loaded(
                listOf(
                    balance("ETH", null, BigInteger.ZERO),
                    balance("USDC", "0xabc", null))),
            "Bitcoin" to WalletSummary.Family.Loaded(
                listOf(balance("BTC", null, BigInteger.ZERO))),
            "Solana" to WalletSummary.Family.Loaded(
                listOf(
                    balance("SOL", null, null),
                    balance("USDC", "mint", BigInteger.TEN)))
        )
        val text = WalletSummary.cardText(families)
        // True zeros from successful reads stand…
        assertTrue(text.contains("Ethereum · ETH 0"))
        assertTrue(text.contains("Bitcoin · BTC 0"))
        // …failed native is unknown, never 0, and a
        // loaded token still shows beside it.
        assertTrue(text.contains("Solana · — couldn't load"))
        assertFalse(text.contains("SOL 0"))
        // The warning names exactly what failed.
        assertTrue(text.contains("Ethereum (USDC)"))
        assertTrue(text.contains("Solana (SOL)"))
        assertTrue(text.contains("not zeros"))
        assertFalse(text.contains("Some balances didn't load"))
    }

    // ---- 4. Paused cards distinct + deduped ----

    private fun pausedTask(
        id: String, title: String, note: String
    ): JSONObject {
        val plan = JSONObject().put(
            "subgoals",
            JSONArray().put(
                JSONObject()
                    .put("text", "Write the report")
                    .put("status", "open")))
        return JSONObject()
            .put("id", id)
            .put("title", title)
            .put("text", title)
            .put("state", TaskStates.PAUSED)
            .put(ChatTaskLink.ORIGIN_FIELD, "chat-1")
            .put("note", note)
            .put("planState", plan)
    }

    @Test
    fun pausedCardsNameJobReasonRemaining() {
        val a = ChatTaskLink.reportFor(
            pausedTask("a", "Fluid bug hunt", "route rested"),
            TaskStates.PAUSED)!!
        val b = ChatTaskLink.reportFor(
            pausedTask("b", "Mostro check", "wall hit"),
            TaskStates.PAUSED)!!
        assertTrue(a.contains("Fluid bug hunt"))
        assertTrue(b.contains("Mostro check"))
        assertTrue(a.contains("Why: route rested"))
        assertNotEquals(a, b)
    }

    // ---- 5. Notification dedupe (watch repeats) ----

    private class FakeProactiveData : ProactiveData {
        val cmts = mutableListOf<JSONObject>()
        val rpts = mutableListOf<JSONObject>()
        val pks = mutableMapOf<String, String>()
        override fun commitments() = cmts.toMutableList()
        override fun saveCommitments(
            list: List<JSONObject>) {
            cmts.clear(); cmts.addAll(list)
        }
        override fun reports() = rpts.toMutableList()
        override fun saveReports(list: List<JSONObject>) {
            rpts.clear(); rpts.addAll(list)
        }
        override fun pickups() = pks.toMutableMap()
        override fun savePickups(
            map: Map<String, String>) {
            pks.clear(); pks.putAll(map)
        }
    }

    private class FakeHeartbeat : HeartbeatData {
        var signature = ""
        var reported: Set<String> = emptySet()
        override fun heartbeatText(): String? = null
        override fun heartbeatSignature() = signature
        override fun saveHeartbeatSignature(
            signature: String) {
            this.signature = signature
        }
        override fun reportedNeedKeys() = reported
        override fun saveReportedNeedKeys(
            keys: Set<String>) {
            reported = keys
        }
    }

    @Test
    fun sameFinishedResultNotifiesOnceAcrossPasses() {
        // Ethuram's phone: identical watch result at
        // 7:22, 8:17, 8:36, 8:51. One report, one
        // watch result, then silence.
        val data = FakeProactiveData()
        val hb = FakeHeartbeat()
        val finished = JSONObject()
            .put("id", "x-create")
            .put("text", "Create your OWN X account")
            .put("state", TaskStates.COMPLETED)
            .put("updatedAt", 1_000L)
        var watchTotal = 0
        repeat(4) { pass ->
            val summary = ProactivePass(
                data, { listOf(finished) },
                { 200 to "" }, { 2_000L + pass },
                heartbeat = hb
            ).run()
            watchTotal += summary.watchResults.size
        }
        assertEquals(1, watchTotal)
        assertEquals(1, data.rpts.size)
        // A genuine state change notifies again.
        finished.put("state", TaskStates.FAILED)
        val changed = ProactivePass(
            data, { listOf(finished) },
            { 200 to "" }, { 9_000L }, heartbeat = hb
        ).run()
        assertEquals(1, changed.watchResults.size)
        assertEquals(2, data.rpts.size)
    }

    @Test
    fun notificationIdentityIsStableForUpdateInPlace() {
        val key = "watch:unreported:x-create:completed"
        assertEquals(
            LilleNotify.tagFor(key),
            LilleNotify.tagFor(key))
        assertEquals(
            LilleNotify.notificationIdFor(key),
            LilleNotify.notificationIdFor(key))
        assertNotEquals(
            LilleNotify.tagFor(key),
            LilleNotify.tagFor(
                "watch:unreported:x-create:failed"))
    }

    @Test
    fun identicalPausedCardIsNotSentTwice() {
        val task = pausedTask("a", "Fluid bug hunt", "rested")
        task.put(
            ChatTaskLink.REPORTED_SIG_FIELD,
            ChatTaskLink.reportSignature(
                task, TaskStates.PAUSED))
        assertNull(
            ChatTaskLink.reportFor(task, TaskStates.PAUSED))
        // A changed reason reports again.
        task.put("note", "a different reason")
        assertNotNull(
            ChatTaskLink.reportFor(task, TaskStates.PAUSED))
    }
}
