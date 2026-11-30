package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Test

/**
 * R228 slice C: the runner takes a saved request from its last state to a started job: upload, exact price, Start (same id on every try). Kill and restart at every state, a changed price, a short balance,
 * an idempotent replay, the R205 waits. A fake API and a fake storage: no network, no spend.
 */
class LongVideoRunnerTest {
    private val api = FakeLvApi()
    private val storage = FakeStorage()
    private val store = MemoryLvStore()
    private val sched = RecordingScheduler()
    private var clock = 5_000_000L
    private var metered = false
    private var size = 25L
    private val started = mutableListOf<Pair<LvRequest, LvJob>>()

    private fun runner(): LvQueueRunner = LvQueueRunner(
        store, { api }, LvUploader({ api }, storage, { FakeSource(size) }, MemorySpeedStore(), now = { clock }, wait = {}, metered = { metered }),
        sched, now = { clock }, metered = { metered }, owner = { "me@example.com" }, onStarted = { r, j -> started += r to j },
    ).also { it.load() }

    private fun run(r: LvQueueRunner, id: String, force: Boolean = false) = runBlocking { r.run(id, force = force) }
    private fun job(name: String) = LvJob.fromJson(LvFixtures.obj(name))

    @Test fun `the tap saves first, then upload, exact price, Start - the happy path with the same id and the body of the design`() {
        val r = runner()
        val req = lvRequest(listOf(lvVideo("a", trim = LvTrim(1200.0, 4800.0), name = "Team offsite.mp4")), shown = 24).copy(targetSeconds = 300, language = "es", mixedLanguages = true)
        r.enqueue(req)
        assertEquals("saved before anything is sent", LvQueueState.Uploading, store.map[req.id]!!.state); assertTrue(api.log.isEmpty())
        assertEquals(listOf(RecordingScheduler.Plan(req.id, 0, true, false, false)), sched.plans)
        val res = run(r, req.id)
        assertEquals(LvRunResult.Started("5c88fb0f-51fb-5225-ac85-fd2e148017a1"), res)
        assertEquals(listOf("slot", "parts", "complete", "quote", "start"), api.log)
        assertEquals("the exact price is asked from the uploaded file with the trim", listOf(LvQuoteUpload("up1.mp4", LvTrim(1200.0, 4800.0))), api.quotes.single())
        val body = api.starts.single().toJson()
        assertEquals(req.id, body["client_request_id"]!!.jsonPrimitive.content)
        val v = body["videos"]!!.jsonArray.single().jsonObject
        assertEquals("up1.mp4", v["upload_id"]!!.jsonPrimitive.content); assertEquals("Team offsite.mp4", v["name"]!!.jsonPrimitive.content); assertEquals(4800.0, v["trim"]!!.jsonObject["end_s"]!!.jsonPrimitive.content.toDouble(), 0.0)
        assertEquals("The key decisions", body["prompt"]!!.jsonPrimitive.content); assertEquals(300, body["target_seconds"]!!.jsonPrimitive.content.toInt()); assertEquals("es", body["language"]!!.jsonPrimitive.content)
        assertEquals("true", body["mixed_languages"]!!.jsonPrimitive.content); assertEquals("android", body["ctx"]!!.jsonObject["platform"]!!.jsonPrimitive.content)
        assertEquals(LvQueueState.Started, store.map[req.id]!!.state); assertEquals("5c88fb0f-51fb-5225-ac85-fd2e148017a1", store.map[req.id]!!.jobId)
        assertEquals("the started hook got the job once (poster, notification poll)", 1, started.size)
    }

    @Test fun `target_seconds is sent only when the length chip was changed, an empty brief sends none`() {
        val r = runner(); val a = lvRequest().copy(prompt = ""); r.enqueue(a); run(r, a.id)
        val body = api.starts.single().toJson(); assertFalse(body.containsKey("target_seconds")); assertFalse(body.containsKey("prompt")); assertFalse(body.containsKey("language")); assertFalse(body.containsKey("mixed_languages"))
    }

    @Test fun `several videos upload one after another, then one quote and one Start`() {
        api.quoteFn = { FakeLvApi.quote(58) }
        val r = runner(); val req = lvRequest(listOf(lvVideo("a"), lvVideo("b"), lvVideo("c")), shown = 58); r.enqueue(req)
        assertTrue(run(r, req.id) is LvRunResult.Started)
        assertEquals(listOf("slot", "parts", "complete", "slot", "parts", "complete", "slot", "parts", "complete", "quote", "start"), api.log)
        assertEquals(listOf("up1.mp4", "up2.mp4", "up3.mp4"), api.starts.single().videos.map { it.uploadId })
    }

    @Test fun `a changed exact price waits for the person once, Continue starts, Stop removes the request and nothing was charged`() {
        api.quoteFn = { FakeLvApi.quote(25) }
        val r = runner(); val req = lvRequest(shown = 24); r.enqueue(req)
        assertEquals(LvRunResult.Waiting, run(r, req.id))
        val w = r.get(req.id)!!; assertEquals(LvQueueState.PriceChanged, w.state); assertEquals(25, w.newCredits); assertEquals(24, w.shownCredits); assertTrue(api.starts.isEmpty())
        assertEquals("asking again does nothing until the person answers", LvRunResult.Waiting, run(r, req.id))
        r.acceptPrice(req.id); assertTrue(run(r, req.id) is LvRunResult.Started); assertEquals(1, api.starts.size); assertEquals("the price is asked once", 1, api.quotes.size)
        // Stop on a changed price
        val r2 = runner(); val req2 = lvRequest(id = "lv-22222222-2222-3333-4444-555555555555", shown = 24); r2.enqueue(req2); run(r2, req2.id)
        r2.stop(req2.id); assertNull(store.map[req2.id]); assertNull(r2.get(req2.id)); assertEquals(1, api.starts.size)
    }

    @Test fun `a short balance after the upload keeps the upload, shows Get credits, and Start goes on after the top-up with the same id`() {
        var short = true
        api.startFn = { if (short) throw LvException(LvError.InsufficientCredits(10, 24, "This needs 24 credits and you have 10.")) else job("job_queued.json") }
        val r = runner(); val req = lvRequest(); r.enqueue(req)
        assertEquals(LvRunResult.Waiting, run(r, req.id))
        val w = r.get(req.id)!!; assertEquals(LvQueueState.WaitingCredits, w.state); assertEquals("up1.mp4", w.videos.single().uploadId); assertEquals("This needs 24 credits and you have 10.", w.failureMessage)
        val uploadsBefore = api.slots.size
        short = false; r.creditsAdded(req.id)
        assertTrue(run(r, req.id) is LvRunResult.Started)
        assertEquals("no second upload", uploadsBefore, api.slots.size); assertEquals(listOf(req.id, req.id), api.starts.map { it.clientRequestId })
    }

    @Test fun `coming back to the app tries Start again for a request that waited for credits`() {
        var short = true
        api.startFn = { if (short) throw LvException(LvError.FreeNotAvailable(5, 24, "x")) else job("job_queued.json") }
        val r = runner(); val req = lvRequest(); r.enqueue(req); run(r, req.id)
        short = false
        assertEquals("the app opened: it is one to carry on", listOf(req.id), r.resumeAll())
        assertTrue(run(r, req.id) is LvRunResult.Started)
    }

    @Test fun `a replay after a kill between the server accepting Start and the phone saving it starts one job only`() {
        // the server created the job, the phone died before it saved Started
        val first = runner(); val req = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting); store.save(req); first.load()
        api.startFn = { throw CancellationException("killed after the server answered") }
        try { run(first, req.id); fail("killed") } catch (e: CancellationException) { }
        assertEquals(LvQueueState.Starting, store.map[req.id]!!.state)
        // restart: the same request id goes again, the server answers duplicate:true with the first job
        api.startFn = { job("job_queued.json").copy(duplicate = true) }
        val second = runner()
        assertTrue(run(second, req.id) is LvRunResult.Started)
        assertEquals("the same id both times", listOf(req.id, req.id), api.starts.map { it.clientRequestId })
        assertEquals(1, started.size); assertEquals(LvQueueState.Started, store.map[req.id]!!.state)
        // a third run after Started never calls Start again
        assertTrue(run(runner(), req.id) is LvRunResult.Started); assertEquals(2, api.starts.size)
    }

    @Test fun `a kill at each state continues from the saved state`() {
        // Uploading with parts kept: only what is left is sent
        val kept = lvVideo("a").copy(slotId = "up9.mp4", partSize = 10L, etags = mapOf(1 to "etag-1", 2 to "etag-2"), slotAt = clock, sent = 20L)
        val up = lvRequest(listOf(kept)); store.save(up)
        val r = runner(); assertTrue(run(r, up.id) is LvRunResult.Started)
        assertEquals("only part 3 was sent", listOf(20L), storage.puts.map { it.second }); assertEquals(0, api.slots.size)
        // Quoting
        val q = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Quoting, id = "lv-aaaaaaaa-0000-0000-0000-000000000001"); store.save(q)
        val before = api.log.size; assertTrue(run(runner(), q.id) is LvRunResult.Started); assertEquals(listOf("quote", "start"), api.log.drop(before))
        // Starting
        val s = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting, id = "lv-aaaaaaaa-0000-0000-0000-000000000002"); store.save(s)
        val b2 = api.log.size; assertTrue(run(runner(), s.id) is LvRunResult.Started); assertEquals(listOf("start"), api.log.drop(b2))
        // WaitingWifi on Wi-Fi: carries on; on mobile data: waits
        val w = lvRequest(listOf(lvVideo("a")), state = LvQueueState.WaitingWifi, wifiOnly = true, id = "lv-aaaaaaaa-0000-0000-0000-000000000003"); store.save(w)
        metered = true; assertEquals(LvRunResult.Waiting, run(runner(), w.id)); assertEquals(listOf(RecordingScheduler.Plan(w.id, 0, false, false, true)), sched.plans.filter { it.id == w.id }.takeLast(1))
        metered = false; assertTrue(run(runner(), w.id) is LvRunResult.Started)
    }

    @Test fun `a lost connection never fails a request, the R205 waits grow, the same id is tried again`() {
        var offline = 3
        api.startFn = { if (offline-- > 0) throw LvException(LvError.Network) else job("job_queued.json") }
        val r = runner(); val req = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting); store.save(req); r.load()
        assertEquals(LvRunResult.Retry(15_000), run(r, req.id, force = true)); assertEquals(LvRunResult.Retry(30_000), run(r, req.id, force = true)); assertEquals(LvRunResult.Retry(60_000), run(r, req.id, force = true))
        assertEquals("the next try is planned for the system's work", 3, sched.plans.count { it.delayMs > 0 })
        assertTrue(run(r, req.id, force = true) is LvRunResult.Started); assertEquals(0, store.map[req.id]!!.attempts)
        assertEquals("a run before the planned time waits", LvRunResult.Retry(15_000), run(runner().also { store.save(lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting, id = "lv-bbbbbbbb-0000-0000-0000-000000000001").copy(attempts = 1, nextAttemptAt = clock + 15_000)); it.load() }, "lv-bbbbbbbb-0000-0000-0000-000000000001"))
    }

    @Test fun `a server that keeps failing ends the request after 12 tries with Try again, a rule refusal ends it at once`() {
        api.startFn = { throw LvException(LvError.Server("boom")) }
        val r = runner(); val req = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting); store.save(req); r.load()
        var last: LvRunResult = LvRunResult.Waiting
        repeat(13) { last = run(r, req.id, force = true) }
        assertEquals(LvRunResult.Failed, last); assertEquals("server", r.get(req.id)!!.failureCode); assertEquals("up1.mp4", r.get(req.id)!!.videos.single().uploadId)
        // Try again with the same request: Start is tried again with the same id (a refused Start created no job)
        api.startFn = { job("job_queued.json") }; r.retryStart(req.id); assertTrue(run(r, req.id, force = true) is LvRunResult.Started)
        // a refusal of the rules
        api.startFn = { throw LvException(LvError.PlanNoLongVideo("pro", "Pro includes them.")) }
        val r2 = runner(); val q = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting, id = "lv-cccccccc-0000-0000-0000-000000000001"); store.save(q); r2.load()
        assertEquals(LvRunResult.Failed, run(r2, q.id)); assertEquals("plan_no_long_video", r2.get(q.id)!!.failureCode); assertEquals("Pro includes them.", r2.get(q.id)!!.failureMessage)
    }

    @Test fun `the daily limit keeps the upload and says when, the clock passing allows Try again`() {
        api.startFn = { throw LvException(LvError.DailyLimit(2, "free", "2026-11-30T00:00:00Z", 41230, "You have started 2 long summaries today.")) }
        val r = runner(); val req = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting); store.save(req); r.load()
        assertEquals(LvRunResult.Failed, run(r, req.id))
        val f = r.get(req.id)!!; assertEquals("daily_limit", f.failureCode); assertEquals(clock + 41_230_000L, f.failureUntilMs); assertEquals("up1.mp4", f.videos.single().uploadId)
        api.startFn = { job("job_queued.json") }; r.retryStart(req.id)
        assertTrue(run(r, req.id) is LvRunResult.Started)
    }

    @Test fun `a quote that says over the limit ends the request for the person, the upload kept`() {
        api.quoteFn = { FakeLvApi.quote(40, ok = false) }
        val r = runner(); val req = lvRequest(); r.enqueue(req)
        assertEquals(LvRunResult.Failed, run(r, req.id)); assertEquals("plan_limit", r.get(req.id)!!.failureCode); assertEquals("up1.mp4", r.get(req.id)!!.videos.single().uploadId)
        // a new trim asks the exact price again from the same upload, and the shown price follows what the Trim screen showed
        api.quoteFn = { FakeLvApi.quote(12) }
        r.retrim(req.id, "a", LvTrim(0.0, 1800.0), 12)
        assertTrue(run(r, req.id) is LvRunResult.Started); assertEquals(LvTrim(0.0, 1800.0), api.quotes.last().single().trim); assertEquals(LvTrim(0.0, 1800.0), api.starts.single().videos.single().trim); assertEquals(1, api.slots.size)
    }

    @Test fun `a request that is not on this phone's account is ignored, sign-out ends a run without losing the request`() {
        val mine = lvRequest(); val other = lvRequest(id = "lv-dddddddd-0000-0000-0000-000000000001").copy(owner = "someone@else.com")
        store.save(mine); store.save(other)
        assertEquals(listOf(mine.id), runner().requests.value.map { it.id })
        api.slotFn = { throw LvException(LvError.SignIn) }
        val r = runner(); assertEquals(LvRunResult.SignedOut, run(r, mine.id)); assertNotNull(r.get(mine.id)); assertEquals(LvQueueState.Uploading, r.get(mine.id)!!.state)
    }

    @Test fun `the source gone from the phone is a failure of its own, Upload again starts over`() {
        val r = LvQueueRunner(store, { api }, LvUploader({ api }, storage, { null }, null, now = { clock }, wait = {}), sched, now = { clock }).also { it.load() }
        val req = lvRequest(); r.enqueue(req)
        assertEquals(LvRunResult.Failed, run(r, req.id)); assertEquals("file_gone", r.get(req.id)!!.failureCode)
        assertEquals("a file that is gone cannot be uploaded again by itself", LvQueueState.Failed, r.get(req.id)!!.state)
    }

    @Test fun `Stop while Start is in flight stops the job that was just created`() {
        val r = runner(); val req = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting); store.save(req); r.load()
        api.startFn = { r.stop(req.id); job("job_queued.json") }
        assertEquals(LvRunResult.Gone, run(r, req.id)); assertEquals(listOf("5c88fb0f-51fb-5225-ac85-fd2e148017a1" to false), api.cancels)
    }

    @Test fun `Try again of an unknown failure is a NEW Start with a NEW id for the same uploads`() {
        val r = runner(); val started = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Started).copy(jobId = "job-1"); store.save(started); r.load()
        val fresh = r.tryAgain(started.id, "lv-eeeeeeee-0000-0000-0000-000000000001")!!
        assertEquals(LvQueueState.Starting, fresh.state); assertNull(fresh.jobId); assertNull(r.get(started.id)); assertEquals("up1.mp4", fresh.videos.single().uploadId)
        assertTrue(run(r, fresh.id) is LvRunResult.Started); assertEquals("lv-eeeeeeee-0000-0000-0000-000000000001", api.starts.single().clientRequestId)
    }

    @Test fun `two runs of one request never overlap`() {
        val r = runner(); val req = lvRequest(listOf(lvVideo("a", "up1.mp4")), state = LvQueueState.Starting); store.save(req); r.load()
        var inner: LvRunResult? = null
        api.startFn = { inner = run(r, req.id); job("job_queued.json") }
        assertTrue(run(r, req.id) is LvRunResult.Started); assertEquals(LvRunResult.Busy, inner); assertEquals(1, api.starts.size)
    }

    @Test fun `clearing everything (account deletion) removes the saved requests and cancels their work`() {
        val r = runner(); val a = lvRequest().copy(jobId = "job-1", state = LvQueueState.Started); store.save(a); r.load()
        r.clearAll(); assertTrue(store.map.isEmpty()); assertTrue(r.requests.value.isEmpty()); assertEquals(listOf(a.id), sched.cancelled); assertEquals(listOf("job-1"), sched.notifyCancelled)
    }

    // ---- the notification decision (Firebase is not set up)

    @Test fun `the notification poll is planned at the p90 and decides from one answer`() {
        assertEquals(503_000L, LvNotifyPlan.firstDelayMs(job("job_queued.json")))
        assertEquals("never under a minute", 60_000L, LvNotifyPlan.firstDelayMs(job("job_queued.json").copy(etaP90 = 5)))
        val running = job("job_running_chunks.json"); val done = job("job_done.json"); val blocked = job("job_failed_blocked.json"); val cancelled = job("job_cancelled.json"); val degraded = job("job_degraded.json")
        fun d(j: LvJob?, e: LvError? = null, wanted: Boolean = true, permitted: Boolean = true, visible: Boolean = false, attempt: Int = 1) = LvNotifyPlan.decide(j, e, wanted, permitted, visible, attempt)
        assertEquals(LvNotifyPlan.Decision.Post(LvNotifyPlan.Kind.Ready), d(done)); assertEquals(LvNotifyPlan.Decision.Post(LvNotifyPlan.Kind.Ready), d(degraded))
        assertEquals(LvNotifyPlan.Decision.Post(LvNotifyPlan.Kind.Failed), d(blocked))
        assertEquals("the person stopped it themselves", LvNotifyPlan.Decision.Nothing_, d(cancelled))
        assertEquals(LvNotifyPlan.Decision.Silent, d(done, wanted = false)); assertEquals(LvNotifyPlan.Decision.Silent, d(done, permitted = false)); assertEquals("the app shows it itself", LvNotifyPlan.Decision.Silent, d(done, visible = true))
        assertEquals(LvNotifyPlan.Decision.Retry(300_000), d(running)); assertEquals("12 looks, then it stops", LvNotifyPlan.Decision.Nothing_, d(running, attempt = 12))
        assertEquals(LvNotifyPlan.Decision.Retry(300_000), d(null, LvError.Network)); assertEquals(LvNotifyPlan.Decision.Retry(300_000), d(null, LvError.Server()))
        assertEquals(LvNotifyPlan.Decision.Nothing_, d(null, LvError.SignIn)); assertEquals(LvNotifyPlan.Decision.Nothing_, d(null, LvError.NotFound("gone"))); assertEquals(LvNotifyPlan.Decision.Nothing_, d(null, LvError.Network, attempt = 12))
    }
}
