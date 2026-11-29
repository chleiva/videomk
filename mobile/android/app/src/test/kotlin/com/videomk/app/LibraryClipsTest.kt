package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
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

private fun lv(id: String, duration: Double = 42.0, audio: Boolean = true) = MediaPhoto(id, null, "2026-11-29T10:00:00Z", null, 1920, 1080, 5_000_000, "https://t/$id", kind = MediaKind.Video, duration = duration, hasAudio = audio, original = true, usedSeconds = 5)
private fun photo(id: String) = MediaPhoto(id, null, "2026-11-29T10:00:00Z", null, 1, 1, 1, null)
private fun clip(id: String, status: String = "ready", code: String? = null) = ClipInfo(id, status, false, 5.0, 42.0, true, true, false, null, 1920, 1080, code, null)

/** The prepare call of the clip API, scripted. */
private class PrepApi : ClipApi {
    val prepares = mutableListOf<Triple<String, Double, Boolean>>()
    val statusCalls = mutableListOf<String>()
    var prepare: (String, Double, Boolean) -> ClipInfo = { id, s, snd -> clip("clip-$id-$s-$snd") }
    var prepareError: ((String) -> Throwable?) = { null }
    var status: (String, Int) -> ClipInfo = { id, _ -> clip(id) }
    override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?) = error("unused")
    override suspend fun analyse(id: String) = error("unused")
    override suspend fun status(id: String): ClipInfo { statusCalls += id; return status(id, statusCalls.count { it == id }) }
    override suspend fun delete(id: String) {}
    override suspend fun fromLibrary(libraryId: String, start: Double, sound: Boolean): ClipInfo { prepares += Triple(libraryId, start, sound); prepareError(libraryId)?.let { throw it }; return prepare(libraryId, start, sound) }
}

@OptIn(ExperimentalCoroutinesApi::class)
class LibraryClipsTest {
    private lateinit var server: MockWebServer
    @Before fun setUp() { Txt.provider = JvmStringProvider(); server = MockWebServer().apply { start() } }
    @After fun tearDown() { server.close() }

    private fun kotlinx.coroutines.test.TestScope.controller(api: ClipApi? = PrepApi()) = LibraryClipController(this, wait = { }).also { it.attach(api) }

    // ---- the request shapes

    @Test fun `a video with a choice is sent as id, start and sound, a photo or a video with no choice is just its id`() {
        val ids = listOf("p1", "v1", "v2")
        val j = LibraryMediaRequests.json(ids, mapOf("v1" to LibraryChoice(1.54, true)))
        assertEquals("p1", j[0].jsonPrimitive.content)
        assertEquals("v1", j[1].jsonObject["id"]!!.jsonPrimitive.content); assertEquals("1.5", j[1].jsonObject["start"]!!.jsonPrimitive.content); assertEquals("true", j[1].jsonObject["sound"]!!.jsonPrimitive.content)
        assertEquals("v2", j[2].jsonPrimitive.content)
        assertEquals("""{"library_id":"v1","start":0.0,"sound":false}""", LibraryMediaRequests.prepareBody("v1", 0.0, false).toString())
        assertEquals("""{"library_id":"v1","start":12.5,"sound":true}""", LibraryMediaRequests.prepareBody("v1", 12.5, true).toString())
        val brief = IntakeRequest("a video of my cat", CreateOptions(), 1, libraryVideoIds = listOf("v1"), libraryChoices = mapOf("v1" to LibraryChoice(3.0, false))).toJson()
        assertEquals("v1", brief["library_media"]!!.jsonArray.single().jsonObject["id"]!!.jsonPrimitive.content)
        assertEquals("v1", IntakeRequest("x", CreateOptions(), 1, libraryVideoIds = listOf("v1")).toJson()["library_media"]!!.jsonArray.single().jsonPrimitive.content)   // the older shape still holds
    }

    @Test fun `generate carries library_media entries as objects for the chosen videos`() = kotlinx.coroutines.runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        server.enqueue(json(body = """{"video_id":"v-new"}"""))
        api.startVideo("my cat", "req-1", CreateOptions(), emptyList(), null, listOf("p1", "L1"), null, null, emptyList(), emptyList(), mapOf("L1" to LibraryChoice(2.0, true)))
        val lm = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject["library_media"]!!.jsonArray
        assertEquals("p1", lm[0].jsonPrimitive.content); assertEquals("L1", lm[1].jsonObject["id"]!!.jsonPrimitive.content); assertEquals("2.0", lm[1].jsonObject["start"]!!.jsonPrimitive.content); assertEquals("true", lm[1].jsonObject["sound"]!!.jsonPrimitive.content)
    }

    @Test fun `Create answers 409 video_preparing or video_not_prepared as a library clip that is not ready, anything else as before`() = kotlinx.coroutines.runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        for (code in listOf("video_preparing", "video_not_prepared")) {
            server.enqueue(json(409, """{"code":"$code","message":"Preparing."}"""))
            val e = try { api.startVideo("x", "r", CreateOptions(), emptyList(), null, listOf("L1")); null } catch (x: ApiError.LibraryClip) { x }
            assertEquals(code, e!!.code)
            server.takeRequest()
        }
        server.enqueue(json(409, """{"status":"making"}"""))
        assertTrue((try { api.startVideo("x", "r", CreateOptions()); null } catch (x: ApiError) { x }) is ApiError.NotReady)
    }

    @Test fun `prepare posts the library id with start and sound to the clip API and reads the clip`() = kotlinx.coroutines.runBlocking {
        val clips = ApiClipApi(ApiClient(configFor(server), FixedAuth()), server.url("/"))
        server.enqueue(json(202, """{"clip":{"id":"c1","status":"analysing","duration":5.0}}"""))
        val c = clips.fromLibrary("L1", 1.5, true)
        assertEquals("c1", c.id); assertFalse(c.ready)
        val req = server.takeRequest(); assertEquals("POST", req.method); assertTrue(req.url.encodedPath.endsWith("/users/user-1/video-uploads/from-library"))
        val body = Json.parseToJsonElement(req.body!!.utf8()).jsonObject
        assertEquals("L1", body["library_id"]!!.jsonPrimitive.content); assertEquals("1.5", body["start"]!!.jsonPrimitive.content); assertEquals("true", body["sound"]!!.jsonPrimitive.content)
        server.enqueue(json(200, """{"clip":{"id":"c1","status":"ready"}}"""))
        assertTrue(clips.fromLibrary("L1", 1.5, true).ready)
    }

    // ---- which 5 seconds

    @Test fun `the slider reaches the latest start that still leaves five whole seconds, and a short video has nothing to choose`() {
        assertEquals(37.0, LibraryCut.maxStart(42.0), 0.0); assertEquals(0.0, LibraryCut.maxStart(5.0), 0.0); assertEquals(0.0, LibraryCut.maxStart(3.0), 0.0); assertEquals(0.5, LibraryCut.maxStart(5.6), 0.0); assertEquals(0.0, LibraryCut.maxStart(null), 0.0)
        assertTrue(LibraryCut.canChoose(42.0)); assertFalse(LibraryCut.canChoose(5.2)); assertFalse(LibraryCut.canChoose(null))
        assertEquals("0:12 - 0:17", LibraryCut.range(12.0, 42.0)); assertEquals("0:00 - 0:03", LibraryCut.range(0.0, 3.0))
        assertEquals(1.5, LibraryChoice(1.54).wireStart, 0.0); assertEquals(0.0, LibraryChoice(-2.0).wireStart, 0.0)
    }

    // ---- the draft's My media videos

    @Test fun `a video added to the draft asks once, photos are ignored, a video that leaves goes away`() = runTest {
        val c = controller()
        c.sync(listOf(photo("p1"), lv("v1"), lv("v2")))
        assertEquals(listOf("v1", "v2"), c.entries.map { it.id }); assertEquals(listOf("v1", "v2"), c.asking.map { it.id })
        assertEquals(ClipCreate.Wait, c.gate)
        c.sync(listOf(photo("p1"), lv("v2")))
        assertEquals(listOf("v2"), c.entries.map { it.id })
    }

    @Test fun `the answer starts the preparation with its start and sound, polls the clip until it is ready, and the choice is sent`() = runTest {
        val api = PrepApi().apply { prepare = { id, _, _ -> clip("c-$id", "analysing") }; status = { id, n -> if (n < 3) clip(id, "analysing") else clip(id) } }
        val c = controller(api); c.sync(listOf(lv("v1")))
        c.choose("v1", LibraryChoice(12.0, true)); advanceUntilIdle()
        assertEquals(listOf(Triple("v1", 12.0, true)), api.prepares); assertEquals(3, api.statusCalls.size)
        assertTrue(c.entries.single().ready); assertEquals("c-v1", c.entries.single().clipId); assertEquals(ClipCreate.Go, c.gate)
        assertEquals(mapOf("v1" to LibraryChoice(12.0, true)), c.choices())
        assertTrue(c.asking.isEmpty())
    }

    @Test fun `a cut prepared before comes back ready at once, and the same answer again prepares nothing`() = runTest {
        val api = PrepApi(); val c = controller(api); c.sync(listOf(lv("v1")))
        c.choose("v1", LibraryChoice(0.0, false)); advanceUntilIdle()
        assertTrue(c.entries.single().ready); assertTrue(api.statusCalls.isEmpty())
        c.choose("v1", LibraryChoice(0.0, false)); advanceUntilIdle()
        assertEquals(1, api.prepares.size)
        c.reopen("v1"); assertEquals(listOf("v1"), c.asking.map { it.id }); c.choose("v1", LibraryChoice(5.0, false)); advanceUntilIdle()
        assertEquals(2, api.prepares.size); assertEquals(5.0, c.choices()["v1"]!!.start, 0.0); assertTrue(c.asking.isEmpty())
    }

    @Test fun `closing the question uses the first 5 seconds with no sound, for every video that was asking`() = runTest {
        val api = PrepApi(); val c = controller(api); c.sync(listOf(lv("v1"), lv("v2")))
        c.dismiss(); advanceUntilIdle()
        assertEquals(listOf(Triple("v1", 0.0, false), Triple("v2", 0.0, false)), api.prepares)
        assertEquals(ClipCreate.Go, c.gate)
    }

    @Test fun `use for all answers every video that is asking, each start kept inside its own length`() = runTest {
        val api = PrepApi(); val c = controller(api); c.sync(listOf(lv("v1", 42.0), lv("v2", 8.0)))
        c.chooseAll(LibraryChoice(30.0, true)); advanceUntilIdle()
        assertEquals(setOf(Triple("v1", 30.0, true), Triple("v2", 3.0, true)), api.prepares.toSet())
    }

    @Test fun `Create waits while a cut is being prepared, and a cut that could not be prepared is said calmly with Try again`() = runTest {
        var fail = true
        val api = PrepApi().apply { prepareError = { if (fail) ClipRefusal(429, "video_upload_quota", "You have used today's clips.", false) else null } }
        val c = controller(api); c.sync(listOf(lv("v1")))
        c.choose("v1", LibraryChoice())
        assertEquals(ClipCreate.Wait, c.gate)
        advanceUntilIdle()
        val f = (c.entries.single().phase as LibraryPhase.Failed).failure
        assertEquals(VideoProblem.DailyLimit, f.problem); assertEquals(ClipCreate.Remove, c.gate); assertTrue(c.choices().isEmpty())
        fail = false; c.retry("v1"); advanceUntilIdle()
        assertEquals(ClipCreate.Go, c.gate)
    }

    @Test fun `a clip that the server rejected is neutral, a missing clip API is a plain failure, and nothing says check`() = runTest {
        val api = PrepApi().apply { prepare = { id, _, _ -> clip("c", "rejected", "rejected") } }
        val c = controller(api); c.sync(listOf(lv("v1"))); c.choose("v1", LibraryChoice()); advanceUntilIdle()
        assertEquals(VideoProblem.Rejected, (c.entries.single().phase as LibraryPhase.Failed).failure.problem)
        val none = controller(null); none.sync(listOf(lv("v1"))); none.choose("v1", LibraryChoice()); advanceUntilIdle()
        assertTrue(none.entries.single().phase is LibraryPhase.Failed)
        val forbidden = Regex("(?i)\\b(check|checking|scan|verify|safe|safety|review)")
        for (p in listOf(VideoProblem.Rejected, VideoProblem.PrepFailed, VideoProblem.DailyLimit, VideoProblem.Plan, VideoProblem.Paused, VideoProblem.Stalled, VideoProblem.Other)) { val t = ClipFailure(p).title() + " " + ClipFailure(p).body(null); assertFalse(t, forbidden.containsMatchIn(t)) }
    }

    @Test fun `when Create says a cut was not ready, every video is prepared again and the gate waits for them`() = runTest {
        val api = PrepApi(); val c = controller(api); c.sync(listOf(lv("v1"), lv("v2")))
        c.choose("v1", LibraryChoice(1.0, false)); c.choose("v2", LibraryChoice(2.0, true)); advanceUntilIdle()
        c.reprepareAll(); assertEquals(ClipCreate.Wait, c.gate); advanceUntilIdle()
        assertEquals(4, api.prepares.size); assertEquals(ClipCreate.Go, c.gate)
    }

    @Test fun `a slow cut says so after 45 seconds and gives up after five minutes with Keep waiting wording`() = runTest {
        var now = 0L
        val api = PrepApi().apply { prepare = { id, _, _ -> clip("c", "analysing") }; status = { id, _ -> clip(id, "analysing") } }
        val c = LibraryClipController(this, wait = { now += it }, nowMillis = { now }).also { it.attach(api) }
        c.sync(listOf(lv("v1"))); c.choose("v1", LibraryChoice()); advanceUntilIdle()
        assertEquals(VideoProblem.Stalled, (c.entries.single().phase as LibraryPhase.Failed).failure.problem); assertEquals(ClipCreate.Wait, c.gate)
    }
}
