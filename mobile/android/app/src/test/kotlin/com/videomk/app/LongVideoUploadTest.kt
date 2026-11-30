package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

/** R228 slice C: the long-video upload (slot, parts, ETags, fresh links, Wi-Fi hold, resume) with a fake storage and a fake API: no network, no spend. */
class LongVideoUploadTest {
    private val api = FakeLvApi()
    private val storage = FakeStorage()
    private var clock = 1_000_000L
    private var metered = false
    private var size = 25L
    private val speed = MemorySpeedStore()
    private fun uploader() = LvUploader({ api }, storage, { FakeSource(size) }, speed, now = { clock }, wait = {}, metered = { metered })

    /** Runs one upload, keeping what the runner would save (the saved video) so a second run can resume. */
    private class Run(val saved: MutableList<LvQueuedVideo> = mutableListOf(), val progress: MutableList<Long> = mutableListOf())

    private fun upload(from: LvQueuedVideo, wifi: Boolean = false, r: Run = Run()): Pair<LvUploadOutcome, Run> {
        val out = runBlocking { uploader().upload(wifi, from, { r.saved += it }, { r.progress += it }) }
        return out to r
    }

    @Test fun `the slot is multipart, parts go in order with the slot's own size, the ETags are kept and complete lists them all`() {
        val (out, r) = upload(lvVideo("a"))
        assertEquals(LvUploadOutcome.Done("up1.mp4"), out)
        assertEquals(Triple(25L, "video/mp4", true), api.slots.single())
        assertEquals("parts of the slot's size, the last one shorter", listOf(0L to 10L, 10L to 10L, 20L to 5L), storage.puts.map { it.second to it.third })
        assertEquals(listOf(listOf(1, 2, 3)), api.partCalls)
        assertEquals(listOf(1 to "etag-1", 2 to "etag-2", 3 to "etag-3"), api.completes.single().map { it.partNumber to it.etag })
        val last = r.saved.last(); assertEquals(mapOf(1 to "etag-1", 2 to "etag-2", 3 to "etag-3"), last.etags); assertEquals("up1.mp4", last.slotId); assertEquals(25L, last.sent)
        assertTrue(r.progress.isNotEmpty() && r.progress.last() == 25L)
    }

    @Test fun `links are asked for in batches of at most 50 part numbers`() {
        size = 120; api.partSize = 1
        val (out, _) = upload(lvVideo("a", size = 120))
        assertTrue(out is LvUploadOutcome.Done)
        assertEquals(listOf(50, 50, 20), api.partCalls.map { it.size }); assertEquals((1..50).toList(), api.partCalls[0]); assertEquals((101..120).toList(), api.partCalls[2])
        assertEquals(120, storage.puts.size)
    }

    @Test fun `64 MiB parts above 2 GiB come from the slot, never from here`() {
        size = 3L * 64 * 1024 * 1024 + 5; api.partSize = 64L * 1024 * 1024
        val (out, _) = upload(lvVideo("a", size = size))
        assertTrue(out is LvUploadOutcome.Done)
        assertEquals(listOf(0L, 64L * 1024 * 1024, 128L * 1024 * 1024, 192L * 1024 * 1024), storage.puts.map { it.second }); assertEquals(5L, storage.puts.last().third)
    }

    @Test fun `a kill in the middle resumes from the last part that arrived, with a fresh link and no second slot`() {
        // the phone dies after two parts
        storage.onPut = { n -> if (n == 2) throw CancellationException("killed") }
        val r = Run()
        try { upload(lvVideo("a"), r = r); fail("the run was killed") } catch (e: CancellationException) { /* the process died here */ }
        val kept = r.saved.last()
        assertEquals("only part 1 was saved before the kill", mapOf(1 to "etag-1"), kept.etags)
        // restart: the saved video goes back in
        storage.onPut = {}; storage.puts.clear(); api.partCalls.clear(); api.log.clear()
        val (out, _) = upload(kept)
        assertEquals(LvUploadOutcome.Done("up1.mp4"), out)
        assertEquals("parts 2 and 3 only", listOf(10L, 20L), storage.puts.map { it.second })
        assertEquals("fresh links for what is left", listOf(listOf(2, 3)), api.partCalls)
        assertEquals("no second slot", 1, api.slots.size); assertFalse("slot" in api.log)
        assertEquals(listOf(1, 2, 3), api.completes.last().map { it.partNumber })
    }

    @Test fun `a link older than 100 minutes is asked for again before the next part is sent`() {
        storage.onPut = { n -> if (n == 1) clock += 101 * 60_000L }
        val (out, _) = upload(lvVideo("a"))
        assertTrue(out is LvUploadOutcome.Done)
        assertEquals("the first batch, then fresh links for the rest", listOf(listOf(1, 2, 3), listOf(2, 3)), api.partCalls)
        assertEquals(3, storage.puts.size)
    }

    @Test fun `a refused link gets a fresh one (same slot, what arrived is kept) and a link that is always refused ends in a server failure`() {
        var refuse = 1
        storage.failWith = { _ -> if (refuse-- > 0) RawUploadRefused() else null }
        val (out, r) = upload(lvVideo("a"))
        assertTrue(out is LvUploadOutcome.Done); assertEquals(2, api.partCalls.size); assertEquals(1, api.slots.size); assertTrue(r.saved.any { it.reslots == 1 })
        storage.failWith = { _ -> RawUploadRefused() }; storage.puts.clear()
        val (bad, _) = upload(lvVideo("b"))
        assertEquals(LvUploadOutcome.Failed(LvError.Server()), bad)
    }

    @Test fun `a Wi-Fi-only upload stops between parts on mobile data and keeps what arrived`() {
        storage.onPut = { n -> if (n == 1) metered = true }
        val r = Run()
        val (out, _) = upload(lvVideo("a"), wifi = true, r = r)
        assertEquals(LvUploadOutcome.WaitingWifi, out); assertEquals(1, storage.puts.size); assertEquals(mapOf(1 to "etag-1"), r.saved.last().etags)
        // Wi-Fi is back: the same video continues
        metered = false; storage.onPut = {}
        val (done, _) = upload(r.saved.last(), wifi = true)
        assertTrue(done is LvUploadOutcome.Done); assertEquals(3, storage.puts.size)
        // a request that did not ask for Wi-Fi never waits
        metered = true; storage.puts.clear(); api.slotN = 5
        assertTrue(upload(lvVideo("c")).first is LvUploadOutcome.Done)
    }

    @Test fun `a lost connection is retried three times per part, then the failure class is network and what arrived is saved`() {
        var calls = 0
        storage.failWith = { _ -> if (calls++ < 100) ApiError.Network else null }
        val r = Run()
        val (out, _) = upload(lvVideo("a"), r = r)
        assertEquals(LvUploadOutcome.Failed(LvError.Network), out); assertEquals("3 tries on part 1", 3, calls); assertTrue(storage.puts.isEmpty())
        assertEquals("up1.mp4", r.saved.last().slotId)   // the slot is kept: the next run asks for links, not for a new slot
    }

    @Test fun `a file that is gone is reported, the slot answers a refusal as its own class`() {
        val gone = LvUploader({ api }, storage, { null }, speed, now = { clock }, wait = {})
        assertEquals(LvUploadOutcome.FileGone, runBlocking { gone.upload(false, lvVideo("a"), {}, {}) })
        api.slotFn = { throw LvException(LvError.TooBig("too big")) }
        assertEquals(LvUploadOutcome.Failed(LvError.TooBig("too big")), upload(lvVideo("a")).first)
    }

    @Test fun `complete answering bad_request starts the upload again, once more at most a few times`() {
        var bad = 1
        api.completeFn = { id, _ -> if (bad-- > 0) throw LvException(LvError.BadRequest("bad_request", "wrong part")) else LvUploaded(id, null, 7) }
        val r = Run()
        val (first, _) = upload(lvVideo("a"), r = r)
        assertEquals(LvUploadOutcome.Again, first)
        val reset = r.saved.last(); assertNull(reset.slotId); assertTrue(reset.etags.isEmpty()); assertEquals(1, reset.reslots)
        storage.puts.clear()
        assertTrue(upload(reset).first is LvUploadOutcome.Done); assertEquals("a new slot", 2, api.slots.size)
    }

    @Test fun `the measured speed of a big part feeds the moving average, a small one says nothing`() {
        size = 2L * 64 * 1024 * 1024; api.partSize = 64L * 1024 * 1024
        var t = 0L
        val u = LvUploader({ api }, object : RawUploader {
            override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) = Unit
            override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String { t += 8_000; return "e" }
        }, { FakeSource(size) }, speed, now = { t }, wait = {})
        runBlocking { u.upload(false, lvVideo("a", size = size), {}, {}) }
        val bps = speed.load()!!
        assertEquals(64.0 * 1024 * 1024 / 8.0, bps, 1.0)   // 8 s for 64 MiB
    }

    @Test fun `the slot takes only the types the contract lists`() {
        assertEquals("video/mp4", LvUploader.contentTypeOf("video/mp4", "a.mp4")); assertEquals("video/quicktime", LvUploader.contentTypeOf(null, "IMG_1.MOV"))
        assertEquals("video/x-matroska", LvUploader.contentTypeOf("application/octet-stream", "clip.mkv")); assertEquals("video/mp4", LvUploader.contentTypeOf("video/3gpp", "clip.3gp")); assertEquals("video/webm", LvUploader.contentTypeOf("video/webm; codecs=vp9", "x"))
    }
}
