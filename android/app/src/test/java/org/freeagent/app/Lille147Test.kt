package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.47: five-voice thread, attachments in-thread,
 *  composer draft/size, ember major signal, and the
 *  plan paraphrase dedupe mirror. */
class Lille147Test {

    @Test
    fun fiveVoicesClassifyFromRecordFields() {
        assertEquals(
            ThreadVoices.Voice.USER,
            ThreadVoices.classify("user", false))
        assertEquals(
            ThreadVoices.Voice.LILLE,
            ThreadVoices.classify("assistant", false))
        assertEquals(
            ThreadVoices.Voice.TASK,
            ThreadVoices.classify("assistant", true))
        assertEquals(
            ThreadVoices.Voice.SYSTEM,
            ThreadVoices.classify("system", false))
        assertEquals(
            ThreadVoices.Voice.RECEIPT,
            ThreadVoices.classify(
                "assistant", false, isReceipt = true))
    }

    @Test
    fun attachmentChipFromStoredMarker() {
        assertEquals(
            "photo.jpg",
            ThreadVoices.attachmentName(
                "look [attachment: photo.jpg]"))
        assertNull(ThreadVoices.attachmentName("plain"))
        assertEquals(
            "look",
            ThreadVoices.stripAttachmentMarker(
                "look [attachment: photo.jpg]"))
        assertEquals(
            "Attachment · photo.jpg · 1.5 MB",
            ThreadVoices.attachmentChipLabel(
                "photo.jpg", 1536L * 1024L))
        // Unknown size is never guessed.
        assertEquals(
            "Attachment · photo.jpg",
            ThreadVoices.attachmentChipLabel(
                "photo.jpg", null))
    }

    @Test
    fun draftKeyPerChatAndSizeLabels() {
        assertEquals(
            "draft:chat-1", ThreadVoices.draftKey("chat-1"))
        assertEquals("512 B", ThreadVoices.sizeLabel(512))
        assertEquals(
            "2 KB", ThreadVoices.sizeLabel(2048))
    }

    @Test
    fun majorOnlyForPlannedOrLongJobs() {
        assertFalse(ThreadVoices.isMajor(0, 1))
        assertFalse(ThreadVoices.isMajor(2, 7))
        assertTrue(ThreadVoices.isMajor(3, 1))
        assertTrue(ThreadVoices.isMajor(0, 8))
        // Major alone never celebrates: the gate still
        // demands verified, non-partial, zero open.
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = false, partial = false,
                openItems = 0, major = true,
                alreadyCelebrated = false))
        assertFalse(
            LilleMotion.celebrationAllowed(
                verified = true, partial = true,
                openItems = 0, major = true,
                alreadyCelebrated = false))
        assertTrue(
            LilleMotion.celebrationAllowed(
                verified = true, partial = false,
                openItems = 0, major = true,
                alreadyCelebrated = false))
    }

    @Test
    fun planParaphraseDedupeMirror() {
        assertTrue(
            TaskPlanning.sameWork(
                "Write PLAN.md to workspace and verify " +
                    "by reading it back",
                "PLAN.md written and verified via " +
                    "read-back"))
        assertFalse(
            TaskPlanning.sameWork(
                "check www consistency",
                "check apex consistency"))
    }
}
