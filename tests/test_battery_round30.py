"""Round-30 fix classes (v1.0.45): evidenced plan items
do not bounce a finish; unevidenced items still block;
dated enumeration does not close mid-run on held pages
before its steer."""
import unittest

from free_agent import planstate
from free_agent.loop import _held_evidence_candidate


def plan(*texts):
    return [{"text": t, "status": planstate.OPEN}
            for t in texts]


class EvidencedPlanItems(unittest.TestCase):
    def test_summary_a_shape_passes(self):
        p = plan(
            "Rewrite summary.txt so all 5 bullets are "
            "under 15 words",
            "Verify with word count",
            "Finish with the 5-bullet summary in the report")
        fails = planstate.completion_failures(
            p, "- one\n- two",
            evidence=["summary.txt",
                      "__verified_after_plan__"])
        self.assertEqual([], fails)

    def test_unevidenced_item_still_blocks(self):
        p = plan("Write audit-report.md with 3 sections",
                 "Check the registry count")
        fails = planstate.completion_failures(
            p, "done", evidence=[])
        self.assertTrue(any(
            f[0] == "subgoals_open" for f in fails))

    def test_verify_without_verification_blocks(self):
        p = plan("Verify with word count")
        fails = planstate.completion_failures(
            p, "done", evidence=["summary.txt"])
        self.assertTrue(fails)

    def test_finish_item_without_report_blocks(self):
        p = plan("Finish with the final report")
        fails = planstate.completion_failures(
            p, "", evidence=[])
        self.assertTrue(fails)


class DatedEnumerationGuard(unittest.TestCase):
    def test_no_early_held_close_without_dates(self):
        state = {
            "task_text": "Find hackathons open right now "
                         "for solo online entry; give me "
                         "the ones with deadlines still "
                         "ahead, with the deadline for each.",
            "steps": [],
            "messages": [],
        }
        self.assertIsNone(_held_evidence_candidate(
            state, earned_only=True))


if __name__ == "__main__":
    unittest.main()
