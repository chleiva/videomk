package com.videomk.app.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * A video of My media used in a new video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6). The library keeps the whole video; the app sends which moment it starts at
 * ([start], default 0: the first seconds) and whether to use its sound ([sound], the switch in Options). The app sends `library_media` entries as `{id, start, sound}` and the SERVER prepares that cut after Create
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

/** The seconds that fit: the latest start is the one that still leaves a whole [used]; a video of that length or less has no start to choose. [used] is the server's `video_upload.used_seconds`. */
object LibraryCut {
    fun maxStart(durationSeconds: Double?, used: Int = VideoRules.USED_SECONDS): Double {
        val d = durationSeconds ?: return 0.0
        return maxOf(0.0, Math.floor((d - used) * 2) / 2.0)
    }
    fun canChoose(durationSeconds: Double?, used: Int = VideoRules.USED_SECONDS): Boolean = maxStart(durationSeconds, used) >= 0.5

    /** "0:12 - 0:17" for the screen reader and the slider's label. */
    fun range(start: Double, durationSeconds: Double?, used: Int = VideoRules.USED_SECONDS): String {
        val end = minOf(start + used, durationSeconds ?: (start + used))
        return "${VideoLabels.duration(start)} - ${VideoLabels.duration(end)}"
    }
}

/** A My media video of the draft with the cut it will use: it starts at [LibraryChoice.start] (0 unless the person trimmed it) and uses its sound only when the one switch in Options is on and the video has sound. */
data class LibraryClip(val video: MediaPhoto, val choice: LibraryChoice = LibraryChoice()) {
    val id: String get() = video.id
}

/**
 * All the My media videos of the draft. Lives in the composer's ViewModel. [sync] follows the draft's library list: a new video is ready at once with the first seconds and the sound the switch says
 * ([defaultSound]); nothing is asked. [choose] records a trim (another start). Nothing here calls the server and nothing here ever holds Create back: Create sends `{id, start, sound}` and the server
 * prepares the cut after accepting the request (R192).
 */
class LibraryClipController(private val onState: (List<LibraryClip>) -> Unit = {}) {
    var entries: List<LibraryClip> = emptyList(); private set

    /** The one sound choice of the draft ("Use the sound of my videos", on by default). */
    var defaultSound: () -> Boolean = { true }

    private fun publish(list: List<LibraryClip>) { entries = list; onState(list) }

    /** The draft's My media items changed: new videos come in (ready), videos that left go. Photos are ignored. */
    fun sync(items: List<MediaPhoto>) {
        val videos = items.filter { it.isVideo }.distinctBy { it.id }
        val byId = entries.associateBy { it.id }
        val next = videos.map { v -> byId[v.id]?.copy(video = v) ?: LibraryClip(v, LibraryChoice(0.0, defaultSound() && v.hasAudio)) }
        if (next != entries) publish(next)
    }

    /** A trim: this video starts at another moment. */
    fun choose(id: String, choice: LibraryChoice) {
        if (entries.none { it.id == id }) return
        publish(entries.map { if (it.id == id) it.copy(choice = choice) else it })
    }

    /** The switch changed: every video takes the new sound answer (a video without sound stays silent), keeping its start. */
    fun setSound(keep: Boolean) = publish(entries.map { it.copy(choice = it.choice.copy(sound = keep && it.video.hasAudio)) })

    fun remove(id: String) { publish(entries.filterNot { it.id == id }) }
    fun clear() { publish(emptyList()) }

    /** The choices of the videos, for `library_media`. */
    fun choices(): Map<String, LibraryChoice> = entries.associate { it.id to it.choice }
}
