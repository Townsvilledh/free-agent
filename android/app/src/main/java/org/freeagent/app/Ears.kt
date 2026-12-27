package org.freeagent.app

/** Lille listening ear (1.0.85) — mirror of
 * free_agent/ears.py Layer 0. Measured DSP ears
 * always available; adapters (Basic Pitch Apache,
 * Beat This MIT, Spleeter MIT) download-on-demand
 * with licence shown, never bundled. Silence and
 * unavailable loudness are named, never fake zeros.
 * Producer gate: listen to own output, compare vs
 * reference/target, iterate — numbers are ground
 * truth any audio-language opinion must agree with. */
object Ears {
    val ADAPTERS = listOf(
        "basic-pitch" to "Apache-2.0",
        "beat-this-small0" to "MIT",
        "spleeter" to "MIT",
        "clap" to "Apache-2.0 companion",
        "qwen2-audio" to "Apache-2.0 companion")
    val EXCLUDED = listOf(
        "music-flamingo licence unconfirmed",
        "essentia pretrained CC-BY-NC-ND",
        "madmom weights CC-BY-NC-SA")

    /** Tempo heard at half/double is ambiguity kept
     * visible, not a failure. */
    fun tempoAgrees(heard: Double, plan: Double): Boolean =
        kotlin.math.abs(heard - plan) <= 6 ||
            kotlin.math.abs(heard * 2 - plan) <= 6 ||
            kotlin.math.abs(heard / 2 - plan) <= 6

    fun gateProblems(
        silent: Boolean, clippedSamples: Int,
        heardBpm: Double?, planBpm: Double
    ): List<String> {
        val problems = mutableListOf<String>()
        if (silent) problems += "ears: output is silent"
        if (clippedSamples > 0)
            problems += "ears: output clips"
        if (heardBpm != null &&
            !tempoAgrees(heardBpm, planBpm))
            problems += "ears: heard tempo $heardBpm " +
                "vs plan $planBpm"
        return problems
    }
}
