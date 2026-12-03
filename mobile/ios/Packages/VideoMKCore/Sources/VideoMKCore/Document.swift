import Foundation

// R407 / R408: text documents as script or notes, and the long paste that becomes an attached text. Twin of frontend/src/lib/docs.ts (docs/PROMPT_PASTE_ATTACH_R407.md section 3,
// docs/REFERENCE_DOCUMENTS_R404.md). Pure and tested (DocumentTests); the screen only does the effects. Nothing here ever logs a file name or any text.

/// `capabilities.documents`: the text types the server reads as script or notes (a PDF is listed too: its role is decided by the server after reading it).
public struct DocumentCaps: Sendable, Equatable {
    public let formats: [String]
    public let maxMB: Int
    public let maxPages: Int
    public let maxChars: Int
    public init(formats: [String] = ["docx", "txt", "md", "rtf", "pdf"], maxMB: Int = 20, maxPages: Int = 200, maxChars: Int = 300_000) {
        self.formats = formats; self.maxMB = maxMB; self.maxPages = maxPages; self.maxChars = maxChars
    }
    /// Lenient: a malformed block is the same as none; unknown formats are dropped.
    init?(json: Any?) {
        guard let o = json as? [String: Any] else { return nil }
        let known: Set<String> = ["docx", "txt", "md", "rtf", "pdf"]
        let f = ((o["formats"] as? [Any]) ?? []).compactMap { ($0 as? String)?.lowercased() }.filter { known.contains($0) }
        guard !f.isEmpty else { return nil }
        self.init(formats: f, maxMB: Quote.int(o["max_mb"]) ?? 20, maxPages: Quote.int(o["max_pages"]) ?? 200, maxChars: Quote.int(o["max_chars"]) ?? 300_000)
    }
    /// The limits dressed as deck limits (`maxSlides` = pages), the way the web runs a document through the deck journey. A PDF may be as large as a deck.
    public func asDeckCaps(deck: DeckCapabilities?) -> DeckCapabilities {
        DeckCapabilities(maxMB: max(maxMB, deck?.maxMB ?? 0), maxSlides: maxPages, formats: formats)
    }
}

public enum DocMode: String, Sendable, Equatable { case auto, verbatim, brief }

/// The typed `documents` entry of quote, review and Create.
public struct DocRef: Codable, Sendable, Equatable {
    public let id: String
    public let role: String
    public let mode: String
    public init(id: String, role: String = "reference", mode: DocMode) { self.id = id; self.role = role; self.mode = mode.rawValue }
    public var json: [String: Any] { ["id": id, "role": role, "mode": mode] }
}

public enum DocKind: String, Sendable, Equatable { case document, deck }

/// `doc` of a ready document answer.
public struct DocInfo: Sendable, Equatable {
    public let roleSuggested: String        // "deck", "reference" or "ask"
    public let pages: Int, words: Int, chars: Int
    public let hasText: Bool, canDeck: Bool
    public let credits: Int
    public init(roleSuggested: String = "reference", pages: Int = 1, words: Int = 0, chars: Int = 0, hasText: Bool = true, canDeck: Bool = false, credits: Int = 0) {
        self.roleSuggested = roleSuggested; self.pages = pages; self.words = words; self.chars = chars; self.hasText = hasText; self.canDeck = canDeck; self.credits = credits
    }
    init?(json: Any?) {
        guard let o = json as? [String: Any] else { return nil }
        self.init(roleSuggested: (o["role_suggested"] as? String) ?? "reference", pages: max(0, Quote.int(o["pages"]) ?? 1), words: max(0, Quote.int(o["words"]) ?? 0), chars: max(0, Quote.int(o["chars"]) ?? 0),
                  hasText: (o["has_text"] as? Bool) ?? true, canDeck: (o["can_deck"] as? Bool) ?? false, credits: max(0, Quote.int(o["credits"]) ?? 0))
    }
}

/// The quote's reading of the attached document (`documents[]`): the role and mode the server resolved and the pages it prices.
public struct QuoteDocument: Sendable, Equatable {
    public let id: String
    public let role: String
    /// "verbatim" or "brief"; nil when the server did not resolve one.
    public let mode: String?
    public let pages: Int, words: Int, credits: Int
    public init(id: String, role: String = "reference", mode: String? = nil, pages: Int = 0, words: Int = 0, credits: Int = 0) { self.id = id; self.role = role; self.mode = mode; self.pages = pages; self.words = words; self.credits = credits }
    static func parse(_ raw: Any?) -> [QuoteDocument] {
        let list = ((raw as? [Any]) ?? []).compactMap { e -> QuoteDocument? in
            guard let d = e as? [String: Any], let id = d["id"] as? String else { return nil }
            let m = d["mode"] as? String
            return QuoteDocument(id: id, role: (d["role"] as? String) ?? "reference", mode: m == "verbatim" || m == "brief" ? m : nil, pages: max(0, Quote.int(d["pages"]) ?? 0), words: max(0, Quote.int(d["words"]) ?? 0), credits: max(0, Quote.int(d["credits"]) ?? 0))
        }
        return Array(list.prefix(1))
    }
}

public enum DocRules {
    public static let pastedName = "pasted-text.txt"
    static let mimeByFormat = ["docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "txt": "text/plain", "md": "text/markdown", "rtf": "application/rtf", "pdf": "application/pdf"]
    /// Recognised but not readable: the calm "save it as Word or PDF" line.
    static let unsupported: Set<String> = ["doc", "odt", "pages", "wps"]

    public static func ext(_ name: String?) -> String { ((name ?? "") as NSString).pathExtension.lowercased() }

    /// Is this file a document the server can read as script or notes (by extension, or by MIME when the extension is missing)? Only when the server lists documents.
    public static func isDocFile(name: String?, mime: String?, caps: DocumentCaps?) -> Bool {
        guard let caps else { return false }
        let e = ext(name)
        if !e.isEmpty { return caps.formats.contains(e) || unsupported.contains(e) }
        let m = (mime ?? "").lowercased()
        return !m.isEmpty && caps.formats.contains { mimeByFormat[$0] == m }
    }

    /// A PDF (by extension, or the PDF MIME type when there is no extension).
    public static func isPDF(name: String?, mime: String?) -> Bool {
        let e = ext(name)
        return e == "pdf" || (e.isEmpty && (mime ?? "").lowercased() == "application/pdf")
    }

    /// The calm sentence of the document chip for a problem.
    public static func problemMessage(_ p: DeckProblem) -> String {
        switch p {
        case .tooLarge: tr("deck.doc.err.too_large")
        case .noText: tr("deck.doc.err.no_text")
        case .empty: tr("deck.doc.err.empty")
        case .encrypted: tr("deck.doc.err.encrypted")
        case .macro: tr("deck.doc.err.macro")
        case .unsafe: tr("deck.doc.err.unsafe")
        case .corrupt: tr("deck.doc.err.corrupt")
        case .unsupported, .exportFirst, .tooManySlides: tr("deck.doc.err.unsupported")
        default: p.message
        }
    }

    // MARK: paste

    /// Should this paste become an attached file? Only plain text longer than the threshold, and only when the server offers documents.
    public static func shouldConvertPaste(_ pasted: String, threshold: Int, docsOffered: Bool) -> Bool {
        docsOffered && Brief.normalized(pasted).count > threshold
    }

    /// A text change that is one long insertion (a paste): what stays in the box (the person's own words from before) and what was pasted. nil when the change is not a paste over the threshold.
    public static func pasteSplit(old: String, new: String, threshold: Int, docsOffered: Bool) -> (rest: String, pasted: String)? {
        guard docsOffered, new.count > old.count else { return nil }
        let o = Array(old), n = Array(new)
        var pre = 0
        while pre < o.count, pre < n.count, o[pre] == n[pre] { pre += 1 }
        var suf = 0
        while suf < o.count - pre, suf < n.count - pre, o[o.count - 1 - suf] == n[n.count - 1 - suf] { suf += 1 }
        let inserted = String(n[pre..<(n.count - suf)])
        guard shouldConvertPaste(inserted, threshold: threshold, docsOffered: docsOffered) else { return nil }
        return (String(n[0..<pre]) + String(n[(n.count - suf)...]), inserted)
    }

    /// The first part of a text for the chip's preview (whitespace collapsed, cut at a word, at most `n` characters plus an ellipsis).
    public static func preview(_ text: String, _ n: Int = 360) -> String {
        let t = Brief.normalized(text)
        guard t.count > n else { return t }
        let cut = String(t.prefix(n))
        if let sp = cut.lastIndex(of: " "), cut.distance(from: cut.startIndex, to: sp) > Int(Double(n) * 0.6) { return String(cut[..<sp]) + "…" }
        return cut + "…"
    }

    // MARK: the request

    /// The typed `documents` field for quote, review and Create: nothing without a document. `auto` lets the server decide (the person's words, else the story from the text).
    public static func field(id: String?, mode: DocMode) -> [DocRef] { id.map { [DocRef(id: $0, mode: mode)] } ?? [] }
}
