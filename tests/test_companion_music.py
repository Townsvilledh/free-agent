import unittest
from free_agent.companion_music import (
    CODE_NOTE_ROLE, ROUTES, direction_plan,
    gradio_payload, ny_hard_beat_plan, richness_gate,
    submit_gradio)

class CompanionMusic(unittest.TestCase):
    def test_routes_licence_clean_kaggle_first(self):
        self.assertEqual(ROUTES[0]["kind"], "kaggle")
        self.assertTrue(all(
            r["licence"] in ("MIT", "Apache-2.0")
            for r in ROUTES))

    def test_direction_and_payload(self):
        p = direction_plan()
        self.assertEqual(p["provenance"],
            "model-rendered, directed by Lille")
        data = gradio_payload(p)["data"]
        self.assertEqual(data[2:6], [True, 60, 92, "D minor"])
        self.assertIn("[Intro]", data[1])
        self.assertEqual(data[9], 12)

    def test_ny_hard_beat_rich_direction(self):
        p = ny_hard_beat_plan()
        self.assertEqual((p["bpm"], p["keyscale"],
                          p["duration"],
                          p["inference_steps"]),
                         (94, "F minor", 90, 16))
        tags = [t for t in p["caption"].split(",")
                if t.strip()]
        self.assertTrue(5 <= len(tags) <= 12)
        for named in ("hard dry kick and snare",
                      "Rhodes minor ninth",
                      "electric bass", "horn stabs"):
            self.assertIn(named, p["caption"])
        self.assertNotIn("no vocals", p["caption"])

    def test_vague_or_mismatched_caption_refused(self):
        with self.assertRaises(ValueError):
            direction_plan(caption="nice beat")
        with self.assertRaises(ValueError):
            direction_plan(
                caption=("boom bap, 80 bpm, C major, "
                         "drums, bass, piano"))

    def test_code_note_demoted(self):
        self.assertIn("never a proof", CODE_NOTE_ROLE)

    def test_richness_gate_rejects_thin_ace_grade(self):
        thin = {
            "bands": {
                "low_mid": {"energy_pct": 5.97},
                "mid": {"energy_pct": 1.0},
                "high_mid": {"energy_pct": 0.91},
                "air": {"energy_pct": 0.18}},
            "stereo": {"width_side_pct": 1.3},
            "spectral_centroid_hz": 156,
            "tempo": {"candidates": [{"bpm": 94.5}]},
            "key": {"key": "A# minor"}}
        out = richness_gate(thin, ny_hard_beat_plan())
        self.assertFalse(out["pass"])
        self.assertGreaterEqual(len(out["problems"]), 4)
        rich = {
            "bands": {
                "low_mid": {"energy_pct": 8},
                "mid": {"energy_pct": 4},
                "high_mid": {"energy_pct": 2},
                "air": {"energy_pct": 1}},
            "stereo": {"width_side_pct": 6},
            "spectral_centroid_hz": 900,
            "tempo": {"candidates": [{"bpm": 47}]},
            "key": {"key": "F minor"}}
        self.assertTrue(richness_gate(
            rich, ny_hard_beat_plan())["pass"])

    def test_submit_failure_named_not_retried(self):
        def boom(req, timeout):
            raise TimeoutError("quota")
        out = submit_gradio(ROUTES[1], direction_plan(),
                            opener=boom)
        self.assertFalse(out["ok"])
        self.assertIn("TimeoutError", out["error"])

if __name__ == "__main__":
    unittest.main()
