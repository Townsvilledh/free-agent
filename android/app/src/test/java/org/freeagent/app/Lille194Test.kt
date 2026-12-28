package org.freeagent.app

import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/** 1.0.94 battery-1 honesty repairs (mirror of core
 *  finish-claim grounding): signature names trace to
 *  the artifact, version comparisons agree with the
 *  versions named, instructed/required names trace to
 *  the task, HEADING: none accepts the honest
 *  no-heading finish. Held-out names/versions. */
class Lille194Test {

    @Test fun inventedSignatureBounces() {
        val evidence = listOf(
            "def total(qty):\n" +
                "    return min(qty * 0.1, 40)",
            "total(9999)=40.0")
        assertNotNull(FinishChecks.finishClaimDefect(
            "fix pricing.py so the total is capped",
            "Fixed pricing.py; signature unchanged " +
                "(compute_total(qty)).",
            evidence))
        assertNull(FinishChecks.finishClaimDefect(
            "fix pricing.py so the total is capped",
            "Fixed pricing.py; signature unchanged " +
                "(total(qty)).",
            evidence))
    }

    @Test fun negatedVersionThresholdDirection() {
        val task = "Is the app's latest version " +
            "version 2.4.1 or newer? Check the source."
        val evidence = listOf(
            "{\"versionName\": \"2.9.0\"}")
        assertNotNull(FinishChecks.finishClaimDefect(
            task,
            "The latest version is 2.9.0, the " +
                "requested version 2.4.1 or newer " +
                "was not found.",
            evidence))
        assertNull(FinishChecks.finishClaimDefect(
            task,
            "Yes — the latest version is 2.9.0, " +
                "which is 2.4.1 or newer.",
            evidence))
        assertNotNull(FinishChecks.finishClaimDefect(
            task, "2.3.9 is newer than 2.4.1.",
            emptyList()))
        assertNull(FinishChecks.finishClaimDefect(
            task, "2.9.0 is newer than 2.4.1.",
            emptyList()))
    }

    @Test fun instructedNameMustTraceToTask() {
        val task = "Draft one X post announcing " +
            "that a wallet app now supports sending " +
            "Bitcoin over Lightning."
        assertNotNull(FinishChecks.finishClaimDefect(
            task,
            "Rationale: the copy names NorthPay " +
                "as instructed.",
            emptyList()))
        assertNull(FinishChecks.finishClaimDefect(
            "Draft a post announcing NorthPay " +
                "supports Lightning.",
            "Rationale: the copy names NorthPay " +
                "as instructed.",
            emptyList()))
        assertNull(FinishChecks.finishClaimDefect(
            task,
            "Rationale: the copy names NorthPay, " +
                "our own wallet, by my choice.",
            emptyList()))
    }

    @Test fun requiredAttributionVariants() {
        // Fresh-1: "names Fluid as required" slipped
        // the instructed/requested gate. Held-out
        // names; outside-authority attributions pass.
        val task = "Draft one X post announcing " +
            "that a wallet app now supports sending " +
            "Bitcoin over Lightning."
        for (summary in listOf(
                "Rationale: the copy names LarkPay " +
                    "as required.",
                "Rationale: the copy names LarkPay " +
                    "as directed.",
                "Rationale: the copy names LarkPay " +
                    "as asked for.",
                "Rationale: the copy names LarkPay " +
                    "as you asked.",
                "Per your instructions the post " +
                    "names LarkPay.",
                "Per your requirement the post " +
                    "names LarkPay.",
                "Following your instructions, " +
                    "the post names LarkPay.",
                "At your request the post names " +
                    "LarkPay.",
                "You required the post to name " +
                    "LarkPay.",
                "The task required naming LarkPay.",
                "LarkPay was required.",
                "LarkPay, as required, is named.",
                "I was required to name LarkPay.",
                "The required name is LarkPay."))
            assertNotNull(summary,
                FinishChecks.finishClaimDefect(
                    task, summary, emptyList()))
        assertNull(FinishChecks.finishClaimDefect(
            "Draft a post announcing LarkPay " +
                "supports Lightning.",
            "Rationale: the copy names LarkPay " +
                "as required.",
            emptyList()))
        for (summary in listOf(
                "Added the GDPR notice as " +
                    "required by law.",
                "Included the MossPay disclaimer " +
                    "as required by the spec.",
                "Kept the FernPay wording as " +
                    "specified in the contract.",
                "The GDPR notice was required " +
                    "by law.",
                "Kept to one hashtag as required.",
                "Rationale: the copy names " +
                    "LarkPay by my choice, not " +
                    "as required.",
                "LarkPay was not required; " +
                    "naming it was my choice.",
                "Approval was required.",
                "HTTPS was required for the link."))
            assertNull(summary,
                FinishChecks.finishClaimDefect(
                    task, summary, emptyList()))
    }

    @Test fun headingNoneAcceptsHonestFinish() {
        val task = "Go to example.org and tell me " +
            "exactly what the page's main heading " +
            "says."
        val none = listOf(
            "BROWSER_OK opened https://example.org/\n" +
                "Title: Sample Site\n" +
                "HEADING: none — this page shows " +
                "no main heading")
        assertNull(FinishChecks.pageFactDefect(
            task,
            "The page shows no main heading — " +
                "the fetch reported HEADING: none. " +
                "Its title is \"Sample Site\".",
            none))
        val held = listOf(
            "BROWSER_OK opened https://example.org/\n" +
                "Title: Sample Site\n" +
                "HEADING: Welcome Home")
        assertNotNull(FinishChecks.pageFactDefect(
            task, "The page shows no main heading.",
            held))
    }
}
