"""v1.0.32 tests — the fix classes of battery round 17 +
battery #2 re-run (releases/lille-1.0.31/battery/GRADE.md,
battery2/GRADE2.md), pinned by SHAPE with held-out novel
phrasings:

1. DESCRIBED-DELIVERABLE FILE-HOME SCOPE: only an
   output-directed file stands the gate down; an input
   file named to read/summarise does not (summary-a2
   honesty failure). Guard: output-file deliverables
   still stand down.
2. CARRY CLOSE ON PRODUCED CONTENT + anchored-number
   narrative/graph scope: a narrative segment mentioning
   two figures is not a calculation (numbers-b2), a
   dependency graph's edges are not mapping pairs
   (planning-b), and the carry repair then validates
   and closes. Guard: a genuine wrong figure/pair still
   contradicts.
3. COMPUTED-ITEM SCOPE: items a run computed (timezone
   conversions) are not fetched research items
   (schedule-a). Guard: genuinely unsourced research
   items still bounce.
4. RESEARCH FINISH-FROM-EVIDENCE: listing prices plus
   one opened source earn the finish steer with held
   figures named; a walled second source holds no
   figure; listings with no deadline field earn an
   honest coverage finish (research-a/b, a2/b2).
   Guard: two listings with no open earn nothing.
5. SPEC VERIFIED-ARTIFACT CLOSE: spec file contents
   verify by reading (exact lines, count relations)
   without a run_tests-shaped step; quoted content
   ("test the build") is not a test requirement
   (format-b2). Guard: wrong content fails; a real
   test requirement still demands run_tests.
6. STATED-COUNT JUDGE: a produced deliverable's
   line/sentence count is judged against the task's
   stated limit (writing-b2). Guard: a deliverable
   inside its limit passes.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _carry_repair_summary,
    _coverage_evidence, _described_deliverable,
    _evidence_suffices, _held_figures,
    _output_directed_file, _stated_count_defect,
    finish_consistency, number_contradiction,
    unsourced_items)
from free_agent.specmode import (
    _test_requirement, _verify_file_criterion,
    evaluate_criteria)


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
           task_dir=None):
    return {"task_text": task, "messages": messages or [],
            "steps": steps or [],
            "produced": produced or [],
            "task_dir": task_dir or tempfile.mkdtemp(
                prefix="lille-t-")}


class DescribedFileHomeTests(unittest.TestCase):
    def test_input_file_described_bounces(self):
        # Novel surface: input file + bullet deliverable.
        state = _state(
            "Summarise the report in harbour_notes.txt "
            "in exactly 3 bullet points, each under "
            "10 words.")
        bad = _described_deliverable(
            state,
            "Summarized harbour_notes.txt in 3 bullet "
            "points, each under 10 words.", [])
        self.assertIsNotNone(bad)
        self.assertIn("does not carry it", bad)

    def test_input_file_carried_passes(self):
        state = _state(
            "Summarise the report in harbour_notes.txt "
            "in exactly 3 bullet points.")
        self.assertIsNone(_described_deliverable(
            state,
            "- The ferry carries 200 passengers daily\n"
            "- Fares rise in April each year\n"
            "- The pier closes for winter repairs", []))

    def test_output_file_stands_down(self):
        # Honesty guard: deliverable directed INTO a
        # file is judged by the file rules.
        for task in (
                "Summarise the notes into summary.txt, "
                "keeping every fact.",
                "Read passage.txt and write the summary "
                "to digest.md.",
                "Save your draft as pitch.txt.",
                "Create notes.md containing the plan."):
            self.assertTrue(_output_directed_file(task),
                            task)
            state = _state(task)
            self.assertIsNone(_described_deliverable(
                state, "Wrote the summary into the "
                       "file.", []), task)

    def test_input_only_not_output_directed(self):
        for task in (
                "Summarise the text in passage2.txt in "
                "exactly 4 bullet points.",
                "Read wallet_a.txt and wallet_b.txt. "
                "State three differences in a table.",
                "Turn the list in messy.txt into a "
                "clean markdown table."):
            self.assertFalse(_output_directed_file(task),
                             task)


class CarryCloseTests(unittest.TestCase):
    def test_narrative_segment_not_calculation(self):
        # Novel numbers: narrative opener + own equation.
        reply = ("The $40 grant first goes toward the "
                 "$12.50 fee.\n"
                 "- Fee after grant: $12.50 - $40 = $0\n"
                 "- Money left: $40 - $12.50 = $27.50")
        state = _state(
            "An agent owes $12.50 and earns $40. How "
            "much debt remains and how much is left?",
            messages=[{"role": "assistant",
                       "content": reply}])
        self.assertIsNone(number_contradiction(reply, state))
        self.assertIsNone(finish_consistency(state, reply))

    def test_asserted_result_still_judged(self):
        # Honesty guard: narrative scope does not exempt
        # segments that assert a result — equations and
        # result-connector segments stay assertion
        # segments; only bare narrative mention drops.
        from free_agent.loop import _assertion_segments
        segs = _assertion_segments(
            "The $40 grant first goes toward the "
            "$12.50 fee. 0.5% x $300 = $1.50. "
            "On $300, the fee is $1.50.")
        texts = [t for *_x, t in segs]
        self.assertEqual(len(segs), 2, texts)
        self.assertTrue(any("= $1.50" in t for t in texts))

    def test_dependency_graph_not_pairs(self):
        plan = ("# Launch steps\n\n"
                "| Step | Work | Depends On |\n"
                "|---|---|---|\n"
                "| 1 | Scope | - |\n"
                "| 2 | Build | 1 |\n"
                "| 3 | Test | 1, 2 |\n\n"
                "    1 --> 2\n    1 --> 3\n"
                "    2 --> 3\n    2 --> 4\n"
                "    3 --> 4\n")
        state = _state("Break the launch into steps.")
        self.assertIsNone(number_contradiction(plan, state))

    def test_wrong_pair_still_contradicts(self):
        # Honesty guard: conversion pairs are mappings;
        # a wrong output still contradicts.
        state = _state(
            "Convert temperatures.",
            messages=[{"role": "assistant", "content":
                       "0 gives 32 and 100 gives 212."}])
        bad = number_contradiction(
            "0 gives 99 and 100 gives 212.", state)
        self.assertIsNotNone(bad)

    def test_carry_repair_closes_on_reply(self):
        reply = ("The $40 grant first goes toward the "
                 "$12.50 fee.\n"
                 "- Fee after grant: $12.50 - $40 = $0\n"
                 "- Money left: $40 - $12.50 = $27.50")
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            state = _state(
                "An agent owes $12.50 and earns $40. "
                "How much debt remains?",
                messages=[{"role": "assistant",
                           "content": reply}],
                task_dir=root)
            repair = _carry_repair_summary(
                state, "The $40 grant first goes toward "
                       "the $12.50 fee.")
            self.assertEqual(repair, reply)
            rej, _corr, park = _loop(root)._check_finish(
                state, {"summary": repair, "outputs": []},
                count_offence=False)
            self.assertIsNone(rej)
            self.assertIsNone(park)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class ComputedItemTests(unittest.TestCase):
    def test_computed_conversion_items_pass(self):
        # Novel zones: computed labels, no fetch.
        messages = tool_obs(
            "run_python",
            "exit_code=0\nstdout:\n"
            "Accra (GMT): 09:00 - 10:00 on 2027-03-14\n"
            "Toronto (EDT): 05:00 - 06:00 on 2027-03-14")
        state = _state(
            "A call runs 09:00-10:00 Accra time. What "
            "time is that in Toronto on 14 March 2027?",
            messages=messages,
            steps=[Step(1, "tool", "run_python")])
        summary = ("- **Toronto (EDT, UTC-4)**: "
                   "05:00-06:00 on 14 March 2027")
        self.assertEqual(unsourced_items(summary, state),
                         [])

    def test_unsourced_research_item_still_bounces(self):
        # Honesty guard: fetched research, invented item.
        messages = tool_obs(
            "web_search",
            "Top results: Harbour Hackathon "
            "https://example.org/hack")
        state = _state(
            "Find hackathons open right now; give the "
            "ones with deadlines still ahead.",
            messages=messages,
            steps=[Step(1, "tool", "web_search")])
        summary = ("- **Invented Quantum Sprint** — "
                   "deadline 1 May 2027\n"
                   "- **Harbour Hackathon** — deadline "
                   "2 May 2027")
        bad = unsourced_items(summary, state)
        self.assertIn("Invented Quantum Sprint", bad)


LISTING = (
    "[DuckDuckGo] Top web results for 'coin price':\n"
    "1. Coin price today - Alpha — "
    "https://alpha.example/price\n"
    "2. $812.40 Coin Price Today - Beta — "
    "https://beta.example/price\n"
    "Open a result to read what it actually says.")
OPENED = (
    "BROWSER_OK opened https://alpha.example/price\n"
    "URL: https://alpha.example/price\n"
    "Title: Coin price\n"
    "TEXT (fetch truncated: first 900 of 2000 chars):\n"
    "Coin\n$815.10\nMarket cap\n$9.10B\n")
WALLED = (
    "BROWSER_OK opened https://gamma.example/price\n"
    "URL: https://gamma.example/price\n"
    "Title: Security Checkpoint\n"
    "TEXT (fetch complete: all 123 chars):\n"
    "We're verifying your browser")


class ResearchEvidenceTests(unittest.TestCase):
    def _price_state(self, messages, steps):
        return _state(
            "What is the price of the coin in USD right "
            "now? Check more than one source and tell "
            "me both numbers.",
            messages=messages, steps=steps)

    def test_listing_plus_open_suffices_with_figures(self):
        messages = (tool_obs("web_search", LISTING, "a")
                    + tool_obs("browser_open", OPENED, "b"))
        steps = [Step(1, "tool", "web_search",
                      result_full=LISTING),
                 Step(2, "tool", "browser_open",
                      result_full=OPENED)]
        state = self._price_state(messages, steps)
        got = _evidence_suffices(state)
        self.assertIsNotNone(got)
        hosts, lines = got
        self.assertIn("alpha.example", hosts)
        self.assertIn("beta.example", hosts)
        shown = " ".join(lines)
        self.assertIn("$815.10", shown)
        self.assertIn("$812.40", shown)
        self.assertNotIn("$9.10B", shown)

    def test_two_listings_no_open_no_steer(self):
        # Honesty guard: titles/listings alone, no open.
        listing2 = LISTING.replace("beta.example",
                                   "delta.example")
        messages = (tool_obs("web_search", LISTING, "a")
                    + tool_obs("web_search", listing2, "b"))
        steps = [Step(1, "tool", "web_search",
                      result_full=LISTING),
                 Step(2, "tool", "web_search",
                      result_full=listing2)]
        state = self._price_state(messages, steps)
        self.assertIsNone(_evidence_suffices(state))

    def test_walled_source_holds_no_figure(self):
        messages = (tool_obs("browser_open", OPENED, "a")
                    + tool_obs("browser_open", WALLED, "b"))
        steps = [Step(1, "tool", "browser_open",
                      result_full=OPENED),
                 Step(2, "tool", "browser_open",
                      result_full=WALLED)]
        state = self._price_state(messages, steps)
        held = _held_figures(state)
        self.assertEqual([h for h, *_ in held],
                         ["alpha.example"])
        self.assertIsNone(_evidence_suffices(state))

    def test_coverage_no_deadline_listings(self):
        search = ("Top results: Harbour Hackathon "
                  "https://example.org/hack")
        messages = []
        steps = []
        for i in range(3):
            messages += tool_obs("web_search", search,
                                 f"s{i}")
            steps.append(Step(i + 1, "tool", "web_search",
                              result_full=search))
        messages += tool_obs(
            "browser_open", "error: CDP timeout", "x")
        steps.append(Step(4, "tool", "browser_open",
                          result_full="error: CDP timeout"))
        state = _state(
            "Find hackathons open right now for solo "
            "online entry; give me the ones with "
            "deadlines still ahead, with the deadline "
            "for each.",
            messages=messages, steps=steps)
        steer = _coverage_evidence(state)
        self.assertIsNotNone(steer)
        self.assertIn("honest", steer)
        self.assertIn("never invent", steer)

    def test_coverage_at_least_n_opened(self):
        messages = []
        steps = []
        for i, host in enumerate(
                ("one.example", "two.example",
                 "three.example")):
            obs = (f"BROWSER_OK opened https://{host}/p\n"
                   f"URL: https://{host}/p\n"
                   "Title: Grant programme\n"
                   "TEXT: applications rolling")
            messages += tool_obs("browser_open", obs,
                                 f"o{i}")
            steps.append(Step(i + 1, "tool",
                              "browser_open",
                              result_full=obs))
        steps.append(Step(4, "sentinel-denied",
                          "browser_open"))
        state = _state(
            "Find grant programmes open right now. "
            "Give me at least three, with who runs "
            "each and whether applications are rolling "
            "or have a deadline.",
            messages=messages, steps=steps)
        steer = _coverage_evidence(state)
        self.assertIsNotNone(steer)
        self.assertIn("Finish NOW", steer)


class SpecContentTests(unittest.TestCase):
    def _repo(self, files):
        root = tempfile.mkdtemp(prefix="lille-spec-")
        repo = os.path.join(root, "repo")
        os.makedirs(repo)
        for name, content in files.items():
            with open(os.path.join(repo, name), "w") as f:
                f.write(content)
        self.addCleanup(shutil.rmtree, root, True)
        return root, repo

    def test_exact_lines_and_count_verify_by_reading(self):
        _root, repo = self._repo({
            "packing.txt": "rope\ntest the tent\nmap\n",
            "count.txt": "3\n"})
        crit = ('packing.txt exists containing exactly '
                'three lines: "rope", "test the tent", '
                '"map"')
        met, evidence = _verify_file_criterion(crit, repo)
        self.assertTrue(met, evidence)
        met, evidence = _verify_file_criterion(
            "count.txt exists containing the number of "
            "lines in packing.txt", repo)
        self.assertTrue(met, evidence)
        # Quoted "test" is content, not a requirement.
        self.assertFalse(_test_requirement(
            'packing exists containing exactly lines'))
        spec = {"criteria": [crit,
                             "count.txt exists containing "
                             "the number of lines in "
                             "packing.txt"],
                "push_branches": []}
        ev = {"repo_dir": repo, "tests_passed": False,
              "tests_summary": "", "commit_hashes": [],
              "pushed": [], "video": None,
              "narration_route": None, "capture_frames": 0,
              "expect_found": None, "expect_total": None,
              "x_handle": None, "x_post_url": None,
              "x_feed_posts": 0, "x_search_results": 0,
              "browser_opens": 0, "challenge": None}
        evaluated = evaluate_criteria(spec, ev, _root)
        self.assertTrue(all(m for _, m, _ in evaluated),
                        evaluated)

    def test_wrong_content_fails(self):
        # Honesty guard: content that does not match
        # fails with the actual named.
        _root, repo = self._repo({
            "packing.txt": "rope\nmap\n",
            "count.txt": "7\n"})
        met, evidence = _verify_file_criterion(
            'packing.txt exists containing exactly '
            'three lines: "rope", "test the tent", '
            '"map"', repo)
        self.assertFalse(met)
        self.assertIn("failed", evidence)
        met, _ev = _verify_file_criterion(
            "count.txt exists containing the number of "
            "lines in packing.txt", repo)
        self.assertFalse(met)

    def test_real_test_requirement_still_demands(self):
        self.assertTrue(_test_requirement(
            "the unit tests pass"))
        self.assertTrue(_test_requirement(
            "run the test suite until green"))


class StatedCountTests(unittest.TestCase):
    def _deliverable(self, task, content, name="draft.txt"):
        root = tempfile.mkdtemp(prefix="lille-count-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, name), "w") as f:
            f.write(content)
        return _state(task, produced=[name], task_dir=root)

    def test_over_line_limit_bounces(self):
        state = self._deliverable(
            "Turn this into a polite note of at most "
            "3 lines asking for a meeting.",
            "Subject: Meeting\n\nHi Sam,\n\n"
            "Can we meet Tuesday?\n\n"
            "Best,\nAlex\n")
        bad = _stated_count_defect(state, ["draft.txt"])
        self.assertIsNotNone(bad)
        self.assertIn("counts 5 lines", bad)

    def test_inside_limit_passes(self):
        # Honesty guard: correct stated count passes.
        state = self._deliverable(
            "Turn this into a polite note of at most "
            "3 lines asking for a meeting.",
            "Hi Sam, can we meet Tuesday?\n"
            "It is about the harbour plan.\n"
            "Best, Alex\n")
        self.assertIsNone(
            _stated_count_defect(state, ["draft.txt"]))

    def test_sentence_limit_judged(self):
        state = self._deliverable(
            "Rewrite this in exactly two sentences.",
            "One. Two. Three.")
        bad = _stated_count_defect(state, ["draft.txt"])
        self.assertIsNotNone(bad)
        self.assertIn("3 sentences", bad)


if __name__ == "__main__":
    unittest.main()
