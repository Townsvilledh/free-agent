"""Scout registry (v1.0.51) — propose, never install.

Capability-aware registry plumbing per
specs/2026-12-12-lille-brain-scout-autoupdate.md §8.6
Slice 1, under the connectors law: the scout proposes
with limits/evidence shown; it never installs, enables,
credentials or merges a route by itself. Only keyless or
provider-published public-anonymous routes within stated
free-tier limits may be proposed — never leaked/shared/
personal keys, no quota evasion, no runtime remote code,
adapter allowlist only, scouted routes are never trusted
for private content. Registry version is monotonic; a
kill switch or stale registry keeps the bundled floor.
"""
import re

CAPABILITIES = ("text", "search", "image", "voice_stt",
                "voice_tts", "vision", "video")
ADAPTERS = {
    "text": ("openai-compat", "pollinations-text", "ai-horde"),
    "search": ("duckduckgo", "wikipedia", "openlibrary"),
    "image": ("pollinations-image",),
    "voice_stt": ("android-ondevice",),
    "voice_tts": ("android-ondevice",),
    "vision": (),
    "video": (),  # own diffusion only; no scouted route
}
AUTH_MODES = ("none", "public-anonymous-key", "own-key")
_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,40}$")

def validate_route(route):
    """(ok, reasons) — a route missing limits/evidence or
    breaking a hard rule is not proposable."""
    reasons = []
    if not isinstance(route, dict):
        return False, ["route is not an object"]
    for field in ("id", "capability", "adapter", "endpoint",
                  "auth", "limits", "privacy", "evidence"):
        if field not in route or route[field] in ("", None):
            reasons.append(f"route missing {field}")
    if reasons:
        return False, reasons
    if not _ID_RE.match(route["id"]):
        reasons.append("bad route id")
    cap = route["capability"]
    if cap not in CAPABILITIES:
        reasons.append(f"unknown capability {cap!r} — dropped")
    elif route["adapter"] not in ADAPTERS[cap]:
        reasons.append(
            f"adapter {route['adapter']!r} not allowlisted "
            f"for {cap} — no arbitrary adapters/code")
    if not str(route["endpoint"]).startswith("https://"):
        reasons.append("endpoint must be https")
    auth = route["auth"] if isinstance(route["auth"], dict) else {}
    if auth.get("mode") not in AUTH_MODES:
        reasons.append("auth.mode must be none / "
                       "public-anonymous-key / own-key")
    if auth.get("mode") == "public-anonymous-key" and \
            not auth.get("provenance_url"):
        reasons.append("public-anonymous-key needs the "
                       "provider's own docs as provenance")
    if auth.get("mode") == "own-key" and auth.get("key"):
        reasons.append("own-key routes carry a vault slot, "
                       "never a key value")
    limits = route["limits"] if isinstance(
        route["limits"], dict) else {}
    if not isinstance(limits.get("min_interval_seconds"),
                      (int, float)):
        reasons.append("limits.min_interval_seconds required "
                       "(published limit or be-gentle floor)")
    privacy = route["privacy"] if isinstance(
        route["privacy"], dict) else {}
    if privacy.get("tier") == "trusted":
        reasons.append("scouted routes are never trusted "
                       "for private content")
    evidence = route["evidence"] if isinstance(
        route["evidence"], dict) else {}
    if not evidence.get("terms_url") or \
            not evidence.get("last_verified_at"):
        reasons.append("evidence needs terms_url + "
                       "last_verified_at (verified limits)")
    if route.get("runtime_remote_code"):
        reasons.append("runtime remote code is prohibited")
    return (not reasons), reasons

def validate_registry(doc, current_version=0):
    """(ok, reasons, routes) — monotonic version, schema,
    kill switch honoured by the caller. Invalid routes are
    dropped with reasons, never merged."""
    if not isinstance(doc, dict):
        return False, ["registry is not an object"], []
    if doc.get("schema") != 1:
        return False, ["unsupported registry schema"], []
    version = doc.get("version")
    if not isinstance(version, int) or version <= current_version:
        return False, [f"registry version {version!r} is not "
                       f"newer than {current_version} — rejected"], []
    routes, reasons = [], []
    for route in doc.get("routes") or []:
        ok, why = validate_route(route)
        if ok:
            routes.append(route)
        else:
            reasons.append(
                f"{route.get('id', '?')}: " + "; ".join(why))
    return True, reasons, routes

def propose(doc, current_version=0):
    """Scout proposal: shown to the user/maintainer with
    limits + evidence. installs/enables/merges are always
    False — integration is a reviewed build/registry
    decision, never the scout's."""
    ok, reasons, routes = validate_registry(doc, current_version)
    if not ok:
        return None, reasons
    if doc.get("kill_switch"):
        return {"action": "kill_switch", "installs": False,
                "enables": False, "merges": False,
                "routes": [],
                "note": "registry kill switch on — bundled "
                        "floor only"}, reasons
    lines = []
    for r in routes:
        lim = r["limits"]
        lines.append(
            f"{r['id']} ({r['capability']}, {r['adapter']}): "
            f"auth={r['auth']['mode']}, "
            f"min interval {lim['min_interval_seconds']}s, "
            f"privacy={r['privacy'].get('tier', 'untrusted')}, "
            f"verified {r['evidence']['last_verified_at']} "
            f"({r['evidence']['terms_url']})")
    return {"action": "propose_only", "installs": False,
            "enables": False, "merges": False,
            "version": doc["version"], "routes": routes,
            "proposal_text": "\n".join(lines) or
                             "no proposable routes"}, reasons

def bundled_floor():
    """The shipping keyless chains as registry routes —
    the floor a stale/killed registry falls back to.
    Gaps render as gaps (vision: no verified route)."""
    def route(rid, cap, adapter, endpoint, interval):
        return {"id": rid, "capability": cap,
                "adapter": adapter, "endpoint": endpoint,
                "auth": {"mode": "none"},
                "limits": {"min_interval_seconds": interval},
                "privacy": {"tier": "untrusted"},
                "evidence": {
                    "terms_url": "https://codeberg.org/"
                                 "Townsvilledh/free-agent",
                    "last_verified_at": "2026-12-07"}}
    return {
        "schema": 1, "version": 1, "kill_switch": False,
        "routes": [
            route("keyless-kilo", "text", "openai-compat",
                  "https://api.kilo.ai", 18),
            route("keyless-pollinations", "text",
                  "pollinations-text",
                  "https://text.pollinations.ai", 45),
            route("ai-horde", "text", "ai-horde",
                  "https://aihorde.net", 60),
            route("duckduckgo-html", "search", "duckduckgo",
                  "https://html.duckduckgo.com", 5),
            route("pollinations-image", "image",
                  "pollinations-image",
                  "https://image.pollinations.ai", 10),
        ],
        "gaps": {"vision": "no verified keyless vision "
                           "route — labelled gap",
                 "video": "own diffusion only (GPU compute); "
                          "no third-party video route scouted"},
    }


# --- 1.0.78: evidence staleness (verify-figures law) ---
STALE_AFTER_DAYS = 30

def evidence_age_days(route, today):
    """Days since last_verified_at (ISO date), or None."""
    import datetime
    raw = ((route.get("evidence") or {})
           .get("last_verified_at") or "")
    try:
        verified = datetime.date.fromisoformat(str(raw)[:10])
        now = datetime.date.fromisoformat(str(today)[:10])
    except ValueError:
        return None
    return (now - verified).days

def demote_stale(routes, today):
    """Routes whose limits evidence is stale (or undated)
    are demoted out of proposals until re-verified live —
    a dated tally is a lead, never current fact.
    Returns (fresh, demoted_with_reasons)."""
    fresh, demoted = [], []
    for r in routes:
        age = evidence_age_days(r, today)
        if age is None:
            demoted.append((r, "evidence undated — "
                               "re-verify before proposing"))
        elif age > STALE_AFTER_DAYS:
            demoted.append((r, f"evidence {age} days old "
                               f"(> {STALE_AFTER_DAYS}) — "
                               "re-verify limits live"))
        elif age < 0:
            demoted.append((r, "evidence dated in the "
                               "future — not trusted"))
        else:
            fresh.append(r)
    return fresh, demoted
