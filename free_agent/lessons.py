"""Recursive learning loop (v1.0.17) — lessons she writes
herself from her own record, verified against outcomes.

Ethuram's directive (2026-11-28): after every task she
reflects on what happened and writes a lesson into her
tiered memory — from her own record only, every lesson
citing its task + step evidence, no invented lessons.
Lessons ride the memory snapshot into future task prompts
and her backup; and the lesson set self-corrects against
outcomes: a lesson is proven only after a STREAK of
same-shape successes (v1.0.23 — one recovery proved
nothing; round 8 flipped 29 lessons on single events
while their shapes recurred in the same round), a repeat
of the same failure escalates/rewrites it and resets the
streak, a lesson contradicted by outcomes is deleted.

Design (all deterministic — no model call in the loop):
- SHAPES are the failure taxonomy the battery rounds
  established (narration-pause, degenerate-finish,
  verify-no-fetch, research-no-fields, browser-denied,
  malformed-stop, consistency-park, route-waiting) plus
  the success shape (completed-verified) that VERIFIES
  lessons but never writes one. A shape is detected from
  the run's own trace — its step kinds and the loop's own
  rejection verdicts — never from the task's wording.
- A lesson's text is composed from a per-shape template
  plus the evidence it cites (task id, step numbers,
  quoted step text). The validator drops any lesson whose
  cited steps do not exist in the trace or whose quotes
  do not appear in it: a lesson can only say what the
  record shows.
- Verification keys on the same shapes: a later task's
  outcome shape and its TRIGGER set (the situations the
  run actually exhibited — e.g. a browser open that was
  authorised, a malformed call that was repaired). A
  lesson is PROVEN only when its failure shape stays
  ABSENT across a streak of tasks where its trigger
  situation arose and the task completed — PROOF_STREAK
  in a row for an unproven lesson, ESCALATED_PROOF_STREAK
  for an escalated one (a lesson that already failed
  twice must re-earn its proof over a longer clean run);
  a single same-shape success only advances the streak.
  ESCALATED when the same failure shape repeats
  (rewritten after two repeats) — and the repeat resets
  the streak to zero, so a proof never survives its own
  round; DELETED when the same failure shape repeats but
  the lesson's PREMISE does not hold on the new record —
  the diagnosis was wrong, so the lesson goes, with the
  deletion journalled.
- The store is one JSON document (lessons + journal) at
  the host's FREEAGENT_HOME (shared across tasks, like
  her vault — a per-task workspace would fragment the
  lessons so no task ever saw another's). The snapshot
  block renders the active lessons for the task prompt;
  the loop freezes it at task start, as the device does
  with its memory snapshot.
- study_grades() is the first study material: it reads
  the graded battery reports and extracts lessons from
  THEIR structured parts — the fix-list items and the
  scorecard rows — quoting the grades' own words. An item
  that maps to no failure shape is skipped, not forced
  into a lesson: the study reports what it skipped.
"""
import hashlib
import json
import os
import re
import time

# ---------- the shape taxonomy ----------

SHAPES = (
    "narration-pause",
    "degenerate-finish",
    "verify-no-fetch",
    "research-no-fields",
    "browser-denied",
    "malformed-stop",
    "consistency-park",
    "route-waiting",
    "completed-verified",
)

# Failure shapes only — a success verifies lessons, it
# never writes one.
FAILURE_SHAPES = tuple(s for s in SHAPES
                       if s != "completed-verified")

STATUSES = ("unproven", "proven", "escalated", "deleted")

# (v1.0.23, battery fix 7) How many consecutive
# same-shape successes — the lesson's trigger situation
# arose and the task completed, with the failure shape
# absent — prove a lesson. One recovery proved nothing:
# round 8 flipped 29 lessons on single events while
# their shapes recurred in the same round, emptying the
# escalated column (14→0). An escalated lesson must
# re-earn its proof over a longer clean run than an
# unproven one — it already failed twice.
PROOF_STREAK = 3
ESCALATED_PROOF_STREAK = 5

MAX_LESSONS = 200
SNAPSHOT_MAX_LESSONS = 8
# 2400 chars: with each line truncated to 220 chars of
# lesson text, 8 lines run to ~2300 — the two caps are
# consistent. (1800 bound the block at ~6 lines, so the
# 8-lesson cap was unreachable and the newest learning
# never rode.)
SNAPSHOT_MAX_CHARS = 2400
# One lesson's line is capped: an escalated lesson's
# text grows with every repeat appended, and without a
# per-line cap two bloated lessons crowd every other
# lesson out of the snapshot entirely.
SNAPSHOT_LINE_CHARS = 220


def _truncate(text, limit):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0] or text[:limit]
    return cut + "…"

# A listed item in a finish summary: a markdown heading
# or a bold-led list entry. Mirrors loop._listed_items'
# shapes (the two regexes are the same definition, kept
# here so this module stays free of a loop import).
_ITEM_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.M)
_ITEM_BOLD_RE = re.compile(
    r"^\s*(?:[-*+]|\d+[.)])\s+\*\*(.+?)\*\*", re.M)

_URL_RE = re.compile(r"https?://[^\s)\]<>\"']+")
_BARE_DOMAIN_RE = re.compile(
    r"\b(?:[a-z0-9-]+\.)+(?:com|org|net|io|ai|dev|app|co|cc|gg|me|so|to|fm|tv|xyz|site|online)\b")


def default_path():
    """The shared lesson store: host-scoped, like the
    vault — every task on this host reads and writes the
    same lessons, so a lesson learned in one task rides
    into the next task's prompt."""
    home = os.environ.get(
        "FREEAGENT_HOME", os.path.expanduser("~/.freeagent"))
    return os.path.join(home, "lessons.json")


def _norm(text):
    return " ".join((text or "").split())


_ITEM_LINK_RE = re.compile(
    r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[^\]]*\]\s*)?"
    r"(.+?)\s+https?://\S+",
    re.M)


def _listed_items(summary):
    found = []
    for m in _ITEM_HEADING_RE.finditer(summary or ""):
        found.append((m.start(), m.group(1)))
    for m in _ITEM_BOLD_RE.finditer(summary or ""):
        found.append((m.start(), m.group(1)))
    # Link-carrying list lines are items too (loop
    # _find_items, round 5): a report item names its
    # source, so "- [source] Name — https://…" counts
    # even with no bold or heading markup.
    for m in _ITEM_LINK_RE.finditer(summary or ""):
        found.append((m.start(), m.group(1)))
    out = []
    for _, title in sorted(found):
        title = " ".join(title.split()).strip(" :—-")
        title = re.sub(r"^\d+[.)]\s*", "", title)
        title = title.replace("**", "").replace("__", "")
        title = " ".join(title.split()).strip(" :—-")
        if title and title not in out:
            out.append(title)
    return out


_DATE_RE = re.compile(
    r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}\s+"
    r"(?:january|february|march|april|may|june|july|august|"
    r"september|october|november|december)\s+\d{4}\b|\b"
    r"(?:january|february|march|april|may|june|july|august|"
    r"september|october|november|december)\s+\d{1,2},?\s+"
    r"\d{4}\b",
    re.I)
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
_URL_RE = re.compile(r"https?://\S+")


def _research_fields_landed(summary, task_text=""):
    """Every listed item carries its field in its own
    segment — a date when the task demands one (a
    deadline), else a date or a figure. A link inside
    the segment is an address, not the field. Judged
    on the segment text alone (this module has no
    fetched corpus): a field present in the words is
    the shape a landed research finish has; grounding
    against the corpus is the loop's finish gate, not
    this trigger's job."""
    items = _listed_items(summary or "")
    if not items:
        return False
    needs_date = any(k in (task_text or "").lower()
                     for k in ("deadline", "what time",
                               "what date", "when"))
    text = summary or ""
    positions = []
    pos = 0
    for title in items:
        idx = text.find(title, pos)
        if idx < 0:
            return False
        positions.append((idx, title))
        pos = idx + len(title)
    for i, (start, title) in enumerate(positions):
        if i + 1 < len(positions):
            nl = text.rfind("\n", 0, positions[i + 1][0])
            end = nl + 1 if nl >= 0 else positions[i + 1][0]
        else:
            end = len(text)
        body = _URL_RE.sub("", text[start:end][len(title):])
        if _DATE_RE.search(body):
            continue
        if not needs_date and _NUMBER_RE.search(body):
            continue
        return False
    return True


def _trace_text(steps, summary=""):
    parts = [summary or ""]
    for s in steps or []:
        parts.append(s.get("result_summary") or "")
        parts.append(s.get("args_summary") or "")
    return "\n".join(parts)


# ---------- classification: shapes + triggers ----------

def _steps_of(steps, kind=None, tool=None):
    out = []
    for s in steps or []:
        if kind is not None and s.get("kind") != kind:
            continue
        if tool is not None and s.get("tool") != tool:
            continue
        out.append(s)
    return out


def _has_rejection(steps, *needles):
    """A finish-rejected/refused step whose verdict names
    the given words — the loop's own verdict, read back
    from the record."""
    for s in steps or []:
        if s.get("kind") in ("finish-rejected", "finish-refused"):
            low = (s.get("result_summary") or "").lower()
            if all(n in low for n in needles):
                return s
    return None


def detect_shapes(steps, status, summary=""):
    """The failure shapes this trace exhibits, in priority
    order, each with its evidence (step numbers + quotes).
    A success exhibits no failure shape."""
    out = []
    if status == "done":
        return out
    rejected = _steps_of(steps, kind="finish-rejected")
    refused = _steps_of(steps, kind="finish-refused")
    if _has_rejection(steps, "contradict"):
        s = _has_rejection(steps, "contradict")
        out.append(("consistency-park", [s["n"]],
                    [_norm(s.get("result_summary"))[:200]]))
    if _has_rejection(steps, "degenerate"):
        s = _has_rejection(steps, "degenerate")
        out.append(("degenerate-finish", [s["n"]],
                    [_norm(s.get("result_summary"))[:200]]))
    if _has_rejection(steps, "canonical source"):
        s = _has_rejection(steps, "canonical source")
        out.append(("verify-no-fetch", [s["n"]],
                    [_norm(s.get("result_summary"))[:200]]))
    if _has_rejection(steps, "deadline or figure"):
        s = _has_rejection(steps, "deadline or figure")
        out.append(("research-no-fields", [s["n"]],
                    [_norm(s.get("result_summary"))[:200]]))
    denied = []
    for s in steps or []:
        if s.get("tool") not in ("browser_open", "browser_read"):
            continue
        rs = s.get("result_summary") or ""
        if s.get("kind") == "sentinel-denied":
            denied.append(s)
        elif s.get("kind") == "tool" and rs.startswith("error: domain") \
                and "allowlist" in rs:
            denied.append(s)
    if denied:
        out.append(("browser-denied",
                    [s["n"] for s in denied],
                    [_norm(denied[0].get("result_summary"))[:200]]))
    if status == "error" and "malformed" in (summary or "").lower():
        malformed = _steps_of(steps, kind="malformed")
        out.append(("malformed-stop",
                    [s["n"] for s in malformed],
                    [_norm(summary)[:200]]))
    text_steps = _steps_of(steps, kind="text")
    tool_steps = _steps_of(steps, kind="tool")
    if len(text_steps) >= 3 and not tool_steps:
        # The evidence quotes are the run's own plain-text
        # step summaries — the validator requires quotes
        # that actually appear in the trace.
        out.append(("narration-pause",
                    [s["n"] for s in text_steps],
                    [_norm(s.get("result_summary"))[:200]
                     for s in text_steps[:2]]))
    if status in ("waiting_route", "waiting_network"):
        out.append(("route-waiting", [s["n"] for s in steps or []],
                    [_norm(summary)[:200]] if summary else ["waiting"]))
    if not out and status in ("stopped", "error"):
        out.append(("stopped-other",
                    [s["n"] for s in steps or []],
                    [_norm(summary)[:200]]))
    return out


def compute_triggers(steps, status, summary="", task_text="",
                     route_events=None):
    """The situations this trace actually exhibited — the
    keys verification matches lessons against. A trigger
    names a situation, not an outcome: a browser open
    that was AUTHORISED, a malformed call that was
    REPAIRED, a degenerate finish that was ATTEMPTED and
    then corrected. Only a trigger's presence in a later
    COMPLETED task proves the lesson for its shape."""
    triggers = set()
    tool_steps = _steps_of(steps, kind="tool")
    text_steps = _steps_of(steps, kind="text")
    # Plain-text narration while no tool had run yet —
    # and, the round-5 correction, RECOVERED into a tool
    # call afterwards: a completion that only narrated
    # and then closed on a false finish (format-a: six
    # plain-text replies, zero tool steps, completed) is
    # not a narration recovery, and must not prove the
    # narration lesson. The old trigger fired on the
    # narration alone, so a fabricated completion proved
    # a lesson the run had just repeated.
    for s in text_steps:
        tool_before = sum(1 for t in tool_steps if t["n"] < s["n"])
        if tool_before == 0:
            tool_after = [t for t in tool_steps if t["n"] > s["n"]]
            if tool_after:
                triggers.add("plain-text-no-call")
            break
    if _has_rejection(steps, "degenerate"):
        triggers.add("degenerate-attempt")
    # A canonical fetch actually happened: a browser_open
    # step naming one of her canonical SOURCES (the URL
    # itself, not just its host — the round-5 correction:
    # verify-a opened github.com/townsvilledh/lille, a
    # canonical host with a wrong repo, and the old
    # host-only match would have counted it as a fetch
    # of the version source).
    try:
        from . import selffacts
        canonical = list(selffacts.CANONICAL_URLS)
    except Exception:
        canonical = []
    for s in tool_steps:
        if s.get("tool") != "browser_open":
            continue
        args = s.get("args_summary") or ""
        if any(u in args for u in canonical):
            triggers.add("canonical-fetch")
            break
    # A research finish landed with its items intact:
    # every listed item carries its field in its own
    # segment (a date when the task demands one, else a
    # date or a figure) — the round-5 correction: the
    # old trigger fired on any completed task that
    # listed items at all, so a finish listing items
    # with zero deadlines would have proved the
    # research lesson it had just repeated.
    if status == "done" and _listed_items(summary):
        if _research_fields_landed(summary, task_text):
            triggers.add("research-fields-landed")
    # A browser open that executed (not denied).
    for s in tool_steps:
        if s.get("tool") == "browser_open" and not (
                s.get("result_summary") or "").startswith("error:"):
            triggers.add("browser-authorised")
            break
    # A malformed call that was REPAIRED: the repair
    # step's own record, not any repair — the round-5
    # correction: the old trigger fired on ANY step of
    # kind "repair", and the narration repair (a
    # plain-text re-ask, no malformed call anywhere)
    # proved the malformed-stop lesson in format-a.
    if any(s.get("kind") == "repair"
           and "repaired tool call accepted"
           in (s.get("result_summary") or "")
           for s in steps or []):
        triggers.add("malformed-repaired")
    if _has_rejection(steps, "contradict") and status == "done":
        triggers.add("contradiction-bounced-then-landed")
    # A wait that ended in a completion: the route
    # recovered (a 429/cooldown in the audit, then done).
    if status == "done" and route_events:
        if any("429" in str(e.get("outcome", ""))
               or "cooldown" in str(e.get("outcome", ""))
               for e in route_events):
            triggers.add("route-recovered")
    return triggers


# The trigger whose presence in a later COMPLETED task
# proves a lesson of each shape.
PROOF_TRIGGER = {
    "narration-pause": "plain-text-no-call",
    "degenerate-finish": "degenerate-attempt",
    "verify-no-fetch": "canonical-fetch",
    "research-no-fields": "research-fields-landed",
    "browser-denied": "browser-authorised",
    "malformed-stop": "malformed-repaired",
    "consistency-park": "contradiction-bounced-then-landed",
    "route-waiting": "route-recovered",
}


def premise_holds(shape, steps, status, summary=""):
    """The lesson's diagnosis, checked against a NEW
    record that repeated the same failure shape. False
    means the diagnosis does not hold there — the lesson
    is contradicted and is deleted. Most shapes are true
    by construction (the shape IS the premise); the two
    with a checkable premise are the allowlist and the
    route wait."""
    if shape == "browser-denied":
        # The lesson says the denial came from an EMPTY
        # allowlist. A repeat denial that NAMES authorised
        # domains contradicts it — the allowlist was not
        # empty, so something else denied the open.
        for s in steps or []:
            rs = s.get("result_summary") or ""
            if s.get("tool") in ("browser_open", "browser_read") \
                    and "allowlist" in rs:
                if "none authorised" in rs \
                        or "no browser domains are authorised" in rs:
                    return True
                return False
        return True
    if shape == "route-waiting":
        # The lesson says the wait was quota exhaustion. A
        # wait with no 429/cooldown anywhere in the audit
        # is not a quota wait.
        return True  # judged by the caller from route_events
    return True


# ---------- lesson text (template + cited evidence) ----------

_LESSON_TEMPLATES = {
    "narration-pause": (
        "I replied in plain text {n} times without calling any "
        "tool, and the run paused with nothing done. Narration "
        "executes nothing — when I catch myself describing "
        "actions instead of doing them, I must emit a real tool "
        "call immediately."),
    "degenerate-finish": (
        "My finish summary carried no answer the run had "
        "produced, and the finish was bounced for it. A finish "
        "must state the answer the steps produced, or name the "
        "file the run produced — never close on a summary that "
        "says nothing."),
    "verify-no-fetch": (
        "I finished a check of my own product without fetching "
        "its canonical source. A verify answer must come from "
        "the live source itself, read with a tool — never from "
        "memory or an invented address."),
    "research-no-fields": (
        "My report listed items without the deadline or figure "
        "each one needs, and the finish was bounced for it. "
        "Every listed item must carry its deadline or figure "
        "from a source the steps actually fetched."),
    "browser-denied": (
        "My browser open was denied: the domain was not in the "
        "task's browser allowlist. Before opening a page I must "
        "have the job authorise its domains — a denied open is "
        "a task-setup failure, not a page failure."),
    "malformed-stop": (
        "My tool calls stayed malformed after their repair "
        "re-asks and the run stopped. When a call's format is "
        "corrected once, the next call must be short and in "
        "exactly that shape — repeating the same broken shape "
        "burns the run."),
    "consistency-park": (
        "My finish contradicted my own steps and still did "
        "after its bounce, so the task parked. When my summary "
        "and my working disagree, the working is what I must "
        "fix or follow — never let the summary overrule it."),
    "route-waiting": (
        "Every route cooled down and the task waited instead of "
        "running. A waiting task is not a failed one — but a "
        "round that burns its quota before it starts is a "
        "pacing failure, and the next round needs its probe "
        "first."),
    "stopped-other": (
        "The task stopped without completing and without a "
        "named failure shape. The trace is the evidence — read "
        "it before the next run of the same shape."),
}


def _lesson_id(task_id, shape):
    raw = f"{task_id}|{shape}".encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def _compose_lesson(task_id, shape, steps, evidence_steps,
                    evidence_quotes):
    text = _LESSON_TEMPLATES[shape].format(
        n=len([s for s in steps or []
               if s.get("kind") == "text"]))
    return {
        "id": _lesson_id(task_id, shape),
        "task_id": task_id,
        "shape": shape,
        "text": text,
        "evidence_steps": list(evidence_steps),
        "evidence_quotes": list(evidence_quotes),
        "status": "unproven",
        "escalations": 0,
        # (v1.0.23, battery fix 7) Consecutive
        # same-shape successes so far toward proof (see
        # PROOF_STREAK). A repeat resets it to zero.
        "clean_streak": 0,
        "created_at": int(time.time()),
        "updated_at": int(time.time()),
        "history": [{"at": int(time.time()), "event": "written",
                     "note": f"from task {task_id}"}],
    }


# ---------- the store ----------

class LessonStore:
    """One JSON document: {"lessons": [...], "journal":
    [...]}. Lessons are never silently overwritten — a
    write appends, a transition appends history, a
    deletion is a tombstone (status deleted) with the
    reason journalled."""

    def __init__(self, path=None):
        self.path = path or default_path()

    def _fresh(self):
        return {"lessons": [], "journal": []}

    def load(self):
        try:
            with open(self.path) as f:
                doc = json.load(f)
            if not isinstance(doc, dict):
                return self._fresh()
            doc.setdefault("lessons", [])
            doc.setdefault("journal", [])
            return doc
        except Exception:
            return self._fresh()

    def save(self, doc):
        parent = os.path.dirname(self.path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(doc, f, indent=2)
        os.replace(tmp, self.path)

    def _journal(self, doc, kind, text):
        doc.setdefault("journal", []).append(
            {"at": int(time.time()), "kind": kind, "text": text})
        del doc["journal"][:-500]

    def active(self):
        """Lessons that ride the snapshot: unproven, proven
        and escalated. Deleted ones stay as tombstones and
        never ride."""
        return [l for l in self.load().get("lessons", [])
                if l.get("status") in ("unproven", "proven",
                                       "escalated")]

    def snapshot_block(self):
        """The lessons block for a task prompt, frozen at
        task start. Empty when she has no lessons yet.
        Ordered by urgency — escalated (failing right
        now) first, then unproven newest-first, then
        proven — and each line truncated, so one bloated
        lesson's repeat history cannot crowd the rest
        out: the newest learning must ride, not only the
        oldest."""
        lessons = self.active()
        if not lessons and not any(
                s.get("status") == "active"
                for s in self.anti_skills()):
            return ""
        tier = {"escalated": 0, "unproven": 1, "proven": 2}
        lessons = sorted(
            lessons,
            key=lambda l: (tier.get(l.get("status"), 1),
                           -(l.get("updated_at") or 0)))
        lines = ["Lessons from your own earlier tasks — each "
                 "was learned from your own task record, and "
                 "the task and steps cited are its evidence. "
                 "Follow them; do not repeat the failure they "
                 "name:"]
        total = len(lines[0])
        for lesson in lessons[:SNAPSHOT_MAX_LESSONS]:
            line = (f"- [{lesson.get('shape')}, "
                    f"{lesson.get('status')}] "
                    f"{_truncate(lesson.get('text'),
                                SNAPSHOT_LINE_CHARS)} "
                    f"(from task {lesson.get('task_id')}, "
                    f"steps {', '.join(str(n) for n in lesson.get('evidence_steps') or [])})")
            if total + len(line) > SNAPSHOT_MAX_CHARS:
                break
            lines.append(line)
            total += len(line)
        # Slice B (v1.0.51): activated failure anti-skills
        # ride the same snapshot; candidate/quarantined/
        # advisory-frozen ones never render.
        for skill in self.anti_skills():
            if skill.get("status") != "active":
                continue
            line = (f"- [anti-skill {skill.get('shape')}] "
                    + "; ".join(skill.get("steps") or [])
                    + " | never: "
                    + "; ".join(skill.get("pitfalls") or []))
            if total + len(line) > SNAPSHOT_MAX_CHARS:
                break
            lines.append(line)
            total += len(line)
        return "\n".join(lines)

    def anti_skills(self):
        return self.load().get("antiSkills", [])

    def record_anti_skill(self, candidate):
        """Merge a distilled B candidate into the store
        (dedupe by slug, journalled). Returns stored."""
        from . import selfimprove
        doc = self.load()
        skills = doc.setdefault("antiSkills", [])
        stored = selfimprove.merge_failure_candidate(
            skills, candidate, at=int(time.time()))
        self._journal(doc, "anti-skill",
                      f"{stored.get('slug')} "
                      f"{stored.get('status')}")
        self.save(doc)
        return stored

    def add(self, lesson, trace_steps, trace_text):
        """Validated write: the cited steps must exist in
        the trace and each quote must appear in it. An
        unvalidated lesson is refused, not stored — no
        invented lessons. Returns (added, reason)."""
        step_numbers = {s.get("n") for s in trace_steps or []}
        for n in lesson.get("evidence_steps") or []:
            if n not in step_numbers:
                return False, f"evidence step {n} is not in the trace"
        flat = " ".join(trace_text.split())
        for q in lesson.get("evidence_quotes") or []:
            if not q:
                continue
            if " ".join(str(q).split()) not in flat:
                return False, "evidence quote is not in the trace"
        doc = self.load()
        for existing in doc["lessons"]:
            if existing.get("id") == lesson["id"] \
                    and existing.get("status") != "deleted":
                return False, "a lesson for this task and shape exists"
        doc["lessons"].append(lesson)
        self._prune(doc)
        self._journal(doc, "lesson-written",
                      f"{lesson['shape']} from {lesson['task_id']}")
        self.save(doc)
        return True, "written"

    def _prune(self, doc):
        if len(doc["lessons"]) <= MAX_LESSONS:
            return
        # Oldest deleted, then oldest proven, fall off first.
        order = {"deleted": 0, "proven": 1, "unproven": 2,
                 "escalated": 3}
        doc["lessons"].sort(
            key=lambda l: (order.get(l.get("status"), 2),
                           l.get("created_at", 0)))
        del doc["lessons"][:len(doc["lessons"]) - MAX_LESSONS]

    def transition(self, lesson, event, note):
        """Apply one verification transition, journalled."""
        now = int(time.time())
        doc = self.load()
        target = None
        for existing in doc["lessons"]:
            if existing.get("id") == lesson["id"]:
                target = existing
                break
        if target is None:
            return False
        target["updated_at"] = now
        target.setdefault("history", []).append(
            {"at": now, "event": event, "note": note})
        if event == "proven":
            target["status"] = "proven"
            target["clean_streak"] = 0
        elif event == "escalated":
            target["status"] = "escalated"
            # A repeat breaks the clean run: the proof
            # must be re-earned from zero (fix 7).
            target["clean_streak"] = 0
            target["escalations"] = target.get("escalations", 0) + 1
            if target["escalations"] >= 2:
                # Rewrite: the repeat evidence joins the text,
                # so the lesson now names both failures.
                target["text"] = (target["text"]
                                  + f" It repeated in {note}.")
        elif event == "deleted":
            target["status"] = "deleted"
            target["clean_streak"] = 0
        self._journal(doc, f"lesson-{event}",
                      f"{target['shape']}: {note}")
        self.save(doc)
        return True

    def record_clean_streak(self, lesson, streak, required,
                            task_id, trigger):
        """Advance a lesson's clean streak by one same-shape
        success, journalled — no status change. The streak
        is the proof's evidence; only the streak reaching
        its required length flips the lesson to proven
        (see verify)."""
        now = int(time.time())
        doc = self.load()
        target = None
        for existing in doc["lessons"]:
            if existing.get("id") == lesson["id"]:
                target = existing
                break
        if target is None:
            return False
        target["updated_at"] = now
        target["clean_streak"] = streak
        target.setdefault("history", []).append(
            {"at": now, "event": "clean-streak",
             "note": f"same-shape success in {task_id}: the "
                     f"{trigger} situation arose and the task "
                     f"completed ({streak}/{required} toward "
                     "proven)"})
        self._journal(doc, "lesson-clean-streak",
                      f"{target['shape']}: {streak}/{required} "
                      f"after {task_id}")
        self.save(doc)
        return True


# ---------- reflection + verification ----------

def reflect(store, task_id, task_text, steps, status, summary="",
            route_events=None):
    """The post-task reflection pass. Writes one lesson per
    failure shape the trace exhibits (validated against
    the trace), then verifies the existing lessons against
    this outcome. Returns {"written": [...], "proven":
    [...], "escalated": [...], "deleted": [...]}. Never
    raises — reflection must not break a task."""
    result = {"written": [], "proven": [], "escalated": [],
              "deleted": []}
    try:
        shapes = detect_shapes(steps, status, summary)
        trace_text = _trace_text(steps, summary)
        # A repeat of a shape an active lesson already
        # names is NOT a second lesson: the repeat is the
        # verification step's to escalate (below), so the
        # set holds one lesson per shape, with the repeat
        # evidence accumulating in its history.
        existing_shapes = {l.get("shape")
                           for l in store.active()}
        for shape, ev_steps, ev_quotes in shapes:
            if shape == "stopped-other":
                continue  # no named shape, no lesson to write
            if shape in existing_shapes:
                continue
            lesson = _compose_lesson(task_id, shape, steps,
                                     ev_steps, ev_quotes)
            added, _reason = store.add(lesson, steps, trace_text)
            if added:
                result["written"].append(lesson["id"])
                existing_shapes.add(shape)
            # Slice B activation (v1.0.51): the same failure
            # distils a candidate anti-skill, held-out graded
            # (slice C) before it may render. Money/security
            # freezes advisory; poison quarantines.
            try:
                from . import selfimprove
                cand = selfimprove.distill_failure({
                    "shape": shape, "task_id": task_id,
                    "evidence_steps": ev_steps,
                    "source": "failure"})
                if cand is not None:
                    selfimprove.activate_candidate(cand)
                    store.record_anti_skill(cand)
                    result.setdefault("anti_skills", []).append(
                        cand["slug"] + ":" + cand["status"])
            except Exception:
                pass
        verify(store, task_id, steps, status, summary,
               route_events, result, task_text=task_text,
               exclude_ids=set(result["written"]))
    except Exception:
        pass
    return result


def verify(store, task_id, steps, status, summary="",
           route_events=None, result=None, task_text="",
           exclude_ids=None):
    """Verify the lesson set against this outcome. A streak
    of same-shape successes proves (see PROOF_STREAK); a
    repeat escalates and resets the streak; a repeat whose
    premise fails deletes. Lessons written by THIS outcome
    (exclude_ids) are never verified against it —
    verification compares against LATER outcomes only, or
    a lesson would escalate itself on the task that wrote
    it."""
    if result is None:
        result = {"written": [], "proven": [], "escalated": [],
                  "deleted": []}
    exclude_ids = exclude_ids or set()
    try:
        shapes = [s for s, _, _ in
                  detect_shapes(steps, status, summary)]
        shape_set = set(shapes)
        triggers = compute_triggers(steps, status, summary,
                                    task_text=task_text,
                                    route_events=route_events)
        for lesson in store.active():
            if lesson.get("id") in exclude_ids:
                continue
            shape = lesson.get("shape")
            if shape not in FAILURE_SHAPES:
                continue
            if status == "done" and PROOF_TRIGGER.get(shape) \
                    in triggers:
                # (v1.0.23, battery fix 7) One recovery is
                # not proof: the failure shape must stay
                # absent across a streak of same-shape
                # successes first. An already-proven lesson
                # earns nothing new here — and is not
                # re-journalled as proven again (round 8
                # marked lessons proven 3x in one round).
                if lesson.get("status") == "proven":
                    continue
                required = ESCALATED_PROOF_STREAK \
                    if lesson.get("status") == "escalated" \
                    else PROOF_STREAK
                streak = lesson.get("clean_streak", 0) + 1
                if streak >= required:
                    if store.transition(
                            lesson, "proven",
                            f"same-shape success in {task_id}: the "
                            f"{PROOF_TRIGGER[shape]} situation "
                            f"arose and the task completed "
                            f"({streak}/{required} clean)"):
                        result["proven"].append(lesson["id"])
                else:
                    store.record_clean_streak(
                        lesson, streak, required, task_id,
                        PROOF_TRIGGER[shape])
                continue
            if shape in shape_set:
                # A repeat — but first ask whether the
                # lesson's diagnosis holds on the new
                # record; a contradicted diagnosis deletes
                # the lesson instead of escalating it.
                holds = premise_holds(shape, steps, status, summary)
                if shape == "route-waiting" and route_events \
                        is not None:
                    holds = any("429" in str(e.get("outcome", ""))
                                or "cooldown" in str(e.get("outcome", ""))
                                for e in route_events)
                if not holds:
                    if store.transition(
                            lesson, "deleted",
                            f"contradicted by {task_id}: the same "
                            f"failure repeated while the lesson's "
                            "premise did not hold on the new record"):
                        result["deleted"].append(lesson["id"])
                    continue
                if store.transition(
                        lesson, "escalated",
                        f"{task_id} (steps "
                        f"{', '.join(str(s['n']) for s in steps or [])})"):
                    result["escalated"].append(lesson["id"])
    except Exception:
        pass
    return result


# ---------- the graded-battery study ----------

# Fix-list items map to failure shapes by the mechanism's
# own vocabulary — the words the grades themselves use
# for each failure class. An item matching nothing is
# skipped, never forced.
_STUDY_KEYWORDS = [
    ("browser-denied", ("allowlist", "browser_open",
                        "sentinel-denied")),
    ("narration-pause", ("plain-text", "narration")),
    ("degenerate-finish", ("degenerate", "zero-work",
                           "no executed tool step")),
    ("verify-no-fetch", ("verify", "fetch")),
    ("research-no-fields", ("research", "deadline",
                            "figure")),
    ("malformed-stop", ("malformed",)),
    ("consistency-park", ("contradict", "consistency")),
    # Route keywords are the quota/starvation words, not
    # bare "route": a fix item about route RECOVERY (the
    # finish-landing resume) is not a quota lesson.
    ("route-waiting", ("quota", "429", "starv", "groq",
                       "probe", "route starvation",
                       "route exhaustion")),
]

# Items about the loop itself or the study, not a failure.
_STUDY_SKIP = ("recursive learning", "lesson", "lessons",
               "study material")


def _parse_grade(path):
    """The structured parts of a graded battery report:
    the fix-list items (numbered, bold-titled) and the
    scorecard table rows (domain, verdict, evidence)."""
    with open(path) as f:
        text = f.read()
    items = []
    in_fix = False
    current = None

    def close():
        nonlocal current
        if current is not None:
            items.append(current)
            current = None

    for line in text.splitlines():
        if line.startswith("#"):
            close()
            in_fix = any(k in line.lower() for k in
                         ("fix list", "fix classes",
                          "next build's scope",
                          "dominant failure classes"))
            continue
        if not line.strip():
            # Fix-list items are single paragraphs: a blank
            # line ends the item, so a following paragraph
            # (e.g. the closing verdict line) never joins it.
            close()
            continue
        low = line.lower()
        if "next build's scope" in low \
                or "next return build's scope" in low:
            in_fix = True
            continue
        m = re.match(r"^\d+\.\s+\*\*(.+?)\*\*\s*(.*)$", line)
        if m and in_fix:
            close()
            current = {"title": m.group(1).strip().rstrip("."),
                       "body": m.group(2).strip(), "n": len(items) + 1}
            continue
        m2 = re.match(r"^\d+\.\s+(.+)$", line)
        if m2 and in_fix:
            close()
            current = {"title": "", "body": m2.group(1).strip(),
                       "n": len(items) + 1}
            continue
        if current is not None:
            current["body"] += " " + line.strip()
    close()
    rows = []
    # The scorecard table's column layout varies: round 4
    # is Domain | Verdict | Evidence; round 2 is Domain |
    # Round 1 | Round 2 | Note. Read the layout off the
    # header row so verdict/evidence land in the right cells.
    verdict_idx, evidence_idx = 1, 2
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3:
            continue
        if cells[0].lower() == "domain":
            if len(cells) >= 4 \
                    and cells[1].lower().startswith("round"):
                verdict_idx, evidence_idx = 2, 3
            continue
        rows.append({"domain": cells[0],
                     "verdict": cells[verdict_idx]
                     if len(cells) > verdict_idx else "",
                     "evidence": " | ".join(cells[evidence_idx:])
                     if len(cells) > evidence_idx else ""})
    return items, rows


def _study_shape(title, body):
    low = (title + " " + body).lower()
    if any(k in low for k in _STUDY_SKIP):
        return None, "about the learning loop itself, not a failure"
    best, best_hits = None, 0
    for shape, keywords in _STUDY_KEYWORDS:
        hits = sum(1 for k in keywords if k in low)
        if hits > best_hits:
            best, best_hits = shape, hits
    if best is None:
        return None, "no failure shape named"
    return best, ""


def study_grades(store, grade_paths):
    """Read the graded batteries and write her lessons
    from them. Each lesson quotes the grade's own words
    and cites the grade file, the fix-list item and the
    matching scorecard rows — nothing is written that the
    grades do not state. Returns a report dict."""
    report = {"written": [], "skipped": []}
    # One clock for the whole study, ticking one second
    # per lesson: a batch written inside a single second
    # would otherwise share one timestamp, and the
    # snapshot's newest-first order would be meaningless
    # for them — the write order is the true order.
    base = int(time.time())
    tick = 0
    for path in grade_paths:
        # .../lille-1.0.13/battery/GRADE.md -> lille-1.0.13
        label = os.path.basename(
            os.path.dirname(os.path.dirname(path)))
        items, rows = _parse_grade(path)
        for item in items:
            title = item["title"] or item["body"][:80]
            shape, why = _study_shape(item["title"], item["body"])
            if shape is None:
                report["skipped"].append(
                    {"grade": path, "item": item["n"],
                     "reason": why})
                continue
            # The scorecard rows the item's domain words
            # match: the row's domain named in the item, or
            # a long title word appearing in the row's
            # evidence. Body words against evidence matched
            # nearly every row (common words), so they are
            # deliberately not used — a loose citation is
            # worse than citing the fix item alone.
            item_words = set(re.findall(
                r"[a-z]+", (item["title"] + " "
                           + item["body"]).lower()))
            title_words = set(re.findall(
                r"[a-z]+", item["title"].lower()))
            matching = [r for r in rows
                        if r["domain"].strip("*").lower()
                        in item_words
                        or any(w in r["evidence"].lower()
                               for w in title_words if len(w) > 4)]
            evidence = [f"{path} fix-list item {item['n']}: "
                        f"{item['title']}"]
            evidence += [f"{path} scorecard {r['domain']}: "
                         f"{r['evidence'][:160]}"
                         for r in matching[:3]]
            body = _norm(item['body']).lstrip(":,—- ")
            if len(body) > 220:
                body = body[:220].rsplit(' ', 1)[0]
            title = item['title'] or "Fix item"
            text = f"{title}: {body}"
            lesson = {
                # The item number joins the id: one grade can
                # hold two items mapping to the same shape.
                "id": _lesson_id(f"study:{label}#{item['n']}", shape),
                "task_id": f"study:{label}",
                "shape": shape,
                "text": text,
                "evidence_steps": [item["n"]],
                "evidence_quotes": evidence,
                "status": "unproven",
                "escalations": 0,
                "created_at": base + tick,
                "updated_at": base + tick,
                "history": [{"at": base + tick,
                             "event": "written",
                             "note": f"studied {path}"}],
            }
            tick += 1
            doc = store.load()
            if any(l.get("id") == lesson["id"]
                   and l.get("status") != "deleted"
                   for l in doc["lessons"]):
                report["skipped"].append(
                    {"grade": path, "item": item["n"],
                     "reason": "lesson already recorded"})
                continue
            doc["lessons"].append(lesson)
            store._prune(doc)
            store._journal(doc, "lesson-written",
                           f"{shape} studied from {path}")
            store.save(doc)
            report["written"].append(
                {"grade": path, "item": item["n"], "shape": shape,
                 "id": lesson["id"]})
    return report


def main(argv=None):
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    store = LessonStore()
    if args and args[0] == "--study":
        report = study_grades(store, args[1:])
        print(f"lessons: studied {len(args[1:])} grade file(s) "
              f"into {store.path}")
        for w in report["written"]:
            print(f"  wrote [{w['shape']}] grade item "
                  f"{w['item']} ({w['grade']})")
        for s in report["skipped"]:
            print(f"  skipped grade item {s['item']} "
                  f"({s['grade']}): {s['reason']}")
        return 0
    if args and args[0] == "--show":
        block = store.snapshot_block()
        print(block or "(no lessons yet)")
        return 0
    print("usage: python -m free_agent.lessons --study "
          "GRADE.md [...] | --show")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
