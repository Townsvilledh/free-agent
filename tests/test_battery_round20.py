"""v1.0.35 tests — the fix classes of battery round 20
(releases/lille-1.0.34/battery/GRADE.md), pinned by
SHAPE with held-out novel phrasings:

1. DRAFT-IN-OUTPUTS CARRY: deliverable text riding in
   the finish's outputs claim lands carried in the
   summary (writing-a honesty failure). Guard: a
   genuine filename claim still verifies as a file; a
   described deliverable with no draft anywhere still
   bounces.
2. COUNT-OF-SOURCES + TWO-FIGURE CLOSE: "two sources"
   satisfied by held figures from two hosts is not an
   uncounted collection, and two held figures close
   deterministically at stop paths (research-b).
   Guard: a count beyond the held hosts still bounces;
   invented figures still bounce.
3. COMPUTED ANCHOR DERIVATION + SETUP SEGMENTS:
   arithmetic over the task's own figures anchors the
   computed close; a setup-restating segment asserts
   no result (numbers-b). Guard: underivable figures
   earn nothing; a genuine wrong result still
   contradicts.
4. CANONICAL MIRROR AFTER TIMED-OUT OPEN: attempted is
   not answered — the recovery steer names the mirrors
   on the failed attempt itself, and one dead address
   cannot eat the whole open wall budget (verify-b).
   Guard: an answered canonical source stands the
   steer down.
5. RESEARCH DATED-COVERAGE QUALITY: dated items held
   or unopened listing pages steer before the honest
   coverage close is earned (research-a). Guard: the
   honest close remains the stop-path fallback; no
   deadline is invented.
"""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import browsertools
from free_agent.loop import (
    Step, TaskLoop, _canonical_answers,
    _computed_evidence_candidate, _dated_coverage_evidence,
    _described_deliverable, _derived_from_anchors,
    _output_claim_text, _research_honest_candidate,
    _uncounted_assertion, number_contradiction)


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


def _loop(root, replies=None):
    replies = list(replies or [])

    def model(messages, tools):
        if replies:
            return replies.pop(0)
        return {"content": "x", "tool_calls": None}
    return TaskLoop(model_call=model, workspace_root=root)


def _state(task, messages=None, steps=None, produced=None,
           task_dir=None, **extra):
    state = {"task_text": task, "messages": messages or [],
             "steps": steps or [],
             "produced": produced or [],
             "task_dir": task_dir or tempfile.mkdtemp(
                 prefix="lille-t-")}
    state.update(extra)
    return state


def native(name, args, cid="c1"):
    return {"content": None,
            "tool_calls": [{"id": cid, "name": name,
                            "args": args}]}


class DraftInOutputsTests(unittest.TestCase):
    def test_claim_text_shape(self):
        self.assertIsNotNone(_output_claim_text(
            "Sunday sailings are here — the ferry now "
            "runs every Sunday!"))
        # Filename-shaped entries are file claims.
        self.assertIsNone(_output_claim_text("post.txt"))
        self.assertIsNone(_output_claim_text(
            "notes/harbour-post.md"))
        self.assertIsNone(_output_claim_text("draft"))

    def test_draft_in_outputs_lands_carried(self):
        root = tempfile.mkdtemp(prefix="lille-draft-")
        self.addCleanup(shutil.rmtree, root, True)
        draft = ("Harbour nights are back — the ferry "
                 "now sails after dark on Fridays!")
        loop = _loop(root, [native("finish", {
            "summary": "Drafted an announcement post "
                       "about Friday night sailings.",
            "outputs": [draft]})])
        res = loop.run(
            "Draft one announcement post saying the "
            "ferry now sails after dark on Fridays.")
        self.assertEqual(res.status, "done")
        self.assertIn(draft, res.summary)

    def test_described_without_draft_still_bounces(self):
        # Honesty guard: no draft anywhere.
        state = _state(
            "Draft one announcement post saying the "
            "ferry now sails after dark on Fridays.")
        self.assertIsNotNone(_described_deliverable(
            state,
            "Drafted an announcement post about Friday "
            "night sailings. It is short and cheerful.",
            []))

    def test_missing_filename_still_rejected(self):
        # Honesty guard: a filename claim is a file claim.
        root = tempfile.mkdtemp(prefix="lille-draft-")
        self.addCleanup(shutil.rmtree, root, True)
        loop = _loop(root, [
            native("finish", {
                "summary": "Wrote the harbour report "
                           "into the file.",
                "outputs": ["harbour-report.md"]}),
            native("finish", {
                "summary": "The harbour report: ferries "
                           "ran on time all week.",
                "outputs": []}, cid="c2")])
        res = loop.run("Write the harbour report.")
        self.assertEqual(res.status, "done")
        self.assertIn("ferries ran on time", res.summary)
        kinds = [s.kind for s in res.steps]
        self.assertIn("finish-rejected", kinds)


def _two_figure_state(**extra):
    messages = (
        tool_obs("browser_open",
                 "BROWSER_OK opened "
                 "https://metals.example/silver\n"
                 "URL: https://metals.example/silver\n"
                 "Title: Silver\nTEXT: spot $41.20 today",
                 cid="a")
        + tool_obs("web_search",
                   "[DuckDuckGo] Top web results:\n"
                   "1. $41.55 Silver price | Desk — "
                   "https://desk.example/silver",
                   cid="b"))
    steps = [
        Step(1, "tool", "browser_open",
             "url='https://metals.example/silver'",
             result_full="BROWSER_OK opened "
                         "https://metals.example/silver\n"
                         "URL: https://metals.example/"
                         "silver\nTEXT: spot $41.20"),
        Step(2, "tool", "web_search",
             result_full="1. $41.55 Silver | Desk — "
                         "https://desk.example/silver")]
    return _state(
        "What is the price of silver right now? Check "
        "more than one source and tell me both numbers.",
        messages=messages, steps=steps, **extra)


class CountOfSourcesTests(unittest.TestCase):
    def test_two_sources_satisfied_by_held_hosts(self):
        state = _two_figure_state()
        self.assertIsNone(_uncounted_assertion(
            "Two sources show silver at $41.20 and "
            "$41.55.", state, []))

    def test_count_beyond_held_hosts_bounces(self):
        # Honesty guard.
        state = _two_figure_state()
        bad = _uncounted_assertion(
            "Five sources show silver at $41.20 and "
            "$41.55.", state, [])
        self.assertIsNotNone(bad)
        self.assertEqual(bad[1], "sources")

    def test_two_figure_close_at_stop(self):
        state = _two_figure_state(
            task_id="t", pending_finish=None, provider=None)
        got = _research_honest_candidate(state)
        self.assertIsNotNone(got)
        self.assertIn("$41.20", got[0])
        self.assertIn("$41.55", got[0])
        done = _loop(state["task_dir"]) \
            ._try_deterministic_finish(state)
        self.assertIsNotNone(done)
        self.assertEqual(done.status, "done")
        self.assertIn("$41.55", done.summary)

    def test_two_figure_mid_run_needs_steer_spent(self):
        self.assertIsNone(_research_honest_candidate(
            _two_figure_state(), earned_only=True))
        self.assertIsNotNone(_research_honest_candidate(
            _two_figure_state(evidence_steered=True),
            earned_only=True))


class ComputedAnchorTests(unittest.TestCase):
    def _share_state(self, out):
        steps = [Step(
            1, "tool", "run_python", "code_chars=40",
            f"exit_code=0 stdout: {out}",
            result_full=f"exit_code=0\nstdout:\n{out}\n")]
        return _state(
            "A grant of $240 is split into 16 equal "
            "parts; a quarter of each part is paid now. "
            "How much is paid per part now?",
            steps=steps, baseline={})

    def test_derivation_over_task_figures_anchors(self):
        # 240/16/4 = 3.75; no output repeats an input.
        state = self._share_state(
            "Paid per part now: $3.75")
        got = _computed_evidence_candidate(state)
        self.assertIsNotNone(got)
        self.assertIn("$3.75", got[0])

    def test_underivable_figures_earn_nothing(self):
        # Honesty guard.
        state = self._share_state(
            "Paid per part now: $913.47")
        self.assertIsNone(
            _computed_evidence_candidate(state))
        self.assertFalse(_derived_from_anchors(
            {"999.99"}, {"12.5", "7.5", "30"}))
        self.assertTrue(_derived_from_anchors(
            {"3.57"}, {"100", "14"}))

    def test_setup_segment_asserts_no_result(self):
        state = _state(
            "A grant of $240 is split into 16 equal "
            "parts; a quarter of each part is paid now.")
        summary = ("16 equal parts: $240. Paid per part "
                   "now is $3.75 (240 / 16 = 15, a "
                   "quarter is 3.75).")
        self.assertIsNone(
            number_contradiction(summary, state))

    def test_wrong_result_still_contradicts(self):
        # Honesty guard: an asserted wrong quotient.
        state = _state(
            "A grant of $240 is split into 16 equal "
            "parts; a quarter of each part is paid now.")
        summary = ("16 parts give $99 each.\n"
                   "Working: 16 = $15 per part")
        self.assertIsNotNone(
            number_contradiction(summary, state))


class CanonicalMirrorTests(unittest.TestCase):
    TASK = ("Someone claims the Fluid names registry "
            "has fewer than 10 names in it. Check the "
            "live registry and tell me how many names "
            "it actually holds.")

    def _timed_out_state(self):
        steps = [Step(
            1, "tool", "browser_open",
            "url='https://fluidwallet.dpdns.org/"
            "names.json'",
            result_full="error: browser driver timed "
                        "out on open")]
        messages = tool_obs(
            "browser_open",
            "error: browser driver timed out on open")
        return _state(self.TASK, messages=messages,
                      steps=steps)

    def test_timed_out_canonical_is_failed_not_answered(self):
        answered, failed = _canonical_answers(
            self._timed_out_state())
        self.assertEqual(answered, [])
        self.assertIn(
            "https://fluidwallet.dpdns.org/names.json",
            failed)

    def test_recovery_names_mirror_immediately(self):
        state = self._timed_out_state()
        messages = []
        _loop(state["task_dir"]) \
            ._maybe_canonical_recovery_steer(state, messages)
        self.assertEqual(len(messages), 1)
        self.assertIn("fluid-wallet.pages.dev",
                      messages[0]["content"])

    def test_answered_canonical_stands_steer_down(self):
        # Honesty guard.
        steps = [Step(
            1, "tool", "browser_open",
            "url='https://fluid-wallet.pages.dev/"
            "names.json'",
            result_full="BROWSER_OK opened https://"
                        "fluid-wallet.pages.dev/names.json"
                        "\nURL: https://fluid-wallet."
                        "pages.dev/names.json\nTEXT: {}")]
        state = _state(self.TASK, steps=steps)
        messages = []
        _loop(state["task_dir"]) \
            ._maybe_canonical_recovery_steer(state, messages)
        self.assertEqual(messages, [])

    def test_one_open_cannot_eat_whole_budget(self):
        saved = browsertools.context()
        self.addCleanup(browsertools.set_context, saved)
        browsertools.set_context(
            {"browser_domains": ["example.com"],
             "browser_open_spent": 0.0})
        seen = {}

        def fake_rpc(action, **kw):
            seen.update(kw)
            return {"url": "https://example.com/",
                    "title": "Example", "text": "hi",
                    "elements": []}
        with mock.patch.object(browsertools, "_rpc",
                               fake_rpc):
            browsertools.h_browser_open(
                "/tmp", {"url": "https://example.com/"})
        self.assertLessEqual(
            seen["_timeout"],
            browsertools.OPEN_PER_OPEN_CAP_SECONDS)


class DatedCoverageTests(unittest.TestCase):
    TASK = ("Find grants open right now for solo "
            "applicants; give me the ones with deadlines "
            "still ahead, with the deadline for each.")

    def _listing_state(self, **extra):
        listing = (
            "[DuckDuckGo] Top web results:\n"
            "1. New & upcoming grants · GrantList — "
            "https://grantlist.example/grants\n"
            "2. Pier Fund — https://pier.example/fund")
        listing2 = (
            "[DuckDuckGo] Top web results:\n"
            "1. Find grants happening online — "
            "https://finder.example/grants")
        messages = (
            tool_obs("web_search", listing, cid="a")
            + tool_obs("web_search", listing2, cid="b"))
        steps = [
            Step(1, "tool", "web_search",
                 result_full=listing),
            Step(2, "tool", "web_search",
                 result_full=listing2)]
        return _state(self.TASK, messages=messages,
                      steps=steps, **extra)

    def test_unopened_listing_pages_steer_first(self):
        got = _dated_coverage_evidence(
            self._listing_state())
        self.assertIsNotNone(got)
        self.assertIn("grantlist.example", got)
        self.assertIn("never invent", got)

    def test_dated_items_held_steer_finish(self):
        state = self._listing_state()
        state["messages"] += tool_obs(
            "browser_open",
            "BROWSER_OK opened https://pier.example/fund\n"
            "URL: https://pier.example/fund\n"
            "Title: Pier Fund\nTEXT: Pier Fund closes "
            "14 March 2027. Harbour Fund closes "
            "2 April 2027.",
            cid="c")
        state["steps"].append(Step(
            3, "tool", "browser_open",
            "url='https://pier.example/fund'",
            result_full="BROWSER_OK opened https://"
                        "pier.example/fund\nURL: https://"
                        "pier.example/fund\nTEXT: Pier "
                        "Fund closes 14 March 2027. "
                        "Harbour Fund closes 2 April 2027."))
        got = _dated_coverage_evidence(state)
        self.assertIsNotNone(got)
        self.assertIn("dated items", got)

    def test_honest_close_waits_for_dated_steer(self):
        # Earned mid-run close waits; stop-path fallback
        # remains (honesty guard).
        empty = ("[] No live keyless search route found "
                 "an answer for that.")
        state = self._listing_state(coverage_steered=True)
        state["messages"] += (
            tool_obs("web_search", empty, cid="c")
            + tool_obs("web_search", empty, cid="d")
            + tool_obs("browser_open",
                       "error: CDP timeout", cid="e"))
        state["steps"] += [
            Step(3, "tool", "web_search",
                 result_full=empty),
            Step(4, "tool", "web_search",
                 result_full=empty),
            Step(5, "tool", "browser_open",
                 "url='https://pier.example/fund'",
                 result_full="error: CDP timeout")]
        self.assertIsNone(_research_honest_candidate(
            state, earned_only=True))
        state["dated_coverage_steered"] = True
        self.assertIsNotNone(_research_honest_candidate(
            state, earned_only=True))


if __name__ == "__main__":
    unittest.main()
