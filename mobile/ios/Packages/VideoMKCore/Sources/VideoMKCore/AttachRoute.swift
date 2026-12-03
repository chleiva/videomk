import Foundation

/// R371: ONE attach control. A file picked from "Files" is routed by TYPE, exactly like the web (frontend/src/lib/attachRoute.ts) and Android (core/AttachRoute.kt):
/// pictures and videos to the media intake, a presentation to the deck flow. Pure functions: the screen only does the effects.
public enum AttachRoute {
    /// Recognised but not accepted: the deck flow answers them with its calm "export it first" line instead of a silent photo failure.
    static let legacy: Set<String> = ["ppt", "pptm", "pps", "ppsx", "key", "odp", "pot", "potx"]
    static let mimeByFormat = ["pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pdf": "application/pdf"]

    /// Is this file a presentation? By extension first; the PowerPoint or PDF MIME type only when the name has no extension. Only when the server offers presentations.
    public static func isDeck(name: String?, mime: String?, caps: DeckCapabilities?, docs: DocumentCaps? = nil) -> Bool {
        guard let caps else { return false }
        // R408: where the server reads documents, a PDF is NOT a presentation until the server has read it (page shape, words, producer): the old rule called every PDF a deck, which asked
        // "A presentation is its own video ... which should we use?" for a text PDF attached with photos. A .pptx is still always a presentation.
        if docs != nil, DocRules.isPDF(name: name, mime: mime) { return false }
        let ext = ((name ?? "") as NSString).pathExtension.lowercased()
        if !ext.isEmpty { return caps.formats.contains(ext) || legacy.contains(ext) }
        let m = (mime ?? "").lowercased()
        return !m.isEmpty && caps.formats.contains { mimeByFormat[$0] == m }
    }

    public struct Routed<T> {
        public let media: [T]
        /// The presentation to use: the last one when several came (it replaces the earlier ones).
        public let deck: T?
        /// More than one presentation came in this selection.
        public let extraDecks: Int
        /// R408: documents (text files, and PDFs the server reads first): the last one is used.
        public let docs: [T]
    }

    public static func route<T>(_ list: [T], caps: DeckCapabilities?, docs: DocumentCaps? = nil, name: (T) -> String?, mime: (T) -> String?) -> Routed<T> {
        var media: [T] = [], decks: [T] = [], texts: [T] = []
        for f in list {
            if isDeck(name: name(f), mime: mime(f), caps: caps, docs: docs) { decks.append(f) }
            else if DocRules.isDocFile(name: name(f), mime: mime(f), caps: docs) { texts.append(f) }
            else { media.append(f) }
        }
        return Routed(media: media, deck: decks.last, extraDecks: max(0, decks.count - 1), docs: texts)
    }

    /// What to do with a selection. One answer, never silent.
    public enum Plan<T> {
        case media([T])                            // no presentation: exactly as before
        case deck(T, replaced: Bool)               // a presentation alone (replaces the one already there)
        case ask(T, media: [T])                    // a presentation together with photos or videos: which to use?
        case blockedByMedia(T)                     // a presentation while photos or videos are already attached
        case deckBlocksMedia(Int)                  // photos or videos while a presentation is in place
        case doc(T, media: [T], replaced: Bool)    // R408: a document (script or notes): never a question, never blocks photos; the media of the same selection go in as usual
        case docBlockedByDeck(media: [T])          // R408: a document while a presentation is in place: one calm line, the media still go in
    }

    public static func plan<T>(_ list: [T], caps: DeckCapabilities?, docs: DocumentCaps? = nil, attached: Int, deckActive: Bool, docActive: Bool = false, name: (T) -> String?, mime: (T) -> String?) -> Plan<T> {
        let r = route(list, caps: caps, docs: docs, name: name, mime: mime)
        if r.deck == nil, let doc = r.docs.last { return deckActive ? .docBlockedByDeck(media: r.media) : .doc(doc, media: r.media, replaced: docActive) }
        guard let deck = r.deck else { return deckActive && !r.media.isEmpty ? .deckBlocksMedia(r.media.count) : .media(r.media) }
        if !r.media.isEmpty { return attached > 0 || deckActive ? .deckBlocksMedia(r.media.count) : .ask(deck, media: r.media) }
        if attached > 0 { return .blockedByMedia(deck) }
        return .deck(deck, replaced: deckActive)
    }
}
