import unittest
from free_agent.producer_engine import (
    GENRE_BARS, genre_bar, validate_plan,
    _plan_dimension_problems, presentation_gate)

class GenreBars(unittest.TestCase):
    def test_default_boom_bap_bar_unchanged(self):
        self.assertEqual(genre_bar({})[0], "boom-bap")
        self.assertEqual(_plan_dimension_problems(
            validate_plan({})), {})
        bad = _plan_dimension_problems(
            validate_plan({"bpm": 120}))
        self.assertIn("boom-bap tempo", str(bad))

    def test_other_genre_judged_by_own_bar(self):
        ok = _plan_dimension_problems(validate_plan(
            {"genre": "afrobeats", "bpm": 105,
             "swing": 0.55}))
        self.assertEqual(ok, {})
        trap = _plan_dimension_problems(validate_plan(
            {"genre": "trap", "bpm": 140,
             "swing": 0.5, "snare_steps": [8]}))
        self.assertEqual(trap, {})

    def test_unknown_genre_fails_closed(self):
        bad = _plan_dimension_problems(validate_plan(
            {"genre": "zydeco"}))
        self.assertIn("unknown genre", str(bad))
        self.assertIn("presentation refused", str(bad))

    def test_bars_cover_curriculum_genres(self):
        for g in ("boom-bap", "afrobeats", "amapiano",
                  "reggae", "dancehall", "rnb", "pop",
                  "gospel", "electronic", "trap"):
            self.assertIn(g, GENRE_BARS)

if __name__ == "__main__":
    unittest.main()


class UncalibratedGenre(unittest.TestCase):
    def test_pocket_ok_but_not_presentable(self):
        gate = presentation_gate(
            {"genre": "afrobeats", "bpm": 105,
             "swing": 0.55},
            measured_required=False)
        joined = str(gate)
        self.assertIn("genre_not_calibrated", joined)
        self.assertFalse(gate.get("presentable", False))
