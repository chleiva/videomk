package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Test

/** R228 slice A: the wire shapes read from the recorded answers. */
class LongVideoModelsTest {
    @Test fun `the long_video block of the capabilities is read, and absent means null`() {
        val pro = LvCaps.fromJson(LvFixtures.obj("caps_pro_available.json").jsonObject["long_video"]!!.jsonObject)!!
        assertTrue(pro.available); assertTrue(pro.enabled); assertFalse(pro.paused); assertNull(pro.requiresPlan)
        assertEquals(30.0, pro.maxMinutes, 0.0); assertEquals(31.5, pro.maxMinutesAllowed, 0.0); assertEquals(10, pro.dailyJobs)
        assertEquals(4, pro.maxVideos); assertEquals(20, pro.maxFileGb); assertEquals(5.0, pro.creditMinutes, 0.0)
        assertFalse("the trim flag absent means no Trim", pro.trim)
        assertEquals(setOf("free", "pro", "max"), pro.plans.keys); assertEquals(2, pro.plans["free"]!!.dailyJobs)
        assertEquals("the top plan limit with its tolerance", 123.6, pro.topMaxMinutes()!!, 1e-9)
        assertTrue(LvCaps.fromJson(LvFixtures.obj("caps_max_trim.json").jsonObject["long_video"]!!.jsonObject)!!.trim)
        val locked = LvCaps.fromJson(LvFixtures.obj("caps_free_locked.json").jsonObject["long_video"]!!.jsonObject)!!
        assertFalse(locked.available); assertFalse(locked.enabled); assertEquals("pro", locked.requiresPlan)
        val none = LvCaps.fromJson(LvFixtures.obj("caps_off_no_plan.json").jsonObject["long_video"]!!.jsonObject)!!
        assertFalse(none.available); assertNull(none.requiresPlan)
        assertTrue(LvCaps.fromJson(LvFixtures.obj("caps_paused.json").jsonObject["long_video"]!!.jsonObject)!!.paused)
        assertNull(LvCaps.fromJson(null))
    }

    @Test fun `Capabilities carries the block only when the server sent it`() {
        val withBlock = Capabilities.fromJson(kotlinx.serialization.json.JsonObject(LvFixtures.obj("caps_pro_available.json") + mapOf("aspects" to LvFixtures.obj("caps_absent.json")["aspects"]!!, "resolutions" to kotlinx.serialization.json.JsonArray(listOf(kotlinx.serialization.json.JsonObject(mapOf("id" to kotlinx.serialization.json.JsonPrimitive("1080p"))))))))
        assertTrue(withBlock.longVideo?.available == true)
        val without = Capabilities.fromJson(kotlinx.serialization.json.JsonObject(LvFixtures.obj("caps_absent.json") + mapOf("resolutions" to kotlinx.serialization.json.JsonArray(listOf(kotlinx.serialization.json.JsonObject(mapOf("id" to kotlinx.serialization.json.JsonPrimitive("1080p"))))))))
        assertNull(without.longVideo)
    }

    @Test fun `the real 2 hour quote is 24 credits and 120 minutes`() {
        val q = LvQuote.fromJson(LvFixtures.obj("quote_max_2h.json"))
        assertEquals(24, q.credits); assertTrue(q.ok); assertEquals("max", q.plan); assertEquals(120.0, q.maxVideoMinutes!!, 0.0); assertEquals(123.6, q.maxVideoMinutesAllowed!!, 1e-9)
        assertEquals(60, q.balance); assertEquals(true, q.enoughCredits); assertEquals(335, q.etaP50); assertEquals(503, q.etaP90)
        assertEquals(1, q.videos.size); assertEquals(120.0, q.videos[0].minutes, 0.0); assertTrue(q.videos[0].uploadId!!.endsWith(".mp4"))
    }

    @Test fun `a quote of two videos is the sum the server says and a short balance is read`() {
        val q = LvQuote.fromJson(LvFixtures.obj("quote_pro_two_videos.json"))
        assertEquals(4, q.credits); assertEquals(listOf(3, 1), q.videos.map { it.credits }); assertEquals(q.credits, q.videos.sumOf { it.credits }); assertTrue(q.etaLong)
        assertEquals(false, LvQuote.fromJson(LvFixtures.obj("quote_balance_short.json")).enoughCredits)
        val over = LvQuote.fromJson(LvFixtures.obj("quote_pro_over_limit.json"))
        assertFalse(over.ok); assertEquals(1, over.issues.size); assertEquals(31.5, over.maxVideoMinutesAllowed!!, 0.0)
    }

    @Test fun `the job answer is read for every state`() {
        val q = LvJob.fromJson(LvFixtures.obj("job_queued.json"))
        assertEquals("queued", q.status); assertTrue(q.running); assertFalse(q.terminal); assertEquals(24, q.credits!!.reserved); assertFalse(q.duplicate)
        val r = LvJob.fromJson(LvFixtures.obj("job_running_chunks.json"))
        assertEquals("chunks", r.stage); assertEquals(15, r.progress.single().pct); assertEquals(318, r.etaSeconds); assertTrue(r.canCancel); assertTrue(r.etaLong); assertNotNull(r.etaNote)
        val o = LvJob.fromJson(LvFixtures.obj("job_running_overrun.json"))
        assertNull(o.etaSeconds); assertTrue(o.etaOverrun)
        val d = LvJob.fromJson(LvFixtures.obj("job_done.json"))
        assertTrue(d.terminal); assertEquals("https://example.invalid/summary.mp4", d.result!!.videos.single().summaryVideoUrl); assertEquals(3600, d.result!!.expiresIn); assertFalse(d.result!!.expired)
        val g = LvJob.fromJson(LvFixtures.obj("job_degraded.json"))
        assertTrue(g.degraded); assertEquals(3, g.credits!!.refunded); assertNotNull(g.userMessage)
        val two = LvJob.fromJson(LvFixtures.obj("job_two_videos_running.json"))
        assertEquals(2, two.videos); assertEquals(75, LvRules.overallPct(two.progress))
        assertEquals("v2", two.progress[1].videoId)
    }

    @Test fun `the list carries the cursor, the source, the brief and the expired marker`() {
        val p = LvListPage.fromJson(LvFixtures.obj("list_page1.json"))
        assertEquals(2, p.items.size); assertNotNull(p.nextCursor); assertEquals(2, p.limit)
        val first = p.items[0]
        assertEquals("Team offsite.mp4", first.sourceName); assertEquals(118.4, first.sourceMinutes!!, 0.0); assertEquals("the key decisions", first.prompt); assertEquals(1, first.sourceVideos)
        assertEquals("https://example.invalid/s.mp4", p.items[1].result!!.videos.single().summaryVideoUrl)
        val last = LvListPage.fromJson(LvFixtures.obj("list_last_expired.json"))
        assertNull(last.nextCursor); assertTrue(last.items.single().result!!.expired); assertEquals(30, last.items.single().result!!.keptDays)
        assertTrue(LvListPage.fromJson(LvFixtures.obj("list_empty.json")).items.isEmpty())
    }

    @Test fun `the Start body carries the brief, the length only when chosen, the clean name, the trim and one id`() {
        val id = LvStartRequest.newClientRequestId()
        assertTrue(id.startsWith("lv-") && LvStartRequest.validId(id)); assertTrue(id != LvStartRequest.newClientRequestId())
        val full = LvStartRequest(listOf(LvStartVideo("u1.mp4", " Interview,\n Marta.mov ", LvTrim(1200.0, 4800.0)), LvStartVideo("u2.mp4", null)), id, "The key decisions", 300, "es", true).toJson()
        assertEquals("The key decisions", full["prompt"]!!.jsonPrimitive.content); assertEquals(300, full["target_seconds"]!!.jsonPrimitive.content.toInt()); assertEquals("es", full["language"]!!.jsonPrimitive.content)
        assertEquals("true", full["mixed_languages"]!!.jsonPrimitive.content); assertEquals(id, full["client_request_id"]!!.jsonPrimitive.content)
        val vids = full["videos"]!!.let { (it as kotlinx.serialization.json.JsonArray).map { v -> v.jsonObject } }
        assertEquals("Interview, Marta.mov", vids[0]["name"]!!.jsonPrimitive.content); assertEquals(1200.0, vids[0]["trim"]!!.jsonObject["start_s"]!!.jsonPrimitive.content.toDouble(), 0.0)
        assertFalse(vids[1].containsKey("name")); assertFalse(vids[1].containsKey("trim"))
        assertEquals("android", full["ctx"]!!.jsonObject["platform"]!!.jsonPrimitive.content)
        val bare = LvStartRequest(listOf(LvStartVideo("u1.mp4", "a.mp4")), id).toJson()
        assertFalse("Auto sends no length", bare.containsKey("target_seconds")); assertFalse("an empty brief is not sent", bare.containsKey("prompt")); assertFalse(bare.containsKey("language")); assertFalse(bare.containsKey("mixed_languages"))
        assertEquals("a brief over 600 is cut at 600", 600, LvStartRequest(listOf(LvStartVideo("u", null)), id, "z".repeat(900)).toJson()["prompt"]!!.jsonPrimitive.content.length)
    }

    @Test fun `the facts of a video become the free quote body, the billed length follows the trim`() {
        val f = LvFacts(7200.0, 1920, 1080, "h264", null, true, 695_000_000L)
        val j = f.toQuoteJson()
        assertEquals(120.0, j["minutes"]!!.jsonPrimitive.content.toDouble(), 1e-9); assertEquals("h264", j["codec"]!!.jsonPrimitive.content); assertFalse(j.containsKey("trim")); assertFalse(j.containsKey("bit_depth"))
        val t = f.copy(trim = LvTrim(1200.0, 4800.0))
        assertEquals(3600.0, t.billedSeconds, 0.0); assertEquals(60.0, t.toQuoteJson()["minutes"]!!.jsonPrimitive.content.toDouble(), 1e-9); assertTrue(t.toQuoteJson().containsKey("trim"))
    }
}
