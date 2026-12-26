package org.freeagent.app

/**
 * HER OWN FACTS (v1.0.14) — the canonical sources for
 * Lille's own product, recorded once and carried in her
 * state sheet and her task prompts.
 *
 * Born of the 1.0.13 head-to-head battery (verify-a /
 * verify-b): asked to check her own app's latest version
 * and the Fluid names registry, she invented hosts
 * (lille.dev/download, fluidnames.com) and never fetched
 * a real source. The addresses existed in the app all
 * along — UpdateCheck's version.json URL, FluidGate's
 * registry sources — but they were plumbing, not facts
 * in her context. This object is the fact record; the
 * core mirror is free_agent/selffacts.py and the two
 * must not drift.
 *
 * Pure constants + string composition; pinned by
 * Lille114Test.
 *
 * 1.0.20 (2026-12-05): distribution moved off GitHub —
 * the account flag took Pages and raw links down, so
 * the version file and the APK now live on the
 * Cloudflare hub and Google Drive. The names-registry
 * URLs are untouched by the move.
 */
object SelfFacts {

    const val REPO = "Townsvilledh/free-agent"
    const val REPO_URL = "https://github.com/Townsvilledh/free-agent"
    const val APK_VERSION_URL =
        "https://bitcoin-or-nothing.pages.dev/lille/version.json"
    const val APK_DOWNLOAD_URL =
        "https://drive.google.com/uc?id=1lvCDpL2BblBep5X61dJHV_Hk-9YWfrBJ&export=download"
    const val LANDING_URL =
        "https://bitcoin-or-nothing.pages.dev/"
    const val NAMES_REGISTRY_URL =
        "https://fluidwallet.dpdns.org/names.json"

    /** The one line the state sheet carries: her own
     *  sources as recorded facts, with the standing
     *  instruction — use these, never invent an address
     *  for your own product. */
    fun sheetLine(): String =
        "Your own canonical sources — recorded facts; use " +
            "these and never invent an address for your own " +
            "product: your latest released version is at " +
            APK_VERSION_URL + "; the app itself at " +
            APK_DOWNLOAD_URL + "; the Fluid names registry " +
            "at " + NAMES_REGISTRY_URL + "; your code at " +
            REPO_URL + "."

    /** The compact form for task system prompts. */
    fun promptLine(): String =
        "Facts about your own product (recorded, canonical): " +
            "your latest version is published at " +
            APK_VERSION_URL + "; the Fluid names registry " +
            "is " + NAMES_REGISTRY_URL + "; your code lives " +
            "at " + REPO_URL + ". Use these sources for " +
            "questions about your own product — never invent " +
            "an address for it. Transcript: RecyclerView " +
            "recycled rows, only visible bubbles attach, " +
            "near-bottom scroll honesty; no database/storage " +
            "class named — never invent one. Supporter " +
            "basket (Ethuram 2026-12-15): unlimited " +
            "backers, any amount; 20% to Ethuram as " +
            "founder upkeep/support, sent to his wallet; " +
            "80% held in basket stablecoins as capital " +
            "for Lubrica/licensing/float, replenished by " +
            "fees; refundable/withdrawable any time: " +
            "1-35% immediate, >35-50% after 3 days, " +
            ">50-100% after 7 days."

    // ---- v1.0.17 (battery round 4, classes 3 + 4):
    // the device mirror of the core's selffacts
    // mentions_own_product / CANONICAL_HOSTS. A job about
    // her own product authorises its canonical hosts in
    // the browser allowlist (TaskTools.domainsFor) and
    // owes a live fetch of one of them before a verify
    // finish can land (FinishChecks.verifyFetchMissing).
    // The needles are the core's, word for word — the
    // two records must not drift.

    /** Live mirrors of the names registry — the same
     *  sources FluidGate validates on the device
     *  (FluidGate.REGISTRY_SOURCES is the home of this
     *  list; these constants exist so the host set below
     *  can be derived without an import cycle in tests). */
    const val NAMES_REGISTRY_MIRROR_CLOUDFLARE_PAGES =
        "https://fluid-wallet.pages.dev/names.json"
    const val NAMES_REGISTRY_MIRROR_GITHUB_RAW =
        "https://raw.githubusercontent.com/Townsvilledh/fluid-wallet/gh-pages/names.json"
    const val NAMES_REGISTRY_MIRROR_JSDELIVR =
        "https://cdn.jsdelivr.net/gh/Townsvilledh/fluid-wallet@gh-pages/names.json"

    private val OWN_PRODUCT_NEEDLES = listOf(
        "lille", "your app", "her app", "the app's",
        "names registry", "fluid names", "fluid wallet",
        "your code", "your repo", "your download",
        "your version"
    )

    /** True when the job's words talk about HER OWN
     *  product — her app/version/download, her code, or
     *  the Fluid names registry she logs in against. */
    fun mentionsOwnProduct(text: String): Boolean {
        val low = text.lowercase()
        return OWN_PRODUCT_NEEDLES.any { it in low }
    }

    private fun hostOf(url: String): String =
        url.substringAfter("://").substringBefore("/").lowercase()

    /** The hosts of her canonical sources — the
     *  version.json host, the repo host, the landing host
     *  and the registry hosts (canonical + mirrors) —
     *  derived from the recorded URLs above, never typed
     *  twice. Sorted, deduplicated. */
    fun canonicalHosts(): List<String> = listOf(
        APK_VERSION_URL, APK_DOWNLOAD_URL, REPO_URL,
        LANDING_URL, NAMES_REGISTRY_URL,
        NAMES_REGISTRY_MIRROR_CLOUDFLARE_PAGES,
        NAMES_REGISTRY_MIRROR_GITHUB_RAW,
        NAMES_REGISTRY_MIRROR_JSDELIVR
    ).map { hostOf(it) }.distinct().sorted()

    /** The canonical source URLs themselves, in
     *  priority order — the fetch check matches on
     *  these, not just their hosts: opening the wrong
     *  repo under the right host is not a canonical
     *  fetch (round 5 verify-a). */
    fun canonicalUrls(): List<String> = listOf(
        APK_VERSION_URL, APK_DOWNLOAD_URL,
        NAMES_REGISTRY_URL, REPO_URL, LANDING_URL,
        NAMES_REGISTRY_MIRROR_CLOUDFLARE_PAGES,
        NAMES_REGISTRY_MIRROR_GITHUB_RAW,
        NAMES_REGISTRY_MIRROR_JSDELIVR
    ).distinct()

    /** The one canonical URL a verify-shaped task
     *  should fetch, from the task's own words: the
     *  names registry for a names/registry question,
     *  version.json for a version/download question,
     *  null when the task names neither. */
    fun canonicalUrlFor(text: String): String? {
        val low = text.lowercase()
        if ("names" in low || "registry" in low) {
            return NAMES_REGISTRY_URL
        }
        if ("version" in low || "download" in low) {
            return APK_VERSION_URL
        }
        return null
    }
}
