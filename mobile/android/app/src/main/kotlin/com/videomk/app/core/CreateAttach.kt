package com.videomk.app.core

import com.videomk.app.R

/*
 * What Create shows about the attached photos and videos, as plain Kotlin so every rule runs in JVM tests (R245, docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md sections 3.1 to 3.11):
 * one list of items (photos and videos together), the counter row, the one status line and its one trailing action, the estimate line, the example prompts, and the grid sheet's filter, selection and
 * removal. Nothing here knows about "modes": a video is an item like a photo.
 */

enum class ItemKind { Photo, Video }

/** Where an item comes from: it decides what removing it, retrying it and tapping it do. */
enum class ItemOrigin { PhonePhoto, LibraryPhoto, LibraryVideo, PhoneVideo }

/** The state of one item, as strip and grid draw it: nothing for [Ready], a bar for [Sending], a dimmed tile for [Waiting], a red ring and "!" for [Failed]. */
sealed interface ItemState {
    data object Ready : ItemState
    /** Preparing or on its way: [percent] 0..100 (a clip still being cut or checked counts as its share of the way); -1 when the amount is not known (a photo on its way: a small file, no honest percent). */
    data class Sending(val percent: Int) : ItemState
    /** R435: a smaller copy of the video is being made on the phone before it is sent: [percent] is the one progress number of "make the copy, then send it" (the copy is the first share of the way). */
    data class Preparing(val percent: Int) : ItemState
    /** Waiting for its turn (at most two videos or three photos are sent at a time). */
    data object Waiting : ItemState
    /** R249: held by the network rule: [wifi] true = waiting for Wi-Fi (mobile data, a lot still to send), false = waiting for a connection. It goes on by itself. */
    data class Held(val wifi: Boolean) : ItemState
    data class Failed(val canRetry: Boolean) : ItemState
}

/** One attached photo or video, in the order Create keeps them. [id] is stable (it keys the lazy row and the grid). */
data class AttachedItem(
    val id: String, val kind: ItemKind, val origin: ItemOrigin, val state: ItemState = ItemState.Ready,
    /** A video's length in seconds when known (the badge "0:14"). */
    val seconds: Double? = null,
    /** R249: the place in the order attached, one counter across photos, My media items and videos (null: not said). */
    val seq: Long? = null,
) {
    val isVideo: Boolean get() = kind == ItemKind.Video
}

object CreateAttach {
    data class Counts(val photos: Int, val videos: Int) {
        val total: Int get() = photos + videos
    }

    /** R249: the strip and the grid keep the TRUE order of attaching across kinds (a pick of photo, video, photo, video reads in that order); items with no place come last, in arrival order. */
    fun inAttachOrder(items: List<AttachedItem>): List<AttachedItem> =
        items.withIndex().sortedWith(compareBy({ it.value.seq ?: Long.MAX_VALUE }, { it.index })).map { it.value }

    fun counts(items: List<AttachedItem>): Counts = Counts(items.count { !it.isVideo }, items.count { it.isVideo })

    /** "75 photos · 22 videos", "1 photo", "22 videos" (the resource strings `cx_count_*`); null for nothing. */
    fun counterText(c: Counts): String? {
        if (c.total == 0) return null
        val p = if (c.photos > 0) Txt.n(R.plurals.cx_count_photos, c.photos) else null
        val v = if (c.videos > 0) Txt.n(R.plurals.cx_count_videos, c.videos) else null
        return if (p != null && v != null) Txt.s(R.string.cx_count_both, p, v) else (p ?: v)
    }

    /** The counter once the total gets near the cap: "460 of 500", and "500 of 500 · Full" at the cap. From 90% of the cap on (450 of 500), never a number the server did not give. */
    fun capText(total: Int, cap: Int?): String? {
        if (cap == null || cap <= 0 || total < cap * 9 / 10) return null
        return if (total >= cap) Txt.s(R.string.cx_count_full, total, cap) else Txt.s(R.string.cx_count_cap, total, cap)
    }

    /** What the status slot of the counter row says. Never more than one at a time. */
    sealed interface Status {
        data object None : Status
        data class Uploading(val percent: Int) : Status
        /** R249: "Waiting for Wi-Fi" (with the one tap "Use mobile data") and "Waiting for connection" (nothing to tap). */
        data object WaitingWifi : Status
        data object WaitingConnection : Status
        /** [ready] of [total] photos are still being prepared on the phone ("Preparing 12 of 40"). */
        data class Preparing(val done: Int, val total: Int) : Status
        data class Failed(val count: Int) : Status
    }

    /**
     * The one status. In this order: Waiting for Wi-Fi (the one that has a button), what did not upload, Waiting for connection, what is on its way, the photos still being prepared.
     * The percent is the share of the PHONE's photos and videos that are up (so 97 done and 3 on their way read 97%, and it never jumps back).
     */
    fun status(items: List<AttachedItem>, preparingDone: Int = 0, preparingTotal: Int = 0): Status {
        if (items.any { (it.state as? ItemState.Held)?.wifi == true }) return Status.WaitingWifi
        val failed = items.count { it.state is ItemState.Failed }
        if (failed > 0) return Status.Failed(failed)
        if (items.any { it.state is ItemState.Held }) return Status.WaitingConnection
        val going = items.filter { it.state is ItemState.Sending || it.state is ItemState.Preparing || it.state is ItemState.Waiting }
        if (going.isNotEmpty()) {
            val mine = items.count { it.origin == ItemOrigin.PhonePhoto || it.origin == ItemOrigin.PhoneVideo }.coerceAtLeast(going.size)
            val partial = going.sumOf { ((it.state as? ItemState.Sending)?.percent ?: (it.state as? ItemState.Preparing)?.percent)?.coerceAtLeast(0) ?: 0 }
            val pct = ((mine - going.size) * 100 + partial) / mine
            return Status.Uploading(pct.coerceIn(0, 100))
        }
        if (preparingTotal > 0 && preparingDone < preparingTotal) return Status.Preparing(preparingDone, preparingTotal)
        return Status.None
    }

    /** The one action at the end of the counter row. Priority (spec 3.5): Use mobile data, Try again, then Trim (exactly one video attached and it can be trimmed). */
    enum class Trailing { None, UseMobileData, TryAgain, Trim }

    fun trailing(items: List<AttachedItem>, trimmable: (AttachedItem) -> Boolean): Trailing {
        if (items.any { (it.state as? ItemState.Held)?.wifi == true }) return Trailing.UseMobileData
        if (items.any { (it.state as? ItemState.Failed)?.canRetry == true }) return Trailing.TryAgain
        val videos = items.filter { it.isVideo }
        if (videos.size == 1 && trimmable(videos.single())) return Trailing.Trim
        return Trailing.None
    }

    /** Percent of a clip that is on its way: the cut and the check are the first and last tenth, the upload the rest. */
    fun clipPercent(phase: ClipPhase): Int = when (phase) {
        is ClipPhase.Uploading -> 10 + phase.percent * 8 / 10
        is ClipPhase.Analysing -> 92
        is ClipPhase.Ready -> 100
        else -> 0
    }

    /** What TalkBack says for a tile: "Photo 3 of 97", "Video, 0:14, uploading 72 percent", "Video, 0:20, did not upload. Double tap to try again". [selected] adds the grid's selection state. */
    fun describe(item: AttachedItem, index: Int, total: Int, selected: Boolean? = null): String {
        val base = if (item.isVideo) (item.seconds?.let { Txt.s(R.string.cx_tile_video, VideoLabels.duration(it)) } ?: Txt.s(R.string.cx_tile_video_plain)) else Txt.s(R.string.cx_tile_photo, index + 1, total)
        val state = when (val st = item.state) {
            ItemState.Ready -> null
            is ItemState.Sending -> if (st.percent < 0) Txt.s(R.string.cx_tile_uploading_plain) else Txt.s(R.string.cx_tile_uploading, st.percent)
            is ItemState.Preparing -> Txt.s(R.string.cx_tile_preparing, st.percent)
            ItemState.Waiting -> Txt.s(R.string.cx_tile_waiting)
            is ItemState.Held -> Txt.s(if (st.wifi) R.string.cx_tile_wifi else R.string.cx_tile_offline)
            is ItemState.Failed -> Txt.s(if (st.canRetry) R.string.cx_tile_failed else R.string.cx_tile_failed_remove)
        }
        val text = listOfNotNull(base, state).joinToString(", ")
        return when (selected) { null -> text; true -> Txt.s(R.string.cx_grid_tile_selected, text); false -> Txt.s(R.string.cx_grid_tile_unselected, text) }
    }

    // ---- the estimate line (docs/CREATE_EXPERIENCE_DESIGN section 3.9)

    /** What the estimate line says: a whole number of minutes, or hours with minutes. Null under 3 minutes (nothing is shown). */
    sealed interface Estimate {
        data class Minutes(val minutes: Int) : Estimate
        data class Hours(val hours: Int, val minutes: Int) : Estimate
    }

    /**
     * From the server's `eta.max_s` (never the optimistic end), one value, never a range: 3 to 10 min whole minutes rounded up, 10 to 60 min the next 5, an hour and more the next 15 minutes
     * ("1 h 15 min", "2 h"). Under 3 minutes: null. The server does not send an estimate yet, so the line is hidden until it does (the field is read from the quote when it exists).
     */
    fun estimate(maxSeconds: Double?): Estimate? {
        val s = maxSeconds?.takeIf { it.isFinite() && it >= 180.0 } ?: return null
        val min = s / 60.0
        val rounded = when {
            min <= 10.0 -> Math.ceil(min - 1e-9).toInt()
            min < 60.0 -> (Math.ceil(min / 5.0 - 1e-9) * 5).toInt()
            else -> (Math.ceil(min / 15.0 - 1e-9) * 15).toInt()
        }
        return if (rounded < 60) Estimate.Minutes(rounded) else Estimate.Hours(rounded / 60, rounded % 60)
    }

    fun estimateValue(e: Estimate): String = when (e) {
        is Estimate.Minutes -> Txt.s(R.string.cx_eta_min, e.minutes)
        is Estimate.Hours -> if (e.minutes == 0) Txt.s(R.string.cx_eta_h, e.hours) else Txt.s(R.string.cx_eta_h_min, e.hours, e.minutes)
    }

    /** "Takes about 12 min. You can leave the app." */
    fun estimateLine(maxSeconds: Double?): String? = estimate(maxSeconds)?.let { Txt.s(R.string.cx_eta, estimateValue(it)) }

    // ---- the example prompts

    /** Up to three prompts that type themselves into the field; only while media is attached and the field is empty (Create is the same screen otherwise). */
    fun showMediaExamples(mediaAttached: Boolean, textEmpty: Boolean, typing: Boolean, listening: Boolean, locked: Boolean): Boolean =
        mediaAttached && textEmpty && !typing && !listening && !locked

    val EXAMPLES: List<Int> = listOf(R.string.cx_ex_1, R.string.cx_ex_2, R.string.cx_ex_3)

    // ---- more than the system picker returns

    /** What one pick did: [added] items went in, [leftOut] did not fit in the room left. */
    data class Pick(val added: Int, val leftOut: Int)

    /**
     * The words for a pick: the cap message when some did not fit ("Added 120. 500 is the most in one video."; with a lower plan number, "Your Free plan allows 30 in one video."), a gentle
     * "add more any time" when the system's own per-pick maximum was reached with room left; else null. Never the system's number as if it were a cap.
     */
    fun pickNote(picked: Int, room: Int, platformMax: Int, cap: Int, planName: String? = null): String? {
        val added = minOf(picked, maxOf(room, 0))
        if (picked > room) return if (planName != null) Txt.s(R.string.cx_cap_plan, planName, cap) else Txt.s(R.string.cx_cap_added, added, cap)
        if (platformMax in 1..picked && room - added > 0) return Txt.s(R.string.cx_added_more, added)
        return null
    }

    // ---- the grid sheet

    enum class GridFilter { All, Photos, Videos }

    fun filter(items: List<AttachedItem>, f: GridFilter): List<AttachedItem> = when (f) {
        GridFilter.All -> items
        GridFilter.Photos -> items.filter { !it.isVideo }
        GridFilter.Videos -> items.filter { it.isVideo }
    }

    fun filterCount(items: List<AttachedItem>, f: GridFilter): Int = filter(items, f).size

    /** Grid columns: four, three at large text. */
    fun gridColumns(fontScale: Float): Int = if (fontScale >= 1.5f) 3 else 4
}

/**
 * The multi-select of the grid sheet. It starts with "Select" or a touch-and-hold, a tap toggles, "Select all N" selects what the current filter shows, "Done" ends it. Pure (no Compose): the sheet
 * reads [selected] and [active].
 */
class GridSelection {
    private val ids = LinkedHashSet<String>()
    var active: Boolean = false
        private set
    val selected: Set<String> get() = ids
    val count: Int get() = ids.size

    fun begin() { active = true }
    fun toggle(id: String) { active = true; if (!ids.add(id)) ids.remove(id) }
    /** "Select all N": every item the filter shows (replaces what was chosen from another filter). */
    fun selectAll(visible: Collection<String>) { active = true; ids.clear(); ids.addAll(visible) }
    fun allSelected(visible: Collection<String>): Boolean = visible.isNotEmpty() && ids.containsAll(visible)
    fun done() { ids.clear(); active = false }
    /** Keeps only items that are still attached (after a removal or an Undo). */
    fun prune(alive: Collection<String>) { ids.retainAll(alive.toSet()) }
}

/** Inserts [removed] (index to item, ascending) back into [list] at their old places (clamped), for Undo. */
fun <T> reinsert(list: List<T>, removed: List<Pair<Int, T>>): List<T> {
    val out = list.toMutableList()
    for ((i, item) in removed.sortedBy { it.first }) out.add(i.coerceIn(0, out.size), item)
    return out
}
