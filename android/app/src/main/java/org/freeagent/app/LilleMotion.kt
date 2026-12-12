package org.freeagent.app

import android.animation.ObjectAnimator
import android.animation.ValueAnimator
import android.content.Context
import android.provider.Settings
import android.view.View
import android.view.animation.PathInterpolator

/**
 * Motion tokens + helper (v1.0.43 motion quick wins).
 * Durations/easings/distances from the motion addendum
 * section 4; honesty law: motion never implies progress
 * or celebrates unverified completion — embers only on
 * major VERIFIED completions, deduplicated, never
 * routine; partial/failed finishes get no celebration.
 * Motion on by default, reduced-motion respected (system
 * animator scale + the Motion setting: Full / Reduced /
 * Off). Animate alpha/translation/scale only; loops run
 * foreground-only in the relevant state and cancel on
 * detach.
 */
object LilleMotion {

    const val PRESS_MS = 110L
    const val MICRO_MS = 160L
    const val ENTER_MS = 250L
    const val EXIT_MS = 180L
    const val ONSCREEN_MS = 300L
    const val SIGNATURE_MS = 420L
    const val CELEBRATE_MS = 700L
    const val AMBIENT_MS = 1300L

    val EASE_LILLE = PathInterpolator(0.32f, 0.72f, 0.24f, 1f)
    val EASE_EXIT = PathInterpolator(0.4f, 0f, 1f, 1f)
    val EASE_PRESS = PathInterpolator(0.2f, 0f, 0f, 1f)
    val EASE_SIGNATURE = PathInterpolator(0.2f, 1.25f, 0.35f, 1f)

    enum class Mode { FULL, REDUCED, OFF }

    private const val PREFS = "lille_motion"
    private const val KEY_MODE = "mode"

    fun mode(context: Context): Mode {
        val saved = context.getSharedPreferences(
            PREFS, Context.MODE_PRIVATE
        ).getString(KEY_MODE, null)
        return when (saved) {
            "reduced" -> Mode.REDUCED
            "off" -> Mode.OFF
            "full" -> Mode.FULL
            else -> if (systemReducedMotion(context)) {
                Mode.REDUCED
            } else {
                Mode.FULL
            }
        }
    }

    fun setMode(context: Context, mode: Mode) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit()
            .putString(KEY_MODE, mode.name.lowercase())
            .apply()
    }

    fun systemReducedMotion(context: Context): Boolean =
        try {
            Settings.Global.getFloat(
                context.contentResolver,
                Settings.Global.ANIMATOR_DURATION_SCALE, 1f
            ) == 0f
        } catch (e: Exception) {
            false
        }

    /** Duration under the mode: Off = 0 (cuts), Reduced =
     *  fades only at micro duration, Full = token. */
    fun duration(context: Context, tokenMs: Long): Long =
        when (mode(context)) {
            Mode.OFF -> 0L
            Mode.REDUCED -> minOf(tokenMs, MICRO_MS)
            Mode.FULL -> tokenMs
        }

    fun loopsAllowed(context: Context): Boolean =
        mode(context) == Mode.FULL

    /** Message/card entrance: 6dp rise + fade, once.
     *  Never delays tappability. */
    fun enter(context: Context, view: View) {
        val ms = duration(context, ENTER_MS)
        if (ms == 0L) return
        val rise = 6f * view.resources.displayMetrics.density
        view.alpha = 0f
        view.translationY = rise
        view.animate().alpha(1f).translationY(0f)
            .setDuration(ms).setInterpolator(EASE_LILLE)
            .start()
    }

    /** Press feedback: scale token by surface kind.
     *  Returns the touch listener to attach; ripple/state
     *  layer stays the background's job. */
    fun pressScale(view: View, scale: Float = 0.98f) {
        view.setOnTouchListener { v, event ->
            when (event.actionMasked) {
                android.view.MotionEvent.ACTION_DOWN ->
                    v.animate().scaleX(scale).scaleY(scale)
                        .setDuration(PRESS_MS)
                        .setInterpolator(EASE_PRESS).start()
                android.view.MotionEvent.ACTION_UP,
                android.view.MotionEvent.ACTION_CANCEL ->
                    v.animate().scaleX(1f).scaleY(1f)
                        .setDuration(PRESS_MS)
                        .setInterpolator(EASE_PRESS).start()
            }
            false
        }
    }

    /** Mascot state cross-fade + settle scale. */
    fun mascotSwap(context: Context, view: View) {
        val ms = duration(context, MICRO_MS)
        if (ms == 0L) return
        view.scaleX = 0.96f
        view.scaleY = 0.96f
        view.alpha = 0.6f
        view.animate().scaleX(1f).scaleY(1f).alpha(1f)
            .setDuration(ms).setInterpolator(EASE_LILLE)
            .start()
    }

    /** Antenna breath for thinking/working/waiting:
     *  scale 1.0->1.12, alpha 0.75->1.0, foreground-only
     *  loop. Caller cancels on state change/detach. */
    fun antennaBreath(
        context: Context, view: View
    ): ValueAnimator? {
        if (!loopsAllowed(context)) return null
        val anim = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = AMBIENT_MS
            repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE
            interpolator = EASE_LILLE
            addUpdateListener { va ->
                val t = va.animatedValue as Float
                val scale = 1f + 0.12f * t
                view.scaleX = scale
                view.scaleY = scale
                view.alpha = 0.75f + 0.25f * t
            }
        }
        view.addOnAttachStateChangeListener(
            object : View.OnAttachStateChangeListener {
                override fun onViewAttachedToWindow(v: View) {}
                override fun onViewDetachedFromWindow(v: View) {
                    anim.cancel()
                    v.scaleX = 1f
                    v.scaleY = 1f
                    v.alpha = 1f
                }
            }
        )
        anim.start()
        return anim
    }

    /** Mascot tap: small playful nod (decided). */
    fun mascotTap(context: Context, view: View) {
        val ms = duration(context, SIGNATURE_MS)
        if (ms == 0L) return
        ObjectAnimator.ofFloat(
            view, "rotation", 0f, -6f, 5f, 0f
        ).apply {
            duration = ms
            interpolator = EASE_SIGNATURE
            start()
        }
    }

    // ---- verified-completion celebration gate ----
    // Embers/recognition only on major verified
    // completions, deduplicated per task, once-ever
    // recognition moments. The gate is pure over the
    // record evidence; rendering is the caller's.

    fun celebrationAllowed(
        verified: Boolean, partial: Boolean,
        openItems: Int, major: Boolean,
        alreadyCelebrated: Boolean
    ): Boolean =
        verified && !partial && openItems == 0 && major &&
            !alreadyCelebrated

    fun markCelebrated(context: Context, taskId: String) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putBoolean("celebrated:$taskId", true)
            .apply()
    }

    fun wasCelebrated(context: Context, taskId: String): Boolean =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getBoolean("celebrated:$taskId", false)

    /** Once-ever recognition moments: first task done,
     *  first verified receipt. True only the first time
     *  each is claimed. */
    fun claimRecognition(context: Context, moment: String): Boolean {
        val prefs = context.getSharedPreferences(
            PREFS, Context.MODE_PRIVATE
        )
        val key = "recognition:$moment"
        if (prefs.getBoolean(key, false)) return false
        prefs.edit().putBoolean(key, true).apply()
        return true
    }
}
