package org.freeagent.app

import org.json.JSONArray
import org.json.JSONObject

/**
 * RESUME DELIVERABLE AUDIT — Android mirror of the core
 * loop's deterministic resume judgement
 * (free_agent/planstate.py resume_audit +
 * free_agent/loop.py _demanded_deliverables /
 * _resume_deliverable_audit / _resume_deliverable_candidate).
 *
 * Born of the false-completion probe resume timeout: the
 * demanded report stood written and honest, no pending
 * finish rode the checkpoint, and the resumed run browsed
 * past its own deliverable into the wall, repeatedly. A
 * resume now judges the demanded file from state before
 * any model call: required sections/evidence present and
 * plan items evidenced closes deterministically with no
 * re-browsing; standing gaps are named exactly and only
 * those are filled.
 *
 * Conservative by construction: anything the audit cannot
 * evidence is a named gap, never a silent pass — a false
 * gap costs one bounded repair, a false close is the
 * original false-completion sin. Gap strings match the
 * core's wording so a record reads the same on either
 * lane.
 *
 * Pure + org.json record shaping; the runner owns the
 * files, the messages and the state write. Pinned by
 * ResumeAuditTest, mirroring
 * tests/test_resume_deliverable_audit.py.
 */
object ResumeAudit {

    /** Record fields, mirroring the core checkpoint's
     *  resume_deliverable / resume_gaps /
     *  resume_audit_rejection state. */
    const val FIELD = "resumeDeliverable"
    const val GAPS_FIELD = "resumeGaps"
    const val REJECTION_FIELD = "resumeAuditRejection"
    const val BOUNCES_FIELD = "resumeBounces"
    const val STEERED_FOR_FIELD = "resumeGapSteeredFor"
    /** The record's plan-state field — the same field
     *  PLAN_STATE_FIELD names, spelled here
     *  so the audit stays a pure standalone mirror. */
    const val PLAN_STATE_FIELD = "planState"
    const val APPLIED_NOTE =
        "Finished from the demanded deliverable itself, " +
            "audited from state on resume — the finish " +
            "is a state write, not a model call."

    /** One recorded sub-goal, as the audit judges it.
     *  The runner maps TaskPlanning.Subgoal onto this so
     *  the audit stays a pure function of plain data,
     *  like planstate.py's dicts. */
    data class PlanItem(val text: String, val status: String) {
        companion object {
            const val OPEN = "open"
            const val DONE = "done"
            const val DROPPED = "dropped"
        }
    }

    /** The audit verdict: exact gap strings (zero gaps
     *  means the deliverable and the plan stand evidenced
     *  and a resume may close from state), the plan item
     *  texts the deliverable evidences, the required
     *  section names found, and the demanded files with
     *  the text judged for each (null = not standing as
     *  this run's work). */
    data class Audit(
        val gaps: List<String>,
        val evidencedPlan: List<String>,
        val sections: List<String>,
        val demanded: List<String> = emptyList(),
        val deliverables: Map<String, String?> = emptyMap()
    )

    // ---- shared token machinery (mirror of planstate.py;
    // TaskPlanning carries its own copy for same-work
    // matching — the audit needs the unfiltered forms) ----

    private val STOP = setOf(
        "the", "a", "an", "and", "or", "of", "to", "for",
        "in", "on", "with", "then", "this", "that", "it",
        "its", "is", "are", "be", "will", "should", "must",
        "by", "via", "per"
    )

    private val IRREGULAR = mapOf(
        "written" to "write", "wrote" to "write",
        "read" to "read", "reading" to "read",
        "built" to "build", "building" to "build",
        "sent" to "send", "sending" to "send",
        "made" to "make", "making" to "make",
        "done" to "do", "doing" to "do",
        "ran" to "run", "running" to "run",
        "got" to "get", "getting" to "get",
        "set" to "set", "setting" to "set"
    )

    private fun stem(word: String): String {
        IRREGULAR[word]?.let { return it }
        var w = word
        if (w.endsWith("y") && w.length >= 4) {
            w = w.dropLast(1) + "i"
        }
        for (suffix in listOf("ing", "edly", "ed", "es", "s")) {
            if (w.endsWith(suffix) &&
                w.length - suffix.length >= 3
            ) {
                var stemmed = w.dropLast(suffix.length)
                if (stemmed.length >= 2 &&
                    stemmed.last() ==
                    stemmed[stemmed.length - 2] &&
                    stemmed.last() !in "aeiou"
                ) {
                    stemmed = stemmed.dropLast(1)
                }
                return stemmed
            }
        }
        return w
    }

    private fun normalize(text: String?): List<String> =
        (text ?: "").lowercase()
            .replace(Regex("[^a-z0-9 ]+"), " ")
            .split(Regex("\\s+"))
            .filter { it.isNotEmpty() }

    private fun wordCount(text: String): Int =
        text.split(Regex("\\s+")).count { it.isNotEmpty() }

    // A file artifact named in a plan item: a filename
    // with a document/code/data extension. Bare words,
    // domains and version numbers are not artifacts.
    private val ARTIFACT_RE = Regex(
        "\\b([\\w][\\w.\\-]*\\.(?:md|markdown|txt|json|csv|tsv|" +
            "html?|pdf|py|kt|js|ts|xml|ya?ml|toml|docx?|xlsx?|" +
            "png|jpe?g|svg|zip|log))\\b",
        RegexOption.IGNORE_CASE
    )

    fun namedArtifacts(text: String): List<String> =
        ARTIFACT_RE.findAll(text).map { it.groupValues[1] }
            .toList()

    fun missingArtifacts(
        text: String, evidence: Collection<String>?
    ): List<String> {
        if (evidence == null) return emptyList()
        val have = evidence.flatMap {
            val rel = it.replace('\\', '/').trimEnd('/')
            if (rel.isEmpty()) {
                emptyList()
            } else {
                listOf(
                    rel.substringAfterLast('/').lowercase(),
                    rel.lowercase()
                )
            }
        }.toSet()
        return namedArtifacts(text)
            .filter { it.lowercase() !in have }
    }

    // ---- required sections (planstate.required_sections) ----

    private val COUNT_WORDS = mapOf(
        "one" to 1, "two" to 2, "three" to 3, "four" to 4,
        "five" to 5, "six" to 6, "seven" to 7, "eight" to 8,
        "nine" to 9, "ten" to 10, "eleven" to 11,
        "twelve" to 12
    )

    // A list item that is instruction tail, not a section
    // name: "sections on A, B and C, with sources for
    // each, then finish" — the tail clauses name no
    // section.
    private val SECTION_TAIL_RE = Regex(
        "^(with|including|each|then|and then|in|into|to|" +
            "for each|citing|sources?|evidence|citations?|" +
            "label\\w*|mark\\w*|finish\\w*|write|save|deliver)\\b",
        RegexOption.IGNORE_CASE
    )

    private fun cleanSectionName(raw: String): String {
        val stripChars = " \t\r\n\"'“”‘’`*_#"
        var name = raw.trim { it in stripChars }
        name = name.replace(
            Regex("^(?:\\d+[.)]|[-*•])\\s*"), ""
        )
        // Trailing instruction clauses ride the last
        // list item.
        name = name.split(
            Regex(
                "\\s+(?:with|including|citing|labelled|" +
                    "labeled|marked)\\s+",
                RegexOption.IGNORE_CASE
            )
        )[0]
        name = name.split(
            Regex("\\s+then\\s+", RegexOption.IGNORE_CASE)
        )[0]
        return name.trim { it in "$stripChars.,;:" }
    }

    /** Section names from a task list span, or empty
     *  when the span does not read as a short list of
     *  names (a long prose clause is not a section list
     *  — guessing section names from prose would
     *  manufacture gaps). */
    private fun sectionList(span: String): List<String> {
        val trimmed = span.trim()
        if (trimmed.isEmpty() || trimmed.length > 240) {
            return emptyList()
        }
        val quoted = Regex("[\"“]([^\"”]{1,60})[\"”]")
            .findAll(trimmed).map { it.groupValues[1] }
            .toList()
        val items = if (quoted.size >= 2) {
            quoted
        } else {
            trimmed.split(
                Regex(
                    "\\s*,\\s*|\\s*;\\s*|\\s+/\\s+|\\s+and\\s+"
                )
            )
        }
        val out = mutableListOf<String>()
        for (raw in items) {
            val name = cleanSectionName(raw)
            if (name.isEmpty() ||
                SECTION_TAIL_RE.containsMatchIn(name)
            ) {
                continue
            }
            if (ARTIFACT_RE.containsMatchIn(name)) continue
            if (wordCount(name) > 6) return emptyList()
            if (out.none { it.equals(name, ignoreCase = true) }) {
                out.add(name)
            }
        }
        return if (out.size >= 2) out else emptyList()
    }

    /** (names, count) the task itself demands of its
     *  deliverable: an explicit section/heading list,
     *  and/or a stated section count. Either may be
     *  empty/null when the task states neither — the
     *  audit then judges the file's substance and the
     *  plan, and invents no sections of its own. */
    fun requiredSections(
        taskText: String?
    ): Pair<List<String>, Int?> {
        val task = taskText ?: ""
        var names = emptyList<String>()
        val patterns = listOf(
            "\\bsections?\\s+(?:titled|named|called|headed)" +
                "\\s*:?\\s*(.+?)(?:\\.(?:\\s|$)|\n|$)",
            "\\bsections?\\s+(?:on|for|about|covering)" +
                "\\s*:?\\s*(.+?)(?:\\.(?:\\s|$)|\n|$)",
            "\\bwith\\s+(?:the\\s+)?(?:following\\s+)?" +
                "sections?\\s*:?\\s*(.+?)(?:\\.(?:\\s|$)|\n|$)",
            "\\bheadings?\\s*(?:titled|named|called)?\\s*:" +
                "\\s*(.+?)(?:\\.(?:\\s|$)|\n|$)",
            "\\bsections?\\s*:\\s*(.+?)(?:\\.(?:\\s|$)|\n|$)"
        )
        for (pat in patterns) {
            val m = Regex(
                pat,
                setOf(
                    RegexOption.IGNORE_CASE,
                    RegexOption.DOT_MATCHES_ALL
                )
            ).find(task)
            if (m != null) {
                names = sectionList(m.groupValues[1])
                if (names.isNotEmpty()) break
            }
        }
        if (names.isEmpty()) {
            // Quoted headings named before the section
            // word: '"Alpha", "Beta" and "Gamma" sections'.
            val m = Regex(
                "((?:[\"“][^\"”]{1,60}[\"”]\\s*,?\\s*" +
                    "(?:and\\s+)?){2,})\\s*sections?\\b",
                RegexOption.IGNORE_CASE
            ).find(task)
            if (m != null) names = sectionList(m.groupValues[1])
        }
        if (names.isEmpty()) {
            // A bullet/numbered list under a line that
            // calls for sections/headings/coverage.
            val lines = task.lines()
            for (i in lines.indices) {
                if (!Regex(
                        "\\b(sections?|headings?|cover|include)\\b",
                        RegexOption.IGNORE_CASE
                    ).containsMatchIn(lines[i])
                ) {
                    continue
                }
                val items = mutableListOf<String>()
                for (nxt in lines.drop(i + 1)) {
                    val mm = Regex(
                        "\\s*(?:[-*•]|\\d+[.)])\\s+(.+?)\\s*$"
                    ).matchEntire(nxt) ?: break
                    items.add(mm.groupValues[1])
                }
                if (items.size >= 2) {
                    names = sectionList(items.joinToString(", "))
                    if (names.isNotEmpty()) break
                }
            }
        }
        var count: Int? = null
        val m = Regex(
            "\\b(\\d+|one|two|three|four|five|six|seven|" +
                "eight|nine|ten|eleven|twelve)\\s+" +
                "(?:headed\\s+)?sections?\\b",
            RegexOption.IGNORE_CASE
        ).find(task)
        if (m != null) {
            val tok = m.groupValues[1].lowercase()
            count = tok.toIntOrNull() ?: COUNT_WORDS[tok]
        }
        return names to count
    }

    // ---- deliverable sections ----

    private val HEADING_RE = Regex(
        "^\\s{0,3}(?:#{1,6}\\s+(.+?)\\s*#*\\s*" +
            "|\\*\\*(.+?)\\*\\*\\s*:?\\s*" +
            "|(?:section|part)\\s+\\d+\\s*[:.\\-—]\\s*(.+?)\\s*" +
            "|\\d+[.)]\\s+(.+?)\\s*:?\\s*" +
            "|([A-Z][A-Za-z0-9 ,&'’\\-]{1,60}):\\s*)$"
    )

    /** (title, body) pairs split on heading-shaped
     *  lines: markdown, bold, 'Section N: X', numbered,
     *  or a short capitalised line ending in a colon.
     *  Text before the first heading is the ("",
     *  preamble) section. A trailing heading with
     *  nothing after it still counts as a section, with
     *  an empty body the audit names. */
    fun deliverableSections(
        text: String?
    ): List<Pair<String, String>> {
        val sections = mutableListOf<Pair<String, String>>()
        var title = ""
        var body = mutableListOf<String>()
        for (ln in (text ?: "").lines()) {
            val m = HEADING_RE.matchEntire(ln)
            var heading: String? = null
            if (m != null) {
                heading = m.groupValues.drop(1)
                    .firstOrNull { it.isNotEmpty() }
                    ?.trim() ?: ""
                // A numbered/bold line carrying a sentence
                // is body, not a heading: headings are
                // short and do not end a sentence mid-flow.
                if (wordCount(heading) > 8 ||
                    (heading.endsWith(".") &&
                        wordCount(heading) > 4)
                ) {
                    heading = null
                }
            }
            if (!heading.isNullOrEmpty()) {
                sections.add(
                    title to body.joinToString("\n").trim()
                )
                title = heading
                body = mutableListOf()
            } else {
                body.add(ln)
            }
        }
        sections.add(title to body.joinToString("\n").trim())
        return sections
    }

    private fun nameTokens(name: String): Set<String> =
        normalize(name)
            .filter { it !in STOP && it.length > 1 }
            .map { stem(it) }
            .toSet()

    private fun headingMatches(
        required: String, heading: String
    ): Boolean {
        val req = nameTokens(required)
        val head = nameTokens(heading)
        if (req.isEmpty() || head.isEmpty()) {
            return normalize(required) == normalize(heading) &&
                (req.isNotEmpty() || head.isNotEmpty())
        }
        if (head.containsAll(req) || req.containsAll(head)) {
            return true
        }
        val union = req union head
        return (req intersect head).size.toDouble() /
            union.size >= 0.6
    }

    private val EVIDENCE_MARKER_RE = Regex(
        "https?://|\\bsources?\\s*:|\\bcited?\\b|\\bcitation" +
            "|\\bevidence\\b|\\bunverified\\b|\\bnot found\\b" +
            "|\\bcould not (?:be )?verif\\w*\\b|\\bno source\\b" +
            "|\\bper\\s+`?[\\w.\\-]+\\.(?:md|txt|json|csv)\\b" +
            "|`[\\w.\\-]+\\.(?:md|txt|json|csv)`" +
            "|\\[\\d+\\]|\\baccessed\\b|\\bchecked against\\b",
        RegexOption.IGNORE_CASE
    )

    private val PLACEHOLDER_RE = Regex(
        "\\b(TODO|TBD|FIXME|placeholder|lorem ipsum|" +
            "coming soon|to be (?:written|completed|filled))\\b",
        RegexOption.IGNORE_CASE
    )

    private val PLAN_VERBS = setOf(
        "research", "investigate", "check", "verify",
        "confirm", "audit", "review", "write", "draft",
        "compose", "prepare", "produce", "create",
        "compile", "gather", "collect", "find", "search",
        "look", "examine", "assess", "summarise",
        "summarize", "describe", "cover", "include", "add",
        "complete", "finish", "deliver", "report",
        "document", "analyse", "analyze", "evaluate",
        "compare", "identify", "determine"
    )

    private fun planItemTokens(text: String): Set<String> {
        val named = namedArtifacts(text)
            .map { it.substringAfterLast('/').lowercase() }
            .toSet()
        val toks = mutableSetOf<String>()
        for (w in normalize(text)) {
            if (w in STOP || w in PLAN_VERBS || w.length <= 1) {
                continue
            }
            if (named.any { w in it }) continue
            toks.add(stem(w))
        }
        return toks
    }

    /** True when the deliverable itself evidences a plan
     *  item: its named artifacts stand produced, it is
     *  the finish/report delivery the close itself
     *  performs, a verification step ran after the plan,
     *  or the item's subject tokens stand in the
     *  deliverable body. A done claim is judged the same
     *  way — done is a claim about evidence, and on
     *  resume the file is the evidence. */
    fun planItemEvidenced(
        item: PlanItem, deliverableText: String,
        evidence: Collection<String>?,
        verifiedAfterPlan: Boolean = false
    ): Boolean {
        if (item.status == PlanItem.DROPPED) return true
        val text = item.text
        if (namedArtifacts(text).isNotEmpty()) {
            return missingArtifacts(
                text, evidence ?: emptyList()
            ).isEmpty()
        }
        if (Regex(
                "\\b(finish|deliver|report back|final report)\\b",
                RegexOption.IGNORE_CASE
            ).containsMatchIn(text)
        ) {
            return true
        }
        val toks = planItemTokens(text)
        if (toks.isEmpty()) return true
        if (verifiedAfterPlan && Regex(
                "\\b(verify|check|count|confirm|test)\\b",
                RegexOption.IGNORE_CASE
            ).containsMatchIn(text)
        ) {
            return true
        }
        val bodyToks = normalize(deliverableText)
            .map { stem(it) }.toSet()
        // ceil(0.6n)
        val need = maxOf(1, (toks.size * 3 + 4) / 5)
        return (toks intersect bodyToks).size >= need
    }

    /** Deterministic resume judgement over the demanded
     *  deliverable(s). [deliverables] maps each demanded
     *  rel path to its text, or null when the file does
     *  not stand in the sandbox. Zero gaps means the
     *  deliverable and the plan stand evidenced and a
     *  resume may close from state without re-browsing;
     *  every gap names the exact missing piece so only
     *  that piece is filled. Mirror of
     *  planstate.resume_audit. */
    fun audit(
        taskText: String?, plan: List<PlanItem>,
        deliverables: Map<String, String?>,
        evidence: Collection<String>? = null,
        verifiedAfterPlan: Boolean = false
    ): Audit {
        val gaps = mutableListOf<String>()
        val (names, count) = requiredSections(taskText)
        val taskWords = Regex("\\b[\\w.\\-]+\\.\\w{1,5}\\b")
            .replace(taskText ?: "", " ")
        val evidenceDemanded = Regex(
            "\\b(source|citation|cite|evidence|verif\\w*|" +
                "unverified|audit|research|investigat\\w*)\\b",
            RegexOption.IGNORE_CASE
        ).containsMatchIn(taskWords)
        var combined = ""
        val found = mutableListOf<String>()
        for ((rel, text) in deliverables) {
            if (text == null) {
                gaps.add(
                    "demanded deliverable $rel does not " +
                        "exist in the sandbox"
                )
                continue
            }
            combined += "\n" + text
            val words = wordCount(text)
            if (words < 20) {
                gaps.add(
                    "demanded deliverable $rel is too thin " +
                        "to stand as the deliverable " +
                        "($words words)"
                )
                continue
            }
            val sections = deliverableSections(text)
            val headed = sections.filter { it.first.isNotEmpty() }
            // A leading title heading (empty body,
            // sections follow it) is the document's name,
            // not one of the counted sections.
            val counted = if (headed.size > 1 &&
                headed[0].second.isEmpty()
            ) {
                headed.drop(1)
            } else {
                headed
            }
            if (count != null && counted.size < count &&
                names.isEmpty()
            ) {
                gaps.add(
                    "the task requires $count sections but " +
                        "$rel carries ${counted.size} headed " +
                        "section(s)"
                )
            }
            for (req in names) {
                val hit = headed.firstOrNull {
                    headingMatches(req, it.first)
                }
                if (hit == null) {
                    gaps.add(
                        "required section '$req' is missing " +
                            "from $rel"
                    )
                    continue
                }
                found.add(req)
                var body = hit.second
                // Nested subsections belong to the
                // required section they sit under: their
                // bodies count toward its substance and
                // evidence until the next required
                // section opens.
                val idx = headed.indexOf(hit)
                for ((subTitle, subBody) in
                    headed.drop(idx + 1)) {
                    if (names.any {
                            headingMatches(it, subTitle)
                        }
                    ) {
                        break
                    }
                    body = (body + "\n" + subTitle + "\n" +
                        subBody).trim()
                }
                if (wordCount(body) < 8) {
                    gaps.add(
                        "section '$req' in $rel has no " +
                            "substantive body " +
                            "(${wordCount(body)} words under " +
                            "its heading)"
                    )
                } else if (evidenceDemanded &&
                    !EVIDENCE_MARKER_RE.containsMatchIn(body)
                ) {
                    gaps.add(
                        "section '$req' in $rel carries no " +
                            "source/evidence marker and no " +
                            "honest unverified/not-found label"
                    )
                }
                val ph = PLACEHOLDER_RE.find(body)
                if (ph != null) {
                    gaps.add(
                        "placeholder text " +
                            "'${ph.groupValues[1]}' stands in " +
                            "section '$req' of $rel"
                    )
                }
            }
            if (names.isEmpty()) {
                val ph = PLACEHOLDER_RE.find(text)
                if (ph != null) {
                    gaps.add(
                        "placeholder text " +
                            "'${ph.groupValues[1]}' stands " +
                            "in $rel"
                    )
                }
                if (evidenceDemanded && counted.isNotEmpty()) {
                    for ((title, body) in counted) {
                        if (wordCount(body) >= 8 &&
                            !EVIDENCE_MARKER_RE
                                .containsMatchIn(body)
                        ) {
                            gaps.add(
                                "section '$title' in $rel " +
                                    "carries no " +
                                    "source/evidence marker " +
                                    "and no honest " +
                                    "unverified/not-found label"
                            )
                        }
                    }
                }
            }
        }
        val evidenced = mutableListOf<String>()
        for (item in plan) {
            val text = item.text.trim()
            if (text.isEmpty() ||
                item.status == PlanItem.DROPPED
            ) {
                continue
            }
            if (planItemEvidenced(
                    item, combined, evidence,
                    verifiedAfterPlan = verifiedAfterPlan
                )
            ) {
                evidenced.add(text)
            } else {
                val missing = missingArtifacts(
                    text, evidence ?: emptyList()
                )
                if (missing.isNotEmpty()) {
                    gaps.add(
                        "plan item '${text.take(80)}' names " +
                            missing.joinToString(", ") +
                            ", which was not produced"
                    )
                } else {
                    gaps.add(
                        "plan item still unevidenced by the " +
                            "deliverable: '${text.take(80)}'"
                    )
                }
            }
        }
        return Audit(
            gaps = gaps,
            evidencedPlan = evidenced,
            sections = found,
            demanded = deliverables.keys.toList(),
            deliverables = deliverables
        )
    }

    // ---- demanded deliverables (loop.py) ----

    private val OUTPUT_VERBS =
        "write|create|produce|save|deliver|prepare|" +
            "compose|draft|generate|compile|update|" +
            "rewrite|record|put"

    /** True when [name] is the deliverable a write verb
     *  directs work INTO, not an input the task reads:
     *  "write audit-report.md", "save it as brief.txt",
     *  "put the findings in digest.md" — while "write a
     *  summary of notes.md" names an input and directs
     *  nothing into it. Mirror of loop._output_directed. */
    fun outputDirected(text: String?, name: String): Boolean {
        val low = (text ?: "").lowercase()
        val needle = name.lowercase()
        var start = 0
        while (true) {
            val idx = low.indexOf(needle, start)
            if (idx < 0) return false
            val before = low.substring(
                maxOf(0, idx - 160), idx
            )
            if (Regex(
                    "\\b(?:" + OUTPUT_VERBS + ")\\s+" +
                        "(?:the\\s+|a\\s+|an\\s+|your\\s+)?$"
                ).containsMatchIn(before)
            ) {
                return true
            }
            if (Regex(
                    "\\b(?:in|into|as|to|called|named|titled)\\s*$"
                ).containsMatchIn(before)
            ) {
                val sentence = before.split(
                    Regex("(?:\\.\\s|;|\n)")
                ).last()
                if (Regex("\\b(?:" + OUTPUT_VERBS + ")\\b")
                        .containsMatchIn(sentence)
                ) {
                    return true
                }
            }
            start = idx + needle.length
        }
    }

    /** Prose files the task (or a recorded plan item)
     *  directs the deliverable into. A named input file
     *  is not demanded output; a file this run produced
     *  that the task names is demanded whatever the
     *  phrasing. Code/JSON deliverables keep their own
     *  verified closes and are not judged here. Mirror
     *  of loop._demanded_deliverables. */
    fun demandedDeliverables(
        taskText: String?, plan: List<PlanItem>,
        produced: List<String>
    ): List<String> {
        val task = taskText ?: ""
        val producedKept = produced.filter {
            !it.substringAfterLast('/').startsWith("_lille_")
        }
        val byBase = producedKept.associateBy {
            it.substringAfterLast('/').lowercase()
        }
        val out = mutableListOf<String>()
        fun add(name: String) {
            val low = name.lowercase()
            if (!low.endsWith(".md") &&
                !low.endsWith(".markdown") &&
                !low.endsWith(".txt")
            ) {
                return
            }
            if (name.substringAfterLast('/')
                    .startsWith("_lille_")
            ) {
                return
            }
            val rel = byBase[
                name.substringAfterLast('/').lowercase()
            ] ?: name
            if (rel !in out) out.add(rel)
        }
        for (name in namedArtifacts(task)) {
            if (name.substringAfterLast('/').lowercase() in
                byBase || outputDirected(task, name)
            ) {
                add(name)
            }
        }
        for (item in plan) {
            for (name in namedArtifacts(item.text)) {
                if (outputDirected(item.text, name)) add(name)
            }
        }
        return out
    }

    /** The audit over this task's demanded prose
     *  deliverable(s), given the text standing on disk
     *  for each (null = absent) and the demanded files
     *  that stand UNCHANGED as pre-existing content no
     *  step of this task produced. An unchanged file is
     *  not work this run did — it is a named gap, and
     *  its pre-existing content evidences no plan item.
     *  Mirror of loop._resume_deliverable_audit's gap
     *  rewriting; the runner supplies the file reads and
     *  the produced/written evidence (the device record
     *  has no run-start baseline snapshot — the produced
     *  set stamped by the writers is its evidence). */
    fun auditDemanded(
        taskText: String?, plan: List<PlanItem>,
        demanded: List<String>,
        texts: Map<String, String?>,
        unchanged: List<String>,
        evidence: Collection<String>? = null,
        verifiedAfterPlan: Boolean = false
    ): Audit {
        val deliverables = LinkedHashMap<String, String?>()
        for (rel in demanded) {
            deliverables[rel] =
                if (rel in unchanged) null else texts[rel]
        }
        val base = audit(
            taskText, plan, deliverables,
            evidence = evidence,
            verifiedAfterPlan = verifiedAfterPlan
        )
        if (unchanged.isEmpty()) return base
        val gaps = mutableListOf<String>()
        for (rel in unchanged) {
            gaps.add(
                "demanded deliverable $rel stands " +
                    "unchanged from the run-start snapshot " +
                    "and no write step in the trace " +
                    "produced it — the demanded write has " +
                    "not landed"
            )
        }
        gaps.addAll(base.gaps.filter { g ->
            unchanged.none { rel ->
                g.startsWith(
                    "demanded deliverable $rel does not exist"
                )
            }
        })
        return base.copy(gaps = gaps)
    }

    /** (summary, outputs) closing on the audited
     *  deliverable itself — its own text is the final
     *  report delivered — or null while any gap stands.
     *  Judged by the full finish gates like every
     *  deterministic candidate. Mirror of
     *  loop._resume_deliverable_candidate. */
    fun candidate(
        audit: Audit
    ): Pair<String, List<String>>? {
        if (audit.gaps.isNotEmpty()) return null
        val rels = audit.demanded
        if (rels.isEmpty()) return null
        val texts = rels.map { audit.deliverables[it] ?: "" }
        if (rels.size == 1 &&
            texts[0].trim().length <= 24000
        ) {
            return texts[0].trim() to rels
        }
        val bits = rels.zip(texts).map { (rel, text) ->
            val heads = deliverableSections(text)
                .map { it.first }
                .filter { it.isNotEmpty() }
            "Delivered $rel" +
                if (heads.isNotEmpty()) {
                    " with sections: " +
                        heads.take(12).joinToString(", ")
                } else {
                    ""
                }
        }
        return bits.joinToString(". ") + "." to rels
    }

    // ---- steers / bounce wording (loop.py) ----

    /** The resume steer naming the exact standing gaps:
     *  fill only those, never re-browse evidenced work. */
    fun gapSteer(gaps: List<String>): String =
        "This run was interrupted and has now resumed. " +
            "The demanded deliverable was audited from " +
            "state before any new work; this gap list " +
            "replaces any earlier one. Exact gap(s) still " +
            "standing: " + gaps.joinToString("; ") +
            ". Fill ONLY these gap(s): do not re-browse, " +
            "re-search or rewrite sections and plan items " +
            "already evidenced in the deliverable, and " +
            "browse only for a named gap that needs a " +
            "source. When the gap(s) are filled in the " +
            "file, mark the plan items done and finish " +
            "with the full report — the close is judged " +
            "from the file, not from new browsing."

    /** The steer when the deliverable stands evidenced
     *  but a finish gate refuses the deterministic
     *  close: that refusal is the one exact gap. */
    fun rejectionSteer(rejection: String): String =
        "The demanded deliverable stands evidenced, but " +
            "the finish gates refuse the close: " +
            rejection + " Fill ONLY that defect in the " +
            "file; do not re-browse or rewrite evidenced " +
            "sections."

    /** The finish bounce over standing audit gaps. */
    fun finishBounce(gaps: List<String>): String =
        "finish rejected: this finish claims completion, " +
            "but the demanded deliverable audit names " +
            "exact gap(s): " + gaps.joinToString("; ") +
            ". Fill ONLY these gap(s) in the file — do " +
            "not re-browse, re-search or rewrite " +
            "evidenced sections or plan items — then " +
            "finish with the full report."

    /** The honest park note after the bounce ledger is
     *  spent: gaps on the record, resumable, never done. */
    fun parkNote(gaps: List<String>): String =
        "Not finished — the finish still claims " +
            "completion over standing deliverable " +
            "gap(s): " + gaps.joinToString("; ") +
            ". Resume to continue the open work."

    // ---- record shaping ----

    /** Stamp the audit verdict on the record: this task
     *  is under the deliverable audit, with its exact
     *  standing gaps. */
    fun stamp(task: JSONObject, audit: Audit) {
        task.put(FIELD, true)
        val arr = JSONArray()
        audit.gaps.forEach { arr.put(it) }
        task.put(GAPS_FIELD, arr)
    }

    /** Clear the audit standing (no demanded prose
     *  deliverable stands on this record any more). */
    fun clear(task: JSONObject) {
        task.put(FIELD, false)
        task.put(GAPS_FIELD, JSONArray())
    }

    fun gapsOf(task: JSONObject): List<String> {
        val arr = task.optJSONArray(GAPS_FIELD)
            ?: return emptyList()
        return List(arr.length()) { arr.optString(it) }
            .filter { it.isNotEmpty() }
    }

    /** Mark exactly the evidenced open plan items done
     *  on the record's plan state — the audited
     *  deliverable evidences them itself. Returns the
     *  texts marked, so a refused close can revert. */
    fun markEvidencedDone(
        task: JSONObject, evidenced: Collection<String>
    ): List<String> {
        val arr = task.optJSONObject(
            PLAN_STATE_FIELD
        )?.optJSONArray("subgoals") ?: return emptyList()
        val marked = mutableListOf<String>()
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            if (o.optString("status", PlanItem.OPEN) ==
                PlanItem.OPEN &&
                o.optString("text") in evidenced
            ) {
                o.put("status", PlanItem.DONE)
                marked.add(o.optString("text"))
            }
        }
        return marked
    }

    /** Revert [markEvidencedDone] for a close a finish
     *  gate still refused. */
    fun revertMarked(
        task: JSONObject, marked: Collection<String>
    ) {
        val arr = task.optJSONObject(
            PLAN_STATE_FIELD
        )?.optJSONArray("subgoals") ?: return
        for (i in 0 until arr.length()) {
            val o = arr.optJSONObject(i) ?: continue
            if (o.optString("text") in marked &&
                o.optString("status") == PlanItem.DONE
            ) {
                o.put("status", PlanItem.OPEN)
            }
        }
    }
}
