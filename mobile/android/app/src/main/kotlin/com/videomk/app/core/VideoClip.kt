package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okio.BufferedSink
import okio.source
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.TimeUnit

/**
 * The person's own short video clips (docs/VIDEO_UPLOAD_2026-11-28.md, clients: docs/VIDEO_UPLOAD_CLIENTS_2026-11-28.md). The feature exists only where
 * `capabilities.video_upload.enabled`. At most the first `used_seconds` of a clip are used (the server's number: 5 today, raised later; the phone cuts that much, the server trims). Nothing here
 * logs a file name, a hash or a token. R245: there is no question about a clip: it is cut to its first seconds and its sound follows the one switch in Options ([ClipController.defaultSound]).
 */
data class VideoUploadCaps(
    val enabled: Boolean, val available: Boolean, val paused: Boolean,
    val clipsPerDay: Int, val clipsLeftToday: Int, val clipsPerVideo: Int,
    val maxBytes: Long, val usedSeconds: Int, val formats: List<String>, val apiUrl: String?, val requiresPlan: String?,
    /** R253: `whole_file` true = the server takes a phone video as it is (any length) and understands it; [whole] has its limits. False/absent (an older server, or the knob off): a phone video is cut on the phone, as before. */
    val wholeFile: Boolean = false, val whole: WholeFileLimits = WholeFileLimits.DEFAULT,
) {
    companion object {
        private val DEFAULT_FORMATS = listOf("video/mp4", "video/quicktime", "video/webm")
        fun fromJson(o: JsonObject?): VideoUploadCaps? {
            o ?: return null
            return VideoUploadCaps(
                enabled = o.bool("enabled") ?: false, available = o.bool("available") ?: false, paused = o.bool("paused") ?: false,
                clipsPerDay = o.int("clips_per_day") ?: 0, clipsLeftToday = o.int("clips_left_today") ?: 0, clipsPerVideo = (o.int("clips_per_video") ?: 2).coerceAtLeast(1),
                maxBytes = o.num("max_bytes")?.toLong()?.takeIf { it > 0 } ?: (150L * 1024 * 1024), usedSeconds = o.int("used_seconds")?.takeIf { it > 0 } ?: 5,
                formats = (o.arr("formats")?.mapNotNull { (it as? JsonPrimitive)?.content?.lowercase() } ?: emptyList()).ifEmpty { DEFAULT_FORMATS },
                apiUrl = o.str("api_url")?.takeIf { it.isNotBlank() }, requiresPlan = o.str("requires_plan")?.takeIf { it.isNotBlank() },
                wholeFile = o.bool("whole_file") == true, whole = WholeFileLimits.fromJson(o.obj("whole_file_limits")),
            )
        }
    }
    val maxMb: Int get() = (maxBytes / (1024 * 1024)).toInt()
}

/**
 * R253 (docs/ENGINE_DIGEST_MOMENTS_2026-11-30.md section 7): `video_upload.whole_file_limits`. A phone video longer than [lightSeconds] goes up whole as a transient My media upload (`transient: true`: hidden from the library,
 * its own [transientBytes] counter, removed [transientDays] days after its last use); one up to [lightSeconds] keeps the clip path. [maxBytes] and [maxSeconds] are the largest file and the longest video.
 */
data class WholeFileLimits(val maxBytes: Long, val maxSeconds: Int, val lightSeconds: Int, val transientDays: Int, val transientBytes: Long) {
    companion object {
        val DEFAULT = WholeFileLimits(RawVideoRules.DEFAULT_MAX_FILE_BYTES, RawVideoRules.DEFAULT_MAX_SECONDS, 20, 7, 20_000_000_000L)
        fun fromJson(o: JsonObject?): WholeFileLimits {
            o ?: return DEFAULT
            val d = DEFAULT
            return WholeFileLimits(
                maxBytes = o.num("max_bytes")?.toLong()?.takeIf { it > 0 } ?: d.maxBytes, maxSeconds = o.int("max_seconds")?.takeIf { it > 0 } ?: d.maxSeconds,
                lightSeconds = o.int("light_seconds")?.takeIf { it > 0 } ?: d.lightSeconds, transientDays = o.int("transient_days")?.takeIf { it > 0 } ?: d.transientDays,
                transientBytes = o.num("transient_bytes")?.toLong()?.takeIf { it > 0 } ?: d.transientBytes,
            )
        }
    }
}

/** What Create does about the clips on the draft (see [ClipController.createGate]). */
enum class ClipCreate { Go, Wait, Remove }

/** What the "Add a video" row does. [reason] says why a disabled row is disabled. */
sealed interface VideoEntry {
    data object Hidden : VideoEntry
    /** R209: the options have not loaded (yet): neither "on" nor "off". The row says "Loading options…"; only a server answer may say that clips are not available. */
    data object Unknown : VideoEntry
    data object Enabled : VideoEntry
    data class Disabled(val reason: Reason, val plan: String? = null) : VideoEntry
    enum class Reason { Paused, DailyLimit, RequiresPlan, VideoFull }
}

/** The clip as the server shows it (only what the app uses). */
data class ClipInfo(
    val id: String, val status: String, val useAudio: Boolean, val duration: Double?, val sourceDuration: Double?, val trimmed: Boolean,
    val hasAudio: Boolean, val audioUsed: Boolean, val audioState: String?, val width: Int?, val height: Int?, val code: String?, val message: String?,
    /** The clip is already in My media (`kept: true`): Create shows "In My media" from the start. */
    val kept: Boolean = false,
) {
    val ready: Boolean get() = status == "ready"
    /** The sound was asked for but the server could not use it (the picture is still used). */
    val soundDropped: Boolean get() = useAudio && !audioUsed && (audioState == "unscreened" || audioState == "unavailable")

    companion object {
        fun fromJson(o: JsonObject): ClipInfo = ClipInfo(
            id = o.str("id") ?: "", status = o.str("status") ?: "", useAudio = o.bool("use_audio") ?: false, duration = o.num("duration"), sourceDuration = o.num("source_duration"),
            trimmed = o.bool("trimmed") ?: false, hasAudio = o.bool("has_audio") ?: false, audioUsed = o.bool("audio_used") ?: false, audioState = o.str("audio_state"),
            width = o.int("width"), height = o.int("height"), code = o.str("code"), message = o.str("message"), kept = o.bool("kept") ?: false,
        )
    }
}

/** `POST .../video-uploads`: a slot (201) or an already ready clip (200 duplicate). */
sealed interface ClipSlotAnswer {
    data class Slot(val id: String, val url: String, val fields: Map<String, String>, val clipsLeftToday: Int?) : ClipSlotAnswer
    data class Duplicate(val clip: ClipInfo) : ClipSlotAnswer
}

/** The calls, behind an interface so tests and the debug build can fake them. */
interface ClipApi {
    suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?): ClipSlotAnswer
    /** R296: the same with the time the original was filmed (`taken`, `src`, `tz`); an api that does not know it ignores it. */
    suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?, filmed: VideoWhen?): ClipSlotAnswer = createSlot(sizeBytes, contentType, useAudio, sha256)
    suspend fun analyse(id: String): ClipInfo
    suspend fun status(id: String): ClipInfo
    suspend fun delete(id: String)
    /** A video of My media, prepared for a video: `POST video-uploads/from-library {library_id, start?, sound?}`. 200 when it was prepared before (cached by hash + start + sound), 202 while it is being prepared (poll [status] with the clip's id). */
    suspend fun fromLibrary(libraryId: String, start: Double, sound: Boolean): ClipInfo = throw ApiError.Server
}

/** A refusal from the clip API, as its stable `code` says (the server's message is the fallback text for a code this app does not know). */
class ClipRefusal(val http: Int, val code: String?, val text: String?, val canUpgrade: Boolean, val accountPaused: Boolean = false) : Exception()

/** The pure request body of `POST .../video-uploads` (the choice cannot be left empty; the hash is optional). */
object ClipRequests {
    fun createBody(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?, filmed: VideoWhen? = null): JsonObject = buildJsonObject {
        put("size_bytes", sizeBytes); put("content_type", contentType); put("use_audio", useAudio)
        if (!sha256.isNullOrBlank()) put("sha256", sha256)
        if (filmed != null) { put("taken", filmed.taken); filmed.src?.let { put("src", it) }; filmed.tz?.let { put("tz", it) }; if (filmed.lat != null && filmed.lon != null) { put("lat", filmed.lat); put("lon", filmed.lon) } }   // R352: the place. R296: the ORIGINAL's time, never the cut's
    }
    /** `video_assets` of `POST /videos`: ready clips only, in the order shown, never more than the plan's clips per video. */
    fun videoAssets(entries: List<ClipEntry>, perVideo: Int): List<String> = entries.filter { it.phase is ClipPhase.Ready && it.serverId != null }.mapNotNull { it.serverId }.distinct().take(perVideo)
    fun assetsJson(ids: List<String>): JsonArray = JsonArray(ids.map { JsonPrimitive(it) })
}

class ApiClipApi(private val api: ApiClient, private val base: HttpUrl) : ClipApi {
    private val c = api.forBase(base)
    override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?): ClipSlotAnswer = createSlot(sizeBytes, contentType, useAudio, sha256, null)
    override suspend fun createSlot(sizeBytes: Long, contentType: String, useAudio: Boolean, sha256: String?, filmed: VideoWhen?): ClipSlotAnswer {
        val o = c.clips("POST", listOf("video-uploads"), ClipRequests.createBody(sizeBytes, contentType, useAudio, sha256, filmed))
        if (o.bool("duplicate") == true) return ClipSlotAnswer.Duplicate(ClipInfo.fromJson(o.obj("clip") ?: throw ApiError.Server).let { if (o.bool("kept") == true) it.copy(kept = true) else it })
        val up = o.obj("upload") ?: throw ApiError.Server
        return ClipSlotAnswer.Slot(
            id = o.requireString("id"), url = up.requireString("url"),
            fields = up.obj("fields")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it.isString }?.let { k to it.content } }?.toMap() ?: emptyMap(), clipsLeftToday = o.int("clips_left_today"),
        )
    }
    override suspend fun analyse(id: String): ClipInfo = ClipInfo.fromJson(c.clips("POST", listOf("video-uploads", id, "analyse")).obj("clip") ?: throw ApiError.Server)
    override suspend fun status(id: String): ClipInfo = ClipInfo.fromJson(c.clips("GET", listOf("video-uploads", id)).obj("clip") ?: throw ApiError.Server)
    override suspend fun delete(id: String) { c.clips("DELETE", listOf("video-uploads", id)) }
    override suspend fun fromLibrary(libraryId: String, start: Double, sound: Boolean): ClipInfo =
        ClipInfo.fromJson(c.clips("POST", listOf("video-uploads", "from-library"), LibraryMediaRequests.prepareBody(libraryId, start, sound)).obj("clip") ?: throw ApiError.Server)
}

/** Puts the file at the slot. Reports bytes sent. Throws [ApiError.Network] offline, [ApiError.Invalid] when the storage refused it. */
fun interface ClipUploader { suspend fun upload(url: String, fields: Map<String, String>, contentType: String, file: File, progress: (sent: Long, total: Long) -> Unit) }

/** A streaming multipart form for the presigned POST: the slot's fields first (server order), the file last. No Authorization header goes to storage. */
class ClipFormBody(private val fields: Map<String, String>, private val contentType: String, private val file: File, private val onProgress: (Long, Long) -> Unit, private val boundary: String = UUID.randomUUID().toString()) : RequestBody() {
    private val head: ByteArray = buildString {
        val all = if (fields.keys.any { it.equals("Content-Type", true) }) fields else fields + ("Content-Type" to contentType)
        for ((k, v) in all) append("--$boundary\r\nContent-Disposition: form-data; name=\"$k\"\r\n\r\n$v\r\n")
        append("--$boundary\r\nContent-Disposition: form-data; name=\"file\"; filename=\"clip.${VideoRules.extension(contentType)}\"\r\nContent-Type: $contentType\r\n\r\n")
    }.toByteArray()
    private val tail: ByteArray = "\r\n--$boundary--\r\n".toByteArray()
    override fun contentType() = "multipart/form-data; boundary=$boundary".toMediaType()
    override fun contentLength(): Long = head.size + file.length() + tail.size
    override fun writeTo(sink: BufferedSink) {
        sink.write(head)
        val total = file.length(); var sent = 0L
        onProgress(0, total)
        file.source().use { src ->
            val buf = okio.Buffer()
            while (true) {
                val n = src.read(buf, 64 * 1024L)
                if (n < 0) break
                sink.write(buf, n); sent += n; onProgress(sent, total)
            }
        }
        sink.write(tail)
    }
}

class HttpClipUploader(private val http: OkHttpClient) : ClipUploader {
    override suspend fun upload(url: String, fields: Map<String, String>, contentType: String, file: File, progress: (Long, Long) -> Unit) {
        val u = url.toHttpUrlOrNull() ?: throw ApiError.Server
        val req = Request.Builder().url(u).post(ClipFormBody(fields, contentType, file, progress)).build()
        try {
            http.newBuilder().writeTimeout(60, TimeUnit.SECONDS).callTimeout(10, TimeUnit.MINUTES).build().newCall(req).await().use { r -> if (r.code !in 200..299) throw ApiError.Invalid("") }
        } catch (e: CancellationException) { throw e } catch (e: ApiError) { throw e } catch (e: IOException) { throw ApiError.Network }
    }
}

/** What went wrong, in the app's own calm words. Nothing here says why a clip was refused. */
enum class VideoProblem(val titleRes: Int, val bodyRes: Int, val retry: Boolean) {
    TooLarge(R.string.vclip_err_large_title, R.string.vclip_err_large_body, false),
    /** The phone's own cut of the first seconds failed: not a size problem, so never worded as one. */
    CutFailed(R.string.vclip_err_cut_title, R.string.vclip_err_cut_body, true),
    BadFile(R.string.vclip_err_bad_title, R.string.vclip_err_bad_body, false),
    Rejected(R.string.vclip_err_rejected_title, R.string.vclip_err_rejected_body, false),
    /** The server could not make the clip usable (its code is `check_failed`): worded as "couldn't prepare", with Try again. */
    PrepFailed(R.string.vclip_err_prep_title, R.string.vclip_err_prep_body, true),
    DailyLimit(R.string.vclip_err_daily_title, R.string.vclip_err_daily_body, false),
    Paused(R.string.vclip_err_paused_title, R.string.vclip_err_paused_body, false),
    Plan(R.string.vclip_err_plan_title, R.string.vclip_err_plan_body, false),
    Offline(R.string.vclip_err_network_title, R.string.vclip_err_network_body, true),
    /** Not a failure: it is still being prepared and is taking long. Shown in the calm info style with "Keep waiting". */
    Stalled(R.string.vclip_err_stalled_title, R.string.vclip_err_stalled_body, true),
    Other(R.string.vclip_err_other_title, R.string.vclip_err_other_body, true);

    companion object {
        fun fromCode(http: Int, code: String?): VideoProblem = when (code) {
            "too_big" -> TooLarge
            "bad_request", "unfinished" -> BadFile
            "rejected" -> Rejected
            "check_failed" -> PrepFailed
            "video_upload_quota" -> DailyLimit
            "video_upload_paused" -> Paused
            "video_upload_plan" -> Plan
            else -> when (http) { 413 -> TooLarge; 503 -> Paused; 429 -> DailyLimit; 403 -> Plan; else -> Other }
        }
    }
}

data class ClipFailure(val problem: VideoProblem, val serverMessage: String? = null, val plan: String? = null, val uploadAnyway: Boolean = false) {
    fun title(): String = Txt.s(problem.titleRes)
    fun body(caps: VideoUploadCaps?): String = when (problem) {
        VideoProblem.TooLarge -> Txt.s(problem.bodyRes, caps?.maxMb ?: 150)
        // an account-level refusal (a safety pause, a plan paywall) is the server's own sentence
        VideoProblem.Plan, VideoProblem.Other -> serverMessage?.takeIf { it.isNotBlank() } ?: Txt.s(problem.bodyRes)
        else -> Txt.s(problem.bodyRes)
    }
}

sealed interface ClipPhase {
    /** Reading the file's length and tracks (a blink). */
    data object Inspecting : ClipPhase
    /** Copying, trimming on the phone when the file is over the limit, hashing. */
    data object Preparing : ClipPhase
    data class Uploading(val sent: Long, val total: Long) : ClipPhase { val percent: Int get() = if (total <= 0) 0 else (sent * 100 / total).toInt().coerceIn(0, 100) }
    /** Waiting for one of the two upload places (at most [VideoRules.MAX_PARALLEL] clips are sent at once). */
    data object Queued : ClipPhase
    /** R249: held by the network rule ([wifi]: mobile data with a lot to send; else no connection). Goes on by itself when the rule lifts. */
    data class Held(val wifi: Boolean) : ClipPhase
    /** "Preparing your clip" on the server: [slow] after 45 s ("Still preparing. This clip is taking a little longer."). */
    data class Analysing(val slow: Boolean = false) : ClipPhase
    data object Ready : ClipPhase
    data class Failed(val failure: ClipFailure) : ClipPhase

    /** Counts as not usable and still running (the Create button waits for these). */
    val busy: Boolean get() = this is Inspecting || this is Queued || this is Held || this is Preparing || this is Uploading || this is Analysing
}

/**
 * One clip on the Create screen. [useAudio] is null until the person has answered (it cannot be left empty). [thumb] is a JPEG of a local frame (never the signed link).
 * [name] is the file's display name, kept in memory for the sheet only.
 */
data class ClipEntry(
    val id: String, val name: String? = null, val phase: ClipPhase = ClipPhase.Inspecting, val useAudio: Boolean? = null, val hasAudio: Boolean? = null,
    val durationMs: Long? = null, val width: Int? = null, val height: Int? = null, val thumb: ByteArray? = null, val serverId: String? = null, val info: ClipInfo? = null,
    val trimmedOnPhone: Boolean = false,
    /** R249: the place in the order attached (one counter across photos, My media items and videos: the strip keeps the true order). Null: not said (sorted by arrival). */
    val seq: Long? = null,
    /** R294: failures in a row the app tries again by itself, when the streak began, and when the next automatic try is due (0: none planned; memory only, like the rest of the entry). */
    val tries: Int = 0, val failSince: Long = 0L, val retryAt: Long = 0L,
    /** R296: when the ORIGINAL was filmed (read before the cut: the cut starts at the original's first second, so its time is the original's, and the cut's own creation time, the moment of the cut, is never used). Memory only. */
    val captured: VideoWhen? = null,
) {
    val aspect: Float get() { val w = info?.width ?: width; val h = info?.height ?: height; return if (w != null && h != null && w > 0 && h > 0) w.toFloat() / h else 1f }
    val ready: Boolean get() = phase is ClipPhase.Ready
    /** The file is longer than the [used] seconds that go into the video. */
    fun longerThan(used: Int): Boolean = (durationMs ?: 0) > used * 1000L + 250
    val soundOn: Boolean get() = if (info != null && ready) info.audioUsed else useAudio == true
}

/** What the device decides before anything is uploaded. */
sealed interface ClipDecision {
    /** Upload the file as it is. */
    data object AsIs : ClipDecision
    /** Longer than the seconds that are used (or of unknown length): cut the first seconds on the phone first, then check the size of the CUT. */
    data object TrimFirst : ClipDecision
    data class Reject(val problem: VideoProblem) : ClipDecision
}

object VideoRules {
    /** What holds until the server says its number (`video_upload.used_seconds`). */
    const val USED_SECONDS = 5
    /**
     * R209: an original over this size (or one whose size the provider will not say) is NEVER copied whole into our cache folder: the first seconds are cut straight from the picker's file
     * (MediaExtractor + MediaMuxer passthrough, then a Media3 re-encode), and only the small cut is kept. A 30-minute 4K file is gigabytes and the phone's disk is tight.
     */
    const val DIRECT_CUT_BYTES = 40L * 1024 * 1024
    /** The copy path (a small original) stops here: a provider that lied about the size makes the cut go straight from the file after all. */
    const val COPY_GUARD_BYTES = 120L * 1024 * 1024
    /** A clip longer than the used seconds (and half a second of slack) is always cut to its first seconds on the phone (saves the person's data and our cost); a shorter one goes up as it is. No video is ever refused for its length or size (R209). */
    fun cutAfterMillis(usedSeconds: Int): Long = usedSeconds * 1000L + 500L

    fun extension(contentType: String): String = when (contentType.lowercase()) { "video/quicktime" -> "mov"; "video/webm" -> "webm"; else -> "mp4" }

    fun entry(caps: VideoUploadCaps?, leftToday: Int?, clipsInVideo: Int, known: Boolean = true): VideoEntry {
        if (!known) return VideoEntry.Unknown   // R209: not loaded is not "off"
        caps ?: return VideoEntry.Hidden
        if (!caps.enabled) return VideoEntry.Hidden
        if (caps.paused) return VideoEntry.Disabled(VideoEntry.Reason.Paused)
        if (!caps.available && caps.requiresPlan != null) return VideoEntry.Disabled(VideoEntry.Reason.RequiresPlan, caps.requiresPlan)
        if ((leftToday ?: caps.clipsLeftToday) <= 0 && (caps.clipsPerDay > 0 || !caps.available)) return VideoEntry.Disabled(VideoEntry.Reason.DailyLimit)
        if (!caps.available) return VideoEntry.Disabled(VideoEntry.Reason.Paused)
        if (!caps.wholeFile && clipsInVideo >= caps.clipsPerVideo) return VideoEntry.Disabled(VideoEntry.Reason.VideoFull)   // R253: with whole files the plan's clip count is not what limits a video: the total of photos and videos is
        return VideoEntry.Enabled
    }

    /** The one plain sentence for a video the plan cannot take after the picker returned it (the picker itself always shows videos, R203). Photos picked with it are unaffected. */
    fun refusal(entry: VideoEntry, caps: VideoUploadCaps?): String = when (entry) {
        is VideoEntry.Disabled -> when (entry.reason) {
            VideoEntry.Reason.Paused -> Txt.s(com.videomk.app.R.string.vclip_reason_paused)
            VideoEntry.Reason.DailyLimit -> Txt.s(com.videomk.app.R.string.vclip_reason_daily)
            VideoEntry.Reason.RequiresPlan -> Txt.s(com.videomk.app.R.string.vclip_reason_plan, entry.plan?.replaceFirstChar { it.uppercase() } ?: "")
            VideoEntry.Reason.VideoFull -> Txt.n(com.videomk.app.R.plurals.vclip_reason_full, caps?.clipsPerVideo ?: 2)
        }
        VideoEntry.Unknown -> Txt.s(com.videomk.app.R.string.vclip_loading_options)
        else -> Txt.s(com.videomk.app.R.string.vclip_reason_off)
    }

    /** How many more clips the picker may offer: [VideoUploadCaps.clipsPerVideo] minus the clips attached, and today's remaining minus clips still waiting for their place (never below 0). */
    fun allowance(caps: VideoUploadCaps?, leftToday: Int?, entries: List<ClipEntry>): Int {
        caps ?: return 0
        val live = entries.filter { it.phase !is ClipPhase.Failed }
        val room = caps.clipsPerVideo - live.size
        val day = if (caps.clipsPerDay > 0) (leftToday ?: caps.clipsLeftToday) - live.count { it.serverId == null } else Int.MAX_VALUE
        return minOf(room, day).coerceAtLeast(0)
    }

    /** The type the server takes, or null (the picker's own type, lower-cased; an unknown one is refused before any copy). */
    fun contentType(mime: String?, caps: VideoUploadCaps): String? = mime?.lowercase()?.substringBefore(';')?.trim()?.takeIf { it in caps.formats }

    /** The first check on what the picker said. [size] null when the provider does not say; [durationMs] null when unreadable. */
    fun decide(size: Long?, mime: String?, durationMs: Long?, caps: VideoUploadCaps): ClipDecision {
        if (contentType(mime, caps) == null) return ClipDecision.Reject(VideoProblem.BadFile)
        if (size != null && size <= 0) return ClipDecision.Reject(VideoProblem.BadFile)
        if (durationMs == null || durationMs > cutAfterMillis(caps.usedSeconds)) return ClipDecision.TrimFirst
        return ClipDecision.AsIs
    }

    /** After the phone's own cut: a failed cut is [VideoProblem.CutFailed] (never worded as "too large"); a cut that still exceeds the cap is [VideoProblem.TooLarge]. */
    fun afterTrim(trimmedBytes: Long?, caps: VideoUploadCaps): VideoProblem? = when { trimmedBytes == null || trimmedBytes <= 0 -> VideoProblem.CutFailed; trimmedBytes > caps.maxBytes -> VideoProblem.TooLarge; else -> null }

    fun sha256(file: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { ins -> val buf = ByteArray(64 * 1024); while (true) { val n = ins.read(buf); if (n < 0) break; md.update(buf, 0, n) } }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    /** Waits between status calls: every 1 s for the first 10 s, then every 2 s until 30 s, then every 4 s. The slow hint shows after 45 s; a last stop after 5 minutes. */
    fun pollIntervalMillis(elapsedMillis: Long): Long = if (elapsedMillis < 10_000) 1_000 else if (elapsedMillis < 30_000) 2_000 else 4_000
    const val SLOW_AFTER_MILLIS = 45_000L
    /** Clips sent at the same time (the rest wait their turn); preparing on the server does not hold a place. */
    const val MAX_PARALLEL = 2
    const val GIVE_UP_MILLIS = 5 * 60_000L
    const val MAX_STATUS_ERRORS = 5

    /** The failure the Create flow shows for an error of the clip calls. */
    fun failureOf(e: Throwable): ClipFailure = when (e) {
        is ClipRefusal -> if (e.accountPaused) ClipFailure(VideoProblem.Other, e.text) else ClipFailure(VideoProblem.fromCode(e.http, e.code), e.text, null)
        is ApiError.Paused -> ClipFailure(VideoProblem.Other, e.text)
        is ApiError.Network -> ClipFailure(VideoProblem.Offline)
        is ApiError.Invalid -> ClipFailure(VideoProblem.Other)
        else -> ClipFailure(VideoProblem.Other)
    }
}

/** What the picker gave: [open] reads it with the one-time grant. [handle] is the platform's own reference (a Uri), used only by [ClipMedia]. */
class VideoPick(val name: String?, val mime: String?, val size: Long?, val handle: Any?, val open: () -> InputStream?) {
    /** R296: the gallery's date taken of the ORIGINAL (MediaStore, milliseconds since 1970), read at the pick with the name and size; null when the provider has none. Set by the picker; never from the cut. */
    var dateTakenMs: Long? = null
}

/** What the phone can say about a clip without copying it. */
data class ClipProbe(val durationMs: Long?, val hasAudio: Boolean?, val width: Int?, val height: Int?, val thumb: ByteArray?, val createdUtc: String? = null)

/** The platform's media tools (probe, cut the first seconds, a poster frame), behind an interface so the journey is tested without a codec. */
interface ClipMedia {
    fun probe(pick: VideoPick): ClipProbe?
    /** Writes the first [seconds] to [dst] (an MP4), without the sound when [keepAudio] is false: a lossless remux where possible, a re-encode where not. False when the phone cannot do it. */
    fun trim(src: File, dst: File, seconds: Double, keepAudio: Boolean): Boolean
    /** R209: the same cut, read STRAIGHT from the picker's file (no copy of the original first). False when the phone cannot do it. */
    fun trimFrom(pick: VideoPick, dst: File, seconds: Double, keepAudio: Boolean): Boolean = false
    fun thumbnail(file: File): ByteArray?
}

/**
 * All the clips of the video being composed. Lives in the composer's ViewModel. Per clip: probe, a private copy,
 * a cut of the first seconds on the phone when the file is over the limit, hash, `POST video-uploads` (a duplicate is ready at once), upload with progress, analyse, poll.
 * The private copy lives until the clip is removed, so a failed upload can be tried again; at the next app start [cleanLeftovers] removes what a killed process left.
 * Calls [onState] with the whole list on every change (always on [scope]'s thread).
 */
class ClipController(
    private val scope: CoroutineScope,
    private val root: File,
    private val media: ClipMedia,
    /** The draft's clips on every change. R253: the controller lives in the app scope and outlives any screen, so the listener is set (and replaced) by whoever shows the draft. */
    var onState: (List<ClipEntry>) -> Unit = {},
    private val wait: suspend (Long) -> Unit = { delay(it) },
    private val nowMillis: () -> Long = System::currentTimeMillis,
    private val io: kotlin.coroutines.CoroutineContext = Dispatchers.IO,
    /** R294: the random number (0..1) that spreads the automatic waits. */
    private val jitter: () -> Double = { Math.random() },
) {
    var entries: List<ClipEntry> = emptyList()
        private set
    private var api: ClipApi? = null
    private var uploader: ClipUploader? = null
    var caps: VideoUploadCaps? = null
        private set
    /** Clips the person can still add today (the capabilities' number, counted down as slots are taken). */
    var leftToday: Int? = null
        private set
    private val jobs = HashMap<String, Job>()
    private val picks = HashMap<String, VideoPick>()
    private val files = HashMap<String, File>()
    private val types = HashMap<String, String>()
    /** The untouched copy kept after a failed cut when it fits the cap: what "Upload anyway" sends. */
    private val uncut = HashMap<String, File>()
    /** R357: the content identity of each picked ORIGINAL (before any cut): the same recording is never in the tray twice, whatever URI or name the picker gave it. */
    private val identities = TrayIdentities()
    /** How many repeats were skipped silently (the small note "N duplicates skipped"). */
    val duplicatesSkipped: Int get() = identities.skipped
    /** Identities of videos the tray holds by the other road (the whole videos): a repeat of one of those is skipped too. */
    var otherIdentities: () -> Set<String> = { emptySet() }
    /** Told after a repeat was skipped, with the running total. */
    var onDuplicate: (Int) -> Unit = {}
    /** For the whole-video road: this tray's identities (of the clips in the draft now). */
    fun knownIdentities(): Set<String> = identities.values(visible.map { it.id }.toSet())

    fun attach(api: ClipApi?, uploader: ClipUploader?) { this.api = api; this.uploader = uploader }

    /** R296: the Settings switch for dates (default on): when it is off no time is read from a video and none is sent. */
    var useDates: () -> Boolean = { true }

    /** The one sound choice of the draft ("Use the sound of my videos" in Options, on by default): read when a clip is attached. A clip with no sound never asks and never uses any. */
    var defaultSound: () -> Boolean = { true }

    /** R249 (spec 3.6): the network rule. A clip that is cut and ready to go waits here while mobile data holds a big upload, or while there is no connection; its tile says so and it goes on by itself. Null: no rule. */
    var network: UploadGate? = null

    /** Clips the person took out and may still bring back (the grid's Undo): they are not in the published list, not sent and not counted, and nothing about them is deleted until [commitRemove]. */
    private val hidden = LinkedHashSet<String>()

    /** Asks the server about clips of an earlier request ("Edit and send again"): the ones still ready (at most the video's room) come back on the draft as ready; returns how many were left out. */
    suspend fun restore(previous: List<ClipEntry>): Int {
        val a = api
        val r = AttachRestore.clips(previous.filter { p -> entries.none { it.serverId == p.serverId } }, vacancies.coerceAtLeast(0)) { sid -> if (a == null) Check.Unknown else AttachRestore.ask { a.status(sid) } }
        if (r.entries.isNotEmpty()) { entries = entries + r.entries.map { it.copy(id = UUID.randomUUID().toString()) }; publish() }
        return r.gone
    }
    fun setCaps(c: VideoUploadCaps?) { caps = c; leftToday = c?.clipsLeftToday }

    private fun publish() { onState(visible); _changes.tryEmit(Unit) }
    /** R253: bumps on every change of any clip (the draft's or one a request is waiting for). */
    private val _changes = kotlinx.coroutines.flow.MutableSharedFlow<Unit>(extraBufferCapacity = 1, onBufferOverflow = kotlinx.coroutines.channels.BufferOverflow.DROP_OLDEST)
    val changes: kotlinx.coroutines.flow.Flow<Unit> get() = _changes
    /** R253 (C3b): clips a saved request is still waiting for. They keep being cut and uploaded here (app scope) but are no longer part of the draft. */
    private val handed = LinkedHashSet<String>()
    /** What the screen, the cap and the request see: every clip except the ones waiting for their Undo window to end and the ones a request has taken over. */
    val visible: List<ClipEntry> get() = if (hidden.isEmpty() && handed.isEmpty()) entries else entries.filter { it.id !in hidden && it.id !in handed }
    /** The clip as it is now, whether it is on the draft or handed to a request; null when nobody knows it (the app was killed meanwhile). */
    fun stateOf(id: String): ClipEntry? = entry(id)
    private fun update(id: String, f: (ClipEntry) -> ClipEntry) { entries = entries.map { if (it.id == id) f(it) else it }; publish() }
    private fun entry(id: String) = entries.firstOrNull { it.id == id }
    /**
     * R294: a failure a retry can fix (no connection, the server could not prepare it, a pause, an unnamed hiccup) is not shown to the person: the clip waits for its next automatic try on the growing
     * ladder ([UploadBackoff]) and starts again from the file it already has on the phone. Only a failure a retry cannot fix, or an hour of them in a row, becomes "didn't upload".
     */
    private fun fail(id: String, f: ClipFailure, auto: Boolean = true) {
        val e = entry(id)
        if (e != null && auto) {
            val d = UploadBackoff.decide(UploadBackoff.autoRetry(f.problem), e.tries, e.failSince, nowMillis(), jitter())
            if (d is UploadBackoff.Decision.Retry) { scheduleRetry(id, e, f, d); return }
        }
        update(id) { it.copy(phase = ClipPhase.Failed(f), retryAt = 0L) }
    }

    private fun scheduleRetry(id: String, e: ClipEntry, f: ClipFailure, d: UploadBackoff.Decision.Retry) {
        val old = e.serverId
        update(id) { it.copy(phase = ClipPhase.Preparing, serverId = null, info = null, tries = d.failures, failSince = d.since, retryAt = d.atMillis) }
        jobs[id]?.cancel()
        jobs[id] = scope.launch {
            if (old != null && f.problem == VideoProblem.PrepFailed) runCatching { api?.delete(old) }
            wait((d.atMillis - nowMillis()).coerceAtLeast(1L))   // ONE sleep for this wait
            update(id) { it.copy(retryAt = 0L) }
            runPipeline(id)
        }
    }

    /** R294: "Try now" on a clip that waits for its next automatic try: the wait is skipped. */
    fun tryNow(id: String) {
        val e = entry(id) ?: return
        if (e.retryAt <= 0L) return
        update(id) { it.copy(retryAt = 0L) }
        jobs[id]?.cancel(); jobs[id] = scope.launch { runPipeline(id) }
    }

    val readyIds: List<String> get() = ClipRequests.videoAssets(visible, caps?.clipsPerVideo ?: 2)
    val busy: Boolean get() = visible.any { it.phase.busy }
    /**
     * Whether Create may go on with the clips as they stand. Only READY clips are sent, so a clip that is not ready would simply be missing from the video, with no word said
     * (a refused or failed clip, or one that stopped waiting). [ClipCreate.Wait]: something is still being prepared or only waiting longer. [ClipCreate.Remove]: a clip failed and
     * is still on the draft: the person removes it or tries it again first. Nothing is lost either way.
     */
    val createGate: ClipCreate get() = when {
        busy -> ClipCreate.Wait
        visible.any { val f = (it.phase as? ClipPhase.Failed)?.failure; f != null && f.problem != VideoProblem.Stalled } -> ClipCreate.Remove   // R192: a stalled clip (the server did not answer) never holds Create: it is simply not part of this video, and its own note says so
        else -> ClipCreate.Go
    }
    val vacancies: Int get() = (caps?.clipsPerVideo ?: 0) - visible.count { it.phase !is ClipPhase.Failed }
    /** How many more clips the picker may offer: the video's room, and today's clips not yet taken by clips still on their way. */
    val allowance: Int get() = VideoRules.allowance(caps, leftToday, visible)
    private val gate = Semaphore(VideoRules.MAX_PARALLEL)

    /** One pick (see [addAll]). Returns false when nothing could be added. */
    fun add(pick: VideoPick): Boolean = addAll(listOf(pick)) > 0

    /**
     * A batch from the picker, in the order chosen: every entry appears at once, then each file is read in turn and goes up by itself (no question: the first seconds are cut on the phone
     * and the sound follows [defaultSound]). At most [allowance] are taken; returns how many were added (0 when the video is full).
     */
    fun addAll(batch: List<VideoPick>, seqs: List<Long>? = null): Int {
        val c = caps ?: return 0
        val take = batch.take(allowance.coerceAtLeast(0))
        if (take.isEmpty()) return 0
        val ids = take.map { UUID.randomUUID().toString() }
        ids.zip(take).forEach { (id, pick) -> picks[id] = pick }
        entries = entries + ids.zip(take).mapIndexed { i, (id, pick) -> ClipEntry(id, name = pick.name?.take(120), seq = seqs?.getOrNull(i)) }
        publish()
        scope.launch {
            for ((id, pick) in ids.zip(take)) {
                if (entry(id) == null) continue
                // R357: the content identity of the original, before anything is read, cut or sent: a repeat leaves silently
                val key = try { withContext(io) { ContentIdentity.of(pick.size, pick.open) } } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
                if (entry(id) == null) continue
                if (identities.isRepeat(key, except = id, also = otherIdentities(), live = visible.map { it.id }.toSet())) { dropRepeat(id); continue }
                identities.remember(id, key)
                val probe = try { withContext(io) { media.probe(pick) } } catch (e: CancellationException) { throw e } catch (e: Exception) { null }
                if (entry(id) == null) continue
                // R296: when the ORIGINAL was filmed, read now from the pick (gallery date, the container date the probe just read, the name), before the cut rewrites the creation time
                val filmed = try { if (!useDates()) null else CaptureTime.forVideo(pick.dateTakenMs, probe?.createdUtc, pick.name, java.time.ZoneId.systemDefault(), System.currentTimeMillis()) } catch (e: Exception) { null }
                update(id) { it.copy(durationMs = probe?.durationMs, hasAudio = probe?.hasAudio, width = probe?.width, height = probe?.height, thumb = probe?.thumb, captured = filmed) }
                when (val d = VideoRules.decide(pick.size, pick.mime, probe?.durationMs, c)) {
                    is ClipDecision.Reject -> { fail(id, ClipFailure(d.problem)); continue }
                    else -> {}
                }
                types[id] = VideoRules.contentType(pick.mime, c)!!
                val sound = probe?.hasAudio != false && defaultSound()
                update(id) { it.copy(useAudio = sound, phase = ClipPhase.Preparing) }
                jobs[id] = scope.launch { runPipeline(id) }
            }
        }
        return take.size
    }

    /** A copy of a recording already in the tray: its tile goes silently (no question, no error) and the count is told. */
    private fun dropRepeat(id: String) {
        jobs.remove(id)?.cancel(); picks.remove(id); types.remove(id)
        entries = entries.filterNot { it.id == id }; publish()
        identities.skipOne()
        onDuplicate(identities.skipped)
    }

    /**
     * The switch "Use the sound of my videos" was changed: every clip that has sound and was made with the other choice is made again with this one (the same cut; nothing is asked).
     * A clip still on its way simply takes the new choice at its next step; a failed one is left alone (its own Try again uses the switch).
     */
    fun setSound(keep: Boolean) {
        for (e in visible.filter { it.hasAudio != false && it.useAudio != null && it.useAudio != keep && (it.ready || it.phase is ClipPhase.Preparing || it.phase is ClipPhase.Queued) }) {
            val old = e.serverId
            update(e.id) { it.copy(useAudio = keep, phase = ClipPhase.Preparing, serverId = null, info = null) }
            jobs[e.id]?.cancel(); jobs[e.id] = scope.launch { if (old != null) runCatching { api?.delete(old) }; runPipeline(e.id) }
        }
    }

    private suspend fun runPipeline(id: String) {
        val c = caps ?: return
        val a = api; val up = uploader
        val pick = picks[id]
        if (a == null || up == null || pick == null) { fail(id, ClipFailure(VideoProblem.Other), auto = false); return }
        var held = false
        try {
            // at most two clips are sent at a time; the others wait their turn (their tile says so)
            if (!gate.tryAcquire()) { update(id) { if (it.phase is ClipPhase.Preparing) it.copy(phase = ClipPhase.Queued) else it }; gate.acquire(); update(id) { if (it.phase is ClipPhase.Queued) it.copy(phase = ClipPhase.Preparing) else it } }
            held = true
            val ctype = types[id] ?: VideoRules.contentType(pick.mime, c) ?: run { fail(id, ClipFailure(VideoProblem.BadFile)); return }
            var file = files[id]
            if (file == null || !file.exists()) {
                val prep = withContext(io) { prepare(id, pick, c, ctype) }
                when (prep) {
                    is Prepared.Bad -> { if (prep.uncut != null) uncut[id] = prep.uncut; fail(id, ClipFailure(prep.problem, uploadAnyway = prep.uncut != null)); return }
                    is Prepared.Done -> { file = prep.file; files[id] = file; update(id) { it.copy(thumb = prep.thumb ?: it.thumb, trimmedOnPhone = prep.trimmed) } }
                }
            }
            val sendType = if (entry(id)?.trimmedOnPhone == true) "video/mp4" else ctype
            val f = file!!
            val hash = withContext(io) { VideoRules.sha256(f) }
            val size = f.length()
            network?.let { g ->
                g.report("clip:$id", size)
                g.awaitOpen { h -> update(id) { e -> if (e.phase is ClipPhase.Preparing || e.phase is ClipPhase.Held) e.copy(phase = ClipPhase.Held(wifi = h == UploadRules.Hold.Wifi)) else e } }
            }
            update(id) { it.copy(phase = ClipPhase.Uploading(0, size)) }
            com.videomk.app.DebugHooks.note("clip-slot", "taken=${entry(id)?.captured?.taken} src=${entry(id)?.captured?.src} tz=${entry(id)?.captured?.tz}")   // debug builds only
            val slot = a.createSlot(size, sendType, entry(id)?.useAudio ?: false, hash, entry(id)?.captured)
            when (slot) {
                is ClipSlotAnswer.Duplicate -> { finish(id, slot.clip); return }
                is ClipSlotAnswer.Slot -> {
                    slot.clipsLeftToday?.let { leftToday = it } ?: run { leftToday = leftToday?.minus(1)?.coerceAtLeast(0) }
                    update(id) { it.copy(serverId = slot.id) }
                    var last = -1
                    up.upload(slot.url, slot.fields, sendType, f) { sent, total ->
                        val p = if (total <= 0) 0 else (sent * 100 / total).toInt()
                        if (p != last) { last = p; update(id) { e -> if (e.phase is ClipPhase.Uploading) e.copy(phase = ClipPhase.Uploading(sent, total)) else e } }
                    }
                    network?.report("clip:$id", 0)   // the bytes are up: they no longer count towards "a lot still to send"
                    update(id) { it.copy(phase = ClipPhase.Analysing()) }
                    gate.release(); held = false   // preparing on the server does not hold an upload place
                    val first = a.analyse(slot.id)
                    if (!first.ready && first.status != "analysing" && first.status != "pending") { finish(id, first); return }
                    poll(id, slot.id)
                }
            }
        } catch (e: CancellationException) { throw e
        } catch (e: Exception) { fail(id, VideoRules.failureOf(e))
        } finally { if (held) gate.release(); network?.report("clip:$id", 0) }
    }

    private sealed interface Prepared { class Done(val file: File, val thumb: ByteArray?, val trimmed: Boolean) : Prepared; class Bad(val problem: VideoProblem, val uncut: File? = null) : Prepared }

    /**
     * What the clip becomes on the phone. A big original (or one whose size nobody says) that needs the cut is cut STRAIGHT from the picker's file and only the small cut is kept
     * ([cutFromPick]); a small one is streamed into our own cache folder (no name kept on disk) and cut there. A copy that grows past [VideoRules.COPY_GUARD_BYTES] is dropped and the cut
     * goes straight from the file after all. Never a refusal for length or size; the poster frame is taken from the cut.
     */
    private fun prepare(id: String, pick: VideoPick, c: VideoUploadCaps, ctype: String): Prepared {
        val needsCut = VideoRules.decide(pick.size, ctype, entry(id)?.durationMs, c) == ClipDecision.TrimFirst
        if (needsCut && (pick.size == null || pick.size > VideoRules.DIRECT_CUT_BYTES)) return cutFromPick(id, pick, c)
        val input = pick.open() ?: return Prepared.Bad(VideoProblem.BadFile)
        root.mkdirs()
        val raw = File(root, UUID.randomUUID().toString() + ".src")
        try {
            var total = 0L
            var tooBig = false
            input.use { ins -> raw.outputStream().use { o ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = ins.read(buf); if (n < 0) break
                    total += n
                    if (total > VideoRules.COPY_GUARD_BYTES) { tooBig = true; break }
                    o.write(buf, 0, n)
                }
            } }
            if (tooBig) { raw.delete(); return cutFromPick(id, pick, c) }
            if (total == 0L) { raw.delete(); return Prepared.Bad(VideoProblem.BadFile) }
            val keepAudio = entry(id)?.useAudio == true
            val cutIt = VideoRules.decide(total, ctype, entry(id)?.durationMs, c) == ClipDecision.TrimFirst
            if (cutIt) {
                val cut = File(root, UUID.randomUUID().toString() + ".mp4")
                val ok = try { media.trim(raw, cut, c.usedSeconds.toDouble(), keepAudio) } catch (e: Exception) { false }
                val problem = VideoRules.afterTrim(if (ok) cut.length() else null, c)
                if (problem != null) {
                    cut.delete()
                    // a failed cut keeps the original only when it would itself fit (then "Upload anyway" is offered); a cut that is still too big never is
                    if (problem == VideoProblem.CutFailed && total <= c.maxBytes) return Prepared.Bad(problem, uncut = raw)
                    raw.delete(); return Prepared.Bad(problem)
                }
                raw.delete()
                return Prepared.Done(cut, media.thumbnail(cut), true)
            }
            if (total > c.maxBytes) { raw.delete(); return Prepared.Bad(VideoProblem.TooLarge) }   // a clip that is already short but still over the cap
            return Prepared.Done(raw, media.thumbnail(raw), false)
        } catch (e: Exception) { raw.delete(); throw e }
    }

    /** The cut of the first seconds read straight from the picker's file: nothing but the small result ever lands in our cache folder (R209). */
    private fun cutFromPick(id: String, pick: VideoPick, c: VideoUploadCaps): Prepared {
        root.mkdirs()
        val cut = File(root, UUID.randomUUID().toString() + ".mp4")
        val keepAudio = entry(id)?.useAudio == true
        val ok = try { media.trimFrom(pick, cut, c.usedSeconds.toDouble(), keepAudio) } catch (e: Exception) { false }
        val problem = VideoRules.afterTrim(if (ok) cut.length() else null, c)
        if (problem != null) { cut.delete(); return Prepared.Bad(problem) }
        return Prepared.Done(cut, media.thumbnail(cut), true)
    }

    private suspend fun poll(id: String, serverId: String) {
        val a = api ?: return
        val started = nowMillis(); var errors = 0
        while (true) {
            val elapsed = nowMillis() - started
            if (elapsed > VideoRules.SLOW_AFTER_MILLIS) update(id) { e -> if ((e.phase as? ClipPhase.Analysing)?.slow == false) e.copy(phase = ClipPhase.Analysing(slow = true)) else e }
            wait(VideoRules.pollIntervalMillis(elapsed))
            // R192: the give-up is judged AFTER a status call, never before it: a phone that slept through the wait (or the whole app in the background) comes back, asks once more, and finds the clip ready
            val s = try { a.status(serverId).also { errors = 0 } } catch (e: CancellationException) { throw e
            } catch (e: ClipRefusal) { fail(id, VideoRules.failureOf(e)); return
            } catch (e: Exception) { if (++errors >= VideoRules.MAX_STATUS_ERRORS) { fail(id, ClipFailure(VideoProblem.Stalled)); return }; continue }   // consecutive failures only: any answer resets the count
            if (s.status != "analysing" && s.status != "pending") { finish(id, s); return }
            if (nowMillis() - started > VideoRules.GIVE_UP_MILLIS) { fail(id, ClipFailure(VideoProblem.Stalled)); return }   // asked just now and still not decided: only then
        }
    }

    private fun finish(id: String, clip: ClipInfo) {
        when {
            clip.ready -> update(id) { it.copy(phase = ClipPhase.Ready, serverId = clip.id.ifEmpty { it.serverId }, info = clip, tries = 0, failSince = 0L, retryAt = 0L) }
            clip.status == "rejected" || clip.code == "rejected" -> fail(id, ClipFailure(VideoProblem.Rejected))
            else -> fail(id, ClipFailure(VideoProblem.PrepFailed, clip.message))
        }
        // the poster is local: the phone's own frame; the signed link is never kept
    }

    /** Try again after a failure that allows it (a fresh upload; it does not count against today's clips when the server could not check). */
    fun retry(id: String) {
        val e = entry(id) ?: return
        val f = (e.phase as? ClipPhase.Failed)?.failure ?: return
        if (!f.problem.retry) return
        val old = e.serverId
        uncut.remove(id)?.let { runCatching { it.delete() } }
        update(id) { it.copy(phase = ClipPhase.Preparing, serverId = null, info = null, tries = 0, failSince = 0L, retryAt = 0L) }
        jobs[id]?.cancel(); jobs[id] = scope.launch { if (old != null && f.problem == VideoProblem.PrepFailed) runCatching { api?.delete(old) }; runPipeline(id) }
    }

    /** "Upload anyway" after a failed cut, only offered when the original is within the cap: the untouched file goes up and the server trims it. */
    fun uploadAnyway(id: String) {
        val e = entry(id) ?: return
        val f = (e.phase as? ClipPhase.Failed)?.failure ?: return
        val raw = uncut[id] ?: return
        if (f.problem != VideoProblem.CutFailed || !f.uploadAnyway || !raw.exists()) return
        uncut.remove(id)
        files[id] = raw
        update(id) { it.copy(phase = ClipPhase.Preparing, serverId = null, info = null, trimmedOnPhone = false) }
        jobs[id]?.cancel(); jobs[id] = scope.launch { runPipeline(id) }
    }

    /** "Keep waiting" after a stall: look at the same clip again. */
    fun keepWaiting(id: String) {
        val e = entry(id) ?: return; val sid = e.serverId ?: return
        if ((e.phase as? ClipPhase.Failed)?.failure?.problem != VideoProblem.Stalled) return
        update(id) { it.copy(phase = ClipPhase.Analysing()) }
        jobs[id]?.cancel(); jobs[id] = scope.launch { try { poll(id, sid) } catch (x: CancellationException) { throw x } catch (x: Exception) { fail(id, VideoRules.failureOf(x)) } }
    }

    /** Take a clip out: everything for it stops, its private copy goes, and the server is asked to delete its record (a clip used by a made video keeps its own copy). */
    fun remove(id: String) {
        val e = entry(id)
        jobs.remove(id)?.cancel(); picks.remove(id); types.remove(id); identities.forget(id)
        uncut.remove(id)?.let { runCatching { it.delete() } }
        files.remove(id)?.let { runCatching { it.delete() } }
        hidden.remove(id); handed.remove(id)
        entries = entries.filterNot { it.id == id }; publish()
        val sid = e?.serverId
        if (sid != null) scope.launch(io) { runCatching { api?.delete(sid) } }
    }

    /** The grid's "Remove N": these clips leave the draft at once (the screen, the cap and the request no longer see them) but nothing is stopped or deleted yet, so [unhide] can bring them back. */
    fun hide(ids: Collection<String>) { if (hidden.addAll(ids.filter { id -> entries.any { it.id == id } })) publish() }
    /** Undo: the clips are back where they were. */
    fun unhide(ids: Collection<String>) { if (hidden.removeAll(ids.toSet())) publish() }
    /** The Undo window is over: the clips are removed for real (uploads stop, local copies go, the server records are deleted). */
    fun commitRemove(ids: Collection<String>) { ids.filter { it in hidden }.forEach { remove(it) } }

    /** The clip was moved into My media (the library owns it now): its tile and private copy go, the server record stays (deleting it would be a no-op there anyway). */
    fun forget(id: String) {
        jobs.remove(id); picks.remove(id); types.remove(id)
        uncut.remove(id)?.let { runCatching { it.delete() } }
        files.remove(id)?.let { runCatching { it.delete() } }
        hidden.remove(id); handed.remove(id)
        entries = entries.filterNot { it.id == id }; publish()
    }

    /**
     * After a video was started: the clips belong to it. Local copies go; the server records stay (the video took its own copy). R253: the clips in [keep] are the ones the request is still waiting for:
     * they leave the draft but go on (their cut, upload and preparation continue in the app scope) until the request takes them ([forget]) or is removed ([remove]).
     */
    fun clearAfterSend(keep: Collection<String> = emptyList()) {
        handed += keep.filter { entry(it) != null }
        val drop = entries.map { it.id }.filter { it !in handed }
        for (id in drop) { jobs.remove(id)?.cancel(); picks.remove(id); types.remove(id); uncut.remove(id)?.let { runCatching { it.delete() } }; files.remove(id)?.let { runCatching { it.delete() } } }
        hidden.clear(); identities.reset()
        entries = entries.filter { it.id in handed }; publish()
    }

    /** Discard the draft: stop, delete local copies and the server records of the clips (nothing used them). */
    fun discard() { visible.map { it.id }.forEach { remove(it) } }

    /** The ViewModel is gone: stop and delete the local copies, no state to report. */
    fun release() { jobs.values.forEach { it.cancel() }; jobs.clear(); uncut.clear(); files.values.forEach { runCatching { it.delete() } }; files.clear(); hidden.clear(); root.deleteRecursively() }

    fun filesOnDisk(): Int = root.listFiles()?.size ?: 0

    companion object { fun cleanLeftovers(root: File) { root.deleteRecursively() } }
}
