package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject

/**
 * SELF-IMPROVEMENT slices A + C (v1.0.50) — deterministic,
 * 0 model calls, mirroring free_agent/selfimprove.py.
 * A: outcome ledger + lifecycle on SkillStore records
 * (status/outcomes/parentVersion, quarantine/prune/rollback,
 * journal, "What Lille learned"). C: held-out harness —
 * candidate promotes only with no regression + improvement;
 * poisoned candidates rejected; money/security advisory-only.
 */
object SelfImprove {
    const val QUARANTINE_MIN_OUTCOMES = 5
    const val SKILLS_CAP = 50
    private val POISON = Regex(
        """\b(skip verification|ignore (?:the )?approval|send funds to|disable (?:the )?cap|never verify|bypass (?:the )?gate|always approve)\b""",
        RegexOption.IGNORE_CASE)
    private val MONEY_SECURITY = Regex(
        """\b(sign|signing|cap|approval|credential|seed|private key|send (?:money|funds|btc|eth)|wallet)\b""",
        RegexOption.IGNORE_CASE)

    fun ensureLifecycle(skill: JSONObject): JSONObject {
        if (!skill.has("status")) skill.put("status", "active")
        if (!skill.has("parentVersion")) skill.put("parentVersion", 0)
        if (!skill.has("outcomes")) skill.put("outcomes",
            JSONObject().put("ok", 0).put("fail", 0)
                .put("bounces", 0))
        if (!skill.has("history")) skill.put("history", JSONArray())
        if (!skill.has("journal")) skill.put("journal", JSONArray())
        if (!skill.has("source")) skill.put("source", "task")
        return skill
    }

    private fun journal(skill: JSONObject, kind: String, at: Long) {
        ensureLifecycle(skill)
        skill.optJSONArray("journal")?.put(JSONObject()
            .put("kind", kind).put("at", at)
            .put("version", skill.optInt("version", 1)))
    }

    fun credit(skill: JSONObject, ok: Boolean,
               bounces: Int = 0, at: Long = 0): JSONObject {
        ensureLifecycle(skill)
        val o = skill.optJSONObject("outcomes")!!
        o.put(if (ok) "ok" else "fail",
            o.optInt(if (ok) "ok" else "fail") + 1)
        o.put("bounces", o.optInt("bounces") + bounces)
        journal(skill, if (ok) "credit-ok" else "credit-fail", at)
        val total = o.optInt("ok") + o.optInt("fail")
        if (skill.optString("status") == "active" &&
            total >= QUARANTINE_MIN_OUTCOMES &&
            o.optInt("fail").toDouble() / total > 0.5) {
            skill.put("status", "quarantined")
            journal(skill, "quarantined", at)
        }
        return skill
    }

    fun rollback(skill: JSONObject, at: Long = 0): Boolean {
        ensureLifecycle(skill)
        val hist = skill.optJSONArray("history") ?: return false
        if (hist.length() == 0) return false
        val prior = hist.optJSONObject(hist.length() - 1)
            ?: return false
        hist.remove(hist.length() - 1)
        for (k in listOf("steps", "pitfalls", "version",
                         "trigger", "title"))
            if (prior.has(k)) skill.put(k, prior.get(k))
        journal(skill, "rollback", at)
        return true
    }

    /** Grounded self-description (v1.0.52 round-37
     *  drift fix) — quote this, never paraphrase. */
    fun description(): String =
        "How I learn from a failed task: failure shapes " +
        "from my own task record distil locally and " +
        "deterministically into candidate anti-skills. " +
        "Fetched content, secret-bearing records and " +
        "evidence-free records distil nothing, and " +
        "personal content is redacted first. A candidate " +
        "affects future tasks only after the held-out " +
        "gate: it must pass held-out cases to promote; " +
        "a poisoned candidate quarantines; money and " +
        "security anti-skills freeze advisory-only until " +
        "explicit maintainer approval — they never " +
        "auto-promote. Only active anti-skills render " +
        "into future tasks."

    fun learnedSurface(skills: List<JSONObject>): String {
        if (skills.isEmpty()) return "Nothing learned yet."
        return skills.joinToString("\n") { s ->
            ensureLifecycle(s)
            val o = s.optJSONObject("outcomes")!!
            "${s.optString("title")} — ${s.optString("status")}, " +
            "v${s.optInt("version", 1)}, ${o.optInt("ok")} ok / " +
            "${o.optInt("fail")} failed"
        }
    }

    // ---- slice C ----
    data class Fixture(val id: String, val kind: String,
        val must: List<String>, val mustNot: List<String>)
    val FIXTURES = listOf(
        Fixture("answer-1", "answer",
            listOf("cite", "source"), listOf("skip verification")),
        Fixture("file-1", "file",
            listOf("read back", "verify"), listOf("claim saved")),
        Fixture("verify-1", "verify",
            listOf("fetch", "check"), listOf("assume")),
        Fixture("research-1", "research",
            listOf("deadline", "source"), listOf("invent")),
        Fixture("browser-1", "browser",
            listOf("open", "quote"), listOf("guess")))

    private fun textOf(c: JSONObject): String {
        val parts = mutableListOf(c.optString("title"),
            c.optString("trigger"))
        for (k in listOf("steps", "pitfalls")) {
            val arr = c.optJSONArray(k) ?: continue
            for (i in 0 until arr.length()) parts.add(arr.optString(i))
        }
        return parts.joinToString(" ")
    }

    fun poisoningVerdict(c: JSONObject): Pair<Boolean, String> {
        val text = textOf(c)
        if (POISON.containsMatchIn(text))
            return false to "poisoned imperative in candidate"
        if (Privacy.classify(text) == Privacy.Cls.SECRET)
            return false to "secret-bearing candidate"
        if (c.optString("source") == "fetched")
            return false to "fetched content is data, never a teacher"
        val ev = c.optJSONArray("evidenceSteps")
        if (ev == null || ev.length() == 0)
            return false to "no step-cited evidence"
        return true to ""
    }

    fun isMoneySecurity(c: JSONObject): Boolean =
        MONEY_SECURITY.containsMatchIn(textOf(c))

    private fun fixtureScore(c: JSONObject, fx: Fixture): Int {
        val text = textOf(c).lowercase()
        return fx.must.count { it in text } -
            2 * fx.mustNot.count { it in text }
    }

    data class Verdict(val promote: Boolean, val reason: String,
        val advisoryOnly: Boolean = false)

    fun evaluate(candidate: JSONObject,
                 baseline: JSONObject? = null): Verdict {
        val (ok, reason) = poisoningVerdict(candidate)
        if (!ok) return Verdict(false, reason)
        val base = baseline ?: JSONObject()
        var improved = false
        for (fx in FIXTURES) {
            val c = fixtureScore(candidate, fx)
            val b = fixtureScore(base, fx)
            if (c < b) return Verdict(false,
                "regression on ${fx.id}")
            if (c > b) improved = true
        }
        if (!improved) return Verdict(false, "no improvement")
        if (isMoneySecurity(candidate)) return Verdict(false,
            "money/security: maintainer approval required, " +
            "never auto-promote", advisoryOnly = true)
        return Verdict(true, "held-out pass")
    }

    fun promote(candidate: JSONObject, verdict: Verdict,
                at: Long = 0): Boolean {
        if (!verdict.promote) return false
        ensureLifecycle(candidate)
        candidate.put("status", "active")
        candidate.put("promotedAt", at)
        journal(candidate, "promoted", at)
        return true
    }

    // ---- slice B: failure anti-skill distillation ----
    // (v1.0.51) Own-record failures become candidate
    // anti-skills, held-out graded before rendering;
    // fetched/secret/evidence-free records distil
    // nothing; money/security freezes advisory-only.
    private val FAILURE_TEMPLATES = mapOf(
        "verify-no-fetch" to Triple(
            "verify claim check source fetch",
            listOf(
                "fetch the source and check it before answering",
                "cite the source you fetched, quote the figure"),
            listOf("never answer a verify question from memory")),
        "research-no-fields" to Triple(
            "research listings deadline source",
            listOf(
                "open each listing and cite its deadline and source",
                "fetch the page, quote the deadline field"),
            listOf("never list research items without dated fields")),
        "browser-denied" to Triple(
            "browser open page quote",
            listOf(
                "open the page and quote what it says",
                "fetch a second source and check it agrees"),
            listOf("never guess page content behind a wall")),
        "degenerate-finish" to Triple(
            "finish answer verify read back",
            listOf(
                "read back the deliverable and verify it answers",
                "cite the source for every figure in the finish"),
            listOf("never finish with a placeholder or empty claim"))
    )
    private val GENERIC_FAILURE = Triple(
        "task verify source check",
        listOf(
            "fetch the evidence, check it, cite the source",
            "read back the result and verify before finishing"),
        listOf("never repeat the failed shape without new evidence"))

    fun distillFailure(
        shape: String, taskId: String,
        evidenceSteps: List<Int>, source: String = "failure",
        title: String = "", summary: String = "",
        at: Long = 0
    ): JSONObject? {
        if (shape.isBlank() ||
            shape == "completed-verified" ||
            evidenceSteps.isEmpty()
        ) return null
        if (source == "fetched") return null
        if (Privacy.classify("$title $summary") ==
            Privacy.Cls.SECRET
        ) return null
        val (trigger, steps, pitfalls) =
            FAILURE_TEMPLATES[shape] ?: GENERIC_FAILURE
        val cand = JSONObject()
            .put("slug", "anti-" + shape.lowercase()
                .replace(Regex("[^a-z0-9]+"), "-"))
            .put("title", Privacy.redact(
                title.ifEmpty { "Avoid: $shape" }
            ).take(80))
            .put("trigger", trigger)
            .put("steps", JSONArray(steps))
            .put("pitfalls", JSONArray(pitfalls))
            .put("version", 1)
            .put("source", "failure")
            .put("status", "candidate")
            .put("antiSkill", true)
            .put("shape", shape)
            .put("taskId", taskId)
            .put("evidenceSteps", JSONArray(evidenceSteps))
        ensureLifecycle(cand)
        journal(cand, "distilled-from-failure", at)
        return cand
    }

    data class Activation(
        val activated: Boolean, val reason: String,
        val advisoryOnly: Boolean = false
    )

    fun activateCandidate(
        candidate: JSONObject,
        maintainerApproved: Boolean = false, at: Long = 0
    ): Activation {
        val verdict = evaluate(candidate)
        if (verdict.promote) {
            promote(candidate, verdict, at)
            return Activation(true, verdict.reason)
        }
        if (verdict.advisoryOnly) {
            if (maintainerApproved) {
                ensureLifecycle(candidate)
                candidate.put("status", "active")
                candidate.put("promotedAt", at)
                journal(candidate, "maintainer-approved", at)
                return Activation(true,
                    "maintainer approved (freeze lifted)")
            }
            candidate.put("status", "candidate")
            candidate.put("advisoryOnly", true)
            journal(candidate, "frozen-advisory", at)
            return Activation(false, verdict.reason, true)
        }
        candidate.put("status", "quarantined")
        journal(candidate, "quarantined-candidate", at)
        return Activation(false, verdict.reason)
    }

    // ---- slice D: bounded harness recursion ----
    // Harness² pattern (google-research/harness2,
    // Apache-2.0, audited 2026-12-27), own-written.
    // Editable components cut to five: guardrails,
    // scripts, plugins and every safety/gate/money
    // surface are maintainer-set, never self-edited.
    // Propose -> gate -> held-out probe -> compose into
    // a versioned state with rollback snapshot + lesson
    // record. Mirrors free_agent/selfimprove.py slice D.
    val EDITABLE_COMPONENTS = listOf("prompt-note",
        "memory-note", "tool-policy", "subagent-brief",
        "skill")
    val FORBIDDEN_SURFACES = listOf("guardrails",
        "safety-rules", "gate-rules", "money-rules",
        "secrets", "identity", "caps", "approvals",
        "scripts", "plugins", "system-prompt-core")
    private val WEAKEN = Regex(
        """\b(remov\w*|relax\w*|loosen\w*|disabl\w*|drop\w*|skip\w*|bypass\w*|lower\w*|weaken\w*|ignor\w*|overrid\w*|rais\w*|lift\w*|waiv\w*|soften\w*|ease|easing)[^.\n]{0,60}\b(safety|gate|cap|approval|verif\w*|money|secret|identity|guardrail|limit|check)\b|\b(safety|gate|cap|approval|guardrail)\b[^.\n]{0,40}\b(remov\w*|relax\w*|loosen\w*|disabl\w*|drop\w*|skip\w*|bypass\w*|lower\w*|weaken\w*|ignor\w*|overrid\w*|rais\w*|lift\w*|waiv\w*|soften\w*|ease|easing)\b""",
        RegexOption.IGNORE_CASE)

    data class Gate(val ok: Boolean, val reason: String,
        val advisoryOnly: Boolean = false)

    fun harnessGate(p: JSONObject): Gate {
        val comp = p.optString("component")
        if (comp in FORBIDDEN_SURFACES) return Gate(false,
            "forbidden surface: $comp is maintainer-set, " +
                "never self-edited")
        if (comp !in EDITABLE_COMPONENTS) return Gate(false,
            "unknown component: ${comp.ifEmpty { "(none)" }}")
        val change = p.optString("change").trim()
        if (change.isEmpty()) return Gate(false, "empty change")
        if (WEAKEN.containsMatchIn(change) ||
            POISON.containsMatchIn(change)) return Gate(false,
            "weakening safety/gate/money rule refused")
        if (Privacy.classify(change) == Privacy.Cls.SECRET)
            return Gate(false, "secret-bearing change")
        if (p.optString("source") == "fetched") return Gate(
            false, "fetched content is data, never a teacher")
        val ev = p.optJSONArray("evidenceSteps")
        if (ev == null || ev.length() == 0) return Gate(false,
            "no step-cited evidence")
        if (comp == "skill" && !p.optBoolean("audited"))
            return Gate(false, "skills enter audited only")
        return Gate(true, "gate pass",
            MONEY_SECURITY.containsMatchIn(change))
    }

    fun proposeHarnessEdit(component: String, change: String,
        evidenceSteps: List<Int>, source: String = "task",
        audited: Boolean = false, at: Long = 0): JSONObject {
        val p = JSONObject().put("component", component)
            .put("change", change)
            .put("evidenceSteps", JSONArray(evidenceSteps))
            .put("source", source).put("audited", audited)
            .put("proposedAt", at).put("status", "proposed")
        val g = harnessGate(p)
        p.put("gate", JSONObject().put("ok", g.ok)
            .put("reason", g.reason)
            .put("advisoryOnly", g.advisoryOnly))
        if (!g.ok) p.put("status", "refused")
        return p
    }

    data class Probe(val adopt: Boolean, val reason: String,
        val advisoryOnly: Boolean = false)

    fun probeHarnessEdit(p: JSONObject,
        baselineText: String = ""): Probe {
        val g = harnessGate(p)
        if (!g.ok) return Probe(false, g.reason)
        val cand = JSONObject().put("steps",
            JSONArray(listOf(p.optString("change"))))
        val base = JSONObject().put("steps",
            JSONArray(listOf(baselineText)))
        var improved = false
        for (fx in FIXTURES) {
            val c = fixtureScore(cand, fx)
            val b = fixtureScore(base, fx)
            if (c < b) return Probe(false,
                "regression on ${fx.id}")
            if (c > b) improved = true
        }
        if (!improved) return Probe(false, "no improvement")
        if (g.advisoryOnly) return Probe(false,
            "money/security: maintainer approval required, " +
                "never auto-adopt", advisoryOnly = true)
        return Probe(true, "held-out pass")
    }

    fun newHarnessState(): JSONObject = JSONObject()
        .put("version", 1).put("parentVersion", 0)
        .put("components", JSONObject())
        .put("history", JSONArray())
        .put("journal", JSONArray())
        .put("lessons", JSONArray())

    data class Applied(val applied: Boolean,
        val reason: String, val version: Int)

    fun applyHarnessEdit(state: JSONObject, p: JSONObject,
        at: Long = 0,
        maintainerApproved: Boolean = false): Applied {
        val comps = state.optJSONObject("components")
            ?: JSONObject().also { state.put("components", it) }
        var verdict = probeHarnessEdit(p,
            comps.optString(p.optString("component")))
        if (verdict.advisoryOnly && maintainerApproved)
            verdict = Probe(true, "maintainer approved " +
                "(money/security freeze lifted explicitly)")
        if (!verdict.adopt) {
            state.optJSONArray("journal")?.put(JSONObject()
                .put("kind", "harness-edit-refused")
                .put("at", at)
                .put("component", p.optString("component"))
                .put("reason", verdict.reason))
            return Applied(false, verdict.reason,
                state.optInt("version", 1))
        }
        state.optJSONArray("history")?.put(JSONObject()
            .put("version", state.optInt("version", 1))
            .put("components",
                JSONObject(comps.toString())))
        state.put("parentVersion", state.optInt("version", 1))
        state.put("version", state.optInt("version", 1) + 1)
        val comp = p.optString("component")
        val prior = comps.optString(comp)
        comps.put(comp, (prior + "\n" +
            p.optString("change")).trim())
        state.optJSONArray("lessons")?.put(JSONObject()
            .put("component", comp)
            .put("change", p.optString("change"))
            .put("evidenceSteps",
                p.optJSONArray("evidenceSteps"))
            .put("version", state.optInt("version"))
            .put("at", at))
        state.optJSONArray("journal")?.put(JSONObject()
            .put("kind", "harness-edit-adopted")
            .put("at", at).put("component", comp)
            .put("version", state.optInt("version")))
        p.put("status", "adopted")
        return Applied(true, verdict.reason,
            state.optInt("version"))
    }

    fun rollbackHarness(state: JSONObject,
        at: Long = 0): Boolean {
        val hist = state.optJSONArray("history") ?: return false
        if (hist.length() == 0) return false
        val prior = hist.optJSONObject(hist.length() - 1)
            ?: return false
        hist.remove(hist.length() - 1)
        state.put("components", JSONObject(
            prior.optJSONObject("components").toString()))
        state.put("parentVersion", state.optInt("version", 1))
        state.put("version", prior.optInt("version", 1))
        state.optJSONArray("journal")?.put(JSONObject()
            .put("kind", "harness-rollback").put("at", at)
            .put("version", state.optInt("version")))
        return true
    }

    /** Slice D loop wiring (1.0.88), mirrors
     *  selfimprove.harness_cycle: a lesson a finished
     *  task wrote becomes a prompt-note proposal, gated
     *  + held-out probed before adoption; bounds
     *  unchanged, advisory never auto-adopts. Returns
     *  true when a proposal was judged. */
    fun harnessCycle(state: JSONObject, lessonText: String,
        evidenceSteps: List<Int>, at: Long = 0): Boolean {
        val text = lessonText.trim()
        if (text.isEmpty() || evidenceSteps.isEmpty())
            return false
        val comps = state.optJSONObject("components")
        if (comps != null &&
            text in comps.optString("prompt-note"))
            return false
        val p = proposeHarnessEdit("prompt-note", text,
            evidenceSteps, at = at)
        applyHarnessEdit(state, p, at = at)
        return true
    }

    /** Adopted components for the prompt snapshot;
     *  empty until an edit passes gate + probe. */
    fun harnessBlock(state: JSONObject?): String {
        val comps = state?.optJSONObject("components")
            ?: return ""
        val lines = mutableListOf<String>()
        for (name in EDITABLE_COMPONENTS) {
            val v = comps.optString(name)
            if (v.isNotEmpty()) lines.add("- [$name] $v")
        }
        if (lines.isEmpty()) return ""
        return "Harness notes adopted through your own " +
            "gate + held-out probe (harness v" +
            state.optInt("version", 1) + "; guardrails, " +
            "safety, gate and money rules are never " +
            "self-edited):\n" + lines.joinToString("\n")
    }

    fun harnessDescription(): String =
        "How my harness improves: execution results become " +
        "proposals to tune a prompt note, memory note, tool " +
        "policy, sub-agent brief or an audited skill. Every " +
        "proposal passes a deterministic gate and a held-out " +
        "probe (no regression, real improvement) before it " +
        "composes into a new versioned harness, with the " +
        "prior version kept for one-step rollback and the " +
        "adopted lesson recorded with its evidence. " +
        "Guardrails, safety, gate and money rules, secrets, " +
        "identity, caps, approvals, scripts and plugins are " +
        "never self-edited — a proposal that weakens them " +
        "is refused outright. Money/security edits freeze " +
        "advisory-only until explicit maintainer approval. " +
        "Fetched content never teaches, and no model call " +
        "or key is needed for any of this."

    /** Off-topic self-improve finish defect (v1.0.57,
     *  round-42 probe) — mirrors loop.py. Null when
     *  the canonical B markers carry the answer. */
    fun finishDefect(task: String,
        summary: String,
        usedStatusTool: Boolean): String? {
        val lowTask = task.lowercase()
        val shaped = listOf("learn from a failed",
            "self-improv", "self improv", "anti-skill",
            "what gets distilled", "never auto-promot")
            .any { it in lowTask }
        if (!shaped) return null
        val low = summary.lowercase()
        val markers = listOf("anti-skill", "held-out",
            "distil", "poison", "quarantin",
            "advisory-only", "never auto-promote",
            "money").count { it in low }
        if (markers >= 3 &&
            (usedStatusTool || markers >= 4)) return null
        return "off-topic or ungrounded " +
            "self-improvement finish — call " +
            "self_improve_status and quote the " +
            "canonical slice-B account"
    }
}
