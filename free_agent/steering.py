"""Mid-task steering sends (v1.0.52) — pure logic
mirroring TaskSteer.isSteerSend. A message sent while a
task is running that directs the work's conduct is a
STEER: recorded on the task record, applied at the next
step boundary, acknowledged from the record — never a
new task, never a brain intake interview, never a kill.
"""

import re

_STEER_PREFIXES = ("steer:", "steer ", "also ", "instead",
                   "change ", "don't ", "do not ", "use ",
                   "skip ", "stop using", "add ", "remove ",
                   "make it ", "keep it ", "focus on",
                   "prioritise", "prioritize", "actually,",
                   "wait,", "correction:")
_CONDUCT = ("end to end", "your own", "by yourself",
            "for yourself", "you should",
            "handled by you", "handle it yourself")


def is_steer_send(text, task_running):
    if not task_running:
        return False
    low = " ".join((text or "").strip().lower().split())
    if not low:
        return False
    if any(low.startswith(p) for p in _STEER_PREFIXES):
        return True
    if any(p in low for p in _CONDUCT):
        return True
    return bool(re.search(r"\binstead\b", low))


def description():
    """Canonical steering description (v1.0.53 grounding):
    every surface quotes this, never a paraphrase that
    drifts into restart/new-task claims."""
    return (
        "Steering: a conduct-directing message sent while "
        "a task is running in that chat (for example 'use "
        "the mirror instead') is a steer, not a new task "
        "and not a kill. It is recorded on the running "
        "task's record (pendingSteers), acknowledged from "
        "that record with the task's title, state and "
        "steps done, and applied at the task's next step "
        "boundary. The run keeps going; nothing is "
        "restarted and no intake interview starts. A "
        "message with no task running, or a plain question, "
        "is not a steer and flows as ordinary chat/new work.")

def steer_ack(title, state, steps):
    return (f"Noted — steering “{title}” ({state}, "
            f"{steps} step{'s' if steps != 1 else ''} "
            "done). Your words are on the run's record "
            "and apply at its next step; the run keeps "
            "going, nothing restarted.")
