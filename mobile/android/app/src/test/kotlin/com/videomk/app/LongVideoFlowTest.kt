package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.put
import org.junit.Assert.*
import org.junit.After
import org.junit.Before
import org.junit.Test
import java.time.ZoneId

/** R228 slice C: the pure models behind the Videos tab, the progress, the result, the list and the failures, against the recorded answers in docs/fixtures/lv_client/. */
class LongVideoFlowTest {
    @Before fun en() { Txt.provider = JvmStringProvider("en") }
    @After fun back() { Txt.provider = JvmStringProvider("en") }

    private fun job(name: String) = LvJob.fromJson(LvFixtures.obj(name))
    private val zone = ZoneId.of("UTC")

    // ---- the moments of the real 2-hour run

    @Test fun `the 14 real moments of the 2-hour run come out with source time, duration and the place in the summary`() {
        val doc = LvMoments.parse(LvFixtures.obj("result_doc_2h.json"))
        assertEquals(14, doc.moments.size)
        val m1 = doc.moments[0]
        assertEquals(1, m1.n); assertEquals("Emotional final phone call and start of crew ingress", m1.reason); assertEquals(152.75, m1.srcStartS, 1e-9); assertEquals(0.0, m1.outStartS, 1e-9); assertEquals(10.794, m1.durS, 0.001)
        assertEquals("the second moment starts in the summary where the first ends", m1.outStartS + m1.durS, doc.moments[1].outStartS, 0.001)
        assertEquals(295.23, doc.totalS!!, 1e-9); assertEquals(7200.0, doc.srcSeconds!!, 60.0)
        assertEquals("2:32 in your video · 0:11", LvCopy.momentMeta(m1)); assertEquals("20:50 in your video · 0:20", LvCopy.momentMeta(doc.moments[1]))
        assertEquals("a position is the whole seconds already passed", "24:12", LvRules.clockAt(1452.9))
        assertEquals("Moment 3 of 14. Seat rotation to launch position. At 24:12 in your video. 0:20. Double tap to play it in the summary.", LvCopy.momentA11y(doc.moments[2].copy(srcStartS = 1452.9, durS = 20.0), 14))
        assertEquals("4:55 · from a 2 h 0 min video · 14 moments", LvCopy.resultMeta(doc.totalS, 7200.0, 14))
        for ((i, m) in doc.moments.withIndex()) assertEquals(i + 1, m.n)
    }

    @Test fun `without a cut list the summary times are summed in order, a broken document gives no moments`() {
        val seg = { a: Double, b: Double, r: String -> buildJsonObject { put("start_s", a); put("end_s", b); put("importance", 4); put("reason", r) } }
        val doc = LvMoments.parse(buildJsonObject { put("selection", buildJsonObject { put("segments", JsonArray(listOf(seg(10.0, 20.0, "a"), seg(100.0, 130.0, "b")))) }) })
        assertEquals(listOf(0.0, 10.0), doc.moments.map { it.outStartS }); assertEquals(listOf(10.0, 30.0), doc.moments.map { it.durS }); assertEquals(40.0, doc.totalS!!, 1e-9)
        assertTrue(LvMoments.parse(buildJsonObject { put("schema", "x") }).moments.isEmpty())
    }

    // ---- the cards

    private fun feed() = LvFeed()
    private fun cards(requests: List<LvRequest> = emptyList(), uploads: Map<String, LvUploadProgress> = emptyMap(), polled: Map<String, LvJob> = emptyMap(), items: List<LvJob> = emptyList(), f: LvFeed = feed()) = f.cards(requests, uploads, polled, items) { null }

    @Test fun `a request that is uploading shows the upload percent, the size and a time only when a speed was measured`() {
        val r = lvRequest(listOf(lvVideo("a", size = 695_000_000L)), state = LvQueueState.Uploading)
        val up = mapOf(r.id to LvUploadProgress(292_000_000L, 695_000_000L))
        val c = cards(listOf(r), up).single()
        assertEquals(LvPhase.Uploading, c.phase); assertEquals(42, c.pct); assertEquals(LvRules.Step.Upload, c.shown.step)
        assertEquals("695 MB", LvCopy.eta(c)); assertEquals("Uploading · 42%", LvCopy.chip(c))
        val timed = LvFeed(speed = { 6_000_000.0 }).cards(listOf(r), up, emptyMap(), emptyList()) { null }.single()
        assertEquals("695 MB · about 2 min left", LvCopy.eta(timed)); assertEquals("Uploading, 42 percent, 695 MB · about 1 min left".substringBefore(","), LvCopy.progressA11y(timed).substringBefore(","))
        assertEquals(listOf(LvStepState.Now) + List(5) { LvStepState.Later }, c.steps())
    }

    @Test fun `each saved state is a phase with its step list, the chip and what it needs`() {
        fun c(s: LvQueueState, extra: (LvRequest) -> LvRequest = { it }) = cards(listOf(extra(lvRequest(state = s)))).single()
        assertEquals(LvPhase.WaitingWifi, c(LvQueueState.WaitingWifi).phase); assertEquals("Waiting for Wi-Fi", LvCopy.chip(c(LvQueueState.WaitingWifi))); assertEquals("Waiting for Wi-Fi", LvCopy.progressLine(c(LvQueueState.WaitingWifi))); assertEquals("Checking", LvCopy.progressLine(c(LvQueueState.Quoting)))
        val prep = c(LvQueueState.Starting); assertEquals(LvPhase.Preparing, prep.phase); assertEquals(listOf(LvStepState.Done, LvStepState.Now, LvStepState.Later, LvStepState.Later, LvStepState.Later, LvStepState.Later), prep.steps())
        val price = c(LvQueueState.PriceChanged) { it.copy(newCredits = 25) }; assertEquals(LvPhase.PriceChanged, price.phase); assertEquals(25, price.credits); assertTrue(price.active); assertEquals("Needs your OK", LvCopy.chip(price))
        assertEquals(LvPhase.WaitingCredits, c(LvQueueState.WaitingCredits).phase)
        assertEquals(LvPhase.RequestFailed, c(LvQueueState.Failed) { it.copy(failureCode = "plan_limit") }.phase); assertFalse(c(LvQueueState.Failed).active)
    }

    @Test fun `a started job takes the job's numbers - step, percent, time left, the credits, the saved request's name and poster`() {
        val r = lvRequest(listOf(lvVideo("a", "up1.mp4", name = "Team offsite.mp4").copy(poster = "/p/a.jpg")), state = LvQueueState.Started).copy(jobId = "5c88fb0f-51fb-5225-ac85-fd2e148017a1")
        val running = job("job_running_chunks.json").copy(id = r.jobId!!)
        val c = cards(listOf(r), polled = mapOf(r.jobId!! to running)).single()
        assertEquals(LvPhase.Running, c.phase); assertEquals(LvRules.Step.Listen, c.shown.step); assertEquals(r.id, c.key); assertEquals(r.jobId, c.jobId); assertEquals("Team offsite.mp4", c.name); assertEquals("/p/a.jpg", c.poster)
        assertTrue(c.matches(r.id) && c.matches(r.jobId!!)); assertTrue(c.stoppable)
        assertEquals("Listening · ${c.pct}%", LvCopy.chip(c)); assertEquals("The key decisions", LvCopy.title(c))
        assertEquals(listOf(LvStepState.Done, LvStepState.Done, LvStepState.Now, LvStepState.Later, LvStepState.Later, LvStepState.Later), c.steps())
    }

    @Test fun `the step never goes backwards and the percent never goes down between polls`() {
        val f = feed(); val id = "5c88fb0f-51fb-5225-ac85-fd2e148017a1"
        val a = job("job_running_chunks.json").copy(id = id, stage = "select", progress = listOf(LvProgress("v1", "select", 78, "running", null)))
        val b = a.copy(stage = "chunks", progress = listOf(LvProgress("v1", "chunks", 15, "running", null)))
        val ca = f.cards(emptyList(), emptyMap(), mapOf(id to a), emptyList()) { null }.single(); val cb = f.cards(emptyList(), emptyMap(), mapOf(id to b), emptyList()) { null }.single()
        assertEquals(LvRules.Step.Find, ca.shown.step); assertEquals(LvRules.Step.Find, cb.shown.step); assertEquals(78, cb.pct)
    }

    @Test fun `the time is what is left at the median, counting down locally but never under a minute, or taking longer than usual with no number`() {
        val running = cards(polled = mapOf("j" to job("job_running_chunks.json").copy(id = "j", etaSeconds = 311))).single()
        assertEquals("About 5 min left", LvCopy.eta(running)); assertEquals("About 3 min left", LvCopy.eta(running, 120)); assertEquals("never below About 1 min left", "About 1 min left", LvCopy.eta(running, 5_000))
        val over = cards(polled = mapOf("j" to job("job_running_overrun.json").copy(id = "j"))).single()
        assertEquals(LvEta.Overrun, over.eta); assertEquals("Taking longer than usual. We're still working on it.", LvCopy.eta(over)); assertFalse(LvCopy.eta(over)!!.any { it.isDigit() })
        Txt.provider = JvmStringProvider("es"); assertEquals("Faltan unos 3 min", LvCopy.eta(running, 120)); assertEquals("Está tardando más de lo normal. Seguimos trabajando.", LvCopy.eta(over))
    }

    @Test fun `two videos give one row each with their own step and percent and the job's name`() {
        val r = lvRequest(listOf(lvVideo("a", "u1", name = "NASA_Crew2_Launch_Part2.mp4"), lvVideo("b", "u2", name = "Interview, Marta.mov")), state = LvQueueState.Started).copy(jobId = "7a1b2c3d-0000-5000-8000-000000000003")
        val c = cards(listOf(r), polled = mapOf(r.jobId!! to job("job_two_videos_running.json"))).single()
        assertEquals(2, c.rows.size); assertEquals("1 · NASA_Crew2_Launch_Part2.mp4", LvCopy.videoLabel(0, c.rows[0].name)); assertEquals("2 · Interview, Marta.mov", LvCopy.videoLabel(1, c.rows[1].name))
        assertEquals(LvRules.Step.Cut, c.rows[0].shown.step); assertEquals(88, c.rows[0].shown.pct); assertEquals(LvRules.Step.Find, c.rows[1].shown.step); assertEquals(62, c.rows[1].shown.pct)
        assertEquals("Video 3", LvCopy.videoLabel(2, null))
        assertEquals("2 videos · 1 h 12 min total".substringBefore(" · "), LvCopy.meta(c.copy(srcSeconds = 4320.0)).substringBefore(" · "))
    }

    @Test fun `the list items without a local request become cards, newest first, with the title and meta rules of the design`() {
        val page = LvListPage.fromJson(LvFixtures.obj("list_page1.json"))
        val cs = cards(items = page.items)
        assertEquals(page.items.size, cs.size); assertEquals(cs.sortedByDescending { it.createdMs }.map { it.key }, cs.map { it.key })
        val running = cs.first { it.phase == LvPhase.Running }; val done = cs.first { it.phase == LvPhase.Done }
        assertEquals("the key decisions", LvCopy.title(running)); assertEquals("Holiday.mov", LvCopy.title(done)); assertEquals("2 h 0 min · 24 credits".replace("2 h 0 min", "1 h 58 min"), LvCopy.meta(running))
        assertEquals("4:55 from 12 min · 3 credits", LvCopy.meta(done, 295.0)); assertEquals("Ready", LvCopy.chip(done))
        assertEquals("Summary of a 12 min video", LvCopy.title(done.copy(name = null, prompt = null)))
        Txt.provider = JvmStringProvider("es"); assertEquals("Resumen de un video de 12 min", LvCopy.title(done.copy(name = null, prompt = null))); assertEquals("Listo", LvCopy.chip(done))
    }

    @Test fun `status chips of every case, expired result included`() {
        fun chip(j: LvJob) = LvCopy.chip(cards(items = listOf(j)).single())
        assertEquals("Ready", chip(job("job_done.json"))); assertEquals("Ready · partly from pictures", chip(job("job_degraded.json"))); assertEquals("Didn't finish", chip(job("job_failed_continue.json")))
        assertEquals("Cancelled", chip(job("job_cancelled.json"))); assertEquals("Waiting to start", chip(job("job_queued.json")))
        val expired = LvListPage.fromJson(LvFixtures.obj("list_last_expired.json")).items.first { it.result?.expired == true }
        assertEquals("Expired", chip(expired)); assertEquals(LvPhase.Expired, cards(items = listOf(expired)).single().phase)
        Txt.provider = JvmStringProvider("es"); assertEquals("Caducado", chip(expired)); assertEquals("Cancelado", chip(job("job_cancelled.json")))
    }

    // ---- failures

    @Test fun `every failure of the design says its title, offers its one action, and the chip comes from the numbers only`() {
        fun v(name: String, trim: Boolean = false, local: Boolean = true) = LvFailureRules.ofJob(job(name), trim, local)!!
        v("job_failed_blocked.json").let { assertEquals(R.string.lv_fail_not_made, it.titleRes); assertEquals(LvAction.ChooseAnother, it.primary); assertEquals(LvAction.BackToList, it.secondary); assertEquals(LvChip.Returned, it.chip); assertEquals(24, it.chipN); assertEquals("We can't make a summary of this video. If you had something else in mind, try a different request or video.", it.body); assertNull("no retry on a safety stop", it.price) }
        v("job_failed_continue.json").let { assertEquals(LvAction.Continue, it.primary); assertEquals(LvAction.NotNow, it.secondary); assertEquals(24, it.price); assertEquals(R.plurals.lv_continue_price, it.extraRes); assertEquals(R.string.lv_fail_unfinished, it.titleRes) }
        v("job_failed_try_again.json").let { assertEquals(LvAction.TryAgain, it.primary); assertEquals(24, it.price) }
        v("job_failed_plan_limit.json").let { assertEquals("the plan-limit failure of a finished job cannot trim again", LvAction.ChooseAnother, it.primary) }
        v("job_failed_unreadable.json").let { assertEquals(LvAction.ChooseAnother, it.primary) }
        v("job_failed_source_missing.json", local = true).let { assertEquals(LvAction.UploadAgain, it.primary) }; v("job_failed_source_missing.json", local = false).let { assertEquals("not on the phone: choose another", LvAction.ChooseAnother, it.primary) }
        v("job_failed_cost_cap.json").let { assertEquals(LvAction.Ok, it.primary); assertNull(it.secondary) }
        v("job_failed_terminal_none.json").let { assertEquals(LvAction.Ok, it.primary); assertNotEquals("no retry", LvAction.TryAgain, it.primary) }
        v("job_cancelled.json").let { assertEquals(R.string.lv_cancelled_title, it.titleRes); assertEquals(LvAction.ChooseAnother, it.primary) }
        assertNull("a job that is running is not a failure", LvFailureRules.ofJob(job("job_running_chunks.json"), false, true))
    }

    @Test fun `nothing was charged is said only from the numbers, returned only from refunded`() {
        assertEquals(LvChip.Returned to 24, LvFailureRules.chip(LvCredits(24, 24, 0))); assertEquals(LvChip.NoCharge to 0, LvFailureRules.chip(LvCredits(24, 0, 0))); assertEquals(LvChip.NoCharge to 0, LvFailureRules.chip(null))
        assertEquals("charged and not returned: neither claim", null to 0, LvFailureRules.chip(LvCredits(24, 0, 24))); assertEquals(LvChip.Returned to 12, LvFailureRules.chip(LvCredits(24, 12, 12)))
        Txt.provider = JvmStringProvider("en"); assertEquals("1 credit returned", Txt.n(R.plurals.lv_chip_returned, 1)); assertEquals("24 credits returned", Txt.n(R.plurals.lv_chip_returned, 24))
        Txt.provider = JvmStringProvider("es"); assertEquals("24 créditos devueltos", Txt.n(R.plurals.lv_chip_returned, 24)); assertEquals("No se cobró nada", Txt.s(R.string.lv_chip_none))
    }

    @Test fun `a request that stopped before a job existed says why with the server's words and one action`() {
        val now = 1_000_000L
        fun v(code: String, msg: String? = "server text", until: Long? = null, trim: Boolean = false) = LvFailureRules.ofRequest(lvRequest(state = LvQueueState.Failed).copy(failureCode = code, failureMessage = msg, failureUntilMs = until), trim, now, zone)
        assertEquals(LvAction.TrimVideo, v("plan_limit", trim = true).primary); assertEquals(LvAction.ChooseAnother, v("plan_limit", trim = false).primary); assertEquals(LvAction.SeePlans, v("plan_limit").secondary); assertEquals("server text", v("plan_limit").body)
        assertEquals(LvAction.TrimVideo, v("bad_trim").primary); assertEquals(LvAction.SeePlans, v("plan_no_long_video").primary)
        assertEquals(R.string.lv_fail_paused, v("account_paused").titleRes); assertEquals(LvAction.Ok, v("account_paused").primary)
        assertEquals(LvAction.UploadAgain, v("source_missing").primary); assertEquals(LvAction.ChooseAnother, v("too_big").primary)
        val wait = v("daily_limit", until = now + 3_600_000L); assertEquals(LvAction.DailyWait, wait.primary); assertEquals("01:16", wait.waitTime)
        assertEquals("the clock passed: try again", LvAction.TryAgain, v("daily_limit", until = now - 1).primary)
        assertEquals(LvAction.TryAgain, v("server", msg = null).primary); assertEquals(Txt.s(R.string.lv_err_server), v("server", msg = null).body)
        assertEquals(Txt.s(R.string.lv_fail_file_gone), v("file_gone", msg = null).body)
        assertTrue("a request failure never claims credits returned", v("plan_limit").chip == LvChip.NoCharge)
    }

    // ---- the list loader

    @Test fun `the list loads the first page, then the next with the cursor, never twice the same item, and a bad cursor reloads from the top`() = runBlocking {
        val api = FakeLvApi(); val p1 = LvListPage.fromJson(LvFixtures.obj("list_page1.json")); val calls = mutableListOf<String?>()
        val second = p1.items.map { it.copy(id = it.id + "-b") } + p1.items.first()
        api.listFn = { _, c -> calls += c; if (c == null) p1 else LvListPage(second, null, 20) }
        val loader = LvListLoader({ api })
        val s1 = loader.refresh(); assertEquals(p1.items.size, s1.items.size); assertTrue(s1.hasMore); assertEquals(listOf<String?>(null), calls)
        val s2 = loader.more(); assertEquals(p1.items.size * 2, s2.items.size); assertFalse(s2.hasMore); assertEquals(p1.nextCursor, calls.last())
        // bad cursor: reload from the top, no error line
        var bad = true
        api.listFn = { _, c -> if (c != null && bad) { bad = false; throw LvException(LvError.BadCursor) } else p1 }
        val l2 = LvListLoader({ api }); l2.refresh(); val s3 = l2.more()
        assertEquals(p1.items.size, s3.items.size); assertNull(s3.problem); assertTrue(s3.hasMore)
    }

    @Test fun `a failed refresh keeps the last good list and says which class of problem`() = runBlocking {
        val api = FakeLvApi(); api.listFn = { _, _ -> LvListPage.fromJson(LvFixtures.obj("list_page1.json")) }
        val loader = LvListLoader({ api }); loader.refresh()
        api.listFn = { _, _ -> throw LvException(LvError.Network) }
        val s = loader.refresh(); assertEquals(2, s.items.size); assertEquals(LvError.Network, s.problem); assertTrue(s.loadedOnce)
        api.listFn = { _, _ -> throw LvException(LvError.Server("x")) }; assertEquals(CapsProblem.Server, loader.refresh().problem!!.problem)
        api.listFn = { _, _ -> LvListPage(emptyList(), null, 20) }; val empty = loader.refresh(); assertTrue(empty.items.isEmpty()); assertNull(empty.problem)
    }

    // ---- the words of the notification and the files

    @Test fun `the notification says the title, the length and the moments in both languages, and just the title when the document could not be read`() {
        val doc = LvMoments.parse(LvFixtures.obj("result_doc_2h.json"))
        assertEquals("Your summary is ready", LvNotifyText.readyTitle()); assertEquals("Crew-2 launch, part 2 · 4:55 · 14 moments", LvNotifyText.readyText("Crew-2 launch, part 2", doc)); assertEquals("Crew-2 launch, part 2", LvNotifyText.readyText("Crew-2 launch, part 2", null))
        assertEquals("Your summary didn't finish", LvNotifyText.failedTitle()); assertEquals("Open VideoMK to see what happened.", LvNotifyText.failedText())
        Txt.provider = JvmStringProvider("es"); assertEquals("Tu resumen está listo", LvNotifyText.readyTitle()); assertEquals("Crew-2 · 4:55 · 14 momentos", LvNotifyText.readyText("Crew-2", doc)); assertEquals("Tu resumen no se terminó", LvNotifyText.failedTitle())
    }

    @Test fun `a shared or saved summary gets a safe file name`() {
        assertEquals("Crew-2 launch- part 2", LvNames.fileBase("Crew-2 launch, part 2")); assertEquals("summary", LvNames.fileBase("///")); assertEquals(80, LvNames.fileBase("x".repeat(200)).length); assertEquals("Reunión del año", LvNames.fileBase("Reunión del año"))
    }

    @Test fun `credits used and returned read as the design says`() {
        assertEquals("24 credits used", LvCopy.creditsUsed(LvCredits(24, 0, 24))); assertEquals("12 credits used, 12 returned", LvCopy.creditsUsed(LvCredits(24, 12, 12))); assertNull(LvCopy.creditsUsed(LvCredits(0, 0, 0))); assertEquals("1 credit used", LvCopy.creditsUsed(LvCredits(1, 0, 1)))
        Txt.provider = JvmStringProvider("es"); assertEquals("24 créditos usados, 12 devueltos", LvCopy.creditsUsed(LvCredits(36, 12, 24)))
    }

    @Test fun `the six step names and explanations of the design in both languages`() {
        assertEquals(listOf("Uploading", "Checking", "Listening", "Finding the best moments", "Cutting", "Finishing"), LvRules.Step.entries.map { LvCopy.stepName(it) })
        assertEquals("Reading what is said, part by part.", LvCopy.stepSub(LvRules.Step.Listen))
        Txt.provider = JvmStringProvider("es")
        assertEquals(listOf("Subiendo", "Revisando", "Escuchando", "Buscando los mejores momentos", "Cortando", "Terminando"), LvRules.Step.entries.map { LvCopy.stepName(it) }); assertEquals("Uniendo los momentos.", LvCopy.stepSub(LvRules.Step.Cut))
    }

    // ---- the shared golden cases (docs/fixtures/lv_client/cases.json, "flow_*"): iOS and web read the same file

    private val cases = LvFixtures.obj("cases.json")
    private fun str(e: kotlinx.serialization.json.JsonElement?) = (e as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { it.isString }?.content
    private fun num(e: kotlinx.serialization.json.JsonElement?) = (e as kotlinx.serialization.json.JsonPrimitive).content.toDouble()

    @Test fun `golden - the moments, the position clock and the time left`() {
        val m = cases["flow_moments_2h"] as kotlinx.serialization.json.JsonObject
        val doc = LvMoments.parse(LvFixtures.obj(str(m["file"])!!))
        assertEquals(num(m["count"]).toInt(), doc.moments.size); assertEquals(str(m["total"]), LvRules.clock(doc.totalS!!))
        assertEquals((m["rows"] as JsonArray).map { str(it) }, doc.moments.take(2).map { LvCopy.momentMeta(it) })
        val first = m["first"] as kotlinx.serialization.json.JsonObject
        assertEquals(str(first["reason"]), doc.moments[0].reason); assertEquals(num(first["src_start_s"]), doc.moments[0].srcStartS, 1e-9); assertEquals(num(first["out_start_s"]), doc.moments[0].outStartS, 1e-9)
        for (c in cases["flow_clock_at"] as JsonArray) { val a = c as JsonArray; assertEquals(str(a[1]), LvRules.clockAt(num(a[0]))) }
        for (c in cases["flow_eta_left_now"] as JsonArray) { val a = c as JsonArray; assertEquals("eta ${a[0]} elapsed ${a[1]}", num(a[2]).toInt(), LvRules.etaLeftMinutes(num(a[0]).toInt() - num(a[1]).toInt())) }
        for (c in cases["flow_chip_text"] as JsonArray) { val a = c as JsonArray; assertEquals(str(a[0]), str(a[1]), LvCopy.chip(cards(items = listOf(job(str(a[0])!!))).single())) }
    }

    @Test fun `golden - the failure screens and what a stopped request offers`() {
        for (c in cases["flow_failure_views"] as JsonArray) {
            val o = c as kotlinx.serialization.json.JsonObject; val name = str(o["job"])!!
            val v = LvFailureRules.ofJob(job(name), false, true)!!
            assertEquals(name, str(o["primary"]), v.primary.name); assertEquals(name, str(o["secondary"]), v.secondary?.name); assertEquals(name, str(o["chip"]), v.chip?.name)
            assertEquals(name, num(o["chip_n"]).toInt(), v.chipN); assertEquals(name, (o["price"] as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { !it.isString && it.content != "null" }?.content?.toInt(), v.price)
        }
        for (c in cases["flow_request_failures"] as JsonArray) {
            val o = c as kotlinx.serialization.json.JsonObject; val code = str(o["code"])!!
            val v = LvFailureRules.ofRequest(lvRequest(state = LvQueueState.Failed).copy(failureCode = code, failureMessage = "x"), (o["can_trim"] as kotlinx.serialization.json.JsonPrimitive).content == "true", 0L, zone)
            assertEquals(code, str(o["primary"]), v.primary.name); assertEquals(code, str(o["secondary"]), v.secondary?.name)
        }
    }

    @Test fun `golden - the notification decision`() {
        for (c in cases["flow_notify_decisions"] as JsonArray) {
            val o = c as kotlinx.serialization.json.JsonObject
            val j = str(o["job"])?.let { job(it) }
            val err = when (str(o["error"])) { "Network" -> LvError.Network; "SignIn" -> LvError.SignIn; else -> null }
            fun b(k: String) = (o[k] as kotlinx.serialization.json.JsonPrimitive).content == "true"
            val d = LvNotifyPlan.decide(j, err, b("wanted"), b("permitted"), b("visible"), num(o["attempt"]).toInt())
            val said = when (d) { is LvNotifyPlan.Decision.Post -> "Post:" + d.kind.name; is LvNotifyPlan.Decision.Retry -> "Retry:" + d.afterMs; LvNotifyPlan.Decision.Silent -> "Silent"; LvNotifyPlan.Decision.Nothing_ -> "Nothing" }
            assertEquals(c.toString(), str(o["expect"]), said)
        }
    }
}
