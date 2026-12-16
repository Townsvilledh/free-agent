"""Round-44 classes + v1.0.59: route-hang probe
wrong-topic completion (tool signal + canonical
bounds finish defect), generic probe timeout
(open-ended economy steer), multitask 3/5 (quote/
figure field-complete + deep-churn held page),
code/research timeout economy noted (egress).
Held-out novel phrasings. Dummy secrets only.
"""
import os
import time
import unittest

from free_agent import loop, tasktools

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


ROUTE_TASK = (
    "I sent a message and Lille sat on "
    "waiting/thinking for 17 minutes with no reply "
    "and a status that said nothing useful. Explain "
    "exactly what bounds that now. Use your route "
    "status tool.")


class RouteGroundingTest(unittest.TestCase):
    def test_probe_phrasing_offers_tool(self):
        self.assertIn(
            "route_status",
            tasktools.task_tool_names(ROUTE_TASK))

    def test_held_out_phrasings_offer_tool(self):
        for t in (
                "She was stuck thinking forever, "
                "how long can one attempt hang?",
                "No reply for twenty minutes, just "
                "waiting — what bounds that now?",
                "Explain the live status: doing, "
                "waiting, elapsed — and the caps."):
            self.assertIn(
                "route_status",
                tasktools.task_tool_names(t), t)

    def test_wrong_topic_finish_bounced(self):
        state = {"task_text": ROUTE_TASK, "steps": []}
        bad = ("The latest version is 1.0.58 from "
               "the public download page, version "
               "source verified.")
        self.assertIsNotNone(
            loop._route_finish_defect(state, bad))

    def test_canonical_bounds_pass(self):
        from free_agent import routefacts
        state = {"task_text": ROUTE_TASK, "steps": [
            {"kind": "tool", "tool": "route_status"}]}
        self.assertIsNone(loop._route_finish_defect(
            state, routefacts.description()))

    def test_non_route_task_untouched(self):
        state = {"task_text": "Summarise passage.txt",
                 "steps": []}
        self.assertIsNone(
            loop._route_finish_defect(state, "Done."))

    def test_android_mirror_wired(self):
        fc = read("android/app/src/main/java/org/"
                  "freeagent/app/FinishChecks.kt")
        tr = read("android/app/src/main/java/org/"
                  "freeagent/app/TaskRunner.kt")
        self.assertIn("routeFinishDefect", fc)
        self.assertIn("45 second", fc)
        self.assertIn("routeFinishDefect", tr)


class GenericEconomyTest(unittest.TestCase):
    def _steer(self, task, steps, age=0):
        msgs = []
        state = {"task_text": task, "steps": steps,
                 "started_at": time.time() - age}
        tl = loop.TaskLoop.__new__(loop.TaskLoop)
        tl._checkpoint = lambda s: None
        tl._maybe_open_ended_steer(state, msgs)
        return msgs, state

    def test_searching_design_task_steered(self):
        task = ("I run a small tailoring shop in "
                "Ibadan, power cuts most afternoons. "
                "Design a system to reduce late "
                "collections, budget 15000 naira.")
        msgs, state = self._steer(task, [
            {"kind": "tool", "tool": "web_search"}])
        self.assertEqual(len(msgs), 1)
        self.assertIn("Finish NOW", msgs[0]["content"])
        self.assertIn("first principles",
                      msgs[0]["content"])
        self.assertTrue(state["generic_steered"])

    def test_fact_demand_never_steered(self):
        msgs, _ = self._steer(
            "Design a plan: find current hackathon "
            "deadlines and open each listing.",
            [{"kind": "tool", "tool": "web_search"}])
        self.assertEqual(msgs, [])

    def test_fresh_task_not_steered_early(self):
        msgs, _ = self._steer(
            "Design a system for my shop rota.", [])
        self.assertEqual(msgs, [])


class MultitaskHeldPageTest(unittest.TestCase):
    def _state(self, task, nsteps, age):
        obs = ("FETCH_OK fetched "
               "https://en.wikipedia.org/wiki/Lagos\n"
               "URL: https://en.wikipedia.org/wiki/Lagos\n"
               "Lagos population 15,946,000 residents "
               "in the metropolitan area estimate.\n")
        steps = [{"n": 1, "kind": "tool",
                  "tool": "browser_open",
                  "args_summary":
                      "url='https://en.wikipedia.org"
                      "/wiki/Lagos'",
                  "result_full": obs}]
        steps += [{"n": i + 2, "kind": "tool",
                   "tool": "plan_note",
                   "result_full": "PLAN_RECORDED"}
                  for i in range(nsteps - 1)]
        msgs = [{"role": "assistant", "content": None,
                 "tool_calls": [{"id": "b", "function": {
                     "name": "browser_open"}}]},
                {"role": "tool", "tool_call_id": "b",
                 "content": obs}]
        return {"task_text": task, "steps": steps,
                "messages": msgs,
                "started_at": time.time() - age}

    def test_quote_figure_page_earns(self):
        state = self._state(
            "Open the Wikipedia article for Lagos "
            "and tell me one population figure it "
            "gives, quoting the page.", 3, 90)
        cand = loop._held_evidence_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("15,946,000", cand[0])

    def test_deep_churn_held_page_earns(self):
        state = self._state(
            "Open the Wikipedia article for Lagos "
            "and tell me one population figure it "
            "gives, quoting the page.", 14, 300)
        cand = loop._held_evidence_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)


class VersionTest(unittest.TestCase):
    def test_v159(self):
        gradle = read("android/app/build.gradle")
        self.assertIn("versionCode 82", gradle)
        self.assertIn('versionName "1.0.59"', gradle)
        self.assertIn("| 101 |", read("PARITY.md"))


if __name__ == "__main__":
    unittest.main()
