package com.videomk.app.core

import java.io.File
import java.io.RandomAccessFile

/**
 * R435: the few header facts of an MP4 / MOV that the upload optimiser must keep right, read and fixed IN PLACE (no byte of the picture or the sound is touched, nothing is copied). Pure JVM, no platform class:
 * every rule here is tested on files ffmpeg wrote.
 *
 * Why it exists: a re-encode writes a NEW file, and the platform muxer stamps it with "now" and without the original's place. The server reads a video's capture time from the container only when the
 * phone did not send one (and only with the person's time-and-place consent), so a copy that says "made now" would be a wrong date. So after the copy is made:
 *  - [patchCreation] puts the ORIGINAL's creation time into mvhd, tkhd and mdhd (or 0, "unknown", when the original had none, never "now");
 *  - [stripLocation] turns every location atom (`©xyz`, `loci`) into a `free` atom (the place is sent separately, rounded, only when the person allowed it; a file never carries more than that);
 *  - [read] says what a file carries (creation time, rotation, location, the stored size), for the tests and for the checks after a copy.
 */
object Mp4Header {
    /** Seconds from 1904-01-01 (the MP4 epoch) to 1970-01-01. */
    const val EPOCH_DELTA = 2_082_844_800L

    data class Info(val creationUnix: Long?, val modificationUnix: Long?, val rotation: Int, val hasLocation: Boolean, val width: Int, val height: Int) {
        /** The size a player shows: the stored size with the rotation applied. */
        val displayWidth: Int get() = if (rotation == 90 || rotation == 270) height else width
        val displayHeight: Int get() = if (rotation == 90 || rotation == 270) width else height
    }

    private val CONTAINERS = setOf("moov", "trak", "mdia", "udta")
    private const val XYZ = "©xyz"
    /** The atoms that carry a place: `©xyz` (a phone's camera: ISO 6709 text) and `loci` (3GPP location: what ffmpeg and some muxers write). */
    private val PLACE_ATOMS = setOf(XYZ, "loci")

    private class Box(val type: String, val start: Long, val body: Long, val end: Long)

    private fun RandomAccessFile.u32(): Long = ((read().toLong() and 0xff) shl 24) or ((read().toLong() and 0xff) shl 16) or ((read().toLong() and 0xff) shl 8) or (read().toLong() and 0xff)
    private fun RandomAccessFile.u64(): Long = (u32() shl 32) or u32()
    private fun RandomAccessFile.putU32(v: Long) { write(((v shr 24) and 0xff).toInt()); write(((v shr 16) and 0xff).toInt()); write(((v shr 8) and 0xff).toInt()); write((v and 0xff).toInt()) }
    private fun RandomAccessFile.putU64(v: Long) { putU32(v ushr 32); putU32(v and 0xffffffffL) }

    /** The boxes inside [start, end), headers only. A box with a size that does not fit stops the walk (a damaged file reads as far as it can). */
    private fun children(f: RandomAccessFile, start: Long, end: Long): List<Box> {
        val out = ArrayList<Box>()
        var p = start
        while (p + 8 <= end) {
            f.seek(p)
            var size = f.u32()
            val typeBytes = ByteArray(4).also { f.readFully(it) }
            val type = String(typeBytes, Charsets.ISO_8859_1)
            var body = p + 8
            if (size == 1L) { size = f.u64(); body = p + 16 } else if (size == 0L) size = end - p
            if (size < body - p || p + size > end) break
            out += Box(type, p, body, p + size)
            p += size
        }
        return out
    }

    private fun walk(f: RandomAccessFile, start: Long, end: Long, visit: (Box) -> Unit) {
        for (b in children(f, start, end)) {
            visit(b)
            when (b.type) {
                in CONTAINERS, "ilst" -> walk(f, b.body, b.end, visit)
                // `meta` is a full box (4 bytes of version and flags first) in an MP4 and a plain box in a QuickTime file: ffmpeg and iTunes keep tags in udta/meta/ilst, a phone's camera in udta directly
                "meta" -> { f.seek(b.body); val full = b.body + 4 <= b.end && f.u32() == 0L; walk(f, if (full) b.body + 4 else b.body, b.end, visit) }
            }
        }
    }

    /** What the file carries, or null when it is not an MP4 / MOV with a `moov`. */
    fun read(file: File): Info? = try {
        RandomAccessFile(file, "r").use { f ->
            var creation: Long? = null; var modification: Long? = null; var rotation = 0; var loc = false; var w = 0; var h = 0; var moov = false; var haveMvhd = false; var haveTkhd = false
            walk(f, 0, f.length()) { b ->
                when (b.type) {
                    "moov" -> moov = true
                    "mvhd" -> if (!haveMvhd) { haveMvhd = true; val t = times(f, b); creation = t.first; modification = t.second }
                    "tkhd" -> if (!haveTkhd) {
                        val v = f.apply { seek(b.body) }.read()
                        val timesBytes = if (v == 1) 16 else 8
                        // version(1) flags(3) creation modification track_ID(4) reserved(4) duration(4 or 8) reserved(8) layer(2) alternate(2) volume(2) reserved(2) matrix(36) width(16.16) height(16.16)
                        val durBytes = if (v == 1) 8 else 4
                        val matrixAt = b.body + 4 + timesBytes + 4 + 4 + durBytes + 8 + 2 + 2 + 2 + 2
                        if (matrixAt + 44 <= b.end) {
                            f.seek(matrixAt); val a = f.u32().toInt(); val bb = f.u32().toInt()
                            f.seek(matrixAt + 36); val tw = f.u32(); val th = f.u32()
                            val isVideo = tw > 0 && th > 0   // an audio track's size is 0x0
                            if (isVideo) { haveTkhd = true; w = (tw shr 16).toInt(); h = (th shr 16).toInt(); rotation = rotationOf(a, bb) }
                        }
                    }
                    in PLACE_ATOMS -> loc = true
                }
            }
            if (!moov) null else Info(creation, modification, rotation, loc, w, h)
        }
    } catch (e: Exception) { null }

    private fun rotationOf(a: Int, b: Int): Int = when {
        a == 0 && b == 0x10000 -> 90
        a == -0x10000 && b == 0 -> 180
        a == 0 && b == -0x10000 -> 270
        else -> 0
    }

    private fun times(f: RandomAccessFile, b: Box): Pair<Long?, Long?> {
        f.seek(b.body)
        val v = f.read(); f.skipBytes(3)
        val c = if (v == 1) f.u64() else f.u32()
        val m = if (v == 1) f.u64() else f.u32()
        fun unix(x: Long): Long? = if (x <= EPOCH_DELTA) null else x - EPOCH_DELTA   // 0 is "not set"; anything before 1970 is not a date a phone wrote
        return unix(c) to unix(m)
    }

    /**
     * Writes [unixSeconds] as the creation and modification time of the movie, every track and every media header; null writes 0 (unknown). True when at least the movie header was changed.
     * The file is opened for writing only after it was found to be an MP4.
     */
    fun patchCreation(file: File, unixSeconds: Long?): Boolean {
        val mp4 = if (unixSeconds == null) 0L else unixSeconds + EPOCH_DELTA
        return try {
            RandomAccessFile(file, "rw").use { f ->
                var changed = false
                val heads = ArrayList<Box>()
                walk(f, 0, f.length()) { b -> if (b.type == "mvhd" || b.type == "tkhd" || b.type == "mdhd") heads += b }
                for (b in heads) {
                    f.seek(b.body)
                    val v = f.read()
                    f.seek(b.body + 4)
                    if (v == 1) { f.putU64(mp4); f.putU64(mp4) } else { f.putU32(mp4 and 0xffffffffL); f.putU32(mp4 and 0xffffffffL) }
                    if (b.type == "mvhd") changed = true
                }
                changed
            }
        } catch (e: Exception) { false }
    }

    /** Every `©xyz` location atom becomes a `free` atom of the same size (the file keeps its layout, every offset stays right). Returns how many were turned. */
    fun stripLocation(file: File): Int = try {
        RandomAccessFile(file, "rw").use { f ->
            val hits = ArrayList<Box>()
            walk(f, 0, f.length()) { b -> if (b.type in PLACE_ATOMS) hits += b }
            for (b in hits) { f.seek(b.start + 4); f.write("free".toByteArray(Charsets.ISO_8859_1)) }
            hits.size
        }
    } catch (e: Exception) { 0 }

    /** The unix seconds of a MediaMetadataRetriever date ("20261130T143000.000Z", UTC), or null. Pure, so the controller's use of it is tested. */
    fun parseRetrieverDate(s: String?): Long? {
        val t = s?.trim() ?: return null
        val m = Regex("""^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(?:\.\d+)?Z?$""").find(t) ?: return null
        val (y, mo, d, h, mi, se) = m.destructured
        return try { java.time.LocalDateTime.of(y.toInt(), mo.toInt(), d.toInt(), h.toInt(), mi.toInt(), se.toInt()).toEpochSecond(java.time.ZoneOffset.UTC).takeIf { it > 0 } } catch (e: Exception) { null }
    }
}
