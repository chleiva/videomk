package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.File
import java.nio.file.Files
import java.time.ZoneOffset
import kotlin.coroutines.EmptyCoroutineContext

private val VIDEO_JSON = """{"id":"v1","kind":"video","added":"2025-09-27T10:00:00Z","taken":"2025-09-26T18:00:00","w":1920,"h":1080,"bytes":3100000,"duration":4.0,"has_audio":true,"sound":true,"description":"Waves roll onto a beach.","thumb_url":"https://t/v1","collections":["c1"],"url":"https://v/v1.mp4","lines":["Waves roll in.","A gull lands."]}"""
private val CLIP_CAPS = VideoUploadCaps(true, true, false, 10, 10, 6, 150L * 1024 * 1024, 5, listOf("video/mp4"), "https://x.example", null)
private fun lib(enabled: Boolean = true, paused: Boolean = false, limit: Int = 10, used: Int = 2, canAdd: Boolean = true, limitBytes: Long = 100, usedBytes: Long = 10) = VideoLibrary(enabled, paused, limit, used, limitBytes, usedBytes, canAdd)

@OptIn(ExperimentalCoroutinesApi::class)
class MediaVideosTest {
    private lateinit var server: MockWebServer
    private lateinit var root: File
    @Before fun setUp() { Txt.provider = JvmStringProvider(); server = MockWebServer().apply { start() }; root = Files.createTempDirectory("mv").toFile().resolve("clips"); KindSession.reset() }
    @After fun tearDown() { server.close(); root.parentFile.deleteRecursively() }
    private fun client() = ApiMediaApi(ApiClient(configFor(server), FixedAuth()))

    // ---- models

    @Test fun `a library video parses with its length, sound and lines, a photo has none of them`() {
        val v = MediaPhoto.fromJson(Json.parseToJsonElement(VIDEO_JSON).jsonObject)
        assertTrue(v.isVideo); assertEquals(4.0, v.duration!!, 0.0); assertTrue(v.hasAudio); assertTrue(v.sound); assertEquals("Waves roll onto a beach.", v.description); assertEquals(2, v.lines.size); assertEquals("https://v/v1.mp4", v.url)
        val p = MediaPhoto.fromJson(Json.parseToJsonElement("""{"id":"p1","added":"2025-01-01T00:00:00Z","w":1,"h":1,"bytes":1,"thumb_url":"https://t/p1"}""").jsonObject)
        assertFalse(p.isVideo); assertEquals(MediaKind.Photo, p.kind); assertNull(p.duration); assertTrue(p.lines.isEmpty())
    }

    @Test fun `the summary reads counts and videos, and an older server means photos only`() {
        val s = MediaSummary.fromJson(Json.parseToJsonElement("""{"plan":"pro","count":120,"counts":{"photo":120,"video":8,"all":128},"videos":{"enabled":true,"paused":false,"limit_items":500,"used_items":8,"limit_bytes":5000000000,"used_bytes":24000000,"can_add":true}}""").jsonObject)
        assertEquals(MediaCounts(120, 8, 128), s.counts); assertEquals(500, s.videos.limitItems); assertEquals(8, s.videos.usedItems); assertTrue(s.videos.canAdd)
        val old = MediaSummary.fromJson(Json.parseToJsonElement("""{"plan":"free","count":5}""").jsonObject)
        assertEquals(MediaCounts(5, 0, 5), old.counts); assertFalse(old.videos.enabled)
    }

    // ---- the requests: kind is ALWAYS sent

    @Test fun `every listing and search sends kind, counts are asked for, and the kinds are the wire words`() = runBlocking {
        val page = """{"items":[$VIDEO_JSON],"counts":{"photo":120,"video":8,"all":128,"exact":true}}"""
        repeat(3) { server.enqueue(json(body = page)) }
        val p = client().items(60, null, MediaFilter(kind = MediaKind.Video, counts = true))
        assertEquals(MediaCounts(120, 8, 128, true), p.counts); assertTrue(p.items.single().isVideo)
        val u = server.takeRequest().url
        assertEquals("video", u.queryParameter("kind")); assertEquals("1", u.queryParameter("counts"))
        client().items(60, null, MediaFilter(kind = MediaKind.All)); assertEquals("all", server.takeRequest().url.queryParameter("kind"))
        client().items(60, null, MediaFilter()); assertEquals("photo", server.takeRequest().url.queryParameter("kind"))   // even the default call names its kind
        server.enqueue(json(body = """{"understood":{},"items":[$VIDEO_JSON],"mode":"semantic","counts":{"photo":1,"video":1,"all":2,"exact":false}}"""))
        val r = client().search("cat on the sofa", kind = MediaKind.All)
        assertEquals(MediaCounts(1, 1, 2, false), r.counts)
        assertEquals("all", Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject["kind"]!!.jsonPrimitive.content)
    }

    @Test fun `keep posts the clip id (and the capture time only when known) and reads added or duplicate`() = runBlocking {
        assertEquals("""{"clip_id":"c9"}""", MediaVideoRequests.keepBody("c9").toString())
        assertEquals("""{"clip_id":"c9","taken":"2025-01-02T03:04:05"}""", MediaVideoRequests.keepBody("c9", "2025-01-02T03:04:05").toString())
        server.enqueue(json(body = """{"status":"added","item":$VIDEO_JSON}""")); server.enqueue(json(body = """{"status":"duplicate","item":$VIDEO_JSON}"""))
        val a = client().keep("c9"); assertFalse(a.duplicate); assertEquals("v1", a.item!!.id)
        val req = server.takeRequest(); assertEquals("POST", req.method); assertEquals("/prod/users/user-1/library/items", req.url.encodedPath)
        assertTrue(client().keep("c9").duplicate)
    }

    @Test fun `delete takes photos and videos in one list`() = runBlocking {
        server.enqueue(json(body = """{"deleted":3,"used_bytes":10}"""))
        client().delete(listOf("p1", "v1", "p2"))
        val body = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
        assertEquals(3, (body["ids"] as kotlinx.serialization.json.JsonArray).size)
    }

    @Test fun `a library video goes to Create in library_media with the photos, only videos go to the request check`() {
        val photo = MediaPhoto("p1", null, "2025-01-01T00:00:00Z", null, 1, 1, 1, null)
        val video = MediaPhoto.fromJson(Json.parseToJsonElement(VIDEO_JSON).jsonObject)
        assertEquals(listOf("p1", "v1"), MediaVideoRequests.generateIds(listOf(photo, video, photo)))
        assertEquals(listOf("v1"), MediaVideoRequests.briefVideoIds(listOf(photo, video)))
        val j = IntakeRequest("a video of my cat", CreateOptions(), 1, libraryVideoIds = listOf("v1")).toJson()
        assertEquals("v1", (j["library_media"] as kotlinx.serialization.json.JsonArray).single().jsonPrimitive.content)
        assertFalse("library_media" in IntakeRequest("x", CreateOptions(), 1).toJson())
    }

    // ---- errors from the server, in the library's shape

    private fun refuse(code: Int, body: String): Throwable {
        server.enqueue(json(code, body))
        return try { runBlocking { client().keep("c1") }; error("no error") } catch (e: Throwable) { e }
    }

    @Test fun `the keep refusals map to their own problems`() {
        val full = refuse(402, """{"code":"library_videos_full","message":"Your videos are full (10 videos).","limit_items":10,"used_items":10,"requires_plan":"pro"}""")
        assertTrue(full is ApiError.LibraryVideo); assertEquals(AddFailure(AddProblem.Full, "Your videos are full (10 videos)."), MediaVideoErrors.of(full))
        assertEquals("Your videos are full (10 videos).", MediaVideoErrors.of(full).text())
        assertEquals(AddProblem.StorageFull, MediaVideoErrors.of(refuse(402, """{"code":"storage_full","used_bytes":5,"limit_bytes":5}""")).problem)
        assertEquals(AddProblem.Plan, MediaVideoErrors.of(refuse(403, """{"code":"video_upload_plan","message":"Videos are on Pro.","requires_plan":"pro"}""")).problem)
        assertEquals(AddProblem.Paused, MediaVideoErrors.of(refuse(503, """{"code":"video_upload_paused","message":"Paused."}""")).problem)
        assertEquals(AddProblem.Gone, MediaVideoErrors.of(refuse(400, """{"code":"clip_not_ready","message":"gone"}""")).problem)
        assertEquals(AddProblem.KeepFailed, MediaVideoErrors.of(refuse(502, """{"code":"keep_failed","message":"x"}""")).problem)
        assertEquals(AddProblem.Daily, MediaVideoErrors.of(refuse(429, """{"code":"video_upload_quota","message":"You have added today's clips."}""")).problem)
        assertEquals(AddProblem.Offline, MediaVideoErrors.of(ApiError.Network).problem)
        assertEquals(AddProblem.Other, MediaVideoErrors.of(IllegalStateException()).problem)
    }

    @Test fun `only the retryable problems offer Try again, and every line is calm words`() {
        assertEquals(setOf(AddProblem.KeepFailed, AddProblem.Offline, AddProblem.Other), AddProblem.entries.filter { it.retry }.toSet())
        for (p in AddProblem.entries) assertTrue(AddFailure(p).text().isNotBlank())
        assertEquals("We could not add this video. Try again, or choose another.", AddFailure(AddProblem.KeepFailed).text())
    }

    // ---- the segmented filter

    @Test fun `counts read 1_2k above 999, an inexact count says at least, and segments speak their state`() {
        assertEquals("8", KindChips.compact(8)); assertEquals("999", KindChips.compact(999)); assertEquals("1k", KindChips.compact(1000)); assertEquals("1.2k", KindChips.compact(1234)); assertEquals("12k", KindChips.compact(12_345)); assertEquals("99+", KindChips.compact(99, exact = false))
        val c = MediaCounts(120, 8, 128)
        assertEquals("Videos, 8 items, selected", KindChips.description(MediaKind.Video, c, true)); assertEquals("Photos, 120 items", KindChips.description(MediaKind.Photo, c, false))
        assertEquals("Videos, 1 item", KindChips.description(MediaKind.Video, MediaCounts(0, 1, 1), false))
        assertEquals("", KindChips.countText(MediaKind.All, null)); assertEquals("128", KindChips.countText(MediaKind.All, c))
    }

    @Test fun `the filter defaults to All and is kept for the session`() {
        assertEquals(MediaKind.All, KindSession.kind)
        KindSession.kind = MediaKind.Video
        assertEquals(MediaKind.Video, KindSession.kind)
        KindSession.reset(); assertEquals(MediaKind.All, KindSession.kind)
        assertEquals(MediaKind.Photo, MediaKind.fromWire("nonsense")); assertEquals(MediaKind.All, MediaKind.fromWire("all"))
    }

    // ---- the Add menu

    @Test fun `Videos is hidden when not enabled, says paused, explains why it is off, and is there otherwise`() {
        assertEquals(AddVideoEntry.Hidden, AddMenu.videos(null, CLIP_CAPS)); assertEquals(AddVideoEntry.Hidden, AddMenu.videos(lib(enabled = false), CLIP_CAPS))
        assertEquals(AddVideoEntry.Paused, AddMenu.videos(lib(paused = true), CLIP_CAPS)); assertEquals(AddVideoEntry.Paused, AddMenu.videos(lib(), CLIP_CAPS.copy(paused = true)))
        assertEquals(AddVideoEntry.Explain(AddVideoEntry.Reason.Full), AddMenu.videos(lib(limit = 10, used = 10, canAdd = false), CLIP_CAPS))
        assertEquals(AddVideoEntry.Explain(AddVideoEntry.Reason.StorageFull), AddMenu.videos(lib(limitBytes = 100, usedBytes = 100, canAdd = false), CLIP_CAPS))
        assertEquals(AddVideoEntry.Explain(AddVideoEntry.Reason.Other), AddMenu.videos(lib(canAdd = false), CLIP_CAPS))
        // adding stores a video as it is: the day's clip count is no limit here (an account with no cap must never read "back tomorrow")
        assertEquals(AddVideoEntry.Available, AddMenu.videos(lib(), CLIP_CAPS.copy(clipsLeftToday = 0)))
        assertEquals(AddVideoEntry.Available, AddMenu.videos(lib(), CLIP_CAPS.copy(clipsPerDay = 500, clipsLeftToday = 500, available = true)))
        assertEquals(AddVideoEntry.Explain(AddVideoEntry.Reason.Plan), AddMenu.videos(lib(), CLIP_CAPS.copy(available = false, requiresPlan = "pro")))
        assertEquals(AddVideoEntry.Available, AddMenu.videos(lib(), CLIP_CAPS)); assertEquals(AddVideoEntry.Available, AddMenu.videos(lib(), null))
        assertTrue(AddMenu.showPausedNote(lib(paused = true))); assertFalse(AddMenu.showPausedNote(lib(enabled = false, paused = true)))
        assertEquals("Your videos are full (10 videos). Delete some to add more.", AddMenu.explanation(AddVideoEntry.Explain(AddVideoEntry.Reason.Full), lib(), CLIP_CAPS))
        assertNull(AddMenu.explanation(AddVideoEntry.Available, lib(), CLIP_CAPS)); assertEquals("Adding videos is paused for a while. Your videos are still here.", AddMenu.explanation(AddVideoEntry.Paused, lib(), CLIP_CAPS))
    }

    // ---- words on the tiles and in the selection

    @Test fun `a duration chip reads m colon ss and a video tile speaks its length, sound, date and description`() {
        assertEquals("0:04", VideoLabels.duration(4.0)); assertEquals("0:05", VideoLabels.duration(4.6)); assertEquals("0:01", VideoLabels.duration(0.2)); assertEquals("1:05", VideoLabels.duration(65.0)); assertEquals("", VideoLabels.duration(null))
        val v = MediaPhoto.fromJson(Json.parseToJsonElement(VIDEO_JSON).jsonObject)
        assertEquals("Video, 4 seconds, with sound, 26 September 2025. Waves roll onto a beach.", VideoLabels.tile(v, ZoneOffset.UTC, java.util.Locale.ENGLISH))
        assertEquals("Video, 4 seconds, 26 September 2025. Waves roll onto a beach.", VideoLabels.tile(v.copy(sound = false), ZoneOffset.UTC, java.util.Locale.ENGLISH))
        assertEquals("Video, 1 second", VideoLabels.tile(v.copy(sound = false, duration = 1.0, taken = null, added = "", description = null), ZoneOffset.UTC, java.util.Locale.ENGLISH))
    }

    @Test fun `delete says the numbers by kind, the picker says how many are videos, and Make a video says what fits`() {
        assertEquals("Delete 3 photos and 1 video?", ByKind.deleteTitle(3, 1)); assertEquals("Delete 1 video?", ByKind.deleteTitle(0, 1)); assertEquals("Delete 2 videos?", ByKind.deleteTitle(0, 2)); assertEquals("Delete 1 photo?", ByKind.deleteTitle(1, 0))
        assertEquals("Add 4", ByKind.attachLabel(4, 0)); assertEquals("Add 4 (1 video)", ByKind.attachLabel(4, 1)); assertEquals("Add 4 (3 videos)", ByKind.attachLabel(4, 3))
        assertEquals("2 of your videos fit in a video on this plan.", ByKind.roomNote(3, 2)); assertNull(ByKind.roomNote(2, 2)); assertNull(ByKind.roomNote(0, 2)); assertNull(ByKind.roomNote(5, null))
        val items = listOf(MediaPhoto("p", null, "", null, 1, 1, 1, null), MediaPhoto.fromJson(Json.parseToJsonElement(VIDEO_JSON).jsonObject))
        assertEquals(1 to 1, ByKind.counts(items))
        assertEquals("Es", "Es")   // the Spanish catalogue is read by the localisation tests
        Txt.provider = JvmStringProvider("es")
        assertEquals("¿Eliminar 3 fotos y 1 video?", ByKind.deleteTitle(3, 1)); assertEquals("Videos, 8 elementos", KindChips.description(MediaKind.Video, MediaCounts(0, 8, 8), false))
    }

    // ---- the wording gate: nothing about a video says check, scan, verify, safe, safety, review or moderation

    @Test fun `no video string in any language says check, scan, verify, safe, safety, review or moderation`() {
        val forbidden = Regex("(?i)\\b(check|checks|checking|checked|scan|scanning|scanned|verify|verifying|verified|verif|safe|safely|safety|review|reviewing|reviewed|moderat|compru|revis|escane|segur|analiz|chequ)")
        val res = File("src/main/res")
        val files = res.listFiles { f -> f.isDirectory && f.name.startsWith("values") }!!.flatMap { d -> d.listFiles { f -> f.name == "strings_mvid.xml" }!!.toList() }
        assertTrue("both languages are checked", files.size >= 2)
        for (f in files) {
            val body = Regex("<(string|item)[^>]*>(.*?)</(string|item)>", RegexOption.DOT_MATCHES_ALL).findAll(f.readText()).map { it.groupValues[2] }.toList()
            assertTrue(body.size > 50)
            for (t in body) assertFalse("${f.parentFile.name}: \"$t\"", forbidden.containsMatchIn(t))
        }
        // the computed lines too (error mapping, tile labels, selection words), in both languages
        for (tag in listOf("en", "es")) {
            Txt.provider = JvmStringProvider(tag)
            val lines = AddProblem.entries.map { AddFailure(it).text() } + RawProblem.entries.map { RawFailure(it).text() } + ByKind.deleteTitle(2, 1) + ByKind.roomNote(3, 2)!! +
                AddMenu.explanation(AddVideoEntry.Paused, lib(), CLIP_CAPS)!! + KindChips.description(MediaKind.Video, MediaCounts(1, 1, 2), true) +
                RawPhase.entries.map { RawWords.tile(RawItem("a", "u", 10, "video/mp4", durationMs = 12_000, phase = it, failure = RawFailure(RawProblem.Server))) } +
                RawWords.status(RawBatch(25, 7, 0, 0, true)) + RawWords.settled(RawBatch(25, 23, 0, 2, false))!! + Txt.n(com.videomk.app.R.plurals.mvid_raw_failed_n, 3) + Txt.n(com.videomk.app.R.plurals.mvid_viewer_used_note, 5)
            for (t in lines) assertFalse("$tag: \"$t\"", forbidden.containsMatchIn(t))
        }
    }
}
