import Foundation

// R275 (docs/EXPERIMENTAL_FEATURES_2026-11-30.md): a look the owner has not signed off yet carries a small "Experimental" tag. The list comes from the server
// (`capabilities.experimental = {looks: [ids], label, notes: {id: line}, note}`), so the tag can be taken off with no app release. A server that does not send the
// field gets the bundled list (cartoon); a server that sends an empty list means no tag at all. The tag is only information: no dialog, no question, no price or flow change.
// Same rules as the Android app (`Experimental.kt`).

public struct ExperimentalCaps: Sendable, Equatable {
    public var looks: Set<String>
    /// The server's word for the tag; nil: our own.
    public var label: String?
    /// One calm line per look, the server's words.
    public var notes: [String: String]
    /// R277: the one-time refund; nil while the server's switch is off.
    public var refund: RefundCaps?

    public init(looks: Set<String>, label: String? = nil, notes: [String: String] = [:], refund: RefundCaps? = nil) { self.looks = looks; self.label = label; self.notes = notes; self.refund = refund }

    /// What an app uses until the server says otherwise (an older server, or the answer is not loaded yet).
    public static let bundled = ExperimentalCaps(looks: ["cartoon"])

    /// nil when the field is absent or not an object with a `looks` list: the caller then uses `bundled`. A present field with an empty or unreadable list is "no look is experimental".
    public init?(json: AnyJSON?) {
        guard case .object(let o)? = json, case .array(let raw)? = o["looks"] else { return nil }
        let looks = Set(raw.compactMap(\.word))
        var notes: [String: String] = [:]
        if case .object(let n)? = o["notes"] { for (k, v) in n { if let line = v.line { notes[k] = line } } }
        let label = o["label"]?.line.flatMap { $0.count <= 32 ? $0 : nil }
        self.init(looks: looks, label: label, notes: notes, refund: RefundCaps(json: o["refund"]))
    }

    public func isExperimental(_ look: String?) -> Bool { look.map { looks.contains($0) } ?? false }
}

public enum ExperimentalRules {
    /// Owner decision 4 Dec 2026 (R511): the look tiles carry NO "Experimental" chip (Cartoon, Mix) and no "Cartoon is experimental. Results can vary." line under them, on every
    /// picker of Create. Only the visible words go: the server's list still drives the refund of R277/R412 ("Get my credits back" in Info), the tag in a finished video's Info,
    /// templates and the cut-out / polish / soften tags. Set true to bring the look chips back.
    public static let lookTagsShown = false

    /// The tag's word: the server's, else ours ("Experimental" in both languages).
    public static func label(_ caps: ExperimentalCaps) -> String { caps.label ?? tr("looks.experimental") }

    /// The one calm line under the picker while an experimental look is chosen: "Cartoon is experimental. Results can vary." nil for any other look.
    public static func line(_ caps: ExperimentalCaps, look: String, lookLabel: String?) -> String? {
        guard caps.isExperimental(look) else { return nil }
        return caps.notes[look] ?? tr("looks.experimental_note", lookLabel ?? look.prefix(1).uppercased() + look.dropFirst())
    }

    /// What VoiceOver says for a tile: its words, then "Experimental".
    public static func spoken(_ base: String, experimental: Bool, caps: ExperimentalCaps) -> String { experimental ? "\(base), \(label(caps))" : base }
}
