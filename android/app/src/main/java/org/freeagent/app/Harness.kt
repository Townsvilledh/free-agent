package org.freeagent.app

/**
 * Lille harness engineering (1.0.82, inventory R5) —
 * mirror of free_agent/harness.py. A plan is an object
 * the user annotates and approves before execution;
 * approval binds to a fingerprint and any annotation
 * returns the plan to draft. Loops run inside explicit
 * step/time/data budgets and stop with a named honest
 * reason — a budget stop is never "done". Tool
 * adapters are typed; money/identity calls need
 * explicit approval on the call itself.
 */
object Harness {
    const val MAX_STEPS = 200
    const val MAX_SECONDS = 4 * 3600
    const val MAX_DATA_BYTES = 200L * 1024 * 1024
    val SIDE_EFFECTS = listOf(
        "read", "write", "money", "identity")

    data class Budget(
        val maxSteps: Int = 24,
        val maxSeconds: Int = 900,
        val maxDataBytes: Long = 20L * 1024 * 1024,
        val spentSteps: Int = 0,
        val spentSeconds: Int = 0,
        val spentDataBytes: Long = 0) {
        init {
            require(maxSteps in 1..MAX_STEPS) {
                "maxSteps out of range" }
            require(maxSeconds in 1..MAX_SECONDS) {
                "maxSeconds out of range" }
            require(maxDataBytes in 1..MAX_DATA_BYTES) {
                "maxDataBytes out of range" }
        }
    }

    data class Verdict(val budget: Budget,
                       val exhausted: List<String>) {
        val canContinue: Boolean get() =
            exhausted.isEmpty()
        val stopReason: String? get() =
            if (exhausted.isEmpty()) null
            else "loop budget exhausted: " +
                exhausted.joinToString(", ")
    }

    fun spend(budget: Budget, steps: Int = 0,
              seconds: Int = 0,
              dataBytes: Long = 0): Verdict {
        require(steps >= 0 && seconds >= 0 &&
            dataBytes >= 0) { "spend cannot be negative" }
        val out = budget.copy(
            spentSteps = budget.spentSteps + steps,
            spentSeconds = budget.spentSeconds + seconds,
            spentDataBytes =
                budget.spentDataBytes + dataBytes)
        val exhausted = mutableListOf<String>()
        if (out.spentSteps >= out.maxSteps)
            exhausted += "steps"
        if (out.spentSeconds >= out.maxSeconds)
            exhausted += "time"
        if (out.spentDataBytes >= out.maxDataBytes)
            exhausted += "data"
        return Verdict(out, exhausted)
    }

    data class Step(val id: Int, val title: String,
                    val status: String = "pending",
                    val annotations: List<String> =
                        emptyList())

    data class Plan(val goal: String,
                    val steps: List<Step>,
                    val budget: Budget = Budget(),
                    val status: String = "draft",
                    val approvedFingerprint: String? =
                        null) {
        val fingerprint: String get() {
            val core = goal + "|" +
                steps.joinToString("|") { it.title } +
                "|" + budget.maxSteps + "|" +
                budget.maxSeconds + "|" +
                budget.maxDataBytes
            val digest = java.security.MessageDigest
                .getInstance("SHA-256")
                .digest(core.toByteArray())
            return digest.joinToString("") {
                "%02x".format(it) }
        }
    }

    fun makePlan(goal: String,
                 titles: List<String>,
                 budget: Budget = Budget()): Plan {
        require(goal.isNotBlank()) { "goal blank" }
        require(titles.isNotEmpty() &&
            titles.all { it.isNotBlank() }) {
            "plan needs titled steps" }
        return Plan(goal.trim(), titles.mapIndexed {
            i, t -> Step(i + 1, t.trim()) }, budget)
    }

    /** Annotating an approved plan returns it to
     *  draft — approval covered the plan as read. */
    fun annotate(plan: Plan, stepId: Int,
                 note: String): Plan {
        require(note.isNotBlank()) { "note blank" }
        require(plan.steps.any { it.id == stepId }) {
            "no plan step with id $stepId" }
        return plan.copy(
            steps = plan.steps.map {
                if (it.id == stepId) it.copy(
                    annotations =
                        it.annotations + note.trim())
                else it },
            status = "draft",
            approvedFingerprint = null)
    }

    fun approve(plan: Plan): Plan = plan.copy(
        status = "approved",
        approvedFingerprint = plan.fingerprint)

    fun mayExecute(plan: Plan): Pair<Boolean, String> =
        when {
            plan.status != "approved" -> false to
                "plan is draft: user approval " +
                "required before execution"
            plan.approvedFingerprint !=
                plan.fingerprint -> false to
                "plan changed after approval: " +
                "re-approval required"
            else -> true to
                "approved plan, fingerprint matches"
        }

    fun renderPlan(plan: Plan): String {
        val lines = mutableListOf(
            "Plan (${plan.status}): ${plan.goal}",
            "Budget: ${plan.budget.maxSteps} steps, " +
                "${plan.budget.maxSeconds}s, " +
                "${plan.budget.maxDataBytes} " +
                "data bytes")
        for (step in plan.steps) {
            lines += "${step.id}. [${step.status}] " +
                step.title
            for (note in step.annotations)
                lines += "   note (user): $note"
        }
        return lines.joinToString("\n")
    }

    data class Adapter(val name: String,
                       val inputs: Map<String, String>,
                       val sideEffect: String = "read")

    fun makeAdapter(name: String,
                    inputs: Map<String, String>,
                    sideEffect: String = "read"):
            Adapter {
        require(name.isNotBlank()) { "name blank" }
        require(sideEffect in SIDE_EFFECTS) {
            "sideEffect must be one of: " +
                SIDE_EFFECTS.joinToString(", ") }
        return Adapter(name.trim(), inputs, sideEffect)
    }

    /** Boundary check: declared inputs present, no
     *  undeclared inputs, money/identity approved. */
    fun validateCall(adapter: Adapter,
                     args: Map<String, Any?>,
                     approved: Boolean = false):
            List<String> {
        val problems = mutableListOf<String>()
        for (field in adapter.inputs.keys)
            if (field !in args)
                problems += "missing input: $field"
        for (field in args.keys)
            if (field !in adapter.inputs)
                problems += "undeclared input: $field"
        if (adapter.sideEffect in
                listOf("money", "identity") &&
            !approved)
            problems += "${adapter.sideEffect} " +
                "adapter ${adapter.name} requires " +
                "explicit approval on this call"
        return problems
    }

    /** "Done" only at zero open steps. */
    fun stopReport(plan: Plan,
                   verdict: Verdict? = null):
            Pair<Boolean, String> {
        val done = plan.steps
            .filter { it.status == "done" }
            .map { it.title }
        val open = plan.steps
            .filter { it.status != "done" }
            .map { it.title }
        if (open.isEmpty()) return true to
            "All plan steps done: " +
            done.joinToString("; ")
        val reason = verdict?.stopReason
            ?.let { "$it. " } ?: ""
        return false to reason +
            "Stopped with ${open.size} step(s) " +
            "still open: " + open.joinToString("; ") +
            if (done.isEmpty())
                ". Nothing completed yet."
            else ". Completed: " +
                done.joinToString("; ")
    }
}
