package com.videomk.app

import com.videomk.app.core.ApiClient
import com.videomk.app.core.FeedbackResult
import com.videomk.app.core.ReportApi
import com.videomk.app.core.ReportFlow
import com.videomk.app.core.ReportReason
import com.videomk.app.core.ReportRules
import com.videomk.app.core.ReportStage
import com.videomk.app.core.Txt
import kotlinx.coroutines.runBlocking
import mockwebserver3.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

/** "Report this video" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md): the sheet's logic and the request on the existing feedback route. */
class ReportTest {
    @Before fun strings() { Txt.provider = JvmStringProvider() }

    private class Fake(val results: ArrayDeque<FeedbackResult>) : ReportApi {
        val sent = mutableListOf<Triple<String, ReportReason, String>>()
        override suspend fun sendReport(videoId: String, reason: ReportReason, text: String): FeedbackResult { sent += Triple(videoId, reason, text); return results.removeFirst() }
    }

    @Test fun `a reason is required and never preselected`() = runBlocking {
        val api = Fake(ArrayDeque(listOf(FeedbackResult.Sent))); val flow = ReportFlow(api, "20261130T101010-abcd1234")
        assertEquals(null, flow.reason); assertFalse(flow.canSend)
        flow.send(); assertTrue(api.sent.isEmpty()); assertEquals(ReportStage.Editing, flow.stage.value)
        flow.pick(ReportReason.Privacy); assertTrue(flow.canSend)
        flow.pick(ReportReason.Privacy); assertEquals(ReportReason.Privacy, flow.reason)   // a report always has a reason
    }

    @Test fun `sends the video, the reason and the trimmed optional text`() = runBlocking {
        val api = Fake(ArrayDeque(listOf(FeedbackResult.Sent, FeedbackResult.Sent))); val flow = ReportFlow(api, "vid-12345678")
        flow.pick(ReportReason.Misleading); flow.edit("  The second scene has the wrong facts.  "); flow.send()
        assertEquals(ReportStage.Sent, flow.stage.value); assertEquals(Triple("vid-12345678", ReportReason.Misleading, "The second scene has the wrong facts."), api.sent[0])
        assertFalse("no second report from the same sheet", flow.canSend)
        val empty = ReportFlow(api, "vid-12345678"); empty.pick(ReportReason.Harmful); empty.send(); assertEquals("", api.sent[1].third)
        assertEquals(1000, ReportRules.clamp("x".repeat(1500)).length); assertEquals(1000, ReportRules.MAX)
    }

    @Test fun `a failure keeps what was typed and retry works`() = runBlocking {
        val api = Fake(ArrayDeque(listOf(FeedbackResult.Offline, FeedbackResult.RateLimited, FeedbackResult.Failed, FeedbackResult.Invalid, FeedbackResult.Sent)))
        val flow = ReportFlow(api, "vid-12345678"); flow.pick(ReportReason.Other); flow.edit("Something is off")
        for (r in listOf(FeedbackResult.Offline, FeedbackResult.RateLimited, FeedbackResult.Failed, FeedbackResult.Invalid)) {
            flow.send(); assertEquals(ReportStage.Failed(r), flow.stage.value); assertEquals("Something is off", flow.text); assertEquals(ReportReason.Other, flow.reason); assertTrue(flow.canSend)
            assertFalse(ReportFlow.errorText(r).isBlank())
        }
        flow.send(); assertEquals(ReportStage.Sent, flow.stage.value)
    }

    @Test fun `no server is a plain failure`() = runBlocking {
        val flow = ReportFlow(null, "vid-12345678"); flow.pick(ReportReason.Harmful); flow.send()
        assertEquals(ReportStage.Failed(FeedbackResult.Failed), flow.stage.value)
    }

    @Test fun `the request is the content report on the feedback route and statuses map`() = runBlocking {
        val server = MockWebServer(); server.start()
        try {
            repeat(4) { server.enqueue(json(code = listOf(202, 429, 400, 500)[it], body = if (it == 0) """{"ok":true}""" else """{"error":"x"}""")) }
            val api = ApiClient(configFor(server), FixedAuth(), appVersion = "1.2.3", locale = { "es" })
            assertEquals(FeedbackResult.Sent, api.sendReport("20261130T101010-abcd1234", ReportReason.Misleading, "  Datos incorrectos  "))
            val req = server.takeRequest()
            assertEquals("/prod/users/user-1/feedback", req.url.encodedPath); assertEquals("POST", req.method); assertEquals("Bearer tok-abc", req.headers["Authorization"])
            assertEquals("""{"kind":"content_report","video_id":"20261130T101010-abcd1234","reason":"misleading","text":"Datos incorrectos","app":"android","version":"1.2.3","locale":"es","context":"video_menu"}""",
                kotlinx.serialization.json.Json.parseToJsonElement(req.body!!.utf8()).toString())
            assertEquals(FeedbackResult.RateLimited, api.sendReport("vid-12345678", ReportReason.Other, ""))
            assertEquals(FeedbackResult.Invalid, api.sendReport("vid-12345678", ReportReason.Other, ""))
            assertEquals(FeedbackResult.Failed, api.sendReport("vid-12345678", ReportReason.Other, ""))
        } finally { server.close() }
    }

    @Test fun `the reasons are the server's reasons`() {
        assertEquals(listOf("harmful", "misleading", "privacy", "other"), ReportReason.entries.map { it.wire })
    }
}
