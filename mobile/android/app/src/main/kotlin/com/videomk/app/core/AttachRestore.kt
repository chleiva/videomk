package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.sync.withPermit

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
) {
    val isEmpty: Boolean get() = library.isEmpty() && clips.isEmpty() && photos.isEmpty()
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

    data class Library(val items: List<MediaPhoto>, val gone: Int)

    /** The snapshot's My media items that still exist, in their order; the item the server sends back replaces the old copy (fresh thumbnail link). */
    suspend fun library(items: List<MediaPhoto>, lookup: suspend (String) -> Check<MediaPhoto>): Library {
        val distinct = items.distinctBy { it.id }
        // R257: asked a few at a time (84 photos one after another took about 25 s, during which Create must wait); the answers keep the request's order
        val gate = kotlinx.coroutines.sync.Semaphore(PARALLEL)
        val answers = coroutineScope { distinct.map { item -> async { gate.withPermit { lookup(item.id) } } }.map { it.await() } }
        var gone = 0
        val kept = ArrayList<MediaPhoto>()
        for ((item, c) in distinct.zip(answers)) when (c) {
            is Check.Found -> kept += c.value.takeIf { it.id == item.id } ?: item
            Check.Unknown -> kept += item
            Check.Gone -> gone++
        }
        return Library(kept, gone)
    }

    /** How many items are asked about at the same time. */
    const val PARALLEL = 8

    data class Clips(val entries: List<ClipEntry>, val gone: Int)

    /** The clips that are still ready on the server, at most [room] of them (the video's room); the rest are counted as left out. */
    suspend fun clips(previous: List<ClipEntry>, room: Int, status: suspend (String) -> Check<ClipInfo>): Clips {
        var gone = 0
        val kept = ArrayList<ClipEntry>()
        for (e in previous.filter { it.serverId != null }.distinctBy { it.serverId }) {
            if (kept.size >= room) { gone++; continue }
            when (val c = status(e.serverId!!)) {
                is Check.Found -> if (c.value.ready) kept += e.copy(phase = ClipPhase.Ready, info = c.value) else gone++
                Check.Unknown -> kept += e.copy(phase = ClipPhase.Ready)
                Check.Gone -> gone++
            }
        }
        return Clips(kept, gone)
    }
}
