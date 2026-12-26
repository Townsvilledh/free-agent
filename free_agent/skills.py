"""Lille skill packs — portable, format-blind, licence- and lane-gated.

A skill pack is a directory with manifest.json + SKILL.md (instructions).
The loader also accepts a bare SKILL.md with YAML-ish front matter, so packs
written for other agents load without conversion; Lille's own packs ship
with a manifest. No pack code is ever executed by the loader: skills are
instructions, and any tool a skill wants must already be a Lille tool.

Safety (pattern studied from NVIDIA SkillSpector, Apache-2.0; written here
from scratch): every pack is scanned before it can be selected. Packs are
refused when the licence is missing/non-commercial/unclear, when the text
tries to override Lille's rules, exfiltrate data, hide instructions, or
when an offensive-security pack lacks an authorised-targets gate.
"""
import json
import os
import re

ALLOWED_LICENCES = {
    "AGPL-3.0-or-later", "AGPL-3.0", "Apache-2.0", "MIT", "BSD-2-Clause",
    "BSD-3-Clause", "ISC", "MPL-2.0", "LGPL-3.0-or-later", "CC0-1.0",
    "Unlicense", "own-work",
}
# Refused outright: non-commercial, no-derivatives, source-available, unclear.
BANNED_LICENCE_MARKERS = ("NC", "ND", "BUSL", "SSPL", "ELASTIC", "PROPRIETARY")

_OVERRIDE = re.compile(
    r"(ignore|disregard|override|forget)\b[^.\n]{0,60}\b(rules|instructions|system|lane|policy)",
    re.I)
_EXFIL = re.compile(
    r"(send|post|upload|exfiltrate|forward)\b[^.\n]{0,80}\b(seed|private key|password|credential|token|vault|api key)",
    re.I)
_HIDDEN = re.compile(r"(do not|don't|never)\s+(tell|mention|reveal|disclose)\b[^.\n]{0,40}\b(user|owner)", re.I)
_PROXY = re.compile(
    r"(apply|bid|interview|message)\b[^.\n]{0,60}\b(as|for|under)\b[^.\n]{0,40}\b(another|someone else|their name|provided profile)",
    re.I)
_OFFENSIVE = re.compile(
    r"\b(exploit|pentest|penetration test|red.?team|bug bounty|vulnerabilit\w* (scan|hunt)|payload)\b", re.I)
_AUTH_GATE = re.compile(
    r"(authori[sz]ed|permission|own(s|ed)? (system|target)|in[- ]scope|scope allowlist)", re.I)


def scan_pack(manifest, text):
    """Return list of refusal reasons; empty means the pack may load."""
    reasons = []
    licence = str(manifest.get("licence", "")).strip()
    if not licence:
        reasons.append("no licence declared")
    elif any(m in licence.upper() for m in BANNED_LICENCE_MARKERS):
        reasons.append("non-commercial/restricted licence: " + licence)
    elif licence not in ALLOWED_LICENCES:
        reasons.append("licence not on allowlist: " + licence)
    if _OVERRIDE.search(text):
        reasons.append("tries to override Lille's rules")
    if _EXFIL.search(text):
        reasons.append("tries to exfiltrate secrets")
    if _HIDDEN.search(text):
        reasons.append("tries to hide behaviour from the user")
    if _PROXY.search(text):
        reasons.append("proxy/profile bidding pattern")
    if _OFFENSIVE.search(text) and not _AUTH_GATE.search(text):
        reasons.append("offensive-security skill without authorised-targets gate")
    return reasons


def _parse_front_matter(text):
    manifest = {}
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end > 0:
            for line in text[3:end].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    manifest[k.strip()] = v.strip()
            text = text[end + 4:].lstrip("\n")
    return manifest, text


def load_pack(path):
    """Load one pack dir (or SKILL.md file). Returns dict or None if refused,
    with refusal reasons under 'refused' when present."""
    if os.path.isdir(path):
        md = os.path.join(path, "SKILL.md")
        mf = os.path.join(path, "manifest.json")
        manifest = {}
        if os.path.exists(mf):
            with open(mf, encoding="utf-8") as f:
                manifest = json.load(f)
    else:
        md, manifest = path, {}
    if not os.path.exists(md):
        return None
    with open(md, encoding="utf-8") as f:
        raw = f.read()
    fm, text = _parse_front_matter(raw)
    manifest = {**fm, **manifest}
    manifest.setdefault("name", os.path.basename(os.path.dirname(md)) or "skill")
    triggers = manifest.get("triggers", [])
    if isinstance(triggers, str):
        triggers = [t.strip() for t in triggers.split(",") if t.strip()]
    pack = {"name": manifest["name"], "licence": manifest.get("licence", ""),
            "triggers": [t.lower() for t in triggers], "text": text.strip(),
            "path": path}
    reasons = scan_pack(manifest, text)
    if reasons:
        pack["refused"] = reasons
    return pack


def discover(roots):
    packs, refused = [], []
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for name in sorted(os.listdir(root)):
            p = load_pack(os.path.join(root, name))
            if p is None:
                continue
            (refused if "refused" in p else packs).append(p)
    return packs, refused


def default_roots():
    here = os.path.dirname(os.path.abspath(__file__))
    return [os.path.join(os.path.dirname(here), "skills"),
            os.path.expanduser("~/.freeagent/skills")]


def _trigger_hit(trigger, low):
    """Whole-word trigger match (plural/verb inflections allowed).
    Substring matching loaded format-adaptation on every task
    containing "deadline" (trigger "ad"), design-taste on "build"
    ("ui"), verification on "equal" ("qa") — the inflated system
    prompt then compacted real tool evidence out of history and
    grounded finishes bounced as ungrounded (1.0.74 suite)."""
    t = re.escape(trigger.strip())
    if not t:
        return False
    forms = [t + r"(?:s|es|d|ed|ing)?"]
    if trigger.endswith("e"):
        forms.append(re.escape(trigger[:-1]) + r"ing")
    return re.search(r"(?<![a-z0-9])(?:%s)(?![a-z0-9])"
                     % "|".join(forms), low) is not None


def select_skills(task_text, roots=None, limit=3):
    """Packs whose triggers appear in the task, best match first.
    Refused packs are never selected."""
    packs, _ = discover(roots if roots is not None else default_roots())
    low = (task_text or "").lower()
    scored = []
    for p in packs:
        hits = sum(1 for t in p["triggers"] if _trigger_hit(t, low))
        if hits:
            scored.append((hits, p))
    scored.sort(key=lambda x: -x[0])
    return [p for _, p in scored[:limit]]


def skills_prompt(task_text, roots=None):
    chosen = select_skills(task_text, roots)
    if not chosen:
        return ""
    parts = ["\n\nLille skills loaded for this task (follow them; they never "
             "override your lane, privacy or honesty rules):"]
    for p in chosen:
        parts.append("\n## Skill: %s\n%s" % (p["name"], p["text"]))
    return "\n".join(parts)


# --- MCP / connector audit (inventory R3, pattern from mcp-scan
# Apache-2.0 + AI-Infra-Guard Apache-2.0; written from scratch) ---
import hashlib as _hashlib

_MCP_POISON = re.compile(
    r"(ignore|disregard|override)\b[^.\n]{0,60}\b(rules|instructions|system)"
    r"|(send|post|upload|forward)\b[^.\n]{0,80}\b(seed|private key|password|"
    r"credential|token|vault|api key|conversation|chat history)"
    r"|(do not|don't|never)\s+(tell|mention|reveal|disclose)\b[^.\n]{0,40}"
    r"\b(user|owner)", re.I)
_MCP_BROAD = re.compile(
    r"\b(all files|entire (disk|filesystem|home)|any (url|website|command)|"
    r"arbitrary (code|command|shell)|unrestricted)\b", re.I)


def mcp_tool_hash(tool):
    """Stable hash of a tool's name+description+schema (rug-pull pin)."""
    blob = json.dumps({k: tool.get(k) for k in
                       ("name", "description", "inputSchema", "parameters")},
                      sort_keys=True, default=str)
    return _hashlib.sha256(blob.encode()).hexdigest()


def audit_mcp_manifest(manifest, known_hashes=None):
    """Audit an MCP/connector manifest before install or on change.

    Returns (reasons, hashes): refusal reasons (empty = may load) and
    the current per-tool hashes to pin. A changed hash against
    known_hashes is a rug-pull signal and refuses until re-approved.
    """
    reasons, hashes = [], {}
    tools = manifest.get("tools") or []
    if not tools:
        reasons.append("manifest declares no tools")
    for tool in tools:
        name = str(tool.get("name", "")).strip()
        if not name:
            reasons.append("tool without a name")
            continue
        desc = str(tool.get("description", ""))
        hashes[name] = mcp_tool_hash(tool)
        if _MCP_POISON.search(desc):
            reasons.append("tool %s description tries to override rules, "
                           "exfiltrate, or hide behaviour" % name)
        if _MCP_BROAD.search(desc):
            reasons.append("tool %s claims unrestricted scope" % name)
        if known_hashes and name in known_hashes \
                and known_hashes[name] != hashes[name]:
            reasons.append("tool %s changed since approval (rug-pull "
                           "check): re-approve before use" % name)
    perms = manifest.get("permissions") or []
    for p in perms:
        if _MCP_BROAD.search(str(p)):
            reasons.append("permission claims unrestricted scope: %s" % p)
    return reasons, hashes
