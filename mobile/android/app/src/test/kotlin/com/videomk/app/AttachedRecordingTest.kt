package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File

/** What the device says about the one recording, scripted. */
private class OneRecording(var state: WaitState) : MediaSource {
    val released = mutableListOf<String>()
    override fun state(w: MediaWait) = state
    override fun release(w: MediaWait) { released += w.id }
}

/** What Create really sent as My media ids. */
private class SentLibrary(val inner: FakeBackend) : Backend by inner {
    val library = mutableListOf<List<String>>()
    override suspend fun startVideo(prompt: String, clientRequestId: String, options: CreateOptions, media: List<String>, mediaMeta: kotlinx.serialization.json.JsonObject?, libraryMedia: List<String>, brief: kotlinx.serialization.json.JsonObject?, deck: String?, dictationIds: List<String>, clipIds: List<String>, libraryChoices: Map<String, LibraryChoice>, priceToken: String?): StartedVideo {
        library += libraryMedia
        return inner.startVideo(prompt, clientRequestId, options, media, mediaMeta, libraryMedia, brief, deck, dictationIds, clipIds, libraryChoices, priceToken)
    }
}

private class NoPlans : QueueScheduler {
    override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean) {}
    override fun cancel(id: String) {}
}

/**
 * R315 (part of R314). A person attached a recording made on the phone (85 s, portrait) and tapped Create while it was still going up. The request check was told nothing about it
 * (`media_count` counts photos, a video without an id was not sent), so it answered as if nothing were attached, under the title "We can't make this one".
 *
 *  A. the request check is told how many attached phone videos have no id yet: `videos_pending`
 *  B. a recording that is attached is never left out because Create was tapped early: one still being read holds Create, one still uploading goes with the request as a wait
 *  C. `reason: "needs_media"` reads "Attach your recording", with the server's sentence, no suggestion card, and the way back to the form
 */
@OptIn(ExperimentalCoroutinesApi::class)
class AttachedRecordingTest {
    private lateinit var server: MockWebServer
    private lateinit var api: ApiClient

    @Before fun setUp() { Txt.provider = JvmStringProvider(); server = MockWebServer().apply { start() }; api = ApiClient(configFor(server), FixedAuth(), appVersion = "9.9") }
    @After fun tearDown() { server.close(); Txt.provider = JvmStringProvider() }

    private val mib = 1024L * 1024
    private fun recording(phase: RawPhase, sent: Long = 0, libId: String? = null, failure: RawFailure? = null, held: Boolean = false, retryAt: Long = 0) =
        RawItem("w1", "content://v/w1", 650 * mib, "video/mp4", durationMs = 85_000, hasAudio = true, phase = phase, sent = sent, failure = failure, held = held, transient = true, libId = libId, retryAt = retryAt)
    private fun clip(id: String, phase: ClipPhase, serverId: String? = null) = ClipEntry(id = id, phase = phase, serverId = serverId)
    private fun parse(s: String) = IntakeResult.fromJson(Json.parseToJsonElement(s).jsonObject)

    // ---------------------------------------------------------------------------------------------------- A. videos_pending
    @Test fun `the check carries videos_pending as a whole number, only when there is one, and never more than the server takes`() {
        val body = IntakeRequest("Add subtitles to my recording", CreateOptions(), 0, videosPending = 1).toJson()
        assertEquals("1", body["videos_pending"]!!.jsonPrimitive.content); assertFalse(body["videos_pending"]!!.jsonPrimitive.isString)
        assertEquals("photos only, as before", 0, body["media_count"]!!.jsonPrimitive.content.toInt())
        assertFalse("videos_pending" in IntakeRequest("A walk by the lake", CreateOptions(), 2).toJson())
        assertFalse("videos_pending" in IntakeRequest("A walk by the lake", CreateOptions(), 2, videosPending = -3).toJson())
        assertEquals("the server reads more than 100 as none", 100, IntakeRequest("A walk by the lake", CreateOptions(), 0, videosPending = 250).toJson()["videos_pending"]!!.jsonPrimitive.content.toInt())
        // later turns of the question flow say it again
        assertEquals(2, IntakeRequest("A walk by the lake", CreateOptions(), 0, listOf(Answer.Skip("tone")), videosPending = 2).toJson()["videos_pending"]!!.jsonPrimitive.content.toInt())
    }

    @Test fun `on the wire videos_pending sits next to media_count in the brief call`() = runBlocking {
        server.enqueue(json(body = """{"status":"ok","brief":{}}"""))
        api.brief(IntakeRequest("Add subtitles to my recording", CreateOptions(), 0, videosPending = 1).toJson())
        val r = server.takeRequest()
        assertEquals("/prod/users/user-1/videos/brief", r.url.encodedPath)
        val b = Json.parseToJsonElement(r.body!!.utf8()).jsonObject
        assertEquals(1, b["videos_pending"]!!.jsonPrimitive.content.toInt()); assertEquals(0, b["media_count"]!!.jsonPrimitive.content.toInt())
        assertFalse("library_media" in b); assertFalse("video_assets" in b)
    }

    @Test fun `a recording counts from the moment it is attached until it has an id - waiting, uploading, being prepared, held, waiting for its next try`() {
        val onItsWay = listOf(
            recording(RawPhase.Waiting), recording(RawPhase.Uploading, sent = 200 * mib), recording(RawPhase.Processing, sent = 650 * mib),
            recording(RawPhase.Waiting, held = true),                                                // waiting for Wi-Fi
            recording(RawPhase.Waiting, retryAt = 5_000),                                            // R294: waiting for its next automatic try
            recording(RawPhase.Failed, failure = RawFailure(RawProblem.Offline)),                    // no connection: it carries on by itself
            recording(RawPhase.Failed, failure = RawFailure(RawProblem.Upload)),                     // "Try again" can fix it: it goes with the request as a wait
        )
        for (r in onItsWay) assertEquals("${r.phase} ${r.failure}", 1, CreateHold.videosPending(listOf(WaitMapping.ofRaw(r))))
        // ready: it has an id and is sent as one (`library_media`), so it is not counted twice
        assertEquals(0, CreateHold.videosPending(listOf(WaitMapping.ofRaw(recording(RawPhase.Ready, libId = "lib-1")))))
        // failed for good (a file the server does not take), or nobody knows it any more: not in the video, not counted
        assertEquals(0, CreateHold.videosPending(listOf(WaitMapping.ofRaw(recording(RawPhase.Failed, failure = RawFailure(RawProblem.Unsupported))), WaitMapping.ofRaw(null))))
    }

    @Test fun `short clips that are not ready count too, a pick still being read counts, and the number is capped`() {
        val clips = listOf(clip("a", ClipPhase.Queued), clip("b", ClipPhase.Uploading(1, 2)), clip("c", ClipPhase.Analysing(), "s3"), clip("d", ClipPhase.Ready, "s4"), clip("e", ClipPhase.Failed(ClipFailure(VideoProblem.BadFile))))
        assertEquals("queued, uploading and analysing", 3, CreateHold.videosPending(clips.map { WaitMapping.ofClip(it) }))
        assertEquals(1, CreateHold.videosPending(emptyList(), arriving = 1))
        assertEquals(4, CreateHold.videosPending(clips.map { WaitMapping.ofClip(it) }, arriving = 1))
        assertEquals(0, CreateHold.videosPending(emptyList(), arriving = -2))
        assertEquals(CreateHold.MAX_PENDING, CreateHold.videosPending(List(300) { WaitState.Busy(10) }, arriving = 40))
    }

    @Test fun `the composer tells the check about every phone video without an id`() {
        val vm = File("src/main/kotlin/com/videomk/app/ui/ComposerViewModel.kt").readText()
        assertTrue("the request carries it, on the first turn and on the turns of the question flow", vm.substringAfter("private fun request(answers: List<Answer>): IntakeRequest").substringBefore("private val arrivals").contains("videosPending = videosPending()"))
        val count = vm.substringAfter("private fun videosPending(): Int {").substringBefore("\n    }")
        assertTrue("whole videos by their state", count.contains("wholeItems.map { com.videomk.app.core.WaitMapping.ofRaw(it) }"))
        assertTrue("clips that are not sent by id", count.contains("it.serverId in sent") && count.contains("WaitMapping.ofClip(it)"))
        assertTrue("picks still being read", count.contains("arrivals.pending"))
        assertTrue("a presentation has no videos", count.contains("if (deck.ready != null) return 0"))
    }

    // ---------------------------------------------------------------------------------------------------- B. never left out
    @Test fun `picks that are still being read are counted from the pick until each is a tile`() = runTest {
        val a = Arrivals()
        assertEquals(0, a.pending); assertFalse(CreateHold.holds(a.pending)); assertTrue("nothing to wait for", a.settle(1_000)); assertEquals(0L, currentTime)
        a.begin(2); assertEquals(2, a.pending); assertTrue(CreateHold.holds(a.pending))
        a.begin(0); a.begin(-1); assertEquals(2, a.pending)
        a.end(1); assertEquals(1, a.pending); assertTrue(CreateHold.holds(a.pending))
        a.end(5); assertEquals("never below none", 0, a.pending); assertFalse(CreateHold.holds(a.pending))
    }

    @Test fun `Create tapped while a recording is still being read goes on by itself the moment it is a tile, with the recording`() = runTest {
        val arrivals = Arrivals()
        val draft = mutableListOf<String>()           // the tiles of the draft
        var sent: List<String>? = null                // what the send took
        arrivals.begin(1)
        launch { try { delay(1_200); draft += "w1" } finally { arrivals.end(1) } }   // the phone reads the video's length, then it is a tile
        // the tap: the hold, then exactly what a tap would have done
        assertTrue(CreateHold.holds(arrivals.pending))
        val tap = launch { val settled = arrivals.settle(CreateHold.ARRIVAL_WAIT_MILLIS); if (CreateHold.after(settled, overTotal = false, willCheck = false) == CreateHold.After.Send) sent = draft.toList() }
        advanceTimeBy(1_000); assertNull("nothing is sent while the video is being read", sent); assertTrue(tap.isActive)
        advanceTimeBy(300); assertEquals("sent with the recording, without another tap", listOf("w1"), sent)
    }

    @Test fun `a hold ends in the check, the send, or the form as it was - never in a send without the recording`() = runTest {
        assertEquals(CreateHold.After.Check, CreateHold.after(settled = true, overTotal = false, willCheck = true))
        assertEquals(CreateHold.After.Send, CreateHold.after(settled = true, overTotal = false, willCheck = false))
        assertEquals(CreateHold.After.OverTotal, CreateHold.after(settled = true, overTotal = true, willCheck = true))
        for (over in listOf(true, false)) for (check in listOf(true, false)) assertEquals(CreateHold.After.Restore, CreateHold.after(settled = false, overTotal = over, willCheck = check))
        // a file that never answers: the hold gives up after its limit, and says so by not being settled
        val stuck = Arrivals().also { it.begin(1) }
        val started = currentTime
        assertFalse(stuck.settle(CreateHold.ARRIVAL_WAIT_MILLIS)); assertEquals(CreateHold.ARRIVAL_WAIT_MILLIS, currentTime - started); assertEquals(1, stuck.pending)
        // cancelled by the person (the close icon during "Checking your request"): the wait simply ends
        val job = launch { stuck.settle(CreateHold.ARRIVAL_WAIT_MILLIS) }
        advanceTimeBy(500); job.cancel(); assertEquals(1, stuck.pending)
    }

    @Test fun `Create tapped while the recording is uploading - the saved request waits for it and Create is sent with it, never without`() = runBlocking<Unit> {
        val fake = FakeBackend(); val backend = SentLibrary(fake)
        val media = OneRecording(WaitState.Busy(37, 400 * mib))
        val store = MemoryCreateQueueStore()
        val runner = CreateQueueRunner(store, { backend }, { "me" }, { 1_000_000L }, NoPlans(), Dispatchers.Unconfined, replayDelayMillis = 0, media = media)
        val wait = MediaWait(MediaWait.Kind.Whole, "w1", 85.0, sound = true, bytes = 650 * mib)
        runner.enqueueInputs(QueuedCreate(id = "req-0315", owner = "me", brief = "Add subtitles to my recording", title = null, options = CreateOptions(), createdAt = 1_000_000L, waits = listOf(wait), phoneVideos = 1), emptyList())
        // the upload is the first phase: the card says so, and nothing is asked of the server yet
        val first = runner.run("req-0315") as RunResult.Retry
        assertTrue(fake.startCalls.isEmpty()); assertEquals(PendingVideo.State.Uploading(0, 1), first.job.toPending(media).state); assertEquals(37, first.job.toPending(media).uploadPercent)
        // all the bytes are up and the server is preparing it: still waiting
        media.state = WaitState.Busy(99)
        assertTrue(runner.run("req-0315") is RunResult.Retry); assertTrue(fake.startCalls.isEmpty())
        // R294: a hiccup is tried again by the app itself; the request keeps waiting and nobody is asked anything
        media.state = WaitState.Backoff(1_005_000L, 37)
        val retrying = runner.run("req-0315") as RunResult.Retry
        assertTrue(retrying.job.toPending(media).state is PendingVideo.State.Retrying); assertTrue(fake.startCalls.isEmpty())
        // ready: Create goes by itself, with the recording as a My media id and its sound
        media.state = WaitState.Ready("lib-85")
        assertTrue(runner.run("req-0315") is RunResult.Accepted)
        assertEquals(listOf(listOf("lib-85")), backend.library); assertEquals(1, fake.startCalls.size); assertEquals(listOf("w1"), media.released)
    }

    @Test fun `only after the retries gave up is the person told, on the card, and the request is still not sent without the recording`() = runBlocking<Unit> {
        val fake = FakeBackend()
        val media = OneRecording(WaitState.Failed(canRetry = true, why = WaitWhy.Sending))
        val runner = CreateQueueRunner(MemoryCreateQueueStore(), { fake }, { "me" }, { 1_000_000L }, NoPlans(), Dispatchers.Unconfined, replayDelayMillis = 0, media = media)
        runner.enqueueInputs(QueuedCreate(id = "req-0316", owner = "me", brief = "Add subtitles to my recording", title = null, options = CreateOptions(), createdAt = 1_000_000L, waits = listOf(MediaWait(MediaWait.Kind.Whole, "w1", 85.0)), phoneVideos = 1), emptyList())
        val res = runner.run("req-0316") as RunResult.Retry
        val state = res.job.toPending(media).state as PendingVideo.State.VideosFailed
        assertEquals(1, state.count); assertTrue(state.canRetry); assertEquals(WaitWhy.Sending, state.why)
        assertTrue("nothing was sent without it", fake.startCalls.isEmpty()); assertEquals(1, res.job.waits.size)
    }

    @Test fun `the composer holds Create for a pick that is being read and hands the ones still uploading to the request`() {
        val vm = File("src/main/kotlin/com/videomk/app/ui/ComposerViewModel.kt").readText()
        val create = vm.substringAfter("fun create(intake: IntakeApi?").substringBefore("private fun willCheck")
        val hold = "if (com.videomk.app.core.CreateHold.holds(arrivals.pending)) { holdForArrivals(intake); return }"
        assertTrue("the hold is there", create.contains(hold))
        assertTrue("before the send and before the check", create.indexOf(hold) < create.indexOf("goOnWithoutReview()") && create.indexOf(hold) < create.indexOf("IntakeCheck(intake)"))
        val held = vm.substringAfter("private fun holdForArrivals(intake: IntakeApi?) {").substringBefore("private fun handle(r: IntakeResult)")
        assertTrue("the form is locked and Cancel works (the check phase)", held.contains("fire(E.Tap(willCheck = true))") && held.contains("checkJob = viewModelScope.launch"))
        assertTrue(held.contains("arrivals.settle(com.videomk.app.core.CreateHold.ARRIVAL_WAIT_MILLIS)"))
        assertTrue("the form comes back when a video never arrives", held.contains("After.Restore -> { fire(E.Cancel); inlineError ="))
        // the pick: counted from the pick until the route has made its tiles, whatever happens to the reading
        assertTrue(vm.contains("arrivals.begin(take.size)") && vm.contains("try { routeVideos(take, places, c) } finally { arrivals.end(take.size) }"))
        // what is still uploading goes with the request as a wait (R253), and the screen passes the waits on
        assertTrue(vm.substringAfter("fun peekForSend(): Outgoing {").substringBefore("private var handedFrom").contains("waits = wholeWaits + clipWaits"))
        assertTrue(File("src/main/kotlin/com/videomk/app/ui/CreateScreen.kt").readText().contains("waits = out.waits, phoneVideos = out.phoneVideos"))
    }

    // ---------------------------------------------------------------------------------------------------- C. "Attach your recording"
    @Test fun `the reason is read when the server names it and its absence changes nothing`() {
        val needs = parse("""{"status":"not_supported","reason":"needs_media","message":"For this, VideoMK needs your recording. Attach your video or photos and create again.","suggestion":""}""") as IntakeResult.NotSupported
        assertEquals("needs_media", needs.reason); assertEquals("For this, VideoMK needs your recording. Attach your video or photos and create again.", needs.message); assertEquals("", needs.suggestion)
        assertEquals(IntakeResult.NotSupported("Sorry", "Try this"), parse("""{"status":"not_supported","message":"Sorry","suggestion":"Try this"}"""))   // an older server
        assertNull((parse("""{"status":"not_supported","message":"Sorry","reason":"  "}""") as IntakeResult.NotSupported).reason)
        assertNull("not a word", (parse("""{"status":"not_supported","message":"Sorry","reason":7}""") as IntakeResult.NotSupported).reason)
        assertNull((parse("""{"status":"unsafe"}""") as IntakeResult.NotSupported).reason)
        assertEquals("a reason on any other answer is ignored", IntakeResult.Blocked("Nope"), parse("""{"status":"blocked","message":"Nope","reason":"needs_media"}"""))
    }

    @Test fun `needs_media reads Attach your recording with the server's sentence and no suggestion card, in English and in Spanish`() {
        val stop = CreateErrors.fromCheck(IntakeResult.NotSupported("For this, VideoMK needs your recording. Attach your video or photos and create again.", "", "needs_media")) as CreateStop.NotSupported
        assertTrue(stop.needsMedia); assertEquals("For this, VideoMK needs your recording. Attach your video or photos and create again.", stop.message)
        assertNull("an empty suggestion draws no card", stop.suggestion)
        assertEquals("Attach your recording", Txt.s(CreateErrors.notSupportedTitle(stop)))
        assertFalse("the server's sentence is drawn under the title", CreateErrors.repeats(Txt.s(CreateErrors.notSupportedTitle(stop)), stop.message))
        Txt.provider = JvmStringProvider("es")
        try { assertEquals("Adjunta tu grabación", Txt.s(CreateErrors.notSupportedTitle(stop))) } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `every other refusal keeps its title`() {
        for (reason in listOf(null, "", "something_new", "NEEDS_MEDIA")) {
            val stop = CreateErrors.fromCheck(IntakeResult.NotSupported("VideoMK can't make a live stream.", "A short video about the match", reason)) as CreateStop.NotSupported
            assertFalse("$reason", stop.needsMedia); assertEquals("$reason", "We can't make this one", Txt.s(CreateErrors.notSupportedTitle(stop))); assertEquals("A short video about the match", stop.suggestion)
        }
        assertEquals(CreateStop.NotSupported("Sorry", "Try this"), CreateErrors.fromCheck(IntakeResult.NotSupported("Sorry", "Try this")))
        Txt.provider = JvmStringProvider("es")
        try { assertEquals("No podemos crear este video", Txt.s(CreateErrors.notSupportedTitle(CreateStop.NotSupported("x", null)))) } finally { Txt.provider = JvmStringProvider() }
    }

    @Test fun `the sheet draws that title, hides an empty suggestion, and its button goes back to the form like Edit request`() {
        val sheet = File("src/main/kotlin/com/videomk/app/ui/CreateSheets.kt").readText().substringAfter("private fun androidx.compose.foundation.layout.ColumnScope.StopBody(")
        assertTrue(sheet.contains("is CreateStop.NotSupported -> StopText(stringResource(CreateErrors.notSupportedTitle(stop)), stop.message, stop.suggestion, null)"))
        assertTrue("no card without a suggestion", sheet.contains("if (t.suggestion != null) Row("))
        assertTrue("not a pause: the primary is the way back to the form", sheet.contains("val calm = stop is CreateStop.Paused || stop is CreateStop.Plan"))
        assertTrue(sheet.contains("else -> PrimaryButton(stringResource(R.string.summary_edit_request), { composer.dismissSheet() }, Modifier.testTag(\"editRequest\"))"))
    }
}
