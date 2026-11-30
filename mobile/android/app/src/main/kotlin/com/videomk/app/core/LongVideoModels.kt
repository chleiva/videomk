package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * Long-video summaries, the wire shapes (docs/LONG_VIDEO_CLIENT_CONTRACT_2026-11-29.md). Slice A of R228: pure data and parsing, no Android, no UI.
 * Reading is tolerant (a missing optional field is just absent). The client never computes a price: it shows `quote.credits`.
 */

/** One plan's row of `capabilities.long_video.plans`. */
data class LvPlanRow(val enabled: Boolean, val maxMinutes: Double?, val dailyJobs: Int?)

/**
 * `capabilities.long_video` (R222). [available]: show the entry point. [enabled] false with [requiresPlan]: the plan lacks it (a locked state that names the plan); [requiresPlan] null with
 * [enabled] false: not available at all. [trim]: the server accepts `videos[i].trim` (R227): Trim is drawn ONLY when this is true; absent means false.
 */
data class LvCaps(
    val enabled: Boolean, val available: Boolean, val paused: Boolean, val requiresPlan: String?,
    val maxMinutes: Double, val maxMinutesAllowed: Double, val dailyJobs: Int,
    val creditsPer5Min: Int = 1, val creditMinutes: Double = 5.0, val maxVideos: Int = DEFAULT_MAX_VIDEOS, val maxFileGb: Int = DEFAULT_MAX_FILE_GB,
    val trim: Boolean = false, val plans: Map<String, LvPlanRow> = emptyMap(),
    /** R237: the server accepts `videos[i].library_item_id` (a My media video read in place, no upload). Absent means false. */
    val librarySource: Boolean = false,
    /** R237: Trim is offered only for videos at least this long (15 s; absent: 15). */
    val trimMinSourceSeconds: Double = LvRules.TRIM_MIN_SOURCE_SECONDS,
) {
    /** The longest video any plan takes (for "or see Max (up to 2 h 3 min)"): the top plan's limit with the same tolerance the server uses. */
    fun topMaxMinutes(): Double? = plans.values.mapNotNull { it.maxMinutes }.maxOrNull()?.let { LvRules.allowedMinutes(it) }

    companion object {
        const val DEFAULT_MAX_VIDEOS = 500   // R241: the technical maximum (it was 4); the server says the account's number in `long_video.max_videos`
        const val DEFAULT_MAX_FILE_GB = 20

        /** Null when the server does not list the block (older server, or plans off): the app then shows what it showed before. */
        fun fromJson(o: JsonObject?): LvCaps? {
            o ?: return null
            val plans = o.obj("plans")?.let { p -> p.keys.mapNotNull { k -> p.obj(k)?.let { r -> k to LvPlanRow(r.bool("enabled") ?: false, r.num("max_minutes"), r.int("daily_jobs")) } }.toMap() } ?: emptyMap()
            val max = o.num("max_minutes") ?: 0.0
            return LvCaps(
                enabled = o.bool("enabled") ?: false, available = o.bool("available") ?: false, paused = o.bool("paused") ?: false,
                requiresPlan = o.str("requires_plan")?.takeIf { it.isNotBlank() },
                maxMinutes = max, maxMinutesAllowed = o.num("max_minutes_allowed") ?: LvRules.allowedMinutes(max), dailyJobs = o.int("daily_jobs") ?: 0,
                creditsPer5Min = o.int("credits_per_5min") ?: 1, creditMinutes = o.num("credit_minutes") ?: 5.0,
                maxVideos = (o.int("max_videos") ?: DEFAULT_MAX_VIDEOS).coerceIn(1, 600), maxFileGb = o.int("max_file_gb") ?: DEFAULT_MAX_FILE_GB,
                trim = o.bool("trim") == true, plans = plans, librarySource = o.bool("library_source") == true,
                trimMinSourceSeconds = o.num("trim_min_source_seconds") ?: LvRules.TRIM_MIN_SOURCE_SECONDS,
            )
        }
    }
}

/** A trim range in the video's own time (seconds). */
data class LvTrim(val startS: Double, val endS: Double) {
    val seconds: Double get() = endS - startS
    fun toJson(): JsonObject = buildJsonObject { put("start_s", startS); put("end_s", endS) }
}

/** What the phone knows about one video before any byte is sent: the free quote takes exactly this (`minutes` is the only required field). */
data class LvFacts(
    val seconds: Double, val width: Int? = null, val height: Int? = null, val codec: String? = null, val bitDepth: Int? = null, val hasAudio: Boolean? = null,
    val sizeBytes: Long? = null, val trim: LvTrim? = null,
    /** R237: set for a video that is already in My media: the quote names the item and the server reads the real length and size from the library. */
    val libraryItemId: String? = null,
) {
    /** The length the price follows: the trimmed part when there is a trim. */
    val billedSeconds: Double get() = trim?.seconds ?: seconds

    fun toQuoteJson(): JsonObject = buildJsonObject {
        if (libraryItemId != null) { put("library_item_id", libraryItemId); trim?.let { put("trim", it.toJson()) }; return@buildJsonObject }   // R237: the server knows the video: only the item and the optional trim
        put("minutes", billedMinutes(billedSeconds))
        width?.let { put("width", it) }; height?.let { put("height", it) }; codec?.let { put("codec", it) }; bitDepth?.let { put("bit_depth", it) }
        hasAudio?.let { put("has_audio", it) }; sizeBytes?.let { put("size_bytes", it) }
        trim?.let { put("trim", it.toJson()) }
    }

    private fun billedMinutes(s: Double) = Math.round(s / 60.0 * 1000.0) / 1000.0
}

data class LvQuoteVideo(val minutes: Double, val credits: Int, val uploadId: String?)

/** `POST /long-videos/quote`. [issues] are the server's English sentences: never shown (the over-limit note is the client's own, from [ok] and the limits). */
data class LvQuote(
    val credits: Int, val videos: List<LvQuoteVideo>, val ok: Boolean, val issues: List<String>, val plan: String?,
    val maxVideoMinutes: Double?, val maxVideoMinutesAllowed: Double?, val balance: Int?, val unlimited: Boolean, val enoughCredits: Boolean?,
    val etaP50: Int?, val etaP90: Int?, val etaNote: String?, val etaLong: Boolean,
) {
    companion object {
        fun fromJson(o: JsonObject): LvQuote = LvQuote(
            credits = o.int("credits") ?: throw ApiError.Server,
            videos = o.arr("videos")?.mapNotNull { e -> e.asObject()?.let { v -> LvQuoteVideo(v.num("minutes") ?: 0.0, v.int("credits") ?: 0, v.str("upload_id")) } } ?: emptyList(),
            ok = o.bool("ok") ?: true, issues = o.arr("issues")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList(),
            plan = o.str("plan"), maxVideoMinutes = o.num("max_video_minutes"), maxVideoMinutesAllowed = o.num("max_video_minutes_allowed"),
            balance = o.int("balance"), unlimited = o.bool("unlimited") ?: false, enoughCredits = o.bool("enough_credits"),
            etaP50 = o.int("eta_seconds_p50"), etaP90 = o.int("eta_seconds_p90"), etaNote = o.str("eta_note")?.takeIf { it.isNotBlank() }, etaLong = o.bool("eta_long") ?: false,
        )
    }
}

/** One video of the job's progress list. */
data class LvProgress(val videoId: String, val stage: String, val pct: Int, val status: String, val failureCode: String?)

/** `credits.reserved` / `refunded` / `charged`: "not charged" is said only when [charged] is 0, "returned" only from [refunded]. */
data class LvCredits(val reserved: Int, val refunded: Int, val charged: Int)

data class LvResultVideo(val videoId: String, val status: String, val resultUrl: String?, val summaryVideoUrl: String?)
data class LvResult(val videos: List<LvResultVideo>, val expired: Boolean, val keptDays: Int?, val expiresIn: Int?)

/** The job answer (start, GET, cancel, resume) and, with [source] and [prompt], a list item. */
data class LvJob(
    val id: String, val status: String, val stage: String?, val progress: List<LvProgress>, val credits: LvCredits?, val createdAt: String?, val videos: Int,
    val etaP50: Int?, val etaP90: Int?, val etaSeconds: Int?, val etaOverrun: Boolean, val etaLong: Boolean, val etaNote: String?,
    val canRetry: Boolean?, val retryKind: String?, val userMessage: String?, val errorCode: String?, val degraded: Boolean, val canCancel: Boolean,
    val result: LvResult?, val duplicate: Boolean, val resumed: Boolean,
    val sourceVideos: Int? = null, val sourceMinutes: Double? = null, val sourceName: String? = null, val prompt: String? = null,
) {
    val terminal: Boolean get() = status in TERMINAL
    val running: Boolean get() = status == "queued" || status == "running"

    companion object {
        val TERMINAL = setOf("done", "degraded", "failed", "cancelled")

        fun fromJson(o: JsonObject): LvJob {
            val src = o.obj("source")
            return LvJob(
                id = o.str("id") ?: throw ApiError.Server, status = o.str("status") ?: throw ApiError.Server, stage = o.str("stage"),
                progress = o.arr("progress")?.mapNotNull { e -> e.asObject()?.let { p -> LvProgress(p.str("video_id") ?: "", p.str("stage") ?: "", p.int("pct") ?: 0, p.str("status") ?: "", p.str("failure_code")) } } ?: emptyList(),
                credits = o.obj("credits")?.let { c -> LvCredits(c.int("reserved") ?: 0, c.int("refunded") ?: 0, c.int("charged") ?: 0) },
                createdAt = o.str("created_at"), videos = o.int("videos") ?: 1,
                etaP50 = o.int("eta_seconds_p50"), etaP90 = o.int("eta_seconds_p90"), etaSeconds = o.int("eta_seconds"),
                etaOverrun = o.bool("eta_overrun") ?: false, etaLong = o.bool("eta_long") ?: false, etaNote = o.str("eta_note")?.takeIf { it.isNotBlank() },
                canRetry = o.bool("can_retry"), retryKind = o.str("retry_kind"), userMessage = o.str("user_message")?.takeIf { it.isNotBlank() }, errorCode = o.str("error_code"),
                degraded = o.bool("degraded") ?: false, canCancel = o.bool("can_cancel") ?: false,
                result = o.obj("result")?.let { r ->
                    LvResult(
                        r.arr("videos")?.mapNotNull { e -> e.asObject()?.let { v -> LvResultVideo(v.str("video_id") ?: "", v.str("status") ?: "", v.str("result_url"), v.str("summary_video_url")) } } ?: emptyList(),
                        r.bool("expired") ?: false, r.int("kept_days"), r.int("expires_in"),
                    )
                },
                duplicate = o.bool("duplicate") ?: false, resumed = o.bool("resumed") ?: false,
                sourceVideos = src?.int("videos"), sourceMinutes = src?.num("minutes"), sourceName = src?.str("name")?.takeIf { it.isNotBlank() }, prompt = o.str("prompt")?.takeIf { it.isNotBlank() },
            )
        }
    }
}

/** `GET /long-videos?limit=&cursor=`: [nextCursor] null on the last page. */
data class LvListPage(val items: List<LvJob>, val nextCursor: String?, val limit: Int) {
    companion object {
        fun fromJson(o: JsonObject): LvListPage = LvListPage(
            items = o.arr("items")?.mapNotNull { e -> e.asObject()?.let { runCatching { LvJob.fromJson(it) }.getOrNull() } } ?: throw ApiError.Server,
            nextCursor = o.str("next_cursor")?.takeIf { it.isNotBlank() }, limit = o.int("limit") ?: 20,
        )
    }
}

/** The answer to `POST /long-videos/upload-slot`: one presigned POST (up to 5 GB) or the multipart plan (slice C reuses the R216 part loop through a `PartUploader`). */
data class LvSlot(val uploadId: String, val postUrl: String?, val postFields: Map<String, String>, val partSizeBytes: Long?, val parts: Int?, val maxUrlsPerCall: Int?, val maxBytes: Long?, val keptDays: Int?) {
    val multipart: Boolean get() = partSizeBytes != null
    companion object {
        fun fromJson(o: JsonObject): LvSlot {
            val up = o.obj("upload"); val mp = o.obj("multipart")
            return LvSlot(
                uploadId = o.str("upload_id") ?: throw ApiError.Server, postUrl = up?.str("url"),
                postFields = up?.obj("fields")?.let { f -> f.keys.mapNotNull { k -> f.str(k)?.let { k to it } }.toMap() } ?: emptyMap(),
                partSizeBytes = mp?.num("part_size_bytes")?.toLong(), parts = mp?.int("parts"), maxUrlsPerCall = mp?.int("max_urls_per_call"),
                maxBytes = o.num("max_bytes")?.toLong(), keptDays = o.int("kept_days"),
            )
        }
    }
}

data class LvPartUrl(val partNumber: Int, val url: String)
data class LvDonePart(val partNumber: Int, val etag: String)
data class LvUploaded(val uploadId: String, val sizeBytes: Long?, val keptDays: Int?)

/** One video of a Start: the uploaded file, the cleaned file name (G9: the list titles the job with it) and the optional trim. */
data class LvStartVideo(val uploadId: String, val name: String?, val trim: LvTrim? = null, val libraryItemId: String? = null)

/**
 * The body of `POST /long-videos`. [prompt] is the Create text (the brief, at most 600), [targetSeconds] only when the length chip is not Auto, [clientRequestId] the one id of the Create tap
 * (`lv-` + UUID), kept in the durable request and reused by every retry; a NEW one only for the "try again" kind.
 */
data class LvStartRequest(
    val videos: List<LvStartVideo>, val clientRequestId: String, val prompt: String = "", val targetSeconds: Int? = null,
    val language: String? = null, val mixedLanguages: Boolean = false, val ctx: JsonObject? = ANDROID_CTX,
) {
    fun toJson(): JsonObject = buildJsonObject {
        put("videos", JsonArray(videos.map { v ->
            buildJsonObject {
                if (v.libraryItemId != null) put("library_item_id", v.libraryItemId) else put("upload_id", v.uploadId)   // R237: one source per video
                v.name?.let { put("name", LvRules.cleanName(it)) }
                v.trim?.let { put("trim", it.toJson()) }
            }
        }))
        val p = LvRules.clampBrief(prompt).text.trim()
        if (p.isNotEmpty()) put("prompt", p)
        targetSeconds?.let { put("target_seconds", it.coerceIn(1, 3600)) }
        language?.takeIf { it.isNotBlank() }?.let { put("language", it) }
        if (mixedLanguages) put("mixed_languages", true)
        put("client_request_id", clientRequestId)
        ctx?.let { put("ctx", it) }
    }

    companion object {
        /** The device context the free-credit spend rule reads (the platform); the server adds what it knows from the token. */
        val ANDROID_CTX: JsonObject = buildJsonObject { put("platform", "android") }
        private val ID = Regex("^[A-Za-z0-9._:-]{8,120}$")
        fun newClientRequestId(): String = "lv-" + java.util.UUID.randomUUID().toString()
        fun validId(id: String) = ID.matches(id)
    }
}
