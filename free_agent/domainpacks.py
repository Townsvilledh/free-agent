"""Domain pattern packs machinery (1.0.83, inventory R9/R10)
— own-written, mirroring DomainPacks.kt.

R9: security curriculum map (PortSwigger/OWASP/Gandalf first,
map only, no content copied) and a design-reference system
(design.md-style spec, licence field per reference, no bulk
import). R10: Solana audit pattern checklist, auth checklist
(JWT kid, path-encoding), defensive key-authority audit and a
primary-doc reference index. Security content is for
authorised targets only: own systems, labs, or published
scope with written permission. Every verdict is deterministic
and evidence-shaped: unchecked is never reported as passed.
"""

CURRICULUM = [
    {"stage": 1, "source": "PortSwigger Academy",
     "focus": "web fundamentals in authorised labs",
     "gate": "lesson recorded in own words + one defensive "
             "change it caused"},
    {"stage": 2, "source": "OWASP Testing Guide / API Top 10",
     "focus": "method and API shape; Juice Shop and crAPI "
              "run as own practice targets",
     "gate": "checklist updated from the reading"},
    {"stage": 3, "source": "Lakera Gandalf",
     "focus": "prompt-injection defence, instruction "
              "hierarchy failure modes",
     "gate": "a Lille guard or test strengthened"},
]

def curriculum(done_stages=()):
    """Ordered study map; a stage counts done only when its
    gate evidence exists (caller passes evidenced stages)."""
    done = set(done_stages)
    stages = [dict(s, done=s["stage"] in done)
              for s in CURRICULUM]
    nxt = next((s for s in stages if not s["done"]), None)
    return {"stages": stages,
            "next": nxt["source"] if nxt else None,
            "rule": "map only: link and summarise in own "
                    "words, never copy course content; "
                    "authorised targets only"}

DESIGN_SPEC_FIELDS = ("purpose", "layout", "type_scale",
                      "colour_roles", "spacing", "motion",
                      "states", "licence", "source")

def design_spec_check(spec):
    """A reference enters the library only as a complete
    own-written spec with a licence field; paid/pro-gated
    references are reference-only, never shipped assets."""
    spec = spec or {}
    missing = [f for f in DESIGN_SPEC_FIELDS
               if not str(spec.get(f, "")).strip()]
    licence = str(spec.get("licence", "")).lower()
    reference_only = any(m in licence for m in
                         ("paid", "pro", "proprietary",
                          "reference-only", "reference only"))
    return {"ok": not missing, "missing": missing,
            "reference_only": reference_only,
            "may_ship_assets": not missing
            and not reference_only,
            "rule": "described, not bulk-imported; licence "
                    "field required per reference"}

SOLANA_CHECKS = (
    "signer_verified", "owner_checked", "pda_canonical",
    "checked_arithmetic", "cpi_program_pinned",
    "close_realloc_safe", "oracle_staleness_checked",
    "duplicate_accounts_safe", "upgrade_authority_mapped")

def solana_audit(flags):
    """flags: check -> True/False/absent. Absent is unchecked,
    never passed. Authorised targets only."""
    flags = flags or {}
    failed = [c for c in SOLANA_CHECKS
              if flags.get(c) is False]
    unchecked = [c for c in SOLANA_CHECKS
                 if c not in flags]
    return {"ok": not failed and not unchecked,
            "failed": failed, "unchecked": unchecked,
            "rule": "every finding needs a reproduction "
                    "step; authorised targets only"}

AUTH_CHECKS = (
    "alg_pinned_server_side", "kid_opaque_lookup",
    "iss_aud_exp_verified", "path_normalised_before_authz",
    "generic_auth_errors", "session_rotates_on_privilege",
    "cookie_flags_set", "logout_invalidates_server_side")

def auth_checklist(flags):
    """JWT kid + path-encoding defensive checklist. kid must
    be an opaque lookup key, never a path/URL/query; authz
    runs on the fully normalised path."""
    flags = flags or {}
    failed = [c for c in AUTH_CHECKS if flags.get(c) is False]
    unchecked = [c for c in AUTH_CHECKS if c not in flags]
    critical = [c for c in failed if c in
                ("alg_pinned_server_side",
                 "kid_opaque_lookup",
                 "path_normalised_before_authz")]
    return {"ok": not failed and not unchecked,
            "failed": failed, "unchecked": unchecked,
            "critical": critical,
            "rule": "authorised targets only; unchecked is "
                    "never reported as passed"}

def key_authority(authorities):
    """authorities: [{power, holder, threshold, hot}] — map
    concentration risk. One hot key holding rule-change plus
    fund-moving power is critical on its own."""
    authorities = authorities or []
    by_holder = {}
    for a in authorities:
        by_holder.setdefault(a.get("holder", "?"), []).append(a)
    findings = []
    for holder, held in by_holder.items():
        powers = {a.get("power") for a in held}
        single = all(int(a.get("threshold", 1)) <= 1
                     for a in held)
        hot = any(a.get("hot") for a in held)
        if single and "upgrade" in powers and powers & {
                "treasury", "mint", "withdraw"}:
            findings.append(
                "%s alone can change the rules and move "
                "value (critical)" % holder)
        elif single and hot and len(powers) > 1:
            findings.append(
                "%s is one hot key holding %d powers"
                % (holder, len(powers)))
    unmapped = [a.get("power") for a in authorities
                if not a.get("holder")]
    return {"ok": not findings and not unmapped
            and bool(authorities),
            "findings": findings, "unmapped": unmapped,
            "holders": sorted(by_holder),
            "rule": "separate rule-change from fund-moving; "
                    "multisig above one, timelock changes; "
                    "private disclosure first"}

def cite_reference(entry):
    """Primary-doc index entry: publisher, version/date read
    and licence required; the claim traces to the governing
    source, figures carry their date."""
    entry = entry or {}
    missing = [f for f in ("topic", "source", "publisher",
                           "version_or_date", "licence",
                           "settles")
               if not str(entry.get(f, "")).strip()]
    return {"ok": not missing, "missing": missing,
            "citation": None if missing else
            "%s — %s (%s, %s): %s" % (
                entry["topic"], entry["source"],
                entry["publisher"],
                entry["version_or_date"], entry["settles"]),
            "rule": "cite primary docs, no copying beyond "
                    "short attributed quotation the licence "
                    "allows"}
