package org.freeagent.app

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/**
 * Connector foundation (v1.0.49) — manifest registry,
 * lifecycle, consent, gates, audit, queue, rate caps.
 * Mirror of free_agent/connectors.py; spec
 * lille-connectors-spec-2026-12-13.md.
 *
 * Laws: nothing on by default; install != enable !=
 * write-enable; only declared hosts/tools exist;
 * manifest growth needs re-consent; read is standing
 * per connector, send/delete/money are per-action
 * always and can never be standing-approved; audit is
 * metadata only; credentials live in the vault under
 * connector:<id>:<name> and never reach chat, model,
 * logs or audit; connector failure is named, never
 * silently replaced by browser scraping; the scout
 * proposes, never installs; no runtime remote code.
 */
object Connectors {

    enum class Risk { READ, WRITE_PRIVATE, SEND, DELETE, MONEY }

    data class Tool(
        val name: String, val risk: Risk,
        val description: String
    )

    data class Manifest(
        val id: String, val name: String,
        val version: String, val publisher: String,
        val source: String, val description: String,
        val authType: String, val authSetup: String,
        val androidPermissions: List<String>,
        val networkHosts: List<String>,
        val privacyClass: String,
        val dataLeavesDevice: String,
        val costs: String,
        val sendPerMinute: Int, val sendPerDay: Int,
        val offlineBehaviour: String,
        val limits: String,
        val revocationStep: String,
        val tools: List<Tool>
    ) {
        fun tool(name: String): Tool? =
            tools.firstOrNull { it.name == name }
    }

    enum class State {
        AVAILABLE, INSTALLED, ENABLED, WRITE_ENABLED,
        DISABLED
    }

    /** Hard exclusions: unofficial-client / ban-risk
     *  lanes never enter the catalogue (spec 5.3 B). */
    val HARD_EXCLUSIONS = setOf(
        "whatsapp-unofficial", "baileys",
        "whatsapp-web-js", "waha",
        "telegram-user-account", "mtproto-user"
    )

    private val ID_RE = Regex("^[a-z][a-z0-9_-]{1,40}$")
    private val HOST_RE = Regex(
        "^[a-z0-9]([a-z0-9-]*[a-z0-9])?" +
            "(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$"
    )

    /** Per-connector vault namespace, from ids only. */
    fun vaultKey(connectorId: String, name: String): String {
        require(ID_RE.matches(connectorId)) {
            "bad connector id"
        }
        val safe = name.replace(
            Regex("[^A-Za-z0-9_.-]+"), "-"
        ).trim('-', '.').ifEmpty { "credential" }
        return "connector:$connectorId:$safe".take(80)
    }

    fun validate(m: Manifest): List<String> {
        val reasons = mutableListOf<String>()
        if (!ID_RE.matches(m.id)) reasons.add("bad id")
        if (m.id in HARD_EXCLUSIONS) reasons.add(
            "hard-excluded lane (unofficial client / " +
                "ban risk) — never in the catalogue"
        )
        if (m.name.isBlank() || m.version.isBlank() ||
            m.publisher.isBlank() || m.source.isBlank() ||
            m.description.isBlank() ||
            m.dataLeavesDevice.isBlank() ||
            m.costs.isBlank() ||
            m.privacyClass.isBlank() ||
            m.offlineBehaviour.isBlank()
        ) reasons.add("manifest fields must all be declared")
        if (m.authType !in setOf(
                "bot_token", "oauth2", "api_key",
                "device_permission", "none"
            )
        ) reasons.add("unknown auth type ${m.authType}")
        for (host in m.networkHosts) {
            if (!HOST_RE.matches(host)) {
                reasons.add("bad network host: $host")
            }
        }
        if (m.tools.isEmpty()) {
            reasons.add("a connector with no tools " +
                "declares nothing")
        }
        val seen = mutableSetOf<String>()
        for (t in m.tools) {
            if (!seen.add(t.name)) {
                reasons.add("duplicate tool ${t.name}")
            }
            if (t.description.isBlank()) {
                reasons.add(
                    "tool ${t.name} needs a plain " +
                        "description for consent"
                )
            }
        }
        if (m.sendPerMinute <= 0 || m.sendPerDay <= 0) {
            reasons.add("rate caps must be declared")
        }
        return reasons
    }

    /** Pre-install consent: everything, before anything
     *  is enabled. */
    fun consentSummary(m: Manifest): String = listOf(
        "${m.name} ${m.version} by ${m.publisher}",
        m.description,
        "Tools: " + m.tools.joinToString(", ") {
            "${it.name} (${it.risk.name.lowercase()})"
        },
        "Network hosts it may contact: " +
            m.networkHosts.joinToString(", ")
                .ifEmpty { "none" },
        "Android permissions: " +
            m.androidPermissions.joinToString(", ")
                .ifEmpty { "none" },
        "Sign-in: ${m.authType}" +
            if (m.authSetup.isNotBlank()) {
                " — ${m.authSetup}"
            } else "",
        "Data leaving this device: ${m.dataLeavesDevice}",
        "Costs: ${m.costs}",
        "Rate caps: ${m.sendPerMinute}/min, " +
            "${m.sendPerDay}/day",
        "Offline: ${m.offlineBehaviour}",
        "Nothing is on until you enable it. Read " +
            "access never implies write; sending, " +
            "deleting and money always ask you first, " +
            "every time.",
        if (m.limits.isNotBlank()) {
            "Honest limits: ${m.limits}"
        } else ""
    ).filter { it.isNotBlank() }.joinToString("\n")

    /** Manifest growth requiring RECONSENT before an
     *  update activates: new tool, higher risk, new
     *  host/permission, changed data flow or auth. */
    fun manifestGrowth(
        old: Manifest, new: Manifest
    ): List<String> {
        val growth = mutableListOf<String>()
        for (t in new.tools) {
            val prev = old.tool(t.name)
            if (prev == null) {
                growth.add(
                    "new tool ${t.name} " +
                        "(${t.risk.name.lowercase()})"
                )
            } else if (t.risk.ordinal > prev.risk.ordinal) {
                growth.add(
                    "tool ${t.name} risk rose to " +
                        t.risk.name.lowercase()
                )
            }
        }
        for (host in new.networkHosts) {
            if (host !in old.networkHosts) {
                growth.add("new network host $host")
            }
        }
        for (perm in new.androidPermissions) {
            if (perm !in old.androidPermissions) {
                growth.add("new permission $perm")
            }
        }
        if (new.dataLeavesDevice != old.dataLeavesDevice) {
            growth.add(
                "data flow changed: " +
                    new.dataLeavesDevice
            )
        }
        if (new.authType != old.authType) {
            growth.add("auth type changed to ${new.authType}")
        }
        return growth
    }

    fun checkHost(m: Manifest, host: String): String? =
        if (host in m.networkHosts) null else
            "HOST_NOT_DECLARED: ${m.name} may only " +
                "contact " +
                m.networkHosts.joinToString(", ")
                    .ifEmpty { "no hosts" } +
                " — $host is not declared"

    /** Audit-safe recipient shape: domain or handle
     *  class, never the full private address. */
    fun recipientClass(recipient: String): String {
        val r = recipient.trim()
        return when {
            r.contains("@") &&
                r.substringAfterLast("@").contains(".") ->
                "email@" + r.substringAfterLast("@")
            r.startsWith("@") -> "handle"
            r.removePrefix("-").all { it.isDigit() } &&
                r.isNotEmpty() -> "chat_id"
            else -> "named"
        }
    }

    /** The approval gate. Returns (allowed, reason).
     *  Read = standing per connector once enabled.
     *  Send/delete/money = write-enabled + per-action
     *  approval with exact recipient/content, always. */
    fun gate(
        m: Manifest, state: State, toolName: String,
        approved: Boolean, recipient: String = "",
        standingWritePrivate: Set<String> = emptySet()
    ): Pair<Boolean, String> {
        val tool = m.tool(toolName) ?: return false to
            "TOOL_NOT_DECLARED: $toolName is not " +
            "declared in ${m.name}'s manifest — " +
            "undeclared tools do not exist"
        if (state == State.AVAILABLE ||
            state == State.INSTALLED ||
            state == State.DISABLED
        ) return false to
            "NOT_ENABLED: ${m.name} is not enabled — " +
            "enable it in Settings → Connectors first. " +
            "No browser substitute was used."
        if (tool.risk == Risk.READ) {
            return true to "standing read approval"
        }
        if (state != State.WRITE_ENABLED) {
            return false to
                "WRITE_NOT_ENABLED: write access is a " +
                "separate opt-in in Settings → " +
                "Connectors; read access never " +
                "implies write."
        }
        if (tool.risk == Risk.WRITE_PRIVATE &&
            toolName in standingWritePrivate
        ) return true to "user standing rule"
        if (!approved) return false to
            "APPROVAL_REQUIRED: show the user the " +
            "exact recipient ($recipient) and exact " +
            "content, and wait for their approval. " +
            "No approval = no action; timeout = " +
            "rejected."
        return true to "per-action approval"
    }

    /** send/delete/money can never be standing. */
    fun standingAllowed(m: Manifest, toolName: String):
        Boolean {
        val tool = m.tool(toolName) ?: return false
        return tool.risk == Risk.READ ||
            tool.risk == Risk.WRITE_PRIVATE
    }

    /** Connector-first routing (spec section 4). */
    fun routeDecision(
        service: String,
        states: Map<String, State>
    ): Pair<String, String> {
        val manifest = CATALOGUE.firstOrNull {
            it.id == service
        } ?: return "browser" to
            "no connector covers this — browser lanes " +
            "are the fallback, named as such"
        val state = states[service] ?: State.AVAILABLE
        return if (state == State.ENABLED ||
            state == State.WRITE_ENABLED
        ) {
            "connector" to "use the ${manifest.name} connector"
        } else {
            "setup" to
                "${manifest.name} connector exists but " +
                "is not enabled — the one setup step " +
                "is Settings → Connectors. Not " +
                "scraping the service in the browser " +
                "instead."
        }
    }

    /** Scout proposes with manifest shown; never
     *  installs, enables or credentials. */
    fun scoutProposal(m: Manifest): String? {
        if (validate(m).isNotEmpty()) return null
        return "Proposal only — nothing installed or " +
            "enabled.\n" + consentSummary(m)
    }

    /** True when value + fragments appear in NONE of
     *  the texts (chat/task/log/audit leakage proof). */
    fun leakageCheck(
        value: String, texts: List<String>
    ): Boolean {
        if (value.isEmpty()) return true
        val fragments = mutableSetOf(value)
        if (value.length >= 16) {
            fragments.add(value.take(8))
            fragments.add(value.takeLast(8))
            fragments.add(
                value.substring(
                    value.length / 2, value.length / 2 + 8
                )
            )
        }
        return texts.none { text ->
            fragments.any { it in text }
        }
    }

    /** Rate cap check over send timestamps (ms).
     *  Returns retry-after seconds, 0 = allowed. */
    /** 1.0.79 depth verdict, mirrors connectors.py
     *  health(): deterministic from state + declared
     *  credential presence (names only, never values).
     *  Off or missing credential = NOT_CONNECTED in
     *  plain words with the exact next step. Slice C:
     *  a FRESH probe verdict governs — auth-rejected
     *  is NOT_CONNECTED and degraded is DEGRADED,
     *  never READY; disabled names re-enable (not
     *  install); a future-dated probe is stale. */
    fun healthVerdict(
        m: Manifest, state: State,
        declaredCredentials: List<String>,
        presentCredentials: Set<String>,
        quarantined: Boolean = false,
        probeAgeS: Long? = null,
        probeVerdict: String? = null
    ): Pair<String, String> {
        val missing = declaredCredentials.filter {
            it !in presentCredentials }
        val freshProbe = probeVerdict != null &&
            probeAgeS != null && probeAgeS >= -300 &&
            probeAgeS <= 24 * 3600
        return when {
            state == State.AVAILABLE ->
                "NOT_CONNECTED" to
                ("install and enable it in Settings " +
                    "→ Connectors; nothing was sent " +
                    "and no browser substitute is used")
            state == State.DISABLED ->
                "NOT_CONNECTED" to
                ("re-enable it in Settings → " +
                    "Connectors (it is installed but " +
                    "disabled)" +
                    (if (missing.isNotEmpty())
                        "; its credential is also " +
                            "missing — add it through " +
                            "the secure box, never " +
                            "in chat: " +
                            missing.joinToString(", ")
                    else "") +
                    "; nothing was sent and no " +
                    "browser substitute is used")
            state == State.INSTALLED ->
                "INSTALLED_NOT_ENABLED" to
                ("enable it in Settings → " +
                    "Connectors; install alone " +
                    "connects nothing" +
                    (if (missing.isNotEmpty())
                        "; its credential is also " +
                            "missing — add it through " +
                            "the secure box, never " +
                            "in chat: " +
                            missing.joinToString(", ")
                    else ""))
            missing.isNotEmpty() ->
                "CREDENTIAL_MISSING" to
                ("add the missing credential in " +
                    "Settings → Connectors through " +
                    "the secure box — never in chat: " +
                    missing.joinToString(", "))
            quarantined ->
                "QUARANTINED_RECONSENT" to
                ("manifest changed since consent; " +
                    "re-consent in Settings → " +
                    "Connectors before any tool runs")
            freshProbe &&
                probeVerdict == "NOT_CONNECTED" ->
                "NOT_CONNECTED" to
                ("the provider rejected the " +
                    "credential on the last probe — " +
                    "reconnect through the secure " +
                    "box in Settings → Connectors " +
                    "(or re-probe if the provider " +
                    "has restored access); nothing " +
                    "was sent and no browser " +
                    "substitute is used")
            freshProbe && probeVerdict == "DEGRADED" ->
                "DEGRADED" to
                ("enabled, but the last live probe " +
                    "did not answer cleanly; retry / " +
                    "re-probe later — no success is " +
                    "claimed and no browser " +
                    "substitute is used")
            probeAgeS != null &&
                (probeAgeS > 24 * 3600 ||
                    probeAgeS < -300) ->
                "STALE_PROBE" to
                ("last probe is over 24h old (or " +
                    "future-dated); re-probe before " +
                    "quoting this connector as " +
                    "connected")
            state == State.ENABLED ->
                "READY_READ" to
                ("read tools may run; write is a " +
                    "separate opt-in")
            else ->
                "READY_WRITE_GATED" to
                ("write tools run only through " +
                    "their approval gates; send/" +
                    "delete/money ask every time")
        }
    }


    /** 1.0.80 live depth, mirrors connectors.py:
     *  probe verdict from state + probe status.
     *  Off/missing credential = NOT_CONNECTED and the
     *  probe must not be called; failed probe =
     *  DEGRADED, never CONNECTED. */
    fun probeVerdict(
        m: Manifest, state: State,
        declaredCredentials: List<String>,
        presentCredentials: Set<String>,
        probeStatus: String?, quarantined: Boolean = false,
        probeAgeS: Long? = null
    ): Pair<String, Boolean> {
        val (health, _) = healthVerdict(
            m, state, declaredCredentials,
            presentCredentials)
        if (health == "NOT_CONNECTED" ||
            health == "INSTALLED_NOT_ENABLED" ||
            health == "CREDENTIAL_MISSING")
            return "NOT_CONNECTED" to false
        if (quarantined) return "QUARANTINED" to false
        return when (probeStatus?.lowercase()) {
            "ok" -> if (probeAgeS != null &&
                (probeAgeS > 24 * 3600 ||
                    probeAgeS < -300))
                "STALE_PROBE" to true
            else "CONNECTED" to true
            "auth_error" -> "NOT_CONNECTED" to true
            else -> "DEGRADED" to true
        }
    }

    /** Canonical manifest hash (rug-pull re-check on
     *  use): tools+risk, hosts, permissions, auth. */
    fun manifestHash(m: Manifest): String {
        val canon = listOf(
            m.id, m.version,
            m.tools.map { "${it.name}:${it.risk}" }
                .sorted().joinToString(","),
            m.networkHosts.sorted().joinToString(","),
            m.androidPermissions.sorted()
                .joinToString(","),
            m.authType, m.dataLeavesDevice,
            m.privacyClass,
            "${m.sendPerMinute}/${m.sendPerDay}"
        ).joinToString("|")
        val digest = java.security.MessageDigest
            .getInstance("SHA-256")
            .digest(canon.toByteArray())
        return digest.joinToString("") {
            "%02x".format(it) }
    }

    fun rugPullQuarantined(
        m: Manifest, consentedHash: String?
    ): Boolean = consentedHash != null &&
        consentedHash != manifestHash(m)

    /** Scope surface: what was granted, names only. */
    fun scopeSurface(m: Manifest): String =
        "${m.id}: tools " + m.tools.joinToString(", ") {
            "${it.name} (${it.risk.name.lowercase()})"
        } + "; hosts " + (m.networkHosts
            .joinToString(", ").ifEmpty { "none" }) +
            "; permissions " + (m.androidPermissions
            .joinToString(", ").ifEmpty { "none" }) +
            "; auth ${m.authType}; nothing on by " +
            "default; credentials via secure box/" +
            "vault only, never chat, never printed"

    /** Approval inheritance proof per tool: enabling
     *  never inherits send/delete/money approval. */
    fun approvalInheritance(m: Manifest):
        Map<String, Pair<Boolean, Boolean>> =
        m.tools.associate { t ->
            t.name to when (t.risk) {
                Risk.READ -> true to true
                Risk.WRITE_PRIVATE -> true to false
                else -> false to false
            }
        }

    fun rateRetryAfter(
        m: Manifest, sendTimesMs: List<Long>,
        nowMs: Long
    ): Long {
        val day = sendTimesMs.filter {
            nowMs - it < 86_400_000L
        }.sorted()
        val minute = day.filter { nowMs - it < 60_000L }
        if (minute.size >= m.sendPerMinute) {
            return maxOf(
                1L, (60_000L - (nowMs - minute.first()))
                    / 1000L + 1L
            )
        }
        if (day.size >= m.sendPerDay) {
            return maxOf(
                1L, (86_400_000L - (nowMs - day.first()))
                    / 1000L + 1L
            )
        }
        return 0L
    }

    val TELEGRAM = Manifest(
        id = "telegram",
        name = "Telegram (your bot)",
        version = "1.0.0",
        publisher = "Lille first-party",
        source =
            "https://codeberg.org/Townsvilledh/free-agent",
        description = "Lille gets her own Telegram " +
            "bot: read messages sent to it, post " +
            "with your approval.",
        authType = "bot_token",
        authSetup = "Create a bot with @BotFather " +
            "in Telegram (about 2 minutes), then " +
            "paste its token into the secure box " +
            "here. The token goes to secure " +
            "storage; Lille never sees it in chat.",
        androidPermissions = emptyList(),
        networkHosts = listOf("api.telegram.org"),
        privacyClass = "private:telegram",
        dataLeavesDevice = "Messages you approve " +
            "sending go to Telegram. Incoming bot " +
            "messages are read on this phone; " +
            "redacted snippets may go to a trusted " +
            "brain.",
        costs = "Free. Telegram charges nothing " +
            "for bot API use.",
        sendPerMinute = 20, sendPerDay = 200,
        offlineBehaviour = "queue_sends_1h",
        limits = "A bot cannot read your personal " +
            "chats, cannot message people who have " +
            "not started the bot, and cannot join " +
            "groups uninvited. It is Lille's own " +
            "Telegram presence, not a window into " +
            "your account.",
        revocationStep = "In Telegram, open " +
            "@BotFather → /mybots → your bot → API " +
            "Token → Revoke, or delete the bot. " +
            "The token here is already wiped.",
        tools = listOf(
            Tool("tg_get_me", Risk.READ,
                "Check the bot's identity"),
            Tool("tg_list_updates", Risk.READ,
                "Read recent messages sent to your bot"),
            Tool("tg_send_message", Risk.SEND,
                "Send a message as your bot"),
            Tool("tg_send_photo", Risk.SEND,
                "Send a photo as your bot"),
            Tool("tg_send_document", Risk.SEND,
                "Send a document as your bot"),
            Tool("tg_edit_message", Risk.SEND,
                "Edit a message your bot sent"),
            Tool("tg_delete_message", Risk.DELETE,
                "Delete a message your bot sent"),
            Tool("tg_channel_post", Risk.SEND,
                "Post to a channel your bot admins")
        )
    )

    val GOOGLE = Manifest(
        id = "google",
        name = "Gmail + Calendar (your Google account)",
        version = "1.0.0",
        publisher = "Lille first-party",
        source =
            "https://codeberg.org/Townsvilledh/free-agent",
        description = "Read your Gmail and Calendar; " +
            "send mail or create/delete events only " +
            "with your per-action approval.",
        authType = "oauth2",
        authSetup = "Bring your own Google OAuth " +
            "client: create a Google Cloud project, " +
            "enable Gmail + Calendar APIs, create a " +
            "'Desktop app' OAuth client, paste its " +
            "JSON into the secure box here, then " +
            "approve Google's consent (read-only " +
            "scopes first).",
        androidPermissions = listOf(
            "READ_CALENDAR", "WRITE_CALENDAR"
        ),
        networkHosts = listOf(
            "gmail.googleapis.com",
            "www.googleapis.com",
            "oauth2.googleapis.com"
        ),
        privacyClass = "private:google",
        dataLeavesDevice = "Requests go to Google " +
            "under your own OAuth client. Mail/event " +
            "text reaches a brain only as redacted " +
            "snippets; codes are stripped.",
        costs = "Free within Google API quotas on " +
            "your own project.",
        sendPerMinute = 5, sendPerDay = 50,
        offlineBehaviour = "queue_sends_1h",
        limits = "Read scopes first. Sending needs " +
            "gmail.send + write-enable + your approval " +
            "every time. Deleting mail needs " +
            "gmail.modify, requested only if you turn " +
            "deletes on. No connection until you " +
            "complete Google's consent yourself.",
        revocationStep = "Remove Lille under your " +
            "Google account's third-party access page; " +
            "the token here is already wiped.",
        tools = listOf(
            Tool("gmail_search", Risk.READ,
                "Search your Gmail (redacted heads)"),
            Tool("gmail_read", Risk.READ,
                "Read one message (redacted snippet)"),
            Tool("gmail_send", Risk.SEND,
                "Send an email as you"),
            Tool("gmail_delete", Risk.DELETE,
                "Move a message to trash"),
            Tool("calendar_list", Risk.READ,
                "List upcoming calendar events"),
            Tool("calendar_get", Risk.READ,
                "Read one calendar event"),
            Tool("calendar_create", Risk.WRITE_PRIVATE,
                "Create a calendar event"),
            Tool("calendar_delete", Risk.DELETE,
                "Delete a calendar event")
        )
    )

    val WHATSAPP = Manifest(
        id = "whatsapp-assist",
        name = "WhatsApp assist (on this phone)",
        version = "1.0.0",
        publisher = "Lille first-party",
        source =
            "https://codeberg.org/Townsvilledh/free-agent",
        description = "Draft replies to WhatsApp " +
            "messages that notify on this phone; you " +
            "approve every send.",
        authType = "device_permission",
        authSetup = "Grant notification access: " +
            "Android Settings → Notifications → " +
            "Device & app notifications → Lille → " +
            "Allow. Lille reads only WhatsApp " +
            "notifications.",
        androidPermissions = listOf(
            "BIND_NOTIFICATION_LISTENER_SERVICE"
        ),
        networkHosts = emptyList(),
        privacyClass = "private:whatsapp",
        dataLeavesDevice = "Nothing leaves for " +
            "WhatsApp servers from Lille. An approved " +
            "draft is handed to WhatsApp's own " +
            "notification reply action.",
        costs = "Free.",
        sendPerMinute = 5, sendPerDay = 50,
        offlineBehaviour = "drafts_wait",
        limits = "Reply-only: only notifications " +
            "carrying a reply action. Cannot start " +
            "chats, read history, or see chats that " +
            "never notify. No unofficial client, no " +
            "automation of the WhatsApp app.",
        revocationStep = "Android Settings → " +
            "Notifications → Device & app " +
            "notifications → Lille → Don't allow.",
        tools = listOf(
            Tool("wa_list_notifications", Risk.READ,
                "See recent WhatsApp notifications"),
            Tool("wa_draft_reply", Risk.WRITE_PRIVATE,
                "Draft a reply (sends nothing)"),
            Tool("wa_send_reply", Risk.SEND,
                "Send the approved reply via the " +
                    "notification's reply action")
        )
    )

    /** Registry: first-party catalogue. Nothing here
     *  is installed or enabled by default. */
    val CATALOGUE = listOf(TELEGRAM, GOOGLE, WHATSAPP)

    const val BOTFATHER_STEP =
        "Your one step (about 2 minutes, in " +
            "Telegram): open @BotFather → /newbot → " +
            "pick a name and a username ending in " +
            "'bot' → copy the token it gives you → " +
            "in Lille, Settings → Connectors → " +
            "Telegram → paste it into the secure " +
            "box. Nothing else is yours; Lille " +
            "verifies with getMe and shows only the " +
            "bot's username."
}

/**
 * Connector state store: lifecycle state, consented
 * version, metadata-only audit, offline queue and
 * send timestamps. No credential value ever lands
 * here — vault only.
 */
class ConnectorStore(context: Context) {
    private val prefs = context.applicationContext
        .getSharedPreferences(
            "lille_connectors", Context.MODE_PRIVATE
        )

    fun state(id: String): Connectors.State =
        try {
            Connectors.State.valueOf(
                prefs.getString("state:$id", null)
                    ?: "AVAILABLE"
            )
        } catch (e: Exception) {
            Connectors.State.AVAILABLE
        }

    fun setState(id: String, state: Connectors.State) {
        prefs.edit().putString("state:$id", state.name)
            .apply()
    }

    fun consentedVersion(id: String): String? =
        prefs.getString("consented:$id", null)

    fun setConsentedVersion(id: String, version: String?) {
        val edit = prefs.edit()
        if (version == null) {
            edit.remove("consented:$id")
        } else {
            edit.putString("consented:$id", version)
        }
        edit.apply()
    }

    /** Metadata-only audit, capped at 200 entries. */
    fun audit(
        connector: String, tool: String, risk: String,
        decision: String, recipientClass: String = "",
        result: String = ""
    ) {
        val arr = try {
            JSONArray(prefs.getString("audit", "[]"))
        } catch (e: Exception) {
            JSONArray()
        }
        arr.put(
            JSONObject()
                .put("at", System.currentTimeMillis())
                .put("connector", connector)
                .put("tool", tool)
                .put("risk", risk)
                .put("decision", decision)
                .put("recipient_class", recipientClass)
                .put("result", result)
        )
        while (arr.length() > 200) arr.remove(0)
        prefs.edit().putString("audit", arr.toString())
            .apply()
    }

    fun auditText(): String =
        prefs.getString("audit", "[]") ?: "[]"

    // Offline queue: approved sends, 1h expiry,
    // deduped by key, visible state. Money never.
    fun enqueue(
        connector: String, tool: String,
        recipient: String, content: String,
        risk: String = "send"
    ): JSONObject {
        require(risk != "money") {
            "money actions are never queued"
        }
        val key = "$connector:$tool:$recipient:" +
            content.hashCode()
        val arr = queueArray()
        for (i in 0 until arr.length()) {
            val item = arr.getJSONObject(i)
            if (item.optString("key") == key &&
                item.optString("state") == "queued"
            ) return item
        }
        val now = System.currentTimeMillis()
        val item = JSONObject()
            .put("key", key)
            .put("connector", connector)
            .put("tool", tool)
            .put("recipient", recipient)
            .put("content", content)
            .put("risk", risk)
            .put("state", "queued")
            .put("queued_at", now)
            .put("expires_at", now + 3_600_000L)
        arr.put(item)
        saveQueue(arr)
        return item
    }

    fun dueQueue(): List<JSONObject> {
        val now = System.currentTimeMillis()
        val arr = queueArray()
        val out = mutableListOf<JSONObject>()
        var changed = false
        for (i in 0 until arr.length()) {
            val item = arr.getJSONObject(i)
            if (item.optString("state") != "queued") {
                continue
            }
            if (now > item.optLong("expires_at")) {
                item.put("state", "expired")
                changed = true
            } else {
                out.add(item)
            }
        }
        if (changed) saveQueue(arr)
        return out
    }

    fun settleQueue(key: String, ok: Boolean) {
        val arr = queueArray()
        for (i in 0 until arr.length()) {
            val item = arr.getJSONObject(i)
            if (item.optString("key") == key) {
                item.put(
                    "state", if (ok) "sent" else "failed"
                )
            }
        }
        saveQueue(arr)
    }

    /** Disable/remove cancels queued actions. */
    fun cancelQueue(connector: String): Int {
        val arr = queueArray()
        var n = 0
        for (i in 0 until arr.length()) {
            val item = arr.getJSONObject(i)
            if (item.optString("connector") == connector &&
                item.optString("state") == "queued"
            ) {
                item.put("state", "cancelled")
                n++
            }
        }
        saveQueue(arr)
        return n
    }

    private fun queueArray(): JSONArray = try {
        JSONArray(prefs.getString("queue", "[]"))
    } catch (e: Exception) {
        JSONArray()
    }

    private fun saveQueue(arr: JSONArray) {
        prefs.edit().putString("queue", arr.toString())
            .apply()
    }

    fun sendTimes(id: String): List<Long> {
        val raw = prefs.getString("sends:$id", "") ?: ""
        return raw.split(",").mapNotNull {
            it.trim().toLongOrNull()
        }
    }

    fun recordSend(id: String, nowMs: Long) {
        val kept = sendTimes(id).filter {
            nowMs - it < 86_400_000L
        } + nowMs
        prefs.edit().putString(
            "sends:$id", kept.joinToString(",")
        ).apply()
    }

    /** Remove: state, consent, queue and send ledger
     *  wiped here; the caller wipes the vault
     *  namespace and names the provider step. */
    fun removeLocal(id: String) {
        cancelQueue(id)
        prefs.edit()
            .remove("state:$id")
            .remove("consented:$id")
            .remove("sends:$id")
            .apply()
    }
}
