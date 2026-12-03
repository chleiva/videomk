package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.yield
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.io.File
import java.io.InputStream
import java.util.concurrent.atomic.AtomicInteger

private const val MB = 1024L * 1024

/**
 * R435 (docs/UPLOAD_OPTIMISE_R435.md): the glue of the upload optimiser, over ports (no phone, no encoder, no network). Pinned: the decision marks a video "preparing" BEFORE the queue sees it (nothing is hashed or
 * sent first); the copy replaces the original only after the checks (smaller, same length, sound kept, same picture size) and a header fix; ANY problem sends the original exactly as before; cancel stops and deletes;
 * one copy at a time; the capture time, place and rotation travel from the ORIGINAL; a My media upload is never touched; a restart sends the original of a copy that was not finished.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class UploadPrepTest {
    @Before fun setUp() { Txt.provider = JvmStringProvider() }

    private lateinit var dir: File
    @Before fun dir() { dir = File.createTempFile("optdir", "").also { it.delete(); it.mkdirs() } }
    @After fun clean() { dir.deleteRecursively() }

    // ---- fakes
    private class Api : MediaApi {
        val inits = mutableListOf<RawInit>()
        var n = 0
        override suspend fun rawInit(items: List<RawInit>): List<RawSlot> { inits += items; return items.map { r -> val id = "s${++n}"; RawSlot.Upload(id, RawPlan.Multipart(64 * MB, (1..((r.sizeBytes + 64 * MB - 1) / (64 * MB)).toInt().coerceAtLeast(1)).map { p -> RawPartLink(p, "https://s3/$id/p$p", if (p * 64 * MB <= r.sizeBytes) 64 * MB else r.sizeBytes - (p - 1) * 64 * MB) })) } }
        override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll = RawPoll(id, RawStatus.Processing)
        override suspend fun rawPoll(ids: List<String>): List<RawPoll> = ids.map { RawPoll(it, RawStatus.Ready, MediaPhoto(it, null, "2026-11-30T10:00:00Z", null, 1920, 1080, 5_000_000, "https://t/$it", kind = MediaKind.Video, duration = 60.0, original = true, transient = true)) }
        override suspend fun delete(ids: List<String>): DeleteResult = DeleteResult(ids.size, 0)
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

    private class Up : RawUploader {
        val parts = mutableListOf<Pair<String, Long>>()
        override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { yield() }
        override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String { yield(); progress(length); parts += url to length; return "e-" + url.substringAfterLast('/') }
    }

    private class Enc(val copyBytes: Long, val clock: () -> Unit = {}, val outcome: EncodeOutcome? = null) : OptimiseEncoder {
        val running = AtomicInteger(); val maxRunning = AtomicInteger(); val calls = mutableListOf<Pair<String, OptimisePlan>>()
        var gate: CompletableDeferred<Unit>? = null
        override suspend fun encode(src: String, plan: OptimisePlan, dst: File, progress: (Int) -> Unit, giveUp: (Long, Int) -> Boolean): EncodeOutcome {
            calls += src to plan
            maxRunning.set(maxOf(maxRunning.get(), running.incrementAndGet()))
            try {
                progress(30); gate?.await(); progress(100)
                clock()
                if (outcome != null) return outcome
                dst.writeBytes(ByteArray(0)); java.io.RandomAccessFile(dst, "rw").use { it.setLength(copyBytes) }
                return EncodeOutcome.Done(20_000)
            } finally { running.decrementAndGet() }
        }
    }

    private class Media(val orig: MediaCheck = MediaCheck(60_000, true, 1080, 1920), val copy: MediaCheck? = MediaCheck(60_000, true, 1080, 1920), var facts: OptimiseFacts? = OptimiseFacts(2160, 3840, 30.0, 60.0, 400 * MB), val created: Long? = 1_795_000_000L) : OptimiseMedia {
        val createdAsked = mutableListOf<String>()
        override suspend fun facts(src: String, sizeBytes: Long, durationMs: Long?) = facts
        override suspend fun check(path: String): MediaCheck? = if (path.startsWith("content://")) orig else copy
        override suspend fun createdUnix(src: String): Long? { createdAsked += src; return created }
    }

    private var clock = 5_000L
    private val caps = UploadOptimiseCaps(available = true)
    private var quality = UploadQuality.Optimised
    private var capsNow = caps
    private var learned: Double? = null
    private val learnedNow = mutableListOf<Double>()
    private val events = mutableListOf<String>()
    private var settledN = 0

    private val api = Api(); private val up = Up()
    private fun queue(storage: QueueStorage = MemoryQueueStorage(), a: Api = api, u: Up = up, sources: RawSources = RawSources { item -> object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = java.io.ByteArrayInputStream(ByteArray(0)) } },
                      hasher: suspend (RawItem) -> String? = { null }, filmed: suspend (RawItem) -> VideoWhen? = { null }) =
        RawVideoQueue(a, storage, sources, u, hasher = hasher, filmed = filmed, wait = { clock += it }, now = { clock }, tries = 3, backoffMillis = { 0 }, keepDone = true)

    private fun item(id: String = "v1", size: Long = 400 * MB) = RawItem(id, "content://v/$id", size, "video/mp4", durationMs = 60_000, transient = true, hasAudio = true,
        taken = "2026-11-18T13:06:40", src = "gallery", tz = "+02:00", lat = 41.9, lon = 12.49, whenChecked = true)

    private fun TestScopeAlias.prep(q: RawVideoQueue, enc: OptimiseEncoder, media: OptimiseMedia, patch: (File, Long?) -> Unit = { f, t -> events += "patch ${f.name} $t" }, strip: (File) -> Unit = { f -> events += "strip ${f.name}" }) =
        UploadPrep(q, this, dir, enc, media, caps = { capsNow }, quality = { quality }, resolution = { "1080p" }, env = { _, _ -> OptimiseEnv(hevc = true, avc = true) }, learned = { learned }, learn = { learnedNow += it; learned = it },
            now = { clock }, log = {}, patchCreation = patch, stripLocation = strip, settled = { settledN++ })

    // ---- the copy replaces the original: marked first, sent as the copy, with the support note

    @Test fun `a video that gets a copy is preparing before the queue sees it, no slot, nothing hashed, nothing sent, and its progress is the copy's share`() = runTest {
        val q = queue(hasher = { events += "hash"; "h" }); val enc = Enc(60 * MB).also { it.gate = CompletableDeferred() }
        val p = prep(q, enc, Media())
        val marked = p.mark(listOf(item()))
        val m = marked.single()
        assertTrue(m.prep); assertEquals("content://v/v1", m.origUri); assertEquals("1080p-hevc", m.opt?.profile); assertEquals(400 * MB, m.opt?.origBytes); assertEquals(1080, m.opt?.w); assertEquals(1920, m.opt?.h)
        q.enqueue(marked); p.launch(marked)
        q.run()
        assertTrue("no slot was asked for while the copy is made", api.inits.isEmpty()); assertFalse(events.contains("hash")); assertTrue(up.parts.isEmpty())
        advanceUntilIdle()
        assertEquals("the copy is half made", 30, q.items.value.single().prepPercent)
        assertTrue(q.items.value.single().percent in 1..49)
        enc.gate!!.complete(Unit); advanceUntilIdle(); q.run()
        val x = q.items.value.single()
        assertFalse(x.prep); assertEquals(60 * MB, x.size); assertTrue(x.uri.startsWith("file://") && x.uri.endsWith("v1.mp4")); assertEquals("content://v/v1", x.origUri)
    }

    @Test fun `the slot asks for the COPY's size, says it is a copy of the original's size, and the copy goes up in parts`() = runTest {
        val q = queue(); val p = prep(q, Enc(130 * MB), Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle(); q.run()
        val init = api.inits.single()
        assertEquals(130 * MB, init.sizeBytes); assertTrue(init.transient); assertEquals(400 * MB, init.optimised?.origBytes); assertEquals("1080p-hevc", init.optimised?.profile)
        val json = init.toJson().toString()
        assertTrue(json, json.contains(""""optimised":{"orig_bytes":419430400,"profile":"1080p-hevc","w":1080,"h":1920}"""))
        assertEquals("the queue was told to run again when the copy was ready", 1, settledN)
        assertEquals("130 MB in 64 MiB parts", 3, up.parts.size); assertEquals(130 * MB, up.parts.sumOf { it.second })
    }

    @Test fun `the capture time, place and zone travel from the original untouched, and the copy gets the original's creation time and no location before it is sent`() = runTest {
        val q = queue(); val p = prep(q, Enc(60 * MB), Media(created = 1_795_000_000L))
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        val x = q.items.value.single()
        assertEquals("2026-11-18T13:06:40", x.taken); assertEquals("gallery", x.src); assertEquals("+02:00", x.tz); assertEquals(41.9, x.lat!!, 0.0); assertEquals(12.49, x.lon!!, 0.0)
        assertEquals(listOf("patch v1.mp4 1795000000", "strip v1.mp4"), events)
        q.run()
        val init = api.inits.single()
        assertEquals("2026-11-18T13:06:40", init.taken); assertEquals(41.9, init.lat!!, 0.0); assertEquals(12.49, init.lon!!, 0.0); assertEquals("+02:00", init.tz)
    }

    @Test fun `the header is fixed BEFORE the copy is handed to the queue, so no byte is sent with a wrong time`() = runTest {
        val q = queue(); val p = prep(q, Enc(60 * MB), Media(), patch = { _, _ -> events += "patch:prep=${q.items.value.single().prep}" }, strip = { events += "strip:prep=${q.items.value.single().prep}" })
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        assertEquals(listOf("patch:prep=true", "strip:prep=true"), events)
    }

    @Test fun `a video with no creation time gets none (null), never now`() = runTest {
        val q = queue(); val p = prep(q, Enc(60 * MB), Media(created = null))
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        assertEquals("patch v1.mp4 null", events.first())
    }

    // ---- any problem sends the original, exactly as before

    private fun assertOriginalSent(q: RawVideoQueue) {
        val x = q.items.value.single()
        assertFalse(x.prep); assertNull(x.opt); assertNull(x.origUri); assertEquals("content://v/v1", x.uri); assertEquals(400 * MB, x.size)
        assertTrue("the copy file is gone", dir.listFiles().orEmpty().isEmpty())
    }

    private suspend fun run1(q: RawVideoQueue) { q.run(); }

    @Test fun `an encoder that fails sends the original and says nothing about a copy`() = runTest {
        val q = queue(); val p = prep(q, Enc(60 * MB, outcome = EncodeOutcome.Failed("transformer ERROR_CODE_ENCODING_FAILED")), Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle(); q.run()
        assertOriginalSent(q); assertEquals("and when the original goes", 1, settledN)
        assertEquals(400 * MB, api.inits.single().sizeBytes); assertNull(api.inits.single().optimised); assertFalse(api.inits.single().toJson().toString().contains("optimised"))
    }

    @Test fun `an encoder that throws sends the original`() = runTest {
        val bad = object : OptimiseEncoder { override suspend fun encode(src: String, plan: OptimisePlan, dst: File, progress: (Int) -> Unit, giveUp: (Long, Int) -> Boolean): EncodeOutcome { dst.writeBytes(ByteArray(10)); throw IllegalStateException("codec died") } }
        val q = queue(); val p = prep(q, bad, Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle(); q.run()
        assertOriginalSent(q); assertEquals(400 * MB, api.inits.single().sizeBytes)
    }

    @Test fun `a copy that is not clearly smaller, has another length, lost its sound or another picture size is thrown away`() = runTest {
        val cases = mapOf(
            "not smaller (95 percent)" to (Enc(380 * MB) to Media()),
            "shorter by 5 seconds" to (Enc(60 * MB) to Media(copy = MediaCheck(55_000, true, 1080, 1920))),
            "no sound any more" to (Enc(60 * MB) to Media(copy = MediaCheck(60_000, false, 1080, 1920))),
            "another picture size" to (Enc(60 * MB) to Media(copy = MediaCheck(60_000, true, 1920, 1080))),
            "unreadable" to (Enc(60 * MB) to Media(copy = null)),
        )
        for ((name, pair) in cases) {
            api.inits.clear(); dir.listFiles()?.forEach { it.delete() }
            val q = queue(); val p = prep(q, pair.first, pair.second)
            val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle(); q.run()
            assertOriginalSent(q); assertEquals(name, 400 * MB, api.inits.single().sizeBytes); assertNull(name, api.inits.single().optimised)
        }
    }

    @Test fun `the guard accepts a good copy and the tolerances are one second or two percent of the length, two pixels`() {
        val plan = OptimisePlan("1080p-hevc", "hevc", 1080, 1920, 30.0, 10_000_000, 1, 1.0, 2.0)
        val o = MediaCheck(60_000, true, 1080, 1920)
        assertTrue(OptimiseGuard.accept(o, 400 * MB, MediaCheck(60_900, true, 1080, 1920), 100 * MB, plan))
        assertFalse(OptimiseGuard.accept(o, 400 * MB, MediaCheck(61_300, true, 1080, 1920), 100 * MB, plan))
        assertTrue(OptimiseGuard.accept(o, 400 * MB, MediaCheck(60_000, true, 1082, 1918), 100 * MB, plan))
        assertFalse(OptimiseGuard.accept(o, 400 * MB, MediaCheck(60_000, true, 1084, 1920), 100 * MB, plan))
        assertTrue("an original with no sound needs none", OptimiseGuard.accept(o.copy(hasAudio = false), 400 * MB, MediaCheck(60_000, false, 1080, 1920), 100 * MB, plan))
        assertFalse(OptimiseGuard.accept(o, 400 * MB, MediaCheck(60_000, true, 1080, 1920), 0, plan))
    }

    @Test fun `cancelling a video whose copy is being made stops the work, deletes the file and takes the video out`() = runTest {
        val enc = Enc(60 * MB).also { it.gate = CompletableDeferred() }
        val q = queue(); val p = prep(q, enc, Media())
        q.discard = { p.cancel(it.id) }
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        File(dir, "v1.mp4").writeBytes(ByteArray(10))   // the encoder had started writing
        q.remove("v1"); advanceUntilIdle()
        assertTrue(q.items.value.isEmpty()); assertFalse(File(dir, "v1.mp4").exists()); assertEquals(0, enc.running.get()); assertTrue(api.inits.isEmpty())
    }

    @Test fun `a copy is made one at a time while the next video waits its turn`() = runTest {
        val enc = Enc(60 * MB).also { it.gate = CompletableDeferred() }
        val q = queue(); val p = prep(q, enc, Media())
        val marked = p.mark(listOf(item("v1"), item("v2"), item("v3"))); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        assertEquals(1, enc.running.get())
        enc.gate!!.complete(Unit); advanceUntilIdle()
        assertEquals(1, enc.maxRunning.get()); assertEquals(3, enc.calls.size); assertTrue(q.items.value.none { it.prep })
    }

    @Test fun `the phone learns its own speed from a finished copy`() = runTest {
        val q = queue(); val p = prep(q, Enc(60 * MB, clock = { clock += 20_000 }), Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        assertEquals(listOf(3.0), learnedNow)   // 60 s of video in 20 s of work
    }

    // ---- when no copy is made, nothing changes at all

    @Test fun `the person's choice Original, the knob off, HDR, unknown facts and no encoder leave the item exactly as it was`() = runTest {
        val q = queue(); val base = item()
        quality = UploadQuality.Original
        assertEquals(listOf(base), prep(q, Enc(1), Media()).mark(listOf(base)))
        quality = UploadQuality.Optimised; capsNow = UploadOptimiseCaps.NONE
        assertEquals(listOf(base), prep(q, Enc(1), Media()).mark(listOf(base)))
        capsNow = caps
        assertEquals(listOf(base), prep(q, Enc(1), Media(facts = OptimiseFacts(3840, 2160, 30.0, 60.0, 400 * MB, hdr = true))).mark(listOf(base)))
        assertEquals(listOf(base), prep(q, Enc(1), Media(facts = null)).mark(listOf(base)))
        val noEnc = UploadPrep(q, this, dir, Enc(1), Media(), caps = { caps }, quality = { quality }, resolution = { "1080p" }, env = { _, _ -> OptimiseEnv(hevc = false, avc = false) }, log = {})
        assertEquals(listOf(base), noEnc.mark(listOf(base)))
        val tiny = base.copy(size = 5 * MB)
        assertEquals(listOf(tiny), prep(q, Enc(1), Media(facts = OptimiseFacts(3840, 2160, 30.0, 8.0, 5 * MB))).mark(listOf(tiny)))
        val boom = object : OptimiseMedia { override suspend fun facts(src: String, sizeBytes: Long, durationMs: Long?): OptimiseFacts? = throw RuntimeException("x"); override suspend fun check(path: String) = null; override suspend fun createdUnix(src: String) = null }
        assertEquals(listOf(base), prep(q, Enc(1), boom).mark(listOf(base)))
    }

    @Test fun `with the choice Original nothing is encoded and the slot is for the original`() = runTest {
        quality = UploadQuality.Original
        val enc = Enc(60 * MB); val q = queue(); val p = prep(q, enc, Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle(); q.run()
        assertTrue(enc.calls.isEmpty()); assertEquals(400 * MB, api.inits.single().sizeBytes); assertNull(api.inits.single().optimised)
    }

    @Test fun `a My media upload is never a copy, the slot of a library video never carries the note, even on an item that has one`() {
        val meta = OptimiseMeta(400 * MB, "1080p-hevc", 1080, 1920)
        assertFalse(RawInit(100, "video/mp4", transient = false, optimised = meta).toJson().toString().contains("optimised"))
        assertFalse(RawItem("x", "content://v", 100, "video/mp4", transient = false, opt = meta).toInit().toJson().toString().contains("optimised"))
        assertEquals("""{"size_bytes":100,"content_type":"video/mp4"}""", RawInit(100, "video/mp4").toJson().toString())
    }

    // ---- restart, and a copy that has gone

    @Test fun `a copy that was not finished is not saved, after a restart the original is sent`() = runTest {
        val storage = MemoryQueueStorage()
        val q = queue(storage); val enc = Enc(60 * MB).also { it.gate = CompletableDeferred() }; val p = prep(q, enc, Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle(); q.flush()
        val again = queue(storage)
        val x = again.items.value.single()
        assertFalse(x.prep); assertNull(x.opt); assertNull(x.origUri); assertEquals("content://v/v1", x.uri); assertEquals(400 * MB, x.size)
        p.cancel("v1"); advanceUntilIdle()   // (the copy of this test never finishes: end its work)
    }

    @Test fun `a finished copy is saved with what it was and comes back after a restart`() = runTest {
        val storage = MemoryQueueStorage()
        val q = queue(storage); val p = prep(q, Enc(60 * MB), Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle(); q.flush()
        val x = queue(storage).items.value.single()
        assertEquals(60 * MB, x.size); assertTrue(x.uri.startsWith("file://")); assertEquals("content://v/v1", x.origUri); assertEquals("1080p-hevc", x.opt?.profile); assertEquals(400 * MB, x.opt?.origBytes)
        assertEquals("2026-11-18T13:06:40", x.taken); assertEquals(41.9, x.lat!!, 0.0)
    }

    @Test fun `if the system clears the copy, the original is sent from the start as a new slot`() = runTest {
        var gone = true
        val sources = RawSources { item -> object : RawSource { override val length = item.size; override fun open(offset: Long): InputStream = if (item.uri.startsWith("file://") && gone) throw RawSourceGone() else java.io.ByteArrayInputStream(ByteArray(0)) } }
        val q = queue(sources = sources, hasher = { it2 -> if (it2.uri.startsWith("file://")) throw RawSourceGone() else "h-orig" })
        val p = prep(q, Enc(60 * MB), Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        q.run(); q.run()
        val x = q.items.value.single()
        assertNull(x.opt); assertEquals("content://v/v1", x.uri); assertEquals(400 * MB, x.size); assertNotNull(x.serverId)
        assertEquals(400 * MB, api.inits.last().sizeBytes); assertNull(api.inits.last().optimised)
        assertTrue("never failed as 'file gone'", x.failure == null && x.phase != RawPhase.Failed)
    }

    @Test fun `an item the queue refuses at once (too big) is left as it is and not encoded`() = runTest {
        val q = queue().also { it.maxBytes = 100 * MB }; val enc = Enc(60 * MB); val p = prep(q, enc, Media())
        val marked = p.mark(listOf(item())); q.enqueue(marked); p.launch(marked); advanceUntilIdle()
        assertTrue(enc.calls.isEmpty()); assertFalse(q.items.value.single().prep); assertEquals(RawPhase.Failed, q.items.value.single().phase)
    }

    @Test fun `the tile state is Preparing while the copy is made, then the upload share`() {
        val prepping = item().copy(prep = true, prepPercent = 50, opt = OptimiseMeta(400 * MB, "1080p-hevc", 1080, 1920, share = 40))
        assertEquals(20, prepping.percent)
        val sending = prepping.copy(prep = false, prepPercent = 100, size = 100 * MB, sent = 50 * MB)
        assertEquals(70, sending.percent)
        assertEquals(WaitState.Busy(20, 400 * MB), WaitMapping.ofRaw(prepping))
        assertEquals(10, item().copy(sent = 40 * MB).percent)   // a video that is not a copy: the bytes sent, as always
    }
}

private typealias TestScopeAlias = kotlinx.coroutines.test.TestScope
