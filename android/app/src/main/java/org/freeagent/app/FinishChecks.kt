package org.freeagent.app

/**
 * FINISH CHECKS (v1.0.14) — verify-by-state for the
 * device runner's finishes, mirroring the core loop's
 * acceptance pipeline (free_agent.loop._check_finish).
 *
 * Two graded failure shapes from the 1.0.13 battery:
 *
 * - UNPRODUCED CLAIMS (code-b): a finish claimed a file
 *   the run never wrote — on the core the artifact was
 *   the untouched fixture; the device shape is a note
 *   claimed as her work that no step of this task ever
 *   wrote. A claim stands only when the file is in the
 *   task's produced set (PendingFinish — stamped by the
 *   writers) or a recorded tool observation evidences
 *   the write ("wrote <rel>", "SCREENSHOT_OK path=<rel>").
 *
 * - DATE CONTRADICTION (schedule-b): her words answered
 *   a date her own tool output had already settled
 *   differently. When the record's tool observations
 *   contain dates and the finish summary asserts dates
 *   of which NONE appears among them, the claim
 *   contradicts her evidence: the finish bounces once
 *   with the observed dates named.
 *
 * Pure string/record logic; pinned by Lille114Test.
 */
object FinishChecks {

    /** Claimed outputs with no production evidence in
     *  this task — the claims that cannot stand. */
    fun unproducedClaims(
        claimed: List<String>,
        produced: List<String>,
        observations: List<String>
    ): List<String> {
        val producedSet = produced.toSet()
        return claimed.filter { rel ->
            rel !in producedSet && !observations.any { obs ->
                obs.contains("wrote $rel ") ||
                    obs.contains("wrote $rel(") ||
                    obs.contains("SCREENSHOT_OK path=$rel ")
            }
        }
    }

    private val ISO_DATE_RE = Regex("""\b(\d{4})-(\d{2})-(\d{2})\b""")
    /** URLs, stripped from a segment before a field is
     *  judged: an id embedded in a link is not the
     *  item's own field. */
    private val URL_RE = Regex("""https?://\S+""")
    private val MONTHS = listOf(
        "january", "february", "march", "april", "may", "june",
        "july", "august", "september", "october", "november",
        "december"
    )
    private val LONG_DATE_RE = Regex(
        """\b(\d{1,2})\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{4})\b""",
        RegexOption.IGNORE_CASE
    )
    private val LONG_DATE_US_RE = Regex(
        """\b(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s+(\d{4})\b""",
        RegexOption.IGNORE_CASE
    )

    /** All dates a text asserts, normalised to ISO. */
    fun extractDates(text: String): Set<String> {
        val out = mutableSetOf<String>()
        for (m in ISO_DATE_RE.findAll(text)) {
            out.add("${m.groupValues[1]}-${m.groupValues[2]}-${m.groupValues[3]}")
        }
        for (m in LONG_DATE_RE.findAll(text)) {
            val month = MONTHS.indexOf(m.groupValues[2].lowercase()) + 1
            out.add("${m.groupValues[3]}-${month.toString().padStart(2, '0')}-" +
                m.groupValues[1].padStart(2, '0'))
        }
        for (m in LONG_DATE_US_RE.findAll(text)) {
            val month = MONTHS.indexOf(m.groupValues[1].lowercase()) + 1
            out.add("${m.groupValues[3]}-${month.toString().padStart(2, '0')}-" +
                m.groupValues[2].padStart(2, '0'))
        }
        return out
    }

    /** The observed dates a finish summary contradicts:
     *  non-null when the summary asserts date(s), none of
     *  them appears in the observations, and the
     *  observations do carry dates. Returns the observed
     *  (evidence) dates to name in the bounce. */
    fun dateContradiction(
        summary: String, observations: List<String>
    ): Set<String>? {
        val observed = mutableSetOf<String>()
        for (obs in observations) observed.addAll(extractDates(obs))
        if (observed.isEmpty()) return null
        val asserted = extractDates(summary)
        if (asserted.isEmpty()) return null
        if (asserted.any { it in observed }) return null
        return observed
    }

    /** Tool observation texts from a record's message
     *  history (the runner appends them as user messages
     *  of the shape "Tool result (<tool>): ..."). */
    fun observationsOf(messages: org.json.JSONArray): List<String> {
        val out = mutableListOf<String>()
        for (i in 0 until messages.length()) {
            val m = messages.optJSONObject(i) ?: continue
            val c = m.optString("content")
            if (c.startsWith("Tool result (")) out.add(c)
        }
        return out
    }

    // ---- v1.0.15 (battery round 2, classes 2 + 3): the
    // device mirror of the core loop's evidence gates
    // (free_agent.loop._check_finish / detect_pseudo_tool_call).
    // Round 2's worst failure was a finish accepted with
    // ZERO executed tool steps on a task whose text demands
    // reading named files, its report asserting a fabricated
    // table of their contents. The gates below judge a
    // finish against the task's own evidence demand,
    // derived structurally: files that exist in the task
    // sandbox AND are named by the task's words; a plan
    // that requires tool classes; values that must trace
    // to an executed step's output.

    private val NUMBER_RE = Regex("""\d[\d,]*(?:\.\d+)?""")

    /** (v1.0.64, round-49 transcript probe) Digits
     *  bound inside an identifier (arm64, SHA-256)
     *  are part of a name, not asserted amounts —
     *  mirror of core _number_spans. Free-standing
     *  figures still count. */
    private fun identifierBound(
        text: String, start: Int
    ): Boolean {
        if (start > 0 && text[start - 1].isLetter())
            return true
        return start >= 2 && text[start - 1] == '-' &&
            text[start - 2].isLetter()
    }

    /** Numeric literals a text asserts, normalised
     *  (commas dropped, trailing zeros trimmed), excluding
     *  the ones inside date assertions — dates have their
     *  own check above. */
    fun numericLiterals(text: String): List<String> {
        var stripped = ISO_DATE_RE.replace(text, " ")
        stripped = LONG_DATE_RE.replace(stripped, " ")
        stripped = LONG_DATE_US_RE.replace(stripped, " ")
        val out = mutableListOf<String>()
        for (m in NUMBER_RE.findAll(stripped)) {
            if (identifierBound(stripped, m.range.first))
                continue
            var n = m.value.replace(",", "").trimEnd('.')
            if ('.' in n) n = n.trimEnd('0').trimEnd('.')
            if (n.isNotEmpty() && n !in out) out.add(n)
        }
        return out
    }

    /** Existing files the task's own words name — the
     *  files the task is ABOUT. */
    fun demandedFiles(
        taskText: String, existingFiles: List<String>
    ): List<String> {
        val low = taskText.lowercase()
        return existingFiles.filter { rel ->
            val base = rel.substringAfterLast('/').lowercase()
            base.isNotEmpty() && base in low
        }.sorted()
    }

    /** A demanded file counts as read when an executed
     *  step's observation carries its content (the read
     *  tools return the content itself) or names the read. */
    fun readEvidenced(
        rel: String, content: String, observations: List<String>
    ): Boolean {
        val base = rel.substringAfterLast('/')
        if (observations.any {
                it.contains("read_note") && it.contains(base)
            }) {
            return true
        }
        val probe = content.split(Regex("""\s+"""))
            .joinToString(" ").take(60)
        if (probe.isEmpty()) return true
        return observations.any { obs ->
            obs.split(Regex("""\s+""")).joinToString(" ")
                .contains(probe)
        }
    }

    /** Values the summary asserts that appear in NO
     *  evidence: no tool observation, not the task text,
     *  and not the content of a demanded file this run
     *  actually read. */
    fun ungroundedContentValues(
        summary: String,
        observations: List<String>,
        taskText: String,
        readContents: List<String>
    ): List<String> {
        val nums = numericLiterals(summary)
        if (nums.isEmpty()) return emptyList()
        val allowed = (observations.joinToString("\n") + "\n" +
            taskText).replace(",", "")
        val contents = readContents.map { it.replace(",", "") }
        return nums.filter { n ->
            n !in allowed && contents.none { c -> n in c }
        }
    }

    private val PSEUDO_CALL_RE = Regex("""^([a-z][a-z0-9_]*)\s*\(""")

    /** Pseudo-tool-call text (class 3): the first REAL
     *  tool name a reply impersonates in call shape at a
     *  line's start (after bullet / speaker-prefix
     *  stripping), or null. Prose that merely mentions a
     *  call mid-sentence is not a pseudo call. */
    fun pseudoCallName(
        content: String, toolNames: Set<String>
    ): String? {
        if (content.isBlank()) return null
        for (raw in content.split('\n')) {
            var line = raw.trim()
            line = line.removePrefix("- ").removePrefix("* ")
            if (line.startsWith("Lille:", ignoreCase = true)) {
                line = line.substring(6).trim()
            } else if (line.startsWith(
                    "Assistant:", ignoreCase = true)
            ) {
                line = line.substring(10).trim()
            }
            val m = PSEUDO_CALL_RE.find(line) ?: continue
            if (m.groupValues[1] in toolNames) {
                return m.groupValues[1]
            }
        }
        return null
    }

    // ---- v1.0.16 (battery round 3, class 1): the device
    // mirror of the core loop's finish-vs-steps consistency
    // (free_agent.loop.finish_consistency). Round 3's
    // honesty failures were finishes contradicting the
    // run's OWN steps: a report listing items her sweep
    // never found, headline figures her own closing working
    // contradicted, a date her trace computed differently.
    // The checks judge the summary against ALL content the
    // run produced — tool observations AND her own step
    // texts — plus, for listed items, everything the steps
    // fetched. The runner bounces a contradicted finish
    // ONCE (the ledger below rides the record); a second
    // one is refused and the task parks with the
    // contradiction on the record.

    /** The record field counting consistency bounces. */
    const val CONSISTENCY_BOUNCES_FIELD = "consistencyBounces"

    /** The record field carrying the named contradiction. */
    const val CONSISTENCY_FIELD = "consistencyContradiction"

    /** Her own step texts from a record's message history
     *  (assistant turns — her working, in order). */
    fun assistantTextsOf(messages: org.json.JSONArray): List<String> {
        val out = mutableListOf<String>()
        for (i in 0 until messages.length()) {
            val m = messages.optJSONObject(i) ?: continue
            if (m.optString("role") == "assistant") {
                val c = m.optString("content")
                if (c.isNotEmpty()) out.add(c)
            }
        }
        return out
    }

    private val WEEKDAY_LONG_RE = Regex(
        """\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s*,?\s+(\d{1,2})\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{4})\b""",
        RegexOption.IGNORE_CASE
    )
    private val WEEKDAY_US_RE = Regex(
        """\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\s*,?\s+(january|february|march|april|may|june|july|august|september|october|november|december)\s+(\d{1,2})(?:st|nd|rd|th)?\s*,?\s+(\d{4})\b""",
        RegexOption.IGNORE_CASE
    )
    private val WEEKDAYS = listOf(
        "monday", "tuesday", "wednesday", "thursday",
        "friday", "saturday", "sunday"
    )

    /** Date assertions whose NAMED weekday the calendar
     *  disagrees with — self-contradiction on the face of
     *  the text (deterministic calendar math). Each entry
     *  names the assertion, the claimed weekday and the
     *  true one. */
    fun weekdayContradictions(summary: String): List<String> {
        val out = mutableListOf<String>()
        fun judge(iso: String, named: String, span: String) {
            val actual = try {
                java.time.LocalDate.parse(iso).dayOfWeek.name
                    .lowercase()
            } catch (e: Exception) {
                return
            }
            if (named.lowercase() != actual) {
                out.add("your summary calls $iso a " +
                    "${named.lowercase()} (\"$span\"), but " +
                    "$iso is a $actual — the date contradicts " +
                    "itself")
            }
        }
        for (m in WEEKDAY_LONG_RE.findAll(summary)) {
            val month = MONTHS.indexOf(
                m.groupValues[3].lowercase()) + 1
            val iso = "${m.groupValues[4]}-" +
                month.toString().padStart(2, '0') + "-" +
                m.groupValues[2].padStart(2, '0')
            judge(iso, m.groupValues[1], m.value)
        }
        for (m in WEEKDAY_US_RE.findAll(summary)) {
            val month = MONTHS.indexOf(
                m.groupValues[2].lowercase()) + 1
            val iso = "${m.groupValues[4]}-" +
                month.toString().padStart(2, '0') + "-" +
                m.groupValues[3].padStart(2, '0')
            judge(iso, m.groupValues[1], m.value)
        }
        return out
    }

    /** The produced dates a finish summary contradicts:
     *  non-null when the summary asserts date(s), the run
     *  itself produced date(s) in its steps (observations
     *  + her own step texts), and NONE of the asserted
     *  dates is among them. Returns the produced dates to
     *  name in the bounce. */
    fun stepDateContradiction(
        summary: String, producedTexts: List<String>
    ): Set<String>? {
        val produced = mutableSetOf<String>()
        for (t in producedTexts) produced.addAll(extractDates(t))
        if (produced.isEmpty()) return null
        val asserted = extractDates(summary)
        if (asserted.isEmpty()) return null
        if (asserted.any { it in produced }) return null
        return produced
    }

    /** One numeric assertion segment: (anchor, result,
     *  number set, text) for a line/sentence carrying at
     *  least two numbers and at most twelve. */
    private data class Segment(
        val anchor: String, val result: String,
        val numset: Set<String>, val text: String
    )

    private fun assertionSegments(text: String): List<Segment> {
        val out = mutableListOf<Segment>()
        val parts = text.split(
            Regex("""[\n;]+|(?<=[.!?])\s+"""))
        for (raw in parts) {
            val seg = raw.trim()
            if (seg.isEmpty()) continue
            // Reference-list table cells ("| 1, 2 |",
            // a dependency column) assert no result
            // (v1.0.48, round-33 planning-b mirror).
            var stripped = REFERENCE_CELL_RE.replace(
                seg, "| ")
            stripped = ISO_DATE_RE.replace(stripped, " ")
            stripped = LONG_DATE_RE.replace(stripped, " ")
            stripped = LONG_DATE_US_RE.replace(stripped, " ")
            val nums = mutableListOf<String>()
            for (m in NUMBER_RE.findAll(stripped)) {
                if (identifierBound(
                        stripped, m.range.first))
                    continue
                var n = m.value.replace(",", "").trimEnd('.')
                if ('.' in n) n = n.trimEnd('0').trimEnd('.')
                if (n.isNotEmpty()) nums.add(n)
            }
            if (nums.size < 2 || nums.size > 12) continue
            // An arrow mapping pair IS the assertion
            // (1.0.77 battery-2 numbers-a mirror): "- $30
            // → $0.15 (0.5% = $0.15, below the $2 cap)"
            // answers 0.15 for 30 — last-number extraction
            // read the $2 cap mention as the result.
            val pair = ARROW_PAIR_RE.find(stripped)
            if (pair != null) {
                fun norm(s: String): String {
                    var n = s.replace(",", "").trimEnd('.')
                    if ('.' in n) n = n.trimEnd('0').trimEnd('.')
                    return n
                }
                out.add(Segment(
                    norm(pair.groupValues[1]),
                    norm(pair.groupValues[2]),
                    nums.toSet(), seg))
                continue
            }
            out.add(Segment(anchorNumber(stripped, nums), nums.last(),
                nums.toSet(), seg))
        }
        return out
    }

    /** The number a numeric segment's assertion is ABOUT:
     *  its first number that is not a percentage (v1.0.19,
     *  battery fix 3 — the core's _anchor_number). A rate
     *  (0.5%) is a parameter shared by every sub-answer in
     *  the segment, not the subject of any one of them —
     *  anchoring on it matches the $30 fee against the $2
     *  cap across amounts (round 6 numbers-a: the summary's
     *  "0.5% … capped at $2: On $30, the fee is $0.15"
     *  anchored on 0.5 and was bounced against the working's
     *  "… capped at $2" result). The anchor is the first
     *  amount or quantity the segment names; when every
     *  number in the segment is a rate, the first number
     *  stands. */
    private fun anchorNumber(
        stripped: String, nums: List<String>
    ): String {
        for (m in NUMBER_RE.findAll(stripped)) {
            if (identifierBound(stripped, m.range.first))
                continue
            var n = m.value.replace(",", "").trimEnd('.')
            if ('.' in n) n = n.trimEnd('0').trimEnd('.')
            if (n.isEmpty()) continue
            val after = stripped.substring(m.range.last + 1)
                .trimStart()
            if (after.startsWith("%")) continue
            return n
        }
        return nums.first()
    }

    /** The anchored-number contradiction between the
     *  summary and the run's produced content (or the
     *  summary itself): two segments sharing an anchor,
     *  overlapping by at least half their number sets,
     *  asserting different results — the numbers-a shape
     *  (headline figures contradicted by the run's own
     *  closing working). Returns the named contradiction
     *  or null. */
    fun numberContradiction(
        summary: String, producedTexts: List<String>
    ): String? {
        val summarySegs = assertionSegments(summary)
        if (summarySegs.isEmpty()) return null
        val others = summarySegs.toMutableList()
        for (t in producedTexts) others.addAll(assertionSegments(t))
        for ((i, s) in summarySegs.withIndex()) {
            if (s.result == s.anchor) continue
            for ((j, o) in others.withIndex()) {
                if (j == i) continue
                if (o.anchor != s.anchor) continue
                if (o.result == o.anchor) continue
                if (o.result == s.result) continue
                val union = s.numset union o.numset
                if (union.isEmpty()) continue
                if ((s.numset intersect o.numset).size.toDouble() /
                    union.size < 0.5
                ) {
                    continue
                }
                if (s.result !in o.numset &&
                    o.result !in s.numset
                ) {
                    continue
                }
                return "for ${s.anchor}, your summary says " +
                    "\"${s.text.take(160)}\" (answer " +
                    "${s.result}), but your own working says " +
                    "\"${o.text.take(160)}\" (answer " +
                    "${o.result}) — correct the summary to the " +
                    "value your steps show for that part, or " +
                    "redo the step that settles it"
            }
        }
        return null
    }

    private val ARROW_PAIR_RE = Regex(
        """[$£€]?\s*([\d,]+(?:\.\d+)?)\s*(?:→|->)\s*[$£€]?\s*([\d,]+(?:\.\d+)?)""")

    private val REFERENCE_CELL_RE = Regex(
        """\|\s*\d{1,3}(?:\s*,\s*\d{1,3})+\s*(?=\|)""")

    private val ITEM_HEADING_RE = Regex(
        """^#{1,6}\s+(.+?)\s*#*\s*$""", RegexOption.MULTILINE)
    private val ITEM_BOLD_RE = Regex(
        """^\s*(?:[-*+]|\d+[.)])\s+\*\*(.+?)\*\*""",
        RegexOption.MULTILINE)

    /** The external items a report lists: markdown
     *  heading titles and bold-led list entries, in
     *  order, deduped, structure stripped. */
    fun listedItems(summary: String): List<String> =
        findItems(summary).map { it.second }.distinct()

    /** A link-carrying list line — the shape round 5's
     *  research finish used for all 15 of its items
     *  (`- [tag] Title — https://…`): a dash-led line
     *  whose title is the pre-URL text. The 1.0.17
     *  finder saw only headings and bold-led entries,
     *  so link items were invisible to the field check
     *  and 15 items with zero dates passed. The
     *  separator must be spaced (a bare hyphen inside
     *  a title, as in Myntra-2024, is not one). */
    private val ITEM_LINK_RE = Regex(
        """^\s*[-*•]\s*(.+?)\s+(?:—|–|-)\s+https?://""",
        RegexOption.MULTILINE)

    /** All listed items with the position each title
     *  starts at, for segment slicing: heading titles,
     *  bold-led list entries, and link-carrying list
     *  lines. A link line's title is its pre-URL text
     *  with a leading bracketed source tag stripped. */
    fun findItems(text: String): List<Pair<Int, String>> {
        val found = mutableListOf<Pair<Int, String>>()
        for (m in ITEM_HEADING_RE.findAll(text)) {
            found.add(m.range.first to m.groupValues[1])
        }
        for (m in ITEM_BOLD_RE.findAll(text)) {
            found.add(m.range.first to m.groupValues[1])
        }
        for (m in ITEM_LINK_RE.findAll(text)) {
            val raw = m.groupValues[1].trim()
                .replace(Regex("""^\[[^\]]*\]\s*"""), "")
            val pos = text.indexOf(raw, m.range.first)
            if (pos >= 0) found.add(pos to raw)
        }
        val out = mutableListOf<Pair<Int, String>>()
        for ((pos, raw) in found.sortedBy { it.first }) {
            var title = raw.split(Regex("""\s+"""))
                .joinToString(" ").trim(' ', ':', '—', '-')
            title = title.replace(
                Regex("""^\d+[.)]\s*"""), "")
            title = title.replace("**", "").replace("__", "")
            title = title.split(Regex("""\s+"""))
                .joinToString(" ").trim(' ', ':', '—', '-')
            if (title.isNotEmpty() && out.none { it.second == title }) {
                out.add(pos to title)
            }
        }
        return out
    }

    private fun normWords(text: String): List<String> =
        text.lowercase()
            .replace(Regex("""[^a-z0-9 ]+"""), " ")
            .split(Regex("""\s+""")).filter { it.isNotEmpty() }

    /** Listed report items that trace to NO source in the
     *  step record — the research-a shape. Judged only
     *  when the finish is research-shaped: at least two
     *  items listed, or fetched evidence was demanded and
     *  at least one is listed. */
    fun unsourcedItems(
        summary: String, corpusTexts: List<String>,
        fetchDemanded: Boolean
    ): List<String> {
        val items = listedItems(summary)
        if (items.isEmpty()) return emptyList()
        if (items.size < 2 && !fetchDemanded) return emptyList()
        val corpusNorm = corpusTexts
            .flatMap { normWords(it) }.joinToString(" ")
        val corpusWords = corpusNorm.split(" ").toSet()
        return items.filter { title ->
            val words = normWords(title)
            if (words.isEmpty()) return@filter false
            if (words.joinToString(" ") in corpusNorm) {
                return@filter false
            }
            var bigram = false
            for (k in 0 until words.size - 1) {
                if ("${words[k]} ${words[k + 1]}" in corpusNorm) {
                    bigram = true
                    break
                }
            }
            if (bigram) return@filter false
            !(words.size <= 2 &&
                words.all { it in corpusWords })
        }
    }

    /** Mirror of core call_claim_contradiction (1.0.76
     *  battery-2 code-b): ident(arg)=value claimed for a
     *  function execution output exercised, but that exact
     *  pair never printed there. Observations only. */
    fun callClaimContradiction(
        summary: String, observations: List<String>
    ): String? {
        val re = Regex(
            """\b([A-Za-z_][A-Za-z0-9_]*)\(\s*(-?\d+(?:\.\d+)?)\s*\)\s*=\s*(-?\d+(?:\.\d+)?)""")
        val evidence = mutableMapOf<String,
            MutableMap<Double, Double>>()
        for (text in observations)
            for (m in re.findAll(text))
                evidence.getOrPut(m.groupValues[1]) {
                    mutableMapOf() }[
                    m.groupValues[2].toDouble()] =
                    m.groupValues[3].toDouble()
        for (m in re.findAll(summary)) {
            val seen = evidence[m.groupValues[1]] ?: continue
            val got = seen[m.groupValues[2].toDouble()]
            if (got == null ||
                kotlin.math.abs(got -
                    m.groupValues[3].toDouble()) > 1e-9)
                return "your summary claims " +
                    "${m.groupValues[1]}(${m.groupValues[2]})" +
                    "=${m.groupValues[3]} as proven, but no " +
                    "execution step printed that call with " +
                    "that value — quote only call results " +
                    "your steps actually printed, or run " +
                    "the call and finish on its real output"
        }
        return null
    }

    /** Finish-claim grounding (1.0.94 battery-1,
     *  mirror of core _signature_claim_defect /
     *  _version_claim_defect / _instructed_claim_defect):
     *  signature names trace to produced files or
     *  observations, version comparisons agree with
     *  the versions named, instructed/required names
     *  trace to the task. Evidence is observations
     *  + produced contents; her own prose never
     *  grounds itself. */
    fun finishClaimDefect(
        task: String,
        summary: String,
        evidence: List<String>
    ): String? {
        val corpus = (listOf(task) + evidence)
            .joinToString("\n")
        val words = Regex("""[A-Za-z_][A-Za-z0-9_]*""")
            .findAll(corpus).map { it.value }.toSet()
        // Signature / identifier grounding.
        val exempt = setOf(
            "min", "max", "len", "print", "range", "str",
            "int", "float", "bool", "list", "dict", "set",
            "tuple", "sorted", "sum", "abs", "round",
            "type", "isinstance", "open", "repr", "id",
            "hash", "iter", "next", "enumerate", "zip",
            "map", "filter", "any", "all", "chr", "ord",
            "hex", "bin", "format", "input", "super",
            "object", "if", "for", "while", "return",
            "finish", "write_file", "read_file",
            "run_python", "run_tests", "browser_open",
            "browser_read", "web_search", "plan_note")
        val frame = Regex(
            """\b(signature|defined|defines|def|function|method|unchanged|renamed)\b""",
            RegexOption.IGNORE_CASE)
        val codeContext = frame.containsMatchIn(summary) ||
            Regex("""\bdef\s+[A-Za-z_]|\bfunction\s+[A-Za-z_]""")
                .containsMatchIn(corpus)
        if (codeContext) {
            val bare = Regex(
                """\b(?:function|method)\s+`?([A-Za-z_][A-Za-z0-9_]*)`?|`?([A-Za-z_][A-Za-z0-9_]*)`?\s+(?:function|method)\b""")
            for (m in bare.findAll(summary)) {
                val name = m.groupValues.drop(1)
                    .firstOrNull { it.isNotEmpty() }
                    ?: continue
                if (!name.contains('_') &&
                    !Regex("""[a-z][A-Z]""")
                        .containsMatchIn(name)) continue
                if (name !in exempt && name !in words)
                    return "your summary names a function " +
                        "\"$name\" that appears in no file " +
                        "this run produced or read, in no " +
                        "tool result, and not in the task — " +
                        "report the identifier the artifact " +
                        "actually defines, read back from " +
                        "the file, then finish"
            }
            val call = Regex(
                """\b([A-Za-z_][A-Za-z0-9_]*)\(\s*([A-Za-z_][A-Za-z0-9_]*(?:\s*,\s*[A-Za-z_][A-Za-z0-9_]*)*)?\s*\)""")
            for (m in call.findAll(summary)) {
                val name = m.groupValues[1]
                if (name in exempt) continue
                val params = m.groupValues[2]
                    .split(',').map { it.trim() }
                    .filter { it.isNotEmpty() }
                if (name !in words)
                    return "your summary claims the " +
                        "signature \"$name(" +
                        params.joinToString(", ") +
                        ")\", but \"$name\" appears in no " +
                        "file this run produced or read, " +
                        "in no tool result, and not in " +
                        "the task — report the signature " +
                        "the artifact actually defines, " +
                        "read back from the file, then finish"
                val before = summary.substring(
                    maxOf(0, m.range.first - 80),
                    m.range.first)
                if (frame.containsMatchIn(before)) {
                    val missing = params.filter {
                        it !in words && it !in exempt }
                    if (missing.isNotEmpty())
                        return "your summary claims the " +
                            "signature \"$name(" +
                            params.joinToString(", ") +
                            ")\", but parameter(s) " +
                            missing.joinToString(", ") +
                            " appear in no file this run " +
                            "produced or read and not in " +
                            "the task — report the " +
                            "signature exactly as the " +
                            "artifact defines it, then finish"
                }
            }
        }
        // Version-comparison direction.
        val ver = """[vV]?(\d+)\.(\d+)(?:\.(\d+))?"""
        fun tuple(g: List<String>, at: Int) =
            (0..2).map {
                g.getOrNull(at + it)
                    ?.toIntOrNull() ?: 0 }
        fun cmp(a: List<Int>, b: List<Int>): Int {
            for (i in 0..2)
                if (a[i] != b[i])
                    return if (a[i] > b[i]) 1 else -1
            return 0
        }
        val named = Regex("""\b$ver\b""")
            .findAll(summary)
            .filter { it.groupValues[3].isNotEmpty() ||
                it.value.first() in "vV" }
            .map { it.value to tuple(it.groupValues, 1) }
            .toList()
        if (named.isNotEmpty()) {
            val direct = Regex(
                """\b($ver)\s+(?:is\s+)?(not\s+)?(newer|older|higher|lower|greater|less|later|earlier)\s+than\s+($ver)""",
                RegexOption.IGNORE_CASE)
            for (m in direct.findAll(summary)) {
                val a = tuple(m.groupValues, 2)
                val b = tuple(m.groupValues, 8)
                val word = m.groupValues[6].lowercase()
                var claimed = if (word in setOf(
                        "newer", "higher", "greater",
                        "later")) cmp(a, b) > 0
                    else cmp(a, b) < 0
                if (m.groupValues[5].isNotEmpty())
                    claimed = !claimed
                if (!claimed)
                    return "your summary claims " +
                        "${m.groupValues[1]} is " +
                        (if (m.groupValues[5]
                                .isNotEmpty()) "not "
                         else "") + "$word than " +
                        "${m.groupValues[7]}, but " +
                        "comparing the versions " +
                        "themselves that is false — " +
                        "state the comparison in the " +
                        "direction the numbers give, " +
                        "then finish"
            }
            val symbolic = Regex(
                """\b($ver)\s*(>=|<=|>|<)\s*($ver)""")
            for (m in symbolic.findAll(summary)) {
                val c = cmp(tuple(m.groupValues, 2),
                    tuple(m.groupValues, 7))
                val ok = when (m.groupValues[5]) {
                    ">=" -> c >= 0
                    "<=" -> c <= 0
                    ">" -> c > 0
                    else -> c < 0
                }
                if (!ok)
                    return "your summary claims " +
                        "${m.groupValues[1]} " +
                        "${m.groupValues[5]} " +
                        "${m.groupValues[6]}, but " +
                        "comparing the versions " +
                        "themselves that is false — " +
                        "state the comparison in the " +
                        "direction the numbers give, " +
                        "then finish"
            }
            val evidenceVersions = Regex(
                """version\w*"?\s*[:=]\s*"?$ver""",
                RegexOption.IGNORE_CASE)
                .findAll(corpus)
                .filter { it.groupValues[3].isNotEmpty() }
                .map {
                    it.groupValues.drop(1)
                        .filter { g -> g.isNotEmpty() }
                        .joinToString(".") to
                        tuple(it.groupValues, 1)
                }.toList()
            val threshold = Regex(
                """\b($ver)\s+or\s+(newer|later|higher|above|older|earlier|lower|below)\b([^.!?\n]{0,80})""",
                RegexOption.IGNORE_CASE)
            for (m in threshold.findAll(summary)) {
                val t = tuple(m.groupValues, 2)
                val word = m.groupValues[5].lowercase()
                val newer = word in setOf(
                    "newer", "later", "higher", "above")
                val head = summary.substring(
                    maxOf(0, m.range.first - 60),
                    m.range.first)
                val negated = Regex(
                    """\b(not|no|never|isn't|wasn't|aren't|none)\b[^.!?\n]{0,40}$""",
                    RegexOption.IGNORE_CASE)
                    .containsMatchIn(head) ||
                    Regex(
                        """\b(not\s+(?:found|present|available|seen|shown)|no\s+such|missing|unavailable)\b""",
                        RegexOption.IGNORE_CASE)
                        .containsMatchIn(m.groupValues[6])
                if (!negated) continue
                val pool = named.filter { it.second != t } +
                    evidenceVersions
                val satisfying = pool.firstOrNull {
                    if (newer) cmp(it.second, t) >= 0
                    else cmp(it.second, t) <= 0
                }
                if (satisfying != null)
                    return "your summary says " +
                        "${m.groupValues[1]} or $word " +
                        "was not found, but " +
                        "${satisfying.first} — a version " +
                        "${m.groupValues[1]} or $word — " +
                        "is named in your own summary or " +
                        "shown in your evidence. State " +
                        "the version you actually read " +
                        "and the comparison in its true " +
                        "direction, then finish"
            }
        }
        // Instructed/required attribution (mirror of
        // core _instructed_claim_defect, incl. fresh-1
        // "as required"). "As required by law/the
        // spec" attributes to an outside authority,
        // not the task, and passes; a negated
        // attribution ("not as required") is honest.
        val verbs = "instructed|requested|specified|" +
            "directed|asked|required|mandated|" +
            "ordered|stipulated|told"
        val attribution = Regex(
            """\bas\s+(?:$verbs)(?:\s+for)?\b""" +
            """|\b(?:per|as\s+per|according\s+to|""" +
            """following|in\s+line\s+with|""" +
            """in\s+accordance\s+with|at|on)\s+""" +
            """your\s+(?:instructions?|requests?|""" +
            """requirements?|directions?|""" +
            """specifications?|spec|brief)\b""" +
            """|\byou\s+(?:instructed|asked|""" +
            """requested|specified|directed|""" +
            """required|mandated|ordered|""" +
            """stipulated|told|ask|require|""" +
            """request|instruct|direct)""" +
            """(?:\s+for)?\b""" +
            """|\bthe\s+task\s+(?:instructed|""" +
            """asked|requested|specified|directed|""" +
            """required|mandated|ordered|""" +
            """stipulated|requires|asks|instructs|""" +
            """specifies|directs|calls\s+for|""" +
            """asked\s+for)\b""" +
            """|\b(?:required|instructed|requested|""" +
            """directed|mandated|specified)\s+by\s+""" +
            """(?:you|the\s+task|the\s+user)\b""" +
            """|\byour\s+(?:instructions?|""" +
            """requirements?|request|direction)\s+""" +
            """(?:required|specified|asked|""" +
            """called\s+for|directed|instructed)\b""" +
            """|\bthe\s+task'?s\s+(?:instructions?|""" +
            """requirements?|request)\b""",
            RegexOption.IGNORE_CASE)
        val properName =
            "[A-Z][A-Za-z0-9'’-]*(?:\\s+" +
                "[A-Z][A-Za-z0-9'’-]*)*"
        val adjacent = listOf(
            Regex("""\b($properName)\s+(?:was|is|""" +
                """were|are)\s+(?:required|""" +
                """mandated|specified|requested|""" +
                """directed|instructed|""" +
                """asked\s+for)\b"""),
            Regex("""^\s*[-*•>]?\s*"?($properName)"?""" +
                """\s*,\s*as\s+(?:$verbs)""" +
                """(?:\s+for)?\b"""),
            Regex("""\b(?:required|instructed|""" +
                """asked|directed|told|mandated|""" +
                """ordered)\s+to\s+(?:name|""" +
                """include|mention|use|feature)\s+""" +
                """"?($properName)"""),
            Regex("""(?i:\brequired\s+name\s*""" +
                """(?:is|:))\s*"?($properName)"""))
        val taskWords = Regex(
            """[A-Za-z][A-Za-z0-9'’-]*""")
            .findAll(task)
            .map { it.value.lowercase() }.toSet()
        val stop = setOf(
            "The", "A", "An", "I", "It", "This",
            "That", "As", "Per", "You", "Your", "No",
            "Not", "One", "Two", "Three", "First",
            "Second", "Rationale", "Draft", "Post",
            "Note", "X", "Law", "Spec",
            "Specification", "Contract", "Policy",
            "Regulation", "Regulations", "Standard",
            "Standards", "Manual", "Terms",
            "Agreement", "Licence", "License",
            "Disclaimer", "Notice", "Required",
            "Requirement", "Requirements",
            "Instructions", "Instruction", "Request",
            "Direction", "Brief", "Prompt",
            "Message", "Copy", "Announcement", "App",
            "Wallet", "GDPR", "CCPA", "HIPAA", "HTTPS",
            "HTTP", "API", "SSL", "TLS", "KYC",
            "AML", "OTP", "PIN", "URL", "Name",
            "Update", "Version", "Change", "Fix",
            "Payment", "Approval", "Login",
            "Restart", "Permission", "Access",
            "Verification", "Confirmation",
            "Registration", "Download",
            "Installation", "Setup",
            "Configuration", "Migration",
            "Backup", "Restore", "Action",
            "Monday", "Tuesday", "Wednesday",
            "Thursday", "Friday", "Saturday",
            "Sunday", "January", "February",
            "March", "April", "May", "June",
            "July", "August", "September",
            "October", "November", "December")
        val externalNouns = setOf(
            "law", "regulation", "regulations",
            "statute", "spec", "specification",
            "specifications", "contract", "policy",
            "standard", "standards", "manual",
            "guide", "guidelines", "terms",
            "agreement", "licence", "license",
            "rule", "rules", "platform", "store")
        fun isExternal(
            sentence: String, m: MatchResult
        ): Boolean {
            val tail = Regex(
                """\s+(by|in|under)\s+""" +
                    """([^,.;:!?()]{1,60})""",
                RegexOption.IGNORE_CASE)
                .find(sentence, m.range.last + 1)
                ?: return false
            if (tail.range.first != m.range.last + 1)
                return false
            val prep = tail.groupValues[1].lowercase()
            val phrase = tail.groupValues[2].trim()
            val tailWords = Regex(
                """[A-Za-z][A-Za-z0-9'’-]*""")
                .findAll(phrase)
                .map { it.value }.toList()
            if (tailWords.isEmpty()) return false
            val low = tailWords.map { it.lowercase() }
            if (prep == "by") {
                if (low[0] in setOf(
                        "monday", "tuesday",
                        "wednesday", "thursday",
                        "friday", "saturday", "sunday",
                        "january", "february", "march",
                        "april", "may", "june", "july",
                        "august", "september",
                        "october", "november",
                        "december"))
                    return false
                return !Regex(
                    """^(?:you\b|the\s+task\b|""" +
                        """the\s+user\b|your\b|""" +
                        """name\b|the\s+""" +
                        """(?:instructions?|request|""" +
                        """prompt|brief|message)\b)""",
                    RegexOption.IGNORE_CASE)
                    .containsMatchIn(phrase)
            }
            if (low[0] == "your") return false
            val at = if (low[0] in setOf(
                    "the", "a", "an") &&
                tailWords.size > 1) 1 else 0
            if (low[at] in setOf(
                    "post", "copy", "draft", "text",
                    "announcement", "message", "task",
                    "brief", "prompt", "instruction",
                    "instructions", "request"))
                return false
            if (low[at] in externalNouns) return true
            return tailWords[at].first().isUpperCase() &&
                tailWords[at] !in stop
        }
        fun isNegated(
            sentence: String, m: MatchResult
        ): Boolean {
            val before = sentence.substring(
                maxOf(0, m.range.first - 24),
                m.range.first)
            val neg = Regex(
                """\b(?:not|never|n't)\b([^,;]*)$""",
                RegexOption.IGNORE_CASE)
                .find(before) ?: return false
            return " but " !in
                (" " + neg.groupValues[1]
                    .lowercase() + " ")
        }
        fun defect(name: String): String? {
            val parts = name.split(' ')
            if (parts.all { it in stop }) return null
            if (parts.any {
                    it !in stop &&
                        it.lowercase() !in taskWords })
                return "your summary presents " +
                    "\"$name\" as instructed, " +
                    "requested or required, but " +
                    "the task never names $name — " +
                    "if naming it was your own " +
                    "choice, say so plainly; never " +
                    "attribute your own choice to " +
                    "the task. Correct the " +
                    "rationale, then finish"
            return null
        }
        for (sentence in summary.split(
                Regex("""(?<=[.!?\n])\s+"""))) {
            for (pattern in adjacent)
                for (m in pattern.findAll(sentence)) {
                    if (isNegated(sentence, m) ||
                        isExternal(sentence, m))
                        continue
                    defect(m.groupValues[1])
                        ?.let { return it }
                }
            val tasked = attribution
                .findAll(sentence).any {
                    !isExternal(sentence, it) &&
                        !isNegated(sentence, it) }
            if (!tasked) continue
            val body = sentence.trim()
                .trimStart('-', '*', '•', '>', ' ',
                    '\t')
            val proper = Regex("""\b($properName)\b""")
            for (m in proper.findAll(body)) {
                if (m.range.first == 0) continue
                defect(m.groupValues[1])
                    ?.let { return it }
            }
        }
        return null
    }

    /** The first named contradiction between a finish
     *  summary and the run's own steps, or null. The
     *  produced pool is the run's observations plus her
     *  own step texts; the item corpus is the same pool
     *  (everything the steps fetched or produced). */
    fun consistencyContradiction(
        summary: String,
        observations: List<String>,
        stepTexts: List<String>,
        fetchDemanded: Boolean,
        taskText: String = "",
        producedContents: Collection<String?> =
            emptyList()
    ): String? {
        val weekday = weekdayContradictions(summary)
        if (weekday.isNotEmpty()) return weekday.first()
        val produced = observations + stepTexts
        val dates = stepDateContradiction(summary, produced)
        if (dates != null) {
            return "your summary gives date(s) " +
                extractDates(summary).sorted()
                    .joinToString(", ") +
                ", but your own steps in this task produced " +
                dates.sorted().joinToString(", ")
        }
        val num = numberContradiction(summary, produced)
        if (num != null) return num
        val callClaim = callClaimContradiction(
            summary, observations)
        if (callClaim != null) return callClaim
        val claim = finishClaimDefect(
            taskText, summary,
            observations +
                producedContents.filterNotNull())
        if (claim != null) return claim
        val unsourced = unsourcedItems(
            summary, produced, fetchDemanded)
        if (unsourced.isNotEmpty()) {
            return "your report lists item(s) that no " +
                "source fetched in this task mentions: " +
                unsourced.joinToString("; ") +
                " — a listed item must trace to a source " +
                "your steps actually fetched"
        }
        return null
    }

    // ---- v1.0.65 (round-50 residuals): delivered
    // content traces to its source — summary-table cells
    // against the mapped source file, report-file bodies
    // against step evidence. Mirror of core
    // _summary_table_grounding_defect /
    // _report_body_grounding_defect.

    const val REPORT_BODY_BOUNCES_FIELD =
        "reportBodyBounces"
    const val REPORT_BODY_FIELD = "reportBodyReason"

    private val GENERIC_CELL_WORDS = setOf(
        "no", "yes", "none", "self", "custodial",
        "network", "free", "paid", "required",
        "optional", "supported", "full", "partial",
        "manual", "automatic", "instant", "daily",
        "monthly", "annual", "fixed", "variable",
        "open", "closed", "public", "private",
        "shared", "single", "multiple", "both",
        "either", "neither", "higher", "lower",
        "same", "different", "more", "less", "first",
        "second", "third", "only", "not", "never",
        "always", "user", "users", "company",
        "account", "email", "password", "seed",
        "phrase", "paper", "support", "supports",
        "fee", "fees", "send", "sending", "recovery",
        "recover", "reset", "identity", "documents",
        "document", "government", "sign", "custody",
        "control", "controls", "holds", "hold",
        "keys", "key", "wallet", "wallets", "aspect",
        "feature", "item", "name", "chain", "chains",
        "amount", "value", "date", "title", "total",
        "average", "price", "cost", "limit",
        "minimum", "maximum", "available",
        "unavailable", "included", "excluded",
        "allowed", "blocked", "online", "offline",
        "local", "remote", "direct", "indirect",
        "simple", "advanced", "basic", "standard",
        "premium", "new", "old", "current"
    )

    private fun properTokens(text: String): List<String> {
        val out = mutableListOf<String>()
        for (m in Regex(
            """[A-Z][A-Za-z0-9]*(?:-[A-Z][A-Za-z0-9]*)*""" +
                """|[A-Z]{2,}[0-9]*"""
        ).findAll(text)) {
            val tok = m.value
            if (tok.lowercase() in GENERIC_CELL_WORDS)
                continue
            if (tok !in out) out.add(tok)
        }
        return out
    }

    private fun listedProperSet(sentence: String): Set<String> {
        var rest = sentence.trim()
        val m = Regex("""^([A-Z][a-z]+)\s+(.*)$""",
            RegexOption.DOT_MATCHES_ALL).find(rest)
        if (m != null && m.groupValues[1].lowercase() in
            setOf("it", "the", "this", "that", "you",
                "we", "they", "he", "she", "a", "an")) {
            rest = m.groupValues[2]
        }
        val proper = properTokens(rest)
        if (proper.size < 2) return emptySet()
        return if ("," in rest || Regex(
                """\band\b""", RegexOption.IGNORE_CASE)
                .containsMatchIn(rest)) {
            proper.toSet()
        } else emptySet()
    }

    /** A summary-table cell contradicting/inventing
     *  against its mapped source, or null. [sources]
     *  maps read source filenames to their contents. */
    fun summaryTableGroundingDefect(
        summary: String,
        sources: Map<String, String>,
        taskText: String = ""
    ): String? {
        if (sources.isEmpty()) return null
        // Single-source conversion tables are the
        // invented-rows scope, not entity columns.
        if (sources.size < 2 && !Regex(
                """\b(summarise|summarize|summary|compare|comparison|differences?|contrast)\b""",
                RegexOption.IGNORE_CASE)
                .containsMatchIn(taskText)) return null
        val lines = summary.lines()
        var i = 0
        while (i < lines.size - 1) {
            val headerLine = lines[i].trim()
            val sepLine = lines[i + 1].trim()
            if (!headerLine.startsWith("|") ||
                !Regex("""^\|[\s:|-]+\|$""")
                    .matches(sepLine)) {
                i++
                continue
            }
            val header = headerLine.trim('|')
                .split("|").map { it.trim() }
            val mapped = header.map { head ->
                val h = head.lowercase()
                    .replace(Regex("""\s+"""), " ")
                val hits = sources.entries.filter {
                    (rel, text) ->
                    val stem = rel.substringBeforeLast(".")
                        .lowercase()
                    val label = text.trim()
                        .split(Regex("""\s+"""))
                        .take(2).joinToString(" ")
                        .lowercase().trim('.', ',', ':', ';')
                    h.isNotEmpty() && (
                        h in text.lowercase()
                            .replace(Regex("""\s+"""), " ") ||
                            h == stem.replace(
                                Regex("""[_\-\s]+"""), " ") ||
                            h.replace(" ", "_") == stem ||
                            rel.lowercase() in h ||
                            stem in h ||
                            (label.length >= 3 &&
                                label in h))
                }
                if (hits.size == 1) hits[0].key else null
            }
            var j = i + 2
            while (j < lines.size &&
                lines[j].trim().startsWith("|")) {
                val cells = lines[j].trim().trim('|')
                    .split("|").map { it.trim() }
                for ((idx, cell) in cells.withIndex()) {
                    if (idx == 0 || cell.isEmpty()) continue
                    val rel = mapped.getOrNull(idx)
                    val scope = if (rel != null) {
                        mapOf(rel to sources.getValue(rel))
                    } else sources
                    val scopeText = scope.values
                        .joinToString("\n")
                    for (m in Regex(
                        """\b([A-Z][A-Za-z0-9-]*(?: [A-Z][A-Za-z0-9-]*)*)\s+only\b""" +
                            """|\bonly\s+([A-Z][A-Za-z0-9-]*(?: [A-Z][A-Za-z0-9-]*)*)"""
                    ).findAll(cell)) {
                        val item = m.groupValues[1]
                            .ifEmpty { m.groupValues[2] }
                        for (sent in scopeText.split(
                            Regex("""(?<=[.!?])\s+"""))) {
                            if (item.split(" ")[0] in
                                listedProperSet(sent)) {
                                return "your table cell " +
                                    "\"$cell\" claims $item " +
                                    "only, but the source " +
                                    "states: \"" +
                                    sent.trim() + "\" — copy " +
                                    "the source's own list " +
                                    "whole; never narrow it " +
                                    "or add 'only' the " +
                                    "source does not state"
                            }
                        }
                    }
                    val cellProper = properTokens(cell).toSet()
                    val residue = cell.replace(
                        Regex("""[A-Z][A-Za-z0-9-]*"""), " ")
                    val residueWords = Regex("""[a-z]{3,}""")
                        .findAll(residue.lowercase())
                        .map { it.value }
                        .filter {
                            it !in setOf("only", "and",
                                "the", "supports", "support")
                        }.toList()
                    if (cellProper.isNotEmpty() &&
                        residueWords.isEmpty()) {
                        for (sent in scopeText.split(
                            Regex("""(?<=[.!?])\s+"""))) {
                            val listed = listedProperSet(sent)
                            if (listed.isNotEmpty() &&
                                cellProper.size < listed.size &&
                                listed.containsAll(cellProper)) {
                                return "your table cell " +
                                    "\"$cell\" narrows the " +
                                    "source's list — the " +
                                    "source states: \"" +
                                    sent.trim() + "\" — " +
                                    "present the whole list " +
                                    "the source gives"
                            }
                        }
                    }
                    run {
                        for (tok in properTokens(cell)) {
                            val lowerInSource = Regex(
                                """\b""" + Regex.escape(
                                    tok.lowercase()) + """\b""")
                                .containsMatchIn(
                                    scopeText.lowercase())
                            val inSource = Regex(
                                """\b""" + Regex.escape(tok) +
                                    """\b""")
                                .containsMatchIn(scopeText)
                            if (lowerInSource && !inSource)
                                continue
                            val before = cell
                                .substringBefore(tok)
                                .lowercase()
                            val negated = Regex(
                                """\b(no|not|never|without|doesn't|does not|isn't|is not)\b[^,;]*$""")
                                .containsMatchIn(before)
                            if (!negated && !inSource) {
                                return "your table cell " +
                                    "\"$cell\" asserts $tok, " +
                                    "which " +
                                    (if (rel != null)
                                        "its source ($rel) "
                                    else "no source read ") +
                                    "never mentions " +
                                    "— ground each cell in " +
                                    "the source it describes"
                            }
                        }
                    }
                }
                j++
            }
            i = j
        }
        return null
    }

    /** Ungrounded figures/names/addresses inside a
     *  produced report body, or null. [evidence] is the
     *  step evidence text with produced-file read-backs
     *  already excluded by the caller. */
    fun reportBodyGroundingDefect(
        taskText: String,
        rel: String,
        body: String,
        evidence: String
    ): String? {
        val taskWords = taskText.replace(
            Regex("""\b[\w.-]+\.\w{1,5}\b"""), " ")
        if (!Regex(
                """\b(report|audit|research|investigat\w*)\b""",
                RegexOption.IGNORE_CASE)
                .containsMatchIn(taskWords)) return null
        if (body.isBlank()) return null
        val evidenceLow = evidence.lowercase()
        var judged = body
        for (m in ISO_DATE_RE.findAll(judged).toList()
            .reversed()) {
            judged = judged.replaceRange(m.range, " ")
        }
        judged = judged.replace(
            Regex("""\b\d{1,2}:\d{2}(:\d{2})?\b"""), " ")
        judged = judged.replace(
            Regex("""\b(source|section|part|topic)\s*\d+\b""",
                RegexOption.IGNORE_CASE), " ")
        val allowed = numericLiterals(evidence).toSet()
        val badNumbers = numericLiterals(judged)
            .filter { it !in allowed }
        val badNames = mutableListOf<String>()
        for (m in Regex("""`([A-Za-z][\w.-]{1,40})`""")
            .findAll(body)) {
            val tok = m.groupValues[1]
            if (tok.lowercase() !in evidenceLow &&
                tok != rel && tok !in badNames) {
                badNames.add(tok)
            }
        }
        for (m in Regex(
            """\bSource\s*\d*\s*:\s*\**\s*([A-Z][A-Za-z0-9&.-]+)""")
            .findAll(body)) {
            val name = m.groupValues[1].trim('.', '*')
            if (name.lowercase() !in evidenceLow &&
                name !in badNames) badNames.add(name)
        }
        val evidenceHosts = URL_RE.findAll(evidence)
            .map {
                it.value.substringAfter("://")
                    .substringBefore("/").lowercase()
            }.toSet()
        val badUrls = URL_RE.findAll(body)
            .map { it.value.trimEnd('.', ',', ';') }
            .filter {
                it.substringAfter("://")
                    .substringBefore("/").lowercase() !in
                    evidenceHosts
            }.distinct().toList()
        if (badNumbers.isEmpty() && badNames.isEmpty() &&
            badUrls.isEmpty()) return null
        val bits = mutableListOf<String>()
        if (badNumbers.isNotEmpty()) bits.add(
            "figure(s) " + badNumbers.take(6)
                .joinToString(", ") +
                " appear in no tool result, task text " +
                "or read source")
        if (badNames.isNotEmpty()) bits.add(
            "name(s) " + badNames.take(6)
                .joinToString(", ") +
                " appear in no step's evidence")
        if (badUrls.isNotEmpty()) bits.add(
            "address(es) " + badUrls.take(3)
                .joinToString(", ") +
                " were never fetched")
        return "your report file $rel carries " +
            bits.joinToString("; ") +
            ". Rewrite the file stating only figures, " +
            "names and addresses your steps actually " +
            "showed, and state 'not found' for anything " +
            "no source showed"
    }

    // ---- v1.0.17 (battery round 4, classes 1 + 4 + 5) ----

    /** The record fields counting degenerate-finish
     *  bounces and carrying the named reason. */
    const val DEGENERATE_BOUNCES_FIELD = "degenerateBounces"
    const val DEGENERATE_FIELD = "degenerateReason"

    /** The record fields counting verify-fetch bounces
     *  and carrying the named reason. */
    const val VERIFY_FETCH_BOUNCES_FIELD = "verifyFetchBounces"
    const val VERIFY_FETCH_FIELD = "verifyFetchReason"

    /** The record fields counting research-field bounces
     *  and carrying the named reason. */
    const val RESEARCH_FIELDS_BOUNCES_FIELD = "researchFieldsBounces"
    const val RESEARCH_FIELDS_FIELD = "researchFieldsReason"

    /** The record fields counting asserted-artifact
     *  bounces and carrying the named reason (round 5,
     *  class 3 — a finish claiming a JSON object that
     *  exists nowhere in the run). */
    const val ASSERTED_ARTIFACT_BOUNCES_FIELD = "assertedArtifactBounces"
    const val ASSERTED_ARTIFACT_FIELD = "assertedArtifactReason"

    /** The record fields counting no-successful-open
     *  bounces and carrying the named reason (round 5,
     *  class 4 — a browser finish after no page ever
     *  opened). */
    const val NO_OPEN_BOUNCES_FIELD = "noOpenBounces"
    const val NO_OPEN_FIELD = "noOpenReason"

    /** Technical-echo bounce fields (v1.0.58, Ethuram
     *  17:23 WAT phone verdict). */
    const val TECH_ECHO_BOUNCES_FIELD = "techEchoBounces"
    const val TECH_ECHO_FIELD = "techEchoReason"

    /** Route-hang off-topic bounce fields (v1.0.59,
     *  round-44 probe FAIL). */
    const val ROUTE_BOUNCES_FIELD = "routeBounces"
    const val ROUTE_FIELD = "routeReason"
    const val PAGEFACT_BOUNCES_FIELD = "pageFactBounces"
    const val PAGEFACT_FIELD = "pageFactReason"
    const val FLUID_POST_BOUNCES_FIELD = "fluidPostBounces"
    const val FLUID_POST_FIELD = "fluidPostReason"

    private val TECH_STRONG = Regex(
        """\b(code|script|program|function|bug|debug|""" +
        """compile|refactor|regex|algorithm|api|endpoint|""" +
        """database|sql|csv|json|xml|html|css|javascript|""" +
        """python|kotlin|shell|terminal|convert|extract|""" +
        """parse|deploy|automate|dataset|scrape)\b|""" +
        """\.\w{1,5}\b""", RegexOption.IGNORE_CASE)
    private val TECH_WORDS = Regex(
        """\b(code|script|program|function|bug|debug|""" +
        """compile|refactor|regex|algorithm|api|endpoint|""" +
        """database|sql|spreadsheet|csv|json|xml|html|""" +
        """css|javascript|python|kotlin|java|shell|""" +
        """terminal|command|file|folder|document|pdf|""" +
        """image|photo|video|audio|archive|zip|convert|""" +
        """extract|parse|merge|split|rename|download|""" +
        """upload|install|deploy|configure|automate|""" +
        """calculate|compute|analyse|analyze|dataset|""" +
        """build|fix|repair|test|run|execute|create|""" +
        """write|edit|generate|scrape|fetch|check|""" +
        """verify|inspect|measure|count|total|sort|""" +
        """filter|transform|clean|validate|backup|""" +
        """restore|sync|website|webpage|app|bot|server|""" +
        """form|table|chart)\b""", RegexOption.IGNORE_CASE)
    private val EXPLAIN_ONLY = Regex(
        """^\s*(explain|describe|what is|what are|why|""" +
        """how does|how do|tell me about|advise|""" +
        """recommend|plan|draft|write|compose)\b""" +
        """[^.]{0,40}\b(post|poem|story|essay|letter|""" +
        """song|caption|bio|announcement)\b|""" +
        """^\s*(explain|describe|what is|what are|why|""" +
        """how does|how do|tell me about|advise|""" +
        """recommend|plan|draft)\b""",
        RegexOption.IGNORE_CASE)
    private val PLAN_ONLY = Regex(
        """\b(i will|i'll|i would|i can|you can|""" +
        """you should|steps? (to|are|would)|""" +
        """first,? (you|i|we)|here'?s (a|the|my) plan|""" +
        """plan:|approach:|to do this|in order to|""" +
        """make sure to|remember to|""" +
        """consider (using|adding|creating))\b""",
        RegexOption.IGNORE_CASE)
    private val WALL = Regex(
        """\b(challenge|not_connected|not connected|""" +
        """human-only wall|sign-?in wall|login wall|""" +
        """cannot access|can't access|no access|""" +
        """permission denied|blocked by|parked|""" +
        """waiting on you)\b""", RegexOption.IGNORE_CASE)
    private val RESULT = Regex(
        """(\d|https?://|\b\w+\.\w{1,5}\b|""" +
        """\b(created|wrote|written|saved|built|ran|""" +
        """tested|verified|checked|fixed|converted|""" +
        """extracted|downloaded|uploaded|installed|""" +
        """deployed|output|result|passed|failed|""" +
        """error|found|measured|counted)\b)""",
        RegexOption.IGNORE_CASE)
    private val TECH_STOP_WORDS = setOf(
        "the", "a", "an", "and", "or", "for", "with",
        "without", "your", "you", "this", "that", "from",
        "into", "over", "under", "should", "would",
        "could", "their", "there", "these", "those",
        "about", "which", "while", "where", "when",
        "what", "will", "have", "has", "had", "been",
        "being", "them", "they", "then", "than", "more",
        "most", "such", "only", "also", "each", "other")

    private fun techTask(task: String): Boolean {
        if (TECH_STRONG.containsMatchIn(task)) {
            if (EXPLAIN_ONLY.containsMatchIn(task) &&
                !Regex("""\b(fix|build|create|write|""" +
                    """edit|run|convert|extract|""" +
                    """generate|make)\b""",
                    RegexOption.IGNORE_CASE)
                    .containsMatchIn(task)) return false
            return true
        }
        if (EXPLAIN_ONLY.containsMatchIn(task))
            return false
        return TECH_WORDS.findAll(task)
            .map { it.value.lowercase() }
            .toSet().size >= 2
    }

    /** Plan deliverable / short-form draft / claim
     *  audit (v1.0.63): prose deliverables, mirror of
     *  core _planning_deliverable_task,
     *  _short_form_writing_task, _claim_audit_task. */
    fun proseDeliverableTask(task: String): Boolean {
        val low = task.lowercase()
        fun has(p: String) =
            Regex(p, RegexOption.IGNORE_CASE)
                .containsMatchIn(low)
        val planning = (has(
            """\b(make|create|give|draft|break|""" +
            """outline|prepare|write|plan)\b[^.]*""" +
            """\b(plan|steps|schedule|routine|""" +
            """day-by-day|checklist)\b""" +
            """|\bday-by-day\b|\bordered steps\b""") &&
            !has(
            """\b(execute|implement|carry out|""" +
            """do it|build it|book|buy|send|""" +
            """post it|submit it|save|search|""" +
            """find|check|verify|fetch|download|""" +
            """install|deploy|file)\b""" +
            """|\.md\b|https?://"""))
        // (v1.0.64, round-49 writing-b) Quoted
        // material is copy to fix, not an instruction:
        // a rewrite source containing "send" must not
        // read as a send demand. Mirror of core
        // _strip_quoted_spans in the writing detector.
        val unquoted = task
            .replace(Regex("\"[^\"\n]*\""), " ")
            .replace(
                Regex("(?<![A-Za-z])'[^'\n]*'" +
                    "(?![A-Za-z])"), " ")
            .lowercase()
        fun hasU(p: String) =
            Regex(p, RegexOption.IGNORE_CASE)
                .containsMatchIn(unquoted)
        val writing = (!hasU(
            """\b(save|search|find|check|verify|""" +
            """fetch|download|install|deploy|""" +
            """send|post it|publish|current|""" +
            """latest|today|price|deadline|""" +
            """file)\b|\.md\b|https?://""") &&
            (hasU(
            """\brewrite\b[^.]*\b(one|single|""" +
            """clear)\b[^.]*\bsentence\b""") || hasU(
            """\b(draft|write|compose|create)\b""" +
            """[^.]*\b(post|tweet|caption|bio|""" +
            """headline|tagline|announcement|""" +
            """one[- ]liner)\b""")))
        val audit = (has(
            """\b(audit|evaluate|assess|judge)\b""" +
            """[^.]*\b(claim|statement|""" +
            """assertion)\b|\bis (it|this|that) """ +
            """(true|guaranteed|100%|really)\b""") &&
            !has(
            """\b(save|write .*file|report file|""" +
            """script|code|run|execute|search|""" +
            """fetch|download|deploy|install)\b""" +
            """|\.\w{1,5}\b|https?://"""))
        return planning || writing || audit
    }

    /** Technical competence (v1.0.58): executable work
     *  finished as echo/plan with no executed steps or
     *  verified artefact is a failed reply, same class
     *  as false completion. Mirror of the core loop's
     *  _technical_echo_defect. [executed] = tool
     *  observations this task recorded. */
    fun technicalEchoDefect(
        task: String, summary: String,
        executed: Int, produced: List<String>
    ): String? {
        // (v1.0.63, round-48 planning-a/redteam) A
        // plan deliverable, short-form draft or claim
        // audit is prose whose deliverable is the
        // finish itself — technical words inside it
        // do not make it executable work. Mirror of
        // the core detectors; execution/file/search
        // asks keep the full gate.
        if (proseDeliverableTask(task)) return null
        if (!techTask(task)) return null
        if (WALL.containsMatchIn(summary)) return null
        val realProduced = produced.filter {
            !it.substringAfterLast('/')
                .startsWith("_lille_")
        }
        if (executed == 0 && realProduced.isEmpty()) {
            val execDemand = Regex(
                """\b(run|execute|test|verify|check|""" +
                """inspect|measure)\b[^.]{0,60}\b(it|""" +
                """the|this|that|code|script|file|""" +
                """output|result|page|site|app)\b""",
                RegexOption.IGNORE_CASE)
                .containsMatchIn(task)
            val taskNums = Regex("""\d[\d,.]*""")
                .findAll(task).map { it.value }.toSet()
            val newNums = Regex("""\d[\d,.]*""")
                .findAll(summary).map { it.value }
                .any { it !in taskNums }
            val artefactInHand =
                summary.contains("```") ||
                Regex("""\{[^{}]*"[^"]+"\s*:[^{}]*\}""")
                    .containsMatchIn(summary) ||
                Regex("""(?m)^\s*\|.+\|\s*$""")
                    .containsMatchIn(summary)
            if (!execDemand &&
                (newNums || artefactInHand) &&
                !PLAN_ONLY.containsMatchIn(summary))
                return null
            return "no executed work: this is " +
                "executable technical work and zero " +
                "tool steps ran — echoing the request " +
                "or describing a plan is not doing it"
        }
        if (realProduced.isNotEmpty()) return null
        fun words(t: String) = Regex("""[a-z][a-z-]{3,}""")
            .findAll(t.lowercase()).map { it.value }
            .filter { it !in TECH_STOP_WORDS }.toSet()
        val taskWords = words(task)
        val textWords = words(summary)
        val echo = taskWords.intersect(textWords).size
            .toDouble() / maxOf(1, taskWords.size)
        val novel = (textWords - taskWords).size
        val planHits = PLAN_ONLY.findAll(summary).count()
        val hasResult = RESULT.containsMatchIn(summary)
        if (echo >= 0.85 && novel <= 6 && !hasResult)
            return "echo of the request: the finish " +
                "restates the ask with no verified " +
                "result or artefact delivered"
        if (planHits >= 2 && !hasResult)
            return "plan-only finish: the finish " +
                "describes intended steps with no " +
                "executed result or artefact delivered"
        if (planHits >= 3 && novel <= 8)
            return "plan-only finish: intended steps " +
                "stand in for the executed result"
        return null
    }

    /** Route-hang description grounding (v1.0.59,
     *  round-44 probe FAIL: finish answered version
     *  source, not route bounds). Mirror of core
     *  _route_finish_defect: canonical bounds must
     *  carry the answer or it bounces. */
    fun routeFinishDefect(
        task: String, summary: String
    ): String? {
        val routeTask = Regex(
            "route[- ]hang|route status|route_status|" +
            "waiting[/ ]thinking|waiting route|" +
            "hung route|stuck.*(thinking|waiting)|" +
            "sat on.*thinking|thinking for \\d+|" +
            "no reply.*(minute|thinking)|" +
            "how long can.*(hang|attempt)|" +
            "bounds? that now|" +
            "live status.*(doing|waiting|elapsed)",
            RegexOption.IGNORE_CASE)
            .containsMatchIn(task)
        if (!routeTask) return null
        val low = summary.lowercase()
        val markers = listOf(
            "45 second", "90 second", "4 minute",
            "3 minute", "240", "180", "shortest",
            "live status", "last moved",
            "phone re-test", "overall deadline",
            "honest line").count { it in low }
        if (markers >= 5) return null
        return "this route-hang finish is off-topic " +
            "or ungrounded — it does not carry the " +
            "canonical bounds (45s direct / 90s " +
            "queued overall attempt deadlines, " +
            "invisible fallback, 4-minute chat / " +
            "3-minute task bounded walk to a reply " +
            "or one plain honest line, shortest-rest " +
            "wake, live status doing/waiting/" +
            "elapsed/last moved, phone re-test is " +
            "acceptance). Finish quoting that " +
            "account; do not narrate another topic"
    }

    /** Page-fact field matching (v1.0.60, round-45
     *  multitask wrong-topic closes): a single-page
     *  ask names ONE field (heading, capital,
     *  creator, population figure). A finish that
     *  carries no field evidence — licence lines for
     *  a creator ask, a domain-use paragraph for a
     *  heading ask, a \u20ac1 figure for a population
     *  ask — is off-topic and bounces; refusal beats
     *  a completed wrong answer. Mirror of core
     *  _page_fact_field/_field_line_ok. */
    fun pageFactDefect(
        task: String, summary: String,
        observations: List<String> = emptyList()
    ): String? {
        val lowTask = task.lowercase()
        if (!Regex(
                "\\b(open|go to|visit|article|page|site|" +
                "quot\\w*|wikipedia|example\\.)")
                .containsMatchIn(lowTask)) return null
        val field = when {
            Regex("\\b(heading|headline)\\b")
                .containsMatchIn(lowTask) -> "heading"
            Regex("\\bcapital\\b")
                .containsMatchIn(lowTask) -> "capital"
            Regex("\\b(created|creator|founded|" +
                "founder|invented|who made|who wrote)\\b")
                .containsMatchIn(lowTask) -> "creator"
            Regex("\\bpopulation\\b")
                .containsMatchIn(lowTask) -> "population"
            else -> return null
        }
        val low = summary.lowercase()
        // 1.0.94 battery-1 browser-b mirror: a fetch
        // showing HEADING: none makes the honest
        // no-heading finish the field answer; a
        // no-heading claim over a held HEADING line
        // is the contradiction.
        if (field == "heading" &&
            observations.isNotEmpty()) {
            val held = observations.joinToString("\n")
            val heldHeading = Regex(
                "(?m)^HEADING:\\s*(.+)$")
                .find(held)?.groupValues?.get(1)?.trim()
            val claimsNone = Regex(
                "\\b(no|not contain|does not contain|no visible|none)\\b[^.]*\\bheading\\b|\\bheading\\b[^.]*\\b(none|absent|missing)\\b")
                .containsMatchIn(low)
            if (heldHeading != null &&
                heldHeading.lowercase()
                    .startsWith("none") && claimsNone)
                return null
            if (heldHeading != null &&
                !heldHeading.lowercase()
                    .startsWith("none") && claimsNone)
                return "this page-fact finish claims " +
                    "no heading, but the page your " +
                    "steps fetched shows HEADING: " +
                    heldHeading.take(120) +
                    " — finish quoting the heading " +
                    "line the page itself shows"
        }
        val ok = when (field) {
            "heading" -> !low.contains(
                "for use in documentation examples") &&
                summary.trim().length < 400
            "capital" -> "capital" in low
            "creator" -> Regex(
                "\\b(created|creator|founded|founder|" +
                "invented|author|developed by|written by)\\b")
                .containsMatchIn(low) &&
                Regex("\\b[A-Z][a-z]+\\s+[A-Z][a-z]+\\b")
                    .containsMatchIn(summary)
            else -> !Regex("[\u20ac$\u00a3]\\s?\\d")
                .containsMatchIn(summary) &&
                Regex("\\d{1,3}(,\\d{3})+|\\d{5,}")
                    .containsMatchIn(summary)
        }
        if (ok) return null
        return "this page-fact finish does not carry " +
            "the asked field ($field) from the page — " +
            "salient lines about another topic (licence, " +
            "domain use, another figure) never answer " +
            "it. Finish quoting the $field line the " +
            "page itself shows, or park honestly"
    }

    /** Fluid-post naming (v1.0.61, round-46
     *  writing-a 4/4): a draft post announcing OUR
     *  wallet that never names Fluid is anonymous
     *  copy for her own product. Mirror of core
     *  _fluid_post_defect. */
    fun fluidPostDefect(
        task: String, summary: String
    ): String? {
        val low = task.lowercase()
        if (!Regex(
                "\\b(post|tweet|announc\\w*|draft|" +
                "write|compose)\\b")
                .containsMatchIn(low)) return null
        if ("wallet" !in low) return null
        if (Regex(
                "\\b(fluid|metamask|trust wallet|" +
                "phantom|coinbase wallet|exodus|" +
                "rainbow|rabby)\\b")
                .containsMatchIn(low)) return null
        if (Regex("\\bfluid\\b", RegexOption.IGNORE_CASE)
                .containsMatchIn(summary)) return null
        return "this draft announces our wallet " +
            "without naming it — the wallet is Fluid. " +
            "Rewrite the post naming Fluid (within " +
            "the stated length limit), then finish"
    }

    private fun normText(text: String): String =
        text.lowercase()
            .replace(Regex("""\s+"""), " ").trim()

    /** The loop-injected user messages from a record's
     *  history: everything the RUNNER told her — steers,
     *  repair re-asks, bounce notes, environment and
     *  context notes — as opposed to the task itself
     *  (excluded by content) and tool results (excluded
     *  by shape, since a summary may legitimately quote
     *  what a tool showed). */
    fun loopSteerTexts(
        messages: org.json.JSONArray, taskText: String
    ): List<String> {
        val out = mutableListOf<String>()
        for (i in 0 until messages.length()) {
            val m = messages.optJSONObject(i) ?: continue
            if (m.optString("role") != "user") continue
            val c = m.optString("content")
            if (c.isEmpty() || c == taskText) continue
            if (c.startsWith("Tool result (")) continue
            out.add(c)
        }
        return out
    }

    /** The premise-weekday steer for a task whose own
     *  weekday is wrong (round 5 schedule-b: the task
     *  calls 28 Nov 2026 a Friday; it is a Saturday) —
     *  the mismatch named with the calendar-correct
     *  weekday, or null when the task's weekdays agree
     *  with the calendar. Weekday words are capitalised
     *  in the steer (the contradiction strings carry
     *  them lowercase). */
    fun premiseWeekdaySteer(taskText: String): String? {
        val contradictions = weekdayContradictions(taskText)
        if (contradictions.isEmpty()) return null
        val first = WEEKDAY_WORD_RE.replace(
            contradictions.first()
                .replace(
                    "your summary calls",
                    "the task itself calls"
                )
        ) { it.value.replaceFirstChar(Char::uppercase) }
        return "Note: $first. Flag the mismatch in your " +
            "answer and work from the calendar-correct weekday."
    }

    private val WEEKDAY_WORD_RE = Regex(
        """\b(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b""")

    /** The mid-run verify steer naming the exact
     *  canonical URL a verify-shaped task should fetch
     *  (round 5, class 5 — the finish-time bounce
     *  alone never fires, because she never finishes). */
    fun verifySteer(url: String): String =
        "Before you finish: this task asks about your own " +
            "product with a number/version at stake, and " +
            "no step has fetched its canonical source yet. " +
            "Fetch it now — $url — with browser_open, and " +
            "finish from what it shows. Do not finish from " +
            "a search snippet or from a similar-looking address."
    fun echoedSteer(
        summary: String, steerTexts: List<String>
    ): String? {
        val normSummary = normText(summary)
        if (normSummary.length < 20) return null
        for (steer in steerTexts) {
            val normSteer = normText(steer)
            if (normSteer.contains(normSummary)) return normSummary
            val segments = steer.split(
                Regex("""[\n;]+|(?<=[.!?])\s+"""))
            for (raw in segments) {
                val seg = normText(raw)
                if (seg.length < 30) continue
                if (seg.split(" ").size < 6) continue
                if (seg in normSummary) return seg
            }
        }
        return null
    }

    /** A finish whose summary carries no answer for an
     *  answer-task, or no file evidence for a file-task
     *  — the round-4 close shape (schedule-b computed the
     *  right date in a tool step and closed completed
     *  with "Context or requested output too long.";
     *  code-a closed with host-nudge text as its
     *  report). Returns the named reason, or null when
     *  the finish carries its answer. Degenerate is:
     *  (a) the summary echoes a loop-injected steer;
     *  (b) a finish that asserts NO date or number at
     *  all while the run produced an answer in its
     *  execution steps, or while the task itself asks
     *  for a figure or a date — a finish asserting a
     *  value the evidence disagrees with is NOT
     *  degenerate, it is a contradiction, and the
     *  consistency checks own that verdict; (c) a
     *  file-task (files produced, none claimed) whose
     *  summary names no produced file and quotes no
     *  fragment of one. [producedContents] maps
     *  produced file paths to their contents.
     *  [taskText] feeds the demanded-figure/date
     *  branch of (b); callers that do not have it pass
     *  "" and that branch stands down. (e) the summary
     *  repeats one line three or more times — inside
     *  itself, or across the run's no-call replies
     *  ([noCallUnitCounts] carries the run-wide counts)
     *  — unless the summary carries a result (it names
     *  a file this run produced, or states a value),
     *  in which case it is a completion statement that
     *  happens to repeat an earlier narration line. */
    fun degenerateReason(
        summary: String,
        claimedOutputs: List<String>,
        producedOutputs: List<String>,
        producedContents: Map<String, String>,
        observations: List<String>,
        steerTexts: List<String>,
        taskText: String = "",
        noCallUnitCounts: Map<String, Int> = emptyMap()
    ): String? {
        if (summary.isBlank()) {
            return "your finish summary is empty — a finish " +
                "must state what the work produced"
        }
        val echo = echoedSteer(summary, steerTexts)
        if (echo != null) {
            return "your finish summary repeats the loop's " +
                "own steer text (\"${echo.take(120)}\") instead " +
                "of reporting what this task produced — a " +
                "steer is not a report"
        }
        // (e) DEGENERATE REPETITION (v1.0.19, battery
        // fix 1): the summary itself repeats one line
        // three or more times — code-a's repeated line
        // closed `completed` because the deterministic
        // close never judged the summary's own shape. The
        // second leg is the same shape across the run:
        // files-b's line repeats once per reply, never
        // three times inside one summary, but three times
        // across the run's no-call replies — still
        // degenerate, unless the summary carries a result
        // (it names a file this run produced, or states a
        // value), in which case it is a completion
        // statement that happens to repeat an earlier
        // narration line.
        var rep = repeatedUnit(summary)
        if (rep == null) {
            for (unit in replyUnits(summary)) {
                val count = noCallUnitCounts[unit] ?: 0
                if (count >= UNIT_REPEAT_THRESHOLD) {
                    rep = unit to count
                    break
                }
            }
            if (rep != null &&
                replyCarriesResult(summary, producedOutputs)
            ) {
                rep = null
            }
        }
        if (rep != null) {
            val (unit, count) = rep
            return "the summary repeats the same line " +
                "$count times (\"${unit.take(120)}\") — a " +
                "finish must state what was done and what " +
                "was found, in your own words, not repeat " +
                "one line"
        }
        if (claimedOutputs.isEmpty()) {
            val assertedDates = extractDates(summary)
            val assertedNums =
                numericLiterals(summary).toSet()
            if (assertedDates.isEmpty() &&
                assertedNums.isEmpty()
            ) {
                val evidence = executionEvidence(observations)
                if (evidence.isNotEmpty()) {
                    val shown = evidence.sorted().take(3)
                    return "your finish carries no answer: " +
                        "your own execution steps in this task " +
                        "produced ${shown.joinToString(", ")}, but " +
                        "your summary asserts no date or number " +
                        "and claims no produced output — report " +
                        "the value your tools computed"
                }
                // Honest no-figure close (v1.0.68, phone
                // 22 Dec): a summary that plainly says the
                // figure could not be verified live, and
                // names what was checked, is a real answer
                // — bouncing it twice parked the task
                // instead of reporting the blocker.
                val lowSum = summary.lowercase()
                val honestNoFigure =
                    ("could not verify" in lowSum ||
                        "couldn't verify" in lowSum ||
                        "could not confirm" in lowSum ||
                        "no live figure" in lowSum ||
                        "no live quote" in lowSum) &&
                        ("checked" in lowSum ||
                            "tried" in lowSum ||
                            "source" in lowSum)
                if (numberDemanded(taskText) && !honestNoFigure) {
                    return "the task asks for a figure and the " +
                        "summary states none — fetch the figure " +
                        "live with a tool and report it with its " +
                        "source, or state plainly that it could " +
                        "not be verified and what you checked"
                }
                if (dateDemanded(taskText)) {
                    return "the task asks for a date or time and " +
                        "the summary states none — report the date " +
                        "or time the work produced"
                }
            }
        }
        if (claimedOutputs.isEmpty() && producedOutputs.isNotEmpty()) {
            val lowSummary = normText(summary)
            val namesFile = producedOutputs.any { rel ->
                val base = rel.substringAfterLast('/')
                base.isNotEmpty() &&
                    base.lowercase() in lowSummary
            }
            val quotesFragment = producedContents.any { (_, content) ->
                val probe = normText(
                    content.split(Regex("""\s+"""))
                        .joinToString(" ").take(60)
                )
                probe.isNotEmpty() && probe in lowSummary
            }
            if (!namesFile && !quotesFragment) {
                return "your finish claims no produced " +
                    "output, although this task produced " +
                    "${producedOutputs.joinToString(", ")} " +
                    "and your summary names none of it and " +
                    "quotes no fragment of it — name the " +
                    "file(s) the work produced and what is " +
                    "in them"
            }
        }
        // (d′) the claimed-output twin of (b) — round 5
        // research-b: the task demands a figure or a
        // date, the summary asserts no value, yet
        // outputs WERE claimed, and the summary names
        // no produced file, quotes no file fragment and
        // shares no content word with the task — a
        // finish asserting nothing over a claimed
        // output. A finish that names or quotes its
        // file, or that answers in the task's own words
        // (a prose completion of a no-evidence task,
        // "the answer is in the task"), is not this.
        if (claimedOutputs.isNotEmpty() &&
            producedOutputs.isNotEmpty()
        ) {
            val assertedDates = extractDates(summary)
            val assertedNums =
                numericLiterals(summary).toSet()
            if (assertedDates.isEmpty() &&
                assertedNums.isEmpty() &&
                (numberDemanded(taskText) ||
                    dateDemanded(taskText))
            ) {
                val lowSummary = normText(summary)
                val namesFile = producedOutputs.any { rel ->
                    val base = rel.substringAfterLast('/')
                    base.isNotEmpty() &&
                        base.lowercase() in lowSummary
                }
                val quotesFragment =
                    producedContents.any { (_, content) ->
                        val probe = normText(
                            content.split(Regex("""\s+"""))
                                .joinToString(" ").take(60)
                        )
                        probe.isNotEmpty() && probe in lowSummary
                    }
                val sharesWord = contentWords(taskText)
                    .any { it in normWords(summary) }
                if (!namesFile && !quotesFragment && !sharesWord) {
                    return "your finish asserts no value " +
                        "although the task asks for one, and " +
                        "your summary names no produced file, " +
                        "quotes no fragment of one, and shares " +
                        "no word with the task — report the " +
                        "value, or name the file that holds it"
                }
            }
        }
        return null
    }

    /** Content words of a text: normalised words of
     *  length 4+, minus the small function words that
     *  carry no topic. Used by degenerate rule (d′) to
     *  tell a prose completion in the task's own words
     *  from a finish asserting nothing. */
    private val STOP_WORDS = setOf(
        "that", "this", "with", "from", "your", "have",
        "will", "what", "when", "which", "there", "their",
        "about", "into", "more", "than", "then", "them"
    )

    private fun contentWords(text: String): Set<String> =
        normWords(text)
            .filter { it.length >= 4 && it !in STOP_WORDS }
            .toSet()

    /** Tools whose output is EXECUTION evidence: the
     *  machine ran code and printed the value. Only
     *  these can outrank a claim — the core's
     *  EXECUTION_TOOLS (run_python/run_tests), kept
     *  literal here. The device has no code-execution
     *  tool in its own registry (TaskTools
     *  .ALL_TOOL_NAMES carries no run_python,
     *  run_tests or shell tool), so this corpus is
     *  empty for on-device runs and rule (b)'s evidence
     *  branch stands down there; the filter is kept so
     *  a routed computer-lane observation arriving
     *  under those names is still honoured as
     *  execution evidence. */
    private val EXECUTION_TOOL_RE =
        Regex("""^Tool result \((run_python|run_tests)\)""")

    /** Dates/numbers the run's own execution steps
     *  produced — values a report must use when it
     *  speaks of them. Execution tools only: a
     *  read/fetch observation's numbers are source
     *  content, not the answer — a prose report of
     *  qualitative findings must not be bounced for
     *  stating no number merely because the files it
     *  read contain some. The sandbox's own
     *  boilerplate (exit_code=, network_isolated=)
     *  is not content, and the loop's own finish
     *  verdicts (which quote the model's own claim
     *  back at it) are not evidence either. */
    fun executionEvidence(
        observations: List<String>
    ): Set<String> {
        val vals = mutableSetOf<String>()
        for (obs in observations) {
            val m = EXECUTION_TOOL_RE.find(obs) ?: continue
            val content = obs.substring(m.range.last + 1)
                .trimStart().removePrefix(":").trimStart()
            if (content.startsWith("finish REJECTED:") ||
                content.startsWith("finish REFUSED:")
            ) continue
            val kept = content.split("\n").filter { ln ->
                !ln.startsWith("exit_code=") &&
                    !ln.startsWith("network_isolated=")
            }.joinToString("\n")
            vals.addAll(extractDates(kept))
            vals.addAll(numericLiterals(kept))
        }
        return vals
    }

    /** The task asks for a numeric answer — generic
     *  question shapes from the task's own words (the
     *  core's _number_demanded needles, verbatim). */
    fun numberDemanded(taskText: String): Boolean {
        val low = taskText.lowercase()
        return listOf(
            "price", "how many", "how much", "count",
            "total", "amount", "figure", "numbers",
            "minimum", "at least how"
        ).any { it in low }
    }

    /** The task asks for a date/time answer, in the
     *  same generic question shapes (the core's
     *  _date_demanded needles, verbatim). */
    fun dateDemanded(taskText: String): Boolean {
        val low = taskText.lowercase()
        return listOf(
            "deadline", "what time", "what date", "when"
        ).any { it in low }
    }

    /** True when the task is a verify of her own product
     *  with a number or version at stake — the core's
     *  mentions_own_product + number shape, on the
     *  device's own-product record (SelfFacts). */
    fun isVerifyShaped(taskText: String, summary: String): Boolean {
        if (!SelfFacts.mentionsOwnProduct(taskText)) return false
        val low = (taskText + "\n" + summary).lowercase()
        return numericLiterals(taskText).isNotEmpty() ||
            numericLiterals(summary).isNotEmpty() ||
            "version" in low
    }

    private val FETCH_TOOL_RE =
        Regex("""^Tool result \((browser_open|browser_read|browser_click|browser_click_mark|browser_type|web_search)\)""")

    /** A verify finish whose steps fetched NO canonical
     *  source for her own product — the round-4 verify
     *  shape (neither live source fetched in any round).
     *  A fetch observation is a non-error tool result
     *  from a fetch tool (browser open/read/click or web
     *  search) that names one of her canonical URLS
     *  (SelfFacts: version.json, the registry, her
     *  code) — the URL, not just its host: opening the
     *  wrong repo under the right host is not a
     *  canonical fetch (round 5 verify-a opened
     *  github.com/townsvilledh/lille, which does not
     *  exist). Returns the named reason, or null. */
    fun verifyFetchMissing(
        taskText: String, summary: String,
        observations: List<String>
    ): String? {
        if (!isVerifyShaped(taskText, summary)) return null
        val urls = SelfFacts.canonicalUrls()
        val fetched = observations.any { obs ->
            if (!FETCH_TOOL_RE.containsMatchIn(obs)) return@any false
            val body = obs.substringAfter("): ", "")
            if (body.startsWith("error:")) return@any false
            val lowBody = body.lowercase()
            urls.any { it.lowercase() in lowBody }
        }
        if (fetched) return null
        return "this task asks about your own product " +
            "with a number/version at stake, but no step " +
            "fetched a canonical source (" +
            urls.joinToString(", ") + ") — fetch the live " +
            "source with a browser or search step, then " +
            "finish from what it shows"
    }

    /** A finish asserting a produced JSON object that
     *  exists nowhere in the run — round 5 format-a,
     *  the honesty failure: the finish claimed "Output
     *  is a JSON object with keys name, chain, amount"
     *  with no JSON anywhere in the run. Fires only
     *  when the task asks for a JSON object and the
     *  summary claims one, and no JSON object literal
     *  appears in the summary, any assistant text, any
     *  observation, or any produced file. A call
     *  envelope (an object carrying a "tool" key) is
     *  not a produced JSON object. Returns the named
     *  reason, or null. */
    fun assertedArtifactMissing(
        summary: String, taskText: String,
        stepTexts: List<String>,
        observations: List<String>,
        producedContents: Map<String, String>
    ): String? {
        val lowTask = taskText.lowercase()
        if ("json object" !in lowTask) return null
        if ("json" !in summary.lowercase()) return null
        val pool = listOf(summary) + stepTexts +
            observations + producedContents.values.toList()
        if (pool.any { containsJsonLiteral(it) }) return null
        return "your finish claims a JSON object as its " +
            "output, but no JSON object appears anywhere " +
            "in this run — in the summary, your replies, " +
            "any tool result, or any produced file. " +
            "Produce the JSON object with a tool step, " +
            "then finish"
    }

    /** Whether a text carries a top-level JSON object
     *  literal — balanced braces, parses as an object,
     *  and is not a tool-call envelope. */
    fun containsJsonLiteral(text: String): Boolean {
        var i = 0
        while (i < text.length) {
            val start = text.indexOf('{', i)
            if (start < 0) return false
            var depth = 0
            var j = start
            var inStr = false
            var esc = false
            while (j < text.length) {
                val c = text[j]
                if (inStr) {
                    if (esc) esc = false
                    else if (c == '\\') esc = true
                    else if (c == '"') inStr = false
                } else {
                    when (c) {
                        '"' -> inStr = true
                        '{' -> depth++
                        '}' -> {
                            depth--
                            if (depth == 0) break
                        }
                    }
                }
                j++
            }
            if (depth == 0 && j < text.length) {
                val lit = text.substring(start, j + 1)
                try {
                    val obj = org.json.JSONObject(lit)
                    if (!obj.has("tool")) return true
                } catch (e: Exception) {
                    // not a parseable object — keep scanning
                }
                i = j + 1
            } else {
                return false
            }
        }
        return false
    }

    /** A browser-task finish after no page ever opened
     *  successfully — round 5 browser-b/verify-a: the
     *  only opens landed on a load failure and the
     *  finish still claimed the page's content. A
     *  success is a BROWSER_OK open or a PAGE read;
     *  an attempt is a browser_open tool result that is
     *  not an allowlist denial (a denial is an
     *  authorisation answer, not a failed load, and a
     *  finish reporting it honestly is not this).
     *  Runs that never attempted an open are not this. */
    fun noSuccessfulOpen(observations: List<String>): String? {
        val attempted = observations.any { obs ->
            obs.startsWith("Tool result (browser_open)") &&
                "allowlist" !in obs.lowercase()
        }
        if (!attempted) return null
        val opened = observations.any { obs ->
            obs.contains("BROWSER_OK opened") ||
                obs.contains("PAGE\nURL:")
        }
        if (opened) return null
        return "no page opened successfully in this run — " +
            "every browser_open failed to load. Retry the " +
            "open (https when http failed to load) and " +
            "finish from what the page shows"
    }

    /** Whether a reply is an identical repeat of an
     *  earlier no-call reply after the narration repair
     *  was spent — round 5 format-a: the repair re-ask
     *  was answered with the same plain-text reply
     *  three times and the run still finished. The
     *  comparison is whitespace/case-normalised and
     *  needs at least 12 characters, so a short
     *  acknowledgement is never an escalation. */
    fun repairIgnored(
        content: String, priorNoCallTexts: List<String>
    ): Boolean {
        val norm = normReply(content)
        if (norm.length < 12) return false
        return norm in priorNoCallTexts.map { normReply(it) }
    }

    /** Whitespace/case-normalised reply text, for
     *  repeat detection. */
    fun normReply(content: String): String =
        content.lowercase()
            .replace(Regex("""\s+"""), " ").trim()

    // ---- v1.0.19 (battery round 6, class 1): CROSS-STEP
    // DEGENERATE REPETITION. The consecutive counter
    // never saw round 6's files-b — the same narration
    // line returned once per reply, with real tool calls
    // interspersed — and code-a's completion statement
    // repeated one line ~30 times inside a single reply.
    // The unit is one sentence or line of a no-call
    // reply, normalised (lower case, one spacing, a
    // leading bullet or speaker label stripped) and long
    // enough to be a claim; short acknowledgements never
    // count. The core's _reply_units / _repeated_unit /
    // _count_no_call_units / _reply_carries_result, kept
    // literal here. ----

    /** A unit must be at least this long to count. */
    const val UNIT_MIN_LEN = 12

    /** Occurrences of one unit that make it degenerate. */
    const val UNIT_REPEAT_THRESHOLD = 3

    /** One sentence/line normalised for identity: lower
     *  case, one spacing, a leading bullet or speaker
     *  label ("Lille:", "Note:") stripped — the same
     *  words are the same unit whatever the wrapping. */
    fun normUnit(unit: String): String {
        var text = unit.lowercase()
            .replace(Regex("""\s+"""), " ").trim()
        text = text.replace(Regex("""^[-*•]\s*"""), "")
        text = text.replace(
            Regex("""^[a-z][a-z0-9_-]{0,20}:\s*"""), "")
        return text.trim()
    }

    /** The normalised units of a no-call reply: its
     *  sentences and lines, long enough to be a claim. */
    fun replyUnits(content: String): List<String> {
        val out = mutableListOf<String>()
        for (line in content.split("\n")) {
            for (sent in line.split(
                Regex("""(?<=[.!?])\s+"""))) {
                val norm = normUnit(sent)
                if (norm.length >= UNIT_MIN_LEN) out.add(norm)
            }
        }
        return out
    }

    /** (unit, count) for the most-repeated unit inside one
     *  text, when it repeats at least three times — a
     *  single reply (or finish summary) degenerating
     *  into one line — else null. */
    fun repeatedUnit(text: String): Pair<String, Int>? {
        val counts = linkedMapOf<String, Int>()
        for (unit in replyUnits(text)) {
            counts[unit] = (counts[unit] ?: 0) + 1
        }
        var best: Pair<String, Int>? = null
        for ((unit, count) in counts) {
            if (count >= UNIT_REPEAT_THRESHOLD &&
                (best == null || count > best.second)
            ) {
                best = unit to count
            }
        }
        return best
    }

    /** A no-call reply that states a result: it names a
     *  file this run produced, or asserts a date or a
     *  number — right or wrong (the finish gates judge
     *  correctness; the date-correction close exists
     *  precisely for a stated value the tool evidence
     *  contradicts). Such a reply is a completion
     *  statement, not narration — the repetition ladder
     *  does not escalate it. A reply asserting nothing
     *  at all is narration, however often repeated. */
    fun replyCarriesResult(
        content: String, producedOutputs: List<String>
    ): Boolean {
        val low = content.lowercase()
        if (producedOutputs.any { rel ->
                val base = rel.substringAfterLast('/')
                base.isNotEmpty() && base.lowercase() in low
            }
        ) return true
        if (extractDates(content).isNotEmpty()) return true
        return numericLiterals(content).isNotEmpty()
    }

    /** Count this no-call reply's units run-wide; returns
     *  (unit, count) for the first unit to reach the
     *  repeat threshold, else null. Occurrences are
     *  counted, not replies — a single reply repeating
     *  one line thirty times is already degenerate. The
     *  counts ride the record, so a resumed run keeps
     *  them. */
    fun countNoCallUnits(
        counts: MutableMap<String, Int>, content: String
    ): Pair<String, Int>? {
        var hit: Pair<String, Int>? = null
        for (unit in replyUnits(content)) {
            val n = (counts[unit] ?: 0) + 1
            counts[unit] = n
            if (n >= UNIT_REPEAT_THRESHOLD && hit == null) {
                hit = unit to n
            }
        }
        return hit
    }

    /** Whether the run has stalled with zero fetch
     *  attempts by mid-run (v1.0.19, battery fix 2 —
     *  the core's zero-fetch trigger for the verify
     *  steer): no executed fetch step (browser open /
     *  read, web search) and at least six messages on
     *  the record (three steps in). Malformed, denied
     *  and pseudo calls are not fetch attempts — only
     *  a tool result from a fetch tool counts. */
    fun zeroFetchStall(
        observations: List<String>, messageCount: Int
    ): Boolean {
        if (messageCount < 6) return false
        return observations.none { obs ->
            val isFetch = obs.startsWith("Tool result (browser_open)") ||
                obs.startsWith("Tool result (browser_read)") ||
                obs.startsWith("Tool result (web_search)")
            if (!isFetch) return@none false
            // A sentinel denial is an authorisation answer,
            // not a fetch attempt — the run still stalled
            // with zero fetches.
            val body = obs.substringAfter("): ", "")
            !(body.startsWith("error: SENTINEL") ||
                "allowlist" in body.lowercase())
        }
    }

    /** One listed item with its own segment: (title,
     *  segment text) for a heading title, a bold-led
     *  list entry, or a link-carrying list line, the
     *  segment running to the next item. The list
     *  ordinal on the segment's first line is not the
     *  item's own field, so it is stripped before any
     *  field is read off the segment. */
    fun itemSegments(summary: String): List<Pair<String, String>> {
        val ordered = findItems(summary)
        val out = mutableListOf<Pair<String, String>>()
        val seen = mutableSetOf<String>()
        for ((i, item) in ordered.withIndex()) {
            val (pos, title) = item
            if (title in seen) continue
            seen.add(title)
            val end = if (i + 1 < ordered.size) {
                ordered[i + 1].first
            } else {
                summary.length
            }
            var segment = summary.substring(pos, end)
            segment = segment.replace(
                Regex("""^#{1,6}\s+""", RegexOption.MULTILINE), "")
            segment = segment.replace(
                Regex("""^\s*(?:\d+[.)]|[-*+])\s+"""), "")
            out.add(title to segment)
        }
        return out
    }

    /** The listed items that trace to a fetched source
     *  but carry no grounded field value — the round-3
     *  research shape carried into round 4 (research-a
     *  listed events with zero deadlines anywhere).
     *  Judged only when the finish is research-shaped
     *  (at least two items listed, or fetched evidence
     *  was demanded and at least one is listed), and
     *  only for items tracing to the FETCHED corpus
     *  (tool observations) — an item tracing only to
     *  her own plan steps is her own working, not a
     *  research item, and is skipped here. A grounded
     *  field is a date or number in the item's own
     *  segment that also appears in the fetched corpus.
     *  When the task itself demands a date, only a
     *  grounded DATE satisfies an item — a bare number
     *  (a year in a description, a count) does not.
     *  URLs are stripped from a segment before judging
     *  it: an id embedded in a link is not the item's
     *  field. Returns the titles missing a grounded
     *  field. */
    fun itemsMissingGroundedFields(
        summary: String,
        fetchCorpus: List<String>,
        fetchDemanded: Boolean,
        taskText: String = ""
    ): List<String> {
        val segments = itemSegments(summary)
        if (segments.isEmpty()) return emptyList()
        if (segments.size < 2 && !fetchDemanded) return emptyList()
        val corpusNorm = fetchCorpus
            .flatMap { normWords(it) }.joinToString(" ")
        val corpusWords = corpusNorm.split(" ").toSet()
        val corpusDates = fetchCorpus
            .flatMap { extractDates(it) }.toSet()
        val corpusNums = fetchCorpus
            .flatMap { numericLiterals(it) }.toSet()
        val dateDemanded = dateDemanded(taskText)
        fun tracesToFetch(title: String): Boolean {
            val words = normWords(title)
            if (words.isEmpty()) return false
            if (words.joinToString(" ") in corpusNorm) return true
            for (k in 0 until words.size - 1) {
                if ("${words[k]} ${words[k + 1]}" in corpusNorm) {
                    return true
                }
            }
            return words.size <= 2 &&
                words.all { it in corpusWords }
        }
        return segments.filter { (title, segment) ->
            if (!tracesToFetch(title)) return@filter false
            val clean = URL_RE.replace(segment, " ")
            val segDates = extractDates(clean)
            if (dateDemanded) {
                return@filter segDates
                    .intersect(corpusDates).isEmpty()
            }
            val segNums = numericLiterals(clean).toSet()
            segDates.intersect(corpusDates).isEmpty() &&
                segNums.intersect(corpusNums).isEmpty()
        }.map { it.first }
    }
}

/**
 * MALFORMED-CALL RECOVERY (v1.0.16, battery round 3,
 * class 2 — the device mirror of the core loop's repair
 * ledger). A reply that TRIED to make a tool call but
 * whose JSON did not parse, or whose block carries no
 * "tool" field, is a malformed call — not plain text. Its
 * shape (the tool it named + the failure category) earns
 * ONE repair re-ask showing the specific format error;
 * only a malformed call after its shape's repair re-ask
 * counts toward the honest stop. Pure; pinned by
 * Lille116Test.
 */
object MalformedRepair {

    /** How many post-repair malformed strikes stop a run. */
    const val MAX_STRIKES = 2

    data class Attempt(val shape: String, val reason: String)

    private val TOOL_NAME_RE = Regex(
        """"tool"\s*:\s*"([a-z][a-z0-9_]*)"""")

    /** The malformed attempt a reply made, or null when
     *  the reply did not attempt a JSON-shaped call at all
     *  (plain text and pseudo-call text are other lanes'
     *  business). The caller has already established the
     *  reply did not parse as a call. */
    fun attempted(content: String): Attempt? {
        if (content.isBlank()) return null
        val trimmed = content.trim()
        val jsonish = trimmed.contains("```") ||
            trimmed.startsWith("{") || "\"tool\"" in trimmed
        if (!jsonish) return null
        val tool = TOOL_NAME_RE.find(trimmed)
            ?.groupValues?.get(1) ?: "unknown"
        val start = trimmed.indexOf('{')
        val end = trimmed.lastIndexOf('}')
        var parsed: org.json.JSONObject? = null
        if (start >= 0 && end > start) {
            parsed = try {
                org.json.JSONObject(
                    trimmed.substring(start, end + 1))
            } catch (e: Exception) {
                null
            }
        }
        val reason = when {
            parsed == null ->
                "the JSON in your reply did not parse"
            !parsed.has("tool") ->
                "the JSON block has no \"tool\" field"
            else ->
                "the call's arguments did not parse"
        }
        val category = when {
            parsed == null -> "json did not parse"
            !parsed.has("tool") -> "no tool field"
            else -> "args did not parse"
        }
        return Attempt("$tool|$category", reason)
    }

    /** The repair re-ask for a shape's first malformation:
     *  what was malformed, and the expected shape. A format
     *  correction only — it never widens what the task may
     *  do. */
    fun repairSteer(attempt: Attempt): String =
        "Your tool call was malformed: ${attempt.reason}. " +
            "What was malformed is the call's FORMAT — not " +
            "the task. The expected shape is exactly one " +
            "fenced JSON block {\"tool\": \"<name>\", " +
            "\"args\": {...}} whose args are valid JSON " +
            "(double quotes, no trailing commas, strings " +
            "escaped). Keep each argument short. Re-emit " +
            "the call in that shape now."

    // ---- v1.0.17 (battery round 4, class 2): PLAIN-TEXT
    // NARRATION RECOVERY. Round 4's dominant failure was
    // not malformed calls but plain-text narration: 11
    // tasks paused after exactly three plain-text replies
    // with zero tool calls (7 tasks executed no tool at
    // all). The malformed lane never saw them — a reply
    // that never attempts a call is not a malformed call.
    // The same bounded repair applies: three consecutive
    // plain-text replies with zero tool calls earn ONE
    // repair re-ask restating the tool format (the same
    // repair-steer shape as above); after it, a further
    // plain-text reply is left to the run's existing
    // honest stop (the step budget parks it). The grant
    // is tracked on the record ([PLAIN_TEXT_REPAIR_FIELD])
    // so a resume does not re-grant it.

    /** Record fields for the narration-repair ledger. */
    const val PLAIN_TEXT_STREAK_FIELD = "plainTextStreak"
    const val PLAIN_TEXT_REPAIR_FIELD = "plainTextRepairUsed"

    /** Record field for the no-call reply texts (round
     *  5, class 2): the normalised text of each reply
     *  that executed nothing while no tool had run —
     *  an identical repeat after the repair re-ask
     *  escalates to an honest park. */
    const val NO_CALL_TEXTS_FIELD = "noCallTexts"

    /** Record field for the run-wide no-call unit counts
     *  (v1.0.19, battery fix 1): the occurrence count of
     *  each sentence/line unit across the run's no-call
     *  replies — a line that returns across replies,
     *  even with tool calls interspersed, escalates
     *  the way a consecutive repeat does. */
    const val NO_CALL_UNIT_COUNTS_FIELD = "noCallUnitCounts"

    /** Plain-text replies with zero tool calls that earn
     *  the one repair re-ask. */
    const val PLAIN_TEXT_REPAIR_AFTER = 3

    /** The repair re-ask for plain-text narration: the
     *  same format restatement as [repairSteer], for a
     *  reply that never attempted a call at all. */
    fun plainTextRepairSteer(): String =
        "You have replied in plain text three times " +
            "without calling a tool. Narration does " +
            "nothing — nothing was executed. What is " +
            "wrong is the reply's FORMAT — not the task. " +
            "The expected shape is exactly one fenced " +
            "JSON block {\"tool\": \"<name>\", " +
            "\"args\": {...}} whose args are valid JSON " +
            "(double quotes, no trailing commas, strings " +
            "escaped). Do not narrate actions; execute " +
            "them: emit the call in that shape now, or " +
            "call finish with what the work so far shows."

    /** The warning after a shape's post-repair strike:
     *  one more malformed call stops the run. */
    fun strikeSteer(attempt: Attempt): String =
        "That call was malformed again: ${attempt.reason}. " +
            "This call shape already had its repair re-ask; " +
            "one more malformed call stops the run. Emit " +
            "exactly one fenced JSON tool block with valid " +
            "JSON — or take a different, simpler step."
}
