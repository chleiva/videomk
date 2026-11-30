package com.videomk.app

import com.videomk.app.core.*
import com.videomk.app.core.FailedCardPresentation.Primary
import kotlinx.coroutines.runBlocking
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import mockwebserver3.MockWebServer
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test

/**
 * R199, the client side of the non-retryable failures contract: a failed video carries `can_retry`, `retry_kind` (try_again | continue | edit | none) and a friendly `user_message`.
 * The card offers exactly one action for each kind, only Remove for none, shows the friendly sentence instead of the generic one, never shows raw server text, and an older server
 * (none of the three fields) keeps today's behaviour. A retry refused with a friendly sentence says it and hides the action.
 */
class RetryContractTest {
    private val now = 1_790_000_000_000L
    private fun item(json: String) = VideoItem.fromJson(Json.parseToJsonElement(json).jsonObject)
    private fun <T> inSpanish(block: () -> T): T { Txt.provider = JvmStringProvider("es"); try { return block() } finally { Txt.provider = JvmStringProvider() } }
    private fun failed(extra: String = "") = item("""{"video_id":"v1","status":"FAILED","title_or_preview":"Why octopuses are so clever","charged":false,"failed_stage":"producing","resumable":true,"can_retry":true$extra}""")
    private fun card(v: VideoItem, recovery: Boolean = true, refused: Boolean = false) = FailedCardPresentation.make(v, recovery, false, null, null, now, retryRefused = refused)

    // ---- decoding

    @Test fun `the three fields are read`() {
        val v = failed(",\"retry_kind\":\"continue\",\"user_message\":\"  The last part did not finish.  \"")
        assertEquals(RetryKind.Continue, v.retryKind); assertEquals("The last part did not finish.", v.userMessage)
        for ((word, kind) in listOf("try_again" to RetryKind.TryAgain, "continue" to RetryKind.Continue, "edit" to RetryKind.Edit, "none" to RetryKind.None))
            assertEquals(kind, failed(""","retry_kind":"$word"""").retryKind)
        assertEquals(false, item("""{"video_id":"v","status":"FAILED","can_retry":false}""").canRetry)
    }

    @Test fun `an older server sends none of them`() {
        val v = item("""{"video_id":"v1","status":"FAILED","title":"Bees"}""")
        assertNull(v.retryKind); assertNull(v.userMessage); assertFalse(v.gateFailed)
    }

    @Test fun `a word the app does not know means nothing is offered, a wrong type means not said`() {
        assertEquals(RetryKind.None, failed(""","retry_kind":"reboot"""").retryKind)
        assertNull(failed(""","retry_kind":7""").retryKind); assertNull(failed(""","retry_kind":"" """.trim()).retryKind)
        assertNull(failed(""","user_message":"  " """.trim()).userMessage); assertNull(failed(""","user_message":4""").userMessage)
    }

    // ---- one action for each kind

    @Test fun `try_again offers Try again and nothing else`() {
        val p = card(failed(""","retry_kind":"try_again""""))
        assertEquals(Primary.StartAgain, p.primary); assertEquals("Try again", Txt.s(p.primaryLabel!!)); assertNull(p.primarySub)
    }

    @Test fun `continue offers Continue from where it stopped`() {
        val p = card(failed(""","retry_kind":"continue"""", ), recovery = false)   // the capability does not matter: the server named the action
        assertEquals(Primary.Resume, p.primary); assertEquals("Continue from where it stopped", Txt.s(p.primaryLabel!!))
    }

    @Test fun `edit offers Edit and send again`() {
        val p = card(failed(""","retry_kind":"edit""""))
        assertEquals(Primary.Edit, p.primary); assertEquals("Edit and send again", Txt.s(p.primaryLabel!!)); assertEquals("Opens Create with your words", Txt.s(p.primarySub!!))
    }

    @Test fun `none offers Edit and send again, never a dead card, and never Continue or Try again`() {
        val p = card(failed(""","retry_kind":"none""""))
        assertEquals(Primary.Edit, p.primary); assertEquals("Edit and send again", Txt.s(p.primaryLabel!!)); assertNotNull(p.primarySub)
        // not Continue even though the video says it is resumable, not Try again even though can_retry is true
        assertEquals(Primary.Edit, card(item("""{"video_id":"v","status":"FAILED","resumable":true,"can_retry":true,"retry_kind":"none"}""")).primary)
    }

    @Test fun `can_retry false offers Edit and send again whatever the kind says`() {
        for (kind in listOf("try_again", "continue", "edit")) assertEquals(kind, Primary.Edit, card(item("""{"video_id":"v","status":"FAILED","can_retry":false,"retry_kind":"$kind"}""")).primary)
    }

    @Test fun `an unknown kind offers Edit and send again`() = assertEquals(Primary.Edit, card(failed(""","retry_kind":"surprise"""")).primary)

    @Test fun `a refused retry hides the action and offers Edit and send again instead`() {
        for (kind in listOf("try_again", "continue", "edit")) assertEquals(Primary.Edit, card(failed(""","retry_kind":"$kind""""), refused = true).primary)
    }

    // ---- the words

    @Test fun `the friendly sentence replaces the generic line`() {
        val v = failed(""","retry_kind":"edit","user_message":"This request is not something we can make. Change it and try again."""")
        val p = card(v)
        assertEquals("This request is not something we can make. Change it and try again.", p.whatStopped)
        assertEquals(listOf(p.whatStopped, "You weren't charged."), p.lines); assertFalse(p.spoken.contains("didn't work"))
    }

    @Test fun `without the sentence the generic line stays, never raw server text`() {
        val p = card(failed(""","retry_kind":"try_again","reject_reason":"Traceback: KeyError 'plan_key'""""))
        assertEquals("Making the scenes didn't work", p.whatStopped)
        assertFalse(p.spoken.contains("Traceback"))
    }

    @Test fun `the sentence comes in Spanish as the server wrote it, the buttons in the app language`() = inSpanish {
        val p = card(failed(""","retry_kind":"continue","user_message":"La última parte no terminó.""""))
        assertEquals("La última parte no terminó.", p.whatStopped); assertEquals("Continuar desde donde se quedó", Txt.s(p.primaryLabel!!))
        assertEquals("Editar y enviar de nuevo", Txt.s(card(failed(""","retry_kind":"edit"""")).primaryLabel!!)); assertEquals("Inténtalo de nuevo", Txt.s(card(failed(""","retry_kind":"try_again"""")).primaryLabel!!))
    }

    @Test fun `the first video gate says the free video is back`() {
        val p = card(item("""{"video_id":"v","status":"FAILED","gate_failed":true,"charged":false,"resumable":false}"""))
        assertEquals("We could not make this one good enough. Your free video is back, please try another idea.", p.whatStopped)
        inSpanish { assertTrue(card(item("""{"video_id":"v","status":"FAILED","gate_failed":true}""")).whatStopped.startsWith("No logramos")) }
        assertEquals("The server's own sentence wins", card(item("""{"video_id":"v","status":"FAILED","gate_failed":true,"user_message":"The server's own sentence wins"}""")).whatStopped)
    }

    // ---- an older server: as today

    @Test fun `no fields at all behave exactly as before`() {
        val old = item("""{"video_id":"v1","status":"FAILED","can_retry":true,"resumable":true,"failed_stage":"finishing","charged":false}""")
        assertEquals(Primary.Resume, card(old).primary); assertEquals("Finishing the video didn't work", card(old).whatStopped)
        assertEquals(Primary.StartAgain, card(old, recovery = false).primary)
        assertEquals(Primary.Edit, card(item("""{"video_id":"v1","status":"FAILED","can_retry":false}""")).primary)   // R257: never a card with no way forward
    }

    // ---- the answer to a retry

    private lateinit var server: MockWebServer
    @Before fun setUp() { server = MockWebServer().apply { start() } }
    @After fun tearDown() { server.close() }

    private val friendlyBody = """{"code":"not_retryable","message":"internal: plan_key missing","user_message":"This one can't be sent again. Edit it and send it as a new video."}"""

    @Test fun `a 409 or 422 with a friendly sentence is shown, not the raw text, and ends the retry`() = runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        for (status in listOf(409, 422)) {
            server.enqueue(json(status, friendlyBody))
            val r = api.retryVideo("v1") as RetryResult.Refused
            assertEquals("not_retryable", r.code); assertEquals("This one can't be sent again. Edit it and send it as a new video.", r.message); assertTrue(r.friendly)
            server.enqueue(json(status, friendlyBody))
            val c = api.resumeVideo("v1") as ResumeResult.Refused
            assertEquals("This one can't be sent again. Edit it and send it as a new video.", c.message); assertTrue(c.friendly)
        }
    }

    @Test fun `a refusal without the friendly sentence keeps today's behaviour`() = runBlocking {
        val api = ApiClient(configFor(server), FixedAuth())
        server.enqueue(json(409, """{"code":"not_failed","message":"It is running."}"""))
        val r = api.retryVideo("v1") as RetryResult.Refused
        assertEquals("It is running.", r.message); assertFalse(r.friendly)
        server.enqueue(json(409, """{"code":"resume_limit","message":"Continued 3 times."}"""))
        assertEquals(ResumeResult.CannotContinue("Continued 3 times.", false), api.resumeVideo("v1"))
    }
}
