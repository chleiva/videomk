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
import com.videomk.app.core.RawAdvice
import com.videomk.app.core.RawItem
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
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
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
        override fun writeTo(sink: BufferedSink) {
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
        override fun writeTo(sink: BufferedSink) {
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
data class RawOffer(val items: List<RawItem>, val advice: RawAdvice, val metered: Boolean)

/** The measured upload speed, kept in the app's own preferences (bytes per second, a moving average). */
class PrefsSpeedStore(context: Context) : SpeedStore {
    private val prefs = context.applicationContext.getSharedPreferences("raw_video_speed", Context.MODE_PRIVATE)
    override fun load(): Double? = runCatching { prefs.getFloat("bps", 0f).toDouble().takeIf { it > 0 } }.getOrNull()
    override fun save(bytesPerSecond: Double) { runCatching { prefs.edit().putFloat("bps", bytesPerSecond.toFloat()).apply() } }
}

class RawVideoController(context: Context, api: MediaApi, http: OkHttpClient, private val scope: CoroutineScope, uploader: RawUploader? = null) {
    private val app = context.applicationContext
    private val connectivity: android.net.ConnectivityManager? = app.getSystemService(Context.CONNECTIVITY_SERVICE) as? android.net.ConnectivityManager
    private val speedStore: SpeedStore = PrefsSpeedStore(app)

    /** Mobile data (or a hotspot the phone is told to treat as metered) right now. Unknown counts as not metered. */
    fun isMetered(): Boolean = runCatching { connectivity?.isActiveNetworkMetered == true }.getOrDefault(false)
    private val dir = File(app.filesDir, "raw-videos").also { it.mkdirs() }
    private val resolver: ContentResolver get() = app.contentResolver

    val queue = RawVideoQueue(
        api,
        object : QueueStorage {
            private val f = File(dir, "queue.json")
            override fun load() = runCatching { f.readText() }.getOrNull()
            override fun save(text: String) { val t = File(dir, "queue.json.tmp"); t.writeText(text); t.renameTo(f) }
        },
        { item -> val uri = runCatching { Uri.parse(item.uri) }.getOrNull(); if (uri == null) null else UriRawSource(resolver, uri, item.size) },
        uploader ?: OkRawUploader(http),
        hasher = { item -> hash(item) },
        metered = { isMetered() }, speed = speedStore,
    )

    private val _offer = MutableStateFlow<RawOffer?>(null)
    /** Set when a pick is big enough (1 GB or more in all) to say its size and time first; the sheet answers with [accept] or [decline]. */
    val offer: StateFlow<RawOffer?> = _offer.asStateFlow()

    init {
        // Wi-Fi came back (or went): videos the person chose to add on Wi-Fi only carry on by themselves
        runCatching {
            connectivity?.registerDefaultNetworkCallback(object : android.net.ConnectivityManager.NetworkCallback() {
                override fun onCapabilitiesChanged(network: android.net.Network, caps: android.net.NetworkCapabilities) { onNetworkChanged() }
                override fun onLost(network: android.net.Network) { onNetworkChanged() }
            })
        }
    }

    private fun onNetworkChanged() { queue.networkChanged(); start() }

    /** The server's own maximum (the summary's `max_file_bytes`); the default holds until it is known. */
    fun setMaxFileBytes(bytes: Long) { if (bytes > 0) queue.maxBytes = bytes }

    private val _skipped = MutableStateFlow(0)
    /** Picks that could not be read at all (the file went away before anything was sent). */
    val skipped: StateFlow<Int> = _skipped.asStateFlow()
    fun clearSkipped() { _skipped.value = 0 }

    /** The picker's answer: every video is a waiting tile at once, in the order picked; the poster and length follow. */
    fun add(uris: List<Uri>) {
        if (uris.isEmpty()) return
        scope.launch(Dispatchers.IO) {
            val items = uris.mapNotNull { describe(it) }
            _skipped.value += uris.size - items.size
            submit(items)
        }
    }

    /** Over the true maximum: a card at once (no call). The rest: straight in when small; a big add says its size and time first. */
    private suspend fun submit(items: List<RawItem>) {
        if (items.isEmpty()) return
        val split = RawPickSplit.of(items, queue.maxBytes)
        if (split.tooBig.isNotEmpty()) go(split.tooBig, wifiOnly = false)
        if (split.ok.isEmpty()) return
        val all = (_offer.value?.items.orEmpty()) + split.ok   // a second pick while the sheet is open joins the first
        val advice = RawUploadAdvice.advise(all.sumOf { it.size }, isMetered(), queue.observedSpeed())
        if (!advice.needsConfirm && _offer.value == null) go(split.ok, wifiOnly = false) else _offer.value = RawOffer(all, advice, isMetered())
    }

    /** The person said Add (with [wifiOnly] true: "Add when on Wi-Fi"). */
    fun accept(wifiOnly: Boolean) {
        val o = _offer.value ?: return
        _offer.value = null
        scope.launch(Dispatchers.IO) { go(o.items, wifiOnly) }
    }

    /** The person said Cancel: nothing was copied or sent. */
    fun decline() { _offer.value?.items?.forEach { runCatching { resolver.releasePersistableUriPermission(Uri.parse(it.uri), Intent.FLAG_GRANT_READ_URI_PERMISSION) } }; _offer.value = null }

    private fun go(items: List<RawItem>, wifiOnly: Boolean) {
        queue.enqueue(if (wifiOnly) items.map { it.copy(wifiOnly = true) } else items)
        start()
        for (it in items) {
            val facts = RawVideoProbe.read(app, Uri.parse(it.uri))
            val poster = facts?.posterJpeg?.let { b -> File(dir, "${it.id}.jpg").also { f -> runCatching { f.writeBytes(b) } }.absolutePath }
            queue.annotate(it.id, poster, facts?.durationMs, facts?.hasAudio == true)
        }
    }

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
        return RawItem(id = UUID.randomUUID().toString(), uri = uri.toString(), size = len, mime = RawVideoRules.contentType(mime, name))
    }

    /** SHA-256 of the whole file, off the main thread. */
    private suspend fun hash(item: RawItem): String? = withContext(Dispatchers.IO) {
        val src = UriRawSource(resolver, Uri.parse(item.uri), item.size)
        val md = MessageDigest.getInstance("SHA-256")
        src.open(0).use { ins -> val buf = ByteArray(256 * 1024); while (true) { val n = ins.read(buf); if (n < 0) break; md.update(buf, 0, n) } }
        md.digest().joinToString("") { "%02x".format(it) }
    }

    /** Runs the queue (and keeps the process alive with the foreground service while it works). */
    fun start() {
        scope.launch {
            if (!queue.hasWork()) return@launch
            RawUploadService.start(app)
            queue.run()
        }
    }

    /** The app opened or came back, or the connection returned: videos that stopped for want of it carry on. */
    fun resume() { queue.retryOffline(); queue.networkChanged(); start() }

    fun cleanPosters() {
        val keep = queue.items.value.mapNotNull { it.poster }.toSet()
        dir.listFiles { f -> f.name.endsWith(".jpg") }?.filter { it.absolutePath !in keep }?.forEach { runCatching { it.delete() } }
    }

    fun clearAll() { queue.clear(); dir.listFiles()?.forEach { runCatching { it.delete() } } }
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
        val controller = (application as? VideoMkApp)?.container?.rawVideos
        if (controller == null) { stopSelf(); return START_NOT_STICKY }
        val first = notification(0, 0)
        try {
            if (Build.VERSION.SDK_INT >= 29) startForeground(NOTIFICATION_ID, first, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC) else startForeground(NOTIFICATION_ID, first)
        } catch (e: Exception) { stopSelf(); return START_NOT_STICKY }
        if (job == null) job = scope.launch {
            controller.queue.batch.collect { b ->
                if (!b.active) { stopForegroundCompat(); stopSelf(); return@collect }
                runCatching { (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).notify(NOTIFICATION_ID, notification(b.total, b.done)) }
            }
        }
        return START_NOT_STICKY
    }

    private fun stopForegroundCompat() { if (Build.VERSION.SDK_INT >= 24) stopForeground(STOP_FOREGROUND_REMOVE) else @Suppress("DEPRECATION") stopForeground(true) }

    /** Android 15: a data-sync service has a time limit. Stopping cleanly is required; the queue is saved and resumes when the app opens. */
    override fun onTimeout(startId: Int, fgsType: Int) { stopForegroundCompat(); stopSelf() }

    override fun onDestroy() { job?.cancel(); scope.cancel(); super.onDestroy() }

    private fun notification(total: Int, done: Int): Notification {
        val nm = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
        runCatching { nm.createNotificationChannel(NotificationChannel(CHANNEL, Txt.s(R.string.mvid_channel_uploads), NotificationManager.IMPORTANCE_LOW)) }
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val text = if (total <= 0) Txt.s(R.string.mvid_notify_adding_one) else if (done <= 0) Txt.n(R.plurals.mvid_status_adding_n, total) else Txt.n(R.plurals.mvid_status_adding_done, total, done)
        return NotificationCompat.Builder(this, CHANNEL).setSmallIcon(R.drawable.ic_play_sparkle).setContentTitle(Txt.s(R.string.app_name)).setContentText(text)
            .setContentIntent(open).setOngoing(true).setOnlyAlertOnce(true).setProgress(total, done, total <= 0).setCategory(NotificationCompat.CATEGORY_PROGRESS).build()
    }

    companion object {
        private const val CHANNEL = "video_uploads"
        private const val NOTIFICATION_ID = 7186
        fun start(context: Context) { runCatching { ContextCompat.startForegroundService(context, Intent(context, RawUploadService::class.java)) } }
    }
}
