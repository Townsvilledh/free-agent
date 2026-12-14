package org.freeagent.app

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.54: transcript grounding, research/planning
 *  frontier, native lane dispatch proof pending.
 *  Phone shapes unproven. */
class Lille154Test {

    @Test fun transcriptDescriptionGrounded() {
        val d = TranscriptFacts.description()
        assertTrue(d.contains("RecyclerView"))
        assertTrue(d.contains("TranscriptAdapter"))
        assertTrue(d.contains(
            "only visible bubbles attach"))
        assertTrue(d.contains("onViewRecycled"))
        assertTrue(d.contains("Latest pill"))
        assertTrue(d.contains("do not invent one"))
        assertFalse(d.contains("Room DB is"))
    }

    @Test fun selffactsTranscriptLine() {
        assertTrue(SelfFacts.promptLine()
            .contains("RecyclerView"))
    }

    @Test fun nativeLaneStillHonest() {
        assertFalse(PrivateMode.ENGINE_SHIPPED)
        val line = PrivateMode.nativeLaneLine()
        assertTrue(line.contains("pinned-NDK"))
        assertTrue(line.contains("banned"))
    }
}
