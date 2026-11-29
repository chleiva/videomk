package com.videomk.app.data

import android.content.ContentResolver
import android.content.Context
import android.graphics.Bitmap
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.media.MediaMuxer
import android.net.Uri
import android.provider.OpenableColumns
import com.videomk.app.core.ClipMedia
import com.videomk.app.core.ClipProbe
import com.videomk.app.core.VideoPick
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer

/** What the system photo picker handed over (a video). The grant is temporary and never made persistable: the file is read once into a private copy. Name and size are never logged. */
object VideoPicker {
    fun pickOf(resolver: ContentResolver, uri: Uri): VideoPick {
        var name: String? = null
        var size: Long? = null
        try {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    c.getColumnIndex(OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 && !c.isNull(it) }?.let { name = c.getString(it) }
                    c.getColumnIndex(OpenableColumns.SIZE).takeIf { it >= 0 && !c.isNull(it) }?.let { size = c.getLong(it) }
                }
            }
        } catch (e: Exception) { /* a provider that will not say: the copy checks the size itself */ }
        val mime = try { resolver.getType(uri) } catch (e: Exception) { null }
        return VideoPick(name, mime, size, uri) { try { resolver.openInputStream(uri) } catch (e: Exception) { null } }
    }
}

/** The platform's own tools, no extra library: [MediaMetadataRetriever] to read, [MediaExtractor] + [MediaMuxer] to cut the first seconds without re-encoding. */
class AndroidClipMedia(private val context: Context) : ClipMedia {
    override fun probe(pick: VideoPick): ClipProbe? {
        val uri = pick.handle as? Uri ?: return null
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(context, uri)
            readProbe(r)
        } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }

    private fun readProbe(r: MediaMetadataRetriever): ClipProbe {
        val dur = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull()
        val audio = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO)?.let { it == "yes" }
        var w = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull()
        var h = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull()
        val rot = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toIntOrNull() ?: 0
        if (rot == 90 || rot == 270) { val t = w; w = h; h = t }
        return ClipProbe(dur, audio, w, h, frame(r, dur))
    }

    /** A poster from the clip itself: a frame about half a second in (or the first one for a very short clip). */
    private fun frame(r: MediaMetadataRetriever, durationMs: Long?): ByteArray? = try {
        val at = if ((durationMs ?: 0) > 1200) 500_000L else 0L
        val bmp = r.getFrameAtTime(at, MediaMetadataRetriever.OPTION_CLOSEST_SYNC) ?: r.getFrameAtTime(0)
        bmp?.let { b ->
            val scale = 384f / maxOf(b.width, b.height)
            val small = if (scale < 1f) Bitmap.createScaledBitmap(b, (b.width * scale).toInt().coerceAtLeast(1), (b.height * scale).toInt().coerceAtLeast(1), true) else b
            ByteArrayOutputStream().also { small.compress(Bitmap.CompressFormat.JPEG, 82, it) }.toByteArray()
        }
    } catch (e: Exception) { null }

    override fun thumbnail(file: File): ByteArray? {
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(file.absolutePath)
            frame(r, r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull())
        } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }

    /**
     * The first [seconds] of [src] as an MP4, highest fidelity first: (1) a lossless remux of the original samples (no re-encode: H.264 or HEVC, 4K, 10-bit and HDR metadata pass through,
     * the rotation is kept as the orientation hint); (2) when that fails (a codec the MP4 muxer refuses, a broken index) a Media3 Transformer re-encode of the first seconds.
     * Without [keepAudio] the sound tracks are left out in both.
     */
    override fun trim(src: File, dst: File, seconds: Double, keepAudio: Boolean): Boolean = cut(Source.OfFile(src), dst, seconds, keepAudio)

    /** R209: the same cut read straight from the picker's Uri (the system keeps the grant for the session): the original is never copied. */
    override fun trimFrom(pick: VideoPick, dst: File, seconds: Double, keepAudio: Boolean): Boolean {
        val uri = pick.handle as? Uri ?: return false
        return cut(Source.OfUri(context, uri), dst, seconds, keepAudio)
    }

    private fun cut(src: Source, dst: File, seconds: Double, keepAudio: Boolean): Boolean {
        if (remux(src, dst, seconds, keepAudio) && ClipCut.plausible(dst, seconds)) return true
        runCatching { dst.delete() }
        if (TransformerCut(context).cut(src.uri(), dst, seconds, keepAudio) && ClipCut.plausible(dst, seconds)) return true
        runCatching { dst.delete() }
        return false
    }

    /** Where the original is read from: a file of ours, or the picker's Uri. Nothing is copied either way. */
    internal sealed interface Source {
        fun extractor(): MediaExtractor
        fun rotation(): Int
        fun uri(): Uri

        class OfFile(private val f: File) : Source {
            override fun extractor() = MediaExtractor().also { it.setDataSource(f.absolutePath) }
            override fun rotation(): Int = rotationOf { it.setDataSource(f.absolutePath) }
            override fun uri(): Uri = Uri.fromFile(f)
        }

        class OfUri(private val context: Context, private val u: Uri) : Source {
            override fun extractor() = MediaExtractor().also { it.setDataSource(context, u, null) }
            override fun rotation(): Int = rotationOf { it.setDataSource(context, u) }
            override fun uri(): Uri = u
        }

        companion object {
            fun rotationOf(set: (MediaMetadataRetriever) -> Unit): Int {
                val r = MediaMetadataRetriever()
                return try { set(r); r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toIntOrNull() ?: 0 } catch (e: Exception) { 0 } finally { runCatching { r.release() } }
            }
        }
    }

    internal fun remux(src: File, dst: File, seconds: Double, keepAudio: Boolean): Boolean = remux(Source.OfFile(src), dst, seconds, keepAudio)

    internal fun remux(source: Source, dst: File, seconds: Double, keepAudio: Boolean): Boolean {
        var opened: MediaExtractor? = null
        var muxer: MediaMuxer? = null
        var started = false
        var stopFailed = false
        try {
            val extractor = source.extractor().also { opened = it }
            val map = HashMap<Int, Int>()
            val rotation = source.rotation()
            muxer = MediaMuxer(dst.absolutePath, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
            if (rotation != 0) muxer.setOrientationHint(rotation)
            var haveVideo = false; var haveAudio = false
            var bufSize = 8 * 1024 * 1024
            for (i in 0 until extractor.trackCount) {
                val f = extractor.getTrackFormat(i)
                val mime = f.getString(MediaFormat.KEY_MIME) ?: continue
                val isVideo = mime.startsWith("video/")
                val take = (isVideo && !haveVideo) || (keepAudio && !haveAudio && mime.startsWith("audio/"))
                if (!take) continue
                val idx = try { muxer.addTrack(f) } catch (e: Exception) { android.util.Log.w("ClipMedia", "addTrack failed: $mime ${e.message?.take(80)}"); if (isVideo) return false else continue }   // a sound the MP4 muxer cannot hold is left out; a picture it cannot hold is the fallback's job
                if (isVideo) haveVideo = true else haveAudio = true
                map[i] = idx
                extractor.selectTrack(i)
                if (f.containsKey(MediaFormat.KEY_MAX_INPUT_SIZE)) bufSize = maxOf(bufSize, f.getInteger(MediaFormat.KEY_MAX_INPUT_SIZE))
            }
            if (!haveVideo) { android.util.Log.w("ClipMedia", "no video track"); return false }
            muxer.start(); started = true
            // a key frame of a 4K clip can be several MB: the buffer follows the real sample size (API 28+) and grows if a provider gives no size
            var buf = ByteBuffer.allocate(bufSize)
            val info = MediaCodec.BufferInfo()
            val limitUs = (seconds * 1_000_000).toLong() + SLACK_US   // B-frames: a few samples after the 5 s mark can still belong to it
            var written = 0
            while (true) {
                if (android.os.Build.VERSION.SDK_INT >= 28) { val need = extractor.sampleSize; if (need > buf.capacity()) buf = ByteBuffer.allocate(need.toInt() + 1024) }
                val size = try { extractor.readSampleData(buf, 0) } catch (e: IllegalArgumentException) {
                    if (buf.capacity() >= MAX_SAMPLE) return false
                    buf = ByteBuffer.allocate(buf.capacity() * 2); continue
                }
                val t = extractor.sampleTime
                // the end of the stream is size < 0 (NOT a negative time: the first AAC sample of most phone and ffmpeg files starts at about -23 ms, the encoder delay, which ended the old loop at once)
                if (size < 0 || t > limitUs) break
                info.set(0, size, maxOf(0L, t), if (extractor.sampleFlags and MediaExtractor.SAMPLE_FLAG_SYNC != 0) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0)
                muxer.writeSampleData(map[extractor.sampleTrackIndex] ?: break, buf, info)
                written++
                extractor.advance()
            }
            return written > 0
        } catch (e: Exception) {
            android.util.Log.w("ClipMedia", "remux failed: ${e.javaClass.simpleName}: ${e.message?.take(120)}")   // no file name, no path
            return false
        } finally {
            runCatching { opened?.release() }
            try { if (started) muxer?.stop() } catch (e: Exception) { stopFailed = true; android.util.Log.w("ClipMedia", "muxer stop failed: ${e.message?.take(120)}") }
            runCatching { muxer?.release() }
        }
    }

    private companion object {
        const val SLACK_US = 400_000L
        const val MAX_SAMPLE = 128 * 1024 * 1024
    }
}

/** Sanity check of a cut: it opens, has a picture, and lasts about as long as asked (never nothing, never far more). */
object ClipCut {
    fun plausible(f: File, seconds: Double): Boolean {
        if (!f.exists() || f.length() < 1000) return false
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(f.absolutePath)
            val has = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_VIDEO) == "yes"
            val ms = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: return false
            has && ms > 300 && ms <= (seconds * 1000).toLong() + 2500
        } catch (e: Exception) { false } finally { runCatching { r.release() } }
    }
}
