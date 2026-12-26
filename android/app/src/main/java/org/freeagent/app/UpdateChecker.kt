package org.freeagent.app

import android.content.Context
import android.content.SharedPreferences
import android.os.Handler
import android.os.Looper
import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit

/**
 * In-app update check — the glue (v0.12.1). Owns the
 * stamps (last check, dismissed version, notified
 * version) in a small prefs file and the one fetch;
 * every decision is UpdateCheck's pure logic.
 *
 * Called from MainActivity on open (banner callback),
 * ProactiveWorker's periodic pass (notification) and
 * Settings' manual "Check for updates" (forced).
 * v1.0.45 reliability fix: the throttle stamp is the
 * last SUCCESSFUL check only. Before, the stamp was
 * written before the fetch, so a single failed fetch
 * (dead network, hub hiccup) silenced every check for
 * 6 hours and a known update never re-bannered on a
 * throttled open (the callback got null). Now a failed
 * attempt is due again on the next open, a known
 * update is persisted and re-surfaced on every open
 * until dismissed/installed, and the notification
 * still fires once per version.
 */
object UpdateChecker {

    private const val PREFS = "lille_update_check"
    private const val KEY_LAST_CHECK = "lastCheckMs"
    private const val KEY_LAST_FAILURE = "lastFailureMs"
    private const val KEY_KNOWN_CODE = "knownCode"
    private const val KEY_KNOWN_NAME = "knownName"
    private const val KEY_KNOWN_URL = "knownApkUrl"
    private const val KEY_DISMISSED = "dismissedCode"
    private const val KEY_NOTIFIED = "lastNotifiedCode"

    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()
    private val mainHandler = Handler(Looper.getMainLooper())

    private fun prefs(context: Context): SharedPreferences =
        context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun dismissedCode(context: Context): Int =
        prefs(context).getInt(KEY_DISMISSED, 0)

    /** The banner's Later button: this version stops
     *  being bannered; the next one will show again. */
    fun dismiss(context: Context, versionCode: Int) {
        prefs(context).edit().putInt(KEY_DISMISSED, versionCode).apply()
    }

    /** The last update a successful check found, kept
     *  across opens so the banner re-surfaces without a
     *  fresh fetch. Null when none is known or the known
     *  one is no longer newer than the installed build. */
    fun knownUpdate(context: Context): UpdateCheck.RemoteVersion? {
        val store = prefs(context)
        val code = store.getInt(KEY_KNOWN_CODE, 0)
        val name = store.getString(KEY_KNOWN_NAME, "") ?: ""
        if (code <= 0 || name.isBlank()) return null
        val remote = UpdateCheck.RemoteVersion(
            code, name,
            store.getString(KEY_KNOWN_URL, "")
                ?.takeIf { it.isNotBlank() }
        )
        return if (UpdateCheck.isUpdateAvailable(
                BuildConfig.VERSION_CODE, remote)
        ) remote else null
    }

    @Volatile
    private var inFlight = false

    /**
     * One check. [onResult] is delivered on the main
     * thread with the available update or null; when
     * [force] is false and the check is not due, the
     * persisted known update (if any) is delivered
     * instead of null, so the banner survives throttled
     * opens. [onFetchOutcome] (manual check) reports
     * whether the fetch itself succeeded, so Settings
     * never claims "up to date" on no information.
     */
    fun maybeCheck(
        context: Context,
        notify: Boolean,
        force: Boolean = false,
        onFetchOutcome: ((Boolean) -> Unit)? = null,
        onResult: ((UpdateCheck.RemoteVersion?) -> Unit)? = null
    ) {
        val appContext = context.applicationContext
        val store = prefs(appContext)
        val now = System.currentTimeMillis()
        val due = UpdateCheck.shouldCheck(
            store.getLong(KEY_LAST_CHECK, 0L),
            store.getLong(KEY_LAST_FAILURE, 0L),
            now, force
        )
        if (!due || inFlight) {
            val known = knownUpdate(appContext)
            mainHandler.post {
                onFetchOutcome?.invoke(true)
                onResult?.invoke(known)
            }
            return
        }
        inFlight = true
        Thread {
            val remote = fetchRemote(appContext)
            inFlight = false
            val fetchOk = remote != null
            if (fetchOk) {
                store.edit()
                    .putLong(KEY_LAST_CHECK, now)
                    .putInt(KEY_KNOWN_CODE, remote!!.versionCode)
                    .putString(KEY_KNOWN_NAME, remote.versionName)
                    .putString(KEY_KNOWN_URL, remote.apkUrl ?: "")
                    .apply()
            } else {
                // Failure earns NO throttle: due again on
                // the next open / worker pass.
                store.edit().putLong(KEY_LAST_FAILURE, now).apply()
            }
            val available = if (
                UpdateCheck.isUpdateAvailable(BuildConfig.VERSION_CODE, remote)
            ) {
                remote
            } else {
                knownUpdate(appContext)
            }
            if (available != null && notify) {
                val lastNotified = store.getInt(KEY_NOTIFIED, 0)
                if (UpdateCheck.shouldNotify(
                        BuildConfig.VERSION_CODE, lastNotified, available
                    )
                ) {
                    UpdateNotify.notifyUpdate(appContext, available)
                    store.edit()
                        .putInt(KEY_NOTIFIED, available.versionCode)
                        .apply()
                }
            }
            mainHandler.post {
                onFetchOutcome?.invoke(fetchOk)
                onResult?.invoke(available)
            }
        }.start()
    }

    private fun fetchRemote(
        context: Context
    ): UpdateCheck.RemoteVersion? {
        // Anonymous install counter (1.0.75): hash +
        // version ride the update check unless opted
        // out; counter failure falls back to the plain
        // hub file so updates never depend on counting.
        val counted = fetchUrl(
            InstallCounter.checkUrlFor(context))
        if (counted != null) return counted
        return fetchUrl(UpdateCheck.VERSION_URL)
    }

    private fun fetchUrl(
        url: String
    ): UpdateCheck.RemoteVersion? {
        return try {
            val request = Request.Builder().url(url).build()
            client.newCall(request).execute().use { response ->
                if (response.code != 200) {
                    null
                } else {
                    UpdateCheck.parse(response.body?.string() ?: "")
                }
            }
        } catch (e: Exception) {
            null
        }
    }
}
