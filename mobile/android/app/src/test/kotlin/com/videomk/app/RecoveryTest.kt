package com.videomk.app

import com.videomk.app.core.ApiClient
import com.videomk.app.core.ApiError
import com.videomk.app.core.Capabilities
import com.videomk.app.core.FailedCardPresentation
import com.videomk.app.core.FailedCardPresentation.Primary
import com.videomk.app.core.FailedStage
import com.videomk.app.core.ResumeResult
import com.videomk.app.core.ResumeRules
import com.videomk.app.core.Txt
import com.videomk.app.core.VideoCardInfo
import com.videomk.app.core.VideoItem
import com.videomk.app.core.VideoRecoveryCaps
import com.videomk.app.core.VideoStatus
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Before
import org.junit.Test
import java.time.Instant

/** Continue a failed video from where it stopped (docs/VIDEO_RECOVERY_2026-11-29.md): decoding, the answers of the resume route, and what the failed and in-progress cards say. */
class RecoveryTest {
    private val nowMillis = 1_790_000_000_000L
    private fun ago(seconds: Long) = Instant.ofEpochMilli(nowMillis).minusSeconds(seconds).toString()
    private fun item(json: String): VideoItem = VideoItem.fromJson(Json.parseToJsonElement(json).jsonObject)
    private fun <T> inSpanish(block: () -> T): T { Txt.provider = JvmStringProvider("es"); try { return block() } finally { Txt.provider = JvmStringProvider() } }

    // ---- decoding

    @Test fun `the new fields are read from a failed item`() {
        val v = item("""{"video_id":"v1","status":"FAILED","title_or_preview":"Why octopuses are so clever","charged":false,"requested_minutes":3,"requested_aspect":"9:16","resumable":true,"failed_stage":"finishing","resumes_left":2,"can_retry":true}""")
        assertEquals("Why octopuses are so clever", v.titleOrPreview); assertEquals(false, v.charged); assertEquals(3.0, v.requestedMinutes!!, 0.0); assertEquals("9:16", v.requestedAspect)
        assertEquals(true, v.resumable); assertEquals(FailedStage.Finishing, v.failedStage); assertEquals(2, v.resumesLeft); assertEquals(true, v.canRetry)
        assertEquals(VideoStatus.Failed, v.status)
    }

    @Test fun `an older server omits them all`() {
        val v = item("""{"video_id":"v1","status":"FAILED","title":"Bees"}""")
        assertNull(v.titleOrPreview); assertNull(v.charged); assertNull(v.requestedMinutes); assertNull(v.requestedAspect)
        assertNull(v.resumable); assertNull(v.failedStage); assertNull(v.resumesLeft)
    }

    @Test fun `a wrong type or an unknown word never fails the video`() {
        val v = item("""{"video_id":"v1","status":"FAILED","title_or_preview":"  ","charged":"no","requested_minutes":"3","requested_aspect":7,"resumable":"yes","failed_stage":"cooling","resumes_left":"x"}""")
        assertNull(v.titleOrPreview); assertNull(v.charged); assertNull(v.requestedMinutes); assertNull(v.requestedAspect)
        assertNull(v.resumable); assertNull(v.failedStage); assertNull(v.resumesLeft)
        assertEquals("v1", v.id); assertEquals(VideoStatus.Failed, v.status)
        assertNull(item("""{"video_id":"v2","status":"FAILED","requested_minutes":0}""").requestedMinutes)
    }

    @Test fun `each failed stage is known`() {
        for ((word, stage) in listOf("planning" to FailedStage.Planning, "producing" to FailedStage.Producing, "finishing" to FailedStage.Finishing))
            assertEquals(stage, item("""{"video_id":"v","status":"FAILED","failed_stage":"$word"}""").failedStage)
    }

    @Test fun `a changed field counts as a visible change`() {
        val a = item("""{"video_id":"v1","status":"FAILED","resumable":true,"failed_stage":"finishing"}""")
        val b = item("""{"video_id":"v1","status":"FAILED","resumable":false,"failed_stage":"finishing"}""")
        assertTrue(a == a.copy()); assertFalse(a == b)
    }

    @Test fun `capabilities say whether recovery is on`() {
        fun caps(extra: String) = Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"platforms":[]$extra}""").jsonObject)
        val on = caps(""","video_recovery":{"available":true,"max_resumes":3}""")
        val off = caps(""","video_recovery":{"available":false}""")
        assertEquals(VideoRecoveryCaps(true, 3), on.videoRecovery); assertTrue(on.recoveryAvailable)
        assertEquals(false, off.videoRecovery?.available); assertFalse(off.recoveryAvailable)
        assertNull(caps("").videoRecovery); assertFalse(caps("").recoveryAvailable)
        assertNull(caps(""","video_recovery":"yes"""").videoRecovery)
    }

    // ---- what the resume route answers

    @Test fun `started and already running`() {
        assertEquals(ResumeResult.Resumed(2), ResumeRules.result(202, """{"message":"resumed","video_id":"v1","status":"ASSETS_CREATION","resumes":1,"resumes_left":2,"failed_stage":"producing"}"""))
        assertEquals(ResumeResult.Resumed(null), ResumeRules.result(202, ""))
        assertEquals(ResumeResult.AlreadyRunning, ResumeRules.result(200, """{"message":"already running","video_id":"v1"}"""))
    }

    @Test fun `cannot continue carries the servers words`() {
        assertEquals(ResumeResult.CannotContinue("Nothing to continue from."), ResumeRules.result(409, """{"code":"not_resumable","message":"Nothing to continue from."}"""))
        assertEquals(ResumeResult.CannotContinue("Continued 3 times."), ResumeRules.result(409, """{"code":"resume_limit","message":"Continued 3 times."}"""))
    }

    @Test fun `other refusals are shown and the list is read again`() {
        assertEquals(ResumeResult.Refused("not_failed", "It is running."), ResumeRules.result(409, """{"code":"not_failed","message":"It is running."}"""))
        assertEquals(ResumeResult.Refused("not_found", "No such video."), ResumeRules.result(404, """{"code":"not_found","message":"No such video."}"""))
        assertEquals(ResumeResult.Refused("refused", Txt.s(com.videomk.app.R.string.err_server)), ResumeRules.result(409, ""))
    }

    @Test fun `a server without the route is unsupported`() {
        assertEquals(ResumeResult.Unsupported, ResumeRules.result(403, """{"message":"Missing Authentication Token"}"""))
        assertEquals(ResumeResult.Unsupported, ResumeRules.result(404, ""))
        assertEquals(ResumeResult.Unsupported, ResumeRules.result(405, "not json"))
    }

    @Test fun `session and maintenance are thrown`() {
        for ((code, body, err) in listOf(Triple(401, "", ApiError.Unauthorized), Triple(503, """{"message":"maintenance"}""", ApiError.Server), Triple(500, "", ApiError.Server), Triple(402, "{}", ApiError.Server))) {
            try { ResumeRules.result(code, body); fail("expected $err for $code") } catch (e: ApiError) { assertEquals(err, e) }
        }
    }

    // ---- the route itself

    private lateinit var server: MockWebServer
    @Before fun setUp() { server = MockWebServer().apply { start() } }
    @After fun tearDown() { server.close() }

    @Test fun `resume posts to the resume route with no body of its own and the locale`() = runBlocking {
        val api = ApiClient(configFor(server), FixedAuth(), appVersion = "9.9", locale = { "es" })
        server.enqueue(json(202, """{"message":"resumed","resumes_left":1}"""))
        assertEquals(ResumeResult.Resumed(1), api.resumeVideo("v1"))
        val r = server.takeRequest()
        assertEquals("POST", r.method); assertEquals("/prod/users/user-1/videos/v1/resume", r.url.encodedPath)
        assertEquals("android", r.headers["X-Platform"]); assertEquals("es", r.headers["X-Locale"]); assertEquals("Bearer tok-abc", r.headers["Authorization"])
        server.enqueue(json(409, """{"code":"resume_limit","message":"Continued 3 times."}"""))
        assertEquals(ResumeResult.CannotContinue("Continued 3 times."), api.resumeVideo("v1"))
        server.enqueue(json(503, """{"message":"maintenance"}"""))
        try { api.resumeVideo("v1"); fail() } catch (e: ApiError) { assertEquals(ApiError.Server, e) }
    }

    // ---- the failed card

    private fun failed(stage: String?, resumable: Boolean?, charged: Boolean?, canRetry: Boolean = true, extra: String = ""): VideoItem {
        var f = """{"video_id":"v1","status":"FAILED","can_retry":$canRetry,"title_or_preview":"Why octopuses are so clever","requested_minutes":3,"requested_aspect":"16:9","created_at":"${ago(3 * 3600)}""""
        if (stage != null) f += ""","failed_stage":"$stage""""
        if (resumable != null) f += ""","resumable":$resumable"""
        if (charged != null) f += ""","charged":$charged"""
        return item("$f$extra}")
    }
    private fun card(v: VideoItem, recovery: Boolean = true, refused: Boolean = false, brief: String? = null) = FailedCardPresentation.make(v, recovery, refused, brief, null, nowMillis)

    @Test fun `what stopped is said in plain words for each stage`() {
        val want = listOf("planning" to "Writing the story didn't work", "producing" to "Making the scenes didn't work", "finishing" to "Finishing the video didn't work", null to "This video didn't finish")
        for ((stage, line) in want) assertEquals(line, card(failed(stage, true, false)).whatStopped)
    }

    @Test fun `every stage, resumable and charged combination`() {
        for (stage in listOf("planning", "producing", "finishing", null)) for (resumable in listOf(true, false)) for (charged in listOf(false, true, null)) {
            val p = card(failed(stage, resumable, charged))
            assertEquals(if (resumable) Primary.Resume else Primary.StartAgain, p.primary)
            assertEquals(if (resumable) com.videomk.app.R.string.failed_resume else com.videomk.app.R.string.failed_start_again, p.primaryLabel)
            assertEquals(if (resumable) com.videomk.app.R.string.failed_resume_sub else com.videomk.app.R.string.failed_start_again_sub, p.primarySub)
            assertEquals(when (charged) { false -> "You weren't charged."; null -> "No credits were used."; true -> null }, p.chargedLine)
            assertEquals("Why octopuses are so clever", p.title)
            assertEquals(listOfNotNull(p.whatStopped, p.chargedLine), p.lines)
        }
    }

    @Test fun `the buttons say what they do`() {
        val c = card(failed("finishing", true, false))
        assertEquals("Continue from where it stopped", Txt.s(c.primaryLabel!!)); assertEquals("Uses what is already made. No new charge.", Txt.s(c.primarySub!!))
        val s = card(failed("planning", false, false))
        assertEquals("Start again", Txt.s(s.primaryLabel!!)); assertTrue(Txt.s(s.primarySub!!).contains("credits"))
    }

    @Test fun `the card is the same words in Spanish`() = inSpanish {
        val c = card(failed("finishing", true, false))
        assertEquals("No se pudo terminar el video", c.whatStopped); assertEquals("No se te cobró.", c.chargedLine)
        assertEquals("Continuar desde donde se quedó", Txt.s(c.primaryLabel!!)); assertEquals("Usa lo que ya está hecho. Sin nuevo cargo.", Txt.s(c.primarySub!!))
        assertEquals("Empezar de nuevo", Txt.s(card(failed("planning", false, true)).primaryLabel!!))
        assertEquals("Horizontal 16:9", c.chips[1]); assertEquals("hace 3 h", c.chips[2])
    }

    @Test fun `a video the server says was charged never claims it was not`() {
        assertNull(card(failed("producing", true, true)).chargedLine)
        assertFalse(card(failed("producing", true, true)).spoken.contains("charged"))
        assertTrue(card(failed("producing", true, false)).spoken.endsWith("You weren't charged."))
    }

    @Test fun `recovery unavailable keeps the old Try again and never Continue`() {
        val p = card(failed("finishing", true, false), recovery = false)
        assertEquals(Primary.StartAgain, p.primary); assertEquals(com.videomk.app.R.string.common_try_again, p.primaryLabel); assertNull(p.primarySub)
        assertEquals(Primary.StartAgain, card(item("""{"video_id":"v1","status":"FAILED","title":"Bees"}"""), recovery = false).primary)
    }

    @Test fun `a refusal or the resume limit switches the card to Start again`() {
        assertEquals(Primary.StartAgain, card(failed("finishing", true, false), refused = true).primary)
        assertEquals(Primary.StartAgain, card(failed("finishing", true, false, extra = ""","resumes_left":0""")).primary)
        assertEquals(Primary.Resume, card(failed("finishing", true, false, extra = ""","resumes_left":1""")).primary)
    }

    @Test fun `when the server says it cannot be tried again the card offers Edit and send again`() {
        val p = card(failed("planning", false, false, canRetry = false))
        assertEquals(Primary.Edit, p.primary); assertNotNull(p.primaryLabel); assertNotNull(p.primarySub)   // R257
        assertEquals(Primary.Resume, card(failed("finishing", true, false, canRetry = false)).primary)   // continuing is its own route
    }

    // ---- what the card says it is

    @Test fun `never the words Untitled video when a preview exists, and never when nothing is known`() {
        val untitled = Txt.s(com.videomk.app.R.string.video_untitled)
        assertEquals("Why octopuses are so clever", VideoCardInfo.title(item("""{"video_id":"v","status":"FAILED","title_or_preview":"Why octopuses are so clever","title":"Bees"}""")))
        assertEquals("Bees", VideoCardInfo.title(item("""{"video_id":"v","status":"FAILED","title":"Bees"}""")))
        assertEquals("My own words", VideoCardInfo.title(item("""{"video_id":"v","status":"FAILED"}"""), "  My own words "))
        for (bare in listOf(item("""{"video_id":"v","status":"FAILED"}"""), item("""{"video_id":"v","status":"CANCELLED","title":""}"""))) {
            assertEquals("Your video", VideoCardInfo.title(bare)); assertFalse(VideoCardInfo.title(bare) == untitled)
        }
    }

    @Test fun `a long request is cut at a word on one line with an ellipsis`() {
        val long = "A calm tour of the old town in Lisbon,\nwith fado at sunset and the tram that climbs the hill past the cathedral and the river"
        val t = VideoCardInfo.preview(long)
        assertTrue(t.endsWith("…")); assertTrue(t.length <= VideoCardInfo.PREVIEW_LIMIT + 1); assertFalse(t.contains("\n"))
        assertTrue(long.replace("\n", " ").startsWith(t.removeSuffix("…")))
        assertEquals("Short one", VideoCardInfo.preview("Short   one"))
    }

    @Test fun `chips are length, shape and when, and a fact the server did not say is left out`() {
        val v = item("""{"video_id":"v","status":"RENDERING","requested_minutes":2,"requested_aspect":"9:16","created_at":"${ago(300)}"}""")
        assertEquals(listOf("2 min", "Vertical 9:16", "5 min ago"), VideoCardInfo.make(v, nowMillis = nowMillis).chips)
        assertEquals(emptyList<String>(), VideoCardInfo.make(item("""{"video_id":"v","status":"RENDERING"}"""), nowMillis = nowMillis).chips)
        // the real length of a finished video beats what was asked for; the phone's own memory is only the last resort
        assertEquals(Txt.s(com.videomk.app.R.string.len_short_minutes, "1.5"), VideoCardInfo.lengthChip(item("""{"video_id":"v","status":"COMPLETE","duration_s":90,"requested_minutes":3}"""), 5.0))
        assertEquals(Txt.s(com.videomk.app.R.string.len_short_minutes, "5"), VideoCardInfo.lengthChip(item("""{"video_id":"v","status":"RENDERING"}"""), 5.0))
        assertEquals("Landscape 16:9", VideoCardInfo.shapeChip("16:9")); assertEquals("Square 1:1", VideoCardInfo.shapeChip("1:1")); assertEquals("Portrait 4:5", VideoCardInfo.shapeChip("4:5")); assertEquals("3:2", VideoCardInfo.shapeChip("3:2")); assertNull(VideoCardInfo.shapeChip(""))
        assertEquals("Vertical 9:16", VideoCardInfo.make(item("""{"video_id":"v","status":"FAILED","aspect":"9:16"}"""), nowMillis = nowMillis).chips.first())
    }

    @Test fun `the in-progress card says what the video is too`() {
        val running = item("""{"video_id":"f1","status":"ASSETS_CREATION","title_or_preview":"A calm tour of the old town in Lisbon","requested_minutes":2,"requested_aspect":"16:9","created_at":"${ago(300)}"}""")
        val c = VideoCardInfo.make(running, nowMillis = nowMillis)
        assertEquals("A calm tour of the old town in Lisbon", c.title); assertEquals(3, c.chips.size)
        assertNotNull(running.status as? VideoStatus.Running)
    }
}
