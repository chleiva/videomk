package com.videomk.app

import com.videomk.app.core.DraftContent
import com.videomk.app.core.DraftMeta
import com.videomk.app.core.DraftPolicy
import com.videomk.app.core.OpenDecision
import com.videomk.app.core.OpenEntry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** R373: the draft age rule, the clear-on-start rule, restore vs a new pick, and the banner decision (docs/CREATE_DRAFT_R373.md). */
class DraftPolicyTest {
    private val min = 60_000L
    private val now = 10_000_000L

    @Test fun youngMeansUnderThirtyMinutes() {
        assertTrue(DraftPolicy.isYoung(now - 29 * min, now))
        assertFalse(DraftPolicy.isYoung(now - 30 * min, now))
        assertFalse(DraftPolicy.isYoung(now - 31 * min, now))
        assertFalse(DraftPolicy.isYoung(null, now))
        assertFalse(DraftPolicy.isYoung(now + 1, now))   // a clock that went back
    }

    @Test fun newVideoWithNothingStartsClean() {
        assertEquals(OpenDecision.Clean, DraftPolicy.onOpen(OpenEntry.NewVideo, false, null, now))
        assertEquals(OpenDecision.Clean, DraftPolicy.onOpen(OpenEntry.NewVideo, false, now - min, now))
    }

    @Test fun youngLeftDraftIsOfferedOldOneDroppedSilently() {
        assertEquals(OpenDecision.OfferContinue, DraftPolicy.onOpen(OpenEntry.NewVideo, true, now - 5 * min, now))
        assertEquals(OpenDecision.DropSilently, DraftPolicy.onOpen(OpenEntry.NewVideo, true, now - 31 * min, now))
        assertEquals(OpenDecision.DropSilently, DraftPolicy.onOpen(OpenEntry.NewVideo, true, null, now))   // nobody left it: unknown age, never offered
    }

    @Test fun aPrefilledOpenAlwaysStartsFromACleanDraft() {
        assertEquals(OpenDecision.DropSilently, DraftPolicy.onOpen(OpenEntry.Prefilled, true, now - min, now))
        assertEquals(OpenDecision.Clean, DraftPolicy.onOpen(OpenEntry.Prefilled, false, null, now))
    }

    @Test fun bannerOnlyForTheOffer() {
        assertTrue(DraftPolicy.showsBanner(OpenDecision.OfferContinue))
        assertFalse(DraftPolicy.showsBanner(OpenDecision.DropSilently))
        assertFalse(DraftPolicy.showsBanner(OpenDecision.Clean))
    }

    @Test fun startingAVideoClearsEverything() {
        val before = DraftContent(text = "Use my recording as a whiteboard lesson", attachments = 11, optionsChosen = true, lookChosen = true, reviewOpen = true)
        assertTrue(before.hasDraft)
        val after = DraftPolicy.afterStart(before)
        assertEquals(DraftContent(), after)
        assertFalse(after.hasDraft)
    }

    @Test fun aNewPickNeverMergesWithARestoredDraft() {
        val restored = (1..11).map { "old$it" }
        assertEquals(listOf("new"), DraftPolicy.trayForPick(restored, listOf("new"), continued = false))
        // after "Continue" the pick joins the draft, and the same item is never in twice (R357)
        assertEquals(restored + "new", DraftPolicy.trayForPick(restored, listOf("new", "old3"), continued = true))
    }

    @Test fun aRestoreIsAllOrNothing() {
        val meta = DraftMeta(now - 10 * min, "words", "{}")
        assertTrue(DraftPolicy.restoreAll(meta, now, attachmentsOnDisk = 3))
        assertTrue(DraftPolicy.restoreAll(meta, now, attachmentsOnDisk = 0))   // words alone are a draft
        assertFalse(DraftPolicy.restoreAll(DraftMeta(now - 40 * min, "words", null), now, 3))   // too old: nothing, not even the files
        assertFalse(DraftPolicy.restoreAll(null, now, 11))   // files without a left draft (the owner's 11 videos): nothing
        assertFalse(DraftPolicy.restoreAll(DraftMeta(now - min, "", null), now, 0))
    }

    @Test fun metaRoundTrips() {
        val m = DraftMeta(123456789L, "a \"quoted\" line", "{\"minutes\":3}")
        assertEquals(m, DraftMeta.fromJson(m.toJson()))
        assertNull(DraftMeta.fromJson("not json"))
        assertNull(DraftMeta.fromJson(null))
    }
}
