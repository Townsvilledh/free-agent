package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * v1.0.19 battery round 6, classes 1–5 (device mirror):
 * cross-step degenerate repetition escalates even with
 * tool calls interspersed, a verify-shaped task with
 * zero fetch attempts is steered mid-run, consistency
 * is judged per amount (not first-number-vs-any-number)
 * with a bounce that names both values, and a call to
 * a tool not on the allowlist re-asserts the allowed
 * tool list. The shapes replayed are round 6's failure
 * SHAPES (a line repeated across replies; a completion
 * statement repeating one line; a capped fee stated per
 * amount; a hallucinated tool name), never the battery's
 * tasks or their expected outputs. Class 6 (research
 * sweep thin) has no device sweep — core-only. Class 7
 * (study) is host-side CLI only. Class 8 (route
 * starvation) is a standing condition, not a build fix.
 */
class Lille119Test {

    // ---------- class 1: cross-step degenerate repetition ----------

    private val filesBLine =
        "I can't get the files. Please try again."

    private val codeALine =
        "I have the code to run the self-test. Now I need to " +
            "write the script to `median.py`. Please write the " +
            "script now."

    @Test
    fun replyUnitsSplitSentences() {
        assertEquals(
            listOf(
                "i can't get the files.",
                "please try again."
            ),
            FinishChecks.replyUnits(filesBLine)
        )
        // Short acknowledgements never count as units.
        assertEquals(
            emptyList<String>(),
            FinishChecks.replyUnits("Done. OK.")
        )
    }

    @Test
    fun repeatedUnitNeedsThreeOccurrences() {
        assertNull(
            FinishChecks.repeatedUnit(
                "I have the code. Now write it. " +
                    "I have the code. Now write it."
            )
        )
        val hit = FinishChecks.repeatedUnit(
            "I have the code. Now write it. " +
                "I have the code. Now write it. " +
                "I have the code. Now write it."
        )
        assertNotNull(hit)
        assertEquals("i have the code.", hit!!.first)
        assertEquals(3, hit.second)
    }

    @Test
    fun countNoCallUnitsAccumulatesAcrossReplies() {
        // Round 6's files-b, verbatim in shape: the same
        // line returns once per reply, never three times
        // inside one reply — the run-wide counter must
        // still reach the threshold on the third reply.
        // (Each reply carries a different short lead, so
        // only the shared line can reach the threshold.)
        val counts = mutableMapOf<String, Int>()
        assertNull(
            FinishChecks.countNoCallUnits(
                counts, "First attempt. I can't get the files.")
        )
        assertNull(
            FinishChecks.countNoCallUnits(
                counts, "Second attempt. I can't get the files.")
        )
        val hit = FinishChecks.countNoCallUnits(
            counts, "Third attempt. I can't get the files.")
        assertNotNull(hit)
        assertEquals("i can't get the files.", hit!!.first)
        assertEquals(3, hit.second)
    }

    @Test
    fun replyCarriesResultGuard() {
        assertTrue(
            FinishChecks.replyCarriesResult(
                "The prices are in sweep-report.md.",
                listOf("sweep-report.md"))
        )
        assertTrue(
            FinishChecks.replyCarriesResult(
                "The date is Friday, 14 January 2027.",
                emptyList())
        )
        assertTrue(
            FinishChecks.replyCarriesResult(
                "The total is 112.49.", emptyList())
        )
        assertFalse(
            FinishChecks.replyCarriesResult(
                filesBLine, emptyList())
        )
        assertFalse(
            FinishChecks.replyCarriesResult(
                "Context or requested output too long.",
                emptyList())
        )
    }

    @Test
    fun degenerateSummaryRepeatingOneLineIsCaught() {
        // Round 6's code-a, verbatim in shape: median.py
        // is written, then the completion statement is
        // one line repeated three times in a single reply.
        // The deterministic close must refuse it.
        val big = "$codeALine $codeALine $codeALine"
        val reason = FinishChecks.degenerateReason(
            big,
            claimedOutputs = listOf("median.py"),
            producedOutputs = listOf("median.py"),
            producedContents = mapOf("median.py" to "def median"),
            observations = listOf(
                "Tool result (write_note): wrote median.py"),
            steerTexts = emptyList(),
            taskText = "Write a Python script median.py that " +
                "reads numbers from numbers.txt and prints " +
                "the median."
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("repeats the same line"))
    }

    @Test
    fun degenerateSummaryFromRunWideRepetitionIsCaught() {
        // Round 6's files-b, verbatim in shape: the
        // summary is one line, but that line came back
        // three times across the run's no-call replies.
        val reason = FinishChecks.degenerateReason(
            filesBLine,
            claimedOutputs = emptyList(),
            producedOutputs = emptyList(),
            producedContents = emptyMap(),
            observations = listOf(
                "Tool result (read_note): Atlas kickoff " +
                    "Monday 7 December 2026."),
            steerTexts = emptyList(),
            taskText = "Combine the three notes note1.txt, " +
                "note2.txt and note3.txt into one summary " +
                "file, keeping every fact.",
            noCallUnitCounts =
                mapOf("i can't get the files." to 3)
        )
        assertNotNull(reason)
        assertTrue(reason!!.contains("repeats the same line"))
    }

    @Test
    fun repeatedCompletionStatementNamingItsFileStands() {
        // The guard: a repeated line that NAMES the file
        // this run produced is a completion statement,
        // not narration — the deterministic close must
        // land it.
        assertNull(
            FinishChecks.degenerateReason(
                "The prices are in sweep-report.md.",
                claimedOutputs = listOf("sweep-report.md"),
                producedOutputs = listOf("sweep-report.md"),
                producedContents =
                    mapOf("sweep-report.md" to "# sweep"),
                observations = emptyList(),
                steerTexts = emptyList(),
                taskText = "What is the price of Bitcoin in USD " +
                    "right now? Check more than one source and " +
                    "tell me both numbers.",
                noCallUnitCounts = mapOf(
                    "the prices are in sweep-report.md." to 4)
            )
        )
    }

    // ---------- class 2: verify steer on zero-fetch stall ----------

    @Test
    fun zeroFetchStallNeedsThreeSteps() {
        assertFalse(
            FinishChecks.zeroFetchStall(emptyList(), 5))
        assertTrue(
            FinishChecks.zeroFetchStall(emptyList(), 6))
    }

    @Test
    fun zeroFetchStallStandsAfterAFetch() {
        assertFalse(
            FinishChecks.zeroFetchStall(
                listOf(
                    "Tool result (browser_open): BROWSER_OK " +
                        "opened https://raw.githubusercontent.com/" +
                        "Townsvilledh/free-agent/apk/version.json"
                ),
                7
            )
        )
    }

    @Test
    fun deniedBrowserOpenIsNotAFetch() {
        // A sentinel denial is an authorisation answer,
        // not a fetch attempt — the run still stalled
        // with zero fetches.
        assertTrue(
            FinishChecks.zeroFetchStall(
                listOf(
                    "Tool result (browser_open): error: " +
                        "SENTINEL — domain 'lille.app' is not " +
                        "in this task's browser allowlist"
                ),
                7
            )
        )
    }

    // ---------- classes 3 + 4: per-amount consistency ----------

    private val cappedFeeSummary =
        "Fee calculation for a 0.5% swap fee capped at \$2: " +
            "On \$30, the fee is \$0.15. On \$300, the fee is " +
            "\$1.50. On \$3,000, the calculated fee is \$15, " +
            "which is capped at the maximum of \$2."
    private val cappedFeeWorking =
        "The fee calculation is confirmed: 0.5% of \$30 is " +
            "\$0.15, 0.5% of \$300 is \$1.50, and 0.5% of " +
            "\$3,000 is \$15, which is capped at the maximum " +
            "fee of \$2."

    @Test
    fun cappedFeeFinishLands() {
        // Round 6's numbers-a, verbatim in shape: the
        // finish states the fee per amount, with the
        // $3,000 fee capped at $2. The old checker
        // bounced it, comparing the $30 fee against the
        // cap across amounts; per-amount comparison
        // must let it land.
        assertNull(
            FinishChecks.numberContradiction(
                cappedFeeSummary, listOf(cappedFeeWorking))
        )
    }

    @Test
    fun genuineContradictionBounceNamesBothValues() {
        // The bounce must name the actual values per part
        // — both segments quoted, each with its answer —
        // so she can rephrase instead of repeating the
        // identical finish.
        val summary = "Calculated swap fees based on 0.5% " +
            "fee with \$2 cap:\n" +
            "- On \$30: fee = max(0.5% * 30, 2) = " +
            "max(0.15, 2) = \$2 (capped)\n" +
            "- On \$300: fee = max(0.5% * 300, 2) = " +
            "max(1.5, 2) = \$2 (capped)\n" +
            "Note: For \$30 and \$300, the 0.5% fee is " +
            "below \$2, so the actual fee would be \$0.15 " +
            "and \$1.5 respectively."
        val hit = FinishChecks.numberContradiction(
            summary, emptyList())
        assertNotNull(hit)
        assertTrue(hit!!.contains("(answer 2)"))
        assertTrue(hit.contains("(answer 1.5)"))
        assertTrue(hit.contains("max(0.5% * 30, 2)"))
        assertTrue(hit.contains("the actual fee would be"))
    }

    // ---------- class 5: unknown-tool hallucination ----------

    @Test
    fun unknownToolRepairNamesTheToolList() {
        // Round 6's verify-a, verbatim in shape: the model
        // called a hallucinated tool (`LFM`). The denial
        // must re-assert the allowed tool list and invite
        // a repair into a real tool.
        val repair = TaskTools.unknownToolRepair("LFM")
        assertTrue(repair.contains("No such tool exists"))
        assertTrue(repair.contains("LFM"))
        assertTrue(repair.contains("browser_open"))
        assertTrue(repair.contains("Re-emit"))
        assertTrue(repair.contains("finish"))
    }

    @Test
    fun unknownToolRepairListsRealToolsOnly() {
        val repair = TaskTools.unknownToolRepair("LFM")
        assertFalse(repair.contains("LFM,"))
        for (name in listOf(
            "write_note", "read_note", "browser_open",
            "web_search", "finish"
        )) {
            assertTrue(repair.contains(name))
        }
    }
}
