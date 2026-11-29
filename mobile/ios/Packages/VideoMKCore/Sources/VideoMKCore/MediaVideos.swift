import Foundation
import Observation

// Videos in My media (R185, docs/MEDIA_VIDEOS_2026-11-28.md; R186, docs/MEDIA_VIDEOS_RAW_2026-11-29.md). "Add" in Media stores a video exactly as it is (`RawVideoQueue`): no cut, no sound
// question. The 5 seconds and the sound are asked when a library video is used in a video (`LibraryClipsModel`). "Keep in my media" from Create still keeps the 5 second cut
// of a clip (`POST /library/items {clip_id}`).
// Wording rule (same as clips): no string a person can see, or VoiceOver reads, for a video says check, scan, verify, safe, safety, review or moderation.

/// What a list shows. `all` is the default; the apps ALWAYS send the kind (an app that sends none gets photos only).
public enum MediaKind: String, Sendable, CaseIterable, Equatable, Hashable {
    case all, photo, video
}

/// `counts` of the summary, of a collection, of `items?counts=1` and of a search: what the view holds by kind. `exact` false when it is an estimate.
public struct MediaCounts: Codable, Sendable, Equatable, Hashable {
    public var photo: Int, video: Int, all: Int
    public var exact: Bool
    enum CodingKeys: String, CodingKey { case photo, video, all, exact }
    public init(photo: Int, video: Int, all: Int? = nil, exact: Bool = true) {
        self.photo = max(0, photo); self.video = max(0, video); self.all = max(0, all ?? (photo + video)); self.exact = exact
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        let p = (try? c.decodeIfPresent(Int.self, forKey: .photo)) ?? 0, v = (try? c.decodeIfPresent(Int.self, forKey: .video)) ?? 0
        self.init(photo: p, video: v, all: (try? c.decodeIfPresent(Int.self, forKey: .all)) ?? nil, exact: (try? c.decodeIfPresent(Bool.self, forKey: .exact)) ?? true)
    }
    public func count(_ kind: MediaKind) -> Int { switch kind { case .all: all; case .photo: photo; case .video: video } }
    /// After a delete (the chips follow at once; the next listing makes them exact).
    public func removing(photos: Int, videos: Int) -> MediaCounts { MediaCounts(photo: photo - photos, video: video - videos, all: all - photos - videos, exact: exact) }
    public func adding(photos: Int = 0, videos: Int = 0) -> MediaCounts { MediaCounts(photo: photo + photos, video: video + videos, all: all + photos + videos, exact: exact) }
}

/// `GET /library/summary` -> `videos`. Absent on a server without videos (then the apps show no video UI at all).
public struct VideoLibraryStatus: Codable, Sendable, Equatable {
    public var enabled: Bool, paused: Bool
    public var limitItems: Int, usedItems: Int
    public var limitBytes: Int, usedBytes: Int
    public var canAdd: Bool
    /// R216: the largest file and the longest video the server takes (20 GB and 4 hours at first); an older server says nothing and the defaults hold.
    public var maxFileBytes: Int, maxSeconds: Int
    enum CodingKeys: String, CodingKey { case enabled, paused, limitItems = "limit_items", usedItems = "used_items", limitBytes = "limit_bytes", usedBytes = "used_bytes", canAdd = "can_add", maxFileBytes = "max_file_bytes", maxSeconds = "max_seconds" }
    public init(enabled: Bool = true, paused: Bool = false, limitItems: Int = 10, usedItems: Int = 0, limitBytes: Int = 100_000_000, usedBytes: Int = 0, canAdd: Bool = true,
                maxFileBytes: Int = RawVideoRules.defaultMaxFileBytes, maxSeconds: Int = RawVideoRules.defaultMaxSeconds) {
        self.enabled = enabled; self.paused = paused; self.limitItems = limitItems; self.usedItems = usedItems; self.limitBytes = limitBytes; self.usedBytes = usedBytes; self.canAdd = canAdd
        self.maxFileBytes = maxFileBytes; self.maxSeconds = maxSeconds
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        func int(_ k: CodingKeys) -> Int { (try? c.decodeIfPresent(Int.self, forKey: k)) ?? 0 }
        func flag(_ k: CodingKeys, _ dflt: Bool) -> Bool { (try? c.decodeIfPresent(Bool.self, forKey: k)) ?? dflt }
        self.init(enabled: flag(.enabled, false), paused: flag(.paused, false), limitItems: int(.limitItems), usedItems: int(.usedItems), limitBytes: int(.limitBytes), usedBytes: int(.usedBytes), canAdd: flag(.canAdd, false),
                  maxFileBytes: int(.maxFileBytes) > 0 ? int(.maxFileBytes) : RawVideoRules.defaultMaxFileBytes, maxSeconds: int(.maxSeconds) > 0 ? int(.maxSeconds) : RawVideoRules.defaultMaxSeconds)
    }
}

// MARK: counts and the segmented filter

public enum MediaCountFormat {
    /// 0 to 999 as written, then "1.2k", "12k", "120k" (the locale's decimal sign: "1,2k" in Spanish).
    public static func short(_ n: Int, locale: Locale = Localization.shared.locale) -> String {
        let n = max(0, n)
        guard n >= 1000 else { return String(n) }
        let k = Double(n) / 1000
        if k >= 10 { return "\(Int(k))k" }
        let f = (k * 10).rounded(.down) / 10
        if f == f.rounded() { return "\(Int(f))k" }
        return "\(f.formatted(.number.precision(.fractionLength(1)).locale(locale)))k"
    }
}

/// The All | Photos | Videos control under the search bar.
public enum KindSegments {
    public struct Segment: Identifiable, Equatable, Sendable {
        public let kind: MediaKind
        public let title: String
        public let count: Int?
        public var id: MediaKind { kind }
        /// "Videos 8" (the number is left out until the server has said it).
        public var label: String { count.map { "\(title) \(MediaCountFormat.short($0))" } ?? title }
        /// "Videos, 8 items" (the selected trait says the rest).
        public var spoken: String { count.map { tr("mvid.segment.a11y", title, $0) } ?? title }
    }

    public static func title(_ kind: MediaKind) -> String {
        switch kind { case .all: tr("mvid.kind.all"); case .photo: tr("mvid.kind.photos"); case .video: tr("mvid.kind.videos") }
    }

    public static func segments(counts: MediaCounts?) -> [Segment] {
        MediaKind.allCases.map { Segment(kind: $0, title: title($0), count: counts?.count($0)) }
    }

    /// The control is shown wherever the server speaks about videos at all (an older server sends no `videos` and no video exists: no control, photos only).
    public static func isVisible(_ summary: LibrarySummary?) -> Bool { summary?.videos != nil }

    /// The kind to ask for: without the control (older server) the answer is photos either way, so ask for All and let the server decide.
    public static func effective(_ selected: MediaKind, summary: LibrarySummary?) -> MediaKind { isVisible(summary) ? selected : .all }

    /// Counts for the chips: the view's own (items?counts=1 or search), else the library's.
    public static func shownCounts(view: MediaCounts?, library: MediaCounts?) -> MediaCounts? { view ?? library }
}

// MARK: the Add menu

public enum VideoAddEntry: Sendable, Equatable {
    /// An older server, or videos are not switched on: no "Videos" in the menu.
    case hidden
    case enabled
    /// The kill switch: "Videos" is shown but off, with the paused line.
    case paused
    /// The row stays and explains (a limit or today's clips).
    case explain(Reason)
    public enum Reason: Sendable, Equatable { case videosFull(limit: Int), storageFull, dailyLimit, plan(String?), other }

    public var showsVideos: Bool { self != .hidden }
    public var isEnabled: Bool { self == .enabled }
    /// "Keep in my media" is offered (a limit is said when it is tapped; hidden or paused: not shown).
    public var allowsKeep: Bool { switch self { case .enabled, .explain: true; case .hidden, .paused: false } }

    public var message: String? {
        switch self {
        case .hidden, .enabled: nil
        case .paused: tr("mvid.add.paused")
        case .explain(.videosFull(let n)): tr("mvid.err.full", n)
        case .explain(.storageFull): tr("lib.err.storage_full")
        case .explain(.dailyLimit): tr("mvid.err.quota")
        case .explain(.plan(let p)): tr("vclip.reason.plan", (p ?? "pro").capitalized)
        case .explain(.other): tr("mvid.reason.other")
        }
    }
}

public enum VideoAddMenu {
    /// What "Videos" does in the Add menu, from `summary.videos` and the clip capabilities. Adding a video stores it as it is: the day's clip count is NOT a limit here (an account with no cap
    /// must never read "back tomorrow", docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 5b); the server answers anything else per video, in the person's language.
    public static func entry(_ v: VideoLibraryStatus?, readOnly: Bool = false, clipCaps: VideoUploadCapabilities? = nil) -> VideoAddEntry {
        guard let v, v.enabled else { return .hidden }
        if let c = clipCaps, !c.enabled { return .hidden }
        if v.paused || clipCaps?.paused == true { return .paused }
        if readOnly { return .explain(.storageFull) }
        if !v.canAdd {
            if v.limitBytes > 0, v.usedBytes >= v.limitBytes, !(v.limitItems > 0 && v.usedItems >= v.limitItems) { return .explain(.storageFull) }
            if v.limitItems > 0, v.usedItems >= v.limitItems { return .explain(.videosFull(limit: v.limitItems)) }
            return .explain(.other)
        }
        if let c = clipCaps, !c.available, let plan = c.requiresPlan { return .explain(.plan(plan)) }
        return .enabled
    }

    /// The "Add" control: a menu of two when videos are offered, otherwise the old single "Add photos".
    public static func isMenu(_ e: VideoAddEntry) -> Bool { e.showsVideos }
}

// MARK: keep

/// `POST .../library/items`.
public struct KeepRequest: Encodable, Sendable, Equatable {
    public let clip_id: String
    public let taken: String?
    public static func body(clipID: String, taken: String? = nil) -> KeepRequest { KeepRequest(clip_id: clipID, taken: taken?.isEmpty == true ? nil : taken) }
}

public struct KeepResult: Decodable, Sendable, Equatable {
    public enum Status: String, Sendable { case added, duplicate }
    public let status: Status
    public let item: LibraryPhoto
    enum CodingKeys: String, CodingKey { case status, item }
    public init(status: Status, item: LibraryPhoto) { self.status = status; self.item = item }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        status = Status(rawValue: (try? c.decode(String.self, forKey: .status)) ?? "") ?? .added
        item = try c.decode(LibraryPhoto.self, forKey: .item)
    }
}

/// "Keep in my media" for clips of the composer, and the keep step of "Add a video" in Media. One keeper per library; states by the clip's server id.
@MainActor @Observable
public final class LibraryKeeper {
    public enum State: Equatable, Sendable { case keeping, kept(libraryID: String), failed(LibraryAPIError) }
    public private(set) var states: [String: State] = [:]
    @ObservationIgnored private let api: any LibraryAPI
    /// Called once per kept clip with the library item (also for `duplicate`).
    @ObservationIgnored public var onKept: (@MainActor (KeepResult) -> Void)?

    public init(api: any LibraryAPI) { self.api = api }

    public func state(of clipID: String?) -> State? { clipID.flatMap { states[$0] } }
    public func isKept(_ clipID: String?, info: ClipInfo? = nil) -> Bool {
        if info?.kept == true { return true }
        if case .kept? = state(of: clipID) { return true }
        return false
    }

    /// Returns the final state. A clip the server already says is kept is not asked about again.
    @discardableResult public func keep(clipID: String, info: ClipInfo? = nil, taken: String? = nil) async -> State {
        if let info, info.kept { let s = State.kept(libraryID: info.libraryID ?? ""); states[clipID] = s; return s }
        if case .kept? = states[clipID] { return states[clipID]! }
        if case .keeping? = states[clipID] { return .keeping }
        states[clipID] = .keeping
        do {
            let r = try await api.keepClip(clipID: clipID, taken: taken)
            let s = State.kept(libraryID: r.item.id); states[clipID] = s; onKept?(r); return s
        } catch let e as LibraryAPIError { let s = State.failed(e); states[clipID] = s; return s }
        catch { let s = State.failed(.server); states[clipID] = s; return s }
    }

    public func forget(_ clipID: String) { states[clipID] = nil }
    public func reset() { states = [:] }
}

// MARK: labels

public enum DurationFormat {
    /// "0:04" (m:ss, rounded to the nearest second, never 0:00 for a clip that has a length).
    public static func clock(_ seconds: Double?) -> String {
        guard let s = seconds, s > 0 else { return "0:00" }
        let n = max(1, Int(s.rounded()))
        return "\(n / 60):" + String(format: "%02d", n % 60)
    }
    /// "4 seconds" for VoiceOver.
    public static func spoken(_ seconds: Double?) -> String {
        guard let s = seconds, s > 0 else { return tr("mvid.seconds", 0) }
        return tr("mvid.seconds", max(1, Int(s.rounded())))
    }
}

public enum VideoLabels {
    /// "Video, 4 seconds, with sound, 14 July 2024. Waves roll onto a beach." The mute state is only said when the file has sound the person did not keep.
    public static func accessibility(_ p: LibraryPhoto, calendar: Calendar = .current) -> String {
        var parts = [tr("mvid.a11y.video"), DurationFormat.spoken(p.duration)]
        if p.original { /* a video stored as it is: the sound is chosen when it is used in a video */ }
        else if p.sound { parts.append(tr("mvid.a11y.with_sound")) } else if p.hasAudio { parts.append(tr("mvid.a11y.sound_off")) }
        if let d = MediaGrouping.day(of: p, calendar: calendar) { parts.append(MediaGrouping.title(y: d.y, m: d.m, d: d.d, calendar: calendar)) }
        var text = parts.joined(separator: ", ")
        if let place = p.place, !place.isEmpty { text += ", " + place }
        if let d = p.descriptionText, !d.isEmpty { text += ". " + d }
        return text
    }

    /// The speaker mark of a tile when the sound was kept (same as Android). A file without sound shows neither mark.
    public static func showsSoundMark(_ p: LibraryPhoto) -> Bool { p.isVideo && !p.original && p.hasAudio && p.sound }

    /// The muted speaker of a tile: the file has sound the person did not keep.
    public static func showsMutedMark(_ p: LibraryPhoto) -> Bool { p.isVideo && !p.original && p.hasAudio && !p.sound }
}

// MARK: selection, delete, attach

public enum SelectionKinds {
    public struct Split: Equatable, Sendable { public var photos: Int, videos: Int
        public var total: Int { photos + videos }
        public var hasVideos: Bool { videos > 0 } }

    public static func split(_ items: [LibraryPhoto]) -> Split { Split(photos: items.filter { !$0.isVideo }.count, videos: items.filter(\.isVideo).count) }

    public static func split(ids: [String], lookup: [String: LibraryPhoto]) -> Split { split(ids.compactMap { lookup[$0] }) }

    /// "Delete 3 photos and 1 video?" (only the kinds that are there).
    public static func deleteTitle(_ s: Split) -> String {
        let p = s.photos > 0 ? tr("photos.count", s.photos) : nil, v = s.videos > 0 ? tr("mvid.videos.count", s.videos) : nil
        switch (p, v) {
        case let (p?, v?): return tr("mvid.delete.both", p, v)
        case let (p?, nil): return tr("mvid.delete.one", p)
        case let (nil, v?): return tr("mvid.delete.one", v)
        default: return tr("mvid.delete.one", tr("photos.count", 0))
        }
    }

    /// Videos are costly to bring back (they use the day's clips), so a delete that includes one asks first; photos alone keep "Deleted - Undo".
    public static func deleteNeedsConfirm(_ s: Split) -> Bool { s.hasVideos }
}

public enum VideoRoom {
    /// How many library videos fit in one video: the plan's clips per video minus the clips already attached from this phone.
    public static func room(perVideo: Int, attachedClips: Int = 0) -> Int { max(0, perVideo - attachedClips) }
    public enum Verdict: Equatable, Sendable { case none, fits(room: Int), over(room: Int, selected: Int) }
    public static func verdict(videos: Int, perVideo: Int, attachedClips: Int = 0) -> Verdict {
        guard videos > 0 else { return .none }
        let r = room(perVideo: perVideo, attachedClips: attachedClips)
        return videos <= r ? .fits(room: r) : .over(room: r, selected: videos)
    }
    public static func line(_ v: Verdict) -> String? {
        switch v {
        case .none: nil
        case .fits(let r): tr("mvid.room.fits", r)
        case .over(let r, let n): tr("mvid.room.over", r, n)
        }
    }
}

public enum LibraryAttach {
    /// `library_media` of `POST /videos/generate` and `POST /videos/brief`: photos and videos together, in the order chosen, no repeats.
    public static func mediaIDs(_ items: [LibraryPhoto]) -> [String] {
        var seen = Set<String>(); return items.map(\.id).filter { seen.insert($0).inserted }
    }

    /// What a video can hold: the first `maxPhotos` photos and the first `maxVideos` videos, order kept.
    public static func limited(_ items: [LibraryPhoto], maxPhotos: Int = PhotoLimits.maxPhotos, maxVideos: Int) -> [LibraryPhoto] {
        var p = 0, v = 0
        return items.filter { i in
            if i.isVideo { if v < maxVideos { v += 1; return true }; return false }
            if p < maxPhotos { p += 1; return true }; return false
        }
    }

    /// The picker's confirm: "Add 4" or "Add 4 (1 video)".
    public static func addTitle(_ s: SelectionKinds.Split) -> String {
        if s.total == 0 { return tr("attach.add") }
        if s.videos == 0 { return tr("attach.add_dot_n", s.total) }
        return s.videos == 1 ? tr("mvid.add_n_one_video", s.total) : tr("mvid.add_n_videos", s.total, s.videos)
    }
}
