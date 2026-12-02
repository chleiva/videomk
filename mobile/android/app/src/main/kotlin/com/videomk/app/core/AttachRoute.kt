package com.videomk.app.core

/**
 * R371: ONE attach control. A file picked from "Files" is routed by TYPE, exactly like the web (frontend/src/lib/attachRoute.ts): pictures and videos to the media flow,
 * a presentation to the deck flow. Pure functions: the screen only does the effects.
 */
object AttachRoute {
    /** Recognised but not accepted: the deck flow answers them with its calm "export it first" line instead of a silent photo failure. */
    private val legacy = listOf("ppt", "pptm", "pps", "ppsx", "key", "odp", "pot", "potx")

    /** Is this file a presentation? By extension first; the PowerPoint or PDF MIME type only when the name has no extension. Only when the server offers presentations. */
    fun isDeck(name: String?, mime: String?, caps: DeckCaps?): Boolean {
        if (caps == null) return false
        val ext = DeckFormat.extension(name)
        if (ext != null && (ext in caps.formats || ext in legacy)) return true
        if (ext != null) return false
        val fmt = DeckFormat.ofMime(mime) ?: return false
        return fmt.wire in caps.formats
    }

    /** The MIME types of the ONE Files picker: pictures, videos and the presentation types the server lists. */
    fun pickerTypes(caps: DeckCaps?): Array<String> = arrayOf("image/*", "video/*") + (caps?.mimeTypes ?: emptyArray())

    class Routed<T>(val media: List<T>, val deck: T?, val extraDecks: Int)

    fun <T> route(list: List<T>, caps: DeckCaps?, nameOf: (T) -> String?, mimeOf: (T) -> String?): Routed<T> {
        val decks = list.filter { isDeck(nameOf(it), mimeOf(it), caps) }
        return Routed(list - decks.toSet(), decks.lastOrNull(), maxOf(0, decks.size - 1))
    }

    /** What to do with a selection. One answer, never silent. */
    sealed interface Plan<out T> {
        data class Media<T>(val files: List<T>) : Plan<T>                           // no presentation: exactly as before
        data class Deck<T>(val file: T, val replaced: Boolean) : Plan<T>             // a presentation alone (replaces the one already there)
        data class Ask<T>(val file: T, val media: List<T>) : Plan<T>                 // a presentation together with photos or videos: which to use?
        data class BlockedByMedia<T>(val file: T) : Plan<T>                          // a presentation while photos or videos are already attached
        data class DeckBlocksMedia(val n: Int) : Plan<Nothing>                       // photos or videos while a presentation is in place
    }

    fun <T> plan(list: List<T>, caps: DeckCaps?, attached: Int, deckActive: Boolean, nameOf: (T) -> String?, mimeOf: (T) -> String?): Plan<T> {
        val r = route(list, caps, nameOf, mimeOf)
        val deck = r.deck
        if (deck == null) return if (deckActive && r.media.isNotEmpty()) Plan.DeckBlocksMedia(r.media.size) else Plan.Media(r.media)
        if (r.media.isNotEmpty()) return if (attached > 0 || deckActive) Plan.DeckBlocksMedia(r.media.size) else Plan.Ask(deck, r.media)
        if (attached > 0) return Plan.BlockedByMedia(deck)
        return Plan.Deck(deck, deckActive)
    }
}
