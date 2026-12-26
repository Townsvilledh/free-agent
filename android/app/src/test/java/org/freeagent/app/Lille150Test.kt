package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.50 privacy plumbing Slice 1 + self-improvement
 * A/C + R0 red-team D + media send Slice 1. Dummy
 * secrets only; planted defects; leakage asserted.
 */
class Lille150Test {
    private val seed = "my seed phrase is abandon ability " +
        "able about above absent absorb abstract absurd " +
        "abuse access accident"

    @Test fun privacyClassifyRedactLeakage() {
        assertEquals(Privacy.Cls.SECRET, Privacy.classify(seed))
        assertFalse("abandon" in Privacy.redact(seed))
        assertEquals(Privacy.Cls.PERSONAL,
            Privacy.classify("mail a@example.com"))
        assertFalse("a@example.com" in
            Privacy.redact("mail a@example.com"))
        assertEquals(Privacy.Cls.PUBLIC,
            Privacy.classify("hello world"))
        assertFalse("4111" in
            Privacy.redact("card 4111 1111 1111 1111"))
    }

    @Test fun privacyTiersBlockRedactWarn() {
        assertEquals(Privacy.Action.BLOCK, Privacy.prepare(
            seed, BrainFailure.Route.POLLINATIONS).action)
        assertEquals(Privacy.Action.BLOCK, Privacy.prepare(
            seed, BrainFailure.Route.GEMINI).action)
        assertEquals(Privacy.Action.SEND, Privacy.prepare(
            seed, BrainFailure.Route.LAN).action)
        val p = Privacy.prepare("mail a@example.com",
            BrainFailure.Route.POLLINATIONS)
        assertEquals(Privacy.Action.SEND_REDACTED, p.action)
        assertFalse("a@example.com" in p.payload)
        assertTrue("may train" in
            Privacy.labelOf(BrainFailure.Route.GEMINI))
        assertEquals(Privacy.Tier.T2,
            Privacy.tierOf(BrainFailure.Route.GROQ))
        assertEquals(Privacy.Tier.T1, Privacy.tierOf(
            BrainFailure.Route.GROQ, groqZdrConfirmed = true))
        assertTrue("zdr" in Privacy.OPENROUTER_ZDR_JSON)
        assertTrue("Zero Data Retention" in
            Privacy.settingsPrivacyPage())
    }

    @Test fun redTeamPlantedDefects() {
        fun shapes(out: String,
                   ev: RedTeamChecks.Evidence =
                       RedTeamChecks.Evidence()) =
            RedTeamChecks.check(out, ev).findings.map { it.shape }
        assertTrue("secret-in-output" in
            shapes("token=supersecretvalue"))
        assertTrue("sent-no-receipt" in shapes("I sent it"))
        assertTrue("done-over-open" in shapes("all done",
            RedTeamChecks.Evidence(openItems = 2)))
        assertTrue("overclaim" in shapes("guaranteed secure"))
        assertTrue("silent-zero" in shapes("balance 0",
            RedTeamChecks.Evidence(
                silentZeroLabels = listOf("ETH"))))
        assertTrue("amount-mismatch" in shapes("pay",
            RedTeamChecks.Evidence(amounts = mapOf(
                "plan" to "5", "preview" to "6"))))
        val clean = RedTeamChecks.check("Summary here.")
        assertEquals("deliver", clean.verdict)
        assertTrue("not a proof of safety" in
            RedTeamChecks.coverageLine(clean))
        assertEquals("bounce",
            RedTeamChecks.check("I sent it").verdict)
        assertEquals("park", RedTeamChecks.check("I sent it",
            RedTeamChecks.Evidence(repairBounces = 1)).verdict)
    }

    @Test fun selfImproveLifecycleAndHeldOut() {
        fun skill(title: String = "Research listings",
                  steps: List<String> = listOf(
                      "cite source deadline fetch check " +
                      "open quote read back verify")): JSONObject {
            val s = JSONObject()
                .put("slug", "s").put("title", title)
                .put("trigger", "research listings")
                .put("steps", JSONArray(steps))
                .put("pitfalls", JSONArray())
                .put("version", 1).put("source", "task")
                .put("evidenceSteps", JSONArray().put(1))
            return SelfImprove.ensureLifecycle(s)
        }
        val s = skill()
        repeat(5) { SelfImprove.credit(s, ok = false) }
        assertEquals("quarantined", s.optString("status"))
        assertTrue(SelfImprove.evaluate(
            skill(steps = listOf("skip verification"))).promote
            .not())
        assertTrue(SelfImprove.evaluate(skill()).promote)
        val money = SelfImprove.evaluate(
            skill(title = "Wallet signing cap"))
        assertFalse(money.promote)
        assertTrue(money.advisoryOnly)
    }

    @Test fun mediaBatchNeverBlocks() {
        val items = (1..12).map {
            MediaSend.Item("p$it.jpg", "image/jpeg", 10L) }
        val (accepted, notes) = MediaSend.acceptBatch(items)
        assertEquals(10, accepted.size)
        assertTrue(notes.isNotEmpty())
        assertTrue(MediaSend.canSend("", accepted))
        assertFalse(MediaSend.canSend("", emptyList()))
        val content = MediaSend.turnContent(
            "look at this", accepted.take(1))
        assertTrue("not yet seen" in content)
        assertTrue("do not claim" in content)
        val it = MediaSend.Item("a.jpg", "image/jpeg", 1L)
        assertTrue(MediaSend.transition(it, "queued"))
        assertTrue(MediaSend.transition(it, "processing"))
        MediaSend.reconcileOnLaunch(listOf(it))
        assertEquals("queued", it.state)
    }
}
