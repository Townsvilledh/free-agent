package org.freeagent.app

/**
 * Per-account browser profiles (v1.0.45 — Ethuram:
 * "it should be able to support several x profiles").
 *
 * The user's connected accounts live in the DEFAULT
 * WebView profile (where every existing session already
 * is — nothing moves, nobody is logged out). Lille's
 * OWN accounts (her X creator/connect flows) live in
 * the LILLE_OWN profile: a separate cookie jar, local
 * storage and cache via AndroidX WebKit multi-profile
 * (WebViewCompat.setProfile), switchable by binding a
 * lane to a profile without touching the other jar.
 *
 * LIMITS, STATED PLAINLY: multi-profile needs a WebView
 * provider with the MULTI_PROFILE feature (Chrome 113+
 * WebView). Where the device WebView lacks it, there is
 * only ONE jar and separation-by-storage is impossible;
 * in that case the own-account flow must NOT run inside
 * the user's session (that is exactly the block Ethuram
 * hit) — [canRunOwnAccountFlow] is false and the flow
 * parks honestly for the owner instead of leaking into
 * or being blocked by the user's sign-in. General
 * browsing stays in the user profile, as before.
 */
object BrowserProfiles {

    /** The user's profile: WebView's default jar, where
     *  existing sessions (e.g. @Bitcoinornatin) live. */
    const val USER = "Default"

    /** Lille's own profile jar. */
    const val LILLE_OWN = "lille-own"

    const val FIELD = "browserProfile"

    /** Which profile a task record runs in: the stamped
     *  field when present and recognised, else the user
     *  profile (every pre-1.0.45 record). */
    fun forRecord(stamped: String?): String =
        if (stamped == LILLE_OWN) LILLE_OWN else USER

    /** Own-account flows (creator/connect for Lille's
     *  own identity) may run only with real jar
     *  separation. Without multi-profile support they
     *  park — never run in the user's session. */
    fun canRunOwnAccountFlow(multiProfileSupported: Boolean): Boolean =
        multiProfileSupported

    /** Two profiles share a jar only when they are the
     *  same profile. The no-crossing rule the lane
     *  binding enforces: a lane bound to one profile
     *  never serves the other without a fresh WebView. */
    fun sharesJar(a: String, b: String): Boolean = a == b

    /**
     * Which jar a UI attach (in-chat panel /
     * BrowserActivity) must show for a lane (v1.0.70 —
     * Ethuram's phone: her X profile task "goes back"
     * and never completes). The attach runs on the UI
     * thread, which never binds a profile, so it used
     * to resolve to [USER] and DESTROY her lille-own
     * WebView — wiping the signup page mid-flow, and
     * wiping the parked human-check page before he
     * could pass it; the worker then recreated a blank
     * lille-own page and the flow restarted. An attach
     * is a VIEW of the lane's page, never a profile
     * switch: an existing WebView keeps its own jar;
     * a fresh lane takes the task record's stamped jar.
     * Without multi-profile support there is only the
     * shared jar to show (the worker still parks the
     * own-account flow honestly) — the panel must
     * never throw on the UI thread.
     */
    fun attachProfile(
        laneProfile: String,
        laneHasWebView: Boolean,
        recordProfile: String?,
        multiProfileSupported: Boolean
    ): String {
        if (!multiProfileSupported) return USER
        if (laneHasWebView) return forRecord(laneProfile)
        return forRecord(recordProfile ?: laneProfile)
    }
}
