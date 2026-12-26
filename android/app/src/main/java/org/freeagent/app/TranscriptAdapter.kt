package org.freeagent.app

import android.view.View
import android.view.ViewGroup
import android.widget.FrameLayout
import android.widget.LinearLayout
import androidx.recyclerview.widget.RecyclerView

/**
 * TRANSCRIPT RecyclerView (v1.0.53): replaces the
 * ScrollView+LinearLayout column that inflated every
 * bubble of a long chat at once. Existing bubble
 * builders still create the row views (same styling,
 * menus, voices); the adapter holds them and only
 * visible rows attach inside recycled containers, so
 * a thousand-message chat scrolls without a
 * thousand attached views. LayoutParams gravity/
 * margins from the LinearLayout era are converted to
 * FrameLayout params on bind.
 */
class TranscriptAdapter :
    RecyclerView.Adapter<TranscriptAdapter.Holder>() {

    private val rows = mutableListOf<View>()

    class Holder(val box: FrameLayout) :
        RecyclerView.ViewHolder(box)

    fun add(view: View) {
        rows.add(view)
        notifyItemInserted(rows.size - 1)
    }

    fun clear() {
        val n = rows.size
        rows.clear()
        if (n > 0) notifyItemRangeRemoved(0, n)
    }

    fun contains(view: View): Boolean = rows.contains(view)
    fun rowCount(): Int = rows.size

    override fun getItemCount(): Int = rows.size

    override fun onCreateViewHolder(
        parent: ViewGroup, viewType: Int): Holder {
        val box = FrameLayout(parent.context)
        box.layoutParams = RecyclerView.LayoutParams(
            RecyclerView.LayoutParams.MATCH_PARENT,
            RecyclerView.LayoutParams.WRAP_CONTENT)
        return Holder(box)
    }

    override fun onBindViewHolder(holder: Holder, pos: Int) {
        val view = rows[pos]
        (view.parent as? ViewGroup)?.removeView(view)
        holder.box.removeAllViews()
        val lp = view.layoutParams
        val frame = if (lp is LinearLayout.LayoutParams) {
            FrameLayout.LayoutParams(lp.width, lp.height,
                if (lp.gravity != -1) lp.gravity
                else android.view.Gravity.START).apply {
                setMargins(lp.leftMargin, lp.topMargin,
                    lp.rightMargin, lp.bottomMargin)
                marginStart = lp.marginStart
                marginEnd = lp.marginEnd
            }
        } else FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT,
            FrameLayout.LayoutParams.WRAP_CONTENT)
        view.layoutParams = frame
        holder.box.addView(view)
        // Long-press survives recycling + covers the
        // whole row (Ethuram copy defect, 15 Dec):
        // the recycled container forwards long-press
        // to the bound bubble's own handler, rebound
        // on every bind so it always acts on the
        // message currently in the row.
        holder.box.isLongClickable = view.isLongClickable
        holder.box.setOnLongClickListener {
            if (view.isLongClickable) {
                view.performLongClick()
            } else false
        }
    }

    override fun onViewRecycled(holder: Holder) {
        holder.box.removeAllViews()
        super.onViewRecycled(holder)
    }
}
