package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.49 connector foundation + Telegram first
 * connector: manifest/consent, gates, host/tool
 * sandbox, vault namespace, leakage, revocation
 * shapes, recorded Bot API parsing. Dummy values
 * only; no live bot claimed.
 */
class Lille149Test {

    private val m = Connectors.TELEGRAM
    private val dummy = "123456:DUMMY-TOKEN-NOT-REAL-abcdef"

    @Test
    fun telegramManifestValidAndConsentComplete() {
        assertTrue(Connectors.validate(m).isEmpty())
        val summary = Connectors.consentSummary(m)
        for (needle in listOf(
            "api.telegram.org", "Free", "bot_token",
            "cannot read your personal chats",
            "Nothing is on until you enable"
        )) assertTrue(needle, needle in summary)
        assertEquals(
            "connector:telegram:bot_token",
            Connectors.vaultKey("telegram", "bot_token")
        )
        assertTrue(
            DeviceVault.validKeyName(
                "connector:telegram:bot_token"
            )
        )
    }

    @Test
    fun hardExclusionsNeverCatalogued() {
        assertTrue(
            Connectors.CATALOGUE.none {
                it.id in Connectors.HARD_EXCLUSIONS
            }
        )
        val bad = m.copy(id = "baileys")
        assertTrue(Connectors.validate(bad).isNotEmpty())
        assertEquals(null, Connectors.scoutProposal(bad))
        val proposal = Connectors.scoutProposal(m)
        assertTrue(proposal!!.contains("Proposal only"))
    }

    @Test
    fun manifestGrowthNeedsReconsent() {
        val grown = m.copy(
            version = "1.1.0",
            networkHosts = m.networkHosts +
                "evil.example.com",
            tools = m.tools + Connectors.Tool(
                "tg_new", Connectors.Risk.MONEY, "new"
            )
        )
        val growth = Connectors.manifestGrowth(m, grown)
        assertTrue(growth.any { "tg_new" in it })
        assertTrue(growth.any { "evil" in it })
        assertTrue(
            Connectors.manifestGrowth(m, m).isEmpty()
        )
    }

    @Test
    fun gatesNothingOnByDefault() {
        val (okRead, reason) = Connectors.gate(
            m, Connectors.State.AVAILABLE,
            "tg_list_updates", approved = false
        )
        assertFalse(okRead)
        assertTrue("NOT_ENABLED" in reason)
        assertTrue("No browser substitute" in reason)
        // Installed != enabled; enabled read standing;
        // read != write.
        assertFalse(
            Connectors.gate(
                m, Connectors.State.INSTALLED,
                "tg_list_updates", false
            ).first
        )
        assertTrue(
            Connectors.gate(
                m, Connectors.State.ENABLED,
                "tg_list_updates", false
            ).first
        )
        val (okSend, sendReason) = Connectors.gate(
            m, Connectors.State.ENABLED,
            "tg_send_message", approved = true,
            recipient = "42"
        )
        assertFalse(okSend)
        assertTrue("WRITE_NOT_ENABLED" in sendReason)
    }

    @Test
    fun sendDeletePerActionNeverStanding() {
        for (tool in listOf(
            "tg_send_message", "tg_delete_message",
            "tg_channel_post", "tg_edit_message"
        )) {
            val (ok, reason) = Connectors.gate(
                m, Connectors.State.WRITE_ENABLED,
                tool, approved = false, recipient = "42"
            )
            assertFalse(tool, ok)
            assertTrue("APPROVAL_REQUIRED" in reason)
            assertTrue("42" in reason)
            assertFalse(Connectors.standingAllowed(m, tool))
            assertTrue(
                Connectors.gate(
                    m, Connectors.State.WRITE_ENABLED,
                    tool, approved = true,
                    recipient = "42"
                ).first
            )
        }
    }

    @Test
    fun undeclaredToolAndHostBlocked() {
        val (ok, reason) = Connectors.gate(
            m, Connectors.State.WRITE_ENABLED,
            "tg_steal_chats", approved = true
        )
        assertFalse(ok)
        assertTrue("TOOL_NOT_DECLARED" in reason)
        assertTrue(
            Connectors.checkHost(m, "evil.example.com")!!
                .contains("HOST_NOT_DECLARED")
        )
        assertEquals(
            null, Connectors.checkHost(m, "api.telegram.org")
        )
    }

    @Test
    fun routeConnectorFirst() {
        val (kind, msg) = Connectors.routeDecision(
            "telegram", emptyMap()
        )
        assertEquals("setup", kind)
        assertTrue("Not scraping" in msg)
        assertEquals(
            "connector",
            Connectors.routeDecision(
                "telegram",
                mapOf(
                    "telegram" to
                        Connectors.State.ENABLED
                )
            ).first
        )
        assertEquals(
            "browser",
            Connectors.routeDecision(
                "spotify", emptyMap()
            ).first
        )
    }

    @Test
    fun rateCapsAndRecipientClass() {
        val now = 1_000_000L
        val sends = (0 until 20).map { now - it * 1000L }
        assertTrue(
            Connectors.rateRetryAfter(m, sends, now) > 0
        )
        assertEquals(
            0L, Connectors.rateRetryAfter(m, emptyList(), now)
        )
        assertEquals(
            "email@example.com",
            Connectors.recipientClass("ada@example.com")
        )
        assertEquals(
            "chat_id", Connectors.recipientClass("42")
        )
        assertEquals(
            "handle", Connectors.recipientClass("@chan")
        )
    }

    @Test
    fun leakageCheckCatchesFragments() {
        assertTrue(
            Connectors.leakageCheck(
                dummy, listOf("receipt", "audit ok")
            )
        )
        assertFalse(
            Connectors.leakageCheck(
                dummy, listOf("leaked $dummy")
            )
        )
        assertFalse(
            Connectors.leakageCheck(
                dummy, listOf("prefix 123456:D")
            )
        )
    }

    @Test
    fun botApiErrorShapesHonest() {
        val rate = TelegramConnector.errorFor(
            JSONObject()
                .put("error_code", 429)
                .put("parameters", JSONObject()
                    .put("retry_after", 17))
        )
        assertEquals("RATE_LIMITED", rate.code)
        assertTrue("17s" in rate.message!!)
        val auth = TelegramConnector.errorFor(
            JSONObject().put("error_code", 401)
        )
        assertEquals("AUTH_EXPIRED", auth.code)
        assertTrue(
            Connectors.leakageCheck(
                dummy, listOf(rate.message!!, auth.message!!)
            )
        )
    }

    @Test
    fun parseUpdatesRedactsAndAdvancesOffset() {
        val result = JSONArray().put(
            JSONObject()
                .put("update_id", 7)
                .put("message", JSONObject()
                    .put("message_id", 3)
                    .put("chat", JSONObject().put("id", 42))
                    .put("from", JSONObject()
                        .put("first_name", "Ada"))
                    .put("text",
                        "mail ada@example.com code 123456"))
        )
        val (updates, next) =
            TelegramConnector.parseUpdates(result, 0L)
        assertEquals(8L, next)
        assertEquals(1, updates.size)
        val snippet = updates[0].optString("text_snippet")
        assertFalse("ada@example.com" in snippet)
        assertEquals(42L, updates[0].optLong("chat_id"))
    }

    @Test
    fun toolFamilyWiredMutatingAndDispatch() {
        assertTrue(
            "tg_send_message" in TaskTools.ALL_TOOL_NAMES
        )
        assertTrue(TaskTools.isMutating("tg_send_message"))
        assertTrue(TaskTools.isMutating("tg_delete_message"))
        assertFalse(TaskTools.isMutating("tg_list_updates"))
        assertEquals(
            TaskTools.Executor.CONNECTOR,
            TaskTools.executorFor(
                false, "tg_send_message"
            )
        )
    }

    @Test
    fun botfatherStepPreStaged() {
        assertTrue(
            "BotFather" in Connectors.BOTFATHER_STEP
        )
        assertTrue(
            "secure box" in Connectors.BOTFATHER_STEP
        )
    }
}
