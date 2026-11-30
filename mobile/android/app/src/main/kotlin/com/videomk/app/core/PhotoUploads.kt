package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.io.IOException
import kotlin.coroutines.CoroutineContext
import kotlin.coroutines.EmptyCoroutineContext

/*
 * R249, slice C3: photos go up WHEN THEY ARE ATTACHED (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md section 3.6), a few at a time, in the order attached, in the background.
 *
 * A prepared photo is a small JPEG FILE in the draft folder (never a byte array held for the draft: 500 photos used to be 100 to 500 MB of memory). The queue reads one file at a time, only for the
 * uploads that are running (at most three), and forgets the bytes at once. What it keeps in memory per photo is a few fields. The queue's state is saved in a journal beside the files, so a killed app
 * finds its draft photos and the ids the server already gave them; uploads continue from there (a photo whose id is older than the server's lifetime for unused uploads is simply sent again).
 *
 * Rules (all tested without Android): order of attaching, three at a time, the shared network rule ([UploadGate]: Wi-Fi hold, no connection), three tries per photo before "didn't upload" (a lost
 * connection is never a try), Try again, removal cancels and deletes the local file, and a Create taps hands the photos over ([take]) with the ids already got.
 */

/** One photo of the draft: its prepared file, what was read from the original, and the id the server gave it once it is up ([uploadedAt] is when). */
data class DraftPhoto(val id: String, val file: File, val bytes: Long, val meta: PhotoMeta? = null, val serverId: String? = null, val uploadedAt: Long? = null)

sealed interface PhotoUp {
    /** Waiting for its turn. */
    data object Queued : PhotoUp
    /** Held by the network rule: no connection, or mobile data with a lot still to send. */
    data class Waiting(val hold: UploadRules.Hold) : PhotoUp
    data object Uploading : PhotoUp
    data class Done(val serverId: String) : PhotoUp
    /** Three tries failed (or the file is gone): "didn't upload", Try again. [canRetry] false when the file itself is gone. */
    data class Failed(val canRetry: Boolean = true) : PhotoUp
}

/** Where the queue saves its state between runs. */
interface PhotoJournal {
    fun load(): List<DraftPhoto>
    fun save(entries: List<DraftPhoto>)
}

/**
 * One JSON file in the draft folder, written to a temporary file and renamed (a kill never leaves half of it). Unreadable or unknown content reads as an empty draft.
 * The draft belongs to the account that made it ([owner] is the signed-in account's id): another account never finds it, never sends it, and its files are removed.
 */
class FilePhotoJournal(private val dir: File, private val owner: () -> String? = { null }) : PhotoJournal {
    private val file get() = File(dir, "journal.json")
    override fun load(): List<DraftPhoto> = runCatching {
        val o = parseObject(file.readText())
        val stored = o.str("owner"); val me = owner()
        if (stored != null && me != null && stored != me) { dir.listFiles()?.forEach { runCatching { it.delete() } }; return@runCatching emptyList() }
        o.arr("photos")?.mapNotNull { e ->
            val p = e.asObject() ?: return@mapNotNull null
            val name = p.str("file")?.takeIf { !it.contains('/') && !it.contains("..") } ?: return@mapNotNull null
            val f = File(dir, name)
            val meta = PhotoMeta(p.str("taken"), p.num("lat"), p.num("lon"), p.str("src"), p.str("tz"), p.str("gallery"), p.str("name")).takeIf { !it.isEmpty }
            DraftPhoto(p.str("id") ?: return@mapNotNull null, f, p.num("bytes")?.toLong() ?: f.length(), meta, p.str("server"), p.num("at")?.toLong())
        } ?: emptyList()
    }.getOrDefault(emptyList())

    override fun save(entries: List<DraftPhoto>) {
        dir.mkdirs()
        val text = buildJsonObject {
            put("v", 1)
            owner()?.let { put("owner", it) }
            put("photos", JsonArray(entries.map { d -> buildJsonObject {
                put("id", d.id); put("file", d.file.name); put("bytes", d.bytes)
                d.meta?.taken?.let { put("taken", it) }; d.meta?.lat?.let { put("lat", it) }; d.meta?.lon?.let { put("lon", it) }
                d.meta?.src?.let { put("src", it) }; d.meta?.tz?.let { put("tz", it) }; d.meta?.gallery?.let { put("gallery", it) }; d.meta?.name?.let { put("name", it) }   // R296: new optional keys; an older build ignores them
                d.serverId?.let { put("server", it) }; d.uploadedAt?.let { put("at", it) }
            } }))
        }.toString()
        val tmp = File(dir, "journal.json.tmp")
        tmp.writeText(text)
        if (!tmp.renameTo(file)) { file.delete(); tmp.renameTo(file) }
    }
}

class PhotoUploadQueue(
    private val scope: CoroutineScope,
    /** Sends one prepared photo and answers its id on the server; throws [ApiError] (a lost connection is [ApiError.Network]). */
    private val send: suspend (ByteArray) -> String,
    private val gate: UploadGate,
    private val onChange: (Map<String, PhotoUp>) -> Unit = {},
    private val journal: PhotoJournal? = null,
    private val clock: () -> Long = System::currentTimeMillis,
    private val parallel: Int = PARALLEL,
    private val tries: Int = TRIES,
    private val retryWait: suspend (attempt: Int) -> Unit = { delay(1_500L * it) },
    /** How long a lost connection waits before one more look when nothing wakes it (the gate wakes it when the connection comes back). */
    private val offlineLookMillis: Long = 20_000L,
    private val io: CoroutineContext = EmptyCoroutineContext,
    /** A server id older than this is not trusted (the server removes unused uploads after two days): the photo is sent again. */
    private val staleAfterMillis: Long = STALE_MILLIS,
    /** R294: after the quick tries the photo waits on the growing ladder ([UploadBackoff]): this is the one sleep (injected so tests run in virtual time), and the random number (0..1) that spreads it. */
    private val backoffWait: suspend (Long) -> Unit = { delay(it) },
    private val jitter: () -> Double = { Math.random() },
) {
    private class Item(var entry: DraftPhoto, var state: PhotoUp, var failures: Int = 0, var job: Job? = null, var failSince: Long = 0L, var backoffAt: Long = 0L)

    private val lock = Any()
    private val items = LinkedHashMap<String, Item>()
    private val permits = Semaphore(parallel)
    private var persistJob: Job? = null
    @Volatile private var closed = false
    /** The most uploads that ran at the same time since the last [add] on an empty queue (a test reads it: it must never exceed [parallel]). */
    @Volatile var peakInFlight: Int = 0
        private set
    private val inFlight = java.util.concurrent.atomic.AtomicInteger(0)

    /** The state of every photo, in the order attached. */
    val states: Map<String, PhotoUp> get() = synchronized(lock) { items.mapValuesTo(LinkedHashMap()) { it.value.state } }
    val ids: List<String> get() = synchronized(lock) { items.keys.toList() }
    val size: Int get() = synchronized(lock) { items.size }
    val failedCount: Int get() = synchronized(lock) { items.values.count { it.state is PhotoUp.Failed } }
    /** Photos still to go up (waiting, held or on their way). */
    val pending: Int get() = synchronized(lock) { items.values.count { it.state !is PhotoUp.Done && it.state !is PhotoUp.Failed } }
    val idle: Boolean get() = pending == 0
    fun entry(id: String): DraftPhoto? = synchronized(lock) { items[id]?.entry }
    /** The id the server gave this photo when it is up and the id is still trusted; null otherwise (the request then sends the file). */
    fun readyId(id: String): String? = synchronized(lock) { items[id]?.takeIf { it.state is PhotoUp.Done }?.let { fresh(it.entry) } }

    private fun snapshotAndNotify() {
        val (map, left) = synchronized(lock) { items.mapValuesTo(LinkedHashMap<String, PhotoUp>()) { it.value.state } to items.values.filter { it.state !is PhotoUp.Done }.sumOf { it.entry.bytes } }
        gate.report(GATE_KEY, left)
        onChange(map)
    }

    private fun setState(id: String, s: PhotoUp, mutate: (Item) -> Unit = {}) {
        val changed = synchronized(lock) { val it = items[id] ?: return; mutate(it); val c = it.state != s; it.state = s; c }
        if (changed) snapshotAndNotify()
    }

    private fun fresh(e: DraftPhoto): String? = e.serverId?.takeIf { e.uploadedAt != null && clock() - e.uploadedAt <= staleAfterMillis }

    /** Puts a prepared photo on the queue (at the end: the order attached). One that already has a fresh server id is done at once (a restored draft). */
    fun add(photo: DraftPhoto) {
        if (closed) return
        val serverId = fresh(photo)
        val item = synchronized(lock) {
            if (items.containsKey(photo.id)) return
            Item(photo.copy(serverId = serverId, uploadedAt = if (serverId != null) photo.uploadedAt else null), if (serverId != null) PhotoUp.Done(serverId) else PhotoUp.Queued).also { items[photo.id] = it }
        }
        snapshotAndNotify(); persistSoon()
        if (serverId == null) start(item)
    }

    private fun start(item: Item) {
        synchronized(lock) { item.job?.cancel() }
        val job = scope.launch(start = CoroutineStart.UNDISPATCHED) { run(item) }   // undispatched: the place in the line is taken in the order photos were added
        synchronized(lock) { item.job = job }
    }

    private enum class Next { Done, Again, Stop }

    private suspend fun run(item: Item) {
        val id = item.entry.id
        while (true) {
            gate.awaitOpen { h -> setState(id, PhotoUp.Waiting(h)) }
            setState(id, PhotoUp.Queued)
            val next = permits.withPermit { attempt(item) }
            when (next) { Next.Done, Next.Stop -> return; Next.Again -> Unit }
        }
    }

    /** One try, holding one of the [parallel] places. */
    private suspend fun attempt(item: Item): Next {
        val id = item.entry.id
        if (gate.hold() != UploadRules.Hold.None) return Next.Again   // the rule changed while this one waited its turn
        setState(id, PhotoUp.Uploading)
        val bytes = try { withContext(io) { item.entry.file.readBytes() } } catch (e: CancellationException) { throw e } catch (e: IOException) { setState(id, PhotoUp.Failed(canRetry = false)); return Next.Stop }
        val now = inFlight.incrementAndGet(); synchronized(lock) { if (now > peakInFlight) peakInFlight = now }
        try {
            val serverId = send(bytes)
            synchronized(lock) { items[id]?.let { it.entry = it.entry.copy(serverId = serverId, uploadedAt = clock()); it.failures = 0; it.failSince = 0L; it.backoffAt = 0L } }
            setState(id, PhotoUp.Done(serverId)); persistSoon()
            return Next.Done
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            if (e is ApiError.Network || e is ApiError.Unauthorized) {
                // a lost connection (or a session that is being renewed) is never a try: wait for the connection (the gate wakes this when it is back; otherwise look again after a while)
                setState(id, PhotoUp.Waiting(UploadRules.Hold.Offline))
                val v = gate.version.value
                withTimeoutOrNull(offlineLookMillis) { gate.version.first { it != v } }
                return Next.Again
            }
            val n = synchronized(lock) { items[id]?.let { it.failures += 1; if (it.failSince == 0L) it.failSince = clock(); it.failures } } ?: return Next.Stop
            if (n >= tries) {
                // R294: the quick tries are used up. A hiccup of the server or a refused post is tried again by the app itself on the growing ladder (5 s, 15 s, 30 s, 1 min ... every 15 min); only an hour of them in a row is "didn't upload"
                val since = synchronized(lock) { items[id]?.failSince } ?: return Next.Stop
                val d = UploadBackoff.decide(true, n - tries, since, clock(), jitter()) as? UploadBackoff.Decision.Retry
                if (d == null) { setState(id, PhotoUp.Failed()); return Next.Stop }
                setState(id, PhotoUp.Queued)
                synchronized(lock) { items[id]?.backoffAt = d.atMillis }
                backoffWait((d.atMillis - clock()).coerceAtLeast(1L))   // ONE sleep for this wait
                synchronized(lock) { items[id]?.backoffAt = 0L }
                return Next.Again
            }
            setState(id, PhotoUp.Queued)
            retryWait(n)
            return Next.Again
        } finally { inFlight.decrementAndGet() }
    }

    /** R294: "Try now" on photos waiting for their next automatic try: the wait is skipped and the try starts at once. Returns how many. */
    fun tryNow(): Int {
        val waiting = synchronized(lock) { items.values.filter { it.backoffAt > 0 }.onEach { it.backoffAt = 0L } }
        waiting.forEach { start(it) }
        return waiting.size
    }

    /** "Try again" on one photo that did not upload. */
    fun retry(id: String) {
        val item = synchronized(lock) { items[id]?.takeIf { (it.state as? PhotoUp.Failed)?.canRetry == true }?.also { it.failures = 0; it.failSince = 0L } } ?: return
        setState(id, PhotoUp.Queued); start(item)
    }

    /** "Try again" on every photo that did not upload. */
    fun retryFailed() { for (id in synchronized(lock) { items.filter { (it.value.state as? PhotoUp.Failed)?.canRetry == true }.keys.toList() }) retry(id) }

    /** Takes a photo out of the draft: its upload stops and its local file goes. (The server has no way to delete an upload: an unused one is removed by the server's own clean-up.) */
    fun remove(id: String) {
        val item = synchronized(lock) { items.remove(id) } ?: return
        item.job?.cancel()
        runCatching { item.entry.file.delete() }
        snapshotAndNotify(); persistSoon()
    }

    /**
     * A Create hands the photos over: their uploads stop here (the saved request finishes what is not up) and the queue forgets them WITHOUT deleting the files: the request owns them now. The answer
     * is what each one is: its file and, when it is up and the id is fresh, its id on the server.
     */
    fun take(ids: List<String>): List<DraftPhoto> {
        val taken = ArrayList<DraftPhoto>(ids.size)
        for (id in ids) {
            val item = synchronized(lock) { items.remove(id) } ?: continue
            item.job?.cancel()
            taken += item.entry.let { it.copy(serverId = fresh(it)) }
        }
        snapshotAndNotify(); persistSoon()
        return taken
    }

    /** The draft is discarded: everything stops and every local file goes. */
    fun clear() {
        val all = synchronized(lock) { items.values.toList().also { items.clear() } }
        for (i in all) { i.job?.cancel(); runCatching { i.entry.file.delete() } }
        snapshotAndNotify(); persistSoon()
    }

    /** A saved draft is back (after the app was killed): every photo whose file is still there joins the queue in its old order; the ones with a fresh id are done, the rest go up again. */
    fun restore(entries: List<DraftPhoto>): Int {
        var n = 0
        for (e in entries) if (e.file.isFile && e.file.length() > 0) { add(e.copy(bytes = e.file.length())); n++ } else runCatching { e.file.delete() }
        return n
    }

    private fun persistSoon() {
        val j = journal ?: return
        synchronized(lock) { if (persistJob?.isActive == true || closed) return; persistJob = scope.launch { delay(PERSIST_DELAY_MILLIS); writeJournal(j) } }
    }

    private fun writeJournal(j: PhotoJournal) {
        val list = synchronized(lock) { items.values.map { it.entry } }
        runCatching { j.save(list) }
    }

    /** Writes the journal now (the app is leaving the screen or a test wants it). */
    fun flush() { journal?.let { writeJournal(it) } }

    /** The composer is gone: stop everything, keep the files (the journal brings them back). */
    fun close() { flush(); closed = true; synchronized(lock) { items.values.forEach { it.job?.cancel() } } }

    companion object {
        /** Spec 3.6: three uploads at a time. */
        const val PARALLEL = 3
        const val TRIES = 3
        const val GATE_KEY = "photos"
        /** What a photo that is still being prepared is counted as for "a lot still to send" (a prepared JPEG of 2048 px is 0.4 to 1 MB): the Wi-Fi rule sees a big pick from its first photo, not after 100 MB went out. */
        const val ESTIMATED_PHOTO_BYTES = 800_000L
        const val PREPARING_KEY = "photos:preparing"
        const val PERSIST_DELAY_MILLIS = 400L
        /** The server removes uploads nobody used after two days (`expire-orphan-uploads`, a 2-day lifecycle rule; the design said seven): a draft id is trusted for 36 hours. */
        const val STALE_MILLIS = 36L * 3600 * 1000
    }
}
