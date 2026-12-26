package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** v1.0.45: update-check reliability + X profiles. */
class Lille145Test {

    private val t0 = 1_000_000_000L
    private val v145 = UpdateCheck.RemoteVersion(68, "1.0.45")

    @Test
    fun failedCheckRetriesNextOpenNoSilence() {
        // Success long ago, failure just now: due again.
        assertTrue(UpdateCheck.shouldCheck(
            t0, t0 + UpdateCheck.THROTTLE_MS,
            t0 + UpdateCheck.THROTTLE_MS + 1))
        // Failure after a recent success: still due.
        assertTrue(UpdateCheck.shouldCheck(t0, t0 + 10, t0 + 20))
    }

    @Test
    fun successThrottlesAndManualForces() {
        assertFalse(UpdateCheck.shouldCheck(t0, 0L, t0 + 1000))
        assertTrue(UpdateCheck.shouldCheck(
            t0, 0L, t0 + UpdateCheck.THROTTLE_MS))
        assertTrue(UpdateCheck.shouldCheck(
            t0, 0L, t0 + 1000, force = true))
    }

    @Test
    fun stagedNewerVersionSurfaces() {
        // Probe shape: staged version.json newer than
        // installed (67 -> 68) is an available update,
        // bannered and notified once.
        val parsed = UpdateCheck.parse(
            """{"versionCode":68,"versionName":"1.0.45",""" +
                """"apkUrl":"https://example.invalid/a.apk"}""")
        assertEquals(68, parsed!!.versionCode)
        assertTrue(UpdateCheck.isUpdateAvailable(67, parsed))
        assertTrue(UpdateCheck.shouldShowBanner(67, 0, parsed))
        assertTrue(UpdateCheck.shouldNotify(67, 0, parsed))
        assertFalse(UpdateCheck.shouldNotify(67, 68, parsed))
    }

    @Test
    fun manualResultNeverClaimsLatestOnFailure() {
        assertTrue(UpdateCheck.manualResultText(
            "1.0.44", null, fetchOk = false)
            .contains("Couldn't check"))
        assertTrue(UpdateCheck.manualResultText(
            "1.0.45", null, fetchOk = true)
            .contains("latest"))
        assertTrue(UpdateCheck.manualResultText(
            "1.0.44", v145, fetchOk = true)
            .contains("1.0.45"))
    }

    @Test
    fun profilesDoNotCross() {
        assertEquals(BrowserProfiles.LILLE_OWN,
            BrowserProfiles.forRecord("lille-own"))
        assertEquals(BrowserProfiles.USER,
            BrowserProfiles.forRecord(null))
        assertEquals(BrowserProfiles.USER,
            BrowserProfiles.forRecord("anything-else"))
        assertFalse(BrowserProfiles.sharesJar(
            BrowserProfiles.USER, BrowserProfiles.LILLE_OWN))
        assertTrue(BrowserProfiles.sharesJar(
            BrowserProfiles.LILLE_OWN,
            BrowserProfiles.LILLE_OWN))
    }

    @Test
    fun ownFlowParksWithoutMultiProfile() {
        assertFalse(BrowserProfiles.canRunOwnAccountFlow(false))
        assertTrue(BrowserProfiles.canRunOwnAccountFlow(true))
    }
}
