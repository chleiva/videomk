package com.videomk.app.data

import android.content.ContentResolver
import android.content.Context
import android.graphics.Bitmap
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.net.Uri
import com.videomk.app.core.LvFacts
import com.videomk.app.core.LvMediaReader
import com.videomk.app.core.LvPick
import com.videomk.app.core.LvRead
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.ByteArrayOutputStream

/** A picked video as a [LvPick]: name, size and type from the picker's own columns (never logged); the Uri is the handle. Nothing is copied: a long video is read where it is. */
object LvPicker {
    fun pickOf(resolver: ContentResolver, uri: Uri): LvPick {
        val p = VideoPicker.pickOf(resolver, uri)
        return LvPick(uri.toString(), uri, p.name, p.size, p.mime)
    }
}

/**
 * Reads length, picture size, codec, sound and a poster frame of a picked video with the platform's own tools (no extra library), off the main thread. Only metadata and one small frame are
 * read: a 20 GB file is never loaded. A file the platform cannot open is null (the chip says so).
 */
class AndroidLvMediaReader(private val context: Context) : LvMediaReader {
    override suspend fun read(handle: Any): LvRead? = withContext(Dispatchers.IO) {
        val uri = handle as? Uri ?: return@withContext null
        val r = MediaMetadataRetriever()
        try {
            r.setDataSource(context, uri)
            val ms = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: return@withContext null
            var w = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull()
            var h = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull()
            val rot = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toIntOrNull() ?: 0
            if (rot == 90 || rot == 270) { val t = w; w = h; h = t }
            val audio = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO)?.let { it == "yes" }
            val (codec, depth) = codecOf(uri)
            LvRead(LvFacts(ms / 1000.0, w, h, codec, depth, audio), poster(r, ms))
        } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }

    /** The first video track's codec word ("h264", "hevc", "vp9", "av1") and, for HEVC Main 10, the bit depth. Null when unknown. */
    private fun codecOf(uri: Uri): Pair<String?, Int?> {
        val ex = MediaExtractor()
        return try {
            ex.setDataSource(context, uri, null)
            for (i in 0 until ex.trackCount) {
                val f = ex.getTrackFormat(i)
                val mime = f.getString(MediaFormat.KEY_MIME) ?: continue
                if (!mime.startsWith("video/")) continue
                val codec = when (mime) { "video/avc" -> "h264"; "video/hevc" -> "hevc"; "video/x-vnd.on2.vp9" -> "vp9"; "video/av01" -> "av1"; else -> null }
                val tenBit = mime == "video/hevc" && f.containsKey(MediaFormat.KEY_PROFILE) && f.getInteger(MediaFormat.KEY_PROFILE) == 2   // HEVCProfileMain10
                return codec to (if (tenBit) 10 else null)
            }
            null to null
        } catch (e: Exception) { null to null } finally { runCatching { ex.release() } }
    }

    /** A poster from the video itself: a frame about half a second in, 384 px on the long side. */
    private fun poster(r: MediaMetadataRetriever, durationMs: Long): ByteArray? = try {
        val at = if (durationMs > 1200) 500_000L else 0L
        val bmp = r.getFrameAtTime(at, MediaMetadataRetriever.OPTION_CLOSEST_SYNC) ?: r.getFrameAtTime(0)
        bmp?.let { b ->
            val scale = 384f / maxOf(b.width, b.height)
            val small = if (scale < 1f) Bitmap.createScaledBitmap(b, (b.width * scale).toInt().coerceAtLeast(1), (b.height * scale).toInt().coerceAtLeast(1), true) else b
            ByteArrayOutputStream().also { small.compress(Bitmap.CompressFormat.JPEG, 82, it) }.toByteArray()
        }
    } catch (e: Exception) { null }

    /** A frame at [seconds] for the Trim preview (the start or the end of the chosen part), 640 px on the long side. */
    suspend fun frameAt(handle: Any, seconds: Double): Bitmap? = withContext(Dispatchers.IO) {
        val uri = handle as? Uri ?: return@withContext null
        val r = MediaMetadataRetriever()
        try {
            r.setDataSource(context, uri)
            val b = r.getFrameAtTime((seconds * 1_000_000).toLong(), MediaMetadataRetriever.OPTION_CLOSEST_SYNC) ?: return@withContext null
            val scale = 640f / maxOf(b.width, b.height)
            if (scale < 1f) Bitmap.createScaledBitmap(b, (b.width * scale).toInt().coerceAtLeast(1), (b.height * scale).toInt().coerceAtLeast(1), true) else b
        } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }

    /** Frames spread across the video for the Trim strip (about ten). Each is small; a failed frame is left out. */
    suspend fun strip(handle: Any, durationS: Double, count: Int = 10): List<Bitmap?> = withContext(Dispatchers.IO) {
        val uri = handle as? Uri ?: return@withContext emptyList()
        val r = MediaMetadataRetriever()
        try {
            r.setDataSource(context, uri)
            List(count) { i ->
                val at = ((i + 0.5) / count * durationS * 1_000_000).toLong()
                try {
                    r.getFrameAtTime(at, MediaMetadataRetriever.OPTION_CLOSEST_SYNC)?.let { b ->
                        val scale = 160f / maxOf(b.width, b.height)
                        if (scale < 1f) Bitmap.createScaledBitmap(b, (b.width * scale).toInt().coerceAtLeast(1), (b.height * scale).toInt().coerceAtLeast(1), true) else b
                    }
                } catch (e: Exception) { null }
            }
        } catch (e: Exception) { emptyList() } finally { runCatching { r.release() } }
    }
}
