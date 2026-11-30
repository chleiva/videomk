package com.videomk.app

import com.videomk.app.core.RawProblem
import com.videomk.app.core.UploadBackoff
import com.videomk.app.core.UploadBackoff.Decision
import com.videomk.app.core.VideoProblem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** R294: the ladder, which problems retry by themselves, and the hand-over to the person. Pure: no clock, no network, USD 0. */
class UploadBackoffTest {
    @Test fun `the ladder is 5 s, 15 s, 30 s, 1 min, 2 min, 5 min, 10 min and then every 15 minutes`() {
        assertEquals(listOf(5L, 15, 30, 60, 120, 300, 600, 900, 900, 900).map { it * 1000 }, (1..10).map { UploadBackoff.baseMillis(it) })
        assertEquals(0L, UploadBackoff.baseMillis(0))
    }

    @Test fun `every wait is spread by plus or minus a fifth so thousands of retries never line up`() {
        assertEquals(4_000L, UploadBackoff.delayMillis(1, 0.0)); assertEquals(5_000L, UploadBackoff.delayMillis(1, 0.5)); assertEquals(6_000L, UploadBackoff.delayMillis(1, 1.0))
        assertEquals(720_000L, UploadBackoff.delayMillis(9, 0.0)); assertEquals(1_080_000L, UploadBackoff.delayMillis(9, 1.0))
        assertTrue((1..200).all { UploadBackoff.delayMillis(3, Math.random()) in 24_000L..36_000L })
    }

    @Test fun `only what a retry can fix is tried again by the app - the connection, a time-out or hiccup, an expired link, a refused part, a pause, an unnamed failure`() {
        val auto = setOf(RawProblem.Offline, RawProblem.Upload, RawProblem.Server, RawProblem.Paused, RawProblem.Other)
        for (p in RawProblem.entries) assertEquals("$p", p in auto, UploadBackoff.autoRetry(p))
        for (p in listOf(RawProblem.FileGone, RawProblem.TooBig, RawProblem.TooLong, RawProblem.Rejected, RawProblem.Plan, RawProblem.Daily, RawProblem.Full, RawProblem.StorageFull, RawProblem.Unsupported, RawProblem.TransientFull)) assertFalse("$p", UploadBackoff.autoRetry(p))
        val clipAuto = setOf(VideoProblem.Offline, VideoProblem.PrepFailed, VideoProblem.Paused, VideoProblem.Other)
        for (p in VideoProblem.entries) assertEquals("$p", p in clipAuto, UploadBackoff.autoRetry(p))
    }

    @Test fun `a first failure waits 5 s and starts the streak, the next ones climb, a failure that cannot be fixed is handed over at once`() {
        val now = 1_000_000L
        assertEquals(Decision.Retry(now + 5_000, 1, now), UploadBackoff.decide(true, 0, 0, now, 0.5))
        assertEquals(Decision.Retry(now + 15_000, 2, now - 5_000), UploadBackoff.decide(true, 1, now - 5_000, now, 0.5))
        assertEquals(Decision.GiveUp, UploadBackoff.decide(false, 0, 0, now, 0.5))
        assertEquals(Decision.GiveUp, UploadBackoff.decide(false, 3, now - 1_000, now, 0.5))
    }

    @Test fun `an hour of failures in a row is handed to the person, one second before it is not`() {
        val since = 5_000_000L
        assertTrue(UploadBackoff.decide(true, 9, since, since + UploadBackoff.GIVE_UP_MILLIS - 1, 0.5) is Decision.Retry)
        assertEquals(Decision.GiveUp, UploadBackoff.decide(true, 9, since, since + UploadBackoff.GIVE_UP_MILLIS, 0.5))
        // the ladder, walked: the hour is reached after the steps and a few 15 minute waits
        var t = since; var n = 0; var d: Decision = UploadBackoff.decide(true, 0, 0, t, 0.5); var steps = 0
        while (d is Decision.Retry) { t = d.atMillis; n = d.failures; steps++; d = UploadBackoff.decide(true, n, since, t, 0.5) }
        assertEquals(10, steps); assertEquals("5 + 15 + 30 + 60 + 120 + 300 + 600 s, then three of 15 minutes", 3_830_000L, t - since)
    }
}
