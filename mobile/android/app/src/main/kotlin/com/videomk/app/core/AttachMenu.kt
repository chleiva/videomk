package com.videomk.app.core

/**
 * The menu behind Create's attach button (tracker R191): exactly two items, in plain words, and both bring photos AND videos.
 * "From VideoMK" is the person's VideoMK library (All | Photos | Videos, All first); "From your phone" is the system picker.
 * A presentation is not a third item: it lives in the Options sheet ("Make a video from a presentation").
 */
object AttachMenu {
    enum class Item(val tag: String) { FromVideoMK("photoMenuMedia"), FromPhone("photoMenuLibrary") }

    /** Always these two, in this order (the library is the first, the phone the second). */
    val items: List<Item> = listOf(Item.FromVideoMK, Item.FromPhone)

    /**
     * What the "From your phone" picker offers (R203): photos AND videos together whenever there is room for both, whatever the plan says about video clips. The picker never hides videos
     * (an images-only picker made people ask "where are the videos?"); a video the plan cannot take is answered after the pick with one plain sentence, and the photos still go in.
     */
    enum class PhoneKinds { PhotosAndVideos, PhotosOnly, VideosOnly, Nothing }

    fun phoneKinds(photoRoom: Int, videoRoom: Int): PhoneKinds = when {
        videoRoom > 0 && photoRoom > 0 -> PhoneKinds.PhotosAndVideos
        videoRoom > 0 -> PhoneKinds.VideosOnly
        photoRoom > 0 -> PhoneKinds.PhotosOnly
        else -> PhoneKinds.Nothing
    }

    /** One picker answer split by what each file is: videos go to the clip path (sound question, cut, resumable upload), the rest to the photo path, order kept inside each group. */
    fun <T> split(picked: List<T>, mimeOf: (T) -> String?): Pair<List<T>, List<T>> {
        val videos = picked.filter { mimeOf(it)?.lowercase()?.startsWith("video/") == true }
        return (picked - videos.toSet()) to videos
    }
}

/**
 * The most videos one new video can use: clips from the phone and videos from the VideoMK library TOGETHER. It mirrors the backend's `vidup.MAX_IDS_PER_VIDEO`
 * (backend/lambdas/common/vidup.py, 6); the server refuses more with "'video_assets' must be a list of at most 6 different clip ids", so both pickers stop here, at pick time.
 * The plan's own `clips_per_video` can be lower and still applies on top.
 */
object VideoCap {
    const val MAX = 6

    fun room(videos: Int): Int = maxOf(0, MAX - videos)
    fun counter(videos: Int): String? = if (videos <= 0) null else Txt.s(com.videomk.app.R.string.vcap_counter, videos, MAX)
    fun message(): String = Txt.s(com.videomk.app.R.string.vcap_full, MAX)
}

/**
 * What a refused video says. The server's own text for a validation error ("'video_assets' must be a list of at most 6 different clip ids") is never shown: a known one becomes a plain
 * sentence, an unknown machine-shaped one a general sentence, and both say the request can be edited (a resend of the same request would fail the same way, so it is never offered).
 * Words a person can read (a moderation reason) pass through as they are.
 */
object RejectText {
    data class Plain(val text: String?, val editable: Boolean)

    private val tooManyVideos = Regex("""'?video_assets'?\s+must be a list of at most (\d+)""", RegexOption.IGNORE_CASE)
    private val machineShaped = Regex("""('[a-z_]+'|\b[a-z]+_[a-z_]+\b|\bmust be\b|\binvalid\b.*\b[a-z]+_[a-z_]+\b|^\s*[{\[])""", RegexOption.IGNORE_CASE)

    fun plain(raw: String?): Plain {
        val r = raw?.trim().orEmpty()
        if (r.isEmpty()) return Plain(null, false)
        tooManyVideos.find(r)?.let { return Plain(Txt.s(com.videomk.app.R.string.reject_too_many_videos, it.groupValues[1].toIntOrNull() ?: VideoCap.MAX), true) }
        if (machineShaped.containsMatchIn(r)) return Plain(Txt.s(com.videomk.app.R.string.reject_edit_generic), true)
        return Plain(r, false)
    }
}
