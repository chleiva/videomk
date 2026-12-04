package com.videomk.app.core

/**
 * The menu behind Create's attach button (tracker R191, R245): exactly two items, in plain words, and both bring photos AND videos.
 * "From your phone" is the system picker; "From VideoMK library" is the person's VideoMK library (All | Photos | Videos, All first).
 * R371: a third row, "Files (photos, videos, presentations)", opens the ONE document picker where a presentation can be chosen with photos and videos; it is shown only where the server offers presentations.
 * There is no separate "Presentation to video" row anywhere (Options and the video settings sheet no longer have one).
 * R511 (owner, 4 Dec 2026: "From your phone" and "Files" both read as "my phone"): the rows are named by WHAT they bring, not where it lives: "Photos and videos" (the photo picker),
 * "Documents" with the kinds the server reads under it ("PowerPoint, PDF, Word, text"), and "My VideoMK media". Same words on iPhone and web (docs/ATTACH_MENU_R511.md).
 */
object AttachMenu {
    enum class Item(val tag: String) { FromVideoMK("photoMenuMedia"), FromPhone("photoMenuLibrary"), Files("photoMenuFiles") }

    /** Always these two, in this order: the phone first (the common choice), then the VideoMK library (spec 3.3). */
    val items: List<Item> = listOf(Item.FromPhone, Item.FromVideoMK)

    /** R371: the phone, then Files (only when presentations are on offer), then the VideoMK library. */
    fun items(filesOffered: Boolean): List<Item> = if (filesOffered) listOf(Item.FromPhone, Item.Files, Item.FromVideoMK) else items

    /** R511: the line under "Documents": the kinds this server reads (presentations from `caps.deck`, texts from `caps.documents`). Null when neither is offered (the row is hidden then). */
    fun docsHint(deckOffered: Boolean, docsOffered: Boolean): Int? = when {
        deckOffered && docsOffered -> com.videomk.app.R.string.cx_menu_docs_all
        deckOffered -> com.videomk.app.R.string.cx_menu_docs_slides
        docsOffered -> com.videomk.app.R.string.cx_menu_docs_text
        else -> null
    }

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

/** The most photos and videos one new video can use, TOGETHER: the server's number for the account ([PhotoLimits.MAX_PHOTOS], 500 at most). There is no separate cap on videos. */
object VideoCap {
    /** R230 (owner, 29 Nov): photos and videos share ONE total per video, the account's number from the server ([PhotoLimits.MAX_PHOTOS]); there is no separate cap on videos (it was 6). */
    val MAX: Int get() = PhotoLimits.MAX_PHOTOS

    /** How many more photos or videos fit when [attached] (photos and videos together) are already in the video. */
    fun room(attached: Int): Int = maxOf(0, MAX - attached)
    /** "Full: 500 of 500": what the video says when the total is reached (the counter row and the attach menu say the same). */
    fun message(): String = Txt.s(com.videomk.app.R.string.cx_menu_full, MAX, MAX)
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
