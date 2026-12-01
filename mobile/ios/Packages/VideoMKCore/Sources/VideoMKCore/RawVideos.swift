import Foundation

// Raw videos in My media (R186, docs/MEDIA_VIDEOS_RAW_2026-11-29.md). The library stores a video exactly as the person has it, like a photo: adding asks nothing (no cut, no sound
// question, no 5 seconds). The calls (all under `/users/{me}/library`):
//  - `POST /items {items: [{size_bytes, content_type, sha256?, taken?}]}` (up to 50): one answer per item (a bulk is never all-or-nothing);
//  - upload: one presigned POST (up to 100 MB) or presigned PUT parts (32 MiB, 64 MiB above 2 GiB: the slot's `part_size` always decides) whose `ETag` is kept;
//  - `POST /items/{id} {parts?}`: the file has arrived (also the retry of a failed one);
//  - `GET /items?ids=a,b,c`: the poll of up to 50 videos in one call, every 2 seconds.
// Wording rule: nothing a person can see or VoiceOver reads says check, scan, verify, safe, safety or review. A refused video is "We could not add this video".

public enum RawVideoRules {
    /// One slot request and one poll take at most this many videos.
    public static let batch = 50
    /// Videos at or under this size are hashed on the phone (the server then knows a duplicate before any byte is sent); bigger ones are fingerprinted by the server.
    public static let hashLimitBytes = 150 * 1024 * 1024
    /// Videos sent at the same time (one part at a time for each).
    public static let parallel = 3
    public static let pollSeconds = 2.0
    /// A video the server has been working on for this long is offered again with Try again.
    public static let processingGiveUp = 30.0 * 60
    /// The upload links last two hours; one this old is asked for again (same hash: same id, `parts_done`).
    public static let linkFresh = 100.0 * 60
    /// R216: the largest file (20 GB: a 16 minute 4K 60 fps phone video is 10 to 11 GB) and the longest video until `summary.videos` says otherwise (the server's own numbers win): 4K 60 fps phone videos are about 400 MB a minute.
    public static let defaultMaxFileBytes = 20_000_000_000
    public static let defaultMaxSeconds = 14_400
    /// How many times a video asks for fresh links after the old ones expired (a 20 GB upload on a slow line takes hours; the links last two).
    public static let maxReslots = 4
    /// A part or POST at least this big says something true about the line's speed.
    public static let speedSampleBytes = 8 << 20

    /// The refusal of a pick above the largest size, before any byte or call: "This video is 24.8 GB. The most we can add is 20 GB."
    public static func tooBigText(size: Int, max: Int) -> String { tr("mvid.raw.err.too_big_size", RawUploadAdvice.sizeText(size), RawUploadAdvice.sizeText(max)) }

    private static let extTypes = ["mp4": "video/mp4", "m4v": "video/x-m4v", "mov": "video/quicktime", "qt": "video/quicktime", "webm": "video/webm"]

    /// The types the server takes. The phone's own word for the type is sent as it is when it is not one of these (the server answers `unsupported_type` in the person's language).
    public static func contentType(mime: String?, ext: String?) -> String {
        let m = (mime ?? "").split(separator: ";").first.map { $0.trimmingCharacters(in: .whitespaces).lowercased() } ?? ""
        if m.hasPrefix("video/"), m != "video/*" { return m }
        if let ext, let t = extTypes[ext.lowercased()] { return t }
        return m.isEmpty ? "video/mp4" : m
    }
}

/// One video to add: the facts the slot needs. `taken` is local wall-clock "YYYY-MM-DDTHH:MM:SS" when the phone knows it; R296: `tz` is its UTC offset ("+02:00", the one the phone wrote beside the creation
/// date, else the phone's zone at that date) and `src` where it came from (none for a time read from the container: see `CaptureTime`). All optional.
public struct RawInit: Encodable, Sendable, Equatable {
    public let sizeBytes: Int
    public let contentType: String
    public let sha256: String?
    public let taken: String?
    public let src: String?
    public let tz: String?
    /// R352: the approximate place of the original (2 decimals), when the person's location switch is on.
    public let lat: Double?
    public let lon: Double?
    /// R315 (Android R253): a phone video for ONE Create (`transient: true`): not shown in My media, its own counter on the server, removed some days after its last use. Sent only when true.
    public let transient: Bool
    public init(sizeBytes: Int, contentType: String, sha256: String? = nil, taken: String? = nil, src: String? = nil, tz: String? = nil, transient: Bool = false, lat: Double? = nil, lon: Double? = nil) { self.lat = lat; self.lon = lon; self.sizeBytes = sizeBytes; self.contentType = contentType; self.sha256 = sha256; self.taken = taken; self.src = src; self.tz = tz; self.transient = transient }
    enum CodingKeys: String, CodingKey { case sizeBytes = "size_bytes", contentType = "content_type", sha256, taken, src, tz, transient, lat, lon }
    public func encode(to e: Encoder) throws {
        var c = e.container(keyedBy: CodingKeys.self)
        try c.encode(sizeBytes, forKey: .sizeBytes); try c.encode(contentType, forKey: .contentType)
        if let sha256, !sha256.isEmpty { try c.encode(sha256, forKey: .sha256) }
        if let taken, !taken.isEmpty {
            try c.encode(taken, forKey: .taken)
            if let src, !src.isEmpty { try c.encode(src, forKey: .src) }
            if let tz, !tz.isEmpty { try c.encode(tz, forKey: .tz) }     // a source or a zone with no time says nothing
        }
        if let lat, let lon { try c.encode(lat, forKey: .lat); try c.encode(lon, forKey: .lon) }
        if transient { try c.encode(true, forKey: .transient) }
    }
}

public struct RawPartLink: Codable, Sendable, Equatable {
    public let n: Int
    public let url: String
    public let bytes: Int
    public init(n: Int, url: String, bytes: Int) { self.n = n; self.url = url; self.bytes = bytes }
}

/// How the bytes go up: one presigned POST (the file is the last form part) or numbered presigned PUT parts.
public enum RawPlan: Codable, Sendable, Equatable {
    case post(url: String, fields: [String: String])
    case multipart(partSize: Int, parts: [RawPartLink])

    enum CodingKeys: String, CodingKey { case type, url, fields, partSize = "part_size", parts }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        switch try c.decode(String.self, forKey: .type) {
        case "post": self = .post(url: try c.decode(String.self, forKey: .url), fields: (try? c.decode([String: String].self, forKey: .fields)) ?? [:])
        default: self = .multipart(partSize: try c.decode(Int.self, forKey: .partSize), parts: try c.decode([RawPartLink].self, forKey: .parts))
        }
    }
    public func encode(to e: Encoder) throws {
        var c = e.container(keyedBy: CodingKeys.self)
        switch self {
        case .post(let url, let fields): try c.encode("post", forKey: .type); try c.encode(url, forKey: .url); try c.encode(fields, forKey: .fields)
        case .multipart(let size, let parts): try c.encode("multipart", forKey: .type); try c.encode(size, forKey: .partSize); try c.encode(parts, forKey: .parts)
        }
    }

    /// `upload` of a slot answer; nil when it is not one this app understands.
    static func parse(_ u: [String: Any]) -> RawPlan? {
        switch u["type"] as? String {
        case "post":
            guard let url = u["url"] as? String else { return nil }
            return .post(url: url, fields: (u["fields"] as? [String: Any])?.compactMapValues { $0 as? String } ?? [:])
        case "multipart":
            let size = Self.int(u["part_size"]) ?? 0
            let parts = (u["parts"] as? [[String: Any]] ?? []).compactMap { p -> RawPartLink? in
                guard let n = Self.int(p["n"]), let url = p["url"] as? String else { return nil }
                return RawPartLink(n: n, url: url, bytes: Self.int(p["bytes"]) ?? 0)
            }.sorted { $0.n < $1.n }
            return size > 0 && !parts.isEmpty ? .multipart(partSize: size, parts: parts) : nil
        default: return nil
        }
    }
    static func int(_ v: Any?) -> Int? { (v as? Int) ?? (v as? Double).map { Int($0) } ?? (v as? NSNumber)?.intValue }
}

/// The answer for one item of a slot request.
public enum RawSlot: Sendable, Equatable {
    /// `done`: parts that already arrived (part number -> ETag), so an interrupted upload resumes.
    case upload(id: String, plan: RawPlan, done: [Int: String])
    /// The same file is already in the library: nothing to send.
    case duplicate(LibraryPhoto?)
    /// The same file was sent before and the server is working on it.
    case processing(id: String)
    /// The same file was sent before and the server could not finish: ask it to finish again.
    case failed(id: String)
    /// This item was refused, with the library's own code and sentence (in the person's language).
    case refused(code: String, message: String?)

    public static func parse(_ o: [String: Any]) -> RawSlot {
        switch o["status"] as? String {
        case "upload":
            guard let id = o["id"] as? String, let plan = (o["upload"] as? [String: Any]).flatMap(RawPlan.parse) else { return .refused(code: "bad_request", message: nil) }
            var done: [Int: String] = [:]
            for p in o["parts_done"] as? [[String: Any]] ?? [] { if let n = RawPlan.int(p["n"]), let e = p["etag"] as? String { done[n] = e } }
            return .upload(id: id, plan: plan, done: done)
        case "duplicate": return .duplicate(RawPoll.item(o["item"]))
        case "processing": return (o["id"] as? String).map { .processing(id: $0) } ?? .refused(code: "bad_request", message: nil)
        case "failed": return (o["id"] as? String).map { .failed(id: $0) } ?? .refused(code: "bad_request", message: nil)
        default:
            let m = (o["message"] as? String).flatMap { $0.trimmingCharacters(in: .whitespaces).isEmpty ? nil : $0 }
            return .refused(code: o["code"] as? String ?? "bad_request", message: m)
        }
    }
}

/// The answer to "fresh links for this slot": the new instructions with what already arrived, or (the slot is not waiting for bytes any more) the state it is in.
public enum RawLinks: Sendable, Equatable {
    case upload(plan: RawPlan, done: [Int: String])
    case state(RawPoll)

    public static func parse(_ o: [String: Any], id: String) -> RawLinks {
        if o["status"] as? String == "upload", case .upload(_, let plan, let done) = RawSlot.parse(o) { return .upload(plan: plan, done: done) }
        let p = RawPoll.parse(o)
        return .state(p.id.isEmpty ? RawPoll(id: id, status: p.status, item: p.item, code: p.code, message: p.message) : p)
    }
}

public enum RawStatus: String, Sendable, Equatable {
    case uploading, processing, ready, failed, rejected, duplicate, notFound = "not_found", error
    public init(wire: String?) { self = RawStatus(rawValue: wire ?? "") ?? .error }
}

/// The state of one video on the server: from the poll, or from the call that says the file has arrived.
public struct RawPoll: Sendable, Equatable {
    public let id: String
    public let status: RawStatus
    public let item: LibraryPhoto?
    public let code: String?
    public let message: String?
    public init(id: String, status: RawStatus, item: LibraryPhoto? = nil, code: String? = nil, message: String? = nil) { self.id = id; self.status = status; self.item = item; self.code = code; self.message = message }

    public static func parse(_ o: [String: Any]) -> RawPoll {
        RawPoll(id: o["id"] as? String ?? "", status: RawStatus(wire: o["status"] as? String), item: item(o["item"]), code: o["code"] as? String,
                message: (o["message"] as? String).flatMap { $0.trimmingCharacters(in: .whitespaces).isEmpty ? nil : $0 })
    }

    static func item(_ any: Any?) -> LibraryPhoto? {
        guard let any, JSONSerialization.isValidJSONObject(any), let d = try? JSONSerialization.data(withJSONObject: any) else { return nil }
        return try? JSONDecoder().decode(LibraryPhoto.self, from: d)
    }
}

/// A part that was sent: the `ETag` header storage answered.
public struct RawPart: Sendable, Equatable { public let n: Int; public let etag: String
    public init(n: Int, etag: String) { self.n = n; self.etag = etag } }

public enum RawRequests {
    public static func initBody(_ items: [RawInit]) -> [String: Any] {
        ["items": items.map { i -> [String: Any] in
            var o: [String: Any] = ["size_bytes": i.sizeBytes, "content_type": i.contentType]
            if let s = i.sha256, !s.isEmpty { o["sha256"] = s }
            if let t = i.taken, !t.isEmpty {
                o["taken"] = t
                if let s = i.src, !s.isEmpty { o["src"] = s }
                if let z = i.tz, !z.isEmpty { o["tz"] = z }
            }
            if let la = i.lat, let lo = i.lon { o["lat"] = la; o["lon"] = lo }
            if i.transient { o["transient"] = true }
            return o
        }]
    }
    public static func completeBody(_ parts: [RawPart]) -> [String: Any] {
        parts.isEmpty ? [:] : ["parts": parts.sorted { $0.n < $1.n }.map { ["n": $0.n, "etag": $0.etag] as [String: Any] }]
    }
    public static func pollIDs(_ ids: [String]) -> String { ids.joined(separator: ",") }
    /// `POST items/{id}` that asks for fresh links instead of completing the upload.
    public static func linksBody() -> [String: Any] { ["links": true] }
}

// MARK: failures

/// What stopped a video from being added, in the app's calm words. `retry`: Try again can help; otherwise only Remove is offered.
public enum RawProblem: String, Codable, Sendable, Equatable {
    case unsupported, tooBig, full, storageFull, plan, paused, daily
    /// R315: longer than the most the server can use (`whole_file_limits.max_seconds`).
    case tooLong
    /// R315: too many whole videos waiting to be used (`transient_full`, the account's own counter): it clears once a video made from them is done.
    case transientFull
    /// The connection was lost: it carries on from where it stopped.
    case offline
    /// The bytes did not get there.
    case upload
    /// They got there, but the server could not finish: the same file is finished again.
    case server
    /// The server does not take this video (no reason is given).
    case rejected
    /// The file is no longer on the phone.
    case fileGone
    case other

    public var retry: Bool { switch self { case .unsupported, .tooBig, .tooLong, .plan, .rejected, .fileGone: false; default: true } }

    /// The library's own `code` of a refused item.
    public static func of(code: String?) -> RawProblem {
        switch code {
        case "unsupported_type", "bad_request", "unsupported", "unfinished": .unsupported
        case "too_big": .tooBig
        case "too_long": .tooLong
        case "transient_full": .transientFull
        case "library_videos_full": .full
        case "storage_full": .storageFull
        case "library_video_adds": .daily
        case "video_upload_paused": .paused
        case "video_upload_plan": .plan
        case "check_failed": .server
        default: .other
        }
    }

    public static func of(error e: Error) -> RawProblem {
        switch e as? LibraryAPIError {
        case .network?: .offline
        case .storageFull?: .storageFull
        case .videoPlan?: .plan
        case .videoQuota?: .daily
        case .videosFull?: .full
        case .videoPaused?: .paused
        case .rawRefused(let code, _)?: of(code: code)
        default: .other
        }
    }
}

public struct RawFailure: Codable, Sendable, Equatable {
    public let problem: RawProblem
    public let serverText: String?
    public init(_ problem: RawProblem, serverText: String? = nil) { self.problem = problem; self.serverText = serverText }

    /// What the library said, when it said it (in the person's language).
    public static func of(error e: Error) -> RawFailure {
        let text: String?
        switch e as? LibraryAPIError {
        case .videoPlan(let m)?, .videoQuota(let m)?, .videosFull(let m, _, _, _)?, .rawRefused(_, let m)?: text = m
        default: text = nil
        }
        return RawFailure(.of(error: e), serverText: text)
    }

    private var server: String? { serverText.flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 } }

    /// The server writes the limits (in the person's language); everything else is the app's own words.
    public var text: String {
        switch problem {
        case .unsupported: server ?? tr("mvid.raw.err.unsupported")
        case .tooBig: server ?? tr("mvid.raw.err.too_big")
        case .tooLong: server ?? tr("cx.wf.too_long_plain")
        case .transientFull: server ?? tr("cx.wf.transient_full")
        case .full: server ?? tr("mvid.raw.err.full")
        case .storageFull: tr("lib.err.storage_full")
        case .plan: server ?? tr("mvid.err.plan")
        case .paused: tr("mvid.err.paused")
        case .daily: server ?? tr("mvid.raw.err.daily")
        case .offline: tr("mvid.raw.err.offline")
        case .upload: tr("mvid.raw.err.upload")
        case .server: tr("mvid.raw.err.server")
        case .rejected: server ?? tr("mvid.err.generic")
        case .fileGone: tr("mvid.raw.err.gone")
        case .other: tr("mvid.err.generic")
        }
    }
}

// MARK: one video on its way

public enum RawPhase: String, Codable, Sendable, Equatable {
    /// Queued (no link yet), or has its link and waits for a place.
    case waiting
    /// Bytes are moving: a determinate ring.
    case uploading
    /// Everything arrived; the server is finishing (the tile settles by itself).
    case processing
    case ready, duplicate, failed
    public var isActive: Bool { self == .waiting || self == .uploading || self == .processing }
}

/// One video on its way into My media. `file` is the private copy the picker made inside the queue's folder (read again for every part). The slot (`plan`, `etags`, `serverID`)
/// is kept so a restart or a lost connection carries on from the last part that arrived. `item` (memory only) is the library's video once it is ready.
public struct RawItem: Codable, Sendable, Equatable, Identifiable {
    public let id: String
    public let file: String
    public var size: Int
    public var mime: String
    public var taken: String?
    /// R296: where `taken` came from (none for a container time) and its zone; optional, an older saved queue has neither.
    public var src: String?
    public var tz: String?
    /// R352: the approximate place read from the original; an older saved queue has none.
    public var lat: Double?
    public var lon: Double?
    public var sha: String?
    public var duration: Double?
    /// File name of the phone's own poster (a small JPEG in the queue's folder).
    public var posterFile: String?
    public var hasAudio = false
    public var phase: RawPhase = .waiting
    public var serverID: String?
    public var plan: RawPlan?
    public var slotAt: Double = 0
    public var etags: [Int: String] = [:]
    /// Every byte is on the server: what is left is asking it to finish (also the whole of "Try again" after the server could not finish).
    public var uploaded = false
    public var sent = 0
    public var reslots = 0
    public var processingSince: Double = 0
    public var failure: RawFailure?
    public var item: LibraryPhoto?
    /// The person chose "Add when on Wi-Fi": this video is never sent over an expensive or constrained path (saved with the queue).
    public var wifiOnly = false
    /// Memory only, set by the queue when it publishes: this video waits for Wi-Fi right now.
    public var held = false
    /// R315 (Android R253): a phone video for ONE Create (`transient: true`): hidden from My media.
    public var transient = false
    /// R315: the library item this video is, once it is ready (also for a duplicate: the item that was already there). Kept on the phone so a Create that waited for it can send it after a restart.
    public var libID: String?
    /// R315: the server said the item is a transient copy (`transient: true` in its JSON): only then may a removal delete it from the server. A duplicate of a My media video is never ours to delete.
    public var owned = false
    /// R315 (Android R294): failures in a row that the app tries again by itself, when the streak began, and when the next automatic try is due (0: none planned). Kept on the phone.
    public var tries = 0
    public var failSince: Double = 0
    public var retryAt: Double = 0
    /// R315: the place in the order attached on Create (one counter across photos, My media items and videos).
    public var seq: Int?

    enum CodingKeys: String, CodingKey { case id, file, size, mime, taken, src = "tsrc", tz, lat, lon, sha, duration, posterFile, hasAudio, phase, serverID, plan, slotAt, etags, uploaded, sent, reslots, processingSince, failure, wifiOnly, transient = "tr", libID = "lib", owned = "own", tries, failSince, retryAt, seq }

    /// Waiting for its next automatic try (or for it to start): not failed, not for the person to act on.
    public var backingOff: Bool { phase == .waiting && retryAt > 0 }

    public init(id: String = UUID().uuidString, file: String, size: Int, mime: String, taken: String? = nil, sha: String? = nil, duration: Double? = nil, posterFile: String? = nil, hasAudio: Bool = false, src: String? = nil, tz: String? = nil, lat: Double? = nil, lon: Double? = nil) {
        self.lat = lat; self.lon = lon; self.id = id; self.file = file; self.size = size; self.mime = mime; self.taken = taken; self.src = src; self.tz = tz; self.sha = sha; self.duration = duration; self.posterFile = posterFile; self.hasAudio = hasAudio
    }

    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id); file = try c.decode(String.self, forKey: .file)
        size = try c.decodeIfPresent(Int.self, forKey: .size) ?? 0; mime = try c.decodeIfPresent(String.self, forKey: .mime) ?? "video/mp4"
        taken = try c.decodeIfPresent(String.self, forKey: .taken); sha = try c.decodeIfPresent(String.self, forKey: .sha)
        src = try c.decodeIfPresent(String.self, forKey: .src); tz = try c.decodeIfPresent(String.self, forKey: .tz)
        lat = try? c.decodeIfPresent(Double.self, forKey: .lat); lon = try? c.decodeIfPresent(Double.self, forKey: .lon)
        duration = try c.decodeIfPresent(Double.self, forKey: .duration); posterFile = try c.decodeIfPresent(String.self, forKey: .posterFile)
        hasAudio = try c.decodeIfPresent(Bool.self, forKey: .hasAudio) ?? false
        phase = (try? c.decodeIfPresent(RawPhase.self, forKey: .phase)) ?? .waiting
        serverID = try c.decodeIfPresent(String.self, forKey: .serverID); plan = try? c.decodeIfPresent(RawPlan.self, forKey: .plan)
        slotAt = try c.decodeIfPresent(Double.self, forKey: .slotAt) ?? 0
        etags = (try? c.decodeIfPresent([Int: String].self, forKey: .etags)) ?? [:]
        uploaded = try c.decodeIfPresent(Bool.self, forKey: .uploaded) ?? false; sent = try c.decodeIfPresent(Int.self, forKey: .sent) ?? 0
        reslots = try c.decodeIfPresent(Int.self, forKey: .reslots) ?? 0; processingSince = try c.decodeIfPresent(Double.self, forKey: .processingSince) ?? 0
        failure = try? c.decodeIfPresent(RawFailure.self, forKey: .failure)
        wifiOnly = (try? c.decodeIfPresent(Bool.self, forKey: .wifiOnly)) ?? false
        transient = (try? c.decodeIfPresent(Bool.self, forKey: .transient)) ?? false
        libID = (try? c.decodeIfPresent(String.self, forKey: .libID)).flatMap { $0 }; owned = (try? c.decodeIfPresent(Bool.self, forKey: .owned)) ?? false
        tries = (try? c.decodeIfPresent(Int.self, forKey: .tries)) ?? 0; failSince = (try? c.decodeIfPresent(Double.self, forKey: .failSince)) ?? 0; retryAt = (try? c.decodeIfPresent(Double.self, forKey: .retryAt)) ?? 0
        seq = (try? c.decodeIfPresent(Int.self, forKey: .seq)).flatMap { $0 }
    }

    /// 0...100.
    public var percent: Int { size <= 0 ? 0 : min(100, max(0, Int(Double(sent) * 100 / Double(size)))) }
    public var fraction: Double { size <= 0 ? 0 : min(1, max(0, Double(sent) / Double(size))) }
    public func toInit() -> RawInit { RawInit(sizeBytes: size, contentType: mime, sha256: sha, taken: taken, src: src, tz: tz, transient: transient, lat: lat, lon: lon) }
}

/// What the one status line says: "Adding 25 videos, 7 done". `total` and `done` count the whole batch, even after finished tiles handed over to the grid.
public struct RawBatch: Sendable, Equatable {
    public var total = 0, done = 0, failed = 0, duplicates = 0
    /// Something is moving or being finished. Videos that only wait for Wi-Fi do not count: nothing may spin for them.
    public var active = false
    /// Videos that wait for Wi-Fi (chosen "Add when on Wi-Fi", and the path is expensive or constrained now).
    public var held = 0
    public init(total: Int = 0, done: Int = 0, failed: Int = 0, duplicates: Int = 0, active: Bool = false, held: Int = 0) { self.total = total; self.done = done; self.failed = failed; self.duplicates = duplicates; self.active = active; self.held = held }
    public static let empty = RawBatch()
}

/// The words of the add flow (the status line, the one line when a batch settles, what a tile says to a screen reader). Never check, scan, verify, safe or review.
public enum RawWords {
    /// "Adding 25 videos, 7 done" (just "Adding 25 videos" until the first is done).
    public static func status(_ b: RawBatch) -> String {
        b.done <= 0 || b.total <= 1 ? tr("mvid.status.adding_n", max(1, b.total)) : tr("mvid.status.adding_done", b.total, b.done)
    }

    /// One line when the whole batch has finished with nothing failed: "Added 25 videos", and how many were already there. Nil while it is still going or when a card says what failed.
    public static func settled(_ b: RawBatch) -> String? {
        if b.active || b.failed > 0 || (b.done <= 0 && b.duplicates <= 0) { return nil }
        let added = b.done > 0 ? tr("mvid.status.added_n", b.done) : nil
        let dupes = b.duplicates > 0 ? tr("mvid.status.dupes", b.duplicates) : nil
        return [added, dupes].compactMap { $0 }.joined(separator: ". ")
    }

    /// "Waiting for Wi-Fi" while nothing else moves and some videos wait for it.
    public static func heldLine(_ b: RawBatch) -> String? { b.held > 0 && !b.active ? tr("mvid.raw.waiting_wifi") : nil }

    /// "N videos were not added", for the line over the failed cards.
    public static func failedLine(_ n: Int) -> String { tr("mvid.raw.failed_n", n) }

    /// What a tile says to a screen reader: "Video, 12 seconds, adding, 42 percent".
    public static func tile(_ t: RawItem) -> String {
        let base = [tr("mvid.a11y.video"), t.duration.flatMap { $0 > 0 ? DurationFormat.spoken($0) : nil }].compactMap { $0 }.joined(separator: ", ")
        switch t.phase {
        case .waiting: return t.held ? tr("mvid.raw.a11y.held", base) : tr("mvid.raw.a11y.waiting", base)
        case .uploading: return tr("mvid.raw.a11y.uploading", base, t.percent)
        case .processing: return tr("mvid.raw.a11y.finishing", base)
        case .ready, .duplicate: return tr("mvid.raw.a11y.added", base)
        case .failed:
            let f = t.failure ?? RawFailure(.other)
            return tr(f.problem.retry ? "mvid.raw.a11y.failed_retry" : "mvid.raw.a11y.failed", base, f.text)
        }
    }
}
