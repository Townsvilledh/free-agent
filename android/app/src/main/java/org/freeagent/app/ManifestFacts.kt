package org.freeagent.app

/** MANIFEST / PLAY PROTECT FACTS (v1.0.53) — canonical
 *  description mirroring free_agent/manifestfacts.py
 *  and the guard-test allowlist. Install verdict is
 *  only ever the phone's; never guaranteed. */
object ManifestFacts {
    fun description(): String =
        "Manifest: WhatsAppNotificationService " +
        "(notification listener) is declared " +
        "android:enabled=false — disabled by " +
        "default, enabled only when the user taps " +
        "Grant in Settings (PackageManager), then " +
        "Android notification-access settings open. " +
        "Sensitive declarations kept with rationale: " +
        "READ/WRITE_CALENDAR (device calendar " +
        "tools, runtime-granted), RECORD_AUDIO " +
        "(voice notes, runtime at first hold), " +
        "POST_NOTIFICATIONS (task/approval " +
        "notifications), " +
        "BIND_NOTIFICATION_LISTENER_SERVICE " +
        "(WhatsApp reply-only assist, disabled by " +
        "default). No accessibility, SMS, contacts, " +
        "call log, device admin, overlay, " +
        "install-packages, query-all-packages, " +
        "camera, location or battery-optimisation " +
        "exemption is declared; a guard test fails " +
        "CI on any new sensitive declaration. Play " +
        "Protect acceptance cannot be guaranteed " +
        "from here — the verdict is only the " +
        "user's phone install attempt."
}
