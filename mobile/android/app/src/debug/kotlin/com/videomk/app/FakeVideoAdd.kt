package com.videomk.app

import com.videomk.app.core.*
import java.io.ByteArrayInputStream

/** Debug only: a made-up clip pipeline (no codec, no server) that takes its time, so uploading and preparing tiles can be photographed. */
object FakeVideoAdd {
    private val poster: ByteArray by lazy {
        val bmp = android.graphics.Bitmap.createBitmap(96, 96, android.graphics.Bitmap.Config.ARGB_8888)
        android.graphics.Canvas(bmp).drawColor(android.graphics.Color.rgb(70, 120, 170))
        java.io.ByteArrayOutputStream().also { bmp.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray()
    }

    fun from(context: android.content.Context): VideoAddFakes? {
        val f = java.io.File(context.filesDir, "fake_add_videos").takeIf { it.exists() } ?: return null
        val spec = runCatching { f.readText().trim() }.getOrDefault("2")
        val n = spec.substringBefore(':').toIntOrNull() ?: 2
        val mode = spec.substringAfter(':', "ok")
        val caps = VideoUploadCaps(true, true, false, 10, 10, 6, 150L * 1024 * 1024, 5, listOf("video/mp4"), "https://fake.invalid/", null)
        val media = object : ClipMedia {
            override fun probe(pick: VideoPick) = ClipProbe(3_000, mode == "sound" && pick.name?.startsWith("snd") == true, 1920, 1080, poster)
            override fun trim(src: java.io.File, dst: java.io.File, seconds: Double, keepAudio: Boolean) = false
            override fun thumbnail(file: java.io.File) = poster
        }
        var polls = 0
        val api = object : ClipApi {
            override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?) = ClipSlotAnswer.Slot("clip${System.nanoTime()}", "https://fake.invalid/up", emptyMap(), 8)
            override suspend fun analyse(id: String) = ClipInfo(id, "analysing", false, 3.0, 3.0, false, false, false, null, 1920, 1080, null, null)
            override suspend fun status(id: String): ClipInfo {
                polls++
                if (mode == "fail" && polls > 1) return ClipInfo(id, "failed", false, null, null, false, false, false, null, null, null, "check_failed", null)
                return ClipInfo(id, if (polls > 2) "ready" else "analysing", false, 3.0, 3.0, false, false, false, null, 1920, 1080, null, null)
            }
            override suspend fun delete(id: String) {}
        }
        val up = ClipUploader { _, _, _, file, progress ->
            val total = file.length().coerceAtLeast(1)
            for (i in 1..10) { kotlinx.coroutines.delay(450); progress(total * i / 10, total) }
        }
        val picks = (1..n).map { i -> VideoPick(if (i % 2 == 0) "snd$i.mp4" else "clip$i.mp4", "video/mp4", 4096, null) { ByteArrayInputStream(ByteArray(4096) { 1 }) } }
        return VideoAddFakes(api, up, media, caps, picks)
    }
}
