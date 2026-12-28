"""Stringers catalogue audit packs (27 Dec 2026).

Catalogue audited as data only: 1,031 cards + 39 excluded = the
claimed 1,070; the blacklist is 39, not the 20 the post claimed.
Licences verified in each shortlisted repo itself (MIT/Apache-2.0),
never from directory labels; nothing installed, cloned or copied —
six own-written pattern packs for the gaps design-taste /
design-reference / video-motion did not cover. Held-out phrasings:
harbour ferry timetable, seed-vault dashboard.
"""
import json
import os
import unittest

from free_agent import skills

ROOT = os.path.join(os.path.dirname(__file__), "..")
NEW = ["interface-craft", "ui-motion-physics",
       "poster-cover-design", "diagram-data-viz",
       "scroll-story-web", "shader-3d-web"]


class StringersDesignPacksTest(unittest.TestCase):
    def test_packs_load_clean_own_work(self):
        for name in NEW:
            pack_dir = os.path.join(ROOT, "skills", name)
            pack = skills.load_pack(pack_dir)
            self.assertIsNotNone(pack, name)
            self.assertNotIn("refused", pack, name)
            self.assertEqual(pack["licence"], "own-work", name)
            with open(os.path.join(pack_dir,
                                   "manifest.json")) as f:
                manifest = json.load(f)
            self.assertEqual(
                skills.scan_pack(manifest, pack["text"]), [], name)
            # Provenance + no-import rule stated in every pack.
            flat = " ".join(pack["text"].split())
            self.assertIn("Nothing imported", flat, name)
            self.assertIn("verified in each repo itself",
                          flat, name)

    def test_heldout_selection_phrasings(self):
        cases = {
            "polish the typography and contrast of this "
            "seed-vault dashboard, accessibility first":
                "interface-craft",
            "make the drawer gesture feel right at 60fps with "
            "a spring animation and reduced motion support":
                "ui-motion-physics",
            "design a poster and album cover for the harbour "
            "ferry timetable launch": "poster-cover-design",
            "draw an architecture diagram and a chart for the "
            "explainer graphic": "diagram-data-viz",
            "build a scroll-driven landing page motion story "
            "with a pinned section": "scroll-story-web",
            "add a webgl shader background, three.js 3d scene "
            "behind the hero": "shader-3d-web",
        }
        for task, expected in cases.items():
            names = [p["name"]
                     for p in skills.select_skills(task)]
            self.assertIn(expected, names, task)

    def test_gates_present(self):
        texts = {n: skills.load_pack(
            os.path.join(ROOT, "skills", n))["text"] for n in NEW}
        self.assertIn("4.5:1", texts["interface-craft"])
        self.assertIn("never gates it",
                      texts["ui-motion-physics"])
        self.assertIn("never\nredrawn or approximated",
                      texts["poster-cover-design"])
        self.assertIn("bar charts start at zero",
                      texts["diagram-data-viz"])
        self.assertIn("never a scroll trap",
                      texts["scroll-story-web"])
        self.assertIn("never a black box",
                      texts["shader-3d-web"])

    def test_android_mirror_parity(self):
        kt_path = os.path.join(
            ROOT, "android", "app", "src", "main", "java",
            "org", "freeagent", "app", "BuiltinSkills.kt")
        with open(kt_path, encoding="utf-8") as f:
            kt = f.read()
        for name in NEW:
            self.assertIn('Pack("%s", "own-work"' % name, kt)
        pack_dirs = [d for d in os.listdir(
            os.path.join(ROOT, "skills"))
            if os.path.isdir(os.path.join(ROOT, "skills", d))]
        self.assertEqual(len(pack_dirs), 59)
        self.assertEqual(kt.count('Pack("'), len(pack_dirs))


if __name__ == "__main__":
    unittest.main()
