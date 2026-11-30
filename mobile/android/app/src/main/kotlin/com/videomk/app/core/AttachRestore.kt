package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withTimeoutOrNull

/**
 * "Edit and send again" brings back what the request was made with, not only its words (R194 client; the gap R191 left): the My media items and the ready clips of the refused or
 * failed request. Each is asked about once; one that is gone (deleted, expired) is left out and the person is told in one line. A question that cannot be answered (no connection) keeps
 * the item: Create asks the server again anyway and says so if it is really gone. Pure and injectable, so it is unit-tested (AttachRestoreTest).
 */
data class RestoreSnapshot(
    val library: List<MediaPhoto> = emptyList(), val libraryChoices: Map<String, LibraryChoice> = emptyMap(),
    /** The ready clips of the request (their server ids); the phone files are not needed any more. */
    val clips: List<ClipEntry> = emptyList(),
    /** Photos from the phone that were still in memory (a request that failed before the server took it): the prepared JPEGs and what was read from each. */
    val photos: List<RestoredPhoto> = emptyList(),
    /** R257: the video this request became: the server keeps its whole request (`GET videos/{id}/draft`), which is what "Edit and send again" brings back first. Null: only what this app session remembers. */
    val videoId: String? = null,
    /**
     * R287: the request as it was SAVED on the phone (its options, its dictation ids) and the id of that saved request. A card that failed before the server took the request brings all of it back,
     * also after the app was killed or updated (memory is empty then). [pendingId] is the saved request Create keeps asking to replace: it is deleted only when the new request is safely saved
     * (see AppViewModel.submitStart), never at the tap.
     */
    val options: CreateOptions? = null, val dictationIds: List<String> = emptyList(), val pendingId: String? = null,
) {
    val isEmpty: Boolean get() = library.isEmpty() && clips.isEmpty() && photos.isEmpty() && options == null && dictationIds.isEmpty()
}

/**
 * R287: how long "Edit and send again" may take. A request has up to 500 items and each is asked about on its own: the time grows with the number (never a fixed minute that drops the end
 * of a big selection), and an ask that hangs is given up on alone (the item is kept: Create asks the server again anyway). Pure.
 */
object RestoreLimits {
    /** One question to the server: after this the item is kept as "could not be checked". */
    const val PER_ASK_MILLIS = 15_000L
    /** All questions together: 60 s, or 30 s plus a quarter second per item (500 items: 155 s). */
    fun overallMillis(count: Int): Long = maxOf(60_000L, 30_000L + count.coerceAtLeast(0) * 250L)
}

class RestoredPhoto(val data: ByteArray, val meta: PhotoMeta?)

/** What asking about one item came back with. */
sealed interface Check<out T> {
    data class Found<T>(val value: T) : Check<T>
    data object Gone : Check<Nothing>
    data object Unknown : Check<Nothing>
}

object AttachRestore {
    /** Runs one question to the server and sorts the answer: found, gone (the server says there is no such item or it is not usable) or unknown (anything else: keep it). */
    suspend fun <T> ask(isGone: (Throwable) -> Boolean = ::goneAnswer, block: suspend () -> T?): Check<T> = try {
        block()?.let { Check.Found(it) } ?: Check.Gone
    } catch (e: CancellationException) { throw e } catch (e: Throwable) { if (isGone(e)) Check.Gone else Check.Unknown }

    fun goneAnswer(e: Throwable): Boolean = e is ApiError.NotFound || (e is ClipRefusal && (e.http == 404 || e.http == 410)) || (e is ApiError.LibraryVideo && e.code == "clip_not_ready")

    /** [unchecked]: items kept because their question got no answer in time (they are in [items]; Create asks the server about them again). */
    data class Library(val items: List<MediaPhoto>, val gone: Int, val unchecked: Int = 0)

    /**
     * The snapshot's My media items that still exist, in their order; the item the server sends back replaces the old copy (fresh thumbnail link).
     * R287: each ask has its own limit ([RestoreLimits.PER_ASK_MILLIS]) and all together the limit that grows with the count ([overallMillis]); an item whose ask is not answered in time is KEPT,
     * never dropped: losing part of a selection of hundreds without a word is the failure this guards against.
     */
    suspend fun library(items: List<MediaPhoto>, overallMillis: Long = RestoreLimits.overallMillis(items.size), perAskMillis: Long = RestoreLimits.PER_ASK_MILLIS, lookup: suspend (String) -> Check<MediaPhoto>): Library {
        val distinct = items.distinctBy { it.id }
        // R257: asked a few at a time (84 photos one after another took about 25 s, during which Create must wait); the answers keep the request's order
        val gate = kotlinx.coroutines.sync.Semaphore(PARALLEL)
        val answers = arrayOfNulls<Check<MediaPhoto>>(distinct.size)
        withTimeoutOrNull(overallMillis) {
            coroutineScope { distinct.mapIndexed { i, item -> async { gate.withPermit { answers[i] = withTimeoutOrNull(perAskMillis) { lookup(item.id) } ?: Check.Unknown } } }.forEach { it.await() } }
        }
        var gone = 0
        var unchecked = 0
        val kept = ArrayList<MediaPhoto>()
        for ((i, item) in distinct.withIndex()) when (val c = answers[i]) {
            is Check.Found -> kept += c.value.takeIf { it.id == item.id } ?: item
            Check.Gone -> gone++
            Check.Unknown -> kept += item
            null -> { kept += item; unchecked++ }   // the overall limit came first: kept as it was
        }
        return Library(kept, gone, unchecked)
    }

    /** How many items are asked about at the same time. */
    const val PARALLEL = 8

    data class Clips(val entries: List<ClipEntry>, val gone: Int)

    /** The clips that are still ready on the server, at most [room] of them (the video's room); the rest are counted as left out. */
    suspend fun clips(previous: List<ClipEntry>, room: Int, perAskMillis: Long = RestoreLimits.PER_ASK_MILLIS, status: suspend (String) -> Check<ClipInfo>): Clips {
        var gone = 0
        val kept = ArrayList<ClipEntry>()
        for (e in previous.filter { it.serverId != null }.distinctBy { it.serverId }) {
            if (kept.size >= room) { gone++; continue }
            when (val c = withTimeoutOrNull(perAskMillis) { status(e.serverId!!) } ?: Check.Unknown) {
                is Check.Found -> if (c.value.ready) kept += e.copy(phase = ClipPhase.Ready, info = c.value) else gone++
                Check.Unknown -> kept += e.copy(phase = ClipPhase.Ready)
                Check.Gone -> gone++
            }
        }
        return Clips(kept, gone)
    }
}

/**
 * R287: what "Edit and send again" brings back for a request that failed before the server took it, built from the request SAVED on the phone ([QueuedCreate], the authority: it holds everything,
 * also after the app was killed or updated) and, where this app session still remembers more about an item (its thumbnail, a clip's details), from [memory]. Pure, unit-tested.
 */
object SavedRequest {
    fun snapshot(job: QueuedCreate, photos: List<RestoredPhoto>, memory: RestoreSnapshot?): RestoreSnapshot {
        val remembered = memory?.library.orEmpty().associateBy { it.id }
        val choices = (memory?.libraryChoices.orEmpty() + job.choices)
        // the saved ids in their order; an item this session knows keeps its details, any other is a stand-in that Create's check replaces with the server's own copy (a video is known by its sound/start choice)
        val ids = (job.library + remembered.keys).distinct()
        val library = ids.map { id -> remembered[id] ?: MediaPhoto(id, null, "", null, 0, 0, 0L, null, kind = if (id in choices) MediaKind.Video else MediaKind.Photo) }
        val known = memory?.clips.orEmpty().filter { it.serverId != null }.associateBy { it.serverId }
        val clips = (job.clips + known.keys.filterNotNull()).distinct().map { sid -> known[sid] ?: ClipEntry(id = sid, serverId = sid, phase = ClipPhase.Ready) }
        return RestoreSnapshot(library, choices.filterKeys { it in ids }, clips, photos, options = job.options, dictationIds = job.dictation, pendingId = job.id)
    }

    /** The same for a card whose saved request cannot be read (not saved yet): only what this session remembers, and the options the card shows. */
    fun fromMemory(id: String, memory: RestoreSnapshot?, options: CreateOptions, photos: List<RestoredPhoto>): RestoreSnapshot =
        (memory ?: RestoreSnapshot()).copy(photos = photos, options = options, pendingId = id)
}
