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
