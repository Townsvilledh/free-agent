package org.freeagent.app

import android.content.Context
import java.security.MessageDigest
import java.util.UUID

/**
 * Anonymous install counter (1.0.75).
 *
 * On first open Lille generates a random install ID,
 * stores it only in app-private storage, and sends only
 * its SHA-256 hash plus the app version with the update
 * check. No name, no Fluid username, no device
 * identifiers, nothing reversible from the hash. The
 * counter records first/last seen per hash so installs
 * can be counted honestly; downloads stay a separate
 * vanity number. Opt-out in Settings -> Privacy stops
 * the hash being sent (the update check then goes to
 * the plain hub file). AGPL-3.0-or-later.
 */
object InstallCounter {

    const val PREFS = "lille_install_counter"
    const val KEY_ID = "installId"
    const val KEY_OPT_OUT = "optOut"
    const val COUNTER_VERSION_URL =
        "https://lille-counter.kanugideontownsville" +
            ".workers.dev/version.json"

    /** SHA-256 hex of the install ID. The ID itself
     *  never leaves the phone. */
    fun hashOf(installId: String): String =
        MessageDigest.getInstance("SHA-256")
            .digest(installId.toByteArray(Charsets.UTF_8))
            .joinToString("") { "%02x".format(it) }

    /** The exact update-check URL. Hash + version only;
     *  opt-out (or no ID) sends nothing identifying —
     *  the plain hub version file. */
    fun checkUrl(
        installId: String?,
        versionName: String,
        optOut: Boolean
    ): String {
        if (optOut || installId.isNullOrBlank()) {
            return UpdateCheck.VERSION_URL
        }
        return COUNTER_VERSION_URL +
            "?h=" + hashOf(installId) +
            "&v=" + versionName
    }

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(
            PREFS, Context.MODE_PRIVATE)

    fun isOptedOut(context: Context): Boolean =
        prefs(context).getBoolean(KEY_OPT_OUT, false)

    fun setOptOut(context: Context, optOut: Boolean) {
        prefs(context).edit()
            .putBoolean(KEY_OPT_OUT, optOut).apply()
    }

    /** First open generates the random ID; later opens
     *  reuse it. Stored only in app-private prefs. */
    fun installId(context: Context): String {
        val store = prefs(context)
        val existing = store.getString(KEY_ID, null)
        if (!existing.isNullOrBlank()) return existing
        val fresh = UUID.randomUUID().toString()
        store.edit().putString(KEY_ID, fresh).apply()
        return fresh
    }

    fun checkUrlFor(context: Context): String =
        checkUrl(
            if (isOptedOut(context)) null
            else installId(context),
            BuildConfig.VERSION_NAME,
            isOptedOut(context)
        )

    const val SETTINGS_TEXT =
        "Count this install anonymously. Lille sends " +
            "only a one-way hash of a random ID made on " +
            "this phone, plus the app version, with the " +
            "update check — no name, no Fluid username, " +
            "no device identifiers. Turn this off and " +
            "nothing is sent."
}
