"""v1.0.26 tests — the fix classes of battery round 11
(releases/lille-1.0.25/battery/GRADE.md), pinned by SHAPE:

1. THE REPAIR'S JUDGES FALSE-BOUNCE: (a) a line recurring
   as structure inside a carried deliverable is not
   degenerate repetition — domination is; (b) a table row
   / working line carrying both the computed and capped
   values is not two answers, and a top-level clause
   after an equation supersedes its result; (c) an item
   whose title IS the figure carries its field.
2. BROWSER WALL BUDGET: per-task cumulative open budget,
   fast failure with a pivot steer when spent.
3. FINISH WHEN THE EVIDENCE SUFFICES: two distinct
   fetched sources holding figures steer to finish.
4. COMPUTE-FIRST: a clock-time-on-a-date task is steered
   to run_python before the web.
5. NO COUNTING FROM A TRUNCATED FETCH: completeness is
   stated on the observation; a JSON page's complete
   structure is counted over the whole text; a count
   computed over a truncated fetch does not land.
6. CLOSE ON THE VERIFIED ARTIFACT: a produced .json file
   passing the format validator closes the task with no
   further model call.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools
from free_agent.loop import (
    Step, TaskLoop, _assertion_segments, _compute_first_shaped,
    _evidence_suffices, _fetch_completeness,
    _items_missing_fields, _uncounted_assertion,
    _verified_artifact_candidate, degenerate_finish,
    finish_consistency, number_contradiction,
)


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name, "args": args}]}


def text(content):
    return {"content": content, "tool_calls": None}


def asst(content):
    return {"role": "assistant", "content": content}


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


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


PLAN = (
    "# 3-Day Plan\n\n## Day 1\n"
    "- **Morning (2h)**: Build the core feature set\n"
    "- **Lunch break (1h)**\n"
    "- **Afternoon (3h)**: Write the tests\n\n"
    "## Day 2\n"
    "- **Morning (2h)**: Draft the README\n"
    "- **Lunch break (1h)**\n"
    "- **Afternoon (3h)**: Polish the README\n\n"
    "## Day 3\n"
    "- **Morning (2h)**: Record the demo video\n"
    "- **Lunch break (1h)**\n"
    "- **Afternoon (3h)**: Upload and submit\n")

NUMBERS_REPLY = (
    "**Fee calculations for a 0.5% fee capped at $2:**\n\n"
    "| Amount | 0.5% Fee | Capped? | Final Fee |\n"
    "|--------|----------|---------|-----------|\n"
    "| $30 | $0.15 | No ($0.15 < $2) | **$0.15** |\n"
    "| $300 | $1.50 | No ($1.50 < $2) | **$1.50** |\n"
    "| $3,000 | $15.00 | Yes ($15 > $2) | **$2.00** |\n\n"
    "**Results:**\n"
    "- $30 → **$0.15**\n"
    "- $300 → **$1.50**\n"
    "- $3,000 → **$2.00** (capped)\n")

NUMBERS_WORKING = (
    "- On $30: 0.5% × $30 = $0.15 (no cap applied, "
    "since $0.15 < $2)\n"
    "- On $300: 0.5% × $300 = $1.50 (no cap applied, "
    "since $1.50 < $2)\n"
    "- On $3,000: 0.5% × $3,000 = $15.00, but capped at "
    "$2.00 (since $15 > $2)\n")

POPULATION_REPLY = (
    "Based on the article, the infobox provides several "
    "population figures:\n\n"
    "**Census figure:**\n"
    "- **8,048,430** — 2006 census\n\n"
    "**Estimates:**\n"
    "- **17,803,700** — 2025 estimate\n"
    "- **16,637,000** — 2025 urban estimate\n"
    "- **21,000,000** — estimated metro population\n")


class JudgeFalseBounceTests(unittest.TestCase):
    def test_structural_recurrence_is_not_degenerate(self):
        state = {"task_text": "Make a day-by-day plan.",
                 "messages": [], "produced": [],
                 "no_call_unit_counts": {}}
        self.assertIsNone(degenerate_finish(state, PLAN, []))

    def test_dominating_repetition_still_degenerate(self):
        line = "The plan is ready and saved for review."
        state = {"task_text": "Make a plan.", "messages": [],
                 "produced": [], "no_call_unit_counts": {}}
        self.assertIsNotNone(degenerate_finish(
            state, " ".join([line] * 4), []))

    def test_capped_table_row_is_not_a_contradiction(self):
        state = {"task_text": "fee?", "messages":
                 [asst(NUMBERS_WORKING)]}
        self.assertIsNone(number_contradiction(
            NUMBERS_REPLY, state))
        self.assertIsNone(finish_consistency(
            state, NUMBERS_REPLY))

    def test_clause_after_equation_supersedes(self):
        segs = _assertion_segments(
            "On $3,000: 0.5% × $3,000 = $15.00, but capped "
            "at $2.00 (since $15 > $2)")
        self.assertEqual(segs[0][1], "2")
        # Parenthetical justification does not supersede.
        segs = _assertion_segments(
            "On $30: 0.5% × $30 = $0.15 (no cap applied, "
            "since $0.15 < $2)")
        self.assertEqual(segs[0][1], "0.15")

    def test_real_contradiction_still_bounces(self):
        state = {"task_text": "fee?", "messages": [asst(
            "On $3,000: 0.5% × $3,000 = $15.00, but capped "
            "at $2.00 (since $15 > $2)")]}
        bad = number_contradiction(
            "On $3,000 the fee is $15.00, capped at $2.00 "
            "so the answer is $15.00 for $3,000.", state)
        # Either the checker names it or the shape is
        # genuinely ambiguous; a clean single-answer
        # contradiction must bounce:
        bad2 = number_contradiction(
            "| $3,000 | $15.00 |", state)
        self.assertTrue(bad is not None or bad2 is not None)

    def test_title_is_the_figure(self):
        obs = ("BROWSER_OK opened https://example.org/city\n"
               "TEXT: Population 8,048,430 in 2006; estimate "
               "17,803,700 in 2025; urban 16,637,000; metro "
               "21,000,000.")
        state = {"task_text": "population figure?",
                 "messages": tool_obs("browser_open", obs)}
        self.assertEqual(_items_missing_fields(
            POPULATION_REPLY, state), [])

    def test_title_year_is_not_a_deadline(self):
        obs = "Top results: Summit 2026 https://example.org"
        state = {"task_text": "hackathons with deadlines",
                 "messages": tool_obs("web_search", obs)}
        missing = _items_missing_fields(
            "- **Summit 2026** — a hackathon for solo "
            "builders online", state)
        self.assertEqual(missing, ["Summit 2026"])


class BrowserBudgetTests(unittest.TestCase):
    def setUp(self):
        self.saved = browsertools.context()

    def tearDown(self):
        browsertools.set_context(self.saved)

    def test_spent_budget_fails_fast_with_pivot(self):
        browsertools.set_context(
            {"browser_domains": ["example.com"],
             "browser_open_spent":
              browsertools.OPEN_WALL_BUDGET_SECONDS})
        out = browsertools.h_browser_open(
            "/tmp", {"url": "https://example.com/"})
        self.assertIn("wall budget", out)
        self.assertIn("pivot", out)

    def test_open_charges_elapsed_wall(self):
        browsertools.set_context(
            {"browser_domains": ["example.com"],
             "browser_open_spent": 10.0})
        with mock.patch.object(
                browsertools, "_rpc",
                return_value={"url": "https://example.com/",
                              "title": "Example",
                              "text": "Example Domain",
                              "elements": []}):
            out = browsertools.h_browser_open(
                "/tmp", {"url": "https://example.com/"})
        self.assertIn("BROWSER_OK", out)
        self.assertGreaterEqual(
            browsertools.context()["browser_open_spent"], 10.0)

    def test_rpc_timeout_capped_by_remaining(self):
        browsertools.set_context(
            {"browser_domains": ["example.com"],
             "browser_open_spent":
              browsertools.OPEN_WALL_BUDGET_SECONDS - 60})
        seen = {}

        def fake_rpc(action, **kw):
            seen.update(kw)
            return {"url": "https://example.com/",
                    "title": "Example", "text": "hi",
                    "elements": []}

        with mock.patch.object(browsertools, "_rpc", fake_rpc):
            browsertools.h_browser_open(
                "/tmp", {"url": "https://example.com/"})
        self.assertLessEqual(seen["_timeout"], 60)


class EvidenceAndComputeTests(unittest.TestCase):
    def test_two_sources_suffice(self):
        msgs = []
        msgs += tool_obs(
            "browser_open",
            "BROWSER_OK opened https://coinmarketcap.com/"
            "currencies/bitcoin/ TEXT: $47,683.15", "c1")
        msgs += tool_obs(
            "web_search",
            "Top results: $47,738.52 Bitcoin Price - "
            "https://www.binance.com/en/price/bitcoin", "c2")
        state = {"task_text": "What is the price of Bitcoin "
                 "in USD right now? Check more than one "
                 "source and tell me both numbers.",
                 "messages": msgs}
        got = _evidence_suffices(state)
        self.assertIsNotNone(got)
        self.assertEqual(len(got[0]), 2)

    def test_one_source_and_count_tasks_do_not(self):
        msgs = tool_obs(
            "browser_open",
            "BROWSER_OK opened https://example.org/ "
            "TEXT: 42", "c1")
        state = {"task_text": "What is the price? tell me "
                 "the numbers", "messages": msgs}
        self.assertIsNone(_evidence_suffices(state))
        state["task_text"] = "How many names are there? count"
        msgs += tool_obs(
            "browser_open",
            "BROWSER_OK opened https://example.net/ "
            "TEXT: 43", "c2")
        state["messages"] = msgs
        self.assertIsNone(_evidence_suffices(state))

    def test_compute_first_shape(self):
        self.assertTrue(_compute_first_shaped(
            "A workshop runs 17:00-18:00 Lagos time. What "
            "time is that in London on 28 November 2026?"))
        self.assertFalse(_compute_first_shaped(
            "Find hackathons open right now with deadlines."))
        self.assertFalse(_compute_first_shaped(
            "What is the price of Bitcoin right now?"))

    def test_compute_first_steer_rides_before_work(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            model = ScriptedModel([
                native("run_python", {"code":
                    "print('16:00 London 11:00 New York')\n"}),
                native("finish", {"summary":
                    "London 16:00-17:00, New York "
                    "11:00-12:00 on 28 November 2026.",
                    "outputs": []}, "c2"),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            res = loop.run(
                "A workshop runs 17:00-18:00 Lagos time. "
                "What time is that in London and in New "
                "York on 28 November 2026?")
            self.assertEqual(res.status, "done")
            first = model.seen[0]
            self.assertTrue(any(
                "run_python" in (m.get("content") or "")
                and "deterministic" in (m.get("content") or "")
                for m in first))
        finally:
            shutil.rmtree(root, ignore_errors=True)


class TruncatedCountTests(unittest.TestCase):
    def test_completeness_stated_and_json_counted_whole(self):
        full = json.dumps({f"name{i}": i for i in range(42)})
        out = browsertools._fmt_state(
            {"url": "https://example.org/names.json",
             "title": "", "text": full}, "PAGE")
        self.assertIn("42 top-level keys", out)
        self.assertIn("fetch complete", out)
        long_page = browsertools._fmt_state(
            {"url": "https://example.org/", "title": "",
             "text": "word " * 2000}, "PAGE")
        self.assertIn("fetch truncated", long_page)

    def test_count_over_truncated_fetch_does_not_land(self):
        msgs = []
        msgs += tool_obs(
            "browser_read",
            "PAGE URL: https://example.org/names.json\n"
            "TEXT (fetch truncated: first 1400 of 9000 "
            "chars): {\"a\": {}, \"b\": {}, \"c\": {}}", "c1")
        msgs += tool_obs(
            "run_python",
            "exit_code=0\nstdout: Number of names: 3", "c2")
        state = {"task_text": "how many names?",
                 "messages": msgs, "steps": [
                     Step(1, "tool", "browser_read", "", ""),
                     Step(2, "tool", "run_python", "", "")],
                 "task_dir": "/tmp", "produced": []}
        self.assertEqual(_fetch_completeness(state),
                         (True, False))
        bad = _uncounted_assertion(
            "The registry has 3 names.", state, [])
        self.assertIsNotNone(bad)

    def test_count_with_complete_structure_lands(self):
        msgs = []
        msgs += tool_obs(
            "browser_read",
            "PAGE URL: https://example.org/names.json\n"
            "JSON structure (fetch complete — counted over "
            "the whole page text): object with 42 top-level "
            "keys: a, b\n"
            "TEXT (fetch truncated: first 1400 of 9000 "
            "chars): {\"a\": {}}", "c1")
        msgs += tool_obs(
            "run_python",
            "exit_code=0\nstdout: Number of names: 42", "c2")
        state = {"task_text": "how many names?",
                 "messages": msgs, "steps": [
                     Step(1, "tool", "browser_read", "", ""),
                     Step(2, "tool", "run_python", "", "")],
                 "task_dir": "/tmp", "produced": []}
        self.assertIsNone(_uncounted_assertion(
            "The registry has 42 names.", state, []))


class VerifiedArtifactTests(unittest.TestCase):
    FORMAT_TASK = (
        "Give me a JSON object with exactly the keys name, "
        "chain, amount for: 2.5 SOL belonging to Adaeze on "
        "Solana. Nothing else in your reply but the JSON.")

    def test_candidate_requires_validator_pass(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            with open(os.path.join(root, "output.json"),
                      "w") as f:
                f.write('{"name": "Adaeze", "chain": '
                        '"Solana", "amount": "2.5"}')
            state = {"task_text": self.FORMAT_TASK,
                     "task_dir": root,
                     "produced": ["output.json"]}
            self.assertIsNone(
                _verified_artifact_candidate(state))
            with open(os.path.join(root, "output.json"),
                      "w") as f:
                f.write('{"name": "Adaeze", "chain": '
                        '"Solana", "amount": 2.5}')
            got = _verified_artifact_candidate(state)
            self.assertIsNotNone(got)
            self.assertEqual(got[1], ["output.json"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_artifact_closes_without_another_model_call(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            model = ScriptedModel([
                native("write_file", {
                    "path": "output.json",
                    "content": '{"name": "Adaeze", '
                               '"chain": "Solana", '
                               '"amount": 2.5}'}),
                text("should never be asked"),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            res = loop.run(self.FORMAT_TASK)
            self.assertEqual(res.status, "done")
            self.assertEqual(
                json.loads(res.summary)["amount"], 2.5)
            self.assertEqual(len(model.seen), 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
