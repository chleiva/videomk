package com.videomk.app.core

import com.videomk.app.R
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive

/**
 * R257 (docs/NO_HARD_STOPS_2026-11-30.md): the request of a failed, stopped or refused video as the server keeps it (`GET /videos/{id}/draft`): the person's words, the options Create shows, the
 * My media items (photos and videos) that still exist, the clips that are still ready, and how many things are gone. "Edit and send again" opens Create with ALL of it, not only the words.
 * Pure, so it is unit-tested; the server only ever answers the person's own items.
 */
data class VideoDraft(
    val prompt: String,
    val minutes: Double?, val aspect: String?, val platform: String?, val resolution: String?, val language: String?, val captions: Boolean?, val style: String?, val ownMediaOnly: Boolean?,
    /** The My media items that still exist, in the request's order (photos and videos, each with the thumbnail the server linked). */
    val library: List<MediaPhoto>,
    /** What was chosen for each library VIDEO (where its seconds start, whether its own sound is kept). */
    val picks: Map<String, LibraryChoice>,
    /** The clips (server ids) that are still ready. */
    val clipIds: List<String>,
    /** Photos that came from the phone: the server does not keep them for this; the person adds them again. */
    val phonePhotos: Int,
    /** Library items and clips of the request that no longer exist (deleted, or a transient video past its 7 days). */
    val gone: Int,
) {
    /** What Create's draft is given: the same snapshot the in-memory restore uses, so one code path brings it back. */
    fun toSnapshot(): RestoreSnapshot = RestoreSnapshot(library = library, libraryChoices = picks, clips = clipIds.map { ClipEntry(id = it, serverId = it) })

    /** The request's own choices laid over the options Create has now (anything the server did not say stays as it is). */
    fun applyTo(o: CreateOptions): CreateOptions = o.copy(
        minutes = minutes ?: o.minutes, aspect = aspect ?: o.aspect, platform = platform ?: o.platform, resolution = resolution ?: o.resolution,
        language = language ?: o.language, captions = captions ?: o.captions, style = style ?: o.style, ownMediaOnly = ownMediaOnly ?: o.ownMediaOnly,
    )

    /** The one calm line about what could not come back (or null when everything did). */
    fun notice(extraGone: Int = 0): String? = DraftNotice.text(gone + extraGone, phonePhotos)

    val isEmpty: Boolean get() = library.isEmpty() && clipIds.isEmpty()

    companion object {
        /** Null when the answer is not a draft (an older server answers something else, or nothing). Never throws. */
        fun fromJson(o: JsonObject?): VideoDraft? {
            o ?: return null
            if (o["library_items"] == null && o["prompt"] == null) return null
            val items = o.arr("library_items")?.mapNotNull { (it as? JsonObject)?.let { j -> runCatching { MediaPhoto.fromJson(j) }.getOrNull() } } ?: emptyList()
            val picks = (o["library_picks"] as? JsonObject)?.let { p ->
                p.entries.mapNotNull { (id, v) -> (v as? JsonObject)?.let { c -> id to LibraryChoice(c.num("start") ?: 0.0, c.bool("sound") ?: false) } }.toMap()
            } ?: emptyMap()
            val opts = o["options"] as? JsonObject
            return VideoDraft(
                prompt = o.str("prompt").orEmpty(),
                minutes = opts?.num("target_minutes"), aspect = opts?.str("aspect"), platform = opts?.str("platform"), resolution = opts?.str("resolution"), language = opts?.str("language"),
                captions = opts?.bool("captions"), style = opts?.str("style"), ownMediaOnly = opts?.bool("own_media_only"),
                library = items, picks = picks.filterKeys { k -> items.any { it.id == k } },
                clipIds = o.arr("clips")?.mapNotNull { (it as? JsonPrimitive)?.takeIf { p -> p.isString }?.content } ?: emptyList(),
                phonePhotos = (o.int("phone_photos") ?: 0).coerceAtLeast(0), gone = (o.int("gone") ?: 0).coerceAtLeast(0),
            )
        }
    }
}

object DraftNotice {
    /** "2 of your files are no longer available and were left out." and, when the request had photos from the phone, "3 photos from your phone were not kept. Add them again if you want them." Null: nothing to say. */
    fun text(gone: Int, phonePhotos: Int): String? {
        val parts = listOfNotNull(
            Txt.n(R.plurals.restore_gone, gone).takeIf { gone > 0 },
            Txt.n(R.plurals.restore_phone_photos, phonePhotos).takeIf { phonePhotos > 0 },
        )
        return parts.takeIf { it.isNotEmpty() }?.joinToString(" ")
    }
}

/**
 * Tells, per tap on "Edit and send again", whether the draft of the video the person edits is still being brought back. While it is, Create does NOT send: a request that went out with only
 * its words while its photos and videos were still arriving once made two videos (R257). The epoch makes an answer that comes late (the draft was sent or emptied meanwhile) land nowhere.
 */
class RestoreGate {
    private var running = 0
    var epoch: Int = 0
        private set

    /** True while at least one restore is in flight. */
    val busy: Boolean get() = running > 0

    /** A restore starts: its token is the epoch it belongs to. */
    fun begin(): Int { running++; return epoch }

    /** The restore of [token] ends (always, also on a failure). A restore that belonged to a draft that was sent or emptied meanwhile releases nothing: the new draft's own restore is not its to end. */
    fun end(token: Int) { if (token == epoch && running > 0) running-- }

    /** Whether an answer that belongs to [token] may still change the draft. */
    fun current(token: Int): Boolean = token == epoch

    /** The draft was sent or emptied: whatever is still on its way no longer belongs to it, and nothing holds the new draft back. */
    fun reset() { epoch++; running = 0 }
}

/**
 * ONE Create per person intent (R257). A send that ended without a video (no connection, a price that moved) leaves the request id behind for the SAME request, so tapping again, after a timeout whose
 * answer was lost, a 409 `price_changed` or a lost connection, can never make a second video: the server answers the first one. A different request (other words, options, attachments) gets a new id, and a
 * video that was accepted ends the intent.
 */
class CreateIntent {
    private var fingerprint: String? = null
    private var id: String? = null

    /** The request id to use for a request with this [fingerprint]: the one left behind when it is the same request, else a new one. */
    fun idFor(fingerprint: String, fresh: () -> String): String {
        val kept = id?.takeIf { this.fingerprint == fingerprint }
        return kept ?: fresh()
    }

    /** The id left behind for this very request, or null. */
    fun reuse(fingerprint: String): String? = id.takeIf { this.fingerprint == fingerprint }

    /** The send ended without the server taking the request: the same request keeps this id. */
    fun keep(fingerprint: String, id: String) { this.fingerprint = fingerprint; this.id = id }

    /** The server took the request (or the intent ended): nothing is kept. */
    fun clear() { fingerprint = null; id = null }

    val kept: Pair<String, String>? get() = fingerprint?.let { f -> id?.let { f to it } }
}
