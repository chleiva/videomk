package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.Backend
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateQueueRunner
import com.videomk.app.core.CreateQueueStore
import com.videomk.app.core.FileCreateQueueStore
import com.videomk.app.core.LibraryChoice
import com.videomk.app.core.LookChoice
import com.videomk.app.core.MemoryCreateQueueStore
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.PhotoMeta
import com.videomk.app.core.QueueBackoff
import com.videomk.app.core.QueueEvent
import com.videomk.app.core.QueueNotifier
import com.videomk.app.core.QueueScheduler
import com.videomk.app.core.QueueStatus
import com.videomk.app.core.QueueVerdict
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.RunResult
import com.videomk.app.core.VideoLook
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.nio.file.Files

/**
 * R205, the durable Create queue: the state machine on its own (no screen, no Android): persist, send, retry with backoff, resume file by file, an idempotent create, going
 * offline and online again, the app being killed. Deterministic, USD 0.
 */
class CreateQueueTest {
    private class Scheduled(val id: String, val delay: Long, val expedited: Boolean, val fromWorker: Boolean)
    private class RecordingScheduler : QueueScheduler {
        val plans = mutableListOf<Scheduled>(); val cancelled = mutableListOf<String>()
        override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean) { plans += Scheduled(id, delayMillis, expedited, fromWorker) }
        override fun cancel(id: String) { cancelled += id }
    }
    private class Notices : QueueNotifier {
        val sent = mutableListOf<String>(); val failed = mutableListOf<String>()
        override fun sent(job: QueuedCreate) { sent += job.id }
        override fun couldNotSend(job: QueuedCreate) { failed += job.id }
    }

    private var now = 1_000_000L
    private val backend = FakeBackend()
    private val scheduler = RecordingScheduler()
    private val notices = Notices()

    private fun runner(store: CreateQueueStore = MemoryCreateQueueStore(), owner: String? = "me", backend: Backend? = this.backend, tries: Int = QueueBackoff.MAX_TRIES) =
        CreateQueueRunner(store, { backend }, { owner }, { now }, scheduler, Dispatchers.Unconfined, replayDelayMillis = 0, maxTries = tries, notifier = notices)

    private fun job(id: String = "req-0001", brief: String = "Explain absolutely all the history of the kotisark on these images", options: CreateOptions = CreateOptions(), library: List<String> = emptyList()) =
        QueuedCreate(id = id, owner = "me", brief = brief, title = null, options = options, library = library, createdAt = now)

    private fun photos(n: Int) = (1..n).map { byteArrayOf(it.toByte()) }

    // ---- persist

    @Test fun `tapping Create saves everything at once, in the form a restarted app reads back`() = runBlocking<Unit> {
        val dir = Files.createTempDirectory("vmk-queue").toFile()
        val store = FileCreateQueueStore(dir)
        val options = CreateOptions(minutes = 2.0, look = VideoLook.Paper, captions = false, platform = "tiktok", aspect = "9:16", resolution = "720p", language = "es", style = "cartoon",
            backgroundWish = "on a beach", watermarkMode = "videomk", watermarkPresence = "always", creditsMultiplier = 2, lookChoice = LookChoice("cartoon", listOf("fox"), listOf("rain")), ownMediaOnly = true, suggestedCredits = 3)
        val intake = buildJsonObject { put("tone", "warm") }
        val j = job(options = options, library = listOf("L1")).copy(choices = mapOf("L1" to LibraryChoice(2.5, true)), intake = intake, deck = "deck-1", dictation = listOf("d1"), clips = listOf("c1"), title = "My trip")
        val saved = runner(store).enqueue(j, photos(3), listOf(PhotoMeta("2025-01-02T03:04:05", 48.86, 2.29), null, null))
        assertEquals(3, saved.files.size)
        // a new process: nothing in memory, only the folder
        val back = FileCreateQueueStore(dir).load("req-0001")!!
        assertEquals(j.brief, back.brief); assertEquals(options, back.options); assertEquals("My trip", back.title)
        assertEquals(mapOf("L1" to LibraryChoice(2.5, true)), back.choices); assertEquals(intake, back.intake); assertEquals("deck-1", back.deck)
        assertEquals(listOf("d1"), back.dictation); assertEquals(listOf("c1"), back.clips); assertEquals(listOf("L1"), back.library)
        assertEquals(PhotoMeta("2025-01-02T03:04:05", 48.86, 2.29), back.files[0].meta); assertNull(back.files[1].meta)
        assertTrue(back.files.all { FileCreateQueueStore(dir).readFile(it.ref) != null })
        assertEquals(QueueStatus.Waiting, back.status); assertEquals(1, FileCreateQueueStore(dir).all().size)
        dir.deleteRecursively()
    }

    @Test fun `a half written or foreign file is ignored and a hostile reference cannot leave the folder`() {
        val dir = Files.createTempDirectory("vmk-queue").toFile()
        java.io.File(dir, "broken.json").writeText("{not json")
        java.io.File(dir, "other.txt").writeText("x")
        val store = FileCreateQueueStore(dir)
        assertTrue(store.all().isEmpty()); assertNull(store.load("../etc")); assertNull(store.readFile("../../secret")); assertNull(store.readFile("/etc/hosts"))
        dir.deleteRecursively()
    }

    @Test fun `the card appears at once as waiting and the first try is planned as a safety net for a killed app`() = runBlocking<Unit> {
        val events = mutableListOf<QueueEvent>()
        val r = runner(); r.addListener { events += it }
        r.enqueue(job(), photos(2), emptyList())
        val card = (events.single() as QueueEvent.Changed).job.toPending()
        assertEquals(PendingVideo.State.Waiting, card.state)
        assertEquals(CreateQueueRunner.SAFETY_NET_MILLIS, scheduler.plans.single().delay); assertFalse(scheduler.plans.single().expedited)
    }

    // ---- send

    @Test fun `every photo goes up once, then generate is called once with the request id, the ids in order and what was read from each photo`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), photos(4), listOf(PhotoMeta("2025-01-02T03:04:05", 48.86, 2.29), null, null, null))
        val result = r.run("req-0001")
        assertTrue(result is RunResult.Accepted)
        assertEquals(4, backend.uploadCalls)
        assertEquals(listOf("req-0001"), backend.startCalls.map { it.second }); assertEquals(setOf("media0", "media1", "media2", "media3"), backend.startCalls.single().third.toSet()); assertEquals(4, backend.startCalls.single().third.size)
        assertEquals(setOf(backend.startCalls.single().third[0]), backend.startMeta.single()!!.keys)   // the first photo's date and place, keyed by its server id
        val saved = r.job("req-0001")!!
        assertEquals(QueueStatus.Accepted, saved.status); assertEquals("new-video", saved.videoId)
    }

    @Test fun `a request with no photos and My media videos is sent in one call`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(library = listOf("L1")), emptyList(), emptyList())
        assertTrue(r.run("req-0001") is RunResult.Accepted)
        assertEquals(0, backend.uploadCalls); assertEquals(listOf(listOf("L1")), backend.startLibrary)
    }

    @Test fun `the photo files are removed from the phone once the server has the request`() = runBlocking<Unit> {
        val store = MemoryCreateQueueStore(); val r = runner(store)
        r.enqueue(job(), photos(3), emptyList())
        assertEquals(3, store.fileCount)
        r.run("req-0001")
        assertEquals(0, store.fileCount)
    }

    // ---- no connection: paused, never failed

    @Test fun `a lost connection pauses the request with a growing wait up to 30 minutes and never turns into a failure`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), photos(2), emptyList())
        backend.uploadError = ApiError.Network
        val waits = (1..14).map { val res = r.run("req-0001") as RunResult.Retry; assertEquals(QueueStatus.Paused, res.job.status); res.afterMillis }
        assertEquals(listOf(15_000L, 30_000L, 60_000L, 120_000L, 300_000L, 600_000L, 1_200_000L), waits.take(7))
        assertTrue("the wait never grows past 30 minutes", waits.drop(7).all { it == 1_800_000L })
        val s = r.job("req-0001")!!
        assertEquals(QueueStatus.Paused, s.status); assertEquals(0, s.attempts); assertEquals(14, s.networkFailures); assertNull(s.message)
        assertEquals(PendingVideo.State.Paused, s.toPending().state)
        assertTrue(notices.failed.isEmpty())
        // every pause was planned for the system, following the running work
        assertEquals(14, scheduler.plans.drop(1).count { it.delay > 0 && !it.expedited })   // (the first plan is the safety net made at enqueue)
        assertTrue(backend.startCalls.isEmpty())
    }

    @Test fun `the connection comes back and the request goes on by itself, without a new selection`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), photos(3), emptyList())
        backend.uploadError = ApiError.Network
        r.run("req-0001")
        backend.uploadError = null
        // the planned time has not come: the system's retry waits, but a connection coming back (or the app being opened) does not
        now += 1_000; r.resumeAll(ignoreWait = false)
        assertTrue(backend.startCalls.isEmpty())
        r.resumeAll(ignoreWait = true)
        assertEquals(1, backend.startCalls.size); assertEquals(QueueStatus.Accepted, r.job("req-0001")!!.status)
        // and when the planned time has come the plain resume runs it too
        val r2 = runner(); r2.enqueue(job("req-0002"), emptyList(), emptyList()); backend.startError = ApiError.Network
        r2.run("req-0002"); backend.startError = null; now += 16_000; r2.resumeAll(ignoreWait = false)
        assertEquals(QueueStatus.Accepted, r2.job("req-0002")!!.status)
    }

    // ---- resume at file granularity

    @Test fun `only the files that are not on the server yet are sent again`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), photos(5), emptyList())
        backend.uploadFailAfter = 3   // the connection drops after three photos
        val first = r.run("req-0001") as RunResult.Retry
        assertEquals(3, r.job("req-0001")!!.filesDone); assertEquals(PendingVideo.State.Paused, first.job.toPending().state)
        val before = backend.uploadedPhotos; assertEquals(3, before)
        backend.uploadFailAfter = null
        r.run("req-0001")
        assertEquals("two more went up, the three already there were not sent again", 5, backend.uploadedPhotos)
        assertEquals(5, backend.startCalls.single().third.size); assertEquals(5, backend.startCalls.single().third.toSet().size)
    }

    @Test fun `progress is saved after every file and shown as sending n of m`() = runBlocking<Unit> {
        val seen = mutableListOf<PendingVideo.State>()
        val r = runner(); r.addListener { if (it is QueueEvent.Changed) seen += it.job.toPending().state }
        r.enqueue(job(), photos(3), emptyList()); r.run("req-0001")
        assertTrue(seen.contains(PendingVideo.State.Uploading(1, 3)) && seen.contains(PendingVideo.State.Uploading(2, 3)))
        assertTrue(seen.contains(PendingVideo.State.Uploading(0, 3)))
    }

    @Test fun `a photo that is gone from the phone is left out and the rest goes on`() = runBlocking<Unit> {
        val store = MemoryCreateQueueStore(); val r = runner(store)
        val saved = r.enqueue(job(), photos(3), emptyList())
        store.save(saved.copy(files = saved.files + com.videomk.app.core.QueuedFile("req-0001/p9.jpg")))   // a fourth file that is not on disk
        assertTrue(r.run("req-0001") is RunResult.Accepted)
        assertEquals(3, backend.startCalls.single().third.size)
    }

    // ---- idempotent create

    @Test fun `a create whose answer was lost is asked again with the same request id and makes one video`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), emptyList(), emptyList())
        backend.startError = ApiError.Network; backend.startErrorOnce = true   // the request got through, the answer did not
        assertTrue(r.run("req-0001") is RunResult.Accepted)
        assertEquals(2, backend.startCalls.size); assertEquals(setOf("req-0001"), backend.startCalls.map { it.second }.toSet())
    }

    @Test fun `every retry of an unknown outcome - after minutes, after a restart - carries the same request id`() = runBlocking<Unit> {
        val store = MemoryCreateQueueStore()
        runner(store).also { it.enqueue(job(), photos(1), emptyList()) }
        backend.startError = ApiError.Network
        runner(store).run("req-0001")               // both asks of the first run fail
        now += 60_000
        runner(store).run("req-0001")               // a new process, later: still failing
        backend.startError = null
        assertTrue(runner(store).run("req-0001") is RunResult.Accepted)   // and finally it gets through
        assertEquals("one request id for every ask", setOf("req-0001"), backend.startCalls.map { it.second }.toSet())
        assertEquals("the one photo was uploaded once, not once per try", 1, backend.uploadedPhotos)
    }

    @Test fun `two runs at once - the app and the system - make one video`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), photos(2), emptyList())
        val results = listOf(async { r.run("req-0001") }, async { r.run("req-0001", viaWorker = true) }, async { r.run("req-0001") }).awaitAll()
        assertTrue(results.all { it is RunResult.Accepted })
        assertEquals(1, backend.startCalls.size); assertEquals(2, backend.uploadedPhotos)
    }

    @Test fun `a request that is already with the server is never sent again`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), emptyList(), emptyList()); r.run("req-0001")
        assertTrue(r.run("req-0001") is RunResult.Accepted); assertTrue(r.retryNow("req-0001") is RunResult.Accepted)
        assertEquals(1, backend.startCalls.size)
    }

    // ---- the app is killed

    @Test fun `a request that was being sent when the app was killed continues from the saved state in a new process`() = runBlocking<Unit> {
        val store = MemoryCreateQueueStore()
        val first = runner(store)
        val saved = first.enqueue(job(), photos(4), emptyList())
        backend.uploadFailAfter = 2; backend.uploadFailWith = ApiError.Network
        first.run("req-0001")
        store.save(store.load("req-0001")!!.copy(status = QueueStatus.Sending))   // the process died while it was sending: the record says "Sending"
        // a brand new runner (new process): it finds the request on its own
        val second = runner(store)
        assertEquals(listOf("req-0001"), second.jobs().map { it.id })
        assertEquals(2, second.jobs().single().filesDone)
        backend.uploadFailAfter = null
        second.resumeAll(ignoreWait = true)
        assertEquals(QueueStatus.Accepted, second.job("req-0001")!!.status); assertEquals(4, backend.uploadedPhotos); assertEquals(saved.brief, backend.startCalls.single().first)
    }

    @Test fun `a request is only sent by the account that made it`() = runBlocking<Unit> {
        val store = MemoryCreateQueueStore()
        runner(store, owner = "me").enqueue(job(), emptyList(), emptyList())
        val other = runner(store, owner = "someone-else")
        assertTrue(other.jobs().isEmpty()); assertEquals(RunResult.Gone, other.run("req-0001")); assertTrue(backend.startCalls.isEmpty())
        assertEquals(RunResult.SignedOut, runner(store, owner = null).run("req-0001"))
        assertEquals("nothing was lost: it is still saved for its owner", QueueStatus.Waiting, store.load("req-0001")!!.status)
        assertTrue(runner(store, owner = "me").run("req-0001") is RunResult.Accepted)
    }

    @Test fun `an expired session leaves the request waiting for the next sign in instead of failing it`() = runBlocking<Unit> {
        val r = runner(); r.enqueue(job(), emptyList(), emptyList())
        backend.startError = ApiError.Unauthorized
        assertEquals(RunResult.SignedOut, r.run("req-0001"))
        assertEquals(QueueStatus.Waiting, r.job("req-0001")!!.status)
        backend.startError = null
        assertTrue(r.run("req-0001") is RunResult.Accepted)
    }

    // ---- real failures: after the tries, one clear action

    @Test fun `a server that keeps failing ends in Couldn't send after 5 tries, with the request kept and Try again resuming it`() = runBlocking<Unit> {
        val r = runner()
        r.enqueue(job(), photos(2), emptyList())
        backend.startError = ApiError.Server
        val results = (1..QueueBackoff.MAX_TRIES).map { r.run("req-0001") }
        results.dropLast(1).forEachIndexed { i, res -> assertEquals(QueueStatus.Waiting, (res as RunResult.Retry).job.status); assertEquals(QueueBackoff.delayMillis(i + 1), res.afterMillis) }
        val last = results.last() as RunResult.Terminal
        val failed = r.job("req-0001")!!
        assertEquals(QueueStatus.Failed, failed.status); assertEquals("Couldn't send after 5 tries. Your words and photos are saved.", failed.message); assertFalse(failed.editable)
        assertEquals(PendingVideo.State.Failed("Couldn't send after 5 tries. Your words and photos are saved.", false), failed.toPending().state)
        assertEquals(2, backend.uploadedPhotos); assertNotNull(last.job)
        // it does not retry by itself any more
        r.resumeAll(ignoreWait = true); assertEquals(QueueBackoff.MAX_TRIES * 1, backend.startCalls.size)
        // Try again: the same saved request goes on; the two photos are not sent again; the same request id
        backend.startError = null
        assertTrue(r.retryNow("req-0001") is RunResult.Accepted)
        assertEquals(2, backend.uploadedPhotos); assertEquals(setOf("req-0001"), backend.startCalls.map { it.second }.toSet()); assertEquals("Explain absolutely all the history of the kotisark on these images", backend.startCalls.last().first)
        assertEquals(0, r.job("req-0001")!!.attempts)
    }

    @Test fun `the server refusing the request itself fails it at once - edited for a check or a plan, Try again for the rest`() = runBlocking<Unit> {
        val r = runner(); r.enqueue(job(), emptyList(), emptyList())
        backend.startError = ApiError.Blocked("We can't make this one.")
        val t = r.run("req-0001") as RunResult.Terminal
        assertEquals(ApiError.Blocked("We can't make this one."), t.error)
        assertEquals(PendingVideo.State.Failed("We can't make this one.", true), r.job("req-0001")!!.toPending().state)
        val r2 = runner(); r2.enqueue(job("req-0002"), emptyList(), emptyList())
        backend.startError = ApiError.Quota("Daily limit reached")
        r2.run("req-0002")
        assertEquals(PendingVideo.State.Failed("Daily limit reached", false), r2.job("req-0002")!!.toPending().state)
        assertEquals("one try each: a refusal is not retried", 2, backend.startCalls.size)
    }

    @Test fun `what each error means - the network waits, a hiccup retries, a refusal ends`() {
        assertEquals(QueueVerdict.Network, QueueVerdict.of(ApiError.Network, uploading = true))
        assertEquals(QueueVerdict.Transient, QueueVerdict.of(ApiError.Server, uploading = false))
        assertEquals(QueueVerdict.Transient, QueueVerdict.of(ApiError.Invalid("Upload failed"), uploading = true))
        assertTrue(QueueVerdict.of(ApiError.Invalid("Your request is not valid"), uploading = false) is QueueVerdict.Terminal)
        assertEquals(QueueVerdict.SignedOut, QueueVerdict.of(ApiError.Unauthorized, uploading = false))
        assertTrue((QueueVerdict.of(ApiError.TooManyVideos(6), uploading = false) as QueueVerdict.Terminal).editable)
        assertFalse((QueueVerdict.of(ApiError.InsufficientCredits(0, 3), uploading = false) as QueueVerdict.Terminal).editable)
    }

    @Test fun `the waits are 15 seconds up to 30 minutes`() {
        assertEquals(15_000L, QueueBackoff.delayMillis(1)); assertEquals(1_800_000L, QueueBackoff.delayMillis(8)); assertEquals(1_800_000L, QueueBackoff.delayMillis(500)); assertEquals(15_000L, QueueBackoff.delayMillis(0))
    }

    // ---- notifications and clean up

    @Test fun `only a send that ran in the background is announced - done and could not send`() = runBlocking<Unit> {
        val r = runner(); r.enqueue(job(), emptyList(), emptyList()); r.enqueue(job("req-0002"), emptyList(), emptyList()); r.enqueue(job("req-0003"), emptyList(), emptyList())
        r.run("req-0001")                                   // on screen: the card says it
        r.run("req-0002", viaWorker = true)
        assertEquals(listOf("req-0002"), notices.sent)
        backend.startError = ApiError.Blocked("No."); r.run("req-0003", viaWorker = true)
        assertEquals(listOf("req-0003"), notices.failed)
        backend.startError = ApiError.Network
        r.enqueue(job("req-0004"), emptyList(), emptyList()); r.run("req-0004", viaWorker = true)
        assertEquals("a pause is not an ending: nothing is announced", listOf("req-0003"), notices.failed)
    }

    @Test fun `removing a request deletes it, its photos and its planned try, and stops a run in progress`() = runBlocking<Unit> {
        val store = MemoryCreateQueueStore(); val r = runner(store)
        r.enqueue(job(), photos(2), emptyList())
        r.remove("req-0001")
        assertNull(store.load("req-0001")); assertEquals(0, store.fileCount); assertTrue("req-0001" in scheduler.cancelled)
        assertEquals(RunResult.Gone, r.run("req-0001")); assertTrue(backend.startCalls.isEmpty())
    }

    @Test fun `leaving the app hands every unfinished request to the system, expedited`() = runBlocking<Unit> {
        val r = runner(); r.enqueue(job(), emptyList(), emptyList()); r.enqueue(job("req-0002"), emptyList(), emptyList()); r.run("req-0002")
        scheduler.plans.clear()
        r.handoff()
        assertEquals(listOf("req-0001"), scheduler.plans.map { it.id }); assertTrue(scheduler.plans.single().expedited)
    }

    @Test fun `the card says what is happening - waiting, sending n of m, paused, failed, accepted`() {
        val base = job().copy(files = listOf("a", "b", "c").map { com.videomk.app.core.QueuedFile(it) })
        assertEquals(PendingVideo.State.Waiting, base.toPending().state)
        assertEquals(PendingVideo.State.Uploading(0, 3), base.copy(status = QueueStatus.Sending).toPending().state)
        assertEquals(PendingVideo.State.Uploading(1, 3), base.copy(status = QueueStatus.Sending, files = base.files.mapIndexed { i, f -> if (i == 0) f.copy(serverId = "x") else f }).toPending().state)
        assertEquals(PendingVideo.State.Sending, base.copy(status = QueueStatus.Sending, files = base.files.map { it.copy(serverId = "x") }).toPending().state)
        assertEquals(PendingVideo.State.Paused, base.copy(status = QueueStatus.Paused).toPending().state)
        assertEquals(PendingVideo.State.Accepted("v1"), base.copy(status = QueueStatus.Accepted, videoId = "v1").toPending().state)
    }
}
