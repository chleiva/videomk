package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.DraftPhoto
import com.videomk.app.core.FilePhotoJournal
import com.videomk.app.core.MobilePolicy
import com.videomk.app.core.PhotoMeta
import com.videomk.app.core.PhotoUp
import com.videomk.app.core.PhotoUploadQueue
import com.videomk.app.core.UploadGate
import com.videomk.app.core.UploadNet
import com.videomk.app.core.UploadRules
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

/**
 * R249 slice C3: photos go up when they are attached. The queue's rules without Android: the order attached, three at a time, files read one at a time (never held), three tries, a lost connection is no try,
 * the network rule (Wi-Fi hold, "Use mobile data"), Try again, removal cancels and deletes, the journal and a restart, and the handover to a Create. Deterministic, USD 0.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class PhotoUploadQueueTest {
    private val dir: File = Files.createTempDirectory("vmk-draft").toFile()
    private var now = 1_000_000_000L
    private var net = UploadNet(online = true, metered = false)
    private var policy = MobilePolicy.WaitForWifi
    private val gate = UploadGate({ net }, { policy })

    /** The file is always a few bytes; [declared] is the size the queue counts for the Wi-Fi rule (a test never holds 500 MB). */
    private fun photo(i: Int, declared: Long = 10): DraftPhoto {
        val f = File(dir, "p$i.jpg"); f.writeBytes(ByteArray(10) { i.toByte() })
        return DraftPhoto("p$i", f, declared, if (i == 1) PhotoMeta("2025-01-02T03:04:05", 48.86, 2.29) else null)
    }

    /** Every send waits for the test to finish it; it records what it was given, in the order the calls began. */
    private class Sender {
        val started = mutableListOf<Int>(); val gates = mutableMapOf<Int, CompletableDeferred<String>>()
        var running = 0; var peak = 0
        val send: suspend (ByteArray) -> String = { bytes ->
            val n = bytes.first().toInt(); started += n; running++; peak = maxOf(peak, running)
            try { CompletableDeferred<String>().also { gates[n] = it }.await() } finally { running-- }
        }
        fun finish(n: Int, id: String = "srv$n") { gates.getValue(n).complete(id) }
        fun fail(n: Int, e: Exception) { gates.getValue(n).completeExceptionally(e) }
    }

    private fun TestScope.queue(s: Sender, journal: FilePhotoJournal? = null, tries: Int = 3, onChange: (Map<String, PhotoUp>) -> Unit = {}) =
        PhotoUploadQueue(backgroundScope, s.send, gate, onChange, journal, { now + testScheduler.currentTime }, jitter = { 0.5 }, retryWait = { kotlinx.coroutines.delay(1_000L * it) }, offlineLookMillis = 20_000, tries = tries)

    @Test fun `photos go up in the order attached, three at a time, and a finished one lets the next begin`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        (1..7).forEach { q.add(photo(it)) }
        runCurrent()
        assertEquals(listOf(1, 2, 3), s.started)                               // three at a time, in the order attached
        assertEquals(PhotoUp.Uploading, q.states["p1"]); assertEquals(PhotoUp.Queued, q.states["p4"])
        s.finish(2); runCurrent()
        assertEquals(listOf(1, 2, 3, 4), s.started)                            // the next in line, not a later one
        s.finish(1); s.finish(3); s.finish(4); runCurrent()
        assertEquals(listOf(1, 2, 3, 4, 5, 6, 7), s.started)
        (5..7).forEach { s.finish(it) }; runCurrent()
        assertTrue(q.states.values.all { it is PhotoUp.Done }); assertEquals("srv5", (q.states["p5"] as PhotoUp.Done).serverId)
        assertTrue("never more than three at once", s.peak <= 3 && q.peakInFlight <= 3); assertTrue(q.idle)
    }

    @Test fun `a file is read only when its upload begins - a photo whose file is gone is didn't upload with no Try again`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        val gone = photo(1); (1..4).forEach { q.add(if (it == 1) gone else photo(it)) }
        runCurrent()
        // p4 waits its turn: its file is deleted before it is ever read
        File(dir, "p4.jpg").delete()
        (1..3).forEach { s.finish(it) }; runCurrent()
        assertEquals(PhotoUp.Failed(canRetry = false), q.states["p4"])
        assertEquals(listOf(1, 2, 3), s.started)
        q.retry("p4"); runCurrent(); assertEquals(PhotoUp.Failed(canRetry = false), q.states["p4"])   // nothing to send again
    }

    @Test fun `three quick tries, then the app waits on the ladder and tries again by itself, and an hour of failures in a row is didn't upload with Try again`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        q.add(photo(1)); q.add(photo(2)); runCurrent()
        s.finish(2)
        s.fail(1, ApiError.Invalid("storage refused")); runCurrent()
        assertEquals(PhotoUp.Queued, q.states["p1"]); advanceTimeBy(1_001); runCurrent()                 // try 2 after a short wait
        s.fail(1, ApiError.Invalid("again")); runCurrent(); advanceTimeBy(2_001); runCurrent()
        s.fail(1, ApiError.Invalid("third")); runCurrent()
        // R294: not "didn't upload": it waits 5 s (the first step of the ladder) and tries again by itself
        assertEquals(PhotoUp.Queued, q.states["p1"]); assertEquals(0, q.failedCount); assertEquals(3, s.started.count { it == 1 })
        advanceTimeBy(4_999); runCurrent(); assertEquals("not before the wait is over", 3, s.started.count { it == 1 })
        advanceTimeBy(2); runCurrent(); assertEquals(4, s.started.count { it == 1 })
        assertTrue(q.states["p2"] is PhotoUp.Done)
        // it keeps failing: the wait grows 15 s, 30 s, 1, 2, 5, 10 minutes, then 15 minutes; after an hour in a row the person is asked
        var guard = 0; val begun = testScheduler.currentTime
        while (q.states["p1"] !is PhotoUp.Failed && guard++ < 60) { s.fail(1, ApiError.Invalid("still")); runCurrent(); advanceTimeBy(900_001); runCurrent() }
        assertEquals(PhotoUp.Failed(canRetry = true), q.states["p1"]); assertEquals(1, q.failedCount)
        assertTrue("about an hour later (${testScheduler.currentTime - begun} ms)", testScheduler.currentTime - begun >= 2_000_000L)
        q.retry("p1"); runCurrent(); assertEquals(PhotoUp.Uploading, q.states["p1"]); s.finish(1); runCurrent()
        assertEquals(PhotoUp.Done("srv1"), q.states["p1"]); assertEquals(0, q.failedCount)
    }

    @Test fun `a photo that failed three times and then works never shows as failed, and Try now skips the wait`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        q.add(photo(1)); runCurrent()
        repeat(2) { s.fail(1, ApiError.Server); runCurrent(); advanceTimeBy(3_000); runCurrent() }
        s.fail(1, ApiError.Server); runCurrent()
        assertEquals(PhotoUp.Queued, q.states["p1"]); assertEquals(3, s.started.size)
        assertEquals(1, q.tryNow()); runCurrent()                                                           // no 5 s wait
        assertEquals(4, s.started.size); s.finish(1); runCurrent()
        assertEquals(PhotoUp.Done("srv1"), q.states["p1"]); assertEquals(0, q.failedCount); assertEquals(0, q.tryNow())
    }

    @Test fun `a lost connection is no try - the photo waits for the connection and goes on by itself when it is back`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s, tries = 2)
        q.add(photo(1)); runCurrent()
        s.fail(1, ApiError.Network); runCurrent()
        assertEquals(PhotoUp.Waiting(UploadRules.Hold.Offline), q.states["p1"])
        net = UploadNet(online = false, metered = false); gate.bump(); runCurrent()
        assertEquals(PhotoUp.Waiting(UploadRules.Hold.Offline), q.states["p1"]); assertEquals(1, s.started.size)   // held by the rule: not even tried
        repeat(5) { advanceTimeBy(60_000); runCurrent() }                                                      // minutes offline: still no failure
        assertEquals(PhotoUp.Waiting(UploadRules.Hold.Offline), q.states["p1"])
        net = UploadNet(online = true, metered = false); gate.bump(); runCurrent()
        assertEquals(2, s.started.size); s.finish(1); runCurrent()
        assertEquals(PhotoUp.Done("srv1"), q.states["p1"])
    }

    // ---- the network rule

    @Test fun `on mobile data a lot still to send waits for Wi-Fi, one tap sends it, a small batch just goes`() = runTest(StandardTestDispatcher()) {
        net = UploadNet(online = true, metered = true)
        val s = Sender(); val q = queue(s)
        gate.report(PhotoUploadQueue.PREPARING_KEY, 2 * PhotoUploadQueue.ESTIMATED_PHOTO_BYTES * 80)   // the composer counts photos still being prepared at an estimate: a big pick is held from its first photo
        q.add(photo(1, 60L * 1024 * 1024)); q.add(photo(2, 60L * 1024 * 1024)); runCurrent()
        assertTrue("120 MB on mobile data: nothing is sent", s.started.isEmpty())
        assertEquals(PhotoUp.Waiting(UploadRules.Hold.Wifi), q.states["p1"]); assertEquals(PhotoUp.Waiting(UploadRules.Hold.Wifi), q.states["p2"])
        assertEquals(UploadRules.Hold.Wifi, gate.hold())
        gate.useMobileData(); runCurrent()
        assertEquals("Use mobile data sends what is queued", listOf(1, 2), s.started)
        gate.report(PhotoUploadQueue.PREPARING_KEY, 0)
        s.finish(1); s.finish(2); runCurrent()
        assertFalse("it is forgotten once nothing is left to send", gate.mobileOk)
        // a second, big add holds again (nothing is remembered)
        q.add(photo(3, 120L * 1024 * 1024)); runCurrent()
        assertEquals(PhotoUp.Waiting(UploadRules.Hold.Wifi), q.states["p3"])
    }

    @Test fun `a small batch on mobile data goes at once, Wi-Fi never holds, and Always upload is the Settings choice`() = runTest(StandardTestDispatcher()) {
        net = UploadNet(online = true, metered = true)
        val s = Sender(); val q = queue(s)
        q.add(photo(1, 30L * 1024 * 1024)); runCurrent()
        assertEquals(listOf(1), s.started)                                                       // 30 MB: just goes
        net = UploadNet(online = true, metered = false)
        val s2 = Sender(); val q2 = queue(s2)
        q2.add(photo(2, 500L * 1024 * 1024)); runCurrent(); assertEquals(listOf(2), s2.started)   // Wi-Fi: size never holds
        net = UploadNet(online = true, metered = true); policy = MobilePolicy.Always
        val s3 = Sender(); val q3 = queue(s3)
        q3.add(photo(3, 500L * 1024 * 1024)); runCurrent(); assertEquals(listOf(3), s3.started)
        policy = MobilePolicy.WaitForWifi
    }

    @Test fun `Wi-Fi coming back lifts the hold by itself`() = runTest(StandardTestDispatcher()) {
        net = UploadNet(online = true, metered = true)
        val s = Sender(); val q = queue(s)
        q.add(photo(1, 200L * 1024 * 1024)); runCurrent(); assertTrue(s.started.isEmpty())
        net = UploadNet(online = true, metered = false); gate.bump(); runCurrent()
        assertEquals(listOf(1), s.started)
    }

    // ---- removal, handover, memory

    @Test fun `removing a photo cancels its upload and deletes its file`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        val p = photo(1); q.add(p); q.add(photo(2)); runCurrent()
        q.remove("p1"); runCurrent()
        assertFalse(p.file.exists()); assertEquals(listOf("p2"), q.ids); assertEquals(0, s.running - 1)   // only p2 is still running
        // a queued photo that never began: removed, never sent
        val s2 = Sender(); val q2 = queue(s2)
        (3..8).forEach { q2.add(photo(it)) }; runCurrent(); q2.remove("p8"); (3..5).forEach { s2.finish(it) }; (6..7).forEach { runCurrent(); s2.finish(it) }; runCurrent()
        assertFalse(s2.started.contains(8))
    }

    @Test fun `a Create takes the photos over with the ids already got and leaves the files for the request to copy`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        val ps = (1..4).map { photo(it) }; ps.forEach { q.add(it) }; runCurrent()
        s.finish(1); runCurrent()
        val taken = q.take((1..4).map { "p$it" })
        assertEquals(listOf("p1", "p2", "p3", "p4"), taken.map { it.id })                       // the order attached
        assertEquals("srv1", taken[0].serverId); assertNull(taken[1].serverId); assertNull(taken[3].serverId)   // only the one that was up has an id
        assertTrue(ps.all { it.file.exists() }); assertEquals(0, q.size)
        runCurrent(); assertEquals("in-flight uploads of what was taken are stopped", 0, s.running)
        assertEquals("p1 has the metadata read from its original", "2025-01-02T03:04:05", taken[0].meta!!.taken)
    }

    @Test fun `discarding the draft stops every upload and deletes every file`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        val ps = (1..5).map { photo(it) }; ps.forEach { q.add(it) }; runCurrent()
        q.clear(); runCurrent()
        assertTrue(ps.none { it.file.exists() }); assertEquals(0, q.size); assertEquals(0, s.running)
    }

    @Test fun `the bytes still to send are known to the rule, and fall to zero as photos finish`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s)
        q.add(photo(1, 100L)); q.add(photo(2, 200L)); runCurrent()
        assertEquals(300L, gate.totalLeft())
        s.finish(1); runCurrent(); assertEquals(200L, gate.totalLeft())
        s.finish(2); runCurrent(); assertEquals(0L, gate.totalLeft())
    }

    // ---- resume after the app was killed

    @Test fun `a killed app finds its draft photos again - the ids the server gave are kept, the rest go up again, nothing is lost`() = runTest(StandardTestDispatcher()) {
        val journal = FilePhotoJournal(dir)
        val s = Sender(); val q = queue(s, journal)
        (1..5).forEach { q.add(photo(it)) }; runCurrent()
        s.finish(1); s.finish(2); runCurrent()
        q.flush()                                                                                // what the journal holds when the process dies now
        // a new process: new queue, same folder
        val s2 = Sender(); val q2 = queue(s2, FilePhotoJournal(dir))
        val restored = FilePhotoJournal(dir).load()
        assertEquals(listOf("p1", "p2", "p3", "p4", "p5"), restored.map { it.id })
        assertEquals(5, q2.restore(restored)); runCurrent()
        assertEquals(PhotoUp.Done("srv1"), q2.states["p1"]); assertEquals(PhotoUp.Done("srv2"), q2.states["p2"])   // not sent again
        assertEquals(listOf(3, 4, 5), s2.started)
        assertEquals("2025-01-02T03:04:05", restored[0].meta!!.taken)                             // the metadata survives too
    }

    @Test fun `an id older than the server keeps unused uploads is not trusted - the photo is sent again`() = runTest(StandardTestDispatcher()) {
        val journal = FilePhotoJournal(dir)
        val s = Sender(); val q = queue(s, journal)
        q.add(photo(1)); runCurrent(); s.finish(1); runCurrent(); q.flush()
        now += 37L * 3600 * 1000                                                                   // 37 hours later (the server's lifecycle rule is 2 days; trusted for 36 hours)
        val s2 = Sender(); val q2 = queue(s2)
        q2.restore(FilePhotoJournal(dir).load()); runCurrent()
        assertEquals(listOf(1), s2.started); assertEquals(PhotoUp.Uploading, q2.states["p1"])
        // fresh enough: kept
        s2.finish(1); runCurrent()
        now += 2 * 3600 * 1000
        val s3 = Sender(); val q3 = queue(s3); q3.add(q2.entry("p1")!!); runCurrent()
        assertTrue(s3.started.isEmpty()); assertEquals(PhotoUp.Done("srv1"), q3.states["p1"])
        assertNull("a Create is given no stale id", PhotoUploadQueue(backgroundScope, s.send, gate, journal = null, clock = { now + 40L * 3600 * 1000 }).also { it.add(q2.entry("p1")!!) }.readyId("p1"))
    }

    @Test fun `a journal that is damaged or has a missing file never breaks the draft - it reads as the photos that are really there`() = runTest(StandardTestDispatcher()) {
        File(dir, "journal.json").writeText("{ not json")
        assertEquals(emptyList<DraftPhoto>(), FilePhotoJournal(dir).load())
        val s = Sender(); val q = queue(s, FilePhotoJournal(dir))
        val ps = (1..3).map { photo(it) }; ps.forEach { q.add(it) }; runCurrent(); advanceTimeBy(500); runCurrent(); q.flush()
        ps[1].file.delete()
        val q2 = queue(Sender())
        assertEquals(2, q2.restore(FilePhotoJournal(dir).load()))
    }

    @Test fun `a draft belongs to the account that made it - another account never finds it, never sends it, and its files are removed`() = runTest(StandardTestDispatcher()) {
        val s = Sender(); val q = queue(s, FilePhotoJournal(dir) { "account-A" })
        val ps = (1..3).map { photo(it) }; ps.forEach { q.add(it) }; runCurrent(); advanceTimeBy(500); runCurrent(); q.flush()
        assertEquals(3, FilePhotoJournal(dir) { "account-A" }.load().size)                      // the same account: the draft is back
        assertEquals(3, FilePhotoJournal(dir) { null }.load().size)                             // nobody known yet: nothing is decided, nothing is lost
        assertEquals("another account finds nothing", emptyList<DraftPhoto>(), FilePhotoJournal(dir) { "account-B" }.load())
        assertTrue("and its files are removed", ps.none { it.file.exists() })
    }
}
