package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.69 (Ethuram phone 22 Dec): X profile task
 * "starts stops halfway no greeting/continue" — a
 * re-tap of a live packaged task must continue it. */
class Lille169Test {

    @Test fun retapPausedResumesNow() {
        assertEquals(
            TaskControl.RetapAction.RESUME_NOW,
            TaskControl.retapAction(TaskStates.PAUSED)
        )
        assertEquals(
            TaskControl.RetapAction.RESUME_NOW,
            TaskControl.retapAction(TaskStates.WAITING_ROUTE)
        )
    }

    @Test fun retapParkedReopensPanel() {
        assertEquals(
            TaskControl.RetapAction.REOPEN_PANEL,
            TaskControl.retapAction(TaskStates.PARKED_AT_WALL)
        )
    }

    @Test fun retapGoingSaysSo() {
        assertEquals(
            TaskControl.RetapAction.ALREADY_GOING,
            TaskControl.retapAction(TaskStates.RUNNING)
        )
        assertEquals(
            TaskControl.RetapAction.ALREADY_GOING,
            TaskControl.retapAction(TaskStates.QUEUED)
        )
    }

    @Test fun startGreetsByName() {
        val ack = TaskControl.packagedStartAck(
            "creating my X account"
        )
        assertTrue(ack.contains("creating my X account"))
        assertTrue(ack.contains("exact tap"))
    }

    @Test fun resumeGreetsWithStep() {
        val ack = TaskControl.packagedResumeAck(
            "creating her X account", 7
        )
        assertTrue(ack.contains("Picking it back up"))
        assertTrue(ack.contains("step 7"))
    }
}
