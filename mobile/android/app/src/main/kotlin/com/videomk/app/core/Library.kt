package com.videomk.app.core

import com.videomk.app.R
import java.util.UUID
import kotlin.math.exp

/**
 * A video the user just asked for. It shows up in the list immediately (before the server has answered) and hands over to the
 * server's own row once that exists, so the user can keep browsing and queue more videos while they wait.
 */
data class PendingVideo(
    /** Doubles as the request's idempotency key: retrying the same placeholder can never create a second video. */
    val id: String = UUID.randomUUID().toString(),
    val brief: String,
    val options: CreateOptions,
    val photoCount: Int = 0,
    val state: State = State.Sending,
    val createdAtMillis: Long = System.currentTimeMillis(),
    /** What the card calls it when the request has no description (a presentation: its file name). The [brief] is what is sent; this is only shown. */
    val title: String? = null,
    /** R253 (C3b/C4): how much of the request's photos and videos is up, 0..100, when a request that waits for phone videos knows it (null: the card shows no percent). */
    val uploadPercent: Int? = null,
    /** R253: what is still to send of its phone videos, in bytes (0: unknown or nothing). */
    val bytesLeft: Long = 0L,
    /** R253: the server's estimate at Create for the work after the upload (the quote's `eta.high`), seconds. */
    val etaSeconds: Double? = null,
) {
    val shownTitle: String get() = title?.takeIf { it.isNotBlank() } ?: brief.ifBlank { Txt.s(R.string.lib_new_video) }   // a video made from media alone has no words: "New video"
    sealed interface State {
        data object Sending : State
        /** R205: saved on the phone, about to be sent: a moment ("Sending your request…"). R293: the other reasons for waiting have their own states below, so the card never says only "waiting". */
        data object Waiting : State
        /** R293: phone videos are still being cut, uploaded or prepared before the request can go ("Getting your videos ready, 3 of 12"). */
        data class Preparing(val done: Int, val total: Int) : State
        /**
         * R293: the server answered with a problem and the app tries again by itself. [atMillis] is when (the countdown shows the seconds left); 0 or a time already past: the try is running now
         * ("Trying again…"). Derived from the saved request (`attempts`, `nextAttemptAt`), so it survives a restart.
         */
        data class Retrying(val atMillis: Long) : State
        /** R293: nobody is signed in: the request waits and goes on after the next sign in ("Sign in to continue"). */
        data object SignIn : State
        /** R205: no connection: nothing is lost, it goes on by itself when the connection is back ("Paused: no connection"). */
        data object Paused : State
        /** R249 (spec 3.6): mobile data with a lot still to send: "Waiting for Wi-Fi", with one tap "Use mobile data". Goes on by itself on Wi-Fi. */
        data object WaitingWifi : State
        /** R340: the review said the wallet cannot pay for it: "Needs N credits"; nothing was started and nothing was used. Not a failure. */
        data class NeedsCredits(val needed: Int, val balance: Int) : State
        /** Photos going up before the video is requested. */
        data class Uploading(val done: Int, val total: Int) : State
        /** R253 (spec 3.15): [count] phone videos did not upload: the card offers Try again and "Skip them". */
        data class VideosFailed(val count: Int, val canRetry: Boolean = true,
            /** R293: why, when the app knows (null: not known, the card says only that they did not upload), the server's sentence with the real limit for a single video, and how many things stay in the video when the failed ones are skipped. */
            val why: WaitWhy? = null, val detail: String? = null, val staying: Int = 0) : State
        data class Accepted(val videoId: String) : State
        /** [editable]: the server refused the request itself (a check, the plan, a clip count): sending the same thing again would fail the same way, so the card offers "Edit and send again". */
        data class Failed(val message: String, val editable: Boolean = false) : State
    }

    val acceptedVideoId: String? get() = (state as? State.Accepted)?.videoId
}

sealed interface LibraryEntry {
    val id: String

    data class Pending(val pending: PendingVideo) : LibraryEntry { override val id: String get() = "pending-${pending.id}" }
    data class Video(val video: VideoItem) : LibraryEntry { override val id: String get() = video.id }
}

object LibraryMerge {
    /**
     * Placeholders first (newest first), then the server's list in its own order (newest first).
     * A placeholder disappears the moment the server lists its video, so the row is replaced in place, never duplicated.
     */
    fun entries(pending: List<PendingVideo>, server: List<VideoItem>): List<LibraryEntry> {
        val known = server.map { it.id }.toSet()
        val live = pending.filter { p -> p.acceptedVideoId?.let { it !in known } ?: true }
        return live.sortedByDescending { it.createdAtMillis }.map { LibraryEntry.Pending(it) } + server.map { LibraryEntry.Video(it) }
    }

    /** Placeholders still needed after a refresh (the ones the server has taken over can be forgotten). */
    fun stillPending(pending: List<PendingVideo>, server: List<VideoItem>): List<PendingVideo> {
        val known = server.map { it.id }.toSet()
        return pending.filter { p -> p.acceptedVideoId?.let { it !in known } ?: true }
    }
}

/**
 * The server reports coarse stages, not percentages, so the bar is an honest estimate: each stage owns a slice of the bar and
 * eases toward the end of its slice the longer it takes, but never reaches the next slice until the server says so.
 */
object ProgressEstimator {
    fun slice(stage: VideoStatus.Stage): Pair<Double, Double> = when (stage) {
        VideoStatus.Stage.Starting -> 0.00 to 0.06
        VideoStatus.Stage.Writing -> 0.06 to 0.22
        VideoStatus.Stage.VoiceAndVisuals -> 0.22 to 0.62
        VideoStatus.Stage.Rendering -> 0.62 to 0.97
    }

    /** Typical seconds a stage takes for a video of [minutes] (from QA timings: planning is about fixed, the rest grows with length). */
    fun expectedSeconds(stage: VideoStatus.Stage, minutes: Double): Double = when (stage) {
        VideoStatus.Stage.Starting -> 6.0
        VideoStatus.Stage.Writing -> 18.0
        VideoStatus.Stage.VoiceAndVisuals -> 25 + 18 * minutes
        VideoStatus.Stage.Rendering -> 30 + 35 * minutes
    }

    fun fraction(stage: VideoStatus.Stage, secondsInStage: Double, minutes: Double = CreateOptions.DEFAULT_MINUTES): Double {
        val (lo, hi) = slice(stage)
        val t = maxOf(0.0, secondsInStage) / expectedSeconds(stage, minutes)
        val eased = 1 - exp(-1.6 * t)   // fast at first, slows down, never completes the slice
        return lo + (hi - lo) * minOf(eased, 0.96)
    }

    /** Seconds still expected, from the typical time of each remaining stage (honest and rough). */
    fun secondsLeft(stage: VideoStatus.Stage, secondsInStage: Double, minutes: Double = CreateOptions.DEFAULT_MINUTES): Double {
        val order = VideoStatus.Stage.entries
        val here = order.indexOf(stage)
        val rest = order.drop(here + 1).sumOf { expectedSeconds(it, minutes) }
        return maxOf(0.0, expectedSeconds(stage, minutes) - secondsInStage) + rest
    }

    /**
     * A presentation being read (0 to 8 percent of the bar) and its narration written (8 to 22: the same share the story gets); the usual steps follow.
     * Same easing and the same guarantee: never reaches the next slice before the server says so.
     */
    fun deckSlice(d: VideoStatus.DeckStage): Pair<Double, Double> = if (d == VideoStatus.DeckStage.Reading) 0.00 to 0.08 else 0.08 to 0.22
    private fun deckExpected(d: VideoStatus.DeckStage): Double = if (d == VideoStatus.DeckStage.Reading) 15.0 else 30.0

    fun deckFraction(d: VideoStatus.DeckStage, secondsInStage: Double): Double {
        val (lo, hi) = deckSlice(d)
        val eased = 1 - exp(-1.6 * maxOf(0.0, secondsInStage) / deckExpected(d))
        return lo + (hi - lo) * minOf(eased, 0.96)
    }

    fun deckSecondsLeft(d: VideoStatus.DeckStage, secondsInStage: Double, minutes: Double = CreateOptions.DEFAULT_MINUTES): Double {
        val here = maxOf(0.0, deckExpected(d) - secondsInStage) + (if (d == VideoStatus.DeckStage.Reading) deckExpected(VideoStatus.DeckStage.Writing) else 0.0)
        return here + expectedSeconds(VideoStatus.Stage.VoiceAndVisuals, minutes) + expectedSeconds(VideoStatus.Stage.Rendering, minutes)
    }

    /** "About 2 min left." / "Less than a minute left." */
    fun leftText(stage: VideoStatus.Stage, secondsInStage: Double, minutes: Double = CreateOptions.DEFAULT_MINUTES): String {
        val s = secondsLeft(stage, secondsInStage, minutes)
        return if (s < 60) Txt.s(R.string.lib_left_less_than_minute) else Txt.s(R.string.lib_left_about_minutes, Math.ceil(s / 60).toInt())
    }
}

/** The four named steps of the in-progress card: Script, Voice, Pictures, Final cut, each filled by the overall estimate. */
object MakingSteps {
    val names: List<String> get() = listOf(Txt.s(R.string.lib_step_script), Txt.s(R.string.lib_step_voice), Txt.s(R.string.lib_step_pictures), Txt.s(R.string.lib_step_final_cut))
    private val edges = listOf(0.0, 0.22, 0.42, 0.62, 1.0)

    /** Fill (0..1) of each step for an overall progress [fraction]. */
    fun fills(fraction: Double): List<Float> = (0 until 4).map { i -> (((fraction - edges[i]) / (edges[i + 1] - edges[i])).coerceIn(0.0, 1.0)).toFloat() }

    /** The step being worked on (the first one not full). */
    fun current(fraction: Double): Int = fills(fraction).indexOfFirst { it < 1f }.let { if (it < 0) 3 else it }

    fun deckSentence(d: VideoStatus.DeckStage): String = Txt.s(if (d == VideoStatus.DeckStage.Reading) R.string.lib_sentence_deck_reading else R.string.lib_sentence_deck_writing)

    /** What is happening, in words (no invented scene numbers: the server does not report them). */
    fun sentence(stage: VideoStatus.Stage): String = when (stage) {
        VideoStatus.Stage.Starting -> Txt.s(R.string.lib_sentence_starting)
        VideoStatus.Stage.Writing -> Txt.s(R.string.lib_sentence_writing)
        VideoStatus.Stage.VoiceAndVisuals -> Txt.s(R.string.lib_sentence_voice)
        VideoStatus.Stage.Rendering -> Txt.s(R.string.lib_sentence_rendering)
    }
}

/** "Just now", "5 min ago", "3 h ago", "2 d ago", then a short date in the app language (the system formatter would follow the phone language instead). */
object RelativeTime {
    fun text(thenMillis: Long, nowMillis: Long): String {
        val mins = maxOf(0L, (nowMillis - thenMillis) / 60_000)
        return when {
            mins < 1 -> Txt.s(R.string.lib_ago_now)
            mins < 60 -> Txt.s(R.string.lib_ago_minutes, mins.toInt())
            mins < 60 * 24 -> Txt.s(R.string.lib_ago_hours, (mins / 60).toInt())
            mins < 60 * 24 * 7 -> Txt.s(R.string.lib_ago_days, (mins / (60 * 24)).toInt())
            else -> java.time.format.DateTimeFormatter.ofLocalizedDate(java.time.format.FormatStyle.MEDIUM).withLocale(Txt.locale)
                .format(java.time.Instant.ofEpochMilli(thenMillis).atZone(java.time.ZoneId.systemDefault()))
        }
    }
}
