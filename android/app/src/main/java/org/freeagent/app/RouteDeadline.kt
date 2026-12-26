package org.freeagent.app

/**
 * Route-hang discipline (v1.0.58, Ethuram phone defect
 * 2026-12-15 17:00 WAT: stuck "waiting route / thinking"
 * 17+ minutes, no reply, status said nothing useful).
 *
 * Claimed vs shipped, diagnosed: the 90 s stream deadline
 * shipped in v1.0.49 lived ONLY in the Python router and
 * was checked only when a stream line arrived. On the
 * phone there was NO overall call deadline at all —
 * OkHttp's readTimeout is socket INACTIVITY, so a
 * slow-drip reply (a byte/line every <90 s) held the
 * chat forever; the Horde queue poll (24 x 15 s plus
 * unbounded-drip poll reads) alone could pass 6 minutes;
 * and retryable exhaustion re-scheduled itself with
 * escalating waits and no cap, behind a static
 * "…thinking" bubble. Nothing bounded the silence.
 *
 * The fix is structural, in work terms, seamless (no
 * route names or errors on any surface):
 * - every route attempt carries an overall deadline
 *   (OkHttp callTimeout at the glue): a hung/slow route
 *   is cut and the next route is tried immediately and
 *   invisibly;
 * - a whole reply walk is bounded: by
 *   [REPLY_BUDGET_MS] the user has a reply, a partial,
 *   or one plain honest line — never silent thinking;
 * - exhaustion wakes at the SHORTEST cooldown (new
 *   capacity), never an escalating task-level sleep;
 * - the live status says what she is doing, what she is
 *   waiting on, elapsed time and last movement.
 */
object RouteDeadline {

    /** Overall cap for one own-key / LAN attempt. Own-key
     *  routes answer in seconds when healthy; 30 s of
     *  silence/drip is a hang, not thinking. */
    const val OWN_KEY_ROUTE_MS = 30_000L

    /** Overall cap for the keyless streaming attempt,
     *  first byte to last — drip included. */
    const val KEYLESS_ROUTE_MS = 45_000L

    /** Overall cap for the queued keyless attempt,
     *  submit + every poll together (was ~6 min of polls
     *  plus unbounded poll reads). */
    const val HORDE_ROUTE_MS = 90_000L

    /** Hard bound for one chat reply walk: reply, partial
     *  or the plain honest line by here, always. */
    const val REPLY_BUDGET_MS = 240_000L

    /** Hard bound for one task model-call walk; on expiry
     *  the task parks waiting with the shortest-cooldown
     *  wake, it never hangs inside the call. */
    const val TASK_WALK_BUDGET_MS = 180_000L

    /** How often the live status line refreshes while a
     *  reply is in flight. */
    const val STATUS_TICK_MS = 15_000L

    fun perRouteMs(route: BrainFailure.Route): Long =
        when (route) {
            BrainFailure.Route.POLLINATIONS -> KEYLESS_ROUTE_MS
            BrainFailure.Route.HORDE -> HORDE_ROUTE_MS
            else -> OWN_KEY_ROUTE_MS
        }

    /** Per-route cap by persisted route key (task engine). */
    fun perRouteMs(routeKey: String): Long = when (routeKey) {
        "pollinations" -> KEYLESS_ROUTE_MS
        "horde" -> HORDE_ROUTE_MS
        else -> OWN_KEY_ROUTE_MS
    }

    fun remainingMs(deadlineMs: Long, nowMs: Long): Long =
        (deadlineMs - nowMs).coerceAtLeast(0L)

    fun expired(deadlineMs: Long, nowMs: Long): Boolean =
        nowMs >= deadlineMs

    /** Wake when new capacity first exists: the shortest
     *  future cooldown, or null when nothing is cooling
     *  (a route is available now — no sleep at all). */
    fun shortestWakeMs(
        coolingUntilMs: Collection<Long>, nowMs: Long
    ): Long? = coolingUntilMs
        .filter { it > nowMs }
        .minOrNull()
        ?.let { it - nowMs }

    /** The reply budget is spent: the honest line is due
     *  even if a route is still nominally in flight. */
    fun honestLineDue(startedMs: Long, nowMs: Long): Boolean =
        startedMs > 0L && nowMs - startedMs >= REPLY_BUDGET_MS

    private fun span(ms: Long): String {
        val s = (ms.coerceAtLeast(0L) / 1000L)
        return when {
            s < 60L -> "${s}s"
            s % 60L == 0L -> "${s / 60L}m"
            else -> "${s / 60L}m ${s % 60L}s"
        }
    }

    /** Live status in work terms only — doing what,
     *  waiting on what, elapsed, last movement. No route
     *  names, no mechanics (seamless law). */
    fun statusLine(
        startedMs: Long,
        lastMovementMs: Long,
        nowMs: Long,
        waiting: Boolean
    ): String {
        val doing = if (waiting) {
            "Waiting for a reply to come back"
        } else {
            "Working on your reply"
        }
        val elapsed = if (startedMs > 0L) {
            " — ${span(nowMs - startedMs)} so far"
        } else {
            ""
        }
        val moved = if (lastMovementMs > 0L) {
            ", last movement ${span(nowMs - lastMovementMs)} ago"
        } else {
            ""
        }
        return "$doing$elapsed$moved."
    }
}
