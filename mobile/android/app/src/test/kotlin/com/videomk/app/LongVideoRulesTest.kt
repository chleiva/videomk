package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.doubleOrNull
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

/** R228 slice A: the pure rules of the long-video screens, pinned by the shared golden cases (docs/fixtures/lv_client/cases.json). */
class LongVideoRulesTest {
    private val cases = LvFixtures.obj("cases.json")
    @Before fun english() { Txt.provider = JvmStringProvider("en") }

    private fun rows(key: String) = cases[key]!!.jsonArray.map { it.jsonArray }
    private fun JsonArray.d(i: Int) = this[i].jsonPrimitive.doubleOrNull
    private fun JsonArray.s(i: Int) = this[i].jsonPrimitive.content

    @Test fun `lengths read as N s, N min and H h M min`() {
        for (r in rows("length_seconds")) assertEquals("length ${r.d(0)}", r.s(1), LvRules.length(r.d(0)!!))
        assertEquals("5 min", LvRules.lengthMinutes(5.0)); assertEquals("30 min", LvRules.lengthMinutes(30.27))
    }

    @Test fun `the plan limit is the limit plus the larger of 90 s and 3 percent, shown rounded down`() {
        for (r in rows("allowed_minutes")) assertEquals(r.d(1)!!, LvRules.allowedMinutes(r.d(0)!!), 1e-9)
        for (r in rows("plan_limit")) assertEquals(r.s(1), LvRules.planLimit(r.d(0)!!))
        // Pro 31.5 -> 31 min, Max 123.6 -> 2 h 3 min, Free 6.5 -> 6 min, from the contract's own limits
        assertEquals(listOf("6 min", "31 min", "2 h 3 min"), listOf(5.0, 30.0, 120.0).map { LvRules.planLimit(LvRules.allowedMinutes(it)) })
    }

    @Test fun `the time range rounds half up and 260 and 390 seconds make 4 to 7`() {
        for (c in cases["eta_minutes"]!!.jsonArray.map { it.jsonObject }) {
            val got = LvRules.etaMinutes(c["p50"]!!.let { (it as? JsonPrimitive)?.intOrNull }, c["p90"]!!.let { (it as? JsonPrimitive)?.intOrNull })
            val want = (c["range"] as? JsonArray)?.let { it[0].jsonPrimitive.intOrNull!! to it[1].jsonPrimitive.intOrNull!! }
            assertEquals("eta $c", want, got)
        }
        assertEquals("4 to 7 min", LvText.eta(260, 390)); assertEquals("5 min", LvText.eta(300, 300)); assertNull(LvText.eta(null, null))
        Txt.provider = JvmStringProvider("es")
        assertEquals("4 a 7 min", LvText.eta(260, 390)); assertEquals("5 min", LvText.eta(300, 300))
        Txt.provider = JvmStringProvider("en")
        for (r in rows("eta_left_minutes")) assertEquals(r[1].jsonPrimitive.intOrNull, LvRules.etaLeftMinutes(r[0].jsonPrimitive.intOrNull))
    }

    @Test fun `Auto is 10 percent of the video, at least 30 s, at most 5 min, never more than the video`() {
        for (r in rows("auto_summary_seconds")) assertEquals(r.d(1)!!, LvRules.autoSummarySeconds(r.d(0)!!), 1e-9)
    }

    @Test fun `every stage maps to its step and the percent never goes back`() {
        for ((stage, step) in cases["steps"]!!.jsonObject) assertEquals(stage, (step as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content, LvRules.stepOf(stage)?.name)
        val m = LvRules.Meter()
        for (r in cases["percent_rule"]!!.jsonObject["pushes"]!!.jsonArray.map { it.jsonArray }) {
            val shown = m.push(r.s(0), r[1].jsonPrimitive.intOrNull!!)
            assertEquals("step after ${r.s(0)}", (r[2] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.content, shown.step?.name)
            assertEquals("pct after ${r.s(0)}", (r[3] as? JsonPrimitive)?.takeIf { it !is JsonNull }?.intOrNull, shown.pct)
        }
    }

    @Test fun `trim fields read and write times, and the buttons move 10 s inside the video with at least 5 s kept`() {
        for (r in rows("clock")) assertEquals(r.s(1), LvRules.clock(r.d(0)!!))
        for (r in rows("parse_clock")) assertEquals("parse ${r.s(0)}", r.d(1), LvRules.parseClock(r.s(0)))
        val t = cases["trim"]!!.jsonObject
        val dur = t["duration"]!!.jsonPrimitive.doubleOrNull!!
        val base = LvTrim(t["start"]!!.jsonPrimitive.doubleOrNull!!, t["end"]!!.jsonPrimitive.doubleOrNull!!)
        for (m in t["moves"]!!.jsonArray.map { it.jsonArray }) {
            val got = if (m.s(0) == "start") LvRules.moveStart(base, dur, m.d(1)!!) else LvRules.moveEnd(base, dur, m.d(1)!!)
            assertEquals("move $m start", m.d(2)!!, got.startS, 1e-9); assertEquals("move $m end", m.d(3)!!, got.endS, 1e-9)
        }
        for (e in t["effective"]!!.jsonArray.map { it.jsonArray }) {
            val want = (e[2] as? JsonArray)?.let { LvTrim(it.d(0)!!, it.d(1)!!) }
            assertEquals("effective $e", want, LvRules.effectiveTrim(LvTrim(e.d(0)!!, e.d(1)!!), dur))
        }
        for (v in t["valid"]!!.jsonArray.map { it.jsonArray }) assertEquals("valid $v", v[2].jsonPrimitive.content.toBoolean(), LvRules.validTrim(LvTrim(v.d(0)!!, v.d(1)!!), dur))
    }

    @Test fun `the brief stops at 600 characters, never splits an emoji and says the first 300 matter from 300`() {
        for (c in cases["brief"]!!.jsonObject["clamp"]!!.jsonArray.map { it.jsonObject }) {
            val r = LvRules.clampBrief("x".repeat(c["len"]!!.jsonPrimitive.intOrNull!!))
            assertEquals(c["kept"]!!.jsonPrimitive.intOrNull, r.text.length); assertEquals(c["truncated"]!!.jsonPrimitive.content.toBoolean(), r.truncated)
        }
        val e = LvRules.clampBrief("a".repeat(599) + "😀")
        assertEquals(599, e.text.length); assertTrue(e.truncated); assertFalse(Character.isHighSurrogate(e.text.last()))
        assertFalse(LvRules.briefQuietLine(299)); assertTrue(LvRules.briefQuietLine(300)); assertFalse(LvRules.briefAtLimit(599)); assertTrue(LvRules.briefAtLimit(600))
    }

    @Test fun `the daily limit says when, in local time`() {
        for (c in cases["clock_after"]!!.jsonArray.map { it.jsonObject }) {
            val got = LvRules.clockAfter(Instant.parse(c["now"]!!.jsonPrimitive.content), c["seconds"]!!.jsonPrimitive.intOrNull!!, ZoneId.of(c["zone"]!!.jsonPrimitive.content))
            assertEquals(c["text"]!!.jsonPrimitive.content, got)
        }
    }

    @Test fun `every status has its chip`() {
        fun job(name: String) = LvJob.fromJson(LvFixtures.obj(name))
        val want = cases["chips"]!!.jsonObject
        assertEquals(want["done"]!!.jsonPrimitive.content, LvRules.chipOf(job("job_done.json")).name)
        assertEquals(want["degraded_status"]!!.jsonPrimitive.content, LvRules.chipOf(job("job_degraded.json")).name)
        assertEquals(want["done_with_degraded_flag"]!!.jsonPrimitive.content, LvRules.chipOf(job("job_done.json").copy(degraded = true)).name)
        assertEquals(want["failed"]!!.jsonPrimitive.content, LvRules.chipOf(job("job_failed_continue.json")).name)
        assertEquals(want["cancelled"]!!.jsonPrimitive.content, LvRules.chipOf(job("job_cancelled.json")).name)
        assertEquals(want["queued"]!!.jsonPrimitive.content, LvRules.chipOf(job("job_queued.json")).name)
        assertEquals(want["running"]!!.jsonPrimitive.content, LvRules.chipOf(job("job_running_chunks.json")).name)
        assertEquals(want["expired"]!!.jsonPrimitive.content, LvRules.chipOf(LvListPage.fromJson(LvFixtures.obj("list_last_expired.json")).items.single()).name)
    }

    @Test fun `credits and plain lengths are plural in both languages`() {
        assertEquals("1 credit", LvText.credits(1)); assertEquals("24 credits", LvText.credits(24)); assertEquals("30 minutes", LvText.plainLength(30.0)); assertEquals("2 hours", LvText.plainLength(120.0))
        Txt.provider = JvmStringProvider("es")
        assertEquals("1 crédito", LvText.credits(1)); assertEquals("24 créditos", LvText.credits(24)); assertEquals("2 horas", LvText.plainLength(120.0))
        Txt.provider = JvmStringProvider("en")
    }

    @Test fun `a file name is one clean line of at most 120 characters`() {
        assertEquals("Interview, Marta.mov", LvRules.cleanName("  Interview,\n Marta.mov "))
        assertEquals(120, LvRules.cleanName("n".repeat(300)).length)
    }
}
