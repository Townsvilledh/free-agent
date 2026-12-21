package org.freeagent.app

/**
 * PRIVACY PLUMBING Slice 1 (v1.0.50) — deterministic, no
 * model download. Classification + expanded redaction +
 * route tiers (mini-agent spec §4/§6/§7), mirroring
 * free_agent/privacy.py. Secret-bearing content is blocked
 * from T2–T4 outright; personal content reaches T2/T3 only
 * redacted and T4 (may-train) never. Findings carry KINDS
 * only, never values, so audit/logs cannot leak.
 */
object Privacy {
    enum class Cls { PUBLIC, PERSONAL, SECRET }
    enum class Tier { T0, T1, T2, T3, T4 }
    enum class Action { SEND, SEND_REDACTED, BLOCK }

    data class Prep(
        val action: Action, val payload: String,
        val cls: Cls, val tier: Tier, val label: String,
        val warning: String, val kinds: List<String>
    )

    private data class Pat(
        val kind: String, val cls: Cls,
        val re: Regex, val repl: String
    )

    private val PATS = listOf(
        Pat("seed-phrase", Cls.SECRET, Regex(
            """\b(seed phrase|mnemonic|recovery phrase|secret phrase)\b\s*(?:is|:)?\s*(?:[a-z]{3,8}\s+){11,23}[a-z]{3,8}""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-SEED]"),
        Pat("private-key", Cls.SECRET,
            Regex("""\b(?:0x)?[0-9a-fA-F]{64}\b"""), "[REDACTED-KEY]"),
        Pat("wif-key", Cls.SECRET,
            Regex("""\b[5KL][1-9A-HJ-NP-Za-km-z]{50,51}\b"""),
            "[REDACTED-KEY]"),
        Pat("jwt", Cls.SECRET, Regex(
            """\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"""),
            "[REDACTED-TOKEN]"),
        Pat("api-key", Cls.SECRET, Regex(
            """\b(?:sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{20,})\b"""),
            "[REDACTED-SECRET]"),
        Pat("key-value-secret", Cls.SECRET, Regex(
            """\b(api[_-]?key|secret|password|passwd|token|bearer|private[_-]?key)\s*[:=]\s*\S+""",
            RegexOption.IGNORE_CASE), "$1=[REDACTED-SECRET]"),
        Pat("token-url", Cls.SECRET, Regex(
            """([?&](?:token|key|secret|password|auth)=)[^&\s]+""",
            RegexOption.IGNORE_CASE), "$1[REDACTED-SECRET]"),
        Pat("otp", Cls.SECRET, Regex(
            """\b(code|otp|verification|passcode|pin)\s*(?:is|:)?\s*\d{4,8}\b""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-CODE]"),
        Pat("id-cue", Cls.SECRET, Regex(
            """\b(bvn|nin|national id(?:entity)?(?: number)?)\b\s*(?:is|:)?\s*\d[\d\s-]{9,}\d""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-ID]"),
        Pat("iban", Cls.SECRET,
            Regex("""\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}\b"""),
            "[REDACTED-IBAN]"),
        Pat("email", Cls.PERSONAL,
            Regex("""[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"""),
            "[REDACTED-EMAIL]"),
        Pat("phone", Cls.PERSONAL, Regex(
            """(?:\+\d{1,3}[\s-]?)?(?:\(?\d{3,4}\)?[\s-]?)\d{3}[\s-]?\d{4}\b"""),
            "[REDACTED-PHONE]"),
        Pat("id-run", Cls.PERSONAL, Regex("""\b\d{11}\b"""),
            "[REDACTED-ID]"),
        Pat("address-cue", Cls.PERSONAL, Regex(
            """\b(my (?:home )?address is|i live at)\s+[^.\n]+""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-ADDRESS]"),
        Pat("account-cue", Cls.PERSONAL, Regex(
            """\b(account (?:number|no\.?))\b\s*(?:is|:)?\s*\d[\d\s-]{7,}\d""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-ACCOUNT]"),
        // v1.0.67 held-out expansion, mirrored in privacy.py.
        Pat("pem-key", Cls.SECRET, Regex(
            """-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"""),
            "[REDACTED-KEY]"),
        Pat("xprv", Cls.SECRET,
            Regex("""\bxprv[1-9A-HJ-NP-Za-km-z]{50,}\b"""),
            "[REDACTED-KEY]"),
        Pat("password-is", Cls.SECRET, Regex(
            """\b(password|passcode|pin)\s+(?:is|:)\s*\S+""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-SECRET]"),
        Pat("code-reversed", Cls.SECRET, Regex(
            """\b\d{4,8}\s+is\s+(?:my|the)\s+(code|otp|pin)\b""",
            RegexOption.IGNORE_CASE), "[REDACTED-CODE] is the $1"),
        Pat("seed-cue-words", Cls.SECRET, Regex(
            """\b(my words|backup phrase|wallet words|recovery words)\b\s*(?:are|is|:)?\s*(?:[a-z]{3,8}\s+){11,23}[a-z]{3,8}""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-SEED]"),
        Pat("entropy-token", Cls.SECRET, Regex(
            """\b(?=[A-Za-z0-9_-]{32,}\b)(?=.*\d)(?=.*[a-z])(?=.*[A-Z])(?![0-9a-fA-F]+\b)[A-Za-z0-9_-]{32,}\b"""),
            "[REDACTED-TOKEN]"),
        Pat("sort-code", Cls.PERSONAL, Regex(
            """\b(sort code)\b\s*(?:is|:)?\s*\d{2}[-\s]\d{2}[-\s]\d{2}\b""",
            RegexOption.IGNORE_CASE), "$1 [REDACTED-ACCOUNT]"),
        Pat("address-label", Cls.PERSONAL, Regex(
            """\b(address)\s*:\s*[^.\n]+""",
            RegexOption.IGNORE_CASE), "$1: [REDACTED-ADDRESS]")
    )
    private val CARD = Regex("""\b(?:\d[ -]?){13,19}\b""")

    private fun luhn(digits: String): Boolean {
        var s = 0; var alt = false
        for (ch in digits.reversed()) {
            var d = ch.digitToInt()
            if (alt) { d *= 2; if (d > 9) d -= 9 }
            s += d; alt = !alt
        }
        return s % 10 == 0
    }

    private fun cardHit(text: String): Boolean =
        CARD.findAll(text).any {
            val d = it.value.filter { c -> c.isDigit() }
            d.length in 13..19 && luhn(d)
        }

    fun findings(text: String): List<Pair<String, Cls>> {
        if (text.isEmpty()) return emptyList()
        val out = PATS.filter { it.re.containsMatchIn(text) }
            .map { it.kind to it.cls }.toMutableList()
        if (cardHit(text)) out.add("card" to Cls.SECRET)
        return out
    }

    fun classify(text: String): Cls =
        findings(text).maxByOrNull { it.second.ordinal }?.second
            ?: Cls.PUBLIC

    fun redact(text: String): String {
        if (text.isEmpty()) return text
        var out = text
        for (p in PATS) out = p.re.replace(out, p.repl)
        return CARD.replace(out) { m ->
            val d = m.value.filter { it.isDigit() }
            if (d.length in 13..19 && luhn(d)) "[REDACTED-CARD]"
            else m.value
        }
    }

    const val GEMINI_WARNING =
        "Gemini's free tier may train on what you send and " +
        "allows human review. Private content is never sent there."
    const val GROQ_ZDR_GUIDANCE =
        "Turn on Zero Data Retention in Groq Data Controls " +
        "(console.groq.com → Data Controls). Until you confirm " +
        "it, Groq is treated as no-training only, not " +
        "zero-retention."
    /** Hardcoded on every OpenRouter request; fails closed. */
    const val OPENROUTER_ZDR_JSON =
        """{"zdr":true,"data_collection":"deny"}"""

    fun tierOf(route: BrainFailure.Route,
               groqZdrConfirmed: Boolean = false): Tier =
        when (route) {
            BrainFailure.Route.LAN -> Tier.T0
            BrainFailure.Route.OPENROUTER -> Tier.T1
            BrainFailure.Route.GROQ ->
                if (groqZdrConfirmed) Tier.T1 else Tier.T2
            BrainFailure.Route.CEREBRAS,
            BrainFailure.Route.CUSTOM -> Tier.T2
            BrainFailure.Route.POLLINATIONS,
            BrainFailure.Route.HORDE,
            BrainFailure.Route.AGENTROUTER -> Tier.T3
            BrainFailure.Route.GEMINI -> Tier.T4
        }

    fun labelOf(route: BrainFailure.Route,
                groqZdrConfirmed: Boolean = false): String =
        when (route) {
            BrainFailure.Route.LAN -> "On this phone"
            BrainFailure.Route.GROQ -> if (groqZdrConfirmed)
                "via Groq (your key, zero-retention — you confirmed)"
                else "via Groq (your key)"
            BrainFailure.Route.CEREBRAS -> "via Cerebras (your key)"
            BrainFailure.Route.OPENROUTER ->
                "via OpenRouter (your key, zero-retention)"
            BrainFailure.Route.CUSTOM ->
                "via your custom endpoint (your key)"
            BrainFailure.Route.POLLINATIONS -> "the main free route"
            BrainFailure.Route.HORDE -> "the free community route"
            BrainFailure.Route.AGENTROUTER ->
                "via AgentRouter (unknown retention)"
            BrainFailure.Route.GEMINI ->
                "via Gemini free — Google may train on this"
        }

    fun prepare(text: String, route: BrainFailure.Route,
                groqZdrConfirmed: Boolean = false,
                override: Boolean = false): Prep {
        val cls = classify(text)
        val tier = tierOf(route, groqZdrConfirmed)
        val kinds = findings(text).map { it.first }.distinct().sorted()
        val warning = if (tier == Tier.T4) GEMINI_WARNING else ""
        val label = labelOf(route, groqZdrConfirmed)
        if (override) return Prep(Action.SEND, text, cls, tier,
            label, warning, kinds)
        if (cls == Cls.SECRET && tier != Tier.T0 && tier != Tier.T1)
            return Prep(Action.BLOCK, "", cls, tier, label,
                warning, kinds)
        if (cls == Cls.PERSONAL && tier == Tier.T4)
            return Prep(Action.BLOCK, "", cls, tier, label,
                warning, kinds)
        if (cls == Cls.PERSONAL &&
            (tier == Tier.T2 || tier == Tier.T3))
            return Prep(Action.SEND_REDACTED, redact(text), cls,
                tier, label, warning, kinds)
        return Prep(Action.SEND, text, cls, tier, label, warning, kinds)
    }

    /** Worst-case prep against the public floor: what the
     *  chat gate uses before any route is chosen. Secret =
     *  block (no T0/T1 guaranteed); personal = redacted. */
    fun gateForChain(text: String,
                     chain: List<BrainFailure.Route>): Prep {
        val cls = classify(text)
        val kinds = findings(text).map { it.first }.distinct().sorted()
        val best = chain.minByOrNull { tierOf(it).ordinal }
        if (cls == Cls.SECRET &&
            (best == null || tierOf(best).ordinal > Tier.T1.ordinal))
            return Prep(Action.BLOCK, "", cls, Tier.T3,
                "blocked", "", kinds)
        if (cls == Cls.PERSONAL &&
            (best == null || tierOf(best).ordinal >= Tier.T2.ordinal))
            return Prep(Action.SEND_REDACTED, redact(text), cls,
                Tier.T3, "redacted before sending", "", kinds)
        return Prep(Action.SEND, text, cls, Tier.T3, "", "", kinds)
    }

    /** Tiers a walk may touch for this class (v1.0.67):
     *  privacy overrides availability — fallback narrows,
     *  never widens. Secret raw only T0/T1; personal never
     *  T4 (may-train), redacted or not. */
    fun allowedTiers(cls: Cls): Set<Tier> = when (cls) {
        Cls.SECRET -> setOf(Tier.T0, Tier.T1)
        Cls.PERSONAL -> setOf(Tier.T0, Tier.T1, Tier.T2, Tier.T3)
        Cls.PUBLIC -> Tier.values().toSet()
    }

    data class MsgPrep(
        val action: Action,
        val messages: List<Pair<String, String>>,
        val cls: Cls, val tier: Tier, val label: String,
        val kinds: List<String>
    )

    private fun isToolMessage(role: String, content: String) =
        role == "tool" || content.startsWith("Tool result") ||
            content.startsWith("FETCH_OK") ||
            content.startsWith("PAGE URL:")

    /** Per-route preparation of a whole message list
     *  (v1.0.67) — the fallback-spill fix. Every route in
     *  a walk gets its own prepared payload or is skipped:
     *  raw private content admitted to T0/T1 can never
     *  fall through to public/may-train. Secret in a
     *  genuine user message blocks T2-T4 (consent-redacted
     *  is a chat-surface choice, never silent); secret/
     *  personal spans in tool/history content are redacted
     *  for T2/T3 and block T4. Mirrors privacy.py. */
    fun prepareMessages(
        messages: List<Pair<String, String>>,
        route: BrainFailure.Route,
        groqZdrConfirmed: Boolean = false
    ): MsgPrep {
        val tier = tierOf(route, groqZdrConfirmed)
        val userBody = messages
            .filter { it.first == "user" &&
                !isToolMessage(it.first, it.second) }
            .joinToString("\n") { it.second }
        val allBody = messages.filter { it.first != "system" }
            .joinToString("\n") { it.second }
        val clsUser = classify(userBody)
        val clsAll = classify(allBody)
        val kinds = findings(allBody).map { it.first }
            .distinct().sorted()
        val label = labelOf(route, groqZdrConfirmed)
        if (tier == Tier.T0 || tier == Tier.T1)
            return MsgPrep(Action.SEND, messages, clsAll,
                tier, label, kinds)
        if (tier == Tier.T4 && clsAll != Cls.PUBLIC)
            return MsgPrep(Action.BLOCK, emptyList(), clsAll,
                tier, label, kinds)
        if (clsUser == Cls.SECRET)
            return MsgPrep(Action.BLOCK, emptyList(), clsAll,
                tier, label, kinds)
        if (clsAll == Cls.PUBLIC)
            return MsgPrep(Action.SEND, messages, clsAll,
                tier, label, kinds)
        return MsgPrep(Action.SEND_REDACTED,
            messages.map {
                if (it.first == "system") it
                else it.first to redact(it.second)
            }, clsAll, tier, label, kinds)
    }

    /** Exact redacted payload for escalation consent:
     *  shown byte-identical to what may be sent. */
    fun consentPayload(text: String): String = redact(text)

    const val GROQ_ZDR_PREF = "groq_zdr_confirmed"

    fun auditLine(route: String, prep: Prep): String =
        "route=$route tier=${prep.tier} class=${prep.cls} " +
        "action=${prep.action} kinds=${prep.kinds.joinToString(",")}"

    fun settingsPrivacyPage(): String {
        val lines = mutableListOf(
            "Privacy — where your words can go",
            "Secret-bearing content (seed phrases, keys, codes, " +
            "cards, BVN/NIN) is blocked from public routes. " +
            "Personal content reaches public routes only " +
            "redacted. Nothing private goes to a may-train route.",
            "")
        for (r in BrainFailure.Route.values())
            lines.add("${labelOf(r)} — tier ${tierOf(r)}")
        lines += listOf("", GROQ_ZDR_GUIDANCE, "", GEMINI_WARNING)
        return lines.joinToString("\n")
    }
}
