package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.core.ApiError
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateQueueRunner
import com.videomk.app.core.FileCreateQueueStore
import com.videomk.app.core.MediaWait
import com.videomk.app.core.MemoryCreateQueueStore
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.QueueBackoff
import com.videomk.app.core.QueueCodec
import com.videomk.app.core.QueueStatus
import com.videomk.app.core.QueueWords
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.QueuedFile
import com.videomk.app.core.RunResult
import com.videomk.app.core.Txt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

/**
 * R293 (owner, 30 Nov: "What does this status mean, waiting to send? Waiting what? The user won't understand."): a card that waits says WHY, in one plain line, in English and
 * Spanish. The reason is derived from the saved request (attempts, nextAttemptAt, waits, sign in), so it survives a restart. Pure: no screen, no model, USD 0.
 */
class WaitingWordsTest {
    private val now = 10_000_000L
    private fun job(status: QueueStatus = QueueStatus.Waiting, attempts: Int = 0, next: Long = 0, waits: List<MediaWait> = emptyList(), phoneVideos: Int = 0, files: List<QueuedFile> = emptyList()) =
        QueuedCreate(id = "req-0001", owner = "me", brief = "A video about the kotisark", title = null, options = CreateOptions(), files = files, createdAt = now, status = status, attempts = attempts, nextAttemptAt = next, waits = waits, phoneVideos = phoneVideos)

    @After fun back() { Txt.provider = JvmStringProvider() }

    private fun en(state: PendingVideo.State, at: Long = now) = QueueWords.line(state, at)
    private fun es(state: PendingVideo.State, at: Long = now): String? { Txt.provider = JvmStringProvider("es"); return try { QueueWords.line(state, at) } finally { Txt.provider = JvmStringProvider() } }

    // ---- the reason, from the saved request

    @Test fun `a request that was just saved is a moment, not a wait`() {
        assertEquals(PendingVideo.State.Waiting, job().toPending().state)
        assertEquals("Sending your request…", en(PendingVideo.State.Waiting))
    }

    @Test fun `a request waiting for phone videos says how many are ready, from the real counts`() {
        val waits = List(9) { MediaWait(MediaWait.Kind.Whole, "raw-$it") }
        val st = job(waits = waits, phoneVideos = 12).toPending().state
        assertEquals(PendingVideo.State.Preparing(3, 12), st)   // 12 videos, 9 still being prepared: 3 are ready
        assertEquals("Getting your videos ready, 4 of 12", en(st))   // the one being worked on is the fourth, as "Sending your files, 3 of 12" counts
        // photos count too, and the ones already up
        val two = job(waits = listOf(MediaWait(MediaWait.Kind.Clip, "c1")), phoneVideos = 1, files = listOf(QueuedFile("a", serverId = null), QueuedFile("b", serverId = null))).toPending().state
        assertEquals(PendingVideo.State.Preparing(0, 3), two)
        // some photos up: the card keeps its photo progress, as before
        assertEquals(PendingVideo.State.Uploading(1, 2), job(waits = listOf(MediaWait(MediaWait.Kind.Clip, "c1")), files = listOf(QueuedFile("a", serverId = "x"), QueuedFile("b"))).toPending().state)
        assertEquals("Preparando tus videos, 4 de 12", es(st))
    }

    @Test fun `after a problem on our side the card counts down to the next try and, while the try runs, says it is trying`() {
        val waiting = job(attempts = 1, next = now + 30_000).toPending().state
        assertEquals(PendingVideo.State.Retrying(now + 30_000), waiting)
        assertTrue(QueueWords.counting(waiting, now))
        assertEquals("A problem on our side. Trying again in 30 seconds", en(waiting))
        assertEquals("A problem on our side. Trying again in 20 seconds", en(waiting, now + 10_000))
        assertEquals("A problem on our side. Trying again in 1 second", en(waiting, now + 29_000))
        assertEquals("the second the time is up: no countdown, the try starts", "Trying again…", en(waiting, now + 30_000))
        assertFalse(QueueWords.counting(waiting, now + 30_000))
        // the try itself (saved as Sending): "Trying again…", nothing to tap
        val running = job(QueueStatus.Sending, attempts = 1).toPending().state
        assertEquals(PendingVideo.State.Retrying(0), running); assertEquals("Trying again…", en(running)); assertFalse(QueueWords.counting(running, now))
        // killed during a wait that is already past
        assertEquals("Trying again…", en(job(attempts = 2, next = now - 5_000).toPending().state))
    }

    @Test fun `nobody signed in says so`() {
        assertEquals(PendingVideo.State.SignIn, job(attempts = 2, next = now + 60_000).toPending(signedIn = false).state)
        assertEquals(PendingVideo.State.SignIn, job().toPending(signedIn = false).state)
        assertEquals("Sign in to continue", en(PendingVideo.State.SignIn)); assertEquals("Inicia sesión para continuar", es(PendingVideo.State.SignIn))
        // a failed or finished request is not "waiting for sign in"
        assertTrue(job(QueueStatus.Failed).toPending(signedIn = false).state is PendingVideo.State.Failed)
    }

    @Test fun `the states that already had words keep them`() {
        assertEquals(PendingVideo.State.Paused, job(QueueStatus.Paused).toPending().state)
        assertEquals(PendingVideo.State.WaitingWifi, job(QueueStatus.Paused).copy(waitingWifi = true).toPending().state)
        assertEquals(PendingVideo.State.Sending, job(QueueStatus.Sending).toPending().state)
        for (s in listOf(PendingVideo.State.Paused, PendingVideo.State.WaitingWifi, PendingVideo.State.Sending, PendingVideo.State.Uploading(1, 2))) assertNull(en(s))
    }

    // ---- the countdown text

    @Test fun `the countdown at 0, 1, 59, 60 and 600 seconds, in both languages`() {
        val cases = listOf(
            0L to ("Trying again…" to "Reintentando…"),
            1L to ("A problem on our side. Trying again in 1 second" to "Hubo un problema de nuestro lado. Reintentamos en 1 segundo"),
            59L to ("A problem on our side. Trying again in 59 seconds" to "Hubo un problema de nuestro lado. Reintentamos en 59 segundos"),
            60L to ("A problem on our side. Trying again in 1 minute" to "Hubo un problema de nuestro lado. Reintentamos en 1 minuto"),
            61L to ("A problem on our side. Trying again in 2 minutes" to "Hubo un problema de nuestro lado. Reintentamos en 2 minutos"),
            120L to ("A problem on our side. Trying again in 2 minutes" to "Hubo un problema de nuestro lado. Reintentamos en 2 minutos"),
            600L to ("A problem on our side. Trying again in 10 minutes" to "Hubo un problema de nuestro lado. Reintentamos en 10 minutos"),
            1800L to ("A problem on our side. Trying again in 30 minutes" to "Hubo un problema de nuestro lado. Reintentamos en 30 minutos"),
        )
        for ((sec, words) in cases) {
            assertEquals("en $sec", words.first, QueueWords.retryLine(sec))
            Txt.provider = JvmStringProvider("es"); try { assertEquals("es $sec", words.second, QueueWords.retryLine(sec)) } finally { Txt.provider = JvmStringProvider() }
        }
        assertEquals("below zero reads as due", "Trying again…", QueueWords.retryLine(-5))
    }

    @Test fun `seconds left rounds up, so the card never reads zero while time is left`() {
        assertEquals(0, QueueWords.secondsLeft(now, now)); assertEquals(0, QueueWords.secondsLeft(now - 1, now))
        assertEquals(1, QueueWords.secondsLeft(now + 1, now)); assertEquals(1, QueueWords.secondsLeft(now + 1000, now)); assertEquals(2, QueueWords.secondsLeft(now + 1001, now))
        assertEquals(30, QueueWords.secondsLeft(now + 30_000, now)); assertEquals(1800, QueueWords.secondsLeft(now + 1_800_000, now))
    }

    @Test fun `the new sentences have no dashes, are in sentence case and never say only waiting`() {
        val all = listOf(0L, 1L, 59L, 60L, 600L).map { QueueWords.retryLine(it) } + en(PendingVideo.State.SignIn)!! + en(PendingVideo.State.Preparing(0, 3))!! + en(PendingVideo.State.Waiting)!! + Txt.s(R.string.queue_try_now)
        for (t in all) { assertFalse(t, Regex("[-–—]").containsMatchIn(t)); assertTrue(t, t.first().isUpperCase()); assertFalse(t, t.contains("Waiting to send", ignoreCase = true)) }
        assertEquals("Try now", Txt.s(R.string.queue_try_now)); Txt.provider = JvmStringProvider("es"); assertEquals("Reintentar ahora", Txt.s(R.string.queue_try_now))
    }

    // ---- the real queue

    private val backend = FakeBackend()
    private var clock = 1_000_000L
    private fun runner(store: com.videomk.app.core.CreateQueueStore) = CreateQueueRunner(store, { backend }, { "me" }, { clock }, io = Dispatchers.Unconfined, replayDelayMillis = 0)

    @Test fun `a server that fails shows the countdown from the saved request, also after a restart, and Try now sends at once`() = runBlocking<Unit> {
        val dir = Files.createTempDirectory("vmk-waiting").toFile()
        val r = runner(FileCreateQueueStore(dir))
        r.enqueue(job().copy(createdAt = clock), emptyList(), emptyList())
        backend.startError = ApiError.Server
        val res = r.run("req-0001") as RunResult.Retry
        assertEquals(QueueBackoff.delayMillis(1), res.afterMillis)
        val saved = r.job("req-0001")!!
        assertEquals(PendingVideo.State.Retrying(clock + 15_000), saved.toPending().state)
        assertEquals("A problem on our side. Trying again in 15 seconds", QueueWords.line(saved.toPending().state, clock))
        // a new process: only the folder survives; the same reason and the same time
        val again = FileCreateQueueStore(dir).load("req-0001")!!
        assertEquals(saved.toPending().state, again.toPending().state)
        assertEquals("A problem on our side. Trying again in 5 seconds", QueueWords.line(again.toPending().state, clock + 10_000))
        // Try now: the planned wait is skipped, the try goes out now (no clock moved)
        backend.startError = null
        assertEquals(1, backend.startCalls.size)
        assertTrue(runner(FileCreateQueueStore(dir)).retryNow("req-0001") is RunResult.Accepted)
        assertEquals(2, backend.startCalls.size); assertEquals(setOf("req-0001"), backend.startCalls.map { it.second }.toSet())
        dir.deleteRecursively()
    }

    @Test fun `the saved file is the same wire format as before, so older and newer builds read each other's requests`() {
        val j = job(attempts = 2, next = now + 60_000)
        val text = QueueCodec.encode(j)
        val keys = kotlinx.serialization.json.Json.parseToJsonElement(text).let { (it as kotlinx.serialization.json.JsonObject).keys }
        assertEquals(setOf("v", "id", "owner", "brief", "options", "files", "library", "choices", "dictation", "clips", "created", "status", "attempts", "netFailures", "next", "editable", "first"), keys)
        // a request an older build saved (no waits, no phone videos) is read and shows the same reason
        val old = """{"v":1,"id":"req-0002","owner":"me","brief":"Old one","options":{},"files":[],"library":[],"choices":{},"dictation":[],"clips":[],"created":5,"status":"Waiting","attempts":3,"netFailures":0,"next":${now + 120_000},"editable":false,"first":false}"""
        assertEquals(PendingVideo.State.Retrying(now + 120_000), QueueCodec.decode(old)!!.toPending().state)
    }

    @Test fun `no catalog string says only Waiting to send any more`() {
        for (dir in listOf("values", "values-es")) {
            val text = File("src/main/res/$dir").listFiles { f -> f.name.startsWith("strings") }!!.joinToString("\n") { it.readText() }
            assertFalse(dir, text.contains("Waiting to send") || text.contains("Esperando para enviar") || text.contains("name=\"queue_waiting\""))
        }
    }
}

/** R293 (owner screenshot: "1 didn't upload", Try again, Skip them, Remove): the card says why, what each action does, and how many things stay. */
class VideosFailedWordsTest {
    private val gone = RawFailure(RawProblem.FileGone)
    private fun raw(failure: RawFailure?, phase: RawPhase = RawPhase.Failed) = RawItem(id = "r", uri = "content://x", size = 100, mime = "video/mp4", phase = phase, failure = failure)
    @After fun back() { Txt.provider = JvmStringProvider() }
    private fun es(f: () -> String): String { Txt.provider = JvmStringProvider("es"); return try { f() } finally { Txt.provider = JvmStringProvider() } }

    @Test fun `every problem a video can fail with reads as a reason, or as nothing when it is not known`() {
        assertEquals(WaitWhy.FileGone, (WaitMapping.ofRaw(raw(gone)) as WaitState.Failed).why)
        assertEquals(WaitWhy.TooBig, (WaitMapping.ofRaw(raw(RawFailure(RawProblem.TooBig, "This video is 12.4 GB. The most we can add is 20 GB."))) as WaitState.Failed).why)
        assertEquals(WaitWhy.Connection, (WaitMapping.ofClip(ClipEntry("c", phase = ClipPhase.Failed(ClipFailure(VideoProblem.Offline)))) as WaitState.Failed).why)
        assertEquals(WaitWhy.Plan, (WaitMapping.ofClip(ClipEntry("c", phase = ClipPhase.Failed(ClipFailure(VideoProblem.Plan, "Not on your plan")))) as WaitState.Failed).detail?.let { WaitWhy.Plan })
        assertNull((WaitMapping.ofRaw(raw(RawFailure(RawProblem.Other))) as WaitState.Failed).why)
        assertNull((WaitMapping.ofRaw(raw(null)) as WaitState.Failed).why)
        for (p in RawProblem.entries) if (p != RawProblem.Other) assertTrue("$p has a reason", WaitMapping.whyOf(p) != null)
        for (p in VideoProblem.entries) if (p != VideoProblem.Other) assertTrue("$p has a reason", WaitMapping.whyOf(p) != null)
        // a connection lost while sending a whole video is held, not failed
        assertTrue(WaitMapping.ofRaw(raw(RawFailure(RawProblem.Offline))) is WaitState.Held)
    }

    @Test fun `the reason in plain words, one video or several, English and Spanish`() {
        assertEquals("1 video didn't upload", QueueWords.failedHeadline(1)); assertEquals("3 videos didn't upload", QueueWords.failedHeadline(3))
        assertEquals("1 video no se subió", es { QueueWords.failedHeadline(1) }); assertEquals("3 videos no se subieron", es { QueueWords.failedHeadline(3) })
        assertEquals("It is not on your phone any more.", QueueWords.whyLine(WaitWhy.FileGone, 1)); assertEquals("They are not on your phone any more.", QueueWords.whyLine(WaitWhy.FileGone, 2))
        assertEquals("Ya no está en tu teléfono.", es { QueueWords.whyLine(WaitWhy.FileGone, 1)!! }); assertEquals("Ya no están en tu teléfono.", es { QueueWords.whyLine(WaitWhy.FileGone, 2)!! })
        assertEquals("The app was closed while it was being prepared.", QueueWords.whyLine(WaitWhy.Closed, 1))
        assertEquals("the real limit, written by the server, for a single video", "This video is 12.4 GB. The most we can add is 20 GB.", QueueWords.whyLine(WaitWhy.TooBig, 1, "This video is 12.4 GB. The most we can add is 20 GB."))
        assertEquals("several videos: the shared reason, not one video's limit", "They are too big to add.", QueueWords.whyLine(WaitWhy.TooBig, 2, "This video is 12.4 GB."))
        assertNull("unknown: the headline alone", QueueWords.whyLine(null, 1))
        for (w in WaitWhy.entries) for (n in listOf(1, 2)) { val t = QueueWords.whyLine(w, n)!!; assertFalse(t, Regex("[-–—]").containsMatchIn(t)); assertTrue(t, t.first().isUpperCase()) }
    }

    @Test fun `each action says what it does, with the real count of what stays`() {
        assertEquals("Skip it", QueueWords.skipLabel(1)); assertEquals("Skip them", QueueWords.skipLabel(3))
        assertEquals("Seguir sin él", es { QueueWords.skipLabel(1) }); assertEquals("Seguir sin ellos", es { QueueWords.skipLabel(3) })
        assertEquals("Skip it and make the video with the other 23", QueueWords.skipLine(1, 23))
        assertEquals("Skip it and make the video with the other one", QueueWords.skipLine(1, 1))
        assertEquals("Skip them and make the video with the other 20", QueueWords.skipLine(3, 20))
        assertEquals("Sin ellos, el video se hace con los otros 20", es { QueueWords.skipLine(3, 20)!! })
        assertNull("with nothing else in the video, skipping is not offered", QueueWords.skipLine(1, 0))
    }

    @Test fun `the card counts what stays - photos, library items, clips and videos that did not fail`() {
        val media = object : MediaSource {
            override fun state(w: MediaWait): WaitState = if (w.id == "bad") WaitState.Failed(false, WaitWhy.FileGone) else WaitState.Failed(false, WaitWhy.FileGone)
        }
        val j = QueuedCreate(id = "req-0001", owner = "me", brief = "x", title = null, options = CreateOptions(), createdAt = 1, status = QueueStatus.Paused,
            files = List(20) { QueuedFile("f$it", serverId = "s$it") }, library = listOf("L1", "L2"), clips = listOf("C1"), waits = listOf(MediaWait(MediaWait.Kind.Whole, "bad")), phoneVideos = 24)
        val st = j.toPending(media).state as PendingVideo.State.VideosFailed
        assertEquals(1, st.count); assertEquals(WaitWhy.FileGone, st.why); assertEquals(23, st.staying)   // 20 photos + 2 library videos + 1 clip stay
        assertEquals("Skip it and make the video with the other 23", QueueWords.skipLine(st.count, st.staying))
        // two failed for two different reasons: no single reason is claimed
        val mixed = object : MediaSource { override fun state(w: MediaWait): WaitState = if (w.id == "a") WaitState.Failed(false, WaitWhy.FileGone) else WaitState.Failed(true, WaitWhy.Connection) }
        val two = j.copy(waits = listOf(MediaWait(MediaWait.Kind.Whole, "a"), MediaWait(MediaWait.Kind.Clip, "b"))).toPending(mixed).state as PendingVideo.State.VideosFailed
        assertEquals(2, two.count); assertNull(two.why); assertEquals(23, two.staying); assertTrue(two.canRetry)
    }
}
