package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.58: model checksum pinning (official HF GGUF,
 *  SHA-256 verified by streamed download hash on host
 *  2026-12-15), consent/space/metered gate, deletable;
 *  research/browser/planning/writing classes are host
 *  loop; phone-unproven, ENGINE_UNPROVEN. */
class Lille158Test {

    @Test fun pinnedModels() {
        val pinned = PrivateMode.MODELS.filter {
            it.sha256.length == 64 }
        assertTrue(pinned.size >= 2)
        for (m in pinned) {
            assertTrue(m.url.startsWith(
                "https://huggingface.co/"))
            assertTrue(m.url.contains("/resolve/"))
            assertTrue(PrivateMode.modelGate(
                m, 8, Long.MAX_VALUE / 4,
                false, true).first)
            assertFalse(PrivateMode.modelGate(
                m, 8, Long.MAX_VALUE / 4,
                false, false).first)
            assertFalse(PrivateMode.modelGate(
                m, 8, Long.MAX_VALUE / 4,
                true, true).first)
            assertTrue(PrivateMode.modelVerify(
                m, m.sha256.uppercase()))
        }
        val byId = PrivateMode.MODELS.associateBy { it.id }
        assertEquals(386404992L,
            byId["smollm2-360m-q8"]!!.bytes)
        assertEquals(491400032L,
            byId["qwen2.5-0.5b-q4"]!!.bytes)
        assertFalse(PrivateMode.ENGINE_SHIPPED)
    }
}
