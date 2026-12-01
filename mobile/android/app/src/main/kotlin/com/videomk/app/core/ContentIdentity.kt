package com.videomk.app.core

import java.io.InputStream
import java.security.MessageDigest

// R357: the Create tray never holds the same file twice. A picker hands over a different URI (and often a different name) for the same recording, so neither says it is a repeat: the file's CONTENT does.
// The identity is the size plus a hash of the first and the last chunk (cheap even for a 4 GB video; two different recordings of the same size differ in their first or last 64 KiB). Same scheme and
// the same text as the iPhone's `ContentIdentity`. Pure: it takes the way to open the file, so tests need no phone.
object ContentIdentity {
    const val CHUNK = 64 * 1024

    /** Null for an empty or unreadable file: nothing is ever treated as a repeat on a guess. [open] is called once or twice (each stream is read and closed). */
    fun of(size: Long?, open: () -> InputStream?): String? {
        val n = size?.takeIf { it > 0 } ?: return null
        return try {
            val md = MessageDigest.getInstance("SHA-256")
            md.update("ci1|$n|".toByteArray())
            val head = minOf(n, CHUNK.toLong()).toInt()
            val a = open()?.use { readAt(it, 0L, head) } ?: return null
            md.update(a)
            if (n > CHUNK) {
                val tail = minOf(CHUNK.toLong(), n - CHUNK).toInt()
                val b = open()?.use { readAt(it, n - tail, tail) } ?: return null
                md.update(b)
            }
            md.digest().joinToString("") { "%02x".format(it) }
        } catch (e: Exception) { null }
    }

    /** [length] bytes from [offset] (skipping forward), or null when the stream ends early. */
    private fun readAt(s: InputStream, offset: Long, length: Int): ByteArray? {
        var left = offset
        while (left > 0) {
            val k = s.skip(left)
            if (k <= 0) { if (s.read() < 0) return null else left-- } else left -= k
        }
        val out = ByteArray(length)
        var got = 0
        while (got < length) { val r = s.read(out, got, length - got); if (r < 0) return null; got += r }
        return out
    }
}

/** What the tray remembers: the identity of each item, and how many repeats were skipped (for the small note "N duplicates skipped"). */
class TrayIdentities {
    private val byItem = LinkedHashMap<String, String>()
    var skipped: Int = 0
        private set

    /** True when another item of the tray already has this identity ([live]: only these items are in the tray now; a removed one no longer counts). A null identity is never a repeat. */
    fun isRepeat(key: String?, except: String? = null, also: Set<String> = emptySet(), live: Set<String>? = null): Boolean {
        if (key == null) return false
        return key in also || byItem.any { (id, v) -> id != except && v == key && (live == null || id in live) }
    }
    fun remember(id: String, key: String?) { if (key != null) byItem[id] = key }
    fun forget(id: String) { byItem.remove(id) }
    fun skipOne() { skipped++ }
    fun reset() { byItem.clear(); skipped = 0 }
    fun has(id: String): Boolean = id in byItem
    fun values(live: Set<String>? = null): Set<String> = byItem.filterKeys { live == null || it in live }.values.toSet()
}
