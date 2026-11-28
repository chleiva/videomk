import Foundation
import Observation

// Videos in My media (R185, docs/MEDIA_VIDEOS_2026-11-28.md). A library video is a Create clip that was kept: the pipeline (pick, cut of the first 5 seconds on the phone,
// the sound question, upload, preparing) is the clip pipeline (`ClipsModel`); `POST /library/items {clip_id}` then moves the READY clip into the library.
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
    enum CodingKeys: String, CodingKey { case enabled, paused, limitItems = "limit_items", usedItems = "used_items", limitBytes = "limit_bytes", usedBytes = "used_bytes", canAdd = "can_add" }
    public init(enabled: Bool = true, paused: Bool = false, limitItems: Int = 10, usedItems: Int = 0, limitBytes: Int = 100_000_000, usedBytes: Int = 0, canAdd: Bool = true) {
        self.enabled = enabled; self.paused = paused; self.limitItems = limitItems; self.usedItems = usedItems; self.limitBytes = limitBytes; self.usedBytes = usedBytes; self.canAdd = canAdd
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        func int(_ k: CodingKeys) -> Int { (try? c.decodeIfPresent(Int.self, forKey: k)) ?? 0 }
        func flag(_ k: CodingKeys, _ dflt: Bool) -> Bool { (try? c.decodeIfPresent(Bool.self, forKey: k)) ?? dflt }
        self.init(enabled: flag(.enabled, false), paused: flag(.paused, false), limitItems: int(.limitItems), usedItems: int(.usedItems), limitBytes: int(.limitBytes), usedBytes: int(.usedBytes), canAdd: flag(.canAdd, false))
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
    public enum Reason: Sendable, Equatable { case videosFull(limit: Int), storageFull, dailyLimit }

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
        }
    }
}

public enum VideoAddMenu {
    /// What "Videos" does in the Add menu. `clipCaps` (the Create capabilities' clip block, same kill switch and daily count) is optional: when it is missing only the summary decides.
    public static func entry(_ v: VideoLibraryStatus?, readOnly: Bool = false, clipCaps: VideoUploadCapabilities? = nil, leftToday: Int? = nil) -> VideoAddEntry {
        guard let v, v.enabled else { return .hidden }
        if let c = clipCaps, !c.enabled { return .hidden }
        if v.paused || clipCaps?.paused == true { return .paused }
        if readOnly { return .explain(.storageFull) }
        if !v.canAdd {
            if v.limitBytes > 0, v.usedBytes >= v.limitBytes, !(v.limitItems > 0 && v.usedItems >= v.limitItems) { return .explain(.storageFull) }
            return .explain(.videosFull(limit: v.limitItems))
        }
        if let c = clipCaps, c.clipsPerDay > 0, (leftToday ?? c.clipsLeftToday) <= 0 { return .explain(.dailyLimit) }
        return .enabled
    }

    /// The "Add" control: a menu of two when videos are offered, otherwise the old single "Add photos".
    public static func isMenu(_ e: VideoAddEntry) -> Bool { e.showsVideos }

    /// Library caps for the media-adding `ClipsModel`: a library video is not limited by the clips a video holds, only by the day and the library.
    public static func clipCapsForLibrary(_ c: VideoUploadCapabilities) -> VideoUploadCapabilities {
        var out = c; out.clipsPerVideo = 50; return out
    }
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

// MARK: adding a video in Media

/// What one tile of "Adding" shows.
public enum AddingState: Sendable, Equatable {
    /// Bytes are moving: a ring with the percent (0...1).
    case uploading(Double)
    /// Cutting, waiting for a place, preparing on the server, saving into the library: one word, "Adding", with a calm shimmer.
    case preparing
    case done
    /// A calm retry mark; `line` is the one sentence for the sheet.
    case failed(line: String, canRetry: Bool, isLimit: Bool)

    public var isFailed: Bool { if case .failed = self { true } else { false } }
    public var isFinished: Bool { self == .done }

    public static func of(_ e: ClipEntry, keep: LibraryKeeper.State?) -> AddingState {
        switch e.phase {
        case .uploading(let f): return .uploading(f)
        case .inspecting, .askSound, .preparing, .queued, .analysing: return .preparing
        case .failed(let f):
            if f.problem == .stalled { return .preparing }        // slow, not wrong: it keeps waiting
            return .failed(line: failureLine(f), canRetry: f.problem.canRetry, isLimit: [.dailyLimit, .paused, .plan].contains(f.problem))
        case .ready:
            switch keep {
            case nil, .keeping?: return .preparing
            case .kept?: return .done
            case .failed(let err)?: return .failed(line: err.isVideoLimit || err == .clipNotReady ? err.message : tr("mvid.err.generic"), canRetry: err.canRetry, isLimit: err.isVideoLimit)
            }
        }
    }

    /// "We could not add this video. Try again, or choose another." for what a person cannot fix; a limit or a pause says itself.
    public static func failureLine(_ f: ClipFailure) -> String {
        switch f.problem {
        case .dailyLimit: tr("mvid.err.quota")
        case .paused: tr("mvid.err.paused")
        case .plan, .tooLarge, .tooLong, .badFile: f.body()
        case .offline: tr("vclip.err.network.body")
        default: tr("mvid.err.generic")
        }
    }
}

public enum AddingSummary {
    /// The polite line for VoiceOver ("Adding 2 videos"); nil when nothing is going on. A finished batch says "Added".
    public static func announcement(_ states: [AddingState]) -> String? {
        guard !states.isEmpty else { return nil }
        let working = states.filter { if case .uploading = $0 { true } else if $0 == .preparing { true } else { false } }.count
        if working > 0 { return tr("mvid.adding.a11y", working) }
        if states.allSatisfy(\.isFinished) { return tr("mvid.added.a11y") }
        return nil
    }
    /// The header over the tiles ("Adding 2 videos").
    public static func title(count: Int) -> String { tr("mvid.adding.title", count) }
}

/// The Add-a-video pipeline of the Media tab: a `ClipsModel` (pick, cut, sound question, upload, prepare) whose READY clips are kept in the library at once.
@MainActor @Observable
public final class LibraryVideoAdder {
    public let clips: ClipsModel
    public let keeper: LibraryKeeper
    @ObservationIgnored private var kept: Set<String> = []

    public init(clips: ClipsModel, api: any LibraryAPI) {
        self.clips = clips
        keeper = LibraryKeeper(api: api)
        clips.onReady = { [weak self] e in self?.ready(e) }
    }

    public var entries: [ClipEntry] { clips.entries }
    public func state(of e: ClipEntry) -> AddingState { AddingState.of(e, keep: keeper.state(of: e.serverID)) }
    public var states: [AddingState] { entries.map(state(of:)) }
    public var isBusy: Bool { states.contains { !$0.isFailed && !$0.isFinished } }

    private func ready(_ e: ClipEntry) {
        guard let sid = e.serverID else { return }
        Task { _ = await keeper.keep(clipID: sid, info: e.info) }
    }

    /// "Try again" on a tile: a failed keep asks again; a failed clip runs again.
    public func retry(_ id: String) {
        guard let e = clips.entries.first(where: { $0.id == id }) else { return }
        if e.isReady, let sid = e.serverID, case .failed(let err)? = keeper.state(of: sid), err.canRetry { keeper.forget(sid); ready(e); return }
        clips.retry(id)
    }

    /// Tiles that are finished (kept) leave the strip once the grid lists them; the server keeps its record (the library owns it). Returns the library ids that were kept.
    @discardableResult public func settleKept() -> [String] {
        var out: [String] = []
        for e in clips.entries where e.isReady {
            if case .kept(let lib)? = keeper.state(of: e.serverID) { out.append(lib); clips.forget(e.id) } else if e.info?.kept == true { out.append(e.info?.libraryID ?? ""); clips.forget(e.id) }
        }
        return out
    }

    public func remove(_ id: String) { clips.remove(id) }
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
        if p.sound { parts.append(tr("mvid.a11y.with_sound")) } else if p.hasAudio { parts.append(tr("mvid.a11y.sound_off")) }
        if let d = MediaGrouping.day(of: p, calendar: calendar) { parts.append(MediaGrouping.title(y: d.y, m: d.m, d: d.d, calendar: calendar)) }
        var text = parts.joined(separator: ", ")
        if let place = p.place, !place.isEmpty { text += ", " + place }
        if let d = p.descriptionText, !d.isEmpty { text += ". " + d }
        return text
    }

    /// The speaker mark of a tile when the sound was kept (same as Android). A file without sound shows neither mark.
    public static func showsSoundMark(_ p: LibraryPhoto) -> Bool { p.isVideo && p.hasAudio && p.sound }

    /// The muted speaker of a tile: the file has sound the person did not keep.
    public static func showsMutedMark(_ p: LibraryPhoto) -> Bool { p.isVideo && p.hasAudio && !p.sound }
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
