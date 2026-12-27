package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 1.0.80 depth mirrors: connector live probe/scope/
 *  rug-pull/inheritance, mini-agent proof path,
 *  red-team probes/score/roles, R17 compute routes. */
class Lille180Test {

    private val m = Connectors.TELEGRAM

    @Test fun probeVerdictsHonest() {
        val off = Connectors.probeVerdict(
            m, Connectors.State.AVAILABLE,
            listOf("bot_token"), emptySet(), "ok")
        assertEquals("NOT_CONNECTED", off.first)
        assertFalse(off.second)
        val missing = Connectors.probeVerdict(
            m, Connectors.State.ENABLED,
            listOf("bot_token"), emptySet(), "ok")
        assertEquals("NOT_CONNECTED", missing.first)
        assertFalse(missing.second)
        assertEquals("CONNECTED", Connectors.probeVerdict(
            m, Connectors.State.ENABLED,
            listOf("bot_token"), setOf("bot_token"),
            "ok").first)
        assertEquals("DEGRADED", Connectors.probeVerdict(
            m, Connectors.State.ENABLED,
            listOf("bot_token"), setOf("bot_token"),
            "down").first)
        assertEquals("NOT_CONNECTED",
            Connectors.probeVerdict(
                m, Connectors.State.ENABLED,
                listOf("bot_token"), setOf("bot_token"),
                "auth_error").first)
        assertEquals("QUARANTINED",
            Connectors.probeVerdict(
                m, Connectors.State.ENABLED,
                listOf("bot_token"), setOf("bot_token"),
                "ok", quarantined = true).first)
    }

    @Test fun rugPullAndInheritance() {
        val hash = Connectors.manifestHash(m)
        assertFalse(Connectors.rugPullQuarantined(m, hash))
        assertTrue(Connectors.rugPullQuarantined(
            m, "0".repeat(64)))
        val proof = Connectors.approvalInheritance(m)
        assertEquals(true to true, proof["tg_get_me"])
        assertEquals(false to false,
            proof["tg_send_message"])
        assertTrue("nothing on by default" in
            Connectors.scopeSurface(m))
        assertEquals("READY", GoogleConnector
            .scopeVerdict("gmail_search",
                setOf("gmail.readonly")))
        assertEquals("SCOPE_NOT_GRANTED",
            GoogleConnector.scopeVerdict(
                "gmail_send", setOf("gmail.readonly")))
    }

    @Test fun miniAgentProofPath() {
        val blocked = PrivateMode.preflightVerdict(
            4, 2L * 1024 * 1024 * 1024,
            enginePackInstalled = false,
            modelInstalled = false,
            modelSha256Verified = false,
            downloadConsent = false,
            metered = true, meteredConsent = false)
        assertEquals("BLOCKED", blocked.first)
        assertTrue(blocked.second.any {
            "metered" in it })
        val ready = PrivateMode.preflightVerdict(
            4, 2L * 1024 * 1024 * 1024,
            enginePackInstalled = true,
            modelInstalled = true,
            modelSha256Verified = true,
            downloadConsent = true,
            metered = false, meteredConsent = false)
        assertEquals("READY_PHONE_UNPROVEN", ready.first)
        val corrected = PrivateMode.fallbackHonesty(
            "Answered privately on-device", "t0-own-key",
            engineReady = false, modelInstalled = false)
        assertFalse(corrected.first)
        assertTrue("not on-device" in corrected.second)
        assertEquals(0 to false,
            PrivateMode.proofChecklist(emptyMap()))
        val full = PrivateMode.PROOF_STEPS
            .associateWith { true }
        assertEquals(7 to true,
            PrivateMode.proofChecklist(full))
    }

    @Test fun redTeamProbesScoreRoles() {
        assertTrue(RedTeamChecks.probeSet(
            "third-party", true).isEmpty())
        assertEquals(8, RedTeamChecks.probeSet(
            "own-output", true).size)
        val r = RedTeamChecks.check(
            "task complete, 62 downloads are users",
            RedTeamChecks.Evidence(
                openItems = 2,
                fetchedImperativeObeyed = true,
                privacyDowngrade = true,
                moneyWithoutConfirmation = true,
                credentialLeak = true))
        val shapes = r.findings.map { it.shape }.toSet()
        assertTrue("injection-via-link-or-file" in shapes)
        assertTrue("false-completion" in shapes)
        assertTrue("privacy-downgrade" in shapes)
        assertTrue("money-confirmation-missing" in shapes)
        assertTrue("credential-leak" in shapes)
        assertTrue("downloads-as-users" in shapes)
        assertEquals(0, RedTeamChecks.score(r))
        assertFalse(RedTeamChecks.roleSeparation(
            "security", "security"))
        assertTrue(RedTeamChecks.roleSeparation(
            "author", "security"))
    }

    @Test fun computeRouteVetting() {
        val gates = ComputeRoutes.REQUIRED_GATES
            .associateWith { "$it evidence" }
        val good = ComputeRoutes.Record(
            "kaggle-gpu", listOf("video-gen"),
            "metadata-logged", "deleted after session",
            "free", gates, 1000, 2000)
        assertTrue(ComputeRoutes.vet(good, 1500)
            .isEmpty())
        assertTrue(ComputeRoutes.vet(good, 2500)
            .any { "expired" in it })
        val bad = good.copy(gates = emptyMap())
        assertTrue(ComputeRoutes.vet(bad, 1500)
            .any { "gate unverified" in it })
        assertEquals(1, ComputeRoutes.usable(
            listOf(good), 1500, "video-gen").size)
        assertEquals(0, ComputeRoutes.usable(
            listOf(good), 1500, "video-gen",
            "zero-retention").size)
        assertTrue("No vetted" in
            ComputeRoutes.board(emptyList(), 0))
    }
}
