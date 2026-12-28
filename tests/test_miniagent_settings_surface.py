import unittest
from free_agent import miniagent as m

class SettingsSurface(unittest.TestCase):
    def test_blocked_names_gates_and_next_step(self):
        pf = m.preflight(4, 2*1024**3, ["arm64-v8a"],
                         metered=None, download_consent=False)
        out = m.settings_surface(pf, m.proof_checklist())
        self.assertIn("blocked", out)
        self.assertIn("download consent not given", out)
        self.assertIn("0/7 passed", out)
        self.assertIn("next step pack_checksum", out)
        self.assertNotIn("proven on this phone", out)

    def test_ready_never_claims_local_answer(self):
        pf = {"verdict": "READY_PHONE_UNPROVEN",
              "gates_missing": [], "download_bytes": 0}
        board = {"passed": 7, "total": 7, "stale": 0,
                 "failed": 0, "proven": True,
                 "next_step": None}
        out = m.settings_surface(pf, board)
        self.assertIn("no local answer is claimed", out)
        self.assertIn("7/7 passed, fresh", out)

if __name__ == "__main__":
    unittest.main()
