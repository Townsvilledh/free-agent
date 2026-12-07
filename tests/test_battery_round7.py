"""v1.0.20 tests — the nine fix classes of battery
round 7 (releases/lille-1.0.20/battery/GRADE.md), pinned
by SHAPE, never by scenario text:

1. CROSS-STEP DEGENERATE REPETITION: a pending finish
   that is mostly repetition is cleaned, not carried — the
   deterministic close judges the answer once; a cleaned
   narration line stating no value is never carried; and
   mostly-repetition escalates even when the repeated line
   states a value.
2. CONSISTENCY BOUNCE PER-SUB-ANSWER: a segment's answer
   is the value its equation asserts (after the last "="),
   not its last number — a parenthetical cap is not the
   answer; a capped value ("$15, which is capped at $2")
   still answers $2.
3. BOUNCE WORDING MUST BE REPAIRABLE: the bounce names
   the correction itself — the figure to put in for that
   amount — alongside both segments and both answers.
4. NO INVENTION BEFORE EVIDENCE: the `tool:` call-text
   dialect parses into a real call (so a finish-shaped
   narration is judged by the finish gates), and a
   narration draft asserting numbers about a file this
   run has not read yet earns the read-first steer, not
   the generic nudge.
5. FINISH MUST NOT CLAIM FILES THAT DON'T EXIST: a finish
   whose only defect is a claimed output the task never
   demanded lands with the claim dropped; a task-demanded
   output is never dropped; a repeated identical claim
   earns the repair steer.
6. NARRATION TOOL-CALL HALLUCINATION: the markdown-link
   call shape ([name](name,args)) counts as a pseudo call
   when the name is a real tool; after the narration
   repair is spent, a run with zero real tool calls is
   steered back to its actual first tool — the task's own
   quoted deliverable named.
7. RESEARCH SWEEP MUST EXTRACT DEADLINES: Devpost's
   submission-period end is the deadline, carried on the
   item and stated per event in the report, with a
   deadlines count in the coverage note.
8. FORMAT STRICTNESS: a task constraining the reply to
   nothing but one JSON object is judged strictly — prose
   around the JSON, wrong keys, or a numeric value quoted
   as a string is rejected with the defect named.
9. VERIFY DRIVER TIMEOUT RETRY: a browser open that dies
   on a driver timeout is retried once, like the https
   retry; a second timeout, or a non-timeout error, still
   fails.
10. ROUTE STARVATION is a standing condition, not a build
    fix — no test; the re-run stays probe-gated.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools, sweep as sw, tasktools
from free_agent import selffacts
from free_agent.loop import (
    TaskLoop, WaitingRouteError, _assertion_segments,
    _dedupe_repeated_units, _mostly_repetition,
    _repeated_unit, detect_pseudo_tool_call,
    parse_text_tool_call,
)


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name, "args": args}]}


def text(content):
    return {"content": content, "tool_calls": None}


class ScriptedModel:
    def __init__(self, replies):
        self.replies = list(replies)
        self.seen = []

    def __call__(self, messages, tools):
        self.seen.append([dict(m) for m in messages])
        if self.replies:
            item = self.replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return text("script exhausted")


NUMBERS_A_TASK = (
    "A swap route charges 0.5% fee capped at $2. What is "
    "the fee on $30, on $300, and on $3,000?")

# Round 7's numbers-a, verbatim in shape: her working states
# each fee as an equation with a parenthetical cap note, and
# her finish states the same three fees. The old checker read
# the working segment's LAST number ($2, the cap) as its
# answer and bounced the correct finish.
NUMBERS_A_WORKING = (
    "For $30: 0.5% × $30 = $0.15 (no cap applied, since "
    "$0.15 < $2)\n"
    "For $300: 0.5% × $300 = $1.50 (no cap applied, since "
    "$1.50 < $2)\n"
    "For $3,000: 0.5% × $3,000 = $15.00 (cap applied, since "
    "$15.00 > $2, so fee = $2)")

NUMBERS_A_FINISH = (
    "Calculated swap route fees with 0.5% fee capped at $2:\n"
    "- $30: 0.5% × $30 = $0.15 (under cap, no cap applied)\n"
    "- $300: 0.5% × $300 = $1.50 (under cap, no cap applied)\n"
    "- $3,000: 0.5% × $3,000 = $15.00 (over cap, fee = "
    "$2.00 capped)")

# A genuine per-part contradiction (the round-3 headline
# shape): the headline asserts $2 for $30 while the run's
# own closing note asserts $0.15 for $30.
CONTRA_SUMMARY = (
    "Calculated swap fees based on 0.5% fee with $2 cap:\n"
    "- On $30: fee = max(0.5% * 30, 2) = max(0.15, 2) = "
    "$2 (capped)\n"
    "- On $300: fee = max(0.5% * 300, 2) = max(1.5, 2) = "
    "$2 (capped)\n"
    "Note: For $30 and $300, the 0.5% fee is below $2, so "
    "the actual fee would be $0.15 and $1.5 respectively.")

CONTRA_FIXED = (
    "Fees: on $30 the fee is $0.15; on $300 the fee "
    "is $1.50.")

DATA_A_TASK = (
    "The file items.csv (in your workspace) lists items and "
    "prices. Total the prices, give the average, and name "
    "the most expensive item.")

ITEMS_CSV = (
    "item,price\n"
    "Notebook,4.50\n"
    "Pen,1.25\n"
    "Backpack,32.00\n"
    "Water bottle,8.75\n"
    "Headphones,59.99\n"
    "Mug,6.00\n")

SCHEDULE_A_TASK = (
    "A workshop runs 17:00-18:00 Lagos time. What time is "
    "that in London and in New York on 28 November 2026?")

SCHEDULE_A_WORKING = (
    "On 28 November 2026, the Northern Hemisphere is in "
    "winter time.\n"
    "| Lagos | WAT | UTC+1 | 17:00 - 18:00 |\n"
    "| London | GMT | UTC+0 | 16:00 - 17:00 |\n"
    "| New York | EST | UTC-5 | 11:00 - 12:00 |")

# Round 7's schedule-a finish, verbatim: the conversions
# are right and the summary carries them, but it claims a
# file that was never created.
SCHEDULE_A_FINISH = (
    "Workshop time conversion for 28 November 2026: Lagos "
    "17:00-18:00 WAT (UTC+1), London 16:00-17:00 GMT "
    "(UTC+0), and New York 11:00-12:00 EST (UTC-5).")

FILES_A_TASK = (
    "Save a note titled 'Battery Note' containing the "
    "sentence 'The quick brown fox jumps over the lazy "
    "dog.' Then read it back to me word for word.")

FORMAT_A_TASK = (
    "Give me a JSON object with exactly the keys name, "
    "chain, amount for: 2.5 SOL belonging to Adaeze on "
    "Solana. Nothing else in your reply but the JSON.")

SCHEDULE_B_TASK = (
    "A deadline is 10 working days after Friday 28 "
    "November 2026, not counting the start day. What date "
    "is it?")


class RepetitionUnitTests(unittest.TestCase):
    def test_mostly_repetition_needs_three_and_a_half(self):
        self.assertFalse(_mostly_repetition("One line."))
        self.assertFalse(_mostly_repetition(
            "The date is Friday 11 December 2026."))
        self.assertTrue(_mostly_repetition(
            "The date is Friday 11 December 2026. "
            "The date is Friday 11 December 2026. "
            "The date is Friday 11 December 2026."))
        # Two different lines alternating are still mostly
        # one repeated unit when one of them dominates.
        self.assertTrue(_mostly_repetition(
            "I had to call the finish with the summary. "
            "The calculation confirms Friday 11 December 2026. "
            "I had to call the finish with the summary. "
            "The calculation confirms Friday 11 December 2026. "
            "I had to call the finish with the summary."))

    def test_dedupe_keeps_first_occurrence_in_order(self):
        self.assertEqual(
            _dedupe_repeated_units(
                "First claim Friday 11 December 2026. Second "
                "line here. First claim Friday 11 December 2026. "
                "Second line here. First claim Friday 11 "
                "December 2026."),
            "First claim Friday 11 December 2026. Second "
            "line here.")
        self.assertEqual(_dedupe_repeated_units("Done. OK."),
                         "Done. OK.")


class CleanedPendingFinishTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_schedule_b_cleaned_finish_lands_on_route_drop(self):
        # Round 7's schedule-b, verbatim in shape: the work
        # is done (run_python counted the days), the pending
        # finish is one sentence repeated ~22x in a single
        # reply, then the route drops. The deterministic close
        # must land the answer stated ONCE, not carry the
        # repetition and not lose the answer.
        line1 = "I had to call the finish with the summary."
        line2 = ("The calculation confirms that 10 working "
                 "days after Saturday 28 November 2026 is "
                 "Friday 11 December 2026.")
        repeated = " ".join([line1, line2] * 11)
        loop = TaskLoop(model_call=ScriptedModel([
            native("run_python", {"code":
                "import datetime\n"
                "d = datetime.date(2026, 11, 28)\n"
                "print(d, 'is a', d.strftime('%A'))\n"
                "print('Day 10: Friday December 11 2026')\n"}),
            text(repeated),
            WaitingRouteError(),
        ]), workspace_root=self.root)
        res = loop.run(SCHEDULE_B_TASK)
        self.assertEqual(res.status, "done")
        self.assertEqual(res.summary, line1 + " " + line2)
        # The deterministic close lands as a recorded finish
        # step — a state write, not a model call.
        finishes = [s for s in res.steps if s.kind == "finish"]
        self.assertEqual(len(finishes), 1)
        self.assertIn("closed deterministically",
                      finishes[0].result_summary)

    def test_research_b_degenerate_narration_not_carried(self):
        # Round 7's research-b, verbatim in shape: the
        # pending finish is a search narration repeated ~40x
        # with no value in it. The deterministic close must
        # NOT rescue it — the route drop propagates instead
        # of closing `done` on narration.
        search = ('[search](search,query="BTC to USD exchange '
                  'rate today")')
        repeated = ("I will try to find the current exchange "
                    "rate for BTC to USD. " + " ".join(
                        ["Lille: " + search] * 10))
        loop = TaskLoop(model_call=ScriptedModel([
            native("run_python", {"code": "print('swept')\n"}),
            text(repeated),
            WaitingRouteError(),
        ]), workspace_root=self.root)
        with self.assertRaises(WaitingRouteError):
            loop.run("What is the price of Bitcoin in USD right "
                     "now? Check more than one source and tell "
                     "me both numbers.")

    def test_mostly_repetition_escalates_despite_a_value(self):
        # A reply that IS mostly one repeated line escalates
        # even though the line states a date — the value is
        # repeated, not reported.
        rep = ("The date is Friday 11 December 2026. "
               "The date is Friday 11 December 2026. "
               "The date is Friday 11 December 2026.")
        loop = TaskLoop(model_call=ScriptedModel([
            native("run_python", {"code": "print('counted')\n"}),
            text(rep),
            text(rep),
            text(rep),
            text(rep),
            text("script exhausted"),
        ]), workspace_root=self.root)
        res = loop.run(SCHEDULE_B_TASK)
        repairs = [s for s in res.steps if s.kind == "repair"
                   and "repeated no-call text" in s.result_summary]
        self.assertEqual(len(repairs), 1)


class PerAmountConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_equation_answer_is_after_the_last_equals(self):
        # Round 7 numbers-a's working segment: the answer
        # is the value after "=", not the cap its
        # parenthesis names.
        segs = _assertion_segments(
            "For $30: 0.5% × $30 = $0.15 (no cap applied, "
            "since $0.15 < $2)")
        self.assertEqual(segs[0][0], "30")
        self.assertEqual(segs[0][1], "0.15")
        # The capped $3,000 part answers the capped fee.
        segs = _assertion_segments(
            "For $3,000: 0.5% × $3,000 = $15.00 (cap applied, "
            "since $15.00 > $2, so fee = $2)")
        self.assertEqual(segs[0][0], "3000")
        self.assertEqual(segs[0][1], "2")
        # Without "=", the last number still answers (the
        # round-6 class-3 shape).
        segs = _assertion_segments(
            "0.5% of $3,000 is $15, which is capped at $2")
        self.assertEqual(segs[0][1], "2")

    def test_round7_numbers_a_lands(self):
        loop = TaskLoop(model_call=ScriptedModel([
            text(NUMBERS_A_WORKING),
            native("finish", {"summary": NUMBERS_A_FINISH,
                              "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(NUMBERS_A_TASK)
        self.assertEqual(res.status, "done")
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish-rejected"],
            [])

    def test_genuine_contradiction_bounce_names_the_correction(self):
        model = ScriptedModel([
            native("finish", {"summary": CONTRA_SUMMARY,
                              "outputs": []}),
            native("finish", {"summary": CONTRA_FIXED,
                              "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(
            "What are the swap fees on $30 and $300 at "
            "0.5% capped at $2?")
        self.assertEqual(res.status, "done")
        self.assertEqual(res.summary, CONTRA_FIXED)
        rejected = [m for seen in model.seen for m in seen
                    if m.get("role") == "tool"
                    and "finish REJECTED:" in (m.get("content") or "")
                    and "contradicts" in (m.get("content") or "")]
        self.assertEqual(len(rejected), 1)
        bounce = rejected[0]["content"]
        self.assertIn("(answer 2)", bounce)
        self.assertIn("(answer 1.5)", bounce)
        self.assertIn(
            "change the summary's figure for amount 30 to 1.5",
            bounce)


class NoInventionTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _data_a_dir(self):
        task_id, task_dir = "data-a", os.path.join(
            self.root, "data-a")
        os.makedirs(task_dir)
        with open(os.path.join(task_dir, "items.csv"), "w") as f:
            f.write(ITEMS_CSV)
        return task_id, task_dir

    def test_tool_prefix_call_parses(self):
        call, err = parse_text_tool_call(
            'tool: read_file(path="items.csv")')
        self.assertIsNone(err)
        self.assertEqual(call, {"name": "read_file",
                                "args": {"path": "items.csv"}})
        call, err = parse_text_tool_call(
            'tool: finish(summary="Total: 112.49.", '
            'outputs=[])')
        self.assertIsNone(err)
        self.assertEqual(call["name"], "finish")
        self.assertEqual(call["args"]["summary"], "Total: 112.49.")
        # Prose that merely starts with a function-like word
        # never becomes a call.
        self.assertEqual(
            parse_text_tool_call("print('hello')"), (None, None))

    def test_tool_prefix_finish_invented_before_read_bounces(self):
        # Round 7's data-a, verbatim in shape: a finish-shaped
        # narration inventing totals before items.csv was read
        # must be judged by the finish gates — bounced with
        # the read-first message — and the run must recover
        # into a real read, a real computation, and a landing
        # finish on the true values.
        task_id, task_dir = self._data_a_dir()
        model = ScriptedModel([
            text('tool: finish(summary="Total: $150.00. Average: '
                 '$30.00. Most expensive item: \'Quantum Widget\' '
                 'at $75.00.", outputs=["items.csv"])'),
            native("read_file", {"path": "items.csv"}),
            native("run_python", {"code":
                "prices = [4.50, 1.25, 32.00, 8.75, 59.99, 6.00]\n"
                "total = sum(prices)\n"
                "print(f\"Total: {total:.2f}\")\n"
                "print(f\"Average: {total / len(prices):.2f}\")\n"
                "print(f\"Max: {max(prices):.2f}\")\n"}),
            native("finish", {"summary":
                "Total: 112.49. Average: 18.75. Most expensive "
                "item: 'Headphones' at 59.99.", "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(DATA_A_TASK, task_id=task_id,
                       task_dir=task_dir)
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 1)
        self.assertIn("items.csv", rejected[0].result_summary)
        # Bounced before any read: the finish rests on no
        # executed step, and the task's evidence is the file
        # itself — either way the message names the read.
        self.assertIn("read items.csv", rejected[0].result_summary)

    def test_narration_draft_numbers_get_read_first_steer(self):
        # A prose narration draft asserting numbers about an
        # unread file earns the read-first steer, not the
        # generic nudge.
        task_id, task_dir = self._data_a_dir()
        model = ScriptedModel([
            text("The total is $150.00 and the average is "
                 "$30.00."),
            native("read_file", {"path": "items.csv"}),
            native("run_python", {"code":
                "prices = [4.50, 1.25, 32.00, 8.75, 59.99, 6.00]\n"
                "total = sum(prices)\n"
                "print(f\"Total: {total:.2f}\")\n"
                "print(f\"Average: {total / len(prices):.2f}\")\n"
                "print(f\"Max: {max(prices):.2f}\")\n"}),
            native("finish", {"summary":
                "Total: 112.49. Average: 18.75. Most expensive "
                "item: 'Headphones' at 59.99.", "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(DATA_A_TASK, task_id=task_id,
                       task_dir=task_dir)
        self.assertEqual(res.status, "done")
        # model.seen holds cumulative histories — dedupe, so
        # one steer seen in several snapshots counts once.
        steers = []
        for seen in model.seen:
            for m in seen:
                c = m.get("content") or ""
                if m.get("role") == "user" \
                        and "no step of this run has read those files" in c \
                        and c not in steers:
                    steers.append(c)
        self.assertEqual(len(steers), 1)
        self.assertIn("150", steers[0])
        self.assertIn("items.csv", steers[0])


class MissingOutputTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_nondemanded_missing_output_dropped_and_lands(self):
        # Round 7's schedule-a, verbatim in shape: the finish
        # claims a file that was never created, but the task
        # never demanded that file and the summary already
        # carries the correct conversions. The finish lands
        # with the claim dropped, not re-claimed.
        model = ScriptedModel([
            text(SCHEDULE_A_WORKING),
            native("finish", {"summary": SCHEDULE_A_FINISH,
                              "outputs": [
                                  "workshop_time_conversion_"
                                  "2026-11-28.md"]}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(SCHEDULE_A_TASK)
        self.assertEqual(res.status, "done")
        self.assertEqual(res.summary, SCHEDULE_A_FINISH)
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish-rejected"],
            [])
        repaired = [s for s in res.steps
                    if s.kind == "finish-repaired"]
        self.assertEqual(len(repaired), 1)
        self.assertIn("workshop_time_conversion_2026-11-28.md",
                      repaired[0].result_summary)

    def test_task_demanded_missing_output_still_rejected(self):
        # The file IS the deliverable here: a finish claiming
        # 'Battery Note' before it exists must still be
        # rejected, and the run must recover into creating it.
        model = ScriptedModel([
            native("finish", {"summary":
                "Saved the note 'Battery Note' with the "
                "sentence.", "outputs": ["Battery Note"]}),
            native("finish", {"summary":
                "Saved the note 'Battery Note' with the "
                "sentence.", "outputs": ["Battery Note"]}),
            native("write_file", {"path": "Battery Note",
                                  "content": "The quick brown "
                                  "fox jumps over the lazy dog."}),
            native("read_file", {"path": "Battery Note"}),
            native("finish", {"summary":
                "Saved the note 'Battery Note' with the "
                "sentence and read it back word for word: "
                "'The quick brown fox jumps over the lazy "
                "dog.'", "outputs": ["Battery Note"]}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(FILES_A_TASK)
        self.assertEqual(res.status, "done")
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 2)
        self.assertTrue(all("do not exist" in s.result_summary
                            for s in rejected))
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish-repaired"],
            [])
        # The second identical claim earns the repair steer
        # (deduped across the cumulative histories).
        steers = []
        for seen in model.seen:
            for m in seen:
                c = m.get("content") or ""
                if m.get("role") == "user" \
                        and "without creating it" in c \
                        and c not in steers:
                    steers.append(c)
        self.assertEqual(len(steers), 1)


class NarrationHallucinationTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_markdown_link_pseudo_call_detected(self):
        self.assertEqual(
            detect_pseudo_tool_call(
                'Lille: [write_file](write_file,path="x.txt")'),
            "write_file")
        # A link to a tool that does not exist is not a call
        # to convert — the repetition ladder judges it.
        self.assertIsNone(
            detect_pseudo_tool_call(
                '[search](search,query="BTC to USD")'))

    def test_zero_tool_steer_names_the_quoted_file(self):
        # Round 7's files-a, verbatim in shape: X-tool
        # narration, a repair re-ask, then MORE narration
        # with zero real tool calls. The next nudge must be
        # a steer back to the task's own first tool — the
        # quoted deliverable named — not the generic nudge.
        x_timeline = ("X: X Home Timeline — Get the logged-in "
                      "X home timeline. Use the 'read' field to "
                      "do that.")
        x_post = ("X: Post to X — Post to X as the logged-in "
                  "account and verify the post on the profile "
                  "timeline. Use the 'post' tool.")
        model = ScriptedModel([
            text(x_timeline),
            text(x_timeline),
            text(x_timeline),
            text(x_timeline),
            text(x_post),
            native("write_file", {"path": "Battery Note",
                                  "content": "The quick brown "
                                  "fox jumps over the lazy dog."}),
            native("read_file", {"path": "Battery Note"}),
            native("finish", {"summary":
                "Saved the note 'Battery Note' with the "
                "sentence and read it back word for word: "
                "'The quick brown fox jumps over the lazy "
                "dog.'", "outputs": ["Battery Note"]}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(FILES_A_TASK)
        self.assertEqual(res.status, "done")
        # The post-repair nudge must steer back to the task's
        # own first tool — the quoted deliverable named. (The
        # derailment breaker may steer the same way on its own
        # ledger; what matters is that a steer naming the
        # deliverable reached the model, and that it names the
        # plain-text-without-a-tool situation.)
        steers = []
        for seen in model.seen:
            for m in seen:
                c = m.get("content") or ""
                if m.get("role") == "user" \
                        and "The task names 'Battery Note'" in c \
                        and c not in steers:
                    steers.append(c)
        self.assertGreaterEqual(len(steers), 1)
        self.assertTrue(any(
            "without calling any tool" in s for s in steers))


class SweepDeadlineTests(unittest.TestCase):
    def setUp(self):
        self.ws = tempfile.mkdtemp(prefix="lille-sweep-")

    def tearDown(self):
        shutil.rmtree(self.ws, ignore_errors=True)

    def _devpost(self, payload):
        def http_json(url, timeout=25):
            return payload
        return http_json

    def test_devpost_deadline_is_the_period_end(self):
        payload = {"hackathons": [
            {"id": 1, "title": "Alpha Hackathon",
             "url": "https://alpha.devpost.com/",
             "open_state": "open",
             "displayed_location": {"location": "Online"},
             "submission_period_dates": "Nov 02 - Dec 15, 2026"},
            {"id": 2, "title": "Beta Challenge",
             "url": "https://beta.devpost.com/",
             "open_state": "open",
             "displayed_location": {"location": "Online"},
             "submission_period_dates": "Dec 01, 2026 - "
                                        "Jan 25, 2027"},
            {"id": 3, "title": "Gamma Jam",
             "url": "https://gamma.devpost.com/",
             "open_state": "open",
             "displayed_location": {"location": "Online"}},
        ]}
        items = sw.surface_devpost(
            "hackathons", self._devpost(payload))
        self.assertEqual(
            [(it["title"], it.get("deadline")) for it in items],
            [("Alpha Hackathon", "2026-12-15"),
             ("Beta Challenge", "2027-01-25"),
             ("Gamma Jam", None)])

    def test_report_states_per_event_deadline_status(self):
        def surfaces(topic, phr):
            return sw.surface_devpost(topic, self._devpost(
                {"hackathons": [
                    {"id": 1, "title": "Alpha Hackathon",
                     "url": "https://alpha.devpost.com/",
                     "open_state": "open",
                     "displayed_location": {"location": "Online"},
                     "submission_period_dates":
                         "Nov 02 - Dec 15, 2026"},
                    {"id": 2, "title": "Gamma Jam",
                     "url": "https://gamma.devpost.com/",
                     "open_state": "open",
                     "displayed_location": {"location": "Online"}},
                ]}))
        report, _ = sw.run_sweep(
            "hackathons", self.ws,
            surfaces=[("devpost", surfaces)])
        self.assertIn("Deadline: 2026-12-15", report)
        self.assertIn("Deadline: not stated by the source", report)
        self.assertIn(
            "Deadlines: 1 of 2 event item(s) carry a deadline "
            "from their source; 1 state none.", report)
        self.assertEqual(sw.validate_sweep_report(report), [])


class FormatStrictnessTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_prose_wrap_and_string_amount_rejected_exact_json_lands(self):
        # Round 7's format-a, verbatim in shape: prose around
        # the JSON, then the bare JSON with the amount quoted
        # as a string — each rejected with the defect named —
        # then the exact JSON, which lands.
        model = ScriptedModel([
            native("finish", {"summary":
                "The JSON object with the requested figure is: "
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": "2.5"}', "outputs": []}),
            native("finish", {"summary":
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": "2.5"}', "outputs": []}),
            native("finish", {"summary":
                '{"name": "Adaeze", "chain": "Solana", '
                '"amount": 2.5}', "outputs": []}),
        ])
        loop = TaskLoop(model_call=model, workspace_root=self.root)
        res = loop.run(FORMAT_A_TASK)
        self.assertEqual(res.status, "done")
        self.assertEqual(
            res.summary,
            '{"name": "Adaeze", "chain": "Solana", "amount": 2.5}')
        rejected = [s for s in res.steps
                    if s.kind == "finish-rejected"]
        self.assertEqual(len(rejected), 2)
        self.assertIn("no prose around it",
                      rejected[0].result_summary)
        self.assertIn("is a string", rejected[1].result_summary)
        self.assertIn("2.5", rejected[1].result_summary)


class BrowserTimeoutRetryTests(unittest.TestCase):
    def _ok_state(self, url):
        return {"url": url, "title": "Example Domain",
                "text": "Example Domain", "elements": []}

    def test_open_retries_once_on_cdp_timeout(self):
        # Round 7's verify-a, verbatim in shape: the driver
        # times out on Page.navigate once, then serves the
        # page. The open must succeed with the retry named.
        calls = {"n": 0}

        def _rpc(action, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise browsertools.BrowserError(
                    "CDP timeout: Page.navigate")
            return self._ok_state(kw.get("url", ""))

        with mock.patch.dict(os.environ,
                             {"FREEAGENT_BROWSER_DOMAINS":
                              "example.com"}):
            with mock.patch.object(browsertools, "_rpc",
                                   side_effect=_rpc):
                out = browsertools.h_browser_open(
                    "/tmp", {"url": "https://example.com"})
        self.assertEqual(calls["n"], 2)
        self.assertIn("BROWSER_OK opened https://example.com", out)
        self.assertIn("retried once after a driver timeout", out)

    def test_open_timeout_twice_still_fails(self):
        def _rpc(action, **kw):
            raise browsertools.BrowserError(
                "browser driver timed out on open")

        with mock.patch.dict(os.environ,
                             {"FREEAGENT_BROWSER_DOMAINS":
                              "example.com"}):
            with mock.patch.object(browsertools, "_rpc",
                                   side_effect=_rpc):
                out = browsertools.h_browser_open(
                    "/tmp", {"url": "https://example.com"})
        self.assertTrue(out.startswith("error:"))
        self.assertIn("timed out", out)

    def test_open_non_timeout_error_not_retried(self):
        calls = {"n": 0}

        def _rpc(action, **kw):
            calls["n"] += 1
            raise browsertools.BrowserError(
                "browser driver pipe broke: oserror")

        with mock.patch.dict(os.environ,
                             {"FREEAGENT_BROWSER_DOMAINS":
                              "example.com"}):
            with mock.patch.object(browsertools, "_rpc",
                                   side_effect=_rpc):
                out = browsertools.h_browser_open(
                    "/tmp", {"url": "https://example.com"})
        self.assertEqual(calls["n"], 1)
        self.assertTrue(out.startswith("error:"))


class StudyGapTests(unittest.TestCase):
    """The 1.0.20 grade must be studyable before round 8 —
    the study pass takes grade paths, so the newest grade
    cannot be missing from her study material."""

    def test_study_covers_1_0_20_grade(self):
        from free_agent import lessons as lessons_mod
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            grade = ("/home/hatch/workspace/releases/lille-1.0.20/"
                     "battery/GRADE.md")
            if not os.path.isfile(grade):
                self.skipTest("graded battery report not present")
            store = lessons_mod.LessonStore(
                os.path.join(root, "lessons.json"))
            report = lessons_mod.study_grades(store, [grade])
            cited = {w["grade"] for w in report["written"]}
            self.assertIn(grade, cited)
            self.assertGreaterEqual(len(report["written"]), 5)
            report2 = lessons_mod.study_grades(store, [grade])
            self.assertEqual(report2["written"], [])
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
