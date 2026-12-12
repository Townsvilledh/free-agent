package org.freeagent.app

import org.json.JSONObject

/**
 * In-app update check (v0.12.1) — the pure half.
 *
 * Lille is sideloaded (no store), so without this the
 * user hears about a new version only if someone tells
 * them. Distribution moved off GitHub in 1.0.20 (the
 * account flag of 2026-12-05 took Pages and raw links
 * down): version.json lives on the Cloudflare hub at
 * /lille/version.json, and the APK downloads from
 * Google Drive. The hub file carries {versionCode,
 * versionName, apkUrl} — apkUrl is the per-release
 * Drive link, refreshed at publish time; the app
 * compares the remote code against the installed
 * build and downloads from the release's own apkUrl,
 * falling back to the APK_URL constant below.
 *
 * - remote versionCode > installed → an update exists.
 * - Checks are throttled to once per 6 hours (the stamps
 *   live in the glue), however often the app opens.
 * - The notification fires ONCE per version, not once
 *   per check — a doorbell that rings daily for the same
 *   version is a doorbell people disable.
 * - The banner is dismissible per version; dismissing
 *   v17 says nothing about v18.
 *
 * A failed or malformed check is simply no update:
 * silence, never an error surface — the check is a
 * courtesy, not a dependency.
 */
object UpdateCheck {

    const val VERSION_URL =
        "https://bitcoin-or-nothing.pages.dev/lille/version.json"

    /** The one-tap install link — the fallback default
     *  (the 1.0.12 Drive file). A release's own apkUrl
     *  from version.json wins wherever one is known —
     *  see downloadUrl(). */
    const val APK_URL =
        "https://drive.google.com/uc?id=1lvCDpL2BblBep5X61dJHV_Hk-9YWfrBJ&export=download"

    const val THROTTLE_MS = 6L * 60L * 60L * 1000L

    data class RemoteVersion(
        val versionCode: Int,
        val versionName: String,
        val apkUrl: String? = null
    )

    /** Parse a version.json body. Null on anything that
     *  isn't exactly the expected shape — a captive-portal
     *  HTML page or a truncated fetch must read as "no
     *  information", never as a version. apkUrl is
     *  optional: an older hub file without it still
     *  parses, and the download falls back to APK_URL. */
    fun parse(body: String): RemoteVersion? {
        return try {
            val json = JSONObject(body)
            val code = json.optInt("versionCode", -1)
            val name = json.optString("versionName", "")
            if (code <= 0 || name.isBlank()) null
            else RemoteVersion(
                code, name,
                json.optString("apkUrl", "").takeIf { it.isNotBlank() }
            )
        } catch (e: Exception) {
            null
        }
    }

    /** The download URL for a remote version: the
     *  release's own apkUrl when version.json carried
     *  one, else the APK_URL fallback default. */
    fun downloadUrl(remote: RemoteVersion?): String =
        remote?.apkUrl ?: APK_URL

    fun isUpdateAvailable(installedCode: Int, remote: RemoteVersion?): Boolean =
        remote != null && remote.versionCode > installedCode

    /** The 6-hour throttle: a check is due when the last
     *  SUCCESSFUL one is at least THROTTLE_MS old.
     *  Never-checked (stamp 0) is always due. (v1.0.45:
     *  the stamp used to be written BEFORE the fetch, so
     *  one failed fetch silenced checks for 6 hours —
     *  Ethuram sat on 1.0.37 through the 1.0.42 publish
     *  with no notice. Only success earns the throttle.) */
    fun shouldCheck(lastSuccessMs: Long, nowMs: Long): Boolean =
        nowMs - lastSuccessMs >= THROTTLE_MS

    /** Full due decision (v1.0.45): a manual check always
     *  runs; a check whose last attempt FAILED is due
     *  again on the next open (no 6-hour silence after a
     *  dead network); otherwise the success throttle. */
    fun shouldCheck(
        lastSuccessMs: Long,
        lastFailureMs: Long,
        nowMs: Long,
        force: Boolean = false
    ): Boolean =
        force || lastFailureMs > lastSuccessMs ||
            shouldCheck(lastSuccessMs, nowMs)

    /** What a manual "Check for updates" reports: the
     *  update when one exists, an honest up-to-date line
     *  naming the installed version when the fetch
     *  succeeded and found nothing newer, and an honest
     *  could-not-check line when the fetch failed —
     *  never "up to date" on no information. */
    fun manualResultText(
        installedName: String,
        remote: RemoteVersion?,
        fetchOk: Boolean
    ): String = when {
        remote != null ->
            "Lille ${remote.versionName} is available — " +
                "tap again to download, or use the banner."
        fetchOk ->
            "You're on the latest version " +
                "(Lille $installedName)."
        else ->
            "Couldn't check just now — no answer from " +
                "the update page. Try again when you're " +
                "back online."
    }

    /** Notify once per version: only when this remote
     *  version is newer than both the installed build AND
     *  the newest version already notified about. */
    fun shouldNotify(
        installedCode: Int,
        lastNotifiedCode: Int,
        remote: RemoteVersion?
    ): Boolean =
        isUpdateAvailable(installedCode, remote) &&
            remote!!.versionCode > lastNotifiedCode

    /** Show the banner when an update exists and the user
     *  hasn't dismissed THIS version. */
    fun shouldShowBanner(
        installedCode: Int,
        dismissedCode: Int,
        remote: RemoteVersion?
    ): Boolean =
        isUpdateAvailable(installedCode, remote) &&
            remote!!.versionCode > dismissedCode

    fun bannerText(remote: RemoteVersion): String =
        "Lille ${remote.versionName} is out — tap to update. " +
            "It installs over this version; your chats, tasks and " +
            "keys stay put."

    fun notificationText(remote: RemoteVersion): String =
        "Lille ${remote.versionName} is ready. Tap to download — " +
            "it installs over your current version."
}
