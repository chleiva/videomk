package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File

/**
 * The durable long-video request (R205 style, R228 slice A): what the Create tap saves BEFORE anything is sent, and the state machine that carries it from the tap to a started job.
 * The states are saved at every step, so a killed app, a reboot or a lost connection continues from the last one and never starts a job twice (the one `client_request_id` is reused
 * by every retry of Start; the server answers a repeat with `duplicate: true` and charges nothing).
 *
 * Slice B stores the request here and stops (Create says "Coming in the next build"); slice C adds the runner that uploads (R216 part loop behind a `PartUploader`), asks the exact price
 * again, calls `POST /long-videos` and moves the state with [LvQueueMachine.next].
 */
enum class LvQueueState { WaitingWifi, Uploading, Quoting, PriceChanged, WaitingCredits, Starting, Started, Failed }

/** One video of a request: the file on the phone (a content URI as text), its facts, the optional trim and, once uploaded, the server's `upload_id`. */
data class LvQueuedVideo(
    val id: String, val uri: String, val name: String, val sizeBytes: Long?, val facts: LvFacts?, val trim: LvTrim?, val uploadId: String? = null,
    /** Slice C: the upload slot in flight ([slotId] is the `upload_id` the server gave; it becomes [uploadId] when `complete` answered), the parts that arrived (number to ETag), when the links were asked for, bytes sent, fresh-link asks. */
    val slotId: String? = null, val partSize: Long? = null, val etags: Map<Int, String> = emptyMap(), val slotAt: Long = 0L, val sent: Long = 0L, val reslots: Int = 0,
    /** The poster taken on the phone (a file in the app's own folder), or null. */
    val poster: String? = null,
    /** The phone's own word for the file type (`video/mp4`, ...), or null; the slot takes only the types the server lists. */
    val mime: String? = null,
    /** R237: the id of a My media video used as it is (no upload: the server reads it from the library). */
    val libraryId: String? = null,
) {
    val uploaded: Boolean get() = uploadId != null || libraryId != null
    /** The same video with no upload in flight (a slot that is gone, or "Upload again"). */
    fun withoutSlot(): LvQueuedVideo = copy(uploadId = null, slotId = null, partSize = null, etags = emptyMap(), slotAt = 0L, sent = 0L)

    fun toJson(): JsonObject = buildJsonObject {
        put("id", id); put("uri", uri); put("name", name)
        sizeBytes?.let { put("size_bytes", it) }
        facts?.let { f -> put("facts", buildJsonObject {
            put("seconds", f.seconds); f.width?.let { put("width", it) }; f.height?.let { put("height", it) }; f.codec?.let { put("codec", it) }; f.bitDepth?.let { put("bit_depth", it) }
            f.hasAudio?.let { put("has_audio", it) }; f.sizeBytes?.let { put("size_bytes", it) }
        }) }
        trim?.let { put("trim", it.toJson()) }
        uploadId?.let { put("upload_id", it) }
        slotId?.let { put("slot_id", it) }; partSize?.let { put("part_size", it) }
        if (etags.isNotEmpty()) put("etags", JsonObject(etags.entries.associate { it.key.toString() to JsonPrimitive(it.value) }))
        if (slotAt > 0) put("slot_at", slotAt); if (sent > 0) put("sent", sent); if (reslots > 0) put("reslots", reslots)
        poster?.let { put("poster", it) }; mime?.let { put("mime", it) }; libraryId?.let { put("library_id", it) }
    }

    companion object {
        fun fromJson(o: JsonObject): LvQueuedVideo? {
            val f = o.obj("facts")?.let { x -> LvFacts(x.num("seconds") ?: return@let null, x.int("width"), x.int("height"), x.str("codec"), x.int("bit_depth"), x.bool("has_audio"), x.num("size_bytes")?.toLong()) }
            return LvQueuedVideo(o.str("id") ?: return null, o.str("uri") ?: return null, o.str("name") ?: "", o.num("size_bytes")?.toLong(), f, o.obj("trim")?.let { t -> LvTrim(t.num("start_s") ?: return null, t.num("end_s") ?: return null) }, o.str("upload_id"),
                o.str("slot_id"), o.num("part_size")?.toLong(), o.obj("etags")?.mapNotNull { (k, v) -> k.toIntOrNull()?.let { n -> (v as? JsonPrimitive)?.takeIf { x -> x.isString }?.let { x -> n to x.content } } }?.toMap() ?: emptyMap(),
                o.num("slot_at")?.toLong() ?: 0L, o.num("sent")?.toLong() ?: 0L, o.int("reslots") ?: 0, o.str("poster"), o.str("mime"), o.str("library_id"))
        }
    }
}

/**
 * The request: [id] is the `client_request_id` ("lv-" + UUID, generated at the tap, kept until the job is terminal). [shownCredits] is the price the person saw: a different exact price after
 * the upload asks again ([LvQueueState.PriceChanged]). [jobId] is set when the server accepted the Start.
 */
data class LvRequest(
    val id: String, val createdAt: Long, val owner: String?, val videos: List<LvQueuedVideo>, val prompt: String, val targetSeconds: Int?,
    val language: String?, val mixedLanguages: Boolean, val shownCredits: Int?, val state: LvQueueState = LvQueueState.Uploading,
    val jobId: String? = null, val newCredits: Int? = null, val failureCode: String? = null, val failureMessage: String? = null, val wifiOnly: Boolean = false,
    /** Slice C: tries since the last step that worked (the R205 backoff), when the next try is due, and when a refused Start may be tried again (a daily limit's clock; epoch ms). */
    val attempts: Int = 0, val nextAttemptAt: Long = 0L, val failureUntilMs: Long? = null,
) {
    val allUploaded: Boolean get() = videos.isNotEmpty() && videos.all { it.uploaded }

    /** The Start body from the saved request (same `client_request_id` on every retry). */
    fun startRequest(): LvStartRequest = LvStartRequest(
        videos = videos.map { LvStartVideo(it.uploadId ?: "", it.name, it.trim, it.libraryId) }, clientRequestId = id, prompt = prompt, targetSeconds = targetSeconds, language = language, mixedLanguages = mixedLanguages,
    )

    fun toJson(): JsonObject = buildJsonObject {
        put("type", TYPE); put("id", id); put("created_at", createdAt); owner?.let { put("owner", it) }
        put("videos", JsonArray(videos.map { it.toJson() })); put("prompt", prompt)
        targetSeconds?.let { put("target_seconds", it) }; language?.let { put("language", it) }; put("mixed", mixedLanguages)
        shownCredits?.let { put("shown_credits", it) }; put("state", state.name)
        jobId?.let { put("job_id", it) }; newCredits?.let { put("new_credits", it) }; failureCode?.let { put("failure_code", it) }; failureMessage?.let { put("failure_message", it) }
        put("wifi_only", wifiOnly)
        if (attempts > 0) put("attempts", attempts); if (nextAttemptAt > 0) put("next_at", nextAttemptAt); failureUntilMs?.let { put("failure_until", it) }
    }

    companion object {
        /** The queue entry type, so the one WorkManager queue of slice C can tell it from a photo request. */
        const val TYPE = "LongVideoRequest"

        fun fromJson(o: JsonObject): LvRequest? {
            if (o.str("type") != TYPE) return null
            val vids = o.arr("videos")?.mapNotNull { it.asObject()?.let { v -> LvQueuedVideo.fromJson(v) } } ?: return null
            return LvRequest(
                id = o.str("id") ?: return null, createdAt = o.num("created_at")?.toLong() ?: 0L, owner = o.str("owner"), videos = vids, prompt = o.str("prompt") ?: "",
                targetSeconds = o.int("target_seconds"), language = o.str("language"), mixedLanguages = o.bool("mixed") ?: false, shownCredits = o.int("shown_credits"),
                state = runCatching { LvQueueState.valueOf(o.str("state") ?: "") }.getOrDefault(LvQueueState.Uploading), jobId = o.str("job_id"), newCredits = o.int("new_credits"),
                failureCode = o.str("failure_code"), failureMessage = o.str("failure_message"), wifiOnly = o.bool("wifi_only") ?: false,
                attempts = o.int("attempts") ?: 0, nextAttemptAt = o.num("next_at")?.toLong() ?: 0L, failureUntilMs = o.num("failure_until")?.toLong(),
            )
        }
    }
}

/** What happens to a request. */
sealed interface LvQueueEvent {
    data object WifiLost : LvQueueEvent
    data object WifiBack : LvQueueEvent
    /** One video's upload finished (the part loop of R216 ended and `complete` answered). */
    data class VideoUploaded(val videoId: String, val uploadId: String) : LvQueueEvent
    /** The quote taken from the uploaded files: [credits] against what the person saw. [ok] false: over the plan limit with the real length. */
    data class Quoted(val credits: Int, val ok: Boolean) : LvQueueEvent
    data object PriceAccepted : LvQueueEvent
    data object PriceDeclined : LvQueueEvent
    /** `POST /long-videos` answered 202, or 200 with `duplicate: true`: both are a started job. */
    data class StartAccepted(val jobId: String) : LvQueueEvent
    data class StartRefused(val error: LvError) : LvQueueEvent
    /** The person added credits (or the balance changed): the upload is kept, Start is tried again. */
    data object CreditsAdded : LvQueueEvent
    /** The app came back after a kill or a reboot: the request goes on from its saved state. */
    data object Restarted : LvQueueEvent
    data object Stopped : LvQueueEvent
    /** A refused Start that may work later (the daily limit's clock passed, the server gave up for a while): the same request tries Start again, with the same `client_request_id` (a refused Start created no job). */
    data object RetryStart : LvQueueEvent
    /** The server no longer has the uploaded original (7 days), or a slot is gone: every video is sent again. */
    data object UploadAgain : LvQueueEvent
    /** The person changed the trim of a video of a request whose quote said it is over the plan limit: the exact price is asked again from the upload. */
    data class Retrimmed(val videoId: String, val trim: LvTrim?, val shownCredits: Int?) : LvQueueEvent
}

object LvQueueMachine {
    /** The next saved state. Pure: the runner saves the result before it does anything else. */
    fun next(r: LvRequest, e: LvQueueEvent): LvRequest = when (e) {
        LvQueueEvent.WifiLost -> if (r.state == LvQueueState.Uploading && r.wifiOnly) r.copy(state = LvQueueState.WaitingWifi) else r
        LvQueueEvent.WifiBack -> if (r.state == LvQueueState.WaitingWifi) r.copy(state = LvQueueState.Uploading) else r
        is LvQueueEvent.VideoUploaded -> {
            if (r.state != LvQueueState.Uploading && r.state != LvQueueState.WaitingWifi) r
            else {
                val v = r.videos.map { if (it.id == e.videoId) it.copy(uploadId = e.uploadId, etags = emptyMap(), partSize = null, sent = it.sizeBytes ?: it.sent) else it }
                val all = r.copy(videos = v)
                if (all.allUploaded) all.copy(state = LvQueueState.Quoting) else all.copy(state = LvQueueState.Uploading)
            }
        }
        is LvQueueEvent.Quoted -> when {
            r.state != LvQueueState.Quoting -> r
            !e.ok -> r.copy(state = LvQueueState.Failed, failureCode = "plan_limit")     // the real length is over the plan: back to Create (the upload is kept)
            r.shownCredits != null && r.shownCredits != e.credits -> r.copy(state = LvQueueState.PriceChanged, newCredits = e.credits)
            else -> r.copy(state = LvQueueState.Starting)
        }
        LvQueueEvent.PriceAccepted -> if (r.state == LvQueueState.PriceChanged) r.copy(state = LvQueueState.Starting, shownCredits = r.newCredits ?: r.shownCredits, newCredits = null) else r
        LvQueueEvent.PriceDeclined, LvQueueEvent.Stopped -> if (r.state == LvQueueState.Started) r else r.copy(state = LvQueueState.Failed, failureCode = "stopped")
        is LvQueueEvent.StartAccepted -> if (r.state == LvQueueState.Started) r else r.copy(state = LvQueueState.Started, jobId = e.jobId)   // a second answer never starts or changes a second job
        is LvQueueEvent.StartRefused -> if (r.state != LvQueueState.Starting) r else when (val err = e.error) {
            is LvError.InsufficientCredits, is LvError.FreeNotAvailable -> r.copy(state = LvQueueState.WaitingCredits, failureCode = codeOf(err), failureMessage = err.message)   // the upload is kept (7 days)
            else -> if (err.transient) r else r.copy(state = LvQueueState.Failed, failureCode = codeOf(err), failureMessage = err.message)
        }
        LvQueueEvent.CreditsAdded -> if (r.state == LvQueueState.WaitingCredits) r.copy(state = LvQueueState.Starting, failureCode = null, failureMessage = null) else r
        LvQueueEvent.RetryStart -> if (r.state == LvQueueState.Failed && r.allUploaded && r.jobId == null && r.failureCode in RETRY_START_CODES) r.copy(state = LvQueueState.Starting, failureCode = null, failureMessage = null, failureUntilMs = null, attempts = 0, nextAttemptAt = 0L) else r
        LvQueueEvent.UploadAgain -> if (r.state == LvQueueState.Started) r else r.copy(videos = r.videos.map { it.withoutSlot() }, state = LvQueueState.Uploading, failureCode = null, failureMessage = null, failureUntilMs = null, attempts = 0, nextAttemptAt = 0L)
        is LvQueueEvent.Retrimmed -> if (r.state == LvQueueState.Started || !r.allUploaded) r else r.copy(
            videos = r.videos.map { if (it.id == e.videoId) it.copy(trim = e.trim) else it }, state = LvQueueState.Quoting, shownCredits = e.shownCredits ?: r.shownCredits,
            failureCode = null, failureMessage = null, failureUntilMs = null, attempts = 0, nextAttemptAt = 0L,
        )
        // the runner re-enters every active state from the saved facts and reuses the same request id: nothing is lost and nothing starts twice
        LvQueueEvent.Restarted -> r
    }

    fun codeOf(e: LvError): String = when (e) {
        is LvError.InsufficientCredits -> "insufficient_credits"
        is LvError.FreeNotAvailable -> "free_not_available"
        is LvError.PlanLimit -> "plan_limit"
        is LvError.DailyLimit -> "daily_limit"
        is LvError.PlanNoLongVideo -> "plan_no_long_video"
        is LvError.AccountPaused -> "account_paused"
        is LvError.Paused -> "paused"
        is LvError.TooBig -> "too_big"
        is LvError.SourceMissing -> "source_missing"
        is LvError.LibraryGone -> "library_gone"
        is LvError.BadTrim -> "bad_trim"
        is LvError.BadRequest -> e.code ?: "bad_request"
        else -> "error"
    }

    /** Refusals of Start that work later with the same request (nothing was created, nothing charged). */
    val RETRY_START_CODES = setOf("daily_limit", "server", "paused")

    /** True while the request still needs the runner. */
    fun active(r: LvRequest): Boolean = r.state != LvQueueState.Started && r.state != LvQueueState.Failed
}

/** Saves requests on the phone (one JSON file each). A fake in tests. */
interface LvRequestStore {
    fun all(): List<LvRequest>
    fun save(r: LvRequest)
    fun delete(id: String)
}

class FileLvRequestStore(private val dir: File) : LvRequestStore {
    private fun file(id: String) = File(dir, id.filter { it.isLetterOrDigit() || it == '-' || it == '_' || it == '.' || it == ':' }.replace(':', '_') + ".json")

    override fun all(): List<LvRequest> = dir.listFiles { f -> f.name.endsWith(".json") }?.mapNotNull { f -> runCatching { LvRequest.fromJson(parseObject(f.readText())) }.getOrNull() }?.sortedBy { it.createdAt } ?: emptyList()

    override fun save(r: LvRequest) {
        dir.mkdirs()
        val tmp = File(dir, file(r.id).name + ".tmp")
        tmp.writeText(r.toJson().toString())
        if (!tmp.renameTo(file(r.id))) { file(r.id).writeText(tmp.readText()); tmp.delete() }
    }

    override fun delete(id: String) { file(id).delete() }
}
