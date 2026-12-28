"""Producer engine v2 + judgement gate (27 Dec discard
lesson): v1 plan must fail the gate by name, v2 default
must pass measured, curriculum pack carries genre
grammars."""
import os
import tempfile
import unittest

import numpy as np

from free_agent import producer


class GateTest(unittest.TestCase):
    def test_v1_plan_fails_by_name(self):
        p = producer.validate_plan({
            "bpm": 94, "swing": 0.58,
            "kick_steps": [0, 2, 4, 8, 12, 14],
            "snare_steps": [4, 10, 24]})
        buf = np.zeros((44100 * 30, 2))
        gate = producer.quality_gate(buf, p, [0.5] * 16, 2.55)
        self.assertFalse(gate["pass"])
        joined = " ".join(gate["problems"])
        self.assertIn("beats 2 and 4", joined)
        self.assertIn("collides", joined)
        # Fails by canonical dimension name, not prose
        # alone: groove, drum weight, bass lock,
        # humanisation and mix bands all named.
        for dim in ("groove_pocket", "drum_weight",
                    "bass_lock", "humanisation",
                    "mix_bands"):
            self.assertIn(dim, gate["failed_dimensions"],
                          dim)

    def test_default_render_passes_gate(self):
        with tempfile.TemporaryDirectory() as d:
            prov = producer.render(
                {}, os.path.join(d, "t.wav"))
        self.assertTrue(prov["gate"]["pass"],
                        prov["gate"]["problems"])
        self.assertGreaterEqual(
            prov["gate"]["bands_pct"]["mids"], 6)
        self.assertLessEqual(
            prov["gate"]["bands_pct"]["sub_kick"], 58)

    def test_curriculum_pack(self):
        path = os.path.join(
            os.path.dirname(__file__), "..", "skills",
            "music-producer", "SKILL.md")
        text = open(path).read()
        for term in ("Afrobeats", "Amapiano", "Boom bap",
                     "judgement gate", "energy curve",
                     "sidechain", "LUFS"):
            self.assertIn(term, text)


if __name__ == "__main__":
    unittest.main()
