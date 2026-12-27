package org.freeagent.app

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 1.0.82 harness mirrors: annotation voids approval,
 *  budget stop names exhausted, money adapter gate,
 *  pack selected. */
class Lille182Test {
    @Test fun annotateApproveCycle() {
        var plan = Harness.makePlan(
            "Publish the ferry timetable",
            listOf("Collect sailings", "Check tides"))
        assertFalse(Harness.mayExecute(plan).first)
        plan = Harness.annotate(plan, 2,
            "Use the harbour office tide table")
        plan = Harness.approve(plan)
        assertTrue(Harness.mayExecute(plan).first)
        val edited = Harness.annotate(plan, 1,
            "Fridays only")
        assertEquals("draft", edited.status)
        assertFalse(Harness.mayExecute(edited).first)
        assertTrue("harbour office" in
            Harness.renderPlan(edited))
    }

    @Test fun budgetStopHonest() {
        val verdict = Harness.spend(
            Harness.Budget(maxSteps = 3,
                maxSeconds = 60),
            steps = 3, seconds = 61)
        assertFalse(verdict.canContinue)
        assertEquals(setOf("steps", "time"),
            verdict.exhausted.toSet())
        var plan = Harness.makePlan("Stocktake",
            listOf("Count", "Record"))
        plan = plan.copy(steps = plan.steps.map {
            if (it.id == 1) it.copy(status = "done")
            else it })
        val report = Harness.stopReport(plan, verdict)
        assertFalse(report.first)
        assertTrue("still open" in report.second)
    }

    @Test fun adapterGateAndPack() {
        val pay = Harness.makeAdapter("send_payment",
            mapOf("amount" to "int"), "money")
        assertTrue(Harness.validateCall(pay,
            mapOf("amount" to 5)).isNotEmpty())
        assertTrue(Harness.validateCall(pay,
            mapOf("amount" to 5),
            approved = true).isEmpty())
        val chosen = BuiltinSkills.select(
            "plan annotation, loop budget, " +
                "stop reason, harness")
        assertTrue(chosen.any {
            it.name == "harness-discipline" })
    }
}
