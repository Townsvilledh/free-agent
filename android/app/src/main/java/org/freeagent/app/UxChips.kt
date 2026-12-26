package org.freeagent.app

/**
 * Receipt chip, next-step chips and guard Retry
 * (v1.0.46 UX queue). Pure logic over the task record's
 * own evidence — the chips state only what the record
 * proves, in the thread's receipt voice:
 *
 * - A receipt chip exists ONLY for a verified finish
 *   (zero open items, not partial). Unverified, partial
 *   or still-open work gets no receipt — the chip is
 *   evidence, not decoration, and it never celebrates.
 * - Next-step chips offer the record's actual next
 *   moves (resume a waiting task, retry a failed read,
 *   open the produced file) — never invented actions.
 * - Guard Retry appears only where a guard refused and
 *   a retry is a real, safe re-attempt; a wall that
 *   needs the user never offers Retry as if tapping
 *   again could pass it.
 */
object UxChips {

    data class Chip(val label: String, val action: String)

    /** Receipt chip text for a verified finish, or null. */
    fun receiptChip(
        verified: Boolean,
        partial: Boolean,
        openItems: Int,
        outputs: List<String>
    ): Chip? {
        if (!verified || partial || openItems > 0) return null
        val label = when {
            outputs.size == 1 ->
                "Verified · ${outputs[0]}"
            outputs.size > 1 ->
                "Verified · ${outputs.size} files"
            else -> "Verified"
        }
        return Chip(label, "receipt")
    }

    /**
     * Next-step chips for a settled task state. [state]
     * is the durable task state; [outputs] the produced
     * files on the record. At most three chips, each an
     * action the surface can actually take.
     */
    fun nextSteps(
        state: String,
        outputs: List<String>,
        hasOpenItems: Boolean
    ): List<Chip> {
        val chips = mutableListOf<Chip>()
        when (state) {
            "waiting_route", "waiting_network" ->
                chips += Chip("Resume now", "resume")
            "paused" ->
                chips += Chip(
                    if (hasOpenItems) "Continue the open items"
                    else "Resume", "resume")
            "parked_at_wall" ->
                chips += Chip("See what it needs", "wall")
            "completed" -> {
                outputs.firstOrNull()?.let {
                    chips += Chip("Open $it", "open_output")
                }
                chips += Chip("Ask a follow-up", "follow_up")
            }
            "stopped", "error" ->
                chips += Chip("Try again", "retry_task")
        }
        return chips.take(3)
    }

    /**
     * Guard Retry: offered only for a refusal a retry
     * can honestly re-attempt (a failed read, a route
     * drop). Human walls and credential gates return
     * null — Retry there would imply the tap passes.
     */
    fun guardRetry(refusalKind: String): Chip? =
        when (refusalKind) {
            "failed_read", "route_drop", "timeout" ->
                Chip("Retry", "guard_retry")
            else -> null
        }
}

/**
 * Wallet balance skeleton + scoped retry (v1.0.46 UX
 * queue). While a family's balances load, the panel
 * shows skeleton rows in the shape the answer will
 * take — never a blank, never a fake zero. A failed
 * row names its own scope: retrying refreshes that
 * family only, and the line says so.
 */
object WalletSkeleton {

    /** Skeleton rows for [symbols] while loading. */
    fun rows(familyLabel: String, symbols: List<String>): String {
        val head = "Loading balances on $familyLabel…"
        if (symbols.isEmpty()) return head
        return head + "\n" + symbols.joinToString("\n") {
            "$it: —"
        }
    }

    /** Scoped-retry line under rows that failed to load. */
    fun scopedRetryLine(
        familyLabel: String,
        failedSymbols: List<String>
    ): String? {
        if (failedSymbols.isEmpty()) return null
        val names = failedSymbols.joinToString(", ")
        return "Couldn't load $names on $familyLabel — " +
            "that's a failed read, not a zero. " +
            "Tap Refresh to retry $familyLabel only."
    }
}
