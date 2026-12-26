"""Privacy plumbing Slice 1 (v1.0.50) — deterministic, no model.

Classification + expanded redaction + route tiers, per
specs/2026-12-12-lille-ondevice-private-mini-agent.md §4/§6/§7.
Works without any model download. Private content never goes
to public relays by default: secret-bearing content is blocked
from T2-T4 outright, personal content reaches T2/T3 only
redacted and T4 (may-train) never. Findings carry KINDS only,
never values, so audit/logs cannot leak what was caught.
"""
import re

PUBLIC, PERSONAL, SECRET = "public", "personal", "secret"
_RANK = {PUBLIC: 0, PERSONAL: 1, SECRET: 2}

def _luhn(digits):
    s, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9: d -= 9
        s += d; alt = not alt
    return s % 10 == 0

# (kind, class, regex, replacement)
_PATTERNS = [
    ("seed-phrase", SECRET, re.compile(
        r"(?i)\b(seed phrase|mnemonic|recovery phrase|secret phrase)\b\s*(?:is|:)?\s*"
        r"((?:[a-z]{3,8}\s+){11,23}[a-z]{3,8})"), r"\1 [REDACTED-SEED]"),
    ("private-key", SECRET, re.compile(r"\b(?:0x)?[0-9a-fA-F]{64}\b"),
     "[REDACTED-KEY]"),
    ("wif-key", SECRET, re.compile(r"\b[5KL][1-9A-HJ-NP-Za-km-z]{50,51}\b"),
     "[REDACTED-KEY]"),
    ("jwt", SECRET, re.compile(
        r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
     "[REDACTED-TOKEN]"),
    ("api-key", SECRET, re.compile(
        r"\b(?:sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{20,}|"
        r"github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|"
        r"AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,})\b"), "[REDACTED-SECRET]"),
    ("key-value-secret", SECRET, re.compile(
        r"(?i)\b(api[_-]?key|secret|password|passwd|token|bearer|"
        r"private[_-]?key)\s*[:=]\s*\S+"), r"\1=[REDACTED-SECRET]"),
    ("token-url", SECRET, re.compile(
        r"(?i)([?&](?:token|key|secret|password|auth)=)[^&\s]+"),
     r"\1[REDACTED-SECRET]"),
    ("otp", SECRET, re.compile(
        r"(?i)\b(code|otp|verification|passcode|pin)\s*(?:is|:)?\s*\d{4,8}\b"),
     r"\1 [REDACTED-CODE]"),
    ("id-cue", SECRET, re.compile(
        r"(?i)\b(bvn|nin|national id(?:entity)?(?: number)?)\b\s*(?:is|:)?\s*"
        r"(\d[\d\s-]{9,}\d)"), r"\1 [REDACTED-ID]"),
    ("iban", SECRET, re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}\b"),
     "[REDACTED-IBAN]"),
    ("email", PERSONAL, re.compile(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
     "[REDACTED-EMAIL]"),
    ("phone", PERSONAL, re.compile(
        r"(?:\+\d{1,3}[\s-]?)?(?:\(?\d{3,4}\)?[\s-]?)\d{3}[\s-]?\d{4}\b"),
     "[REDACTED-PHONE]"),
    ("id-run", PERSONAL, re.compile(r"\b\d{11}\b"), "[REDACTED-ID]"),
    ("address-cue", PERSONAL, re.compile(
        r"(?i)\b(my (?:home )?address is|i live at)\s+[^.\n]+"),
     r"\1 [REDACTED-ADDRESS]"),
    ("account-cue", PERSONAL, re.compile(
        r"(?i)\b(account (?:number|no\.?))\b\s*(?:is|:)?\s*(\d[\d\s-]{7,}\d)"),
     r"\1 [REDACTED-ACCOUNT]"),
    # v1.0.67 held-out expansion (Ethuram 21 Dec: privacy
    # stops waiting). Same list mirrored in Privacy.kt.
    ("pem-key", SECRET, re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?"
        r"-----END [A-Z ]*PRIVATE KEY-----"), "[REDACTED-KEY]"),
    ("xprv", SECRET, re.compile(r"\bxprv[1-9A-HJ-NP-Za-km-z]{50,}\b"),
     "[REDACTED-KEY]"),
    ("password-is", SECRET, re.compile(
        r"(?i)\b(password|passcode|pin)\s+(?:is|:)\s*\S+"),
     r"\1 [REDACTED-SECRET]"),
    ("code-reversed", SECRET, re.compile(
        r"(?i)\b\d{4,8}\s+is\s+(?:my|the)\s+(code|otp|pin)\b"),
     r"[REDACTED-CODE] is the \1"),
    ("seed-cue-words", SECRET, re.compile(
        r"(?i)\b(my words|backup phrase|wallet words|"
        r"recovery words)\b\s*(?:are|is|:)?\s*"
        r"((?:[a-z]{3,8}\s+){11,23}[a-z]{3,8})"),
     r"\1 [REDACTED-SEED]"),
    ("entropy-token", SECRET, re.compile(
        r"\b(?=[A-Za-z0-9_-]{32,}\b)(?=.*\d)(?=.*[a-z])"
        r"(?=.*[A-Z])(?![0-9a-fA-F]+\b)[A-Za-z0-9_-]{32,}\b"),
     "[REDACTED-TOKEN]"),
    ("sort-code", PERSONAL, re.compile(
        r"(?i)\b(sort code)\b\s*(?:is|:)?\s*\d{2}[-\s]\d{2}[-\s]\d{2}\b"),
     r"\1 [REDACTED-ACCOUNT]"),
    ("address-label", PERSONAL, re.compile(
        r"(?i)\b(address)\s*:\s*[^.\n]+"),
     r"\1: [REDACTED-ADDRESS]"),
]
_CARD = re.compile(r"\b(?:\d[ -]?){13,19}\b")

def _card_hits(text):
    out = []
    for m in _CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            out.append(m)
    return out

def findings(text):
    """[(kind, class)] present in text — kinds only, no values."""
    if not text:
        return []
    found = []
    for kind, cls, pat, _ in _PATTERNS:
        if pat.search(text):
            found.append((kind, cls))
    if _card_hits(text):
        found.append(("card", SECRET))
    return found

def classify(text):
    cls = PUBLIC
    for _, c in findings(text):
        if _RANK[c] > _RANK[cls]:
            cls = c
    return cls

def redact(text):
    if not text:
        return text
    out = text
    for kind, cls, pat, repl in _PATTERNS:
        out = pat.sub(repl, out)
    # Luhn-valid cards only (a random long number is not a card).
    def _sub(m):
        digits = re.sub(r"\D", "", m.group(0))
        return "[REDACTED-CARD]" if 13 <= len(digits) <= 19 and _luhn(digits) \
            else m.group(0)
    return _CARD.sub(_sub, out)

# ---- route tiers (§4) ----
# T0 on-device/LAN, T1 own-key zero-retention, T2 own-key
# no-training, T3 public keyless, T4 may-train/human-review.
ROUTE_TIERS = {
    "lan": "T0", "local-ollama": "T0",
    "openrouter": "T1", "openrouter-free": "T1",
    "groq": "T2", "cerebras": "T2", "custom": "T2",
    "custom-openai": "T2",
    "pollinations": "T3", "horde": "T3", "agentrouter": "T3",
    "gemini": "T4", "gemini-free": "T4",
}
ROUTE_LABELS = {
    "lan": "On this phone", "local-ollama": "On this phone",
    "groq": "via Groq (your key)",
    "cerebras": "via Cerebras (your key)",
    "openrouter": "via OpenRouter (your key, zero-retention)",
    "openrouter-free": "via OpenRouter (your key, zero-retention)",
    "custom": "via your custom endpoint (your key)",
    "custom-openai": "via your custom endpoint (your key)",
    "pollinations": "the main free route",
    "horde": "the free community route",
    "agentrouter": "via AgentRouter (unknown retention)",
    "gemini": "via Gemini free — Google may train on this",
    "gemini-free": "via Gemini free — Google may train on this",
}
GEMINI_WARNING = ("Gemini's free tier may train on what you send and "
                  "allows human review. Private content is never "
                  "sent there.")
GROQ_ZDR_GUIDANCE = ("Turn on Zero Data Retention in Groq Data "
                     "Controls (console.groq.com → Data Controls). "
                     "Until you confirm it, Groq is treated as "
                     "no-training only, not zero-retention.")
# Hardcoded on every OpenRouter request; fails closed when no
# zero-retention endpoint matches. Never send bare.
OPENROUTER_PROVIDER_PARAMS = {"zdr": True, "data_collection": "deny"}

def tier_of(route, groq_zdr_confirmed=False):
    if route == "groq" and groq_zdr_confirmed:
        return "T1"
    return ROUTE_TIERS.get(route, "T3")  # unknown = public, fail closed

def label_of(route, groq_zdr_confirmed=False):
    if route == "groq" and groq_zdr_confirmed:
        return "via Groq (your key, zero-retention — you confirmed)"
    return ROUTE_LABELS.get(route, "a free public route")

def prepare(text, route, groq_zdr_confirmed=False, override=False):
    """Decide what may leave the device for [route].

    Returns {action: send|send_redacted|block, payload, class,
    tier, label, warning, kinds}. Block = secret-bearing to
    T2-T4, or personal to T4. Override is per-task explicit
    only and is recorded by the caller (metadata only)."""
    cls = classify(text)
    tier = tier_of(route, groq_zdr_confirmed)
    kinds = sorted({k for k, _ in findings(text)})
    warning = GEMINI_WARNING if tier == "T4" else ""
    base = {"class": cls, "tier": tier,
            "label": label_of(route, groq_zdr_confirmed),
            "warning": warning, "kinds": kinds}
    if override:
        return {**base, "action": "send", "payload": text,
                "override": True}
    if cls == SECRET and tier not in ("T0", "T1"):
        return {**base, "action": "block", "payload": ""}
    if cls == PERSONAL and tier == "T4":
        return {**base, "action": "block", "payload": ""}
    if cls in (PERSONAL, SECRET) and tier in ("T2", "T3"):
        # SECRET already blocked above; PERSONAL goes redacted.
        return {**base, "action": "send_redacted",
                "payload": redact(text)}
    return {**base, "action": "send", "payload": text}

def eligible_routes(routes, text, groq_zdr_confirmed=False):
    """Routes that may receive this content at all (raw or
    redacted), in the caller's order."""
    return [r for r in routes
            if prepare(text, r, groq_zdr_confirmed)["action"] != "block"]

def audit_line(route, prep):
    """Metadata-only audit: route+tier+class+action, never content."""
    return (f"route={route} tier={prep['tier']} class={prep['class']} "
            f"action={prep['action']} kinds={','.join(prep['kinds'])}")

def settings_privacy_page():
    """Read-only transparency copy: routes, tiers, what each
    may receive. No dark patterns."""
    lines = ["Privacy — where your words can go",
             "Secret-bearing content (seed phrases, keys, codes, "
             "cards, BVN/NIN) is blocked from public routes. "
             "Personal content reaches public routes only "
             "redacted. Nothing private goes to a may-train route.",
             ""]
    for route in ("lan", "groq", "openrouter", "cerebras",
                  "custom", "pollinations", "horde",
                  "agentrouter", "gemini"):
        lines.append(f"{label_of(route)} — tier {tier_of(route)}")
    lines += ["", GROQ_ZDR_GUIDANCE, "", GEMINI_WARNING]
    return "\n".join(lines)


def _is_tool_message(m):
    c = str(m.get("content", ""))
    return m.get("role") == "tool" or c.startswith(
        ("Tool result", "FETCH_OK", "PAGE URL:"))

def prepare_messages(messages, route, groq_zdr_confirmed=False):
    """Per-route preparation of a whole message list
    (v1.0.67). This is the fallback-spill fix: every route
    in a walk gets ITS OWN prepared payload or is skipped,
    so raw private content admitted to a T0/T1 route can
    never fall through to a public/may-train route.
    Secret in a genuine user message: T0/T1 raw only,
    blocked elsewhere (consent-redacted is a chat-surface
    choice, never silent). Secret/personal spans in tool
    or history content: redacted for T2/T3, blocked T4.
    Returns {action, messages, class, tier, label, kinds}.
    """
    tier = tier_of(route, groq_zdr_confirmed)
    user_body = "\n".join(
        str(m.get("content", "")) for m in messages
        if m.get("role") == "user" and not _is_tool_message(m))
    all_body = "\n".join(
        str(m.get("content", "")) for m in messages
        if m.get("role") != "system")
    cls_user, cls_all = classify(user_body), classify(all_body)
    kinds = sorted({k for k, _ in findings(all_body)})
    base = {"class": cls_all, "tier": tier,
            "label": label_of(route, groq_zdr_confirmed),
            "kinds": kinds}
    if tier in ("T0", "T1"):
        return {**base, "action": "send", "messages": messages}
    if tier == "T4" and cls_all != PUBLIC:
        return {**base, "action": "block", "messages": []}
    if cls_user == SECRET:
        return {**base, "action": "block", "messages": []}
    if cls_all == PUBLIC:
        return {**base, "action": "send", "messages": messages}
    out = []
    for m in messages:
        m = dict(m)
        if m.get("role") != "system":
            m["content"] = redact(str(m.get("content", "")))
        out.append(m)
    return {**base, "action": "send_redacted", "messages": out}

def allowed_tiers(cls):
    """Tiers a walk may touch for this content class.
    Privacy overrides availability: fallback narrows,
    never widens."""
    if cls == SECRET:
        return ("T0", "T1")
    if cls == PERSONAL:
        return ("T0", "T1", "T2", "T3")
    return ("T0", "T1", "T2", "T3", "T4")

def consent_payload(text):
    """Exact redacted payload shown for escalation consent;
    what is shown is byte-identical to what may be sent."""
    return redact(text)
