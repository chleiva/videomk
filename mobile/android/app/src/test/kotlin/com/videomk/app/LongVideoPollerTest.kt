package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Test

/** R228 slice A: the polling plan on a simulated clock (docs/LONG_VIDEO_APP_BUILD_PLAN_2026-11-29.md section 5). */
@OptIn(ExperimentalCoroutinesApi::class)
class LongVideoPollerTest {
    private val cases = LvFixtures.obj("cases.json")["poll_plan"]!!.jsonObject
    private fun job(name: String) = LvJob.fromJson(LvFixtures.obj(name))

    @Test fun `the plan is 5 s for 30 s, 10 s to 5 minutes, then 15 s, with 10 percent jitter`() {
        for (r in cases["intervals_ms"]!!.jsonArray.map { it.jsonArray }) assertEquals("at ${r[0]}", r[1].jsonPrimitive.content.toLong(), LvPollPlan.interval(r[0].jsonPrimitive.content.toLong()))
        assertEquals(4_500L, LvPollPlan.jittered(5_000, 0.0)); assertEquals(5_000L, LvPollPlan.jittered(5_000, 0.5)); assertEquals(5_499L, LvPollPlan.jittered(5_000, 0.9999))
        for (r in cases["failure_delays_s"]!!.jsonArray.map { it.jsonArray }) assertEquals(r[1].jsonPrimitive.content.toLong() * 1000, LvPollPlan.failureDelay(r[0].jsonPrimitive.content.toInt()))
        for (r in cases["retry_after_wins_s"]!!.jsonArray.map { it.jsonArray }) assertEquals(r[2].jsonPrimitive.content.toLong() * 1000, LvPollPlan.failureDelay(r[0].jsonPrimitive.content.toInt(), r[1].jsonPrimitive.content.toInt()))
        assertEquals(cases["reconnecting_after"]!!.jsonPrimitive.content.toInt(), LvPollPlan.RECONNECTING_AFTER); assertEquals(cases["give_up_after_ms"]!!.jsonPrimitive.content.toLong(), LvPollPlan.GIVE_UP_AFTER_MS)
    }

    /** An API that answers [steps] in order (a job, or a failure), the last one for ever; every call is logged with the virtual time. */
    private class Script(val scope: TestScope, val steps: List<() -> LvJob>) : LongVideoApi by NoApi {
        val calls = mutableListOf<Long>()
        override suspend fun job(id: String): LvJob { calls += scope.currentTime; return steps[minOf(calls.size - 1, steps.size - 1)]() }
    }

    private object NoApi : LongVideoApi {
        override suspend fun quote(videos: List<LvFacts>, targetSeconds: Int?) = error("no")
        override suspend fun quoteUploaded(videos: List<LvQuoteUpload>, targetSeconds: Int?) = error("no")
        override suspend fun uploadSlot(sizeBytes: Long, contentType: String, multipart: Boolean) = error("no")
        override suspend fun partUrls(uploadId: String, partNumbers: List<Int>) = error("no")
        override suspend fun completeUpload(uploadId: String, parts: List<LvDonePart>) = error("no")
        override suspend fun start(request: LvStartRequest) = error("no")
        override suspend fun job(id: String) = error("no")
        override suspend fun list(limit: Int, cursor: String?) = error("no")
        override suspend fun cancel(id: String, deleteOriginals: Boolean) = error("no")
        override suspend fun resume(id: String) = error("no")
    }

    private fun TestScope.poller(api: LongVideoApi, states: MutableList<LvPollState>) = LvPoller(api, "j1", now = { currentTime }, random01 = { 0.5 }, onState = { states += it })

    @Test fun `it polls at once, every 5 s for 30 s, every 10 s until 5 minutes, then every 15 s, and stops at the terminal status for good`() = runTest {
        val running = job("job_running_chunks.json"); val done = job("job_done.json")
        val api = Script(this, List(60) { { running } } + listOf({ done }))
        val states = mutableListOf<LvPollState>()
        var stop: LvStop? = null
        backgroundScope.launch { stop = poller(api, states).run() }
        advanceTimeBy(29_999); runCurrent()
        assertEquals(listOf(0L, 5_000L, 10_000L, 15_000L, 20_000L, 25_000L), api.calls)
        advanceTimeBy(1 + 20_000); runCurrent()
        assertEquals("then 10 s apart", listOf(30_000L, 40_000L, 50_000L), api.calls.filter { it in 30_000L..50_000L })
        advanceTimeBy(300_000 - 50_000 - 1); runCurrent()
        assertEquals("every call inside the 30 s to 5 min band is 10 s after the one before", 10_000L, api.calls.filter { it in 30_000L until 300_000L }.zipWithNext { a, b -> b - a }.toSet().single())
        advanceTimeBy(1); advanceTimeBy(45_000); runCurrent()
        assertEquals("after 5 minutes 15 s apart", listOf(300_000L, 315_000L, 330_000L, 345_000L), api.calls.filter { it >= 300_000L })
        while (stop == null && currentTime < 2_000_000) { advanceTimeBy(15_000); runCurrent() }
        assertEquals(LvStop.Terminal, stop); assertEquals("done", states.last().job!!.status)
        val n = api.calls.size
        advanceTimeBy(600_000); runCurrent()
        assertEquals("never polled again after the terminal status", n, api.calls.size)
    }

    @Test fun `two failed polls in a row say Reconnecting, the waits are 15, 30 and 60 s, one good answer clears it and the job is never red`() = runTest {
        val running = job("job_running_chunks.json")
        val boom = { throw LvException(LvError.Network) }
        val api = Script(this, listOf({ running }, boom, boom, boom, boom, { running }))
        val states = mutableListOf<LvPollState>()
        backgroundScope.launch { poller(api, states).run() }
        advanceTimeBy(5_000 + 15_000 + 30_000 + 60_000 + 60_000 + 1); runCurrent()
        assertEquals(listOf(0L, 5_000L, 20_000L, 50_000L, 110_000L, 170_000L), api.calls)
        val failed = states.filter { it.problem != null }
        assertFalse("one failure is not shown yet", failed[0].reconnecting); assertTrue("the second is", failed[1].reconnecting); assertTrue(failed.all { it.problem === LvError.Network })
        assertTrue("a failed poll keeps the last job on screen", failed.all { it.job?.status == "running" })
        assertFalse("a good answer clears the line", states.last().reconnecting); assertNull(states.last().problem)
        assertTrue("never a terminal job from failures", states.none { it.job?.terminal == true })
    }

    @Test fun `a 429 honours Retry-After when it is longer than the step`() = runTest {
        val running = job("job_running_chunks.json")
        val api = Script(this, listOf({ throw LvException(LvError.Server(null, 90)) }, { running }))
        backgroundScope.launch { poller(api, mutableListOf()).run() }
        advanceTimeBy(89_999); runCurrent(); assertEquals(listOf(0L), api.calls)
        advanceTimeBy(1); runCurrent(); assertEquals(listOf(0L, 90_000L), api.calls)
    }

    @Test fun `sign-in ends it and a 404 ends it, with their reasons`() = runTest {
        val s1 = mutableListOf<LvPollState>(); var r1: LvStop? = null
        backgroundScope.launch { r1 = poller(Script(this@runTest, listOf({ throw LvException(LvError.SignIn) })), s1).run() }; runCurrent()
        assertEquals(LvStop.SignIn, r1); assertEquals(LvStop.SignIn, s1.last().stopped)
        val s2 = mutableListOf<LvPollState>(); var r2: LvStop? = null
        backgroundScope.launch { r2 = poller(Script(this@runTest, listOf({ throw LvException(LvError.NotFound("We could not find this video.")) })), s2).run() }; runCurrent()
        assertEquals(LvStop.NotFound, r2); assertEquals("We could not find this video.", s2.last().problem!!.message)
    }

    @Test fun `after 15 minutes of failures it stops with the connection line and Try again polls again`() = runTest {
        val running = job("job_running_chunks.json")
        var failing = true
        val api = Script(this, List(1) { { if (failing) throw LvException(LvError.Server()) else running } })
        val calls = api.calls
        val states = mutableListOf<LvPollState>(); var stop: LvStop? = null
        val p = poller(api, states)
        backgroundScope.launch { stop = p.run() }
        advanceTimeBy(16 * 60_000); runCurrent()
        assertEquals(LvStop.GaveUp, stop); assertEquals(LvStop.GaveUp, states.last().stopped); assertTrue(states.last().problem is LvError.Server)
        val before = calls.size
        advanceTimeBy(5 * 60_000); runCurrent(); assertEquals("it stays stopped (the job goes on, on the server)", before, calls.size)
        failing = false; stop = null
        backgroundScope.launch { stop = p.run() }; runCurrent()
        assertEquals("Try again polls at once", before + 1, calls.size); assertFalse(states.last().reconnecting)
        advanceTimeBy(5_000); runCurrent(); assertEquals(before + 2, calls.size)
    }

    @Test fun `in the background the timer stops, and on return one poll at once starts the schedule from the top`() = runTest {
        val running = job("job_running_chunks.json")
        val api = Script(this, List(100) { { running } })
        val p = poller(api, mutableListOf())
        backgroundScope.launch { p.run() }
        advanceTimeBy(60_000); runCurrent()
        val sofar = api.calls.size
        assertTrue(sofar >= 8)
        p.setForeground(false); runCurrent()
        advanceTimeBy(10 * 60_000); runCurrent()
        assertEquals("no polling while the app is not on screen", sofar, api.calls.size)
        val back = currentTime
        p.setForeground(true); runCurrent()
        assertEquals("one poll immediately on return", sofar + 1, api.calls.size); assertEquals(back, api.calls.last())
        advanceTimeBy(5_000); runCurrent()
        assertEquals("then the schedule from the top: 5 s", sofar + 2, api.calls.size); assertEquals(back + 5_000, api.calls.last())
        // going to the background while a wait is running cancels the wait
        p.setForeground(false); runCurrent(); advanceTimeBy(60_000); runCurrent()
        assertEquals(sofar + 2, api.calls.size)
    }
}
