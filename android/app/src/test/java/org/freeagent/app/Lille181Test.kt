package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 1.0.81 producer mirrors: two modes, measured
 *  mastering grade, keep-or-discard, pack selected. */
class Lille181Test {
    @Test fun twoModesLocked() {
        assertEquals("Meet your AI producer",
            Producer.modeLabel("meet-your-ai-producer"))
        assertEquals("You are the producer",
            Producer.modeLabel("you-are-the-producer"))
        assertEquals("assistant engineer",
            Producer.lilleRole("you-are-the-producer"))
        assertEquals(7, Producer.CRAFT.size)
    }

    @Test fun masterGradeMeasured() {
        assertTrue(Producer.gradeArtefact(
            -14.2, -1.1).first)
        val loud = Producer.gradeArtefact(-8.0, -0.2)
        assertFalse(loud.first)
        assertEquals(2, loud.second.size)
        assertFalse(Producer.gradeArtefact(
            null, null).first)
    }

    @Test fun keepOrDiscardAndPack() {
        assertTrue(Producer.keepOrDiscard("t", "keep"))
        assertFalse(Producer.keepOrDiscard(
            "t", "discard"))
        assertTrue("No third-party AI" in
            Producer.provenanceLabel("Fire", "master"))
        val chosen = BuiltinSkills.select(
            "produce a track, mixing and mastering, " +
                "music producer")
        assertTrue(chosen.any {
            it.name == "music-producer" })
    }
}
