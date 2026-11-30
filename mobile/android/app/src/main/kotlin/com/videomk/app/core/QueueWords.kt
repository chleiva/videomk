package com.videomk.app.core

import com.videomk.app.R

/**
 * R293: the one plain line a Videos card shows for a request that is not moving yet, so it never says only "waiting". Pure (the clock is a parameter), so every case is a unit test.
 * Calm, no blame, sentence case; TalkBack reads the same sentence the card shows.
 */
object QueueWords {
    /** Whole seconds until [atMillis], rounded up (so the card never reads 0 while a second is left); 0 or less once it is due. */
    fun secondsLeft(atMillis: Long, nowMillis: Long): Long = if (atMillis <= nowMillis) 0L else (atMillis - nowMillis + 999) / 1000

    /** The countdown sentence: seconds under a minute, whole minutes (rounded up) from a minute on; "Trying again…" when it is due or running. */
    fun retryLine(secondsLeft: Long): String = when {
        secondsLeft <= 0 -> Txt.s(R.string.queue_retrying)
        secondsLeft < 60 -> Txt.n(R.plurals.queue_retry_seconds, secondsLeft.toInt())
        else -> Txt.n(R.plurals.queue_retry_minutes, ((secondsLeft + 59) / 60).toInt())
    }

    /** True while the card counts down (the only state that needs a clock): a try is planned for later. */
    fun counting(state: PendingVideo.State, nowMillis: Long): Boolean = state is PendingVideo.State.Retrying && state.atMillis > nowMillis

    /** The line for a waiting state at [nowMillis]; null for states that are not about waiting (the card has its own words for them). */
    fun line(state: PendingVideo.State, nowMillis: Long): String? = when (state) {
        PendingVideo.State.Waiting -> Txt.s(R.string.lib_pending_sending)
        is PendingVideo.State.Preparing -> Txt.s(R.string.queue_preparing, minOf(state.done + 1, state.total).coerceAtLeast(1), state.total)
        is PendingVideo.State.Retrying -> retryLine(secondsLeft(state.atMillis, nowMillis))
        PendingVideo.State.SignIn -> Txt.s(R.string.queue_sign_in)
        else -> null
    }
}
