"""Round-38 classes + v1.0.53: steering description
grounding + probe strength, transcript RecyclerView,
native-engine lane evaluation, live vision opt-in,
research/planning timeout frontier. Dummy secrets
only; manifest guard keep-list; no bundled models."""
import os
import unittest

from free_agent import (attachments, manifestfacts,
                        miniagent, selffacts,
                        steering, tasktools)

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


class SteeringGroundingTest(unittest.TestCase):
    def test_description_canonical(self):
        d = steering.description()
        for needle in ("pendingSteers", "next step",
                       "nothing is restarted",
                       "not a new task", "not a kill",
                       "no task running"):
            self.assertIn(needle, d)

    def test_steering_status_tool_offered_and_answers(self):
        names = tasktools.task_tool_names(
            "A task is running and I send 'use the "
            "mirror instead'. What happens?")
        self.assertIn("steering_status", names)
        out = tasktools.execute(
            "steering_status", {}, "/tmp")
        self.assertIn("pendingSteers", out)
        self.assertIn("nothing is restarted", out)

    def test_selffacts_and_android_mirror(self):
        facts = selffacts.facts_block()
        self.assertIn("pendingSteers", facts)
        kt = read("android/app/src/main/java/org/"
                  "freeagent/app/TaskSteer.kt")
        self.assertIn("fun description()", kt)
        self.assertIn("pendingSteers", kt)
        settings = read("android/app/src/main/java/org/"
                        "freeagent/app/SettingsActivity.kt")
        self.assertIn("TaskSteer.description()", settings)


class TranscriptRecyclerViewTest(unittest.TestCase):
    def test_recyclerview_wired_no_scrollview(self):
        main = read("android/app/src/main/java/org/"
                    "freeagent/app/MainActivity.kt")
        self.assertIn("TranscriptAdapter", main)
        self.assertIn("LinearLayoutManager", main)
        self.assertNotIn("ScrollView", main)
        self.assertNotIn("transcript.addView", main)
        layout = read("android/app/src/main/res/layout/"
                      "activity_main.xml")
        self.assertIn("RecyclerView", layout)
        self.assertNotIn("ScrollView", layout)
        adapter = read("android/app/src/main/java/org/"
                       "freeagent/app/TranscriptAdapter.kt")
        self.assertIn("onViewRecycled", adapter)
        math = read("android/app/src/main/java/org/"
                    "freeagent/app/TranscriptMath.kt")
        self.assertIn("isNearBottom", math)


class NativeLaneTest(unittest.TestCase):
    def test_evaluation_honest(self):
        ev = miniagent.native_lane_evaluation()
        self.assertFalse(ev["engine_shipped"])
        lanes = " ".join(o["lane"] + o["verdict"]
                         for o in ev["options"])
        self.assertIn("pinned-NDK", lanes)
        self.assertIn("dispatch-proven", lanes)
        self.assertIn("banned", lanes)
        self.assertIn("dispatch-proven",
                      miniagent.status_line(
                          4, 2 * 1024**3))
        wf = read(".forgejo/workflows/native-lane.yml")
        self.assertIn("workflow_dispatch", wf)
        self.assertIn("ndk;26.3.11579264", wf)
        self.assertNotIn("push:", wf)


class VisionOptInTest(unittest.TestCase):
    def test_gate_all_three_conditions(self):
        ok, line = attachments.vision_route_gate(
            False, True)
        self.assertFalse(ok)
        self.assertIn("not seen", line)
        ok, line = attachments.vision_route_gate(
            True, False)
        self.assertFalse(ok)
        self.assertIn("no own Groq key", line)
        ok, line = attachments.vision_route_gate(
            True, True, private_content=True)
        self.assertFalse(ok)
        self.assertIn("Private content", line)
        ok, line = attachments.vision_route_gate(True, True)
        self.assertTrue(ok)
        self.assertIn("llama-4-scout", line)
        self.assertIn("background", line)

    def test_android_vision_engine_opt_in(self):
        eng = read("android/app/src/main/java/org/"
                   "freeagent/app/VisionEngine.kt")
        self.assertIn("vision_opt_in", eng)
        self.assertIn("apikey.groq", eng)
        self.assertIn("VISION_MODEL", eng)
        self.assertNotIn("dummy", eng)
        settings = read("android/app/src/main/java/org/"
                        "freeagent/app/SettingsActivity.kt")
        self.assertIn("VisionEngine.setOptedIn", settings)
        main = read("android/app/src/main/java/org/"
                    "freeagent/app/MainActivity.kt")
        self.assertIn("VisionEngine.describe", main)
        self.assertIn("VISION_ROUTE_LABEL", main)


class FrontierAndGuardTest(unittest.TestCase):
    def test_research_planning_frontier_in_prompt(self):
        loop = read("free_agent/loop.py")
        self.assertIn("individual item pages", loop)
        self.assertIn("deadline not shown", loop)
        self.assertIn("open named page directly", loop)

    def test_version_and_no_bundled_models(self):
        gradle = read("android/app/build.gradle")
        self.assertIn('versionName "1.0.88"', gradle)
        self.assertIn("versionCode 111", gradle)
        for base, _d, files in os.walk(os.path.join(
                ROOT, "android/app/src/main")):
            for f in files:
                self.assertFalse(f.endswith(
                    (".gguf", ".bin", ".onnx", ".tflite",
                     ".so")), f)

    def test_manifest_status_grounding(self):
        d = manifestfacts.description()
        self.assertIn("enabled=false", d)
        self.assertIn("cannot be guaranteed", d)
        names = tasktools.task_tool_names(
            "Explain your manifest and Play Protect")
        self.assertIn("manifest_status", names)
        out = tasktools.execute(
            "manifest_status", {}, "/tmp")
        self.assertIn("disabled by default", out)
        kt = read("android/app/src/main/java/org/"
                  "freeagent/app/ManifestFacts.kt")
        self.assertIn("enabled=false", kt)

    def test_manifest_guard_keep_list(self):
        manifest = read(
            "android/app/src/main/AndroidManifest.xml")
        for banned in ("READ_SMS", "READ_CONTACTS",
                       "SYSTEM_ALERT_WINDOW",
                       "REQUEST_INSTALL_PACKAGES",
                       "QUERY_ALL_PACKAGES",
                       "BIND_ACCESSIBILITY_SERVICE",
                       "REQUEST_IGNORE_BATTERY_"
                       "OPTIMIZATIONS", "CAMERA"):
            self.assertNotIn(banned, manifest, banned)
        idx = manifest.index("WhatsAppNotificationService")
        self.assertIn('android:enabled="false"',
                      manifest[idx:idx + 300])


if __name__ == "__main__":
    unittest.main()
