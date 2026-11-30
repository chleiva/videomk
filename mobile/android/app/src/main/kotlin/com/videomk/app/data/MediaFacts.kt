package com.videomk.app.data

import android.content.ContentResolver
import android.net.Uri
import android.provider.MediaStore
import android.provider.OpenableColumns

/**
 * What the phone says about a picked file without reading it: its display name, its size and (when the provider has MediaStore columns) the gallery's date taken in milliseconds since 1970 (an instant).
 * The system photo picker hands out MediaStore uris (authority `media`) and answers `date_taken` for EVERY item; for a file that has no real date taken (no EXIF, no container date) it answers the
 * file's MODIFIED time instead, which is never a capture time (checked on the emulator: 3 generated files with no date came back with their modified time). It also hides the real file name
 * (a number) and answers NO `date_modified`, and the open file's own modified time says "now": so its date cannot be told from the fallback and is NOT used (the picker's photos give their EXIF date,
 * its videos their container date). A provider that says `date_modified` (a direct MediaStore uri) is checked: a date equal to the modified time (to the second) is the fallback and is dropped, any other is kept. The document picker ("Choose many at once") and file providers have no date taken at all. One cheap query, never a read of the file; any problem means "not
 * said". The name is only ever used for its date and for the file's type; it is never logged or stored.
 */
class PickedFacts(val name: String?, val size: Long?, val dateTakenMs: Long?)

object MediaFacts {
    private const val DATE_MODIFIED = MediaStore.MediaColumns.DATE_MODIFIED

    fun query(resolver: ContentResolver, uri: Uri): PickedFacts {
        // the date columns are asked with the name and size; a provider that refuses a column it does not know is asked again for the two it always has
        val f = read(resolver, uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE, MediaStore.Images.ImageColumns.DATE_TAKEN, DATE_MODIFIED), withDate = true)
            ?: read(resolver, uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), withDate = false) ?: PickedFacts(null, null, null)
        com.videomk.app.DebugHooks.note("facts", "authority=${uri.authority} name=${f.name != null} size=${f.size != null} date_taken=${f.dateTakenMs != null} name_shape=${f.name?.map { ch -> if (ch.isDigit()) '#' else if (ch.isLetter()) 'a' else ch }?.joinToString("")}")   // debug builds only; presence, never a value
        return f
    }

    /** The date taken the provider says, unless it is the file's modified time in disguise (see above). Pure, tested. */
    fun trustedDateTaken(takenMs: Long?, modifiedSec: Long?): Long? {
        if (takenMs == null || takenMs <= 0 || modifiedSec == null || modifiedSec <= 0) return null
        return if (takenMs / 1000 == modifiedSec) null else takenMs
    }

    private fun read(resolver: ContentResolver, uri: Uri, projection: Array<String>, withDate: Boolean): PickedFacts? = try {
        resolver.query(uri, projection, null, null, null)?.use { c ->
            if (!c.moveToFirst()) return@use PickedFacts(null, null, null)
            fun str(col: String) = c.getColumnIndex(col).takeIf { it >= 0 && !c.isNull(it) }?.let { c.getString(it) }
            fun num(col: String) = c.getColumnIndex(col).takeIf { it >= 0 && !c.isNull(it) }?.let { runCatching { c.getLong(it) }.getOrNull() }
            val rawTaken = if (withDate) num(MediaStore.Images.ImageColumns.DATE_TAKEN) else null
            val size = num(OpenableColumns.SIZE)
            val taken = if (withDate) trustedDateTaken(rawTaken, num(DATE_MODIFIED)) else null
            if (withDate) com.videomk.app.DebugHooks.note("facts-raw", "raw_taken=${rawTaken != null} modified_column=${num(DATE_MODIFIED) != null} kept=${taken != null}")
            PickedFacts(str(OpenableColumns.DISPLAY_NAME), size, taken)
        }
    } catch (e: Exception) { null }
}
