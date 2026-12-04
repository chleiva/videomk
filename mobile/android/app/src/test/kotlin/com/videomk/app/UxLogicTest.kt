package com.videomk.app

import com.videomk.app.core.CreateOptions
import com.videomk.app.core.DayBucket
import com.videomk.app.core.DayGroups
import com.videomk.app.core.LibraryEntry
import com.videomk.app.core.LibraryRow
import com.videomk.app.core.MakingScene
import com.videomk.app.core.MakingSnapshot
import com.videomk.app.core.PendingVideo
import com.videomk.app.core.Txt
import com.videomk.app.core.VideoItem
import com.videomk.app.core.VideoStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.time.Instant
import java.time.ZoneId
import java.time.ZoneOffset

class UxLogicTest {
    @Before fun english() { Txt.provider = JvmStringProvider() }

    private val zone: ZoneId = ZoneOffset.UTC
    private val now = Instant.parse("2026-11-26T15:00:00Z")
    private fun v(id: String, at: String?, status: VideoStatus = VideoStatus.Complete) = LibraryEntry.Video(VideoItem(id, status, id, null, at?.let { Instant.parse(it) }))

    @Test fun bucketsAreTodayYesterdayEarlier() {
        assertEquals(DayBucket.Today, DayGroups.bucket(Instant.parse("2026-11-26T00:00:01Z"), now, zone))
        assertEquals(DayBucket.Yesterday, DayGroups.bucket(Instant.parse("2026-11-25T23:59:59Z"), now, zone))
        assertEquals(DayBucket.Earlier, DayGroups.bucket(Instant.parse("2026-11-24T12:00:00Z"), now, zone))
        assertEquals(DayBucket.Earlier, DayGroups.bucket(null, now, zone))
    }

    @Test fun rowsPutLiveFirstWithoutHeaderAndInsertHeadersOnChange() {
        val entries = listOf(
            v("a", "2026-11-26T10:00:00Z"), v("b", "2026-11-26T09:00:00Z"), v("mk", "2026-11-26T14:00:00Z", VideoStatus.Running(VideoStatus.Stage.Writing)),
            v("c", "2026-11-25T10:00:00Z", VideoStatus.Failed), v("d", "2026-11-01T10:00:00Z"),
        )
        val rows = DayGroups.rows(entries, now, zone)
        val shape = rows.map { if (it is LibraryRow.Header) "H:${it.bucket}" else (it as LibraryRow.Item).entry.id }
        assertEquals(listOf("mk", "H:Today", "a", "b", "H:Yesterday", "c", "H:Earlier", "d"), shape)
        assertEquals(rows.size, rows.map { it.key }.toSet().size)   // keys are unique (LazyColumn needs that)
    }

    @Test fun pendingRequestsStayOnTop() {
        val p = LibraryEntry.Pending(PendingVideo(brief = "x", options = CreateOptions()))
        val rows = DayGroups.rows(listOf(v("a", "2026-11-26T10:00:00Z"), p), now, zone)
        assertTrue((rows.first() as LibraryRow.Item).entry is LibraryEntry.Pending)
    }

    @Test fun makingSnapshotIsTheSameValueForCardAndDetail() {
        val a = MakingSnapshot.of("Bees", VideoStatus.Stage.VoiceAndVisuals, 10.0, 0.5)
        val b = MakingSnapshot.of("Bees", VideoStatus.Stage.VoiceAndVisuals, 10.0, 0.5)
        assertEquals(a, b)
        assertEquals(4, a.fills.size)
        assertNull(a.scene); assertTrue(a.thumbnails.isEmpty())   // seams: hidden until the backend reports scenes
        assertTrue(a.spoken().contains("Bees"))
        assertFalse(a.spoken().contains("Scene"))
        assertTrue(a.copy(scene = MakingScene(3, 7)).spoken().contains("Scene 3 of 7"))
    }

    @Test fun makingEtaIsHonestWhenLong() {
        assertTrue(MakingSnapshot.of("t", VideoStatus.Stage.Rendering, 0.0, 3.0).eta!!.contains("min"))
        assertEquals(null, MakingSnapshot.pending("t", "Sending", 0.0).eta)
    }

    @Test fun firstVideoIsOneMinuteForYouTubeAndCostsOneCredit() {
        assertEquals(1.0, com.videomk.app.core.CreateDefaults.FIRST_TIME.minutes, 0.0); assertEquals("youtube", com.videomk.app.core.CreateDefaults.FIRST_TIME.platform)
        assertEquals(1, com.videomk.app.core.CreateDefaults.FIRST_TIME.credits); assertEquals(1, com.videomk.app.core.Lengths.credits(0.5))
    }

    @Test fun fourKIsRecognisedOnlyWhenOffered() {
        assertFalse(CreateOptions().isFourK)
        assertTrue(CreateOptions(resolution = "2160p").isFourK)
    }

    /** R204: the 4K price text is the server's multiplier (`credits_multiplier`); the catalogs hold a placeholder, never a number or the word "double". */
    @Test fun fourKCostTextTakesTheServersMultiplier() {
        val base = com.videomk.app.core.Capabilities.FALLBACK
        assertNull(base.fourKMultiplier)
        val g = com.videomk.app.core.ResolutionInfo("1080p", "1080p")
        val k = com.videomk.app.core.ResolutionInfo("2160p", "4K", 3)
        assertEquals(3, base.copy(resolutions = listOf(g, k)).fourKMultiplier)
        assertNull(base.copy(resolutions = listOf(g, k.copy(available = false))).fourKMultiplier)
        for (dir in listOf("values", "values-es")) {
            val c = JvmStringProvider.Catalog.load(dir).strings
            for (name in listOf("create_cost_4k", "wallet_cost_4k", "wallet_how_short")) {
                val t = c[name] ?: error("missing $name in $dir")
                assertFalse("$name ($dir) must not hard-code the 4K price: $t", Regex("(?i)double|doble|\\b2x|\\b2 cr").containsMatchIn(t))
            }
            assertFalse(c["create_cost_4k"]!!.contains("%1\$d") || c["wallet_cost_4k"]!!.contains("%1\$d"))   // no ratio in words (lead correction 4 Dec 2026): qualitative only
        }
    }

    @Test fun `the videos screen puts making first, fresh failures next, the newest video large, the rest in pairs, old failures last`() {
        val now = Instant.parse("2026-11-27T12:00:00Z")
        fun v(id: String, status: com.videomk.app.core.VideoStatus, hoursAgo: Long) = com.videomk.app.core.LibraryEntry.Video(com.videomk.app.core.VideoItem(id, status, id, createdAt = now.minusSeconds(hoursAgo * 3600)))
        val done = com.videomk.app.core.VideoStatus.Complete; val failed = com.videomk.app.core.VideoStatus.Failed
        val entries = listOf(
            v("a", done, 1), v("run", com.videomk.app.core.VideoStatus.Running(com.videomk.app.core.VideoStatus.Stage.Writing), 0), v("f1", failed, 2), v("b", done, 3),
            v("c", done, 30), v("old", com.videomk.app.core.VideoStatus.Rejected, 60), v("d", done, 90),
        )
        val rows = com.videomk.app.core.FeedLayout.rows(entries, now)
        assertEquals(listOf("run", "f1", "a", "pair-b", "pair-d", "old"), rows.map { it.key })
        assertTrue(rows[2] is com.videomk.app.core.FeedRow.Hero)
        assertEquals("c", (rows[3] as com.videomk.app.core.FeedRow.Pair).right!!.id)
        assertEquals(null, (rows[4] as com.videomk.app.core.FeedRow.Pair).right)
        // every entry exactly once, and keys are unique (a list that repeats a key crashes)
        assertEquals(rows.size, rows.map { it.key }.toSet().size)
        assertTrue(com.videomk.app.core.FeedLayout.rows(emptyList(), now).isEmpty())
    }
}
