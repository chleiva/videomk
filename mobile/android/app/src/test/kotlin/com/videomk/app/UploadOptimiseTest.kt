package com.videomk.app

import com.videomk.app.core.*
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer

/**
 * R435 (docs/UPLOAD_OPTIMISE_R435.md): the decision of the upload optimiser, step for step the server's reference (the golden vectors in backend/tests/fixtures/upload_optimise_vectors.json, the same file the
 * server tests pin), its invariants (never up, never below the frame's short side, aspect kept, frame rate kept, cap 60), the tuning from the server (clamped), the Mp4 header fixes on files the tests build
 * and on files ffmpeg writes. Pure JVM: no phone, no encoder.
 */
class UploadOptimiseTest {
    private fun vectors(): JsonObject {
        var d: File? = File(System.getProperty("user.dir") ?: ".").absoluteFile
        while (d != null) {
            val f = File(d, "backend/tests/fixtures/upload_optimise_vectors.json")
            if (f.exists()) return Json.parseToJsonElement(f.readText()).jsonObject
            d = d.parentFile
        }
        throw AssertionError("upload_optimise_vectors.json not found above ${System.getProperty("user.dir")}")
    }

    @Test fun `every golden vector of the server's reference gives the same decision here`() {
        val doc = vectors()
        val tuning = OptimiseTuning.fromJson(doc["tuning"]!!.jsonObject)
        assertEquals(OptimiseTuning.DEFAULT.copy(), tuning.copy(frames = OptimiseTuning.DEFAULT.frames))   // the numbers the app ships with ARE the server's
        val cases = doc["cases"]!!.jsonArray
        assertTrue(cases.size >= 20)
        for (c in cases) {
            val o = c.jsonObject; val name = o["name"]!!.jsonPrimitive.content
            val f = o["facts"]!!.jsonObject; val opt = o["options"]!!.jsonObject; val e = o["expect"]!!.jsonObject
            fun n(k: String) = f[k]?.jsonPrimitive?.content?.toDoubleOrNull()
            val facts = OptimiseFacts(n("w")?.toInt() ?: 0, n("h")?.toInt() ?: 0, n("fps") ?: 30.0, n("duration_s") ?: 0.0, n("size_bytes")?.toLong() ?: 0L, f["hdr"]?.jsonPrimitive?.content == "true", f["has_video"]?.jsonPrimitive?.content != "false")
            fun on(k: String) = opt[k]?.jsonPrimitive?.content
            val env = OptimiseEnv(hevc = on("hevc") != "false", avc = on("avc") != "false", uplinkBps = on("uplink_bps")?.toDouble(), encodeRealtime = on("encode_realtime")?.toDouble(), freeBytes = on("free_bytes")?.toLong())
            val d = UploadOptimise.decide(facts, o["resolution"]!!.jsonPrimitive.content, env, enabled = on("enabled_") != "false", t = tuning)
            if (e["action"]!!.jsonPrimitive.content == "skip") {
                assertEquals(name, e["reason"]!!.jsonPrimitive.content, (d as? OptimiseDecision.Skip)?.reason?.id)
            } else {
                val p = (d as? OptimiseDecision.Optimise)?.plan ?: throw AssertionError("$name: expected a copy, got $d")
                assertEquals(name, e["profile"]!!.jsonPrimitive.content, p.profile)
                assertEquals(name, e["w"]!!.jsonPrimitive.content.toInt(), p.w); assertEquals(name, e["h"]!!.jsonPrimitive.content.toInt(), p.h)
                assertEquals(name, e["fps"]!!.jsonPrimitive.content.toDouble(), p.fps, 0.001)
                assertEquals(name, e["bitrate"]!!.jsonPrimitive.content.toInt(), p.bitrate)
                assertEquals(name, e["est_bytes"]!!.jsonPrimitive.content.toLong(), p.estBytes)
                assertEquals(name, e["est_seconds"]!!.jsonPrimitive.content.toDouble(), p.estSeconds, 0.11)
                assertEquals(name, e["orig_seconds"]!!.jsonPrimitive.content.toDouble(), p.origSeconds, 0.11)
            }
        }
    }

    private fun facts(w: Int, h: Int, fps: Double, dur: Double, mbps: Double, hdr: Boolean = false) = OptimiseFacts(w, h, fps, dur, (mbps * 1e6 * dur / 8).toLong(), hdr)
    private val any = OptimiseEnv(hevc = true, avc = true)

    @Test fun `the owner's 85 second 4K portrait recording becomes a 1080 by 1920 HEVC copy about six times smaller`() {
        val p = (UploadOptimise.decide(facts(2160, 3840, 30.0, 85.06, 61.3), "1080p", any) as OptimiseDecision.Optimise).plan
        assertEquals(1080, p.w); assertEquals(1920, p.h); assertEquals("hevc", p.codec); assertEquals("1080p-hevc", p.profile); assertEquals(30.0, p.fps, 0.0)
        assertTrue(p.bitrate in 9_500_000..10_500_000)
        assertEquals(6.1, (85.06 * 61.3e6 / 8) / p.estBytes, 0.4)
    }

    @Test fun `the picture size never grows, keeps its aspect, never goes below the frame's short side and is even`() {
        for ((res, longT) in listOf("720p" to 1280, "1080p" to 1920, "2160p" to 3840)) {
            val shortT = mapOf("720p" to 720, "1080p" to 1080, "2160p" to 2160)[res]!!
            for ((w, h) in listOf(3840 to 2160, 2160 to 3840, 4000 to 3000, 3000 to 4000, 1920 to 1080, 1280 to 720, 640 to 480, 3440 to 1440, 1080 to 1080)) {
                val (ow, oh) = UploadOptimise.outSize(w, h, res)
                assertTrue("$res $w x $h", ow <= w && oh <= h)
                assertEquals(w.toDouble() / h, ow.toDouble() / oh, 0.01)
                assertTrue(ow % 2 == 0 && oh % 2 == 0)
                if (minOf(w, h) >= shortT) assertTrue("$res $w x $h short side kept", minOf(ow, oh) >= shortT - 2)
                if (maxOf(w, h).toDouble() / minOf(w, h) <= longT.toDouble() / shortT + 1e-6 && minOf(w, h) >= shortT) assertTrue(maxOf(ow, oh) <= longT + 2)
            }
        }
    }

    @Test fun `frame rate is kept and capped at 60, and HDR, small, efficient and unsupported files are skipped with their reason`() {
        assertEquals(60.0, ((UploadOptimise.decide(facts(3840, 2160, 120.0, 20.0, 90.0), "1080p", any) as OptimiseDecision.Optimise).plan.fps), 0.0)
        assertEquals(24.0, ((UploadOptimise.decide(facts(3840, 2160, 24.0, 20.0, 60.0), "1080p", any) as OptimiseDecision.Optimise).plan.fps), 0.0)
        fun skip(f: OptimiseFacts, env: OptimiseEnv = any, on: Boolean = true) = (UploadOptimise.decide(f, "1080p", env, on) as OptimiseDecision.Skip).reason
        assertEquals(OptimiseSkip.Hdr, skip(facts(3840, 2160, 30.0, 30.0, 80.0, hdr = true)))
        assertEquals(OptimiseSkip.Small, skip(facts(1920, 1080, 30.0, 4.0, 12.0)))
        assertEquals(OptimiseSkip.Efficient, skip(facts(1920, 1080, 30.0, 60.0, 12.0)))
        assertEquals(OptimiseSkip.Off, skip(facts(3840, 2160, 30.0, 30.0, 60.0), on = false))
        assertEquals(OptimiseSkip.NoEncoder, skip(facts(3840, 2160, 30.0, 30.0, 60.0), OptimiseEnv(hevc = false, avc = false)))
        assertEquals(OptimiseSkip.Unknown, skip(OptimiseFacts(0, 0, 30.0, 0.0, 0L)))
        assertEquals(OptimiseSkip.NoGain, skip(facts(3840, 2160, 30.0, 85.0, 61.0), OptimiseEnv(true, true, uplinkBps = 500e6)))
        assertEquals(OptimiseSkip.NoGain, skip(facts(3840, 2160, 30.0, 85.0, 61.0), OptimiseEnv(true, true, encodeRealtime = 0.4)))
        assertEquals(OptimiseSkip.Space, skip(facts(3840, 2160, 30.0, 85.0, 61.0), OptimiseEnv(true, true, freeBytes = 10L * 1024 * 1024)))
        assertEquals("a phone with only H.264 gets H.264 at 1.6x", "1080p-avc", ((UploadOptimise.decide(facts(3840, 2160, 30.0, 30.0, 60.0), "1080p", OptimiseEnv(hevc = false, avc = true)) as OptimiseDecision.Optimise).plan.profile))
    }

    @Test fun `the copy is never bigger than 80 percent of the source's own bitrate`() {
        for (mbps in listOf(14.0, 16.0, 20.0, 40.0, 60.0, 100.0)) {
            val d = UploadOptimise.decide(facts(3840, 2160, 30.0, 60.0, mbps), "1080p", any)
            if (d is OptimiseDecision.Optimise) assertTrue("$mbps", d.plan.bitrate <= mbps * 1e6 * 0.8 + 1)
        }
    }

    @Test fun `the output resolution to serve is the highest one this account can choose, 1080p when unknown`() {
        assertEquals("1080p", UploadOptimise.outputResolution(listOf("720p", "1080p")))
        assertEquals("2160p", UploadOptimise.outputResolution(listOf("1080p", "2160p", "720p")))
        assertEquals("1080p", UploadOptimise.outputResolution(emptyList()))
        assertEquals("720p", UploadOptimise.outputResolution(listOf("720p")))
    }

    @Test fun `the copy serves the output selected now, else the highest on offer, and a later higher pick is noticed`() {
        val offered = listOf("720p", "1080p", "2160p")
        assertEquals("1080p", UploadOptimise.profileResolution("1080p", offered))     // 4K is offered but not picked: the 6x copy
        assertEquals("2160p", UploadOptimise.profileResolution("2160p", offered))
        assertEquals("720p", UploadOptimise.profileResolution("720p", offered))
        assertEquals("1080p", UploadOptimise.profileResolution("2160p", listOf("720p", "1080p")))   // not offered: the highest on offer
        assertEquals("1080p", UploadOptimise.profileResolution(null, listOf("720p", "1080p"))); assertEquals("1080p", UploadOptimise.profileResolution(null, emptyList()))
        assertTrue(UploadOptimise.outgrown("2160p", listOf("1080p-hevc"))); assertTrue(UploadOptimise.outgrown("1080p", listOf("720p-avc", "1080p-hevc")))
        assertFalse(UploadOptimise.outgrown("1080p", listOf("1080p-hevc"))); assertFalse(UploadOptimise.outgrown("720p", listOf("1080p-hevc"))); assertFalse(UploadOptimise.outgrown("2160p", emptyList()))
        assertFalse(UploadOptimise.outgrown(null, listOf("720p-hevc")))
    }

    // ---- the tuning from the server is clamped (a bad answer can never make the copy poor), the caps

    @Test fun `tuning from the server is clamped and the frame sizes never come from the wire`() {
        val t = OptimiseTuning.fromJson(Json.parseToJsonElement("""{"version":2,"bpp_hevc":{"720p":0.001,"1080p":9,"2160p":0.1},"avc_factor":9,"fps_cap":500,"min_bytes":1,"min_gain":0.99,"frames":{"1080p":{"short":10,"long":10}}}""").jsonObject)
        assertEquals(0.07, t.bppHevc["720p"]!!, 0.0); assertEquals(0.40, t.bppHevc["1080p"]!!, 0.0); assertEquals(3.0, t.avcFactor, 0.0); assertEquals(120, t.fpsCap)
        assertEquals(1L * 1024 * 1024, t.minBytes); assertEquals(0.95, t.minGain, 0.0); assertEquals(2, t.version)
        assertEquals(1080 to 1920, t.frames["1080p"])
        assertEquals(OptimiseTuning.DEFAULT, OptimiseTuning.fromJson(null))
    }

    @Test fun `the capabilities say available only when the server does, and an older server says nothing`() {
        assertFalse(UploadOptimiseCaps.fromJson(null).available)
        assertFalse(UploadOptimiseCaps.fromJson(Json.parseToJsonElement("""{"available":"yes"}""").jsonObject).available)
        val c = UploadOptimiseCaps.fromJson(Json.parseToJsonElement("""{"available":true,"title":"Upload quality","note":"x","tuning":{"version":1}}""").jsonObject)
        assertTrue(c.available); assertEquals("Upload quality", c.title)
        val caps = Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}],"upload_optimise":{"available":true}}""").jsonObject)
        assertTrue(caps.uploadOptimise.available)
        assertFalse(Capabilities.fromJson(Json.parseToJsonElement("""{"aspects":[{"id":"16:9","ready":true}],"resolutions":[{"id":"1080p"}]}""").jsonObject).uploadOptimise.available)
    }

    @Test fun `the person's choice defaults to Optimised and an unknown value is Optimised`() {
        assertEquals(UploadQuality.Optimised, UploadQuality.of(null)); assertEquals(UploadQuality.Optimised, UploadQuality.of("nonsense"))
        assertEquals(UploadQuality.Original, UploadQuality.of("original"))
    }

    @Test fun `this phone's encode speed is learned from a finished copy, short runs say nothing, and the average moves slowly`() {
        assertNull(UploadOptimise.learnRealtime(null, 2.0, 5000)); assertNull(UploadOptimise.learnRealtime(null, 60.0, 100))
        assertEquals(3.0, UploadOptimise.learnRealtime(null, 60.0, 20_000)!!, 1e-9)
        assertEquals(3.0 * 0.6 + 1.0 * 0.4, UploadOptimise.learnRealtime(3.0, 60.0, 60_000)!!, 1e-9)
    }

    @Test fun `one honest progress number runs from the copy's share to 100`() {
        assertEquals(0, UploadOptimise.combinedPercent(40, 0, 0, true)); assertEquals(40, UploadOptimise.combinedPercent(40, 100, 0, true))
        assertEquals(20, UploadOptimise.combinedPercent(40, 50, 0, true))
        assertEquals(40, UploadOptimise.combinedPercent(40, 100, 0, false)); assertEquals(70, UploadOptimise.combinedPercent(40, 100, 50, false)); assertEquals(100, UploadOptimise.combinedPercent(40, 100, 100, false))
        assertTrue("never above 90 for the copy", UploadOptimise.combinedPercent(99, 100, 0, true) <= 90)
    }

    @Test fun `the give-up rule stops a copy that can no longer pay, never early and never for a fast one`() {
        val plan = OptimisePlan("1080p-hevc", "hevc", 1080, 1920, 30.0, 10_000_000, 106_000_000, 70.0, 260.0, 28.0)
        assertFalse("too early to judge", OptimiseGuard.tooSlow(10_000, 1, plan))
        assertFalse("on pace", OptimiseGuard.tooSlow(20_000, 70, plan))             // 28 s total
        assertTrue("0 percent after a minute", OptimiseGuard.tooSlow(60_000, 0, plan))
        assertTrue("0.3x real time: 280 s of making + 42 s of sending is more than sending the original", OptimiseGuard.tooSlow(30_000, 10, plan))
    }

    // ---- the MP4 header: creation time, location, rotation (a file built here and one ffmpeg wrote)

    private fun box(type: String, vararg body: ByteArray): ByteArray {
        val b = ByteArrayOutputStream(); for (x in body) b.write(x)
        val bytes = b.toByteArray()
        return ByteBuffer.allocate(8 + bytes.size).putInt(8 + bytes.size).put(type.toByteArray(Charsets.ISO_8859_1)).put(bytes).array()
    }
    private fun u32(v: Long) = ByteBuffer.allocate(4).putInt(v.toInt()).array()
    private fun zeros(n: Int) = ByteArray(n)

    private fun mvhd(created: Long) = box("mvhd", byteArrayOf(0, 0, 0, 0), u32(created), u32(created), u32(1000), u32(5000), zeros(80))
    private fun tkhd(created: Long, a: Int, b: Int, w: Int, h: Int) = box("tkhd", byteArrayOf(0, 0, 0, 3), u32(created), u32(created), u32(1), u32(0), u32(5000), zeros(8), zeros(2), zeros(2), zeros(2), zeros(2),
        u32(a.toLong()), u32(b.toLong()), u32(0), u32(0), u32(0x10000), u32(0), u32(0), u32(0), u32(0x40000000), u32(w.toLong() shl 16), u32(h.toLong() shl 16))
    private fun mdhd(created: Long) = box("mdhd", byteArrayOf(0, 0, 0, 0), u32(created), u32(created), u32(30000), u32(150000), zeros(4))
    private fun mp4(created: Long, rotation: Int, withXyz: Boolean, nested: Boolean = false): ByteArray {
        val (a, b) = when (rotation) { 90 -> 0 to 0x10000; 180 -> -0x10000 to 0; 270 -> 0 to -0x10000; else -> 0x10000 to 0 }
        val trak = box("trak", tkhd(created, a, b, 1920, 1080), box("mdia", mdhd(created)))
        val parts = ArrayList<ByteArray>(); parts += mvhd(created); parts += trak
        val xyz = box("\u00A9xyz", byteArrayOf(0, 12, 0x15, 0xC7.toByte()), "+41.9028+012.4964/".toByteArray())
        if (withXyz && !nested) parts += box("udta", xyz)                                             // a phone's camera: udta/©xyz
        if (withXyz && nested) parts += box("udta", box("meta", byteArrayOf(0, 0, 0, 0), box("ilst", xyz)))   // ffmpeg and iTunes: udta/meta/ilst/©xyz (meta is a full box in an MP4)
        val moov = box("moov", *parts.toTypedArray())
        return box("ftyp", "isom".toByteArray(), zeros(4), "isomavc1".toByteArray()) + box("mdat", ByteArray(100)) + moov   // moov AT THE END, like a phone's file
    }

    private val t2026 = 1_795_000_000L   // an instant in 2026 (unix seconds)

    private fun tmp(bytes: ByteArray): File = File.createTempFile("mp4h", ".mp4").also { it.writeBytes(bytes); it.deleteOnExit() }

    @Test fun `the header says the creation time, the rotation, the location and the stored size`() {
        val f = tmp(mp4(t2026 + Mp4Header.EPOCH_DELTA, 90, true))
        val i = Mp4Header.read(f)!!
        assertEquals(t2026, i.creationUnix); assertEquals(90, i.rotation); assertTrue(i.hasLocation); assertEquals(1920, i.width); assertEquals(1080, i.height)
        assertEquals("displayed size has the rotation applied", 1080, i.displayWidth); assertEquals(1920, i.displayHeight)
        assertNull("not an MP4", Mp4Header.read(tmp(ByteArray(50))))
        assertNull("an unset time is null, never 1904", Mp4Header.read(tmp(mp4(0, 0, false)))!!.creationUnix)
    }

    @Test fun `patching writes the ORIGINAL's creation time in the movie, track and media headers and touches nothing else`() {
        val bytes = mp4(System.currentTimeMillis() / 1000 + Mp4Header.EPOCH_DELTA, 270, true)   // what a copy says: made now
        val f = tmp(bytes)
        assertTrue(Mp4Header.patchCreation(f, t2026))
        val after = f.readBytes()
        val i = Mp4Header.read(f)!!
        assertEquals(t2026, i.creationUnix); assertEquals(t2026, i.modificationUnix); assertEquals("the rotation is untouched", 270, i.rotation); assertEquals(1920, i.width)
        assertEquals("the size is untouched", bytes.size, after.size)
        val changed = after.indices.count { after[it] != bytes[it] }
        assertTrue("only the 3 headers' time fields (about 8 bytes each) changed: $changed", changed in 1..24)
    }

    @Test fun `a copy of a video with no creation time gets none, never now`() {
        val f = tmp(mp4(System.currentTimeMillis() / 1000 + Mp4Header.EPOCH_DELTA, 0, false))
        assertTrue(Mp4Header.patchCreation(f, null))
        assertNull(Mp4Header.read(f)!!.creationUnix)
    }

    @Test fun `the location atom is turned into free space, the layout and every offset stay the same, and a file without one is left alone`() {
        val bytes = mp4(t2026 + Mp4Header.EPOCH_DELTA, 0, true)
        val f = tmp(bytes)
        assertTrue(Mp4Header.read(f)!!.hasLocation)
        assertEquals(1, Mp4Header.stripLocation(f))
        assertFalse(Mp4Header.read(f)!!.hasLocation); assertEquals(bytes.size, f.length().toInt())
        assertFalse("no coordinates anywhere in the file any more is not claimed (the atom is free space), but the atom is gone", String(f.readBytes(), Charsets.ISO_8859_1).contains("©xyz"))
        assertEquals(0, Mp4Header.stripLocation(f)); assertEquals(0, Mp4Header.stripLocation(tmp(ByteArray(40))))
    }

    @Test fun `a location tucked in udta meta ilst, where ffmpeg and iTunes keep tags, is found and turned into free space too`() {
        val bytes = mp4(t2026 + Mp4Header.EPOCH_DELTA, 0, withXyz = true, nested = true)
        val f = tmp(bytes)
        assertTrue(Mp4Header.read(f)!!.hasLocation)
        assertEquals(1, Mp4Header.stripLocation(f))
        assertFalse(Mp4Header.read(f)!!.hasLocation); assertEquals(bytes.size, f.length().toInt()); assertEquals(t2026, Mp4Header.read(f)!!.creationUnix)
    }

    @Test fun `the retriever's date is read as UTC seconds and anything else is null`() {
        assertEquals(1_795_000_000L, Mp4Header.parseRetrieverDate("20261118T110640.000Z")?.let { it })
        assertNull(Mp4Header.parseRetrieverDate(null)); assertNull(Mp4Header.parseRetrieverDate("")); assertNull(Mp4Header.parseRetrieverDate("yesterday")); assertNull(Mp4Header.parseRetrieverDate("19040101T000000.000Z"))
    }

    private fun ffmpeg(): Boolean = try { ProcessBuilder("ffmpeg", "-version").redirectErrorStream(true).start().also { it.inputStream.readBytes() }.waitFor() == 0 } catch (e: Exception) { false }

    @Test fun `on files ffmpeg wrote, the header reads the real creation time, rotation and location and the fixes keep the file playable`() {
        assumeTrue("needs ffmpeg", ffmpeg())
        val f = File.createTempFile("ffh", ".mp4").also { it.deleteOnExit() }
        val p = ProcessBuilder("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x240:rate=15:duration=2", "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "libx264", "-c:a", "aac", "-shortest",
            "-metadata", "creation_time=2026-11-18T11:06:40Z", "-metadata", "location=+41.9028+012.4964/", f.absolutePath).redirectErrorStream(true).start()
        p.inputStream.readBytes(); assumeTrue(p.waitFor() == 0)
        val i = Mp4Header.read(f)!!
        assertEquals(1_795_000_000L, i.creationUnix); assertTrue("ffmpeg writes the location atom", i.hasLocation)
        assertTrue(Mp4Header.patchCreation(f, 1_700_000_000L)); Mp4Header.stripLocation(f)
        val j = Mp4Header.read(f)!!
        assertEquals(1_700_000_000L, j.creationUnix); assertFalse(j.hasLocation); assertEquals(i.width, j.width); assertEquals(i.rotation, j.rotation)
        val q = ProcessBuilder("ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags=creation_time", "-of", "default=nw=1", f.absolutePath).redirectErrorStream(true).start()
        val out = String(q.inputStream.readBytes()); q.waitFor()
        assertTrue(out, out.contains("creation_time=2023-11-14") && out.contains("duration=2."))   // ffprobe agrees, and the file still decodes
    }
}
