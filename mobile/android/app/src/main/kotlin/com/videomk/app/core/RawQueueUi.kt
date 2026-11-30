package com.videomk.app.core

/**
 * R284: what the screen needs from a big add, and nothing more. The queue can hold thousands of videos; the screen never gets the list. It gets this small summary (counts, the bytes sent, the few
 * videos that are moving right now) at most four times a second, however many chunks arrive in that time, so one tick recomposes one small panel and not the whole Media screen.
 */
data class RawUi(
    val total: Int = 0, val done: Int = 0, val duplicates: Int = 0, val failed: Int = 0,
    val waiting: Int = 0, val uploading: Int = 0, val processing: Int = 0, val held: Int = 0,
    val paused: Boolean = false, val active: Boolean = false,
    /** R294: videos waiting for their next automatic try, and when the first one is due (0: none). The panel says "Trying again in 30 seconds" and offers "Try now". */
    val retrying: Int = 0, val retryAt: Long = 0L,
    val bytesSent: Long = 0L, val bytesTotal: Long = 0L,
    /** Why the pace is lowered or stopped right now (heat, low battery, battery saver), or null. */
    val pace: PaceReason? = null,
    /** The videos that are moving now: uploading, then being finished by the server, then the next in line. At most [STRIP]. */
    val strip: List<RawStripItem> = emptyList(),
    /** One group per kind of problem (a handful at most), however many videos failed. */
    val failures: List<RawFailureGroup> = emptyList(),
) {
    /** Videos still to be added (not done, not failed, not a duplicate). */
    val left: Int get() = (total - done - duplicates - failed).coerceAtLeast(0)
    val fraction: Float get() = if (bytesTotal > 0) (bytesSent.toFloat() / bytesTotal).coerceIn(0f, 1f) else if (total > 0) ((done + duplicates).toFloat() / total).coerceIn(0f, 1f) else 0f
    val visible: Boolean get() = total > 0 || failed > 0 || held > 0

    companion object {
        const val STRIP = 12
        val EMPTY = RawUi()
    }
}

/** One tile of the strip. [percent] is live (read from the queue's own counters, not from the saved list). */
data class RawStripItem(val id: String, val phase: RawPhase, val percent: Int, val poster: String?, val durationMs: Long?, val held: Boolean = false)

data class RawFailureGroup(val problem: RawProblem, val text: String, val count: Int) { val canRetry: Boolean get() = problem.retry }

/** Why uploads slow down or stop (and the one line that says so). */
enum class PaceReason { Heat, LowBattery, BatterySaver, MobileData }

/** How hard the queue may work right now: [parallel] uploads at once; [hold] true means none for now. */
data class RawPace(val parallel: Int, val hold: Boolean = false, val reason: PaceReason? = null) {
    companion object { val FULL = RawPace(RawVideoRules.PARALLEL) }
}

/** What the phone says about itself (cached by the Android side; this is plain data so the rules are tested without a phone). [thermal] is `PowerManager.THERMAL_STATUS_*` (0 none ... 6 shutdown). */
data class DeviceState(val thermal: Int = 0, val batteryPercent: Int = 100, val charging: Boolean = false, val powerSave: Boolean = false, val metered: Boolean = false)

/**
 * "Be kind to the device": the number of uploads at once, and when to wait. Light heat keeps 2 going, moderate heat 1, severe heat stops until it cools; at 15 percent battery (not charging) 1, at 5 percent
 * it waits for the charger; battery saver 1; mobile data 2 (fewer streams, the same total speed). The lowest rule wins; waiting is only for danger (severe heat, nearly empty battery).
 */
object UploadPacing {
    const val THERMAL_LIGHT = 1; const val THERMAL_MODERATE = 2; const val THERMAL_SEVERE = 3
    fun pace(max: Int, d: DeviceState): RawPace {
        var parallel = max; var reason: PaceReason? = null
        fun lower(to: Int, why: PaceReason) { if (to < parallel) { parallel = to; reason = why } }
        if (d.thermal >= THERMAL_SEVERE) return RawPace(0, hold = true, reason = PaceReason.Heat)
        if (!d.charging && d.batteryPercent in 0..5) return RawPace(0, hold = true, reason = PaceReason.LowBattery)
        when (d.thermal) { THERMAL_MODERATE -> lower(1, PaceReason.Heat); THERMAL_LIGHT -> lower(2, PaceReason.Heat) }
        if (!d.charging && d.batteryPercent in 0..15) lower(1, PaceReason.LowBattery)
        if (d.powerSave && !d.charging) lower(1, PaceReason.BatterySaver)
        if (d.metered) lower(2, PaceReason.MobileData)
        return RawPace(parallel.coerceAtLeast(1).coerceAtMost(maxOf(1, max)), false, reason.takeIf { parallel < max })
    }
}

/** A wait that does not hammer: the base doubles with the attempt (500 ms, 1 s, 2 s, up to 32 s), with a spread of plus or minus a quarter so thousands of retries never line up. [unit] is a 0..1 random number. */
fun jitteredBackoff(attempt: Int, baseMillis: Long = 500L, unit: Double = Math.random()): Long {
    val raw = baseMillis * (1L shl (attempt - 1).coerceIn(0, 6))
    return (raw * (0.75 + 0.5 * unit)).toLong()
}
