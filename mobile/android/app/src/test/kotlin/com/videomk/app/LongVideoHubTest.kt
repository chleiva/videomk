package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.*
import org.junit.Test

/**
 * R228 slice C: the hub on a virtual clock: it polls a started job to its end and then never again, polls only while the app is on screen, lets a finished request go, follows a Continue,
 * pages the list, reads the result with fresh links. A fake API, no network, no spend.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class LongVideoHubTest {
    private val api = FakeLvApi()
    private val store = MemoryLvStore()
    private val sched = RecordingScheduler()
    private val jobId = "5c88fb0f-51fb-5225-ac85-fd2e148017a1"
    private fun job(name: String) = LvJob.fromJson(LvFixtures.obj(name)).let { if (it.id.startsWith("5c88")) it else it.copy(id = jobId) }
    private fun started(id: String = "lv-11111111-2222-3333-4444-555555555555") = lvRequest(listOf(lvVideo("a", "up1.mp4", name = "Offsite.mp4").copy(poster = "/p/a.jpg")), state = LvQueueState.Started, id = id).copy(jobId = jobId)

    private fun TestScope.hub(docs: LvDocFetcher = LvDocFetcher { null }, posters: LvPosters = LvPosters.None): LvHub {
        val runner = LvQueueRunner(store, { api }, LvUploader({ api }, FakeStorage(), { FakeSource(25) }, null, now = { currentTime }, wait = {}), sched, now = { currentTime })
        return LvHub(backgroundScope, { api }, runner, now = { currentTime }, docs = docs, posters = posters, scheduler = sched, random01 = { 0.5 })
    }

    @Test fun `a started job is polled at once, every 5 s, then it ends and is never polled again, the request goes and the notification work is cancelled`() = runTest {
        store.save(started())
        val running = job("job_running_chunks.json"); val done = job("job_done.json")
        var n = 0
        api.jobFn = { if (++n < 4) running else done }
        val h = hub(); h.start(); runCurrent()
        assertEquals(1, api.log.count { it == "job" }); assertEquals(LvPhase.Running, h.card(jobId)!!.phase)
        advanceTimeBy(15_001); runCurrent()
        assertEquals(4, api.log.count { it == "job" }); assertEquals(LvPhase.Done, h.card(jobId)!!.phase)
        assertEquals("the request is let go once the job ended well", emptyList<LvRequest>(), h.runner.requests.value); assertTrue(store.map.isEmpty())
        assertEquals(listOf(jobId), sched.notifyCancelled); assertEquals(1, h.state.value.ended); assertEquals(jobId, h.state.value.lastEnded!!.id)
        val calls = api.log.count { it == "job" }; advanceTimeBy(10 * 60_000); runCurrent()
        assertEquals("terminal: never again", calls, api.log.count { it == "job" })
    }

    @Test fun `a screen opened with the request id stays on its summary when the request is let go and only the job remains`() = runTest {
        val r = started(); store.save(r); api.jobFn = { job("job_done.json") }
        val h = hub(); h.start(); runCurrent()
        assertTrue(h.runner.requests.value.isEmpty())
        val c = h.state.value.find(r.id)!!; assertEquals(jobId, c.jobId); assertEquals(LvPhase.Done, c.phase); assertEquals(jobId, h.card(r.id)!!.jobId); assertEquals(jobId, h.state.value.find(jobId)!!.jobId)
    }

    @Test fun `nothing is polled while the app is not on screen, and coming back polls at once`() = runTest {
        store.save(started()); val running = job("job_running_chunks.json"); api.jobFn = { running }
        val h = hub(); h.start(); runCurrent()
        h.onBackground(); runCurrent(); val before = api.log.count { it == "job" }
        advanceTimeBy(5 * 60_000); runCurrent()
        assertEquals(before, api.log.count { it == "job" })
        h.onForeground(); runCurrent()
        assertEquals(before + 1, api.log.count { it == "job" })
    }

    @Test fun `a failure the person can retry keeps its request, every other end lets it go`() = runTest {
        store.save(started()); api.jobFn = { job("job_failed_try_again.json").copy(id = jobId) }
        val h = hub(); h.start(); runCurrent()
        assertEquals("kept for Try again", 1, h.runner.requests.value.size); assertEquals(LvPhase.Failed, h.card(jobId)!!.phase)
        val view = h.failureOf(h.card(jobId)!!)!!; assertEquals(LvAction.TryAgain, view.primary)
        // Try again: a new Start with a new id for the same uploads
        api.startFn = { job("job_queued.json") }
        assertTrue(h.tryAgain(h.card(jobId)!!)); runCurrent()
        assertEquals(1, api.starts.size); assertNotEquals("lv-11111111-2222-3333-4444-555555555555", api.starts.single().clientRequestId); assertEquals("up1.mp4", api.starts.single().videos.single().uploadId)
    }

    @Test fun `a safety stop lets the request go at once and offers no retry`() = runTest {
        store.save(started()); api.jobFn = { job("job_failed_blocked.json").copy(id = jobId) }
        val h = hub(); h.start(); runCurrent()
        assertTrue(h.runner.requests.value.isEmpty()); val v = h.failureOf(h.card(jobId)!!)!!
        assertEquals(LvAction.ChooseAnother, v.primary); assertFalse(v.primary == LvAction.TryAgain || v.primary == LvAction.Continue)
    }

    @Test fun `Continue resumes a temporary failure and the job is followed again to its end`() = runTest {
        store.save(started()); var phase = 0
        api.jobFn = { if (phase == 0) job("job_failed_continue.json").copy(id = jobId) else if (phase == 1) job("job_running_chunks.json").copy(id = jobId) else job("job_done.json") }
        api.resumeFn = { phase = 1; job("job_queued.json") }
        val h = hub(); h.start(); runCurrent()
        assertEquals(LvAction.Continue, h.failureOf(h.card(jobId)!!)!!.primary)
        assertNull(h.continueJob(jobId)); runCurrent()
        assertTrue(api.log.contains("resume")); assertTrue(h.card(jobId)!!.active)
        phase = 2; advanceTimeBy(30_000); runCurrent()
        assertEquals(LvPhase.Done, h.card(jobId)!!.phase)
        // a refusal comes back as its class, with the server's sentence
        api.resumeFn = { throw LvException(LvError.InsufficientCredits(3, 24, "This needs 24 credits and you have 3.")) }
        assertEquals("This needs 24 credits and you have 3.", h.continueJob(jobId)!!.message)
        api.resumeFn = { throw LvException(LvError.StillSettling("A moment, try again.")) }; assertTrue(h.continueJob(jobId) is LvError.StillSettling)
    }

    @Test fun `Stop this summary cancels on the server and the job ends as cancelled with the server's sentence`() = runTest {
        store.save(started()); api.jobFn = { job("job_running_chunks.json").copy(id = jobId, canCancel = true) }
        api.cancelFn = { _, _ -> job("job_cancelled.json").copy(id = jobId) }
        val h = hub(); h.start(); runCurrent()
        assertTrue(h.card(jobId)!!.stoppable)
        assertNull(h.cancelJob(jobId, deleteOriginals = true)); runCurrent()
        assertEquals(listOf(jobId to true), api.cancels); assertEquals(LvPhase.Cancelled, h.card(jobId)!!.phase)
        assertEquals(LvAction.ChooseAnother, h.failureOf(h.card(jobId)!!)!!.primary)
        assertTrue("a cancel that raced a finish comes back as its class", run { api.cancelFn = { _, _ -> throw LvException(LvError.NotAllowedNow("not_running", null, "It is not running.")) }; runBlockingCancel(h) is LvError.NotAllowedNow })
    }

    private suspend fun runBlockingCancel(h: LvHub) = h.cancelJob(jobId, false)

    @Test fun `the list fills the cards, loads the next page, and a running item of another phone gets polled`() = runTest {
        val p1 = LvListPage.fromJson(LvFixtures.obj("list_page1.json"))
        api.listFn = { _, c -> if (c == null) p1 else LvListPage(emptyList(), null, 20) }
        api.jobFn = { id -> p1.items.first { it.id == id } }
        val h = hub(); h.start(); runCurrent(); h.refreshList(); runCurrent()
        assertEquals(p1.items.size, h.state.value.cards.size); assertTrue(h.state.value.list.hasMore)
        assertTrue("the running item of the list is followed", api.log.contains("job"))
        h.loadMore(); assertFalse(h.state.value.list.hasMore)
        assertEquals("the last card says nothing about the other items", p1.items.size, h.state.value.cards.size)
    }

    @Test fun `the result is read once per job, and an expired link asks for fresh ones before reading again`() = runTest {
        store.save(started().copy(jobId = jobId)); val done = job("job_done.json")
        api.jobFn = { done }
        val text = LvFixtures.text("result_doc_2h.json")
        val asked = mutableListOf<String>(); var firstFails = true
        val h = hub(docs = { url -> asked += url; if (firstFails) { firstFails = false; null } else text })
        h.start(); runCurrent(); val before = api.log.count { it == "job" }
        h.loadResult(jobId)
        assertEquals(2, asked.size); assertEquals("one fresh read of the job between the two tries", before + 1, api.log.count { it == "job" })
        val docs = h.state.value.results[jobId]!!.docs; assertEquals(14, docs["v1"]!!.moments.size)
        h.loadResult(jobId); assertEquals("not read twice", 2, asked.size)
    }

    @Test fun `the poster of a finished summary is adopted by the job id, a request with the server's end is not kept`() = runTest {
        store.save(started()); api.jobFn = { job("job_done.json") }
        val adopted = mutableListOf<Pair<String?, String>>()
        val h = hub(posters = object : LvPosters { override fun forJob(jobId: String): String? = null; override fun adopt(path: String?, jobId: String) { adopted += path to jobId } })
        h.start(); runCurrent()
        assertEquals(listOf<Pair<String?, String>>("/p/a.jpg" to jobId), adopted)
    }

    @Test fun `a request that waits for the person shows as a card with its phase, Stop removes it`() = runTest {
        store.save(lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.PriceChanged).copy(newCredits = 25))
        val h = hub(); h.start(); runCurrent()
        val c = h.state.value.cards.single(); assertEquals(LvPhase.PriceChanged, c.phase); assertEquals(25, c.credits)
        h.stopUpload(c.requestId!!); runCurrent(); assertTrue(h.state.value.cards.isEmpty()); assertTrue(store.map.isEmpty())
    }
}
