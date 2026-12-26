"""v1.0.27 tests — the fix classes of battery round 12
(releases/lille-1.0.26/battery/GRADE.md), pinned by SHAPE:

1. COUNT-GATE SCOPE: a year attribution ("2006 census",
   "2025 estimates") is not an uncounted count; the
   truncated-fetch branch judges only counts of the
   collection the task asks about; an item-title figure
   at title end ("Urban – 16,637,000") carries its field.
2. CONSISTENCY EXTRACTION: an unfinished division asserts
   no result (its quotient, not its divisor, is the
   answer — and it is unstated); dependency/reference
   lists are not calculations.
3. RESEARCH DENIED-DOMAIN PIVOT: domains the run's own
   searches returned are admitted before any open;
   repeated denials earn one pivot steer.
4. PLAN-DELIVERABLE CLOSE: a produced prose deliverable
   closes deterministically at a stop path.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _assertion_segments, _count_assertions,
    _items_missing_fields, _prose_deliverable_candidate,
    _search_listing_observations, _uncounted_assertion,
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


BROWSER_A_TASK = ("Open the Wikipedia article for Lagos and "
                  "tell me the population figure it gives, and "
                  "which census/estimate year it belongs to.")
BROWSER_A_SUMMARY = (
    "The article gives 8,048,430 (2006 census), "
    "17,803,700 (2025 estimates), 16,637,000 urban and "
    "21,000,000 metro.")


def fetched_state(task, obs):
    return {"task_text": task,
            "messages": tool_obs("browser_read", obs),
            "steps": [Step(1, "tool", "browser_read", "", "")],
            "task_dir": "/tmp", "produced": []}


class CountGateScopeTests(unittest.TestCase):
    def test_singular_s_nouns_are_not_counts(self):
        self.assertEqual(
            _count_assertions("the 2006 census figure"), [])
        self.assertEqual(
            _count_assertions("one business, one analysis"),
            [])
        # A true plural still counts.
        self.assertTrue(
            _count_assertions("exactly 3 names"))

    def test_year_attribution_not_uncounted(self):
        state = fetched_state(
            BROWSER_A_TASK,
            "PAGE URL: https://en.wikipedia.org/wiki/Lagos\n"
            "TEXT (fetch truncated: first 1400 of 9000 "
            "chars): Population 8,048,430")
        self.assertIsNone(_uncounted_assertion(
            BROWSER_A_SUMMARY, state, []))

    def test_year_sized_count_on_count_task_still_judged(self):
        state = fetched_state(
            "How many names does the registry have?",
            "PAGE URL: https://example.org/names.json\n"
            "TEXT (fetch truncated: first 1400 of 9000 "
            "chars): {}")
        bad = _uncounted_assertion(
            "The registry has 2026 names.", state, [])
        self.assertIsNotNone(bad)

    def test_truncated_branch_scoped_to_task_collection(self):
        # A grounded count of something the task never
        # asked about does not trip the truncated branch.
        msgs = tool_obs(
            "browser_read",
            "PAGE URL: https://example.org/city\n"
            "TEXT (fetch truncated: first 1400 of 9000 "
            "chars): Population figures", "c1")
        msgs += tool_obs(
            "run_python", "exit_code=0\nstdout: 7", "c2")
        state = {"task_text": BROWSER_A_TASK,
                 "messages": msgs,
                 "steps": [Step(1, "tool", "browser_read",
                                "", ""),
                           Step(2, "tool", "run_python",
                                "", "")],
                 "task_dir": "/tmp", "produced": []}
        self.assertIsNone(_uncounted_assertion(
            "The article lists 7 districts.", state, []))
        # The same shape on a count task still bounces.
        state["task_text"] = "How many districts are there?"
        self.assertIsNotNone(_uncounted_assertion(
            "The article lists 7 districts.", state, []))

    def test_title_end_figure_carries_field(self):
        obs = ("BROWSER_OK opened https://example.org/city\n"
               "TEXT: urban 16,637,000; metro 21,000,000.")
        state = {"task_text": "population figure?",
                 "messages": tool_obs("browser_open", obs)}
        self.assertEqual(_items_missing_fields(
            "- **Urban – 16,637,000**\n"
            "- **Metro – 21,000,000**", state), [])

    def test_title_end_year_is_not_a_field(self):
        obs = "Top results: Summit 2026 https://example.org"
        state = {"task_text": "hackathons with deadlines",
                 "messages": tool_obs("web_search", obs)}
        missing = _items_missing_fields(
            "- **Summit – 2026** — a hackathon", state)
        self.assertEqual(missing, ["Summit – 2026"])


class ConsistencyExtractionTests(unittest.TestCase):
    def test_unfinished_division_asserts_no_result(self):
        segs = _assertion_segments(
            "- Each share = $100 / 14")
        self.assertEqual(segs[0][1], None)
        segs = _assertion_segments(
            "- Each share = $100 ÷ 14 ≈ $7.1429")
        self.assertEqual(segs[0][1], "7.1429")

    def test_numbers_b_shape_is_not_a_contradiction(self):
        state = {"task_text": "guaranteed per share?",
                 "messages": [asst(
                     "- Each share = $100 / 14\n"
                     "- Half of each share = $7.1429 / 2")]}
        summary = ("- Each share = $100 ÷ 14 ≈ $7.1429\n"
                   "- Half of each share (guaranteed) = "
                   "$7.1429 ÷ 2 ≈ $3.5714\n"
                   "- Rounded to the nearest cent: **$3.57**")
        self.assertIsNone(number_contradiction(summary, state))
        self.assertIsNone(finish_consistency(state, summary))

    def test_dependency_lists_are_not_calculations(self):
        state = {"task_text": "ordered steps with "
                              "dependencies",
                 "messages": [asst(
                     "3. Create marketing assets "
                     "(depends on 2, 3, 4)\n"
                     "4. Launch (depends on 2, 3, 4, 5)")]}
        summary = ("2. Identify target audience - Depends "
                   "on: 1 (objectives guide who to target)\n"
                   "3. Choose referral mechanics "
                   "(depends on 2, 3)")
        self.assertIsNone(number_contradiction(summary, state))
        self.assertIsNone(finish_consistency(state, summary))

    def test_real_contradiction_still_bounces(self):
        state = {"task_text": "fee?",
                 "messages": [asst(
                     "On $3,000: 0.5% × $3,000 = $15.00, "
                     "but capped at $2.00 (since $15 > $2)")]}
        bad = number_contradiction(
            "| $3,000 | $15.00 |", state)
        self.assertIsNotNone(bad)


SEARCH_OBS = (
    "[DuckDuckGo] Top web results for 'bitcoin price':\n"
    "1. BTC price — https://coinmarketcap.com/currencies/"
    "bitcoin/\n"
    "2. BTC chart — https://www.blockchain.com/explorer/"
    "assets/btc\n"
    "3. News — https://www.coindesk.com/price/bitcoin")


class ResearchPivotTests(unittest.TestCase):
    def test_search_domains_collected(self):
        state = {"messages": tool_obs("web_search", SEARCH_OBS)}
        count, top, domains = _search_listing_observations(
            state)
        self.assertEqual(count, 1)
        self.assertIn("coinmarketcap.com", domains)
        self.assertIn("www.blockchain.com", domains)
        self.assertIn("www.coindesk.com", domains)

    def test_search_domains_admitted_before_open(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            model = ScriptedModel([
                native("web_search",
                       {"query": "bitcoin price"}),
                text("done looking"),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            state = {"task_text": "price?",
                     "messages": tool_obs("web_search",
                                          SEARCH_OBS),
                     "steps": [], "browser_domains": []}
            messages = []
            loop._maybe_search_open_steer(state, messages)
            self.assertIn("coinmarketcap.com",
                          state["browser_domains"])
            self.assertIn("www.blockchain.com",
                          state["browser_domains"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_repeated_denials_earn_pivot_steer(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            model = ScriptedModel([text("x")])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            state = {"task_text": "price?",
                     "messages": tool_obs("web_search",
                                          SEARCH_OBS),
                     "steps": [
                         Step(1, "sentinel-denied",
                              "browser_open", "https://a.example",
                              "denied"),
                         Step(2, "sentinel-denied",
                              "browser_open", "https://b.example",
                              "denied")],
                     "browser_domains": []}
            messages = []
            loop._maybe_search_open_steer(state, messages)
            self.assertTrue(any(
                "Do not retry a denied domain"
                in (m.get("content") or "")
                for m in messages))
            # Once only.
            messages2 = []
            loop._maybe_search_open_steer(state, messages2)
            self.assertFalse(any(
                "Do not retry a denied domain"
                in (m.get("content") or "")
                for m in messages2))
        finally:
            shutil.rmtree(root, ignore_errors=True)


PLAN = (
    "Day 1: Planning and Initial Setup\n"
    "- Define the hackathon submission objectives and "
    "outline the demo video.\n"
    "- Set up the project and draft the README outline.\n"
    "- Start the final build core features.\n\n"
    "Day 2: Development and Documentation\n"
    "- Complete the README with usage examples.\n"
    "- Record the demo video walkthrough.\n"
    "- Polish the final build.\n\n"
    "Day 3: Final Touches and Submission\n"
    "- Prepare the final build of the application.\n"
    "- Submit the hackathon submission with README and "
    "demo video.\n")
PLAN_TASK = ("I have 3 days to prepare a hackathon "
             "submission: demo video, README, and final "
             "build. Make a day-by-day plan.")


class PlanDeliverableTests(unittest.TestCase):
    def test_candidate_covers_task(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            with open(os.path.join(root, "hackathon_plan.txt"),
                      "w") as f:
                f.write(PLAN)
            state = {"task_text": PLAN_TASK,
                     "task_dir": root,
                     "produced": ["hackathon_plan.txt"],
                     "changed_step": {"hackathon_plan.txt": 2}}
            got = _prose_deliverable_candidate(state)
            self.assertIsNotNone(got)
            self.assertEqual(got[1], ["hackathon_plan.txt"])
            # Scratch covering none of the task never closes.
            with open(os.path.join(root, "notes.txt"),
                      "w") as f:
                f.write("- alpha beta gamma delta epsilon\n"
                        "- zeta eta theta iota kappa lambda\n"
                        "- mu nu xi omicron pi rho sigma tau\n"
                        + "filler words here. " * 10)
            state["produced"] = ["notes.txt"]
            state["changed_step"] = {"notes.txt": 1}
            self.assertIsNone(
                _prose_deliverable_candidate(state))
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_plan_closes_at_plain_text_end(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            model = ScriptedModel([
                native("write_file", {
                    "path": "hackathon_plan.txt",
                    "content": PLAN}),
                native("write_file", {
                    "path": "README.md",
                    "content": "# Project\n\nA demo project "
                               "for the hackathon.\n"}, "c2"),
                text("I will now execute the plan and build "
                     "the project step by step."),
                text("Still executing the plan instead of "
                     "delivering it to you now."),
                text("The build is next; continuing with "
                     "the execution work here."),
                text("Continuing execution of the plan "
                     "without finishing the task."),
            ])
            loop = TaskLoop(model_call=model,
                            workspace_root=root)
            res = loop.run(PLAN_TASK)
            self.assertEqual(res.status, "done")
            self.assertIn("Day 1", res.summary)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
