"""Native diffusion pipeline tests (25 Dec 2026).

Held-out fixtures: frozen backdrop under a moving subject, living
backdrop, one-verb law, licence gate, lip-sync lag, mux strip.
"""
import math
import unittest

from free_agent.compute_router import LicenceRefused, check_licences
from free_agent.diffusion import (SceneRefused, background_motion_qa,
                                  build_prompt, grade_clip,
                                  lip_sync_qa, mux_command,
                                  plan_pipeline, validate_scene)

SCENE = {
    "identity_plate": "lock.png", "real_audio": "song.wav",
    "setting": "outdoor basketball court at dusk, hoop behind",
    "subject": "the locked artist, whole body",
    "wardrobe": "indigo woven outfit, thin gold chain",
    "whole_body": True, "camera": "static locked",
    "living_background": {
        "clouds": "drift slowly across the dusk sky",
        "light": "floodlight glow breathes, sky deepens",
        "atmosphere": "heat haze and dust motes move in the light",
        "environment": "trees sway, distant figures cross far court"},
    "phrases": [
        {"lyric": "line one", "verb": "dismisses", "start": 0.0,
         "end": 2.0, "emotion": "cool"},
        {"lyric": "line two", "verb": "plants", "start": 2.0,
         "end": 4.0, "emotion": "certain"}],
}


def frames(subject_moves=True, bg_moves=True, n=24, w=40, h=30):
    out = []
    for i in range(n):
        f = [[100 + ((x + i) % 7 if bg_moves else x % 7)
              for x in range(w)] for _ in range(h)]
        sx = 14 + (i % 5 if subject_moves else 0)
        for y in range(4, h):
            for x in range(sx, sx + 8):
                f[y][x] = 220
        out.append(f)
    return out


class SceneLawTest(unittest.TestCase):
    def test_valid_scene_prompt_carries_laws(self):
        p = build_prompt(SCENE)
        for needle in ("static locked camera", "Living background",
                       "integrated living face", "head-to-shoes",
                       "exact lyric"):
            self.assertIn(needle, p["prompt"])
        self.assertIn("frozen background", p["negative_prompt"])
        self.assertIn("still face with moving mouth",
                      p["negative_prompt"])

    def test_missing_living_background_refused(self):
        bad = dict(SCENE, living_background={"clouds": "drift"})
        with self.assertRaises(SceneRefused):
            validate_scene(bad)

    def test_two_verbs_one_phrase_refused(self):
        bad = dict(SCENE, phrases=[dict(SCENE["phrases"][0],
                                        verb="points and counts")])
        with self.assertRaises(SceneRefused):
            validate_scene(bad)

    def test_push_in_whole_body_refused(self):
        with self.assertRaises(SceneRefused):
            validate_scene(dict(SCENE, camera="slow push-in"))

    def test_no_real_audio_refused(self):
        with self.assertRaises(SceneRefused):
            validate_scene(dict(SCENE, real_audio=""))


class PipelineTest(unittest.TestCase):
    def test_plan_stages_licence_clean_for_paid(self):
        plan = plan_pipeline(SCENE, paid=True)
        tools = [s["tool"] for s in plan["stages"]]
        self.assertEqual(tools[1], "wan-2.2")
        self.assertIn("musetalk", tools)
        self.assertTrue(all(s["licence"] for s in plan["stages"]))

    def test_sketch_tools_refused_for_paid(self):
        for tool in ("latentsync", "flux-dev", "hunyuan-video"):
            with self.assertRaises(LicenceRefused):
                check_licences([tool], paid=True)

    def test_mux_strips_generated_audio(self):
        cmd = mux_command("gen.mp4", "real.wav", "out.mp4", 93.3)
        self.assertIn("0:v:0", cmd)
        self.assertIn("1:a:0", cmd)
        self.assertNotIn("0:a", " ".join(cmd))


class QaGateTest(unittest.TestCase):
    def test_frozen_background_fails_under_moving_subject(self):
        qa = background_motion_qa(frames(bg_moves=False))
        self.assertFalse(qa["passed"])
        self.assertIn("only a little alive", qa["reasons"][0])

    def test_living_background_passes(self):
        qa = background_motion_qa(frames(bg_moves=True))
        self.assertTrue(qa["passed"], qa)

    def test_lip_sync_lag_zero_passes_offset_fails(self):
        energy = [abs(math.sin(i / 2.5)) for i in range(48)]
        good = lip_sync_qa(energy, energy)
        self.assertTrue(good["passed"], good)
        shifted = [0.0] * 6 + energy[:-6]
        bad = lip_sync_qa(shifted, energy)
        self.assertFalse(bad["passed"])

    def test_weak_background_fails_grade_bar(self):
        # Ethuram grade 26 Dec: a little alive is not alive.
        weak = [[[100 + ((x + i // 6) % 7) for x in range(40)]
                 for _ in range(30)] for i in range(24)]
        self.assertFalse(background_motion_qa(weak)["passed"])

    def test_lagging_ending_fails_word_lock(self):
        from free_agent.motion_qa import assess_lip_sync
        words = [("one", 0, 300), ("two", 400, 700),
                 ("three", 800, 1100), ("final", 1200, 1600)]
        obs = [("one", 10), ("two", 410), ("three", 820),
               ("final", 1480)]
        qa = assess_lip_sync(words, obs)
        self.assertFalse(qa["passed"])
        self.assertEqual(qa["last_word"], "final")
        self.assertEqual(qa["last_word_error_ms"], 280)
        exact = [(w, t + 20) for w, t, _ in words]
        self.assertTrue(assess_lip_sync(words, exact)["passed"])

    def test_grade_never_claims_standard_unmeasured(self):
        g = grade_clip(frames())
        self.assertFalse(g["standard_met"])
        self.assertTrue(any("unmeasured" in r for r in g["reasons"]))


if __name__ == "__main__":
    unittest.main()
