package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** Mini-agent deterministic preflight mirrors
 *  tests/test_miniagent_preflight.py: RAM/storage
 *  tier, model file presence/hash, metered consent
 *  state (unknown fails closed), engine-pack exact
 *  files, READY regressions, proof expiry >30d. */
class LilleMiniAgentPreflightTest {

    private val gib = 1024L * 1024 * 1024
    private val arm = listOf("arm64-v8a")

    @Test fun ramTierCreditsTotalMem() {
        assertEquals(4, PrivateMode.ramTierGb(
            (3.7 * gib).toLong()))
        assertEquals(3, PrivateMode.ramTierGb(
            (2.7 * gib).toLong()))
        assertEquals(6, PrivateMode.ramTierGb(
            (5.7 * gib).toLong()))
        assertEquals(4, PrivateMode.ramTierGb(
            (3.5 * gib).toLong()))
        assertEquals(3, PrivateMode.ramTierGb(
            (3.49 * gib).toLong()))
        assertEquals(0, PrivateMode.ramTierGb(0))
        assertEquals(0, PrivateMode.ramTierGb(-1))
    }

    @Test fun deviceTierPicksAndDowngrades() {
        assertEquals("smollm2-360m-q8",
            PrivateMode.deviceTier(3, 4 * gib)
                .recommendedModelId)
        assertEquals("qwen2.5-0.5b-q4",
            PrivateMode.deviceTier(4, 4 * gib)
                .recommendedModelId)
        assertEquals("qwen2.5-1.5b-q4",
            PrivateMode.deviceTier(6, 4 * gib)
                .recommendedModelId)
        val tight = PrivateMode.deviceTier(
            6, 500L * 1024 * 1024)
        assertEquals("entry", tight.storageTier)
        assertEquals("smollm2-360m-q8",
            tight.recommendedModelId)
        assertEquals("insufficient",
            PrivateMode.deviceTier(4, 1024)
                .storageTier)
        assertEquals("unknown",
            PrivateMode.deviceTier(0, 4 * gib)
                .ramClass)
    }

    @Test fun modelFileStates() {
        val model = PrivateMode.MODELS[0]
        fun st(present: Boolean, size: Long?,
            sha: String?) = PrivateMode.modelFileState(
                model, present, size, sha)
        assertEquals("absent", st(false, null, null))
        assertEquals("unknown_model",
            PrivateMode.modelFileState(
                null, true, 10, "x".repeat(64)))
        assertEquals("present_size_unknown",
            st(true, null, null))
        assertEquals("size_mismatch",
            st(true, model.bytes - 1, null))
        assertEquals("hash_unverified",
            st(true, model.bytes, null))
        assertEquals("hash_mismatch",
            st(true, model.bytes, "0".repeat(64)))
        assertEquals("verified",
            st(true, model.bytes,
                model.sha256.uppercase()))
    }

    @Test fun consentStatesFailClosed() {
        assertEquals("not_needed",
            PrivateMode.consentState(
                0, null, false).first)
        assertEquals("download_consent_needed",
            PrivateMode.consentState(
                100, false, false).first)
        assertEquals("metered_consent_needed",
            PrivateMode.consentState(
                100, true, true).first)
        assertEquals("metered_unknown_consent_needed",
            PrivateMode.consentState(
                100, null, true).first)
        assertEquals("granted",
            PrivateMode.consentState(
                100, null, true, true).first)
        val model = PrivateMode.MODELS[0]
        val (ok, line) = PrivateMode.modelGate(
            model, 4, 2 * gib, null, true)
        assertFalse(ok)
        assertTrue("unknown" in line)
        val (eok, eline) = EnginePack.gate(
            arm, 2 * gib, null, true)
        assertFalse(eok)
        assertTrue("unknown" in eline)
    }

    @Test fun enginePackExactFilesOnly() {
        assertEquals("absent",
            EnginePack.installedState(emptyList()).first)
        assertEquals("complete",
            EnginePack.installedState(
                EnginePack.FILES).first)
        val partial = EnginePack.installedState(
            EnginePack.FILES.dropLast(1))
        assertEquals("incomplete", partial.first)
        assertTrue(EnginePack.FILES.last()
            in partial.second)
        assertEquals("unknown_files_present",
            EnginePack.installedState(
                EnginePack.FILES + "libevil.so").first)
    }

    @Test fun readyRegressions() {
        fun pf(ram: Int = 4,
            abis: List<String> = arm,
            id: String = "smollm2-360m-q8",
            sha: String? = null,
            size: Long? = null,
            files: List<String>? = null) =
            PrivateMode.preflight(
                ram, 2 * gib, abis, metered = false,
                downloadConsent = true,
                enginePackInstalled = true,
                modelInstalledId = id,
                modelSha256Verified = true,
                modelFilePresent =
                    if (sha != null || size != null)
                        true else null,
                modelFileBytes = size,
                modelFileSha256 = sha,
                enginePackFiles = files)
        assertEquals("READY_PHONE_UNPROVEN",
            pf().verdict)
        assertEquals("BLOCKED", pf(id = "bogus").verdict)
        assertEquals("BLOCKED",
            pf(abis = listOf("x86_64")).verdict)
        assertEquals("BLOCKED",
            pf(ram = 3, id = "qwen2.5-1.5b-q4")
                .verdict)
        val model = PrivateMode.MODELS[0]
        val mismatch = pf(size = model.bytes,
            sha = "0".repeat(64))
        assertEquals("BLOCKED", mismatch.verdict)
        assertEquals("hash_mismatch",
            mismatch.modelFileState)
        assertEquals("BLOCKED",
            pf(files = EnginePack.FILES.dropLast(1))
                .verdict)
        // Legacy boolean form: no fitting model,
        // never ready on the verified flag alone.
        assertEquals("BLOCKED",
            PrivateMode.preflightVerdict(
                2, 2 * gib, true, true, true,
                true, false, false).first)
    }

    @Test fun exactFileFactsReady() {
        val model = PrivateMode.MODELS[0]
        val pf = PrivateMode.preflight(
            0, 2 * gib, arm, metered = false,
            downloadConsent = false,
            enginePackInstalled = true,
            modelInstalledId = model.id,
            ramBytes = (3.7 * gib).toLong(),
            modelFilePresent = true,
            modelFileBytes = model.bytes,
            modelFileSha256 = model.sha256,
            enginePackFiles = EnginePack.FILES)
        assertEquals("READY_PHONE_UNPROVEN", pf.verdict)
        assertEquals(4, pf.ramTierGb)
        assertEquals(0L, pf.downloadBytes)
        assertEquals("not_needed", pf.consentState)
    }

    @Test fun unknownMeteredBlocksPlan() {
        val blocked = PrivateMode.preflight(
            4, 2 * gib, arm, metered = null,
            downloadConsent = true)
        assertEquals("BLOCKED", blocked.verdict)
        assertEquals("unknown", blocked.meteredState)
        assertEquals("metered_unknown_consent_needed",
            blocked.consentState)
        assertEquals("qwen2.5-0.5b-q4",
            blocked.recommendedModelId)
        val granted = PrivateMode.preflight(
            4, 2 * gib, arm, metered = null,
            downloadConsent = true,
            meteredConsent = true)
        assertEquals("DOWNLOAD_PLAN_READY",
            granted.verdict)
    }

    @Test fun proofExpiryBoard() {
        val now = 1_800_000_000L
        val obs = PrivateMode.PROOF_STEPS
            .associateWith { true }
        val stale = PrivateMode.proofBoard(
            obs, PrivateMode.PROOF_STEPS
                .associateWith { now - 31L * 86400 },
            now)
        assertFalse(stale.proven)
        assertEquals(PrivateMode.PROOF_STEPS.size,
            stale.stale)
        assertTrue(stale.nextStep!!.contains("stale"))
        val fresh = PrivateMode.proofBoard(
            obs, PrivateMode.PROOF_STEPS
                .associateWith { now - 29L * 86400 },
            now)
        assertTrue(fresh.proven)
        assertEquals(null, fresh.nextStep)
    }

    @Test fun settingsSurfaceNamesGates() {
        val pf = PrivateMode.preflight(
            4, 2L * 1024 * 1024 * 1024,
            listOf("arm64-v8a"), metered = null,
            downloadConsent = false)
        val board = PrivateMode.proofBoard(
            emptyMap(), emptyMap(), 1_800_000_000L)
        val out = PrivateMode.settingsSurface(pf, board)
        assertTrue(out.contains("blocked"))
        assertTrue(out.contains(
            "download consent not given"))
        assertTrue(out.contains("0/7 passed"))
        assertTrue(out.contains("next step"))
        assertFalse(out.contains(
            "proven on this phone"))
    }
}
