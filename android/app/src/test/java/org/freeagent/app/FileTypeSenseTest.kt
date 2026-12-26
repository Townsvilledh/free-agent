package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FileTypeSenseTest {
    private val png = byteArrayOf(0x89.toByte(), 0x50, 0x4E, 0x47,
        0x0D, 0x0A, 0x1A, 0x0A) + ByteArray(32)
    private val elf = byteArrayOf(0x7F, 0x45, 0x4C, 0x46) + ByteArray(32)

    @Test fun pngVerified() {
        val v = FileTypeSense.classify("photo.png", png)
        assertEquals("png", v.type); assertFalse(v.quarantine)
    }
    @Test fun executableDisguisedQuarantined() {
        val v = FileTypeSense.classify("holiday.jpg", elf)
        assertTrue(v.quarantine); assertEquals("executable", v.family)
    }
    @Test fun zipAsPngMismatch() {
        val v = FileTypeSense.classify("cat.png",
            byteArrayOf(0x50, 0x4B, 0x03, 0x04) + ByteArray(20))
        assertTrue(v.mismatch); assertTrue(v.quarantine)
    }
    @Test fun textSniffed() {
        assertEquals("text",
            FileTypeSense.sniff("hello\n".toByteArray()).first)
    }
    @Test fun traversalRefused() {
        val refused = FileTypeSense.refusedEntries(
            listOf("ok.txt", "../evil.sh", "/abs", "a/b.txt"))
        assertEquals(listOf("../evil.sh", "/abs"), refused)
    }
}
