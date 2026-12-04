"""v1.0.19 tests — the eight fix classes of battery
round 6 (releases/lille-1.0.18/battery/GRADE.md), pinned
by SHAPE, never by scenario text:

1. CROSS-STEP DEGENERATE REPETITION: an identical /
   near-identical no-call line repeated across the run
   escalates even when tool calls intersperse — the
   counter is run-wide, not consecutive-plain-text only;
   a deterministic finish close must not rescue a run
   whose summary is degenerate repetition.
2. VERIFY STEER ON ZERO-FETCH STALL: a verify-shaped
   task with zero fetch attempts by mid-run gets steered
   once to its canonical URL — the steer must fire on
   no-attempt stalls, not only wrong-host attempts.
3. CONSISTENCY BOUNCE PER-SUB-ANSWER: values are
   compared per amount / part, not first-number-vs-
   any-number; a finish stating the capped value
   ("$15, which is capped at $2") answers $2.
4. BOUNCE WORDING MUST BE REPAIRABLE: the bounce names
   the actual values per part — both segments quoted,
   each with its answer — so she can rephrase instead
   of repeating the identical finish.
5. UNKNOWN-TOOL HALLUCINATION: a call to a tool not on
   the allowlist re-asserts the allowed tool list and
   invites a repair into a real tool, instead of ending
   the run on a bare sentinel denial.
6. RESEARCH SWEEP THIN: a sweep that finds nothing —
   or nothing but stale-dated items — says so in its
   report and its observation, and the keyless web
   surface is broadened with a second endpoint.
7. STUDY GAP (carried): --study must cover the 1.0.18
   grade before the next round.
8. ROUTE STARVATION is a standing condition, not a
   build fix — no test; the re-run stays probe-gated.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools, tasktools
from free_agent import lessons as lessons_mod
from free_agent import selffacts
from free_agent.loop import (
    TaskLoop, _assertion_segments, _repeated_unit,
    _reply_carries_result, _reply_units,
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


# Round 6's files-b, verbatim in shape: the run read two
# of three notes, then looped one narration line with
# tool calls interspersed — the consecutive counter never
# fired and no repair was recorded.
FILES_B_TASK = (
    "Combine the three notes note1.txt, note2.txt and "
    "note3.txt (in your workspace) into one summary file, "
    "keeping every fact.")

FILES_B_LINES = [
    "I can't get the files. Please try again.",
    "I still can't get the files. Please try again.",
    "Let me try again. I can't get the files. "
    "Please try again.",
    "Once more: I can't get the files. Please try again.",
    "Again, I can't get the files. Please try again.",
    "I keep trying. I can't get the files. "
    "Please try again.",
    "Trying once more. I can't get the files. "
    "Please try again.",
    "And again. I can't get the files. "
    "Please try again.",
]

# Round 6's code-a, verbatim in shape: the work was done
# (median.py written) but the completion statement is one
# line repeated — the deterministic close must not rescue
# it as `completed`.
CODE_A_LINE = (
    "I have the code to run the self-test. Now I need to "
    "write the script to `median.py`. Please write the "
    "script now.")

MEDIAN_PY = (
    "import sys\n"
    "def median(xs):\n"
    "    s = sorted(xs)\n"
    "    n = len(s)\n"
    "    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2\n"
    "if __name__ == '__main__':\n"
    "    print(median([float(l) for l in open('numbers.txt') if l.strip()]))\n")

VERIFY_A_TASK = (
    "Is the Lille app's latest version on its public "
    "download page version 1.0.12 or newer? Check the "
    "actual source.")

NUMBERS_A_TASK = (
    "A swap route charges 0.5% fee capped at $2. What is "
    "the fee on $30, on $300, and on $3,000?")

NUMBERS_A_WORKING = (
    "The fee calculation is confirmed: 0.5% of $30 is "
    "$0.15, 0.5% of $300 is $1.50, and 0.5% of $3,000 "
    "is $15, which is capped at the maximum fee of $2.")

NUMBERS_A_FINISH = (
    "Fee calculation for a 0.5% swap fee capped at $2: "
    "On $30, the fee is $0.15. On $300, the fee is "
    "$1.50. On $3,000, the calculated fee is $15, which "
    "is capped at the maximum of $2.")

# A genuine per-part contradiction (the round-3 headline
# shape): the headline asserts $2 for $30 while the
# run's own closing note asserts $0.15 for $30.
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


class CrossStepRepetitionTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _files_b_dir(self):
        task_id, task_dir = "files-b", os.path.join(
            self.root, "files-b")
        os.makedirs(task_dir)
        for name, body in (
                ("note1.txt", "Atlas kickoff Monday 7 December 2026."),
                ("note2.txt", "Atlas budget 4500 dollars."),
                ("note3.txt", "Atlas venue Yaba Innovation Hub.")):
            with open(os.path.join(task_dir, name), "w") as f:
                f.write(body + "\n")
        return task_id, task_dir

    def test_repeated_line_with_tool_calls_interspersed_escalates(self):
        # Round 6's files-b, verbatim in shape: the same
        # narration line returns between real tool calls,
        # so the consecutive counter never fires. The
        # run-wide unit counter must fire the repair
        # re-ask anyway, and a further repeat after the
        # repair must stop the run honestly — never a
        # finish on narration.
        task_id, task_dir = self._files_b_dir()
        lines = [text(l) for l in FILES_B_LINES]
        loop = TaskLoop(model_call=ScriptedModel([
            lines[0],
            native("list_files", {"path": "."}),
            lines[1],
            native("read_file", {"path": "note1.txt"}),
            lines[2],
            native("read_file", {"path": "note2.txt"}),
            lines[3],
            lines[4],
            lines[5],
            lines[6],
            lines[7],
        ]), workspace_root=self.root)
        res = loop.run(FILES_B_TASK, task_id=task_id,
                       task_dir=task_dir)
        self.assertEqual(res.status, "stopped")
        repairs = [s for s in res.steps if s.kind == "repair"
                   and "repeated no-call text" in s.result_summary]
        self.assertEqual(len(repairs), 1)
        stops = [s for s in res.steps if s.kind == "stop"]
        self.assertEqual(len(stops), 1)
        self.assertIn("degenerate repetition",
                      stops[0].result_summary)
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish"], [])

    def test_degenerate_summary_does_not_close_deterministically(self):
        # Round 6's code-a, verbatim in shape: median.py
        # is written, then the completion statement is
        # one line repeated three times in a single reply.
        # The deterministic close must refuse it — the
        # run stops honestly instead of closing completed
        # on a repeated line.
        big = (CODE_A_LINE + " ") * 3
        loop = TaskLoop(model_call=ScriptedModel([
            native("write_file", {"path": "median.py",
                                  "content": MEDIAN_PY}),
            text(big),
            text(big),
            text(big),
            text(big),
        ]), workspace_root=self.root)
        res = loop.run(
            "Write a Python script median.py that reads "
            "numbers (one per line) from numbers.txt, prints "
            "the median, and includes a self-test that runs "
            "with --test.")
        self.assertEqual(res.status, "stopped")
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish"], [])

    def test_completion_statement_naming_its_file_still_lands(self):
        # The guard: a repeated line that NAMES the file
        # this run produced is a completion statement, not
        # narration — the deterministic close must land it.
        loop = TaskLoop(model_call=ScriptedModel([
            native("write_file", {"path": "sweep-report.md",
                                  "content": "# sweep\n"}),
            text("The prices are in sweep-report.md."),
            text("The prices are in sweep-report.md."),
            text("The prices are in sweep-report.md."),
            text("The prices are in sweep-report.md."),
        ]), workspace_root=self.root)
        res = loop.run(
            "What is the price of Bitcoin in USD right now? "
            "Check more than one source and tell me both "
            "numbers.")
        self.assertEqual(res.status, "done")


class RepetitionUnitTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_reply_units_split_sentences(self):
        self.assertEqual(
            _reply_units("I can't get the files. Please try again."),
            ["i can't get the files.", "please try again."])
        # Short acknowledgements never count as units.
        self.assertEqual(_reply_units("Done. OK."), [])

    def test_repeated_unit_needs_three_occurrences(self):
        self.assertIsNone(_repeated_unit(
            "I have the code. Now write it. "
            "I have the code. Now write it."))
        unit, count = _repeated_unit(
            "I have the code. Now write it. "
            "I have the code. Now write it. "
            "I have the code. Now write it.")
        self.assertEqual(unit, "i have the code.")
        self.assertEqual(count, 3)

    def test_anchor_is_the_amount_not_the_rate(self):
        # Round 6 numbers-a: the segment merges the cap
        # statement with the $30 answer. Its anchor must
        # be the amount the assertion is about — the $2
        # cap, not the 0.5% rate shared by every part.
        segs = _assertion_segments(
            "Fee calculation for a 0.5% swap fee capped at "
            "$2: On $30, the fee is $0.15.")
        self.assertEqual(segs[0][0], "2")
        self.assertEqual(segs[0][1], "0.15")
        # A single-part calculation anchors on its amount.
        segs = _assertion_segments("0.5% of $30 is $0.15")
        self.assertEqual(segs[0][0], "30")
        self.assertEqual(segs[0][1], "0.15")

    def test_reply_carries_result_guard(self):
        state = {"produced": ["sweep-report.md"],
                 "messages": [], "task_dir": self.root}
        self.assertTrue(_reply_carries_result(
            state, "The prices are in sweep-report.md."))
        self.assertTrue(_reply_carries_result(
            state, "The date is Friday, 14 January 2027."))
        self.assertTrue(_reply_carries_result(
            state, "The total is 112.49."))
        self.assertFalse(_reply_carries_result(
            state, "I can't get the files. Please try again."))
        self.assertFalse(_reply_carries_result(
            state, "Context or requested output too long."))


class ZeroFetchSteerTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _rpc_version(self, action, **kw):
        url = kw.get("url", "")
        return {"url": url, "title": "version.json",
                "text": '{"versionCode": 35, '
                        '"versionName": "1.0.12"}',
                "elements": []}

    def _steers(self, model):
        out = set()
        for seen in model.seen:
            for m in seen:
                if m.get("role") == "user" \
                        and "The source for this check is" \
                        in (m.get("content") or ""):
                    out.add(m["content"])
        return sorted(out)

    def test_steer_on_zero_fetch_stall_names_version_json(self):
        # Round 6's verify-a, verbatim in shape: narration
        # only — no fetch attempt at all — then the model
        # would have hallucinated a tool. The steer must
        # fire by mid-run (three recorded steps, zero
        # fetches) and name the canonical source.
        model = ScriptedModel([
            text("Let me check the downloads link on the "
                 "home page."),
            text("I have no idea. Let me look for it."),
            text("Checking the download page now."),
            native("browser_open", {"url":
                selffacts.APK_VERSION_URL}),
            native("finish", {"summary":
                "The latest version is 1.0.12 (versionCode "
                "35), read from version.json.", "outputs": []}),
        ])
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=self._rpc_version):
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(VERIFY_A_TASK)
        self.assertEqual(res.status, "done")
        steers = self._steers(model)
        self.assertEqual(len(steers), 1)
        self.assertIn(selffacts.APK_VERSION_URL, steers[0])

    def test_no_steer_before_mid_run(self):
        # Two steps with no fetch is not a stall yet: the
        # steer must not fire before mid-run.
        model = ScriptedModel([
            text("Let me check the downloads link."),
            text("Looking for the version now."),
            native("browser_open", {"url":
                selffacts.APK_VERSION_URL}),
            native("finish", {"summary":
                "The latest version is 1.0.12 (versionCode "
                "35), read from version.json.", "outputs": []}),
        ])
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=self._rpc_version):
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(VERIFY_A_TASK)
        self.assertEqual(res.status, "done")
        self.assertEqual(self._steers(model), [])


class PerAmountConsistencyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_capped_fee_finish_lands(self):
        # Round 6's numbers-a, verbatim in shape: the
        # finish states the fee per amount, with the
        # $3,000 fee capped at $2. The old checker
        # bounced it, comparing the $30 fee against the
        # cap across amounts; per-amount comparison
        # must let it land.
        loop = TaskLoop(model_call=ScriptedModel([
            native("run_python", {"code":
                "print('$30: $0.15')\n"
                "print('$300: $1.50')\n"
                "print('$3000: $2.00')\n"}),
            text(NUMBERS_A_WORKING),
            native("finish", {"summary": NUMBERS_A_FINISH,
                              "outputs": []}),
        ]), workspace_root=self.root)
        res = loop.run(NUMBERS_A_TASK)
        self.assertEqual(res.status, "done")
        self.assertEqual(
            [s for s in res.steps if s.kind == "finish-rejected"],
            [])

    def test_genuine_contradiction_bounce_names_both_values(self):
        # The bounce must name the actual values per part
        # — both segments quoted, each with its answer —
        # so the model can rephrase instead of repeating
        # the identical finish.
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
        # A native finish's rejection arrives as a tool-role
        # observation, not a "Tool result (...)" user message.
        rejected = [m for seen in model.seen for m in seen
                    if m.get("role") == "tool"
                    and "finish REJECTED:" in (m.get("content") or "")
                    and "contradicts" in (m.get("content") or "")]
        self.assertEqual(len(rejected), 1)
        bounce = rejected[0]["content"]
        self.assertIn("(answer 2)", bounce)
        self.assertIn("(answer 1.5)", bounce)
        self.assertIn("max(0.5% * 30, 2)", bounce)
        self.assertIn("the actual fee would be", bounce)


class UnknownToolTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _rpc_version(self, action, **kw):
        url = kw.get("url", "")
        return {"url": url, "title": "version.json",
                "text": '{"versionCode": 35, '
                        '"versionName": "1.0.12"}',
                "elements": []}

    def _denials(self, model, tool):
        # A native call's denial arrives as a tool-role
        # observation; the tool name is in the denial text
        # itself, not in a "Tool result (...)" prefix.
        out = []
        for seen in model.seen:
            for m in seen:
                if m.get("role") == "tool":
                    c = m.get("content") or ""
                    if "SENTINEL DENIED" in c and tool in c \
                            and c not in out:
                        out.append(c)
        return out

    def test_unknown_tool_denial_names_the_tool_list_and_recovers(self):
        # Round 6's verify-a, verbatim in shape: the model
        # calls a hallucinated tool (`LFM`) after two
        # narration replies. The denial must re-assert the
        # allowed tool list and invite a repair into a real
        # tool — and the run must recover into the real
        # open and finish.
        model = ScriptedModel([
            text("Let me check the downloads link."),
            text("I need the version from the source."),
            native("LFM", {"action": "finish"}),
            native("browser_open", {"url":
                selffacts.APK_VERSION_URL}),
            native("finish", {"summary":
                "The latest version is 1.0.12 (versionCode "
                "35), read from version.json.", "outputs": []}),
        ])
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=self._rpc_version):
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(VERIFY_A_TASK)
        self.assertEqual(res.status, "done")
        denied = [s for s in res.steps
                  if s.kind == "sentinel-denied"
                  and s.tool == "LFM"]
        self.assertEqual(len(denied), 1)
        obs = self._denials(model, "LFM")
        self.assertEqual(len(obs), 1)
        self.assertIn("No such tool exists", obs[0])
        self.assertIn("browser_open", obs[0])
        self.assertIn("Re-emit", obs[0])

    def test_domain_denial_does_not_list_tools(self):
        # A REAL tool denied on its arguments (a domain
        # outside the allowlist) keeps its own reason —
        # the tool list would not repair it.
        model = ScriptedModel([
            native("browser_open",
                   {"url": "https://lille.app/download"}),
            native("browser_open", {"url":
                selffacts.APK_VERSION_URL}),
            native("finish", {"summary":
                "The latest version is 1.0.12 (versionCode "
                "35), read from version.json.", "outputs": []}),
        ])
        with mock.patch.object(browsertools, "_rpc",
                               side_effect=self._rpc_version):
            loop = TaskLoop(model_call=model,
                            workspace_root=self.root)
            res = loop.run(VERIFY_A_TASK)
        self.assertEqual(res.status, "done")
        obs = self._denials(model, "lille.app")
        self.assertTrue(obs)
        self.assertNotIn("No such tool exists", obs[0])
        self.assertIn("allowlist", obs[0])


# The graded battery reports live outside the repo (operator
# grading artifacts under ~/workspace/releases), so no CI
# checkout can ever contain them — same guard as the study
# tests in test_lessons.py: skip when the grades are absent.
STUDY_GAP_GRADES = [
    "/home/hatch/workspace/releases/lille-1.0.18/battery/GRADE.md",
]


@unittest.skipUnless(all(os.path.isfile(p) for p in STUDY_GAP_GRADES),
                     "graded battery reports not present")
class StudyGapTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="lille-tasks-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_study_covers_1_0_18_grade(self):
        # Class 7: the most recent grade must be in the
        # lesson store — the 1.0.18 grade is her first
        # study material for 1.0.19.
        store = lessons_mod.LessonStore(
            os.path.join(self.root, "lessons.json"))
        report = lessons_mod.study_grades(store, STUDY_GAP_GRADES)
        cited = {w["grade"] for w in report["written"]}
        self.assertIn(STUDY_GAP_GRADES[0], cited)
        self.assertGreaterEqual(len(report["written"]), 5)
        report2 = lessons_mod.study_grades(store, STUDY_GAP_GRADES)
        self.assertEqual(report2["written"], [])


if __name__ == "__main__":
    unittest.main()
