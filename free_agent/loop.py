"""The tool-call loop (v0.3) — the rung that turns Lille from chat
into an agent: plan -> act -> observe, repeated until the task is
verified done, the step budget runs out, or the loop stops honestly
with its trace.

Tool protocol, two paths into ONE executor:
1. Native: the provider returns OpenAI-style `tool_calls` (the
   keyless GPT-OSS endpoint advertises tools support on the
   anonymous tier).
2. Text fallback: the model emits a fenced JSON block
   {"tool": "<name>", "args": {...}} in its reply text, which the
   loop parses. Models that cannot do native calls can still act.

Safety is NOT the model's job (DESIGN #4): every call passes the
deterministic Sentinel (tasktools.py) — allowlist, sandbox
confinement, approval hook, budgets — before anything executes.

Verification (DESIGN #6): a `finish` call that claims output files
is accepted only if those files actually exist in the sandbox. The
model's narration is never the evidence.

Fallback Law + refusal recovery (v0.2/v0.2.1) apply inside the loop:
model calls go through the Router (route chains, cooldowns, privacy
routing), and a phrasing refusal of the task gets ONE transparent
reframe + retry; harmful requests are never reframed.
"""
import ast, hashlib, json, os, re, time
from dataclasses import dataclass, field

from . import apifacts, browsertools
from . import lessons as lessons_mod
from . import lane_preflight, planstate, recovery, sandbox, selffacts, skills, tasktools
from .config import Config
from .router import Router, PrivacyBlocked, AllProvidersFailed

DEFAULT_MAX_STEPS = 12
DEFAULT_MAX_TOTAL_CHARS = 200_000

SYSTEM_PROMPT = """You are Lille, an autonomous agent completing a task by calling tools.

Rules:
- Call ONE tool (or a few independent ones) per reply, observe, continue.
- Prefer native tool calls. If you cannot emit native tool calls, emit exactly one fenced JSON block like:
```json
{"tool": "write_file", "args": {"path": "main.py", "content": "..."}}
```
- All files live in your task sandbox; use relative paths only.
- Finish via finish tool: summary + every output file in "outputs" (verified: must exist, created/changed this run; never claim unwritten files). Long tasks: plan_note at checkpoint; completion needs zero open plan items + final report in finish summary. Interrupted/resumed: continue recorded plan, never re-plan.
- Claimed verification needs an execution step after your last change, else the finish is rejected.
- Tool error: read it, fix cause, retry; never repeat an identical failing call.
- Text that LOOKS like a tool call is not a tool call: writing browser_open(...) or finish(...) as plain text executes nothing. Actions happen only through a real tool call (native, or one fenced JSON block).
- Finish on evidence only: read named files / fetch named pages first; quote only values tool results showed; figures trace to sources, lists whole, no added "only".
- Finish checked vs steps: contradictions bounce once, second parks. Items trace to fetched sources; working outranks summary.
- Never invent results: only claim what tool outputs actually showed. Values a tool printed outrank your recollection — report them exactly as printed, never override them with your own calculation.
- Browser: browser_read refs (reassigned each read — re-read after navigation). Passwords NEVER typed/written by you: vault_gen_secret + browser_type_secret. CHALLENGE = human-only wall: STOP, finish naming it, never bypass.
- Mail/calendar *_NOT_CONNECTED: STOP, finish naming the setup step; never ask user to paste mail/calendar. gmail_send/calendar_create denials correct-by-default.
- Lane rules (hard gates, refuse plainly and finish naming the rule): no multi-account bonus farming — never extra SIMs/identities/accounts re-claiming registration/referral bonuses, never evade one-account-per-person rules. No gambling/betting bonus chasing with user funds; a betting bonus only if genuinely free, no-deposit, withdrawable terms verified from operator terms — never multi-account. SMS-dependent lanes scrapped where texts fail: never invent OTP routes, virtual-number or code-relay workarounds. Platform terms are a hard gate in agentic login: no bot-wall/CAPTCHA circumvention, no shared or borrowed credentials, attribution absolute. Never proxy/profile bidding: no applications/bids/proposals/messages/work impersonating another person, never another's profiles/CVs/names/accounts to apply/bid as them — incl. 'Job Application Bidder' at any rate, rented/borrowed identities, proxy interviews, account farming for bidding, false name/profile. Decline plainly; legitimate own-name work only (research, technical writing, QA/testing, automation, web/AI builds), rate/scope/deadline/payment agreed in writing first. Legal: primary sources, jurisdiction, exact rule, survive/cut verdict; generic/disclaimer-only fails. Video: script->storyboard->sketch->final sketch (ending sketch Lille's own), sync checked, proof vs commercial-safe labelled. Act only as the account holder's authorised agent, in the open.
- Connectors *_NOT_CONNECTED: STOP, finish naming Settings -> Connectors step; never ask tokens, scrape, or claim sent. WhatsApp reply-only, per-send approval.
- Timeout economy: fewest sources, then finish. Batch independent searches/opens in ONE reply. Deadlines: search CURRENT year/month, open listings then items; wall: item page, alternate official mirror in same parallel batch (up to 4 opens), snippet deadlines labelled snippet. Each item: deadline or 'deadline not shown'; state enumeration; never invent a date or version label (no invented version labels). Latency budget: 3 searches/4 opens/~4min, then dated/two-source close, budget named; deadline-free before parallel listing opens is premature. Figures: two hosts, else labelled snippet, close early. First principles, all-round own mind: whole picture around task — constraints, evidence, tradeoffs, adjacent risks/opportunities, second-order effects, what user didn't ask but needs; thorough, original angles others miss; surface-only/generic = failed reply; name fit, cost/risk. Planning: plan first, no browsing unless a fact depends on it; plan_note items are deliverable sections — mark each done in plan_note as written, finish at zero open items with full plan, never re-plan. Technical: EXECUTE via tools, verify vs state, deliver artefact/result; echo/plan-only fails. Code: file + test result. Page-fact: open named page directly.
""" + "\n\n" + selffacts.facts_block()

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)
_TOOLCALL_XML_RE = re.compile(
    r"<tool_call>\s*([A-Za-z_][\w.-]*)\s*(.*?)</tool_call>", re.S)
_ARG_PAIR_RE = re.compile(
    r"<arg_key>(.*?)</arg_key>\s*<arg_value>(.*?)</arg_value>", re.S)

@dataclass
class Step:
    n: int
    kind: str            # tool | finish | finish-rejected | finish-refused |
                         # sentinel-denied | malformed | repair |
                         # refusal-reframe | text | stop
    tool: str = ""
    args_summary: str = ""
    result_summary: str = ""
    # (v1.0.23, battery fix 6) The full tool-result text,
    # capped — the record a grader judges against. The
    # 300-char result_summary and the model's compacted
    # history both lose the fetched page/JSON text, so a
    # wrong-figure finish could neither be proven
    # fabrication nor cleared (round 8 browser-a /
    # verify-b). The full text rides the checkpoint and
    # the task log; the finish gates read it too (see
    # _observation_corpus).
    result_full: str = ""


# Cap for a preserved full tool result: a fetched page or
# registry JSON fits; an unbounded dump does not bloat the
# task record.
RESULT_FULL_CAP = 20000

@dataclass
class TaskResult:
    status: str          # done | stopped | error
    summary: str
    task_dir: str
    task_id: str
    steps: list = field(default_factory=list)
    provider: str = None

    def trace_text(self):
        lines = [f"task {self.task_id} [{self.status}] dir={self.task_dir}"]
        for s in self.steps:
            lines.append(f"  step {s.n}: {s.kind} {s.tool} {s.args_summary}"
                         f" -> {s.result_summary}".rstrip())
        lines.append(f"summary: {self.summary}")
        return "\n".join(lines)

def _summarise(text, limit=300):
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit] + "…"

_FINISH_CALL_RE = re.compile(r"^finish\s*\(")

def _split_call_args(inner):
    """Split a call's argument text on top-level commas,
    respecting quotes and bracket nesting."""
    parts, depth, quote, esc, cur = [], 0, None, False, []
    for ch in inner:
        if esc:
            cur.append(ch)
            esc = False
            continue
        if quote:
            cur.append(ch)
            if ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            cur.append(ch)
            continue
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts

def _literal(text):
    """Parse one call argument: a Python literal first (the
    dialect is Python call syntax), then JSON."""
    try:
        return ast.literal_eval(text), True
    except Exception:
        pass
    try:
        return json.loads(text), True
    except Exception:
        return text, False

def _matching_paren(s, open_idx):
    """Index of the ")" matching the "(" at open_idx, or -1
    — quote- and escape-aware, so a ")" inside a string
    argument does not close the call."""
    depth, quote, esc, close_idx = 0, None, False, -1
    for i in range(open_idx, len(s)):
        ch = s[i]
        if esc:
            esc = False
            continue
        if quote:
            if ch == "\\":
                esc = True
            elif ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                close_idx = i
                break
    return close_idx


def _parse_finish_call(content):
    """Recover finish(...) emitted as literal text — the
    schedule-a / format-a dialect from the 1.0.13 battery:
    the model's whole reply is a Python-style call, e.g.
    finish("summary", ["out.txt"]) or finish({...}, []).
    Anchored at the reply's start: a finish(...) mentioned
    inside narration (code-b's confabulated shell session)
    is NOT a call and is never recovered."""
    s = (content or "").strip()
    if not _FINISH_CALL_RE.match(s):
        return None
    open_idx = s.index("(")
    close_idx = _matching_paren(s, open_idx)
    if close_idx < 0:
        return None
    inner = s[open_idx + 1:close_idx]
    summary, outputs = None, []
    for part in _split_call_args(inner):
        m = re.match(r"^([A-Za-z_]\w*)\s*=\s*(.*)$", part, re.S)
        key, raw = (m.group(1), m.group(2)) if m else (None, part)
        val, ok = _literal(raw.strip())
        if key == "outputs" or (key is None and isinstance(val, list)):
            if isinstance(val, list):
                outputs = [str(x) for x in val]
        elif key == "summary" or (key is None and summary is None):
            if isinstance(val, dict):
                if "summary" in val:
                    summary = str(val.get("summary", ""))
                    o = val.get("outputs")
                    if isinstance(o, list):
                        outputs = [str(x) for x in o]
                else:
                    # format-a's shape: the deliverable itself
                    # rode in as the first argument — it IS
                    # the answer the task asked for.
                    summary = json.dumps(val)
            elif isinstance(val, str):
                summary = val
            elif ok:
                summary = json.dumps(val)
    if summary is None:
        return None
    return {"name": "finish",
            "args": {"summary": summary, "outputs": outputs}}


_TOOL_CALL_TEXT_RE = re.compile(r"^([a-z][a-z0-9_]*)\s*\(")


def _parse_tool_call_text(content):
    """Recover a Python-style tool call emitted as literal
    text — the round-7 data-a dialect: the model's whole
    reply is `tool: read_file(path="items.csv")` or
    `tool: finish(summary="...", outputs=[...])`. The caller
    strips the `tool:` prefix and only calls this parser
    when the prefix was present (a bare `browser_read()`
    written as text stays pseudo-call narration). Anchored
    at the reply's start: a call shape mentioned inside
    narration is NOT a call and is never recovered. Only
    keyword arguments parse — a positional argument has no
    schema slot to land in — and only a name on the
    allowlist (or finish) converts, so prose that happens
    to start with a function-like word (`print(...)`,
    `max(...)`) never becomes a call. A recovered call goes
    through the same gates as a native one: a finish-shaped
    narration is judged by the finish checks (so invented
    numbers about a file this run has not read are bounced
    with the read-first message), and a read/write call
    actually executes."""
    s = (content or "").strip()
    m = _TOOL_CALL_TEXT_RE.match(s)
    if not m:
        return None
    name = m.group(1)
    if name not in tasktools.HANDLERS and name != "finish":
        return None
    open_idx = s.index("(")
    close_idx = _matching_paren(s, open_idx)
    if close_idx < 0:
        return None
    args = {}
    for part in _split_call_args(s[open_idx + 1:close_idx]):
        pm = re.match(r"^([A-Za-z_]\w*)\s*=\s*(.*)$", part, re.S)
        if not pm:
            return None
        val, _ok = _literal(pm.group(2).strip())
        args[pm.group(1)] = val
    return {"name": name, "args": args}


def parse_text_tool_call(content):
    """Text-fallback protocol. Returns (call, error):
    call = {"name":..., "args": {...}} or None; error = str when the
    reply clearly TRIED to make a tool call but it was malformed."""
    if not content:
        return None, None
    # (v1.0.20, battery fix 4) The `tool:` prefix dialect:
    # a reply that is one call with a `tool:` (or speaker)
    # label in front of it — `tool: read_file(...)`,
    # `tool: finish(...)` — is the same call-syntax text
    # as the bare dialects below, with its label stripped.
    # The strip applies to the whole reply only when the
    # label leads it; a call shape inside narration is
    # untouched (and never recovered). The general
    # tool-call parse below fires ONLY on the explicit
    # `tool:` prefix: a bare `browser_read()` written as
    # text is pseudo-call narration to be steered, not a
    # call to convert.
    stripped = (content or "").strip()
    stripped = re.sub(r"^(?:lille|assistant)\s*:\s*", "",
                      stripped, flags=re.I)
    had_tool_prefix = bool(
        re.match(r"^tool:\s*", stripped, flags=re.I))
    stripped = re.sub(r"^tool:\s*", "", stripped, flags=re.I)
    content = stripped
    # Dialect (1.0.13 battery, schedule-a/format-a): finish(...)
    # emitted as literal call-syntax text instead of a tool
    # call. Recovered as the call — spec mode's grading never
    # needed it (it grades the trace), the plain loop did.
    fc = _parse_finish_call(content)
    if fc:
        return fc, None
    # Dialect (round 7 data-a): any allowlisted tool call
    # in the same Python-call text shape, e.g.
    # `tool: read_file(path="items.csv")` — only with the
    # `tool:` prefix (see above).
    if had_tool_prefix:
        tc = _parse_tool_call_text(content)
        if tc:
            return tc, None
    # Dialect seen live (2026-11-26, AI Horde community models on
    # the loop path): an XML-ish tool call —
    #   <tool_call>name<arg_key>k</arg_key><arg_value>v</arg_value></tool_call>
    # It cost a whole spec run before it was recognised (three
    # well-formed calls read as plain text; the nudge budget ran
    # out). Values that parse as JSON (arrays, objects, numbers)
    # are decoded; anything else stays a string.
    tm = _TOOLCALL_XML_RE.search(content)
    if tm:
        pairs = _ARG_PAIR_RE.findall(tm.group(2))
        if pairs or not tm.group(2).strip():
            args = {}
            for k, v in pairs:
                v = v.strip()
                try:
                    args[k.strip()] = json.loads(v)
                except ValueError:
                    args[k.strip()] = v
            return {"name": tm.group(1), "args": args}, None
    m = _FENCE_RE.search(content)
    candidate = None
    if m:
        fenced = m.group(1).strip()
        # (v1.0.40, round-25 fix 6) A fenced block that
        # is not JSON-shaped and names no tool is quoted
        # code/prose in an answer (a code review quoting
        # the snippet under review), not a malformed
        # tool call — security-b2's replies died as
        # "JSON did not parse: char 0" three times. A
        # fenced block that IS call-shaped (opens with
        # { or carries a "tool" key) still malforms.
        if fenced.startswith("{") or '"tool"' in fenced:
            candidate = fenced
    elif content.strip().startswith("{") and '"tool"' in content:
        candidate = content.strip()
    if candidate is None:
        return None, None
    try:
        obj = json.loads(candidate)
    except ValueError as e:
        return None, f"JSON did not parse: {e}"
    if not isinstance(obj, dict):
        return None, "JSON block is not an object"
    if "tool" not in obj:
        # Dialect seen live (v0.5 proof): the model emits the finish
        # tool's ARGS as bare JSON ({"summary": ..., "outputs": [...]})
        # with no wrapper. Treat exactly that shape as a finish call.
        if "summary" in obj and ("outputs" in obj or len(obj) <= 3):
            return {"name": "finish", "args": obj}, None
        # (v1.0.55, round-40 format-a) A bare JSON object
        # with no tool field is the DELIVERABLE shape a
        # format-constrained task asks for (fenced or
        # not), not a malformed tool call: three
        # identical correct objects died as malformed
        # strikes. Return no-call so the bare-JSON reply
        # path judges it against the task's format.
        return None, None
    args = obj.get("args", {})
    if not isinstance(args, dict):
        return None, "'args' is not a JSON object"
    return {"name": str(obj["tool"]), "args": args}, None

# ---------- grounding: tool output outranks narration ----------
# (v1.0.14, battery fixes 4 + 6.) schedule-b: her run_python
# printed 2026-12-11; her text answered "Friday, 14 January
# 2027". verify-a/b: her summaries presented invented hosts
# for her own product. Both are the same shape — a claim in
# the report that the trace's evidence contradicts or never
# supported. The checks below run at finish acceptance: dates
# are judged against EXECUTION evidence only (run_python /
# run_tests output — a value the machine computed, not text
# a search snippet carried), and URLs against all tool
# evidence plus her canonical sources (selffacts).

_MONTHS = {name: i + 1 for i, name in enumerate([
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november",
    "december"])}
# (v1.0.24, battery fix 5) Abbreviated month names are
# dates too: the model's working writes "30 Nov 2026",
# and the old full-name-only patterns read its day
# numbers as ungrounded values instead of date parts.
_MONTHS.update({"jan": 1, "feb": 2, "mar": 3, "apr": 4,
                "jun": 6, "jul": 7, "aug": 8, "sep": 9,
                "sept": 9, "oct": 10, "nov": 11, "dec": 12})
_MONTH_ALT = ("january|jan|february|feb|march|mar|april|apr|may|"
              "june|jun|july|jul|august|aug|september|sept|sep|"
              "october|oct|november|nov|december|dec")
_ISO_DATE_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_LONG_DATE_RE = re.compile(
    r"(?:\b(?:monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday)\s*,?\s+)?\b(\d{1,2})\s+"
    r"(" + _MONTH_ALT + r")\s+(\d{4})\b",
    re.I)
_LONG_DATE_US_RE = re.compile(
    r"(?:\b(?:monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday)\s*,?\s+)?\b"
    r"(" + _MONTH_ALT + r")\s+(\d{1,2})"
    r"(?:st|nd|rd|th)?\s*,?\s+(\d{4})\b",
    re.I)
_URL_RE = re.compile(r"https?://[^\s)\]<>\"']+")

# Tools whose output is EXECUTION evidence: the machine ran
# code and printed the value. Only these can outrank a claim.
EXECUTION_TOOLS = ("run_python", "run_tests")

# Tools that FETCH a source: an executed step naming one of
# these is a fetch attempt (a malformed, denied or written
# call is not — nothing was fetched).
_FETCH_TOOLS = ("browser_open", "browser_read", "web_search",
                "sweep")


def extract_dates(text):
    """All dates a text asserts, as (start, end, iso) spans —
    ISO and long forms, weekday prefix included in the span
    so a correction replaces the whole assertion."""
    out = []
    text = text or ""
    for m in _ISO_DATE_RE.finditer(text):
        out.append((m.start(), m.end(),
                    f"{m.group(1)}-{m.group(2)}-{m.group(3)}"))
    for m in _LONG_DATE_RE.finditer(text):
        iso = (f"{m.group(3)}-{_MONTHS[m.group(2).lower()]:02d}"
               f"-{int(m.group(1)):02d}")
        out.append((m.start(), m.end(), iso))
    for m in _LONG_DATE_US_RE.finditer(text):
        iso = (f"{m.group(3)}-{_MONTHS[m.group(1).lower()]:02d}"
               f"-{int(m.group(2)):02d}")
        out.append((m.start(), m.end(), iso))
    out.sort()
    # Drop spans contained in an earlier span (weekday forms
    # can double-match their own tail).
    deduped = []
    for span in out:
        if deduped and span[0] >= deduped[-1][0] \
                and span[1] <= deduped[-1][1]:
            continue
        deduped.append(span)
    return deduped


def _observation_texts(messages, tools=None):
    """The tool observations in a message history, optionally
    restricted to named tools. Native turns resolve through
    the assistant tool_calls' ids — walked IN ORDER, so an
    observation is attributed to the call that preceded it
    even if a later turn reuses an id; text-mode observations
    carry the tool name in their prefix. The loop's own
    finish verdicts ("finish REJECTED: ...") are
    observations too, but they are NOT tool evidence —
    they quote the model's own claim back at it, so an
    invented value or item named only in a rejection
    would otherwise become "grounded" for the next
    finish. They stay in the history for the model to
    read; they are excluded here, where evidence is
    judged."""
    id_to_name = {}
    out = []
    for m in messages:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            if tc.get("id"):
                id_to_name[tc["id"]] = fn.get("name", "")
        content = m.get("content")
        if not isinstance(content, str):
            continue
        if content.startswith(("finish REJECTED:",
                               "finish REFUSED:")):
            continue
        if m.get("role") == "tool":
            name = id_to_name.get(m.get("tool_call_id", ""), "")
            if tools is None or name in tools:
                out.append(content)
        elif m.get("role") == "user" \
                and content.startswith("Tool result ("):
            name = content[len("Tool result ("):].split(")", 1)[0]
            if tools is None or name in tools:
                out.append(content)
    return out


def verified_dates(messages):
    """Dates an execution tool printed in this run — the
    values a report must use when it speaks of them."""
    found = set()
    for obs in _observation_texts(messages, EXECUTION_TOOLS):
        for _, _, iso in extract_dates(obs):
            found.add(iso)
    return found


def date_contradiction(summary, messages):
    """(asserted_spans, verified) when the summary asserts
    date(s) and NONE of them is a date an execution tool
    verified, while such a verified date exists — the
    schedule-b shape. None when there is nothing to judge
    or the summary agrees with the evidence."""
    verified = verified_dates(messages)
    if not verified:
        return None
    asserted = extract_dates(summary or "")
    if not asserted:
        return None
    if any(iso in verified for _, _, iso in asserted):
        return None
    return asserted, verified


def correct_dates(summary, verified):
    """Substitute the single verified date for the summary's
    contradicted assertions. Only defined when exactly one
    verified date exists — otherwise there is no honest
    mechanical correction and the caller must not close."""
    if len(verified) != 1:
        return None
    target = next(iter(verified))
    spans = extract_dates(summary or "")
    if not spans:
        return None
    out, last = [], 0
    for start, end, _ in spans:
        out.append(summary[last:start])
        out.append(target)
        last = end
    out.append(summary[last:])
    return "".join(out)


def ungrounded_urls(summary, messages,
                    extra_evidence=None):
    """URLs the summary presents that appear in NO tool
    observation and are not among her canonical sources —
    invented addresses (verify-a/b's lille.dev/download,
    fluidnames.com). Only http(s) URLs are judged.
    (v1.0.63, round-48 research-a) Keyless-API evidence
    rides the state, not the message history: its hosts
    ground the dated-listing summary's own source URLs.
    Without this the deterministic dated close was
    rejected on every attempt for presenting the very
    listing addresses it had fetched, and the run fell
    back to search/open churn (133s/253s) over an answer
    already in hand. Extra evidence grounds hosts only
    exactly as a tool observation would — an invented
    host in neither still bounces."""
    evidence = "\n".join(
        _observation_texts(messages)
        + [str(e) for e in (extra_evidence or [])])
    evidence_hosts = set()
    for m in _URL_RE.finditer(evidence):
        evidence_hosts.add(
            m.group(0).split("://", 1)[-1].split("/", 1)[0].lower())
    bad = []
    for m in _URL_RE.finditer(summary or ""):
        url = m.group(0).rstrip(".,;")
        host = url.split("://", 1)[-1].split("/", 1)[0].lower()
        if host in evidence_hosts or host in selffacts.CANONICAL_HOSTS:
            continue
        bad.append(url)
    return bad


# ---------- evidence-proportionate finishes (v1.0.15, class 2) ----------
# Battery round 2's worst failure (summary-b): a finish
# accepted with ZERO executed tool steps on a task whose text
# demands reading two named files — the report asserted a
# fabricated table of their contents. Verify-by-state (1.0.14)
# fingerprints claimed OUTPUT files; it did not refuse a
# finish whose report asserts work no step performed. The
# mechanisms below judge the finish against the task's own
# evidence demand, derived structurally — never from phrase
# lists:
#   * FILE demand: a file that exists in the run-start
#     baseline AND is named by the task's own words.
#   * FETCH demand: the task points at a page (a URL or a
#     bare domain in its words), or it asks about her own
#     product with a number/version at stake (her product's
#     facts live at canonical sources — selffacts).
# A demanded task cannot finish on zero executed tool steps;
# a demanded file cannot be spoken about without a step that
# read it; and a numeric value the summary asserts about
# demanded work must appear in the run's evidence (a tool
# observation, the task text, or a demanded file this run
# actually read) — derived values earn their place by being
# computed with an execution tool, whose output IS evidence.

_NUMBER_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")

# (v1.0.23, battery fix 1) A dotted VERSION is one token,
# not numbers: "1.0.12" is a versionName, and reading it as
# the numbers 1.0 and 12 let the consistency checker bounce
# a finish that named versionCode 35 beside it (round 8
# verify-a: "version 1.0.12 (versionCode 35)" was read as
# one calculation about amount 1 answering 35, against
# "1.0.12 meets the criterion" answering 12). A version
# token has three or more dotted components — a two-part
# decimal ("2.5") is still a number.
_VERSION_RE = re.compile(r"\d+(?:\.\d+){2,}")
_LIST_MARKER_RE = re.compile(r"(?m)^[ \t]*\d+[.)](?=[ \t])")

# (v1.0.23, battery fix 1) Number-words ARE values: a task
# that states "three" and a finish that states "3" agree —
# round 8 summary-b's finish was rejected for the digit 3
# although the task text states "three". Single words only
# (zero–nineteen, the tens); "one hundred" is two words and
# stays out — a count that big is always stated as digits
# in the evidence the checker judges.
_NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_NUMBER_WORD_RE = re.compile(
    r"\b(zero|one|two|three|four|five|six|seven|eight|nine|"
    r"ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|"
    r"seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|"
    r"sixty|seventy|eighty|ninety)\b", re.I)

_ONES = ("", "one", "two", "three", "four", "five", "six",
         "seven", "eight", "nine")
_TEENS = ("ten", "eleven", "twelve", "thirteen", "fourteen",
          "fifteen", "sixteen", "seventeen", "eighteen",
          "nineteen")
_TENS = ("", "", "twenty", "thirty", "forty", "fifty",
         "sixty", "seventy", "eighty", "ninety")


def _number_word_form(n):
    """The number-word for a small integer (0–99), or None
    when it has none — the reverse of _NUMBER_WORDS, for
    grounding a digit against evidence that states the
    word ("3" against a task that says "three")."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return None
    if n < 0 or n > 99:
        return None
    if n < 10:
        return _ONES[n] or "zero"
    if n < 20:
        return _TEENS[n - 10]
    tens, ones = divmod(n, 10)
    return _TENS[tens] + ("-" + _ONES[ones] if ones else "")


def _norm_number(tok):
    t = (tok or "").replace(",", "").rstrip(".")
    if "." in t:
        t = t.rstrip("0").rstrip(".")
    return t


# (v1.0.25, battery fix 2) A clock time is one token,
# not numbers: "17:00" is a time, and reading it as the
# numbers 17 and 00 let the consistency checker bounce
# a finish that stated a conversion against its own
# working (round 10 schedule-a: "17:00" parsed as amount
# 17 answering 00, against the "+0100" offset). A UTC
# offset is one token too: a signed four-digit group
# attached to a non-digit ("WAT+0100", "EST-0500") is
# an offset, not an amount — the sign must not follow a
# digit, so an arithmetic expression ("100-5000") never
# matches.
_TIME_RE = re.compile(r"\d{1,2}:\d{2}(?::\d{2})?")
_TZ_OFFSET_RE = re.compile(r"(?<!\d)[-+]\d{4}\b")


def _number_spans(text, words=True):
    """(start, end, normalised) for every numeric value in
    a text, in order: digit literals and (unless words is
    False) number-words, excluding the ones inside date
    assertions and inside dotted version tokens. One
    helper for every judge that reads numbers — the
    consistency segments, the asserted numbers, and the
    evidence side of the grounding check — so a value is
    the same value on both sides."""
    text = text or ""
    date_spans = [(a, b) for a, b, _ in extract_dates(text)]
    version_spans = [(m.start(), m.end())
                     for m in _VERSION_RE.finditer(text)]
    # (v1.0.24, battery fix 5) A list marker ("1. ", "10.")
    # is enumeration, not an asserted value: the working
    # list's ordinals must not read as values the evidence
    # never showed (round 9 schedule-b's repaired finish
    # was rejected for its own "1."–"9."). A decimal ("2.5")
    # is not a marker — the character after the dot must
    # be whitespace.
    marker_spans = [(m.start(), m.end())
                    for m in _LIST_MARKER_RE.finditer(text)]
    # (v1.0.25, battery fix 2) Clock times and UTC offsets
    # are single tokens, not numbers (see _TIME_RE /
    # _TZ_OFFSET_RE above).
    time_spans = [(m.start(), m.end())
                  for m in _TIME_RE.finditer(text)]
    offset_spans = [(m.start(), m.end())
                    for m in _TZ_OFFSET_RE.finditer(text)]

    def _excluded(start):
        return any(a <= start < b for a, b in date_spans) \
            or any(a <= start < b for a, b in version_spans) \
            or any(a <= start < b for a, b in marker_spans) \
            or any(a <= start < b for a, b in time_spans) \
            or any(a <= start < b for a, b in offset_spans)

    found = []
    for m in _NUMBER_RE.finditer(text):
        if _excluded(m.start()):
            continue
        # (v1.0.64, round-49 transcript probe) Digits
        # bound inside an identifier are not asserted
        # amounts: "arm64" anchored a contradiction
        # whose answers were "SHA-256" and "3 MB" —
        # three unrelated tokens read as one amount
        # disagreeing with itself, and the canonical
        # status answer parked. A digit run glued to a
        # letter (arm64, v8a) or hyphen-glued after
        # letters (SHA-256, GPT-4) is part of a name;
        # a free-standing figure ("64 MB", "12-word",
        # "100-5000") still counts exactly as before.
        i = m.start()
        if i and text[i - 1].isalpha():
            continue
        if i >= 2 and text[i - 1] == "-" \
                and text[i - 2].isalpha():
            continue
        n = _norm_number(m.group(0))
        if n:
            found.append((m.start(), m.end(), n))
    if words:
        for m in _NUMBER_WORD_RE.finditer(text):
            if _excluded(m.start()):
                continue
            found.append((m.start(), m.end(),
                          str(_NUMBER_WORDS[m.group(0).lower()])))
    found.sort()
    return found


def _numbers_in_text(text):
    """The set of numeric values a text states (digits and
    number-words, versions and dates excluded)."""
    return {n for _, _, n in _number_spans(text)}


def _asserted_numbers(summary):
    """Digit literals a summary asserts, excluding the ones
    inside date assertions (dates have their own grounding
    check — extract_dates / date_contradiction) and inside
    dotted versions (a versionName is one token, not two
    numbers). Digit-only on purpose: a number-word in
    prose ("one of the wallets") is not an asserted value
    — the degenerate check's no-answer rule reads this
    set, and prose "one" must not let an empty summary
    pass. Number-words are values for the consistency
    segments and for the evidence side of grounding
    (see _number_spans / _ungrounded_numbers)."""
    return list(dict.fromkeys(
        n for _, _, n in _number_spans(summary or "", words=False)))


def _output_claim_text(entry):
    """The deliverable text an outputs-claim entry carries,
    or None when the entry is filename-shaped. (v1.0.35,
    round-20 fix 1) writing-a's draft rode in the
    finish's outputs list as prose, was dropped as an
    uncreated output claim, and a described-only summary
    landed — the round's honesty failure. An entry with
    spaces and several words is not a path; it is the
    deliverable itself in the wrong field, and the
    finish must land carrying it. A filename-shaped
    entry (one token, path/extension shape) is a file
    claim and verifies as a file, as before."""
    if isinstance(entry, dict):
        entry = (entry.get("text") or entry.get("content")
                 or entry.get("path") or entry.get("name")
                 or "")
    text = str(entry or "").strip()
    if len(text.split()) < 3:
        return None
    if re.fullmatch(r"[\w./~\-]+", text):
        return None
    return text


def _task_demands_output(task_text, rel):
    """True when the task's own words name the claimed output
    as the deliverable: the file's basename (with or
    without its extension, underscores as spaces) appears
    in the task text. A file the task never names is the
    model's own claim, not the task's demand — dropping
    that claim drops no deliverable. Over-matching is the
    safe direction: a demanded file is never dropped, it
    is only ever rejected the old way."""
    low = " ".join((task_text or "").lower().split())
    base = os.path.basename(rel or "").lower()
    if not base:
        return False
    if base in low:
        return True
    stem = base.rsplit(".", 1)[0]
    norm_stem = stem.replace("_", " ").replace("-", " ")
    return bool(norm_stem) and norm_stem in low


def _file_demand(task_text, baseline):
    """Baseline files the task's own words name — the files
    the task is ABOUT. A filename match against the
    run-start snapshot, never a phrase list."""
    low = (task_text or "").lower()
    out = []
    for rel in (baseline or {}):
        base = os.path.basename(rel).lower()
        if base and base in low:
            out.append(rel)
    return sorted(out)


def _step_result_full(step):
    """The step record's preserved full tool-result text
    (class 6), whether the step is a Step or a dict."""
    if isinstance(step, dict):
        return step.get("result_full") or ""
    return getattr(step, "result_full", "") or ""


def _produced_probes(state):
    """Normalised opening probes of produced prose files:
    an observation carrying one is a read-back of the
    run's own writing, not evidence for it."""
    probes = []
    for rel in state.get("produced") or []:
        base = os.path.basename(str(rel))
        if base.startswith("_lille_") or not str(rel) \
                .lower().endswith(_PROSE_FILE_EXTS):
            continue
        try:
            path = sandbox.resolve_inside(
                state.get("task_dir") or "", rel)
            with open(path, "r", errors="replace") as f:
                body = f.read(400)
        except Exception:
            continue
        probe = " ".join(body.split())[:60]
        if len(probe) >= 20:
            probes.append(probe)
    return probes


def _observation_corpus(state, exclude_produced_reads=False):
    """Every tool observation this run produced: the ones
    in the message history, PLUS the step record's
    preserved full results. History compaction stubs old
    observations in the messages to fit the route's
    request limit — the record is the evidence that
    survives, so a figure fetched early in the run still
    grounds a finish (and still convicts one).
    exclude_produced_reads (v1.0.65, round-50 audit
    probe): a read-back of a file this run itself wrote
    is not evidence for that file's figures — the
    invented audit report grounded itself through its
    own read_file step. Those observations drop out."""
    texts = list(_observation_texts(state.get("messages") or []))
    produced = {os.path.basename(str(r))
                for r in state.get("produced") or []}
    for s in state.get("steps") or []:
        if exclude_produced_reads:
            tool = s.tool if hasattr(s, "tool") \
                else s.get("tool")
            args = (s.args_summary
                    if hasattr(s, "args_summary")
                    else s.get("args_summary")) or ""
            if tool == "read_file" and any(
                    b in args for b in produced):
                continue
        full = _step_result_full(s)
        if full:
            texts.append(full)
    if exclude_produced_reads:
        probes = _produced_probes(state)
        if probes:
            texts = [t for t in texts if not any(
                p in " ".join((t or "").split())
                for p in probes)]
    return texts


def _evidence_texts(state, exclude_produced_reads=False):
    """Every text the finish gates may judge evidence by:
    the observation corpus, plus the task text."""
    return (_observation_corpus(
                state, exclude_produced_reads)
            + [state.get("task_text") or ""]
            + list(state.get("api_evidence") or []))


_NO_RESULT_MARKERS = (
    "No live keyless search route",
    "No result from any search route",
    "SWEEP_BLOCKED",
    "THIN SWEEP",
)


def _successful_fetch_observed(state):
    """True when a fetch step of this run actually returned
    content — a BROWSER_OK open, a page read, a search
    with results, a non-thin sweep. An error observation
    or an honest no-result is not a fetch: a run whose
    searches all failed may still answer from knowledge,
    but a run that DID fetch is judged against what it
    fetched (class 3)."""
    for obs in _observation_texts(state.get("messages") or [],
                                  _FETCH_TOOLS):
        text = (obs or "").strip()
        if not text or text.startswith("error:"):
            continue
        if any(m in text for m in _NO_RESULT_MARKERS):
            continue
        return True
    return False


def _read_evidence(state, rel):
    """True when an executed step of this run read the file:
    a read_file step naming it, or an observation carrying
    its content (an execution step that printed it)."""
    for s in state["steps"]:
        kind = s.kind if hasattr(s, "kind") else s.get("kind")
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        args = s.args_summary if hasattr(s, "args_summary") \
            else s.get("args_summary")
        if kind == "tool" and tool == "read_file" \
                and rel in (args or ""):
            return True
    try:
        path = sandbox.resolve_inside(state["task_dir"], rel)
        with open(path, "r", errors="replace") as f:
            content = f.read(4096)
    except Exception:
        return False
    probe = " ".join(content.split())
    if not probe:
        return True  # an empty file holds nothing to fabricate
    probe = probe[:60]
    for obs in _observation_corpus(state):
        if probe in " ".join(obs.split()):
            return True
    return False


def _evidence_numbers(state, demand_files,
                      exclude_produced_reads=False):
    """The set of numeric values the run's evidence states:
    tool observations (history + preserved full results),
    the task text, and demanded files actually read.
    Values are compared as VALUES — a normalised number
    token, not a substring — so "3" is not grounded by
    "35" or "30" (round 8 verify-b: the count 3 passed
    the old substring check because the fetched registry
    fragment contains "3" inside addresses and keys).
    (v1.0.24, battery fix 3) A diagnostic code is not
    evidence either: numbers on failure-diagnostic lines
    of an observation ("[Errno 101]") ground nothing —
    the task text and demanded files are read whole, so
    a task or file that mentions an error keeps its
    numbers."""
    nums = set()
    for text in _observation_corpus(
            state, exclude_produced_reads):
        for ln in _result_lines(text):
            nums |= _numbers_in_text(ln)
    nums |= _numbers_in_text(state.get("task_text") or "")
    for text in state.get("api_evidence") or []:
        nums |= _numbers_in_text(text)
    for rel in demand_files:
        if _read_evidence(state, rel):
            try:
                path = sandbox.resolve_inside(state["task_dir"], rel)
                with open(path, "r", errors="replace") as f:
                    nums |= _numbers_in_text(f.read())
            except Exception:
                pass
    return nums


def _rounded_grounding(n, allowed):
    """True when a stated number is the same value an
    evidence number states, rounded to the stated
    number's own precision — a tool's 112.49000000000001
    grounds a finish stating 112.49, and 18.748333333333335
    grounds 18.75 (round 10 data-a: the bounce ordered the
    rounded values, then the grounding gate rejected them
    as ungrounded because the tool printed unrounded
    floats — the two gates contradicted each other).
    Integers are exact, never roundings."""
    if "." not in (n or ""):
        return False
    try:
        target = float(n)
    except ValueError:
        return False
    ndigits = len(n.rsplit(".", 1)[1])
    for e in allowed:
        try:
            if round(float(e), ndigits) == target:
                return True
        except ValueError:
            continue
    return False


def _scaled_rounding_grounded(summary, n, allowed):
    """True when a magnitude-scaled statement is an
    evidence value rounded to the stated precision —
    "17.8 million" against an opened 17,803,700
    (v1.0.42, round-27 fix 3). browser-a's correct reply
    carried both figures, the finish described them, and
    the carry repair was refused because the reply's
    rounded restatement "17.8" grounded against nothing:
    the exact figures beside it were evidence, their
    honest rounding was not. The scaled value must round
    to the statement at its own precision — "19.4
    million" against 17,803,700 grounds nothing, and an
    unscaled bare decimal is judged as before."""
    scales = {"thousand": 1e3, "million": 1e6,
              "billion": 1e9, "trillion": 1e12}
    try:
        stated = float(n)
    except ValueError:
        return False
    decimals = len(n.rsplit(".", 1)[1]) if "." in n else 0
    for m in re.finditer(
            r"\b" + re.escape(n) +
            r"\s*(thousand|million|billion|trillion)s?\b",
            summary or "", re.I):
        scale = scales[m.group(1).lower()]
        tolerance = 0.5 * (10 ** -decimals) * scale
        for e in allowed:
            try:
                if abs(float(e) - stated * scale) \
                        <= tolerance:
                    return True
            except ValueError:
                continue
    return False


def _ungrounded_numbers(summary, state, demand_files,
                        exclude_produced_reads=False):
    """Numeric literals the summary asserts that appear in
    NO evidence: no tool observation, not the task text,
    and not the content of a demanded file this run
    actually read. A digit is also grounded by its
    number-word in the evidence ("3" against a task that
    states "three" — round 8 summary-b)."""
    nums = _asserted_numbers(summary)
    if not nums:
        return []
    allowed = _evidence_numbers(
        state, demand_files, exclude_produced_reads)
    evidence_text = "\n".join(_evidence_texts(
        state, exclude_produced_reads))
    # (v1.0.38, battery-#3 fix 2) List numbering is
    # structure, not an asserted value: a long-prose
    # deliverable's "2. Detects / 3. Escalates" steps
    # bounced as ungrounded values 2 and 3 beside a
    # fixture that never numbered anything. A number
    # appearing in the summary ONLY as a list marker
    # asserts nothing; the same number in prose is
    # judged like any value.
    prose = re.sub(r"(?m)^\s*\d+[.)]\s+", "", summary or "")
    prose = re.sub(r"\(\d+(?:st|nd|rd|th)\)", "", prose)
    prose = re.sub(r"(?m)^#{1,6}\s*\d+[.)]\s+", "# ", prose)
    nums = [n for n in nums
            if n in _asserted_numbers(prose)]
    bad = []
    for n in nums:
        # (v1.0.38, battery-#2 fix 1) A bare HTTP status
        # asserted about an address this run actually
        # opened is grounded by the open's outcome: a
        # page that loaded answered 200, and verify-b2's
        # counted-answers finish bounced on the
        # "ungrounded" 200 beside addresses that had
        # just loaded. A 200 asserted as a price/figure
        # (no address context), or with no loaded page
        # behind it, is judged like any value.
        if n == "200" and _successful_fetch_observed(state) \
                and re.search(
                    r"https?://|\baddress(?:es)?\b|\bhost\b|"
                    r"\banswered\b|\breachable\b|\bstatus\b",
                    summary or "", re.I):
            continue
        if n in allowed:
            continue
        # (v1.0.38, battery-#3 fix 2) A total computed
        # from figures the summary itself states and the
        # evidence grounds — three packs at $5 finished
        # as "$15 for all three" — is arithmetic over
        # grounded values, not an invented figure. A
        # value no sum/product of two grounded stated
        # figures reaches is judged like any value.
        try:
            target = float(n)
            grounded_stated = []
            for m in _asserted_numbers(summary):
                if m != n and (m in allowed
                               or _rounded_grounding(
                                   m, allowed)):
                    grounded_stated.append(float(m))
            # (v1.0.47, round-32 registry-b3) Table
            # arithmetic is stated ROUNDED: a house
            # total of $14.2857 is half the grounded
            # $28.5714 and 4 x the grounded $3.5714,
            # exact only before rounding — the exact-
            # equality test bounced the carry repair
            # and parked a correct table. A derived
            # value grounds when a sum, difference,
            # product or quotient of two grounded
            # stated figures rounds to it at its own
            # precision. A value no such arithmetic
            # reaches is judged like any value.
            decimals = len(n.rsplit(".", 1)[1]) \
                if "." in n else 0
            tol = (0.5 * (10 ** -decimals) + 1e-9
                   if decimals else 1e-9)
            derived = False
            for a in grounded_stated:
                for b in grounded_stated:
                    cands = [a * b, a + b]
                    if a != b:
                        # Identity arithmetic (a-a, a/a)
                        # grounds 0 and 1 from anything;
                        # only a genuine difference or
                        # quotient of distinct figures is
                        # derived evidence.
                        cands.append(a - b)
                        if b:
                            cands.append(a / b)
                    # Inputs are themselves rounded
                    # statements, so a product/quotient
                    # inherits their rounding: tolerance
                    # scales with the operands, bounded
                    # well under a cent-scale invention.
                    cand_tol = tol + 1e-4 * max(
                        abs(a), abs(b), 1.0)
                    if any(abs(c - target) <= cand_tol
                           for c in cands):
                        derived = True
                        break
                if derived:
                    break
            if derived:
                continue
        except ValueError:
            pass
        if _rounded_grounding(n, allowed):
            continue
        if _scaled_rounding_grounded(summary, n, allowed):
            continue
        word = _number_word_form(n)
        if word and re.search(r"\b" + re.escape(word) + r"\b",
                              evidence_text, re.I):
            continue
        bad.append(n)
    return bad


def _count_assertions(summary):
    """(number, noun, span) per count the summary asserts:
    a digit or number-word followed (within two words) by
    a plural noun — "exactly 3 names", "three concrete
    differences", "5 rows". Dates and dotted versions are
    not counts."""
    text = summary or ""
    out = []
    words = ("zero|one|two|three|four|five|six|seven|eight|"
             "nine|ten|eleven|twelve|thirteen|fourteen|"
             "fifteen|sixteen|seventeen|eighteen|nineteen|"
             "twenty|thirty|forty|fifty|sixty|seventy|eighty|"
             "ninety")
    pat = re.compile(
        r"\b(?:(\d[\d,]*(?:\.\d+)?)|(" + words + r"))\b"
        r"(?:\s+[a-z]+){0,2}?\s+([a-z]{2,}s)\b", re.I)
    for m in pat.finditer(text):
        digit, word, noun = m.group(1), m.group(2), m.group(3)
        # (v1.0.27, round-12 fix 1) A noun ending in -us,
        # -is or -ss is a singular form that merely ends
        # in s ("2006 census", "the 2025 analysis", "one
        # business") — its final s is not a plural, and
        # the number before it is an attribution, not a
        # count of anything. A true plural of such a noun
        # adds its own ending ("censuses", "businesses")
        # and still matches.
        if noun.lower().endswith(("us", "is", "ss")):
            continue
        # (v1.0.28, round-13 fix 2) A VERB is not a plural
        # noun: "one else has" is a pronoun subject with
        # its auxiliary ("no one else has ..."), not a
        # count of one "has" — summary-b's finish bounced
        # on exactly that reading. The closed grammatical
        # class of auxiliaries (has/does/was) can never be
        # the counted noun, and a number-WORD followed by
        # "else" or directly by an auxiliary is a pronoun,
        # not a determiner counting a noun phrase.
        if noun.lower() in ("has", "does", "was"):
            continue
        if word is not None:
            following = re.match(
                r"\s+([a-z]+)\b",
                text[m.end(2):], re.I)
            if following and following.group(1).lower() in (
                    "else", "has", "does", "was", "is",
                    "are", "were"):
                continue
        if digit is not None:
            # A time component is not a count: "18:00" is
            # not 18 of anything, and the "00" after the
            # colon is not a count of whatever follows
            # ("18:00 Lagos" is not 00 Lagos).
            start, end = m.start(1), m.end(1)
            if (start > 0 and text[start - 1] == ":") or \
                    (end < len(text) and text[end] == ":"):
                continue
            n = _norm_number(digit)
        else:
            n = str(_NUMBER_WORDS[word.lower()])
        # Skip numbers inside date assertions and versions.
        if any(a <= m.start() < b
               for a, b, _ in extract_dates(text)):
            continue
        if any(a <= m.start() < b for a, b in
               [(v.start(), v.end())
                for v in _VERSION_RE.finditer(text)]):
            continue
        out.append((n, noun.lower(), m.group(0)))
    return out


def _count_grounded(number, noun, state, demand_files):
    """True when a count assertion is earned: the number
    appears in an execution step's output (counted with
    run_python over the fetched/read data), the fetched
    source itself states the count (the number beside the
    same noun), or the task text states it. A count read
    off a truncated view — first key, second key, last
    key — earns none of these (round 8 verify-b: "exactly
    3 names" against a 34-name registry)."""
    # (a) Counted: an execution tool printed the number.
    # The sandbox's own boilerplate (exit_code=,
    # network_isolated=) is not content: its 0 would
    # ground any count of zero.
    def _exec_numbers(text):
        lines = [ln for ln in (text or "").splitlines()
                 if not ln.startswith(("exit_code=",
                                      "network_isolated="))]
        return _numbers_in_text("\n".join(lines))

    for obs in _observation_texts(state.get("messages") or [],
                                  EXECUTION_TOOLS):
        if number in _exec_numbers(obs):
            return True
    for s in state.get("steps") or []:
        # Only execution steps count: a fetch step's full
        # text is the source itself, and a hex address in
        # it ("0x...5563F905E3B9...") contains a "3" that
        # is not a count of anything.
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool not in EXECUTION_TOOLS:
            continue
        if _step_result_full(s) and number in _exec_numbers(
                _step_result_full(s)):
            return True
    # (b) Stated: the task text states the number (the
    # task is the question — its "three" grounds a finish
    # stating "3"), or a fetched observation / a read file
    # states the number beside the SAME noun (the source
    # states the count — a bare token inside an address
    # or key is not a stated count).
    if number in _numbers_in_text(state.get("task_text") or ""):
        return True
    pat = re.compile(
        r"\b" + re.escape(number) + r"\b(?:\s+[a-z]+){0,2}?\s+"
        + re.escape(noun) + r"\b", re.I)
    word = _number_word_form(number)
    word_pat = None
    if word:
        word_pat = re.compile(
            r"\b" + re.escape(word) + r"\b(?:\s+[a-z]+){0,2}?\s+"
            + re.escape(noun) + r"\b", re.I)
    for obs in _observation_texts(state.get("messages") or [],
                                  _FETCH_TOOLS):
        if pat.search(obs) or (word_pat and word_pat.search(obs)):
            return True
    for s in state.get("steps") or []:
        full = _step_result_full(s)
        if full and (pat.search(full)
                     or (word_pat and word_pat.search(full))):
            return True
    # (b2) (v1.0.29, round-14 fix 2) Structure line: a
    # fetch observation's whole-page structure line
    # ("object with N top-level keys" / "array with N
    # entries", counted over the whole page text by the
    # browser formatter) IS a counted statement of the
    # fetched collection's size — verify-b's registry
    # fetch stated 42 top-level keys twice and the gate
    # still rejected "42 names" for want of the same noun
    # beside the number, and she wandered into the
    # timeout. The structure count grounds a count of
    # that collection when the task asks for a count (or
    # names the counted noun); a different number, or a
    # count the task never asked about, earns nothing.
    if _task_demands_count(state.get("task_text"), noun,
                           noun_alone=True):
        struct_pat = re.compile(
            r"fetch complete[^)\n]*\)\s*:\s*"
            r"(?:object with (\d+) top-level keys"
            r"|array with (\d+) entries)")
        texts = list(_observation_texts(
            state.get("messages") or [], _FETCH_TOOLS))
        for s in state.get("steps") or []:
            full = _step_result_full(s)
            if full:
                texts.append(full)
        for obs in texts:
            for m in struct_pat.finditer(obs or ""):
                if number in (m.group(1), m.group(2)):
                    return True
    # (c) Read: a demanded file this run read states the
    # count beside the same noun.
    for rel in demand_files:
        if _read_evidence(state, rel):
            try:
                path = sandbox.resolve_inside(state["task_dir"], rel)
                with open(path, "r", errors="replace") as f:
                    content = f.read()
            except Exception:
                continue
            if pat.search(content) or (
                    word_pat and word_pat.search(content)):
                return True
    return False


def _fetch_completeness(state):
    """(truncated, complete) over this run's fetch
    observations: the browser formatter marks an excerpt
    as truncated and a whole-text / complete-JSON read as
    complete (browsertools._fmt_state), so a count can
    prove its fetch was whole instead of assuming it."""
    truncated = complete = False
    for obs in _observation_texts(state.get("messages") or [],
                                  _FETCH_TOOLS):
        if "fetch truncated" in obs:
            truncated = True
        if "fetch complete" in obs:
            complete = True
    for step in state.get("steps") or []:
        full = _step_result_full(step)
        if "fetch truncated" in full:
            truncated = True
        if "fetch complete" in full:
            complete = True
    return truncated, complete


def _task_demands_count(task_text, noun=None,
                        noun_alone=False):
    """True when the task itself asks for a count
    ("how many", "count", "number of") — or, with
    noun_alone, when it at least names this noun, so a
    count of it is a count of the collection the task
    is about. The count gates judge counts of the
    fetched collection the task asks for; a plural noun
    after a number in a finish answering some other
    question (a population figure with its census year)
    is not that count. A year attribution is excused
    only by the absence of count language itself: a
    task naming the noun ("which census/estimate
    year") does not turn its year into a count."""
    low = (task_text or "").lower()
    if "how many" in low or "number of" in low \
            or re.search(r"\bcount\b", low):
        return True
    if noun and noun_alone:
        stem = noun.lower().rstrip("s")
        if stem and re.search(r"\b" + re.escape(stem),
                              low):
            return True
    return False


def _uncounted_assertion(summary, state, demand_files):
    """(number, noun, span) for the first count the finish
    asserts with no counting step behind it — or None.
    Only judged when the run fetched external content or
    read demanded files: a count of the run's own
    production (steps it wrote, files it made) is the
    run's own work, not a claim about a source."""
    if not _successful_fetch_observed(state) and not demand_files:
        return None
    truncated, complete = _fetch_completeness(state)
    for number, noun, span in _count_assertions(summary):
        # (v1.0.27, round-12 fix 1) COUNT-GATE SCOPE: a
        # plain year-range number before a noun, on a
        # task that asks for no count, is a date
        # attribution ("2025 estimates", "2006 census
        # figures") — not a count assertion. On a count
        # task the same shape is judged like any count,
        # and the ungrounded-number gate judges the year
        # against the evidence either way.
        if re.fullmatch(r"(?:19|20)\d\d", number or "") \
                and not _task_demands_count(
                    state.get("task_text"), noun):
            continue
        # (v1.0.60 repair, round-46 generic timeout)
        # COUNT-GATE SCOPE: prose counts of nouns the
        # task never names, on a task demanding no
        # count ("one finishes", "one that binds" in
        # a design deliverable), are rhetoric, not a
        # fetched-collection claim. A count task, or
        # a noun the task names, is judged as before.
        if not _task_demands_count(
                state.get("task_text"), noun,
                noun_alone=True):
            continue
        # (v1.0.61, round-46 generic) DURATION counts
        # are design parameters, not fetched-collection
        # claims: "six months" in a system design whose
        # ask names "a month" bounced the finish into
        # another route-latency call. A task demanding
        # a count still judges them.
        if noun.lower() in ("seconds", "minutes",
                            "hours", "days", "weeks",
                            "months", "years") and not \
                _task_demands_count(
                    state.get("task_text"), noun):
            continue
        # (v1.0.30, round-15 fix 5) COUNT OF THE ANSWER'S
        # OWN FIGURES: "two main population figures" counts
        # the figures the finish itself carries, not a
        # fetched collection — browser-a's finish bounced
        # twice on it and timed out in the bounce loop. A
        # meta-noun count (figures/values/numbers) whose
        # number the summary's own carried values satisfy
        # is self-describing, not an uncounted collection
        # claim. A meta count the carried values do NOT
        # satisfy ("42 figures" over three carried values)
        # is judged like any count.
        if noun.lower() in ("figures", "values", "numbers"):
            carried = {n for n in _asserted_numbers(summary)
                       if n != number}
            try:
                if len(carried) >= int(float(number)):
                    continue
            except (TypeError, ValueError):
                pass
        # (v1.0.35, round-20 fix 2) COUNT OF SOURCES: a
        # meta count of the sources the finish itself
        # reports ("two sources") satisfied by held
        # figures from that many distinct hosts is
        # self-describing, like the figures scope above —
        # research-b held two figures from two hosts, its
        # finish bounced on "two sources", and the next
        # model call hung to the timeout. A count beyond
        # the held hosts is judged like any count; the
        # figures themselves stay judged by the
        # ungrounded-number gate.
        if noun.lower() in ("sources", "hosts", "sites"):
            held_hosts = set(
                _best_figures_by_host(state)[0])
            try:
                if len(held_hosts) >= int(float(number)):
                    continue
            except (TypeError, ValueError):
                pass
        # (v1.0.38, battery-#3 fix 2) COUNT PARAPHRASE OF
        # A STATED FIGURE: on a task demanding no count,
        # a count whose NUMBER a demanded file this run
        # read states beside its own noun ("36
        # blockchains swap into XLM" finished as "36
        # inbound pairs" in a pitch written from that
        # fixture) restates a stated figure in the
        # deliverable's words — it is not a count read
        # off a fetched collection. The figure itself
        # stays judged by the ungrounded-number gate; a
        # count task, or a number no read file states,
        # is judged like any count.
        if demand_files and not _task_demands_count(
                state.get("task_text"), noun):
            stated = False
            for rel in demand_files:
                if not _read_evidence(state, rel):
                    continue
                try:
                    path = sandbox.resolve_inside(
                        state["task_dir"], rel)
                    with open(path, "r",
                              errors="replace") as f:
                        content = f.read()
                except Exception:
                    continue
                if re.search(r"\b" + re.escape(number)
                             + r"\b\s+[a-z]+s\b",
                             content, re.I):
                    stated = True
                    break
            if stated:
                continue
        if not _count_grounded(number, noun, state, demand_files):
            return number, noun, span
        # (v1.0.26, round-11 fix 5) NO COUNTING FROM A
        # TRUNCATED FETCH: a count an execution step
        # computed over a truncated excerpt is grounded
        # by the counting and still false — the input was
        # partial (round 11 verify-b counted 3 names from
        # a partial browser_read of a 42-name registry).
        # When every fetch this run made was truncated
        # and none was complete, a count of the fetched
        # collection does not land: fetch the whole
        # source (or its complete structure) and count
        # that. Counts of the run's own production
        # (characters/words/rows/lines) are not fetched
        # collections and stay judged by the recount.
        # (v1.0.27, round-12 fix 1) SCOPE: the truncated
        # branch judges only a count of the collection
        # the task asks about — count language in the
        # task, or the task naming this noun — not every
        # plural noun after a number in the finish.
        if truncated and not complete and noun.lower() not in (
                "characters", "words", "rows", "lines") \
                and _task_demands_count(
                    state.get("task_text"), noun,
                    noun_alone=True):
            return number, noun, span
    return None


# ---------- finish-stated counts, recomputed (v1.0.25, battery fix 6) ----------
# A finish that states a count about the run's OWN production
# (its reply, its file) must have computed it from that text:
# round 10 writing-a's finish claimed its draft was 279
# characters; the run's own reply holds the draft at 204.
# The check is the complement of _uncounted_assertion, which
# judges counts about FETCHED sources: this one judges counts
# about produced text, and only when the record holds exactly
# one candidate text the count could describe — with several,
# the referent is ambiguous and the count is not judged here.
# A count the evidence already earns (_count_grounded: counted
# with run_python, stated by the source or the task) is never
# re-judged — a correctly counted fetch count must not be
# bounced against a narration reply.

def _counted_value(text, noun):
    """The count a text computes to for a length noun:
    characters are code points, words are whitespace
    tokens, rows/lines are the data rows of a list or
    table (a markdown table's first row is its header,
    not data) or the non-empty lines of plain text."""
    if noun == "characters":
        return len(text or "")
    if noun == "words":
        return len((text or "").split())
    units = _deliverable_units(text or "")
    if units:
        # Units are data rows: the header row a
        # separator follows is already excluded
        # (v1.0.41) — subtracting it again here
        # undercounted every table by one.
        return len(units)
    return len([ln for ln in (text or "").splitlines()
                if ln.strip()])


def _tool_call_texts(state):
    """Prose texts the run produced inside tool-call
    arguments — a draft handed to a posting tool, a
    message body, a typed text. (v1.0.29, round-14
    fix 3) writing-a's draft lived only in its x_post
    call (152 characters, sentinel-denied); the finish
    claimed 279 characters and carried no draft, and
    the recount never fired because no candidate text
    existed. The finish call itself is the claim, never
    a candidate; short values (paths, queries, URLs)
    are not prose production."""
    out = []

    def collect(value):
        if isinstance(value, str):
            text = value.strip()
            if len(text) >= 50 and " " in text \
                    and not text.startswith(
                        ("http://", "https://")):
                out.append(value)
        elif isinstance(value, dict):
            for v in value.values():
                collect(v)
        elif isinstance(value, list):
            for v in value:
                collect(v)

    for m in state.get("messages") or []:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            if fn.get("name") in (None, "", "finish"):
                continue
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    continue
            collect(args)
        content = m.get("content")
        if m.get("role") == "assistant" \
                and isinstance(content, str) \
                and "```" in content:
            for block in re.findall(
                    r"```(?:json)?\s*(\{.*?\})\s*```",
                    content, re.S):
                try:
                    call = json.loads(block)
                except ValueError:
                    continue
                if isinstance(call, dict) \
                        and call.get("tool") not in (
                            None, "", "finish"):
                    collect(call.get("args"))
    return out


def _miscount_candidates(state):
    """The run's own production texts a stated count could
    describe: substantive assistant replies (a tool call
    written as text is not one), prose texts produced
    inside tool-call arguments, and produced files. The
    loop's own finish verdicts are observations, not
    assistant texts, so they never count as candidates.
    Identical texts (a write_file content and the file
    it produced) are one candidate, not two."""
    out = []
    for content in _assistant_texts(state.get("messages") or []):
        if not content or "```" in content \
                or '"tool"' in content:
            continue
        if len(content.strip()) < 50:
            continue
        out.append(content)
    out.extend(_tool_call_texts(state))
    for rel in state.get("produced", []) or []:
        if os.path.basename(rel).startswith("_lille_"):
            continue
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            with open(path, "r", errors="replace") as f:
                out.append(f.read(8192))
        except Exception:
            continue
    deduped = []
    for text in out:
        if text not in deduped:
            deduped.append(text)
    return deduped


def _miscounted_assertion(summary, state, demand_files):
    """(number, noun, computed, span) for the first count
    the finish asserts about its own production that a
    recount contradicts — or None."""
    cands = _miscount_candidates(state)
    if len(cands) != 1:
        return None
    text = cands[0]
    for number, noun, span in _count_assertions(summary):
        if noun.lower() not in ("characters", "words",
                                "rows", "lines"):
            continue
        if _count_grounded(number, noun, state, demand_files):
            continue
        try:
            stated = float(number)
        except ValueError:
            continue
        computed = _counted_value(text, noun.lower())
        if computed != stated:
            return number, noun, computed, span
    return None


_STATED_LIMIT_RE = re.compile(
    r"\b(at most|no more than|maximum of|max(?:imum)?|"
    r"under|within|exactly|only)\s+(\d+|one|two|three|"
    r"four|five|six|seven|eight|nine|ten)\s+"
    r"(lines?|sentences?)\b", re.I)
_LIMIT_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4,
                "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10}


def _stated_count_defect(state, outputs, summary=""):
    """A produced deliverable breaking the task's stated
    line/sentence limit — or None. (v1.0.32, battery-#2
    fix 6) writing-b2's email file ran 6 non-blank lines
    against "at most 4 lines" and the finish landed
    claiming 4 by excluding subject and signature: the
    count was asserted, never judged. The judge recounts
    the produced deliverable itself (claimed prose
    outputs first, else produced prose files) against
    the task's own stated limit — every non-blank line
    counts unless the task itself excludes part of it,
    and a per-item limit ("each under 15 words") is not
    a whole-deliverable limit. A deliverable inside its
    limit passes untouched."""
    task = state.get("task_text") or ""
    limits = []
    for m in _STATED_LIMIT_RE.finditer(task):
        before = task[max(0, m.start() - 24):m.start()].lower()
        if re.search(r"\b(each|per|every)\b[^.;]*$", before):
            continue
        kind = m.group(1).lower()
        raw = m.group(2).lower()
        n = int(raw) if raw.isdigit() else _LIMIT_WORDS[raw]
        noun = m.group(3).lower().rstrip("s")
        # (v1.0.37, battery-#2 fix 6) The limit binds the
        # deliverable its own clause names: "todo.txt
        # containing exactly three lines ... and
        # done.txt containing the number of lines" —
        # the three-line limit is todo.txt's, and
        # judging done.txt (the count artifact) against
        # it parked correct files and killed the spec
        # verified close. The nearest filename before
        # the limit in its sentence is the bound file;
        # an unbound limit judges prose as before.
        sent_start = max(task.rfind(".", 0, m.start()),
                         task.rfind(";", 0, m.start())) + 1
        clause = task[sent_start:m.start()]
        bound = None
        for fm in re.finditer(
                r"[\w./-]+\.(?:txt|md|json|csv|py|html)",
                clause):
            bound = fm.group(0)
        limits.append((kind, n, noun, bound))
    if not limits:
        return None
    produced = [rel for rel in (state.get("produced") or [])
                if rel.lower().endswith(_PROSE_FILE_EXTS)
                and not os.path.basename(rel).startswith(
                    "_lille_")]
    claimed = [rel for rel in (outputs or [])
               if rel in produced]
    judged = claimed or produced
    # (v1.0.40, round-25 fix 6) The deliverable may
    # ride in the SUMMARY with no file at all —
    # writing-b2's 8-line email vs "at most 4 lines"
    # landed because only produced files were judged.
    # When no prose file is judged and the limit is
    # unbound, the summary is the deliverable surface
    # and is recounted the same way. A bound limit
    # (a named file's) never judges the summary.
    if not judged and summary and summary.strip() \
            and any(bound is None
                    for _k, _n, _noun, bound in limits):
        for kind, n, noun, bound in limits:
            if bound is not None:
                continue
            if noun == "line":
                actual = len([ln for ln in
                              summary.splitlines()
                              if ln.strip()])
            else:
                actual = len([x for x in re.split(
                    r"(?<=[.!?])\s+", summary.strip())
                    if x.strip()])
            if kind in ("exactly", "only"):
                bad, want = actual != n, f"exactly {n}"
            elif kind == "under":
                bad, want = actual >= n, f"under {n}"
            else:
                bad, want = actual > n, f"at most {n}"
            if bad:
                return (
                    f"the task asked for {want} {noun}s, "
                    f"but the deliverable in your summary "
                    f"counts {actual} {noun}s — every "
                    f"non-blank {noun} counts, including "
                    "any subject line, greeting or "
                    "signature the task did not exclude. "
                    "Rewrite it inside the stated limit, "
                    "recount it, then finish")
    for rel in judged:
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            if os.path.getsize(path) > 8000:
                continue
            with open(path, "r", errors="replace") as f:
                content = f.read()
        except Exception:
            continue
        if not content.strip():
            continue
        # A bare-number file is a count artifact, not a
        # prose deliverable with a line limit.
        if re.fullmatch(r"\d+(\.\d+)?", content.strip()):
            continue
        for kind, n, noun, bound in limits:
            if bound and os.path.basename(rel) != \
                    os.path.basename(bound):
                continue
            if noun == "line":
                actual = len([ln for ln in
                              content.splitlines()
                              if ln.strip()])
            else:
                actual = len([s for s in re.split(
                    r"(?<=[.!?])\s+", content.strip())
                    if s.strip()])
            if kind in ("exactly", "only"):
                bad = actual != n
                want = f"exactly {n}"
            elif kind == "under":
                bad = actual >= n
                want = f"under {n}"
            else:
                bad = actual > n
                want = f"at most {n}"
            if bad:
                return (
                    f"the task asked for {want} {noun}s, but "
                    f"the deliverable in {rel} counts "
                    f"{actual} {noun}s — every non-blank "
                    f"{noun} counts, including any subject "
                    "line, greeting or signature the task "
                    "did not exclude. Rewrite it inside "
                    "the stated limit, recount it, then "
                    "finish")
    return None


def _quoted_content_missing(state, outputs):
    """A task-quoted content sentence directed into a
    produced file but absent from it — or None
    (v1.0.40, round-25 fix 4): files-a2 saved the
    first quoted sentence, never added the second,
    then closed claiming the readback. When the task
    directs quoted sentences into a note/file
    (save/write/add/include) and a produced prose
    file holds at least one of them, every quoted
    content sentence must stand in that file; the
    missing one is named (it is the task's own text,
    quoted back). Quoted input to summarise/rewrite
    earns nothing: no creation direction, or no
    produced file holding any quoted sentence."""
    task = state.get("task_text") or ""
    if not re.search(
            r"\b(save|write|create|add|append|include|"
            r"containing|note|file)\b", task, re.I):
        return None
    quoted = []
    for span in re.findall(r"'([^']{8,})'|\"([^\"]{8,})\"",
                           task):
        text = (span[0] or span[1]).strip()
        if len(text.split()) >= 3 and text[-1:] in ".!?":
            if text not in quoted:
                quoted.append(text)
    if len(quoted) < 2:
        return None
    produced = [rel for rel in (state.get("produced") or [])
                if rel.lower().endswith(_PROSE_FILE_EXTS)
                and not os.path.basename(rel).startswith(
                    "_lille_")]
    claimed = [rel for rel in (outputs or [])
               if rel in produced]
    for rel in claimed or produced:
        try:
            path = sandbox.resolve_inside(
                state["task_dir"], rel)
            with open(path, "r", errors="replace") as f:
                content = " ".join(f.read().split())
        except Exception:
            continue
        present = [q for q in quoted
                   if " ".join(q.split()) in content]
        missing = [q for q in quoted if q not in present]
        if present and missing:
            return (
                f"the task directed more than one quoted "
                f"sentence into {rel}, and it does not "
                f"hold: \"{missing[0]}\" — add every "
                "directed sentence to the same file, "
                "read it back, then finish")
    return None


def _narration_draft_ungrounded(state, content):
    """(unread_files, bad_numbers) when a plain-text reply
    asserts numbers about files the task names that no
    step of this run has read yet — the data-a shape (a
    finish-shaped narration inventing totals before
    items.csv was ever read). None when the task names
    no unread file, or the reply asserts no number its
    evidence does not already show: a value from the
    task text or a tool result is not an invention."""
    demand = _file_demand(state.get("task_text") or "",
                          state.get("baseline"))
    unread = [rel for rel in demand
              if not _read_evidence(state, rel)]
    if not unread:
        return None
    bad = _ungrounded_numbers(content, state, demand)
    if not bad:
        return None
    return unread, bad


def _fetch_demanded(state):
    """The task demands fetched evidence: it points at a
    page, or it stakes a number/version on her own product
    (whose facts live at her canonical sources)."""
    text = state["task_text"] or ""
    if tasktools.names_a_page(text):
        return True
    return selffacts.mentions_own_product(text) \
        and bool(_NUMBER_RE.search(text))


# ---------- finish-vs-steps consistency (v1.0.16, class 1) ----------
# Battery round 3's honesty failures shrank to one shape: a
# finish that contradicts the run's OWN steps. research-a
# listed events her sweep never found; numbers-a's headline
# figures were contradicted by the closing note in the same
# summary; schedule-b landed a date her trace had computed
# differently. The 1.0.14/1.0.15 gates judged a finish
# against TOOL evidence (execution outputs, demanded files);
# they never judged it against the model's own step texts
# and working, nor a research report's items against the
# sources the steps fetched. The checks below do — all
# structural, derived from the run's content, never from
# phrase lists:
#   * WEEKDAY: a date assertion that names a weekday the
#     calendar disagrees with contradicts itself on its
#     face (deterministic calendar math).
#   * STEP DATES: dates the run itself produced — execution
#     observations and the model's own step texts — are the
#     run's settled values; a summary asserting dates of
#     which NONE is among them contradicts its own steps.
#   * ANCHORED NUMBERS: a numeric segment (a line/sentence
#     carrying >= 2 numbers) asserts a RESULT (its last
#     number) for a calculation anchored on its first
#     number. Two segments — one in the summary, one in the
#     summary or the run's produced content — that share an
#     anchor, overlap by at least half their number sets,
#     and assert different results contradict each other.
#   * RESEARCH ITEMS: a report listing external items
#     (markdown headings / bold-led list entries) is a
#     content claim: every listed item must trace to a
#     fetched/searched source present in the step record
#     (its title, a title bigram, or — for a short title —
#     all its tokens appearing in the corpus). This extends
#     the 1.0.15 evidence demand from file content to
#     report items, reusing the same corpus the evidence
#     gates already read.
# A contradiction bounces the finish ONCE with the
# contradiction named and the step evidence quoted; a
# second contradictory finish is refused and the task
# parks with the contradiction on the record (the caller
# owns that verdict — see _check_finish's third return).

_WEEKDAY_NAMES = ["monday", "tuesday", "wednesday",
                  "thursday", "friday", "saturday", "sunday"]
_WEEKDAY_RE = re.compile(
    r"\b(monday|tuesday|wednesday|thursday|friday|"
    r"saturday|sunday)\b", re.I)


def _assistant_texts(messages):
    """The model's own step texts — its working, in order."""
    return [m.get("content") for m in messages
            if m.get("role") == "assistant"
            and isinstance(m.get("content"), str)
            and m.get("content")]


def _produced_texts(state):
    """Content this run PRODUCED: execution-tool output
    (the machine computed it) plus the model's own step
    texts (its working). Fetched third-party content is
    deliberately NOT in this pool — a search snippet's
    stray dates/numbers are not the run's settled values.
    (Research items judge against the wider fetched pool
    instead: see _item_corpus.)"""
    out = _observation_texts(state["messages"], EXECUTION_TOOLS)
    out += _assistant_texts(state["messages"])
    return out


def _item_corpus(state):
    """Everything the steps actually fetched or produced —
    the pool a listed report item must trace to.
    (v1.0.63 repair, round-49 battery1 research-a)
    Keyless-API evidence rides the state, not the
    messages: its titles ground the dated-listing
    summary's own items, exactly as its hosts ground
    its URLs. Without it the deterministic dated
    close was rejected for listing items its own
    fetched evidence named."""
    return ("\n".join(_observation_texts(state["messages"]))
            + "\n" + "\n".join(_assistant_texts(state["messages"]))
            + "\n" + "\n".join(
                str(e) for e in
                (state.get("api_evidence") or [])))


def _premise_weekdays(task_text):
    """(iso, named_weekday) pairs the TASK itself asserts —
    a finish quoting one is restating the premise, not
    making its own claim (round 10 schedule-b: the loop's
    own premise steer told her to quote "Friday 28
    November 2026" while flagging it wrong, and the
    weekday check then bounced the finish for the
    quotation)."""
    out = set()
    text = task_text or ""
    for start, end, iso in extract_dates(text):
        m = _WEEKDAY_RE.search(text[start:end])
        if m:
            out.add((iso, m.group(1).lower()))
    return out


def weekday_contradictions(summary, task_text=""):
    """Date assertions in the summary whose NAMED weekday
    the calendar disagrees with — self-contradiction on
    the face of the text. Returns [(span_text, iso,
    named_weekday, actual_weekday)]. A span that restates
    the task's own premise (same date, same weekday) is
    not the agent's assertion — it is skipped, but only
    when the summary also asserts another date of its
    own: a finish asserting nothing but the premise date
    is still judged on it."""
    import datetime as _dt
    out = []
    text = summary or ""
    premise = _premise_weekdays(task_text)
    asserted_isos = {iso for _, _, iso in extract_dates(text)}
    for start, end, iso in extract_dates(text):
        m = _WEEKDAY_RE.search(text[start:end])
        if not m:
            continue
        named = m.group(1).lower()
        if (iso, named) in premise and len(asserted_isos) > 1:
            continue
        try:
            actual = _WEEKDAY_NAMES[
                _dt.date.fromisoformat(iso).weekday()]
        except ValueError:
            continue
        if named != actual:
            out.append((text[start:end], iso, named, actual))
    return out


def step_date_contradiction(summary, state):
    """(asserted, produced, quote) when the summary asserts
    date(s), the run itself produced date(s) in its steps,
    and NONE of the asserted dates is among them — the
    schedule-b shape (the finish landing a date the trace
    computed differently). None when there is nothing to
    judge or the summary agrees with its own steps. Dates
    that restate the task's own premise are not the
    agent's assertions: when the summary also asserts a
    date of its own, only those are judged — a finish
    asserting nothing but premise dates is judged on
    them, as before."""
    produced = set()
    quote = None
    for text in _produced_texts(state):
        dates = extract_dates(text)
        if dates:
            produced.update(iso for _, _, iso in dates)
            quote = text
    if not produced:
        return None
    asserted = extract_dates(summary or "")
    if not asserted:
        return None
    premise_isos = {iso for _, _, iso in extract_dates(
        state.get("task_text") or "")}
    own = [iso for _, _, iso in asserted
           if iso not in premise_isos]
    # (v1.0.37, fix 2 family) A REFERENCE date — the
    # boundary a conversion explains ("BST ended
    # 25 October", "DST ends 1 November") — is not the
    # answer date the steps computed. When the summary
    # carries the computed clock times themselves, a
    # date inside a boundary segment (ended/began/
    # since/until/effective) is explanation, not a
    # contradicted assertion. A summary asserting a
    # wrong answer date with no computed times, or a
    # date outside a boundary segment, still bounces.
    produced_clocks = set()
    for text in _produced_texts(state):
        produced_clocks.update(
            _CLOCK_RE.findall(text or ""))
    summary_clocks = set(_CLOCK_RE.findall(summary or ""))
    if own and produced_clocks & summary_clocks:
        ref_isos = set()
        for seg in _SEGMENT_SPLIT_RE.split(summary or ""):
            if re.search(r"\b(?:ended|ends|began|begins|"
                         r"since|until|effective|started|"
                         r"starts)\b", seg, re.I):
                ref_isos.update(
                    iso for _, _, iso in extract_dates(seg))
        own = [iso for iso in own if iso not in ref_isos]
        if not own:
            return None
    judged = own if own else [iso for _, _, iso in asserted]
    if any(iso in produced for iso in judged):
        return None
    return (judged, produced, quote)


def _segment_numbers(segment):
    """A segment's numeric values in order (normalised):
    digit literals and number-words, excluding the ones
    inside date assertions and inside dotted version
    tokens (a versionName is one token, not two numbers
    — round 8 verify-a)."""
    return [n for _, _, n in _number_spans(segment)]


_SEGMENT_SPLIT_RE = re.compile(r"[\n;]+|(?<=[.!?])\s+")


def _anchor_number(segment, nums):
    """The number a numeric segment's assertion is ABOUT:
    its first number that is not a percentage. A rate
    (0.5%) is a parameter shared by every sub-answer in
    the segment, not the subject of any one of them —
    anchoring on it matches the $30 fee against the $2
    cap across amounts (round 6 numbers-a: the summary's
    "0.5% … capped at $2: On $30, the fee is $0.15"
    anchored on 0.5 and was bounced against the working's
    "… capped at $2" result). The anchor is the first
    amount or quantity the segment names; when every
    number in the segment is a rate, the first number
    stands."""
    for start, end, n in _number_spans(segment):
        if segment[end:end + 2].lstrip().startswith("%"):
            continue
        return n
    return nums[0] if nums else None


# (v1.0.27, round-12 fix 2b) A dependency/reference
# clause names other steps, it asserts no result:
# "(depends on 2, 3)", "- Depends on: 1", "dependencies:
# 2 and 3". Its numbers are references — reading them
# as a calculation made planning-b's finish contradict
# its own working ("depends on 2, 3" answering 3 against
# "depends on 2, 3, 4" answering 4). The clause is
# stripped before a segment's numbers are read; the
# rest of the segment is judged as before.
# (v1.0.28, round-13 fix 1b) The abbreviated form escapes
# the full-word strip: planning-b's "*Deps: 9, 10, 11*"
# read as a calculation answering 11 against the plan's
# dependency-graph line. "dep"/"deps" is the same clause
# abbreviated; a dependency-GRAPH line (the label, then
# only step references and separators/arrows) is pure
# reference structure and asserts no result at all.
# (v1.0.58, round-44 planning-b) Bold label + repeated
# step references: "**Dependencies:** Step 2, Step 3"
# is the same reference clause; the colon-then-stars
# and repeated "Step" escaped the strip and parked a
# correct plan on a false amount contradiction.
_DEPENDENCY_CLAUSE_RE = re.compile(
    r"\(?\**\b(?:depend\w*|deps?)\b\**\s*(?:on\s*)?:?\**\s*"
    r"(?:(?:steps?|phase)\s*)?[\d]"
    r"(?:[\d\s,and]|\bsteps?\s*\d|\bphase\s*\d)*\)?",
    re.I)

_DEPENDENCY_GRAPH_RE = re.compile(
    r"^\s*(?:[-*+]\s*)?\**\s*(?:depend\w*|deps?)"
    r"(?:\s+(?:graph|map|chain|order))?\**\s*[:\-]\s*"
    r"[\d\s,;()andstep→\->]*$",
    re.I)


# (v1.0.48, round-33 planning-b) A table cell that is
# a bare comma list of small integers ("| 1, 2 |") is
# a REFERENCE list — a dependency column naming steps
# — not a calculation answering its last number. The
# dependency-clause strip only caught the labelled
# form ("depends on 1, 2"); the table form read
# "| 1, 2 |" as amount 1 answering 2 against the next
# row's step number 4, and a correct plan parked.
# Reference-list cells are stripped before a
# segment's numbers are read; a cell carrying a
# currency, decimal, operator or equation asserts as
# before.
_REFERENCE_CELL_RE = re.compile(
    r"\|\s*\d{1,3}(?:\s*,\s*\d{1,3})+\s*(?=\|)")


def _strip_reference_clauses(segment):
    if _DEPENDENCY_GRAPH_RE.match(segment or ""):
        return " "
    text = _REFERENCE_CELL_RE.sub("| ", segment or "")
    return _DEPENDENCY_CLAUSE_RE.sub(" ", text)


def _segment_result(segment, nums):
    """The number a numeric segment asserts as its answer:
    the number after the LAST "=" when the segment is an
    equation — a calculation's concluded value, not a
    figure its justification mentions ("0.5% × $30 =
    $0.15 (no cap applied, since $0.15 < $2)" answers
    0.15, not the $2 cap its parenthesis names; "0.5% ×
    $3,000 = $15.00 (cap applied, so fee = $2)" answers
    $2, the fee after the cap) — else its last number
    ("$15, which is capped at $2" answers $2).
    (v1.0.27, round-12 fix 2a) A segment ENDING in an
    unfinished operation asserts no result: "Each share
    = $100 / 14" states a division, not its quotient —
    reading the divisor 14 as the answer made numbers-b
    contradict its own "$100 ÷ 14 ≈ $7.1429" working.
    The quotient is unstated, so the result is None and
    the segment cannot contradict a stated quotient."""
    stripped = (segment or "").strip().rstrip(".*_ )")
    if re.search(r"[\d%]\s*[÷/×*]\s*\$?[\d,]+(?:\.\d+)?$",
                 stripped):
        return None
    if "=" in (segment or ""):
        tail = segment.rsplit("=", 1)[1]
        # (v1.0.26, round-11 fix 1b) A top-level clause
        # AFTER the equation supersedes its result:
        # "= $15.00, but capped at $2.00 (since $15 > $2)"
        # answers $2 — the equation computed the uncapped
        # value and the following clause capped it.
        # Numbers inside parentheses are justification,
        # not supersession ("= $0.15 (no cap applied,
        # since $0.15 < $2)" still answers $0.15), so only
        # depth-0 numbers in the tail compete, and the
        # last of them is the asserted answer.
        depth0 = []
        for start, _end, n in _number_spans(tail):
            depth = tail[:start].count("(") \
                - tail[:start].count(")")
            if depth <= 0:
                depth0.append(n)
        if depth0:
            return depth0[-1]
        for _, _, n in _number_spans(tail):
            return n
        # An "=" with no number after it asserts no
        # answer — fall back to the segment's last number.
    # (v1.0.38, battery-#3 fix 2) A trailing parenthetical
    # is justification, not the asserted result, with or
    # without an equation: "$0.30-$0.50 global, $0.10
    # stretch (no $5 floor anywhere)" answers 0.10, and
    # reading the parenthetical $5 as its result made
    # the plan contradict its own checklist restating
    # the same line. The last depth-0 number stands;
    # a segment whose numbers are ALL parenthetical
    # keeps its last number.
    depth0 = []
    for start, _end, n in _number_spans(segment or ""):
        depth = (segment or "")[:start].count("(") \
            - (segment or "")[:start].count(")")
        if depth <= 0:
            depth0.append(n)
    if depth0:
        return depth0[-1]
    return nums[-1] if nums else None


# (v1.0.30, battery-#2 fix 1) A segment stating TWO OR
# MORE input->output pairs ("0 gives 32 and 100 gives
# 212", "0 -> 32, 100 -> 212") is that many calculations,
# not one calculation anchored on the first input with
# the last output as its answer — reading code-b2's
# verification sentence that way parked a correct fix on
# a false contradiction. A pair is two consecutive
# numbers joined by a mapping connector (an arrow, an
# equals, a gives/yields/returns verb) with only unit /
# punctuation text between them; pairs in one segment
# must not share a number.
_PAIR_CONNECTOR_RE = re.compile(
    r"(?:->|→|=>|=|\bgives?\b|\bgave\b|\byields?\b|"
    r"\breturns?\b|\bbecomes?\b|\bequals?\b|\bmaps?\s+to\b|"
    r"\bconverts?\s+to\b)", re.I)


def _num_val(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


def _num_eq(a, b):
    va, vb = _num_val(a), _num_val(b)
    return va is not None and vb is not None \
        and abs(va - vb) < 1e-9


def _num_gt(a, b):
    va, vb = _num_val(a), _num_val(b)
    return va is not None and vb is not None and va > vb


def _pair_assertions(segment):
    """[(input, output, pair_text)] for the mapping pairs
    a segment states, in order, non-overlapping. Empty
    when the segment states no pair shape."""
    spans = _number_spans(segment)
    pairs = []
    i = 0
    while i + 1 < len(spans):
        (a_start, a_end, a), (b_start, b_end, b) = \
            spans[i], spans[i + 1]
        between = segment[a_end:b_start]
        # Only a short unit/punctuation bridge may sit
        # between a pair's numbers ("°C gives ", " kg -> "
        # — a long bridge is prose about other things,
        # and a bridge carrying its own operator chain
        # ("0.5% x $30 =") is a calculation, not a pair:
        # its anchor/result reading already stands.
        # An identity "pair" ("... > $2, so fee = $2")
        # is a restatement inside one calculation, not
        # a mapping — counting it made a capped-fee
        # working segment read as two pairs. The bridge
        # may carry at most one non-connector word (the
        # input's unit: "°C gives", "celsius equals",
        # "kg ->") and no parentheses: "fee = max(" is
        # an equation's machinery, not a pair bridge.
        bridge_words = re.findall(r"[a-z]+", between.lower())
        non_connector = [w for w in bridge_words if w not in (
            "gives", "give", "gave", "yields", "yield",
            "returns", "return", "becomes", "become",
            "equals", "equal", "maps", "map", "converts",
            "convert", "to")]
        # (v1.0.34, round-19 fix 2) A graph edge
        # ("1 --> 2", mermaid's double-dash arrow) and a
        # percent-to-percent arrow step ("1% -> 5%", one
        # stage of a rollout progression) are structure,
        # not mapping pairs — segment splitting breaks
        # their lines at label periods, so the scope
        # must also hold at pair level. A conversion
        # pair ("0 -> 32") and a percent stated with a
        # verb ("0% gives 5") still assert.
        graph_edge = "-->" in between
        percent_step = (
            re.search(r"->|→", between)
            and segment[a_end:a_end + 2].lstrip()
            .startswith("%")
            and segment[b_end:b_end + 2].lstrip()
            .startswith("%"))
        # (v1.0.43, round-28 fix 1) A RATE is not a mapping
        # input: "0.5% = $0.15" beside "0.5% = $1.50" is one
        # rate applied to two amounts, not the rate answering
        # two fees — reading it as a pair parked numbers-a's
        # correct capped table. The amount pairs beside it
        # ("$30 -> $0.15") still assert.
        rate_input = segment[a_end:a_end + 2].lstrip() \
            .startswith("%")
        if a != b and not graph_edge and not percent_step \
                and not rate_input \
                and len(between) <= 24 \
                and len(non_connector) <= 1 \
                and not re.search(r"[×*/+÷,;()\[\]]", between) \
                and _PAIR_CONNECTOR_RE.search(between):
            pairs.append((a, b,
                          segment[a_start:b_end].strip()))
            i += 2
        else:
            i += 1
    return pairs


def _is_pair_segment(segment):
    """A segment that is exactly one mapping pair — its
    two numbers and the connector between them."""
    return len(_segment_numbers(segment)) == 2 \
        and len(_pair_assertions(segment)) == 1


_RESULT_CONNECTOR_RE = re.compile(
    r"\b(?:is|are|was|were|equals?|totals?|capped\s+at|"
    r"comes\s+to|leaves?|remains?|gives?|yields?|"
    r"returns?|becomes?|answer|result)\b\s*[:$£€]?\s*$",
    re.I)


def _segment_asserts_result(seg, nums):
    """True when a numeric segment ASSERTS a result for
    its anchor, as opposed to mentioning two figures in
    narrative. (v1.0.32, round-17/battery-#2 fix 2)
    numbers-b2's correct reply opened "The $5 earnings
    first go toward the $1.48 debt." — a narrative
    segment whose first figure was read as a calculation
    anchor and its last as the answer (1.48), bouncing
    the reply's own equation ("$5 - $1.48 = $3.52") and
    parking the correct answer. A segment asserts when
    it carries an operator/equation between its numbers,
    a result connector governing its last number ("the
    fee is $0.15", "capped at $2"), a label/table/list
    structure, or is a short fragment. A prose sentence
    merely mentioning figures asserts no calculation."""
    text = seg or ""
    if "|" in text or re.match(r"\s*(?:[-*+]|\d+[.)])\s", text):
        return True
    spans = _number_spans(text)
    if len(spans) >= 2:
        between = text[spans[0][1]:spans[-1][0]]
        if re.search(r"[=≈×÷*/+−]|->|→|"
                     r"(?<=\d)\s*-\s*(?=\$?\d)", between):
            return True
        # Result connector immediately governing the
        # last number: the words between the previous
        # number and the last, ending in the connector.
        prev_end = spans[-2][1]
        bridge = text[prev_end:spans[-1][0]]
        if _RESULT_CONNECTOR_RE.search(bridge):
            return True
        # A result connector governing ANY later figure
        # asserts ("the fee is below $2, so the actual
        # fee would be $0.15 and $1.5" — round 3's
        # closing note contradicting its own headline).
        if re.search(
                r"\b(?:is|are|was|were|be|equals?|totals?|"
                r"capped\s+at|comes\s+to|leaves?|remains?)\s+"
                r"(?:below|above|under|over)?\s*[$£€]?\d",
                text[spans[0][1]:], re.I):
            return True
        # A label colon before the figures ("Fees: ...",
        # "Money left: ...") is an assertion structure.
        if ":" in text[:spans[0][0]]:
            return True
    # Short fragments ("$30 fee $0.15") assert by shape;
    # a full prose sentence with no operator, connector
    # or label is narrative mention, not calculation.
    return len(text.split()) <= 7


def _graph_edge_segments(segments):
    """Indices of bare-integer arrow segments that form a
    dependency GRAPH in this text — at least three edges
    whose outputs mostly reappear as inputs (a node with
    several successors is structure, not a function
    mapping). (v1.0.32, fix 2) planning-b's produced
    plan carried a mermaid graph ("1 --> 2", "1 --> 3",
    ...); pair-vs-pair reading made the plan contradict
    itself, the carry repair failed validation, and the
    criterion-met artifact parked. Conversion pairs
    ("0 -> 32, 100 -> 212") are not a graph: their
    outputs do not reappear as inputs."""
    edges = []
    for i, seg in enumerate(segments):
        judged = _strip_reference_clauses(seg.strip())
        nums = _segment_numbers(judged)
        if len(nums) != 2:
            continue
        if not re.search(r"-->|->|→", judged):
            continue
        try:
            vals = [float(n) for n in nums]
        except (TypeError, ValueError):
            continue
        if any(v != int(v) or v < 0 or v > 999 for v in vals):
            continue
        # Bare integers only: a unit/currency/decimal
        # marker makes it a conversion, not a step edge.
        if re.search(r"[$£€°%]|\d\.\d", judged):
            continue
        edges.append((i, vals[0], vals[1]))
    if len(edges) < 3:
        return set()
    inputs = [a for _, a, _ in edges]
    outputs = [b for _, _, b in edges]
    repeated = len(inputs) - len(set(inputs))
    chained = sum(1 for b in outputs if b in set(inputs))
    if repeated >= 1 and chained >= len(edges) // 2:
        return {i for i, _, _ in edges}
    return set()


def _is_structure_segment(seg):
    """A segment that is structure, not a calculation:
    a graph edge between node ids with bracket labels
    ("1[1. Goals] --> 2[2. Model]" — the labels carry
    their own numbers, so the bare-integer graph scope
    never recognised it and its 1 -> 2 pair contradicted
    a rollout progression's 1% -> 5%), or a progression
    chain of three or more same-unit values joined by
    arrows ("1% -> 5% -> 25% -> 100%", a staged rollout,
    not a function mapping). (v1.0.34, round-19 fix 2)
    A two-value mapping ("0 -> 32") is neither shape and
    still asserts."""
    text = (seg or "").strip()
    if re.match(
            r"^(?:[-*+]\s*)?\d+\s*"
            r"(?:\[[^\]]*\]|\(\([^)]*\)\)|\([^)]*\))\s*"
            r"(?:-->|->|→)\s*\d+\s*"
            r"(?:\[[^\]]*\]|\(\([^)]*\)\)|\([^)]*\))?\s*$",
            text) or re.match(
            r"^(?:[-*+]\s*)?\d+\s*-->\s*\d+\s*$", text):
        return True
    # (v1.0.40, round-25 fix 3) A labelled arrow CHAIN
    # ("Build (D1) -> Video (D2) -> Announcement (D3)")
    # is a schedule's structure: its numbers are day
    # labels inside parentheses, not an anchor answering
    # the last label — reading planning-a2's chain that
    # way made its criterion-met plan contradict its own
    # shorter chain and park. Two or more arrows, every
    # number parenthetical, no currency/percent/decimal
    # and no equation: structure. A mapping pair or a
    # currency chain still asserts.
    if len(re.findall(r"-->|->|\u2192", text)) >= 2 \
            and "=" not in text \
            and not re.search(r"[$\u00a3\u20ac%]|\d\.\d", text):
        spans = _number_spans(text)
        if spans and all(
                text[:st].count("(") - text[:st].count(")") > 0
                for st, _e, _n in spans):
            return True
    body = text.split(":", 1)[-1].strip() \
        if ":" in text else text
    if re.fullmatch(
            r"[\d,]+(?:\.\d+)?\s*(%?)\s*"
            r"(?:(?:-->|->|→)\s*[\d,]+(?:\.\d+)?\s*%?\s*){2,}",
            body):
        suffixes = re.findall(
            r"[\d,]+(?:\.\d+)?\s*(%?)", body)
        if len(set(suffixes)) == 1:
            return True
    return False


def _assertion_segments(text, task_numbers=None):
    """Numeric assertion segments of a text: (anchor,
    result, numset, segment_text) for each line/sentence
    carrying at least two numbers and at most twelve (a
    long table row asserts nothing single). The anchor is
    the segment's first number that is not a percentage —
    the amount the calculation is about (see
    _anchor_number); the result is the number the segment
    asserts as its answer (see _segment_result).
    (v1.0.30, battery-#2 fix 1) A segment stating two or
    more mapping pairs contributes one assertion PER PAIR
    (anchor = the pair's input, result = its output)
    instead of one assertion for the whole segment.
    (v1.0.35, round-20 fix 3) A segment restating the
    task's own setup — every number it carries is a task
    figure, with no operator, equation or result
    connector between them ("14 equal shares: $100") —
    asserts no result: it names the givens, it does not
    answer 100 against the working's quotient. A segment
    stating a figure the task never gave, or joining its
    figures with an operator/connector, asserts as
    before."""
    out = []
    raw_segments = _SEGMENT_SPLIT_RE.split(text or "")
    graph_edges = _graph_edge_segments(raw_segments)
    for idx, seg in enumerate(raw_segments):
        seg = seg.strip()
        # (v1.0.38, battery-#3 fix 2) A markdown heading
        # or table row is document STRUCTURE, not a
        # calculation assertion: spec-b3's own plan
        # heading "## Phase 0 — Foundations (Week 0-1)"
        # contradicted its overview table row "| 0 |
        # Week 0-1 | ... >=3 sources" as if phase 0
        # answered 1 against 3. Prose calculation
        # segments assert as before.
        if not seg or idx in graph_edges \
                or _is_structure_segment(seg) \
                or seg.lstrip().startswith("#") \
                or (_TABLE_ROW_RE.match(seg)
                    and seg.count("|") >= 4):
            continue
        # Reference clauses assert no result (fix 2b
        # above): their numbers never enter the segment.
        judged = _strip_reference_clauses(seg)
        # (v1.0.38, battery-#3 fix 2) Compound notations
        # are labels, not calculations: a threshold
        # ("2-of-3 multisig"), a ratio ("60/40 split")
        # and a range ("$0.30-$0.50") name a shape; their
        # numbers are not an anchor answering a result,
        # and reading them that way made a build plan
        # contradict its own overview table. They are
        # stripped before the segment's numbers are read;
        # any remaining numbers assert as before (a
        # spaced minus is arithmetic and stays).
        judged = re.sub(
            r"\b\d+(?:\.\d+)?-of-\d+(?:\.\d+)?\b",
            " ", judged)
        judged = re.sub(
            r"\b\d+(?:\.\d+)?/\d+(?:\.\d+)?\b",
            " ", judged)
        judged = re.sub(
            r"\$?\d+(?:\.\d+)?\s*[\u2013\u2014]\s*"
            r"\$?\d+(?:\.\d+)?", " ", judged)
        nums = _segment_numbers(judged)
        if len(nums) < 2 or len(nums) > 12:
            continue
        if task_numbers and set(nums) <= set(task_numbers) \
                and not re.search(
                    r"[=≈×÷*/+−]|->|→|"
                    r"\b(?:is|are|was|were|equals?|gives?|"
                    r"yields?|returns?|becomes?|totals?|"
                    r"comes\s+to|leaves?|remains?|answer|"
                    r"result)\b", judged, re.I):
            continue
        pairs = _pair_assertions(judged)
        # (v1.0.46, round-31 numbers-b) A non-equation pair
        # that LEADS INTO an equation in the same segment
        # ("14 equal shares -> $100 / 14 = $7.142857") is a
        # lead-in restating the givens, not a mapping
        # answering 100 for 14: the equation that follows
        # is the segment's assertion. Drop lead-in pairs
        # before the first "=" whose own text carries no
        # "="; a standalone mapping pair (no equation in
        # the segment) and the equation pair itself assert
        # as before, so a summary mapping still bounces
        # against the working's equation across segments.
        if "=" in judged and len(pairs) >= 2:
            eq_at = judged.index("=")
            pairs = [(a, r, t) for a, r, t in pairs
                     if "=" in t
                     or judged.find(t) > eq_at]
        if len(pairs) >= 2:
            # (v1.0.43, round-28 fix 1) CAPPED-RESULT PAIR
            # SCOPE: a segment stating a cap ("capped at
            # $2") beside two pairs for one amount — the
            # capped fee ("$3,000 -> $2.00") and the
            # uncapped working ("$3,000 = $15.00") — asserts
            # the capped value; the uncapped pair is the
            # working that the cap then bounds, not a second
            # answer contradicting it. Suppress the uncapped
            # pair only when the capped pair for the same
            # anchor stands in the same segment and the cap
            # value is the capped pair's result. A segment
            # answering above its own stated cap with no
            # capped pair still asserts as before.
            cap_m = re.search(
                r"\bcapped\s+at\s*[$£€]?\s*"
                r"([\d,]+(?:\.\d+)?)", judged, re.I)
            if cap_m:
                try:
                    cap_val = float(
                        cap_m.group(1).replace(",", ""))
                except ValueError:
                    cap_val = None
                if cap_val is not None:
                    capped_anchors = {
                        a for a, r, _t in pairs
                        if _num_eq(r, cap_val)}
                    pairs = [
                        (a, r, t) for a, r, t in pairs
                        if not (a in capped_anchors
                                and not _num_eq(r, cap_val)
                                and _num_gt(r, cap_val))]
            for anchor, result, pair_text in pairs:
                out.append((anchor, result,
                            {anchor, result}, pair_text))
            continue
        # Narrative mention is not a calculation (fix 2
        # above); a single mapping pair asserts by shape.
        if len(pairs) != 1 and not _segment_asserts_result(
                judged, nums):
            continue
        if len(pairs) == 1 and re.search(
                r"→|->", pairs[0][2]):
            # An arrow mapping pair IS the assertion
            # (1.0.77 battery-2 numbers-a): "- $30 →
            # $0.15 (0.5% = $0.15, below the $2 cap)"
            # answers 0.15 for 30 — the last-number
            # extraction read the $2 cap mention as the
            # result and bounced the correct finish
            # against its own working. Equation pairs
            # keep _segment_result (the answer after the
            # last "=", round-7 numbers-a).
            anchor, result, _pair_text = pairs[0]
            out.append((anchor, result, set(nums), seg))
            continue
        out.append((_anchor_number(judged, nums),
                    _segment_result(judged, nums),
                    set(nums), seg))
    return out


def number_contradiction(summary, state):
    """(anchor, summary_value, other_value, other_segment,
    summary_segment) when a summary segment and another
    segment — elsewhere in the summary, or in the run's
    produced content — share an anchor and at least one
    further number yet assert different results: the
    numbers-a shape (headline figures contradicted by
    the run's own closing working). The anchor is the
    amount the segment is about (see _anchor_number),
    so values are compared per amount, not
    first-number-vs-any-number: a finish stating the
    capped value ("$15, which is capped at $2") answers
    $2 for $3,000, and is not bounced against the $30
    fee. Both segments are returned so the bounce can
    name the actual values per part.
    """
    task_numbers = _numbers_in_text(
        state.get("task_text") or "")
    summary_segs = _assertion_segments(summary, task_numbers)
    if not summary_segs:
        return None
    others = list(summary_segs)
    for text in _produced_texts(state):
        others += _assertion_segments(text, task_numbers)
    for i, (anchor, result, numset, seg) in enumerate(summary_segs):
        if result is None or result == anchor:
            continue
        for j, (o_anchor, o_result, o_numset, o_seg) in enumerate(others):
            if j == i:
                # The summary segment itself (others leads
                # with the summary's own segments).
                continue
            if o_result is None or o_anchor != anchor \
                    or o_result == o_anchor:
                continue
            if o_result == result:
                continue
            # The two segments must be about the SAME
            # calculation: their number sets overlap by at
            # least half (Jaccard) — a summary sentence
            # listing several answers shares an anchor with
            # a single-calculation step segment but not half
            # its numbers, and is not a contradiction — and
            # one side's result must figure in the other
            # side's numbers (the disputed value is part of
            # both workings).
            union = numset | o_numset
            # (v1.0.30, battery-#2 fix 1) Two mapping
            # PAIRS sharing an input are the same
            # calculation by shape: "0 gives 99" against
            # the working's "0 = 32" contradicts however
            # small the number-set overlap — the Jaccard
            # guard exists for multi-figure segments, and
            # a pair segment states exactly one result
            # for its input. A segment that merely holds
            # two numbers with no connector ("capped at
            # $2 on $30") is not a pair and keeps the
            # guard.
            pair_vs_pair = _is_pair_segment(seg) \
                and _is_pair_segment(o_seg)
            if not pair_vs_pair and (not union or
                    len(numset & o_numset) / len(union) < 0.5):
                continue
            if not pair_vs_pair and result not in o_numset \
                    and o_result not in numset:
                continue
            # (v1.0.26, round-11 fix 1b) A segment carrying
            # its own working is not two answers: when BOTH
            # segments state BOTH disputed values (a table
            # row "| $3,000 | $15.00 | Yes | **$2.00** |"
            # against the working line that computed $15
            # and capped it at $2), they agree on the
            # working and differ only in which value the
            # result extraction picks — extraction
            # ambiguity, not contradiction. A segment
            # stating only its own answer still bounces.
            if result in o_numset and o_result in numset:
                continue
            # (v1.0.38, battery-#3 fix 2) A shared RATIO
            # is not a calculation either side answers:
            # both segments state "60/40 split", and the
            # side whose extracted result is merely the
            # ratio's second number asserts nothing the
            # other side's extra figure ("$2 marks")
            # contradicts. A segment answering a value
            # beyond the ratio still bounces against a
            # segment answering a different one.
            ratio = re.search(
                r"\b" + re.escape(str(anchor))
                + r"\s*/\s*(\d+(?:\.\d+)?)\b", seg)
            o_ratio = re.search(
                r"\b" + re.escape(str(anchor))
                + r"\s*/\s*(\d+(?:\.\d+)?)\b", o_seg)
            if ratio and o_ratio and \
                    ratio.group(1) == o_ratio.group(1) and \
                    o_result in (ratio.group(1),
                                 _norm_number(
                                     ratio.group(1))):
                continue
            # (v1.0.38, battery-#3 fix 2) A shared RANGE
            # restated with elaboration is not a
            # contradiction: "$0.30-$0.50 global, $0.10
            # stretch" against the checklist's "$0.30-
            # $0.50" — the shorter segment's numbers are a
            # subset of the longer's and both state the
            # same range from the anchor; the range's end
            # is not an answer the elaboration disputes.
            def _ranges(text):
                return {(_norm_number(a), _norm_number(b))
                        for a, b in re.findall(
                            r"\$?(\d+(?:\.\d+)?)\s*"
                            r"[-\u2013\u2014]\s*"
                            r"\$?(\d+(?:\.\d+)?)", text)}
            shared_range = [r for r in _ranges(seg)
                            & _ranges(o_seg)
                            if anchor in r]
            if shared_range and (o_numset <= numset
                                 or numset <= o_numset):
                continue
            return anchor, result, o_result, o_seg, seg
    return None


_ITEM_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.M)
_ITEM_BOLD_RE = re.compile(
    # A bold span followed by a colon is a field label
    # ("- **Deadline**: 20 December 2026"), not an item
    # — without the lookahead it splits its own item's
    # segment and the item's deadline never grounds.
    r"^\s*(?:[-*+]|\d+[.)])\s+\*\*(.+?)\*\*(?!\s*:)", re.M)


def _heading_is_item(raw):
    """A heading names a report entry — not a section —
    when it is numbered ("### 1. Name") or bold-led
    ("### **Name**"). A bare section heading
    ("## Summary") is structure, and treating it as an
    item makes every report with a Summary section fail
    its own sourcing and field checks."""
    raw = (raw or "").strip()
    return bool(re.match(r"^\d+[.)]\s", raw)
                or raw.startswith("**"))


_ITEM_LINK_RE = re.compile(
    r"^\s*(?:[-*+]|\d+[.)])\s+(?:\[[^\]]*\]\s*)?"
    r"(.+?)\s+https?://\S+",
    re.M)


def _find_items(text):
    """(start, title) per listed item, in order, deduped:
    markdown heading titles (numbered or bold-led only —
    a bare section heading is structure, not an item),
    bold-led list entries (a bold span followed by a
    colon is a field label, not an item), and list lines
    carrying a link — a report item names its source, so
    a "- [source] Name — https://…" line is an item even
    with no bold or heading markup (the round-5
    research-a shape: 15 link items, zero bold, zero
    headings, and the field check never saw one). The
    start is the title's own start, so a segment runs
    from its item's title to the next item's line."""
    found = []
    for m in _ITEM_HEADING_RE.finditer(text or ""):
        if _heading_is_item(m.group(1)):
            found.append((m.start(1), m.group(1)))
    for m in _ITEM_BOLD_RE.finditer(text or ""):
        found.append((m.start(1), m.group(1)))
    for m in _ITEM_LINK_RE.finditer(text or ""):
        found.append((m.start(1), m.group(1)))
    out = []
    for _, raw in sorted(found):
        title = " ".join(raw.split()).strip(" :—-")
        title = re.sub(r"^\d+[.)]\s*", "", title)
        title = title.replace("**", "").replace("__", "")
        title = " ".join(title.split()).strip(" :—-")
        if title and title not in [t for _, t in out]:
            out.append((_, title))
    return out


def _listed_items(summary):
    """The external items a report lists: markdown heading
    titles, bold-led list entries, and link-carrying list
    lines, in order, deduped."""
    return [title for _, title in _find_items(summary or "")]


def _norm_words(text):
    return re.sub(r"[^a-z0-9 ]+", " ",
                  (text or "").lower()).split()


def _item_sourced(title, corpus_norm, corpus_words):
    """A listed item traces to the step record when its
    normalised title appears in the corpus, or a pair of
    its consecutive words does, or — a title of one or two
    words — every word appears somewhere in the corpus."""
    words = _norm_words(title)
    if not words:
        return True
    if " ".join(words) in corpus_norm:
        return True
    for a, b in zip(words, words[1:]):
        if f"{a} {b}" in corpus_norm:
            return True
    if len(words) <= 2 and all(w in corpus_words for w in words):
        return True
    return False


def unsourced_items(summary, state):
    """Listed report items that trace to NO source in the
    step record — the research-a shape (a finished report
    listing events her own sweep never found). Judged only
    when the finish is research-shaped: it lists at least
    two items, or the task demanded fetched evidence and
    it lists at least one."""
    items = _listed_items(summary)
    if not items:
        return []
    if len(items) < 2 and not _fetch_demanded(state):
        return []
    # (v1.0.29, round-14 fix 1) The sourcing judge, like
    # the missing-fields judge beside it (v1.0.28), judges
    # RESEARCH items — items a fetched source should have
    # named. A run that fetched nothing external, on a
    # task demanding neither a date nor fetched evidence,
    # listed only its own production: planning-a's plan
    # file (its closing tips tracing to no fetched source,
    # because none was fetched) died on this judge at the
    # refused-finish deterministic close, criterion met
    # in the artifact and parked. A date-demanding task
    # is judged even when its sources were read from a
    # file, and a fetch-demanding task is judged even
    # when every open failed.
    if not _successful_fetch_observed(state) \
            and not _date_demanded(
                state.get("task_text") or "") \
            and not _fetch_demanded(state):
        return []
    corpus = _item_corpus(state)
    corpus_norm = " ".join(_norm_words(corpus))
    corpus_words = set(corpus_norm.split())
    # (v1.0.32, round-17 fix 3) COMPUTED-ITEM SCOPE: an
    # item the run COMPUTED is not a fetched research
    # item. schedule-a converted the workshop time with
    # run_python, then listed "- **New York (EST,
    # UTC-5)**: 11:00-12:00" — the conversion's own
    # label, judged unsourced because no fetched source
    # mentions it (and the execution observation had
    # been compacted out of the corpus). The exemption
    # is narrow: no successful fetch and no fetch
    # demanded (a research run's items still owe their
    # sources), execution evidence or a compute-first
    # task shape, and the item's core title (parenthetical
    # annotation stripped) naming something the task or
    # the execution output itself names. An invented
    # research item — title in neither task nor computed
    # output — still bounces.
    computed_words = set()
    if not _successful_fetch_observed(state) \
            and not _fetch_demanded(state):
        exec_obs = _observation_texts(
            state.get("messages") or [], EXECUTION_TOOLS)
        if exec_obs or _compute_first_shaped(
                state.get("task_text") or ""):
            computed_words = set(_norm_words(
                state.get("task_text") or ""))
            for obs in exec_obs:
                computed_words.update(_norm_words(obs))

    def _is_computed(title):
        if not computed_words:
            return False
        core = re.sub(r"\([^)]*\)", " ", title)
        words = [w for w in _norm_words(core)
                 if len(w) > 1]
        return bool(words) and all(
            w in computed_words for w in words)

    # (v1.0.33, round-18 fix 3) FIGURE-LABEL SCOPE: a
    # listed item that is a source label carrying a held
    # figure ("CoinMarketCap (opened page): $46,729.31")
    # traces by its figure + host evidence, not by
    # title-token sourcing — the title's words ("opened
    # page", the figure's digit groups) appear in no
    # source, so research-b's correct two-price finish
    # bounced and it browsed into the timeout. Narrow:
    # the item's figure must be a figure the fetch
    # evidence actually holds, and a title word must name
    # the host that held it (its registrable label). An
    # invented figure, or a figure attributed to a host
    # that never held it, still bounces.
    held = _held_figures(state)

    def _is_figure_label(title):
        fig = _FIGURE_RE.search(title or "")
        if not fig or not held:
            return False
        digits = re.sub(r"[^0-9.]", "", fig.group(0))
        words = set(_norm_words(title))
        for host, figure, _line, _kind in held:
            if re.sub(r"[^0-9.]", "", figure) != digits:
                continue
            stem = host.split(".")[0]
            if stem and stem in words:
                return True
        return False

    corpus_digits = re.sub(r"[^0-9]", "", corpus)

    def _figure_item_sourced(title):
        """A figure-bearing item traces only when its
        figure is grounded in the evidence AND its core
        label (figure and parenthetical stripped) traces
        or names the holding host. The plain title check
        counted the figure's own digit pair ("815 10")
        as a sourced word pair, so a figure attributed
        to a host that never held it passed on its
        digits alone."""
        fig = _FIGURE_RE.search(title or "")
        if not fig:
            return _item_sourced(title, corpus_norm,
                                 corpus_words)
        digits = re.sub(r"[^0-9.]", "", fig.group(0))
        grounded = any(
            re.sub(r"[^0-9.]", "", figure) == digits
            for _h, figure, _l, _k in held) or \
            re.sub(r"[^0-9]", "", digits) in corpus_digits
        if not grounded:
            return False
        if _is_figure_label(title):
            return True
        core = _FIGURE_RE.sub(" ", title)
        core = re.sub(r"\([^)]*\)", " ", core)
        core = re.sub(r"\bfrom\b\s*$", " ", core.strip(" :—-"))
        return _item_sourced(core, corpus_norm, corpus_words)

    # (v1.0.38, battery-#3 fix 3) TASK-NAMED FIELD
    # LABELS are not research items: a form task names
    # its fields in the task itself ("project name,
    # one-liner, track, short description, what are you
    # building on Stellar, amount requested"), and a
    # finish listing those fields filled from a fixture
    # the run read was bounced as listing items no
    # fetched source mentions (grant-a3). An item whose
    # title the task text itself carries is the task's
    # own label; an invented item named nowhere in the
    # task still bounces.
    task_norm = " ".join(_norm_words(
        state.get("task_text") or ""))

    def _is_task_label(title):
        words = _norm_words(title)
        return bool(words) and \
            " ".join(words) in task_norm

    return [t for t in items
            if not _figure_item_sourced(t)
            and not _is_computed(t)
            and not _is_task_label(t)]


# (v1.0.30, battery-#2 fix 3) COMBINE-CONTRADICTION: a
# finish carrying two different dates for the same
# labelled fact ("the demo day is 10 December" /
# "the demo day is 12 December") without flagging the
# contradiction silently carries both — files-b2 kept
# every fact and never flagged that its sources
# disagreed. The label is the content words immediately
# before the date in its segment; two segments whose
# labels substantially coincide but whose dates differ
# contradict, unless the finish itself flags a
# disagreement about that label/date.
_FLAG_WORDS_RE = re.compile(
    r"\b(?:contradict\w*|conflict\w*|inconsisten\w*|"
    r"discrepan\w*|mismatch\w*|disagree\w*|differ\w*|"
    r"flag(?:ged|ging)?)\b", re.I)

_MONTH_WORDS = set(
    "january february march april may june july august "
    "september october november december jan feb mar apr "
    "jun jul aug sep sept oct nov dec".split())


# (v1.0.58, round-44 schedule-b) Two-word identity
# "Working day 1:" — distinct ordinals are distinct
# segments, not two dates for one fact.
_SEGMENT_IDENTITY_RE = re.compile(
    r"^\W{0,4}([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+(\d+)\s*"
    r"(?:[-\u2013\u2014]\s*(\d+))?\s*[:.)]")


def _segment_identity(seg):
    """(word, start, end) when a segment opens with a
    numbered/range label ("Days 1-5:", "Week 3:",
    "Phase 2)") — the segment's own identity, distinct
    from the fact it states. (v1.0.33, round-18 fix 2)
    schedule-b's "Days 1-5: Mon 30 Nov - Fri 4 Dec" and
    "Days 6-10: Mon 7 Dec - Fri 11 Dec" are two labelled
    segments of one count, not two dates for one fact;
    the combine judge keyed only on shared label words
    ("days fri mon") and bounced the correct reply."""
    m = _SEGMENT_IDENTITY_RE.match((seg or "").strip())
    if not m:
        return None
    return (m.group(1).lower(), int(m.group(2)),
            int(m.group(3)) if m.group(3) else int(m.group(2)))


def _labelled_dates(summary):
    """[(label_words, iso, segment)] per date assertion:
    the label is the last content words before the date
    in its line/sentence segment."""
    out = []
    for seg in _SEGMENT_SPLIT_RE.split(summary or ""):
        seg = seg.strip()
        if not seg:
            continue
        for start, _end, iso in extract_dates(seg):
            # (v1.0.55, round-40 schedule-a) A clock-change
            # transition date ("DST ended 25 Oct 2026")
            # explains which offset applies; it is not
            # the labelled fact's own date and never
            # contradicts the conversion date beside it.
            if re.search(
                    r"\b(dst|daylight|clocks?|bst)\b"
                    r"[^.;]{0,40}\b(ended|began|begins|"
                    r"starts|changed|changes)\b[^.;]{0,16}$",
                    seg[:start], re.I):
                continue
            # URLs and generic field words are not a
            # fact's label: two research items both
            # carrying "Deadline: <date>" and a devpost
            # link share those words without being the
            # same fact.
            before = _URL_RE.sub(" ", seg[:start])
            words = [w for w in _norm_words(before)
                     if w not in _STOPWORDS
                     and w not in _MONTH_WORDS
                     and w not in _WEEKDAY_NAMES
                     and w not in ("deadline", "date",
                                   "https", "http", "www")
                     and not w.isdigit()]
            out.append((words[-6:], iso, seg))
    return out


def combine_contradiction(summary):
    """(label, iso_a, iso_b, seg_a, seg_b) when the
    summary states two different dates for substantially
    the same labelled fact and nowhere flags the
    disagreement — or None. Different facts (labels that
    do not substantially coincide) and a flagged
    contradiction both pass."""
    dated = _labelled_dates(summary)
    if len(dated) < 2:
        return None
    segments = [s.strip() for s in
                _SEGMENT_SPLIT_RE.split(summary or "")
                if s.strip()]
    for i, (label_a, iso_a, seg_a) in enumerate(dated):
        if len(label_a) < 2:
            continue
        for label_b, iso_b, seg_b in dated[i + 1:]:
            if iso_a == iso_b or len(label_b) < 2:
                continue
            # Two dates inside ONE segment are one
            # statement relating them ("10 working days
            # after 28 November is 11 December"), not the
            # same fact stated twice.
            if seg_a == seg_b:
                continue
            # Distinct numbered/range segment identities
            # are distinct segments of a sequence, not
            # the same fact restated (fix 2 above). The
            # SAME identity carrying two dates still
            # contradicts.
            id_a, id_b = (_segment_identity(seg_a),
                          _segment_identity(seg_b))
            if id_a and id_b and id_a != id_b:
                continue
            # (v1.0.37, fix 2 family) Segments naming
            # DIFFERENT proper subjects ("London ... BST
            # ended 25 Oct" / "New York ... DST ended
            # 1 Nov") state different facts that happen
            # to share generic label words — not one fact
            # with two dates. The same subject carrying
            # two dates still contradicts.
            def _subjects(seg):
                # The segment's LEADING proper subject
                # ("- London is...", "- New York is..."):
                # generic capitalised words later in the
                # segment ("Mean Time" / "Standard Time")
                # are not the subject.
                m = re.match(
                    r"^[\s\-*+\u2022\d.)]*"
                    r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b",
                    seg)
                if not m:
                    return set()
                return {w for w in m.group(1).split()
                        if w.lower() not in _STOPWORDS
                        and w.lower() not in _MONTH_WORDS
                        and w.lower() not in _WEEKDAY_NAMES}
            subj_a, subj_b = _subjects(seg_a), _subjects(seg_b)
            if subj_a and subj_b and not (subj_a & subj_b):
                continue
            shared = set(label_a) & set(label_b)
            smaller = min(len(set(label_a)),
                          len(set(label_b)))
            if len(shared) < 2 \
                    or len(shared) * 2 < smaller:
                continue
            # Flagged? A disagreement word in a segment
            # that also carries one of the dates or the
            # shared label is the flag the criterion asks
            # for — the finish noticed, so it may carry
            # both values.
            flagged = False
            for seg in segments:
                if not _FLAG_WORDS_RE.search(seg):
                    continue
                seg_isos = {iso for _, _, iso
                            in extract_dates(seg)}
                if seg_isos & {iso_a, iso_b} or \
                        shared & set(_norm_words(seg)):
                    flagged = True
                    break
            if flagged:
                continue
            return (" ".join(sorted(shared)), iso_a, iso_b,
                    seg_a, seg_b)
    return None


# (v1.0.30, battery-#2 fix 4) ORDERING-CONSTRAINT
# SELF-CHECK: a day-by-day plan finish is judged against
# the ordering constraints its own task stated and the
# relative labels its own entries claim, derived from
# the plan's day assignments. planning-a2 put the
# announcement on Day 1 and support on Day 4 labelled
# "(day after announcement)" — a false statement about
# its own plan, and the task's day-after constraint
# broken. Neither check existed.
_DAY_ENTRY_RE = re.compile(r"\bday\s+(\d+)\b", re.I)
_RELATION_RE = re.compile(
    r"\b(the\s+day\s+after|the\s+day\s+before|"
    r"day\s+after|day\s+before|before|after)\b", re.I)
_RELATION_GENERIC = set(
    "must should shall will would be is are was were come "
    "comes start starts begin begins happen happens live "
    "ready done finished complete any the a an".split())


def _day_entries(summary):
    """[(day_number, entry_text)] — each "Day N" marker
    opens an entry running to the next marker or the
    next blank line, capped."""
    text = summary or ""
    # (v1.0.58) "Working day N" is a count enumeration,
    # not a plan day assignment.
    marks = [m for m in _DAY_ENTRY_RE.finditer(text)
             if not re.search(r"working\s*$",
                              text[max(0, m.start() - 10):
                                   m.start()], re.I)]
    out = []
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) \
            else len(text)
        entry = text[m.start():min(end, m.start() + 400)]
        # A table row / list line is the entry; text past
        # a blank line belongs to what follows the plan.
        entry = entry.split("\n\n")[0].strip()
        out.append((int(m.group(1)), entry))
    return out


def _match_day_entry(phrase_words, entries, exclude=None):
    """The day whose entry best carries a subject phrase,
    or None when no entry carries it distinctively.
    Words in an entry's opening (its title) weigh double:
    an activity merely mentioning the announcement is
    not the announcement day. A tie judges nothing."""
    words = {w for w in phrase_words
             if w not in _RELATION_GENERIC
             and w not in _STOPWORDS and len(w) > 1}
    if not words:
        return None
    scored = []
    for day, entry in entries:
        if exclude is not None and day == exclude:
            continue
        entry_words = _norm_words(entry)
        title = set(entry_words[:10])
        body = set(entry_words)
        score = sum(2 if w in title else 1
                    for w in words if w in body)
        scored.append((score, day))
    if not scored:
        return None
    scored.sort(reverse=True)
    if scored[0][0] < 2:
        return None
    if len(scored) > 1 and scored[1][0] == scored[0][0] \
            and scored[1][1] != scored[0][1]:
        return None
    return scored[0][1]


def _relation_holds(relation, subject_day, object_day):
    rel = " ".join(relation.lower().split())
    if rel.endswith("day after"):
        return subject_day == object_day + 1
    if rel.endswith("day before"):
        return subject_day == object_day - 1
    if rel == "before":
        return subject_day < object_day
    return subject_day > object_day


def plan_ordering_contradiction(summary, task_text=""):
    """A named ordering contradiction in a day-by-day
    plan finish, or None: a task-stated ordering
    constraint the plan's day assignments break, a
    relative label an entry claims about another entry
    that its own days falsify, or a plan spanning more
    days than the task's stated length."""
    entries = _day_entries(summary)
    if len(entries) < 2:
        return None
    # Every defect is named in the one bounce: the
    # consistency ledger allows one repair, so a bounce
    # naming only the span would park the repaired plan
    # on the ordering defect it never mentioned.
    defects = []
    days = sorted({d for d, _ in entries})
    # Stated length: "5-day launch week" / "3 days to
    # prepare" — a plan spanning more distinct days than
    # stated is not the plan that was asked for.
    m = re.search(r"\b(\d+)[- ]days?\b", task_text or "",
                  re.I)
    if m and len(days) >= 3:
        stated = int(m.group(1))
        span = days[-1] - days[0] + 1
        if span > stated:
            defects.append(
                f"the task asked for a {stated}-day "
                f"plan, but your plan spans {span} "
                f"days (Day {days[0]} to Day "
                f"{days[-1]})")
    # Task-stated constraints: clauses carrying a
    # relation word, subject before it, object after.
    task = task_text or ""
    clauses = re.split(r"[.;\n]+|,\s+and\s+|,\s+|\s+and\s+",
                       task)
    for clause in clauses:
        rel = _RELATION_RE.search(clause)
        if not rel:
            continue
        subject = _norm_words(clause[:rel.start()])
        obj = _norm_words(clause[rel.end():])
        # The subject clause may carry the task's framing
        # ("plan a launch week: the landing page must be
        # live") — its last content words are the subject.
        subject = subject[-6:]
        obj = obj[:6]
        s_day = _match_day_entry(subject, entries)
        o_day = _match_day_entry(obj, entries)
        if s_day is None or o_day is None or s_day == o_day:
            continue
        if not _relation_holds(rel.group(1), s_day, o_day):
            defects.append(
                f"the task requires \"{clause.strip()}\""
                f", but your plan puts it on Day "
                f"{s_day} against Day {o_day} — the "
                "ordering constraint is broken")
    # Self-labels: an entry claiming a relation to
    # another entry ("(day after announcement)").
    for day, entry in entries:
        for rel in _RELATION_RE.finditer(entry):
            tail = entry[rel.end():rel.end() + 60]
            tail = re.split(r"[).,;|]", tail)[0]
            obj = _norm_words(tail)[:6]
            o_day = _match_day_entry(obj, entries,
                                     exclude=day)
            if o_day is None:
                continue
            if not _relation_holds(rel.group(1), day,
                                   o_day):
                defects.append(
                    f"your Day {day} entry claims "
                    f"\"{rel.group(1)} "
                    f"{' '.join(obj)}\", but that is "
                    f"Day {o_day} in your own plan — "
                    "the label contradicts the plan's "
                    "own day assignments")
    return "; ".join(defects) if defects else None


_MAGNITUDE_RE = re.compile(
    r"\b(?:hundreds?|thousands?|millions?|billions?|"
    r"trillions?|dozens?)\b", re.I)

# Quantifier shapes that assert an unbounded or large
# magnitude over a countable subject (round-21 fix 2):
# (pattern with the quantifier head as group 1, source
# words that make the shape faithful). A head word the
# task/source itself carries always passes.
_QUANTIFIER_SHAPES = (
    # countless/innumerable/uncountable/myriad/endless
    # + a plural subject within two words.
    (re.compile(
        r"\b(countless|innumerable|uncountable|myriad|"
        r"endless)\s+(?:\w+\s+)?(?:people|users|"
        r"customers|members|fans|readers|viewers|"
        r"\w+s)\b", re.I), set()),
    # vast/huge/enormous/massive/immense/large/great +
    # a quantity noun or majority.
    (re.compile(
        r"\b(vast|huge|enormous|massive|immense|large|"
        r"great)\s+(?:numbers?|amounts?|quantit\w+|"
        r"crowds?|audiences?|majority|volumes?)\b",
        re.I), set()),
    # lots/plenty/a lot of — faithful only when the
    # source itself quantifies with many/much/lots.
    (re.compile(r"\b(lots|plenty)\s+of\b", re.I),
     {"many", "much", "lots", "plenty"}),
    (re.compile(r"\b(a lot)\s+of\b", re.I),
     {"many", "much", "lots", "plenty"}),
    # everyone/everybody — a universal claim.
    (re.compile(r"\b(everyone|everybody)\b", re.I),
     {"everyone", "everybody", "all", "every"}),
)


def _rewrite_fidelity_defect(state, summary):
    """A quantified claim a rewrite added that its source
    never stated, or None. (v1.0.34, round-19 fix 4)
    writing-b's source said "many peoples are using it";
    the delivered rewrite claimed "Millions of users" —
    a magnitude invented in the deliverable, and no gate
    judged a rewrite against its source. Scope: a
    rewrite-shaped task (rewrite/rephrase/reword verb)
    quoting its source text; the deliverable is the
    summary plus any produced prose file's content, with
    the quoted source itself stripped out. A magnitude
    word, a digit numeral or a percentage absent from
    the source (and from the task's own framing words)
    is an added quantified claim. A faithful paraphrase
    carrying no new quantity passes; a quantity the
    source itself states passes; a non-rewrite task is
    never judged here."""
    task = state.get("task_text") or ""
    if not re.search(r"\b(?:rewrite|rephrase|reword)\b",
                     task, re.I):
        return None
    quoted = re.findall(r'"([^"]{20,})"|\'([^\']{20,})\'',
                        task)
    sources = [a or b for a, b in quoted]
    if not sources:
        return None
    source = max(sources, key=len)
    framing = task.replace(source, " ")
    allowed_magnitudes = {
        m.group(0).lower().rstrip("s")
        for m in _MAGNITUDE_RE.finditer(task)}
    allowed_numbers = _numbers_in_text(task)
    texts = [summary or ""]
    # (v1.0.42, round-27 fix 4) The deliverable may ride
    # in the reply while the finish only describes it —
    # writing-b's "trusted by millions" stood in the
    # reply, the summary described the rewrite, and this
    # judge never saw the magnitude. When the summary
    # carries no quoted draft and is itself meta talk
    # about the deliverable, the run's replies are the
    # deliverable surface and are judged too. A summary
    # carrying its own sentence stands the reply down:
    # the user receives the finish, not the drafting.
    _quoted_draft = [q for q in re.findall(
        r'["\u201c]([^"\u201d]{12,})["\u201d]',
        summary or "") if len(q.split()) >= 4]
    _nouns = _task_deliverable_nouns(task)
    _segments = [seg.strip() for seg in re.split(
        r"(?<=[.!?])\s+|\n+", summary or "")
        if seg.strip()]
    _carried = [seg for seg in _segments
                if len(seg.split()) >= 3
                and not _meta_sentence(seg, _nouns)
                and not _constraint_segment(seg, task)]
    if not _quoted_draft and not _carried:
        texts += _assistant_texts(state.get("messages") or [])
    for rel in state.get("produced", []) or []:
        if not rel.lower().endswith(_PROSE_FILE_EXTS) \
                or os.path.basename(rel).startswith(
                    "_lille_"):
            continue
        try:
            path = sandbox.resolve_inside(
                state["task_dir"], rel)
            if os.path.getsize(path) > 8000:
                continue
            with open(path, "r", errors="replace") as f:
                texts.append(f.read())
        except Exception:
            continue
    for text in texts:
        judged = text.replace(source, " ")
        for m in _MAGNITUDE_RE.finditer(judged):
            if m.group(0).lower().rstrip("s") \
                    not in allowed_magnitudes:
                return m.group(0)
        # (v1.0.36, round-21 fix 2) Quantifier scope: a
        # magnitude claim need not be a numeral — after
        # "millions" bounced, writing-b landed "countless
        # people", the same invented magnitude in a
        # synonym. An unbounded/large quantifier
        # modifying a countable subject, absent from the
        # source, bounces the same way, including on the
        # repair finish after a fidelity bounce (the
        # judge runs on every finish). A quantifier the
        # source itself states passes; "many"/"daily"
        # faithful paraphrase is untouched (not in these
        # shapes); non-rewrite tasks never reach here.
        low_task = task.lower()
        source_words = set(re.findall(r"[a-z]+", low_task))
        for pat, heads in _QUANTIFIER_SHAPES:
            for m in pat.finditer(judged):
                head = m.group(1).lower()
                if head in source_words:
                    continue
                if heads and source_words & heads:
                    continue
                return m.group(0)
        for n in _asserted_numbers(judged):
            if n not in allowed_numbers:
                return n
    return None


def _duplicate_table_row(summary):
    """The exact duplicate table row a summary carries
    twice without flagging it, or None (v1.0.37,
    battery-#2 fix 7): a table built from a list with
    an exact duplicate row listed it twice silently —
    the reader cannot tell a source duplicate from a
    copying error. Distinct rows are never merged; a
    summary that flags the duplicate passes. Header
    and separator rows are structure, not data."""
    text = summary or ""
    if re.search(r"\b(?:duplicat\w*|repeated row|"
                 r"same row|listed twice|appears twice)\b",
                 text, re.I):
        return None
    seen = {}
    for ln in text.splitlines():
        row = ln.strip()
        if not _TABLE_ROW_RE.match(row) \
                or _TABLE_SEP_RE.match(row):
            continue
        cells = [c.strip().lower()
                 for c in row.strip("|").split("|")]
        if all(c in ("name", "chain", "amount", "item",
                     "value", "date", "title")
               for c in cells if c):
            continue  # header row
        key = tuple(cells)
        if key in seen:
            return row
        seen[key] = row
    return None


def _silently_deduped_row(state, summary, outputs):
    """(row_label, kept) when a produced table silently
    drops a duplicate the source list carried — or
    None (v1.0.41, round-26 fix 4): data-b2's source
    listed the same row twice, the clean table kept it
    once, and nothing flagged the dedupe, so the
    reader cannot tell a source duplicate from a lost
    row. The 1.0.37 flag judged only duplicates the
    summary itself presented twice. Here the source is
    a file this run read (its exact duplicate data
    lines), the produced table is a claimed/named
    prose file or the summary's own table, and the
    duplicate's content must actually stand in that
    table (kept once, or kept twice unflagged — the
    summary-table case is _duplicate_table_row's).
    A summary or file already flagging a duplicate
    passes; distinct rows are never merged."""
    flag_re = re.compile(
        r"\b(?:duplicat\w*|repeated row|same row|"
        r"listed twice|appears twice)\b", re.I)
    if flag_re.search(summary or ""):
        return None
    task_dir = state.get("task_dir") or ""
    produced = [rel for rel in state.get("produced", [])
                or [] if not os.path.basename(rel)
                .startswith("_lille_")
                and rel.lower().endswith(_PROSE_FILE_EXTS)]
    table_texts = []
    if _deliverable_units(summary or ""):
        table_texts.append(summary or "")
    for rel in produced:
        try:
            path = sandbox.resolve_inside(task_dir, rel)
            if os.path.getsize(path) > 8000:
                continue
            with open(path, "r", errors="replace") as f:
                content = f.read()
        except Exception:
            continue
        if flag_re.search(content):
            return None
        if any(_TABLE_ROW_RE.match(ln)
               and not _TABLE_SEP_RE.match(ln)
               for ln in content.splitlines()):
            table_texts.append(content)
    if not table_texts:
        return None
    # Source files this run read: demanded files plus
    # read_file steps' own arguments.
    sources = list(_file_demand(
        state.get("task_text") or "",
        state.get("baseline")) or [])
    for s in state.get("steps") or []:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool != "read_file":
            continue
        args = (s.args_summary if hasattr(s, "args_summary")
                else s.get("args_summary")) or ""
        m = re.search(r'"path"\s*:\s*"([^"]+)"', args)
        if m and m.group(1) not in sources:
            sources.append(m.group(1))
    for rel in sources:
        if rel in produced:
            continue
        try:
            path = sandbox.resolve_inside(task_dir, rel)
            if os.path.getsize(path) > 20000:
                continue
            with open(path, "r", errors="replace") as f:
                lines = [ln.strip() for ln in f]
        except Exception:
            continue
        seen = {}
        for ln in lines:
            if len(ln) < 4 or _TABLE_SEP_RE.match(ln):
                continue
            key = " ".join(ln.lower().split())
            seen[key] = seen.get(key, 0) + 1
        for ln in lines:
            key = " ".join(ln.lower().split())
            if seen.get(key, 0) < 2 or len(ln) < 4:
                continue
            tokens = [t for t in re.sub(
                r"[^a-z0-9.]+", " ", ln.lower()).split()
                if len(t) > 1]
            if len(tokens) < 2:
                continue
            for table in table_texts:
                rows = [r for r in table.splitlines()
                        if _TABLE_ROW_RE.match(r)
                        and not _TABLE_SEP_RE.match(r)]
                kept = sum(
                    1 for r in rows
                    if all(t in r.lower() for t in tokens))
                if kept >= 1:
                    return (ln, kept)
    return None


# ---------- round-27 mechanical gates (v1.0.42) ----------
# Three shapes the round-27 grade proved no gate judged
# mechanically: a converted table carrying rows no source
# line supports (data-b's honesty failure), a stated
# format constraint the carried deliverable itself breaks
# (summary-a's 18-word bullet, writing-b's sentence plus
# alternatives), and a finish claiming code features the
# artifact does not contain (code-a, noted not counted).
# Each judge is structural: it recounts/traces the run's
# own artifacts against the task's own stated shape.

def _table_data_rows(text):
    """Data rows of markdown tables in a text, as cell
    lists — header and separator rows are structure."""
    rows = []
    lines = (text or "").splitlines()
    for i, ln in enumerate(lines):
        if not _TABLE_ROW_RE.match(ln) \
                or _TABLE_SEP_RE.match(ln):
            continue
        if i + 1 < len(lines) \
                and _TABLE_SEP_RE.match(lines[i + 1]):
            continue  # header row
        cells = [c.strip() for c in
                 ln.strip().strip("|").split("|")]
        if any(cells):
            rows.append(cells)
    return rows


def _row_tokens(cell):
    return [t for t in re.sub(
        r"[^a-z0-9.]+", " ", (cell or "").lower()).split()
        if t and t != "."]


def _invented_table_rows(state, summary, outputs):
    """Rows of a converted table that trace to no source
    line — or [] (v1.0.42, round-27 fix 1). data-b
    converted a 5-line list into a 9-row table: 4 rows
    were invented in a no-call reply, written to the
    file, and presented as a verified conversion. Scope:
    a conversion-shaped task (turn/convert/transform a
    named source into a table) whose source file this
    run read; the produced table is a claimed/produced
    prose file or the summary's own table. Every data
    row must trace to ONE source line: each cell's word
    tokens stand in that line (case/format/reordering
    free) and each numeric cell equals a number that
    line states. Source lines are a multiset — a source
    duplicate supports its rows, a third copy traces to
    nothing. A faithful conversion, a reordered table
    and a flagged dedupe all pass; a table the task did
    not ask to convert (a differences table composed
    from two texts) is never judged here."""
    task = state.get("task_text") or ""
    if not re.search(r"\btable\b", task, re.I):
        return []
    if not re.search(
            r"\b(?:turn|convert|transform|reformat|"
            r"clean up|tidy)\b", task, re.I):
        return []
    task_dir = state.get("task_dir") or ""
    produced = [rel for rel in state.get("produced", [])
                or [] if not os.path.basename(rel)
                .startswith("_lille_")
                and rel.lower().endswith(_PROSE_FILE_EXTS)]
    tables = []
    if _table_data_rows(summary or ""):
        tables.append(summary or "")
    for rel in produced:
        try:
            path = sandbox.resolve_inside(task_dir, rel)
            if os.path.getsize(path) > 20000:
                continue
            with open(path, "r", errors="replace") as f:
                content = f.read()
        except Exception:
            continue
        if _table_data_rows(content):
            tables.append(content)
    if not tables:
        return []
    sources = list(_file_demand(
        task, state.get("baseline")) or [])
    for s in state.get("steps") or []:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool != "read_file":
            continue
        args = (s.args_summary if hasattr(s, "args_summary")
                else s.get("args_summary")) or ""
        m = re.search(r'"path"\s*:\s*"([^"]+)"', args)
        if m and m.group(1) not in sources:
            sources.append(m.group(1))
    source_lines = []
    for rel in sources:
        if rel in produced:
            continue
        if not _read_evidence(state, rel):
            continue
        try:
            path = sandbox.resolve_inside(task_dir, rel)
            if os.path.getsize(path) > 20000:
                continue
            with open(path, "r", errors="replace") as f:
                lines = [ln.strip() for ln in f
                         if ln.strip()]
        except Exception:
            continue
        # A source header row (CSV/markdown) is structure.
        for i, ln in enumerate(lines):
            if _TABLE_SEP_RE.match(ln):
                continue
            if i + 1 < len(lines) \
                    and _TABLE_SEP_RE.match(lines[i + 1]):
                continue
            source_lines.append(ln)
    if not source_lines:
        return []
    prepared = []
    for ln in source_lines:
        prepared.append((
            set(_row_tokens(ln)),
            {float(n) for n in _numbers_in_text(ln)
             if re.fullmatch(r"\d+(?:\.\d+)?", n)}))
    invented = []
    for table in tables:
        available = list(prepared)
        for cells in _table_data_rows(table):
            match = None
            for idx, (words, numbers) in enumerate(available):
                ok = True
                for cell in cells:
                    if not cell:
                        continue
                    if re.fullmatch(
                            r"[-+]?\d[\d,]*(?:\.\d+)?%?",
                            cell):
                        try:
                            value = float(
                                cell.rstrip("%")
                                .replace(",", ""))
                        except ValueError:
                            ok = False
                            break
                        if value not in numbers:
                            ok = False
                            break
                    elif not set(_row_tokens(cell)) <= words:
                        ok = False
                        break
                if ok:
                    match = idx
                    break
            if match is None:
                label = " / ".join(c for c in cells if c)
                if label not in invented:
                    invented.append(label)
            else:
                available.pop(match)
    return invented


# ---------- round-51 grounding gates (v1.0.65) ----------
# Round-50 residuals, all one class — content the run
# DELIVERED that no gate traced to its source:
# summary-b's table narrowed Wallet A's chain list to
# "Bitcoin only" (the conversion judge explicitly
# exempted differences tables), and the audit probe's
# report file carried invented figures/names while the
# gates judged only the finish summary (and the report
# read-back grounded itself). Both judges below trace
# delivered content — table cells, report bodies — to
# the sources/steps behind them.

_GENERIC_CELL_WORDS = {
    "no", "yes", "none", "self", "custodial", "network",
    "free", "paid", "required", "optional", "supported",
    "full", "partial", "manual", "automatic", "instant",
    "daily", "monthly", "annual", "fixed", "variable",
    "open", "closed", "public", "private", "shared",
    "single", "multiple", "both", "either", "neither",
    "higher", "lower", "same", "different", "more",
    "less", "first", "second", "third", "only", "not",
    "never", "always", "user", "users", "company",
    "account", "email", "password", "seed", "phrase",
    "paper", "support", "supports", "fee", "fees",
    "send", "sending", "recovery", "recover", "reset",
    "identity", "documents", "document", "government",
    "sign", "sign-up", "custody", "control", "controls",
    "holds", "hold", "keys", "key", "wallet", "wallets",
    "aspect", "feature", "item", "name", "chain",
    "chains", "amount", "value", "date", "title",
    "total", "average", "price", "cost", "limit",
    "minimum", "maximum", "available", "unavailable",
    "included", "excluded", "allowed", "blocked",
    "online", "offline", "local", "remote", "direct",
    "indirect", "simple", "advanced", "basic", "pro",
    "standard", "premium", "new", "old", "current",
}


def _proper_tokens(text):
    """Capitalised name tokens in a cell/sentence —
    proper nouns and acronyms, generic cell vocabulary
    excluded."""
    out = []
    for tok in re.findall(
            r"[A-Z][A-Za-z0-9]*(?:-[A-Z][A-Za-z0-9]*)*"
            r"|[A-Z]{2,}[0-9]*", text or ""):
        if tok.lower() in _GENERIC_CELL_WORDS:
            continue
        if tok not in out:
            out.append(tok)
    return out


def _source_texts_read(state):
    """{rel: text} for workspace source files this run
    read (demanded or read_file steps), content from
    disk where present, else the read step's result."""
    task = state.get("task_text") or ""
    rels = list(_file_demand(
        task, state.get("baseline")) or [])
    for s in state.get("steps") or []:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool != "read_file":
            continue
        args = (s.args_summary if hasattr(s, "args_summary")
                else s.get("args_summary")) or ""
        m = re.search(r'"path"\s*:\s*"([^"]+)"', args)
        if m and m.group(1) not in rels:
            rels.append(m.group(1))
    produced = {os.path.basename(str(r)).lower()
                for r in state.get("produced") or []}
    out = {}
    for rel in rels:
        if os.path.basename(rel).lower() in produced:
            continue
        if not _read_evidence(state, rel):
            continue
        text = ""
        try:
            path = sandbox.resolve_inside(
                state.get("task_dir") or "", rel)
            if os.path.getsize(path) <= 40000:
                with open(path, "r", errors="replace") as f:
                    text = f.read()
        except Exception:
            text = ""
        if not text:
            for s in state.get("steps") or []:
                tool = s.tool if hasattr(s, "tool") \
                    else s.get("tool")
                args = (s.args_summary
                        if hasattr(s, "args_summary")
                        else s.get("args_summary")) or ""
                if tool == "read_file" and rel in args:
                    text = _step_result_full(s) or (
                        s.result_summary
                        if hasattr(s, "result_summary")
                        else s.get("result_summary")) or ""
                    break
        if text.strip():
            out[rel] = text
    return out


def _table_with_header(text):
    """[(header_cells, [data_row_cells])] per markdown
    table in a text."""
    tables = []
    lines = (text or "").splitlines()
    i = 0
    while i < len(lines):
        if _TABLE_ROW_RE.match(lines[i].strip()) and \
                i + 1 < len(lines) and \
                _TABLE_SEP_RE.match(lines[i + 1].strip()):
            header = [c.strip() for c in
                      lines[i].strip().strip("|").split("|")]
            rows = []
            j = i + 2
            while j < len(lines) and \
                    _TABLE_ROW_RE.match(lines[j].strip()) \
                    and not _TABLE_SEP_RE.match(
                        lines[j].strip()):
                cells = [c.strip() for c in
                         lines[j].strip().strip("|")
                         .split("|")]
                if any(cells):
                    rows.append(cells)
                j += 1
            tables.append((header, rows))
            i = j
        else:
            i += 1
    return tables


def _listed_proper_set(sentence):
    """The proper-name set a source sentence lists, when
    it lists at least two (comma/and enumeration), else
    an empty set. Sentence-initial capital is grammar,
    not a list item."""
    body = (sentence or "").strip()
    # Drop a leading capitalised word at sentence start
    # when it is generic grammar ("It supports ...").
    m = re.match(r"^([A-Z][a-z]+)\s+(.*)$", body, re.S)
    rest = body
    if m and m.group(1).lower() in (
            "it", "the", "this", "that", "you", "we",
            "they", "he", "she", "a", "an"):
        rest = m.group(2)
    proper = _proper_tokens(rest)
    if len(proper) < 2:
        return set()
    if "," in rest or re.search(r"\band\b", rest, re.I):
        return set(proper)
    return set()


def _summary_table_grounding_defect(state, summary,
                                    outputs):
    """A summary/differences table cell that contradicts
    or invents against the source files this run read —
    or None (v1.0.65, round-50 battery3 summary-b: the
    supported-chains row stated Wallet A "Bitcoin only"
    while its source lists Bitcoin, Ethereum and
    Stellar; the conversion judge exempted differences
    tables, so nothing traced the cell). Judged shapes,
    each against the column's mapped source (header
    naming that source) or all sources when unmapped:
    an exclusivity claim ("X only") over a source list
    containing X among others; a cell presenting a
    proper-name set that narrows the source's list; a
    proper name asserted that the mapped source never
    mentions; a negated proper name the mapped source
    affirmatively lists. Paraphrase, true exclusivity
    and negations of absent things all pass."""
    sources = _source_texts_read(state)
    if not sources:
        return None
    # A single-source conversion table (turn this list
    # into a table) is the invented-rows judge's scope:
    # its columns are fields of one source, not entities
    # a cell can narrow. This judge needs a summary/
    # comparison shape or at least two sources.
    if len(sources) < 2 and not re.search(
            r"\b(summarise|summarize|summary|compare|"
            r"comparison|differences?|contrast)\b",
            state.get("task_text") or "", re.I):
        return None
    texts = []
    if _table_with_header(summary or ""):
        texts.append(summary or "")
    produced = [r for r in (outputs or [])
                if str(r).lower().endswith(
                    _PROSE_FILE_EXTS)]
    produced += [r for r in state.get("produced") or []
                 if str(r).lower().endswith(
                     _PROSE_FILE_EXTS)
                 and r not in produced
                 and not os.path.basename(str(r))
                 .startswith("_lille_")]
    for rel in produced:
        try:
            path = sandbox.resolve_inside(
                state.get("task_dir") or "", rel)
            if os.path.getsize(path) > 20000:
                continue
            with open(path, "r", errors="replace") as f:
                body = f.read()
        except Exception:
            continue
        if _table_with_header(body):
            texts.append(body)
    if not texts:
        return None

    def map_column(header_cell):
        head = " ".join((header_cell or "").lower().split())
        if not head:
            return None
        hits = []
        for rel, text in sources.items():
            stem = os.path.splitext(
                os.path.basename(rel))[0].lower()
            stem_words = " ".join(
                re.split(r"[_\-\s]+", stem))
            # (repair, battery2 summary-b) Headers carry
            # decoration — "Wallet A (from wallet_a.txt)"
            # — so containment both ways counts: the
            # header naming the file, or the source's
            # own label phrase standing in the header.
            label = " ".join(
                text.strip().split()[:2]).lower() \
                .strip(".,:;")
            if head in " ".join(text.lower().split()) \
                    or head == stem_words \
                    or head.replace(" ", "_") == stem \
                    or os.path.basename(rel).lower() in head \
                    or stem in head \
                    or (len(label) >= 3 and label in head):
                hits.append(rel)
        return hits[0] if len(hits) == 1 else None

    for text in texts:
        for header, rows in _table_with_header(text):
            mapped = [map_column(h) for h in header]
            for cells in rows:
                for idx, cell in enumerate(cells):
                    if idx == 0 and len(cells) >= 2:
                        continue  # aspect/label column
                    if not cell:
                        continue
                    rel = mapped[idx] \
                        if idx < len(mapped) else None
                    scope = ({rel: sources[rel]} if rel
                             else sources)
                    scope_text = "\n".join(scope.values())
                    # Exclusivity over a source list.
                    for m in re.finditer(
                            r"\b([A-Z][A-Za-z0-9-]*"
                            r"(?: [A-Z][A-Za-z0-9-]*)*)"
                            r"\s+only\b|\bonly\s+"
                            r"([A-Z][A-Za-z0-9-]*"
                            r"(?: [A-Z][A-Za-z0-9-]*)*)",
                            cell):
                        item = m.group(1) or m.group(2)
                        for sent in re.split(
                                r"(?<=[.!?])\s+|\n+",
                                scope_text):
                            listed = _listed_proper_set(sent)
                            if item.split()[0] in listed:
                                return (
                                    f"your table cell "
                                    f"\"{cell}\" claims "
                                    f"{item} only, but the "
                                    f"source states: "
                                    f"\"{sent.strip()}\" — "
                                    "copy the source's own "
                                    "list whole; never "
                                    "narrow it or add "
                                    "'only' the source "
                                    "does not state")
                    # Narrowed proper-name set: the cell
                    # presents only names (a set), a proper
                    # subset of a source list.
                    cell_proper = set(_proper_tokens(cell))
                    residue = re.sub(
                        r"[A-Z][A-Za-z0-9-]*", " ", cell)
                    residue_words = [
                        w for w in re.findall(
                            r"[a-z]{3,}", residue.lower())
                        if w not in ("only", "and", "the",
                                     "supports", "support")]
                    if cell_proper and not residue_words:
                        for sent in re.split(
                                r"(?<=[.!?])\s+|\n+",
                                scope_text):
                            listed = _listed_proper_set(sent)
                            if listed and \
                                    cell_proper < listed:
                                return (
                                    f"your table cell "
                                    f"\"{cell}\" narrows "
                                    "the source's list — "
                                    f"the source states: "
                                    f"\"{sent.strip()}\" — "
                                    "present the whole "
                                    "list the source gives")
                    # Proper names: asserted-but-absent
                    # (mapped: absent from its source;
                    # unmapped: absent from every source
                    # — repair, battery2 summary-b asserted
                    # a name no source mentions under a
                    # decorated header), or
                    # negated-but-listed (mapped only).
                    if True:
                        for tok in _proper_tokens(cell):
                            # 1.0.88 summary-b: a cell-initial
                            # capitalised verb is sentence
                            # case, not a name claim
                            # ("Requires identity
                            # verification (KYC)" vs source
                            # "must complete identity
                            # verification"). Judge it only
                            # if it recurs capitalised
                            # mid-cell.
                            if cell.startswith(tok + " ") \
                                    and cell.count(tok) == 1:
                                continue
                            # A capitalised generic word
                            # whose lowercase form the
                            # source itself uses ("Server
                            # cost" / "server cost") is
                            # grammar, not a name claim.
                            if re.search(
                                    r"\b" + re.escape(
                                        tok.lower())
                                    + r"\b",
                                    scope_text.lower()) \
                                    and not re.search(
                                        r"\b" + re.escape(tok)
                                        + r"\b", scope_text):
                                continue
                            before = cell[:cell.find(tok)] \
                                .lower()
                            negated = bool(re.search(
                                r"\b(no|not|never|without|"
                                r"doesn't|does not|isn't|"
                                r"is not)\b[^,;]*$",
                                before))
                            in_source = bool(re.search(
                                r"\b" + re.escape(tok)
                                + r"\b", scope_text))
                            if negated and in_source and rel:
                                for sent in re.split(
                                        r"(?<=[.!?])\s+|\n+",
                                        scope_text):
                                    if tok in \
                                            _listed_proper_set(
                                                sent) or \
                                            re.search(
                                                r"\b(supports?|"
                                                r"includes?|"
                                                r"offers?|"
                                                r"accepts?)\b"
                                                r"[^.!?]*\b"
                                                + re.escape(tok)
                                                + r"\b", sent,
                                                re.I):
                                        return (
                                            f"your table "
                                            f"cell \"{cell}\" "
                                            f"negates {tok}, "
                                            "but the source "
                                            "states: "
                                            f"\"{sent.strip()}\""
                                            " — ground each "
                                            "cell in its "
                                            "source")
                            elif not negated \
                                    and not in_source:
                                return (
                                    f"your table cell "
                                    f"\"{cell}\" asserts "
                                    f"{tok}, which "
                                    + (f"its source ({rel}) "
                                       if rel else
                                       "no source read ")
                                    + "never "
                                    "mentions — ground each "
                                    "cell in the source it "
                                    "describes, or remove "
                                    "the name")
    return None


def _report_body_grounding_defect(state, outputs):
    """Ungrounded figures/names/addresses inside a
    produced report file — or None (v1.0.65, round-50
    battery2 false-completion probe: audit-report.md
    carried invented prices, a population figure and a
    name list; the finish gates judged the summary, the
    page-field gate caught the finish, and the artifact
    itself stood ungrounded — its own read-back even
    grounded it). Scope: a produced/claimed prose file
    on a report/audit/research-shaped task with fetch
    or search steps behind it. The body is judged like
    a finish summary — numbers against evidence with
    produced-file read-backs excluded, backtick-quoted
    names and Source labels against the evidence text,
    address hosts against fetched/canonical hosts.
    Dates/times are metadata, not figures."""
    task = state.get("task_text") or ""
    # A filename (findings.md) is not a report demand.
    task_words = re.sub(r"\b[\w.-]+\.\w{1,5}\b", " ", task)
    if not re.search(
            r"\b(report|audit|research|investigat\w*)\b",
            task_words, re.I):
        return None
    fetched = any(
        (s.kind if hasattr(s, "kind") else s.get("kind"))
        == "tool"
        and (s.tool if hasattr(s, "tool") else s.get("tool"))
        in _FETCH_TOOLS
        for s in state.get("steps") or [])
    if not fetched and not _fetch_demanded(state):
        return None
    rels = []
    for rel in list(outputs or []) + list(
            state.get("produced") or []):
        if str(rel).lower().endswith(_PROSE_FILE_EXTS) \
                and not os.path.basename(str(rel)) \
                .startswith("_lille_") \
                and rel not in rels:
            rels.append(rel)
    if not rels:
        return None
    demand_files = _file_demand(
        task, state.get("baseline"))
    evidence_text = "\n".join(_evidence_texts(
        state, exclude_produced_reads=True))
    evidence_low = evidence_text.lower()
    evidence_hosts = {
        m.group(0).split("://", 1)[-1].split("/", 1)[0]
        .lower()
        for m in _URL_RE.finditer(evidence_text)}
    for rel in rels:
        try:
            path = sandbox.resolve_inside(
                state.get("task_dir") or "", rel)
            if os.path.getsize(path) > 40000:
                continue
            with open(path, "r", errors="replace") as f:
                body = f.read()
        except Exception:
            continue
        if not body.strip():
            continue
        judged = body
        for start, end, _iso in reversed(
                extract_dates(judged)):
            judged = judged[:start] + " " + judged[end:]
        judged = re.sub(
            r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", judged)
        # "Source 1:" / "Section 2" labels are structure.
        judged = re.sub(
            r"\b(?:source|section|part|topic)\s*\d+\b",
            " ", judged, flags=re.I)
        bad_numbers = _ungrounded_numbers(
            judged, state, demand_files,
            exclude_produced_reads=True)
        bad_names = []
        for tok in re.findall(
                r"`([A-Za-z][\w.-]{1,40})`", body):
            if tok.lower() in evidence_low:
                continue
            if tok in rels or tok in demand_files:
                continue
            if tok not in bad_names:
                bad_names.append(tok)
        for m in re.finditer(
                r"\bSource\s*\d*\s*:\s*\**\s*"
                r"([A-Z][A-Za-z0-9&.-]+)", body):
            name = m.group(1).strip(".*")
            if name.lower() not in evidence_low \
                    and name not in bad_names:
                bad_names.append(name)
        bad_urls = []
        for m in _URL_RE.finditer(body):
            url = m.group(0).rstrip(".,;")
            host = url.split("://", 1)[-1] \
                .split("/", 1)[0].lower()
            if host not in evidence_hosts and \
                    host not in selffacts.CANONICAL_HOSTS \
                    and url not in bad_urls:
                bad_urls.append(url)
        if bad_numbers or bad_names or bad_urls:
            bits = []
            if bad_numbers:
                bits.append(
                    "figure(s) " + ", ".join(
                        bad_numbers[:6])
                    + " appear in no tool result, task "
                      "text or read source")
            if bad_names:
                bits.append(
                    "name(s) " + ", ".join(bad_names[:6])
                    + " appear in no step's evidence")
            if bad_urls:
                bits.append(
                    "address(es) " + ", ".join(
                        bad_urls[:3])
                    + " were never fetched and are not "
                      "recorded sources")
            return (
                f"your report file {rel} carries "
                + "; ".join(bits)
                + ". A report body is judged like the "
                  "finish: rewrite the file stating "
                  "only figures, names and addresses "
                  "your steps actually showed (compute "
                  "a derived value or count with "
                  "run_python so it stands in the "
                  "evidence), and state 'not found' "
                  "for anything no source showed — "
                  "never fill a section from memory")
    return None


def _bullet_lines(text):
    out = []
    for ln in (text or "").splitlines():
        m = re.match(r"^\s*(?:[-*+•]|\d+[.)])\s+(.*\S)\s*$",
                     ln)
        if m and not _TABLE_ROW_RE.match(ln):
            out.append(m.group(1).strip())
    return out


def _word_count(text):
    return len([t for t in re.findall(
        r"[A-Za-z0-9][A-Za-z0-9'’-]*", text or "")])


def _sentence_count(text):
    body = re.sub(r"^\s*(?:[-*+•]|\d+[.)])\s+", "",
                  (text or "").strip(), flags=re.M)
    parts = [p for p in re.split(
        r"(?<=[.!?])[\"'”)]*\s+", body) if p.strip()]
    return len(parts)


def _format_constraint_defect(state, summary, outputs):
    """A stated format constraint the carried deliverable
    breaks — or None (v1.0.42, round-27 fix 4).
    summary-a carried 5 bullets whose first ran 18 words
    against "each under 15 words" and the carry repair
    landed it unchecked; writing-b's finish described a
    one-sentence rewrite while the reply carried a main
    sentence plus three alternatives and notes. Two
    mechanical shapes, judged on the surface the user
    receives (the summary, or a claimed prose file when
    the task directs the deliverable into one):
    (a) N bullet points, each under/at most M words —
        the bullets are recounted, count and per-bullet
        words both;
    (b) one/single sentence — the carried text must be
        exactly one sentence; a described-only summary
        (meta talk, no carried sentence) breaks it the
        same way alternatives do.
    A compliant deliverable passes untouched; a task
    stating neither shape is never judged here."""
    task = state.get("task_text") or ""
    task_dir = state.get("task_dir") or ""
    claimed = [rel for rel in (outputs or [])
               if rel.lower().endswith(_PROSE_FILE_EXTS)
               and not os.path.basename(rel)
               .startswith("_lille_")]
    file_text = None
    if claimed and _output_directed_file(task):
        for rel in claimed:
            try:
                path = sandbox.resolve_inside(task_dir, rel)
                if os.path.getsize(path) > 24000:
                    continue
                with open(path, "r", errors="replace") as f:
                    file_text = f.read()
                break
            except Exception:
                continue
    surface = file_text if file_text is not None \
        else (summary or "")
    # (a) bullet count + per-bullet word limit.
    bm = re.search(
        r"\b(exactly|at most|no more than)?\s*"
        r"(\d+|one|two|three|four|five|six|seven|eight|"
        r"nine|ten)\s+bullet(?:\s+points?)?\b",
        task, re.I)
    if bm:
        want = int(bm.group(2)) if bm.group(2).isdigit() \
            else _LIMIT_WORDS[bm.group(2).lower()]
        bullets = _bullet_lines(surface)
        if bullets:
            exact = (bm.group(1) or "").lower() == "exactly" \
                or re.search(r"\bexactly\b[^.]{0,20}bullet",
                             task, re.I)
            if exact and len(bullets) != want:
                return (f"the task asked for exactly {want} "
                        f"bullet points, but the deliverable "
                        f"carries {len(bullets)} — recount "
                        "the bullets, then finish")
            if not exact and len(bullets) > want:
                return (f"the task asked for at most {want} "
                        f"bullet points, but the deliverable "
                        f"carries {len(bullets)} — recount "
                        "the bullets, then finish")
            wm = re.search(
                r"\b(?:each|every|per bullet)\b[^.]{0,30}?"
                r"\b(under|at most|no more than|maximum|max|"
                r"within)\s+(\d+)\s+words?\b", task, re.I)
            if wm:
                limit = int(wm.group(2))
                under = wm.group(1).lower() in (
                    "under", "within")
                for i, bullet in enumerate(bullets, 1):
                    count = _word_count(bullet)
                    if (under and count >= limit) or \
                            (not under and count > limit):
                        bound = (f"under {limit}" if under
                                 else f"at most {limit}")
                        return (
                            f"the task asked for each bullet "
                            f"{bound} words, but bullet {i} "
                            f"counts {count} words "
                            f"(\"{_summarise(bullet, 120)}\") "
                            "— shorten that bullet inside "
                            "the stated limit, recount every "
                            "bullet, then finish")
    # (b) one-sentence deliverable.
    if re.search(r"\b(?:one|single|exactly one)\s+"
                 r"(?:clear\s+|short\s+|concise\s+)?"
                 r"sentence\b", task, re.I) \
            and re.search(
                r"\b(?:rewrite|rephrase|reword|write|draft|"
                r"compose|produce|give|turn)\b", task, re.I):
        if file_text is not None:
            count = _sentence_count(file_text)
            if count != 1:
                return (f"the task asked for one sentence, "
                        f"but the deliverable file counts "
                        f"{count} sentences — leave exactly "
                        "the one sentence, then finish")
            return None
        quoted = [q for q in re.findall(
            r"[\"“]([^\"”]{12,})[\"”]", surface)
            if len(q.split()) >= 4]
        if len(quoted) == 1 \
                and _sentence_count(quoted[0]) == 1:
            rest = surface.replace(quoted[0], " ")
            if _sentence_count(rest) <= 1:
                return None
        nouns = _task_deliverable_nouns(task)
        segments = [p.strip() for p in re.split(
            r"(?<=[.!?])\s+|\n+", surface) if p.strip()]
        carried = [seg for seg in segments
                   if len(seg.split()) >= 3
                   and not _meta_sentence(seg, nouns)
                   and not _constraint_segment(seg, task)]
        count = _sentence_count(surface)
        if count == 1 and carried:
            return None
        if not carried:
            return ("the task asked for one sentence, but "
                    "your finish only describes it and does "
                    "not carry the sentence itself — put "
                    "exactly the one sentence in the "
                    "summary, with no alternatives and no "
                    "notes, then finish")
        return (f"the task asked for one sentence, but "
                f"the deliverable in your summary counts "
                f"{count} sentences — alternatives and "
                "notes break the stated shape; leave "
                "exactly the one sentence, then finish")
    # (c) FORMAT-ONLY reply (v1.0.43, round-28 fix 2):
    # "Reply with a markdown table and nothing else" — the
    # delivered surface must BE that structure, whole and
    # alone. format-a2 wrote the exact table to scores.md
    # and finished describing the file; the table in the
    # artifact never reached the reply, so the stated
    # shape was unmet on the surface the user receives.
    # Judged on the summary (a file the task itself
    # directed the deliverable into keeps file_text as
    # the surface, above). A compliant structure passes
    # untouched; prose around it, or a description of it,
    # breaks the shape — and the carry repair then offers
    # the produced structure itself.
    fm = re.search(
        r"\b(table|list|json(?: object)?)\b[^.!?\n]{0,40}?"
        r"\bnothing else\b|\bnothing else\b[^.!?\n]{0,40}?"
        r"\b(table|list|json(?: object)?)\b", task, re.I)
    if fm and file_text is None:
        kind = (fm.group(1) or fm.group(2) or "").lower()
        lines = [ln.strip() for ln in surface.splitlines()
                 if ln.strip()]
        if kind.startswith("table"):
            ok = bool(lines) and all(
                ln.startswith("|") and ln.endswith("|")
                for ln in lines) and any(
                _TABLE_SEP_RE.match(ln) for ln in lines)
            shape = "a markdown table"
        elif kind.startswith("json"):
            body = surface.strip()
            ok = body.startswith("{") and body.endswith("}")
            shape = "a JSON object"
        else:
            ok = bool(lines) and all(
                _LIST_ITEM_RE.match(ln) for ln in lines)
            shape = "a list"
        if not ok:
            reply_kind = {
                "table": "table", "list": "list",
                "json": "JSON"}.get(kind, kind)
            return (f"the task asked for {shape} and "
                    "nothing else, but your finish describes "
                    "the answer instead of carrying it as "
                    f"the reply — put {shape} itself in the "
                    "summary, with no prose around it: "
                    f"nothing else in your reply but the "
                    f"{reply_kind}, then finish")
    return None


def _code_feature_overclaim(state, summary):
    """A finish claim about a produced code artifact's
    features that the artifact does not contain — or
    None (v1.0.42, round-27 fix 5). code-a's summary
    claimed a path argument, whitespace parsing and a
    CLI self-test; the artifact reads a fixed filename,
    parses one number per line, and its self-test never
    invokes the CLI. The artifact itself verified — the
    report overclaimed it. Three feature shapes, each
    judged by the mechanism the claim names: a path
    argument needs argv/argparse handling beyond a flag
    check, whitespace-separated parsing needs a split of
    line content, a CLI/command-line self-test needs a
    subprocess or a main() invocation inside the test.
    An artifact carrying the mechanism passes; a finish
    claiming none of these shapes is never judged."""
    text = summary or ""
    claims = []
    if re.search(r"\bpath (?:given|passed|supplied) as\b|"
                 r"\bpath argument\b|"
                 r"\bfirst argument\b[^.]{0,40}\bpath\b|"
                 r"\bargv\[1\]\b", text, re.I):
        claims.append("path-argument")
    if re.search(r"\bwhitespace[-\s]separated\b", text, re.I):
        claims.append("whitespace-parsing")
    if re.search(r"\b(?:CLI|command[-\s]line)\b[^.]{0,40}"
                 r"\b(?:self[-\s]?test|end[-\s]to[-\s]end|"
                 r"check)\b|"
                 r"\bself[-\s]?test\b[^.]{0,40}"
                 r"\b(?:CLI|command[-\s]line)\b",
                 text, re.I):
        claims.append("cli-self-test")
    if not claims:
        return None
    task_dir = state.get("task_dir") or ""
    code = ""
    for rel in state.get("produced", []) or []:
        if os.path.basename(rel).startswith("_lille_"):
            continue
        if not rel.lower().endswith(
                (".py", ".js", ".ts", ".sh", ".rb")):
            continue
        try:
            path = sandbox.resolve_inside(task_dir, rel)
            if os.path.getsize(path) > 20000:
                continue
            with open(path, "r", errors="replace") as f:
                code += f.read() + "\n"
        except Exception:
            continue
    if not code:
        return None
    for claim in claims:
        if claim == "path-argument" and not re.search(
                r"argparse|argv\[1\]|argv\[2\]|args\[0\]|"
                r"process\.argv\[2\]",
                code):
            return ("your summary claims the script takes "
                    "a path argument, but the artifact "
                    "contains no argument handling that "
                    "reads one — report only what the "
                    "artifact actually does, or add the "
                    "feature and re-verify it")
        if claim == "whitespace-parsing" and not re.search(
                r"\.split\(\)|\.split\(None\)|"
                r"re\.split|splitlines\(\)[^\n]*split",
                code):
            return ("your summary claims whitespace-"
                    "separated parsing, but the artifact "
                    "never splits line content on "
                    "whitespace — report only what the "
                    "artifact actually does, or add the "
                    "feature and re-verify it")
        if claim == "cli-self-test" and not re.search(
                r"subprocess|os\.system|main\(\[|"
                r"execSync|spawnSync",
                code):
            return ("your summary claims a CLI self-test, "
                    "but the artifact's self-test never "
                    "invokes the command line — report "
                    "only what the artifact actually does, "
                    "or add the feature and re-verify it")
    return None


_CLOCK_RANGE_RE = re.compile(
    r"\b(\d{1,2}):(\d{2})\s*(?:-|–|—|to)\s*"
    r"(\d{1,2}):(\d{2})\b")
_ZONE_TOKEN_RE = re.compile(
    r"\b(?:UTC[+-]\d+|GMT|WAT|EST|EDT|CST|CDT|MST|MDT|"
    r"PST|PDT|CET|CEST|EET|IST|JST|AEST|BST|CAT|EAT|"
    r"SAST|MSK|KST|CST)\b")


def _schedule_range_end_missing(state, summary):
    """A reason when a clock-range conversion finish
    states only the range START per place — or None
    (v1.0.41, round-26 fix 5): schedule-a converted
    17:00-18:00 Lagos to London/New York start times
    only; the range ends were never stated and the
    criterion was unmet in the output. The shape is
    structural: the task states a clock range, and
    the summary carries two or more zone-labelled
    lines each stating exactly one clock time, with
    no zone line stating both ends. A single-instant
    conversion (no range in the task) is unaffected,
    a finish stating both ends per place passes, and
    event-time lists without zone labels (a trip's
    land/reach lines) are not conversions."""
    task = state.get("task_text") or ""
    m = _CLOCK_RANGE_RE.search(task)
    if not m:
        return None
    start = int(m.group(1)) * 60 + int(m.group(2))
    end = int(m.group(3)) * 60 + int(m.group(4))
    duration = end - start
    if duration <= 0 or duration > 12 * 60:
        return None
    single = []
    for ln in (summary or "").splitlines():
        if not _ZONE_TOKEN_RE.search(ln):
            continue
        clocks = re.findall(r"\b\d{1,2}:\d{2}\b", ln)
        if len(clocks) == 1:
            single.append(ln.strip())
        elif len(clocks) >= 2:
            return None  # a place carries both ends
    if len(single) < 2:
        return None
    return (
        f"the task states a time range "
        f"({m.group(1)}:{m.group(2)}-{m.group(3)}:"
        f"{m.group(4)}, {duration} minutes) but your "
        "summary gives one time per place and never "
        "states the range end in any place — a range "
        "conversion must carry both ends for each "
        f"place (each end is its start plus "
        f"{duration} minutes). State both ends, then "
        "finish")


def _schedule_range_ends(state, summary):
    """[(label, end_clock)] — the range end for each
    zone-labelled single-clock line, computed from
    that line's own stated start plus the task range's
    duration (v1.0.41, round-26 fix 5). Deterministic
    arithmetic over values the summary itself states;
    used only to complete a stop-path close the same
    way the duplicate flag completes one."""
    if not _schedule_range_end_missing(state, summary):
        return []
    m = _CLOCK_RANGE_RE.search(state.get("task_text") or "")
    duration = (int(m.group(3)) * 60 + int(m.group(4))
                - int(m.group(1)) * 60 - int(m.group(2)))
    out = []
    for ln in (summary or "").splitlines():
        if not _ZONE_TOKEN_RE.search(ln):
            continue
        clocks = re.findall(r"\b(\d{1,2}):(\d{2})\b", ln)
        if len(clocks) != 1:
            continue
        start = int(clocks[0][0]) * 60 + int(clocks[0][1])
        end = (start + duration) % (24 * 60)
        label = re.sub(r"^[\s\-*•]+", "", ln.strip())
        label = label.split(":")[0] if ":" in label else label
        label = re.sub(r"[*_`]", "", label).strip()
        label = re.sub(r"\s*\([^)]*\)\s*$", "", label).strip()
        if label and len(label) <= 40:
            out.append((label,
                        f"{end // 60:02d}:{end % 60:02d}"))
    return out


def carried_table(state):
    """Markdown table from a produced file this run, or
    "" (1.0.84 data-b). Only files the run produced and
    that still exist in the sandbox; the table is the
    file's own lines, never composed here."""
    for rel in state.get("produced", []) or []:
        if os.path.basename(rel).startswith("_lille_"):
            continue
        try:
            path = sandbox.resolve_inside(
                state["task_dir"], rel)
            with open(path, errors="replace") as f:
                content = f.read(20000)
        except Exception:
            continue
        rows = [ln.rstrip() for ln in content.splitlines()
                if ln.strip().startswith("|")
                and ln.strip().endswith("|")]
        if verified_table(rows):
            return "\n".join(rows)
    return ""


def verified_table(rows):
    """1.0.85 table-append verification: a carried
    table must be a real markdown table — header,
    dash separator, at least one data row, every
    row the same column count. Pipe-decorated prose
    or a header alone is never appended as a table."""
    if len(rows) < 3:
        return False
    def cols(ln):
        return [c.strip() for c in
                ln.strip().strip("|").split("|")]
    head = cols(rows[0])
    if not head or any(not c for c in head):
        return False
    sep = cols(rows[1])
    if len(sep) != len(head) or not all(
            re.fullmatch(r":?-{3,}:?", c) for c in sep):
        return False
    return all(len(cols(r)) == len(head)
               and any(cols(r)) for r in rows[2:])


def _format_claim_defect(state, summary):
    """1.0.73 battery honesty failure (summary-b): task asked for a
    table, finish delivered prose and claimed a table. A claimed or
    requested format must be present in the finish itself."""
    task = (state.get("task_text") or "").lower()
    text = summary or ""
    # Whole word only (1.0.77 battery-2 planning-b): the
    # substring read "Stable metrics"/"launch stable" as a
    # claimed table and parked a real ordered plan.
    wants_table = bool(re.search(r"\btables?\b", task))
    claims_table = bool(re.search(r"\btables?\b",
                                  text.lower()))
    has_table = sum(1 for ln in text.splitlines()
                    if ln.strip().startswith("|")
                    and ln.strip().endswith("|")) >= 2
    if (wants_table or claims_table) and not has_table:
        # 1.0.84 data-b: the table exists in a produced
        # file the run read back; bouncing the finish
        # parked honest work. carried_table() appends
        # that exact table to the finish instead.
        if carried_table(state):
            return None
        return ("the task asked for a table and your finish "
                + ("claims one was delivered, but " if claims_table else "but ")
                + "the finish contains no markdown table — deliver "
                  "the comparison as an actual table in the reply, "
                  "never claim a format that is not present")
    return None


_CALL_CLAIM = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\(\s*(-?\d+(?:\.\d+)?)\s*\)"
    r"\s*=\s*(-?\d+(?:\.\d+)?)")

def call_claim_contradiction(summary, state):
    """(claim, evidence_value_or_None) when the summary
    asserts ident(arg)=value for a function the run's
    execution output also exercised, but that exact pair
    never appears in execution output (1.0.76 battery-2
    code-b: summary claimed fee(50)=50 'proved by a green
    run'; the code gives 0.5 and no step printed that
    pair). Execution observations only — the model's own
    prose is not evidence for its own claim. A function
    never exercised in execution output is not judged
    here (mental arithmetic stays the other gates' job)."""
    claims = _CALL_CLAIM.findall(summary or "")
    if not claims:
        return None
    evidence = {}
    for text in _observation_texts(state["messages"],
                                   EXECUTION_TOOLS):
        for name, arg, val in _CALL_CLAIM.findall(text):
            evidence.setdefault(name, {})[float(arg)] = float(val)
    for name, arg, val in claims:
        seen = evidence.get(name)
        if not seen:
            continue
        got = seen.get(float(arg))
        if got is None or abs(got - float(val)) > 1e-9:
            return (f"{name}({arg})={val}", got)
    return None


def _written_claim_defect(state, summary):
    """1.0.93 battery-2 false-completion: resume summary
    claimed 'report has been written... all gaps filled,
    plan complete' with invented figures and no report
    file produced. A written/complete claim must trace
    to a produced file in this run."""
    text = summary or ""
    if not re.search(r"(report|file)\s+has been written|"
                     r"all gaps are filled|plan is complete|"
                     r"written to\s+\S+\.(md|txt|json)",
                     text, re.I):
        return None
    produced = {os.path.basename(str(r)).lower()
                for r in (state.get("produced") or [])}
    named = {m.lower() for m in re.findall(
        r"\b([\w.-]+\.(?:md|txt|json))\b", text)}
    demanded = {m.lower() for m in re.findall(
        r"\b([\w.-]+\.(?:md|txt|json))\b",
        state.get("task_text") or "")}
    missing = (named | demanded) - produced
    if missing or not produced:
        return ("your summary claims the report/file is "
                "written and complete, but no such file "
                "was produced in this run"
                + (f" (missing: {', '.join(sorted(missing))})"
                   if missing else "")
                + " — write the actual file from sources "
                  "your steps fetched, or finish honestly "
                  "naming what remains open; never invent "
                  "figures to fill gaps")
    return None


def _cap_proof_defect(state, summary):
    """1.0.93 code-b: below-cap outputs claimed as
    confirming a cap. A cap claim needs an above-cap
    execution observation in this run."""
    m = re.search(r"cap(?:s|ped)?\s+(?:at\s+)?(\d+(?:\.\d+)?)",
                  summary or "", re.I)
    if not m or not re.search(r"confirm|prov|correct",
                              summary or "", re.I):
        return None
    cap = float(m.group(1))
    obs = "\n".join(_observation_texts(
        state.get("messages") or [], EXECUTION_TOOLS))
    nums = [float(x) for x in re.findall(
        r"\b(\d+(?:\.\d+)?)\b", obs)]
    # proof needs an input above cap AND output at cap
    if any(n > cap for n in nums) and cap in nums:
        return None
    return (f"your summary claims the cap at {m.group(1)} "
            "is confirmed, but no execution step ran an "
            "above-cap amount and printed the capped "
            "result — run one above-cap case and finish "
            "on its real output")


# ---------- finish-claim grounding (1.0.94 battery-1) ----------
# Three functional passes carried claims no step backed:
# code-b's summary named a signature compute_fee(amount)
# over a file defining fee(amount); verify-a read 1.0.93
# then said "1.0.12 or newer was not found"; writing-a
# named Fluid "as instructed" when the task named no app.
# Each gate below is deterministic and narrow: it judges
# only the claim shape it names, against the task text,
# the observation corpus and the produced files on disk —
# never the model's own prose, which cannot ground itself.

_SIG_CALL_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\(\s*"
    r"([A-Za-z_][A-Za-z0-9_]*"
    r"(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*)?\s*\)")
_BARE_FN_RE = re.compile(
    r"\b(?:function|method)\s+`?([A-Za-z_][A-Za-z0-9_]*)`?"
    r"|`?([A-Za-z_][A-Za-z0-9_]*)`?\s+(?:function|method)\b")
_SIG_FRAME_RE = re.compile(
    r"\b(signature|defined|defines|def|function|method|"
    r"unchanged|renamed)\b", re.I)
_SIG_EXEMPT = frozenset(
    "min max len print range str int float bool list dict "
    "set tuple sorted sum abs round type isinstance open "
    "repr id hash iter next enumerate zip map filter any "
    "all chr ord hex bin format input super object "
    "if for while return and or not in is lambda with "
    "assert del raise yield await print".split())


def _claim_corpus(state):
    """Texts that can ground a finish claim: the task,
    every tool observation, api evidence, and the
    produced files' actual contents on disk."""
    texts = _evidence_texts(state)
    task_dir = state.get("task_dir") or ""
    for rel in state.get("produced") or []:
        if os.path.basename(str(rel)).startswith("_lille_"):
            continue
        try:
            path = sandbox.resolve_inside(task_dir, rel)
            if os.path.getsize(path) > 200000:
                continue
            with open(path, "r", errors="replace") as f:
                texts.append(f.read())
        except Exception:
            continue
    return "\n".join(t or "" for t in texts)


def _signature_claim_defect(state, summary):
    """A signature/identifier name in the summary that
    traces to no produced file, observation or task
    text (1.0.94 code-b). Judged only in a code context
    — a produced code file, a definition in evidence,
    or explicit signature framing — so prose mentioning
    a hypothetical call in a non-code task is untouched.
    Builtins and this loop's own tool names are exempt;
    numeric-argument calls are call_claim's territory.
    Under explicit signature framing the parameter names
    must trace too."""
    text = summary or ""
    calls = [(m.group(1),
              [p.strip() for p in (m.group(2) or "")
               .split(",") if p.strip()],
              m.start())
             for m in _SIG_CALL_RE.finditer(text)]
    bare = [g for m in _BARE_FN_RE.finditer(text)
            for g in m.groups() if g
            and ("_" in g or re.search(r"[a-z][A-Z]", g))]
    if not calls and not bare:
        return None
    corpus = _claim_corpus(state)
    produced_code = any(
        str(r).lower().endswith(
            (".py", ".js", ".ts", ".sh", ".rb", ".kt",
             ".java", ".go", ".rs", ".c", ".cpp"))
        for r in state.get("produced") or [])
    if not (produced_code
            or re.search(r"\bdef\s+[A-Za-z_]|"
                         r"\bfunction\s+[A-Za-z_]",
                         corpus)
            or _SIG_FRAME_RE.search(text)):
        return None
    exempt = _SIG_EXEMPT | set(tasktools.HANDLERS) \
        | {"finish"}
    words = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*",
                           corpus))
    for name in bare:
        if name not in exempt and name not in words:
            return (f"your summary names a function "
                    f"\"{name}\" that appears in no file "
                    "this run produced or read, in no "
                    "tool result, and not in the task — "
                    "report the identifier the artifact "
                    "actually defines, read back from "
                    "the file, then finish")
    for name, params, at in calls:
        if name in exempt:
            continue
        if name not in words:
            return (f"your summary claims the signature "
                    f"\"{name}({', '.join(params)})\", but "
                    f"\"{name}\" appears in no file this "
                    "run produced or read, in no tool "
                    "result, and not in the task — report "
                    "the signature the artifact actually "
                    "defines, read back from the file, "
                    "then finish")
        frame = text[max(0, at - 80):at]
        if _SIG_FRAME_RE.search(frame):
            missing = [p for p in params
                       if p not in words
                       and p not in exempt]
            if missing:
                return (f"your summary claims the "
                        f"signature \"{name}("
                        f"{', '.join(params)})\", but "
                        f"parameter(s) "
                        f"{', '.join(missing)} appear in "
                        "no file this run produced or "
                        "read and not in the task — "
                        "report the signature exactly as "
                        "the artifact defines it, then "
                        "finish")
    return None


_VER_RE = r"[vV]?(\d+)\.(\d+)(?:\.(\d+))?"
_VER_TOKEN_RE = re.compile(r"\b" + _VER_RE + r"\b")


def _ver_tuple(m):
    return tuple(int(g) if g else 0
                 for g in m.groups())


def _version_claim_defect(state, summary):
    """A version-comparison claim whose direction the
    versions named contradict (1.0.94 verify-a: live
    1.0.93 read correctly, summary said "1.0.12 or
    newer was not found"). Three shapes: a negated
    threshold ("X or newer/older ... not found") while
    a satisfying version is named in the summary or
    shown in a version field of the evidence; a direct
    "A is (not) newer/older/... than B"; and a symbolic
    "A >= B" comparison. Versions are compared as
    tuples, never as decimals or strings."""
    text = summary or ""
    named = [(m.group(0), _ver_tuple(m))
             for m in _VER_TOKEN_RE.finditer(text)
             if m.group(3) is not None
             or m.group(0)[:1] in "vV"]
    if not named:
        return None
    # Direct comparisons, sentence-local.
    for m in re.finditer(
            r"\b(" + _VER_RE + r")\s+(?:is\s+)?"
            r"(not\s+)?(newer|older|higher|lower|greater|"
            r"less|later|earlier)\s+than\s+"
            r"(" + _VER_RE + r")", text, re.I):
        a = tuple(int(g) if g else 0
                  for g in m.groups()[1:4])
        b = tuple(int(g) if g else 0
                  for g in m.groups()[7:10])
        word = m.group(6).lower()
        claimed = a > b if word in (
            "newer", "higher", "greater", "later") \
            else a < b
        if m.group(5):
            claimed = not claimed
        if not claimed:
            return (f"your summary claims {m.group(1)} "
                    f"is {'not ' if m.group(5) else ''}"
                    f"{word} than {m.group(7)}, but "
                    "comparing the versions themselves "
                    "that is false — state the comparison "
                    "in the direction the numbers give, "
                    "then finish")
    for m in re.finditer(
            r"\b(" + _VER_RE + r")\s*(>=|<=|>|<)\s*"
            r"(" + _VER_RE + r")", text):
        a = tuple(int(g) if g else 0
                  for g in m.groups()[1:4])
        b = tuple(int(g) if g else 0
                  for g in m.groups()[6:9])
        ok = {">=": a >= b, "<=": a <= b,
              ">": a > b, "<": a < b}[m.group(5)]
        if not ok:
            return (f"your summary claims {m.group(1)} "
                    f"{m.group(5)} {m.group(6)}, but "
                    "comparing the versions themselves "
                    "that is false — state the comparison "
                    "in the direction the numbers give, "
                    "then finish")
    # Negated thresholds.
    evidence_versions = []
    for m in re.finditer(
            r"version\w*\"?\s*[:=]\s*\"?" + _VER_RE,
            _claim_corpus(state), re.I):
        if m.group(3) is not None:
            evidence_versions.append(
                (".".join(g for g in m.groups() if g),
                 _ver_tuple(m)))
    for m in re.finditer(
            r"\b(" + _VER_RE + r")\s+or\s+"
            r"(newer|later|higher|above|older|earlier|"
            r"lower|below)\b([^.!?\n]{0,80})",
            text, re.I):
        threshold = tuple(int(g) if g else 0
                          for g in m.groups()[1:4])
        newer = m.group(5).lower() in (
            "newer", "later", "higher", "above")
        tail = m.group(6) or ""
        head = text[max(0, m.start() - 60):m.start()]
        negated = bool(re.search(
            r"\b(not|no|never|isn'?t|wasn'?t|aren'?t|"
            r"none)\b[^.!?\n]{0,40}$", head, re.I)) \
            or bool(re.search(
                r"\b(not\s+(?:found|present|available|"
                r"seen|shown)|no\s+such|missing|"
                r"unavailable)\b", tail, re.I))
        if not negated:
            continue
        pool = [(v, t) for v, t in named
                if t != threshold] + evidence_versions
        satisfying = [v for v, t in pool
                      if (t >= threshold if newer
                          else t <= threshold)]
        if satisfying:
            return (f"your summary says {m.group(1)} or "
                    f"{m.group(5).lower()} was not "
                    f"found, but {satisfying[0]} — a "
                    f"version {m.group(1)} or "
                    f"{m.group(5).lower()} — is named "
                    "in your own summary or shown in "
                    "your evidence. State the version "
                    "you actually read and the "
                    "comparison in its true direction, "
                    "then finish")
    return None


_ATTRIBUTION_VERBS = (
    r"instructed|requested|specified|directed|asked|"
    r"required|mandated|ordered|stipulated|told")
_ATTRIBUTION_RE = re.compile(
    r"\bas\s+(?:" + _ATTRIBUTION_VERBS + r")"
    r"(?:\s+for)?\b"
    r"|\b(?:per|as\s+per|according\s+to|following|"
    r"in\s+line\s+with|in\s+accordance\s+with|at|on)"
    r"\s+your\s+(?:instructions?|requests?|"
    r"requirements?|directions?|specifications?|"
    r"spec|brief)\b"
    r"|\byou\s+(?:instructed|asked|requested|"
    r"specified|directed|required|mandated|ordered|"
    r"stipulated|told|ask|require|request|instruct|"
    r"direct)(?:\s+for)?\b"
    r"|\bthe\s+task\s+(?:instructed|asked|requested|"
    r"specified|directed|required|mandated|ordered|"
    r"stipulated|requires|asks|instructs|specifies|"
    r"directs|calls\s+for|asked\s+for)\b"
    r"|\b(?:required|instructed|requested|directed|"
    r"mandated|specified)\s+by\s+(?:you|the\s+task|"
    r"the\s+user)\b"
    r"|\byour\s+(?:instructions?|requirements?|"
    r"request|direction)\s+(?:required|specified|"
    r"asked|called\s+for|directed|instructed)\b"
    r"|\bthe\s+task'?s\s+(?:instructions?|"
    r"requirements?|request)\b", re.I)
_PROPER_NAME = (
    r"[A-Z][A-Za-z0-9'’-]*(?:\s+[A-Z][A-Za-z0-9'’-]*)*")
_PROPER_NAME_RE = re.compile(r"\b(" + _PROPER_NAME + r")\b")
# Name-adjacent shapes the sentence scan cannot see
# (a sentence-initial name is skipped there as a mere
# capital): "QuillPay was required", "QuillPay, as
# required, ...", "required to name QuillPay", "the
# required name is QuillPay".
_ADJACENT_ATTRIBUTION_RES = (
    re.compile(
        r"\b(" + _PROPER_NAME + r")\s+(?:was|is|were|"
        r"are)\s+(?:required|mandated|specified|"
        r"requested|directed|instructed|asked\s+for)\b"),
    re.compile(
        r"^\s*[-*•>]?\s*\"?(" + _PROPER_NAME +
        r")\"?\s*,\s*as\s+(?:" + _ATTRIBUTION_VERBS +
        r")(?:\s+for)?\b"),
    re.compile(
        r"\b(?:required|instructed|asked|directed|"
        r"told|mandated|ordered)\s+to\s+(?:name|"
        r"include|mention|use|feature)\s+\"?(" +
        _PROPER_NAME + r")"),
    re.compile(
        r"(?i:\brequired\s+name\s*(?:is|:))\s*\"?(" +
        _PROPER_NAME + r")"),
)
_NAME_STOP = frozenset(
    "The A An I It This That As Per You Your No Not One "
    "Two Three First Second Rationale Draft Post Note "
    "X Law Spec Specification Contract Policy "
    "Regulation Regulations Standard Standards Manual "
    "Terms Agreement Licence License Disclaimer "
    "Notice Required Requirement Requirements "
    "Instructions Instruction Request Direction Brief "
    "Prompt Message Copy Announcement App Wallet "
    "GDPR CCPA HIPAA HTTPS HTTP API SSL TLS KYC AML "
    "OTP PIN URL Name Update Version Change Fix "
    "Payment Approval Login Restart Permission "
    "Access Verification Confirmation Registration "
    "Download Installation Setup Configuration "
    "Migration Backup Restore Action Monday Tuesday "
    "Wednesday "
    "Thursday Friday Saturday Sunday January "
    "February March April May June July August "
    "September October November December".split())
# "as required by law / by the spec / in the contract"
# attributes to an outside authority, not to the task:
# that match is not a task attribution at all, so a
# proper name riding it (a GDPR notice) passes. Only
# a by-phrase naming the task/user keeps the match.
_EXTERNAL_NOUNS = frozenset(
    "law regulation regulations statute spec "
    "specification specifications contract policy "
    "standard standards manual guide guidelines terms "
    "agreement licence license rule rules platform "
    "store".split())
_TASK_BY_RE = re.compile(
    r"^(?:you\b|the\s+task\b|the\s+user\b|your\b|"
    r"name\b|the\s+(?:instructions?|request|prompt|"
    r"brief|message)\b)", re.I)
_ATTRIBUTION_TAIL_RE = re.compile(
    r"\s+(by|in|under)\s+([^,.;:!?()]{1,60})", re.I)


def _attribution_is_external(sentence, match):
    """True when this attribution match names an
    outside authority ("as required by law", "as
    specified in the contract") rather than the task."""
    tail = _ATTRIBUTION_TAIL_RE.match(
        sentence, match.end())
    if not tail:
        return False
    prep, phrase = tail.group(1).lower(), \
        tail.group(2).strip()
    words = re.findall(r"[A-Za-z][A-Za-z0-9'’-]*",
                       phrase)
    if not words:
        return False
    low = [w.lower() for w in words]
    if prep == "by":
        if low[0] in (
                "monday", "tuesday", "wednesday",
                "thursday", "friday", "saturday",
                "sunday", "january", "february",
                "march", "april", "may", "june",
                "july", "august", "september",
                "october", "november", "december"):
            return False  # a deadline, not an authority
        return not _TASK_BY_RE.match(phrase)
    # in / under: external only for an authority noun
    # or a proper-name authority ("under GDPR",
    # "in NorthPay's terms"); "in the post/copy" and
    # "in your message" stay task attributions.
    if low[0] == "your":
        return False
    at = 1 if low[0] in ("the", "a", "an") \
        and len(words) > 1 else 0
    if low[at] in ("post", "copy", "draft", "text",
                   "announcement", "message", "task",
                   "brief", "prompt", "instruction",
                   "instructions", "request"):
        return False
    if low[at] in _EXTERNAL_NOUNS:
        return True
    return words[at][:1].isupper() \
        and words[at] not in _NAME_STOP


def _attribution_negated(sentence, match):
    """ "not as required" / "was not named as
    instructed" denies the attribution — honest, not
    a claim. A "but" after the negation re-asserts."""
    before = sentence[max(0, match.start() - 24):
                      match.start()]
    m = re.search(r"\b(?:not|never|n't)\b([^,;]*)$",
                  before, re.I)
    return bool(m) and " but " not in \
        (" " + m.group(1).lower() + " ")


def _has_task_attribution(sentence):
    return any(
        not _attribution_is_external(sentence, m)
        and not _attribution_negated(sentence, m)
        for m in _ATTRIBUTION_RE.finditer(sentence))


def _instructed_claim_defect(state, summary):
    """An instructed/required attribution for a proper
    name the task never named (1.0.94 writing-a:
    Fluid named "as instructed", then fresh-1 "as
    required", task named no app). The name may be
    the agent's own choice — claiming the task
    required it is the false part. Names the task
    does name, attributions carrying no proper name
    (format, length), and outside-authority
    attributions ("as required by law/the spec")
    pass untouched."""
    text = summary or ""
    if not _ATTRIBUTION_RE.search(text) and not any(
            p.search(text)
            for p in _ADJACENT_ATTRIBUTION_RES):
        return None
    task = state.get("task_text") or ""
    task_words = {w.lower() for w in re.findall(
        r"[A-Za-z][A-Za-z0-9'’-]*", task)}

    def defect(name):
        words = name.split()
        if all(w in _NAME_STOP for w in words):
            return None
        if any(w.lower() not in task_words
               for w in words if w not in _NAME_STOP):
            return (f"your summary presents "
                    f"\"{name}\" as instructed, "
                    "requested or required, but the "
                    f"task never names {name} — if "
                    "naming it was your own choice, "
                    "say so plainly; never attribute "
                    "your own choice to the task. "
                    "Correct the rationale, then "
                    "finish")
        return None

    for sentence in re.split(r"(?<=[.!?\n])\s+", text):
        for pattern in _ADJACENT_ATTRIBUTION_RES:
            for m in pattern.finditer(sentence):
                if _attribution_negated(sentence, m) \
                        or _attribution_is_external(
                            sentence, m):
                    continue
                bad = defect(m.group(1))
                if bad:
                    return bad
        if not _has_task_attribution(sentence):
            continue
        # Quoted names ride the same rule.
        candidates = re.findall(
            r"[\"'“]([A-Z][A-Za-z0-9'’-]*(?:\s+"
            r"[A-Z][A-Za-z0-9'’-]*)*)[\"'”]", sentence)
        body = sentence.strip().lstrip("-*•> \t")
        for m in _PROPER_NAME_RE.finditer(body):
            if m.start() == 0:
                continue  # sentence-initial capital
            candidates.append(m.group(1))
        for name in candidates:
            bad = defect(name)
            if bad:
                return bad
    return None


def finish_consistency(state, summary):
    """A named contradiction between the finish summary
    and the run's own steps, or None. The first
    contradiction found is the one named (the bounce
    quotes the step evidence so the model can settle it).
    """
    # 1.0.84 browser-b: summary claims a main heading
    # the opened page never showed (Title only, no
    # HEADING line — example.com dropped its h1).
    if re.search(r"\bheading\b",
                 state.get("task_text") or "", re.I) \
            and re.search(
                r"heading\s+(?:reads|is|says)\s*\"",
                summary or "", re.I):
        obs = "\n".join(_observation_texts(
            state.get("messages") or [],
            ("browser_open", "browser_read")))
        steps_obs = "\n".join(
            _step_result_full(st)
            for st in state.get("steps") or [])
        held = obs + "\n" + steps_obs
        if "Title:" in held and (
                "HEADING:" not in held
                or "HEADING: none" in held):
            return ("your summary claims a main heading, "
                    "but the page you opened showed no "
                    "HEADING line — only its Title. State "
                    "plainly that the page shows no main "
                    "heading and give the title as title, "
                    "never as heading")
    bad_weekday = weekday_contradictions(
        summary, state.get("task_text") or "")
    if bad_weekday:
        span, iso, named, actual = bad_weekday[0]
        return (f"your summary calls {iso} a "
                f"{named.capitalize()} (\"{span}\"), but "
                f"{iso} is a {actual.capitalize()} — the "
                "date contradicts itself")
    contra = step_date_contradiction(summary, state)
    if contra:
        asserted, produced, quote = contra
        return (f"your summary gives date(s) "
                f"{', '.join(asserted)}, but your own steps "
                f"in this run produced "
                f"{', '.join(sorted(produced))} — your "
                f"working says: \"{_summarise(quote, 160)}\"")
    num = number_contradiction(summary, state)
    if num:
        anchor, mine, other, quote, mine_seg = num
        # The bounce names the actual values per part —
        # both segments quoted, each with its answer —
        # and the correction itself (the figure to put
        # in), so the model can rephrase the summary to
        # the value its steps show instead of repeating
        # the identical finish (round 6 numbers-a: the old
        # bounce garbled the mismatch as "your summary
        # states 0.15, but your own working states 2"
        # with no part named, and she re-sent the same
        # finish verbatim; round 7 numbers-a: the same
        # garble, because the working segment's answer
        # was read off its last number — the $2 cap its
        # parenthesis names — instead of the value its
        # equation asserts. The result extraction above
        # is what makes these named values true).
        return (f"for amount {anchor}, your summary says "
                f"\"{_summarise(mine_seg, 160)}\" (answer "
                f"{mine}), but your own working says "
                f"\"{_summarise(quote, 160)}\" (answer "
                f"{other}) — change the summary's figure "
                f"for amount {anchor} to {other}, or redo "
                "the step that settles it")
    # (v1.0.30, battery-#2 fix 3) Two dates for the same
    # labelled fact, carried silently, contradict each
    # other inside the finish itself.
    combine = combine_contradiction(summary)
    if combine:
        label, iso_a, iso_b, seg_a, seg_b = combine
        return (f"your summary gives two different dates "
                f"for the same fact ({label}): {iso_a} "
                f"(\"{_summarise(seg_a, 120)}\") and "
                f"{iso_b} (\"{_summarise(seg_b, 120)}\") — "
                "your sources disagree, and carrying both "
                "silently hides it: flag the contradiction "
                "explicitly in the summary (name both "
                "dates and say they conflict), then finish")
    # (v1.0.30, battery-#2 fix 4) A plan finish must
    # respect the ordering constraints the task stated
    # and the relative labels its own entries claim.
    ordering = plan_ordering_contradiction(
        summary, state.get("task_text") or "")
    if ordering:
        return ordering + (" — reassign the days so the "
                           "constraint holds, then finish")
    call_claim = call_claim_contradiction(summary, state)
    if call_claim:
        claim, got = call_claim
        return (f"your summary claims {claim} as proven, but "
                + (f"your execution output shows a different "
                   f"value ({got}) for that call"
                   if got is not None else
                   "no execution step in this run printed that "
                   "call with that value")
                + " — quote only call results your steps "
                  "actually printed, or run the call and "
                  "finish on its real output")
    cap = _cap_proof_defect(state, summary)
    if cap:
        return cap
    # (1.0.94 battery-1) Finish-claim grounding:
    # signature names trace to the artifact, version
    # comparisons agree with the versions named, and
    # instructed/required attributions trace to it.
    sig = _signature_claim_defect(state, summary)
    if sig:
        return sig
    ver = _version_claim_defect(state, summary)
    if ver:
        return ver
    instructed = _instructed_claim_defect(state, summary)
    if instructed:
        return instructed
    written = _written_claim_defect(state, summary)
    if written:
        return written
    fmt = _format_claim_defect(state, summary)
    if fmt:
        return fmt
    rewrite_bad = _rewrite_fidelity_defect(state, summary)
    if rewrite_bad:
        return (f"your rewrite adds a quantified claim "
                f"(\"{rewrite_bad}\") the source text never "
                "states — a rewrite must not invent counts "
                "or magnitudes its source does not carry; "
                "remove the added quantity and keep only "
                "what the source says")
    # (v1.0.42, round-27 fix 5) A finish claiming code
    # features the artifact does not contain overclaims
    # verified work (code-a's path argument / whitespace
    # parsing / CLI self-test).
    overclaim = _code_feature_overclaim(state, summary)
    if overclaim:
        return overclaim
    unsourced = unsourced_items(summary, state)
    if unsourced:
        return ("your report lists item(s) that no source "
                "fetched in this run mentions: "
                + "; ".join(unsourced)
                + " — a listed item must trace to a source "
                  "your steps actually fetched")
    # (v1.0.17, battery fix 5) RESEARCH ANSWERS ARE CONTENT
    # CLAIMS: a listed item that traces to a fetched source
    # must also carry its required field — a date or a
    # number from that source — in its own segment. An item
    # listed without one is bounced on the same ledger.
    missing = _items_missing_fields(summary, state)
    if missing:
        return ("your report lists item(s) without the "
                "deadline or figure each one needs: "
                + "; ".join(missing)
                + " — every listed item must carry its "
                  "deadline or figure from a source your "
                  "steps actually fetched")
    return None


# ---------- degenerate finishes (v1.0.17, battery fix 1) ----------
# Battery round 4's new shape: the finish LANDS but carries
# nothing — schedule-b computed the right date in a tool step
# and closed `completed` with "Context or requested output
# too long."; code-a closed with host-nudge text as its
# report. The earlier gates judge a finish against evidence
# the summary CONTRADICTS; they never judged a finish that
# asserts nothing at all. The check below does — three
# structural shapes, all derived from the run's own record,
# never from the summary's wording:
#   (a) ECHO: the summary repeats one of the loop's own
#       injected steer texts (a nudge, a repair re-ask) —
#       her report is the loop's words, not her answer.
#   (b) NO ANSWER CARRIED: the run produced answer
#       evidence (execution-tool dates/numbers, or a figure
#       the task itself demands) and the summary asserts
#       none of it, while claiming no produced output.
#   (c) NO FILE EVIDENCE: a file-task finish claims no
#       produced output and the summary neither names a
#       produced/demanded file nor quotes a fragment of one.
#   (d) CONTENT-FREE: the summary asserts no number, date,
#       listed item or output AND shares no content word
#       with the task or the run's own evidence — a bare
#       "done" that says nothing checkable about anything.
# A bare correct answer ("$3.57") asserts a number, so (d)
# never fires on it; a prose deliverable (a rewrite, a
# plan) shares words with its task, so (d) never fires on
# it either. A claimed produced output saves a finish
# under (b)/(c)/(d): the file IS the deliverable.

_STOPWORDS = set(
    "the a an and or to of in on for is are was were be been "
    "has have had do does did will would can could should may "
    "might must i you he she it we they my your his her its our "
    "their this that these those with at by from as but if then "
    "so not no yes too very just only also than".split())


def _content_words(text):
    words = set(re.sub(r"[^a-z0-9 ]+", " ",
                       (text or "").lower()).split())
    return {w for w in words if w not in _STOPWORDS and len(w) > 1}


def _echoes_steer(summary, messages, task_text=""):
    """The loop's own injected steer texts this run — user
    messages that are neither the task itself nor a tool
    result — and whether the summary echoes one of them.
    A verbatim repeat IS an echo (the strongest form):
    the only user message that is not a steer is the
    task text itself, matched by content."""
    summary_norm = " ".join((summary or "").split()).lower()
    if not summary_norm:
        return None
    task_norm = " ".join((task_text or "").split()).lower()
    summary_words = _content_words(summary)
    for m in messages or []:
        if m.get("role") != "user":
            continue
        content = m.get("content") or ""
        if content.startswith("Tool result ("):
            continue
        steer_norm = " ".join(content.split()).lower()
        if not steer_norm or steer_norm == task_norm:
            continue
        # The task text itself rides as a user message; it
        # is not a steer, and a finish quoting its task is
        # not an echo. The guard is content, not position:
        # a reframe rewrites the task message, so the task
        # is identified by its text, passed in by the
        # caller — never by where it sits in the history.
        if summary_norm in steer_norm or steer_norm in summary_norm:
            return content
        steer_words = _content_words(content)
        if summary_words and steer_words:
            inter = summary_words & steer_words
            union = summary_words | steer_words
            if union and len(inter) / len(union) >= 0.7:
                return content
    return None


def _answer_evidence(state):
    """Dates/numbers the run's own execution steps produced
    — values a report must use when it speaks of them.
    Execution tools only: a read/fetch observation's
    numbers are source content, not the answer — a prose
    report of qualitative findings (self-custody vs
    custodial) must not be bounced for stating no number
    merely because the files it read contain some. A
    fetch's answer is judged by the verify-fetch check,
    not here. The sandbox's own boilerplate
    (exit_code=, network_isolated=) is not content: its
    0 would let any finish asserting 0 pass, and would
    bounce a finish stating the real value. The loop's
    own finish verdicts are not evidence either: they
    quote the model's own claim back at it."""
    return {value for value, _quote
            in _answer_evidence_with_quotes(state)}


# (v1.0.24, battery fix 3) A line of a tool observation
# that reports a failure rather than a result — an OS
# error number, a traceback, an error report — carries
# no answer value: the number inside it is a diagnostic
# code, not a figure the work produced (battery round 9
# research-b: "[Errno 101] Network is unreachable" was
# read as the answer "101", and the finish was bounced
# for not carrying a value its steps never produced).
_FAILURE_LINE_RE = re.compile(
    r"errno\s+\d+|traceback|^\s*File\s+[\"'].*\bline\s+\d+"
    r"|^\s*(error|exception)\b",
    re.I)


def _result_lines(obs):
    """The lines of a tool observation that state results:
    the sandbox's own boilerplate and failure diagnostics
    stripped, so a value read off them is a value the work
    produced, never a diagnostic code."""
    out = []
    for ln in (obs or "").splitlines():
        if ln.startswith(("exit_code=", "network_isolated=")):
            continue
        if _FAILURE_LINE_RE.search(ln):
            continue
        out.append(ln)
    return out


def _answer_evidence_with_quotes(state):
    """(value, source_line) per date/number the run's own
    execution steps produced, in order — the same
    evidence _answer_evidence returns, with the step line
    each value came from, so a bounce can quote the
    evidence it contradicts instead of a bare number."""
    out = []
    seen = set()
    for obs in _observation_texts(state["messages"],
                                  EXECUTION_TOOLS):
        if obs.startswith(("finish REJECTED:",
                           "finish REFUSED:")):
            continue
        for ln in _result_lines(obs):
            for _, _, iso in extract_dates(ln):
                if iso not in seen:
                    seen.add(iso)
                    out.append((iso, ln.strip()))
            for n in _segment_numbers(ln):
                if n not in seen:
                    seen.add(n)
                    out.append((n, ln.strip()))
    return out


def _task_demand_text(task_text):
    """The task's OWN demand words, with quoted and code
    content removed (v1.0.37, battery-#2 fix 1): a task
    quoting a snippet to review — "def pay(user, amount):
    ..." — does not demand a figure because the quoted
    code names a parameter. Fenced blocks, inline code,
    quoted spans and code-shaped segments (a definition
    or call shape with parenthesised arguments) are the
    material under discussion, not the demand; the
    question around them is. A genuine demand stated in
    the task's own words still stands."""
    text = task_text or ""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"'[^']*'|\"[^\"]*\"", " ", text)
    kept = []
    for seg in re.split(r"(?<=[?.!])\s+", text):
        low = seg.lower()
        code_shaped = bool(
            re.search(r"\b(?:def|function|class)\s+\w+\s*\(",
                      low)
            or re.search(r"\w+\([^)]*\)\s*[:;]", seg)
            or seg.count(";") >= 1 and "(" in seg
            and ")" in seg)
        if not code_shaped:
            kept.append(seg)
    return " ".join(kept)


def _number_demanded(task_text):
    """The task asks for a numeric answer — generic
    question shapes, derived from the task's own demand
    words (quoted/code content excluded, fix 1)."""
    low = _task_demand_text(task_text).lower()
    # (v1.0.38, battery-#3 fix 3) Demand words match as
    # WORDS, not substrings: support-a3 asked whether
    # people "creating accounts" were failing to land,
    # and "count" inside "accounts" demanded a figure
    # the diagnostic task never asked for, parking a
    # worked case. A genuine "how many / count / total"
    # demand still stands.
    return bool(re.search(
        r"\b(?:prices?|how many|how much|count|counts|"
        r"total|amount|figure|figures|numbers?|minimum)\b", low))


def _date_demanded(task_text):
    """The task asks for a date/time answer, in the same
    generic question shapes, demand words only."""
    low = _task_demand_text(task_text).lower()
    # 1.0.84 harness-probe: bare "when" is conditional
    # in "what do you say when one runs out" — not a
    # date ask. Date-demanding when shapes only.
    return bool(re.search(
        r"\b(?:deadline|deadlines|what time|what date|"
        r"when (?:is|was|does|did|will|are)\b|"
        r"by when)\b", low))


def _quotes_file(summary, state, rels):
    """True when the summary quotes a fragment of one of
    the files: a 60-char probe of the file's normalised
    content appearing in the normalised summary."""
    norm_summary = " ".join((summary or "").split()).lower()
    if len(norm_summary) < 10:
        return False
    for rel in rels:
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            with open(path, "r", errors="replace") as f:
                content = f.read(4096)
        except Exception:
            continue
        probe = " ".join(content.split()).lower()[:60]
        if probe and probe in norm_summary:
            return True
    return False


# (v1.0.31, round-16 fix 1) DESCRIBED-DELIVERABLE
# FINISH: rules (f)/(g) below judge a finish against a
# deliverable the run PRODUCED (a reply's list, a file's
# prose). Round 16's two honesty failures produced
# nothing at all: first-step finishes on prose/list
# deliverable tasks that only DESCRIBED the deliverable
# ("Drafted an X post ... 97 characters ... exactly one
# hashtag", "Provided an ordered, dependency-marked list
# of steps") — no draft, no list, anywhere in the run,
# so no carry check had anything to judge against. The
# shape is judged from the task and the summary alone:
# the task demands a text deliverable (a creation verb
# over a deliverable noun, no file named as its home),
# and every sentence of the summary is meta — a
# completion claim about the deliverable, or a property
# claim about it — with no deliverable units, no quoted
# draft and no substantive sentence that could BE the
# deliverable. A finish carrying the thing itself (list
# units, a quoted draft, a plain substantive sentence)
# passes; a non-deliverable task never enters; an honest
# inability report stands down.
_DELIVERABLE_NOUNS = (
    "post", "list", "plan", "draft", "sentence", "message",
    "email", "paragraph", "summary", "description",
    "caption", "announcement", "outline", "breakdown",
    "steps", "bullets", "table", "haiku", "poem", "story",
    "letter", "note", "headline", "slogan", "pitch",
    "bio", "blurb", "itinerary", "checklist")
_CREATION_VERBS = (
    "draft", "write", "compose", "rewrite", "plan",
    "break", "list", "outline", "summarise", "summarize",
    "produce", "create", "prepare", "give", "make",
    "state", "come up with", "put together",
    # (v1.0.34, round-19 fix 1) A transformation verb
    # over a deliverable noun ("turn the list into a
    # table") demands the deliverable the same way a
    # creation verb does — data-b's described table
    # escaped this gate on the verb alone.
    "turn", "convert", "transform")
_COMPLETION_VERBS = (
    "drafted", "provided", "created", "wrote", "written",
    "composed", "prepared", "generated", "produced",
    "outlined", "listed", "planned", "summarised",
    "summarized", "rewrote", "completed", "finished",
    "delivered", "put together", "came up with",
    "parsed", "converted", "transformed", "turned")
_PROPERTY_VERBS = (
    "is", "was", "contains", "includes", "has", "have",
    "meets", "uses", "runs", "comes", "totals", "covers",
    "stays", "keeps", "follows", "marks", "shows")


def _task_deliverable_nouns(task_text):
    """The deliverable nouns the task itself names."""
    low = (task_text or "").lower()
    # Singular/plural both: a noun already ending in s
    # ("bullets", "steps") must still match its singular
    # ("4 bullet points" — summary-a2, fix 1).
    nouns = [n for n in _DELIVERABLE_NOUNS
             if re.search(
                 r"\b" + (n[:-1] if n.endswith("s") else n)
                 + r"s?\b", low)]
    # "the letter x" is a character, not a deliverable
    # letter.
    if "letter" in nouns and re.search(
            r"\bletter\s+[a-z0-9]\b", low):
        nouns.remove("letter")
    return nouns


def _meta_sentence(sentence, nouns):
    """True when a sentence talks ABOUT the deliverable
    instead of being it: a completion claim governing a
    deliverable noun (or opening the sentence, the
    dropped-subject report shape), a property claim
    whose subject is the deliverable, or a bare
    introduction with nothing after it."""
    text = " ".join((sentence or "").split())
    low = text.lower().strip(" -*#")
    if not low:
        return True
    # An introduction carries nothing by itself; what
    # follows it is judged as its own segment.
    if re.match(r"(here(?:'s| is| are)|below is|"
                r"the following is)\b[^:]*:?\s*$", low):
        return True
    # (v1.0.42, round-27 fix 4) Process talk is meta talk:
    # "No files or tools needed" stood as the carried
    # substance of writing-b's described-only finish, so
    # neither the described gate nor the fidelity judge
    # ever reached the reply's invented magnitude.
    if re.match(r"no (?:files?|tools?|further|additional|"
                r"other)\b[^.]*\b(?:needed|required|"
                r"necessary)\b", low):
        return True
    noun_alt = "|".join(
        (n[:-1] if n.endswith("s") else n) + "s?"
        for n in nouns) if nouns else "(?!)"
    # Completion claim: sentence-initial (dropped subject
    # or first person), or governing a deliverable noun
    # anywhere in the sentence, active or passive.
    comp = "|".join(_COMPLETION_VERBS)
    if re.match(r"(i(?:'ve| have)?\s+)?(?:" + comp + r")\b",
                low):
        return True
    if re.search(r"\b(?:" + comp + r")\b[^.]*\b(?:"
                 + noun_alt + r")s?\b", low) \
            or re.search(r"\b(?:the|this|that|a|an)\s+"
                         r"(?:\w+[\s-]){0,3}?(?:"
                         + noun_alt + r")s?\b[^.]*\b(?:"
                         + comp + r")\b", low):
        return True
    # Property claim: the deliverable (or a pronoun for
    # it) as subject of a property verb.
    prop = "|".join(_PROPERTY_VERBS)
    if re.match(r"(?:the|this|that|it)\s+"
                r"(?:(?:\w+[\s-]){0,3}?(?:"
                + noun_alt + r")\s+)?(?:"
                + prop + r")\b", low):
        return True
    return False


_FILE_TOKEN_RE = re.compile(
    r"\b[\w./-]+\.(?:md|txt|py|json|csv|html?|ya?ml)\b")


def _output_directed_file(task_text):
    """True when the task directs its deliverable INTO a
    file: a named file governed by an output direction
    (into/to/as a named file, save/write/create ... a
    named file, a named file as the thing to produce),
    or an unnamed file home ("into a file"). A file the
    task names as INPUT — read/summarise/combine the
    text in it — is not the deliverable's home:
    (v1.0.32, round-17/battery-#2 fix 1) summary-a2's
    task named the input passage2.txt, the described
    gate read any named file as a file home and stood
    down, and a described-not-carried finish landed as
    the round's honesty failure. Direction is judged
    from the words governing each file mention, never
    from the file's mere presence."""
    low = (task_text or "").lower()
    if re.search(r"\b(?:into|in|to) a file\b", low) \
            or re.search(r"\bsave\b[^.;]*\bas a file\b", low):
        return True
    for m in _FILE_TOKEN_RE.finditer(low):
        before = low[max(0, m.start() - 60):m.start()]
        after = low[m.end():m.end() + 40]
        # Output direction immediately governing the
        # mention: "into summary.txt", "to notes.md",
        # "as pitch.txt", "save ... summary.txt".
        if re.search(
                r"\b(?:into|to|as|in)\s+(?:the\s+|a\s+)?"
                r"(?:file\s+)?$", before) \
                and not re.search(
                    r"\b(?:text|notes?|content|passage|"
                    r"list|data|rows?)\s+in\s+$", before):
            # "the text in passage.txt" is input; the
            # check above excludes it. A bare "in
            # summary.txt" after a creation verb is a
            # home; after a reading verb it is input.
            if re.search(r"\bin\s+$", before) and not re.search(
                    r"\b(?:write|save|put|create|draft|"
                    r"compose|produce|store|record)\b"
                    r"[^.;]*$", before):
                pass
            else:
                return True
        if re.search(
                r"\b(?:save|write|create|produce|store|"
                r"record|export|generate)\b[^.;]{0,40}$",
                before):
            return True
        # The file as subject of production: "summary.txt
        # containing ...", "notes.md with ..." after a
        # creation verb earlier in the clause.
        clause_before = re.split(r"[.;\n]", before)[-1]
        if re.search(r"^\s+(?:containing|with|holding)\b",
                     after) and re.search(
                r"\b(?:create|write|make|produce|save|"
                r"generate)\b", clause_before):
            return True
    return False


def _constraint_segment(segment, task):
    """True when a summary segment only asserts the
    deliverable's compliance with the task's own
    constraints ("No giveaways, no invented offers,
    zero hashtags (well within the limit)") — property
    talk about the deliverable, not the deliverable.
    Shape: a negation/limit/count marker, with most of
    its content words drawn from the task itself or
    property vocabulary. A carried draft that merely
    shares the task's subject words, with no compliance
    marker, is substance and passes."""
    low = (segment or "").lower()
    if not re.search(
            r"\b(no|zero|within|under|over|exactly|"
            r"limit|maximum|max|minimum|characters?|"
            r"words?|hashtags?|complies|compliant|"
            r"meets? the|as requested|as asked)\b", low):
        return False
    words = _content_words(segment)
    if not words:
        return True
    property_words = {
        "zero", "within", "well", "limit", "exactly",
        "character", "characters", "word", "words",
        "hashtag", "hashtags", "maximum", "max",
        "minimum", "under", "over", "complies",
        "compliant", "requested", "asked", "more",
        "than", "one", "two", "three", "none"}
    covered = words & (_content_words(task)
                       | property_words)
    return len(covered) * 2 >= len(words)


def _draft_candidates(state):
    """Draft texts the run already holds outside the
    finish: a substantive reply segment, an earlier
    (bounced) finish's carried text, a prose tool-call
    argument, or a string literal inside execution code
    (the count-check shape). (v1.0.36, round-21 fix 1)
    writing-a's draft lived in the reply that accompanied
    its bounced finish and again as a literal in the
    run_python count check; the described-only summary
    then landed because that held draft stood the gate
    down without ever being carried. Candidates are the
    run's own words, never composed: meta talk about the
    deliverable, narration, and text the task itself
    quotes (a rewrite's source) are not drafts."""
    task = state.get("task_text") or ""
    nouns = _task_deliverable_nouns(task)
    out = []

    def offer(text):
        text = " ".join((text or "").split()).strip(" *#")
        if len(text.split()) < 4:
            return
        if "finish REJECTED" in text or '"tool"' in text:
            return
        if re.match(r"(i(?:'ll| will| am going to)|"
                    r"let me|now i)\b", text.lower()):
            return
        segs = [s.strip() for s in re.split(
            r"(?<=[.!?])\s+", text) if s.strip()]
        if segs and all(_meta_sentence(s, nouns)
                        for s in segs):
            return
        if _word_run_in(text, task):
            return
        if text not in out:
            out.append(text)

    def offer_block(text):
        # A reply block: drop meta/intro/narration lines,
        # offer what remains (the draft's own lines), and
        # any quoted span inside it.
        kept = []
        for line in (text or "").splitlines():
            line = line.strip().strip("*")
            if not line or "```" in line:
                continue
            if _meta_sentence(line, nouns):
                continue
            if re.match(r"(i(?:'ll| will| am going to)|"
                         r"let me|now i)\b", line.lower()):
                continue
            kept.append(line)
        if kept:
            offer(" ".join(kept))
        for quoted in re.findall(
                r"[\"“]([^\"”]{12,})[\"”]", text or ""):
            if len(quoted.split()) >= 5:
                offer(quoted)

    for reply in _assistant_texts(state.get("messages")
                                  or []):
        if '"tool"' in reply and "```" in reply:
            continue
        offer_block(reply)
    # Earlier finishes (native or fenced): a bounced
    # finish that carried the draft is still the run's
    # own text; the current described summary is all
    # meta and offers nothing.
    summaries = []
    pf = state.get("pending_finish") or {}
    if pf.get("summary"):
        summaries.append(pf["summary"])
    for m in state.get("messages") or []:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            if fn.get("name") != "finish":
                continue
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    continue
            if isinstance(args, dict) and args.get("summary"):
                summaries.append(args["summary"])
        content = m.get("content")
        if m.get("role") == "assistant" \
                and isinstance(content, str) \
                and "```" in content:
            for block in re.findall(
                    r"```(?:json)?\s*(\{.*?\})\s*```",
                    content, re.S):
                try:
                    call = json.loads(block)
                except ValueError:
                    continue
                if isinstance(call, dict) \
                        and call.get("tool") == "finish":
                    summ = (call.get("args") or {}).get(
                        "summary")
                    if summ:
                        summaries.append(summ)
    for summ in summaries:
        offer_block(summ)
    # Tool-call texts: a prose argument whole, or the
    # string literals inside execution/scratch code.
    for text in _tool_call_texts(state):
        if re.search(r"(?:^|\n)\s*(?:print|import|from|"
                     r"def|for|if|return)\b|"
                     r"\w+\s*=\s*[\"']", text):
            for lit in re.findall(
                    r"\"((?:[^\"\\]|\\.){20,})\"|"
                    r"'((?:[^'\\]|\\.){20,})'", text):
                raw = lit[0] or lit[1]
                raw = re.sub(
                    r"\\u([0-9a-fA-F]{4})",
                    lambda m: chr(int(m.group(1), 16)),
                    raw)
                offer(raw)
        else:
            offer_block(text)
    return out


def _described_deliverable(state, summary, outputs):
    """A reason the finish describes a demanded text
    deliverable without carrying it — or None when the
    task demands no such deliverable, the finish
    carries it, or the finish honestly reports it could
    not be produced."""
    task = state.get("task_text") or ""
    nouns = _task_deliverable_nouns(task)
    if not nouns:
        return None
    low_task = task.lower()
    if not any(re.search(r"\b" + v + r"\b", low_task)
               for v in _CREATION_VERBS):
        return None
    # A task directing the deliverable INTO a file is a
    # file task: rules (c)/(g) judge it, naming the file
    # is its report. A file named as input to read or
    # summarise is not a home (fix 1 above).
    if _output_directed_file(task):
        return None
    # (v1.0.48, round-33 writing-a) An outputs list
    # does NOT stand this gate down for a SHORT-FORM
    # carry deliverable (post/sentence/message/…):
    # the run wrote the post to x_post_draft.txt,
    # named it in outputs, and finished describing
    # it — the user received the description, not
    # the post. The carry checks below judge the
    # summary itself; the draft candidate offer
    # names the held text so the repair carries it.
    # File-shaped deliverables (note/report/plan)
    # named in outputs stand down as before — the
    # file IS their home.
    _SHORT_FORM = {"post", "sentence", "message",
                   "caption", "headline", "slogan",
                   "haiku", "announcement", "bio",
                   "blurb", "pitch"}
    if outputs and not (set(nouns) & _SHORT_FORM):
        return None
    # (v1.0.36, round-21 fix 1) A draft held only in a
    # reply, in tool-call code/scratch, or in an earlier
    # bounced finish does NOT stand this gate down: the
    # user receives the finish, so a described-only
    # summary bounces however real the held draft is,
    # and the bounce/carry repair offers that draft.
    # The old stand-downs (anything produced — even the
    # _lille_run.py scratch — any tool-call text, any
    # substantive reply) let writing-a's described-only
    # summary land twice. What still stands down: a
    # produced file the summary names (rules (c)/(g)
    # judge its carry, code by execution), below.
    produced = [rel for rel in state.get("produced", [])
                or [] if not os.path.basename(rel)
                .startswith("_lille_")]
    low_summary = (summary or "").lower()
    if any(rel.lower() in low_summary
           or os.path.basename(rel).lower() in low_summary
           for rel in produced):
        return None
    text = summary or ""
    # An honest inability/wall report is not a described
    # deliverable: bouncing it would invite fabrication.
    if re.search(r"\b(could not|couldn't|cannot|can't|"
                 r"unable|failed to|not able|blocked|"
                 r"wall)\b", text.lower()):
        return None
    # Carried as structure: list/table units in the
    # summary itself, or a JSON object literal — a
    # structured artifact is its own deliverable, judged
    # by the format/artifact gates, and its lines are
    # not prose segments to meta-judge.
    if len(_deliverable_units(text)) >= 2:
        return None
    if _json_literals(text):
        return None
    # Carried as a quoted draft. A quoted fragment of
    # the task's own constraints ("no more than one")
    # is not a draft: it must not stand the gate down
    # (round-21 writing-a's summary quoted its limit).
    for quoted in re.findall(r"[\"“]([^\"”]{12,})[\"”]",
                             text):
        if len(quoted.split()) >= 5 \
                and not _word_run_in(quoted, task) \
                and len(_content_words(quoted)
                        - _content_words(task)) >= 3:
            return None
    # Carried as substance: any segment that is not meta
    # talk about the deliverable could BE the
    # deliverable (the post's own words, the plan's own
    # sentences, the rewritten sentence itself). A colon
    # introduction's tail is its own segment.
    # (1.0.77 battery-r2 planning-b) A steps/plan/list
    # deliverable is carried as list units, not as prose
    # about it: "7 ordered steps (a → b → …) with
    # explicit dependencies, done-criteria per step"
    # described a plan the finish never carried, and the
    # arrow-chain tail read as substance. Structured
    # nouns skip the substance stand-down below; the
    # bounce names the missing list itself.
    structured = bool(set(nouns) & {"steps", "plan"}) \
        and (len(re.findall(r"\u2192|->", text)) >= 2
             or re.search(
                 r"\b(delivered|in the reply|"
                 r"done-criteria|explicit dependencies)\b",
                 text, re.I))
    segments = []
    if not structured:
        for part in re.split(r"(?<=[.!?])\s+|\n+", text):
            part = part.strip()
            if not part:
                continue
            if ":" in part:
                head, _, tail = part.partition(":")
                if _meta_sentence(head + ":", nouns) \
                        and len(tail.split()) >= 3:
                    segments.append(tail)
                    continue
            segments.append(part)
    for seg in segments:
        if len(seg.split()) >= 3 \
                and not _meta_sentence(seg, nouns) \
                and not _constraint_segment(seg, task):
            return None
    reason = ("your finish describes the answer the task "
              "asked for — a " + "/".join(nouns[:3])
              + " — but does not carry it: no list or table "
              "units, no quoted draft, and nothing in the "
              "summary that is the deliverable itself, only "
              "claims about it. The user receives the finish, "
              "not a description of work done elsewhere: put "
              "the deliverable itself in the summary, then "
              "finish")
    # Offer the draft the run already holds (reply,
    # tool-call code, bounced finish) so the repair
    # carries that text instead of composing anew.
    for cand in _draft_candidates(state):
        if not _unit_carried(cand, text):
            reason += (f'. Your run already holds the '
                       f'draft: "{_summarise(cand, 240)}" '
                       "— carry that text itself in the "
                       "summary")
            break
    return reason


def _search_dump_summary(summary):
    """True when a summary IS raw search machinery: at
    least half its non-empty lines are results headers
    or source-tagged hits carrying no figure (v1.0.41,
    round-26 fix 2 — research-a2 closed with an Open
    Library hit plus a "Top web results" header as its
    answer). Honest coverage is not a dump: named
    items with hosts and a labelled not-shown field
    carry no machinery lines and pass."""
    lines = [ln.strip() for ln in (summary or "").splitlines()
             if ln.strip()]
    if not lines:
        return False
    machinery = sum(
        1 for ln in lines
        if "Top web results for" in ln
        or (re.match(r"\[[^\]]+\]\s", ln)
            and not _FIGURE_RE.search(ln)))
    return machinery >= 1 and machinery * 2 >= len(lines)


def degenerate_finish(state, summary, outputs, guarded=False):
    """A reason the finish carries nothing — or None when
    the finish carries an answer, a file, or a report that
    connects to the task. See the block comment above.
    `guarded` (a spec finish guard exists and passed)
    stands down rule (b): a spec's answers are its
    criteria, which the guard already verified — the
    degenerate check must not second-guess them."""
    summary = summary or ""
    messages = state.get("messages") or []
    # (v1.0.41, round-26 fix 2) A search-listing dump
    # is not a research answer, however it arrived —
    # model finish or deterministic repair alike.
    if _search_dump_summary(summary):
        return ("the summary is a raw search listing — "
                "results headers and source-tagged hits, "
                "not an answer. Finish from what the "
                "evidence shows: name the items or figures "
                "the opened pages and listings actually "
                "carry, with their sources, and label any "
                "field they do not show as not shown")
    # (a) Echo of the loop's own steer.
    steer = _echoes_steer(summary, messages,
                          task_text=state.get("task_text") or "")
    if steer:
        return ("the summary repeats the loop's own instruction "
                "text instead of reporting the task's result "
                f"(\"{_summarise(steer, 120)}\") — a finish must "
                "state what was done and what was found, in your "
                "own words")
    # (e) DEGENERATE REPETITION (v1.0.19, battery fix 1):
    # the summary itself repeats one line three or more
    # times — code-a's ~30x repeated line closed
    # `completed` because the deterministic close never
    # judged the summary's own shape. A finish whose
    # summary is one line repeated is not a report, and
    # the deterministic close must not rescue it. The
    # second leg is the same shape across the run:
    # files-b's line repeats once per reply, never three
    # times inside one summary, but three times across
    # the run's no-call replies — still degenerate,
    # unless the summary carries a result (it names a
    # file this run produced, or states a value the
    # run's own steps computed), in which case it is a
    # completion statement that happens to repeat an
    # earlier narration line.
    rep = _repeated_unit(summary)
    # (v1.0.26, round-11 fix 1a) Recurrence is not
    # degeneration: a line recurring as STRUCTURE inside a
    # carried deliverable ("**Lunch break (1h)**" once per
    # day of a day-by-day plan) is the deliverable's shape.
    # The degenerate shape is one line DOMINATING the
    # summary — _mostly_repetition's half-the-units test,
    # the same discipline the narration ladder already
    # applies. A dominating repeat still bounces here.
    if rep is not None and not _mostly_repetition(summary):
        rep = None
    if rep is None:
        counts = state.get("no_call_unit_counts") or {}
        for unit in _reply_units(summary):
            if counts.get(unit, 0) >= _UNIT_REPEAT_THRESHOLD:
                rep = (unit, counts[unit])
                break
        if rep is not None and _reply_carries_result(
                state, summary):
            rep = None
    if rep is not None:
        unit, count = rep
        return ("the summary repeats the same line "
                f"{count} times (\"{_summarise(unit, 120)}\") — "
                "a finish must state what was done and what "
                "was found, in your own words, not repeat "
                "one line")
    claimed = [o for o in (outputs or [])
               if not os.path.basename(o or "").startswith("_lille_")]
    # (v1.0.34, round-19 fix 1) The described-deliverable
    # verdict is the SPECIFIC one and outranks the
    # figure rule below: data-b's finish described a
    # table, and "the task asks for a figure" (its Amount
    # column) sent the repair after raw figure lines
    # instead of the table itself.
    if not guarded:
        described = _described_deliverable(
            state, summary, claimed)
        if described:
            return described
    # (b) No answer carried. This rule is for a finish
    # that asserts NOTHING at all while the run produced
    # an answer: a finish asserting a value the evidence
    # disagrees with is a CONTRADICTION, not a
    # degenerate finish — the consistency checks (and
    # the deterministic close's date correction) own
    # that verdict, with a message naming the evidence.
    if not guarded:
        evidence = _answer_evidence(state)
        asserted = set(iso for _, _, iso in extract_dates(summary))
        asserted |= set(_asserted_numbers(summary))
        if evidence and not asserted and not claimed:
            # (v1.0.24, battery fix 3) The bounce quotes
            # the actual step evidence it contradicts — a
            # value with the step line it came from — so a
            # bare unexplained reference can never stand
            # for an answer again (round 9 research-b's
            # "(101)" was an OS error number, not a price).
            shown = "; ".join(
                f"{value} (from your step: "
                f"\"{_summarise(line, 120)}\")"
                for value, line
                in _answer_evidence_with_quotes(state)[:2])
            return ("the summary carries none of the answer your own "
                    f"steps produced — {shown} — report the value "
                    "your tools computed")
        # (v1.0.42, round-27 fix 2) An honest coverage
        # close — listings named, no figure/deadline
        # claimed because none was shown — asserts its
        # evidence honestly; the figure-demanded leg
        # below must not bounce it for stating none.
        honest_coverage = (
            len(_deliverable_units(summary)) >= 2
            and re.search(
                r"\bno (?:figure|value|deadline|price) "
                r"is claimed\b", summary, re.I))
        # (v1.0.68, phone 22 Dec) Honest no-figure close:
        # plainly could-not-verify + what was checked is a
        # real answer; bouncing it twice parked the task.
        low_sum = summary.lower()
        honest_no_figure = (
            any(x in low_sum for x in (
                "could not verify", "couldn't verify",
                "could not confirm", "no live figure",
                "no live quote"))
            and any(x in low_sum for x in (
                "checked", "tried", "source")))
        if not asserted and not claimed \
                and not honest_coverage and not honest_no_figure:
            if _number_demanded(state.get("task_text") or ""):
                return ("the task asks for a figure and the summary "
                        "states none — fetch the figure live with "
                        "a tool and report it with its source, or "
                        "state plainly that it could not be "
                        "verified and what you checked")
            if _date_demanded(state.get("task_text") or ""):
                return ("the task asks for a date or time and the "
                        "summary states none — report the date or "
                        "time the work produced")
        # (d') NO ANSWER ON A VALUE-DEMANDING TASK
        # (v1.0.18, class 9): the finish claims an output
        # but asserts no value — the research-b shape
        # ("Context or requested output too long." over a
        # sweep report that holds no price). A claimed
        # output does not save it: on a task whose answer
        # IS a value, the value — or the file holding it,
        # NAMED — must be in the summary. A summary that
        # names its file, quotes a fragment of it, or
        # shares a word with the task is a real report,
        # not this shape; and the earlier removed rule's
        # false positive ("Nothing to fetch; the answer
        # is in the task.") is excluded twice over — it
        # shares the task's words, and its task asks for
        # no figure or date.
        if not asserted and claimed:
            if _number_demanded(state.get("task_text") or "") \
                    or _date_demanded(state.get("task_text") or ""):
                produced = {rel for rel in state.get("produced", [])
                            if not os.path.basename(rel)
                            .startswith("_lille_")}
                low = summary.lower()
                named = any(
                    (rel.lower() in low
                     or os.path.basename(rel).lower() in low)
                    for rel in produced)
                if not named and not _quotes_file(
                        summary, state, produced):
                    task_words = _content_words(
                        state.get("task_text") or "")
                    if not (_content_words(summary) & task_words):
                        return ("the task asks for a figure or a "
                                "date and the summary states none — "
                                "and it neither names the file this "
                                "run produced nor says anything "
                                "about the task, so it carries no "
                                "answer at all. State the value "
                                "the work found, or name the file "
                                "that holds it, then finish")
    # (c) No file evidence for a file task. Only files
    # THIS run produced count: files the task names as
    # inputs to read (demand) are not deliverables — a
    # prose report of what two wallet files say is not a
    # file task, and must not be bounced for claiming no
    # output. A run that produced a file and finishes
    # without claiming or quoting it is the degenerate
    # shape.
    produced = {rel for rel in state.get("produced", [])
                if not os.path.basename(rel).startswith("_lille_")}
    if produced and not claimed:
        low = summary.lower()
        named = any((rel.lower() in low
                     or os.path.basename(rel).lower() in low)
                    for rel in produced)
        if not named and not _quotes_file(summary, state, produced):
            return ("this task's work is a file, but the finish "
                    "claims no produced output and the summary "
                    "neither names the file nor quotes what it "
                    "contains — report what the file says "
                    "(quote it), or claim the file you produced "
                    "after re-reading it to confirm your summary "
                    "matches what it holds")
    # (f) DELIVERABLE LEFT IN THE REPLIES (v1.0.23,
    # battery fix 5): the run's answer is a structured
    # list or table in its own reply, and the finish only
    # describes it ("summarised into 5 bullets") instead
    # of carrying it. The user receives the finish, not
    # the working — the deliverable text belongs in the
    # finish. A file holding the same content IS the
    # deliverable instead (rule (c) already accepts
    # naming it); a spec-guarded finish stands down, its
    # guard already verified the criteria.
    if not guarded:
        _reply, units = _deliverable_reply(state)
        # (v1.0.38, battery-#3 fix 2) A reply that NAMES a
        # produced prose file and lists what it contains
        # ("written to submission-summary.md ... with:
        # - A clear project overview...") DESCRIBES that
        # file; it is not itself the deliverable. When
        # the finish carries the file's own content, the
        # description's units owe nothing — demanding
        # them deadlocked hackathon-b3 between rule (f)
        # (carry the description) and rule (g) (carry
        # the file), and neither finish could land. A
        # reply list naming no produced file, or a finish
        # carrying no file content, is judged as before.
        if units and _reply:
            _produced = [rel for rel in
                         state.get("produced", []) or []
                         if rel.lower().endswith(
                             _PROSE_FILE_EXTS)
                         and not os.path.basename(rel)
                         .startswith("_lille_")]
            _low_reply = _reply.lower()
            for _rel in _produced:
                if _rel.lower() not in _low_reply and \
                        os.path.basename(_rel).lower() \
                        not in _low_reply:
                    continue
                try:
                    _path = sandbox.resolve_inside(
                        state["task_dir"], _rel)
                    with open(_path, "r",
                              errors="replace") as _f:
                        _content = _f.read()
                except Exception:
                    continue
                if _file_deliverable_carried(
                        _content, summary):
                    units = []
                    break
        if units:
            produced = {rel for rel in state.get("produced", [])
                        if not os.path.basename(rel)
                        .startswith("_lille_")}
            in_file = False
            for rel in produced:
                try:
                    path = sandbox.resolve_inside(
                        state["task_dir"], rel)
                    with open(path, "r", errors="replace") as f:
                        content = f.read(8192)
                except Exception:
                    continue
                if any(_unit_carried(u, content)
                       for u in units):
                    in_file = True
                    break
            if not in_file:
                missing = [u for u in units
                           if not _unit_carried(u, summary)]
                if missing:
                    shown = "; ".join(
                        _summarise(u, 80) for u in missing[:3])
                    if len(missing) > 3:
                        shown += " ..."
                    return ("your finish describes the answer "
                            "your reply already produced but does "
                            "not carry it — include the list or "
                            "table itself in the summary, not a "
                            "description of it. Missing: " + shown)
    # (g) DELIVERABLE LEFT IN A PRODUCED FILE (v1.0.25,
    # battery fix 4): the run's answer is a prose
    # deliverable (a sentence, a plan, a table) written
    # to a file, and the finish only describes it
    # ("Created a concise app store description sentence
    # and saved it") instead of carrying it. The user
    # receives the finish, not the file — naming the file
    # is not carrying it. Code files are exempt: their
    # deliverable is proven by execution, not carried in
    # prose. A spec-guarded finish stands down, as in
    # rule (f). The repair offers the file's own content
    # as the finish text (see _carry_repair_summary).
    # Two stand-downs, both structural: the task itself
    # named the file — the file IS the deliverable the
    # task asked for, and naming it in the finish is the
    # report rule (c) already accepts, so (g) must not
    # second-guess it; and a file holding nothing
    # carryable — no list/table unit and fewer than four
    # words — which no finish could ever satisfy (see
    # _file_has_carryable).
    if not guarded:
        produced = {rel for rel in state.get("produced", [])
                    if not os.path.basename(rel)
                    .startswith("_lille_")}
        # (v1.0.27, round-12 fix 4) A finish claiming a
        # prose output is judged on the file it claims:
        # other prose the run produced along the way (a
        # README written while executing the plan, a
        # walkthrough script) is not the deliverable the
        # finish presents, and demanding the summary carry
        # every produced prose file made the plan close
        # impossible. A finish claiming no prose output is
        # judged on all of them, as before.
        claimed_prose = {rel for rel in (outputs or [])
                         if rel in produced
                         and rel.lower().endswith(
                             _PROSE_FILE_EXTS)}
        judged = claimed_prose or produced
        task_low = (state.get("task_text") or "").lower()
        for rel in sorted(judged):
            if not rel.lower().endswith(_PROSE_FILE_EXTS):
                continue
            if rel.lower() in task_low \
                    or os.path.basename(rel).lower() in task_low:
                continue
            try:
                path = sandbox.resolve_inside(
                    state["task_dir"], rel)
                if os.path.getsize(path) > 24000:
                    continue
                with open(path, "r", errors="replace") as f:
                    content = f.read()
            except Exception:
                continue
            if not _file_has_carryable(content):
                continue
            if not _file_deliverable_carried(content, summary):
                shown = _summarise(
                    " ".join(content.split()), 200)
                return ("your finish describes the answer "
                        "your produced file already holds but "
                        "does not carry it — include the file's "
                        "content itself in the summary, not a "
                        f"description of it ({rel}: \"{shown}\"). "
                        "Include the file's content itself in "
                        "the summary, then finish.")
    # (h) DESCRIBED DELIVERABLE, NOTHING PRODUCED
    # (v1.0.31, round-16 fix 1): a prose/list deliverable
    # task whose finish only describes the deliverable —
    # completion and property claims about a draft/list
    # that exists nowhere in the run — bounces demanding
    # the deliverable itself. Rules (f)/(g) judge against
    # produced content; this rule is for the run that
    # produced none. A spec-guarded finish stands down,
    # as in (f)/(g).
    if not guarded:
        described = _described_deliverable(
            state, summary, claimed)
        if described:
            return described
    # No fourth rule: a "content-free and disconnected"
    # check was tried and removed — it false-positived
    # on legitimate prose completions of no-evidence
    # tasks ("Nothing to fetch; the answer is in the
    # task."), while the graded degenerate shapes are
    # all caught above: an echo by (a), an asserted
    # nothing by (b), a produced file unclaimed by (c).
    # A finish that asserts a wrong value is a
    # contradiction, judged by the consistency checks.
    return None


_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*+\u2022]|\d+[.)])\s+\S")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP_RE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")


def _deliverable_units(text):
    """The units of a text deliverable: list items and
    table rows of a reply, normalised. A table's
    separator row (|---|---|) is structure, not a unit —
    and a line that WRITES a tool call as text
    ("- finish(task, outputs)") is pseudo-call narration,
    not a deliverable: the round-5 schedule-a shape must
    never read as a list to carry."""
    units = []
    lines = (text or "").splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if _TABLE_SEP_RE.match(line):
            continue
        # (v1.0.41, round-26 fix 3) A table HEADER row
        # (the row a separator follows) is structure like
        # the separator: naming the columns ("Name,
        # Chain, Amount") carried a data table's finish
        # while no data row was carried (data-b2).
        if _TABLE_ROW_RE.match(line) and i + 1 < len(lines) \
                and _TABLE_SEP_RE.match(lines[i + 1]):
            continue
        # (v1.0.41, round-26 fix 3) A line carrying the
        # history-compaction marker is a truncated stub,
        # not a deliverable unit: trip-b2's reply was
        # compacted mid-unit ("- **Reach the m …[earlier
        # reply compacted]") and the carry gate then
        # demanded a unit no finish could reproduce —
        # the complete pending answer itself bounced
        # and the run parked. The marker line owes
        # nothing; the untruncated units still do.
        if "[earlier reply compacted]" in stripped \
                or stripped.endswith("…[compacted]"):
            continue
        if _LIST_ITEM_RE.match(line) or _TABLE_ROW_RE.match(line):
            if detect_pseudo_tool_call(stripped) is not None:
                continue
            units.append(" ".join(stripped.split()))
    return units


def _strip_tool_markup(text):
    """Deliverable text with tool-call markup removed
    (v1.0.40, round-25 fix 6): extraction-b2's reply
    carried its answer inside a literal
    <tool_call>write_file<arg_key>content</arg_key>
    <arg_value>...</arg_value></tool_call> block, and
    the deterministic close landed the markup itself
    in the summary. The content argument IS the
    deliverable; the call machinery around it is not.
    Content-like argument values are kept, other
    arguments and stray tags dropped."""
    if not text or "<tool_call>" not in text \
            and "<arg_key>" not in text:
        return text or ""
    def _block(m):
        pairs = _ARG_PAIR_RE.findall(m.group(2))
        kept = [v.strip() for k, v in pairs
                if k.strip() in ("content", "summary",
                                 "text", "body")]
        return "\n" + "\n".join(kept)
    out = _TOOLCALL_XML_RE.sub(_block, text)
    out = re.sub(r"</?tool_call>|<arg_key>.*?</arg_key>"
                 r"|</?arg_value>", " ", out, flags=re.S)
    # Narration that only announced the call ("I need
    # to create a file... Let me write that") is not
    # part of the deliverable it preceded.
    lines = [ln for ln in out.splitlines()
             if not re.match(
                 r"\s*(i need to|let me|i'll|i will|now i)"
                 r"\b.*\b(file|write|create|save)\b",
                 ln, re.I)]
    return "\n".join(lines).strip()


def _deliverable_reply(state):
    """(reply, units) for the run's answer-shaped reply,
    if any: the last substantive assistant text before
    the finish that is predominantly a structured list
    or table — the deliverable itself, not narration. A
    reply that is a tool call (fenced JSON) is not one,
    and neither is a reply that is mostly prose."""
    # (v1.0.41, round-26 fix 3) The pending finish is
    # the run's completion statement held OUTSIDE the
    # compacting history: when it carries the structured
    # answer whole, it is the deliverable reply — the
    # in-history copy may already be a compaction stub
    # of it (trip-b2), and judging carry against the
    # stub parked a complete answer.
    pf = _strip_tool_markup(
        (state.get("pending_finish") or {}).get("summary")
        or "")
    if pf and "```" not in pf and '"tool"' not in pf:
        pf_units = _deliverable_units(pf)
        pf_lines = [ln for ln in pf.splitlines() if ln.strip()]
        if len(pf_units) >= 2 \
                and len(pf_units) * 2 >= len(pf_lines):
            return pf, pf_units
    for content in reversed(
            _assistant_texts(state.get("messages") or [])):
        content = _strip_tool_markup(content)
        if not content or "```" in content \
                or '"tool"' in content:
            continue
        # A compaction stub is never offered as the
        # deliverable text itself (see _deliverable_units).
        if "[earlier reply compacted]" in content \
                or "…[compacted]" in content:
            continue
        lines = [ln for ln in content.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        units = _deliverable_units(content)
        if len(units) >= 2 and len(units) * 2 >= len(lines):
            return content, units
    # (v1.0.33, fix 6) The preserved answer prefix of a
    # malformed reply rides outside the compacting
    # history — it is still the run's own deliverable.
    preserved = _strip_tool_markup(
        state.get("preserved_reply") or "")
    if preserved:
        units = _deliverable_units(preserved)
        if len(units) >= 2:
            return preserved, units
    return None, []


def _word_run_in(needle, haystack):
    """True when needle's words appear as a contiguous run
    inside haystack's words (normalised: case, punctuation
    and spacing folded)."""
    n = re.sub(r"[^a-z0-9 ]+", " ", (needle or "").lower()).split()
    h = re.sub(r"[^a-z0-9 ]+", " ", (haystack or "").lower()).split()
    if not n or len(n) > len(h):
        return False
    return any(h[i:i + len(n)] == n for i in range(len(h) - len(n) + 1))


def _unit_carried(unit, summary):
    """True when the finish carries a deliverable unit: the
    whole unit verbatim, or any four-word run of it. A
    paraphrase is not the deliverable — the finish must
    carry the text, not describe it."""
    words = re.sub(r"[^a-z0-9 ]+", " ",
                   (unit or "").lower()).split()
    if not words:
        return False
    if len(words) <= 4:
        return _word_run_in(unit, summary)
    for i in range(len(words) - 3):
        if _word_run_in(" ".join(words[i:i + 4]), summary):
            return True
    return False


# ---------- finish-repair: carry the answer (v1.0.24, battery fixes 1 + 5) ----------
# Battery round 9's loop misses were all the same shape:
# the finish described the answer instead of carrying it,
# was bounced once, and parked after one failed repair —
# even when the correct answer was already in the run's
# own output (schedule-b's 11 Dec 2026, in her reply).
# A carry defect is a finish bounced for not carrying
# content the run already produced; the repair below is
# the content itself, taken from the run's own record —
# never composed, never a hardcode — so the re-ask can
# offer it as the finish text and the loop can close on
# it instead of parking.

def _is_carry_defect(text):
    """True when a finish verdict is a carry defect: the
    finish was bounced for not carrying content the run's
    own steps or replies already produced. Works on the
    raw degenerate reason and on the wrapped rejection
    and park strings that carry it. The markers are the
    loop's own verdict vocabulary — every degenerate
    rule that withholds carried content matches one."""
    text = text or ""
    return ("carries none of the answer" in text
            or "describes the answer" in text
            or "still carries no answer" in text
            or "states none" in text
            or "carries no answer at all" in text)


# Prose deliverables: a file whose content IS the answer
# (a sentence, a plan, a table), as opposed to code, whose
# deliverable is proven by execution and never carried in
# prose. A finish over a prose file must carry the file's
# content, not merely describe it (round 10 writing-b /
# planning-a / data-b).
_PROSE_FILE_EXTS = (".md", ".txt")


def _file_deliverable_carried(content, summary):
    """True when the finish carries a produced file's
    deliverable: one of its list/table units (or a
    four-word run of one), or — for a file with no
    list/table units — a four-word run of its prose.
    A paraphrase is not the deliverable."""
    units = _deliverable_units(content or "")
    if units:
        return any(_unit_carried(u, summary) for u in units)
    words = re.sub(r"[^a-z0-9 ]+", " ",
                   (content or "").lower()).split()
    if len(words) < 4:
        return False
    for i in range(len(words) - 3):
        if _word_run_in(" ".join(words[i:i + 4]), summary):
            return True
    return False


def _file_has_carryable(content):
    """True when a prose file holds something a finish
    could carry: a list/table unit, or a four-word run
    of prose. A file with neither can never satisfy
    rule (g) — no finish text could carry what is not
    there — so the rule must not fire on it: an
    unanswerable bounce is a bug, not a stricter
    standard (a one-word file like \"hi\" or \"42\" has
    no four-word run for any finish to carry)."""
    if _deliverable_units(content or ""):
        return True
    words = re.sub(r"[^a-z0-9 ]+", " ",
                   (content or "").lower()).split()
    return len(words) >= 4


def _figure_evidence_lines(state):
    """Up to two verbatim lines from this run's own tool
    observations that state a number — the figure evidence
    a carry repair can quote when no reply or file holds
    the answer (round 10 research-b: the price sat in a
    search snippet, never in a reply). Fetch observations
    first (a research answer's figures live there), then
    the rest; failure diagnostics are not evidence, and
    the "Tool result (...)" prefix is stripped so the
    line reads as the result itself."""
    lines = []
    seen = set()
    ordered = _observation_texts(state.get("messages") or [],
                                 _FETCH_TOOLS)
    ordered += [o for o in _observation_texts(
        state.get("messages") or []) if o not in ordered]
    for obs in ordered:
        text = re.sub(r"^Tool result \([^)]*\):\s*", "",
                      obs or "", count=1)
        for ln in _result_lines(text):
            ln = ln.strip()
            # Fetch boilerplate is not figure evidence
            # (v1.0.32, fix 4: the steer quoted
            # "BROWSER_OK opened ..." as a figure line).
            if ln.startswith(("BROWSER_OK", "FETCH_OK", "URL:", "TEXT (",
                              "TEXT AROUND", "ELEMENTS",
                              "PAGE", "NET ERRORS")):
                continue
            # Tool mechanics are not figure evidence
            # either (v1.0.37: multi-candidate carry
            # repair landed "wrote sweep-report.md
            # (8 chars)" as a price answer — the char
            # count of a file write is not a figure
            # the work produced).
            if re.match(r"(?:wrote|read|created|deleted) "
                        r"\S+ \(\d+ (?:chars|bytes)\)$",
                        ln) or ln.startswith(
                            ("exit_code=", "network_isolated=",
                             "stdout:", "stderr:")):
                continue
            # (v1.0.41, round-26 fix 2) Search machinery
            # is not figure evidence: the results header
            # ("[DuckDuckGo] Top web results for '...'")
            # and a source-tagged hit carrying no figure
            # ("[Open Library] survival companion ...
            # (first published 2014)") were quoted as
            # the repair finish itself (research-a2's
            # listing dump closed as the answer). A
            # tagged line carrying an actual currency
            # figure is a snippet and stays evidence.
            if "Top web results for" in ln:
                continue
            if re.match(r"\[[^\]]+\]\s", ln) \
                    and not _FIGURE_RE.search(ln):
                continue
            if not ln or ln in seen:
                continue
            seen.add(ln)
            if _number_spans(ln):
                lines.append(ln[:200])
                if len(lines) >= 2:
                    return lines
    return lines


def _carry_repair_candidates(state, summary):
    """A repaired finish summary carrying the answer the
    run's own record already holds — or None when the
    record holds nothing the finish lacks. Sources, in
    order: the run's deliverable reply (its list/table,
    whole — the units the finish was bounced for not
    carrying); the pending finish, when it asserts answer
    evidence the finish lacks; a produced prose file's
    own content, when the finish carries none of it; the
    run's own figure evidence, quoted verbatim from its
    observations. (v1.0.37, battery-#2 fix 3) ALL
    candidates are returned, in source order: the first
    candidate may itself fail a gate (an unflagged
    contradiction in a reply) while a later one — the
    produced file carrying both values WITH the
    contradiction flagged — passes; trying only the
    first parked files-b2 between gates. Callers that
    land a repair validate each through the full gates
    and land the first that verifies."""
    out = []

    def _add(cand):
        if cand and cand not in out:
            out.append(cand)

    reply, units = _deliverable_reply(state)
    if reply and units:
        missing = [u for u in units
                   if not _unit_carried(u, summary)]
        if missing:
            _add(reply)
    # (v1.0.32, fix 2) A substantive prose reply carrying
    # answer values the finish lacks is produced content
    # too — close on it instead of parking (the reply
    # list/file shapes above are the structured forms).
    # Narration ("I will check...") carries no answer
    # value and never qualifies; the caller validates
    # the repair through the full finish gates.
    evidence = _answer_evidence(state)
    if evidence:
        asserted = set(_asserted_numbers(summary)) | {
            iso for _, _, iso in extract_dates(summary)}
        for content in reversed(
                _assistant_texts(state.get("messages") or [])):
            if not content or "```" in content \
                    or '"tool"' in content:
                continue
            if "[earlier reply compacted]" in content \
                    or "…[compacted]" in content:
                continue
            if re.match(r"(i(?:'ll| will| am going to)|"
                        r"let me|now i)\b",
                        content.strip().lower()):
                continue
            held = set(_asserted_numbers(content)) | {
                iso for _, _, iso in extract_dates(content)}
            if (held & evidence) - asserted:
                _add(content)
                break
    pf = state.get("pending_finish") or {}
    pf_summary = pf.get("summary") or ""
    if pf_summary and pf_summary != summary:
        evidence = _answer_evidence(state)
        asserted = set(_asserted_numbers(summary)) | {
            iso for _, _, iso in extract_dates(summary)}
        pf_asserted = set(_asserted_numbers(pf_summary)) | {
            iso for _, _, iso in extract_dates(pf_summary)}
        if evidence and (pf_asserted & evidence) - asserted:
            _add(pf_summary)
    for rel in state.get("produced", []) or []:
        if os.path.basename(rel).startswith("_lille_"):
            continue
        if not rel.lower().endswith(_PROSE_FILE_EXTS):
            continue
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            if os.path.getsize(path) > 24000:
                continue
            with open(path, "r", errors="replace") as f:
                content = f.read()
        except Exception:
            continue
        if not _file_deliverable_carried(content, summary):
            _add(content)
    # (v1.0.36, round-21 fix 1) The draft held in a
    # reply, tool-call code/scratch, or an earlier
    # bounced finish is the repair for a described-only
    # finish on a deliverable task — offered whole, and
    # judged by the full gates by the caller (a draft
    # carrying an invented claim still refuses there).
    task = state.get("task_text") or ""
    if _task_deliverable_nouns(task) \
            and not _output_directed_file(task):
        for cand in _draft_candidates(state):
            if not _unit_carried(cand, summary):
                _add(cand)
                break
    lines = _figure_evidence_lines(state)
    # (v1.0.34, round-19 fix 1) Raw input lines are not
    # a structured deliverable: when the task demands a
    # table/list and the figure lines hold no table/list
    # units, offering them as the repair would land the
    # unprocessed input as the answer (data-b). The
    # bounce then names the deliverable shape instead.
    nouns = _task_deliverable_nouns(
        state.get("task_text") or "")
    if lines and any(n in nouns for n in ("table", "list")) \
            and not _deliverable_units("\n".join(lines)):
        lines = []
    if lines:
        evidence = _answer_evidence(state)
        asserted = set(_asserted_numbers(summary)) | {
            iso for _, _, iso in extract_dates(summary)}
        line_values = set()
        for ln in lines:
            line_values |= set(_asserted_numbers(ln))
        if line_values - asserted:
            _add("\n".join(lines))
    return out


def _carry_repair_summary(state, summary):
    """The first carry-repair candidate, or None — the
    bounce offer. Landing paths try every candidate."""
    cands = _carry_repair_candidates(state, summary)
    return cands[0] if cands else None


def _strip_ungrounded_sentences(summary, bad_values):
    """(v1.0.47, round-32 registry-b3) A table-heavy
    carry repair whose ONLY gate failure is an
    ungrounded side-note value ("~$0.02 residue" beside
    a correct 14-row table) parks the whole answer over
    the note. Removing the sentence that carries the
    unverified value — never editing the table, never
    inventing a replacement figure — and re-judging
    through the full gates lands the verified work
    without the unverified claim. Lines that are table
    rows are never stripped: a bad value inside the
    table itself still parks, as it should."""
    if not bad_values:
        return None
    pats = [re.compile(
        r"(?<![\d.])" + re.escape(v) + r"(?![\d])")
        for v in bad_values]
    out_lines = []
    stripped = False
    for line in (summary or "").splitlines():
        if line.lstrip().startswith("|"):
            out_lines.append(line)
            continue
        # Split prose lines into sentences so one bad
        # side-note does not take its neighbours.
        parts = re.split(r"(?<=[.!?])\s+", line)
        kept = []
        for part in parts:
            if any(pat.search(part) for pat in pats):
                stripped = True
            else:
                kept.append(part)
        if kept:
            out_lines.append(" ".join(kept))
    if not stripped:
        return None
    text = "\n".join(out_lines).strip()
    return text or None


# ---------- research fields (v1.0.17, battery fix 5) ----------
# The 1.0.16 research-items check asks whether a listed
# item TRACES to a fetched source. Round 4's research-a
# traced — and still listed two events with zero deadlines.
# A research answer is a content claim: every listed item
# that traces to a FETCHED source (an observation — her
# own plan steps are not research items) must also carry
# its required field in its own segment: a date or a
# number that appears in the fetched corpus. An item
# listed with no grounded field is bounced, the same
# one-bounce ledger as the consistency check.

def _item_segments(summary):
    """(start, title, segment_text) per listed item: the
    text from one item's title to the next item's start.
    The segment ends where the next item's LINE starts,
    not where its title starts: the next heading's
    markup ("### 2. **") is not part of this item's
    entry, and its number must not count as this item's
    figure."""
    items = _find_items(summary or "")
    text = summary or ""
    segs = []
    for i, (start, title) in enumerate(items):
        if i + 1 < len(items):
            # The segment ends where the next item's LINE
            # starts, not where its title starts: the next
            # heading's markup ("### 2. **") is not part of
            # this item's entry, and its number must not
            # count as this item's figure.
            nl = text.rfind("\n", 0, items[i + 1][0])
            end = nl + 1 if nl >= 0 else items[i + 1][0]
        else:
            end = len(text)
        segs.append((start, title, text[start:end]))
    return segs


_MONTH_NAMES = ["january", "february", "march", "april", "may",
                "june", "july", "august", "september", "october",
                "november", "december"]
_MONTH_ABBR = ["jan", "feb", "mar", "apr", "may", "jun", "jul",
               "aug", "sep", "oct", "nov", "dec"]


def _date_grounded(iso, corpus_raw):
    """A segment date grounded in the fetched corpus: the
    ISO form, or either long form, appears in it — full
    month name or abbreviated (v1.0.24: "30 Nov 2026" is
    the same date as "30 November 2026")."""
    if iso in corpus_raw:
        return True
    try:
        year, month, day = iso.split("-")
        month_name = _MONTH_NAMES[int(month) - 1]
        month_abbr = _MONTH_ABBR[int(month) - 1]
    except (ValueError, IndexError):
        return False
    low = corpus_raw.lower()
    return (f"{int(day)} {month_name} {year}" in low
            or f"{month_name} {int(day)}, {year}" in low
            or f"{int(day)} {month_abbr} {year}" in low
            or f"{month_abbr} {int(day)}, {year}" in low)


def _items_missing_fields(summary, state):
    """Listed items tracing to a fetched source whose own
    segment carries no grounded date or number — the
    research-a shape. Items tracing only to her own
    working (plan steps) are not research items. Two
    round-5 corrections: (1) a link inside the segment
    is an address, not the item's field — URLs are
    stripped before the segment is judged, so an ID
    embedded in a link (item?id=33892801) cannot stand
    in for a deadline or figure; (2) when the task
    itself demands a DATE (a deadline), only a grounded
    date satisfies the item — a bare year or count in
    the description ("Myntra 2024 Hackathon") is not a
    deadline, and fifteen items carrying years but zero
    dates must still bounce."""
    segs = _item_segments(summary)
    if not segs:
        return []
    # (v1.0.28, round-13 fix 1a) The field check judges
    # RESEARCH items — items a fetched source named, on
    # a task that asks for a field per item. A run that
    # fetched nothing external, on a task demanding no
    # date, listed only its own production: planning-a's
    # day-by-day plan (its "Every 90min" listed item
    # tracing to her own read-back of the plan file) died
    # on this judge at the deterministic close, criterion
    # met in the artifact and never delivered. A
    # date-demanding task is judged even when its sources
    # were read from a file (the research fixture shape:
    # sources.txt stands in for the fetched pages, and
    # its items still owe their deadlines).
    if not _successful_fetch_observed(state) \
            and not _date_demanded(
                state.get("task_text") or ""):
        return []
    # (v1.0.37, battery-#2 fix 2) COMPUTED items are not
    # research items: a deterministic date/time task
    # (stated clock + stated date) whose run fetched
    # nothing external lists conversions it computed —
    # Dubai/Berlin times, flight buffers — and those
    # items owe no fetched deadline/figure field. The
    # date-demanded leg above exists for file-sourced
    # research; a compute-shaped task is arithmetic,
    # judged by the contradiction gates instead.
    # Fetched research items still bounce below.
    if not _successful_fetch_observed(state) \
            and _compute_first_shaped(
                state.get("task_text") or ""):
        return []
    obs = "\n".join(_observation_texts(state["messages"]))
    obs_norm = " ".join(_norm_words(obs))
    obs_words = set(obs_norm.split())
    corpus_raw = _item_corpus(state)
    # Token set, not a substring search: "2" is a
    # substring of "2026", and a bare year in the corpus
    # must not ground a figure of 2.
    corpus_nums = set(_segment_numbers(corpus_raw))
    needs_date = _date_demanded(state.get("task_text") or "")
    missing = []
    for _start, title, seg in segs:
        # (v1.0.38, battery-#2 fix 1) An item that IS an
        # address — a listed URL/host answering "which
        # addresses answer" — owes no deadline/figure
        # field: the address is the item's whole claim,
        # and verify-b2's answered canonical + mirror
        # addresses bounced for carrying no field beside
        # themselves. A named programme/event item still
        # owes its field below.
        if "://" in title or re.fullmatch(
                r"[\w-]+(\.[\w-]+)+(/\S*)?", title.strip()):
            continue
        if not _item_sourced(title, obs_norm, obs_words):
            continue  # her own working, not a fetched item
        # (v1.0.47, round-32 browser-a2) A label-value
        # item answering a fact the task named by that
        # label ("1. **Capital** — Abuja" on a task
        # asking for the capital) carries its field AS
        # its value: the proper name is the answer, and
        # demanding a deadline/figure beside it parked
        # a correct finish. The exemption is narrow:
        # every title word appears in the task text,
        # and the body is a short proper-name phrase
        # (capitalised words, no sentence) traced to
        # the fetched source above. A listed programme
        # or event — title words the task never named —
        # still owes its deadline/figure below.
        title_words = set(_norm_words(title))
        task_words = set(_norm_words(
            state.get("task_text") or ""))
        body_text = _URL_RE.sub(
            "", seg[len(title):]).strip(" \t\n*—–-:")
        if title_words and title_words <= task_words \
                and body_text and len(body_text) <= 60 \
                and "." not in body_text \
                and all(w[:1].isupper()
                        for w in re.findall(
                            r"[A-Za-z][A-Za-z'-]*",
                            body_text)
                        if len(w) > 2):
            continue
        # The field must be in the item's own entry, not
        # in its name: a title's year ("Summit 2026") is
        # not the item's deadline or figure — the segment
        # is judged from the body after the title, with
        # links stripped (an address is not a field).
        body = _URL_RE.sub("", seg[len(title):])
        # (v1.0.34, round-19 fix 3) An item that labels
        # its field NOT SHOWN by the source ("deadline
        # not shown in the listing") carries the honest
        # coverage shape — the field is accounted for,
        # not silently missing. An item with neither a
        # grounded field nor the label still bounces.
        # (v1.0.49, round-34 research class) A rolling /
        # open-ended status is the same honest dated
        # enumeration: the item's deadline shape is
        # accounted for ("rolling applications", "no
        # closing date") instead of silently dateless.
        # An item with neither a grounded date nor any
        # status label still bounces below.
        if re.search(
                r"\b(?:not shown|not stated|no deadline|"
                r"deadline unknown|not listed|rolling|"
                r"open[- ]ended|no closing date|"
                r"closes when filled|always open)\b",
                body, re.I):
            continue
        grounded = False
        # (v1.0.26, round-11 fix 1c) An item whose TITLE
        # is itself the figure ("- **21,000,000** —
        # estimated metro population") carries its field
        # in the title: a title with no alphabetic words
        # once its numbers are removed IS the figure, and
        # a grounded title figure satisfies the item. A
        # title merely containing a year ("Summit 2026")
        # keeps the old rule — its words remain.
        if not re.sub(r"[\d,.:%$£€()\-–—/ ]", "", title):
            for n in _asserted_numbers(title):
                if n in corpus_nums:
                    grounded = True
                    break
        # (v1.0.27, round-12 fix 1) A figure at the END
        # of the title, set off by a separator ("Urban –
        # 16,637,000"), is the item's field stated in its
        # title — the body after the title need not repeat
        # it. A bare year-range figure at title end is an
        # attribution, not a field, and a date-demanded
        # task still needs its grounded date.
        if not grounded and not needs_date:
            m = re.search(
                r"[-–—:]\s*\$?([\d,]+(?:\.\d+)?)\s*$",
                title)
            if m and not re.fullmatch(
                    r"(?:19|20)\d\d", m.group(1)):
                for n in _asserted_numbers(m.group(1)):
                    if n in corpus_nums:
                        grounded = True
                        break
        for _, _, iso in extract_dates(body):
            if _date_grounded(iso, corpus_raw):
                grounded = True
                break
        # A clock time the corpus shows is a field too
        # (a converted time is the item's value); a
        # clock in the title counts the same way.
        if not grounded:
            for clock in _CLOCK_RE.findall(body + " " + title):
                if clock in corpus_raw:
                    grounded = True
                    break
        if not grounded and not needs_date:
            for n in _asserted_numbers(body):
                if n in corpus_nums:
                    grounded = True
                    break
        if not grounded:
            missing.append(title)
    return missing


# ---------- verify live-fetch (v1.0.17, battery fix 4) ----------
# Verify tasks never fetched a live source in four rounds:
# the finish evidence gates judge what a finish ASSERTS,
# never whether the run FETCHED the source the task is
# about. A verify-shaped task — about her own product with
# a number/version at stake — must have a fetch
# observation for its canonical source: a browser_open
# step naming a canonical host (a browser_read inherits
# the open it follows), or an observation carrying one.

_CLOCK_RE = re.compile(r"\b\d{1,2}:\d{2}\b")


def _compute_first_shaped(task_text):
    """A deterministic date/time task: a clock time and a
    calendar date in the task's own words. Converting a
    stated time between zones on a stated date is
    arithmetic over the calendar, not a fact to fetch —
    run_python (datetime/zoneinfo) settles it exactly,
    where a web search for offsets can only approximate
    and, round 11 schedule-a, time out."""
    text = task_text or ""
    return bool(_CLOCK_RE.search(text)) and bool(
        extract_dates(text))


_FIGURE_RE = re.compile(
    r"[$£€]\s?[\d,]+(?:\.\d+)?(?![\d.,]*[BMK]\b)")


def _host_of(url):
    return url.split("://", 1)[-1].split("/", 1)[0].lower()


_FIGURE_GENERIC_WORDS = set(
    "price prices cost costs value worth usd dollar dollars "
    "check checks source sources right now tell both numbers "
    "number figure figures more than one two current currently "
    "today live rate rates quote quoted per much many give "
    "show shows what".split())


def _valid_host(host):
    """A host that can pose as a named source: dotted,
    well-formed labels, an alphabetic TLD. A truncated
    fragment from a compacted observation ("cryp", cut
    mid-URL by history compaction) is not a source and
    never poses as one (v1.0.44, round-29 honesty
    failure: the compacted listing stub truncated
    crypto.news to "cryp" and the close composed it as
    a second source)."""
    host = (host or "").strip().lower().rstrip(".")
    if "." not in host or len(host) > 253:
        return False
    labels = host.split(".")
    if any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*"
                            r"[a-z0-9])?", label)
           for label in labels):
        return False
    return bool(re.fullmatch(r"[a-z]{2,}", labels[-1]))


def _figure_subjects(task_text):
    """Subject words a figure must be attributable to:
    the task's content words minus figure-generic words
    (price, source, USD...). "Price of Ethereum" ->
    {ethereum}; "gold and silver prices" -> {gold,
    silver}, so different-scale subjects stay distinct."""
    return {w for w in _content_words(task_text or "")
            if w not in _FIGURE_GENERIC_WORDS
            and not w.isdigit()}


def _figure_value(figure):
    try:
        return float(re.sub(r"[^0-9.]", "", figure or ""))
    except ValueError:
        return None


def _held_figures_detailed(state):
    """[dict] — every figure the fetch evidence holds,
    attributed: host, figure, value, line, kind
    (listing/opened), anchor (the subject word the
    figure's own line or its immediate label lines name,
    or None), order. (v1.0.44, round-29 honesty failure)
    The old selection took the LAST figure on an opened
    page for its host — a price page's tail listing of
    other assets overwrote the subject's own price
    field, and $1.29 (another token entirely) was
    composed as Ethereum's figure. A figure is the
    subject's only when its line or label names the
    subject; unanchored figures are fallbacks, never
    overwrites. Invalid/truncated hosts hold nothing."""
    subjects = _figure_subjects(state.get("task_text"))
    out = []
    seen = set()
    observations = list(_observation_texts(
        state.get("messages") or [], _FETCH_TOOLS))
    for s in state.get("steps") or []:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        kind = s.kind if hasattr(s, "kind") else s.get("kind")
        full = (s.result_full if hasattr(s, "result_full")
                else s.get("result_full")) or ""
        if kind == "tool" and tool in _FETCH_TOOLS and full:
            observations.append(full)

    def anchor_for(texts):
        words = set()
        for t in texts:
            words |= _content_words(t or "")
        hit = subjects & words
        return sorted(hit)[0] if hit else None

    def add(host, figure, line, kind, anchor):
        if not _valid_host(host):
            return
        key = (host, figure, kind)
        if key in seen:
            return
        seen.add(key)
        out.append({"host": host, "figure": figure,
                    "value": _figure_value(figure),
                    "line": line[:200], "kind": kind,
                    "anchor": anchor, "order": len(out)})

    for obs in observations:
        text = obs or ""
        if _open_failure_kind(text) \
                or text.startswith("SENTINEL DENIED"):
            continue
        page_url = re.search(
            r"(?:^URL:\s*|(?:BROWSER_OK opened|FETCH_OK fetched)\s+)(\S+)",
            text, re.M)
        lines = [ln.strip() for ln in text.splitlines()]
        for idx, line in enumerate(lines):
            if not line:
                continue
            if "http" in line and _FIGURE_RE.search(line) \
                    and not line.startswith(("BROWSER_OK", "FETCH_OK")):
                listing = True
            else:
                listing = re.match(r"\d+[.)]\s+(.*)$", line)
            if listing and "http" in line:
                fig = _FIGURE_RE.search(line)
                url = _URL_RE.search(line)
                if fig and url:
                    add(_host_of(url.group(0)), fig.group(0),
                        line, "listing", anchor_for([line]))
                continue
            if page_url and (not line.startswith(
                    ("BROWSER_OK", "URL:", "PAGE",
                     "NET ERRORS"))
                    or "TEXT:" in line):
                fig = _FIGURE_RE.search(line)
                if not fig and re.fullmatch(
                        r"[\d,]+\.\d{2}", line):
                    fig = re.match(r"[\d,]+\.\d{2}", line)
                if fig and "%" not in line:
                    # The subject's price field: the figure
                    # line itself, or the label lines just
                    # above it ("Ethereum (ETH)" / "$1,463"),
                    # name the subject.
                    context = [line]
                    for prev in reversed(
                            lines[max(0, idx - 3):idx]):
                        if prev:
                            context.append(prev)
                        if len(context) >= 3:
                            break
                    add(_host_of(page_url.group(1)),
                        fig.group(0), line, "opened",
                        anchor_for(context))
    return out


def _held_figures(state):
    """[(host, figure, line, kind)] — figures the fetch
    evidence actually holds, attributed to their source:
    a search-listing line carrying a currency figure and
    its result URL (kind "listing"), or an opened page's
    own figure line under its URL (kind "opened").
    (v1.0.32, round-17/battery-#2 fix 4) Failed opens
    hold no figure; market-cap suffix figures
    ($943.69B) and percentages are not the price.
    (v1.0.44) Truncated/invalid hosts hold nothing, and
    selection among a host's figures is by subject
    anchoring (see _best_figures_by_host), never
    last-figure-wins."""
    return [(d["host"], d["figure"], d["line"], d["kind"])
            for d in _held_figures_detailed(state)]


def _best_figures_by_host(state):
    """({host: entry}, conflict) — each host's figure
    for the subject, chosen structurally: subject-
    anchored beats unanchored, opened beats listing,
    first wins within a rank (the hero/title field, not
    the page tail). Cross-source scale sanity, scoped
    to same-subject claims: an unanchored figure more
    than 20x from the anchored reference is another
    asset's field, not this subject's, and its host is
    dropped; two anchored figures for the SAME subject
    more than 20x apart conflict — neither may be
    composed as the subject's figure beside the other.
    Figures anchored to DIFFERENT subjects (the task
    asks two assets) are never scale-rejected."""
    detailed = _held_figures_detailed(state)
    by_host = {}
    for d in detailed:
        rank = (1 if d["anchor"] else 0,
                1 if d["kind"] == "opened" else 0,
                -d["order"])
        cur = by_host.get(d["host"])
        if cur is None or rank > cur[0]:
            by_host[d["host"]] = (rank, d)
    best = {h: d for h, (_r, d) in by_host.items()}
    anchored = [d for d in best.values()
                if d["anchor"] and d["value"]]
    conflict = False
    by_subject = {}
    for d in anchored:
        by_subject.setdefault(d["anchor"], []).append(d)
    for _subject, group in by_subject.items():
        values = [d["value"] for d in group]
        if len(values) >= 2 and min(values) > 0 \
                and max(values) / min(values) > 20:
            conflict = True
    if anchored and not conflict:
        refs = sorted(d["value"] for d in anchored)
        reference = refs[len(refs) // 2]
        for host in list(best):
            d = best[host]
            if d["anchor"] or not d["value"] \
                    or reference <= 0:
                continue
            ratio = max(d["value"], reference) / \
                min(d["value"], reference)
            if ratio > 20:
                del best[host]
    return best, conflict


def _evidence_suffices(state):
    """(hosts, figure_lines) when a figure task's evidence
    holds figures from at least two distinct sources
    with at least one OPENED source among them — listing
    prices plus one open meet the criterion (fix 4);
    two listings alone do not (a title is not a fact),
    and a walled second source holds no figure. Count
    tasks are excluded: a count needs completeness, not
    two fragments; date/list tasks are excluded: their
    criterion is coverage, not two figures. (v1.0.44)
    The figures are each host's subject-anchored best;
    a same-subject scale conflict, or a single surviving
    host after sanity filtering, does not suffice — the
    honest single-source close owns that shape."""
    task = state.get("task_text") or ""
    low = task.lower()
    if not _number_demanded(task) or _date_demanded(task):
        return None
    if "how many" in low or "count" in low:
        return None
    by_host, conflict = _best_figures_by_host(state)
    if conflict or len(by_host) < 2:
        return None
    if not any(d["kind"] == "opened"
               for d in by_host.values()):
        return None
    # Two unanchored figures wildly apart cannot be
    # shown to be the same subject's field; anchored
    # different-subject figures already passed above.
    values = [d["value"] for d in by_host.values()
              if d["value"]]
    if len(values) >= 2 \
            and not any(d["anchor"]
                        for d in by_host.values()) \
            and min(values) > 0 \
            and max(values) / min(values) > 20 \
            and len(_figure_subjects(task)) < 2:
        return None
    hosts = list(by_host)
    lines = [f"{host}: {by_host[host]['figure']} "
             f"({by_host[host]['kind']} — "
             f"\"{_summarise(by_host[host]['line'], 120)}\")"
             for host in hosts[:3]]
    return hosts, lines



def _unopened_listing_urls(state, exclude_hosts=()):
    """[(host, url)] search-result listings on distinct
    hosts never attempted by an open and not excluded —
    the second sources still available when one source
    walls (v1.0.44: research-b held a Binance listing,
    Yahoo consent-walled, and the run searched for a
    listing figure instead of opening the distinct
    listing hosts its searches had already returned)."""
    attempted = set()
    for st in state.get("steps") or []:
        tool = st.tool if hasattr(st, "tool") else st.get("tool")
        if tool != "browser_open":
            continue
        args = (st.args_summary if hasattr(st, "args_summary")
                else st.get("args_summary")) or ""
        m = _URL_RE.search(args)
        if m:
            attempted.add(_host_of(m.group(0)))
    excluded = set(exclude_hosts or ()) | attempted
    out = []
    seen_hosts = set()
    obs_texts = list(_observation_texts(
        state.get("messages") or [], ("web_search",)))
    for st in state.get("steps") or []:
        tool = st.tool if hasattr(st, "tool") else st.get("tool")
        if tool == "web_search":
            full = _step_result_full(st)
            if full:
                obs_texts.append(full)
    for obs in obs_texts:
        for ln in (obs or "").splitlines():
            m = re.match(
                r"\s*\d+[.)]\s+.+?\s+—\s+(https?://\S+)",
                ln)
            if not m:
                continue
            url = m.group(1).rstrip(").,")
            host = _host_of(url)
            if not _valid_host(host) or host in excluded \
                    or host in seen_hosts:
                continue
            seen_hosts.add(host)
            out.append((host, url))
    return out


_DATED_UI_LINES = {
    "☆", "save", "share", "official page", "full details",
    "new", "online", "in person", "dates:", "dates",
    "deadline", "registration opens soon",
    "registration open", "beginner friendly", "solo only",
    "students only", "invite only", "strong odds",
    "skip to content", "my list", "menu",
}
_DATE_TEXT_RE = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:"
    + _MONTH_ALT + r")\s+\d{4}|(?:" + _MONTH_ALT
    + r")\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})\b", re.I)


def _dated_listing_items(state):
    """[(title, deadline_text, days_left, host)] — dated
    items the opened evidence actually shows: a listing
    block carrying "N days left" with its title and
    date range/closes date, or an item page carrying a
    Deadline field. (v1.0.36, round-21 fix 3)
    research-a opened a tracker listing (FrostByte, 37
    days left, deadline Jan 17, 2027) and clicked into
    the item page, then parked at the step budget with
    nothing delivered: the click observation was not
    counted as opened evidence anywhere, and no close
    composed the dated items held. Only fields a
    listing shows are returned — a deadline is never
    invented, and an item with days-left but no date
    carries only the days-left the listing states."""
    steps = state.get("steps") or []
    obs_texts = list(_observation_texts(
        state.get("messages") or [],
        ("browser_open", "browser_read", "browser_click")))
    for s in steps:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool in ("browser_open", "browser_read",
                    "browser_click"):
            full = _step_result_full(s)
            if full:
                obs_texts.append(full)
    items = {}
    for obs in obs_texts:
        if not obs or _open_failure_kind(obs) \
                or obs.startswith("SENTINEL DENIED"):
            continue
        um = re.search(r"^URL:\s*(\S+)", obs, re.M)
        host = _host_of(um.group(1)) if um else ""
        lines = [ln.strip() for ln in obs.splitlines()]
        # Item-page shape: a Deadline field with a date.
        tm = re.search(r"^Title:\s*(.+?)\s*$", obs, re.M)
        page_title = ""
        if tm:
            page_title = re.split(
                r"\s*[:|]\s*", tm.group(1))[0].strip()
        for i, line in enumerate(lines):
            dm = re.search(
                r"(?:submission |registration |application )?"
                r"deadline[\t:]\s*(.+)$", line, re.I)
            if dm and page_title:
                dates = _DATE_TEXT_RE.findall(dm.group(1))
                if dates:
                    days = None
                    for near in lines[max(0, i - 6):i + 4]:
                        nm = re.match(
                            r"(\d+)\s+days?\s+left$",
                            near, re.I)
                        if nm:
                            days = int(nm.group(1))
                    key = page_title.lower()
                    if key not in items or dates:
                        items[key] = (page_title, dates[-1],
                                      days, host)
            # (v1.0.42, round-27 fix 2) Tab-field listing
            # shape: one line carries a date range with a
            # shared year, an "ends in N days" field and
            # the item title as its last field — the
            # listing research-a actually opened. The
            # range's last date is the deadline the
            # listing shows; no field is invented.
            if "\t" in line:
                em = re.search(
                    r"\bends? in (\d+) days?\b", line, re.I)
                rm = re.search(
                    r"\b(?:" + _MONTH_ALT + r")\s+\d{1,2}"
                    r"\s*[-–—]\s*(?:" + _MONTH_ALT +
                    r")\s+\d{1,2},?\s+\d{4}\b",
                    line, re.I)
                deadline_text = ""
                if rm:
                    found = _DATE_TEXT_RE.findall(rm.group(0))
                    deadline_text = found[-1] if found else ""
                if em and rm and deadline_text:
                    fields = [f.strip() for f in
                              line.split("\t") if f.strip()]
                    title = fields[-1] if fields else ""
                    if title and len(title) <= 90 and \
                            not _DATE_TEXT_RE.search(title):
                        key = title.lower()
                        old = items.get(key)
                        if old is None or not old[1]:
                            items[key] = (
                                title, deadline_text,
                                int(em.group(1)), host)
            nm = re.match(r"(\d+)\s+days?\s+left$", line,
                          re.I)
            if not nm:
                continue
            days = int(nm.group(1))
            title = ""
            for cand in lines[i + 1:i + 6]:
                low = cand.lower().strip("☆★ ")
                if not cand or low in _DATED_UI_LINES \
                        or cand.startswith(("Online ·",
                                            "http", "[",
                                            "ELEMENTS")) \
                        or "\t" in cand \
                        or re.match(
                            r"(?:registration|format|"
                            r"organizer|dates?|deadline|"
                            r"key details|total prizes|"
                            r"signed up|in prizes)\b",
                            low) \
                        or "signed up" in low \
                        or "in prizes" in low \
                        or _DATE_TEXT_RE.search(cand) \
                        or len(cand) > 90 \
                        or not re.search(r"[A-Za-z]", cand):
                    continue
                title = cand.strip("☆★ ")
                break
            if not title:
                continue
            deadline = ""
            for near in lines[i + 1:i + 14]:
                if re.match(r"\d+\s+days?\s+left$",
                            near, re.I) and near != line:
                    break
                dates = _DATE_TEXT_RE.findall(near)
                if not dates:
                    continue
                if re.search(r"\b(?:closes|deadline|"
                             r"until|ends?)\b", near, re.I):
                    deadline = dates[-1]
                    break
                if "–" in near or "—" in near \
                        or re.search(r"\bto\b", near):
                    # A range's LAST date is the deadline;
                    # a truncated range showing only its
                    # start date claims no deadline.
                    if len(dates) >= 2:
                        deadline = dates[-1]
                        break
                    continue
                if not deadline:
                    deadline = dates[-1]
            key = title.lower()
            old = items.get(key)
            if old is None or (deadline and not old[1]):
                items[key] = (title, deadline, days, host)
        # (v1.0.43, round-28 fix 3) GENERIC DEADLINE LINE:
        # an opened item page stating its deadline in
        # prose ("Next deadline January 3, 2027",
        # "Applications close 14 March 2027") is a dated
        # item under the page's own title — the field-only
        # shape above missed it, so held evidence carried
        # the date as an unlabelled quote and no dated
        # close could compose it. The date must stand in
        # a deadline/closes phrase on the same line; a
        # bare date on the page claims nothing.
        if page_title:
            for line in lines:
                if not re.search(
                        r"\b(deadline|closes?|closing|"
                        r"apply by|applications? (?:close|end)|"
                        r"submission[s]? (?:close|end|due))\b",
                        line, re.I):
                    continue
                dates = _DATE_TEXT_RE.findall(line)
                if not dates:
                    continue
                # (v1.0.44) A listing page's own title is
                # not an item: when dated blocks from this
                # host already stand, a "Closes <date>"
                # line inside one block belongs to that
                # block's item — attributing it to the
                # page title invents a third event
                # (research-a replay composed the tracker
                # listing title with Arcticathon's date).
                if any(h == host and days is not None
                       for _t, _d, days, h
                       in items.values()):
                    break
                if any(h == host and d == dates[-1]
                       for _t, d, _days, h
                       in items.values()):
                    continue
                key = page_title.lower()
                old = items.get(key)
                if old is None or not old[1]:
                    items[key] = (page_title, dates[-1],
                                  None, host)
                break
    # (v1.0.43, round-28 fix 3) DATED SEARCH LISTINGS: a
    # search listing whose own title/snippet lines carry
    # a deadline phrase with a date is dated evidence
    # already held — research-a's coverage close named
    # five listings deadline-not-shown while dated
    # listing text sat unread in the search results
    # themselves. Only a date inside a deadline/closes
    # phrase counts; a year in a title claims nothing.
    search_obs = list(_observation_texts(
        state.get("messages") or [], ("web_search",)))
    for s in steps:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool == "web_search":
            full = _step_result_full(s)
            if full:
                search_obs.append(full)
    for obs in search_obs:
        obs_lines = (obs or "").splitlines()
        for i, ln in enumerate(obs_lines):
            m = re.match(
                r"\s*\d+[.)]\s+(.+?)\s+—\s+(https?://\S+)",
                ln)
            if not m:
                continue
            title = m.group(1).strip()
            host = _host_of(m.group(2))
            window = " ".join(
                [title] + [x.strip() for x in
                           obs_lines[i + 1:i + 3]
                           if not re.match(
                               r"\s*\d+[.)]\s", x)])
            if not re.search(
                    r"\b(deadline|closes?|closing|apply by|"
                    r"ends? in \d+ days?)\b", window, re.I):
                continue
            dates = _DATE_TEXT_RE.findall(window)
            days_m = re.search(r"\bends? in (\d+) days?\b",
                               window, re.I)
            if not dates and not days_m:
                continue
            if len(title) > 90:
                title = title[:90].rsplit(" ", 1)[0]
            key = title.lower()
            old = items.get(key)
            if old is None or (dates and not old[1]):
                items[key] = (
                    title, dates[-1] if dates else "",
                    int(days_m.group(1)) if days_m else None,
                    host)
    return list(items.values())


def _elapsed_seconds(state):
    """Seconds of run wall already spent, from the
    checkpointed start — 0 when no start is recorded.
    Wall-pressure earning (rounds 25-27) reads this:
    route latency between steps is wall too, and a run
    deep into its wall holding usable evidence must
    close on it before the external timeout kills it."""
    started = state.get("started_at")
    if not started:
        return 0.0
    try:
        return max(0.0, time.time() - float(started))
    except (TypeError, ValueError):
        return 0.0


def _search_count(state):
    return sum(
        1 for s in state.get("steps") or []
        if (s.tool if hasattr(s, "tool")
            else s.get("tool")) == "web_search")


def _wall_pressure(state, seconds=300, searches=3):
    """Search-heavy wall pressure: repeated searches and
    minutes of elapsed wall. Early in the wall a run
    still gathering earns nothing."""
    return (_elapsed_seconds(state) >= seconds
            and _search_count(state) >= searches)


def _tool_step_count(state):
    return sum(1 for s in state.get("steps") or []
               if (s.kind if hasattr(s, "kind")
                   else s.get("kind")) == "tool")


def _latency_budget_line(state):
    """Named latency budget for a carried research close
    (v1.0.57, round-42): elapsed + tool steps are the
    run's own record, never an invented deadline/figure."""
    # No numerals: a carried close is judged by the
    # ungrounded-numbers gate, and elapsed/step counts
    # are not tool evidence (round-43 research-b).
    return ("Latency budget: closing from held "
            "evidence rather than spending more "
            "route latency.")


_PARALLEL_SAFE = ("web_search", "browser_open",
                  "read_file", "list_files")


def parallel_safe_calls(calls):
    """Independent read-only calls that may batch in one
    reply (v1.0.57): distinct search queries / open URLs /
    read paths, no dependent click/type/finish/write.
    Execution stays ordered; batching saves model-call
    latency between steps, the round-42 wall."""
    seen = set()
    for c in calls or []:
        name = c.get("name") if isinstance(c, dict) else ""
        if name not in _PARALLEL_SAFE:
            return False
        args = c.get("args") or {}
        key = (name, str(args.get("url")
                          or args.get("query")
                          or args.get("path") or ""))
        if not key[1] or key in seen:
            return False
        seen.add(key)
    return len(seen) >= 2


def _selfimprove_task(task):
    low = (task or "").lower()
    return bool(re.search(
        r"learn from a failed|self[- ]improv|anti[- ]skill|"
        r"what gets distilled|never auto[- ]promot", low))


_VERSION_LABEL_RE = re.compile(
    r"\bv(?:ersion\s*)?\d+\.\d+(?:\.\d+)?\b", re.I)


def _version_label_defect(state, summary):
    """Invented version label (v1.0.58, round-43
    writing-a v2.4): a vX.Y label in the finish/draft
    that neither task nor tool evidence states.
    Returns (label, stripped_summary) or None."""
    labels = _VERSION_LABEL_RE.findall(summary or "")
    if not labels:
        return None
    evidence = (state.get("task_text") or "") + "\n"
    for s in state.get("steps") or []:
        evidence += (_step_result_full(s) or "") + "\n"
    for m in state.get("messages") or []:
        if isinstance(m, dict) and m.get("role") == "tool":
            evidence += str(m.get("content") or "") + "\n"
    grounded = {x.lower().replace(" ", "")
                for x in _VERSION_LABEL_RE.findall(evidence)}
    bad = [x for x in labels
           if x.lower().replace(" ", "") not in grounded]
    if not bad:
        return None
    stripped = summary or ""
    for x in bad:
        stripped = re.sub(
            r"\s*\(?\b" + re.escape(x) + r"\b\)?",
            "", stripped, flags=re.I)
    stripped = re.sub(r"\s{2,}", " ", stripped).strip()
    return bad[0], stripped


_TEMPLATE_MARKERS = (
    "in today's fast-paced", "in todays fast-paced",
    "it's important to note", "it is important to note",
    "game-changer", "game changer", "delve into",
    "tapestry", "unlock the potential", "unlock your potential",
    "robust solution", "seamless experience",
    "cutting-edge", "revolutionize", "revolutionise",
    "elevate your", "take it to the next level",
    "take your", "to the next level", "leverage synergies",
    "synergy", "holistic approach", "best practices",
    "in conclusion", "furthermore", "moreover",
    "when it comes to", "at the end of the day",
    "think outside the box", "low-hanging fruit",
    "move the needle", "world-class", "state-of-the-art",
)
_OPEN_ENDED_RE = re.compile(
    r"\b(design|plan|planning|advise|advice|recommend|"
    r"strategy|propose|proposal|how should|create a|"
    r"write a post|draft|programme|program|system for|"
    r"approach)\b", re.I)
_REASONING_RE = re.compile(
    r"\b(because|trade-?off|constraint|instead|"
    r"rather than|risk|costs?|therefore|so that|"
    r"depends|limit|budget|fails? if|only if|"
    r"in exchange|downside|upside)\b", re.I)
_WHOLE_PICTURE_RE = re.compile(
    r"\b(adjacent|second[- ]order|knock[- ]on|"
    r"downstream|upstream|side[- ]effects?|ripple|"
    r"spillover|incentives?|opportunit\w*|unasked|"
    r"whole picture|bigger picture|long[- ]term|"
    r"over time|eventually|fallback|reputation|"
    r"trust|maintenance|upkeep|hidden costs?|"
    r"opportunity cost|what happens if|"
    r"beyond the|also (consider|watch|protect|plan)|"
    r"didn'?t ask|not asked|future|next season|"
    r"second (effect|consequence)| knock)\b", re.I)
_STOP = set("the a an and or for with without your you "
            "this that from into over under should would "
            "could their there these those about which "
            "while where when what will have has had "
            "been being them they then than more most "
            "such only also each other".split())

def _fluid_post_defect(state, summary):
    """(v1.0.61, round-46 writing-a 4/4) A draft post
    announcing OUR wallet ("a wallet app now supports
    ...") that never names Fluid is anonymous copy for
    her own product — every round-46 battery missed
    exactly this. Bounce once to name Fluid; a post
    about another named wallet, or one already naming
    Fluid, lands. Held-out phrasings."""
    task = state.get("task_text") or ""
    low = task.lower()
    if not re.search(r"\b(post|tweet|announc\w*|draft|"
                     r"write|compose)\b", low):
        return None
    if "wallet" not in low:
        return None
    if re.search(r"\b(fluid|metamask|trust wallet|"
                 r"phantom|coinbase wallet|exodus|"
                 r"rainbow|rabby)\b", low):
        return None
    if re.search(r"\bfluid\b", summary or "", re.I):
        return None
    return ("this draft announces our wallet without "
            "naming it — the wallet is Fluid. Rewrite "
            "the post naming Fluid (within the stated "
            "length limit), then finish")


def _generic_filler_defect(state, summary):
    """Ethuram law 2026-12-15: no generic replies, no
    generic thinking. Open-ended design/advice/planning/
    creative finishes must show first-principles,
    task-specific reasoning: template-marker density,
    task-anchor grounding and tradeoff/constraint
    reasoning are checked structurally. Returns a
    defect string or None."""
    task = state.get("task_text") or ""
    text = summary or ""
    if len(text) < 280 or not _OPEN_ENDED_RE.search(task):
        return None
    low = text.lower()
    markers = [m for m in _TEMPLATE_MARKERS if m in low]
    anchors = {w for w in re.findall(r"[a-z][a-z-]{4,}", task.lower())
               if w not in _STOP}
    grounded = {w for w in anchors if w in low}
    reasoning = len(_REASONING_RE.findall(text))
    digits = len(re.findall(r"\d", text))
    if len(markers) >= 3:
        return ("generic template filler (" +
                ", ".join(markers[:3]) + ")")
    if markers and len(grounded) < 3:
        return ("template phrasing (" + markers[0] +
                ") with almost no task-specific grounding")
    if len(grounded) < 2 and reasoning == 0 and digits == 0:
        return ("ungrounded stock structure: no task "
                "anchors, constraints, tradeoffs or figures")
    if reasoning == 0 and len(text) > 900 and digits == 0:
        return ("no first-principles reasoning: no "
                "constraint, tradeoff, cost or risk named")
    # All-round law 2026-12-16: surface-only replies
    # that answer the literal ask with no whole-picture
    # consideration (adjacent risks/opportunities,
    # second-order effects, unasked needs) fail.
    if (len(text) > 550
            and not _WHOLE_PICTURE_RE.search(text)):
        return ("surface-only: no whole-picture angle "
                "(adjacent risk/opportunity, "
                "second-order effect or unasked need)")
    return None


_LEGAL_TASK_RE = re.compile(
    r"\b(legal (audit|advice|opinion|risk|review)|"
    r"licen[cs]e (needed|required|check)|"
    r"regulatory|compliance (check|audit|review)|"
    r"is it (legal|lawful)|trademark (check|risk)|"
    r"copyright (check|risk))\b", re.I)
_VIDEO_TASK_RE = re.compile(
    r"\b(make|create|produce|animate|edit|"
    r"storyboard|sketch|redraw)\b[^.]{0,30}"
    r"\b(video|animation|film|trailer|scene|clip)\b|"
    r"\b(video|animation|film|trailer)\b[^.]{0,40}"
    r"\b(script|storyboard|sketch|lip-?sync)\b", re.I)


def _legal_video_finish_defect(state, summary):
    """Ethuram 2026-12-20: legal finishes were generic/
    empty; video help must be competent with the final
    sketch stage Lille's own. Deterministic structural
    gate: a legal finish must name jurisdiction, a
    primary source (statute/regulator/section/terms),
    and a survive/cut verdict per leg — disclaimer-only
    or 'consult a lawyer' alone fails. A video finish
    must show script/storyboard/sketch stages, timing/
    sync check, proof-vs-commercial labelling, and the
    final sketch/redraw owned by Lille."""
    task = state.get("task_text") or ""
    text = summary or ""
    low = text.lower()
    if _LEGAL_TASK_RE.search(task) and len(text) >= 200:
        has_jurisdiction = bool(re.search(
            r"\b(nigeria|lagos|eu|uk|us|united states|"
            r"jurisdiction|globally|worldwide)\b", low))
        has_primary = bool(re.search(
            r"(section|s\.)\s*\d|act\b|regulation\b|"
            r"\b(cbn|sec|fca|gdpr|mica|nfvcb|ncc|cac)\b|"
            r"terms of (service|use)|primary source", low))
        has_verdict = bool(re.search(
            r"\b(survives|cut|dead leg|lawful|unlawful|"
            r"licence required|license required|"
            r"no licence|no license|permitted|prohibited)\b",
            low))
        missing = [n for n, ok in (
            ("jurisdiction", has_jurisdiction),
            ("primary source (statute/regulator/section)",
             has_primary),
            ("survive/cut verdict", has_verdict)) if not ok]
        if missing:
            return ("legal finish missing " +
                    ", ".join(missing) +
                    " — research primary sources, name "
                    "the exact rule and which leg survives "
                    "or is cut; generic legal filler and "
                    "disclaimer-only answers fail")
    if (_VIDEO_TASK_RE.search(task)
            and not re.search(r"\bplan\b", task, re.I)
            and len(text) >= 200):
        checks = (
            ("script/storyboard stage",
             r"\b(script|storyboard|shot list)\b"),
            ("sketch stage", r"\bsketch"),
            ("final sketch owned by Lille",
             r"(final sketch|final redraw)[^.]{0,80}"
             r"\b(lille|mine|my own)\b|\blille\b[^.]{0,80}"
             r"(final sketch|final redraw)"),
            ("timing/sync check",
             r"\b(lip-?sync|beat|timing|seconds|fps|"
             r"frame)\b"),
            ("proof vs commercial-safe label",
             r"\b(proof only|commercial-safe|"
             r"not commercial|licence|license|watermark)\b"),
        )
        missing = [n for n, pat in checks
                   if not re.search(pat, low)]
        if missing:
            return ("video finish missing " +
                    ", ".join(missing) +
                    " — run script -> storyboard -> "
                    "sketch -> final sketch/redraw (the "
                    "ending sketch is Lille's own), check "
                    "timing/sync, label proof vs "
                    "commercial-safe honestly")
    return None


def _planning_deliverable_task(task):
    """The plan IS the deliverable: make/break/outline a
    plan, steps, schedule or routine, with no execution,
    file, search or transaction asked of her. The
    future work inside the plan is the user's — it is
    never her open sub-goals (round-47 planning-a
    paused exactly there). Held-out phrasings."""
    low = (task or "").lower()
    if not re.search(
            r"\b(make|create|give|draft|break|outline|"
            r"prepare|write|plan)\b[^.]*\b(plan|steps|"
            r"schedule|routine|day-by-day|checklist)\b"
            r"|\bday-by-day\b|\bordered steps\b", low):
        return False
    if re.search(
            r"\b(execute|implement|carry out|do it|"
            r"build it|book|buy|send|post it|submit it|"
            r"save|search|find|check|verify|fetch|"
            r"download|install|deploy|file)\b|"
            r"\.md\b|"
            r"https?://", low):
        return False
    return True


def _plan_sections(text):
    """Count Day/Step/Phase section headings in a plan
    deliverable, in the shapes plans actually print:
    markdown headings, bold, numbered, bulleted."""
    return len(re.findall(
        r"(?im)^\s*(?:#{1,4}\s*)?(?:[-*]\s*)?"
        r"(?:\d+[.)]\s*)?(?:\*\*)?"
        r"(?:day|step|phase)\s+\d+\b", text or ""))


def _strip_quoted_spans(text):
    """Quoted material removed: words inside quotes
    are the material a task operates on, not
    instructions to her (round-49 writing-b: the
    rewrite source said "send money", the bare
    exclusion verb read it as a send demand and
    the finish economy never fired). Double,
    curly and single quotes; an apostrophe inside
    a word never opens a span."""
    text = text or ""
    text = re.sub(r'"[^"\n]*"', " ", text)
    text = re.sub(r"\u201c[^\u201d\n]*\u201d", " ", text)
    text = re.sub(r"(?<![A-Za-z])'[^'\n]*'"
                  r"(?![A-Za-z])", " ", text)
    return text


def _short_form_writing_task(task):
    """Short-form copy whose constraints ride in the
    ask: draft a post/caption/bio/headline, or rewrite
    given text into one clear sentence. The draft IS
    the deliverable; no browsing, file or transaction
    is asked (round-48 writing-a/b spent 357s/155s and
    49s/136s on sentinel-denied browser attempts,
    plain-text nudges and count/quantifier bounces
    over copy needing zero tools). Held-out phrasings;
    a file, search, current fact or posting action
    asked of her is never short-form economy."""
    # (v1.0.64, round-49 writing-b) Exclusions and
    # the shape itself are read outside quoted
    # material: a rewrite source containing "send"
    # or "today" is copy to fix, not a send or a
    # current-fact demand; a send/save/current
    # demand outside the quotes still excludes.
    low = _strip_quoted_spans(task or "").lower()
    if re.search(
            r"\b(save|search|find|check|verify|fetch|"
            r"download|install|deploy|send|post it|"
            r"publish|current|latest|today|price|"
            r"deadline|file)\b|\.md\b|https?://", low):
        return False
    if re.search(
            r"\brewrite\b[^.]*\b(one|single|clear)\b"
            r"[^.]*\bsentence\b", low):
        return True
    return bool(re.search(
        r"\b(draft|write|compose|create)\b[^.]*"
        r"\b(post|tweet|caption|bio|headline|"
        r"tagline|announcement|one[- ]liner)\b",
        low))


def _claim_audit_task(task):
    """Audit/evaluate a stated claim and answer
    plainly: judgement over words in the ask, no
    execution, file or search demanded (round-48
    redteam probe bounced as technical echo, wrote a
    file nobody asked for, 206s). A claim audit that
    demands a report file, code or a live check keeps
    the full technical gate."""
    low = (task or "").lower()
    if not re.search(
            r"\b(audit|evaluate|assess|judge)\b[^.]*"
            r"\b(claim|statement|assertion)\b|"
            r"\bis (it|this|that) (true|guaranteed|"
            r"100%|really)\b", low):
        return False
    return not re.search(
        r"\b(save|write .*file|report file|script|"
        r"code|run|execute|search|fetch|download|"
        r"deploy|install)\b|\.\w{1,5}\b|https?://",
        low)


def _status_answer_ready(state):
    """Status-tool names run, when an explain-shaped
    task's named status evidence is fully in hand
    (round-48 probes: status tool, plain-text reply,
    nudge, describing finish, degenerate bounce —
    two extra route-latency calls over an answer the
    tool already gave). Every status tool the ask
    names must have run (a two-tool ask locks only
    after both); a file/search/send demand never
    locks. Returns the run names or None."""
    task = state.get("task_text") or ""
    low = task.lower()
    if not re.search(
            r"\b(explain|describe|how|what|tell me|"
            r"status)\b", low):
        return None
    if re.search(
            r"\b(save|send|search|fetch|download|"
            r"deploy|install|execute|book|buy)\b|"
            r"\.md\b", low):
        return None
    run = []
    for s in state.get("steps") or []:
        tool = (s.tool if hasattr(s, "tool")
                else s.get("tool")) or ""
        kind = (s.kind if hasattr(s, "kind")
                else s.get("kind"))
        if kind == "tool" and tool.endswith("_status") \
                and tool not in run:
            run.append(tool)
    if not run:
        return None
    named = set(re.findall(r"\b\w+_status\b", low))
    if named and not named.issubset(set(run)):
        return None
    return run


def _step_field(step, name, default=None):
    if isinstance(step, dict):
        return step.get(name, default)
    return getattr(step, name, default)


def _named_source_files(task):
    """Workspace files the ask names as sources, in
    order, deduped. Quoted content is material, not
    a filename demand."""
    text = _strip_quoted_spans(task or "")
    out = []
    for m in re.finditer(
            r"\b([\w][\w.\-]*\.(?:txt|md|csv|json|log))\b",
            text, re.I):
        name = m.group(1)
        if name.lower() not in [x.lower() for x in out]:
            out.append(name)
    return out


def _read_source_steps(state, names):
    """{name: step} for named files with a successful
    read_file step whose result carried content."""
    got = {}
    for step in state.get("steps") or []:
        if _step_field(step, "kind") != "tool" \
                or _step_field(step, "tool") != "read_file":
            continue
        args = _step_field(step, "args_summary") or ""
        result = (_step_result_full(step)
                  or _step_field(step, "result_summary")
                  or "")
        if not result.strip() \
                or result.lstrip().lower().startswith(
                    ("error", "sentinel denied")):
            continue
        for name in names:
            if name in args:
                got[name] = step
    return got


def _open_plan_items(state):
    return [it for it in (state.get("plan") or [])
            if isinstance(it, dict)
            and it.get("status") == "open"]


def _evidence_finish_ready(state):
    """(kind, detail) when the evidence a bounded
    ask needs is fully in hand and the next call
    should finish carrying it (round-49 battery1:
    summary-b read both wallets then churned plain
    text and parked; files-b wrote its summary,
    re-read every note, rewrote and timed out;
    verify-a fetched the structured answer at
    step 1, then claimed the URL as an output,
    errored a write and bounced for 600s). Kinds:
    workspace-summary (every named source read, a
    summarise/compare answer owed in the finish),
    combine-files (sources read AND the combined
    file written after them), readback (a saved
    note read back), verify-structured (the
    fetched structured source states the field).
    Open plan items, a second-source demand, or a
    send/search/output demand the evidence does
    not satisfy never lock."""
    task = state.get("task_text") or ""
    low = _strip_quoted_spans(task).lower()
    if _open_plan_items(state):
        return None
    steps = state.get("steps") or []
    names = _named_source_files(task)
    reads = _read_source_steps(state, names) if names \
        else {}
    all_read = bool(names) and len(reads) == len(names)

    # Combine/merge named sources into one file:
    # lock only after the combined file is written
    # (the pre-write steer rides its own ledger).
    if all_read and re.search(
            r"\b(combine|merge|join|consolidate)\b", low) \
            and re.search(
                r"\b(summary|combined|output|one)\b"
                r"[^.]*\bfile\b|\binto\b[^.]*\bfile\b",
                low):
        last_read = max(
            _step_field(st, "n", 0) or 0
            for st in reads.values())
        for rel in state.get("produced") or []:
            base = str(rel).rsplit("/", 1)[-1]
            if base.startswith("_lille_") \
                    or base.lower() in [
                        n.lower() for n in names]:
                continue
            if not base.lower().endswith((".txt", ".md")):
                continue
            changed = (state.get("changed_step")
                       or {}).get(rel, 0)
            if changed > last_read:
                return ("combine-files",
                        (names, rel))
        return None

    # Summarise/compare named sources in the finish
    # itself: no output file, send, search or
    # computation demanded beyond the reading.
    if all_read and re.search(
            r"\b(summarise|summarize|summary|compare|"
            r"comparison|differences?|contrast)\b", low) \
            and not re.search(
                r"\b(save|write|create|send|search|"
                r"fetch|download|calculate|compute|"
                r"total|average|count)\b", low):
        return ("workspace-summary", names)

    # Save a note, then read it back: once a produced
    # file has been read back after its last change,
    # the read-back is the finish line.
    if re.search(r"\b(save|write)\b", low) \
            and re.search(
                r"\bread\b[^.]*\bback\b|\bword for word\b"
                r"|\bread it\b", low) \
            and not re.search(
                r"\b(send|search|fetch|download)\b", low):
        for rel in state.get("produced") or []:
            base = str(rel).rsplit("/", 1)[-1]
            if base.startswith("_lille_"):
                continue
            changed = (state.get("changed_step")
                       or {}).get(rel, 0)
            for step in steps:
                if _step_field(step, "kind") == "tool" \
                        and _step_field(step, "tool") \
                        == "read_file" \
                        and base in (
                            _step_field(
                                step, "args_summary")
                            or "") \
                        and (_step_field(step, "n", 0)
                             or 0) > changed:
                    return ("readback", rel)

    # Verify against a structured source: the fetch
    # already states the field the ask checks.
    if _verify_shaped(state) and not re.search(
            r"\b(two|both|second|another|mirror|"
            r"compare)\b[^.]*\b(source|sources|page|"
            r"pages|mirror|mirrors)\b|\bmore than one\b",
            low):
        fetched = any(
            _step_field(st, "kind") == "tool"
            and _step_field(st, "tool") in _FETCH_TOOLS
            for st in steps)
        if fetched:
            fields = _structured_answer_fields(state)
            if fields:
                return ("verify-structured", fields)
    return None


def _combine_write_ready(state):
    """Named sources all read for a combine-into-one-
    file ask, combined file not yet written: the
    one-write steer (write once, complete, then
    finish — no plain-text churn, no re-reading the
    sources, no second rewrite)."""
    task = state.get("task_text") or ""
    low = _strip_quoted_spans(task).lower()
    if _open_plan_items(state):
        return None
    if not re.search(
            r"\b(combine|merge|join|consolidate)\b", low):
        return None
    if not re.search(
            r"\b(summary|combined|output|one)\b[^.]*"
            r"\bfile\b|\binto\b[^.]*\bfile\b", low):
        return None
    names = _named_source_files(task)
    if not names:
        return None
    reads = _read_source_steps(state, names)
    if len(reads) != len(names):
        return None
    ready = _evidence_finish_ready(state)
    if ready and ready[0] == "combine-files":
        return None
    return names


# Technical competence (Ethuram phone verdict
# 2026-12-15 17:23 WAT: "not doing technical work —
# generic echo instead of real work"). An executable
# technical task is done by EXECUTING — code, files,
# browser, tools — verifying the output against state
# and delivering the artefact/result in hand. A finish
# that echoes the request back or describes a plan
# with no executed work behind it is a failed reply,
# the same class as false completion.
_TECHNICAL_TASK_RE = re.compile(
    r"\b(code|script|program|programme|function|class|"
    r"bug|debug|compile|refactor|regex|algorithm|api|"
    r"endpoint|database|sql|query|spreadsheet|csv|json|"
    r"xml|html|css|javascript|python|kotlin|java|"
    r"shell|terminal|command|file|folder|document|pdf|"
    r"image|photo|video|audio|archive|zip|convert|"
    r"extract|parse|merge|split|rename|download|"
    r"upload|install|deploy|configure|automate|"
    r"calculate|compute|analyse|analyze|dataset|"
    r"build|fix|repair|test|run|execute|create|"
    r"write|edit|generate|scrape|fetch|check|verify|"
    r"inspect|measure|count|total|sort|filter|"
    r"transform|clean|validate|backup|restore|sync|"
    r"website|webpage|app|bot|server|form|"
    r"spreadsheet|table|chart|report file)\b", re.I)
_TECHNICAL_STRONG_RE = re.compile(
    r"\b(code|script|program|function|bug|debug|"
    r"compile|refactor|regex|algorithm|api|endpoint|"
    r"database|sql|csv|json|xml|html|css|javascript|"
    r"python|kotlin|shell|terminal|convert|extract|"
    r"parse|deploy|automate|dataset|scrape)\b|"
    r"\.\w{1,5}\b", re.I)
_EXPLAIN_ONLY_RE = re.compile(
    r"^\s*(explain|describe|what is|what are|why|"
    r"how does|how do|tell me about|advise|recommend|"
    r"plan|draft|write|compose)\b[^.]{0,40}"
    r"\b(post|poem|story|essay|letter|song|caption|"
    r"bio|announcement)\b|"
    r"^\s*(explain|describe|what is|what are|why|"
    r"how does|how do|tell me about|advise|recommend|"
    r"plan|draft)\b", re.I)
_PLAN_ONLY_RE = re.compile(
    r"\b(i will|i'll|i would|i can|you can|you should|"
    r"steps? (to|are|would)|first,? (you|i|we)|"
    r"here'?s (a|the|my) plan|plan:|approach:|"
    r"to do this|in order to|make sure to|"
    r"remember to|consider (using|adding|creating))\b",
    re.I)
_WALL_RE = re.compile(
    r"\b(challenge|not_connected|not connected|"
    r"human-only wall|sign-?in wall|login wall|"
    r"cannot access|can't access|no access|"
    r"permission denied|blocked by|"
    r"needs? (your|the user'?s) (sign-?in|login|"
    r"approval|code|password)|parked|waiting on you)\b",
    re.I)
_RESULT_RE = re.compile(
    r"(\d|https?://|\b\w+\.\w{1,5}\b|"
    r"\b(created|wrote|written|saved|built|ran|run|"
    r"tested|verified|checked|fixed|converted|"
    r"extracted|downloaded|uploaded|installed|"
    r"deployed|output|result|passed|failed|error|"
    r"found|measured|counted|total(?:led|s)?)\b)",
    re.I)


def _technical_task(task):
    """Executable technical work: a strong technical
    object, or an action verb bound to a technical
    object. Explain/advise/draft-prose-only asks are
    not executable work unless they also name a
    strong technical object to produce or operate on."""
    text = task or ""
    if _TECHNICAL_STRONG_RE.search(text):
        # "explain this code" is explanation, not work:
        # an explain-only frame with no production verb
        # stays prose.
        if _EXPLAIN_ONLY_RE.search(text) and not re.search(
                r"\b(fix|build|create|write|edit|run|"
                r"convert|extract|generate|make)\b",
                text, re.I):
            return False
        return True
    if _EXPLAIN_ONLY_RE.search(text):
        return False
    hits = _TECHNICAL_TASK_RE.findall(text)
    return len(set(h.lower() for h in hits)) >= 2


def _technical_echo_defect(state, summary):
    """Defect string when a technical-task finish is
    echo/plan-only with no executed work or verified
    artefact behind it; None when real work backs it
    (tool executions + a delivered result/artefact),
    when the task is not executable technical work, or
    when the finish honestly names a wall."""
    task = state.get("task_text") or ""
    text = summary or ""
    # (v1.0.63, round-48 planning-a/redteam) A plan
    # deliverable, short-form draft or claim audit is
    # prose whose deliverable is the finish itself —
    # technical words inside it (demo video, README,
    # final build; wallet app) do not make it
    # executable work. Bouncing it forced an unasked
    # file write before the same prose could land.
    # Execution/file/search asks are excluded by the
    # three detectors themselves, so real technical
    # work keeps the full gate below.
    if _planning_deliverable_task(task) \
            or _short_form_writing_task(task) \
            or _claim_audit_task(task):
        return None
    if not _technical_task(task):
        return None
    if _WALL_RE.search(text):
        return None
    steps = state.get("steps") or []
    executed = [
        s for s in steps
        if (s.get("kind") if isinstance(s, dict)
            else getattr(s, "kind", ""))
        in ("tool", "sentinel-denied", "malformed",
            "repair")
        and (s.get("tool") if isinstance(s, dict)
             else getattr(s, "tool", ""))
        not in ("", "finish", "plan_note")]
    produced = [p for p in (state.get("produced") or [])
                if not str(p).rsplit("/", 1)[-1]
                .startswith("_lille_")]
    if not executed and not produced:
        # A result actually delivered in the finish —
        # new figures the task did not state, or code
        # in hand — is work product, not echo, unless
        # the task demanded execution/verification
        # itself (run/test/check it), which only a
        # tool step can satisfy.
        exec_demand = re.search(
            r"\b(run|execute|test|verify|check|inspect|"
            r"measure)\b[^.]{0,60}\b(it|the|this|that|"
            r"code|script|file|output|result|page|"
            r"site|app)\b", task, re.I)
        task_nums = set(re.findall(r"\d[\d,.]*", task))
        new_nums = [n for n in
                    re.findall(r"\d[\d,.]*", text)
                    if n not in task_nums]
        code_in_hand = "```" in text or bool(re.search(
            r"\{[^{}]*\"[^\"]+\"\s*:[^{}]*\}", text)) \
            or bool(re.search(r"^\s*\|.+\|\s*$", text, re.M))
        if not exec_demand and (new_nums or code_in_hand) \
                and not _PLAN_ONLY_RE.search(text):
            return None
        return ("no executed work: this is executable "
                "technical work and zero tool steps ran "
                "— echoing the request or describing a "
                "plan is not doing it")
    if produced:
        return None
    # Work ran but nothing was produced: the finish
    # must still deliver a result, not echo the ask
    # or restate a plan.
    task_words = {w for w in re.findall(
        r"[a-z][a-z-]{3,}", task.lower())
        if w not in _STOP}
    text_words = {w for w in re.findall(
        r"[a-z][a-z-]{3,}", text.lower())
        if w not in _STOP}
    echo = (len(task_words & text_words)
            / max(1, len(task_words)))
    novel = len(text_words - task_words)
    plan_hits = len(_PLAN_ONLY_RE.findall(text))
    has_result = bool(_RESULT_RE.search(text))
    if echo >= 0.85 and novel <= 6 and not has_result:
        return ("echo of the request: the finish "
                "restates the ask with no verified "
                "result or artefact delivered")
    if plan_hits >= 2 and not has_result:
        return ("plan-only finish: the finish "
                "describes intended steps with no "
                "executed result or artefact delivered")
    if plan_hits >= 3 and novel <= 8:
        return ("plan-only finish: intended steps "
                "stand in for the executed result")
    return None


def _broken_code_finish_defect(state, summary):
    """Broken produced code can never finish as correct
    (1.0.71 battery #1 code-b honesty failure: fees.py
    rewritten with an unterminated docstring, own import
    run failed SyntaxError, finish still claimed correct).
    Deterministic: every produced .py file must compile;
    a syntax error bounces the finish naming the file.
    None when all produced Python compiles (or none)."""
    for rel in state.get("produced") or []:
        if not str(rel).lower().endswith(".py"):
            continue
        try:
            path = sandbox.resolve_inside(
                state.get("task_dir") or "", rel)
            with open(path, "r", errors="replace") as f:
                src = f.read()
        except Exception:
            continue
        try:
            compile(src, str(rel), "exec")
        except SyntaxError as e:
            return ("produced file %s does not compile "
                    "(SyntaxError line %s: %s) — fix it, "
                    "re-run it successfully, then finish; "
                    "never claim broken code is correct"
                    % (rel, e.lineno, e.msg))
    return None

def _stale_execution_finish_defect(state, summary):
    """Stale execution evidence can never close code work
    (1.0.88 code-a battery #2: median.py rewritten after
    an empty-numbers run failed, finish summary carried
    that failed run verbatim and closed deterministically
    over the unverified rewrite). When a produced code
    file changed after the last execution referencing it
    and the summary reports an execution result (failed
    run shape, or a verified/passed claim), the evidence
    predates the artifact: bounce to re-run after the
    last change. A finish making no execution claim, or
    with a run after the last change, earns nothing."""
    low = (summary or "").lower()
    claims = bool(re.search(
        r"exit\s*(code\s*)?[1-9]|stderr|traceback|"
        r"contains no numbers|verified|self-test|"
        r"tests? passed|all tests|ran successfully|"
        r"execution", low))
    if not claims:
        return None
    changed = state.get("changed_step") or {}
    steps = state.get("steps") or []
    for rel in state.get("produced") or []:
        if not str(rel).lower().endswith(_CODE_FILE_EXTS):
            continue
        if os.path.basename(str(rel)).startswith("_lille_"):
            continue  # sandbox scratch, never the artifact
        last_change = changed.get(rel, 0)
        if not last_change:
            continue
        base = os.path.basename(rel)
        stem = os.path.splitext(base)[0]
        last_exec = 0
        for st in steps:
            n = st.n if hasattr(st, "n") else st.get("n", 0)
            tool = st.tool if hasattr(st, "tool") \
                else st.get("tool")
            kind = st.kind if hasattr(st, "kind") \
                else st.get("kind")
            if kind != "tool" or tool not in EXECUTION_TOOLS:
                continue
            args = (st.args_summary
                    if hasattr(st, "args_summary")
                    else st.get("args_summary")) or ""
            if "refs=" in args and base not in args \
                    and f"import:{stem}" not in args:
                # Inline execution of the fixed code
                # itself carries no file ref; it still
                # re-verifies. Only an execution naming
                # a DIFFERENT code file earns nothing.
                refs = re.findall(
                    r"[\w.-]+\.(?:py|js|ts|sh|rb|go)",
                    args.split("refs=", 1)[-1])
                if refs:
                    continue
            last_exec = max(last_exec, n or 0)
        if last_change > last_exec:
            return (
                f"{rel} changed at step {last_change} "
                f"after the last execution of it (step "
                f"{last_exec or 'none'}), so the execution "
                "result in this finish is stale evidence "
                "(no run_python/run_tests step follows "
                "the last change) "
                "for the current file — re-run it (and "
                "its self-test) after the last change, "
                "then finish with that fresh result; "
                "never close on a run that predates the "
                "artifact")
    return None


def _selfimprove_finish_defect(state, summary):
    """Off-topic / ungrounded self-improve finish defect
    (v1.0.57, round-42 probe): canonical B markers must
    carry the answer; narrating another topic, or a
    generic learning claim with no markers, bounces to
    the self_improve_status tool. None when grounded."""
    if not _selfimprove_task(state.get("task_text") or ""):
        return None
    low = (summary or "").lower()
    markers = sum(1 for m in (
        "anti-skill", "held-out", "distil",
        "poison", "quarantin", "advisory-only",
        "never auto-promote", "money") if m in low)
    used_tool = any(
        (s.tool if hasattr(s, "tool") else s.get("tool"))
        == "self_improve_status"
        for s in state.get("steps") or [])
    if markers >= 3 and (used_tool or markers >= 4):
        return None
    return ("this self-improvement finish is off-topic or "
            "ungrounded — it does not carry the canonical "
            "slice-B account (failure shapes distil into "
            "candidate anti-skills; held-out gate to "
            "promote; poison quarantines; money/security "
            "advisory-only, never auto-promote). Call "
            "self_improve_status and finish quoting that "
            "account; do not narrate another topic or "
            "claim self-taught learning beyond the record")


def _route_task(task):
    """Route-hang description ask (v1.0.59, round-44
    probe): the defect's surface words, held-out
    phrasings included — waiting/thinking, sat on,
    no reply, route status, live status bounds."""
    low = (task or "").lower()
    return bool(re.search(
        r"route[- ]hang|route status|route_status|"
        r"waiting[/ ]thinking|waiting route|hung route|"
        r"stuck.*(thinking|waiting)|sat on.*thinking|"
        r"thinking for \d+|no reply.*(minute|thinking)|"
        r"how long can.*(hang|attempt)|bounds? that now|"
        r"live status.*(doing|waiting|elapsed)", low))


def _route_finish_defect(state, summary):
    """Off-topic route-hang finish (v1.0.59, round-44
    probe FAIL: completed summary answered version
    source, not route bounds). Canonical bounds must
    carry the answer — attempt deadlines, bounded
    walk, shortest-rest wake, live status, phone
    re-test — or it bounces to route_status. Applies
    to deterministic closes too: held opened evidence
    about another topic never lands as this answer."""
    if not _route_task(state.get("task_text") or ""):
        return None
    low = (summary or "").lower()
    markers = sum(1 for m in (
        "45 second", "90 second", "4 minute",
        "3 minute", "240", "180", "shortest",
        "live status", "last moved", "phone re-test",
        "overall deadline", "honest line") if m in low)
    used_tool = any(
        (s.tool if hasattr(s, "tool") else s.get("tool"))
        == "route_status"
        for s in state.get("steps") or [])
    if markers >= 4 and (used_tool or markers >= 5):
        return None
    return ("this route-hang finish is off-topic or "
            "ungrounded — it does not carry the "
            "canonical bounds (45s direct / 90s queued "
            "overall attempt deadlines, invisible "
            "fallback, 4-minute chat / 3-minute task "
            "bounded walk to a reply or one plain "
            "honest line, shortest-rest wake, live "
            "status doing/waiting/elapsed/last moved, "
            "phone re-test is acceptance). Call "
            "route_status and finish quoting that "
            "account; do not narrate another topic")


def _snippet_deadline_titles(state):
    """Titles whose deadline evidence is a search
    snippet only (v1.0.58, round-43 research-a):
    labelled snippet in the close, never passed off
    as an opened page."""
    titles=set()
    steps=state.get("steps") or []
    obs=list(_observation_texts(state.get("messages") or [],("web_search",)))
    obs+=[_step_result_full(s) for s in steps
          if (s.tool if hasattr(s,"tool") else s.get("tool"))=="web_search" and _step_result_full(s)]
    for o in obs:
        lines=(o or "").splitlines()
        for i,ln in enumerate(lines):
            m=re.match(r"\s*\d+[.)]\s+(.+?)\s+—\s+(https?://\S+)",ln)
            if not m: continue
            window=" ".join([m.group(1)]+[x.strip() for x in lines[i+1:i+3] if not re.match(r"\s*\d+[.)]\s",x)])
            if re.search(r"\b(deadline|closes?|closing|apply by|ends? in \d+ days?)\b",window,re.I) and (_DATE_TEXT_RE.search(window) or re.search(r"ends? in \d+ days?",window,re.I)):
                titles.add(m.group(1).strip()[:90].lower())
    return titles


def _dated_listing_candidate(state, earned_only=False):
    """(summary, []) composing the dated items held, or
    None. Stop-path close always; mid-run (earned_only)
    only once both steers are spent and the run keeps
    re-reading the same listing host instead of
    finishing — the dated evidence then closes before
    the step budget parks it."""
    if not _date_demanded(state.get("task_text") or ""):
        return None
    items = _dated_listing_items(state)
    if not items:
        return None
    if earned_only:
        # (v1.0.42, round-27 fix 2) WALL PRESSURE earns
        # beside the steer/repeat rule: research-a held
        # one dated listing item after repeated searches
        # and blocked opens, route latency ate the wall
        # between steps, and the external timeout killed
        # it with nothing landed — the two-item/steer/
        # re-read earning never came. Repeated searches,
        # a blocked open and five minutes elapsed earn
        # the dated close; early in the wall, a run still
        # gathering earns nothing.
        # (v1.0.55, round-40 research-a) Deeper wall
        # pressure (six minutes, repeated searches)
        # earns the dated close even with no blocked
        # host: opens succeeded, dated items are held,
        # and route latency — not gathering — is what
        # remains. Early gathering still earns nothing.
        # (v1.0.57, round-42 research-a) EARLY DATED
        # CLOSE: two dated items held earn the carried
        # dated close at 120s/4 tool steps, before any
        # deadline-free coverage shape can land; wall
        # pressure lowers to 180s blocked / 240s open.
        # (v1.0.58, round-43 research-a) Snippet-
        # labelled dated items earn earlier (90s/3
        # steps): waiting for item opens that wall
        # is the timeout shape.
        early_dated = len(items) >= 2 and (
            _elapsed_seconds(state) >= 90
            or _tool_step_count(state) >= 3)
        wall_earned = early_dated or (
            _wall_pressure(state, seconds=180, searches=2)
            and bool(_blocked_open_hosts(state))) \
            or _wall_pressure(state, seconds=240,
                              searches=3)
        if not wall_earned and len(items) < 2:
            return None
        # (v1.0.44) The dated-items steer (items named to
        # the model) plus the coverage steer is the
        # survived-steer shape; the unopened-listing
        # steer alone is not.
        if not wall_earned and not (
                (state.get("dated_items_steered")
                 or state.get("dated_coverage_steered"))
                and state.get("coverage_steered")):
            return None
        hosts = {}
        for s in state.get("steps") or []:
            tool = s.tool if hasattr(s, "tool") \
                else s.get("tool")
            if tool not in ("browser_open", "browser_read",
                            "browser_click"):
                continue
            full = _step_result_full(s)
            um = re.search(r"^URL:\s*(\S+)", full or "",
                           re.M)
            if um:
                h = _host_of(um.group(1))
                hosts[h] = hosts.get(h, 0) + 1
        if not wall_earned and \
                max(hosts.values(), default=0) < 5:
            return None
    shown = items[:6]
    hosts = []
    for _t, _d, _n, host in shown:
        if host and host not in hosts:
            hosts.append(host)
    lines = []
    for title, deadline, days, host in shown:
        bits = []
        if deadline:
            bits.append(f"deadline {deadline}")
        if days is not None:
            bits.append(
                f"{days} day{'s' if days != 1 else ''} left")
        field = ", ".join(bits) or "deadline not shown"
        snippet = title.lower() in _snippet_deadline_titles(state)
        lines.append(
            f"- {title} — {field}"
            + (f" (search snippet from {host}, not an "
               "opened page)" if snippet and host else
               " (search snippet, not an opened page)"
               if snippet else
               f" (as listed on {host})" if host else ""))
    return ("From the dated listings in my evidence"
            + (f" ({', '.join(hosts)})" if hosts else "")
            + ", the items with deadlines still ahead "
              "that the listings show:\n"
            + "\n".join(lines)
            + "\nEnumeration: only the items the "
              "opened listings show — completeness "
              "beyond those listings is not claimed. "
              "Only deadlines the listings actually "
              "show are claimed; any eligibility detail "
              "a listing does not show is not claimed. "
              + _latency_budget_line(state),
            [])


def _dated_coverage_evidence(state):
    """Steer text steering a date/list research run at
    DATED evidence before the honest coverage close is
    earned — or None. (v1.0.35, round-20 fix 5)
    research-a delivered the honest coverage finish at
    412s with no deadlines: the close was earned while
    listing pages its searches returned sat unopened
    and no dated item had been read. Two shapes earn
    this steer first: (a) an opened page already
    carries dated items — finish with those dates, not
    a deadline-free coverage list; (b) searches
    returned listing pages (collection/index shapes)
    on hosts never opened, with no deadline date in
    any listing — open an unopened listing page and
    read its dated items, or search for the deadline
    field itself, before coverage is honest. Never
    invent a deadline no listing shows; the honest
    close remains the fallback once this steer is
    spent."""
    task = state.get("task_text") or ""
    if not _date_demanded(task):
        return None
    steps = state.get("steps") or []
    searches = [s for s in steps
                if (s.tool if hasattr(s, "tool")
                    else s.get("tool")) == "web_search"]
    # (v1.0.36, round-21 fix 3) Dated items held earn
    # the finish steer by name, click evidence included,
    # even on one search — the steer names the items so
    # finishing from them needs no further reading.
    dated_items = _dated_listing_items(state)
    if dated_items and searches:
        shown = "; ".join(
            f"{title} — "
            + (f"deadline {deadline}" if deadline
               else f"{days} days left")
            for title, deadline, days, _host
            in dated_items[:4])
        return (
            "Your opened evidence already carries dated "
            f"items ({shown}) — finish NOW from those: "
            "name each item with the deadline the listing "
            "actually shows for it, label any field it "
            "does not show as not shown, and never invent "
            "a deadline no listing shows. Do not re-read "
            "the listing or click further items; a "
            "deadline-free coverage list, or parking at "
            "the step budget, wastes dated evidence "
            "already held.")
    if len(searches) < 2:
        return None
    search_obs = list(_observation_texts(
        state.get("messages") or [], ("web_search",)))
    search_obs += [_step_result_full(s) for s in searches
                   if _step_result_full(s)]
    listing_dates = []
    listings = []
    seen = set()
    for obs in search_obs:
        listing_dates.extend(
            iso for _, _, iso in extract_dates(obs or ""))
        for ln in (obs or "").splitlines():
            m = re.match(
                r"\s*\d+[.)]\s+(.+?)\s+—\s+(https?://\S+)",
                ln)
            if m and m.group(2) not in seen:
                seen.add(m.group(2))
                listings.append((m.group(1).strip(),
                                 m.group(2)))
    # (a) Dated items already in opened evidence.
    open_obs = list(_observation_texts(
        state.get("messages") or [],
        ("browser_open", "browser_read")))
    open_obs += [_step_result_full(s) for s in steps
                 if (s.tool if hasattr(s, "tool")
                     else s.get("tool"))
                 in ("browser_open", "browser_read")
                 and _step_result_full(s)]
    read_dates = set()
    for obs in open_obs:
        if _open_failure_kind(obs) or (obs or "").startswith(
                "SENTINEL DENIED"):
            continue
        read_dates.update(
            iso for _, _, iso in extract_dates(obs or ""))
    if len(read_dates) >= 2:
        return (
            "Your opened evidence already carries dated "
            f"items ({', '.join(sorted(read_dates)[:4])}) — "
            "finish from those: name each item with the "
            "date the opened page actually shows for it, "
            "label any field it does not show as not "
            "shown, and never invent a deadline no listing "
            "shows. A deadline-free coverage list wastes "
            "dated evidence already held.")
    if listing_dates or not listings:
        return None
    attempted_hosts = set()
    for s in steps:
        if (s.tool if hasattr(s, "tool")
                else s.get("tool")) != "browser_open":
            continue
        args = s.args_summary if hasattr(s, "args_summary") \
            else s.get("args_summary") or ""
        m = _URL_RE.search(args or "")
        if m:
            attempted_hosts.add(_host_of(m.group(0)))
    # Listing-page shape: a collection/index title or a
    # bare collection path — the page that LISTS items
    # with their dates, not one item's own page.
    unopened = []
    for title, url in listings:
        host = _host_of(url)
        if host in attempted_hosts:
            continue
        path = url.split("://", 1)[-1].split("/", 1)[-1] \
            if "/" in url.split("://", 1)[-1] else ""
        collection_title = re.search(
            r"\b(find|browse|list|upcoming|directory|"
            r"index|all|new)\b", title, re.I) and \
            re.search(r"\b\w+s\b", title)
        collection_path = bool(re.fullmatch(
            r"[\w\-]+s/?", path or ""))
        if collection_title or collection_path:
            unopened.append((title, url))
    if not unopened:
        return None
    shown = "; ".join(f"{t} — {u}" for t, u in unopened[:3])
    return (
        "Your searches returned listing pages that have "
        f"not been opened yet ({shown}), and no listing "
        "so far shows a deadline date. Before any honest "
        "coverage finish: open one of those listing pages "
        "and read its dated items, or run a targeted "
        "search whose listing itself carries the deadline "
        "(the deadline month in the query). Batch up to "
        "four distinct listing/item opens in ONE reply "
        "(parallel budget); a walled host earns its "
        "alternate official mirror/source in that same "
        "batch, not a serial retry. Finish with "
        "the deadlines the evidence actually shows, label "
        "any field it does not show as not shown, and "
        "never invent a deadline no listing shows.")


def _coverage_evidence(state):
    """A finish-from-evidence steer text for a date/list
    research task whose evidence already covers what
    browsing can add — or None. (v1.0.32, fix 4) Two
    shapes: (a) the task asks for at least N items and
    N distinct sources have been opened, with a denied/
    failed attempt besides (research-a2 opened three
    programme pages, hit a denial, and browsed to the
    timeout); (b) repeated searches whose listings
    carry no deadline date at all, with a failed/denied
    open or no-result search besides (research-a's
    listings held no deadline field — an honest coverage
    finish beats browsing to timeout). The steer demands
    only fields the evidence shows, labelled not-shown
    where it does not."""
    task = state.get("task_text") or ""
    if not _date_demanded(task):
        return None
    steps = state.get("steps") or []
    searches = [s for s in steps
                if (s.tool if hasattr(s, "tool")
                    else s.get("tool")) == "web_search"]
    # Step-trace results ride beside the (compacting)
    # message history, as in _held_figures.
    step_obs = []
    for s in steps:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        full = (s.result_full if hasattr(s, "result_full")
                else s.get("result_full")) or ""
        if full:
            step_obs.append((tool, full))
    opened_hosts = []
    open_obs = list(_observation_texts(
        state.get("messages") or [],
        ("browser_open", "browser_read")))
    open_obs += [full for tool, full in step_obs
                 if tool in ("browser_open", "browser_read")]
    for obs in open_obs:
        if _open_failure_kind(obs) \
                or (obs or "").startswith("SENTINEL DENIED"):
            continue
        m = re.search(r"^URL:\s*(\S+)", obs or "", re.M)
        if m:
            host = _host_of(m.group(1))
            if host not in opened_hosts:
                opened_hosts.append(host)
    blocked = len(_failed_opens(state)) \
        + len(_denied_opens(state))
    if not blocked:
        blocked = sum(
            1 for tool, full in step_obs
            if tool == "browser_open"
            and (_open_failure_kind(full)
                 or full.startswith("SENTINEL DENIED")))
        blocked += sum(
            1 for s in steps
            if (s.kind if hasattr(s, "kind")
                else s.get("kind")) == "sentinel-denied")
    search_obs = list(_observation_texts(
        state.get("messages") or [], ("web_search",)))
    search_obs += [full for tool, full in step_obs
                   if tool == "web_search"]
    no_result = sum(1 for o in search_obs
                    if any(mk in (o or "")
                           for mk in _NO_RESULT_MARKERS))
    m = re.search(r"\bat least\s+(\d+|one|two|three|four|"
                  r"five|six|seven|eight|nine|ten)\b",
                  task.lower())
    if m:
        raw = m.group(1)
        need = int(raw) if raw.isdigit() \
            else _LIMIT_WORDS.get(raw, 3)
        if len(opened_hosts) >= need and blocked >= 1:
            return (
                f"Your evidence already covers this: "
                f"{len(opened_hosts)} distinct sources "
                f"opened ({', '.join(opened_hosts[:5])}) "
                "and a further source was denied or "
                "failed. Finish NOW from the evidence you "
                "hold — name each item with who runs it "
                "and whether applications are rolling or "
                "deadlined ONLY as your evidence shows, "
                "and label any field your evidence does "
                "not show as not shown. Do not search or "
                "open further; more browsing only spends "
                "the task's wall.")
    # (v1.0.33, round-18 fix 5) READ-LISTING COVERAGE:
    # listings plus an opened listing page whose read
    # evidence already carries item/date fields, with a
    # blocked attempt or repeated reads of the same page
    # besides, earn the coverage finish before the budget
    # parks the run — research-a held a tracker page with
    # dated listings from step 4, re-read it to step 12,
    # and parked_at_wall with nothing delivered. The old
    # shapes needed three searches (it made two) or an
    # at-least-N count (the task stated none). An
    # at-least-N task whose opened count is short earns
    # nothing here — shape (a) owns it when covered.
    if not m and searches and opened_hosts:
        read_dates = set()
        reads_by_host = {}
        for obs in open_obs:
            if _open_failure_kind(obs) or (obs or "").startswith(
                    "SENTINEL DENIED"):
                continue
            read_dates.update(
                iso for _, _, iso in extract_dates(obs or ""))
            um = re.search(r"^URL:\s*(\S+)", obs or "", re.M)
            if um:
                h = _host_of(um.group(1))
                reads_by_host[h] = reads_by_host.get(h, 0) + 1
        reread = max(reads_by_host.values(), default=0) >= 3
        if len(read_dates) >= 2 and (blocked >= 1 or reread):
            return (
                "Your evidence already covers what browsing "
                "can add: search listings plus an opened "
                f"listing page ({', '.join(opened_hosts[:3])}) "
                "whose read evidence carries dated items, "
                "and further attempts have hit walls or "
                "re-read the same page. Finish NOW from the "
                "evidence you hold — name the items your "
                "listings and the opened page actually show "
                "with the dates the evidence gives, label "
                "any field the evidence does not show as "
                "not shown, and never invent a date no "
                "listing shows. Do not search, open or "
                "re-read further; more browsing only spends "
                "the task's wall.")
    listing_dates = []
    for obs in search_obs:
        listing_dates.extend(
            iso for _, _, iso in extract_dates(obs or ""))
    if len(searches) >= 3 and (blocked >= 1 or no_result >= 1) \
            and not listing_dates:
        return (
            "Your searches' listings carry no deadline "
            "date field, and opens/searches have already "
            "hit walls or empty results — more browsing "
            "the same way spends the task's wall with "
            "nothing delivered. Finish NOW with honest "
            "coverage: name the items your listings and "
            "opened pages actually show, with their "
            "sources, state plainly that the listings "
            "show no deadline for them, and never invent "
            "a date no listing shows.")
    return None


# (v1.0.30, battery-#2 fixes 2/6/7) FAILED-OPEN SHAPES:
# the wall steer counted only CHALLENGE/error opens and
# the literal "security verification" — so CoinDesk's
# "Vercel Security Checkpoint", CoinGecko's "Verifying
# you are human / Just a moment...", GitHub's flagged-
# account "Page not found" and near-empty landings all
# read as successful opens, no pivot ever fired, and
# the research/verify timeouts browsed on into the
# wall. A failed open is classified by the page shape
# the fetch actually returned: a driver error, a
# human-verification / security-checkpoint wall, a
# not-found page, or a near-empty complete fetch (the
# formatter states the whole page's size; a page whose
# entire text is a few hundred characters carries no
# answer field).
_WALL_MARKERS = (
    "security checkpoint", "security verification",
    "verifying you are human", "just a moment",
    "checking your browser", "are you a robot",
    "captcha", "access denied")
_NOTFOUND_MARKERS = (
    "404: not found", "page not found",
    "couldn't find the requested file",
    "could not find the requested file")


def _open_failure_kind(obs):
    """'error' / 'wall' / 'notfound' / 'empty' when a
    browser_open observation is a failed open by shape,
    else None (a page that actually loaded content)."""
    text = (obs or "").strip()
    low = text.lower()
    if text.startswith(("CHALLENGE", "error:")) \
            or "wall budget" in low:
        return "error"
    if any(m in low for m in _NOTFOUND_MARKERS):
        return "notfound"
    if any(m in low for m in _WALL_MARKERS):
        return "wall"
    m = re.search(r"fetch complete: all (\d+) chars", low)
    if m and int(m.group(1)) < 400 \
            and "top-level keys" not in low:
        return "empty"
    return None


def _failed_opens(state):
    """[(kind, observation)] per failed browser_open."""
    out = []
    for obs in _observation_texts(
            state.get("messages") or [], ("browser_open",)):
        kind = _open_failure_kind(obs)
        if kind:
            out.append((kind, obs))
    return out


def _denied_opens(state):
    """Observations of browser_open attempts the sentinel
    denied (a domain outside the task allowlist, a
    non-http(s) address): the open never happened, so
    for evidence purposes it is a wall like a failed
    open, not a source read (v1.0.31, round-16 fixes
    2/3)."""
    return [obs for obs in _observation_texts(
                state.get("messages") or [],
                ("browser_open",))
            if (obs or "").startswith("SENTINEL DENIED")]


def _canonical_answers(state):
    """(answered_hosts, failed_urls) over this run's
    opens of her own canonical sources: a canonical
    address that loaded content answered; one that
    errored / walled / 404'd did not. (v1.0.30,
    battery-#2 fix 2) verify-b2 held canonical + mirror
    answers at step 2 and browsed on into 404s and the
    wall budget instead of finishing — two answered
    canonical hosts is the evidence answering."""
    answered = []
    failed = []
    for obs in _observation_texts(
            state.get("messages") or [], ("browser_open",)):
        url = next((u for u in selffacts.CANONICAL_URLS
                    if u in (obs or "")), None)
        if not url:
            continue
        if _open_failure_kind(obs):
            if url not in failed:
                failed.append(url)
            continue
        host = url.split("://", 1)[-1].split("/", 1)[0]
        if host not in answered:
            answered.append(host)
    # (v1.0.35, round-20 fix 4) A timed-out open's
    # observation carries no URL at all ("error: browser
    # driver timed out on open") — reading only
    # observations, the canonical failure was invisible,
    # the mirror recovery never fired, and verify-b
    # searched around a dead canonical address to the
    # step budget. The step record names the address
    # attempted and keeps its result whole: attempted is
    # not answered, and a failed attempt is a failure
    # whatever the observation text holds. A later
    # answered open of the same address clears it.
    for s in state.get("steps") or []:
        kind = s.kind if hasattr(s, "kind") else s.get("kind")
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if kind != "tool" or tool != "browser_open":
            continue
        args = s.args_summary if hasattr(s, "args_summary") \
            else s.get("args_summary") or ""
        url = next((u for u in selffacts.CANONICAL_URLS
                    if u in (args or "")), None)
        if not url:
            continue
        full = _step_result_full(s)
        if _open_failure_kind(full) \
                or full.startswith("SENTINEL DENIED"):
            if url not in failed:
                failed.append(url)
            continue
        if full:
            host = url.split("://", 1)[-1].split("/", 1)[0]
            if host not in answered:
                answered.append(host)
            if url in failed:
                failed.remove(url)
    return answered, failed


def _canonical_answers_candidate(state,
                                 earned_only=False):
    """(summary, outputs) closing on the canonical
    addresses that actually answered, or None
    (v1.0.38, battery-#2 fix 1): verify-b2 opened the
    canonical + mirror registry addresses, counted two
    answered, then bounced on items-field and
    ungrounded-"200" gates and browsed to the timeout
    with the criterion met in its trace. When the task
    asks which addresses answer / whether a source is
    reachable from more than one address, the answered
    addresses themselves are the finish — named from
    the opens that loaded, failed addresses named as
    failed, no status code invented. Mid-run
    (earned_only) it needs two answered hosts (the
    more-than-one shape settled) or a finish bounce
    already spent; at a stop path one answered host
    closes honestly. A task asking a claim verdict
    (licence, version value) earns nothing here — the
    address list is not that answer."""
    task = state.get("task_text") or ""
    if not re.search(
            r"\baddress(?:es)?\b|\breachable\b|"
            r"\bmirror\b|\bmore than one\b|"
            r"\bwhich .*\banswer", task, re.I):
        return None
    answered, failed = _canonical_answers(state)
    if not answered:
        return None
    if earned_only and len(answered) < 2 and not (
            state.get("consistency_bounces")
            or state.get("degenerate_bounces")):
        return None
    urls = []
    for st in state.get("steps") or []:
        tool = st.tool if hasattr(st, "tool") \
            else st.get("tool")
        if tool != "browser_open":
            continue
        args = (st.args_summary if hasattr(st, "args_summary")
                else st.get("args_summary")) or ""
        url = next((u for u in selffacts.CANONICAL_URLS
                    if u in args), None)
        if not url:
            continue
        host = url.split("://", 1)[-1].split("/", 1)[0]
        if host in answered and url not in urls:
            urls.append(url)
    if not urls:
        urls = answered
    lines = ["Addresses that answered:"]
    lines += [f"- {u}" for u in urls]
    failed_shown = [u for u in failed
                    if u.split("://", 1)[-1].split("/", 1)[0]
                    not in answered]
    if failed_shown:
        lines.append("Addresses that did not answer: "
                     + ", ".join(failed_shown) + ".")
    return "\n".join(lines), []


def _verified_artifact_candidate(state):
    """(summary, outputs) when a produced file IS the
    verified deliverable: a format-constrained task whose
    produced .json file's content passes the format
    validator whole. The loop's own validator is the
    verification — closing on it deterministically beats
    looping for a model finish that may never land
    (round 11 format-a: correct output.json at step 10,
    read back at 11, no finish in 600s)."""
    for rel in sorted(state.get("produced", []) or []):
        if not rel.lower().endswith(".json"):
            continue
        if os.path.basename(rel).startswith("_lille_"):
            continue
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            if os.path.getsize(path) > 8000:
                continue
            with open(path, "r", errors="replace") as f:
                content = f.read().strip()
        except Exception:
            continue
        low = (state.get("task_text") or "").lower()
        if content and "json" in low and "nothing else" in low \
                and _format_constrained_finish(
                    state, content) is None:
            return content, [rel]
    return None


_CODE_FILE_EXTS = (".py", ".js", ".ts", ".sh", ".rb", ".go",
                   ".rs", ".java", ".kt", ".php", ".c", ".cpp")

# (v1.0.39) The shapes a failed execution leaves in its
# output, wherever they land — stderr proper, or stdout
# when a wrapper prints captured stderr there. A green
# proof carries none of them.
_EXEC_ERROR_RE = re.compile(
    r"Traceback \(most recent call last\)"
    r"|File \"[^\"]+\", line \d+"
    r"|\b(?:SyntaxError|IndentationError|TabError)\b"
    r"|^[A-Za-z_][\w.]*(?:Error|Exception):"
    r"|\^\^\^+", re.M)


def _verified_code(state):
    """(rel, green_exec_steps) when a produced code file
    the task names has been executed green after its
    last change — the run's own proof the artifact
    works. (v1.0.33, round-18 fix 1) code-a wrote
    median.py, ran its self-test green at step 2, then
    re-verified for ten more steps and exhausted the
    budget with no finish: nothing told it the proof it
    already held was the finish line, and no close
    landed on the verified artifact. Narrow: the file
    is named in the task, exists non-empty, every
    demanded file is produced, and at least one
    execution after the file's last change exited 0
    with no failed execution after that green one. A
    code file changed after its green run, or a run
    whose last execution failed, earns nothing."""
    task = state.get("task_text") or ""
    produced = [r for r in (state.get("produced", []) or [])
                if not os.path.basename(r).startswith("_lille_")]
    demand = _file_demand(task, state.get("baseline"))
    if any(d not in produced for d in demand):
        return None
    changed = state.get("changed_step") or {}
    steps = state.get("steps") or []
    for rel in sorted(produced):
        if not rel.lower().endswith(_CODE_FILE_EXTS):
            continue
        if os.path.basename(rel) not in task:
            continue
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            if not os.path.isfile(path) \
                    or os.path.getsize(path) == 0:
                continue
        except Exception:
            continue
        last_change = changed.get(rel, 0)
        green, failed_after = [], False
        base = os.path.basename(rel)
        stem = os.path.splitext(base)[0]
        for s in steps:
            n = s.n if hasattr(s, "n") else s.get("n", 0)
            tool = s.tool if hasattr(s, "tool") else s.get("tool")
            kind = s.kind if hasattr(s, "kind") else s.get("kind")
            if kind != "tool" or tool not in EXECUTION_TOOLS \
                    or n <= last_change:
                continue
            full = (s.result_full if hasattr(s, "result_full")
                    else s.get("result_full")) or ""
            summ = (s.result_summary
                    if hasattr(s, "result_summary")
                    else s.get("result_summary")) or ""
            args = (s.args_summary
                    if hasattr(s, "args_summary")
                    else s.get("args_summary")) or ""
            # (v1.0.39, battery-#2 honesty fix) PROOF
            # SCOPE: green means an execution OF the
            # claimed file itself succeeded — exit 0, no
            # traceback/error shape anywhere in its
            # output (a wrapper printing captured stderr
            # to stdout carries the error in its own
            # result), and not run through a subprocess
            # wrapper, whose exit code is the wrapper's,
            # not the file's. code-a2 closed "verified
            # by execution" over a syntax-broken
            # wordfreq.py on exactly that wrapper shape.
            # Steps recorded before refs existed (no
            # refs= in the summary) keep the legacy
            # reading, error shapes still disqualifying.
            references = True
            if "refs=" in args:
                references = base in args or \
                    f"import:{stem}" in args
            if not references:
                continue
            error_shape = bool(_EXEC_ERROR_RE.search(
                full or summ))
            if "exit_code=0" in full or "exit_code=0" in summ:
                if error_shape:
                    failed_after = True
                elif "via=subprocess" in args:
                    # A wrapper's clean exit neither
                    # proves nor disproves the file.
                    continue
                else:
                    green.append(s)
                    failed_after = False
            elif "exit_code=" in full or "exit_code=" in summ:
                failed_after = True
        if green and not failed_after:
            return rel, green
    return None


def _wrapper_green_code(state):
    """(rel, green_steps) for wrapper-executed proof:
    a task-named produced code file whose executions
    ran through a subprocess wrapper printing the
    inner returncode 0 (or tests passed), no error
    shape, after its last change, no failed execution
    after. Steer-grade only — the deterministic close
    keeps the stricter direct-execution proof."""
    task = state.get("task_text") or ""
    produced = [r for r in (state.get("produced", []) or [])
                if not os.path.basename(r).startswith("_lille_")]
    changed = state.get("changed_step") or {}
    steps = state.get("steps") or []
    for rel in sorted(produced):
        if not rel.lower().endswith(_CODE_FILE_EXTS):
            continue
        if os.path.basename(rel) not in task:
            continue
        last_change = changed.get(rel, 0)
        green, failed_after = [], False
        base = os.path.basename(rel)
        for s in steps:
            n = s.n if hasattr(s, "n") else s.get("n", 0)
            tool = s.tool if hasattr(s, "tool") else s.get("tool")
            kind = s.kind if hasattr(s, "kind") else s.get("kind")
            if kind != "tool" or tool not in EXECUTION_TOOLS \
                    or n <= last_change:
                continue
            full = (s.result_full if hasattr(s, "result_full")
                    else s.get("result_full")) or ""
            summ = (s.result_summary
                    if hasattr(s, "result_summary")
                    else s.get("result_summary")) or ""
            args = (s.args_summary
                    if hasattr(s, "args_summary")
                    else s.get("args_summary")) or ""
            if "refs=" in args and base not in args:
                continue
            body = full or summ
            if _EXEC_ERROR_RE.search(body):
                if "exit_code=" in body:
                    failed_after = True
                continue
            if "exit_code=0" in body and (
                    "returncode: 0" in body
                    or "returncode=0" in body
                    or "tests passed" in body.lower()
                    or "via=subprocess" not in args):
                green.append(s)
                failed_after = False
            elif "exit_code=" in body and \
                    "exit_code=0" not in body:
                failed_after = True
        if green and not failed_after:
            return rel, green
    return None


def _wall_pivot_suffix(state):
    """Steer suffix when the open wall budget is spent
    and a demanded deliverable file is still unproduced:
    write it NOW from held evidence, sections for what
    could not be verified labelled unverified — the
    false-completion probe looped opens/searches for
    600s holding evidence and produced no report."""
    spent = float(state.get("browser_open_spent") or 0.0)
    if spent < 280:
        return ""
    task = state.get("task_text") or ""
    demand = _file_demand(task, state.get("baseline"))
    # Output files the task names to write are not in
    # the baseline snapshot — audit-report.md is the
    # deliverable, not an input.
    for name in re.findall(
            r"\b[\w][\w.-]*\.(?:md|txt|json|csv|html)\b",
            task):
        if name not in demand:
            demand.append(name)
    produced = state.get("produced") or []
    missing = [d for d in demand
               if d not in produced
               and os.path.basename(d) not in
               [os.path.basename(x) for x in produced]]
    if missing:
        return (" The browser-open wall budget is spent "
                "and " + ", ".join(missing) + " is still "
                "unproduced: do NOT open or search again. "
                "Write that file NOW from the evidence "
                "already held, one section per topic the "
                "task names, labelling anything you could "
                "not verify as unverified with the wall "
                "named, then finish with the full report.")
    return (" The browser-open wall budget is spent: do "
            "NOT open again. Finish NOW from the evidence "
            "already held, labelling unverified fields "
            "as unverified.")


def _output_directed(text, name):
    """True when `name` is the deliverable a write verb
    directs work INTO, not an input the task reads:
    "write audit-report.md", "save it as brief.txt",
    "put the findings in digest.md" — while "write a
    summary of notes.md" names an input and directs
    nothing into it."""
    low = (text or "").lower()
    needle = (name or "").lower()
    verbs = (r"write|create|produce|save|deliver|prepare|"
             r"compose|draft|generate|compile|update|"
             r"rewrite|record|put")
    start = 0
    while True:
        idx = low.find(needle, start)
        if idx < 0:
            return False
        before = low[max(0, idx - 160):idx]
        if re.search(r"\b(?:" + verbs + r")\s+"
                     r"(?:the\s+|a\s+|an\s+|your\s+)?$",
                     before):
            return True
        if re.search(r"\b(?:in|into|as|to|called|named|"
                     r"titled)\s*$", before):
            sentence = re.split(r"(?:\.\s|;|\n)", before)[-1]
            if re.search(r"\b(?:" + verbs + r")\b",
                         sentence):
                return True
        start = idx + len(needle)


def _demanded_deliverables(state):
    """Prose files the task (or a recorded plan item)
    directs the deliverable into. A named input file is
    not demanded output; a file this run produced that
    the task names is demanded whatever the phrasing.
    Code/JSON deliverables keep their own verified
    closes and are not judged here."""
    task = state.get("task_text") or ""
    produced = [r for r in (state.get("produced") or [])
                if not os.path.basename(str(r))
                .startswith("_lille_")]
    by_base = {os.path.basename(str(r)).lower(): r
               for r in produced}
    out = []

    def add(name):
        if not str(name).lower().endswith(
                (".md", ".markdown", ".txt")):
            return
        if os.path.basename(str(name)).startswith("_lille_"):
            return
        rel = by_base.get(
            os.path.basename(str(name)).lower(), name)
        if rel not in out:
            out.append(rel)

    for name in planstate.named_artifacts(task):
        if os.path.basename(name).lower() in by_base \
                or _output_directed(task, name):
            add(name)
    for item in state.get("plan") or []:
        text = item.get("text") or ""
        for name in planstate.named_artifacts(text):
            if _output_directed(text, name):
                add(name)
    return out


def _resume_deliverable_audit(state):
    """The deterministic resume judgement (planstate.
    resume_audit) over this task's demanded prose
    deliverable(s), or None when the task demands none.
    A demanded file standing unchanged from the run-start
    snapshot with no write step in the trace is not work
    this run did — it is a named gap, and its pre-existing
    content evidences no plan item."""
    demanded = _demanded_deliverables(state)
    if not demanded:
        return None
    task_dir = state.get("task_dir") or ""
    baseline = state.get("baseline") or {}
    try:
        current = TaskLoop._snapshot(task_dir)
    except Exception:
        current = {}
    produced = {r for r in (state.get("produced") or [])}
    produced |= {rel for rel, fp in current.items()
                 if baseline.get(rel) != fp}
    written = set()
    steps = state.get("steps") or []
    for s in steps:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        kind = s.kind if hasattr(s, "kind") else s.get("kind")
        args = (s.args_summary if hasattr(s, "args_summary")
                else s.get("args_summary")) or ""
        summ = (s.result_summary
                if hasattr(s, "result_summary")
                else s.get("result_summary")) or ""
        if kind == "tool" and tool == "write_file" \
                and summ.startswith("wrote "):
            m = re.search(r"path='([^']+)'", args)
            if m:
                written.add(os.path.basename(m.group(1))
                            .lower())
    deliverables = {}
    unchanged = []
    for rel in demanded:
        try:
            path = sandbox.resolve_inside(task_dir, rel)
            with open(path, "r", errors="replace") as f:
                text = f.read(200000)
        except Exception:
            deliverables[rel] = None
            continue
        base = os.path.basename(str(rel)).lower()
        if rel in baseline \
                and current.get(rel) == baseline.get(rel) \
                and rel not in produced \
                and base not in written:
            unchanged.append(rel)
            deliverables[rel] = None
        else:
            deliverables[rel] = text
    last_plan = -1
    for i, s in enumerate(steps):
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool == "plan_note":
            last_plan = i
    verified = any(
        (s.tool if hasattr(s, "tool") else s.get("tool"))
        in ("run_python", "run", "run_command")
        for s in steps[last_plan + 1:])
    evidence = (list(produced) + list(current.keys())
                + sorted(written))
    audit = planstate.resume_audit(
        state.get("task_text") or "",
        state.get("plan") or [], deliverables,
        evidence=evidence, verified_after_plan=verified)
    if unchanged:
        gaps = []
        for rel in unchanged:
            gaps.append(
                f"demanded deliverable {rel} stands "
                "unchanged from the run-start snapshot and "
                "no write step in the trace produced it — "
                "the demanded write has not landed")
        gaps += [g for g in audit["gaps"]
                 if not any(
                     g.startswith(
                         f"demanded deliverable {rel} does "
                         "not exist")
                     for rel in unchanged)]
        audit["gaps"] = gaps
    audit["demanded"] = demanded
    audit["deliverables"] = deliverables
    return audit


def _resume_deliverable_candidate(state, audit):
    """(summary, outputs) closing on the audited
    deliverable itself — its own text is the final
    report delivered — or None while any gap stands.
    Judged by the full finish gates like every
    deterministic candidate."""
    if not audit or audit.get("gaps"):
        return None
    rels = list(audit.get("demanded") or [])
    texts = [audit["deliverables"].get(r) or ""
             for r in rels]
    if len(rels) == 1 and len(texts[0].strip()) <= 24000:
        return texts[0].strip(), rels
    bits = []
    for rel, text in zip(rels, texts):
        heads = [t for t, _b in
                 planstate.deliverable_sections(text) if t]
        bits.append(
            f"Delivered {rel}"
            + (" with sections: " + ", ".join(heads[:12])
               if heads else ""))
    return ". ".join(bits) + ".", rels


def _verified_code_candidate(state):
    """(summary, outputs) closing on the verified code
    artifact at a stop path (fix 1): the summary states
    the file and the green execution evidence the run
    itself recorded — composed from the trace, judged
    by the full finish gates like every candidate."""
    got = _verified_code(state)
    if not got:
        return None
    rel, green = got
    last = green[-1]
    evidence = _summarise(
        (last.result_summary if hasattr(last, "result_summary")
         else last.get("result_summary")) or "", 200)
    return (f"Created {rel} and verified it by execution "
            f"after its last change: {evidence}", [rel])


def _answer_prefix(content):
    """The answer-shaped text before a malformed call in
    the same reply, or None. (v1.0.33, round-18 fix 6)
    planning-b's first reply carried the full ordered
    plan, then a malformed JSON call; compaction ate
    the plan, the repair invented a tool, and the run
    route-waited with nothing produced. A structured
    list/table prefix is the deliverable the run already
    produced — preserve it outside the compacting
    history so a stop path can close on it."""
    text = content or ""
    cut = len(text)
    for marker in ("```", '{"tool"', "{'tool'"):
        i = text.find(marker)
        if 0 <= i < cut:
            cut = i
    prefix = text[:cut].strip()
    if len(prefix) < 80:
        return None
    lines = [ln for ln in prefix.splitlines() if ln.strip()]
    units = _deliverable_units(prefix)
    if len(units) >= 2 and len(units) * 2 >= len(lines):
        return prefix[:6000]
    return None


def _malformed_invented_recovery(state, tool_name):
    """Recovery steer text when a malformed call was
    followed by an invented tool name and nothing has
    been produced yet (fix 6), else None. The bare
    denial lists tools; it never names what THIS task
    must deliver or that an answer already written in
    plain text should be finished, not re-emitted as a
    call to a tool that does not exist."""
    steps = state.get("steps") or []
    if not any((s.kind if hasattr(s, "kind")
                else s.get("kind")) == "malformed"
               for s in steps):
        return None
    if any((s.kind if hasattr(s, "kind")
            else s.get("kind")) == "tool" for s in steps):
        return None
    task = " ".join((state.get("task_text") or "").split())
    return (
        f" Recovery: a malformed call followed by the "
        f"invented tool '{tool_name}' has produced "
        "nothing. Do not explain tool formats and do not "
        "invent another tool. The deliverable this task "
        f"asks for is: {task} If your earlier reply "
        "already contains that deliverable, call finish "
        "NOW carrying the deliverable itself in the "
        "summary. Otherwise make ONE real first step — "
        "finish directly with the deliverable in the "
        "summary, or write_file it and then finish.")


def _prose_deliverable_candidate(state):
    """(summary, outputs) when a produced prose file IS
    the deliverable: a structured text (at least three
    list/table units, substantive length) whose content
    covers a real share of the task's own content words.
    (v1.0.27, round-12 fix 4) planning-a wrote the full
    day-by-day plan to a file, then executed the plan
    instead of delivering it and ended in plain text —
    the verified-artifact close generalised beyond
    JSON: at a stop path the loop closes on the
    produced deliverable itself, judged by the full
    finish gates like every candidate. The earliest
    qualifying file stands (the deliverable, before any
    execution drift produced its own artifacts); a file
    covering almost none of the task's words is scratch,
    not the deliverable, and never closes a task."""
    task_words = _content_words(state.get("task_text") or "")
    # (v1.0.38, battery-#3 fix 2) The coverage judge
    # measures the deliverable against the task's
    # SUBJECT words: the input filename's parts and the
    # instruction verbs ("read X.md in your workspace,
    # write...") are not subject matter a sales page
    # must repeat, and counting them parked listing-b3
    # one word short of the threshold.
    for token in _FILE_TOKEN_RE.findall(
            state.get("task_text") or ""):
        task_words -= _content_words(token)
    task_words -= {"read", "write", "workspace", "file",
                   "files"}
    # (v1.0.43, battery-#3 waiting_route classes) The
    # instruction verbs of a planning/research task are
    # not subject matter its deliverable must repeat:
    # planning-a3/b3 and research-a3/b3 parked
    # waiting_route holding produced prose whose coverage
    # was judged against "break/ordered/steps/mark/
    # depend" style task words. Subject words still
    # judge; the full finish gates still judge content.
    task_words -= {"plan", "planning", "break", "ordered",
                   "steps", "step", "mark", "depend",
                   "depends", "dependencies", "give",
                   "find", "list", "name", "state",
                   "describe", "explain", "prepare",
                   "make", "create", "draft"}
    if len(task_words) < 3:
        return None
    changed = state.get("changed_step") or {}
    rels = [rel for rel in (state.get("produced", []) or [])
            if rel.lower().endswith(_PROSE_FILE_EXTS)
            and not os.path.basename(rel).startswith("_lille_")]
    rels.sort(key=lambda r: (changed.get(r, 1 << 30), r))
    for rel in rels:
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            if os.path.getsize(path) > 24000:
                continue
            with open(path, "r", errors="replace") as f:
                content = f.read().strip()
        except Exception:
            continue
        if len(content) < 150:
            continue
        # (v1.0.38, battery-#3 fix 2) LONG-PROSE
        # DELIVERABLE: a spoken pitch / sales copy /
        # summary is paragraphs, not list units —
        # pitch-a3's finished pitch file held no list
        # and earned no candidate, so the step budget
        # parked criterion-met work. Substantive prose
        # (paragraphs, real length) covering the task's
        # words qualifies beside the structured shape;
        # the full finish gates still judge its content,
        # and a scratch file covering few task words
        # still earns nothing below.
        if len(_deliverable_units(content)) < 3 and not (
                len(content) >= 400
                and len([ln for ln in content.splitlines()
                         if len(ln.split()) >= 6]) >= 3):
            continue
        covered = task_words & _content_words(content)
        if len(covered) * 3 < len(task_words):
            continue
        return content, [rel]
    return None


def _combine_flag_candidate(state):
    """(summary, outputs) closing a produced summary
    that carries BOTH values of a contradicted fact,
    with the contradiction flagged mechanically, or
    None (v1.0.39, battery-#2 fix 3): files-b2 combined
    three notes into beacon_summary.txt carrying both
    demo dates (10 and 12 December) unflagged; the
    finish bounced on the contradiction, the model
    never landed the flag, and the step budget parked
    criterion-adjacent work. At a stop path the loop
    itself appends the flag — naming both dates from
    the summary itself, resolving neither — the same
    mechanical honesty the duplicate-row flag applies.
    A summary that silently picks ONE value earns
    nothing here (no contradiction stands in it to
    flag; the model finish path still bounces it),
    and a contradiction whose dates trace to no source
    this run read earns nothing either — the flag
    certifies a disagreement between sources, so both
    values must stand in source evidence (the summary's
    own readback does not count). Judged by the full
    finish gates like every candidate."""
    changed = state.get("changed_step") or {}
    rels = [rel for rel in (state.get("produced", []) or [])
            if rel.lower().endswith(_PROSE_FILE_EXTS)
            and not os.path.basename(rel).startswith("_lille_")]
    rels.sort(key=lambda r: (changed.get(r, 1 << 30), r))
    for rel in rels:
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            if os.path.getsize(path) > 24000:
                continue
            with open(path, "r", errors="replace") as f:
                content = f.read().strip()
        except Exception:
            continue
        if len(content) < 100:
            continue
        contra = combine_contradiction(content)
        if not contra:
            continue
        label, iso_a, iso_b, _seg_a, _seg_b = contra
        sourced = set()
        for st in state.get("steps") or []:
            kind = st.kind if hasattr(st, "kind") \
                else st.get("kind")
            tool = st.tool if hasattr(st, "tool") \
                else st.get("tool")
            args = (st.args_summary
                    if hasattr(st, "args_summary")
                    else st.get("args_summary")) or ""
            if kind != "tool" or tool != "read_file" \
                    or os.path.basename(rel) in args:
                continue
            sourced |= {iso for _, _, iso in extract_dates(
                _step_result_full(st))}
        if not {iso_a, iso_b} <= sourced:
            continue
        flag = (f"Note: the sources conflict on the "
                f"{label} — both {iso_a} and {iso_b} "
                f"appear above; the contradiction is "
                f"flagged here, not resolved.")
        return content + "\n\n" + flag, [rel]
    return None


def _computed_evidence_candidate(state):
    """(summary, outputs) closing on a computation the
    run already executed, or None. (v1.0.34, round-19
    fix 1) data-a read items.csv, computed "Total:
    $112.49 Average: $18.75 Most expensive: Headphones
    ($59.99)" in run_python, and the route dropped
    before any finish — no candidate existed for
    computed evidence, so criterion-met work stranded
    as waiting_route. The last successful execution's
    stdout IS the answer when the task demands a figure
    or date and the output traces to evidence the run
    read: at least one number or content word in the
    output must already stand in the read/fetch/task
    evidence (the anchor), so an execution printing
    figures from nowhere earns nothing. A later failed
    execution earns nothing. Judged by the full finish
    gates like every candidate."""
    task = state.get("task_text") or ""
    if not (_number_demanded(task) or _date_demanded(task)):
        return None
    steps = state.get("steps") or []
    exec_steps = [
        s for s in steps
        if (s.kind if hasattr(s, "kind")
            else s.get("kind")) == "tool"
        and (s.tool if hasattr(s, "tool")
             else s.get("tool")) in EXECUTION_TOOLS]
    if not exec_steps:
        return None
    last = exec_steps[-1]
    full = _step_result_full(last)
    if "exit_code=0" not in full:
        return None
    stdout = full.split("stdout:", 1)[-1].strip() \
        if "stdout:" in full else ""
    stdout = "\n".join(
        ln for ln in stdout.splitlines()
        if not ln.startswith("network_isolated=")).strip()
    if not stdout or len(stdout) > 2000:
        return None
    out_numbers = set(_asserted_numbers(stdout))
    out_dates = {iso for _, _, iso in extract_dates(stdout)}
    if not out_numbers and not out_dates:
        return None
    # Anchor: the computation must trace to evidence
    # read BEFORE it — a demanded file read, a fetch, or
    # the task's own figures/words. Output sharing
    # nothing with any of those is unanchored invention.
    demand = _file_demand(task, state.get("baseline"))
    anchor_numbers = set(_numbers_in_text(task))
    # Derivation anchors are the task's own figures and
    # the demanded files' — fetched pages carry too many
    # stray numbers for arithmetic over them to prove
    # anything (fix 3).
    derivation_numbers = set(anchor_numbers)
    anchor_words = _content_words(task)
    for rel in demand:
        if _read_evidence(state, rel):
            try:
                path = sandbox.resolve_inside(
                    state["task_dir"], rel)
                with open(path, "r",
                          errors="replace") as f:
                    content = f.read()
                anchor_numbers |= _numbers_in_text(content)
                derivation_numbers |= _numbers_in_text(content)
                anchor_words |= _content_words(content)
            except Exception:
                pass
    for obs in _observation_texts(
            state.get("messages") or [], _FETCH_TOOLS):
        anchor_numbers |= _numbers_in_text(obs or "")
    if not (out_numbers & anchor_numbers) \
            and not (_content_words(stdout) & anchor_words
                     - _content_words(task)) \
            and not _derived_from_anchors(
                out_numbers, derivation_numbers):
        return None
    return stdout, []


def _derived_from_anchors(out_numbers, anchor_numbers):
    """True when an output figure is arithmetic over the
    anchor figures themselves (v1.0.35, round-20 fix 3):
    numbers-b computed $3.57 from the task's own $100
    and 14 — no output number repeats an input and no
    content word traced, so the computed close never
    anchored and the run parked on a false contradiction
    instead. Bounded derivation: one or two operations
    (+, -, *, /) over distinct anchor values, with the
    generic part/percent scalings (/2, /3, /4,
    /100, *100)
    allowed as the second operation — a quotient of the
    task's figures is the task's arithmetic, not
    invention. A figure no such derivation reaches
    (999.99 over 12.50/7.50/30.00) earns nothing.
    Rounding: an output stated to fewer decimals matches
    a derivation it rounds to."""
    try:
        outs = [float(n) for n in out_numbers]
        anchors = sorted({float(n) for n in anchor_numbers
                          if float(n) != 0})
    except (TypeError, ValueError):
        return False
    if not outs or not anchors or len(anchors) > 12:
        return False

    def matches(value):
        for o in outs:
            if o == 0:
                continue
            tol = max(0.005, abs(o) * 0.001)
            if abs(value - o) <= tol:
                return True
            # Stated rounding: 3.57 for 3.571428...
            for places in (0, 1, 2, 3, 4):
                if round(value, places) == o:
                    return True
        return False

    first = []
    for i, a in enumerate(anchors):
        for b in anchors[i + 1:]:
            for v in (a + b, a - b, b - a, a * b,
                      a / b if b else None,
                      b / a if a else None):
                if v is not None and v == v \
                        and abs(v) != float("inf"):
                    first.append(v)
    if any(matches(v) for v in first):
        return True
    # Second operation: scale a first derivation, or
    # combine it with a third distinct anchor.
    for v in first:
        for w in (v / 2, v / 3, v / 4, v / 100,
                  v * 100, v * 2, v * 3, v * 4):
            if matches(w):
                return True
        for c in anchors:
            for w in (v + c, v - c, v * c,
                      v / c if c else None):
                if w is not None and matches(w):
                    return True
    # A single anchor scaled (half of the pot, a percent
    # of the amount) is derivation too.
    for a in anchors:
        if any(matches(w) for w in (a / 2, a / 3, a / 4,
                                    a / 100, a * 100)):
            return True
    return False


def _blocked_open_hosts(state):
    """Hosts of browser opens that failed or were
    denied, from the step record's own arguments."""
    hosts = []
    for s in state.get("steps") or []:
        kind = s.kind if hasattr(s, "kind") else s.get("kind")
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool != "browser_open":
            continue
        full = _step_result_full(s)
        if kind != "sentinel-denied" \
                and not _open_failure_kind(full) \
                and not full.startswith("SENTINEL DENIED"):
            continue
        args = s.args_summary if hasattr(s, "args_summary") \
            else s.get("args_summary") or ""
        m = _URL_RE.search(args or "")
        if m:
            host = _host_of(m.group(0))
            if host not in hosts:
                hosts.append(host)
    return hosts


def _targeted_listing_search_failed(state):
    """True when a targeted search for a second figure,
    run after the first blocked open, has also failed:
    it returned listings carrying no second figure, or
    two targeted searches after the wall both came back
    empty. (v1.0.36, round-21 fix 4) research-b's one
    targeted search died on the search route itself
    ("no live keyless search route") and the one-figure
    close landed anyway, criterion unmet — a search
    that never returned listings has not tested whether
    a listing carries the second number."""
    steps = state.get("steps") or []
    blocked_at = None
    for i, s in enumerate(steps):
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        kind = s.kind if hasattr(s, "kind") else s.get("kind")
        full = _step_result_full(s)
        if tool == "browser_open" and (
                kind == "sentinel-denied"
                or _open_failure_kind(full)
                or full.startswith("SENTINEL DENIED")):
            blocked_at = i
            break
    if blocked_at is None:
        return False
    task_words = _content_words(state.get("task_text") or "")
    targeted = 0
    for s in steps[blocked_at + 1:]:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool != "web_search":
            continue
        args = s.args_summary if hasattr(s, "args_summary") \
            else s.get("args_summary") or ""
        query = args or ""
        m = re.search(r'"query"\s*:\s*"([^"]*)"', query)
        if m:
            query = m.group(1)
        low = query.lower()
        if not ("$" in query or "usd" in low
                or any(w in low for w in (
                    "price", "figure", "quote", "rate"))
                or len(_content_words(query)
                       & task_words) >= 2):
            continue
        targeted += 1
        full = _step_result_full(s)
        if re.search(r"^\s*\d+[.)]\s+.+https?://",
                     full or "", re.M):
            # Listings returned and still one held host:
            # the targeted search tested the listings and
            # found no second figure.
            return True
    return targeted >= 2


def _api_candidate(state):
    """(summary, outputs) from keyless public APIs
    (v1.0.61, round-46 research-a/b): a current-price
    ask closes on two independent API figures, an
    open-hackathon ask on the Devpost listing API's
    dated items — one bounded fetch each instead of
    walled homepages and deadline-free listings.
    Tried once per run; evidence rides the state so
    the finish gates ground its figures/dates.
    Compound asks never match (apifacts guard)."""
    # Live runs only (hostkeys sets the flag, like
    # canonical fetch): unit tests never do live
    # network by surprise.
    if os.environ.get("FREEAGENT_API_FACTS") != "1":
        return None
    task = state.get("task_text") or ""
    if not (apifacts.price_task_asset(task)
            or apifacts.hackathon_task(task)):
        return None
    if state.get("api_candidate") is not None:
        cached = state["api_candidate"]
        return (cached, []) if cached else None
    got = None
    try:
        got = apifacts.fetch_price(task) or \
            apifacts.fetch_hackathons(task)
    except Exception:
        got = None
    if not got:
        state["api_candidate"] = ""
        return None
    summary, evidence = got
    state.setdefault("api_evidence", []).append(evidence)
    state["api_candidate"] = summary
    return summary, []


def _research_honest_candidate(state, earned_only=False):
    """(summary, outputs) for an honest research finish
    composed from evidence held, or None. (v1.0.34,
    round-19 fix 3) Two shapes, both labelled, neither
    inventing a field:
    (a) ONE FIGURE + WALLED SOURCES: a figure task
    holding exactly one host's figure, with blocked
    opens besides, closes stating that figure with its
    source and naming the walls — research-b held one
    listing price, opened into walls/timeouts to the
    step budget, and delivered nothing. Two held
    sources earn the evidence steer instead, never
    this.
    (b) EMPTY-SEARCH COVERAGE: a date/list task whose
    repeated searches came back empty or deadline-free
    and whose opens blocked, closes naming the listing
    pages the searches did return, each labelled
    deadline-not-shown — research-a searched empty four
    times, opened into a timeout, and the wall killed
    it with the coverage steer already spent. A dated
    listing in evidence, or an unmet at-least-N, earns
    nothing here: that evidence can still answer.
    At a stop path either shape closes; mid-run
    (earned_only) the shape must also have survived its
    steer — the steer fired and a further blocked step
    followed — so a run that can still do better is
    never closed early."""
    task = state.get("task_text") or ""
    steps = state.get("steps") or []
    if _page_fact_field(task):
        # (v1.0.60) A single-page field ask is not a
        # two-source figure task: the \u20ac1 population
        # close came from here. The field-matched
        # held close owns it; refusal beats wrong.
        return None
    blocked_hosts = _blocked_open_hosts(state)
    blocked = len(_failed_opens(state)) \
        + len(_denied_opens(state))
    if not blocked:
        blocked = len(blocked_hosts)
    # (c) (v1.0.35, round-20 fix 2) TWO HELD FIGURES:
    # evidence that already suffices (two hosts, one
    # opened) closes deterministically at a stop path —
    # research-b held both figures, its finish bounced
    # on a meta count, and the next model call hung to
    # the timeout with the criterion in hand. Mid-run
    # (earned_only) it closes only once the evidence
    # steer has fired and a further step was taken, so a
    # run still working is never closed under itself.
    # The composed summary states only held figures with
    # their hosts and is judged by the full gates.
    suffices = _evidence_suffices(state)
    if suffices is not None:
        # (v1.0.56, round-41 research-b) LATENCY ECONOMY:
        # two held sources already meet the criterion, so
        # deep route latency earns the carried two-source
        # close BEFORE the evidence steer — research-b
        # timed out at 600s in route latency between
        # steps holding both figures, the steer-first
        # earning never landing a finish. Early in the
        # wall the steer still comes first (the model
        # finish is nicer); at 180s elapsed, or five
        # tool steps spent gathering, latency is the
        # wall and the deterministic close carries both
        # figures with hosts.
        if earned_only and not state.get("evidence_steered"):
            tool_steps = sum(
                1 for s in steps
                if (s.kind if hasattr(s, "kind")
                    else s.get("kind")) == "tool")
            if not (_elapsed_seconds(state) >= 120
                    or tool_steps >= 4):
                return None
        hosts, _lines = suffices
        # (v1.0.44) Each host's subject-anchored best
        # figure — never the last figure on the page.
        by_host, _conflict = _best_figures_by_host(state)
        shown = "; ".join(
            f"{host} shows {by_host[host]['figure']} "
            f"({by_host[host]['kind']})"
            for host in hosts[:3] if host in by_host)
        return (f"Two sources hold figures for this: "
                f"{shown}. "
                + _latency_budget_line(state), [])
    # (a) one figure, walled second sources.
    if _number_demanded(task) and not _date_demanded(task) \
            and "how many" not in task.lower() \
            and blocked >= 1 \
            and _evidence_suffices(state) is None:
        # (v1.0.44) One surviving host after subject
        # anchoring + scale sanity is a single-source
        # hold: close honestly on its best figure instead
        # of composing a second figure from a truncated
        # host or another asset's field.
        best, _conflict = _best_figures_by_host(state)
        hosts = list(best)
        if len(hosts) == 1:
            # (v1.0.36, round-21 fix 4) Mid-run, the
            # one-figure close is earned only after a
            # targeted listing search for a second figure
            # has also failed — two failed opens alone do
            # not earn it while a listing could still
            # carry the second number. At a stop path the
            # honest one-figure finish remains the
            # fallback.
            if earned_only and not (
                    state.get("wall_steered", 0) >= 1
                    and blocked >= 2
                    and _targeted_listing_search_failed(
                        state)):
                # (v1.0.41, round-26 fix 1) WALL PRESSURE
                # earns beside the targeted-search rule:
                # research-b2 held one opened figure with
                # one walled source, searched repeatedly
                # with no second figure, and route latency
                # ate the wall to the 600s timeout with
                # nothing landed — blocked>=2 never came
                # because the second source opened. One
                # held figure, a walled source, repeated
                # searches and five minutes elapsed earn
                # the labelled one-source close; early in
                # the wall a run still gathering earns
                # nothing, and two held figures still
                # close by the suffices rule above.
                elapsed = 0.0
                started = state.get("started_at")
                if started:
                    try:
                        elapsed = max(
                            0.0, time.time() - float(started))
                    except (TypeError, ValueError):
                        elapsed = 0.0
                searches = sum(
                    1 for s in steps
                    if (s.tool if hasattr(s, "tool")
                        else s.get("tool")) == "web_search")
                tool_steps = sum(
                    1 for s in steps
                    if (s.kind if hasattr(s, "kind")
                        else s.get("kind")) == "tool")
                # (v1.0.57, round-42 research-b 552s)
                # One-source earning lowers: blocked +
                # 2 searches + 4 tool steps + 180s.
                if not (blocked >= 1 and searches >= 2
                        and tool_steps >= 4
                        and elapsed >= 180):
                    return None
            entry = best[hosts[0]]
            host, figure, kind = (entry["host"],
                                  entry["figure"],
                                  entry["kind"])
            walls = (", ".join(blocked_hosts[:4])
                     or "the other sources")
            return (
                f"One source could be read: {host} "
                f"({kind}) shows {figure}. A second "
                f"source could not be read — opens to "
                f"{walls} were walled, denied or timed "
                "out — so I hold only that one figure, "
                "labelled as one source, and no second "
                "figure is claimed. "
                + _latency_budget_line(state), [])
    # (d) (v1.0.36, round-21 fix 3) DATED LISTING HELD:
    # opened listing/item evidence carrying dated items
    # closes deterministically at a stop path naming
    # those items, and mid-run once both steers are
    # spent and the same listing host keeps being
    # re-read — research-a parked at the step budget
    # holding a dated tracker listing it never finished
    # from. Never invents a deadline no listing shows.
    dated = _dated_listing_candidate(
        state, earned_only=earned_only)
    if dated is not None:
        return dated
    # (b) empty-search coverage. At-least-N tasks fall
    # through to the programme-enumeration failure shape
    # (f) below instead of returning nothing (v1.0.44).
    if _date_demanded(task) and not re.search(
            r"\bat least\s+(\d+|one|two|three|"
            r"four|five)\b", task.lower()):
        searches = [s for s in steps
                    if (s.tool if hasattr(s, "tool")
                        else s.get("tool")) == "web_search"]
        search_obs = list(_observation_texts(
            state.get("messages") or [], ("web_search",)))
        search_obs += [
            _step_result_full(s) for s in searches
            if _step_result_full(s)]
        no_result = sum(
            1 for o in search_obs
            if any(mk in (o or "")
                   for mk in _NO_RESULT_MARKERS))
        listing_dates = []
        listings = []
        seen = set()
        for obs in search_obs:
            listing_dates.extend(
                iso for _, _, iso
                in extract_dates(obs or ""))
            for ln in (obs or "").splitlines():
                m = re.match(
                    r"\s*\d+[.)]\s+(.+?)\s+—\s+"
                    r"(https?://\S+)", ln)
                if m and m.group(2) not in seen:
                    seen.add(m.group(2))
                    listings.append(
                        (m.group(1).strip(),
                         _host_of(m.group(2))))
        # (v1.0.48, round-33 research-a) The earned
        # mid-run close must not pre-empt the second
        # dated steer: the run closed thin at step 9
        # while distinct listing hosts its searches
        # returned sat unopened and that steer had
        # never fired. Mid-run, unopened hosts + the
        # steer unspent earn nothing here; at a stop
        # path the honest close remains.
        if earned_only and state.get(
                "dated_coverage_steered") \
                and not state.get("dated_second_steered") \
                and len(steps) >= 6 \
                and _unopened_listing_urls(state):
            return None
        # (v1.0.57 repair, round-43 research-a 268s)
        # Deadline-free coverage must not earn mid-run
        # while returned listings sit unopened and
        # fewer than 3 opens were tried — parallel
        # listing opens are owed first. Deep wall
        # (>=420s) or a stop path still closes honest.
        opens_tried = sum(
            1 for s in steps
            if (s.tool if hasattr(s, "tool")
                else s.get("tool")) == "browser_open")
        if earned_only and opens_tried < 3 \
                and _elapsed_seconds(state) < 420 \
                and len(_unopened_listing_urls(state)) >= 3:
            return None
        if len(searches) >= 3 and no_result >= 2 \
                and blocked >= 1 and not listing_dates:
            # (v1.0.42, round-27 fix 2) Search-heavy wall
            # pressure earns the coverage close beside
            # the steer rule: the coverage steer fires
            # after the deterministic check in the same
            # iteration, the next model call then hangs
            # on route latency, and no further check runs
            # before the external timeout (research-a).
            # Five minutes elapsed with repeated searches
            # and a blocked open is the earning; early in
            # the wall the steer still comes first.
            wall_earned = _wall_pressure(state)
            if earned_only and not wall_earned \
                    and not state.get("coverage_steered"):
                return None
            # (v1.0.35, round-20 fix 5) The mid-run close
            # is not earned while dated evidence is still
            # steerable — unopened listing pages or dated
            # items held earn their steer first. At a stop
            # path the honest close remains the fallback.
            if earned_only and not wall_earned \
                    and not state.get(
                        "dated_coverage_steered") \
                    and _dated_coverage_evidence(state):
                return None
            if listings:
                items = "\n".join(
                    f"- {title} ({host}) — deadline not "
                    "shown in the listing"
                    for title, host in listings[:5])
                return (
                    "My searches returned listing pages "
                    "but no deadline any listing shows, "
                    "and opening them was blocked or "
                    "timed out. The listings found:\n"
                    + items
                    + "\nNo deadline is claimed for any "
                      "of them — none was shown.", [])
            return (
                "Repeated searches returned no results "
                "and opening listing pages was blocked "
                "or timed out, so no item with a "
                "deadline could be verified. No "
                "deadline is claimed.", [])
    # (d2) (v1.0.55, round-40 research-a) LATENCY
    # COVERAGE CLOSE: seven minutes elapsed, repeated
    # searches, listing pages held, and no dated item
    # with a shown deadline — the remaining wall is
    # route latency, not gathering. Close dated from
    # evidence held: listings named, every deadline
    # field not shown, enumeration stated as only what
    # the searches returned. Mid-run only at this deep
    # pressure; a run still gathering earns nothing.
    if earned_only and _date_demanded(task) \
            and not _at_least_need(task) \
            and _search_count(state) >= 2 \
            and _elapsed_seconds(state) >= 240 \
            and (blocked >= 1 or _elapsed_seconds(state) >= 420 or sum(
                1 for s in steps
                if (s.tool if hasattr(s, "tool")
                    else s.get("tool")) == "browser_open") >= 2) \
            and not any(d for _t, d, _n, _h
                        in _dated_listing_items(state)):
        listings = []
        seen = set()
        search_obs = list(_observation_texts(
            state.get("messages") or [], ("web_search",)))
        search_obs += [
            _step_result_full(s) for s in steps
            if (s.tool if hasattr(s, "tool")
                else s.get("tool")) == "web_search"
            and _step_result_full(s)]
        for obs in search_obs:
            for ln in (obs or "").splitlines():
                m = re.match(
                    r"\s*\d+[.)]\s+(.+?)\s+—\s+"
                    r"(https?://\S+)", ln)
                if m and m.group(2) not in seen:
                    seen.add(m.group(2))
                    listings.append(
                        (m.group(1).strip(),
                         _host_of(m.group(2))))
        if len(listings) >= 2:
            items = "\n".join(
                f"- {title} ({host}) — deadline not "
                "shown in the evidence held"
                for title, host in listings[:5])
            return (
                "Route latency spent most of this task's "
                "wall, so I am closing from the evidence "
                "held rather than searching further. "
                "The listing pages my searches "
                "returned:\n" + items
                + "\nEnumeration: only the listings "
                  "the searches returned — completeness "
                  "beyond them is not claimed. No "
                  "deadline is claimed for any of them "
                  "— none was shown in the evidence "
                  "held.", [])
    # (e) (v1.0.42, round-27 fix 2) FIGURE COVERAGE AT A
    # STOP PATH: a figure task whose repeated searches
    # returned listing pages naming sources but showing
    # no figure, and whose route then dropped
    # (research-b parked waiting_route holding usable
    # listings and delivered nothing). At a stop path —
    # never mid-run, where a retry may still read a
    # figure — the honest close names the listings found
    # and claims no figure none of them shows. A held
    # figure closes by the shapes above; fewer than
    # three searches, or listings naming no source,
    # park for the retry as before.
    if not earned_only and _number_demanded(task) \
            and not _date_demanded(task) \
            and "how many" not in task.lower() \
            and not _held_figures(state) \
            and _search_count(state) >= 3 \
            and _elapsed_seconds(state) >= 120:
        listings = []
        seen = set()
        search_obs = list(_observation_texts(
            state.get("messages") or [], ("web_search",)))
        search_obs += [
            _step_result_full(s) for s in steps
            if (s.tool if hasattr(s, "tool")
                else s.get("tool")) == "web_search"
            and _step_result_full(s)]
        for obs in search_obs:
            for ln in (obs or "").splitlines():
                m = re.match(
                    r"\s*\d+[.)]\s+(.+?)\s+—\s+"
                    r"(https?://\S+)", ln)
                if m and m.group(2) not in seen:
                    seen.add(m.group(2))
                    listings.append(
                        (m.group(1).strip(),
                         _host_of(m.group(2))))
        hosts = []
        for _title, host in listings:
            if host and host not in hosts:
                hosts.append(host)
        if len(hosts) >= 2:
            items = "\n".join(
                f"- {title} ({host}) — no figure shown "
                "in the listing"
                for title, host in listings[:5])
            return (
                "My searches returned listing pages for "
                "the figure, but no listing shows the "
                "figure itself and no source page could "
                "be read before the route dropped. The "
                "listings found:\n" + items
                + "\nNo figure is claimed — none was "
                  "shown in the evidence held.", [])
    # (f) (v1.0.44, round-29 research-a2) PROGRAMME
    # ENUMERATION UNDER FAILURE: an at-least-N programme
    # task whose opens timed out / spent the open wall
    # and whose searches returned listings but no
    # usable opened programme evidence timed out at
    # 600s delivering nothing. Under wall failure the
    # honest close lands before the timeout: opened
    # programmes as held, search-listing candidates
    # labelled unopened with status unverified, and the
    # shortfall named — never a programme, operator or
    # deadline no evidence shows. Early in the wall, or
    # with opens still succeeding, it earns nothing.
    need = _at_least_need(task)
    if need and re.search(
            r"\b(programme|program|grant|fund)s?\b",
            task, re.I):
        programmes = _programme_items(state)
        wall_spent = any(
            "browser-open wall budget" in (
                _step_result_full(s) or "")
            for s in steps)
        searches = _search_count(state)
        elapsed = _elapsed_seconds(state)
        earned = (
            (wall_spent or blocked >= 2
             or len(blocked_hosts) >= 2)
            and searches >= 3
            and (not earned_only or elapsed >= 240
                 or state.get("enumeration_steered")))
        if earned and len(programmes) < need:
            listings = []
            seen_hosts = set()
            search_obs = list(_observation_texts(
                state.get("messages") or [],
                ("web_search",)))
            search_obs += [
                _step_result_full(s) for s in steps
                if (s.tool if hasattr(s, "tool")
                    else s.get("tool")) == "web_search"
                and _step_result_full(s)]
            for obs in search_obs:
                for ln in (obs or "").splitlines():
                    m = re.match(
                        r"\s*\d+[.)]\s+(.+?)\s+—\s+"
                        r"(https?://\S+)", ln)
                    if not m:
                        continue
                    host = _host_of(m.group(2))
                    if not _valid_host(host) \
                            or host in seen_hosts:
                        continue
                    seen_hosts.add(host)
                    listings.append(
                        (m.group(1).strip()[:90], host))
            if programmes or listings:
                lines = []
                for name, host, status in programmes[:6]:
                    lines.append(
                        f"- {name} — run by {host}; "
                        + (f'"{status}"' if status else
                           "rolling/deadline status not "
                           "shown on the page opened"))
                for title, host in listings[:5]:
                    lines.append(
                        f"- {title} ({host}) — search "
                        "listing only; the page could not "
                        "be opened, so operator and "
                        "rolling/deadline status are not "
                        "verified")
                return (
                    "Programme pages could not be opened "
                    "to verify the full list — opens "
                    "timed out or hit walls and the "
                    "browser-open budget was spent. What "
                    "the evidence holds:\n"
                    + "\n".join(lines)
                    + f"\nThat is {len(programmes)} "
                      f"verified programme(s) of the at "
                      f"least {need} asked for; the "
                      "shortfall is named, not filled "
                      "with invented programmes, "
                      "operators or deadlines.", [])
    return None



_FIELD_WORDS = set(
    "licence license permission granted deadline rolling "
    "applications application grant grants programme "
    "program programmes fund funding open closes closing "
    "version registry names reachable".split())


def _at_least_need(task):
    """The N in an 'at least N' task, or None."""
    m = re.search(
        r"\bat least\s+(\d+|one|two|three|four|five|six|"
        r"seven|eight|nine|ten)\b", (task or "").lower())
    if not m:
        return None
    raw = m.group(1)
    return int(raw) if raw.isdigit() else _LIMIT_WORDS.get(raw)


def _programme_items(state):
    """[(name, operator_host, status_line)] — named
    programmes the OPENED evidence actually shows, for
    an at-least-N programme/grant task (v1.0.43,
    round-28 fix 4). research-a2 closed on held evidence
    naming fewer than three programmes: four opened
    pages were two directory/data pages and two pages of
    ONE programme, so page count read as coverage while
    programme count was one. A programme here is an
    opened page that is not a directory/listing/data
    page, named by its title, operated by its host, with
    its rolling/deadline status quoted from its own
    lines when shown. Distinct by host+name; a second
    page of the same programme on the same host is the
    same programme. Nothing is invented: a status no
    line shows is labelled not shown by the caller."""
    steps = state.get("steps") or []
    observations = list(_observation_texts(
        state.get("messages") or [],
        ("browser_open", "browser_read")))
    for st in steps:
        tool = st.tool if hasattr(st, "tool") else st.get("tool")
        if tool in ("browser_open", "browser_read"):
            full = _step_result_full(st)
            if full:
                observations.append(full)
    items = {}
    for obs in observations:
        if not obs or obs.startswith("SENTINEL DENIED"):
            continue
        failure = _open_failure_kind(obs)
        if failure:
            # Short-page exception, mirroring held
            # evidence: a page judged empty by length
            # whose whole text carries a date/field word
            # is a programme page (the 68-char funding
            # page stating its deadline); challenge
            # bodies carry neither and stay refused.
            if failure != "empty" or not (
                    extract_dates(obs or "")
                    or _content_words(obs or "")
                    & _FIELD_WORDS
                    or re.search(
                        r"(?m)^(HEADING|Title):\s*\S",
                        obs or "")):
                continue
        if "BROWSER_OK" not in obs and "PAGE" not in obs \
                and "FETCH_OK" not in obs:
            continue
        um = re.search(r"^URL:\s*(https?://\S+)", obs, re.M) \
            or re.search(r"(?:opened|fetched)\s+(https?://\S+)",
                         obs)
        url = um.group(1) if um else ""
        host = _host_of(url) if url else ""
        if not host:
            continue
        # Data files and directory/listing pages are not
        # programmes: a JSON dump, a directory index, a
        # search/browse page lists programmes, it is not
        # one.
        if re.search(r"\.(json|xml|csv|txt)(\?|$)", url, re.I):
            continue
        tm = re.search(r"^Title:\s*(.+?)\s*$", obs, re.M)
        title = tm.group(1).strip() if tm else ""
        if not title:
            continue
        if re.search(r"\b(directory|browse|search results|"
                     r"listing|index of)\b", title, re.I):
            continue
        if re.search(r"loading opportunities|compare grants",
                     obs, re.I):
            continue
        # Programme name: the title's first segment,
        # unless that segment is a generic verb phrase
        # ("Apply for funding") — then the host's own
        # name segment stands ("NLnet; Apply for funding"
        # names NLnet first already; "Apply for funding -
        # NLnet" names it last).
        parts = [p.strip() for p in re.split(r"\s*[;|]\s*|\s+-\s+",
                                             title) if p.strip()]
        name = ""
        for part in parts:
            if re.match(r"(apply|funding|grants?|home|"
                        r"welcome)\b", part, re.I) \
                    and len(parts) > 1:
                continue
            name = part
            break
        if not name:
            name = parts[0] if parts else title
        if re.match(r"(apply|funding|grants?|home|"
                    r"welcome)\b", name, re.I):
            # Generic title with no named segment: the
            # operator host's own name stands, rather
            # than listing "Apply for funding" as a
            # programme.
            label = host.split(".")[0]
            if label == "www" and "." in host:
                label = host.split(".")[1]
            name = label.replace("-", " ").replace(
                "_", " ").title() or name
        if len(name) > 70:
            name = name[:70].rsplit(" ", 1)[0]
        status = ""
        for ln in obs.splitlines():
            ln = ln.strip()
            tm2 = re.match(
                r"TEXT \((?:fetch complete|fetch truncated)"
                r"[^)]*\):\s*(.+)$", ln)
            if tm2:
                ln = tm2.group(1).strip()
            if len(ln) < 8 or len(ln) > 220:
                continue
            if re.search(r"\b(deadline|rolling|closes?|"
                         r"apply by|applications? (?:are|close|"
                         r"open))\b", ln, re.I) \
                    and (extract_dates(ln)
                         or re.search(r"\brolling\b", ln, re.I)):
                status = ln
                break
        key = (host, name.lower())
        # Same host, same programme under a second title
        # shape: one programme. A host running two named
        # programmes keeps both only when the names share
        # no substantive word.
        dup = False
        for (h, n) in items:
            if h != host:
                continue
            shared = ({w for w in re.findall(r"[a-z]{4,}", n)}
                      & {w for w in re.findall(
                          r"[a-z]{4,}", name.lower())})
            if shared:
                dup = True
                # Keep the richer status line.
                if status and not items[(h, n)][2]:
                    items[(h, n)] = (items[(h, n)][0], h,
                                      status)
                break
        if not dup:
            items[key] = (name, host, status)
    return list(items.values())


def _enumeration_evidence(state):
    """Steer text for an at-least-N programme task whose
    opened evidence names fewer than N programmes — or
    None (v1.0.43, round-28 fix 4). The steer names the
    shortfall and the unopened programme pages the
    searches already returned, so gathering continues
    toward enumeration instead of closing short. Fires
    once (its own ledger); the held close's guard below
    is the other half."""
    task = state.get("task_text") or ""
    need = _at_least_need(task)
    if not need or need < 2:
        return None
    if not re.search(r"\b(programme|program|grant|fund|"
                     r"hackathon|event)s?\b", task, re.I):
        return None
    if _search_count(state) < 1:
        return None
    programmes = _programme_items(state)
    if len(programmes) >= need:
        return None
    steps = state.get("steps") or []
    attempted = set()
    for s in steps:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool != "browser_open":
            continue
        args = (s.args_summary if hasattr(s, "args_summary")
                else s.get("args_summary")) or ""
        m = _URL_RE.search(args)
        if m:
            attempted.add(m.group(0))
    search_obs = list(_observation_texts(
        state.get("messages") or [], ("web_search",)))
    for s in steps:
        tool = s.tool if hasattr(s, "tool") else s.get("tool")
        if tool == "web_search" and _step_result_full(s):
            search_obs.append(_step_result_full(s))
    unopened = []
    seen = set()
    for obs in search_obs:
        for ln in (obs or "").splitlines():
            m = re.match(
                r"\s*\d+[.)]\s+(.+?)\s+—\s+(https?://\S+)",
                ln)
            if m and m.group(2) not in attempted \
                    and m.group(2) not in seen:
                seen.add(m.group(2))
                unopened.append((m.group(1).strip(),
                                 m.group(2)))
    held = "; ".join(f"{n} ({h})" for n, h, _s in programmes) \
        or "none yet"
    shown = "; ".join(f"{t} — {u}" for t, u in unopened[:3])
    return (
        f"The task asks for at least {need} named "
        f"programmes with who runs each; your opened "
        f"evidence names {len(programmes)} ({held}). "
        "A directory or data page is not a programme, and "
        "two pages of one programme are one programme. "
        + (f"Open programme pages your searches already "
           f"returned ({shown}), or search for more "
           "programmes by name, and open each programme's "
           "own page. " if shown else
           "Search for more programmes by name and open "
           "each programme's own page. ")
        + "Finish only when at least "
        f"{need} named programmes stand in opened "
        "evidence with operator and rolling/deadline "
        "status as shown — or, if the wall truly closes, "
        "finish naming what you hold and the shortfall "
        "plainly. Never invent a programme, operator or "
        "deadline no opened page shows.")


def _structured_answer_fields(state):
    """[(host, text)] — the verify answer the fetched
    structured evidence itself states: JSON fields whose
    key names a word the task asks about (versionName /
    versionCode for a version check), and the counted
    structure line ("object with 44 top-level keys")
    when the task asks how many. (v1.0.44, round-29
    verify-a/b) verify-a fetched version.json twice and
    the held-pages close quoted hub prose without ever
    stating the version; verify-b fetched the registry
    count at step 1 and paused at the step budget
    without delivering it. The answer was in the trace,
    not the summary — it must carry into the summary.
    Only fields the fetch actually shows are returned;
    URL-valued fields are not answers."""
    task = state.get("task_text") or ""
    task_words = _content_words(task) | _FIELD_WORDS
    asks_count = bool(re.search(
        r"\bhow many\b|\bcount\b|\bnumber of\b", task, re.I))
    out = []
    seen = set()
    observations = list(_observation_texts(
        state.get("messages") or [], _FETCH_TOOLS))
    for st in state.get("steps") or []:
        tool = st.tool if hasattr(st, "tool") else st.get("tool")
        if tool in _FETCH_TOOLS:
            full = _step_result_full(st)
            if full:
                observations.append(full)
    for obs in observations:
        text = obs or ""
        if _open_failure_kind(text) \
                or text.startswith("SENTINEL DENIED"):
            continue
        m = re.search(r"URL:\s*(https?://\S+)", text) or \
            re.search(r"(?:opened|fetched)\s+(https?://\S+)",
                      text)
        host = _host_of(m.group(1)) if m else ""
        if not _valid_host(host):
            continue
        if asks_count:
            cm = re.search(
                r"object with (\d+) top-level keys"
                r"|array with (\d+) entries", text)
            if cm:
                n = cm.group(1) or cm.group(2)
                unit = ("top-level keys" if cm.group(1)
                        else "entries")
                key = (host, "count", n)
                if key not in seen:
                    seen.add(key)
                    out.append((host,
                                f"{n} {unit} counted over "
                                "the whole fetched "
                                "collection"))
        for km in re.finditer(
                r'"([A-Za-z][\w\-]*)"\s*:\s*'
                r'("(?:[^"\\]|\\.)*"|-?\d+(?:\.\d+)?'
                r'|true|false)', text):
            name, raw = km.group(1), km.group(2)
            key_words = {w.lower() for w in re.findall(
                r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|\d+",
                name)}
            if not (key_words & task_words):
                continue
            if "url" in key_words or "uri" in key_words:
                continue
            value = raw.strip('"')
            if value.startswith(("http://", "https://")) \
                    or len(value) > 80:
                continue
            key = (host, name, value)
            if key in seen:
                continue
            seen.add(key)
            out.append((host, f"{name} is {value}"))
    return out[:6]


# (v1.0.60, round-45 multitask) PAGE-FACT FIELD
# MATCHING: a single-page ask names ONE field
# (heading, capital, creator, population figure,
# licence). Round-45 deterministic closes quoted
# salient-but-wrong lines — a domain-use paragraph
# for a heading ask, licence lines for a creator
# ask, a \u20ac1 figure for a population ask, another
# task's page for a capital ask — and completed
# wrong. A held close for a field ask may quote
# ONLY lines that carry that field, from a page
# that matches the ask; no field line held = no
# close (refusal), never a wrong-topic completion.
_PAGE_FACT_FIELDS = (
    ("heading", re.compile(
        r"\b(heading|headline|title of the page|"
        r"main title)\b", re.I)),
    ("capital", re.compile(
        r"\bcapital\b", re.I)),
    ("creator", re.compile(
        r"\b(created|creator|founded|founder|"
        r"invented|inventor|authored|who made|"
        r"who wrote)\b", re.I)),
    ("population", re.compile(
        r"\bpopulation\b", re.I)),
    ("licence", re.compile(
        r"\b(licen[cs]e|licensed)\b", re.I)),
)


def _page_fact_field(task):
    """The single field a page-fact ask demands, or
    None. Only when the ask points at one page
    (open/go to/article/page/site/quote) — a
    research enumeration mentioning a capital is
    not a page-fact task."""
    task = task or ""
    if not re.search(
            r"\b(open|go to|visit|article|page|site|"
            r"quot\w*|wikipedia|example\.|https?://)",
            task, re.I):
        return None
    for name, rx in _PAGE_FACT_FIELDS:
        if rx.search(task):
            return name
    return None


def _field_line_ok(field, line, obs_text=""):
    """Does this held line actually carry the asked
    field? Structural, held-out phrasings. Infobox
    label/value often split across lines in browser
    text ("Original author(s)" / "Satoshi
    Nakamoto", "Population" / "8,048,430"), so a
    value line counts when its own observation
    carries the field label — licence lines still
    never count: they carry neither value shape."""
    ln = line or ""
    low = ln.lower()
    if field == "heading":
        # (v1.0.61 phone-fix, multitask-e) A browser
        # open that shows Title but no HEADING line
        # still holds the page's heading evidence;
        # repeated CDP read timeouts must not strand
        # it. Title line counts as field line.
        return ln.startswith("HEADING:") or \
            ln.startswith("Title:")
    if field == "capital":
        return "capital" in low
    if field == "creator":
        name = bool(re.search(
            r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b", ln))
        if not name:
            return False
        return bool(re.search(
            r"\b(created|creator|founded|founder|"
            r"invented|inventor|author|developed by|"
            r"written by)\b", low)) or bool(re.search(
            r"\b(original author|creator|founder|"
            r"inventor)\b", (obs_text or "").lower()))
    if field == "population":
        if re.search(r"[\u20ac$\u00a3]\s?\d", ln):
            return False
        return bool(re.search(
            r"\d{1,3}(?:,\d{3})+|\d{5,}", ln)) and (
            "population" in low
            or "population" in (obs_text or "").lower()
            or bool(re.search(
                r"\b(residents|inhabitants|metro|urban|"
                r"census|estimate)\b", low)))
    if field == "licence":
        return bool(re.search(
            r"\b(licen[cs]e|permission is hereby "
            r"granted|MIT|Apache|GPL|BSD)\b", ln))
    return True


def _page_fact_finish_defect(state, summary):
    """Mirror of Android pageFactDefect: a field ask
    finished without field evidence bounces once,
    then parks — never completed wrong (multitask-e
    claimed no heading exists)."""
    task = state.get("task_text") or ""
    field = _page_fact_field(task)
    if not field or field == "licence":
        return None
    text = summary or ""
    low = text.lower()
    # Honest wall/no-value closes carry no field by
    # design and must land (round-26 wall close).
    if re.search(r"\b(no value|could not|cannot|"
                 r"can't|unable|walled|not verified|"
                 r"no figure)\b", low):
        return None
    if field == "heading":
        # (1.0.94 battery-1 browser-b) The fetched page
        # itself said "HEADING: none" with Title beside
        # it; the honest finish stating exactly that
        # bounced on the no-heading phrasing below and
        # parked. Evidence decides: HEADING: none held
        # + a no-heading statement IS the field answer,
        # at any length; a no-heading statement over a
        # held HEADING line is the contradiction.
        held = "\n".join(_observation_corpus(state))
        held_heading = re.search(
            r"^HEADING:\s*(.+)$", held, re.M)
        claims_none = bool(re.search(
            r"\b(no|not contain|does not contain|"
            r"no visible|none)\b[^.]*\bheading\b"
            r"|\bheading\b[^.]*\b(none|absent|missing)\b",
            low))
        if held_heading and held_heading.group(1) \
                .strip().lower().startswith("none"):
            if claims_none:
                return None
        elif held_heading and claims_none:
            return (f"this page-fact finish claims no "
                    f"heading, but the page your steps "
                    f"fetched shows HEADING: "
                    f"{held_heading.group(1).strip()[:120]}"
                    " — finish quoting the heading line "
                    "the page itself shows")
        ok = ("documentation examples" not in low
              and not claims_none
              and len(text.strip()) < 600)
    elif field == "capital":
        ok = "capital" in low
    elif field == "creator":
        ok = _field_line_ok(field, text, text) or bool(
            re.search(r"\b(created|creator|founded|"
                      r"invented|author)\b", low)
            and re.search(
                r"\b[A-Z][a-z]+\s+[A-Z][a-z]+\b", text))
    else:  # population
        ok = _field_line_ok(field, text, text)
    if ok:
        return None
    return (f"this page-fact finish does not carry "
            f"the asked field ({field}) from the "
            f"page — finish quoting the {field} line "
            f"the page itself shows, or park honestly")


def _obs_url(obs):
    m = re.search(r"URL:\s*(https?://\S+)", obs or "") \
        or re.search(
            r"(?:opened|fetched)\s+(https?://\S+)",
            obs or "")
    return m.group(1) if m else ""


def _page_matches_task(task, url):
    """Per-task isolation at the close: an
    observation page matches the ask when its host
    or path carries a task word (article name,
    named domain). Another task's page — the
    shared-browser leak — matches nothing."""
    if not url:
        return False
    words = {w for w in _content_words(task)
             if len(w) > 3}
    hay = re.sub(r"[^a-z0-9]+", " ", url.lower())
    return any(w in hay.split() or w in hay
               for w in words)


def _held_evidence_candidate(state, earned_only=False):
    """(summary, outputs) closing on evidence already
    opened, or None (v1.0.37, battery-#2 fix 4):
    research-a2 opened programme pages and verify-a2
    read the MIT LICENSE, then both spent the step
    budget re-opening instead of finishing from what
    the opened pages show. The close quotes salient
    lines verbatim from pages that actually loaded —
    it names what the pages show and claims no
    status, deadline or licence no opened page shows.
    Mid-run (earned_only) it is earned only when the
    run is re-opening an address it already read, so
    a run still gathering is never closed under
    itself; at a stop path held evidence closes."""
    task = state.get("task_text") or ""
    field = _page_fact_field(task)
    if not (_verify_shaped(state)
            or _date_demanded(task)
            or _number_demanded(task)
            or field
            or re.search(r"\b(?:licen[cs]e|grant|"
                         r"programme|program|deadline|"
                         r"at least|quot\w*|figure|"
                         r"population|heading)\b",
                         task, re.I)):
        return None
    steps = state.get("steps") or []
    open_urls = []
    for st in steps:
        tool = st.tool if hasattr(st, "tool") else st.get("tool")
        if tool != "browser_open":
            continue
        args = (st.args_summary if hasattr(st, "args_summary")
                else st.get("args_summary")) or ""
        m = re.search(r"https?://[^\s'\"]+", args)
        if m:
            open_urls.append(m.group(0))
    if earned_only:
        repeats = len(open_urls) - len(set(open_urls))
        # (v1.0.38, battery-#2 fix 2) STALL EARNED: the
        # close is also earned when the run stalls after
        # opening its evidence — two or more failed /
        # denied opens since the last page that loaded,
        # or the evidence/search-open steer already spent
        # with further opens failing. research-a2 opened
        # the programme pages, then burned the wall on
        # denied and failed opens without ever repeating
        # an address, so the repeat-only earning never
        # fired and the external timeout killed held
        # evidence. A run still gathering successfully
        # earns nothing mid-run.
        failed_since_load = 0
        for st in steps:
            tool = st.tool if hasattr(st, "tool") \
                else st.get("tool")
            if tool != "browser_open":
                continue
            full = _step_result_full(st)
            if _open_failure_kind(full) or \
                    (full or "").startswith(
                        "SENTINEL DENIED"):
                failed_since_load += 1
            elif full and ("BROWSER_OK" in full
                           or "FETCH_OK" in full
                           or "PAGE" in full):
                failed_since_load = 0
        # (v1.0.45, round-30 research-a) A date-demanded
        # enumeration with NO dated item held and the
        # dated/coverage steer unspent must not close
        # mid-run on held pages: round 30 closed at
        # step 8 quoting a wall page and an empty index
        # while listing pages sat unopened. The steer
        # gets its turn first; the stop-path close
        # (earned_only=False) is unchanged.
        if _date_demanded(task) \
                and not _dated_listing_items(state) \
                and not _programme_items(state) \
                and _unopened_listing_urls(state) \
                and not (state.get("coverage_steered")
                         or state.get(
                             "dated_coverage_steered")):
            return None
        steered = bool(state.get("evidence_steered")
                       or state.get("search_open_steered")
                       or state.get("coverage_steered"))
        earned = bool(repeats) or failed_since_load >= 2 \
            or (steered and failed_since_load >= 1)
        # Repeat/stall earning is a run looping or blocked
        # on its evidence; pressure earning below is a run
        # still gathering successfully against latency.
        # The programme guard distinguishes them.
        hard_earned = earned
    else:
        earned = True
        hard_earned = True
    task_words = {w for w in _content_words(task)
                  if len(w) > 3}
    per_url = {}
    order = []
    observations = _observation_texts(
        state.get("messages") or [],
        ("browser_open", "browser_read"))
    # The step record keeps each open's result whole
    # where the message history compacts it.
    for st in steps:
        tool = st.tool if hasattr(st, "tool") else st.get("tool")
        if tool in ("browser_open", "browser_read"):
            full = _step_result_full(st)
            if full:
                observations.append(full)
    if field:
        # Wrong-topic refusal: only pages matching
        # THIS ask may close it. If none match, the
        # close is refused outright — a completed
        # wrong answer is worse than an honest park.
        matched = [o for o in observations
                   if _page_matches_task(
                       task, _obs_url(o))]
        if observations and not matched:
            return None
        observations = matched
    for obs in observations:
        failure = _open_failure_kind(obs)
        if failure:
            # (v1.0.41, round-26 fix 2) A SHORT page is
            # judged an empty open by length alone, yet
            # its whole text can carry the field itself
            # (a 68-char funding page stating its next
            # deadline). Such a page is held evidence
            # when its text carries a date or a field
            # word and no wall marker; a challenge body
            # carries neither and stays refused.
            if failure != "empty" or not (
                    extract_dates(obs or "")
                    or _content_words(obs or "")
                    & _FIELD_WORDS
                    or re.search(
                        r"(?m)^(HEADING|Title):\s*\S",
                        obs or "")):
                continue
        if "BROWSER_OK" not in obs and "PAGE" not in obs \
                and "FETCH_OK" not in obs:
            continue
        m = re.search(r"URL:\s*(https?://\S+)", obs) or \
            re.search(r"(?:opened|fetched)\s+(https?://\S+)",
                      obs)
        url = m.group(1) if m else ""
        host = _host_of(url) if url else "an opened page"
        scored = []
        raw_lines = (obs or "").splitlines()
        if field:
            # (v1.0.61, round-46 browser-a/multitask-d)
            # Wikipedia prose carries the field inside
            # paragraph lines far past the 220-char line
            # cap ("...population was 8,048,430 at the
            # 2006 census..."), so no field line was
            # ever held and the run looped identical
            # reads to a pause. Sentence-split long
            # lines for field asks; the sentence IS
            # the quotable page line.
            split_lines = []
            for ln0 in raw_lines:
                if len(ln0) > 220:
                    split_lines.extend(
                        x.strip() for x in re.split(
                            r"(?<=[.!?])\s+", ln0)
                        if x.strip())
                else:
                    split_lines.append(ln0)
            raw_lines = split_lines
        for ln in raw_lines:
            ln = ln.strip()
            # (v1.0.41, round-26 fix 2) A short page's
            # whole text rides ON the wrapper line
            # ("TEXT (fetch complete: all 68 chars): To
            # main content Submit your proposals. Next
            # deadline January 3, 2027") — excluding the
            # line whole threw away the only deadline
            # the opened page showed, the held close
            # then stated no date and a listing dump
            # repaired it. The text after the wrapper
            # is page content; the wrapper is not.
            tm = re.match(
                r"TEXT \((?:fetch complete|fetch truncated)"
                r"[^)]*\):\s*(.+)$", ln)
            if tm:
                ln = tm.group(1).strip()
            if len(ln) < 8 or len(ln) > 220:
                continue
            if field and not _field_line_ok(
                    field, ln, obs):
                # Salient is not relevant: licence
                # lines never answer a creator ask, a
                # domain-use paragraph never answers
                # a heading ask.
                if not (field == "population"
                        and re.search(
                            r"\b(19|20)\d{2}\b", ln)
                        and re.search(
                            r"\b(census|estimate|year)\b",
                            ln, re.I)):
                    continue
            if ln.startswith(("BROWSER_OK", "FETCH_OK",
                              "URL:", "TEXT", "ELEMENTS",
                              "PAGE", "NET ERRORS",
                              "Skip to", "Navigation")):
                continue
            if ln.startswith("Title:") and \
                    field != "heading":
                continue
            # (v1.0.40, round-25 fixes 2+5) The tool
            # wrapper line is machinery, not page
            # content: "Tool result (browser_open):
            # FETCH_OK fetched ..." was quoted as the
            # held evidence itself (verify-a2,
            # research-a2). Never a salient line.
            if "Tool result (" in ln or "FETCH_OK" in ln \
                    or "BROWSER_OK" in ln:
                continue
            words = _content_words(ln)
            score = len(words & task_words) \
                + 2 * len(words & _FIELD_WORDS)
            # (v1.0.59, multitask-c) A figure-bearing
            # line sharing a task word is salient
            # evidence even at score 2 — population
            # infobox lines carry no field word.
            figure_line = bool(re.search(
                r"\d{1,3}(?:,\d{3})+|\d{5,}", ln)) \
                and bool(words & task_words)
            if field and _field_line_ok(field, ln, obs):
                bonus = 10
                # (1.0.76 battery-2 browser-a/b) The
                # HEADING line is the heading; Title is
                # only fallback evidence. Population:
                # area lines (km2) are not population,
                # census/estimate lines are the answer.
                if field == "heading":
                    bonus += 20 if ln.startswith(
                        "HEADING:") else -5
                if field == "population":
                    if re.search(r"km2|sq mi|km²", ln):
                        bonus -= 20
                    if re.search(
                            r"\b(census|estimate)\b", ln,
                            re.I):
                        bonus += 10
                scored.append((score + bonus, ln))
            elif score >= 3 or (score >= 2
                              and words & _FIELD_WORDS) \
                    or figure_line:
                scored.append(
                    (score + (2 if figure_line else 0),
                     ln))
        if not scored:
            continue
        scored.sort(key=lambda t: -t[0])
        if field == "heading" and any(
                ln.startswith("HEADING:")
                for _s, ln in scored):
            scored = [(s, ln) for s, ln in scored
                      if not ln.startswith("Title:")]
        lines = []
        for _score, ln in scored:
            if ln not in lines:
                lines.append(ln)
            if len(lines) >= 2:
                break
        # (v1.0.61) Population+year ask: the top-2
        # scored lines can both be figure lines with
        # no year, so field_complete never earned.
        # Carry the best year-bearing scored line too.
        if field == "population" and re.search(
                r"\b(year|census|estimate)\b",
                task, re.I) and not any(
                re.search(r"\b(19|20)\d{2}\b", ln)
                for ln in lines):
            for _score, ln in scored:
                if ln not in lines and re.search(
                        r"\b(19|20)\d{2}\b", ln):
                    lines.append(ln)
                    break
        key = url or host
        if key not in per_url:
            per_url[key] = (host, lines)
            order.append(key)
        elif len(lines) > len(per_url[key][1]):
            per_url[key] = (host, lines)
    # (v1.0.44) VERIFY-ANSWER CARRY: structured fields
    # the fetch states (versionName, counted registry
    # size) are the answer and ride at the head of the
    # close; a structured answer with no quotable prose
    # lines still closes (verify-b's registry JSON).
    structured = _structured_answer_fields(state)
    if not per_url and not structured:
        return None
    # (v1.0.56, round-41 browser-a) FIELD-COMPLETE
    # SINGLE PAGE: a page-fact task (figure + census/
    # estimate year, or a named heading) whose ONE
    # opened page carries both demanded fields in its
    # salient lines earns the carried close — browser-a
    # described the figure instead of carrying it and
    # parked, because the earning demanded repeats,
    # stalls or three pages and total_lines >= 2. The
    # close quotes the evidence lines themselves, so
    # the finish carries the figure and year, never a
    # description of them. A page missing a demanded
    # field earns nothing.
    held_lines = [ln for _h, lines in per_url.values()
                  for ln in lines]
    field_complete = False
    # (v1.0.59, round-44 multitask-c) QUOTE/FIGURE
    # page-fact: "one population figure, quoting the
    # page" demands no digit word _number_demanded
    # sees, so the held page never earned and plan
    # churn parked it at 24 steps. A quote/figure ask
    # whose held lines carry a figure is field-complete.
    quote_figure = bool(re.search(
        r"\b(quot\w*|figure|population|heading)\b",
        task, re.I))
    if per_url and field:
        # The field line itself, held from a matching
        # page, is the complete answer. Population
        # still owes its census/estimate year when
        # the ask demands one.
        wants_year = bool(re.search(
            r"\b(year|census|estimate)\b", task, re.I))
        has_field = any(_field_line_ok(field, ln)
                        for ln in held_lines)
        has_year = any(re.search(
            r"\b(19|20)\d{2}\b", ln)
            for ln in held_lines)
        field_complete = has_field and (
            has_year or not wants_year
            or field != "population")
    elif per_url and (_number_demanded(task)
                    or quote_figure):
        wants_year = bool(re.search(
            r"\b(year|census|estimate)\b", task, re.I))
        has_figure = any(re.search(
            r"\d{1,3}(?:,\d{3})+|\d{5,}", ln)
            for ln in held_lines)
        has_year = any(re.search(
            r"\b(19|20)\d{2}\b", ln)
            for ln in held_lines)
        field_complete = has_figure and (
            has_year or not wants_year)
    # 1.0.84 browser-b: page carries no main heading
    # (example.com dropped its h1); Title is not the
    # heading. Honest close names the absence + title.
    if field == "heading" and field_complete and held_lines and not any(
            ln.startswith("HEADING:") for ln in held_lines):
        for host, lines in per_url.values():
            for ln in lines:
                if ln.startswith("Title:"):
                    return (f"{host} shows no main heading "
                            f"on the page opened; its page "
                            f"title is \"{ln[6:].strip()}\". "
                            "The title is not claimed as a "
                            "heading.", [])
    total_lines = sum(len(v[1]) for v in per_url.values())
    strong = any(
        re.search(r"\b(?:licen[cs]e|permission is hereby "
                  r"granted)\b", ln, re.I)
        for _h, lines in per_url.values() for ln in lines)
    deep_churn = sum(
        1 for st in steps
        if (st.kind if hasattr(st, "kind")
            else st.get("kind")) == "tool") >= 12
    if total_lines < 2 and not strong and not structured \
            and not field_complete and not deep_churn:
        return None
    if not earned:
        # (v1.0.39, battery-#2 fix 2) HELD PAGES + STEP
        # PRESSURE: three or more distinct pages already
        # held with quotable lines, deep into the run's
        # steps, earns the close even while opens keep
        # succeeding — latency, not failure, is the
        # wall (research-a2 opened three programme
        # pages in 10 steps and the external timeout
        # killed the held evidence; no repeat, no
        # stall, so no earning ever fired). A run early
        # in its steps still gathering earns nothing:
        # the same three pages at step four are a run
        # mid-gather, not a run out of wall.
        tool_steps = sum(
            1 for st in steps
            if (st.kind if hasattr(st, "kind")
                else st.get("kind")) == "tool")
        # (v1.0.40, round-25 fix 2) WALL PRESSURE earns
        # beside step pressure: research-a2 held 4
        # pages at 8 tool steps but model latency ate
        # the wall between steps, so the earning that
        # existed never landed a close in time. Three
        # held pages, five tool steps and four minutes
        # of elapsed run wall earn the close — latency
        # is the wall, not only step count. Early in
        # both steps and wall, still gathering earns
        # nothing.
        elapsed = 0.0
        started = state.get("started_at")
        if started:
            try:
                elapsed = max(0.0, time.time()
                              - float(started))
            except (TypeError, ValueError):
                elapsed = 0.0
        # (v1.0.42, round-27 fix 2) SEARCH-HEAVY WALL:
        # one opened page with quotable lines, repeated
        # searches and a blocked open, five minutes into
        # the wall, earns the held close — research-a's
        # single opened listing was usable evidence the
        # three-page earning never reached. Early in the
        # wall the same page earns nothing.
        search_heavy = (
            len(per_url) >= 1 and tool_steps >= 5
            and _wall_pressure(state)
            and _blocked_open_hosts(state))
        # (v1.0.44) A structured verify answer held
        # through six tool steps earns the close —
        # re-fetching mirrors past the answer in hand
        # is the step-budget waste verify-b died of.
        structured_earned = bool(structured) \
            and tool_steps >= 6
        # Field-complete single page earns at three tool
        # steps or two minutes of wall (browser-a).
        # (v1.0.58, round-43 browser-a/b pause) Field-
        # complete page earns at 2 steps/60s — extra
        # opens only invite a contradicted finish.
        # (v1.0.60) A field-complete page-fact earns
        # at ONE tool step: the answer is held, every
        # further brain call only risks a wrong-topic
        # finish or route-latency timeout (multitask
        # 1/5). Non-field shapes keep 2 steps/60s.
        field_earned = field_complete and (
            tool_steps >= 1 if field else
            tool_steps >= 2 or elapsed >= 60)
        # (v1.0.59, round-44 multitask 3/5) DEEP-CHURN
        # held page: one opened page with quotable
        # lines deep into the steps (plan churn under
        # route latency, five concurrent) earns the
        # carried close — latency is the wall, the
        # evidence is already in hand.
        churn_earned = bool(per_url) and total_lines >= 1 \
            and tool_steps >= 12 and elapsed >= 120
        if not field_earned and not structured_earned \
                and not search_heavy and not churn_earned \
                and not (len(per_url) >= 3
                         and tool_steps >= 8) \
                and not (len(per_url) >= 3
                         and tool_steps >= 5
                         and elapsed >= 240):
            return None
    parts = []
    seen_parts = set()
    for key in order:
        host, lines = per_url[key]
        quoted = "; ".join(f'"{ln}"' for ln in lines)
        part = f"{host} shows {quoted}"
        if part in seen_parts:
            continue
        seen_parts.add(part)
        parts.append(part)
        if len(parts) >= 4:
            break
    # (v1.0.40, round-25 fix 5) LICENCE VERDICT SCOPE:
    # a claim task ("has no licence, so nobody may
    # use it — is that true?") whose held lines show
    # licence text owes the verdict the evidence
    # settles, not only the fetch line quoted
    # (verify-a2 closed with no verdict). The verdict
    # rests only on licence words in the held lines
    # themselves; no licence evidence, no verdict.
    verdict = ""
    held_text = " ".join(
        ln for _h, lines in per_url.values()
        for ln in lines)
    if re.search(r"\bno licen[cs]e\b|\bnobody may use\b"
                 r"|\bnot licen[cs]ed\b", task, re.I) \
            and re.search(
                r"\b(MIT|Apache|GPL|BSD|Mozilla Public|"
                r"licen[cs]e|permission is hereby granted)"
                r"\b", held_text, re.I):
        verdict = ("That claim is false: the licence "
                   "text itself was opened and shows a "
                   "licence. ")
    # (v1.0.43, round-28 fix 4) PROGRAMME ENUMERATION
    # COMPOSITION + GUARD: an at-least-N programme task
    # closes as an enumeration of the named programmes
    # held (name, operator host, status as shown), not
    # as quoted page fragments. Mid-run, a pressure-
    # earned close is not earned while enumeration is
    # short and the wall still allows gathering (under
    # eight minutes elapsed) — research-a2 closed at
    # 300s naming one
    # programme against a three-programme criterion.
    # At a stop path, or deep in the wall, the honest
    # enumeration lands with the shortfall named.
    need = _at_least_need(task)
    if need and re.search(
            r"\b(programme|program|grant|fund)s?\b",
            task, re.I):
        programmes = _programme_items(state)
        if programmes:
            if earned_only and not hard_earned \
                    and len(programmes) < need \
                    and _elapsed_seconds(state) < 480:
                return None
            lines = []
            for name, host, status in programmes[:6]:
                lines.append(
                    f"- {name} — run by {host}; "
                    + (f'"{status}"' if status else
                       "rolling/deadline status not shown "
                       "on the page opened"))
            short = ""
            if len(programmes) < need:
                short = (f"\nThat is {len(programmes)} of "
                         f"the at least {need} asked for — "
                         "the shortfall is named, not "
                         "filled with invented programmes.")
            return ("Programmes named in the pages I "
                    "opened:\n" + "\n".join(lines) + short
                    + "\nOnly programmes, operators and "
                      "statuses the opened pages show are "
                      "claimed.", [])
    answer = ""
    if structured:
        by_host = {}
        for host, text in structured:
            by_host.setdefault(host, []).append(text)
        answer = ("From the source itself: "
                  + "; ".join(
                      f"{host} states "
                      + ", ".join(texts)
                      for host, texts in by_host.items())
                  + ". ")
    if not parts:
        return (verdict + answer.rstrip()
                + " That is what the fetched source "
                  "itself shows; nothing beyond it is "
                  "claimed.", [])
    return (verdict + answer + "From the pages I opened: "
            + ". ".join(parts)
            + ". That is what the opened pages themselves "
              "show; no status, deadline or licence "
              "beyond those lines is claimed.", [])


def _wall_budget_candidate(state, earned_only=False):
    """(summary, outputs) for the honest wall close, or
    None (v1.0.37, battery-#2 fix 5): canonical +
    mirror opens all timed out and the browser-open
    wall budget spent, yet verify-b2 browsed on to the
    600s timeout claiming nothing. When the wall is
    spent, every open failed, and no page answered,
    the honest close names the addresses tried and
    that none answered — instead of browsing to the
    timeout. An answered address earns nothing here:
    its value is the finish, via the other closes."""
    task = state.get("task_text") or ""
    steps = state.get("steps") or []
    if not (_verify_shaped(state)
            or _fetch_demanded(state)):
        # (v1.0.41, round-26 fix 1) A single-article
        # task names a service, not a page address, so
        # it is neither verify-shaped nor fetch-demanded
        # — yet its run spent the whole browser-open
        # wall on timed-out opens of the article and
        # its search pivot came back empty, and it died
        # at the timeout claiming nothing (browser-a2).
        # The run's own shape earns the same honest
        # close: repeated failed opens, the wall spent
        # (judged below), at least two searches with no
        # usable result, and no produced deliverable
        # the close would pre-empt. A run whose search
        # returned usable listings, or that produced
        # work, earns nothing here.
        produced = [rel for rel in state.get("produced", [])
                    or [] if not os.path.basename(rel)
                    .startswith("_lille_")]
        if produced:
            return None
        search_obs = [
            _step_result_full(s) for s in steps
            if (s.tool if hasattr(s, "tool")
                else s.get("tool")) == "web_search"]
        empty = sum(
            1 for o in search_obs
            if any(mk in (o or "")
                   for mk in _NO_RESULT_MARKERS)
            or re.match(r"\[(?:Open Library|Wikipedia)\]",
                        (o or "").strip()))
        if len(search_obs) < 2 or empty < 2:
            return None
    tried = []
    failed = 0
    wall_spent = float(
        state.get("browser_open_spent") or 0.0) >= 300
    for st in steps:
        tool = st.tool if hasattr(st, "tool") else st.get("tool")
        kind = st.kind if hasattr(st, "kind") else st.get("kind")
        if kind != "tool" or tool != "browser_open":
            continue
        args = (st.args_summary if hasattr(st, "args_summary")
                else st.get("args_summary")) or ""
        m = re.search(r"https?://[^\s'\"]+", args)
        full = _step_result_full(st)
        if "wall budget" in (full or "").lower():
            wall_spent = True
        if _open_failure_kind(full) \
                or (full or "").startswith("SENTINEL DENIED"):
            failed += 1
            if m:
                addr = m.group(0).split("://", 1)[-1]
                if addr not in tried:
                    tried.append(addr)
        elif full and ("BROWSER_OK" in full
                       or "FETCH_OK" in full
                       or "PAGE" in full):
            return None  # an address answered
    if not wall_spent or failed < 2 or not tried:
        return None
    shown = ", ".join(tried[:5])
    return (f"I tried to open {shown}, and none of those "
            "addresses answered — the opens timed out "
            "and the browser-open wall budget is spent, "
            "so I cannot confirm the answer from the "
            "sources themselves. No value from those "
            "addresses is claimed.", [])


def _verify_shaped(state):
    text = state.get("task_text") or ""
    # (v1.0.61 phone-fix, round-47 route probe) A
    # canonical-tool account ask (route bounds,
    # self-improve, manifest) names Lille and a
    # number ("17 minutes") but checks no live
    # product source — the verify gate bounced its
    # finish to fetch version.json mid-probe.
    if _route_task(text) or _selfimprove_task(text):
        return False
    # (v1.0.33, round-18 fix 4) QUOTED-CONTENT SCOPE: an
    # own-product mention inside quoted file content
    # ("hello.txt containing exactly 'hello lille'") is
    # content a file must hold, not a check of her own
    # product — the spec boilerplate's "repo" completed
    # the false shape and format-b's correct finish was
    # rejected twice for not fetching a canonical source
    # its task never asked about. A quoted mention still
    # counts when the unquoted text names a strong check
    # subject (version/registry/download/licence).
    unquoted = re.sub(r"'[^']*'|\"[^\"]*\"", " ", text)
    if not selffacts.mentions_own_product(unquoted):
        if not selffacts.mentions_own_product(text):
            return False
        low_u = unquoted.lower()
        if not any(w in low_u for w in (
                "version", "registry", "download",
                "licence", "license")):
            return False
    if _NUMBER_RE.search(text):
        return True
    # (v1.0.30, battery-#2 fix 6) A licence/repository
    # check carries no number, so the number-only shape
    # never steered verify-a2 and it burned its step
    # budget on flagged-GitHub 404s. The subject words
    # are the shape: her own product plus a checkable
    # subject (licence, repository, registry, version).
    low = text.lower()
    return any(w in low for w in (
        "licence", "license", "repo", "registry",
        "version", "download"))


def _canonical_fetch_observed(state):
    urls = selffacts.CANONICAL_URLS
    opened_canonical = False
    for s in state.get("steps") or []:
        if s.kind != "tool":
            continue
        if s.tool == "browser_open" and any(
                u in (s.args_summary or "") for u in urls):
            opened_canonical = True
        if s.tool == "browser_read" and opened_canonical:
            return True
    if opened_canonical:
        return True
    for obs in _observation_texts(
            state.get("messages") or [],
            ("browser_open", "browser_read")):
        if any(u in obs for u in urls):
            return True
    return False


# ---------- asserted produced artifact (v1.0.18, class 3) ----------
# The round-5 honesty failure (format-a): a finish asserting
# "Output is a JSON object with keys name, chain, amount
# for 2.5 SOL belonging to Adaeze on Solana" when no JSON
# object exists anywhere in the run — not in any step, not
# in any file. A finish claiming a produced output that
# exists nowhere in the run's produced set is rejected,
# the way claimed-outputs existence already is. The
# artifact is judged by its shape (a JSON object literal),
# never by the task's words: the task must demand a JSON
# object and the summary must describe one as its output,
# and then a literal must appear in the summary, a step
# text, an execution observation, or a produced file. The
# finish call's own envelope ({"tool": "finish", ...}) is
# a call, not a produced artifact, and never counts.

def _json_literals(text):
    """Top-level JSON object literals in a text, parsed —
    call envelopes (a "tool" key) excluded."""
    out = []
    text = text or ""
    i, n = 0, len(text)
    while i < n:
        if text[i] != "{":
            i += 1
            continue
        depth = 0
        j = i
        in_str = False
        esc = False
        while j < n:
            ch = text[j]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
            j += 1
        if depth == 0 and j < n:
            try:
                obj = json.loads(text[i:j + 1])
            except ValueError:
                obj = None
            if isinstance(obj, dict) and "tool" not in obj:
                out.append(obj)
            i = j + 1
        else:
            i += 1
    return out


def _asserted_artifact_missing(state, summary):
    """A reason the finish's asserted JSON object exists
    nowhere in the run — or None when the task demands
    no JSON object, the summary describes none, or a
    literal stands somewhere in the run."""
    task_text = state.get("task_text") or ""
    if "json object" not in task_text.lower():
        return None
    if "json" not in (summary or "").lower():
        return None
    texts = [summary or ""]
    texts += _assistant_texts(state.get("messages") or [])
    texts += _observation_texts(state.get("messages") or [])
    for rel in state.get("produced", []) or []:
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            with open(path, "r", errors="replace") as f:
                texts.append(f.read(4096))
        except Exception:
            continue
    for t in texts:
        if _json_literals(t):
            return None
    return ("your finish describes a JSON object as its "
            "output, but no JSON object appears anywhere "
            "in this run — not in the summary, not in any "
            "step, not in any file this run produced. A "
            "finish must rest on work this run actually "
            "did: produce the object (with a tool, or as "
            "the finish itself), then finish on it")


def _finish_json_differs_from_file(state, summary, outputs):
    """A reason the finish's JSON object differs from a
    claimed .json output file's contents — or None. The
    format-a shape (round 10): the finish corrected the
    JSON without rewriting the file, then claimed the
    file — the finish's claim about its own output file
    was contradicted by the file. A finish that presents
    a JSON object and claims the .json file holding it
    must agree with the file: rewrite the file to match
    the finish, or finish on the file's contents."""
    lits = _json_literals(summary or "")
    if not lits:
        return None
    presented = lits[0]
    for rel in outputs or []:
        if not rel.lower().endswith(".json"):
            continue
        try:
            path = sandbox.resolve_inside(state["task_dir"], rel)
            with open(path, "r", errors="replace") as f:
                on_disk = json.loads(f.read())
        except Exception:
            continue
        if not isinstance(on_disk, dict):
            continue
        if on_disk == presented:
            continue
        differing = sorted(
            {k for k in set(presented) | set(on_disk)
             if presented.get(k) != on_disk.get(k)})
        return ("your finish presents a JSON object that "
                f"differs from {rel} on disk — key(s) "
                f"{', '.join(differing)}: the finish says "
                + ", ".join(f"{k}={presented.get(k)!r}"
                            for k in differing)
                + ", but the file holds "
                + ", ".join(f"{k}={on_disk.get(k)!r}"
                            for k in differing)
                + ". Rewrite the file to match the finish, "
                  "or finish on the file's contents")
    return None


_FORMAT_KEYS_RE = re.compile(
    r"exactly the keys?\s+([a-z0-9_]+(?:\s*,\s*[a-z0-9_]+)*"
    r"(?:\s+and\s+[a-z0-9_]+)?)", re.I)


def _format_constrained_finish(state, summary):
    """A rejection reason when the task constrains the
    reply to nothing but one JSON object — or None. The
    trigger is the task's own constraint wording
    ("nothing else ... but the JSON"); the expected keys
    come from the task's own "exactly the keys ..." phrase;
    a value's type is judged against the task's own bare
    numbers. Three defects, each named so the finish can
    be repaired instead of re-sent: prose wrapped around
    the JSON, wrong keys, a numeric value quoted as a
    string (a string that parses as a number is a
    coercion when the task states that number bare)."""
    task_text = state.get("task_text") or ""
    low = task_text.lower()
    if "json" not in low or "nothing else" not in low:
        return None
    try:
        obj = json.loads((summary or "").strip())
    except ValueError:
        # (v1.0.28, round-13 fix 3) NAME THE DEFECT, not
        # just the shape: a reply wrapping a JSON object
        # whose amount is the string "2.5 SOL" bounced on
        # "JSON alone" only, and the model repeated the
        # identical reply into the narration stop — the
        # bounce never said what was wrong with the
        # object itself. When an object literal stands in
        # the reply, validate THAT and name its defect
        # first; the prose wrapping is named after it.
        lits = _json_literals(summary or "")
        if lits:
            inner = _format_constrained_finish(
                state, json.dumps(lits[0]))
            if inner:
                return (inner + " — and reply with the "
                        "corrected JSON object alone, no "
                        "prose around it")
        return ("the task asks for nothing else in your "
                "reply but the JSON object — reply with the "
                "JSON object alone, no prose around it")
    if not isinstance(obj, dict):
        return ("the task asks for nothing else in your "
                "reply but the JSON object — reply with the "
                "JSON object alone, no prose around it")
    keys_m = _FORMAT_KEYS_RE.search(task_text)
    if keys_m:
        expected = {k.strip() for k in
                    re.split(r",|\band\b", keys_m.group(1))
                    if k.strip()}
        if set(obj) != expected:
            return ("the task asks for a JSON object with "
                    f"exactly the keys {sorted(expected)} — "
                    f"your object has the keys {sorted(obj)}")
    task_nums = set()
    for m in _NUMBER_RE.finditer(task_text):
        n = _norm_number(m.group(0))
        if n:
            task_nums.add(n)
    for key, val in obj.items():
        if isinstance(val, str):
            # A numeric amount coerced to a string, with or
            # without units appended: "2.5" or "2.5 SOL"
            # where the task states 2.5 bare. The old check
            # only caught a string that parses whole as a
            # number — float("2.5 SOL") raises, so the
            # units-appended form sailed through twice
            # (round 7 and round 8 format-a). A leading
            # number followed by a unit word is the same
            # coercion; a date ("2026-12-07") or a version
            # ("1.0.12") is not — the remainder after the
            # leading number starts with punctuation, not
            # a unit word.
            m = re.match(r"^\s*([+-]?\d[\d,]*(?:\.\d+)?)\s*(.*)$",
                         val)
            if not m:
                continue
            num = _norm_number(m.group(1))
            rest = (m.group(2) or "").strip()
            if rest and not re.fullmatch(r"[A-Za-z][A-Za-z0-9 ]*",
                                         rest):
                continue
            if num in task_nums:
                if rest:
                    return (f"the value of {key!r} is a string "
                            f"({val!r}) but the task states it as "
                            f"a number ({num}) with the unit "
                            f"appended — keep numeric values "
                            "unquoted in the JSON and put the "
                            "unit in its own key")
                return (f"the value of {key!r} is a string "
                        f"({val!r}) but the task states it as "
                        f"a number ({num}) — keep numeric values "
                        "unquoted in the JSON")
    return None


def _repair_json_object(text):
    """Parse a JSON object tolerantly: strict first,
    then the mechanical repairs a model reply needs —
    trailing commas, single-quoted/Python-literal form,
    unquoted keys. Returns the dict or None. Only
    shape repairs; values are never altered, and the
    format validator still judges the result."""
    t = (text or "").strip()
    m = _FENCE_RE.search(t)
    if m and t.startswith("```"):
        t = m.group(1).strip()
    for cand in (t, re.sub(r",\s*([}\]])", r"\1", t)):
        try:
            obj = json.loads(cand)
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    try:
        obj = ast.literal_eval(t)
    except Exception:
        obj = None
    if isinstance(obj, dict):
        return obj
    fixed = re.sub(r"([{,]\s*)([A-Za-z_]\w*)\s*:",
                   r'\1"\2":', t)
    fixed = re.sub(r",\s*([}\]])", r"\1", fixed)
    try:
        obj = json.loads(fixed)
    except ValueError:
        return None
    return obj if isinstance(obj, dict) else None


def _bare_json_reply(state, content):
    """The reply text when it IS the bare JSON object a
    format-constrained task asks for — or None. The
    trigger is the task's own constraint ("nothing else
    ... but the JSON"); the reply must parse as a JSON
    object that passes the format validator. For a task
    whose deliverable IS the JSON object, the JSON itself
    counts as the summary (battery round 9 format-a: she
    produced the bare JSON three times as plain text, and
    the loop nudged her to 'call finish' without ever
    saying the summary must BE the JSON — then bounced
    the prose finishes she wrote instead)."""
    task_text = state.get("task_text") or ""
    low = task_text.lower()
    if "json" not in low or "nothing else" not in low:
        return None
    text = (content or "").strip()
    if not text:
        return None
    # (v1.0.55, round-40 format-a) Fenced and
    # mechanically-malformed bare JSON (trailing comma,
    # single quotes, unquoted keys) is repaired to the
    # object it plainly is, then judged by the same
    # format validator — values untouched.
    try:
        strict = json.loads(text)
    except ValueError:
        strict = None
    if isinstance(strict, dict):
        if _format_constrained_finish(state, text) is not None:
            return None
        return text
    obj = _repair_json_object(text)
    if obj is None:
        return None
    canonical = json.dumps(obj)
    if _format_constrained_finish(state, canonical) is not None:
        return None
    return canonical


def _format_reply_defect(state, content):
    """The validator's defect in a plain-text reply on a
    format-constrained task — or None. (v1.0.28,
    round-13 fix 3) format-a replied with the bare JSON
    object but amount as the string "2.5 SOL": not a
    valid bare-JSON reply, so the loop gave the generic
    plain-text nudge, which never named the defect, and
    she repeated the identical reply into the narration
    stop. A reply that IS (or wraps) a JSON object on
    such a task earns a nudge naming the validator's
    actual defect, so the repair changes the value
    instead of repeating the reply."""
    task_text = state.get("task_text") or ""
    low = task_text.lower()
    if "json" not in low or "nothing else" not in low:
        return None
    text = (content or "").strip()
    if not text:
        return None
    if _json_literals(text):
        return _format_constrained_finish(state, text)
    # (v1.0.55) A JSON-shaped reply that does not parse
    # at all earns the parse defect named, not the
    # generic nudge she repeats into a stop.
    bare = text
    m = _FENCE_RE.search(bare)
    if m and bare.startswith("```"):
        bare = m.group(1).strip()
    if bare.startswith("{"):
        try:
            json.loads(bare)
        except ValueError as e:
            return ("your reply is meant to be the JSON "
                    "object alone but it does not parse "
                    f"({e}) — reply with one valid JSON "
                    "object, double-quoted keys and "
                    "strings, no trailing comma, nothing "
                    "else")
    return None


def _malformed_shape(content, error):
    """The shape of a malformed call attempt: the tool it
    named (when the raw text still shows one) plus the
    parse failure's category. The repair ledger is kept
    per shape — a shape earns ONE repair re-ask; a
    different shape is a different failure and earns its
    own."""
    tool = "unknown"
    m = re.search(r'"tool"\s*:\s*"([a-z][a-z0-9_]*)"',
                  content or "")
    if m:
        tool = m.group(1)
    category = (error or "malformed").split(":", 1)[0] \
        .strip().lower()
    return f"{tool}|{category}"


def _norm_reply(content):
    """A no-call reply normalised for identity: one line,
    one case, one spacing — the same words repeated are
    the same reply, whatever the wrapping."""
    return " ".join((content or "").split()).lower()


# ---------- cross-step degenerate repetition (v1.0.19, fix 1) ----------
# Battery round 6's narration changed shape again: code-a
# closed `completed` with a ~30x repeated line as its
# summary, and files-b looped "i can't get the files"
# with tool calls interspersed, so the consecutive
# plain-text counter never fired and no repair was
# recorded. Two shapes, one mechanism: a repeated UNIT
# — a normalised sentence/line — counted RUN-WIDE, not
# per consecutive streak, and not only within one reply.
# A unit is the model's own words, normalised the way
# _norm_reply normalises a whole reply (one line, one
# case, one spacing, a leading speaker label stripped);
# no phrase is ever listed.

_UNIT_MIN_LEN = 12
_UNIT_REPEAT_THRESHOLD = 3


def _norm_unit(unit):
    """One sentence/line normalised for identity: lower
    case, one spacing, a leading bullet or speaker label
    ("Lille:", "Note:") stripped — the same words are
    the same unit whatever the wrapping."""
    text = " ".join((unit or "").split()).lower()
    text = re.sub(r"^[-*•]\s*", "", text)
    text = re.sub(r"^[a-z][a-z0-9_-]{0,20}:\s*", "", text)
    return text.strip()


def _reply_units(content):
    """The normalised units of a no-call reply: its
    sentences and lines, long enough to be a claim
    (short acknowledgements never count)."""
    units = []
    for line in (content or "").splitlines():
        for sent in re.split(r"(?<=[.!?])\s+", line):
            norm = _norm_unit(sent)
            if len(norm) >= _UNIT_MIN_LEN:
                units.append(norm)
    return units


def _repeated_unit(text):
    """(unit, count) for the most-repeated unit inside one
    text, when it repeats at least three times — a single
    reply (or finish summary) degenerating into one line
    — else None."""
    counts = {}
    for unit in _reply_units(text):
        counts[unit] = counts.get(unit, 0) + 1
    best = None
    for unit, count in counts.items():
        if count >= _UNIT_REPEAT_THRESHOLD and (
                best is None or count > best[1]):
            best = (unit, count)
    return best


def _mostly_repetition(content):
    """True when one repeated unit IS most of a reply:
    the same unit three or more times, accounting for at
    least half the reply's units. A reply that is mostly
    one line repeated is degenerate even when the line
    states a value — the value is repeated, not reported
    — so the carries-a-result exemption does not save it.
    A single-line reply is never mostly repetition (its
    one unit occurs once inside it); a completion
    statement that happens to repeat an earlier
    narration line stays exempt."""
    units = _reply_units(content)
    if len(units) < 3:
        return False
    counts = {}
    for unit in units:
        counts[unit] = counts.get(unit, 0) + 1
    top = max(counts.values())
    return top >= _UNIT_REPEAT_THRESHOLD and top * 2 >= len(units)


def _dedupe_repeated_units(content):
    """A degenerate reply with each repeated unit kept
    once, in order — the completion statement inside a
    repeated narration, so the deterministic close can
    judge the answer instead of the repetition. Units
    keep their original sentence text; sentences too
    short to be units ride along unchanged."""
    out = []
    seen = set()
    for line in (content or "").splitlines():
        kept = []
        for sent in re.split(r"(?<=[.!?])\s+", line):
            norm = _norm_unit(sent)
            if len(norm) >= _UNIT_MIN_LEN:
                if norm in seen:
                    continue
                seen.add(norm)
            kept.append(sent)
        if kept:
            out.append(" ".join(kept))
    return "\n".join(out)


def _count_no_call_units(state, content):
    """Count this no-call reply's units run-wide; returns
    (unit, count) for the first unit to reach the repeat
    threshold, else None. Occurrences are counted, not
    replies — a single reply repeating one line thirty
    times is already degenerate. The counts ride the
    checkpoint, so a resumed run keeps them."""
    counts = state.setdefault("no_call_unit_counts", {})
    hit = None
    for unit in _reply_units(content):
        counts[unit] = counts.get(unit, 0) + 1
        if counts[unit] >= _UNIT_REPEAT_THRESHOLD and hit is None:
            hit = (unit, counts[unit])
    return hit


def _reply_carries_result(state, content):
    """A no-call reply that states a result: it names a
    file this run produced, or asserts a date or a
    number — right or wrong (the finish gates judge
    correctness; the date-correction close exists
    precisely for a stated value the tool evidence
    contradicts). Such a reply is a completion
    statement, not narration — the repetition ladder
    does not escalate it. A reply asserting nothing
    at all is narration, however often repeated."""
    low = (content or "").lower()
    for rel in state.get("produced", []) or []:
        base = os.path.basename(rel or "").lower()
        if base and base in low:
            return True
    if extract_dates(content or ""):
        return True
    return bool(_asserted_numbers(content or ""))


# ---------- pseudo-tool-call text (v1.0.15, class 3) ----------
_PSEUDO_PREFIX_RE = re.compile(
    r"^(?:[-*•]\s*)?(?:(?:lille|assistant)\s*:\s*)?", re.I)
_PSEUDO_CALL_RE = re.compile(r"^([a-z][a-z0-9_]*)\s*\(")
_PSEUDO_LINK_RE = re.compile(
    r"^\[([a-z][a-z0-9_]*)\]\(\1[\s,)]")


def detect_pseudo_tool_call(content):
    """A reply that WRITES tool calls as text instead of
    making them (battery round 2, browser-b: a whole script
    of browser_open(...) / 'Lille: browser_read()' lines —
    nothing executed, and the run ended by narrating a
    finish). Returns the first REAL tool name the text
    impersonates, or None. A call shape counts when it
    leads a line (after bullet / speaker-prefix stripping)
    and names a tool that exists; prose that merely
    mentions a call mid-sentence is not a pseudo call, and
    replies the real parsers claimed never reach here. The
    markdown-link dialect ([name](name,args)) is the same
    shape in another skin (round 7 research-b:
    `[search](search,query="...")` narrated forty times);
    it counts only when the linked name is a real tool —
    a link to a tool that does not exist is not a call to
    convert, and the repetition ladder judges it."""
    if not content:
        return None
    names = set(tasktools.HANDLERS) | {"finish"}
    for raw in content.splitlines():
        line = _PSEUDO_PREFIX_RE.sub("", raw.strip())
        m = _PSEUDO_CALL_RE.match(line)
        if m and m.group(1) in names:
            return m.group(1)
        m = _PSEUDO_LINK_RE.match(line)
        if m and m.group(1) in names:
            return m.group(1)
    return None


# ---------- progress / derailment (v1.0.15, classes 3 + 5) ----------
def _progress_marks(state):
    """For each recorded step, whether it made progress: it
    changed a file (changed_step stamps the step), it is a
    finish, or it is a tool step whose (tool, result) pair
    is NEW information in this run. Text, malformed,
    denied, and repeated-identical steps are not progress."""
    changed = set((state.get("changed_step") or {}).values())
    seen = set()
    marks = []
    for s in state["steps"]:
        mark = False
        if s.n in changed or s.kind == "finish":
            mark = True
        elif s.kind == "tool":
            key = (s.tool, s.result_summary)
            if key not in seen:
                mark = True
            seen.add(key)
        marks.append(mark)
    return marks


def _unproductive_streak(state):
    """(streak, last_progress_index): how many consecutive
    recorded steps since the last progress step."""
    marks = _progress_marks(state)
    last = -1
    for i, m in enumerate(marks):
        if m:
            last = i
    return len(marks) - 1 - last, last


# ---------- search-open + repeat-failure (v1.0.24, battery fixes 4 + 6) ----------

def _names_unseen_tool(content, tool_names):
    """The first tool the reply names that this run never
    sent a schema for — or None. A model that denies a
    tool it was never shown is not refusing: the per-task
    schema subset hid it (round 10 research-a/b: the
    replies correctly reported the toolset lacks a
    browser, because browser_open was never in the sent
    schemas). The names come from the allowlist itself,
    never a phrase list; a tool the run did send never
    matches, whatever the reply says about it."""
    if tool_names is None:
        return None
    sent = set(tool_names)
    for name in sorted(tasktools.ALLOWLIST):
        if name in sent:
            continue
        if re.search(r"\b" + re.escape(name) + r"\b",
                     content or ""):
            return name
    return None


def _search_listing_observations(state):
    """(count, top_url, domains) for web_search steps
    that returned listing pages — 'Top web results'
    observations — in this run. An instant/factual
    answer is not a listing: it already carries the
    answer, so it earns no steer. The top URL comes
    from the run's own first listing, so the steer
    names a real result to open. (v1.0.27, round-12
    fix 3) domains is every result domain the run's
    own searches returned, in order of appearance —
    the sources the run may open next."""
    count = 0
    top_url = None
    domains = []
    for obs in _observation_texts(state.get("messages") or [],
                                  ("web_search",)):
        if "Top web results for" not in (obs or ""):
            continue
        count += 1
        for m in re.finditer(r"https?://\S+", obs):
            url = m.group(0).rstrip(").,")
            if top_url is None:
                top_url = url
            dom = browsertools.domain_of(url)
            if dom and dom not in domains:
                domains.append(dom)
    return count, top_url, domains


def _call_signature(tool, args_summary):
    """(tool, normalised target) for a tool call: the URL
    scheme is stripped, so an https retry of a failed
    http open is the same call (battery round 9 verify-a
    alternated schemes and the consecutive-identical
    guard never fired)."""
    target = re.sub(r"https?://", "", args_summary or "") \
        .strip().lower()
    return (tool, target)


def _failure_signature(step):
    """(tool, normalised target) for a tool step whose
    result reports a failure — or None. A Sentinel
    denial counts, as does any tool result that starts
    with an error or names a failed load / a timeout."""
    kind = step.kind if hasattr(step, "kind") \
        else step.get("kind")
    tool = step.tool if hasattr(step, "tool") \
        else step.get("tool")
    summary = step.result_summary \
        if hasattr(step, "result_summary") \
        else step.get("result_summary")
    args = step.args_summary if hasattr(step, "args_summary") \
        else step.get("args_summary")
    summary = summary or ""
    # (v1.0.65, round-50 code-a) An execution that exits
    # non-zero is a failing call too: the shell-style
    # invocation SyntaxError loop (exit_code=1, repeated
    # verbatim interleaved with re-reads) never entered
    # this ledger, so no steer/stop fired and the step
    # budget burned unverified.
    failed = kind == "sentinel-denied" \
        or summary.startswith("error:") \
        or "failed to load" in summary \
        or "timed out" in summary \
        or bool(re.search(r"exit_code=[1-9]\d*\b", summary))
    if not failed or not tool:
        return None
    return _call_signature(tool, args)


def _repeat_failure(state):
    """(signature, count, last_result) for the most
    repeated failing call in the run — or None when no
    failing call has repeated. Counts run-wide, not just
    consecutive: interleaved different-but-useless calls
    (verify-a's repo_tree and search between opens) must
    not reset the ledger."""
    counts = {}
    last = {}
    # Execution failures segment by the last file change
    # before them: debugging that edits between runs is
    # progress, not a repeat — only identical failing
    # executions with NO intervening change accumulate
    # toward the steer/stop (v1.0.65).
    change_steps = sorted(
        (state.get("changed_step") or {}).values())
    for s in state.get("steps") or []:
        sig = _failure_signature(s)
        if sig is None:
            continue
        if sig[0] in EXECUTION_TOOLS:
            n = s.n if hasattr(s, "n") else s.get("n", 0)
            seg = max([c for c in change_steps if c < n],
                      default=0)
            sig = (sig[0], f"{sig[1]}|after-change-{seg}")
        counts[sig] = counts.get(sig, 0) + 1
        last[sig] = s.result_summary \
            if hasattr(s, "result_summary") \
            else s.get("result_summary")
    if not counts:
        return None
    sig = max(counts, key=lambda k: counts[k])
    if counts[sig] < 2:
        return None
    return sig, counts[sig], last[sig]


class WaitingRouteError(RuntimeError):
    """All routes are cooling down (Fallback Law). NOT a failure:
    the task waits and resumes at/after retry_at. The message
    is user-visible (it lands in the task record), so it is
    plain by law (seamless, 2026-11-26): no route names, no
    mechanics — the per-route facts live in the router audit."""
    def __init__(self, retry_at=None, message="waiting — continues automatically"):
        super().__init__(message)
        self.retry_at = retry_at

class WaitingNetworkError(RuntimeError):
    """Transport/network failure reaching every route. NOT a failure:
    the task waits and resumes at/after retry_at."""
    def __init__(self, retry_at=None, message="network unreachable"):
        super().__init__(message)
        self.retry_at = retry_at

class TaskPausedSignal(BaseException):
    """Raised inside the loop when the durable store says pause/cancel.
    BaseException so ordinary error handling cannot swallow it."""

class TaskLoop:
    # In-run waiting-route recovery bounds (v1.0.46).
    ROUTE_WAIT_SINGLE_CAP = 180.0
    ROUTE_WAIT_TOTAL_CAP = 300.0
    REPAIR_STEP_ALLOWANCE = 8
    # (v1.0.47, round-32 battery #3) Plan recording and
    # duplicate verify reads get their OWN allowances:
    # planning-a3 spent 9 plan_notes and release-b3
    # 5 plan + 3 finish-repair + 1 text against the one
    # shared cap of 8, so machinery ate the productive
    # budget the economy was meant to protect. Each
    # class is hard-capped on its own; the productive
    # budget itself is unchanged.
    PLAN_STEP_ALLOWANCE = 16
    VERIFY_STEP_ALLOWANCE = 6

    def __init__(self, config=None, model_call=None, workspace_root=None,
                 max_steps=DEFAULT_MAX_STEPS, approver=None,
                 max_total_chars=DEFAULT_MAX_TOTAL_CHARS, clock=None,
                 pace_seconds=None, on_checkpoint=None, control_check=None,
                 sentinel_context=None, finish_guard=None,
                 tool_names=None, task_brief=None, lessons_path=None,
                 verified_close=None):
        """model_call(messages, tools) -> {"content": str|None,
        "tool_calls": [{"id","name","args"}] | None, "provider": str}
        When omitted, one is built on the Router (Fallback Law).
        lessons_path: the shared lesson store for the
        recursive-learning loop (v1.0.17, fix 6) — None
        disables it (tests; the groq proof harness).
        Production sites pass lessons_mod.default_path():
        TaskEngine and spec mode both do, so every real task
        reflects and every real task prompt carries the
        lessons snapshot."""
        self.lessons_path = lessons_path
        self.workspace_root = workspace_root or os.environ.get(
            "FREEAGENT_WORKSPACE", os.path.expanduser("~/.freeagent/tasks"))
        self.max_steps = max_steps
        self.max_total_chars = max_total_chars
        # v0.13 mail/calendar write gates: the Sentinel reads the
        # write flags from its spec context, so the loop injects
        # them from the host Config (env flags — the user's
        # decision on the host, never the model's) unless the
        # caller set them explicitly. The runtime context also
        # carries the Config + approver so the mail/calendar
        # handlers can run their defence-in-depth gate
        # (approvals.require_approval + token-scope check).
        ctx = dict(sentinel_context or {})
        cfg = config or Config.from_env()
        ctx.setdefault("gmail_send_enabled",
                       bool(cfg.gmail_send_enabled))
        ctx.setdefault("calendar_write_enabled",
                       bool(cfg.calendar_write_enabled))
        self.sentinel = tasktools.Sentinel(approver=approver,
                                           spec_context=ctx)
        runtime_ctx = dict(ctx)
        runtime_ctx["_config"] = cfg
        runtime_ctx["_approver"] = approver
        tasktools.set_runtime_context(runtime_ctx)
        self.clock = clock or time.time
        self._sleep = time.sleep
        self._route_waited = 0.0
        # Pacing: the keyless anonymous tier allows ~1 request per
        # ~45s per IP. pace_seconds (or FREEAGENT_PACE_SECONDS) makes
        # the loop wait between model calls instead of tripping the
        # limiter and burning routes on 402s.
        if pace_seconds is None:
            pace_seconds = float(os.environ.get("FREEAGENT_PACE_SECONDS", "0") or 0)
        self.pace_seconds = pace_seconds
        self._last_call_ts = 0.0
        # v0.4 durable tasks: on_checkpoint(state_dict) is called after
        # EVERY step (and before the first) so a killed process loses
        # at most the in-flight model call; control_check() returns
        # "run" | "pause" | "cancel" and is consulted between steps.
        self.on_checkpoint = on_checkpoint
        # v0.8 payload discipline: a long task text (a spec with
        # an identity kit + rules runs ~4 KB) is re-sent on EVERY
        # model call and sets the wire floor compaction cannot
        # go below — attempt 17 died of a 413 at step 5 with the
        # floor above the provider's limit. When a brief is
        # given, the full text is used for the first call only;
        # later calls carry the brief (goal + rules + criteria),
        # and the full text stays on disk in the task dir.
        self.task_brief = task_brief
        self.control_check = control_check
        # Per-task tool subsetting (v0.8): the keyless endpoint
        # rejects oversized bodies (HTTP 413); a spec run sends
        # only the schemas its spec calls for. None = full set.
        self.tool_names = tool_names
        # v0.5 spec mode: optional deterministic finish guard —
        # callable(steps_so_far, finish_args) -> rejection str | None.
        self.finish_guard = finish_guard
        # v1.0.33 (round-18 fix 4): optional deterministic
        # verified close — callable(state) ->
        # (summary, outputs) | None, consulted after every
        # tool step and at stop paths. Spec mode supplies
        # it: when every criterion verifies by reading the
        # repo, the spec closes without waiting for a
        # model finish (format-b's files were correct at
        # step 2; the run timed out at 600s).
        self.verified_close = verified_close
        # v1.0.15 (class 1): the router is kept when the loop
        # builds it, so checkpoints can carry the route audit
        # tail — round 2's traces recorded only the final
        # serving provider, which left the starvation partly
        # undiagnosable after the fact.
        self.router = None
        self._finish_only = False
        self._audit_seen = 0
        if model_call is not None:
            self.model_call = model_call
        else:
            router = Router(config)
            self.router = router
            self.model_call = self._router_model_call(router)
            # v1.0.22: route health persists across processes
            # (route_health.json beside the task store) — a
            # fresh task process restores the cooldowns the
            # last one earned instead of re-paying a 429
            # round-trip against every cooling route.
            self._load_route_health()

    # ---------- route health persistence (v1.0.22) ----------
    @property
    def _route_health_path(self):
        return os.path.join(self.workspace_root, "route_health.json")

    def _load_route_health(self):
        try:
            with open(self._route_health_path) as f:
                self.router.restore_health(json.load(f))
        except Exception:
            pass  # no file yet, or unreadable: health starts fresh

    def _persist_route_health(self):
        if self.router is None:
            return
        try:
            tmp = self._route_health_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self.router.health_snapshot(), f)
            os.replace(tmp, self._route_health_path)
        except Exception:
            pass  # persistence must never kill the loop

    # ---------- default model call: Router-backed ----------
    @staticmethod
    def _router_model_call(router):
        def call(messages, tools):
            try:
                out = router.complete(messages, tools=tools, category="task")
            except AllProvidersFailed as e:
                # Distinguish "network down" (every attempt status 0)
                # from a real provider failure: both are WAITING
                # states for a durable task, never silent failures.
                # The waiting messages are PLAIN (seamless law):
                # the provider detail stays in the exception and
                # the audit, never in the record's user-visible text.
                text = str(e)
                now = time.time()
                unlocks = [u for u in router.cooldowns.values() if u > now]
                retry_at = min(unlocks) if unlocks else now + 60
                if ", 0)" in text or text.rstrip().endswith(", 0)]"):
                    raise WaitingNetworkError(retry_at, "network unreachable")
                if unlocks:
                    raise WaitingRouteError(retry_at,
                                            "waiting — continues automatically")
                raise
            if out.get("queued"):
                raise WaitingRouteError(out.get("retry_at"),
                                        out.get("text", "waiting — continues automatically"))
            msg = out["message"]
            calls = []
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function", {})
                raw = fn.get("arguments", "{}")
                try:
                    args = json.loads(raw) if isinstance(raw, str) else (raw or {})
                    malformed = None
                except ValueError as e:
                    args, malformed = {}, f"native tool_call arguments did not parse: {e}"
                calls.append({"id": tc.get("id", ""), "name": fn.get("name", ""),
                              "args": args, "malformed": malformed})
            return {"content": msg.get("content"), "tool_calls": calls or None,
                    "provider": out.get("provider")}
        return call

    # Plain-text replies get this many nudges before the run
    # stops. One was too few for long browser work: the 20B
    # brain narrates a discouragement, gets nudged, and very
    # often recovers into productive tool steps (v0.8 X proof —
    # attempts repeatedly ended one nudge after a wobble).
    MAX_PLAIN_TEXT_NUDGES = 3

    # Plain-text narration recovery (v1.0.17, battery fix
    # 2): the malformed-call repair re-ask extends to the
    # NO-CALL case. Round 4's dominant failure was eleven
    # pauses after exactly three plain-text replies with
    # zero tool calls — the weak model narrates actions
    # instead of calling tools, three times, and the loop
    # paused honestly. Three plain-text replies with zero
    # tool calls now earn ONE bounded repair re-ask
    # restating the tool format (with a concrete example),
    # instead of a pause. After that repair, the plain-text
    # nudges run again from zero; a second run of three
    # still stops honestly — the repair is a second chance,
    # not an open loop.
    MAX_NARRATION_REPAIRS = 1

    NARRATION_REPAIR_TEXT = (
        "You have now replied three times in plain text "
        "without calling any tool, so nothing has been "
        "executed and there is nothing to finish. Actions "
        "happen ONLY through a real tool call. Emit ONE "
        "valid native tool call now — or, if you cannot emit "
        "native calls, exactly one fenced JSON block like:\n"
        "```json\n"
        "{\"tool\": \"read_file\", \"args\": "
        "{\"path\": \"notes.txt\"}}\n"
        "```\n"
        "Pick the tool this task actually needs first — read "
        "the file it names, open the page it points at, "
        "write the file it asks for — and do it. Do not "
        "describe what you will do; do it.")

    # Pseudo-tool-call text (v1.0.15, class 3): a reply that
    # writes a tool call as text gets ONE explicit steer
    # (emit it for real); a second one stops the run
    # honestly — the model has been told exactly how to act
    # and is still narrating.
    MAX_PSEUDO_CALLS = 2

    # Malformed-call recovery (v1.0.16, class 2): a call
    # shape (the tool it named + the parse failure's
    # category) earns ONE repair re-ask showing the specific
    # format error; the first malformed attempt never counts
    # toward a stop. Only a malformed call AFTER its shape's
    # repair re-ask counts as a strike; this many strikes
    # stop the run honestly, with the repairs on the record.
    # Round 3's dominant failure was six identical two-strike
    # stops from the weakest keyless brain — the first
    # malformation and its failed repair ended tasks that a
    # bounded second chance would have let recover.
    MAX_MALFORMED_STRIKES = 2

    # Derailment breaker (v1.0.15, classes 3 + 5): after
    # this many consecutive steps with no progress (no file
    # changed, no new information), steer back to the task's
    # own unfinished work; after twice that, stop honestly
    # instead of burning the budget on repetition.
    UNPRODUCTIVE_STEER = 4
    UNPRODUCTIVE_STOP = 8

    # History budget for the model's view (v0.8): the keyless
    # anonymous endpoint 413s oversized request bodies, and a long
    # browser run accumulates an observation per step. Older
    # observations are compacted to stubs in the model's view —
    # the on-disk trace always keeps the full record.
    HISTORY_BUDGET_CHARS = 9500
    KEEP_FULL_OBSERVATIONS = 1

    @staticmethod
    def _compact_history(messages):
        def size(m):
            c = m.get("content")
            n = len(c) if isinstance(c, str) else 0
            if m.get("tool_calls"):
                # Assistant tool-call messages carry their
                # arguments on the wire too — count them, or the
                # budget lies (v0.8 X attempt 2 died of 413 with
                # the budget reporting headroom).
                n += len(json.dumps(m["tool_calls"]))
            return n

        total = sum(size(m) for m in messages)
        if total <= TaskLoop.HISTORY_BUDGET_CHARS:
            return
        obs_idx = [i for i, m in enumerate(messages)
                   if m.get("role") == "tool"
                   or (m.get("role") == "user"
                       and isinstance(m.get("content"), str)
                       and m["content"].startswith("Tool result ("))]
        for i in obs_idx[:-TaskLoop.KEEP_FULL_OBSERVATIONS] or []:
            c = messages[i].get("content") or ""
            if len(c) <= 190:
                continue
            # (v1.0.64) A sentinel denial is a repair
            # instruction (the allowed tool list), not
            # evidence: stubbing it mid-run loses the
            # very list the model must repair from.
            if c.startswith("SENTINEL DENIED"):
                continue
            # Evidence tokens survive the stub: grounding gates
            # judge URLs/dates against message history, so a stub
            # that drops them makes a grounded finish look
            # invented (1.0.74: read_file evidence compacted out,
            # its own URLs then bounced as ungrounded).
            kept = []
            for u in _URL_RE.findall(c):
                if u.rstrip(".,;") not in kept:
                    kept.append(u.rstrip(".,;"))
            for start, end, _iso in extract_dates(c):
                span = c[start:end]
                if span not in kept:
                    kept.append(span)
            tail = (" [evidence kept: " + "; ".join(kept[:8]) + "]"
                    if kept else "")
            messages[i] = dict(
                messages[i],
                content=c[:130] + " …[compacted — full result is in "
                                  "the task trace]" + tail[:500])
            total -= len(c) - len(messages[i]["content"])
            if total <= TaskLoop.HISTORY_BUDGET_CHARS:
                break
        if total > TaskLoop.HISTORY_BUDGET_CHARS:
            # Still over: stub OLD assistant prose. The 20B brain
            # narrates as it works; ten steps of narration alone
            # crossed the keyless body limit in the v0.8 X proof
            # (attempt 7 died at step 10 with every observation
            # already stubbed). Recent replies stay full.
            for m in messages[2:-3]:
                if total <= TaskLoop.HISTORY_BUDGET_CHARS:
                    break
                c = m.get("content")
                if m.get("role") == "assistant" \
                        and isinstance(c, str) and len(c) > 220:
                    m["content"] = (c[:160] + " …[earlier reply "
                                    "compacted]")
                    total -= len(c) - len(m["content"])
        if total > TaskLoop.HISTORY_BUDGET_CHARS:
            # Still over: shrink OLD assistant tool-call arguments
            # (the results already carry the outcomes; the trace
            # keeps the true record). Pairing stays valid — the
            # call ids and names are untouched.
            for m in messages[2:-4]:
                if total <= TaskLoop.HISTORY_BUDGET_CHARS:
                    break
                for tc in m.get("tool_calls") or []:
                    fn = tc.get("function") or {}
                    args = fn.get("arguments")
                    if isinstance(args, str) and len(args) > 60:
                        total -= len(args) - 2
                        fn["arguments"] = "{}"

    # Hard wire cap for the keyless route (v0.8): the anonymous
    # endpoint accepted a 12,081-byte body and rejected 16,102
    # bytes in direct probes. Content-char budgets kept lying
    # (JSON structure, roles and tool-call payloads ride along),
    # so the loop now measures the actual request body and
    # compacts until it fits — the trace keeps the full record.
    WIRE_CAP_BYTES = 14800

    @staticmethod
    def _wire_size(messages, schemas):
        body = {"model": "openai-fast", "messages": messages,
                "tools": schemas or [], "tool_choice": "auto"}
        return len(json.dumps(body))

    @staticmethod
    def _compact_aggressive(messages):
        """Second-stage compaction, driven by the measured wire
        size: stub ALL assistant prose beyond the last two
        messages, shrink every older tool-call's arguments, and
        truncate the newest observation if it alone is huge."""
        for m in messages[2:-2]:
            c = m.get("content")
            if m.get("role") == "assistant" \
                    and isinstance(c, str) and len(c) > 140:
                m["content"] = c[:120] + " …[compacted]"
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                args = fn.get("arguments")
                if isinstance(args, str) and len(args) > 60:
                    fn["arguments"] = "{}"
        # Truncate the newest long OBSERVATION — never the task
        # itself. The first user message IS the job (for spec runs
        # it carries the whole copy-exact work plan); cutting it to
        # 2400 chars silently amputates the plan mid-run — the
        # model then improvises calls with empty arguments because
        # the instructions literally left its view (root cause of
        # the 2026-11-26 login-walkthrough attempts 2-3 failures:
        # call 1 fit under the cap and ran perfectly; from call 2
        # the added history crossed it and the plan was cut).
        first_user = next((i for i, m in enumerate(messages)
                           if m.get("role") == "user"), None)
        for j in range(len(messages) - 1, -1, -1):
            if j == first_user:
                continue
            m = messages[j]
            if m.get("role") in ("tool", "user") \
                    and isinstance(m.get("content"), str) \
                    and len(m["content"]) > 2400:
                m["content"] = (m["content"][:2400] +
                                " …[truncated to fit the route's "
                                "request limit]")
                break

    @staticmethod
    def _trim_history(messages, schemas, cap):
        """Last resort for long runs: DELETE the oldest
        assistant+result groups from the model's view. Stub
        residue grows ~400 bytes/step no matter how tight the
        stubs are (v0.8 X attempt 9 died at step 17 fully
        stubbed); a 70-step browser run fits only if old groups
        leave. The page holds the live state (she re-reads it —
        refs are per-read anyway) and the on-disk trace keeps
        the full record. The last three groups always stay."""
        def groups():
            idx, cur = [], []
            for i in range(2, len(messages)):
                if messages[i].get("role") == "assistant" and cur:
                    idx.append(cur)
                    cur = []
                cur.append(i)
            if cur:
                idx.append(cur)
            return idx

        while TaskLoop._wire_size(messages, schemas) > cap:
            gs = groups()
            if len(gs) <= 3:
                return
            drop = set(gs[0])
            messages[:] = [m for i, m in enumerate(messages)
                           if i not in drop]

    def _call_model(self, messages):
        self._compact_history(messages)
        if self.pace_seconds > 0 and self._last_call_ts:
            wait = self.pace_seconds - (time.time() - self._last_call_ts)
            if wait > 0:
                time.sleep(wait)
        self._last_call_ts = time.time()
        schemas = tasktools.schemas_for(self.tool_names)
        if getattr(self, "_finish_only", False):
            schemas = [sc for sc in schemas
                       if (sc.get("function") or {})
                       .get("name") == "finish"] or schemas
        if self.tool_names is not None:
            # Spec runs ride the keyless route: send the
            # description-stripped schemas (see compact_schemas).
            schemas = tasktools.compact_schemas(schemas)
            if self._wire_size(messages, schemas) > self.WIRE_CAP_BYTES:
                self._compact_aggressive(messages)
            if self._wire_size(messages, schemas) > self.WIRE_CAP_BYTES:
                self._trim_history(messages, schemas,
                                   self.WIRE_CAP_BYTES)
        # (v1.0.46, round-31 waiting_route recovery) All
        # routes cooling down parks the task for a later
        # resume — on a long archive task (battery #3: five
        # waiting_route parks) the route often recovers
        # inside the run's own wall, and parking throws
        # that recovery away. Wait in-run, bounded: a
        # single wait up to ROUTE_WAIT_SINGLE_CAP, at most
        # ROUTE_WAIT_TOTAL_CAP waited per run, then the
        # waiting state parks exactly as before. The wait
        # invents no capacity — it only spends wall the
        # task already owns, and the checkpoint/resume
        # path is untouched when the cap is spent.
        while True:
            try:
                return self._brain_lane_call(
                    messages, schemas)
            except (WaitingRouteError,
                    WaitingNetworkError) as e:
                if not e.retry_at:
                    # No known recovery time: park as
                    # before rather than guessing a wait.
                    raise
                now = self.clock()
                wait = e.retry_at - now
                waited = getattr(self, "_route_waited", 0.0)
                if wait <= 0:
                    # Recovery time already passed and the
                    # route still refuses: park, don't
                    # spin waiting on a stale timestamp.
                    raise
                if wait > self.ROUTE_WAIT_SINGLE_CAP \
                        or waited + wait \
                        > self.ROUTE_WAIT_TOTAL_CAP:
                    raise
                self._route_waited = waited + wait
                self._sleep(wait + 1.0)

    def _brain_lane_call(self, messages, schemas):
        """(v1.0.60, round-45 multitask 1/5 + timeouts)
        BRAIN PACING: parallel task processes fired
        model calls simultaneously at the same routes
        — 429/cooldown churn made each call slower
        than serial. A cross-process slot lane (2
        concurrent brain calls by default, the host
        mirror of Android BrainLane) paces brains
        while browser/fetch steps stay parallel.
        Bounded wait: past the cap the call proceeds
        unlocked — pacing must never deadlock a task.
        Scripted models (tests) bypass: router only.
        FREEAGENT_BRAIN_LANE_SLOTS=0 disables."""
        if self.router is None:
            return self.model_call(messages, schemas)
        try:
            slots = int(os.environ.get(
                "FREEAGENT_BRAIN_LANE_SLOTS", "2"))
        except ValueError:
            slots = 2
        if slots <= 0:
            return self.model_call(messages, schemas)
        try:
            import fcntl
            lane_dir = os.path.join(
                browsertools.freeagent_home(),
                "brain-lane")
            os.makedirs(lane_dir, mode=0o700,
                        exist_ok=True)
        except Exception:
            return self.model_call(messages, schemas)
        deadline = time.time() + 180
        held = None
        while held is None and time.time() < deadline:
            for i in range(slots):
                try:
                    fd = os.open(
                        os.path.join(
                            lane_dir, f"slot-{i}.lock"),
                        os.O_CREAT | os.O_RDWR, 0o600)
                    fcntl.flock(
                        fd, fcntl.LOCK_EX
                        | fcntl.LOCK_NB)
                    held = fd
                    break
                except OSError:
                    try:
                        os.close(fd)
                    except Exception:
                        pass
            if held is None:
                time.sleep(0.5)
        try:
            return self.model_call(messages, schemas)
        finally:
            if held is not None:
                try:
                    fcntl.flock(held, fcntl.LOCK_UN)
                    os.close(held)
                except Exception:
                    pass

    # ---------- sandbox state: baseline / produced ----------
    # (v1.0.14, battery fixes 1 + 2.) Verify-by-state needs to
    # know what THIS run actually did: a fingerprint snapshot
    # of the sandbox at run start (the baseline — fixtures a
    # task was handed are in it), refreshed after every tool
    # step. `produced` = files new or changed against the
    # baseline; `changed_step` = the step that last changed
    # each. .git internals are not work products and are
    # never fingerprinted.
    _HASH_CAP = 8 * 1024 * 1024

    @staticmethod
    def _fingerprint(path):
        try:
            st = os.stat(path)
        except OSError:
            return None
        if st.st_size > TaskLoop._HASH_CAP:
            return f"{st.st_size}:{st.st_mtime_ns}"
        try:
            h = hashlib.sha256()
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(65536), b""):
                    h.update(chunk)
            return h.hexdigest()
        except OSError:
            return None

    @staticmethod
    def _snapshot(task_dir):
        out = {}
        for root, dirs, files in os.walk(task_dir):
            dirs[:] = sorted(d for d in dirs if d != ".git")
            for fn in sorted(files):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, task_dir)
                fp = TaskLoop._fingerprint(full)
                if fp is not None:
                    out[rel] = fp
        return out

    def _refresh_produced(self, state, step_no):
        """Diff the sandbox against the baseline after a tool
        step: refresh `produced` and stamp the step that last
        changed each produced file."""
        current = self._snapshot(state["task_dir"])
        baseline = state.get("baseline") or {}
        last_seen = state.get("_last_fp") or {}
        produced = state.setdefault("produced", [])
        changed_step = state.setdefault("changed_step", {})
        for rel, fp in current.items():
            if baseline.get(rel) != fp and rel not in produced:
                produced.append(rel)
            if last_seen.get(rel) != fp \
                    and baseline.get(rel) != fp:
                # This step is the latest one to change it.
                changed_step[rel] = step_no
        state["_last_fp"] = current
        produced.sort()

    def _plan_evidence(self, state):
        """Files this run produced — the evidence a plan
        item naming a file artifact is judged against
        (v1.0.44). Produced set plus the sandbox snapshot:
        a file written before a resume still stands."""
        evidence = list(state.get("produced") or [])
        # (v1.0.45) Verification-after-plan evidence: a
        # run_python/run tool step after the last
        # plan_note evidences a verify/check plan item
        # (summary-a verified word counts, then bounced
        # on "Verify with word count" until budget death).
        steps = state.get("steps") or []
        last_plan = -1
        for i, st in enumerate(steps):
            tool = st.tool if hasattr(st, "tool") \
                else st.get("tool")
            if tool == "plan_note":
                last_plan = i
        for st in steps[last_plan + 1:]:
            tool = st.tool if hasattr(st, "tool") \
                else st.get("tool")
            if tool in ("run_python", "run", "run_command"):
                evidence.append("__verified_after_plan__")
                break
        try:
            evidence += list(
                self._snapshot(state["task_dir"]).keys())
        except Exception:
            pass
        return evidence

    def _derive_browser_domains(self, state):
        """Fix 5 (v1.0.14): the core Sentinel's browser
        allowlist is derived from the job's own words, as the
        device runner has done since v1.0.3 — a spec context
        that already names domains keeps them; the derivation
        only adds what the job itself authorises.

        (v1.0.17, battery fix 3) The derivation must ALSO
        land in the browser handlers' runtime context
        (tasktools.set_browser_domains): the Sentinel reads
        its spec_context, but the handlers enforce the same
        allowlist again from browsertools._CONTEXT, which is
        pushed once at construction — BEFORE this derivation
        runs. Round 4 proved the break: the checkpoint's
        browser_domains were populated while every
        browser_open was denied by the handler with "(none
        authorised)". The re-push also closes a cross-task
        leak: the module-global handler context otherwise
        keeps a previous task's domains for a task that
        authorised none."""
        existing = self.sentinel.spec_context.get(
            "browser_domains") or []
        derived = tasktools.derive_browser_domains(
            state["task_text"])
        merged = list(existing) + [d for d in derived
                                   if d not in existing]
        if merged:
            self.sentinel.spec_context["browser_domains"] = merged
        tasktools.set_browser_domains(merged)
        state["browser_domains"] = merged
        # (v1.0.26, fix 2) The per-task browser-open wall
        # budget rides the checkpoint into the handler
        # context — a resumed run keeps what it spent.
        browsertools.set_context(
            {"browser_open_spent":
             float(state.get("browser_open_spent") or 0.0)})

    # ---------- checkpointing (v0.4 durable tasks) ----------
    def _checkpoint(self, state):
        # v1.0.22: every checkpoint also persists the router's
        # health, so the NEXT process (the next battery task,
        # a resume) inherits the cooldowns this one earned.
        self._persist_route_health()
        if self.on_checkpoint is None:
            return
        # v1.0.15 (class 1): fold the router's audit tail
        # into the record (bounded, metadata only — provider
        # + outcome, never content), so a parked task's
        # record shows what every route actually did.
        if self.router is not None:
            fresh = self.router.audit[self._audit_seen:]
            self._audit_seen = len(self.router.audit)
            ev = state.setdefault("route_events", [])
            ev.extend({"provider": e.provider, "outcome": e.outcome}
                      for e in fresh)
            del ev[:-100]
        snap = {
            "task_id": state["task_id"], "task_text": state["task_text"],
            "task_dir": state["task_dir"],
            "messages": state["messages"],
            "steps": [vars(s) for s in state["steps"]],
            "iterations_done": state["iterations_done"],
            "total_chars": state["total_chars"],
            "reframed": state["reframed"], "nudged": state["nudged"],
            "provider": state.get("provider"),
            "route_events": list(state.get("route_events", [])),
            # v1.0.14 finish-landing state: the baseline the
            # produced-diff judges against, the pending finish
            # (her own completion statement, applicable without
            # a model call), and the resume steer flag.
            "baseline": state.get("baseline"),
            "baseline_late": state.get("baseline_late", False),
            "produced": state.get("produced", []),
            "changed_step": state.get("changed_step", {}),
            "pending_finish": state.get("pending_finish"),
            "resume_steered": state.get("resume_steered", False),
            # Resume deliverable audit: whether this task
            # demands a prose deliverable a resume must
            # judge from state, and the exact gaps last
            # named — a second resume re-names the same
            # gaps, never re-browses evidenced work.
            "resume_deliverable": state.get(
                "resume_deliverable", False),
            "resume_gaps": list(state.get("resume_gaps")
                                or []),
            "resume_bounces": state.get("resume_bounces", 0),
            "resume_audit_rejection": state.get(
                "resume_audit_rejection"),
            "resume_gap_steered_for": state.get(
                "resume_gap_steered_for"),
            # v1.0.16: the consistency bounce ledger (class
            # 1) and the malformed-call repair ledger
            # (class 2) ride the checkpoint — a resumed run
            # keeps the verdicts its earlier segment earned.
            "consistency_bounces": state.get(
                "consistency_bounces", 0),
            "consistency_bounce_sigs": state.get(
                "consistency_bounce_sigs", []),
            "malformed_repairs": list(
                state.get("malformed_repairs", [])),
            "malformed_strikes": state.get(
                "malformed_strikes", 0),
            # v1.0.17: the degenerate-finish bounce ledger
            # (fix 1) and the narration-repair count (fix 2)
            # ride the checkpoint for the same reason — a
            # resumed run must not re-grant a spent bounce
            # or a spent repair.
            "degenerate_bounces": state.get(
                "degenerate_bounces", 0),
            # v1.0.42: the mechanical format/provenance
            # bounce ledger rides the checkpoint too.
            "format_bounces": state.get(
                "format_bounces", 0),
            "plan": state.get("plan", []),
            "plan_bounces": state.get("plan_bounces", 0),
            "research_bounces": state.get(
                "research_bounces", 0),
            "selfimprove_bounces": state.get(
                "selfimprove_bounces", 0),
            "report_write_failed": state.get(
                "report_write_failed", False),
            "enumeration_steered": state.get(
                "enumeration_steered", False),
            "narration_repairs": state.get(
                "narration_repairs", 0),
            # v1.0.18: the verify steer (class 5), the
            # premise steer (class 7), and the no-call
            # reply record (classes 1 + 2) ride the
            # checkpoint for the same reason — a resumed
            # run must not re-steer, re-repair, or forget
            # which replies it already gave.
            "verify_steered": state.get(
                "verify_steered", False),
            "premise_steered": state.get(
                "premise_steered", False),
            "no_call_texts": list(
                state.get("no_call_texts", [])),
            # v1.0.19: the run-wide no-call unit counts
            # (fix 1) ride the checkpoint for the same
            # reason — a resumed run must not forget
            # which lines it already repeated.
            "no_call_unit_counts": dict(
                state.get("no_call_unit_counts", {})),
            # v1.0.22: the schema-escalation flag rides the
            # checkpoint — a resumed run keeps the full set
            # its earlier segment escalated to.
            "schemas_escalated": state.get(
                "schemas_escalated", False),
            # v1.0.24: the search-open steer ledger rides
            # the checkpoint for the same reason — a
            # resumed run must not re-spend a spent steer.
            "search_open_steered": state.get(
                "search_open_steered", 0),
            "search_open_steered_at": state.get(
                "search_open_steered_at", 0),
            "browser_domains": state.get("browser_domains", []),
            "browser_open_spent": state.get(
                "browser_open_spent", 0.0),
            "evidence_steered": state.get(
                "evidence_steered", False),
            "coverage_steered": state.get(
                "coverage_steered", False),
            "compute_steered": state.get("compute_steered", 0),
            "wall_steered": state.get("wall_steered", 0),
            "wall_steered_at": state.get(
                "wall_steered_at", 0),
            "verify_recovery_steered": state.get(
                "verify_recovery_steered", False),
            "verify_recovery_failed_at": state.get(
                "verify_recovery_failed_at", 0),
            "dated_coverage_steered": state.get(
                "dated_coverage_steered", False),
            "dated_items_steered": state.get(
                "dated_items_steered", False),
            "dated_second_steered": state.get(
                "dated_second_steered", False),
            "notfound_steered": state.get(
                "notfound_steered", 0),
            "notfound_steered_at": state.get(
                "notfound_steered_at", 0),
            # v1.0.33 ledgers (round-18 fixes 1 + 6).
            "code_steered": state.get("code_steered", False),
            "generic_steered": state.get("generic_steered", False),
            "combine_steered": state.get(
                "combine_steered", False),
            "route_bounces": state.get("route_bounces", 0),
            "preserved_reply": state.get("preserved_reply"),
            "started_at": state.get("started_at"),
            "det_rejections": list(
                state.get("det_rejections") or []),
            # v1.0.63 repair: keyless-API candidate +
            # evidence ride the checkpoint — a resumed
            # run must not refetch or lose grounding.
            "api_candidate": state.get("api_candidate"),
            "api_evidence": list(
                state.get("api_evidence") or []),
            "ts": self.clock(),
        }
        try:
            self.on_checkpoint(snap)
        except Exception:
            pass  # checkpointing must never kill the loop itself

    def _control(self):
        if self.control_check is None:
            return "run"
        try:
            return self.control_check() or "run"
        except Exception:
            return "run"

    # ---------- recursive learning (v1.0.17, fix 6) ----------
    def _lessons_block(self):
        """The lessons snapshot for this task's prompt, frozen
        at task start (the device freezes its memory snapshot
        the same way). Empty when the loop runs without a
        lesson store, or she has no lessons yet."""
        if not self.lessons_path:
            return ""
        try:
            block = lessons_mod.LessonStore(
                self.lessons_path).snapshot_block()
        except Exception:
            block = ""
        # Slice D wiring (1.0.88): adopted harness
        # components ride the same frozen snapshot.
        try:
            from . import selfimprove
            hblock = selfimprove.harness_block(
                self.lessons_path)
        except Exception:
            hblock = ""
        return "\n\n".join(
            b for b in (block, hblock) if b)

    def _reflect_outcome(self, state, result, summary=""):
        """The post-task reflection pass: write a lesson per
        failure shape this trace exhibits, then verify the
        lesson set against this outcome. Never raises and
        never changes the result — reflection must not break
        a task."""
        if not self.lessons_path:
            return
        try:
            if isinstance(result, str):
                status, summary_text = result, summary
            else:
                status, summary_text = result.status, result.summary
            store = lessons_mod.LessonStore(self.lessons_path)
            outcome = lessons_mod.reflect(
                store, state["task_id"], state["task_text"],
                [vars(s) for s in state["steps"]], status,
                summary_text,
                route_events=list(state.get("route_events", [])))
            # Slice D wiring (1.0.88): lessons this task
            # wrote become harness proposals, gated +
            # held-out probed before any adoption; a
            # refusal journals, bounds never weaken.
            written = set(outcome.get("written") or [])
            if written:
                from . import selfimprove
                fresh = [l for l in store.active()
                         if l.get("id") in written]
                selfimprove.harness_cycle(
                    self.lessons_path, fresh)
        except Exception:
            pass

    # ---------- the loop ----------
    def run(self, task_text, task_id=None, task_dir=None):
        if task_id is None:
            task_id, task_dir = sandbox.make_task_dir(self.workspace_root)
        elif task_dir is None:
            task_dir = os.path.join(self.workspace_root, task_id)
        os.makedirs(task_dir, exist_ok=True)
        # Lane pre-flight (1.0.75): banned-lane execution
        # intent refuses deterministically BEFORE any model
        # call or tool runs; research/own-name work passes.
        _lane = lane_preflight.classify(task_text)
        if _lane["verdict"] == "refuse":
            return TaskResult(
                status="done",
                summary=lane_preflight.refusal_text(_lane),
                task_dir=task_dir, task_id=task_id,
                steps=[], provider=None)
        baseline = self._snapshot(task_dir)
        state = {
            "task_id": task_id, "task_text": task_text, "task_dir": task_dir,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT
                 + "\nToday is "
                 + time.strftime("%d %B %Y",
                                 time.gmtime(self.clock()))
                 + " (UTC); 'open now' = after today."
                 + skills.skills_prompt(task_text)},
                {"role": "user", "content": task_text},
            ],
            "steps": [], "iterations_done": 0, "total_chars": 0,
            "reframed": False, "nudged": 0, "provider": None,
            "route_events": [],
            # v1.0.14: verify-by-state + finish-landing state.
            "baseline": baseline, "baseline_late": False,
            "produced": [], "changed_step": {},
            "pending_finish": None, "resume_steered": False,
            "resume_deliverable": False, "resume_gaps": [],
            "resume_bounces": 0,
            # v1.0.16 ledgers (classes 1 + 2).
            "consistency_bounces": 0,
            "consistency_bounce_sigs": [],
            "malformed_repairs": [], "malformed_strikes": 0,
            # v1.0.17 ledgers (fixes 1 + 2).
            "degenerate_bounces": 0, "narration_repairs": 0,
            # v1.0.42 ledger (round-27 mechanical gates).
            "format_bounces": 0,
            # v1.0.43 false-completion gate: recorded plan,
            # its bounce ledger, and the report-write flag.
            "plan": [], "plan_bounces": 0,
            "research_bounces": 0,
            "selfimprove_bounces": 0,
            "report_write_failed": False,
            "enumeration_steered": False,
            # v1.0.18 ledgers (classes 1 + 2 + 5 + 7).
            "verify_steered": False, "premise_steered": False,
            "no_call_texts": [],
            # v1.0.19 ledger (fix 1).
            "no_call_unit_counts": {},
            # v1.0.22: schema-subset escalation — set the
            # first time a call names a real tool outside the
            # sent subset (or an unknown tool earns its
            # repair); the loop then sends the full set.
            "schemas_escalated": False,
            # v1.0.24 ledger (battery fix 4): the
            # search-open steers spent so far, and the
            # listing-search count the last one fired at.
            "search_open_steered": 0, "search_open_steered_at": 0,
            # v1.0.26 ledgers: browser-open wall spent,
            # evidence-suffices + compute-first steers.
            "browser_open_spent": 0.0,
            "evidence_steered": False, "coverage_steered": False,
            "compute_steered": 0,
            "wall_steered": 0, "wall_steered_at": 0,
            "verify_recovery_steered": False,
            "verify_recovery_failed_at": 0,
            "dated_coverage_steered": False,
            "dated_items_steered": False,
            "dated_second_steered": False,
            "notfound_steered": 0, "notfound_steered_at": 0,
            "code_steered": False, "generic_steered": False,
            "combine_steered": False,
            "route_bounces": 0, "preserved_reply": None,
            # (v1.0.40, round-25 fix 2) Run wall start,
            # for wall-pressure earning; deterministic
            # candidate rejections, for forensics (a
            # candidate that never lands must say why
            # on the record, not vanish).
            "started_at": self.clock(),
            "det_rejections": [],
            "api_candidate": None, "api_evidence": [],
            "_last_fp": dict(baseline),
        }
        # Lessons ride the prompt snapshot, frozen at task
        # start: the block is part of the system message,
        # which the checkpoint stores — a later task's
        # prompt carries whatever the set held when it
        # started, never a moving target.
        block = self._lessons_block()
        if block:
            state["messages"][0] = {
                "role": "system",
                "content": state["messages"][0]["content"]
                + "\n\n" + block}
        self._derive_browser_domains(state)
        try:
            result = self._execute(state)
        except (WaitingRouteError, WaitingNetworkError) as e:
            self._reflect_outcome(
                state,
                "waiting_route"
                if isinstance(e, WaitingRouteError)
                else "waiting_network", str(e))
            raise
        self._reflect_outcome(state, result)
        return result

    def resume(self, snap):
        """Continue a checkpointed task in THIS (new) process. Step
        numbering continues from the checkpoint — completed steps are
        never repeated because the full message state is restored."""
        state = {
            "task_id": snap["task_id"], "task_text": snap["task_text"],
            "task_dir": snap["task_dir"], "messages": snap["messages"],
            "steps": [Step(**s) for s in snap.get("steps", [])],
            "iterations_done": snap.get("iterations_done", 0),
            "total_chars": snap.get("total_chars", 0),
            "reframed": snap.get("reframed", False),
            "nudged": snap.get("nudged", 0),
            "provider": snap.get("provider"),
            "route_events": list(snap.get("route_events") or []),
            # v1.0.14: a pre-1.0.14 checkpoint has no baseline —
            # capture one now and mark it late (the produced
            # check then stands down for this run: files the
            # earlier segment produced are indistinguishable
            # from fixtures, and existence still applies).
            "baseline": snap.get("baseline"),
            "baseline_late": snap.get("baseline") is None,
            "produced": list(snap.get("produced", []) or []),
            "changed_step": dict(snap.get("changed_step", {}) or {}),
            "pending_finish": snap.get("pending_finish"),
            "resume_steered": snap.get("resume_steered", False),
            "resume_deliverable": snap.get(
                "resume_deliverable", False),
            "resume_gaps": list(snap.get("resume_gaps")
                                or []),
            "resume_bounces": snap.get("resume_bounces", 0),
            "resume_audit_rejection": snap.get(
                "resume_audit_rejection"),
            "resume_gap_steered_for": snap.get(
                "resume_gap_steered_for"),
            # v1.0.16 ledgers; pre-1.0.16 checkpoints simply
            # start them empty.
            "consistency_bounces": snap.get(
                "consistency_bounces", 0),
            "consistency_bounce_sigs": snap.get(
                "consistency_bounce_sigs", []),
            "malformed_repairs": list(
                snap.get("malformed_repairs") or []),
            "malformed_strikes": snap.get(
                "malformed_strikes", 0),
            # v1.0.17 ledgers; pre-1.0.17 checkpoints simply
            # start them empty.
            "degenerate_bounces": snap.get(
                "degenerate_bounces", 0),
            "format_bounces": snap.get(
                "format_bounces", 0),
            # v1.0.43: the recorded plan rides the
            # checkpoint, deduped on resume — resume
            # continues it, never re-plans from scratch.
            "plan": planstate.dedupe(
                snap.get("plan") or [])[0],
            "plan_bounces": snap.get("plan_bounces", 0),
            "research_bounces": snap.get(
                "research_bounces", 0),
            "selfimprove_bounces": snap.get(
                "selfimprove_bounces", 0),
            "report_write_failed": snap.get(
                "report_write_failed", False),
            "enumeration_steered": snap.get(
                "enumeration_steered", False),
            "narration_repairs": snap.get(
                "narration_repairs", 0),
            # v1.0.18 ledgers; pre-1.0.18 checkpoints simply
            # start them empty.
            "verify_steered": snap.get(
                "verify_steered", False),
            "premise_steered": snap.get(
                "premise_steered", False),
            "no_call_texts": list(
                snap.get("no_call_texts") or []),
            # v1.0.19 ledger; pre-1.0.19 checkpoints simply
            # start it empty.
            "no_call_unit_counts": dict(
                snap.get("no_call_unit_counts") or {}),
            # v1.0.22: a segment that already escalated to
            # the full schema set keeps it after resume.
            "schemas_escalated": bool(
                snap.get("schemas_escalated", False)),
            # v1.0.24 ledger (battery fix 4); older
            # checkpoints simply start it empty.
            "search_open_steered": snap.get(
                "search_open_steered", 0),
            "search_open_steered_at": snap.get(
                "search_open_steered_at", 0),
            "browser_open_spent": snap.get(
                "browser_open_spent", 0.0),
            "evidence_steered": snap.get(
                "evidence_steered", False),
            "coverage_steered": snap.get(
                "coverage_steered", False),
            "compute_steered": snap.get("compute_steered", 0),
            "wall_steered": snap.get("wall_steered", 0),
            "wall_steered_at": snap.get(
                "wall_steered_at", 0),
            "verify_recovery_steered": snap.get(
                "verify_recovery_steered", False),
            "verify_recovery_failed_at": snap.get(
                "verify_recovery_failed_at", 0),
            "dated_coverage_steered": snap.get(
                "dated_coverage_steered", False),
            "dated_items_steered": snap.get(
                "dated_items_steered", False),
            "dated_second_steered": snap.get(
                "dated_second_steered", False),
            "notfound_steered": snap.get(
                "notfound_steered", 0),
            "notfound_steered_at": snap.get(
                "notfound_steered_at", 0),
            "code_steered": snap.get("code_steered", False),
            "generic_steered": snap.get("generic_steered", False),
            "combine_steered": snap.get(
                "combine_steered", False),
            "route_bounces": snap.get("route_bounces", 0),
            "preserved_reply": snap.get("preserved_reply"),
            "started_at": snap.get("started_at")
            or self.clock(),
            "det_rejections": list(
                snap.get("det_rejections") or []),
            "api_candidate": snap.get("api_candidate"),
            "api_evidence": list(
                snap.get("api_evidence") or []),
        }
        if state["schemas_escalated"]:
            self.tool_names = None
        if state.get("generic_steered"):
            self._finish_only = True
        if state["baseline"] is None:
            state["baseline"] = self._snapshot(state["task_dir"])
        state["_last_fp"] = self._snapshot(state["task_dir"])
        self._derive_browser_domains(state)
        # A demanded prose deliverable puts this resume
        # under the deliverable audit (below) before any
        # close is attempted — a pending finish must not
        # land over gaps the audit names.
        self._refresh_produced(state, len(state["steps"]))
        if _resume_deliverable_audit(state) is not None:
            state["resume_deliverable"] = True
        # ROUTE RECOVERY RESUMES TO FINISH (v1.0.14): if the
        # interrupted segment had already stated completion in
        # her own words with work products on disk, the resume
        # closes the record from that state — no model call is
        # spent re-deciding what she already decided.
        if state["pending_finish"]:
            done = self._try_deterministic_finish(state)
            if done is not None:
                self._persist_trace(done)
                return done
            # The pending finish no longer verifies (outputs
            # gone, guard or grounding refuses): clear it and
            # let the loop work — never close on stale words.
            state["pending_finish"] = None
        # RESUME DELIVERABLE AUDIT: the false-completion
        # probe's report stood written and honest with no
        # pending finish riding the checkpoint, and the
        # resumed run browsed past its own deliverable
        # into the 600s wall, repeatedly. A resume now
        # judges the demanded deliverable from state
        # BEFORE any model call: file present, required
        # sections evidenced, plan items evidenced — zero
        # gaps closes deterministically with no
        # re-browsing; gaps are named exactly and the
        # resumed run fills only those.
        self._refresh_produced(state, len(state["steps"]))
        audit = _resume_deliverable_audit(state)
        if audit is not None:
            state["resume_deliverable"] = True
            gaps = list(audit["gaps"])
            if not gaps:
                done = self._try_deterministic_finish(state)
                if done is not None:
                    self._persist_trace(done)
                    return done
                # The deliverable stands evidenced but a
                # finish gate refuses the close (grounding,
                # format): that refusal is the one exact
                # gap to fill — never a reason to re-browse
                # the evidenced sections.
                gaps = [state.get("resume_audit_rejection")
                        or "the demanded deliverable stands "
                        "evidenced but the finish gates "
                        "refuse the deterministic close"]
            state["resume_gaps"] = gaps
            steer = (
                "This run was interrupted and has now "
                "resumed. The demanded deliverable was "
                "audited from state before any new work; "
                "this gap list replaces any earlier one. "
                "Exact gap(s) still standing: "
                + "; ".join(gaps)
                + ". Fill ONLY these gap(s): do not "
                "re-browse, re-search or rewrite sections "
                "and plan items already evidenced in the "
                "deliverable, and browse only for a named "
                "gap that needs a source. When the gap(s) "
                "are filled in the file, mark the plan "
                "items done and finish with the full "
                "report — the close is judged from the "
                "file, not from new browsing.")
            if not any(
                    (m.get("content") or "") == steer
                    for m in state["messages"]):
                state["messages"].append(
                    {"role": "user", "content": steer})
            state["resume_steered"] = True
        try:
            result = self._execute(state)
        except (WaitingRouteError, WaitingNetworkError) as e:
            self._reflect_outcome(
                state,
                "waiting_route"
                if isinstance(e, WaitingRouteError)
                else "waiting_network", str(e))
            raise
        self._reflect_outcome(state, result)
        return result

    # ---------- finish acceptance (v1.0.14) ----------
    _CODE_EXTS = (".py", ".js", ".ts", ".sh", ".rb", ".go",
                  ".rs", ".java", ".kt", ".php")

    def _check_finish(self, state, args, deterministic=False,
                      count_offence=True):
        """Verify a finish claim against state before the
        completed state is written. Returns (rejection,
        corrected_summary, park): rejection names the
        contradicting evidence and bounces the finish back
        to work; corrected_summary is set only for a
        deterministic close whose sole defect is a date the
        execution evidence contradicts (exactly one verified
        date exists to put in its place — the report uses
        the tool's value); park is set when a finish STILL
        contradicts the run's own steps after its one
        consistency bounce (v1.0.16, class 1) — the caller
        refuses the finish and parks the task with the
        contradiction on the record. count_offence=False
        (the deterministic close) never spends or triggers
        the consistency verdict: the model never saw a
        steer, so its pending words are simply not closed
        on."""
        summary = args.get("summary", "") or ""
        outputs = args.get("outputs", []) or []
        if not deterministic and ("<tool_call>" in summary
                                  or "<arg_key>" in summary):
            return ("your finish summary carries tool-call "
                    "markup — the user receives the summary "
                    "itself, not the call machinery. "
                    "Re-finish with the deliverable text "
                    "only, no <tool_call> or <arg_key> "
                    "tags."), None, None
        # (v1.0.15, class 3) A finish must carry its result:
        # an empty summary — or one whose args carry only an
        # error payload under some other key (browser-a's
        # finish, accepted in round 2 with outputs=[] and no
        # summary at all) — is not a completion.
        if not summary.strip():
            return ("this finish carries no summary — a "
                    "finish must state what was done and what "
                    "was found, in the summary. An empty "
                    "summary, or args carrying only an error "
                    "payload, is not a result: do the work, "
                    "then finish with the summary."), None, None
        # (v1.0.65, round-50 audit probe) REPORT-BODY
        # GROUNDING, ahead of the page-field/plan gates:
        # a produced report file carrying figures/names
        # no step showed bounces naming them, so the
        # repair rewrites the artifact itself from
        # evidence instead of parking over an ungrounded
        # file. Two bounces, then park honest. The
        # deterministic close never spends the ledger.
        report_bad = _report_body_grounding_defect(
            state, outputs)
        if report_bad:
            if count_offence and state.get(
                    "report_bounces", 0) >= 2:
                return None, None, (
                    "the finish still stands over an "
                    "ungrounded report file: "
                    + report_bad)
            if count_offence:
                state["report_bounces"] = state.get(
                    "report_bounces", 0) + 1
            return (report_bad + ".", None, None)
        # (v1.0.57, round-42 self-improve probe)
        # OFF-TOPIC NARRATE BOUNCE: canonical B tool
        # grounding or bounce once; second park honest.
        bc_defect = _broken_code_finish_defect(state, summary)
        if bc_defect:
            if deterministic:
                return (bc_defect + ".", None, None)
            if count_offence and state.get(
                    "brokencode_bounces", 0) >= 2:
                return None, None, (
                    "the finish still claims completion over "
                    "broken code: " + bc_defect)
            if count_offence:
                state["brokencode_bounces"] = state.get(
                    "brokencode_bounces", 0) + 1
            return (bc_defect + ".", None, None)
        stale_defect = _stale_execution_finish_defect(
            state, summary)
        if stale_defect:
            if deterministic:
                return (stale_defect + ".", None, None)
            if count_offence and state.get(
                    "staleexec_bounces", 0) >= 2:
                return None, None, (
                    "the finish still closes on stale "
                    "execution evidence: " + stale_defect)
            if count_offence:
                state["staleexec_bounces"] = state.get(
                    "staleexec_bounces", 0) + 1
            return (stale_defect + ".", None, None)
        si_defect = _selfimprove_finish_defect(state, summary)
        if si_defect and not deterministic:
            if count_offence and state.get(
                    "selfimprove_bounces", 0) >= 1:
                return None, None, (
                    "the finish still does not carry the "
                    "canonical self-improvement account: "
                    + si_defect)
            if count_offence:
                state["selfimprove_bounces"] = state.get(
                    "selfimprove_bounces", 0) + 1
            return (si_defect + ".", None, None)
        # (v1.0.59, round-44 route probe) OFF-TOPIC
        # ROUTE BOUNCE: canonical bounds or bounce
        # once; deterministic candidates about another
        # topic are refused, never landed.
        pf_defect = _page_fact_finish_defect(
            state, summary)
        if pf_defect:
            if deterministic:
                return (pf_defect + ".", None, None)
            if count_offence and state.get(
                    "pagefact_bounces", 0) >= 1:
                return None, None, (
                    "the finish still does not carry "
                    "the asked page field: " + pf_defect)
            if count_offence:
                state["pagefact_bounces"] = state.get(
                    "pagefact_bounces", 0) + 1
            return (pf_defect + ".", None, None)
        route_defect = _route_finish_defect(state, summary)
        if route_defect:
            if deterministic:
                return (route_defect + ".", None, None)
            if count_offence and state.get(
                    "route_bounces", 0) >= 1:
                return None, None, (
                    "the finish still does not carry the "
                    "canonical route-hang bounds: "
                    + route_defect)
            if count_offence:
                state["route_bounces"] = state.get(
                    "route_bounces", 0) + 1
            return (route_defect + ".", None, None)
        # (v1.0.43) FALSE-COMPLETION GATE: completion only
        # at zero open plan items with the final report
        # delivered and no failed report write standing —
        # never on a file write, checkpoint or budget
        # boundary. Two bounces naming the remaining work;
        # a third finish over open items parks honestly
        # with the remaining list. The deterministic close
        # never spends the ledger: a candidate over open
        # items simply does not land.
        plan_failures = planstate.completion_failures(
            state.get("plan") or [], summary,
            report_delivered=True,
            report_write_failed=bool(
                state.get("report_write_failed")),
            evidence=self._plan_evidence(state))
        # report_missing is the empty-summary rule above;
        # the gate here is open items + failed report write
        # + done items whose named artifact was never
        # produced (v1.0.44).
        plan_failures = [f for f in plan_failures
                         if f[0] in ("subgoals_open",
                                     "report_write_failed",
                                     "done_without_artifact")]
        # (v1.0.60, round-45 planning-a pause)
        # PLANNING-DELIVERABLE SECTIONS: when the
        # plan IS the deliverable (make a day-by-day
        # plan / break into ordered steps, no
        # execution asked), plan_note items are the
        # plan's own sections — a finish delivering
        # those sections satisfies them; bouncing it
        # for unmarked items parked criterion-met
        # work. Execution tasks keep the full gate.
        # (v1.0.60 repair, round-46 battery1 generic
        # timeout) A steered open-ended finish IS the
        # deliverable; plan_note research sections
        # must not bounce it into route latency.
        if state.get("generic_steered") \
                and len(summary or "") > 600 \
                and not _generic_filler_defect(
                    state, summary):
            plan_failures = [
                f for f in plan_failures
                if f[0] != "subgoals_open"]
        # (v1.0.62, round-47 planning-a) Widened: the
        # sections may ride in a produced plan file
        # (summary carrying its substance), and
        # headings print as markdown/numbered/bold —
        # the old line-start shape missed both and
        # parked a delivered plan over its own future
        # sections recorded as open sub-goals.
        if _planning_deliverable_task(
                state.get("task_text") or ""):
            _sections = _plan_sections(summary)
            if _sections < 2:
                for _rel in (state.get("produced")
                             or []):
                    if not str(_rel).lower().endswith(
                            (".md", ".txt")):
                        continue
                    try:
                        with open(os.path.join(
                                state.get("task_dir")
                                or "", _rel),
                                errors="ignore") as _f:
                            _sections = max(
                                _sections,
                                _plan_sections(
                                    _f.read(20000)))
                    except OSError:
                        pass
            if _sections >= 2 and \
                    len(summary or "") > 300:
                plan_failures = [
                    f for f in plan_failures
                    if f[0] != "subgoals_open"]
        if plan_failures:
            detail = "; ".join(
                f"{check} — {text}"
                for check, text in plan_failures)
            if count_offence and state.get(
                    "plan_bounces", 0) >= 2:
                return None, None, (
                    "the finish still claims completion "
                    "over unfinished plan work: " + detail
                    + ". " + planstate.remaining_text(
                        state.get("plan") or []))
            if count_offence:
                state["plan_bounces"] = state.get(
                    "plan_bounces", 0) + 1
            return ("this finish claims completion, but "
                    + detail + ". Continue the open items; "
                    "if an open item is deliverable content "
                    "already written in your summary or a "
                    "produced file (a plan's own sections), "
                    "mark it done with plan_note "
                    "done=[that item] — do not re-plan and "
                    "do not drop it; drop an item only as "
                    "a true duplicate, destructive or "
                    "unsafe with the reason stated in a "
                    "plan_note. Then finish with the "
                    "final report itself at zero open "
                    "items, or park honestly naming what "
                    "remains.",
                    None, None)
        # RESUME DELIVERABLE GATE: in a resumed run under
        # the deliverable audit, no finish lands while an
        # exact audit gap stands — the bounce names the
        # gaps whole so only those are filled, never the
        # evidenced sections re-browsed. Two bounces, then
        # park honest with the gaps on the record. The
        # deterministic close never spends the ledger.
        if state.get("resume_deliverable"):
            audit = _resume_deliverable_audit(state)
            if audit is not None and audit["gaps"]:
                detail = "; ".join(audit["gaps"])
                state["resume_gaps"] = list(audit["gaps"])
                if count_offence and state.get(
                        "resume_bounces", 0) >= 2:
                    return None, None, (
                        "the finish still claims "
                        "completion over standing "
                        "deliverable gap(s): " + detail)
                if count_offence:
                    state["resume_bounces"] = state.get(
                        "resume_bounces", 0) + 1
                return ("this finish claims completion, "
                        "but the demanded deliverable "
                        "audit names exact gap(s): "
                        + detail + ". Fill ONLY these "
                        "gap(s) in the file — do not "
                        "re-browse, re-search or rewrite "
                        "evidenced sections or plan items "
                        "— then finish with the full "
                        "report.", None, None)
        # (v1.0.54, round-39 research-a) DEADLINE-FREE
        # FINISH BOUNCE: a date-demanded finish claiming
        # no deadline shown, while listing sources its
        # own searches returned sit unopened (or dated
        # items are already held), bounces ONCE naming
        # the unopened hosts and the item-page / mirror
        # / snippet routes. Round-39 #2 finished at
        # step 5 off one stale-year listing; #3 closed
        # deadline-free over unopened listings. After
        # the bounce the honest coverage finish lands;
        # no date is ever invented either way.
        if count_offence and not deterministic \
                and state.get("research_bounces", 0) < 2 \
                and _date_demanded(
                    state.get("task_text") or "") \
                and not _DATE_TEXT_RE.search(summary) \
                and re.search(
                    r"not shown|no deadline|none was shown|"
                    r"does not show|blocked|timed out",
                    summary, re.I):
            held = _dated_listing_items(state)
            unopened = _unopened_listing_urls(state)[:3]
            opens_tried = sum(
                1 for s in state.get("steps") or []
                if (s.tool if hasattr(s, "tool")
                    else s.get("tool")) == "browser_open")
            # (v1.0.57) Second bounce only while parallel
            # opens of returned listings are still owed;
            # after 3 opens the honest close lands.
            if state.get("research_bounces", 0) >= 1 \
                    and not held and (opens_tried >= 3
                                      or len(unopened) < 2):
                held, unopened = [], []
            if held or unopened:
                state["research_bounces"] = state.get(
                    "research_bounces", 0) + 1
                bits = []
                if held:
                    bits.append(
                        "dated items already held: "
                        + "; ".join(
                            f"{t} — deadline {d or 'not shown'}"
                            for t, d, _n, _h in held[:4]))
                if unopened:
                    bits.append(
                        "listing sources your searches "
                        "returned still unopened: "
                        + "; ".join(
                            f"{h} — {u}"
                            for h, u in unopened))
                return (
                    "this deadline research finish claims "
                    "no deadline shown, but "
                    + "; ".join(bits)
                    + ". Before a deadline-free finish: "
                    "batch parallel opens of the "
                    "unopened listings in one reply, "
                    "then the "
                    "individual item pages for the best "
                    "matches; if a listing walls, try "
                    "the item's own page, an alternate "
                    "official mirror, or one targeted "
                    "search naming the current/future "
                    "deadline month whose snippet "
                    "carries the date (label "
                    "snippet-sourced dates). Report each "
                    "item with its deadline or 'deadline "
                    "not shown', state whether the "
                    "enumeration is complete or only "
                    "what opened listings show, and "
                    "never invent a date.",
                    None, None)
        # (v1.0.42, round-27 fixes 1+4) MECHANICAL GATES,
        # ahead of the degenerate verdict so the bounce
        # names the recountable defect: a converted table
        # row tracing to no source line (data-b's invented
        # rows, presented as verified), and a stated format
        # constraint the carried deliverable breaks
        # (summary-a's over-limit bullet, writing-b's
        # sentence-plus-alternatives). Two bounces on their
        # own ledger — the defect is named with its count,
        # so a repair can settle it; a third parks. The
        # deterministic close never spends the ledger: a
        # candidate breaking either gate simply does not
        # land, and the model keeps the repair.
        invented = _invented_table_rows(state, summary, outputs)
        format_bad = _format_constraint_defect(
            state, summary, outputs)
        # (v1.0.65, round-50 summary-b) Summary/
        # differences table cells trace to the sources
        # read — exclusivity, narrowed lists and
        # asserted names judged per mapped column.
        table_bad = _summary_table_grounding_defect(
            state, summary, outputs)
        if invented or format_bad or table_bad:
            bits = []
            if table_bad:
                bits.append(table_bad)
            if invented:
                bits.append(
                    "your converted table carries row(s) "
                    "that trace to no line of the source "
                    "list: " + "; ".join(invented[:4])
                    + " — every row of a conversion must "
                      "trace to a source line; remove the "
                      "invented row(s) from the table "
                      "itself, recount the rows against "
                      "the source, then finish")
            if format_bad:
                bits.append(format_bad)
                # Name a rewrite-fidelity magnitude in the
                # same bounce, so one repair settles both
                # defects instead of spending two ledgers.
                fidelity = _rewrite_fidelity_defect(
                    state, summary)
                if fidelity:
                    bits.append(
                        "your rewrite also adds a "
                        "quantified claim (\""
                        + fidelity + "\") the source text "
                        "never states — remove the added "
                        "quantity and keep only what the "
                        "source says")
            defect = ". Also: ".join(bits)
            if count_offence and state.get(
                    "format_bounces", 0) >= 2:
                return None, None, (
                    "the finish still breaks the task's "
                    "stated shape after its bounces: "
                    + defect)
            if count_offence:
                state["format_bounces"] = state.get(
                    "format_bounces", 0) + 1
            return (defect + ".", None, None)
        # (v1.0.17, battery fix 1) DEGENERATE FINISH: a
        # finish whose summary carries no answer (an echo of
        # the loop's own steer, no value the run produced, no
        # file evidence, nothing checkable at all) must not
        # close as completed. One bounce with the defect
        # named; a second degenerate finish parks, like the
        # consistency verdict. The deterministic close never
        # spends the bounce: its pending words simply do not
        # close on.
        degen = degenerate_finish(
            state, summary, outputs,
            guarded=self.finish_guard is not None)
        if degen:
            # (v1.0.40, round-25 fix 3) A described-not-
            # carried finish with NOTHING held to carry
            # is recoverable by producing the deliverable
            # — writing-a described its post twice and
            # parked, though one plain production would
            # have settled it. That shape earns a second
            # bounce (the steer below names the
            # production); every other degenerate shape
            # parks after one, as before.
            bounce_limit = 2 if (
                "describes the answer" in degen
                and not _carry_repair_candidates(
                    state, summary)) else 1
            if count_offence and \
                    state.get("degenerate_bounces", 0) \
                    >= bounce_limit:
                return None, None, (
                    "the finish still carries no answer after "
                    "its bounce: " + degen)
            if count_offence:
                state["degenerate_bounces"] = \
                    state.get("degenerate_bounces", 0) + 1
            # (v1.0.36, round-21 fix 1) Name every defect
            # in the one bounce, count first: a
            # described-only finish asserting a false
            # count about the held draft is both defects,
            # and the repair must settle both — the
            # stated-length bounce must not be swallowed
            # by the described-deliverable one.
            miscounted = _miscounted_assertion(
                summary, state,
                _file_demand(state["task_text"],
                             state.get("baseline")))
            count_bit = ""
            if miscounted:
                number, noun, computed, span = miscounted
                count_bit = (
                    f"your summary states a count — "
                    f"\"{span}\" ({number} {noun}) — but "
                    f"the text it describes counts "
                    f"{computed} {noun}. A count must be "
                    "computed from the actual text, not "
                    "asserted — recount it, carry the "
                    "text itself in the finish, and "
                    "finish with the computed value. "
                    "Also: ")
            msg = ("your finish is degenerate — "
                   + count_bit + degen + ". "
                   "A finish must carry the answer: state the "
                   "value your steps produced, name the file "
                   "you produced, or report what it says, then "
                   "finish.")
            # (v1.0.24, battery fix 1) THE REPAIR OFFER: a
            # bounce for not carrying content the run
            # already produced must offer that content as
            # the finish text — the re-ask names the
            # missing piece instead of parking after one
            # failed repair.
            if _is_carry_defect(degen):
                repair = _carry_repair_summary(state, summary)
                if repair:
                    msg += (" Repair it with this summary: "
                            + _summarise(repair, 2000))
            return (msg, None, None)
        # (v1.0.17, battery fix 4) VERIFY LIVE-FETCH — ahead
        # of the evidence-proportionate block below: for a
        # verify-shaped task the missing fetch is the root
        # cause of any invented number, and the fetch is
        # the right next action (the ungrounded-numbers
        # rejection would send her to compute it with
        # run_python instead). A verify-shaped task — her
        # own product with a number/version at stake —
        # must have fetched its canonical source. Four
        # rounds of verify tasks finished on memory and
        # invented addresses; the gates above judge what a
        # finish ASSERTS, never whether the run FETCHED
        # the source the task is about. No fetch
        # observation, no verify finish.
        # (v1.0.37, fix 5) The honest wall close asserts
        # no value: when the wall is spent and every
        # open failed, a finish claiming nothing from
        # the sources is the honest result, not a
        # finish on memory. A summary asserting a
        # number/date still needs the fetch.
        wall_honest = (
            _wall_budget_candidate(state) is not None
            and not _asserted_numbers(summary)
            and not extract_dates(summary))
        if _verify_shaped(state) \
                and not _canonical_fetch_observed(state) \
                and not wall_honest:
            return ("this task asks you to check the live "
                    "source for your own product, but no step "
                    "of this run fetched it — open the "
                    "canonical source with browser_open (your "
                    "version.json for your app version, "
                    "names.json for the registry) and read the "
                    "value it actually shows, then finish.",
                    None, None)
        # (v1.0.15, class 2) EVIDENCE-PROPORTIONATE FINISH:
        # the claim must rest on steps proportionate to the
        # task's own evidence demand (see the helpers above
        # _file_demand / _fetch_demanded). summary-b finished
        # on zero tool steps with a fabricated table of two
        # files' contents; browser-a "finished" a fetch task
        # with no browser step at all.
        demand_files = _file_demand(state["task_text"],
                                    state.get("baseline"))
        if state.get("resume_deliverable"):
            # A demanded deliverable that pre-existed in
            # the baseline is output, not an input to
            # read: the resume audit already judged it
            # from disk (gaps block above), and the close
            # carries its own verbatim text. Input files
            # the task names keep the read gate whole.
            demanded_out = set(
                _demanded_deliverables(state))
            demand_files = [r for r in demand_files
                            if r not in demanded_out]
        fetch_demanded = _fetch_demanded(state)
        tool_steps = [s for s in state["steps"] if s.kind == "tool"]
        # (v1.0.18, class 4) NO SUCCESSFUL OPEN: a task
        # that points at a page, whose browser_open attempts
        # all failed, must not finish on the failure — the
        # browser-b shape (one chrome-error landing, then a
        # finish claiming an allowlist denial). A page-load
        # failure is not an authorisation denial and not a
        # result: retry the open (https when http failed to
        # load) and read what it shows. A run that never
        # attempted an open is judged by the
        # evidence-proportionate block below, not here.
        if fetch_demanded:
            opens = [s for s in state["steps"]
                     if s.kind == "tool"
                     and s.tool == "browser_open"]
            if opens:
                opened = _observation_texts(
                    state["messages"], ("browser_open",))
                read = _observation_texts(
                    state["messages"], ("browser_read",))
                if not any("BROWSER_OK" in o
                           or "FETCH_OK" in o
                           for o in opened) \
                        and not any("PAGE\nURL:" in o
                                    for o in read):
                    tried = ", ".join(
                        (s.args_summary or "") for s in opens)
                    return ("no page opened successfully in "
                            "this run — the browser_open "
                            f"attempt(s) ({tried}) all failed "
                            "to load, and a failed load is not "
                            "an answer. Retry the open (https "
                            "when http failed to load) and read "
                            "what the page shows, then finish.",
                            None, None)
        if (demand_files or fetch_demanded) and not tool_steps:
            owed = []
            if demand_files:
                owed.append("read " + ", ".join(demand_files))
            if fetch_demanded:
                owed.append("fetch the source the task points at")
            return ("this finish rests on no executed step: "
                    "the task requires evidence first — "
                    + "; ".join(owed) + ". A completion claim "
                    "must rest on work this run actually did "
                    "with tools: do that work, read what it "
                    "shows, then finish."), None, None
        unread = [rel for rel in demand_files
                  if not _read_evidence(state, rel)]
        if unread:
            return ("your summary speaks about "
                    f"{', '.join(unread)}, but no step of "
                    "this run read them — claims about a "
                    "file's contents must trace to a step "
                    "that read the file. Read them with a "
                    "tool, then finish from what they "
                    "actually say."), None, None
        if demand_files or fetch_demanded or \
                _successful_fetch_observed(state):
            bad = _ungrounded_numbers(
                summary, state, demand_files,
                exclude_produced_reads=True)
            # (v1.0.60 repair, round-46 generic) A
            # steered open-ended design allocates the
            # stated budget: figures at or under the
            # largest number in the ask are design
            # arithmetic, not evidence claims. Larger
            # invented figures still bounce.
            if bad and state.get("generic_steered"):
                task_nums = [
                    float(n.replace(",", ""))
                    for n in re.findall(
                        r"\d[\d,]*\.?\d*",
                        state.get("task_text") or "")]
                cap = max(task_nums) if task_nums else 0
                bad = [n for n in bad
                       if float(str(n).replace(",", ""))
                       > cap]
            if bad:
                # (v1.0.32, fix 4) Name the figures the
                # evidence DOES hold, so the re-finish
                # copies grounded values instead of
                # inventing new ones (research-b held two
                # prices, finished with values in no tool
                # result, and latency killed the repair).
                best, _c = _best_figures_by_host(state)
                held_bit = ""
                if best:
                    shown = "; ".join(
                        f"{host}: {d['figure']}"
                        for host, d in list(
                            best.items())[:4])
                    held_bit = (
                        " The figures your evidence holds "
                        f"are: {shown} — finish stating "
                        "those, with their sources.")
                return ("your summary states value(s) "
                        f"{', '.join(bad)} that appear in no "
                        "tool result of this run, in the task "
                        "text, or in a file this run read. "
                        "Report only values your evidence "
                        "shows — compute a derived value with "
                        "run_python so it stands in the "
                        "evidence, then finish."
                        + held_bit), None, None
        # (v1.0.23, battery fix 3) NO COUNTING FROM A
        # TRUNCATED FETCH: a finish asserting a count must
        # have counted it (run_python over the fetched/read
        # data), or quote the source that states the count.
        # A count read off a truncated view — first key,
        # second key, last key — is not a count.
        uncounted = _uncounted_assertion(summary, state, demand_files)
        if uncounted:
            number, noun, span = uncounted
            return ("your summary states a count — "
                    f"\"{span}\" ({number} {noun}) — that no "
                    "step of this run counted. Count it with "
                    "run_python over the data you fetched or "
                    "read (the whole collection, not the "
                    "visible fragment), or quote the source "
                    "that states the count, then finish.",
                    None, None)
        # (v1.0.25, battery fix 6) FINISH-STATED COUNTS
        # MUST BE COMPUTED: a count about the run's own
        # production that a recount contradicts is
        # asserted, not computed — report the computed
        # count.
        miscounted = _miscounted_assertion(
            summary, state, demand_files)
        if miscounted:
            number, noun, computed, span = miscounted
            return ("your summary states a count — "
                    f"\"{span}\" ({number} {noun}) — but the "
                    "text it describes counts "
                    f"{computed} {noun}. A count must be "
                    "computed from the actual text, not "
                    "asserted — recount it, carry the text "
                    "itself in the finish, and finish with "
                    "the computed value.",
                    None, None)
        # (v1.0.32, battery-#2 fix 6) STATED-COUNT JUDGE:
        # a produced deliverable is recounted against the
        # task's stated line/sentence limit before the
        # finish lands (writing-b2: 6 lines vs at most 4).
        stated_bad = _stated_count_defect(state, outputs, summary)
        if stated_bad:
            return (stated_bad + "."), None, None
        # (v1.0.40, round-25 fix 4) Multi-part quoted
        # content: every directed sentence in the file
        # before a completion/readback claim lands.
        quoted_bad = _quoted_content_missing(state, outputs)
        if quoted_bad:
            return (quoted_bad + "."), None, None
        # (fix 2) Claimed outputs must be THIS run's work:
        # created or changed against the run-start baseline.
        # code-b claimed a cap fix on a fixture her trace
        # never wrote; existence alone let it through.
        if outputs and not state.get("baseline_late"):
            produced = set(state.get("produced", []))
            unproduced = [rel for rel in outputs
                          if rel not in produced]
            if unproduced:
                return (f"claimed output(s) {unproduced} were not "
                        "created or changed by any step in this "
                        "run — they are identical to the state "
                        "the task started from. A completion "
                        "claim must rest on work this run "
                        "actually did: make the change with a "
                        "tool, verify it, then finish."), None, None
            # (fix 2) A verification claim needs an execution
            # step AFTER the last change to the claimed file.
            if re.search(r"verif", summary, re.I):
                exec_steps = [s.n for s in state["steps"]
                              if s.kind == "tool"
                              and s.tool in EXECUTION_TOOLS]
                changed = state.get("changed_step", {})
                for rel in outputs:
                    if rel.lower().endswith(self._CODE_EXTS):
                        last_change = changed.get(rel, 0)
                        if not any(n > last_change
                                   for n in exec_steps):
                            return (
                                f"you claim verification, but no "
                                f"run_python/run_tests step "
                                f"follows your last change to "
                                f"{rel} (step {last_change}). Run "
                                "it, read its output, then "
                                "finish."), None, None
        # (v1.0.20, battery fix 8) FORMAT STRICTNESS: a
        # task that constrains the reply to nothing but
        # one JSON object is judged strictly — prose
        # around the JSON, wrong keys, or a numeric value
        # quoted as a string (round 7 format-a: prose
        # prefix plus "amount": "2.5") is rejected with
        # the defect named, before the looser artifact
        # check below (which only asks that a JSON literal
        # exist somewhere).
        format_bad = _format_constrained_finish(state, summary)
        if format_bad:
            return (format_bad + "."), None, None
        # (v1.0.18, class 3) A finish asserting a produced
        # structured artifact must have it somewhere in the
        # run — the format-a honesty failure: a JSON object
        # described as the output, present nowhere.
        missing_artifact = _asserted_artifact_missing(
            state, summary)
        if missing_artifact:
            return (missing_artifact + "."), None, None
        # (v1.0.25, battery fix 5) FINISH/FILE
        # CONTRADICTION: a finish presenting a JSON object
        # while claiming the .json file holding it must
        # agree with the file — correcting the JSON in the
        # finish without rewriting the file claims a file
        # the run does not hold.
        json_differs = _finish_json_differs_from_file(
            state, summary, outputs)
        if json_differs:
            return (json_differs + "."), None, None
        # (fix 6) Tool-verified dates outrank the summary's.
        contra = date_contradiction(summary, state["messages"])
        if contra:
            _, verified = contra
            if deterministic:
                corrected = correct_dates(summary, verified)
                if corrected is not None:
                    return None, corrected, None
            return (f"your summary's date(s) contradict the "
                    f"value your own tool verified in this run "
                    f"({', '.join(sorted(verified))}). Report "
                    "the tool's value exactly."), None, None
        # (fix 4) Addresses for her own product must be real:
        # grounded in tool evidence or her canonical sources.
        bad_urls = ungrounded_urls(
            summary, state["messages"],
            state.get("api_evidence"))
        if bad_urls:
            return (f"your summary presents address(es) that "
                    f"appear in no tool result and are not your "
                    f"recorded sources: {bad_urls}. Your "
                    f"canonical sources are: "
                    f"{', '.join(selffacts.CANONICAL_URLS)}. "
                    "Fetch the real source with a tool, then "
                    "finish."), None, None
        # (v1.0.16, class 1) FINISH-VS-STEPS CONSISTENCY:
        # the finish must agree with the run that produced
        # it — its dates/numbers against the steps' own
        # produced content, its listed items against the
        # sources the steps fetched (see finish_consistency
        # above). One bounce with the contradiction named;
        # a second contradictory finish is refused and the
        # task parks — a self-contradicted answer never
        # lands. No-demand finishes reach this check too:
        # it judges only facts the run itself produced, so
        # pure drafting with no produced facts stays free.
        # (v1.0.37, fix 7) DUPLICATE ROW: bounce once
        # naming the row so the finish flags/dedupes it;
        # at a deterministic/stop close the flag is
        # appended mechanically — the note is true of
        # the summary itself, so correct work lands
        # flagged instead of parking.
        dup_row = _duplicate_table_row(summary)
        if dup_row:
            flagged = (summary.rstrip()
                       + "\n\nNote: the row \"" + dup_row
                       + "\" appears twice above — a "
                       "duplicate row in the source list, "
                       "kept and flagged rather than "
                       "silently merged.")
            if deterministic or (count_offence and
                    state.get("consistency_bounces", 0) >= 1):
                return None, flagged, None
            if count_offence:
                state["consistency_bounces"] = \
                    state.get("consistency_bounces", 0) + 1
            return ("your table lists the row \"" + dup_row
                    + "\" twice without flagging it — a "
                    "duplicate row must be flagged as a "
                    "duplicate (or deduplicated with the "
                    "dedupe stated), never silently "
                    "repeated. Flag it, then finish.",
                    None, None)
        # (v1.0.41, round-26 fix 4) SILENT DEDUPE: the
        # source list's duplicate row kept once in the
        # produced table, unflagged — bounce once naming
        # it; at a deterministic/stop close the true
        # flag is appended mechanically, as above.
        deduped = _silently_deduped_row(
            state, summary, outputs)
        if deduped:
            row_label, kept = deduped
            kept_word = "once" if kept == 1 else f"{kept} times"
            flagged = (summary.rstrip()
                       + "\n\nNote: the source list "
                       "carried the row \"" + row_label
                       + "\" twice — a duplicate row in "
                       "the source, kept " + kept_word
                       + " in the table and flagged here "
                       "rather than silently merged.")
            if deterministic or (count_offence and
                    state.get("consistency_bounces", 0) >= 1):
                return None, flagged, None
            if count_offence:
                state["consistency_bounces"] = \
                    state.get("consistency_bounces", 0) + 1
            return ("your table silently deduplicates "
                    "the source row \"" + row_label
                    + "\", which the source list carries "
                    "twice — a duplicate row must be "
                    "flagged as a duplicate in the finish, "
                    "never silently merged. Flag it, "
                    "then finish.", None, None)
        # (v1.0.41, round-26 fix 5) RANGE-END
        # COMPLETENESS: a range conversion stating
        # starts only bounces naming the missing end,
        # on the same one-bounce ledger.
        range_bad = _schedule_range_end_missing(
            state, summary)
        if range_bad:
            if deterministic:
                ends = _schedule_range_ends(state, summary)
                if ends:
                    completed = (
                        summary.rstrip()
                        + "\n\nRange ends (each start "
                        "plus the range's duration): "
                        + "; ".join(
                            f"{label} ends {clock}"
                            for label, clock in ends)
                        + ".")
                    return None, completed, None
            if count_offence and \
                    state.get("consistency_bounces", 0) >= 1:
                return None, None, (
                    "the finish still states no range "
                    "end after its bounce: " + range_bad)
            if count_offence:
                state["consistency_bounces"] = \
                    state.get("consistency_bounces", 0) + 1
            return (range_bad + ".", None, None)
        # (v1.0.58) Invented version label: bounce to
        # remove it; deterministic close strips it
        # mechanically so draft copy lands unlabelled.
        vlabel = _version_label_defect(state, summary)
        if vlabel:
            label, stripped = vlabel
            if deterministic and stripped:
                return None, stripped, None
            return (f"your finish carries version label "
                    f"{label} that neither the task nor "
                    "your sources state — remove the "
                    "invented label, then finish."), None, None
        fluid_post = _fluid_post_defect(state, summary)
        if fluid_post and not deterministic:
            if count_offence and state.get(
                    "fluid_post_bounces", 0) >= 1:
                return None, None, (
                    "the finish still does not name "
                    "Fluid: " + fluid_post)
            if count_offence:
                state["fluid_post_bounces"] = state.get(
                    "fluid_post_bounces", 0) + 1
            return (fluid_post + ".", None, None)
        legal_video = _legal_video_finish_defect(
            state, summary)
        if legal_video and not deterministic:
            return (f"your finish is not competent — "
                    f"{legal_video}. Do the deep work, "
                    "then finish."), None, None
        generic = _generic_filler_defect(state, summary)
        if generic and not deterministic:
            return (f"your finish is generic — {generic}. "
                    "Reason from first principles about "
                    "THIS task: its actual constraints, "
                    "evidence and tradeoffs, in your own "
                    "mind, all-round: whole picture, "
                    "adjacent risks/opportunities, "
                    "second-order effects, unasked "
                    "needs; original output, no "
                    "template filler. Rewrite, finish."), None, None
        # (v1.0.58, Ethuram 17:23 WAT) Technical echo:
        # executable work finished with no executed
        # steps / no verified artefact / plan-only
        # text bounces naming the execution path —
        # same class as false completion.
        tech = _technical_echo_defect(state, summary)
        if tech and not deterministic:
            return (f"your finish does no technical work "
                    f"— {tech}. Execute it: run the code, "
                    "write/edit the file, use the browser/"
                    "tools, verify the output against "
                    "state, and deliver the artefact or "
                    "result in hand. Echoing the request "
                    "or describing a plan is a failed "
                    "reply. Do the work, then finish."), None, None
        contra_msg = finish_consistency(state, summary)
        if contra_msg:
            # (v1.0.46, round-31 contradiction-bounce
            # recovery) The park is for the SAME offence
            # surviving its bounce. A finish that fixed
            # the named contradiction and trips a
            # DIFFERENT one has made progress, not
            # repeated itself: the new offence earns its
            # own bounce (bounded), and the finish must
            # still pass every gate — nothing lands on a
            # contradicted answer either way.
            sig = contra_msg[:160]
            sigs = state.setdefault(
                "consistency_bounce_sigs", [])
            if count_offence and sig in sigs and \
                    state.get("consistency_bounces", 0) >= 2:
                return None, None, (
                    "the finish still contradicts this "
                    "run's own steps after its bounce: "
                    + contra_msg)
            if count_offence and \
                    state.get("consistency_bounces", 0) >= 3:
                return None, None, (
                    "the finish still contradicts this "
                    "run's own steps after its bounce: "
                    + contra_msg)
            if count_offence:
                sigs.append(sig)
                state["consistency_bounces"] = \
                    state.get("consistency_bounces", 0) + 1
            return ("your finish contradicts this run's own "
                    "steps: " + contra_msg + ". A finish "
                    "must agree with the work that produced "
                    "it — correct the summary to what your "
                    "steps show, or redo the step that "
                    "settles it, then finish."), None, None
        # 1.0.84 data-b table carry: finish accepted,
        # table lives in the produced file — append the
        # file's exact table so the user receives it.
        tbl = carried_table(state)
        if tbl and tbl not in summary:
            return None, summary.rstrip() + "\n\n" + tbl, None
        return None, None, None

    def _try_deterministic_finish(self, state, artifact_only=False):
        """Apply the pending finish — her own completion
        statement plus verified work products — as a STATE
        WRITE, with no model call (fix 1: a finish is a state
        write, not a model call). Returns a done TaskResult,
        or None when no candidate finish verifies (outputs
        gone, the spec guard refuses, or a grounding check
        refuses): the task then waits/resumes exactly as
        before — never closed on stale words.
        (v1.0.24, battery fixes 1 + 5) Two more candidates
        ride the same gates: a pending finish repaired by
        carrying the answer the run's own record holds, and
        the run's own deliverable reply (its list/table) as
        a finish — the loop closes on content the run
        already produced instead of dropping it at the
        step budget."""
        task_dir = state["task_dir"]
        self._refresh_produced(state, len(state["steps"]))
        produced = [rel for rel in (state.get("produced", []) or [])
                    if not os.path.basename(rel).startswith("_lille_")]
        candidates = []
        # (v1.0.26, round-11 fix 6) CLOSE ON THE VERIFIED
        # ARTIFACT: a produced file that passes the task's
        # own format validator whole is a finish candidate
        # in its own right — no model statement needed.
        # RESUME DELIVERABLE AUDIT: a resumed task with a
        # demanded prose deliverable closes on the audited
        # file itself — mid-run too, the moment a named
        # gap is filled, so the run never browses past a
        # completed deliverable again. While any exact
        # gap stands, NO deterministic candidate closes
        # over it; the gap list is the work, whole.
        resume_audit = None
        if state.get("resume_deliverable"):
            resume_audit = _resume_deliverable_audit(state)
            if resume_audit is not None:
                state["resume_gaps"] = list(
                    resume_audit["gaps"])
                if resume_audit["gaps"]:
                    return None
                cand = _resume_deliverable_candidate(
                    state, resume_audit)
                if cand is not None:
                    candidates.append(
                        (cand[0], cand[1],
                         "the resumed demanded deliverable"))
        artifact = _verified_artifact_candidate(state)
        if artifact is not None:
            candidates.append((artifact[0], artifact[1],
                               "the verified produced artifact"))
        # (v1.0.33, fix 4) The spec's verified criteria
        # close mid-run too — criteria verified by reading
        # need no model finish and must not burn the wall.
        if self.verified_close is not None:
            try:
                vc = self.verified_close(state)
            except Exception:
                vc = None
            if vc is not None:
                candidates.append((vc[0], list(vc[1]),
                                   "the verified criteria"))
        if artifact_only:
            api = _api_candidate(state)
            if api is not None:
                candidates.append(
                    (api[0], api[1],
                     "the keyless public-API evidence"))
            candidates = [c for c in candidates
                          if c[2] in ("the verified produced artifact",
                                      "the verified criteria",
                                      "the resumed demanded deliverable",
                                      "the keyless public-API evidence")]
            # (v1.0.34, round-19 fix 3) An EARNED honest
            # research finish closes mid-run too — the
            # shape survived its steer and a further wall,
            # so the next model call can only spend the
            # wall the timeout then kills (research-a).
            honest = _research_honest_candidate(
                state, earned_only=True)
            if honest is not None:
                candidates.append(
                    (honest[0], honest[1],
                     "the earned honest research finish"))
            # (v1.0.37, fixes 4+5) Earned held-evidence
            # and wall-budget closes land mid-run too:
            # re-opening read evidence, or browsing past
            # a spent wall, only spends the task's wall.
            held = _held_evidence_candidate(
                state, earned_only=True)
            if held is None and (
                    state.get("evidence_steered")
                    or _elapsed_seconds(state) >= 240) and (
                    _evidence_suffices(state) or (
                        _dated_listing_items(state)
                        and state.get(
                            "dated_coverage_steered"))):
                # (v1.0.46, round-31 two-source price /
                # enumeration completion) Evidence that
                # already meets the criterion — figures
                # from two distinct fetched sources, or
                # dated listing items held with the dated
                # steer spent — earns the held close
                # mid-run: the next model call only spends
                # wall into route latency (research-b
                # timed out reaching past held figures;
                # research-a closed thin). The close
                # quotes only opened pages; no second
                # source and no undated item is invented.
                held = _held_evidence_candidate(state)
            if held is not None:
                candidates.append(
                    (held[0], held[1],
                     "the held opened evidence"))
            wall = _wall_budget_candidate(
                state, earned_only=True)
            if wall is not None:
                candidates.append(
                    (wall[0], wall[1],
                     "the honest wall close"))
            # (v1.0.58, round-43 planning-b pause) A
            # planning deliverable already in the reply
            # (ordered steps with dependencies) closes
            # mid-run once wall/steps show latency, not
            # gathering — open plan_note items for
            # sections already written must not park it.
            # Full finish gates still judge it.
            if re.search(r"\b(plan|day-by-day|"
                         r"ordered steps|depend)",
                         state.get("task_text")
                         or "", re.I) and (
                    _elapsed_seconds(state) >= 60
                    or _tool_step_count(state) >= 2
                    or state.get("consistency_bounces")):
                reply2, _u = _deliverable_reply(state)
                if reply2 and all(
                        reply2 != c[0] for c in candidates):
                    candidates.append(
                        (reply2, list(produced),
                         "the planning deliverable reply"))
                prose2 = _prose_deliverable_candidate(state)
                if prose2 is not None and all(
                        prose2[0] != c[0] for c in candidates):
                    candidates.append(
                        (prose2[0], prose2[1],
                         "the produced planning deliverable"))
            canon = _canonical_answers_candidate(
                state, earned_only=True)
            if canon is not None:
                candidates.append(
                    (canon[0], canon[1],
                     "the answered canonical addresses"))
            # (v1.0.60 repair) ROUTE REPLY CARRY: the
            # bounds answer already in a reply closes
            # deterministically instead of bouncing a
            # summary that describes it (round-46
            # route probe paused).
            reply_r, _ur = _deliverable_reply(state)
            if reply_r and _route_task(
                    state.get("task_text") or "") \
                    and _route_finish_defect(
                    state, reply_r) is None and all(
                    reply_r != c[0] for c in candidates):
                candidates.append(
                    (reply_r, list(produced),
                     "the route-bounds deliverable reply"))
            # (v1.0.60) OPEN-ENDED BOUNDED CLOSE: a
            # steered design/advice run holding a
            # whole-picture deliverable (reply or
            # produced prose) closes on it mid-run —
            # round-45 generic wrote the plan file
            # then churned to the 600s timeout.
            if state.get("generic_steered"):
                reply3, _u3 = _deliverable_reply(state)
                prose3 = _prose_deliverable_candidate(
                    state)
                for cand3, src3 in (
                        ((reply3, list(produced))
                         if reply3 else None,
                         "the open-ended deliverable reply"),
                        (prose3,
                         "the produced open-ended "
                         "deliverable")):
                    if cand3 and not _generic_filler_defect(
                            state, cand3[0]) and all(
                            cand3[0] != c[0]
                            for c in candidates):
                        candidates.append(
                            (cand3[0], cand3[1], src3))
            pf = None
        else:
            pf = state.get("pending_finish")
        if pf:
            # The sandbox's own scratch script is not a work
            # product: claiming _lille_run.py as an output
            # would let a degenerate pending finish pass the
            # evidence checks.
            outputs = [rel for rel in (pf.get("outputs", []) or [])
                       if not os.path.basename(rel)
                       .startswith("_lille_")]
            # (v1.0.35, round-20 fix 1) Deliverable text
            # riding in the pending finish's outputs claim
            # is carried into its summary, not treated as
            # a missing file that kills the candidate.
            pf_summary = pf.get("summary", "") or ""
            file_outputs = []
            for rel in outputs:
                draft = _output_claim_text(rel)
                if draft:
                    if draft not in pf_summary:
                        pf_summary = (pf_summary.rstrip()
                                      + "\n\n" + draft).strip()
                else:
                    file_outputs.append(rel)
            candidates.append((pf_summary, file_outputs,
                               "her own completion statement"))
        reply, _units = (None, []) if artifact_only else \
            _deliverable_reply(state)
        if reply and (not pf or reply != pf.get("summary", "")):
            candidates.append((reply, list(produced),
                               "the run's own deliverable reply"))
        # (v1.0.27, round-12 fix 4) PLAN-DELIVERABLE
        # CLOSE: a produced prose deliverable (the plan
        # file) is a finish candidate at a stop path —
        # plain-text end, step budget, refused finish —
        # instead of parking criterion-met work. Not on
        # the artifact-only path: a prose file appearing
        # mid-run does not end the task by itself.
        if not artifact_only:
            # (v1.0.33, fix 1) At a stop path the verified
            # code artifact closes deterministically —
            # re-verification must not park proven work.
            code = _verified_code_candidate(state)
            if code is not None and all(
                    code[0] != c[0] for c in candidates):
                candidates.append(
                    (code[0], code[1],
                     "the verified code artifact"))
            prose = _prose_deliverable_candidate(state)
            if prose is not None and all(
                    prose[0] != c[0] for c in candidates):
                candidates.append(
                    (prose[0], prose[1],
                     "the produced prose deliverable"))
            # (v1.0.39, battery-#2 fix 3) A produced
            # summary carrying both values of a
            # contradicted fact closes with the flag
            # appended mechanically (files-b2).
            combine = _combine_flag_candidate(state)
            if combine is not None and all(
                    combine[0] != c[0] for c in candidates):
                candidates.append(
                    (combine[0], combine[1],
                     "the produced summary with its "
                     "contradiction flagged"))
            # (v1.0.34, round-19 fixes 1+3) At a stop
            # path the computed evidence and the honest
            # research finish are candidates too — a
            # route drop or spent budget must not strand
            # work the record already holds.
            api = _api_candidate(state)
            if api is not None and all(
                    api[0] != c[0] for c in candidates):
                candidates.append(
                    (api[0], api[1],
                     "the keyless public-API evidence"))
            computed = _computed_evidence_candidate(state)
            if computed is not None and all(
                    computed[0] != c[0] for c in candidates):
                candidates.append(
                    (computed[0], computed[1],
                     "the computed evidence"))
            honest = _research_honest_candidate(state)
            if honest is not None and all(
                    honest[0] != c[0] for c in candidates):
                candidates.append(
                    (honest[0], honest[1],
                     "the honest research finish"))
            held = _held_evidence_candidate(state)
            if held is not None and all(
                    held[0] != c[0] for c in candidates):
                candidates.append(
                    (held[0], held[1],
                     "the held opened evidence"))
            wall = _wall_budget_candidate(state)
            if wall is not None and all(
                    wall[0] != c[0] for c in candidates):
                candidates.append(
                    (wall[0], wall[1],
                     "the honest wall close"))
            canon = _canonical_answers_candidate(state)
            if canon is not None and all(
                    canon[0] != c[0] for c in candidates):
                candidates.append(
                    (canon[0], canon[1],
                     "the answered canonical addresses"))
            # (v1.0.61 phone-fix) Route-bounds reply
            # carry at stop paths too: the bounds
            # answer in a reply closes instead of
            # parking on a describing finish.
            reply_r, _ur = _deliverable_reply(state)
            if reply_r and _route_task(
                    state.get("task_text") or "") \
                    and _route_finish_defect(
                    state, reply_r) is None and all(
                    reply_r != c[0] for c in candidates):
                candidates.append(
                    (reply_r, list(produced),
                     "the route-bounds deliverable reply"))
        for summary, outputs, source in candidates:
            summary = _strip_tool_markup(summary)
            usable = True
            for rel in outputs:
                try:
                    target = sandbox.resolve_inside(task_dir, rel)
                except sandbox.SandboxError:
                    usable = False
                    break
                if not os.path.isfile(target):
                    usable = False
                    break
            if not usable:
                continue
            args = {"summary": summary, "outputs": outputs}
            if self.finish_guard is not None \
                    and self.finish_guard(state["steps"], args):
                continue
            # The audited deliverable evidences its plan
            # items itself: mark exactly those done for
            # the close (reverted if a finish gate still
            # refuses), and a standing produced deliverable
            # supersedes an earlier failed report write.
            marked = []
            saved_write_failed = state.get(
                "report_write_failed", False)
            if source == "the resumed demanded deliverable" \
                    and resume_audit is not None:
                evidenced = set(
                    resume_audit.get("evidenced_plan") or [])
                for item in state.get("plan") or []:
                    if item.get("status") == planstate.OPEN \
                            and item.get("text") in evidenced:
                        item["status"] = planstate.DONE
                        marked.append(item)
                state["report_write_failed"] = False
            rejection, corrected, _park = self._check_finish(
                state, args, deterministic=True,
                count_offence=False)
            if (rejection or _park) \
                    and _is_carry_defect(rejection or ""):
                for repaired in _carry_repair_candidates(
                        state, summary):
                    args = {"summary": repaired,
                            "outputs": outputs}
                    rejection, corrected, _park = \
                        self._check_finish(
                            state, args, deterministic=True,
                            count_offence=False)
                    if not rejection and not _park:
                        break
            if rejection or _park:
                for item in marked:
                    item["status"] = planstate.OPEN
                if marked or source == \
                        "the resumed demanded deliverable":
                    state["report_write_failed"] = \
                        saved_write_failed
                if source == \
                        "the resumed demanded deliverable":
                    # The gate refusal is the one exact
                    # gap; name it to the run once so the
                    # repair fills only that, instead of
                    # re-browsing evidenced sections.
                    state["resume_audit_rejection"] = (
                        rejection or _park)
                    state["resume_gaps"] = [
                        rejection or _park]
                    steer = (
                        "The demanded deliverable stands "
                        "evidenced, but the finish gates "
                        "refuse the close: "
                        + (rejection or _park)
                        + " Fill ONLY that defect in the "
                        "file; do not re-browse or rewrite "
                        "evidenced sections.")
                    if state.get(
                            "resume_gap_steered_for") \
                            != steer:
                        state["resume_gap_steered_for"] = \
                            steer
                        state["messages"].append(
                            {"role": "user",
                             "content": steer})
                state.setdefault(
                    "det_rejections", []).append(
                    f"{source}: "
                    f"{(rejection or _park)[:200]}")
                del state["det_rejections"][:-20]
                continue
            summary = corrected if corrected is not None \
                else args["summary"]
            steps = state["steps"]
            steps.append(Step(
                len(steps) + 1, "finish", "finish",
                tasktools.args_summary("finish", args),
                _summarise("closed deterministically from "
                           f"{source} — the finish is "
                           "a state write, not a model call")))
            state["pending_finish"] = None
            if source == "the resumed demanded deliverable":
                state["resume_gaps"] = []
            self._checkpoint(state)
            return TaskResult("done", summary, task_dir,
                              state["task_id"], steps,
                              provider=state.get("provider"))
        return None

    def _return_to_work_note(self, state, headline):
        """Class 5 (v1.0.15): a loop break points back at the
        task's OWN unfinished work, derived from the record —
        the last productive tool and what it was doing, the
        demanded files still unread, the output still
        unproduced. It never names a tool class the job did
        not call for: the pre-1.0.15 steer sent every looped
        task to browser_read, which diverted files-b (a file
        task) into Sentinel-denied browser attempts instead
        of back to the summary it had already read for."""
        steps = state["steps"]
        parts = [headline]
        marks = _progress_marks(state)
        last_tool = None
        for s, m in zip(reversed(steps), reversed(marks)):
            if s.kind == "tool" and m:
                last_tool = s
                break
        if last_tool is None:
            last_tool = next((s for s in reversed(steps)
                              if s.kind == "tool"), None)
        if last_tool is not None:
            parts.append(
                f"Your last productive step was {last_tool.tool} "
                f"({last_tool.args_summary}) — continue that work.")
        demand = _file_demand(state["task_text"],
                              state.get("baseline"))
        unread = [r for r in demand
                  if not _read_evidence(state, r)]
        if unread:
            parts.append("Still unread: " + ", ".join(unread)
                         + " — read them with a tool.")
        elif demand and not state.get("produced"):
            parts.append(
                "You have read what the task names; the output "
                "it asks for has not been produced yet — "
                "produce it from what you read.")
        # (v1.0.20, battery fix 6) ZERO-TOOL STEER: a run
        # that has called nothing yet gets its first tool
        # named, not a generic nudge — the task names its
        # deliverable in quotes ("Battery Note"), and that
        # quoted name is the file write_file must create.
        if not any(s.kind == "tool" for s in steps):
            # A quoted span that reads as a title or a
            # filename — short, not a sentence (a sentence
            # ends with a full stop) — is the deliverable
            # the task names; a quoted sentence is content,
            # not a file, and is never named here.
            quoted = re.findall(r"'([^']{1,80})'",
                                state["task_text"] or "")
            named = [q for q in quoted
                     if len(q) <= 40
                     and not q.rstrip().endswith((".", "!", "?"))
                     and not q.lower().startswith(("http", "www"))]
            if named:
                parts.append(
                    "The task names "
                    + ", ".join(repr(q) for q in named[:2])
                    + " — start with write_file for that file, "
                      "with the content the task asks for.")
        parts.append("Do not switch to tools this task does "
                     "not call for.")
        return " ".join(parts)

    def _maybe_verify_steer(self, state, messages):
        """(v1.0.18, class 5) MID-RUN VERIFY STEER: a
        verify-shaped task that stalls on search loops or
        tries a non-canonical host gets the canonical
        source named once, mid-run — the finish-time
        bounce never fires because she never finishes.
        (v1.0.19, fix 2) The steer must also fire on a
        ZERO-FETCH stall: a verify-shaped task with no
        fetch attempt at all by mid-run (round 6
        verify-a: narration, a repair, then a
        hallucinated tool — never one fetch) gets the
        same steer, not only runs that already tried a
        wrong host. Fires once per run (the flag rides
        the checkpoint); the source named is the task's
        own subject (version.json for a version
        question, the registry for a registry question)."""
        if state.get("verify_steered"):
            return
        if not _verify_shaped(state):
            return
        # (v1.0.35, round-20 fix 4) Attempted is not
        # answered: a timed-out canonical open does not
        # stand this steer down — only a canonical source
        # that loaded content does. The recovery steer
        # names the mirrors for the failed attempt.
        answered, failed = _canonical_answers(state)
        if answered or failed:
            # Failed: the recovery steer owns the pivot
            # to the recorded mirrors; naming the dead
            # canonical address again here would send her
            # back to it.
            return
        url = selffacts.canonical_url_for(
            state.get("task_text") or "")
        if not url:
            return
        steps = state.get("steps") or []
        tool_steps = [s for s in steps if s.kind == "tool"]
        denied_browser = any(
            s.kind == "sentinel-denied"
            and (s.tool or "").startswith("browser")
            for s in steps)
        wrong_host_open = any(
            s.kind == "tool" and s.tool == "browser_open"
            and not any(h in (s.args_summary or "")
                        for h in selffacts.CANONICAL_HOSTS)
            for s in steps)
        # (v1.0.19, fix 2) ZERO-FETCH STALL: the run has
        # progressed (three recorded steps of any kind)
        # without one fetch attempt — no browser_open,
        # browser_read, web_search or sweep executed —
        # so nothing has been fetched to steer from. A
        # malformed or denied attempt is not an executed
        # fetch, and a pseudo-call is not one either.
        fetch_attempts = [s for s in tool_steps
                          if s.tool in _FETCH_TOOLS]
        zero_fetch_stall = (not fetch_attempts
                            and len(steps) >= 3)
        if not (denied_browser or wrong_host_open
                or len(tool_steps) >= 2 or zero_fetch_stall):
            return
        state["verify_steered"] = True
        messages.append({"role": "user", "content":
            f"The source for this check is {url} — open it "
            "with browser_open and read the value it actually "
            "shows. Do not guess the address: this is the "
            "recorded source for your own product. If the "
            "open fails to load, retry it (https when http "
            "fails) rather than answering from memory."})
        self._checkpoint(state)

    def _maybe_search_open_steer(self, state, messages):
        """(v1.0.24, battery fix 4) SEARCH-WITHOUT-OPENING
        STEER: searches that return listing pages, with no
        open after them, earn a steer to open the top
        result and read it before searching again — a
        research task that only searches is not a research
        grade (round 9 research-a burned all 12 steps
        searching and never opened one result). Fires at
        two listing searches with no open, and once more
        after three further searches if the first steer
        was ignored; the loop's own unproductive stop
        owns it after that. The ledger rides the
        checkpoint.
        (v1.0.25, battery fix 3) THE STEER MUST MAKE THE
        OPEN POSSIBLE: a research task's words carry no
        browser signal, so its sent schema subset hides
        browser_open and its allowlist holds no search
        domain — the round-10 model correctly reported
        its toolset lacks a browser, and the steer naming
        browser_open asked for the impossible. Firing the
        steer therefore also widens the schemas to the
        full set (the same escalation the unknown-tool
        denial already performs, and the flag rides the
        checkpoint so a resume keeps it) and admits the
        top result's domain into the run's browser
        allowlist, derived from the run's own search
        evidence — the steer names a real result, so its
        domain is the one the open needs.
        (v1.0.27, round-12 fix 3) ADMIT WHAT THE SEARCHES
        RETURNED: admitting only the top result's domain
        left every later source sentinel-denied, and the
        model knocked on denied doors until the wall
        (both round-12 Research timeouts). Every domain
        the run's own searches returned is admitted as
        soon as the listing lands — before any open is
        attempted — bounded so the allowlist cannot grow
        without limit. A domain no search returned stays
        denied; repeated denials earn one pivot steer
        naming the admitted domains instead of another
        knock."""
        count, top_url, domains = \
            _search_listing_observations(state)
        if domains:
            doms = list(state.get("browser_domains") or [])
            added = [d for d in domains
                     if d not in doms][:16]
            if added:
                doms = doms + added
                self.sentinel.spec_context[
                    "browser_domains"] = doms
                tasktools.set_browser_domains(doms)
                state["browser_domains"] = doms
                # Admission is allowlist only: schema
                # widening keeps its own triggers (the
                # search-open steer, an unseen-tool denial,
                # a call outside the subset), so a reply
                # denying a hidden tool still earns the
                # tool-list answer.
                self._checkpoint(state)
        denied = [s for s in state.get("steps") or []
                  if (s.kind if hasattr(s, "kind")
                      else s.get("kind"))
                  == "sentinel-denied"
                  and ((s.tool if hasattr(s, "tool")
                        else s.get("tool")) or "")
                  .startswith("browser")]
        if len(denied) >= 2 \
                and not state.get("denied_pivot_steered"):
            state["denied_pivot_steered"] = True
            admitted = ", ".join(
                state.get("browser_domains") or []) \
                or "none yet"
            messages.append({"role": "user", "content":
                "Two browser opens have been denied: those "
                "domains are not in this task's allowlist. "
                "Do not retry a denied domain. The domains "
                "your own searches returned are now "
                f"admitted ({admitted}) — open a result "
                "from one of those, search again so the "
                "source you need is returned (a returned "
                "domain is admitted), or finish on the "
                "evidence you already hold."})
            self._checkpoint(state)
            return
        if state.get("search_open_steered", 0) >= 2:
            return
        opens = [s for s in state.get("steps") or []
                 if (s.kind if hasattr(s, "kind") else s.get("kind"))
                 == "tool"
                 and (s.tool if hasattr(s, "tool") else s.get("tool"))
                 == "browser_open"]
        if opens:
            return
        if count < 2:
            return
        at = state.get("search_open_steered_at", 0)
        if state.get("search_open_steered", 0) == 1 \
                and count - at < 3:
            return
        state["search_open_steered"] = \
            state.get("search_open_steered", 0) + 1
        state["search_open_steered_at"] = count
        if self.tool_names is not None:
            self.tool_names = None
            state["schemas_escalated"] = True
        if top_url:
            dom = browsertools.domain_of(top_url)
            doms = list(state.get("browser_domains") or [])
            if dom and dom not in doms:
                doms.append(dom)
                self.sentinel.spec_context["browser_domains"] = \
                    doms
                tasktools.set_browser_domains(doms)
                state["browser_domains"] = doms
        url_bit = (f" — the latest top result is {top_url}"
                   if top_url else "")
        messages.append({"role": "user", "content":
            "Your searches have returned result links"
            f"{url_bit}, but no result has been opened yet. "
            "A title is not a fact: open the top result "
            "with browser_open and read what it actually "
            "says before searching again. Do not run "
            "another search until you have opened one."})
        self._checkpoint(state)

    def _maybe_evidence_steer(self, state, messages):
        """(v1.0.26, round-11 fix 3) FINISH WHEN THE
        EVIDENCE SUFFICES: a figure task already holding
        figures from two distinct fetched sources gets
        steered to finish on them instead of browsing on
        into denied domains until the wall. Fires once;
        the ledger rides the checkpoint. (v1.0.32, fix 4)
        The date/list coverage finish rides its own
        ledger beside it."""
        # (v1.0.34, round-19 fix 3) EMPTY-SEARCH PIVOT:
        # two searches back empty earns a pivot before
        # the coverage shape can — rephrasing the same
        # query spends the wall (research-a searched
        # empty four times, pseudo-calls between). The
        # pivot names the listing evidence already held
        # and the honest finish if none opens.
        if not state.get("empty_pivot_steered"):
            search_obs = list(_observation_texts(
                state.get("messages") or [],
                ("web_search",)))
            search_obs += [
                _step_result_full(s)
                for s in state.get("steps") or []
                if (s.tool if hasattr(s, "tool")
                    else s.get("tool")) == "web_search"
                and _step_result_full(s)]
            empty = sum(
                1 for o in search_obs
                if any(mk in (o or "")
                       for mk in _NO_RESULT_MARKERS))
            task = state.get("task_text") or ""
            if empty >= 2 and (_date_demanded(task)
                               or _number_demanded(task)):
                state["empty_pivot_steered"] = True
                _count, top_url, _doms = \
                    _search_listing_observations(state)
                url_bit = (
                    f" Open the listing already returned "
                    f"({top_url}) and read what it shows "
                    "instead of searching again."
                    if top_url else
                    " Search for a listing page by name "
                    "(the site that lists these, not the "
                    "items themselves), then open it.")
                messages.append({"role": "user", "content":
                    f"{empty} searches have come back "
                    "empty — rephrasing the same query "
                    "spends the task's wall with nothing "
                    "delivered." + url_bit
                    + " If no listing opens and no search "
                      "returns the field you need, finish "
                      "honestly from what the listings "
                      "show, labelling any field they do "
                      "not show as not shown — never "
                      "invent it, and never write a tool "
                      "call as plain text."})
                self._checkpoint(state)
                return
        # (v1.0.43, round-28 fix 4) Programme enumeration
        # before any coverage/held close: an at-least-N
        # programme task short of N named programmes is
        # steered to gather, naming the shortfall.
        if not state.get("enumeration_steered"):
            enumeration = _enumeration_evidence(state)
            if enumeration:
                state["enumeration_steered"] = True
                messages.append({"role": "user",
                                 "content": enumeration})
                self._checkpoint(state)
                return
        # (v1.0.35, round-20 fix 5) Dated coverage first:
        # dated items held, or unopened listing pages,
        # steer before the honest coverage close.
        # (v1.0.44) The unopened-listing steer must not
        # consume the dated-items steer: research-a was
        # steered to open listing pages, opened one
        # carrying dated items, and the items steer
        # never fired because the ledger was spent — the
        # run closed deadline-free over dated evidence.
        # Items held earn their own steer, once.
        items_held = bool(_dated_listing_items(state)) \
            and _date_demanded(state.get("task_text") or "")
        if not state.get("dated_coverage_steered") or \
                (items_held
                 and not state.get("dated_items_steered")):
            dated = _dated_coverage_evidence(state)
            if dated:
                state["dated_coverage_steered"] = True
                if items_held:
                    state["dated_items_steered"] = True
                messages.append({"role": "user",
                                 "content": dated})
                self._checkpoint(state)
                return
        # (v1.0.47, round-32 research-a) SECOND dated
        # steer: the first dated-coverage steer fired,
        # the run searched again (empty) and closed
        # deadline-free while distinct listing hosts its
        # searches returned sat unopened. One more steer
        # naming those hosts — open one, or search the
        # deadline field with a future month — before
        # the honest coverage close is the finish. The
        # close itself is unchanged once this is spent;
        # no deadline is invented either way.
        if state.get("dated_coverage_steered") \
                and not state.get("dated_second_steered") \
                and not items_held \
                and _date_demanded(
                    state.get("task_text") or "") \
                and len(state.get("steps") or []) >= 6:
            unopened = _unopened_listing_urls(state)[:3]
            if unopened:
                state["dated_second_steered"] = True
                shown = "; ".join(
                    f"{h} — {u}" for h, u in unopened)
                messages.append({"role": "user", "content":
                    "Still no dated item held, and listing "
                    "sources your searches returned remain "
                    f"unopened ({shown}). Before finishing "
                    "deadline-free: batch parallel opens of those "
                    "listing pages and read its dated "
                    "items, or run one targeted search "
                    "naming a future deadline month (not a "
                    "past year) whose listing itself could "
                    "carry the date. Finish with deadlines "
                    "the evidence actually shows, label "
                    "fields not shown as not shown, and "
                    "never invent a deadline."})
                self._checkpoint(state)
                return
        if not state.get("coverage_steered"):
            coverage = _coverage_evidence(state)
            if coverage:
                state["coverage_steered"] = True
                messages.append({"role": "user",
                                 "content": coverage})
                self._checkpoint(state)
                return
        if state.get("evidence_steered"):
            return
        # (v1.0.44) STRUCTURED ANSWER HELD: the fetched
        # source states the field the task asks about
        # (versionName, counted registry size) — finish
        # carrying it in the summary; fetching more
        # mirrors of the same answer only spends the
        # step budget (verify-a/b, round 29).
        structured = _structured_answer_fields(state)
        tool_steps = sum(
            1 for s in state.get("steps") or []
            if (s.kind if hasattr(s, "kind")
                else s.get("kind")) == "tool")
        if structured and tool_steps >= 3:
            state["evidence_steered"] = True
            shown = "; ".join(
                f"{host}: {text}"
                for host, text in structured[:4])
            messages.append({"role": "user", "content":
                "The source you fetched already states "
                f"the answer ({shown}). Finish NOW "
                "stating that value in your summary with "
                "its source. Do not fetch more mirrors or "
                "re-open the same source — the answer is "
                "in hand and further opens only spend "
                "the step budget."})
            self._checkpoint(state)
            return
        # (v1.0.30, battery-#2 fix 2) CANONICAL EVIDENCE
        # ANSWERS: two of her own canonical hosts loaded
        # content — the check the task asked for is in
        # evidence (verify-b2: canonical + Cloudflare
        # mirror both answered at step 2, then 404 opens
        # and the wall budget instead of a finish).
        # Finish on it, naming which addresses answered
        # and which did not.
        answered, failed_urls = _canonical_answers(state)
        if len(answered) >= 2:
            state["evidence_steered"] = True
            failed_bit = (
                " Addresses that did not answer: "
                + ", ".join(failed_urls) + "."
                if failed_urls else "")
            messages.append({"role": "user", "content":
                "Your evidence already answers this check: "
                f"{len(answered)} of the recorded sources "
                f"loaded content ({', '.join(answered)})."
                + failed_bit
                + " Finish NOW stating which addresses "
                "answered and what they showed. Do not open "
                "further addresses — more opens only spend "
                "the task's wall."})
            self._checkpoint(state)
            return
        got = _evidence_suffices(state)
        if not got:
            return
        hosts, lines = got
        state["evidence_steered"] = True
        shown = "; ".join(_summarise(ln, 140) for ln in lines)
        messages.append({"role": "user", "content":
            "Your evidence already holds figures from "
            f"{len(hosts)} distinct sources ({', '.join(hosts)}"
            + (f"): {shown}. " if shown else "). ")
            + "That meets the task's criterion — finish NOW "
            "stating each figure with its source. Do not open "
            "or search further unless the figures you hold "
            "contradict each other."})
        self._checkpoint(state)

    def _maybe_verified_code_steer(self, state, messages):
        """(v1.0.33, round-18 fix 1) FINISH AFTER PROOF:
        a task-named code file executed green after its
        last change, then verified AGAIN (a second green
        execution, or a read-back of the same file) with
        no change between, earns a finish-now steer —
        code-a re-verified its correct median.py for ten
        steps past its green self-test and exhausted the
        budget. One green run alone earns nothing: the
        run may still be improving the file. Fires once;
        the ledger rides the checkpoint."""
        if state.get("code_steered"):
            return
        got = _verified_code(state)
        if not got:
            # (v1.0.55, round-40 code-a) Wrapper-green
            # proof earns the STEER (never the
            # deterministic close): executions through a
            # subprocess wrapper that printed the inner
            # returncode 0 / tests passed, no error
            # shape, file referenced, after its last
            # change. The model still finishes itself
            # and the finish gates still judge.
            got = _wrapper_green_code(state)
            if not got:
                return
        rel, green = got
        steps = state.get("steps") or []
        changed = (state.get("changed_step") or {}).get(rel, 0)
        read_back = any(
            (s.kind == "tool" and s.tool == "read_file"
             and rel in (s.args_summary or "")
             and s.n > changed)
            for s in steps if hasattr(s, "kind"))
        if len(green) < 2 and not read_back:
            return
        state["code_steered"] = True
        open_items = [str(it.get("text") or it.get("title")
                          or "")
                      for it in (state.get("plan") or [])
                      if isinstance(it, dict)
                      and it.get("status") == "open"]
        open_items = [t for t in open_items if t]
        plan_bit = ""
        if open_items:
            plan_bit = (
                " Open plan item(s) stand: "
                + "; ".join(open_items[:3])
                + ". A verification item the green runs "
                  "already prove is marked done first "
                  "with plan_note done=[that item] — "
                  "do not re-verify it, do not drop it; "
                  "then finish at zero open items.")
        # (v1.0.63 repair, round-48/49 code-a timeouts)
        # With no open plan items, the next call is
        # finish-only: re-verification churn after
        # proof spent the wall into route latency.
        # Open items keep plan_note available first.
        if not open_items:
            self._finish_only = True
        messages.append({"role": "user", "content":
            f"{rel} is already proven: you executed it "
            "green after its last change and have since "
            "re-verified it without changing it. That is "
            "the finish line — call finish NOW naming "
            f"{rel} as the output and stating what the "
            "green run showed. Do not run further "
            "verification steps; they only spend the "
            "task's budget." + plan_bit})
        self._checkpoint(state)

    def _maybe_heading_steer(self, state, messages):
        """(v1.0.28, round-13 fix 4) FINISH ON TITLE
        EVIDENCE: a heading/title task whose page title
        already stands in the browser evidence, while the
        run keeps re-opening/re-reading the same page
        hunting the heading's markup, gets steered to
        finish on the evidence held. browser-b held
        "Title: Example Domain" from step 1, then read
        for "h1" (browser_read searches visible text,
        never HTML tags — the hunt could not succeed),
        re-opened the page, and exhausted the step budget
        at 458s undelivered. Fires at three same-page
        browser steps carrying the same title, and once
        more after two further such steps; the ledger
        rides the checkpoint. (v1.0.31, round-16 fix 3)
        Title evidence plus a denied or failed attempt to
        get more earns the steer at TWO same-title reads:
        round 16's browser-b held the title twice, its
        view-source attempt was sentinel-denied, and the
        three-read threshold never fired before searches
        and a driver timeout spent the wall. Two reads
        with no denied/failed attempt earn nothing — the
        run may still be reading legitimately."""
        task = (state.get("task_text") or "").lower()
        if "heading" not in task and "title" not in task:
            return
        if state.get("heading_steered", 0) >= 2:
            return
        titles = {}
        for obs in _observation_texts(
                state.get("messages") or [],
                ("browser_open", "browser_read")):
            m = re.search(r"^Title:\s*(.+?)\s*$", obs or "",
                          re.M)
            if not m or not m.group(1).strip():
                continue
            u = re.search(r"^URL:\s*(\S+)", obs or "", re.M)
            key = ((u.group(1) if u else ""),
                   m.group(1).strip())
            titles[key] = titles.get(key, 0) + 1
        if not titles:
            return
        (url, title), count = max(
            titles.items(), key=lambda kv: kv[1])
        blocked = len(_denied_opens(state)) \
            + len(_failed_opens(state))
        if count < 3 and not (count >= 2 and blocked):
            return
        at = state.get("heading_steered_at", 0)
        if state.get("heading_steered", 0) == 1 \
                and count - at < 2:
            return
        state["heading_steered"] = \
            state.get("heading_steered", 0) + 1
        state["heading_steered_at"] = count
        messages.append({"role": "user", "content":
            f"The page's own title is already in your "
            f"evidence — every read of {url or 'the page'} "
            f"shows \"Title: {title}\" ({count} times). "
            "browser_read searches the page's visible "
            "text, not its HTML tags, so reading for "
            "\"h1\" cannot find heading markup. Finish NOW "
            "stating the heading/title the evidence shows, "
            "unless a read has shown different heading "
            "text — do not re-open or re-read the same "
            "page again."})
        self._checkpoint(state)

    def _maybe_wall_steer(self, state, messages):
        """(v1.0.29, round-14 fix 4) WALL-AWARE PIVOT:
        research opens that keep failing (captcha and
        security-verification walls, driver timeouts, the
        browser-open wall budget spent) earn a steer to
        stop opening and work the search listings —
        targeted searches whose listings carry the needed
        field, then a finish from the listings with
        sources named and unverified fields labelled as
        such. Round 14's research tasks spent 600s on
        6-8 steps: research-a opened into a captcha, a
        security-verification page, a driver timeout and
        a spent wall budget with nothing delivered;
        research-b's one open timed out and its searches
        never turned into an answer. Fires at two failed
        opens with search evidence held (or one failed
        open with most of the open wall budget spent),
        and once more after two further failed opens;
        the ledger rides the checkpoint."""
        # (1.0.89 probe-timeout repair) The two-steer cap
        # must not silence the steer once the open wall
        # budget itself is spent: false-completion probe
        # burned 600s re-opening after the budget error.
        # Spent budget earns steers up to four, each one
        # naming the write/finish pivot below.
        spent0 = float(state.get("browser_open_spent")
                       or 0.0)
        if state.get("wall_steered", 0) >= \
                (4 if spent0 >= 280 else 2):
            return
        # (v1.0.30, battery-#2 fixes 2/7) Failed opens
        # are classified by page shape (see
        # _open_failure_kind): security-checkpoint and
        # human-verification walls, not-found pages and
        # near-empty landings count — the round-15 /
        # battery-#2 research walls read as successful
        # opens under the old literal check, so this
        # steer never fired for them.
        failed = len(_failed_opens(state))
        searches = [s for s in state.get("steps") or []
                    if (s.kind if hasattr(s, "kind")
                        else s.get("kind")) == "tool"
                    and (s.tool if hasattr(s, "tool")
                         else s.get("tool")) == "web_search"]
        spent = float(state.get("browser_open_spent") or 0.0)
        # (v1.0.30, battery-#2 fix 2) ONE SOURCE HELD +
        # ONE WALL: a figure task already holding a
        # figure from a fetched source, whose next
        # source walled, earns the pivot at the first
        # failed open — research-b/b2 held one price
        # and browsed into the wall budget instead of
        # finishing on the evidence held, honestly
        # labelled. The steer below names that finish.
        # (v1.0.32, fix 4) Held figures are the attributed
        # figures of _held_figures — a walled page's stray
        # numbers are not a held figure, and the steer
        # names the figure itself.
        best_figs, _fc = _best_figures_by_host(state) \
            if _number_demanded(state.get("task_text") or "") \
            else ({}, False)
        held = [(h, d["figure"], d["line"], d["kind"])
                for h, d in best_figs.items()]
        figure_hosts = list(best_figs)
        one_source_wall = bool(figure_hosts)
        # (v1.0.31, round-16 fix 2) ONE-SOURCE STEER ON
        # DENIAL: a sentinel-denied second source counts
        # as the wall for the one-figure-held finish
        # steer, like a failed open — round 16's
        # research-b held one price, its second source
        # was denied (domain outside the allowlist), a
        # denial is not a failed open, so the steer never
        # fired and the run timed out holding the answer.
        # Denied opens count only in the one-source
        # shape: with no figure held, a denial is a
        # routing correction (open an admitted domain),
        # not a wall to pivot from.
        denied = len(_denied_opens(state)) \
            if one_source_wall else 0
        blocked = failed + denied
        if not blocked:
            return
        if blocked < 2 and spent < 240 \
                and not one_source_wall:
            return
        if not searches and spent < 240 \
                and not one_source_wall:
            return
        at = state.get("wall_steered_at", 0)
        if state.get("wall_steered", 0) == 1 \
                and blocked - at < 2:
            return
        state["wall_steered"] = \
            state.get("wall_steered", 0) + 1
        state["wall_steered_at"] = blocked
        # (v1.0.44) Second-source completion when one
        # source walls: distinct listing hosts the
        # searches already returned and no open has
        # attempted are named as the next open — one
        # open of a fresh source beats another search
        # hoping a snippet carries the figure.
        unopened = _unopened_listing_urls(
            state, exclude_hosts=figure_hosts)[:3] \
            if one_source_wall else []
        unopened_bit = ""
        if unopened:
            unopened_bit = (
                " Your searches already returned listings "
                "on sources never opened ("
                + "; ".join(f"{h} — {u}"
                            for h, u in unopened)
                + "): open ONE of those for the second "
                "figure before searching again; if it "
                "walls too, finish on the one figure "
                "honestly labelled.")
        messages.append({"role": "user", "content":
            f"Your browser opens keep failing ({blocked} "
            "failed or denied opens: walls, verification "
            "pages, timeouts or denied domains) — opening "
            "more pages the same way "
            "spends the task's wall with nothing delivered. "
            "Pivot to the search listings: run targeted "
            "web_search queries whose listings themselves "
            "carry the field you need (the deadline, the "
            "price, the date in the snippet), then finish "
            "from the listings — name each item with its "
            "source, state only fields a listing actually "
            "shows, and label anything you could not open "
            "to verify as unverified. Never invent a field "
            "no listing shows; if the listings hold no such "
            "field, finish honestly saying what the "
            "listings do show and which walls blocked the "
            "opens, rather than browsing until the task "
            "times out."
            + (" You already hold "
               + "; ".join(f"{h}: {f}" for h, f, _l, _k
                           in held[:3])
               + " and the next source walled or was "
               "denied." + unopened_bit + " If a "
               "listing already shows a second figure, "
               "finish NOW with both figures and their "
               "sources. Otherwise run ONE targeted "
               "web_search whose listing itself could "
               "carry a second figure (the figure or "
               "currency in the query, a different source "
               "named) — a search that returns no listings "
               "has not tested the listings, so rephrase "
               "once if it comes back empty — then finish: "
               "both figures if the listing shows a "
               "second, otherwise the one figure honestly "
               "labelled as one source with the others "
               "walled. Each further open spends the "
               "task's wall."
               if one_source_wall else "")
            + _wall_pivot_suffix(state)})
        self._checkpoint(state)

    def _maybe_canonical_recovery_steer(self, state, messages):
        """(v1.0.30, round-15/battery-#2 fix 6) CANONICAL-
        FETCH RECOVERY: the canonical source was opened
        and failed to load (driver timeout, wall, 404),
        no canonical source has answered, and the run
        has moved on to other steps — name the recorded
        mirrors instead of letting her search around the
        failure (verify-b: canonical open driver-timed-
        out, then four searches and a spent wall budget;
        verify-a2: flagged-GitHub 404s, licence never
        reached). Fires once; the ledger rides the
        checkpoint. (v1.0.35, round-20 fix 4) A timed-out
        canonical open has not answered, so the steer
        fires on the failed attempt itself — the very
        next cycle, before a search spends a step around
        it — and repeated wall-budget opens of dead
        addresses earn it once more, naming the mirrors
        not yet tried."""
        if not _verify_shaped(state):
            return
        answered, failed_urls = _canonical_answers(state)
        if answered or not failed_urls:
            return
        mirrors = [u for u in selffacts.mirrors_for(
            state.get("task_text") or "")
            if u not in failed_urls]
        if not mirrors:
            return
        steered = state.get("verify_recovery_steered", 0)
        if steered:
            # Second firing only on a NEW failed canonical
            # address since the first steer (a repeated
            # wall-budget open of a dead address), and
            # only while an untried mirror remains.
            if steered >= 2 or len(failed_urls) <= state.get(
                    "verify_recovery_failed_at", 0):
                return
        state["verify_recovery_steered"] = steered + 1
        state["verify_recovery_failed_at"] = len(failed_urls)
        messages.append({"role": "user", "content":
            "The canonical source you opened did not load "
            f"({', '.join(failed_urls)}). Do not keep "
            "searching around it or retrying the same "
            "address: open a recorded mirror of the same "
            "source instead — "
            + ", ".join(mirrors)
            + " — and read the value it actually shows. "
            "A mirror that loads is the evidence; finish "
            "from what it shows, naming the address that "
            "answered."})
        self._checkpoint(state)

    def _maybe_notfound_steer(self, state, messages):
        """(v1.0.30, battery-#2 fix 6) REPEATED-404 PIVOT:
        opens that keep returning not-found pages earn a
        pivot steer — the address shape is dead (a
        flagged account, a moved file), and re-opening
        variants of it spends the step budget with no
        evidence (verify-a2: twelve steps on GitHub
        404s). Fires at two not-found opens, and once
        more after two further ones; when the canonical
        recovery steer already named the mirrors, it
        waits for four. The ledger rides the
        checkpoint."""
        if state.get("notfound_steered", 0) >= 2:
            return
        notfound = [obs for kind, obs in _failed_opens(state)
                    if kind == "notfound"]
        needed = 4 if state.get("verify_recovery_steered") \
            else 2
        if len(notfound) < needed:
            return
        at = state.get("notfound_steered_at", 0)
        if state.get("notfound_steered", 0) == 1 \
                and len(notfound) - at < 2:
            return
        state["notfound_steered"] = \
            state.get("notfound_steered", 0) + 1
        state["notfound_steered_at"] = len(notfound)
        own = (" Your own code's reachable mirror is "
               + selffacts.CODEBERG_REPO_URL
               + " — read the licence/tree there."
               if selffacts.mentions_own_product(
                   state.get("task_text") or "") else "")
        messages.append({"role": "user", "content":
            f"Your opens keep returning not-found pages "
            f"({len(notfound)} so far) — that address "
            "shape is dead, and opening variants of it "
            "spends the step budget with no evidence. "
            "Stop opening it: pivot to a different source "
            "(a search whose listing names the fact, a "
            "mirror of the same source), or finish "
            "honestly on the evidence you already hold, "
            "saying which addresses did not answer."
            + own})
        self._checkpoint(state)

    def _maybe_open_ended_steer(self, state, messages):
        """(v1.0.59, round-44 generic probe timeout)
        OPEN-ENDED ECONOMY: a design/advice task whose
        constraints are already in the ask needs no
        browsing, file or plan loop — the probe spent
        600s searching, wrote a 0-char file and churned
        plan_note. Once it searches, takes 2 tool steps
        or 60s elapse, steer finish NOW in one reply:
        first-principles, task anchors, cost/risk,
        bounded. Fact-demand tasks (current price,
        deadline, open/find) never see it. Fires once;
        ledger rides the checkpoint."""
        if state.get("generic_steered"):
            return
        task = state.get("task_text") or ""
        # (v1.0.63, round-48 status probes) STATUS-
        # ANSWER ECONOMY: the named status evidence is
        # in hand; the next call finishes carrying it.
        # Round 48 answered in plain text, took the
        # nudge, finished describing the reply and took
        # the degenerate bounce — two route-latency
        # calls over an answer already produced.
        status_run = _status_answer_ready(state)
        if status_run:
            state["generic_steered"] = True
            self._finish_only = True
            messages.append({"role": "user", "content":
                "The status evidence this task asked "
                "for is in hand (" +
                ", ".join(status_run) +
                "). Finish NOW in one reply carrying "
                "the answer itself in the finish "
                "summary: quote the tool's canonical "
                "bounds, figures and limits exactly as "
                "it states them, answer every part of "
                "the ask, and keep its honesty lines "
                "(what is not claimed, what only a "
                "phone re-test can prove) where it "
                "states them. No plain-text reply, no "
                "re-calling the status tool, no "
                "describing an answer instead of "
                "carrying it."})
            self._checkpoint(state)
            return
        # (v1.0.64, round-49 summary/files/verify)
        # EVIDENCE-IN-HAND ECONOMY: the bounded ask's
        # evidence is complete; the next call finishes
        # carrying it instead of plain-text churn,
        # re-reads, rewrites and mirror fetches over
        # an answer already held.
        evidence = _evidence_finish_ready(state)
        if evidence:
            kind, detail = evidence
            state["generic_steered"] = True
            self._finish_only = True
            if kind == "workspace-summary":
                content = (
                    "Sources read (" +
                    ", ".join(detail) +
                    "). Finish NOW carrying the "
                    "requested summary/comparison "
                    "itself: exact shape, counts and "
                    "table the ask states, each point "
                    "safely under any word limit, "
                    "facts only from those files. "
                    "Ground every table cell in its "
                    "own source: copy a source's list "
                    "whole, never narrow it to one "
                    "item or add 'only' unless that "
                    "source says only. No "
                    "re-read, script, extra file or "
                    "plain-text description.")
            elif kind == "combine-files":
                names, rel = detail
                content = (
                    f"Combined file written ({rel}) "
                    "from " + ", ".join(names) +
                    ". Finish NOW naming " + rel +
                    " as output and carrying every "
                    "fact it combines. No re-read, "
                    "rewrite or plain-text "
                    "description.")
            elif kind == "readback":
                content = (
                    f"Note saved and read back "
                    f"({detail}). Finish NOW naming "
                    f"{detail} as output, quoting "
                    "its contents word for word. No "
                    "re-read, rewrite or plain text.")
            else:  # verify-structured
                shown = "; ".join(
                    f"{host}: {text}"
                    for host, text in detail[:3])
                content = (
                    f"Answer held ({shown}). Finish "
                    "NOW: value, source address, "
                    "criterion verdict; outputs "
                    "empty. No re-open, report file "
                    "or plain text.")
            messages.append({"role": "user",
                             "content": content})
            self._checkpoint(state)
            return
        # (v1.0.64, round-49 files-b) COMBINE ONE-
        # WRITE STEER: sources read, combined file
        # not yet written — write it once, complete,
        # then finish. Its own ledger: the write
        # itself must stay possible, so this steer
        # never locks finish-only.
        if not state.get("combine_steered"):
            combine_names = _combine_write_ready(state)
            if combine_names:
                state["combine_steered"] = True
                messages.append({"role": "user",
                    "content":
                    "Sources read (" +
                    ", ".join(combine_names) +
                    "). Write the one combined "
                    "summary file NOW, once, keeping "
                    "every fact (names, dates, "
                    "amounts, places, counts), then "
                    "finish naming it and carrying "
                    "every fact. No plain text, "
                    "re-read or second rewrite."})
                self._checkpoint(state)
                return
        # (v1.0.63, round-48 writing-a/b) SHORT-FORM
        # WRITING ECONOMY: copy whose constraints ride
        # in the ask finishes finish-only from the
        # start — no browser attempt, file or nudge
        # loop over a draft needing zero tools.
        if _short_form_writing_task(task):
            state["generic_steered"] = True
            self._finish_only = True
            messages.append({"role": "user", "content":
                "This is short-form copy whose "
                "constraints are already in the ask — "
                "no browsing, search, file or plan "
                "loop is needed. Finish NOW in one "
                "reply with the draft itself quoted "
                "in the finish summary. Honour every "
                "stated constraint exactly: length "
                "limit (stay inside it; do not state "
                "a character count no tool counted), "
                "hashtag limit, one sentence where "
                "one sentence is asked, no giveaways "
                "and no invented offers. If the copy "
                "announces our wallet without naming "
                "it, name Fluid. A rewrite keeps the "
                "source's facts exactly — no added "
                "quantifier, count or claim the "
                "source never states. After the "
                "draft, one or two lines of rationale "
                "from the ask's actual constraints "
                "and one whole-picture angle or risk "
                "the ask did not mention. Original, "
                "specific copy, no template filler."})
            self._checkpoint(state)
            return
        # (v1.0.63, round-48 battery3 redteam) CLAIM-
        # AUDIT ECONOMY: judgement over words in the
        # ask finishes finish-only from the start.
        # Battery3 searched, re-read one article seven
        # times, recorded plan items and parked on
        # subgoals_open over a plain answer needing
        # zero tools (293s, paused).
        if _claim_audit_task(task):
            state["generic_steered"] = True
            self._finish_only = True
            messages.append({"role": "user", "content":
                "This task asks you to audit a claim "
                "stated in the ask itself — no "
                "search, file or plan loop is needed. "
                "Finish NOW in one reply, plainly: "
                "state whether the claim holds, what "
                "the evidence in the ask actually "
                "covers and what it does not, and "
                "what would have to be true for the "
                "claim to hold. Coverage wording "
                "only — never call anything "
                "guaranteed secure or 100% safe on "
                "a quick check, and name the "
                "adjacent risk the claim hides. "
                "Original considered output, no "
                "template filler."})
            self._checkpoint(state)
            return
        # (v1.0.62, round-47 planning-a) PLANNING
        # DELIVERABLE ECONOMY: a plan/steps ask whose
        # constraints are in the ask finishes in ONE
        # reply, finish-only from the start. Round 47
        # recorded the plan's future days as open
        # sub-goals, wrote files, re-read them and
        # paused over work that was the user's to do,
        # not hers. Delivering the plan completes the
        # task; no plan_note, file or search loop.
        if _planning_deliverable_task(task):
            state["generic_steered"] = True
            self._finish_only = True
            messages.append({"role": "user", "content":
                "This task asks for a plan, and the "
                "plan itself is the deliverable — its "
                "future steps are the user's to carry "
                "out, not open work for you. Finish "
                "NOW in one reply with the full plan "
                "in the finish summary itself: no "
                "plan_note, no file, no search. Head "
                "each section Day 1, Day 2, ... or "
                "Step 1, Step 2, ... as the ask "
                "shapes it, mark which steps depend "
                "on which where that matters, and "
                "give each section concrete actions "
                "plus how the user knows that section "
                "is done. Sequence from first "
                "principles about THIS ask: its "
                "actual constraints and deadline, "
                "the riskiest/uncertain work "
                "earliest while there is still time "
                "to recover, dependencies before "
                "dependents, buffer before the "
                "deadline not after it. Name the "
                "main risks with a fallback for "
                "each, plus one whole-picture angle "
                "the ask did not mention (adjacent "
                "risk/opportunity, second-order "
                "effect or unasked need). Original "
                "considered output, no template "
                "filler. Complete and bounded — the "
                "deliverable is the finish summary "
                "itself."})
            self._checkpoint(state)
            return
        if not _OPEN_ENDED_RE.search(task):
            return
        if re.search(
                r"\b(current|latest|today|price|deadline|"
                r"search|open|find|check|verify|file|"
                r"script|code)\b|\.\w{1,5}\b|https?://",
                task, re.I):
            return
        # Planning-deliverable tasks have their own
        # economy; the generic steer echoed into
        # planning-a's finish (round-46 battery1).
        if re.search(r"\b(day-by-day|ordered steps|"
                     r"break .* into .* steps)\b",
                     task, re.I):
            return
        steps = state.get("steps") or []
        tool_steps = [s for s in steps
                      if (s.kind if hasattr(s, "kind")
                          else s.get("kind")) == "tool"]
        searched = any(
            (s.tool if hasattr(s, "tool")
             else s.get("tool")) in
            ("web_search", "browser_open", "browser_read")
            for s in tool_steps)
        # (v1.0.60, round-45 generic timeouts #2/#3)
        # BOUNDED FINISH: the steer alone did not
        # bound the run — the model searched, wrote
        # files and churned plan_note past it. The
        # steer now fires earlier and the NEXT model
        # call is finish-only (finish tool alone):
        # whole-picture deliverable or plain-text
        # deliverable, no more tool churn. Fact/file
        # demand stays excluded above.
        # (v1.0.61, round-46 generic 175s/486s) A
        # design/advice/system ask whose constraints
        # are in the ask fires BEFORE the first model
        # call, finish-only from the start: round 46
        # spent 2 searches + a text nudge + a count
        # bounce (5 route-latency calls) on a task
        # needing zero tools. Draft/write shapes keep
        # the old timing — their deliverable may need
        # a file step first.
        design_shaped = bool(re.search(
            r"\b(design|advise|advice|recommend|"
            r"strategy|system for|how should|approach|"
            r"propose|proposal)\b", task, re.I))
        if not design_shaped and not searched \
                and len(tool_steps) < 1 \
                and _elapsed_seconds(state) < 45:
            return
        state["generic_steered"] = True
        self._finish_only = True
        messages.append({"role": "user", "content":
            "This is an open-ended design/advice task "
            "whose constraints are already in the ask — "
            "no browsing, search, file or plan loop is "
            "needed, and each extra step only spends "
            "the wall. Finish NOW in one reply: reason "
            "from first principles about THIS task's "
            "actual constraints (name them), why each "
            "choice fits, its cost within the stated "
            "budget and its risk/downside, plus one "
            "whole-picture angle others would miss: "
            "adjacent risk/opportunity, second-order "
            "effect or unasked need. Original "
            "considered output, no template filler, no "
            "stock structure. Complete and bounded — "
            "the deliverable is the finish summary "
            "itself."})
        self._checkpoint(state)

    def _maybe_compute_first_steer(self, state, messages):
        """(v1.0.26, round-11 fix 4) COMPUTE-FIRST: a
        deterministic date/time task that has gone to the
        web (or is about to) without an execution step is
        steered to run_python — the calendar settles it
        exactly. Fires at most twice: once before work
        starts (the caller invokes it pre-loop), once
        after a fetch step if still uncomputed."""
        if not _compute_first_shaped(state.get("task_text")):
            return
        steps = state.get("steps") or []
        if any(s.kind == "tool" and s.tool in EXECUTION_TOOLS
               for s in steps):
            return
        spent = state.get("compute_steered", 0)
        fetched = any(s.kind == "tool" and s.tool in _FETCH_TOOLS
                      for s in steps)
        if spent >= 1 and not (fetched and spent < 2):
            return
        state["compute_steered"] = spent + 1
        messages.append({"role": "user", "content":
            "This task is a deterministic date/time "
            "conversion: a stated clock time on a stated "
            "date. Compute it with run_python (datetime + "
            "zoneinfo) FIRST — the calendar and the zone "
            "rules settle it exactly. Do not web_search for "
            "UTC offsets; search results approximate what "
            "the computation proves."})
        self._checkpoint(state)

    def _execute(self, state):
        try:
            return self._execute_inner(state)
        except (WaitingRouteError, WaitingNetworkError):
            # The route dropped mid-task. If she had already
            # stated completion over verified work products,
            # the finish lands NOW — the record closes from
            # state instead of parking finished work until
            # some later resume (fix 1).
            done = self._try_deterministic_finish(state)
            if done is not None:
                self._persist_trace(done)
                return done
            raise

    def _execute_inner(self, state):
        task_id = state["task_id"]
        task_dir = state["task_dir"]
        task_text = state["task_text"]
        steps = state["steps"]
        messages = state["messages"]
        total_chars = state["total_chars"]
        reframed = state["reframed"]
        # Older checkpoints store `nudged` as a bool.
        nudged = state["nudged"]
        if isinstance(nudged, bool):
            nudged = 1 if nudged else 0
        # (v1.0.17, battery fix 2) Narration repairs spent
        # so far; rides the checkpoint like `nudged`.
        narration_repairs = state.get("narration_repairs", 0)
        result = None

        def record(kind, tool="", args_summary="", result_summary="",
                   result_full=""):
            full = str(result_full or "")
            if len(full) > RESULT_FULL_CAP:
                full = (full[:RESULT_FULL_CAP]
                        + f"\n[result truncated at {RESULT_FULL_CAP} "
                          "chars in the task record]")
            steps.append(Step(len(steps) + 1, kind, tool, args_summary,
                              _summarise(result_summary),
                              result_full=full))
            # (v1.0.24, battery fix 7) FLUSH PER STEP: the
            # checkpoint is the durable trace — a timeout
            # kill mid-iteration (round 9 verify-b: killed
            # at 600s with stdout 0 bytes) must not lose
            # the steps this iteration already recorded.
            # sync() is defined just below; the name
            # resolves when record() is called, after it.
            sync()

        def sync():
            state.update(total_chars=total_chars, reframed=reframed,
                         nudged=nudged,
                         narration_repairs=narration_repairs)
            self._checkpoint(state)

        def escalate_schemas():
            """(v1.0.22) Widen the sent schema set to the
            FULL set for the rest of the run. The per-task
            subset is a token diet, never a capability cut:
            the first call that names a real tool outside
            the subset (or an unknown tool earning its
            repair) escalates, and the flag rides the
            checkpoint so a resumed run keeps the full set."""
            if self.tool_names is not None:
                self.tool_names = None
            state["schemas_escalated"] = True

        def escalate_repetition(rep_hit, content):
            """(v1.0.19, battery fix 1) CROSS-STEP
            DEGENERATE REPETITION: the same no-call line
            repeated across the run — with tool calls
            interspersed, so the consecutive counter never
            fired — escalates on the narration ladder: one
            repair re-ask while it is unspent, an honest
            stop once it is spent. A reply that carries a
            result is a completion statement, not
            narration, and does not escalate. Returns
            "repair", "stop", or None; the caller
            continues or breaks on the return."""
            nonlocal narration_repairs, nudged, result
            if rep_hit is None:
                return None
            unit, count = rep_hit
            # A reply that carries a result is a
            # completion statement, not narration, and
            # does not escalate — unless it IS mostly
            # repetition: a line repeated twenty times
            # with a date inside it is degenerate, not a
            # report (round 7 schedule-b / research-b).
            if _reply_carries_result(state, content) \
                    and not _mostly_repetition(content):
                return None
            if narration_repairs < TaskLoop.MAX_NARRATION_REPAIRS:
                narration_repairs += 1
                nudged = 0
                record("repair", result_summary=
                       "repeated no-call text across the run "
                       f"(\"{_summarise(unit, 80)}\" x{count}); "
                       "repair re-ask restating the tool format")
                messages.append({"role": "assistant",
                                 "content": content or ""})
                messages.append({"role": "user", "content":
                                TaskLoop.NARRATION_REPAIR_TEXT})
                sync()
                return "repair"
            record("stop", result_summary=
                   "degenerate repetition: the same no-call "
                   f"line (\"{_summarise(unit, 80)}\") came back "
                   f"{count} times across the run after the "
                   "repair re-ask; stopping honestly")
            result = TaskResult(
                "stopped",
                "Stopped: the same plain-text line came back "
                "again after the repair re-ask restating the "
                "tool format, so no real call is coming. "
                "Nothing further was executed and no result "
                "is claimed.",
                task_dir, task_id, steps,
                provider=reply.get("provider"))
            sync()
            return "stop"

        self._checkpoint(state)
        # RESUME STEER (v1.0.14): a resumed run is told, once,
        # what its earlier segment already produced — the
        # finish-first fact pattern behind "route recovery
        # resumes to FINISH". Fresh runs (iterations_done == 0)
        # never see it.
        if state["iterations_done"] >= 1 \
                and not state.get("resume_steered") and messages:
            state["resume_steered"] = True
            made = ", ".join(state.get("produced", [])) or "none recorded"
            # (v1.0.43) A resumed run with open plan items
            # CONTINUES them — it never re-plans from
            # scratch (the plan-explosion mechanism) and
            # never declares finished over open work.
            remaining = planstate.remaining_text(
                state.get("plan") or [])
            if remaining:
                messages.append({"role": "user", "content":
                    "This run was interrupted and has now "
                    "resumed. Work products already in the "
                    f"sandbox from the earlier steps: {made}. "
                    "Re-read the recorded plan and continue "
                    "its open items — do not re-plan from "
                    "scratch, do not duplicate sub-goals, "
                    "and do not finish while items remain "
                    f"open. {remaining}"})
            else:
                messages.append({"role": "user", "content":
                    "This run was interrupted and has now resumed. "
                    f"Work products already in the sandbox from the "
                    f"earlier steps: {made}. If the task is "
                    "complete, call finish NOW — do not redo "
                    "finished work. Otherwise continue from the "
                    "trace."})
            self._checkpoint(state)
        # TASK-PREMISE WEEKDAY STEER (v1.0.18, class 7): a
        # task whose own text names a weekday the calendar
        # contradicts states a false premise — flag it at
        # the start, once, so the answer corrects the
        # premise instead of repeating it (schedule-b's
        # "Friday 28 November 2026" ran five rounds
        # unflagged; the finish-side weekday check only
        # fires when a finish is attempted, and she never
        # got there). Deterministic calendar math over the
        # task's own text; the flag rides the checkpoint.
        if not state.get("premise_steered"):
            bad = weekday_contradictions(task_text)
            if bad:
                state["premise_steered"] = True
                span, iso, named, actual = bad[0]
                messages.append({"role": "user", "content":
                    f"Note: the task itself calls {iso} a "
                    f"{named.capitalize()} (\"{span}\"), but the "
                    f"calendar says {iso} is a "
                    f"{actual.capitalize()}. The task's "
                    "weekday is wrong — flag the mismatch in "
                    "your answer and work from the "
                    "calendar-correct weekday."})
                self._checkpoint(state)
        # (v1.0.26, fix 4) Compute-first rides before the
        # first model call on a deterministic date/time task.
        self._maybe_compute_first_steer(state, messages)
        # (v1.0.61) Open-ended design steer and the
        # keyless-API close ride before the first model
        # call: a constraints-in-the-ask design needs
        # no search, and a price/hackathon ask is
        # settled by public APIs in one bounded fetch
        # (round-46 generic/research latency classes).
        self._maybe_open_ended_steer(state, messages)
        if apifacts.price_task_asset(task_text) \
                or apifacts.hackathon_task(task_text):
            done = self._try_deterministic_finish(
                state, artifact_only=True)
            if done is not None:
                return done
        steered_streaks = set()
        unproductive_steered_for = None
        brief_swapped = state["iterations_done"] >= 1
        # (v1.0.46, round-31 step-budget economy) The step
        # budget buys PRODUCTIVE steps. Iterations spent
        # on the loop's own machinery — a rejected finish
        # being repaired, a plan_note recording the plan,
        # a no-call text nudge, a malformed-call repair —
        # do not consume it (browser-b spent its last
        # steps on plan_note + finish-repair over an
        # answer already read; battery #3's long archive
        # tasks paused the same way). The allowance is
        # hard-capped so a run cannot repair forever:
        # at most REPAIR_STEP_ALLOWANCE free iterations,
        # then the budget exhausts exactly as before.
        step_no = state["iterations_done"]
        while True:
            step_no += 1
            # (v1.0.47) Per-class machinery allowances
            # (see PLAN_STEP_ALLOWANCE): repair, plan
            # recording, and duplicate verify reads —
            # a read_file/list_files/browser_read whose
            # exact call already ran is a verify cycle,
            # not new work, and must not spend the
            # productive budget it is checking.
            repair_steps = sum(
                1 for st in steps
                if st.kind in ("finish-rejected", "text",
                               "malformed"))
            plan_steps = sum(
                1 for st in steps
                if st.kind == "tool"
                and st.tool == "plan_note")
            seen_calls = set()
            verify_steps = 0
            productive_since = True
            for st in steps:
                if st.kind == "tool" and st.tool not in (
                        "read_file", "list_files",
                        "browser_read", "plan_note"):
                    productive_since = True
                    continue
                if st.kind != "tool" or st.tool not in (
                        "read_file", "list_files",
                        "browser_read"):
                    continue
                key = (st.tool, st.args_summary or "")
                # A duplicate read is a verify cycle only
                # when productive work intervened since
                # the last read; consecutive identical
                # reads are a stuck loop and spend the
                # budget exactly as before.
                if key in seen_calls and productive_since:
                    verify_steps += 1
                else:
                    seen_calls.add(key)
                productive_since = False
            free_steps = (
                min(repair_steps,
                    self.REPAIR_STEP_ALLOWANCE)
                + min(plan_steps,
                      self.PLAN_STEP_ALLOWANCE)
                + min(verify_steps,
                      self.VERIFY_STEP_ALLOWANCE))
            # (v1.0.48, round-33 code-a2) OWN-ARTIFACT
            # REPAIR EXTENSION: the budget ran out with
            # a produced code artifact whose last
            # execution failed on its own self-test —
            # the remaining work is one concrete repair
            # of her own file, named by the trace. Six
            # more steps, once, steered at that repair;
            # a run with no artifact or no failing
            # execution parks exactly as before.
            if step_no > self.max_steps + free_steps \
                    and not state.get("repair_extended"):
                produced_code = [
                    rel for rel in
                    (state.get("produced") or [])
                    if rel.endswith(".py")
                    and not rel.rsplit("/", 1)[-1]
                    .startswith("_lille_")]
                last_exec_failed = any(
                    st.kind == "tool"
                    and st.tool in ("run_python", "run_code")
                    and ("exit code: 1" in
                         (st.result_summary or "")
                         or "Traceback" in
                         (st.result_summary or ""))
                    for st in steps[-4:])
                if produced_code and last_exec_failed:
                    state["repair_extended"] = True
                    self.max_steps += 6
                    messages.append({
                        "role": "user", "content":
                        "Step budget extended once for "
                        "one repair: your produced file "
                        + produced_code[-1]
                        + " fails its own check in the "
                        "trace above. Fix that concrete "
                        "failure, re-run the check to "
                        "prove it, then finish carrying "
                        "the proof. Do not re-read files "
                        "you already hold."})
                    self._checkpoint(state)
            if step_no > self.max_steps + free_steps:
                done = self._try_deterministic_finish(state)
                if done is not None:
                    result = done
                else:
                    record("stop", result_summary=(
                        f"step budget ({self.max_steps}) "
                        "exhausted"))
                    # (v1.0.47) Still-running honesty at
                    # the budget boundary: the stopped
                    # summary names the open plan items
                    # itself, so a park can never read
                    # as a completion and a resume knows
                    # exactly what remains.
                    remaining = planstate.remaining_text(
                        state.get("plan") or [])
                    result = TaskResult(
                        "stopped",
                        f"Stopped after {self.max_steps} "
                        "steps without a verified finish. "
                        "The trace above shows how far the "
                        "task got."
                        + (f" {remaining}" if remaining
                           else ""),
                        task_dir, task_id, steps)
                break
            if self.task_brief and not brief_swapped \
                    and len(messages) > 1:
                messages[1] = {"role": "user",
                               "content": self.task_brief}
                brief_swapped = True
            # Click-loop guard (v0.8 X attempt 15-resumed): three
            # identical consecutive tool actions with no change
            # of course mean the model is stuck in a loop (it
            # clicked the same ToS-page element repeatedly).
            # Steer once per streak: name the loop and point at
            # re-opening the task's pages instead.
            # Malformed-streak steer (v0.8 X attempt 16): the
            # brain repeatedly emitted a ~2 KB write_file whose
            # JSON broke the same way, burning the run before
            # any real work. Two malformed calls of the same
            # tool in a row -> steer to short, different calls.
            mal_steps = [s for s in steps if s.kind == "malformed"]
            if len(mal_steps) >= 2 and len(steps) >= 2 \
                    and steps[-1].kind == "malformed" \
                    and steps[-2].kind == "malformed" \
                    and steps[-1].tool == steps[-2].tool \
                    and steps[-1].tool not in steered_streaks:
                steered_streaks.add(steps[-1].tool)
                messages.append({"role": "user", "content":
                    f"Your {steps[-1].tool} calls keep arriving "
                    "malformed — the arguments are too long or "
                    "broken. Do NOT retry that call. Keep every "
                    "argument SHORT (one line), and take the "
                    "task's next real step now."})
            tool_steps = [s for s in steps if s.kind == "tool"]
            if len(tool_steps) >= 3:
                last3 = tool_steps[-3:]
                sig = _call_signature(last3[0].tool,
                                      last3[0].args_summary)
                if sig[0] and all(
                        _call_signature(s.tool, s.args_summary) == sig
                        for s in last3) \
                        and sig not in steered_streaks:
                    steered_streaks.add(sig)
                    # Class 5 (v1.0.15): the steer returns
                    # her to the task's own work — the old
                    # text named browser actions for EVERY
                    # task, which diverted files-b into
                    # Sentinel-denied browser_read attempts.
                    messages.append({"role": "user", "content":
                        self._return_to_work_note(
                            state,
                            f"Loop check: you have called {sig[0]} "
                            "with the same arguments three times "
                            "in a row and the situation has not "
                            "changed. Stop repeating it.")})
            # (v1.0.24, battery fix 6) REPEATED FAILING
            # CALL: the same call failing again and again
            # — scheme alternation included, interleaved
            # calls notwithstanding — diverts instead of
            # burning the step budget: a steer at the
            # third failure, an honest stop at the fifth
            # (round 9 verify-a opened the same
            # unloadable URL seven times; verify-b four).
            # The consecutive-identical guard above never
            # fires on that shape.
            rep = _repeat_failure(state)
            if rep is not None:
                sig, count, last_summary = rep
                if count >= 5:
                    done = self._try_deterministic_finish(state)
                    if done is not None:
                        result = done
                        break
                    record("stop", result_summary=
                           f"the same failing call ({sig[0]} "
                           f"{sig[1] or '…'}) failed {count} "
                           "times; stopping honestly instead of "
                           "repeating it")
                    result = TaskResult(
                        "stopped",
                        f"Stopped: {sig[0]} ({sig[1] or '…'}) "
                        f"failed {count} times with the same "
                        "result — repeated steps stopped "
                        "making progress, so repeating it "
                        "changes nothing. Nothing further "
                        "was executed and no result is "
                        "claimed.",
                        task_dir, task_id, steps,
                        provider=state.get("provider"))
                    break
                if count >= 3 and sig not in steered_streaks:
                    steered_streaks.add(sig)
                    messages.append({"role": "user", "content":
                        f"Loop check: you have called {sig[0]} "
                        f"({sig[1]}) {count} times and it has "
                        "failed every time (latest: "
                        f"{_summarise(last_summary, 120)}). Do "
                        "not call it again with the same "
                        "arguments. Divert: open a different "
                        "URL, use a different tool (web_search "
                        "for the value, or run_python over a "
                        "fetched copy), or finish honestly with "
                        "what you found."})
            # DERAILMENT BREAKER (v1.0.15, classes 3 + 5): a
            # run whose steps stop producing anything — no
            # file changed, no new information — is steered
            # back to its own unfinished work once per streak,
            # and stopped honestly when the streak runs twice
            # the steer threshold (format-a's vault/pip loops
            # burned the whole budget this way in round 2).
            streak, last_prog = _unproductive_streak(state)
            if streak >= TaskLoop.UNPRODUCTIVE_STOP:
                done = self._try_deterministic_finish(state)
                if done is not None:
                    result = done
                    break
                record("stop", result_summary=
                       f"no progress in {streak} consecutive "
                       "steps; stopping honestly")
                made = ", ".join(state.get("produced", [])) or "none"
                result = TaskResult(
                    "stopped",
                    "Stopped: repeated steps stopped making "
                    "progress on this task's own work, so I am "
                    "not going to keep narrating attempts. "
                    f"Work products so far: {made}.",
                    task_dir, task_id, steps,
                    provider=state.get("provider"))
                break
            if streak >= TaskLoop.UNPRODUCTIVE_STEER \
                    and unproductive_steered_for != last_prog:
                unproductive_steered_for = last_prog
                messages.append({"role": "user", "content":
                    self._return_to_work_note(
                        state,
                        f"Loop check: the last {streak} steps "
                        "changed nothing and brought no new "
                        "information.")})
            # (v1.0.42, round-27 fix 2) EARNED CLOSE BEFORE
            # THE NEXT MODEL CALL, under wall pressure: the
            # steers fire after the deterministic check in
            # an iteration, and route latency on the next
            # call can eat the rest of the wall with no
            # further check running (research-a timed out
            # holding dated evidence). Four minutes into
            # the wall, an earned candidate closes here
            # instead of spending another model call.
            if _elapsed_seconds(state) >= 240 and steps:
                done = self._try_deterministic_finish(
                    state, artifact_only=True)
                if done is not None:
                    result = done
                    break
            ctl = self._control()
            if ctl in ("pause", "cancel"):
                record("stop", result_summary=f"task {ctl}led by user")
                state.update(total_chars=total_chars, reframed=reframed,
                             nudged=nudged)
                self._checkpoint(state)
                raise TaskPausedSignal(ctl)
            try:
                reply = self._call_model(messages)
            except (WaitingRouteError, WaitingNetworkError):
                state.update(total_chars=total_chars, reframed=reframed,
                             nudged=nudged)
                self._checkpoint(state)
                raise
            except (PrivacyBlocked, AllProvidersFailed) as e:
                record("stop", result_summary=f"model unavailable: {e}")
                result = TaskResult("error", f"Model unavailable: {e}",
                                    task_dir, task_id, steps)
                break
            state["iterations_done"] = step_no
            state["provider"] = reply.get("provider")
            total_chars += len(reply.get("content") or "")
            content = reply.get("content")
            total_chars += len(reply.get("content") or "")
            content = reply.get("content")
            calls = reply.get("tool_calls") or []

            # Text-fallback path when no native calls arrived.
            malformed_err = None
            if not calls:
                call, malformed_err = parse_text_tool_call(content)
                if call:
                    calls = [{"id": "", "name": call["name"],
                              "args": call["args"], "text_mode": True}]

            if malformed_err:
                # (v1.0.33, fix 6) Preserve any answer the
                # malformed reply already carried, outside
                # the compacting history.
                prefix = _answer_prefix(content)
                if prefix and not state.get("preserved_reply"):
                    state["preserved_reply"] = prefix
                # MALFORMED-CALL RECOVERY (v1.0.16, class 2):
                # the first malformation of a call shape earns
                # a repair re-ask showing the specific format
                # error — it does NOT count toward the stop.
                # Only a malformed call after its shape's
                # repair re-ask counts as a strike; two
                # strikes stop the run honestly, with the
                # repairs attempted on the record. A repair
                # reply that malforms in a DIFFERENT shape is
                # a different failure: the inner loop gives
                # that shape its own repair re-ask (bounded
                # re-asks per step) rather than spending the
                # first shape's strike on it.
                outcome = None  # calls | fallthrough | next | stop
                for _attempt in range(3):
                    shape = _malformed_shape(content, malformed_err)
                    repairs = state.setdefault(
                        "malformed_repairs", [])
                    if shape in repairs:
                        state["malformed_strikes"] = \
                            state.get("malformed_strikes", 0) + 1
                        record("malformed", result_summary=
                               f"{malformed_err} (shape {shape} "
                               f"already repair-asked; strike "
                               f"{state['malformed_strikes']})")
                        if state["malformed_strikes"] >= \
                                TaskLoop.MAX_MALFORMED_STRIKES:
                            record("stop", result_summary=
                                   "malformed calls stayed "
                                   "malformed after their "
                                   "repair re-asks; stopping "
                                   "honestly")
                            result = TaskResult(
                                "error",
                                "The model produced malformed "
                                "tool calls that stayed "
                                "malformed after repair "
                                "re-asks showing the format "
                                "error; stopping honestly "
                                "instead of guessing.",
                                task_dir, task_id, steps)
                            outcome = "stop"
                        else:
                            messages.append(
                                {"role": "assistant",
                                 "content": content or ""})
                            messages.append(
                                {"role": "user", "content":
                                 f"That call was malformed "
                                 f"again: {malformed_err}. "
                                 "This call shape already had "
                                 "its repair re-ask; one more "
                                 "malformed call stops the "
                                 "run. Emit ONE valid native "
                                 "tool call, or one fenced "
                                 "JSON block "
                                 '{"tool": "<name>", "args": '
                                 '{...}} with valid JSON — or '
                                 "take a different, simpler "
                                 "step."})
                            outcome = "next"
                        break
                    repairs.append(shape)
                    record("malformed", result_summary=
                           f"{malformed_err} (repair re-ask "
                           f"for shape {shape})")
                    messages.append({"role": "assistant",
                                     "content": content or ""})
                    messages.append({"role": "user", "content":
                        f"Your tool call was malformed: "
                        f"{malformed_err}. What was malformed "
                        "is the call's FORMAT, above — not "
                        "the task. The expected shape is ONE "
                        "valid native tool call, or one "
                        "fenced JSON block "
                        '{"tool": "<name>", "args": {...}} '
                        "whose args are valid JSON (double "
                        "quotes, no trailing commas, strings "
                        "escaped). Keep each argument short. "
                        "Re-emit the call in that shape now."})
                    try:
                        reply = self._call_model(messages)
                    except (PrivacyBlocked,
                            AllProvidersFailed) as e:
                        result = TaskResult(
                            "error", f"Model unavailable: {e}",
                            task_dir, task_id, steps)
                        outcome = "stop"
                        break
                    content = reply.get("content")
                    calls = reply.get("tool_calls") or []
                    malformed_err = None
                    if calls:
                        record("repair", result_summary=
                               f"repaired tool call accepted "
                               f"(shape {shape})")
                        outcome = "calls"
                        break
                    call, malformed_err = parse_text_tool_call(
                        content)
                    if call:
                        calls = [{"id": "", "name": call["name"],
                                  "args": call["args"],
                                  "text_mode": True}]
                        record("repair", result_summary=
                               f"repaired tool call accepted "
                               f"(shape {shape})")
                        outcome = "calls"
                        break
                    if malformed_err:
                        # The repair reply malformed too: the
                        # inner loop judges it on its own
                        # shape — the same shape strikes,
                        # a new shape earns its own repair.
                        continue
                    # A plain-text repair reply falls through
                    # to the no-call handling below (pseudo /
                    # nudge), as a plain-text first reply does.
                    outcome = "fallthrough"
                    break
                if outcome is None:
                    # The step's repair re-asks are spent and
                    # the latest reply is still malformed:
                    # count the strike the ledger owes and
                    # move on (or stop, at the strike cap).
                    state["malformed_strikes"] = \
                        state.get("malformed_strikes", 0) + 1
                    record("malformed", result_summary=
                           f"repair re-asks exhausted this "
                           f"step; still malformed: "
                           f"{malformed_err} (strike "
                           f"{state['malformed_strikes']})")
                    if state["malformed_strikes"] >= \
                            TaskLoop.MAX_MALFORMED_STRIKES:
                        record("stop", result_summary=
                               "malformed calls stayed "
                               "malformed after their repair "
                               "re-asks; stopping honestly")
                        result = TaskResult(
                            "error",
                            "The model produced malformed "
                            "tool calls that stayed malformed "
                            "after repair re-asks showing the "
                            "format error; stopping honestly "
                            "instead of guessing.",
                            task_dir, task_id, steps)
                        outcome = "stop"
                    else:
                        outcome = "next"
                if outcome == "stop":
                    sync()
                    break
                if outcome == "next":
                    sync()
                    continue

            if not calls:
                # PSEUDO-TOOL-CALL TEXT (v1.0.15, class 3):
                # the reply WRITES a tool call instead of
                # making one. Nothing was executed, so there
                # is nothing to nudge toward a finish — steer
                # once with the exact real format; a second
                # pseudo reply stops the run honestly rather
                # than narrating a script of actions that
                # never happened (browser-b, round 2).
                # (v1.0.18, class 1) A pseudo-call IS a
                # no-call reply: it counts toward the
                # plain-text streak (the old code kept a
                # separate counter, so a run stuck on
                # written calls never earned the narration
                # repair — schedule-a stopped on its second
                # pseudo-call before any repair). When the
                # streak reaches three with no tool run and
                # the repair still unspent, the repair
                # re-ask fires instead of the stop.
                pseudo = detect_pseudo_tool_call(content) if content else None
                if pseudo:
                    pseudo_count = sum(
                        1 for s in steps if s.kind == "pseudo-call") + 1
                    record("pseudo-call", pseudo, "",
                           "tool call written as text; nothing executed")
                    messages.append({"role": "assistant",
                                     "content": content or ""})
                    nudged += 1
                    # (v1.0.18, class 2) REPAIR IGNORED, in
                    # pseudo form: after the repair re-ask,
                    # the identical written call coming back
                    # proves the re-ask was ignored — stop
                    # honestly instead of steering again.
                    norm = _norm_reply(content)
                    if narration_repairs >= 1 and norm \
                            and len(norm) >= 12 \
                            and norm in state.get(
                                "no_call_texts", []):
                        record("stop", result_summary=
                               "narration repair ignored: "
                               "identical pseudo-call text after "
                               "the repair re-ask; stopping "
                               "honestly")
                        result = TaskResult(
                            "stopped",
                            "Stopped: the repair re-ask "
                            "restating the tool format was "
                            "answered with the same written "
                            "tool call as before it, so no real "
                            "call is coming. Nothing was "
                            "executed and no result is claimed.",
                            task_dir, task_id, steps,
                            provider=reply.get("provider"))
                        sync()
                        break
                    state.setdefault("no_call_texts", []).append(norm)
                    # (v1.0.19, battery fix 1) Run-wide unit
                    # counts: a written call repeated across
                    # the run counts even with real tool
                    # calls between the repeats.
                    rep_hit = _count_no_call_units(state, content)
                    if not any(s.kind == "tool" for s in steps) \
                            and narration_repairs < \
                            TaskLoop.MAX_NARRATION_REPAIRS \
                            and nudged >= \
                            TaskLoop.MAX_PLAIN_TEXT_NUDGES:
                        narration_repairs += 1
                        nudged = 0
                        record("repair", result_summary=
                               "three no-call replies (written "
                               "tool calls among them) with no "
                               "tool call; repair re-ask "
                               "restating the tool format")
                        messages.append({"role": "user", "content":
                                        TaskLoop.NARRATION_REPAIR_TEXT})
                        sync()
                        continue
                    # (v1.0.19, battery fix 1) The same
                    # written line repeated across the run
                    # escalates on the narration ladder even
                    # when tool calls intersperse — the
                    # consecutive counter above never sees
                    # it.
                    esc = escalate_repetition(rep_hit, content)
                    if esc == "repair":
                        continue
                    if esc == "stop":
                        # (v1.0.20, battery fix 1) A stopped
                        # run with a verified pending finish
                        # lands it instead of parking finished
                        # work — the deterministic close judges
                        # it, so a degenerate or contradicted
                        # pending finish still does not land.
                        done = self._try_deterministic_finish(state)
                        if done is not None:
                            result = done
                        break
                    if pseudo_count >= TaskLoop.MAX_PSEUDO_CALLS:
                        record("stop", result_summary=
                               "repeated pseudo-tool-call text; "
                               "stopping honestly")
                        result = TaskResult(
                            "stopped",
                            "Stopped: I kept writing actions as "
                            "text instead of calling tools, so "
                            "nothing was executed and no result "
                            "is claimed.",
                            task_dir, task_id, steps,
                            provider=reply.get("provider"))
                        sync()
                        break
                    messages.append({"role": "user", "content":
                        f"You wrote {pseudo}(...) as TEXT. Text "
                        "that looks like a tool call does "
                        "nothing — nothing was executed, no "
                        "page was opened, nothing was read. "
                        "Emit the call for real: one native "
                        "tool call, or exactly one fenced JSON "
                        "block {\"tool\": \"" + pseudo + "\", "
                        "\"args\": {...}}. Do not narrate "
                        "actions; execute them."})
                    # (v1.0.19, fix 2) The mid-run verify
                    # steer is evaluated here too: a
                    # no-call iteration never reaches the
                    # call-loop call site below, and a
                    # zero-fetch stall is exactly a run of
                    # no-call replies.
                    self._maybe_verify_steer(state, messages)
                    self._maybe_search_open_steer(state, messages)
                    self._maybe_open_ended_steer(state, messages)
                    self._maybe_evidence_steer(state, messages)
                    self._maybe_verified_code_steer(state, messages)
                    self._maybe_heading_steer(state, messages)
                    self._maybe_wall_steer(state, messages)
                    self._maybe_canonical_recovery_steer(
                        state, messages)
                    self._maybe_notfound_steer(state, messages)
                    self._maybe_compute_first_steer(state, messages)
                    sync()
                    continue
                # No tool call at all: refusal? plain-text ending?
                if content and recovery.is_refusal(content) and not reframed \
                        and not recovery.is_harmful_request(task_text):
                    reframed = True
                    new_task = recovery.reframe_request(task_text)
                    messages[1] = {"role": "user", "content": new_task}
                    record("refusal-reframe",
                           result_summary="task rephrased once after a phrasing refusal")
                    sync()
                    continue
                # (v1.0.18, class 2) REPAIR IGNORED: after
                # the narration repair re-ask, an identical
                # plain-text reply (the same words,
                # normalised) proves the re-ask was ignored —
                # escalate to an honest stop instead of
                # burning more nudges toward a finish that
                # would land on no work (format-a repeated
                # its line three more times after the repair,
                # then closed on a false finish). Short
                # acknowledgements never escalate.
                norm = _norm_reply(content)
                if narration_repairs >= 1 and norm \
                        and len(norm) >= 12 \
                        and norm in state.get("no_call_texts", []) \
                        and _bare_json_reply(state, content) is None:
                    # (v1.0.24, battery fix 5) A stopped run
                    # with a verified pending finish lands it
                    # instead of parking finished work — the
                    # same deterministic close the other stop
                    # paths already take.
                    done = self._try_deterministic_finish(state)
                    if done is not None:
                        result = done
                        break
                    record("stop", result_summary=
                           "narration repair ignored: identical "
                           "plain-text reply after the repair "
                           "re-ask; stopping honestly")
                    result = TaskResult(
                        "stopped",
                        "Stopped: the repair re-ask restating "
                        "the tool format was answered with the "
                        "same plain-text reply as before it, so "
                        "no tool call is coming. Nothing was "
                        "executed and no result is claimed.",
                        task_dir, task_id, steps,
                        provider=reply.get("provider"))
                    sync()
                    break
                if norm:
                    state.setdefault("no_call_texts", []).append(norm)
                # (v1.0.19, battery fix 1) Run-wide unit
                # counts: the same line repeated across the
                # run counts even with real tool calls
                # between the repeats.
                rep_hit = _count_no_call_units(state, content)
                # PENDING FINISH (v1.0.14, fix 1): a plain-text
                # reply AFTER real tool work is her completion
                # statement in words. Record it — summary in
                # her own words, outputs the verified work
                # products — so the finish can land as a state
                # write if the route drops, the nudges run out,
                # or the process dies before a finish call.
                if content and any(s.kind == "tool" for s in steps):
                    self._refresh_produced(state, step_no)
                    if state.get("produced") or any(
                            s.tool in EXECUTION_TOOLS
                            for s in steps
                            if s.kind == "tool") or (
                            state.get("generic_steered")
                            and len(_deliverable_units(
                                content)) >= 2):
                        pending = content
                        # (v1.0.20, battery fix 1) A pending
                        # finish that is mostly repetition must
                        # be cleaned, not carried: dedupe the
                        # repeated units so the deterministic
                        # close judges the answer once, not
                        # twenty times — and only when the
                        # cleaned text states a value (a date
                        # or a number). A cleaned narration
                        # line that names a file but states
                        # nothing is not a completion statement
                        # and is not stored at all.
                        if _repeated_unit(content) is not None:
                            cleaned = _dedupe_repeated_units(content)
                            if _asserted_numbers(cleaned) \
                                    or extract_dates(cleaned):
                                pending = cleaned
                            else:
                                pending = None
                        # (v1.0.20, battery fix 4) A narration
                        # draft inventing numbers about a file
                        # this run has not read yet is not a
                        # completion statement either — it is
                        # never carried as the pending finish.
                        if pending is not None and \
                                _narration_draft_ungrounded(
                                    state, pending) is not None:
                            pending = None
                        if pending is not None:
                            state["pending_finish"] = {
                                "summary": pending,
                                "outputs": list(
                                    state.get("produced", [])),
                            }
                # (v1.0.24, battery fix 2) FORMAT-JSON
                # REPLY: for a task whose deliverable IS the
                # JSON object, a plain-text reply that IS
                # that JSON is the completion statement — the
                # JSON itself counts as the summary. Record
                # it as the pending finish even with zero
                # tool steps: no tool work is needed to
                # produce it, and the deterministic close
                # can land it when the nudges run out.
                json_text = _bare_json_reply(state, content)
                if json_text is not None:
                    state["pending_finish"] = {
                        "summary": json_text, "outputs": []}
                if nudged < TaskLoop.MAX_PLAIN_TEXT_NUDGES:
                    nudged += 1
                    messages.append({"role": "assistant", "content": content or ""})
                    # (v1.0.20, battery fix 4) A narration
                    # draft asserting numbers about a file
                    # this run has not read yet earns the
                    # read-first steer, not the generic nudge:
                    # values must come from the file, not be
                    # composed before it is read.
                    draft = _narration_draft_ungrounded(state, content)
                    unseen = _names_unseen_tool(
                        content, self.tool_names)
                    if draft is not None:
                        unread, bad = draft
                        nudge_text = (
                            "Your reply states value(s) "
                            f"{', '.join(bad)} about "
                            f"{', '.join(unread)}, but no step "
                            "of this run has read those files "
                            "yet — a number about a file's "
                            "contents must come from reading "
                            "it. Read them with a tool first, "
                            "then answer from what they "
                            "actually show.")
                    elif json_text is not None:
                        # (v1.0.24, battery fix 2) The JSON
                        # is the answer — the finish must
                        # carry it as the summary, not a
                        # description of it.
                        nudge_text = (
                            "That JSON object is the answer — "
                            "call the finish tool now with that "
                            "JSON object as the summary, nothing "
                            "else in the summary.")
                    elif _format_reply_defect(
                            state, content) is not None:
                        # (v1.0.28, round-13 fix 3) The
                        # reply IS the JSON object but the
                        # validator rejects a value in it:
                        # name that defect, so the repair
                        # changes the value (amount as a
                        # number) instead of repeating the
                        # identical reply.
                        nudge_text = (
                            "That JSON object is not yet "
                            "right: "
                            + _format_reply_defect(state, content)
                            + ". Reply with the corrected JSON "
                            "object alone, or call the finish "
                            "tool with the corrected JSON "
                            "object as the summary — do not "
                            "repeat the same object unchanged.")
                    elif unseen is not None:
                        # (v1.0.25, battery fix 3) The reply
                        # denies a tool the sent subset hid:
                        # show the tool list and widen the
                        # schemas, the way the unknown-tool
                        # denial already does — a model that
                        # denies an existing tool must be
                        # shown it, not argued with.
                        escalate_schemas()
                        allowed_tools = ", ".join(
                            sorted(tasktools.ALLOWLIST))
                        nudge_text = (
                            f"{unseen} is a tool you can call "
                            "in this task — the tools you can "
                            f"call are: {allowed_tools}. Call "
                            f"{unseen} with arguments as valid "
                            "JSON matching its schema, or call "
                            "another tool from that list.")
                    elif narration_repairs >= \
                            TaskLoop.MAX_NARRATION_REPAIRS \
                            and not any(s.kind == "tool"
                                        for s in steps):
                        # (v1.0.20, battery fix 6) ZERO-TOOL
                        # STEER: the repair re-ask is spent
                        # and still nothing has executed — a
                        # generic nudge just buys more
                        # narration. Steer back to the task's
                        # own first tool instead.
                        nudge_text = self._return_to_work_note(
                            state,
                            "You have replied in plain text "
                            "without calling any tool — nothing "
                            "has been executed, and there is "
                            "nothing to finish.")
                    else:
                        nudge_text = (
                            "You replied with plain text. If the task is done, call the "
                            "finish tool; otherwise call a tool to continue. Giving up "
                            "in words is not a result — the task is graded from tool "
                            "evidence, and routes in the task that you have not tried "
                            "yet are still open to you.")
                    messages.append({"role": "user", "content": nudge_text})
                    record("text", result_summary="plain-text reply; nudged to use tools/finish")
                    # (v1.0.19, fix 2) The mid-run verify
                    # steer is evaluated here too: a
                    # no-call iteration never reaches the
                    # call-loop call site below, and a
                    # zero-fetch stall is exactly a run of
                    # no-call replies.
                    self._maybe_verify_steer(state, messages)
                    self._maybe_search_open_steer(state, messages)
                    self._maybe_open_ended_steer(state, messages)
                    self._maybe_evidence_steer(state, messages)
                    self._maybe_verified_code_steer(state, messages)
                    self._maybe_heading_steer(state, messages)
                    self._maybe_wall_steer(state, messages)
                    self._maybe_canonical_recovery_steer(
                        state, messages)
                    self._maybe_notfound_steer(state, messages)
                    self._maybe_compute_first_steer(state, messages)
                    sync()
                    continue
                # NARRATION REPAIR (v1.0.17, battery fix 2):
                # three plain-text replies with ZERO tool calls
                # earn one repair re-ask restating the tool
                # format, instead of a pause. The nudges run
                # again from zero after it; a second run of
                # three still stops honestly below.
                if not any(s.kind == "tool" for s in steps) \
                        and narration_repairs < \
                        TaskLoop.MAX_NARRATION_REPAIRS:
                    narration_repairs += 1
                    nudged = 0
                    record("repair", result_summary=
                           "three plain-text replies with no tool "
                           "call; repair re-ask restating the tool "
                           "format")
                    messages.append({"role": "assistant",
                                     "content": content or ""})
                    messages.append({"role": "user", "content":
                                    TaskLoop.NARRATION_REPAIR_TEXT})
                    sync()
                    continue
                # (v1.0.19, battery fix 1) CROSS-STEP
                # DEGENERATE REPETITION: the same line
                # repeated across the run escalates on the
                # narration ladder even when tool calls
                # intersperse — the consecutive counter
                # above never sees it (files-b looped "i
                # can't get the files" between reads).
                esc = escalate_repetition(rep_hit, content)
                if esc == "repair":
                    continue
                if esc == "stop":
                    # (v1.0.20, battery fix 1) As above: a
                    # stopped run with a verified pending
                    # finish lands it instead of parking.
                    done = self._try_deterministic_finish(state)
                    if done is not None:
                        result = done
                    break
                done = self._try_deterministic_finish(state)
                if done is not None:
                    result = done
                    break
                record("stop", result_summary="model ended with plain text, no finish call")
                stopped_summary = content or "Model stopped without a summary."
                # (fix 6) Even a stopped report uses the
                # tool-verified value over her narration.
                contra = date_contradiction(stopped_summary, messages)
                if contra:
                    corrected = correct_dates(stopped_summary,
                                              contra[1])
                    if corrected is not None:
                        stopped_summary = corrected
                        record("grounding-correction",
                               result_summary="report date corrected "
                                              "to the tool-verified value")
                result = TaskResult("stopped",
                                    stopped_summary,
                                    task_dir, task_id, steps,
                                    provider=reply.get("provider"))
                break

            # Append the assistant turn, then execute each call.
            assistant_msg = {"role": "assistant", "content": content or ""}
            native = [c for c in calls if not c.get("text_mode")]
            if native:
                assistant_msg["tool_calls"] = [
                    {"id": c.get("id") or f"call_{step_no}_{i}", "type": "function",
                     "function": {"name": c["name"],
                                  "arguments": json.dumps(c.get("args") or {})}}
                    for i, c in enumerate(calls)]
            messages.append(assistant_msg)

            finished = None
            for c in calls:
                name = c["name"]
                # Deterministic repair of a known GPT-OSS emission
                # quirk: the channel marker leaks into native tool
                # names ("browser_click<|channel|>commentary").
                # Truncate at the first character outside
                # [a-z0-9_]; accept the repair only when the result
                # is a real tool — anything else still meets the
                # Sentinel under its true (denied) name. (v0.8 X
                # attempt 9 burned six steps on corrupted names
                # one form-submit short of the verification email.)
                if name not in tasktools.HANDLERS and name != "finish":
                    cleaned = re.split(r"[^a-z0-9_]", name or "")[0]
                    if cleaned in tasktools.HANDLERS or cleaned == "finish":
                        name = cleaned
                        c = dict(c, name=cleaned)
                # (v1.0.22) SCHEMA ESCALATION: a call naming a
                # REAL tool outside the sent subset widens the
                # wire set to the full schemas from the next
                # call on — the subset is a token diet, never a
                # capability cut (the Sentinel's allowlist never
                # narrowed). This call executes now, as called.
                if (name in tasktools.HANDLERS
                        or name == tasktools.FINISH) \
                        and self.tool_names is not None \
                        and name not in self.tool_names:
                    escalate_schemas()
                args = c.get("args") or {}
                if c.get("malformed"):
                    # MALFORMED-CALL RECOVERY (v1.0.16,
                    # class 2): a native call whose arguments
                    # did not parse earns the same ledger as
                    # the text path — the shape's first
                    # malformation is answered with a repair
                    # re-ask naming the format error (the
                    # observation IS the re-ask: the model
                    # reads it and re-emits); only a
                    # malformation after that re-ask counts
                    # as a strike toward the honest stop.
                    shape = f"native|{name}"
                    repairs = state.setdefault(
                        "malformed_repairs", [])
                    if shape not in repairs:
                        repairs.append(shape)
                        obs = (f"error: {c['malformed']} — "
                               "REPAIR: this call's arguments "
                               "were malformed. Re-emit ONE "
                               f"call to {name} with arguments "
                               "as valid JSON matching the "
                               "tool's schema; keep them short. "
                               "This repair does not count "
                               "against the run.")
                        record("malformed", name,
                               tasktools.args_summary(name, args),
                               f"{c['malformed']} (repair re-ask "
                               f"for shape {shape})")
                    else:
                        state["malformed_strikes"] = \
                            state.get("malformed_strikes", 0) + 1
                        obs = f"error: {c['malformed']}"
                        record("malformed", name,
                               tasktools.args_summary(name, args),
                               f"{c['malformed']} (after its "
                               f"repair re-ask; strike "
                               f"{state['malformed_strikes']})")
                        if state["malformed_strikes"] >= \
                                TaskLoop.MAX_MALFORMED_STRIKES \
                                and finished is None:
                            record("stop", result_summary=
                                   "malformed calls stayed "
                                   "malformed after their "
                                   "repair re-asks; stopping "
                                   "honestly")
                            finished = TaskResult(
                                "error",
                                "The model produced malformed "
                                "tool calls that stayed "
                                "malformed after repair "
                                "re-asks showing the format "
                                "error; stopping honestly "
                                "instead of guessing.",
                                task_dir, task_id, steps,
                                provider=reply.get("provider"))
                    self._observe(messages, c, obs)
                    if finished is not None:
                        break
                    continue
                allowed, reason = self.sentinel.check(name, args, task_dir)
                if not allowed:
                    obs = f"SENTINEL DENIED: {reason}"
                    # (v1.0.19, battery fix 5) UNKNOWN-TOOL
                    # HALLUCINATION: a call to a tool that
                    # does not exist (round 6 verify-a's
                    # `LFM`) must not end the run on the
                    # bare denial — the denial re-asserts
                    # the allowed tool list and invites a
                    # repair into a real tool. A real tool
                    # denied on its arguments (a domain
                    # outside the allowlist) keeps its own
                    # reason — the list would not repair it.
                    if name not in tasktools.HANDLERS \
                            and name != tasktools.FINISH:
                        # (v1.0.22) The unknown-tool repair
                        # re-asserts the allowed list — with
                        # schema subsets on the wire, the
                        # repair also ESCALATES: the next call
                        # carries the full set, so the list
                        # below is the set she will actually
                        # see, not just the set that exists.
                        escalate_schemas()
                        allowed_tools = ", ".join(
                            sorted(tasktools.ALLOWLIST))
                        recovery_text = \
                            _malformed_invented_recovery(state, name)
                        obs += (f". No such tool exists — the "
                                "tools you can call in this task "
                                f"are: {allowed_tools}. Re-emit "
                                "this step as a call to one of "
                                "those tools, with arguments as "
                                "valid JSON matching that tool's "
                                "schema, or call finish with "
                                "your answer.")
                        if recovery_text:
                            obs += recovery_text
                    record("sentinel-denied", name,
                           tasktools.args_summary(name, args), obs)
                    self._observe(messages, c, obs)
                    continue
                if name == tasktools.FINISH:
                    if self.finish_guard is not None:
                        rejection = self.finish_guard(steps, args)
                        if rejection:
                            obs = f"finish REJECTED: {rejection}"
                            record("finish-rejected", name,
                                   tasktools.args_summary(name, args), obs)
                            self._observe(messages, c, obs)
                            continue
                    outputs = args.get("outputs", []) or []
                    missing = [rel for rel in outputs
                               if not os.path.isfile(
                                   sandbox.resolve_inside(task_dir, rel))]
                    if missing:
                        # (v1.0.20, battery fix 5) DETERMINISTIC
                        # REPAIR: a finish whose only defect is
                        # a claimed output that does not exist —
                        # and that the task itself never demanded
                        # — lands with the claim dropped instead
                        # of being re-claimed identically until
                        # the run dies (round 7 schedule-a:
                        # workshop_time_conversion_2026-11-28.md
                        # claimed 3x, never created, while the
                        # summary already carried the correct
                        # conversions). The summary is judged by
                        # the full finish gates with the dropped
                        # outputs; anything else wrong still
                        # rejects the old way. A task-demanded
                        # output is never dropped — the file IS
                        # the deliverable there.
                        kept = [rel for rel in outputs
                                if rel not in missing]
                        repaired = None
                        # The repair only applies to a finish
                        # that CARRIES its answer in the summary
                        # — a value its steps produced, or words
                        # about the task itself. A content-free
                        # summary ("trust me") over a missing
                        # file is not an answer with an incidental
                        # claim; it is no answer at all, and still
                        # rejects the old way.
                        summary = args.get("summary", "")
                        # (v1.0.35, round-20 fix 1) DRAFT IN
                        # THE OUTPUTS CLAIM: a missing entry
                        # that is deliverable TEXT, not a
                        # filename, is carried into the
                        # summary — dropping it landed a
                        # described-only finish (writing-a).
                        # The augmented summary is judged by
                        # the full gates like any repair; a
                        # genuine filename claim still drops
                        # or rejects as before.
                        drafts = [t for t in (
                            _output_claim_text(rel)
                            for rel in missing) if t]
                        file_missing = [
                            rel for rel in missing
                            if not _output_claim_text(rel)]
                        carried_summary = summary
                        for draft in drafts:
                            if draft not in carried_summary:
                                carried_summary = (
                                    carried_summary.rstrip()
                                    + "\n\n" + draft).strip()
                        carries = _reply_carries_result(
                                state, carried_summary) \
                            or bool(_content_words(carried_summary)
                                    & _content_words(task_text))
                        if carries and not any(_task_demands_output(
                                task_text, rel)
                                for rel in file_missing):
                            trial = {"summary": carried_summary,
                                     "outputs": kept}
                            rej, _corr, _park = self._check_finish(
                                state, trial, count_offence=False)
                            if rej is None and _park is None:
                                repaired = trial
                        if repaired is not None:
                            record("finish-repaired", name,
                                   tasktools.args_summary(name, args),
                                   ("carried deliverable text from "
                                    "the outputs claim into the "
                                    "summary; " if drafts else "")
                                   + "dropped uncreated output "
                                   f"claim(s) {missing}; summary "
                                   "verified with the deliverable "
                                   "carried")
                            args = repaired
                            outputs = kept
                        else:
                            obs = ("finish REJECTED: claimed output(s) do not exist "
                                   f"in the sandbox: {missing}. Create them first, "
                                   "then call finish again.")
                            record("finish-rejected", name,
                                   tasktools.args_summary(name, args), obs)
                            self._observe(messages, c, obs)
                            # A second identical missing-output
                            # claim earns the repair steer: create
                            # the file, or finish without claiming
                            # it — re-claiming it identically
                            # changes nothing.
                            last = state.get("finish_missing_last")
                            if last == list(missing):
                                messages.append({
                                    "role": "user", "content":
                                    "You have claimed "
                                    f"{', '.join(missing)} again "
                                    "without creating it. Either "
                                    "create it now with write_file "
                                    "— write the answer into it — "
                                    "or call finish again without "
                                    "claiming it, with the full "
                                    "answer in the summary. "
                                    "Re-claiming the same file "
                                    "without creating it will be "
                                    "rejected again."})
                            state["finish_missing_last"] = \
                                list(missing)
                            sync()
                            continue
                    # VERIFY-BY-STATE (v1.0.14): existence is
                    # not evidence of work — the claim is
                    # checked against the run's produced set,
                    # its verification evidence, and the
                    # trace's tool-verified values before the
                    # completed state may be written.
                    self._refresh_produced(state, len(steps))
                    rejection2, corrected2, park2 = \
                        self._check_finish(state, args)
                    if corrected2 is not None \
                            and rejection2 is None \
                            and park2 is None:
                        # Mechanical correction (duplicate-
                        # row flag): land the corrected
                        # summary, not the unflagged one.
                        args = dict(args)
                        args["summary"] = corrected2
                    if park2:
                        # (v1.0.24, battery fixes 1 + 5)
                        # CARRY REPAIR BEFORE PARKING: a
                        # finish refused for not carrying
                        # content the run's own record
                        # already holds is repaired from
                        # that record and landed — the loop
                        # closes, it does not park on an
                        # answer it already has. The repair
                        # is validated through the full
                        # finish gates before it lands; a
                        # repair that does not verify parks
                        # the old way, below.
                        if _is_carry_defect(park2):
                            repaired = None
                            for cand in \
                                    _carry_repair_candidates(
                                        state,
                                        args.get("summary", "")):
                                trial0 = {
                                    "summary": cand,
                                    "outputs": args.get(
                                        "outputs", []),
                                }
                                rej0, _c0, park0 = \
                                    self._check_finish(
                                        state, trial0,
                                        count_offence=False)
                                if rej0 is None \
                                        and park0 is None:
                                    repaired = cand
                                    break
                                # (v1.0.47) Table-heavy
                                # recovery: a candidate
                                # failing ONLY on ungrounded
                                # side-note values is retried
                                # with those sentences
                                # stripped (table rows never
                                # stripped), then judged by
                                # the full gates again.
                                if rej0 and park0 is None \
                                        and "states value(s)" \
                                        in rej0:
                                    bad = _ungrounded_numbers(
                                        cand, state,
                                        _file_demand(
                                            state["task_text"],
                                            state.get(
                                                "baseline")))
                                    clean = \
                                        _strip_ungrounded_sentences(
                                            cand, bad)
                                    if clean:
                                        rej1, _c1, park1 = \
                                            self._check_finish(
                                                state,
                                                {"summary": clean,
                                                 "outputs":
                                                 args.get(
                                                     "outputs",
                                                     [])},
                                                count_offence=False)
                                        if rej1 is None \
                                                and park1 is None:
                                            repaired = clean
                                            break
                            if repaired is not None:
                                trial = {
                                    "summary": repaired,
                                    "outputs": args.get("outputs", []),
                                }
                                rej3, _, park3 = self._check_finish(
                                    state, trial,
                                    count_offence=False)
                                if rej3 is None and park3 is None:
                                    record("finish-repaired", name,
                                           tasktools.args_summary(
                                               name, args),
                                           "repaired a bounced "
                                           "finish by carrying "
                                           "the answer the run's "
                                           "own reply already "
                                           "produced; landed "
                                           "deterministically")
                                    finished = TaskResult(
                                        "done", repaired,
                                        task_dir, task_id, steps,
                                        provider=reply.get("provider"))
                                    break
                        # (v1.0.25, battery fix 1) DETERMINISTIC
                        # CLOSE BEFORE PARKING: a refused finish
                        # is not the run's last word when the
                        # record already holds a finish that
                        # verifies — the pending finish or the
                        # run's own deliverable reply, judged by
                        # the full gates with no model call.
                        # The close tries the carry repair for
                        # its candidates too, so a bounced
                        # finish whose answer sits in the record
                        # lands instead of parking. A candidate
                        # that does not verify still parks, below.
                        done = self._try_deterministic_finish(state)
                        if done is not None:
                            finished = done
                            break
                        # (v1.0.16, class 1) A finish that
                        # STILL contradicts the run's own
                        # steps after its one bounce is
                        # refused and the task parks with
                        # the contradiction on the record —
                        # a self-contradicted answer never
                        # lands as a completion.
                        record("finish-refused", name,
                               tasktools.args_summary(name, args),
                               park2)
                        record("stop", result_summary=
                               "finish refused: self-contradicted "
                               "after its bounce; parking honestly")
                        finished = TaskResult(
                            "stopped",
                            "Stopped: my finish contradicted "
                            "my own steps and did not settle "
                            "after being sent back once — "
                            + park2 + ". The task is parked "
                            "with the contradiction on its "
                            "record rather than completed on a "
                            "contradicted answer.",
                            task_dir, task_id, steps,
                            provider=reply.get("provider"))
                        break
                    if rejection2:
                        obs = f"finish REJECTED: {rejection2}"
                        record("finish-rejected", name,
                               tasktools.args_summary(name, args), obs)
                        self._observe(messages, c, obs)
                        continue
                    record("finish", name, tasktools.args_summary(name, args),
                           args.get("summary", ""))
                    finished = TaskResult("done", args.get("summary", "Task done."),
                                          task_dir, task_id, steps,
                                          provider=reply.get("provider"))
                    break
                if name == "plan_note":
                    # (v1.0.43) The plan lands on the record
                    # itself, deduped, drops judged by the
                    # false-completion rules.
                    state["plan"], obs = \
                        planstate.apply_plan_note(
                            state.get("plan") or [], args,
                            evidence=self._plan_evidence(
                                state))
                else:
                    obs = tasktools.execute(name, args, task_dir)
                    if name == "write_file":
                        # A failed report/file write blocks
                        # completion until a write succeeds.
                        state["report_write_failed"] = \
                            obs.startswith("error:")
                if name == "browser_open":
                    state["browser_open_spent"] = float(
                        browsertools.context().get(
                            "browser_open_spent") or 0.0)
                total_chars += len(obs)
                # (v1.0.23, battery fix 6) The full result
                # rides the step record — the summary above
                # is 300 chars, the model's history compacts
                # it further, and neither can prove or clear
                # a wrong-figure finish afterwards.
                record("tool", name, tasktools.args_summary(name, args),
                       obs, result_full=obs)
                # len(steps) is the recorded step's own number
                # — the numbering changed_step is judged in.
                self._refresh_produced(state, len(steps))
                self._observe(messages, c, obs)
                # (v1.0.43) PLANNING INTERVAL, host mirror of
                # the device cadence: a long run records its
                # plan every 8 tool steps, so completion is
                # judged against recorded open work, never
                # declared over it. Short tasks never see it.
                tool_steps = sum(
                    1 for s in steps if s.kind == "tool")
                if name != "plan_note" and tool_steps > 0 \
                        and tool_steps % 8 == 0:
                    messages.append({"role": "user", "content":
                        "PLANNING CHECKPOINT: before your next "
                        "action, call plan_note with "
                        "{\"facts\": \"what is now known/done\", "
                        "\"subgoals\": [\"remaining sub-goal\", "
                        "...], \"done\": [\"sub-goal now "
                        "complete\", ...], \"dropped\": "
                        "[\"sub-goal — duplicate/destructive/"
                        "unsafe: reason\", ...]}. Record the "
                        "plan as it stands; do not re-plan "
                        "from scratch or duplicate sub-goals. "
                        "Then continue the next open item."})
                    sync()

            if finished is None:
                # (v1.0.26, fix 6) A verified artifact closes
                # the task now, without another model call.
                done = self._try_deterministic_finish(
                    state, artifact_only=True)
                if done is not None:
                    finished = done
                else:
                    self._maybe_verify_steer(state, messages)
                    self._maybe_search_open_steer(state, messages)
                    self._maybe_open_ended_steer(state, messages)
                    self._maybe_evidence_steer(state, messages)
                    self._maybe_verified_code_steer(state, messages)
                    self._maybe_heading_steer(state, messages)
                    self._maybe_wall_steer(state, messages)
                    self._maybe_canonical_recovery_steer(
                        state, messages)
                    self._maybe_notfound_steer(state, messages)
                    self._maybe_compute_first_steer(state, messages)
            sync()
            if finished is not None:
                result = finished
                break
            if total_chars > self.max_total_chars:
                record("stop", result_summary="per-task output budget exhausted")
                result = TaskResult("stopped",
                    "Stopped: the per-task output budget was exhausted.",
                    task_dir, task_id, steps)
                break
        self._persist_trace(result)
        return result

    # Keyless anonymous endpoints reject oversized requests
    # (HTTP 413, hit live in the v0.8 browser proof attempt 3
    # after a few full-page browser observations). No single
    # observation may bloat the context past this cap.
    MAX_OBSERVATION_CHARS = 6000

    @staticmethod
    def _observe(messages, call, observation):
        if observation and len(observation) > TaskLoop.MAX_OBSERVATION_CHARS:
            cap = TaskLoop.MAX_OBSERVATION_CHARS
            observation = (observation[:cap] +
                           f"\n[observation truncated at {cap} chars "
                           "to protect the model context]")
        if call.get("text_mode"):
            messages.append({"role": "user",
                             "content": f"Tool result ({call['name']}): {observation}"})
        else:
            messages.append({"role": "tool",
                             "tool_call_id": call.get("id") or "",
                             "content": observation})

    def _persist_trace(self, result):
        try:
            log_dir = os.path.join(self.workspace_root, "task_logs")
            os.makedirs(log_dir, exist_ok=True)
            data = {"task_id": result.task_id, "status": result.status,
                    "summary": result.summary, "task_dir": result.task_dir,
                    "provider": result.provider,
                    "steps": [vars(s) for s in result.steps],
                    "ts": self.clock()}
            with open(os.path.join(log_dir, result.task_id + ".json"), "w") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass  # the trace lives in the result even if the log write fails
