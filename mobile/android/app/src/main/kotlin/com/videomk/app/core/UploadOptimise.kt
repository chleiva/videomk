package com.videomk.app.core

import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.roundToInt
import kotlin.math.roundToLong

/*
 * R435 (docs/UPLOAD_OPTIMISE_R435.md): the phone makes a smaller COPY of a video it attaches to ONE Create before sending it, so the upload is much faster. Pure Kotlin: every rule here runs in
 * JVM tests, and [UploadOptimise.decide] is checked against the golden vectors of the server's reference (backend/tests/fixtures/upload_optimise_vectors.json, `common/upload_optimise.py`), which the
 * iOS and web clients follow too.
 *
 * The rules (owner, 3 Dec 2026): only a video made FROM local files (a Create); My media uploads are NEVER touched (the library path stays byte-identical to the original); never below what the output
 * needs (long side at most the frame's, short side never below the frame's, never upscaled); the frame rate is kept (cap 60); the audio is copied untouched; HDR / 10-bit / Dolby Vision are skipped
 * (never tone-mapped on the phone); an already efficient or small file is skipped; the original is the answer to ANY error; the person is never blocked (it runs in the background, with progress and Cancel).
 */

/** The person's choice in the Create settings: "Upload quality". Default [Optimised]. */
enum class UploadQuality(val id: String) {
    Optimised("optimised"), Original("original");

    companion object {
        const val PREFS = "upload_quality"
        const val KEY = "quality"
        fun of(id: String?): UploadQuality = entries.firstOrNull { it.id == id } ?: Optimised
    }
}

/** The numbers of the decision. [DEFAULT] is what the app ships with; the server may send its own (`capabilities.upload_optimise.tuning`), which is clamped so a bad answer can never make the copy poor. */
data class OptimiseTuning(
    val version: Int = 1,
    val bppHevc: Map<String, Double> = mapOf("720p" to 0.18, "1080p" to 0.16, "2160p" to 0.10),
    val avcFactor: Double = 1.6, val fpsCap: Int = 60, val fpsExponent: Double = 0.75, val minBytes: Long = 25L * 1024 * 1024,
    val efficientRatio: Double = 1.3, val neverBigger: Double = 0.8, val minGain: Double = 0.8,
    val defaultUplinkBps: Double = 20_000_000.0, val defaultEncodeRealtime: Double = 3.0,
    val frames: Map<String, Pair<Int, Int>> = mapOf("720p" to (720 to 1280), "1080p" to (1080 to 1920), "2160p" to (2160 to 3840)),
) {
    companion object {
        val DEFAULT = OptimiseTuning()
        /** The floors: what the app never goes below, whatever the server says (quality), and the ceilings (it must still save something). */
        private const val BPP_MIN = 0.07; private const val BPP_MAX = 0.40

        fun fromJson(o: JsonObject?): OptimiseTuning {
            o ?: return DEFAULT
            val d = DEFAULT
            fun n(k: String) = o.num(k)?.takeIf { it.isFinite() }
            val bpp = o.obj("bpp_hevc")?.let { b -> d.bppHevc.mapValues { (k, v) -> (b.num(k)?.takeIf { it.isFinite() } ?: v).coerceIn(BPP_MIN, BPP_MAX) } } ?: d.bppHevc
            return OptimiseTuning(
                version = o.int("version") ?: d.version, bppHevc = bpp,
                avcFactor = (n("avc_factor") ?: d.avcFactor).coerceIn(1.0, 3.0), fpsCap = (o.int("fps_cap") ?: d.fpsCap).coerceIn(24, 120), fpsExponent = (n("fps_exponent") ?: d.fpsExponent).coerceIn(0.3, 1.0),
                minBytes = (n("min_bytes")?.toLong() ?: d.minBytes).coerceIn(1L * 1024 * 1024, 1024L * 1024 * 1024),
                efficientRatio = (n("efficient_ratio") ?: d.efficientRatio).coerceIn(1.0, 3.0), neverBigger = (n("never_bigger") ?: d.neverBigger).coerceIn(0.3, 0.95), minGain = (n("min_gain") ?: d.minGain).coerceIn(0.3, 0.95),
                defaultUplinkBps = (n("default_uplink_bps") ?: d.defaultUplinkBps).coerceIn(1_000_000.0, 1e9), defaultEncodeRealtime = (n("default_encode_realtime") ?: d.defaultEncodeRealtime).coerceIn(0.5, 20.0),
                frames = d.frames,   // the frame sizes are the product's, never from the wire
            )
        }
    }
}

/** `capabilities.upload_optimise`. [available] false (the knob is off, an older server): no row, no optimising. */
data class UploadOptimiseCaps(val available: Boolean = false, val title: String? = null, val note: String? = null, val tuning: OptimiseTuning = OptimiseTuning.DEFAULT) {
    companion object {
        val NONE = UploadOptimiseCaps()
        fun fromJson(o: JsonObject?): UploadOptimiseCaps {
            o ?: return NONE
            return UploadOptimiseCaps(o.bool("available") == true, o.str("title")?.trim()?.takeIf { it.isNotEmpty() }, o.str("note")?.trim()?.takeIf { it.isNotEmpty() }, OptimiseTuning.fromJson(o.obj("tuning")))
        }
    }
}

/** What the phone knows about the picked video before deciding: the DISPLAYED size (rotation applied), frame rate, length, size on disk, and whether it is HDR / 10-bit / Dolby Vision. */
data class OptimiseFacts(val w: Int, val h: Int, val fps: Double, val durationS: Double, val sizeBytes: Long, val hdr: Boolean = false, val hasVideo: Boolean = true)

/** What the phone's encoders and network allow right now. */
data class OptimiseEnv(val hevc: Boolean, val avc: Boolean, val uplinkBps: Double? = null, val encodeRealtime: Double? = null, val freeBytes: Long? = null)

/** The copy to make. [profile] is "<resolution>-<codec>" (it is what the server records). */
data class OptimisePlan(val profile: String, val codec: String, val w: Int, val h: Int, val fps: Double, val bitrate: Int, val estBytes: Long, val estSeconds: Double, val origSeconds: Double, val estEncodeSeconds: Double = 0.0) {
    val mime: String get() = if (codec == "hevc") "video/hevc" else "video/avc"
    /** The share (0..90) of the whole wait that is the copy's own making: the rest is sending it. Drives one honest progress number. */
    val prepShare: Int get() = if (estSeconds <= 0) 0 else (100.0 * estEncodeSeconds / estSeconds).roundToInt().coerceIn(0, 90)
}

enum class OptimiseSkip(val id: String) { Off("off"), Hdr("hdr"), Small("small"), Unknown("unknown"), NoEncoder("no_encoder"), Efficient("efficient"), NoGain("no_gain"), Space("space"), NotVideo("not_video") }

sealed interface OptimiseDecision {
    data class Skip(val reason: OptimiseSkip) : OptimiseDecision
    data class Optimise(val plan: OptimisePlan) : OptimiseDecision
}

object UploadOptimise {
    private fun even(x: Double): Int = max(2, ((x / 2.0).roundToInt()) * 2)

    /** The copy's size: scaled by one factor (aspect kept), never up; long side at most the frame's, short side never below the frame's. */
    fun outSize(w: Int, h: Int, resolution: String, t: OptimiseTuning = OptimiseTuning.DEFAULT): Pair<Int, Int> {
        val (shortT, longT) = t.frames[resolution] ?: return w to h
        val longS = max(w, h).toDouble(); val shortS = min(w, h).toDouble()
        val scale = min(1.0, max(longT / longS, shortT / shortS))
        return if (scale >= 1.0) w to h else even(w * scale) to even(h * scale)
    }

    fun targetBitrate(w: Int, h: Int, fps: Double, resolution: String, codec: String, t: OptimiseTuning = OptimiseTuning.DEFAULT): Int {
        val f = fps.coerceIn(1.0, t.fpsCap.toDouble())
        val bpp = (t.bppHevc[resolution] ?: 0.16) * (if (codec == "avc") t.avcFactor else 1.0)
        return (bpp * w * h * 30.0 * (f / 30.0).pow(t.fpsExponent)).roundToLong().toInt()
    }

    /** The decision, step for step the same as the server's reference (`common/upload_optimise.py`). [resolution] is the output resolution the copy must serve (see [outputResolution]). */
    fun decide(facts: OptimiseFacts, resolution: String, env: OptimiseEnv, enabled: Boolean = true, t: OptimiseTuning = OptimiseTuning.DEFAULT): OptimiseDecision {
        if (!enabled) return OptimiseDecision.Skip(OptimiseSkip.Off)
        if (!facts.hasVideo) return OptimiseDecision.Skip(OptimiseSkip.NotVideo)
        if (facts.w <= 0 || facts.h <= 0 || facts.durationS <= 0 || facts.sizeBytes <= 0 || resolution !in t.frames) return OptimiseDecision.Skip(OptimiseSkip.Unknown)
        if (facts.hdr) return OptimiseDecision.Skip(OptimiseSkip.Hdr)
        if (facts.sizeBytes < t.minBytes) return OptimiseDecision.Skip(OptimiseSkip.Small)
        val codec = if (env.hevc) "hevc" else if (env.avc) "avc" else return OptimiseDecision.Skip(OptimiseSkip.NoEncoder)
        val fps = min(if (facts.fps > 0) facts.fps else 30.0, t.fpsCap.toDouble())
        val (ow, oh) = outSize(facts.w, facts.h, resolution, t)
        val srcBps = facts.sizeBytes * 8.0 / facts.durationS
        val tgt = targetBitrate(ow, oh, fps, resolution, codec, t)
        if (srcBps <= tgt * t.efficientRatio) return OptimiseDecision.Skip(OptimiseSkip.Efficient)
        val bps = min(tgt.toDouble(), (srcBps * t.neverBigger).toLong().toDouble()).toInt()
        val estBytes = (bps * facts.durationS / 8.0).toLong()
        val up = env.uplinkBps?.takeIf { it > 0 } ?: t.defaultUplinkBps
        val rt = env.encodeRealtime?.takeIf { it > 0 } ?: t.defaultEncodeRealtime
        val origS = facts.sizeBytes * 8.0 / up
        val estS = facts.durationS / rt + estBytes * 8.0 / up
        if (estS > t.minGain * origS) return OptimiseDecision.Skip(OptimiseSkip.NoGain)
        if (env.freeBytes != null && env.freeBytes < estBytes * 1.25 + 50L * 1024 * 1024) return OptimiseDecision.Skip(OptimiseSkip.Space)
        return OptimiseDecision.Optimise(OptimisePlan("$resolution-$codec", codec, ow, oh, fps, bps, estBytes, Math.round(estS * 10) / 10.0, Math.round(origS * 10) / 10.0, facts.durationS / rt))
    }

    private val ORDER = listOf("720p", "1080p", "2160p")
    fun rank(resolution: String?): Int = ORDER.indexOf(resolution)

    /**
     * The output resolution the copy must serve: the one the person has SELECTED in Create when the copy is made (default 1080p; 4K only where the server offers it and the person picked it), else the highest
     * this account can choose, else 1080p. The copy is made once, so if the person later picks a HIGHER output the app says so ([outgrown]) and "Original" is the way to a full 4K source.
     * Only a recording kept whole in a 4K video draws more than 1920 pixels of a person's video (the story path never uses more than 1920 on the long side), so this is the rare case.
     */
    fun profileResolution(selected: String?, available: List<String>): String {
        val ok = available.filter { it in ORDER }
        return selected?.takeIf { it in ok } ?: ok.maxByOrNull { ORDER.indexOf(it) } ?: "1080p"
    }

    /** The highest resolution on offer for the account (the older rule: serve it whatever is selected). */
    fun outputResolution(available: List<String>): String = profileResolution(null, available)

    /** The output now selected is higher than the profile a copy in the draft was made for: that copy is smaller than this output needs (the person is told, once). [profiles] are "<res>-<codec>" of the copies in the draft. */
    fun outgrown(selected: String?, profiles: List<String>): Boolean = rank(selected) >= 0 && profiles.any { rank(it.substringBefore('-')).let { r -> r >= 0 && r < rank(selected) } }

    /** Seconds of video the encoder handled per second of work, from one finished copy; the app keeps a moving average so the decision learns THIS phone. Null for a run too short to say. */
    fun learnRealtime(prev: Double?, videoSeconds: Double, workMillis: Long): Double? {
        if (videoSeconds < 3.0 || workMillis < 500) return null
        val x = (videoSeconds / (workMillis / 1000.0)).coerceIn(0.2, 30.0)
        return if (prev == null || prev <= 0) x else prev * 0.6 + x * 0.4
    }

    /** The one progress number of an item that is optimised and then sent: the copy's making takes [prepShare] percent of the way, sending the rest. */
    fun combinedPercent(prepShare: Int, prepPercent: Int, sentPercent: Int, preparing: Boolean): Int {
        val w = prepShare.coerceIn(0, 90)
        return if (preparing) (prepPercent.coerceIn(0, 100) * w / 100) else (w + sentPercent.coerceIn(0, 100) * (100 - w) / 100)
    }

    /** What an optimised item tells the server (the slot's `optimised` object): a support field, never read by the engine or the price. */
    fun note(meta: OptimiseMeta): JsonObject = buildJsonObject {
        put("orig_bytes", meta.origBytes); put("profile", meta.profile); put("w", meta.w); put("h", meta.h)
    }
}

/** Kept on the queue item of a video that was sent as a smaller copy: what it was, for the server's support field and for "Original" re-sends. */
data class OptimiseMeta(val origBytes: Long, val profile: String, val w: Int, val h: Int, val share: Int = 50) {
    fun toJson(): JsonObject = buildJsonObject { put("ob", origBytes); put("pf", profile); put("w", w); put("h", h); put("sh", share) }
    companion object {
        fun fromJson(o: JsonObject?): OptimiseMeta? {
            o ?: return null
            val ob = o.num("ob")?.toLong() ?: return null
            val pf = (o["pf"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return null
            return OptimiseMeta(ob, pf, o.int("w") ?: 0, o.int("h") ?: 0, o.int("sh") ?: 50)
        }
    }
}
