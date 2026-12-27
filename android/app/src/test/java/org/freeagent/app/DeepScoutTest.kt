package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DeepScoutTest {

    @Test fun needNeedsWorkAttached() {
        val problems = DeepScout.needProblems(
            "music", "drums", "")
        assertTrue(problems.any { "work" in it })
        assertTrue(problems.any { "thin" in it })
        assertTrue(DeepScout.needProblems(
            "music",
            "how talking-drum bends cue dancers",
            "market-scene groove").isEmpty())
    }

    @Test fun accountRiskingRoutesRefused() {
        assertFalse(DeepScout.routeAllowed(
            "Apify actor with my login"))
        assertFalse(DeepScout.routeAllowed(
            "logged-in scraping of the timeline"))
        assertTrue(DeepScout.routeAllowed(
            DeepScout.X_SAFE_ROUTES[0]))
    }

    @Test fun campaignLinksDedupeToOneKey() {
        assertEquals(
            DeepScout.dedupeKey(
                "https://www.example.org/glaze" +
                    "?utm_source=feed&id=7#top"),
            DeepScout.dedupeKey(
                "http://example.org/glaze/?id=7" +
                    "&fbclid=xyz"))
    }

    @Test fun shallowScanRejectedDeepScanPasses() {
        val shallow = DeepScout.depthProblems(
            "music",
            listOf("secondhand", "secondhand",
                "secondhand"),
            claimsTraced = true, mechanismWords = 20,
            application = "thin the groove",
            contradictionsChecked = true,
            allDated = true, senseWorkWords = 0)
        assertTrue(shallow.any { "hearsay" in it })
        assertTrue(shallow.any { "listening" in it ||
            "primary source" in it })
        val deep = DeepScout.depthProblems(
            "music",
            listOf("official", "primary", "secondhand"),
            claimsTraced = true, mechanismWords = 20,
            application = "thin the groove",
            contradictionsChecked = true,
            allDated = true, senseWorkWords = 12)
        assertTrue(deep.isEmpty())
    }
}
