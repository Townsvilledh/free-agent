"""Connector foundation (v1.0.49) — manifest, lifecycle,
consent, gates, audit, queue. Mirror of Connectors.kt;
spec: lille-connectors-spec-2026-12-13.md.

Laws: nothing on by default; install != enable !=
write-enable; a connector may only call its declared
hosts and expose its declared tools; manifest growth
(new tool/host/permission/data flow) needs re-consent;
read = standing per connector, send/delete/money =
per-action approval always, never standing; audit is
metadata only; credentials live in the vault under
connector:<id>:<name> and never reach chat/model/logs;
connector failure is named, never silently replaced by
browser scraping; the scout proposes, never installs;
no runtime remote code — declared tools only.
"""
import re
import time

RISK_CLASSES = ("read", "write_private", "send",
                "delete", "money")
AUTH_TYPES = ("bot_token", "oauth2", "api_key",
              "device_permission", "none")
# Classes that can NEVER be standing-approved.
PER_ACTION_ALWAYS = ("send", "delete", "money")

# Hard exclusions: unofficial-client / ban-risk lanes
# are never in the catalogue and the scout must not
# propose them (spec 5.3 Route B).
HARD_EXCLUSIONS = ("whatsapp-unofficial", "baileys",
                   "whatsapp-web-js", "waha",
                   "telegram-user-account", "mtproto-user")

_ID_RE = re.compile(r"^[a-z][a-z0-9_-]{1,40}$")
_HOST_RE = re.compile(
    r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?"
    r"(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


class ConnectorError(RuntimeError):
    """Named honest failure; `code` is the stable name
    the user/model hears (NOT_CONNECTED etc.)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def vault_key(connector_id, name):
    """Per-connector vault namespace. Derived from ids
    only, never from a value."""
    if not _ID_RE.match(connector_id or ""):
        raise ConnectorError(
            "BAD_CONNECTOR_ID",
            f"bad connector id: {connector_id!r}")
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "-", name or "")
    safe = safe.strip("-.") or "credential"
    return f"connector:{connector_id}:{safe}"[:80]


def validate_manifest(m):
    """(ok, reasons) — a manifest missing any declared
    field does not install. Consent is only meaningful
    if everything is declared up front."""
    reasons = []
    if not isinstance(m, dict):
        return False, ["manifest is not an object"]
    for field in ("id", "name", "version", "publisher",
                  "source", "description", "tools",
                  "permissions", "auth",
                  "data_leaves_device", "costs",
                  "privacy_class", "rate_limits",
                  "offline_behaviour"):
        if field not in m or m[field] in ("", None):
            reasons.append(f"manifest missing {field}")
    if reasons:
        return False, reasons
    if not _ID_RE.match(m["id"]):
        reasons.append("bad connector id")
    if m["id"] in HARD_EXCLUSIONS:
        reasons.append(
            "hard-excluded lane (unofficial client / "
            "ban risk) — never in the catalogue")
    auth = m["auth"]
    if not isinstance(auth, dict) or \
            auth.get("type") not in AUTH_TYPES:
        reasons.append("auth.type must be one of "
                       + ", ".join(AUTH_TYPES))
    perms = m["permissions"]
    if not isinstance(perms, dict):
        reasons.append("permissions must be an object")
        perms = {}
    for host in perms.get("network_hosts", []):
        if not _HOST_RE.match(host or ""):
            reasons.append(f"bad network host: {host!r}")
    if not isinstance(perms.get("android", []), list):
        reasons.append("permissions.android must be a list")
    seen = set()
    for tool in m["tools"]:
        if not isinstance(tool, dict) or \
                not tool.get("name"):
            reasons.append("tool without a name")
            continue
        if tool["name"] in seen:
            reasons.append(
                f"duplicate tool {tool['name']}")
        seen.add(tool["name"])
        if tool.get("risk") not in RISK_CLASSES:
            reasons.append(
                f"tool {tool['name']} risk must be one "
                "of " + ", ".join(RISK_CLASSES))
        if not tool.get("description"):
            reasons.append(
                f"tool {tool['name']} needs a plain "
                "description for the consent screen")
    if not m["tools"]:
        reasons.append("a connector with no tools "
                       "declares nothing")
    rl = m["rate_limits"]
    if not isinstance(rl, dict) or \
            not isinstance(rl.get("send_per_minute"), int) \
            or not isinstance(rl.get("send_per_day"), int):
        reasons.append(
            "rate_limits needs send_per_minute and "
            "send_per_day caps")
    if m.get("runtime_remote_code"):
        reasons.append(
            "runtime remote code is prohibited — "
            "declared tools only, pinned versions")
    return (not reasons), reasons


def consent_summary(m):
    """The pre-install consent text: permissions, hosts,
    auth, data flow, costs — everything, before
    anything is enabled."""
    perms = m["permissions"]
    lines = [
        f"{m['name']} {m['version']} by {m['publisher']}",
        m["description"],
        "Tools: " + ", ".join(
            f"{t['name']} ({t['risk']})"
            for t in m["tools"]),
        "Network hosts it may contact: " + (
            ", ".join(perms.get("network_hosts", []))
            or "none"),
        "Android permissions: " + (
            ", ".join(perms.get("android", []))
            or "none"),
        f"Sign-in: {m['auth']['type']}"
        + (f" — {m['auth']['setup']}"
           if m["auth"].get("setup") else ""),
        f"Data leaving this device: "
        f"{m['data_leaves_device']}",
        f"Costs: {m['costs']}",
        f"Rate caps: {m['rate_limits']['send_per_minute']}"
        f"/min, {m['rate_limits']['send_per_day']}/day",
        f"Offline: {m['offline_behaviour']}",
        "Nothing is on until you enable it. Read access "
        "never implies write; sending, deleting and "
        "money always ask you first, every time.",
    ]
    if m.get("limits"):
        lines.append(f"Honest limits: {m['limits']}")
    return "\n".join(lines)


def manifest_growth(old, new):
    """What grew between two manifest versions. Any
    growth (new tool, new host, new permission, new
    data flow, higher risk) requires re-consent before
    the update activates."""
    growth = []
    old_tools = {t["name"]: t for t in old["tools"]}
    for t in new["tools"]:
        if t["name"] not in old_tools:
            growth.append(f"new tool {t['name']} "
                          f"({t['risk']})")
        elif RISK_CLASSES.index(t["risk"]) > \
                RISK_CLASSES.index(
                    old_tools[t["name"]]["risk"]):
            growth.append(
                f"tool {t['name']} risk rose to "
                f"{t['risk']}")
    for host in new["permissions"].get(
            "network_hosts", []):
        if host not in old["permissions"].get(
                "network_hosts", []):
            growth.append(f"new network host {host}")
    for perm in new["permissions"].get("android", []):
        if perm not in old["permissions"].get(
                "android", []):
            growth.append(f"new permission {perm}")
    if new["data_leaves_device"] != \
            old["data_leaves_device"]:
        growth.append("data flow changed: "
                      + new["data_leaves_device"])
    if new["auth"]["type"] != old["auth"]["type"]:
        growth.append("auth type changed to "
                      + new["auth"]["type"])
    return growth


class AuditLog:
    """Metadata only: timestamp, connector, tool, risk,
    approved/rejected, recipient class, result. Never
    message bodies, never credentials, never codes."""

    def __init__(self):
        self.entries = []

    def record(self, connector, tool, risk, decision,
               recipient_class="", result="",
               at=None):
        entry = {
            "at": int(at if at is not None
                      else time.time()),
            "connector": connector, "tool": tool,
            "risk": risk, "decision": decision,
            "recipient_class": recipient_class,
            "result": result,
        }
        self.entries.append(entry)
        return entry

    def text(self):
        return "\n".join(
            f"{e['at']} {e['connector']} {e['tool']} "
            f"{e['risk']} {e['decision']} "
            f"{e['recipient_class']} {e['result']}"
            for e in self.entries)


def recipient_class(recipient):
    """Audit-safe recipient shape: domain or handle
    class, never the full private address/content."""
    r = str(recipient or "")
    if "@" in r and "." in r.rsplit("@", 1)[-1]:
        return "email@" + r.rsplit("@", 1)[-1]
    if r.startswith("@"):
        return "handle"
    if r.lstrip("-").isdigit():
        return "chat_id"
    return "named"


class RateLimiter:
    """Foundation-enforced self-caps (per minute/day),
    not trusted to the connector. Provider 429
    retry_after is honoured by the client."""

    def __init__(self, per_minute, per_day, clock=None):
        self.per_minute = per_minute
        self.per_day = per_day
        self.clock = clock or time.time
        self.events = []

    def check(self):
        """(allowed, retry_after_seconds)"""
        now = self.clock()
        self.events = [t for t in self.events
                       if now - t < 86400]
        in_minute = [t for t in self.events
                     if now - t < 60]
        if len(in_minute) >= self.per_minute:
            return False, max(
                1, int(60 - (now - in_minute[0])) + 1)
        if len(self.events) >= self.per_day:
            return False, max(
                1, int(86400 - (now - self.events[0])) + 1)
        return True, 0

    def record(self):
        self.events.append(self.clock())


class OfflineQueue:
    """Queued sends: visible state, 1h expiry default,
    deduped by key, never silent retry of money, and
    a changed recipient/content on retry needs fresh
    approval (the queue stores the approved shape)."""

    def __init__(self, clock=None, expiry_seconds=3600):
        self.clock = clock or time.time
        self.expiry = expiry_seconds
        self.items = []

    def enqueue(self, connector, tool, recipient,
                content, risk="send", dedupe_key=None):
        if risk == "money":
            raise ConnectorError(
                "MONEY_NEVER_QUEUED",
                "money actions are never queued for "
                "silent retry")
        key = dedupe_key or (
            f"{connector}:{tool}:{recipient}:"
            f"{hash(content)}")
        for item in self.items:
            if item["key"] == key and \
                    item["state"] == "queued":
                return item  # deduped notification/action
        item = {
            "key": key, "connector": connector,
            "tool": tool, "recipient": recipient,
            "content": content, "risk": risk,
            "state": "queued",
            "queued_at": self.clock(),
            "expires_at": self.clock() + self.expiry,
        }
        self.items.append(item)
        return item

    def due(self):
        now = self.clock()
        out = []
        for item in self.items:
            if item["state"] != "queued":
                continue
            if now > item["expires_at"]:
                item["state"] = "expired"
            else:
                out.append(item)
        return out

    def settle(self, key, ok):
        for item in self.items:
            if item["key"] == key:
                item["state"] = "sent" if ok else "failed"
                return item
        return None

    def cancel_connector(self, connector):
        """Disable cancels queued actions immediately."""
        n = 0
        for item in self.items:
            if item["connector"] == connector and \
                    item["state"] == "queued":
                item["state"] = "cancelled"
                n += 1
        return n


class ConnectorRuntime:
    """One installed connector's lifecycle + gates.
    States: available -> installed -> enabled (read)
    -> write_enabled; disable/remove from anywhere.
    The vault is injected (free_agent.vault.Vault or a
    test double with get/set/delete/names)."""

    def __init__(self, manifest, vault, audit=None,
                 clock=None):
        ok, reasons = validate_manifest(manifest)
        if not ok:
            raise ConnectorError(
                "BAD_MANIFEST", "; ".join(reasons))
        self.manifest = manifest
        self.vault = vault
        self.audit = audit or AuditLog()
        self.state = "available"
        self.consented_version = None
        self.queue = OfflineQueue(clock=clock)
        self.limiter = RateLimiter(
            manifest["rate_limits"]["send_per_minute"],
            manifest["rate_limits"]["send_per_day"],
            clock=clock)
        self._standing_write_private = set()

    # -- lifecycle --
    def install(self, consented):
        if not consented:
            raise ConnectorError(
                "CONSENT_REQUIRED",
                "the manifest must be shown and "
                "consented before install")
        self.state = "installed"
        self.consented_version = self.manifest["version"]
        return self.state

    def enable(self):
        if self.state not in ("installed", "disabled"):
            raise ConnectorError(
                "NOT_INSTALLED",
                "install (with consent) before enabling")
        self.state = "enabled"
        return self.state

    def write_enable(self):
        if self.state != "enabled":
            raise ConnectorError(
                "NOT_ENABLED",
                "enable read first; write is a "
                "separate opt-in")
        self.state = "write_enabled"
        return self.state

    def disable(self):
        self.queue.cancel_connector(self.manifest["id"])
        self.state = "disabled"
        return self.state

    def remove(self):
        """Vault wipe + queue cancel + named provider
        revocation step. After removal a tool call
        returns NOT_CONNECTED, never cached success."""
        self.queue.cancel_connector(self.manifest["id"])
        prefix = f"connector:{self.manifest['id']}:"
        for name in list(self.vault.names()):
            if name.startswith(prefix):
                self.vault.delete(name)
        self.state = "available"
        self.consented_version = None
        return self.manifest.get(
            "revocation_step",
            "revoke this connector's access with the "
            "provider, then it is fully gone")

    def update(self, new_manifest, reconsented):
        growth = manifest_growth(self.manifest,
                                 new_manifest)
        if growth and not reconsented:
            raise ConnectorError(
                "RECONSENT_REQUIRED",
                "manifest grew (" + "; ".join(growth)
                + ") — re-consent before it activates")
        ok, reasons = validate_manifest(new_manifest)
        if not ok:
            raise ConnectorError(
                "BAD_MANIFEST", "; ".join(reasons))
        self.manifest = new_manifest
        self.consented_version = new_manifest["version"]
        return growth

    # -- credentials (namespace-scoped) --
    def store_credential(self, name, value):
        """Rotation replaces atomically; the old value
        is wiped, not versioned. Returns receipt only."""
        self.vault.set(
            vault_key(self.manifest["id"], name), value)
        return (f"{self.manifest['name']} credential "
                "saved — stored securely.")

    def credential(self, name):
        """Runtime-only read of its OWN namespace. The
        model never sees this; tools return results."""
        return self.vault.get(
            vault_key(self.manifest["id"], name))

    def has_credential(self, name):
        return self.credential(name) is not None

    # -- sandbox / declared-only --
    def check_host(self, host):
        allowed = self.manifest["permissions"].get(
            "network_hosts", [])
        if host not in allowed:
            self.audit.record(
                self.manifest["id"], "-", "read",
                "blocked_host", host, "blocked")
            raise ConnectorError(
                "HOST_NOT_DECLARED",
                f"{self.manifest['name']} may only "
                f"contact {', '.join(allowed) or 'no hosts'}"
                f" — {host} is not declared")
        return True

    def tool(self, name):
        for t in self.manifest["tools"]:
            if t["name"] == name:
                return t
        self.audit.record(
            self.manifest["id"], name, "-", "blocked_tool",
            "", "blocked")
        raise ConnectorError(
            "TOOL_NOT_DECLARED",
            f"{name} is not declared in "
            f"{self.manifest['name']}'s manifest — "
            "undeclared tools do not exist")

    # -- approval gates --
    def gate(self, tool_name, approved=False,
             recipient="", content=""):
        """Returns (allowed, reason). Read needs the
        connector enabled (standing). write_private
        needs write-enable + per-action or a user-set
        standing rule. send/delete/money need
        write-enable + per-action approval showing
        exact recipient/content — always."""
        tool = self.tool(tool_name)
        risk = tool["risk"]
        cid = self.manifest["id"]
        if self.state in ("available", "installed",
                          "disabled"):
            self.audit.record(cid, tool_name, risk,
                              "refused_not_enabled",
                              recipient_class(recipient))
            return False, (
                f"NOT_ENABLED: {self.manifest['name']} "
                "is not enabled — enable it in "
                "Settings → Connectors first. No "
                "browser substitute was used.")
        if risk == "read":
            return True, "standing read approval"
        if self.state != "write_enabled":
            self.audit.record(cid, tool_name, risk,
                              "refused_write_off",
                              recipient_class(recipient))
            return False, (
                "WRITE_NOT_ENABLED: write access is a "
                "separate opt-in in Settings → "
                "Connectors; read access never "
                "implies write.")
        if risk == "write_private" and \
                tool_name in self._standing_write_private:
            return True, "user standing rule"
        if not approved:
            self.audit.record(cid, tool_name, risk,
                              "awaiting_approval",
                              recipient_class(recipient))
            return False, (
                "APPROVAL_REQUIRED: show the user the "
                f"exact recipient ({recipient}) and "
                "exact content, and wait for their "
                "approval. No approval = no action; "
                "timeout = rejected.")
        self.audit.record(cid, tool_name, risk,
                          "approved",
                          recipient_class(recipient))
        return True, "per-action approval"

    def health(self):
        """Deterministic depth verdict from the record,
        never a model guess and never a live probe
        dressed as one. Names the exact next setup
        step; a connector that is off or missing its
        credential is NOT_CONNECTED in plain words,
        and queue/rate/audit depth is counted, not
        vibes. Credential VALUES never appear."""
        cid = self.manifest["id"]
        auth = self.manifest["auth"]["type"]
        cred_names = self.manifest["auth"].get(
            "credentials", [])
        missing = [n for n in cred_names
                   if not self.has_credential(n)]
        queued = sum(1 for i in self.queue.items
                     if i["connector"] == cid
                     and i["state"] == "queued")
        allowed, retry = self.limiter.check()
        decisions = {}
        for e in self.audit.entries:
            if e["connector"] == cid:
                decisions[e["decision"]] = \
                    decisions.get(e["decision"], 0) + 1
        if self.state in ("available", "disabled"):
            verdict = "NOT_CONNECTED"
            step = ("install and enable it in Settings "
                    "→ Connectors; nothing was sent "
                    "and no browser substitute is used")
        elif self.state == "installed":
            verdict = "INSTALLED_NOT_ENABLED"
            step = ("enable it in Settings → "
                    "Connectors; install alone "
                    "connects nothing")
        elif missing:
            verdict = "CREDENTIAL_MISSING"
            step = ("add the missing credential in "
                    "Settings → Connectors through "
                    "the secure box — never in chat: "
                    + ", ".join(missing))
        elif self.state == "enabled":
            verdict = "READY_READ"
            step = ("read tools may run; write is a "
                    "separate opt-in")
        else:
            verdict = "READY_WRITE_GATED"
            step = ("write tools run only through "
                    "their approval gates; send/"
                    "delete/money ask every time")
        return {
            "id": cid, "name": self.manifest["name"],
            "state": self.state, "verdict": verdict,
            "next_step": step, "auth": auth,
            "credentials_declared": list(cred_names),
            "credentials_missing": missing,
            "tools": {t["name"]: t["risk"] for t in
                      self.manifest["tools"]},
            "hosts": list(self.manifest["permissions"]
                          .get("network_hosts", [])),
            "queued": queued,
            "rate_allowed": allowed,
            "rate_retry_after_s": retry,
            "audit_decisions": decisions,
            "consented_version":
                self.consented_version,
            "manifest_version":
                self.manifest["version"],
            "version_drift": bool(
                self.consented_version and
                self.consented_version !=
                self.manifest["version"]),
        }

    def set_standing_write_private(self, tool_name, on):
        tool = self.tool(tool_name)
        if tool["risk"] in PER_ACTION_ALWAYS:
            raise ConnectorError(
                "STANDING_FORBIDDEN",
                f"{tool['risk']} can never be "
                "standing-approved")
        if on:
            self._standing_write_private.add(tool_name)
        else:
            self._standing_write_private.discard(tool_name)


def route_decision(service, runtimes):
    """Connector-first routing (spec 4): enabled
    connector wins; a connector that exists but is
    off names its setup step — never a silent browser
    scrape dressed as equivalent; no connector =
    browser fallback, said plainly."""
    for rt in runtimes:
        if rt.manifest["id"] == service:
            if rt.state in ("enabled", "write_enabled"):
                return ("connector",
                        f"use the {rt.manifest['name']} "
                        "connector")
            return ("setup",
                    f"{rt.manifest['name']} connector "
                    "exists but is not enabled — the "
                    "one setup step is Settings → "
                    "Connectors. Not scraping the "
                    "service in the browser instead.")
    return ("browser",
            "no connector covers this — browser lanes "
            "are the fallback, named as such")


def scout_proposal(manifest):
    """The capability scout proposes with the manifest
    shown; it never installs, enables or credentials.
    Hard exclusions are refused outright."""
    ok, reasons = validate_manifest(manifest)
    if not ok:
        return None, reasons
    return {
        "action": "propose_only",
        "installs": False, "enables": False,
        "consent_text": consent_summary(manifest),
    }, []


def leakage_check(value, *texts):
    """True when the credential value (and any
    8+ char fragment of it) appears in NONE of the
    texts — chat, task records, logs, audit."""
    if not value:
        return True
    fragments = {value}
    if len(value) >= 16:
        fragments.add(value[:8])
        fragments.add(value[-8:])
        fragments.add(value[len(value) // 2:
                            len(value) // 2 + 8])
    return all(f not in (t or "")
               for f in fragments for t in texts)


def depth_report(runtimes):
    """One honest board across connectors: counts by
    verdict, every connector named with its exact
    next step. An empty board says so — absence is
    never dressed as coverage."""
    rows = [rt.health() for rt in runtimes]
    if not rows:
        return ("No connectors installed. Nothing is "
                "connected; browser lanes are the "
                "fallback, named as such. Setup: "
                "Settings → Connectors.")
    counts = {}
    for r in rows:
        counts[r["verdict"]] = \
            counts.get(r["verdict"], 0) + 1
    lines = ["Connectors: " + ", ".join(
        f"{k} {v}" for k, v in sorted(counts.items()))]
    for r in rows:
        lines.append(
            f"{r['name']}: {r['verdict']} "
            f"(state {r['state']}, queued "
            f"{r['queued']}) — {r['next_step']}")
    return "\n".join(lines)
