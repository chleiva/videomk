package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import kotlinx.serialization.json.Json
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

/**
 * R216: long 4K/60 phone videos in My media (docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md). Pure JVM: the queue's rules over fake ports, no phone, no bytes (a 6.4 GB video is a number).
 * Covers: the 20 GB ceiling and its plain refusal, the size-and-time advice, the measured speed, Wi-Fi only (held, released, stopped between parts), `batch_full`, 64 MiB part offsets,
 * fresh links by id (no hash of a multi-GB file), the reslot limit, and the words in both languages.
 */
private const val MIB = 1024L * 1024
private const val GB20 = 20_000_000_000L

private fun lvideo(id: String) = MediaPhoto(id, null, "2026-11-29T10:00:00Z", null, 3840, 2160, 5_000_000, "https://t/$id", kind = MediaKind.Video, duration = 1011.0, original = true, usedSeconds = 5)
private fun big(id: String, size: Long, sha: String? = null) = RawItem(id, "content://v/$id", size, "video/quicktime", sha = sha)

/** Multipart slot of [size] bytes in [partSize] parts, all links under /p/<id>-<n>[-<gen>]. */
private fun bigSlot(id: String, size: Long, partSize: Long, done: Map<Int, String> = emptyMap(), gen: String = "") : RawSlot.Upload {
    val n = ((size + partSize - 1) / partSize).toInt()
    return RawSlot.Upload(id, RawPlan.Multipart(partSize, (1..n).map { RawPartLink(it, "https://s3.example/p/$id-$it$gen", if (it < n) partSize else size - partSize * (n - 1)) }), done)
}

private class LApi : MediaApi {
    val inits = mutableListOf<List<RawInit>>()
    val links = mutableListOf<String>()
    val completes = mutableListOf<Pair<String, List<RawPart>>>()
    var counter = 0
    var slot: (Int, RawInit) -> RawSlot = { _, _ -> RawSlot.Upload("s${++counter}", RawPlan.Post("https://s3.example/up/s$counter", mapOf("key" to "k"))) }
    var linkAnswer: (String, Int) -> RawSlot = { id, _ -> throw ApiError.Server }
    override suspend fun rawInit(items: List<RawInit>): List<RawSlot> { inits += items; return items.mapIndexed { i, r -> slot(i, r) } }
    override suspend fun rawLinks(id: String): RawSlot { links += id; return linkAnswer(id, links.size) }
    override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll { completes += id to parts; return RawPoll(id, RawStatus.Processing) }
    override suspend fun rawPoll(ids: List<String>): List<RawPoll> = ids.map { RawPoll(it, RawStatus.Ready, lvideo("v-$it")) }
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

private class LUp : RawUploader {
    val posts = mutableListOf<String>()
    val parts = mutableListOf<Triple<String, Long, Long>>()
    val failing = HashMap<String, Throwable>()
    /** Links in here keep failing (the connection stays down); the others fail once. */
    val persistent = HashSet<String>()
    /** Runs after each part that was sent (a test flips the network or moves the clock here). */
    var afterPart: (Int) -> Unit = {}
    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { yield(); failing[url]?.let { if (url !in persistent) failing.remove(url); throw it }; progress(source.length); posts += url }
    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String {
        yield(); failing[url]?.let { if (url !in persistent) failing.remove(url); throw it }
        progress(length); parts += Triple(url, offset, length); afterPart(parts.size); return "etag-${url.substringAfterLast('/')}"
    }
}

@OptIn(ExperimentalCoroutinesApi::class)
class RawLargeVideosTest {
    private lateinit var server: MockWebServer
    @Before fun setUp() { Txt.provider = JvmStringProvider(); server = MockWebServer().apply { start() } }
    @After fun tearDown() { server.close() }

    private var clock = 1_000_000L
    private var metered = false
    private val hashed = mutableListOf<String>()
    private val speed = MemorySpeedStore()
    private fun queue(api: MediaApi, up: RawUploader, storage: QueueStorage = MemoryQueueStorage()) =
        RawVideoQueue(api, storage, { item -> object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = ByteArrayInputStream(ByteArray(0)) } }, up,
            hasher = { hashed += it.id; "h-" + it.id }, wait = { }, now = { clock }, parallel = 3, tries = 3, backoffMillis = { 0 }, metered = { metered }, speed = speed)
    private fun RawVideoQueue.byId(id: String) = items.value.first { it.id == id }

    // ---- the true maximum

    @Test fun `twenty billion bytes is added and one byte more is refused at once with the plain words and no call`() = runTest {
        val api = LApi().apply { slot = { _, r -> bigSlot("s", r.sizeBytes, 64 * MIB) } }; val up = LUp(); val q = queue(api, up)
        assertEquals(20_000_000_000L, RawVideoRules.DEFAULT_MAX_FILE_BYTES); assertEquals(GB20, q.maxBytes); assertEquals(14_400, RawVideoRules.DEFAULT_MAX_SECONDS)
        q.enqueue(listOf(big("ok", GB20), big("over", GB20 + 1), big("huge", 24_800_000_000L))); q.run()
        assertEquals(RawPhase.Ready, q.byId("ok").phase)
        assertEquals(listOf(GB20), api.inits.single().map { it.sizeBytes })   // only the acceptable one was ever sent to the server
        val over = q.byId("over"); assertEquals(RawPhase.Failed, over.phase); assertEquals(RawProblem.TooBig, over.failure!!.problem); assertFalse(over.failure!!.problem.retry)
        assertEquals("This video is 20.1 GB. The most we can add is 20 GB.", over.failure!!.text())
        assertEquals("This video is 24.8 GB. The most we can add is 20 GB.", q.byId("huge").failure!!.text())
        assertEquals(0, q.retryAll())   // nothing about a file over the maximum can be retried
    }

    @Test fun `the maximum is the server's when the summary says it, and the refusal speaks in Spanish`() = runTest {
        val q = queue(LApi(), LUp()); q.maxBytes = 5_000_000_000L
        q.enqueue(listOf(big("a", 6_400_000_000L)))
        assertEquals("This video is 6.4 GB. The most we can add is 5 GB.", q.byId("a").failure!!.text())
        Txt.provider = JvmStringProvider("es")
        assertEquals("Este video pesa 6,4 GB. Lo máximo que podemos agregar es 5 GB.", RawWords.tooBig(6_400_000_000L, 5_000_000_000L))   // the decimal comma of the language
        val v = VideoLibrary.fromJson(Json.parseToJsonElement("""{"enabled":true,"can_add":true,"max_file_bytes":20000000000,"max_seconds":14400}""").jsonObject)
        assertEquals(GB20, v.maxFileBytes); assertEquals(14_400, v.maxSeconds)
        val old = VideoLibrary.fromJson(Json.parseToJsonElement("""{"enabled":true,"can_add":true}""").jsonObject)
        assertEquals(GB20, old.maxFileBytes); assertEquals(14_400, old.maxSeconds)   // an older server says nothing: the new defaults hold
    }

    // ---- size, time, mobile data

    @Test fun `sizes are in decimal units like the storage meter`() {
        assertEquals("850 MB", RawUploadAdvice.sizeText(850_000_000)); assertEquals("6.4 GB", RawUploadAdvice.sizeText(6_400_000_000L)); assertEquals("20 GB", RawUploadAdvice.sizeText(GB20))
        assertEquals("1 GB", RawUploadAdvice.sizeText(1_000_000_000L)); assertEquals("0 MB", RawUploadAdvice.sizeText(0)); assertEquals("1000 MB", RawUploadAdvice.sizeText(999_999_999))
    }

    @Test fun `the sheet asks from one gigabyte in all and never for a small add`() {
        assertFalse(RawUploadAdvice.advise(999_999_999, false, null).needsConfirm)
        assertTrue(RawUploadAdvice.advise(1_000_000_000, false, null).needsConfirm)
        assertEquals(1_000_000_000L, RawVideoRules.CONFIRM_BYTES)
        val two = RawUploadAdvice.advise(2 * 500_000_000L, false, null); assertTrue(two.needsConfirm); assertEquals("1 GB", two.sizeText)   // two half-gigabyte picks add up
    }

    @Test fun `the time is said only from a speed this phone measured, in both languages`() {
        val a = RawUploadAdvice.advise(6_400_000_000L, false, null)
        assertNull(a.estimateText); assertEquals("6.4 GB", a.summaryLine); assertNull(a.mobileLine)   // no measurement: the size, never an invented time
        val mb = 4_000_000.0   // 4 MB/s
        assertEquals("About 27 min on this connection", RawUploadAdvice.advise(6_400_000_000L, false, mb).estimateText)
        assertEquals("About 2 h 10 min on this connection", RawUploadAdvice.estimateText((130 * 60 * mb).toLong(), mb))
        assertEquals("About 2 h on this connection", RawUploadAdvice.estimateText((120 * 60 * mb).toLong(), mb))
        assertEquals("Under a minute on this connection", RawUploadAdvice.estimateText(100_000_000L, mb))
        assertEquals("6.4 GB · About 27 min on this connection", RawUploadAdvice.advise(6_400_000_000L, false, mb).summaryLine)
        assertNull(RawUploadAdvice.estimateText(1_000_000_000L, 0.0)); assertNull(RawUploadAdvice.estimateText(1_000_000_000L, Double.NaN))
        Txt.provider = JvmStringProvider("es")
        assertEquals("Unos 27 min con esta conexión", RawUploadAdvice.advise(6_400_000_000L, false, mb).estimateText)
        assertEquals("Unas 2 h 10 min con esta conexión", RawUploadAdvice.estimateText((130 * 60 * mb).toLong(), mb)); assertEquals("Menos de un minuto con esta conexión", RawUploadAdvice.estimateText(100_000_000L, mb))
    }

    @Test fun `on mobile data the sheet says how much data it will use`() {
        assertEquals("You are on mobile data. This will use 6.4 GB.", RawUploadAdvice.advise(6_400_000_000L, true, null).mobileLine)
        Txt.provider = JvmStringProvider("es"); assertEquals("Estás con datos móviles. Esto usará 6,4 GB.", RawUploadAdvice.advise(6_400_000_000L, true, null).mobileLine)
    }

    @Test fun `the measured speed is a moving average that ignores small transfers`() {
        assertNull(RawUploadAdvice.learn(null, 1 * MIB, 1000))                                          // too small to say anything
        val first = RawUploadAdvice.learn(null, 64 * MIB, 16_000)!!; assertEquals(64 * MIB / 16.0, first, 1.0)   // 4 MiB/s
        val next = RawUploadAdvice.learn(first, 64 * MIB, 8_000)!!; assertEquals(0.3 * (64 * MIB / 8.0) + 0.7 * first, next, 1.0)
        assertEquals(first, RawUploadAdvice.learn(first, 64 * MIB, 0)!!, 0.0)
        val q = queue(LApi().apply { slot = { _, r -> bigSlot("s", r.sizeBytes, 64 * MIB) } }, LUp().apply { afterPart = { clock += 16_000 } })
        q.enqueue(listOf(big("a", 256 * MIB))); runTestBlocking(q)
        assertEquals(64 * MIB / 16.0, q.observedSpeed()!!, 1.0)                                         // learned from the parts of the upload itself
    }

    private fun runTestBlocking(q: RawVideoQueue) = kotlinx.coroutines.runBlocking { q.run() }

    // ---- 64 MiB parts

    @Test fun `a 6_4 GB video goes up in 64 MiB parts at exactly the right offsets`() = runTest {
        val size = 6_400_000_000L; val ps = 64 * MIB
        val api = LApi().apply { slot = { _, r -> bigSlot("m", r.sizeBytes, ps) } }; val up = LUp(); val q = queue(api, up)
        q.enqueue(listOf(big("v", size))); q.run()
        val n = ((size + ps - 1) / ps).toInt(); assertEquals(96, n)
        assertEquals((0 until n).map { it * ps }, up.parts.map { it.second }); assertEquals(size, up.parts.sumOf { it.third }); assertTrue(up.parts.dropLast(1).all { it.third == ps })
        assertEquals((1..n).toList(), api.completes.single().second.map { it.n }); assertEquals(RawPhase.Ready, q.byId("v").phase)
        assertTrue(hashed.isEmpty())   // a 6 GB video is never hashed on the phone (only files up to 150 MB are); the server fingerprints it
    }

    // ---- Wi-Fi only

    @Test fun `a Wi-Fi only video waits on mobile data, says so, does not count as work, and carries on when Wi-Fi comes`() = runTest {
        val api = LApi(); val up = LUp(); val q = queue(api, up)
        metered = true
        q.enqueue(listOf(big("a", 5_000_000, "h").copy(wifiOnly = true), big("b", 5_000_000, "h2")))
        q.run()
        assertEquals(1, up.posts.size)                                                  // b (any connection) went; a is held
        val a = q.byId("a"); assertEquals(RawPhase.Waiting, a.phase); assertTrue(a.held); assertNull(a.serverId)
        assertEquals(1, api.inits.single().size)                                        // nothing about a was asked of the server
        assertFalse(q.hasWork()); assertEquals(1, q.batch.value.held); assertFalse(q.batch.value.active)
        assertEquals("Waiting for Wi-Fi", RawWords.heldLine(q.batch.value)); assertEquals("Video, waiting for Wi-Fi", RawWords.tile(a))
        metered = false; q.networkChanged(); assertTrue(q.hasWork()); q.run()
        assertEquals(RawPhase.Ready, q.byId("a").phase); assertFalse(q.byId("a").held); assertNull(RawWords.heldLine(q.batch.value))
        Txt.provider = JvmStringProvider("es"); assertEquals("Esperando Wi-Fi", RawWords.heldLine(RawBatch(1, 0, 0, 0, false, 1)))
    }

    @Test fun `a Wi-Fi only upload stops between parts when the connection turns metered, keeps what arrived and resumes without a new slot`() = runTest {
        val size = 500L * MIB; val ps = 64 * MIB
        val api = LApi().apply { slot = { _, r -> bigSlot("m", r.sizeBytes, ps) } }; val up = LUp(); val q = queue(api, up)
        up.afterPart = { n -> if (n == 3) metered = true }
        q.enqueue(listOf(big("v", size).copy(wifiOnly = true))); q.run()
        assertEquals(3, up.parts.size); assertEquals(setOf(1, 2, 3), q.byId("v").etags.keys); assertEquals(RawPhase.Waiting, q.byId("v").phase); assertTrue(q.byId("v").held)
        assertEquals(1, api.inits.size)
        metered = false; q.networkChanged(); q.run()
        assertEquals((0 until 8).map { it * ps }, up.parts.map { it.second }); assertEquals(1, api.inits.size); assertTrue(api.links.isEmpty())   // part 1..3 were not sent again
        assertEquals(RawPhase.Ready, q.byId("v").phase)
    }

    @Test fun `Add now lets a held video go, and the choice is saved with the queue`() = runTest {
        val storage = MemoryQueueStorage(); val q = queue(LApi(), LUp(), storage)
        metered = true
        q.enqueue(listOf(big("a", 5_000_000, "h").copy(wifiOnly = true))); q.run()
        assertTrue(q.byId("a").held); assertTrue(storage.load()!!.contains("\"wifi\":true"))
        val q2 = queue(LApi(), LUp(), storage); assertTrue(q2.byId("a").wifiOnly); assertTrue(q2.byId("a").held)
        q2.setWifiOnly("a", false); assertFalse(q2.byId("a").held); q2.run(); assertEquals(RawPhase.Ready, q2.byId("a").phase)
        assertFalse(big("x", 1).toJson().toString().contains("wifi"))   // the default is not written
    }

    // ---- a bulk answer too big for one response

    @Test fun `batch_full leaves the video waiting and it is asked again, never shown as a failure`() = runTest {
        var round = 0
        val api = LApi().apply { slot = { i, r -> if (r.sha256 == "h2" && round++ == 0) RawSlot.Refused("batch_full", "Many large videos at once. This one is sent next.") else RawSlot.Upload("s${++counter}", RawPlan.Post("https://s3.example/up/s$counter", emptyMap())) } }
        val up = LUp(); val q = queue(api, up)
        q.enqueue(listOf(big("a", 5_000_000, "h1"), big("b", 5_000_000, "h2"))); q.run()
        assertEquals(listOf(2, 1), api.inits.map { it.size }); assertEquals(2, up.posts.size)
        assertTrue(q.items.value.all { it.phase == RawPhase.Ready }); assertEquals(0, q.batch.value.failed)
    }

    @Test fun `a server that answers batch_full for everything cannot make the queue loop for ever`() = runTest {
        val api = LApi().apply { slot = { _, _ -> RawSlot.Refused("batch_full", null) } }
        val q = queue(api, LUp()); q.enqueue(listOf(big("a", 5_000_000, "h1"))); q.run()
        assertEquals(RawPhase.Failed, q.byId("a").phase); assertEquals(3, api.inits.size)
    }

    // ---- fresh links by id: the same slot, no hash

    private fun refused(url: String, up: LUp) { up.failing[url] = RawUploadRefused() }

    @Test fun `an expired link asks for fresh links by id and carries on from the next part, with no new slot and no hash`() = runTest {
        val size = 500L * MIB; val ps = 64 * MIB
        val api = LApi().apply {
            slot = { _, r -> bigSlot("m", r.sizeBytes, ps) }
            linkAnswer = { id, _ -> bigSlot(id, size, ps, done = mapOf(1 to "etag-m-1", 2 to "etag-m-2"), gen = "-fresh") }
        }
        val up = LUp(); refused("https://s3.example/p/m-3", up)
        val q = queue(api, up); q.enqueue(listOf(big("v", size))); q.run()
        assertEquals(1, api.inits.size); assertEquals(listOf("m"), api.links); assertTrue(hashed.isEmpty())
        assertEquals(listOf("m-1", "m-2", "m-3-fresh", "m-4-fresh", "m-5-fresh", "m-6-fresh", "m-7-fresh", "m-8-fresh").map { "https://s3.example/p/$it" }, up.parts.map { it.first })
        assertEquals(1, q.byId("v").reslots); assertEquals(RawPhase.Ready, q.byId("v").phase)
        assertEquals((1..8).toList(), api.completes.single().second.map { it.n })
    }

    @Test fun `when the slot is gone on the server the video starts again as a new one`() = runTest {
        val api = LApi().apply { slot = { _, r -> RawSlot.Upload("s${++counter}", RawPlan.Post("https://s3.example/up/s$counter", emptyMap())) }; linkAnswer = { _, _ -> throw ApiError.NotFound } }
        val up = LUp(); refused("https://s3.example/up/s1", up)
        val q = queue(api, up); q.enqueue(listOf(big("a", 5_000_000, "h"))); q.run()
        assertEquals(2, api.inits.size); assertEquals(1, api.links.size); assertEquals(RawPhase.Ready, q.byId("a").phase)
    }

    @Test fun `four fresh links are tried before a video is given up, and the fifth refusal fails it`() = runTest {
        assertEquals(4, RawVideoRules.MAX_RESLOTS)
        val ps = 64 * MIB; val size = 200L * MIB
        val api = LApi().apply { slot = { _, r -> bigSlot("m", r.sizeBytes, ps) }; linkAnswer = { id, k -> bigSlot(id, size, ps, gen = "-g$k") } }
        val up = LUp(); for (k in 0..4) up.failing["https://s3.example/p/m-1" + (if (k == 0) "" else "-g$k")] = RawUploadRefused()
        val q = queue(api, up); q.enqueue(listOf(big("v", size))); q.run()
        assertEquals(RawProblem.Upload, q.byId("v").failure!!.problem); assertEquals(4, api.links.size); assertEquals(1, api.inits.size)
        // one refusal fewer: the video makes it
        val api2 = LApi().apply { slot = { _, r -> bigSlot("m", r.sizeBytes, ps) }; linkAnswer = { id, k -> bigSlot(id, size, ps, gen = "-g$k") } }
        val up2 = LUp(); for (k in 0..3) up2.failing["https://s3.example/p/m-1" + (if (k == 0) "" else "-g$k")] = RawUploadRefused()
        val q2 = queue(api2, up2); q2.enqueue(listOf(big("w", size))); q2.run(); assertEquals(RawPhase.Ready, q2.byId("w").phase)
    }

    @Test fun `links older than 100 minutes are renewed before the next part without counting as a failure`() = runTest {
        val size = 400L * MIB; val ps = 64 * MIB
        val api = LApi().apply { slot = { _, r -> bigSlot("m", r.sizeBytes, ps) }; linkAnswer = { id, k -> bigSlot(id, size, ps, done = mapOf(1 to "etag-m-1", 2 to "etag-m-2"), gen = "-n") } }
        val up = LUp(); up.afterPart = { n -> if (n == 2) clock += RawVideoRules.LINK_FRESH_MILLIS + 1 }
        val q = queue(api, up); q.enqueue(listOf(big("v", size))); q.run()
        assertEquals(listOf("m"), api.links); assertEquals(0, q.byId("v").reslots); assertEquals(1, api.inits.size); assertTrue(hashed.isEmpty())
        assertEquals(7, up.parts.size); assertEquals(listOf(1, 2, 3, 4, 5, 6, 7), api.completes.single().second.map { it.n })
        assertTrue(up.parts.drop(2).all { it.first.endsWith("-n") })   // after the renewal every part used the fresh links
    }

    @Test fun `a 20 GB video resumes after the app was killed and hours passed without being hashed or given a new slot`() = runTest {
        val ps = 64 * MIB
        val api = LApi().apply { slot = { _, r -> bigSlot("big", r.sizeBytes, ps) }; linkAnswer = { id, _ -> bigSlot(id, GB20, ps, done = mapOf(1 to "e1", 2 to "e2"), gen = "-r") } }
        val up = LUp(); val storage = MemoryQueueStorage(); val q1 = queue(api, up, storage)
        up.failing["https://s3.example/p/big-3"] = ApiError.Network; up.persistent += "https://s3.example/p/big-3"
        q1.enqueue(listOf(big("v", GB20))); q1.run()
        assertEquals(RawProblem.Offline, q1.byId("v").failure!!.problem); assertEquals(setOf(1, 2), q1.byId("v").etags.keys)
        // killed; three hours later a new queue reads the file
        clock += 3 * 3_600_000L; up.parts.clear(); up.failing.clear(); up.persistent.clear()
        val q2 = queue(api, up, storage)
        assertEquals(1, q2.retryOffline()); q2.run()
        assertEquals(1, api.inits.size); assertEquals(listOf("big"), api.links); assertTrue(hashed.isEmpty())
        val n = ((GB20 + ps - 1) / ps).toInt(); assertEquals(299, n)
        assertEquals((2 until n).map { it * ps }, up.parts.map { it.second }); assertEquals((1..n).toList(), api.completes.single().second.map { it.n })
        assertEquals(RawPhase.Ready, q2.byId("v").phase)
    }

    // ---- the batch and the words

    @Test fun `held videos are not active work and the batch counts them`() {
        assertEquals(RawBatch(3, 1, 0, 0, false, 2), RawBatch(3, 1, 0, 0, false, 2)); assertNull(RawWords.heldLine(RawBatch(2, 0, 0, 0, true, 1)))   // still moving something: the normal line
        assertEquals("Waiting for Wi-Fi", RawWords.heldLine(RawBatch(2, 0, 0, 0, false, 2)))
    }

    @Test fun `every new word exists in English and Spanish and none of them talks about checking`() {
        val forbidden = listOf("check", "scan", "verif", "safe", "review", "moderat", "revis", "verific", "escane")
        for (tag in listOf("en", "es")) {
            Txt.provider = JvmStringProvider(tag)
            val all = listOf(
                Txt.s(R.string.mvid_raw_err_too_big_size, "12.4 GB", "10 GB"), Txt.s(R.string.mvid_status_wifi), Txt.s(R.string.mvid_raw_a11y_wifi, "Video"), Txt.s(R.string.mvid_estimate_under_minute),
                Txt.s(R.string.mvid_estimate_min, 25), Txt.s(R.string.mvid_estimate_h, 2), Txt.s(R.string.mvid_estimate_h_min, 2, 10), Txt.n(R.plurals.mvid_offer_title, 1, 1), Txt.n(R.plurals.mvid_offer_title, 3, 3),
                Txt.s(R.string.mvid_offer_mobile, "6.4 GB"), Txt.s(R.string.mvid_offer_wifi), Txt.s(R.string.mvid_offer_now), Txt.s(R.string.mvid_offer_add), Txt.s(R.string.mvid_raw_err_too_big),
            )
            all.forEach { w -> assertTrue("$tag: $w", w.isNotBlank() && forbidden.none { w.lowercase().contains(it) } && !w.contains("2 GB")) }
        }
        Txt.provider = JvmStringProvider("en")
        assertEquals("Add 1 video?", Txt.n(R.plurals.mvid_offer_title, 1, 1)); assertEquals("Add 3 videos?", Txt.n(R.plurals.mvid_offer_title, 3, 3)); assertEquals("Add when on Wi-Fi", Txt.s(R.string.mvid_offer_wifi))
        Txt.provider = JvmStringProvider("es")
        assertEquals("¿Agregar 3 videos?", Txt.n(R.plurals.mvid_offer_title, 3, 3)); assertEquals("Agregar con Wi-Fi", Txt.s(R.string.mvid_offer_wifi)); assertEquals("Agregar ahora", Txt.s(R.string.mvid_offer_now))
    }

    // ---- the call

    @Test fun `fresh links are one POST to the video with links true, and the answers are read as a slot or as a state`() = kotlinx.coroutines.runBlocking {
        assertEquals("""{"links":true}""", RawRequests.linksBody().toString())
        val api = ApiMediaApi(ApiClient(configFor(server), FixedAuth()))
        server.enqueue(json(body = """{"status":"upload","id":"a1","upload":{"type":"multipart","part_size":67108864,"parts":[{"n":1,"url":"https://s3/p1","bytes":67108864},{"n":2,"url":"https://s3/p2","bytes":100}]},"expires_in":7200,"parts_done":[{"n":1,"bytes":67108864,"etag":"\"e1\""}]}"""))
        val a = api.rawLinks("a1") as RawSlot.Upload
        val req = server.takeRequest(); assertEquals("POST", req.method); assertEquals("/prod/users/user-1/library/items/a1", req.url.encodedPath); assertEquals("true", Json.parseToJsonElement(req.body!!.utf8()).jsonObject["links"]!!.jsonPrimitive.content)
        assertEquals(67_108_864L, (a.plan as RawPlan.Multipart).partSize); assertEquals(mapOf(1 to "\"e1\""), a.done); assertEquals("a1", a.id)
        server.enqueue(json(202, """{"status":"failed","id":"a1"}""")); assertEquals(RawSlot.Failed("a1"), api.rawLinks("a1"))
        server.enqueue(json(200, """{"id":"a1","status":"ready","item":{"id":"v","kind":"video","added":"x","w":1,"h":1,"bytes":1,"thumb_url":"u"}}""")); assertEquals(RawSlot.Processing("a1"), api.rawLinks("a1"))
        server.enqueue(json(404, """{"message":"Not found"}""")); var gone = false
        try { api.rawLinks("a1") } catch (e: ApiError.NotFound) { gone = true }
        assertTrue(gone); assertNotNull(server)
    }
}
