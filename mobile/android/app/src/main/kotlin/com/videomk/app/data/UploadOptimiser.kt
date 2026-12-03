package com.videomk.app.data

import android.content.Context
import android.media.MediaCodecInfo
import android.media.MediaCodecList
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.Handler
import android.os.HandlerThread
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.common.audio.AudioProcessor
import androidx.media3.common.Effect
import androidx.media3.effect.FrameDropEffect
import androidx.media3.effect.Presentation
import androidx.media3.transformer.Composition
import androidx.media3.transformer.DefaultEncoderFactory
import androidx.media3.transformer.EditedMediaItem
import androidx.media3.transformer.EncoderSelector
import androidx.media3.transformer.Effects
import androidx.media3.transformer.ExportException
import androidx.media3.transformer.ExportResult
import androidx.media3.transformer.ProgressHolder
import androidx.media3.transformer.Transformer
import androidx.media3.transformer.VideoEncoderSettings
import com.google.common.collect.ImmutableList
import com.videomk.app.core.EncodeOutcome
import com.videomk.app.core.MediaCheck
import com.videomk.app.core.Mp4Header
import com.videomk.app.core.OptimiseEncoder
import com.videomk.app.core.OptimiseEnv
import com.videomk.app.core.OptimiseFacts
import com.videomk.app.core.OptimiseMedia
import com.videomk.app.core.OptimisePlan
import com.videomk.app.core.UploadQuality
import kotlinx.coroutines.CancellableContinuation
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import kotlinx.coroutines.Dispatchers
import java.io.File
import kotlin.coroutines.resume

/**
 * R435 (docs/UPLOAD_OPTIMISE_R435.md): the platform half of the upload optimiser. Media3 Transformer (already in the app for the clip cut: no new library, no APK growth) makes the smaller copy with the phone's
 * HARDWARE encoder: HEVC (H.264 where the phone has no hardware HEVC encoder) at the plan's size and bitrate, the frame rate kept, the sound copied untouched (no audio effect: Transformer transmuxes it), the
 * rotation as the picture is shown. HDR / 10-bit never get here (the decision skips them). Nothing in this file logs a name, a path or a size.
 */

/** The person's "Upload quality" choice, on the phone (not an account setting). Default [UploadQuality.Optimised]. */
class UploadQualityStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(UploadQuality.PREFS, Context.MODE_PRIVATE)
    fun get(): UploadQuality = runCatching { UploadQuality.of(prefs.getString(UploadQuality.KEY, null)) }.getOrDefault(UploadQuality.Optimised)
    fun set(q: UploadQuality) { runCatching { prefs.edit().putString(UploadQuality.KEY, q.id).apply() } }
}

/** What THIS phone encodes at, learned from its own finished copies (a moving average of seconds of video per second of work). Kept on the phone. */
class EncodeSpeedStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences("upload_optimise_speed", Context.MODE_PRIVATE)
    fun load(): Double? = runCatching { prefs.getFloat("rt", 0f).toDouble().takeIf { it > 0 } }.getOrNull()
    fun save(realtime: Double) { runCatching { prefs.edit().putFloat("rt", realtime.toFloat()).apply() } }
}

/** Which encoders the phone has. Hardware only: a software encoder is far too slow to pay. */
object EncoderProbe {
    /** The names of the hardware encoders for [mime] that take a [w]x[h] picture at [fps] and [bitrate], best first. */
    fun hardware(mime: String, w: Int, h: Int, fps: Int, bitrate: Int): List<MediaCodecInfo> = try {
        MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.filter { info ->
            info.isEncoder && info.supportedTypes.any { it.equals(mime, true) } && isHardware(info) && supports(info, mime, w, h, fps, bitrate)
        }
    } catch (e: Exception) { emptyList() }

    fun isHardware(info: MediaCodecInfo): Boolean =
        if (Build.VERSION.SDK_INT >= 29) info.isHardwareAccelerated && !info.isSoftwareOnly
        else !(info.name.startsWith("OMX.google.") || info.name.startsWith("c2.android.") || info.name.startsWith("c2.google."))

    private fun supports(info: MediaCodecInfo, mime: String, w: Int, h: Int, fps: Int, bitrate: Int): Boolean = try {
        val v = info.getCapabilitiesForType(mime).videoCapabilities ?: return false
        // a portrait picture is checked both ways: encoders list limits for the landscape shape
        (v.isSizeSupported(w, h) || v.isSizeSupported(h, w)) && v.bitrateRange.contains(bitrate) &&
            (v.areSizeAndRateSupported(w, h, fps.toDouble()) || v.areSizeAndRateSupported(h, w, fps.toDouble()))
    } catch (e: Exception) { false }

    /** Can this phone make a copy of [w]x[h] at [fps]? HEVC first; the answer for the decision. */
    fun env(w: Int, h: Int, fps: Int, bitrate: Int, uplinkBps: Double?, encodeRealtime: Double?, freeBytes: Long?): OptimiseEnv =
        OptimiseEnv(hevc = hardware(MimeTypes.VIDEO_H265, w, h, fps, bitrate).isNotEmpty(), avc = hardware(MimeTypes.VIDEO_H264, w, h, fps, bitrate).isNotEmpty(), uplinkBps = uplinkBps, encodeRealtime = encodeRealtime, freeBytes = freeBytes)
}

/** Reads a video's facts, checks a copy, and finds the original's creation time. Header work only: MediaExtractor and MediaMetadataRetriever never decode the picture. */
class AndroidOptimiseMedia(private val context: Context) : OptimiseMedia {
    override suspend fun facts(src: String, sizeBytes: Long, durationMs: Long?): OptimiseFacts? = withContext(Dispatchers.IO) {
        val ex = MediaExtractor()
        try {
            ex.setDataSource(context, Uri.parse(src), null)
            var f: MediaFormat? = null
            for (i in 0 until ex.trackCount) { val t = ex.getTrackFormat(i); if ((t.getString(MediaFormat.KEY_MIME) ?: "").startsWith("video/")) { f = t; break } }
            f ?: return@withContext null
            val rot = if (f.containsKey(MediaFormat.KEY_ROTATION)) f.getInteger(MediaFormat.KEY_ROTATION) else 0
            var w = f.getInteger(MediaFormat.KEY_WIDTH); var h = f.getInteger(MediaFormat.KEY_HEIGHT)
            if (rot == 90 || rot == 270) { val t = w; w = h; h = t }
            val mime = f.getString(MediaFormat.KEY_MIME) ?: ""
            val dur = durationMs?.takeIf { it > 0 } ?: f.takeIf { it.containsKey(MediaFormat.KEY_DURATION) }?.getLong(MediaFormat.KEY_DURATION)?.div(1000) ?: return@withContext null
            OptimiseFacts(w, h, frameRate(f, src, dur), dur / 1000.0, sizeBytes, hdr = isHdr(f, mime))
        } catch (e: Exception) { null } finally { runCatching { ex.release() } }
    }

    private fun frameRate(f: MediaFormat, src: String, durMs: Long): Double {
        if (f.containsKey(MediaFormat.KEY_FRAME_RATE)) runCatching { f.getInteger(MediaFormat.KEY_FRAME_RATE) }.getOrNull()?.takeIf { it > 0 }?.let { return it.toDouble() }
        if (f.containsKey(MediaFormat.KEY_FRAME_RATE)) runCatching { f.getFloat(MediaFormat.KEY_FRAME_RATE) }.getOrNull()?.takeIf { it > 0f }?.let { return it.toDouble() }
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(context, Uri.parse(src))
            val n = if (Build.VERSION.SDK_INT >= 28) r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_FRAME_COUNT)?.toDoubleOrNull() else null
            if (n != null && n > 0 && durMs > 0) n * 1000.0 / durMs else 30.0
        } catch (e: Exception) { 30.0 } finally { runCatching { r.release() } }
    }

    /** HDR (PQ or HLG), Dolby Vision, or a 10-bit profile: never converted on the phone. Anything the format does not say is read as SDR 8-bit. */
    private fun isHdr(f: MediaFormat, mime: String): Boolean {
        if (mime.equals("video/dolby-vision", true)) return true
        if (Build.VERSION.SDK_INT >= 24 && f.containsKey(MediaFormat.KEY_COLOR_TRANSFER)) {
            val t = f.getInteger(MediaFormat.KEY_COLOR_TRANSFER)
            if (t == MediaFormat.COLOR_TRANSFER_ST2084 || t == MediaFormat.COLOR_TRANSFER_HLG) return true
        }
        if (f.containsKey(MediaFormat.KEY_PROFILE)) {
            val p = f.getInteger(MediaFormat.KEY_PROFILE)
            if (mime.equals(MimeTypes.VIDEO_H265, true) && p in setOf(MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10, MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10, MediaCodecInfo.CodecProfileLevel.HEVCProfileMain10HDR10Plus)) return true
            if (mime.equals(MimeTypes.VIDEO_H264, true) && p == MediaCodecInfo.CodecProfileLevel.AVCProfileHigh10) return true
            if (mime.equals(MimeTypes.VIDEO_AV1, true) && p in setOf(MediaCodecInfo.CodecProfileLevel.AV1ProfileMain10, MediaCodecInfo.CodecProfileLevel.AV1ProfileMain10HDR10, MediaCodecInfo.CodecProfileLevel.AV1ProfileMain10HDR10Plus)) return true
        }
        return false
    }

    override suspend fun check(path: String): MediaCheck? = withContext(Dispatchers.IO) {
        val r = MediaMetadataRetriever()
        try {
            r.setDataSource(context, Uri.parse(path))
            if (r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_VIDEO) != "yes") return@withContext null
            val dur = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull() ?: return@withContext null
            var w = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH)?.toIntOrNull() ?: return@withContext null
            var h = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT)?.toIntOrNull() ?: return@withContext null
            val rot = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION)?.toIntOrNull() ?: 0
            if (rot == 90 || rot == 270) { val t = w; w = h; h = t }
            MediaCheck(dur, r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) == "yes", w, h)
        } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }

    override suspend fun createdUnix(src: String): Long? = withContext(Dispatchers.IO) {
        val r = MediaMetadataRetriever()
        try { r.setDataSource(context, Uri.parse(src)); Mp4Header.parseRetrieverDate(r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DATE)) } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }
}

/** Media3 Transformer on its own thread (it needs a looper), one export at a time, with progress, a "stop now" hook and cancellation. */
class TransformerEncoder(private val context: Context, private val hardwareOnly: Boolean = true) : OptimiseEncoder {
    override suspend fun encode(src: String, plan: OptimisePlan, dst: File, progress: (Int) -> Unit, giveUp: (Long, Int) -> Boolean): EncodeOutcome {
        val thread = HandlerThread("upload-optimise").also { it.start() }
        val handler = Handler(thread.looper)
        var transformer: Transformer? = null
        val started = System.currentTimeMillis()
        try {
            return suspendCancellableCoroutine { cont: CancellableContinuation<EncodeOutcome> ->
                cont.invokeOnCancellation { handler.post { runCatching { transformer?.cancel() } } }
                handler.post {
                    try {
                        val mime = if (plan.codec == "hevc") MimeTypes.VIDEO_H265 else MimeTypes.VIDEO_H264
                        val item = MediaItem.fromUri(Uri.parse(src))
                        val video = ArrayList<Effect>()
                        // the picture is scaled by ONE factor, aspect kept (the plan's size is the DISPLAYED size: the rotation is applied to the frames)
                        video += Presentation.createForWidthAndHeight(plan.w, plan.h, Presentation.LAYOUT_SCALE_TO_FIT)
                        if (plan.fps >= 60.0) video += FrameDropEffect.createDefaultFrameDropEffect(plan.fps.toFloat())   // a 120 fps slow motion is brought to 60; 60 and below keep every frame
                        val edited = EditedMediaItem.Builder(item).setEffects(Effects(emptyList<AudioProcessor>(), video)).build()   // no audio effect: the sound is passed through untouched
                        val settings = VideoEncoderSettings.Builder().setBitrate(plan.bitrate).setBitrateMode(MediaCodecInfo.EncoderCapabilities.BITRATE_MODE_VBR).setiFrameIntervalSeconds(1f)
                            .setEncoderPerformanceParameters(Short.MAX_VALUE.toInt(), 1)   // offline work: the encoder may run as fast as it can (operating rate max, priority "best effort")
                            .build()
                        val factory = DefaultEncoderFactory.Builder(context).setRequestedVideoEncoderSettings(settings).setEnableFallback(false)
                            .apply { if (hardwareOnly) setVideoEncoderSelector(HardwareOnly) }.build()
                        val t = Transformer.Builder(context).setLooper(thread.looper).setVideoMimeType(mime).setEncoderFactory(factory)
                            .addListener(object : Transformer.Listener {
                                override fun onCompleted(composition: Composition, exportResult: ExportResult) { if (cont.isActive) cont.resume(EncodeOutcome.Done(System.currentTimeMillis() - started)) }
                                override fun onError(composition: Composition, exportResult: ExportResult, exportException: ExportException) { if (cont.isActive) cont.resume(EncodeOutcome.Failed("transformer ${exportException.errorCodeName}")) }
                            }).build()
                        transformer = t
                        t.start(edited, dst.absolutePath)
                        poll(handler, t, started, progress, giveUp, cont)
                    } catch (e: Exception) { if (cont.isActive) cont.resume(EncodeOutcome.Failed("start ${e.javaClass.simpleName}")) }
                }
            }
        } finally {
            handler.post { runCatching { transformer?.cancel() }; thread.quitSafely() }   // a finished or cancelled export: the looper ends
        }
    }

    /** Asks the progress twice a second (on the exporter's own thread), tells the caller, and stops the export when the caller says it no longer pays. */
    private fun poll(handler: Handler, t: Transformer, started: Long, progress: (Int) -> Unit, giveUp: (Long, Int) -> Boolean, cont: CancellableContinuation<EncodeOutcome>) {
        val holder = ProgressHolder()
        val tick = object : Runnable {
            override fun run() {
                if (!cont.isActive) return
                val state = t.getProgress(holder)
                val pct = if (state == Transformer.PROGRESS_STATE_AVAILABLE) holder.progress else 0
                if (state == Transformer.PROGRESS_STATE_AVAILABLE) progress(pct)
                if (state != Transformer.PROGRESS_STATE_NOT_STARTED && giveUp(System.currentTimeMillis() - started, pct)) {
                    runCatching { t.cancel() }
                    if (cont.isActive) cont.resume(EncodeOutcome.Failed("gave up"))
                    return
                }
                handler.postDelayed(this, 500)
            }
        }
        handler.postDelayed(tick, 500)
    }

    /** Hardware encoders only (a software encoder would take many times the video's length). */
    private object HardwareOnly : EncoderSelector {
        override fun selectEncoderInfos(mimeType: String): ImmutableList<MediaCodecInfo> =
            ImmutableList.copyOf(EncoderSelector.DEFAULT.selectEncoderInfos(mimeType).filter { EncoderProbe.isHardware(it) })
    }
}
