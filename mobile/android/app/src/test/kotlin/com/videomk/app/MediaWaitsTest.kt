package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.ui.AppViewModel
import com.videomk.app.ui.LoadState
import com.videomk.app.ui.Phase
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.File
import java.nio.file.Files
import java.time.Instant
import kotlin.coroutines.EmptyCoroutineContext

/** What the device says about each wait, scripted; records what the request did with them. */
private class ScriptedMedia : MediaSource {
    val states = HashMap<String, WaitState>()
    val released = mutableListOf<String>(); val cancelled = mutableListOf<String>(); val retried = mutableListOf<String>(); val tried = mutableListOf<String>(); var mobile = 0
    val bus = MutableSharedFlow<Unit>(extraBufferCapacity = 8)
    override fun state(w: MediaWait) = states[w.id] ?: WaitState.Lost
    override fun retry(w: MediaWait) { retried += w.id; states[w.id] = WaitState.Busy(0) }
    override fun tryNow(w: MediaWait) { tried += w.id; states[w.id] = WaitState.Busy(0) }
    override fun release(w: MediaWait) { released += w.id }
    override fun cancel(w: MediaWait) { cancelled += w.id }
    override fun useMobileData() { mobile++ }
    override val changes get() = bus
}

/** Records what Create really sent: the clips, the library ids and their choices. */
private class RecordingBackend(val inner: FakeBackend) : Backend by inner {
    val clips = mutableListOf<List<String>>(); val library = mutableListOf<List<String>>(); val choices = mutableListOf<Map<String, LibraryChoice>>()
    override suspend fun startVideo(prompt: String, clientRequestId: String, options: CreateOptions, media: List<String>, mediaMeta: kotlinx.serialization.json.JsonObject?, libraryMedia: List<String>, brief: kotlinx.serialization.json.JsonObject?, deck: String?, dictationIds: List<String>, clipIds: List<String>, libraryChoices: Map<String, LibraryChoice>, priceToken: String?): StartedVideo {
        clips += clipIds; library += libraryMedia; choices += libraryChoices
        return inner.startVideo(prompt, clientRequestId, options, media, mediaMeta, libraryMedia, brief, deck, dictationIds, clipIds, libraryChoices, priceToken)
    }
}

private class Plans : QueueScheduler {
    val delays = mutableListOf<Long>(); val cancelled = mutableListOf<String>()
    override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean) { delays += delayMillis }
    override fun cancel(id: String) { cancelled += id }
}

private class Notes : QueueNotifier {
    val wifi = mutableListOf<Long>()
    override fun sent(job: QueuedCreate) {}
    override fun couldNotSend(job: QueuedCreate) {}
    override fun waitingWifi(job: QueuedCreate, bytesLeft: Long) { wifi += bytesLeft }
}

/**
 * R253 (B, C3b): Create does not wait for videos. The saved request waits on the device for the phone videos that are still being cut, uploaded or prepared (like it does for photos), takes them as they get ready,
 * says "Waiting for Wi-Fi" or "N didn't upload" with Try again and Skip them, and is sent when none is left.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class MediaWaitsTest {
    private var now = 1_000_000L
    private val fake = FakeBackend()
    private val backend = RecordingBackend(fake)
    private val plans = Plans()
    private val notes = Notes()
    private val media = ScriptedMedia()
    private var net = UploadNet(online = true, metered = false)
    private val gate = UploadGate({ net })
    private val store = MemoryCreateQueueStore()

    @Before fun setUp() { Txt.provider = JvmStringProvider() }

    private fun runner(m: MediaSource? = media) = CreateQueueRunner(store, { backend }, { "me" }, { now }, plans, Dispatchers.Unconfined, replayDelayMillis = 0, notifier = notes, gate = gate, media = m)
    private fun job(vararg waits: MediaWait, phone: Int = waits.size) = QueuedCreate(id = "req-0001", owner = "me", brief = "Tell the story of this trip", title = null, options = CreateOptions(), createdAt = now, waits = waits.toList(), phoneVideos = phone, etaSeconds = 600.0)
    private val clip = MediaWait(MediaWait.Kind.Clip, "c1", 12.0)
    private val whole = MediaWait(MediaWait.Kind.Whole, "w1", 1200.0, sound = true, bytes = 4_000_000_000L)

    // ---- Create while the videos are still going up

    @Test fun `Create does not wait for videos - the request is saved, waits on the device, and is sent when the last one is ready`() = runBlocking<Unit> {
        val r = runner()
        media.states["c1"] = WaitState.Busy(40, 3_000_000); media.states["w1"] = WaitState.Busy(10, 3_600_000_000L)
        r.enqueueInputs(job(clip, whole, phone = 3), emptyList())
        val first = r.run("req-0001")
        assertTrue("it waits", first is RunResult.Retry); assertTrue(backend.inner.startCalls.isEmpty())
        val card = (first as RunResult.Retry).job.toPending(media)
        assertEquals(PendingVideo.State.Uploading(1, 3), card.state)   // one of the three videos is already up (the ready clip counted at Create)
        assertEquals("the ready clip, and the two shares (40 and 10) over three videos", 50, card.uploadPercent)
        assertTrue(card.bytesLeft > 3_000_000_000L)
        // the clip is ready, the whole video is not yet: the clip is taken (and released), the request keeps waiting for the other
        media.states["c1"] = WaitState.Ready("clip-srv")
        val second = r.run("req-0001"); assertTrue(second is RunResult.Retry)
        assertEquals(listOf("clip-srv"), (second as RunResult.Retry).job.clips); assertEquals(listOf("c1"), media.released); assertEquals(listOf(whole), second.job.waits)
        // the last one: Create goes, with the clip id, the library id of the whole video and its sound choice
        media.states["w1"] = WaitState.Ready("lib-77")
        assertTrue(r.run("req-0001") is RunResult.Accepted)
        assertEquals(listOf(listOf("clip-srv")), backend.clips); assertEquals(listOf(listOf("lib-77")), backend.library)
        assertEquals(LibraryChoice(0.0, true), backend.choices.single()["lib-77"]); assertEquals(listOf("c1", "w1"), media.released)
    }

    @Test fun `a request with no waits is exactly what it was`() = runBlocking<Unit> {
        val r = runner(null)
        r.enqueueInputs(job(phone = 0), emptyList())
        assertTrue(r.run("req-0001") is RunResult.Accepted); assertEquals(1, backend.inner.startCalls.size)
    }

    @Test fun `a video that did not upload blocks nothing but itself - Try again starts it again, Skip them makes the video with the rest`() = runBlocking<Unit> {
        val r = runner()
        media.states["c1"] = WaitState.Ready("clip-srv"); media.states["w1"] = WaitState.Failed(canRetry = true)
        r.enqueueInputs(job(clip, whole), emptyList())
        val res = r.run("req-0001") as RunResult.Retry
        assertEquals(1, (res.job.toPending(media).state as PendingVideo.State.VideosFailed).count); assertEquals(QueueStatus.Paused, res.job.status)
        assertEquals("a blocked request looks again only every 15 minutes", QueueRunnerLook.BLOCKED, plans.delays.last())
        // Try again
        r.retryWaits("req-0001"); assertEquals(listOf("w1"), media.retried)
        assertEquals(PendingVideo.State.Uploading(1, 2), r.job("req-0001")!!.toPending(media).state)
        // it fails again: Skip them
        media.states["w1"] = WaitState.Failed(canRetry = true)
        val skipped = r.skipFailedWaits("req-0001")
        assertTrue(skipped is RunResult.Accepted); assertEquals(listOf("w1"), media.cancelled); assertEquals(listOf(listOf("clip-srv")), backend.clips); assertTrue(backend.library.single().isEmpty())
    }

    @Test fun `after a kill a short clip nobody knows any more is lost - the card says it did not upload, and Skip them goes on`() = runBlocking<Unit> {
        val r = runner()
        r.enqueueInputs(job(clip), emptyList())   // the new process has no entry for c1
        val res = r.run("req-0001") as RunResult.Retry
        assertEquals(PendingVideo.State.VideosFailed(1, canRetry = false, why = WaitWhy.Closed, staying = 0), res.job.toPending(media).state)
        // "go on without them": the video is made from what is left (here the words)
        val after = r.skipFailedWaits("req-0001")
        assertTrue(after is RunResult.Accepted); assertTrue(backend.library.single().isEmpty() && backend.clips.single().isEmpty())
    }

    @Test fun `waiting for Wi-Fi is said on the card, the one tap lifts it, and a long wait gets ONE notification after 30 minutes`() = runBlocking<Unit> {
        val r = runner()
        media.states["w1"] = WaitState.Held(wifi = true, bytesLeft = 4_000_000_000L)
        r.enqueueInputs(job(whole), emptyList())
        val a = r.run("req-0001") as RunResult.Retry
        assertEquals(PendingVideo.State.WaitingWifi, a.job.toPending(media).state); assertTrue(a.job.waitingWifi); assertEquals(now, a.job.wifiSince)
        assertTrue("not yet", notes.wifi.isEmpty())
        now += 29 * 60_000L; r.run("req-0001"); assertTrue("29 minutes is not 30", notes.wifi.isEmpty())
        now += 2 * 60_000L; r.run("req-0001"); assertEquals(listOf(4_000_000_000L), notes.wifi)
        now += 60 * 60_000L; r.run("req-0001"); assertEquals("once per wait", 1, notes.wifi.size)
        // the tap: it goes
        media.states["w1"] = WaitState.Ready("lib-1")
        assertTrue(r.run("req-0001") is RunResult.Accepted)
        assertFalse(WifiWait.due(0, false, now)); assertTrue(WifiWait.due(1_000, false, 1_000 + 30 * 60_000L)); assertFalse(WifiWait.due(1_000, true, 99_000_000L))
    }

    @Test fun `no connection is Paused, not a failure, and it carries on by itself`() = runBlocking<Unit> {
        val r = runner()
        media.states["w1"] = WaitState.Held(wifi = false, bytesLeft = 100)
        r.enqueueInputs(job(whole), emptyList())
        val a = r.run("req-0001") as RunResult.Retry
        assertEquals(PendingVideo.State.Paused, a.job.toPending(media).state)
        media.states["w1"] = WaitState.Ready("lib-1"); assertTrue(r.run("req-0001") is RunResult.Accepted)
    }

    @Test fun `removing the request stops the videos it waited for, a refusal Create reads in place does not`() = runBlocking<Unit> {
        val r = runner()
        media.states["c1"] = WaitState.Busy(1); media.states["w1"] = WaitState.Busy(1)
        r.enqueueInputs(job(clip, whole), emptyList())
        r.remove("req-0001", cancelWaits = false); assertTrue("the draft still owns them", media.cancelled.isEmpty())
        r.enqueueInputs(job(clip, whole), emptyList())
        r.remove("req-0001"); assertEquals(listOf("c1", "w1"), media.cancelled)
    }

    @Test fun `the waits, the estimate and the Wi-Fi clock survive a restart of the app`() {
        val j = job(clip, whole, phone = 4).copy(wifiSince = 123L, wifiNotified = true)
        val back = QueueCodec.decode(QueueCodec.encode(j))!!
        assertEquals(j.waits, back.waits); assertEquals(4, back.phoneVideos); assertEquals(600.0, back.etaSeconds!!, 0.0); assertEquals(123L, back.wifiSince); assertTrue(back.wifiNotified)
        assertTrue("an older saved request reads as before", QueueCodec.decode(QueueCodec.encode(j.copy(waits = emptyList(), phoneVideos = 0, etaSeconds = null, wifiSince = 0, wifiNotified = false)))!!.waits.isEmpty())
    }

    @Test fun `the card's share counts photos and videos together, from the device`() {
        val files = listOf(QueuedFile("a", serverId = "s1"), QueuedFile("b"))
        val j = job(clip, whole, phone = 3).copy(files = files)
        media.states["c1"] = WaitState.Busy(50, 100); media.states["w1"] = WaitState.Busy(0, 4_000)
        val card = j.toPending(media)
        assertEquals(PendingVideo.State.Uploading(2, 5), card.state)   // 1 photo and 1 ready video are up, of 2 photos and 3 videos
        assertEquals("(photo up + ready video + the two shares) over five", 50, card.uploadPercent)
    }

    @Test fun `R294 a video waiting for its next automatic try is not a failure - the card says when, Try now skips the wait, and only a failure for good asks the person`() = runBlocking<Unit> {
        val r = runner()
        media.states["c1"] = WaitState.Ready("clip-srv"); media.states["w1"] = WaitState.Backoff(now + 30_000, 40, 1_000)
        r.enqueueInputs(job(clip, whole), emptyList())
        val res = r.run("req-0001") as RunResult.Retry
        assertEquals(PendingVideo.State.Retrying(now + 30_000), res.job.toPending(media).state)
        assertEquals("A problem on our side. Trying again in 30 seconds", QueueWords.line(res.job.toPending(media).state, now))
        assertEquals(QueueStatus.Waiting, res.job.status)
        r.tryNowWaits("req-0001"); assertEquals(listOf("w1"), media.tried)
        // a wait that is not in a back-off is left alone by Try now
        r.tryNowWaits("req-0001"); assertEquals(listOf("w1"), media.tried)
        // the automatic tries are over: now it is a failure the person decides on
        media.states["w1"] = WaitState.Failed(true, WaitWhy.Connection)
        assertTrue(r.job("req-0001")!!.toPending(media).state is PendingVideo.State.VideosFailed)
    }

    @Test fun `R294 the clip pipeline and the whole-video queue read as a back-off while they wait for their next try`() {
        assertEquals(WaitState.Backoff(5_000), WaitMapping.ofClip(ClipEntry("c", phase = ClipPhase.Preparing, retryAt = 5_000)))
        assertEquals(WaitState.Ready("srv"), WaitMapping.ofClip(ClipEntry("c", phase = ClipPhase.Ready, serverId = "srv", retryAt = 5_000)))
        val item = RawItem(id = "r", uri = "content://x", size = 1000, mime = "video/mp4", sent = 250, retryAt = 9_000)
        assertEquals(WaitState.Backoff(9_000, 25, 750), WaitMapping.ofRaw(item))
        assertTrue(item.backingOff); assertFalse(item.copy(phase = RawPhase.Failed).backingOff)
        // saved on the phone and read back, also by a build that does not know the fields
        val json = item.copy(tries = 3, failSince = 7_000).toJson()
        assertEquals(item.copy(tries = 3, failSince = 7_000), RawItem.fromJson(json))
        val old = kotlinx.serialization.json.JsonObject(json.filterKeys { it !in setOf("tries", "fail_since", "retry_at") })
        assertEquals(0, RawItem.fromJson(old).tries); assertEquals(0L, RawItem.fromJson(old).retryAt)
    }

    // ---- the app side

    @Test fun `the clip pipeline mapping reads as wait states`() {
        fun e(p: ClipPhase, sid: String? = null) = ClipEntry("c", phase = p, serverId = sid)
        assertEquals(WaitState.Lost, WaitMapping.ofClip(null))
        assertEquals(WaitState.Ready("srv"), WaitMapping.ofClip(e(ClipPhase.Ready, "srv")))
        assertEquals(WaitState.Held(true), WaitMapping.ofClip(e(ClipPhase.Held(true))))
        assertEquals(WaitState.Failed(true, WaitWhy.Connection), WaitMapping.ofClip(e(ClipPhase.Failed(ClipFailure(VideoProblem.Offline)))))
        assertEquals(WaitState.Failed(false, WaitWhy.Refused), WaitMapping.ofClip(e(ClipPhase.Failed(ClipFailure(VideoProblem.Rejected)))))
        assertTrue(WaitMapping.ofClip(e(ClipPhase.Uploading(50, 100))) is WaitState.Busy)
        assertTrue(WaitMapping.ofClip(e(ClipPhase.Analysing())) is WaitState.Busy)
    }

    // ---- the clip pipeline in the app scope

    private fun clipCtl(scope: kotlinx.coroutines.CoroutineScope, root: File): ClipController {
        val media = object : ClipMedia {
            override fun probe(pick: VideoPick) = ClipProbe(18_000, true, 1080, 1920, byteArrayOf(1))
            override fun trim(src: File, dst: File, seconds: Double, keepAudio: Boolean): Boolean { dst.writeBytes(ByteArray(1000)); return true }
            override fun trimFrom(pick: VideoPick, dst: File, seconds: Double, keepAudio: Boolean): Boolean { dst.writeBytes(ByteArray(1000)); return true }
            override fun thumbnail(file: File): ByteArray? = byteArrayOf(9)
        }
        val api = object : ClipApi {
            override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?) = ClipSlotAnswer.Slot("c1", "https://s3/in", emptyMap(), 2)
            override suspend fun analyse(id: String) = ClipInfo(id, "analysing", false, null, null, false, false, false, null, null, null, null, null)
            override suspend fun status(id: String) = ClipInfo(id, "ready", false, 5.0, 18.0, true, true, false, "off", 1080, 1920, null, null)
            override suspend fun delete(id: String) {}
        }
        val up = ClipUploader { _, _, _, f, progress -> progress(f.length() / 2, f.length()); progress(f.length(), f.length()) }
        var cc = 1_000_000L
        return ClipController(scope, root, media, wait = { cc += it }, nowMillis = { cc }, io = EmptyCoroutineContext).also { it.attach(api, up); it.setCaps(VideoUploadCaps(true, true, false, 3, 3, 2, 150L * 1024 * 1024, 5, listOf("video/mp4"), "https://x", null)) }
    }

    @Test fun `a clip handed to a request keeps going after the draft is cleared, and the request takes it when it is ready`() = runTest {
        val root = Files.createTempDirectory("clips").toFile().resolve("clips")
        try {
            val c = clipCtl(this, root)
            val pick = VideoPick("a.mp4", "video/mp4", 2048, null) { ByteArrayInputStream(ByteArray(2048)) }
            c.add(pick); val id = c.entries.single().id
            // Create is tapped before it is ready: the draft is cleared but the clip is kept for the request
            c.clearAfterSend(keep = listOf(id))
            assertTrue("it is no longer part of the draft", c.visible.isEmpty()); assertNotNull(c.stateOf(id))
            advanceUntilIdle()
            val st = WaitMapping.ofClip(c.stateOf(id)); assertEquals(WaitState.Ready("c1"), st)
            // the request takes it: nothing of it is kept
            c.forget(id); assertNull(c.stateOf(id)); assertEquals(0, c.filesOnDisk())
        } finally { root.parentFile.deleteRecursively() }
    }

    @Test fun `a clip that is NOT handed over is dropped when the draft is cleared, as before`() = runTest {
        val root = Files.createTempDirectory("clips").toFile().resolve("clips")
        try {
            val c = clipCtl(this, root)
            c.add(VideoPick("a.mp4", "video/mp4", 2048, null) { ByteArrayInputStream(ByteArray(2048)) }); val id = c.entries.single().id
            c.clearAfterSend(); advanceUntilIdle()
            assertNull(c.stateOf(id)); assertTrue(c.entries.isEmpty())
        } finally { root.parentFile.deleteRecursively() }
    }

    // ---- the Videos card, end to end in the app

    @Test fun `in the app the card follows the device, a finished video sends Create by itself, and the estimate is kept from the quote`() = runBlocking<Unit> {
        val main = UnconfinedTestDispatcher(); Dispatchers.setMain(main)
        val server = MockWebServer().apply { start() }
        try {
            val tokens = InMemoryTokenStore().also { it.save(Tokens(fakeJwt(email = "me@example.com"), "a", "r", Instant.now().plusSeconds(3000))) }
            val auth = AuthService(configFor(server), tokens, OkHttpClient())
            val eta = MemoryEtaStore()
            val rn = CreateQueueRunner(store, { backend }, { auth.userId }, { now }, plans, Dispatchers.Unconfined, replayDelayMillis = 0, media = media)
            val vm = AppViewModel(backend, auth, configFor(server), MutableSharedFlow(extraBufferCapacity = 1), clock = { now }, pollMillis = 40, queue = rn, media = media, etaStore = eta)
            vm.start(); withTimeout(5000) { vm.state.first { it.phase is Phase.SignedIn } }
            media.states["w1"] = WaitState.Busy(30, 2_000_000_000L)
            vm.submitStart("Tell the story of this trip", CreateOptions(), holdMillis = 0, waits = listOf(whole), phoneVideos = 1, etaSeconds = 600.0)
            val card = vm.state.value.pending.single()
            assertEquals(PendingVideo.State.Uploading(0, 1), card.state); assertEquals(30, card.uploadPercent); assertTrue(backend.inner.startCalls.isEmpty())
            // progress is shown without any call to the server
            media.states["w1"] = WaitState.Busy(60, 1_000_000_000L); media.bus.emit(Unit)
            assertEquals(60, vm.state.value.pending.single().uploadPercent)
            // held for Wi-Fi: the card says so
            media.states["w1"] = WaitState.Held(true, 1_000_000_000L); media.bus.emit(Unit)
            assertEquals(PendingVideo.State.WaitingWifi, vm.state.value.pending.single().state)
            // ready: Create is sent by itself, the time estimate is kept for the card
            media.states["w1"] = WaitState.Ready("lib-5"); media.bus.emit(Unit)
            withTimeout(5000) { vm.state.first { it.pending.singleOrNull()?.state is PendingVideo.State.Accepted } }
            withTimeout(5000) { vm.state.first { it.loadState is LoadState.Loaded } }   // the list is read after an accepted request: let that finish before the test dispatcher goes away
            assertEquals(listOf("lib-5"), backend.library.single()); assertEquals(PendingVideo.State.Accepted("new-video"), vm.state.value.pending.single().state)
            assertEquals(600.0, eta.all()["new-video"]!!.first, 0.0); assertEquals(600.0, vm.state.value.etas["new-video"]!!.first, 0.0)
            assertTrue("a video made with videos lists the Watching step", "new-video" in vm.state.value.watching)
        } finally { Dispatchers.resetMain(); server.close() }
    }

    @Test fun `Use mobile data on a card reaches the phone videos too`() = runBlocking<Unit> {
        val main = UnconfinedTestDispatcher(); Dispatchers.setMain(main)
        val server = MockWebServer().apply { start() }
        try {
            val tokens = InMemoryTokenStore().also { it.save(Tokens(fakeJwt(email = "me@example.com"), "a", "r", Instant.now().plusSeconds(3000))) }
            val auth = AuthService(configFor(server), tokens, OkHttpClient())
            val vm = AppViewModel(backend, auth, configFor(server), MutableSharedFlow(extraBufferCapacity = 1), clock = { now }, queue = runner(), media = media, uploadGate = gate)
            vm.useMobileData(); assertEquals(1, media.mobile); assertTrue(gate.mobileOk)
        } finally { Dispatchers.resetMain(); server.close() }
    }
}

/** The look intervals the runner uses, named for the tests. */
private object QueueRunnerLook { const val BLOCKED = CreateQueueRunner.MEDIA_BLOCKED_LOOK_MILLIS }
