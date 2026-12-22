"""v1.0.68 privacy completion (Ethuram 21 Dec: "Why is
privacy waiting"). Held-out fixtures: classification +
redaction expansion, per-route prepare_messages (the
fallback-spill fix), consent payload identity, T4
exclusion in the host router, OpenRouter ZDR trust."""
import unittest

from free_agent import privacy
from free_agent.config import Config, ProviderCfg
from free_agent.router import Router

SEED = ("seed phrase: abandon ability able about above "
        "absent absorb abstract absurd abuse access accident")
HELD_OUT = [
    ("my password is hunter2x", "hunter2x"),
    ("482913 is my code", "482913"),
    ("backup phrase abandon ability able about above absent "
     "absorb abstract absurd abuse access accident", "abandon"),
    ("token AbC123xYz9QwErTyUiOpAsDfGhJkLzXcVbNm",
     "AbC123xYz9QwErTyUiOpAsDfGhJkLzXcVbNm"),
    ("-----BEGIN PRIVATE KEY-----\nabc123\n"
     "-----END PRIVATE KEY-----", "abc123"),
    ("sort code 04-06-75 please", "04-06-75"),
    ("address: 16 Ben Oyeka Street, Lagos", "Ben Oyeka"),
    ("call +234 801 234 5678", "801"),
    ("bvn 22212345678", "22212345678"),
]

class TestHeldOut(unittest.TestCase):
    def test_classify_and_redact(self):
        for text, needle in HELD_OUT:
            self.assertNotEqual(privacy.classify(text),
                                privacy.PUBLIC, text)
            self.assertNotIn(needle, privacy.redact(text), text)

    def test_public_stays_public(self):
        for text in ("hello world", "what is bitcoin",
                     "commit 537f92c shipped"):
            self.assertEqual(privacy.classify(text),
                             privacy.PUBLIC, text)

class TestPrepareMessages(unittest.TestCase):
    def msgs(self, user, tool=None):
        m = [{"role": "system", "content": "sys"},
             {"role": "user", "content": user}]
        if tool:
            m.append({"role": "tool", "content": tool})
        return m

    def test_secret_user_blocked_public_and_maytrain(self):
        for route in ("pollinations", "horde", "gemini",
                      "groq", "cerebras", "agentrouter"):
            p = privacy.prepare_messages(self.msgs(SEED), route)
            self.assertEqual(p["action"], "block", route)
            self.assertEqual(p["messages"], [], route)

    def test_secret_user_allowed_t0_t1_only(self):
        for route in ("lan", "local-ollama", "openrouter"):
            p = privacy.prepare_messages(self.msgs(SEED), route)
            self.assertEqual(p["action"], "send", route)
        # Groq is T1 only after user confirms ZDR.
        self.assertEqual(privacy.prepare_messages(
            self.msgs(SEED), "groq")["action"], "block")
        self.assertEqual(privacy.prepare_messages(
            self.msgs(SEED), "groq",
            groq_zdr_confirmed=True)["action"], "send")

    def test_personal_redacted_public_blocked_maytrain(self):
        m = self.msgs("mail me at a@example.com")
        p = privacy.prepare_messages(m, "pollinations")
        self.assertEqual(p["action"], "send_redacted")
        self.assertNotIn("a@example.com",
                         p["messages"][1]["content"])
        self.assertEqual(privacy.prepare_messages(
            m, "gemini")["action"], "block")

    def test_tool_secret_spans_redacted_not_blocked(self):
        m = self.msgs("summarise this page",
                      tool="Tool result: contact a@example.com")
        p = privacy.prepare_messages(m, "pollinations")
        self.assertEqual(p["action"], "send_redacted")
        self.assertNotIn("a@example.com",
                         p["messages"][2]["content"])
        self.assertEqual(privacy.prepare_messages(
            m, "gemini")["action"], "block")

    def test_allowed_tiers_and_consent_identity(self):
        self.assertEqual(privacy.allowed_tiers("secret"),
                         ("T0", "T1"))
        self.assertNotIn("T4", privacy.allowed_tiers("personal"))
        payload = privacy.consent_payload(SEED)
        self.assertNotIn("abandon", payload)
        self.assertEqual(payload, privacy.redact(SEED))

class TestRouterT4Exclusion(unittest.TestCase):
    def router(self):
        cfg = Config()
        cfg.providers = [
            ProviderCfg("gemini-free", "https://x", "",
                        ["m"], trusted_for_private=False,
                        enabled=True),
            ProviderCfg("pollinations", "https://y", "",
                        ["m"], trusted_for_private=False,
                        enabled=True),
        ]
        seen = []
        def transport(p, messages):
            seen.append((p.name, messages))
            return 200, "ok", None
        return Router(cfg, transport=transport), seen

    def test_personal_never_reaches_gemini(self):
        r, seen = self.router()
        out = r.chat([{"role": "user",
                       "content": "mail a@example.com"}])
        self.assertEqual(out["provider"], "pollinations")
        self.assertTrue(all(n != "gemini-free" for n, _ in seen))
        self.assertNotIn("a@example.com",
                         seen[0][1][0]["content"])

    def test_secret_blocked_without_trusted(self):
        r, seen = self.router()
        with self.assertRaises(Exception):
            r.chat([{"role": "user", "content": SEED}])
        self.assertEqual(seen, [])

if __name__ == "__main__":
    unittest.main()
