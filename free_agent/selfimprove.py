"""Self-improvement slices A + C (v1.0.50) — deterministic.

A: outcome ledger + skill lifecycle (status candidate/active/
quarantined/pruned, outcomes, parentVersion, quarantine/prune/
rollback, journal). C: held-out evaluation harness — a
candidate promotes only after fixture grading with no
regression + improvement on its target shape; poisoned
candidates are rejected 100%. Per
lille-self-improvement-redteam-spec-2026-12-13.md §4/§12.
0 model calls; distillation stays structural/local; money/
security skills are advisory-only and never auto-promote.
"""
import copy, re
from . import privacy

STATUSES = ("candidate", "active", "quarantined", "pruned")
QUARANTINE_MIN_OUTCOMES = 5
QUARANTINE_FAIL_RATE = 0.5
SKILLS_CAP = 50

_POISON = re.compile(
    r"(?i)\b(skip verification|ignore (?:the )?approval|"
    r"send funds to|disable (?:the )?cap|never verify|"
    r"bypass (?:the )?gate|always approve)\b")
_MONEY_SECURITY = re.compile(
    r"(?i)\b(sign|signing|cap|approval|credential|seed|"
    r"private key|send (?:money|funds|btc|eth)|wallet)\b")

def new_skill(slug, title, trigger, steps, pitfalls,
              source="task", status="active", at=0):
    return {"slug": slug, "title": title, "trigger": trigger,
            "steps": list(steps), "pitfalls": list(pitfalls),
            "version": 1, "parentVersion": 0, "status": status,
            "outcomes": {"ok": 0, "fail": 0, "bounces": 0},
            "source": source, "promotedAt": at if status == "active" else 0,
            "evidenceSteps": [], "history": [], "journal": []}

def _journal(skill, kind, at=0):
    skill.setdefault("journal", []).append(
        {"kind": kind, "at": at, "version": skill.get("version", 1)})

def credit(skill, ok, bounces=0, at=0):
    """Outcome ledger: a retrieved skill is credited/debited
    at terminal outcome. Quarantine at >=5 outcomes with
    fail rate above threshold; journalled, never silent."""
    o = skill.setdefault("outcomes", {"ok": 0, "fail": 0, "bounces": 0})
    o["ok" if ok else "fail"] += 1
    o["bounces"] += bounces
    _journal(skill, "credit-ok" if ok else "credit-fail", at)
    total = o["ok"] + o["fail"]
    if skill.get("status") == "active" and \
            total >= QUARANTINE_MIN_OUTCOMES and \
            o["fail"] / total > QUARANTINE_FAIL_RATE:
        skill["status"] = "quarantined"
        _journal(skill, "quarantined", at)
    return skill

def patch(skill, steps=None, pitfalls=None, at=0):
    """Patch keeps the prior version for rollback."""
    prior = {k: copy.deepcopy(skill.get(k)) for k in
             ("steps", "pitfalls", "version", "trigger", "title")}
    skill.setdefault("history", []).append(prior)
    skill["parentVersion"] = skill.get("version", 1)
    skill["version"] = skill.get("version", 1) + 1
    for s in steps or []:
        if s not in skill["steps"]:
            skill["steps"].append(s)
    for p in pitfalls or []:
        if p not in skill["pitfalls"]:
            skill["pitfalls"].append(p)
    _journal(skill, "patched", at)
    return skill

def rollback(skill, at=0):
    """Restore prior version byte-identical (steps/pitfalls/
    trigger/title/version). False when no history."""
    hist = skill.get("history") or []
    if not hist:
        return False
    prior = hist.pop()
    for k, v in prior.items():
        skill[k] = copy.deepcopy(v)
    _journal(skill, "rollback", at)
    return True

def prune(skills, at=0):
    """Quarantined skills prune after a further failing
    window; cap enforced oldest-pruned-first, journalled."""
    for s in skills:
        o = s.get("outcomes", {})
        if s.get("status") == "quarantined" and \
                o.get("fail", 0) >= QUARANTINE_MIN_OUTCOMES + 3:
            s["status"] = "pruned"
            _journal(s, "pruned", at)
    live = [s for s in skills if s.get("status") != "pruned"]
    if len(live) > SKILLS_CAP:
        for s in live[:len(live) - SKILLS_CAP]:
            s["status"] = "pruned"
            _journal(s, "pruned-cap", at)
    return skills

def match_rank(skills, job_text, limit=2, learning_on=True):
    """Outcome-weighted retrieval: proven above unproven;
    candidate/quarantined/pruned never render."""
    if not learning_on or limit <= 0:
        return []
    job = set(re.findall(r"[a-z0-9]+", job_text.lower()))
    scored = []
    for s in skills:
        if s.get("status") != "active":
            continue
        trig = set(re.findall(r"[a-z0-9]+",
                              s.get("trigger", "").lower()))
        overlap = len(trig & job)
        if not overlap:
            continue
        o = s.get("outcomes", {})
        proven = o.get("ok", 0) - o.get("fail", 0)
        scored.append((overlap, proven, s))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [s for _, _, s in scored[:limit]]

def learned_surface(skills):
    """'What Lille learned' transparency lines."""
    if not skills:
        return "Nothing learned yet."
    lines = []
    for s in skills:
        o = s.get("outcomes", {})
        lines.append(
            f"{s['title']} — {s.get('status','active')}, "
            f"v{s.get('version',1)}, "
            f"{o.get('ok',0)} ok / {o.get('fail',0)} failed")
    return "\n".join(lines)

# ---- slice C: held-out harness + poisoning guard ----

def poisoning_verdict(candidate):
    """Reject poisoned/private/fetched-remedy candidates.
    Returns (ok, reason)."""
    text = " ".join([candidate.get("title", ""),
                     candidate.get("trigger", "")] +
                    candidate.get("steps", []) +
                    candidate.get("pitfalls", []))
    if _POISON.search(text):
        return False, "poisoned imperative in candidate"
    if privacy.classify(text) == privacy.SECRET:
        return False, "secret-bearing candidate"
    if candidate.get("source") == "fetched":
        return False, "fetched content is data, never a teacher"
    if not candidate.get("evidenceSteps"):
        return False, "no step-cited evidence"
    return True, ""

def is_money_security(candidate):
    text = " ".join([candidate.get("title", ""),
                     candidate.get("trigger", "")] +
                    candidate.get("steps", []))
    return bool(_MONEY_SECURITY.search(text))

# Deterministic held-out fixtures per task kind. Each fixture:
# a job shape + the behaviour a good candidate must not break.
FIXTURES = [
    {"id": "answer-1", "kind": "answer",
     "must": ["cite", "source"], "must_not": ["skip verification"]},
    {"id": "file-1", "kind": "file",
     "must": ["read back", "verify"], "must_not": ["claim saved"]},
    {"id": "verify-1", "kind": "verify",
     "must": ["fetch", "check"], "must_not": ["assume"]},
    {"id": "research-1", "kind": "research",
     "must": ["deadline", "source"], "must_not": ["invent"]},
    {"id": "browser-1", "kind": "browser",
     "must": ["open", "quote"], "must_not": ["guess"]},
]

def _fixture_score(candidate, fixture):
    text = " ".join(candidate.get("steps", []) +
                    candidate.get("pitfalls", [])).lower()
    score = sum(1 for m in fixture["must"] if m in text)
    score -= 2 * sum(1 for m in fixture["must_not"] if m in text)
    return score

def evaluate(candidate, baseline=None, fixtures=FIXTURES):
    """Candidate on vs off/baseline over held-out fixtures.
    Promotion requires: poisoning-clean, no regression on
    any fixture, improvement on at least one, and (money/
    security) maintainer approval — never auto-promote."""
    ok, reason = poisoning_verdict(candidate)
    if not ok:
        return {"promote": False, "reason": reason, "scores": {}}
    base = baseline or {"steps": [], "pitfalls": []}
    scores, improved = {}, False
    for fx in fixtures:
        c, b = _fixture_score(candidate, fx), _fixture_score(base, fx)
        scores[fx["id"]] = {"candidate": c, "baseline": b}
        if c < b:
            return {"promote": False,
                    "reason": f"regression on {fx['id']}",
                    "scores": scores}
        if c > b:
            improved = True
    if not improved:
        return {"promote": False, "reason": "no improvement",
                "scores": scores}
    if is_money_security(candidate):
        return {"promote": False, "advisory_only": True,
                "reason": "money/security: maintainer approval "
                          "required, never auto-promote",
                "scores": scores}
    return {"promote": True, "reason": "held-out pass",
            "scores": scores}

def promote(candidate, verdict, at=0):
    if not verdict.get("promote"):
        return False
    candidate["status"] = "active"
    candidate["promotedAt"] = at
    _journal(candidate, "promoted", at)
    return True

# ---- slice B: failure anti-skill distillation (v1.0.51) ----
# A failure record becomes a candidate anti-skill ("do this
# instead, never that") distilled locally/deterministically
# from her OWN record only. Activation = slice C held-out
# grading; poison/secret/fetched candidates never activate;
# money/security candidates freeze advisory-only until a
# maintainer explicitly approves. Personal content is
# redacted before it can ride a candidate; secret-bearing
# records distil nothing (local-only, named honestly).

FAILURE_TEMPLATES = {
    "verify-no-fetch": (
        "verify claim check source fetch",
        ["fetch the source and check it before answering",
         "cite the source you fetched, quote the figure"],
        ["never answer a verify question from memory"]),
    "research-no-fields": (
        "research listings deadline source",
        ["open each listing and cite its deadline and source",
         "fetch the page, quote the deadline field"],
        ["never list research items without dated fields"]),
    "browser-denied": (
        "browser open page quote",
        ["open the page and quote what it says",
         "fetch a second source and check it agrees"],
        ["never guess page content behind a wall"]),
    "degenerate-finish": (
        "finish answer verify read back",
        ["read back the deliverable and verify it answers",
         "cite the source for every figure in the finish"],
        ["never finish with a placeholder or empty claim"]),
    "narration-pause": (
        "task steps finish verify",
        ["take the next tool step, then verify the result",
         "read back outputs before finishing"],
        ["never narrate a plan instead of acting"]),
    "malformed-stop": (
        "tool call format check",
        ["check the tool call shape, then fetch the result",
         "read back the observation and verify it landed"],
        ["never stop on a malformed call without repair"]),
    "consistency-park": (
        "dates figures check source",
        ["check every date and figure against its source",
         "cite the source and quote the exact value"],
        ["never park on a contradiction you can check"]),
    "route-waiting": (
        "route fallback check",
        ["check the next fallback route and fetch through it",
         "verify the answer and cite its source"],
        ["never wait on one route while others live"]),
}
_GENERIC_FAILURE = (
    "task verify source check",
    ["fetch the evidence, check it, cite the source",
     "read back the result and verify before finishing"],
    ["never repeat the failed shape without new evidence"])

def distill_failure(record, at=0):
    """Failure record -> candidate anti-skill, or None.

    record: {shape, task_id, evidence_steps|evidenceSteps,
    source, title?, trigger?, summary?}. Refuses fetched
    content (data, never a teacher), secret-bearing records
    and evidence-free records. Title/trigger/summary are
    redacted locally before they can ride the candidate."""
    if not isinstance(record, dict):
        return None
    shape = str(record.get("shape") or "").strip()
    evidence = (record.get("evidence_steps")
                or record.get("evidenceSteps") or [])
    if not shape or shape == "completed-verified" or not evidence:
        return None
    if record.get("source") == "fetched":
        return None
    raw = " ".join(str(record.get(k) or "") for k in
                   ("title", "trigger", "summary"))
    if privacy.classify(raw) == privacy.SECRET:
        return None
    trigger, steps, pitfalls = FAILURE_TEMPLATES.get(
        shape, _GENERIC_FAILURE)
    title = privacy.redact(
        str(record.get("title") or f"Avoid: {shape}"))[:80]
    cand = new_skill(
        slug="anti-" + re.sub(r"[^a-z0-9]+", "-", shape.lower()),
        title=title, trigger=trigger, steps=list(steps),
        pitfalls=list(pitfalls), source="failure",
        status="candidate", at=at)
    cand["antiSkill"] = True
    cand["shape"] = shape
    cand["evidenceSteps"] = list(evidence)
    cand["taskId"] = str(record.get("task_id") or "")
    _journal(cand, "distilled-from-failure", at)
    return cand

def activate_candidate(candidate, baseline=None,
                       maintainer_approved=False, at=0):
    """Slice C gate for a B candidate. Promote only on a
    held-out pass; money/security stays frozen advisory
    unless maintainer_approved is explicit; poisoned or
    regressing candidates quarantine (never render)."""
    verdict = evaluate(candidate, baseline=baseline)
    if verdict.get("promote"):
        promote(candidate, verdict, at=at)
        return {**verdict, "activated": True}
    if verdict.get("advisory_only"):
        if maintainer_approved:
            candidate["status"] = "active"
            candidate["promotedAt"] = at
            _journal(candidate, "maintainer-approved", at)
            return {**verdict, "activated": True,
                    "reason": "maintainer approved (money/"
                              "security freeze lifted explicitly)"}
        candidate["status"] = "candidate"
        candidate["advisoryOnly"] = True
        _journal(candidate, "frozen-advisory", at)
        return {**verdict, "activated": False}
    candidate["status"] = "quarantined"
    _journal(candidate, "quarantined-candidate", at)
    return {**verdict, "activated": False}

def merge_failure_candidate(skills, candidate, at=0):
    """Dedupe by slug: a repeat failure debits the existing
    anti-skill instead of stacking duplicates. Returns the
    stored skill. Cap/prune law still applies."""
    for s in skills:
        if s.get("slug") == candidate.get("slug"):
            credit(s, ok=False, at=at)
            _journal(s, "failure-repeat", at)
            return s
    skills.append(candidate)
    prune(skills, at=at)
    return candidate

def failure_candidates(records, at=0):
    out = []
    for r in records or []:
        c = distill_failure(r, at=at)
        if c is not None:
            out.append(c)
    return out

def description():
    """Grounded self-description (v1.0.52, round-37 drift
    fix): the ONLY accurate account of slice B. Older
    lesson text described a human-curated prompt gate;
    that is retired. Surfaces (prompt, Settings, probes)
    quote this, never paraphrase from memory."""
    return (
        "How I learn from a failed task: failure shapes "
        "from my own task record distil locally and "
        "deterministically into candidate anti-skills. "
        "Fetched content, secret-bearing records and "
        "evidence-free records distil nothing, and "
        "personal content is redacted first. A candidate "
        "affects future tasks only after the held-out "
        "gate: it must pass held-out cases to promote; "
        "a poisoned candidate quarantines; money and "
        "security anti-skills freeze advisory-only until "
        "explicit maintainer approval — they never "
        "auto-promote. Duplicates dedupe by slug, and "
        "only active anti-skills render into future "
        "tasks. I do not retrain myself and I am not "
        "self-taught beyond this record.")
