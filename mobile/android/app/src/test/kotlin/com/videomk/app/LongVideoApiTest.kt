package com.videomk.app

import com.videomk.app.core.*
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.Json
import mockwebserver3.MockResponse
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/** R228 slice A: the long-video API client against a mock server (no network, no spend): paths, headers, bodies, the one token refresh and the class of every failure. */
class LongVideoApiTest {
    private lateinit var server: MockWebServer
    private lateinit var api: HttpLongVideoApi

    @Before fun setUp() {
        server = MockWebServer().apply { start() }
        Txt.provider = JvmStringProvider("en")
        api = HttpLongVideoApi(server.url("/").newBuilder().build(), FixedAuth(), appVersion = "9.9", locale = { "es" }, timeZone = { "Europe/Madrid" }, region = { "es" })
    }

    @After fun tearDown() { server.close() }

    private fun body(name: String) = LvFixtures.obj(name).toString()
    private fun fail(code: Int, text: String, vararg headers: Pair<String, String>) = MockResponse.Builder().code(code).addHeader("Content-Type", "application/json").also { b -> headers.forEach { (k, v) -> b.addHeader(k, v) } }.body(text).build()
    private fun err(block: suspend () -> Any?): LvError = try { runBlocking { block() }; fail("expected a failure"); LvError.Network } catch (e: LvException) { e.error }

    @Test fun `the quote goes to the long-videos path with the token, locale and device headers and no user id`() = runBlocking {
        server.enqueue(json(body = body("quote_max_2h.json")))
        val q = api.quote(listOf(LvFacts(7200.0, 1920, 1080, "h264", null, true, 695_000_000L)), targetSeconds = 300)
        assertEquals(24, q.credits)
        val r = server.takeRequest()
        assertEquals("POST", r.method); assertEquals("/long-videos/quote", r.url.encodedPath)
        assertEquals("Bearer tok-abc", r.headers["Authorization"]); assertEquals("es", r.headers["X-Locale"]); assertEquals("android", r.headers["X-Platform"]); assertEquals("9.9", r.headers["X-App-Version"]); assertEquals("Europe/Madrid", r.headers["X-Timezone"]); assertEquals("ES", r.headers["X-Region"])
        assertFalse("there is NO user id in the path", r.url.encodedPath.contains("user-1"))
        val b = Json.parseToJsonElement(r.body!!.utf8()).jsonObject
        assertEquals(300, b["target_seconds"]!!.jsonPrimitive.content.toInt()); assertEquals(120.0, b["videos"]!!.jsonArray[0].jsonObject["minutes"]!!.jsonPrimitive.content.toDouble(), 1e-9)
    }

    @Test fun `a quote after the upload names the upload and the trim`() = runBlocking {
        server.enqueue(json(body = body("quote_max_2h.json")))
        api.quoteUploaded(listOf(LvQuoteUpload("u1.mp4", LvTrim(1200.0, 4800.0)), LvQuoteUpload("u2.mp4")))
        val v = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject["videos"]!!.jsonArray
        assertEquals("u1.mp4", v[0].jsonObject["upload_id"]!!.jsonPrimitive.content); assertEquals(4800.0, v[0].jsonObject["trim"]!!.jsonObject["end_s"]!!.jsonPrimitive.content.toDouble(), 0.0)
        assertFalse(v[1].jsonObject.containsKey("trim"))
    }

    @Test fun `the upload routes carry the slot, the part numbers and the ETags`() = runBlocking {
        server.enqueue(json(201, """{"upload_id":"u1.mp4","multipart":{"part_size_bytes":67108864,"parts":11,"max_urls_per_call":50,"url_expires_in":3600},"max_bytes":20000000000,"expires_in":86400,"kept_days":7}"""))
        val slot = api.uploadSlot(728_547_863L, "video/mp4", multipart = true)
        assertTrue(slot.multipart); assertEquals(67108864L, slot.partSizeBytes); assertEquals(11, slot.parts); assertEquals(50, slot.maxUrlsPerCall); assertEquals(7, slot.keptDays)
        var b = Json.parseToJsonElement(server.takeRequest().body!!.utf8()).jsonObject
        assertEquals("true", b["multipart"]!!.jsonPrimitive.content); assertEquals(728547863L, b["size_bytes"]!!.jsonPrimitive.content.toLong())
        server.enqueue(json(body = """{"urls":[{"part_number":1,"url":"https://s3.example/1"},{"part_number":2,"url":"https://s3.example/2"}],"expires_in":3600}"""))
        assertEquals(listOf(1, 2), api.partUrls("u1.mp4", listOf(1, 2)).map { it.partNumber })
        val pr = server.takeRequest(); assertEquals("/long-videos/upload-slot/parts", pr.url.encodedPath)
        server.enqueue(json(body = """{"upload_id":"u1.mp4","size_bytes":728547863,"kept_days":7}"""))
        val done = api.completeUpload("u1.mp4", listOf(LvDonePart(1, "\"e1\""), LvDonePart(2, "\"e2\"")))
        assertEquals(728547863L, done.sizeBytes)
        val cr = server.takeRequest(); assertEquals("/long-videos/upload-slot/complete", cr.url.encodedPath)
        b = Json.parseToJsonElement(cr.body!!.utf8()).jsonObject
        assertEquals("\"e2\"", b["parts"]!!.jsonArray[1].jsonObject["etag"]!!.jsonPrimitive.content)
        server.enqueue(json(201, """{"upload_id":"u2.mp4","upload":{"url":"https://s3.example/post","fields":{"key":"k","policy":"p"}},"max_bytes":5000000000}"""))
        val single = api.uploadSlot(1000, "video/mp4", false)
        assertFalse(single.multipart); assertEquals("https://s3.example/post", single.postUrl); assertEquals("k", single.postFields["key"])
    }

    @Test fun `Start sends the one client request id in the body and the idempotency header, and a duplicate is a success`() = runBlocking {
        server.enqueue(json(202, body("job_queued.json")))
        val id = "lv-11111111-2222-3333-4444-555555555555"
        val job = api.start(LvStartRequest(listOf(LvStartVideo("u1.mp4", "a.mp4")), id, "The key decisions"))
        assertEquals("queued", job.status)
        val r = server.takeRequest()
        assertEquals("/long-videos", r.url.encodedPath); assertEquals(id, r.headers["Idempotency-Key"]); assertEquals(id, Json.parseToJsonElement(r.body!!.utf8()).jsonObject["client_request_id"]!!.jsonPrimitive.content)
        server.enqueue(json(200, LvFixtures.obj("job_queued.json").toString().replace("{\"id\"", "{\"duplicate\":true,\"id\"")))
        assertTrue(api.start(LvStartRequest(listOf(LvStartVideo("u1.mp4", "a.mp4")), id)).duplicate)
    }

    @Test fun `status, list, cancel and resume use their routes`() = runBlocking {
        server.enqueue(json(body = body("job_running_chunks.json"))); assertEquals("running", api.job("5c88").status)
        assertEquals("GET", server.takeRequest().method.also { })
        server.enqueue(json(body = body("list_page1.json"))); val page = api.list(limit = 99, cursor = "abc.def")
        assertEquals(2, page.items.size)
        val lr = server.takeRequest(); assertEquals("/long-videos", lr.url.encodedPath); assertEquals("50", lr.url.queryParameter("limit")); assertEquals("abc.def", lr.url.queryParameter("cursor"))
        server.enqueue(json(body = body("job_cancelled.json"))); assertEquals("cancelled", api.cancel("5c88", deleteOriginals = true).status)
        val cr = server.takeRequest(); assertEquals("/long-videos/5c88/cancel", cr.url.encodedPath); assertEquals("true", Json.parseToJsonElement(cr.body!!.utf8()).jsonObject["delete_originals"]!!.jsonPrimitive.content)
        server.enqueue(json(202, body("job_queued.json").replace("\"status\":\"queued\"", "\"status\":\"queued\",\"resumed\":true"))); assertTrue(api.resume("5c88").resumed)
        assertEquals("/long-videos/5c88/resume", server.takeRequest().url.encodedPath)
    }

    @Test fun `a 401 refreshes the token once and sends the call again, a second 401 is the sign-in end`() {
        class Refreshing : AuthorizationProviding {
            var refreshed = 0
            override suspend fun authorization() = Authorization("old", "user-1")
            override suspend fun reauthorized(rejected: Authorization): Authorization? { refreshed++; return Authorization("new", "user-1") }
        }
        val auth = Refreshing()
        val a = HttpLongVideoApi(server.url("/"), auth)
        server.enqueue(fail(401, """{"message":"Unauthorized"}""")); server.enqueue(json(body = body("quote_max_2h.json")))
        assertEquals(24, runBlocking { a.quote(listOf(LvFacts(60.0))) }.credits)
        assertEquals("Bearer old", server.takeRequest().headers["Authorization"]); assertEquals("Bearer new", server.takeRequest().headers["Authorization"]); assertEquals(1, auth.refreshed)
        server.enqueue(fail(401, "{}")); server.enqueue(fail(401, "{}"))
        assertSame(LvError.SignIn, err { a.job("x") })
    }

    @Test fun `every refusal of the contract comes out as its class with the server's sentence`() {
        val e1 = err { server.enqueue(fail(403, LvFixtures.obj("err_plan_no_long_video.json")["body"].toString())); api.quote(listOf(LvFacts(60.0))) }
        assertTrue(e1 is LvError.PlanNoLongVideo && e1.requiresPlan == "pro")
        val e2 = err { server.enqueue(fail(429, LvFixtures.obj("err_daily_limit.json")["body"].toString(), "Retry-After" to "41230")); api.start(LvStartRequest(listOf(LvStartVideo("u", null)), "lv-12345678")) }
        assertTrue(e2 is LvError.DailyLimit && e2.resetsInSeconds == 41230)
        val e3 = err { server.enqueue(fail(402, LvFixtures.obj("err_insufficient_credits.json")["body"].toString())); api.start(LvStartRequest(listOf(LvStartVideo("u", null)), "lv-12345678")) }
        assertTrue(e3 is LvError.InsufficientCredits && e3.message == "This needs 24 credits and you have 10.")
        val e4 = err { server.enqueue(fail(400, LvFixtures.obj("err_bad_cursor.json")["body"].toString())); api.list(cursor = "x") }
        assertSame(LvError.BadCursor, e4)
        val e5 = err { server.enqueue(fail(502, "<html>Bad gateway</html>")); api.job("x") }
        assertTrue(e5 is LvError.Server)
        val e6 = err { server.enqueue(fail(409, LvFixtures.obj("err_still_settling.json")["body"].toString())); api.resume("x") }
        assertTrue(e6 is LvError.StillSettling)
    }

    @Test fun `a lost connection is the connection class and a 200 that is not the contract is ours`() {
        server.close()
        assertSame(LvError.Network, err { api.job("x") })
        server = MockWebServer().apply { start() }
        val a = HttpLongVideoApi(server.url("/"), FixedAuth())
        server.enqueue(json(body = """{"nothing":"useful"}"""))
        assertTrue(err { a.job("x") } is LvError.Server)
        server.enqueue(json(body = "not json at all"))
        assertTrue(err { a.job("x") } is LvError.Server)
    }
}
