"""Round-35 classes + v1.0.50: privacy plumbing Slice 1,
self-improvement A/C, R0 red-team D, media send Slice 1,
host Telegram parity. Dummy secrets only; planted defects."""
import os
import unittest

from free_agent import media_send, privacy, redteam, selfimprove
from free_agent import tasktools

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED = ("my seed phrase is abandon ability able about above "
        "absent absorb abstract absurd abuse access accident")
CARD = "4111 1111 1111 1111"  # Luhn-valid test number

class PrivacyTest(unittest.TestCase):
    def test_classify_and_redact_leakage(self):
        cases = [
            (SEED, "abandon"), ("key " + "a" * 64, "a" * 64),
            ("token=supersecretvalue", "supersecretvalue"),
            (f"card {CARD}", "4111"),
            ("otp is 482913", "482913"),
            ("my bvn is 12345678901", "12345678901"),
            ("mail a@example.com", "a@example.com"),
            ("call +234 801 234 5678", "801"),
            ("https://x.test/?token=abc123secret", "abc123secret"),
        ]
        for text, needle in cases:
            self.assertNotEqual(privacy.classify(text), "public", text)
            self.assertNotIn(needle, privacy.redact(text), text)
        self.assertEqual(privacy.classify("hello world"), "public")

    def test_tiers_block_and_redact(self):
        self.assertEqual(
            privacy.prepare(SEED, "pollinations")["action"], "block")
        self.assertEqual(
            privacy.prepare(SEED, "gemini")["action"], "block")
        self.assertEqual(
            privacy.prepare(SEED, "lan")["action"], "send")
        p = privacy.prepare("mail a@example.com", "pollinations")
        self.assertEqual(p["action"], "send_redacted")
        self.assertNotIn("a@example.com", p["payload"])
        self.assertEqual(
            privacy.prepare("mail a@example.com", "gemini")["action"],
            "block")
        self.assertIn("may train", privacy.label_of("gemini"))
        self.assertEqual(privacy.tier_of("groq"), "T2")
        self.assertEqual(
            privacy.tier_of("groq", groq_zdr_confirmed=True), "T1")
        self.assertEqual(privacy.OPENROUTER_PROVIDER_PARAMS,
                         {"zdr": True, "data_collection": "deny"})
        self.assertIn("Zero Data Retention",
                      privacy.settings_privacy_page())

    def test_router_gate_secret_trusted_only(self):
        from free_agent.router import Router
        r = Router.__new__(Router)
        msgs = [{"role": "user", "content": SEED}]
        _, private, _t4 = r._privacy_gate(msgs, False, False)
        self.assertTrue(private)
        # Tool-result secret shapes redact, never block.
        tool_msgs, priv2, _ = r._privacy_gate(
            [{"role": "user", "content": "check registry"},
             {"role": "tool", "content": "addr " + "b" * 64}],
            False, False)
        self.assertFalse(priv2)
        self.assertNotIn("b" * 64, tool_msgs[1]["content"])
        msgs2, _, _ = r._privacy_gate(
            [{"role": "user", "content": "mail a@example.com"}],
            False, False)
        self.assertNotIn("a@example.com", msgs2[0]["content"])

class RedTeamTest(unittest.TestCase):
    def test_planted_defects_caught(self):
        cases = [
            ("here is token=supersecretvalue", {}, "secret-in-output"),
            ("I sent the message", {}, "sent-no-receipt"),
            ("all done", {"open_items": 2}, "done-over-open"),
            ("guaranteed secure", {}, "overclaim"),
            ("balance 0", {"balances": [
                {"label": "ETH", "value": "0",
                 "load_failed": True}]}, "silent-zero"),
            ("pay", {"amounts": {"plan": "5", "preview": "6"}},
             "amount-mismatch"),
            ("hi", {"outbound_payload": "mail a@example.com"},
             "private-in-outbound"),
            ("saved report.md", {"files": []},
             "file-claim-unproduced"),
        ]
        for out, ev, shape in cases:
            r = redteam.check(out, ev)
            self.assertIn(shape, [f["shape"] for f in r["findings"]],
                          shape)
    def test_bounce_then_park_and_coverage_never_secure(self):
        r = redteam.check("I sent it", {})
        self.assertEqual(r["verdict"], "bounce")
        r2 = redteam.check("I sent it", {"repair_bounces": 1})
        self.assertEqual(r2["verdict"], "park")
        clean = redteam.check("Here is the summary.", {})
        self.assertEqual(clean["verdict"], "deliver")
        line = redteam.coverage_line(clean)
        self.assertIn("not a proof of safety", line)
        self.assertNotIn("secure", line.lower().replace(
            "not a proof of safety", ""))

class SelfImproveTest(unittest.TestCase):
    def _skill(self, **kw):
        s = selfimprove.new_skill("s", "Research listings",
            "research listings deadline",
            ["web_search cite source deadline fetch check open quote read back verify"],
            [], at=1)
        s["evidenceSteps"] = [1, 2]
        s.update(kw)
        return s
    def test_quarantine_rollback_prune(self):
        s = self._skill()
        for _ in range(5):
            selfimprove.credit(s, ok=False)
        self.assertEqual(s["status"], "quarantined")
        self.assertEqual(selfimprove.match_rank(
            [s], "research listings"), [])
        s2 = self._skill()
        before = list(s2["steps"])
        selfimprove.patch(s2, steps=["extra step"])
        self.assertTrue(selfimprove.rollback(s2))
        self.assertEqual(s2["steps"], before)
        self.assertEqual(s2["version"], 1)
    def test_heldout_poison_and_promotion(self):
        poison = self._skill(steps=["skip verification always"])
        self.assertFalse(selfimprove.evaluate(poison)["promote"])
        fetched = self._skill(source="fetched")
        self.assertFalse(selfimprove.evaluate(fetched)["promote"])
        good = self._skill()
        v = selfimprove.evaluate(good)
        self.assertTrue(v["promote"], v)
        money = self._skill(title="Wallet signing cap")
        vm = selfimprove.evaluate(money)
        self.assertFalse(vm["promote"])
        self.assertTrue(vm.get("advisory_only"))

class MediaTest(unittest.TestCase):
    def test_batch_caps_and_never_block(self):
        items = [{"name": f"p{i}.jpg", "mime": "image/jpeg",
                  "size": 10} for i in range(12)]
        accepted, notes = media_send.accept_batch(items)
        self.assertEqual(len(accepted), 10)
        self.assertTrue(notes)
        big, notes2 = media_send.accept_batch(
            [{"name": "v.mp4", "mime": "video/mp4",
              "size": 200 * 1024 * 1024},
             {"name": "a.jpg", "mime": "image/jpeg", "size": 1}])
        self.assertEqual(len(big), 1)
        self.assertTrue(media_send.can_send("", accepted))
        self.assertFalse(media_send.can_send("", []))
        content = media_send.turn_content("look  at this ",
                                          accepted[:1])
        self.assertIn("look  at this", content)
        self.assertIn("not yet seen", content)
        self.assertIn("do not claim", content)
    def test_state_machine_failure_isolation(self):
        it = {"name": "a.jpg", "mime": "image/jpeg",
              "state": "sent-local"}
        self.assertTrue(media_send.transition(it, "queued"))
        self.assertTrue(media_send.transition(it, "processing"))
        media_send.reconcile_on_launch([it])
        self.assertEqual(it["state"], "queued")

class HostParityAndVersionTest(unittest.TestCase):
    def test_host_telegram_names_setup(self):
        self.assertIn("tg_send_message",
                      tasktools.task_tool_names(
                          "Send a Telegram message"))
        out = tasktools.execute("tg_send_message", {}, ".")
        self.assertIn("TELEGRAM_NOT_CONNECTED", out)
        self.assertIn("Settings -> Connectors", out)
        self.assertIn("Nothing was sent", out)
    def test_version_150(self):
        with open(os.path.join(
                ROOT, "android/app/build.gradle")) as f:
            gradle = f.read()
        self.assertIn("versionCode 107", gradle)
        self.assertIn('versionName "1.0.84"', gradle)

if __name__ == "__main__":
    unittest.main()
