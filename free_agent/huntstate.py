"""Bug-bounty hunt-state + triage gate (inventory R8).

Own-written from method patterns (drill-down one issue,
shared state incl. failures, anti-duplicate written in the
plan, intended-design triage, triager-ready reports).
Authorised targets only: a hunt cannot open without a
scope allowlist, and a report cannot pass the triage gate
without scope, duplicate check, smallest safe PoC and
intended-design judgement recorded. AGPL-3.0-or-later.
"""
import hashlib
import json


def scope_hash(scope):
    items = sorted(str(s).strip().lower()
                   for s in (scope or []) if str(s).strip())
    return hashlib.sha256(
        "\n".join(items).encode()).hexdigest()[:16]


def new_hunt(program, scope):
    if not str(program or "").strip():
        raise ValueError("program required")
    items = [str(s).strip() for s in (scope or [])
             if str(s).strip()]
    if not items:
        raise ValueError(
            "scope allowlist required — authorised "
            "targets only, no scope no hunt")
    return {"program": str(program).strip(),
            "scope": items, "scope_hash": scope_hash(items),
            "duplicate_check": "", "hypotheses": [],
            "findings": [], "failures": []}


def in_scope(hunt, target):
    t = str(target or "").strip().lower()
    host = t.split("://", 1)[-1].split("/", 1)[0]
    host = host.split(":", 1)[0]
    for item in hunt.get("scope", []):
        s = item.lower().lstrip("*.")
        if host == s or host.endswith("." + s):
            return True
    return False


def record(hunt, kind, entry):
    if kind not in ("hypotheses", "findings", "failures"):
        raise ValueError("unknown ledger: " + str(kind))
    hunt.setdefault(kind, []).append(entry)
    return hunt


def triage_gate(hunt, report):
    """Score a draft report before submission. Returns
    {verdict: submit|hold, gaps:[...]} — every gap named,
    a good average never rescues a missing gate."""
    gaps = []
    r = report or {}
    if not hunt.get("duplicate_check"):
        gaps.append("duplicate check not written in plan")
    if not in_scope(hunt, r.get("target", "")):
        gaps.append("target outside scope allowlist")
    if not str(r.get("poc", "")).strip():
        gaps.append("no reproduced PoC (smallest safe proof)")
    if r.get("poc_touches_others"):
        gaps.append("PoC touches other users' data — "
                    "stop at own-account proof")
    if not str(r.get("intended_design", "")).strip():
        gaps.append("intended-design judgement missing — "
                    "is this behaviour by design?")
    if not str(r.get("impact", "")).strip():
        gaps.append("impact not stated in triager terms")
    if not str(r.get("steps", "")).strip():
        gaps.append("reproduction steps missing")
    return {"verdict": "hold" if gaps else "submit",
            "gaps": gaps}


def dumps(hunt):
    return json.dumps(hunt, indent=1, sort_keys=True)


def loads(text):
    hunt = json.loads(text)
    if hunt.get("scope_hash") != scope_hash(
            hunt.get("scope", [])):
        raise ValueError("scope hash mismatch — hunt "
                         "state was edited outside the gate")
    return hunt
