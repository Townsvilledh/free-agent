"""Round-48 held-out tests (v1.0.62, round-47 classes):
research-a dated delivery when the Devpost API walls
this egress (dated listing fallback), planning-a
finish (planning deliverable economy + widened
sections waiver), phone-defect five keep-list.
Held-out phrasings throughout — no battery text."""
import datetime
import unittest
from unittest import mock

from free_agent import apifacts
from free_agent.loop import (
    _generic_filler_defect, _plan_sections,
    _planning_deliverable_task, _route_finish_defect,
    _technical_echo_defect)

TODAY = datetime.date(2027, 3, 10)

LISTING = """
<html><body>
<div>Zeta Climate Build Weekend Upcoming</div>
<div>by Zeta Labs</div>
<div>Mar 12, 2027 - Apr 02, 2027 · Online ·
Free entry · Registration closes Mar 28, 2027</div>
<div>Eta Hall Jam Upcoming</div>
<div>by Eta</div>
<div>Mar 13-14, 2027 · In-person · Hall B</div>
<div>$ 20,000 Theta Remote Cup Apr 01 - May 01,
2027 · Online</div>
<div>Iota Past Sprint</div>
<div>Feb 01 - Mar 01, 2027 · Online</div>
<div>Kappa Two Day Dash</div>
<div>Mar 20-21, 2027 · Online · Free</div>
</body></html>
"""


class DatedListingParseTest(unittest.TestCase):
    def test_online_future_only(self):
        items = apifacts.parse_dated_listing(
            LISTING, TODAY)
        titles = [t for _d, _s, t, _p in items]
        self.assertIn("Zeta Climate Build Weekend",
                      titles)
        self.assertIn("Theta Remote Cup", titles)
        self.assertIn("Kappa Two Day Dash", titles)
        self.assertNotIn("Eta Hall Jam", titles)
        self.assertNotIn("Iota Past Sprint", titles)

    def test_registration_close_is_deadline(self):
        items = apifacts.parse_dated_listing(
            LISTING, TODAY)
        zeta = [i for i in items
                if "Zeta" in i[2]][0]
        self.assertEqual(
            zeta[0], datetime.date(2027, 3, 28))

    def test_period_end_is_deadline_otherwise(self):
        items = apifacts.parse_dated_listing(
            LISTING, TODAY)
        theta = [i for i in items
                 if "Theta" in i[2]][0]
        self.assertEqual(
            theta[0], datetime.date(2027, 5, 1))


class HackathonFallbackTest(unittest.TestCase):
    def test_devpost_wall_falls_back_dated(self):
        def wall(url, timeout=8):
            raise OSError("bot wall")

        def listing(url, timeout=8):
            return LISTING

        with mock.patch.object(apifacts, "_fetch_json",
                               wall), \
                mock.patch.object(apifacts,
                                  "_fetch_text",
                                  listing):
            got = apifacts.fetch_hackathons(
                "Which online hackathons can I "
                "still enter, and when does each "
                "close?",
                today=TODAY)
        self.assertIsNotNone(got)
        self.assertIn("Zeta Climate Build Weekend",
                      got[0])
        self.assertIn("28 March 2027", got[0])
        self.assertIn("not claimed", got[0])
        self.assertIn("did not answer", got[0])

    def test_all_walled_returns_none(self):
        def wall(url, timeout=8):
            raise OSError("down")

        with mock.patch.object(apifacts, "_fetch_json",
                               wall), \
                mock.patch.object(apifacts,
                                  "_fetch_text", wall):
            self.assertIsNone(
                apifacts.fetch_hackathons(
                    "List open online hackathons "
                    "with deadlines", today=TODAY))


class PlanningDeliverableTest(unittest.TestCase):
    def test_plan_ask_is_deliverable(self):
        self.assertTrue(_planning_deliverable_task(
            "Outline a two-week revision schedule "
            "for my exams, mornings only"))
        self.assertTrue(_planning_deliverable_task(
            "Break moving house into ordered steps "
            "and mark the dependencies"))

    def test_execution_ask_is_not(self):
        self.assertFalse(_planning_deliverable_task(
            "Make a plan and execute it today"))
        self.assertFalse(_planning_deliverable_task(
            "Plan the trip and book the flights"))
        self.assertFalse(_planning_deliverable_task(
            "Write the plan into plan.md and save "
            "it"))
        self.assertFalse(_planning_deliverable_task(
            "Create a revision plan as a Markdown "
            "file for me"))

    def test_fact_ask_is_not(self):
        self.assertFalse(_planning_deliverable_task(
            "Find open hackathons and check their "
            "deadlines"))

    def test_sections_shapes(self):
        text = ("## Day 1 — settle\nwork\n"
                "**Day 2** — build\nmore\n"
                "3. Step 3: ship\n")
        self.assertEqual(_plan_sections(text), 3)
        self.assertEqual(
            _plan_sections("no sections here"), 0)


class PhoneFiveKeepListTest(unittest.TestCase):
    """Keep-list audit pins: route bounds, technical
    echo, first-principles generic. Copy/multitask
    pinned Android-side in Lille162Test."""

    def test_route_defect_still_bounces(self):
        st = {"task_text":
              "My message sat on thinking for ages "
              "with no reply. Explain the bounds. "
              "Use your route status tool.",
              "steps": []}
        self.assertIsNotNone(
            _route_finish_defect(
                st, "Sorry about that, try again."))

    def test_technical_echo_still_bounces(self):
        st = {"task_text":
              "Write a Python script that parses "
              "the CSV and run it",
              "steps": []}
        self.assertIsNotNone(
            _technical_echo_defect(
                st, "Here is my plan: first you "
                    "should write a script that "
                    "parses the CSV, then run it."))

    def test_surface_only_still_bounces(self):
        st = {"task_text":
              "Design a system for my bakery with "
              "two ovens and morning queues, "
              "budget fixed, no new staff",
              "steps": []}
        filler = ("Open early. Bake in batches. "
                  "Serve customers quickly. Keep "
                  "the counter clean. " * 8)
        self.assertIsNotNone(
            _generic_filler_defect(st, filler))


if __name__ == "__main__":
    unittest.main()
