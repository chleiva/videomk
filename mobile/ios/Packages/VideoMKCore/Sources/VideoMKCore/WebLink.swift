import Foundation

// R475 (docs/WEB_ADDRESS_INPUT.md section 10): a pasted link becomes the source text of the video. The iPhone twin of the web's `lib/webLink.ts`: pure rules first (tested in WebLinkTests),
// then the one call. The SERVER reads the page (never the phone); the answer is the chip's facts (title, site, words, the pages' cost) or one plain reason. Nothing about a link is logged.

public struct LinkSource: Sendable, Equatable { public let url: String, title: String, site: String, published: String, lang: String
    public init(url: String, title: String, site: String, published: String = "", lang: String = "") { self.url = url; self.title = title; self.site = site; self.published = published; self.lang = lang } }
public struct LinkReady: Sendable, Equatable {
    public let id: String
    public let source: LinkSource
    public let pages: Int, words: Int, credits: Int
    public init(id: String, source: LinkSource, pages: Int, words: Int, credits: Int) { self.id = id; self.source = source; self.pages = pages; self.words = words; self.credits = credits }
}

/// The link chip's state. `reading` shows the site while the server reads; `failed` keeps the code (the sentence and whether "Try again" makes sense come from it).
public enum LinkState: Sendable, Equatable {
    case idle
    case reading(url: String, site: String)
    case ready(LinkReady)
    case failed(url: String, site: String, code: String)
    public var ready: LinkReady? { if case .ready(let r) = self { r } else { nil } }
    public var isActive: Bool { self != .idle }
    public var isReading: Bool { if case .reading = self { true } else { false } }
}

public enum WebLink {
    public static let maxURL = 2000

    /// The pasted text when it is exactly ONE web address and nothing else, else nil. A sentence that contains a link stays a sentence.
    public static func soleURL(_ pasted: String) -> String? {
        let t = pasted.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty, t.count <= maxURL, !t.contains(where: { $0.isWhitespace }), t.lowercased().hasPrefix("http://") || t.lowercased().hasPrefix("https://"),
              let c = URLComponents(string: t), let scheme = c.scheme?.lowercased(), scheme == "https" || scheme == "http", c.user == nil, c.password == nil, c.port == nil,
              let host = c.host?.lowercased(), !host.isEmpty else { return nil }
        // a name with a dot, not an IP address in any spelling, not a local name: the server checks again and for real; this only avoids a pointless round trip
        if !host.contains(".") || host.hasPrefix("[") || host.allSatisfy({ "0123456789.x".contains($0) }) || host == "localhost" { return nil }
        let numeric = host.split(separator: ".").allSatisfy { part in part.allSatisfy(\.isNumber) || (part.hasPrefix("0x") && part.dropFirst(2).allSatisfy(\.isHexDigit)) }
        if numeric { return nil }
        for local in ["local", "localhost", "internal", "lan", "home", "corp", "test", "invalid", "example"] where host.hasSuffix("." + local) { return nil }
        return t
    }

    /// A change of the text box that inserted exactly one web address on its own (a paste): the box without it and the address. Typing never qualifies (one character at a time).
    public static func pastedLink(old: String, new: String) -> (rest: String, url: String)? {
        guard new.count >= old.count + 8 else { return nil }
        let o = Array(old), n = Array(new)
        var pre = 0
        while pre < o.count, pre < n.count, o[pre] == n[pre] { pre += 1 }
        var suf = 0
        while suf < o.count - pre, suf < n.count - pre, o[o.count - 1 - suf] == n[n.count - 1 - suf] { suf += 1 }
        let inserted = String(n[pre..<(n.count - suf)])
        guard let url = soleURL(inserted) else { return nil }
        let rest = (String(n[0..<pre]) + String(n[(n.count - suf)...]))
        return (rest.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "" : rest, url)
    }

    /// The site of an address for the chip while the page is read ("example.com"); "" when it cannot be told.
    public static func host(_ url: String) -> String {
        guard let h = URLComponents(string: url)?.host?.lowercased() else { return "" }
        return h.hasPrefix("www.") ? String(h.dropFirst(4)) : h
    }

    private static func clean(_ v: Any?, _ n: Int) -> String {
        guard let s = v as? String else { return "" }
        let mapped = String(String.UnicodeScalarView(s.unicodeScalars.map { u in u.value < 0x20 || u.value == 0x7f || u == "<" || u == ">" ? " " : u }))
        return String(mapped.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ").prefix(n))
    }

    public static func parseSource(_ raw: Any?) -> LinkSource? {
        guard let b = raw as? [String: Any], let url = b["url"] as? String, url.hasPrefix("http://") || url.hasPrefix("https://") else { return nil }
        let site = clean(b["site"], 80)
        let pub = (b["published"] as? String).flatMap { $0.range(of: #"^\d{4}-\d{2}-\d{2}$"#, options: .regularExpression) != nil ? $0 : nil } ?? ""
        return LinkSource(url: String(url.prefix(maxURL)), title: clean(b["title"], 200), site: site.isEmpty ? host(url) : site, published: pub, lang: clean(b["lang"], 3))
    }

    /// The body of `POST decks {format: "web"}` to the chip's facts; nil for anything unexpected.
    public static func parseAnswer(_ raw: Any?) -> LinkReady? {
        guard let d = (raw as? [String: Any])?["deck"] as? [String: Any], let id = d["id"] as? String, id.count == 16, id.allSatisfy(\.isHexDigit), (d["status"] as? String) == "ready",
              let doc = d["doc"] as? [String: Any], let source = parseSource(d["source"]) else { return nil }
        return LinkReady(id: id, source: source, pages: max(1, Quote.int(doc["pages"]) ?? 1), words: max(0, Quote.int(doc["words"]) ?? 0), credits: max(0, Quote.int(doc["credits"]) ?? 0))
    }

    /// The server's code (or the phone's own: `network`, `auth`, `deck_missing`) to the key of its plain sentence.
    public static func problemKey(_ code: String) -> String {
        switch code {
        case "web_bad_address": "deck.link.err.bad_address"
        case "web_not_public": "deck.link.err.not_public"
        case "web_robots": "deck.link.err.robots"
        case "web_blocked": "deck.link.err.blocked"
        case "web_sign_in": "deck.link.err.sign_in"
        case "web_not_found": "deck.link.err.not_found"
        case "web_site_error": "deck.link.err.site_error"
        case "web_timeout": "deck.link.err.timeout"
        case "web_too_large": "deck.link.err.too_large"
        case "web_unsupported": "deck.link.err.unsupported"
        case "web_is_file": "deck.link.err.is_file"
        case "web_thin": "deck.link.err.thin"
        case "web_needs_js": "deck.link.err.needs_js"
        case "web_too_many", "too_many_decks": "deck.link.err.too_many"
        case "web_unavailable", "unavailable": "deck.link.err.unavailable"
        case "deck_missing", "deck_not_ready": "deck.link.err.expired"
        case "auth": "deck.link.err.auth"
        default: "deck.link.err.network"
        }
    }
    /// Is reading the same link again worth offering? (The site may answer next time, or the stored text ran out.)
    public static func canRetry(_ code: String) -> Bool { ["web_site_error", "web_timeout", "deck_missing", "deck_not_ready", "network"].contains(code) || problemKey(code) == "deck.link.err.network" }

    /// What a non-200 answer means, when it carries no code of its own.
    public static func code(status: Int, body: Any?) -> String {
        if let c = (body as? [String: Any])?["code"] as? String, !c.isEmpty { return c }
        switch status { case 401, 403: return "auth"; case 404: return "web_unavailable"; case 429: return "web_too_many"; default: return "network" }
    }

    /// The `documents` entry of a read page (the server knows it is a page by its id): the same slot as an attached text.
    public static func docRef(_ r: LinkReady) -> DocRef { DocRef(id: r.id, role: "reference", mode: .auto) }
}

public enum LinkReadResult: Sendable, Equatable { case ready(LinkReady), failed(code: String) }

public protocol LinkServing: Sendable { func readLink(_ url: String) async -> LinkReadResult }

extension APIClient: LinkServing {
    /// Asks the server to read the page: one call (the server may take up to about 28 s). Nothing is charged for any outcome.
    public func readLink(_ url: String) async -> LinkReadResult {
        guard let body = try? JSONSerialization.data(withJSONObject: ["format": "web", "url": url]) else { return .failed(code: "network") }
        do {
            let (data, http) = try await perform("POST", ["decks"], body: body)
            let obj = try? JSONSerialization.jsonObject(with: data)
            guard (200..<300).contains(http.statusCode) else { return .failed(code: WebLink.code(status: http.statusCode, body: obj)) }
            return WebLink.parseAnswer(obj).map(LinkReadResult.ready) ?? .failed(code: "network")
        } catch is CancellationError { return .failed(code: "cancelled") }
        catch { return .failed(code: "network") }
    }
}
