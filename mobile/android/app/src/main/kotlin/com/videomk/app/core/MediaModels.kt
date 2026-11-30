package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** What the Media screen shows: the filter's three choices. [wire] is the `kind` of every library call (the apps ALWAYS send it: a call without it answers photos only). */
enum class MediaKind(val wire: String) { All("all"), Photo("photo"), Video("video");
    companion object { fun fromWire(s: String?) = entries.firstOrNull { it.wire == s } ?: Photo }
}

/**
 * My media: one photo OR video as the server describes it (the class keeps its first name; [isVideo] says which). [taken] is local wall-clock "YYYY-MM-DDTHH:MM:SS" (no zone), [added] an ISO instant.
 * [url] only on a single-item read (valid 10 minutes; for a video the stored mp4). A video also has [duration] seconds (at most 5), [hasAudio] (the file had sound), [sound] (the person kept it),
 * [description] (one line from the server) and, on a single-item read, one line per second in [lines].
 */
data class MediaPhoto(
    val id: String, val taken: String?, val added: String, val place: String?, val w: Int, val h: Int, val bytes: Long,
    val thumbUrl: String?, val collections: List<String> = emptyList(), val url: String? = null,
    val kind: MediaKind = MediaKind.Photo, val duration: Double? = null, val hasAudio: Boolean = false, val sound: Boolean = false,
    val description: String? = null, val lines: List<String> = emptyList(),
    /** A video stored as it is (raw, `original: true`): [duration] is its real length, it carries no sound choice and a video uses only [usedSeconds] of it. */
    val original: Boolean = false, val usedSeconds: Int? = null, val posterUrl: String? = null,
    /** R253: a phone video added only to be used in ONE video (`transient: true`): not part of My media. */
    val transient: Boolean = false,
) {
    val isVideo: Boolean get() = kind == MediaKind.Video
    companion object {
        fun fromJson(o: JsonObject) = MediaPhoto(
            id = o.requireString("id"), taken = o.str("taken"), added = o.str("added") ?: "", place = o.str("place"),
            w = o.int("w") ?: 0, h = o.int("h") ?: 0, bytes = o.num("bytes")?.toLong() ?: 0L, thumbUrl = o.str("thumb_url"),
            collections = o.arr("collections")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList(),
            url = o.str("url"),
            kind = if (o.str("kind") == "video") MediaKind.Video else MediaKind.Photo,
            duration = o.num("duration"), hasAudio = o.bool("has_audio") ?: false, sound = o.bool("sound") ?: false,
            description = o.str("description")?.takeIf { it.isNotBlank() },
            lines = o.arr("lines")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content?.takeIf { l -> l.isNotBlank() } } ?: emptyList(),
            original = o.bool("original") ?: false, usedSeconds = o.int("used_seconds"), posterUrl = o.str("poster_url"), transient = o.bool("transient") == true,
        )
    }
}

/** `counts` of a summary, a listing (`counts=1`), a search or a collection: how many of each kind the view holds. [exact] false means a bounded count ("at least"). */
data class MediaCounts(val photo: Int, val video: Int, val all: Int, val exact: Boolean = true) {
    fun of(kind: MediaKind) = when (kind) { MediaKind.Photo -> photo; MediaKind.Video -> video; MediaKind.All -> all }
    companion object {
        val ZERO = MediaCounts(0, 0, 0)
        fun fromJson(o: JsonObject?): MediaCounts? {
            o ?: return null
            val p = o.int("photo") ?: 0; val v = o.int("video") ?: 0
            return MediaCounts(p, v, o.int("all") ?: (p + v), o.bool("exact") ?: true)
        }
    }
}

/** `summary.videos`: whether and how videos can be added. [enabled] false (not deployed) hides Videos in the Add menu; [paused] shows the paused line; [canAdd] false explains why. */
data class VideoLibrary(
    val enabled: Boolean, val paused: Boolean, val limitItems: Int, val usedItems: Int, val limitBytes: Long, val usedBytes: Long, val canAdd: Boolean,
    /** R216: the largest file and the longest video the server takes (20 GB and 4 hours; an older server sends nothing and the defaults hold). */
    val maxFileBytes: Long = RawVideoRules.DEFAULT_MAX_FILE_BYTES, val maxSeconds: Int = RawVideoRules.DEFAULT_MAX_SECONDS,
) {
    companion object {
        /** An older server sends nothing: the videos are not there, so the Add menu offers photos only. */
        val OFF = VideoLibrary(false, false, 0, 0, 0, 0, false)
        fun fromJson(o: JsonObject?): VideoLibrary {
            o ?: return OFF
            return VideoLibrary(
                enabled = o.bool("enabled") ?: false, paused = o.bool("paused") ?: false, limitItems = o.int("limit_items") ?: 0, usedItems = o.int("used_items") ?: 0,
                limitBytes = o.num("limit_bytes")?.toLong() ?: 0L, usedBytes = o.num("used_bytes")?.toLong() ?: 0L, canAdd = o.bool("can_add") ?: false,
                maxFileBytes = o.num("max_file_bytes")?.toLong()?.takeIf { it > 0 } ?: RawVideoRules.DEFAULT_MAX_FILE_BYTES, maxSeconds = o.int("max_seconds")?.takeIf { it > 0 } ?: RawVideoRules.DEFAULT_MAX_SECONDS,
            )
        }
    }
}

/** [count] stays the photos; [counts] (photos, videos, both) is there once the server knows videos: [total] is what the person sees. */
data class MediaCollection(val id: String, val name: String, val emoji: String?, val count: Int, val coverId: String?, val coverThumbUrl: String? = null, val auto: Boolean = false, val counts: MediaCounts? = null) {
    val total: Int get() = counts?.all ?: count
    companion object {
        fun fromJson(o: JsonObject) = MediaCollection(o.requireString("id"), o.str("name") ?: "", o.str("emoji"), o.int("count") ?: 0, o.str("cover_id"), o.str("cover_thumb_url"), o.bool("auto") ?: false, MediaCounts.fromJson(o.obj("counts")))
    }
}

data class YearCount(val year: Int, val count: Int)
data class PlaceCount(val name: String, val country: String?, val count: Int)

data class MediaSummary(
    val plan: String, val limitBytes: Long, val usedBytes: Long, val count: Int, val canUpgrade: Boolean,
    val years: List<YearCount>, val places: List<PlaceCount>, val collections: List<MediaCollection>,
    /** A lapsed plan left the library over its limit: uploads are refused, viewing and deleting still work. */
    val readOnly: Boolean = false,
    /** What to do after an upload (the server keeps it per account). */
    val organizePref: OrganizePref = OrganizePref.Ask,
    /** Photos, videos and both (`count` stays the photos). */
    val counts: MediaCounts = MediaCounts(count, 0, count),
    val videos: VideoLibrary = VideoLibrary.OFF,
) {
    companion object {
        fun fromJson(o: JsonObject) = MediaSummary(
            plan = o.str("plan") ?: "free", limitBytes = o.num("limit_bytes")?.toLong() ?: 0L, usedBytes = o.num("used_bytes")?.toLong() ?: 0L,
            count = o.int("count") ?: 0, canUpgrade = o.bool("can_upgrade") ?: false,
            years = o.arr("years")?.mapNotNull { e -> e.asObject()?.let { y -> y.int("year")?.let { YearCount(it, y.int("count") ?: 0) } } } ?: emptyList(),
            places = o.arr("places")?.mapNotNull { e -> e.asObject()?.let { p -> p.str("name")?.let { PlaceCount(it, p.str("country"), p.int("count") ?: 0) } } } ?: emptyList(),
            collections = o.arr("collections")?.mapNotNull { e -> e.asObject()?.let { runCatching { MediaCollection.fromJson(it) }.getOrNull() } } ?: emptyList(),
            readOnly = o.bool("read_only") ?: false,
            organizePref = OrganizePref.fromWire(o.obj("prefs")?.str("organize")),
            counts = MediaCounts.fromJson(o.obj("counts")) ?: (o.int("count") ?: 0).let { MediaCounts(it, 0, it) },
            videos = VideoLibrary.fromJson(o.obj("videos")),
        )
    }
}

/** One photo to put in the library: [size] and [sha256] are of the exact bytes that will be uploaded. [lat]/[lon] are already rounded to 2 decimals. */
data class UploadRequestItem(
    val size: Long, val sha256: String, val taken: String? = null, val lat: Double? = null, val lon: Double? = null,
    /** R296: the facts that say where [taken] came from (see [CaptureTime]); all optional. */
    val src: String? = null, val tz: String? = null, val gallery: String? = null, val name: String? = null,
) {
    fun toJson(): JsonObject = buildJsonObject {
        put("size", size); put("sha256", sha256)
        taken?.let { put("taken", it); src?.let { s -> put("src", s) } }
        gallery?.let { put("gallery", it) }
        if (taken != null || gallery != null) tz?.let { put("tz", it) }
        name?.let { put("name", it) }
        if (lat != null && lon != null) { put("lat", lat); put("lon", lon) }
    }
}

enum class SlotStatus { Upload, Duplicate, NoSpace, Rejected;
    companion object { fun fromWire(s: String?) = when (s) { "upload" -> Upload; "duplicate" -> Duplicate; "no_space" -> NoSpace; else -> Rejected } }
}

data class UploadSlotResult(
    val index: Int, val status: SlotStatus, val id: String?, val url: String?, val fields: Map<String, String>, val duplicateOf: String?, val reason: String?,
)

data class UploadsResponse(val uploads: List<UploadSlotResult>, val usedBytes: Long, val limitBytes: Long) {
    companion object {
        fun fromJson(o: JsonObject) = UploadsResponse(
            uploads = o.arr("uploads")?.mapNotNull { e ->
                e.asObject()?.let { u ->
                    UploadSlotResult(
                        index = u.int("index") ?: return@let null, status = SlotStatus.fromWire(u.str("status")), id = u.str("id"), url = u.str("url"),
                        fields = u.obj("fields")?.mapNotNull { (k, v) -> (v as? JsonPrimitive)?.takeIf { it.isString }?.let { k to it.content } }?.toMap() ?: emptyMap(),
                        duplicateOf = u.str("duplicate_of"), reason = u.str("reason"),
                    )
                }
            } ?: throw ApiError.Server,
            usedBytes = o.num("used_bytes")?.toLong() ?: 0L, limitBytes = o.num("limit_bytes")?.toLong() ?: 0L,
        )
    }
}

/** [cursor] is opaque: it is passed back exactly as received and never read or built by the app. */
data class MediaPage(val items: List<MediaPhoto>, val cursor: String?, val counts: MediaCounts? = null) {
    companion object {
        fun fromJson(o: JsonObject) = MediaPage(
            items = o.arr("items")?.mapNotNull { e -> e.asObject()?.let { runCatching { MediaPhoto.fromJson(it) }.getOrNull() } } ?: throw ApiError.Server,
            cursor = o.str("cursor")?.takeIf { it.isNotEmpty() },
            counts = MediaCounts.fromJson(o.obj("counts")),
        )
    }
}

data class SearchChip(val kind: String, val label: String)

/** [relaxed]: filters (a place, a dates label) the server let go because they would have left nothing; the words were searched as meaning instead. */
data class Understood(val text: String?, val from: String?, val to: String?, val places: List<String>, val chips: List<SearchChip>, val relaxed: List<String> = emptyList()) {
    companion object {
        val NONE = Understood(null, null, null, emptyList(), emptyList())
        fun fromJson(o: JsonObject?) = if (o == null) NONE else Understood(
            text = o.str("text")?.takeIf { it.isNotBlank() }, from = o.str("from"), to = o.str("to"),
            places = o.arr("places")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList(),
            chips = o.arr("chips")?.mapNotNull { e -> e.asObject()?.let { c -> c.str("label")?.let { SearchChip(c.str("kind") ?: "topic", it) } } } ?: emptyList(),
            relaxed = o.arr("relaxed")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList(),
        )
    }
}

/** [mode] "timeline": the complete filtered list newest first, paged with the opaque [cursor]; "semantic": by relevance (keep the order, do not regroup), at most 100, no cursor. */
data class SearchResult(val understood: Understood, val items: List<MediaPhoto>, val mode: String, val cursor: String? = null, val counts: MediaCounts? = null) {
    val isSemantic: Boolean get() = mode == "semantic"
    companion object {
        fun fromJson(o: JsonObject) = SearchResult(
            Understood.fromJson(o.obj("understood")),
            o.arr("items")?.mapNotNull { e -> e.asObject()?.let { runCatching { MediaPhoto.fromJson(it) }.getOrNull() } } ?: throw ApiError.Server,
            o.str("mode") ?: "timeline", o.str("cursor")?.takeIf { it.isNotEmpty() }, MediaCounts.fromJson(o.obj("counts")),
        )
    }
}

data class DeleteResult(val deleted: Int, val usedBytes: Long)

/** The list filters of `GET .../library/items`. */
data class MediaFilter(val from: String? = null, val to: String? = null, val collection: String? = null, val place: String? = null, val kind: MediaKind = MediaKind.Photo, val counts: Boolean = false)

/** `POST .../library/items {clip_id}`: a ready clip moved into the library. [duplicate]: the same file was already there (the existing item). */
data class KeepResult(val duplicate: Boolean, val item: MediaPhoto?)

fun jsonIds(ids: List<String>) = JsonArray(ids.map { JsonPrimitive(it) })

/** Smart collections: what the app does after an upload (docs/MEDIA_LIBRARY.md "Smart collections"). */
enum class OrganizePref(val wire: String, @androidx.annotation.StringRes private val labelRes: Int) {
    Ask("ask", com.videomk.app.R.string.organize_pref_ask), Always("always", com.videomk.app.R.string.organize_pref_always), Never("never", com.videomk.app.R.string.organize_pref_never);
    val label: String get() = Txt.s(labelRes)
    companion object { fun fromWire(s: String?) = entries.firstOrNull { it.wire == s } ?: Ask }
}

data class OrganizeGroup(val name: String, val count: Int, val existing: Boolean, val sampleIds: List<String>)

data class OrganizePreview(val total: Int, val organized: Int, val skipped: Int, val home: String?, val groups: List<OrganizeGroup>) {
    companion object {
        fun fromJson(o: JsonObject) = OrganizePreview(
            total = o.int("total") ?: 0, organized = o.int("organized") ?: 0, skipped = o.int("skipped") ?: 0, home = o.str("home"),
            groups = o.arr("groups")?.mapNotNull { e ->
                e.asObject()?.let { g ->
                    g.str("name")?.let { n ->
                        OrganizeGroup(n, g.int("count") ?: 0, g.bool("existing") ?: false, g.arr("sample_ids")?.mapNotNull { (it as? kotlinx.serialization.json.JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList())
                    }
                }
            } ?: emptyList(),
        )
    }
}

/** One call of `organize/apply` (about 300 photos). [collectionId] only in single mode: send it back on the next calls. */
data class OrganizeApplyResult(val applied: Int, val remaining: Int, val created: Int, val updated: Int, val skipped: Int, val collectionId: String?) {
    companion object {
        fun fromJson(o: JsonObject) = OrganizeApplyResult(o.int("applied") ?: 0, o.int("remaining") ?: 0, o.int("created") ?: 0, o.int("updated") ?: 0, o.int("skipped") ?: 0, o.str("collection_id"))
    }
}
