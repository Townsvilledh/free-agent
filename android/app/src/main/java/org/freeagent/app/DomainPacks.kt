package org.freeagent.app

/**
 * DOMAIN PATTERN PACKS (1.0.83, inventory R9/R10) — pure logic
 * mirroring free_agent/domainpacks.py. Curriculum map (map
 * only, no content copied), design-reference spec gate,
 * Solana/auth checklists, key-authority map, primary-doc
 * citation gate. Security content: authorised targets only.
 * Unchecked is never reported as passed.
 */
object DomainPacks {
    val CURRICULUM_SOURCES = listOf(
        "PortSwigger Academy",
        "OWASP Testing Guide / API Top 10",
        "Lakera Gandalf")

    fun nextCurriculumStage(done: Set<Int>): String? =
        CURRICULUM_SOURCES.indices
            .firstOrNull { (it + 1) !in done }
            ?.let { CURRICULUM_SOURCES[it] }

    val DESIGN_SPEC_FIELDS = listOf("purpose", "layout",
        "type_scale", "colour_roles", "spacing", "motion",
        "states", "licence", "source")

    data class SpecVerdict(val ok: Boolean,
        val missing: List<String>, val referenceOnly: Boolean,
        val mayShipAssets: Boolean)

    fun designSpecCheck(spec: Map<String, String>): SpecVerdict {
        val missing = DESIGN_SPEC_FIELDS.filter {
            spec[it].isNullOrBlank() }
        val licence = (spec["licence"] ?: "").lowercase()
        val referenceOnly = listOf("paid", "pro",
            "proprietary", "reference-only", "reference only")
            .any { it in licence }
        return SpecVerdict(missing.isEmpty(), missing,
            referenceOnly,
            missing.isEmpty() && !referenceOnly)
    }

    val SOLANA_CHECKS = listOf("signer_verified",
        "owner_checked", "pda_canonical",
        "checked_arithmetic", "cpi_program_pinned",
        "close_realloc_safe", "oracle_staleness_checked",
        "duplicate_accounts_safe", "upgrade_authority_mapped")

    val AUTH_CHECKS = listOf("alg_pinned_server_side",
        "kid_opaque_lookup", "iss_aud_exp_verified",
        "path_normalised_before_authz", "generic_auth_errors",
        "session_rotates_on_privilege", "cookie_flags_set",
        "logout_invalidates_server_side")

    data class ChecklistVerdict(val ok: Boolean,
        val failed: List<String>, val unchecked: List<String>,
        val critical: List<String>)

    private fun checklist(checks: List<String>,
            flags: Map<String, Boolean>,
            criticalNames: Set<String>): ChecklistVerdict {
        val failed = checks.filter { flags[it] == false }
        val unchecked = checks.filter { it !in flags }
        return ChecklistVerdict(
            failed.isEmpty() && unchecked.isEmpty(),
            failed, unchecked,
            failed.filter { it in criticalNames })
    }

    fun solanaAudit(flags: Map<String, Boolean>) =
        checklist(SOLANA_CHECKS, flags, emptySet())

    fun authChecklist(flags: Map<String, Boolean>) =
        checklist(AUTH_CHECKS, flags, setOf(
            "alg_pinned_server_side", "kid_opaque_lookup",
            "path_normalised_before_authz"))

    data class Authority(val power: String, val holder: String,
        val threshold: Int = 1, val hot: Boolean = false)

    data class AuthorityVerdict(val ok: Boolean,
        val findings: List<String>, val unmapped: List<String>,
        val holders: List<String>)

    fun keyAuthority(authorities: List<Authority>):
            AuthorityVerdict {
        val byHolder = authorities.groupBy { it.holder }
        val findings = mutableListOf<String>()
        for ((holder, held) in byHolder) {
            val powers = held.map { it.power }.toSet()
            val single = held.all { it.threshold <= 1 }
            val hot = held.any { it.hot }
            if (single && "upgrade" in powers && powers.any {
                    it in setOf("treasury", "mint",
                        "withdraw") })
                findings += "$holder alone can change the " +
                    "rules and move value (critical)"
            else if (single && hot && powers.size > 1)
                findings += "$holder is one hot key holding " +
                    "${powers.size} powers"
        }
        val unmapped = authorities.filter { it.holder.isBlank() }
            .map { it.power }
        return AuthorityVerdict(
            findings.isEmpty() && unmapped.isEmpty() &&
                authorities.isNotEmpty(),
            findings, unmapped, byHolder.keys.sorted())
    }

    fun citeReference(entry: Map<String, String>):
            Pair<Boolean, List<String>> {
        val missing = listOf("topic", "source", "publisher",
            "version_or_date", "licence", "settles")
            .filter { entry[it].isNullOrBlank() }
        return missing.isEmpty() to missing
    }
}
