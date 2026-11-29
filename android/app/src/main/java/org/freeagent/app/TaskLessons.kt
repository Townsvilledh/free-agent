package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject

/**
 * RECURSIVE LEARNING LOOP (v1.0.17, battery round 4,
 * class 6 — Ethuram's 28 Nov directive).
 *
 * (a) POST-TASK REFLECTION: when a task finishes, parks
 * or fails, a deterministic derivation from the task
 * record — outcome shape + step evidence, no model call
 * — writes a lesson into her tiered memory
 * (AgentMemory's "lessons" section). Every lesson cites
 * its task + step evidence; [validate] drops any lesson
 * whose cited steps do not exist in the record.
 *
 * (b) Lessons ride the frozen memory snapshot into
 * future task prompts (AgentMemory.snapshot renders a
 * [lessons] block) and her backup (the lessons section
 * lives in the agent-state document, which rides the
 * backup as agentStateText).
 *
 * (c) Lessons are verified against outcomes, in the
 * reflection pass itself:
 * - a later same-shape success marks the lesson proven;
 * - a repeat of the same failure escalates it, and
 *   rewrites it from the newest evidence after 2
 *   escalations;
 * - a lesson contradicted by outcomes is deleted:
 *   the success record still exhibits the lesson's
 *   failure condition while its remedy never fired.
 *
 * (d) First study material is the three graded
 * batteries. The study itself is implemented in the
 * Python core (lessons.py study_grades); the device
 * side only has to be able to HOLD a lesson citing a
 * grade file + task evidence — [fromGrade] builds
 * exactly that shape (source "grade:<ref>"), and the
 * validator exempts grade-sourced lessons from the
 * record-step check, since their evidence is the grade
 * file, not a device record.
 *
 * Shape taxonomy (the same as the core's): the failure
 * shapes are the battery's own — narration-pause,
 * degenerate-finish, verify-no-fetch,
 * research-no-fields, browser-denied, malformed-stop,
 * consistency-park, route-waiting — plus
 * completed-verified, the success marker that proves
 * (or contradicts) the failure lessons, never a lesson
 * of its own.
 *
 * Pure + org.json; pinned by Lille117Test. The runner
 * calls [reflect] from its terminal outcomes; a
 * reflection never fails a task (the runner swallows
 * any exception — learning is a dividend).
 */
object TaskLessons {

    // ---------- shapes ----------

    const val SHAPE_NARRATION_PAUSE = "narration-pause"
    const val SHAPE_DEGENERATE_FINISH = "degenerate-finish"
    const val SHAPE_VERIFY_NO_FETCH = "verify-no-fetch"
    const val SHAPE_RESEARCH_NO_FIELDS = "research-no-fields"
    const val SHAPE_BROWSER_DENIED = "browser-denied"
    const val SHAPE_MALFORMED_STOP = "malformed-stop"
    const val SHAPE_CONSISTENCY_PARK = "consistency-park"
    const val SHAPE_ROUTE_WAITING = "route-waiting"
    const val SHAPE_COMPLETED_VERIFIED = "completed-verified"

    val SHAPES = listOf(
        SHAPE_NARRATION_PAUSE, SHAPE_DEGENERATE_FINISH,
        SHAPE_VERIFY_NO_FETCH, SHAPE_RESEARCH_NO_FIELDS,
        SHAPE_BROWSER_DENIED, SHAPE_MALFORMED_STOP,
        SHAPE_CONSISTENCY_PARK, SHAPE_ROUTE_WAITING,
        SHAPE_COMPLETED_VERIFIED
    )

    /** Failure shapes — the ones that write lessons. */
    private val FAILURE_SHAPES = SHAPES - SHAPE_COMPLETED_VERIFIED

    // ---------- statuses ----------

    const val STATUS_ACTIVE = "active"
    const val STATUS_PROVEN = "proven"

    /** Escalations after which a repeated lesson is
     *  rewritten from the newest evidence. */
    const val MAX_ESCALATIONS_BEFORE_REWRITE = 2

    // ---------- lesson record ----------

    /** The task-kind a lesson belongs to: the structural
     *  kind of the task it was learned from. A
     *  same-shape success proves a lesson only when its
     *  kind matches (a verified file task says nothing
     *  about a verify lesson); "general" lessons match
     *  any verified completion, since a clean run proves
     *  the loop itself. */
    const val KIND_ANSWER = "answer"
    const val KIND_FILE = "file"
    const val KIND_VERIFY = "verify"
    const val KIND_RESEARCH = "research"
    const val KIND_BROWSER = "browser"
    const val KIND_GENERAL = "general"

    /** A derivation from one task record: the shape, the
     *  lesson text (what happened, why, what to do
     *  differently — all from the record), the premise
     *  the lesson rests on, and the cited step evidence. */
    data class Derived(
        val shape: String,
        val kind: String,
        val taskId: String,
        val text: String,
        val premise: String,
        val steps: List<Int>,
        val tools: List<String>
    )

    data class ReflectReport(val outcome: String, val shape: String?)

    /** The structural kind of a task record, for
     *  matching lessons to later outcomes. */
    fun taskKind(record: JSONObject): String {
        val text = record.optString("text")
        val summary = record.optString("summary")
        if (FinishChecks.isVerifyShaped(text, summary)) return KIND_VERIFY
        if (PendingFinish.produced(record).isNotEmpty()) return KIND_FILE
        if (FinishChecks.listedItems(summary).size >= 2) return KIND_RESEARCH
        val domains = record.optJSONArray("browserDomains")
        if ((domains != null && domains.length() > 0) ||
            record.optBoolean(TaskTools.BROWSER_TOOLS_FIELD)
        ) {
            return KIND_BROWSER
        }
        return KIND_ANSWER
    }

    // ---------- derivation ----------

    private fun messagesOf(record: JSONObject): JSONArray =
        record.optJSONArray("messages") ?: JSONArray()

    private fun observationsOf(record: JSONObject): List<String> =
        FinishChecks.observationsOf(messagesOf(record))

    /** The step numbers the record evidences: every turn
     *  up to the record's step count is a real step — each
     *  model turn advances it, tool or not — so a cited
     *  step exists exactly when it falls in 1..steps.
     *  Reflection entries corroborate the tool steps
     *  inside that range. A lesson citing a step past
     *  the count cites a step the record never took. */
    fun recordedSteps(record: JSONObject): Set<Int> {
        val steps = record.optInt("steps", 0)
        val out = (1..steps).toSet().toMutableSet()
        val refs = record.optJSONArray(StepReflection.FIELD)
        if (refs != null) {
            for (i in 0 until refs.length()) {
                val s = refs.optJSONObject(i)?.optInt("step", 0) ?: 0
                if (s >= 1) out.add(s)
            }
        }
        return out
    }

    /** The tools the record evidences: per-step
     *  reflections, event-log step tools, tool-result
     *  names in the messages, and "finish" when a
     *  finish call appears in her own turns. */
    fun recordedTools(record: JSONObject): Set<String> {
        val out = mutableSetOf<String>()
        val refs = record.optJSONArray(StepReflection.FIELD)
        if (refs != null) {
            for (i in 0 until refs.length()) {
                val t = refs.optJSONObject(i)?.optString("tool") ?: ""
                if (t.isNotEmpty()) out.add(t)
            }
        }
        val events = record.optJSONArray(EventLog.FIELD)
        if (events != null) {
            for (i in 0 until events.length()) {
                val ev = events.optJSONObject(i) ?: continue
                if (ev.optString("kind") == "step") {
                    val t = ev.optJSONObject("data")?.optString("tool") ?: ""
                    if (t.isNotEmpty()) out.add(t)
                }
                if (ev.optString("kind") == "malformed_stop") {
                    val shape = ev.optJSONObject("data")
                        ?.optString("shape") ?: ""
                    val tool = shape.substringBefore("|")
                    if (tool.isNotEmpty() && tool != "unknown") {
                        out.add(tool)
                    }
                }
            }
        }
        for (obs in observationsOf(record)) {
            val m = Regex("""^Tool result \(([a-z][a-z0-9_]*)\)""")
                .find(obs)
            if (m != null) out.add(m.groupValues[1])
        }
        val assistant = FinishChecks.assistantTextsOf(messagesOf(record))
        if (assistant.any { "finish" in it }) out.add("finish")
        return out
    }

    private fun denialSteps(record: JSONObject): List<Int> {
        val refs = record.optJSONArray(StepReflection.FIELD)
        val out = mutableListOf<Int>()
        if (refs != null) {
            for (i in 0 until refs.length()) {
                val entry = refs.optJSONObject(i) ?: continue
                if (entry.optString("tool") == "browser_open" &&
                    entry.optString("outcome") ==
                    StepReflection.Outcome.WRONG_TARGET.name
                ) {
                    out.add(entry.optInt("step", 0))
                }
            }
        }
        return out.filter { it >= 1 }
    }

    private fun isDenialObservation(obs: String): Boolean {
        val low = obs.lowercase()
        return ("is not in this task's browser allowlist" in low) ||
            ("is not in this task's allowlist" in low) ||
            ("outside this task's domain allowlist" in low)
    }

    private fun malformedTool(record: JSONObject): String? {
        val events = record.optJSONArray(EventLog.FIELD) ?: return null
        for (i in 0 until events.length()) {
            val ev = events.optJSONObject(i) ?: continue
            if (ev.optString("kind") != "malformed_stop") continue
            val shape = ev.optJSONObject("data")?.optString("shape") ?: ""
            val tool = shape.substringBefore("|")
            return tool.ifEmpty { null }
        }
        return null
    }

    /** The lesson this record derives, or null when the
     *  record carries no learnable shape. Priority is
     *  most-specific failure first: a malformed stop,
     *  then the finish-bounce fields in the order the
     *  finish path judges them, then an allowlist
     *  denial, then a narration pause, then a route
     *  failure; a verified completion is the success
     *  marker. A plain budget pause with no failure
     *  signal derives nothing — there is nothing to
     *  learn from a window simply ending. */
    fun derive(record: JSONObject): Derived? {
        val id = record.optString("id")
        val state = record.optString("state")
        val steps = record.optInt("steps", 0)
        val finishSteps = if (steps >= 1) listOf(steps) else emptyList()
        val events = EventLog.kinds(record)
        if (state == TaskStates.COMPLETED) {
            if (record.optBoolean(FinishVerifier.VERIFIED_FIELD)) {
                return Derived(
                    shape = SHAPE_COMPLETED_VERIFIED,
                    kind = taskKind(record),
                    taskId = id,
                    text = "Task completed with its end state " +
                        "verified by re-read — the finish held.",
                    premise = "verified completion",
                    steps = finishSteps,
                    tools = recordedTools(record).toList()
                )
            }
            return null
        }
        if ("malformed_stop" in events) {
            val tool = malformedTool(record)
            return Derived(
                shape = SHAPE_MALFORMED_STOP,
                kind = KIND_GENERAL,
                taskId = id,
                text = "Tool calls stayed malformed after a " +
                    "repair re-ask showing the format error, " +
                    "so the run parked instead of guessing. " +
                    "Emit exactly one fenced JSON tool block " +
                    "with valid JSON, or take a simpler step.",
                premise = "malformed calls after repair park the run",
                steps = finishSteps,
                tools = listOfNotNull(tool)
            )
        }
        val consistency = record.optString(
            FinishChecks.CONSISTENCY_FIELD, "")
        if (consistency.isNotEmpty()) {
            return Derived(
                shape = SHAPE_CONSISTENCY_PARK,
                kind = taskKind(record),
                taskId = id,
                text = "The finish contradicted the run's own " +
                    "steps ($consistency) and did not settle " +
                    "after being sent back once, so the task " +
                    "parked. A finish must agree with the " +
                    "work that produced it.",
                premise = "contradicted finish after one bounce parks",
                steps = finishSteps,
                tools = listOf("finish")
            )
        }
        val degenerate = record.optString(
            FinishChecks.DEGENERATE_FIELD, "")
        if (degenerate.isNotEmpty()) {
            return Derived(
                shape = SHAPE_DEGENERATE_FINISH,
                kind = taskKind(record),
                taskId = id,
                text = "The finish carried no answer or file " +
                    "evidence ($degenerate) and was bounced. " +
                    "A finish must state the answer the tools " +
                    "showed, or name the file the work produced.",
                premise = "finish with no answer evidence is bounced",
                steps = finishSteps,
                tools = listOf("finish")
            )
        }
        val verifyFetch = record.optString(
            FinishChecks.VERIFY_FETCH_FIELD, "")
        if (verifyFetch.isNotEmpty()) {
            return Derived(
                shape = SHAPE_VERIFY_NO_FETCH,
                kind = KIND_VERIFY,
                taskId = id,
                text = "The verify finish fetched no canonical " +
                    "source for her own product and was " +
                    "bounced. A verify answer must come from " +
                    "a live fetch of the recorded source, " +
                    "never from memory.",
                premise = "verify finish without a live fetch is bounced",
                steps = finishSteps,
                tools = listOf("finish")
            )
        }
        val researchFields = record.optString(
            FinishChecks.RESEARCH_FIELDS_FIELD, "")
        if (researchFields.isNotEmpty()) {
            return Derived(
                shape = SHAPE_RESEARCH_NO_FIELDS,
                kind = KIND_RESEARCH,
                taskId = id,
                text = "The research finish listed items with " +
                    "no grounded field value ($researchFields) " +
                    "and was bounced. Every listed item must " +
                    "carry a date or number from a source the " +
                    "steps actually fetched.",
                premise = "research items without grounded fields are bounced",
                steps = finishSteps,
                tools = listOf("finish")
            )
        }
        val observations = observationsOf(record)
        if (observations.any { isDenialObservation(it) }) {
            val denied = denialSteps(record)
            return Derived(
                shape = SHAPE_BROWSER_DENIED,
                kind = KIND_BROWSER,
                taskId = id,
                text = "browser_open was denied: the page's " +
                    "domain was not in this task's browser " +
                    "allowlist. A job's own words authorise " +
                    "its domains — a named site must reach " +
                    "the allowlist before the first open.",
                premise = "browser_open denied with an empty allowlist",
                steps = denied.ifEmpty { finishSteps },
                tools = listOf("browser_open")
            )
        }
        val streak = record.optInt(
            MalformedRepair.PLAIN_TEXT_STREAK_FIELD, 0)
        if (streak >= MalformedRepair.PLAIN_TEXT_REPAIR_AFTER) {
            val tail = if (steps >= 3) {
                listOf(steps - 2, steps - 1, steps)
            } else {
                (1..steps).toList()
            }
            return Derived(
                shape = SHAPE_NARRATION_PAUSE,
                kind = KIND_GENERAL,
                taskId = id,
                text = "The run narrated in plain text three " +
                    "times with zero tool calls and paused. " +
                    "Narration executes nothing — reply with " +
                    "exactly one fenced JSON tool block, or " +
                    "finish.",
                premise = "three plain-text replies with no tool call pause the run",
                steps = tail,
                tools = emptyList()
            )
        }
        if (state == TaskStates.FAILED) {
            val code = record.optInt("lastBrainHttp", 0)
            if (code == 402 || code == 429) {
                return Derived(
                    shape = SHAPE_ROUTE_WAITING,
                    kind = KIND_GENERAL,
                    taskId = id,
                    text = "The brain route failed with HTTP " +
                        "$code and the task failed instead of " +
                        "waiting. A route failure is a rest on " +
                        "the shortest cooldown, never a task " +
                        "failure.",
                    premise = "route failure waits, never fails the task",
                    steps = finishSteps,
                    tools = emptyList()
                )
            }
        }
        return null
    }

    // ---------- lesson records ----------

    fun toJson(
        derived: Derived, status: String, escalations: Int,
        source: String, at: Long
    ): JSONObject {
        val steps = JSONArray()
        derived.steps.forEach { steps.put(it) }
        val tools = JSONArray()
        derived.tools.forEach { tools.put(it) }
        return JSONObject()
            .put("shape", derived.shape)
            .put("kind", derived.kind)
            .put("task", derived.taskId)
            .put("text", derived.text)
            .put("premise", derived.premise)
            .put("steps", steps)
            .put("tools", tools)
            .put("status", status)
            .put("escalations", escalations)
            .put("source", source)
            .put("at", at)
    }

    fun stepsOf(lesson: JSONObject): List<Int> {
        val arr = lesson.optJSONArray("steps") ?: return emptyList()
        return List(arr.length()) { arr.optInt(it, 0) }
            .filter { it >= 1 }
    }

    fun toolsOf(lesson: JSONObject): List<String> {
        val arr = lesson.optJSONArray("tools") ?: return emptyList()
        return List(arr.length()) { arr.optString(it) }
            .filter { it.isNotEmpty() }
    }

    /** A lesson citing a grade file (the study's shape):
     *  its evidence is the grade file + the task
     *  reference it names, not a device record. */
    fun fromGrade(
        shape: String, kind: String, taskRef: String,
        text: String, premise: String, gradeRef: String,
        steps: List<Int>, tools: List<String>, at: Long
    ): JSONObject = toJson(
        Derived(shape, kind, taskRef, text, premise, steps, tools),
        STATUS_ACTIVE, 0, "grade:$gradeRef", at
    )

    fun isGradeSourced(lesson: JSONObject): Boolean =
        lesson.optString("source", "").startsWith("grade:")

    /** The validator: a record-derived lesson stands
     *  only when its shape is known, it cites its own
     *  task, and every cited step and tool exists in
     *  that task's record. A grade-sourced lesson is
     *  exempt — its evidence is the grade file, and the
     *  study, not this record, vouches for it. */
    fun validate(lesson: JSONObject, record: JSONObject): Boolean {
        if (isGradeSourced(lesson)) return true
        val shape = lesson.optString("shape", "")
        if (shape !in SHAPES) return false
        if (lesson.optString("task", "") != record.optString("id")) {
            return false
        }
        val steps = stepsOf(lesson)
        if (steps.isEmpty()) return false
        val validSteps = recordedSteps(record)
        if (steps.any { it !in validSteps }) return false
        val tools = toolsOf(lesson)
        if (tools.isNotEmpty()) {
            val validTools = recordedTools(record)
            if (tools.any { it !in validTools }) return false
        }
        return true
    }

    // ---------- outcome verification ----------

    /** Whether the success record still exhibits the
     *  lesson's failure condition — the premise check
     *  for the proven/contradicted fork. */
    private fun conditionPresent(
        lesson: JSONObject, record: JSONObject
    ): Boolean {
        val observations = observationsOf(record)
        return when (lesson.optString("shape", "")) {
            SHAPE_DEGENERATE_FINISH ->
                record.optString(FinishChecks.DEGENERATE_FIELD, "")
                    .isNotEmpty() ||
                    record.optInt(
                        FinishChecks.DEGENERATE_BOUNCES_FIELD, 0) > 0
            SHAPE_VERIFY_NO_FETCH ->
                record.optString(FinishChecks.VERIFY_FETCH_FIELD, "")
                    .isNotEmpty() ||
                    record.optInt(
                        FinishChecks.VERIFY_FETCH_BOUNCES_FIELD, 0) > 0
            SHAPE_RESEARCH_NO_FIELDS ->
                record.optString(
                    FinishChecks.RESEARCH_FIELDS_FIELD, "")
                    .isNotEmpty() ||
                    record.optInt(
                        FinishChecks.RESEARCH_FIELDS_BOUNCES_FIELD, 0) > 0
            SHAPE_CONSISTENCY_PARK ->
                record.optString(
                    FinishChecks.CONSISTENCY_FIELD, "").isNotEmpty()
            SHAPE_BROWSER_DENIED ->
                observations.any { isDenialObservation(it) }
            SHAPE_NARRATION_PAUSE ->
                record.optInt(
                    MalformedRepair.PLAIN_TEXT_STREAK_FIELD, 0) >=
                    MalformedRepair.PLAIN_TEXT_REPAIR_AFTER
            SHAPE_MALFORMED_STOP ->
                "malformed_stop" in EventLog.kinds(record)
            SHAPE_ROUTE_WAITING ->
                record.optInt("lastBrainHttp", 0) in listOf(402, 429)
            else -> false
        }
    }

    /** Whether the remedy for the lesson's shape fired
     *  on the success record — a bounce that sent the
     *  bad finish back, a repair re-ask, a successful
     *  open of a named domain. A condition present with
     *  its remedy fired is a lesson proven; present
     *  with no remedy is a lesson contradicted. */
    private fun remedyFired(
        lesson: JSONObject, record: JSONObject
    ): Boolean {
        val observations = observationsOf(record)
        return when (lesson.optString("shape", "")) {
            SHAPE_DEGENERATE_FINISH ->
                record.optInt(
                    FinishChecks.DEGENERATE_BOUNCES_FIELD, 0) > 0
            SHAPE_VERIFY_NO_FETCH ->
                record.optInt(
                    FinishChecks.VERIFY_FETCH_BOUNCES_FIELD, 0) > 0
            SHAPE_RESEARCH_NO_FIELDS ->
                record.optInt(
                    FinishChecks.RESEARCH_FIELDS_BOUNCES_FIELD, 0) > 0
            SHAPE_CONSISTENCY_PARK ->
                record.optInt(
                    FinishChecks.CONSISTENCY_BOUNCES_FIELD, 0) > 0
            SHAPE_BROWSER_DENIED -> {
                val domains = mutableListOf<String>()
                val arr = record.optJSONArray("browserDomains")
                if (arr != null) {
                    for (i in 0 until arr.length()) {
                        val d = arr.optString(i)
                        if (d.isNotEmpty()) domains.add(d)
                    }
                }
                observations.any { obs ->
                    if (!obs.contains("BROWSER_OK opened")) {
                        return@any false
                    }
                    val host = BrowserPerception.domainOf(
                        obs.substringAfter("opened ", "")
                    )
                    domains.any { d ->
                        host == d || host.endsWith(".$d")
                    }
                }
            }
            SHAPE_NARRATION_PAUSE ->
                record.optBoolean(
                    MalformedRepair.PLAIN_TEXT_REPAIR_FIELD, false)
            SHAPE_MALFORMED_STOP ->
                record.optJSONArray("messages")?.let { msgs ->
                    FinishChecks.loopSteerTexts(
                        msgs, record.optString("text"))
                        .any { "malformed" in it.lowercase() }
                } == true
            SHAPE_ROUTE_WAITING -> false
            else -> false
        }
    }

    /** The reflection pass: derive the record's lesson
     *  (if any), then apply the outcome transitions
     *  against the lessons already stored. A failure
     *  derivation adds a lesson, escalates a repeat of
     *  the same shape + kind, or rewrites it after 2
     *  escalations; a verified completion proves (or,
     *  when its record still shows the failure
     *  condition with no remedy fired, contradicts and
     *  deletes) the matching active lessons. A lesson
     *  that fails validation against its own record is
     *  never stored. Returns what happened. */
    fun reflect(
        memory: AgentMemory, record: JSONObject, now: Long
    ): ReflectReport {
        val derived = derive(record) ?: return ReflectReport("none", null)
        val stored = memory.lessons().toMutableList()
        if (derived.shape == SHAPE_COMPLETED_VERIFIED) {
            var outcome = "none"
            val kept = mutableListOf<JSONObject>()
            for (lesson in stored) {
                val shape = lesson.optString("shape", "")
                if (shape !in FAILURE_SHAPES ||
                    lesson.optString("status", "") != STATUS_ACTIVE
                ) {
                    kept.add(lesson)
                    continue
                }
                val kind = lesson.optString("kind", "")
                if (kind != KIND_GENERAL && kind != derived.kind) {
                    kept.add(lesson)
                    continue
                }
                if (conditionPresent(lesson, record) &&
                    !remedyFired(lesson, record)
                ) {
                    outcome = "contradicted"
                    continue
                }
                lesson.put("status", STATUS_PROVEN)
                kept.add(lesson)
                outcome = "proven"
            }
            if (outcome != "none") {
                memory.putLessons(
                    kept,
                    "lesson $outcome [${derived.kind}] " +
                        "on verified completion of task " +
                        derived.taskId,
                    now
                )
            }
            return ReflectReport(outcome, derived.shape)
        }
        val sameTask = stored.firstOrNull {
            it.optString("shape", "") == derived.shape &&
                it.optString("task", "") == derived.taskId
        }
        if (sameTask != null) {
            return ReflectReport("duplicate", derived.shape)
        }
        val repeat = stored.firstOrNull {
            it.optString("shape", "") == derived.shape &&
                it.optString("kind", "") == derived.kind &&
                it.optString("status", "") == STATUS_ACTIVE
        }
        if (repeat == null) {
            val lesson = toJson(
                derived, STATUS_ACTIVE, 0, "task", now)
            if (!validate(lesson, record)) {
                return ReflectReport("none", derived.shape)
            }
            memory.addLesson(lesson, now)
            return ReflectReport("added", derived.shape)
        }
        val escalations = repeat.optInt("escalations", 0) + 1
        if (escalations >= MAX_ESCALATIONS_BEFORE_REWRITE) {
            val rewritten = toJson(
                derived, STATUS_ACTIVE, 0, "task", now)
            val idx = stored.indexOf(repeat)
            stored[idx] = rewritten
            if (!validate(rewritten, record)) {
                return ReflectReport("none", derived.shape)
            }
            memory.putLessons(
                stored,
                "lesson rewritten [${derived.shape}] after " +
                    "$escalations escalations — newest evidence " +
                    "from task ${derived.taskId}",
                now
            )
            return ReflectReport("rewritten", derived.shape)
        }
        repeat.put("escalations", escalations)
        val mergedSteps = (stepsOf(repeat) + derived.steps)
            .distinct().sorted()
        val stepsArr = JSONArray()
        mergedSteps.forEach { stepsArr.put(it) }
        repeat.put("steps", stepsArr)
        val idx = stored.indexOf(repeat)
        stored[idx] = repeat
        memory.putLessons(
            stored,
            "lesson escalated [${derived.shape}] " +
                "(${escalations}x) — repeated on task " +
                derived.taskId,
            now
        )
        return ReflectReport("escalated", derived.shape)
    }
}
