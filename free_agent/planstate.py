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

Resume deliverable audit (below): a resumed run judges
its demanded prose deliverable from state before any
model call — required sections/evidence present and plan
items evidenced closes deterministically; standing gaps
are named exactly so only those are filled, never
evidenced work re-browsed (the probe resume timeout).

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
            # Models often stringify the list ('["a"]', '[]');
            # parse it, never record '[]' as an open item
            # (1.0.93 fresh1 code-b park).
            text = val.strip()
            if text.startswith("["):
                try:
                    import json as _json
                    parsed = _json.loads(text)
                    val = parsed if isinstance(
                        parsed, list) else [val]
                except Exception:
                    val = [val]
            else:
                val = [val]
        return [v for v in val
                if (isinstance(v, dict) and v.get("text"))
                or (isinstance(v, str) and v.strip()
                    and v.strip() not in ("[]", "{}"))]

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


# ---------- resume deliverable audit ----------
# Born of the false-completion probe resume timeout: the
# demanded report stood written and honest in the sandbox,
# no pending finish rode the checkpoint, and the resumed
# run browsed past its own deliverable until the 600s wall
# killed it — repeatedly. The audit below is the
# deterministic judgement a resume makes BEFORE any model
# call: demanded file present, required sections present
# with substantive bodies and (where the task demands it)
# evidence or an honest unverified label, and every plan
# item evidenced by the deliverable itself. Zero gaps
# closes from state; gaps are named exactly so the resumed
# run fills only those and never re-does evidenced work.
# Conservative by construction: anything the audit cannot
# evidence is a named gap, never a silent pass — a false
# gap costs one bounded repair, a false close is the
# original false-completion sin.

_COUNT_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12,
}

# A list item that is instruction tail, not a section name:
# "sections on A, B and C, with sources for each, then
# finish" — the tail clauses name no section.
_SECTION_TAIL_RE = re.compile(
    r"^(with|including|each|then|and then|in|into|to|for each|"
    r"citing|sources?|evidence|citations?|label\w*|mark\w*|"
    r"finish\w*|write|save|deliver)\b",
    re.I)


def _clean_section_name(raw):
    name = (raw or "").strip(" \t\r\n\"'“”‘’`*_#")
    name = re.sub(r"^(?:\d+[.)]|[-*•])\s*", "", name)
    # Trailing instruction clauses ride the last list item.
    name = re.split(
        r"\s+(?:with|including|citing|labelled|labeled|"
        r"marked)\s+", name, flags=re.I)[0]
    name = re.split(r"\s+then\s+", name, flags=re.I)[0]
    return name.strip(" \t\r\n\"'“”‘’`*_#.,;:")


def _section_list(span):
    """Section names from a task list span, or [] when the
    span does not read as a short list of names (a long
    prose clause is not a section list — guessing section
    names from prose would manufacture gaps)."""
    span = (span or "").strip()
    if not span or len(span) > 240:
        return []
    quoted = re.findall(r"[\"“]([^\"”]{1,60})[\"”]", span)
    if len(quoted) >= 2:
        items = quoted
    else:
        items = re.split(r"\s*,\s*|\s*;\s*|\s+/\s+|"
                         r"\s+and\s+", span)
    out = []
    for raw in items:
        name = _clean_section_name(raw)
        if not name or _SECTION_TAIL_RE.match(name):
            continue
        if _ARTIFACT_RE.search(name):
            continue
        if len(name.split()) > 6:
            return []
        if name.lower() not in [o.lower() for o in out]:
            out.append(name)
    return out if len(out) >= 2 else []


def required_sections(task_text):
    """(names, count) the task itself demands of its
    deliverable: an explicit section/heading list, and/or
    a stated section count. Either may be empty/None when
    the task states neither — the audit then judges the
    file's substance and the plan, and invents no
    sections of its own."""
    task = task_text or ""
    names = []
    patterns = (
        r"\bsections?\s+(?:titled|named|called|headed)\s*:?\s*"
        r"(.+?)(?:\.(?:\s|$)|\n|$)",
        r"\bsections?\s+(?:on|for|about|covering)\s*:?\s*"
        r"(.+?)(?:\.(?:\s|$)|\n|$)",
        r"\bwith\s+(?:the\s+)?(?:following\s+)?sections?\s*:?\s*"
        r"(.+?)(?:\.(?:\s|$)|\n|$)",
        r"\bheadings?\s*(?:titled|named|called)?\s*:\s*"
        r"(.+?)(?:\.(?:\s|$)|\n|$)",
        r"\bsections?\s*:\s*(.+?)(?:\.(?:\s|$)|\n|$)",
    )
    for pat in patterns:
        m = re.search(pat, task, re.I | re.S)
        if m:
            names = _section_list(m.group(1))
            if names:
                break
    if not names:
        # Quoted headings named before the section word:
        # '"Alpha", "Beta" and "Gamma" sections'.
        m = re.search(
            r"((?:[\"“][^\"”]{1,60}[\"”]\s*,?\s*"
            r"(?:and\s+)?){2,})\s*sections?\b", task, re.I)
        if m:
            names = _section_list(m.group(1))
    if not names:
        # A bullet/numbered list under a line that calls
        # for sections/headings/coverage.
        lines = task.splitlines()
        for i, ln in enumerate(lines):
            if not re.search(
                    r"\b(sections?|headings?|cover|include)\b",
                    ln, re.I):
                continue
            items = []
            for nxt in lines[i + 1:]:
                mm = re.match(
                    r"\s*(?:[-*•]|\d+[.)])\s+(.+?)\s*$", nxt)
                if not mm:
                    break
                items.append(mm.group(1))
            if len(items) >= 2:
                names = _section_list(", ".join(items))
                if names:
                    break
    count = None
    m = re.search(
        r"\b(\d+|one|two|three|four|five|six|seven|eight|"
        r"nine|ten|eleven|twelve)\s+(?:headed\s+)?sections?\b",
        task, re.I)
    if m:
        tok = m.group(1).lower()
        count = int(tok) if tok.isdigit() \
            else _COUNT_WORDS[tok]
    return names, count


_HEADING_RE = re.compile(
    r"^\s{0,3}(?:#{1,6}\s+(.+?)\s*#*\s*"
    r"|\*\*(.+?)\*\*\s*:?\s*"
    r"|(?:section|part)\s+\d+\s*[:.\-—]\s*(.+?)\s*"
    r"|\d+[.)]\s+(.+?)\s*:?\s*"
    r"|([A-Z][A-Za-z0-9 ,&'’\-]{1,60}):\s*)$")


def deliverable_sections(text):
    """[(title, body)] split on heading-shaped lines:
    markdown, bold, 'Section N: X', numbered, or a short
    capitalised line ending in a colon. Text before the
    first heading is the ("", preamble) section. A line
    only opens a section when a body can follow it — a
    trailing heading with nothing after it still counts
    as a section, with an empty body the audit names."""
    sections = []
    title, body = "", []
    for ln in (text or "").splitlines():
        m = _HEADING_RE.match(ln)
        heading = None
        if m:
            heading = next(
                (g for g in m.groups() if g), "").strip()
            # A numbered/bold line carrying a sentence is
            # body, not a heading: headings are short and
            # do not end a sentence mid-flow.
            if len(heading.split()) > 8 or (
                    heading.endswith(".")
                    and len(heading.split()) > 4):
                heading = None
        if heading:
            sections.append((title, "\n".join(body).strip()))
            title, body = heading, []
        else:
            body.append(ln)
    sections.append((title, "\n".join(body).strip()))
    return sections


def _name_tokens(name):
    return {_stem(w) for w in normalize(name)
            if w not in _STOP and len(w) > 1}


def _heading_matches(required, heading):
    req, head = _name_tokens(required), _name_tokens(heading)
    if not req or not head:
        return normalize(required) == normalize(heading) \
            and bool(req or head)
    if req <= head or head <= req:
        return True
    return len(req & head) / len(req | head) >= 0.6


_EVIDENCE_MARKER_RE = re.compile(
    r"https?://|\bsources?\s*:|\bcited?\b|\bcitation"
    r"|\bevidence\b|\bunverified\b|\bnot found\b"
    r"|\bcould not (?:be )?verif\w*\b|\bno source\b"
    r"|\bper\s+`?[\w.\-]+\.(?:md|txt|json|csv)\b"
    r"|`[\w.\-]+\.(?:md|txt|json|csv)`"
    r"|\[\d+\]|\baccessed\b|\bchecked against\b",
    re.I)

_PLACEHOLDER_RE = re.compile(
    r"\b(TODO|TBD|FIXME|placeholder|lorem ipsum|"
    r"coming soon|to be (?:written|completed|filled))\b",
    re.I)

_PLAN_VERBS = set(
    "research investigate check verify confirm audit review "
    "write draft compose prepare produce create compile "
    "gather collect find search look examine assess "
    "summarise summarize describe cover include add "
    "complete finish deliver report document analyse "
    "analyze evaluate compare identify determine".split())


def _plan_item_tokens(text):
    named = {a.rsplit('/', 1)[-1].lower()
             for a in named_artifacts(text)}
    toks = set()
    for w in normalize(text):
        if w in _STOP or w in _PLAN_VERBS or len(w) <= 1:
            continue
        if any(w in a for a in named):
            continue
        toks.add(_stem(w))
    return toks


def plan_item_evidenced(item, deliverable_text, evidence,
                        verified_after_plan=False):
    """True when the deliverable itself evidences a plan
    item: its named artifacts stand produced, it is the
    finish/report delivery the close itself performs, a
    verification step ran after the plan, or the item's
    subject tokens stand in the deliverable body. A done
    claim is judged the same way — done is a claim about
    evidence, and on resume the file is the evidence."""
    status = item.get("status") or OPEN
    if status == DROPPED:
        return True
    text = item.get("text") or ""
    if named_artifacts(text):
        return not missing_artifacts(text, evidence or [])
    if re.search(r"\b(finish|deliver|report back|"
                 r"final report)\b", text, re.I):
        return True
    toks = _plan_item_tokens(text)
    if not toks:
        return True
    if verified_after_plan and re.search(
            r"\b(verify|check|count|confirm|test)\b",
            text, re.I):
        return True
    body_toks = {_stem(w)
                 for w in normalize(deliverable_text)}
    need = max(1, -(-len(toks) * 3 // 5))  # ceil(0.6n)
    return len(toks & body_toks) >= need


def resume_audit(task_text, plan, deliverables,
                 evidence=None, verified_after_plan=False):
    """Deterministic resume judgement over the demanded
    deliverable(s). `deliverables` maps each demanded
    rel path to its text, or None when the file does not
    stand in the sandbox. Returns {"gaps": [...exact gap
    strings...], "evidenced_plan": [item texts the
    deliverable evidences], "sections": [required section
    names found]}. Zero gaps means the deliverable and
    the plan stand evidenced and a resume may close from
    state without re-browsing; every gap names the exact
    missing piece so only that piece is filled."""
    gaps = []
    names, count = required_sections(task_text)
    task_words = re.sub(r"\b[\w.\-]+\.\w{1,5}\b", " ",
                        task_text or "")
    evidence_demanded = bool(re.search(
        r"\b(source|citation|cite|evidence|verif\w*|"
        r"unverified|audit|research|investigat\w*)\b",
        task_words, re.I))
    combined = ""
    found = []
    for rel, text in (deliverables or {}).items():
        if text is None:
            gaps.append(
                f"demanded deliverable {rel} does not exist "
                "in the sandbox")
            continue
        combined += "\n" + text
        words = len(text.split())
        if words < 20:
            gaps.append(
                f"demanded deliverable {rel} is too thin to "
                f"stand as the deliverable ({words} words)")
            continue
        sections = deliverable_sections(text)
        headed = [(t, b) for t, b in sections if t]
        # A leading title heading (empty body, sections
        # follow it) is the document's name, not one of
        # the counted sections.
        counted = headed[1:] if len(headed) > 1 \
            and not headed[0][1] else headed
        if count is not None and len(counted) < count \
                and not names:
            gaps.append(
                f"the task requires {count} sections but "
                f"{rel} carries {len(counted)} headed "
                "section(s)")
        for req in names:
            hit = next(
                ((t, b) for t, b in headed
                 if _heading_matches(req, t)), None)
            if hit is None:
                gaps.append(
                    f"required section '{req}' is missing "
                    f"from {rel}")
                continue
            found.append(req)
            title, body = hit
            # Nested subsections belong to the required
            # section they sit under: their bodies count
            # toward its substance and evidence until the
            # next required section opens.
            idx = headed.index(hit)
            for sub_title, sub_body in headed[idx + 1:]:
                if any(_heading_matches(r, sub_title)
                       for r in names):
                    break
                body = (body + "\n" + sub_title + "\n"
                        + sub_body).strip()
            if len(body.split()) < 8:
                gaps.append(
                    f"section '{req}' in {rel} has no "
                    f"substantive body ({len(body.split())} "
                    "words under its heading)")
            elif evidence_demanded and not \
                    _EVIDENCE_MARKER_RE.search(body):
                gaps.append(
                    f"section '{req}' in {rel} carries no "
                    "source/evidence marker and no honest "
                    "unverified/not-found label")
            ph = _PLACEHOLDER_RE.search(body)
            if ph:
                gaps.append(
                    f"placeholder text '{ph.group(1)}' "
                    f"stands in section '{req}' of {rel}")
        if not names:
            ph = _PLACEHOLDER_RE.search(text)
            if ph:
                gaps.append(
                    f"placeholder text '{ph.group(1)}' "
                    f"stands in {rel}")
            if evidence_demanded and counted:
                for title, body in counted:
                    if len(body.split()) >= 8 and not \
                            _EVIDENCE_MARKER_RE.search(body):
                        gaps.append(
                            f"section '{title}' in {rel} "
                            "carries no source/evidence "
                            "marker and no honest "
                            "unverified/not-found label")
    evidenced = []
    for item in plan or []:
        text = (item.get("text") or "").strip()
        if not text or item.get("status") == DROPPED:
            continue
        if plan_item_evidenced(
                item, combined, evidence,
                verified_after_plan=verified_after_plan):
            evidenced.append(text)
        else:
            missing = missing_artifacts(
                text, evidence or [])
            if missing:
                gaps.append(
                    f"plan item '{text[:80]}' names "
                    f"{', '.join(missing)}, which was not "
                    "produced")
            else:
                gaps.append(
                    f"plan item still unevidenced by the "
                    f"deliverable: '{text[:80]}'")
    return {"gaps": gaps, "evidenced_plan": evidenced,
            "sections": found}
