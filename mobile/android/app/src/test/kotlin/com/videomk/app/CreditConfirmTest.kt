package com.videomk.app

import com.videomk.app.core.ApiError
import com.videomk.app.core.ConfirmPhase
import com.videomk.app.core.ConfirmRules
import com.videomk.app.core.ConfirmState
import com.videomk.app.core.ConfirmState.Event
import com.videomk.app.core.ConfirmWhy
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.CreateQueueRunner
import com.videomk.app.core.IntakeRequest
import com.videomk.app.core.IntakeResult
import com.videomk.app.core.MemoryCreateQueueStore
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.QueueScheduler
import com.videomk.app.core.QueueStatus
import com.videomk.app.core.QueueVerdict
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.Repricing
import com.videomk.app.core.Reprice
import com.videomk.app.core.ReviewCredits
import com.videomk.app.core.RunResult
import com.videomk.app.core.Txt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/** R340 on Android: the credits confirmation after the first review. Deterministic, no network, USD 0. Invented fixtures only. */
class CreditConfirmTest {
    private fun obj(s: String): JsonObject = Json.parseToJsonElement(s) as JsonObject

    // ---- parsing

    @Test fun `credits are read from the review, rounded up, with the token`() {
        val c = ReviewCredits.parse(obj("""{"credits":8.2,"balance":40,"enough":true,"unlimited":false,"price_token":"q1.abc"}"""))!!
        assertEquals(9, c.credits); assertEquals(9, c.baseCredits); assertNull(c.extra); assertEquals(40, c.balance); assertEquals("q1.abc", c.token); assertFalse(c.short)
    }
    @Test fun `extra scenes are a line of their own and the number is the total`() {
        val c = ReviewCredits.parse(obj("""{"credits":9,"base_credits":7,"extra_scenes":{"credits":2,"base_credits":7,"refund_if_none":true},"price_token":"t"}"""))!!
        assertEquals(9, c.credits); assertEquals(7, c.baseCredits); assertEquals(2, c.extra!!.credits); assertTrue(c.extra!!.refundIfNone)
    }
    @Test fun `a missing token or credits block is lenient`() {
        assertNull(ReviewCredits.parse(null)); assertNull(ReviewCredits.parse(obj("""{"balance":3}""")))
        assertNull(ReviewCredits.parse(obj("""{"credits":2}"""))!!.token)
        assertNull(ReviewCredits.parse(obj("""{"credits":2,"extra_scenes":{"credits":0}}"""))!!.extra)
    }
    @Test fun `short only when the review says not enough and the account is not unlimited`() {
        assertTrue(ReviewCredits.parse(obj("""{"credits":9,"balance":4,"enough":false}"""))!!.short)
        assertFalse(ReviewCredits.parse(obj("""{"credits":9,"balance":4,"enough":false,"unlimited":true}"""))!!.short)
    }

    @Test fun `the brief answers ok with credits, needs_credits, and an older server without them`() {
        val ok = IntakeResult.fromJson(obj("""{"status":"ok","brief":{"summary":"x"},"credits":{"credits":3,"price_token":"t"}}""")) as IntakeResult.Ok
        assertEquals(3, ok.credits!!.credits); assertNotNull(ok.brief)
        val old = IntakeResult.fromJson(obj("""{"status":"ok","brief":{}}""")) as IntakeResult.Ok
        assertNull(old.credits)
        val need = IntakeResult.fromJson(obj("""{"status":"needs_credits","needed":9,"balance":4,"credits":{"credits":9,"enough":false}}""")) as IntakeResult.NeedsCredits
        assertEquals(9, need.needed); assertEquals(4, need.balance)
    }

    @Test fun `the review request carries credits_for and cold_open only when asked`() {
        val plain = IntakeRequest("A day out with the family at the lake", CreateOptions(), 0).toJson()
        assertFalse(plain.containsKey("credits_for")); assertFalse((plain["options"] as JsonObject).containsKey("cold_open"))
        val q = obj("""{"target_minutes":1.0,"resolution":"1080p"}""")
        val on = IntakeRequest("A day out with the family at the lake", CreateOptions(coldOpen = true), 0, creditsFor = q).toJson()
        assertEquals(q, on["credits_for"]); assertEquals("true", (on["options"] as JsonObject)["cold_open"].toString())
    }

    // ---- the countdown

    @Test fun `five seconds by default and ten with a screen reader`() {
        assertEquals(5000L, ConfirmState.start().totalMs)
        assertEquals(5, ConfirmState.seconds(false)); assertEquals(10, ConfirmState.seconds(true)); assertEquals(10, com.videomk.app.core.confirmSeconds(true))
    }
    @Test fun `it rounds up and never says 0 while running`() {
        var s = ConfirmState.start()
        assertEquals(5, s.secondsLeft)
        s = s.reduce(Event.Tick(100)); assertEquals(5, s.secondsLeft)
        s = s.reduce(Event.Tick(900)); assertEquals(4, s.secondsLeft)
        s = s.reduce(Event.Tick(3999)); assertEquals(1, s.secondsLeft); assertEquals(ConfirmPhase.Counting, s.phase)
        s = s.reduce(Event.Tick(1)); assertEquals(ConfirmPhase.Started, s.phase); assertEquals(ConfirmWhy.Timer, s.why)
    }
    @Test fun `the bar drains from 1 to 0`() {
        var s = ConfirmState.start(); assertEquals(1f, s.drained, 0f)
        s = s.reduce(Event.Tick(2500)); assertEquals(0.5f, s.drained, 0.001f)
    }
    @Test fun `pause holds the clock and resume goes on`() {
        var s = ConfirmState.start().reduce(Event.Tick(1000)).reduce(Event.Pause)
        assertEquals(ConfirmPhase.Paused, s.phase)
        s = s.reduce(Event.Tick(10_000)); assertEquals(4, s.secondsLeft); assertEquals(ConfirmPhase.Paused, s.phase)
        s = s.reduce(Event.Resume).reduce(Event.Tick(1000)); assertEquals(3, s.secondsLeft)
    }
    @Test fun `start now, leaving the app and cancel end it, and a settled countdown never changes`() {
        assertEquals(ConfirmWhy.Now, ConfirmState.start().reduce(Event.Now).why)
        assertEquals(ConfirmWhy.Left, ConfirmState.start().reduce(Event.Pause).reduce(Event.Left).why)   // even paused: the video is never lost
        val cancelled = ConfirmState.start().reduce(Event.Cancel); assertEquals(ConfirmPhase.Cancelled, cancelled.phase)
        assertEquals(cancelled, cancelled.reduce(Event.Now)); assertEquals(cancelled, cancelled.reduce(Event.Tick(99_999)))
        val started = ConfirmState.start().reduce(Event.Now)
        assertEquals(started, started.reduce(Event.Cancel))   // a late Cancel after Start is a no-op
    }

    // ---- what Create does with an answer

    @Test fun `no credits goes on, enough confirms, not enough stops before any work`() {
        assertEquals(ConfirmRules.Decision.GoOn, ConfirmRules.decide(null))
        assertTrue(ConfirmRules.decide(ReviewCredits(3, 3, null, 10, true, false, "t")) is ConfirmRules.Decision.Confirm)
        assertEquals(ConfirmRules.Decision.Short(9, 4), ConfirmRules.decide(ReviewCredits(9, 9, null, 4, false, false, "t")))
        assertTrue(ConfirmRules.decide(ReviewCredits(9, 9, null, 4, false, true, "t")) is ConfirmRules.Decision.Confirm)   // unlimited is never stopped
    }
    @Test fun `a price change is reviewed again at most twice per tap`() {
        assertTrue(ConfirmRules.canReReview(0)); assertTrue(ConfirmRules.canReReview(1)); assertFalse(ConfirmRules.canReReview(2))
    }
    @Test fun `a re-review answer becomes a token, a short answer, or nothing`() {
        assertEquals(Reprice.Token("t2", 5), Repricing.of(IntakeResult.Ok(null, ReviewCredits(5, 5, null, 9, true, false, "t2"))))
        assertEquals(Reprice.NeedsCredits(9, 4), Repricing.of(IntakeResult.Ok(null, ReviewCredits(9, 9, null, 4, false, false, "t"))))
        assertEquals(Reprice.NeedsCredits(9, 4), Repricing.of(IntakeResult.NeedsCredits(9, 4)))
        assertEquals(Reprice.Unavailable, Repricing.of(IntakeResult.Ok(null)))
        assertEquals(Reprice.Unavailable, Repricing.of(IntakeResult.Blocked("no")))
    }

    // ---- the queue: a 409 is never "Didn't finish"

    private var now = 1_000_000L
    private val backend = FakeBackend()
    private val plans = mutableListOf<Long>()
    private val scheduler = object : QueueScheduler {
        override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean) { plans += delayMillis }
        override fun cancel(id: String) {}
    }
    private fun runner(repricer: (suspend (QueuedCreate) -> Reprice)?) =
        CreateQueueRunner(MemoryCreateQueueStore(), { backend }, { "me" }, { now }, scheduler, Dispatchers.Unconfined, replayDelayMillis = 0).also { it.repricer = repricer }
    private fun job() = QueuedCreate(id = "req-0001", owner = "me", brief = "A walk around the old harbour at sunrise", title = null, options = CreateOptions(), priceToken = "old", createdAt = now)
    private val moved = ApiError.PriceChanged(9, 3, "route")

    @Test fun `PriceChanged is never terminal`() {
        assertFalse(QueueVerdict.of(moved, uploading = false) is QueueVerdict.Terminal)
        assertEquals(QueueVerdict.Reprice, QueueVerdict.of(moved, uploading = false))
    }
    @Test fun `a background request is reviewed again once and sent once more with the new token`() = runBlocking<Unit> {
        backend.startError = moved; backend.startErrorOnce = true
        val r = runner { Reprice.Token("new", 9) }
        r.enqueue(job(), emptyList(), emptyList())
        val result = r.run("req-0001")
        assertTrue(result is RunResult.Accepted)
        assertEquals(listOf<String?>("old", "new"), backend.priceTokens)
    }
    @Test fun `no review means one more try without a token`() = runBlocking<Unit> {
        backend.startError = moved; backend.startErrorOnce = true
        val r = runner(null)
        r.enqueue(job(), emptyList(), emptyList())
        assertTrue(r.run("req-0001") is RunResult.Accepted)
        assertEquals(listOf<String?>("old", null), backend.priceTokens)
    }
    @Test fun `not enough credits is a Needs credits card, never Didn't finish, and nothing is started`() = runBlocking<Unit> {
        backend.startError = moved
        val r = runner { Reprice.NeedsCredits(9, 4) }
        r.enqueue(job(), emptyList(), emptyList())
        val result = r.run("req-0001") as RunResult.Retry
        assertEquals(QueueStatus.Paused, result.job.status)
        assertEquals(PendingVideo.State.NeedsCredits(9, 4), result.job.toPending().state)
        assertEquals(1, backend.priceTokens.size)   // only the first try reached the server
        val saved = com.videomk.app.core.QueueCodec.decode(com.videomk.app.core.QueueCodec.encode(result.job))!!
        assertEquals(9, saved.needsCredits); assertEquals(4, saved.creditBalance)
    }
    @Test fun `two silent re-reviews at most, then it waits and never fails`() = runBlocking<Unit> {
        backend.startError = moved   // the price keeps moving
        var reviews = 0
        val r = runner { reviews++; Reprice.Token("t$reviews", 9) }
        r.enqueue(job(), emptyList(), emptyList())
        val result = r.run("req-0001") as RunResult.Retry
        assertEquals(2, reviews); assertEquals(3, backend.priceTokens.size)
        assertEquals(QueueStatus.Waiting, result.job.status); assertTrue(result.job.toPending().state !is PendingVideo.State.Failed)
        assertTrue(plans.isNotEmpty())
    }
    @Test fun `a request the Create screen waits on goes back to it, with nothing marked failed`() = runBlocking<Unit> {
        backend.startError = moved
        val r = runner { error("must not review in the background") }
        r.enqueue(job(), emptyList(), emptyList())
        r.holdForeground("req-0001")
        val result = r.run("req-0001")
        assertTrue(result is RunResult.Terminal && result.error is ApiError.PriceChanged)
        assertTrue(r.job("req-0001")!!.status != QueueStatus.Failed)
    }

    // ---- strings

    private fun names(dir: String): Map<String, List<String>> = File("src/main/res/$dir/strings_confirm.xml").let { f ->
        val nodes = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(f).documentElement.childNodes
        (0 until nodes.length).mapNotNull { nodes.item(it) as? org.w3c.dom.Element }.associate { e ->
            e.getAttribute("name") to if (e.tagName == "plurals") e.getElementsByTagName("item").let { i -> (0 until i.length).map { i.item(it).textContent } } else listOf(e.textContent)
        }
    }
    @Test fun `every confirm string has a Spanish twin with the same placeholders, and no price or cost word`() {
        val en = names("values"); val es = names("values-es")
        assertEquals(en.keys, es.keys); assertTrue(en.size >= 15)
        fun ph(t: String) = Regex("%(\\d+\\$)?[sd]").findAll(t).map { it.value }.toSet()
        for ((k, v) in en) assertEquals("placeholders of $k", ph(v.joinToString()), ph(es[k]!!.joinToString()))
        val bad = Regex("(?i)\\b(price|cost|costs|precio|cuesta|costo)\\b")
        for ((k, v) in en + es) assertFalse("$k says price or cost", v.any { bad.containsMatchIn(it) })
    }
    @Test fun `the title and the short line read right in both languages`() {
        assertEquals("This video will use 9 credits", Txt.n(com.videomk.app.R.plurals.create_confirm_title, 9))
        assertEquals("This video will use 1 credit", Txt.n(com.videomk.app.R.plurals.create_confirm_title, 1))
        assertEquals("You need 9 credits and have 4", Txt.n(com.videomk.app.R.plurals.create_confirm_short_title, 9, 4))
    }
}
