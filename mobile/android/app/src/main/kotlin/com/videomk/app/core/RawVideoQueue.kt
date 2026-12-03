package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.yield
import kotlinx.coroutines.Job
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.InputStream
import java.util.concurrent.atomic.AtomicBoolean

/** How often the screen's summary is rebuilt while work runs. */
private const val UI_MILLIS = 250L

/** The bulk answer's code for "too many big files for one answer: ask again" (nothing was reserved). */
private const val BATCH_FULL = "batch_full"

/** Refusals that hold for every video still waiting (the plan's number of videos, the library's space). R272. */
private val PLAN_FULL = setOf("library_videos_full", "storage_full")

/** Counters of the work a queue does (R284). */
class RawQueueStats { val mutations = java.util.concurrent.atomic.AtomicLong(); val saves = java.util.concurrent.atomic.AtomicLong(); val saveNanos = java.util.concurrent.atomic.AtomicLong() }

enum class RawPhase {
    /** Queued (no link yet), or has its link and waits for a place. */
    Waiting,
    /** Bytes are moving: a determinate ring. */
    Uploading,
    /** Everything arrived; the server is finishing (the tile settles by itself). */
    Processing,
    Ready, Duplicate, Failed;

    val active: Boolean get() = this == Waiting || this == Uploading || this == Processing
}

/**
 * One video on its way into My media. [uri] is the phone's own reference (read again for every part; nothing is copied). The slot ([plan], [etags], [serverId]) is kept so a
 * restart or a lost connection carries on from the last part that arrived. [item] (memory only) is the library's video once it is ready.
 */
data class RawItem(
    val id: String, val uri: String, val size: Long, val mime: String, val taken: String? = null, val sha: String? = null,
    val durationMs: Long? = null, val poster: String? = null, val hasAudio: Boolean = false,
    val phase: RawPhase = RawPhase.Waiting,
    val serverId: String? = null, val plan: RawPlan? = null, val slotAt: Long = 0L, val etags: Map<Int, String> = emptyMap(),
    /** Every byte is on the server: what is left is asking it to finish (also the whole of "Try again" after the server could not finish). */
    val uploaded: Boolean = false,
    val sent: Long = 0L, val reslots: Int = 0, val processingSince: Long = 0L,
    val failure: RawFailure? = null, val item: MediaPhoto? = null,
    /** The person chose "Add when on Wi-Fi": this video never uses mobile data. */
    val wifiOnly: Boolean = false,
    /** Memory only: a Wi-Fi-only video that waits because the connection is metered right now. */
    val held: Boolean = false,
    /** R253: a phone video for ONE Create (`transient: true`): hidden from My media. */
    val transient: Boolean = false,
    /** R253: the library item this video is, once it is ready (also for a duplicate: the item that was already there). Kept on the phone so a Create that waited for it can send it after a restart. */
    val libId: String? = null,
    /** R253: the server said the item is a transient copy (`transient: true` in its JSON): only then may a removal delete it from the server. A duplicate of a library video is never ours to delete. */
    val owned: Boolean = false,
    /** R294: failures in a row that the app tries again by itself, when the streak began, and when the next automatic try is due (0: none planned). Kept on the phone: a restart in the middle of a wait carries on. */
    val tries: Int = 0, val failSince: Long = 0L, val retryAt: Long = 0L,
    /** R296: where [taken] came from (`gallery` or `name`; none for the container's time) and its zone; and whether the capture time was looked for already (it is looked for once, right before the slot is asked for). */
    val src: String? = null, val tz: String? = null, val whenChecked: Boolean = false,
    /** R352: the approximate place read from the original (2 decimals); older saved queues have none. */
    val lat: Double? = null, val lon: Double? = null,
    /** R435: a smaller copy of this video is being made (memory only: a restart sends the original): the slot is not asked for and nothing is sent until [RawVideoQueue.finishPrep] or [RawVideoQueue.skipPrep]. */
    val prep: Boolean = false, val prepPercent: Int = 0,
    /** R435: what this video was before it was replaced by its smaller copy (the support field, the share of the wait the copy took), and the original's uri. Null: sent as it is. */
    val opt: OptimiseMeta? = null, val origUri: String? = null,
) {
    /** Waiting for its next automatic try (or for it to start): not failed, not for the person to act on. */
    val backingOff: Boolean get() = phase == RawPhase.Waiting && retryAt > 0
    private val sentPercent: Int get() = if (size <= 0) 0 else (sent * 100 / size).toInt().coerceIn(0, 100)
    /** One honest number: for a video that is made smaller first, the copy's making is the first share of the way (R435); for any other, the bytes sent. */
    val percent: Int get() = if (prep || opt != null) UploadOptimise.combinedPercent(opt?.share ?: 50, prepPercent, sentPercent, prep) else sentPercent
    fun toInit() = RawInit(size, mime, sha, taken, transient, src, tz, lat, lon, optimised = opt)

    fun toJson(): JsonObject = buildJsonObject {
        put("id", id); put("uri", uri); put("size", size); put("mime", mime)
        taken?.let { put("taken", it) }; sha?.let { put("sha", it) }; durationMs?.let { put("dur", it) }; poster?.let { put("poster", it) }
        src?.let { put("tsrc", it) }; tz?.let { put("tz", it) }; lat?.let { put("lat", it) }; lon?.let { put("lon", it) }; if (whenChecked) put("tw", true)   // R352 lat/lon. R296: new optional keys; an older build ignores them
        if (hasAudio) put("aud", true)
        if (wifiOnly) put("wifi", true)
        if (transient) put("tr", true); libId?.let { put("lib", it) }; if (owned) put("own", true)
        put("phase", phase.name); serverId?.let { put("sid", it) }; put("slot_at", slotAt)
        when (val p = plan) {
            is RawPlan.Post -> put("plan", buildJsonObject { put("type", "post"); put("url", p.url); put("fields", JsonObject(p.fields.mapValues { JsonPrimitive(it.value) })) })
            is RawPlan.Multipart -> put("plan", buildJsonObject { put("type", "multipart"); put("part_size", p.partSize); put("parts", buildJsonArray { p.parts.forEach { add(buildJsonObject { put("n", it.n); put("url", it.url); put("bytes", it.bytes) }) } }) })
            null -> {}
        }
        if (etags.isNotEmpty()) put("etags", JsonObject(etags.entries.associate { it.key.toString() to JsonPrimitive(it.value) }))
        if (uploaded) put("uploaded", true)
        put("sent", sent); put("reslots", reslots); if (processingSince > 0) put("proc_since", processingSince)
        failure?.let { f -> put("fail", f.problem.name); f.serverText?.let { put("fail_text", it) } }
        if (tries > 0) put("tries", tries); if (failSince > 0) put("fail_since", failSince); if (retryAt > 0) put("retry_at", retryAt)
        if (!prep) { opt?.let { put("opt", it.toJson()) }; origUri?.let { put("ouri", it) } }   // R435: new optional keys (an older build ignores them); a copy still being made is not saved: after a restart the original is sent
    }

    companion object {
        fun fromJson(o: JsonObject): RawItem {
            val plan = o.obj("plan")?.let { p ->
                when (p.str("type")) {
                    "post" -> p.str("url")?.let { RawPlan.Post(it, p.obj("fields")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { x -> x.isString }?.let { x -> k to x.content } }?.toMap() ?: emptyMap()) }
                    "multipart" -> RawPlan.Multipart(p.num("part_size")?.toLong() ?: 0L, p.arr("parts")?.mapNotNull { e -> e.asObject()?.let { q -> q.int("n")?.let { n -> q.str("url")?.let { u -> RawPartLink(n, u, q.num("bytes")?.toLong() ?: 0L) } } } }.orEmpty())
                    else -> null
                }
            }
            return RawItem(
                id = o.requireString("id"), uri = o.requireString("uri"), size = o.num("size")?.toLong() ?: 0L, mime = o.str("mime") ?: "video/mp4", taken = o.str("taken"), sha = o.str("sha"),
                durationMs = o.num("dur")?.toLong(), poster = o.str("poster"), hasAudio = o.bool("aud") ?: false, wifiOnly = o.bool("wifi") ?: false, transient = o.bool("tr") ?: false, libId = o.str("lib"), owned = o.bool("own") ?: false,
                phase = runCatching { RawPhase.valueOf(o.str("phase") ?: "Waiting") }.getOrDefault(RawPhase.Waiting),
                serverId = o.str("sid"), plan = plan, slotAt = o.num("slot_at")?.toLong() ?: 0L,
                etags = o.obj("etags")?.mapNotNull { (k, v) -> k.toIntOrNull()?.let { n -> (v as? JsonPrimitive)?.takeIf { x -> x.isString }?.let { x -> n to x.content } } }?.toMap() ?: emptyMap(),
                uploaded = o.bool("uploaded") ?: false, sent = o.num("sent")?.toLong() ?: 0L, reslots = o.int("reslots") ?: 0, processingSince = o.num("proc_since")?.toLong() ?: 0L,
                failure = o.str("fail")?.let { n -> runCatching { RawProblem.valueOf(n) }.getOrNull()?.let { RawFailure(it, o.str("fail_text")) } },
                tries = o.int("tries") ?: 0, failSince = o.num("fail_since")?.toLong() ?: 0L, retryAt = o.num("retry_at")?.toLong() ?: 0L,
                src = o.str("tsrc"), tz = o.str("tz"), whenChecked = o.bool("tw") ?: false, lat = o.num("lat"), lon = o.num("lon"),
                opt = OptimiseMeta.fromJson(o.obj("opt")), origUri = o.str("ouri"),
            )
        }
    }
}

/** What the one status line says: "Adding 25 videos, 7 done". [total] and [done] count the whole batch, even after finished tiles handed over to the grid. */
data class RawBatch(val total: Int, val done: Int, val failed: Int, val duplicates: Int, val active: Boolean, val held: Int = 0) {
    companion object { val EMPTY = RawBatch(0, 0, 0, 0, false) }
}

/** The phone's file, read again for every part. [length] is what was said when it was picked. */
interface RawSource {
    val length: Long
    /** A stream positioned at [offset]. Throws when the file is gone. */
    fun open(offset: Long): InputStream
}

fun interface RawSources { fun open(item: RawItem): RawSource? }

/** The storage refused the bytes (HTTP 4xx): the link has expired or was never valid. A fresh link is asked for. */
class RawUploadRefused : Exception()

/**
 * The phone's file could not be read any more (deleted, moved, or the grant that came with the picker is gone).
 * R286: an [java.io.IOException], on purpose. It is thrown inside an OkHttp request body, which OkHttp runs on its own dispatcher thread: any other exception type
 * is re-thrown there after the call is cancelled, nobody can catch it, and the whole app dies (the owner's "opens for 2 seconds and closes", every time, while such a video waits in the queue).
 * An IOException is handed to the caller instead, and the queue marks that one video "file gone".
 */
class RawSourceGone : java.io.IOException()

interface RawUploader {
    /** One presigned POST: the fields first, the file last. [progress] gets the bytes sent so far. Throws [ApiError.Network], [RawUploadRefused], [RawSourceGone]. */
    suspend fun post(url: String, fields: Map<String, String>, contentType: String, source: RawSource, progress: (Long) -> Unit)
    /** One presigned PUT of [length] bytes from [offset]; returns the `ETag` header. Same failures as [post]. */
    suspend fun putPart(url: String, source: RawSource, offset: Long, length: Long, progress: (Long) -> Unit): String
}

/**
 * The queue of videos going into My media. Pure logic over ports ([MediaApi], [RawUploader], [RawSources], [QueueStorage]), so every rule is tested without a phone.
 *  - slots are asked for in bulks of up to 50, one answer per video; a refused one fails ALONE, the others go on;
 *  - [parallel] videos go up at a time, one part at a time each; each is completed the moment it has arrived;
 *  - one poll call (every 2 s) follows every video the server is working on;
 *  - the state is saved at every step: a restart carries on from the last part that arrived (`parts_done` from the server fills in what the phone lost);
 *  - nothing is ever dropped silently: a failed video stays with its own sentence until Try again or Remove.
 */
class RawVideoQueue(
    private val api: MediaApi, private val storage: QueueStorage, private val sources: RawSources, private val uploader: RawUploader,
    private val hasher: suspend (RawItem) -> String? = { null },
    /** R271: the sampled fingerprint of a video too big to hash in full (reads 12 MiB): sent as its same-file key, so a known big video is never uploaded. */
    private val fingerprinter: suspend (RawItem) -> String? = { null },
    /** R296: when the video was filmed ([VideoWhen]): asked ONCE per video, one at a time, right before its slot is asked for (never at the pick, never for the whole list at once). Null: no time; any failure is "no time", never a failed upload. */
    private val filmed: suspend (RawItem) -> VideoWhen? = { null },
    private val wait: suspend (Long) -> Unit = { delay(it) }, private val now: () -> Long = System::currentTimeMillis,
    private val parallel: Int = RawVideoRules.PARALLEL, private val tries: Int = 3, private val backoffMillis: (Int) -> Long = { jitteredBackoff(it) },
    private val batchSize: Int = RawVideoRules.BATCH,
    /** Is the connection metered (mobile data) right now? Videos the person chose to add on Wi-Fi only wait while it is. */
    private val metered: () -> Boolean = { false },
    /** Keeps the measured upload speed (for the time estimate before a big add). */
    private val speed: SpeedStore? = null,
    /** R253: finished videos stay in the saved state (with their library id) until [acknowledge]d: a Create that is waiting for one finds it again after the app was killed. */
    private val keepDone: Boolean = false,
    /** R272: a queue of thousands is saved at most this often (0 = at every change); [flush] writes what is waiting. */
    private val saveEveryMillis: Long = 0L,
    /** R284: how hard the queue may work right now (heat, low battery, battery saver, mobile data): uploads at once, or hold. Asked before every upload is started. */
    private val pace: () -> RawPace = { RawPace.FULL },
    /** R284: the saved queue as an append-only journal (only what changed is written; [storage] is then read once, to move an old whole-file save over). With an [io] executor the writes happen there, batched, never on the caller's thread. */
    private val journal: QueueJournal? = null,
    private val io: java.util.concurrent.ScheduledExecutorService? = null,
    /** R294: the random number (0..1) that spreads the automatic waits. */
    private val jitter: () -> Double = { Math.random() },
) {
    /** The largest file the server takes (the summary's `max_file_bytes` when known). A bigger pick fails at once, with no call. */
    @Volatile var maxBytes: Long = RawVideoRules.DEFAULT_MAX_FILE_BYTES
    /** R253: the longest video the server can use (`whole_file_limits.max_seconds`); a longer one fails at once, with the plain words and no call. */
    @Volatile var maxSeconds: Int = RawVideoRules.DEFAULT_MAX_SECONDS
    /** R253: told when a video leaves the queue by [remove] or [clear] (the controller deletes a transient copy from the server then). */
    @Volatile var discard: ((RawItem) -> Unit)? = null
    private val lock = Any()
    /** R284: how much work the queue does, for the perf report and the tests: state changes, saves, the time the saves took. */
    val stats = RawQueueStats()
    private val _items = MutableStateFlow<List<RawItem>>(emptyList())
    val items: StateFlow<List<RawItem>> = _items.asStateFlow()
    private val _batch = MutableStateFlow(RawBatch.EMPTY)
    val batch: StateFlow<RawBatch> = _batch.asStateFlow()
    private var batchTotal = 0
    private var batchDone = 0
    private var batchDuplicates = 0
    private var batchBytes = 0L
    private var doneBytes = 0L
    private val kick = AtomicBoolean(false)
    @Volatile private var running = false
    /** Bytes sent so far by each video that is uploading: one volatile write per chunk, nothing else. The list the screen watches is NOT touched by a chunk (146 state changes a second before). */
    private val liveSent = ConcurrentHashMap<String, Long>()
    @Volatile var paused = false
        private set
    /** The uploads that are in flight right now: [pause] cancels them (what arrived is kept) so it takes effect at once. */
    @Volatile private var activeWave: Job? = null
    private val _ui = MutableStateFlow(RawUi.EMPTY)
    /** The small summary for the screen: at most about four updates a second while work runs. */
    val ui: StateFlow<RawUi> = _ui.asStateFlow()
    /** Videos that finished and are waiting to be handed over (the controller takes them every quarter second and calls [acknowledge]). */
    private val finishedBuf = ArrayList<RawItem>()
    @Volatile var onFinished: ((List<RawItem>) -> Unit)? = null
    @Volatile private var lastPace: RawPace = RawPace.FULL
    /** R294: wakes the wait for the next automatic try (Try now, the connection back, Pause, Cancel all): the wait is ONE sleep, never a poll. */
    private val wake = kotlinx.coroutines.channels.Channel<Unit>(kotlinx.coroutines.channels.Channel.CONFLATED)
    private val dirtyIds = LinkedHashSet<String>()
    private val removedIds = LinkedHashSet<String>()

    init {
        val loaded = loadSaved()
        val m = metered()
        _items.value = loaded.map { if (it.phase == RawPhase.Uploading) it.copy(phase = RawPhase.Waiting) else it }.map { x -> if (x.wifiOnly && x.phase == RawPhase.Waiting && m) x.copy(held = true) else x }
        batchTotal = _items.value.size
        batchBytes = _items.value.sumOf { it.size }
        publish(); publishUi()
    }

    private fun loadSaved(): List<RawItem> {
        val j = journal
        if (j != null) {
            val fromJournal = runCatching { j.load() }.getOrDefault(emptyList())
            if (fromJournal.isNotEmpty() || j.lineCount > 0) return fromJournal
            return runCatching { j.migrate(storage.load()) }.getOrDefault(emptyList())   // the first start after the update: the old file moves into the journal
        }
        return runCatching { storage.load()?.let { parseObject(it).arr("items")?.mapNotNull { e -> e.asObject()?.let { o -> runCatching { RawItem.fromJson(o) }.getOrNull() } } } }.getOrNull().orEmpty()
    }

    private var lastSave = 0L
    private var saveDirty = false

    /** Writes the saved state now if a change is waiting to be written (on the caller's thread: used when pausing and when a run ends). */
    fun flush() { if (journal != null) flushJournal() else synchronized(lock) { if (saveDirty) saveNow() } }

    private fun save() {   // call with [lock] held
        if (journal != null) { requestFlush(); return }
        val t = now()
        if (saveEveryMillis > 0 && t - lastSave < saveEveryMillis) { saveDirty = true; return }
        saveNow()
    }

    private fun saveNow() {
        lastSave = now(); saveDirty = false
        val t0 = System.nanoTime()
        runCatching { storage.save(JsonObject(mapOf("items" to JsonArray(_items.value.filter { persistable(it) }.map { it.toJson() }))).toString()) }
        stats.saves.incrementAndGet(); stats.saveNanos.addAndGet(System.nanoTime() - t0)
    }

    private fun persistable(it: RawItem) = keepDone || (it.phase != RawPhase.Ready && it.phase != RawPhase.Duplicate)

    private val flushScheduled = AtomicBoolean(false)

    /** Journal mode: with an executor the write is batched there (at most once per [saveEveryMillis]), without one it is done now (tests). */
    private fun requestFlush() {
        val e = io
        if (e == null) { if (saveEveryMillis == 0L || now() - lastSave >= saveEveryMillis) flushJournal() else saveDirty = true; return }
        if (flushScheduled.compareAndSet(false, true)) {
            val wait = (saveEveryMillis - (now() - lastSave)).coerceAtLeast(0)
            runCatching { e.schedule({ flushScheduled.set(false); flushJournal() }, wait, java.util.concurrent.TimeUnit.MILLISECONDS) }.onFailure { flushScheduled.set(false) }
        }
    }

    /** Writes only the videos that changed since the last write, from an immutable snapshot of the list (the lock is held only to swap the two small sets). Never on the main thread in the app. */
    private fun flushJournal() {
        val j = journal ?: return
        val snap: List<RawItem>; val changedIds: Set<String>; val gone: Set<String>
        synchronized(lock) {
            lastSave = now(); saveDirty = false
            if (dirtyIds.isEmpty() && removedIds.isEmpty()) return
            snap = _items.value; changedIds = LinkedHashSet(dirtyIds); gone = LinkedHashSet(removedIds); dirtyIds.clear(); removedIds.clear()
        }
        val t0 = System.nanoTime()
        val changed = ArrayList<RawItem>(changedIds.size); val drop = ArrayList<String>(gone)
        for (x in snap) if (x.id in changedIds) { if (persistable(x)) changed += x else drop += x.id }
        runCatching { j.write(changed, drop, snap.count { persistable(it) }) { snap.filter { persistable(it) } } }
        stats.saves.incrementAndGet(); stats.saveNanos.addAndGet(System.nanoTime() - t0)
    }

    /** What changed between two lists (by instance): the new and changed videos are written, the vanished ones are removed from the journal. Call with [lock] held. */
    private fun trackChanges(old: List<RawItem>, new: List<RawItem>) {
        val oldById = HashMap<String, RawItem>(old.size * 2)
        for (o in old) oldById[o.id] = o
        for (n in new) { val o = oldById.remove(n.id); if (o == null || o !== n) { dirtyIds.add(n.id); removedIds.remove(n.id) } }
        for (id in oldById.keys) { removedIds.add(id); dirtyIds.remove(id) }
    }

    private fun mutate(persist: Boolean = true, f: (List<RawItem>) -> List<RawItem>) {
        stats.mutations.incrementAndGet()
        synchronized(lock) {
            val m by lazy(LazyThreadSafetyMode.NONE) { metered() }   // asked only when a video is Wi-Fi-only (it was a binder call at every change)
            val before = _items.value
            _items.update { l -> f(l).map { x -> val h = x.wifiOnly && x.phase == RawPhase.Waiting && m; if (x.held == h) x else x.copy(held = h) } }
            if (_items.value.isEmpty()) { batchTotal = 0; batchDone = 0; batchDuplicates = 0; batchBytes = 0L; doneBytes = 0L }
            if (persist) { if (journal != null) trackChanges(before, _items.value); save() }
        }
        publish()
        if (!running) publishUi()
    }

    private fun publish() {
        val l = _items.value
        _batch.value = RawBatch(maxOf(batchTotal, l.size), batchDone, l.count { it.phase == RawPhase.Failed }, batchDuplicates, l.any { it.phase.active && !it.held }, l.count { it.held })
    }

    /** The screen's summary (one pass over the list; called at most about four times a second while it runs, and at once when nothing runs). */
    private fun publishUi() {
        val l = _items.value
        var waiting = 0; var uploading = 0; var processing = 0; var failed = 0; var held = 0; var sent = 0L; var retrying = 0; var retryAt = 0L
        val failedBy = HashMap<RawProblem, Int>(); val failedText = HashMap<RawProblem, String>()
        val up = ArrayList<RawItem>(); val proc = ArrayList<RawItem>(); val next = ArrayList<RawItem>()
        for (x in l) when (x.phase) {
            RawPhase.Uploading -> { uploading++; sent += liveSent[x.id] ?: x.sent; up += x }
            RawPhase.Processing -> { processing++; sent += x.size; if (proc.size < RawUi.STRIP) proc += x }
            RawPhase.Waiting -> { if (x.held) held++ else { waiting++; if (x.retryAt > 0) { retrying++; if (retryAt == 0L || x.retryAt < retryAt) retryAt = x.retryAt } }; sent += x.sent; if (!x.held && next.size < RawUi.STRIP) next += x }
            RawPhase.Failed -> { failed++; sent += x.sent; val f = x.failure ?: RawFailure(RawProblem.Other); failedBy.merge(f.problem, 1, Int::plus); if (f.problem !in failedText) failedText[f.problem] = f.text() }
            RawPhase.Ready, RawPhase.Duplicate -> sent += x.size
        }
        val strip = ArrayList<RawStripItem>(RawUi.STRIP)
        for (x in up + proc + next) { if (strip.size >= RawUi.STRIP) break; strip += RawStripItem(x.id, x.phase, if (x.size <= 0) 0 else ((liveSent[x.id] ?: x.sent) * 100 / x.size).toInt().coerceIn(0, 100), x.poster, x.durationMs, x.held) }
        val p = lastPace
        _ui.value = RawUi(
            total = maxOf(batchTotal, l.size), done = batchDone, duplicates = batchDuplicates, failed = failed, waiting = waiting, uploading = uploading, processing = processing, held = held,
            paused = paused, active = l.any { it.phase.active && !it.held } && !paused, retrying = retrying, retryAt = retryAt,
            bytesSent = doneBytes + sent, bytesTotal = maxOf(batchBytes, doneBytes + sent),
            pace = if (p.hold || p.reason != null) p.reason else null, strip = strip,
            failures = failedBy.entries.sortedByDescending { it.value }.map { RawFailureGroup(it.key, failedText[it.key] ?: "", it.value) },
        )
    }

    private fun get(id: String) = _items.value.firstOrNull { it.id == id }
    private fun set(id: String, persist: Boolean = true, f: (RawItem) -> RawItem) = mutate(persist) { l -> l.map { if (it.id == id) f(it) else it } }

    // ---- what the screen asks for

    /** New videos: each one is a waiting tile at once. */
    fun enqueue(input: List<RawItem>) {
        if (input.isEmpty()) return
        // a file over the true maximum fails at once, with the plain words and no call to the server (it stays as a card until Remove)
        val limit = maxBytes
        val longest = maxSeconds * 1000L
        val list = input.map {
            when {
                it.size > limit -> it.copy(phase = RawPhase.Failed, failure = RawFailure(RawProblem.TooBig, RawWords.tooBig(it.size, limit)))
                it.transient && (it.durationMs ?: 0L) > longest -> it.copy(phase = RawPhase.Failed, failure = RawFailure(RawProblem.TooLong, RawWords.tooLong((it.durationMs ?: 0L) / 1000, maxSeconds)))
                else -> it
            }
        }
        synchronized(lock) { if (_items.value.none { it.phase.active || it.phase == RawPhase.Failed }) { batchTotal = 0; batchDone = 0; batchDuplicates = 0; batchBytes = 0L; doneBytes = 0L }; batchTotal += list.size; batchBytes += list.sumOf { it.size } }
        mutate { it + list }
        kick.set(true)
    }

    // ---- R435: a smaller copy of a video attached to ONE Create. The tile is there at once (as always); while the copy is made the video is "preparing": no slot is asked for and nothing is sent.

    /** A copy of [id] is about to be made: the tile shows the copy's progress as the first [meta].share percent of the way. False when the video is gone or no longer waiting. */
    fun beginPrep(id: String, meta: OptimiseMeta): Boolean {
        val x = get(id) ?: return false
        if (x.phase != RawPhase.Waiting || x.plan != null || x.uploaded || x.serverId != null) return false   // already on its way: it is sent as it is
        set(id, persist = false) { it.copy(prep = true, prepPercent = 0, opt = meta, origUri = it.uri) }
        return true
    }

    /** How far the copy is (0..100). Memory only: no save, at most the progress the screen shows. */
    fun prepProgress(id: String, percent: Int) { if (get(id)?.prep == true) set(id, persist = false) { it.copy(prepPercent = percent.coerceIn(0, 100)) } }

    /** The copy is made: from now on THIS file is the video (its size, its type; its hash is worked out on it). The original's uri stays in [RawItem.origUri]. Sending starts. */
    fun finishPrep(id: String, uri: String, size: Long, mime: String = "video/mp4") {
        val x = get(id) ?: return
        if (!x.prep) return
        synchronized(lock) { batchBytes += size - x.size }
        set(id) { it.copy(prep = false, prepPercent = 100, uri = uri, size = size, mime = mime, sha = null, sent = 0L) }
        kick.set(true)
    }

    /** No copy (the decision said skip, the copy failed, was too slow or was cancelled): the original is sent, exactly as before. Safe to call at any time. */
    fun skipPrep(id: String) {
        val x = get(id) ?: return
        if (!x.prep && x.opt == null) return
        set(id) { it.copy(prep = false, prepPercent = 0, opt = null, origUri = null) }
        kick.set(true)
    }

    /**
     * The smaller copy cannot be read any more (the system cleared it): the ORIGINAL is sent instead, from the start, as a new slot. True when there was a copy to give up (the caller then does not fail the video);
     * false when the video was never a copy (a real "file gone": the original itself is missing).
     */
    private fun revertCopy(id: String): Boolean {
        val x = get(id) ?: return false
        val meta = x.opt ?: return false
        val orig = x.origUri ?: return false
        synchronized(lock) { batchBytes += meta.origBytes - x.size }
        set(id) { it.copy(phase = RawPhase.Waiting, uri = orig, size = meta.origBytes, sha = null, serverId = null, plan = null, uploaded = false, etags = emptyMap(), sent = 0L, opt = null, origUri = null, prep = false, failure = null) }
        liveSent.remove(id); kick.set(true)
        return true
    }

    /** The phone's own poster and length for a waiting tile (found after the tile appeared). */
    fun annotate(id: String, poster: String?, durationMs: Long?, hasAudio: Boolean) { if (get(id) != null) set(id) { it.copy(poster = poster ?: it.poster, durationMs = durationMs ?: it.durationMs, hasAudio = hasAudio) } }

    /** True while [run] is going (the screen's service and the system's worker ask, so only one of them drives the queue). */
    val isRunning: Boolean get() = running

    /** Something can move now (a video held for Wi-Fi is not work: it waits for the connection, not for a call). */
    fun hasWork(): Boolean = !paused && _items.value.any { it.phase.active && !it.held }

    /** The connection changed (Wi-Fi came or went): videos held for Wi-Fi are looked at again. */
    fun networkChanged() { mutate(persist = false) { it }; if (_items.value.any { it.wifiOnly && it.phase == RawPhase.Waiting && !it.held }) kick.set(true) }

    /** The measured upload speed in bytes per second, when this phone has measured one. */
    fun observedSpeed(): Double? = speed?.load()

    /** Changes the choice for videos still waiting ("Add now" on mobile data lets a held one go). */
    fun setWifiOnly(id: String, on: Boolean) { set(id) { it.copy(wifiOnly = on) }; kick.set(true) }

    /** Try again on one failed video: it carries on from where it stopped (a fresh link when the old one is old). */
    fun retry(id: String) {
        val it = get(id) ?: return
        val f = it.failure ?: return
        if (it.phase != RawPhase.Failed || !f.problem.retry) return
        set(id) { x -> x.copy(phase = RawPhase.Waiting, failure = null, plan = x.plan?.takeIf { now() - x.slotAt < RawVideoRules.LINK_FRESH_MILLIS }, processingSince = 0L, tries = 0, failSince = 0L, retryAt = 0L) }
        kick.set(true)
    }

    /** R294: "Try now" ([id] null: every video that is waiting for its next automatic try): the wait is skipped and the try starts at once (the pace and Wi-Fi rules still apply). Returns how many. */
    fun tryNow(id: String? = null): Int {
        val ids = _items.value.filter { it.backingOff && (id == null || it.id == id) }.mapTo(HashSet()) { it.id }
        if (ids.isEmpty()) return 0
        mutate { l -> l.map { if (it.id in ids) it.copy(retryAt = 0L) else it } }
        kick.set(true); wake.trySend(Unit)
        return ids.size
    }

    /** Try again on every failed video that can be retried ([problem] null: all of them; else only that problem). Returns how many were put back. */
    fun retryAll(problem: RawProblem? = null): Int {
        val ids = _items.value.filter { it.phase == RawPhase.Failed && it.failure?.problem?.retry == true && (problem == null || it.failure?.problem == problem) }.map { it.id }
        ids.forEach { retry(it) }
        return ids.size
    }

    /** R284: Remove on a group of failures: every failed video of this kind leaves ([problem] null: all failed ones). Returns how many. */
    fun removeFailed(problem: RawProblem? = null): Int {
        val gone = _items.value.filter { it.phase == RawPhase.Failed && (problem == null || it.failure?.problem == problem) }
        if (gone.isEmpty()) return 0
        val ids = gone.mapTo(HashSet()) { it.id }
        mutate { l -> l.filter { it.id !in ids } }
        gone.forEach { runCatching { discard?.invoke(it) } }
        return gone.size
    }

    /** The connection came back: videos that failed only for want of it carry on by themselves. */
    fun retryOffline(): Int = retryAll(RawProblem.Offline) + tryNow()

    /** Takes one video out (a failed one, or one still waiting). */
    fun remove(id: String) { val gone = get(id); liveSent.remove(id); mutate { l -> l.filter { it.id != id } }; gone?.let { runCatching { discard?.invoke(it) } } }

    /** The grid showed these (ready or already there): their tiles go. */
    fun acknowledge(ids: Collection<String>) {
        if (ids.isEmpty()) return
        val s = ids.toSet()
        synchronized(lock) { doneBytes += _items.value.filter { it.id in s && (it.phase == RawPhase.Ready || it.phase == RawPhase.Duplicate) }.sumOf { it.size } }
        mutate { l -> l.filterNot { it.id in s && (it.phase == RawPhase.Ready || it.phase == RawPhase.Duplicate) } }
    }

    /** Everything goes (account deletion, sign-out). */
    fun clear() { val all = _items.value; liveSent.clear(); mutate { emptyList() }; all.forEach { runCatching { discard?.invoke(it) } } }

    /** R284: stop sending, now. Videos that are uploading go back to waiting (what arrived is kept); the run ends at its next look. The caller cancels the running job to make it immediate. */
    fun pause() { paused = true; activeWave?.cancel(); wake.trySend(Unit); liveSent.clear(); flush(); publishUi() }

    /** R284: carry on after [pause]. */
    fun unpause() { paused = false; kick.set(true); publishUi() }

    /** R284: "Cancel all": every video that has not been sent (waiting, uploading, failed) is taken out in one step; the ones the server is already finishing carry on. Returns how many left. */
    fun cancelAll(): Int {
        activeWave?.cancel()
        val gone = _items.value.filter { it.phase == RawPhase.Waiting || it.phase == RawPhase.Uploading || it.phase == RawPhase.Failed }
        if (gone.isEmpty()) return 0
        val ids = gone.mapTo(HashSet()) { it.id }
        paused = false; liveSent.clear(); wake.trySend(Unit)
        mutate { l -> l.filter { it.id !in ids } }
        gone.forEach { runCatching { discard?.invoke(it) } }
        return gone.size
    }

    /** Hands the videos that finished since the last look to [onFinished] (the controller gives their phone grants back, passes the library items to the grid and acknowledges them). */
    private fun drainFinished() {
        val hook = onFinished ?: return
        val batch = synchronized(lock) { if (finishedBuf.isEmpty()) return; ArrayList(finishedBuf).also { finishedBuf.clear() } }
        runCatching { hook(batch) }
    }

    // ---- the work

    /** Runs until nothing is waiting, uploading or being finished by the server. A second call while running only asks the first to look again. Safe to call at any time. */
    suspend fun run() {
        kick.set(true)
        while (true) {
            synchronized(lock) { if (running) return; running = true }
            try { while (kick.getAndSet(false)) cycle() } finally { synchronized(lock) { running = false }; flush(); drainFinished(); publishUi() }
            if (!kick.get()) return
        }
    }

    private suspend fun cycle() = coroutineScope {
        val uploadsDone = AtomicBoolean(false)
        val poller = launch { pollLoop(uploadsDone) }
        // the screen's summary and the hand-over of finished videos: a quarter of a second apart, however many chunks arrived in between
        val ticker = launch { while (true) { delay(UI_MILLIS); publishUi(); drainFinished() } }
        try { uploadLoop() } finally { uploadsDone.set(true) }
        poller.join()
        ticker.cancel()
        // R294: the poll can hand a video back for an automatic retry (the server did not finish in time): the run looks again, it never ends with a video waiting for its next try
        if (!paused && _items.value.any { it.backingOff && !it.held }) kick.set(true)
    }

    private suspend fun uploadLoop() {
        while (true) {
            if (paused) return
            if (!slotPass()) return
            val t = now()
            val ready = _items.value.filter { it.phase == RawPhase.Waiting && !it.held && !it.prep && it.retryAt <= t && (it.plan != null || it.uploaded) }
            if (ready.isEmpty()) {
                if (_items.value.any { it.phase == RawPhase.Waiting && !it.held && !it.prep && it.retryAt <= t }) continue
                // R294: only videos waiting for their next automatic try are left: ONE sleep until the first is due (Try now, the connection back, Pause and Cancel all wake it)
                val due = _items.value.filter { it.phase == RawPhase.Waiting && !it.held && !it.prep && it.retryAt > t }.minOfOrNull { it.retryAt } ?: return
                sleepUntil(due); continue
            }
            uploadWave(ready)
        }
    }

    /**
     * Sends [ready] with at most [parallel] videos at once, fewer (or none) when the phone is hot or low on battery ([pace] is asked before every video is started). While this window goes up, the next
     * videos are hashed (one at a time) and given their links, so the uploads never wait for the hashing and never more than [RawVideoRules.SLOTS_AHEAD] videos are prepared ahead.
     */
    private suspend fun uploadWave(ready: List<RawItem>) = coroutineScope {
        val waveDone = AtomicBoolean(false)
        // woken when an upload ends (a place freed) and when the wave is over; no timer, nothing spins while uploads are slow
        val kickAhead = kotlinx.coroutines.channels.Channel<Unit>(kotlinx.coroutines.channels.Channel.CONFLATED)
        val ahead = launch { while (!waveDone.get()) { if (!paused) slotPass(); kickAhead.receive() } }
        val next = java.util.concurrent.atomic.AtomicInteger(0)
        val wave = launch {
            coroutineScope {
                repeat(parallel) { k ->
                    launch {
                        while (true) {
                            if (paused) return@launch
                            val p = pace(); lastPace = p
                            if (p.hold || k >= p.parallel) { if (next.get() >= ready.size) return@launch; wait(1000); yield(); continue }
                            val i = next.getAndIncrement()
                            if (i >= ready.size) return@launch
                            uploadOne(ready[i].id)
                            kickAhead.trySend(Unit)
                        }
                    }
                }
            }
        }
        activeWave = wave
        try { wave.join() } finally { activeWave = null; waveDone.set(true); kickAhead.trySend(Unit) }
        ahead.join()
    }

    private var stalledPasses = 0

    /** One sleep until [atMillis], cut short by [wake]. Uses the injected [wait], so tests run in virtual time. */
    private suspend fun sleepUntil(atMillis: Long) = coroutineScope {
        wake.tryReceive()   // an old wake-up is not for this sleep
        val sleep = launch { wait((atMillis - now()).coerceAtLeast(1L)) }
        val cut = launch { wake.receive(); sleep.cancel() }
        sleep.join(); cut.cancel()
    }

    /** Asks for the links of every video that has none, up to 50 at a time. False when the session is over (nothing more can be done). A video that already has a server id gets fresh links for
     *  the SAME slot (no new slot, no hash of a multi-GB file). */
    private suspend fun slotPass(): Boolean {
        val t0 = now()
        val waiting = _items.value.filter { it.phase == RawPhase.Waiting && !it.held && !it.prep && it.retryAt <= t0 && it.plan == null && !it.uploaded }
        val ahead0 = _items.value.count { it.phase == RawPhase.Waiting && !it.held && !it.prep && (it.plan != null || it.uploaded) }
        for (it in waiting.filter { it.serverId != null }.take(maxOf(0, RawVideoRules.SLOTS_AHEAD - ahead0))) {   // R272: after a restart the links of thousands are renewed a window at a time
            if (!refreshLinks(it.id) && get(it.id)?.serverId != null && get(it.id)?.phase == RawPhase.Waiting) fail(it.id, RawFailure(RawProblem.Offline))
        }
        // R272: slots (and the hashing that comes before them) are asked for a window at a time, never for the whole list: 2,000 videos must not be read and reserved before the first one goes up
        val ahead = _items.value.count { it.phase == RawPhase.Waiting && !it.held && !it.prep && (it.plan != null || it.uploaded) }
        // refill only when the window is half empty (R284: one call for about 15 videos, not one for every three that finished)
        val need = if (ahead > RawVideoRules.SLOTS_AHEAD / 2) emptyList() else _items.value.filter { it.phase == RawPhase.Waiting && !it.held && !it.prep && it.retryAt <= t0 && it.plan == null && !it.uploaded && it.serverId == null }.take(maxOf(0, RawVideoRules.SLOTS_AHEAD - ahead))
        var gotSlot = false
        var again = 0
        var planFull: RawFailure? = null
        for (chunk in need.chunked(batchSize)) {
            val hashed = ArrayList<RawItem>(chunk.size)   // one file is read at a time (R284: three at once kept three big reads and three uploads fighting for the same flash)
            for (c in chunk) { if (paused) return true; withHash(c)?.let { x -> hashed += withFilmed(x) } }
            if (hashed.isEmpty()) continue
            val live = hashed.distinctBy { it.sha ?: it.id }   // R271: the same file picked twice in one add is asked for once; the second one is "already there" as soon as the first has an id
            val answers = try { api.rawInit(live.map { it.toInit() }) }
            catch (e: CancellationException) { throw e }
            catch (e: ApiError.Unauthorized) { return false }
            catch (e: Exception) { live.forEach { fail(it.id, failureOf(e)) }; continue }
            live.forEachIndexed { i, it ->
                when (val a = answers.getOrNull(i)) {
                    is RawSlot.Upload -> { gotSlot = true; set(it.id) { x -> x.copy(serverId = a.id, plan = a.plan, slotAt = now(), etags = a.done, uploaded = false, sent = sentOf(a), retryAt = 0L) } }
                    is RawSlot.Duplicate -> { gotSlot = true; done(it.id, RawPhase.Duplicate, a.item) }
                    is RawSlot.Processing -> { gotSlot = true; set(it.id) { x -> x.copy(serverId = a.id, uploaded = true, plan = null, phase = RawPhase.Processing, processingSince = now(), sent = x.size) } }
                    is RawSlot.Failed -> { gotSlot = true; set(it.id) { x -> x.copy(serverId = a.id, uploaded = true, plan = null, sent = x.size) } }   // the file is there: only "finish" again
                    is RawSlot.Refused -> if (a.code == BATCH_FULL) again++   // too many big links for one answer: it stays waiting and is asked again in the next pass (nothing was reserved)
                                          else { gotSlot = true; fail(it.id, RawFailure(RawProblem.ofCode(a.code), a.message)); if (a.code in PLAN_FULL) planFull = RawFailure(RawProblem.ofCode(a.code), a.message) }
                    null -> { gotSlot = true; fail(it.id, RawFailure(RawProblem.Other)) }
                }
            }
            planFull?.let { f ->   // R272: the plan's video count or the library's space is reached: the videos still waiting say so at once, and nothing more is asked for them (what is uploaded stays)
                _items.value.filter { it.phase == RawPhase.Waiting && it.plan == null && !it.uploaded && it.serverId == null }.forEach { x -> fail(x.id, f) }
                return true
            }
            for (twin in hashed.filter { t -> live.none { it.id == t.id } }) {
                val first = live.first { it.sha == twin.sha }.id
                val lid = get(first)?.let { f -> f.libId ?: f.serverId }
                if (lid == null) { if (get(first)?.phase != RawPhase.Waiting) fail(twin.id, RawFailure(RawProblem.Other)); continue }   // still waiting (asked again next pass): so does its twin
                set(twin.id) { x -> x.copy(phase = RawPhase.Duplicate, failure = null, sent = x.size, libId = lid, sha = twin.sha) }
                synchronized(lock) { batchDuplicates++; if (onFinished != null) get(twin.id)?.let { finishedBuf += it } }
                publish()
            }
        }
        // the server always lets the first big file of a bulk through; this only stops a fault from looping for ever
        stalledPasses = if (again > 0 && !gotSlot) stalledPasses + 1 else 0
        if (stalledPasses >= 3) { stalledPasses = 0; _items.value.filter { it.phase == RawPhase.Waiting && it.plan == null && !it.uploaded && it.serverId == null }.forEach { fail(it.id, RawFailure(RawProblem.Other)) } }
        return true
    }

    /** Fresh links for the slot this video already has (same id, what arrived is kept). True when it now has links; false when it could not be done (the slot is gone: it starts again as a new one). */
    private suspend fun refreshLinks(id: String): Boolean {
        val x = get(id) ?: return false
        val sid = x.serverId ?: return false
        val a = try { api.rawLinks(sid) }
        catch (e: CancellationException) { throw e }
        catch (e: ApiError.NotFound) { set(id) { it.copy(serverId = null, plan = null, uploaded = false, etags = emptyMap(), sent = 0L) }; return false }   // swept: a new slot (hashed if big)
        catch (e: ApiError.Network) { return false }
        catch (e: Exception) { set(id) { it.copy(serverId = null, plan = null, uploaded = false, etags = emptyMap(), sent = 0L) }; return false }
        when (a) {
            is RawSlot.Upload -> set(id) { it.copy(plan = a.plan, slotAt = now(), etags = a.done, uploaded = false, sent = sentOf(a)) }
            is RawSlot.Duplicate, is RawSlot.Processing -> set(id) { it.copy(uploaded = true, plan = null, phase = RawPhase.Processing, processingSince = now(), sent = it.size) }
            is RawSlot.Failed -> set(id) { it.copy(uploaded = true, plan = null, sent = it.size) }
            is RawSlot.Refused -> { set(id) { it.copy(serverId = null, plan = null, uploaded = false, etags = emptyMap(), sent = 0L) }; return false }
        }
        return true
    }

    private fun sentOf(a: RawSlot.Upload): Long = (a.plan as? RawPlan.Multipart)?.let { p -> p.parts.filter { it.n in a.done }.sumOf { it.bytes } } ?: 0L

    /** A video of a size worth hashing is hashed now (a known duplicate then costs no byte); a bigger one gets its sampled fingerprint (12 MiB read) instead. */
    private suspend fun withHash(it: RawItem): RawItem? {
        if (it.sha != null) return it
        val big = it.size > RawVideoRules.HASH_LIMIT_BYTES
        val h = try { if (big) fingerprinter(it) else hasher(it) } catch (e: CancellationException) { throw e } catch (e: RawSourceGone) { if (!revertCopy(it.id)) fail(it.id, RawFailure(RawProblem.FileGone)); return null } catch (e: Exception) { null }
        if (h != null) set(it.id) { x -> x.copy(sha = h) }
        return get(it.id)
    }

    /** R296: the capture time is looked for once per video, right before its slot is asked for: a failure or a video with no time just goes without one. */
    private suspend fun withFilmed(it: RawItem): RawItem {
        if (it.whenChecked || it.taken != null) return it
        val w = try { filmed(it) } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
        set(it.id) { x -> x.copy(taken = w?.taken ?: x.taken, src = w?.src ?: x.src, tz = w?.tz ?: x.tz, lat = w?.lat ?: x.lat, lon = w?.lon ?: x.lon, whenChecked = true) }
        return get(it.id) ?: it
    }

    private suspend fun <T> withNet(block: suspend () -> T): T {
        var attempt = 0
        while (true) {
            try { return block() } catch (e: ApiError.Network) { if (++attempt >= tries) throw e; wait(backoffMillis(attempt)) }
        }
    }

    private suspend fun uploadOne(id: String) { try { uploadOneNow(id) } finally { liveSent.remove(id) } }

    private suspend fun uploadOneNow(id: String) {
        val start = get(id) ?: return
        if (start.phase != RawPhase.Waiting) return
        if (!start.uploaded) {
            val plan = start.plan ?: return
            set(id) { it.copy(phase = RawPhase.Uploading, failure = null, retryAt = 0L) }
            val src = sources.open(start) ?: run { fail(id, RawFailure(RawProblem.FileGone)); return }
            try {
                when (plan) {
                    is RawPlan.Post -> { val t0 = now(); withNet { uploader.post(plan.url, plan.fields, start.mime, src) { sent -> progress(id, sent) } }; learn(start.size, now() - t0) }
                    is RawPlan.Multipart -> {
                        var parts: RawPlan.Multipart = plan
                        var i = 0
                        while (i < parts.parts.size) {
                            val p = parts.parts[i]
                            val cur = get(id) ?: return
                            if (cur.etags.containsKey(p.n)) { i++; continue }
                            // a Wi-Fi-only video stops between parts when the connection turns metered; what arrived is kept
                            if (cur.wifiOnly && metered()) { set(id) { it.copy(phase = RawPhase.Waiting) }; return }
                            // links older than they should be are renewed BEFORE a part is sent (by id: the same slot, no hash, not counted as a failure)
                            if (cur.serverId != null && now() - cur.slotAt > RawVideoRules.LINK_FRESH_MILLIS) {
                                if (refreshLinks(id)) { (get(id)?.plan as? RawPlan.Multipart)?.let { parts = it; i = 0 }; if (get(id)?.phase != RawPhase.Uploading) return; continue }
                                if (get(id)?.serverId == null) { set(id) { it.copy(phase = RawPhase.Waiting) }; return }   // the slot is gone: start again as a new one
                            }
                            val offset = (p.n - 1) * parts.partSize
                            val t0 = now()
                            val etag = withNet { uploader.putPart(p.url, src, offset, p.bytes) { sent -> progress(id, offset + sent) } }
                            learn(p.bytes, now() - t0)
                            set(id) { it.copy(etags = it.etags + (p.n to etag), sent = maxOf(it.sent, offset + p.bytes), tries = 0, failSince = 0L) }   // a part arrived: the streak of failures is over
                            i++
                        }
                    }
                }
            } catch (e: CancellationException) { set(id) { it.copy(phase = RawPhase.Waiting) }; throw e
            } catch (e: RawUploadRefused) { reslot(id); return
            } catch (e: RawSourceGone) { if (!revertCopy(id)) fail(id, RawFailure(RawProblem.FileGone)); return
            } catch (e: ApiError.Network) { fail(id, RawFailure(RawProblem.Offline)); return
            } catch (e: Exception) { fail(id, RawFailure(RawProblem.Upload)); return }
            set(id) { it.copy(uploaded = true, sent = it.size, tries = 0, failSince = 0L) }
        }
        finish(id)
    }

    private fun learn(bytes: Long, millis: Long) {
        val st = speed ?: return
        val next = RawUploadAdvice.learn(st.load(), bytes, millis) ?: return
        if (next != st.load()) runCatching { st.save(next) }
    }

    /** The links are not good any more: fresh ones are asked for BY ID (the same slot, what arrived is kept); only a slot that is gone starts again as a new one (the same hash gives the same id). Not for ever. */
    private suspend fun reslot(id: String) {
        val x = get(id) ?: return
        if (x.reslots >= RawVideoRules.MAX_RESLOTS) { fail(id, RawFailure(RawProblem.Upload)); return }
        set(id) { it.copy(reslots = it.reslots + 1) }
        if (x.serverId != null && refreshLinks(id)) { set(id) { it.copy(phase = RawPhase.Waiting) }; return }
        set(id) { it.copy(phase = RawPhase.Waiting, plan = null, uploaded = false, etags = emptyMap(), sent = 0L, serverId = null) }
    }

    /** A chunk went out: ONE write to a map, no list rebuilt, no state published (R284: 146 state changes a second, each rebuilding the list, before). The screen reads it from [ui] a few times a second. */
    private fun progress(id: String, sent: Long) { liveSent[id] = sent }

    /** Every byte arrived: tell the server (idempotent), then it works and the poll follows. */
    private suspend fun finish(id: String) {
        val cur = get(id) ?: return
        val sid = cur.serverId ?: run { fail(id, RawFailure(RawProblem.Other)); return }
        val parts = cur.etags.map { RawPart(it.key, it.value) }
        val poll = try { withNet { api.rawComplete(sid, parts) } }
        catch (e: CancellationException) { set(id) { it.copy(phase = RawPhase.Waiting) }; throw e }
        catch (e: ApiError.LibraryVideo) {
            // the file did not fully arrive: send it again from a fresh link
            if (e.code == "unfinished") { reslot(id); return }
            fail(id, RawFailure(if (e.code == "unsupported") RawProblem.Rejected else RawProblem.ofCode(e.code), e.text.takeIf { e.code != "unsupported" })); return
        }
        catch (e: ApiError.NotFound) { set(id) { it.copy(serverId = null, plan = null, uploaded = false, etags = emptyMap(), sent = 0L) }; fail(id, RawFailure(RawProblem.Other)); return }
        catch (e: Exception) { fail(id, if (e is ApiError.Network) RawFailure(RawProblem.Offline) else if (e is ApiError.Unauthorized) RawFailure(RawProblem.Other) else failureOf(e).let { if (it.problem == RawProblem.Other) RawFailure(RawProblem.Server) else it }); return }
        apply(id, poll)
    }

    private fun failureOf(e: Throwable): RawFailure = RawFailure(RawProblem.of(e), when (e) { is ApiError.Plan -> e.text; is ApiError.Quota -> e.text; is ApiError.LibraryVideo -> e.text; else -> null })

    private suspend fun pollLoop(uploadsDone: AtomicBoolean) {
        while (true) {
            val proc = _items.value.filter { it.phase == RawPhase.Processing && it.serverId != null }
            if (proc.isEmpty()) {
                if (uploadsDone.get()) return
                wait(300); yield(); continue
            }
            for (chunk in proc.chunked(batchSize)) pollOnce(chunk)
            wait(RawVideoRules.POLL_MILLIS); yield()
        }
    }

    private suspend fun pollOnce(chunk: List<RawItem>) {
        val answers = try { api.rawPoll(chunk.map { it.serverId!! }) }
        catch (e: CancellationException) { throw e }
        catch (e: Exception) { chunk.filter { now() - it.processingSince > RawVideoRules.PROCESSING_GIVE_UP_MILLIS }.forEach { fail(it.id, RawFailure(RawProblem.Server)) }; return }   // a missed poll is just asked again
        val byId = answers.associateBy { it.id }
        for (it in chunk) {
            val a = byId[it.serverId]
            if (a == null) { if (now() - it.processingSince > RawVideoRules.PROCESSING_GIVE_UP_MILLIS) fail(it.id, RawFailure(RawProblem.Server)); continue }
            if (a.status == RawStatus.Processing && now() - it.processingSince > RawVideoRules.PROCESSING_GIVE_UP_MILLIS) fail(it.id, RawFailure(RawProblem.Server)) else apply(it.id, a)
        }
    }

    private fun apply(id: String, p: RawPoll) {
        when (p.status) {
            RawStatus.Ready -> done(id, RawPhase.Ready, p.item)
            RawStatus.Duplicate -> done(id, RawPhase.Duplicate, p.item)
            RawStatus.Processing -> set(id) { it.copy(phase = RawPhase.Processing, uploaded = true, sent = it.size, processingSince = if (it.phase == RawPhase.Processing && it.processingSince > 0) it.processingSince else now()) }
            RawStatus.Uploading -> set(id) { it.copy(phase = RawPhase.Waiting, uploaded = false) }   // the server has not seen the end: ask it to finish again
            RawStatus.Failed -> { set(id) { it.copy(uploaded = true) }; fail(id, RawFailure(RawProblem.Server)) }   // everything is there: the next try only asks the server to finish
            RawStatus.Rejected -> fail(id, RawFailure(RawProblem.Rejected, p.message))
            RawStatus.NotFound, RawStatus.Error -> { set(id) { it.copy(serverId = null, plan = null, uploaded = false, etags = emptyMap(), sent = 0L) }; fail(id, RawFailure(RawProblem.Other)) }
        }
    }

    private fun done(id: String, phase: RawPhase, item: MediaPhoto?) {
        val before = get(id)?.phase
        val lib = item?.id ?: get(id)?.takeIf { phase == RawPhase.Ready }?.serverId
        if (lib == null) { fail(id, RawFailure(RawProblem.Other)); return }
        set(id) { it.copy(phase = phase, item = item, failure = null, sent = it.size, libId = lib, owned = item?.transient == true) }
        if (before != phase) synchronized(lock) { if (phase == RawPhase.Duplicate) batchDuplicates++ else batchDone++; if (onFinished != null) get(id)?.let { finishedBuf += it } }
        publish()
    }

    /**
     * R294: a failure a retry can fix (the connection, a time-out or hiccup, an expired link, a refused part) is NOT shown as failed: the video waits for its next automatic try on the growing ladder
     * ([UploadBackoff]), keeping what already arrived. Only a failure a retry cannot fix, or an hour of them in a row, becomes the person's: "didn't upload".
     */
    private fun fail(id: String, f: RawFailure) {
        val cur = get(id)
        if (cur != null) {
            val d = UploadBackoff.decide(UploadBackoff.autoRetry(f.problem), cur.tries, cur.failSince, now(), jitter())
            if (d is UploadBackoff.Decision.Retry) { set(id) { it.copy(phase = RawPhase.Waiting, failure = null, tries = d.failures, failSince = d.since, retryAt = d.atMillis, reslots = 0) }; return }
        }
        set(id) { it.copy(phase = RawPhase.Failed, failure = f, retryAt = 0L) }
    }
}
