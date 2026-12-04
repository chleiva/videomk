package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList

/*
 * R205, durable Create (docs/CREATE_FIRE_AND_FORGET_DESIGN.md, WP3).
 *
 * Tapping Create writes the whole request to the phone at once (words, options, the photos as files, the My media choices); a background worker (WorkManager) and the
 * app itself then run the SAME [CreateQueueRunner]: upload what has no server id yet, then call generate with the request's own id. Every step is saved, so a lost
 * connection, a killed app or a rebooted phone only means "continue from the last saved step". A lost connection is never a failure: the card says it is paused and the
 * work goes on by itself; only a server that keeps failing (not the network) ends in "Couldn't send", with Try again and Remove.
 */

enum class QueueStatus { Waiting, Sending, Paused, Accepted, Failed }

/** One photo of the request: where it is saved on the phone, what was read from it, and its id on the server once it is up. */
data class QueuedFile(
    val ref: String, val taken: String? = null, val lat: Double? = null, val lon: Double? = null, val serverId: String? = null,
    /** R296: where `taken` came from, its zone, the gallery's date and the date part of the file name (all optional; an older saved request has none). */
    val src: String? = null, val tz: String? = null, val gallery: String? = null, val name: String? = null,
) {
    val meta: PhotoMeta? get() = PhotoMeta(taken, lat, lon, src, tz, gallery, name).takeIf { !it.isEmpty }
}

data class QueuedCreate(
    /** The request id: the key the server makes the video's id from, so a replay can never make or charge a second video. */
    val id: String,
    /** The account that asked (the token's `sub`): a request is only ever sent by that account. */
    val owner: String?,
    val brief: String, val title: String?, val options: CreateOptions,
    val files: List<QueuedFile> = emptyList(),
    val library: List<String> = emptyList(), val choices: Map<String, LibraryChoice> = emptyMap(),
    val intake: JsonObject? = null, val deck: String? = null, val dictation: List<String> = emptyList(), val clips: List<String> = emptyList(),
    val createdAt: Long,
    val status: QueueStatus = QueueStatus.Waiting,
    /** Tries that failed for a reason other than the network (the server answered with a hiccup): [QueueBackoff.MAX_TRIES] of them end it. */
    val attempts: Int = 0,
    /** Tries in a row that could not reach the server: they only lengthen the wait (to 30 minutes) and never end the request. */
    val networkFailures: Int = 0,
    val nextAttemptAt: Long = 0,
    val message: String? = null, val editable: Boolean = false,
    val videoId: String? = null, val firstVideo: Boolean = false, val note: String? = null,
    /** R249: the price the person was shown (`price_token` of the quote); sent with the request, so the price charged is never above it. */
    val priceToken: String? = null,
    /** R249: paused because mobile data holds a big upload (spec 3.6): the card says "Waiting for Wi-Fi" and offers "Use mobile data". */
    val waitingWifi: Boolean = false,
    /** R253 (C3b): phone videos the request is still waiting for (being cut, uploaded or prepared). They move into [library] / [clips] as they get ready; Create is sent when none is left. */
    val waits: List<MediaWait> = emptyList(),
    /** R253: how many phone videos the request had when Create was tapped (ready or not): the "k of n" of the card counts photos and these. */
    val phoneVideos: Int = 0,
    /** R253: the server's time estimate for the work after the upload (the quote's `eta.high`, seconds) at Create; null when the server gave none. The card shows a time left only from this. */
    val etaSeconds: Double? = null,
    /** R253 (spec 3.6): since when the request has been waiting for Wi-Fi without a break (0: not waiting) and whether the one "waiting for Wi-Fi" notification was already shown for this wait. */
    val wifiSince: Long = 0L, val wifiNotified: Boolean = false,
    /** R340: the review (run again after a 409 `price_changed`) said this request needs [needsCredits] credits and the wallet had [creditBalance]: the card says "Needs N credits" (never "Didn't finish"); nothing was started. 0: not in this state. */
    val needsCredits: Int = 0, val creditBalance: Int = 0,
) {
    val filesDone: Int get() = files.count { it.serverId != null }
    val filesLeft: Boolean get() = files.any { it.serverId == null }

    /**
     * What the Videos card shows for this request. R293: a request that waits says WHY, in one of its own states ([PendingVideo.State.Preparing], [Retrying][PendingVideo.State.Retrying],
     * [SignIn][PendingVideo.State.SignIn]); the plain [PendingVideo.State.Waiting] is only "about to go". [signedIn]: false when nobody is signed in on the phone.
     */
    fun toPending(signedIn: Boolean = true): PendingVideo = PendingVideo(
        id = id, brief = brief, options = options, photoCount = files.size, createdAtMillis = createdAt, title = title,
        state = when (status) {
            QueueStatus.Waiting -> when {
                files.isNotEmpty() && filesLeft && filesDone > 0 -> PendingVideo.State.Uploading(filesDone, files.size)
                !signedIn -> PendingVideo.State.SignIn
                waits.isNotEmpty() -> preparing()
                attempts > 0 -> PendingVideo.State.Retrying(nextAttemptAt)
                else -> PendingVideo.State.Waiting
            }
            QueueStatus.Sending -> when {
                files.isNotEmpty() && filesLeft -> PendingVideo.State.Uploading(filesDone, files.size)
                attempts > 0 -> PendingVideo.State.Retrying(0)   // a retry is running now
                else -> PendingVideo.State.Sending
            }
            QueueStatus.Paused -> if (needsCredits > 0) PendingVideo.State.NeedsCredits(needsCredits, creditBalance) else if (waitingWifi) PendingVideo.State.WaitingWifi else PendingVideo.State.Paused
            QueueStatus.Accepted -> PendingVideo.State.Accepted(videoId.orEmpty())
            QueueStatus.Failed -> PendingVideo.State.Failed(message.orEmpty(), editable)
        },
    )

    /** R293: the real counts, photos and phone videos together, as the card counts them elsewhere ("3 of 12"): what is up or ready so far, of everything the request has. */
    private fun preparing(): PendingVideo.State.Preparing {
        val videos = maxOf(phoneVideos, waits.size)
        val total = (files.size + videos).coerceAtLeast(1)
        val done = (filesDone + (videos - waits.size)).coerceIn(0, total)
        return PendingVideo.State.Preparing(done, total)
    }
}

/** How long to wait before the next try: 15 s, 30 s, 1 min, 2, 5, 10, 20, then 30 minutes for as long as it takes. */
object QueueBackoff {
    private val STEPS = longArrayOf(15_000, 30_000, 60_000, 120_000, 300_000, 600_000, 1_200_000, 1_800_000)
    const val MAX_TRIES = 5
    const val PARALLEL_FILES = 3
    fun delayMillis(failures: Int): Long = STEPS[(failures - 1).coerceIn(0, STEPS.size - 1)]
}

/** R249: one photo handed to a request: a file of the draft (copied by the queue, never read into memory) or bytes (tests, "Edit and send again"), with the server id when it is already up. */
class QueueInput(val file: File? = null, val bytes: ByteArray? = null, val serverId: String? = null, val meta: PhotoMeta? = null)

/** What an error means for a queued request. Pure. */
sealed interface QueueVerdict {
    /** No connection (or the connection broke): wait, never fail. */
    data object Network : QueueVerdict
    /** The server had a hiccup: try again later, and give up after [QueueBackoff.MAX_TRIES]. */
    data object Transient : QueueVerdict
    data object SignedOut : QueueVerdict
    /** R340: 409 `price_changed`: nothing was charged and no row exists. Never terminal: the request is reviewed again silently (see [CreateQueueRunner]). */
    data object Reprice : QueueVerdict
    /** Sending the same request again would be refused again ([editable]: edit it first) or needs the person (credits, a plan). */
    data class Terminal(val message: String, val editable: Boolean) : QueueVerdict

    companion object {
        /** [uploading]: the error came while a photo went up (a refused photo post is a hiccup of the storage link, which a fresh link fixes). */
        fun of(e: ApiError, uploading: Boolean): QueueVerdict = when (e) {
            ApiError.Network -> Network
            ApiError.Server -> Transient
            ApiError.Unauthorized -> SignedOut
            is ApiError.PriceChanged -> Reprice
            is ApiError.Invalid -> if (uploading) Transient else terminal(e)
            else -> terminal(e)
        }

        private fun terminal(e: ApiError): Terminal {
            // a refusal of the request itself (not a lost connection or a server hiccup) is read in plain words and edited, never sent again as it was
            val plain = RejectText.plain(e.message)
            // R228 (owner): a request the server refused as invalid ALWAYS offers "Edit and send again" (its words and attachments come back), whatever its sentence reads like: the same request would be refused the same way.
            // A daily limit or a short balance keeps Try again (the same request works later).
            val deterministic = e is ApiError.Blocked || e is ApiError.Paused || e is ApiError.Plan || e is ApiError.FirstVideoBudget || e is ApiError.TooManyVideos || e is ApiError.Invalid || e is ApiError.Template || e is ApiError.MotionUnavailable || e is ApiError.ConsentRequired || plain.editable
            return Terminal(if (plain.editable) plain.text ?: e.message else e.message, editable = deterministic)
        }
    }
}

/** Saves requests on the phone. Photos are separate files (a request can have a hundred). */
interface CreateQueueStore {
    fun all(): List<QueuedCreate>
    fun load(id: String): QueuedCreate?
    fun save(job: QueuedCreate)
    /** The request, its photos and everything else it saved. */
    fun delete(id: String)
    /** Only the photos (the server has the request: they are not needed any more). */
    fun deleteFiles(id: String)
    /** Saves a photo; the returned reference is what [readFile] takes. */
    fun putFile(id: String, index: Int, bytes: ByteArray): String
    fun readFile(ref: String): ByteArray?
    /** R249: saves a photo that is already a file (the draft's prepared JPEG) as a COPY, streamed, so nothing of it is held in memory. The draft keeps its file until the server has accepted the request (a refused Create leaves the draft whole). */
    fun putFileFrom(id: String, index: Int, file: File): String = putFile(id, index, file.readBytes())
    /** R249: the size of a saved photo, 0 when it is gone. */
    fun fileLength(ref: String): Long = readFile(ref)?.size?.toLong() ?: 0L
}

open class MemoryCreateQueueStore : CreateQueueStore {
    private val jobs = LinkedHashMap<String, String>()
    private val files = HashMap<String, ByteArray>()
    @Synchronized override fun all() = jobs.values.mapNotNull { QueueCodec.decode(it) }
    @Synchronized override fun load(id: String) = jobs[id]?.let { QueueCodec.decode(it) }
    @Synchronized override fun save(job: QueuedCreate) { jobs[job.id] = QueueCodec.encode(job) }
    @Synchronized override fun delete(id: String) { jobs.remove(id); deleteFiles(id) }
    @Synchronized override fun deleteFiles(id: String) { files.keys.removeAll { it.startsWith("$id/") } }
    @Synchronized override fun putFile(id: String, index: Int, bytes: ByteArray): String = "$id/p$index.jpg".also { files[it] = bytes.copyOf() }
    @Synchronized override fun readFile(ref: String): ByteArray? = files[ref]?.copyOf()
    /** For tests: what is still on the "disk". */
    @get:Synchronized val fileCount: Int get() = files.size
    @Synchronized override fun fileLength(ref: String): Long = files[ref]?.size?.toLong() ?: 0L
}

/** One JSON file per request (written to a temporary file and renamed, so a kill never leaves half a request) and a folder of photos beside it. */
class FileCreateQueueStore(private val dir: File) : CreateQueueStore {
    private fun jobFile(id: String) = File(dir, "$id.json")
    private fun safe(id: String) = id.all { it.isLetterOrDigit() || it == '-' || it == '_' }

    override fun all(): List<QueuedCreate> = (dir.listFiles { f -> f.isFile && f.name.endsWith(".json") } ?: emptyArray()).mapNotNull { f -> runCatching { QueueCodec.decode(f.readText()) }.getOrNull() }
    override fun load(id: String): QueuedCreate? = if (!safe(id)) null else runCatching { jobFile(id).takeIf { it.isFile }?.readText()?.let { QueueCodec.decode(it) } }.getOrNull()
    override fun save(job: QueuedCreate) {
        require(safe(job.id)) { "bad request id" }
        dir.mkdirs()
        val tmp = File(dir, "${job.id}.json.tmp")
        tmp.writeText(QueueCodec.encode(job))
        if (!tmp.renameTo(jobFile(job.id))) { jobFile(job.id).delete(); check(tmp.renameTo(jobFile(job.id))) { "could not save the request" } }
    }
    override fun delete(id: String) { if (!safe(id)) return; jobFile(id).delete(); deleteFiles(id) }
    override fun deleteFiles(id: String) { if (safe(id)) File(dir, id).deleteRecursively() }
    override fun putFile(id: String, index: Int, bytes: ByteArray): String {
        require(safe(id)) { "bad request id" }
        val folder = File(dir, id).also { it.mkdirs() }
        val name = "p$index.jpg"
        val tmp = File(folder, "$name.tmp")
        tmp.writeBytes(bytes)
        check(tmp.renameTo(File(folder, name)) || File(folder, name).let { it.delete(); tmp.renameTo(it) }) { "could not save the photo" }
        return "$id/$name"
    }
    override fun readFile(ref: String): ByteArray? {
        if (ref.contains("..") || ref.startsWith("/")) return null
        return runCatching { File(dir, ref).takeIf { it.isFile }?.readBytes() }.getOrNull()
    }
    override fun putFileFrom(id: String, index: Int, file: File): String {
        require(safe(id)) { "bad request id" }
        val folder = File(dir, id).also { it.mkdirs() }
        val name = "p$index.jpg"
        val target = File(folder, name)
        file.copyTo(target, overwrite = true)
        return "$id/$name"
    }
    override fun fileLength(ref: String): Long = if (ref.contains("..") || ref.startsWith("/")) 0L else File(dir, ref).takeIf { it.isFile }?.length() ?: 0L
}

/** The saved form of a request. Hand-written (no serialization plugin in this app); unknown or broken files read as null and are ignored. */
object QueueCodec {
    fun encode(j: QueuedCreate): String = buildJsonObject {
        put("v", 1)
        put("id", j.id); j.owner?.let { put("owner", it) }
        put("brief", j.brief); j.title?.let { put("title", it) }
        put("options", options(j.options))
        put("files", JsonArray(j.files.map { f -> buildJsonObject { put("ref", f.ref); f.taken?.let { put("taken", it) }; f.lat?.let { put("lat", it) }; f.lon?.let { put("lon", it) }; f.serverId?.let { put("server", it) }
            f.src?.let { put("src", it) }; f.tz?.let { put("tz", it) }; f.gallery?.let { put("gallery", it) }; f.name?.let { put("name", it) } } }))
        put("library", JsonArray(j.library.map { JsonPrimitive(it) }))
        put("choices", buildJsonObject { for ((k, c) in j.choices) put(k, buildJsonObject { put("start", c.start); put("sound", c.sound) }) })
        j.intake?.let { put("intake", it) }; j.deck?.let { put("deck", it) }
        put("dictation", JsonArray(j.dictation.map { JsonPrimitive(it) })); put("clips", JsonArray(j.clips.map { JsonPrimitive(it) }))
        put("created", j.createdAt); put("status", j.status.name)
        put("attempts", j.attempts); put("netFailures", j.networkFailures); put("next", j.nextAttemptAt)
        j.message?.let { put("message", it) }; put("editable", j.editable)
        j.videoId?.let { put("videoId", it) }; put("first", j.firstVideo); j.note?.let { put("note", it) }
        j.priceToken?.let { put("priceToken", it) }; if (j.waitingWifi) put("wifi", true)
        if (j.waits.isNotEmpty()) put("waits", JsonArray(j.waits.map { w -> buildJsonObject { put("kind", w.kind.name); put("id", w.id); w.seconds?.let { put("sec", it) }; if (w.sound) put("sound", true); if (w.bytes > 0) put("bytes", w.bytes) } }))
        if (j.phoneVideos > 0) put("phoneVideos", j.phoneVideos); j.etaSeconds?.let { put("eta", it) }
        if (j.wifiSince > 0) put("wifiSince", j.wifiSince); if (j.wifiNotified) put("wifiNotified", true)
        if (j.needsCredits > 0) { put("needsCredits", j.needsCredits); put("creditBalance", j.creditBalance) }
    }.toString()

    fun decode(text: String): QueuedCreate? = try {
        val o = parseObject(text)
        val id = o.str("id") ?: return null
        QueuedCreate(
            id = id, owner = o.str("owner"), brief = o.str("brief").orEmpty(), title = o.str("title"), options = o.obj("options")?.let { options(it) } ?: CreateOptions(),
            files = o.arr("files")?.mapNotNull { e -> e.asObject()?.let { f -> f.str("ref")?.let { QueuedFile(it, f.str("taken"), f.num("lat"), f.num("lon"), f.str("server"), f.str("src"), f.str("tz"), f.str("gallery"), f.str("name")) } } } ?: emptyList(),
            library = o.arr("library")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList(),
            choices = o.obj("choices")?.entries?.mapNotNull { (k, v) -> v.asObject()?.let { c -> k to LibraryChoice(c.num("start") ?: 0.0, c.bool("sound") ?: false) } }?.toMap() ?: emptyMap(),
            intake = o.obj("intake"), deck = o.str("deck"),
            dictation = o.arr("dictation")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList(), clips = o.arr("clips")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList(),
            createdAt = (o["created"] as? JsonPrimitive)?.content?.toLongOrNull() ?: 0L,
            status = o.str("status")?.let { s -> QueueStatus.entries.firstOrNull { it.name == s } } ?: QueueStatus.Waiting,
            attempts = o.int("attempts") ?: 0, networkFailures = o.int("netFailures") ?: 0, nextAttemptAt = (o["next"] as? JsonPrimitive)?.content?.toLongOrNull() ?: 0L,
            message = o.str("message"), editable = o.bool("editable") ?: false, videoId = o.str("videoId"), firstVideo = o.bool("first") ?: false, note = o.str("note"),
            priceToken = o.str("priceToken"), waitingWifi = o.bool("wifi") ?: false,
            waits = o.arr("waits")?.mapNotNull { e -> e.asObject()?.let { w -> val k = w.str("kind")?.let { n -> MediaWait.Kind.entries.firstOrNull { it.name == n } }; val i = w.str("id"); if (k == null || i == null) null else MediaWait(k, i, w.num("sec"), w.bool("sound") ?: false, w.num("bytes")?.toLong() ?: 0L) } } ?: emptyList(),
            phoneVideos = o.int("phoneVideos") ?: 0, etaSeconds = o.num("eta"), wifiSince = o.num("wifiSince")?.toLong() ?: 0L, wifiNotified = o.bool("wifiNotified") ?: false,
            needsCredits = o.int("needsCredits") ?: 0, creditBalance = o.int("creditBalance") ?: 0,
        )
    } catch (e: Exception) { null }

    private fun options(o: CreateOptions): JsonObject = buildJsonObject {
        put("minutes", o.minutes); o.look?.let { put("look", it.wire) }; put("captions", o.captions)
        put("platform", o.platform); put("aspect", o.aspect); put("resolution", o.resolution); put("language", o.language)
        o.suggestedCredits?.let { put("suggestedCredits", it) }
        put("style", o.style); o.backgroundWish?.let { put("backgroundWish", it) }
        o.watermarkMode?.let { put("watermarkMode", it) }; o.watermarkPresence?.let { put("watermarkPresence", it) }
        put("creditsMultiplier", o.creditsMultiplier)
        put("lookChoice", buildJsonObject {
            put("look", o.lookChoice.look)
            put("cast", JsonArray(o.lookChoice.cast.map { JsonPrimitive(it) })); put("extras", JsonArray(o.lookChoice.extras.map { JsonPrimitive(it) }))
        })
        o.ownMediaOnly?.let { put("ownMediaOnly", it) }
        if (!o.backdrop.isAuto) put("backdrop", buildJsonObject { put("id", o.backdrop.id); o.backdrop.media?.let { put("media", it) }; o.backdrop.from?.let { put("from", it) } })   // R485
        if (!o.sound.isDefault) put("sound", buildJsonObject { o.sound.voice?.let { put("voice", it) }; o.sound.mood?.let { put("mood", it) }; o.sound.track?.let { put("track", it) }; o.sound.pace?.let { put("pace", it) } })   // R476 / R477
        if (!o.brandOn) put("brandOn", false)   // R474
        o.scriptMode?.let { put("scriptMode", it) }   // slice 7
        o.webAddress?.let { put("webAddress", it) }   // R475
        if (o.documents.isNotEmpty()) put("documents", DocRef.list(o.documents))   // R408: the attached text goes with the saved request
        if (o.coldOpen) put("coldOpen", true)   // R333
        if (o.autoLength) put("autoLength", true)   // R283
        if (!o.v2.isDefault) put("v2", buildJsonObject {   // R363: the send-ready choices of the Video settings sheet (a queued request starts later, with the same fields)
            o.v2.ingredients?.let { put("ingredients", JsonArray(it.map { id -> JsonPrimitive(id) })) }
            o.v2.sketchStyle?.let { put("sketchStyle", it) }
            if (o.v2.cutout != "off") put("cutout", o.v2.cutout)
            if (o.v2.split) put("split", true)
            if (o.v2.musicOff) put("musicOff", true)
            o.v2.dub?.let { put("dub", it) }
            if (o.v2.polish) put("polish", true)
            if (o.v2.polish && o.v2.tighten) put("tighten", true)
            if (o.v2.soften) put("soften", true)
            if (o.v2.motionDynamic) put("motionDynamic", true)   // R341
            if (o.v2.motionReduced) put("motionReduced", true)
        })
        o.template?.let { t -> put("template", buildJsonObject { put("id", t.id); put("version", t.version); put("touched", JsonArray(t.touched.map { JsonPrimitive(it) })); put("governs", JsonArray(t.governs.map { JsonPrimitive(it) })) }) }   // templates: saved with the request, so a later send carries the same template
    }

    private fun options(o: JsonObject): CreateOptions {
        val d = CreateOptions()
        val lc = o.obj("lookChoice")
        return CreateOptions(
            minutes = o.num("minutes") ?: d.minutes, look = o.str("look")?.let { w -> VideoLook.entries.firstOrNull { it.wire == w } }, captions = o.bool("captions") ?: true,
            platform = o.str("platform") ?: d.platform, aspect = o.str("aspect") ?: d.aspect, resolution = o.str("resolution") ?: d.resolution, language = o.str("language") ?: d.language,
            suggestedCredits = o.int("suggestedCredits"), style = o.str("style") ?: d.style, backgroundWish = o.str("backgroundWish"),
            watermarkMode = o.str("watermarkMode"), watermarkPresence = o.str("watermarkPresence"), creditsMultiplier = o.int("creditsMultiplier") ?: 1,
            lookChoice = LookChoice(lc?.str("look") ?: LookChoice.AUTO, lc?.arr("cast")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList(), lc?.arr("extras")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList()),
            backdrop = o.obj("backdrop")?.let { b -> b.str("id")?.let { BackdropChoice(it, b.str("media"), b.str("from")) } } ?: BackdropChoice(),   // R485
            sound = o.obj("sound")?.let { x -> SoundChoice(x.str("voice"), x.str("mood"), x.str("track"), x.str("pace")) } ?: SoundChoice(), brandOn = o.bool("brandOn") ?: true,
            scriptMode = o.str("scriptMode"), webAddress = o.str("webAddress"),
            ownMediaOnly = o.bool("ownMediaOnly"), autoLength = o.bool("autoLength") ?: false, coldOpen = o.bool("coldOpen") ?: false,
            documents = o.arr("documents")?.mapNotNull { DocRef.fromJson(it) } ?: emptyList(),
            v2 = o.obj("v2")?.let { v -> V2Choice(v.arr("ingredients")?.mapNotNull { (it as? JsonPrimitive)?.content }, v.str("sketchStyle"), v.str("cutout") ?: "off", v.bool("split") ?: false, v.bool("musicOff") ?: false, v.str("dub"), v.bool("polish") ?: false, v.bool("tighten") ?: false, v.bool("soften") ?: false, v.bool("motionDynamic") ?: false, v.bool("motionReduced") ?: false) } ?: V2Choice(),
            template = o.obj("template")?.let { t -> t.str("id")?.let { id -> TemplateChoice(id, t.int("version") ?: 1, t.arr("touched")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList(), t.arr("governs")?.mapNotNull { (it as? JsonPrimitive)?.content } ?: emptyList()) } },
        )
    }
}

/** What was told to the app about the queue (the Videos list listens). Delivered synchronously, on whichever thread did the work. */
sealed interface QueueEvent {
    /** The request changed (progress, paused, failed...): [job] is its saved state. */
    data class Changed(val job: QueuedCreate) : QueueEvent
    /** The server took the request. [started] has what its answer said, when this process got it. */
    data class Accepted(val job: QueuedCreate, val started: StartedVideo?) : QueueEvent
    data class Removed(val id: String) : QueueEvent
}

fun interface QueueListener { fun on(event: QueueEvent) }

/** Plans the next run of a request when the app may not be around: WorkManager on Android, nothing in tests. */
interface QueueScheduler {
    /** [expedited]: right now and as soon as the system allows (the first try of a new request); otherwise after [delayMillis], when there is a connection. */
    fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean)
    fun cancel(id: String)

    object None : QueueScheduler {
        override fun schedule(id: String, delayMillis: Long, expedited: Boolean, fromWorker: Boolean) = Unit
        override fun cancel(id: String) = Unit
    }
}

/** A local notification when a send that went on in the background ended (until there is push). */
interface QueueNotifier {
    fun sent(job: QueuedCreate)
    fun couldNotSend(job: QueuedCreate)
    /** R253 (spec 3.6): the request has waited for Wi-Fi for 30 minutes: "Your video is waiting for Wi-Fi", with the one action "Use mobile data". [bytesLeft] 0 when unknown. */
    fun waitingWifi(job: QueuedCreate, bytesLeft: Long) {}
}

/** R253 (spec 3.6, "Waiting too long"): after 30 minutes of waiting for Wi-Fi a request says so once, in a notification. */
object WifiWait {
    const val NOTIFY_AFTER_MILLIS = 30 * 60_000L
    fun due(since: Long, notified: Boolean, now: Long): Boolean = since > 0 && !notified && now - since >= NOTIFY_AFTER_MILLIS
}

sealed interface RunResult {
    data class Accepted(val job: QueuedCreate) : RunResult
    /** Not done: [afterMillis] from now it tries again by itself (or sooner when the connection is back). */
    data class Retry(val job: QueuedCreate, val afterMillis: Long) : RunResult
    /** It will not go on by itself. [error] is what stopped it, when this run saw it. */
    data class Terminal(val job: QueuedCreate, val error: ApiError?) : RunResult
    /** Nobody is signed in (or the session ended): nothing was lost, it goes on after the next sign-in. */
    data object SignedOut : RunResult
    data object Gone : RunResult
}

/**
 * Runs queued requests. One run per request at a time (the app and the worker may both ask); every step is saved before the next, so a run that dies anywhere is
 * simply continued by the next one: files that have a server id are never uploaded again, and generate is always called with the request's own id.
 */
class CreateQueueRunner(
    private val store: CreateQueueStore,
    private val backend: () -> Backend?,
    /** The signed-in account's id, null when nobody is signed in. */
    private val owner: () -> String? = { "me" },
    private val clock: () -> Long = System::currentTimeMillis,
    var scheduler: QueueScheduler = QueueScheduler.None,
    private val io: CoroutineDispatcher = Dispatchers.IO,
    private val replayDelayMillis: Long = 1500L,
    private val maxTries: Int = QueueBackoff.MAX_TRIES,
    private val parallelFiles: Int = QueueBackoff.PARALLEL_FILES,
    var notifier: QueueNotifier? = null,
    /** R249 (spec 3.6): the shared network rule. A request with a lot still to send on mobile data waits for Wi-Fi (its card says so); "Use mobile data" or Settings lifts it. Null: no rule. */
    private val gate: UploadGate? = null,
    /** R253 (C3b): the phone videos a request may still be waiting for. Null: no request ever waits for videos. */
    var media: MediaSource? = null,
    /** R340: reviews a request again after a 409 `price_changed` (the brief with `credits_for`, built from the saved request). Null: the request is sent once more without a token. */
    var repricer: (suspend (QueuedCreate) -> Reprice)? = null,
) {
    private val listeners = CopyOnWriteArrayList<QueueListener>()
    private val locks = ConcurrentHashMap<String, Mutex>()
    private class Gone : Exception()
    /** R340: requests the Create screen is still waiting on: a 409 there goes back to the screen (it shows the new number in its confirmation); every other request is reviewed again silently. */
    private val foreground: MutableSet<String> = ConcurrentHashMap.newKeySet()
    fun holdForeground(id: String) { foreground += id }
    fun releaseForeground(id: String) { foreground -= id }
    companion object { const val SAFETY_NET_MILLIS = 20_000L; const val WIFI_LOOK_MILLIS = 15 * 60_000L; const val MEDIA_LOOK_MILLIS = 60_000L; const val MEDIA_BLOCKED_LOOK_MILLIS = 15 * 60_000L; const val NEEDS_CREDITS_LOOK_MILLIS = 15 * 60_000L; const val PRICE_LOOK_MILLIS = 60_000L }

    fun addListener(l: QueueListener) { listeners += l }
    fun removeListener(l: QueueListener) { listeners -= l }
    private fun emit(e: QueueEvent) { for (l in listeners) runCatching { l.on(e) } }

    /** The requests of the signed-in account (finished ones the app has not yet taken over included). */
    fun jobs(): List<QueuedCreate> { val me = owner(); return store.all().filter { it.owner == null || it.owner == me }.sortedByDescending { it.createdAt } }

    /**
     * The same for photos that are already files of the draft (R249: prepared and uploaded when they were attached): the request copies the files (streamed, never read into memory) and keeps the
     * id of every photo that is already up, so only what is not up yet is sent. The order of [photos] is the order of the photos in the video.
     */
    suspend fun enqueueInputs(job: QueuedCreate, photos: List<QueueInput>): QueuedCreate {
        val saved = withContext(io) {
            val files = photos.mapIndexed { i, p ->
                val ref = when { p.file != null -> store.putFileFrom(job.id, i, p.file); p.bytes != null -> store.putFile(job.id, i, p.bytes); else -> return@mapIndexed null }
                QueuedFile(ref, p.meta?.taken, p.meta?.lat, p.meta?.lon, p.serverId, p.meta?.src, p.meta?.tz, p.meta?.gallery, p.meta?.name)
            }.filterNotNull()
            job.copy(files = files, owner = job.owner ?: owner()).also { store.save(it) }
        }
        emit(QueueEvent.Changed(saved))
        scheduler.schedule(saved.id, SAFETY_NET_MILLIS, expedited = false, fromWorker = false)
        return saved
    }

    /** Saves a new request (its photos as files) and plans its first try at once. The card is already on screen: this only makes it durable. */
    suspend fun enqueue(job: QueuedCreate, photos: List<ByteArray>, metas: List<PhotoMeta?>): QueuedCreate {
        val saved = withContext(io) {
            val files = photos.mapIndexed { i, bytes -> store.putFile(job.id, i, bytes).let { ref -> val m = metas.getOrNull(i); QueuedFile(ref, m?.taken, m?.lat, m?.lon, null, m?.src, m?.tz, m?.gallery, m?.name) } }
            job.copy(files = files, owner = job.owner ?: owner()).also { store.save(it) }
        }
        emit(QueueEvent.Changed(saved))
        scheduler.schedule(saved.id, SAFETY_NET_MILLIS, expedited = false, fromWorker = false)   // if the app is killed before its own first try ends, the system still sends it
        return saved
    }

    suspend fun run(id: String, viaWorker: Boolean = false): RunResult = locks.getOrPut(id) { Mutex() }.withLock { runLocked(id, viaWorker) }

    /** Try again now (the person tapped it, the app came back, the connection is back): the wait is cancelled and the counters start again; what is already up stays up. */
    suspend fun retryNow(id: String, viaWorker: Boolean = false): RunResult {
        val j = store.load(id) ?: return RunResult.Gone
        if (j.status == QueueStatus.Accepted) return RunResult.Accepted(j)
        if (j.status == QueueStatus.Failed) save(j.copy(status = QueueStatus.Waiting, attempts = 0, networkFailures = 0, nextAttemptAt = 0, message = null, editable = false))
        return run(id, viaWorker)
    }

    /** Runs every unfinished request of the signed-in account whose time has come ([ignoreWait]: the connection is back, or the app is on screen: do not wait). Failed ones wait for the person. */
    suspend fun resumeAll(ignoreWait: Boolean) {
        val due = jobs().filter { it.status != QueueStatus.Accepted && it.status != QueueStatus.Failed && (ignoreWait || it.nextAttemptAt <= clock()) }
        coroutineScope { for (j in due) launch { run(j.id) } }
    }

    /** The app is leaving the screen: ask the system to carry on with every unfinished request as soon as it can (expedited where it allows), even if this process is killed. */
    fun handoff() { for (j in jobs()) if (j.status != QueueStatus.Accepted && j.status != QueueStatus.Failed) scheduler.schedule(j.id, 0, expedited = true, fromWorker = false) }

    /** The person removed it (or edited it back into Create): everything saved for it goes. */
    fun remove(id: String, cancelWaits: Boolean = true) {
        scheduler.cancel(id)
        if (cancelWaits) store.load(id)?.waits?.forEach { w -> runCatching { media?.cancel(w) } }   // videos the request was still waiting for stop uploading (and a transient copy on the server goes)
        store.delete(id); gate?.report("job:$id", 0); emit(QueueEvent.Removed(id))
    }

    /** "Try again" on the videos of a request that did not upload: each failed one starts again, then the request goes on. */
    suspend fun retryWaits(id: String): RunResult {
        val j = store.load(id) ?: return RunResult.Gone
        for (w in j.waits) { val st = media?.state(w); if (st is WaitState.Failed && st.canRetry) media?.retry(w) }
        return retryNow(id)
    }

    /** R294: "Try now" on a request whose phone videos are waiting for their next automatic try: each wait is skipped and its try starts at once. The request itself is looked at again when one finishes. */
    fun tryNowWaits(id: String) {
        val j = store.load(id) ?: return
        for (w in j.waits) { if (media?.state(w) is WaitState.Backoff) media?.tryNow(w) }
    }

    /** "Skip them": the videos that did not upload are left out and the video is made with the rest. */
    suspend fun skipFailedWaits(id: String): RunResult {
        val j = store.load(id) ?: return RunResult.Gone
        val skip = j.waits.filter { w -> media?.state(w).let { it == null || it is WaitState.Failed || it == WaitState.Lost } }
        if (skip.isNotEmpty()) {
            skip.forEach { w -> runCatching { media?.cancel(w) } }
            runCatching { save(j.copy(waits = j.waits - skip.toSet(), phoneVideos = (j.phoneVideos - skip.size).coerceAtLeast(0))) }
        }
        return retryNow(id)
    }

    /** The server lists this request's video now: the saved record has done its job. */
    fun forget(id: String) { scheduler.cancel(id); store.delete(id) }

    fun cancelAll() { for (j in store.all()) scheduler.cancel(j.id) }

    fun job(id: String): QueuedCreate? = store.load(id)

    /** The saved photos of a request, for "Edit and send again". */
    fun photos(job: QueuedCreate): List<RestoredPhoto> = job.files.mapNotNull { f -> store.readFile(f.ref)?.let { RestoredPhoto(it, f.meta) } }

    private fun save(job: QueuedCreate): QueuedCreate {
        if (store.load(job.id) == null) throw Gone()   // removed while it was running
        store.save(job)
        emit(QueueEvent.Changed(job))
        return job
    }

    private suspend fun runLocked(id: String, viaWorker: Boolean): RunResult {
        var job = store.load(id) ?: return RunResult.Gone
        val me = owner() ?: return RunResult.SignedOut
        if (job.owner != null && job.owner != me) return RunResult.Gone   // another account's request: left alone, never sent from this one
        when (job.status) {
            QueueStatus.Accepted -> return RunResult.Accepted(job)
            QueueStatus.Failed -> return RunResult.Terminal(job, null)
            else -> Unit
        }
        val b = backend() ?: return fail(job, QueueVerdict.Terminal(ApiError.Server.message, editable = false), null, viaWorker)
        var uploading = job.filesLeft
        val wifiSinceBefore = job.wifiSince; val wifiNotifiedBefore = job.wifiNotified
        try {
            job = save(job.copy(status = QueueStatus.Sending, nextAttemptAt = 0, waitingWifi = false, wifiSince = 0L, wifiNotified = false, needsCredits = 0, creditBalance = 0))
            // R249: a lot still to send on mobile data waits for Wi-Fi (spec 3.6): saved as paused with its own flag, looked at again every few minutes and when the connection changes
            gate?.let { g ->
                val left = job.files.filter { it.serverId == null }.sumOf { store.fileLength(it.ref) }
                g.report("job:$id", left)
                if (left > 0 && g.hold() == UploadRules.Hold.Wifi) {
                    val since = wifiSinceBefore.takeIf { it > 0 } ?: clock()
                    var held = save(job.copy(status = QueueStatus.Paused, waitingWifi = true, wifiSince = since, wifiNotified = wifiNotifiedBefore, nextAttemptAt = clock() + WIFI_LOOK_MILLIS))
                    if (WifiWait.due(since, wifiNotifiedBefore, clock())) { runCatching { notifier?.waitingWifi(held, left) }; held = save(held.copy(wifiNotified = true)) }
                    scheduler.schedule(job.id, WIFI_LOOK_MILLIS, expedited = false, fromWorker = viaWorker)
                    return RunResult.Retry(held, WIFI_LOOK_MILLIS)
                }
            }
            job = uploadFiles(job, b)
            gate?.report("job:$id", 0)
            uploading = false
            // R253 (C3b): phone videos still being cut, uploaded or prepared: the request waits on the device (like photos), takes what is ready, and goes on when none is left
            if (job.waits.isNotEmpty()) {
                val (taken, done) = MediaWaits.take(job, media)
                if (done.isNotEmpty()) { job = save(taken); done.forEach { w -> runCatching { media?.release(w) } } }
                if (job.waits.isNotEmpty()) {
                    val v = MediaWaits.view(job.waits, media)
                    val wifi = v.heldWifi > 0 && v.busy == 0
                    val still = v.blocked || wifi || (v.heldOffline > 0 && v.busy == 0)
                    val wait = if (v.blocked) MEDIA_BLOCKED_LOOK_MILLIS else MEDIA_LOOK_MILLIS
                    val since = if (wifi) wifiSinceBefore.takeIf { it > 0 } ?: clock() else 0L
                    var held = save(job.copy(status = if (still) QueueStatus.Paused else QueueStatus.Waiting, waitingWifi = wifi, wifiSince = since, wifiNotified = wifi && wifiNotifiedBefore, nextAttemptAt = clock() + wait))
                    if (wifi && WifiWait.due(since, wifiNotifiedBefore, clock())) { runCatching { notifier?.waitingWifi(held, v.bytesLeft) }; held = save(held.copy(wifiNotified = true)) }
                    scheduler.schedule(job.id, wait, expedited = false, fromWorker = viaWorker)
                    return RunResult.Retry(held, wait)
                }
            }
            if (job.files.isEmpty() && job.library.isEmpty() && job.deck == null && job.clips.isEmpty() && job.brief.isBlank()) {
                return fail(job, QueueVerdict.Terminal(Txt.s(R.string.queue_nothing_left), editable = false), null, viaWorker)
            }
            val ids = job.files.map { it.serverId.orEmpty() }
            val meta = PhotoMeta.requestJson(ids, job.files.map { it.meta })
            com.videomk.app.DebugHooks.note("media_meta", meta?.values?.joinToString(" ") { v -> ((v as? JsonObject)?.filterKeys { it != "lat" && it != "lon" } ?: v).toString() } ?: "none")   // debug builds only: the time facts Create sends, never the place
            val start = suspend { b.startVideo(job.brief, job.id, job.options, ids, meta, job.library, job.intake, job.deck, job.dictation, job.clips, job.choices, job.priceToken) }
            // A dropped answer does not mean a dropped request: ask once more with the SAME request id (safe: the server returns the video it already started).
            // R340: a 409 `price_changed` of a request nobody is watching is reviewed again silently (at most twice per run), never marked "Didn't finish"
            var reprices = 0
            var accepted: StartedVideo? = null
            while (accepted == null) {
                try { accepted = try { start() } catch (e: ApiError.Network) { delay(replayDelayMillis); start() } }
                catch (e: ApiError.PriceChanged) {
                    if (id in foreground) throw e   // the Create screen shows the new number itself
                    if (reprices++ >= MAX_RE_REVIEWS) return waitForLater(job, viaWorker)
                    when (val r = repricer?.invoke(job) ?: Reprice.Unavailable) {
                        is Reprice.Token -> job = save(job.copy(priceToken = r.token))
                        Reprice.Unavailable -> job = save(job.copy(priceToken = null))
                        is Reprice.NeedsCredits -> return needsCredits(job, r, viaWorker)
                    }
                }
            }
            val started: StartedVideo = accepted
            val done = save(job.copy(status = QueueStatus.Accepted, videoId = started.videoId, firstVideo = started.firstVideo, note = started.note, message = null, nextAttemptAt = 0))
            store.deleteFiles(id)   // the server has everything: the photos on the phone are only the person's own
            emit(QueueEvent.Accepted(done, started))
            if (viaWorker) notifier?.sent(done)
            return RunResult.Accepted(done)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Gone) {
            return RunResult.Gone
        } catch (e: ApiError) {
            return handle(store.load(id) ?: return RunResult.Gone, e, uploading, viaWorker)
        } catch (e: Exception) {
            return handle(store.load(id) ?: return RunResult.Gone, ApiError.Server, uploading, viaWorker)
        }
    }

    /** Uploads every photo that has no server id yet (a few at a time); each success is saved at once. A lost connection stops the rest; any other failure lets the others finish first. */
    private suspend fun uploadFiles(start: QueuedCreate, b: Backend): QueuedCreate {
        var job = start
        val todo = job.files.filter { it.serverId == null }.map { it.ref }
        if (todo.isEmpty()) return job
        val gate = Semaphore(parallelFiles)
        val lock = Any()
        var firstError: ApiError? = null
        var offline = false
        coroutineScope {
            for (ref in todo) launch {
                gate.withPermit {
                    if (offline) return@withPermit
                    val bytes = withContext(io) { store.readFile(ref) }
                    if (bytes == null) {   // the file is gone (the phone cleaned it): the request goes on without it
                        synchronized(lock) { job = save(job.copy(files = job.files.filterNot { it.ref == ref })) }
                        return@withPermit
                    }
                    try {
                        val id = b.uploadPhotos(listOf(bytes)) { _, _ -> }.single()
                        synchronized(lock) { job = save(job.copy(files = job.files.map { if (it.ref == ref) it.copy(serverId = id) else it }, networkFailures = 0)) }
                    } catch (e: CancellationException) {
                        throw e
                    } catch (e: Gone) {
                        throw e
                    } catch (e: ApiError) {
                        synchronized(lock) { if (e is ApiError.Network) offline = true; if (firstError == null || e is ApiError.Unauthorized) firstError = e }
                    }
                }
            }
        }
        firstError?.let { e -> throw (if (offline) ApiError.Network else e) }
        return job
    }

    private fun handle(job: QueuedCreate, e: ApiError, uploading: Boolean, viaWorker: Boolean): RunResult = when (val v = QueueVerdict.of(e, uploading)) {
        QueueVerdict.Network -> {
            val n = job.networkFailures + 1
            val wait = QueueBackoff.delayMillis(n)
            val paused = save(job.copy(status = QueueStatus.Paused, networkFailures = n, nextAttemptAt = clock() + wait, message = null))
            scheduler.schedule(job.id, wait, expedited = false, fromWorker = viaWorker)
            RunResult.Retry(paused, wait)
        }
        QueueVerdict.Transient -> {
            val n = job.attempts + 1
            if (n >= maxTries) fail(job.copy(attempts = n), QueueVerdict.Terminal(Txt.n(R.plurals.queue_failed_tries, n), editable = false), e, viaWorker)
            else {
                val wait = QueueBackoff.delayMillis(n)
                val waiting = save(job.copy(status = QueueStatus.Waiting, attempts = n, nextAttemptAt = clock() + wait, message = null))
                scheduler.schedule(job.id, wait, expedited = false, fromWorker = viaWorker)
                RunResult.Retry(waiting, wait)
            }
        }
        QueueVerdict.SignedOut -> { save(job.copy(status = QueueStatus.Waiting)); RunResult.SignedOut }
        // R340: a 409 that reached here came from a request the Create screen is waiting on (the app dismisses it and re-reviews on the screen): nothing is marked failed
        QueueVerdict.Reprice -> if (job.id in foreground) RunResult.Terminal(job, e) else waitForLater(job, viaWorker)
        is QueueVerdict.Terminal -> fail(job, v, e, viaWorker)
    }

    /** R340: the review (after a 409) says the wallet cannot pay: nothing is started, the card says "Needs N credits" (not "Didn't finish"), and the request is looked at again later (the balance may have grown). */
    private fun needsCredits(job: QueuedCreate, r: Reprice.NeedsCredits, viaWorker: Boolean): RunResult {
        val held = save(job.copy(status = QueueStatus.Paused, needsCredits = r.needed.coerceAtLeast(1), creditBalance = r.balance, nextAttemptAt = clock() + NEEDS_CREDITS_LOOK_MILLIS, message = null))
        scheduler.schedule(job.id, NEEDS_CREDITS_LOOK_MILLIS, expedited = false, fromWorker = viaWorker)
        return RunResult.Retry(held, NEEDS_CREDITS_LOOK_MILLIS)
    }

    /** R340: two silent reviews did not settle the price: the request waits as "Waiting to start" and is tried again later (next launch or the planned time); it never fails. */
    private fun waitForLater(job: QueuedCreate, viaWorker: Boolean): RunResult {
        val waiting = save(job.copy(status = QueueStatus.Waiting, nextAttemptAt = clock() + PRICE_LOOK_MILLIS, message = null))
        scheduler.schedule(job.id, PRICE_LOOK_MILLIS, expedited = false, fromWorker = viaWorker)
        return RunResult.Retry(waiting, PRICE_LOOK_MILLIS)
    }

    private fun fail(job: QueuedCreate, v: QueueVerdict.Terminal, e: ApiError?, viaWorker: Boolean): RunResult {
        gate?.report("job:${job.id}", 0)
        val failed = try { save(job.copy(status = QueueStatus.Failed, message = v.message, editable = v.editable, nextAttemptAt = 0)) } catch (g: Gone) { return RunResult.Gone }
        if (viaWorker) notifier?.couldNotSend(failed)
        return RunResult.Terminal(failed, e)
    }
}
