"""Harness engineering (1.0.82, inventory R5) — own-written
plan annotation, loop budgets and tool-adapter typing,
mirroring Harness.kt.

The pattern (Penguin Harness / Plannotator / Autoloop,
inventory A5/A16): a plan is an object the user can read,
annotate and approve BEFORE execution; a loop runs inside
explicit budgets (steps, time, data) and stops with an
honest named reason; tools are reached through adapters
with typed inputs/outputs so a malformed call fails at
the boundary, not mid-run.

Laws kept structural:
- Approval binds to a fingerprint of goal + steps +
  budget. Any annotation or edit after approval returns
  the plan to draft — executing an edited-but-unapproved
  plan is refused, never assumed.
- A budget stop is never "done": the stop report names
  which budget ran out, what completed, and what remains
  open. Completion is claimed only at zero open steps.
- Money/identity adapters require an explicit approval
  flag on the call itself; a plan approval alone does
  not authorise moving money or proving identity.
- No keys, no network, no personal data: pure functions
  over plain dicts, same plan format on host and phone.
"""
import copy
import hashlib
import json

SIDE_EFFECTS = ("read", "write", "money", "identity")
_TYPES = {"str": str, "int": int, "float": (int, float),
          "bool": bool, "list": list, "dict": dict}

# Hard ceilings: a budget may be smaller, never silently
# larger than these without the caller saying so in code.
MAX_STEPS = 200
MAX_SECONDS = 4 * 3600
MAX_DATA_BYTES = 200 * 1024 * 1024


def make_budget(max_steps=24, max_seconds=900,
                max_data_bytes=20 * 1024 * 1024):
    """Validated loop budget. Zero/negative/over-ceiling
    values are refused, not clamped silently."""
    for name, value, ceiling in (
            ("max_steps", max_steps, MAX_STEPS),
            ("max_seconds", max_seconds, MAX_SECONDS),
            ("max_data_bytes", max_data_bytes,
             MAX_DATA_BYTES)):
        if not isinstance(value, int) or isinstance(
                value, bool) or value <= 0:
            raise ValueError(
                f"{name} must be a positive integer")
        if value > ceiling:
            raise ValueError(
                f"{name} {value} over ceiling {ceiling}")
    return {"max_steps": max_steps,
            "max_seconds": max_seconds,
            "max_data_bytes": max_data_bytes,
            "spent_steps": 0, "spent_seconds": 0,
            "spent_data_bytes": 0}


def spend(budget, steps=0, seconds=0, data_bytes=0):
    """Charge the loop and judge. Returns a NEW budget
    plus verdict: continue, or stop naming every budget
    that is exhausted. Spending past a limit is recorded
    honestly (spent may exceed max), never hidden."""
    for name, value in (("steps", steps),
                        ("seconds", seconds),
                        ("data_bytes", data_bytes)):
        if value < 0:
            raise ValueError(f"{name} spend cannot be "
                             "negative")
    out = dict(budget)
    out["spent_steps"] += steps
    out["spent_seconds"] += seconds
    out["spent_data_bytes"] += data_bytes
    exhausted = []
    if out["spent_steps"] >= out["max_steps"]:
        exhausted.append("steps")
    if out["spent_seconds"] >= out["max_seconds"]:
        exhausted.append("time")
    if out["spent_data_bytes"] >= out["max_data_bytes"]:
        exhausted.append("data")
    remaining = {
        "steps": max(0, out["max_steps"]
                     - out["spent_steps"]),
        "seconds": max(0, out["max_seconds"]
                       - out["spent_seconds"]),
        "data_bytes": max(0, out["max_data_bytes"]
                          - out["spent_data_bytes"])}
    return {"budget": out, "continue": not exhausted,
            "exhausted": exhausted,
            "remaining": remaining,
            "stop_reason": (
                "loop budget exhausted: "
                + ", ".join(exhausted)
                if exhausted else None)}


def _fingerprint(plan):
    core = {"goal": plan["goal"],
            "steps": [s["title"]
                      for s in plan["steps"]],
            "budget": {k: plan["budget"][k] for k in
                       ("max_steps", "max_seconds",
                        "max_data_bytes")}}
    return hashlib.sha256(json.dumps(
        core, sort_keys=True).encode()).hexdigest()


def make_plan(goal, steps, budget=None):
    """Draft plan object for user annotation. Steps are
    titles (strings) or {title} dicts; empty plans and
    blank titles are refused."""
    goal = (goal or "").strip()
    if not goal:
        raise ValueError("plan goal must not be blank")
    titles = []
    for step in steps or []:
        title = (step if isinstance(step, str)
                 else step.get("title", "")).strip()
        if not title:
            raise ValueError("plan step title blank")
        titles.append(title)
    if not titles:
        raise ValueError("plan needs at least one step")
    plan = {"goal": goal, "status": "draft",
            "budget": budget or make_budget(),
            "steps": [{"id": i + 1, "title": t,
                       "status": "pending",
                       "annotations": []}
                      for i, t in enumerate(titles)],
            "approved_fingerprint": None}
    plan["fingerprint"] = _fingerprint(plan)
    return plan


def annotate(plan, step_id, note, author="user"):
    """Attach a user annotation. Annotating an approved
    plan returns it to draft: approval covered the plan
    as read, not the plan as later edited."""
    note = (note or "").strip()
    if not note:
        raise ValueError("annotation must not be blank")
    out = copy.deepcopy(plan)
    for step in out["steps"]:
        if step["id"] == step_id:
            step["annotations"].append(
                {"author": author, "note": note})
            if out["status"] == "approved":
                out["status"] = "draft"
                out["approved_fingerprint"] = None
            return out
    raise ValueError(f"no plan step with id {step_id}")


def approve(plan):
    """Approve the plan exactly as it stands."""
    out = copy.deepcopy(plan)
    out["fingerprint"] = _fingerprint(out)
    out["status"] = "approved"
    out["approved_fingerprint"] = out["fingerprint"]
    return out


def may_execute(plan):
    """Execution gate: approved AND fingerprint still
    matches the plan as it stands now."""
    if plan.get("status") != "approved":
        return {"ok": False,
                "reason": "plan is draft: user approval "
                          "required before execution"}
    if plan.get("approved_fingerprint") != _fingerprint(
            plan):
        return {"ok": False,
                "reason": "plan changed after approval: "
                          "re-approval required"}
    return {"ok": True, "reason": "approved plan, "
            "fingerprint matches"}


def render_plan(plan):
    """Chat-readable plan for annotation/approval."""
    b = plan["budget"]
    lines = [f"Plan ({plan['status']}): {plan['goal']}",
             f"Budget: {b['max_steps']} steps, "
             f"{b['max_seconds']}s, "
             f"{b['max_data_bytes']} data bytes"]
    for step in plan["steps"]:
        lines.append(f"{step['id']}. [{step['status']}] "
                     f"{step['title']}")
        for note in step["annotations"]:
            lines.append(f"   note ({note['author']}): "
                         f"{note['note']}")
    return "\n".join(lines)


def make_adapter(name, inputs, outputs,
                 side_effect="read"):
    """Typed tool adapter. inputs/outputs map field ->
    type name (str/int/float/bool/list/dict)."""
    if not (name or "").strip():
        raise ValueError("adapter name must not be blank")
    if side_effect not in SIDE_EFFECTS:
        raise ValueError("side_effect must be one of: "
                         + ", ".join(SIDE_EFFECTS))
    for label, fields in (("inputs", inputs),
                          ("outputs", outputs)):
        for field, type_name in (fields or {}).items():
            if type_name not in _TYPES:
                raise ValueError(
                    f"{label}.{field}: unknown type "
                    f"{type_name!r}")
    return {"name": name.strip(),
            "inputs": dict(inputs or {}),
            "outputs": dict(outputs or {}),
            "side_effect": side_effect}


def validate_call(adapter, args, approved=False):
    """Boundary check before a tool runs: every declared
    input present and typed, no undeclared inputs, and
    money/identity adapters need explicit approval."""
    args = args or {}
    problems = []
    for field, type_name in adapter["inputs"].items():
        if field not in args:
            problems.append(f"missing input: {field}")
        elif isinstance(args[field], bool) and \
                type_name != "bool":
            problems.append(
                f"input {field}: expected {type_name}")
        elif not isinstance(args[field],
                            _TYPES[type_name]):
            problems.append(
                f"input {field}: expected {type_name}")
    for field in args:
        if field not in adapter["inputs"]:
            problems.append(f"undeclared input: {field}")
    if adapter["side_effect"] in ("money", "identity") \
            and not approved:
        problems.append(
            f"{adapter['side_effect']} adapter "
            f"{adapter['name']} requires explicit "
            "approval on this call")
    return {"ok": not problems, "problems": problems}


def stop_report(plan, budget_verdict=None):
    """Honest stop wording. 'Done' only at zero open
    steps; otherwise names what remains and, when a
    budget stopped the loop, which budget ran out."""
    done = [s["title"] for s in plan["steps"]
            if s["status"] == "done"]
    open_steps = [s["title"] for s in plan["steps"]
                  if s["status"] != "done"]
    if not open_steps:
        return {"complete": True,
                "report": "All plan steps done: "
                          + "; ".join(done)}
    reason = ""
    if budget_verdict and budget_verdict.get(
            "stop_reason"):
        reason = budget_verdict["stop_reason"] + ". "
    return {"complete": False,
            "report": reason
            + f"Stopped with {len(open_steps)} step(s) "
              "still open: " + "; ".join(open_steps)
            + (". Completed: " + "; ".join(done)
               if done else ". Nothing completed yet.")}
