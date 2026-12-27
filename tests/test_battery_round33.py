"""Round-33 fix classes (v1.0.48): planning-b
dependency-table contradiction, writing-a carry,
browser-a driver-timeout fetch fallback, research-a
second-steer pre-emption, code-a2 own-artifact
repair extension — plus structural guards for the
on-device defects (Chrome-tabs pages, duplicate
lines, wallet unknown, paused dedupe)."""
import os
import unittest

from free_agent import browsertools, loop as loop_mod
from free_agent.loop import (
    _described_deliverable, _research_honest_candidate,
    number_contradiction)

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def _read(rel):
    with open(os.path.join(ROOT, rel)) as f:
        return f.read()


class PlanningBDependencyTable(unittest.TestCase):
    def test_dependency_cell_is_not_a_mapping(self):
        summary = (
            "| Step | Work | Depends on |\n"
            "| 3 | Build the tracker | 1, 2 |\n"
            "| 4 | Set referral mechanics | 1, 2 |")
        state = {
            "task_text": "Break 'launch a referral "
                         "programme' into ordered steps; "
                         "mark which steps depend on which.",
            "messages": [],
            "produced": [],
        }
        self.assertIsNone(
            number_contradiction(summary, state))

    def test_real_mapping_still_contradicts(self):
        # A genuine fee mapping against the working
        # still bounces (round-11 shape).
        state = {"task_text": "fee?", "messages": [
            {"role": "assistant", "content":
             "On $3,000: 0.5% × $3,000 = $15.00, but "
             "capped at $2.00 (since $15 > $2)"}]}
        bad = number_contradiction(
            "| $3,000 | $15.00 |", state)
        self.assertIsNotNone(bad)


class WritingACarry(unittest.TestCase):
    def test_outputs_do_not_stand_down_described_post(self):
        state = {
            "task_text": "Draft one X post (max 280 "
                         "characters) announcing that a "
                         "wallet app now supports sending "
                         "Bitcoin over Lightning.",
            "messages": [],
            "produced": ["x_post_draft.txt"],
            "task_dir": ROOT,
        }
        summary = ("Drafted one X post announcing that "
                   "the wallet supports sending Bitcoin "
                   "over Lightning. It is 97 characters, "
                   "has no giveaway or hashtag, and "
                   "makes no specific offer.")
        reason = _described_deliverable(
            state, summary, ["x_post_draft.txt"])
        self.assertIsNotNone(reason)

    def test_carried_post_passes(self):
        state = {
            "task_text": "Draft one X post announcing "
                         "Lightning support.",
            "messages": [],
            "produced": [],
            "task_dir": ROOT,
        }
        summary = ('"Our wallet now supports sending '
                   'Bitcoin over Lightning — faster, '
                   'cheaper payments for everyone."')
        self.assertIsNone(_described_deliverable(
            state, summary, []))


class BrowserAFetchFallback(unittest.TestCase):
    def test_html_to_text_keeps_figure(self):
        html = ("<html><head><style>x</style></head>"
                "<body><table><tr><td>Population</td>"
                "<td>15,945,912 (2023 estimate)</td>"
                "</tr></table><script>var a=1</script>"
                "</body></html>")
        text = browsertools._html_to_text(html)
        self.assertIn("15,945,912", text)
        self.assertNotIn("<td>", text)
        self.assertNotIn("var a", text)

    def test_fallback_wired_after_driver_timeout(self):
        src = _read("free_agent/browsertools.py")
        self.assertIn("round-33 browser-a", src)
        self.assertIn("_direct_fetch(url)", src)


class ResearchSecondSteer(unittest.TestCase):
    def test_earned_close_waits_for_second_steer(self):
        # Shape: date-demanded, searches empty, opens
        # blocked, unopened listing hosts remain, the
        # second steer unspent — the earned mid-run
        # honest close must not pre-empt it.
        steps = []
        for i in range(3):
            steps.append(loop_mod.Step(
                n=len(steps)+1, kind="tool", tool="web_search",
                args_summary="{}",
                result_summary="No live keyless search "
                               "route found"))
        for i in range(3):
            steps.append(loop_mod.Step(
                n=len(steps)+1, kind="tool",
                tool="web_search", args_summary="{}",
                result_summary="results"))
        steps.append(loop_mod.Step(
            n=len(steps)+1, kind="tool", tool="browser_open",
            args_summary="https://devpost.com/hackathons",
            result_summary="error: timed out"))
        state = {
            "task_text": "Find hackathons open right now "
                         "for solo online entry; give me "
                         "the ones with deadlines still "
                         "ahead, with the deadline for "
                         "each.",
            "steps": steps,
            "messages": [
                {"role": "user", "content":
                 "Tool result (web_search):\n"
                 "1. Hackathons — "
                 "https://example.org/hackathons\n"
                 "2. More — https://other.example.net/list"},
            ],
            "dated_second_steered": False,
            "dated_coverage_steered": True,
        }
        self.assertIsNone(_research_honest_candidate(
            state, earned_only=True))


class CodeA2RepairExtension(unittest.TestCase):
    def test_extension_wired(self):
        src = _read("free_agent/loop.py")
        self.assertIn("repair_extended", src)
        self.assertIn("OWN-ARTIFACT", src)


class OnDeviceStructuralGuards(unittest.TestCase):
    def test_no_fixed_lane_pool(self):
        gate = _read(
            "android/app/src/main/java/org/freeagent/"
            "app/TaskGate.kt")
        self.assertIn("BrowserResources", gate)
        self.assertIn("dormant", gate.lower())
        session = _read(
            "android/app/src/main/java/org/freeagent/"
            "app/BrowserSession.kt")
        self.assertNotIn(
            "(0 until TaskGate.MAX_LANES)", session)
        self.assertIn("installResourceProbe", session)

    def test_no_45s_lane_poll(self):
        runner = _read(
            "android/app/src/main/java/org/freeagent/"
            "app/TaskRunner.kt")
        self.assertNotIn("45_000L", runner)

    def test_duplicate_threshold_is_pair(self):
        transparency = _read(
            "android/app/src/main/java/org/freeagent/"
            "app/TaskTransparency.kt")
        self.assertIn("count >= 2", transparency)
        self.assertIn("countedStepLines", transparency)

    def test_wallet_warning_names_failures(self):
        wallet = _read(
            "android/app/src/main/java/org/freeagent/"
            "app/WalletSummary.kt")
        self.assertNotIn("Some balances didn't load", wallet)
        self.assertIn("not zeros", wallet)

    def test_paused_card_signature_dedupe(self):
        link = _read(
            "android/app/src/main/java/org/freeagent/"
            "app/ChatTaskLink.kt")
        self.assertIn("REPORTED_SIG_FIELD", link)
        self.assertIn("reportSignature", link)

    def test_version_bumped(self):
        gradle = _read("android/app/build.gradle")
        self.assertIn("versionCode 108", gradle)
        self.assertIn('versionName "1.0.85"', gradle)


if __name__ == "__main__":
    unittest.main()
