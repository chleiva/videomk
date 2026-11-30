package com.videomk.app.data

import android.content.ContentResolver
import android.content.Context
import android.net.Uri
import com.videomk.app.core.BlobSource
import com.videomk.app.core.MediaApi
import com.videomk.app.core.MediaUploadQueue
import com.videomk.app.core.HttpSlotPoster
import com.videomk.app.core.PhotoLimits
import com.videomk.app.core.PhotoMeta
import com.videomk.app.core.PickedCache
import com.videomk.app.core.PickedSource
import com.videomk.app.core.QueueItem
import com.videomk.app.core.QueueStorage
import com.videomk.app.core.boundedMap
import com.videomk.app.core.sha256Hex
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import java.io.File
import java.util.UUID
import android.content.Intent

/**
 * Adds photos from the phone to My media: each one is copied right away while the gallery's read grant is valid, read for date and approximate place
 * (only if the Settings switches are on), prepared (upright, at most 2048 px, no metadata: the same [PhotoPrep] as video photos), hashed, kept as a file in the
 * app's private folder and queued. The queue lives in the app scope, so the banner survives leaving the tab; it is saved to disk and resumed on next launch.
 */
class MediaUploadController(context: Context, api: MediaApi, http: OkHttpClient, private val scope: CoroutineScope, poster: com.videomk.app.core.SlotPoster? = null) {
    private val app = context.applicationContext
    private val dir = File(app.filesDir, "media-queue").also { it.mkdirs() }
    private val settings = PhotoSettings(app)

    val queue = MediaUploadQueue(
        api,
        object : QueueStorage {
            private val f = File(dir, "queue.json")
            override fun load() = runCatching { f.readText() }.getOrNull()
            override fun save(text: String) { val t = File(dir, "queue.json.tmp"); t.writeText(text); t.renameTo(f) }
        },
        object : BlobSource {
            override fun read(path: String) = runCatching { File(path).readBytes() }.getOrNull()
            override fun delete(path: String) { runCatching { File(path).delete() } }
        },
        poster ?: HttpSlotPoster(http),
        saveEveryMillis = 600L, keepLocal = KEEP_LOCAL,
        io = java.util.concurrent.Executors.newSingleThreadScheduledExecutor { r -> Thread(r, "photo-queue-writer").also { it.isDaemon = true; it.priority = Thread.MIN_PRIORITY + 1 } },
    )

    // R284: the screen watches these, not the queue's own flows. A change of the queue (two for every photo) reaches the screen at most four times a second, however many photos finish in that time.
    private val _uiItems = MutableStateFlow<List<com.videomk.app.core.QueueItem>>(queue.items.value)
    val uiItems: StateFlow<List<com.videomk.app.core.QueueItem>> = _uiItems.asStateFlow()
    private val _uiProgress = MutableStateFlow(queue.progress.value)
    val uiProgress: StateFlow<com.videomk.app.core.QueueProgress> = _uiProgress.asStateFlow()
    init {
        scope.launch { queue.items.collect { _uiItems.value = it; kotlinx.coroutines.delay(UI_MILLIS) } }
        scope.launch { queue.progress.collect { _uiProgress.value = it; kotlinx.coroutines.delay(UI_MILLIS) } }
    }

    /** Shared by the Media tab and the composer picker: how many photos should be listed once the server has prepared the uploads. */
    val arrivals = com.videomk.app.core.ArrivalTracker()

    private val _preparing = MutableStateFlow<Pair<Int, Int>?>(null)
    /** (done, total) while photos are being copied and prepared. */
    val preparing: StateFlow<Pair<Int, Int>?> = _preparing.asStateFlow()
    private val _skipped = MutableStateFlow(0)
    /** Photos that couldn't be read at all (not a picture, or the source went away). */
    val skipped: StateFlow<Int> = _skipped.asStateFlow()

    init { File(app.cacheDir, "media-pick").deleteRecursively() }

    /** When the current upload batch began (device clock): the organise "since" is derived from it. Set when photos are added to an idle queue. */
    @Volatile var batchStart: Long = 0L
        private set

    /** R269: asked before anything of the person's goes into My media (photos are read by AI providers there): true when they agreed. Not now: nothing is read, nothing is sent. */
    var consent: com.videomk.app.core.AiConsentGate? = null

    // ---- R272: thousands of files. The picks are kept as a list of references (a few dozen bytes each), saved to disk, and worked through a small window at a time: copy, prepare, queue, and
    // the first photos are already uploading while the rest are still being prepared. Nothing is prepared ahead of what the queue can take, so memory and disk stay flat at any size.
    private val intakeFile = File(dir, "intake.txt")
    private val intake = ArrayDeque<String>()
    private val pumping = java.util.concurrent.atomic.AtomicBoolean(false)
    private var intakeTotal = 0
    private var intakeDone = 0

    private fun saveIntake() { synchronized(intake) { runCatching { if (intake.isEmpty()) intakeFile.delete() else intakeFile.writeText(intake.joinToString("\n")) } } }

    /** Picks go on the list at once (the picker's grant is asked to be kept, so the work carries on after the app was closed, and given back as soon as the file is copied). */
    fun add(resolver: ContentResolver, uris: List<Uri>) {
        if (uris.isEmpty()) return
        val gate = consent
        if (gate != null && !gate.isGranted) { scope.launch { if (gate.request()) accept(resolver, uris) }; return }   // R269: Not now: nothing is read, nothing is kept, nothing is sent
        accept(resolver, uris)
    }

    private fun accept(resolver: ContentResolver, uris: List<Uri>) {
        if (!queue.hasWork() && _preparing.value == null) batchStart = System.currentTimeMillis()
        uris.forEach { runCatching { resolver.takePersistableUriPermission(it, Intent.FLAG_GRANT_READ_URI_PERMISSION) } }
        synchronized(intake) { uris.forEach { intake.addLast(it.toString()) }; intakeTotal += uris.size; _preparing.value = intakeDone to intakeTotal }
        saveIntake()
        pump(resolver)
    }

    private fun pump(resolver: ContentResolver) {
        if (!pumping.compareAndSet(false, true)) return
        scope.launch {
            try {
                while (true) {
                    val window = synchronized(intake) { List(minOf(INTAKE_WINDOW, intake.size)) { intake.removeFirst() } }
                    if (window.isEmpty()) break
                    val uris = window.map { Uri.parse(it) }
                    val cache = PickedCache(File(app.cacheDir, "media-pick"))
                    val source = PickedSource<Uri> { resolver.openInputStream(it) }
                    val files = ArrayList<Pair<File?, PickedFacts?>>()
                    // copy first (grants are temporary), a few at a time, in order; R296: the gallery's date and the file name are asked in the same breath (one cheap query, while the grant is valid)
                    com.videomk.app.core.prepareInOrder(uris, PhotoLimits.PREP_PARALLELISM, prepare = { withContext(Dispatchers.IO) { cache.copy(it, source) to runCatching { MediaFacts.query(resolver, it) }.getOrNull() } }) { _, f -> files += f }
                    uris.forEach { runCatching { resolver.releasePersistableUriPermission(it, Intent.FLAG_GRANT_READ_URI_PERMISSION) } }   // copied: the grant is not needed any more
                    val items = boundedMap(files, PhotoLimits.PREP_PARALLELISM) { _, (f, facts) ->
                        val item = withContext(Dispatchers.Default) { f?.let { prepareOne(it, facts) } }
                        f?.delete()
                        synchronized(intake) { intakeDone += 1; _preparing.value = intakeDone to intakeTotal }
                        item
                    }
                    cache.endSession()
                    val good = items.filterNotNull()
                    _skipped.value += items.size - good.size
                    queue.enqueue(good)
                    saveIntake()
                    start()
                }
            } finally {
                synchronized(intake) { if (intake.isEmpty()) { intakeTotal = 0; intakeDone = 0; _preparing.value = null } }
                pumping.set(false)
                if (synchronized(intake) { intake.isNotEmpty() }) pump(resolver)   // something was added while the last window finished
            }
        }
    }

    /** After a restart: the picks that were not prepared yet (their grants were kept) carry on. */
    private fun resumeIntake() {
        if (pumping.get() || synchronized(intake) { intake.isNotEmpty() }) return
        val lines = runCatching { intakeFile.readLines().filter { it.isNotBlank() } }.getOrDefault(emptyList())
        if (lines.isEmpty()) return
        synchronized(intake) { lines.forEach { intake.addLast(it) }; intakeTotal += lines.size; _preparing.value = intakeDone to intakeTotal }
        pump(app.contentResolver)
    }

    private fun prepareOne(f: File, facts: PickedFacts? = null): QueueItem? = try {
        val policy = settings.policy
        // R296: EXIF (date + zone), else the gallery's date taken, else the date in the file name; from the original, before it is re-encoded without any metadata
        val meta = (PhotoExif.read(f, policy) ?: PhotoMeta()).withFallbacks(facts?.dateTakenMs, facts?.name, policy).takeIf { !it.isEmpty }.also { m -> com.videomk.app.DebugHooks.note("photo", "answer=${when { m == null -> "none"; m.taken != null -> "exif tz=${m.tz != null}"; m.gallery != null -> "gallery"; m.name != null -> "name"; else -> "place only" }}") }
        val jpeg = PhotoPrep.jpeg(f.readBytes()) ?: return null
        val id = UUID.randomUUID().toString()
        val out = File(dir, "$id.jpg"); out.writeBytes(jpeg)
        val m = meta?.limitedTo(policy)
        QueueItem(id = id, path = out.absolutePath, size = jpeg.size.toLong(), sha256 = sha256Hex(jpeg), taken = m?.taken, lat = m?.lat.takeIf { m?.lon != null }, lon = m?.lon.takeIf { m?.lat != null }, src = m?.src, tz = m?.tz, gallery = m?.gallery, name = m?.name)
    } catch (e: Exception) { null }

    fun clearSkipped() { _skipped.value = 0 }

    private companion object {
        /** Photos copied, prepared and queued together (the rest of a big pick waits as a list of references). */
        const val INTAKE_WINDOW = 24
        /** Finished photos that keep their prepared file for the tile's local picture. */
        const val KEEP_LOCAL = 120
        const val UI_MILLIS = 250L
    }

    fun start() { scope.launch { if (queue.hasWork()) { RawUploadService.start(app); UploadResumeWorker.ensure(app) }; queue.run() } }   // R272: the same quiet foreground service keeps a big batch going with the app in the background
    fun pause() = queue.pause()
    fun resume() { queue.resumeFlag(); start() }
    fun cancel() = queue.cancel()
    fun retryFailed() { queue.retryFailed(); start() }
    /** True while the queue is being driven (by the screen's service or by the system's worker). */
    val isRunning: Boolean get() = queue.isRunning || pumping.get()
    fun hasIntake(): Boolean = synchronized(intake) { intake.isNotEmpty() } || intakeFile.exists()

    /** From the system's worker (the app may have been killed): the picks not prepared yet carry on, then the queue runs for at most [maxMillis]; what is not finished stays saved. */
    suspend fun runWorker(maxMillis: Long) {
        resumeIntake()
        kotlinx.coroutines.withTimeoutOrNull(maxMillis) { while (queue.hasWork() || pumping.get()) { queue.run(); if (pumping.get()) kotlinx.coroutines.delay(500) else break } }
    }

    fun resumeIfAny() { resumeIntake(); if (queue.hasWork()) start() }
}

/** The disk copy of the cached first page (a JSON file in the app's private cache folder). */
class FilePageDisk(private val dir: File) : com.videomk.app.core.PageDisk {
    init { dir.mkdirs() }
    override fun read(key: String) = runCatching { File(dir, "$key.json").readText() }.getOrNull()
    override fun write(key: String, text: String) { runCatching { File(dir, "$key.json").writeText(text) } }
    override fun clear() { dir.listFiles()?.forEach { it.delete() } }
}
