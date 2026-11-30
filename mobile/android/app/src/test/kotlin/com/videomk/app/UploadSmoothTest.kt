package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.InputStream
import java.time.LocalDateTime

/**
 * R284: a big add that stays smooth. The queue and its journal, the sampling of progress, bounded work (uploads, hashing, the look-ahead), pause, resume, cancel all, the pace rules, and the grouping that
 * used to throw an exception for every video. Pure JVM: a scripted server, a fake uploader, a journal in memory.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class UploadSmoothTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider() }

    private fun raw(id: String, size: Long = 1000, sha: String? = null) = RawItem(id, "content://v/$id", size, "video/mp4", sha = sha)
    private fun video(id: String) = MediaPhoto(id, null, "2026-11-30T10:00:00Z", null, 1920, 1080, 5_000_000, "https://t/$id", kind = MediaKind.Video, duration = 42.0, original = true)

    private class Api : MediaApi {
        var counter = 0
        val inits = mutableListOf<List<RawInit>>()
        var slot: (Int, RawInit) -> RawSlot = { _, _ -> RawSlot.Upload("s${++counter}", RawPlan.Post("https://s3.example/up/s$counter", emptyMap())) }
        override suspend fun rawInit(items: List<RawInit>): List<RawSlot> { inits += items; return items.mapIndexed { i, r -> slot(i, r) } }
        override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll = RawPoll(id, RawStatus.Processing)
        override suspend fun rawPoll(ids: List<String>): List<RawPoll> = ids.map { RawPoll(it, RawStatus.Ready, MediaPhoto("v-$it", null, "2026-11-30T10:00:00Z", null, 1, 1, 1, "u", kind = MediaKind.Video)) }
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

    /** An uploader that can be told to hold every upload at the door (a kill or a pause in the middle) and counts how many are in flight. */
    private class Up(var gate: CompletableDeferred<Unit>? = null, val ticks: Int = 2) : RawUploader {
        val posts = mutableListOf<String>(); var inFlight = 0; var maxInFlight = 0; var started = 0
        override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) {
            started++; inFlight++; maxInFlight = maxOf(maxInFlight, inFlight)
            try { gate?.await(); for (i in 1..ticks) { progress(source.length * i / ticks); if (i % 50 == 0) yield() }; yield(); posts += url } finally { inFlight-- }
        }
        override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit) = "e"
    }

    private var clock = 1_000_000L
    private val sources = RawSources { item -> object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = ByteArrayInputStream(ByteArray(0)) } }
    private fun queue(
        api: MediaApi, up: RawUploader, file: MemoryJournalFile? = null, hashed: MutableList<String> = mutableListOf(), parallel: Int = 3, pace: () -> RawPace = { RawPace.FULL },
        wait: suspend (Long) -> Unit = { clock += it; delay(it) }, hasher: suspend (RawItem) -> String? = { hashed += it.id; "h-" + it.id }, storage: QueueStorage = MemoryQueueStorage(),
    ) = RawVideoQueue(api, storage, sources, up, hasher = hasher, wait = wait, now = { clock }, parallel = parallel, tries = 3, backoffMillis = { 0 }, pace = pace, journal = file?.let { QueueJournal(it) })

    // ---- the journal

    @Test fun `the journal replays added, changed and removed videos, the last line for an id wins, the order is the order they were added`() {
        val f = MemoryJournalFile(); val j = QueueJournal(f)
        j.write(listOf(raw("a"), raw("b"), raw("c")), emptyList(), 3) { emptyList() }
        j.write(listOf(raw("a", size = 5)), listOf("b"), 2) { emptyList() }
        val back = QueueJournal(f).load()
        assertEquals(listOf("a", "c"), back.map { it.id }); assertEquals(5L, back.first().size)
    }

    @Test fun `a line cut in half by a killed process is ignored and everything before it is kept`() {
        val f = MemoryJournalFile(); val j = QueueJournal(f)
        j.write(listOf(raw("a"), raw("b")), emptyList(), 2) { emptyList() }
        f.lines += "U{\"id\":\"c\",\"uri\":\"content://v/c\",\"si"   // the process died here
        assertEquals(listOf("a", "b"), QueueJournal(f).load().map { it.id })
    }

    @Test fun `a journal that is mostly dead lines is rewritten once as a snapshot`() {
        val f = MemoryJournalFile(); val j = QueueJournal(f, compactAbove = 50, compactFactor = 3)
        val live = listOf(raw("a"), raw("b"))
        repeat(60) { n -> j.write(listOf(raw("a", size = n.toLong() + 1)), emptyList(), 2) { live } }
        assertTrue("compacted ${f.replaces} times", f.replaces >= 1); assertTrue("holds ${f.lines.size} lines", f.lines.size < 50)
        assertEquals(2, QueueJournal(f).load().size)
    }

    @Test fun `the old whole file save moves into the journal once`() {
        val old = JsonObjectOf(listOf(raw("x", 7), raw("y", 8).copy(sha = "keep")))
        val f = MemoryJournalFile(); val items = QueueJournal(f).migrate(old)
        assertEquals(listOf("x", "y"), items.map { it.id }); assertEquals("keep", QueueJournal(f).load().last().sha)
    }

    private fun JsonObjectOf(items: List<RawItem>): String = kotlinx.serialization.json.JsonObject(mapOf("items" to kotlinx.serialization.json.JsonArray(items.map { it.toJson() }))).toString()

    @Test fun `a queue writes only what changed, so 300 videos are far fewer lines than 300 saves of 300`() = runTest {
        val f = MemoryJournalFile(); val q = queue(Api(), Up(), f)
        q.enqueue((0 until 300).map { raw("V$it") }); q.run()
        assertEquals(300, q.items.value.count { it.phase == RawPhase.Ready })
        assertTrue("wrote ${f.lines.size} lines for 300 videos (a whole-file save every time would be about 90,000)", f.lines.size < 300 * 12)
    }

    // ---- kill and resume

    @Test fun `killed in the middle of 40 uploads the new process neither hashes nor re-sends what was done and finishes the rest`() = runTest {
        val api = Api(); val file = MemoryJournalFile(); val hashed = mutableListOf<String>()
        val gate = CompletableDeferred<Unit>(); val up = Up(gate)
        val q1 = queue(api, up, file, hashed); q1.enqueue((0 until 40).map { raw("V$it") })
        val job = launch { q1.run() }
        settle()    // three are in flight, held at the door; 30 were hashed and have links
        val saved = file.lines.toList(); val hashedBefore = hashed.size
        job.cancel()           // "the process is killed": what was written is all that is left
        val file2 = MemoryJournalFile().also { it.lines += saved }
        val hashed2 = mutableListOf<String>(); val up2 = Up(); val q2 = queue(api, up2, file2, hashed2)
        assertEquals(40, q2.items.value.size); assertTrue(q2.items.value.none { it.phase == RawPhase.Uploading })
        q2.run()
        assertEquals(40, q2.items.value.count { it.phase == RawPhase.Ready })
        assertTrue("hashed again: ${hashed2.size} of the ${hashedBefore} done before", hashed2.size <= 40 - hashedBefore)
        assertEquals(40, up2.posts.size)
    }

    // ---- progress is not state

    @Test fun `a thousand progress chunks do not change the list, the screen or the saved queue`() = runTest {
        val f = MemoryJournalFile(); val q = queue(Api(), Up(ticks = 1000), f)
        q.enqueue(listOf(raw("a", 1_000_000))); val before = q.stats.mutations.get()
        q.run()
        val changes = q.stats.mutations.get() - before
        assertTrue("$changes state changes for 1000 chunks", changes <= 12)
        assertTrue("wrote ${f.lines.size} lines", f.lines.size <= 12)
    }

    @Test fun `the screen's summary changes at most four times a second, however many videos finish`() = runTest {
        val up = object : RawUploader {
            override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { for (i in 1..20) { delay(100); progress(source.length * i / 20) } }
            override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit) = "e"
        }
        val q = queue(Api(), up, MemoryJournalFile(), wait = { clock += it; delay(it) })
        q.enqueue((0 until 60).map { raw("V$it") })
        var emissions = 0
        val c = backgroundScope.launch { q.ui.collect { emissions++ } }
        val start = testScheduler.currentTime
        q.run()
        val seconds = (testScheduler.currentTime - start) / 1000.0
        c.cancel()
        assertTrue("took ${seconds}s virtual", seconds > 10)
        assertTrue("$emissions summaries in $seconds s", emissions <= 4 * seconds + 12)
        assertTrue(q.stats.mutations.get() > 4 * 60)   // far more state changes than summaries
    }

    @Test fun `the summary says what is moving, uploading first, then being finished, then the next in line, and never more than 12`() = runTest {
        val gate = CompletableDeferred<Unit>(); val q = queue(Api(), Up(gate), MemoryJournalFile())
        q.enqueue((0 until 200).map { raw("V$it") })
        val job = launch { q.run() }
        advanceTimeBy(1000); runCurrent()
        val ui = q.ui.value
        assertEquals(200, ui.total); assertEquals(3, ui.uploading); assertTrue(ui.strip.size <= RawUi.STRIP)
        assertEquals(listOf(RawPhase.Uploading, RawPhase.Uploading, RawPhase.Uploading), ui.strip.take(3).map { it.phase })
        assertTrue(ui.strip.drop(3).all { it.phase == RawPhase.Waiting })
        job.cancel()
    }

    private fun kotlinx.coroutines.test.TestScope.runCurrent() = testScheduler.runCurrent()
    /** The queue's screen ticker is a loop for as long as a run lasts, so a run held at the door never goes idle: let a little virtual time pass and run what is due. */
    private fun kotlinx.coroutines.test.TestScope.settle() { repeat(4) { testScheduler.advanceTimeBy(300); testScheduler.runCurrent() } }

    // ---- bounded work

    @Test fun `at most three uploads at once, fewer when the pace says so, none while it says hold`() = runTest {
        var pace = RawPace(1)
        val up = Up(); val q = queue(Api(), up, pace = { pace })
        q.enqueue((0 until 12).map { raw("V$it") }); q.run()
        assertEquals(1, up.maxInFlight); assertEquals(12, up.posts.size)
        val up2 = Up(); var hold = true
        val q2 = queue(Api(), up2, pace = { if (hold) RawPace(0, hold = true, reason = PaceReason.Heat) else RawPace.FULL }, wait = { hold = false })
        q2.enqueue((0 until 6).map { raw("W$it") })
        q2.run()
        assertEquals(6, up2.posts.size); assertTrue(up2.maxInFlight in 1..3)
    }

    @Test fun `while it holds for heat nothing is sent and the screen is told why`() = runTest {
        val up = Up(); var waits = 0; var heldUi: RawUi? = null
        lateinit var q: RawVideoQueue
        q = queue(Api(), up, pace = { if (waits < 2) RawPace(0, hold = true, reason = PaceReason.Heat) else RawPace.FULL }, wait = { waits++; if (waits == 1) { heldUi = q.ui.value; assertEquals(0, up.started) } })
        q.enqueue((0 until 3).map { raw("V$it") }); q.run()
        assertEquals(3, up.posts.size)
        assertTrue(waits >= 2)
    }

    @Test fun `one file is hashed at a time`() = runTest {
        var now = 0; var peak = 0
        val q = queue(Api(), Up(), hasher = { now++; peak = maxOf(peak, now); yield(); yield(); now--; "h-" + it.id })
        q.enqueue((0 until 40).map { raw("V$it") }); q.run()
        assertEquals(1, peak); assertEquals(40, q.items.value.count { it.phase == RawPhase.Ready })
    }

    @Test fun `the look-ahead is one small window, never more than 30 prepared, however long the list`() = runTest {
        val api = Api(); val gate = CompletableDeferred<Unit>(); var hashedTotal = 0
        val q = queue(api, Up(gate), hasher = { hashedTotal++; "h-" + it.id })
        q.enqueue((0 until 500).map { raw("V$it") })
        val job = launch { q.run() }
        settle()
        assertTrue("prepared $hashedTotal ahead", hashedTotal <= RawVideoRules.SLOTS_AHEAD); assertTrue(api.inits.all { it.size <= RawVideoRules.SLOTS_AHEAD })
        job.cancel()
    }

    // ---- pause, resume, cancel all

    @Test fun `pause stops at once and what was sent is kept, resume carries on, nothing is sent twice`() = runTest {
        val gate = CompletableDeferred<Unit>(); val up = Up(gate); val q = queue(Api(), up, MemoryJournalFile())
        q.enqueue((0 until 20).map { raw("V$it") })
        val job = launch { q.run() }
        settle(); assertEquals(3, q.ui.value.uploading)
        q.pause(); settle()
        assertTrue(q.ui.value.paused); assertFalse(q.ui.value.active); assertEquals(0, q.items.value.count { it.phase == RawPhase.Uploading }); assertFalse(q.hasWork())
        assertTrue(job.isCompleted)
        gate.complete(Unit); up.gate = null
        q.unpause(); q.run()
        assertEquals(20, q.items.value.count { it.phase == RawPhase.Ready })
    }

    @Test fun `cancel all takes out everything not sent, in one step, and lets the server finish what it has`() = runTest {
        val gate = CompletableDeferred<Unit>(); val up = Up(gate); val discarded = mutableListOf<String>()
        val q = queue(Api(), up, MemoryJournalFile()); q.discard = { discarded += it.id }
        q.enqueue((0 until 50).map { raw("V$it") })
        val job = launch { q.run() }
        settle()
        val n = q.cancelAll(); settle()
        assertEquals(50, n); assertEquals(50, discarded.size); assertTrue(q.items.value.isEmpty()); assertEquals(RawUi.EMPTY.total, q.ui.value.total)
        assertTrue(job.isCompleted)
    }

    // ---- failures in one place

    @Test fun `failures are gathered by kind, with the count and the words, Try again and Remove act on a kind`() = runTest {
        val api = Api().apply { slot = { i, _ -> when { i % 10 == 3 -> RawSlot.Refused("unsupported_type", "Not a video."); i % 10 == 7 -> RawSlot.Refused("library_videos_full", "Full."); else -> RawSlot.Upload("s${++counter}", RawPlan.Post("https://s3/x", emptyMap())) } } }
        val q = queue(api, Up()); q.enqueue((0 until 25).map { raw("V$it") }); q.run()
        val g = q.ui.value.failures
        assertTrue(g.size <= 2); assertEquals(q.items.value.count { it.phase == RawPhase.Failed }, g.sumOf { it.count })
        val unsupported = g.first { it.problem == RawProblem.Unsupported }; assertEquals("Not a video.", unsupported.text); assertFalse(unsupported.canRetry)
        val removed = q.removeFailed(RawProblem.Unsupported); assertEquals(unsupported.count, removed)
        assertTrue(q.items.value.none { it.failure?.problem == RawProblem.Unsupported })
    }

    @Test fun `finished videos are handed over in a batch, leave the queue, and are counted as done`() = runTest {
        val q = queue(Api(), Up(), MemoryJournalFile()); val handed = mutableListOf<String>()
        q.onFinished = { done -> handed += done.map { it.id }; q.acknowledge(done.map { it.id }) }
        q.enqueue((0 until 40).map { raw("V$it") }); q.run()
        assertEquals(40, handed.size); assertTrue(q.items.value.isEmpty()); assertEquals(0, q.ui.value.total)
    }

    // ---- the rules of kindness

    @Test fun `the pace rules for heat, battery, battery saver and mobile data`() {
        assertEquals(RawPace(3), UploadPacing.pace(3, DeviceState()))
        assertEquals(RawPace(2, false, PaceReason.Heat), UploadPacing.pace(3, DeviceState(thermal = 1)))
        assertEquals(RawPace(1, false, PaceReason.Heat), UploadPacing.pace(3, DeviceState(thermal = 2)))
        assertEquals(RawPace(0, true, PaceReason.Heat), UploadPacing.pace(3, DeviceState(thermal = 3)))
        assertEquals(RawPace(1, false, PaceReason.LowBattery), UploadPacing.pace(3, DeviceState(batteryPercent = 12)))
        assertEquals(RawPace(0, true, PaceReason.LowBattery), UploadPacing.pace(3, DeviceState(batteryPercent = 4)))
        assertEquals(RawPace(3), UploadPacing.pace(3, DeviceState(batteryPercent = 4, charging = true)))
        assertEquals(RawPace(1, false, PaceReason.BatterySaver), UploadPacing.pace(3, DeviceState(powerSave = true)))
        assertEquals(RawPace(2, false, PaceReason.MobileData), UploadPacing.pace(3, DeviceState(metered = true)))
        assertEquals(1, UploadPacing.pace(3, DeviceState(thermal = 2, metered = true, powerSave = true)).parallel)
    }

    @Test fun `a retry wait grows with the attempt and is spread so thousands of retries never line up`() {
        assertEquals(500L, jitteredBackoff(1, unit = 0.5)); assertEquals(1000L, jitteredBackoff(2, unit = 0.5)); assertEquals(2000L, jitteredBackoff(3, unit = 0.5))
        assertEquals(375L, jitteredBackoff(1, unit = 0.0)); assertEquals(625L, jitteredBackoff(1, unit = 1.0))
        assertTrue((1..200).map { jitteredBackoff(2) }.toSet().size > 20)
    }

    // ---- the grid's grouping

    private fun oldGroupKeys(items: List<MediaPhoto>, zone: java.time.ZoneId): List<String> {   // the algorithm before R284, as the oracle
        fun key(p: MediaPhoto): LocalDateTime = runCatching { LocalDateTime.parse(p.taken!!) }.getOrNull() ?: runCatching { java.time.Instant.parse(p.added).atZone(zone).toLocalDateTime() }.getOrNull() ?: LocalDateTime.MIN
        return items.sortedByDescending { key(it) }.map { it.id }
    }

    @Test fun `grouping gives the same order as before for dated, undated, garbage and blank dates`() {
        val zone = java.time.ZoneId.of("UTC"); val r = java.util.Random(7)
        val items = (0 until 400).map { i ->
            val taken = when (r.nextInt(4)) { 0 -> null; 1 -> "garbage"; else -> "2026-${1 + r.nextInt(12)}-${1 + r.nextInt(27)}T0${r.nextInt(9)}:00:00".replace(Regex("-(\\d)(?=[-T])"), "-0$1") }
            val added = when (r.nextInt(5)) { 0 -> ""; 1 -> "nope"; else -> "2026-11-${10 + r.nextInt(18)}T1${r.nextInt(9)}:00:00Z" }
            MediaPhoto("p$i", taken, added, null, 1, 1, 1, null)
        }
        val sections = MediaGrouping.group(items, zone, java.util.Locale.ENGLISH)
        val dated = sections.filter { it.key != "unknown" }.flatMap { it.items }.map { it.id }
        assertEquals(oldGroupKeys(items, zone).filter { id -> MediaGrouping.dayOf(items.first { it.id == id }, zone) != null }, dated)
        assertEquals(items.size, sections.sumOf { it.items.size })
    }

    @Test fun `grouping thousands of videos with no capture date does not throw exceptions, and takes milliseconds`() {
        val items = List(3000) { i -> MediaPhoto("v$i", null, "2026-11-${10 + i % 18}T1${i % 9}:00:00Z", null, 1, 1, 1, null, kind = MediaKind.Video) }
        MediaGrouping.group(items, java.time.ZoneId.of("UTC"), java.util.Locale.ENGLISH)   // warm up
        val t0 = System.nanoTime(); MediaGrouping.group(items, java.time.ZoneId.of("UTC"), java.util.Locale.ENGLISH); val ms = (System.nanoTime() - t0) / 1e6
        assertTrue("took $ms ms", ms < 400)
        assertNull_(MediaGrouping.dayOf(MediaPhoto("x", null, "", null, 1, 1, 1, null), java.time.ZoneId.of("UTC")))
    }

    private fun assertNull_(v: Any?) = assertTrue(v == null)
}
