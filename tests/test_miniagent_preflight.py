"""Mini-agent deterministic preflight: device
RAM/storage tier, model file presence/hash state,
metered-download consent state (unknown fails
closed), engine-pack exact-file state, and READY
regressions (unknown/too-big/unverified model or
wrong ABI must never read ready). Proof expiry
>30d stale is locked here too. Mirrors
LilleMiniAgentPreflightTest.kt."""
import unittest

from free_agent import miniagent as m

GIB = 1024 ** 3
ARM = ["arm64-v8a"]


class RamTierTest(unittest.TestCase):
    def test_total_mem_understatement_credited(self):
        # A 4 GB phone reports ~3.7 GiB totalMem.
        self.assertEqual(
            m.ram_tier_gb(int(3.7 * GIB)), 4)
        self.assertEqual(
            m.ram_tier_gb(int(2.7 * GIB)), 3)
        self.assertEqual(
            m.ram_tier_gb(int(5.7 * GIB)), 6)

    def test_tier_boundaries(self):
        self.assertEqual(
            m.ram_tier_gb(int(3.5 * GIB)), 4)
        self.assertEqual(
            m.ram_tier_gb(int(3.49 * GIB)), 3)
        self.assertEqual(m.ram_tier_gb(GIB), 1)

    def test_unknown_ram_fits_nothing(self):
        for bad in (0, -1, None, True, "4",
                    float("nan"), float("inf")):
            self.assertEqual(m.ram_tier_gb(bad), 0, bad)
        tier = m.device_tier(None, 4 * GIB)
        self.assertEqual(tier["ram_class"], "unknown")
        self.assertIsNone(
            tier["recommended_model_id"])


class DeviceTierTest(unittest.TestCase):
    def test_recommended_by_ram_tier(self):
        self.assertEqual(
            m.device_tier(3, 4 * GIB)
            ["recommended_model_id"],
            "smollm2-360m-q8")
        self.assertEqual(
            m.device_tier(4, 4 * GIB)
            ["recommended_model_id"],
            "qwen2.5-0.5b-q4")
        self.assertEqual(
            m.device_tier(6, 4 * GIB)
            ["recommended_model_id"],
            "qwen2.5-1.5b-q4")

    def test_storage_pressure_downgrades_pick(self):
        tier = m.device_tier(6, 500 * 1024 * 1024)
        self.assertEqual(tier["storage_tier"], "entry")
        self.assertEqual(
            tier["recommended_model_id"],
            "smollm2-360m-q8")

    def test_storage_tiers(self):
        self.assertEqual(
            m.device_tier(4, 1024)["storage_tier"],
            "insufficient")
        self.assertEqual(
            m.device_tier(4, 4 * GIB)["storage_tier"],
            "ample")
        self.assertEqual(
            m.device_tier(ram_bytes=int(3.7 * GIB),
                          free_bytes=2 * GIB)
            ["ram_tier_gb"], 4)


class ModelFileStateTest(unittest.TestCase):
    def setUp(self):
        self.model = m.MODELS[0]

    def test_all_states(self):
        st = m.model_file_state
        self.assertEqual(
            st(self.model, False)["state"], "absent")
        self.assertEqual(
            st("bogus", True, 10, "x" * 64)["state"],
            "unknown_model")
        self.assertEqual(
            st(self.model, True)["state"],
            "present_size_unknown")
        self.assertEqual(
            st(self.model, True,
               self.model["bytes"] - 1)["state"],
            "size_mismatch")
        self.assertEqual(
            st(self.model, True,
               self.model["bytes"])["state"],
            "hash_unverified")
        self.assertEqual(
            st(self.model, True, self.model["bytes"],
               "0" * 64)["state"], "hash_mismatch")
        ok = st(self.model["id"], True,
                self.model["bytes"],
                self.model["sha256"].upper())
        self.assertEqual(ok["state"], "verified")
        self.assertTrue(ok["verified"])


class ConsentStateTest(unittest.TestCase):
    def test_states(self):
        cs = m.consent_state
        self.assertEqual(
            cs(0, None, False)["state"], "not_needed")
        self.assertEqual(
            cs(100, False, False)["state"],
            "download_consent_needed")
        self.assertEqual(
            cs(100, True, True)["state"],
            "metered_consent_needed")
        unknown = cs(100, None, True)
        self.assertEqual(
            unknown["state"],
            "metered_unknown_consent_needed")
        self.assertEqual(
            unknown["metered_state"], "unknown")
        self.assertEqual(
            cs(100, None, True, True)["state"],
            "granted")
        self.assertEqual(
            cs(100, False, True)["state"], "granted")

    def test_gates_fail_closed_on_unknown_metered(self):
        ok, line = m.model_gate(
            m.MODELS[0], 4, 2 * GIB, None, True)
        self.assertFalse(ok)
        self.assertIn("unknown", line)
        ok, line = m.engine_pack_gate(
            ARM, 2 * GIB, None, True)
        self.assertFalse(ok)
        self.assertIn("unknown", line)
        # Consent must be exactly True.
        self.assertFalse(m.model_gate(
            m.MODELS[0], 4, 2 * GIB, False, "yes")[0])


class EnginePackStateTest(unittest.TestCase):
    def test_exact_set_only(self):
        st = m.engine_pack_installed_state
        self.assertEqual(st([])["state"], "absent")
        self.assertEqual(
            st(list(m.ENGINE_PACK_FILES))["state"],
            "complete")
        partial = st(list(m.ENGINE_PACK_FILES[:-1]))
        self.assertEqual(partial["state"], "incomplete")
        self.assertEqual(
            partial["missing"],
            [m.ENGINE_PACK_FILES[-1]])
        extra = st(list(m.ENGINE_PACK_FILES)
                   + ["libevil.so"])
        self.assertEqual(
            extra["state"], "unknown_files_present")
        self.assertFalse(extra["complete"])


class PreflightReadyRegressionTest(unittest.TestCase):
    def ready_kwargs(self, **over):
        kw = dict(engine_pack_installed=True,
                  model_installed_id="smollm2-360m-q8",
                  model_sha256_verified=True)
        kw.update(over)
        return kw

    def test_ready_happy_path_still_unproven(self):
        pf = m.preflight(4, 2 * GIB, ARM,
                         **self.ready_kwargs())
        self.assertEqual(pf["verdict"],
                         "READY_PHONE_UNPROVEN")
        self.assertEqual(pf["download_bytes"], 0)
        self.assertEqual(pf["consent_state"],
                         "not_needed")

    def test_unknown_model_never_ready(self):
        pf = m.preflight(
            4, 2 * GIB, ARM,
            **self.ready_kwargs(
                model_installed_id="bogus"))
        self.assertEqual(pf["verdict"], "BLOCKED")
        self.assertIn("not in the catalogue",
                      " ".join(pf["gates_missing"]))

    def test_wrong_abi_never_ready(self):
        pf = m.preflight(4, 2 * GIB, ["x86_64"],
                         **self.ready_kwargs())
        self.assertEqual(pf["verdict"], "BLOCKED")

    def test_model_too_big_for_ram_tier(self):
        pf = m.preflight(
            3, 4 * GIB, ARM,
            **self.ready_kwargs(
                model_installed_id="qwen2.5-1.5b-q4"))
        self.assertEqual(pf["verdict"], "BLOCKED")
        self.assertIn("RAM tier",
                      " ".join(pf["gates_missing"]))

    def test_file_facts_override_verified_flag(self):
        model = m.MODELS[0]
        pf = m.preflight(
            4, 2 * GIB, ARM,
            model_file_present=True,
            model_file_bytes=model["bytes"],
            model_file_sha256="0" * 64,
            **self.ready_kwargs())
        self.assertEqual(pf["verdict"], "BLOCKED")
        self.assertEqual(
            pf["model_file_state"]["state"],
            "hash_mismatch")
        pf = m.preflight(
            4, 2 * GIB, ARM,
            model_file_present=True,
            model_file_bytes=model["bytes"] - 1,
            model_file_sha256=model["sha256"],
            **self.ready_kwargs())
        self.assertEqual(
            pf["model_file_state"]["state"],
            "size_mismatch")
        self.assertNotEqual(
            pf["verdict"], "READY_PHONE_UNPROVEN")

    def test_exact_file_facts_ready(self):
        model = m.MODELS[0]
        pf = m.preflight(
            ram_bytes=int(3.7 * GIB), free_bytes=2 * GIB,
            device_abis=ARM,
            engine_pack_files=list(m.ENGINE_PACK_FILES),
            model_installed_id=model["id"],
            model_file_present=True,
            model_file_bytes=model["bytes"],
            model_file_sha256=model["sha256"])
        self.assertEqual(pf["verdict"],
                         "READY_PHONE_UNPROVEN")
        self.assertEqual(pf["ram_tier_gb"], 4)

    def test_engine_files_incomplete_blocks(self):
        pf = m.preflight(
            4, 2 * GIB, ARM,
            engine_pack_files=list(
                m.ENGINE_PACK_FILES[:-1]),
            **self.ready_kwargs())
        self.assertEqual(pf["verdict"], "BLOCKED")
        self.assertIn("incomplete",
                      " ".join(pf["gates_missing"]))


class PreflightConsentStorageTest(unittest.TestCase):
    def test_unknown_metered_blocks_plan(self):
        pf = m.preflight(4, 2 * GIB, ARM, metered=None,
                         download_consent=True)
        self.assertEqual(pf["verdict"], "BLOCKED")
        self.assertEqual(pf["metered_state"], "unknown")
        self.assertEqual(
            pf["consent_state"],
            "metered_unknown_consent_needed")
        pf = m.preflight(4, 2 * GIB, ARM, metered=None,
                         download_consent=True,
                         metered_consent=True)
        self.assertEqual(pf["verdict"],
                         "DOWNLOAD_PLAN_READY")

    def test_tier_model_in_download_total(self):
        pf = m.preflight(4, 2 * GIB, ARM,
                         download_consent=True)
        self.assertEqual(pf["model"], "qwen2.5-0.5b-q4")
        self.assertEqual(
            pf["download_bytes"],
            m.ENGINE_PACKS[0]["bytes"]
            + m.MODELS[1]["bytes"])

    def test_install_headroom_gate(self):
        # Fits the smallest model download alone, but
        # not model headroom + engine pack install.
        free = int(m.MODELS[0]["bytes"] * 1.1) + 1024
        pf = m.preflight(3, free, ARM,
                         download_consent=True)
        self.assertEqual(pf["verdict"], "BLOCKED")
        self.assertIn("headroom",
                      " ".join(pf["gates_missing"]))

    def test_plan_names_unknown_metered(self):
        plan = m.download_on_first_use_plan(
            4, 2 * GIB, ARM, metered=None)
        self.assertEqual(plan["metered_state"],
                         "unknown")
        self.assertIn("unknown",
                      plan["steps"][0]["gate"])
        self.assertFalse(plan["background_download"])


class ProofExpiryLockTest(unittest.TestCase):
    def test_over_30d_stale(self):
        now = 1_800_000_000
        obs = {s: True for s, _, _ in m.PROOF_STEPS}
        at = {s: now - 31 * 86400 for s in obs}
        board = m.proof_checklist(obs, now=now,
                                  observed_at=at)
        self.assertFalse(board["proven"])
        self.assertEqual(board["stale"],
                         len(m.PROOF_STEPS))
        at = {s: now - 29 * 86400 for s in obs}
        self.assertTrue(m.proof_checklist(
            obs, now=now, observed_at=at)["proven"])


if __name__ == "__main__":
    unittest.main()
