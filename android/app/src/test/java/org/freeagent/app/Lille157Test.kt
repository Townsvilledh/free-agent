package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.57: research latency classes (host loop),
 *  self-improve canonical grounding, engine inference
 *  glue + model checksum gate; phone-unproven. */
class Lille157Test {

    @Test fun engineInferencePack() {
        assertEquals("1.0.57", EnginePack.VERSION)
        assertTrue(EnginePack.FILES.contains(
            "liblille_engine_probe.so"))
        assertTrue(EnginePack.FILES.contains(
            "liblille_engine_inference.so"))
        assertTrue(EngineInference.LLAMA_SYMBOLS
            .contains("llama_tokenize"))
        assertTrue(EngineInference.WHISPER_SYMBOLS
            .contains("whisper_full"))
        assertFalse(PrivateMode.ENGINE_SHIPPED)
        val line = EnginePack.line()
        assertTrue(line.contains("inference glue"))
        assertTrue(line.contains("phone-unproven"))
        assertTrue(line.contains("no local model"))
    }

    @Test fun modelCatalogueGate() {
        val model = PrivateMode.MODELS[1].copy(url = "", sha256 = "")
        val (ok, line) = PrivateMode.modelGate(
            model, 4, Long.MAX_VALUE / 4, false, true)
        assertFalse(ok)
        assertTrue(line.contains("not pinned"))
        val pinned = model.copy(
            url = "https://example.invalid/m",
            sha256 = "a".repeat(64))
        assertFalse(PrivateMode.modelGate(
            pinned, 4, Long.MAX_VALUE / 4,
            false, false).first)
        assertFalse(PrivateMode.modelGate(
            pinned, 4, Long.MAX_VALUE / 4,
            true, true).first)
        assertTrue(PrivateMode.modelGate(
            pinned, 4, Long.MAX_VALUE / 4,
            true, true, meteredConsent = true).first)
        assertTrue(PrivateMode.modelVerify(
            pinned, "A".repeat(64)))
        assertFalse(PrivateMode.modelVerify(
            pinned, "b".repeat(64)))
    }

    @Test fun selfImproveDefect() {
        val task = "Explain how you learn from a " +
            "failed task: what gets distilled and " +
            "what never auto-promotes?"
        assertNotNull(SelfImprove.finishDefect(
            task, "Lagos weather is warm.", false))
        assertNull(SelfImprove.finishDefect(
            task, SelfImprove.description(), true))
        assertNull(SelfImprove.finishDefect(
            "Draft a post", "anything", false))
    }
}
