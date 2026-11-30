package com.videomk.app

import android.app.Activity
import android.app.Application
import android.os.Build
import android.os.Bundle
import android.os.Debug
import android.os.Handler
import android.os.HandlerThread
import android.os.Looper
import android.os.Process
import android.os.StrictMode
import android.os.SystemClock
import android.view.FrameMetrics
import android.view.Window
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors

/**
 * R284 (debug only): measures what the person feels while a big add runs, inside the app process (no profiler needed), and writes ONE json file:
 *  - frames: every frame's total time from Window.OnFrameMetricsAvailableListener (p50, p90, p99, max, share over 16.7 ms and over 32 ms, frozen frames over 700 ms), and where the
 *    time goes in the slow ones (layout, draw, sync, command issue, input, animation);
 *  - stalls: a watchdog posts to the main looper every 25 ms and times how late it ran: the longest stall, how many over 100, 200, 500 ms, and the main thread's stack at the moment of the worst ones;
 *  - main: the main thread's stack sampled every 20 ms: share idle, and what the busy time is made of (the first com.videomk frame, and a coarse category: bitmap decode, disk, binder, lock);
 *  - strict: StrictMode thread policy violations on the main thread (disk reads and writes, slow calls), with the first com.videomk frame;
 *  - resources every second: Java heap, native heap, GC count and blocking GC count, CPU time of the process (percent of one core), thread count; PSS every 5 s.
 * The probe itself costs a little main-thread time (a stack sample 50 times a second); it is on in the before and the after runs alike.
 */
object PerfProbe {
    private const val SAMPLE_MS = 20L
    private val main = Handler(Looper.getMainLooper())
    private var running = false
    private var label = ""
    private var startedAt = 0L

    private val frames = ArrayList<Long>(20_000)
    private val slowStages = DoubleArray(8)   // sums over frames above 32 ms: layout, draw, sync, command, swap, input, animation, other
    private var slowFrames = 0
    private var frameThread: HandlerThread? = null
    private var attached: Window? = null
    private var listener: Window.OnFrameMetricsAvailableListener? = null

    private val stalls = ArrayList<Pair<Long, Long>>()   // (at ms since start, ms late)
    private val stallStacks = HashMap<String, Int>()
    private var watchdog: Thread? = null

    private val mainBusy = HashMap<String, Int>()
    private val mainCat = HashMap<String, Int>()
    private var samples = 0
    private var idleSamples = 0
    private var sampler: Thread? = null

    private val counters = java.util.concurrent.ConcurrentHashMap<String, java.util.concurrent.atomic.AtomicLong>()
    fun count(name: String) { if (running) counters.getOrPut(name) { java.util.concurrent.atomic.AtomicLong() }.incrementAndGet() }

    private val strict = HashMap<String, Int>()
    private val resources = JSONArray()
    private var resThread: Thread? = null
    private var gcStart = 0L
    private var blockingStart = 0L

    private val lifecycle = object : Application.ActivityLifecycleCallbacks {
        override fun onActivityResumed(a: Activity) { attach(a.window) }
        override fun onActivityPaused(a: Activity) { detach() }
        override fun onActivityCreated(a: Activity, b: Bundle?) {}
        override fun onActivityStarted(a: Activity) {}
        override fun onActivityStopped(a: Activity) {}
        override fun onActivitySaveInstanceState(a: Activity, b: Bundle) {}
        override fun onActivityDestroyed(a: Activity) {}
    }

    private fun attach(w: Window) {
        if (!running || attached === w) return
        detach()
        val t = frameThread ?: HandlerThread("perf-frames").also { it.start(); frameThread = it }
        val l = Window.OnFrameMetricsAvailableListener { _, fm, _ ->
            val total = fm.getMetric(FrameMetrics.TOTAL_DURATION)
            synchronized(frames) {
                frames.add(total)
                if (total > 32_000_000L) {
                    slowFrames++
                    slowStages[0] += fm.getMetric(FrameMetrics.LAYOUT_MEASURE_DURATION) / 1e6
                    slowStages[1] += fm.getMetric(FrameMetrics.DRAW_DURATION) / 1e6
                    slowStages[2] += fm.getMetric(FrameMetrics.SYNC_DURATION) / 1e6
                    slowStages[3] += fm.getMetric(FrameMetrics.COMMAND_ISSUE_DURATION) / 1e6
                    slowStages[4] += fm.getMetric(FrameMetrics.SWAP_BUFFERS_DURATION) / 1e6
                    slowStages[5] += fm.getMetric(FrameMetrics.INPUT_HANDLING_DURATION) / 1e6
                    slowStages[6] += fm.getMetric(FrameMetrics.ANIMATION_DURATION) / 1e6
                    slowStages[7] += (total - fm.getMetric(FrameMetrics.LAYOUT_MEASURE_DURATION) - fm.getMetric(FrameMetrics.DRAW_DURATION) - fm.getMetric(FrameMetrics.SYNC_DURATION) - fm.getMetric(FrameMetrics.COMMAND_ISSUE_DURATION) - fm.getMetric(FrameMetrics.SWAP_BUFFERS_DURATION) - fm.getMetric(FrameMetrics.INPUT_HANDLING_DURATION) - fm.getMetric(FrameMetrics.ANIMATION_DURATION)) / 1e6
                }
            }
        }
        w.addOnFrameMetricsAvailableListener(l, Handler(t.looper))
        attached = w; listener = l
    }

    private fun detach() { val w = attached; val l = listener; if (w != null && l != null) runCatching { w.removeOnFrameMetricsAvailableListener(l) }; attached = null; listener = null }

    /** Frames of the activity that is in front are recorded from now; call [stop] to write the report. */
    fun start(app: Application, name: String) {
        if (running) return
        label = name; running = true; startedAt = SystemClock.uptimeMillis()
        counters.clear(); frames.clear(); stalls.clear(); stallStacks.clear(); mainBusy.clear(); mainCat.clear(); strict.clear(); samples = 0; idleSamples = 0; slowFrames = 0; slowStages.fill(0.0)
        while (resources.length() > 0) resources.remove(0)
        gcStart = stat("art.gc.gc-count"); blockingStart = stat("art.gc.blocking-gc-count")
        app.registerActivityLifecycleCallbacks(lifecycle)
        main.post { findResumed()?.let { attach(it.window) } }
        installStrictMode()
        val mainThread = Looper.getMainLooper().thread
        watchdog = Thread {
            while (running) {
                val posted = SystemClock.uptimeMillis()
                val ran = java.util.concurrent.atomic.AtomicLong(-1L)
                main.post { ran.set(SystemClock.uptimeMillis()) }
                var captured = false
                while (ran.get() < 0 && running) {
                    Thread.sleep(5)
                    if (!captured && SystemClock.uptimeMillis() - posted > 150) { captured = true; stallStacks.merge(describe(mainThread.stackTrace), 1, Int::plus) }
                }
                val late = (if (ran.get() < 0) SystemClock.uptimeMillis() else ran.get()) - posted
                if (late >= 50) synchronized(stalls) { stalls.add((posted - startedAt) to late) }
                Thread.sleep(25)
            }
        }.also { it.isDaemon = true; it.start() }
        sampler = Thread {
            while (running) {
                val st = mainThread.stackTrace
                synchronized(mainBusy) {
                    samples++
                    if (st.isNotEmpty() && (st[0].methodName == "nativePollOnce" || st[0].className.endsWith("MessageQueue") && st[0].methodName == "next")) idleSamples++
                    else { mainBusy.merge(describe(st), 1, Int::plus); mainCat.merge(category(st), 1, Int::plus) }
                }
                Thread.sleep(SAMPLE_MS)
            }
        }.also { it.isDaemon = true; it.start() }
        var lastCpu = Process.getElapsedCpuTime(); var lastWall = SystemClock.elapsedRealtime(); var tick = 0
        resThread = Thread {
            while (running) {
                Thread.sleep(1000)
                val cpu = Process.getElapsedCpuTime(); val wall = SystemClock.elapsedRealtime()
                val rt = Runtime.getRuntime()
                val o = JSONObject()
                    .put("t", (SystemClock.uptimeMillis() - startedAt) / 1000)
                    .put("java_mb", (rt.totalMemory() - rt.freeMemory()) / 1048576.0)
                    .put("native_mb", Debug.getNativeHeapAllocatedSize() / 1048576.0)
                    .put("gc", stat("art.gc.gc-count") - gcStart).put("gc_blocking", stat("art.gc.blocking-gc-count") - blockingStart)
                    .put("cpu_pct_of_one_core", (cpu - lastCpu) * 100.0 / (wall - lastWall).coerceAtLeast(1))
                    .put("threads", threads())
                if (++tick % 5 == 0) o.put("pss_mb", Debug.MemoryInfo().also { Debug.getMemoryInfo(it) }.totalPss / 1024.0)
                synchronized(resources) { resources.put(o) }
                lastCpu = cpu; lastWall = wall
            }
        }.also { it.isDaemon = true; it.start() }
    }

    private fun findResumed(): Activity? = runCatching {
        val at = Class.forName("android.app.ActivityThread")
        val cur = at.getMethod("currentActivityThread").invoke(null)
        val f = at.getDeclaredField("mActivities").also { it.isAccessible = true }
        @Suppress("UNCHECKED_CAST") val map = f.get(cur) as Map<Any, Any>
        map.values.firstNotNullOfOrNull { rec -> val c = rec.javaClass; val paused = c.getDeclaredField("paused").also { it.isAccessible = true }.getBoolean(rec); if (!paused) c.getDeclaredField("activity").also { it.isAccessible = true }.get(rec) as? Activity else null }
    }.getOrNull()

    private fun installStrictMode() {
        val exec = Executors.newSingleThreadExecutor()
        main.post {
            val b = StrictMode.ThreadPolicy.Builder().detectDiskReads().detectDiskWrites().detectNetwork().detectCustomSlowCalls().detectResourceMismatches()
            if (Build.VERSION.SDK_INT >= 26) b.detectUnbufferedIo()
            b.penaltyLog()
            if (Build.VERSION.SDK_INT >= 28) b.penaltyListener(exec) { v -> val d = describe(v.stackTrace); if (!d.startsWith("DebugHooks.") && !d.startsWith("Fake") && !d.startsWith("Load") ) synchronized(strict) { strict.merge(v.javaClass.simpleName + " at " + d, 1, Int::plus) } }
            StrictMode.setThreadPolicy(b.build())
        }
    }

    private fun stat(k: String) = Debug.getRuntimeStat(k)?.toLongOrNull() ?: 0L
    private fun threads(): Int = runCatching { File("/proc/self/status").readLines().first { it.startsWith("Threads:") }.substringAfter(":").trim().toInt() }.getOrDefault(-1)

    /** The first com.videomk frame (what in OUR code was running), else the leaf. Kotlin lambdas collapse to their class. */
    private fun describe(st: Array<StackTraceElement>): String {
        val ours = st.firstOrNull { it.className.startsWith("com.videomk.app") && !it.className.contains("PerfProbe") }
        val leaf = st.firstOrNull()?.let { "${it.className.substringAfterLast('.')}.${it.methodName}" } ?: "?"
        return if (ours != null) "${ours.className.removePrefix("com.videomk.app.")}.${ours.methodName}:${ours.lineNumber}  (leaf $leaf)" else "framework: $leaf"
    }

    private fun category(st: Array<StackTraceElement>): String {
        val all = st.joinToString("|") { it.className + "." + it.methodName }
        return when {
            all.contains("BitmapFactory") || all.contains("ImageDecoder") || all.contains("nativeDecode") -> "bitmap decode"
            all.contains("Binder") || all.contains("BinderProxy") || all.contains("ContentResolver") -> "binder / content resolver"
            all.contains("FileOutputStream") || all.contains("FileInputStream") || all.contains("Os.write") || all.contains("Os.read") || all.contains("fsync") || all.contains("Os.rename") -> "disk io"
            st.firstOrNull()?.let { it.methodName == "monitorEnter" || it.methodName == "park" || it.methodName == "wait" || it.methodName == "lock" } == true -> "lock or wait"
            all.contains("androidx.compose.runtime") && all.contains("Recompos") -> "compose recomposition"
            all.contains("androidx.compose.ui.node") || all.contains("androidx.compose.foundation.lazy") -> "compose layout / lazy"
            all.contains("Choreographer") || all.contains("ViewRootImpl.performTraversals") -> "view traversal"
            else -> "other"
        }
    }

    private fun pct(sorted: List<Long>, p: Double): Double = if (sorted.isEmpty()) 0.0 else sorted[((sorted.size - 1) * p).toInt()] / 1e6
    private fun top(m: Map<String, Int>, n: Int): JSONArray = JSONArray().also { a -> m.entries.sortedByDescending { it.value }.take(n).forEach { a.put(JSONObject().put("n", it.value).put("what", it.key)) } }

    /** Stops, writes `<external files>/perf/<label>.json` and returns the summary. */
    fun stop(app: Application, extra: JSONObject = JSONObject()): JSONObject {
        running = false
        runCatching { watchdog?.join(500); sampler?.join(500); resThread?.join(1500) }
        app.unregisterActivityLifecycleCallbacks(lifecycle)
        main.post { detach() }
        Thread.sleep(300)
        runCatching { frameThread?.quitSafely() }; frameThread = null
        val sorted: List<Long>; val slow: Int
        synchronized(frames) { sorted = frames.sorted(); slow = slowFrames }
        val n = sorted.size
        val over16 = sorted.count { it > 16_700_000L }; val over32 = sorted.count { it > 32_000_000L }; val over700 = sorted.count { it > 700_000_000L }
        val st = synchronized(stalls) { stalls.sortedByDescending { it.second } }
        val rt = Runtime.getRuntime()
        val o = JSONObject().put("label", label).put("seconds", (SystemClock.uptimeMillis() - startedAt) / 1000).put("device", "${Build.MODEL} api ${Build.VERSION.SDK_INT}")
            .put("frames", JSONObject().put("count", n).put("p50_ms", pct(sorted, 0.5)).put("p90_ms", pct(sorted, 0.9)).put("p95_ms", pct(sorted, 0.95)).put("p99_ms", pct(sorted, 0.99)).put("max_ms", pct(sorted, 1.0))
                .put("janky_share_over_16_7ms", if (n == 0) 0.0 else over16 * 1.0 / n).put("share_over_32ms", if (n == 0) 0.0 else over32 * 1.0 / n).put("frozen_over_700ms", over700)
                .put("slow_frame_stage_ms_avg", JSONObject().also { j -> val names = listOf("layout_measure", "draw", "sync", "command_issue", "swap", "input", "animation", "other"); names.forEachIndexed { i, nm -> j.put(nm, if (slow == 0) 0.0 else slowStages[i] / slow) } }))
            .put("stalls", JSONObject().put("longest_ms", st.firstOrNull()?.second ?: 0).put("over_100ms", st.count { it.second >= 100 }).put("over_200ms", st.count { it.second >= 200 }).put("over_500ms", st.count { it.second >= 500 }).put("over_1000ms", st.count { it.second >= 1000 })
                .put("worst", JSONArray().also { a -> st.take(12).forEach { a.put(JSONObject().put("at_s", it.first / 1000).put("late_ms", it.second)) } }).put("stacks_of_stalls", top(stallStacks, 12)))
            .put("main_thread", JSONObject().put("samples", samples).put("idle_share", if (samples == 0) 0.0 else idleSamples * 1.0 / samples).put("busy_share", if (samples == 0) 0.0 else 1.0 - idleSamples * 1.0 / samples)
                .put("busy_by_category", top(mainCat, 12)).put("busy_by_our_code", top(mainBusy, 25)))
            .put("strict_mode", JSONObject().put("violations", strict.values.sum()).put("top", top(strict, 15)))
            .put("heap_end", JSONObject().put("java_mb", (rt.totalMemory() - rt.freeMemory()) / 1048576.0).put("java_max_mb", rt.maxMemory() / 1048576.0))
            .put("counters", JSONObject().also { j -> counters.forEach { (k, v) -> j.put(k, v.get()) } })
            .put("resources", resources).put("extra", extra)
        val dir = File(app.getExternalFilesDir(null), "perf").apply { mkdirs() }
        File(dir, "$label.json").writeText(o.toString(2))
        return o
    }
}
