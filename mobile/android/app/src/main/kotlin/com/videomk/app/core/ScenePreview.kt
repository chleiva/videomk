package com.videomk.app.core

import kotlinx.serialization.json.JsonObject

/**
 * R260: the small picture of a scene in the editor's list and the larger one in its enlarged view (GET .../plan, `beats[].poster`, made by the server from the published video, see
 * docs/EDIT_SCENE_PREVIEWS_2026-11-30.md). [small] is about 480 px on the long side, [large] about 1080; both are short-lived signed https links. [startS] and [endS] say where the scene sits in the
 * published video (the revision named by the answer's `posters.rev`), so the enlarged view can play just that range of it.
 */
data class ScenePoster(
    val small: String, val large: String,
    val startS: Double? = null, val endS: Double? = null,
    val width: Int? = null, val height: Int? = null,
) {
    /** Width over height of the picture (16:9 when the server did not say). */
    val aspect: Float get() = if ((width ?: 0) > 0 && (height ?: 0) > 0) width!!.toFloat() / height!! else 16f / 9f

    companion object {
        /** Lenient: a poster is only kept with both https links; anything else (missing, null, a different scheme) is "no poster" and the scene shows its kind icon. */
        fun fromJson(o: JsonObject?): ScenePoster? {
            o ?: return null
            val small = o.str("small")?.takeIf { it.startsWith("https://") } ?: return null
            val large = o.str("large")?.takeIf { it.startsWith("https://") } ?: return null
            return ScenePoster(small, large, o.num("t0"), o.num("t1"), o.int("w")?.takeIf { it > 0 }, o.int("h")?.takeIf { it > 0 })
        }
    }
}

/** Just a scene of the published video: the link to it and the range to play, in milliseconds. */
data class ScenePlayback(val url: String, val startMs: Long, val endMs: Long)

/** The rules of the enlarged scene view that need no screen: who is next, where the picture is cached, whether the scene can be played. */
object ScenePreviews {
    /** The shortest range worth a play button. */
    const val MIN_PLAY_MS = 500L

    /** (position starting at 1, how many scenes) of [id], or null when it is not in the list. */
    fun position(beats: List<EditorBeat>, id: String): Pair<Int, Int>? {
        val i = beats.indexOfFirst { it.id == id }
        return if (i < 0) null else (i + 1) to beats.size
    }

    /** The id of the scene [delta] places away, or null at the ends of the list (the arrow is then disabled, it never wraps). */
    fun neighbour(beats: List<EditorBeat>, id: String, delta: Int): String? {
        val i = beats.indexOfFirst { it.id == id }
        if (i < 0) return null
        return beats.getOrNull(i + delta)?.id
    }

    /**
     * What the image cache stores a picture under. The links are signed and change on every answer (and every hour), the file behind them does not: the server names a picture by its scene and what
     * it shows, so the part of the link before the `?` is a stable key and a scroll, a reload or a second visit never loads the same picture twice.
     */
    fun cacheKey(prefix: String, url: String): String = prefix + ":" + url.substringBefore('?').substringAfter("://").substringAfter('/')

    /** The range of the published video to play for [beat], or null when it cannot be (no https link to the video, the pictures come from another revision of it, no range, or one too short). */
    fun playback(beat: EditorBeat, finalUrl: String?, finalRev: Int?, postersRev: Int?, allowFile: Boolean = false): ScenePlayback? {
        val p = beat.poster ?: return null
        val url = finalUrl?.takeIf { it.startsWith("https://") || (allowFile && it.startsWith("file://")) } ?: return null
        if (finalRev == null || postersRev != finalRev) return null
        val s = p.startS ?: return null
        val e = p.endS ?: return null
        val start = Math.round(s * 1000.0)
        val end = Math.round(e * 1000.0)
        return if (s >= 0.0 && end - start >= MIN_PLAY_MS) ScenePlayback(url, start, end) else null
    }

    /** Puts the posters of [fresh] on the scenes of [current] with the same id and changes nothing else (a person's unsent edits stay). A scene that [fresh] has no poster for keeps the one it has. */
    fun mergePosters(current: List<EditorBeat>, fresh: List<EditorBeat>): List<EditorBeat> {
        val byId = fresh.associateBy { it.id }
        return current.map { b -> byId[b.id]?.poster?.let { b.copy(poster = it) } ?: b }
    }

    /** How often and how soon the editor asks again for the pictures the server is still making (older videos, a few per request). */
    const val MAX_REFETCH = 8
    const val REFETCH_MILLIS = 1500L
}
