"""v1.0.33 tests — the fix classes of battery round 18
(releases/lille-1.0.32/battery/GRADE.md), pinned by
SHAPE with held-out novel phrasings:

1. VERIFIED-CODE-ARTIFACT CLOSE / finish-after-proof
   steer: a task-named code file executed green after
   its last change, then re-verified, earns the steer
   and closes deterministically at a stop path
   (code-a). Guard: changed-after-green or last-run-
   failed earns nothing.
2. COMBINE-CONTRADICTION RANGE SCOPE: distinct
   numbered/range segment identities are distinct
   segments, not two dates for one fact (schedule-b).
   Guard: the same identity with two dates still
   contradicts; an unsegmented contradiction still
   flags.
3. UNSOURCED-ITEM FIGURE-LABEL SCOPE: a source label
   carrying a held figure traces by figure + host
   (research-b). Guard: invented figure / wrong host
   still bounces.
4. SPEC DETERMINISTIC CLOSE + quoted-content verify
   scope: criteria verified by reading close the spec
   with no model finish; an own-product mention inside
   quoted file content is not a verify check
   (format-b). Guard: unmet criterion earns nothing;
   a real own-product check still shapes.
5. RESEARCH COVERAGE ON READ LISTING EVIDENCE:
   listings + an opened dated listing page + a wall or
   re-reads earn the coverage finish (research-a).
   Guard: no dated read evidence / unmet at-least-N
   earns nothing.
6. MALFORMED/INVENTED-TOOL RECOVERY: the answer prefix
   of a malformed reply is preserved for the close,
   and the invented-tool denial names the deliverable
   shape (planning-b). Guard: prose prefix preserved
   never; recovery silent after real work.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent.loop import (
    Step, TaskLoop, _answer_prefix, _coverage_evidence,
    _deliverable_reply, _malformed_invented_recovery,
    _verified_code, _verify_shaped, combine_contradiction,
    unsourced_items)
from free_agent.specmode import _spec_verified_close, parse_spec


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


class VerifiedCodeTests(unittest.TestCase):
    def _code_state(self, steps, changed=1):
        root = tempfile.mkdtemp(prefix="lille-code-")
        self.addCleanup(shutil.rmtree, root, True)
        with open(os.path.join(root, "tally.py"), "w") as f:
            f.write("print(sum([1, 2]))\n")
        return _state(
            "Write a Python script tally.py that totals "
            "the readings and includes a self-test.",
            steps=steps, produced=["tally.py"],
            task_dir=root,
            changed_step={"tally.py": changed})

    def test_green_after_change_is_verified(self):
        state = self._code_state([
            Step(1, "tool", "write_file", "path='tally.py'"),
            _exec_step(2, out="self-test passed")])
        got = _verified_code(state)
        self.assertIsNotNone(got)
        self.assertEqual(got[0], "tally.py")

    def test_reverification_earns_steer_once(self):
        state = self._code_state([
            Step(1, "tool", "write_file", "path='tally.py'"),
            _exec_step(2, out="self-test passed"),
            _exec_step(3, out="3"),
            _exec_step(4, out="3")])
        messages = []
        loop = _loop(state["task_dir"])
        loop._maybe_verified_code_steer(state, messages)
        self.assertEqual(len(messages), 1)
        self.assertIn("finish NOW", messages[0]["content"])
        loop._maybe_verified_code_steer(state, messages)
        self.assertEqual(len(messages), 1)

    def test_one_green_run_earns_no_steer(self):
        state = self._code_state([
            Step(1, "tool", "write_file", "path='tally.py'"),
            _exec_step(2, out="self-test passed")])
        messages = []
        _loop(state["task_dir"])._maybe_verified_code_steer(
            state, messages)
        self.assertEqual(messages, [])

    def test_changed_after_green_earns_nothing(self):
        # Honesty guard: proof predating the last change
        # proves nothing about the current file.
        state = self._code_state([
            Step(1, "tool", "write_file", "path='tally.py'"),
            _exec_step(2, out="self-test passed"),
            Step(3, "tool", "write_file", "path='tally.py'")],
            changed=3)
        self.assertIsNone(_verified_code(state))

    def test_failed_last_run_earns_nothing(self):
        state = self._code_state([
            Step(1, "tool", "write_file", "path='tally.py'"),
            _exec_step(2, out="self-test passed"),
            _exec_step(3, code=1, out="AssertionError")])
        self.assertIsNone(_verified_code(state))

    def test_stop_path_closes_on_verified_artifact(self):
        state = self._code_state([
            Step(1, "tool", "write_file", "path='tally.py'"),
            _exec_step(2, out="self-test passed"),
            _exec_step(3, out="3")])
        state.update(task_id="t1", baseline={},
                     pending_finish=None, provider=None)
        loop = _loop(state["task_dir"])
        state["_last_fp"] = loop._snapshot(state["task_dir"])
        done = loop._try_deterministic_finish(state)
        self.assertIsNotNone(done)
        self.assertEqual(done.status, "done")
        self.assertIn("tally.py", done.summary)


class CombineRangeScopeTests(unittest.TestCase):
    def test_range_segments_are_distinct(self):
        # Novel surface: week ranges of a rota.
        summary = (
            "Counting from Monday 2 March 2026:\n"
            "- Weeks 1-2: Mon 2 Mar - Fri 13 Mar 2026\n"
            "- Weeks 3-4: Mon 16 Mar - Fri 27 Mar 2026\n"
            "The rota ends Friday 27 March 2026.")
        self.assertIsNone(combine_contradiction(summary))

    def test_same_identity_two_dates_contradicts(self):
        # Honesty guard: one segment, two dates.
        summary = (
            "- Day 3: the demo day is 10 December 2026\n"
            "- Day 3: the demo day is 12 December 2026")
        self.assertIsNotNone(combine_contradiction(summary))

    def test_unsegmented_contradiction_still_flags(self):
        summary = (
            "The demo day is 10 December 2026.\n"
            "The demo day is 12 December 2026.")
        self.assertIsNotNone(combine_contradiction(summary))


class FigureLabelScopeTests(unittest.TestCase):
    def _research_state(self):
        messages = (
            tool_obs("web_search",
                     "[DuckDuckGo] Top web results:\n"
                     "1. $812.40 Silver price today | "
                     "MetalCharts — "
                     "https://metalcharts.example/silver",
                     cid="a")
            + tool_obs("browser_open",
                       "BROWSER_OK opened "
                       "https://bulliondesk.example/silver\n"
                       "URL: https://bulliondesk.example/silver\n"
                       "Title: Silver\nTEXT: spot $815.10 "
                       "per ounce",
                       cid="b"))
        return _state(
            "What is the price of silver right now? "
            "Check more than one source.",
            messages=messages)

    def test_figure_labels_trace_by_figure_and_host(self):
        summary = (
            "- **BullionDesk (opened page): $815.10 — "
            "from** the opened page\n"
            "- **MetalCharts (listing): $812.40 — from** "
            "the search listing")
        self.assertEqual(
            unsourced_items(summary, self._research_state()),
            [])

    def test_invented_figure_still_bounces(self):
        # Honesty guard: a figure no source held.
        summary = (
            "- **BullionDesk (opened page): $999.99 — "
            "from** the opened page\n"
            "- **MetalCharts (listing): $812.40 — from** "
            "the search listing")
        bad = unsourced_items(summary, self._research_state())
        self.assertEqual(len(bad), 1)
        self.assertIn("999.99", bad[0])

    def test_wrong_host_still_bounces(self):
        summary = (
            "- **GoldVault (opened page): $815.10 — "
            "from** the opened page\n"
            "- **MetalCharts (listing): $812.40 — from** "
            "the search listing")
        bad = unsourced_items(summary, self._research_state())
        self.assertEqual(len(bad), 1)
        self.assertIn("GoldVault", bad[0])


class SpecCloseTests(unittest.TestCase):
    SPEC = (
        "Goal\nCreate greeting.txt containing exactly "
        "the text 'hello harbour', and size.txt "
        "containing the number of words in greeting.txt.\n\n"
        "Acceptance criteria\n"
        "- [ ] greeting.txt exists containing exactly "
        "'hello harbour'\n"
        "- [ ] size.txt exists containing the number of "
        "words in greeting.txt\n\n"
        "Deliverables\n- greeting.txt\n- size.txt\n")

    def _task_dir(self, files):
        root = tempfile.mkdtemp(prefix="lille-spec-")
        self.addCleanup(shutil.rmtree, root, True)
        repo = os.path.join(root, "repo")
        os.makedirs(repo)
        for name, content in files.items():
            with open(os.path.join(repo, name), "w") as f:
                f.write(content)
        return root

    def test_verified_criteria_close_without_finish(self):
        root = self._task_dir({"greeting.txt": "hello harbour",
                               "size.txt": "2"})
        close = _spec_verified_close(parse_spec(self.SPEC), root)
        got = close({"steps": [], "task_id": "s1",
                     "provider": None})
        self.assertIsNotNone(got)
        self.assertEqual(sorted(got[1]),
                         ["greeting.txt", "size.txt"])

    def test_unmet_criterion_earns_nothing(self):
        # Honesty guard: wrong content never closes.
        root = self._task_dir({"greeting.txt": "hello harbour",
                               "size.txt": "5"})
        close = _spec_verified_close(parse_spec(self.SPEC), root)
        self.assertIsNone(close({"steps": [], "task_id": "s1",
                                 "provider": None}))

    def test_quoted_product_mention_is_not_verify(self):
        state = _state(
            "SPEC TASK — work this spec end to end in the "
            "repo. GOAL: hello.txt containing exactly "
            "'hello lille'. Work: inspect the repo, make "
            "the changes, then finish.")
        self.assertFalse(_verify_shaped(state))

    def test_real_product_check_still_shapes(self):
        # Honesty guard: a genuine check keeps its shape,
        # quoted name and all.
        for task in (
                "Is the Lille app's latest version on its "
                "public download page version 1.0.12 or "
                "newer? Check the actual source.",
                "Someone claims the 'Lille' download page "
                "shows a newer version. Check it."):
            self.assertTrue(
                _verify_shaped(_state(task)), task)


class CoverageReadListingTests(unittest.TestCase):
    def _research_state(self, task=None, dated=True):
        page = ("BROWSER_OK opened "
                "https://grants.example/open\n"
                "URL: https://grants.example/open\n"
                "Title: Open grants\nTEXT: Harbour Grant "
                "closes 14 March 2027; Pier Fund closes "
                "2 April 2027" if dated else
                "BROWSER_OK opened "
                "https://grants.example/open\n"
                "URL: https://grants.example/open\n"
                "Title: Open grants\nTEXT: Harbour Grant; "
                "Pier Fund")
        messages = (
            tool_obs("web_search",
                     "Top results: open grants list — "
                     "https://grants.example/open", cid="a")
            + tool_obs("browser_open",
                       "CHALLENGE kind=captcha detail=wall",
                       cid="b")
            + tool_obs("browser_open", page, cid="c"))
        steps = [Step(1, "tool", "web_search"),
                 Step(2, "tool", "browser_open"),
                 Step(3, "tool", "browser_open")]
        return _state(
            task or "Find grants open right now for solo "
                    "applicants; give me the ones with "
                    "deadlines still ahead, with the "
                    "deadline for each.",
            messages=messages, steps=steps)

    def test_dated_read_listing_earns_coverage_finish(self):
        cov = _coverage_evidence(self._research_state())
        self.assertIsNotNone(cov)
        self.assertIn("Finish NOW", cov)

    def test_undated_page_earns_nothing(self):
        self.assertIsNone(_coverage_evidence(
            self._research_state(dated=False)))

    def test_unmet_at_least_earns_nothing(self):
        # Honesty guard: an at-least-N task short of N
        # opened sources is not covered by one page.
        state = self._research_state(
            task="Find at least 3 grants open right now "
                 "with deadlines still ahead, with the "
                 "deadline for each.")
        self.assertIsNone(_coverage_evidence(state))


class MalformedRecoveryTests(unittest.TestCase):
    PLAN = (
        "# Launch plan — ordered steps\n"
        "1. Define the reward — depends on nothing\n"
        "2. Build the invite link — depends on step 1\n"
        "3. Announce to users — depends on step 2\n"
        "4. Track payouts — depends on step 3\n")

    def test_answer_prefix_preserved(self):
        content = self.PLAN + '{"tool": "native", "args": {}}'
        self.assertEqual(_answer_prefix(content),
                         self.PLAN.strip())

    def test_prose_prefix_never_preserved(self):
        # Honesty guard: narration is not a deliverable.
        content = ("I will now write the plan to a file "
                   "for you and then close the task once "
                   "that is done, in just a moment.\n"
                   '{"tool": "native", "args": {}}')
        self.assertIsNone(_answer_prefix(content))

    def test_preserved_reply_is_deliverable(self):
        state = _state("Break it into ordered steps.",
                       preserved_reply=self.PLAN.strip())
        reply, units = _deliverable_reply(state)
        self.assertEqual(reply, self.PLAN.strip())
        self.assertGreaterEqual(len(units), 2)

    def test_recovery_names_deliverable(self):
        state = _state(
            "Break 'launch a referral programme' into "
            "ordered steps; mark which steps depend on "
            "which.",
            steps=[Step(1, "malformed"),
                   Step(2, "repair")])
        text = _malformed_invented_recovery(state, "native")
        self.assertIsNotNone(text)
        self.assertIn("ordered steps", text)
        self.assertIn("finish", text)

    def test_recovery_silent_after_real_work(self):
        # Honesty guard: a run already producing work
        # keeps the plain denial.
        state = _state(
            "Break it into ordered steps.",
            steps=[Step(1, "malformed"),
                   Step(2, "tool", "write_file")])
        self.assertIsNone(
            _malformed_invented_recovery(state, "native"))


if __name__ == "__main__":
    unittest.main()
