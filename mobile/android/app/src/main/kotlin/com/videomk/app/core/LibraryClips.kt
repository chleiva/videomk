package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * A video of My media used in a new video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6). The library keeps the whole video; here, once per video, the person says which 5 seconds
 * ([start], default 0) and whether to use its sound ([sound], default no). The app sends `library_media` entries as `{id, start, sound}` and the SERVER prepares that cut after Create
 * accepts the request (R192); a video with the same choices is prepared once (the server caches it), so a repeat costs nothing.
 */
data class LibraryChoice(val start: Double = 0.0, val sound: Boolean = false) {
    /** One decimal, never negative: what the server keeps. */
    val wireStart: Double get() = Math.round(maxOf(0.0, start) * 10) / 10.0
}

object LibraryMediaRequests {
    fun prepareBody(libraryId: String, start: Double, sound: Boolean): JsonObject = buildJsonObject {
        put("library_id", libraryId)
        put("start", LibraryChoice(start).wireStart)
        put("sound", sound)
    }

    /** `library_media` of `generate` and of the request check: a photo (or a video with no choice) is its id; a video with a choice is `{id, start, sound}`. */
    fun json(ids: List<String>, choices: Map<String, LibraryChoice>): JsonArray = JsonArray(ids.map { entry(it, choices[it]) })

    fun entry(id: String, choice: LibraryChoice?): JsonElement =
        if (choice == null) JsonPrimitive(id) else buildJsonObject { put("id", id); put("start", choice.wireStart); put("sound", choice.sound) }
}

/** The 5 seconds that fit: the latest start is the one that still leaves a whole [VideoRules.USED_SECONDS]; a video of that length or less has no start to choose. */
object LibraryCut {
    fun maxStart(durationSeconds: Double?): Double {
        val d = durationSeconds ?: return 0.0
        return maxOf(0.0, Math.floor((d - VideoRules.USED_SECONDS) * 2) / 2.0)
    }
    fun canChoose(durationSeconds: Double?): Boolean = maxStart(durationSeconds) >= 0.5

    /** "0:12 to 0:17" for the screen reader and the slider's label. */
    fun range(start: Double, durationSeconds: Double?): String {
        val end = minOf(start + VideoRules.USED_SECONDS, durationSeconds ?: (start + VideoRules.USED_SECONDS))
        return "${VideoLabels.duration(start)} - ${VideoLabels.duration(end)}"
    }
}

sealed interface LibraryPhase {
    /** Waiting for the one question (optional: closing the sheet uses the first 5 seconds, no sound). */
    data object NeedsChoice : LibraryPhase
    /** The choice is made (or defaulted). Nothing is prepared by the app: the server prepares the cut AFTER Create (R192, docs/CREATE_FIRE_AND_FORGET_DESIGN.md). */
    data object Ready : LibraryPhase
}

data class LibraryClip(val video: MediaPhoto, val choice: LibraryChoice? = null, val phase: LibraryPhase = LibraryPhase.NeedsChoice) {
    val id: String get() = video.id
    val ready: Boolean get() = phase is LibraryPhase.Ready
}

/**
 * All the My media videos of the draft. Lives in the composer's ViewModel. [sync] follows the draft's library list; a new video asks its one question ([asking]); an answer
 * ([choose]) records the cut. Nothing here calls the server and nothing here ever holds Create back: the app used to prepare the cut when the video was attached and wait for it
 * (a gate, with "still preparing" and "stalled" states); now Create sends `{id, start, sound}` with `prepare_after_create` and the server prepares the cut after accepting the request.
 */
class LibraryClipController(private val onState: (List<LibraryClip>) -> Unit = {}) {
    var entries: List<LibraryClip> = emptyList(); private set
    private val reopened = LinkedHashSet<String>()

    private fun publish(list: List<LibraryClip>) { entries = list; onState(list) }
    private fun update(id: String, f: (LibraryClip) -> LibraryClip) = publish(entries.map { if (it.id == id) f(it) else it })

    /** The draft's My media items changed: new videos come in (asking), videos that left go. Photos are ignored. */
    fun sync(items: List<MediaPhoto>) {
        val videos = items.filter { it.isVideo }.distinctBy { it.id }
        val keep = videos.map { it.id }.toSet()
        entries.filter { it.id !in keep }.forEach { reopened.remove(it.id) }
        val byId = entries.associateBy { it.id }
        val next = videos.map { v -> byId[v.id]?.copy(video = v) ?: LibraryClip(v) }
        if (next != entries) publish(next)
    }

    /** The videos the one question is open for, in the order of the draft: the new ones, and one the person tapped to change. */
    val asking: List<LibraryClip> get() = entries.filter { it.phase is LibraryPhase.NeedsChoice || it.id in reopened }

    fun reopen(id: String) { if (entries.any { it.id == id }) { reopened.add(id); publish(entries) } }

    /** The sheet was closed without an answer: every video still unanswered uses the defaults (from the start, no sound); a video that was only being changed stays as it was. */
    fun dismiss() {
        reopened.clear()
        asking.filter { it.phase is LibraryPhase.NeedsChoice }.forEach { choose(it.id, LibraryChoice()) }
        publish(entries)
    }

    /** The answer for one video. */
    fun choose(id: String, choice: LibraryChoice) {
        if (entries.none { it.id == id }) return
        reopened.remove(id)
        update(id) { it.copy(choice = choice, phase = LibraryPhase.Ready) }
    }

    /** "Use for all": the same sound answer and start (kept inside each video's own length) for every video that is asking. */
    fun chooseAll(choice: LibraryChoice) {
        for (e in asking) choose(e.id, choice.copy(start = minOf(choice.start, LibraryCut.maxStart(e.video.duration))))
    }

    fun remove(id: String) { reopened.remove(id); publish(entries.filterNot { it.id == id }) }
    fun clear() { reopened.clear(); publish(emptyList()) }

    /** The choices of the videos the person answered, for `library_media` (an unanswered video is sent as its id: from the start, no sound). */
    fun choices(): Map<String, LibraryChoice> = entries.mapNotNull { e -> e.choice?.let { e.id to it } }.toMap()
}
