import os, unittest
from free_agent import ears, producer_engine as pe

def report(lra, spread, chords, changes, sections=2,
           mid=9.0, dur=116):
    seq = []
    names = chords or ["Dm7"]
    for i in range(max(changes + 1, len(names))):
        seq.append({"chord": names[i % len(names)]})
    return {"duration_s": dur, "silent": False,
            "clipped_samples": 0,
            "loudness": {"loudness_range_lu": lra},
            "dynamics": {"rms_curve_db_p10_p50_p90":
                         [-18, -15, -18 + spread]},
            "chords": seq,
            "structure": [{}] * sections,
            "bands": {"mid": {"energy_pct": mid}}}

class ProducerGateDiscards(unittest.TestCase):
    # Measured values of the three Ethuram discards.
    def test_v1_rejected(self):
        g = ears.producer_gate(report(
            0.6, 2.6, ["Am7", "Dm7"], 32, mid=2.04))
        self.assertFalse(g["pass"])

    def test_v2_rejected(self):
        g = ears.producer_gate(report(
            1.9, 4.0, ["C7", "Cm7", "Dm7", "Gm7"], 20))
        self.assertFalse(g["pass"])

    def test_v3_rejected(self):
        g = ears.producer_gate(report(
            1.8, 3.4, ["A#maj7", "C7", "Cm7", "D#maj7"],
            28))
        self.assertFalse(g["pass"])

    def test_human_reference_passes(self):
        # Townsville Treep measured shape.
        g = ears.producer_gate(report(
            6.2, 9.5, ["A#maj7", "C#maj7", "D7", "Dm7",
                       "Fm7"], 40, mid=21.7))
        self.assertTrue(g["pass"], g["problems"])

    def test_sparse_sub_led_human_not_rejected_for_mid(self):
        # Fire instrumental measured shape.
        g = ears.producer_gate(report(
            17.4, 26.3, ["Am", "C7", "Dm7", "F"], 36,
            sections=8, mid=0.76))
        self.assertTrue(g["pass"], g["problems"])

class ProgressionInEngine(unittest.TestCase):
    def test_default_plan_is_real_progression(self):
        p = pe.validate_plan({})
        roots = [r % 12 for r in p["bass_roots"]]
        self.assertEqual(len(set(roots)), 4)
        self.assertEqual(len(p["chords"]), 4)
        for chord in p["chords"]:
            self.assertGreaterEqual(len(chord), 4)

    def test_voice_lead_keeps_common_tones(self):
        out = pe._voice_lead([65, 69, 72, 76],
                             [58, 62, 65, 69])
        self.assertIn(65, out)
        self.assertIn(69, out)

if __name__ == "__main__":
    unittest.main()
