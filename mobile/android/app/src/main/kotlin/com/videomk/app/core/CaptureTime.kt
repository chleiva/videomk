package com.videomk.app.core

import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter

/**
 * R296 (docs/TIMELINE_AND_REPEATS_2026-11-30.md, section 8; server rule in backend `common/timeline.py`): WHEN an item was filmed or shot, as the server wants it.
 *
 * Every road that carries a time sends the same small facts, all optional, none ever required:
 *  - `taken`  the local wall clock "YYYY-MM-DDTHH:MM:SS" of the best source the phone has;
 *  - `src`    where `taken` came from: `exif`, `gallery` or `name` (a video time read from the container is moved to the local clock here and sent with NO `src`: the server reads a stored
 *             `src: container` as the container's own UTC time and moves it by `tz` again, which would shift it twice);
 *  - `tz`     the UTC offset of `taken`, "+02:00" (EXIF OffsetTimeOriginal, else the phone's zone at that very instant, daylight saving included);
 *  - `gallery` (photos) the gallery's date taken, local wall clock, when EXIF has no date;
 *  - `name`   (photos) ONLY the date part of the file name ("20261130_143000"), never the name itself.
 * Never used: the file's modified time and the time of sending. Pure code (java.time, no Android), so every rule is tested without a phone.
 */
data class VideoWhen(val taken: String, val src: String? = null, val tz: String? = null, val lat: Double? = null, val lon: Double? = null) {
    /** R352: the same time with the approximate place (2 decimals) the original carried; null leaves it as it was. */
    fun withPlace(p: Pair<Double, Double>?): VideoWhen = if (p == null) this else copy(lat = p.first, lon = p.second)
}

/** R352: a video's place from its container: MediaMetadataRetriever.METADATA_KEY_LOCATION is an ISO 6709 text such as "+41.9028+012.4964/" (Android) or "+41.9028+012.4964+021.000/" (iPhone files). Pure. */
object VideoPlace {
    private val ISO6709 = Regex("""^([+-]\d{1,2}(?:\.\d+)?)([+-]\d{1,3}(?:\.\d+)?)(?:[+-]\d+(?:\.\d+)?)?(?:CRS\w+)?/?$""")
    /** (lat, lon) rounded to 2 decimals (about 1 km, like a photo's), or null for anything that is not a real fix (garbage, out of range, 0,0). */
    fun parse(text: String?): Pair<Double, Double>? {
        val m = ISO6709.find(text?.trim() ?: return null) ?: return null
        val lat = m.groupValues[1].toDoubleOrNull() ?: return null
        val lon = m.groupValues[2].toDoubleOrNull() ?: return null
        if (lat == 0.0 && lon == 0.0) return null
        return PhotoMeta.place(lat, lon)
    }
}

/** A date found in a file name: [fragment] is only the date-bearing part, [taken] its local wall clock, [dayOnly] when the name has no clock (noon is then a placeholder). */
data class NameDate(val fragment: String, val taken: String, val dayOnly: Boolean)

object CaptureTime {
    const val SRC_EXIF = "exif"
    const val SRC_GALLERY = "gallery"
    const val SRC_NAME = "name"

    private val FMT = DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss")

    /** A time before this is an unset clock (1904, 1970, 1980); the same bound the server uses. */
    private const val MIN_YEAR = 2000
    /** More than this far in the future is not a capture time (the server's two days). */
    private const val AHEAD_MS = 2L * 24 * 3600 * 1000

    /** Same expression as the server's `timeline._NAME`: IMG_20261130_143000, PXL_20261130_143000123, VID-20261130-WA0001, Screen_Recording_20261130-143000, 2026-11-30 14.30.00. */
    private val NAME = Regex("""(?<!\d)(20\d{2})[-_.]?(0[1-9]|1[0-2])[-_.]?(0[1-9]|[12]\d|3[01])(?:[-_.T ]?([01]\d|2[0-3])[-_.:]?([0-5]\d)[-_.:]?([0-5]\d)\d{0,3})?(?!\d)""")
    /** MediaMetadataRetriever.METADATA_KEY_DATE: "20261130T143000.000Z" (UTC); an ISO text is read too. */
    private val CONTAINER = Regex("""^\s*(\d{4})-?(\d{2})-?(\d{2})[T ](\d{2}):?(\d{2}):?(\d{2})(?:[.,]\d+)?\s*(Z|[+-]\d{2}:?\d{2})?\s*$""")
    private val OFFSET = Regex("""^\s*(Z|([+-])(\d{2}):?(\d{2}))\s*$""")

    /** "+02:00" from minutes east of UTC (seconds of a historic zone are cut). */
    fun offsetText(totalSeconds: Int): String {
        val m = totalSeconds / 60
        return (if (m < 0) "-" else "+") + "%02d:%02d".format(Math.abs(m) / 60, Math.abs(m) % 60)
    }

    /** An EXIF offset tag ("+02:00", "-0330", "Z") as "+HH:MM", or null when it is not a real offset (the tag is often blank or garbage). */
    fun normalizeOffset(raw: String?): String? {
        val m = OFFSET.find(raw ?: return null) ?: return null
        if (m.groupValues[1] == "Z") return "+00:00"
        val h = m.groupValues[3].toInt(); val mi = m.groupValues[4].toInt()
        if (h > 14 || mi > 59 || (h == 14 && mi > 0)) return null
        return "${m.groupValues[2]}%02d:%02d".format(h, mi)
    }

    private fun saneInstant(ms: Long, nowMs: Long): Boolean =
        ms >= LocalDateTime.of(MIN_YEAR, 1, 1, 0, 0).toInstant(ZoneOffset.UTC).toEpochMilli() && ms <= nowMs + AHEAD_MS

    /** An epoch in milliseconds (MediaStore DATE_TAKEN) as the local wall clock of [zone] AT THAT INSTANT, with the offset that was in force then. Null for 0, negative, unset or unbelievable values. */
    fun localOf(epochMs: Long?, zone: ZoneId, nowMs: Long): Pair<String, String>? {
        if (epochMs == null || epochMs <= 0 || !saneInstant(epochMs, nowMs)) return null
        val z = zone.rules.getOffset(Instant.ofEpochMilli(epochMs))
        return LocalDateTime.ofInstant(Instant.ofEpochMilli(epochMs), z).format(FMT) to offsetText(z.totalSeconds)
    }

    /** The container's creation time (UTC unless the text carries an offset) as the local wall clock of [zone] at that instant, with its offset. Null when it is not a date or not believable. */
    fun localOfContainer(text: String?, zone: ZoneId, nowMs: Long): Pair<String, String>? {
        val m = CONTAINER.find(text ?: return null) ?: return null
        val g = m.groupValues
        val ldt = try { LocalDateTime.of(g[1].toInt(), g[2].toInt(), g[3].toInt(), g[4].toInt(), g[5].toInt(), g[6].toInt()) } catch (e: Exception) { return null }
        val off = if (g[7].isEmpty() || g[7] == "Z") ZoneOffset.UTC else normalizeOffset(g[7])?.let { ZoneOffset.of(it) } ?: return null
        return localOf(ldt.toInstant(off).toEpochMilli(), zone, nowMs)
    }

    /** A date in a file name, or null (no date, not a real day, before 2000, in the future). A name with no clock gives the DAY at noon (`dayOnly`). */
    fun nameDate(name: String?, nowMs: Long): NameDate? {
        val m = NAME.find(name ?: return null) ?: return null
        val g = m.groupValues
        val dayOnly = g[4].isEmpty()
        val ldt = try { LocalDateTime.of(g[1].toInt(), g[2].toInt(), g[3].toInt(), if (dayOnly) 12 else g[4].toInt(), if (dayOnly) 0 else g[5].toInt(), if (dayOnly) 0 else g[6].toInt()) } catch (e: Exception) { return null }
        // the clock of a name has no zone: only the believability bounds apply (read as UTC, which is at most a day off the bound)
        if (!saneInstant(ldt.toInstant(ZoneOffset.UTC).toEpochMilli(), nowMs)) return null
        return NameDate(m.value, ldt.format(FMT), dayOnly)
    }

    /**
     * A whole video's (or clip's) capture time, best source first: (1) the gallery's date taken (MediaStore DATE_TAKEN, an instant), (2) the container's creation time (UTC, moved to the local clock of
     * [zone] at that date), (3) a date in the display name. `src` is `gallery` for (1), `name` for (3) and null for (2), `tz` is the offset used for (1) and (2) and absent for (3) (a name's clock has no
     * known zone: nothing is guessed). Null when no source has a believable time: the item then keeps its place in the order attached, and the file's modified time is never a substitute.
     */
    fun forVideo(dateTakenMs: Long?, containerUtc: String?, name: String?, zone: ZoneId, nowMs: Long): VideoWhen? {
        localOf(dateTakenMs, zone, nowMs)?.let { (t, tz) -> return VideoWhen(t, SRC_GALLERY, tz) }
        localOfContainer(containerUtc, zone, nowMs)?.let { (t, tz) -> return VideoWhen(t, null, tz) }
        nameDate(name, nowMs)?.let { return VideoWhen(it.taken, SRC_NAME, null) }
        return null
    }
}
