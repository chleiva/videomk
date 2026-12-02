import Foundation

/// R371: ONE attach control. A file picked from "Files" is routed by TYPE, exactly like the web (frontend/src/lib/attachRoute.ts) and Android (core/AttachRoute.kt):
/// pictures and videos to the media intake, a presentation to the deck flow. Pure functions: the screen only does the effects.
public enum AttachRoute {
    /// Recognised but not accepted: the deck flow answers them with its calm "export it first" line instead of a silent photo failure.
    static let legacy: Set<String> = ["ppt", "pptm", "pps", "ppsx", "key", "odp", "pot", "potx"]
    static let mimeByFormat = ["pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "pdf": "application/pdf"]

    /// Is this file a presentation? By extension first; the PowerPoint or PDF MIME type only when the name has no extension. Only when the server offers presentations.
    public static func isDeck(name: String?, mime: String?, caps: DeckCapabilities?) -> Bool {
        guard let caps else { return false }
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
    }

    public static func route<T>(_ list: [T], caps: DeckCapabilities?, name: (T) -> String?, mime: (T) -> String?) -> Routed<T> {
        var media: [T] = [], decks: [T] = []
        for f in list { if isDeck(name: name(f), mime: mime(f), caps: caps) { decks.append(f) } else { media.append(f) } }
        return Routed(media: media, deck: decks.last, extraDecks: max(0, decks.count - 1))
    }

    /// What to do with a selection. One answer, never silent.
    public enum Plan<T> {
        case media([T])                            // no presentation: exactly as before
        case deck(T, replaced: Bool)               // a presentation alone (replaces the one already there)
        case ask(T, media: [T])                    // a presentation together with photos or videos: which to use?
        case blockedByMedia(T)                     // a presentation while photos or videos are already attached
        case deckBlocksMedia(Int)                  // photos or videos while a presentation is in place
    }

    public static func plan<T>(_ list: [T], caps: DeckCapabilities?, attached: Int, deckActive: Bool, name: (T) -> String?, mime: (T) -> String?) -> Plan<T> {
        let r = route(list, caps: caps, name: name, mime: mime)
        guard let deck = r.deck else { return deckActive && !r.media.isEmpty ? .deckBlocksMedia(r.media.count) : .media(r.media) }
        if !r.media.isEmpty { return attached > 0 || deckActive ? .deckBlocksMedia(r.media.count) : .ask(deck, media: r.media) }
        if attached > 0 { return .blockedByMedia(deck) }
        return .deck(deck, replaced: deckActive)
    }
}
