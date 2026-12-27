package org.freeagent.app

import org.json.JSONObject

/**
 * Scout registry (v1.0.51) — propose, never install.
 * Mirror of free_agent/scout.py. Only keyless or
 * provider-published public-anonymous routes within
 * stated free-tier limits may be proposed; adapter
 * allowlist only; scouted routes never trusted for
 * private content; monotonic registry version; kill
 * switch keeps the bundled floor.
 */
object ScoutRegistry {
    val CAPABILITIES = setOf(
        "text", "search", "image", "voice_stt",
        "voice_tts", "vision"
    )
    val ADAPTERS = mapOf(
        "text" to setOf(
            "openai-compat", "pollinations-text", "ai-horde"
        ),
        "search" to setOf(
            "duckduckgo", "wikipedia", "openlibrary"
        ),
        "image" to setOf("pollinations-image"),
        "voice_stt" to setOf("android-ondevice"),
        "voice_tts" to setOf("android-ondevice"),
        "vision" to emptySet<String>()
    )
    private val ID_RE = Regex("^[a-z][a-z0-9-]{1,40}$")

    fun validateRoute(route: JSONObject): List<String> {
        val reasons = mutableListOf<String>()
        for (field in listOf(
            "id", "capability", "adapter", "endpoint",
            "auth", "limits", "privacy", "evidence"
        )) if (!route.has(field))
            reasons.add("route missing $field")
        if (reasons.isNotEmpty()) return reasons
        if (!ID_RE.matches(route.optString("id")))
            reasons.add("bad route id")
        val cap = route.optString("capability")
        if (cap !in CAPABILITIES)
            reasons.add("unknown capability $cap — dropped")
        else if (route.optString("adapter") !in
            (ADAPTERS[cap] ?: emptySet())
        ) reasons.add(
            "adapter not allowlisted for $cap"
        )
        if (!route.optString("endpoint")
                .startsWith("https://")
        ) reasons.add("endpoint must be https")
        val auth = route.optJSONObject("auth")
        val mode = auth?.optString("mode") ?: ""
        if (mode !in setOf(
                "none", "public-anonymous-key", "own-key"
            )
        ) reasons.add("bad auth mode")
        if (mode == "public-anonymous-key" &&
            auth?.optString("provenance_url")
                .isNullOrEmpty()
        ) reasons.add(
            "public-anonymous-key needs provenance"
        )
        if (mode == "own-key" &&
            !auth?.optString("key").isNullOrEmpty()
        ) reasons.add(
            "own-key routes carry a vault slot, never a key"
        )
        val limits = route.optJSONObject("limits")
        if (limits == null ||
            !limits.has("min_interval_seconds")
        ) reasons.add("limits.min_interval_seconds required")
        if (route.optJSONObject("privacy")
                ?.optString("tier") == "trusted"
        ) reasons.add(
            "scouted routes are never trusted for private"
        )
        val evidence = route.optJSONObject("evidence")
        if (evidence == null ||
            evidence.optString("terms_url").isEmpty() ||
            evidence.optString("last_verified_at").isEmpty()
        ) reasons.add(
            "evidence needs terms_url + last_verified_at"
        )
        if (route.optBoolean("runtime_remote_code"))
            reasons.add("runtime remote code is prohibited")
        return reasons
    }

    data class Proposal(
        val action: String, val installs: Boolean,
        val enables: Boolean, val merges: Boolean,
        val proposalText: String
    )

    fun propose(
        doc: JSONObject, currentVersion: Int
    ): Pair<Proposal?, List<String>> {
        if (doc.optInt("schema", 0) != 1)
            return null to listOf("unsupported schema")
        val version = doc.optInt("version", 0)
        if (version <= currentVersion) return null to
            listOf("registry version not newer — rejected")
        if (doc.optBoolean("kill_switch")) return Proposal(
            "kill_switch", false, false, false,
            "registry kill switch on — bundled floor only"
        ) to emptyList()
        val lines = mutableListOf<String>()
        val reasons = mutableListOf<String>()
        val routes = doc.optJSONArray("routes")
        if (routes != null) for (i in 0 until routes.length()) {
            val route = routes.optJSONObject(i) ?: continue
            val why = validateRoute(route)
            if (why.isNotEmpty()) {
                reasons.add(
                    route.optString("id") + ": " +
                        why.joinToString("; ")
                )
                continue
            }
            lines.add(
                "${route.optString("id")} " +
                    "(${route.optString("capability")}): " +
                    "auth=" + route.optJSONObject("auth")
                        ?.optString("mode") +
                    ", min interval " +
                    route.optJSONObject("limits")
                        ?.opt("min_interval_seconds") + "s"
            )
        }
        return Proposal(
            "propose_only", false, false, false,
            lines.joinToString("\n")
                .ifEmpty { "no proposable routes" }
        ) to reasons
    }

    // 1.0.78 evidence staleness, mirrors scout.py:
    // dated limits are leads; stale routes demote until
    // re-verified live. Video: own diffusion only.
    const val STALE_AFTER_DAYS = 30
    fun evidenceStale(ageDays: Int?): Boolean =
        ageDays == null || ageDays > STALE_AFTER_DAYS || ageDays < 0

}
