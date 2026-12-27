package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 1.0.79 depth mirrors: connector health verdict,
 *  engine-pack install plan, worktree pack. */
class Lille179Test {

    private val m = Connectors.TELEGRAM

    @Test fun healthVerdictsFromState() {
        assertEquals("NOT_CONNECTED",
            Connectors.healthVerdict(m,
                Connectors.State.AVAILABLE,
                listOf("bot_token"),
                emptySet()).first)
        assertEquals("INSTALLED_NOT_ENABLED",
            Connectors.healthVerdict(m,
                Connectors.State.INSTALLED,
                listOf("bot_token"),
                emptySet()).first)
        val missing = Connectors.healthVerdict(m,
            Connectors.State.ENABLED,
            listOf("bot_token"), emptySet())
        assertEquals("CREDENTIAL_MISSING", missing.first)
        assertTrue("never in chat" in missing.second)
        assertEquals("READY_READ",
            Connectors.healthVerdict(m,
                Connectors.State.ENABLED,
                listOf("bot_token"),
                setOf("bot_token")).first)
        assertEquals("READY_WRITE_GATED",
            Connectors.healthVerdict(m,
                Connectors.State.WRITE_ENABLED,
                listOf("bot_token"),
                setOf("bot_token")).first)
    }

    @Test fun engineInstallPlanExactSetOnly() {
        val good = EnginePack.FILES.map { it to 1000L }
        assertTrue(EnginePack.installPlan(
            good, EnginePack.PACKS[0]).first)
        assertFalse(EnginePack.installPlan(
            good + ("libevil.so" to 10L),
            EnginePack.PACKS[0]).first)
        assertFalse(EnginePack.installPlan(
            good + ("../libllama.so" to 10L),
            EnginePack.PACKS[0]).first)
        assertFalse(EnginePack.installPlan(
            good.dropLast(1),
            EnginePack.PACKS[0]).first)
    }

    @Test fun worktreePackSelected() {
        val chosen = BuiltinSkills.select(
            "two agents collide in git, worktree " +
                "per branch job")
        assertTrue(chosen.any {
            it.name == "worktree-discipline" })
    }
}
