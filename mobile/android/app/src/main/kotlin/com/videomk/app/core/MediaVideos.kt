package com.videomk.app.core

import com.videomk.app.R
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.time.ZoneId
import java.util.Locale

/**
 * Videos in My media (docs/MEDIA_VIDEOS_2026-11-28.md, section 11). A library video is a Create clip that was kept: the add flow IS the clip pipeline ([ClipController]),
 * followed by `POST /library/items {clip_id}`. Nothing here says check, scan, verify, safe, safety or review (the wording gate test reads strings_mvid.xml too).
 */
object MediaVideoRequests {
    /** `POST /library/items`: the clip to keep, and when it was taken (local wall-clock "YYYY-MM-DDTHH:MM:SS") if the phone says. */
    fun keepBody(clipId: String, taken: String? = null): JsonObject = buildJsonObject {
        put("clip_id", clipId)
        taken?.takeIf { it.isNotBlank() }?.let { put("taken", it) }
    }

    /** `library_media` of a request check (`/videos/brief`): only the VIDEOS of the selection (the server reads their stored lines); photos are counted by `media_count`. */
    fun briefVideoIds(items: List<MediaPhoto>): List<String> = items.filter { it.isVideo }.map { it.id }.distinct()

    /** `library_media` of `POST /videos/generate`: photos and videos together, in the order chosen, each once. */
    fun generateIds(items: List<MediaPhoto>): List<String> = items.map { it.id }.distinct()
}

/** The filter's choice lives for the session (the process): leaving the tab and coming back keeps it; a new session starts at All. */
object KindSession {
    @Volatile var kind: MediaKind = MediaKind.All
    fun reset() { kind = MediaKind.All }
}

/** The segmented filter's words and numbers: "All 128", "Photos 120", "Videos 8"; 1.2k style above 999. */
object KindChips {
    fun compact(n: Int, exact: Boolean = true): String {
        val v = maxOf(0, n)
        val s = if (v <= 999) v.toString() else {
            val k = v / 1000.0
            val t = if (k >= 10) Math.round(k).toString() else String.format(Locale.ROOT, "%.1f", Math.floor(k * 10) / 10).removeSuffix(".0")
            Txt.s(R.string.mvid_thousands, t)
        }
        return if (exact) s else "$s+"
    }

    fun name(kind: MediaKind): String = Txt.s(when (kind) { MediaKind.All -> R.string.mvid_filter_all; MediaKind.Photo -> R.string.mvid_filter_photos; MediaKind.Video -> R.string.mvid_filter_videos })

    /** The number under (or beside) the name; empty while the counts are not known yet. */
    fun countText(kind: MediaKind, counts: MediaCounts?): String = counts?.let { compact(it.of(kind), it.exact) } ?: ""

    /** "Videos, 8 items, selected" for the screen reader. */
    fun description(kind: MediaKind, counts: MediaCounts?, selected: Boolean): String {
        val n = counts?.of(kind)
        val base = if (n == null) name(kind) else Txt.n(R.plurals.mvid_seg_desc, n, name(kind), compact(n, counts.exact))
        return if (selected) Txt.s(R.string.mvid_seg_selected, base) else base
    }
}

/** What the Add button's menu offers for videos, from `summary.videos` and the clip capabilities. */
sealed interface AddVideoEntry {
    /** Not deployed (or an older server): Videos is not in the menu. */
    data object Hidden : AddVideoEntry
    data object Available : AddVideoEntry
    /** Adding is switched off for a while: the menu item is there and says so (existing videos stay usable). */
    data object Paused : AddVideoEntry
    /** The item stays and explains why it is off. */
    data class Explain(val reason: Reason) : AddVideoEntry
    enum class Reason { Full, StorageFull, Plan, Daily, Other }
}

object AddMenu {
    /** [readOnly]: the library is over its limit (a lapsed plan): no adding of anything. [offline]: the last call could not reach the server. */
    fun videos(videos: VideoLibrary?, caps: VideoUploadCaps?, leftToday: Int? = null): AddVideoEntry {
        if (videos == null || !videos.enabled) return AddVideoEntry.Hidden
        if (videos.paused || caps?.paused == true) return AddVideoEntry.Paused
        if (!videos.canAdd) return AddVideoEntry.Explain(when {
            videos.limitItems > 0 && videos.usedItems >= videos.limitItems -> AddVideoEntry.Reason.Full
            videos.limitBytes > 0 && videos.usedBytes >= videos.limitBytes -> AddVideoEntry.Reason.StorageFull
            else -> AddVideoEntry.Reason.Other
        })
        if (caps != null && caps.enabled) {
            if (!caps.available && caps.requiresPlan != null) return AddVideoEntry.Explain(AddVideoEntry.Reason.Plan)
            if ((leftToday ?: caps.clipsLeftToday) <= 0 && caps.clipsPerDay > 0) return AddVideoEntry.Explain(AddVideoEntry.Reason.Daily)
        }
        return AddVideoEntry.Available
    }

    /** The one line under a disabled or paused Videos row. */
    fun explanation(e: AddVideoEntry, videos: VideoLibrary?, caps: VideoUploadCaps?): String? = when (e) {
        AddVideoEntry.Hidden, AddVideoEntry.Available -> null
        AddVideoEntry.Paused -> Txt.s(R.string.mvid_paused_line)
        is AddVideoEntry.Explain -> when (e.reason) {
            AddVideoEntry.Reason.Full -> Txt.n(R.plurals.mvid_reason_full, videos?.limitItems ?: 0)
            AddVideoEntry.Reason.StorageFull -> Txt.s(R.string.mvid_reason_storage)
            AddVideoEntry.Reason.Plan -> Txt.s(R.string.vclip_reason_plan, (caps?.requiresPlan ?: "Pro").replaceFirstChar { it.uppercase() })
            AddVideoEntry.Reason.Daily -> Txt.s(R.string.vclip_reason_daily)
            AddVideoEntry.Reason.Other -> Txt.s(R.string.mvid_reason_other)
        }
    }

    /** The paused line also shows above the grid while videos are paused (not hidden: existing videos still play). */
    fun showPausedNote(videos: VideoLibrary?): Boolean = videos != null && videos.enabled && videos.paused

    /** "Videos keep their first 5 seconds." appears once, the first time the Videos choice is used. */
    const val FIRST_TIME_SECONDS = VideoRules.USED_SECONDS
}

/** Words for a tile, a chip and the screen reader. */
object VideoLabels {
    /** "0:04": whole seconds, rounded, never "0:00" for a clip that has any length. */
    fun duration(seconds: Double?): String {
        val s = seconds ?: return ""
        if (s <= 0) return "0:00"
        val whole = Math.round(s).toInt().coerceAtLeast(1)
        return "${whole / 60}:${(whole % 60).toString().padStart(2, '0')}"
    }

    /** "4 seconds" for the screen reader. */
    fun spokenDuration(seconds: Double?): String? = seconds?.takeIf { it > 0 }?.let { Txt.n(R.plurals.mvid_a11y_seconds, Math.round(it).toInt().coerceAtLeast(1)) }

    /** "Video, 4 seconds, with sound, 14 July 2024. Waves roll onto a beach." (the description is the server's one line). */
    fun tile(p: MediaPhoto, zone: ZoneId = ZoneId.systemDefault(), locale: Locale = Txt.locale): String {
        val date = MediaGrouping.dayOf(p, zone)?.let { MediaDates.full(it, locale) }
        val parts = listOfNotNull(Txt.s(R.string.mvid_a11y_video), spokenDuration(p.duration), if (p.sound) Txt.s(R.string.mvid_a11y_with_sound) else null, date)
        val head = parts.joinToString(", ")
        return p.description?.let { d -> head + ". " + d.trim().trimEnd('.') + "." } ?: head
    }

    fun any(p: MediaPhoto, zone: ZoneId = ZoneId.systemDefault(), locale: Locale = Txt.locale): String = if (p.isVideo) tile(p, zone, locale) else MediaLabels.photo(p, zone, locale)
}

/** How a selection reads: "Delete 3 photos and 1 video?", "Add 4 (1 video)". */
object ByKind {
    fun counts(items: Collection<MediaPhoto>): Pair<Int, Int> = items.count { !it.isVideo } to items.count { it.isVideo }

    fun deleteTitle(photos: Int, videos: Int): String {
        val p = if (photos > 0) Txt.n(R.plurals.mvid_n_photos, photos) else null
        val v = if (videos > 0) Txt.n(R.plurals.mvid_n_videos, videos) else null
        val what = if (p != null && v != null) Txt.s(R.string.mvid_and, p, v) else (p ?: v ?: "")
        return Txt.s(R.string.mvid_delete_title, what)
    }

    /** The picker's confirm: "Add 4" with no videos, "Add 4 (1 video)" with some. */
    fun attachLabel(total: Int, videos: Int): String =
        if (videos <= 0) Txt.s(R.string.composer_add_n, total) else Txt.s(R.string.mvid_attach_with_videos, total, Txt.n(R.plurals.mvid_n_videos, videos))

    /** The Make a video button with videos in the selection says how many fit. Null when everything fits (or no video is selected). [perVideo]: `limits.video_clips_per_video`. */
    fun roomNote(videos: Int, perVideo: Int?): String? =
        if (videos <= 0 || perVideo == null || perVideo <= 0 || videos <= perVideo) null else Txt.n(R.plurals.mvid_room_note, perVideo)
}

/** What went wrong adding a video, in the app's own calm words. */
enum class AddProblem(val retry: Boolean) { Full(false), StorageFull(false), Plan(false), Paused(false), Daily(false), Gone(false), KeepFailed(true), Offline(true), Other(true) }

data class AddFailure(val problem: AddProblem, val serverText: String? = null) {
    /** The server sends its sentence for limits (in the person's language); everything else is the app's own words. */
    fun text(): String = when (problem) {
        AddProblem.Full -> serverText ?: Txt.s(R.string.mvid_err_full_default)
        AddProblem.StorageFull -> Txt.s(R.string.err_storage_full)
        AddProblem.Plan -> serverText ?: Txt.s(R.string.vclip_err_plan_body)
        AddProblem.Daily -> serverText ?: Txt.s(R.string.mvid_err_daily)
        AddProblem.Paused -> Txt.s(R.string.mvid_err_paused)
        AddProblem.Offline -> Txt.s(R.string.vclip_err_network_body)
        AddProblem.Gone, AddProblem.KeepFailed, AddProblem.Other -> Txt.s(R.string.mvid_add_failed)
    }
}

object MediaVideoErrors {
    fun of(e: Throwable): AddFailure = when (e) {
        is ApiError.LibraryVideo -> when (e.code) {
            "library_videos_full" -> AddFailure(AddProblem.Full, e.text)
            "video_upload_paused" -> AddFailure(AddProblem.Paused)
            "clip_not_ready" -> AddFailure(AddProblem.Gone)
            "keep_failed" -> AddFailure(AddProblem.KeepFailed)
            else -> AddFailure(AddProblem.Other)
        }
        is ApiError.StorageFull -> AddFailure(AddProblem.StorageFull)
        is ApiError.Plan -> AddFailure(AddProblem.Plan, e.text)
        is ApiError.Quota -> AddFailure(AddProblem.Daily, e.text)
        is ApiError.Network -> AddFailure(AddProblem.Offline)
        is ClipRefusal -> when (e.code) {
            "video_upload_quota" -> AddFailure(AddProblem.Daily, e.text)
            "video_upload_paused" -> AddFailure(AddProblem.Paused)
            "video_upload_plan" -> AddFailure(AddProblem.Plan, e.text)
            "library_videos_full" -> AddFailure(AddProblem.Full, e.text)
            else -> when (e.http) { 429 -> AddFailure(AddProblem.Daily, e.text); 503 -> AddFailure(AddProblem.Paused); 403 -> AddFailure(AddProblem.Plan, e.text); else -> AddFailure(AddProblem.Other) }
        }
        else -> AddFailure(AddProblem.Other)
    }

    /** A failed clip (cut, upload or preparation) shown in Media's words: the clip pipeline's own refusals map to the same few lines. */
    fun ofClip(f: ClipFailure): AddFailure = when (f.problem) {
        VideoProblem.DailyLimit -> AddFailure(AddProblem.Daily, f.serverMessage)
        VideoProblem.Paused -> AddFailure(AddProblem.Paused)
        VideoProblem.Plan -> AddFailure(AddProblem.Plan, f.serverMessage)
        VideoProblem.Offline -> AddFailure(AddProblem.Offline)
        VideoProblem.TooLarge -> AddFailure(AddProblem.Other)
        else -> AddFailure(AddProblem.Other)
    }
}

/** One tile of the batch being added: the phone's own poster, then a ring with the percent while bytes move, then a shimmer while it is prepared. */
data class AddTile(val id: String, val poster: ByteArray?, val state: State, val failure: AddFailure? = null, val sound: Boolean = false, val seconds: Double? = null) {
    sealed interface State {
        /** Cutting, queued, or the one sound question is open: dim poster, no number. */
        data object Waiting : State
        /** Bytes are moving: a determinate ring. */
        data class Uploading(val percent: Int) : State
        /** Prepared on the server, then moved into My media: a shimmer, no number. */
        data object Preparing : State
        data object Failed : State
    }

    /** "Adding" for everything in flight; the percent only while bytes move. */
    fun spoken(): String = when (state) {
        is State.Uploading -> Txt.s(R.string.mvid_a11y_adding_percent, state.percent)
        State.Failed -> Txt.s(R.string.mvid_a11y_add_failed)
        else -> Txt.s(R.string.mvid_a11y_adding)
    }
}

/**
 * Adds videos to My media with the clip pipeline: pick, the phone's own cut of the first 5 seconds for a clip over 5.5 s, the one sound question for the batch, upload with progress,
 * preparing on the server, then `POST /library/items {clip_id}`. A kept clip leaves the batch (its tile hands over to the library grid). Nothing is logged.
 */
class MediaVideoAdder(
    scope: CoroutineScope, root: File, media: ClipMedia,
    private val keep: suspend (clipId: String) -> KeepResult,
    private val onKept: (clipId: String, item: MediaPhoto?) -> Unit = { _, _ -> },
    private val onChange: () -> Unit = {},
    wait: suspend (Long) -> Unit = { kotlinx.coroutines.delay(it) }, nowMillis: () -> Long = System::currentTimeMillis, io: kotlin.coroutines.CoroutineContext = kotlinx.coroutines.Dispatchers.IO,
) {
    private val keeping = HashSet<String>()
    private val failures = HashMap<String, AddFailure>()
    private val scope = scope
    val clipper = ClipController(scope, root, media, onState = { handle(it) }, wait = wait, nowMillis = nowMillis, io = io)

    fun attach(api: ClipApi?, uploader: ClipUploader?, caps: VideoUploadCaps?) { clipper.attach(api, uploader); clipper.setCaps(caps) }

    /** A batch from the picker. Returns how many were taken (0: the clip pipeline is not set up, or today's clips are used). */
    fun add(picks: List<VideoPick>): Int = clipper.addAll(picks)

    val askingClips: List<ClipEntry> get() = clipper.askingClips
    fun answerAll(keepSound: Boolean) = clipper.answerAll(keepSound)
    fun dismissAsking() = clipper.dismissAsking()

    /** The tiles of what is being added right now, in the order picked. */
    fun tiles(): List<AddTile> = clipper.entries.map { e ->
        val kf = failures[e.id]
        val state: AddTile.State = when {
            kf != null -> AddTile.State.Failed
            e.phase is ClipPhase.Failed -> AddTile.State.Failed
            e.phase is ClipPhase.Uploading -> AddTile.State.Uploading((e.phase as ClipPhase.Uploading).percent)
            e.phase is ClipPhase.Analysing || e.phase is ClipPhase.Ready -> AddTile.State.Preparing
            else -> AddTile.State.Waiting
        }
        val failure = kf ?: (e.phase as? ClipPhase.Failed)?.failure?.let { MediaVideoErrors.ofClip(it) }
        AddTile(e.id, e.thumb, state, failure, sound = e.soundOn, seconds = e.durationMs?.let { minOf(it / 1000.0, VideoRules.USED_SECONDS.toDouble()) })
    }

    val busy: Boolean get() = clipper.entries.any { it.phase.busy || (it.phase is ClipPhase.Ready && it.id !in failures) }
    val count: Int get() = clipper.entries.size

    private fun handle(entries: List<ClipEntry>) {
        for (e in entries) {
            val sid = e.serverId
            if (e.phase is ClipPhase.Ready && sid != null && keeping.add(e.id)) scope.launch { keepIt(e.id, sid) }
        }
        onChange()
    }

    private suspend fun keepIt(entryId: String, clipId: String) {
        try {
            val r = keep(clipId)
            failures.remove(entryId)
            clipper.forget(entryId)
            onKept(clipId, r.item)
        } catch (e: CancellationException) { throw e
        } catch (e: Exception) {
            failures[entryId] = MediaVideoErrors.of(e)
            onChange()
        }
    }

    /** Try again on a failed tile: a failed keep asks the server again; a failed clip runs the pipeline again. */
    fun retry(id: String) {
        val kf = failures[id]
        if (kf != null) {
            if (!kf.problem.retry) return
            failures.remove(id); keeping.remove(id)
            val e = clipper.entries.firstOrNull { it.id == id }
            val sid = e?.serverId
            if (e != null && sid != null && keeping.add(id)) scope.launch { keepIt(id, sid) }
            onChange()
        } else clipper.retry(id)
    }

    /** Take a failed or waiting tile away. */
    fun remove(id: String) { failures.remove(id); keeping.remove(id); clipper.remove(id); onChange() }

    fun release() { clipper.release() }
}

/** Debug only: what a fake add flow (no server, no codec) needs. The release build's DebugHooks never returns one. */
class VideoAddFakes(val api: ClipApi, val uploader: ClipUploader, val media: ClipMedia, val caps: VideoUploadCaps, val picks: List<VideoPick>)
