package org.freeagent.app

/**
 * The visible browser in chat (2026-11-26, CHAT IS THE
 * ENGINE extension): when a thread's work is in a browser
 * step, her LIVE browser — the real device-lane WebView
 * session — shows as a panel in the conversation, so the
 * work is watchable, never invisible background motion.
 *
 * This component is the panel's state machine, pure over
 * facts the glue reads (the chat's own work record, the
 * browser lane's owner, the user's hold). The panel:
 *
 * - WATCH: her browser work in THIS chat holds the lane;
 *   the panel shows the live session while she drives.
 * - PARKED: the work is parked at his step; the panel
 *   shows the session and the step happens right here —
 *   "Done — hand back to Lille" resumes her (the same
 *   handback the browser screen performs).
 * - USER_HOLD: he took the browser over from a running
 *   task (the run paused); handback resumes her.
 * - WAITING_OTHER: this chat's browser work is waiting
 *   because EVERY lane is busy with other work
 *   (v1.0.39 per-task lanes: with a free lane the work
 *   simply drives its own) — said in one plain line
 *   naming the work ahead, no mechanics.
 * - HIDDEN: the work is not in a browser step (or there
 *   is no work) — no panel at all.
 *
 * Pinned by BrowserPanelTest.
 */
object BrowserPanel {

    enum class State { HIDDEN, WATCH, PARKED, USER_HOLD, WAITING_OTHER }

    const val WAITING_OTHER_LINE =
        "Her browser is busy with work in another chat — " +
            "it comes here when that's done."

    /**
     * The waiting line naming the work ahead (v1.0.39,
     * per-task lanes): shown only when every lane is
     * genuinely busy, and it names that work in work
     * terms — never mechanics. [workTitles] are the
     * lane holders' task titles.
     */
    fun waitingLine(workTitles: List<String>): String =
        waitingLine(workTitles, null)

    /**
     * The waiting line with its resource reason
     * (v1.0.48 Chrome tabs): a page queues only when
     * measured device resources bind, and the panel
     * names that reason — never a bare "busy" while
     * a parked job merely rests. [workTitles] are
     * the DRIVING pages' task titles (dormant tabs
     * are not work anyone is behind).
     */
    fun waitingLine(
        workTitles: List<String>,
        resourceReason: String?
    ): String {
        val named = workTitles.map { it.trim() }
            .filter { it.isNotEmpty() }.distinct().take(2)
        val why = resourceReason?.trim()
            ?.takeIf { it.isNotEmpty() }
        if (named.isEmpty() && why == null) {
            return WAITING_OTHER_LINE
        }
        val head = if (named.isEmpty()) {
            "This job's browser page is queued"
        } else {
            "Her browser pages are driving " +
                named.joinToString(" and ") { "“$it”" } +
                " right now"
        }
        val reason = if (why != null) {
            " — $why."
        } else {
            "."
        }
        return head + reason +
            " This job's browser steps start as soon " +
            "as a page frees; its other work continues " +
            "meanwhile."
    }

    /** The model-facing queued-browser observation
     *  (v1.0.39): a browser step that finds every lane
     *  busy queues honestly and steers the run to its
     *  non-browser steps — the task never sits wholly
     *  idle because another chat holds a lane. */
    const val QUEUED_OBSERVATION =
        "BROWSER_QUEUED: no browser page is free " +
            "right now, so this browser " +
            "step is queued — it has NOT run and the page " +
            "has not changed. Do your non-browser steps " +
            "meanwhile (web_search, read_note, write_note, " +
            "plan_note, memory), then retry the browser " +
            "step; a page frees when that work settles. " +
            "Do not claim anything from a page you have " +
            "not opened."

    /** The queued observation naming the measured
     *  resource reason (v1.0.48). */
    fun queuedObservation(resourceReason: String?): String {
        val why = resourceReason?.trim()
            ?.takeIf { it.isNotEmpty() } ?: return QUEUED_OBSERVATION
        return "BROWSER_QUEUED: this browser step is " +
            "queued because $why — it has NOT run and " +
            "the page has not changed. Do your " +
            "non-browser steps meanwhile (web_search, " +
            "read_note, write_note, plan_note, memory), " +
            "then retry the browser step — queuing is " +
            "never a failure and never a reason to " +
            "finish or give up. Do not claim " +
            "anything from a page you have not opened."
    }

    const val WATCH_LABEL = "Lille's browser — she's driving"
    const val PARKED_LABEL = "Lille's browser — your step"
    const val USER_HOLD_LABEL = "Lille's browser — you're driving"

    // The panel's controls (v1.0.3): small tonal icon
    // buttons in the shared menu language — these labels
    // are their content descriptions (and the test-pinned
    // names); no text bars on the panel itself.
    const val TAKE_OVER_LABEL = "Take over"
    const val HAND_BACK_LABEL = "Done — hand back"
    const val EXPAND_LABEL = "Expand"
    const val SHRINK_LABEL = "Shrink"
    const val CLOSE_LABEL = "Close — she keeps working"

    /** The slim indicator shown while the panel is
     *  dismissed: the browser work continues behind the
     *  chat; one tap brings the panel back. */
    const val INDICATOR_LINE =
        "Lille's browser is working — tap to view"

    /**
     * Whether the panel itself is on screen (v1.0.3).
     * Dismissal is a VIEW choice only: closing the panel
     * never touches the task — the work keeps running in
     * the background exactly as it does when the app is
     * closed. A PARK overrides dismissal: when she needs
     * the user, the panel reopens on its own at the
     * parked page.
     */
    fun panelVisible(state: State, dismissed: Boolean): Boolean =
        when (state) {
            State.HIDDEN -> false
            State.PARKED -> true
            else -> !dismissed
        }

    /**
     * Whether the slim indicator shows (v1.0.3): exactly
     * when the panel would be on screen but the user
     * dismissed it. Parked and hidden states never show
     * it (parked shows the panel; hidden has no work).
     */
    fun indicatorShown(state: State, dismissed: Boolean): Boolean =
        dismissed && state != State.HIDDEN && state != State.PARKED

    /**
     * COMMANDED CLOSE (v1.0.10, Fix 1): "close the
     * browser" in chat is a direct order, stronger
     * than the Close button's dismissal — it hides
     * the panel in EVERY state, a park included (the
     * 1.0.3 park-override governs the button and
     * automatic reopening, not his spoken word). The
     * close holds until the task's state changes (a
     * resume, a handback, a new park) — the glue
     * tracks the state it was commanded in. The work
     * itself is untouched here: the close command's
     * halt lives in BrowserControl's plan + the
     * runner's states.
     */
    fun panelVisible(
        state: State, dismissed: Boolean, closedByCommand: Boolean
    ): Boolean =
        if (closedByCommand) false else panelVisible(state, dismissed)

    /** The indicator under a commanded close: the
     *  chip still offers the one-tap way back for
     *  live work (never for parked or hidden states,
     *  the same exclusions as a dismissal). */
    fun indicatorShown(
        state: State, dismissed: Boolean, closedByCommand: Boolean
    ): Boolean =
        indicatorShown(state, dismissed) ||
            (closedByCommand && state != State.HIDDEN &&
                state != State.PARKED)

    /**
     * @param taskState the chat's newest work record's
     *   state, or null when the chat has no work.
     * @param taskIsBrowser the work uses the browser lane.
     * @param laneHeldByThisChat the browser lane's owner is
     *   this chat's work.
     * @param laneHeldByOther the browser lane's owner is
     *   some other work (another chat's, or a non-chat task).
     * @param userHold the user took the browser over in
     *   this chat (the run paused by his hand).
     */
    fun stateFor(
        taskState: String?,
        taskIsBrowser: Boolean,
        laneHeldByThisChat: Boolean,
        laneHeldByOther: Boolean,
        userHold: Boolean
    ): State {
        if (taskState == null || !taskIsBrowser) return State.HIDDEN
        return when (taskState) {
            TaskStates.PARKED_AT_WALL -> State.PARKED
            TaskStates.PAUSED ->
                if (userHold) State.USER_HOLD else State.HIDDEN
            TaskStates.RUNNING ->
                if (laneHeldByOther && !laneHeldByThisChat) {
                    State.WAITING_OTHER
                } else {
                    State.WATCH
                }
            TaskStates.QUEUED ->
                if (laneHeldByOther) State.WAITING_OTHER else State.HIDDEN
            // 1.0.92 hysteresis: between brain calls a
            // browser task waits on route/network; hiding
            // then reattaching read as flashing / stopped
            // halfway. Stay WATCH with feedback instead.
            TaskStates.WAITING_ROUTE,
            TaskStates.WAITING_NETWORK ->
                if (laneHeldByOther && !laneHeldByThisChat)
                    State.WAITING_OTHER else State.WATCH
            else -> State.HIDDEN
        }
    }
}
