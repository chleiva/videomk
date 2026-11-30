package com.videomk.app

import com.videomk.app.core.CaptureTime
import com.videomk.app.core.ClipRequests
import com.videomk.app.core.PhotoMeta
import com.videomk.app.core.PhotoMetaPolicy
import com.videomk.app.core.QueueCodec
import com.videomk.app.core.QueueItem
import com.videomk.app.core.QueuedCreate
import com.videomk.app.core.QueuedFile
import com.videomk.app.core.RawInit
import com.videomk.app.core.RawItem
import com.videomk.app.core.RawRequests
import com.videomk.app.core.UploadRequestItem
import com.videomk.app.core.VideoWhen
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.Instant
import java.time.ZoneId

/**
 * R296 (app side): the capture time the phone sends. Pure: the order of the sources, the zone at that very instant (a summer date and a winter date of a zone with daylight saving), every
 * file-name pattern, missing and absurd data, the request bodies, and the saved forms an older build can still read. USD 0, no phone.
 */
class CaptureTimeTest {
    private val madrid = ZoneId.of("Europe/Madrid")
    private val now = Instant.parse("2026-12-01T12:00:00Z").toEpochMilli()
    private fun ms(iso: String) = Instant.parse(iso).toEpochMilli()

    // ---- zone conversion

    @Test fun `an instant becomes the local clock with the offset that was in force THEN, summer and winter`() {
        assertEquals("2026-07-15T09:30:00" to "+02:00", CaptureTime.localOf(ms("2026-07-15T07:30:00Z"), madrid, now))   // CEST
        assertEquals("2026-01-15T08:30:00" to "+01:00", CaptureTime.localOf(ms("2026-01-15T07:30:00Z"), madrid, now))   // CET
        // the night the clocks change (29 Mar 2026, 01:00 UTC): half an hour before is +01:00, half an hour after +02:00
        assertEquals("2026-03-29T01:30:00" to "+01:00", CaptureTime.localOf(ms("2026-03-29T00:30:00Z"), madrid, now))
        assertEquals("2026-03-29T03:30:00" to "+02:00", CaptureTime.localOf(ms("2026-03-29T01:30:00Z"), madrid, now))
        assertEquals("2026-07-15T03:30:00" to "-04:00", CaptureTime.localOf(ms("2026-07-15T07:30:00Z"), ZoneId.of("America/New_York"), now))
        assertEquals("2026-07-15T13:00:00" to "+05:30", CaptureTime.localOf(ms("2026-07-15T07:30:00Z"), ZoneId.of("Asia/Kolkata"), now))
    }

    @Test fun `the container time is UTC and is moved by the zone at that date`() {
        assertEquals("2026-07-15T09:30:00" to "+02:00", CaptureTime.localOfContainer("20260715T073000.000Z", madrid, now))   // MediaMetadataRetriever's own form
        assertEquals("2026-01-15T08:30:00" to "+01:00", CaptureTime.localOfContainer("20260115T073000.000Z", madrid, now))
        assertEquals("2026-07-15T09:30:00" to "+02:00", CaptureTime.localOfContainer("2026-07-15T07:30:00Z", madrid, now))      // an ISO text is read too
        assertEquals("2026-07-15T09:30:00" to "+02:00", CaptureTime.localOfContainer("2026-07-15T07:30:00", madrid, now))       // no suffix: UTC
        assertEquals("2026-07-15T09:30:00" to "+02:00", CaptureTime.localOfContainer("2026-07-15T09:30:00+02:00", madrid, now)) // a text that says its own offset is the same instant
        assertEquals("2026-07-16T00:15:00" to "+02:00", CaptureTime.localOfContainer("20260715T221500Z", madrid, now))          // crossing midnight
        assertNull(CaptureTime.localOfContainer("19040101T000000.000Z", madrid, now))   // QuickTime's unset clock
        assertNull(CaptureTime.localOfContainer("garbage", madrid, now)); assertNull(CaptureTime.localOfContainer(null, madrid, now)); assertNull(CaptureTime.localOfContainer("", madrid, now))
        assertNull(CaptureTime.localOfContainer("20261340T250000.000Z", madrid, now))   // not a date
    }

    @Test fun `absurd instants are not capture times`() {
        assertNull(CaptureTime.localOf(null, madrid, now)); assertNull(CaptureTime.localOf(0L, madrid, now)); assertNull(CaptureTime.localOf(-5L, madrid, now))
        assertNull(CaptureTime.localOf(ms("1999-12-31T23:59:59Z"), madrid, now))   // an unset clock
        assertNull(CaptureTime.localOf(ms("2026-12-10T00:00:00Z"), madrid, now))   // more than two days ahead
        assertEquals("2026-12-02T13:00:00" to "+01:00", CaptureTime.localOf(ms("2026-12-02T12:00:00Z"), madrid, now))   // a clock a day ahead is kept (the server's bound is two days)
    }

    @Test fun `offsets of the EXIF tags are normalised and junk is dropped`() {
        assertEquals("+02:00", CaptureTime.normalizeOffset("+02:00")); assertEquals("-03:30", CaptureTime.normalizeOffset("-0330")); assertEquals("+00:00", CaptureTime.normalizeOffset("Z"))
        assertEquals("+05:30", CaptureTime.normalizeOffset(" +05:30 ")); assertEquals("+14:00", CaptureTime.normalizeOffset("+14:00"))
        assertNull(CaptureTime.normalizeOffset("")); assertNull(CaptureTime.normalizeOffset(null)); assertNull(CaptureTime.normalizeOffset("   ")); assertNull(CaptureTime.normalizeOffset("garbage"))
        assertNull(CaptureTime.normalizeOffset("+15:00")); assertNull(CaptureTime.normalizeOffset("+02:75")); assertNull(CaptureTime.normalizeOffset("+2:00"))
        assertEquals("+01:00", CaptureTime.offsetText(3600)); assertEquals("-04:00", CaptureTime.offsetText(-4 * 3600)); assertEquals("+05:30", CaptureTime.offsetText(19800))
    }

    // ---- the system photo picker answers a date for EVERY item: a date equal to the modified time is the fallback, not a capture time

    @Test fun `a date taken that is the modified time in disguise is dropped and a real one is kept`() {
        val t = com.videomk.app.data.MediaFacts::trustedDateTaken
        // measured on the emulator: no EXIF and no container date, so the picker answered the file's modified time (1796079141 s) as the date taken
        assertNull(t(1796079141000L, 1796079141L)); assertNull(t(1796079141999L, 1796079141L))   // the same second, whatever the milliseconds
        // real dates differ from the modified time: an EXIF date (Jul 2026) or a container date, on a file written later
        assertEquals(1784100600000L, t(1784100600000L, 1796079141L)); assertEquals(1768462200000L, t(1768462200000L, 1796079141L))
        assertEquals(1796079139000L, t(1796079139000L, 1796079141L))   // two seconds earlier than the modified time: a photo saved right after it was taken
        // a provider that does not say the modified time cannot be checked: its date is not used
        assertNull(t(1784100600000L, null)); assertNull(t(1784100600000L, 0L)); assertNull(t(null, 1796079141L)); assertNull(t(0L, 1796079141L)); assertNull(t(-1L, 1796079141L))
    }

    // ---- file names

    @Test fun `every file-name pattern the phones and apps use`() {
        fun d(n: String?) = CaptureTime.nameDate(n, now)
        assertEquals("2026-11-30T14:30:00", d("IMG_20261130_143000.jpg")!!.taken); assertEquals("20261130_143000", d("IMG_20261130_143000.jpg")!!.fragment); assertFalse(d("IMG_20261130_143000.jpg")!!.dayOnly)
        assertEquals("2026-11-30T14:30:00", d("PXL_20261130_143000123.mp4")!!.taken); assertEquals("20261130_143000123", d("PXL_20261130_143000123.mp4")!!.fragment)
        assertEquals("2026-11-30T14:30:00", d("VID_20261130_143000.mp4")!!.taken)
        assertEquals("2026-11-30T14:30:00", d("Screen_Recording_20261130-143000.mp4")!!.taken)
        assertEquals("2026-11-30T14:30:00", d("Screenshot_2026-11-30-14-30-00.png")!!.taken)
        assertEquals("2026-11-30T14:30:00", d("2026-11-30 14.30.00.jpg")!!.taken)
        assertEquals("2026-11-30T14:30:00", d("20261130_143000.jpg")!!.taken)
        assertEquals("2026-11-30T14:30:00", d("signal-2026-11-30-143000.jpg")!!.taken)
        // WhatsApp and friends carry the day only: noon is a placeholder and the day is flagged
        val wa = d("VID-20261130-WA0001.mp4")!!; assertEquals("2026-11-30T12:00:00", wa.taken); assertTrue(wa.dayOnly); assertEquals("20261130", wa.fragment)
        assertEquals("2026-11-30T12:00:00", d("IMG-20261130-WA0004.jpg")!!.taken); assertTrue(d("IMG-20261130-WA0004.jpg")!!.dayOnly)
        assertEquals("2026-11-30T12:00:00", d("2026-11-30.jpg")!!.taken)
        // not a date
        assertNull(d("holiday.mp4")); assertNull(d("IMG_1234.jpg")); assertNull(d("")); assertNull(d(null)); assertNull(d("12345678901234.jpg"))
        assertNull(d("IMG_20261340_100000.jpg")); assertNull(d("IMG_20260231_100000.jpg"))   // month 13; 31 February
        assertNull(d("IMG_19991130_100000.jpg"))   // before 2000
        assertNull(d("IMG_20270101_120000.jpg"))   // in the future
        assertNull(d("x9120261130.jpg"))   // digits glued to other digits are not a date (the look-around)
    }

    // ---- the order of the sources for a video

    @Test fun `a video takes the gallery date first, then the container, then the name, then nothing`() {
        val g = ms("2026-07-15T07:30:00Z")
        // gallery wins over everything else; its offset is the zone at that instant; the source is named
        assertEquals(VideoWhen("2026-07-15T09:30:00", "gallery", "+02:00"), CaptureTime.forVideo(g, "20260101T000000.000Z", "VID_20260102_030405.mp4", madrid, now))
        // no gallery date: the container's UTC time moved to local, NO source (the server reads a stored `container` as UTC and would shift it again), the offset used
        assertEquals(VideoWhen("2026-01-15T08:30:00", null, "+01:00"), CaptureTime.forVideo(null, "20260115T073000.000Z", "VID_20260102_030405.mp4", madrid, now))
        assertEquals(VideoWhen("2026-07-15T09:30:00", null, "+02:00"), CaptureTime.forVideo(0L, "20260715T073000.000Z", null, madrid, now))
        // neither: a date in the name; a name's clock has no zone, so none is sent
        assertEquals(VideoWhen("2026-01-02T03:04:05", "name", null), CaptureTime.forVideo(null, null, "VID_20260102_030405.mp4", madrid, now))
        assertEquals(VideoWhen("2026-11-30T12:00:00", "name", null), CaptureTime.forVideo(null, "19040101T000000.000Z", "VID-20261130-WA0001.mp4", madrid, now))   // an unset container clock falls through to the name
        // nothing believable anywhere: no time at all (never the modified time, never now)
        assertNull(CaptureTime.forVideo(null, null, null, madrid, now)); assertNull(CaptureTime.forVideo(null, null, "holiday.mp4", madrid, now))
        assertNull(CaptureTime.forVideo(ms("1970-01-02T00:00:00Z"), "19040101T000000.000Z", "clip.mp4", madrid, now))
        // an absurd gallery date does not shadow a good container date
        assertEquals(VideoWhen("2026-07-15T09:30:00", null, "+02:00"), CaptureTime.forVideo(ms("2030-01-01T00:00:00Z"), "20260715T073000.000Z", null, madrid, now))
    }

    // ---- photos

    @Test fun `EXIF keeps its date, says exif and carries the zone of the date when the camera wrote one`() {
        val on = PhotoMetaPolicy()
        val m = PhotoMeta.fromExif("2026:07:15 09:30:00", "2026:07:16 10:00:00", null, on, offsetOriginal = "+02:00", offsetTime = "+05:00")
        assertEquals(PhotoMeta(taken = "2026-07-15T09:30:00", src = "exif", tz = "+02:00"), m)
        assertEquals("+05:00", PhotoMeta.fromExif(null, "2026:07:16 10:00:00", null, on, offsetOriginal = null, offsetTime = "+05:00").tz)   // only the other tag is there
        assertEquals("+02:00", PhotoMeta.fromExif("2026:07:15 09:30:00", null, null, on, offsetOriginal = "garbage", offsetTime = "+02:00").tz)   // a junk tag does not hide a good one
        assertNull(PhotoMeta.fromExif("2026:07:15 09:30:00", null, null, on).tz)   // no tag: no zone
        val noDate = PhotoMeta.fromExif(null, null, doubleArrayOf(48.86, 2.29), on, offsetOriginal = "+02:00")
        assertNull(noDate.tz); assertNull(noDate.src); assertNull(noDate.taken)   // a zone with no date says nothing
        assertEquals(PhotoMeta(), PhotoMeta.fromExif("2026:07:15 09:30:00", null, null, PhotoMetaPolicy(useDates = false), offsetOriginal = "+02:00"))
    }

    @Test fun `with no EXIF date a photo takes the gallery date, then the date of its name, and a photo with an EXIF date is left alone`() {
        val on = PhotoMetaPolicy()
        val g = ms("2026-07-15T07:30:00Z")
        assertEquals(PhotoMeta(gallery = "2026-07-15T09:30:00", tz = "+02:00"), PhotoMeta().withFallbacks(g, "IMG_20261130_143000.jpg", on, madrid, now))   // gallery beats the name, and ONLY one is kept
        assertEquals(PhotoMeta(name = "20261130_143000"), PhotoMeta().withFallbacks(null, "IMG_20261130_143000.jpg", on, madrid, now))   // only the date part of the name leaves the phone
        assertEquals(PhotoMeta(name = "20261130"), PhotoMeta().withFallbacks(0L, "IMG-20261130-WA0004.jpg", on, madrid, now))
        assertTrue(PhotoMeta().withFallbacks(null, "holiday.jpg", on, madrid, now).isEmpty)
        assertTrue(PhotoMeta().withFallbacks(null, null, on, madrid, now).isEmpty)
        val exif = PhotoMeta(taken = "2026-07-15T09:30:00", src = "exif", tz = "+02:00", lat = 1.0, lon = 2.0)
        assertEquals(exif, exif.withFallbacks(g, "IMG_20261130_143000.jpg", on, madrid, now))   // EXIF is never overridden
        val place = PhotoMeta(lat = 1.0, lon = 2.0)   // a place with no date still gets a date from the gallery
        assertEquals(place.copy(gallery = "2026-07-15T09:30:00", tz = "+02:00"), place.withFallbacks(g, null, on, madrid, now))
        assertEquals(place, place.withFallbacks(g, "IMG_20261130_143000.jpg", PhotoMetaPolicy(useDates = false), madrid, now))   // the switch for dates covers every source
        assertEquals(PhotoMeta(), PhotoMeta(taken = "2026-07-15T09:30:00", src = "exif", tz = "+02:00", gallery = "x", name = "y").limitedTo(PhotoMetaPolicy(useDates = false)))
    }

    @Test fun `the media_meta body of Create carries the time facts of each road and nothing else`() {
        val ids = listOf("a", "b", "c", "d", "e")
        val metas = listOf(
            PhotoMeta(taken = "2026-07-15T09:30:00", src = "exif", tz = "+02:00", lat = 48.86, lon = 2.29),
            PhotoMeta(gallery = "2026-07-15T09:30:00", tz = "+02:00"),
            PhotoMeta(name = "20261130_143000"),
            PhotoMeta(taken = "2025-01-02T03:04:05"),   // an older queue: a time and nothing else
            null,
        )
        val o = PhotoMeta.requestJson(ids, metas)!!
        assertEquals("""{"taken":"2026-07-15T09:30:00","src":"exif","tz":"+02:00","lat":48.86,"lon":2.29}""", o["a"]!!.toString())
        assertEquals("""{"gallery":"2026-07-15T09:30:00","tz":"+02:00"}""", o["b"]!!.toString())
        assertEquals("""{"name":"20261130_143000"}""", o["c"]!!.toString())
        assertEquals("""{"taken":"2025-01-02T03:04:05"}""", o["d"]!!.toString())
        assertFalse(o.containsKey("e"))
        // the switch for dates off: the facts of every source go, the place stays
        assertEquals("""{"lat":48.86,"lon":2.29}""", PhotoMeta.requestJson(ids, metas, PhotoMetaPolicy(useDates = false))!!["a"]!!.toString())
        assertNull(PhotoMeta.requestJson(listOf("b"), listOf(metas[1]), PhotoMetaPolicy(useDates = false)))
    }

    @Test fun `the My media photo slot carries the same facts`() {
        assertEquals("""{"size":10,"sha256":"aa","taken":"2026-07-15T09:30:00","src":"exif","tz":"+02:00","lat":1.0,"lon":2.0}""", UploadRequestItem(10, "aa", "2026-07-15T09:30:00", 1.0, 2.0, "exif", "+02:00").toJson().toString())
        assertEquals("""{"size":10,"sha256":"aa","gallery":"2026-07-15T09:30:00","tz":"+02:00"}""", UploadRequestItem(10, "aa", gallery = "2026-07-15T09:30:00", tz = "+02:00").toJson().toString())
        assertEquals("""{"size":10,"sha256":"aa","name":"20261130_143000"}""", UploadRequestItem(10, "aa", name = "20261130_143000").toJson().toString())
        assertEquals("""{"size":10,"sha256":"aa"}""", UploadRequestItem(10, "aa", tz = "+02:00").toJson().toString())   // a zone alone says nothing
        assertEquals("""{"size":10,"sha256":"aa","taken":"2025-01-02T03:04:05"}""", UploadRequestItem(10, "aa", "2025-01-02T03:04:05").toJson().toString())   // the old shape, byte for byte
    }

    // ---- videos: the init body and the clip slot body

    @Test fun `the whole video slot says when it was filmed, where that came from and the zone`() {
        assertEquals("""{"size_bytes":1234,"content_type":"video/mp4","sha256":"ab","taken":"2026-07-15T09:30:00","src":"gallery","tz":"+02:00"}""", RawInit(1234, "video/mp4", "ab", "2026-07-15T09:30:00", src = "gallery", tz = "+02:00").toJson().toString())
        assertEquals("""{"size_bytes":1234,"content_type":"video/mp4","taken":"2026-01-15T08:30:00","tz":"+01:00"}""", RawInit(1234, "video/mp4", taken = "2026-01-15T08:30:00", tz = "+01:00").toJson().toString())   // a container time: no src
        assertEquals("""{"size_bytes":1234,"content_type":"video/mp4","taken":"2026-11-30T12:00:00","src":"name"}""", RawInit(1234, "video/mp4", taken = "2026-11-30T12:00:00", src = "name").toJson().toString())
        assertEquals("""{"size_bytes":1234,"content_type":"video/mp4"}""", RawInit(1234, "video/mp4", src = "gallery", tz = "+02:00").toJson().toString())   // no time: neither a source nor a zone
        assertEquals("""{"size_bytes":9,"content_type":"video/quicktime"}""", RawInit(9, "video/quicktime").toJson().toString())
        assertEquals("""{"items":[{"size_bytes":9,"content_type":"video/quicktime","taken":"2026-07-15T09:30:00","tz":"+02:00"}]}""", RawRequests.initBody(listOf(RawInit(9, "video/quicktime", taken = "2026-07-15T09:30:00", tz = "+02:00"))).toString())
    }

    @Test fun `the clip slot carries the time of the ORIGINAL`() {
        assertEquals("""{"size_bytes":10,"content_type":"video/mp4","use_audio":false,"sha256":"aa","taken":"2026-07-15T09:30:00","src":"gallery","tz":"+02:00"}""", ClipRequests.createBody(10, "video/mp4", false, "aa", VideoWhen("2026-07-15T09:30:00", "gallery", "+02:00")).toString())
        assertEquals("""{"size_bytes":10,"content_type":"video/mp4","use_audio":true,"taken":"2026-07-15T09:30:00","tz":"+02:00"}""", ClipRequests.createBody(10, "video/mp4", true, null, VideoWhen("2026-07-15T09:30:00", null, "+02:00")).toString())
        assertEquals("""{"size_bytes":10,"content_type":"video/mp4","use_audio":false,"sha256":"aa"}""", ClipRequests.createBody(10, "video/mp4", false, "aa").toString())   // the old shape, byte for byte
    }

    // ---- the saved forms: new optional keys only, and an old file still reads

    @Test fun `a saved whole video keeps its time facts and an old saved one still reads`() {
        val item = RawItem("i", "content://v/1", 10, "video/mp4", taken = "2026-07-15T09:30:00", src = "gallery", tz = "+02:00", whenChecked = true)
        assertEquals(item, RawItem.fromJson(item.toJson()))
        assertEquals(RawInit(10, "video/mp4", null, "2026-07-15T09:30:00", false, "gallery", "+02:00"), item.toInit())
        val old = RawItem.fromJson(Json.parseToJsonElement("""{"id":"i","uri":"content://v/1","size":10,"mime":"video/mp4","taken":"2025-01-02T03:04:05","phase":"Waiting","slot_at":0,"sent":0,"reslots":0}""").jsonObject)
        assertEquals("2025-01-02T03:04:05", old.taken); assertNull(old.src); assertNull(old.tz); assertFalse(old.whenChecked)
        assertFalse(RawItem("i", "u", 1, "video/mp4").toJson().containsKey("tsrc"))   // nothing is written for nothing: an older build reads the file as before
        // an older build reads the new file: its keys are the old ones plus new optional ones (checked on the key set)
        val keys = item.toJson().keys
        assertTrue(keys.containsAll(setOf("id", "uri", "size", "mime", "taken", "phase", "slot_at", "sent", "reslots")))
        assertEquals(setOf("tsrc", "tz", "tw"), keys - RawItem("i", "content://v/1", 10, "video/mp4", taken = "2026-07-15T09:30:00").toJson().keys)
    }

    @Test fun `a queued My media photo keeps its time facts and an old saved one still reads`() {
        val q = QueueItem("i", "/p.jpg", 10, "aa", taken = "2026-07-15T09:30:00", src = "exif", tz = "+02:00")
        assertEquals(q, QueueItem.fromJson(q.toJson()))
        assertEquals(UploadRequestItem(10, "aa", "2026-07-15T09:30:00", null, null, "exif", "+02:00"), q.request())
        val g = QueueItem("i", "/p.jpg", 10, "aa", gallery = "2026-07-15T09:30:00", tz = "+02:00", name = null)
        assertEquals(g, QueueItem.fromJson(g.toJson()))
        val old = QueueItem.fromJson(Json.parseToJsonElement("""{"id":"i","path":"/p.jpg","size":10,"sha256":"aa","taken":"2025-01-02T03:04:05","lat":1.0,"lon":2.0,"state":"Queued"}""").jsonObject)
        assertEquals("2025-01-02T03:04:05", old.taken); assertNull(old.src); assertNull(old.tz); assertNull(old.gallery); assertNull(old.name)
    }

    @Test fun `a saved Create request keeps the time facts of its photos and an old saved one still reads`() {
        val job = QueuedCreate("r1", "me", "A trip", null, com.videomk.app.core.CreateOptions(), files = listOf(
            QueuedFile("r1/p0.jpg", taken = "2026-07-15T09:30:00", src = "exif", tz = "+02:00"), QueuedFile("r1/p1.jpg", gallery = "2026-07-15T09:30:00", tz = "+02:00"), QueuedFile("r1/p2.jpg", name = "20261130_143000"), QueuedFile("r1/p3.jpg", taken = "2025-01-02T03:04:05", lat = 1.0, lon = 2.0)),
            createdAt = 5)
        val back = QueueCodec.decode(QueueCodec.encode(job))!!
        assertEquals(job.files, back.files)
        assertEquals(PhotoMeta(taken = "2026-07-15T09:30:00", src = "exif", tz = "+02:00"), back.files[0].meta); assertEquals(PhotoMeta(gallery = "2026-07-15T09:30:00", tz = "+02:00"), back.files[1].meta); assertEquals(PhotoMeta(name = "20261130_143000"), back.files[2].meta)
        // an old file (written before this build) reads, and its photos have no new facts
        val oldText = QueueCodec.encode(job.copy(files = listOf(QueuedFile("r1/p3.jpg", taken = "2025-01-02T03:04:05", lat = 1.0, lon = 2.0))))
        assertFalse(oldText.contains("\"src\"")); assertFalse(oldText.contains("\"gallery\""))
        assertEquals(PhotoMeta("2025-01-02T03:04:05", 1.0, 2.0), QueueCodec.decode(oldText)!!.files.single().meta)
    }
}
