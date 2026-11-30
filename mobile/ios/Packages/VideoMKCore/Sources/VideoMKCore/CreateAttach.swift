import Foundation

// R252: what Create shows about the attached photos and videos, as pure Swift so every rule runs in `swift test` (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md sections 3.1 to 3.11; the Android
// twin is core/CreateAttach.kt). ONE list of items (photos and videos together), the counter row, the one status and its one trailing action, the estimate line, the example prompts, the note
// for a pick, and the grid sheet's filter, selection and Undo. Nothing here knows about "modes": a video is an item like a photo.

public enum ItemKind: Sendable, Equatable { case photo, video }

/// Where an item comes from: it decides what removing, retrying and tapping it do.
public enum ItemOrigin: Sendable, Equatable { case phonePhoto, libraryPhoto, libraryVideo, phoneVideo }

/// The state of one item as strip and grid draw it: nothing for `ready`, a bar for `sending`, a dimmed tile for `waiting`, a Wi-Fi or cloud mark for `held`, a red ring and "!" for `failed`.
public enum ItemState: Sendable, Equatable {
    case ready
    /// Preparing or on its way: 0...100; -1 when the amount is not known (a photo on its way: a small file, no honest percent).
    case sending(percent: Int)
    /// Waiting for its turn (at most three photos and two videos are sent at a time).
    case waiting
    /// Held by the network rule: `wifi` true = waiting for Wi-Fi (mobile data, a lot still to send), false = waiting for a connection. It goes on by itself.
    case held(wifi: Bool)
    case failed(canRetry: Bool)
}

public struct AttachedItem: Identifiable, Sendable, Equatable {
    public let id: String
    public let kind: ItemKind
    public let origin: ItemOrigin
    public var state: ItemState
    /// A video's length in seconds when known (the badge "0:14").
    public var seconds: Double?
    /// The place in the order attached (one counter across photos, My media items and videos); nil: not said.
    public var seq: Int?
    public init(id: String, kind: ItemKind, origin: ItemOrigin, state: ItemState = .ready, seconds: Double? = nil, seq: Int? = nil) {
        self.id = id; self.kind = kind; self.origin = origin; self.state = state; self.seconds = seconds; self.seq = seq
    }
    public var isVideo: Bool { kind == .video }
}

public enum CreateAttach {
    public struct Counts: Sendable, Equatable {
        public let photos: Int, videos: Int
        public var total: Int { photos + videos }
    }

    /// The strip and the grid keep the TRUE order of attaching across kinds; items with no place come last, in arrival order.
    public static func inAttachOrder(_ items: [AttachedItem]) -> [AttachedItem] {
        items.enumerated().sorted { a, b in
            let sa = a.element.seq ?? Int.max, sb = b.element.seq ?? Int.max
            return sa != sb ? sa < sb : a.offset < b.offset
        }.map(\.element)
    }

    public static func counts(_ items: [AttachedItem]) -> Counts { Counts(photos: items.filter { !$0.isVideo }.count, videos: items.filter(\.isVideo).count) }

    /// "75 photos · 22 videos", "1 photo", "22 videos"; nil for nothing.
    public static func counterText(_ c: Counts) -> String? {
        guard c.total > 0 else { return nil }
        let p = c.photos > 0 ? tr("cx.count.photos", c.photos) : nil
        let v = c.videos > 0 ? tr("cx.count.videos", c.videos) : nil
        if let p, let v { return tr("cx.count.both", p, v) }
        return p ?? v
    }

    /// The counter once the total gets near the cap: "460 of 500", and "500 of 500 · Full" at the cap. From 90% of the cap on, never a number the server did not give.
    public static func capText(total: Int, cap: Int?) -> String? {
        guard let cap, cap > 0, total >= cap * 9 / 10 else { return nil }
        return total >= cap ? tr("cx.count.full", total, cap) : tr("cx.count.cap", total, cap)
    }

    /// What the status slot of the counter row says. Never more than one at a time.
    public enum Status: Sendable, Equatable {
        case none
        case uploading(percent: Int)
        case waitingWifi
        case waitingConnection
        /// `done` of `total` photos are still being prepared on the phone ("Preparing 12 of 40").
        case preparing(done: Int, total: Int)
        case failed(count: Int)

        public var text: String? {
            switch self {
            case .none: nil
            case .uploading(let p): tr("cx.up.progress", p)
            case .waitingWifi: tr("cx.up.wifi")
            case .waitingConnection: tr("cx.up.offline")
            case .preparing(let d, let t): tr("cx.up.preparing", d, t)
            case .failed(let n): tr("cx.up.failed", n)
            }
        }
    }

    /// The one status. In this order: Waiting for Wi-Fi (the one that has a button), what did not upload, Waiting for connection, what is on its way, the photos still being prepared.
    /// The percent is the share of the PHONE's photos and videos that are up (so 97 done and 3 on their way read 97%, and it never jumps back).
    public static func status(_ items: [AttachedItem], preparingDone: Int = 0, preparingTotal: Int = 0) -> Status {
        if items.contains(where: { $0.state == .held(wifi: true) }) { return .waitingWifi }
        let failed = items.filter { if case .failed = $0.state { true } else { false } }.count
        if failed > 0 { return .failed(count: failed) }
        if items.contains(where: { if case .held = $0.state { true } else { false } }) { return .waitingConnection }
        let going = items.filter { switch $0.state { case .sending, .waiting: true; default: false } }
        if !going.isEmpty {
            let mine = max(going.count, items.filter { $0.origin == .phonePhoto || $0.origin == .phoneVideo }.count)
            let partial = going.reduce(0) { sum, i in if case .sending(let p) = i.state { sum + max(0, p) } else { sum } }
            let pct = ((mine - going.count) * 100 + partial) / max(1, mine)
            return .uploading(percent: min(100, max(0, pct)))
        }
        if preparingTotal > 0, preparingDone < preparingTotal { return .preparing(done: preparingDone, total: preparingTotal) }
        return .none
    }

    /// The one action at the end of the counter row. Priority (spec 3.5): Use mobile data, Try again, then Trim (exactly one video attached and it can be trimmed).
    public enum Trailing: Sendable, Equatable { case none, useMobileData, tryAgain, trim }

    public static func trailing(_ items: [AttachedItem], trimmable: (AttachedItem) -> Bool = { _ in false }) -> Trailing {
        if items.contains(where: { $0.state == .held(wifi: true) }) { return .useMobileData }
        if items.contains(where: { $0.state == .failed(canRetry: true) }) { return .tryAgain }
        let videos = items.filter(\.isVideo)
        if videos.count == 1, let v = videos.first, trimmable(v) { return .trim }
        return .none
    }

    public static func trailingTitle(_ t: Trailing) -> String? {
        switch t { case .none: nil; case .useMobileData: tr("cx.up.mobile"); case .tryAgain: tr("cx.up.retry"); case .trim: nil }
    }

    /// Percent of a phone video that is on its way: the cut and the check are the first and last tenth, the upload the rest.
    public static func clipPercent(_ phase: ClipPhase) -> Int {
        switch phase {
        case .uploading(let f): 10 + Int(f * 100) * 8 / 10
        case .analysing: 92
        case .ready: 100
        default: 0
        }
    }

    /// What VoiceOver says for a tile: "Photo 3 of 97", "Video, 0:14, uploading 72 percent", "Video, 0:20, did not upload. Double tap to try again". `selected` adds the grid's selection state.
    public static func describe(_ item: AttachedItem, index: Int, total: Int, selected: Bool? = nil) -> String {
        let base = item.isVideo ? (item.seconds.map { tr("cx.tile.video", DurationFormat.spoken($0)) } ?? tr("cx.tile.video_plain")) : tr("cx.tile.photo", index + 1, total)
        let state: String? = switch item.state {
        case .ready: nil
        case .sending(let p): p < 0 ? tr("cx.tile.uploading_plain") : tr("cx.tile.uploading", p)
        case .waiting: tr("cx.tile.waiting")
        case .held(let wifi): tr(wifi ? "cx.tile.wifi" : "cx.tile.offline")
        case .failed(let canRetry): tr(canRetry ? "cx.tile.failed" : "cx.tile.failed_remove")
        }
        let text = [base, state].compactMap { $0 }.joined(separator: ", ")
        switch selected { case nil: return text; case true?: return tr("cx.tile.selected", text); case false?: return tr("cx.tile.unselected", text) }
    }

    // MARK: the estimate line (spec 3.9)

    public enum Estimate: Sendable, Equatable {
        case minutes(Int)
        case hours(Int, Int)
    }

    /// From the server's `eta.high` (never the optimistic end), one value, never a range: 3 to 10 min whole minutes rounded up, 10 to 60 min the next 5, an hour and more the next 15 minutes
    /// ("1 h 15 min", "2 h"). Under 3 minutes (or no data): nil, nothing is shown.
    public static func estimate(maxSeconds: Double?) -> Estimate? {
        guard let s = maxSeconds, s.isFinite, s >= 180 else { return nil }
        let min = s / 60
        let rounded: Int
        if min <= 10 { rounded = Int((min - 1e-9).rounded(.up)) }
        else if min < 60 { rounded = Int(((min / 5 - 1e-9).rounded(.up)) * 5) }
        else { rounded = Int(((min / 15 - 1e-9).rounded(.up)) * 15) }
        return rounded < 60 ? .minutes(rounded) : .hours(rounded / 60, rounded % 60)
    }

    public static func estimateValue(_ e: Estimate) -> String {
        switch e {
        case .minutes(let m): tr("cx.eta.min", m)
        case .hours(let h, let m): m == 0 ? tr("cx.eta.h", h) : tr("cx.eta.h_min", h, m)
        }
    }

    /// "Takes about 12 min. You can leave the app."
    public static func estimateLine(maxSeconds: Double?) -> String? { estimate(maxSeconds: maxSeconds).map { tr("cx.eta", estimateValue($0)) } }

    // MARK: the example prompts

    /// Up to three prompts that type themselves into the field; only while media is attached and the field is empty (Create is the same screen otherwise).
    public static func showMediaExamples(mediaAttached: Bool, textEmpty: Bool, typing: Bool, listening: Bool, locked: Bool) -> Bool {
        mediaAttached && textEmpty && !typing && !listening && !locked
    }

    public static let exampleKeys = ["cx.ex.1", "cx.ex.2", "cx.ex.3"]

    // MARK: more than the system picker returns

    /// The words for a pick: the cap message when some did not fit ("Added 120. 500 is the most in one video."; with a lower plan number, "Your Free plan allows 30 in one video."), a gentle
    /// "add more any time" when the system's own per-pick maximum was reached with room left; else nil. Never the system's number as if it were a cap.
    public static func pickNote(picked: Int, room: Int, platformMax: Int, cap: Int, planName: String? = nil) -> String? {
        let added = min(picked, max(room, 0))
        if picked > room { return planName.map { tr("cx.cap.plan", $0.capitalized, cap) } ?? tr("cx.cap.added", added, cap) }
        if platformMax >= 1, platformMax <= picked, room - added > 0 { return tr("cx.added_more", added) }
        return nil
    }

    // MARK: the grid sheet

    public enum GridFilter: Sendable, Equatable, CaseIterable { case all, photos, videos }

    public static func filter(_ items: [AttachedItem], _ f: GridFilter) -> [AttachedItem] {
        switch f { case .all: items; case .photos: items.filter { !$0.isVideo }; case .videos: items.filter(\.isVideo) }
    }
    public static func filterCount(_ items: [AttachedItem], _ f: GridFilter) -> Int { filter(items, f).count }
    public static func filterTitle(_ f: GridFilter, count: Int) -> String {
        switch f { case .all: tr("cx.grid.f.all", count); case .photos: tr("cx.grid.f.photos", count); case .videos: tr("cx.grid.f.videos", count) }
    }
    /// Four columns, three at large text.
    public static func gridColumns(accessibilitySize: Bool) -> Int { accessibilitySize ? 3 : 4 }
}

/// The multi-select of the grid sheet. It starts with "Select" or a touch-and-hold, a tap toggles, "Select all N" selects what the current filter shows, "Done" ends it.
public struct GridSelection: Sendable, Equatable {
    public private(set) var selected: [String] = []
    public private(set) var active = false
    public init() {}
    public var count: Int { selected.count }
    public func contains(_ id: String) -> Bool { selected.contains(id) }
    public mutating func begin() { active = true }
    public mutating func toggle(_ id: String) { active = true; if let i = selected.firstIndex(of: id) { selected.remove(at: i) } else { selected.append(id) } }
    /// "Select all N": every item the filter shows (replaces what was chosen under another filter).
    public mutating func selectAll(_ visible: [String]) { active = true; selected = visible }
    public func allSelected(_ visible: [String]) -> Bool { !visible.isEmpty && visible.allSatisfy(selected.contains) }
    public mutating func done() { selected = []; active = false }
    /// Keeps only items that are still attached (after a removal or an Undo).
    public mutating func prune(alive: Set<String>) { selected.removeAll { !alive.contains($0) } }
}

/// Inserts `removed` (index, item) back into `list` at their old places (clamped), for Undo.
public func reinsert<T>(_ list: [T], _ removed: [(Int, T)]) -> [T] {
    var out = list
    for (i, item) in removed.sorted(by: { $0.0 < $1.0 }) { out.insert(item, at: min(max(0, i), out.count)) }
    return out
}
