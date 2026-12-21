package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.67 privacy completion (Ethuram 21 Dec: "Why is
 *  privacy waiting"). Held-out fixtures, per-route
 *  prepareMessages (fallback-spill fix), consent payload
 *  identity, tier restriction. Dummy secrets only. */
class Lille167Test {
    private val seed = "seed phrase: abandon ability able " +
        "about above absent absorb abstract absurd abuse " +
        "access accident"

    @Test fun heldOutClassifyRedact() {
        val cases = listOf(
            "my password is hunter2x" to "hunter2x",
            "482913 is my code" to "482913",
            "backup phrase abandon ability able about above " +
                "absent absorb abstract absurd abuse access " +
                "accident" to "abandon",
            "sort code 04-06-75 please" to "04-06-75",
            "address: 16 Ben Oyeka Street, Lagos" to
                "Ben Oyeka",
            "bvn 22212345678" to "22212345678"
        )
        for ((text, needle) in cases) {
            assertTrue(text,
                Privacy.classify(text) != Privacy.Cls.PUBLIC)
            assertFalse(text, needle in Privacy.redact(text))
        }
        assertEquals(Privacy.Cls.PUBLIC,
            Privacy.classify("what is bitcoin"))
        assertEquals(Privacy.Cls.PUBLIC,
            Privacy.classify("commit 537f92c shipped"))
    }

    private fun msgs(user: String) = listOf(
        "system" to "sys", "user" to user)

    @Test fun secretBlockedPublicAndMayTrain() {
        for (route in listOf(
            BrainFailure.Route.POLLINATIONS,
            BrainFailure.Route.HORDE,
            BrainFailure.Route.GEMINI,
            BrainFailure.Route.GROQ,
            BrainFailure.Route.CEREBRAS,
            BrainFailure.Route.AGENTROUTER)) {
            val p = Privacy.prepareMessages(msgs(seed), route)
            assertEquals(route.name,
                Privacy.Action.BLOCK, p.action)
            assertTrue(p.messages.isEmpty())
        }
        for (route in listOf(
            BrainFailure.Route.LAN,
            BrainFailure.Route.OPENROUTER)) {
            assertEquals(route.name, Privacy.Action.SEND,
                Privacy.prepareMessages(msgs(seed), route)
                    .action)
        }
        // Groq T1 only after user confirms ZDR.
        assertEquals(Privacy.Action.SEND,
            Privacy.prepareMessages(msgs(seed),
                BrainFailure.Route.GROQ,
                groqZdrConfirmed = true).action)
    }

    @Test fun personalRedactedPublicBlockedMayTrain() {
        val m = msgs("mail me at a@example.com")
        val p = Privacy.prepareMessages(
            m, BrainFailure.Route.POLLINATIONS)
        assertEquals(Privacy.Action.SEND_REDACTED, p.action)
        assertFalse("a@example.com" in p.messages[1].second)
        assertEquals(Privacy.Action.BLOCK,
            Privacy.prepareMessages(
                m, BrainFailure.Route.GEMINI).action)
    }

    @Test fun toolSpansRedactedNotBlocked() {
        val m = msgs("summarise this page") +
            ("tool" to "Tool result: contact a@example.com")
        val p = Privacy.prepareMessages(
            m, BrainFailure.Route.POLLINATIONS)
        assertEquals(Privacy.Action.SEND_REDACTED, p.action)
        assertFalse("a@example.com" in p.messages[2].second)
        assertEquals(Privacy.Action.BLOCK,
            Privacy.prepareMessages(
                m, BrainFailure.Route.GEMINI).action)
    }

    @Test fun allowedTiersAndConsentIdentity() {
        assertEquals(setOf(Privacy.Tier.T0, Privacy.Tier.T1),
            Privacy.allowedTiers(Privacy.Cls.SECRET))
        assertFalse(Privacy.Tier.T4 in
            Privacy.allowedTiers(Privacy.Cls.PERSONAL))
        val payload = Privacy.consentPayload(seed)
        assertFalse("abandon" in payload)
        assertEquals(Privacy.redact(seed), payload)
        assertTrue("may train" in
            Privacy.labelOf(BrainFailure.Route.GEMINI))
        assertTrue("zero-retention — you confirmed" in
            Privacy.labelOf(BrainFailure.Route.GROQ, true))
    }
}
