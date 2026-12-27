package org.freeagent.app

import android.content.Context

/**
 * Gmail + Calendar BYO-OAuth connector fold (v1.0.51).
 * Mirror of free_agent/google_connector.py: the existing
 * GmailLane/CalendarLane fold into the connector
 * machinery — declared manifest, read standing,
 * send/delete per-action approval with exact
 * recipient/content, BYO OAuth client JSON via the
 * secure box into connector:google:client_secrets.
 * Live consent is the user's physical step; until then
 * NOT_CONNECTED names it. Nothing fakes a connection.
 */
class GoogleConnector(context: Context) {
    private val appContext = context.applicationContext
    private val vault = DeviceVault(appContext)
    private val store = ConnectorStore(appContext)

    companion object {
        val CLIENT_SECRETS_KEY =
            Connectors.vaultKey("google", "client_secrets")
        const val SETUP_STEP =
            "GOOGLE_NOT_CONNECTED: Gmail/Calendar is not " +
                "connected. Your one physical step: " +
                "Settings → Connectors → Gmail + " +
                "Calendar → paste your own Google OAuth " +
                "client JSON into the secure box, then " +
                "approve Google's consent (read-only " +
                "scopes). Nothing was read or sent."

        // 1.0.80 scope surface, mirrors
        // google_connector.py TOOL_SCOPES.
        val TOOL_SCOPES = mapOf(
            "gmail_search" to "gmail.readonly",
            "gmail_read" to "gmail.readonly",
            "gmail_send" to "gmail.send",
            "gmail_delete" to "gmail.modify",
            "calendar_list" to "calendar.readonly",
            "calendar_get" to "calendar.readonly",
            "calendar_create" to "calendar.events",
            "calendar_delete" to "calendar.events")

        fun scopeVerdict(
            tool: String, granted: Set<String>
        ): String =
            if (TOOL_SCOPES[tool] in granted) "READY"
            else "SCOPE_NOT_GRANTED"
    }

    fun hasClientSecrets(): Boolean =
        vault.hasSecret(CLIENT_SECRETS_KEY)

    /** Receipt only; the value never returns. */
    fun storeClientSecrets(jsonText: String): String? {
        if (!jsonText.contains("\"client_id\"")) return null
        if (!vault.putSecret(
                CLIENT_SECRETS_KEY, jsonText.trim()
            )
        ) return null
        return "Gmail + Calendar credential saved — " +
            "stored securely. Next: approve Google's " +
            "consent (read-only scopes)."
    }

    fun remove(): String {
        vault.removeSecret(CLIENT_SECRETS_KEY)
        store.removeLocal("google")
        return Connectors.GOOGLE.revocationStep
    }

    /** Gate check before any Gmail/Calendar tool runs. */
    fun gate(
        tool: String, approved: Boolean,
        recipient: String = ""
    ): Pair<Boolean, String> = Connectors.gate(
        Connectors.GOOGLE, store.state("google"), tool,
        approved, recipient
    )

    fun isConnected(): Boolean =
        GmailConnection.isConnected(appContext)


    /** 1.0.80 live probe verdict: NOT_CONNECTED
     *  without probing when off/tokenless; DEGRADED
     *  on failure; CONNECTED only on a real answer. */
    fun probeVerdict(probeStatus: String?):
        Pair<String, Boolean> = Connectors.probeVerdict(
            Connectors.GOOGLE, store.state("google"),
            listOf("client_secrets"),
            if (hasClientSecrets())
                setOf("client_secrets") else emptySet(),
            probeStatus)
}
