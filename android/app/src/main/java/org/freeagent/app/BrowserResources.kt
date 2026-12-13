package org.freeagent.app

/**
 * Chrome-tabs resource bound (v1.0.48, Ethuram
 * 2026-12-13: "The browser still doesn't multi
 * task" — his model is Chrome, different pages at
 * once). Concurrency is bounded ONLY by measured
 * device resources, never by an artificial lane
 * count: this pure judge turns a memory/thermal
 * reading into how many browser pages may DRIVE at
 * once, and names the resource reason when that
 * bound is tight, so the panel can say why a page
 * queues instead of a bare "busy".
 *
 * A Galaxy A12 (4GB) with healthy free memory
 * carries several WebView pages; the bound only
 * bites when free memory is genuinely low or the
 * phone is thermally throttling. Parked pages are
 * dormant tabs and never count against this bound
 * (TaskGate) — only pages actively driving do.
 */
object BrowserResources {

    /** How many pages may drive at once, and — when
     *  the bound is resource-tight — the plain
     *  reason, in work terms, for the panel. */
    data class Capacity(
        val pages: Int,
        val reason: String?
    )

    /** Thermal status at/above which the phone is
     *  throttling hard enough to shed pages
     *  (PowerManager.THERMAL_STATUS_SEVERE = 3). */
    const val THERMAL_SEVERE = 3

    /**
     * Judge capacity from a measured reading.
     * [availMemMb] is the system's available memory,
     * [lowMemory] its low-memory flag, [thermal] the
     * PowerManager thermal status (0 = none, -1 =
     * unknown). Each driving WebView page is
     * budgeted ~180MB of headroom on top of a
     * reserve the rest of the app keeps; the result
     * is at least one page (a single page always
     * runs — the bound queues EXTRA pages, it never
     * stops the first).
     */
    fun capacity(
        availMemMb: Long,
        lowMemory: Boolean,
        thermal: Int
    ): Capacity {
        if (lowMemory || availMemMb < 350) {
            return Capacity(
                1,
                "the phone's memory is tight right " +
                    "now (${availMemMb}MB free), so " +
                    "extra browser pages queue until " +
                    "it eases"
            )
        }
        var pages = when {
            availMemMb >= 1100 -> 5
            availMemMb >= 800 -> 4
            availMemMb >= 550 -> 3
            else -> 2
        }
        var reason: String? = null
        if (thermal >= THERMAL_SEVERE && pages > 2) {
            pages = 2
            reason = "the phone is running hot, so " +
                "extra browser pages queue until it " +
                "cools"
        } else if (pages <= 2) {
            reason = "the phone has ${availMemMb}MB " +
                "of memory free, so extra browser " +
                "pages queue until more frees up"
        }
        return Capacity(pages, reason)
    }

    /** No reading yet (probe not installed): a
     *  healthy-phone default, never a single lane. */
    val DEFAULT = Capacity(4, null)
}
