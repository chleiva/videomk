package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Plans the next run of a request (and the one poll that tells the person it is ready) when the app may not be around: WorkManager on Android, nothing in tests. */
interface LvScheduler {
    /** [expedited]: now, as soon as the system allows (a new request). Otherwise after [delayMillis], with a connection ([unmetered]: Wi-Fi only, for a request that never uses mobile data). */
    fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean, unmetered: Boolean = false)
    fun cancel(id: String)
    /** One poll of a started job after [delayMillis] (about its p90): posts the local notification when it ended. */
    fun scheduleNotify(jobId: String, delayMillis: Long)
    fun cancelNotify(jobId: String)

    object None : LvScheduler {
        override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean, unmetered: Boolean) = Unit
        override fun cancel(id: String) = Unit
        override fun scheduleNotify(jobId: String, delayMillis: Long) = Unit
        override fun cancelNotify(jobId: String) = Unit
    }
}

/** How a run of one request ended. */
sealed interface LvRunResult {
    /** The server took the Start (202, or 200 with `duplicate: true`). */
    data class Started(val jobId: String) : LvRunResult
    /** Nothing to do until something changes: Wi-Fi, the person (a price, credits), or a failure the person must read. */
    data object Waiting : LvRunResult
    /** The next try is planned after [delayMs] (the R205 waits). */
    data class Retry(val delayMs: Long) : LvRunResult
    data object Failed : LvRunResult
    data object SignedOut : LvRunResult
    data object Gone : LvRunResult
    /** Another run of the same request is working. */
    data object Busy : LvRunResult
}

/** The bytes of a request that went up, for the Uploading line. */
data class LvUploadProgress(val sentBytes: Long, val totalBytes: Long) {
    val percent: Int get() = if (totalBytes <= 0) 0 else (sentBytes * 100 / totalBytes).toInt().coerceIn(0, 100)
}

/**
 * The runner of the durable long-video requests (R205 shape, slice C of R228). It takes a saved [LvRequest] from its last state to a started job:
 *  upload every video ([LvUploader]) -> ask the exact price from the uploaded files -> if it is the price the person saw, Start (the same `client_request_id` on every try).
 * The state is saved BEFORE anything else is done at every step, so a kill, a reboot or a lost connection continues from the last one and never starts a job twice.
 *  - a different exact price waits for the person ([LvQueueState.PriceChanged]); a short balance keeps the upload and waits ([LvQueueState.WaitingCredits]);
 *  - waits between tries are the R205 [QueueBackoff] (15 s up to 30 min); a lost connection never fails a request; a server problem fails it only after [MAX_ATTEMPTS];
 *  - one run per request at a time; a second call only reports [LvRunResult.Busy].
 */
class LvQueueRunner(
    private val store: LvRequestStore, private val api: () -> LongVideoApi?, private val uploader: LvUploader,
    private val scheduler: LvScheduler = LvScheduler.None, private val now: () -> Long = System::currentTimeMillis,
    private val metered: () -> Boolean = { false }, private val owner: () -> String? = { null },
    /** Called once when the server accepted a Start (poster adoption, the notification poll). */
    private val onStarted: (LvRequest, LvJob) -> Unit = { _, _ -> },
) {
    private val lock = Any()
    private val running = HashSet<String>()
    private val _requests = MutableStateFlow<List<LvRequest>>(emptyList())
    val requests: StateFlow<List<LvRequest>> = _requests.asStateFlow()
    private val _uploads = MutableStateFlow<Map<String, LvUploadProgress>>(emptyMap())
    val uploads: StateFlow<Map<String, LvUploadProgress>> = _uploads.asStateFlow()

    /** Reads what is saved (this person's requests only). Call once at start; safe again. */
    fun load() {
        val me = owner()
        synchronized(lock) { _requests.value = store.all().filter { it.owner == null || me == null || it.owner == me } }
    }

    fun get(id: String): LvRequest? = _requests.value.firstOrNull { it.id == id }

    private fun put(r: LvRequest) {
        synchronized(lock) {
            store.save(r)
            _requests.value = if (_requests.value.any { it.id == r.id }) _requests.value.map { if (it.id == r.id) r else it } else (_requests.value + r).sortedBy { it.createdAt }
        }
    }

    private fun update(id: String, f: (LvRequest) -> LvRequest): LvRequest? = synchronized(lock) { get(id)?.let { f(it) }?.also { put(it) } }

    private fun apply(id: String, e: LvQueueEvent): LvRequest? = update(id) { LvQueueMachine.next(it, e) }

    /** The Create tap: the request is on the phone before anything is sent; the first run is planned at once. */
    fun enqueue(r: LvRequest) {
        put(r)
        scheduler.schedule(r.id, 0, expedited = true, fromWorker = false, unmetered = r.wifiOnly)
    }

    /** The app opened, or the connection is back: every request that was going carries on; one that waited for credits tries Start again (the person may have topped up). */
    fun resumeAll(): List<String> {
        val ids = ArrayList<String>()
        for (r in _requests.value) {
            if (r.state == LvQueueState.WaitingCredits) apply(r.id, LvQueueEvent.CreditsAdded)
            val cur = get(r.id) ?: continue
            if (LvQueueMachine.active(cur) && cur.state != LvQueueState.PriceChanged) ids += cur.id
        }
        return ids
    }

    // ---- the person's choices

    /** "Continue" on a changed price. The caller runs the request again ([LvHub] does). */
    fun acceptPrice(id: String) { apply(id, LvQueueEvent.PriceAccepted) }

    /** "Stop" before the job started (during the upload, or on a changed price): nothing was charged; the request goes. */
    fun stop(id: String) { scheduler.cancel(id); synchronized(lock) { store.delete(id); _requests.value = _requests.value.filterNot { it.id == id }; _uploads.value = _uploads.value - id } }

    /** The person topped up: Start is tried again with the upload that was kept. */
    fun creditsAdded(id: String) { apply(id, LvQueueEvent.CreditsAdded) }
    fun retryStart(id: String) { apply(id, LvQueueEvent.RetryStart) }
    fun uploadAgain(id: String) { apply(id, LvQueueEvent.UploadAgain) }
    fun retrim(id: String, videoId: String, trim: LvTrim?, shownCredits: Int?) { apply(id, LvQueueEvent.Retrimmed(videoId, trim, shownCredits)) }

    /**
     * "Try again" of an unknown failure: a NEW Start with a NEW `client_request_id` for the uploads the failed job used (the failed job was refunded). The old request goes once the new one is saved.
     * Null when the request is not here any more.
     */
    fun tryAgain(oldId: String, newId: String = LvStartRequest.newClientRequestId()): LvRequest? {
        val old = get(oldId) ?: return null
        if (!old.allUploaded) return null
        val fresh = old.copy(id = newId, createdAt = now(), state = LvQueueState.Starting, jobId = null, newCredits = null, failureCode = null, failureMessage = null, failureUntilMs = null, attempts = 0, nextAttemptAt = 0L)
        put(fresh)
        synchronized(lock) { store.delete(oldId); _requests.value = _requests.value.filterNot { it.id == oldId } }
        return fresh
    }

    /** The job is over (or the person read its failure): the saved request goes. */
    fun complete(id: String) { scheduler.cancel(id); synchronized(lock) { store.delete(id); _requests.value = _requests.value.filterNot { it.id == id }; _uploads.value = _uploads.value - id } }

    /** Everything goes (account deletion, sign-out). */
    fun clearAll() { for (r in _requests.value) { scheduler.cancel(r.id); r.jobId?.let { scheduler.cancelNotify(it) }; store.delete(r.id) }; synchronized(lock) { _requests.value = emptyList(); _uploads.value = emptyMap() } }

    // ---- the work

    /** Runs one request as far as it can go. [force]: ignore the planned wait (the connection came back, the person tapped). Safe to call at any time. */
    suspend fun run(id: String, viaWorker: Boolean = false, force: Boolean = false): LvRunResult {
        synchronized(lock) { if (!running.add(id)) return LvRunResult.Busy }
        try {
            val first = get(id) ?: return LvRunResult.Gone
            if (!force && first.nextAttemptAt > now() && LvQueueMachine.active(first)) return LvRunResult.Retry(first.nextAttemptAt - now())
            while (true) {
                val r = get(id) ?: return LvRunResult.Gone
                val result: LvRunResult? = when (r.state) {
                    LvQueueState.Uploading -> uploadStep(r)
                    LvQueueState.WaitingWifi -> if (metered()) LvRunResult.Waiting else { apply(id, LvQueueEvent.WifiBack); null }
                    LvQueueState.Quoting -> quoteStep(r)
                    LvQueueState.Starting -> startStep(r)
                    LvQueueState.PriceChanged, LvQueueState.WaitingCredits -> LvRunResult.Waiting
                    LvQueueState.Started -> LvRunResult.Started(r.jobId.orEmpty())
                    LvQueueState.Failed -> LvRunResult.Failed
                }
                if (result != null) return plan(id, result, viaWorker)
            }
        } finally { synchronized(lock) { running.remove(id) } }
    }

    /** What happens after a run: a retry is planned (the app may be gone), a Wi-Fi wait is planned for Wi-Fi. */
    private fun plan(id: String, r: LvRunResult, viaWorker: Boolean): LvRunResult {
        when (r) {
            is LvRunResult.Retry -> scheduler.schedule(id, r.delayMs, false, viaWorker, unmetered = get(id)?.wifiOnly == true)
            LvRunResult.Waiting -> if (get(id)?.state == LvQueueState.WaitingWifi) scheduler.schedule(id, 0, false, viaWorker, unmetered = true)
            else -> Unit
        }
        return r
    }

    private suspend fun uploadStep(r: LvRequest): LvRunResult? {
        val v = r.videos.firstOrNull { !it.uploaded } ?: run { apply(r.id, LvQueueEvent.Restarted); return advanceAfterUploads(r.id) }
        val total = r.videos.sumOf { it.sizeBytes ?: 0L }.takeIf { it > 0 } ?: v.sizeBytes ?: 0L
        val doneBefore = r.videos.filter { it.uploaded }.sumOf { it.sizeBytes ?: 0L }
        publishProgress(r.id, doneBefore + v.sent, total)
        val outcome = try {
            uploader.upload(r.wifiOnly, v, save = { nv -> update(r.id) { cur -> cur.copy(videos = cur.videos.map { x -> if (x.id == nv.id) nv else x }) } }, progress = { sent -> publishProgress(r.id, doneBefore + sent, total) })
        } catch (e: CancellationException) { throw e }
        return when (outcome) {
            is LvUploadOutcome.Done -> { apply(r.id, LvQueueEvent.VideoUploaded(v.id, outcome.uploadId)); update(r.id) { it.copy(attempts = 0, nextAttemptAt = 0L) }; null }
            LvUploadOutcome.WaitingWifi -> { apply(r.id, LvQueueEvent.WifiLost); LvRunResult.Waiting }
            LvUploadOutcome.Again -> null
            LvUploadOutcome.FileGone -> fail(r.id, "file_gone", null)
            is LvUploadOutcome.Failed -> onError(r.id, outcome.error)
        }
    }

    private fun advanceAfterUploads(id: String): LvRunResult? { update(id) { if (it.allUploaded && it.state == LvQueueState.Uploading) it.copy(state = LvQueueState.Quoting) else it }; return null }

    private suspend fun quoteStep(r: LvRequest): LvRunResult? {
        val a = api() ?: return retryLater(r.id, network = true)
        val q = try { a.quoteUploaded(r.videos.map { LvQuoteUpload(it.uploadId.orEmpty(), it.trim, it.libraryId) }, r.targetSeconds) } catch (e: CancellationException) { throw e } catch (e: Exception) { return onError(r.id, LvError.of(e)) }
        apply(r.id, LvQueueEvent.Quoted(q.credits, q.ok))
        update(r.id) { it.copy(attempts = 0, nextAttemptAt = 0L) }
        return when (get(r.id)?.state) { LvQueueState.PriceChanged -> LvRunResult.Waiting; LvQueueState.Failed -> LvRunResult.Failed; else -> null }
    }

    private suspend fun startStep(r: LvRequest): LvRunResult? {
        val a = api() ?: return retryLater(r.id, network = true)
        val job = try { a.start(r.startRequest()) } catch (e: CancellationException) { throw e } catch (e: Exception) {
            val err = LvError.of(e)
            if (err == LvError.SignIn) return LvRunResult.SignedOut
            val after = apply(r.id, LvQueueEvent.StartRefused(err)) ?: return LvRunResult.Gone
            return when {
                after.state == LvQueueState.WaitingCredits -> LvRunResult.Waiting
                after.state == LvQueueState.Failed -> { if (err is LvError.DailyLimit) update(r.id) { it.copy(failureUntilMs = err.resetsInSeconds?.let { s -> now() + s * 1000L }) }; LvRunResult.Failed }
                else -> retryLater(r.id, network = err is LvError.Network, serverTries = true)   // transient: the same id is tried again
            }
        }
        // the person stopped while the Start was in flight: the request is gone, so the job that was just created is stopped (all its credits come back)
        val accepted = apply(r.id, LvQueueEvent.StartAccepted(job.id)) ?: run { runCatching { a.cancel(job.id, false) }; return LvRunResult.Gone }
        update(r.id) { it.copy(attempts = 0, nextAttemptAt = 0L) }
        runCatching { onStarted(accepted, job) }
        return LvRunResult.Started(job.id)
    }

    /** An error of the upload or the quote. */
    private fun onError(id: String, err: LvError): LvRunResult = when {
        err == LvError.SignIn -> LvRunResult.SignedOut
        err is LvError.Network -> retryLater(id, network = true)
        err.transient -> retryLater(id, network = false, serverTries = true)
        else -> fail(id, LvQueueMachine.codeOf(err), err.message, err)
    }

    private fun retryLater(id: String, network: Boolean, serverTries: Boolean = false): LvRunResult {
        val cur = get(id) ?: return LvRunResult.Gone
        val attempts = cur.attempts + 1
        // a lost connection never fails a request; a server that keeps failing does, after a long while, with Try again
        if (!network && attempts > MAX_ATTEMPTS) return fail(id, "server", null)
        val delay = QueueBackoff.delayMillis(attempts)
        update(id) { it.copy(attempts = attempts, nextAttemptAt = now() + delay) }
        return LvRunResult.Retry(delay)
    }

    private fun fail(id: String, code: String, message: String?, err: LvError? = null): LvRunResult {
        update(id) { it.copy(state = LvQueueState.Failed, failureCode = code, failureMessage = message, failureUntilMs = (err as? LvError.DailyLimit)?.resetsInSeconds?.let { s -> now() + s * 1000L }) }
        return LvRunResult.Failed
    }

    private fun publishProgress(id: String, sent: Long, total: Long) { _uploads.value = _uploads.value + (id to LvUploadProgress(sent.coerceAtMost(total.coerceAtLeast(sent)), total)) }

    companion object {
        /** Server problems in a row (of Start, the quote or the upload) before a request stops with "Try again"; about 3 hours at the R205 waits. */
        const val MAX_ATTEMPTS = 12
    }
}

/** The one poll that tells the person it is ready while the app is closed (Firebase is not set up): when it runs and what it decides. Pure. */
object LvNotifyPlan {
    const val RETRY_MS = 5 * 60_000L
    const val MAX_TRIES = 12
    /** The first poll is at about the job's p90 (nine in ten are ready by then); at least a minute. */
    fun firstDelayMs(job: LvJob): Long = maxOf(60_000L, (job.etaP90 ?: job.etaP50?.times(1.5)?.toInt() ?: 600) * 1000L)

    enum class Kind { Ready, Failed }
    sealed interface Decision {
        data object Nothing_ : Decision
        data class Retry(val afterMs: Long) : Decision
        data class Post(val kind: Kind) : Decision
        /** Ended, but the person must not be told: notifications off, or the app is on screen (it shows the result itself). */
        data object Silent : Decision
    }

    /**
     * [job] is the answer of one poll, or null when it failed with [error]. [attempt] counts runs of this work (1 for the first).
     * Terminal: done or degraded is Ready, failed is Failed, cancelled says nothing (the person did it). Running: look again in 5 minutes, up to 12 times. A sign-in end or a missing job stops.
     */
    fun decide(job: LvJob?, error: LvError?, wanted: Boolean, permitted: Boolean, appVisible: Boolean, attempt: Int): Decision {
        if (job == null) return when {
            error == LvError.SignIn || error is LvError.NotFound -> Decision.Nothing_
            attempt >= MAX_TRIES -> Decision.Nothing_
            else -> Decision.Retry(RETRY_MS)
        }
        if (!job.terminal) return if (attempt >= MAX_TRIES) Decision.Nothing_ else Decision.Retry(RETRY_MS)
        if (job.status == "cancelled") return Decision.Nothing_
        if (!wanted || !permitted || appVisible) return Decision.Silent
        return Decision.Post(if (job.status == "failed") Kind.Failed else Kind.Ready)
    }
}
