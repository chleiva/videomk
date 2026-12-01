package com.videomk.app.data

import android.content.ContentResolver
import android.content.Context
import android.media.MediaMetadataRetriever
import android.net.Uri
import com.videomk.app.core.CaptureTime
import com.videomk.app.core.VideoPlace
import com.videomk.app.core.VideoWhen
import java.time.ZoneId

/**
 * R296: when a picked video was filmed, read from the picker's own reference (never from a copy, never from the file's modified time). Best source first, see [CaptureTime.forVideo]:
 * the gallery's date taken (MediaStore `date_taken`, one cheap query), then the container's creation time (MediaMetadataRetriever, UTC: it reads the header, not the file, and is only
 * opened when the gallery had no date), then a date in the file name. Any problem is "no time": it can never fail an add or an upload. Call it off the main thread.
 */
object VideoFilmed {
    /** The container's creation date as the retriever words it ("20261130T143000.000Z", UTC), or null. */
    fun containerDate(context: Context, uri: Uri): String? {
        val r = MediaMetadataRetriever()
        return try { r.setDataSource(context, uri); r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DATE) } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }

    /**
     * R352: the approximate place the video file carries (ISO 6709, rounded to 2 decimals), or null. The Photo Picker and the Media provider hide it unless the app holds ACCESS_MEDIA_LOCATION and
     * asks for the ORIGINAL ([MediaOriginal.forReading]); with no grant the answer is simply "no place". Header only, never the frames. Never called while the location switch is off.
     */
    fun place(context: Context, uri: Uri): Pair<Double, Double>? {
        val r = MediaMetadataRetriever()
        return try { r.setDataSource(context, MediaOriginal.forReading(context, uri)); VideoPlace.parse(r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_LOCATION)) } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }

    /**
     * @param container the container date when the caller already read it (the composer's probe did): it is then never read twice.
     * @param askContainer open the retriever here when the gallery has no date and [container] is not known.
     */
    fun read(context: Context, resolver: ContentResolver, uri: Uri, container: String? = null, askContainer: Boolean = true, locations: Boolean = false, zone: ZoneId = ZoneId.systemDefault(), nowMs: Long = System.currentTimeMillis()): VideoWhen? = try {
        val facts = MediaFacts.query(resolver, uri)
        val galleryHasIt = CaptureTime.localOf(facts.dateTakenMs, zone, nowMs) != null
        val c = container ?: if (!galleryHasIt && askContainer) containerDate(context, uri) else null
        CaptureTime.forVideo(facts.dateTakenMs, c, facts.name, zone, nowMs)?.let { if (locations) it.withPlace(place(context, uri)) else it }.also { w ->
            com.videomk.app.DebugHooks.note("film", "container_read=${c != null} answer=${if (w == null) "none" else w.src ?: "container"}")   // debug builds only
        }
    } catch (e: Exception) { null }
}
