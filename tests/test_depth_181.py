"""1.0.81: Lille music producer — two modes locked,
craft plan, measured mastering grade, keep-or-discard,
provenance, skill pack audited/selected."""
import unittest

from free_agent import producer, skills


class ProducerTest(unittest.TestCase):
    def test_two_modes_locked(self):
        a = producer.mode_plan("meet-your-ai-producer")
        self.assertEqual(a["label"],
                         "Meet your AI producer")
        self.assertIn("producer", a["lille_role"])
        b = producer.mode_plan("you-are-the-producer")
        self.assertEqual(b["label"],
                         "You are the producer")
        self.assertEqual(b["lille_role"],
                         "assistant engineer")
        with self.assertRaises(ValueError):
            producer.mode_plan("auto-pilot")

    def test_plan_covers_whole_craft(self):
        plan = producer.production_plan(
            "meet-your-ai-producer", "reggae rap hook",
            key="A minor", bpm=98, has_vocal=True)
        self.assertEqual(
            [s["craft"] for s in plan["steps"]],
            list(producer.CRAFT))
        self.assertEqual(plan["target"]["lufs"], -14.0)
        vocal = [s for s in plan["steps"] if
                 s["craft"] == "vocal-engineering"][0]
        self.assertIn("de-ess", vocal["do"])
        with self.assertRaises(ValueError):
            producer.production_plan(
                "meet-your-ai-producer", "x", bpm=999)

    def test_master_grade_from_measurements(self):
        ok = producer.grade_artefact(
            {"lufs": -14.2, "true_peak_db": -1.1})
        self.assertTrue(ok["ready_for_grade"])
        loud = producer.grade_artefact(
            {"lufs": -8.0, "true_peak_db": -0.2})
        self.assertFalse(loud["ready_for_grade"])
        self.assertEqual(len(loud["problems"]), 2)
        missing = producer.grade_artefact({})
        self.assertFalse(missing["ready_for_grade"])

    def test_keep_or_discard_final(self):
        keep = producer.keep_or_discard("take1", "keep")
        self.assertTrue(keep["publishable"])
        drop = producer.keep_or_discard(
            "take2", "discard", "chorus flat")
        self.assertFalse(drop["kept"])
        self.assertFalse(drop["publishable"])
        with self.assertRaises(ValueError):
            producer.keep_or_discard("x", "maybe")

    def test_provenance_plain(self):
        label = producer.provenance_label(
            "Fire instrumental (Ethuram)",
            "arrangement edit, mix, master",
            {"lufs": -14.0, "true_peak_db": -1.0})
        self.assertIn("Fire", label)
        self.assertIn("No third-party AI output",
                      label)
        self.assertIn("lufs=-14.0", label)

    def test_mix_chain_order(self):
        chain = producer.mix_chain(has_vocal=True)
        self.assertIn("highpass", chain[0])
        self.assertTrue(any("vocal" in c
                            for c in chain))
        self.assertIn("limiter", chain[-1])

    def test_pack_discovered_and_selected(self):
        packs, refused = skills.discover(["skills"])
        self.assertEqual(refused, [])
        self.assertEqual(len(packs), 59)
        picked = skills.select_skills(
            "produce a track for me, mixing and "
            "mastering, you are my music producer",
            ["skills"])
        self.assertTrue(picked)
        self.assertEqual(picked[0]["name"],
                         "music-producer")


if __name__ == "__main__":
    unittest.main()
