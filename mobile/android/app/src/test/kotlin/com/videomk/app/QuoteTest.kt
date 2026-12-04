package com.videomk.app

import com.videomk.app.core.ApiClient
import com.videomk.app.core.ApiError
import com.videomk.app.core.Capabilities
import com.videomk.app.core.CreateAttach
import com.videomk.app.core.CreateOptions
import com.videomk.app.core.LibraryChoice
import com.videomk.app.core.LookChoice
import com.videomk.app.core.PricingCaps
import com.videomk.app.core.QuoteCapacity
import com.videomk.app.core.QuoteController
import com.videomk.app.core.QuoteInputs
import com.videomk.app.core.QuoteIssue
import com.videomk.app.core.QuoteLimits
import com.videomk.app.core.QuoteResult
import com.videomk.app.core.QuoteRules
import com.videomk.app.core.QuoteView
import com.videomk.app.core.Txt
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/**
 * R249: the server quote on the phone (docs/CREATE_QUOTE_AND_CREDITS_V2_2026-11-30.md): the answer is read as the contract says, the state machine debounces and drops stale answers, a failed quote falls back
 * silently (or shows the honest retry line only where the server needs it), the time line follows the rounding table, the fit line and the limits come from the server, and Create sends the token and
 * reads a 409 `price_changed`. Deterministic, no network, USD 0.
 */
@OptIn(ExperimentalCoroutinesApi::class)
class QuoteTest {
    @Before fun english() { Txt.provider = JvmStringProvider("en") }

    // what POST /videos/quote answers (the shape of docs/CREATE_QUOTE_AND_CREDITS_V2 section 2, and of the real QA answer checked by scripts/r249_quote_probe.py)
    private val sample = """{"credits":21,"credits_parts":[{"kind":"video","credits":10},{"kind":"attachments","credits":11}],"breakdown":{"units":210},"minutes":1.0,"resolution":"1080p","model":"v2","credit_scale":10,
        "balance":55,"enough":true,"unlimited":false,"eta_seconds":{"low":210,"high":455},"eta_model":{"upload":"excluded"},
        "capacity":{"fits_all":false,"photos_fit":21,"clips_fit":5,"would_leave_out":76,"suggested_minutes":8.0},
        "limits":{"max_total":500,"plan":"max","max_seconds":900,"max_minutes":15.0,"photos_per_video":500,"resolutions":["720p","1080p","2160p"]},
        "attachments":{"photos":79,"videos":23,"sources":1,"not_ready":["c1","c2"]},"allowed":false,
        "issues":[{"code":"plan_photos","message":"You can use up to 30 photos in one video.","feature":"photos","plan":"free","requires_plan":"pro","limit":{"photos_per_video":30},"can_upgrade":true}],
        "price_token":"q1.abc.def","price_token_expires_at":"2026-11-30T12:00:00Z"}"""

    private fun result(json: String = sample) = QuoteResult.fromJson(Json.parseToJsonElement(json).jsonObject)!!
    private fun r(credits: Int = 3, eta: Double? = 455.0, enough: Boolean? = true, balance: Int? = 55, cap: QuoteCapacity? = null, issues: List<QuoteIssue> = emptyList(), token: String? = "tok") =
        QuoteResult(credits, balance, enough, false, 100.0, eta, cap, QuoteLimits(500, "max", null), issues.isEmpty(), issues, 0, token, 1, "v1", 1.0)
    private fun caps(quote: Boolean = true, pricing: PricingCaps? = PricingCaps()) = Capabilities.FALLBACK.copy(quote = quote, pricing = pricing)

    // ---- the contract, read as written

    @Test fun `the answer is read field by field - the number, the balance, the time, the fit, the limits and the token`() {
        val q = result()
        assertEquals(21, q.credits); assertEquals(55, q.balance); assertEquals(true, q.enough); assertFalse(q.unlimited)
        assertEquals(210.0, q.etaLowSeconds!!, 0.0); assertEquals(455.0, q.etaHighSeconds!!, 0.0)
        assertEquals(QuoteCapacity(false, 21, 5, 76, 8.0), q.capacity)
        assertEquals(500, q.limits!!.maxTotal); assertEquals("max", q.limits!!.plan)
        assertEquals("q1.abc.def", q.priceToken); assertEquals(10, q.creditScale); assertEquals("v2", q.model)
        assertEquals(2, q.notReady); assertFalse(q.allowed)
        assertEquals(QuoteIssue("plan_photos", "You can use up to 30 photos in one video.", "free", "pro", 30, true), q.issues.single())
        assertTrue(q.issues.single().isPhotoLimit)
    }

    @Test fun `a thin or odd answer never breaks the screen - missing blocks are absent, null numbers stay null, no credits is no quote`() {
        val thin = result("""{"credits":1}""")
        assertNull(thin.capacity); assertNull(thin.etaHighSeconds); assertNull(thin.priceToken); assertNull(thin.balance); assertNull(thin.enough); assertTrue(thin.allowed)
        val nulls = result("""{"credits":2,"balance":null,"enough":null,"price_token":null,"capacity":{"fits_all":true,"photos_fit":3,"clips_fit":0,"would_leave_out":0,"suggested_minutes":null}}""")
        assertNull(nulls.balance); assertNull(nulls.enough); assertNull(nulls.priceToken); assertNull(nulls.capacity!!.suggestedMinutes)
        assertNull(QuoteResult.fromJson(Json.parseToJsonElement("""{"message":"no"}""").jsonObject))
        assertNull(QuoteResult.fromJson(Json.parseToJsonElement("""{"credits":-1}""").jsonObject))
    }

    @Test fun `capabilities carry the quote flag and the pricing block, and an older server has neither`() {
        val c = Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"quote":true,"pricing":{"model":"v2","credit_scale":10,"quote_required":true,"quote_path":"videos/quote","token_ttl_s":600,"show":"credits"}}""").jsonObject)
        assertTrue(c.quote); assertEquals(PricingCaps("v2", 10, true, "videos/quote", 600, "credits"), c.pricing)
        val old = Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}]}""").jsonObject)
        assertFalse(old.quote); assertNull(old.pricing)
    }

    @Test fun `the request carries the length, the resolution, My media ids, ready clips and the declared rest - nothing else`() {
        val o = CreateOptions(minutes = 2.0, resolution = "2160p", style = "cartoon")
        val inputs = QuoteRules.inputs(o, listOf("L1", "L2"), mapOf("L1" to LibraryChoice(2.0, true), "gone" to LibraryChoice(1.0, false)), listOf("c1"), phonePhotos = 75, pendingVideoSeconds = listOf(14.0, null, 90.0), usedSeconds = 15)
        val j = inputs.toJson()
        assertEquals(2.0, j["target_minutes"]!!.jsonPrimitive.content.toDouble(), 0.0); assertEquals("2160p", j["resolution"]!!.jsonPrimitive.content); assertEquals("cartoon", j["style"]!!.jsonPrimitive.content)
        assertEquals(2, j["library_media"]!!.jsonArray.size); assertEquals("L2", j["library_media"]!!.jsonArray[1].jsonPrimitive.content)   // a video with a choice is an object, a photo its id
        assertEquals(listOf("c1"), j["video_assets"]!!.jsonArray.map { it.jsonPrimitive.content })
        val d = j["declared"]!!.jsonObject
        assertEquals(75, d["photos"]!!.jsonPrimitive.content.toInt())
        assertEquals(listOf(14.0, 15.0, 15.0), d["videos"]!!.jsonArray.map { it.jsonPrimitive.content.toDouble() })   // a video the phone cuts at the server's used seconds is declared at most that long; an unknown length counts as the used seconds
        assertEquals(setOf("target_minutes", "resolution", "style", "library_media", "video_assets", "declared"), j.keys)
        // nothing attached: no empty blocks; a chosen look (not a style wish) sends no style
        val plain = QuoteRules.inputs(CreateOptions(minutes = 1.0, style = "cartoon", lookChoice = LookChoice("cartoon")), emptyList(), emptyMap(), emptyList(), 0, pendingVideoSeconds = emptyList(), usedSeconds = 15).toJson()
        assertEquals(setOf("target_minutes", "resolution"), plain.keys)
    }

    // ---- ONE price

    @Test fun `without the quote the price is the phone's own, with it the server's - and a failure falls back silently`() {
        assertEquals(QuoteRules.Price(3, false, false, false, null), QuoteRules.price(caps(quote = false), QuoteView(), 3))
        val ok = QuoteRules.price(caps(), QuoteView(result = r(credits = 7)), 3)
        assertEquals(7, ok.credits); assertTrue(ok.fromServer); assertFalse(ok.pending)
        // keeps the last good number while the next answer is on its way
        val refreshing = QuoteRules.price(caps(), QuoteView(result = r(credits = 7), loading = true), 3)
        assertEquals(7, refreshing.credits); assertTrue(refreshing.pending)
        // v1: until the first answer the phone's number shows (the same number, no flicker); a failure is silent
        assertEquals(3, QuoteRules.price(caps(), QuoteView(loading = true), 3).credits)
        val failed = QuoteRules.price(caps(), QuoteView(failed = true), 3)
        assertEquals(3, failed.credits); assertFalse(failed.needsRetry); assertFalse(failed.fromServer)
        // a failure that left an old answer still falls back to the phone's number, never to a stale one
        assertEquals(3, QuoteRules.price(caps(), QuoteView(result = r(credits = 7), failed = true), 3).credits)
    }

    @Test fun `where the server needs its quote there is no phone number - three dots while it comes, the honest retry when it cannot`() {
        val need = caps(pricing = PricingCaps("v2", 10, quoteRequired = true))
        val first = QuoteRules.price(need, QuoteView(loading = true), 3)
        assertNull(first.credits); assertTrue(first.pending); assertFalse(first.needsRetry)
        val failed = QuoteRules.price(need, QuoteView(failed = true), 3)
        assertNull(failed.credits); assertTrue(failed.needsRetry); assertTrue(failed.blocksCreate)
        assertFalse("an optional quote never blocks Create", QuoteRules.price(caps(), QuoteView(failed = true), 3).blocksCreate)
        assertEquals(30, QuoteRules.price(need, QuoteView(result = r(credits = 30)), 3).credits)
    }

    @Test fun `enough credits comes from the server's own answer, the wallet's number is the fallback`() {
        val p = QuoteRules.price(caps(), QuoteView(result = r(credits = 20, enough = false, balance = 5)), 1)
        assertEquals(false, QuoteRules.enough(p, localBalance = 100, localCredits = 1))
        assertEquals(true, QuoteRules.enough(QuoteRules.price(caps(), QuoteView(result = r(credits = 5, enough = null, balance = 9)), 1), 0, 1))   // `enough` null: the server's balance against its price
        val off = QuoteRules.price(caps(quote = false), QuoteView(), 4)
        assertEquals(false, QuoteRules.enough(off, 3, 4)); assertEquals(true, QuoteRules.enough(off, 4, 4)); assertNull(QuoteRules.enough(off, null, 4))
    }

    // ---- the time line

    @Test fun `the time line follows the rounding table from eta high - nothing under 3 minutes, one value, always the same sentence`() {
        fun line(s: Double?) = CreateAttach.estimateLine(s)
        assertNull(line(null)); assertNull(line(179.0))
        assertEquals("Takes about 3 min. You can leave the app.", line(180.0)); assertEquals("Takes about 7 min. You can leave the app.", line(6 * 60 + 1.0))   // 3 to 10 min: whole minutes, up
        assertEquals("Takes about 10 min. You can leave the app.", line(600.0)); assertEquals("Takes about 15 min. You can leave the app.", line(11 * 60.0))   // 10 to 60: the next 5
        assertEquals("Takes about 1 h. You can leave the app.", line(3600.0)); assertEquals("Takes about 1 h 15 min. You can leave the app.", line(3601.0)); assertEquals("Takes about 2 h. You can leave the app.", line(7200.0))
        // it is made from the HIGH end of the server's range
        val p = QuoteRules.price(caps(), QuoteView(result = r(eta = 455.0)), 1)
        assertEquals(455.0, QuoteRules.etaSeconds(p)!!, 0.0); assertEquals("Takes about 8 min. You can leave the app.", line(QuoteRules.etaSeconds(p)))
        Txt.provider = JvmStringProvider("es"); assertEquals("Tarda unos 8 min. Puedes salir de la app.", line(455.0))
    }

    // ---- more than fits

    @Test fun `the fit line shows only when the server says something would be left out, with its suggested length when this plan makes it`() {
        val nofit = QuoteRules.price(caps(), QuoteView(result = r(cap = QuoteCapacity(false, 13, 2, 82, 6.0))), 1)
        assertEquals(QuoteRules.Fit.TooMuch(2.0, 6.0), QuoteRules.fit(nofit, 2.0, null) { true })
        assertEquals(QuoteRules.Fit.TooMuch(2.0, null), QuoteRules.fit(nofit, 2.0, null) { it <= 3.0 })   // a length the plan does not make is never offered
        assertEquals(QuoteRules.Fit.None, QuoteRules.fit(nofit, 2.0, 2.0) { true })                         // dismissed for this length
        val fits = QuoteRules.price(caps(), QuoteView(result = r(cap = QuoteCapacity(true, 10, 0, 0, null))), 1)
        assertEquals(QuoteRules.Fit.None, QuoteRules.fit(fits, 2.0, null) { true })
        assertEquals(QuoteRules.Fit.None, QuoteRules.fit(QuoteRules.price(caps(), QuoteView(result = r(cap = null)), 1), 2.0, null) { true })
        assertEquals(QuoteRules.Fit.None, QuoteRules.fit(QuoteRules.price(caps(), QuoteView(failed = true), 1), 2.0, null) { true })       // no answer: the phone's own hint speaks, not this
        assertEquals("That's a lot for 2 min. Some won't make it in.", QuoteRules.fitText(QuoteRules.Fit.TooMuch(2.0, 6.0))); assertEquals("Use 6 min", QuoteRules.fitUseLabel(6.0))
        Txt.provider = JvmStringProvider("es"); assertEquals("Es mucho para 2 min. Parte no cabrá.", QuoteRules.fitText(QuoteRules.Fit.TooMuch(2.0, 6.0))); assertEquals("Usar 6 min", QuoteRules.fitUseLabel(6.0))
    }

    // ---- limits

    @Test fun `limits come from the quote - the plan's item count in the spec's words, other plan limits in the server's, then the balance`() {
        val photo = QuoteIssue("plan_photos", "You can use up to 30 photos in one video. Choose 30 or fewer.", "free", "pro", 30, true)
        assertEquals(QuoteRules.Limit.PlanItems("free", 30, true, "pro"), QuoteRules.limit(QuoteRules.price(caps(), QuoteView(result = r(issues = listOf(photo))), 1), null))
        assertEquals("Your Free plan allows 30 in one video.", QuoteRules.limitText(QuoteRules.Limit.PlanItems("free", 30, true)))
        val length = QuoteIssue("plan_length", "Videos on your plan can be up to 0:30 long. Pro makes longer ones.", "free", "pro", null, true)
        val m = QuoteRules.limit(QuoteRules.price(caps(), QuoteView(result = r(issues = listOf(length))), 1), null)
        assertEquals(QuoteRules.Limit.Message("Videos on your plan can be up to 0:30 long. Pro makes longer ones.", true), (m as QuoteRules.Limit.Message).copy(code = null, requiresPlan = null))
        val poor = QuoteRules.limit(QuoteRules.price(caps(), QuoteView(result = r(credits = 12, enough = false, balance = 5)), 1), null)
        assertEquals(QuoteRules.Limit.Credits(12, 5), poor); assertEquals("You need 12 credits and have 5.", QuoteRules.limitText(poor))
        assertEquals(QuoteRules.Limit.None, QuoteRules.limit(QuoteRules.price(caps(), QuoteView(result = r()), 1), null))
        assertEquals(QuoteRules.Limit.None, QuoteRules.limit(QuoteRules.price(caps(quote = false), QuoteView(), 1), null))
        Txt.provider = JvmStringProvider("es"); assertEquals("Tu plan Free permite 30 en un video.", QuoteRules.limitText(QuoteRules.Limit.PlanItems("free", 30, true))); assertEquals("Necesitas 12 créditos y tienes 5.", QuoteRules.limitText(poor))
    }

    // ---- credits words follow the ledger

    @Test fun `the credits explainer follows the server's scale and model, and the length menu prices follow the scale`() {
        assertEquals(QuoteRules.Explainer.Standard, QuoteRules.explainer(null)); assertEquals(QuoteRules.Explainer.Standard, QuoteRules.explainer(PricingCaps()))
        assertEquals(QuoteRules.Explainer.Scaled(10), QuoteRules.explainer(PricingCaps("v1", 10))); assertEquals(QuoteRules.Explainer.PerAttachment, QuoteRules.explainer(PricingCaps("v2", 10, true)))
        assertEquals("Each video uses credits. The exact number depends on its length, look and quality, and you see it before you start: you only pay when you say go.", Txt.n(com.videomk.app.R.plurals.cx_cost_minute, 10))   // owner decision 4 Dec 2026: no credits-per-minute rate
        assertEquals("Each video uses credits. The exact number depends on its length, look and quality, and you see it before you start: you only pay when you say go.", Txt.n(com.videomk.app.R.plurals.cx_cost_minute, 1))
        assertEquals(3, QuoteRules.lengthRowCredits(caps(pricing = null), 3, attached = true))
        assertEquals(30, QuoteRules.lengthRowCredits(caps(pricing = PricingCaps("v1", 10)), 3, attached = true))
        assertEquals(30, QuoteRules.lengthRowCredits(caps(pricing = PricingCaps("v2", 10, true)), 3, attached = false))   // no attachments: v2 costs the same as v1
        assertNull(QuoteRules.lengthRowCredits(caps(pricing = PricingCaps("v2", 10, true)), 3, attached = true))          // with attachments the real price is on Create, not a row
    }

    // ---- the state machine

    private class Rig(val scope: kotlinx.coroutines.CoroutineScope, val answers: MutableList<Pair<QuoteInputs, CompletableDeferred<QuoteResult>>> = mutableListOf()) {
        val views = mutableListOf<QuoteView>()
        val calls = mutableListOf<QuoteInputs>()
        val ctl = QuoteController(scope, fetch = { i -> calls += i; val d = CompletableDeferred<QuoteResult>(); answers += i to d; d.await() }, onChange = { views += it }, debounceMillis = 400, wait = { kotlinx.coroutines.delay(it) })
        val view get() = ctl.view
    }
    private fun inputs(minutes: Double = 1.0, photos: Int = 0) = QuoteInputs(minutes, "1080p", declaredPhotos = photos)
    private fun TestScope.rig() = Rig(backgroundScope)

    @Test fun `a burst of changes asks once, 400 ms after the last one`() = runTest(StandardTestDispatcher()) {
        val g = rig()
        g.ctl.ask(inputs(1.0)); advanceTimeBy(300); g.ctl.ask(inputs(2.0)); advanceTimeBy(300); g.ctl.ask(inputs(3.0)); advanceTimeBy(399); runCurrent()
        assertEquals(0, g.calls.size)
        advanceTimeBy(2); runCurrent()
        assertEquals(listOf(inputs(3.0)), g.calls)   // one call, for the last question
        g.answers.single().second.complete(r(credits = 3)); runCurrent()
        assertEquals(3, g.view.result!!.credits); assertFalse(g.view.loading)
    }

    @Test fun `the same question asks nothing and an answer to an old question is never shown`() = runTest(StandardTestDispatcher()) {
        val g = rig()
        g.ctl.ask(inputs(1.0)); advanceTimeBy(500); runCurrent()
        g.ctl.ask(inputs(1.0)); advanceTimeBy(500); runCurrent()
        assertEquals(1, g.calls.size)                                  // equal inputs: the same question
        g.ctl.ask(inputs(2.0)); advanceTimeBy(500); runCurrent()
        assertEquals(2, g.calls.size)
        // the answer to the FIRST question arrives late: it is dropped, the screen keeps waiting for the current one
        g.answers[0].second.complete(r(credits = 1)); runCurrent()
        assertNull(g.view.result); assertTrue(g.view.loading)
        g.answers[1].second.complete(r(credits = 2)); runCurrent()
        assertEquals(2, g.view.result!!.credits)
    }

    @Test fun `a request that is no longer the question is cancelled`() = runTest(StandardTestDispatcher()) {
        val g = rig()
        g.ctl.ask(inputs(1.0)); advanceTimeBy(500); runCurrent()
        val first = g.answers[0].second
        g.ctl.ask(inputs(2.0)); runCurrent()
        assertTrue("the first call is cancelled when the question changed", first.isCancelled || !first.isCompleted)
        advanceTimeBy(500); runCurrent()
        assertEquals(2, g.calls.size)
    }

    @Test fun `the last good answer stays on screen while the next one is on its way`() = runTest(StandardTestDispatcher()) {
        val g = rig()
        g.ctl.ask(inputs(1.0)); advanceTimeBy(500); runCurrent(); g.answers[0].second.complete(r(credits = 4)); runCurrent()
        g.ctl.ask(inputs(2.0))
        assertEquals(4, g.view.result!!.credits); assertTrue(g.view.loading)          // the old number, still there
        advanceTimeBy(500); runCurrent(); g.answers[1].second.complete(r(credits = 8)); runCurrent()
        assertEquals(8, g.view.result!!.credits); assertFalse(g.view.loading)
    }

    @Test fun `a failed call says failed, keeps nothing wrong on screen, and Try again asks the same question at once`() = runTest(StandardTestDispatcher()) {
        val g = rig()
        g.ctl.ask(inputs(1.0)); advanceTimeBy(500); runCurrent()
        g.answers[0].second.completeExceptionally(ApiError.Server); runCurrent()
        assertTrue(g.view.failed); assertFalse(g.view.loading)
        g.ctl.refresh(); runCurrent()                                            // no debounce for a retry
        assertEquals(2, g.calls.size); assertFalse(g.view.failed); assertTrue(g.view.loading)
        g.answers[1].second.complete(r(credits = 5)); runCurrent()
        assertEquals(5, g.view.result!!.credits); assertFalse(g.view.failed)
    }

    @Test fun `switching the quote off forgets the answer and cancels what was on its way`() = runTest(StandardTestDispatcher()) {
        val g = rig()
        g.ctl.ask(inputs(1.0)); advanceTimeBy(500); runCurrent(); g.answers[0].second.complete(r(credits = 4)); runCurrent()
        g.ctl.ask(null)
        assertEquals(QuoteView(), g.view)
        g.ctl.ask(inputs(1.0)); advanceTimeBy(500); runCurrent()
        assertEquals(2, g.calls.size)                                            // asking again after "off" asks again
    }

    // ---- the calls: the quote route, Create with the token, and the 409

    private lateinit var server: MockWebServer
    @Before fun up() { server = MockWebServer().apply { start() } }
    @After fun down() { server.close() }

    @Test fun `the quote is one POST to videos quote with the body above, and its answer is the contract's`() = kotlinx.coroutines.runBlocking {
        server.enqueue(json(body = sample))
        val api = ApiClient(configFor(server), FixedAuth())
        val q = QuoteResult.fromJson(api.quote(inputs(1.0, photos = 75).toJson(), "videos/quote"))!!
        val req = server.takeRequest()
        assertEquals("POST", req.method); assertEquals("/prod/users/user-1/videos/quote", req.url.encodedPath); assertEquals("Bearer tok-abc", req.headers["Authorization"])
        assertEquals(75, Json.parseToJsonElement(req.body!!.utf8()).jsonObject["declared"]!!.jsonObject["photos"]!!.jsonPrimitive.content.toInt())
        assertEquals(21, q.credits)
    }

    @Test fun `Create sends the price token and reads a 409 price_changed as the new price, not as an error to show`() = kotlinx.coroutines.runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        server.enqueue(json(body = """{"video_id":"v-1"}"""))
        api.startVideo("A day at the fair", "r1", CreateOptions(minutes = 1.0), priceToken = "q1.abc.def")
        assertEquals("q1.abc.def", Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject["price_token"]!!.jsonPrimitive.content)
        server.enqueue(json(body = """{"video_id":"v-2"}"""))
        api.startVideo("A day at the fair", "r2", CreateOptions(minutes = 1.0))
        assertFalse("no token, no field (a released server and a v1 flow are unchanged)", server.takeRequest().body!!.utf8().contains("price_token"))
        server.enqueue(json(code = 409, body = """{"code":"price_changed","message":"The price is now 12 credits. Please check it and try again.","credits":12,"quoted":10,"reason":"changed"}"""))
        val e = try { api.startVideo("A day at the fair", "r3", CreateOptions(minutes = 1.0), priceToken = "q1.x.y"); null } catch (x: ApiError.PriceChanged) { x }
        assertEquals(ApiError.PriceChanged(12, 10, "changed"), e)
        assertEquals("The price is now 12 credits. Tap Create to go on.", e!!.message)
        // an invalid token: quoted is null, the number is still the current one
        server.enqueue(json(code = 409, body = """{"code":"price_changed","message":"x","credits":3,"quoted":null,"reason":"token_invalid"}"""))
        val bad = try { api.startVideo("A day at the fair", "r4", CreateOptions(minutes = 1.0), priceToken = "junk"); null } catch (x: ApiError.PriceChanged) { x }
        assertEquals(ApiError.PriceChanged(3, null, "token_invalid"), bad)
        // any other 409 of Create keeps meaning "not ready"
        server.enqueue(json(code = 409, body = """{"status":"RENDERING"}"""))
        assertTrue(try { api.startVideo("A day at the fair", "r5", CreateOptions(minutes = 1.0)); false } catch (x: ApiError.NotReady) { true })
    }

    @Test fun `every quote failure is an ApiError the screen falls back from - a missing route, a refusal, a hiccup`() = kotlinx.coroutines.runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        for (code in listOf(404, 403, 400, 429, 500, 502)) {
            server.enqueue(json(code = code, body = """{"message":"x"}"""))
            val failed = try { api.quote(inputs().toJson()); false } catch (e: ApiError) { true }
            assertTrue("HTTP $code", failed)
        }
    }
}
