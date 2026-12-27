package org.freeagent.app

/**
 * Lille music producer (1.0.81) — mirror of
 * free_agent/producer.py. The AI operating inside
 * Tra-ap, as the director operates inside TALA.
 * Two modes locked: "Meet your AI producer" (Lille
 * produces/engineers/mixes/masters, user grades
 * keep-or-discard) and "You are the producer" (Lille
 * assistant engineer, user decides). Own work only,
 * code-driven DSP, provenance labelled, no keys.
 */
object Producer {
    val MODES = listOf(
        "meet-your-ai-producer" to
            "Meet your AI producer",
        "you-are-the-producer" to
            "You are the producer")
    val CRAFT = listOf(
        "composition", "arrangement",
        "sound-selection", "vocal-engineering",
        "editing", "mixing", "mastering")
    val MASTER_TARGETS = mapOf(
        "streaming" to (-14.0 to -1.0),
        "club" to (-9.0 to -0.5),
        "archive" to (-16.0 to -1.5))

    fun modeLabel(mode: String): String =
        MODES.firstOrNull { it.first == mode }?.second
            ?: throw IllegalArgumentException(
                "mode must be one of: " +
                    MODES.joinToString(", ") { it.first })

    fun lilleRole(mode: String): String = when (mode) {
        "meet-your-ai-producer" ->
            "producer/engineer/mixing/mastering AI"
        "you-are-the-producer" -> "assistant engineer"
        else -> throw IllegalArgumentException(mode)
    }

    /** Ready for keep-or-discard only when measured
     *  LUFS/true-peak meet the destination target. */
    fun gradeArtefact(
        lufs: Double?, truePeakDb: Double?,
        destination: String = "streaming"
    ): Pair<Boolean, List<String>> {
        val target = MASTER_TARGETS[destination]
            ?: throw IllegalArgumentException(destination)
        val problems = mutableListOf<String>()
        if (lufs == null || truePeakDb == null) {
            problems += "measurements missing: LUFS " +
                "and true peak required"
        } else {
            if (kotlin.math.abs(lufs - target.first) > 1.0)
                problems += "loudness $lufs LUFS vs " +
                    "target ${target.first} (±1)"
            if (truePeakDb > target.second)
                problems += "true peak $truePeakDb " +
                    "dBTP over ceiling ${target.second}"
        }
        return problems.isEmpty() to problems
    }

    fun keepOrDiscard(
        artefact: String, decision: String
    ): Boolean {
        require(decision == "keep" ||
            decision == "discard") {
            "decision is keep or discard" }
        return decision == "keep"
    }

    /** 1.0.84 producer-engine plan mirror: the plan
     *  Lille chooses (tempo/key/swing/sections) is
     *  validated on phone; rendering is host/external
     *  compute, every sound synthesised, no samples. */
    fun validateEnginePlan(
        bpm: Int, swing: Double, sections: Int,
        chords: Int
    ): List<String> {
        val problems = mutableListOf<String>()
        if (bpm !in 50..220) problems += "bpm out of range"
        if (swing !in 0.5..0.75) problems += "swing out of range"
        if (sections < 1) problems += "no sections"
        if (chords < 1) problems += "no chords"
        return problems
    }


    /** Producer judgement gate mirror (27 Dec discard
     *  lesson): generic = internal reject, reasons
     *  named, before anything is presented. */
    fun judgementGate(
        bpm: Int, swing: Double,
        snareSteps: Set<Int>, kickSteps: Set<Int>,
        midsPct: Double, subPct: Double
    ): List<String> {
        val problems = mutableListOf<String>()
        if (bpm !in 84..98) problems +=
            "boom bap tempo outside 84-98 pocket"
        if (swing !in 0.54..0.65) problems +=
            "swing outside MPC pocket 54-65%"
        if (!snareSteps.containsAll(setOf(4, 12)))
            problems += "snare must land on beats 2 and 4"
        if (kickSteps.intersect(snareSteps).isNotEmpty())
            problems += "kick collides with snare"
        if (midsPct < 6.0) problems +=
            "hollow mids (v1 trash fault)"
        if (subPct > 58.0) problems +=
            "low end swamps mix"
        return problems
    }

    /** 1.0.85 produce_track tool mirror: the tool
     *  Lille calls on host/external compute; plan
     *  validated on phone first, gate fail = repair
     *  and re-render, never present a failed take. */
    val PRODUCE_TOOL = "produce_track"
    fun produceToolReady(
        bpm: Int, swing: Double, sections: Int,
        chords: Int
    ): Boolean = validateEnginePlan(
        bpm, swing, sections, chords).isEmpty()

    fun provenanceLabel(
        sourceMaterial: String, lilleDid: String
    ): String =
        "Source material: $sourceMaterial. " +
            "Lille did: $lilleDid. No third-party AI " +
            "output is claimed as Lille's; " +
            "code-driven DSP only."
}
