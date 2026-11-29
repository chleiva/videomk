package com.videomk.app.data

import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.HandlerThread
import androidx.media3.common.MediaItem
import androidx.media3.common.MimeTypes
import androidx.media3.transformer.DefaultEncoderFactory
import androidx.media3.transformer.EditedMediaItem
import androidx.media3.transformer.ExportException
import androidx.media3.transformer.ExportResult
import androidx.media3.transformer.Composition
import androidx.media3.transformer.Transformer
import androidx.media3.transformer.VideoEncoderSettings
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * The fallback of the first-seconds cut (ClipMedia.remux failed): Media3 Transformer clips 0..[seconds] and re-encodes to H.264 at a high bitrate (so a 4K clip stays sharp and
 * under the server's cap), keeping the rotation and, with `keepAudio`, the sound. HDR is tone-mapped to SDR where the phone can (the server's copy is SDR anyway).
 */
class TransformerCut(private val context: Context) {
    fun cut(src: File, dst: File, seconds: Double, keepAudio: Boolean, timeoutSeconds: Long = 240): Boolean = cut(Uri.fromFile(src), dst, seconds, keepAudio, timeoutSeconds)

    /** R209: straight from the picker's Uri too (a content:// Uri opens through the resolver; the original is never copied). */
    fun cut(src: Uri, dst: File, seconds: Double, keepAudio: Boolean, timeoutSeconds: Long = 240): Boolean {
        val done = CountDownLatch(1)
        var ok = false
        val thread = HandlerThread("clipcut").also { it.start() }
        val handler = Handler(thread.looper)
        var transformer: Transformer? = null
        handler.post {
            try {
                val clip = MediaItem.ClippingConfiguration.Builder().setStartPositionMs(0).setEndPositionMs((seconds * 1000).toLong()).build()
                val item = MediaItem.Builder().setUri(src).setClippingConfiguration(clip).build()
                val edited = EditedMediaItem.Builder(item).setRemoveAudio(!keepAudio).build()
                val encoder = DefaultEncoderFactory.Builder(context).setRequestedVideoEncoderSettings(VideoEncoderSettings.Builder().setBitrate(BITRATE).build()).build()
                transformer = Transformer.Builder(context)
                    .setVideoMimeType(MimeTypes.VIDEO_H264)
                    .setEncoderFactory(encoder)
                    .addListener(object : Transformer.Listener {
                        override fun onCompleted(composition: Composition, exportResult: ExportResult) { ok = true; done.countDown() }
                        override fun onError(composition: Composition, exportResult: ExportResult, exportException: ExportException) { android.util.Log.w("ClipMedia", "transformer failed: ${exportException.errorCodeName}"); done.countDown() }
                    })
                    .build()
                transformer!!.start(edited, dst.absolutePath)
            } catch (e: Exception) { done.countDown() }
        }
        val finished = try { done.await(timeoutSeconds, TimeUnit.SECONDS) } catch (e: InterruptedException) { false }
        if (!finished) handler.post { runCatching { transformer?.cancel() } }
        handler.post { thread.quitSafely() }
        return ok && finished
    }

    private companion object { const val BITRATE = 40_000_000 }
}
