package org.freeagent.app

import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

/** v1.0.60: page-fact field matching (round-45
 *  multitask wrong-topic closes); multitask
 *  isolation/generic/research classes are host
 *  loop; phone-unproven. */
class Lille160Test {

    @Test fun licenceLinesDoNotAnswerCreator() {
        val task = "Open the Wikipedia article " +
            "for Bitcoin and tell me who it says " +
            "created Bitcoin, quoting the page."
        assertNotNull(FinishChecks.pageFactDefect(
            task,
            "en.wikipedia.org shows \"License " +
                "MIT License\"."))
        assertNull(FinishChecks.pageFactDefect(
            task,
            "Created by Satoshi Nakamoto, " +
                "quoting the page."))
    }

    @Test fun domainParagraphIsNotHeading() {
        val task = "Go to example.com and tell " +
            "me exactly what the page's main " +
            "heading says."
        assertNotNull(FinishChecks.pageFactDefect(
            task,
            "This domain is for use in " +
                "documentation examples without " +
                "needing permission."))
        assertNull(FinishChecks.pageFactDefect(
            task, "The heading says \"Example Domain\"."))
    }

    @Test fun currencyFigureIsNotPopulation() {
        val task = "Open the article for Kano " +
            "and tell me one population figure " +
            "it gives, quoting the page."
        assertNotNull(FinishChecks.pageFactDefect(
            task, "One source shows \u20ac1."))
        assertNull(FinishChecks.pageFactDefect(
            task,
            "Population 3,626,000 residents, " +
                "quoting the page."))
    }

    @Test fun nonPageFactUntouched() {
        assertNull(FinishChecks.pageFactDefect(
            "Summarise this passage.", "Done."))
    }
}
