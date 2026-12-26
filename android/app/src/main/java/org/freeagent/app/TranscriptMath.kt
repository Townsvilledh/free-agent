package org.freeagent.app

/** Transcript RecyclerView pure math (v1.0.53):
 *  near-bottom / scroll-target decisions, JVM-pinned.
 *  Scroll honesty preserved: follow new content only
 *  when already near the bottom. */
object TranscriptMath {
    /** Items from the end that still count as near. */
    const val NEAR_BOTTOM_ITEMS = 3

    fun isNearBottom(lastVisible: Int, total: Int): Boolean =
        total <= 0 || lastVisible >= total - 1 - NEAR_BOTTOM_ITEMS

    fun scrollTarget(total: Int): Int =
        if (total <= 0) -1 else total - 1

    /** Window kept attached by RecyclerView recycling;
     *  the adapter holds view refs, only visible rows
     *  attach — long transcripts no longer inflate
     *  every bubble into one ScrollView column. */
    fun attachedBound(total: Int, visible: Int): Int =
        minOf(total, visible + 2 * NEAR_BOTTOM_ITEMS)
}
