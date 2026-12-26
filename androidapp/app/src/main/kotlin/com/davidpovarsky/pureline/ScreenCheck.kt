package com.davidpovarsky.pureline

import android.accessibilityservice.AccessibilityService
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.graphics.Rect
import android.os.Build
import android.os.PowerManager
import android.view.WindowManager
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityWindowInfo
import androidx.annotation.RequiresApi
import java.util.concurrent.Executors
import kotlin.coroutines.resume
import kotlin.math.abs
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.cancel
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/** Between the app and the service, also on an Android without the service. */
object Screen {
    data class Measure(val looks: Int = 0, val people: Int = 0, val hidden: Int = 0, val coveredAfter: Long = 0, val decidedAfter: Long = 0)

    /** The service is on and the engine is loaded. Only then may an app go around the filter. */
    val running = MutableStateFlow(false)
    /** The apps that really go around the filter now. */
    val open = MutableStateFlow<Set<String>>(emptySet())
    @Volatile var measured = Measure()
}

/**
 * For apps that refuse the filter's certificate and are therefore sent around it, only when the person chose them: looks at what they
 * show and covers the pictures. On the phone itself; no picture is saved or sent. A person is covered first and examined after,
 * so the picture waits for the decision and not the other way round.
 */
@RequiresApi(Build.VERSION_CODES.UPSIDE_DOWN_CAKE) // only from here can one window be seen without our own covers on it
class ScreenCheck : AccessibilityService() {
    private val worker = Executors.newSingleThreadExecutor { Thread(it, "screen-check").apply { priority = Thread.NORM_PRIORITY - 1 } }
    private val scope = CoroutineScope(SupervisorJob() + worker.asCoroutineDispatcher())
    private val wake = Channel<Unit>(Channel.CONFLATED)
    private var covers: Covers? = null

    override fun onServiceConnected() {
        if (covers != null) return
        val view = Covers(this)
        getSystemService(WindowManager::class.java).addView(view, WindowManager.LayoutParams(
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT,
        ).apply { layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS; fitInsetsTypes = 0; title = "Pureline" })
        covers = view
        scope.launch {
            try {
                Eye(this@ScreenCheck).use { Screen.running.value = true; watch(it, view) }
            } catch (stopped: CancellationException) {
                throw stopped
            } catch (error: Exception) {
                Log.write(error)
            } finally {
                Screen.running.value = false // the chosen apps go back behind the filter
            }
        }
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent) {
        // A cover moves with its picture at once; the next look corrects it.
        if (event.eventType == AccessibilityEvent.TYPE_VIEW_SCROLLED && event.packageName?.toString() in Screen.open.value) {
            val x = event.scrollDeltaX
            val y = event.scrollDeltaY
            if (abs(x) < 5_000 && abs(y) < 5_000) covers?.move(event.windowId, -x.toFloat(), -y.toFloat())
        }
        wake.trySend(Unit)
    }

    override fun onInterrupt() = Unit

    override fun onDestroy() {
        Screen.running.value = false
        scope.cancel()
        worker.shutdown()
        covers?.let { getSystemService(WindowManager::class.java).removeViewImmediate(it) }
        super.onDestroy()
    }

    private class Target(val id: Int, val place: Rect)

    private fun targets(): List<Target> {
        val apps = Screen.open.value
        if (apps.isEmpty() || !getSystemService(PowerManager::class.java).isInteractive) return emptyList()
        return windows.filter { it.type == AccessibilityWindowInfo.TYPE_APPLICATION && it.root?.packageName?.toString() in apps }
            .map { window -> Target(window.id, Rect().also(window::getBoundsInScreen)) }
    }

    private suspend fun watch(eye: Eye, view: Covers) {
        val looks = mutableMapOf<Int, Look>()
        while (true) {
            val targets = targets()
            looks.keys.retainAll(targets.map { it.id }.toSet())
            withContext(Dispatchers.Main) { view.keep(targets.map { it.id }) }
            var still = true
            for (target in targets) {
                if (target.id !in looks) {
                    // Nothing of a new screen is shown before the first look at it.
                    show(view, target, listOf(Cover(Box(0f, 0f, target.place.width().toFloat(), target.place.height().toFloat()), null)))
                    looks[target.id] = Look()
                }
                if (looks.getValue(target.id).at(eye, view, target)) still = false
            }
            // A still screen is looked at less often. Any change the app reports wakes the check at once.
            withTimeoutOrNull(if (targets.isEmpty()) 5_000L else if (still) 1_000L else 1L) { wake.receive() }
            delay(if (targets.isEmpty()) 100 else PACE)
        }
    }

    private suspend fun show(view: Covers, target: Target, covers: List<Cover>, unseeable: Boolean = false) =
        withContext(Dispatchers.Main) { view.show(target.id, target.place, covers, unseeable) }

    private class One(val person: Eye.Person, val look: IntArray, var hide: Boolean?, val meanwhile: Boolean?)

    /** What is known about one window. */
    private inner class Look {
        private val memory = Memory()
        private var last: IntArray? = null
        private var lastTime = 0L
        private var finished = false

        /** True when something changed or is still open. */
        suspend fun at(eye: Eye, view: Covers, target: Target): Boolean {
            val started = System.nanoTime()
            val screen = when (val answer = picture(target.id)) {
                is Shot.Picture -> answer.bitmap
                Shot.Secure -> { last = null; show(view, target, emptyList(), unseeable = true); return false }
                Shot.Later -> return true // the covers of the earlier look stay
            }
            val now = System.currentTimeMillis()
            val whole = eye.look(screen, Box(0f, 0f, screen.width.toFloat(), screen.height.toFloat()), GRID)
            val changed = last?.let { before -> whole.indices.any { abs(whole[it] - before[it]) > 5 } } ?: true
            if (!changed && finished && now - lastTime < 10_000) return false
            last = whole; lastTime = now

            val people = eye.find(screen).map { person ->
                val look = eye.look(screen, person.box)
                val known = memory.same(look, person.box, now)
                One(person, look, known, if (known == null) memory.before(look, person.box, now) else null)
            }
            suspend fun publish() = show(view, target, people.filter { it.hide ?: it.meanwhile ?: true }.map { Covers.over(screen, it.person.box) })
            publish()
            val covered = (System.nanoTime() - started) / 1_000_000
            // A few at a time, so a moving screen is looked at again before all of the old one is examined.
            val open = people.filter { it.hide == null }
            for (one in open.take(FEW)) {
                val hide = eye.hides(screen, one.person)
                one.hide = hide
                memory.add(one.look, one.person.box, hide, now)
                publish()
            }
            finished = open.size <= FEW
            Screen.measured = Screen.Measure(Screen.measured.looks + 1, people.size, people.count { it.hide == true }, covered, (System.nanoTime() - started) / 1_000_000)
            return true
        }
    }

    private sealed interface Shot { class Picture(val bitmap: Bitmap) : Shot; data object Secure : Shot; data object Later : Shot }

    private suspend fun picture(window: Int): Shot = suspendCancellableCoroutine { next ->
        takeScreenshotOfWindow(window, Runnable::run, object : TakeScreenshotCallback {
            override fun onSuccess(result: ScreenshotResult) {
                val copy = result.hardwareBuffer.use { buffer ->
                    Bitmap.wrapHardwareBuffer(buffer, result.colorSpace)?.let { hard -> hard.copy(Bitmap.Config.ARGB_8888, false).also { hard.recycle() } }
                }
                next.resume(copy?.let { Shot.Picture(it) } ?: Shot.Later)
            }
            override fun onFailure(code: Int) = next.resume(if (code == ERROR_TAKE_SCREENSHOT_SECURE_WINDOW) Shot.Secure else Shot.Later)
        })
    }

    private companion object {
        const val PACE = 340L // Android refuses pictures of a window more often than every third of a second
        const val FEW = 3
        const val GRID = 32
    }
}
