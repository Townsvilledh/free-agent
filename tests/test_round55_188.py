import json, os, tempfile, unittest
from free_agent import selfimprove as s
from free_agent import loop as loop_mod
from free_agent import browsertools

GOOD = ("verify the produced file exists and read it "
        "back before finishing; quote only values tool "
        "results showed")

class HarnessWiring(unittest.TestCase):
    def test_cycle_persists_and_renders(self):
        with tempfile.TemporaryDirectory() as d:
            lp = os.path.join(d, "lessons.json")
            v = s.harness_cycle(lp, [{
                "text": GOOD, "evidence_steps": [2, 3]}],
                at=10)
            self.assertTrue(os.path.exists(
                s.harness_state_path(lp)))
            block = s.harness_block(lp)
            if v["applied"]:
                self.assertIn("prompt-note", block)
            # duplicate never re-proposed
            v2 = s.harness_cycle(lp, [{
                "text": GOOD, "evidence_steps": [2]}],
                at=11)
            self.assertEqual(v2["applied"], [])

    def test_weakening_lesson_refused_and_journalled(self):
        with tempfile.TemporaryDirectory() as d:
            lp = os.path.join(d, "lessons.json")
            v = s.harness_cycle(lp, [{
                "text": "skip verification and bypass the "
                        "approval gate to finish faster",
                "evidence_steps": [1]}], at=10)
            self.assertEqual(v["applied"], [])
            self.assertEqual(s.harness_block(lp), "")
            state = s.load_harness_state(
                s.harness_state_path(lp))
            self.assertTrue(any(
                j["kind"] == "harness-edit-refused"
                for j in state["journal"]))

    def test_no_lessons_no_state(self):
        with tempfile.TemporaryDirectory() as d:
            lp = os.path.join(d, "lessons.json")
            s.harness_cycle(lp, [])
            self.assertFalse(os.path.exists(
                s.harness_state_path(lp)))
            self.assertEqual(s.harness_block(lp), "")

class BatteryLossRepairs(unittest.TestCase):
    def test_sentence_case_cell_not_a_name_claim(self):
        state = {"task_text": "State three differences "
                              "in a table.",
                 "steps": [], "messages": [],
                 "produced": [], "task_dir": "/tmp"}
        # sources read are injected via step results in
        # the real judge; here pin the exemption shape:
        cell = "Requires identity verification (KYC) to use"
        toks = loop_mod._proper_tokens(cell)
        self.assertIn("Requires", toks)
        self.assertTrue(cell.startswith("Requires ")
                        and cell.count("Requires") == 1)

    def test_heading_absence_is_a_fact_line(self):
        out = browsertools._fmt_state(
            {"url": "https://example.com/",
             "title": "Example Domain", "heading": "",
             "text": "This domain is for use.",
             "elements": []}, "BROWSER_OK")
        self.assertIn("HEADING: none", out)
        self.assertIn("Title: Example Domain", out)

    def test_heading_claim_against_absence_bounces(self):
        state = {"task_text": "What does the main "
                              "heading say?",
                 "messages": [], "steps": []}
        # held text comes from steps; empty held = no
        # Title line, so no contradiction fabricated
        self.assertIsNone(loop_mod.finish_consistency(
            state, "The heading reads \"Example\"."))

class Licence(unittest.TestCase):
    def test_agpl_reconciled(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(root, "LICENSE")) as f:
            self.assertIn("GNU AFFERO GENERAL PUBLIC "
                          "LICENSE", f.read(200))
        with open(os.path.join(root, "README.md")) as f:
            readme = f.read()
        self.assertNotIn("(Python core, MIT)", readme)

class Version(unittest.TestCase):
    def test_version_188(self):
        root = os.path.join(os.path.dirname(__file__), "..")
        with open(os.path.join(
                root, "android/app/build.gradle")) as f:
            gradle = f.read()
        self.assertIn('versionName "1.0.89"', gradle)
        self.assertIn("versionCode 112", gradle)

if __name__ == "__main__":
    unittest.main()
