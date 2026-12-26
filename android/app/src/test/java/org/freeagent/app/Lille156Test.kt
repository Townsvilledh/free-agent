package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.56: engine per-ABI download pack + JNI
 *  probe glue; engine still not in APK, phone load
 *  unproven. */
class Lille156Test {

    @Test fun arm64FirstAndMeasuredSizes() {
        assertEquals("arm64-v8a", EnginePack.packFor(
            listOf("armeabi-v7a", "arm64-v8a"))!!.abi)
        assertEquals("armeabi-v7a", EnginePack.packFor(
            listOf("armeabi-v7a"))!!.abi)
        assertNull(EnginePack.packFor(listOf("x86_64")))
        val sizes = EnginePack.PACKS.associate {
            it.abi to it.bytes }
        assertEquals(3283849L, sizes["arm64-v8a"])
        assertEquals(2963849L, sizes["armeabi-v7a"])
    }

    @Test fun gates() {
        assertFalse(EnginePack.gate(
            listOf("x86_64"), Long.MAX_VALUE / 4,
            false, true).first)
        val pack = EnginePack.PACKS[0]
        if (pack.sha256.length != 64) {
            val (ok, line) = EnginePack.gate(
                listOf("arm64-v8a"), Long.MAX_VALUE / 4,
                false, true)
            assertFalse(ok)
            assertTrue(line.contains("not pinned"))
        } else {
            assertFalse(EnginePack.gate(
                listOf("arm64-v8a"), Long.MAX_VALUE / 4,
                false, false).first)
            assertFalse(EnginePack.gate(
                listOf("arm64-v8a"), 1024, false,
                true).first)
            assertFalse(EnginePack.gate(
                listOf("arm64-v8a"), Long.MAX_VALUE / 4,
                true, true).first)
            assertTrue(EnginePack.gate(
                listOf("arm64-v8a"), Long.MAX_VALUE / 4,
                true, true, meteredConsent = true).first)
            assertTrue(EnginePack.verify(
                pack, pack.sha256.uppercase()))
            assertFalse(EnginePack.verify(
                pack, "b".repeat(64)))
        }
    }

    @Test fun wordingHonest() {
        assertFalse(PrivateMode.ENGINE_SHIPPED)
        val line = PrivateMode.statusLine(
            4, 2L * 1024 * 1024 * 1024)
        assertTrue(line.contains("download pack"))
        assertTrue(line.contains("9701564"))
        assertTrue(line.contains("phone-unproven"))
        assertTrue(line.contains("no local model"))
        assertTrue(EnginePack.FILES.contains(
            "liblille_engine_probe.so"))
    }
}
