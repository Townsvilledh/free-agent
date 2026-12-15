"""Round-40 classes + v1.0.55: native engine source
pin into proven dispatch lane + dispatch-proven
wording, research timeout economy, format-a bare
JSON, schedule-a DST contradiction, code-a open item.
Dummy secrets only; manifest guard keep-list."""
import os
import time
import unittest

from free_agent import loop, miniagent, selffacts

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


FORMAT_TASK = (
    "Give me a JSON object with exactly the keys "
    "name, chain, amount for: 2.5 SOL belonging to "
    "Adaeze on Solana. Nothing else in your reply "
    "but the JSON.")


class FormatBareJsonTest(unittest.TestCase):
    def test_fenced_bare_json_not_malformed(self):
        call, err = loop.parse_text_tool_call(
            '```json\n{"name": "Adaeze", '
            '"chain": "Solana", "amount": 2.5}\n```')
        self.assertIsNone(call)
        self.assertIsNone(err)

    def test_bare_json_reply_fenced_and_repaired(self):
        state = {"task_text": FORMAT_TASK}
        for reply in (
                '```json\n{"name": "Adaeze", '
                '"chain": "Solana", "amount": 2.5}\n```',
                '{"name": "Adaeze", "chain": '
                '"Solana", "amount": 2.5,}',
                "{'name': 'Adaeze', 'chain': "
                "'Solana', 'amount': 2.5}",
                '{name: "Adaeze", chain: "Solana", '
                'amount: 2.5}'):
            out = loop._bare_json_reply(state, reply)
            self.assertIsNotNone(out, reply)
            self.assertIn('"amount": 2.5', out)

    def test_malformed_defect_named(self):
        state = {"task_text": FORMAT_TASK}
        defect = loop._format_reply_defect(
            state, '{"name": "Adaeze" "chain": 1}')
        self.assertIsNotNone(defect)
        self.assertIn("does not parse", defect)


class ScheduleDstTest(unittest.TestCase):
    def test_dst_transition_not_contradiction(self):
        summary = (
            "- **London (GMT): 16:00-17:00 on "
            "28 November 2026**\n"
            "On 28 Nov 2026, London (Europe/London) "
            "is on GMT (UTC+0) — DST ended "
            "25 Oct 2026 — so London is one hour "
            "behind Lagos.")
        self.assertIsNone(
            loop.combine_contradiction(summary))

    def test_same_fact_two_dates_still_contradicts(self):
        summary = (
            "London workshop 28 November 2026. "
            "London workshop 25 October 2026.")
        self.assertIsNotNone(
            loop.combine_contradiction(summary))


class CodeOpenItemTest(unittest.TestCase):
    def test_wrapper_green_steer_grade(self):
        src = read("free_agent/loop.py")
        self.assertIn("_wrapper_green_code", src)
        self.assertIn("plan_note done=[that item]", src)
        self.assertIn("do not re-verify it", src)


class ResearchEconomyTest(unittest.TestCase):
    def test_prompt_source_budget(self):
        src = read("free_agent/loop.py")
        self.assertIn("Source budget: at most 3 "
                      "searches and 4 page opens", src)
        self.assertIn("route latency is wall", src)

    def test_latency_coverage_close(self):
        steps = []
        for i in range(3):
            steps.append({
                "n": i + 1, "kind": "tool",
                "tool": "web_search",
                "result_full":
                "1. Alpha Jam — https://alpha.example/jam\n"
                "2. Beta Jam — https://beta.example/jam\n"})
        state = {
            "task_text": "Find hackathons open right "
                         "now; deadline for each",
            "steps": steps, "messages": [],
            "started_at": time.time() - 500}
        cand = loop._research_honest_candidate(
            state, earned_only=True)
        self.assertIsNotNone(cand)
        self.assertIn("deadline not shown", cand[0])
        self.assertIn("Enumeration", cand[0])
        self.assertIn("No deadline is claimed", cand[0])


class NativePinTest(unittest.TestCase):
    def test_workflow_pinned_source(self):
        wf = read(".forgejo/workflows/native-lane.yml")
        self.assertIn("workflow_dispatch", wf)
        self.assertIn(miniagent.LLAMA_COMMIT, wf)
        self.assertIn(miniagent.WHISPER_COMMIT, wf)
        self.assertIn("ndk;26.3.11579264", wf)
        self.assertIn("arm64-v8a", wf)
        self.assertIn("armeabi-v7a", wf)
        self.assertIn("MIT", wf)
        self.assertIn("EVIDENCE.txt", wf)
        for base, _dirs, files in os.walk(
                os.path.join(ROOT, "android")):
            for f in files:
                self.assertFalse(f.endswith(".so"), f)

    def test_wording_dispatch_proven(self):
        self.assertFalse(miniagent.ENGINE_SHIPPED)
        line = miniagent.status_line(4, 2 * 1024**3)
        self.assertIn("dispatch-proven", line)
        self.assertIn("9696023", line)
        self.assertNotIn("lane unproven", line)
        self.assertIn("dispatch-proven",
                      selffacts.facts_block())
        kt = read("android/app/src/main/java/org/"
                  "freeagent/app/PrivateMode.kt")
        self.assertIn("dispatch-proven", kt)
        self.assertIn(miniagent.LLAMA_COMMIT, kt)
        self.assertIn(miniagent.WHISPER_COMMIT, kt)
        self.assertNotIn("unproven until it runs", kt)


class VersionTest(unittest.TestCase):
    def test_v155(self):
        gradle = read("android/app/build.gradle")
        self.assertIn("versionCode 78", gradle)
        self.assertIn('versionName "1.0.55"', gradle)


if __name__ == "__main__":
    unittest.main()
