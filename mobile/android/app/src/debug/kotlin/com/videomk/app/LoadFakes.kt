package com.videomk.app

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.Shader
import android.util.Base64
import com.videomk.app.core.*
import kotlinx.coroutines.delay
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong

/**
 * R284 (debug only): the fake backend of the upload load scenario (scripts/upload-load.sh, docs/ANDROID_UPLOAD_PERFORMANCE_2026-11-30.md). NO real server: slots, uploads, the finish call and the
 * status polls answer after realistic delays; the uploader READS the real bytes of the phone's files (so reading, hashing and the progress callbacks cost what they cost) and accepts them at a
 * throttled rate. Config: `files/fake_load`, one `key=value` per line:
 *   rate_mbps=5            total upload speed in megabytes per second, shared by every stream (default 5 = 40 Mbit/s)
 *   latency_ms=250         what one API call takes (a little jitter is added)
 *   dup_every=16           1 in N answers is `duplicate` (by the file's hash; default 16)
 *   refuse_every=37        1 in N slots is refused alone (`unsupported_type`; default 37)
 *   fail_upload_every=53   1 in N uploads fails in the middle (the bytes "did not get there"; default 53)
 *   plan_full_after=-1     after N slots every answer is `library_videos_full` (-1: never)
 *   paused_after=-1        after N slots every answer is `video_upload_paused` (-1: never)
 *   process_ms=6000        how long the server "works" on a video after the last byte (plus up to 6 s of spread)
 */
class LoadConfig(text: String) {
    private val kv = text.lines().mapNotNull { l -> l.split("=", limit = 2).takeIf { it.size == 2 }?.let { it[0].trim() to it[1].trim() } }.toMap()
    private fun int(k: String, d: Int) = kv[k]?.toIntOrNull() ?: d
    val rateMbps = kv["rate_mbps"]?.toDoubleOrNull() ?: 5.0
    val latencyMs = int("latency_ms", 250)
    val dupEvery = int("dup_every", 16)
    val refuseEvery = int("refuse_every", 37)
    val failUploadEvery = int("fail_upload_every", 53)
    val planFullAfter = int("plan_full_after", -1)
    val pausedAfter = int("paused_after", -1)
    val processMs = int("process_ms", 6000)
    companion object { fun read(f: File) = LoadConfig(runCatching { f.readText() }.getOrDefault("")) }
}

private fun thumbs(): List<String> = List(16) { i ->
    val bmp = Bitmap.createBitmap(96, 96, Bitmap.Config.ARGB_8888)
    val hue = (i * 23) % 360
    Canvas(bmp).drawRect(0f, 0f, 96f, 96f, Paint().apply { shader = LinearGradient(0f, 0f, 96f, 96f, Color.HSVToColor(floatArrayOf(hue.toFloat(), 0.5f, 0.9f)), Color.HSVToColor(floatArrayOf(((hue + 60) % 360).toFloat(), 0.7f, 0.5f)), Shader.TileMode.CLAMP) })
    val out = ByteArrayOutputStream(); bmp.compress(Bitmap.CompressFormat.PNG, 100, out)
    "data:image/png;base64," + Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
}

/** The library API with the load scenario's raw video and photo routes; everything else is [FakeMediaApi]'s (made-up grid data). */
class LoadFakeMediaApi(private val base: FakeMediaApi, private val cfg: LoadConfig) : MediaApi by base {
    init { instance = this }
    companion object { @Volatile var instance: LoadFakeMediaApi? = null }
    private val thumbPool by lazy { thumbs() }
    private val slots = AtomicInteger(0)
    private val ids = AtomicInteger(0)
    private val doneAt = java.util.concurrent.ConcurrentHashMap<String, Long>()
    private val sizes = java.util.concurrent.ConcurrentHashMap<String, Long>()
    private val ready = java.util.concurrent.CopyOnWriteArrayList<MediaPhoto>()
    /** How many API calls the fake server answered, by route (written into the report). */
    val calls = java.util.concurrent.ConcurrentHashMap<String, AtomicInteger>()
    private fun count(route: String) { calls.getOrPut(route) { AtomicInteger() }.incrementAndGet() }

    private suspend fun latency() { delay((cfg.latencyMs * (0.6 + Math.random() * 0.8)).toLong()) }

    private fun videoItem(id: String, size: Long) = MediaPhoto(
        id, null, java.time.Instant.now().toString(), null, 640, 360, size, thumbPool[(id.hashCode() and 0x7fffffff) % thumbPool.size], kind = MediaKind.Video,
        duration = 3.0 + (id.hashCode() and 0x7fffffff) % 80, hasAudio = true, original = true,
    )

    override suspend fun rawInit(items: List<RawInit>): List<RawSlot> {
        count("rawInit"); latency()
        return items.map { r ->
            val n = slots.incrementAndGet()
            val sha = r.sha256 ?: ""
            when {
                cfg.pausedAfter in 0 until n -> RawSlot.Refused("video_upload_paused", null)
                cfg.planFullAfter in 0 until n -> RawSlot.Refused("library_videos_full", "Your videos are full (500 videos). Delete some, or choose a bigger plan.")
                cfg.dupEvery > 0 && sha.isNotEmpty() && Integer.parseInt(sha.take(3), 16) % cfg.dupEvery == 0 -> RawSlot.Duplicate(videoItem("dup-" + sha.take(10), r.sizeBytes))
                cfg.refuseEvery > 0 && n % cfg.refuseEvery == 0 -> RawSlot.Refused("unsupported_type", null)
                else -> {
                    val id = "v${ids.incrementAndGet()}"; sizes[id] = r.sizeBytes
                    if (r.sizeBytes > 100L * 1024 * 1024) {
                        val part = 32L * 1024 * 1024
                        val parts = Math.ceil(r.sizeBytes.toDouble() / part).toInt()
                        RawSlot.Upload(id, RawPlan.Multipart(part, (1..parts).map { RawPartLink(it, "https://fake.invalid/$id/p$it", minOf(part, r.sizeBytes - (it - 1) * part)) }))
                    } else RawSlot.Upload(id, RawPlan.Post("https://fake.invalid/up/$id", mapOf("key" to id)))
                }
            }
        }
    }

    override suspend fun rawComplete(id: String, parts: List<RawPart>): RawPoll { count("rawComplete"); delay(120); doneAt.putIfAbsent(id, System.currentTimeMillis()); return RawPoll(id, RawStatus.Processing) }
    override suspend fun rawLinks(id: String): RawSlot { count("rawLinks"); latency(); sizes.putIfAbsent(id, 4_000_000L); return RawSlot.Upload(id, RawPlan.Post("https://fake.invalid/up/$id", mapOf("key" to id))) }

    override suspend fun rawPoll(ids: List<String>): List<RawPoll> {
        count("rawPoll"); delay(120)
        val now = System.currentTimeMillis()
        return ids.map { id ->
            val t0 = doneAt.getOrPut(id) { now }
            val due = t0 + cfg.processMs + (id.hashCode() and 0x7fffffff) % 6000
            if (now < due) RawPoll(id, RawStatus.Processing)
            else RawPoll(id, RawStatus.Ready, videoItem(id, sizes[id] ?: 4_000_000L).also { v -> if (ready.none { it.id == v.id }) ready.add(0, v) })
        }
    }

    /** Videos the fake server finished come first (newest first), as a real library would list them. */
    override suspend fun items(limit: Int, cursor: String?, filter: MediaFilter): MediaPage {
        count("items")
        val page = base.items(limit, cursor, filter)
        return if (cursor == null && filter.kind != MediaKind.Photo) page.copy(items = (ready.take(limit) + page.items).distinctBy { it.id }) else page
    }
    override suspend fun summary(): MediaSummary { count("summary"); return base.summary() }
    override suspend fun collections(): List<MediaCollection> { count("collections"); return base.collections() }

    // photos: up to 100 per call; 1 in dup_every is a duplicate; plan_full_after makes the rest "no space"
    private val photoSlots = AtomicInteger(0)
    override suspend fun requestUploads(items: List<UploadRequestItem>): UploadsResponse {
        count("requestUploads"); latency()
        val res = items.mapIndexed { i, it ->
            val n = photoSlots.incrementAndGet()
            when {
                cfg.planFullAfter in 0 until n -> UploadSlotResult(i, SlotStatus.NoSpace, null, null, emptyMap(), null, null)
                cfg.dupEvery > 0 && Integer.parseInt(it.sha256.take(3), 16) % cfg.dupEvery == 0 -> UploadSlotResult(i, SlotStatus.Duplicate, null, null, emptyMap(), "p0", null)
                else -> UploadSlotResult(i, SlotStatus.Upload, "ph$n", "https://fake.invalid/photo", mapOf("key" to "ph$n"), null, null)
            }
        }
        return UploadsResponse(res, 1_000_000_000, 2_000_000_000)
    }
}

/** A shared speed limit: every chunk of every stream takes its slot in one timeline, so the total is the configured rate however many uploads run. */
class LoadThrottle(private val bytesPerSecond: Double) {
    private val next = AtomicLong(0)
    suspend fun take(bytes: Int) {
        val cost = (bytes * 1000.0 / bytesPerSecond).toLong().coerceAtLeast(1)
        val now = System.currentTimeMillis()
        var start: Long
        while (true) { val cur = next.get(); start = maxOf(cur, now); if (next.compareAndSet(cur, start + cost)) break }
        val wait = start + cost - now
        if (wait > 0) delay(wait)
    }
}

/** Reads the real file in 64 KB pieces (like the OkHttp body does), reports progress per piece, and takes each piece's time from the shared throttle. */
class LoadFakeUploader(private val cfg: LoadConfig) : RawUploader {
    init { instance = this }
    companion object { @Volatile var instance: LoadFakeUploader? = null }
    private val throttle = LoadThrottle(cfg.rateMbps * 1_000_000.0)
    private val attempts = AtomicInteger(0)
    /** Bytes the fake storage accepted, and uploads started (written into the report). */
    val acceptedBytes = AtomicLong(0)

    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) { stream(source, 0, source.length, progress) }

    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String {
        stream(source, offset, length, progress)
        return "fake-etag-" + url.substringAfterLast('/')
    }

    private suspend fun stream(source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit) {
        val n = attempts.incrementAndGet()
        val failAt = if (cfg.failUploadEvery > 0 && n % cfg.failUploadEvery == 0) length / 2 else -1L
        source.open(offset).use { ins ->
            val buf = ByteArray(64 * 1024)
            var sent = 0L
            progress(0)
            while (sent < length) {
                val r = ins.read(buf, 0, minOf(buf.size.toLong(), length - sent).toInt())
                if (r < 0) throw RawSourceGone()
                throttle.take(r)
                sent += r; acceptedBytes.addAndGet(r.toLong()); progress(sent)
                if (failAt in 0..sent) throw java.io.IOException("fake: the bytes did not get there")
            }
        }
    }
}

/** Photos: the fake storage takes the prepared JPEG at the shared rate. */
class LoadFakePoster(cfg: LoadConfig) : SlotPoster {
    private val throttle = LoadThrottle(cfg.rateMbps * 1_000_000.0)
    override suspend fun post(url: String, fields: Map<String, String>, bytes: ByteArray) {
        var left = bytes.size
        while (left > 0) { val n = minOf(left, 64 * 1024); throttle.take(n); left -= n }
    }
}
