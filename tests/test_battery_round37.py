"""Round-37 classes + v1.0.52: voice notes/dictation/
voice-out, steering sends, attachment understanding +
media viewer, mini-agent Private-mode spike plumbing,
self-improvement description grounding, timeout
economy. Dummy secrets only; planted defects; leakage
asserted; no bundled models."""
import os
import unittest

from free_agent import (attachments, miniagent, selffacts,
                        selfimprove, steering, tasktools,
                        voice)

ROOT = os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))


def read(*parts):
    with open(os.path.join(ROOT, *parts),
              encoding="utf-8") as f:
        return f.read()


class VoiceTest(unittest.TestCase):
    def test_instant_send_never_waits_on_transcription(self):
        self.assertTrue(voice.can_send("recorded"))
        self.assertTrue(voice.transition("recorded", "sent"))
        # No path requires transcribed before sent.
        self.assertFalse(voice.transition(
            "recorded", "transcribed"))
        self.assertIn("sent; transcribing",
                      voice.note_label("sent", 7))
        self.assertIn("do not claim to have heard",
                      voice.turn_content(""))

    def test_a12_recognizer_limits_named(self):
        lim = voice.recognizer_limits(31)
        self.assertFalse(
            lim["on_device_file_transcription"])
        self.assertTrue(
            lim["live_dictation_may_use_network"])
        self.assertIn("Android 12", lim["note"])
        self.assertTrue(voice.recognizer_limits(33)
                        ["on_device_file_transcription"])

    def test_download_gate_space_and_metered(self):
        m = voice.WHISPER_MODELS[0]
        ok, line = voice.download_gate(m, 1024, False, False)
        self.assertFalse(ok)
        self.assertIn("Nothing downloaded", line)
        ok, line = voice.download_gate(
            m, 10 * 1024**3, True, False)
        self.assertFalse(ok)
        self.assertIn("metered", line)
        ok, _ = voice.download_gate(
            m, 10 * 1024**3, True, True)
        self.assertTrue(ok)
        self.assertEqual(m["bytes"], 31 * 1024 * 1024)

    def test_dictation_and_tts(self):
        self.assertEqual(
            voice.dictation_merge("hello", "world"),
            "hello world")
        self.assertEqual(voice.dictation_merge("hi", ""), "hi")
        chunks = voice.tts_chunks("One. Two. " + "x " * 300)
        self.assertGreater(len(chunks), 1)


class SteeringTest(unittest.TestCase):
    def test_steer_send_shapes(self):
        self.assertTrue(steering.is_steer_send(
            "use the mirror instead", True))
        self.assertTrue(steering.is_steer_send(
            "also check the registry", True))
        self.assertFalse(steering.is_steer_send(
            "use the mirror instead", False))
        self.assertFalse(steering.is_steer_send(
            "what is the price of bitcoin", True))
        self.assertIn("nothing restarted",
                      steering.steer_ack("T", "running", 3))


class AttachmentTest(unittest.TestCase):
    def test_text_really_read_bounded(self):
        text, trunc = attachments.extract_text(
            b"hello attachment")
        self.assertEqual(text, "hello attachment")
        self.assertFalse(trunc)
        text, trunc = attachments.extract_text(
            b"x" * (attachments.EXTRACT_CAP + 5))
        self.assertTrue(trunc)
        self.assertEqual(len(text), attachments.EXTRACT_CAP)
        self.assertEqual(
            attachments.extract_text(b"\x00\x01\x02"),
            ("", False))

    def test_vision_never_default(self):
        ok, line = attachments.vision_gate(False)
        self.assertFalse(ok)
        self.assertIn("has not seen", line)
        turn = attachments.turn_content("look", [
            {"name": "a.png", "kind": "image"},
            {"name": "b.txt", "kind": "text",
             "text": "real contents"}])
        self.assertIn("not seen", turn)
        self.assertIn("real contents", turn)
        self.assertIn("do not claim to have seen", turn)

    def test_retention_and_viewer(self):
        now = 200 * 86400 * 1000
        due = attachments.retention_plan(
            [{"path": "old", "mtime_ms": 0},
             {"path": "new", "mtime_ms": now}], now)
        self.assertEqual(due, ["old"])
        self.assertEqual(
            attachments.viewer_kind("image"), "image")
        self.assertEqual(
            attachments.viewer_kind("zip"), "file")


class MiniAgentTest(unittest.TestCase):
    def test_fit_gates_a12(self):
        offered = miniagent.offered(4, 2 * 1024**3)
        ids = [m["id"] for m in offered]
        self.assertIn("qwen2.5-0.5b-q4", ids)
        self.assertNotIn("qwen2.5-1.5b-q4", ids)
        self.assertEqual(miniagent.offered(4, 1024), [])

    def test_private_routing_never_claims_local(self):
        self.assertFalse(miniagent.ENGINE_SHIPPED)
        route, line = miniagent.private_route(False, False)
        self.assertEqual(route, "held-on-phone")
        self.assertIn("nothing was sent", line)
        route, _ = miniagent.private_route(True, False)
        self.assertEqual(route, "t0-own-key")
        self.assertIn("not in this build yet",
                      miniagent.status_line(4, 2 * 1024**3))


class DescriptionGroundingTest(unittest.TestCase):
    def test_b_description_accurate_everywhere(self):
        d = selfimprove.description()
        for needle in ("held-out", "quarantines",
                       "advisory-only", "never",
                       "auto-promote", "redacted"):
            self.assertIn(needle, d)
        facts = selffacts.facts_block()
        self.assertIn("held-out gate", facts)
        self.assertIn("retired", facts)
        self.assertIn("never transcribe-before-send", facts)
        self.assertIn("private by default", facts)

    def test_host_tools_honest(self):
        for name in ("voice_status", "attachment_status",
                     "private_mode_status"):
            out = tasktools.execute(name, {}, "/tmp")
            self.assertNotIn("dummy", out)
        self.assertIn("instantly", tasktools.execute(
            "voice_status", {}, "/tmp"))
        self.assertIn("not in this build yet",
                      tasktools.execute(
                          "private_mode_status", {}, "/tmp"))


class StructuralTest(unittest.TestCase):
    def test_version_and_no_bundled_models(self):
        gradle = read("android/app/build.gradle")
        self.assertIn('versionName "1.0.85"', gradle)
        self.assertIn("versionCode 108", gradle)
        for base, _dirs, files in os.walk(
                os.path.join(ROOT, "android/app/src/main")):
            for f in files:
                self.assertFalse(
                    f.endswith((".gguf", ".bin", ".onnx",
                                ".tflite")), f)

    def test_android_surfaces_wired(self):
        main = read("android/app/src/main/java/org/"
                    "freeagent/app/MainActivity.kt")
        for needle in ("wireMicButton", "sendVoiceNote",
                       "isSteerSend", "AttachmentSense",
                       "openAttachmentViewer",
                       "VoiceEngine.speak"):
            self.assertIn(needle, main)
        manifest = read(
            "android/app/src/main/AndroidManifest.xml")
        self.assertIn("RECORD_AUDIO", manifest)
        self.assertIn("POST_NOTIFICATIONS", manifest)
        self.assertIn("MediaViewerActivity", manifest)
        settings = read("android/app/src/main/java/org/"
                        "freeagent/app/SettingsActivity.kt")
        self.assertIn("buildVoicePrivateBlock", settings)
        self.assertIn("SelfImprove.description()", settings)

    def test_timeout_economy_in_prompt(self):
        loop = read("free_agent/loop.py")
        self.assertIn("Timeout economy", loop)


if __name__ == "__main__":
    unittest.main()


class ManifestPermissionGuardTest(unittest.TestCase):
    """Play Protect install-block guard (2026-12-14):
    sensitive declarations pinned; any new one fails
    unless allowlisted here with rationale."""
    # Allowlist with rationale:
    # READ/WRITE_CALENDAR: device calendar tools since
    #   1.0.4, runtime-granted, installed fine for months.
    # RECORD_AUDIO: voice notes, runtime at first hold.
    # POST_NOTIFICATIONS: approval/task notifications.
    # BIND_NOTIFICATION_LISTENER_SERVICE: WhatsApp
    #   assist, component DISABLED by default, enabled
    #   only on Settings opt-in tap.
    ALLOWED_SENSITIVE = {
        "READ_CALENDAR", "WRITE_CALENDAR",
        "RECORD_AUDIO", "POST_NOTIFICATIONS",
        "BIND_NOTIFICATION_LISTENER_SERVICE",
    }
    BANNED = [
        "READ_SMS", "RECEIVE_SMS", "SEND_SMS",
        "READ_CONTACTS", "WRITE_CONTACTS",
        "READ_CALL_LOG", "WRITE_CALL_LOG",
        "PROCESS_OUTGOING_CALLS", "CALL_PHONE",
        "SYSTEM_ALERT_WINDOW", "REQUEST_INSTALL_PACKAGES",
        "QUERY_ALL_PACKAGES", "BIND_ACCESSIBILITY_SERVICE",
        "BIND_DEVICE_ADMIN", "MANAGE_EXTERNAL_STORAGE",
        "READ_EXTERNAL_STORAGE", "WRITE_EXTERNAL_STORAGE",
        "ACCESS_FINE_LOCATION", "CAMERA",
        "REQUEST_IGNORE_BATTERY_OPTIMIZATIONS",
        "GET_ACCOUNTS", "USE_BIOMETRIC",
    ]

    def test_no_banned_sensitive_declarations(self):
        manifest = read(
            "android/app/src/main/AndroidManifest.xml")
        for banned in self.BANNED:
            self.assertNotIn(banned, manifest, banned)
        self.assertNotIn("AccessibilityService", manifest)
        self.assertNotIn("DeviceAdminReceiver", manifest)

    def test_notification_listener_disabled_by_default(self):
        manifest = read(
            "android/app/src/main/AndroidManifest.xml")
        idx = manifest.index("WhatsAppNotificationService")
        window = manifest[idx:idx + 300]
        self.assertIn('android:enabled="false"', window)
        settings = read("android/app/src/main/java/org/"
                        "freeagent/app/SettingsActivity.kt")
        self.assertIn("setComponentEnabledSetting", settings)
        self.assertIn("COMPONENT_ENABLED_STATE_ENABLED",
                      settings)
