package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.withTimeoutOrNull

/** The polling plan of docs/LONG_VIDEO_APP_BUILD_PLAN_2026-11-29.md section 5, as pure functions. */
object LvPollPlan {
    /** The first 30 s after Start: the first stages are quick. */
    const val FAST_UNTIL_MS = 30_000L
    const val FAST_MS = 5_000L
    const val MID_UNTIL_MS = 5 * 60_000L
    const val MID_MS = 10_000L
    const val SLOW_MS = 15_000L
    const val JITTER = 0.10
    /** Failed polls in a row before "Reconnecting…" shows. */
    const val RECONNECTING_AFTER = 2
    /** Failures for this long: the connection line with Try again (the job goes on, on the server). */
    const val GIVE_UP_AFTER_MS = 15 * 60_000L
    private val FAILURE_STEPS_MS = listOf(15_000L, 30_000L, 60_000L)

    /** The gap before the next poll, [sinceStartMs] after the schedule's start (Start, or the return to the screen). */
    fun interval(sinceStartMs: Long): Long = when {
        sinceStartMs < FAST_UNTIL_MS -> FAST_MS
        sinceStartMs < MID_UNTIL_MS -> MID_MS
        else -> SLOW_MS
    }

    /** Plus or minus 10 %, so phones do not line up. [random01] is in [0, 1). */
    fun jittered(baseMs: Long, random01: Double): Long = (baseMs * (1.0 - JITTER + 2 * JITTER * random01)).toLong()

    /** After [consecutiveFailures] failed polls: 15, 30, 60 s, then 60 s; a 429's `Retry-After` wins when it is longer. */
    fun failureDelay(consecutiveFailures: Int, retryAfterSeconds: Int? = null): Long {
        val step = FAILURE_STEPS_MS[(consecutiveFailures - 1).coerceIn(0, FAILURE_STEPS_MS.size - 1)]
        return maxOf(step, (retryAfterSeconds ?: 0) * 1000L)
    }
}

/** Why the poller stopped. [Terminal]: done, degraded, failed or cancelled (one last read gave the result links). */
enum class LvStop { Terminal, NotFound, SignIn, GaveUp, Cancelled }

/** What the screen draws from the poller. [reconnecting]: two polls in a row failed (never shown as a failed job); [problem] is the class under it. */
data class LvPollState(val job: LvJob? = null, val reconnecting: Boolean = false, val problem: LvError? = null, val stopped: LvStop? = null)

/**
 * Polls `GET /long-videos/{id}` on the plan above until the job is terminal. It stops its timer while the app is not on screen ([setForeground] false), and on return does one poll at once
 * and starts the schedule again from the top. A failed poll never fails the job. Time is the coroutine's own (virtual in tests).
 */
class LvPoller(
    private val api: LongVideoApi,
    private val jobId: String,
    private val now: () -> Long,
    private val random01: () -> Double = { Math.random() },
    private val onState: (LvPollState) -> Unit,
) {
    private val foreground = MutableStateFlow(true)
    fun setForeground(on: Boolean) { foreground.value = on }

    /** Runs until the job is terminal or a stop reason; returns that reason. Call again after [LvStop.GaveUp] for "Try again". Cancel the coroutine to stop. */
    suspend fun run(): LvStop {
        var state = LvPollState()
        var scheduleStart = now()
        var failures = 0
        var firstFailureAt = 0L
        var first = true
        while (true) {
            if (!foreground.value) {
                foreground.first { it }            // no timer in the background
                scheduleStart = now(); first = true   // back on screen: one immediate poll, then the schedule from the top
            }
            // the first poll of a run is at once; later ones wait the plan's gap, and the wait ends early when the app goes to the background
            if (!first) {
                val wait = if (failures > 0) LvPollPlan.failureDelay(failures, (state.problem as? LvError.Server)?.retryAfterSeconds) else LvPollPlan.jittered(LvPollPlan.interval(now() - scheduleStart), random01())
                val wentBackground = withTimeoutOrNull(wait) { foreground.first { !it }; true } == true
                if (wentBackground) continue
            }
            first = false
            try {
                val job = api.job(jobId)
                failures = 0
                state = LvPollState(job = job)
                onState(state)
                if (job.terminal) return LvStop.Terminal
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                val err = LvError.of(e)
                when (err) {
                    LvError.SignIn -> { onState(state.copy(problem = err, stopped = LvStop.SignIn)); return LvStop.SignIn }
                    is LvError.NotFound -> { onState(state.copy(problem = err, stopped = LvStop.NotFound)); return LvStop.NotFound }
                    else -> Unit
                }
                if (failures == 0) firstFailureAt = now()
                failures++
                state = state.copy(reconnecting = failures >= LvPollPlan.RECONNECTING_AFTER, problem = err)
                if (now() - firstFailureAt >= LvPollPlan.GIVE_UP_AFTER_MS) { onState(state.copy(stopped = LvStop.GaveUp)); return LvStop.GaveUp }
                onState(state)
            }
        }
    }
}
