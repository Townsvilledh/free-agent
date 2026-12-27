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
        # v1.0.61 round-46: design-shaped steers
        # pre-loop finish-only (generic latency);
        # non-design open-ended keeps old timing.
        msgs, _ = self._steer(
            "Design a system for my shop rota.", [])
        self.assertEqual(len(msgs), 1)
        msgs, _ = self._steer(
            "Draft a programme note for the show.", [])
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
        self.assertIn("versionCode 111", gradle)
        self.assertIn('versionName "1.0.88"', gradle)
        self.assertIn("| 101 |", read("PARITY.md"))


if __name__ == "__main__":
    unittest.main()


class AllRoundLawTest(unittest.TestCase):
    """Ethuram 2026-12-16 16:13 WAT: all-round
    thinker, thorough, not generic — whole picture,
    adjacent risks/opportunities, second-order
    effects, unasked needs. Surface-only = failed."""

    TASK = ("Design a rota for my bakery with three "
            "bakers, one oven, weekend rushes and a "
            "small budget. Explain your reasoning.")

    def test_prompt_pins_all_round(self):
        for phrase in ("all-round", "whole picture",
                       "adjacent risks/opportunities",
                       "second-order",
                       "didn't ask but needs",
                       "surface-only/generic = failed"):
            self.assertIn(phrase, loop.SYSTEM_PROMPT)
        self.assertLessEqual(len(loop.SYSTEM_PROMPT),
                             7300)

    def test_android_mirrors_all_round(self):
        main = read("android", "app", "src", "main",
                    "java", "org", "freeagent", "app",
                    "MainActivity.kt")
        runner = read("android", "app", "src", "main",
                      "java", "org", "freeagent",
                      "app", "TaskRunner.kt")
        for src in (main, runner):
            self.assertIn("all-round", src)
            self.assertIn("second-order", src)
            self.assertIn("whole picture", src)

    def test_surface_only_bounces(self):
        state = {"task_text": self.TASK, "steps": []}
        surface = (
            "Put baker one on early shift because the "
            "oven heats first, baker two on mid shift "
            "for the weekend rush, and baker three on "
            "late shift to close. The rota costs the "
            "same wage bill because hours are split "
            "evenly, and the budget covers one oven "
            "running all day. Weekend rushes get two "
            "bakers overlapping at peak, which keeps "
            "queues short. Each baker gets two days "
            "off, so the rota is fair. Write the rota "
            "on the wall, check it every Monday, and "
            "swap shifts by agreement when someone is "
            "sick. That covers the three bakers, the "
            "one oven, the weekend rush and the small "
            "budget with a simple repeating pattern "
            "that everyone can follow without extra "
            "cost or extra staff being hired at all.")
        defect = loop._generic_filler_defect(
            state, surface)
        self.assertIsNotNone(defect)
        self.assertIn("surface-only", defect)

    def test_whole_picture_passes(self):
        state = {"task_text": self.TASK, "steps": []}
        whole = (
            "Put baker one on early shift because the "
            "oven heats first, baker two overlapping "
            "the weekend rush, baker three closing; "
            "wage cost stays inside budget because "
            "hours split evenly. Beyond the rota "
            "itself: the knock-on risk is burnout "
            "making quality slip and regulars losing "
            "trust, so rotate the early shift weekly "
            "and protect one full weekend off a "
            "month. Adjacent opportunity: the closing "
            "baker can prep sourdough starter for "
            "Monday, turning dead time into a premium "
            "line. What you didn't ask but needs "
            "watching: oven maintenance — a single "
            "oven is a single point of failure, so "
            "bank a small repair fund from weekend "
            "takings before it breaks, not after.")
        self.assertIsNone(
            loop._generic_filler_defect(state, whole))

    def test_held_out_task_phrasings(self):
        for task in (
                "How should I price my sewing "
                "repairs? Think it through for me.",
                "Plan a study routine around my night "
                "shifts and two kids, explain why."):
            state = {"task_text": task, "steps": []}
            surface = (
                "Do the obvious thing in order, keep "
                "it simple, check weekly, adjust when "
                "needed, and repeat the pattern. " * 12)
            self.assertIsNotNone(
                loop._generic_filler_defect(
                    state, surface), task)
