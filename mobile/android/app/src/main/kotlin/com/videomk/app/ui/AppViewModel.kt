package com.videomk.app.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.videomk.app.R
import com.videomk.app.core.FailedCardPresentation
import com.videomk.app.core.ResumeResult
import com.videomk.app.core.RetryResult
import com.videomk.app.core.ApiError
import com.videomk.app.core.Txt
import com.videomk.app.core.SubmitOutcome
import com.videomk.app.core.AppConfig
import com.videomk.app.core.AuthException
import com.videomk.app.core.AuthService
import com.videomk.app.core.SignInProvider
import com.videomk.app.core.SignInResult
import com.videomk.app.core.Backend
import com.videomk.app.core.Brief
import com.videomk.app.core.PhotoMeta
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.LibraryEntry
import com.videomk.app.core.LibraryMerge
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.toPending
import com.videomk.app.core.VideoItem
import com.videomk.app.core.VideoStatus
import com.videomk.app.core.WalletInfo
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl

sealed interface Phase {
    data object Launching : Phase
    data object NotConfigured : Phase
    data object SignedOut : Phase
    data class SignedIn(val email: String?) : Phase
}

sealed interface LoadState {
    data object Idle : LoadState
    data object Loading : LoadState
    data object Loaded : LoadState
    data class Failed(val message: String) : LoadState
}

/** The words of a request that came back for editing, and what it was made with. */
data class EditAgain(val prompt: String, val restore: com.videomk.app.core.RestoreSnapshot = com.videomk.app.core.RestoreSnapshot())

data class StageInfo(val stage: VideoStatus.Stage, val sinceMillis: Long, val deck: VideoStatus.DeckStage? = null)

data class AppState(
    val phase: Phase = Phase.Launching,
    val videos: List<VideoItem> = emptyList(),
    val loadState: LoadState = LoadState.Idle,
    val pending: List<PendingVideo> = emptyList(),
    val wallet: WalletInfo? = null,
    /** R549: the wallet (and the plan in it) was read from the server since the last time it was marked old (app resume, a sheet opening, a purchase result, a refusal for plan reasons). The plan name is shown only while this is true. */
    val walletFresh: Boolean = false,
    /** Bumps when a video finishes. */
    val completions: Int = 0,
    val signInError: String? = null,
    val isSigningIn: Boolean = false,
    /** Which button started the running sign-in (it shows the spinner), null when none is running. */
    val signInProvider: SignInProvider? = null,
    /** The last refresh could not reach the server: what is on screen may be out of date. */
    val offline: Boolean = false,
    val stageSince: Map<String, StageInfo> = emptyMap(),
    val briefs: Map<String, String> = emptyMap(),
    val minutes: Map<String, Double> = emptyMap(),
    /** Videos made from a presentation (their deck is gone once planning starts, so a failed one is made again from Create, not retried from its text). */
    val deckVideos: Set<String> = emptySet(),
    /** The server's one sentence when the chosen look had to be adapted (shown on Making and in Info), by video id. */
    val lookNotes: Map<String, String> = emptyMap(),
    /** What the start answer said the video gets, until the video record says it itself. */
    val startedLooks: Map<String, com.videomk.app.core.AppliedLook> = emptyMap(),
    /** A message about "Try again" or removing a failed video (shown once, then dismissed): the server's own text, or that it cannot be done from here. */
    val retryNotice: String? = null,
    /** Failed videos whose Try again is being sent (the button waits; the server also answers a second tap with the current state). */
    val retrying: Set<String> = emptySet(),
    /** `capabilities.video_recovery.available`: is "Continue from where it stopped" offered at all (false on an older server: the old "Try again" only). */
    val recoveryAvailable: Boolean = false,
    /** R280: what the server says about buying (`purchases` of the capabilities). Off by default: the plans entry is drawn only when `google` is on and the pay address is known. */
    val purchases: com.videomk.app.core.PurchasesInfo = com.videomk.app.core.PurchasesInfo.OFF,
    /** Failed videos the server said cannot continue (`not_resumable`, `resume_limit`) in this session: "Start again" is offered instead, whatever the list says. */
    val resumeRefused: Set<String> = emptySet(),
    /** Videos taken off the screen by "Delete" or "Remove" while their undo time runs (the server still has them until it is over). */
    val hidden: Set<String> = emptySet(),
    /** Videos whose "Cancel video" is being sent. */
    val cancelling: Set<String> = emptySet(),
    /** R277: the one-time experimental refund is being asked for (the row waits), and what this phone just did (the capabilities are cached for a minute, so the row and the Create line follow at once). */
    val refundBusy: Boolean = false,
    val refundUsed: com.videomk.app.core.RefundUsed? = null,
    /** R196: the person's first video (the server said so when it took the request), whose reveal and second-video chip are still to come; read from the phone at start. */
    val firstVideoIds: Set<String> = emptySet(),
    /** R196: first videos whose reveal was already shown, and first videos whose one-tap second video was started. */
    val revealed: Set<String> = emptySet(),
    val secondStarted: Set<String> = emptySet(),
    /** R199: failed videos whose Try again or Continue the server refused with a friendly sentence in this session: their card offers only Remove. */
    val retryRefused: Set<String> = emptySet(),
    /** R196: the one-tap second video is being sent for these first videos (the chip waits). */
    val startingSecond: Set<String> = emptySet(),
    /** R253 (C4): the server's time estimate at Create for each video (seconds, and when Create was accepted), so a running card says "About 12 min left" from the server's own number. */
    val etas: Map<String, Pair<Double, Long>> = emptyMap(),
    /** R253 (C4): videos made with phone or My media videos, whose "Watching your videos" step the progress detail lists (also ones seen in that step this session). */
    val watching: Set<String> = emptySet(),
) {
    val entries: List<LibraryEntry> get() = LibraryMerge.entries(pending, videos.filterNot { it.id in hidden })
    /**
     * Something is being made, so the list must keep being read: a running video, a request on its way, or a request the server accepted whose video the list
     * does not show yet (without the last one the polling stopped right after Create and the card stayed "making" for good).
     */
    val hasRunningVideos: Boolean get() = videos.any { it.status.isRunning } || pending.any { it.state == PendingVideo.State.Sending || it.state is PendingVideo.State.Accepted }
    fun video(id: String): VideoItem? = videos.firstOrNull { it.id == id }
}

/**
 * The session and the library, shared by every screen. It lives in the activity's ViewModelStore, so a rotation never rebuilds it and
 * [start] runs its work exactly once per process (the iOS app had a bug where the root task ran twice after a rotation).
 */
class AppViewModel(
    private val backend: Backend?,
    private val auth: AuthService?,
    val config: AppConfig?,
    signedOutEvents: Flow<Unit>,
    private val clock: () -> Long = System::currentTimeMillis,
    accountApi: com.videomk.app.core.AccountApi? = null,
    private val wiper: com.videomk.app.core.LocalWiper = com.videomk.app.core.LocalWiper { },
    private val pollMillis: Long = POLL_MILLIS,
    undoCenter: com.videomk.app.core.UndoCenter? = null,
    /** R196: which video is the first one, whether its reveal was shown and whether its second video was started (a small file on the phone; memory in tests). */
    private val firstRun: com.videomk.app.core.FirstRunStore = com.videomk.app.core.MemoryFirstRunStore(),
    /** R205: the durable queue every Create goes through (saved on the phone, sent by WorkManager and by this app). Tests get an in-memory one that works at once. */
    queue: com.videomk.app.core.CreateQueueRunner? = null,
    /** R205: emits when a connection is back, so a paused request goes on at once instead of at its next planned try. */
    private val networkBack: Flow<Unit> = kotlinx.coroutines.flow.emptyFlow(),
    /** R249: the network rule shared with the uploads of the draft ("Use mobile data" on a card that waits for Wi-Fi lifts it for everything queued). */
    private val uploadGate: com.videomk.app.core.UploadGate? = null,
    /** R253 (C3b): the phone videos a saved request may be waiting for (the clip pipeline and the whole-video queue), and where the server's time estimates are kept (C4). */
    private val media: com.videomk.app.core.MediaSource? = null,
    private val etaStore: com.videomk.app.core.EtaStore = com.videomk.app.core.MemoryEtaStore(),
    /** R269: the AI data consent (docs/AI_CONSENT_AND_REPORT_2026-11-30.md): a refusal of the server for it makes the next action ask again. Null in tests that do not care. */
    private val consent: com.videomk.app.core.AiConsentController? = null,
) : ViewModel() {
    private val runner: com.videomk.app.core.CreateQueueRunner = queue ?: com.videomk.app.core.CreateQueueRunner(com.videomk.app.core.MemoryCreateQueueStore(), { backend }, { auth?.userId ?: "local" }, clock, io = Dispatchers.Unconfined)
    /** "Deleted · Undo" and short confirmations: the app-wide one, so Media's removals share the same bar. */
    val undo: com.videomk.app.core.UndoCenter = undoCenter ?: com.videomk.app.core.UndoCenter(viewModelScope)
    private val _state = MutableStateFlow(AppState(firstVideoIds = firstRun.firstIds(), revealed = firstRun.revealed(), secondStarted = firstRun.secondStarted(), etas = etaStore.all()))
    val state: StateFlow<AppState> = _state.asStateFlow()
    /** Bumps whenever an edit was published or previewed, so an open video page reloads its player. */
    private val _editRevision = MutableStateFlow(0)
    val editRevision: StateFlow<Int> = _editRevision.asStateFlow()

    /** Photos of a request between the tap and the moment they are saved on the phone (a few milliseconds): the card is on screen before that. */
    private class Staged(val photos: List<ByteArray>, val meta: List<PhotoMeta?>, val job: com.videomk.app.core.QueuedCreate, val inputs: List<com.videomk.app.core.QueueInput> = emptyList())
    private val staged = java.util.concurrent.ConcurrentHashMap<String, Staged>()
    /** R253 (C3b): requests that wait for phone videos, by request id, and the last state seen of their videos (declared before the init block that listens to the device). */
    private val waitingJobs = java.util.concurrent.ConcurrentHashMap<String, com.videomk.app.core.QueuedCreate>()
    private val waitSignature = java.util.concurrent.ConcurrentHashMap<String, String>()
    /** Completes when the request has been saved on the phone with its own copy of every photo file (or could not be): only then may the draft's files go. */
    private val saved = java.util.concurrent.ConcurrentHashMap<String, kotlinx.coroutines.CompletableDeferred<Unit>>()
    /** Cards taken off the screen by "Remove" while their undo time runs: the queue still has them until it is over, so its events must not put them back. */
    private val hiddenPending = java.util.concurrent.ConcurrentHashMap.newKeySet<String>()
    /** R194 client: what a request was made with (My media items, ready clips), kept in memory so "Edit and send again" can bring the attachments back, by request id and then by video id. */
    private val restoreData = object : LinkedHashMap<String, com.videomk.app.core.RestoreSnapshot>() { override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, com.videomk.app.core.RestoreSnapshot>?) = size > 20 }
    private val attachments = HashMap<String, Int>()   // videos made in this session: how many photos (uploaded, library) and presentations they were made with, so an older server's fallback never drops them
    private val refreshLock = Mutex()
    private var started = false
    /** True while the sign-in browser tab is open (so the screen can tell "came back without finishing" from "redirect arriving"). Survives rotation. */
    var browserOpen = false
    var startCount = 0
        private set

    /** Account deletion (Settings > Delete account). Null when the app has no server or sign-in configured. */
    val deletion: com.videomk.app.core.AccountDeletionFlow? = if (auth != null && accountApi != null) {
        com.videomk.app.core.AccountDeletionFlow(auth, accountApi, wiper, viewModelScope, onWiped = { signOut() }, onSessionEnded = { signOut() })
    } else null

    /** R205: what the queue tells us (progress, paused, failed, accepted) becomes the card on Videos. Called on whichever thread did the work. */
    private val queueListener = com.videomk.app.core.QueueListener { e ->
        when (e) {
            is com.videomk.app.core.QueueEvent.Changed -> onQueueChanged(e.job)
            is com.videomk.app.core.QueueEvent.Accepted -> onQueueAccepted(e.job, e.started)
            is com.videomk.app.core.QueueEvent.Removed -> { waitingJobs.remove(e.id); waitSignature.remove(e.id); update { s -> s.copy(pending = s.pending.filterNot { it.id == e.id }) } }
        }
    }

    init {
        viewModelScope.launch { signedOutEvents.collect { signOut() } }
        runner.addListener(queueListener)
        viewModelScope.launch { networkBack.collect { if (_state.value.phase is Phase.SignedIn) runner.resumeAll(ignoreWait = true) } }
        media?.let { m -> viewModelScope.launch { m.changes.collect { onMediaChanged() } } }
    }

    // ---- R253 (C3b): requests that wait for phone videos. The card follows the device's real state; the runner is kicked only when something finished or failed, not at every percent.

    private fun onMediaChanged() {
        if (waitingJobs.isEmpty()) return
        val cards = HashMap<String, PendingVideo>()
        for (j in waitingJobs.values) {
            if (j.id in hiddenPending) continue
            val v = com.videomk.app.core.MediaWaits.view(j.waits, media)
            val sig = "${v.ready}/${v.failed + v.lost}/${v.unfinished}"
            if (waitSignature.put(j.id, sig) != sig && (v.ready > 0 || v.finished)) viewModelScope.launch(Dispatchers.IO) { runner.run(j.id) }   // something got ready: take it, and send Create when none is left
            cards[j.id] = j.card()
        }
        if (cards.isEmpty()) return
        update { s -> s.copy(pending = s.pending.map { p -> cards[p.id]?.let { c -> c.copy(createdAtMillis = p.createdAtMillis) } ?: p }) }
    }


    override fun onCleared() { runner.removeListener(queueListener) }

    /** Once per process. Safe to call from every `onCreate`. */
    fun start(seed: ((AuthService) -> Unit)? = null) {
        if (started) return
        started = true
        startCount++
        val a = auth
        if (a == null) { update { it.copy(phase = Phase.NotConfigured) }; return }
        viewModelScope.launch {
            val phase = withContext(Dispatchers.IO) {
                seed?.invoke(a)
                if (a.isSignedIn) Phase.SignedIn(a.email) else Phase.SignedOut
            }
            update { it.copy(phase = phase) }
            if (phase is Phase.SignedIn) restoreQueue()
        }
    }

    private inline fun update(f: (AppState) -> AppState) = _state.update { f(it) }

    // sign in / out

    /** The Cognito page to show in a Custom Tab, or null when sign-in is already running or the app isn't configured. */
    fun beginSignIn(provider: SignInProvider = SignInProvider.Email): HttpUrl? {
        val a = auth ?: return null
        if (_state.value.isSigningIn) return null
        update { it.copy(isSigningIn = true, signInProvider = provider, signInError = null) }
        return a.beginSignIn(provider)
    }

    /** Pages the activity must open in the Custom Tab besides the first one: the automatic retry of Cognito's "Already found an entry" quirk. */
    private val _browserRequests = MutableSharedFlow<HttpUrl>(extraBufferCapacity = 1)
    val browserRequests: SharedFlow<HttpUrl> = _browserRequests

    /** The user left the browser without finishing. Nothing to report. */
    fun signInAbandoned() {
        deletion?.onBrowserAbandoned()   // only acts while the deletion's sign-in step is open
        auth?.cancelSignIn()
        update { it.copy(isSigningIn = false, signInProvider = null) }
    }

    fun onAuthCallback(callback: String) {
        val a = auth ?: return
        val d = deletion
        if (d != null && d.reauthPending) { d.onReauthCallback(callback); return }   // the redirect of the "sign in again" step of an account deletion
        if (!a.signInInProgress) return   // a stray or repeated redirect
        viewModelScope.launch {
            try {
                when (val r = a.completeSignIn(callback)) {
                    is SignInResult.Retry -> _browserRequests.emit(r.url)   // still signing in: the spinner stays
                    SignInResult.Completed -> {
                        val email = withContext(Dispatchers.IO) { a.email }
                        update { it.copy(phase = Phase.SignedIn(email), isSigningIn = false, signInProvider = null) }
                        restoreQueue()
                    }
                }
            } catch (e: AuthException) {
                val message = when (e.kind) { AuthException.Kind.Cancelled -> null; AuthException.Kind.AccountLink -> ACCOUNT_LINK_FAILED; else -> SIGN_IN_FAILED }
                update { it.copy(isSigningIn = false, signInProvider = null, signInError = message) }
            } catch (e: CancellationException) { throw e } catch (e: Exception) {
                update { it.copy(isSigningIn = false, signInProvider = null, signInError = SIGN_IN_FAILED) }
            }
        }
    }

    fun signOut() {
        auth?.signOut()
        consent?.reset()   // R269: nothing about this account's consent stays in memory
        // a removal still waiting is dropped with the session (nothing was sent: the video is simply still there at the next sign-in)
        undo.undo()
        staged.clear(); hiddenPending.clear()   // the saved requests stay on the phone for their own account: they go on after the next sign-in of that account
        update { AppState(phase = Phase.SignedOut) }
    }

    // library

    private var inFlight: kotlinx.coroutines.Deferred<List<VideoItem>>? = null
    @Volatile private var lastRefreshMillis = Long.MIN_VALUE / 2

    /**
     * Reads the list (and the credits). [ifOlderThanMillis]: skip when a read finished less than that ago (the screens ask on every return; one answer serves them all).
     * Never ends the caller for a cancellation that is not the caller's own: a read cut short from outside (see [onForeground]) is just a read that failed.
     */
    suspend fun refresh(ifOlderThanMillis: Long = 0) {
        val b = backend ?: return
        if (_state.value.phase !is Phase.SignedIn && _state.value.phase != Phase.Launching) return
        refreshLock.withLock {
            if (ifOlderThanMillis > 0 && clock() - lastRefreshMillis in 0 until ifOlderThanMillis) return
            if (_state.value.videos.isEmpty() && _state.value.loadState !is LoadState.Loaded) update { it.copy(loadState = LoadState.Loading) }
            try {
                viewModelScope.launch { refreshWallet() }   // credits load alongside the list
                // its own job, so a read left hanging from before the phone slept can be dropped without touching whoever asked for it
                val fresh = kotlinx.coroutines.coroutineScope { async { b.listVideos() }.also { inFlight = it }.await() }
                lastRefreshMillis = clock()
                announceFinished(_state.value, fresh)
                val pendingBefore = _state.value.pending
                update { s ->
                    val (stages, completions) = track(s, fresh)
                    s.copy(
                        videos = com.videomk.app.core.VideoMerge.reuse(s.videos, fresh), stageSince = stages, completions = s.completions + completions, offline = false,
                        pending = LibraryMerge.stillPending(s.pending, fresh), loadState = LoadState.Loaded,
                        watching = s.watching + fresh.filter { v -> v.serverPhase?.kind.let { it == com.videomk.app.core.ServerPhase.Kind.Understanding || it == com.videomk.app.core.ServerPhase.Kind.Preparing } }.map { it.id },
                    )
                }
                // the server lists the video of a request the queue had accepted: the saved record has done its job
                val pendingNow = _state.value.pending.map { it.id }.toSet()
                pendingBefore.filter { it.acceptedVideoId != null && it.id !in pendingNow }.forEach { runner.forget(it.id) }
            } catch (e: ApiError.Unauthorized) {
                signOut()
            } catch (e: Exception) {
                if (e is CancellationException) kotlin.coroutines.coroutineContext.ensureActive()   // the caller's own cancellation ends it; anyone else's does not
                val offline = e is ApiError.Network
                // keep what we have on screen; only a first load shows a full-screen error
                update { s ->
                    s.copy(offline = offline, loadState = if (s.videos.isEmpty() && s.loadState !is LoadState.Loaded) LoadState.Failed((e as? ApiError)?.message ?: Txt.s(R.string.nav_load_videos_failed)) else LoadState.Loaded)
                }
            } finally { inFlight = null }
        }
    }

    suspend fun refreshWallet() {
        val b = backend ?: return
        try { b.wallet().let { w -> update { it.copy(wallet = w, walletFresh = true) } } } catch (e: CancellationException) { throw e } catch (e: Exception) { /* keep the last balance, but the plan in it stays "old": it is not drawn */ }
    }

    /** R549: what the phone holds of the plan may be out of date (resume, a sheet opens, a purchase result, a plan refusal): the plan name hides until the next server answer. */
    fun invalidateWallet() { update { if (it.walletFresh) it.copy(walletFresh = false) else it } }

    /** Seam for notifications (needs backend registration and the owner's decision, so nothing subscribes today): told once when a video that was being made finishes or fails. */
    @Volatile var makingEvents: com.videomk.app.core.MakingEvents? = null

    private fun announceFinished(s: AppState, fresh: List<VideoItem>) {
        val listener = makingEvents ?: return
        val before = s.videos.associate { it.id to it.status }
        for (v in fresh) {
            if (before[v.id]?.isRunning != true || v.status.isRunning) continue
            listener.onFinished(v.id, s.briefs[v.id] ?: v.displayTitle, v.status == VideoStatus.Complete)
        }
    }

    /** Remembers when each running video entered its current stage (for the progress estimate) and notices completions. */
    private fun track(s: AppState, fresh: List<VideoItem>): Pair<Map<String, StageInfo>, Int> {
        val before = s.videos.associate { it.id to it.status }
        val stages = s.stageSince.toMutableMap()
        var completions = 0
        val now = clock()
        for (v in fresh) {
            val st = v.status
            if (st is VideoStatus.Running) {
                if (stages[v.id]?.stage != st.stage || stages[v.id]?.deck != st.deck) stages[v.id] = StageInfo(st.stage, now, st.deck)
            } else {
                stages.remove(v.id)
                if (before[v.id]?.isRunning == true && st == VideoStatus.Complete) completions++
            }
        }
        return stages to completions
    }

    private var backgroundWatch: Job? = null
    /** Off screen with "Tell me when it's ready" on: keep checking, slowly, until everything has settled or half an hour has passed (then Android may well have stopped the app anyway). */
    fun onBackground(watch: Boolean) {
        backgroundWatch?.cancel()
        undo.flush()   // a removal still waiting for its undo time is made final when the app leaves the screen: nothing is left half done
        viewModelScope.launch(Dispatchers.IO) { runner.handoff() }   // R205: the system carries on with the unfinished requests even if this process is killed
        if (!watch || !_state.value.hasRunningVideos) return
        backgroundWatch = viewModelScope.launch {
            val until = clock() + BACKGROUND_WATCH_MILLIS
            while (isActive && _state.value.hasRunningVideos && clock() < until) { delay(BACKGROUND_POLL_MILLIS); refresh() }
        }
    }
    /**
     * Back on screen (also after the phone was locked): whatever was asked before the pause is dropped (its connection may be dead and would hold the next
     * read for up to a minute) and the list is read at once, so a video that finished meanwhile shows as finished without a pull to refresh.
     */
    fun onForeground() {
        backgroundWatch?.cancel(); backgroundWatch = null
        inFlight?.cancel()
        if (_state.value.phase is Phase.SignedIn) { viewModelScope.launch { refresh() }; viewModelScope.launch { runner.resumeAll(ignoreWait = true) } }   // R205: the person is looking: a paused request goes on now
    }

    /**
     * For a visible screen: reads at once (unless something just did), then keeps reading every few seconds while anything is being made, and waits
     * without reading while nothing is. Ends only when the caller's coroutine is cancelled (the screen left); a failed read never ends it.
     */
    suspend fun pollWhileRunning() {
        refresh(ifOlderThanMillis = FRESH_MILLIS)
        while (currentIsActive()) {
            if (!_state.value.hasRunningVideos) state.first { it.hasRunningVideos }
            delay(pollMillis)
            if (!currentIsActive()) break
            refresh()
        }
    }

    private suspend fun currentIsActive() = kotlin.coroutines.coroutineContext.isActive

    // ask for a video without leaving the home screen

    /** Adds a placeholder row immediately and sends the request in the background; the user can keep browsing or ask for more. */
    private fun register(brief: String, options: CreateOptions, photos: List<ByteArray>, meta: List<PhotoMeta?>, libraryMedia: List<String>, intake: kotlinx.serialization.json.JsonObject?, deck: String? = null, title: String? = null, dictationIds: List<String> = emptyList(), requestId: String? = null, clipIds: List<String> = emptyList(), libraryChoices: Map<String, com.videomk.app.core.LibraryChoice> = emptyMap(), restore: com.videomk.app.core.RestoreSnapshot? = null, inputs: List<com.videomk.app.core.QueueInput> = emptyList(), priceToken: String? = null,
        waits: List<com.videomk.app.core.MediaWait> = emptyList(), phoneVideos: Int = 0, etaSeconds: Double? = null): PendingVideo {
        val id = requestId ?: java.util.UUID.randomUUID().toString()
        val job = com.videomk.app.core.QueuedCreate(
            id = id, owner = auth?.userId, brief = Brief.normalized(brief), title = title, options = options, library = libraryMedia, choices = libraryChoices, intake = intake,
            deck = deck, dictation = dictationIds, clips = clipIds, createdAt = clock(), priceToken = priceToken, waits = waits, phoneVideos = phoneVideos, etaSeconds = etaSeconds,
        )
        if (waits.isNotEmpty()) waitingJobs[id] = job
        // the card is on screen at once ("Waiting to send", or "Sending 0 of 12" while the photos are saved); the request is saved on the phone a moment later, before the first try
        val total = photos.size + inputs.size
        val notUp = photos.size + inputs.count { it.serverId == null }   // R249: photos already up (sent when they were attached) are not "uploading" any more
        val p = (if (waits.isNotEmpty()) job.card() else job.toPending().copy(photoCount = total, state = if (notUp == 0) PendingVideo.State.Waiting else PendingVideo.State.Uploading(total - notUp, total)))
        staged[id] = Staged(photos, meta, job, inputs)
        saved[id] = kotlinx.coroutines.CompletableDeferred()
        if (restore != null && !restore.isEmpty) restoreData[p.id] = restore
        update { it.copy(pending = listOf(p) + it.pending.filterNot { x -> x.id == id }) }
        return p
    }

    fun submit(brief: String, options: CreateOptions, photos: List<ByteArray> = emptyList(), meta: List<PhotoMeta?> = emptyList(), libraryMedia: List<String> = emptyList(), intake: kotlinx.serialization.json.JsonObject? = null) {
        val p = register(brief, options, photos, meta, libraryMedia, intake)
        viewModelScope.launch { send(p.id) }
    }

    /**
     * R192, fire and forget: Create hands the request over; the card is on Videos at once ("Sending your files" while the phone's photos go up, then the server's own row: "Getting your
     * videos ready", "Working on it") and the send runs in THIS ViewModel's scope, so leaving the Create screen, or the app going to the background, does not stop it.
     * The Create screen stays on "Starting your video" only while the answer is quick (a request with no photos: up to [HOLD_MILLIS], with photos: up to [UPLOAD_HOLD_MILLIS]): a refusal
     * that arrives meanwhile (the safety check, the plan) is read on Create with the draft intact, exactly as before. After that the answer ends on the card in plain words (and
     * "Edit and send again" where sending the same thing again would fail the same way). Accepted means: Create may close now.
     * R205 (WP3): the request is saved on the phone before anything is sent (photos as files) and goes through the durable queue: a lost connection pauses it ("Paused: no connection") and
     * it goes on by itself (WorkManager, or this app when it is open), the app being killed or the phone restarted only continues it from the last saved step.
     */
    suspend fun submitStart(brief: String, options: CreateOptions, photos: List<ByteArray> = emptyList(), meta: List<PhotoMeta?> = emptyList(), libraryMedia: List<String> = emptyList(), intake: kotlinx.serialization.json.JsonObject? = null, deck: String? = null, deckTitle: String? = null, dictationIds: List<String> = emptyList(), clipIds: List<String> = emptyList(), libraryChoices: Map<String, com.videomk.app.core.LibraryChoice> = emptyMap(), restore: com.videomk.app.core.RestoreSnapshot? = null,
        /** R249: the photos of the draft as files (already up where they could be) and the price the person was shown. */
        inputs: List<com.videomk.app.core.QueueInput> = emptyList(), priceToken: String? = null,
        /** R253 (C3b): the phone videos the request still has to wait for, how many it has in all, and the server's time estimate (quote). */
        waits: List<com.videomk.app.core.MediaWait> = emptyList(), phoneVideos: Int = 0, etaSeconds: Double? = null,
        /** R287: the saved request this one replaces ("Edit and send again" on a card): it is deleted only once this request is saved on the phone and was accepted by the app. */
        replaces: String? = null,
        holdMillis: Long = if (photos.isEmpty() && inputs.all { it.serverId != null } && waits.isEmpty()) HOLD_MILLIS else UPLOAD_HOLD_MILLIS): SubmitOutcome {
        val fingerprint = attemptFingerprint(brief, options, photos, libraryMedia, deck, dictationIds, clipIds, libraryChoices, inputs)
        val reuse = intent.reuse(fingerprint)   // the same Create tapped again after a lost answer, a moved price or a lost connection keeps its request id (no second video, no second charge); R257
        val p = register(brief, options, photos, meta, libraryMedia, intake, deck, deckTitle, dictationIds, requestId = reuse, clipIds = clipIds, libraryChoices = libraryChoices, restore = restore, inputs = inputs, priceToken = priceToken, waits = waits, phoneVideos = phoneVideos, etaSeconds = etaSeconds)
        held += p.id; runner.holdForeground(p.id)   // R340: a 409 while Create waits goes back to Create (its confirmation shows the new number)
        val answer = kotlinx.coroutines.CompletableDeferred<SubmitOutcome>()
        val savedSignal = saved[p.id]
        viewModelScope.launch { answer.complete(send(p.id)) }   // this scope, not the caller's: the send does not depend on any screen
        val outcome = try { kotlinx.coroutines.withTimeoutOrNull(holdMillis) { answer.await() } } finally { held -= p.id; runner.releaseForeground(p.id) }   // from here on a failure ends on the card, not on Create
        // R249: Create closes and the draft's files are deleted: never before the request has made its own copies of them (500 photos take a moment to copy)
        if (outcome == null) kotlinx.coroutines.withTimeoutOrNull(120_000) { savedSignal?.await() }
        if (outcome is SubmitOutcome.Offline || (outcome is SubmitOutcome.Stopped && outcome.error is ApiError.PriceChanged)) intent.keep(fingerprint, p.id) else intent.clear()   // R257: nothing was created in either case, so the same request keeps its id
        val result = outcome ?: SubmitOutcome.Accepted
        // R287: the hand-over is complete only now: the new request has its OWN saved copy on the phone (or the server has it already), so the old saved request can go. If the new one could not be saved
        // (phone full) it stays: the old card is then the only copy of the person's selection.
        if (replaces != null && replaces != p.id && result is SubmitOutcome.Accepted && (runner.job(p.id) != null || _state.value.pending.none { it.id == p.id })) dismissPending(replaces)
        return result
    }

    /** "Use mobile data" on a card that waits for Wi-Fi (spec 3.6): what is queued goes now; nothing is remembered. */
    fun useMobileData() {
        uploadGate?.useMobileData()
        media?.useMobileData()   // R253: the phone videos held for Wi-Fi go now too
        viewModelScope.launch { runner.resumeAll(ignoreWait = true) }
    }

    /** Requests the Create screen is still waiting on: a refusal of these goes back to it (and the card goes away); once Create has let go, a failure ends on the card. */
    private val held: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()
    /** Requests the old awaiting send (submitAwait) is waiting on: a lost connection there is told to the screen, which keeps the draft. */
    private val heldAwait: MutableSet<String> = java.util.concurrent.ConcurrentHashMap.newKeySet()

    /**
     * "Edit and send again" on a card that failed before the server took the request: the words, the options and everything attached go back to Create, built from the request SAVED on the
     * phone (so it also works after the app was killed or updated, when memory is empty) and, where this session knows more about an item, from memory (R287).
     * The saved request is NOT deleted here: Create asks to replace it ([RestoreSnapshot.pendingId]) and [submitStart] deletes it once the new request is saved on the phone. If the app dies in
     * between, the card (and the whole request) is still there after the restart. The card stays on Videos meanwhile.
     */
    fun editPending(id: String): EditAgain? {
        val p = _state.value.pending.firstOrNull { it.id == id } ?: return null
        val photos = staged[id]?.let { st -> st.photos.mapIndexed { i, b -> com.videomk.app.core.RestoredPhoto(b, st.meta.getOrNull(i)) } + st.inputs.mapNotNull { p -> (p.bytes ?: p.file?.takeIf { it.isFile }?.readBytes())?.let { com.videomk.app.core.RestoredPhoto(it, p.meta) } } }
            ?: runner.job(id)?.let { runner.photos(it) }.orEmpty()   // saved on the phone: the request never got past the upload
        val saved = runner.job(id)
        val snapshot = if (saved != null) com.videomk.app.core.SavedRequest.snapshot(saved, photos, restoreData[id])
            else com.videomk.app.core.SavedRequest.fromMemory(id, restoreData[id], p.options, photos)
        return EditAgain(saved?.brief ?: p.brief, snapshot)
    }

    /** "Edit and send again" on a video the server refused or failed: what its request was made with, while this app session remembers it (an empty snapshot otherwise). */
    fun restoreFor(videoId: String): com.videomk.app.core.RestoreSnapshot = (restoreData[videoId] ?: com.videomk.app.core.RestoreSnapshot()).copy(videoId = videoId)   // R257: with the video's id, so Create asks the server for the whole request first

    /** R257: the server's draft of a video (its whole request); null when the server has none or cannot say just now. */
    suspend fun draftFor(videoId: String): com.videomk.app.core.VideoDraft? = try { backend?.draftOf(videoId) } catch (e: CancellationException) { throw e } catch (e: Exception) { null }

    /**
     * The Create screen's send: waits for generate's answer. Blocked, paused and network errors leave no card behind
     * (the caller keeps the draft and shows the sheet or a message); anything else ends on the Making card as before.
     */
    suspend fun submitAwait(brief: String, options: CreateOptions, photos: List<ByteArray> = emptyList(), meta: List<PhotoMeta?> = emptyList(), libraryMedia: List<String> = emptyList(), intake: kotlinx.serialization.json.JsonObject? = null, deck: String? = null, deckTitle: String? = null, dictationIds: List<String> = emptyList(), clipIds: List<String> = emptyList(), libraryChoices: Map<String, com.videomk.app.core.LibraryChoice> = emptyMap()): SubmitOutcome {
        // The same Create (same text, options, photos) tapped again after a network failure keeps its request id: the server then returns the video
        // it already started instead of making and charging a second one (the answer may have been lost on the way back).
        val fingerprint = attemptFingerprint(brief, options, photos, libraryMedia, deck, dictationIds, clipIds, libraryChoices)
        val reuse = intent.reuse(fingerprint)
        val p = register(brief, options, photos, meta, libraryMedia, intake, deck, deckTitle, dictationIds, requestId = reuse, clipIds = clipIds, libraryChoices = libraryChoices)
        held += p.id; heldAwait += p.id; runner.holdForeground(p.id)
        val outcome = try { send(p.id) } finally { held -= p.id; heldAwait -= p.id; runner.releaseForeground(p.id) }
        if (outcome is SubmitOutcome.Offline || (outcome is SubmitOutcome.Stopped && outcome.error is ApiError.PriceChanged)) intent.keep(fingerprint, p.id) else intent.clear()   // R257: nothing was created in either case, so the same request keeps its id
        return outcome
    }

    /** R257: ONE Create per intent: the request id of a send that ended without the server taking it stays with the SAME request (core/VideoDraft.kt CreateIntent). */
    private val intent = com.videomk.app.core.CreateIntent()

    private fun attemptFingerprint(brief: String, options: CreateOptions, photos: List<ByteArray>, libraryMedia: List<String>, deck: String?, dictationIds: List<String>, clipIds: List<String> = emptyList(), libraryChoices: Map<String, com.videomk.app.core.LibraryChoice> = emptyMap(), inputs: List<com.videomk.app.core.QueueInput> = emptyList()): String {
        val md = java.security.MessageDigest.getInstance("SHA-256")
        md.update(listOf(Brief.normalized(brief), options.toString(), libraryMedia.joinToString(","), deck.orEmpty(), dictationIds.joinToString(","), clipIds.joinToString(","), libraryChoices.entries.joinToString(",") { "${it.key}:${it.value.wireStart}:${it.value.sound}" }).joinToString("\u0000").toByteArray())
        photos.forEach { md.update(it) }
        inputs.forEach { md.update(((it.file?.name ?: "") + "|" + (it.file?.length() ?: 0) + "|" + (it.serverId ?: "")).toByteArray()); it.bytes?.let { b -> md.update(b) } }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    /** "Try again" on a request that could not be sent (or a tap on one that is waiting): the SAME saved request goes on from where it stopped; what is already up is not sent again. */
    fun retry(id: String) {
        val p = _state.value.pending.firstOrNull { it.id == id } ?: return
        if (waitingJobs.containsKey(id)) { viewModelScope.launch(Dispatchers.IO) { runner.retryWaits(id) }; return }   // R253: the videos that did not upload start again; what is up stays up
        setPendingState(id, if (p.photoCount > 0) PendingVideo.State.Uploading(0, p.photoCount) else PendingVideo.State.Sending)
        viewModelScope.launch { send(id, retry = true) }
    }

    /** R293: "Try now" on a request that is waiting for its next try after a problem on our side: the SAME saved request is sent at once (the planned wait is skipped; what is up stays up; the tries it already used still count). */
    fun tryNow(id: String) {
        val p = _state.value.pending.firstOrNull { it.id == id } ?: return
        if (p.state !is PendingVideo.State.Retrying) return
        if (waitingJobs.containsKey(id)) { viewModelScope.launch(Dispatchers.IO) { runner.tryNowWaits(id) }; return }   // R294: phone videos waiting for their next automatic try: each wait is skipped
        setPendingState(id, PendingVideo.State.Retrying(0))   // "Trying again…" at once
        viewModelScope.launch { send(id, retry = true) }
    }

    /**
     * "Try again" on a video the server could not finish: the SAME video starts again on the server with everything it was made with (every photo, option, language,
     * watermark): no new row, nothing resent from the phone. An older server without the route: only a video known to have had no attachments is asked for again the old
     * way; any other is never rebuilt without its photos (that is how a 60-photo video once came back with none): the person is told instead.
     */
    fun setPurchases(p: com.videomk.app.core.PurchasesInfo) { if (_state.value.purchases != p) update { it.copy(purchases = p) } }
    fun setRecovery(caps: com.videomk.app.core.VideoRecoveryCaps?) { val on = caps?.available == true; if (_state.value.recoveryAvailable != on) update { it.copy(recoveryAvailable = on) } }

    /** What a failed card says and offers (the pure rules are [FailedCardPresentation]). */
    fun failedCard(video: VideoItem, state: AppState = _state.value, nowMillis: Long = clock()): FailedCardPresentation =
        FailedCardPresentation.make(video, state.recoveryAvailable, video.id in state.resumeRefused, state.briefs[video.id], state.minutes[video.id], nowMillis, video.id in state.retryRefused)

    /** The failed card's main button: Continue (the same video goes on from what is already made, free) or Start again (the old retry route, charged like a new video). */
    fun primaryAction(video: VideoItem) {
        when (failedCard(video).primary) {
            FailedCardPresentation.Primary.Resume -> resume(video)
            FailedCardPresentation.Primary.StartAgain -> tryAgain(video)
            FailedCardPresentation.Primary.Edit, FailedCardPresentation.Primary.None -> Unit   // Edit opens Create from the card itself
        }
    }

    /** The row turns into the making card at once; it keeps its name, length and shape, and drops what only a failed card has. */
    private fun markRunning(id: String) = update { s ->
        s.copy(videos = s.videos.map { v ->
            if (v.id != id) v else v.copy(status = VideoStatus.Running(VideoStatus.Stage.Starting), canRetry = null, resumable = null, failedStage = null, resumesLeft = null,
                requestedMinutes = v.requestedMinutes ?: v.durationSeconds?.let { it / 60 }, requestedAspect = v.requestedAspect ?: v.aspect)
        })
    }

    /**
     * "Continue from where it stopped": the SAME video, no charge, nothing sent from the phone. The row turns into the making card at once and the usual polling carries on.
     * If the server says it cannot continue (nothing stored to continue from, or it was continued as many times as allowed) its words are shown and the card offers "Start again".
     */
    fun resume(video: VideoItem) {
        val b = backend ?: return
        if (video.id in _state.value.retrying) return
        update { it.copy(retrying = it.retrying + video.id) }
        viewModelScope.launch {
            try {
                when (val r = b.resumeVideo(video.id)) {
                    is ResumeResult.Resumed, ResumeResult.AlreadyRunning -> { markRunning(video.id); refresh() }
                    is ResumeResult.CannotContinue -> { update { it.copy(retryNotice = r.message, resumeRefused = it.resumeRefused + video.id, retryRefused = if (r.friendly || video.retryKind != null) it.retryRefused + video.id else it.retryRefused) }; refresh() }
                    is ResumeResult.Refused -> if (r.code == "ai_consent_required" && consent != null) {   // R269: ask, and go on when the person agrees (after this call has ended)
                        consent.serverRefused(); viewModelScope.launch { if (consent.request()) resume(video) }
                    } else { update { it.copy(retryNotice = r.message, retryRefused = if (r.friendly || video.retryKind != null) it.retryRefused + video.id else it.retryRefused) }; refresh() }
                    ResumeResult.Unsupported -> update { it.copy(retryNotice = Txt.s(R.string.failed_resume_unavailable), resumeRefused = it.resumeRefused + video.id) }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError.Unauthorized) {
                signOut()
            } catch (e: ApiError) {
                update { it.copy(retryNotice = e.message) }
            } catch (e: Exception) {
                update { it.copy(retryNotice = ApiError.Server.message) }
            } finally {
                update { it.copy(retrying = it.retrying - video.id) }
            }
        }
    }

    fun tryAgain(video: VideoItem) {
        val b = backend ?: return
        if (video.id in _state.value.retrying) return
        update { it.copy(retrying = it.retrying + video.id) }
        viewModelScope.launch {
            try {
                when (val r = b.retryVideo(video.id)) {
                    is RetryResult.Started, RetryResult.AlreadyRunning -> {
                        markRunning(video.id)   // the row turns into the making card at once
                        refresh()
                        if (r is RetryResult.Started && r.unusable > 0) update { it.copy(retryNotice = Txt.n(R.plurals.retry_photos_unusable, r.unusable, r.unusable)) }
                    }
                    RetryResult.Unsupported -> {
                        val brief = _state.value.briefs[video.id]
                        if (attachments[video.id] == 0 && brief != null && video.id !in _state.value.deckVideos) submit(brief, CreateOptions(_state.value.minutes[video.id] ?: CreateOptions.DEFAULT_MINUTES))
                        else update { it.copy(retryNotice = Txt.s(R.string.retry_unavailable)) }
                    }
                    is RetryResult.Refused -> if (r.code == "ai_consent_required" && consent != null) {   // R269: the same for Try again
                        consent.serverRefused(); viewModelScope.launch { if (consent.request()) tryAgain(video) }
                    } else { update { it.copy(retryNotice = r.message, retryRefused = if (r.friendly || video.retryKind != null) it.retryRefused + video.id else it.retryRefused) }; refresh() }   // R199: a refusal with its friendly sentence ends the retry: the card keeps only Remove
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError.Unauthorized) {
                signOut()
            } catch (e: ApiError) {
                if (e is ApiError.InsufficientCredits) refreshWallet()
                update { it.copy(retryNotice = e.message) }
            } catch (e: Exception) {
                update { it.copy(retryNotice = ApiError.Server.message) }
            } finally {
                update { it.copy(retrying = it.retrying - video.id) }
            }
        }
    }

    /**
     * "Delete" on a finished video and "Remove" on one that did not finish: the card leaves the list at once and "Deleted · Undo" shows for six seconds. The server is
     * asked only when that time is over (it has no bin: once asked, the video and its files are gone). Undo before that puts the card back and nothing was sent.
     */
    fun delete(video: VideoItem) {
        backend ?: return
        if (video.id in _state.value.hidden) return
        update { it.copy(hidden = it.hidden + video.id) }
        undo.offer(Txt.s(R.string.common_deleted), commit = { deleteNow(video) }, undo = { update { it.copy(hidden = it.hidden - video.id) } })
    }

    /** Kept for the callers of the older name. */
    fun removeFailed(video: VideoItem) = delete(video)

    private suspend fun deleteNow(video: VideoItem) {
        val b = backend ?: return
        fun putBack(message: String) = update { it.copy(hidden = it.hidden - video.id, retryNotice = message) }
        try {
            if (b.deleteVideo(video.id)) update { s -> s.copy(videos = s.videos.filterNot { it.id == video.id }, hidden = s.hidden - video.id) }
            else putBack(Txt.s(R.string.retry_remove_unavailable))
        } catch (e: CancellationException) {
            update { it.copy(hidden = it.hidden - video.id) }; throw e
        } catch (e: ApiError.Unauthorized) {
            signOut()
        } catch (e: ApiError) {
            putBack(e.message); refresh()   // "being made" or "an edit is rendering": the card is back and says why
        } catch (e: Exception) {
            putBack(ApiError.Server.message)
        }
    }

    /**
     * "Cancel video" while it is being made: the server stops it and gives the credits of this attempt back. The card turns into the cancelled one at once and the
     * bar says how many credits came back. A video that finished meanwhile is simply shown as what it is now.
     */
    fun cancel(video: VideoItem) {
        val b = backend ?: return
        if (video.id in _state.value.cancelling) return
        update { it.copy(cancelling = it.cancelling + video.id) }
        viewModelScope.launch {
            try {
                when (val r = b.cancelVideo(video.id)) {
                    is com.videomk.app.core.CancelResult.Cancelled -> {
                        update { s -> s.copy(videos = s.videos.map { if (it.id == video.id) it.copy(status = VideoStatus.Cancelled, making = null) else it }, stageSince = s.stageSince - video.id) }
                        undo.say(if (r.refunded > 0) Txt.n(R.plurals.cancel_done_credits, r.refunded, r.refunded) else Txt.s(R.string.cancel_done))
                        refreshWallet(); refresh()
                    }
                    is com.videomk.app.core.CancelResult.NotCancellable -> { refresh(); update { it.copy(retryNotice = r.message) } }
                    com.videomk.app.core.CancelResult.Unsupported -> update { it.copy(retryNotice = Txt.s(R.string.cancel_unavailable)) }
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError.Unauthorized) {
                signOut()
            } catch (e: ApiError) {
                update { it.copy(retryNotice = e.message) }
            } catch (e: Exception) {
                update { it.copy(retryNotice = ApiError.Server.message) }
            } finally {
                update { it.copy(cancelling = it.cancelling - video.id) }
            }
        }
    }

    /**
     * R277: "Get my credits back" for a finished experimental video, once per account (the server decides). One call; the answer is said once ("Done. 3 credits are back..." or the server's own
     * sentence), the list item turns into the refunded one and the balance is read again. A second tap, a second device or a repeat after a lost answer is harmless: the server answers the same numbers.
     */
    fun takeRefund(video: VideoItem) {
        val b = backend ?: return
        if (_state.value.refundBusy) return
        update { it.copy(refundBusy = true) }
        viewModelScope.launch {
            try {
                when (val r = b.experimentalRefund(video.id)) {
                    is com.videomk.app.core.RefundResult.Done -> {
                        val at = r.at ?: java.time.Instant.now().toString()
                        update { s -> s.copy(refundUsed = com.videomk.app.core.RefundUsed(at, r.credits), videos = s.videos.map { if (it.id == video.id) it.copy(experimentalRefund = com.videomk.app.core.VideoRefund.Refunded(r.credits, at)) else it }) }
                        undo.say(r.message ?: Txt.n(R.plurals.xref_done, r.credits))   // R412: the server's sentence names what was used; the app's own line only without one
                        refreshWallet(); refresh()
                    }
                    is com.videomk.app.core.RefundResult.Refused -> {
                        update { s -> s.copy(videos = s.videos.map { if (it.id == video.id) it.copy(experimentalRefund = null) else it }) }   // not on offer any more: the row goes
                        undo.say(r.message)
                    }
                    com.videomk.app.core.RefundResult.Unsupported -> undo.say(Txt.s(R.string.xref_error))
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError.Unauthorized) {
                signOut()
            } catch (e: ApiError) {
                undo.say(e.message)
            } catch (e: Exception) {
                undo.say(Txt.s(R.string.xref_error))
            } finally {
                update { it.copy(refundBusy = false) }
            }
        }
    }

    /** A request that failed before the server took it: its card can be removed, with the same undo (the request and its photos are kept until the time is over). */
    fun removePending(id: String) {
        val p = _state.value.pending.firstOrNull { it.id == id } ?: return
        hiddenPending += id
        update { s -> s.copy(pending = s.pending.filterNot { it.id == id }) }
        undo.offer(Txt.s(R.string.common_deleted), commit = { hiddenPending -= id; dismissPending(id) }, undo = { hiddenPending -= id; update { s -> if (s.pending.any { it.id == id }) s else s.copy(pending = listOf(runner.job(id)?.toPending() ?: p) + s.pending) } })
    }

    /** R253 (spec 3.15): "Skip them" on a card whose phone videos did not upload: the video is made with the rest. */
    fun skipFailedVideos(id: String) { viewModelScope.launch(Dispatchers.IO) { runner.skipFailedWaits(id) } }

    fun dismissRetryNotice() = update { it.copy(retryNotice = null) }

    /** [keepWaits]: the draft on Create still owns the phone videos the request was waiting for (a refusal Create reads in place): they go on uploading. */
    fun dismissPending(id: String, keepWaits: Boolean = false) {
        restoreData.remove(id)
        staged.remove(id)
        waitingJobs.remove(id); waitSignature.remove(id)
        runner.remove(id, cancelWaits = !keepWaits)   // the saved request, its photos and its next planned try
        update { s -> s.copy(pending = s.pending.filterNot { it.id == id }) }
    }

    private fun setPendingState(id: String, state: PendingVideo.State) =
        update { s -> s.copy(pending = s.pending.map { if (it.id == id) it.copy(state = state) else it }) }


    /** R293: the request's card, with "Sign in to continue" when nobody is signed in on the phone. */
    private fun com.videomk.app.core.QueuedCreate.card(): PendingVideo = toPending(media, signedIn = _state.value.phase != Phase.SignedOut)

    /** What the queue says about a request becomes its card. */
    private fun onQueueChanged(job: com.videomk.app.core.QueuedCreate) {
        if (job.waits.isNotEmpty()) waitingJobs[job.id] = job else { waitingJobs.remove(job.id); waitSignature.remove(job.id) }
        if (job.id in hiddenPending) return
        if (job.status == com.videomk.app.core.QueueStatus.Accepted) return   // the Accepted event carries the rest
        update { s ->
            val shown = s.pending.firstOrNull { it.id == job.id }
            val card = job.card().let { if (shown != null) it.copy(createdAtMillis = shown.createdAtMillis) else it }
            s.copy(pending = if (shown != null) s.pending.map { if (it.id == job.id) card else it } else listOf(card) + s.pending)
        }
    }

    /** The server took the request: its video's id replaces the card once the list shows it. */
    private fun onQueueAccepted(job: com.videomk.app.core.QueuedCreate, started: com.videomk.app.core.StartedVideo?) {
        val videoId = job.videoId ?: return
        if (job.firstVideo || started?.firstVideo == true) { firstRun.addFirst(videoId); update { it.copy(firstVideoIds = it.firstVideoIds + videoId) } }   // R196: the reveal and the second-video chip belong to this video
        val wasDeck = job.deck != null
        waitingJobs.remove(job.id); waitSignature.remove(job.id)
        job.etaSeconds?.takeIf { it > 0 }?.let { etaStore.put(videoId, it, clock()); update { s -> s.copy(etas = s.etas + (videoId to (it to clock()))) } }
        if (job.library.isNotEmpty() || job.clips.isNotEmpty()) update { s -> s.copy(watching = s.watching + videoId) }
        attachments[videoId] = job.files.size + job.library.size + (if (wasDeck) 1 else 0)
        restoreData.remove(job.id)?.let { restoreData[videoId] = it }   // the attachments stay findable by the video's id for "Edit and send again"
        val shownTitle = job.toPending().shownTitle
        if (job.id !in hiddenPending) update { s ->
            val card = job.toPending()
            s.copy(
                briefs = s.briefs + (videoId to shownTitle), minutes = s.minutes + (videoId to job.options.minutes),
                deckVideos = if (wasDeck) s.deckVideos + videoId else s.deckVideos,
                lookNotes = (started?.note ?: job.note)?.let { s.lookNotes + (videoId to it) } ?: s.lookNotes, startedLooks = started?.look?.let { s.startedLooks + (videoId to it) } ?: s.startedLooks,
                pending = if (s.pending.any { it.id == job.id }) s.pending.map { if (it.id == job.id) card.copy(createdAtMillis = it.createdAtMillis) else it } else listOf(card) + s.pending,
            )
        }
        viewModelScope.launch { refresh() }   // also re-reads the credits the video just used
    }

    /**
     * Brings the saved requests back on screen (after a start of the app, a kill, a reboot, a sign-in) and sends the ones that were not finished. Called once per sign-in.
     * Requests the server accepted long ago whose video never showed up in the list are forgotten after a week.
     */
    suspend fun restoreQueue() {
        val jobs = withContext(Dispatchers.IO) { runner.jobs() }
        val week = 7L * 24 * 3600 * 1000
        for (j in jobs) {
            if (j.status == com.videomk.app.core.QueueStatus.Accepted && clock() - j.createdAt > week) { runner.forget(j.id); continue }
            if (j.waits.isNotEmpty() && j.status != com.videomk.app.core.QueueStatus.Accepted) waitingJobs[j.id] = j
            if (_state.value.pending.none { it.id == j.id } && j.id !in hiddenPending) {
                update { s -> s.copy(pending = s.pending + j.card().let { if (j.status == com.videomk.app.core.QueueStatus.Sending) it.copy(state = if (j.files.isNotEmpty()) PendingVideo.State.Uploading(j.filesDone, j.files.size) else j.copy(status = com.videomk.app.core.QueueStatus.Waiting).card().state) else it }) }
                if (j.status == com.videomk.app.core.QueueStatus.Accepted && j.videoId != null) update { s -> s.copy(briefs = s.briefs + (j.videoId!! to j.toPending().shownTitle), minutes = s.minutes + (j.videoId!! to j.options.minutes)) }
            }
        }
        if (jobs.any { it.status != com.videomk.app.core.QueueStatus.Accepted && it.status != com.videomk.app.core.QueueStatus.Failed }) runner.resumeAll(ignoreWait = true)
    }

    /**
     * Sends a request through the queue and tells Create how it went: Accepted (also when it will go on by itself: paused, waiting for a retry), or Stopped for a refusal Create still
     * waits for. Everything else ends on the card.
     */
    private suspend fun send(id: String, retry: Boolean = false): SubmitOutcome {
        if (backend == null) { setPendingState(id, PendingVideo.State.Failed(ApiError.Server.message)); return SubmitOutcome.Accepted }
        val signal = saved.remove(id)
        staged[id]?.let { st ->
            try { if (st.inputs.isEmpty()) runner.enqueue(st.job, st.photos, st.meta) else runner.enqueueInputs(st.job, st.photos.mapIndexed { i, b -> com.videomk.app.core.QueueInput(bytes = b, meta = st.meta.getOrNull(i)) } + st.inputs); staged.remove(id) }
            catch (e: CancellationException) { signal?.complete(Unit); throw e }
            catch (e: Exception) { signal?.complete(Unit); setPendingState(id, PendingVideo.State.Failed(Txt.s(R.string.queue_not_saved))); return SubmitOutcome.Accepted }   // the phone is full: the request could not even be saved
        }
        signal?.complete(Unit)
        val result = if (retry) runner.retryNow(id) else runner.run(id)
        if (result == com.videomk.app.core.RunResult.SignedOut) setPendingState(id, PendingVideo.State.SignIn)   // R293: nothing was lost; it goes on after the next sign in, and the card says so
        return when (result) {
            is com.videomk.app.core.RunResult.Accepted, com.videomk.app.core.RunResult.SignedOut, com.videomk.app.core.RunResult.Gone -> SubmitOutcome.Accepted
            is com.videomk.app.core.RunResult.Retry -> {
                if (id in heldAwait && result.job.status == com.videomk.app.core.QueueStatus.Paused) { dismissPending(id, keepWaits = true); SubmitOutcome.Offline(Txt.s(R.string.err_network_create)) }
                else SubmitOutcome.Accepted   // paused or waiting for its next try: the card says so and it goes on by itself
            }
            is com.videomk.app.core.RunResult.Terminal -> {
                val e = result.error
                if (e is ApiError.InsufficientCredits) refreshWallet()
                if (e is ApiError.ConsentRequired) consent?.serverRefused()   // R269: the server wants the consent: the next Create asks (the line on Create says so)
                if (id in held && (e is ApiError.ConsentRequired || e is ApiError.Blocked || e is ApiError.Paused || e is ApiError.Plan || e is ApiError.LibraryClip || e is ApiError.FirstVideoBudget || e is ApiError.PriceChanged || e is ApiError.Template || e is ApiError.MotionUnavailable)) { dismissPending(id, keepWaits = true); SubmitOutcome.Stopped(e) }   // a plan refusal is read on Create, with the draft intact
                else SubmitOutcome.Accepted
            }
        }
    }

    // R196: the reveal and the one-tap second video

    /** The reveal of a first video was shown: never again. */
    fun markRevealed(id: String) { firstRun.markRevealed(id); update { it.copy(revealed = it.revealed + id) } }

    /**
     * "See it as real footage" / "See it as a sketch" on a finished first video: `POST generate {"from_video": id}`. The new video appears on Videos like any other; [onStarted] runs when the
     * server took it. A refusal (today's first-video budget spent, a plain 403, a video that is gone) is said once in plain words and the chip stays for another try.
     */
    fun startSecond(video: VideoItem, onStarted: () -> Unit = {}) {
        val b = backend ?: return
        if (video.id in _state.value.startingSecond || video.id in _state.value.secondStarted) return
        update { it.copy(startingSecond = it.startingSecond + video.id) }
        viewModelScope.launch {
            try {
                val started = b.startFollowUp(video.id)
                firstRun.markSecondStarted(video.id)
                update { it.copy(secondStarted = it.secondStarted + video.id, briefs = it.briefs + (started.videoId to (it.briefs[video.id] ?: video.displayTitle))) }
                refresh()
                onStarted()
            } catch (e: CancellationException) {
                throw e
            } catch (e: ApiError.Unauthorized) {
                signOut()
            } catch (e: ApiError) {
                if (e is ApiError.InsufficientCredits) refreshWallet()
                update { it.copy(retryNotice = com.videomk.app.core.FirstRun.friendly(e)) }
            } catch (e: Exception) {
                update { it.copy(retryNotice = ApiError.Server.message) }
            } finally {
                update { it.copy(startingSecond = it.startingSecond - video.id) }
            }
        }
    }

    // play / edit

    suspend fun playback(id: String) = (backend ?: throw ApiError.Server).playback(id)

    /** W3.2 / W3.3: a reuse or shorts were started from the video screen: read the list now so the new rows show at once. */
    fun refreshSoon() { viewModelScope.launch { try { refresh() } catch (e: CancellationException) { throw e } catch (e: Exception) { } } }

    fun noteEdited() { _editRevision.update { it + 1 } }

    /** The person left the editor while the video was still being re-made: the app keeps watching, so the player and Videos show the new version when it is ready. */
    fun watchEdit(id: String) {
        val b = backend ?: return
        viewModelScope.launch {
            repeat(225) {   // about 15 minutes
                kotlinx.coroutines.delay(POLL_MILLIS)
                val s = try { b.editorSnapshot(id) } catch (e: kotlinx.coroutines.CancellationException) { throw e } catch (e: Exception) { null }
                if (s != null && s.editState != com.videomk.app.core.EditState.Rendering) { noteEdited(); return@launch }
            }
        }
    }

    companion object {
        const val POLL_MILLIS = 4000L
        /** Wait before the one same-key replay of a create whose answer was lost. */
        const val REPLAY_DELAY_MILLIS = 1500L
        /** How long Create stays on "Starting your video" for a request with no photos to send: a quick answer closes it, a refusal is read there. */
        const val HOLD_MILLIS = 8000L
        /** ... and for one with photos still to go up: the card on Videos shows the upload, so Create lets go sooner. */
        const val UPLOAD_HOLD_MILLIS = 900L
        /** A read this recent answers a screen that has just become visible. */
        const val FRESH_MILLIS = 1500L
        const val BACKGROUND_POLL_MILLIS = 15_000L
        const val BACKGROUND_WATCH_MILLIS = 30 * 60_000L
        val SIGN_IN_FAILED: String get() = Txt.s(R.string.auth_sign_in_failed)
        val ACCOUNT_LINK_FAILED: String get() = Txt.s(R.string.auth_account_link_failed)
    }
}
