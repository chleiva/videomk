import Foundation
import Observation

// R406: "A word or name is wrong" on a finished video (docs/FIX_A_WORD_R406.md section 9). Twin of frontend/src/lib/fixWord.ts and components/app/FixWordSheet.tsx.
// ONE call: `POST users/{u}/videos/{v}/edits` with the typed op `fix_word` (a preview is `quote: true`: nothing is written or charged), then the same op with the preview's `rev` and price token,
// and `fix_word_undo`. The server decides everything; the phone only checks the typed words first. Never logs the words.

/// Where the word was found, by kind (the server counts places).
public struct FixPlaces: Sendable, Equatable {
    public var counts: [String: Int]
    public init(_ counts: [String: Int] = [:]) { self.counts = counts }
    static let order = ["captions", "board", "titles", "narration", "cards", "other"]
}

/// What the preview answers: how many places change and what it costs.
public struct FixPreview: Sendable, Equatable {
    public let rev: Int
    public let wrong: String, right: String
    public let total: Int
    public let places: FixPlaces
    public let free: Bool
    public let freeLeft: Int, freePerVideo: Int
    public let credits: Int
    public let token: String?
    public let revoiceLines: Int
    /// true: the recording's own sound is unchanged (only text on screen changes).
    public let audioKept: Bool
    public let warnings: [String]
    public init(rev: Int, wrong: String, right: String, total: Int, places: FixPlaces = FixPlaces(), free: Bool = true, freeLeft: Int = 0, freePerVideo: Int = 3, credits: Int = 0, token: String? = nil, revoiceLines: Int = 0, audioKept: Bool = false, warnings: [String] = []) {
        self.rev = rev; self.wrong = wrong; self.right = right; self.total = total; self.places = places; self.free = free; self.freeLeft = freeLeft; self.freePerVideo = freePerVideo
        self.credits = credits; self.token = token; self.revoiceLines = revoiceLines; self.audioKept = audioKept; self.warnings = warnings
    }

    /// Nil when the answer has no `fix_word` block (an older server).
    public init?(data: Data) {
        guard let b = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any], let f = b["fix_word"] as? [String: Any], let total = Quote.int(f["total"]) else { return nil }
        let q = b["edit_quote"] as? [String: Any]
        var counts: [String: Int] = [:]
        for (k, v) in (f["places"] as? [String: Any]) ?? [:] { if let n = Quote.int(v), n > 0 { counts[k] = n } }
        let token = (q?["token"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.init(rev: Quote.int(b["rev"]) ?? 0, wrong: (f["wrong"] as? String) ?? "", right: (f["right"] as? String) ?? "", total: max(0, total), places: FixPlaces(counts), free: (f["free"] as? Bool) != false,
                  freeLeft: Quote.int(f["free_left"]) ?? 0, freePerVideo: Quote.int(f["free_per_video"]) ?? 0, credits: Quote.int(q?["credits"]) ?? 0, token: token,
                  revoiceLines: Quote.int((f["revoice"] as? [String: Any])?["lines"]) ?? 0, audioKept: (f["kind"] as? String) == "recording" || (f["spoken_same"] as? Bool) == true,
                  warnings: ((f["warnings"] as? [Any]) ?? []).compactMap { $0 as? String })
    }
}

/// A refusal: the HTTP status, the server's `code` and its own localised `message`; `overflow` lists the places where the new text would not fit.
public struct FixWordError: Error, Sendable, Equatable {
    public let status: Int
    public let code: String
    public let message: String
    public init(status: Int, code: String, message: String = "") { self.status = status; self.code = code; self.message = message }
}

/// A saved spelling (`library/summary.spellings`).
public struct SavedSpelling: Sendable, Equatable { public let wrong: String, right: String; public init(wrong: String, right: String) { self.wrong = wrong; self.right = right } }

public enum FixWordRules {
    public static let maxTerm = 40

    /// The same checks as the server (the server decides; this saves a round trip): letters (any language), digits, space, hyphen, apostrophe, full stop; 1 to 40 characters; at least one letter.
    /// Returns the catalog key of the plain line, or nil.
    public static func validate(_ raw: String) -> String? {
        let s = Brief.normalized(raw.precomposedStringWithCanonicalMapping)
        if s.isEmpty { return "fix.err_empty" }
        if s.count > maxTerm { return "fix.err_long" }
        let allowed = CharacterSet.letters.union(.decimalDigits).union(CharacterSet(charactersIn: " .'’-"))
        let lower = s.lowercased()
        if s.unicodeScalars.contains(where: { !allowed.contains($0) && !CharacterSet.nonBaseCharacters.contains($0) }) || !s.unicodeScalars.contains(where: { CharacterSet.letters.contains($0) })
            || s.contains("..") || lower.contains("http") || lower.contains("www.") { return "fix.err_chars" }
        return nil
    }

    /// Accent- and case-insensitive equality (the server treats Matías, MATÍAS and matias as one word).
    public static func sameWord(_ a: String, _ b: String) -> Bool {
        func f(_ x: String) -> String { x.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: nil).trimmingCharacters(in: .whitespacesAndNewlines) }
        return f(a) == f(b)
    }

    /// The sheet can ask for the preview when both words pass and the two are different.
    public static func canPreview(wrong: String, right: String) -> Bool {
        validate(wrong) == nil && validate(right) == nil && wrong.trimmingCharacters(in: .whitespaces) != right.trimmingCharacters(in: .whitespaces)
    }

    /// "12 places will change: 9 in captions, 2 in board text, 1 in titles".
    public static func placesLine(total: Int, places: FixPlaces) -> String {
        let parts = FixPlaces.order.compactMap { k -> String? in
            guard let n = places.counts[k], n > 0 else { return nil }
            switch k {
            case "captions": return tr("fix.in_captions", n)
            case "board": return tr("fix.in_board", n)
            case "titles": return tr("fix.in_titles", n)
            case "narration": return tr("fix.in_narration", n)
            case "cards": return tr("fix.in_cards", n)
            default: return tr("fix.in_other", n)
            }
        }
        let head = tr("fix.places", total)
        return parts.isEmpty ? head : "\(head): \(parts.joined(separator: ", "))"
    }

    /// The server's code (or the HTTP status) to the catalog key of its calm sentence.
    public static func errorKey(_ e: Error) -> String {
        guard let e = e as? FixWordError else { return "fix.err_generic" }
        switch e.code {
        case "fix_word_not_found": return "fix.err_not_found"
        case "fix_word_too_long": return "fix.err_too_long"
        case "fix_word_blocked": return "fix.err_blocked"
        case "fix_word_same": return "fix.err_same"
        case "fix_word_bad_text": return "fix.err_chars"
        case "fix_word_too_long_text": return "fix.err_long"
        case "insufficient_credits": return "fix.err_credits"
        case "edit_quote_required", "price_changed": return "fix.err_stale"
        default: break
        }
        if e.status == 409 { return "fix.err_busy" }
        if e.status == 402 { return "fix.err_credits" }
        return "fix.err_generic"
    }

    // MARK: the request bodies

    public static func previewBody(wrong: String, right: String) -> [String: Any] { ["ops": [["op": "fix_word", "wrong": wrong, "right": right]], "mode": "final", "quote": true] }      // no base_rev: the current revision

    public static func confirmBody(_ p: FixPreview, remember: Bool) -> [String: Any] {
        var op: [String: Any] = ["op": "fix_word", "wrong": p.wrong, "right": p.right]
        if remember { op["remember"] = true }
        var b: [String: Any] = ["base_rev": p.rev, "ops": [op], "mode": "final"]
        if let t = p.token { b["price_token"] = t }
        return b
    }

    public static func undoBody(rev: Int) -> [String: Any] { ["base_rev": rev, "ops": [["op": "fix_word_undo"]], "mode": "final"] }
}

public protocol FixWordServing: Sendable {
    func preview(videoID: String, wrong: String, right: String) async throws -> FixPreview
    func confirm(videoID: String, preview: FixPreview, remember: Bool) async throws -> (rev: Int, remembered: Bool)
    func undo(videoID: String, rev: Int) async throws -> Int
    func spellings() async throws -> [SavedSpelling]
    func removeSpelling(wrong: String) async throws
    func clearSpellings() async throws
}

extension APIClient: FixWordServing {
    private func post(_ path: [String], _ body: [String: Any]) async throws -> Data {
        guard JSONSerialization.isValidJSONObject(body), let payload = try? JSONSerialization.data(withJSONObject: body) else { throw FixWordError(status: 0, code: "invalid") }
        let data: Data, http: HTTPURLResponse
        do { (data, http) = try await perform("POST", path, body: payload) }
        catch let e as APIError { throw FixWordError(status: e == .unauthorized ? 401 : 0, code: e == .unauthorized ? "unauthorized" : "network") }
        if (200..<300).contains(http.statusCode) { return data }
        let o = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        throw FixWordError(status: http.statusCode, code: (o?["code"] as? String) ?? "error", message: (o?["message"] as? String) ?? "")
    }

    public func preview(videoID: String, wrong: String, right: String) async throws -> FixPreview {
        guard let p = FixPreview(data: try await post(["videos", videoID, "edits"], FixWordRules.previewBody(wrong: wrong, right: right))) else { throw FixWordError(status: 500, code: "error") }
        return p
    }

    public func confirm(videoID: String, preview p: FixPreview, remember: Bool) async throws -> (rev: Int, remembered: Bool) {
        let b = (try? JSONSerialization.jsonObject(with: try await post(["videos", videoID, "edits"], FixWordRules.confirmBody(p, remember: remember)))) as? [String: Any]
        return (Quote.int(b?["rev"]) ?? 0, ((b?["fix_word"] as? [String: Any])?["remembered"] as? Bool) == true)
    }

    public func undo(videoID: String, rev: Int) async throws -> Int {
        let b = (try? JSONSerialization.jsonObject(with: try await post(["videos", videoID, "edits"], FixWordRules.undoBody(rev: rev)))) as? [String: Any]
        return Quote.int(b?["rev"]) ?? 0
    }

    public func spellings() async throws -> [SavedSpelling] {
        let data: Data, http: HTTPURLResponse
        do { (data, http) = try await perform("GET", ["library", "summary"]) } catch { throw FixWordError(status: 0, code: "network") }
        guard (200..<300).contains(http.statusCode) else { throw FixWordError(status: http.statusCode, code: "error") }
        return SpellingsParse.list((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])
    }

    public func removeSpelling(wrong: String) async throws { _ = try await post(["library", "prefs"], ["spellings": ["remove": wrong]]) }
    public func clearSpellings() async throws { _ = try await post(["library", "prefs"], ["spellings": ["clear": true]]) }
}

public enum SpellingsParse {
    /// `spellings: [{wrong, right}]` (newest first); anything else in the list is dropped.
    public static func list(_ o: [String: Any]?) -> [SavedSpelling] {
        ((o?["spellings"] as? [Any]) ?? []).compactMap { e in
            guard let d = e as? [String: Any], let w = d["wrong"] as? String, let r = d["right"] as? String else { return nil }
            return SavedSpelling(wrong: w, right: r)
        }
    }
}

/// The sheet's state machine: edit -> preview -> done (-> undone). Observable; the screen only draws it.
@MainActor @Observable
public final class FixWordModel {
    public enum Step: Equatable, Sendable { case edit, preview, done, undone }
    public var wrong = ""
    public var right = ""
    /// "Remember this spelling for my future videos": OFF unless the person turns it on.
    public var remember = false
    public private(set) var step: Step = .edit
    public private(set) var preview: FixPreview?
    public private(set) var rev = 0
    public private(set) var busy = false
    /// The catalog key of the plain line to show (nil: none).
    public private(set) var errorKey: String?
    public private(set) var saved = false
    public private(set) var mine: [SavedSpelling] = []

    private let api: (any FixWordServing)?
    private let videoID: String
    public var onStarted: (() -> Void)?

    public init(videoID: String, api: (any FixWordServing)?) { self.videoID = videoID; self.api = api }

    public func loadSpellings() async { if let api, let l = try? await api.spellings() { mine = l } }

    public func removeSpelling(_ wrong: String) async {
        guard let api else { return }
        if (try? await api.removeSpelling(wrong: wrong)) != nil { mine.removeAll { $0.wrong == wrong } }
    }

    public func clearSpellings() async {
        guard let api else { return }
        if (try? await api.clearSpellings()) != nil { mine = [] }
    }

    /// The line under a field as the person types (nothing for an empty field).
    public func fieldError(_ v: String) -> String? { v.trimmingCharacters(in: .whitespaces).isEmpty ? nil : FixWordRules.validate(v) }
    public var sameError: String? { !wrong.trimmingCharacters(in: .whitespaces).isEmpty && !right.trimmingCharacters(in: .whitespaces).isEmpty && wrong.trimmingCharacters(in: .whitespaces) == right.trimmingCharacters(in: .whitespaces) ? "fix.err_same" : nil }
    public var canPreview: Bool { FixWordRules.canPreview(wrong: wrong, right: right) && sameError == nil }

    public func look() async {
        guard canPreview, !busy, let api else { return }
        busy = true; errorKey = nil
        defer { busy = false }
        do { let p = try await api.preview(videoID: videoID, wrong: wrong, right: right); preview = p; rev = p.rev; step = .preview }
        catch { errorKey = FixWordRules.errorKey(error) }
    }

    public func go() async {
        guard let p = preview, !busy, let api else { return }
        busy = true; errorKey = nil
        defer { busy = false }
        do { let r = try await api.confirm(videoID: videoID, preview: p, remember: remember); rev = r.rev; saved = r.remembered; step = .done; onStarted?() }
        catch { errorKey = FixWordRules.errorKey(error) }
    }

    public func undo() async {
        guard !busy, let api else { return }
        busy = true; errorKey = nil
        defer { busy = false }
        do { _ = try await api.undo(videoID: videoID, rev: rev); step = .undone; onStarted?() }
        catch { errorKey = FixWordRules.errorKey(error) }
    }

    public func backToEdit() { step = .edit; errorKey = nil }
}
