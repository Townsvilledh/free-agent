package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 1.0.83 R9/R10/R15 mirrors: curriculum order, spec gate,
 * checklists, key-authority, classifier extension. */
class Lille183Test {
    @Test fun curriculumOrder() {
        assertEquals("PortSwigger Academy",
            DomainPacks.nextCurriculumStage(emptySet()))
        assertEquals("Lakera Gandalf",
            DomainPacks.nextCurriculumStage(setOf(1, 2)))
        assertNull(DomainPacks.nextCurriculumStage(
            setOf(1, 2, 3)))
    }

    @Test fun designSpecGate() {
        val spec = DomainPacks.DESIGN_SPEC_FIELDS
            .associateWith { "x" }.toMutableMap()
        spec["licence"] = "own-work"
        assertTrue(DomainPacks.designSpecCheck(spec)
            .mayShipAssets)
        spec["licence"] = "paid pro library"
        val v = DomainPacks.designSpecCheck(spec)
        assertTrue(v.referenceOnly)
        assertFalse(v.mayShipAssets)
        spec.remove("licence")
        assertTrue("licence" in
            DomainPacks.designSpecCheck(spec).missing)
    }

    @Test fun checklistsUncheckedNeverPass() {
        val v = DomainPacks.solanaAudit(mapOf(
            "signer_verified" to true,
            "owner_checked" to false))
        assertFalse(v.ok)
        assertEquals(listOf("owner_checked"), v.failed)
        assertTrue("pda_canonical" in v.unchecked)
        val full = DomainPacks.AUTH_CHECKS
            .associateWith { true }.toMutableMap()
        assertTrue(DomainPacks.authChecklist(full).ok)
        full["kid_opaque_lookup"] = false
        assertEquals(listOf("kid_opaque_lookup"),
            DomainPacks.authChecklist(full).critical)
    }

    @Test fun keyAuthorityConcentration() {
        val bad = DomainPacks.keyAuthority(listOf(
            DomainPacks.Authority("upgrade", "ops-key",
                1, hot = true),
            DomainPacks.Authority("treasury", "ops-key",
                1, hot = true)))
        assertFalse(bad.ok)
        assertTrue(bad.findings[0].contains("critical"))
        val good = DomainPacks.keyAuthority(listOf(
            DomainPacks.Authority("upgrade", "council", 3),
            DomainPacks.Authority("treasury", "vault", 2)))
        assertTrue(good.ok)
    }

    @Test fun classifierExtension() {
        val wasm = FileTypeSense.classify("notes.txt",
            byteArrayOf(0, 0x61, 0x73, 0x6D, 1, 0, 0, 0))
        assertEquals("wasm", wasm.type)
        assertTrue(wasm.quarantine)
        val avif = FileTypeSense.classify("stall.avif",
            byteArrayOf(0, 0, 0, 0x18) +
                "ftypavif".toByteArray() + ByteArray(8))
        assertEquals("avif", avif.type)
        assertFalse(avif.quarantine)
        val poly = FileTypeSense.classify("market.png",
            byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47,
                0x0D, 0x0A, 0x1A, 0x0A) + ByteArray(24) +
                byteArrayOf(0x50, 0x4B, 0x03, 0x04) +
                ByteArray(8))
        assertTrue(poly.polyglot)
        assertTrue(poly.quarantine)
    }

    @Test fun newPacksSelected() {
        assertEquals(38, BuiltinSkills.PACKS.size)
        val names = BuiltinSkills.select(
            "jwt kid header and path encoding review")
            .map { it.name }
        assertTrue("auth-checklist" in names)
        for (p in BuiltinSkills.PACKS)
            assertTrue(p.name,
                BuiltinSkills.scan(p).isEmpty())
    }
}
