package org.freeagent.app

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.webkit.WebViewCompat
import androidx.webkit.WebViewFeature
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.random.Random

class BrowserException(message: String) : Exception(message)

/**
 * The device-lane browser driver (v0.9; per-task lanes
 * v1.0.39; Chrome-tabs pages v1.0.48): one WebView
 * per task page, created on demand, each driven by
 * deterministic ops that
 * mirror the host lane's browse.mjs actions (open/read/
 * click/type/wait/screenshot/eval) with the same
 * semantics.
 *
 * PER-TASK LANES (Ethuram, 2026-12-11 — "Not really
 * multi tasking"): one WebView serialised every job
 * needing the browser. Now each task drives its OWN
 * lane: its own WebView, page, element refs, staged
 * upload, page latch and last-collected state. A run
 * binds its lane on its worker thread ([bindLane]);
 * every op below acts on the bound lane, so two tasks
 * in different chats browse concurrently without
 * touching each other's pages. Unbound callers (panel,
 * sensing, status) read the most recently active lane
 * — reads only; driving ops require a bound lane or
 * fall back to lane 0 only when nobody holds it.
 *
 * IDENTITY (v1.0.45): per-account profiles via
 * AndroidX WebKit multi-profile — the user's sessions
 * in the default jar, Lille's own accounts in the
 * lille-own jar (BrowserProfiles), bound per run and
 * switchable without logging either out. Where the
 * device WebView lacks MULTI_PROFILE there is only
 * one jar: own-account flows then park honestly
 * instead of running in the user's session, and the
 * separation-by-rule below governs. CookieManager
 * itself remains process-wide within a profile. The identity is one shared fact however
 * many pages are open. Separation is kept by rule,
 * not by storage: account-mutating and identity-
 * reading passes are identity-exclusive in TaskGate
 * (no other lane held, no new lane handed out), the
 * identity stamp records which lane read it
 * (SessionIdentity), and stamp freshness is judged
 * against activity on ANY lane ([lastActivityAt] is
 * the max across lanes) because any lane can move the
 * shared sign-in. A task's account precondition is
 * therefore never weakened by another lane's browsing:
 * it can be made stale, never silently wrong — stale
 * stamps are not quoted, they are re-read.
 *
 * - Structural perception via BrowserPerception.COLLECT_JS —
 *   visible text + ref-addressed elements; refs are
 *   reassigned on every collect, per lane.
 * - The WebViews' shared storage (cookies, local
 *   storage, DOM storage) is the persistent on-device
 *   profile: sessions survive app restarts. It never
 *   leaves the app sandbox.
 * - Human pacing before clicks/typing; SPA shells are
 *   waited out on open.
 * - Challenges are detected by BrowserPerception on
 *   every collect and surface as a CHALLENGE result.
 *   Nothing here solves or bypasses one.
 * - PARKED_AT_WALL handoff: the task's OWN lane
 *   WebView is re-parented into the panel /
 *   BrowserActivity so Ethuram passes a human check in
 *   the exact parked page state — attachTo/detach take
 *   the task id and move that lane only.
 *
 * Threading: all ops BLOCK and must be called from a
 * background thread (the task runner's worker). WebView
 * calls hop to the main thread; evaluateJavascript
 * answers are awaited on a latch.
 */
object BrowserSession {

    /** One lane's whole state. Nothing here is shared
     *  between lanes except the platform cookie store. */
    class Lane(val index: Int) {
        @Volatile
        var webView: WebView? = null

        @Volatile
        var pageLatch: CountDownLatch? = null

        @Volatile
        var stagedUpload: File? = null

        @Volatile
        var lastState: BrowserPerception.PageState? = null

        @Volatile
        var lastActivityAt: Long = 0L

        /** The profile jar this lane's WebView serves.
         *  A lane never switches jars in place: a
         *  profile change destroys and recreates the
         *  WebView, so cookies cannot cross. */
        @Volatile
        var profileId: String = BrowserProfiles.USER

        @Volatile
        var fileChooserHook:
            ((ValueCallback<Array<Uri>>) -> Unit)? = null
    }

    private val mainHandler = Handler(Looper.getMainLooper())

    /** Pages by index, created on demand (v1.0.48
     *  Chrome tabs): no fixed pool — TaskGate's
     *  measured resource bound decides how many may
     *  drive at once, dormant parked tabs rest
     *  beyond it until evicted. */
    private val lanes = mutableMapOf<Int, Lane>()

    @Synchronized
    private fun laneAt(index: Int): Lane =
        lanes.getOrPut(index) { Lane(index) }

    @Synchronized
    private fun allLanes(): List<Lane> = lanes.values.toList()

    /** The lane this thread's run drives. Worker threads
     *  bind at run start and unbind at settle; the
     *  binding is how every existing call site reaches
     *  its own lane without threading a lane parameter
     *  through the whole runner. */
    private val bound = ThreadLocal<Int?>()

    fun bindLane(index: Int?) {
        if (index == null) bound.remove() else bound.set(index)
    }

    /** The profile jar this thread's run drives
     *  (v1.0.45). Unbound = the user's profile. */
    private val boundProfile = ThreadLocal<String?>()

    fun bindProfile(profileId: String?) {
        if (profileId == null) boundProfile.remove()
        else boundProfile.set(
            BrowserProfiles.forRecord(profileId))
    }

    fun boundProfile(): String =
        boundProfile.get() ?: BrowserProfiles.USER

    /** Whether this device's WebView can hold separate
     *  per-account jars at all. */
    fun multiProfileSupported(): Boolean = try {
        WebViewFeature.isFeatureSupported(
            WebViewFeature.MULTI_PROFILE)
    } catch (e: Exception) {
        false
    }

    fun boundLane(): Int? = bound.get()

    /** Install the measured-resource probe the gate
     *  bounds driving pages by (v1.0.48): available
     *  memory + low-memory flag + thermal status,
     *  read fresh on every acquire. Idempotent. */
    fun installResourceProbe(context: Context) {
        val app = context.applicationContext
        TaskGate.shared.capacityProvider = {
            try {
                val am = app.getSystemService(
                    Context.ACTIVITY_SERVICE)
                    as android.app.ActivityManager
                val info =
                    android.app.ActivityManager.MemoryInfo()
                am.getMemoryInfo(info)
                val thermal = try {
                    if (android.os.Build.VERSION.SDK_INT >=
                        android.os.Build.VERSION_CODES.Q
                    ) {
                        val pm = app.getSystemService(
                            Context.POWER_SERVICE)
                            as android.os.PowerManager
                        pm.currentThermalStatus
                    } else {
                        -1
                    }
                } catch (e: Exception) {
                    -1
                }
                BrowserResources.capacity(
                    info.availMem / (1024L * 1024L),
                    info.lowMemory,
                    thermal
                )
            } catch (e: Exception) {
                BrowserResources.DEFAULT
            }
        }
    }

    /** The profile jar a record effectively runs in:
     *  its stamped jar when this WebView can hold
     *  separate jars, else the one shared jar — so
     *  identity exclusivity is global exactly when
     *  separation-by-storage is impossible. */
    fun effectiveProfile(stamped: String?): String =
        if (multiProfileSupported()) {
            BrowserProfiles.forRecord(stamped)
        } else {
            BrowserProfiles.USER
        }

    fun lane(index: Int): Lane = laneAt(index)

    /** The lane an op acts on: the bound lane; unbound,
     *  the most recently active lane for reads. Driving
     *  ops from an unbound thread use lane 0 only when
     *  no task holds it — never another task's page. */
    private fun currentLane(): Lane {
        bound.get()?.let { return laneAt(it) }
        return allLanes().maxByOrNull { it.lastActivityAt }
            ?: laneAt(0)
    }

    private fun drivingLane(): Lane {
        bound.get()?.let { return laneAt(it) }
        val owner = TaskGate.shared.laneOwners()[0]
        if (owner != null) {
            throw BrowserException(
                "browser lane is held by other work — " +
                    "this step queues for a lane"
            )
        }
        return laneAt(0)
    }

    /** The most recently collected page state across
     *  lanes (or the bound lane's own, when bound). */
    val lastState: BrowserPerception.PageState?
        get() = currentLane().lastState

    /**
     * The browser's last-activity marker: the newest
     * page activity on ANY lane. SessionIdentity's
     * freshness rule reads it — an identity stamp older
     * than this may never be quoted as the current
     * sign-in, because any lane's page can move the
     * shared cookie identity.
     */
    val lastActivityAt: Long
        get() = allLanes().maxOfOrNull { it.lastActivityAt } ?: 0L

    /** Set by BrowserActivity while it is on screen for
     *  a task: how that lane's file chooser is answered
     *  when no upload is staged (the system picker). */
    fun setFileChooserHook(
        taskId: String?,
        hook: ((ValueCallback<Array<Uri>>) -> Unit)?
    ) {
        val index = taskId?.let { TaskGate.shared.laneOf(it) }
            ?: bound.get() ?: 0
        laneAt(index).fileChooserHook = hook
    }

    /** Legacy single-lane hook surface: lane 0's hook. */
    var fileChooserHook: ((ValueCallback<Array<Uri>>) -> Unit)?
        get() = laneAt(0).fileChooserHook
        set(value) {
            laneAt(0).fileChooserHook = value
        }

    @SuppressLint("SetJavaScriptEnabled")
    @Suppress("DEPRECATION")
    private fun ensure(
        context: Context, lane: Lane,
        wantedProfile: String = boundProfile()
    ): WebView {
        val wanted = wantedProfile
        if (wanted == BrowserProfiles.LILLE_OWN &&
            !BrowserProfiles.canRunOwnAccountFlow(
                multiProfileSupported())
        ) {
            // No separate jar on this device: the own-
            // account flow parks honestly rather than
            // running inside the user's session.
            throw BrowserException(
                "this phone's WebView cannot hold a " +
                    "separate profile for Lille's own " +
                    "account, so that flow is parked " +
                    "instead of running in your signed-in " +
                    "session — NEEDS ETHURAM: update the " +
                    "Android System WebView / Chrome, " +
                    "then retry")
        }
        lane.webView?.let { existing ->
            if (lane.profileId == wanted) return existing
            // Profile switch: fresh WebView in the other
            // jar; the old jar's cookies stay untouched.
            onMain {
                (existing.parent as? ViewGroup)
                    ?.removeView(existing)
                existing.destroy()
            }
            lane.webView = null
            lane.lastState = null
        }
        val created = onMain {
            val wv = WebView(context.applicationContext)
            // v1.0.68 (phone 22 Dec, white/black flashing):
            // a fresh WebView blanks WHITE on every load
            // inside Lille's black panel — page dark, load
            // white, page dark. Paint the blank black so
            // loads read as the app, not a strobe.
            wv.setBackgroundColor(android.graphics.Color.BLACK)
            if (multiProfileSupported()) {
                WebViewCompat.setProfile(wv, wanted)
            }
            wv.settings.javaScriptEnabled = true
            wv.settings.domStorageEnabled = true
            wv.settings.databaseEnabled = true
            wv.settings.setSupportMultipleWindows(false)
            val cookies = CookieManager.getInstance()
            cookies.setAcceptCookie(true)
            cookies.setAcceptThirdPartyCookies(wv, true)
            wv.webViewClient = object : WebViewClient() {
                override fun onPageFinished(view: WebView?, url: String?) {
                    lane.lastActivityAt = System.currentTimeMillis()
                    lane.pageLatch?.countDown()
                }
            }
            wv.webChromeClient = object : WebChromeClient() {
                override fun onShowFileChooser(
                    webView: WebView?,
                    filePathCallback: ValueCallback<Array<Uri>>?,
                    fileChooserParams: WebChromeClient.FileChooserParams?
                ): Boolean {
                    val staged = lane.stagedUpload
                    if (staged != null && staged.isFile) {
                        lane.stagedUpload = null
                        filePathCallback?.onReceiveValue(
                            arrayOf(Uri.fromFile(staged))
                        )
                        return true
                    }
                    val hook = lane.fileChooserHook
                    if (hook != null && filePathCallback != null) {
                        hook(filePathCallback)
                        return true
                    }
                    filePathCallback?.onReceiveValue(null)
                    return true
                }
            }
            wv
        }
        lane.webView = created
        lane.profileId = wanted
        return created
    }

    /** Run `block` on the main thread and return its result.
     *  Inline when already on main; posted + awaited otherwise. */
    @Suppress("UNCHECKED_CAST")
    private fun <T> onMain(block: () -> T): T {
        if (Looper.myLooper() == Looper.getMainLooper()) return block()
        val latch = CountDownLatch(1)
        val holder = arrayOfNulls<Any?>(1)
        val error = arrayOfNulls<Throwable>(1)
        mainHandler.post {
            try {
                holder[0] = block()
            } catch (t: Throwable) {
                error[0] = t
            } finally {
                latch.countDown()
            }
        }
        if (!latch.await(60, TimeUnit.SECONDS)) {
            throw BrowserException("main thread did not answer in time")
        }
        error[0]?.let { throw it }
        return holder[0] as T
    }

    private fun evalJs(
        context: Context, lane: Lane, js: String,
        timeoutMs: Long = 30_000
    ): String? {
        check(Looper.myLooper() != Looper.getMainLooper()) {
            "browser ops must run off the main thread"
        }
        val wv = ensure(context, lane)
        val latch = CountDownLatch(1)
        val holder = arrayOfNulls<String>(1)
        mainHandler.post {
            try {
                wv.evaluateJavascript(js) { value ->
                    holder[0] = value
                    latch.countDown()
                }
            } catch (t: Throwable) {
                latch.countDown()
            }
        }
        if (!latch.await(timeoutMs, TimeUnit.MILLISECONDS)) {
            throw BrowserException("page did not answer (script timeout)")
        }
        return BrowserPerception.unquoteJsResult(holder[0])
    }

    private fun pace() {
        Thread.sleep(700L + Random.nextLong(0, 600))
    }

    /** Collect the bound lane's current page state (also
     *  refreshes its lastState and flushes cookies to the
     *  persistent profile). */
    fun collect(context: Context): BrowserPerception.PageState {
        val lane = drivingLane()
        val json = evalJs(context, lane, BrowserPerception.COLLECT_JS)
            ?: throw BrowserException("page collect returned nothing")
        val state = BrowserPerception.parseCollect(json)
        lane.lastState = state
        lane.lastActivityAt = System.currentTimeMillis()
        // CONTINUOUS SESSION AWARENESS (v1.0.10): every
        // settled page a lane reads is sensed — the
        // browser's sign-in state refreshes from the
        // system's own motion, with no task having to
        // ask. The sensing stamps which lane read it.
        // Sensing never breaks a read.
        try {
            sensePageSettled(context, state, lane.index)
        } catch (e: Exception) {
            // best-effort; the read itself stands.
        }
        try {
            CookieManager.getInstance().flush()
        } catch (e: Exception) {
            // flush is best-effort; storage persists regardless.
        }
        return state
    }

    fun open(context: Context, url: String, settleSeconds: Double = 4.0):
        BrowserPerception.PageState {
        val lane = drivingLane()
        val wv = ensure(context, lane)
        val latch = CountDownLatch(1)
        lane.pageLatch = latch
        onMain { wv.loadUrl(url) }
        latch.await(45, TimeUnit.SECONDS)
        Thread.sleep((settleSeconds * 1000).toLong())
        var state = collect(context)
        // SPA shells (X's onboarding among them) can sit empty
        // behind a slow network before the app bootstraps —
        // returning the blank shell makes the loop act on
        // nothing (v0.8 X proof). Wait the shell out.
        val deadline = System.currentTimeMillis() + 70_000
        while (System.currentTimeMillis() < deadline &&
            state.elements.isEmpty() &&
            state.text.trim().length < 100 &&
            state.challenge == null
        ) {
            Thread.sleep(5_000)
            state = collect(context)
        }
        return state
    }

    fun read(context: Context): BrowserPerception.PageState =
        collect(context)

    fun clickRef(context: Context, ref: Int):
        BrowserPerception.PageState {
        pace()
        val lane = drivingLane()
        val r = evalJs(context, lane, BrowserPerception.clickRefJs(ref))
        if (r == "missing") {
            throw BrowserException(
                "click target missing: ref $ref (call browser_read first)"
            )
        }
        Thread.sleep(2_000)
        return collect(context)
    }

    fun clickText(context: Context, text: String):
        BrowserPerception.PageState {
        pace()
        val lane = drivingLane()
        val r = evalJs(context, lane, BrowserPerception.clickTextJs(text))
        if (r == "NOT FOUND") {
            throw BrowserException("click text not found: $text")
        }
        Thread.sleep(2_000)
        return collect(context)
    }

    /** Tap a Set-of-Marks region (v1.0.4): the fallback for
     *  pages with no element tree. Marks come from the
     *  bound lane's LAST collected state. */
    fun clickMark(context: Context, n: Int):
        BrowserPerception.PageState {
        pace()
        val lane = drivingLane()
        val state = lane.lastState
            ?: throw BrowserException("no page collected yet — browser_read first")
        val mark = BrowserPerception.mark(BrowserPerception.marksFor(state), n)
            ?: throw BrowserException(
                "no mark $n on this page (marks exist only when the " +
                    "page gives no element tree — browser_read again)"
            )
        val wv = ensure(context, lane)
        onMain {
            val x = mark.cx * wv.width
            val y = mark.cy * wv.height
            val down = android.view.MotionEvent.obtain(
                android.os.SystemClock.uptimeMillis(),
                android.os.SystemClock.uptimeMillis(),
                android.view.MotionEvent.ACTION_DOWN, x, y, 0
            )
            val up = android.view.MotionEvent.obtain(
                down.downTime,
                android.os.SystemClock.uptimeMillis() + 60,
                android.view.MotionEvent.ACTION_UP, x, y, 0
            )
            wv.dispatchTouchEvent(down)
            wv.dispatchTouchEvent(up)
            down.recycle()
            up.recycle()
        }
        Thread.sleep(2_000)
        return collect(context)
    }

    /** Type into a field by ref, on the bound lane. The
     *  live probe is the driver-side half of the type
     *  guards: plain typing into a SECRET field is
     *  refused (SECRET_FIELD), and a vault value into a
     *  non-secret field is refused (NOT_A_SECRET_FIELD).
     *  The value itself is never logged or returned. */
    fun type(
        context: Context, ref: Int, value: String, secret: Boolean
    ): BrowserPerception.PageState {
        pace()
        val lane = drivingLane()
        val probeJson = evalJs(
            context, lane, BrowserPerception.typeProbeJs(ref)
        ) ?: throw BrowserException("type probe returned nothing: ref $ref")
        val probe = JSONObject(probeJson)
        if (probe.optBoolean("missing", false)) {
            throw BrowserException(
                "type target missing: ref $ref (call browser_read first — " +
                    "refs are assigned per read)"
            )
        }
        val probeSecret = probe.optBoolean("secret", false)
        if (probeSecret && !secret) {
            throw BrowserException(
                "SECRET_FIELD: ref $ref is a password/secret field — " +
                    "browser_type refuses it; use browser_type_secret " +
                    "with a vault key name"
            )
        }
        if (!probeSecret && secret) {
            throw BrowserException(
                "NOT_A_SECRET_FIELD: ref $ref is not a password/secret " +
                    "field — the vault value was NOT typed"
            )
        }
        val r = evalJs(
            context, lane, BrowserPerception.typeSetJs(ref, value)
        )
        if (r == "missing") {
            throw BrowserException("type target missing: ref $ref")
        }
        Thread.sleep(350)
        return collect(context)
    }

    fun waitText(
        context: Context, text: String, timeoutSeconds: Double = 30.0
    ): BrowserPerception.PageState {
        val deadline = System.currentTimeMillis() +
            (timeoutSeconds * 1000).toLong()
        var state = collect(context)
        while (System.currentTimeMillis() < deadline) {
            if (state.text.lowercase().contains(text.lowercase())) {
                return state
            }
            Thread.sleep(1_200)
            state = collect(context)
        }
        throw BrowserException("wait_text timed out: ${text.take(60)}")
    }

    fun waitSeconds(context: Context, seconds: Double):
        BrowserPerception.PageState {
        Thread.sleep((seconds * 1000).toLong())
        return collect(context)
    }

    /** Evaluate one of BrowserPerception's fixed X-lane scripts
     *  on the bound lane and return its (unquoted) string
     *  value. Internal machinery only — never a
     *  model-supplied expression. */
    fun evalValue(context: Context, js: String): String? =
        evalJs(context, drivingLane(), js)

    /** Stage a file for the bound lane's next file chooser. */
    fun stageUpload(file: File) {
        drivingLane().stagedUpload = file
    }

    /** True while the bound lane's staged upload has not
     *  yet been consumed by a file chooser. */
    fun stagedUploadPending(): Boolean =
        drivingLane().stagedUpload != null

    fun screenshot(context: Context, dir: File, name: String): File {
        val lane = drivingLane()
        val wv = ensure(context, lane)
        val bmp = onMain {
            val w = if (wv.width > 0) wv.width else 1080
            val h = if (wv.height > 0) wv.height else 1920
            if (wv.width == 0) {
                wv.measure(
                    android.view.View.MeasureSpec.makeMeasureSpec(
                        w, android.view.View.MeasureSpec.EXACTLY
                    ),
                    android.view.View.MeasureSpec.makeMeasureSpec(
                        h, android.view.View.MeasureSpec.EXACTLY
                    )
                )
                wv.layout(0, 0, w, h)
            }
            val bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(bitmap)
            wv.draw(canvas)
            bitmap
        }
        dir.mkdirs()
        val out = File(dir, name)
        FileOutputStream(out).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
        return out
    }

    // ---------- PARKED_AT_WALL handoff (re-parenting) ----------

    /** The lane a task's page lives on: its held/reserved
     *  lane, else the bound lane, else lane 0. */
    private fun laneForTask(taskId: String?): Lane {
        // A named task shows its OWN page, never
        // another task's: if it holds none (evicted
        // dormant tab, fresh process), it takes a
        // page of its own rather than falling back
        // to lane 0's possibly foreign page.
        val index = taskId?.let {
            TaskGate.shared.laneOf(it)
                ?: TaskGate.shared.acquireLane(it)
        } ?: bound.get() ?: 0
        return laneAt(index)
    }

    /** Apply the gate's dormant/eviction state to
     *  the real WebViews (v1.0.48): parked pages
     *  pause as dormant tabs, evicted tabs are
     *  destroyed, driving pages resume. Called by
     *  the worker after every settle. */
    fun syncPageStates() {
        for (index in TaskGate.shared.drainEvictions()) {
            val lane = synchronized(this) { lanes.remove(index) }
            lane?.webView?.let { wv ->
                mainHandler.post {
                    (wv.parent as? ViewGroup)?.removeView(wv)
                    wv.destroy()
                }
            }
            if (lane != null) lane.webView = null
        }
        for (lane in allLanes()) {
            val wv = lane.webView ?: continue
            val dormant = TaskGate.shared.isDormant(lane.index)
            mainHandler.post {
                try {
                    if (dormant) wv.onPause() else wv.onResume()
                } catch (e: Exception) {
                    // pause/resume is best-effort.
                }
            }
        }
    }

    /** Move the task's own lane WebView into `container`
     *  (panel / BrowserActivity) so Ethuram sees — and
     *  can pass — the exact parked page. Main thread
     *  only (activity lifecycle). */
    fun attachTo(
        context: Context, container: ViewGroup, taskId: String? = null,
        recordProfile: String? = null
    ) {
        val lane = laneForTask(taskId)
        // v1.0.70: the attach is a view of the lane's
        // page in ITS jar — never the UI thread's
        // unbound USER default, which destroyed her
        // lille-own page on every panel show.
        val wanted = BrowserProfiles.attachProfile(
            lane.profileId, lane.webView != null,
            recordProfile, multiProfileSupported()
        )
        val wv = ensure(context, lane, wanted)
        (wv.parent as? ViewGroup)?.removeView(wv)
        container.addView(
            wv,
            ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT
            )
        )
    }

    /** Take a lane's WebView back from the handoff
     *  screen. With no task named, every lane detaches
     *  (the panel hid; no lane's page is touched). */
    fun detach(taskId: String? = null) {
        val targets = if (taskId != null) {
            listOf(laneForTask(taskId))
        } else {
            allLanes()
        }
        for (lane in targets) {
            val wv = lane.webView ?: continue
            (wv.parent as? ViewGroup)?.removeView(wv)
        }
    }

    fun currentUrl(): String = currentLane().lastState?.url ?: ""

    /** A named task's lane URL (its resting page), or ""
     *  when it holds no lane. */
    fun currentUrl(taskId: String): String {
        val index = TaskGate.shared.laneOf(taskId) ?: return ""
        return laneAt(index).lastState?.url ?: ""
    }
}
