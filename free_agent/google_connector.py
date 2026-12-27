"""Gmail + Calendar BYO-OAuth connector fold (v1.0.51).

The v0.13 host mailtools + on-device GmailLane/CalendarLane
fold into the v1.0.49 connector machinery: one declared
manifest, install != enable != write-enable, read standing
per connector, send/delete per-action approval showing the
exact recipient/content, metadata-only audit, credentials
in the vault namespace connector:google:* via the secure
credential box, leakage-checked.

BYO-OAuth: the user brings their OWN Google Cloud OAuth
client (Desktop app JSON) — Lille ships no client secret
and no shared quota. Live consent is the user's physical
step on their own device/browser; until it happens every
tool answers NOT_CONNECTED naming that one step. Nothing
here fakes a connection: handlers are the real mailtools
handlers (injectable only for tests).
"""
from . import mailtools
from .connectors import ConnectorError, ConnectorRuntime

MANIFEST = {
    "id": "google",
    "name": "Gmail + Calendar (your Google account)",
    "version": "1.0.0",
    "publisher": "Lille first-party",
    "source": "https://codeberg.org/Townsvilledh/free-agent",
    "description": "Read your Gmail and Calendar; send mail "
                   "or create/delete events only with your "
                   "per-action approval.",
    "auth": {
        "type": "oauth2",
        "vault_key": "connector:google:oauth_token",
        "credentials": ["client_secrets"],
        "setup": "Bring your own Google OAuth client: in "
                 "Google Cloud Console create a project, "
                 "enable Gmail + Calendar APIs, create a "
                 "'Desktop app' OAuth client, paste its JSON "
                 "into the secure box here, then approve the "
                 "Google consent (read-only scopes first). "
                 "The token lives only in Lille's vault.",
    },
    "permissions": {
        "android": ["READ_CALENDAR", "WRITE_CALENDAR"],
        "network_hosts": ["gmail.googleapis.com",
                          "www.googleapis.com",
                          "oauth2.googleapis.com"],
    },
    "privacy_class": "private:google",
    "data_leaves_device": "Requests go to Google under your "
                          "own OAuth client. Mail/event text "
                          "reaches a brain only as redacted "
                          "snippets; codes are stripped.",
    "costs": "Free within Google's API quotas on your own "
             "project.",
    "rate_limits": {"send_per_minute": 5, "send_per_day": 50},
    "offline_behaviour": "queue_sends_1h",
    "limits": "Read scopes first (gmail.readonly, "
              "calendar.readonly). Sending needs the "
              "gmail.send scope + write-enable + your "
              "approval every time. Deleting mail needs the "
              "gmail.modify scope, requested only if you "
              "turn deletes on. No connection exists until "
              "you complete Google's consent yourself.",
    "revocation_step": "Remove Lille under your Google "
                       "account's third-party access page; "
                       "the token here is already wiped.",
    "tools": [
        {"name": "gmail_search", "risk": "read",
         "description": "Search your Gmail (redacted heads)"},
        {"name": "gmail_read", "risk": "read",
         "description": "Read one message (redacted snippet)"},
        {"name": "gmail_send", "risk": "send",
         "description": "Send an email as you"},
        {"name": "gmail_delete", "risk": "delete",
         "description": "Move a message to trash"},
        {"name": "calendar_list", "risk": "read",
         "description": "List upcoming calendar events"},
        {"name": "calendar_get", "risk": "read",
         "description": "Read one calendar event"},
        {"name": "calendar_create", "risk": "write_private",
         "description": "Create a calendar event"},
        {"name": "calendar_delete", "risk": "delete",
         "description": "Delete a calendar event"},
    ],
}

SETUP_STEP = (
    "GOOGLE_NOT_CONNECTED: Gmail/Calendar is not connected. "
    "Your one physical step: Settings → Connectors → Gmail "
    "+ Calendar → paste your own Google OAuth client JSON "
    "into the secure box, then approve Google's consent "
    "(read-only scopes). Nothing was read or sent; no "
    "browser substitute was used.")

def make_runtime(vault, audit=None, clock=None):
    return ConnectorRuntime(MANIFEST, vault, audit=audit,
                            clock=clock)

class GoogleConnector:
    """Gated wrapper: every call passes the connector gate
    first; send/delete additionally need the exact
    recipient/content approved (approved=True is only set
    by the approval UI showing that exact shape)."""

    def __init__(self, runtime, handlers=None):
        self.runtime = runtime
        self.handlers = handlers or {
            "gmail_search": mailtools.gmail_search,
            "gmail_read": mailtools.gmail_read,
            "gmail_send": mailtools.gmail_send,
            "gmail_delete": mailtools.gmail_delete,
            "calendar_list": mailtools.calendar_list,
            "calendar_get": mailtools.calendar_get,
            "calendar_create": mailtools.calendar_create,
            "calendar_delete": mailtools.calendar_delete,
        }

    def __repr__(self):
        return f"GoogleConnector(state={self.runtime.state})"

    def store_client_secrets(self, json_text):
        """BYO client JSON via the secure box -> vault
        namespace. Receipt only; value never returned."""
        if not json_text or '"client_id"' not in json_text:
            raise ConnectorError(
                "BAD_CLIENT_SECRETS",
                "that does not look like a Google OAuth "
                "client JSON (no client_id) — nothing saved")
        return self.runtime.store_credential(
            "client_secrets", json_text)

    def connection_state(self):
        """Metadata only: (connected, reason, scopes)."""
        return mailtools.connection_state()

    def live_probe(self, state_fn=None):
        """Honest live depth: NOT_CONNECTED (probe not
        called) until enabled with credentials; then
        the connection record decides CONNECTED vs
        DEGRADED vs NOT_CONNECTED. Scope surface rides
        along; no credential value ever appears."""
        fn = state_fn or self.connection_state
        def probe():
            connected, reason, scopes = fn()
            if connected:
                return {"status": "ok",
                        "detail": "scopes: " + ",".join(
                            sorted(scopes or ()))}
            if "consent" in str(reason).lower() or \
                    "not connected" in str(reason).lower():
                return {"status": "auth_error",
                        "detail": "consent incomplete"}
            return {"status": "degraded",
                    "detail": str(reason)[:120]}
        result = self.runtime.live_probe(probe)
        result["scopes"] = scope_surface()
        return result

    def _call(self, tool, args, ctx=None, approved=False,
              recipient="", content=""):
        allowed, reason = self.runtime.gate(
            tool, approved=approved, recipient=recipient,
            content=content)
        if not allowed:
            return reason
        return self.handlers[tool](None, args, ctx)

    def gmail_search(self, query="", max_results=10, ctx=None):
        return self._call("gmail_search",
                          {"query": query,
                           "max_results": max_results}, ctx)

    def gmail_read(self, message_id, ctx=None):
        return self._call("gmail_read",
                          {"message_id": message_id}, ctx)

    def gmail_send(self, to, subject, body, ctx=None,
                   approved=False):
        return self._call(
            "gmail_send",
            {"to": to, "subject": subject, "body": body}, ctx,
            approved=approved, recipient=to,
            content=f"{subject}\n{body}")

    def gmail_delete(self, message_id, ctx=None, approved=False):
        return self._call("gmail_delete",
                          {"message_id": message_id}, ctx,
                          approved=approved,
                          recipient=message_id,
                          content="move to trash")

    def calendar_list(self, days=7, ctx=None):
        return self._call("calendar_list", {"days": days}, ctx)

    def calendar_get(self, event_id, ctx=None):
        return self._call("calendar_get",
                          {"event_id": event_id}, ctx)

    def calendar_create(self, summary, start, end, ctx=None,
                        approved=False, **kw):
        return self._call(
            "calendar_create",
            {"summary": summary, "start": start, "end": end,
             **kw}, ctx, approved=approved, recipient=summary,
            content=f"{start}..{end}")

    def calendar_delete(self, event_id, ctx=None,
                        approved=False):
        return self._call("calendar_delete",
                          {"event_id": event_id}, ctx,
                          approved=approved,
                          recipient=event_id,
                          content="delete event")


# --- Live depth (1.0.80): scope surface + probe.
# Tool -> OAuth scope it needs; read scopes first,
# write scopes only when the user turns that on.
TOOL_SCOPES = {
    "gmail_search": "gmail.readonly",
    "gmail_read": "gmail.readonly",
    "gmail_send": "gmail.send",
    "gmail_delete": "gmail.modify",
    "calendar_list": "calendar.readonly",
    "calendar_get": "calendar.readonly",
    "calendar_create": "calendar.events",
    "calendar_delete": "calendar.events",
}
READ_SCOPES = ("gmail.readonly", "calendar.readonly")


def scope_surface(granted_scopes=()):
    """Declared vs granted scopes, honestly: a tool
    whose scope was never granted is NOT_CONNECTED
    for that tool, never silently attempted."""
    granted = set(granted_scopes or ())
    return {
        "connector": "google",
        "read_scopes_first": list(READ_SCOPES),
        "tools": {tool: {
            "scope": scope,
            "granted": scope in granted,
            "verdict": "READY" if scope in granted
                       else "SCOPE_NOT_GRANTED",
        } for tool, scope in sorted(TOOL_SCOPES.items())},
        "hosts": list(MANIFEST["permissions"]
                      ["network_hosts"]),
        "credentials_via": "secure box / vault only; "
                           "never chat, never printed",
    }
