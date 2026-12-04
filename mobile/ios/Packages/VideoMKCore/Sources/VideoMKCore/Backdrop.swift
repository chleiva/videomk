import Foundation

// R485 (docs/BACKGROUND_PICKER_R485.md): the Background choice beside the characters: Automatic (nothing is sent: today's video), one of the server's backdrops (a small
// picture per frame shape) or the creator's own picture. Everything drawn comes from `capabilities.looks.backdrop`; a server that says nothing leaves Create as it was.

/// `capabilities.looks.backdrop`: what the Background choice offers on this stage.
public struct BackdropCapabilities: Sendable, Equatable {
    public struct Option: Sendable, Equatable, Identifiable {
        public let id: String
        public let label: String
        /// A small picture per frame shape ("16:9", "9:16", "1:1", "4:5"), each an image data URI.
        public let thumbnails: [String: String]
        public init(id: String, label: String, thumbnails: [String: String] = [:]) { self.id = id; self.label = label; self.thumbnails = thumbnails }
    }
    /// "My own picture": offered only when the server says so.
    public struct Custom: Sendable, Equatable {
        public let label: String?
        public let note: String?
        public let minShortSide: Int
        public let softShortSide: Int
        public init(label: String? = nil, note: String? = nil, minShortSide: Int = 360, softShortSide: Int = 720) { self.label = label; self.note = note; self.minShortSide = minShortSide; self.softShortSide = softShortSide }
    }
    public var title: String?
    public var note: String?
    public var autoLabel: String?
    public var autoNote: String?
    public var options: [Option]
    public var custom: Custom?

    public init(title: String? = nil, note: String? = nil, autoLabel: String? = nil, autoNote: String? = nil, options: [Option], custom: Custom? = nil) {
        self.title = title; self.note = note; self.autoLabel = autoLabel; self.autoNote = autoNote; self.options = options; self.custom = custom
    }
    public func option(_ id: String) -> Option? { options.first { $0.id == id } }

    /// From the `looks` object of capabilities. nil when `looks.backdrop` is absent, not available or lists nothing: no control is drawn and nothing is sent.
    public init?(json: AnyJSON?) {
        guard case .object(let looks)? = json, case .object(let b)? = looks["backdrop"], b["available"]?.flag == true, case .array(let raw)? = b["options"] else { return nil }
        var seen = Set<String>()
        let options: [Option] = raw.compactMap { item in
            guard case .object(let o) = item, let id = o["id"]?.word, id != BackdropChoice.auto, id != BackdropChoice.custom, let label = o["label"]?.line, seen.insert(id).inserted else { return nil }
            var thumbs: [String: String] = [:]
            if case .object(let t)? = o["thumbnails"] { for (k, v) in t { if let uri = v.dataURI { thumbs[k] = uri } } }
            return Option(id: id, label: label, thumbnails: thumbs)
        }
        var custom: Custom?
        if case .object(let c)? = b["custom"], c["available"]?.flag == true {
            custom = Custom(label: c["label"]?.line, note: c["note"]?.line, minShortSide: Swift.max(1, c["min_short_side"]?.count ?? 360), softShortSide: Swift.max(1, c["soft_short_side"]?.count ?? 720))
        }
        guard !options.isEmpty || custom != nil else { return nil }
        var auto: [String: AnyJSON] = [:]
        if case .object(let a)? = b["auto"] { auto = a }
        self.init(title: b["title"]?.line, note: b["note"]?.line, autoLabel: auto["label"]?.line, autoNote: auto["note"]?.line, options: options, custom: custom)
    }
}

/// What the person picked. Automatic sends nothing at all, so a server from before the contract is unaffected.
public struct BackdropChoice: Sendable, Equatable, Hashable, Codable {
    public static let auto = "auto"
    public static let custom = "custom"
    public var id: String
    /// An own picture: its id on the server and where it came from ("upload": the Create upload road; "library": My media).
    public var media: String?
    public var from: String?
    public init(id: String = BackdropChoice.auto, media: String? = nil, from: String? = nil) { self.id = id; self.media = media; self.from = from }
    public var isAuto: Bool { id == Self.auto }

    /// The value of the request field `backdrop` (the body of `generate`, `options` of `brief`, the price check): nil for Automatic or an own picture without an id.
    public var requestValue: Any? {
        if id == Self.auto { return nil }
        if id == Self.custom {
            guard let media, BackdropRules.isMediaID(media), let from, from == "upload" || from == "library" else { return nil }
            return ["id": Self.custom, "media": media, "from": from]
        }
        return id
    }
}

/// The rules of the Background choice. Pure, so every one of them is unit-tested.
public enum BackdropRules {
    public enum Size: String, Sendable { case ok, soft, tooSmall = "too_small" }
    /// What the look does with a background: behind the characters, softly behind the text scenes, nothing (the whiteboard draws on its own paper), or either (Auto).
    public enum Shown: String, Sendable { case stage, text, none, either }

    public static func isMediaID(_ s: String) -> Bool { s.count == 16 && s.allSatisfy { $0.isHexDigit && ($0.isNumber || $0.isLowercase) } }

    /// Keeps a choice inside what the server offers now; anything else is Automatic.
    public static func normalized(_ choice: BackdropChoice, caps: BackdropCapabilities?) -> BackdropChoice {
        guard let caps, !choice.isAuto else { return BackdropChoice() }
        if choice.id == BackdropChoice.custom { return caps.custom != nil && choice.requestValue != nil ? choice : BackdropChoice() }
        return caps.option(choice.id) != nil ? BackdropChoice(id: choice.id) : BackdropChoice()
    }

    /// The small picture of a backdrop for the video's frame shape (its own shape first; then any, so a tile is never empty).
    public static func thumbnail(_ option: BackdropCapabilities.Option, aspect: String) -> String? {
        option.thumbnails[aspect] ?? option.thumbnails["16:9"] ?? option.thumbnails.sorted { $0.key < $1.key }.first?.value
    }

    /// Width divided by height of a frame shape ("9:16" is 0.5625); 16:9 for anything else.
    public static func ratio(_ aspect: String) -> Double {
        let p = aspect.split(separator: ":").compactMap { Double($0) }
        return p.count == 2 && p[0] > 0 && p[1] > 0 ? p[0] / p[1] : 16.0 / 9.0
    }

    /// The server's own numbers: under `minShortSide` the picture is refused with a message, under `softShortSide` it is used and may look soft.
    public static func size(width: Int, height: Int, caps: BackdropCapabilities?) -> Size {
        guard let c = caps?.custom else { return .tooSmall }
        let short = Swift.min(width, height)
        return short < c.minShortSide ? .tooSmall : short < c.softShortSide ? .soft : .ok
    }

    public static func shown(look: String) -> Shown { look == "cartoon" ? .stage : look == "whiteboard" ? Shown.none : look == "real" ? .text : .either }

    /// The words for the choice (the pill, VoiceOver): the server's label, else `own`.
    public static func label(_ choice: BackdropChoice, caps: BackdropCapabilities?, autoWord: String, customWord: String) -> String {
        if choice.id == BackdropChoice.custom { return caps?.custom?.label ?? customWord }
        return caps?.option(choice.id)?.label ?? caps?.autoLabel ?? autoWord
    }
}
