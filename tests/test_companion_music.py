import unittest
from free_agent.companion_music import (
    CODE_NOTE_ROLE, ROUTES, direction_plan,
    gradio_payload, submit_gradio)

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
        self.assertIn("Structure:", data[0])

    def test_code_note_demoted(self):
        self.assertIn("never a proof", CODE_NOTE_ROLE)

    def test_submit_failure_named_not_retried(self):
        def boom(req, timeout):
            raise TimeoutError("quota")
        out = submit_gradio(ROUTES[1], direction_plan(),
                            opener=boom)
        self.assertFalse(out["ok"])
        self.assertIn("TimeoutError", out["error"])

if __name__ == "__main__":
    unittest.main()
