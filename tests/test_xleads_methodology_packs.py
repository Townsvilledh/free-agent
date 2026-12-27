"""X-lead methodology packs (27 Dec 2026): bug-bounty discipline extended
with scope/PoC/principal-at-risk/coordinated-disclosure patterns, and
trend-watch extended with the personal intelligence briefing radar.
Own-written, deduped into existing packs; no new pack, no code taken."""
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


class XLeadMethodologyPackTest(unittest.TestCase):
    def test_heldout_selection_phrasings(self):
        cases = {
            "validate this proof of concept before I submit the bounty report":
                "bug-bounty-discipline",
            "write the private security advisory for this contract flaw":
                "bug-bounty-discipline",
            "how long do we wait under coordinated disclosure?":
                "bug-bounty-discipline",
            "build me a daily briefing from my interests":
                "trend-watch",
            "set up an interest radar over GitHub and the news":
                "trend-watch",
        }
        for task, want in cases.items():
            names = [p["name"] for p in skills.select_skills(task)]
            self.assertIn(want, names, task)

    def test_bug_bounty_methodology_content(self):
        text = pack_text("bug-bounty-discipline")
        for needle in ("Authorised targets only", "principal",
                       "no working PoC, no report", "missing security headers",
                       "local fork", "90 days", "Safe harbour",
                       "pseudonymous", "only at reward/payout time",
                       "Unverified AI-generated reports are penalised"):
            self.assertIn(needle, text)

    def test_briefing_radar_content(self):
        text = pack_text("trend-watch")
        for needle in ("daily briefing", "interest profile",
                       "seen-ledger", "brain stays keyless",
                       "pattern in, code out", "no code taken"):
            self.assertIn(needle, text)

    def test_packs_load_clean_and_android_mirror_parity(self):
        packs, refused = skills.discover([skills.default_roots()[0]])
        self.assertEqual(refused, [])
        kt_path = os.path.join(
            ROOT, "android/app/src/main/java/org/freeagent/app",
            "BuiltinSkills.kt")
        with open(kt_path, encoding="utf-8") as f:
            kt = f.read()
        self.assertEqual(kt.count('Pack("'), len(packs))
        for needle in ("take or permanently lock user principal",
                       "90 days is the common standard",
                       "one curated daily briefing",
                       "brain stays keyless"):
            self.assertIn(needle, kt)


if __name__ == "__main__":
    unittest.main()
