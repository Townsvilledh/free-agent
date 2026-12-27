"""1.0.82: harness engineering (inventory R5) — plan
annotation/approval fingerprint, loop budgets with
honest stop, typed tool adapters, pack selected.
Held-out phrasings: ferry timetable, seed library,
invoice chase — none used while writing the module."""
import unittest

from free_agent import harness, skills


class HarnessTest(unittest.TestCase):
    def test_plan_annotate_approve_cycle(self):
        plan = harness.make_plan(
            "Publish the ferry timetable",
            ["Collect sailings", "Check tides",
             "Post the timetable"])
        self.assertFalse(
            harness.may_execute(plan)["ok"])
        plan = harness.annotate(
            plan, 2, "Use the harbour office tide table")
        plan = harness.approve(plan)
        self.assertTrue(
            harness.may_execute(plan)["ok"])
        # Annotation after approval voids it.
        edited = harness.annotate(
            plan, 3, "Post it on Friday instead")
        self.assertEqual(edited["status"], "draft")
        gate = harness.may_execute(edited)
        self.assertFalse(gate["ok"])
        self.assertIn("draft", gate["reason"])
        rendered = harness.render_plan(edited)
        self.assertIn("harbour office", rendered)
        self.assertIn("Budget:", rendered)

    def test_tampered_plan_refused(self):
        plan = harness.approve(harness.make_plan(
            "Seed library stocktake",
            ["Count packets", "Record gaps"]))
        plan["steps"][0]["title"] = "Sell the packets"
        gate = harness.may_execute(plan)
        self.assertFalse(gate["ok"])
        self.assertIn("changed after approval",
                      gate["reason"])

    def test_budget_stop_names_exhausted(self):
        budget = harness.make_budget(
            max_steps=3, max_seconds=60,
            max_data_bytes=1000)
        verdict = harness.spend(
            budget, steps=2, seconds=10, data_bytes=10)
        self.assertTrue(verdict["continue"])
        self.assertEqual(verdict["remaining"]["steps"], 1)
        verdict = harness.spend(
            verdict["budget"], steps=1, seconds=55)
        self.assertFalse(verdict["continue"])
        self.assertEqual(
            set(verdict["exhausted"]), {"steps", "time"})
        self.assertIn("steps", verdict["stop_reason"])
        with self.assertRaises(ValueError):
            harness.make_budget(max_steps=0)
        with self.assertRaises(ValueError):
            harness.make_budget(max_steps=10 ** 6)
        with self.assertRaises(ValueError):
            harness.spend(budget, steps=-1)

    def test_stop_report_never_false_done(self):
        plan = harness.make_plan(
            "Chase three invoices",
            ["Email Ada", "Email Bola", "Email Chidi"])
        plan["steps"][0]["status"] = "done"
        verdict = harness.spend(
            harness.make_budget(max_steps=1), steps=1)
        report = harness.stop_report(plan, verdict)
        self.assertFalse(report["complete"])
        self.assertIn("2 step(s) still open",
                      report["report"])
        self.assertIn("Email Bola", report["report"])
        self.assertIn("budget exhausted",
                      report["report"])
        for step in plan["steps"]:
            step["status"] = "done"
        done = harness.stop_report(plan)
        self.assertTrue(done["complete"])

    def test_adapter_typing_and_money_gate(self):
        read = harness.make_adapter(
            "fetch_page", {"url": "str"},
            {"text": "str"}, "read")
        self.assertTrue(harness.validate_call(
            read, {"url": "https://example.org"})["ok"])
        bad = harness.validate_call(read, {"url": 42})
        self.assertFalse(bad["ok"])
        extra = harness.validate_call(
            read, {"url": "x", "cookie": "y"})
        self.assertFalse(extra["ok"])
        pay = harness.make_adapter(
            "send_payment", {"amount": "int"},
            {"receipt": "str"}, "money")
        refused = harness.validate_call(
            pay, {"amount": 5})
        self.assertFalse(refused["ok"])
        self.assertIn("explicit approval",
                      refused["problems"][0])
        self.assertTrue(harness.validate_call(
            pay, {"amount": 5}, approved=True)["ok"])
        # bool is not an int at the boundary.
        self.assertFalse(harness.validate_call(
            pay, {"amount": True},
            approved=True)["ok"])
        with self.assertRaises(ValueError):
            harness.make_adapter(
                "x", {"a": "uuid"}, {}, "read")

    def test_pack_discovered_and_selected(self):
        packs, refused = skills.discover(["skills"])
        self.assertEqual(refused, [])
        self.assertEqual(len(packs), 31)
        picked = skills.select_skills(
            "show me the plan for annotation, set a "
            "loop budget and name the stop reason",
            ["skills"])
        self.assertTrue(picked)
        self.assertEqual(picked[0]["name"],
                         "harness-discipline")


if __name__ == "__main__":
    unittest.main()
