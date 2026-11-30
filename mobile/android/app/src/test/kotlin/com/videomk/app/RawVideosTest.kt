package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.InputStream

private fun video(id: String) = MediaPhoto(id, null, "2026-11-29T10:00:00Z", null, 1920, 1080, 5_000_000, "https://t/$id", kind = MediaKind.Video, duration = 42.0, original = true, usedSeconds = 5)
private fun raw(id: String, size: Long = 1000, sha: String? = null) = RawItem(id, "content://v/$id", size, "video/mp4", sha = sha)

/** The server, scripted: every slot is a presigned POST at its own address unless a test says otherwise. */
private class RawApi : MediaApi {
    val inits = mutableListOf<List<RawInit>>()
    val completes = mutableListOf<Pair<String, List<RawPart>>>()
    val polls = mutableListOf<List<String>>()
    var counter = 0
    var slot: (Int, RawInit) -> RawSlot = { _, _ -> RawSlot.Upload("s${++counter}", RawPlan.Post("https://s3.example/up/s$counter", mapOf("key" to "k"))) }
    var initError: Throwable? = null
    var complete: (String) -> RawPoll = { RawPoll(it, RawStatus.Processing) }
    var completeError: ((String) -> Throwable?) = { null }
    /** (server id, how many times it was asked) -> answer. */
    var poll: (String, Int) -> RawPoll = { id, _ -> RawPoll(id, RawStatus.Ready, video("v-$id")) }
    private val asked = HashMap<String, Int>()
    override suspend fun rawInit(items: List<RawInit>): List<RawSlot> { inits += items; initError?.let { throw it }; return items.mapIndexed { i, r -> slot(i, r) } }
    override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll { completes += id to parts; completeError(id)?.let { throw it }; return complete(id) }
    override suspend fun rawPoll(ids: List<String>): List<RawPoll> { polls += ids; return ids.map { id -> poll(id, asked.merge(id, 1, Int::plus)!!) } }
    override suspend fun summary() = error("unused")
    override suspend fun requestUploads(items: List<UploadRequestItem>) = error("unused")
    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter) = error("unused")
    override suspend fun item(id: String) = error("unused")
    override suspend fun delete(ids: List<String>) = error("unused")
    override suspend fun search(query: String, limit: Int, drop: List<String>, cursor: String?, kind: MediaKind) = error("unused")
    override suspend fun collections() = error("unused")
    override suspend fun createCollection(name: String, emoji: String?) = error("unused")
    override suspend fun updateCollection(id: String, name: String?, emoji: String?) = error("unused")
    override suspend fun deleteCollection(id: String) = error("unused")
    override suspend fun editCollection(id: String, add: List<String>, remove: List<String>) = error("unused")
    override suspend fun organizePreview(since: String?) = error("unused")
    override suspend fun organizeApply(single: Boolean, since: String?, name: String?, collectionId: String?) = error("unused")
    override suspend fun setOrganizePref(pref: OrganizePref) = error("unused")
}

private class Up : RawUploader {
    val posts = mutableListOf<String>()
    val parts = mutableListOf<Triple<String, Long, Long>>()
    var inFlight = 0; var maxInFlight = 0
    /** An error to throw for a link (a part or a post), by its url; `once` removes it after it was thrown. */
    val failing = HashMap<String, Throwable>()
    var failOnce = false
    private suspend fun enter(url: String) {
        inFlight++; maxInFlight = maxOf(maxInFlight, inFlight); yield()
        failing[url]?.let { e -> if (failOnce) failing.remove(url); inFlight--; throw e }
    }
    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { enter(url); progress(source.length / 2); yield(); progress(source.length); posts += url; inFlight-- }
    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String { enter(url); progress(length); parts += Triple(url, offset, length); inFlight--; return "etag-" + url.substringAfterLast('/') }
}

@OptIn(ExperimentalCoroutinesApi::class)
class RawVideosTest {
    private lateinit var server: MockWebServer
    @Before fun setUp() { Txt.provider = JvmStringProvider(); server = MockWebServer().apply { start() } }
    @After fun tearDown() { server.close() }

    private var clock = 1_000_000L
    private fun queue(api: MediaApi, up: RawUploader = Up(), storage: QueueStorage = MemoryQueueStorage(), gone: Set<String> = emptySet(), hashed: MutableList<String> = mutableListOf(), parallel: Int = 3, filmed: suspend (RawItem) -> VideoWhen? = { null }) =
        RawVideoQueue(api, storage, { item -> if (item.id in gone) null else object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = ByteArrayInputStream(ByteArray(0)) } }, up,
            hasher = { hashed += it.id; "h-" + it.id }, filmed = filmed, wait = { clock += it }, now = { clock }, parallel = parallel, tries = 3, backoffMillis = { 0 })
    private fun RawVideoQueue.byId(id: String) = items.value.first { it.id == id }
    private fun client() = ApiMediaApi(ApiClient(configFor(server), FixedAuth()))

    // ---- the calls

    @Test fun `the slot request is one bulk with the facts of each video, and the answers are read per item`() {
        assertEquals("""{"items":[{"size_bytes":1234,"content_type":"video/mp4","sha256":"ab"},{"size_bytes":9,"content_type":"video/quicktime"}]}""", RawRequests.initBody(listOf(RawInit(1234, "video/mp4", "ab"), RawInit(9, "video/quicktime"))).toString())
        val post = RawSlot.fromJson(Json.parseToJsonElement("""{"index":0,"status":"upload","id":"a1","upload":{"type":"post","url":"https://s3/x","fields":{"key":"k","Content-Type":"video/mp4"}},"expires_in":7200}""").jsonObject)
        assertEquals(RawSlot.Upload("a1", RawPlan.Post("https://s3/x", mapOf("key" to "k", "Content-Type" to "video/mp4"))), post)
        val multi = RawSlot.fromJson(Json.parseToJsonElement("""{"index":1,"status":"upload","id":"b2","upload":{"type":"multipart","part_size":33554432,"parts":[{"n":2,"url":"https://s3/p2","bytes":100},{"n":1,"url":"https://s3/p1","bytes":33554432}]},"parts_done":[{"n":1,"bytes":33554432,"etag":"\"e1\""}]}""").jsonObject) as RawSlot.Upload
        assertEquals(listOf(1, 2), (multi.plan as RawPlan.Multipart).parts.map { it.n }); assertEquals(mapOf(1 to "\"e1\""), multi.done)
        assertTrue(RawSlot.fromJson(Json.parseToJsonElement("""{"index":2,"status":"duplicate","item":{"id":"v9","kind":"video","added":"x","w":1,"h":1,"bytes":1,"thumb_url":"u"}}""").jsonObject) is RawSlot.Duplicate)
        assertEquals(RawSlot.Processing("c3"), RawSlot.fromJson(Json.parseToJsonElement("""{"index":3,"status":"processing","id":"c3"}""").jsonObject))
        assertEquals(RawSlot.Failed("d4"), RawSlot.fromJson(Json.parseToJsonElement("""{"index":4,"status":"failed","id":"d4"}""").jsonObject))
        assertEquals(RawSlot.Refused("library_videos_full", "Your videos are full."), RawSlot.fromJson(Json.parseToJsonElement("""{"index":5,"status":"error","code":"library_videos_full","message":"Your videos are full."}""").jsonObject))
    }

    @Test fun `complete sends the parts in order and the poll is one call for every id`() = kotlinx.coroutines.runBlocking {
        assertEquals("""{"parts":[{"n":1,"etag":"a"},{"n":2,"etag":"b"}]}""", RawRequests.completeBody(listOf(RawPart(2, "b"), RawPart(1, "a"))).toString())
        assertEquals("{}", RawRequests.completeBody(emptyList()).toString())
        server.enqueue(json(body = """{"items":[{"index":0,"status":"upload","id":"a1","upload":{"type":"post","url":"https://s3/x","fields":{}}},{"index":1,"status":"error","code":"unsupported_type","message":"Not a video."}]}"""))
        val slots = client().rawInit(listOf(RawInit(2000, "video/mp4"), RawInit(2000, "video/x-matroska")))
        assertTrue(slots[0] is RawSlot.Upload); assertEquals(RawSlot.Refused("unsupported_type", "Not a video."), slots[1])
        val req = server.takeRequest(); assertEquals("POST", req.method); assertEquals("/prod/users/user-1/library/items", req.url.encodedPath)
        assertEquals(2, Json.parseToJsonElement(req.body!!.utf8()).jsonObject["items"]!!.jsonArray.size)

        server.enqueue(json(202, """{"status":"processing","id":"a1"}"""))
        assertEquals(RawPoll("a1", RawStatus.Processing), client().rawComplete("a1", listOf(RawPart(1, "e1"))))
        val c = server.takeRequest(); assertEquals("POST", c.method); assertEquals("/prod/users/user-1/library/items/a1", c.url.encodedPath)

        server.enqueue(json(body = """{"items":[{"id":"a1","status":"ready","item":{"id":"v1","kind":"video","added":"x","w":1,"h":1,"bytes":1,"thumb_url":"u","original":true}},{"id":"b2","status":"processing"},{"id":"c3","status":"rejected","code":"too_long","message":"Over 10 minutes."}]}"""))
        val polled = client().rawPoll(listOf("a1", "b2", "c3"))
        assertEquals(listOf(RawStatus.Ready, RawStatus.Processing, RawStatus.Rejected), polled.map { it.status }); assertTrue(polled[0].item!!.original); assertEquals("Over 10 minutes.", polled[2].message)
        val q = server.takeRequest(); assertEquals("GET", q.method); assertEquals("a1,b2,c3", q.url.queryParameter("ids")); assertNull(q.url.queryParameter("kind"))
    }

    @Test fun `a file that did not fully arrive and a refusal of the server have their own errors`() = kotlinx.coroutines.runBlocking {
        server.enqueue(json(400, """{"code":"unfinished","message":"The file did not arrive."}"""))
        val e = try { client().rawComplete("a1", emptyList()); null } catch (x: ApiError.LibraryVideo) { x }
        assertEquals("unfinished", e!!.code)
        server.enqueue(json(503, """{"code":"video_upload_paused","message":"Paused."}"""))
        assertEquals("video_upload_paused", (try { client().rawComplete("a1", emptyList()); null } catch (x: ApiError.LibraryVideo) { x })!!.code)
        server.enqueue(json(502, """{"code":"check_failed","message":"x"}"""))
        assertEquals("check_failed", (try { client().rawComplete("a1", emptyList()); null } catch (x: ApiError.LibraryVideo) { x })!!.code)
    }

    // ---- the queue: bulk, per-item failure, parallelism

    @Test fun `25 videos are asked for in one call (the window is 30), three go up at a time, and one refused video never stops the others`() = runTest {
        val api = RawApi().apply { slot = { i, _ -> if (i == 6) RawSlot.Refused("unsupported_type", "Not a video.") else RawSlot.Upload("s$i", RawPlan.Post("https://s3.example/up/s$i", emptyMap())) } }
        val up = Up(); val q = queue(api, up)
        q.enqueue((0 until 25).map { raw("L$it") })
        q.run()
        assertEquals(1, api.inits.size); assertEquals(25, api.inits[0].size)
        assertEquals(24, up.posts.size); assertTrue("at most three at a time", up.maxInFlight in 2..3)
        assertEquals(24, api.completes.size)
        val failed = q.items.value.filter { it.phase == RawPhase.Failed }
        assertEquals(listOf("L6"), failed.map { it.id }); assertEquals(RawProblem.Unsupported, failed.single().failure!!.problem); assertEquals("Not a video.", failed.single().failure!!.text())
        assertEquals(24, q.items.value.count { it.phase == RawPhase.Ready })
        assertTrue(api.polls.isNotEmpty())
        val b = q.batch.value; assertEquals(RawBatch(25, 24, 1, 0, false), b)
    }

    @Test fun `more videos than the window are asked for a window at a time, refilled when it is half empty, never more than 50 in a call`() = runTest {
        val api = RawApi(); val q = queue(api)
        q.enqueue((0 until 100).map { raw("L$it") }); q.run()
        assertEquals(RawVideoRules.SLOTS_AHEAD, api.inits.first().size); assertTrue(api.inits.all { it.size <= RawVideoRules.BATCH })
        assertTrue("calls: ${api.inits.map { it.size }}", api.inits.size in 3..12); assertEquals(100, api.inits.sumOf { it.size })
        assertEquals(100, q.items.value.count { it.phase == RawPhase.Ready }); assertTrue(api.polls.all { it.size <= 50 })
    }

    @Test fun `a small video is hashed on the phone, a big one is left to the server, and the hash goes in the slot request`() = runTest {
        val api = RawApi(); val hashed = mutableListOf<String>(); val q = queue(api, hashed = hashed)
        q.enqueue(listOf(raw("small", 5_000_000), raw("big", RawVideoRules.HASH_LIMIT_BYTES + 1), raw("known", 10, sha = "preset")))
        q.run()
        assertEquals(listOf("small"), hashed)
        assertEquals(listOf("h-small", null, "preset"), api.inits.single().map { it.sha256 })
    }

    // ---- R296: when each video was filmed

    @Test fun `each video is asked ONCE for when it was filmed, one at a time, and the slot request carries time, source and zone`() = runTest {
        val api = RawApi(); val asked = mutableListOf<String>(); var inFlight = 0; var maxInFlight = 0
        val q = queue(api, filmed = { item ->
            inFlight++; maxInFlight = maxOf(maxInFlight, inFlight); yield(); asked += item.id; inFlight--
            when (item.id) { "g" -> VideoWhen("2026-07-15T09:30:00", "gallery", "+02:00"); "c" -> VideoWhen("2026-01-15T08:30:00", null, "+01:00"); "n" -> VideoWhen("2026-11-30T12:00:00", "name", null); else -> null }
        })
        q.enqueue(listOf(raw("g"), raw("c"), raw("n"), raw("none"))); q.run()
        assertEquals(listOf("g", "c", "n", "none"), asked); assertEquals("one file at a time", 1, maxInFlight)
        val bodies = api.inits.single().map { it.toJson().toString() }
        assertEquals("""{"size_bytes":1000,"content_type":"video/mp4","sha256":"h-g","taken":"2026-07-15T09:30:00","src":"gallery","tz":"+02:00"}""", bodies[0])
        assertEquals("""{"size_bytes":1000,"content_type":"video/mp4","sha256":"h-c","taken":"2026-01-15T08:30:00","tz":"+01:00"}""", bodies[1])
        assertEquals("""{"size_bytes":1000,"content_type":"video/mp4","sha256":"h-n","taken":"2026-11-30T12:00:00","src":"name"}""", bodies[2])
        assertEquals("""{"size_bytes":1000,"content_type":"video/mp4","sha256":"h-none"}""", bodies[3])   // no time known: nothing is sent for it, and it is still added
        assertTrue(q.items.value.all { it.phase == RawPhase.Ready })
        assertTrue(q.items.value.all { it.whenChecked })
    }

    @Test fun `a video that already has its time is not asked again, and one that failed once is not asked again in the next pass`() = runTest {
        val api = RawApi(); val asked = mutableListOf<String>()
        val q = queue(api, filmed = { asked += it.id; null })
        q.enqueue(listOf(raw("pre").copy(taken = "2026-07-15T09:30:00", src = "gallery", tz = "+02:00", whenChecked = true), raw("checked").copy(whenChecked = true), raw("fresh"))); q.run()
        assertEquals(listOf("fresh"), asked)
        assertEquals("2026-07-15T09:30:00", api.inits.single()[0].taken); assertEquals("gallery", api.inits.single()[0].src)
    }

    @Test fun `a failure while reading the time is no time, never a failed upload`() = runTest {
        val api = RawApi(); val up = Up()
        val q = queue(api, up, filmed = { if (it.id == "boom") throw IllegalStateException("provider went away") else null })
        q.enqueue(listOf(raw("boom"), raw("fine"))); q.run()
        assertEquals(2, up.posts.size); assertTrue(q.items.value.all { it.phase == RawPhase.Ready })
        assertNull(api.inits.single()[0].taken)
    }

    @Test fun `a duplicate pair in one add is asked for once and keeps its own time`() = runTest {
        val api = RawApi(); val q = queue(api, filmed = { VideoWhen("2026-07-15T09:30:00", "gallery", "+02:00") })
        q.enqueue(listOf(raw("a", sha = "same"), raw("b", sha = "same"))); q.run()
        assertEquals(1, api.inits.single().size)
        assertEquals("2026-07-15T09:30:00", api.inits.single().single().taken)
    }

    @Test fun `a duplicate is answered at once, nothing is sent, and the batch counts it apart`() = runTest {
        val api = RawApi().apply { slot = { i, _ -> if (i == 1) RawSlot.Duplicate(video("old")) else RawSlot.Upload("s$i", RawPlan.Post("https://s3.example/up/s$i", emptyMap())) } }
        val up = Up(); val q = queue(api, up)
        q.enqueue(listOf(raw("a"), raw("b"), raw("c"))); q.run()
        assertEquals(2, up.posts.size); assertEquals(RawPhase.Duplicate, q.byId("b").phase); assertEquals("old", q.byId("b").item!!.id)
        assertEquals(RawBatch(3, 2, 0, 1, false), q.batch.value)
        assertEquals("Added 2 videos. 1 video was already in your VideoMK library.", RawWords.settled(q.batch.value))
    }

    @Test fun `acknowledging hands the ready tiles to the grid and the counters stay until the batch is gone`() = runTest {
        val api = RawApi(); val q = queue(api)
        q.enqueue(listOf(raw("a"), raw("b"))); q.run()
        val ready = q.items.value.filter { it.phase == RawPhase.Ready }.map { it.id }
        q.acknowledge(ready)
        assertTrue(q.items.value.isEmpty()); assertEquals(RawBatch.EMPTY, q.batch.value)   // the list is empty: the next batch starts from nothing
    }

    // ---- multipart, resume, links

    private fun multi(id: String, parts: Int, done: Map<Int, String> = emptyMap()) = RawSlot.Upload(id, RawPlan.Multipart(100, (1..parts).map { RawPartLink(it, "https://s3.example/p/$id-$it", if (it < parts) 100L else 40L) }), done)

    @Test fun `a big video goes up part by part in order, each part's ETag is kept, and complete sends them all`() = runTest {
        val api = RawApi().apply { slot = { _, _ -> multi("m1", 3) } }; val up = Up(); val q = queue(api, up)
        q.enqueue(listOf(raw("big", 240))); q.run()
        assertEquals(listOf(0L, 100L, 200L), up.parts.map { it.second }); assertEquals(listOf(100L, 100L, 40L), up.parts.map { it.third })
        assertEquals(listOf(RawPart(1, "etag-m1-1"), RawPart(2, "etag-m1-2"), RawPart(3, "etag-m1-3")), api.completes.single().second.sortedBy { it.n })
        assertEquals(RawPhase.Ready, q.byId("big").phase)
    }

    @Test fun `parts the server already has are not sent again`() = runTest {
        val api = RawApi().apply { slot = { _, _ -> multi("m1", 3, mapOf(1 to "old1", 2 to "old2")) } }; val up = Up(); val q = queue(api, up)
        q.enqueue(listOf(raw("big", 240))); q.run()
        assertEquals(1, up.parts.size); assertEquals(200L, up.parts.single().second)
        assertEquals(listOf("old1", "old2", "etag-m1-3"), api.completes.single().second.sortedBy { it.n }.map { it.etag })
    }

    @Test fun `after a restart a half-sent video carries on from the last part that arrived`() = runTest {
        val api = RawApi().apply { slot = { _, _ -> multi("m1", 3) } }; val up = Up()
        up.failing["https://s3.example/p/m1-3"] = ApiError.Network   // the connection drops on the last part
        val storage = MemoryQueueStorage(); val q1 = queue(api, up, storage)
        q1.enqueue(listOf(raw("big", 240))); q1.run()
        assertEquals(RawProblem.Offline, q1.byId("big").failure!!.problem); assertEquals(setOf(1, 2), q1.byId("big").etags.keys)
        // the app was killed: a new queue reads the saved list
        up.failing.clear(); up.parts.clear()
        val q2 = queue(api, up, storage)
        assertEquals(setOf(1, 2), q2.byId("big").etags.keys)
        assertEquals(1, q2.retryOffline()); q2.run()
        assertEquals(listOf(200L), up.parts.map { it.second }); assertEquals(RawPhase.Ready, q2.byId("big").phase)
        assertEquals(1, api.inits.size)   // the same link was used: no new slot
    }

    @Test fun `a video that was Uploading when the app died is Waiting again, and nothing finished is saved`() = runTest {
        val storage = MemoryQueueStorage()
        storage.save("""{"items":[${raw("a").copy(phase = RawPhase.Uploading, serverId = "s1", plan = RawPlan.Post("https://s3/x", emptyMap())).toJson()},${raw("b").copy(phase = RawPhase.Ready).toJson()}]}""")
        val q = queue(RawApi(), storage = storage)
        assertEquals(RawPhase.Waiting, q.byId("a").phase)
        q.enqueue(listOf(raw("c")))   // any save drops the finished one
        assertFalse(storage.load()!!.contains("\"id\":\"b\""))
    }

    @Test fun `an expired link asks for a fresh slot (same hash, same id) and then finishes, but not forever`() = runTest {
        val api = RawApi(); val up = Up(); up.failing["https://s3.example/up/s1"] = RawUploadRefused(); up.failOnce = true
        val q = queue(api, up)
        q.enqueue(listOf(raw("a"))); q.run()
        assertEquals(2, api.inits.size); assertEquals(RawPhase.Ready, q.byId("a").phase)

        val api2 = RawApi().apply { slot = { _, _ -> RawSlot.Upload("same", RawPlan.Post("https://s3.example/up/same", emptyMap())) } }; val up2 = Up(); up2.failing["https://s3.example/up/same"] = RawUploadRefused()
        val q2 = queue(api2, up2); q2.enqueue(listOf(raw("b", 5_000_000))); q2.run()
        assertEquals(RawProblem.Upload, q2.byId("b").failure!!.problem); assertTrue(api2.inits.size > 1 + RawVideoRules.MAX_RESLOTS)   // R216: four fresh slots at a time; R294: then the app's own ladder asks again, for an hour, and only then the person
    }

    @Test fun `an old link is not reused by Try again, a fresh one is`() = runTest {
        val api = RawApi(); val up = Up(); up.failing["https://s3.example/up/s1"] = ApiError.Network
        val q = queue(api, up); q.enqueue(listOf(raw("a"))); q.run()
        assertEquals(RawProblem.Offline, q.byId("a").failure!!.problem)
        up.failing.clear()
        clock += RawVideoRules.LINK_FRESH_MILLIS + 1
        q.retry("a"); assertNull(q.byId("a").plan); q.run()
        assertEquals(2, api.inits.size); assertEquals(RawPhase.Ready, q.byId("a").phase)
    }

    // ---- failures stand alone, each with its sentence and its own retry

    @Test fun `no connection fails only the videos it hit, says so in plain words, and the others finish`() = runTest {
        val api = RawApi(); val up = Up(); up.failing["https://s3.example/up/s2"] = ApiError.Network
        val q = queue(api, up); q.enqueue(listOf(raw("a"), raw("b"), raw("c"))); q.run()
        assertEquals(RawPhase.Ready, q.byId("a").phase); assertEquals(RawPhase.Failed, q.byId("b").phase); assertEquals(RawPhase.Ready, q.byId("c").phase)
        assertEquals("No connection. Try again and it carries on from where it stopped.", q.byId("b").failure!!.text())
        up.failing.clear(); assertEquals(1, q.retryOffline()); q.run()
        assertEquals(RawPhase.Ready, q.byId("b").phase)
    }

    @Test fun `a refused video says what the server said, a full library offers Try again, a file that is not a video does not`() = runTest {
        val api = RawApi().apply { slot = { i, _ -> when (i) {
            0 -> RawSlot.Refused("library_videos_full", "Your videos are full (10 videos).")
            1 -> RawSlot.Refused("unsupported_type", "This file is not a video we can add.")
            2 -> RawSlot.Refused("video_upload_plan", "x")
            3 -> RawSlot.Refused("storage_full", null)
            4 -> RawSlot.Refused("library_video_adds", "Try again tomorrow.")
            else -> RawSlot.Refused("too_big", null)
        } } }
        val q = queue(api); q.enqueue((0..5).map { raw("L$it") }); q.run()
        assertEquals(listOf(RawProblem.Full, RawProblem.Unsupported, RawProblem.Plan, RawProblem.StorageFull, RawProblem.Daily, RawProblem.TooBig), q.items.value.map { it.failure!!.problem })
        assertEquals("Your videos are full (10 videos).", q.byId("L0").failure!!.text()); assertEquals("Try again tomorrow.", q.byId("L4").failure!!.text())
        assertEquals("This video is too big to add.", q.byId("L5").failure!!.text())
        val before = api.inits.size
        q.retry("L1"); q.run(); assertEquals(before, api.inits.size)   // not retryable: nothing was asked again
        api.slot = { _, _ -> RawSlot.Upload("s9", RawPlan.Post("https://s3.example/up/s9", emptyMap())) }
        assertEquals(3, q.retryAll()); q.run()   // full, storage, daily: asked again, now they go (the plan refusal is not retryable; R294: a pause of the server is not here: it is retried by the app itself)
        assertEquals(3, q.items.value.count { it.phase == RawPhase.Ready })
    }

    @Test fun `a video that is gone from the phone fails alone and is not offered again`() = runTest {
        val api = RawApi(); val q = queue(api, gone = setOf("b")); q.enqueue(listOf(raw("a"), raw("b"))); q.run()
        assertEquals(RawProblem.FileGone, q.byId("b").failure!!.problem); assertFalse(q.byId("b").failure!!.problem.retry)
        assertEquals("This video is not on your phone any more. Choose it again.", q.byId("b").failure!!.text())
        assertEquals(RawPhase.Ready, q.byId("a").phase)
    }

    @Test fun `when the server cannot finish a video, Try again asks it to finish again without sending the video again`() = runTest {
        val api = RawApi().apply { poll = { id, n -> if (n == 1) RawPoll(id, RawStatus.Failed, null, "check_failed", "x") else RawPoll(id, RawStatus.Ready, video("v-$id")) } }
        val up = Up(); val q = queue(api, up); q.enqueue(listOf(raw("a"))); q.run()
        // R294: nobody has to tap Try again: the app asks the server to finish again by itself (the video is not sent again)
        assertEquals(RawPhase.Ready, q.byId("a").phase); assertEquals(1, up.posts.size); assertEquals(2, api.completes.size); assertEquals(1, api.inits.size)
    }

    @Test fun `a video the server does not take is neutral, and cannot be retried`() = runTest {
        val api = RawApi().apply { poll = { id, _ -> RawPoll(id, RawStatus.Rejected, null, "rejected", "We could not add this video.") } }
        val q = queue(api); q.enqueue(listOf(raw("a"))); q.run()
        val f = q.byId("a").failure!!; assertEquals(RawProblem.Rejected, f.problem); assertEquals("We could not add this video.", f.text()); assertFalse(f.problem.retry)
        assertEquals(0, q.retryAll())
    }

    @Test fun `a file that did not arrive in full goes up again from a fresh slot`() = runTest {
        var first = true
        val api = RawApi().apply { completeError = { if (first) { first = false; ApiError.LibraryVideo("unfinished", "x") } else null } }
        val up = Up(); val q = queue(api, up); q.enqueue(listOf(raw("a"))); q.run()
        assertEquals(2, api.inits.size); assertEquals(2, up.posts.size); assertEquals(RawPhase.Ready, q.byId("a").phase)
    }

    @Test fun `a slot call that fails as a whole fails each video with the same reason and nothing else`() = runTest {
        val api = RawApi().apply { initError = ApiError.Network }
        val q = queue(api); q.enqueue(listOf(raw("a"), raw("b"))); q.run()
        assertEquals(listOf(RawProblem.Offline, RawProblem.Offline), q.items.value.map { it.failure!!.problem })
        api.initError = null; assertEquals(2, q.retryOffline()); q.run()
        assertEquals(2, q.items.value.count { it.phase == RawPhase.Ready })
    }

    @Test fun `a video the server is still working on after half an hour is offered again`() = runTest {
        val api = RawApi().apply { poll = { id, n -> if (n == 2) clock += RawVideoRules.PROCESSING_GIVE_UP_MILLIS + 1; RawPoll(id, RawStatus.Processing) } }
        val q = queue(api, NoopUp())
        q.enqueue(listOf(raw("a"))); q.run()
        assertEquals(RawProblem.Server, q.byId("a").failure!!.problem)
        assertEquals(1, api.inits.size); q.retry("a")
        assertEquals(RawPhase.Waiting, q.byId("a").phase)
    }

    // ---- the words

    @Test fun `the status line counts the whole batch, and says nothing special for one`() {
        assertEquals("Adding 1 video", RawWords.status(RawBatch(1, 0, 0, 0, true)))
        assertEquals("Adding 25 videos", RawWords.status(RawBatch(25, 0, 0, 0, true)))
        assertEquals("Adding 25 videos, 7 done", RawWords.status(RawBatch(25, 7, 0, 0, true)))
        assertEquals("Adding 25 videos, 7 done", RawWords.status(RawBatch(25, 7, 1, 0, true)))
        assertNull(RawWords.settled(RawBatch(25, 7, 0, 0, true))); assertNull(RawWords.settled(RawBatch(25, 22, 3, 0, false)))
        assertEquals("Added 25 videos", RawWords.settled(RawBatch(25, 25, 0, 0, false))); assertEquals("Added 1 video", RawWords.settled(RawBatch(1, 1, 0, 0, false)))
        assertEquals("3 videos were already in your VideoMK library.", RawWords.settled(RawBatch(3, 0, 0, 3, false)))
        Txt.provider = JvmStringProvider("es")
        assertEquals("Agregando 25 videos, 7 listos", RawWords.status(RawBatch(25, 7, 0, 0, true))); assertEquals("25 videos agregados", RawWords.settled(RawBatch(25, 25, 0, 0, false)))
    }

    @Test fun `a tile speaks its length and its state, and a failed one says why and how to retry`() {
        val t = raw("a").copy(durationMs = 12_000)
        assertEquals("Video, 12 seconds, waiting to be added", RawWords.tile(t))
        assertEquals("Video, 12 seconds, adding, 50 percent", RawWords.tile(t.copy(phase = RawPhase.Uploading, sent = 500)))
        assertEquals("Video, 12 seconds, almost added", RawWords.tile(t.copy(phase = RawPhase.Processing)))
        assertEquals("Video, 12 seconds, not added. The upload did not finish. Try again. Double tap to try again.", RawWords.tile(t.copy(phase = RawPhase.Failed, failure = RawFailure(RawProblem.Upload))))
        assertEquals("Video, not added. This file is not a video we can add. Choose another.", RawWords.tile(raw("a").copy(phase = RawPhase.Failed, failure = RawFailure(RawProblem.Unsupported))))
    }

    @Test fun `the content type is the phone's own, or comes from the file name, and a library video reads as an original`() {
        assertEquals("video/mp4", RawVideoRules.contentType("video/mp4", "a.mov")); assertEquals("video/quicktime", RawVideoRules.contentType(null, "IMG_1.MOV")); assertEquals("video/webm", RawVideoRules.contentType("application/octet-stream", "x.webm"))
        assertEquals("video/3gpp", RawVideoRules.contentType("video/3gpp", "x.3gp"))
        val v = MediaPhoto.fromJson(Json.parseToJsonElement("""{"id":"v1","kind":"video","original":true,"added":"x","w":3840,"h":2160,"bytes":900,"duration":95.4,"has_audio":true,"sound":false,"used_seconds":5,"thumb_url":"u","poster_url":"p","description":""}""").jsonObject)
        assertTrue(v.original); assertEquals(5, v.usedSeconds); assertEquals("p", v.posterUrl); assertEquals(95.4, v.duration!!, 0.0); assertEquals("1:35", VideoLabels.duration(v.duration))
    }

    // ---- R271/R272: no duplicates before upload, and thousands of videos

    private fun fpQueue(api: MediaApi, up: RawUploader = Up(), storage: QueueStorage = MemoryQueueStorage(), hashed: MutableList<String> = mutableListOf(), fingerprinted: MutableList<String> = mutableListOf(), saveEvery: Long = 0L) =
        RawVideoQueue(api, storage, { item -> object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = ByteArrayInputStream(ByteArray(0)) } }, up,
            hasher = { hashed += it.id; "h-" + it.id }, fingerprinter = { fingerprinted += it.id; "fp-" + it.id }, wait = { }, now = { clock }, parallel = 3, tries = 3, backoffMillis = { 0 }, saveEveryMillis = saveEvery)

    @Test fun `the sampled fingerprint is the servers own, one shared test vector`() {
        fun at(i: Long) = ((i * 31 + 7) % 251).toByte()
        fun bytes(off: Long, len: Int) = ByteArray(len) { at(off + it) }
        assertEquals("b656aa407ceb505ab1e72945a9eb49f1cfed183d0100cb10997c3bc29277cbee", RawVideoRules.fingerprint(13_000_000) { off, len -> bytes(off, len) })
        assertEquals("607bd71e7d4f5231b70d41a8f9d5f7bf343626ea63500ac2deefed9dd0e658b6", RawVideoRules.fingerprint(1_000_000) { off, len -> bytes(off, len) })   // up to three blocks: the whole file
        val reads = mutableListOf<Pair<Long, Int>>(); RawVideoRules.fingerprint(13_000_000) { off, len -> reads += off to len; bytes(off, len) }
        assertEquals(3, reads.size); assertTrue("reads 12 MiB, not the file", reads.sumOf { it.second } == 3 * 4 * 1024 * 1024)
    }

    @Test fun `a big video is sent with its fingerprint as its same-file key, so a known one costs no byte`() = runTest {
        val api = RawApi().apply { slot = { i, r -> if (r.sha256 == "fp-big") RawSlot.Duplicate(video("old")) else RawSlot.Upload("s$i", RawPlan.Post("https://s3.example/up/s$i", emptyMap())) } }
        val up = Up(); val hashed = mutableListOf<String>(); val fp = mutableListOf<String>(); val q = fpQueue(api, up, hashed = hashed, fingerprinted = fp)
        q.enqueue(listOf(raw("big", RawVideoRules.HASH_LIMIT_BYTES + 1), raw("small", 1000)))
        q.run()
        assertEquals(listOf("big"), fp); assertEquals(listOf("small"), hashed)
        assertEquals(listOf("fp-big", "h-small"), api.inits.flatten().map { it.sha256 })
        assertEquals(RawPhase.Duplicate, q.byId("big").phase); assertEquals(1, up.posts.size)   // only the small one was uploaded
    }

    @Test fun `the same file picked twice in one add is asked for once and the second is already there`() = runTest {
        val api = RawApi(); val up = Up(); val q = fpQueue(api, up)
        q.enqueue(listOf(raw("a", sha = "same"), raw("b", sha = "same"), raw("c", sha = "other")))
        q.run()
        assertEquals(listOf("same", "other"), api.inits.flatten().map { it.sha256 })
        assertEquals(RawPhase.Duplicate, q.byId("b").phase); assertEquals(2, up.posts.size)
        assertEquals(q.byId("a").serverId, q.byId("b").libId)
        assertEquals(1, q.batch.value.duplicates)
    }

    @Test fun `2000 videos are hashed and asked for a window at a time, three go up at once, and the first upload starts before most are hashed`() = runTest {
        val api = RawApi(); val hashed = mutableListOf<String>(); var hashedAtFirstPost = -1
        val up = object : RawUploader {
            var maxIn = 0; var inFlight = 0
            override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) {
                if (hashedAtFirstPost < 0) hashedAtFirstPost = hashed.size
                inFlight++; maxIn = maxOf(maxIn, inFlight); yield(); progress(source.length); inFlight--
            }
            override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit) = "e"
        }
        val q = fpQueue(api, up, hashed = hashed)
        q.enqueue((0 until 2000).map { raw("V$it") })
        q.run()
        assertEquals(2000, q.items.value.count { it.phase == RawPhase.Ready }); assertEquals(2000, hashed.size)
        assertTrue("at most one window (30) hashed before the first byte went up, was $hashedAtFirstPost", hashedAtFirstPost in 1..RawVideoRules.SLOTS_AHEAD)
        assertTrue(api.inits.all { it.size <= RawVideoRules.BATCH }); assertTrue(up.maxIn <= 3)
        assertTrue("calls stay in the hundreds, not thousands: ${api.inits.size} slot calls", api.inits.size in 60..250)
    }

    @Test fun `when the plan's video count is reached the rest says so at once, nothing more is asked, and what was added stays`() = runTest {
        val api = RawApi().apply { slot = { _, _ -> if (counter++ >= 130) RawSlot.Refused("library_videos_full", "Your videos are full (500 videos).") else RawSlot.Upload("s$counter", RawPlan.Post("https://s3.example/up/s$counter", emptyMap())) } }
        val q = fpQueue(api); q.enqueue((0 until 2000).map { raw("V$it") }); q.run()
        val ready = q.items.value.count { it.phase == RawPhase.Ready }; val failed = q.items.value.filter { it.phase == RawPhase.Failed }
        assertEquals(130, ready); assertEquals(1870, failed.size); assertTrue(failed.all { it.failure!!.problem == RawProblem.Full && it.failure!!.problem.retry })
        assertTrue("it stopped asking: ${api.inits.size} calls", api.inits.size <= 14)
    }

    @Test fun `a queue of thousands is saved a few times, not at every change, and a restart carries on`() = runTest {
        class Counting : QueueStorage { var text: String? = null; var saves = 0; override fun load() = text; override fun save(text: String) { this.text = text; saves++ } }
        val st = Counting(); val api = RawApi(); val q = fpQueue(api, storage = st, saveEvery = 1000L)
        q.enqueue((0 until 300).map { raw("V$it") }); q.run()
        assertEquals(300, q.items.value.count { it.phase == RawPhase.Ready })
        assertTrue("saved ${st.saves} times for 300 videos", st.saves < 30)
        // the app was killed with everything still waiting: the saved list holds what was queued, a new queue finishes it
        val st2 = Counting(); val q1 = fpQueue(RawApi(), storage = st2, saveEvery = 1000L); q1.enqueue((0 until 500).map { raw("W$it") }); q1.flush()
        val q2 = fpQueue(api, storage = st2); assertEquals(500, q2.items.value.size); q2.run(); assertEquals(500, q2.items.value.count { it.phase == RawPhase.Ready })
    }
}

private class NoopUp : RawUploader {
    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) {}
    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit) = "e"
}
