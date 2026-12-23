package org.freeagent.app

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.70 (Ethuram phone 23 Dec): her X profile task
 *  "goes back and does not complete at all". Four
 *  root defects, each pinned:
 *  1. panel attach destroyed her lille-own WebView;
 *  2. a FAILED record re-tap enqueued a pass that
 *     threw illegal failed -> running in the worker;
 *  3. the oldest live record shadowed newer runs;
 *  4. her own mailbox code parked as Ethuram's wall. */
class Lille170Test {

    // ---- 1. attach never switches jars ----

    @Test fun attachKeepsExistingLaneJar() {
        // The defect: UI attach resolved to USER and
        // destroyed the lille-own page mid-signup.
        assertEquals(
            BrowserProfiles.LILLE_OWN,
            BrowserProfiles.attachProfile(
                BrowserProfiles.LILLE_OWN, true,
                BrowserProfiles.LILLE_OWN, true
            )
        )
        assertEquals(
            BrowserProfiles.USER,
            BrowserProfiles.attachProfile(
                BrowserProfiles.USER, true,
                BrowserProfiles.LILLE_OWN, true
            )
        )
    }

    @Test fun attachFreshLaneUsesRecordJar() {
        assertEquals(
            BrowserProfiles.LILLE_OWN,
            BrowserProfiles.attachProfile(
                BrowserProfiles.USER, false,
                BrowserProfiles.LILLE_OWN, true
            )
        )
        assertEquals(
            BrowserProfiles.USER,
            BrowserProfiles.attachProfile(
                BrowserProfiles.USER, false, null, true
            )
        )
    }

    @Test fun attachWithoutMultiProfileShowsSharedJar() {
        // Panel never throws on the UI thread; the
        // worker still parks the own flow honestly.
        assertEquals(
            BrowserProfiles.USER,
            BrowserProfiles.attachProfile(
                BrowserProfiles.LILLE_OWN, false,
                BrowserProfiles.LILLE_OWN, false
            )
        )
    }

    // ---- 2. failed retry is a legal path ----

    @Test fun failedRetryRequeuesThroughQueued() {
        assertEquals(
            TaskStates.QUEUED,
            TaskStates.retryRequeue(TaskStates.FAILED)
        )
        assertEquals(
            TaskStates.QUEUED,
            TaskStates.retryRequeue(TaskStates.NEEDS_RUNNER)
        )
        // The full door path is legal end to end.
        assertTrue(
            TaskStates.canTransition(
                TaskStates.FAILED, TaskStates.QUEUED
            )
        )
        assertTrue(
            TaskStates.canTransition(
                TaskStates.QUEUED, TaskStates.RUNNING
            )
        )
        // Direct failed -> running stays illegal: the
        // requeue is the one sanctioned edge.
        assertFalse(
            TaskStates.canTransition(
                TaskStates.FAILED, TaskStates.RUNNING
            )
        )
    }

    @Test fun liveStatesRunDirectly() {
        for (state in listOf(
            TaskStates.QUEUED, TaskStates.RUNNING,
            TaskStates.PAUSED, TaskStates.PARKED_AT_WALL,
            TaskStates.WAITING_ROUTE,
            TaskStates.WAITING_NETWORK
        )) {
            assertNull(TaskStates.retryRequeue(state))
            assertTrue(
                state,
                TaskStates.canTransition(state, TaskStates.RUNNING) ||
                    state == TaskStates.RUNNING
            )
        }
    }

    @Test fun exportVerdictReachableFromEntryStates() {
        // Host/code export at the runner door, before
        // the RUNNING stamp — was RUNNING-only, so a
        // queued export threw and zombied the record.
        for (state in listOf(
            TaskStates.QUEUED, TaskStates.PAUSED,
            TaskStates.WAITING_ROUTE,
            TaskStates.WAITING_NETWORK, TaskStates.RUNNING
        )) {
            assertTrue(
                state,
                TaskStates.canTransition(
                    state, TaskStates.NEEDS_RUNNER
                )
            )
        }
    }

    @Test fun retapFailedResumesNow() {
        assertEquals(
            TaskControl.RetapAction.RESUME_NOW,
            TaskControl.retapAction(TaskStates.FAILED)
        )
        assertEquals(
            TaskControl.RetapAction.RESUME_NOW,
            TaskControl.retapAction(TaskStates.NEEDS_RUNNER)
        )
    }

    // ---- 3. newest live record, not oldest ----

    private fun rec(
        id: String, title: String, state: String,
        created: Long, updated: Long
    ): JSONObject = JSONObject()
        .put("id", id).put("title", title)
        .put("state", state)
        .put("createdAt", created)
        .put("updatedAt", updated)

    @Test fun newestLiveRecordWinsOverStaleFailed() {
        val stale = rec(
            "old", XAccountTask.TITLE, TaskStates.FAILED,
            100, 200
        )
        val fresh = rec(
            "new", XAccountTask.TITLE, TaskStates.PAUSED,
            300, 400
        )
        val picked = TaskControl.newestLiveRecord(
            listOf(stale, fresh), setOf(XAccountTask.TITLE)
        )
        assertEquals("new", picked?.optString("id"))
    }

    @Test fun newestLiveRecordSkipsTerminalAndForeign() {
        val done = rec(
            "done", XAccountTask.TITLE,
            TaskStates.COMPLETED, 900, 999
        )
        val foreign = rec(
            "other", "Some other task", TaskStates.RUNNING,
            950, 998
        )
        val live = rec(
            "live", XAccountTask.LEGACY_TITLE,
            TaskStates.PARKED_AT_WALL, 100, 200
        )
        val picked = TaskControl.newestLiveRecord(
            listOf(done, foreign, live),
            setOf(XAccountTask.TITLE, XAccountTask.LEGACY_TITLE)
        )
        assertEquals("live", picked?.optString("id"))
        assertNull(
            TaskControl.newestLiveRecord(
                listOf(done), setOf(XAccountTask.TITLE)
            )
        )
    }

    // ---- 4. her mailbox code is not his wall ----

    @Test fun ownMailboxCodeIsNotAWall() {
        val task = JSONObject()
            .put(
                XCreationPhases.ADDRESS_FIELD,
                "lille@example-mail.com"
            )
        assertTrue(XCreationPhases.isOwnMailboxCode(task, "code"))
        // Human checks stay walls, always.
        assertFalse(
            XCreationPhases.isOwnMailboxCode(task, "captcha")
        )
        assertFalse(
            XCreationPhases.isOwnMailboxCode(task, "phone")
        )
        assertFalse(
            XCreationPhases.isOwnMailboxCode(
                task, "login-challenge"
            )
        )
    }

    @Test fun codeWithoutCommittedMailboxStaysAWall() {
        assertFalse(
            XCreationPhases.isOwnMailboxCode(JSONObject(), "code")
        )
    }
}
