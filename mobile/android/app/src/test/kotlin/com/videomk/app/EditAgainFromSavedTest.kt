package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.AttachRestore
import com.videomk.app.core.AuthService
import com.videomk.app.core.Check
import com.videomk.app.core.ClipEntry
import com.videomk.app.core.ClipPhase
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateQueueRunner
import com.videomk.app.core.DraftNotice
import com.videomk.app.core.FileCreateQueueStore
import com.videomk.app.core.InMemoryTokenStore
import com.videomk.app.core.LibraryChoice
import com.videomk.app.core.MediaKind
import com.videomk.app.core.MediaPhoto
import com.videomk.app.core.MemoryCreateQueueStore
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.QueueCodec
import com.videomk.app.core.QueueStatus
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.QueuedFile
import com.videomk.app.core.RestoreLimits
import com.videomk.app.core.RestoreSnapshot
import com.videomk.app.core.SavedRequest
import com.videomk.app.core.SubmitOutcome
import com.videomk.app.core.Tokens
import com.videomk.app.ui.AppViewModel
import com.videomk.app.ui.Phase
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.withTimeout
import mockwebserver3.MockWebServer
import okhttp3.OkHttpClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.time.Instant

/**
 * R287: "Edit and send again" on a card that failed before the server took the request brings back the WHOLE request, from the request saved on the phone, also when the app was killed or
 * updated in between (memory empty); and the saved request is deleted only once the new request is saved. All deterministic: fakes only, virtual time, no network.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class EditAgainFromSavedTest {
    private val mainDispatcher = UnconfinedTestDispatcher()
    private lateinit var backend: FakeBackend
    private lateinit var server: MockWebServer
    private var store: com.videomk.app.core.CreateQueueStore = MemoryCreateQueueStore()
    private val signedOut = MutableSharedFlow<Unit>(extraBufferCapacity = 1)
    private val networkBack = MutableSharedFlow<Unit>(extraBufferCapacity = 4)
    private var now = 5_000_000L

    @Before fun setUp() { Dispatchers.setMain(mainDispatcher); backend = FakeBackend(); server = MockWebServer().apply { start() } }
    @After fun tearDown() { Dispatchers.resetMain(); server.close() }

    /** A new app process: a new view model and runner (nothing in memory) over the SAME saved requests. */
    private fun vm(): AppViewModel {
        val tokens = InMemoryTokenStore().also { it.save(Tokens(fakeJwt(email = "me@example.com"), "a", "r", Instant.now().plusSeconds(3000))) }
        val auth = AuthService(configFor(server), tokens, OkHttpClient())
        val runner = CreateQueueRunner(store, { backend }, { auth.userId }, { now }, io = Dispatchers.Unconfined, replayDelayMillis = 0)
        val undo = com.videomk.app.core.UndoCenter(kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + Dispatchers.Default), windowMillis = 60)
        return AppViewModel(backend, auth, configFor(server), signedOut, clock = { now }, pollMillis = 40, queue = runner, networkBack = networkBack, undoCenter = undo)
    }
    private fun signedIn(): AppViewModel = vm().also { it.start(); runBlocking { withTimeout(5000) { it.state.first { s -> s.phase is Phase.SignedIn } } } }

    /** A new process: signed in, and its Videos list has read the saved requests of the phone (it does so on a background thread). */
    private fun restarted(id: String): AppViewModel = signedIn().also { a -> runBlocking { withTimeout(5000) { a.state.first { s -> s.pending.any { it.id == id } } } } }
    private fun waitFor(what: String, ok: () -> Boolean) { val end = System.currentTimeMillis() + 5000; while (!ok() && System.currentTimeMillis() < end) Thread.sleep(20); assertTrue(what, ok()) }

    private fun stub(id: String, video: Boolean = false) = MediaPhoto(id, null, "2026-11-01", null, 10, 10, 1, "https://example.test/$id.jpg", kind = if (video) MediaKind.Video else MediaKind.Photo)

    private val rich = CreateOptions(
        minutes = 2.5, captions = false, platform = "story", aspect = "9:16", resolution = "720p", language = "es", style = "cartoon", ownMediaOnly = false, autoLength = true,
        lookChoice = com.videomk.app.core.LookChoice("cartoon", listOf("fox"), emptyList()),
    )

    /** Sends a request (invented words, 3 library items, a clip, a phone photo), lets the server refuse it for good, and returns its id. */
    private fun failedRequest(a: AppViewModel, withMemory: Boolean): String = runBlocking {
        backend.startError = ApiError.TooManyVideos(6)
        val items = listOf(stub("L1"), stub("L2", video = true), stub("L3"))
        val memory = if (withMemory) RestoreSnapshot(items, mapOf("L2" to LibraryChoice(4.0, true)), listOf(ClipEntry("e1", phase = ClipPhase.Ready, serverId = "c1"))) else null
        a.submitStart("Slow boats on a quiet lake", rich, listOf(byteArrayOf(7)), listOf(null), listOf("L1", "L2", "L3"), clipIds = listOf("c1"), libraryChoices = mapOf("L2" to LibraryChoice(4.0, true)), dictationIds = listOf("a".repeat(32)), restore = memory, holdMillis = 0)
        a.state.value.pending.single().also { assertTrue(it.state is PendingVideo.State.Failed) }.id
    }

    // ------------------------------------------------------------------------------------------------ after "process death"

    @Test fun `after a killed app a fresh view model brings back the words, options, library items with choices, clips, phone photos and dictation ids from the saved request`() {
        val id = failedRequest(signedIn(), withMemory = true)
        val b = restarted(id)   // a new process: its memory is empty
        val again = b.editPending(id)!!
        assertEquals("Slow boats on a quiet lake", again.prompt)
        val r = again.restore
        assertEquals(listOf("L1", "L2", "L3"), r.library.map { it.id })
        assertTrue("a video is known by its choice", r.library.first { it.id == "L2" }.isVideo); assertTrue(!r.library.first { it.id == "L1" }.isVideo)
        assertEquals(LibraryChoice(4.0, true), r.libraryChoices["L2"])
        assertEquals(listOf("c1"), r.clips.map { it.serverId }); assertTrue(r.clips.single().ready)
        assertEquals(1, r.photos.size); assertTrue(r.photos[0].data.contentEquals(byteArrayOf(7)))
        assertEquals(listOf("a".repeat(32)), r.dictationIds)
        val o = r.options!!
        assertTrue("Auto stays Auto", o.autoLength); assertEquals(2.5, o.minutes, 0.0); assertEquals("9:16", o.aspect); assertEquals("720p", o.resolution); assertEquals("story", o.platform)
        assertEquals("es", o.language); assertEquals(false, o.captions); assertEquals("cartoon", o.style); assertEquals(false, o.ownMediaOnly); assertEquals(listOf("fox"), o.lookChoice.cast)
        assertEquals(id, r.pendingId)
    }

    @Test fun `the same when the saved request is a file on the phone and nothing else survived`() {
        val dir = File.createTempFile("saved", "").let { it.delete(); it.mkdirs(); it }
        try {
            store = FileCreateQueueStore(dir)
            val id = failedRequest(signedIn(), withMemory = false)
            store = FileCreateQueueStore(dir)   // the process is gone: only the folder is left
            val r = restarted(id).editPending(id)!!.restore
            assertEquals(listOf("L1", "L2", "L3"), r.library.map { it.id }); assertEquals(listOf("c1"), r.clips.map { it.serverId }); assertEquals(1, r.photos.size); assertTrue(r.options!!.autoLength)
        } finally { dir.deleteRecursively() }
    }

    @Test fun `memory only adds detail, it never narrows what was saved`() {
        val job = QueuedCreate("r1", "u", "words", null, rich, library = listOf("A", "B"), choices = mapOf("B" to LibraryChoice(1.0, false)), clips = listOf("c1", "c2"), createdAt = 1)
        val memory = RestoreSnapshot(listOf(stub("A").copy(description = "from memory")), emptyMap(), listOf(ClipEntry("e", phase = ClipPhase.Ready, serverId = "c1", durationMs = 9000)))
        val s = SavedRequest.snapshot(job, emptyList(), memory)
        assertEquals(listOf("A", "B"), s.library.map { it.id }); assertEquals("from memory", s.library[0].description)
        assertEquals(listOf("c1", "c2"), s.clips.map { it.serverId }); assertEquals(9000L, s.clips[0].durationMs)
    }

    // ------------------------------------------------------------------------------------------------ requests saved by the released build (480718)

    /** The saved request exactly as the released build writes it (core/CreateQueue.kt `QueueCodec` is unchanged since 480718): hand-written JSON, v1. */
    private val releasedJson = """{"v":1,"id":"b6f1c2d4-0000-4000-8000-000000000001","owner":"user-1","brief":"Slow boats on a quiet lake",
      "options":{"minutes":3.0,"captions":true,"platform":"other","aspect":"16:9","resolution":"1080p","language":"auto","style":"auto","creditsMultiplier":1,
        "lookChoice":{"look":"auto","cast":[],"extras":[]},"ownMediaOnly":true,"autoLength":true},
      "files":[{"ref":"b6f1c2d4-0000-4000-8000-000000000001/p0.jpg","server":"media9"}],"library":["L1","L2"],"choices":{"L2":{"start":2.5,"sound":true}},
      "dictation":[],"clips":["c1"],"created":1764500000000,"status":"Failed","attempts":0,"netFailures":0,"next":0,"message":"Invalid request body","editable":true,"first":false}"""

    @Test fun `a request saved by build 480718 is read and restores`() {
        val job = QueueCodec.decode(releasedJson)!!
        assertEquals(QueueStatus.Failed, job.status); assertEquals(listOf("L1", "L2"), job.library)
        val s = SavedRequest.snapshot(job, emptyList(), null)
        assertEquals(listOf("L1", "L2"), s.library.map { it.id }); assertEquals(LibraryChoice(2.5, true), s.libraryChoices["L2"]); assertEquals(listOf("c1"), s.clips.map { it.serverId })
        assertTrue(s.options!!.autoLength); assertEquals(true, s.options!!.ownMediaOnly); assertEquals(job.id, s.pendingId)
    }

    @Test fun `a request encoded by the CURRENT codec decodes and restores, whole`() {
        val job = QueuedCreate("cur-1", "u", "Invented words about a harbour", "A title", rich, files = listOf(QueuedFile("cur-1/p0.jpg", taken = "2026-11-01", lat = 1.5, lon = 2.5, serverId = "m1")),
            library = (1..40).map { "L$it" }, choices = mapOf("L5" to LibraryChoice(3.0, true)), deck = null, dictation = listOf("b".repeat(32)), clips = listOf("c9"), createdAt = 9, status = QueueStatus.Failed, message = "Invalid request body", editable = true)
        val back = QueueCodec.decode(QueueCodec.encode(job))!!
        assertEquals(job, back)
        val s = SavedRequest.snapshot(back, emptyList(), null)
        assertEquals(40, s.library.size); assertEquals(LibraryChoice(3.0, true), s.libraryChoices["L5"]); assertTrue(s.library.first { it.id == "L5" }.isVideo)
        assertEquals(listOf("c9"), s.clips.map { it.serverId }); assertEquals(listOf("b".repeat(32)), s.dictationIds); assertEquals(rich, s.options)
        assertEquals("Invented words about a harbour", back.brief)
    }

    @Test fun `the wire format of the saved request has not changed - the released JSON reads back the same after a round trip`() {
        val job = QueueCodec.decode(releasedJson)!!
        assertEquals(job, QueueCodec.decode(QueueCodec.encode(job)))
        // the keys the released build writes are still the keys written now
        val keys = kotlinx.serialization.json.Json.parseToJsonElement(QueueCodec.encode(job)) as kotlinx.serialization.json.JsonObject
        for (k in listOf("v", "id", "owner", "brief", "options", "files", "library", "choices", "dictation", "clips", "created", "status", "attempts", "netFailures", "next", "message", "editable", "first")) assertTrue(k, k in keys)
    }

    // ------------------------------------------------------------------------------------------------ big requests

    @Test fun `300 library items asked at 150 ms each all come back, in order, well inside the limit`() = runTest {
        val items = (1..300).map { stub("p$it") }
        var active = 0; var peak = 0
        val r = AttachRestore.library(items) { id -> active++; peak = maxOf(peak, active); delay(150); active--; Check.Found(items.first { it.id == id }) }
        assertEquals(items.map { it.id }, r.items.map { it.id }); assertEquals(0, r.gone); assertEquals(0, r.unchecked)
        assertTrue("a few at a time, never one by one nor all at once", peak in 2..AttachRestore.PARALLEL)
        val limit = (300.0 / AttachRestore.PARALLEL).let { Math.ceil(it).toLong() } * 150
        assertTrue("took $currentTime ms, expected about $limit", currentTime <= limit + 150)
        assertTrue(currentTime < RestoreLimits.overallMillis(300))
    }

    @Test fun `500 items with a slow server (1 s each) still all come back because the limit grows with the count`() = runTest {
        val items = (1..500).map { stub("p$it") }
        val r = AttachRestore.library(items) { id -> delay(1_000); Check.Found(items.first { it.id == id }) }
        assertEquals(500, r.items.size); assertEquals(0, r.unchecked)
        assertTrue(currentTime <= RestoreLimits.overallMillis(500)); assertTrue(RestoreLimits.overallMillis(500) > RestoreLimits.overallMillis(50)); assertEquals(60_000L, RestoreLimits.overallMillis(10))
    }

    @Test fun `an item that cannot be checked - no connection, a hung ask, a limit reached - is kept, never dropped`() = runTest {
        val items = (1..20).map { stub("p$it") }
        // no connection: Unknown for all
        assertEquals(20, AttachRestore.library(items) { Check.Unknown }.items.size)
        // one ask hangs for ever: given up alone after its own limit, the other 19 are answered normally
        val r = AttachRestore.library(items) { id -> if (id == "p3") CompletableDeferred<Check<MediaPhoto>>().await() else Check.Found(items.first { it.id == id }) }
        assertEquals(20, r.items.size); assertEquals(0, r.gone)
        // the overall limit comes first: what was not answered is kept and counted as unchecked
        val late = AttachRestore.library(items, overallMillis = 1_000, perAskMillis = 100_000) { delay(10_000); Check.Found(items.first()) }
        assertEquals(items.map { it.id }, late.items.map { it.id }); assertEquals(20, late.unchecked)
    }

    @Test fun `an item that is gone is counted and said once`() = runTest {
        val items = (1..30).map { stub("p$it") }
        val r = AttachRestore.library(items) { id -> if (id in setOf("p4", "p9")) Check.Gone else Check.Found(items.first { it.id == id }) }
        assertEquals(28, r.items.size); assertEquals(2, r.gone)
        assertEquals("2 of your files are no longer available and were left out.", DraftNotice.text(r.gone, 0))
    }

    @Test fun `300 saved library items all come back through the saved request and the check`() = runBlocking<Unit> {
        backend.startError = ApiError.TooManyVideos(6)
        val ids = (1..300).map { "L$it" }
        signedIn().submitStart("Many pictures of a market", rich, libraryMedia = ids, holdMillis = 0)
        val id = store.all().single().id
        val s = restarted(id).editPending(id)!!.restore   // fresh process
        val r = AttachRestore.library(s.library) { i -> Check.Found(stub(i)) }
        assertEquals(ids, r.items.map { it.id })
    }

    // ------------------------------------------------------------------------------------------------ the hand-over

    @Test fun `editing does not delete the saved request, and the card is still there after another restart`() {
        val a = signedIn()
        val id = failedRequest(a, withMemory = true)
        a.editPending(id)!!
        assertNotNull("still saved", store.load(id)); assertEquals(1, a.state.value.pending.size)
        // the app dies between the tap and the restored draft: after the restart the card and the whole request are there
        val b = restarted(id)
        assertEquals(id, b.state.value.pending.single().id)
        assertEquals(listOf("L1", "L2", "L3"), b.editPending(id)!!.restore.library.map { it.id })
    }

    @Test fun `the saved request goes only when the new request is saved`() = runBlocking<Unit> {
        val a = signedIn()
        val id = failedRequest(a, withMemory = true)
        val again = a.editPending(id)!!
        backend.startError = null
        val out = a.submitStart(again.prompt, again.restore.options!!, emptyList(), emptyList(), again.restore.library.map { it.id }, clipIds = again.restore.clips.mapNotNull { it.serverId }, libraryChoices = again.restore.libraryChoices, replaces = again.restore.pendingId, holdMillis = 0)
        assertTrue(out is SubmitOutcome.Accepted)
        assertNull("the old request is gone", store.load(id)); assertTrue(a.state.value.pending.none { it.id == id })
        assertTrue("the new request has its own id", backend.startCalls.last().second != id)
        assertEquals(listOf(listOf("L1", "L2", "L3")), backend.startLibrary.takeLast(1))
    }

    @Test fun `a request refused again for good keeps the whole selection in its own saved request, and the old one is replaced`() = runBlocking<Unit> {
        val a = signedIn()
        val id = failedRequest(a, withMemory = true)
        val again = a.editPending(id)!!
        a.submitStart(again.prompt, again.restore.options!!, emptyList(), emptyList(), again.restore.library.map { it.id }, libraryChoices = again.restore.libraryChoices, replaces = again.restore.pendingId, holdMillis = 0)   // the fake still refuses it
        assertNull(store.load(id))
        val fresh = a.state.value.pending.single()
        assertTrue(fresh.state is PendingVideo.State.Failed)
        assertEquals(listOf("L1", "L2", "L3"), store.load(fresh.id)!!.library); assertEquals(LibraryChoice(4.0, true), store.load(fresh.id)!!.choices["L2"])
    }

    @Test fun `if the new request is stopped on the Create screen the old saved request stays`() = runBlocking<Unit> {
        val a = signedIn()
        val id = failedRequest(a, withMemory = true)
        backend.startError = ApiError.Blocked("not allowed")   // a refusal Create reads in place: the draft stays on Create, nothing new is kept
        val again = a.editPending(id)!!
        val out = a.submitStart(again.prompt, again.restore.options!!, emptyList(), emptyList(), again.restore.library.map { it.id }, replaces = again.restore.pendingId, holdMillis = 5_000)
        assertTrue(out is SubmitOutcome.Stopped)
        assertNotNull("the old request is the only copy: it stays", store.load(id)); assertEquals(listOf(id), a.state.value.pending.map { it.id })
    }

    @Test fun `Remove on the card keeps its behaviour - gone from the screen at once, kept while the undo time runs, deleted when it is over, undo brings it back`() = runBlocking<Unit> {
        val a = signedIn()
        val id = failedRequest(a, withMemory = true)
        a.removePending(id)
        assertTrue(a.state.value.pending.isEmpty()); assertNotNull(store.load(id))
        a.undo.undo()
        assertEquals(id, a.state.value.pending.single().id)
        a.removePending(id); a.undo.flush()
        waitFor("deleted when the undo time is over") { store.load(id) == null }
        assertTrue(a.state.value.pending.isEmpty()); assertEquals(0, (store as? MemoryCreateQueueStore)?.fileCount ?: 0)
    }

    @Test fun `the screens are wired - the card's edit hands over its saved request, Create replaces it, options and dictation ids are restored, a discard keeps the card`() {
        fun src(f: String) = File("src/main/kotlin/com/videomk/app/$f").readText()
        val composer = src("ui/ComposerViewModel.kt")
        assertTrue(composer.contains("snapshot.options?.let { restoreOptions(it) }")); assertTrue(composer.contains("snapshot.dictationIds.forEach { better.ids.add(it) }"))
        assertTrue(composer.contains("replaces = handedFrom")); assertTrue(composer.substringAfter("fun discardDraft()").take(40).contains("handedFrom = null"))
        assertTrue(src("ui/CreateScreen.kt").contains("replaces = out.replaces"))
        assertTrue(src("ui/LibraryScreen.kt").contains("app.editPending(entry.pending.id)?.let { e -> newVideo(null); composer.text = e.prompt; composer.restoreAttachments(e.restore, container?.mediaApi)"))
        // the tap itself deletes nothing
        assertTrue(!src("ui/AppViewModel.kt").substringAfter("fun editPending(").substringBefore("fun restoreFor(").contains("dismissPending("))
    }
}
