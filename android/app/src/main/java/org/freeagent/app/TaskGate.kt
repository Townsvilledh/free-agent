package org.freeagent.app

/**
 * Bounded task concurrency + per-task browser lanes
 * (v1.0.39, Ethuram's browser-multitasking ruling
 * 2026-12-11: "Not really multi tasking").
 *
 * Before this, ONE browser lane serialised every job
 * that needed the browser: a second chat's job sat
 * wholly idle — "Her browser is busy with work in
 * another chat" — while the first job held the single
 * WebView for its whole run. Now:
 *
 * - Admission and the browser are separate facts. Up
 *   to [MAX_RUNNING] task runs progress at once; a run
 *   is admitted whether or not a browser lane is free,
 *   so its non-browser steps (search, notes, planning)
 *   never wait on another chat's browser work. The
 *   lane is acquired at the browser step itself
 *   ([acquireLane]), not at the run's door.
 * - [MAX_LANES] browser lanes (bounded concurrency:
 *   two WebViews is what a low-RAM phone carries
 *   honestly), each task driving its own lane — its
 *   own page, refs, staged upload and page state
 *   (BrowserSession keeps per-lane state). A new job's
 *   browser steps start immediately on a free lane
 *   instead of queueing behind an unrelated chat.
 * - A lane is held for the run once acquired (page
 *   continuity across steps), and RESERVED across the
 *   settle when the task parks/pauses on its page —
 *   the parked page is the handoff, and no other task
 *   may navigate it away. Terminal/waiting settles
 *   release the lane.
 * - IDENTITY IS EXCLUSIVE. Android WebViews share one
 *   cookie store process-wide, so lanes cannot hold
 *   different sign-ins: the identity is one fact,
 *   however many pages are open. Account-mutating and
 *   identity-reading passes (sign-out/switch, identity
 *   re-check) therefore take [acquireIdentityExclusive]:
 *   they run only when no OTHER task holds a lane, and
 *   while they hold it no new lane is handed out — an
 *   account can never be switched under a running
 *   task, and an identity stamp is never read across
 *   another task's mid-sign-in page. Ordinary browsing
 *   on separate lanes never weakens account separation
 *   or the identity precondition; the stamp records
 *   which lane read it (SessionIdentity), and its
 *   freshness is judged against activity on ANY lane,
 *   because any lane can move the shared sign-in.
 *
 * The gate is admission only — it touches no task
 * record. A worker denied admission retries later
 * (WorkManager backoff), leaving the task's state and
 * checkpoint exactly as they were.
 *
 * Pinned by TaskGateTest: two browser tasks in
 * different chats both progress on their own lanes; a
 * third browser task is admitted and works while its
 * browser step queues; identity-exclusive passes wait
 * for lanes and block new ones; a parked task's lane
 * stays reserved; identity stamps stay per-lane.
 */
class TaskGate {

    companion object {
        const val MAX_RUNNING = 3
        const val MAX_LANES = 2

        /** The process-wide gate the workers admit through. */
        val shared = TaskGate()
    }

    private val running = mutableSetOf<String>()

    /** lane index -> owning task id (running or reserved). */
    private val laneOwners = mutableMapOf<Int, String>()

    /** Lanes reserved by a parked/paused task's page. */
    private val reservedLanes = mutableSetOf<Int>()

    /** The task holding identity exclusivity, if any. */
    private var identityOwner: String? = null

    /**
     * Try to admit one run of [taskId]. Admission never
     * waits on a browser lane: [needsBrowser] is kept
     * for the record of intent, but a browser task is
     * admitted lane or no lane — its non-browser steps
     * proceed, and [acquireLane] at its first browser
     * step decides whether that step runs now or queues
     * honestly. True = admitted (release when the run
     * ends).
     */
    @Synchronized
    fun tryAcquire(taskId: String, needsBrowser: Boolean): Boolean {
        if (taskId in running) return true
        if (running.size >= MAX_RUNNING) return false
        running.add(taskId)
        return true
    }

    /**
     * Acquire a browser lane for [taskId]'s run: its
     * existing lane (running or reserved for it) if it
     * has one, else its [preferredLane] (the lane its
     * record was stamped with — page affinity) if free,
     * else any free lane. Null when every lane is held
     * by other work or an identity-exclusive pass is
     * running: the browser step queues, the run does
     * not stall.
     */
    @Synchronized
    fun acquireLane(taskId: String, preferredLane: Int? = null): Int? {
        laneOfLocked(taskId)?.let { lane ->
            reservedLanes.remove(lane)
            return lane
        }
        if (identityOwner != null && identityOwner != taskId) {
            return null
        }
        val lane = when {
            preferredLane != null &&
                preferredLane in 0 until MAX_LANES &&
                preferredLane !in laneOwners -> preferredLane
            else -> (0 until MAX_LANES)
                .firstOrNull { it !in laneOwners }
        } ?: return null
        laneOwners[lane] = taskId
        return lane
    }

    /**
     * Identity exclusivity for account-mutating /
     * identity-reading passes: succeeds only when no
     * other task holds a lane (reserved lanes count —
     * a parked page's session is not switched under
     * it). On success the pass also holds a lane of its
     * own to work in. While held, [acquireLane] hands
     * out nothing to other tasks.
     */
    @Synchronized
    fun acquireIdentityExclusive(taskId: String): Int? {
        if (identityOwner != null && identityOwner != taskId) {
            return null
        }
        if (laneOwners.values.any { it != taskId }) return null
        val lane = acquireLaneLocked(taskId) ?: return null
        identityOwner = taskId
        return lane
    }

    private fun acquireLaneLocked(taskId: String): Int? {
        laneOfLocked(taskId)?.let { lane ->
            reservedLanes.remove(lane)
            return lane
        }
        val lane = (0 until MAX_LANES)
            .firstOrNull { it !in laneOwners } ?: return null
        laneOwners[lane] = taskId
        return lane
    }

    private fun laneOfLocked(taskId: String): Int? =
        laneOwners.entries.firstOrNull { it.value == taskId }?.key

    /** The lane [taskId] holds (running or reserved). */
    @Synchronized
    fun laneOf(taskId: String): Int? = laneOfLocked(taskId)

    /** Every lane's owner, lane index -> task id. */
    @Synchronized
    fun laneOwners(): Map<Int, String> = laneOwners.toMap()

    /** True when every lane is held by work other than
     *  [taskId] (or identity exclusivity blocks it) —
     *  the only shape in which the waiting line shows. */
    @Synchronized
    fun allLanesBusyFor(taskId: String): Boolean {
        if (laneOfLocked(taskId) != null) return false
        if (identityOwner != null && identityOwner != taskId) {
            return true
        }
        return laneOwners.size >= MAX_LANES
    }

    /**
     * End one run: frees its admission slot. The lane
     * is released unless [reserveLane] — the task
     * settled parked/paused on its page, and that page
     * stays its own until it resumes or ends.
     * Identity exclusivity always ends with the run.
     */
    @Synchronized
    fun release(taskId: String, reserveLane: Boolean = false) {
        running.remove(taskId)
        if (identityOwner == taskId) identityOwner = null
        val lane = laneOfLocked(taskId) ?: return
        if (reserveLane) {
            reservedLanes.add(lane)
        } else {
            laneOwners.remove(lane)
            reservedLanes.remove(lane)
        }
    }

    /** Drop a task's lane entirely (terminal, killed,
     *  or its page no longer needs holding). */
    @Synchronized
    fun releaseLane(taskId: String) {
        val lane = laneOfLocked(taskId) ?: return
        laneOwners.remove(lane)
        reservedLanes.remove(lane)
    }

    @Synchronized
    fun runningCount(): Int = running.size

    /** Legacy single-owner reading for surfaces that
     *  only need "whose browser work is driving": the
     *  lowest lane's owner. Lane-aware callers use
     *  [laneOf] / [laneOwners]. */
    @Synchronized
    fun browserOwnerTask(): String? =
        laneOwners.entries.minByOrNull { it.key }?.value

    @Synchronized
    fun isRunning(taskId: String): Boolean = taskId in running
}
