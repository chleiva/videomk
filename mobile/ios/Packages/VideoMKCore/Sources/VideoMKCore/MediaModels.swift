import Foundation

// Models for "My media" (docs/MEDIA_LIBRARY.md, section API). Field names follow the contract exactly.

public struct LibraryPhoto: Codable, Sendable, Equatable, Identifiable, Hashable {
    public let id: String
    public var taken: String?            // "YYYY-MM-DDTHH:MM:SS", local wall-clock time
    public var added: String             // ISO 8601
    public var place: String?
    public var w: Int, h: Int, bytes: Int
    public var thumbURL: URL?
    public var collections: [String]
    public var url: URL?                 // only on GET items/{id}, valid 10 minutes (a video: the stored mp4)
    /// Videos (docs/MEDIA_VIDEOS_2026-11-28.md): `kind` is "photo" or "video" (an old server sends none: a photo). A video has a length in seconds, whether its file has sound and
    /// whether the person kept it, one summary line and (on GET items/{id}) one line per second.
    public var kind: String
    public var duration: Double?
    public var hasAudio: Bool
    public var sound: Bool
    public var descriptionText: String?
    public var lines: [String]
    /// A video stored as it is (raw, `original: true`, docs/MEDIA_VIDEOS_RAW_2026-11-29.md): `duration` is its real length, it carries no sound choice, `url` is the original and
    /// `posterURL` its 720 px poster (both on GET items/{id} only). A video uses only `usedSeconds` of it.
    public var original: Bool
    public var usedSeconds: Int?
    public var posterURL: URL?
    /// R315: a phone video attached to ONE Create (`transient: true`): not in My media. Only such a copy may be deleted from the server when its attachment is removed.
    public var transient = false

    enum CodingKeys: String, CodingKey { case id, taken, added, place, w, h, bytes, thumbURL = "thumb_url", collections, url, kind, duration, hasAudio = "has_audio", sound, descriptionText = "description", lines, original, usedSeconds = "used_seconds", posterURL = "poster_url", transient }

    public init(id: String, taken: String? = nil, added: String = "1970-01-01T00:00:00Z", place: String? = nil, w: Int = 0, h: Int = 0, bytes: Int = 0, thumbURL: URL? = nil, collections: [String] = [], url: URL? = nil,
                kind: String = "photo", duration: Double? = nil, hasAudio: Bool = false, sound: Bool = false, descriptionText: String? = nil, lines: [String] = [],
                original: Bool = false, usedSeconds: Int? = nil, posterURL: URL? = nil) {
        self.id = id; self.taken = taken; self.added = added; self.place = place; self.w = w; self.h = h; self.bytes = bytes; self.thumbURL = thumbURL; self.collections = collections; self.url = url
        self.kind = kind; self.duration = duration; self.hasAudio = hasAudio; self.sound = sound; self.descriptionText = descriptionText; self.lines = lines
        self.original = original; self.usedSeconds = usedSeconds; self.posterURL = posterURL
    }

    public var isVideo: Bool { kind == "video" }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        taken = try c.decodeIfPresent(String.self, forKey: .taken)
        added = try c.decodeIfPresent(String.self, forKey: .added) ?? ""
        place = try c.decodeIfPresent(String.self, forKey: .place)
        w = try c.decodeIfPresent(Int.self, forKey: .w) ?? 0
        h = try c.decodeIfPresent(Int.self, forKey: .h) ?? 0
        bytes = try c.decodeIfPresent(Int.self, forKey: .bytes) ?? 0
        thumbURL = try c.decodeIfPresent(URL.self, forKey: .thumbURL)
        collections = try c.decodeIfPresent([String].self, forKey: .collections) ?? []
        url = try c.decodeIfPresent(URL.self, forKey: .url)
        kind = (try? c.decodeIfPresent(String.self, forKey: .kind)) ?? "photo"
        duration = try? c.decodeIfPresent(Double.self, forKey: .duration)
        hasAudio = (try? c.decodeIfPresent(Bool.self, forKey: .hasAudio)) ?? false
        sound = (try? c.decodeIfPresent(Bool.self, forKey: .sound)) ?? false
        descriptionText = (try? c.decodeIfPresent(String.self, forKey: .descriptionText)).flatMap { $0.isEmpty ? nil : $0 }
        lines = (try? c.decodeIfPresent([String].self, forKey: .lines)) ?? []
        original = (try? c.decodeIfPresent(Bool.self, forKey: .original)) ?? false
        usedSeconds = (try? c.decodeIfPresent(Int.self, forKey: .usedSeconds)).flatMap { $0 }
        posterURL = (try? c.decodeIfPresent(URL.self, forKey: .posterURL)).flatMap { $0 }
        transient = (try? c.decodeIfPresent(Bool.self, forKey: .transient)) ?? false
    }
}

public struct LibraryCollection: Codable, Sendable, Equatable, Identifiable, Hashable {
    public let id: String
    public var name: String
    public var emoji: String?
    public var count: Int
    public var coverID: String?
    public var coverThumbURL: URL?
    /// Made by the organiser (place and month), not by hand.
    public var auto: Bool
    /// What the collection holds by kind (`count` stays the photos). Absent on an older server.
    public var counts: MediaCounts?
    enum CodingKeys: String, CodingKey { case id, name, emoji, count, coverID = "cover_id", coverThumbURL = "cover_thumb_url", auto, counts }
    public init(id: String, name: String, emoji: String? = nil, count: Int = 0, coverID: String? = nil, coverThumbURL: URL? = nil, auto: Bool = false, counts: MediaCounts? = nil) { self.id = id; self.name = name; self.emoji = emoji; self.count = count; self.coverID = coverID; self.coverThumbURL = coverThumbURL; self.auto = auto; self.counts = counts }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id); name = try c.decode(String.self, forKey: .name)
        emoji = try c.decodeIfPresent(String.self, forKey: .emoji); count = try c.decodeIfPresent(Int.self, forKey: .count) ?? 0
        coverID = try c.decodeIfPresent(String.self, forKey: .coverID)
        coverThumbURL = try c.decodeIfPresent(URL.self, forKey: .coverThumbURL)
        auto = try c.decodeIfPresent(Bool.self, forKey: .auto) ?? false
        counts = try? c.decodeIfPresent(MediaCounts.self, forKey: .counts)
    }
}

public struct LibrarySummary: Codable, Sendable, Equatable {
    public struct Year: Codable, Sendable, Equatable { public let year: Int; public let count: Int; public init(year: Int, count: Int) { self.year = year; self.count = count } }
    public struct Place: Codable, Sendable, Equatable { public let name: String; public let country: String?; public let count: Int
        public init(name: String, country: String?, count: Int) { self.name = name; self.country = country; self.count = count } }
    public var plan: String
    public var limitBytes: Int, usedBytes: Int, count: Int
    public var canUpgrade: Bool
    /// True when used > limit (a lapsed plan): uploads are refused, everything else works.
    public var readOnly: Bool
    public var prefs: LibraryPrefs
    public var years: [Year], places: [Place], collections: [LibraryCollection]
    /// What the library holds by kind (`count` stays the photos), and the state of the video side. An older server sends neither: counts are the photos, `videos` is nil (no video UI).
    public var counts: MediaCounts
    public var videos: VideoLibraryStatus?
    enum CodingKeys: String, CodingKey { case plan, limitBytes = "limit_bytes", usedBytes = "used_bytes", count, canUpgrade = "can_upgrade", readOnly = "read_only", prefs, years, places, collections, counts, videos }
    public init(plan: String = "free", limitBytes: Int, usedBytes: Int, count: Int, canUpgrade: Bool = false, readOnly: Bool = false, prefs: LibraryPrefs = LibraryPrefs(), years: [Year] = [], places: [Place] = [], collections: [LibraryCollection] = [], counts: MediaCounts? = nil, videos: VideoLibraryStatus? = nil) {
        self.plan = plan; self.limitBytes = limitBytes; self.usedBytes = usedBytes; self.count = count; self.canUpgrade = canUpgrade; self.readOnly = readOnly; self.prefs = prefs; self.years = years; self.places = places; self.collections = collections
        self.counts = counts ?? MediaCounts(photo: count, video: 0); self.videos = videos
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        plan = try c.decodeIfPresent(String.self, forKey: .plan) ?? "free"
        limitBytes = try c.decode(Int.self, forKey: .limitBytes); usedBytes = try c.decode(Int.self, forKey: .usedBytes)
        count = try c.decodeIfPresent(Int.self, forKey: .count) ?? 0
        canUpgrade = try c.decodeIfPresent(Bool.self, forKey: .canUpgrade) ?? false
        readOnly = try c.decodeIfPresent(Bool.self, forKey: .readOnly) ?? false
        prefs = try c.decodeIfPresent(LibraryPrefs.self, forKey: .prefs) ?? LibraryPrefs()
        years = try c.decodeIfPresent([Year].self, forKey: .years) ?? []
        places = try c.decodeIfPresent([Place].self, forKey: .places) ?? []
        collections = try c.decodeIfPresent([LibraryCollection].self, forKey: .collections) ?? []
        counts = (try? c.decodeIfPresent(MediaCounts.self, forKey: .counts)) ?? MediaCounts(photo: count, video: 0)
        videos = try? c.decodeIfPresent(VideoLibraryStatus.self, forKey: .videos)
    }
}

public struct UploadRequestItem: Codable, Sendable, Equatable {
    public var size: Int
    public var sha256: String
    public var taken: String?
    public var lat: Double?
    public var lon: Double?
    /// R296: where `taken` came from (`exif`) and its zone; optional, left out of the body when absent.
    public var src: String?
    public var tz: String?
    public init(size: Int, sha256: String, taken: String? = nil, lat: Double? = nil, lon: Double? = nil, src: String? = nil, tz: String? = nil) { self.size = size; self.sha256 = sha256; self.taken = taken; self.lat = lat; self.lon = lon; self.src = src; self.tz = tz }
}

public struct UploadSlotResult: Codable, Sendable, Equatable {
    public enum Status: String, Codable, Sendable { case upload, duplicate, noSpace = "no_space", rejected, unknown
        public init(from d: Decoder) throws { self = Status(rawValue: (try? d.singleValueContainer().decode(String.self)) ?? "") ?? .unknown } }
    public let index: Int
    public let status: Status
    public let id: String?
    public let url: URL?
    public let fields: [String: String]?
    public let duplicateOf: String?
    public let reason: String?
    enum CodingKeys: String, CodingKey { case index, status, id, url, fields, duplicateOf = "duplicate_of", reason }
    public init(index: Int, status: Status, id: String? = nil, url: URL? = nil, fields: [String: String]? = nil, duplicateOf: String? = nil, reason: String? = nil) {
        self.index = index; self.status = status; self.id = id; self.url = url; self.fields = fields; self.duplicateOf = duplicateOf; self.reason = reason
    }
}

public struct UploadsResponse: Codable, Sendable, Equatable {
    public let uploads: [UploadSlotResult]
    public let usedBytes: Int, limitBytes: Int
    enum CodingKeys: String, CodingKey { case uploads, usedBytes = "used_bytes", limitBytes = "limit_bytes" }
    public init(uploads: [UploadSlotResult], usedBytes: Int, limitBytes: Int) { self.uploads = uploads; self.usedBytes = usedBytes; self.limitBytes = limitBytes }
}

/// `cursor` is opaque: it is stored and sent back exactly as received.
public struct ItemsPage: Codable, Sendable, Equatable {
    public let items: [LibraryPhoto]
    public let cursor: String?
    /// With `counts=1`: what the view holds by kind (for the All, Photos, Videos chips). Absent on an older server.
    public let counts: MediaCounts?
    public init(items: [LibraryPhoto], cursor: String? = nil, counts: MediaCounts? = nil) { self.items = items; self.cursor = cursor; self.counts = counts }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        items = try c.decode([LibraryPhoto].self, forKey: .items)
        cursor = try c.decodeIfPresent(String.self, forKey: .cursor)
        counts = try? c.decodeIfPresent(MediaCounts.self, forKey: .counts)
    }
}

public struct ItemsFilter: Sendable, Equatable {
    public var from: String?, to: String?, collection: String?, place: String?
    /// ALWAYS sent (`kind=photo|video|all`): an app that sends none gets photos only. The apps default to All.
    public var kind: MediaKind
    /// Asks for `counts` of the view (the first page of a list).
    public var counts: Bool
    public init(from: String? = nil, to: String? = nil, collection: String? = nil, place: String? = nil, kind: MediaKind = .all, counts: Bool = false) { self.from = from; self.to = to; self.collection = collection; self.place = place; self.kind = kind; self.counts = counts }
    /// A stable key for caching a first page.
    public var cacheKey: String { ["t", from, to, collection.map { "c-" + $0 }, place, kind == .all ? nil : "k-" + kind.rawValue].compactMap { $0 }.joined(separator: "|") }
    /// The query items of `GET .../library/items` in a fixed order (`kind` is never left out).
    public func queryItems(limit: Int, cursor: String?) -> [URLQueryItem] {
        var q = [URLQueryItem(name: "limit", value: String(limit)), URLQueryItem(name: "kind", value: kind.rawValue)]
        if counts { q.append(URLQueryItem(name: "counts", value: "1")) }
        if let cursor, !cursor.isEmpty { q.append(URLQueryItem(name: "cursor", value: cursor)) }     // opaque: passed through untouched
        for (k, v) in [("from", from), ("to", to), ("collection", collection), ("place", place)] { if let v, !v.isEmpty { q.append(URLQueryItem(name: k, value: v)) } }
        return q
    }
}

public struct DeleteResult: Codable, Sendable, Equatable {
    public let deleted: Int, usedBytes: Int
    enum CodingKeys: String, CodingKey { case deleted, usedBytes = "used_bytes" }
    public init(deleted: Int, usedBytes: Int) { self.deleted = deleted; self.usedBytes = usedBytes }
}

public struct SearchChip: Codable, Sendable, Equatable, Hashable {
    public let kind: String   // place | date | topic
    public let label: String
    public init(kind: String, label: String) { self.kind = kind; self.label = label }
}

public struct SearchUnderstood: Codable, Sendable, Equatable {
    public var text: String?, from: String?, to: String?
    public var places: [String]
    public var chips: [SearchChip]
    public init(text: String? = nil, from: String? = nil, to: String? = nil, places: [String] = [], chips: [SearchChip] = []) { self.text = text; self.from = from; self.to = to; self.places = places; self.chips = chips }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        text = try c.decodeIfPresent(String.self, forKey: .text); from = try c.decodeIfPresent(String.self, forKey: .from); to = try c.decodeIfPresent(String.self, forKey: .to)
        places = try c.decodeIfPresent([String].self, forKey: .places) ?? []; chips = try c.decodeIfPresent([SearchChip].self, forKey: .chips) ?? []
    }
}

public struct SearchResponse: Codable, Sendable, Equatable {
    public let understood: SearchUnderstood
    public let items: [LibraryPhoto]
    public let mode: String   // timeline | semantic
    /// Timeline mode pages with this opaque cursor; semantic mode (by relevance, at most 100) has none.
    public let cursor: String?
    /// What the question matched by kind (`exact` false when it is an estimate), for the chips. Absent on an older server.
    public let counts: MediaCounts?
    public init(understood: SearchUnderstood, items: [LibraryPhoto], mode: String = "timeline", cursor: String? = nil, counts: MediaCounts? = nil) { self.understood = understood; self.items = items; self.mode = mode; self.cursor = cursor; self.counts = counts }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        understood = try c.decode(SearchUnderstood.self, forKey: .understood)
        items = try c.decode([LibraryPhoto].self, forKey: .items)
        mode = try c.decode(String.self, forKey: .mode)
        cursor = try c.decodeIfPresent(String.self, forKey: .cursor)
        counts = try? c.decodeIfPresent(MediaCounts.self, forKey: .counts)
    }
}

/// Everything the library calls can fail with. `storageFull` is the 402 "nothing at all fits". The video cases are the answers of `POST .../library/items` (keep a clip) and
/// of the clip calls; each carries the server's own sentence (in the person's language) which wins over the app's fallback.
public enum LibraryAPIError: Error, Equatable, Sendable {
    case unauthorized, notFound, conflict, tooLarge, network, server
    case invalid(String)
    case rateLimited(retryAfter: Int?)
    case storageFull(usedBytes: Int, limitBytes: Int)
    /// 402 `library_videos_full`: the plan's video count (or video bytes) is reached.
    case videosFull(message: String?, limitItems: Int, usedItems: Int, requiresPlan: String?)
    /// 503 `video_upload_paused`: the kill switch.
    case videoPaused(String?)
    /// 403 `video_upload_plan`: videos are not part of this plan.
    case videoPlan(String?)
    /// 429 `video_upload_quota`: today's clips are used.
    case videoQuota(String?)
    /// 400 `clip_not_ready`: the clip expired or was never ready.
    case clipNotReady
    /// 502 `keep_failed`: try again.
    case keepFailed
    /// A raw video the server does not take, or could not finish (docs/MEDIA_VIDEOS_RAW_2026-11-29.md): `unsupported_type`, `unsupported`, `unfinished`, `too_big`, `library_video_adds`
    /// (the abuse ceiling of a day), `check_failed`. Each carries the server's own sentence (in the person's language).
    case rawRefused(code: String, message: String?)

    public var message: String {
        switch self {
        case .unauthorized: tr("err.session_expired")
        case .notFound: tr("lib.err.not_found")
        case .conflict: tr("lib.err.conflict")
        case .tooLarge: tr("lib.err.too_large")
        case .network: tr("lib.err.offline")
        case .server: tr("err.server")
        case .invalid(let m): m
        case .rateLimited: tr("lib.err.rate_limited")
        case .storageFull: tr("lib.err.storage_full")
        case .videosFull(let m, let limit, _, _): Self.nonEmpty(m) ?? tr("mvid.err.full", limit)
        case .videoPaused(let m): Self.nonEmpty(m) ?? tr("mvid.err.paused")
        case .videoPlan(let m): Self.nonEmpty(m) ?? tr("mvid.err.plan")
        case .videoQuota(let m): Self.nonEmpty(m) ?? tr("mvid.err.quota")
        case .clipNotReady: tr("mvid.err.not_ready")
        case .keepFailed: tr("mvid.err.keep_failed")
        case .rawRefused(_, let m): Self.nonEmpty(m) ?? tr("mvid.err.generic")
        }
    }

    private static func nonEmpty(_ s: String?) -> String? { s.flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 } }

    /// True for an answer that is a limit or a pause (a calm line, never an alarm), and says nothing is wrong with the clip.
    public var isVideoLimit: Bool { switch self { case .videosFull, .videoPaused, .videoPlan, .videoQuota, .storageFull: true; default: false } }
    /// "Try again" makes sense (nothing about the clip or the plan stands in the way).
    public var canRetry: Bool { switch self { case .network, .keepFailed, .server: true; case .rawRefused(let code, _): code == "check_failed"; default: false } }

    /// The one place that turns a library answer (status, JSON body, Retry-After) into an error. The `code` of the body picks the video cases; every other status keeps its old meaning.
    public static func map(status: Int, body: Data, retryAfter: Int? = nil) -> LibraryAPIError {
        struct Body: Decodable {
            let code: String?, message: String?, requires_plan: String?
            let used_bytes: Int?, limit_bytes: Int?, limit_items: Int?, used_items: Int?
        }
        let b = try? JSONDecoder().decode(Body.self, from: body)
        switch (status, b?.code) {
        case (_, "unsupported_type"), (_, "unsupported"), (_, "unfinished"), (_, "too_big"), (_, "library_video_adds"), (_, "check_failed"): return .rawRefused(code: b?.code ?? "", message: b?.message)
        case (402, "library_videos_full"): return .videosFull(message: b?.message, limitItems: b?.limit_items ?? 0, usedItems: b?.used_items ?? 0, requiresPlan: b?.requires_plan)
        case (402, _): return .storageFull(usedBytes: b?.used_bytes ?? 0, limitBytes: b?.limit_bytes ?? 0)
        case (403, "video_upload_plan"): return .videoPlan(b?.message)
        case (503, "video_upload_paused"): return .videoPaused(b?.message)
        case (429, "video_upload_quota"): return .videoQuota(b?.message)
        case (400, "clip_not_ready"): return .clipNotReady
        case (502, "keep_failed"): return .keepFailed
        case (400, _): return .invalid(b?.message ?? tr("lib.err.invalid"))
        case (401, _), (403, _): return .unauthorized
        case (404, _): return .notFound
        case (409, _): return .conflict
        case (413, _): return .tooLarge
        case (429, _): return .rateLimited(retryAfter: retryAfter)
        default: return .server
        }
    }
}

/// What the apps do after an upload (account preference on the server).
public enum OrganizePref: String, Codable, Sendable, CaseIterable, Equatable {
    case ask, always, never
    public var title: String { tr("organize_pref." + rawValue) }
    public init(from decoder: Decoder) throws { self = OrganizePref(rawValue: (try? decoder.singleValueContainer().decode(String.self)) ?? "") ?? .ask }
    /// The sheet's switch: on is Always, off is Ask (the switch is hidden for Never).
    public var switchIsOn: Bool { self == .always }
    public static func fromSwitch(_ on: Bool) -> OrganizePref { on ? .always : .ask }
}

public struct LibraryPrefs: Codable, Sendable, Equatable {
    public var organize: OrganizePref
    public init(organize: OrganizePref = .ask) { self.organize = organize }
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        organize = (try? c.decodeIfPresent(OrganizePref.self, forKey: .organize)) ?? .ask
    }
}

public struct OrganizeGroup: Codable, Sendable, Equatable, Identifiable {
    public let name: String
    public let count: Int
    public let existing: Bool
    public let sampleIDs: [String]
    public var id: String { name }
    enum CodingKeys: String, CodingKey { case name, count, existing, sampleIDs = "sample_ids" }
    public init(name: String, count: Int, existing: Bool = false, sampleIDs: [String] = []) { self.name = name; self.count = count; self.existing = existing; self.sampleIDs = sampleIDs }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        name = try c.decode(String.self, forKey: .name); count = try c.decodeIfPresent(Int.self, forKey: .count) ?? 0
        existing = try c.decodeIfPresent(Bool.self, forKey: .existing) ?? false; sampleIDs = try c.decodeIfPresent([String].self, forKey: .sampleIDs) ?? []
    }
}

public struct OrganizePreview: Codable, Sendable, Equatable {
    public let total: Int, organized: Int, skipped: Int
    public let home: String?
    public let groups: [OrganizeGroup]
    public init(total: Int, organized: Int, skipped: Int, home: String? = nil, groups: [OrganizeGroup]) { self.total = total; self.organized = organized; self.skipped = skipped; self.home = home; self.groups = groups }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        total = try c.decodeIfPresent(Int.self, forKey: .total) ?? 0; organized = try c.decodeIfPresent(Int.self, forKey: .organized) ?? 0
        skipped = try c.decodeIfPresent(Int.self, forKey: .skipped) ?? 0; home = try c.decodeIfPresent(String.self, forKey: .home)
        groups = try c.decodeIfPresent([OrganizeGroup].self, forKey: .groups) ?? []
    }
}

public struct OrganizeApplyResult: Codable, Sendable, Equatable {
    public let applied: Int, remaining: Int
    public let created: Int, updated: Int, skipped: Int
    public let collectionID: String?
    enum CodingKeys: String, CodingKey { case applied, remaining, created, updated, skipped, collectionID = "collection_id" }
    public init(applied: Int, remaining: Int, created: Int = 0, updated: Int = 0, skipped: Int = 0, collectionID: String? = nil) { self.applied = applied; self.remaining = remaining; self.created = created; self.updated = updated; self.skipped = skipped; self.collectionID = collectionID }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        applied = try c.decodeIfPresent(Int.self, forKey: .applied) ?? 0; remaining = try c.decodeIfPresent(Int.self, forKey: .remaining) ?? 0
        created = try c.decodeIfPresent(Int.self, forKey: .created) ?? 0; updated = try c.decodeIfPresent(Int.self, forKey: .updated) ?? 0
        skipped = try c.decodeIfPresent(Int.self, forKey: .skipped) ?? 0; collectionID = try c.decodeIfPresent(String.self, forKey: .collectionID)
    }
}
