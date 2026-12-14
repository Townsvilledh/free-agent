package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.52: voice notes/dictation/voice-out, steering
 * sends, attachment understanding + media viewer,
 * mini-agent Private-mode spike plumbing, description
 * grounding. Pure logic; phone shapes unproven on A12.
 */
class Lille152Test {

    @Test fun voiceSendsInstantlyNeverTranscribeFirst() {
        assertTrue(VoiceNotes.canSend("recorded"))
        assertTrue(VoiceNotes.transition("recorded", "sent"))
        assertFalse(VoiceNotes.transition(
            "recorded", "transcribed"))
        assertTrue(VoiceNotes.noteLabel("sent", 7)
            .contains("sent; transcribing"))
        assertTrue(VoiceNotes.turnContent("")
            .contains("do not claim to have heard"))
        assertTrue(VoiceNotes.turnContent("hello")
            .contains("[voice note transcript] hello"))
    }

    @Test fun a12RecognizerLimitsNamed() {
        assertFalse(VoiceNotes
            .onDeviceFileTranscription(31))
        assertTrue(VoiceNotes
            .onDeviceFileTranscription(33))
        assertTrue(VoiceNotes.recognizerNote(31)
            .contains("Android 12"))
    }

    @Test fun whisperDownloadGate() {
        val m = VoiceNotes.WHISPER_MODELS[0]
        assertEquals(31L * 1024 * 1024, m.bytes)
        assertFalse(VoiceNotes.downloadGate(
            m, 1024, false, false).first)
        assertFalse(VoiceNotes.downloadGate(
            m, 10L * 1024 * 1024 * 1024, true, false).first)
        assertTrue(VoiceNotes.downloadGate(
            m, 10L * 1024 * 1024 * 1024, true, true).first)
    }

    @Test fun dictationMergeAndTtsChunks() {
        assertEquals("hello world",
            VoiceNotes.dictationMerge("hello", "world"))
        assertEquals("hi", VoiceNotes.dictationMerge("hi", ""))
        assertTrue(VoiceNotes.ttsChunks(
            "One. " + "x ".repeat(300)).size > 1)
    }

    @Test fun steeringSends() {
        assertTrue(TaskSteer.isSteerSend(
            "use the mirror instead", true))
        assertTrue(TaskSteer.isSteerSend(
            "also check the registry", true))
        assertFalse(TaskSteer.isSteerSend(
            "use the mirror instead", false))
        assertFalse(TaskSteer.isSteerSend(
            "what is the price of bitcoin", true))
        assertTrue(TaskSteer.steerAck("T", "running", 3)
            .contains("nothing restarted"))
    }

    @Test fun attachmentUnderstandingHonest() {
        val (text, trunc) = AttachmentSense.extractText(
            "hello attachment".toByteArray())
        assertEquals("hello attachment", text)
        assertFalse(trunc)
        assertEquals("" to false, AttachmentSense
            .extractText(byteArrayOf(0, 1, 2)))
        assertFalse(AttachmentSense.visionGate(false).first)
        val turn = AttachmentSense.turnContent("look", listOf(
            AttachmentSense.Item("a.png", "image"),
            AttachmentSense.Item("b.txt", "text",
                "real contents")))
        assertTrue(turn.contains("not seen"))
        assertTrue(turn.contains("real contents"))
        assertEquals("image",
            AttachmentSense.viewerKind("image"))
        assertEquals("file",
            AttachmentSense.viewerKind("zip"))
    }

    @Test fun privateModeSpikeHonest() {
        assertFalse(PrivateMode.ENGINE_SHIPPED)
        val offered = PrivateMode.offered(
            4, 2L * 1024 * 1024 * 1024).map { it.id }
        assertTrue("qwen2.5-0.5b-q4" in offered)
        assertFalse("qwen2.5-1.5b-q4" in offered)
        assertEquals("held-on-phone",
            PrivateMode.privateRoute(false, false).first)
        assertTrue(PrivateMode.statusLine(
            4, 2L * 1024 * 1024 * 1024)
            .contains("not in this build yet"))
    }

    @Test fun descriptionGrounding() {
        val d = SelfImprove.description()
        for (needle in listOf("held-out", "quarantines",
            "advisory-only", "auto-promote", "redacted"))
            assertTrue(d.contains(needle))
    }

    @Test fun speakInMessageMenu() {
        assertEquals(
            listOf("Reply", "Copy", "Speak", "Share"),
            MessageActions.ITEMS.map { it.title })
    }
}
