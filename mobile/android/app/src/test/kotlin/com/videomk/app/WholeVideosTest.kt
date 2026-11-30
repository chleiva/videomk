package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.InputStream

private const val MIB = 1024L * 1024

private fun readyItem(id: String, transient: Boolean = true, bytes: Long = 5_000_000) = MediaPhoto(id, null, "2026-11-30T10:00:00Z", null, 1920, 1080, bytes, "https://t/$id", kind = MediaKind.Video, duration = 1200.0, original = true, transient = transient)
private fun whole(id: String, size: Long = 200 * MIB, dur: Long? = 1_200_000L) = RawItem(id, "content://v/$id", size, "video/mp4", durationMs = dur, transient = true)

/** The library's raw-video routes, scripted (R253): what the server says to `transient: true`. */
private class TransientApi : MediaApi {
    val inits = mutableListOf<List<RawInit>>()
    val completes = mutableListOf<Pair<String, List<RawPart>>>()
    val deleted = mutableListOf<List<String>>()
    var counter = 0
    /** A multipart slot of 3 parts of 64 MiB (the real part size above 2 GiB), unless a test says otherwise. */
    var slot: (Int, RawInit) -> RawSlot = { _, r -> val id = "t${++counter}"; RawSlot.Upload(id, RawPlan.Multipart(64 * MIB, (1..3).map { n -> RawPartLink(n, "https://s3/$id/p$n", 64 * MIB) })) }
    var poll: (String) -> RawPoll = { id -> RawPoll(id, RawStatus.Ready, readyItem(id)) }
    override suspend fun rawInit(items: List<RawInit>): List<RawSlot> { inits += items; return items.mapIndexed { i, r -> slot(i, r) } }
    override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll { completes += id to parts; return RawPoll(id, RawStatus.Processing) }
    override suspend fun rawPoll(ids: List<String>): List<RawPoll> = ids.map { poll(it) }
    override suspend fun delete(ids: List<String>): DeleteResult { deleted += ids; return DeleteResult(ids.size, 0) }
    override suspend fun summary() = error("unused")
    override suspend fun requestUploads(items: List<UploadRequestItem>) = error("unused")
    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter) = error("unused")
    override suspend fun item(id: String) = error("unused")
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

private class PartUp : RawUploader {
    val parts = mutableListOf<Triple<String, Long, Long>>()
    var failFrom: Int? = null
    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { yield() }
    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String {
        yield()
        if (failFrom != null && parts.size >= failFrom!!) throw ApiError.Network
        progress(length); parts += Triple(url, offset, length); return "etag-" + url.substringAfterLast('/')
    }
}

/**
 * R253 (A): a phone video longer than the light threshold goes up WHOLE as a transient My media upload. The rules: when it goes whole, what the request says, parts and resume, a duplicate, a full transient store,
 * the limits, removal, and the shared network rule. Nothing here touches a phone.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class WholeVideosTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider() }

    private val api = TransientApi()
    private var clock = 5_000L
    private fun queue(up: RawUploader = PartUp(), storage: QueueStorage = MemoryQueueStorage(), a: MediaApi = api, keepDone: Boolean = true) =
        RawVideoQueue(a, storage, { item -> object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = ByteArrayInputStream(ByteArray(0)) } }, up,
            hasher = { null }, wait = { clock += it }, now = { clock }, tries = 3, backoffMillis = { 0 }, keepDone = keepDone)
    private fun RawVideoQueue.byId(id: String) = items.value.first { it.id == id }

    private fun capsJson(flag: String, limits: String = "") = Json.parseToJsonElement("""{"enabled":true,"available":true,"paused":false,"clips_per_day":3,"clips_left_today":3,"clips_per_video":2,"max_bytes":26214400,"used_seconds":15$flag$limits}""").jsonObject

    // ---- the capabilities and the decision

    @Test fun `the flag and the limits are read as the server sends them, and an older server has none`() {
        val on = VideoUploadCaps.fromJson(capsJson(""","whole_file":true,"understands_long_videos":true""", ""","whole_file_limits":{"max_bytes":20000000000,"max_seconds":14400,"light_seconds":20,"transient_days":7,"transient_bytes":20000000000,"upload":"library_raw_multipart","flag":"transient"}"""))!!
        assertTrue(on.wholeFile); assertEquals(20_000_000_000L, on.whole.maxBytes); assertEquals(14_400, on.whole.maxSeconds); assertEquals(20, on.whole.lightSeconds); assertEquals(7, on.whole.transientDays)
        val old = VideoUploadCaps.fromJson(capsJson(""))!!
        assertFalse(old.wholeFile); assertEquals(20, old.whole.lightSeconds)   // nothing changes for an older server
        assertFalse(VideoUploadCaps.fromJson(capsJson(""","whole_file":"yes""""))!!.wholeFile)   // anything but a real true is false
    }

    @Test fun `only a phone video longer than the light threshold goes whole, and only where the server says so`() {
        val on = VideoUploadCaps.fromJson(capsJson(""","whole_file":true"""))!!
        assertTrue(WholeRules.isWhole(on, 1_200_000L)); assertTrue(WholeRules.isWhole(on, 20_001L))
        assertFalse("20 s keeps the clip path", WholeRules.isWhole(on, 20_000L)); assertFalse(WholeRules.isWhole(on, 6_000L))
        assertTrue("an unknown length cannot be cut on the phone either", WholeRules.isWhole(on, null))
        assertFalse("flag off: exactly as before", WholeRules.isWhole(VideoUploadCaps.fromJson(capsJson(""))!!, 1_200_000L)); assertFalse(WholeRules.isWhole(null, 1_200_000L))
        assertEquals("the server's threshold is followed", false, WholeRules.isWhole(on.copy(whole = on.whole.copy(lightSeconds = 60)), 45_000L))
    }

    @Test fun `the slot request says transient true, and a library video does not`() {
        assertEquals("""{"size_bytes":10,"content_type":"video/mp4","transient":true}""", RawInit(10, "video/mp4", transient = true).toJson().toString())
        assertEquals("""{"size_bytes":10,"content_type":"video/mp4"}""", RawInit(10, "video/mp4").toJson().toString())
    }

    // ---- parts, resume, duplicate

    @Test fun `a whole video goes up in 64 MiB parts as a transient upload and ends ready with its library id`() = runTest {
        val up = PartUp(); val q = queue(up)
        q.enqueue(listOf(whole("w1", 150 * MIB)))
        q.run()
        assertTrue("the request is transient", api.inits.single().single().transient)
        assertEquals(listOf(0L, 64 * MIB, 128 * MIB), up.parts.map { it.second }); assertTrue(up.parts.all { it.third == 64 * MIB })
        assertEquals(listOf(1, 2, 3), api.completes.single().second.map { it.n })
        val x = q.byId("w1"); assertEquals(RawPhase.Ready, x.phase); assertEquals("t1", x.libId); assertTrue("a copy the server says is transient is ours to delete", x.owned)
    }

    @Test fun `progress is the real share of the bytes that arrived`() = runTest {
        val q = queue(PartUp().also { it.failFrom = 2 })
        q.enqueue(listOf(whole("w1", 192 * MIB)))
        q.run()
        val x = q.byId("w1")
        assertEquals("two thirds of a three-part file", 66, x.percent)
        assertEquals(WaitState.Held(false, 64 * MIB), WaitMapping.ofRaw(x))   // the connection was lost: held, not failed for good
    }

    @Test fun `a killed app carries on from the last part that arrived`() = runTest {
        val storage = MemoryQueueStorage()
        val up1 = PartUp().also { it.failFrom = 1 }
        val q1 = queue(up1, storage); q1.enqueue(listOf(whole("w1", 192 * MIB))); q1.run()
        assertEquals(1, up1.parts.size)
        // a new process: the queue is read from the saved state
        val up2 = PartUp(); val q2 = queue(up2, storage)
        q2.retryOffline(); q2.run()
        assertEquals("only the parts that were missing go up", listOf(64 * MIB, 128 * MIB), up2.parts.map { it.second })
        assertEquals(1, api.inits.size); assertEquals(RawPhase.Ready, q2.byId("w1").phase)
        assertEquals("the ready video stays in the saved state with its library id until a Create takes it", "t1", queue(PartUp(), storage).byId("w1").libId)
    }

    @Test fun `the same file already in My media answers duplicate - its library item is used and nothing is ever deleted from it`() = runTest {
        var removed: RawItem? = null
        api.slot = { _, _ -> RawSlot.Duplicate(readyItem("lib-9", transient = false)) }
        val q = queue(); q.discard = { removed = it }
        q.enqueue(listOf(whole("w1")))
        q.run()
        val x = q.byId("w1")
        assertEquals(RawPhase.Duplicate, x.phase); assertEquals("lib-9", x.libId); assertFalse("a My media video is never ours to delete", x.owned)
        assertEquals(WaitState.Ready("lib-9"), WaitMapping.ofRaw(x))
        q.remove("w1"); assertNotNull(removed); assertFalse(removed!!.owned)
    }

    @Test fun `a full transient store is one honest line with a next step, per video, and the others go on`() = runTest {
        api.slot = { i, r -> if (i == 1) RawSlot.Refused("transient_full", "Too many videos waiting to be used.") else RawSlot.Upload("t$i", RawPlan.Post("https://s3/t$i", emptyMap())) }
        val q = queue(); q.enqueue(listOf(whole("a"), whole("b"), whole("c"))); q.run()
        assertEquals(RawPhase.Failed, q.byId("b").phase); assertEquals(RawProblem.TransientFull, q.byId("b").failure!!.problem)
        assertEquals("You have a lot of videos waiting to be used. Try again after your video is made.", q.byId("b").failure!!.text())
        assertTrue("Try again is the next step", RawProblem.TransientFull.retry)
        assertEquals(RawPhase.Ready, q.byId("a").phase); assertEquals(RawPhase.Ready, q.byId("c").phase)
        assertEquals(WaitState.Failed(true, WaitWhy.TooMany), WaitMapping.ofRaw(q.byId("b")))
    }

    // ---- limits

    @Test fun `a file over the size limit and a video over the length limit fail at once, with the numbers, and no call is made`() = runTest {
        val q = queue(); q.maxBytes = 20_000_000_000L; q.maxSeconds = 14_400
        q.enqueue(listOf(whole("big", size = 24_800_000_000L), whole("long", dur = (5 * 3600 + 10 * 60) * 1000L), whole("ok", dur = 4 * 3600 * 1000L)))
        assertEquals(RawProblem.TooBig, q.byId("big").failure!!.problem); assertEquals("This video is 24.8 GB. The most we can add is 20 GB.", q.byId("big").failure!!.text())
        assertEquals(RawProblem.TooLong, q.byId("long").failure!!.problem); assertEquals("This video is 5 h 10 min. The most we can use is 4 h.", q.byId("long").failure!!.text())
        assertFalse("neither can be retried: Remove is the next step", RawProblem.TooBig.retry || RawProblem.TooLong.retry)
        q.run()
        assertEquals("only the video within the limits asked for a slot", 1, api.inits.sumOf { it.size }); assertEquals(RawPhase.Ready, q.byId("ok").phase)
        assertEquals("exactly 4 hours is allowed", 1, q.items.value.count { it.phase == RawPhase.Ready })
    }

    @Test fun `the limits are the server's (setLimits), and the Spanish words carry the same numbers`() {
        Txt.provider = JvmStringProvider("es")
        try { assertEquals("Este video dura 5 h 10 min. Lo máximo que podemos usar es 4 h.", RawWords.tooLong(5 * 3600 + 600, 14_400)) } finally { Txt.provider = JvmStringProvider() }
    }

    // ---- removal

    @Test fun `removing a ready transient video deletes the copy on the server, and removing one still on its way only stops it`() = runTest {
        val deleted = mutableListOf<RawItem>()
        val q = queue(); q.discard = { deleted += it }
        q.enqueue(listOf(whole("w1"))); q.run()
        q.remove("w1")
        assertEquals(listOf("t1"), deleted.filter { it.owned }.map { it.libId })
        q.enqueue(listOf(whole("w2"))); q.remove("w2")   // not started: nothing was created on the server
        assertTrue(deleted.last().let { !it.owned && it.libId == null })
        assertTrue(q.items.value.isEmpty())
    }

    @Test fun `a taken video leaves the saved queue, a waiting one stays, a restart finds them`() = runTest {
        val storage = MemoryQueueStorage(); val q = queue(storage = storage)
        q.enqueue(listOf(whole("w1"), whole("w2"))); q.run()
        q.acknowledge(listOf("w1"))
        val again = queue(PartUp(), storage)
        assertEquals(listOf("w2"), again.items.value.map { it.id }); assertEquals("t2", again.byId("w2").libId)
        // My media's own queue forgets finished videos, as it always did
        val plainStore = MemoryQueueStorage(); val plain = queue(storage = plainStore, keepDone = false); plain.enqueue(listOf(whole("p"))); plain.run()
        assertTrue(queue(PartUp(), plainStore, keepDone = false).items.value.isEmpty())
    }

    // ---- the network rule

    @Test fun `a big video on mobile data waits for Wi-Fi by the one shared rule, and Use mobile data lifts it`() {
        val metered = UploadNet(online = true, metered = true)
        assertEquals(UploadRules.Hold.Wifi, UploadRules.hold(metered, 4_100_000_000L, MobilePolicy.WaitForWifi, mobileOk = false))
        assertEquals("under 100 MB just goes", UploadRules.Hold.None, UploadRules.hold(metered, 90 * MIB, MobilePolicy.WaitForWifi, false))
        assertEquals(UploadRules.Hold.None, UploadRules.hold(metered, 4_100_000_000L, MobilePolicy.WaitForWifi, mobileOk = true))
        assertEquals(UploadRules.Hold.None, UploadRules.hold(metered, 4_100_000_000L, MobilePolicy.Always, false))
        assertEquals(UploadRules.Hold.Offline, UploadRules.hold(UploadNet(false, false), 1, MobilePolicy.Always, false))
        // the whole queue's bytes count towards the same gate as the photos and clips
        val g = UploadGate({ metered }); g.report("whole", 4_100_000_000L); g.report("photo", 5_000_000)
        assertEquals(UploadRules.Hold.Wifi, g.hold()); g.useMobileData(); assertEquals(UploadRules.Hold.None, g.hold())
    }

    @Test fun `a Wi-Fi-only whole video is held (tile and card say Waiting for Wi-Fi), and goes when told to`() = runTest {
        var metered = true
        val q = RawVideoQueue(api, MemoryQueueStorage(), { item -> object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = ByteArrayInputStream(ByteArray(0)) } }, PartUp(),
            wait = { clock += it }, now = { clock }, tries = 3, backoffMillis = { 0 }, metered = { metered }, keepDone = true)
        q.enqueue(listOf(whole("w1").copy(wifiOnly = true)))
        assertEquals(WaitState.Held(true, 200 * MIB), WaitMapping.ofRaw(q.byId("w1")))
        q.run(); assertEquals("nothing went while held", 0, api.inits.size)
        q.setWifiOnly("w1", false); q.run(); assertEquals(RawPhase.Ready, q.byId("w1").phase)
    }

    // ---- the request

    @Test fun `a whole video that is ready is a library id with its sound choice, like any library video`() {
        val job = QueuedCreate(id = "r1", owner = "me", brief = "x", title = null, options = CreateOptions(), createdAt = 1, waits = listOf(MediaWait(MediaWait.Kind.Whole, "w1", 1200.0, sound = true)), phoneVideos = 1)
        val src = object : MediaSource { override fun state(w: MediaWait) = WaitState.Ready("lib-1") }
        val (taken, done) = MediaWaits.take(job, src)
        assertEquals(listOf("lib-1"), taken.library); assertEquals(LibraryChoice(0.0, true), taken.choices["lib-1"]); assertTrue(taken.waits.isEmpty()); assertEquals(1, done.size)
        val body = GenerateBody.build("p", "r1", CreateOptions(), emptyList(), null, taken.library, null, null, emptyList(), emptyList(), taken.choices)
        assertEquals("""[{"id":"lib-1","start":0.0,"sound":true}]""", body["library_media"].toString()); assertEquals("true", body["prepare_after_create"].toString())
    }

    @Test fun `the quote counts a whole video that is still going up by its real length, and a clip by the used seconds`() {
        val inputs = QuoteRules.inputs(CreateOptions(), emptyList(), emptyMap(), emptyList(), phonePhotos = 3, pendingVideoSeconds = listOf(18.0, null), usedSeconds = 15, pendingWholeSeconds = listOf(1214.0, null))
        assertEquals(listOf(15.0, 15.0, 1214.0, 15.0), inputs.declaredVideos)   // 1214 s is NOT cut to the used seconds
        assertEquals("""{"photos":3,"videos":[15.0,15.0,1214.0,15.0]}""", inputs.toJson()["declared"].toString())
    }
}
