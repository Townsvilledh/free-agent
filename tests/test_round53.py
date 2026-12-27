"""1.0.84: producer engine landed + recurring battery
loss repairs (research-a second source, browser-b
heading absence, data-b table carry, harness date
misfire). Held-out shapes, not battery text."""
import http.client
import os
import tempfile
import unittest
from unittest import mock

from free_agent import apifacts, loop, producer_engine


class ProducerEngine(unittest.TestCase):
    def test_plan_renders_measured_provenance(self):
        plan = dict(producer_engine.DEFAULT_PLAN)
        plan["sections"] = [
            {"name": "verse", "bars": 8, "drums": 1,
             "bass": 1, "loop": 1, "extra": 0}]
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "t.wav")
            prov = producer_engine.render(plan, out)
            self.assertTrue(os.path.getsize(out) > 1000)
            self.assertLessEqual(prov["peak_dbfs"], -0.9)
            self.assertIn("no samples", prov["sounds"])
            self.assertEqual(prov["bpm"], plan["bpm"])

    def test_produce_refuses_escape(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(producer_engine.produce(
                d, {"out": "../x.wav"}).startswith("error"))


class SecondSource(unittest.TestCase):
    def test_incomplete_read_partial_parsed(self):
        body = (b"<html>Online hackathon Dec 20-30, 2026 "
                b"registration closes Dec 29, 2026</html>")

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self, n):
                raise http.client.IncompleteRead(body)

        with mock.patch.object(
                apifacts.urllib.request, "urlopen",
                return_value=Resp()):
            text = apifacts._fetch_text("https://x.example")
        self.assertIn("hackathon", text)


class DateDemanded(unittest.TestCase):
    def test_conditional_when_not_date_ask(self):
        self.assertFalse(loop._date_demanded(
            "Explain budgets and what you say when one "
            "runs out, and what approval a payment needs"))
        self.assertTrue(loop._date_demanded(
            "When is the deadline for entry?"))
        self.assertTrue(loop._date_demanded(
            "A deadline is 10 working days after Friday; "
            "what date is it?"))


class TableCarry(unittest.TestCase):
    def test_produced_table_satisfies_format_gate(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "t.md"), "w") as f:
                f.write("| Name | Amount |\n|---|---|\n"
                        "| Ada | 2 |\n")
            state = {"task_text": "make a clean table",
                     "task_dir": d, "produced": ["t.md"]}
            self.assertIsNone(loop._format_claim_defect(
                state, "Done, table in t.md"))
            self.assertIn("| Ada | 2 |",
                          loop.carried_table(state))

    def test_no_table_anywhere_still_bounces(self):
        with tempfile.TemporaryDirectory() as d:
            state = {"task_text": "make a clean table",
                     "task_dir": d, "produced": []}
            self.assertIsNotNone(
                loop._format_claim_defect(
                    state, "Delivered as a table."))


class HeadingAbsent(unittest.TestCase):
    def test_title_not_claimed_as_heading(self):
        state = {
            "task_text": "Go to example.com and tell me "
                         "exactly what the page's main "
                         "heading says.",
            "steps": [{
                "kind": "tool", "tool": "browser_open",
                "result_full": "BROWSER_OK opened "
                          "https://example.com\n"
                          "URL: https://example.com/\n"
                          "Title: Example Domain\n"
                          "TEXT (fetch complete: all 90 "
                          "chars): This domain is for use "
                          "in documentation examples."}],
            "messages": [], "produced": []}
        cand = loop._held_evidence_candidate(state)
        self.assertIsNotNone(cand)
        self.assertIn("no main heading", cand[0])
        self.assertIn("Example Domain", cand[0])


if __name__ == "__main__":
    unittest.main()


class HeadingClaimGate(unittest.TestCase):
    def test_title_claimed_as_heading_bounces(self):
        state = {
            "task_text": "tell me the page's main heading",
            "messages": [], "produced": [],
            "steps": [{"kind": "tool",
                       "tool": "browser_open",
                       "result_full":
                       "BROWSER_OK opened https://x\n"
                       "Title: Example Domain\nTEXT: hi"}]}
        msg = loop.finish_consistency(
            state, 'The main heading reads "Example '
                   'Domain".')
        self.assertIn("no main heading", msg)
        ok = loop.finish_consistency(
            state, "The page shows no main heading; "
                   "its title is Example Domain.")
        self.assertTrue(ok is None or
                        "heading" not in ok)
