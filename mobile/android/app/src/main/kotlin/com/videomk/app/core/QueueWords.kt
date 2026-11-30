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

    /** R293: "1 video didn't upload" / "3 videos didn't upload". */
    fun failedHeadline(count: Int): String = Txt.n(R.plurals.queue_videos_failed, count)

    /** R293: the reason in plain words, in the singular for one video and the plural for several; null when the app does not know it (the headline alone then says it). A single video shows the server's own sentence when it wrote the real limit. */
    fun whyLine(why: WaitWhy?, count: Int, detail: String? = null): String? {
        if (count == 1 && !detail.isNullOrBlank()) return detail
        val res = when (why) {
            WaitWhy.Connection -> R.plurals.queue_why_connection
            WaitWhy.Sending -> R.plurals.queue_why_sending
            WaitWhy.FileGone -> R.plurals.queue_why_gone
            WaitWhy.TooBig -> R.plurals.queue_why_big
            WaitWhy.TooLong -> R.plurals.queue_why_long
            WaitWhy.Plan -> R.plurals.queue_why_plan
            WaitWhy.Paused -> R.plurals.queue_why_paused
            WaitWhy.Daily -> R.plurals.queue_why_daily
            WaitWhy.Refused -> R.plurals.queue_why_refused
            WaitWhy.Unsupported -> R.plurals.queue_why_unsupported
            WaitWhy.Storage -> R.plurals.queue_why_storage
            WaitWhy.Prepare -> R.plurals.queue_why_prepare
            WaitWhy.Closed -> R.plurals.queue_why_closed
            WaitWhy.TooMany -> R.plurals.queue_why_toomany
            null -> return null
        }
        return Txt.n(res, count)
    }

    /** R293: what the Skip action is called ("Skip it" for one, "Skip them" for several). */
    fun skipLabel(count: Int): String = Txt.n(R.plurals.queue_skip_label, count)

    /** R293: the small line under the card, with the real count of what stays in the video; null when nothing would stay (skipping would leave an empty video, so it is not offered). */
    fun skipLine(skipped: Int, staying: Int): String? = when {
        staying <= 0 -> null
        skipped == 1 -> Txt.n(R.plurals.queue_skip_it_line, staying)
        else -> Txt.n(R.plurals.queue_skip_them_line, staying)
    }
}
