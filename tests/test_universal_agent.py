"""Universal autonomous agent law (Ethuram, 2026-12-27).

Held-out shape: domains named here (beekeeping, sourdough,
astrophotography, contract bridge) are deliberately NOT in
the registry — universality must hold for domains nobody
registered, not only the seed map.
"""
import os
import unittest

from free_agent import selffacts, skills, universal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


KEY_PHRASES = (
    "universal autonomous agent",
    "since 2024",
    "Every domain and every aspect",
    "so far as a human can prompt it and you can search "
    "and understand it, you should be proficient",
    "never self-weakened",
    "held-out test",
)


class IdentitySurfaces(unittest.TestCase):
    def test_identity_block_carries_the_law(self):
        block = universal.identity_block()
        for phrase in KEY_PHRASES:
            self.assertIn(phrase, block)
        self.assertIn("music, art, visuals", block)
        self.assertIn("never your boundary", block)
        self.assertIn("advisory-only", block)

    def test_facts_block_opens_with_identity(self):
        # loop.py appends facts_block() to SYSTEM_PROMPT, so
        # this is the core prompt surface — no loop edit.
        facts = selffacts.facts_block()
        for phrase in KEY_PHRASES:
            self.assertIn(phrase, facts)
        self.assertLess(facts.index("universal autonomous"),
                        facts.index("Facts about your own"))

    def test_android_mirror_carries_the_law(self):
        kt = read("android/app/src/main/java/org/freeagent/"
                  "app/SelfFacts.kt")
        flat = " ".join(kt.replace('"', " ").split())
        for phrase in ("universal autonomous agent",
                       "since 2024",
                       "never self-weakened",
                       "held-out test"):
            self.assertIn(phrase, flat)
        self.assertIn("UNIVERSAL_IDENTITY", kt)
        # promptLine carries it into task system prompts.
        self.assertIn("UNIVERSAL_IDENTITY + ", kt)


class HeldOutDomains(unittest.TestCase):
    def test_unregistered_domain_gets_full_plan(self):
        for domain in ("beekeeping", "sourdough baking",
                       "astrophotography", "contract bridge"):
            plan = universal.domain_plan(domain)
            self.assertFalse(plan["registered"], domain)
            self.assertEqual(plan["domain"], domain)
            self.assertEqual(len(plan["proficiency_protocol"]),
                             len(universal.PROFICIENCY_PROTOCOL))
            self.assertEqual(len(plan["evolve_loop"]),
                             len(universal.EVOLVE_LOOP))
            self.assertIn(domain, plan["proof"])
            self.assertIn("never self-weakened",
                          plan["bounds"])

    def test_registered_domain_keeps_aspects_and_proof(self):
        plan = universal.domain_plan("music and audio")
        self.assertTrue(plan["registered"])
        self.assertIn("mastering", plan["aspects"])
        self.assertIn("measured", plan["proof"])

    def test_protocol_is_search_understand_practise_measure(self):
        joined = " ".join(universal.PROFICIENCY_PROTOCOL)
        for step in ("parse", "map", "search", "understand",
                     "practise", "measure", "iterate",
                     "distil"):
            self.assertIn(step, joined)
        self.assertIn("first principles", joined)

    def test_evolve_loop_is_per_domain_with_harness_review(self):
        joined = " ".join(universal.EVOLVE_LOOP)
        for step in ("scout", "study", "drill", "measure",
                     "held-out", "lesson", "regression"):
            self.assertIn(step, joined)
        self.assertIn("harness review", joined)


class Bounds(unittest.TestCase):
    def test_evolution_may_strengthen_never_weaken(self):
        for kind in ("add_source", "add_test", "add_lesson",
                     "strengthen_check", "tighten_gate",
                     "new_skill_pack"):
            self.assertTrue(universal.evolution_allowed(kind),
                            kind)
        for kind in ("loosen_gate", "remove_gate",
                     "weaken_safety", "weaken_money_rule",
                     "raise_spend_cap", "auto_promote_money",
                     "auto_promote_security", "bypass_approval",
                     "drop_verification"):
            self.assertFalse(universal.evolution_allowed(kind),
                             kind)

    def test_unknown_evolution_fails_closed(self):
        self.assertFalse(universal.evolution_allowed("whatever"))
        self.assertFalse(universal.evolution_allowed(""))
        self.assertFalse(universal.evolution_allowed(None))


class SkillPack(unittest.TestCase):
    def test_pack_loads_scans_clean_and_selects(self):
        pack = skills.load_pack(
            os.path.join(ROOT, "skills", "universal-agent"))
        self.assertIsNotNone(pack)
        self.assertNotIn("refused", pack)
        self.assertEqual(pack["name"], "universal-agent")
        chosen = skills.select_skills(
            "become proficient in a new domain, run the "
            "evolve loop")
        names = [c["name"] for c in chosen]
        self.assertIn("universal-agent", names)

    def test_curriculum_names_bounds_and_openness(self):
        text = read("skills/universal-agent/CURRICULUM.md")
        self.assertIn("never a fence", text)
        self.assertIn("never self-weakened", text)
        self.assertIn("beekeeping", text)


if __name__ == "__main__":
    unittest.main()
