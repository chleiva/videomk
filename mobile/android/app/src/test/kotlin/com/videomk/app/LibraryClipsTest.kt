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

@OptIn(ExperimentalCoroutinesApi::class)
class LibraryClipsTest {
    private lateinit var server: MockWebServer
    @Before fun setUp() { Txt.provider = JvmStringProvider(); server = MockWebServer().apply { start() } }
    @After fun tearDown() { server.close() }

    private fun controller() = LibraryClipController()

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

    @Test fun `a request with library media says prepare_after_create so the server prepares the videos after it accepts, and a request without it says nothing new`() = kotlinx.coroutines.runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        server.enqueue(json(body = """{"video_id":"v-new"}"""))
        api.startVideo("my cat", "req-1", CreateOptions(), emptyList(), null, listOf("L1"), null, null, emptyList(), emptyList(), emptyMap())
        assertEquals("true", Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject["prepare_after_create"]!!.jsonPrimitive.content)
        server.enqueue(json(body = """{"video_id":"v-new"}"""))
        api.startVideo("my cat", "req-2", CreateOptions(), emptyList(), null, emptyList(), null, null, emptyList(), emptyList(), emptyMap())
        assertFalse(Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject.containsKey("prepare_after_create"))
    }

    @Test fun `the server's too_many_video_clips code is its own error with the app's plain sentence, and the old text still works for an older server`() = kotlinx.coroutines.runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        server.enqueue(json(400, """{"code":"too_many_video_clips","message":"'video_assets' must be a list of at most 6 different clip ids","user_message":"x","max":6}"""))
        val e = try { api.startVideo("x", "r", CreateOptions()); null } catch (x: ApiError.TooManyVideos) { x }
        assertEquals(6, e!!.max); assertEquals("A video can use up to 6 photos and videos together. Remove some and send it again.", e.message)
        server.enqueue(json(400, """{"message":"'video_assets' must be a list of at most 6 different clip ids"}"""))
        val old = try { api.startVideo("x", "r", CreateOptions()); null } catch (x: ApiError.Invalid) { x }
        assertTrue(RejectText.plain(old!!.message).editable)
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

    // ---- which moment (the used seconds come from the server)

    @Test fun `the slider reaches the latest start that still leaves the used seconds whole, and a short video has nothing to choose`() {
        assertEquals(37.0, LibraryCut.maxStart(42.0), 0.0); assertEquals(0.0, LibraryCut.maxStart(5.0), 0.0); assertEquals(0.0, LibraryCut.maxStart(3.0), 0.0); assertEquals(0.5, LibraryCut.maxStart(5.6), 0.0); assertEquals(0.0, LibraryCut.maxStart(null), 0.0)
        assertTrue(LibraryCut.canChoose(42.0)); assertFalse(LibraryCut.canChoose(5.2)); assertFalse(LibraryCut.canChoose(null))
        assertEquals("0:12 - 0:17", LibraryCut.range(12.0, 42.0)); assertEquals("0:00 - 0:03", LibraryCut.range(0.0, 3.0))
        assertEquals(1.5, LibraryChoice(1.54).wireStart, 0.0); assertEquals(0.0, LibraryChoice(-2.0).wireStart, 0.0)
        // the server raises the used seconds (15 to 20): the same rules with its number, never a hard-coded 5
        assertEquals(22.0, LibraryCut.maxStart(42.0, 20), 0.0); assertEquals(0.0, LibraryCut.maxStart(18.0, 20), 0.0); assertFalse(LibraryCut.canChoose(20.2, 20)); assertTrue(LibraryCut.canChoose(30.0, 20))
        assertEquals("0:12 - 0:32", LibraryCut.range(12.0, 42.0, 20)); assertEquals("0:40 - 0:42", LibraryCut.range(40.0, 42.0, 20))
    }

    // ---- the draft's My media videos (R192: the app prepares nothing and nothing here holds Create back; R245: nothing is asked)

    @Test fun `a video added to the draft is ready at once with the first seconds, photos are ignored, a video that leaves goes away`() {
        val c = controller()
        c.sync(listOf(photo("p1"), lv("v1"), lv("v2")))
        assertEquals(listOf("v1", "v2"), c.entries.map { it.id })
        assertEquals(mapOf("v1" to LibraryChoice(0.0, true), "v2" to LibraryChoice(0.0, true)), c.choices())
        c.sync(listOf(photo("p1"), lv("v2")))
        assertEquals(listOf("v2"), c.entries.map { it.id })
    }

    @Test fun `the sound follows the one switch, a video without sound stays silent, and a trim keeps its start through a switch`() {
        var sound = false
        val c = controller().also { it.defaultSound = { sound } }
        c.sync(listOf(lv("v1"), lv("v2", audio = false)))
        assertEquals(mapOf("v1" to LibraryChoice(0.0, false), "v2" to LibraryChoice(0.0, false)), c.choices())
        c.choose("v1", LibraryChoice(12.0, false))
        sound = true; c.setSound(true)
        assertEquals(mapOf("v1" to LibraryChoice(12.0, true), "v2" to LibraryChoice(0.0, false)), c.choices())      // v2 has no sound: never "on"
        c.sync(listOf(lv("v1"), lv("v2", audio = false), lv("v3")))                                                     // a later video takes the switch as it is now
        assertEquals(LibraryChoice(0.0, true), c.choices()["v3"]); assertEquals(12.0, c.choices()["v1"]!!.start, 0.0)
    }

    @Test fun `a trim is only recorded, with its start and sound, and sent as the choice`() {
        val c = controller(); c.sync(listOf(lv("v1")))
        c.choose("v1", LibraryChoice(12.0, true))
        assertEquals(LibraryChoice(12.0, true), c.entries.single().choice)
        assertEquals(mapOf("v1" to LibraryChoice(12.0, true)), c.choices())
        c.choose("v1", LibraryChoice(5.0, false)); assertEquals(5.0, c.choices()["v1"]!!.start, 0.0)
        c.choose("zzz", LibraryChoice(1.0, true)); assertEquals(1, c.entries.size)
    }

    @Test fun `every video of the draft is part of the request with its choice, and removing or clearing leaves nothing`() {
        val c = controller(); c.sync(listOf(lv("v1"), lv("v2")))
        c.choose("v2", LibraryChoice(1.0, false))
        assertEquals(mapOf("v1" to LibraryChoice(0.0, true), "v2" to LibraryChoice(1.0, false)), c.choices())
        c.remove("v2"); assertEquals(listOf("v1"), c.entries.map { it.id }); c.clear(); assertTrue(c.entries.isEmpty() && c.choices().isEmpty())
    }

    @Test fun `no wording of any failure says check, scan or safe`() {
        val forbidden = Regex("(?i)\\b(check|checking|scan|verify|safe|safety|review)")
        for (p in listOf(VideoProblem.Rejected, VideoProblem.PrepFailed, VideoProblem.DailyLimit, VideoProblem.Plan, VideoProblem.Paused, VideoProblem.Stalled, VideoProblem.Other)) { val t = ClipFailure(p).title() + " " + ClipFailure(p).body(null); assertFalse(t, forbidden.containsMatchIn(t)) }
    }

    // ---- what the server's list says about the request (R192)

    @Test fun `a video the server is still getting ready says so, and a finished one that was made without clips counts them`() {
        val making = VideoItem.fromJson(Json.parseToJsonElement("""{"video_id":"a","status":"STARTED_PROCESSING","phase":"preparing"}""").jsonObject)
        assertTrue(making.preparing); assertEquals(0, making.skippedMedia)
        val done = VideoItem.fromJson(Json.parseToJsonElement("""{"video_id":"b","status":"COMPLETE","skipped_media":[{"id":"L1","reason":"unusable"},{"id":"L2","reason":"gone"}]}""").jsonObject)
        assertFalse(done.preparing); assertEquals(2, done.skippedMedia)
        val old = VideoItem.fromJson(Json.parseToJsonElement("""{"video_id":"c","status":"COMPLETE"}""").jsonObject)
        assertFalse(old.preparing); assertEquals(0, old.skippedMedia)
    }
}
