"""WhatsApp on-phone assist (v1.0.51) — notification access
+ RemoteInput reply, per-send approval.

The ONLY lawful on-phone shape: Android notification
access reads WhatsApp notifications the user already
receives, and a reply rides the notification's own
RemoteInput action (the same mechanism Android Auto /
Wear use). No unofficial client, no WhatsApp Web
automation, no accessibility-service tapping, no
ban-risk lane — those stay hard-excluded in connectors.py.

Honest limits (in the manifest): reply-only to
notifications that carry a reply action; cannot start a
chat, cannot read history, cannot see muted/archived
chats that never notify, group replies go to the group.
Every send needs the user's per-send approval showing the
exact draft. Phone-unproven until Ethuram's A12 verdict:
notification shapes vary by WhatsApp version.
"""
import re

from .connectors import ConnectorRuntime

WHATSAPP_PACKAGE = "com.whatsapp"
WHATSAPP_BUSINESS_PACKAGE = "com.whatsapp.w4b"
PACKAGES = (WHATSAPP_PACKAGE, WHATSAPP_BUSINESS_PACKAGE)

MANIFEST = {
    "id": "whatsapp-assist",
    "name": "WhatsApp assist (on this phone)",
    "version": "1.0.0",
    "publisher": "Lille first-party",
    "source": "https://codeberg.org/Townsvilledh/free-agent",
    "description": "Draft replies to WhatsApp messages "
                   "that notify on this phone; you approve "
                   "every send.",
    "auth": {
        "type": "device_permission",
        "setup": "Grant notification access: Android "
                 "Settings → Notifications → Device & app "
                 "notifications → Lille → Allow. Lille "
                 "reads only WhatsApp notifications.",
    },
    "permissions": {
        "android": ["BIND_NOTIFICATION_LISTENER_SERVICE"],
        "network_hosts": [],
    },
    "privacy_class": "private:whatsapp",
    "data_leaves_device": "Nothing leaves for WhatsApp "
                          "servers from Lille. A draft you "
                          "approve is handed to WhatsApp's "
                          "own notification reply action. "
                          "Message text reaches a brain "
                          "only redacted, to draft.",
    "costs": "Free.",
    "rate_limits": {"send_per_minute": 5, "send_per_day": 50},
    "offline_behaviour": "drafts_wait",
    "limits": "Reply-only: Lille can only reply to a "
              "WhatsApp notification that carries a reply "
              "action. She cannot start chats, read chat "
              "history, or see chats that never notify "
              "(muted/archived). No unofficial client, no "
              "automation of the WhatsApp app.",
    "revocation_step": "Android Settings → Notifications "
                       "→ Device & app notifications → "
                       "Lille → Don't allow.",
    "tools": [
        {"name": "wa_list_notifications", "risk": "read",
         "description": "See recent WhatsApp notifications"},
        {"name": "wa_draft_reply", "risk": "write_private",
         "description": "Draft a reply (sends nothing)"},
        {"name": "wa_send_reply", "risk": "send",
         "description": "Send the approved reply via the "
                        "notification's reply action"},
    ],
}

def make_runtime(vault, audit=None, clock=None):
    return ConnectorRuntime(MANIFEST, vault, audit=audit,
                            clock=clock)

def is_whatsapp_package(package):
    return package in PACKAGES

def parse_notification(package, title, text, has_reply_action,
                       notification_id=""):
    """Notification -> assist record, or None when it is
    not WhatsApp / carries nothing usable. Replyable is
    exactly 'has a RemoteInput reply action' — never
    assumed."""
    if not is_whatsapp_package(package):
        return None
    body = (text or "").strip()
    if not body and not (title or "").strip():
        return None
    return {
        "id": notification_id,
        "package": package,
        "sender": (title or "").strip(),
        "text": body,
        "replyable": bool(has_reply_action),
        "limits": "" if has_reply_action else
                  "no reply action on this notification — "
                  "draft only, you send it in WhatsApp",
    }

def draft_reply(record, draft_text):
    """A draft sends nothing. Returns the approval shape:
    exact recipient + exact content for the per-send card."""
    if record is None:
        return None
    draft = (draft_text or "").strip()
    if not draft:
        return None
    return {
        "notification_id": record["id"],
        "recipient": record["sender"],
        "content": draft,
        "replyable": record["replyable"],
        "state": "awaiting_approval",
    }

def send_reply(runtime, record, draft, approved=False,
               remote_input=None):
    """Per-send approval gate, then the notification's own
    RemoteInput action (injected on device; a fake in
    tests). No approval / not replyable = nothing sent,
    named honestly. remote_input(record, content) -> bool."""
    if record is None or draft is None:
        return "WHATSAPP_NO_DRAFT: nothing to send."
    allowed, reason = runtime.gate(
        "wa_send_reply", approved=approved,
        recipient=draft["recipient"], content=draft["content"])
    if not allowed:
        return reason
    if not record["replyable"]:
        return ("WHATSAPP_NOT_REPLYABLE: this notification "
                "has no reply action, so Lille cannot send "
                "into that chat. The draft is yours to send "
                "in WhatsApp. Nothing was sent.")
    if remote_input is None:
        return ("WHATSAPP_NOT_CONNECTED: notification "
                "access is not granted on this phone yet "
                "(Android Settings → Notifications → Device "
                "& app notifications → Lille). Nothing was "
                "sent.")
    ok = remote_input(record, draft["content"])
    if not ok:
        return ("WHATSAPP_SEND_FAILED: WhatsApp's reply "
                "action refused; nothing was sent. The "
                "draft stands for you to send manually.")
    return (f"WHATSAPP_REPLY_SENT to {draft['recipient']} "
            "via the notification reply action.")
