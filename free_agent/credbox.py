"""Secure credential-entry box — pure rules (v1.0.43).

Ethuram's order: "Even box for filling in credentials
just like yours." When Lille needs a login, password,
API key or one-time code, a secure card appears in the
chat; the value goes straight into the encrypted vault;
it never passes through the chat transcript, never
reaches the model, never appears in logs or task
records. This module is the host-side statement of the
rules the Android card (CredentialBox.kt) implements;
both are pinned by tests with dummy values proving the
value lands nowhere but the vault.

Rules:
- A request names the service/site and a field kind:
  username_password, api_key, or one_time_code.
- username_password / api_key values are stored in the
  vault under a derived key name; the chat/task record
  carries only the receipt line. The username half of a
  login is account metadata (recorded beside the vault
  key name, like the existing accounts record) — the
  password half is the secret.
- one_time_code values are NEVER stored: they serve the
  one waiting step and are then gone. The receipt says
  so.
- Cancel leaves a plain "not saved" line; the asking
  task parks or continues honestly — never a retry loop
  nagging for the secret, and never a fallback asking
  for it in chat text. Any flow asking for a secret in
  chat text is a defect: `asks_secret_in_chat` is the
  detector the guards use.
- Receipts and records are built from the request alone,
  never from the value, so a value cannot leak through
  them by construction.
"""
import re

KINDS = ("username_password", "api_key", "one_time_code")

_KEY_SAFE = re.compile(r"[^A-Za-z0-9_.-]+")


def valid_request(service, kind):
    """(ok, reason) for a credential-box request."""
    if kind not in KINDS:
        return False, f"unknown credential kind: {kind!r}"
    if not (service or "").strip():
        return False, "the card must name the service/site"
    if len(service.strip()) > 80:
        return False, "service name too long for the card"
    return True, ""


def vault_key_for(service, kind):
    """The vault key name a stored credential lands under.
    Derived from the service name only — never from the
    value."""
    base = _KEY_SAFE.sub("-", (service or "").strip().lower())
    base = base.strip("-.") or "service"
    suffix = {"username_password": "password",
              "api_key": "api-key"}.get(kind, "code")
    return f"credbox.{base}.{suffix}"[:64]


def stores_value(kind):
    """One-time codes are used for the waiting step and
    never stored."""
    return kind in ("username_password", "api_key")


def receipt_line(service, kind, saved=True):
    """The only line chat/task records ever carry."""
    name = (service or "").strip()
    if not saved:
        return f"Not saved for {name} — nothing was stored."
    if kind == "one_time_code":
        return (f"Code for {name} received — used for this "
                "step only, not stored.")
    return f"Saved for {name} — stored securely."


def card_explainer(kind):
    """The one plain line on the card."""
    if kind == "one_time_code":
        return ("This goes straight to the waiting step on "
                "this device. It is not stored, and Lille "
                "never sees it in chat.")
    return ("This goes to secure storage on this device. "
            "Lille never sees it in chat.")


# A request for a secret IN CHAT TEXT is the defect this
# box replaces. The detector is deliberately about the
# ask shape (a secret noun + a send/type/paste verb
# aimed at the chat), not about mentioning passwords.
_SECRET_NOUN = re.compile(
    r"\b(password|passcode|api[\s_-]?key|secret key|"
    r"one[\s-]?time code|otp|verification code|"
    r"private key|seed phrase)\b", re.I)
_CHAT_ASK = re.compile(
    r"\b(type|paste|send|enter|give|share|tell|write|"
    r"reply with|respond with)\b[^.!?\n]{0,60}$", re.I)


def asks_secret_in_chat(text):
    """True when a message asks the user to put a secret
    into the chat itself. Naming the secure box, or
    saying she never sees it, is not an ask."""
    t = text or ""
    low = t.lower()
    if "secure" in low and ("box" in low or "card" in low
                            or "storage" in low):
        return False
    for m in _SECRET_NOUN.finditer(t):
        before = t[max(0, m.start() - 80):m.start()]
        if _CHAT_ASK.search(before):
            return True
        after = t[m.end():m.end() + 60]
        if re.match(r"\s*(here|in (the )?chat|below)\b",
                    after, re.I):
            return True
    return False


def scrub_check(value, *texts):
    """True when the value appears in NONE of the texts —
    the test-time proof that chat records, task records,
    logs and model context never carry it."""
    if not value:
        return True
    return all(value not in (t or "") for t in texts)
