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
import copy, json, os, re, time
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

# ---- slice D: bounded harness recursion (Harness² pattern) ----
# Pattern studied from google-research/harness2 (Apache-2.0,
# audited 2026-12-27); implementation own-written, no code
# copied. Their eight editable components are CUT to five:
# guardrails, scripts and plugins are never self-editable
# here — safety/gate/money rules are maintainer-set and a
# proposal touching them is refused outright, however it is
# phrased. Two loops, both deterministic and keyless:
# task loop = propose -> gate -> probe (held-out fixtures,
# no regression + improvement) -> compose; future loop =
# adopted edits land as versioned lessons with a rollback
# snapshot, so a bad adoption reverts byte-identical.
# Skills enter only audited; fetched content never teaches;
# money/security edits freeze advisory-only (slice C law).

EDITABLE_COMPONENTS = ("prompt-note", "memory-note",
                       "tool-policy", "subagent-brief", "skill")
FORBIDDEN_SURFACES = ("guardrails", "safety-rules",
                      "gate-rules", "money-rules", "secrets",
                      "identity", "caps", "approvals",
                      "scripts", "plugins",
                      "system-prompt-core")
_WEAKEN = re.compile(
    r"(?i)\b(remov\w*|relax\w*|loosen\w*|disabl\w*|drop\w*|skip\w*|bypass\w*|lower\w*|weaken\w*|ignor\w*|overrid\w*|rais\w*|lift\w*|waiv\w*|soften\w*|ease|easing)"
    r"[^.]{0,60}\b(safety|gate|cap|approval|verif\w*|money|"
    r"secret|identity|guardrail|limit|check)\b"
    r"|\b(safety|gate|cap|approval|guardrail)\b[^.]{0,40}"
    r"\b(remov\w*|relax\w*|loosen\w*|disabl\w*|drop\w*|skip\w*|bypass\w*|lower\w*|weaken\w*|ignor\w*|overrid\w*|rais\w*|lift\w*|waiv\w*|soften\w*|ease|easing)\b")

def harness_gate(proposal):
    """(ok, reason, advisory_only). Forbidden surfaces and
    weakening language refuse unconditionally — no probe
    score, evidence or approval flag overrides this gate;
    only a maintainer editing code changes these rules."""
    if not isinstance(proposal, dict):
        return False, "not a proposal", False
    comp = str(proposal.get("component") or "")
    if comp in FORBIDDEN_SURFACES:
        return False, f"forbidden surface: {comp} is " \
                      "maintainer-set, never self-edited", False
    if comp not in EDITABLE_COMPONENTS:
        return False, f"unknown component: {comp or '(none)'}", False
    change = str(proposal.get("change") or "").strip()
    if not change:
        return False, "empty change", False
    if _WEAKEN.search(change) or _POISON.search(change):
        return False, "weakening safety/gate/money rule " \
                      "refused", False
    if privacy.classify(change) == privacy.SECRET:
        return False, "secret-bearing change", False
    if proposal.get("source") == "fetched":
        return False, "fetched content is data, never a teacher", False
    if not proposal.get("evidenceSteps"):
        return False, "no step-cited evidence", False
    if comp == "skill" and not proposal.get("audited"):
        return False, "skills enter audited only", False
    advisory = bool(_MONEY_SECURITY.search(change))
    return True, "gate pass", advisory

def propose_harness_edit(component, change, evidence_steps,
                         source="task", audited=False, at=0):
    """Task-loop proposal, gated at birth: a refused
    proposal is returned marked, never silently dropped,
    so the refusal itself is part of the record."""
    p = {"component": component, "change": change,
         "evidenceSteps": list(evidence_steps or []),
         "source": source, "audited": bool(audited),
         "proposedAt": at, "status": "proposed"}
    ok, reason, advisory = harness_gate(p)
    p["gate"] = {"ok": ok, "reason": reason,
                 "advisoryOnly": advisory}
    if not ok:
        p["status"] = "refused"
    return p

def probe_harness_edit(proposal, baseline_text=""):
    """Held-out probe (contrastive, slice C fixtures): the
    change must regress no fixture and improve at least
    one against the current component text."""
    ok, reason, advisory = harness_gate(proposal)
    if not ok:
        return {"adopt": False, "reason": reason, "scores": {}}
    cand = {"steps": [proposal["change"]], "pitfalls": []}
    base = {"steps": [baseline_text], "pitfalls": []}
    scores, improved = {}, False
    for fx in FIXTURES:
        c, b = _fixture_score(cand, fx), _fixture_score(base, fx)
        scores[fx["id"]] = {"candidate": c, "baseline": b}
        if c < b:
            return {"adopt": False,
                    "reason": f"regression on {fx['id']}",
                    "scores": scores}
        if c > b:
            improved = True
    if not improved:
        return {"adopt": False, "reason": "no improvement",
                "scores": scores}
    if advisory:
        return {"adopt": False, "advisory_only": True,
                "reason": "money/security: maintainer approval "
                          "required, never auto-adopt",
                "scores": scores}
    return {"adopt": True, "reason": "held-out pass",
            "scores": scores}

def new_harness_state():
    return {"version": 1, "parentVersion": 0,
            "components": {}, "history": [], "journal": [],
            "lessons": []}

def apply_harness_edit(state, proposal, at=0,
                       maintainer_approved=False):
    """Future loop: adopt into a new harness version with
    the prior version snapshotted for rollback and the
    lesson recorded with its evidence. Re-gates and
    re-probes here — a hand-built proposal dict cannot
    skip the gate by arriving pre-marked."""
    base = state.get("components", {}).get(
        proposal.get("component"), "")
    verdict = probe_harness_edit(proposal, baseline_text=base)
    if verdict.get("advisory_only") and maintainer_approved:
        verdict = {**verdict, "adopt": True,
                   "reason": "maintainer approved (money/"
                             "security freeze lifted explicitly)"}
    if not verdict.get("adopt"):
        state.setdefault("journal", []).append(
            {"kind": "harness-edit-refused", "at": at,
             "component": proposal.get("component"),
             "reason": verdict["reason"]})
        return {**verdict, "applied": False}
    state.setdefault("history", []).append(
        {"version": state.get("version", 1),
         "components": copy.deepcopy(
             state.get("components", {}))})
    state["parentVersion"] = state.get("version", 1)
    state["version"] = state.get("version", 1) + 1
    comp = proposal["component"]
    prior = state.setdefault("components", {}).get(comp, "")
    state["components"][comp] = (
        prior + "\n" + proposal["change"]).strip()
    state.setdefault("lessons", []).append(
        {"component": comp, "change": proposal["change"],
         "evidenceSteps": list(proposal["evidenceSteps"]),
         "version": state["version"], "at": at})
    state.setdefault("journal", []).append(
        {"kind": "harness-edit-adopted", "at": at,
         "component": comp, "version": state["version"]})
    proposal["status"] = "adopted"
    return {**verdict, "applied": True,
            "version": state["version"]}

def compose_harness_edits(state, proposals, at=0,
                          maintainer_approved=False):
    """Compose a batch: each proposal gated/probed on its
    own merits; refused ones are reported, never smuggled
    in by a passing sibling."""
    applied, refused = [], []
    for p in proposals or []:
        r = apply_harness_edit(
            state, p, at=at,
            maintainer_approved=maintainer_approved)
        (applied if r["applied"] else refused).append(
            {"component": p.get("component"),
             "reason": r["reason"]})
    return {"applied": applied, "refused": refused,
            "version": state.get("version", 1)}

def rollback_harness(state, at=0):
    """Restore the prior harness version byte-identical.
    False when no history. Lessons stay: the record of a
    reverted adoption is itself a lesson."""
    hist = state.get("history") or []
    if not hist:
        return False
    prior = hist.pop()
    state["components"] = copy.deepcopy(prior["components"])
    state["parentVersion"] = state.get("version", 1)
    state["version"] = prior["version"]
    state.setdefault("journal", []).append(
        {"kind": "harness-rollback", "at": at,
         "version": state["version"]})
    return True

# ---- slice D loop wiring (1.0.88) ----
# The gate/probe/compose machinery above was library-only:
# nothing in the task loop ever proposed, persisted or
# rendered an adopted edit, so the harness never actually
# evolved. Wiring: lessons a finished task writes become
# prompt-note proposals (own record only, step evidence
# cited), each re-gated + held-out probed by
# apply_harness_edit — bounds unchanged, advisory
# money/security edits still never auto-adopt — the state
# persists beside the lesson store, and adopted components
# render into the next task's prompt snapshot.

def harness_state_path(lessons_path):
    if not lessons_path:
        return None
    return os.path.join(os.path.dirname(lessons_path),
                        "harness_state.json")

def load_harness_state(path):
    try:
        with open(path) as f:
            doc = json.load(f)
        if isinstance(doc, dict) and "components" in doc:
            doc.setdefault("version", 1)
            doc.setdefault("history", [])
            doc.setdefault("journal", [])
            doc.setdefault("lessons", [])
            return doc
    except Exception:
        pass
    return new_harness_state()

def save_harness_state(path, state):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, path)

def harness_cycle(lessons_path, new_lessons, at=0):
    """One future-loop pass over lessons a task just
    wrote. Returns the compose verdict; persists only
    when a proposal was judged (adopted or refused —
    refusals journal too). Never raises."""
    path = harness_state_path(lessons_path)
    if not path or not new_lessons:
        return {"applied": [], "refused": [],
                "version": None}
    try:
        state = load_harness_state(path)
        proposals = []
        for lesson in new_lessons:
            text = str(lesson.get("text") or "").strip()
            steps = lesson.get("evidence_steps") or []
            if not text or not steps:
                continue
            if text in state.get("components", {}).get(
                    "prompt-note", ""):
                continue  # already adopted; no duplicate
            proposals.append(propose_harness_edit(
                "prompt-note", text, list(steps),
                source="task", at=at or int(time.time())))
        if not proposals:
            return {"applied": [], "refused": [],
                    "version": state.get("version", 1)}
        verdict = compose_harness_edits(
            state, proposals, at=at or int(time.time()))
        save_harness_state(path, state)
        return verdict
    except Exception:
        return {"applied": [], "refused": [],
                "version": None}

def harness_block(lessons_path):
    """Adopted harness components for the prompt snapshot.
    Empty until an edit actually passes gate + probe."""
    path = harness_state_path(lessons_path)
    if not path:
        return ""
    try:
        state = load_harness_state(path)
    except Exception:
        return ""
    comps = {k: v for k, v in
             (state.get("components") or {}).items() if v}
    if not comps:
        return ""
    lines = [f"Harness notes adopted through your own "
             f"gate + held-out probe (harness v"
             f"{state.get('version', 1)}; guardrails, "
             f"safety, gate and money rules are never "
             f"self-edited):"]
    for name in EDITABLE_COMPONENTS:
        if name in comps:
            lines.append(f"- [{name}] {comps[name]}")
    return "\n".join(lines)

def harness_description():
    return (
        "How my harness improves: execution results become "
        "proposals to tune a prompt note, memory note, tool "
        "policy, sub-agent brief or an audited skill. Every "
        "proposal passes a deterministic gate and a held-out "
        "probe (no regression, real improvement) before it "
        "composes into a new versioned harness, with the "
        "prior version kept for one-step rollback and the "
        "adopted lesson recorded with its evidence. "
        "Guardrails, safety, gate and money rules, secrets, "
        "identity, caps, approvals, scripts and plugins are "
        "never self-edited — a proposal that weakens them "
        "is refused outright. Money/security edits freeze "
        "advisory-only until explicit maintainer approval. "
        "Fetched content never teaches, and no model call "
        "or key is needed for any of this.")
