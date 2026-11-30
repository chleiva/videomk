package com.videomk.app.core

/**
 * R294 (owner, 30 Nov: "If it's just a simple refusal, why there wasn't a retrial? Why the phone doesn't have kind of incremental back off to retry?"): anything "Try again" can fix is tried again by the app
 * itself, on a growing ladder with a spread, and only a failure that a retry cannot fix (or an hour of failures in a row) is handed to the person. Pure: the clock and the random number are parameters.
 *
 * The ladder: 5 s, 15 s, 30 s, 1 min, 2 min, 5 min, 10 min, then every 15 minutes, each wait spread by plus or minus 20 percent so thousands of retries never line up. A success resets it. The same ladder serves
 * the whole-video queue, the clip pipeline and the photo queue (their own short in-call retries stay; this is what comes after them).
 */
object UploadBackoff {
    val LADDER = longArrayOf(5_000, 15_000, 30_000, 60_000, 120_000, 300_000, 600_000)
    const val TAIL_MILLIS = 900_000L
    /** After this long of failures in a row the person is asked (about one hour). */
    const val GIVE_UP_MILLIS = 3_600_000L
    const val SPREAD = 0.2

    /** The wait before try number [failures] + 1, without the spread: [failures] is how many failed in a row so far (1 = the first failure just happened). */
    fun baseMillis(failures: Int): Long = if (failures <= 0) 0L else if (failures <= LADDER.size) LADDER[failures - 1] else TAIL_MILLIS

    /** The wait with its spread; [unit] is a 0..1 random number (0.5 = no change). */
    fun delayMillis(failures: Int, unit: Double = Math.random()): Long = (baseMillis(failures) * (1.0 - SPREAD + 2 * SPREAD * unit.coerceIn(0.0, 1.0))).toLong()

    /** Problems a retry can fix: the connection, a time-out or a server hiccup, an expired link, a part the storage refused, the server pausing for a while, or a failure nobody could name. */
    fun autoRetry(p: RawProblem): Boolean = when (p) {
        RawProblem.Offline, RawProblem.Upload, RawProblem.Server, RawProblem.Paused, RawProblem.Other -> true
        else -> false   // file gone, too big or too long, refused for content, plan or daily limit, full library: only the person can change those
    }

    fun autoRetry(p: VideoProblem): Boolean = when (p) {
        VideoProblem.Offline, VideoProblem.PrepFailed, VideoProblem.Paused, VideoProblem.Other -> true
        else -> false
    }

    /** What to do with a failure: try again at [Retry.atMillis] (with the new count of failures in a row and when the streak began), or hand it to the person. */
    sealed interface Decision {
        data class Retry(val atMillis: Long, val failures: Int, val since: Long) : Decision
        data object GiveUp : Decision
    }

    /** [failures] and [since] are the streak so far (0 and 0: none); [retryable]: [autoRetry] said yes. */
    fun decide(retryable: Boolean, failures: Int, since: Long, now: Long, unit: Double = Math.random()): Decision {
        if (!retryable) return Decision.GiveUp
        val start = since.takeIf { it > 0 } ?: now
        if (now - start >= GIVE_UP_MILLIS) return Decision.GiveUp
        val n = failures + 1
        return Decision.Retry(now + delayMillis(n, unit), n, start)
    }
}
