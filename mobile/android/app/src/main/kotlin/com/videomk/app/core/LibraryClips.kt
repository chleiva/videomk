package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/**
 * A video of My media used in a new video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6). The library keeps the whole video; here, once per video, the person says which 5 seconds
 * ([start], default 0) and whether to use its sound ([sound], default no). The app then asks the server to prepare that cut (`from-library`), follows the clip until it is ready, and
 * sends `library_media` entries as `{id, start, sound}`. A video with the same choices is prepared once (the server caches it), so a repeat costs nothing.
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
    /** Waiting for the one question. */
    data object NeedsChoice : LibraryPhase
    /** The server is preparing the cut; [slow] after 45 seconds. */
    data class Preparing(val slow: Boolean = false) : LibraryPhase
    data object Ready : LibraryPhase
    data class Failed(val failure: ClipFailure) : LibraryPhase
}

data class LibraryClip(val video: MediaPhoto, val choice: LibraryChoice? = null, val phase: LibraryPhase = LibraryPhase.NeedsChoice, val clipId: String? = null) {
    val id: String get() = video.id
    val ready: Boolean get() = phase is LibraryPhase.Ready
}

/**
 * All the My media videos of the draft. Lives in the composer's ViewModel. [sync] follows the draft's library list; a new video asks its one question ([asking]); an answer
 * ([choose]) starts the preparation and the poll. [gate] is what Create may do (same words as for clips taken in Create).
 */
class LibraryClipController(
    private val scope: CoroutineScope,
    private val onState: (List<LibraryClip>) -> Unit = {},
    private val wait: suspend (Long) -> Unit = { delay(it) },
    private val nowMillis: () -> Long = System::currentTimeMillis,
) {
    var entries: List<LibraryClip> = emptyList(); private set
    private var api: ClipApi? = null
    private val jobs = HashMap<String, Job>()
    private val reopened = LinkedHashSet<String>()

    fun attach(api: ClipApi?) { this.api = api }

    private fun publish(list: List<LibraryClip>) { entries = list; onState(list) }
    private fun update(id: String, f: (LibraryClip) -> LibraryClip) = publish(entries.map { if (it.id == id) f(it) else it })

    /** The draft's My media items changed: new videos come in (asking), videos that left go (their preparation stops). Photos are ignored. */
    fun sync(items: List<MediaPhoto>) {
        val videos = items.filter { it.isVideo }.distinctBy { it.id }
        val keep = videos.map { it.id }.toSet()
        entries.filter { it.id !in keep }.forEach { jobs.remove(it.id)?.cancel(); reopened.remove(it.id) }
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

    /** The answer for one video. The same answer as before changes nothing. */
    fun choose(id: String, choice: LibraryChoice) {
        val e = entries.firstOrNull { it.id == id } ?: return
        reopened.remove(id)
        if (e.choice == choice && (e.phase is LibraryPhase.Ready || e.phase is LibraryPhase.Preparing)) { publish(entries); return }
        jobs.remove(id)?.cancel()
        update(id) { it.copy(choice = choice, phase = LibraryPhase.Preparing(), clipId = null) }
        jobs[id] = scope.launch { prepare(id) }
    }

    /** "Use for all": the same sound answer and start (kept inside each video's own length) for every video that is asking. */
    fun chooseAll(choice: LibraryChoice) {
        for (e in asking) choose(e.id, choice.copy(start = minOf(choice.start, LibraryCut.maxStart(e.video.duration))))
    }

    /** The preparation again with the same answer (after a failure, or when Create says the cut was not ready). A cut prepared before is cached by the server: it answers at once. */
    fun retry(id: String) {
        val e = entries.firstOrNull { it.id == id } ?: return
        val c = e.choice ?: return
        jobs.remove(id)?.cancel()
        update(id) { it.copy(phase = LibraryPhase.Preparing(), clipId = null) }
        jobs[id] = scope.launch { prepare(id, c) }
    }

    fun reprepareAll() { entries.filter { it.choice != null }.forEach { retry(it.id) } }

    fun remove(id: String) { jobs.remove(id)?.cancel(); reopened.remove(id); publish(entries.filterNot { it.id == id }) }
    fun clear() { jobs.values.forEach { it.cancel() }; jobs.clear(); reopened.clear(); publish(emptyList()) }

    /** What Create may do: wait while a cut is being prepared or still asked about; ask the person to remove one that could not be prepared. */
    val gate: ClipCreate get() = when {
        entries.any { it.phase is LibraryPhase.NeedsChoice || it.phase is LibraryPhase.Preparing } || entries.any { (it.phase as? LibraryPhase.Failed)?.failure?.problem == VideoProblem.Stalled } -> ClipCreate.Wait
        entries.any { it.phase is LibraryPhase.Failed } -> ClipCreate.Remove
        else -> ClipCreate.Go
    }

    /** The choices of the videos that are ready, for `library_media`. */
    fun choices(): Map<String, LibraryChoice> = entries.filter { it.ready }.mapNotNull { e -> e.choice?.let { e.id to it } }.toMap()

    private suspend fun prepare(id: String, choice: LibraryChoice? = null) {
        val c = choice ?: entries.firstOrNull { it.id == id }?.choice ?: return
        val a = api
        if (a == null) { fail(id, ClipFailure(VideoProblem.Other)); return }
        try {
            val clip = a.fromLibrary(id, c.start, c.sound)
            if (clip.ready) { ready(id, clip); return }
            if (clip.status == "rejected" || clip.status == "failed") { finish(id, clip); return }
            poll(id, clip.id)
        } catch (e: CancellationException) { throw e
        } catch (e: Exception) { fail(id, VideoRules.failureOf(e)) }
    }

    private suspend fun poll(id: String, clipId: String) {
        val a = api ?: return
        val started = nowMillis(); var errors = 0
        while (true) {
            val elapsed = nowMillis() - started
            if (elapsed > VideoRules.GIVE_UP_MILLIS) { fail(id, ClipFailure(VideoProblem.Stalled)); return }
            if (elapsed > VideoRules.SLOW_AFTER_MILLIS) update(id) { e -> if ((e.phase as? LibraryPhase.Preparing)?.slow == false) e.copy(phase = LibraryPhase.Preparing(slow = true)) else e }
            wait(VideoRules.pollIntervalMillis(elapsed))
            val s = try { a.status(clipId).also { errors = 0 } } catch (e: CancellationException) { throw e
            } catch (e: ClipRefusal) { fail(id, VideoRules.failureOf(e)); return
            } catch (e: Exception) { if (++errors >= VideoRules.MAX_STATUS_ERRORS) { fail(id, ClipFailure(VideoProblem.Stalled)); return }; continue }
            if (s.status != "analysing" && s.status != "pending") { finish(id, s); return }
        }
    }

    private fun finish(id: String, clip: ClipInfo) {
        when {
            clip.ready -> ready(id, clip)
            clip.status == "rejected" || clip.code == "rejected" -> fail(id, ClipFailure(VideoProblem.Rejected))
            else -> fail(id, ClipFailure(VideoProblem.PrepFailed, clip.message))
        }
    }

    private fun ready(id: String, clip: ClipInfo) = update(id) { it.copy(phase = LibraryPhase.Ready, clipId = clip.id.ifEmpty { it.clipId }) }
    private fun fail(id: String, f: ClipFailure) = update(id) { it.copy(phase = LibraryPhase.Failed(f)) }
}
