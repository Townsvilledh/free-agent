"""Plan state + false-completion gate (v1.0.43).

Born of the false completion proven on Ethuram's phone
overnight 11-12 Dec 2026: a long bug hunt declared
"Finished" with its own plan at 25 done / 39 open, no
final report in chat, 51 duplicate sub-goals from
re-planning on every resume, the backlog cleared by
decree ("DROPPED/CLOSED as duplicates ... no remaining
open work" above more open bullets), and a report write
that failed (EISDIR) while the plan claimed delivery.

The rules, structural only:

- A plan is a list of sub-goals, each open / done /
  dropped. Merging a plan note DEDUPES: a sub-goal that
  is the same work as one already recorded (normalised
  text, or near-identical token set) never enters twice,
  whatever status the recorded one holds — resume
  continues the recorded plan, it never re-plans from
  scratch and inflates it.
- Dropping requires a stated reason of an allowed class:
  true duplicate, destructive, or unsafe. A drop with no
  such reason is refused and the item stays open. A
  duplicate-class drop is only honoured when a kept twin
  actually stands on the plan (the same work recorded
  under another item that remains), or the entry names
  the twin it duplicates; otherwise "duplicate" is a
  decree, not evidence, and the drop is refused.
- Drop sanity cap: one plan note may not drop more than
  a quarter of the open items (minimum two) by
  destructive/unsafe decree. Evidence-backed duplicate
  drops (a kept twin stands) are exempt — clearing true
  duplicates is the honest path, mass-dropping real work
  to reach "complete" is not.
- Completion gate: a task may complete only at zero open
  plan items AND with its final report actually
  delivered (the summary the user receives) AND with no
  failed report write standing. Never on a file write, a
  checkpoint, or a step-budget boundary.

Pure functions over plain dicts; the Android mirror is
TaskPlanning.kt and must keep the same semantics.

(v1.0.44, round-29 probe caveat) A plan item naming a
file artifact ("Write audit-report.md") may be marked
done only when that file stands in the run's produced
evidence — the probe plan marked the report done with
no such file anywhere. A done claim without its
artifact is refused and the item stays open, named in
the observation; the completion gate re-checks done
file items against the same evidence.
"""
import math
import re

OPEN = "open"
DONE = "done"
DROPPED = "dropped"

DROP_CLASSES = ("duplicate", "destructive", "unsafe")

_DROP_CLASS_RE = re.compile(
    r"\b(duplicate|duplicated|duplicates|destructive|"
    r"unsafe|not safe|harmful|dangerous)\b", re.I)

# Words that carry no identity for "same work" matching.
_STOP = set(
    "the a an and or of to for in on with then this that "
    "it its is are be will should must by via per".split())


def normalize(text):
    return re.sub(r"[^a-z0-9 ]+", " ",
                  (text or "").lower()).split()


# Irregular verb forms a plan restatement swaps freely
# ("Write PLAN.md" open, "PLAN.md written" done).
_IRREGULAR = {
    "written": "write", "wrote": "write",
    "read": "read", "reading": "read",
    "built": "build", "building": "build",
    "sent": "send", "sending": "send",
    "made": "make", "making": "make",
    "done": "do", "doing": "do",
    "ran": "run", "running": "run",
    "got": "get", "getting": "get",
    "set": "set", "setting": "set",
}


def _stem(word):
    """Light suffix stem for same-work matching only:
    plan items restated across notes drift in tense and
    number ("verify"/"verified", "items"/"item"), and
    the unstemmed token sets read as different work —
    round-32 battery #3 planning-a3's plan grew 6 -> 32
    sub-goals on paraphrase drift alone, its open items
    never closing because each done restatement landed
    as a new done item beside the still-open original."""
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if word.endswith("y") and len(word) >= 4:
        # verify/verified, identify/identified.
        word = word[:-1] + "i"
    for suffix in ("ing", "edly", "ed", "es", "s"):
        if word.endswith(suffix) \
                and len(word) - len(suffix) >= 3:
            stem = word[:-len(suffix)]
            # Undouble a final consonant the suffix
            # doubled ("stopped" -> "stop").
            if len(stem) >= 2 and stem[-1] == stem[-2] \
                    and stem[-1] not in "aeiou":
                stem = stem[:-1]
            return stem
    return word


def _tokens(text):
    return {_stem(w) for w in normalize(text)
            if w not in _STOP}


def same_work(a, b):
    """True when two sub-goal texts are the same work:
    identical once normalised, one containing the other's
    token set, or a near-identical stemmed token set
    (Jaccard >= 0.8, or >= 0.6 for substantive items of
    five-plus tokens — v1.0.47 paraphrase drift). Distinct
    items sharing a topic word are not the same work."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return normalize(a) == normalize(b) and bool(ta or tb)
    if ta == tb:
        return True
    if ta <= tb or tb <= ta:
        # Containment only counts when the smaller set is
        # substantive — "check www" inside a longer item
        # is the same step restated with detail.
        return min(len(ta), len(tb)) >= 2
    union = ta | tb
    jaccard = len(ta & tb) / len(union)
    if jaccard >= 0.8:
        return True
    # (v1.0.47, round-32 battery #3) A substantive item
    # restated with a clause swapped ("Define entry:
    # Gatekeeper ... written 100% from scratch during
    # the window" open, "... written fresh in-window"
    # done — Jaccard 0.71 stemmed) is the same work
    # recorded twice, not two items. Below five tokens
    # a 0.6 overlap is a shared topic, not identity
    # ("check www consistency" / "check apex
    # consistency" stay distinct), so the looser bar
    # needs substance on both sides.
    return min(len(ta), len(tb)) >= 5 and jaccard >= 0.6


def dedupe(plan):
    """Collapse duplicate entries, keeping the most
    advanced status (done > dropped > open) and the
    first text. Returns (plan, removed_count)."""
    out = []
    removed = 0
    rank = {OPEN: 0, DROPPED: 1, DONE: 2}
    for item in plan or []:
        text = (item.get("text") or "").strip()
        if not text:
            continue
        status = item.get("status") or OPEN
        hit = None
        for kept in out:
            if same_work(kept["text"], text):
                hit = kept
                break
        if hit is None:
            entry = {"text": text, "status": status}
            if item.get("drop_reason"):
                entry["drop_reason"] = item["drop_reason"]
            out.append(entry)
        else:
            removed += 1
            if rank.get(status, 0) > rank.get(hit["status"], 0):
                hit["status"] = status
                if item.get("drop_reason"):
                    hit["drop_reason"] = item["drop_reason"]
    return out, removed


def open_items(plan):
    return [i for i in (plan or []) if i.get("status") == OPEN]


# A file artifact named in a plan item: a filename with a
# document/code/data extension. Bare words, domains and
# version numbers are not artifacts.
_ARTIFACT_RE = re.compile(
    r"\b([\w][\w.\-]*\.(?:md|markdown|txt|json|csv|tsv|"
    r"html?|pdf|py|kt|js|ts|xml|ya?ml|toml|docx?|xlsx?|"
    r"png|jpe?g|svg|zip|log))\b", re.I)


def named_artifacts(text):
    """Filenames a plan item names as its product."""
    return [m.group(1) for m in _ARTIFACT_RE.finditer(
        text or "")]


def _evidence_basenames(evidence):
    out = set()
    for rel in evidence or []:
        rel = str(rel).replace("\\", "/").rstrip("/")
        if rel:
            out.add(rel.rsplit("/", 1)[-1].lower())
            out.add(rel.lower())
    return out


def missing_artifacts(text, evidence):
    """Named artifacts with no produced evidence. When
    evidence is None the caller supplied none and no
    judgement is made (legacy callers); the loop and the
    device runner always supply it."""
    if evidence is None:
        return []
    have = _evidence_basenames(evidence)
    return [name for name in named_artifacts(text)
            if name.lower() not in have]


def drop_cap(open_before):
    """Most destructive/unsafe drops one note may make."""
    return max(2, math.ceil(open_before / 4))


def _drop_entry(raw):
    """(text, reason_class or None, reason_text) from a
    dropped entry: a string carrying its reason, or a
    {text, reason} dict."""
    if isinstance(raw, dict):
        text = str(raw.get("text") or "").strip()
        reason = str(raw.get("reason") or "").strip()
    else:
        text = str(raw or "").strip()
        reason = ""
        # "item — duplicate of X" / "item (unsafe: ...)"
        m = re.split(r"\s*(?:—|--|–|\()\s*", text, maxsplit=1)
        if len(m) == 2 and _DROP_CLASS_RE.search(m[1]):
            text, reason = m[0].strip(), m[1].strip(" )")
    m = _DROP_CLASS_RE.search(reason or text)
    if not m:
        return text, None, reason
    word = m.group(1).lower()
    cls = ("duplicate" if word.startswith("duplic")
           else "destructive" if word == "destructive"
           else "unsafe")
    if not reason:
        # Reason class stated inline without a separator:
        # the whole string is the item; keep it whole so
        # matching still sees the item's own words.
        reason = word
    return text, cls, reason


def apply_plan_note(plan, args, evidence=None):
    """Merge one plan_note into the plan. Returns
    (plan, observation). Refused drops stay open and are
    named in the observation — dropping is never the
    silent route to complete. A done item naming a file
    artifact absent from `evidence` (the run's produced
    files) is likewise refused and stays open."""
    plan, _removed = dedupe(plan)
    args = args or {}

    def strings(key):
        val = args.get(key) or []
        if isinstance(val, str):
            val = [val]
        return [v for v in val
                if (isinstance(v, dict) and v.get("text"))
                or (isinstance(v, str) and v.strip())]

    def find(text):
        for i, item in enumerate(plan):
            if same_work(item["text"], text):
                return i
        return -1

    for text in strings("subgoals"):
        if isinstance(text, dict):
            text = str(text.get("text") or "")
        if find(text.strip()) < 0:
            plan.append({"text": text.strip(), "status": OPEN})
    refused_done = []
    for text in strings("done"):
        if isinstance(text, dict):
            text = str(text.get("text") or "")
        text = text.strip()
        # (v1.0.44) DONE NEEDS ITS ARTIFACT: an item
        # naming a file is done only when the file was
        # actually produced; otherwise it stays open.
        missing = missing_artifacts(text, evidence)
        i = find(text)
        if missing:
            refused_done.append(
                f"{text[:60]} (marked done, but "
                f"{', '.join(missing)} is not among the "
                "files this run produced — write it "
                "first, then mark it done)")
            if i < 0:
                plan.append({"text": text, "status": OPEN})
            continue
        if i >= 0:
            plan[i]["status"] = DONE
            plan[i].pop("drop_reason", None)
        else:
            plan.append({"text": text, "status": DONE})

    open_before = len(open_items(plan))
    cap = drop_cap(open_before)
    decree_drops = 0
    refused = []
    for raw in strings("dropped"):
        text, cls, reason = _drop_entry(raw)
        if not text:
            continue
        i = find(text)
        if cls is None:
            refused.append(
                f"{text[:60]} (no stated reason: a drop must "
                "be a true duplicate, destructive, or unsafe, "
                "with the reason stated)")
            continue
        if cls == "duplicate":
            # Evidence: a kept twin stands on the plan —
            # another item that is the same work and is not
            # itself being dropped — or the reason names a
            # kept item it duplicates.
            twin = False
            for j, item in enumerate(plan):
                if j == i or item["status"] == DROPPED:
                    continue
                if same_work(item["text"], text):
                    twin = True
                    break
                if reason and len(_tokens(item["text"])) >= 2 \
                        and _tokens(item["text"]) <= _tokens(reason):
                    twin = True
                    break
            if not twin:
                refused.append(
                    f"{text[:60]} (called a duplicate, but no "
                    "kept twin stands on the plan — a duplicate "
                    "drop must duplicate work that remains)")
                continue
        else:
            if decree_drops >= cap:
                refused.append(
                    f"{text[:60]} (drop cap: one plan note may "
                    f"drop at most {cap} of {open_before} open "
                    "items by decree — mass-dropping to reach "
                    "complete is blocked; do the work or drop "
                    "it in a later note with its reason)")
                continue
            decree_drops += 1
        if i >= 0:
            plan[i]["status"] = DROPPED
            plan[i]["drop_reason"] = f"{cls}: {reason}"[:200]
        else:
            plan.append({"text": text, "status": DROPPED,
                         "drop_reason": f"{cls}: {reason}"[:200]})

    plan, removed = dedupe(plan)
    open_now = len(open_items(plan))
    obs = (f"PLAN_RECORDED subgoals={len(plan)} "
           f"open={open_now}")
    if removed:
        obs += f" duplicates_collapsed={removed}"
    if refused:
        obs += (" — DROPS REFUSED, still open: "
                + "; ".join(refused))
    if refused_done:
        obs += (" — DONE REFUSED, still open: "
                + "; ".join(refused_done))
    obs += (" — the plan is on the record; continue with "
            "the next open item. Completion needs zero open "
            "items and the final report delivered.")
    return plan, obs


def completion_failures(plan, summary="",
                        report_delivered=True,
                        report_write_failed=False,
                        evidence=None):
    """[(check, detail)] blocking completion. Empty means
    the completion gate passes: zero open items, a final
    report that exists and was delivered, and no failed
    report write standing. A done item naming a file
    artifact absent from the produced evidence blocks
    too — done is a claim about the artifact."""
    out = []
    if evidence is not None:
        for item in plan or []:
            if item.get("status") != DONE:
                continue
            missing = missing_artifacts(
                item.get("text") or "", evidence)
            if missing:
                out.append((
                    "done_without_artifact",
                    f"the plan marks \"{item['text'][:60]}\" "
                    f"done, but {', '.join(missing)} is not "
                    "among the files this run produced — "
                    "write it, or reopen the item"))
    # (v1.0.45, round-30 summary-a) An open item whose
    # named artifact stands in the produced evidence is
    # evidenced work, not unfinished work: the run wrote
    # summary.txt and verified it, then the finish
    # bounced on the plan items naming that very file
    # and the budget died. Likewise an item that IS the
    # finish/report delivery is satisfied by the report
    # being delivered in this finish. Items with no
    # artifact evidence still block — the gate is not
    # loosened for unevidenced work.
    open_now = []
    for item in open_items(plan):
        text = item.get("text") or ""
        named = named_artifacts(text)
        if named and evidence is not None and not \
                missing_artifacts(text, evidence):
            continue
        if evidence is not None and re.search(
                r"\b(verify|check|count|confirm|test)\b",
                text, re.I) and not named and any(
                    str(e).startswith("__verified_after_plan__")
                    for e in evidence):
            # A verification step ran after the plan was
            # recorded (the loop stamps that evidence);
            # the verify item is evidenced, not open.
            continue
        if (summary or "").strip() and re.search(
                r"\b(finish|deliver|report back|"
                r"final report)\b", text, re.I) and \
                not named:
            continue
        open_now.append(item)
    if open_now:
        out.append((
            "subgoals_open",
            f"the plan still lists {len(open_now)} unfinished "
            "sub-goal(s): "
            + "; ".join(i["text"][:60] for i in open_now[:12])))
    if report_write_failed:
        out.append((
            "report_write_failed",
            "the report write failed and no successful report "
            "write followed it — a failed report write blocks "
            "completion; write the report successfully, or "
            "deliver it whole in the finish summary"))
    if not (summary or "").strip():
        out.append((
            "report_missing",
            "no final report exists — completion needs the "
            "report itself (findings, evidence, what was "
            "checked, what could not be checked), delivered "
            "to the user"))
    elif not report_delivered:
        out.append((
            "report_undelivered",
            "the final report has not been delivered in chat "
            "— a file write or checkpoint is not delivery"))
    return out


def remaining_text(plan):
    """The honest remaining-work list for a park/stop."""
    open_now = open_items(plan)
    if not open_now:
        return ""
    return ("Still open on the plan "
            f"({len(open_now)}): "
            + "; ".join(i["text"][:80] for i in open_now[:12])
            + (f"; and {len(open_now) - 12} more"
               if len(open_now) > 12 else "")
            + ". This work is not finished.")
