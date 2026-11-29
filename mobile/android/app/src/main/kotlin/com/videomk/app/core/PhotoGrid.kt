package com.videomk.app.core

import com.videomk.app.R

/**
 * R228 (owner bug, 29 Nov: 84 photos attached, "I cannot reach all the photos, I can only remove those that are visible"). ROOT CAUSE: Create's photo strip drew only the first 12 attached
 * items (`take(12)` on the phone photos and on the My media photos, in ui/CreateScreen.kt `PhotoStrip`), so photo 13 onwards existed in the request but had no tile to remove. The strip now
 * draws every attachment (it is a lazy row, so 100 tiles cost no more than the screenful), and the counter opens a grid of ALL of them. This is the model logic of both, free of Compose.
 */
object PhotoGrid {
    /** Tiles the strip draws for [phone] photos, [library] photos and [clips]: ALL of them (the strip never drops an attachment). */
    fun stripCount(phone: Int, library: Int, clips: Int): Int = phone + library + clips

    /** The ids the strip draws, phone photos first, then the My media ones; an id seen twice is drawn once. */
    fun stripIds(phone: List<String>, library: List<String>): List<String> = (phone + library).distinct()

    /** The cap to show next to the counter: what the server says (the plan's photo cap, else its general one), or null while it has not said. Never a number of the app's own. */
    fun cap(caps: Capabilities): Int? = if (caps.fromServer) caps.planMaxPhotos ?: caps.maxPhotos else null

    /** "84 photos" until the cap is known, "84 of 60" after. */
    fun counter(total: Int, cap: Int?): String = if (cap == null) Txt.n(R.plurals.create_photos_count, total) else Txt.s(R.string.photos_grid_counter, total, cap)

    fun removeAt(ids: List<String>, index: Int): List<String> = if (index !in ids.indices) ids else ids.filterIndexed { i, _ -> i != index }
    fun removeSelected(ids: List<String>, selected: Set<String>): List<String> = ids.filter { it !in selected }
    fun removeAll(@Suppress("UNUSED_PARAMETER") ids: List<String>): List<String> = emptyList()

    /** TalkBack's name of the remove button of tile [index] (0-based) of [total]: "Remove photo 12 of 84". */
    fun removeLabel(index: Int, total: Int): String = Txt.s(R.string.photos_grid_remove_a11y, index + 1, total)
}

/** The multi-select of the grid: a touch-and-hold starts it, a tap toggles, the ids that are gone are dropped. */
class PhotoGridSelection {
    private val ids = LinkedHashSet<String>()
    val selected: Set<String> get() = ids
    val count: Int get() = ids.size
    val active: Boolean get() = ids.isNotEmpty()
    fun toggle(id: String) { if (!ids.add(id)) ids.remove(id) }
    fun clear() = ids.clear()
    /** Keeps only ids that are still attached (after a removal). */
    fun prune(alive: Collection<String>) { ids.retainAll(alive.toSet()) }
}
