package com.videomk.app.data

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.Bitmap
import android.media.MediaMetadataRetriever
import android.net.Uri
import android.os.Build
import android.os.IBinder
import android.provider.OpenableColumns
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import com.videomk.app.MainActivity
import com.videomk.app.R
import com.videomk.app.VideoMkApp
import com.videomk.app.core.ApiError
import com.videomk.app.core.MediaApi
import com.videomk.app.core.QueueStorage
import com.videomk.app.core.RawItem
import com.videomk.app.core.RawPhase
import com.videomk.app.core.RawPickSplit
import com.videomk.app.core.RawUploadAdvice
import com.videomk.app.core.SpeedStore
import com.videomk.app.core.RawSource
import com.videomk.app.core.RawSourceGone
import com.videomk.app.core.RawUploadRefused
import com.videomk.app.core.RawUploader
import com.videomk.app.core.RawVideoQueue
import com.videomk.app.core.RawVideoRules
import com.videomk.app.core.Txt
import com.videomk.app.core.await
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.conflate
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import okio.source
import java.io.File
import java.io.FileInputStream
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * R286: a request body is written on OkHttp's own dispatcher thread, where an exception that is not an IOException cannot be caught by anyone and ends the process. Whatever goes wrong
 * while the phone's file is read or the bytes are handed on (a revoked grant, a closed channel, a bug in a progress callback) leaves here as an IOException, so the call fails and the queue decides what to do.
 */
internal inline fun ioOnly(block: () -> Unit) {
    try { block() } catch (e: IOException) { throw e } catch (e: kotlinx.coroutines.CancellationException) { throw IOException("cancelled", e) } catch (e: Exception) { throw IOException(e) }
}

/** The phone's video, read again for every part straight from where the person has it (no copy: a 2 GB video does not fill the phone twice). */
class UriRawSource(private val resolver: ContentResolver, private val uri: Uri, override val length: Long) : RawSource {
    override fun open(offset: Long): InputStream {
        val afd = try { resolver.openAssetFileDescriptor(uri, "r") } catch (e: Exception) { throw RawSourceGone() } ?: throw RawSourceGone()
        return try {
            val fis = FileInputStream(afd.fileDescriptor)
            val start = afd.startOffset + offset
            if (start > 0) fis.channel.position(start)
            object : InputStream() {
                override fun read(): Int = fis.read()
                override fun read(b: ByteArray, off: Int, len: Int): Int = fis.read(b, off, len)
                override fun close() { runCatching { fis.close() }; runCatching { afd.close() } }
            }
        } catch (e: Exception) { runCatching { afd.close() }; throw RawSourceGone() }
    }
}

/** Sends the bytes to the presigned links with OkHttp. No login token goes to storage. Reads the phone's file in 64 KB pieces; nothing is held in memory. */
class OkRawUploader(private val http: OkHttpClient) : RawUploader {
    private fun client() = http.newBuilder().writeTimeout(60, TimeUnit.SECONDS).callTimeout(15, TimeUnit.MINUTES).build()

    override suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit) {
        val u = url.toHttpUrlOrNull() ?: throw RawUploadRefused()
        val req = Request.Builder().url(u).post(FormBody(fields, contentType, source, 0L, source.length, progress)).build()
        send(req) { }
    }

    override suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String {
        val u = url.toHttpUrlOrNull() ?: throw RawUploadRefused()
        val req = Request.Builder().url(u).put(PartBody(source, offset, length, progress)).build()
        var etag: String? = null
        send(req) { r -> etag = r.header("ETag") }
        return etag?.takeIf { it.isNotBlank() } ?: throw RawUploadRefused()
    }

    private suspend fun send(req: Request, onOk: (okhttp3.Response) -> Unit) {
        try {
            client().newCall(req).await().use { r ->
                when {
                    r.code in 200..299 -> onOk(r)
                    r.code in 400..499 -> throw RawUploadRefused()   // an expired or refused link: a fresh one is asked for
                    else -> throw ApiError.Network                  // storage is busy: carry on later
                }
            }
        } catch (e: CancellationException) { throw e
        } catch (e: ApiError) { throw e
        } catch (e: RawUploadRefused) { throw e
        } catch (e: RawSourceGone) { throw e
        } catch (e: IOException) { throw ApiError.Network }
    }

    /** One part: exactly [length] bytes from [offset] (the signed link fixes the length). */
    private class PartBody(private val source: RawSource, private val offset: Long, private val length: Long, private val progress: (Long) -> Unit) : RequestBody() {
        override fun contentType() = null
        override fun contentLength() = length
        override fun writeTo(sink: BufferedSink) = ioOnly {
            val input = source.open(offset)
            input.use { ins ->
                val buf = ByteArray(64 * 1024)
                var left = length; var sent = 0L
                progress(0)
                while (left > 0) {
                    val n = ins.read(buf, 0, minOf(buf.size.toLong(), left).toInt())
                    if (n < 0) throw RawSourceGone()
                    sink.write(buf, 0, n); left -= n; sent += n; progress(sent)
                }
            }
        }
    }

    /** The presigned POST: the signed fields first (server order), the file last. */
    private class FormBody(private val fields: Map<String, String>, private val contentType: String, private val source: RawSource, private val offset: Long, private val total: Long, private val progress: (Long) -> Unit, private val boundary: String = UUID.randomUUID().toString()) : RequestBody() {
        private val head: ByteArray = buildString {
            val all = if (fields.keys.any { it.equals("Content-Type", true) }) fields else fields + ("Content-Type" to contentType)
            for ((k, v) in all) append("--$boundary\r\nContent-Disposition: form-data; name=\"$k\"\r\n\r\n$v\r\n")
            append("--$boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"video\"\r\nContent-Type: $contentType\r\n\r\n")
        }.toByteArray()
        private val tail: ByteArray = "\r\n--$boundary--\r\n".toByteArray()
        override fun contentType() = "multipart/form-data; boundary=$boundary".toMediaType()
        override fun contentLength(): Long = head.size + total + tail.size
        override fun writeTo(sink: BufferedSink) = ioOnly {
            sink.write(head)
            source.open(offset).use { ins ->
                val buf = ByteArray(64 * 1024)
                var sent = 0L
                progress(0)
                while (sent < total) {
                    val n = ins.read(buf, 0, minOf(buf.size.toLong(), total - sent).toInt())
                    if (n < 0) throw RawSourceGone()
                    sink.write(buf, 0, n); sent += n; progress(sent)
                }
            }
            sink.write(tail)
        }
    }
}

/** What the phone knows about a video without copying it: a poster frame, the length, whether it has sound. */
object RawVideoProbe {
    class Facts(val posterJpeg: ByteArray?, val durationMs: Long?, val hasAudio: Boolean)

    fun read(context: Context, uri: Uri): Facts? {
        val r = MediaMetadataRetriever()
        return try {
            r.setDataSource(context, uri)
            val dur = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_DURATION)?.toLongOrNull()
            val audio = r.extractMetadata(MediaMetadataRetriever.METADATA_KEY_HAS_AUDIO) == "yes"
            val at = if ((dur ?: 0) > 1200) 500_000L else 0L
            val poster = try {
                (r.getFrameAtTime(at, MediaMetadataRetriever.OPTION_CLOSEST_SYNC) ?: r.getFrameAtTime(0))?.let { b ->
                    val scale = 384f / maxOf(b.width, b.height)
                    val small = if (scale < 1f) Bitmap.createScaledBitmap(b, (b.width * scale).toInt().coerceAtLeast(1), (b.height * scale).toInt().coerceAtLeast(1), true) else b
                    java.io.ByteArrayOutputStream().also { small.compress(Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray()
                }
            } catch (e: Exception) { null }
            Facts(poster, dur, audio)
        } catch (e: Exception) { null } finally { runCatching { r.release() } }
    }
}

/**
 * Adds videos from the phone to My media. A video is taken as it is: no cut, no question. Each pick becomes a tile at once (the queue is saved to disk, so the work survives leaving the
 * app and a restart); a foreground service keeps the upload going while the app is in the background. The queue lives in the app scope.
 */
/** What the sheet before a big add shows: the picks, the advice (size, time, mobile data) and whether the connection is metered right now. */

/** The measured upload speed, kept in the app's own preferences (bytes per second, a moving average). */
class PrefsSpeedStore(context: Context) : SpeedStore {
    private val prefs = context.applicationContext.getSharedPreferences("raw_video_speed", Context.MODE_PRIVATE)
    override fun load(): Double? = runCatching { prefs.getFloat("bps", 0f).toDouble().takeIf { it > 0 } }.getOrNull()
    override fun save(bytesPerSecond: Double) { runCatching { prefs.edit().putFloat("bps", bytesPerSecond.toFloat()).apply() } }
}

class RawVideoController(
    context: Context, private val api: MediaApi, http: OkHttpClient, private val scope: CoroutineScope, uploader: RawUploader? = null,
    /** The folder of the saved queue. R253: a second controller (`whole-videos`, [transient]) holds the phone videos attached to ONE Create. */
    name: String = "raw-videos",
    /** R253: its videos are added with `transient: true` (not shown in My media), stay in the saved queue until a Create has taken them, and tell the shared network rule how much is left to send. */
    private val transient: Boolean = false,
    private val gate: com.videomk.app.core.UploadGate? = null,
) {
    private val app = context.applicationContext
    private val connectivity: android.net.ConnectivityManager? = app.getSystemService(Context.CONNECTIVITY_SERVICE) as? android.net.ConnectivityManager
    private val speedStore: SpeedStore = PrefsSpeedStore(app)

    /**
     * Mobile data (or a hotspot the phone is told to treat as metered) right now. Unknown counts as not metered. R284: kept in memory, refreshed when the network changes: the queue asks at every state change
     * and this used to be a binder call each time (13,397 in 92 s).
     */
    @Volatile private var meteredCached = false
    fun isMetered(): Boolean = meteredCached
    private fun refreshMetered() { com.videomk.app.DebugHooks.count("network metered check (binder) by the raw queue"); meteredCached = isMeteredNow() }
    private fun isMeteredNow(): Boolean = gate?.let { g -> runCatching { g.current().metered }.getOrNull() } ?: runCatching { connectivity?.isActiveNetworkMetered == true }.getOrDefault(false)   // R253: with the shared network rule, what IT sees (the debug build can fake it)
    private val dir = File(app.filesDir, name).also { it.mkdirs() }
    private val resolver: ContentResolver get() = app.contentResolver

    /** One thread writes the saved queue (never the caller's, never the main thread), batched. */
    private val writer = java.util.concurrent.Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "queue-writer-$name").also { it.isDaemon = true; it.priority = Thread.MIN_PRIORITY + 1 } }
    private val legacyFile = File(dir, "queue.json")
    private val devicePace = DevicePace(app)

    val queue = RawVideoQueue(
        api,
        object : QueueStorage {   // the old whole-file save: read once, to move it into the journal; never written again
            override fun load() = runCatching { legacyFile.readText() }.getOrNull()
            override fun save(text: String) {}
        },
        { item -> val uri = runCatching { Uri.parse(item.uri) }.getOrNull(); if (uri == null) null else UriRawSource(resolver, uri, item.size) },
        uploader ?: OkRawUploader(http),
        hasher = { item -> hash(item) },
        fingerprinter = { item -> fingerprint(item) },
        filmed = { item -> if (!PhotoSettings(app).useDates) null else withContext(Dispatchers.IO) { VideoFilmed.read(app, resolver, Uri.parse(item.origUri ?: item.uri), locations = PhotoSettings(app).useLocations) } },   // R435: the capture time and place come from the ORIGINAL, never from a smaller copy   // the Settings switch for dates covers videos too   // R296: when it was filmed, once per video, one at a time, right before its slot is asked for
        metered = { isMetered() }, speed = speedStore, keepDone = transient, saveEveryMillis = 1000L,
        pace = { devicePace.pace(RawVideoRules.PARALLEL, isMetered()) },
        journal = com.videomk.app.core.QueueJournal(com.videomk.app.core.FileJournal(File(dir, "queue.journal"))), io = writer,
    )

    // ---- R435: the smaller copy of a video attached to ONE Create (never for My media: only the transient controller has one)
    private val optSpeed = EncodeSpeedStore(app)
    @Volatile private var optCaps: com.videomk.app.core.UploadOptimiseCaps = com.videomk.app.core.UploadOptimiseCaps.NONE
    @Volatile private var optResolution: String = "1080p"
    private val optDir = File(dir, "opt").also { if (transient) it.mkdirs() }
    internal val prep: com.videomk.app.core.UploadPrep? = if (!transient) null else com.videomk.app.core.UploadPrep(
        queue, scope, optDir, TransformerEncoder(app), AndroidOptimiseMedia(app),
        caps = { optCaps }, quality = { UploadQualityStore(app).get() }, resolution = { optResolution },
        env = { facts, res ->
            val (w, h) = com.videomk.app.core.UploadOptimise.outSize(facts.w, facts.h, res, optCaps.tuning)
            val fps = minOf(facts.fps, optCaps.tuning.fpsCap.toDouble()).toInt().coerceAtLeast(1)
            val bps = com.videomk.app.core.UploadOptimise.targetBitrate(w, h, fps.toDouble(), res, "hevc", optCaps.tuning)
            // a hot phone, a low battery or battery saver (the rules the upload already follows): no extra work, the original is sent (the decision reads "no encoder")
            if (devicePace.pace(1, isMetered()).hold) com.videomk.app.core.OptimiseEnv(hevc = false, avc = false)
            else EncoderProbe.env(w, h, fps, bps, speedStore.load()?.let { it * 8.0 }, optSpeed.load(), runCatching { optDir.usableSpace }.getOrNull())
        },
        learned = { optSpeed.load() }, learn = { optSpeed.save(it) },
        settled = { start() },   // the copy is ready (or the original goes): run the queue, which stopped while the video was preparing
    )

    /** R435: the server's `upload_optimise` and the resolution the copy must serve (the highest this account can choose). Called when the capabilities load. */
    fun setOptimise(caps: com.videomk.app.core.UploadOptimiseCaps, resolution: String) { optCaps = caps; optResolution = resolution }

    /** Copies nobody needs any more (the video was sent, removed, or the app was killed in the middle) are deleted: only the ones a queue item still points to stay. */
    fun cleanCopies() {
        val keep = queue.items.value.flatMap { it -> listOfNotNull(it.uri.takeIf { u -> u.startsWith("file://") }?.removePrefix("file://"), File(optDir, "${it.id}.mp4").absolutePath.takeIf { _ -> it.prep || it.opt != null }) }.toSet()   // (the copy being written is not in any uri yet)
        optDir.listFiles()?.filter { it.absolutePath !in keep }?.forEach { runCatching { it.delete() } }
    }

    /** R284: videos that finished are given to the grid in batches, one second apart at most (one grouping and one library refresh for a batch, not for each video). */
    private val ready = kotlinx.coroutines.channels.Channel<com.videomk.app.core.MediaPhoto>(2000, kotlinx.coroutines.channels.BufferOverflow.DROP_OLDEST)

    /** Finished videos of My media for the grid, collected in batches. Collect it in the screen; nothing is lost when no screen is open (the next visit reads the library). */
    fun readyBatches(): kotlinx.coroutines.flow.Flow<List<com.videomk.app.core.MediaPhoto>> = kotlinx.coroutines.flow.flow {
        while (true) {
            val first = ready.receive()
            kotlinx.coroutines.delay(READY_BATCH_MILLIS)
            val batch = arrayListOf(first)
            while (true) batch += ready.tryReceive().getOrNull() ?: break
            emit(batch)
        }
    }

    init {
        refreshMetered()
        devicePace.onChange = { start() }   // it cooled down or the charger came: carry on
        if (legacyFile.exists() && File(dir, "queue.journal").exists()) runCatching { legacyFile.delete() }   // moved into the journal
        if (!transient) {
            // R284: what finished leaves the queue at once (its phone grant is given back, the library item goes to the grid); the screen no longer filters the whole list to do this
            queue.onFinished = { done ->
                release(done.map { it.uri })
                done.mapNotNull { it.item }.forEach { ready.trySend(it) }
                done.forEach { d -> d.poster?.let { runCatching { File(it).delete() } } }   // the grid has the server's own picture now
                queue.acknowledge(done.map { it.id })
            }
        }
        if (transient) {
            // a removed transient video that the server already holds is deleted there (a duplicate of a My media video is never ours to delete: `owned` says so)
            queue.discard = { item ->
                runCatching { item.poster?.let { File(it).delete() } }
                prep?.cancel(item.id)   // R435: a copy being made stops, a finished copy is deleted
                val lib = item.libId
                if (item.owned && lib != null) scope.launch(Dispatchers.IO) { runCatching { api.delete(listOf(lib)) } }
            }
            // R435: a copy nobody points to any more (sent, removed, or left by a killed app) is deleted when the set of videos changes and at the start; the copy of a video still waiting stays
            scope.launch(Dispatchers.IO) { queue.items.map { l -> l.map { it.id }.toSet() }.distinctUntilChanged().collect { cleanCopies() } }
        }
        // the bytes still to send count towards the one network rule (spec 3.6: "more than 100 MB in total")
        gate?.let { g -> scope.launch { queue.items.collect { l -> g.report(GATE_KEY, l.filter { it.phase.active || it.phase == RawPhase.Failed && it.failure?.problem?.retry == true && !it.uploaded }.sumOf { (it.size - it.sent).coerceAtLeast(0) }) } } }
        // a change the shared rule sees (Wi-Fi came or went, the debug build's fake network): videos held for Wi-Fi are looked at again
        gate?.let { g -> scope.launch { var last = g.current(); g.version.collect { val now = g.current(); if (now != last) { last = now; onNetworkChanged() } } } }
        // Wi-Fi came back (or went): videos the person chose to add on Wi-Fi only carry on by themselves
        runCatching {
            connectivity?.registerDefaultNetworkCallback(object : android.net.ConnectivityManager.NetworkCallback() {
                override fun onCapabilitiesChanged(network: android.net.Network, caps: android.net.NetworkCapabilities) { onNetworkChanged() }
                override fun onLost(network: android.net.Network) { onNetworkChanged() }
            })
        }
    }

    private fun onNetworkChanged() { refreshMetered(); queue.networkChanged(); start() }

    /** The server's own maximum (the summary's `max_file_bytes`); the default holds until it is known. */
    fun setMaxFileBytes(bytes: Long) { if (bytes > 0) queue.maxBytes = bytes }

    /** R253: the limits of whole phone videos (`capabilities.video_upload.whole_file_limits`). */
    fun setLimits(l: com.videomk.app.core.WholeFileLimits) { queue.maxBytes = l.maxBytes; queue.maxSeconds = l.maxSeconds }

    /** Debug and tests only (R253): videos already described go through the same decision as a pick (the Wi-Fi rule, then the queue). */
    fun addPrepared(items: List<RawItem>) { scope.launch(Dispatchers.IO) { submit(items, probe = false) } }

    /** What the phone already knew about a picked video (the composer probed it to decide between a whole upload and a clip). */
    class Known(val uri: Uri, val durationMs: Long?, val hasAudio: Boolean, val poster: ByteArray?, val createdUtc: String? = null)

    /**
     * R253: the composer's route for a video that goes up whole: every video is a waiting tile at once, in the order given, and the created items are returned (in that order) so the composer
     * can give each its place in the strip. A file that cannot be read is skipped (counted in [skipped]).
     */
    suspend fun addKnown(list: List<Known>): List<RawItem?> = withContext(Dispatchers.IO) {
        val made = list.map { k ->
            // R296: the probe already opened the file's header (its container date is in hand): the capture time is settled here, with no second read of the file
            val filmed = if (!PhotoSettings(app).useDates) null else VideoFilmed.read(app, resolver, k.uri, container = k.createdUtc, askContainer = false, locations = PhotoSettings(app).useLocations)
            describe(k.uri)?.copy(durationMs = k.durationMs, hasAudio = k.hasAudio, poster = k.poster?.let { b -> File(dir, "${UUID.randomUUID()}.jpg").also { f -> runCatching { f.writeBytes(b) } }.absolutePath },
                taken = filmed?.taken, src = filmed?.src, tz = filmed?.tz, lat = filmed?.lat, lon = filmed?.lon, whenChecked = true)
        }
        val ok = made.filterNotNull()
        _skipped.value += made.size - ok.size
        val marked = prep?.mark(ok) ?: ok   // R435: the ones that get a smaller copy are "preparing" before the queue sees them (nothing is hashed or sent first)
        if (marked.isNotEmpty()) { submit(marked, probe = false); prep?.launch(marked) }
        made.map { m -> m?.let { x -> queue.items.value.firstOrNull { it.id == x.id } ?: x } }
    }

    private val _skipped = MutableStateFlow(0)
    /** Picks that could not be read at all (the file went away before anything was sent). */
    val skipped: StateFlow<Int> = _skipped.asStateFlow()
    fun clearSkipped() { _skipped.value = 0 }

    /** The picker's answer: every video is a waiting tile at once, in the order picked; the poster and length follow. */
    /** R269: asked before a video goes into My media (it is read by AI providers there): true when the person agreed. Not now: nothing is read, nothing is sent. */
    var consent: com.videomk.app.core.AiConsentGate? = null

    fun add(uris: List<Uri>) {
        if (uris.isEmpty()) return
        scope.launch(Dispatchers.IO) {
            consent?.let { gate -> if (!gate.isGranted && !gate.request()) return@launch }
            for (chunk in uris.chunked(100)) {   // R272: a pick of thousands shows its tiles 100 at a time, not after every file was looked at
                val items = chunk.mapNotNull { describe(it) }
                _skipped.value += chunk.size - items.size
                submit(items)
            }
        }
    }

    /**
     * Over the true maximum: a card at once (no call). The rest goes up by itself, with NO question at any size (R249, spec 3.6): on mobile data a pick of more than 100 MB in all waits for Wi-Fi
     * (its status line says "Waiting for Wi-Fi"; [useMobileData] sends it now; the Settings row "Uploads on mobile data" chooses the default), anything else just goes.
     */
    private suspend fun submit(items: List<RawItem>, probe: Boolean = true) {
        if (items.isEmpty()) return
        val split = RawPickSplit.of(items, queue.maxBytes)
        if (split.tooBig.isNotEmpty()) go(split.tooBig, wifiOnly = false, probe = probe)
        if (split.ok.isEmpty()) return
        // the one network rule counts what is already waiting in the other senders too (photos, clips, saved requests); the transient controller reports its own bytes to it
        val others = (gate?.totalLeft() ?: 0L)
        val hold = com.videomk.app.core.UploadRules.hold(com.videomk.app.core.UploadNet(online = true, metered = isMetered()), others + split.ok.sumOf { it.size }, if (PhotoSettings(app).uploadsAlways) com.videomk.app.core.MobilePolicy.Always else com.videomk.app.core.MobilePolicy.WaitForWifi, mobileOk = gate?.mobileOk == true)
        go(split.ok, wifiOnly = hold == com.videomk.app.core.UploadRules.Hold.Wifi, probe = probe)
    }

    /** "Use mobile data" on the line "Waiting for Wi-Fi": what waits for Wi-Fi goes now. Nothing is remembered. */
    fun useMobileData() { for (i in queue.items.value.filter { it.wifiOnly }) queue.setWifiOnly(i.id, false); start() }

    private fun go(items: List<RawItem>, wifiOnly: Boolean, probe: Boolean = true) {
        queue.enqueue(if (wifiOnly) items.map { it.copy(wifiOnly = true) } else items)
        start()
        // R284: no poster is made here. A poster was extracted for EVERY pick, one after the other, including the ones that would wait an hour; now the screen asks for the few it shows ([ensurePosters]).
    }

    // ---- posters: only for the videos the screen shows, one at a time, off the main thread, kept on disk (a 4K video's frame is tens of ms to a second of CPU and tens of MB)
    private val posterThread = java.util.concurrent.Executors.newSingleThreadExecutor { r -> Thread(r, "poster-$name").also { it.isDaemon = true; it.priority = Thread.MIN_PRIORITY + 1 } }.asCoroutineDispatcher()
    private val posterAsked = java.util.Collections.synchronizedSet(HashSet<String>())

    /** The screen shows these videos: any without a poster gets one (never twice, never more than one at a time). */
    fun ensurePosters(ids: List<String>) {
        val todo = ids.filter { posterAsked.add(it) }.mapNotNull { id -> queue.items.value.firstOrNull { it.id == id }?.takeIf { it.poster == null } }
        if (todo.isEmpty()) return
        scope.launch(posterThread) {
            for (it in todo) {
                val facts = RawVideoProbe.read(app, Uri.parse(it.uri))
                val poster = facts?.posterJpeg?.let { b -> File(dir, "${it.id}.jpg").also { f -> runCatching { f.writeBytes(b) } }.absolutePath }
                queue.annotate(it.id, poster, facts?.durationMs, facts?.hasAudio == true)
            }
        }
    }

    // ---- what the person can do while it runs: instant

    /** Stops sending now (what arrived is kept); [resumeUploads] carries on. */
    fun pauseUploads() { queue.pause() }
    fun resumeUploads() { queue.unpause(); start() }
    /** "Cancel all": everything not sent yet leaves; what the server is already finishing carries on. */
    fun cancelAll(): Int = queue.cancelAll()

    private fun describe(uri: Uri): RawItem? {
        // the picker's grant is temporary; asking to keep it lets an upload carry on after the app was closed (a picker that cannot keep it still works while the app lives)
        runCatching { resolver.takePersistableUriPermission(uri, Intent.FLAG_GRANT_READ_URI_PERMISSION) }
        var name: String? = null; var size: Long? = null
        try {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                if (c.moveToFirst()) {
                    c.getColumnIndex(OpenableColumns.DISPLAY_NAME).takeIf { it >= 0 && !c.isNull(it) }?.let { name = c.getString(it) }
                    c.getColumnIndex(OpenableColumns.SIZE).takeIf { it >= 0 && !c.isNull(it) }?.let { size = c.getLong(it) }
                }
            }
        } catch (e: Exception) { /* a provider that will not say: the file itself does */ }
        val len = size?.takeIf { it > 0 } ?: try { resolver.openAssetFileDescriptor(uri, "r")?.use { it.length }?.takeIf { it > 0 } } catch (e: Exception) { null } ?: return null
        val mime = try { resolver.getType(uri) } catch (e: Exception) { null }
        return RawItem(id = UUID.randomUUID().toString(), uri = uri.toString(), size = len, mime = RawVideoRules.contentType(mime, name), transient = transient)
    }

    /** R272: gives back the phone's grants of videos that are finished (the system keeps only a few hundred per app; a big add must not use them up). */
    fun release(uris: List<String>) { uris.forEach { runCatching { resolver.releasePersistableUriPermission(Uri.parse(it), Intent.FLAG_GRANT_READ_URI_PERMISSION) } } }

    /** SHA-256 of the whole file, off the main thread. */
    private suspend fun hash(item: RawItem): String? = withContext(Dispatchers.IO) {
        val src = UriRawSource(resolver, Uri.parse(item.uri), item.size)
        val md = MessageDigest.getInstance("SHA-256")
        src.open(0).use { ins -> val buf = ByteArray(256 * 1024); while (true) { val n = ins.read(buf); if (n < 0) break; md.update(buf, 0, n) } }
        md.digest().joinToString("") { "%02x".format(it) }
    }

    /** R271: the sampled fingerprint of a big video: three ranged reads of 4 MiB, never the whole file. */
    private suspend fun fingerprint(item: RawItem): String? = withContext(Dispatchers.IO) {
        val src = UriRawSource(resolver, Uri.parse(item.uri), item.size)
        RawVideoRules.fingerprint(item.size) { off, len ->
            val out = ByteArray(len)
            src.open(off).use { ins -> var got = 0; while (got < len) { val n = ins.read(out, got, len - got); if (n < 0) throw RawSourceGone(); got += n } }
            out
        }
    }

    /** Runs the queue (and keeps the process alive with the foreground service while it works). */
    fun start() {
        scope.launch {
            if (!queue.hasWork()) return@launch
            RawUploadService.start(app)
            if (!transient) UploadResumeWorker.ensure(app)   // R284: if the process is killed (or the phone restarts) the system carries the queue on when there is a connection
            queue.run()
        }
    }

    /** True while this queue is being driven (by the screen's service or by the system's worker). */
    val isRunning: Boolean get() = queue.isRunning

    /** R253: from a WorkManager work (the app may have been killed): runs the queue for at most [maxMillis]; what was not finished carries on from the last part that arrived. */
    suspend fun runWorker(maxMillis: Long) {
        if (!queue.hasWork()) return
        kotlinx.coroutines.withTimeoutOrNull(maxMillis) { queue.run() }
    }

    /** The app opened or came back, or the connection returned: videos that stopped for want of it carry on. */
    fun resume() { queue.retryOffline(); queue.networkChanged(); start() }

    fun cleanPosters() {
        val keep = queue.items.value.mapNotNull { it.poster }.toSet()
        dir.listFiles { f -> f.name.endsWith(".jpg") }?.filter { it.absolutePath !in keep }?.forEach { runCatching { it.delete() } }
    }

    fun clearAll() { queue.clear(); dir.listFiles()?.forEach { runCatching { it.delete() } } }

    private companion object { const val GATE_KEY = "whole"; const val READY_BATCH_MILLIS = 750L }
}

/**
 * Keeps the upload going when the app is in the background (a foreground service of type data sync, with a quiet notification: "Adding 25 videos, 7 done"). It stops by itself when
 * the queue has nothing left to do. If Android ends it (the data-sync time limit), what was not finished carries on from where it stopped the next time the app opens.
 */
class RawUploadService : Service() {
    private var job: kotlinx.coroutines.Job? = null
    private val scope = kotlinx.coroutines.CoroutineScope(kotlinx.coroutines.SupervisorJob() + Dispatchers.Main)

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val container = (application as? VideoMkApp)?.container
        // R253: two queues (My media's videos and the phone videos attached to a Create) share this one notification
        // R272: the photo queue of My media shares it too (a big add of photos and videos is one quiet notification)
        val queues = listOfNotNull(container?.rawVideos?.queue, container?.wholeVideos?.queue)
        val photos = container?.mediaUploads?.queue?.progress
        if (queues.isEmpty() && photos == null) { stopSelf(); return START_NOT_STICKY }
        val first = notification(0, 0, false)
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(NOTIFICATION_ID, first, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(NOTIFICATION_ID, first)
        } catch (e: Exception) { stopSelf(); return START_NOT_STICKY }
        if (job == null) job = scope.launch {
            val flows = queues.map { q -> q.batch.map { Triple(it.active, it.total, it.done + it.duplicates) } } + listOfNotNull(photos?.map { Triple(it.active, it.total, it.finished) })
            // one quiet notification, "N of M", rebuilt at most once a second whatever the queue does (R284: it followed every change)
            kotlinx.coroutines.flow.combine(flows) { it.toList() }.conflate().collect { bs ->
                if (bs.none { it.first }) { stopForegroundCompat(); stopSelf(); return@collect }
                val whole = container?.wholeVideos?.queue?.batch?.value?.active == true
                val photosActive = photos?.value?.active == true
                runCatching { (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).notify(NOTIFICATION_ID, notification(bs.sumOf { it.second }, bs.sumOf { it.third }, whole, photosActive)) }
                kotlinx.coroutines.delay(1000)
            }
        }
        return START_NOT_STICKY
    }

    private fun stopForegroundCompat() { if (Build.VERSION.SDK_INT >= 24) stopForeground(STOP_FOREGROUND_REMOVE) else @Suppress("DEPRECATION") stopForeground(true) }

    /** Android 15: a data-sync service has a time limit. Stopping cleanly is required; the queue is saved and resumes when the app opens. */
    override fun onTimeout(startId: Int, fgsType: Int) { stopForegroundCompat(); stopSelf() }

    override fun onDestroy() { job?.cancel(); scope.cancel(); super.onDestroy() }

    private fun notification(total: Int, done: Int, whole: Boolean, files: Boolean = false): Notification {
        val nm = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
        runCatching { nm.createNotificationChannel(NotificationChannel(CHANNEL, Txt.s(R.string.mvid_channel_uploads), NotificationManager.IMPORTANCE_LOW)) }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val text = if (whole) Txt.s(R.string.cx_notify_up) else if (files && total > 0) (if (done <= 0) Txt.n(R.plurals.lib_status_adding_n, total) else Txt.s(R.string.upload_notify_n_of_m, done, total)) else if (total <= 0) Txt.s(R.string.mvid_notify_adding_one) else if (done <= 0) Txt.n(R.plurals.mvid_status_adding_n, total) else Txt.s(R.string.upload_notify_n_of_m, done, total)
        return NotificationCompat.Builder(this, CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle).setContentTitle(Txt.s(R.string.app_name)).setContentText(text)
            .setContentIntent(open).setOngoing(true).setOnlyAlertOnce(true).setProgress(total, done, total <= 0).setCategory(NotificationCompat.CATEGORY_PROGRESS).build()
    }

    companion object {
        const val CHANNEL = "video_uploads"
        const val NOTIFICATION_ID = 7186
        fun start(context: Context) { runCatching { ContextCompat.startForegroundService(context, Intent(context, RawUploadService::class.java)) } }
    }
}
