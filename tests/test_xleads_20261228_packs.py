"""X batch 28 Dec 2026: funding-discovery first-class capability,
aegis gate-before-hunt, Sapper/DeepZero authorised self-audit shape,
DeerFlow patterns only, repo-list audit queue. Own-written,
audit-first, study is not shipped capability, keyless preserved."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import skills

ROOT = os.path.join(os.path.dirname(__file__), "..")


def pack_text(name):
    with open(os.path.join(ROOT, "skills", name, "SKILL.md"),
              encoding="utf-8") as f:
        return f.read()


class XBatch28Test(unittest.TestCase):
    def test_funding_selection(self):
        names = [p["name"] for p in skills.select_skills(
            "scout startup credits and equity-free funding programmes")]
        self.assertIn("funding-discovery", names)

    def test_funding_gates(self):
        t = pack_text("funding-discovery")
        for phrase in ("first-class capability", "red line",
                       "tests the user's freedom", "passport",
                       "Credits are not income", "lottery-track",
                       "own name only"):
            self.assertIn(phrase, t)

    def test_gate_before_hunt(self):
        t = pack_text("bug-bounty-discipline")
        self.assertIn("Gate before hunt", t)
        self.assertIn("hypothesis vs", t)
        self.assertIn("challenge-report", t)

    def test_self_audit_authorised_only(self):
        t = pack_text("security-self-audit")
        self.assertIn("authorised self-audit", t)
        self.assertIn("never point any of it", t)
        self.assertIn("marketing until reproduced", t)

    def test_deerflow_patterns_only_keyless(self):
        t = pack_text("agent-architecture-patterns")
        self.assertIn("pattern sources only", t)
        self.assertIn("brain stays keyless", t)

    def test_inference_economics(self):
        names = [p["name"] for p in skills.select_skills(
            "estimate vram and quantization for gpu fit")]
        self.assertIn("inference-economics", names)
        t = pack_text("inference-economics")
        for phrase in ("CC BY 4.0", "not re-measured",
                       "cost per finished unit", "ACE-Step",
                       "study is not shipped capability"):
            self.assertIn(phrase, t)

    def test_repo_list_no_bulk(self):
        t = pack_text("skill-safety")
        self.assertIn("never a bulk install", t)
        self.assertIn("study is not shipped", t)


if __name__ == "__main__":
    unittest.main()


class XBatch28Part2Test(unittest.TestCase):
    def test_batch2_study_bounds(self):
        self.assertIn("MCP surface security", pack_text("skill-safety"))
        self.assertIn("no bulk install", pack_text("skill-safety"))
        t = pack_text("inference-economics")
        for phrase in ("Olive", "Nemotron", "Cosmos", "Kaggle",
                       "30h/week", "dual T4"):
            self.assertIn(phrase, t)
        self.assertIn("Crawl4AI", pack_text("horizon-web-intake"))
        self.assertIn("LLM Wiki", pack_text("document-proficiency"))
        self.assertIn("authorised\nself-audit only",
                      pack_text("security-self-audit"))
        self.assertIn("Checkmate", pack_text("hackathon-entry"))


class CreativeGateTest(unittest.TestCase):
    def test_full_capability_plan_and_proof(self):
        from free_agent import creative_gate as cg
        caps = {d: "route" for d in cg.DIMENSIONS}
        plan = cg.plan_creative_task("ogo-era", "trailer", caps)
        self.assertTrue(plan["ready_to_produce"])
        scores = {d: 85 for d in cg.DIMENSIONS}
        self.assertTrue(cg.proof_gate(plan, scores)["pass"])
        del caps["music_sound"]
        plan2 = cg.plan_creative_task("tala", "ad", caps)
        self.assertFalse(plan2["ready_to_produce"])
        self.assertIn("music_sound", plan2["gaps"])
        self.assertFalse(cg.proof_gate(plan, {})["pass"])


class WrittenClaimGateTest(unittest.TestCase):
    def test_fabricated_written_report_bounces(self):
        from free_agent.loop import finish_consistency
        state = {"task_text": "write audit-report.md",
                 "messages": [], "steps": [], "produced": []}
        bad = finish_consistency(
            state, "The report has been written, all gaps "
                   "are filled and the plan is complete.")
        self.assertIsNotNone(bad)
        state["produced"] = ["audit-report.md"]
        self.assertIsNone(finish_consistency(
            state, "The report has been written to "
                   "audit-report.md."))
