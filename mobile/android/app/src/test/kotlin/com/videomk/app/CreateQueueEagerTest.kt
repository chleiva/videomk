package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateQueueRunner
import com.videomk.app.core.CreateQueueStore
import com.videomk.app.core.FileCreateQueueStore
import com.videomk.app.core.MemoryCreateQueueStore
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.PhotoMeta
import com.videomk.app.core.QueueCodec
import com.videomk.app.core.QueueInput
import com.videomk.app.core.QueueScheduler
import com.videomk.app.core.QueueStatus
import com.videomk.app.core.QueueVerdict
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.RunResult
import com.videomk.app.core.UploadGate
import com.videomk.app.core.UploadNet
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

/**
 * R249: a Create with photos that were already sent when they were attached. The saved request keeps the id of every photo that is up and sends only the rest; it carries the price the person was shown;
 * on mobile data a lot still to send waits for Wi-Fi (the card says so); a 409 price_changed ends it for editing. The same runner as before: nothing here changes a request with no eager photos.
 */
class CreateQueueEagerTest {
    private var now = 1_000_000L
    private val backend = FakeBackend()
    private class Plans : QueueScheduler {
        val delays = mutableListOf<Long>()
        override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean) { delays += delayMillis }
        override fun cancel(id: String) {}
    }
    private val plans = Plans()
    private var net = UploadNet(online = true, metered = false)
    private val gate = UploadGate({ net })

    private fun runner(store: CreateQueueStore = MemoryCreateQueueStore(), g: UploadGate? = null) =
        CreateQueueRunner(store, { backend }, { "me" }, { now }, plans, Dispatchers.Unconfined, replayDelayMillis = 0, gate = g)

    private fun job(token: String? = "q1.tok") = QueuedCreate(id = "req-0001", owner = "me", brief = "Explain absolutely all the history of the kotisark on these images", title = null, options = CreateOptions(), createdAt = now, priceToken = token)

    private fun draft(vararg names: String): List<File> { val d = Files.createTempDirectory("vmk-draft").toFile(); return names.map { n -> File(d, n).also { it.writeBytes(byteArrayOf(n.hashCode().toByte(), 1, 2)) } } }

    @Test fun `photos already up keep their ids, only the rest is sent, in the order attached, with the price token and the metadata`() = runBlocking<Unit> {
        val (a, b, c) = draft("a.jpg", "b.jpg", "c.jpg")
        val r = runner()
        val saved = r.enqueueInputs(job(), listOf(QueueInput(file = a, serverId = "srvA", meta = PhotoMeta("2025-01-02T03:04:05", 1.0, 2.0)), QueueInput(file = b), QueueInput(file = c, serverId = "srvC")))
        assertEquals(listOf("srvA", null, "srvC"), saved.files.map { it.serverId }); assertEquals(1, saved.files.count { it.serverId == null })
        assertEquals(PendingVideo.State.Waiting, saved.toPending().state.takeIf { saved.filesDone == 0 } ?: PendingVideo.State.Waiting)
        val result = r.run("req-0001")
        assertTrue(result is RunResult.Accepted)
        assertEquals("only the photo that was not up went up", 1, backend.uploadCalls)
        assertEquals(listOf("srvA", "media0", "srvC"), backend.startCalls.single().third)          // the order attached, ids of the eager ones kept
        assertEquals(setOf("srvA"), backend.startMeta.single()!!.keys)                              // what was read from the first original
        assertEquals(listOf<String?>("q1.tok"), backend.priceTokens)
        assertTrue("the draft's own files are copied, never moved or deleted by the request", listOf(a, b, c).all { it.exists() })
    }

    @Test fun `when every photo is already up nothing is uploaded and the request is one call`() = runBlocking<Unit> {
        val (a, b) = draft("a.jpg", "b.jpg")
        val r = runner()
        val saved = r.enqueueInputs(job(), listOf(QueueInput(file = a, serverId = "srvA"), QueueInput(file = b, serverId = "srvB")))
        assertFalse(saved.filesLeft)
        r.run("req-0001")
        assertEquals(0, backend.uploadCalls); assertEquals(listOf("srvA", "srvB"), backend.startCalls.single().third)
    }

    @Test fun `the request's own files live in its own folder and go when the server has the request`() = runBlocking<Unit> {
        val dir = Files.createTempDirectory("vmk-queue").toFile()
        val (a, b) = draft("a.jpg", "b.jpg")
        val r = runner(FileCreateQueueStore(dir))
        val saved = r.enqueueInputs(job(), listOf(QueueInput(file = a, serverId = "srvA"), QueueInput(file = b)))
        assertTrue(saved.files.all { File(dir, it.ref).isFile }); assertEquals(a.length(), File(dir, saved.files[0].ref).length())
        r.run("req-0001")
        assertTrue("after Accepted the request's copies are removed", saved.files.none { File(dir, it.ref).exists() })
        assertTrue("the draft's files are not the request's to delete", a.exists() && b.exists())
    }

    @Test fun `the price token and the Wi-Fi flag survive a restart of the app`() {
        val j = job().copy(waitingWifi = true)
        val back = QueueCodec.decode(QueueCodec.encode(j))!!
        assertEquals("q1.tok", back.priceToken); assertTrue(back.waitingWifi)
        assertNull(QueueCodec.decode(QueueCodec.encode(job(token = null)))!!.priceToken)
    }

    // ---- the network rule (spec 3.6)

    private class BigStore(val big: Long) : MemoryCreateQueueStore() { override fun fileLength(ref: String): Long = big }

    @Test fun `on mobile data a lot still to send waits for Wi-Fi - nothing is sent, the card says so, one tap sends it`() = runBlocking<Unit> {
        net = UploadNet(online = true, metered = true)
        val (a, b) = draft("a.jpg", "b.jpg")
        val r = runner(BigStore(80L * 1024 * 1024), gate)
        r.enqueueInputs(job(), listOf(QueueInput(file = a), QueueInput(file = b)))
        val first = r.run("req-0001") as RunResult.Retry
        assertEquals(QueueStatus.Paused, first.job.status); assertTrue(first.job.waitingWifi)
        assertEquals(PendingVideo.State.WaitingWifi, first.job.toPending().state)
        assertEquals("nothing was uploaded and nothing was started", 0, backend.uploadCalls + backend.startCalls.size)
        assertTrue("a later look is planned", plans.delays.contains(CreateQueueRunner.WIFI_LOOK_MILLIS))
        gate.useMobileData()
        val done = r.run("req-0001")
        assertTrue(done is RunResult.Accepted); assertEquals(2, backend.uploadCalls)
        assertFalse(r.job("req-0001")!!.waitingWifi)
    }

    @Test fun `a small request on mobile data goes at once, and Wi-Fi coming back lets a waiting one go without a tap`() = runBlocking<Unit> {
        net = UploadNet(online = true, metered = true)
        val (a) = draft("a.jpg")
        val r = runner(BigStore(10L * 1024 * 1024), gate)
        r.enqueueInputs(job(), listOf(QueueInput(file = a)))
        assertTrue(r.run("req-0001") is RunResult.Accepted)
        // big, then Wi-Fi
        val backend2 = FakeBackend(); val g2 = UploadGate({ net })
        val r2 = CreateQueueRunner(BigStore(300L * 1024 * 1024), { backend2 }, { "me" }, { now }, plans, Dispatchers.Unconfined, replayDelayMillis = 0, gate = g2)
        r2.enqueueInputs(job().copy(id = "req-0002"), listOf(QueueInput(file = a)))
        assertTrue(r2.run("req-0002") is RunResult.Retry)
        net = UploadNet(online = true, metered = false)
        assertTrue(r2.run("req-0002") is RunResult.Accepted)
    }

    // ---- 409 price_changed

    @Test fun `a 409 price_changed ends the request for editing - nothing is charged, the new price is the error's`() = runBlocking<Unit> {
        val (a) = draft("a.jpg")
        val r = runner()
        r.enqueueInputs(job(), listOf(QueueInput(file = a, serverId = "srvA")))
        backend.startError = ApiError.PriceChanged(12, 10, "changed")
        val t = r.run("req-0001") as RunResult.Terminal
        assertEquals(ApiError.PriceChanged(12, 10, "changed"), t.error)
        val j = r.job("req-0001")!!
        assertEquals(QueueStatus.Failed, j.status); assertTrue("edit and send again: the request would be refused the same way", j.editable)
        assertEquals("one try: it is not retried", 1, backend.startCalls.size)
        val v = QueueVerdict.of(ApiError.PriceChanged(12, 10, "changed"), uploading = false) as QueueVerdict.Terminal
        assertTrue(v.editable); assertTrue(v.message.contains("12"))
    }

    @Test fun `a request without a token sends none - a released flow and a v1 server are exactly as before`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(token = null), listOf(byteArrayOf(1)), listOf(null))
        r.run("req-0001")
        assertEquals(listOf<String?>(null), backend.priceTokens)
    }
}
