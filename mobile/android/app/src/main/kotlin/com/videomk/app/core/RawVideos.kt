package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * Raw videos in My media (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): the library stores a video exactly as the person has it, like a photo. Adding asks nothing: no cut, no sound
 * question, no 5 seconds. The calls (all under `/users/{me}/library`):
 *  - `POST /items {items: [{size_bytes, content_type, sha256?, taken?}]}` (up to 50): one answer per item (a bulk is never all-or-nothing);
 *  - upload: one presigned POST (up to 100 MB) or presigned PUT parts (32 MiB, 64 MiB above 2 GiB: always the slot's own `part_size`) whose `ETag` is kept;
 *  - `POST /items/{id} {parts?}`: the file has arrived (also the retry of a failed one); `POST /items/{id} {links: true}`: fresh links for the same unfinished slot (R216);
 *  - `GET /items?ids=a,b,c`: the poll of up to 50 videos in one call, every 2 seconds.
 * Nothing here says check, scan, verify, safe or review: a refused video is "We could not add this video".
 */
object RawVideoRules {
    /** One slot request and one poll take at most this many videos. */
    const val BATCH = 50
    /** Videos at or under this size are hashed in full on the phone (the server then knows a duplicate before any byte is sent); bigger ones are sent with the sampled fingerprint ([fingerprint], R271). */
    const val HASH_LIMIT_BYTES = 150L * 1024 * 1024
    /** The block of the sampled fingerprint: the same number as the server's `FP_BLOCK` (backend common/library_video_raw.py). */
    const val FP_BLOCK = 4L * 1024 * 1024

    /**
     * R271: the server's own same-file key `vmkfp1` for a file too big to hash in full: sha256 of "vmkfp1|<size>|" and then the first, middle and last 4 MiB (the whole file when it is
     * at most three blocks). It reads 12 MiB, not the file, so a video that is already in My media is recognised before one byte is uploaded. It is sent in the `sha256` field and
     * cannot equal a real sha256; it is exactly what the server computes for a file sent without a hash, so videos added before this existed still match.
     * [read] returns up to `length` bytes from `offset`. Shared test vector: size 13,000,000, byte i = (i * 31 + 7) mod 251.
     */
    fun fingerprint(size: Long, read: (offset: Long, length: Int) -> ByteArray): String {
        val h = java.security.MessageDigest.getInstance("SHA-256")
        h.update("vmkfp1|$size|".toByteArray())
        val small = size <= 3 * FP_BLOCK
        val offsets = if (small) listOf(0L) else listOf(0L, size / 2 - FP_BLOCK / 2, size - FP_BLOCK)
        for (off in offsets) {
            val len = (minOf(size, off + (if (small) size else FP_BLOCK)) - off).toInt()
            h.update(read(off, len))
        }
        return h.digest().joinToString("") { "%02x".format(it) }
    }
    /** Videos sent at the same time (one part at a time for each). */
    const val PARALLEL = 3
    /** R272: slots held ready (links given, waiting for their turn) at most; the rest of a big add waits as a list and is hashed and asked for as the window moves.
     *  R284: 30, not 60 (3 uploading, a window of 30 hashed one at a time while they go, refilled when half empty: a small look-ahead, and nothing prepared that will not be needed for minutes). */
    const val SLOTS_AHEAD = 30
    const val POLL_MILLIS = 2_000L
    /** A video the server has been working on for this long is offered again with Try again. */
    const val PROCESSING_GIVE_UP_MILLIS = 30 * 60_000L
    /** The upload links last two hours; one this old is asked for again (by id: same slot, `parts_done`). */
    const val LINK_FRESH_MILLIS = 100 * 60_000L
    /** R216: the largest file the server takes, and the longest video, until the summary says otherwise (`summary.videos.max_file_bytes`, `max_seconds`). Decimal GB, as storage counts them. */
    const val DEFAULT_MAX_FILE_BYTES = 20_000_000_000L
    const val DEFAULT_MAX_SECONDS = 14_400
    /** Fresh links asked for (after an expired or refused one) before a video is given up. A multi-hour upload of a 20 GB file may need a few. */
    const val MAX_RESLOTS = 4
    /** Only transfers of at least this many bytes teach the speed (a small part says nothing about the connection). */
    const val SPEED_MIN_BYTES = 8L * 1024 * 1024

    /** The types the server takes. The phone's own word for the type is sent as it is when it is not one of these (the server answers `unsupported_type` in the person's language). */
    private val EXT_TYPE = mapOf("mp4" to "video/mp4", "m4v" to "video/x-m4v", "mov" to "video/quicktime", "qt" to "video/quicktime", "webm" to "video/webm")
    fun contentType(mime: String?, name: String?): String {
        val m = mime?.lowercase()?.substringBefore(';')?.trim().orEmpty()
        if (m.startsWith("video/") && m != "video/*") return m
        return name?.substringAfterLast('.', "")?.lowercase()?.let { EXT_TYPE[it] } ?: m.ifEmpty { "video/mp4" }
    }
}

/**
 * One video to add: the facts the slot needs. [taken] is local wall-clock "YYYY-MM-DDTHH:MM:SS" when the phone knows it (R296: from [CaptureTime.forVideo]: the gallery's date taken, else the container's
 * creation time moved to the local clock, else a date in the name); [src] (`gallery` or `name`; none for a container time) and [tz] ("+02:00") say where it came from. All optional.
 */
data class RawInit(val sizeBytes: Long, val contentType: String, val sha256: String? = null, val taken: String? = null, val transient: Boolean = false, val src: String? = null, val tz: String? = null, val lat: Double? = null, val lon: Double? = null,
    /** R435: this transient video is a smaller COPY the phone made (a support field of the server; never sent for a My media upload, which is the original untouched). */
    val optimised: OptimiseMeta? = null) {
    fun toJson(): JsonObject = buildJsonObject {
        put("size_bytes", sizeBytes); put("content_type", contentType)
        if (!sha256.isNullOrBlank()) put("sha256", sha256)
        if (!taken.isNullOrBlank()) { put("taken", taken); if (!src.isNullOrBlank()) put("src", src); if (!tz.isNullOrBlank()) put("tz", tz) }   // a source or a zone with no time says nothing
        if (lat != null && lon != null) { put("lat", lat); put("lon", lon) }   // R352: the approximate place of the original, only when the location switch is on
        if (transient && optimised != null) put("optimised", UploadOptimise.note(optimised))   // R435: only a copy made for ONE Create says so
        if (transient) put("transient", true)   // R253: a phone video of any length for ONE Create: hidden from My media, its own counter (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 7)
    }
}

data class RawPartLink(val n: Int, val url: String, val bytes: Long)

/** How the bytes go up: one presigned POST (the file is the last form part) or numbered presigned PUT parts. */
sealed interface RawPlan {
    data class Post(val url: String, val fields: Map<String, String>) : RawPlan
    data class Multipart(val partSize: Long, val parts: List<RawPartLink>) : RawPlan
}

/** The answer for one item of a slot request. */
sealed interface RawSlot {
    /** [done]: parts that already arrived (part number -> ETag), so an interrupted upload resumes. */
    data class Upload(val id: String, val plan: RawPlan, val done: Map<Int, String> = emptyMap()) : RawSlot
    /** The same file is already in the library: nothing to send. */
    data class Duplicate(val item: MediaPhoto?) : RawSlot
    /** The same file was sent before and the server is working on it. */
    data class Processing(val id: String) : RawSlot
    /** The same file was sent before and the server could not finish: ask it to finish again. */
    data class Failed(val id: String) : RawSlot
    /** This item was refused, with the library's own code and sentence (in the person's language). */
    data class Refused(val code: String, val message: String?) : RawSlot

    companion object {
        fun fromJson(o: JsonObject): RawSlot = when (o.str("status")) {
            "upload" -> {
                val id = o.str("id")
                val plan = o.obj("upload")?.let { planOf(it) }
                if (id == null || plan == null) Refused("bad_request", null)
                else Upload(id, plan, o.arr("parts_done")?.mapNotNull { e -> e.asObject()?.let { p -> p.int("n")?.let { n -> p.str("etag")?.let { n to it } } } }?.toMap() ?: emptyMap())
            }
            "duplicate" -> Duplicate(o.obj("item")?.let { runCatching { MediaPhoto.fromJson(it) }.getOrNull() })
            "processing" -> o.str("id")?.let { Processing(it) } ?: Refused("bad_request", null)
            "failed" -> o.str("id")?.let { Failed(it) } ?: Refused("bad_request", null)
            else -> Refused(o.str("code") ?: "bad_request", o.str("message")?.takeIf { it.isNotBlank() })
        }

        private fun planOf(u: JsonObject): RawPlan? = when (u.str("type")) {
            "post" -> u.str("url")?.let { RawPlan.Post(it, u.obj("fields")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { p -> p.isString }?.let { p -> k to p.content } }?.toMap() ?: emptyMap()) }
            "multipart" -> {
                val size = u.num("part_size")?.toLong() ?: 0L
                val parts = u.arr("parts")?.mapNotNull { e -> e.asObject()?.let { p -> p.int("n")?.let { n -> p.str("url")?.let { url -> RawPartLink(n, url, p.num("bytes")?.toLong() ?: 0L) } } } }.orEmpty()
                if (size > 0 && parts.isNotEmpty()) RawPlan.Multipart(size, parts.sortedBy { it.n }) else null
            }
            else -> null
        }
    }
}

enum class RawStatus {
    Uploading, Processing, Ready, Failed, Rejected, Duplicate, NotFound, Error;
    companion object {
        fun fromWire(s: String?) = when (s) { "uploading" -> Uploading; "processing" -> Processing; "ready" -> Ready; "failed" -> Failed; "rejected" -> Rejected; "duplicate" -> Duplicate; "not_found" -> NotFound; else -> Error }
    }
}

/** The state of one video on the server: from the poll, or from the call that says the file has arrived. */
data class RawPoll(val id: String, val status: RawStatus, val item: MediaPhoto? = null, val code: String? = null, val message: String? = null) {
    companion object {
        fun fromJson(o: JsonObject) = RawPoll(
            id = o.str("id") ?: "", status = RawStatus.fromWire(o.str("status")), item = o.obj("item")?.let { runCatching { MediaPhoto.fromJson(it) }.getOrNull() },
            code = o.str("code"), message = o.str("message")?.takeIf { it.isNotBlank() },
        )
    }
}

/** A part that was sent: the `ETag` header storage answered. */
data class RawPart(val n: Int, val etag: String)

object RawRequests {
    fun initBody(items: List<RawInit>): JsonObject = buildJsonObject { put("items", JsonArray(items.map { it.toJson() })) }
    fun completeBody(parts: List<RawPart>): JsonObject = buildJsonObject {
        if (parts.isNotEmpty()) put("parts", JsonArray(parts.sortedBy { it.n }.map { buildJsonObject { put("n", it.n); put("etag", it.etag) } }))
    }
    fun pollIds(ids: List<String>): String = ids.joinToString(",")
    /** Fresh links for an unfinished slot (R216). */
    fun linksBody(): JsonObject = buildJsonObject { put("links", true) }
}

/** What stopped a video from being added, in the app's calm words. [retry]: Try again can help; otherwise only Remove is offered. */
enum class RawProblem(val retry: Boolean) {
    Unsupported(false), TooBig(false), Full(true), StorageFull(true), Plan(false), Paused(true), Daily(true),
    /** The connection was lost: it carries on from where it stopped. */
    Offline(true),
    /** The bytes did not get there. */
    Upload(true),
    /** They got there, but the server could not finish: the same file is finished again. */
    Server(true),
    /** The server does not take this video (no reason is given). */
    Rejected(false),
    /** The file is no longer on the phone. */
    FileGone(false),
    /** R253: too many whole videos waiting to be used (402 `transient_full`, the transient counter of the account): it clears once a video made from them is done. */
    TransientFull(true),
    /** R253: longer than the most the server can use (`whole_file_limits.max_seconds`). */
    TooLong(false),
    Other(true);

    companion object {
        /** The library's own `code` of a refused item. */
        fun ofCode(code: String?): RawProblem = when (code) {
            "unsupported_type", "bad_request", "unsupported", "unfinished" -> Unsupported
            "too_big" -> TooBig
            "library_videos_full" -> Full
            "storage_full" -> StorageFull
            "library_video_adds" -> Daily
            "video_upload_paused" -> Paused
            "video_upload_plan" -> Plan
            "check_failed" -> Server
            "transient_full" -> TransientFull
            else -> Other
        }

        fun of(e: Throwable): RawProblem = when (e) {
            is ApiError.Network -> Offline
            is ApiError.StorageFull -> StorageFull
            is ApiError.Plan -> Plan
            is ApiError.Quota -> Daily
            is ApiError.LibraryVideo -> ofCode(e.code)
            else -> Other
        }
    }
}

data class RawFailure(val problem: RawProblem, val serverText: String? = null) {
    /** The server writes the limits (in the person's language); everything else is the app's own words. */
    fun text(): String = when (problem) {
        RawProblem.Unsupported -> serverText ?: Txt.s(R.string.mvid_raw_err_unsupported)
        RawProblem.TooBig -> serverText ?: Txt.s(R.string.mvid_raw_err_too_big)
        RawProblem.Full -> serverText ?: Txt.s(R.string.mvid_err_full_default)
        RawProblem.StorageFull -> Txt.s(R.string.err_storage_full)
        RawProblem.Plan -> serverText ?: Txt.s(R.string.vclip_err_plan_body)
        RawProblem.Paused -> Txt.s(R.string.mvid_err_paused)
        RawProblem.Daily -> serverText ?: Txt.s(R.string.mvid_raw_err_daily)
        RawProblem.Offline -> Txt.s(R.string.mvid_raw_err_offline)
        RawProblem.Upload -> Txt.s(R.string.mvid_raw_err_upload)
        RawProblem.Server -> Txt.s(R.string.mvid_raw_err_server)
        RawProblem.Rejected -> serverText ?: Txt.s(R.string.mvid_add_failed)
        RawProblem.FileGone -> Txt.s(R.string.mvid_raw_err_gone)
        RawProblem.TransientFull -> Txt.s(R.string.cx_wf_full)   // the server's sentence is English only: the app's own words, in the person's language
        RawProblem.TooLong -> serverText ?: Txt.s(R.string.mvid_add_failed)
        RawProblem.Other -> Txt.s(R.string.mvid_add_failed)
    }
}

/** The words of the add flow (the status line, the one line when a batch settles, what a tile says to a screen reader). Never check, scan, verify, safe or review. */
object RawWords {
    /** "Adding 25 videos, 7 done" (just "Adding 25 videos" until the first is done). */
    fun status(b: RawBatch): String = if (b.done <= 0 || b.total <= 1) Txt.n(R.plurals.mvid_status_adding_n, maxOf(1, b.total)) else Txt.n(R.plurals.mvid_status_adding_done, b.total, b.done)

    /** "Waiting for Wi-Fi" while everything left is held for a connection that is not metered; null otherwise. */
    fun heldLine(b: RawBatch): String? = if (b.held > 0 && !b.active) Txt.s(R.string.mvid_status_wifi) else null

    /** The plain refusal of a file over the true maximum: "This video is 12.4 GB. The most we can add is 20 GB." */
    fun tooBig(sizeBytes: Long, maxBytes: Long): String = Txt.s(R.string.mvid_raw_err_too_big_size, RawUploadAdvice.sizeText(sizeBytes, roundUp = true), RawUploadAdvice.sizeText(maxBytes))

    /** "This video is 5 h 10 min. The most we can use is 4 h." (R253). */
    fun tooLong(seconds: Long, maxSeconds: Int): String = Txt.s(R.string.cx_wf_too_long, WholeRules.lengthText(seconds), WholeRules.lengthText(maxSeconds.toLong()))

    /** One line when the whole batch has finished with nothing failed: "Added 25 videos", and how many were already there. Null while it is still going or when a card says what failed. */
    fun settled(b: RawBatch): String? {
        if (b.active || b.failed > 0 || (b.done <= 0 && b.duplicates <= 0)) return null
        val added = if (b.done > 0) Txt.n(R.plurals.mvid_status_added_n, b.done) else null
        val dupes = if (b.duplicates > 0) Txt.n(R.plurals.mvid_status_dupes, b.duplicates) else null
        return listOfNotNull(added, dupes).joinToString(". ")
    }

    /** What a tile says to a screen reader: "Video, 12 seconds, adding, 42 percent". */
    fun tile(t: RawItem): String {
        val base = listOfNotNull(Txt.s(R.string.mvid_a11y_video), VideoLabels.spokenDuration(t.durationMs?.let { it / 1000.0 })).joinToString(", ")
        return when (t.phase) {
            RawPhase.Waiting -> if (t.held) Txt.s(R.string.mvid_raw_a11y_wifi, base) else Txt.s(R.string.mvid_raw_a11y_waiting, base)
            RawPhase.Uploading -> Txt.s(R.string.mvid_raw_a11y_uploading, base, t.percent)
            RawPhase.Processing -> Txt.s(R.string.mvid_raw_a11y_finishing, base)
            RawPhase.Ready, RawPhase.Duplicate -> Txt.s(R.string.mvid_raw_a11y_added, base)
            RawPhase.Failed -> { val f = t.failure ?: RawFailure(RawProblem.Other); Txt.s(if (f.problem.retry) R.string.mvid_raw_a11y_failed_retry else R.string.mvid_raw_a11y_failed, base, f.text()) }
        }
    }
}

/** R253: pure rules of the whole-file phone videos. */
object WholeRules {
    /** Does this phone video go up whole? Only where the server says `whole_file`, and only when it is longer than the light threshold (an unknown length goes whole too: it cannot be cut on the phone either). */
    fun isWhole(caps: VideoUploadCaps?, durationMs: Long?): Boolean {
        caps ?: return false
        if (!caps.wholeFile) return false
        return durationMs == null || durationMs > caps.whole.lightSeconds * 1000L
    }

    /** "12 min", "4 h", "5 h 10 min" (the `cx_eta_*` words); under a minute "1 min". */
    fun lengthText(seconds: Long): String {
        val minutes = maxOf(1L, Math.ceil(seconds / 60.0).toLong())
        val h = (minutes / 60).toInt(); val m = (minutes % 60).toInt()
        return when { h == 0 -> Txt.s(R.string.cx_eta_min, m); m == 0 -> Txt.s(R.string.cx_eta_h, h); else -> Txt.s(R.string.cx_eta_h_min, h, m) }
    }
}
