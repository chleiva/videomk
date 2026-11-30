package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject

/** Fetches a signed result document (the JSON of `result.videos[].result_url`) as text; null when it could not be had (an expired link, no connection). */
fun interface LvDocFetcher { suspend fun fetch(url: String): String? }

/** Where the posters taken on the phone live: a poster is adopted by the job id when the Start was accepted. */
interface LvPosters {
    fun forJob(jobId: String): String?
    fun adopt(path: String?, jobId: String)

    object None : LvPosters { override fun forJob(jobId: String): String? = null; override fun adopt(path: String?, jobId: String) = Unit }
}

/** What the result screen holds per job: the document of each video once read ([LvResultDoc] null: it could not be read, the video still plays). */
data class LvResults(val docs: Map<String, LvResultDoc?> = emptyMap(), val loading: Boolean = false)

/** Everything the screens read. [polled] holds the latest job answer of every job this phone follows; [pollProblem] the "Reconnecting…" state of a job. */
data class LvHubState(
    val cards: List<LvCard> = emptyList(), val list: LvListState = LvListState(),
    val polled: Map<String, LvJob> = emptyMap(), val polledAt: Map<String, Long> = emptyMap(), val pollProblem: Map<String, LvPollState> = emptyMap(),
    val results: Map<String, LvResults> = emptyMap(),
    /** Counts every job seen to end while the app was open (the haptic and the announcement fire once per count). [lastEnded] is that job. */
    val ended: Int = 0, val lastEnded: LvJob? = null,
    /** request id -> job id, kept after the request is let go, so a screen opened with the request id stays on its summary when the job ends. */
    val aliases: Map<String, String> = emptyMap(),
) {
    /** The card a screen asked for by a request id or a job id (an open screen keeps working after the request became a job). */
    fun find(key: String): LvCard? = cards.firstOrNull { it.matches(key) } ?: aliases[key]?.let { j -> cards.firstOrNull { it.matches(j) } }
}

/**
 * The one object behind the long-video screens (slice C of R228): it follows what the runner holds and what the server says, polls only while the app is on screen (the slice A poller), reads the
 * list (paginated), reads the result documents, and carries the person's choices (stop, continue, try again). Time is the coroutine's own, so every rule is tested on a virtual clock.
 */
class LvHub(
    private val scope: CoroutineScope, private val api: () -> LongVideoApi?, val runner: LvQueueRunner,
    private val now: () -> Long = System::currentTimeMillis, private val docs: LvDocFetcher = LvDocFetcher { null },
    private val posters: LvPosters = LvPosters.None, private val scheduler: LvScheduler = LvScheduler.None,
    private val speed: () -> Double? = { null }, var canTrim: () -> Boolean = { false }, private val random01: () -> Double = { Math.random() },
    /** Runs a request now: in the app the system's work (so a killed app never leaves it standing); in tests the runner itself. */
    private val kick: ((String) -> Unit)? = null,
) {
    private fun go(id: String) { val k = kick; if (k != null) k(id) else scope.launch { runner.run(id, force = true) } }
    private val feed = LvFeed(speed)
    private val loader = LvListLoader(api)
    private val _state = MutableStateFlow(LvHubState())
    val state: StateFlow<LvHubState> = _state.asStateFlow()
    private val pollers = java.util.concurrent.ConcurrentHashMap<String, Pair<Job, LvPoller>>()
    private val ending: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()
    @Volatile private var foreground = true
    private var listLoop: Job? = null
    private var started = false

    /** Reads what is saved and carries every request on; call once when the signed-in app opens. */
    fun start() {
        if (started) { onForeground(); return }
        started = true
        runner.load()
        scope.launch { runner.requests.collect { rebuild(); ensurePollers() } }
        scope.launch { runner.uploads.collect { rebuild() } }
        for (id in runner.resumeAll()) go(id)
    }

    /** The app is on screen: one poll at once (the poller does it), the runner looks again at what waited. */
    fun onForeground() {
        foreground = true
        pollers.values.forEach { it.second.setForeground(true) }
        for (id in runner.resumeAll()) go(id)
    }

    /** The app is not on screen: no polling, no timers (the notification work polls once near the p90). */
    fun onBackground() { foreground = false; pollers.values.forEach { it.second.setForeground(false) } }

    /** The connection came back: a request that waited carries on at once. */
    fun networkBack() { for (id in runner.resumeAll()) go(id) }

    fun card(key: String): LvCard? = _state.value.find(key)

    private fun rebuild() {
        _state.update { s ->
            val l = loader.state
            val aliases = s.aliases + runner.requests.value.mapNotNull { r -> r.jobId?.let { r.id to it } }
            s.copy(cards = feed.cards(runner.requests.value, runner.uploads.value, s.polled, l.items) { posters.forJob(it) }, list = l, aliases = aliases)
        }
    }

    // ---- polling

    private fun ensurePollers() {
        val wanted = HashSet<String>()
        for (r in runner.requests.value) r.jobId?.let { id -> if (!(_state.value.polled[id]?.terminal ?: false)) wanted += id }
        for (j in loader.state.items) if (j.running && j.id !in ending) wanted += j.id
        for (id in wanted) if (!pollers.containsKey(id) && id !in ending) startPoller(id)
    }

    private fun startPoller(jobId: String) {
        val a = api() ?: return
        val p = LvPoller(a, jobId, now = now, random01 = random01, onState = { st -> onPoll(jobId, st) })
        p.setForeground(foreground)
        val job = scope.launch {
            val stop = try { p.run() } catch (e: CancellationException) { throw e }
            pollers.remove(jobId)
            if (stop == LvStop.NotFound) _state.update { it.copy(polled = it.polled - jobId) }
        }
        pollers[jobId] = job to p
    }

    private fun onPoll(jobId: String, st: LvPollState) {
        val job = st.job
        _state.update { s ->
            var n = s
            if (job != null) n = n.copy(polled = n.polled + (jobId to job), polledAt = n.polledAt + (jobId to now()))
            n.copy(pollProblem = if (st.reconnecting || st.stopped != null) n.pollProblem + (jobId to st) else n.pollProblem - jobId)
        }
        rebuild()
        if (job != null && job.terminal && ending.add(jobId)) onEnded(job)
    }

    private fun onEnded(job: LvJob) {
        scheduler.cancelNotify(job.id)
        val req = runner.requests.value.firstOrNull { it.jobId == job.id }
        if (req != null) {
            posters.adopt(req.videos.firstOrNull()?.poster, job.id)
            // a failure the person can retry with the same uploads keeps its request; every other end lets it go
            val keep = job.status == "failed" && LvFailure.of(job, canTrim())?.action.let { it == LvAction.TryAgain || it == LvAction.UploadAgain }
            if (!keep) runner.complete(req.id)
        }
        _state.update { it.copy(ended = it.ended + 1, lastEnded = job) }
        scope.launch { refreshList() }
    }

    /** Polls again after a job that was over is running again (Continue). */
    private fun follow(job: LvJob) {
        pollers.remove(job.id)?.first?.cancel()
        _state.update { it.copy(polled = it.polled + (job.id to job), polledAt = it.polledAt + (job.id to now())) }
        if (job.terminal) { rebuild(); if (ending.add(job.id)) onEnded(job); return }   // a cancel answered with its end: nothing more to poll
        ending.remove(job.id)
        rebuild(); startPoller(job.id)
    }

    /** "Try again" after the connection line (the poller gave up after 15 minutes of failures). */
    fun retryPoll(jobId: String) { pollers.remove(jobId)?.first?.cancel(); ending.remove(jobId); _state.update { it.copy(pollProblem = it.pollProblem - jobId) }; startPoller(jobId) }

    // ---- the list

    suspend fun refreshList(): LvListState { val s = loader.refresh(); rebuild(); ensurePollers(); return s }
    suspend fun loadMore(): LvListState { val s = loader.more(); rebuild(); ensurePollers(); return s }

    /** The list screen is open: every 15 s while anything is queued or running (one list call), one read on open (the caller's). */
    fun listVisible(on: Boolean) {
        listLoop?.cancel(); listLoop = null
        if (!on) return
        listLoop = scope.launch {
            while (true) {
                if (!foreground) { delay(1_000); continue }
                if (!(loader.state.anyActive || runner.requests.value.any { LvQueueMachine.active(it) })) { delay(1_000); continue }
                delay(LvPollPlan.SLOW_MS)
                if (foreground) refreshList()
            }
        }
    }

    // ---- the person's choices (each returns the failure class, or null when it worked)

    fun stopUpload(requestId: String) = runner.stop(requestId)
    fun acceptPrice(requestId: String) { runner.acceptPrice(requestId); go(requestId) }
    fun creditsAdded(requestId: String) { runner.creditsAdded(requestId); go(requestId) }
    fun retryStart(requestId: String) { runner.retryStart(requestId); go(requestId) }
    fun uploadAgain(requestId: String) { runner.uploadAgain(requestId); go(requestId) }
    fun retrim(requestId: String, videoId: String, trim: LvTrim?, shown: Int?) { runner.retrim(requestId, videoId, trim, shown); go(requestId) }
    fun dismiss(card: LvCard) { card.requestId?.let { runner.complete(it) } }

    suspend fun cancelJob(jobId: String, deleteOriginals: Boolean): LvError? = guard { val j = api()!!.cancel(jobId, deleteOriginals); follow(j) }

    /** "Continue" after a temporary failure: the same credits are charged again (the price was on the button). */
    suspend fun continueJob(jobId: String): LvError? = guard { follow(api()!!.resume(jobId)) }

    /** "Try again" of an unknown failure: a NEW Start with a NEW id for the same uploads. False when the request is not on this phone any more. */
    fun tryAgain(card: LvCard): Boolean {
        val id = card.requestId ?: return false
        val fresh = runner.tryAgain(id) ?: return false
        ending.remove(card.jobId ?: "")
        go(fresh.id)
        return true
    }

    /** "Upload again" after the original is gone (7 days) while the file is still on the phone: a new request with the same files. */
    fun uploadAgainNew(card: LvCard): Boolean {
        val r = card.request ?: return false
        val fresh = r.copy(id = LvStartRequest.newClientRequestId(), createdAt = now(), videos = r.videos.map { it.withoutSlot() }, state = LvQueueState.Uploading, jobId = null, newCredits = null, failureCode = null, failureMessage = null, failureUntilMs = null, attempts = 0, nextAttemptAt = 0L)
        runner.enqueue(fresh)
        runner.complete(r.id)
        go(fresh.id)
        return true
    }

    /** "Delete the uploaded video" (the summary stays). */
    suspend fun deleteOriginals(jobId: String): LvError? = guard { val j = api()!!.cancel(jobId, true); _state.update { s -> s.copy(polled = s.polled + (jobId to j.copy(result = j.result ?: s.polled[jobId]?.result))) }; rebuild() }

    /** Fresh signed links for a job whose answer is old (or whose player said 403). */
    suspend fun refreshJob(jobId: String): LvError? = guard {
        val j = api()!!.job(jobId)
        _state.update { it.copy(polled = it.polled + (jobId to j), polledAt = it.polledAt + (jobId to now())) }
        rebuild()
    }

    private suspend fun guard(block: suspend () -> Unit): LvError? {
        if (api() == null) return LvError.Network
        return try { block(); null } catch (e: CancellationException) { throw e } catch (e: Exception) { LvError.of(e) }
    }

    // ---- the result

    /** Reads the result document of every video of a finished job once; a document that cannot be had leaves that video with no moment list (it still plays). */
    suspend fun loadResult(jobId: String) {
        if (_state.value.results[jobId]?.let { it.docs.isNotEmpty() || it.loading } == true) return
        _state.update { it.copy(results = it.results + (jobId to LvResults(loading = true))) }
        var job = _state.value.polled[jobId] ?: loader.state.items.firstOrNull { it.id == jobId } ?: return
        val out = HashMap<String, LvResultDoc?>()
        var refreshed = false
        for (v in job.result?.videos.orEmpty()) {
            val url0 = v.resultUrl ?: continue
            var text = docs.fetch(url0)
            if (text == null && !refreshed) {
                // the signed link may have expired: ask for fresh ones once, then read again
                refreshed = true
                if (refreshJob(jobId) == null) job = _state.value.polled[jobId] ?: job
                val url1 = job.result?.videos?.firstOrNull { it.videoId == v.videoId }?.resultUrl
                if (url1 != null) text = docs.fetch(url1)
            }
            out[v.videoId] = text?.let { runCatching { LvMoments.parse(parseObject(it)) }.getOrNull() }
        }
        _state.update { it.copy(results = it.results + (jobId to LvResults(out))) }
    }

    /** The free quote of one video with a range (the Trim screen's price row). Null when it cannot be had. */
    suspend fun quoteOneFor(facts: LvFacts): LvQuote? {
        val a = api() ?: return null
        return try { a.quote(listOf(facts), null) } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
    }

    fun failureOf(card: LvCard, nowMs: Long = now(), zone: java.time.ZoneId = java.time.ZoneId.systemDefault()): LvFailureView? = when {
        card.phase == LvPhase.RequestFailed && card.request != null -> LvFailureRules.ofRequest(card.request, canTrim(), nowMs, zone)
        card.job != null && (card.phase == LvPhase.Failed || card.phase == LvPhase.Cancelled) -> LvFailureRules.ofJob(card.job, false, card.request != null)   // a failed job cannot be trimmed again: Choose another video
        else -> null
    }
}
