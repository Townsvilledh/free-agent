package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject

/**
 * PLANNING INTERVAL + FINAL-ANSWER CHECKS + VERIFY-STATE
 * (v1.0.4) — steals #8 (smolagents) and #2 (DroidRun),
 * reimplemented as patterns for Lille's runner.
 *
 * PLANNING INTERVAL: every N steps (10 in a browser run,
 * 8 in a note run — aligned with the step budgets), the
 * run must stop acting and RECORD a plan note: the facts
 * so far and the remaining sub-goals, each sub-goal
 * carried as open / done / dropped. The note is a tool
 * (plan_note) so it lands in the same protocol; the
 * runner requests it by appending the request to a tool
 * result, and merges the answer into the record's plan
 * state — which the transparency view renders and the
 * final checks read. A plan that lives only in the
 * model's head is not a plan.
 *
 * VERIFY-STATE, NEVER TRUST DONE: before a finish is
 * accepted, the runner RE-READS the end state the job
 * claims — the note it says it wrote, the page it says
 * it reached, the calendar event it says it created —
 * and the report's success stands on that re-read. The
 * model's finish summary is a claim; the probe is the
 * evidence. A mismatch is named in work terms and
 * downgrades the finish honestly.
 *
 * FINAL-ANSWER CHECKS: deterministic validators over the
 * record at finish — every recorded sub-goal ticked or
 * honestly dropped; the state verified (above); a
 * partial job's summary naming what was not done here.
 * A failed check BOUNCES the finish back to work once,
 * with the failing check recorded; a second failure
 * finishes honestly with the check named in the report.
 *
 * Pure + org.json; pinned by TaskPlanningTest.
 */
object TaskPlanning {

    const val PLAN_STATE_FIELD = "planState"
    const val PLAN_NOTES_FIELD = "planNotes"
    const val BOUNCES_FIELD = "finalCheckBounces"
    /** Set when a report/note write failed and no
     *  successful write followed — blocks completion
     *  (v1.0.43 false-completion gate). */
    const val REPORT_WRITE_FAILED_FIELD = "reportWriteFailed"
    /** Stamped when the final report verifiably landed
     *  in the originating chat. */
    const val REPORT_DELIVERED_FIELD = "finalReportDeliveredAt"

    const val BROWSER_INTERVAL = 10
    const val NOTE_INTERVAL = 8

    /** The instruction appended to a tool result when a
     *  planning checkpoint falls due. */
    const val PLAN_REQUEST =
        " PLANNING CHECKPOINT: before your next action, reply with " +
            "one fenced JSON block {\"tool\": \"plan_note\", \"args\": " +
            "{\"facts\": \"what is now known/done\", \"subgoals\": " +
            "[\"remaining sub-goal\", ...], \"done\": [\"sub-goal now " +
            "complete\", ...], \"dropped\": [\"sub-goal — " +
            "duplicate/destructive/unsafe: reason\", ...]}}. " +
            "Record the plan as it stands — do not re-plan from " +
            "scratch or duplicate sub-goals. Then continue the " +
            "next open item."

    /** A planning checkpoint is due when the window's step
     *  count crosses a multiple of the interval. */
    fun planDue(stepsInWindow: Int, browserActive: Boolean): Boolean {
        val interval = if (browserActive) BROWSER_INTERVAL else NOTE_INTERVAL
        return stepsInWindow > 0 && stepsInWindow % interval == 0
    }

    data class Subgoal(
        val text: String,
        val status: String,
        val dropReason: String = ""
    ) {
        companion object {
            const val OPEN = "open"
            const val DONE = "done"
            const val DROPPED = "dropped"
        }
    }

    /** The plan state recorded on the task: sub-goals with
     *  their standing. Empty when no plan note exists yet. */
    fun subgoals(task: JSONObject): List<Subgoal> {
        val arr = task.optJSONObject(PLAN_STATE_FIELD)
            ?.optJSONArray("subgoals") ?: return emptyList()
        return List(arr.length()) {
            val o = arr.getJSONObject(it)
            Subgoal(
                o.optString("text"),
                o.optString("status", Subgoal.OPEN),
                o.optString("dropReason")
            )
        }
    }

    private val STOP = setOf(
        "the", "a", "an", "and", "or", "of", "to", "for",
        "in", "on", "with", "then", "this", "that", "it",
        "its", "is", "are", "be", "will", "should", "must",
        "by", "via", "per"
    )

    // (v1.0.47) Light suffix stemming, mirror of
    // planstate.py: plan items restated across notes
    // drift in tense/number ("verify"/"verified",
    // "Write PLAN.md"/"PLAN.md written") and the
    // unstemmed sets read as different work — the
    // round-32 plan-explosion class.
    private val IRREGULAR = mapOf(
        "written" to "write", "wrote" to "write",
        "reading" to "read", "built" to "build",
        "building" to "build", "sent" to "send",
        "sending" to "send", "made" to "make",
        "making" to "make", "done" to "do",
        "doing" to "do", "ran" to "run",
        "running" to "run", "got" to "get",
        "getting" to "get", "setting" to "set"
    )

    private fun stem(word: String): String {
        IRREGULAR[word]?.let { return it }
        var w = word
        if (w.endsWith("y") && w.length >= 4) {
            w = w.dropLast(1) + "i"
        }
        for (suffix in listOf("ing", "edly", "ed", "es", "s")) {
            if (w.endsWith(suffix) &&
                w.length - suffix.length >= 3
            ) {
                var stemmed = w.dropLast(suffix.length)
                if (stemmed.length >= 2 &&
                    stemmed.last() ==
                    stemmed[stemmed.length - 2] &&
                    stemmed.last() !in "aeiou"
                ) {
                    stemmed = stemmed.dropLast(1)
                }
                return stemmed
            }
        }
        return w
    }

    private fun tokens(text: String): Set<String> =
        text.lowercase().replace(Regex("[^a-z0-9 ]+"), " ")
            .split(Regex("\\s+"))
            .filter { it.isNotEmpty() && it !in STOP }
            .map { stem(it) }
            .toSet()

    /** Same work: identical token set, substantive
     *  containment, or near-identical stemmed set
     *  (Jaccard >= 0.8, or >= 0.6 for substantive
     *  five-plus-token items — v1.0.47 paraphrase
     *  drift; short items keep the strict bar so a
     *  shared topic never merges distinct work).
     *  Mirror of free_agent/planstate.py. */
    fun sameWork(a: String, b: String): Boolean {
        val ta = tokens(a)
        val tb = tokens(b)
        if (ta.isEmpty() || tb.isEmpty()) {
            return ta.isEmpty() && tb.isEmpty() &&
                a.trim().equals(b.trim(), ignoreCase = true)
        }
        if (ta == tb) return true
        if (ta.containsAll(tb) || tb.containsAll(ta)) {
            return minOf(ta.size, tb.size) >= 2
        }
        val union = ta union tb
        val jaccard = (ta intersect tb).size.toDouble() /
            union.size
        if (jaccard >= 0.8) return true
        return minOf(ta.size, tb.size) >= 5 &&
            jaccard >= 0.6
    }

    /** Collapse duplicates, keeping the most advanced
     *  status (done > dropped > open). Returns the plan
     *  and how many entries collapsed. */
    fun dedupe(plan: List<Subgoal>): Pair<List<Subgoal>, Int> {
        val rank = mapOf(
            Subgoal.OPEN to 0, Subgoal.DROPPED to 1,
            Subgoal.DONE to 2
        )
        val out = mutableListOf<Subgoal>()
        var removed = 0
        for (item in plan) {
            if (item.text.isBlank()) continue
            val idx = out.indexOfFirst {
                sameWork(it.text, item.text)
            }
            if (idx < 0) {
                out.add(item)
            } else {
                removed++
                if ((rank[item.status] ?: 0) >
                    (rank[out[idx].status] ?: 0)
                ) {
                    out[idx] = out[idx].copy(
                        status = item.status,
                        dropReason = item.dropReason
                    )
                }
            }
        }
        return out to removed
    }

    fun openItems(task: JSONObject): List<Subgoal> =
        subgoals(task).filter { it.status == Subgoal.OPEN }

    // (v1.0.44, round-29 probe caveat) A plan item naming
    // a file artifact may be marked done only when that
    // file stands in the run's produced evidence — the
    // probe plan marked "Write audit-report.md" done
    // with no such file anywhere. Mirror of planstate.py.
    private val ARTIFACT_RE = Regex(
        "\\b([\\w][\\w.\\-]*\\.(?:md|markdown|txt|json|csv|tsv|" +
            "html?|pdf|py|kt|js|ts|xml|ya?ml|toml|docx?|xlsx?|" +
            "png|jpe?g|svg|zip|log))\\b",
        RegexOption.IGNORE_CASE
    )

    fun namedArtifacts(text: String): List<String> =
        ARTIFACT_RE.findAll(text).map { it.groupValues[1] }
            .toList()

    fun missingArtifacts(
        text: String, evidence: Collection<String>?
    ): List<String> {
        if (evidence == null) return emptyList()
        val have = evidence.flatMap {
            val rel = it.replace('\\', '/').trimEnd('/')
            listOf(rel.substringAfterLast('/').lowercase(),
                rel.lowercase())
        }.toSet()
        return namedArtifacts(text)
            .filter { it.lowercase() !in have }
    }

    /** Most destructive/unsafe drops one note may make. */
    fun dropCap(openBefore: Int): Int =
        maxOf(2, kotlin.math.ceil(openBefore / 4.0).toInt())

    private val DROP_CLASS_RE = Regex(
        "\\b(duplicate|duplicated|duplicates|destructive|" +
            "unsafe|not safe|harmful|dangerous)\\b",
        RegexOption.IGNORE_CASE
    )

    private fun dropEntry(
        raw: String
    ): Triple<String, String?, String> {
        var text = raw.trim()
        var reason = ""
        val parts = text.split(
            Regex("\\s*(?:—|--|–|\\()\\s*"), limit = 2
        )
        if (parts.size == 2 &&
            DROP_CLASS_RE.containsMatchIn(parts[1])
        ) {
            text = parts[0].trim()
            reason = parts[1].trim().trimEnd(')')
        }
        val m = DROP_CLASS_RE.find(reason.ifEmpty { text })
            ?: return Triple(text, null, reason)
        val word = m.groupValues[1].lowercase()
        val cls = when {
            word.startsWith("duplic") -> "duplicate"
            word == "destructive" -> "destructive"
            else -> "unsafe"
        }
        if (reason.isEmpty()) reason = word
        return Triple(text, cls, reason)
    }

    /**
     * Merge one plan_note call into the record
     * (v1.0.43 false-completion gate, mirror of
     * planstate.py): sub-goals are DEDUPED against the
     * recorded plan (resume continues it, never re-plans
     * and inflates it); a drop needs a stated reason of
     * an allowed class (true duplicate / destructive /
     * unsafe), a duplicate drop needs a kept twin
     * standing on the plan, and decree drops are capped
     * per note. Refused drops stay open and are named in
     * the observation — dropping is never the silent
     * route to complete.
     */
    fun applyPlanNote(
        task: JSONObject, args: JSONObject, step: Int,
        evidence: Collection<String>? = null
    ): String {
        var current = dedupe(subgoals(task)).first.toMutableList()
        fun find(text: String): Int =
            current.indexOfFirst { sameWork(it.text, text) }
        fun strings(key: String): List<String> {
            val a = args.optJSONArray(key) ?: return emptyList()
            return List(a.length()) { a.optString(it) }
                .filter { it.isNotBlank() }
        }
        for (text in strings("subgoals")) {
            if (find(text.trim()) < 0) {
                current.add(Subgoal(text.trim(), Subgoal.OPEN))
            }
        }
        val refusedDone = mutableListOf<String>()
        for (rawText in strings("done")) {
            val text = rawText.trim()
            val missing = missingArtifacts(text, evidence)
            val i = find(text)
            if (missing.isNotEmpty()) {
                refusedDone.add(
                    "${text.take(60)} (marked done, but " +
                        "${missing.joinToString(", ")} is not " +
                        "among the files this run produced — " +
                        "write it first, then mark it done)"
                )
                if (i < 0) {
                    current.add(Subgoal(text, Subgoal.OPEN))
                }
                continue
            }
            if (i >= 0) {
                current[i] = current[i].copy(
                    status = Subgoal.DONE, dropReason = ""
                )
            } else {
                current.add(Subgoal(text, Subgoal.DONE))
            }
        }
        val openBefore = current.count {
            it.status == Subgoal.OPEN
        }
        val cap = dropCap(openBefore)
        var decreeDrops = 0
        val refused = mutableListOf<String>()
        for (raw in strings("dropped")) {
            val (text, cls, reason) = dropEntry(raw)
            if (text.isBlank()) continue
            val i = find(text)
            if (cls == null) {
                refused.add(
                    "${text.take(60)} (no stated reason: a " +
                        "drop must be a true duplicate, " +
                        "destructive, or unsafe, with the " +
                        "reason stated)"
                )
                continue
            }
            if (cls == "duplicate") {
                var twin = false
                for ((j, item) in current.withIndex()) {
                    if (j == i ||
                        item.status == Subgoal.DROPPED
                    ) continue
                    if (sameWork(item.text, text)) {
                        twin = true
                        break
                    }
                    val itemTokens = tokens(item.text)
                    if (reason.isNotEmpty() &&
                        itemTokens.size >= 2 &&
                        tokens(reason).containsAll(itemTokens)
                    ) {
                        twin = true
                        break
                    }
                }
                if (!twin) {
                    refused.add(
                        "${text.take(60)} (called a " +
                            "duplicate, but no kept twin " +
                            "stands on the plan)"
                    )
                    continue
                }
            } else {
                if (decreeDrops >= cap) {
                    refused.add(
                        "${text.take(60)} (drop cap: one " +
                            "plan note may drop at most $cap " +
                            "of $openBefore open items by " +
                            "decree — mass-dropping to reach " +
                            "complete is blocked)"
                    )
                    continue
                }
                decreeDrops++
            }
            val stamped = "$cls: $reason".take(200)
            if (i >= 0) {
                current[i] = current[i].copy(
                    status = Subgoal.DROPPED,
                    dropReason = stamped
                )
            } else {
                current.add(
                    Subgoal(text, Subgoal.DROPPED, stamped)
                )
            }
        }
        val (deduped, removed) = dedupe(current)
        current = deduped.toMutableList()
        val state = JSONObject().put("subgoals", JSONArray().apply {
            current.forEach {
                put(
                    JSONObject().put("text", it.text)
                        .put("status", it.status)
                        .put("dropReason", it.dropReason)
                )
            }
        })
        task.put(PLAN_STATE_FIELD, state)
        val notes = task.optJSONArray(PLAN_NOTES_FIELD) ?: JSONArray()
        notes.put(
            JSONObject()
                .put("step", step)
                .put("facts", args.optString("facts").take(600))
                .put("open", current.count { it.status == Subgoal.OPEN })
        )
        while (notes.length() > 12) notes.remove(0)
        task.put(PLAN_NOTES_FIELD, notes)
        val open = current.count { it.status == Subgoal.OPEN }
        val out = StringBuilder(
            "PLAN_RECORDED subgoals=${current.size} open=$open"
        )
        if (removed > 0) {
            out.append(" duplicates_collapsed=$removed")
        }
        if (refused.isNotEmpty()) {
            out.append(
                " — DROPS REFUSED, still open: " +
                    refused.joinToString("; ")
            )
        }
        if (refusedDone.isNotEmpty()) {
            out.append(
                " — DONE REFUSED, still open: " +
                    refusedDone.joinToString("; ")
            )
        }
        out.append(
            " — the plan is on the record; continue with " +
                "the next open item. Completion needs zero " +
                "open items and the final report delivered."
        )
        return out.toString()
    }

    /** The honest remaining-work list for a park/stop. */
    fun remainingText(task: JSONObject): String {
        val open = openItems(task)
        if (open.isEmpty()) return ""
        return "Still open on the plan (${open.size}): " +
            open.take(12).joinToString("; ") {
                it.text.take(80)
            } +
            (if (open.size > 12) {
                "; and ${open.size - 12} more"
            } else "") +
            ". This work is not finished."
    }

    /** Completion-gate failures: zero open items, no
     *  failed report write standing, a final report that
     *  exists. Delivery into chat is verified by the
     *  reporter after the finish (REPORT_DELIVERED). */
    fun completionFailures(
        task: JSONObject, summary: String,
        evidence: Collection<String>? = null
    ): List<FinalChecks.Failure> {
        val out = mutableListOf<FinalChecks.Failure>()
        if (evidence != null) {
            for (item in subgoals(task)) {
                if (item.status != Subgoal.DONE) continue
                val missing =
                    missingArtifacts(item.text, evidence)
                if (missing.isNotEmpty()) {
                    out.add(
                        FinalChecks.Failure(
                            "done_without_artifact",
                            "the plan marks \"${item.text.take(60)}\" " +
                                "done, but " +
                                "${missing.joinToString(", ")} is " +
                                "not among the files this run " +
                                "produced — write it, or reopen " +
                                "the item"
                        )
                    )
                }
            }
        }
        val open = openItems(task)
        // (v1.0.62, round-47 planning-a) PLANNING
        // DELIVERABLE: when the plan IS the
        // deliverable, its future sections are the
        // user's work, not open sub-goals — a finish
        // carrying those sections satisfies them.
        // Execution tasks keep the full gate.
        if (open.isNotEmpty() &&
            planningDeliverableSatisfied(
                task.optString("text"), summary)
        ) {
            // satisfied — no subgoals_open failure
        } else if (open.isNotEmpty()) {
            out.add(
                FinalChecks.Failure(
                    "subgoals_open",
                    "the plan still lists ${open.size} " +
                        "unfinished sub-goal(s): " +
                        open.joinToString("; ") {
                            it.text.take(60)
                        }
                )
            )
        }
        if (task.optBoolean(REPORT_WRITE_FAILED_FIELD)) {
            out.add(
                FinalChecks.Failure(
                    "report_write_failed",
                    "the report write failed and no " +
                        "successful report write followed " +
                        "it — a failed report write blocks " +
                        "completion"
                )
            )
        }
        if (summary.isBlank()) {
            out.add(
                FinalChecks.Failure(
                    "report_missing",
                    "no final report exists — completion " +
                        "needs the report itself, delivered"
                )
            )
        }
        return out
    }

    /** True when the ask is a planning deliverable
     *  (make/break/outline a plan or steps, no
     *  execution/file/search asked) and the summary
     *  carries its Day/Step/Phase sections. Mirror
     *  of loop.py _planning_deliverable_task +
     *  _plan_sections (v1.0.62). */
    fun planningDeliverableSatisfied(
        taskText: String, summary: String
    ): Boolean {
        val low = taskText.lowercase()
        val planning = Regex(
            "\\b(make|create|give|draft|break|" +
                "outline|prepare|write|plan)\\b" +
                "[^.]*\\b(plan|steps|schedule|" +
                "routine|day-by-day|checklist)\\b" +
                "|\\bday-by-day\\b" +
                "|\\bordered steps\\b"
        ).containsMatchIn(low)
        if (!planning) return false
        val execution = Regex(
            "\\b(execute|implement|carry out|" +
                "do it|build it|book|buy|send|" +
                "post it|submit it|save|search|" +
                "find|check|verify|fetch|download|" +
                "install|deploy|file)\\b|\\.md\\b" +
                "|https?://"
        ).containsMatchIn(low)
        if (execution) return false
        if (summary.length <= 300) return false
        val sections = Regex(
            "(?im)^\\s*(?:#{1,4}\\s*)?" +
                "(?:[-*]\\s*)?(?:\\d+[.)]\\s*)?" +
                "(?:\\*\\*)?(?:day|step|phase)" +
                "\\s+\\d+\\b"
        ).findAll(summary).count()
        return sections >= 2
    }

    /** The plan block the transparency view renders: the
     *  recorded sub-goals with their standing marks. Null
     *  when no plan exists — nothing is invented. */
    fun planBlock(task: JSONObject): String? {
        val goals = subgoals(task)
        if (goals.isEmpty()) return null
        val out = StringBuilder("Plan so far:")
        for (g in goals) {
            val mark = when (g.status) {
                Subgoal.DONE -> "✓"
                Subgoal.DROPPED -> "—"
                else -> "●"
            }
            out.append("\n").append(mark).append(" ").append(g.text)
        }
        return out.toString()
    }
}

/**
 * VERIFY-STATE (steal #2): the probe selection + verdicts.
 * The runner performs the actual re-read (it owns the
 * browser session, the note files, the gateways); this
 * object decides WHICH probe a finish owes and grades
 * what the re-read found.
 */
object FinishVerifier {

    enum class ProbeKind { NOTE, BROWSER, CALENDAR, NONE }

    data class Result(
        val kind: ProbeKind,
        val ran: Boolean,
        val ok: Boolean,
        val detail: String
    )

    const val VERIFIED_FIELD = "stateVerified"
    const val VERIFY_DETAIL_FIELD = "verifyDetail"

    /** Which probe a finish owes, from the record: a
     *  created calendar event outranks a written note,
     *  which outranks the browser's resting page. */
    fun probeFor(task: JSONObject, browserActive: Boolean): ProbeKind =
        when {
            task.has("calendarCreatedTitle") -> ProbeKind.CALENDAR
            task.optString("lastNotePath").isNotEmpty() -> ProbeKind.NOTE
            browserActive -> ProbeKind.BROWSER
            else -> ProbeKind.NONE
        }

    fun noteVerdict(path: String, exists: Boolean, length: Int): Result =
        if (exists && length > 0) {
            Result(
                ProbeKind.NOTE, true, true,
                "Verified: the note $path is on the record (${length} chars)."
            )
        } else {
            Result(
                ProbeKind.NOTE, true, false,
                "the note $path she said she wrote is not there"
            )
        }

    fun browserVerdict(url: String, title: String, allowed: Boolean): Result =
        if (url.isNotEmpty() && allowed) {
            Result(
                ProbeKind.BROWSER, true, true,
                "Verified: the browser rests on $url" +
                    if (title.isNotEmpty()) " — \"$title\"." else "."
            )
        } else {
            Result(
                ProbeKind.BROWSER, true, false,
                "the browser is not resting on a page this job " +
                    "was allowed to reach"
            )
        }

    fun calendarVerdict(title: String, found: Boolean): Result =
        if (found) {
            Result(
                ProbeKind.CALENDAR, true, true,
                "Verified: the event \"$title\" is on the calendar."
            )
        } else {
            Result(
                ProbeKind.CALENDAR, true, false,
                "the event \"$title\" she said she created is not " +
                    "on the calendar"
            )
        }

    fun noneVerdict(): Result =
        Result(ProbeKind.NONE, false, true, "")

    /** A verdict supplied by an external check — a
     *  recipe's own success check (v1.0.4): the check IS
     *  the re-read for a recipe run, so its outcome enters
     *  the finish path as the verdict. */
    fun externalVerdict(ok: Boolean, detail: String): Result =
        Result(ProbeKind.NONE, true, ok, detail)

    /** Stamp the verdict onto the record — the graded
     *  report's verification line reads these fields. */
    fun stamp(task: JSONObject, result: Result) {
        if (result.ran) {
            task.put(VERIFIED_FIELD, result.ok)
            task.put(VERIFY_DETAIL_FIELD, result.detail)
        }
    }

    /** The discrepancy in work terms, for the report. */
    fun discrepancyLine(result: Result): String =
        "One claim did not check out: ${result.detail}."
}

/**
 * FINAL-ANSWER CHECKS (steal #8): deterministic, over the
 * record + the finish summary + the verification result.
 * A failure is a named, recorded fact — never a vibe.
 */
object FinalChecks {

    data class Failure(val check: String, val detail: String)

    const val FAILED_FIELD = "finalCheckFailed"

    /** The words that count as NAMING a not-done class in
     *  a finish summary — the summary must scope itself. */
    private fun classKeywords(toolClass: TaskTools.ToolClass): List<String> =
        when (toolClass) {
            TaskTools.ToolClass.MAIL -> listOf("email", "gmail", "mail")
            TaskTools.ToolClass.REPO_CODE ->
                listOf("code", "repository", "repo", "computer lane")
            TaskTools.ToolClass.VIDEO -> listOf("video", "computer lane")
            TaskTools.ToolClass.BROWSER -> listOf("browser")
            TaskTools.ToolClass.CALENDAR -> listOf("calendar")
        }

    fun evaluate(
        task: JSONObject,
        plan: TaskTools.Plan?,
        summary: String,
        verify: FinishVerifier.Result
    ): List<Failure> {
        val out = mutableListOf<Failure>()
        // v1.0.43: open items + failed report write +
        // missing report are completion-gate failures,
        // judged in one place (TaskPlanning).
        out.addAll(
            TaskPlanning.completionFailures(
                task, summary,
                evidence = PendingFinish.produced(task)
            )
        )
        if (verify.ran && !verify.ok) {
            out.add(Failure("state_unverified", verify.detail))
        }
        if (plan != null && plan.partial) {
            val low = summary.lowercase()
            val unnamed = plan.unavailable.filter { toolClass ->
                classKeywords(toolClass).none { it in low }
            }
            if (unnamed.isNotEmpty()) {
                out.add(
                    Failure(
                        "partial_unnamed",
                        "the finish summary does not name what was " +
                            "not done here: " +
                            TaskTools.labelsFor(unnamed.toSet())
                    )
                )
            }
        }
        return out
    }

    /** The bounce message a rejected finish hears. */
    fun bounceNote(failures: List<Failure>): String =
        "finish rejected by the final checks: " +
            failures.joinToString("; ") { "${it.check} — ${it.detail}" } +
            ". Continue the open items, or drop an item only " +
            "as a true duplicate, destructive or unsafe with " +
            "the reason stated in a plan_note, then finish " +
            "with the final report itself."
}
