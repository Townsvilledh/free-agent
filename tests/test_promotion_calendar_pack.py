"""promotion-calendar pack (AiToEarn audit, 27 Dec 2026).

Adopted as concept only: own-account publishing calendar with
approval gates and publish records. Cut entirely: engagement
automation, alt-account volume, borrowed/relay logins, and the
upstream skill bundle (its header says Proprietary despite the
repo's MIT licence) — this pack is own-written.
Held-out phrasings: harbour bakery, night-bus timetable.
"""
import json
import os
import unittest

from free_agent import skills

ROOT = os.path.join(os.path.dirname(__file__), "..")
PACK_DIR = os.path.join(ROOT, "skills", "promotion-calendar")


class PromotionCalendarPackTest(unittest.TestCase):
    def test_pack_loads_clean_own_work(self):
        pack = skills.load_pack(PACK_DIR)
        self.assertIsNotNone(pack)
        self.assertNotIn("refused", pack)
        self.assertEqual(pack["name"], "promotion-calendar")
        self.assertEqual(pack["licence"], "own-work")
        with open(os.path.join(PACK_DIR, "manifest.json")) as f:
            manifest = json.load(f)
        self.assertEqual(
            skills.scan_pack(manifest, pack["text"]), [])

    def test_heldout_selection_phrasings(self):
        for task in (
            "plan a content calendar to cross-post the harbour "
            "bakery launch on my own accounts",
            "schedule posts for the night-bus timetable this week",
            "build a publishing calendar for Fluid, Lille and TALA",
        ):
            names = [p["name"] for p in skills.select_skills(task)]
            self.assertIn("promotion-calendar", names, task)

    def test_banned_slices_are_prohibitions_not_instructions(self):
        text = skills.load_pack(PACK_DIR)["text"]
        # Engagement automation and alt-account volume are cut.
        self.assertIn("No engagement automation, ever", text)
        self.assertIn("never auto-like", text)
        self.assertIn("auto-reply", text)
        self.assertIn("No alt accounts", text)
        self.assertIn("no borrowed or relayed login", text)
        self.assertIn("no third-party publishing service "
                      "installed or connected as-is", text)

    def test_approval_rate_and_provenance_gates_present(self):
        text = skills.load_pack(PACK_DIR)["text"]
        self.assertIn("Approval gate", text)
        self.assertIn("Any edit after approval returns the entry "
                      "to draft", text)
        self.assertIn("standing per-platform cap", text)
        self.assertIn("never retry-storm", text)
        self.assertIn("never double-post", text)
        self.assertIn("live URL as receipt", text)
        self.assertIn("only what is live today", text)
        self.assertIn("media provenance labelled plainly", text)

    def test_android_mirror_parity(self):
        kt_path = os.path.join(
            ROOT, "android", "app", "src", "main", "java",
            "org", "freeagent", "app", "BuiltinSkills.kt")
        with open(kt_path, encoding="utf-8") as f:
            kt = f.read()
        self.assertIn('Pack("promotion-calendar", "own-work"', kt)
        for trigger in ("promotion calendar", "content calendar",
                        "cross-post", "schedule posts"):
            self.assertIn('"%s"' % trigger, kt)
        self.assertIn("No engagement automation, ever", kt)
        self.assertIn("Approval gate", kt)
        # Mirror stays 1:1 with skills/ packs.
        pack_dirs = [d for d in os.listdir(
            os.path.join(ROOT, "skills"))
            if os.path.isdir(os.path.join(ROOT, "skills", d))]
        self.assertEqual(kt.count('Pack("'), len(pack_dirs))


if __name__ == "__main__":
    unittest.main()
