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
}
