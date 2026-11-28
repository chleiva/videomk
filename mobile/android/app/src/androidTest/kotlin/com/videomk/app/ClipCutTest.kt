package com.videomk.app

import android.media.MediaMetadataRetriever
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.videomk.app.data.AndroidClipMedia
import com.videomk.app.data.ClipCut
import com.videomk.app.data.TransformerCut
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File

/**
 * The first-5-seconds cut on the real codecs, with the big clips of `scripts/clip-fixtures.sh` (ffmpeg-made, never committed): 4K HEVC 10-bit with HDR colour tags, 4K H.264 60 fps with
 * rotation 90 and large key frames, and a vertical 1080p. Skipped (not failed) where the fixtures were not pushed.
 */
@RunWith(AndroidJUnit4::class)
class ClipCutTest {
    private val ctx = InstrumentationRegistry.getInstrumentation().targetContext
    private val dir get() = File(ctx.getExternalFilesDir(null), "vu4k")
    private fun fixture(name: String): File { val f = File(dir, "$name.mp4"); assumeTrue("fixture $name not pushed (scripts/clip-fixtures.sh)", f.exists()); return f }
    private fun out(name: String) = File(ctx.cacheDir, "cut_$name.mp4").also { it.delete() }

    private data class Facts(val ms: Long, val w: Int, val h: Int, val rot: Int, val audio: Boolean)
    private fun facts(f: File): Facts {
        val r = MediaMetadataRetriever(); r.setDataSource(f.absolutePath)
        try {
            fun i(k: Int) = r.extractMetadata(k)?.toIntOrNull() ?: 0
            return Facts(r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toLong(), i(MediaMetadataRetriever.METADATA_KEY_VIDEO_WIDTH), i(MediaMetadataRetriever.METADATA_KEY_VIDEO_HEIGHT),
                i(MediaMetadataRetriever.METADATA_KEY_VIDEO_ROTATION), r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) == "yes")
        } finally { r.release() }
    }

    /** Width x height as shown: a re-encode may store 1920x1080 with rotation 90 for a portrait picture. */
    private fun displayed(f: Facts) = if (f.rot == 90 || f.rot == 270) f.h to f.w else f.w to f.h

    private fun check(name: String, keepAudio: Boolean, w: Int, h: Int, rot: Int) {
        val src = fixture(name); val dst = out(name)
        val before = facts(src)
        android.util.Log.i("ClipCutTest", "$name source: $before")
        assertEquals("fixture shape", w to h, before.w to before.h)
        val media = AndroidClipMedia(ctx)
        assertTrue("cut of $name failed", media.trim(src, dst, 5.0, keepAudio))
        val f = facts(dst)
        android.util.Log.i("ClipCutTest", "$name cut: $f bytes=${dst.length()}")
        assertTrue("duration ${f.ms}", f.ms in 4_500..7_200 && ClipCut.plausible(dst, 5.0))
        assertEquals("shape as displayed", displayed(before), displayed(f)); assertEquals("audio", keepAudio, f.audio)
        assertTrue("the cut (${dst.length()}) is smaller than the original (${src.length()})", dst.length() < src.length())
    }

    @Test fun hevc4k10bitKeepsPictureAndSound() = check("hevc10_4k_7s", true, 3840, 2160, 0)
    @Test fun hevc4k10bitWithoutSoundDropsIt() = check("hevc10_4k_7s", false, 3840, 2160, 0)
    @Test fun h264_4k60RotatedKeepsTheOrientation() = check("h264_4k60_rot90_7s", false, 3840, 2160, -1)
    @Test fun vertical1080p() = check("v1080_8s", true, 1080, 1920, 0)

    /** The re-encoding fallback on its own (what runs when the remux cannot): 4K in, a valid short H.264 out. */
    @Test fun transformerFallbackProducesAValidShortClip() {
        val src = fixture("v1080_8s"); val dst = out("tf")
        assertTrue(TransformerCut(ctx).cut(src, dst, 5.0, false))
        assertTrue(ClipCut.plausible(dst, 5.0))
    }
}
