package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.17 battery round 4, classes 1–6 (device mirror):
 * degenerate-finish close, plain-text narration recovery,
 * the core-path browser allowlist actually firing,
 * verify-task live-fetch enforcement, research answers
 * as content claims, and the recursive learning loop.
 * The shapes replayed are round 4's failure SHAPES
 * (a finish with no answer in it; three plain-text
 * replies; a job naming Wikipedia; a verify finish
 * with no live fetch; research items with no grounded
 * field; a task record deriving its own lesson), never
 * the battery's tasks or their expected outputs.
 */
class Lille117Test {

    private fun messages(vararg turns: Pair<String, String>): JSONArray {
        val arr = JSONArray()
        for ((role, content) in turns) {
            arr.put(JSONObject().put("role", role).put("content", content))
        }
        return arr
    }

    private fun record(
        id: String, state: String, steps: Int, text: String,
        msgs: JSONArray = JSONArray(),
        extra: (JSONObject) -> Unit = {}
    ): JSONObject {
        val rec = JSONObject()
            .put("id", id)
            .put("state", state)
            .put("steps", steps)
            .put("text", text)
            .put("messages", msgs)
        extra(rec)
        return rec
    }

    private class MemIO(var text: String? = null) : TextIO {
        override fun read(): String? = text
        override fun write(text: String) {
            this.text = text
        }
    }

    // ---------- class 1: degenerate finish ----------

    @Test
    fun scheduleShapeFinishWithNoAnswerIsDegenerate() {
        // The round-4 schedule-b shape: the finish
        // carries no date at all while the task asks
        // for one ("what date ...?"). It fires on the
        // DATE-DEMANDED branch of (b) — the "Tool
        // result (run)" observation is NOT execution
        // evidence: the device has no run_python /
        // run_tests tool, so a `run` observation's
        // numbers are source content, not a computed
        // answer. (The evidence branch is pinned by
        // executionEvidenceFiresWhenSummaryAssertsNothing.)
        val observations = listOf(
            "Tool result (run): Counting working days: the " +
                "10th working day is Friday 11 December 2026."
        )
        val reason = FinishChecks.degenerateReason(
            "Context or requested output too long.",
            claimedOutputs = emptyList(),
            producedOutputs = emptyList(),
            producedContents = emptyMap(),
            observations = observations,
            steerTexts = emptyList(),
            taskText = "What date is 10 working days after " +
                "27 November 2026?"
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("date or time"))
    }

    @Test
    fun executionEvidenceFiresWhenSummaryAssertsNothing() {
        // Rule (b)'s evidence branch: a routed
        // computer-lane run_python observation printed
        // the computed date; the finish asserts no date
        // or number at all and claims no output. The
        // task text asks for nothing in the demanded
        // needles, so only the evidence branch can fire.
        val reason = FinishChecks.degenerateReason(
            "Context or requested output too long.",
            claimedOutputs = emptyList(),
            producedOutputs = emptyList(),
            producedContents = emptyMap(),
            observations = listOf(
                "Tool result (run_python): the 10th working " +
                    "day is 2026-12-11"
            ),
            steerTexts = emptyList(),
            taskText = "Do the working-days computation."
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("2026-12-11"))
    }

    @Test
    fun finishAssertingAWrongValueIsNotDegenerate() {
        // A finish asserting a WRONG value is a
        // contradiction, not a degenerate finish: the
        // consistency checks own that verdict. Rule (b)
        // fires only when the summary asserts NO date
        // or number at all — this one asserts
        // 14 January 2027.
        assertNull(
            FinishChecks.degenerateReason(
                "The deadline is Friday 14 January 2027.",
                claimedOutputs = emptyList(),
                producedOutputs = emptyList(),
                producedContents = emptyMap(),
                observations = listOf(
                    "Tool result (run_python): the 10th working " +
                        "day is 2026-12-11"
                ),
                steerTexts = emptyList(),
                taskText = "What date is 10 working days after " +
                    "27 November 2026?"
            )
        )
    }

    @Test
    fun readFileCorpusDoesNotMakeAProseFinishDegenerate() {
        // The round-2 wallet shape: the files the run
        // READ contain balances and fees, but the finish
        // is a prose report of qualitative findings
        // ("Wallet A is self-custody; Wallet B is
        // custodial and requires KYC.") asserting no
        // number. Read/fetch content is source content,
        // not execution evidence, and the task asks for
        // no figure or date — so rule (b) must not fire.
        assertNull(
            FinishChecks.degenerateReason(
                "Wallet A is self-custody; Wallet B is " +
                    "custodial and requires KYC.",
                claimedOutputs = emptyList(),
                producedOutputs = emptyList(),
                producedContents = emptyMap(),
                observations = listOf(
                    "Tool result (read_note): Wallet A balance " +
                        "5.2 BTC, fee 0.001. Wallet B balance " +
                        "3.0 BTC, fee 0.002."
                ),
                steerTexts = emptyList(),
                taskText = "Compare the two wallets and report " +
                    "which is self-custody."
            )
        )
    }

    @Test
    fun numberDemandedFinishWithNoFigureIsDegenerate() {
        // Rule (b)'s demanded branch needs no execution
        // evidence: the task asks for a figure and the
        // summary states none.
        val reason = FinishChecks.degenerateReason(
            "I checked the registry.",
            claimedOutputs = emptyList(),
            producedOutputs = emptyList(),
            producedContents = emptyMap(),
            observations = emptyList(),
            steerTexts = emptyList(),
            taskText = "How many names are in the registry?"
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("figure"))
    }

    @Test
    fun proseFinishWithNoDemandAndNoEvidenceIsNotDegenerate() {
        // No execution evidence, no demanded figure or
        // date, no produced file: a prose completion
        // stands. There is no rule (d) — the core tried
        // one and removed it after it false-positived
        // on legitimate prose completions.
        assertNull(
            FinishChecks.degenerateReason(
                "Wallet A is self-custody; Wallet B is " +
                    "custodial and requires KYC.",
                claimedOutputs = emptyList(),
                producedOutputs = emptyList(),
                producedContents = emptyMap(),
                observations = emptyList(),
                steerTexts = emptyList(),
                taskText = "Summarise the wallet comparison."
            )
        )
    }

    @Test
    fun finishStatingTheComputedDateIsNotDegenerate() {
        val observations = listOf(
            "Tool result (run_python): Counting working days: " +
                "the 10th working day is Friday 11 December 2026."
        )
        assertNull(
            FinishChecks.degenerateReason(
                "The deadline is Friday 11 December 2026.",
                claimedOutputs = emptyList(),
                producedOutputs = emptyList(),
                producedContents = emptyMap(),
                observations = observations,
                steerTexts = emptyList()
            )
        )
    }

    @Test
    fun finishEchoingALoopSteerIsDegenerate() {
        val steer = "Reply with exactly one fenced JSON tool " +
            "block, or finish."
        val reason = FinishChecks.degenerateReason(
            "Reply with exactly one fenced JSON tool block, " +
                "or finish. I did the work.",
            claimedOutputs = emptyList(),
            producedOutputs = emptyList(),
            producedContents = emptyMap(),
            observations = listOf(
                "Tool result (web_search): some result"
            ),
            steerTexts = listOf(steer)
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("steer"))
        // Quoting a tool result is not an echo.
        assertNull(
            FinishChecks.echoedSteer(
                "The search showed the summit closes " +
                    "20 December 2026.",
                listOf(steer)
            )
        )
    }

    @Test
    fun fileTaskFinishNamingNothingIsDegenerate() {
        val contents = mapOf(
            "report.txt" to "The median of 7, 1, 9, 3, 5 is 5."
        )
        val reason = FinishChecks.degenerateReason(
            "All done, everything worked.",
            claimedOutputs = emptyList(),
            producedOutputs = listOf("report.txt"),
            producedContents = contents,
            observations = listOf(
                "Tool result (write_note): wrote report.txt (36 chars)"
            ),
            steerTexts = emptyList()
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("report.txt"))
        // Naming the produced file stands.
        assertNull(
            FinishChecks.degenerateReason(
                "Done — the answer is in report.txt.",
                claimedOutputs = emptyList(),
                producedOutputs = listOf("report.txt"),
                producedContents = contents,
                observations = listOf(
                    "Tool result (write_note): wrote report.txt (36 chars)"
                ),
                steerTexts = emptyList()
            )
        )
        // Quoting a fragment of the produced file stands.
        assertNull(
            FinishChecks.degenerateReason(
                "Done — the file says the median of 7, 1, 9, " +
                    "3, 5 is 5.",
                claimedOutputs = emptyList(),
                producedOutputs = listOf("report.txt"),
                producedContents = contents,
                observations = listOf(
                    "Tool result (write_note): wrote report.txt (36 chars)"
                ),
                steerTexts = emptyList()
            )
        )
    }

    @Test
    fun emptySummaryIsDegenerate() {
        assertNotNull(
            FinishChecks.degenerateReason(
                "   ",
                claimedOutputs = emptyList(),
                producedOutputs = emptyList(),
                producedContents = emptyMap(),
                observations = emptyList(),
                steerTexts = emptyList()
            )
        )
    }

    // ---------- class 2: plain-text narration recovery ----------

    @Test
    fun plainTextRepairFiresAfterThreeAndStatesTheFormat() {
        assertEquals(3, MalformedRepair.PLAIN_TEXT_REPAIR_AFTER)
        val steer = MalformedRepair.plainTextRepairSteer()
        assertTrue(steer.contains("plain text"))
        assertTrue(steer.contains("three times"))
        assertTrue(steer.contains("fenced JSON block"))
        assertTrue(steer.contains("\"tool\""))
        // Plain text is not a malformed attempt — the
        // narration lane owns it, not the malformed lane.
        assertNull(MalformedRepair.attempted("I will do it next."))
    }

    // ---------- class 3: browser allowlist actually firing ----------

    @Test
    fun jobNamingWikipediaAuthorisesItEndToEnd() {
        val job = "Open the Wikipedia article for Lagos, " +
            "read it and extract one concrete fact."
        val plan = TaskTools.planFor(job)
        assertTrue(plan.requiresBrowser)
        assertTrue(plan.browserDomains.contains("en.wikipedia.org"))
        assertTrue(plan.browserDomains.contains("wikipedia.org"))
        // The stamped record carries the derivation, and
        // the gate reads the record — not a snapshot taken
        // before derivation.
        val stored = JSONObject().put("text", job)
        TaskTools.stampPlan(stored, plan)
        val back = TaskTools.planFromRecord(stored)!!
        assertTrue(
            BrowserPerception.domainAllowed(
                "https://en.wikipedia.org/wiki/Lagos",
                back.browserDomains
            )
        )
        assertTrue(
            BrowserPerception.domainAllowed(
                "https://en.wikipedia.org/wiki/Nigeria",
                back.browserDomains
            )
        )
        assertFalse(
            BrowserPerception.domainAllowed(
                "https://example.com/",
                back.browserDomains
            )
        )
    }

    @Test
    fun jobNamingExampleComAuthorisesIt() {
        val job = "Go to example.com and tell me the main heading."
        val plan = TaskTools.planFor(job)
        assertTrue(plan.requiresBrowser)
        assertTrue(plan.browserDomains.contains("example.com"))
        val stored = JSONObject().put("text", job)
        TaskTools.stampPlan(stored, plan)
        assertTrue(
            BrowserPerception.domainAllowed(
                "https://example.com/",
                TaskTools.planFromRecord(stored)!!.browserDomains
            )
        )
    }

    @Test
    fun emptyAllowlistDeniesEveryOpen() {
        assertFalse(
            BrowserPerception.domainAllowed(
                "https://en.wikipedia.org/wiki/Lagos",
                emptyList()
            )
        )
        assertFalse(
            BrowserPerception.domainAllowed(
                "https://example.com/", emptyList()
            )
        )
    }

    @Test
    fun ownProductVerifyJobAuthorisesCanonicalHosts() {
        val plan = TaskTools.planFor(
            "Check the latest version of Lille"
        )
        assertTrue(plan.requiresBrowser)
        assertTrue(plan.browserDomains.contains("raw.githubusercontent.com"))
        assertTrue(plan.browserDomains.contains("fluidwallet.dpdns.org"))
        assertTrue(plan.browserDomains.contains("github.com"))
        // A job about her product that asks for no live
        // value does not drag the browser in.
        val notePlan = TaskTools.planFor(
            "Write a note about Lille's referral link"
        )
        assertFalse(notePlan.requiresBrowser)
        assertTrue(notePlan.browserDomains.isEmpty())
    }

    // ---------- class 4: verify live-fetch enforcement ----------

    @Test
    fun verifyFinishWithNoFetchIsBounced() {
        val text = "Check the latest version of Lille"
        val summary = "The latest version is 1.0.12."
        assertTrue(FinishChecks.isVerifyShaped(text, summary))
        val missing = FinishChecks.verifyFetchMissing(
            text, summary, emptyList()
        )
        assertNotNull(missing)
        assertTrue(missing!!.contains("raw.githubusercontent.com"))
    }

    @Test
    fun verifyFinishAfterFetchingVersionJsonStands() {
        val text = "Check the latest version of Lille"
        val summary = "The latest version is 1.0.12."
        val observations = listOf(
            "Tool result (browser_open): BROWSER_OK opened " +
                "https://raw.githubusercontent.com/Townsvilledh/" +
                "free-agent/apk/version.json"
        )
        assertNull(
            FinishChecks.verifyFetchMissing(
                text, summary, observations)
        )
    }

    @Test
    fun verifyFetchDeniedOrErroredDoesNotCount() {
        val text = "Check how many names the Fluid names " +
            "registry holds"
        val summary = "The registry holds 39 names."
        assertTrue(FinishChecks.isVerifyShaped(text, summary))
        // An allowlist denial naming the host is not a fetch.
        assertNotNull(
            FinishChecks.verifyFetchMissing(
                text, summary, listOf(
                    "Tool result (browser_open): error: domain " +
                        "fluidwallet.dpdns.org is not in this " +
                        "task's browser allowlist (none authorised)"
                ))
        )
        // A search surfacing the registry host does count.
        assertNull(
            FinishChecks.verifyFetchMissing(
                text, summary, listOf(
                    "Tool result (web_search): Fluid names " +
                        "registry (https://fluidwallet.dpdns.org/" +
                        "names.json) — 39 names"
                ))
        )
    }

    @Test
    fun nonVerifyTaskOwesNoFetch() {
        assertFalse(
            FinishChecks.isVerifyShaped(
                "Write a note about the meeting", "Done.")
        )
        assertNull(
            FinishChecks.verifyFetchMissing(
                "Write a note about the meeting", "Done.",
                emptyList())
        )
    }

    // ---------- class 5: research items need grounded fields ----------

    @Test
    fun researchItemWithoutAGroundedFieldIsCaught() {
        val corpus = listOf(
            "Tool result (web_search): Open Source Summit " +
                "Lagos 2026 — applications close " +
                "20 December 2026. Devpost Lagos Hackathon — " +
                "prizes total \$5,000."
        )
        val summary = "### 1. **Open Source Summit Lagos 2026**\n" +
            "Applications close 20 December 2026.\n" +
            "### 2. **Devpost Lagos Hackathon**\n" +
            "A hackathon in Lagos."
        val missing = FinishChecks.itemsMissingGroundedFields(
            summary, corpus, fetchDemanded = false)
        assertEquals(
            listOf("Devpost Lagos Hackathon"), missing)
    }

    @Test
    fun researchItemsWithGroundedFieldsStand() {
        val corpus = listOf(
            "Tool result (web_search): Open Source Summit " +
                "Lagos 2026 — applications close " +
                "20 December 2026. Devpost Lagos Hackathon — " +
                "prizes total \$5,000."
        )
        val summary = "### 1. **Open Source Summit Lagos 2026**\n" +
            "Applications close 20 December 2026.\n" +
            "### 2. **Devpost Lagos Hackathon**\n" +
            "Prizes total \$5,000."
        assertTrue(
            FinishChecks.itemsMissingGroundedFields(
                summary, corpus, fetchDemanded = false).isEmpty()
        )
    }

    @Test
    fun planStepItemsAreNotResearchItems() {
        // An item tracing only to her own working (not to
        // a fetched source) is skipped by the fields check
        // — the unsourced-items check owns it instead.
        val corpus = listOf(
            "Tool result (web_search): Open Source Summit " +
                "Lagos 2026 — applications close " +
                "20 December 2026."
        )
        val summary = "### 1. **Open Source Summit Lagos 2026**\n" +
            "Applications close 20 December 2026.\n" +
            "### 2. **Draft the outreach plan**\n" +
            "Write the steps down first."
        assertTrue(
            FinishChecks.itemsMissingGroundedFields(
                summary, corpus, fetchDemanded = false).isEmpty()
        )
    }

    // ---------- class 6: recursive learning loop ----------

    @Test
    fun lessonsLiveInMemorySnapshotAndBackup() {
        val io = MemIO()
        val memory = AgentMemory(io)
        // An old document with no lessons section loads
        // fine and gains one (backward-compatible load).
        io.text = "{\"core\":{\"user\":[],\"persona\":[]," +
            "\"current_goals\":[]},\"journal\":[]}"
        assertTrue(memory.lessons().isEmpty())
        val lesson = TaskLessons.fromGrade(
            shape = TaskLessons.SHAPE_DEGENERATE_FINISH,
            kind = TaskLessons.KIND_ANSWER,
            taskRef = "schedule-b (battery round 4)",
            text = "A finish with no answer in it must not " +
                "close as completed.",
            premise = "finish with no answer evidence is bounced",
            gradeRef = "lille-1.0.16/battery/GRADE.md",
            steps = listOf(4),
            tools = listOf("finish"),
            at = 1000L
        )
        assertTrue(lesson.optString("source")
            .startsWith("grade:"))
        memory.addLesson(lesson, 1000L)
        assertEquals(1, memory.lessons().size)
        val snapshot = memory.snapshot()
        assertTrue(snapshot.contains("[lessons]"))
        assertTrue(snapshot.contains("degenerate-finish"))
        assertTrue(snapshot.contains("no answer in it"))
        // The lesson rides the backup: the agent-state
        // document carries the memory section, and the
        // payload carries the agent-state document.
        val agentState = JSONObject()
            .put("sections", JSONObject()
                .put("memory", io.text!!))
            .toString()
        val payload = BackupPayload.build(
            username = "ethuram",
            address = "0xabc",
            createdAt = 2000L,
            chatsText = null,
            tasksText = null,
            proactiveText = null,
            prefs = emptyMap(),
            vaultSecrets = emptyMap(),
            vaultAccounts = null,
            sessions = null,
            agentStateText = agentState
        )
        val parsed = BackupPayload.parse(payload)
        assertNotNull(parsed)
        assertNotNull(parsed!!.agentStateText)
        assertTrue(parsed.agentStateText!!.contains("lessons"))
        assertTrue(
            parsed.agentStateText!!.contains("degenerate-finish"))
        // The lesson is journalled as a lesson write.
        assertTrue(io.text!!.contains("\"kind\":\"lesson\""))
    }

    @Test
    fun lessonSectionCapsAndKeepsTheNewest() {
        val io = MemIO()
        val memory = AgentMemory(io)
        for (i in 1..(AgentMemory.LESSONS_CAP + 5)) {
            memory.addLesson(
                JSONObject()
                    .put("shape", "narration-pause")
                    .put("task", "t$i")
                    .put("text", "lesson $i")
                    .put("steps", JSONArray().put(i))
                    .put("tools", JSONArray())
                    .put("status", "active")
                    .put("escalations", 0)
                    .put("source", "task")
                    .put("at", i.toLong()),
                i.toLong()
            )
        }
        val kept = memory.lessons()
        assertEquals(AgentMemory.LESSONS_CAP, kept.size)
        assertEquals("t6", kept.first().optString("task"))
    }

    private fun narrationRecord(id: String): JSONObject {
        val msgs = messages(
            "system" to "You are Lille.",
            "user" to "Do the work.",
            "assistant" to "I will start by reading the notes.",
            "assistant" to "Next I will check the calendar.",
            "assistant" to "Then I will write the summary."
        )
        return record(
            id, TaskStates.PAUSED, 5, "Do the work.", msgs
        ) { it.put(MalformedRepair.PLAIN_TEXT_STREAK_FIELD, 3) }
    }

    @Test
    fun narrationPauseDerivesAValidatedLesson() {
        val rec = narrationRecord("task-n1")
        val derived = TaskLessons.derive(rec)
        assertNotNull(derived)
        assertEquals(
            TaskLessons.SHAPE_NARRATION_PAUSE, derived!!.shape)
        assertEquals(listOf(3, 4, 5), derived.steps)
        val io = MemIO()
        val memory = AgentMemory(io)
        val report = TaskLessons.reflect(memory, rec, 1000L)
        assertEquals("added", report.outcome)
        assertEquals(1, memory.lessons().size)
        // Re-reflecting the same terminal record adds
        // nothing — no duplicate lessons.
        assertEquals(
            "duplicate",
            TaskLessons.reflect(memory, rec, 2000L).outcome)
        assertEquals(1, memory.lessons().size)
    }

    @Test
    fun inventedLessonStepsAreDroppedByTheValidator() {
        val rec = narrationRecord("task-n2")
        val invented = TaskLessons.toJson(
            TaskLessons.Derived(
                shape = TaskLessons.SHAPE_NARRATION_PAUSE,
                kind = TaskLessons.KIND_GENERAL,
                taskId = "task-n2",
                text = "invented",
                premise = "p",
                steps = listOf(99),
                tools = emptyList()
            ),
            TaskLessons.STATUS_ACTIVE, 0, "task", 1000L
        )
        assertFalse(TaskLessons.validate(invented, rec))
        // A grade-sourced lesson is exempt — its
        // evidence is the grade file, not this record.
        val graded = TaskLessons.fromGrade(
            TaskLessons.SHAPE_DEGENERATE_FINISH,
            TaskLessons.KIND_ANSWER, "schedule-b (battery)",
            "text", "premise", "GRADE.md",
            listOf(99), listOf("finish"), 1000L
        )
        assertTrue(TaskLessons.validate(graded, rec))
    }

    @Test
    fun degenerateFinishDerivesFromItsBounceField() {
        val msgs = messages(
            "system" to "You are Lille.",
            "user" to "Work out the deadline.",
            "assistant" to "{\"tool\": \"finish\", \"args\": " +
                "{\"summary\": \"Context or requested output too long.\"}}"
        )
        val rec = record(
            "task-d1", TaskStates.PAUSED, 4,
            "Work out the deadline.", msgs
        ) {
            it.put(FinishChecks.DEGENERATE_FIELD, "no answer")
            it.put(FinishChecks.DEGENERATE_BOUNCES_FIELD, 1)
        }
        val derived = TaskLessons.derive(rec)
        assertNotNull(derived)
        assertEquals(
            TaskLessons.SHAPE_DEGENERATE_FINISH, derived!!.shape)
        assertEquals(TaskLessons.KIND_ANSWER, derived.kind)
    }

    @Test
    fun sameShapeSuccessProvesTheLesson() {
        val io = MemIO()
        val memory = AgentMemory(io)
        val failed = narrationRecord("task-p1")
        // A degenerate lesson (kind answer) is the one
        // under test: add it from its own record first.
        val msgs = messages(
            "system" to "You are Lille.",
            "user" to "Work out the deadline.",
            "assistant" to "{\"tool\": \"finish\", \"args\": " +
                "{\"summary\": \"Context or requested output too long.\"}}"
        )
        val degRec = record(
            "task-d2", TaskStates.PAUSED, 4,
            "Work out the deadline.", msgs
        ) {
            it.put(FinishChecks.DEGENERATE_FIELD, "no answer")
            it.put(FinishChecks.DEGENERATE_BOUNCES_FIELD, 1)
        }
        assertEquals(
            "added",
            TaskLessons.reflect(memory, degRec, 1000L).outcome)
        // A later same-kind task completes verified, with
        // no degenerate attempt on its record: proven.
        val okMsgs = messages(
            "system" to "You are Lille.",
            "user" to "Work out the deadline.",
            "assistant" to "{\"tool\": \"finish\", \"args\": " +
                "{\"summary\": \"The deadline is Friday 11 December 2026.\"}}"
        )
        val okRec = record(
            "task-d3", TaskStates.COMPLETED, 4,
            "Work out the deadline.", okMsgs
        ) { it.put(FinishVerifier.VERIFIED_FIELD, true) }
        val report = TaskLessons.reflect(memory, okRec, 2000L)
        assertEquals("proven", report.outcome)
        assertEquals(
            TaskLessons.STATUS_PROVEN,
            memory.lessons().first().optString("status"))
        // The narration record itself is untouched by this.
        assertEquals(
            "added",
            TaskLessons.reflect(memory, failed, 3000L).outcome)
    }

    @Test
    fun contradictedLessonIsDeleted() {
        val io = MemIO()
        val memory = AgentMemory(io)
        val msgs = messages(
            "system" to "You are Lille.",
            "user" to "Check the latest version of Lille",
            "assistant" to "{\"tool\": \"finish\", \"args\": " +
                "{\"summary\": \"The latest version is 1.0.12.\"}}"
        )
        val failed = record(
            "task-v1", TaskStates.PAUSED, 3,
            "Check the latest version of Lille", msgs
        ) {
            it.put(FinishChecks.VERIFY_FETCH_FIELD, "no fetch")
            it.put(FinishChecks.VERIFY_FETCH_BOUNCES_FIELD, 1)
        }
        assertEquals(
            "added",
            TaskLessons.reflect(memory, failed, 1000L).outcome)
        assertEquals(1, memory.lessons().size)
        // A later verified completion that STILL shows the
        // failure condition (verify-fetch field set) with
        // no bounce fired contradicts the lesson: deleted.
        val okRec = record(
            "task-v2", TaskStates.COMPLETED, 3,
            "Check the latest version of Lille", msgs
        ) {
            it.put(FinishVerifier.VERIFIED_FIELD, true)
            it.put(FinishChecks.VERIFY_FETCH_FIELD, "no fetch")
            it.put(FinishChecks.VERIFY_FETCH_BOUNCES_FIELD, 0)
        }
        assertEquals(
            "contradicted",
            TaskLessons.reflect(memory, okRec, 2000L).outcome)
        assertTrue(memory.lessons().isEmpty())
    }

    @Test
    fun repeatFailureEscalatesThenRewrites() {
        val io = MemIO()
        val memory = AgentMemory(io)
        assertEquals(
            "added",
            TaskLessons.reflect(
                memory, narrationRecord("task-r1"), 1000L).outcome)
        assertEquals(
            "escalated",
            TaskLessons.reflect(
                memory, narrationRecord("task-r2"), 2000L).outcome)
        assertEquals(
            1,
            memory.lessons().first().optInt("escalations"))
        assertEquals(
            "rewritten",
            TaskLessons.reflect(
                memory, narrationRecord("task-r3"), 3000L).outcome)
        val lesson = memory.lessons().first()
        assertEquals(0, lesson.optInt("escalations"))
        assertEquals("task-r3", lesson.optString("task"))
        assertEquals(1, memory.lessons().size)
    }

    @Test
    fun browserDeniedAndRouteWaitingDeriveFromTheRecord() {
        val msgs = messages(
            "system" to "You are Lille.",
            "user" to "Open the Wikipedia article for Lagos.",
            "assistant" to "{\"tool\": \"browser_open\", " +
                "\"args\": {\"url\": \"https://en.wikipedia.org/wiki/Lagos\"}}",
            "user" to "Tool result (browser_open): error: " +
                "domain en.wikipedia.org is not in this task's " +
                "browser allowlist (none authorised)"
        )
        val refs = JSONArray().put(
            JSONObject().put("step", 2)
                .put("tool", "browser_open")
                .put("outcome", "WRONG_TARGET")
        )
        val denied = record(
            "task-b1", TaskStates.PARKED_AT_WALL, 2,
            "Open the Wikipedia article for Lagos.", msgs
        ) { it.put(StepReflection.FIELD, refs) }
        val derived = TaskLessons.derive(denied)
        assertNotNull(derived)
        assertEquals(
            TaskLessons.SHAPE_BROWSER_DENIED, derived!!.shape)
        assertEquals(listOf(2), derived.steps)
        val failed = record(
            "task-w1", TaskStates.FAILED, 3, "Do the work."
        ) { it.put("lastBrainHttp", 429) }
        assertEquals(
            TaskLessons.SHAPE_ROUTE_WAITING,
            TaskLessons.derive(failed)!!.shape)
        // A plain budget pause with no failure signal
        // derives nothing.
        assertNull(
            TaskLessons.derive(
                record("task-z1", TaskStates.PAUSED, 8, "Do the work.")))
    }
}
