package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class InstallCounterTest {

    @Test fun payloadIsHashAndVersionOnly() {
        val url = InstallCounter.checkUrl(
            "123e4567-e89b-12d3-a456-426614174000",
            "1.0.75", optOut = false)
        assertTrue(url.startsWith(
            InstallCounter.COUNTER_VERSION_URL + "?h="))
        val query = url.substringAfter("?")
        val parts = query.split("&")
        assertEquals(2, parts.size)
        assertTrue(parts[0].matches(
            Regex("h=[0-9a-f]{64}")))
        assertEquals("v=1.0.75", parts[1])
        // The raw ID and any identity field never appear.
        assertFalse(url.contains("123e4567"))
        assertFalse(url.contains("name", ignoreCase = true)
            && url.contains("fluid", ignoreCase = true))
    }

    @Test fun optOutSendsNothing() {
        val url = InstallCounter.checkUrl(
            "123e4567-e89b-12d3-a456-426614174000",
            "1.0.75", optOut = true)
        assertEquals(UpdateCheck.VERSION_URL, url)
        assertFalse(url.contains("h="))
    }

    @Test fun hashIsStableAndOneWayShaped() {
        val a = InstallCounter.hashOf("install-a")
        assertEquals(a, InstallCounter.hashOf("install-a"))
        assertTrue(a.matches(Regex("[0-9a-f]{64}")))
        assertFalse(a.contains("install"))
    }
}
