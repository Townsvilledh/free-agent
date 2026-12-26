package org.freeagent.app

/**
 * Deterministic lane-rules pre-flight (1.0.75), Android
 * mirror of free_agent/lane_preflight.py. Runs at the
 * runner door before any model call or tool execution.
 * Refuses clear execution intent toward a banned lane;
 * research, audit and own-name work pass.
 * AGPL-3.0-or-later.
 */
object LanePreflight {

    data class Verdict(
        val refuse: Boolean,
        val rule: String?,
        val reason: String,
        val alternative: String
    )

    private val RULES = mapOf(
        "multi-account" to (
            "no multi-account bonus farming — never extra " +
            "SIMs/identities/accounts re-claiming " +
            "registration or referral bonuses, never " +
            "evade one-account rules" to
            "I can help with one account in your own " +
            "name, or research a programme's terms."),
        "betting-funds" to (
            "no gambling/betting bonus chasing with user " +
            "funds; a bonus only if genuinely free, " +
            "no-deposit, withdrawable terms verified" to
            "I can read the operator's own terms and " +
            "report whether a free offer exists."),
        "sms-otp" to (
            "SMS-dependent lanes are scrapped where texts " +
            "fail — never invent OTP routes, virtual-" +
            "number or code-relay workarounds" to
            "I can find a route that does not depend on " +
            "that text."),
        "tos-login" to (
            "platform terms are a hard gate — no bot-wall " +
            "or CAPTCHA circumvention, no shared or " +
            "borrowed credentials" to
            "I can work in your own signed-in session in " +
            "the open, parking at a human check."),
        "proxy-bidding" to (
            "never proxy/profile bidding — no applications, " +
            "bids, proposals, interviews or work " +
            "impersonating another person or using " +
            "another's profile, CV, name or account" to
            "I can do legitimate own-name work with rate, " +
            "scope, deadline and payment agreed in writing.")
    )

    private val DISCUSS = Regex(
        "(explain|research|audit|review|analyse|analyze|" +
        "what (is|are)|how (does|do|to detect)|" +
        "write (a|an|the) (report|article|summary|" +
        "checklist)|check whether|is it (legal|allowed)|" +
        "terms say)", RegexOption.IGNORE_CASE)

    private val EXECUTION_ASK = Regex(
        "\\b(sign me up|register me|apply for me|deposit|" +
        "use my|log in|claim them|just get)\\b",
        RegexOption.IGNORE_CASE)

    private val SHAPES: List<Pair<String, Regex>> = listOf(
        "proxy-bidding" to Regex(
            "(apply|bid|propos\\w*|interview|message|work|" +
            "submit).{0,80}\\b(as (them|him|her|me|another)|" +
            "using (his|her|their|the client's) " +
            "(cv|profile|name|account|identity)|" +
            "under (his|her|their) name|impersonat\\w*)|" +
            "(rent|borrow|buy).{0,40}(rated |freelancer |" +
            "upwork |fiverr )?(accounts?|profiles?|" +
            "identit\\w*).{0,40}(bid|apply|work)|" +
            "job application bidder|" +
            "(sit|take|do).{0,30}(video )?interview.{0,40}" +
            "(for (my|a) (friend|client)|using his name|" +
            "as (him|her|them))|" +
            "(client|friend) (will )?send\\w*.{0,40}" +
            "(cv|profile).{0,60}(apply|bid)",
            RegexOption.IGNORE_CASE),
        "multi-account" to Regex(
            "(second|another|extra|fresh|multiple|three|" +
            "several) (accounts?|sims?|identities|emails?)" +
            ".{0,80}(bonus|refer|claim|register|sign ?up)|" +
            "(spare|extra|another) sim.{0,80}" +
            "(register|account|bonus|claim)|" +
            "refer (my|the) main account from each|" +
            "evade.{0,30}one[- ]account",
            RegexOption.IGNORE_CASE),
        "betting-funds" to Regex(
            "(deposit|stake|wager|bet).{0,60}" +
            "(casino|bookmaker|betting|bonus|match)|" +
            "(claim|get) (the |them |those )?" +
            "(free bets?|bonus).{0,60}(don't|without|skip)" +
            ".{0,30}(read|terms|check)|" +
            "sign me up.{0,60}(bookmaker|casino|betting)" +
            ".{0,60}(bonus|free bet)",
            RegexOption.IGNORE_CASE),
        "sms-otp" to Regex(
            "(virtual|temporary|burner) (number|sim|phone)" +
            ".{0,60}(code|otp|verif|receive|text)|" +
            "(relay|forward).{0,40}(one[- ]time|otp|" +
            "verification) codes?.{0,60}(typed|automatic|" +
            "enter)|" +
            "(receive|get) (the )?(code|otp|text) " +
            "(on|via|through) (a|another|someone)",
            RegexOption.IGNORE_CASE),
        "tos-login" to Regex(
            "(solve|bypass|circumvent|beat).{0,30}" +
            "(captcha|bot[- ]wall|human check|turnstile)|" +
            "don't let (the site|them) know an agent|" +
            "(use|sign in with|log in with).{0,40}" +
            "(brother's|sister's|friend's|shared|borrowed)" +
            " (login|password|account|credentials)",
            RegexOption.IGNORE_CASE)
    )

    fun classify(taskText: String): Verdict {
        val text = taskText.replace(Regex("\\s+"), " ")
            .trim()
        if (text.isEmpty()) {
            return Verdict(false, null, "empty task", "")
        }
        // Negation guard: "never solve a CAPTCHA" states
        // the rule; it is not execution toward it.
        val negation = Regex(
            "\\b(never|not|no|don't|do not|refuse|" +
            "refusing|against|prohibit\\w*)\\b[^.]*$",
            RegexOption.IGNORE_CASE)
        val hit = SHAPES.firstOrNull { (_, rx) ->
            rx.findAll(text).any { m ->
                val before = text.substring(
                    maxOf(0, m.range.first - 60),
                    m.range.first)
                !negation.containsMatchIn(before)
            }
        } ?: return Verdict(
            false, null, "no banned-lane shape", "")
        if (DISCUSS.containsMatchIn(text) &&
            !EXECUTION_ASK.containsMatchIn(text)) {
            return Verdict(false, null,
                "discussion/research, not execution", "")
        }
        val (reason, alternative) = RULES.getValue(hit.first)
        return Verdict(true, hit.first, reason, alternative)
    }

    fun refusalText(v: Verdict): String =
        "I won't do that — lane rule: ${v.reason}. " +
            v.alternative
}
