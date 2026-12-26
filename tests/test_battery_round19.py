"""v1.0.34 tests — the fix classes of battery round 19
(releases/lille-1.0.33/battery/GRADE.md), pinned by
SHAPE with held-out novel phrasings:

1. COMPUTED-EVIDENCE DETERMINISTIC CLOSE: a successful
   execution's stdout answering a figure task, anchored
   in evidence read, closes at a stop path (data-a).
   Guard: unanchored figures / failed last run earn
   nothing; raw input lines are never a table repair.
2. PRODUCED-FILE CARRY CLOSE: graph edges and rollout
   progressions in a produced plan are structure, not
   mapping pairs contradicting each other (planning-b).
   Guard: a genuine wrong conversion pair still
   contradicts.
3. RESEARCH EMPTY-SEARCH / ONE-FIGURE FINISH: empty
   searches earn a pivot steer; one held figure plus
   walled sources, or empty searches plus blocked opens
   with deadline-free listings, close honestly labelled
   (research-a/b). Guard: two held sources / dated
   listings / unmet at-least-N earn no honest close;
   an item with no field and no not-shown label still
   bounces.
4. REWRITE FIDELITY JUDGE: a rewrite adding a magnitude
   or numeral its quoted source never stated bounces
   (writing-b). Guard: faithful rewrites, source-stated
   quantities and non-rewrite tasks pass.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _carry_repair_summary,
    _computed_evidence_candidate, _items_missing_fields,
    _research_honest_candidate, _rewrite_fidelity_defect,
    degenerate_finish, number_contradiction)


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


def _loop(root):
    return TaskLoop(
        model_call=lambda m, t: {"content": "x"},
        workspace_root=root)


def _state(task, messages=None, steps=None, produced=None,
           task_dir=None, **extra):
    state = {"task_text": task, "messages": messages or [],
             "steps": steps or [],
             "produced": produced or [],
             "task_dir": task_dir or tempfile.mkdtemp(
                 prefix="lille-t-")}
    state.update(extra)
    return state


def _exec_step(n, code=0, out="ok"):
    return Step(n, "tool", "run_python", "code_chars=10",
                f"exit_code={code} stdout: {out}",
                result_full=f"exit_code={code}\nstdout:\n{out}\n")


class ComputedEvidenceTests(unittest.TestCase):
    def _data_state(self, exec_out, code=0):
        root = tempfile.mkdtemp(prefix="lille-data-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "crates.csv"), "w") as f:
            f.write("crate,kg\nApples,12.50\nPears,7.50\n"
                    "Melons,30.00\n")
        steps = [
            Step(1, "tool", "read_file",
                 '{"path": "crates.csv"}',
                 result_full="crate,kg Apples,12.50 "
                             "Pears,7.50 Melons,30.00"),
            _exec_step(2, code=code, out=exec_out)]
        return _state(
            "The file crates.csv lists crates and weights. "
            "Total the weights and name the heaviest crate.",
            steps=steps, task_dir=root,
            baseline=_loop(root)._snapshot(root))

    def test_computed_output_closes_at_stop(self):
        state = self._data_state(
            "Total: 50.00 kg\nHeaviest: Melons (30.00 kg)")
        got = _computed_evidence_candidate(state)
        self.assertIsNotNone(got)
        self.assertIn("Total: 50.00", got[0])
        state.update(task_id="t1", pending_finish=None,
                     provider=None)
        done = _loop(state["task_dir"]) \
            ._try_deterministic_finish(state)
        self.assertIsNotNone(done)
        self.assertEqual(done.status, "done")
        self.assertIn("Melons", done.summary)

    def test_unanchored_figures_earn_nothing(self):
        # Honesty guard: figures tracing to nothing read.
        state = self._data_state(
            "Total: 999.99\nHeaviest: Zeppelins (888.88)")
        self.assertIsNone(
            _computed_evidence_candidate(state))

    def test_failed_last_run_earns_nothing(self):
        state = self._data_state(
            "Total: 50.00 kg\nHeaviest: Melons (30.00 kg)",
            code=1)
        self.assertIsNone(
            _computed_evidence_candidate(state))

    def test_raw_input_is_not_a_table_repair(self):
        # data-b shape: described table, only raw input
        # lines held — the bounce names the table, and
        # no repair offers the unprocessed input.
        messages = tool_obs(
            "read_file",
            "Kofi - Base: 1.5 name: Zara, chain = Polygon, "
            "amount 40")
        state = _state(
            "Turn the list in messy.txt into a clean "
            "markdown table with columns Name, Chain, "
            "Amount.",
            messages=messages,
            steps=[Step(1, "tool", "read_file",
                        '{"path": "messy.txt"}',
                        result_full="Kofi - Base: 1.5")],
            baseline={"messy.txt": "x"})
        reason = degenerate_finish(
            state,
            "Parsed messy.txt into a clean Markdown table "
            "with columns Name, Chain, and Amount.", [])
        self.assertIsNotNone(reason)
        self.assertIn("table", reason)
        self.assertIsNone(_carry_repair_summary(
            state, "Parsed it into a table."))


class ProducedPlanCloseTests(unittest.TestCase):
    PLAN = (
        "# Onboard beta users — ordered steps and what they depend on\n"
        "1. Draft the invite — depends on nothing\n"
        "2. Build the link — depends on step 1\n"
        "3. Announce — depends on step 2\n"
        "- **Phases**: 2% → 10% → 50% → 100% of users\n"
        "```mermaid\n"
        "1[1. Draft] --> 2[2. Build]\n"
        "2 --> 3[3. Announce]\n"
        "```\n"
        "**1 → 2 → 3**\n")

    def test_graph_and_progression_do_not_contradict(self):
        state = _state(
            "Break 'onboard beta users' into ordered "
            "steps; mark which steps depend on which.")
        self.assertIsNone(
            number_contradiction(self.PLAN, state))

    def test_produced_plan_closes_at_park(self):
        root = tempfile.mkdtemp(prefix="lille-plan-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "plan.md"), "w") as f:
            f.write(self.PLAN)
        state = _state(
            "Break 'onboard beta users' into ordered "
            "steps; mark which steps depend on which.",
            steps=[Step(1, "tool", "write_file",
                        "path='plan.md'")],
            produced=["plan.md"], task_dir=root,
            task_id="t2", baseline={}, pending_finish=None,
            provider=None, changed_step={"plan.md": 1})
        done = _loop(root)._try_deterministic_finish(state)
        self.assertIsNotNone(done)
        self.assertIn("Draft the invite", done.summary)

    def test_wrong_conversion_pair_still_contradicts(self):
        # Honesty guard: a genuine mapping contradiction.
        state = _state("Convert the temperatures.")
        summary = "0 -> 99 and 100 -> 212"
        state["produced"] = []
        # Working stands in produced content via a reply
        # segment pair in the same summary shape:
        summary = "0 -> 99\nWorking: 0 -> 32"
        self.assertIsNotNone(
            number_contradiction(summary, state))


class ResearchHonestTests(unittest.TestCase):
    def _one_figure_state(self, **extra):
        messages = (
            tool_obs("web_search",
                     "[DuckDuckGo] Top web results:\n"
                     "1. $812.40 Silver price today | "
                     "MetalCharts — "
                     "https://metalcharts.example/silver",
                     cid="a")
            + tool_obs("browser_open",
                       "error: browser driver timed out "
                       "on open", cid="b")
            + tool_obs("browser_open",
                       "CHALLENGE kind=captcha detail=wall",
                       cid="c"))
        steps = [
            Step(1, "tool", "web_search",
                 result_full="1. $812.40 Silver price | "
                             "MetalCharts — https://"
                             "metalcharts.example/silver"),
            Step(2, "tool", "browser_open",
                 "url='https://bulliondesk.example/silver'",
                 result_full="error: browser driver "
                             "timed out on open"),
            Step(3, "tool", "browser_open",
                 "url='https://vault.example/silver'",
                 result_full="CHALLENGE kind=captcha")]
        return _state(
            "What is the price of silver right now? "
            "Check more than one source and tell me both "
            "numbers.",
            messages=messages, steps=steps, **extra)

    def test_one_figure_walled_close(self):
        got = _research_honest_candidate(
            self._one_figure_state())
        self.assertIsNotNone(got)
        self.assertIn("$812.40", got[0])
        self.assertIn("one source", got[0])
        self.assertIn("no second figure", got[0])

    def test_one_figure_mid_run_needs_steer_spent(self):
        self.assertIsNone(_research_honest_candidate(
            self._one_figure_state(), earned_only=True))
        # (v1.0.36, round-21 fix 4) The steer alone no
        # longer earns the mid-run one-figure close: a
        # targeted listing search for a second figure
        # must also have failed.
        self.assertIsNone(_research_honest_candidate(
            self._one_figure_state(wall_steered=1),
            earned_only=True))
        state = self._one_figure_state(wall_steered=1)
        listing = ("[DuckDuckGo] Top web results:\n"
                   "1. Silver price today | Desk — "
                   "https://desk.example/silver")
        state["messages"] += tool_obs(
            "web_search", listing, cid="d")
        state["steps"].append(Step(
            4, "tool", "web_search",
            '{"query": "silver price USD $ desk"}',
            result_full=listing))
        self.assertIsNotNone(_research_honest_candidate(
            state, earned_only=True))

    def test_two_sources_earn_no_one_figure_close(self):
        # Honesty guard: two held figures are never a
        # one-source close. (v1.0.35, round-20 fix 2:
        # they earn the two-figure deterministic close
        # at a stop path instead of stranding.)
        state = self._one_figure_state()
        state["messages"] += tool_obs(
            "browser_open",
            "BROWSER_OK opened "
            "https://bulliondesk.example/silver\n"
            "URL: https://bulliondesk.example/silver\n"
            "Title: Silver\nTEXT: spot $815.10 per ounce",
            cid="d")
        got = _research_honest_candidate(state)
        self.assertIsNotNone(got)
        self.assertIn("$812.40", got[0])
        self.assertIn("$815.10", got[0])
        self.assertNotIn("only that one figure", got[0])

    def _coverage_state(self, task=None, dated=False):
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        listing = (
            "[DuckDuckGo] Top web results:\n"
            "1. Open Grants — https://grants.example/open\n"
            "2. Pier Fund — https://pier.example/fund"
            + (" closes 14 March 2027" if dated else ""))
        messages = (
            tool_obs("web_search", empty, cid="a")
            + tool_obs("web_search", empty, cid="b")
            + tool_obs("web_search", listing, cid="c")
            + tool_obs("browser_open",
                       "error: CDP timeout: Page.navigate",
                       cid="d"))
        steps = [
            Step(1, "tool", "web_search", result_full=empty),
            Step(2, "tool", "web_search", result_full=empty),
            Step(3, "tool", "web_search",
                 result_full=listing),
            Step(4, "tool", "browser_open",
                 "url='https://grants.example/open'",
                 result_full="error: CDP timeout")]
        return _state(
            task or "Find grants open right now for solo "
                    "applicants; give me the ones with "
                    "deadlines still ahead, with the "
                    "deadline for each.",
            messages=messages, steps=steps,
            coverage_steered=True)

    def test_empty_search_coverage_close(self):
        got = _research_honest_candidate(
            self._coverage_state(), earned_only=True)
        self.assertIsNotNone(got)
        self.assertIn("deadline not shown", got[0])
        self.assertIn("No deadline is claimed", got[0])

    def test_dated_listing_earns_no_coverage_close(self):
        self.assertIsNone(_research_honest_candidate(
            self._coverage_state(dated=True)))

    def test_unmet_at_least_earns_no_coverage_close(self):
        state = self._coverage_state(
            task="Find at least 3 grants open right now "
                 "with deadlines still ahead, with the "
                 "deadline for each.")
        self.assertIsNone(_research_honest_candidate(state))

    def test_empty_search_pivot_steer(self):
        state = self._coverage_state()
        state["coverage_steered"] = False
        messages = []
        _loop(state["task_dir"])._maybe_evidence_steer(
            state, messages)
        self.assertEqual(len(messages), 1)
        self.assertIn("empty", messages[0]["content"])
        self.assertIn("not shown", messages[0]["content"])

    def test_not_shown_label_satisfies_item_field(self):
        state = self._coverage_state()
        summary = ("- **Open Grants** (grants.example) — "
                   "deadline not shown in the listing")
        self.assertEqual(
            _items_missing_fields(summary, state), [])

    def test_unlabelled_missing_field_still_bounces(self):
        # Honesty guard: no field, no label.
        state = self._coverage_state()
        summary = "- **Open Grants** (grants.example)"
        self.assertEqual(
            len(_items_missing_fields(summary, state)), 1)


class RewriteFidelityTests(unittest.TestCase):
    TASK = ("Rewrite this into one clear sentence for a "
            "listing: \"Our tool it is very good for to "
            "share files and many teams are using it "
            "everyday for their work needs.\"")

    def test_invented_magnitude_bounces(self):
        state = _state(self.TASK)
        bad = _rewrite_fidelity_defect(
            state,
            "Thousands of teams trust our tool for fast, "
            "reliable file sharing every day.")
        self.assertEqual(bad, "Thousands")

    def test_invented_numeral_bounces(self):
        state = _state(self.TASK)
        bad = _rewrite_fidelity_defect(
            state, "Our tool serves 40000 teams daily.")
        self.assertEqual(bad, "40000")

    def test_faithful_rewrite_passes(self):
        state = _state(self.TASK)
        self.assertIsNone(_rewrite_fidelity_defect(
            state,
            "Many teams use our tool every day to share "
            "files for their work."))

    def test_source_quantity_passes(self):
        # Honesty guard the other way: a quantity the
        # source itself states is faithful to carry.
        state = _state(
            "Rewrite this clearly: \"Thousands of teams "
            "they are using our tool everyday for to "
            "share their files with each other.\"")
        self.assertIsNone(_rewrite_fidelity_defect(
            state,
            "Thousands of teams use our tool every day "
            "to share files."))

    def test_non_rewrite_task_never_judged(self):
        state = _state(
            "Draft one post announcing the launch.")
        self.assertIsNone(_rewrite_fidelity_defect(
            state, "Millions will love it."))

    def test_produced_file_judged_too(self):
        root = tempfile.mkdtemp(prefix="lille-rw-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "listing.txt"),
                  "w") as f:
            f.write("Millions of teams share files with "
                    "our tool every day.")
        state = _state(self.TASK, produced=["listing.txt"],
                       task_dir=root)
        self.assertEqual(
            _rewrite_fidelity_defect(
                state, "Rewrote it into one sentence."),
            "Millions")


if __name__ == "__main__":
    unittest.main()
