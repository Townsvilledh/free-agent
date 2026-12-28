"""Round-39 classes + v1.0.54: research-a deadline
extraction under listing walls, transcript grounding,
planning-a finish-over-open-plan, native lane dispatch.
Dummy secrets only; manifest guard keep-list."""
import os
import unittest

from free_agent import (loop, selffacts, tasktools,
                        transcriptfacts)

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


class TranscriptGroundingTest(unittest.TestCase):
    def test_description_canonical_no_invented_db(self):
        d = transcriptfacts.description()
        for needle in ("RecyclerView",
                       "TranscriptAdapter",
                       "only visible bubbles attach",
                       "onViewRecycled", "near the bottom",
                       "Latest pill",
                       "do not invent one"):
            self.assertIn(needle, d)

    def test_tool_offered_and_answers(self):
        names = tasktools.task_tool_names(
            "Explain your chat transcript rendering: "
            "how do long chats scroll?")
        self.assertIn("transcript_status", names)
        out = tasktools.execute(
            "transcript_status", {}, "/tmp")
        self.assertIn("TRANSCRIPT_STATUS", out)
        self.assertIn("RecyclerView", out)

    def test_selffacts_settings_android_mirror(self):
        self.assertIn("RecyclerView",
                      selffacts.facts_block())
        kt = read("android/app/src/main/java/org/"
                  "freeagent/app/TranscriptFacts.kt")
        self.assertIn("fun description()", kt)
        self.assertIn("RecyclerView", kt)
        settings = read(
            "android/app/src/main/java/org/freeagent/"
            "app/SettingsActivity.kt")
        self.assertIn("TranscriptFacts.description()",
                      settings)
        facts = read("android/app/src/main/java/org/"
                     "freeagent/app/SelfFacts.kt")
        self.assertIn("RecyclerView", facts)


class ResearchDeadlineTest(unittest.TestCase):
    def test_prompt_frontier(self):
        src = read("free_agent/loop.py")
        for needle in ("CURRENT year/month",
                       "individual item pages",
                       "alternate official mirror",
                       "snippet-sourced",
                       "enumeration is complete",
                       "deadline-free finish",
                       "Today is"):
            self.assertIn(needle, src)

    def test_submission_deadline_field_extracted(self):
        state = {"task_text": "hackathons deadlines",
                 "messages": [], "steps": [{
                     "tool": "browser_open",
                     "result_full":
                     "URL: https://example.org/item\n"
                     "Title: Solo Jam\n"
                     "Submission deadline: "
                     "5 January 2027\n"}]}
        items = loop._dated_listing_items(state)
        self.assertTrue(items)
        self.assertIn("2027", items[0][1])

    def test_deadline_free_finish_bounces_once(self):
        # Replay round-39 #2 shape: one stale listing
        # opened, distinct listing hosts unopened,
        # deadline-free finish.
        agent = loop.TaskLoop.__new__(loop.TaskLoop)
        agent.finish_guard = None
        state = {
            "task_text": "Find hackathons open right "
                         "now; deadline for each",
            "plan": [], "plan_bounces": 0,
            "research_bounces": 0,
            "messages": [], "steps": [
                {"tool": "web_search",
                 "result_full":
                 "1. Find Hackathon Online — "
                 "https://www.hackathon.com/online\n"
                 "2. New hackathons Devpost — "
                 "https://devpost.com/hackathons\n"},
                {"tool": "browser_open",
                 "args_summary":
                 "url='https://www.hackathon.com/online'",
                 "result_full":
                 "URL: https://www.hackathon.com/online\n"
                 "Title: Find Hackathon\n"
                 "No deadline field here.\n"}]}
        summary = ("The listing shows no deadline "
                   "field; deadline not shown.")
        rej, _c, park = agent._check_finish(
            state, {"summary": summary, "outputs": []})
        self.assertIsNotNone(rej)
        self.assertIn("devpost.com", rej)
        self.assertIn("individual item pages", rej)
        self.assertIsNone(park)
        # Second identical finish: bounce spent, the
        # honest coverage finish is not bounced again
        # by this gate.
        rej2, _c2, _p2 = agent._check_finish(
            state, {"summary": summary, "outputs": []})
        if rej2:
            self.assertNotIn("still unopened", rej2)


class PlanningFinishTest(unittest.TestCase):
    def test_bounce_names_done_marking_path(self):
        src = read("free_agent/loop.py")
        self.assertIn("mark it done with plan_note",
                      src)
        self.assertIn("deliverable content", src)
        self.assertIn("zero open", src)
        self.assertIn("mark each done in plan_note",
                      src)


class NativeLaneDispatchTest(unittest.TestCase):
    def test_workflow_dispatch_only_pinned(self):
        wf = read(".forgejo/workflows/native-lane.yml")
        self.assertIn("workflow_dispatch", wf)
        self.assertIn("ndk;26.3.11579264", wf)
        self.assertIn("arm64-v8a", wf)
        self.assertIn("armeabi-v7a", wf)
        # No vendored .so in the repo/APK tree.
        for base, _dirs, files in os.walk(
                os.path.join(ROOT, "android")):
            for f in files:
                self.assertFalse(
                    f.endswith(".so"), f)


class VersionTest(unittest.TestCase):
    def test_v154(self):
        gradle = read("android/app/build.gradle")
        self.assertIn("versionCode 117", gradle)
        self.assertIn('versionName "1.0.94"', gradle)


if __name__ == "__main__":
    unittest.main()
