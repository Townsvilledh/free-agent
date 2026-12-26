import unittest
from free_agent.director_rubric import grade_plan
from free_agent.skills import discover, select_skills

GOOD = {
    "format": "music-video", "aspect": "16:9", "hook_at_s": 4,
    "spine": {k: "x" for k in ("want", "obstacle", "cost", "choice", "consequence")},
    "continuity": {k: True for k in ("axis", "screen_direction", "eyeline",
                                     "wardrobe", "light", "identity_plate",
                                     "living_background")},
    "section_map": True, "word_timing_lock": True,
}


class DirectorRubricTest(unittest.TestCase):
    def test_good_plan_passes(self):
        self.assertTrue(grade_plan(GOOD)["pass"])

    def test_heldout_vertical_ad_slow_hook_fails(self):
        plan = dict(GOOD, format="ad", aspect="16:9", hook_at_s=9)
        r = grade_plan(plan)
        self.assertFalse(r["pass"])
        self.assertTrue(any("aspect" in g for g in r["gaps"]))
        self.assertTrue(any("hook" in g for g in r["gaps"]))

    def test_third_party_ai_fails_sole_artist(self):
        r = grade_plan(dict(GOOD, third_party_ai="closed platform"))
        self.assertFalse(r["pass"])

    def test_missing_spine_named(self):
        plan = dict(GOOD, spine={"want": "x"})
        self.assertTrue(any("obstacle" in g for g in grade_plan(plan)["gaps"]))

    def test_new_packs_discovered_and_selected(self):
        packs, refused = discover(["skills"])
        names = {p["name"] for p in packs}
        self.assertTrue({"directing-visual-grammar", "story-structure",
                         "format-adaptation"} <= names)
        picked = {p["name"] for p in select_skills(
            "direct a vertical tiktok ad with a hook and storyboard the scene",
            roots=["skills"])}
        self.assertIn("format-adaptation", picked)


if __name__ == "__main__":
    unittest.main()
