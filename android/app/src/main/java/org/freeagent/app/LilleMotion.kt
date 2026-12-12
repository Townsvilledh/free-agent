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

    // ---- ember rendering (v1.0.44) ----
    // The flourish itself: a short rise of orange embers
    // from the mascot, CELEBRATE_MS at most, alpha/
    // translation only, self-removing. It plays ONLY
    // through playEmbersIfAllowed, which re-checks the
    // celebration gate and the motion mode — rendering
    // can never celebrate unverified, partial, routine
    // or already-celebrated work, and Reduced/Off show
    // the state in words instead. Wiring a verified-
    // major signal into MainActivity is following-build
    // scope: no such signal reaches the chat surface
    // today, and a chat reply landing is routine, so
    // nothing calls this yet rather than faking a major
    // completion.

    /** One ember particle's deterministic spec. */
    data class Ember(
        val xFraction: Float,
        val riseFraction: Float,
        val radiusDp: Float,
        val delayFraction: Float
    )

    /** Deterministic ember field: same spec every play,
     *  no randomness implying progress or magnitude. */
    fun emberSpec(count: Int = 14): List<Ember> =
        (0 until count).map { i ->
            val t = if (count <= 1) 0.5f
                else i.toFloat() / (count - 1)
            Ember(
                xFraction = 0.15f + 0.7f * t,
                riseFraction = 0.55f +
                    0.4f * kotlin.math.sin(
                        (t * 3.14159f).toDouble()
                    ).toFloat(),
                radiusDp = 1.6f + 1.4f *
                    kotlin.math.sin(
                        (t * 6.28318f).toDouble()
                    ).toFloat().let { kotlin.math.abs(it) },
                delayFraction = 0.35f * t
            )
        }

    /** Gate-checked ember entry: returns true only when
     *  embers actually played. */
    fun playEmbersIfAllowed(
        context: Context,
        parent: android.view.ViewGroup,
        taskId: String,
        verified: Boolean,
        partial: Boolean,
        openItems: Int,
        major: Boolean
    ): Boolean {
        if (!celebrationAllowed(
                verified, partial, openItems, major,
                wasCelebrated(context, taskId)
            )
        ) {
            return false
        }
        if (mode(context) != Mode.FULL) return false
        markCelebrated(context, taskId)
        val view = EmberView(context)
        parent.addView(
            view,
            android.view.ViewGroup.LayoutParams(
                android.view.ViewGroup.LayoutParams.MATCH_PARENT,
                android.view.ViewGroup.LayoutParams.MATCH_PARENT
            )
        )
        view.play {
            parent.removeView(view)
        }
        return true
    }
}

/** Canvas ember overlay: particles rise and fade over
 *  CELEBRATE_MS, then the view removes itself via the
 *  completion callback. Non-interactive. */
class EmberView(context: Context) : View(context) {

    private val paint = android.graphics.Paint(
        android.graphics.Paint.ANTI_ALIAS_FLAG
    ).apply { color = 0xFFF7931A.toInt() }
    private var progress = 0f
    private var animator: ValueAnimator? = null

    init {
        isClickable = false
        isFocusable = false
        importantForAccessibility =
            IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    fun play(onDone: () -> Unit) {
        animator?.cancel()
        animator = ValueAnimator.ofFloat(0f, 1f).apply {
            duration = LilleMotion.CELEBRATE_MS
            interpolator = LilleMotion.EASE_LILLE
            addUpdateListener {
                progress = it.animatedValue as Float
                invalidate()
            }
            addListener(
                object : android.animation.AnimatorListenerAdapter() {
                    override fun onAnimationEnd(
                        animation: android.animation.Animator
                    ) {
                        onDone()
                    }
                }
            )
            start()
        }
    }

    override fun onDetachedFromWindow() {
        animator?.cancel()
        animator = null
        super.onDetachedFromWindow()
    }

    override fun onDraw(canvas: android.graphics.Canvas) {
        super.onDraw(canvas)
        val density = resources.displayMetrics.density
        for (ember in LilleMotion.emberSpec()) {
            val local = ((progress - ember.delayFraction) /
                (1f - ember.delayFraction))
                .coerceIn(0f, 1f)
            if (local <= 0f) continue
            paint.alpha = (255f * (1f - local)).toInt()
            val x = width * ember.xFraction
            val y = height * (0.92f -
                ember.riseFraction * local)
            canvas.drawCircle(
                x, y, ember.radiusDp * density, paint
            )
        }
    }
}
