package com.videomk.app

import com.videomk.app.core.RawInit
import com.videomk.app.core.RawItem
import com.videomk.app.core.VideoPlace
import com.videomk.app.core.VideoWhen
import com.videomk.app.core.ClipRequests
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

/** R352: a video's place. Invented coordinates only (Rome and Zermatt). */
class VideoPlaceTest {
    @Test fun androidAndIPhoneLocationTextsAreReadAndRounded() {
        assertEquals(41.9 to 12.5, VideoPlace.parse("+41.9028+012.4964/"))
        assertEquals(46.02 to 7.75, VideoPlace.parse("+46.0207+007.7491+1608.000/"))
        assertEquals(-33.87 to 151.21, VideoPlace.parse("-33.8688+151.2093/"))
    }

    @Test fun notAFixIsNoPlace() {
        for (bad in listOf(null, "", "garbage", "+91.0000+010.0000/", "+00.0000+000.0000/", "+41.9028")) assertNull(bad, VideoPlace.parse(bad))
    }

    @Test fun theSlotBodiesCarryThePlaceOnlyWhenThereIsOne() {
        val w = VideoWhen("2026-07-15T09:30:00", tz = "+02:00").withPlace(41.9 to 12.5)
        val b = ClipRequests.createBody(10, "video/mp4", false, "aa", w)
        assertEquals("41.9", b["lat"].toString()); assertEquals("12.5", b["lon"].toString())
        assertFalse(ClipRequests.createBody(10, "video/mp4", false, "aa", VideoWhen("2026-07-15T09:30:00")).containsKey("lat"))
        val j = RawInit(10, "video/mp4", taken = "2026-07-15T09:30:00", lat = 41.9, lon = 12.5).toJson()
        assertEquals("41.9", j["lat"].toString())
        assertFalse(RawInit(10, "video/mp4").toJson().containsKey("lat"))   // the switch off = never read = never sent
    }

    @Test fun theQueueKeepsThePlaceAcrossARestart() {
        val item = RawItem(id = "a", uri = "content://x/1", size = 10, mime = "video/mp4", lat = 41.9, lon = 12.5)
        val back = RawItem.fromJson(item.toJson())
        assertEquals(41.9, back.lat!!, 0.0); assertEquals(12.5, back.lon!!, 0.0)
    }
}
