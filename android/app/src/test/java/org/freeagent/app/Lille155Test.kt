package org.freeagent.app

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.55: native engine source pinned into the
 *  dispatch-proven lane, wording accurate, engine
 *  still not in APK. Phone shapes unproven. */
class Lille155Test {

    @Test fun nativeDispatchProvenWording() {
        assertFalse(PrivateMode.ENGINE_SHIPPED)
        val line = PrivateMode.nativeLaneLine()
        assertTrue(line.contains("dispatch-proven"))
        assertTrue(line.contains("9696023"))
        assertTrue(line.contains("pinned"))
        assertTrue(line.contains("MIT"))
        assertTrue(line.contains("banned"))
        assertFalse(line.contains("unproven until"))
        assertTrue(PrivateMode.ENGINE_NOTE
            .contains("not in this build yet"))
        assertTrue(PrivateMode.ENGINE_NOTE
            .contains("download"))
    }

    @Test fun engineCommitsPinned() {
        assertTrue(PrivateMode.LLAMA_COMMIT
            .matches(Regex("[0-9a-f]{40}")))
        assertTrue(PrivateMode.WHISPER_COMMIT
            .matches(Regex("[0-9a-f]{40}")))
    }
}
