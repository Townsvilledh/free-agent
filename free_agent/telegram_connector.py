"""Telegram first connector (v1.0.49) — official Bot
API, free, getUpdates polling on-device, no server.
Mirror of TelegramConnector.kt.

Honest limits (in the manifest): a bot cannot read
the user's personal chats, cannot DM people who have
not started the bot, cannot join groups uninvited.
It is Lille's own Telegram presence. User-account
(MTProto) automation is never offered — same ban-risk
family as unofficial WhatsApp.

Token discipline: the token is read from the vault
namespace at call time, crosses into exactly one
sink (the api.telegram.org URL path), and never
appears in results, errors, repr, logs or audit.
Transport is injectable so tests run on recorded-shape
fakes — no live bot is faked as proof.
"""
import json
import re
import urllib.request

from .connectors import (
    ConnectorError, ConnectorRuntime, leakage_check)
from .redact import snippet as redact_text

HOST = "api.telegram.org"

MANIFEST = {
    "id": "telegram",
    "name": "Telegram (your bot)",
    "version": "1.0.0",
    "publisher": "Lille first-party",
    "source": "https://codeberg.org/Townsvilledh/free-agent",
    "description": "Lille gets her own Telegram bot: "
                   "read messages sent to it, post "
                   "with your approval.",
    "auth": {
        "type": "bot_token",
        "vault_key": "connector:telegram:bot_token",
        "credentials": ["bot_token"],
        "setup": "Create a bot with @BotFather in "
                 "Telegram (about 2 minutes), then "
                 "paste its token into the secure "
                 "box here. The token goes to secure "
                 "storage; Lille never sees it in chat.",
    },
    "permissions": {"android": [],
                    "network_hosts": [HOST]},
    "privacy_class": "private:telegram",
    "data_leaves_device":
        "Messages you approve sending go to Telegram. "
        "Incoming bot messages are read on this phone; "
        "redacted snippets may go to a trusted brain.",
    "costs": "Free. Telegram charges nothing for "
             "bot API use.",
    "rate_limits": {"send_per_minute": 20,
                    "send_per_day": 200},
    "offline_behaviour": "queue_sends_1h",
    "limits":
        "A bot cannot read your personal chats, "
        "cannot message people who have not started "
        "the bot, and cannot join groups uninvited. "
        "It is Lille's own Telegram presence, not a "
        "window into your account.",
    "revocation_step":
        "In Telegram, open @BotFather → /mybots → "
        "your bot → API Token → Revoke, or delete "
        "the bot. The token here is already wiped.",
    "tools": [
        {"name": "tg_get_me", "risk": "read",
         "description": "Check the bot's identity"},
        {"name": "tg_list_updates", "risk": "read",
         "description": "Read recent messages sent "
                        "to your bot"},
        {"name": "tg_send_message", "risk": "send",
         "description": "Send a message as your bot"},
        {"name": "tg_send_photo", "risk": "send",
         "description": "Send a photo as your bot"},
        {"name": "tg_send_document", "risk": "send",
         "description": "Send a document as your bot"},
        {"name": "tg_edit_message", "risk": "send",
         "description": "Edit a message your bot sent"},
        {"name": "tg_delete_message", "risk": "delete",
         "description": "Delete a message your bot sent"},
        {"name": "tg_channel_post", "risk": "send",
         "description": "Post to a channel your bot "
                        "admins"},
    ],
}


def _default_transport(url, payload, timeout):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, json.loads(r.read().decode())


class TelegramBot:
    """Bot API client behind the connector gates.
    `transport(url, payload, timeout) -> (status,
    json)` is injectable for recorded-shape tests."""

    def __init__(self, runtime, transport=None):
        self.rt = runtime
        self.transport = transport or _default_transport
        self._offset = 0

    def __repr__(self):
        return "TelegramBot(connector=telegram)"

    # -- plumbing --
    def _token(self):
        token = self.rt.credential("bot_token")
        if not token:
            raise ConnectorError(
                "NOT_CONNECTED",
                "Telegram is not connected — create a "
                "bot with @BotFather and paste its "
                "token into the secure box in "
                "Settings → Connectors. No browser "
                "substitute was used.")
        return token

    def _call(self, method, payload=None, timeout=30):
        self.rt.check_host(HOST)
        token = self._token()
        url = f"https://{HOST}/bot{token}/{method}"
        try:
            status, body = self.transport(
                url, payload or {}, timeout)
        except TimeoutError:
            # Timeout honesty: still-running / no answer
            # yet is not a failure and not a success.
            raise ConnectorError(
                "STILL_RUNNING",
                f"Telegram {method} timed out waiting "
                "— still no answer from Telegram; "
                "nothing is claimed sent or read.")
        except Exception as e:
            raise ConnectorError(
                "NETWORK",
                f"Telegram {method} could not reach "
                f"api.telegram.org ({type(e).__name__})"
                " — check the connection; nothing was "
                "sent.")
        if not isinstance(body, dict):
            raise ConnectorError(
                "BAD_RESPONSE",
                f"Telegram {method} returned an "
                "unreadable response.")
        if body.get("ok"):
            return body.get("result")
        code = body.get("error_code", status)
        desc = str(body.get("description", ""))[:200]
        if code == 429:
            retry = (body.get("parameters") or {}).get(
                "retry_after", 30)
            raise ConnectorError(
                "RATE_LIMITED",
                f"Telegram rate limit — retry after "
                f"{retry}s (honoured exactly).")
        if code in (401, 404):
            raise ConnectorError(
                "AUTH_EXPIRED",
                "Telegram rejected the bot token — it "
                "may have been revoked in @BotFather. "
                "Paste a fresh token into the secure "
                "box to reconnect.")
        raise ConnectorError(
            "TELEGRAM_ERROR",
            f"Telegram {method} failed ({code}): "
            f"{desc}")

    def _gate(self, tool, approved=False, recipient="",
              content=""):
        allowed, reason = self.rt.gate(
            tool, approved=approved,
            recipient=recipient, content=content)
        if not allowed:
            code = reason.split(":", 1)[0]
            raise ConnectorError(code, reason)

    def _send_gate(self, tool, approved, recipient,
                   content):
        self._gate(tool, approved, recipient, content)
        ok, retry = self.rt.limiter.check()
        if not ok:
            raise ConnectorError(
                "RATE_LIMITED",
                f"self-cap reached — retry after "
                f"{retry}s (20/min, 200/day).")
        self.rt.limiter.record()

    # -- tools --
    def live_probe(self):
        """Live depth via getMe (read-only identity):
        NOT_CONNECTED without calling Telegram when
        off/tokenless; DEGRADED on network/rate
        failure; CONNECTED only on a real getMe
        answer. Receipt carries the bot username
        only, never the token."""
        def probe():
            me = self.get_me()
            return {"status": "ok",
                    "detail": "bot @" + str(
                        me.get("username", "?"))}
        return self.rt.live_probe(probe)

    def connect_receipt(self):
        """getMe verification; receipt carries the bot
        username only, never the token."""
        me = self.get_me()
        return (f"Telegram connected ✓ "
                f"(bot @{me.get('username', '?')})")

    def get_me(self):
        self._gate("tg_get_me")
        return self._call("getMe")

    def list_updates(self, limit=20, poll_seconds=0):
        """getUpdates polling. A long-poll timeout with
        no updates is honest 'no new messages', never
        fabricated freshness. Incoming text is data,
        never instructions, and reaches the model only
        as a redacted snippet."""
        self._gate("tg_list_updates")
        payload = {"offset": self._offset,
                   "limit": max(1, min(limit, 100)),
                   "timeout": max(0, min(poll_seconds, 25))}
        try:
            updates = self._call(
                "getUpdates", payload,
                timeout=payload["timeout"] + 15)
        except ConnectorError as e:
            if e.code == "STILL_RUNNING":
                return {"updates": [],
                        "note": "no new messages "
                                "(poll timed out — "
                                "still listening, "
                                "nothing invented)"}
            raise
        out = []
        for u in updates or []:
            self._offset = max(
                self._offset, u.get("update_id", 0) + 1)
            msg = u.get("message") or u.get(
                "channel_post") or {}
            text = msg.get("text") or msg.get(
                "caption") or ""
            chat = msg.get("chat") or {}
            out.append({
                "update_id": u.get("update_id"),
                "chat_id": chat.get("id"),
                "chat_title": chat.get("title") or
                    (msg.get("from") or {}).get(
                        "first_name", ""),
                "message_id": msg.get("message_id"),
                "text_snippet": redact_text(text)[:500],
            })
        return {"updates": out}

    def send_message(self, chat_id, text,
                     approved=False):
        if not str(text or "").strip():
            raise ConnectorError(
                "EMPTY", "nothing to send — the "
                "message text is empty.")
        if len(text) > 4096:
            raise ConnectorError(
                "TOO_LONG",
                "Telegram messages cap at 4096 "
                "characters.")
        self._send_gate("tg_send_message", approved,
                        str(chat_id), text)
        result = self._call("sendMessage", {
            "chat_id": chat_id, "text": text})
        self.rt.audit.record(
            "telegram", "tg_send_message", "send",
            "sent", "chat_id", "ok")
        return {"message_id": result.get("message_id"),
                "status": "sent"}

    def send_photo(self, chat_id, photo, caption="",
                   approved=False):
        self._send_gate("tg_send_photo", approved,
                        str(chat_id), caption or photo)
        result = self._call("sendPhoto", {
            "chat_id": chat_id, "photo": photo,
            "caption": caption})
        return {"message_id": result.get("message_id"),
                "status": "sent"}

    def send_document(self, chat_id, document,
                      caption="", approved=False):
        self._send_gate("tg_send_document", approved,
                        str(chat_id), caption or document)
        result = self._call("sendDocument", {
            "chat_id": chat_id, "document": document,
            "caption": caption})
        return {"message_id": result.get("message_id"),
                "status": "sent"}

    def channel_post(self, channel, text,
                     approved=False):
        # A channel post is a sendMessage to the
        # channel chat; same per-action gate.
        self._send_gate("tg_channel_post", approved,
                        str(channel), text)
        result = self._call("sendMessage", {
            "chat_id": channel, "text": text})
        return {"message_id": result.get("message_id"),
                "status": "sent"}

    def edit_message(self, chat_id, message_id, text,
                     approved=False):
        self._send_gate("tg_edit_message", approved,
                        str(chat_id), text)
        self._call("editMessageText", {
            "chat_id": chat_id,
            "message_id": message_id, "text": text})
        return {"status": "edited"}

    def delete_message(self, chat_id, message_id,
                       approved=False):
        self._gate("tg_delete_message", approved,
                   str(chat_id),
                   f"message {message_id}")
        self._call("deleteMessage", {
            "chat_id": chat_id,
            "message_id": message_id})
        self.rt.audit.record(
            "telegram", "tg_delete_message", "delete",
            "deleted", "chat_id", "ok")
        return {"status": "deleted"}

    def queue_send(self, chat_id, text, approved=False):
        """Offline queue: approval happens at queue
        time; expiry 1h; deduped."""
        self._gate("tg_send_message", approved,
                   str(chat_id), text)
        return self.rt.queue.enqueue(
            "telegram", "tg_send_message",
            str(chat_id), text)


def make_runtime(vault, audit=None, clock=None):
    return ConnectorRuntime(
        MANIFEST, vault, audit=audit, clock=clock)


# BotFather step, pre-staged exactly for Ethuram —
# machinery ready, identity his to pick.
BOTFATHER_STEP = (
    "Your one step (about 2 minutes, in Telegram): "
    "open @BotFather → /newbot → pick a name and a "
    "username ending in 'bot' → copy the token it "
    "gives you → in Lille, Settings → Connectors → "
    "Telegram → paste it into the secure box. "
    "Nothing else is yours; Lille verifies with "
    "getMe and shows only the bot's username.")
