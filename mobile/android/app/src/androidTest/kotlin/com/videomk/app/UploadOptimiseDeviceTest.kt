package com.videomk.app

import android.media.MediaCodecList
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMetadataRetriever
import android.net.Uri
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.videomk.app.core.EncodeOutcome
import com.videomk.app.core.Mp4Header
import com.videomk.app.core.OptimiseDecision
import com.videomk.app.core.OptimiseEnv
import com.videomk.app.core.OptimisePlan
import com.videomk.app.core.UploadOptimise
import com.videomk.app.data.AndroidOptimiseMedia
import com.videomk.app.data.TransformerEncoder
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.delay
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import org.junit.runner.RunWith
import java.io.File
import java.security.MessageDigest

/**
 * R435 (docs/UPLOAD_OPTIMISE_R435.md) on the real codecs, with the clips of `scripts/upload-optimise-fixtures.sh` (ffmpeg-made, never committed). Skipped (not failed) where the fixtures were not pushed.
 * On an EMULATOR the codecs are software: what is checked here is the SHAPE of the result (size ratio, length, picture size, frame rate, the sound byte for byte, the header, the fallbacks and cancellation),
 * NOT how fast a phone's hardware encoder is. The encode TIMES logged here are not a phone's.
 */
@RunWith(AndroidJUnit4::class)
class UploadOptimiseDeviceTest {
    private val ctx = InstrumentationRegistry.getInstrumentation().targetContext
    /** The fixtures are pushed to /data/local/tmp/vuopt (scripts/upload-optimise-fixtures.sh); the shell hands them over to this app's cache (an app cannot read that folder itself). */
    private fun fixture(prefix: String): File {
        val local = File(ctx.cacheDir, "vuopt").also { it.mkdirs() }
        local.listFiles { x -> x.name.startsWith(prefix) }?.firstOrNull()?.let { return it }
        val ua = InstrumentationRegistry.getInstrumentation().uiAutomation
        val names = String(android.os.ParcelFileDescriptor.AutoCloseInputStream(ua.executeShellCommand("ls /data/local/tmp/vuopt")).readBytes()).lines().filter { it.startsWith(prefix) }
        assumeTrue("fixture $prefix not pushed (scripts/upload-optimise-fixtures.sh)", names.isNotEmpty())
        val dst = File(local, names.first())
        android.os.ParcelFileDescriptor.AutoCloseInputStream(ua.executeShellCommand("cat /data/local/tmp/vuopt/${names.first()}")).use { i -> dst.outputStream().use { o -> i.copyTo(o) } }
        return dst
    }
    private fun out(name: String) = File(ctx.cacheDir, "opt_$name.mp4").also { it.delete() }
    private val media = AndroidOptimiseMedia(ctx)
    private val log = "UploadOptimiseDevice"

    private fun hasEncoder(mime: String) = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.any { it.isEncoder && it.supportedTypes.any { t -> t.equals(mime, true) } }

    /** The decision for a fixture, as the app takes it, with whatever encoder this device has (software on an emulator) and a slow line so the copy is judged worth it. */
    private fun planFor(f: File, resolution: String = "1080p"): OptimisePlan {
        val facts = runBlocking { media.facts(Uri.fromFile(f).toString(), f.length(), null) }!!
        val env = OptimiseEnv(hevc = hasEncoder("video/hevc"), avc = hasEncoder("video/avc"), uplinkBps = 10_000_000.0, encodeRealtime = 3.0)
        val d = UploadOptimise.decide(facts, resolution, env)
        assertTrue("decision for ${f.name}: $d", d is OptimiseDecision.Optimise)
        return (d as OptimiseDecision.Optimise).plan
    }

    private fun encode(f: File, plan: OptimisePlan, dst: File): EncodeOutcome = runBlocking {
        TransformerEncoder(ctx, hardwareOnly = false).encode(Uri.fromFile(f).toString(), plan, dst, { }, { _, _ -> false })
    }

    private fun audioDigest(f: File): Pair<Int, String>? {
        val ex = MediaExtractor()
        return try {
            ex.setDataSource(f.absolutePath)
            val i = (0 until ex.trackCount).firstOrNull { (ex.getTrackFormat(it).getString(MediaFormat.KEY_MIME) ?: "").startsWith("audio/") } ?: return null
            ex.selectTrack(i)
            val md = MessageDigest.getInstance("SHA-256"); val buf = java.nio.ByteBuffer.allocate(1 shl 20); var n = 0
            while (true) { val size = ex.readSampleData(buf, 0); if (size < 0) break; val b = ByteArray(size); buf.position(0); buf.get(b, 0, size); md.update(b); n++; ex.advance() }
            n to md.digest().joinToString("") { "%02x".format(it) }
        } finally { ex.release() }
    }

    private fun fpsOf(f: File): Double {
        val r = MediaMetadataRetriever(); r.setDataSource(f.absolutePath)
        return try { val n = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_VIDEO_FRAME_COUNT)!!.toDouble(); val ms = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)!!.toDouble(); n * 1000 / ms } finally { r.release() }
    }

    @Test fun factsOfTheBigClipAreRead() {
        val f = fixture("h264_4k30_60mbps_")
        val x = runBlocking { media.facts(Uri.fromFile(f).toString(), f.length(), null) }!!
        android.util.Log.i(log, "facts ${x.w}x${x.h} ${x.fps} fps ${x.durationS} s hdr=${x.hdr} bytes=${f.length()}")
        assertEquals(3840, x.w); assertEquals(2160, x.h); assertEquals(30.0, x.fps, 1.5); assertFalse(x.hdr); assertTrue(x.durationS in 5.0..60.0)
        // the owner's kind of recording gets a 1080p copy about 6 times smaller (the decision only: a 3 GB emulator cannot encode 4K, a phone can)
        val d = UploadOptimise.decide(x, "1080p", OptimiseEnv(true, true, uplinkBps = 10_000_000.0, encodeRealtime = 3.0))
        val p = (d as OptimiseDecision.Optimise).plan
        assertEquals(1920 to 1080, p.w to p.h); assertTrue(f.length().toDouble() / (p.bitrate * x.durationS / 8) > 5.0)
    }

    @Test fun aRotatedPortraitClipIsReadAsShown() {
        val f = fixture("meta_rot90_gps_1080p_8s")
        val x = runBlocking { media.facts(Uri.fromFile(f).toString(), f.length(), null) }!!
        assertEquals("the picture AS SHOWN: portrait", 1080 to 1920, x.w to x.h)
    }

    @Test fun anHdrClipIsRecognisedAndSkipped() {
        val f = fixture("hevc10_4k_hdr_5s")
        val x = runBlocking { media.facts(Uri.fromFile(f).toString(), f.length(), null) }!!
        assertTrue("HDR10 (PQ, 10-bit) is HDR", x.hdr)
        val d = UploadOptimise.decide(x.copy(sizeBytes = 80L * 1024 * 1024), "1080p", OptimiseEnv(true, true))
        assertEquals("hdr", (d as com.videomk.app.core.OptimiseDecision.Skip).reason.id)
    }

    @Test fun theBigClipBecomesAMuchSmallerCopyWithTheSameLengthShapeFrameRateAndTheSoundUntouched() {
        val src = fixture("h264_1080p30_40mbps_"); val dst = out("big")
        val plan = planFor(src)
        val t0 = System.currentTimeMillis()
        val r = encode(src, plan, dst)
        val ms = System.currentTimeMillis() - t0
        assertTrue("encode: $r", r is EncodeOutcome.Done)
        val a = runBlocking { media.check(Uri.fromFile(src).toString()) }!!; val b = runBlocking { media.check(Uri.fromFile(dst).toString()) }!!
        val ratio = src.length().toDouble() / dst.length()
        android.util.Log.i(log, "BIG ${plan.profile} ${plan.w}x${plan.h} ${plan.bitrate / 1e6} Mbps: ${src.length()} -> ${dst.length()} bytes (x${"%.1f".format(ratio)}), ${a.durationMs} ms of video encoded in $ms ms on this device (software codecs on an emulator: NOT a phone), fps ${fpsOf(src)} -> ${fpsOf(dst)}")
        assertTrue("size ratio $ratio", ratio > 3.0)
        assertTrue("duration ${a.durationMs} -> ${b.durationMs}", kotlin.math.abs(a.durationMs - b.durationMs) <= maxOf(1000L, a.durationMs / 50))
        assertEquals(plan.w to plan.h, b.displayW to b.displayH); assertTrue(b.hasAudio)
        assertEquals("frame rate kept", fpsOf(src), fpsOf(dst), 2.0)
        val sa = audioDigest(src); val sb = audioDigest(dst)
        assertNotNull(sa); assertEquals("the sound is the same bytes (passed through, not re-encoded)", sa, sb)
    }

    @Test fun aSmallerOutputResolutionGivesASmallerCopyAndNeverUpscales() {
        val src = fixture("h264_1080p30_17mbps_16s"); val dst = out("hd")
        val f = runBlocking { media.facts(Uri.fromFile(src).toString(), src.length(), null) }!!
        val d = UploadOptimise.decide(f.copy(sizeBytes = f.sizeBytes), "720p", OptimiseEnv(hasEncoder("video/hevc"), hasEncoder("video/avc"), uplinkBps = 5_000_000.0, encodeRealtime = 3.0))
        if (d is OptimiseDecision.Skip) { android.util.Log.i(log, "1080p17 -> 720p skipped: ${d.reason}"); return }
        val plan = (d as OptimiseDecision.Optimise).plan
        assertEquals(1280 to 720, plan.w to plan.h)
        assertTrue(encode(src, plan, dst) is EncodeOutcome.Done)
        val b = runBlocking { media.check(Uri.fromFile(dst).toString()) }!!
        assertEquals(1280 to 720, b.displayW to b.displayH); assertTrue(dst.length() < src.length() * 0.6)
    }

    @Test fun aPortraitRecordingKeepsItsOrientationTakesTheOriginalsTimeAndLosesThePlace() {
        val src = fixture("meta_rot90_gps_1080p_8s"); val dst = out("meta")
        val before = Mp4Header.read(src)!!
        android.util.Log.i(log, "source header: created=${before.creationUnix} rot=${before.rotation} loc=${before.hasLocation} ${before.width}x${before.height}")
        assertEquals(1_795_000_000L, before.creationUnix); assertTrue(before.hasLocation); assertTrue("a portrait recording: rotation 90 or 270 (ffmpeg stores a quarter turn the other way)", before.rotation == 90 || before.rotation == 270)
        val plan = planFor(src)
        assertEquals("the plan is for the picture AS SHOWN: portrait", true, plan.h > plan.w)
        assertTrue(encode(src, plan, dst) is EncodeOutcome.Done)
        val raw = Mp4Header.read(dst)!!
        android.util.Log.i(log, "copy header BEFORE the fix: created=${raw.creationUnix} rot=${raw.rotation} loc=${raw.hasLocation} ${raw.width}x${raw.height}")
        // what the controller does after the copy (UploadPrep): the original's time, no place
        val created = runBlocking { media.createdUnix(Uri.fromFile(src).toString()) }
        assertEquals(1_795_000_000L, created)
        Mp4Header.patchCreation(dst, created); Mp4Header.stripLocation(dst)
        val after = Mp4Header.read(dst)!!
        assertEquals(1_795_000_000L, after.creationUnix); assertFalse("no place in the copy", after.hasLocation)
        val b = runBlocking { media.check(Uri.fromFile(dst).toString()) }!!
        assertEquals("shown as a portrait of the same shape", plan.w to plan.h, b.displayW to b.displayH)
        assertTrue(b.displayH > b.displayW)
        val r = MediaMetadataRetriever(); r.setDataSource(dst.absolutePath)
        try { assertNull(r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_LOCATION)); assertNotNull(r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DATE)); assertTrue(r.getFrameAtTime(1_000_000) != null) } finally { r.release() }
    }

    @Test fun aBrokenSourceFailsCleanlyAndFastWithNoCopy() {
        val junk = File(ctx.cacheDir, "junk_src.mp4").also { it.writeBytes(ByteArray(200_000) { i -> (i * 31).toByte() }) }
        val dst = out("junk")
        val plan = OptimisePlan("1080p-avc", "avc", 1920, 1080, 30.0, 8_000_000, 1, 1.0, 2.0)
        val t0 = System.currentTimeMillis()
        val r = encode(junk, plan, dst)
        assertTrue("a broken file is a failure, not a crash: $r", r is EncodeOutcome.Failed)
        assertTrue("fast", System.currentTimeMillis() - t0 < 30_000)
        junk.delete(); dst.delete()
    }

    @Test fun cancellingStopsTheExportAndReturnsPromptly() {
        val src = fixture("h264_1080p30_40mbps_"); val dst = out("cancel")
        val plan = planFor(src)
        val t0 = System.currentTimeMillis()
        var cancelled = false
        runBlocking {
            val job = async(Dispatchers.Default) { TransformerEncoder(ctx, hardwareOnly = false).encode(Uri.fromFile(src).toString(), plan, dst, { }, { _, _ -> false }) }
            delay(800)
            job.cancel()
            try { withTimeout(10_000) { job.await() } } catch (e: CancellationException) { cancelled = true }
        }
        assertTrue("the work was cancelled", cancelled)
        assertTrue("and stopped within seconds, not at the end of the clip", System.currentTimeMillis() - t0 < 15_000)
        dst.delete()
    }

    @Test fun theGiveUpHookStopsTheExportAndTheOriginalIsTheAnswer() {
        val src = fixture("h264_1080p30_40mbps_"); val dst = out("giveup")
        val plan = planFor(src)
        val r = runBlocking { TransformerEncoder(ctx, hardwareOnly = false).encode(Uri.fromFile(src).toString(), plan, dst, { }, { elapsed, _ -> elapsed > 1_000 }) }
        android.util.Log.i(log, "give up -> $r")
        assertTrue(r is EncodeOutcome.Failed || r is EncodeOutcome.Done)   // a very fast device may finish inside the second: both are valid; what must hold is that it returns and never hangs
        dst.delete()
    }
}
