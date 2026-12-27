"""X batch2 (2026-12-27) slices: launch-gate web sweep, verification
evidence discipline, and the three design/taxonomy specs. Held-out
phrasings, not the trigger words verbatim where avoidable."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import skills

ROOT = os.path.join(os.path.dirname(__file__), "..")


def read(*parts):
    with open(os.path.join(ROOT, *parts)) as f:
        return f.read()


class Batch2PackTest(unittest.TestCase):
    def test_packs_load_no_refusals(self):
        packs, refused = skills.discover([skills.default_roots()[0]])
        self.assertEqual(refused, [])
        names = [p["name"] for p in packs]
        self.assertGreaterEqual(len(packs), 38)
        for want in ("launch-gate", "verification-proof"):
            self.assertIn(want, names)

    def test_heldout_selection(self):
        cases = {
            "the site goes live tomorrow, sweep it first": "launch-gate",
            "check cookie consent, the favicon and any broken links":
                "launch-gate",
            "our signup form needs validation and spam protection":
                "launch-gate",
            "pin the revision and verify the file hashes before "
            "submitting this evidence": "verification-proof",
            "make the audit reproducible with a hash manifest":
                "verification-proof",
        }
        for task, want in cases.items():
            names = [p["name"] for p in skills.select_skills(task)]
            self.assertIn(want, names, task)

    def test_launch_gate_web_sweep_content(self):
        text = read("skills", "launch-gate", "SKILL.md")
        for needle in ("cookie consent", "favicon", "alt text",
                       "contrast", "broken link", "spam",
                       "Fluid, TALA, Tra-ap", "client is public"):
            self.assertIn(needle, text)

    def test_verification_evidence_discipline(self):
        text = read("skills", "verification-proof", "SKILL.md")
        for needle in ("pin the revision", "Reproducible",
                       "manifest of file hashes", "DCO",
                       "declare AI assistance"):
            self.assertIn(needle, text)

    def test_cloudflare_spec_cautions(self):
        text = read("specs", "2026-12-27-cloudflare-domain-email-alerts.md")
        for needle in ("verified destination", "ImprovMX",
                       "Never delete", "design only",
                       "Never customer/user email"):
            self.assertIn(needle, text)

    def test_deepgram_spec_vault_only(self):
        text = read("specs", "2026-12-27-deepgram-optional-voice-route.md")
        for needle in ("never shipped", "brain stays keyless",
                       "vault", "Claim is in"):
            self.assertIn(needle, text)

    def test_taxonomy_exploit_factories_cut(self):
        text = read("specs", "2026-12-27-security-agent-taxonomy.md")
        for needle in ("Exploit factories", "Cut,", "audited individually",
                       "Nothing is installed"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
