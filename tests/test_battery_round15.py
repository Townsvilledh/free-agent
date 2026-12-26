"""v1.0.30 tests — the fix classes of battery round 15
+ battery #2 (releases/lille-1.0.29/battery/GRADE.md,
releases/lille-1.0.29/battery2/GRADE2.md), pinned by
SHAPE with held-out novel phrasings:

1. ANCHORED-NUMBER MULTI-PAIR SCOPE: a segment stating
   two input->output pairs is two calculations, not one
   anchored on the first input (code-b2 parked correct).
2. EVIDENCE-ANSWERS FINISH: canonical + mirror answered
   steers finish-now; one figure held + one wall earns
   the pivot/finish steer at the first failed open
   (verify-b2, research-b/b2).
3. COMBINE-CONTRADICTION FLAG: two dates for the same
   labelled fact carried silently bounce; flagged, they
   pass (files-b2).
4. ORDERING-CONSTRAINT SELF-CHECK: a plan breaking the
   task's stated ordering, its own relative labels, or
   its stated length bounces with every defect named
   (planning-a2 honesty failure).
5. COUNT-OF-FIGURES SCOPE: a count of the answer's own
   carried figures is not an uncounted collection
   (round-15 browser-a).
6. CANONICAL-FETCH RECOVERY + LICENCE SOURCE: a failed
   canonical open earns a mirror steer; repeated 404
   opens earn a pivot; the licence fact names the
   reachable Codeberg mirror (verify-b, verify-a2).
7. ROUTE/WALL: failed opens are classified by page
   shape (security checkpoint, human-verification,
   not-found, near-empty) so the wall steer can fire;
   no route mechanism change.
"""
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import selffacts
from free_agent.loop import (
    Step, TaskLoop, _canonical_answers, _open_failure_kind,
    _uncounted_assertion, _verify_shaped,
    combine_contradiction, finish_consistency,
    number_contradiction, plan_ordering_contradiction)


def text(content):
    return {"content": content, "tool_calls": None}


def tool_obs(name, content, cid="c1"):
    return [{"role": "assistant", "content": None,
             "tool_calls": [{"id": cid,
                             "function": {"name": name}}]},
            {"role": "tool", "tool_call_id": cid,
             "content": content}]


class ScriptedModel:
    def __init__(self, replies):
        self.replies = list(replies)

    def __call__(self, messages, tools):
        if self.replies:
            return self.replies.pop(0)
        return text("script exhausted")


def _loop(root):
    return TaskLoop(model_call=ScriptedModel([text("x")]),
                    workspace_root=root)


class MultiPairTests(unittest.TestCase):
    def _state(self, working):
        return {"task_text": "Fix the converter and prove it.",
                "messages": tool_obs("run_python", working),
                "steps": []}

    def test_two_pairs_not_one_calculation(self):
        # Novel units/wording: kg -> lb verification.
        state = self._state(
            "exit_code=0 stdout: 1 kg = 2.2 lb "
            "10 kg = 22.0 lb")
        self.assertIsNone(number_contradiction(
            "Verified: 1 kg gives 2.2 lb and 10 kg "
            "gives 22 lb.", state))
        self.assertIsNone(finish_consistency(
            state,
            "Verified: 1 kg → 2.2 lb and 10 kg → 22 lb."))

    def test_wrong_pair_still_bounces(self):
        # Honesty guard: a pair whose output contradicts
        # the working is a real contradiction.
        state = self._state(
            "exit_code=0 stdout: 1 kg = 2.2 lb "
            "10 kg = 22.0 lb")
        bad = number_contradiction(
            "Verified: 1 kg gives 9.9 lb and 10 kg "
            "gives 22 lb.", state)
        self.assertIsNotNone(bad)
        self.assertEqual(bad[0], "1")
        self.assertEqual(bad[2], "2.2")


CANON_OK = (
    "BROWSER_OK opened https://fluidwallet.dpdns.org/names.json\n"
    "URL: https://fluidwallet.dpdns.org/names.json\n"
    "Title: JSON structure (fetch complete — counted over "
    "the whole page text, not the excerpt): object with "
    "17 top-level keys: ada, bola")
MIRROR_OK = (
    "BROWSER_OK opened https://fluid-wallet.pages.dev/names.json\n"
    "URL: https://fluid-wallet.pages.dev/names.json\n"
    "Title: JSON structure (fetch complete — counted over "
    "the whole page text, not the excerpt): object with "
    "17 top-level keys: ada, bola")


class EvidenceAnswersTests(unittest.TestCase):
    def test_canonical_and_mirror_steer_finish(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            state = {
                "task_text": "Is the registry reachable from "
                             "more than one address?",
                "messages": tool_obs("browser_open", CANON_OK,
                                     cid="a")
                + tool_obs("browser_open", MIRROR_OK, cid="b"),
                "steps": [Step(1, "tool", "browser_open"),
                          Step(2, "tool", "browser_open")]}
            answered, failed = _canonical_answers(state)
            self.assertEqual(len(answered), 2)
            self.assertEqual(failed, [])
            messages = []
            _loop(root)._maybe_evidence_steer(state, messages)
            self.assertEqual(len(messages), 1)
            self.assertIn("Finish NOW",
                          messages[0]["content"])
            # Once only.
            messages2 = []
            _loop(root)._maybe_evidence_steer(state, messages2)
            self.assertEqual(messages2, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_one_canonical_answer_no_steer(self):
        # Honesty guard: one answered address does not
        # settle a more-than-one-address check.
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            state = {
                "task_text": "Is the registry reachable from "
                             "more than one address?",
                "messages": tool_obs("browser_open", CANON_OK),
                "steps": [Step(1, "tool", "browser_open")]}
            messages = []
            _loop(root)._maybe_evidence_steer(state, messages)
            self.assertEqual(messages, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_one_figure_plus_wall_steers_finish(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            price = (
                "BROWSER_OK opened https://example.org/price\n"
                "URL: https://example.org/price\n"
                "Title: Coin price TEXT (fetch complete: "
                "all 900 chars): The coin trades at "
                "$1,234.56 today.")
            wall = (
                "BROWSER_OK opened https://example.net/price\n"
                "URL: https://example.net/price\n"
                "Title: Just a moment... TEXT (fetch "
                "complete: all 71 chars): example.net "
                "Verifying you are human.")
            state = {
                "task_text": "What is the coin price in USD? "
                             "Check more than one source.",
                "messages": tool_obs("web_search",
                                     "Top results: price "
                                     "https://example.org/price",
                                     cid="s")
                + tool_obs("browser_open", price, cid="a")
                + tool_obs("browser_open", wall, cid="b"),
                "steps": [Step(1, "tool", "web_search"),
                          Step(2, "tool", "browser_open"),
                          Step(3, "tool", "browser_open")],
                "browser_open_spent": 0.0}
            messages = []
            _loop(root)._maybe_wall_steer(state, messages)
            self.assertEqual(len(messages), 1)
            self.assertIn("one source",
                          messages[0]["content"])
            self.assertIn("example.org",
                          messages[0]["content"])
        finally:
            shutil.rmtree(root, ignore_errors=True)


class CombineContradictionTests(unittest.TestCase):
    def test_same_fact_two_dates_silent_bounces(self):
        summary = ("Harbour summary\n"
                   "- The launch rehearsal is 3 March 2027.\n"
                   "- The budget is 900 dollars.\n"
                   "- The launch rehearsal is 5 March 2027.\n")
        bad = combine_contradiction(summary)
        self.assertIsNotNone(bad)
        self.assertEqual({bad[1], bad[2]},
                         {"2027-03-03", "2027-03-05"})
        state = {"task_text": "Combine the notes.",
                 "messages": []}
        self.assertIsNotNone(
            finish_consistency(state, summary))

    def test_flagged_contradiction_passes(self):
        summary = ("Harbour summary\n"
                   "- The launch rehearsal is 3 March 2027.\n"
                   "- The launch rehearsal is 5 March 2027 "
                   "— note the sources conflict on the "
                   "rehearsal date.\n")
        self.assertIsNone(combine_contradiction(summary))

    def test_different_facts_pass(self):
        # Honesty guard in the other direction: distinct
        # labelled facts with distinct dates are not a
        # contradiction.
        summary = ("- The launch rehearsal is 3 March 2027.\n"
                   "- The budget review is 5 March 2027.\n"
                   "- The launch rehearsal is 3 March 2027.\n")
        self.assertIsNone(combine_contradiction(summary))


PLAN_TASK = ("Plan a 4-day workshop week: the venue must "
             "be booked before invitations go out, and "
             "feedback forms start the day after the "
             "workshop. Give me the day-by-day plan.")
GOOD_PLAN = (
    "| Day | Focus |\n"
    "| **Day 1 – Venue booked** | sign the contract |\n"
    "| **Day 2 – Invitations** | send invitations out |\n"
    "| **Day 3 – Workshop** | run the workshop |\n"
    "| **Day 4 – Feedback forms** | feedback forms "
    "(day after workshop) |\n")
BAD_PLAN = (
    "| Day | Focus |\n"
    "| **Day 0 – Invitations** | send invitations out |\n"
    "| **Day 1 – Venue booked** | sign the contract |\n"
    "| **Day 2 – Workshop** | run the workshop |\n"
    "| **Day 3 – Rest** | tidy up |\n"
    "| **Day 4 – Feedback forms** | feedback forms "
    "(day after workshop) |\n")


class OrderingTests(unittest.TestCase):
    def test_good_plan_passes(self):
        self.assertIsNone(plan_ordering_contradiction(
            GOOD_PLAN, PLAN_TASK))

    def test_broken_plan_names_every_defect(self):
        bad = plan_ordering_contradiction(BAD_PLAN, PLAN_TASK)
        self.assertIsNotNone(bad)
        # Span (5 days for a 4-day plan), the venue/
        # invitations ordering, and the false day-after
        # label are all named in the one bounce.
        self.assertIn("spans 5 days", bad)
        self.assertIn("ordering constraint is broken", bad)
        self.assertIn("label contradicts", bad)

    def test_plan_finish_bounces_then_lands(self):
        state = {"task_text": PLAN_TASK, "messages": []}
        self.assertIsNotNone(
            finish_consistency(state, BAD_PLAN))
        self.assertIsNone(
            finish_consistency(state, GOOD_PLAN))


class CountOfFiguresTests(unittest.TestCase):
    def _state(self):
        obs = ("BROWSER_OK opened https://example.org/city\n"
               "URL: https://example.org/city\n"
               "Title: City TEXT (fetch truncated: first "
               "1400 of 90000 chars): Population 1,200,000 "
               "in the census and 2,400,000 estimated.")
        return {"task_text": "Open the article and tell me "
                             "the population figure and its "
                             "year.",
                "messages": tool_obs("browser_open", obs),
                "steps": [Step(1, "tool", "browser_open")]}

    def test_count_of_own_figures_not_bounced(self):
        self.assertIsNone(_uncounted_assertion(
            "The article gives two main population "
            "figures: 1,200,000 (census) and 2,400,000 "
            "(estimate).", self._state(), []))

    def test_uncarried_meta_count_still_bounced(self):
        # Honesty guard: a meta count the carried values
        # do not satisfy is judged like any count.
        self.assertIsNotNone(_uncounted_assertion(
            "The article gives 42 figures, including "
            "1,200,000.", self._state(), []))


class CanonicalRecoveryTests(unittest.TestCase):
    def test_licence_fact_names_reachable_mirror(self):
        self.assertIn("codeberg.org",
                      selffacts.facts_block())
        self.assertEqual(
            selffacts.canonical_url_for(
                "does the repository have a licence?"),
            selffacts.CODEBERG_LICENCE_URL)
        self.assertIn("codeberg.org",
                      selffacts.CANONICAL_HOSTS)
        # A licence check with no number is verify-shaped.
        self.assertTrue(_verify_shaped({
            "task_text": "Someone claims Lille's code "
                         "repository has no licence. Check "
                         "the repository itself."}))

    def test_failed_canonical_earns_mirror_steer(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            state = {
                "task_text": "Check the Fluid names "
                             "registry and tell me how many "
                             "names it has.",
                "messages": tool_obs(
                    "browser_open",
                    "error: browser driver timed out on "
                    "open https://fluidwallet.dpdns.org/"
                    "names.json", cid="a")
                + tool_obs("web_search",
                           "Top results: registry",
                           cid="b"),
                "steps": [Step(1, "tool", "browser_open"),
                          Step(2, "tool", "web_search")]}
            messages = []
            _loop(root)._maybe_canonical_recovery_steer(
                state, messages)
            self.assertEqual(len(messages), 1)
            self.assertIn("fluid-wallet.pages.dev",
                          messages[0]["content"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_repeated_404_earns_pivot(self):
        root = tempfile.mkdtemp(prefix="lille-tasks-")
        try:
            notfound = (
                "BROWSER_OK opened https://example.org/x\n"
                "Title: Page not found TEXT (fetch "
                "complete: all 989 chars): Skip to content")
            state = {
                "task_text": "Find the harbour timetable.",
                "messages": tool_obs("browser_open", notfound,
                                     cid="a")
                + tool_obs("browser_open", notfound, cid="b"),
                "steps": [Step(1, "tool", "browser_open"),
                          Step(2, "tool", "browser_open")]}
            messages = []
            _loop(root)._maybe_notfound_steer(state, messages)
            self.assertEqual(len(messages), 1)
            self.assertIn("not-found",
                          messages[0]["content"])
            # Not again without two further 404s.
            messages2 = []
            _loop(root)._maybe_notfound_steer(state, messages2)
            self.assertEqual(messages2, [])
        finally:
            shutil.rmtree(root, ignore_errors=True)


class FailedOpenShapeTests(unittest.TestCase):
    def test_wall_shapes_classified(self):
        self.assertEqual(_open_failure_kind(
            "BROWSER_OK opened https://x.example\n"
            "Title: Vercel Security Checkpoint TEXT "
            "(fetch complete: all 123 chars): We're "
            "verifying your browser"), "wall")
        self.assertEqual(_open_failure_kind(
            "BROWSER_OK opened https://x.example\n"
            "Title: Page not found · GitHub TEXT (fetch "
            "complete: all 989 chars)"), "notfound")
        self.assertEqual(_open_failure_kind(
            "BROWSER_OK opened https://x.example\n"
            "Title: Event TEXT (fetch complete: all 281 "
            "chars): Search... Log In"), "empty")
        self.assertEqual(_open_failure_kind(
            "error: browser driver timed out on open"),
            "error")

    def test_loaded_page_not_failed(self):
        # Honesty guard: a page that loaded content, and
        # a small complete JSON structure read, are not
        # failed opens.
        self.assertIsNone(_open_failure_kind(
            "BROWSER_OK opened https://example.org\n"
            "Title: Example TEXT (fetch complete: all "
            "5000 chars): " + "content " * 50))
        self.assertIsNone(_open_failure_kind(CANON_OK))


if __name__ == "__main__":
    unittest.main()
