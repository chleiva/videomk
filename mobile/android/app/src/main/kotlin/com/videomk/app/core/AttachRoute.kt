package com.videomk.app.core

/**
 * R371: ONE attach control. A file picked from "Files" is routed by TYPE, exactly like the web (frontend/src/lib/attachRoute.ts): pictures and videos to the media flow,
 * a presentation to the deck flow. Pure functions: the screen only does the effects.
 */
object AttachRoute {
    /** Recognised but not accepted: the deck flow answers them with its calm "export it first" line instead of a silent photo failure. */
    private val legacy = listOf("ppt", "pptm", "pps", "ppsx", "key", "odp", "pot", "potx")

    /** Is this file a presentation? By extension first; the PowerPoint or PDF MIME type only when the name has no extension. Only when the server offers presentations. */
    fun isDeck(name: String?, mime: String?, caps: DeckCaps?, docs: DocCaps? = null): Boolean {
        if (caps == null) return false
        val ext = DeckFormat.extension(name)
        // R408: where the server reads documents a PDF is NOT a presentation until the server has read it (page shape, words, producer): the old rule called every PDF a deck, which asked
        // "A presentation is its own video ..." for a text PDF attached with photos. A .pptx is still always a presentation.
        if (docs != null && (ext == "pdf" || (ext == null && mime?.lowercase() == DeckFormat.Pdf.mime))) return false
        if (ext != null && (ext in caps.formats || ext in legacy)) return true
        if (ext != null) return false
        val fmt = DeckFormat.ofMime(mime) ?: return false
        return fmt.wire in caps.formats
    }

    /** The MIME types of the ONE Files picker: pictures, videos and the presentation types the server lists. */
    fun pickerTypes(caps: DeckCaps?, docs: DocCaps? = null): Array<String> =
        (arrayOf("image/*", "video/*") + (caps?.mimeTypes ?: emptyArray()) + (docs?.mimeTypes ?: emptyList()) + (if (docs?.formats?.contains("md") == true) listOf("text/x-markdown") else emptyList())).distinct().toTypedArray()

    /** R408: [docs] are the documents of the selection (text files, and PDFs the server reads first): the last one is used. */
    class Routed<T>(val media: List<T>, val deck: T?, val extraDecks: Int, val docs: List<T> = emptyList())

    fun <T> route(list: List<T>, caps: DeckCaps?, nameOf: (T) -> String?, mimeOf: (T) -> String?, docCaps: DocCaps? = null): Routed<T> {
        val decks = list.filter { isDeck(nameOf(it), mimeOf(it), caps, docCaps) }
        val texts = (list - decks.toSet()).filter { Docs.isDoc(nameOf(it), mimeOf(it), docCaps) }
        return Routed(list - decks.toSet() - texts.toSet(), decks.lastOrNull(), maxOf(0, decks.size - 1), texts)
    }

    /** What to do with a selection. One answer, never silent. */
    sealed interface Plan<out T> {
        data class Media<T>(val files: List<T>) : Plan<T>                           // no presentation: exactly as before
        data class Deck<T>(val file: T, val replaced: Boolean) : Plan<T>             // a presentation alone (replaces the one already there)
        data class Ask<T>(val file: T, val media: List<T>) : Plan<T>                 // a presentation together with photos or videos: which to use?
        data class BlockedByMedia<T>(val file: T) : Plan<T>                          // a presentation while photos or videos are already attached
        data class DeckBlocksMedia(val n: Int) : Plan<Nothing>                       // photos or videos while a presentation is in place
        /** R408: a document (script or notes): never a question, never blocks photos; the media of the same selection go in as usual. */
        data class Doc<T>(val file: T, val media: List<T>, val replaced: Boolean) : Plan<T>
        /** R408: a document while a presentation is in place (one source of words per video): one calm line, the media still go in. */
        data class DocBlockedByDeck<T>(val media: List<T>) : Plan<T>
    }

    fun <T> plan(list: List<T>, caps: DeckCaps?, attached: Int, deckActive: Boolean, nameOf: (T) -> String?, mimeOf: (T) -> String?, docCaps: DocCaps? = null, docActive: Boolean = false): Plan<T> {
        val r = route(list, caps, nameOf, mimeOf, docCaps)
        val deck = r.deck
        if (deck == null && r.docs.isNotEmpty()) return if (deckActive) Plan.DocBlockedByDeck(r.media) else Plan.Doc(r.docs.last(), r.media, docActive)
        if (deck == null) return if (deckActive && r.media.isNotEmpty()) Plan.DeckBlocksMedia(r.media.size) else Plan.Media(r.media)
        if (r.media.isNotEmpty()) return if (attached > 0 || deckActive) Plan.DeckBlocksMedia(r.media.size) else Plan.Ask(deck, r.media)
        if (attached > 0) return Plan.BlockedByMedia(deck)
        return Plan.Deck(deck, deckActive)
    }
}
