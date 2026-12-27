package org.freeagent.app

import android.content.Context
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONArray
import org.json.JSONObject
import java.io.InterruptedIOException
import java.util.concurrent.TimeUnit

/**
 * Telegram first connector (v1.0.49) — official Bot
 * API, free, getUpdates polling on-device, no server.
 * Mirror of free_agent/telegram_connector.py.
 *
 * Token discipline: read from the vault namespace
 * connector:telegram:bot_token at call time, crosses
 * into exactly one sink (the api.telegram.org URL
 * path), never into results, errors, logs or audit.
 * Transport is injectable for recorded-shape tests;
 * no live bot is faked as proof. Bot creation/name
 * is the user's BotFather step (Connectors
 * .BOTFATHER_STEP) — machinery ready, identity his.
 */
class TelegramConnector(
    private val context: Context,
    private val transport: Transport? = null
) {
    /** (method, payload, timeoutSeconds) -> body.
     *  Implementations must never surface the token. */
    fun interface Transport {
        fun call(
            method: String, payload: JSONObject,
            timeoutSeconds: Int
        ): JSONObject
    }

    class ConnectorException(
        val code: String, message: String
    ) : RuntimeException(message)

    private val store = ConnectorStore(context)
    private val vault = DeviceVault(context)
    private val manifest = Connectors.TELEGRAM

    companion object {
        const val HOST = "api.telegram.org"
        val TOKEN_KEY =
            Connectors.vaultKey("telegram", "bot_token")

        /** Map a Bot API error body to the named
         *  honest failure. Pure; pinned by tests. */
        fun errorFor(body: JSONObject): ConnectorException {
            val code = body.optInt("error_code", 0)
            val desc = body.optString("description")
                .take(200)
            return when {
                code == 429 -> {
                    val retry = body
                        .optJSONObject("parameters")
                        ?.optInt("retry_after", 30) ?: 30
                    ConnectorException(
                        "RATE_LIMITED",
                        "Telegram rate limit — retry " +
                            "after ${retry}s (honoured " +
                            "exactly)."
                    )
                }
                code == 401 || code == 404 ->
                    ConnectorException(
                        "AUTH_EXPIRED",
                        "Telegram rejected the bot " +
                            "token — it may have been " +
                            "revoked in @BotFather. " +
                            "Paste a fresh token into " +
                            "the secure box to reconnect."
                    )
                else -> ConnectorException(
                    "TELEGRAM_ERROR",
                    "Telegram failed ($code): $desc"
                )
            }
        }

        /** Parse getUpdates into redacted snippets.
         *  Incoming text is data, never instructions.
         *  Returns (updates, nextOffset). Pure. */
        fun parseUpdates(
            result: JSONArray, offset: Long
        ): Pair<List<JSONObject>, Long> {
            val out = mutableListOf<JSONObject>()
            var next = offset
            for (i in 0 until result.length()) {
                val u = result.optJSONObject(i) ?: continue
                next = maxOf(
                    next, u.optLong("update_id") + 1
                )
                val msg = u.optJSONObject("message")
                    ?: u.optJSONObject("channel_post")
                    ?: JSONObject()
                val chat = msg.optJSONObject("chat")
                    ?: JSONObject()
                val text = msg.optString("text")
                    .ifEmpty { msg.optString("caption") }
                out.add(
                    JSONObject()
                        .put("update_id",
                            u.optLong("update_id"))
                        .put("chat_id", chat.optLong("id"))
                        .put("chat_title",
                            chat.optString("title").ifEmpty {
                                msg.optJSONObject("from")
                                    ?.optString("first_name")
                                    ?: ""
                            })
                        .put("message_id",
                            msg.optLong("message_id"))
                        .put("text_snippet",
                            MailRedact.snippet(text, 500))
                )
            }
            return out to next
        }
    }

    private var offset: Long = 0L

    private fun state() = store.state("telegram")

    private fun gate(
        tool: String, approved: Boolean = false,
        recipient: String = ""
    ) {
        val (allowed, reason) = Connectors.gate(
            manifest, state(), tool, approved, recipient
        )
        if (!allowed) {
            store.audit(
                "telegram", tool,
                manifest.tool(tool)?.risk?.name
                    ?.lowercase() ?: "-",
                "refused",
                Connectors.recipientClass(recipient),
                reason.substringBefore(":")
            )
            throw ConnectorException(
                reason.substringBefore(":"), reason
            )
        }
    }

    private fun sendGate(
        tool: String, approved: Boolean,
        recipient: String
    ) {
        gate(tool, approved, recipient)
        val now = System.currentTimeMillis()
        val retry = Connectors.rateRetryAfter(
            manifest, store.sendTimes("telegram"), now
        )
        if (retry > 0) {
            throw ConnectorException(
                "RATE_LIMITED",
                "self-cap reached — retry after " +
                    "${retry}s (20/min, 200/day)."
            )
        }
        store.recordSend("telegram", now)
    }

    private fun token(): String =
        vault.getSecret(TOKEN_KEY) ?: throw ConnectorException(
            "NOT_CONNECTED",
            "Telegram is not connected — create a " +
                "bot with @BotFather and paste its " +
                "token into the secure box in " +
                "Settings → Connectors. No browser " +
                "substitute was used."
        )

    fun hasToken(): Boolean = vault.hasSecret(TOKEN_KEY)

    /** 1.0.80 live probe verdict (getMe): off or
     *  tokenless = NOT_CONNECTED, probe not called;
     *  network/rate failure = DEGRADED; CONNECTED
     *  only on a real getMe answer. Token never
     *  appears in any verdict. */
    fun probeVerdict(probeStatus: String?):
        Pair<String, Boolean> = Connectors.probeVerdict(
            manifest, state(), listOf("bot_token"),
            if (hasToken()) setOf("bot_token")
            else emptySet(), probeStatus)

    /** Rotation replaces atomically in the vault;
     *  receipt only, never the value. */
    fun storeToken(value: String): String? {
        if (value.isBlank()) return null
        if (!vault.putSecret(TOKEN_KEY, value.trim())) {
            return null
        }
        return "Telegram credential saved — " +
            "stored securely."
    }

    /** Remove: vault namespace wiped + local state
     *  wiped; returns the named provider step. After
     *  removal tools return NOT_CONNECTED /
     *  NOT_ENABLED, never cached success. */
    fun remove(): String {
        vault.removeSecret(TOKEN_KEY)
        store.removeLocal("telegram")
        store.audit(
            "telegram", "-", "-", "removed", "", "ok"
        )
        return manifest.revocationStep
    }

    private fun call(
        method: String, payload: JSONObject,
        timeoutSeconds: Int = 30
    ): Any? {
        Connectors.checkHost(manifest, HOST)?.let {
            throw ConnectorException(
                "HOST_NOT_DECLARED", it
            )
        }
        val body = try {
            (transport ?: httpTransport()).call(
                method, payload, timeoutSeconds
            )
        } catch (e: ConnectorException) {
            throw e
        } catch (e: InterruptedIOException) {
            // Timeout honesty: still-running / no
            // answer yet is neither failure nor
            // success, and nothing is claimed.
            throw ConnectorException(
                "STILL_RUNNING",
                "Telegram $method timed out waiting " +
                    "— still no answer from Telegram; " +
                    "nothing is claimed sent or read."
            )
        } catch (e: Exception) {
            throw ConnectorException(
                "NETWORK",
                "Telegram $method could not reach " +
                    "api.telegram.org " +
                    "(${e.javaClass.simpleName}) — " +
                    "check the connection; nothing " +
                    "was sent."
            )
        }
        if (body.optBoolean("ok")) {
            return body.opt("result")
        }
        throw errorFor(body)
    }

    private fun httpTransport(): Transport =
        Transport { method, payload, timeoutSeconds ->
            val token = token()
            val client = OkHttpClient.Builder()
                .connectTimeout(15, TimeUnit.SECONDS)
                .readTimeout(
                    timeoutSeconds.toLong(),
                    TimeUnit.SECONDS
                )
                .build()
            val request = Request.Builder()
                .url("https://$HOST/bot$token/$method")
                .post(
                    payload.toString().toRequestBody(
                        "application/json".toMediaType()
                    )
                )
                .build()
            client.newCall(request).execute().use { resp ->
                val text = resp.body?.string() ?: "{}"
                try {
                    JSONObject(text)
                } catch (e: Exception) {
                    JSONObject()
                        .put("ok", false)
                        .put("error_code", resp.code)
                        .put("description",
                            "unreadable response")
                }
            }
        }

    // ---- tools ----

    fun getMe(): JSONObject {
        gate("tg_get_me")
        return call("getMe", JSONObject()) as? JSONObject
            ?: JSONObject()
    }

    /** Receipt carries the bot username only. */
    fun connectReceipt(): String {
        val me = getMe()
        return "Telegram connected ✓ (bot @" +
            me.optString("username", "?") + ")"
    }

    fun listUpdates(
        limit: Int = 20, pollSeconds: Int = 0
    ): JSONObject {
        gate("tg_list_updates")
        val payload = JSONObject()
            .put("offset", offset)
            .put("limit", limit.coerceIn(1, 100))
            .put("timeout", pollSeconds.coerceIn(0, 25))
        val result = try {
            call(
                "getUpdates", payload,
                payload.optInt("timeout") + 15
            )
        } catch (e: ConnectorException) {
            if (e.code == "STILL_RUNNING") {
                return JSONObject()
                    .put("updates", JSONArray())
                    .put("note",
                        "no new messages (poll timed " +
                            "out — still listening, " +
                            "nothing invented)")
            }
            throw e
        }
        val arr = result as? JSONArray ?: JSONArray()
        val (updates, next) = parseUpdates(arr, offset)
        offset = next
        val out = JSONArray()
        updates.forEach { out.put(it) }
        return JSONObject().put("updates", out)
    }

    fun sendMessage(
        chatId: String, text: String,
        approved: Boolean = false
    ): JSONObject {
        if (text.isBlank()) throw ConnectorException(
            "EMPTY", "nothing to send — the message " +
                "text is empty."
        )
        if (text.length > 4096) throw ConnectorException(
            "TOO_LONG",
            "Telegram messages cap at 4096 characters."
        )
        sendGate("tg_send_message", approved, chatId)
        val result = call(
            "sendMessage",
            JSONObject().put("chat_id", chatId)
                .put("text", text)
        ) as? JSONObject ?: JSONObject()
        store.audit(
            "telegram", "tg_send_message", "send",
            "sent", "chat_id", "ok"
        )
        return JSONObject()
            .put("message_id",
                result.optLong("message_id"))
            .put("status", "sent")
    }

    fun sendPhoto(
        chatId: String, photo: String,
        caption: String = "",
        approved: Boolean = false
    ): JSONObject {
        sendGate("tg_send_photo", approved, chatId)
        val result = call(
            "sendPhoto",
            JSONObject().put("chat_id", chatId)
                .put("photo", photo)
                .put("caption", caption)
        ) as? JSONObject ?: JSONObject()
        return JSONObject()
            .put("message_id",
                result.optLong("message_id"))
            .put("status", "sent")
    }

    fun sendDocument(
        chatId: String, document: String,
        caption: String = "",
        approved: Boolean = false
    ): JSONObject {
        sendGate("tg_send_document", approved, chatId)
        val result = call(
            "sendDocument",
            JSONObject().put("chat_id", chatId)
                .put("document", document)
                .put("caption", caption)
        ) as? JSONObject ?: JSONObject()
        return JSONObject()
            .put("message_id",
                result.optLong("message_id"))
            .put("status", "sent")
    }

    fun channelPost(
        channel: String, text: String,
        approved: Boolean = false
    ): JSONObject {
        sendGate("tg_channel_post", approved, channel)
        val result = call(
            "sendMessage",
            JSONObject().put("chat_id", channel)
                .put("text", text)
        ) as? JSONObject ?: JSONObject()
        return JSONObject()
            .put("message_id",
                result.optLong("message_id"))
            .put("status", "sent")
    }

    fun editMessage(
        chatId: String, messageId: Long, text: String,
        approved: Boolean = false
    ): JSONObject {
        sendGate("tg_edit_message", approved, chatId)
        call(
            "editMessageText",
            JSONObject().put("chat_id", chatId)
                .put("message_id", messageId)
                .put("text", text)
        )
        return JSONObject().put("status", "edited")
    }

    fun deleteMessage(
        chatId: String, messageId: Long,
        approved: Boolean = false
    ): JSONObject {
        gate("tg_delete_message", approved, chatId)
        call(
            "deleteMessage",
            JSONObject().put("chat_id", chatId)
                .put("message_id", messageId)
        )
        store.audit(
            "telegram", "tg_delete_message", "delete",
            "deleted", "chat_id", "ok"
        )
        return JSONObject().put("status", "deleted")
    }

    /** Offline queue: approval at queue time, 1h
     *  expiry, deduped. */
    fun queueSend(
        chatId: String, text: String,
        approved: Boolean = false
    ): JSONObject {
        gate("tg_send_message", approved, chatId)
        return store.enqueue(
            "telegram", "tg_send_message", chatId, text
        )
    }
}
