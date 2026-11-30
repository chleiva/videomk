package com.videomk.app.core

import com.videomk.app.R

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.security.MessageDigest

enum class UploadState { Queued, Uploading, Done, Duplicate, NoSpace, Failed;
    val finished: Boolean get() = this != Queued && this != Uploading
}

/** One photo waiting to go to My media. [path] is the prepared JPEG (upright, at most 2048 px, no metadata) kept on disk so the queue survives a restart. */
data class QueueItem(
    val id: String, val path: String, val size: Long, val sha256: String,
    val taken: String? = null, val lat: Double? = null, val lon: Double? = null,
    /** R296: where `taken` came from (`exif`), its zone, the gallery's date and the date part of the file name; all optional, an older saved queue has none. */
    val src: String? = null, val tz: String? = null, val gallery: String? = null, val name: String? = null,
    val state: UploadState = UploadState.Queued, val mediaId: String? = null, val error: String? = null,
    val slotUrl: String? = null, val slotFields: Map<String, String>? = null,
    /** R294: failures in a row the app tries again by itself, when the streak began, and when the next automatic try is due (0: none planned). Kept on the phone. */
    val tries: Int = 0, val failSince: Long = 0L, val retryAt: Long = 0L,
) {
    fun request() = UploadRequestItem(size, sha256, taken, lat, lon, src, tz, gallery, name)

    fun toJson(): JsonObject = buildJsonObject {
        put("id", id); put("path", path); put("size", size); put("sha256", sha256)
        taken?.let { put("taken", it) }; if (lat != null && lon != null) { put("lat", lat); put("lon", lon) }
        src?.let { put("src", it) }; tz?.let { put("tz", it) }; gallery?.let { put("gallery", it) }; name?.let { put("name", it) }
        put("state", state.name); mediaId?.let { put("media_id", it) }; error?.let { put("error", it) }
        // the slot is kept so a pause or a restart does not waste the reservation; it is dropped when the post is refused
        slotUrl?.let { put("slot_url", it) }
        slotFields?.let { f -> put("slot_fields", JsonObject(f.mapValues { JsonPrimitive(it.value) })) }
        if (tries > 0) put("tries", tries); if (failSince > 0) put("fail_since", failSince); if (retryAt > 0) put("retry_at", retryAt)
    }

    companion object {
        fun fromJson(o: JsonObject) = QueueItem(
            id = o.requireString("id"), path = o.requireString("path"), size = o.num("size")?.toLong() ?: 0L, sha256 = o.requireString("sha256"),
            taken = o.str("taken"), lat = o.num("lat"), lon = o.num("lon"), src = o.str("src"), tz = o.str("tz"), gallery = o.str("gallery"), name = o.str("name"),
            state = runCatching { UploadState.valueOf(o.str("state") ?: "Queued") }.getOrDefault(UploadState.Queued),
            mediaId = o.str("media_id"), error = o.str("error"), slotUrl = o.str("slot_url"),
            slotFields = o.obj("slot_fields")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it.isString }?.let { k to it.content } }?.toMap(),
            tries = o.int("tries") ?: 0, failSince = o.num("fail_since")?.toLong() ?: 0L, retryAt = o.num("retry_at")?.toLong() ?: 0L,
        )
    }
}

/** What the banner shows. */
data class QueueProgress(
    val total: Int, val finished: Int, val uploaded: Int, val duplicates: Int, val noSpace: Int, val failed: Int,
    val bytesDone: Long, val bytesTotal: Long, val paused: Boolean, val running: Boolean, val offline: Boolean = false,
) {
    val active: Boolean get() = total > finished
    val storageFullMessageNeeded: Boolean get() = noSpace > 0
    /** "Uploading 37 of 120 · 640 MB" */
    fun bannerText(): String = Txt.s(R.string.upload_banner, minOf(finished + 1, total), total, StorageMeter.format(bytesDone))
}

interface QueueStorage { fun load(): String?; fun save(text: String) }
class MemoryQueueStorage : QueueStorage { var text: String? = null; override fun load() = text; override fun save(text: String) { this.text = text } }

/** Reads and deletes the prepared files (real files in the app; a map in tests). */
interface BlobSource { fun read(path: String): ByteArray?; fun delete(path: String) }

/** The presigned POST to storage. Throws on any failure. The file is the LAST form part (S3 requires it). */
fun interface SlotPoster { suspend fun post(url: String, fields: Map<String, String>, bytes: ByteArray) }

/** The real poster: [MultipartForm] (signed fields first, the file last) over OkHttp, without the login token. */
class HttpSlotPoster(private val http: okhttp3.OkHttpClient = defaultHttpClient()) : SlotPoster {
    override suspend fun post(url: String, fields: Map<String, String>, bytes: ByteArray) {
        val u = okhttp3.HttpUrl.Companion.run { url.toHttpUrlOrNull() } ?: throw ApiError.Server
        val form = MultipartForm.body(fields, bytes)
        val req = okhttp3.Request.Builder().url(u).post(okhttp3.RequestBody.Companion.run { form.body.toRequestBody(okhttp3.MediaType.Companion.run { form.contentType.toMediaType() }) }).build()
        try {
            http.newBuilder().callTimeout(120, java.util.concurrent.TimeUnit.SECONDS).build().newCall(req).await().use { r ->
                if (r.code !in 200..299) throw ApiError.Invalid(Txt.s(R.string.upload_err_post))
            }
        } catch (e: CancellationException) { throw e } catch (e: ApiError) { throw e } catch (e: java.io.IOException) { throw ApiError.Network }
    }
}

fun sha256Hex(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

/**
 * The upload queue for My media. Pure logic over ports ([MediaApi], [SlotPoster], [BlobSource], [QueueStorage]).
 * Slots are requested in batches of at most 100; photos go up [concurrency] at a time, each tried [tries] times with a backoff; the state is saved after
 * every change, so a restart resumes where it stopped (an item that was Uploading goes back to Queued). Nothing is dropped silently:
 * duplicates, no-space and failures stay in the list with their state until the person dismisses them.
 */
class MediaUploadQueue(
    private val api: MediaApi, private val storage: QueueStorage, private val blobs: BlobSource, private val poster: SlotPoster,
    private val concurrency: Int = 3, private val tries: Int = 3, private val backoffMillis: (Int) -> Long = { 500L * it },
    private val batchSize: Int = 100,
    /** R272: a queue of thousands is saved at most this often (0 = at every change, as before); [flush] writes what is waiting. A restart loses at most this much progress, and the server's same-file check makes repeating it free. */
    private val saveEveryMillis: Long = 0L,
    /** R272: finished photos keep their prepared file (the tile's local picture until the grid lists it) only for the newest [keepLocal]: a batch of thousands must not fill the phone. */
    private val keepLocal: Int = Int.MAX_VALUE,
    private val clock: () -> Long = System::currentTimeMillis,
    /** R284: with an executor the saved queue is written THERE (batched, from an immutable snapshot of the list), never on the thread that changed it (the main thread among them). */
    private val io: java.util.concurrent.ScheduledExecutorService? = null,
    /** R294: the one sleep before the next automatic try (injected so tests run in virtual time) and the random number (0..1) that spreads it. */
    private val wait: suspend (Long) -> Unit = { delay(it) }, private val jitter: () -> Double = { Math.random() },
) {
    private val lock = Any()
    private val wake = kotlinx.coroutines.channels.Channel<Unit>(kotlinx.coroutines.channels.Channel.CONFLATED)
    private val _items = MutableStateFlow<List<QueueItem>>(emptyList())
    val items: StateFlow<List<QueueItem>> = _items.asStateFlow()
    private val _progress = MutableStateFlow(compute(emptyList(), false, false, false))
    val progress: StateFlow<QueueProgress> = _progress.asStateFlow()
    private val _usage = MutableStateFlow<Pair<Long, Long>?>(null)
    /** (used, limit) bytes as of the last slot answer, so the header meter can update at once. */
    val usage: StateFlow<Pair<Long, Long>?> = _usage.asStateFlow()

    @Volatile private var paused = false
    @Volatile private var cancelled = false
    @Volatile private var running = false
    @Volatile private var offline = false
    val isRunning: Boolean get() = running

    init { restore() }

    private fun restore() {
        val loaded = runCatching { storage.load()?.let { parseObject(it).arr("items")?.mapNotNull { e -> e.asObject()?.let { o -> runCatching { QueueItem.fromJson(o) }.getOrNull() } } } }.getOrNull().orEmpty()
        _items.value = loaded.map { if (it.state == UploadState.Uploading) it.copy(state = UploadState.Queued) else it }
        publish()
    }

    private var lastSave = 0L
    private var dirty = false
    private val freed = HashSet<String>()

    private val writeScheduled = java.util.concurrent.atomic.AtomicBoolean(false)

    private fun persist(force: Boolean) {   // call with [lock] held
        val t = clock()
        val e = io
        if (e != null && !force) {
            dirty = true
            if (writeScheduled.compareAndSet(false, true)) runCatching { e.schedule({ writeScheduled.set(false); val snap = _items.value; runCatching { storage.save(JsonObject(mapOf("items" to JsonArray(snap.map { it.toJson() }))).toString()) }; lastSave = clock(); dirty = false }, (saveEveryMillis - (t - lastSave)).coerceAtLeast(0), java.util.concurrent.TimeUnit.MILLISECONDS) }.onFailure { writeScheduled.set(false) }
            return
        }
        if (!force && saveEveryMillis > 0 && t - lastSave < saveEveryMillis) { dirty = true; return }
        runCatching { storage.save(JsonObject(mapOf("items" to JsonArray(_items.value.map { it.toJson() }))).toString()) }
        lastSave = t; dirty = false
    }

    /** Writes the saved state now if a change is waiting to be written. */
    fun flush() { synchronized(lock) { if (dirty) persist(true) } }

    private fun mutate(f: (List<QueueItem>) -> List<QueueItem>) {
        synchronized(lock) {
            _items.update(f)
            trimLocal()
            persist(false)
        }
        publish()
    }

    /** Only the newest [keepLocal] finished photos keep their prepared file (the older ones are on the server and in the grid). */
    private fun trimLocal() {
        if (keepLocal == Int.MAX_VALUE) return
        val finished = _items.value.filter { it.state == UploadState.Done || it.state == UploadState.Duplicate }
        if (finished.size <= keepLocal) return
        for (it in finished.dropLast(keepLocal)) if (freed.add(it.path)) blobs.delete(it.path)
    }

    private fun publish() { _progress.value = compute(_items.value, paused, running, offline) }

    private fun compute(list: List<QueueItem>, paused: Boolean, running: Boolean, offline: Boolean) = QueueProgress(
        total = list.size, finished = list.count { it.state.finished },
        uploaded = list.count { it.state == UploadState.Done }, duplicates = list.count { it.state == UploadState.Duplicate },
        noSpace = list.count { it.state == UploadState.NoSpace }, failed = list.count { it.state == UploadState.Failed },
        bytesDone = list.filter { it.state == UploadState.Done }.sumOf { it.size }, bytesTotal = list.sumOf { it.size },
        paused = paused, running = running, offline = offline,
    )

    fun enqueue(newItems: List<QueueItem>) { if (newItems.isNotEmpty()) mutate { it + newItems } }

    fun pause() { paused = true; wake.trySend(Unit); flush(); publish() }
    fun resumeFlag() { paused = false; publish() }

    /** Stops what is waiting: queued photos are removed (and their files deleted); photos already finished stay for the summary. In-flight ones finish. */
    fun cancel() {
        cancelled = true; wake.trySend(Unit)
        val gone = _items.value.filter { it.state == UploadState.Queued }
        mutate { l -> l.filter { it.state != UploadState.Queued } }
        gone.forEach { blobs.delete(it.path) }
        publish()
    }

    /** Puts failed photos back in the queue (their reservation is dropped; a fresh slot is requested). */
    fun retryFailed() = mutate { l -> l.map { if (it.state == UploadState.Failed) it.copy(state = UploadState.Queued, error = null, slotUrl = null, slotFields = null, mediaId = null, tries = 0, failSince = 0L, retryAt = 0L) else it } }

    /** Removes finished items from the list (the banner message was read). */
    fun dismissFinished() {
        _items.value.filter { it.state.finished }.forEach { blobs.delete(it.path) }
        mutate { l -> l.filter { !it.state.finished } }
    }

    /** Photos that did not fit are queued again (storage was freed or the plan changed). */
    fun requeueNoSpace() = mutate { l -> l.map { if (it.state == UploadState.NoSpace) it.copy(state = UploadState.Queued, error = null, slotUrl = null, slotFields = null) else it } }

    /** Retries one failed photo (the tile's "Tap to retry"). */
    fun retry(id: String) = mutate { l -> l.map { if (it.id == id && it.state == UploadState.Failed) it.copy(state = UploadState.Queued, error = null, slotUrl = null, slotFields = null, mediaId = null, tries = 0, failSince = 0L, retryAt = 0L) else it } }

    /** Removes one waiting photo ("Remove from queue"). */
    fun remove(id: String) {
        _items.value.firstOrNull { it.id == id }?.let { blobs.delete(it.path) }
        mutate { l -> l.filter { it.id != id } }
    }

    fun hasWork(): Boolean = _items.value.any { it.state == UploadState.Queued || it.state == UploadState.Uploading }

    /** Processes the queue until nothing is queued, it is paused, cancelled or the network is gone. Safe to call again (a second call while running returns at once). */
    suspend fun run() {
        synchronized(lock) { if (running) return; running = true; cancelled = false; offline = false }
        publish()
        try {
            while (!paused && !cancelled) {
                val t = clock()
                val batch = _items.value.filter { it.state == UploadState.Queued && it.retryAt <= t }.take(batchSize)
                if (batch.isEmpty()) {
                    // R294: only photos waiting for their next automatic try are left: ONE sleep until the first is due (Try now wakes it)
                    val due = _items.value.filter { it.state == UploadState.Queued && it.retryAt > t }.minOfOrNull { it.retryAt } ?: break
                    sleepUntil(due); continue
                }
                if (!processBatch(batch)) break
            }
        } finally {
            synchronized(lock) { running = false }
            flush()
            publish()
        }
    }

    /** One sleep until [atMillis], cut short by [wake] ([tryNow], [pause], [cancel]). */
    private suspend fun sleepUntil(atMillis: Long) = kotlinx.coroutines.coroutineScope {
        wake.tryReceive()
        val sleep = this.launch { wait((atMillis - clock()).coerceAtLeast(1L)) }
        val cut = this.launch { wake.receive(); sleep.cancel() }
        sleep.join(); cut.cancel()
    }

    /** R294: "Try now" on photos waiting for their next automatic try (the connection came back, the person tapped it): the waits are skipped. Returns how many. */
    fun tryNow(): Int {
        val n = _items.value.count { it.state == UploadState.Queued && it.retryAt > 0 }
        if (n > 0) { mutate { l -> l.map { if (it.state == UploadState.Queued && it.retryAt > 0) it.copy(retryAt = 0L) else it } }; wake.trySend(Unit) }
        return n
    }

    /** False when the run should stop (offline or unauthorised). */
    private suspend fun processBatch(batch: List<QueueItem>): Boolean {
        val needSlots = batch.filter { it.slotUrl == null }
        if (needSlots.isNotEmpty()) {
            val answer = try {
                api.requestUploads(needSlots.map { it.request() })
            } catch (e: CancellationException) { throw e
            } catch (e: ApiError.StorageFull) {
                _usage.value = e.usedBytes to e.limitBytes
                setStates(needSlots.map { it.id }) { it.copy(state = UploadState.NoSpace, error = Txt.s(R.string.upload_err_no_space)) }
                stopAsFull()
                return true
            } catch (e: ApiError.Network) { offline = true; return false
            } catch (e: ApiError.Unauthorized) { return false
            } catch (e: ApiError.Quota) {   // R272: today's number of adds is used up: everything still waiting says so at once (a loop of calls would only repeat it); "Try again" tomorrow
                mutate { l -> l.map { if (it.state == UploadState.Queued && it.slotUrl == null) it.copy(state = UploadState.Failed, error = e.message) else it } }
                return true
            } catch (e: ApiError) {
                setStates(needSlots.map { it.id }) { it.copy(state = UploadState.Failed, error = e.message) }
                return true
            }
            _usage.value = answer.usedBytes to answer.limitBytes
            val byIndex = answer.uploads.associateBy { it.index }
            mutate { l ->
                l.map { item ->
                    val i = needSlots.indexOfFirst { it.id == item.id }
                    if (i < 0) item else {
                        val r = byIndex[i]
                        when (r?.status) {
                            SlotStatus.Upload -> if (r.url != null && r.id != null) item.copy(slotUrl = r.url, slotFields = r.fields, mediaId = r.id) else item.copy(state = UploadState.Failed, error = Txt.s(R.string.upload_err_no_address))
                            SlotStatus.Duplicate -> item.copy(state = UploadState.Duplicate, mediaId = r.duplicateOf)
                            SlotStatus.NoSpace -> item.copy(state = UploadState.NoSpace, error = Txt.s(R.string.upload_err_no_space))
                            else -> item.copy(state = UploadState.Failed, error = r?.reason ?: Txt.s(R.string.upload_err_rejected))
                        }
                    }
                }
            }
            // R272: the server fills the storage in order, so when the last photo of a batch did not fit the library is full: the photos still waiting are not asked for one by one (thousands of calls),
            // they are told so at once, and what was already uploaded stays. They come back with "Try again" once there is room.
            if (answer.uploads.firstOrNull { it.index == needSlots.size - 1 }?.status == SlotStatus.NoSpace) stopAsFull()
        }
        val ready = _items.value.filter { it.state == UploadState.Queued && it.slotUrl != null && it.id in batch.map { b -> b.id } }
        boundedMap(ready, concurrency) { _, item -> if (!paused && !cancelled) uploadOne(item) }
        return !offline
    }

    private suspend fun uploadOne(item: QueueItem) {
        setStates(listOf(item.id)) { it.copy(state = UploadState.Uploading) }
        val bytes = blobs.read(item.path)
        if (bytes == null) { setStates(listOf(item.id)) { it.copy(state = UploadState.Failed, error = Txt.s(R.string.upload_err_file_gone)) }; return }
        var last: ApiError = ApiError.Server
        for (attempt in 1..tries) {
            try {
                poster.post(item.slotUrl!!, item.slotFields.orEmpty(), bytes)
                // the prepared file stays until the batch is dismissed: the grid shows it as the photo's own local picture while the server prepares the thumbnail
                setStates(listOf(item.id)) { it.copy(state = UploadState.Done, error = null, slotUrl = null, slotFields = null, tries = 0, failSince = 0L, retryAt = 0L) }
                return
            } catch (e: CancellationException) { setStates(listOf(item.id)) { it.copy(state = UploadState.Queued) }; throw e
            } catch (e: ApiError) { last = e }
            if (attempt < tries) delay(backoffMillis(attempt))
        }
        if (last is ApiError.Network) offline = true
        // a refused or unreachable slot may have expired: a retry asks for a new one
        val net = last is ApiError.Network
        // R294: a hiccup of the server or a refused post (an expired link) is tried again by the app itself on the growing ladder, with a fresh slot; only an hour of them in a row (or another kind of refusal) is "failed"
        val d = if (net) null else UploadBackoff.decide(last is ApiError.Server || last is ApiError.Invalid, item.tries, item.failSince, clock(), jitter()) as? UploadBackoff.Decision.Retry
        if (d != null) { setStates(listOf(item.id)) { it.copy(state = UploadState.Queued, error = null, slotUrl = null, slotFields = null, mediaId = null, tries = d.failures, failSince = d.since, retryAt = d.atMillis) }; return }
        setStates(listOf(item.id)) { it.copy(state = if (net) UploadState.Queued else UploadState.Failed, error = if (net) null else last.message, slotUrl = if (net) it.slotUrl else null, slotFields = if (net) it.slotFields else null, retryAt = 0L) }
    }

    /** Every photo that has not been given a place yet waits as "no space" (nothing is sent for it). */
    private fun stopAsFull() = mutate { l -> l.map { if (it.state == UploadState.Queued && it.slotUrl == null) it.copy(state = UploadState.NoSpace, error = Txt.s(R.string.upload_err_no_space)) else it } }

    private fun setStates(ids: List<String>, f: (QueueItem) -> QueueItem) { val s = ids.toSet(); mutate { l -> l.map { if (it.id in s) f(it) else it } } }
}
