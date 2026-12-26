package org.freeagent.app

/**
 * Task admission + per-task browser pages — Chrome
 * tabs (v1.0.48; lanes v1.0.39).
 *
 * Ethuram's phone, 2026-12-13, on 1.0.46: "The
 * browser still doesn't multi task." The audit of
 * what actually shipped: per-task lanes existed,
 * but the pool was a FIXED two lanes and a
 * parked/paused job RESERVED its lane indefinitely
 * — the parked X-creation job plus one other
 * resting job held both lanes, so every new job's
 * browser steps queued behind work that was not
 * even running. Identity-exclusive passes also
 * blocked every lane globally, even across
 * separate profile jars.
 *
 * The Chrome model now:
 * - Each task drives its OWN page (its own WebView,
 *   refs, staged upload, page state in
 *   BrowserSession). Pages are created on demand;
 *   there is no fixed pool to exhaust.
 * - Concurrency is bounded ONLY by measured device
 *   resources ([BrowserResources] via
 *   [capacityProvider]): how many pages may DRIVE
 *   at once on this phone right now. When that
 *   bound bites, [queueReason] names the resource.
 * - A parked/paused job's page is a DORMANT TAB: it
 *   keeps its exact page for the handoff but never
 *   counts against the driving bound and never
 *   blocks another job — a human-check park
 *   releases its driving slot immediately.
 *   Dormant tabs beyond the resource bound are
 *   evicted oldest-first (Chrome tab discarding);
 *   the evicted task re-acquires a page on resume
 *   and its resting URL is on its record.
 * - Admission is separate from pages: a run is
 *   admitted lane or no lane, so non-browser steps
 *   never wait on another chat's browser work.
 * - IDENTITY IS EXCLUSIVE PER PROFILE JAR. Account-
 *   mutating / identity-reading passes
 *   ([acquireIdentityExclusive]) run only when no
 *   other task holds a page in the SAME profile,
 *   and while they hold it no new page in that
 *   profile is handed out — an account is never
 *   switched under a running task in its jar.
 *   Pages in a DIFFERENT jar (Lille's own profile
 *   vs the user's) browse in parallel: separate
 *   cookie jars cannot cross (BrowserProfiles),
 *   so the old global block only serialised work
 *   that was already isolated. Where the device
 *   WebView has no multi-profile, the glue passes
 *   the one shared profile for every task and
 *   exclusivity is global again, exactly as
 *   before — separation is never weakened.
 *
 * The gate is admission only — it touches no task
 * record. A worker denied admission retries later,
 * leaving the task's state exactly as it was.
 *
 * Pinned by TaskGateTest + Lille148Test: parallel
 * pages, parked releases, identity per jar,
 * resource queue reason.
 */
class TaskGate(
    capacityProvider: () -> BrowserResources.Capacity =
        { BrowserResources.DEFAULT }
) {

    companion object {
        /** Concurrent task runs. Threads are cheap
         *  and the brain lane paces model calls; this
         *  bounds runaway admission, not browsing. */
        const val MAX_RUNNING = 10

        /** Legacy name: the healthy-phone default
         *  page capacity, no longer a fixed pool. */
        const val MAX_LANES = 6

        /** The process-wide gate the workers admit through. */
        val shared = TaskGate()
    }

    /** Measured-resource capacity probe. The glue
     *  installs the device reading; tests inject
     *  tight capacities to prove the queue path. */
    @Volatile
    var capacityProvider: () -> BrowserResources.Capacity =
        capacityProvider

    private val running = mutableSetOf<String>()

    /** page index -> owning task id (driving or dormant). */
    private val laneOwners = mutableMapOf<Int, String>()

    /** Pages resting as dormant tabs (parked/paused),
     *  oldest first — eviction order. */
    private val reservedLanes = linkedSetOf<Int>()

    /** Page index -> profile jar it serves. */
    private val laneProfiles = mutableMapOf<Int, String>()

    /** The task holding identity exclusivity, and
     *  the profile jar it is exclusive in. */
    private var identityOwner: String? = null
    private var identityProfile: String? = null

    /** Dormant tabs evicted since last drain; the
     *  glue destroys their WebViews. */
    private val evictions = mutableListOf<Int>()

    private fun capacity(): BrowserResources.Capacity =
        try {
            capacityProvider()
        } catch (e: Exception) {
            BrowserResources.DEFAULT
        }

    /**
     * Try to admit one run of [taskId]. Admission
     * never waits on a browser page: a browser task
     * is admitted page or no page — its non-browser
     * steps proceed, and [acquireLane] at its first
     * browser step decides whether that step runs
     * now or queues for resources. True = admitted
     * (release when the run ends).
     */
    @Synchronized
    fun tryAcquire(taskId: String, needsBrowser: Boolean): Boolean {
        if (taskId in running) return true
        if (running.size >= MAX_RUNNING) return false
        running.add(taskId)
        return true
    }

    private fun drivingCount(): Int =
        laneOwners.keys.count { it !in reservedLanes }

    /**
     * Acquire a browser page for [taskId]'s run in
     * [profile]'s jar: its existing page (driving or
     * dormant — resuming wakes its own tab) if it
     * has one, else a fresh page while the measured
     * resource bound allows another driving page.
     * Null only when resources genuinely bind or an
     * identity-exclusive pass holds this profile:
     * the browser step queues, the run does not
     * stall. [preferredLane] is page affinity from
     * the record, honoured when that index is free.
     */
    @Synchronized
    fun acquireLane(
        taskId: String,
        preferredLane: Int? = null,
        profile: String = BrowserProfiles.USER
    ): Int? {
        laneOfLocked(taskId)?.let { lane ->
            reservedLanes.remove(lane)
            laneProfiles[lane] = profile
            return lane
        }
        if (identityOwner != null &&
            identityOwner != taskId &&
            identityProfile == profile
        ) {
            return null
        }
        if (drivingCount() >= capacity().pages) {
            return null
        }
        val lane = allocateLocked(preferredLane)
        laneOwners[lane] = taskId
        laneProfiles[lane] = profile
        evictDormantLocked()
        return lane
    }

    private fun allocateLocked(preferredLane: Int?): Int {
        if (preferredLane != null && preferredLane >= 0 &&
            preferredLane !in laneOwners
        ) {
            return preferredLane
        }
        var index = 0
        while (index in laneOwners) index++
        return index
    }

    /** Chrome tab discarding: dormant tabs beyond
     *  the resource bound are evicted oldest-first
     *  so parked pages cannot pile up WebViews
     *  without limit. The evicted task keeps its
     *  record and resting URL; it re-acquires a
     *  page when it resumes. */
    private fun evictDormantLocked() {
        val cap = capacity().pages
        while (reservedLanes.size > cap) {
            val oldest = reservedLanes.first()
            reservedLanes.remove(oldest)
            laneOwners.remove(oldest)
            laneProfiles.remove(oldest)
            evictions.add(oldest)
        }
    }

    /** Page indices evicted since the last drain. */
    @Synchronized
    fun drainEvictions(): List<Int> {
        val out = evictions.toList()
        evictions.clear()
        return out
    }

    /**
     * Identity exclusivity for account-mutating /
     * identity-reading passes in [profile]'s jar:
     * succeeds only when no OTHER task holds a page
     * in that profile (dormant tabs count — a parked
     * page's session is not switched under it).
     * Pages in other jars are untouched and keep
     * browsing. On success the pass also holds a
     * page of its own to work in.
     */
    @Synchronized
    fun acquireIdentityExclusive(
        taskId: String,
        profile: String = BrowserProfiles.USER
    ): Int? {
        if (identityOwner != null && identityOwner != taskId) {
            return null
        }
        val blocked = laneOwners.any { (lane, owner) ->
            owner != taskId &&
                (laneProfiles[lane] ?: BrowserProfiles.USER) ==
                profile
        }
        if (blocked) return null
        val lane = laneOfLocked(taskId) ?: run {
            if (drivingCount() >= capacity().pages) {
                return null
            }
            val fresh = allocateLocked(null)
            laneOwners[fresh] = taskId
            fresh
        }
        reservedLanes.remove(lane)
        laneProfiles[lane] = profile
        identityOwner = taskId
        identityProfile = profile
        return lane
    }

    private fun laneOfLocked(taskId: String): Int? =
        laneOwners.entries.firstOrNull { it.value == taskId }?.key

    /** The page [taskId] holds (driving or dormant). */
    @Synchronized
    fun laneOf(taskId: String): Int? = laneOfLocked(taskId)

    /** Every page's owner, page index -> task id. */
    @Synchronized
    fun laneOwners(): Map<Int, String> = laneOwners.toMap()

    /** Owners of pages actively driving (dormant
     *  tabs excluded) — the work a queued page is
     *  actually behind. */
    @Synchronized
    fun drivingOwners(): Map<Int, String> =
        laneOwners.filterKeys { it !in reservedLanes }

    /** True when [taskId]'s browser step would queue
     *  right now: the resource bound is full of
     *  other driving pages, or an identity pass
     *  holds its profile. Dormant tabs never make
     *  this true. */
    @Synchronized
    fun allLanesBusyFor(
        taskId: String,
        profile: String = BrowserProfiles.USER
    ): Boolean {
        if (laneOfLocked(taskId) != null) return false
        if (identityOwner != null &&
            identityOwner != taskId &&
            identityProfile == profile
        ) {
            return true
        }
        return drivingCount() >= capacity().pages
    }

    /** Why a page would queue, in plain work terms —
     *  the measured resource reason, never a bare
     *  "busy". Null when a page is available. */
    @Synchronized
    fun queueReason(
        taskId: String,
        profile: String = BrowserProfiles.USER
    ): String? {
        if (!allLanesBusyFor(taskId, profile)) return null
        if (identityOwner != null &&
            identityOwner != taskId &&
            identityProfile == profile
        ) {
            return "an account sign-in step is " +
                "finishing in that profile first"
        }
        return capacity().reason
            ?: "the phone's memory is carrying " +
                "${capacity().pages} browser pages " +
                "already, so this page queues until " +
                "one settles"
    }

    /**
     * End one run: frees its admission slot and its
     * DRIVING slot immediately. With [reserveLane]
     * the page rests as a dormant tab (parked/paused
     * on its exact page for the handoff) without
     * blocking anyone; without it the page is
     * released entirely. Identity exclusivity
     * always ends with the run — a parked identity
     * pass never holds the profile hostage.
     */
    @Synchronized
    fun release(taskId: String, reserveLane: Boolean = false) {
        running.remove(taskId)
        if (identityOwner == taskId) {
            identityOwner = null
            identityProfile = null
        }
        val lane = laneOfLocked(taskId) ?: return
        if (reserveLane) {
            reservedLanes.add(lane)
            evictDormantLocked()
        } else {
            laneOwners.remove(lane)
            reservedLanes.remove(lane)
            laneProfiles.remove(lane)
        }
    }

    /** Drop a task's page entirely (terminal, killed,
     *  or its page no longer needs holding). */
    @Synchronized
    fun releaseLane(taskId: String) {
        val lane = laneOfLocked(taskId) ?: return
        laneOwners.remove(lane)
        reservedLanes.remove(lane)
        laneProfiles.remove(lane)
    }

    /** True when [lane] rests as a dormant tab. */
    @Synchronized
    fun isDormant(lane: Int): Boolean = lane in reservedLanes

    @Synchronized
    fun runningCount(): Int = running.size

    /** Legacy single-owner reading for surfaces that
     *  only need "whose browser work is driving":
     *  the lowest driving page's owner. */
    @Synchronized
    fun browserOwnerTask(): String? =
        drivingOwners().entries.minByOrNull { it.key }?.value

    @Synchronized
    fun isRunning(taskId: String): Boolean = taskId in running
}
