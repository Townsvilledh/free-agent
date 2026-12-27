package org.freeagent.app

/**
 * R17 compute-route registry / vetting (1.0.80) —
 * mirror of free_agent/compute_router.py. A route
 * carries work only with verified gates (licence/
 * terms/privacy/quota/cost evidence from the primary
 * source), a privacy tier, retention, cost class and
 * an expiry. Expired/unverified = refused. Post
 * figures are leads until gate evidence is recorded.
 */
object ComputeRoutes {
    val PRIVACY_TIERS = listOf(
        "own-device", "own-computer",
        "zero-retention", "metadata-logged",
        "public-free-tier")
    val REQUIRED_GATES = listOf(
        "licence", "terms", "privacy", "quota", "cost")

    data class Record(
        val name: String,
        val kinds: List<String>,
        val privacyTier: String,
        val retention: String,
        val costClass: String,
        val gates: Map<String, String>,
        val verifiedAt: Long,
        val expiresAt: Long
    )

    fun vet(record: Record, now: Long): List<String> {
        val reasons = mutableListOf<String>()
        if (record.name.isBlank())
            reasons += "route has no name"
        if (record.kinds.isEmpty())
            reasons += "route declares no job kinds"
        if (record.privacyTier !in PRIVACY_TIERS)
            reasons += "privacy tier missing/unknown"
        if (record.retention.isBlank())
            reasons += "data retention not recorded"
        if (record.costClass !in listOf(
                "free", "own", "paid", "credits"))
            reasons += "cost class missing/unknown"
        for (gate in REQUIRED_GATES) {
            if (record.gates[gate].isNullOrBlank())
                reasons += "gate unverified: $gate"
        }
        if (record.expiresAt <= record.verifiedAt)
            reasons += "expires_at must be after " +
                "verified_at"
        else if (record.expiresAt <= now)
            reasons += "vetting expired — re-verify " +
                "gates before use"
        return reasons
    }

    fun usable(
        records: List<Record>, now: Long,
        kind: String? = null, maxTier: String? = null
    ): List<Record> = records.filter { r ->
        vet(r, now).isEmpty() &&
            (kind == null || kind in r.kinds) &&
            (maxTier == null ||
                PRIVACY_TIERS.indexOf(r.privacyTier) <=
                    PRIVACY_TIERS.indexOf(maxTier))
    }

    fun board(records: List<Record>, now: Long): String {
        if (records.isEmpty()) return "No vetted " +
            "compute routes. External compute rests " +
            "until a route is registered with " +
            "verified gates, privacy tier and expiry."
        return records.joinToString("\n") { r ->
            val reasons = vet(r, now)
            "${r.name}: tier ${r.privacyTier}, cost " +
                "${r.costClass}, " +
                if (reasons.isEmpty()) "usable"
                else "REFUSED: " +
                    reasons.joinToString("; ")
        }
    }
}
