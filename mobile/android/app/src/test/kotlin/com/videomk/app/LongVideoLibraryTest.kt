package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/**
 * R237 (owner, 30 Nov): a video already in My media is footage like one from the phone, with NO upload; a short video is never refused or warned about; Trim is offered only from 15 s.
 * Fake reader, fake API, fake storage: no network, no spend.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class LongVideoLibraryTest {
    @Before fun english() { Txt.provider = JvmStringProvider("en") }

    private val libCaps = LvCaps.fromJson(LvFixtures.obj("caps_pro_library.json")["long_video"]!!.jsonObject)!!
    private fun vid(id: String, seconds: Double?, bytes: Long = 9_000_000_000L, audio: Boolean = true) =
        MediaPhoto(id, null, "2026-11-20T10:00:00Z", null, 3840, 2160, bytes, "https://thumb/$id", kind = MediaKind.Video, duration = seconds, hasAudio = audio, original = true, posterUrl = "https://poster/$id")

    private class NoReader : LvMediaReader { var asked = 0; override suspend fun read(handle: Any): LvRead? { asked++; return null } }
    private class RecApi : LongVideoApi by NoApi {
        val quotes = mutableListOf<List<LvFacts>>()
        override suspend fun quote(videos: List<LvFacts>, targetSeconds: Int?): LvQuote {
            quotes += videos
            val rows = videos.map { v -> val m = v.billedSeconds / 60.0; LvQuoteVideo(m, maxOf(1, Math.ceil(m / 5.0 - 1e-9).toInt()), null) }
            return LvQuote(rows.sumOf { it.credits }, rows, true, emptyList(), "pro", 30.0, 31.5, 60, false, true, 120, 240, null, false)
        }
    }
    private object NoApi : LongVideoApi {
        override suspend fun quote(videos: List<LvFacts>, targetSeconds: Int?) = error("no")
        override suspend fun quoteUploaded(videos: List<LvQuoteUpload>, targetSeconds: Int?) = error("no")
        override suspend fun uploadSlot(sizeBytes: Long, contentType: String, multipart: Boolean) = error("no")
        override suspend fun partUrls(uploadId: String, partNumbers: List<Int>) = error("no")
        override suspend fun completeUpload(uploadId: String, parts: List<LvDonePart>) = error("no")
        override suspend fun start(request: LvStartRequest) = error("no")
        override suspend fun job(id: String) = error("no")
        override suspend fun list(limit: Int, cursor: String?) = error("no")
        override suspend fun cancel(id: String, deleteOriginals: Boolean) = error("no")
        override suspend fun resume(id: String) = error("no")
    }
    private fun TestScope.draft(reader: LvMediaReader, api: LongVideoApi?, caps: LvCaps? = libCaps) = LongVideoDraft(this, reader, { api }, { caps }, { }, now = { currentTime })

    // ---- the capabilities and the wire

    @Test fun `the capabilities flag says the server reads My media videos, an older server does not`() {
        assertTrue(libCaps.librarySource); assertEquals(15.0, libCaps.trimMinSourceSeconds, 0.0)
        val old = LvCaps.fromJson(LvFixtures.obj("caps_pro_available.json")["long_video"]!!.jsonObject)!!
        assertFalse("absent means false", old.librarySource); assertEquals("absent means 15", 15.0, old.trimMinSourceSeconds, 0.0)
    }

    @Test fun `a library video is quoted and started by its item id, never by an upload`() {
        val f = LvFacts(1011.0, 3840, 2160, null, null, true, 9_000_000_000L, LvTrim(60.0, 420.0), "a1a1a1a1a1a1a1a1")
        val q = f.toQuoteJson()
        assertEquals(setOf("library_item_id", "trim"), q.keys); assertEquals("a1a1a1a1a1a1a1a1", q["library_item_id"]!!.jsonPrimitive.content)
        assertEquals(setOf("library_item_id"), LvFacts(300.0, libraryItemId = "b2b2b2b2b2b2b2b2").toQuoteJson().keys)
        assertTrue("a phone video still sends its facts", LvFacts(300.0, 1920, 1080).toQuoteJson().containsKey("minutes"))
        val body = LvStartRequest(listOf(LvStartVideo("", "Beach 4K.mov", LvTrim(60.0, 420.0), "a1a1a1a1a1a1a1a1"), LvStartVideo("0123456789abcdef0123456789abcdef.mp4", "Clip.mp4")), "lv-11111111-2222-3333-4444-555555555555", "the key moments").toJson()
        val vs = body["videos"]!!.jsonArray.map { it.jsonObject }
        assertEquals("a1a1a1a1a1a1a1a1", vs[0]["library_item_id"]!!.jsonPrimitive.content); assertFalse(vs[0].containsKey("upload_id")); assertEquals(60.0, vs[0]["trim"]!!.jsonObject["start_s"]!!.jsonPrimitive.content.toDouble(), 0.0)
        assertEquals("0123456789abcdef0123456789abcdef.mp4", vs[1]["upload_id"]!!.jsonPrimitive.content); assertFalse(vs[1].containsKey("library_item_id"))
        val fx = LvFixtures.obj("start_library_mixed.json")["videos"]!!.jsonArray.map { it.jsonObject }
        assertEquals("the shared fixture has the same shape", vs.map { it.keys - "name" }, fx.map { it.keys - "name" })
    }

    @Test fun `the new refusals land in their own classes and the failed job offers Choose another`() {
        for (n in listOf("err_library_item_not_found.json", "err_library_item_not_video.json", "err_library_item_not_ready.json")) {
            val f = LvFixtures.obj(n)
            val got = LvError.of(f["status"]!!.jsonPrimitive.content.toInt(), f["body"].toString(), f["headers"]!!.jsonObject["Retry-After"]?.jsonPrimitive?.content?.toIntOrNull())
            assertEquals(n, f["expect"]!!.jsonPrimitive.content, got.javaClass.simpleName)
        }
        assertFalse("gone is the person's to fix, not a retry", LvError.LibraryGone(null).transient); assertTrue("still being added: a moment", LvError.LibraryNotReady(null, 30).transient)
        assertEquals("library_gone", LvQueueMachine.codeOf(LvError.LibraryGone(null)))
        val failed = LvFailure.of(LvJob.fromJson(LvFixtures.obj("job_failed_library_gone.json")))!!
        assertEquals(LvFailureKind.SourceMissing, failed.kind); assertEquals(LvAction.ChooseAnother, failed.action); assertTrue(failed.chargedZero); assertTrue("the server's own sentence", failed.message!!.contains("no longer in My media"))
        val view = LvFailureRules.ofRequest(lvRequest().copy(state = LvQueueState.Failed, failureCode = "library_gone", failureMessage = "We could not find this video in My media. It may have been deleted. Choose another video."), true, 0L, java.time.ZoneId.of("UTC"))
        assertEquals(LvAction.ChooseAnother, view.primary); assertEquals(LvAction.BackToList, view.secondary); assertTrue(view.body!!.contains("Choose another video"))
    }

    // ---- footage from My media: no read on the phone, no upload

    @Test fun `My media videos become ready chips at once with their poster and length and the quote names the items`() = runTest {
        val reader = NoReader(); val api = RecApi(); val d = draft(reader, api)
        val r = d.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 1011.0), vid("b2b2b2b2b2b2b2b2", 17.0)))
        assertEquals(LvAddResult(2, 0), r)
        assertEquals(listOf(LvFootagePhase.Ready, LvFootagePhase.Ready), d.state.footage.map { it.phase })
        val f = d.state.footage.first()
        assertEquals("https://poster/a1a1a1a1a1a1a1a1", f.posterUrl); assertEquals(1011.0, f.seconds!!, 0.0); assertTrue(f.fromLibrary); assertEquals("library:a1a1a1a1a1a1a1a1", f.handle)
        assertEquals("nothing is read on the phone", 0, reader.asked)
        advanceUntilIdle()
        assertEquals(listOf("a1a1a1a1a1a1a1a1", "b2b2b2b2b2b2b2b2"), api.quotes.last().map { it.libraryItemId })
        assertEquals("1011 s = 4 credits, 17 s = 1", 5, (d.state.live as LvLive.Priced).quote.credits)
    }

    @Test fun `a library video can be trimmed, the trim survives the picker and the price follows it`() = runTest {
        val api = RecApi(); val d = draft(NoReader(), api)
        d.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 1011.0))); advanceUntilIdle()
        val id = d.state.footage.single().id
        d.setTrim(id, LvTrim(60.0, 420.0)); advanceUntilIdle()
        assertEquals(LvTrim(60.0, 420.0), api.quotes.last().single().trim); assertEquals(2, (d.state.live as LvLive.Priced).quote.credits)
        d.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 1011.0), vid("b2b2b2b2b2b2b2b2", 300.0)))   // the picker opens again and one more is chosen
        assertEquals(LvTrim(60.0, 420.0), d.state.footage.first { it.libraryId == "a1a1a1a1a1a1a1a1" }.trim)
        d.setLibraryVideos(listOf(vid("b2b2b2b2b2b2b2b2", 300.0)))   // deselected in the picker: the chip goes
        assertEquals(listOf("b2b2b2b2b2b2b2b2"), d.state.footage.map { it.libraryId })
        d.setLibraryVideos(emptyList()); assertTrue(d.state.footage.isEmpty())
    }

    @Test fun `phone videos and My media videos mix, the room is the plan's number and the extra is said`() = runTest {
        val reader = object : LvMediaReader { override suspend fun read(handle: Any) = LvRead(LvFacts(600.0, 1920, 1080, "h264", null, true), null) }
        val d = draft(reader, RecApi(), libCaps.copy(maxVideos = 3))
        d.add(listOf(LvPick("p1", "p1", "p1.mp4", 100L, "video/mp4"))); advanceUntilIdle()
        val r = d.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 100.0), vid("b2b2b2b2b2b2b2b2", 100.0), vid("c3c3c3c3c3c3c3c3", 100.0)))
        assertEquals(LvAddResult(2, 1), r); assertEquals(3, d.state.footage.size); assertEquals(LvDraftNotice.MaxVideos, d.state.notice)
        assertEquals("the phone video is kept when the picker changes", 1, d.state.footage.count { !it.fromLibrary })
        d.setLibraryVideos(emptyList()); assertEquals(listOf(false), d.state.footage.map { it.fromLibrary })
    }

    @Test fun `a short video is accepted whole, with no warning and no refusal, from one second up`() = runTest {
        val d = draft(NoReader(), RecApi())
        d.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 3.0), vid("b2b2b2b2b2b2b2b2", 17.0), vid("c3c3c3c3c3c3c3c3", 1.0))); advanceUntilIdle()
        assertEquals(List(3) { LvFootagePhase.Ready }, d.state.footage.map { it.phase })
        for (f in d.state.footage) assertEquals("no note at all for a short video", emptyList<LvNote>(), LvComposerRules.chipNotes(f))
        assertEquals(1, (d.state.live as LvLive.Priced).quote.videos[0].credits)
        val cta = LvComposerRules.cta(d.state, libCaps, 0L, java.time.ZoneId.of("UTC"), true)
        assertEquals(LvCta.Create(3), cta)
        // under one second there is nothing to use: the chip says the generic "couldn't read", never a sentence about length
        val e = draft(NoReader(), RecApi()); e.setLibraryVideos(listOf(vid("d4d4d4d4d4d4d4d4", 0.4))); assertEquals(LvFootagePhase.TooShort, e.state.footage.single().phase)
        assertEquals(1, LvRules.MIN_SOURCE_SECONDS)
    }

    @Test fun `a 3 s video alone and a 3 s video with a 40 minute one are priced per video`() = runTest {
        val alone = draft(NoReader(), RecApi()); alone.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 3.0))); advanceUntilIdle()
        assertEquals(1, (alone.state.live as LvLive.Priced).quote.credits); assertNotNull((alone.state.live as LvLive.Priced).quote.etaP50)
        val mix = draft(NoReader(), RecApi()); mix.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 3.0), vid("b2b2b2b2b2b2b2b2", 40 * 60.0))); advanceUntilIdle()
        assertEquals("1 credit + 8 credits", 9, (mix.state.live as LvLive.Priced).quote.credits)
        assertEquals(LvTrim(0.0, 100.0).seconds, 100.0, 0.0)
    }

    @Test fun `Trim is offered only for a video of 15 seconds or more`() {
        fun f(s: Double) = LvFootage("x", "x", "x", 1L, null, LvFootagePhase.Ready, LvFacts(s))
        assertFalse(LvComposerRules.trimOffered(f(3.0), true)); assertFalse(LvComposerRules.trimOffered(f(6.0), true)); assertFalse(LvComposerRules.trimOffered(f(14.9), true))
        assertTrue(LvComposerRules.trimOffered(f(15.0), true)); assertTrue(LvComposerRules.trimOffered(f(31.0), true)); assertTrue(LvComposerRules.trimOffered(f(2400.0), true))
        assertFalse("the server cannot trim: never", LvComposerRules.trimOffered(f(2400.0), false))
        assertFalse(LvComposerRules.trimOffered(LvFootage("x", "x", "x", 1L, null, LvFootagePhase.Checking), true))
        assertTrue("the server's own number wins", LvComposerRules.trimOffered(f(10.0), true, 10.0))
    }

    // ---- the request and the runner: no upload for a library video

    @Test fun `the request of library videos has nothing to upload and goes straight to the price`() = runTest {
        val d = draft(NoReader(), RecApi()); d.setLibraryVideos(listOf(vid("a1a1a1a1a1a1a1a1", 1011.0))); advanceUntilIdle()
        val req = d.toRequest("the key moments", "me")!!
        assertEquals(LvQueueState.Quoting, req.state); assertTrue(req.allUploaded)
        val v = req.videos.single(); assertEquals("a1a1a1a1a1a1a1a1", v.libraryId); assertNull("its size is not counted in the upload line", v.sizeBytes); assertTrue(v.uploaded)
        assertEquals("a1a1a1a1a1a1a1a1", LvRequest.fromJson(req.toJson())!!.videos.single().libraryId)   // survives a restart of the app
        assertEquals("a1a1a1a1a1a1a1a1", req.startRequest().videos.single().libraryItemId)
    }

    @Test fun `a mixed request uploads only the phone video, then quotes and starts both with the right sources`() {
        val api = FakeLvApi(); val store = MemoryLvStore(); val storage = FakeStorage()
        val runner = LvQueueRunner(store, { api }, LvUploader({ api }, storage, { FakeSource(25L) }, MemorySpeedStore(), now = { 5_000_000L }, wait = {}), RecordingScheduler(), now = { 5_000_000L }, owner = { "me@example.com" }).also { it.load() }
        val lib = LvQueuedVideo("lib-a1", "library:a1a1a1a1a1a1a1a1", "Beach", null, LvFacts(1011.0, 3840, 2160, null, null, true, 9_000_000_000L, null, "a1a1a1a1a1a1a1a1"), LvTrim(60.0, 420.0), libraryId = "a1a1a1a1a1a1a1a1")
        val req = lvRequest(listOf(lvVideo("p1"), lib), shown = 24)
        runner.enqueue(req)
        assertTrue(runBlocking { runner.run(req.id) } is LvRunResult.Started)
        assertEquals("one upload (the phone video), then the exact price and Start", listOf("slot", "parts", "complete", "quote", "start"), api.log)
        assertEquals(listOf(LvQuoteUpload("up1.mp4", null, null), LvQuoteUpload("", LvTrim(60.0, 420.0), "a1a1a1a1a1a1a1a1")), api.quotes.single())
        assertEquals(listOf("up1.mp4", null), api.starts.single().videos.map { v -> v.uploadId.takeIf { it.isNotEmpty() } })
        assertEquals("a1a1a1a1a1a1a1a1", api.starts.single().videos[1].libraryItemId)
    }

    @Test fun `a request of only library videos never touches the upload`() {
        val api = FakeLvApi(); val store = MemoryLvStore()
        val runner = LvQueueRunner(store, { api }, LvUploader({ api }, FakeStorage(), { FakeSource(25L) }, MemorySpeedStore(), now = { 5_000_000L }, wait = {}), RecordingScheduler(), now = { 5_000_000L }, owner = { "me@example.com" }).also { it.load() }
        val lib = LvQueuedVideo("lib-a1", "library:a1a1a1a1a1a1a1a1", "Beach", null, LvFacts(1011.0), null, libraryId = "a1a1a1a1a1a1a1a1")
        val req = lvRequest(listOf(lib), shown = 24, state = LvQueueState.Quoting)
        runner.enqueue(req)
        assertTrue(runBlocking { runner.run(req.id) } is LvRunResult.Started)
        assertEquals(listOf("quote", "start"), api.log)
    }

    @Test fun `the item deleted meanwhile stops the request with Choose another, nothing uploaded and nothing charged`() {
        val api = FakeLvApi(); api.quoteFn = { throw LvException(LvError.LibraryGone("We could not find this video in My media. It may have been deleted. Choose another video.")) }
        val store = MemoryLvStore()
        val runner = LvQueueRunner(store, { api }, LvUploader({ api }, FakeStorage(), { FakeSource(25L) }, MemorySpeedStore(), now = { 5_000_000L }, wait = {}), RecordingScheduler(), now = { 5_000_000L }, owner = { "me@example.com" }).also { it.load() }
        val lib = LvQueuedVideo("lib-a1", "library:a1a1a1a1a1a1a1a1", "Beach", null, LvFacts(1011.0), null, libraryId = "a1a1a1a1a1a1a1a1")
        val req = lvRequest(listOf(lib), shown = 24, state = LvQueueState.Quoting); runner.enqueue(req)
        assertEquals(LvRunResult.Failed, runBlocking { runner.run(req.id) })
        val saved = store.map[req.id]!!
        assertEquals(LvQueueState.Failed, saved.state); assertEquals("library_gone", saved.failureCode); assertFalse(api.log.contains("start"))
    }
}
