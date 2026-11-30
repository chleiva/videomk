package com.videomk.app.core

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay

/** The phone's file for a queued video (a content Uri read where it is; nothing is copied). Null when it is gone. */
fun interface LvSources { fun open(video: LvQueuedVideo): RawSource? }

/** How one video's upload ended. The runner turns it into a queue event or a wait. */
sealed interface LvUploadOutcome {
    /** Every part arrived and `complete` answered: [uploadId] is what quote and start take. */
    data class Done(val uploadId: String) : LvUploadOutcome
    /** A Wi-Fi-only request stopped between parts because the connection turned metered; what arrived is kept. */
    data object WaitingWifi : LvUploadOutcome
    /** Something changed in the saved video (a slot that is gone starts again, fresh links): run it again at once. */
    data object Again : LvUploadOutcome
    data class Failed(val error: LvError) : LvUploadOutcome
    /** The phone's file cannot be read any more. */
    data object FileGone : LvUploadOutcome
}

/**
 * The long-video upload, slice C of R228: `POST /long-videos/upload-slot` (multipart), links for parts in batches of up to 50, one `PUT` per part through the R216 [RawUploader] port (the same
 * OkHttp implementation the library uses; a fake in tests), `complete`. 64 MiB parts come from the slot itself (`part_size_bytes`), never from here.
 *  - the saved video keeps the slot, every ETag and the byte count after each part, so a kill, a reboot or a lost connection carries on from the last part that arrived;
 *  - links older than 100 minutes are asked for again BEFORE a part is sent (a link lives one hour, the upload up to 24 hours); a refused link (4xx) is asked for again too, not for ever;
 *  - a Wi-Fi-only request waits between parts while the connection is metered;
 *  - the measured speed of every part feeds the R216 moving average (the time estimate of the size sheet and of the Uploading line).
 * Nothing here knows about prices or jobs: it only gets one file onto the server.
 */
class LvUploader(
    private val api: () -> LongVideoApi?, private val uploader: RawUploader, private val sources: LvSources,
    private val speed: SpeedStore? = null, private val now: () -> Long = System::currentTimeMillis,
    private val wait: suspend (Long) -> Unit = { delay(it) }, private val metered: () -> Boolean = { false },
    private val tries: Int = 3, private val backoffMillis: (Int) -> Long = { 500L * it },
) {
    suspend fun upload(wifiOnly: Boolean, start: LvQueuedVideo, save: (LvQueuedVideo) -> Unit, progress: (Long) -> Unit): LvUploadOutcome {
        val a = api() ?: return LvUploadOutcome.Failed(LvError.Network)
        var v = start
        val src = sources.open(v) ?: return LvUploadOutcome.FileGone
        val size = src.length
        if (size <= 0) return LvUploadOutcome.FileGone
        try {
            if (v.slotId == null) {
                val slot = try { a.uploadSlot(size, contentTypeOf(v.mime, v.name), multipart = true) } catch (e: CancellationException) { throw e } catch (e: Exception) { return LvUploadOutcome.Failed(LvError.of(e)) }
                v = v.copy(slotId = slot.uploadId, partSize = slot.partSizeBytes, etags = emptyMap(), slotAt = now(), sent = 0L)
                save(v)
                if (!slot.multipart) return single(slot, v, src, save, progress)
            }
            return parts(a, wifiOnly, v, src, size, save, progress)
        } catch (e: RawSourceGone) {
            return LvUploadOutcome.FileGone
        }
    }

    /** A slot without parts (a file the server takes in one POST): the same file, one request. */
    private suspend fun single(slot: LvSlot, v: LvQueuedVideo, src: RawSource, save: (LvQueuedVideo) -> Unit, progress: (Long) -> Unit): LvUploadOutcome {
        val url = slot.postUrl ?: return LvUploadOutcome.Failed(LvError.Server())
        return try {
            val t0 = now()
            withNet { uploader.post(url, slot.postFields, contentTypeOf(v.mime, v.name), src, progress) }
            learn(src.length, now() - t0)
            LvUploadOutcome.Done(slot.uploadId)
        } catch (e: RawUploadRefused) { restart(v, save) } catch (e: ApiError) { LvUploadOutcome.Failed(LvError.of(e)) }
    }

    private suspend fun parts(a: LongVideoApi, wifiOnly: Boolean, start: LvQueuedVideo, src: RawSource, size: Long, save: (LvQueuedVideo) -> Unit, progress: (Long) -> Unit): LvUploadOutcome {
        var v = start
        val slot = v.slotId ?: return LvUploadOutcome.Failed(LvError.Server())
        val partSize = v.partSize?.takeIf { it > 0 } ?: return restart(v, save)
        val total = ((size + partSize - 1) / partSize).toInt()
        var links = HashMap<Int, String>(); var linksAt = 0L
        var n = 1
        while (n <= total) {
            if (v.etags.containsKey(n)) { n++; continue }
            // a Wi-Fi-only upload stops between parts when the connection turns metered; what arrived is kept
            if (wifiOnly && metered()) { save(v); return LvUploadOutcome.WaitingWifi }
            if (links[n] == null || now() - linksAt > RawVideoRules.LINK_FRESH_MILLIS) {
                val want = (n..total).filter { !v.etags.containsKey(it) }.take(MAX_URLS)
                val got = try { a.partUrls(slot, want) } catch (e: CancellationException) { throw e } catch (e: Exception) {
                    val err = LvError.of(e)
                    // the slot is gone (swept, or never valid): it starts again as a new one (not for ever)
                    return if (err is LvError.NotFound || err is LvError.BadRequest) restart(v, save) else LvUploadOutcome.Failed(err)
                }
                links = HashMap(got.associate { it.partNumber to it.url }); linksAt = now()
                if (links[n] == null) return LvUploadOutcome.Failed(LvError.Server())
            }
            val offset = (n - 1) * partSize
            val bytes = minOf(partSize, size - offset)
            val etag = try {
                val t0 = now()
                withNet { uploader.putPart(links.getValue(n), src, offset, bytes) { sent -> progress(offset + sent) } }.also { learn(bytes, now() - t0) }
            } catch (e: RawUploadRefused) {
                // the link is not good any more: a fresh one is asked for (same slot, what arrived is kept); not for ever
                if (v.reslots >= RawVideoRules.MAX_RESLOTS) return LvUploadOutcome.Failed(LvError.Server())
                v = v.copy(reslots = v.reslots + 1); save(v); links.clear(); continue
            } catch (e: ApiError) { return LvUploadOutcome.Failed(LvError.of(e)) }
            v = v.copy(etags = v.etags + (n to etag), sent = maxOf(v.sent, offset + bytes)); save(v)
            n++
        }
        return try {
            val done = a.completeUpload(slot, v.etags.entries.sortedBy { it.key }.map { LvDonePart(it.key, it.value) })
            LvUploadOutcome.Done(done.uploadId)
        } catch (e: CancellationException) { throw e } catch (e: Exception) {
            val err = LvError.of(e)
            // a wrong or missing part answers 400 bad_request: start the upload again (the contract); a slot that is gone does too
            if (err is LvError.BadRequest || err is LvError.NotFound) restart(v, save) else LvUploadOutcome.Failed(err)
        }
    }

    private fun restart(v: LvQueuedVideo, save: (LvQueuedVideo) -> Unit): LvUploadOutcome {
        if (v.reslots >= RawVideoRules.MAX_RESLOTS) return LvUploadOutcome.Failed(LvError.Server())
        save(v.withoutSlot().copy(reslots = v.reslots + 1))
        return LvUploadOutcome.Again
    }

    private suspend fun <T> withNet(block: suspend () -> T): T {
        var attempt = 0
        while (true) {
            try { return block() } catch (e: ApiError.Network) { if (++attempt >= tries) throw e; wait(backoffMillis(attempt)) }
        }
    }

    private fun learn(bytes: Long, millis: Long) {
        val st = speed ?: return
        val next = RawUploadAdvice.learn(st.load(), bytes, millis) ?: return
        if (next != st.load()) runCatching { st.save(next) }
    }

    companion object {
        const val MAX_URLS = 50
        private val TYPES = setOf("video/mp4", "video/quicktime", "video/x-matroska", "video/webm", "video/x-m4v")
        private val EXT = mapOf("mp4" to "video/mp4", "m4v" to "video/x-m4v", "mov" to "video/quicktime", "qt" to "video/quicktime", "mkv" to "video/x-matroska", "webm" to "video/webm")

        /** The slot takes only the types the contract lists: the phone's word when it is one of them, else the file's extension, else MP4. */
        fun contentTypeOf(mime: String?, name: String?): String {
            val m = mime?.lowercase()?.substringBefore(';')?.trim().orEmpty()
            if (m in TYPES) return m
            return name?.substringAfterLast('.', "")?.lowercase()?.let { EXT[it] } ?: "video/mp4"
        }
    }
}
