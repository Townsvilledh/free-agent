package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pins for the Android resume deliverable audit,
 * mirroring tests/test_resume_deliverable_audit.py case
 * for case: required-section parsing, exact gap naming,
 * demanded-deliverable detection, the unchanged-file
 * gap, and the deterministic-close candidate. Fixtures
 * use the same novel harbour names as the core suite so
 * the two lanes judge identical shapes identically.
 */
class ResumeAuditTest {

    private val task =
        "Research the harbour and save your findings to " +
            "harbour-brief.txt with sections on mooring " +
            "fees, winter storage and ferry times, with " +
            "sources for each. Then finish."

    private val complete = """
        # Harbour brief

        ## Mooring fees
        Mooring fees are charged by boat length at the harbour
        office, and the notice board lists the seasonal bands.
        Evidence: the harbour notice board listing.

        ## Winter storage
        Winter storage ashore is booked through the yard office
        and spaces fill before the first frost each year.
        Evidence: the yard office notice.

        ## Ferry times
        Ferry times could not be verified from the sources
        reached; the timetable board was not shown. Unverified.
        """.trimIndent()

    private val missingFerry = """
        # Harbour brief

        ## Mooring fees
        Mooring fees are charged by boat length at the harbour
        office, and the notice board lists the seasonal bands.
        Evidence: the harbour notice board listing.

        ## Winter storage
        Winter storage ashore is booked through the yard office
        and spaces fill before the first frost each year.
        Evidence: the yard office notice.
        """.trimIndent()

    private val plan = listOf(
        ResumeAudit.PlanItem(
            "Research mooring fees", ResumeAudit.PlanItem.OPEN
        ),
        ResumeAudit.PlanItem(
            "Research winter storage", ResumeAudit.PlanItem.OPEN
        ),
        ResumeAudit.PlanItem(
            "Research ferry times", ResumeAudit.PlanItem.OPEN
        ),
        ResumeAudit.PlanItem(
            "Write harbour-brief.txt", ResumeAudit.PlanItem.OPEN
        )
    )

    private fun audit(
        body: String?,
        planItems: List<ResumeAudit.PlanItem> = plan,
        taskText: String = task
    ): ResumeAudit.Audit = ResumeAudit.audit(
        taskText, planItems,
        mapOf("harbour-brief.txt" to body),
        evidence = listOf("harbour-brief.txt")
    )

    // ---- required sections ----

    @Test
    fun titledListSections() {
        val (names, count) = ResumeAudit.requiredSections(
            "Write orchard.md with sections titled " +
                "Pruning, Grafting and Harvest storage."
        )
        assertEquals(
            listOf("Pruning", "Grafting", "Harvest storage"),
            names
        )
        assertNull(count)
    }

    @Test
    fun countWordSections() {
        val (names, count) = ResumeAudit.requiredSections(
            "Compile the digest into digest.md in four " +
                "sections."
        )
        assertEquals(emptyList<String>(), names)
        assertEquals(4, count)
    }

    @Test
    fun bulletListSections() {
        val (names, _) = ResumeAudit.requiredSections(
            "Write trail-notes.md covering these sections:\n" +
                "- River crossings\n- Shelter stops\n" +
                "- Water sources\nThen finish."
        )
        assertEquals(
            listOf(
                "River crossings", "Shelter stops",
                "Water sources"
            ),
            names
        )
    }

    @Test
    fun noSectionsStated() {
        val (names, count) = ResumeAudit.requiredSections(
            "Write a short note to note.md about the trip."
        )
        assertEquals(emptyList<String>(), names)
        assertNull(count)
    }

    @Test
    fun harbourTaskSections() {
        // The instruction tail ("with sources for each")
        // names no section.
        val (names, _) = ResumeAudit.requiredSections(task)
        assertEquals(
            listOf(
                "mooring fees", "winter storage", "ferry times"
            ),
            names
        )
    }

    // ---- audit gaps ----

    @Test
    fun completeDeliverableHasNoGaps() {
        val out = audit(complete)
        assertEquals(emptyList<String>(), out.gaps)
        assertEquals(
            plan.map { it.text }.sorted(),
            out.evidencedPlan.sorted()
        )
        assertEquals(
            listOf(
                "mooring fees", "winter storage", "ferry times"
            ),
            out.sections
        )
    }

    @Test
    fun missingSectionNamedExactly() {
        val out = audit(missingFerry)
        assertTrue(
            out.gaps.toString(),
            out.gaps.any {
                "required section 'ferry times' is missing" in it
            }
        )
    }

    @Test
    fun sectionWithoutEvidenceIsAGap() {
        val body = complete.replace(
            "Evidence: the yard office notice.",
            "The yard office handles every booking."
        )
        val out = audit(body)
        assertTrue(
            out.gaps.toString(),
            out.gaps.any {
                "winter storage" in it &&
                    "no source/evidence marker" in it
            }
        )
    }

    @Test
    fun thinSectionBodyIsAGap() {
        val body = complete.replace(
            "Winter storage ashore is booked through the " +
                "yard office\nand spaces fill before the " +
                "first frost each year.\nEvidence: the " +
                "yard office notice.",
            "Ask the yard."
        )
        val out = audit(body)
        assertTrue(
            out.gaps.toString(),
            out.gaps.any {
                "winter storage" in it &&
                    "no substantive body" in it
            }
        )
    }

    @Test
    fun placeholderIsAGap() {
        val body = complete.replace(
            "Evidence: the yard office notice.",
            "TODO: fill this in later."
        )
        val out = audit(body)
        assertTrue(
            out.gaps.toString(),
            out.gaps.any { "placeholder" in it }
        )
    }

    @Test
    fun unevidencedPlanItemIsAGap() {
        val out = audit(
            complete,
            planItems = plan + ResumeAudit.PlanItem(
                "Book the crane lift", ResumeAudit.PlanItem.OPEN
            )
        )
        assertTrue(
            out.gaps.toString(),
            out.gaps.any { "Book the crane lift" in it }
        )
    }

    @Test
    fun doneWithoutArtifactIsAGap() {
        val out = audit(
            complete,
            planItems = listOf(
                ResumeAudit.PlanItem(
                    "Write tide-table.md",
                    ResumeAudit.PlanItem.DONE
                )
            )
        )
        assertTrue(
            out.gaps.toString(),
            out.gaps.any {
                "tide-table.md" in it && "not produced" in it
            }
        )
    }

    @Test
    fun missingFileIsAGap() {
        val out = ResumeAudit.audit(
            task, emptyList(),
            mapOf<String, String?>("harbour-brief.txt" to null),
            evidence = emptyList()
        )
        assertTrue(out.gaps.any { "does not exist" in it })
    }

    @Test
    fun sectionCountShortfallIsAGap() {
        val countTask =
            "Compile the orchard digest into orchard.md " +
                "in three sections."
        val body = "# Orchard\n\n## Pruning\nPrune in " +
            "late winter before the buds swell open.\n\n" +
            "## Grafting\nGraft scion wood while the " +
            "rootstock still sleeps soundly.\n"
        val out = ResumeAudit.audit(
            countTask, emptyList(),
            mapOf("orchard.md" to body),
            evidence = listOf("orchard.md")
        )
        assertTrue(
            out.gaps.toString(),
            out.gaps.any {
                "requires 3 sections" in it && "carries 2" in it
            }
        )
    }

    @Test
    fun thinDeliverableIsAGap() {
        val out = audit("Harbour brief. Fees apply.")
        assertTrue(
            out.gaps.toString(),
            out.gaps.any { "too thin" in it }
        )
    }

    @Test
    fun droppedAndFinishItemsAreEvidenced() {
        val out = audit(
            complete,
            planItems = listOf(
                ResumeAudit.PlanItem(
                    "Book the crane lift",
                    ResumeAudit.PlanItem.DROPPED
                ),
                ResumeAudit.PlanItem(
                    "Finish and report back",
                    ResumeAudit.PlanItem.OPEN
                )
            )
        )
        assertEquals(emptyList<String>(), out.gaps)
    }

    @Test
    fun nestedSubsectionEvidenceCounts() {
        // Evidence under a nested subsection belongs to
        // the required section it sits under.
        val body = complete.replace(
            "Evidence: the yard office notice.",
            "### Yard notice\nEvidence: the yard office " +
                "notice, photographed on the board."
        )
        val out = audit(body)
        assertEquals(emptyList<String>(), out.gaps)
    }

    // ---- demanded deliverables ----

    @Test
    fun inputFileIsNotDemandedOutput() {
        assertEquals(
            listOf("summary.md"),
            ResumeAudit.demandedDeliverables(
                "Write a summary of field-notes.md in " +
                    "summary.md",
                emptyList(), emptyList()
            )
        )
    }

    @Test
    fun noDemandedFileNoAudit() {
        assertEquals(
            emptyList<String>(),
            ResumeAudit.demandedDeliverables(
                "What is the capital of Norway?",
                emptyList(), emptyList()
            )
        )
    }

    @Test
    fun producedNamedFileIsDemanded() {
        // A file this run produced that the task names is
        // demanded whatever the phrasing; code/JSON files
        // are never judged here.
        assertEquals(
            listOf("notes/harbour-brief.txt"),
            ResumeAudit.demandedDeliverables(
                "Check harbour-brief.txt and data.json",
                emptyList(),
                listOf("notes/harbour-brief.txt", "data.json")
            )
        )
    }

    @Test
    fun planItemOutputIsDemanded() {
        assertEquals(
            listOf("tide-table.md"),
            ResumeAudit.demandedDeliverables(
                "Research the harbour",
                listOf(
                    ResumeAudit.PlanItem(
                        "Write tide-table.md",
                        ResumeAudit.PlanItem.OPEN
                    )
                ),
                emptyList()
            )
        )
    }

    // ---- unchanged pre-existing file ----

    @Test
    fun unchangedFileIsNotTheWork() {
        val out = ResumeAudit.auditDemanded(
            task, plan,
            demanded = listOf("harbour-brief.txt"),
            texts = mapOf("harbour-brief.txt" to complete),
            unchanged = listOf("harbour-brief.txt"),
            evidence = listOf("harbour-brief.txt")
        )
        assertTrue(
            out.gaps.toString(),
            out.gaps.any {
                "unchanged from the run-start snapshot" in it
            }
        )
        // The unchanged gap replaces the does-not-exist
        // gap, and the pre-existing content evidences no
        // research plan item.
        assertFalse(
            out.gaps.any { "does not exist" in it }
        )
        assertTrue(
            out.gaps.toString(),
            out.gaps.any { "Research mooring fees" in it }
        )
        assertNull(ResumeAudit.candidate(out))
    }

    // ---- deterministic-close candidate ----

    @Test
    fun candidateClosesOnTheDeliverableItself() {
        val out = audit(complete)
        val cand = ResumeAudit.candidate(out)
        assertTrue(cand != null)
        assertTrue("Mooring fees" in cand!!.first)
        assertTrue("Unverified" in cand.first)
        assertEquals(listOf("harbour-brief.txt"), cand.second)
    }

    @Test
    fun candidateRefusedWhileGapStands() {
        assertNull(ResumeAudit.candidate(audit(missingFerry)))
    }

    @Test
    fun multiFileCandidateNamesSections() {
        val out = ResumeAudit.audit(
            "Write alpha.md and beta.md",
            emptyList(),
            mapOf(
                "alpha.md" to complete,
                "beta.md" to complete
            ),
            evidence = listOf("alpha.md", "beta.md")
        )
        assertEquals(emptyList<String>(), out.gaps)
        val cand = ResumeAudit.candidate(out)!!
        assertTrue("Delivered alpha.md" in cand.first)
        assertTrue("Mooring fees" in cand.first)
        assertEquals(
            listOf("alpha.md", "beta.md"), cand.second
        )
    }

    // ---- steers + record shaping ----

    @Test
    fun gapSteerNamesOnlyTheGaps() {
        val out = audit(missingFerry)
        val steer = ResumeAudit.gapSteer(out.gaps)
        assertTrue("ferry times" in steer)
        assertTrue("Fill ONLY these gap(s)" in steer)
        assertTrue("do not re-browse" in steer)
        val bounce = ResumeAudit.finishBounce(out.gaps)
        assertTrue("ferry times" in bounce)
        assertTrue("Fill ONLY these gap(s)" in bounce)
    }

    @Test
    fun stampAndMarkEvidencedDone() {
        val record = JSONObject()
        val subgoals = JSONArray()
        for (item in plan) {
            subgoals.put(
                JSONObject().put("text", item.text)
                    .put("status", item.status)
            )
        }
        record.put(
            ResumeAudit.PLAN_STATE_FIELD,
            JSONObject().put("subgoals", subgoals)
        )
        val out = audit(complete)
        ResumeAudit.stamp(record, out)
        assertTrue(record.optBoolean(ResumeAudit.FIELD))
        assertEquals(
            emptyList<String>(), ResumeAudit.gapsOf(record)
        )
        val marked = ResumeAudit.markEvidencedDone(
            record, out.evidencedPlan
        )
        assertEquals(plan.size, marked.size)
        fun statuses(): List<String> {
            val arr = record
                .getJSONObject(ResumeAudit.PLAN_STATE_FIELD)
                .getJSONArray("subgoals")
            return List(arr.length()) {
                arr.getJSONObject(it).optString("status")
            }
        }
        assertTrue(
            statuses().all {
                it == ResumeAudit.PlanItem.DONE
            }
        )
        ResumeAudit.revertMarked(record, marked)
        assertTrue(
            statuses().all {
                it == ResumeAudit.PlanItem.OPEN
            }
        )
        ResumeAudit.clear(record)
        assertFalse(record.optBoolean(ResumeAudit.FIELD))
    }
}
