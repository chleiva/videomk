package com.videomk.app.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Which parts of a photo's metadata may be read and sent (the two switches in Settings). */
data class PhotoMetaPolicy(val useDates: Boolean = true, val useLocations: Boolean = true)

/**
 * What is read from a photo's original before it is stripped: when it was taken (local wall-clock) and an approximate place.
 * Latitude and longitude are rounded to 2 decimals (about 1 km) the moment they are created, so a precise coordinate never exists outside the reader.
 *
 * R296 (see [CaptureTime]): the time also says where it came from and its zone, all optional. [taken] is EXIF's date with [src] `exif` and [tz] EXIF's OffsetTime tag (when the camera wrote one);
 * with no EXIF date, [gallery] is the gallery's date taken (with [tz] the phone's zone at that instant), and with neither, [name] is only the date part of the file name. Only one of the three
 * sources is kept: the server trusts them in that order and a second one would only get in the way. The Settings switch for dates covers all of them.
 */
data class PhotoMeta(
    val taken: String? = null, val lat: Double? = null, val lon: Double? = null,
    val src: String? = null, val tz: String? = null, val gallery: String? = null, val name: String? = null,
) {
    val isEmpty: Boolean get() = taken == null && gallery == null && name == null && (lat == null || lon == null)

    /** The same metadata limited to what the switches allow. */
    fun limitedTo(policy: PhotoMetaPolicy): PhotoMeta =
        if (policy.useDates) PhotoMeta(taken, if (policy.useLocations) lat else null, if (policy.useLocations) lon else null, src, tz, gallery, name)
        else PhotoMeta(lat = if (policy.useLocations) lat else null, lon = if (policy.useLocations) lon else null)

    /**
     * When EXIF gave no date: the gallery's date taken (MediaStore, an instant: local wall clock of [zone] at that instant, with that offset), else the date part of the file name. Nothing else:
     * never the file's modified time. A photo that already has an EXIF date, or a switch that is off, is returned as it is.
     */
    fun withFallbacks(galleryMs: Long?, fileName: String?, policy: PhotoMetaPolicy, zone: java.time.ZoneId = java.time.ZoneId.systemDefault(), nowMs: Long = System.currentTimeMillis()): PhotoMeta {
        if (!policy.useDates || taken != null) return this
        CaptureTime.localOf(galleryMs, zone, nowMs)?.let { (t, off) -> return copy(gallery = t, tz = off) }
        CaptureTime.nameDate(fileName, nowMs)?.let { return copy(name = it.fragment) }
        return this
    }

    companion object {
        private val DATE = Regex("""^(\d{4})[:\-](\d{2})[:\-](\d{2})[ T](\d{2}):(\d{2}):(\d{2})""")

        /** EXIF "YYYY:MM:DD HH:MM:SS" to "YYYY-MM-DDTHH:MM:SS"; null when it isn't a real date (cameras write zeros for "unknown"). */
        fun parseDate(exif: String?): String? {
            val m = DATE.find(exif?.trim() ?: return null) ?: return null
            val g = m.groupValues.drop(1).map { it.toInt() }
            val y = g[0]; val mo = g[1]; val d = g[2]; val h = g[3]; val mi = g[4]; val s = g[5]
            if (y < 1900 || mo !in 1..12 || d !in 1..31 || h !in 0..23 || mi !in 0..59 || s !in 0..60) return null
            return "%04d-%02d-%02dT%02d:%02d:%02d".format(y, mo, d, h, mi, minOf(s, 59))
        }

        /** Two decimals (about 1 km), never negative zero. */
        fun round2(v: Double): Double = (Math.round(v * 100.0) / 100.0).let { if (it == 0.0) 0.0 else it }

        /** A signed latitude and longitude (south and west negative, as ExifInterface returns them) rounded to 2 decimals; null when out of range. */
        fun place(lat: Double?, lon: Double?): Pair<Double, Double>? {
            if (lat == null || lon == null || lat.isNaN() || lon.isNaN()) return null
            if (lat !in -90.0..90.0 || lon !in -180.0..180.0) return null
            return round2(lat) to round2(lon)
        }

        /** Builds the metadata from the raw EXIF values, reading only what the policy allows (a switch that is off is not looked at). */
        fun fromExif(dateOriginal: String?, dateTime: String?, latLong: DoubleArray?, policy: PhotoMetaPolicy, offsetOriginal: String? = null, offsetTime: String? = null): PhotoMeta {
            val taken = if (policy.useDates) parseDate(dateOriginal) ?: parseDate(dateTime) else null
            // the zone of the EXIF date: OffsetTimeOriginal belongs to DateTimeOriginal, OffsetTime to DateTime; a phone that writes only one of them writes the same zone in both
            val tz = if (taken != null) CaptureTime.normalizeOffset(offsetOriginal) ?: CaptureTime.normalizeOffset(offsetTime) else null
            val p = if (policy.useLocations && latLong != null && latLong.size >= 2) place(latLong[0], latLong[1]) else null
            return PhotoMeta(taken, p?.first, p?.second, src = if (taken != null) CaptureTime.SRC_EXIF else null, tz = tz)
        }

        /** The `media_meta` request field: keyed by media id, only photos that have something, only the fields present. Null when nothing at all. */
        fun requestJson(ids: List<String>, metas: List<PhotoMeta?>, policy: PhotoMetaPolicy = PhotoMetaPolicy()): JsonObject? {
            val entries = ids.zip(metas).mapNotNull { (id, m) ->
                val lim = m?.limitedTo(policy)?.takeIf { !it.isEmpty } ?: return@mapNotNull null
                val withPlace = lim.lat != null && lim.lon != null
                id to buildJsonObject {
                    lim.taken?.let { put("taken", it); lim.src?.let { s -> put("src", s) } }
                    lim.gallery?.let { put("gallery", it) }
                    if (lim.taken != null || lim.gallery != null) lim.tz?.let { put("tz", it) }
                    lim.name?.let { put("name", it) }
                    if (withPlace) { put("lat", lim.lat!!); put("lon", lim.lon!!) }
                }
            }
            return if (entries.isEmpty()) null else JsonObject(entries.toMap())
        }
    }
}
