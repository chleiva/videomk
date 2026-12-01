package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.flow.first

/*
 * R253 (C3b): videos no longer block Create. A request can be saved while phone videos are still being cut, uploaded or prepared: each of them is a [MediaWait] of the request. The request waits on the
 * device (as it does for photos): the runner asks a [MediaSource] what became of every wait, moves the ones that are ready into the request (a whole video as a `library_media` id, a short clip as a
 * `video_assets` id) and sends Create when none is left. Pure Kotlin: every rule here runs in JVM tests.
 */

/** One phone video the request is waiting for. [id] is the id the draft knew it by (the clip controller's entry, or the whole-video queue's item). */
data class MediaWait(val kind: Kind, val id: String, val seconds: Double? = null, val sound: Boolean = false, val bytes: Long = 0L) {
    enum class Kind { Whole, Clip }
}

/** R293: why a phone video did not upload, in the app's own terms (the words are in [QueueWords.whyLine]). */
enum class WaitWhy { Connection, Sending, FileGone, TooBig, TooLong, Plan, Paused, Daily, Refused, Unsupported, Storage, Prepare, Closed, TooMany }

/** What became of a [MediaWait]. */
sealed interface WaitState {
    /** Done: [serverId] is the library item (whole) or the clip (short) the request sends. */
    data class Ready(val serverId: String) : WaitState
    /** On its way: [percent] 0..100, [bytesLeft] what is still to send. */
    data class Busy(val percent: Int, val bytesLeft: Long = 0L) : WaitState
    /** Held by the network rule: [wifi] true = waiting for Wi-Fi (the one tap "Use mobile data" lifts it), false = waiting for a connection. */
    data class Held(val wifi: Boolean, val bytesLeft: Long = 0L) : WaitState
    /** R294: it failed in a way a retry can fix and the app tries again by itself at [atMillis] (a time already past: the try is starting): not a failure the person has to act on. */
    data class Backoff(val atMillis: Long, val percent: Int = 0, val bytesLeft: Long = 0L) : WaitState
    /** It did not make it. [canRetry]: Try again can help. R293: [why] is the reason when the app knows it (null: it does not) and [detail] the server's own sentence with the real limit, when it wrote one. */
    data class Failed(val canRetry: Boolean, val why: WaitWhy? = null, val detail: String? = null) : WaitState
    /** Nobody knows it any more (the app was killed while a short clip was being cut): the person can only skip it. */
    data object Lost : WaitState
}

/** The device side of the waits: the clip pipeline and the whole-video queue, both in the app scope. */
interface MediaSource {
    fun state(w: MediaWait): WaitState
    /** Try again on a wait that failed. */
    fun retry(w: MediaWait) {}
    /** R294: "Try now" on a wait that is waiting for its next automatic try: the wait is skipped. */
    fun tryNow(w: MediaWait) {}
    /** The request has taken this wait's result: what the device kept for it can go (the uploaded copy stays: the video uses it). */
    fun release(w: MediaWait) {}
    /** The request was removed or the person skipped this video: it stops uploading and everything kept for it goes (a transient copy on the server too). */
    fun cancel(w: MediaWait) {}
    /** "Use mobile data": what is held for Wi-Fi goes now. */
    fun useMobileData() {}
    /** Bumps whenever any wait may have changed (the app kicks the runner). */
    val changes: kotlinx.coroutines.flow.Flow<Unit> get() = kotlinx.coroutines.flow.emptyFlow()
}

/** What a request that waits for videos looks like, from the states of its waits. */
data class WaitView(val total: Int, val ready: Int, val busy: Int, val heldWifi: Int, val heldOffline: Int, val failed: Int, val lost: Int, val percent: Int, val bytesLeft: Long, val retryable: Int = 0,
    /** R294: waits that are waiting for their next automatic try, and when the first is due (0: none). */
    val backoff: Int = 0, val retryAt: Long = 0L,
    /** R293: the one reason every failed video shares (null when the reasons differ or one is not known) and, for a single failed video, the server's own sentence with the real limit. */
    val why: WaitWhy? = null, val detail: String? = null) {
    val finished: Boolean get() = ready == total
    val unfinished: Int get() = total - ready
    /** Something went wrong and only the person can decide (Try again / Skip them). */
    val blocked: Boolean get() = failed + lost > 0 && busy + heldWifi + heldOffline + backoff == 0
    val countFailed: Int get() = failed + lost
}

object MediaWaits {
    fun view(waits: List<MediaWait>, source: MediaSource?): WaitView {
        var ready = 0; var busy = 0; var wifi = 0; var off = 0; var failed = 0; var lost = 0; var left = 0L; var pct = 0; var retryable = 0; var backoff = 0; var retryAt = 0L
        val whys = ArrayList<WaitWhy?>(); val details = ArrayList<String?>()
        for (w in waits) when (val s = source?.state(w) ?: WaitState.Lost) {
            is WaitState.Ready -> { ready++; pct += 100 }
            is WaitState.Busy -> { busy++; left += s.bytesLeft; pct += s.percent.coerceIn(0, 100) }
            is WaitState.Backoff -> { backoff++; left += s.bytesLeft; pct += s.percent.coerceIn(0, 100); if (retryAt == 0L || s.atMillis < retryAt) retryAt = s.atMillis }
            is WaitState.Held -> { if (s.wifi) wifi++ else off++; left += s.bytesLeft }
            is WaitState.Failed -> { failed++; if (s.canRetry) retryable++; whys += s.why; details += s.detail }
            WaitState.Lost -> { lost++; whys += WaitWhy.Closed; details += null }   // nobody knows it any more: the app was closed while it was being prepared
        }
        val n = waits.size
        val common = whys.distinct().singleOrNull()
        return WaitView(n, ready, busy, wifi, off, failed, lost, if (n == 0) 100 else pct / n, left, retryable, backoff, retryAt, why = common, detail = if (whys.size == 1) details.single() else null)
    }

    /** The request with every wait that is ready moved in: a whole video is a library id (with `{start 0, sound}`), a short clip a clip id. [source] is told ([MediaSource.release]) after the caller saved. */
    fun take(job: QueuedCreate, source: MediaSource?): Pair<QueuedCreate, List<MediaWait>> {
        if (job.waits.isEmpty() || source == null) return job to emptyList()
        var j = job
        val taken = ArrayList<MediaWait>()
        for (w in job.waits) {
            val s = source.state(w) as? WaitState.Ready ?: continue
            j = when (w.kind) {
                MediaWait.Kind.Whole -> j.copy(library = if (s.serverId in j.library) j.library else j.library + s.serverId, choices = j.choices + (s.serverId to LibraryChoice(0.0, w.sound)))
                MediaWait.Kind.Clip -> j.copy(clips = if (s.serverId in j.clips) j.clips else j.clips + s.serverId)
            }
            j = j.copy(waits = j.waits.filterNot { it == w })
            taken += w
        }
        return j to taken
    }
}

/** The card of a request that waits for videos: from the saved request and what the device says about its videos right now. */
fun QueuedCreate.toPending(source: MediaSource?, signedIn: Boolean = true): PendingVideo {
    val base = toPending(signedIn)
    if (waits.isEmpty() || status == QueueStatus.Accepted || status == QueueStatus.Failed || base.state == PendingVideo.State.SignIn) return base
    val v = MediaWaits.view(waits, source)
    val total = (files.size + maxOf(phoneVideos, waits.size)).coerceAtLeast(1)
    val doneVideos = (maxOf(phoneVideos, waits.size) - v.unfinished).coerceAtLeast(0)
    val done = filesDone + doneVideos
    val percent = ((filesDone * 100 + doneVideos * 100 + v.percent * v.total) / total).coerceIn(0, 100)
    val state = when {
        v.heldWifi > 0 && v.busy == 0 -> PendingVideo.State.WaitingWifi
        // R293: the reason (when known) and how many things stay in the video if the failed ones are skipped: photos, library items, clips and videos still waiting that did not fail
        v.blocked -> PendingVideo.State.VideosFailed(v.countFailed, canRetry = v.retryable > 0, why = v.why, detail = v.detail, staying = files.size + library.size + clips.size + (waits.size - v.countFailed))
        v.heldOffline > 0 && v.busy == 0 -> PendingVideo.State.Paused
        v.backoff > 0 && v.busy == 0 -> PendingVideo.State.Retrying(v.retryAt)   // R294: "A problem on our side. Trying again in 30 seconds", with Try now
        else -> PendingVideo.State.Uploading(done, total)
    }
    return base.copy(state = state, uploadPercent = percent, bytesLeft = v.bytesLeft, etaSeconds = etaSeconds, photoCount = files.size)
}

/** How the two device pipelines read as [WaitState]s (pure). */
object WaitMapping {
    /** The problems whose server sentence names the real limit ("This video is 12.4 GB. The most we can add is 20 GB."): shown as it is for a single failed video. */
    private val LIMIT_TEXT = setOf(RawProblem.TooBig, RawProblem.TooLong, RawProblem.Plan, RawProblem.Daily)

    fun whyOf(p: VideoProblem): WaitWhy? = when (p) {
        VideoProblem.TooLarge -> WaitWhy.TooBig
        VideoProblem.CutFailed, VideoProblem.PrepFailed, VideoProblem.Stalled -> WaitWhy.Prepare
        VideoProblem.BadFile -> WaitWhy.Unsupported
        VideoProblem.Rejected -> WaitWhy.Refused
        VideoProblem.DailyLimit -> WaitWhy.Daily
        VideoProblem.Paused -> WaitWhy.Paused
        VideoProblem.Plan -> WaitWhy.Plan
        VideoProblem.Offline -> WaitWhy.Connection
        VideoProblem.Other -> null
    }

    fun whyOf(p: RawProblem): WaitWhy? = when (p) {
        RawProblem.Unsupported -> WaitWhy.Unsupported
        RawProblem.TooBig -> WaitWhy.TooBig
        RawProblem.TooLong -> WaitWhy.TooLong
        RawProblem.Full, RawProblem.Rejected -> WaitWhy.Refused
        RawProblem.StorageFull -> WaitWhy.Storage
        RawProblem.Plan -> WaitWhy.Plan
        RawProblem.Paused -> WaitWhy.Paused
        RawProblem.Daily -> WaitWhy.Daily
        RawProblem.Offline -> WaitWhy.Connection
        RawProblem.Upload -> WaitWhy.Sending
        RawProblem.Server -> WaitWhy.Prepare
        RawProblem.FileGone -> WaitWhy.FileGone
        RawProblem.TransientFull -> WaitWhy.TooMany
        RawProblem.Other -> null
    }

    fun ofClip(e: ClipEntry?): WaitState {
        e ?: return WaitState.Lost
        if (e.retryAt > 0 && e.phase !is ClipPhase.Ready && e.phase !is ClipPhase.Failed) return WaitState.Backoff(e.retryAt)   // R294: waiting for its next automatic try
        return when (val ph = e.phase) {
            is ClipPhase.Ready -> e.serverId?.let { WaitState.Ready(it) } ?: WaitState.Busy(99)
            is ClipPhase.Failed -> WaitState.Failed(ph.failure.problem.retry, whyOf(ph.failure.problem), ph.failure.serverMessage?.takeIf { ph.failure.problem == VideoProblem.Plan && it.isNotBlank() })
            is ClipPhase.Held -> WaitState.Held(ph.wifi)
            is ClipPhase.Uploading -> WaitState.Busy(CreateAttach.clipPercent(ph), (ph.total - ph.sent).coerceAtLeast(0))
            else -> WaitState.Busy(CreateAttach.clipPercent(ph))
        }
    }

    /** A whole phone video in the transient queue: ready (also a duplicate of a My media video), held for Wi-Fi or for a connection, on its way with its real share, or failed. */
    fun ofRaw(i: RawItem?): WaitState {
        i ?: return WaitState.Lost
        val left = (i.size - i.sent).coerceAtLeast(0)
        return when (i.phase) {
            RawPhase.Ready, RawPhase.Duplicate -> (i.libId ?: i.serverId)?.let { WaitState.Ready(it) } ?: WaitState.Failed(false)
            RawPhase.Failed -> when (val f = i.failure) { null -> WaitState.Failed(true); else -> if (f.problem == RawProblem.Offline) WaitState.Held(false, left) else WaitState.Failed(f.problem.retry, whyOf(f.problem), f.serverText?.takeIf { f.problem in LIMIT_TEXT }) }
            RawPhase.Processing -> WaitState.Busy(99)
            RawPhase.Uploading -> WaitState.Busy(i.percent, left)
            RawPhase.Waiting -> if (i.held) WaitState.Held(true, left) else if (i.retryAt > 0) WaitState.Backoff(i.retryAt, i.percent, left) else WaitState.Busy(i.percent, left)
        }
    }
}

/** The device side for the app: the clip pipeline and the whole-video queue (both app scoped). */
class AppMediaSource(
    private val clips: ClipController, private val raw: () -> RawVideoQueue?, private val startRaw: () -> Unit = {}, private val mobile: () -> Unit = {},
    override val changes: kotlinx.coroutines.flow.Flow<Unit> = kotlinx.coroutines.flow.emptyFlow(),
) : MediaSource {
    override fun state(w: MediaWait): WaitState = when (w.kind) {
        MediaWait.Kind.Clip -> WaitMapping.ofClip(clips.stateOf(w.id))
        MediaWait.Kind.Whole -> WaitMapping.ofRaw(raw()?.items?.value?.firstOrNull { it.id == w.id })
    }

    override fun useMobileData() = mobile()

    override fun retry(w: MediaWait) {
        when (w.kind) {
            MediaWait.Kind.Clip -> {
                val stalled = (clips.stateOf(w.id)?.phase as? ClipPhase.Failed)?.failure?.problem == VideoProblem.Stalled
                if (stalled) clips.keepWaiting(w.id) else clips.retry(w.id)
            }
            MediaWait.Kind.Whole -> { raw()?.retry(w.id); startRaw() }
        }
    }

    override fun tryNow(w: MediaWait) {
        when (w.kind) { MediaWait.Kind.Clip -> clips.tryNow(w.id); MediaWait.Kind.Whole -> { raw()?.tryNow(w.id); startRaw() } }
    }

    override fun release(w: MediaWait) {
        when (w.kind) { MediaWait.Kind.Clip -> clips.forget(w.id); MediaWait.Kind.Whole -> raw()?.acknowledge(listOf(w.id)) }
    }

    override fun cancel(w: MediaWait) {
        when (w.kind) { MediaWait.Kind.Clip -> clips.remove(w.id); MediaWait.Kind.Whole -> raw()?.remove(w.id) }
    }
}

/**
 * R315: a recording that is attached is never left out of the video because Create was tapped early, and the request check is never told "nothing attached" about it.
 *  - a phone video that is still uploading or being prepared goes with the request as a [MediaWait] (R253: the saved request waits on the device and sends Create when the video is ready);
 *  - a phone video picked a moment ago that is still being READ (its length decides between the whole upload and the clip path; it is not a tile yet, see [Arrivals]) holds Create until it is one;
 *  - both are counted for the request check as `videos_pending`.
 * Pure: every rule here runs in JVM tests.
 */
object CreateHold {
    /** The most `videos_pending` the server takes (it reads a larger number as none, so it is capped here). */
    const val MAX_PENDING = 100
    /** The longest Create waits for picked videos to be read (a moment each) before the form comes back as it was, with one calm line. Only a file that never answers gets this far. */
    const val ARRIVAL_WAIT_MILLIS = 30_000L

    /**
     * Attached and still on its way: uploading, being prepared, held by the network rule, waiting for its next automatic try, or failed in a way "Try again" can fix (it goes with the request as a wait).
     * Not: ready (it has an id and is sent as one), failed for good, or lost.
     */
    fun pending(s: WaitState): Boolean = when (s) {
        is WaitState.Busy, is WaitState.Held, is WaitState.Backoff -> true
        is WaitState.Failed -> s.canRetry
        is WaitState.Ready, WaitState.Lost -> false
    }

    /** `videos_pending` of the request check: the phone videos of the draft that have no id to send yet ([states]: every whole video and every clip that is not sent by id) and the picks still being read. */
    fun videosPending(states: List<WaitState>, arriving: Int = 0): Int = (states.count { pending(it) } + arriving.coerceAtLeast(0)).coerceIn(0, MAX_PENDING)

    /** Create was tapped: it holds (the form locked, "Checking your request", Cancel works) while a picked video is still being read, and goes on by itself when it is a tile. */
    fun holds(arriving: Int): Boolean = arriving > 0

    /** How a hold ends. */
    enum class After {
        /** The request check, then the send. */
        Check,
        /** No check on this server or for this request: the send. */
        Send,
        /** With the videos that arrived the draft is over the total of one video: the form comes back with that line. Nothing was sent. */
        OverTotal,
        /** A video never finished being read: the form comes back as it was with one calm line. Nothing was sent, nothing was left out. */
        Restore,
    }

    fun after(settled: Boolean, overTotal: Boolean, willCheck: Boolean): After = when {
        !settled -> After.Restore
        overTotal -> After.OverTotal
        willCheck -> After.Check
        else -> After.Send
    }
}

/**
 * R315: the phone videos that were picked and are still being read: not a tile of the draft yet, so nothing else knows them. Before this, a Create tapped in that moment went out without them and the
 * videos turned up in the NEXT draft. Counted from the pick to the moment each is a tile (or could not be read at all).
 */
class Arrivals {
    private val count = kotlinx.coroutines.flow.MutableStateFlow(0)
    val pending: Int get() = count.value

    /** [n] videos were picked: their reading starts. */
    fun begin(n: Int) { if (n > 0) count.value += n }
    /** The reading of [n] videos ended (always, also when it failed): each is a tile now, or was skipped. */
    fun end(n: Int) { if (n > 0) count.value = (count.value - n).coerceAtLeast(0) }

    /** Waits until nothing is being read. False when that took longer than [timeoutMillis]. */
    suspend fun settle(timeoutMillis: Long): Boolean = pending == 0 || kotlinx.coroutines.withTimeoutOrNull(timeoutMillis) { count.first { it == 0 } } != null
}

/** R253 (C4): the server's estimate for the work after the upload, kept per video so the card can say "About 12 min left" from it (never invented: no estimate, no line). */
interface EtaStore {
    fun put(videoId: String, seconds: Double, sinceMillis: Long)
    fun all(): Map<String, Pair<Double, Long>>
}

class MemoryEtaStore : EtaStore {
    private val m = LinkedHashMap<String, Pair<Double, Long>>()
    @Synchronized override fun put(videoId: String, seconds: Double, sinceMillis: Long) { m[videoId] = seconds to sinceMillis; while (m.size > 30) m.remove(m.keys.first()) }
    @Synchronized override fun all(): Map<String, Pair<Double, Long>> = LinkedHashMap(m)
}

/** The time line of a running video's card, from the server's own estimate at Create (pure). */
object EtaLine {
    sealed interface Left {
        data class Minutes(val text: String) : Left
        /** The estimate is spent and the video is still being made. */
        data object Overrun : Left
    }

    /** [eta] and [sinceMillis] from [EtaStore]; null when the server gave no estimate (nothing is shown). Rounded like Create's line: whole minutes under 10, the next 5 minutes up to an hour, the next 15 minutes after. */
    fun left(eta: Pair<Double, Long>?, nowMillis: Long): Left? {
        eta ?: return null
        val remaining = eta.first - (nowMillis - eta.second) / 1000.0
        if (remaining <= 0.0) return Left.Overrun
        if (remaining < 180.0) return Left.Minutes(Txt.s(R.string.cx_eta_min, Math.ceil(remaining / 60.0).toInt().coerceAtLeast(1)))
        return Left.Minutes(CreateAttach.estimateValue(CreateAttach.estimate(remaining) ?: CreateAttach.Estimate.Minutes(3)))
    }

    /**
     * R263: the time line of a video being made. The server's own `eta.line` wins and is shown AS IT IS (already in the app's language; no clock on the phone changes it between polls, so
     * the same answer is the same text and a screen reader has nothing new to say). When the server sent no `eta` (an older server, or a row without it) the quote's estimate kept at Create counts down as before.
     */
    fun timeLeft(server: ServerEta?, local: Pair<Double, Long>?, nowMillis: Long): String? =
        serverLine(server) ?: left(local, nowMillis)?.let { text(it) }

    /** The server's line as received; a stalled or late answer without words gets the calm "Taking longer than usual". Null when there is nothing to say. */
    fun serverLine(eta: ServerEta?): String? = eta?.let { it.line ?: if (it.stalled || it.late) Txt.s(R.string.eta_stalled) else null }

    fun text(l: Left): String = when (l) { is Left.Minutes -> Txt.s(R.string.cx_eta_left, l.text); Left.Overrun -> Txt.s(R.string.cx_eta_overrun) }
}
