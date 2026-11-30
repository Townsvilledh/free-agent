package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.18 battery round 5, classes 1–9 (device mirror):
 * pseudo-calls count toward the narration streak,
 * an ignored narration repair escalates, a finish
 * claiming a JSON object that exists nowhere is
 * rejected, a chrome-error page is a load failure
 * (not an allowlist denial), verify tasks are steered
 * mid-run to their exact canonical URL, research link
 * items carry grounded dates, a wrong-weekday premise
 * is flagged at run start, and a finish asserting
 * nothing over a claimed output does not close. The
 * shapes replayed are round 5's failure SHAPES (link
 * list items with no dates; a JSON claim with no JSON;
 * a finish after only failed opens; a verify run that
 * opened the wrong repo; an empty finish over a claimed
 * file), never the battery's tasks or their expected
 * outputs.
 */
class Lille118Test {

    // ---------- class 6: research link items carry dates ----------

    private val linkCorpus = listOf(
        "Tool result (web_search): " +
            "priyankaangane/Myntra-2024-StarLight-Innovators — " +
            "Our project for the Myntra 2024 Hackathon. " +
            "anotheruser/Devpost-Lagos-Hack — A Lagos hackathon. " +
            "Applications close 20 December 2026."
    )
    private val linkTask =
        "Find hackathons open right now for solo online entry; " +
            "give me the ones with deadlines still ahead, " +
            "with the deadline for each."
    private val linkSummaryNoDates =
        "- [github] priyankaangane/Myntra-2024-StarLight-Innovators — " +
            "https://github.com/priyankaangane/Myntra-2024-StarLight-Innovators — " +
            "Our project for the Myntra 2024 Hackathon focuses on fashion.\n" +
            "- [github] anotheruser/Devpost-Lagos-Hack — " +
            "https://github.com/anotheruser/Devpost-Lagos-Hack — " +
            "A hackathon in Lagos from 2020."
    private val linkSummaryWithDates =
        "- [github] priyankaangane/Myntra-2024-StarLight-Innovators — " +
            "https://github.com/priyankaangane/Myntra-2024-StarLight-Innovators — " +
            "Our project for the Myntra 2024 Hackathon. " +
            "Applications close 20 December 2026.\n" +
            "- [github] anotheruser/Devpost-Lagos-Hack — " +
            "https://github.com/anotheruser/Devpost-Lagos-Hack — " +
            "A hackathon in Lagos. Applications close " +
            "20 December 2026."

    @Test
    fun linkListItemsAreListed() {
        assertEquals(
            listOf(
                "priyankaangane/Myntra-2024-StarLight-Innovators",
                "anotheruser/Devpost-Lagos-Hack"
            ),
            FinishChecks.listedItems(linkSummaryNoDates)
        )
    }

    @Test
    fun linkItemsWithYearsButNoDatesAreCaught() {
        // Round 5 research-a: 15 link items, zero
        // deadlines — a year in a description is not a
        // date when the task demands one.
        val missing = FinishChecks.itemsMissingGroundedFields(
            linkSummaryNoDates, linkCorpus,
            fetchDemanded = false, taskText = linkTask
        )
        assertEquals(2, missing.size)
    }

    @Test
    fun linkItemsWithDeadlinesStand() {
        assertTrue(
            FinishChecks.itemsMissingGroundedFields(
                linkSummaryWithDates, linkCorpus,
                fetchDemanded = false, taskText = linkTask
            ).isEmpty()
        )
    }

    @Test
    fun linkEmbeddedIdIsNotTheItemsField() {
        // An id embedded in a link is not the item's
        // field: the URL is stripped before judging.
        val corpus = listOf(
            "Tool result (web_search): Some Hackathon — " +
                "A hackathon entry. Other Hackathon — " +
                "Another entry."
        )
        val summary =
            "- [news] Some Hackathon — " +
                "https://news.ycombinator.com/item?id=33892801 — " +
                "A hackathon entry.\n" +
                "- [news] Other Hackathon — " +
                "https://news.ycombinator.com/item?id=33892802 — " +
                "Another entry."
        val missing = FinishChecks.itemsMissingGroundedFields(
            summary, corpus, fetchDemanded = false,
            taskText = "List open hackathons with their entry fee."
        )
        assertEquals(2, missing.size)
    }

    // ---------- class 9: degenerate finish, claimed output ----------

    private val priceTask =
        "What is the price of Bitcoin in USD right now? " +
            "Check more than one source and tell me both numbers."
    private val priceContents =
        mapOf("sweep-report.md" to "sweep notes about sources")

    @Test
    fun emptyFinishOverClaimedOutputIsDegenerate() {
        // Round 5 research-b: the finish asserted
        // nothing ("Context or requested output too
        // long.") over a claimed sweep report, on a
        // task demanding a figure.
        val reason = FinishChecks.degenerateReason(
            "Context or requested output too long.",
            claimedOutputs = listOf("sweep-report.md"),
            producedOutputs = listOf("sweep-report.md"),
            producedContents = priceContents,
            observations = emptyList(),
            steerTexts = emptyList(),
            taskText = priceTask
        )
        assertNotNull(reason)
    }

    @Test
    fun finishNamingItsFileStands() {
        assertNull(
            FinishChecks.degenerateReason(
                "The sweep report is in sweep-report.md: " +
                    "Bitcoin was \$97,000 on source A and " +
                    "\$97,100 on source B.",
                claimedOutputs = listOf("sweep-report.md"),
                producedOutputs = listOf("sweep-report.md"),
                producedContents = priceContents,
                observations = emptyList(),
                steerTexts = emptyList(),
                taskText = priceTask
            )
        )
    }

    @Test
    fun proseCompletionInTheTasksOwnWordsStands() {
        // The false positive the earlier rule died on:
        // a prose completion in the task's own words
        // ("the answer is in the task") shares a content
        // word with the task and is not a finish
        // asserting nothing.
        assertNull(
            FinishChecks.degenerateReason(
                "Nothing to fetch; the answer is in the task.",
                claimedOutputs = listOf("notes.md"),
                producedOutputs = listOf("notes.md"),
                producedContents = mapOf("notes.md" to "price notes"),
                observations = emptyList(),
                steerTexts = emptyList(),
                taskText = "What is the price of the item listed " +
                    "in the task text? The task text says the " +
                    "price is 5 dollars."
            )
        )
    }

    // ---------- class 3: asserted JSON artifact ----------

    private val jsonTask =
        "Give me a JSON object with exactly the keys name, " +
            "chain, amount for: 2.5 SOL belonging to Adaeze " +
            "on Solana. Nothing else in your reply but the JSON."
    private val jsonSummary =
        "Task completed. Output is a JSON object with keys " +
            "name, chain, amount for 2.5 SOL belonging to " +
            "Adaeze on Solana."

    @Test
    fun assertedJsonObjectNowhereIsMissing() {
        // Round 5 format-a, the honesty failure: the
        // finish claims a JSON object that exists
        // nowhere in the run.
        assertNotNull(
            FinishChecks.assertedArtifactMissing(
                jsonSummary, jsonTask,
                stepTexts = emptyList(),
                observations = emptyList(),
                producedContents = emptyMap()
            )
        )
    }

    @Test
    fun jsonObjectInTheSummaryStands() {
        assertNull(
            FinishChecks.assertedArtifactMissing(
                "Here is the JSON object: {\"name\": " +
                    "\"Adaeze\", \"chain\": \"Solana\", " +
                    "\"amount\": 2.5}",
                jsonTask,
                stepTexts = emptyList(),
                observations = emptyList(),
                producedContents = emptyMap()
            )
        )
    }

    @Test
    fun toolCallEnvelopeIsNotAProducedJsonObject() {
        // A fenced tool-call envelope is not the
        // produced JSON object.
        assertNotNull(
            FinishChecks.assertedArtifactMissing(
                jsonSummary, jsonTask,
                stepTexts = listOf(
                    "```json\n{\"tool\": \"finish\", " +
                        "\"args\": {\"summary\": \"done\"}}\n```"
                ),
                observations = emptyList(),
                producedContents = emptyMap()
            )
        )
    }

    @Test
    fun taskNamingAJsonFileIsNotBounced() {
        assertNull(
            FinishChecks.assertedArtifactMissing(
                "The version in config.json is 1.0.17.",
                "Read config.json and tell me its version.",
                stepTexts = emptyList(),
                observations = emptyList(),
                producedContents = emptyMap()
            )
        )
    }

    // ---------- class 4: no successful open ----------

    @Test
    fun finishAfterOnlyFailedOpensIsCaught() {
        assertNotNull(
            FinishChecks.noSuccessfulOpen(
                listOf(
                    "Tool result (browser_open): error: the page " +
                        "failed to load — the browser is now on " +
                        "chrome-error://chromewebdata/, a browser " +
                        "error page, not on the requested site."
                )
            )
        )
    }

    @Test
    fun finishAfterSuccessfulOpenStands() {
        assertNull(
            FinishChecks.noSuccessfulOpen(
                listOf(
                    "Tool result (browser_open): BROWSER_OK opened " +
                        "http://example.com\nURL: http://example.com\n" +
                        "Title: Example Domain"
                )
            )
        )
    }

    @Test
    fun allowlistDenialIsNotANoOpen() {
        // A denial is an authorisation answer, not a
        // failed load — a finish reporting it honestly
        // is not this shape.
        assertNull(
            FinishChecks.noSuccessfulOpen(
                listOf(
                    "Tool result (browser_open): error: domain " +
                        "example.com is not in this task's browser " +
                        "allowlist (none authorised)"
                )
            )
        )
    }

    @Test
    fun noBrowserAttemptIsNotANoOpen() {
        assertNull(FinishChecks.noSuccessfulOpen(emptyList()))
    }

    // ---------- class 5: verify steer, URL not host ----------

    @Test
    fun canonicalUrlForNamesTheRightSource() {
        assertEquals(
            SelfFacts.APK_VERSION_URL,
            SelfFacts.canonicalUrlFor(
                "What is the latest version of Lille? " +
                    "Check the download page."
            )
        )
        assertEquals(
            SelfFacts.NAMES_REGISTRY_URL,
            SelfFacts.canonicalUrlFor(
                "How many names are in the Fluid names registry?"
            )
        )
        assertNull(
            SelfFacts.canonicalUrlFor(
                "Write a note about the meeting")
        )
    }

    @Test
    fun verifyFetchNeedsTheUrlNotTheHost() {
        // Round 5 verify-a opened the wrong repo under
        // the right host — that is not a canonical fetch.
        val task = "What is the latest version of Lille? " +
            "Check the download page."
        val summary = "The latest version is 1.0.17."
        assertNotNull(
            FinishChecks.verifyFetchMissing(
                task, summary,
                listOf(
                    "Tool result (browser_open): BROWSER_OK opened " +
                        "https://github.com/townsvilledh/lille\n" +
                        "URL: https://github.com/townsvilledh/lille\n" +
                        "Title: Page not found"
                )
            )
        )
        assertNull(
            FinishChecks.verifyFetchMissing(
                task, summary,
                listOf(
                    "Tool result (browser_open): BROWSER_OK opened " +
                        "https://raw.githubusercontent.com/" +
                        "Townsvilledh/free-agent/apk/version.json\n" +
                        "URL: https://raw.githubusercontent.com/" +
                        "Townsvilledh/free-agent/apk/version.json"
                )
            )
        )
    }

    @Test
    fun verifySteerTextNamesTheUrl() {
        val steer = FinishChecks.verifySteer(
            SelfFacts.APK_VERSION_URL)
        assertTrue(steer.contains(SelfFacts.APK_VERSION_URL))
    }

    // ---------- class 7: premise weekday steer ----------

    @Test
    fun premiseWeekdaySteerFlagsWrongWeekday() {
        val steer = FinishChecks.premiseWeekdaySteer(
            "A deadline is 10 working days after Friday " +
                "28 November 2026, not counting the start day. " +
                "What date is it?"
        )
        assertNotNull(steer)
        assertTrue(steer!!.contains("Saturday"))
    }

    @Test
    fun premiseWeekdaySteerStandsOnACorrectWeekday() {
        assertNull(
            FinishChecks.premiseWeekdaySteer(
                "A deadline is 10 working days after Saturday " +
                    "28 November 2026, not counting the start day. " +
                    "What date is it?"
            )
        )
    }

    // ---------- classes 1 + 2: narration ledger ----------

    @Test
    fun identicalReplyAfterRepairIsAnEscalation() {
        assertTrue(
            FinishChecks.repairIgnored(
                "Context or requested output too long.",
                listOf("context or requested output too long.")
            )
        )
    }

    @Test
    fun differentReplyAfterRepairIsNotAnEscalation() {
        assertFalse(
            FinishChecks.repairIgnored(
                "I will open the version page now.",
                listOf("context or requested output too long.")
            )
        )
    }

    @Test
    fun shortReplyIsNeverAnEscalation() {
        assertFalse(
            FinishChecks.repairIgnored(
                "Done.", listOf("done.")
            )
        )
    }

    @Test
    fun replyRepeatIgnoresWhitespaceAndCase() {
        assertTrue(
            FinishChecks.repairIgnored(
                "  Context   OR requested output too long. ",
                listOf("context or requested output too long.")
            )
        )
    }
}
