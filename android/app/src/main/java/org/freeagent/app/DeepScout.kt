package org.freeagent.app

/** Deep scout intake (Horizon pattern) — mirror of
 * free_agent/deepscout.py. Lille scouts the internet
 * for anything the current work needs, in depth, and
 * studies until she understands: need statement ->
 * source plan (official > primary > secondhand,
 * snippets are leads only) -> dedupe against memory
 * -> shallow-scan rejection gate -> study queue
 * feeding the craft curriculum. Safe X routes only
 * (oEmbed, syndication, public mirrors); never
 * logged-in scraping or anything that risks an
 * account. Keyless throughout. */
object DeepScout {
    val CRAFT_CURRICULUM = mapOf(
        "music" to "music-producer",
        "art" to "design-reference",
        "visuals" to "directing-visual-grammar",
        "video" to "video-motion",
        "code" to "software-factory",
        "general" to "self-improvement-loop")
    val TIER_WEIGHT = mapOf(
        "official" to 3, "primary" to 2,
        "secondhand" to 1, "snippet" to 0)
    val BANNED_ROUTES = listOf(
        "logged-in scraping", "logged in scraping",
        "scrape with account", "apify", "cookie session",
        "session cookie", "borrowed account",
        "someone else's account", "paywall bypass",
        "bot-check bypass", "captcha farm")
    val X_SAFE_ROUTES = listOf(
        "official oEmbed (publish.twitter.com/oembed)",
        "public syndication embed",
        "mirror API (fxtwitter-style, public, no login)",
        "search snippet as lead only, then open a mirror")
    const val MIN_SOURCES = 3
    const val MIN_TIERS = 2

    fun needProblems(craft: String, question: String,
                     feeds: String): List<String> {
        val problems = mutableListOf<String>()
        if (craft.lowercase() !in CRAFT_CURRICULUM)
            problems += "craft '$craft' unknown"
        if (question.trim().split(Regex("\\s+"))
                .filter { it.isNotEmpty() }.size < 4)
            problems += "question too thin — name the " +
                "exact thing to understand"
        if (feeds.isBlank())
            problems += "need must name the current " +
                "work it feeds"
        return problems
    }

    /** Any route that risks an account or borrows a
     * login is refused before it is tried. */
    fun routeAllowed(routeText: String): Boolean {
        val low = routeText.lowercase()
        return BANNED_ROUTES.none { it in low }
    }

    fun weight(tier: String): Int =
        TIER_WEIGHT[tier.lowercase()] ?: 1

    /** Canonical URL for dedupe: host lowered, www,
     * fragment and tracking parameters dropped. */
    fun canonicalUrl(url: String): String {
        var raw = url.trim()
        if (raw.isEmpty()) return ""
        if ("://" !in raw) raw = "https://$raw"
        val noFrag = raw.substringBefore('#')
        val afterScheme = noFrag.substringAfter("://")
        val hostPath = afterScheme.substringBefore('?')
        val host = hostPath.substringBefore('/')
            .lowercase().removePrefix("www.")
        val path = hostPath.substringAfter('/', "")
            .trimEnd('/')
        val tracking = setOf("utm_source", "utm_medium",
            "utm_campaign", "utm_term", "utm_content",
            "fbclid", "gclid", "ref", "ref_src", "s", "t")
        val query = afterScheme.substringAfter('?', "")
            .split('&').filter { it.isNotEmpty() }
            .filter {
                it.substringBefore('=').lowercase()
                    !in tracking
            }.sorted().joinToString("&")
        return host + (if (path.isEmpty()) "" else "/$path") +
            (if (query.isEmpty()) "" else "?$query")
    }

    fun dedupeKey(url: String): String {
        val canon = canonicalUrl(url)
        return if (canon.isEmpty()) "" else "url:$canon"
    }

    /** Shallow-scan rejection gate, same criteria as
     * the Python intake. senseWorkWords is the
     * listening/looking/watching note for crafts that
     * require experiencing the primary source. */
    fun depthProblems(
        craft: String, evidenceTiers: List<String>,
        claimsTraced: Boolean, mechanismWords: Int,
        application: String, contradictionsChecked: Boolean,
        allDated: Boolean, senseWorkWords: Int
    ): List<String> {
        val problems = mutableListOf<String>()
        val evidence = evidenceTiers.filter { weight(it) > 0 }
        if (evidence.size < MIN_SOURCES)
            problems += "shallow: ${evidence.size} " +
                "evidence sources, need at least " +
                "$MIN_SOURCES (snippets do not count)"
        val tiers = evidence.map { it.lowercase() }.toSet()
        if (tiers.size < MIN_TIERS)
            problems += "shallow: sources from one " +
                "tier only — cross-check across tiers"
        if (tiers.none { it == "official" || it == "primary" })
            problems += "shallow: no official or " +
                "primary source — secondhand alone " +
                "is hearsay"
        if (!claimsTraced)
            problems += "a claim has no evidence " +
                "source behind it"
        if (mechanismWords < 8)
            problems += "no mechanism: state how and " +
                "why it works in your own words"
        if (application.isBlank())
            problems += "no application: name what " +
                "this changes in the current work"
        if (!contradictionsChecked)
            problems += "contradictions not checked"
        if (!allDated)
            problems += "an evidence source is undated"
        if (craft.lowercase() in
            setOf("music", "art", "visuals", "video") &&
            senseWorkWords < 6)
            problems += "shallow for $craft: no " +
                "listening/looking/watching recorded " +
                "on a primary source"
        return problems
    }
}
