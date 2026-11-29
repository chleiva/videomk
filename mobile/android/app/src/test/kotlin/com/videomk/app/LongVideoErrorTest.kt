package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.*
import org.junit.Test

/** R228 slice A: every code of the contract's section 5 (and 5xx, a throttle, a lost connection) lands in its class; the sentence of the server travels unchanged. */
class LongVideoErrorTest {
    @Test fun `every recorded error body is classed as the contract says`() {
        val names = LvFixtures.names("err_")
        assertTrue("fixtures present", names.size >= 20)
        for (n in names) {
            val f = LvFixtures.obj(n)
            val body = f["body"]!!.let { if (it is JsonPrimitive) it.content else it.toString() }
            val retryAfter = f["headers"]!!.jsonObject["Retry-After"]?.jsonPrimitive?.content?.toIntOrNull()
            val got = LvError.of(f["status"]!!.jsonPrimitive.int, body, retryAfter)
            assertEquals(n, f["expect"]!!.jsonPrimitive.content, got.javaClass.simpleName)
        }
    }

    @Test fun `the daily limit carries when it resets, from the body or the Retry-After header`() {
        val e = LvError.of(429, LvFixtures.obj("err_daily_limit.json")["body"].toString(), 41230) as LvError.DailyLimit
        assertEquals(2, e.limit); assertEquals("free", e.plan); assertEquals("2026-11-30T00:00:00Z", e.resetsAt); assertEquals(41230, e.resetsInSeconds)
        val noBodySeconds = LvError.of(429, """{"code":"daily_limit","limit":10}""", 900) as LvError.DailyLimit
        assertEquals(900, noBodySeconds.resetsInSeconds)
    }

    @Test fun `a plan switch names the plan that has it, or none`() {
        val a = LvError.of(403, LvFixtures.obj("err_plan_no_long_video.json")["body"].toString()) as LvError.PlanNoLongVideo
        assertEquals("pro", a.requiresPlan); assertEquals("Long-video summaries are not part of your plan. Pro includes them.", a.message)
        assertNull((LvError.of(403, LvFixtures.obj("err_plan_no_long_video_none.json")["body"].toString()) as LvError.PlanNoLongVideo).requiresPlan)
    }

    @Test fun `the plan limit and the credits refusals keep their numbers`() {
        val p = LvError.of(403, LvFixtures.obj("err_plan_limit.json")["body"].toString()) as LvError.PlanLimit
        assertEquals(30.0, p.maxMinutes!!, 0.0); assertEquals(31.5, p.maxMinutesAllowed!!, 0.0)
        val c = LvError.of(402, LvFixtures.obj("err_insufficient_credits.json")["body"].toString()) as LvError.InsufficientCredits
        assertEquals(10, c.balance); assertEquals(24, c.needed); assertEquals("This needs 24 credits and you have 10.", c.message)
    }

    @Test fun `a throttle without a code is ours to retry and honours Retry-After, never the person's connection`() {
        val e = LvError.of(429, """{"message":"Too Many Requests"}""", 7)
        assertTrue(e is LvError.Server); assertEquals(7, (e as LvError.Server).retryAfterSeconds); assertTrue(e.transient); assertEquals(CapsProblem.Server, e.problem)
    }

    @Test fun `a lost connection, a sign-in end and anything unknown have their R217 class`() {
        assertEquals(CapsProblem.Connection, LvError.of(java.net.SocketTimeoutException()).problem)
        assertEquals(CapsProblem.Connection, LvError.of(ApiError.Network).problem)
        assertEquals(CapsProblem.SignIn, LvError.of(ApiError.Unauthorized).problem)
        assertEquals(CapsProblem.SignIn, LvError.of(AuthException(AuthException.Kind.Failed)).problem)
        assertEquals(CapsProblem.Connection, LvError.of(AuthException(AuthException.Kind.Network)).problem)
        assertEquals(CapsProblem.Server, LvError.of(IllegalStateException("x")).problem)
        assertSame(LvError.Network, LvError.of(LvException(LvError.Network)))
        assertNull(LvError.of(403, """{"code":"plan_limit"}""").problem)
    }

    @Test fun `only rule-free failures are retried by themselves`() {
        assertTrue(LvError.Network.transient); assertTrue(LvError.Server().transient); assertTrue(LvError.StillSettling(null).transient); assertTrue(LvError.Paused(null, 300).transient)
        assertFalse(LvError.DailyLimit(2, "free", null, 5, null).transient); assertFalse(LvError.AccountPaused(null).transient); assertFalse(LvError.PlanLimit(null, null, null, null).transient)
        assertFalse(LvError.InsufficientCredits(1, 2, null).transient)
    }

    @Test fun `a failed job is read by its error code and retry kind, with one action`() {
        val cases = LvFixtures.obj("cases.json")["failures"]!!.jsonObject
        for ((file, want) in cases) {
            if (file.startsWith("plan_limit_with_trim")) continue
            val f = LvFailure.of(LvJob.fromJson(LvFixtures.obj("$file.json")))!!
            assertEquals(file, want.jsonArray[0].jsonPrimitive.content, f.kind.name)
            assertEquals(file, want.jsonArray[1].jsonPrimitive.content, f.action.name)
        }
        val withTrim = LvFailure.of(LvJob.fromJson(LvFixtures.obj("job_failed_plan_limit.json")), canTrim = true)!!
        assertEquals(LvAction.TrimVideo, withTrim.action)
        assertNull("a job that is fine has no failure", LvFailure.of(LvJob.fromJson(LvFixtures.obj("job_done.json"))))
    }

    @Test fun `a terminal failure never has a retry, continue resumes and try again starts anew, and the sentence is the server's`() {
        for (n in listOf("job_failed_blocked", "job_failed_plan_limit", "job_failed_unreadable", "job_failed_source_missing", "job_failed_cost_cap", "job_failed_terminal_none")) {
            val f = LvFailure.of(LvJob.fromJson(LvFixtures.obj("$n.json")))!!
            assertFalse("$n has no retry button", f.retry)
        }
        assertEquals(LvAction.Continue, LvFailure.of(LvJob.fromJson(LvFixtures.obj("job_failed_continue.json")))!!.action)
        assertEquals(LvAction.TryAgain, LvFailure.of(LvJob.fromJson(LvFixtures.obj("job_failed_try_again.json")))!!.action)
        val blocked = LvFailure.of(LvJob.fromJson(LvFixtures.obj("job_failed_blocked.json")))!!
        assertEquals("We can't make a summary of this video. If you had something else in mind, try a different request or video.", blocked.message)
        assertEquals("the credits are back, from the numbers", 24, blocked.returned); assertTrue("not charged only from the numbers", blocked.chargedZero)
        assertFalse("charged 24 is never 'not charged'", LvFailure.of(LvJob.fromJson(LvFixtures.obj("job_failed_continue.json")).copy(credits = LvCredits(24, 0, 24)))!!.chargedZero)
    }
}
