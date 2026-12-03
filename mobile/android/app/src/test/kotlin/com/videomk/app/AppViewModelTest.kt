package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.AuthService
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.InMemoryTokenStore
import com.videomk.app.core.LibraryEntry
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.FailedCardPresentation
import com.videomk.app.core.ResumeResult
import com.videomk.app.core.RetryResult
import com.videomk.app.core.Tokens
import com.videomk.app.core.VideoItem
import com.videomk.app.core.VideoStatus
import com.videomk.app.ui.AppState
import com.videomk.app.ui.AppViewModel
import com.videomk.app.core.SignInProvider
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.async
import com.videomk.app.ui.LoadState
import com.videomk.app.ui.Phase
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.time.Instant

@OptIn(ExperimentalCoroutinesApi::class)
class AppViewModelTest {
    private val mainDispatcher = UnconfinedTestDispatcher()
    private lateinit var backend: FakeBackend
    private lateinit var server: MockWebServer
    private lateinit var store: InMemoryTokenStore
    private val signedOut = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    private var now = 1_000_000L
    private var undoMillis = 60L
    private lateinit var undo: com.videomk.app.core.UndoCenter

    @Before fun setUp() {
        Dispatchers.setMain(mainDispatcher)
        backend = FakeBackend(); server = MockWebServer().apply { start() }; store = InMemoryTokenStore()
    }
    @After fun tearDown() { Dispatchers.resetMain(); server.close() }

    private fun vm(signedIn: Boolean = true): AppViewModel {
        if (signedIn) store.save(Tokens(fakeJwt(email = "me@example.com"), "a", "r", Instant.now().plusSeconds(3000)))
        val auth = AuthService(configFor(server), store, OkHttpClient())
        undo = com.videomk.app.core.UndoCenter(kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + Dispatchers.Default), windowMillis = undoMillis)
        return AppViewModel(backend, auth, configFor(server), signedOut, clock = { now }, pollMillis = 40, undoCenter = undo)
    }

    private fun AppViewModel.await(pred: (AppState) -> Boolean) = runBlocking { withTimeout(5000) { state.first(pred) } }

    @Test fun `start decides the phase from the stored session`() {
        val a = vm(); a.start(); assertEquals(Phase.SignedIn("me@example.com"), a.await { it.phase != Phase.Launching }.phase)
        val b = vm(signedIn = false).also { store.clear() }; b.start(); assertEquals(Phase.SignedOut, b.await { it.phase != Phase.Launching }.phase)
    }

    @Test fun `start does its work once however many times the activity is recreated`() {
        var seeds = 0
        val a = vm(); repeat(5) { a.start(seed = { seeds++ }) }   // five rotations
        a.await { it.phase != Phase.Launching }
        assertEquals(1, seeds); assertEquals(1, a.startCount)
    }

    @Test fun `without a configuration the app says not configured instead of crashing`() {
        val a = AppViewModel(null, null, null, signedOut); a.start()
        assertEquals(Phase.NotConfigured, a.state.value.phase)
        assertNull(a.beginSignIn())
    }

    @Test fun `refresh loads videos and credits, and tracks stage changes and completions`() = runBlocking {
        backend.videos = listOf(VideoItem("v1", VideoStatus.Running(VideoStatus.Stage.Writing)))
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        a.refresh()
        assertEquals(LoadState.Loaded, a.state.value.loadState); assertEquals(5, a.state.value.wallet!!.balance)
        assertEquals(1_000_000L, a.state.value.stageSince["v1"]!!.sinceMillis)
        now += 5000
        a.refresh()
        assertEquals(1_000_000L, a.state.value.stageSince["v1"]!!.sinceMillis)   // same stage: the clock keeps running
        backend.videos = listOf(VideoItem("v1", VideoStatus.Running(VideoStatus.Stage.Rendering)))
        a.refresh(); assertEquals(1_005_000L, a.state.value.stageSince["v1"]!!.sinceMillis)
        backend.videos = listOf(VideoItem("v1", VideoStatus.Complete))
        a.refresh(); assertEquals(1, a.state.value.completions); assertTrue(a.state.value.stageSince.isEmpty())
        a.refresh(); assertEquals(1, a.state.value.completions)   // not counted twice
    }

    @Test fun `a first load that fails shows an error, a later failure keeps the list and flags offline`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.listError = ApiError.Network
        a.refresh()
        assertTrue(a.state.value.loadState is LoadState.Failed); assertTrue(a.state.value.offline)
        backend.listError = null; backend.videos = listOf(VideoItem("v1", VideoStatus.Complete))
        a.refresh(); assertEquals(LoadState.Loaded, a.state.value.loadState); assertFalse(a.state.value.offline)
        backend.listError = ApiError.Network
        a.refresh()
        assertEquals(LoadState.Loaded, a.state.value.loadState); assertEquals(1, a.state.value.videos.size); assertTrue(a.state.value.offline)
    }

    @Test fun `an expired session during refresh signs the user out and clears everything`() = runBlocking {
        backend.videos = listOf(VideoItem("v1", VideoStatus.Complete))
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }; a.refresh()
        backend.listError = ApiError.Unauthorized
        a.refresh()
        assertEquals(Phase.SignedOut, a.state.value.phase); assertTrue(a.state.value.videos.isEmpty()); assertNull(store.load())
    }

    @Test fun `the backend's signed-out event signs out too`() {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        signedOut.tryEmit(Unit)
        assertEquals(Phase.SignedOut, a.state.value.phase)
    }

    @Test fun `submitting adds a placeholder at once, then the accepted video takes its place`() = runBlocking {
        backend.videos = emptyList()
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.videos = listOf(VideoItem("new-video", VideoStatus.Running(VideoStatus.Stage.Starting)))
        a.submit("  Explain   rainbows please ", CreateOptions(minutes = 1.0))
        assertEquals("Explain rainbows please", backend.startCalls.single().first)
        // after the request was accepted and the list refreshed, the placeholder is gone and the server's row is there
        val entries = a.state.value.entries
        assertEquals(listOf("new-video"), entries.map { it.id }); assertTrue(entries[0] is LibraryEntry.Video)
        assertEquals("Explain rainbows please", a.state.value.briefs["new-video"]); assertEquals(1.0, a.state.value.minutes["new-video"]!!, 0.0)
        assertTrue(a.state.value.pending.isEmpty())
    }

    // ---- R192: fire and forget

    @Test fun `a request handed over in the background is accepted at once, shows its card, and the send goes on without any screen`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.videos = listOf(VideoItem("new-video", VideoStatus.Running(VideoStatus.Stage.Starting), preparing = true))
        val hold = kotlinx.coroutines.CompletableDeferred<Unit>(); backend.uploadHang = hold   // the photos are still going up when the person leaves
        val r = a.submitStart("A video of my cat at the beach", CreateOptions(), listOf(byteArrayOf(1)), emptyList(), listOf("L1"), libraryChoices = mapOf("L1" to com.videomk.app.core.LibraryChoice(2.0, true)), holdMillis = 0)
        assertEquals(com.videomk.app.core.SubmitOutcome.Accepted, r)                                             // Create can close now (the photos are still going up: the card shows it)
        val p = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Uploading(0, 1), p.state); assertTrue(backend.startCalls.isEmpty())    // "Sending your files, 1 of 1" on the Videos card
        hold.complete(Unit)                                                                                       // nobody is on the Create screen any more: the send finishes by itself
        assertEquals(1, backend.startCalls.size); assertEquals(listOf(listOf("L1")), backend.startLibrary)
        assertEquals(listOf("new-video"), a.state.value.entries.map { it.id }); assertTrue(a.state.value.pending.isEmpty())
        assertTrue(a.state.value.videos.single().preparing)                                                       // "Getting your videos ready"
    }

    @Test fun `a refusal after the screen has closed ends on the card in plain words, and the one that would fail again is edited, never sent again as it was`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.TooManyVideos(6)
        a.submitStart("A video of my cat at the beach", CreateOptions(), emptyList(), emptyList(), listOf("L1"), holdMillis = 0)
        val f = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Failed("A video can use up to 6 photos and videos together. Remove some and send it again.", editable = true), f.state)
        assertEquals("A video of my cat at the beach", a.editPending(f.id)?.prompt); assertEquals(1, a.state.value.pending.size)   // Create opens with the words; R287: the card (and the saved request) stays until the new request is saved
        a.dismissPending(f.id)   // what the hand-over does once Create's new request is saved (see EditAgainFromSavedTest)
        backend.startError = ApiError.Server
        a.submitStart("Another video of the beach", CreateOptions(), holdMillis = 0)
        assertTrue(a.state.value.pending.single().state is PendingVideo.State.Retrying)      // R205: a hiccup is waited out and tried again by itself; only after its tries run out is it "Couldn't send" with Try again. R293: the card says so ("A problem on our side. Trying again in 15 seconds")
    }

    @Test fun `Edit and send again brings the attachments back - library items, clips and the photos still held in memory`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        val item = com.videomk.app.core.MediaPhoto("L1", null, "2026-11-29", null, 1, 1, 1, null, kind = com.videomk.app.core.MediaKind.Video)
        val clip = com.videomk.app.core.ClipEntry("e1", phase = com.videomk.app.core.ClipPhase.Ready, serverId = "c1")
        val snap = com.videomk.app.core.RestoreSnapshot(listOf(item), mapOf("L1" to com.videomk.app.core.LibraryChoice(2.0, true)), listOf(clip))
        backend.startError = ApiError.TooManyVideos(6)
        a.submitStart("Six clips of the fun fair", CreateOptions(), listOf(byteArrayOf(7)), listOf(null), listOf("L1"), clipIds = listOf("c1"), restore = snap, holdMillis = 0)
        val f = a.state.value.pending.single()
        val again = a.editPending(f.id)!!
        assertEquals("Six clips of the fun fair", again.prompt)
        assertEquals(listOf("L1"), again.restore.library.map { it.id }); assertEquals(2.0, again.restore.libraryChoices["L1"]!!.start, 0.0)
        assertEquals(listOf("c1"), again.restore.clips.map { it.serverId }); assertEquals(1, again.restore.photos.size); assertTrue(again.restore.photos[0].data.contentEquals(byteArrayOf(7)))
        assertEquals(1, a.state.value.pending.size)   // R287: kept until Create has sent the new request
    }

    @Test fun `a request the server accepted keeps its attachments for a refused video's Edit and send again, and a request without any leaves nothing`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        val item = com.videomk.app.core.MediaPhoto("L1", null, "2026-11-29", null, 1, 1, 1, null)
        a.submitStart("A video of my cat at the beach", CreateOptions(), emptyList(), emptyList(), listOf("L1"), restore = com.videomk.app.core.RestoreSnapshot(listOf(item)), holdMillis = 0)
        val id = backend.newVideoId
        assertEquals(listOf("L1"), a.restoreFor(id).library.map { it.id })
        a.submitStart("Another video of the beach", CreateOptions(), holdMillis = 0)
        assertTrue(a.restoreFor("unknown-video").isEmpty)
    }

    @Test fun `a lost answer in the background is replayed once with the same request id, like the screen did`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Network; backend.startErrorOnce = true
        a.submitStart("Explain rainbows please", CreateOptions(), holdMillis = 0)
        mainDispatcher.scheduler.advanceUntilIdle()   // the replay waits 1.5 s inside the app's own scope (virtual time here)
        assertEquals(2, backend.startCalls.size); assertEquals(1, backend.startCalls.map { it.second }.toSet().size); assertTrue(a.state.value.pending.none { it.state is PendingVideo.State.Failed })
    }

    @Test fun `a quick refusal is still read on Create with the draft intact, but one that comes after Create let go ends on the card and never removes it`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Blocked("We can't make this one.")
        val quick = a.submitStart("A request the safety gate refuses", CreateOptions(), holdMillis = 5000)
        assertEquals(com.videomk.app.core.SubmitOutcome.Stopped(ApiError.Blocked("We can't make this one.")), quick); assertTrue(a.state.value.pending.isEmpty())
        val hold = kotlinx.coroutines.CompletableDeferred<Unit>(); backend.uploadHang = hold
        val late = a.submitStart("Another request the gate refuses", CreateOptions(), listOf(byteArrayOf(1)), holdMillis = 0)   // Create let go while the photos were going up
        assertEquals(com.videomk.app.core.SubmitOutcome.Accepted, late)
        hold.complete(Unit)
        val f = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Failed("We can't make this one.", editable = true), f.state)   // a card with Edit and send again, not a request that vanished
    }

    @Test fun `create waits for generate and a blocked answer leaves no card and nothing charged`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Blocked("We can't make this one.")
        val r = a.submitAwait("A request the safety gate refuses", CreateOptions())
        assertEquals(com.videomk.app.core.SubmitOutcome.Stopped(ApiError.Blocked("We can't make this one.")), r)
        assertTrue(a.state.value.pending.isEmpty())
        assertEquals(com.videomk.app.core.CreateStop.Blocked("We can't make this one."), com.videomk.app.core.CreateErrors.fromGenerate((r as com.videomk.app.core.SubmitOutcome.Stopped).error))
    }

    @Test fun `a paused answer from generate carries the retry time and leaves no card`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Paused("Paused for now.", 3600)
        val r = a.submitAwait("Anything at all please", CreateOptions()) as com.videomk.app.core.SubmitOutcome.Stopped
        assertEquals(com.videomk.app.core.CreateStop.Paused("Paused for now.", 3600), com.videomk.app.core.CreateErrors.fromGenerate(r.error))
        assertTrue(a.state.value.pending.isEmpty())
    }

    @Test fun `offline at create keeps the draft with an offline outcome, no failed card, and tapping again reuses the request id`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Network
        val r = a.submitAwait("Explain rainbows please", CreateOptions(), listOf(byteArrayOf(1)))
        assertEquals(com.videomk.app.core.SubmitOutcome.Offline(com.videomk.app.core.Txt.s(com.videomk.app.R.string.err_network_create)), r)
        assertTrue(a.state.value.pending.isEmpty())
        // the first try was replayed once with the same key (the answer may have been lost, the server then returns the same video)
        assertEquals(2, backend.startCalls.size)
        assertEquals(1, backend.startCalls.map { it.second }.toSet().size)
        backend.startError = null
        assertEquals(com.videomk.app.core.SubmitOutcome.Accepted, a.submitAwait("Explain rainbows please", CreateOptions(), listOf(byteArrayOf(1))))
        assertEquals(3, backend.startCalls.size)
        assertEquals("a manual retry of the same create must reuse the request id", 1, backend.startCalls.map { it.second }.toSet().size)
    }

    @Test fun `a lost answer is recovered by the same-key replay without telling the user`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Network
        backend.startErrorOnce = true   // only the first call fails: the request got through, the answer did not
        assertEquals(com.videomk.app.core.SubmitOutcome.Accepted, a.submitAwait("Explain rainbows please", CreateOptions()))
        assertEquals(2, backend.startCalls.size)
        assertEquals(1, backend.startCalls.map { it.second }.toSet().size)
    }

    @Test fun `a different create after a network failure gets a new request id`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Network
        a.submitAwait("Explain rainbows please", CreateOptions())
        backend.startError = null
        a.submitAwait("Explain clouds please", CreateOptions())
        assertEquals(2, backend.startCalls.map { it.second }.toSet().size)
    }

    @Test fun `the request id follows the length so the same chip keeps it after a network failure and any other chip gets a new one`() = runBlocking {
        val chips = listOf(0.25, 0.5, 0.75, 1.0, 2.0, 3.0, 5.0, 8.0, 12.0)
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        for (m in chips) {
            // a network failure for this chip: the first try and its one replay share a key
            backend.startCalls.clear(); backend.startOptions.clear()
            backend.startError = ApiError.Network
            a.submitAwait("Explain rainbows please", CreateOptions(minutes = m))
            assertEquals("chip $m is what was sent", setOf(m), backend.startOptions.map { it.minutes }.toSet())
            val id = backend.startCalls.map { it.second }.toSet().single()
            // another length is another request: new key
            backend.startCalls.clear(); backend.startError = null
            val other = chips.first { it != m }
            a.submitAwait("Explain rainbows please", CreateOptions(minutes = other))
            assertTrue("another length ($other) never reuses the key of $m", backend.startCalls.map { it.second }.none { it == id })
            // the same length again after a failure reuses the key
            backend.startCalls.clear(); backend.startError = ApiError.Network
            a.submitAwait("Explain rainbows please", CreateOptions(minutes = m))
            val again = backend.startCalls.map { it.second }.toSet().single()
            backend.startCalls.clear(); backend.startError = null
            a.submitAwait("Explain rainbows please", CreateOptions(minutes = m))
            assertEquals("the same chip $m reuses the key after a failure", setOf(again), backend.startCalls.map { it.second }.toSet())
        }
    }

    @Test fun `an accepted create returns Accepted and a server hiccup is waited out on the card, never shown as a failure at once`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        assertEquals(com.videomk.app.core.SubmitOutcome.Accepted, a.submitAwait("Explain rainbows please", CreateOptions()))
        backend.startError = ApiError.Server
        assertEquals(com.videomk.app.core.SubmitOutcome.Accepted, a.submitAwait("Explain clouds please", CreateOptions()))
        assertTrue(a.state.value.pending.filter { it.acceptedVideoId == null }.single().state is PendingVideo.State.Retrying)   // R205: tried again by itself. R293: and the card says why ("A problem on our side...")
    }

    @Test fun `photos are uploaded first and their ids go into the request`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        a.submit("Tell the story of my trip", CreateOptions(), listOf(byteArrayOf(1), byteArrayOf(2), byteArrayOf(3)))
        assertEquals(3, backend.uploadCalls); assertEquals(listOf("media0", "media1", "media2"), backend.startCalls.single().third)   // R205: one file at a time, each with its own id
    }

    @Test fun `what was read from each photo goes into the request keyed by the uploaded ids`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        a.submit("Tell the story of my trip", CreateOptions(), listOf(byteArrayOf(1), byteArrayOf(2)), listOf(com.videomk.app.core.PhotoMeta("2025-01-02T03:04:05", 48.86, 2.29), null))
        assertEquals(setOf("media0"), backend.startMeta.single()!!.keys)
        a.submit("A brief about photos with nothing", CreateOptions(), listOf(byteArrayOf(1)))
        assertEquals(null, backend.startMeta.last())
    }

    @Test fun `a failed request stays as a row with the reason, and retry sends the same request id (no second video)`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Quota("Daily limit reached")
        a.submit("A perfectly fine brief", CreateOptions())
        val failed = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Failed("Daily limit reached"), failed.state)
        assertEquals(1, a.state.value.entries.size)
        backend.startError = null
        a.retry(failed.id)
        assertEquals(2, backend.startCalls.size); assertEquals(failed.id, backend.startCalls[0].second); assertEquals(failed.id, backend.startCalls[1].second)
    }

    @Test fun `a lost connection during the upload pauses the card and keeps the photos, and a retry needs no new selection`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.uploadError = ApiError.Network
        a.submit("A brief about my photos", CreateOptions(), listOf(byteArrayOf(1), byteArrayOf(2)))
        val p = a.state.value.pending.single()
        assertEquals(PendingVideo.State.Paused, p.state); assertEquals(2, p.photoCount); assertTrue(backend.startCalls.isEmpty())   // R205: "Paused: no connection", not a failure
        backend.uploadError = null
        a.retry(p.id)
        assertEquals(listOf("media0", "media1"), backend.startCalls.single().third)
    }

    @Test fun `not enough credits is reported on the row and the balance is re-read`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.InsufficientCredits(0, 3); backend.wallet = backend.wallet.copy(balance = 0)
        a.submit("A brief that costs too much", CreateOptions())
        assertTrue((a.state.value.pending.single().state as PendingVideo.State.Failed).message.contains("needs 3 credits"))
        assertEquals(0, a.state.value.wallet!!.balance)
    }

    @Test fun `dismissing a failed row removes it`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Server
        a.submit("A brief that fails to send", CreateOptions())
        a.dismissPending(a.state.value.pending.single().id)
        assertTrue(a.state.value.pending.isEmpty())
    }

    @Test fun `a stray sign-in redirect is ignored and the sign-in flow reports failure`() = runBlocking {
        val a = vm(signedIn = false); a.start(); a.await { it.phase == Phase.SignedOut }
        a.onAuthCallback("com.videomk.app://auth/callback?code=x&state=y")   // nothing pending
        assertEquals(Phase.SignedOut, a.state.value.phase); assertEquals(0, server.requestCount)
        val url = a.beginSignIn()!!
        assertTrue(a.state.value.isSigningIn); assertNull(a.beginSignIn())   // a second tap does not start a second sign-in
        a.onAuthCallback("com.videomk.app://auth/callback?code=x&state=WRONG")
        val s = a.await { !it.isSigningIn }
        assertEquals(AppViewModel.SIGN_IN_FAILED, s.signInError); assertEquals(Phase.SignedOut, s.phase)
        assertTrue(url.toString().contains("code_challenge"))
        a.beginSignIn(); a.signInAbandoned(); assertFalse(a.state.value.isSigningIn); assertNull(a.state.value.signInError)
    }

    @Test fun `the already-found-entry error opens the same provider page once more, keeps the spinner and the second one shows a message`() = runBlocking {
        val a = vm(signedIn = false); a.start(); a.await { it.phase == Phase.SignedOut }
        val first = a.beginSignIn(SignInProvider.Google)!!
        assertEquals(SignInProvider.Google, a.state.value.signInProvider)
        val quirk = "error=invalid_request&error_description=Already+found+an+entry+for+username+Google_1"
        val next = async { a.browserRequests.first() }
        kotlinx.coroutines.yield()
        a.onAuthCallback("com.videomk.app://auth/callback?$quirk&state=${first.queryParameter("state")}")
        val retry = kotlinx.coroutines.withTimeout(5000) { next.await() }
        assertEquals("Google", retry.queryParameter("identity_provider")); assertTrue(a.state.value.isSigningIn)
        a.onAuthCallback("com.videomk.app://auth/callback?$quirk&state=${retry.queryParameter("state")}")
        val s = a.await { !it.isSigningIn }
        assertEquals(AppViewModel.ACCOUNT_LINK_FAILED, s.signInError); assertEquals(Phase.SignedOut, s.phase)
    }

    // ---- "Try again" reuses the failed video (docs/CREATE_API.md, "Retry a video")

    private fun failed(id: String = "v-failed") = VideoItem(id = id, status = VideoStatus.Failed, title = "Mattia", createdAt = Instant.now())

    @Test fun `try again asks the server to restart the SAME video and never creates a new request`() = runBlocking {
        backend.videos = listOf(failed()); val a = vm(); a.start(); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        a.tryAgain(a.state.value.videos.single())
        a.await { it.videos.single().status.isRunning }
        assertEquals(listOf("v-failed"), backend.retryCalls)
        assertTrue(backend.startCalls.isEmpty())                 // nothing is built from the phone: no prompt, no photos, no new row
        assertEquals(1, a.state.value.videos.size)
    }

    // ---- "Continue from where it stopped" (docs/VIDEO_RECOVERY_2026-11-29.md)

    private fun resumable(id: String = "v-failed") = failed(id).copy(titleOrPreview = "Why octopuses are so clever", resumable = true, failedStage = com.videomk.app.core.FailedStage.Finishing, resumesLeft = 3, charged = false, canRetry = true)

    @Test fun `continue resumes the SAME video in place, never charges and never touches retry`() = runBlocking {
        backend.videos = listOf(resumable()); val a = vm(); a.start(); a.setRecovery(com.videomk.app.core.VideoRecoveryCaps(true)); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        val v = a.state.value.videos.single()
        assertEquals(FailedCardPresentation.Primary.Resume, a.failedCard(v).primary)
        a.primaryAction(v)
        a.await { it.videos.single().status.isRunning }
        assertEquals(listOf("v-failed"), backend.resumeCalls); assertTrue(backend.retryCalls.isEmpty()); assertTrue(backend.startCalls.isEmpty())
        assertEquals(1, a.state.value.videos.size)
        assertEquals("Why octopuses are so clever", a.state.value.videos.single().titleOrPreview)   // the card keeps saying what the video is while it is made
        assertNull(a.state.value.videos.single().resumable)
    }

    @Test fun `without recovery the main button is the old retry`() = runBlocking {
        backend.videos = listOf(resumable()); val a = vm(); a.start(); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        val v = a.state.value.videos.single()
        assertEquals(FailedCardPresentation.Primary.StartAgain, a.failedCard(v).primary)
        a.primaryAction(v); a.await { it.videos.single().status.isRunning }
        assertEquals(listOf("v-failed"), backend.retryCalls); assertTrue(backend.resumeCalls.isEmpty())
    }

    @Test fun `a refusal says why, offers Start again and starts nothing`() = runBlocking {
        backend.videos = listOf(resumable()); backend.resumeResult = ResumeResult.CannotContinue("This video can't continue any more.")
        val a = vm(); a.start(); a.setRecovery(com.videomk.app.core.VideoRecoveryCaps(true)); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        a.primaryAction(a.state.value.videos.single())
        a.await { it.retryNotice != null }
        assertEquals("This video can't continue any more.", a.state.value.retryNotice)
        assertEquals(VideoStatus.Failed, a.state.value.videos.single().status)
        assertEquals(FailedCardPresentation.Primary.StartAgain, a.failedCard(a.state.value.videos.single()).primary)
        assertTrue(backend.retryCalls.isEmpty())
    }

    @Test fun `an older server without the route says so and offers Start again`() = runBlocking {
        backend.videos = listOf(resumable()); backend.resumeResult = ResumeResult.Unsupported
        val a = vm(); a.start(); a.setRecovery(com.videomk.app.core.VideoRecoveryCaps(true)); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        a.resume(a.state.value.videos.single())
        a.await { it.retryNotice != null }
        assertEquals(com.videomk.app.core.Txt.s(com.videomk.app.R.string.failed_resume_unavailable), a.state.value.retryNotice)
        assertTrue("v-failed" in a.state.value.resumeRefused)
    }

    @Test fun `a second tap on a running video and a network failure leave the card honest`() = runBlocking {
        backend.videos = listOf(resumable()); backend.resumeResult = ResumeResult.AlreadyRunning
        val a = vm(); a.start(); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        a.resume(a.state.value.videos.single()); a.await { it.videos.single().status.isRunning }
        backend.videos = listOf(resumable("v2")); backend.resumeError = com.videomk.app.core.ApiError.Network
        runBlocking { a.refresh() }; a.await { it.videos.single().id == "v2" }
        a.resume(a.state.value.videos.single()); a.await { it.retryNotice != null }
        assertEquals(VideoStatus.Failed, a.state.value.videos.single().status); assertTrue(a.state.value.retrying.isEmpty())
    }

    @Test fun `a refused retry says why and starts nothing`() = runBlocking {
        backend.videos = listOf(failed()); backend.retryResult = RetryResult.Refused("attachments_unavailable", "Your photos are no longer stored.")
        val a = vm(); a.start(); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        a.tryAgain(a.state.value.videos.single())
        a.await { it.retryNotice != null }
        assertEquals("Your photos are no longer stored.", a.state.value.retryNotice)
        assertTrue(backend.startCalls.isEmpty()); assertEquals(VideoStatus.Failed, a.state.value.videos.single().status)
        a.dismissRetryNotice(); assertNull(a.state.value.retryNotice)
    }

    @Test fun `an older server without the route never rebuilds a request that may have had photos`() = runBlocking {
        backend.videos = listOf(failed()); backend.retryResult = RetryResult.Unsupported
        val a = vm(); a.start(); runBlocking { a.refresh() }; a.await { it.videos.size == 1 }
        a.tryAgain(a.state.value.videos.single())
        a.await { it.retryNotice != null }
        assertTrue(backend.startCalls.isEmpty())                  // INVARIANT: no photo-less copy of a video that had attachments (or that we cannot tell about)
    }

    @Test fun `an older server is asked the old way only for a video made without attachments in this session`() = runBlocking {
        backend.retryResult = RetryResult.Unsupported; backend.newVideoId = "v-made"
        val a = vm(); a.start()
        a.submit("A short explainer about how black holes form", CreateOptions(2.0))
        a.await { it.pending.any { p -> p.state is PendingVideo.State.Accepted } }
        backend.videos = listOf(VideoItem(id = "v-made", status = VideoStatus.Failed))
        a.refresh(); a.await { it.videos.any { v -> v.id == "v-made" } }
        backend.startCalls.clear()
        a.tryAgain(a.state.value.videos.first { it.id == "v-made" })
        a.await { backend.startCalls.size == 1 }
        assertEquals("A short explainer about how black holes form", backend.startCalls.single().first)
        assertTrue(backend.startCalls.single().third.isEmpty())
    }

    @Test fun `with photos the old way is never used even when the video is known`() = runBlocking {
        backend.retryResult = RetryResult.Unsupported; backend.newVideoId = "v-photos"
        val a = vm(); a.start()
        a.submit("The story of the trip, with my photos", CreateOptions(2.0), photos = List(64) { byteArrayOf(1) })
        a.await { it.pending.any { p -> p.state is PendingVideo.State.Accepted } }
        backend.videos = listOf(VideoItem(id = "v-photos", status = VideoStatus.Failed))
        a.refresh(); a.await { it.videos.any { v -> v.id == "v-photos" } }
        val calls = backend.startCalls.size
        a.tryAgain(a.state.value.videos.first { it.id == "v-photos" })
        a.await { it.retryNotice != null }
        assertEquals(calls, backend.startCalls.size)
    }

    @Test fun `removing a failed video takes the row away`() = runBlocking {
        backend.videos = listOf(failed("a"), failed("b")); val a = vm(); a.start(); runBlocking { a.refresh() }; a.await { it.videos.size == 2 }
        a.removeFailed(a.state.value.videos.first { it.id == "a" })
        a.await { it.videos.size == 1 }
        assertEquals(listOf("a"), backend.deleteCalls); assertEquals("b", a.state.value.videos.single().id)
    }

    // ---- R124: a video that finished while the app was away must show as finished without a manual refresh

    private fun running(id: String = "v1") = VideoItem(id, VideoStatus.Running(VideoStatus.Stage.Rendering))

    @Test fun `status changed while in the background - coming back reads the list at once`() = runBlocking {
        backend.videos = listOf(running()); val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }; a.refresh()
        assertTrue(a.state.value.hasRunningVideos)
        a.onBackground(watch = false)                         // the phone is locked; nothing polls
        val callsBefore = backend.listCalls
        backend.videos = listOf(VideoItem("v1", VideoStatus.Complete))   // the video finishes meanwhile
        a.onForeground()
        val s = a.await { it.videos.single().status == VideoStatus.Complete }   // no 4 s wait, no pull to refresh
        assertEquals(1, s.completions); assertFalse(s.hasRunningVideos); assertEquals(callsBefore + 1, backend.listCalls)
    }

    @Test fun `a read left hanging from before the phone slept is dropped on return and does not hold the new one`() = runBlocking {
        backend.videos = listOf(running()); val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }; a.refresh()
        backend.listHang = kotlinx.coroutines.CompletableDeferred()       // this read never answers (dead connection)
        val stuck = launch(Dispatchers.Default) { a.refresh() }
        withTimeout(5000) { while (backend.listCalls < 2) kotlinx.coroutines.delay(5) }
        backend.videos = listOf(VideoItem("v1", VideoStatus.Complete))
        a.onForeground()
        a.await { it.videos.single().status == VideoStatus.Complete }
        withTimeout(5000) { stuck.join() }
        assertFalse(stuck.isCancelled)                         // the caller of the dropped read simply goes on
    }

    @Test fun `the poll loop reads first, survives failures and cancellations that are not its own, and settles`() = runBlocking {
        backend.videos = listOf(running()); val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        val loop = launch(Dispatchers.Default) { a.pollWhileRunning() }
        a.await { it.videos.size == 1 }                        // read at once: no first delay
        // what the token refresh used to throw after one network failure: it ended the loop silently and the card stayed "being made"
        backend.listError = kotlinx.coroutines.CancellationException("Parent job is Cancelled")
        val n = backend.listCalls
        withTimeout(5000) { while (backend.listCalls < n + 3) kotlinx.coroutines.delay(5) }
        assertTrue(loop.isActive)
        backend.listError = ApiError.Network
        withTimeout(5000) { while (!a.state.value.offline) kotlinx.coroutines.delay(5) }
        assertTrue(loop.isActive)
        backend.listError = null; backend.videos = listOf(VideoItem("v1", VideoStatus.Complete))
        val s = a.await { it.videos.single().status == VideoStatus.Complete }
        assertFalse(s.offline); assertEquals(1, s.completions)
        val settled = backend.listCalls
        kotlinx.coroutines.delay(200); assertTrue(backend.listCalls <= settled + 1)   // nothing running: no more reads
        assertTrue(loop.isActive)                               // still there for the next video
        backend.videos = listOf(running("v2"), VideoItem("v1", VideoStatus.Complete)); a.refresh()
        backend.videos = listOf(VideoItem("v2", VideoStatus.Complete), VideoItem("v1", VideoStatus.Complete))
        a.await { it.videos.all { v -> v.status == VideoStatus.Complete } && it.videos.size == 2 }   // the loop picked the new one up by itself
        loop.cancel(); loop.join()
    }

    @Test fun `an accepted request the list does not show yet still counts as being made`() = runBlocking {
        backend.videos = emptyList(); val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        a.submit("Explain rainbows please", CreateOptions(minutes = 1.0))
        a.await { it.pending.any { p -> p.state is PendingVideo.State.Accepted } }
        assertTrue(a.state.value.hasRunningVideos)             // before: false, so polling stopped and the card stayed for good
        val loop = launch(Dispatchers.Default) { a.pollWhileRunning() }
        backend.videos = listOf(VideoItem("new-video", VideoStatus.Complete))
        val s = a.await { it.pending.isEmpty() && it.videos.singleOrNull()?.status == VideoStatus.Complete }
        assertFalse(s.hasRunningVideos)
        loop.cancel(); loop.join()
    }

    @Test fun `a recent read answers a screen that just became visible, and nothing is read when signed out`() = runBlocking {
        backend.videos = listOf(VideoItem("v1", VideoStatus.Complete)); val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        a.refresh(); val n = backend.listCalls
        a.refresh(ifOlderThanMillis = 1500); assertEquals(n, backend.listCalls)
        now += 2000
        a.refresh(ifOlderThanMillis = 1500); assertEquals(n + 1, backend.listCalls)
        a.signOut(); a.onForeground(); a.refresh()
        assertEquals(n + 1, backend.listCalls)
    }

    @Test fun `cancelled is its own status - not failed, not running - and an unknown status keeps polling`() {
        assertEquals(VideoStatus.Cancelled, VideoStatus.fromServer("CANCELLED"))
        assertFalse(VideoStatus.Cancelled.isRunning)
        assertEquals(VideoStatus.Failed, VideoStatus.fromServer("FAILED"))
        assertEquals(VideoStatus.Complete, VideoStatus.fromServer("COMPLETE"))
        assertTrue(VideoStatus.fromServer("SOMETHING_NEW").isRunning)
    }

    // ---- undo over confirm, cancel while making (audit P1-6, P1-7)

    @Test fun `delete hides the video at once, asks the server only after the undo time, and undo puts it back unsent`() = runBlocking {
        undoMillis = 5_000
        backend.videos = listOf(VideoItem("a", VideoStatus.Complete), VideoItem("b", VideoStatus.Complete)); val a = vm(); a.start(); a.refresh()
        a.delete(a.state.value.video("a")!!)
        assertEquals(listOf("b"), a.state.value.entries.map { it.id }); assertTrue(backend.deleteCalls.isEmpty()); assertEquals("Deleted", undo.current.value!!.text)
        undo.undo()
        assertEquals(listOf("a", "b"), a.state.value.entries.map { it.id }); kotlinx.coroutines.delay(100); assertTrue(backend.deleteCalls.isEmpty())
        // leaving the screen makes a waiting removal final at once
        a.delete(a.state.value.video("b")!!); a.onBackground(watch = false)
        a.await { it.videos.none { v -> v.id == "b" } }
        assertEquals(listOf("b"), backend.deleteCalls); assertTrue(a.state.value.hidden.isEmpty())
    }

    @Test fun `a removal the server refuses puts the card back and says why`() = runBlocking {
        backend.videos = listOf(VideoItem("a", VideoStatus.Complete)); backend.deleteResult = false; val a = vm(); a.start(); a.refresh()
        a.delete(a.state.value.video("a")!!)
        a.await { it.retryNotice != null }
        assertEquals(listOf("a"), a.state.value.entries.map { it.id })
    }

    // ---- R277: the one-time goodwill refund of an experimental video
    @Test fun `the experimental refund says Done once, turns the video's offer into the refunded one and remembers it for the Create line`() = runBlocking {
        backend.videos = listOf(VideoItem("x", VideoStatus.Complete, experimental = true, experimentalRefund = com.videomk.app.core.VideoRefund.Offer(3, null)))
        backend.refundResult = com.videomk.app.core.RefundResult.Done(3, "2026-12-01T09:30:00Z"); val a = vm(); a.start(); a.refresh()
        a.takeRefund(a.state.value.video("x")!!)
        a.await { it.refundUsed != null && !it.refundBusy }
        assertEquals(listOf("x"), backend.refundCalls)
        assertEquals(com.videomk.app.core.RefundUsed("2026-12-01T09:30:00Z", 3), a.state.value.refundUsed)
        assertEquals("Done. 3 credits are back in your balance.", undo.current.value!!.text)   // R412: the app's own short line, only without a server message
    }

    @Test fun `R412 after the refund the line is the servers own message`() = runBlocking {
        backend.videos = listOf(VideoItem("z", VideoStatus.Complete, experimental = true, experimentalRefund = com.videomk.app.core.VideoRefund.Offer(3, null, listOf("cutout_person"), "Person cut-out", "b", "c")))
        backend.refundResult = com.videomk.app.core.RefundResult.Done(3, "2026-12-01T09:30:00Z", "Done. 3 credits are back for the Person cut-out."); val a = vm(); a.start(); a.refresh()
        a.takeRefund(a.state.value.video("z")!!)
        a.await { it.refundUsed != null && !it.refundBusy }
        assertEquals("Done. 3 credits are back for the Person cut-out.", undo.current.value!!.text)
    }

    @Test fun `a refusal says the server's own sentence and takes the offer away`() = runBlocking {
        backend.videos = listOf(VideoItem("y", VideoStatus.Complete, experimental = true, experimentalRefund = com.videomk.app.core.VideoRefund.Offer(2, null)))
        backend.refundResult = com.videomk.app.core.RefundResult.Refused("You used your one-time Cartoon refund on 1 Dec 2026.", true); val a = vm(); a.start(); a.refresh()
        a.takeRefund(a.state.value.video("y")!!)
        a.await { !it.refundBusy && it.video("y")?.experimentalRefund == null }
        assertEquals("You used your one-time Cartoon refund on 1 Dec 2026.", undo.current.value!!.text); assertNull(a.state.value.refundUsed)
    }

    @Test fun `cancel turns the making card into the cancelled one and says how many credits came back`() = runBlocking {
        backend.videos = listOf(running("m")); backend.cancelResult = com.videomk.app.core.CancelResult.Cancelled(2); val a = vm(); a.start(); a.refresh()
        a.cancel(a.state.value.video("m")!!)
        a.await { it.video("m")?.status == VideoStatus.Cancelled && it.cancelling.isEmpty() }
        assertEquals(listOf("m"), backend.cancelCalls); assertEquals("Cancelled · 2 credits back", undo.current.value!!.text); assertFalse(undo.current.value!!.undoable)
        assertFalse(a.state.value.hasRunningVideos)
        // it finished while the request was on its way: no message of success, the list says what it is now
        backend.videos = listOf(running("n")); a.refresh()
        backend.cancelResult = com.videomk.app.core.CancelResult.NotCancellable("This video is already finished."); backend.videos = listOf(VideoItem("n", VideoStatus.Complete))
        a.cancel(a.state.value.video("n")!!)
        a.await { it.retryNotice == "This video is already finished." }
        assertEquals(VideoStatus.Complete, a.state.value.video("n")!!.status)
    }

    @Test fun `a plan refusal at create leaves no card, keeps the draft and is not a sign-out`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Plan("plan_length", "Videos on your plan can be up to 0:30 long.", "pro", null, 30)
        val r = a.submitAwait("Explain rainbows please", CreateOptions(minutes = 1.0)) as com.videomk.app.core.SubmitOutcome.Stopped
        assertTrue(a.state.value.pending.isEmpty()); assertTrue(a.state.value.phase is Phase.SignedIn)
        assertEquals("plan_length", (com.videomk.app.core.CreateErrors.fromGenerate(r.error) as com.videomk.app.core.CreateStop.Plan).code)
    }

    // ---- R257: ONE Create per intent (docs/NO_HARD_STOPS_2026-11-30.md): the owner's "it is duplicating stuff"
    @Test fun `a moved price answered 409 and tapped again is the same request id, so the server can never make two videos from one intent`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.PriceChanged(4, 3, "changed")
        val first = a.submitStart("Our week in Wengen", CreateOptions(), emptyList(), emptyList(), listOf("L1"), holdMillis = 5000)
        assertTrue(first is com.videomk.app.core.SubmitOutcome.Stopped && first.error is ApiError.PriceChanged)
        backend.startError = null
        a.submitStart("Our week in Wengen", CreateOptions(), emptyList(), emptyList(), listOf("L1"), holdMillis = 5000)   // the person taps Create again at the new price
        assertEquals(2, backend.startCalls.size); assertEquals("the same intent, the same request id", backend.startCalls[0].second, backend.startCalls[1].second)
        a.submitStart("Another idea for a video", CreateOptions(), holdMillis = 5000)   // after the first was accepted a different request has its own id
        assertTrue(backend.startCalls[1].second != backend.startCalls[2].second)
        a.submitStart("Our week in Wengen", CreateOptions(), emptyList(), emptyList(), listOf("L1"), holdMillis = 5000)   // the same words once the first was accepted are a NEW intent, never swallowed
        assertTrue(backend.startCalls[1].second != backend.startCalls[3].second)
    }

    @Test fun `a lost connection and a tap again is the same request id too, and a request that gained its photos is another one`() = runBlocking {
        val a = vm(); a.start(); a.await { it.phase is Phase.SignedIn }
        backend.startError = ApiError.Network
        a.submitAwait("A video of my cat at the beach", CreateOptions(), emptyList(), emptyList(), listOf("L1"))
        backend.startError = null
        a.submitAwait("A video of my cat at the beach", CreateOptions(), emptyList(), emptyList(), listOf("L1"))
        assertEquals(backend.startCalls[0].second, backend.startCalls.last().second)
        backend.startError = ApiError.Network
        a.submitAwait("A video of my cat at the beach", CreateOptions(), emptyList(), emptyList(), emptyList())   // words only
        backend.startError = null
        val before = backend.startCalls.last().second
        a.submitAwait("A video of my cat at the beach", CreateOptions(), emptyList(), emptyList(), listOf("L1", "L2"))   // the same words, now with its photos: another request, never the words-only one
        assertTrue(before != backend.startCalls.last().second)
    }
}
