"""X batch 5 packs (27 Dec 2026): authorised pentest (REDCELL
pattern), code-quality gate (Ruff/Biome/OpenRewrite), bounty
registry legitimacy, local ASR ears (VibeVoice pattern), local RAG
patterns (Chroma/Haystack/Ragas/Ollama/ComfyUI, paid scraping cut).
Own-written, audit-first, nothing adopted or installed."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from free_agent import skills

ROOT = os.path.join(os.path.dirname(__file__), "..")
NEW = ["authorised-pentest", "code-quality-gate", "bounty-registry",
       "local-asr-ears", "local-rag-patterns"]


def pack_text(name):
    with open(os.path.join(ROOT, "skills", name, "SKILL.md"),
              encoding="utf-8") as f:
        return f.read()


class XBatch5PackTest(unittest.TestCase):
    def test_selection_phrasings(self):
        cases = {
            "run an authorised pentest on my own staging clone":
                "authorised-pentest",
            "set up a ruff and biome lint gate for this repo":
                "code-quality-gate",
            "check the bounty registry before hunting that programme":
                "bounty-registry",
            "transcribe locally with speaker diarisation":
                "local-asr-ears",
            "build a local rag over my notes with a vector store":
                "local-rag-patterns",
        }
        for task, want in cases.items():
            names = [p["name"] for p in skills.select_skills(task)]
            self.assertIn(want, names, task)

    def test_authorised_pentest_content(self):
        text = pack_text("authorised-pentest")
        for needle in ("Authorised targets only", "scope allowlist",
                       "fail-closed", "Non-LLM verification",
                       "Audit log", "REDCELL", "study material"):
            self.assertIn(needle, text)

    def test_code_gate_content(self):
        text = pack_text("code-quality-gate")
        for needle in ("Ruff", "Biome", "OpenRewrite", "Dry-run",
                       "never loosen the config", "Night Shift"):
            self.assertIn(needle, text)

    def test_bounty_registry_content(self):
        text = pack_text("bounty-registry")
        for needle in ("Legitimacy check", "Payout history",
                       "demo", "KYC", "never income",
                       "One active hunt"):
            self.assertIn(needle, text)

    def test_local_asr_content(self):
        text = pack_text("local-asr-ears")
        for needle in ("VibeVoice", "diarisation", "1.58GB",
                       "weights licence", "companion",
                       "networking off"):
            self.assertIn(needle, text)

    def test_local_rag_content(self):
        text = pack_text("local-rag-patterns")
        for needle in ("Chroma", "Haystack", "Ragas", "Ollama",
                       "ComfyUI", "GPL-family", "Paid scraping"):
            self.assertIn(needle, text)

    def test_new_packs_load_clean(self):
        packs, refused = skills.discover([skills.default_roots()[0]])
        self.assertEqual(refused, [])
        names = {p["name"] for p in packs}
        for name in NEW:
            self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
