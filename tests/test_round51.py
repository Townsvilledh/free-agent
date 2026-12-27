"""Round-51 held-out tests (v1.0.65, round-50
residuals): summary-table cells ground in their
mapped source (exclusivity / narrowed list / asserted
name), shell-style script invocation executes instead
of SyntaxError-looping (code finish economy, repeat
ledger counts execution failures segmented by edits),
report-file bodies ground figures/names/addresses in
steps with produced read-backs excluded. Held-out
phrasings throughout — no battery text."""
import os
import tempfile
import unittest

from free_agent import sandbox
from free_agent.loop import (
    _assertion_segments, _described_deliverable,
    _failure_signature,
    _format_claim_defect, _repeat_failure,
    _report_body_grounding_defect,
    _summary_table_grounding_defect,
    number_contradiction)


class _Step:
    def __init__(self, n, kind, tool, args="",
                 result=""):
        self.n = n
        self.kind = kind
        self.tool = tool
        self.args_summary = args
        self.result_summary = result
        self.result_full = result


ALPHA = ("Plan Alpha is a hosted plan. It covers "
         "Dakar, Accra and Abidjan, and it charges a "
         "monthly fee. Support replies within a day.")
BETA = ("Plan Beta is self-hosted. It covers Dakar "
        "only. It charges no fee of its own - you "
        "only pay the server cost.")


def _summary_state(tmp):
    for name, body in (("alpha.txt", ALPHA),
                       ("beta.txt", BETA)):
        with open(os.path.join(tmp, name), "w") as f:
            f.write(body)
    return {
        "task_text": "Read alpha.txt and beta.txt. "
                     "State three differences in a "
                     "table.",
        "task_dir": tmp,
        "baseline": ["alpha.txt", "beta.txt"],
        "produced": [],
        "steps": [
            _Step(1, "tool", "read_file",
                  '{"path": "alpha.txt"}', ALPHA),
            _Step(2, "tool", "read_file",
                  '{"path": "beta.txt"}', BETA)],
        "messages": [], "plan": [],
        "changed_step": {}}


def _table(alpha_cell, beta_cell):
    return ("| Aspect | Plan Alpha | Plan Beta |\n"
            "|---|---|---|\n"
            f"| Coverage | {alpha_cell} | {beta_cell} |\n"
            "| Fees | Monthly fee | Server cost only |")


class SummaryTableGroundingTest(unittest.TestCase):
    def test_exclusivity_over_list_bounces(self):
        with tempfile.TemporaryDirectory() as tmp:
            defect = _summary_table_grounding_defect(
                _summary_state(tmp),
                _table("Dakar only", "Dakar only"), [])
            self.assertIsNotNone(defect)
            self.assertIn("Dakar, Accra and Abidjan",
                          defect)

    def test_true_exclusivity_and_full_list_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(
                _summary_table_grounding_defect(
                    _summary_state(tmp),
                    _table("Dakar, Accra and Abidjan",
                           "Dakar only"), []))

    def test_narrowed_name_set_bounces(self):
        with tempfile.TemporaryDirectory() as tmp:
            defect = _summary_table_grounding_defect(
                _summary_state(tmp),
                _table("Dakar, Accra", "Dakar"), [])
            self.assertIsNotNone(defect)
            self.assertIn("narrows", defect)

    def test_asserted_name_absent_from_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            defect = _summary_table_grounding_defect(
                _summary_state(tmp),
                _table("Dakar and Nairobi",
                       "Dakar only"), [])
            self.assertIsNotNone(defect)
            self.assertIn("Nairobi", defect)

    def test_negated_listed_name_bounces(self):
        with tempfile.TemporaryDirectory() as tmp:
            defect = _summary_table_grounding_defect(
                _summary_state(tmp),
                _table("No Accra coverage",
                       "Dakar only"), [])
            self.assertIsNotNone(defect)

    def test_decorated_header_maps_and_swap_bounces(self):
        # Header decoration must not unmap the column:
        # a cell quoting the OTHER source's list, and a
        # name no source mentions, both bounce.
        table = (
            "| Difference | Plan Alpha (from "
            "alpha.txt) | Plan Beta (from beta.txt) |\n"
            "|---|---|---|\n"
            "| Coverage | \"It covers Dakar, Accra and "
            "Mombasa.\" | \"It covers Dakar, Accra and "
            "Abidjan.\" |")
        with tempfile.TemporaryDirectory() as tmp:
            defect = _summary_table_grounding_defect(
                _summary_state(tmp), table, [])
            self.assertIsNotNone(defect)
            self.assertIn("Mombasa", defect)

    def test_unmapped_invented_name_bounces(self):
        table = (
            "| Aspect | First | Second |\n"
            "|---|---|---|\n"
            "| Coverage | Dakar and Mombasa | Dakar |")
        with tempfile.TemporaryDirectory() as tmp:
            defect = _summary_table_grounding_defect(
                _summary_state(tmp), table, [])
            self.assertIsNotNone(defect)
            self.assertIn("Mombasa", defect)

    def test_unread_sources_never_judged(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = _summary_state(tmp)
            state["steps"] = []
            state["baseline"] = []
            self.assertIsNone(
                _summary_table_grounding_defect(
                    state,
                    _table("Dakar only", "Dakar only"),
                    []))


class ShellInvocationTest(unittest.TestCase):
    def _write_tool(self, tmp):
        with open(os.path.join(tmp, "tool.py"), "w") as f:
            f.write(
                "import sys\n"
                "if '--check' in sys.argv:\n"
                "    print('checks passed')\n"
                "else:\n"
                "    print('plain run')\n")

    def test_python3_script_args_executes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_tool(tmp)
            r = sandbox.run_python(
                tmp, "python3 tool.py --check")
            self.assertEqual(r["exit_code"], 0)
            self.assertIn("checks passed", r["stdout"])
            self.assertIn("translated", r["translated"])

    def test_dot_slash_and_exit_code_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "fail.py"),
                      "w") as f:
                f.write("import sys; sys.exit(3)\n")
            r = sandbox.run_python(tmp, "./fail.py now")
            self.assertEqual(r["exit_code"], 3)

    def test_missing_script_not_translated(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(
                sandbox.translate_shell_invocation(
                    tmp, "python3 ghost.py --check"))

    def test_real_code_untouched(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_tool(tmp)
            self.assertIsNone(
                sandbox.translate_shell_invocation(
                    tmp, "import tool\nprint('x')"))
            r = sandbox.run_python(tmp, "print(2 + 3)")
            self.assertEqual(r["exit_code"], 0)
            self.assertIn("5", r["stdout"])
            self.assertIsNone(r["translated"])

    def test_pipe_never_translated(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_tool(tmp)
            self.assertIsNone(
                sandbox.translate_shell_invocation(
                    tmp, "python3 tool.py | head"))


class RepeatFailureTest(unittest.TestCase):
    def _fail(self, n):
        return _Step(
            n, "tool", "run_python",
            "code_chars=21 timeout=30 refs=['tool.py']",
            "exit_code=1 network_isolated=True "
            "stderr: SyntaxError: invalid syntax")

    def test_execution_failure_is_a_failure(self):
        self.assertIsNotNone(
            _failure_signature(self._fail(1)))

    def test_identical_failures_accumulate(self):
        state = {"steps": [self._fail(1), self._fail(2),
                           self._fail(3)],
                 "changed_step": {"tool.py": 0}}
        rep = _repeat_failure(state)
        self.assertIsNotNone(rep)
        self.assertEqual(rep[1], 3)

    def test_edits_between_runs_segment(self):
        state = {"steps": [self._fail(2), self._fail(4),
                           self._fail(6)],
                 "changed_step": {"tool.py": 5}}
        # Failures at 2 and 4 share a segment (2),
        # the post-edit failure starts fresh.
        rep = _repeat_failure(state)
        self.assertIsNotNone(rep)
        self.assertEqual(rep[1], 2)


def _report_state(tmp, body):
    with open(os.path.join(tmp, "findings.md"), "w") as f:
        f.write(body)
    obs = ("FETCH_OK fetched https://example.org/data "
           "URL: https://example.org/data "
           "Price: 41.25 from ExampleSource. "
           "Registry holds names ada and bola.")
    return {
        "task_text": "Audit the topic and write "
                     "findings.md with the price from "
                     "a source and the registry names.",
        "task_dir": tmp,
        "baseline": [],
        "produced": ["findings.md"],
        "steps": [
            _Step(1, "tool", "browser_open",
                  "url='https://example.org/data'", obs),
            _Step(2, "tool", "write_file",
                  "path='findings.md' chars=10",
                  "wrote findings.md (10 chars)"),
            # Read-back of the produced report must not
            # ground its own invented figures.
            _Step(3, "tool", "read_file",
                  '{"path": "findings.md"}', body)],
        "messages": [
            {"role": "tool", "content": obs},
            {"role": "tool", "content": body}],
        "plan": [], "changed_step": {"findings.md": 2}}


class ReportBodyGroundingTest(unittest.TestCase):
    def test_invented_figure_and_name_bounce(self):
        body = ("# Findings\n\n"
                "**Source 1: InventedSource**\n"
                "Price: **99.99**\n"
                "Names: `ada`, `zainab`, `kwame`\n"
                "Source: https://invented.example/x\n")
        with tempfile.TemporaryDirectory() as tmp:
            defect = _report_body_grounding_defect(
                _report_state(tmp, body),
                ["findings.md"])
            self.assertIsNotNone(defect)
            self.assertIn("99.99", defect)
            self.assertIn("zainab", defect)

    def test_grounded_report_passes(self):
        body = ("# Findings\n\n"
                "**Source 1: ExampleSource**\n"
                "Price: **41.25**\n"
                "Names: `ada`, `bola`\n"
                "Source: https://example.org/data\n")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(
                _report_body_grounding_defect(
                    _report_state(tmp, body),
                    ["findings.md"]))

    def test_non_report_task_never_judged(self):
        body = "Dear team, the price is 99.99.\n"
        with tempfile.TemporaryDirectory() as tmp:
            state = _report_state(tmp, body)
            state["task_text"] = (
                "Draft a letter and save findings.md")
            self.assertIsNone(
                _report_body_grounding_defect(
                    state, ["findings.md"]))


class StableIsNotATableTest(unittest.TestCase):
    """1.0.77 battery-2 planning-b: substring "table"
    inside "stable" parked a real ordered plan."""

    def test_stable_plan_passes(self):
        st = {"task_text": "Break the launch into "
              "ordered steps with dependencies."}
        self.assertIsNone(_format_claim_defect(
            st, "Day 5: stable rollout, metrics stable "
                "for 48 hours; timetable holds."))

    def test_claimed_table_still_bounces(self):
        st = {"task_text": "Compare the two plans."}
        self.assertIsNotNone(_format_claim_defect(
            st, "Delivered as a comparison table: "
                "first, second."))


class PairResultBeatsCapMentionTest(unittest.TestCase):
    """1.0.77 battery-2 numbers-a: a mapping pair beside
    a cap mention answers the pair result, not the cap."""

    def test_pair_segment_result(self):
        segs = _assertion_segments(
            "- $40 \u2192 $0.80 (2% = $0.80, below the "
            "$5 cap)", ["40", "2", "5"])
        self.assertEqual(segs[0][0], "40")
        self.assertEqual(segs[0][1], "0.8")

    def test_no_contradiction_with_working(self):
        state = {"task_text": "A charge is 2% capped "
                 "at $5. Compute it for $40.",
                 "messages": [], "steps": [],
                 "produced": [], "baseline": {}}
        summary = ("- $40 \u2192 $0.80 (2% = $0.80, "
                   "below the $5 cap)\n"
                   "$40: charge = $0.80")
        self.assertIsNone(
            number_contradiction(summary, state))

    def test_wrong_pair_result_still_contradicts(self):
        state = {"task_text": "A charge is 2% capped "
                 "at $5. Compute it for $40.",
                 "messages": [], "steps": [],
                 "produced": [], "baseline": {}}
        summary = ("- $40 \u2192 $5.00 (2% = $0.80, "
                   "below the $5 cap)\n"
                   "$40: charge = $0.80")
        self.assertIsNotNone(
            number_contradiction(summary, state))


class DescribedStepsNeedUnitsTest(unittest.TestCase):
    """1.0.77 battery-r2 planning-b: an arrow chain in
    prose describes steps; the list itself must land."""

    def _state(self):
        return {"task_text": "Break the onboarding "
                "revamp into ordered steps; mark which "
                "steps depend on which.",
                "messages": [], "steps": [],
                "produced": [], "baseline": {}}

    def test_arrow_chain_description_bounces(self):
        summary = ("Delivered the revamp plan in the "
                   "reply: 5 ordered steps (audit -> "
                   "design -> build -> pilot -> ship) "
                   "with dependencies and done-criteria "
                   "per step.")
        self.assertIsNotNone(_described_deliverable(
            self._state(), summary, []))

    def test_numbered_steps_pass(self):
        summary = ("1. Audit current flow (depends "
                   "on: nothing)\n2. Design new flow "
                   "(depends on: 1)\n3. Build it "
                   "(depends on: 2)")
        self.assertIsNone(_described_deliverable(
            self._state(), summary, []))


if __name__ == "__main__":
    unittest.main()
