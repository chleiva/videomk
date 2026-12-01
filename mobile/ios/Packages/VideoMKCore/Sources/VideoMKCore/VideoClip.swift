import CryptoKit
import Foundation
import Observation

// The person's own short video clips (docs/VIDEO_UPLOAD_2026-11-28.md, clients: docs/VIDEO_UPLOAD_CLIENTS_2026-11-28.md).
// The feature exists only where `capabilities.video_upload.enabled`. A phone video is cut to its first `video_upload.used_seconds` seconds on the phone (the server's number, 15 today; R252: it follows the server).
// Nothing here ever logs a file name, a hash or a token.

/// `capabilities.video_upload`. Lenient: any missing field takes a safe default.
public struct VideoUploadCapabilities: Codable, Sendable, Equatable {
    public var enabled: Bool, available: Bool, paused: Bool
    public var clipsPerDay: Int, clipsLeftToday: Int, clipsPerVideo: Int
    public var maxBytes: Int, usedSeconds: Int
    public var formats: [String]
    public var apiURL: URL?
    public var requiresPlan: String?
    /// R315 (Android R253): `whole_file` true = the server takes a phone video as it is (any length) and understands it; `whole` has its limits. False or absent (an older server, or the knob off): a phone
    /// video is cut on the phone, as before.
    public var wholeFile: Bool
    public var whole: WholeFileLimits
    enum CodingKeys: String, CodingKey { case enabled, available, paused, clipsPerDay = "clips_per_day", clipsLeftToday = "clips_left_today", clipsPerVideo = "clips_per_video", maxBytes = "max_bytes", usedSeconds = "used_seconds", formats, apiURL = "api_url", requiresPlan = "requires_plan", wholeFile = "whole_file", whole = "whole_file_limits" }
    public init(enabled: Bool = true, available: Bool = true, paused: Bool = false, clipsPerDay: Int = 3, clipsLeftToday: Int = 3, clipsPerVideo: Int = 2, maxBytes: Int = 25 * 1024 * 1024, usedSeconds: Int = VideoClipRules.defaultUsedSeconds,
                formats: [String] = ["video/mp4", "video/quicktime", "video/webm"], apiURL: URL? = nil, requiresPlan: String? = nil, wholeFile: Bool = false, whole: WholeFileLimits = .standard) {
        self.enabled = enabled; self.available = available; self.paused = paused; self.clipsPerDay = clipsPerDay; self.clipsLeftToday = clipsLeftToday; self.clipsPerVideo = max(1, clipsPerVideo)
        self.maxBytes = maxBytes; self.usedSeconds = usedSeconds; self.formats = formats; self.apiURL = apiURL; self.requiresPlan = requiresPlan; self.wholeFile = wholeFile; self.whole = whole
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        enabled = (try? c.decode(Bool.self, forKey: .enabled)) ?? false; available = (try? c.decode(Bool.self, forKey: .available)) ?? false; paused = (try? c.decode(Bool.self, forKey: .paused)) ?? false
        clipsPerDay = (try? c.decode(Int.self, forKey: .clipsPerDay)) ?? 0; clipsLeftToday = (try? c.decode(Int.self, forKey: .clipsLeftToday)) ?? 0
        clipsPerVideo = max(1, (try? c.decode(Int.self, forKey: .clipsPerVideo)) ?? 2)
        maxBytes = (try? c.decode(Int.self, forKey: .maxBytes)).flatMap { $0 > 0 ? $0 : nil } ?? 150 * 1024 * 1024
        usedSeconds = (try? c.decode(Double.self, forKey: .usedSeconds)).map { Int($0) }.flatMap { $0 > 0 ? $0 : nil } ?? VideoClipRules.defaultUsedSeconds
        let f = ((try? c.decode([String].self, forKey: .formats)) ?? []).map { $0.lowercased() }
        formats = f.isEmpty ? ["video/mp4", "video/quicktime", "video/webm"] : f
        apiURL = (try? c.decode(String.self, forKey: .apiURL)).flatMap { $0.isEmpty ? nil : URL(string: $0) }
        requiresPlan = (try? c.decode(String.self, forKey: .requiresPlan)).flatMap { $0.isEmpty ? nil : $0 }
        wholeFile = (try? c.decode(Bool.self, forKey: .wholeFile)) ?? false
        whole = (try? c.decode(WholeFileLimits.self, forKey: .whole)) ?? .standard
    }
    public var maxMB: Int { maxBytes / (1024 * 1024) }
}

/// What the "Add a video" row does. `reason` says why a disabled row is disabled.
public enum VideoEntry: Sendable, Equatable {
    case hidden, enabled
    case disabled(Reason, plan: String? = nil)
    public enum Reason: Sendable, Equatable { case paused, dailyLimit, requiresPlan }
}

/// The clip as the server shows it (only what the app uses).
public struct ClipInfo: Decodable, Sendable, Equatable {
    public let id: String, status: String
    public let useAudio: Bool
    public let duration: Double?, sourceDuration: Double?
    public let trimmed: Bool, hasAudio: Bool, audioUsed: Bool
    public let audioState: String?
    public let width: Int?, height: Int?
    public let code: String?, message: String?
    /// The library holds this clip ("Keep in my media" was done, here or in Media): `libraryID` is its item.
    public var kept: Bool
    public var libraryID: String?
    enum CodingKeys: String, CodingKey { case id, status, useAudio = "use_audio", duration, sourceDuration = "source_duration", trimmed, hasAudio = "has_audio", audioUsed = "audio_used", audioState = "audio_state", width, height, code, message, kept, libraryID = "library_id" }
    public init(id: String, status: String, useAudio: Bool = false, duration: Double? = nil, sourceDuration: Double? = nil, trimmed: Bool = false, hasAudio: Bool = false, audioUsed: Bool = false, audioState: String? = nil, width: Int? = nil, height: Int? = nil, code: String? = nil, message: String? = nil, kept: Bool = false, libraryID: String? = nil) {
        self.id = id; self.status = status; self.useAudio = useAudio; self.duration = duration; self.sourceDuration = sourceDuration; self.trimmed = trimmed; self.hasAudio = hasAudio; self.audioUsed = audioUsed
        self.audioState = audioState; self.width = width; self.height = height; self.code = code; self.message = message; self.kept = kept; self.libraryID = libraryID
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self)
        id = (try? c.decode(String.self, forKey: .id)) ?? ""; status = (try? c.decode(String.self, forKey: .status)) ?? ""
        useAudio = (try? c.decode(Bool.self, forKey: .useAudio)) ?? false; duration = try? c.decode(Double.self, forKey: .duration); sourceDuration = try? c.decode(Double.self, forKey: .sourceDuration)
        trimmed = (try? c.decode(Bool.self, forKey: .trimmed)) ?? false; hasAudio = (try? c.decode(Bool.self, forKey: .hasAudio)) ?? false; audioUsed = (try? c.decode(Bool.self, forKey: .audioUsed)) ?? false
        audioState = try? c.decode(String.self, forKey: .audioState); width = try? c.decode(Int.self, forKey: .width); height = try? c.decode(Int.self, forKey: .height)
        code = try? c.decode(String.self, forKey: .code); message = try? c.decode(String.self, forKey: .message)
        libraryID = (try? c.decode(String.self, forKey: .libraryID)).flatMap { $0.isEmpty ? nil : $0 }
        // `kept` is a flag on the wire; a server that names the item in it (`kept: "<id>"`) counts as kept too
        if let flag = try? c.decode(Bool.self, forKey: .kept) { kept = flag }
        else if let named = try? c.decode(String.self, forKey: .kept), !named.isEmpty { kept = true; if libraryID == nil { libraryID = named } }
        else { kept = libraryID != nil }
    }
    public var ready: Bool { status == "ready" }
    /// The sound was asked for but the server could not use it (the picture is still used).
    public var soundDropped: Bool { useAudio && !audioUsed && (audioState == "unscreened" || audioState == "unavailable") }
}

/// `POST .../video-uploads`: a slot (201) or an already ready clip (200 duplicate).
public enum ClipSlotAnswer: Sendable, Equatable {
    case slot(id: String, url: URL, fields: [String: String], clipsLeftToday: Int?)
    case duplicate(ClipInfo)
}

/// A refusal of the clip API, as its stable `code` says.
public struct ClipRefusal: Error, Sendable, Equatable {
    public let http: Int, code: String?, text: String?, canUpgrade: Bool, accountPaused: Bool
    public init(http: Int, code: String?, text: String? = nil, canUpgrade: Bool = false, accountPaused: Bool = false) { self.http = http; self.code = code; self.text = text; self.canUpgrade = canUpgrade; self.accountPaused = accountPaused }
}

public protocol ClipServing: Sendable {
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer
    /// R296: the same with the time the ORIGINAL was filmed (`taken`, `tz`; a server that does not read them ignores them). A service that does not know about it uses the call above.
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?, filmed: VideoWhen?) async throws -> ClipSlotAnswer
    func analyse(id: String) async throws -> ClipInfo
    func status(id: String) async throws -> ClipInfo
    func delete(id: String) async throws
    /// A video of My media, prepared for a video: `POST video-uploads/from-library {library_id, start, sound}`. 200 when it was prepared before (cached by hash + start + sound),
    /// 202 while it is being prepared (poll `status` with the clip's id). docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6.
    func fromLibrary(libraryID: String, start: Double, sound: Bool) async throws -> ClipInfo
}

public extension ClipServing {
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?, filmed: VideoWhen?) async throws -> ClipSlotAnswer { try await createSlot(size: size, contentType: contentType, useAudio: useAudio, sha256: sha256) }
    func fromLibrary(libraryID: String, start: Double, sound: Bool) async throws -> ClipInfo { throw APIError.server }
}

public protocol ClipUploading: Sendable {
    /// Throws `APIError.network` when the connection fails, `ClipRefusal` when the storage refuses the file.
    func upload(file: URL, to url: URL, fields: [String: String], contentType: String, progress: @escaping @Sendable (Double) -> Void) async throws
}

/// What the phone can say about a clip without sending it.
public struct ClipProbe: Sendable, Equatable {
    public var duration: Double?, hasAudio: Bool?, width: Int?, height: Int?, thumbnail: Data?
    public init(duration: Double? = nil, hasAudio: Bool? = nil, width: Int? = nil, height: Int? = nil, thumbnail: Data? = nil) { self.duration = duration; self.hasAudio = hasAudio; self.width = width; self.height = height; self.thumbnail = thumbnail }
}

/// The platform's media tools (read, cut the first seconds, a poster frame), behind a protocol so the journey is tested without a codec.
public protocol ClipMediaTools: Sendable {
    func probe(_ file: URL) async -> ClipProbe?
    /// Writes the first `seconds` of `src` to `dst` (an MP4 or MOV), without the sound when `keepAudio` is false. False when the phone cannot do it.
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool
    func thumbnail(_ file: URL) async -> Data?
}

/// What went wrong, in the app's own calm words. Nothing here says why a clip was refused.
public enum ClipProblem: Sendable, Equatable, CaseIterable {
    case tooLarge, cutFailed, badFile, rejected, prepFailed, dailyLimit, paused, plan, offline, stalled, other
    public var canRetry: Bool { switch self { case .cutFailed, .prepFailed, .offline, .stalled, .other: true; default: false } }

    public static func from(http: Int, code: String?) -> ClipProblem {
        switch code {
        case "too_big": return .tooLarge
        case "bad_request", "unfinished": return .badFile
        case "rejected": return .rejected
        case "check_failed": return .prepFailed
        case "video_upload_quota": return .dailyLimit
        case "video_upload_paused": return .paused
        case "video_upload_plan": return .plan
        default: switch http { case 413: return .tooLarge; case 503: return .paused; case 429: return .dailyLimit; case 403: return .plan; default: return .other }
        }
    }
}

public struct ClipFailure: Sendable, Equatable {
    public let problem: ClipProblem
    public let serverMessage: String?
    /// After a failed cut of an original that fits the server's cap: "Upload anyway" is offered (the server trims it).
    public let uploadAnyway: Bool
    public init(_ problem: ClipProblem, serverMessage: String? = nil, uploadAnyway: Bool = false) { self.problem = problem; self.serverMessage = serverMessage; self.uploadAnyway = uploadAnyway }
    public var title: String {
        switch problem {
        case .tooLarge: tr("vclip.err.large.title"); case .cutFailed: tr("vclip.err.cut.title"); case .badFile: tr("vclip.err.bad.title"); case .rejected: tr("vclip.err.rejected.title")
        case .prepFailed: tr("vclip.err.prep.title"); case .dailyLimit: tr("vclip.err.daily.title"); case .paused: tr("vclip.err.paused.title"); case .plan: tr("vclip.err.plan.title")
        case .offline: tr("vclip.err.network.title"); case .stalled: tr("vclip.err.stalled.title"); case .other: tr("vclip.err.other.title")
        }
    }
    public func body(maxMB: Int = 150) -> String {
        switch problem {
        case .tooLarge: tr("vclip.err.large.body", maxMB)
        case .cutFailed: tr("vclip.err.cut.body")
        case .plan: serverMessage.flatMap { $0.isEmpty ? nil : $0 } ?? tr("vclip.err.plan.body")
        case .other: serverMessage.flatMap { $0.isEmpty ? nil : $0 } ?? tr("vclip.err.other.body")
        case .badFile: tr("vclip.err.bad.body"); case .rejected: tr("vclip.err.rejected.body"); case .prepFailed: tr("vclip.err.prep.body")
        case .dailyLimit: tr("vclip.err.daily.body"); case .paused: tr("vclip.err.paused.body"); case .offline: tr("vclip.err.network.body"); case .stalled: tr("vclip.err.stalled.body")
        }
    }
}

public enum ClipPhase: Sendable, Equatable {
    case inspecting, preparing
    /// Waiting for one of the two upload places (at most `VideoClipRules.maxParallel` clips are sent at once).
    case queued
    case uploading(Double)
    /// R252: held by the network rule: no connection (`wifi` false) or mobile data with a lot still to send (`wifi` true). It goes on by itself.
    case held(wifi: Bool)
    /// "Preparing your clip" on the server; `slow` after 45 s ("Still preparing. This clip is taking a little longer.").
    case analysing(slow: Bool)
    case ready
    case failed(ClipFailure)
    public var isBusy: Bool { switch self { case .inspecting, .queued, .preparing, .uploading, .held, .analysing: true; default: false } }
}

public struct ClipEntry: Identifiable, Sendable, Equatable {
    public let id: String
    public var name: String?
    public var phase: ClipPhase = .inspecting
    public var useAudio: Bool?
    public var hasAudio: Bool?
    public var duration: Double?
    public var width: Int?, height: Int?
    public var thumbnail: Data?
    public var serverID: String?
    public var info: ClipInfo?
    public var trimmedOnPhone = false
    /// The place in the order attached (one counter across photos, My media items and videos).
    public var seq: Int?
    /// R296: when the ORIGINAL was filmed, read at the pick before the cut (the cut starts at the original's first second, so its time is the original's; the cut's own creation time, the moment of the cut, is never used). Memory only.
    public var captured: VideoWhen?
    public init(id: String = UUID().uuidString, name: String? = nil, phase: ClipPhase = .inspecting, useAudio: Bool? = nil, hasAudio: Bool? = nil, duration: Double? = nil, width: Int? = nil, height: Int? = nil, thumbnail: Data? = nil, serverID: String? = nil, info: ClipInfo? = nil) {
        self.id = id; self.name = name; self.phase = phase; self.useAudio = useAudio; self.hasAudio = hasAudio; self.duration = duration; self.width = width; self.height = height; self.thumbnail = thumbnail; self.serverID = serverID; self.info = info
    }
    public var aspect: Double { let w = info?.width ?? width, h = info?.height ?? height; if let w, let h, w > 0, h > 0 { return Double(w) / Double(h) }; return 1 }
    public var isReady: Bool { phase == .ready }
    public var soundOn: Bool { if let info, isReady { info.audioUsed } else { useAudio == true } }
}

public enum ClipDecision: Sendable, Equatable { case asIs, trimFirst, reject(ClipProblem) }

public enum VideoClipRules {
    /// What holds until the server has said the number (R252: it is the server's `video_upload.used_seconds`, 15 today; never a constant of the app).
    public static let defaultUsedSeconds = 15
    private final class Box: @unchecked Sendable {
        private let lock = NSLock(); private var n = VideoClipRules.defaultUsedSeconds
        var value: Int { get { lock.withLock { n } } set { lock.withLock { n = newValue } } }
    }
    private static let box = Box()
    /// How many seconds of a phone video are used: the server's number for this account.
    public static var usedSeconds: Int { box.value }
    /// Called with every capabilities answer (`ClipsModel.setCaps`); a missing or invalid number is "not said".
    public static func follow(usedSeconds: Int?) { box.value = resolve(usedSeconds) }
    /// A missing or invalid number is "not said": the default.
    public static func resolve(_ n: Int?) -> Int { n.flatMap { $0 >= 1 ? $0 : nil } ?? defaultUsedSeconds }
    /// A clip longer than this is always cut to its first seconds on the phone (saves the person's data and our cost).
    public static var cutAfterSeconds: Double { Double(usedSeconds) + 0.5 }
    /// An original this big is not worth even looking at; the server's own limit on length is 600 s.
    /// An ORIGINAL this big is refused; it is the only size check on the original (the server's cap applies to the cut).
    public static let absurdBytes = 2 * 1024 * 1024 * 1024
    public static let absurdSeconds = 600.0
    public static let slowAfter = 45.0, giveUp = 300.0, maxStatusErrors = 5
    /// Clips sent at the same time; the rest wait their turn (preparing on the server does not hold a place).
    public static let maxParallel = 2

    /// Every 1 s for the first 10 s, then every 2 s until 30 s, then every 4 s.
    public static func pollInterval(elapsed: Double) -> Double { elapsed < 10 ? 1 : (elapsed < 30 ? 2 : 4) }

    /// How many more clips the picker may offer: today's clips not yet taken by clips still on their way (never below 0). R252: there is no cap on videos apart from the ONE total of photos and videos
    /// (`VideoCap`), which the caller applies; the server's daily quota of clips is the server's own fact and still counts.
    public static func allowance(_ caps: VideoUploadCapabilities?, leftToday: Int?, entries: [ClipEntry]) -> Int {
        guard let caps else { return 0 }
        let live = entries.filter { if case .failed = $0.phase { false } else { true } }
        let day = caps.clipsPerDay > 0 ? (leftToday ?? caps.clipsLeftToday) - live.filter { $0.serverID == nil }.count : Int.max
        return max(0, day)
    }

    public static func fileExtension(_ contentType: String) -> String { switch contentType.lowercased() { case "video/quicktime": "mov"; case "video/webm": "webm"; default: "mp4" } }

    public static func contentType(forExtension ext: String) -> String? {
        switch ext.lowercased() { case "mp4", "m4v": "video/mp4"; case "mov": "video/quicktime"; case "webm": "video/webm"; default: nil }
    }

    public static func entry(_ caps: VideoUploadCapabilities?, leftToday: Int?) -> VideoEntry {
        guard let caps, caps.enabled else { return .hidden }
        if caps.paused { return .disabled(.paused) }
        if !caps.available, let plan = caps.requiresPlan { return .disabled(.requiresPlan, plan: plan) }
        if (leftToday ?? caps.clipsLeftToday) <= 0 && (caps.clipsPerDay > 0 || !caps.available) { return .disabled(.dailyLimit) }
        if !caps.available { return .disabled(.paused) }
        return .enabled
    }

    /// The one plain sentence for a video the plan cannot take after the picker returned it (the picker itself always shows videos, R203). Photos picked with it are unaffected.
    public static func refusal(_ e: VideoEntry) -> String {
        guard case .disabled(let reason, let plan) = e else { return tr("vclip.reason.off") }
        switch reason {
        case .paused: return tr("vclip.reason.paused")
        case .dailyLimit: return tr("vclip.reason.daily")
        case .requiresPlan: return tr("vclip.reason.plan", (plan ?? "").capitalized)
        }
    }

    public static func decide(size: Int?, contentType: String?, duration: Double?, caps: VideoUploadCapabilities) -> ClipDecision {
        guard let t = contentType?.lowercased().split(separator: ";").first.map({ $0.trimmingCharacters(in: .whitespaces) }), caps.formats.contains(t) else { return .reject(.badFile) }
        if let size, size <= 0 { return .reject(.badFile) }
        // R207: a long video is not refused: only its first seconds are used, and the cut is made from the original without copying it (a 30 minute clip is a fine source for 15 seconds)
        if let size, size > absurdBytes, duration ?? .infinity <= cutAfterSeconds { return .reject(.tooLarge) }      // an already short file this big is not a clip
        if duration == nil || (duration ?? 0) > cutAfterSeconds { return .trimFirst }
        return .asIs
    }

    /// After the phone's own cut: a failed cut is `.cutFailed` (never worded as "too large"); a cut that still exceeds the cap is `.tooLarge`.
    public static func afterTrim(bytes: Int?, caps: VideoUploadCapabilities) -> ClipProblem? {
        guard let bytes, bytes > 0 else { return .cutFailed }
        return bytes <= caps.maxBytes ? nil : .tooLarge
    }

    /// The body of `POST .../video-uploads` (the choice cannot be left empty; the hash is optional).
    public static func createBody(size: Int, contentType: String, useAudio: Bool, sha256: String?, filmed: VideoWhen? = nil) -> [String: Any] {
        var b: [String: Any] = ["size_bytes": size, "content_type": contentType, "use_audio": useAudio]
        if let sha256, !sha256.isEmpty { b["sha256"] = sha256 }
        if let filmed { b["taken"] = filmed.taken; if let s = filmed.src { b["src"] = s }; if let z = filmed.tz { b["tz"] = z }; if let lat = filmed.lat, let lon = filmed.lon { b["lat"] = lat; b["lon"] = lon } }      // R352: the place, when the switch allowed reading it. R296: the ORIGINAL's time, never the cut's
        return b
    }

    /// Whether Create may go on with the clips as they stand. Only READY clips are sent, so one that is not ready would be missing from the video without a word (a refused or
    /// failed clip, or one that stopped waiting). `.wait`: something is still being prepared, or only waiting longer. `.remove`: a clip failed and is still on the draft: the person
    /// removes it or tries it again first. Nothing is lost either way.
    public enum CreateGate: Sendable, Equatable { case go, wait, remove }
    public static func createGate(_ entries: [ClipEntry]) -> CreateGate {
        if entries.contains(where: { $0.phase.isBusy }) { return .wait }
        // R192: a stalled clip (the server did not answer) never holds Create: it is simply not part of this video (it never was ready), and its own note says so
        return entries.contains(where: { if case .failed(let f) = $0.phase { f.problem != .stalled } else { false } }) ? .remove : .go
    }
    /// `video_assets` of `POST /videos`: ready clips only, in the order shown, never more than the plan's clips per video.
    public static func videoAssets(_ entries: [ClipEntry], perVideo: Int = VideoCap.max) -> [String] {
        var seen = Set<String>()
        return entries.filter { $0.isReady }.compactMap(\.serverID).filter { seen.insert($0).inserted }.prefix(perVideo).map { $0 }
    }

    public static func failure(for error: Error) -> ClipFailure {
        switch error {
        case let r as ClipRefusal: return r.accountPaused ? ClipFailure(.other, serverMessage: r.text) : ClipFailure(.from(http: r.http, code: r.code), serverMessage: r.text)
        case let a as APIError:
            switch a { case .network: return ClipFailure(.offline); case .paused(let m, _): return ClipFailure(.other, serverMessage: m); default: return ClipFailure(.other) }
        default: return ClipFailure(.other)
        }
    }

    /// R271: the sampled same-file key `vmkfp1` of a video too big to hash in full: sha256 of "vmkfp1|<size>|" and then the first, middle and last 4 MiB (the whole file when it is at most
    /// three blocks). It reads 12 MiB, so a video that is already in My media is recognised before one byte is uploaded. It is exactly what the server computes for a file sent without a
    /// hash (backend `library_video_raw.fingerprint`) and goes in the `sha256` field. `read(offset, length)` returns up to `length` bytes. Shared test vector: size 13,000,000, byte i = (i * 31 + 7) mod 251.
    public static let fingerprintBlock = 4 * 1024 * 1024
    public static func fingerprint(size: Int, read: (Int, Int) throws -> Data) throws -> String {
        var hasher = SHA256()
        hasher.update(data: Data("vmkfp1|\(size)|".utf8))
        let small = size <= 3 * fingerprintBlock
        for off in small ? [0] : [0, size / 2 - fingerprintBlock / 2, size - fingerprintBlock] {
            let len = min(size, off + (small ? size : fingerprintBlock)) - off
            let d = try read(off, len)
            guard d.count == len else { throw CocoaError(.fileReadCorruptFile) }
            hasher.update(data: d)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    public static func fingerprint(of file: URL) throws -> String {
        let size = (try FileManager.default.attributesOfItem(atPath: file.path)[.size] as? NSNumber)?.intValue ?? -1
        guard size > 0 else { throw CocoaError(.fileReadCorruptFile) }
        let h = try FileHandle(forReadingFrom: file); defer { try? h.close() }
        return try fingerprint(size: size) { off, len in try h.seek(toOffset: UInt64(off)); return try h.read(upToCount: len) ?? Data() }
    }

    public static func sha256(of file: URL) throws -> String {
        let h = try FileHandle(forReadingFrom: file); defer { try? h.close() }
        var hasher = SHA256()
        while let chunk = try h.read(upToCount: 1 << 20), !chunk.isEmpty { hasher.update(data: chunk) }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }
}

// MARK: the calls

/// The clip API: its own base URL (`capabilities.video_upload.api_url`), the same token.
public struct ClipAPI: ClipServing {
    let client: APIClient
    public init(client: APIClient, base: URL) { self.client = client.withBase(base) }

    private func call(_ method: String, _ path: [String], body: [String: Any]? = nil) async throws -> (Data, HTTPURLResponse) {
        let data = try body.map { try JSONSerialization.data(withJSONObject: $0) }
        let (d, http) = try await client.perform(method, path, body: data)
        guard (200..<300).contains(http.statusCode) else {
            struct Body: Decodable { let code: String?; let message: String?; let status: String?; let can_upgrade: Bool? }
            let b = try? JSONDecoder().decode(Body.self, from: d)
            throw ClipRefusal(http: http.statusCode, code: b?.code, text: (b?.message).flatMap { $0.isEmpty ? nil : $0 }, canUpgrade: b?.can_upgrade ?? false, accountPaused: b?.status == "paused")
        }
        return (d, http)
    }
    private struct ClipBox: Decodable { let clip: ClipInfo? }

    public func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer { try await createSlot(size: size, contentType: contentType, useAudio: useAudio, sha256: sha256, filmed: nil) }
    public func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?, filmed: VideoWhen?) async throws -> ClipSlotAnswer {
        let (d, _) = try await call("POST", ["video-uploads"], body: VideoClipRules.createBody(size: size, contentType: contentType, useAudio: useAudio, sha256: sha256, filmed: filmed))
        struct Answer: Decodable {
            let duplicate: Bool?, clip: ClipInfo?, id: String?, clips_left_today: Int?, kept: Bool?, library_id: String?
            struct Up: Decodable { let url: String; let fields: [String: String] }
            let upload: Up?
        }
        guard let a = try? JSONDecoder().decode(Answer.self, from: d) else { throw APIError.server }
        if a.duplicate == true, var clip = a.clip {
            // "this file is already in My media": top level `kept` and `library_id` (the clip object may not repeat them)
            if a.kept == true, !clip.kept { clip.kept = true }
            if let lib = a.library_id, !lib.isEmpty, clip.libraryID == nil { clip.libraryID = lib; clip.kept = true }
            return .duplicate(clip)
        }
        guard let id = a.id, let up = a.upload, let url = URL(string: up.url) else { throw APIError.server }
        return .slot(id: id, url: url, fields: up.fields, clipsLeftToday: a.clips_left_today)
    }
    public func analyse(id: String) async throws -> ClipInfo { try await clip(call("POST", ["video-uploads", id, "analyse"])) }
    public func status(id: String) async throws -> ClipInfo { try await clip(call("GET", ["video-uploads", id])) }
    public func delete(id: String) async throws { _ = try await call("DELETE", ["video-uploads", id]) }
    public func fromLibrary(libraryID: String, start: Double, sound: Bool) async throws -> ClipInfo {
        try await clip(call("POST", ["video-uploads", "from-library"], body: LibraryMediaRequests.prepareBody(libraryID: libraryID, start: start, sound: sound)))
    }
    private func clip(_ r: (Data, HTTPURLResponse)) throws -> ClipInfo {
        guard let c = (try? JSONDecoder().decode(ClipBox.self, from: r.0))?.clip else { throw APIError.server }
        return c
    }
}

/// Sends the file to the presigned form (fields first, the file last). Never carries the login token.
public struct ClipS3Uploader: ClipUploading {
    public init() {}
    public func upload(file: URL, to url: URL, fields: [String: String], contentType: String, progress: @escaping @Sendable (Double) -> Void) async throws {
        let boundary = UUID().uuidString
        let body = file.deletingLastPathComponent().appendingPathComponent("\(UUID().uuidString).body")
        defer { try? FileManager.default.removeItem(at: body) }
        var all = fields
        if !all.keys.contains(where: { $0.lowercased() == "content-type" }) { all["Content-Type"] = contentType }
        try DeckS3Uploader.writeBody(to: body, fields: all, file: file, mimeType: contentType, boundary: boundary)
        var req = URLRequest(url: url, timeoutInterval: 300)
        req.httpMethod = "POST"
        req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        let watcher = Watcher(progress)
        let session = URLSession(configuration: .ephemeral)
        defer { session.finishTasksAndInvalidate() }
        do {
            let (_, resp) = try await session.upload(for: req, fromFile: body, delegate: watcher)
            guard let code = (resp as? HTTPURLResponse)?.statusCode else { throw APIError.network }
            if (200..<300).contains(code) { progress(1); return }
            throw ClipRefusal(http: code == 413 ? 413 : 400, code: code == 413 ? "too_big" : "bad_request")
        } catch let e as ClipRefusal { throw e }
        catch is CancellationError { throw CancellationError() }
        catch let e as URLError where e.code == .cancelled { throw CancellationError() }
        catch { throw APIError.network }
    }
    private final class Watcher: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
        let report: @Sendable (Double) -> Void
        init(_ r: @escaping @Sendable (Double) -> Void) { report = r }
        func urlSession(_ s: URLSession, task: URLSessionTask, didSendBodyData b: Int64, totalBytesSent t: Int64, totalBytesExpectedToSend e: Int64) { if e > 0 { report(min(1, Double(t) / Double(e))) } }
    }
}

// MARK: the journey

/// Two places for the uploads: a clip that cannot get one waits in the order it asked.
@MainActor final class ClipGate {
    private var free: Int
    private var waiters: [CheckedContinuation<Void, Never>] = []
    init(_ places: Int) { free = places }
    var isFull: Bool { free == 0 }
    func acquire() async { if free > 0 { free -= 1; return }; await withCheckedContinuation { waiters.append($0) } }
    func release() { if waiters.isEmpty { free += 1 } else { waiters.removeFirst().resume() } }
}

public struct ClipTiming: Sendable {
    public var sleep: @Sendable (Double) async throws -> Void = { try await Task.sleep(for: .seconds($0)) }
    public var now: @Sendable () -> Double = { Date().timeIntervalSince1970 }
    public init() {}
}

/// All the clips of the video being composed. Per clip: probe, the sound question (unless the file has no sound), a cut of the first seconds on the phone when the file is over
/// the limit, hash, `POST video-uploads` (a duplicate is ready at once), upload with progress, analyse, poll. The private copy lives until the clip is removed, so a failed
/// upload can be tried again; the app start removes what a killed process left (`wipe`).
@MainActor @Observable
public final class ClipsModel {
    public private(set) var entries: [ClipEntry] = []
    public private(set) var caps: VideoUploadCapabilities?
    /// Clips the person can still add today (the capabilities' number, counted down as slots are taken).
    public private(set) var leftToday: Int?
    @ObservationIgnored private var api: (any ClipServing)?
    @ObservationIgnored private var uploader: any ClipUploading
    @ObservationIgnored private let media: any ClipMediaTools
    @ObservationIgnored private let directory: URL
    @ObservationIgnored private let timing: ClipTiming
    @ObservationIgnored private var tasks: [String: Task<Void, Never>] = [:]
    @ObservationIgnored private var files: [String: URL] = [:]
    /// R357: the content identity of each picked ORIGINAL (before any cut): the same recording is never in the tray twice, whatever the picker called its copy.
    @ObservationIgnored private var identities = TrayIdentities()
    /// How many repeats were skipped silently (the small note "N duplicates skipped").
    public private(set) var duplicatesSkipped = 0
    /// Identities of videos the tray holds by another road (the whole videos): a repeat of one of those is skipped too.
    @ObservationIgnored public var otherIdentities: (@MainActor () -> Set<String>)?
    /// Told after a repeat was skipped, with the running total.
    @ObservationIgnored public var onDuplicateSkipped: (@MainActor (Int) -> Void)?
    /// For the whole-video road: this tray's identities, so it can skip a repeat of a clip.
    public var knownIdentities: Set<String> { identities.values }
    @ObservationIgnored private var types: [String: String] = [:]
    /// The untouched copy kept after a failed cut when it fits the cap: what "Upload anyway" sends.
    @ObservationIgnored private var uncut: [String: URL] = [:]
    /// R252: the one switch "Use the sound of my videos" (Options, default on). A clip whose file has sound uses it when the switch is on; nothing is ever asked per video.
    public private(set) var defaultSound = true
    /// R252: the one network rule (offline waits, metered with a lot left waits for Wi-Fi). nil: no rule (tests).
    @ObservationIgnored public var uploadGate: UploadGate?
    @ObservationIgnored private var clipBytes: [String: Int64] = [:]
    /// Clips taken off the screen while an Undo window is open (their uploads go on; nothing is deleted until `commitRemove`), with the place they had.
    @ObservationIgnored private var held: [String: (entry: ClipEntry, index: Int)] = [:]
    @ObservationIgnored private let gate = ClipGate(VideoClipRules.maxParallel)
    /// Called when a clip becomes READY (also a duplicate that was ready at once). "Add a video" in Media keeps it in the library from here.
    @ObservationIgnored public var onReady: (@MainActor (ClipEntry) -> Void)?

    public init(media: any ClipMediaTools, directory: URL, uploader: any ClipUploading = ClipS3Uploader(), timing: ClipTiming = ClipTiming()) {
        self.media = media; self.directory = directory; self.uploader = uploader; self.timing = timing
    }

    public func attach(api: (any ClipServing)?, uploader: (any ClipUploading)? = nil) { self.api = api; if let uploader { self.uploader = uploader } }
    public func setCaps(_ c: VideoUploadCapabilities?) { caps = c; leftToday = c?.clipsLeftToday; VideoClipRules.follow(usedSeconds: c?.usedSeconds) }

    public var readyIDs: [String] { VideoClipRules.videoAssets(entries) }
    public var isBusy: Bool { entries.contains { $0.phase.isBusy } }
    public var createGate: VideoClipRules.CreateGate { VideoClipRules.createGate(entries) }
    public var counted: Int { entries.filter { if case .failed = $0.phase { false } else { true } }.count }
    /// How many more clips the picker may offer right now: the ONE total of photos and videos, and the server's clips of today.
    public var allowance: Int { min(VideoClipRules.allowance(caps, leftToday: leftToday, entries: entries), VideoCap.room(attached: counted + libraryVideos + photosAttached)) }
    /// R289: the server's clips of today, not the one total, are what limits the next pick (so the words say "today's clips", never "Full").
    public var limitedByDay: Bool { VideoClipRules.allowance(caps, leftToday: leftToday, entries: entries) < VideoCap.room(attached: counted + libraryVideos + photosAttached) }
    /// Photos already in this video (phone and library): photos and videos share one total (R230). Set by Create.
    public var photosAttached = 0
    /// Videos from the VideoMK library already in this video: they share one cap with the clips from the phone (`VideoCap`). Set by Create.
    public var libraryVideos = 0
    public var isEmpty: Bool { entries.isEmpty }
    public var readyCount: Int { entries.reduce(0) { $0 + ($1.isReady ? 1 : 0) } }

    private func update(_ id: String, _ f: (inout ClipEntry) -> Void) { if let i = entries.firstIndex(where: { $0.id == id }) { f(&entries[i]) } }
    private func entry(_ id: String) -> ClipEntry? { entries.first { $0.id == id } }
    private func fail(_ id: String, _ f: ClipFailure) { update(id) { $0.phase = .failed(f) }; clipBytes[id] = nil; reportBytes() }
    private func reportBytes() { uploadGate?.report("clips", bytes: clipBytes.values.reduce(0, +)) }

    /// A pick: `file` is already a private copy made by the picker (the original is never touched). False when the video already holds all its clips.
    @discardableResult public func add(file: URL, name: String? = nil, filmed: VideoWhen? = nil) -> Bool {
        guard let id = reserve(1).first else { return false }
        provide(id, file: file, name: name, filmed: filmed)
        return true
    }

    /// A batch from the picker, in the order chosen: up to `allowance` entries appear at once (a calm tile each, while the picker copies the files); returns their ids.
    /// Each is then given its file with `provide` (or `provideFailed`). `seqs` are the places in the order attached (one per item of the pick).
    public func reserve(_ count: Int, seqs: [Int?] = []) -> [String] {
        guard caps != nil, count > 0 else { return [] }
        let take = min(count, max(0, allowance))
        guard take > 0 else { return [] }
        var ids: [String] = []
        for i in 0..<take { var e = ClipEntry(); e.seq = i < seqs.count ? seqs[i] : nil; entries.append(e); ids.append(e.id) }
        return ids
    }

    /// Whether the reserved clip is still wanted (the person may have removed it, or closed the question).
    public func isWanted(_ id: String) -> Bool { entry(id) != nil }

    /// The picker could not hand over a reserved clip: its tile says so in the plain words.
    public func provideFailed(_ id: String, problem: ClipProblem = .badFile) { if entry(id) != nil { fail(id, ClipFailure(problem)) } }

    /// A reserved clip's file arrived (a private copy): read it, then it goes straight up (cut on the phone to the server's seconds when it is longer). No question, ever.
    public func provide(_ id: String, file: URL, name: String? = nil, filmed: VideoWhen? = nil) {
        guard let c = caps, entry(id) != nil else { try? FileManager.default.removeItem(at: file); return }
        files[id] = file
        update(id) { $0.name = name.map { String($0.prefix(120)) }; $0.captured = filmed }
        tasks[id] = Task { [weak self] in
            guard let self else { return }
            let key = await Task.detached { ContentIdentity.of(file: file) }.value      // R357: before anything is cut or sent
            guard entry(id) != nil else { return }
            if identities.isRepeat(key, except: id, also: otherIdentities?() ?? []) { dropRepeat(id); return }
            identities.remember(id, key)
            let probe = await media.probe(file)
            guard entry(id) != nil else { return }
            let size = (try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? nil
            let ctype = VideoClipRules.contentType(forExtension: file.pathExtension)
            update(id) { $0.duration = probe?.duration; $0.hasAudio = probe?.hasAudio; $0.width = probe?.width; $0.height = probe?.height; $0.thumbnail = probe?.thumbnail }
            if case .reject(let p) = VideoClipRules.decide(size: size, contentType: ctype, duration: probe?.duration, caps: c) { fail(id, ClipFailure(p)); return }
            types[id] = ctype
            let sound = defaultSound && probe?.hasAudio != false
            update(id) { $0.useAudio = sound; $0.phase = .preparing }
            await run(id)
        }
    }

    /// A copy of a recording that is already in the tray: its tile goes silently (no question, no error) and the count is told once.
    private func dropRepeat(_ id: String) {
        tasks[id]?.cancel(); tasks[id] = nil; types[id] = nil; uncut[id] = nil; clipBytes[id] = nil; reportBytes()
        if let f = files.removeValue(forKey: id) { try? FileManager.default.removeItem(at: f) }
        entries.removeAll { $0.id == id }
        duplicatesSkipped += 1
        onDuplicateSkipped?(duplicatesSkipped)
    }

    /// The Options switch "Use the sound of my videos": clips from now on use it, and clips already made (or on their way) with the other choice are made again with this one.
    public func setSound(_ on: Bool) {
        guard on != defaultSound else { return }
        defaultSound = on
        for e in entries where e.hasAudio != false && (e.useAudio ?? false) != on {
            switch e.phase {
            case .ready, .uploading, .analysing: restart(e.id, keepSound: on, deleting: e.serverID)      // made (or on its way) with the other choice: made again with this one
            default: update(e.id) { $0.useAudio = on }                                                       // not made yet, or failed: it is made with this one
            }
        }
    }

    private func restart(_ id: String, keepSound: Bool, deleting old: String?) {
        update(id) { $0.useAudio = keepSound; $0.phase = .preparing; $0.serverID = nil; $0.info = nil }
        tasks[id]?.cancel()
        tasks[id] = Task { [weak self] in
            guard let self else { return }
            if let old, let api { try? await api.delete(id: old) }
            await run(id)
        }
    }

    private func run(_ id: String) async {
        guard let c = caps, let api, let src = files[id] else { fail(id, ClipFailure(.other)); return }
        // at most two clips are sent at a time; the others wait their turn (their tile says so)
        if gate.isFull { update(id) { if $0.phase == .preparing { $0.phase = .queued } } }
        await gate.acquire()
        var held = true
        defer { if held { gate.release() } }
        if Task.isCancelled { return }
        update(id) { if $0.phase == .queued { $0.phase = .preparing } }
        do {
            guard let ctype = types[id] else { fail(id, ClipFailure(.badFile)); return }
            var file = src, sendType = ctype
            if entry(id)?.trimmedOnPhone != true, uncut[id] == nil, let size = (try? src.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? nil {
                if VideoClipRules.decide(size: size, contentType: ctype, duration: entry(id)?.duration, caps: c) == .trimFirst {
                    let cut = directory.appendingPathComponent("\(UUID().uuidString).mp4")
                    try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                    let ok = await media.trim(src, to: cut, seconds: Double(c.usedSeconds), keepAudio: entry(id)?.useAudio == true)
                    let bytes = ok ? ((try? cut.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? nil) : nil
                    if let p = VideoClipRules.afterTrim(bytes: bytes, caps: c) {
                        try? FileManager.default.removeItem(at: cut)
                        // a failed cut keeps the original (Try again cuts again; "Upload anyway" only when it fits the cap); a cut that is still too big never is
                        if p == .cutFailed { if size <= c.maxBytes { uncut[id] = src }; fail(id, ClipFailure(p, uploadAnyway: size <= c.maxBytes)); return }   // the copy stays so "Try again" can cut again
                        try? FileManager.default.removeItem(at: src); files[id] = nil; fail(id, ClipFailure(p)); return
                    }
                    try? FileManager.default.removeItem(at: src)
                    files[id] = cut; file = cut; sendType = "video/mp4"
                    let thumb = await media.thumbnail(cut)
                    update(id) { $0.trimmedOnPhone = true; if let thumb { $0.thumbnail = thumb } }
                } else if size > c.maxBytes { try? FileManager.default.removeItem(at: src); files[id] = nil; fail(id, ClipFailure(.tooLarge)); return }   // already short, still over the cap
            } else if entry(id)?.trimmedOnPhone == true { sendType = "video/mp4"; file = files[id] ?? src }
            let target = file
            let hash = try await Task.detached { try VideoClipRules.sha256(of: target) }.value
            let size = (try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? nil ?? 0
            clipBytes[id] = Int64(size); reportBytes()
            if let gate = uploadGate {
                await gate.awaitOpen { hold in Task { @MainActor [weak self] in self?.update(id) { $0.phase = .held(wifi: hold == .wifi) } } }
                if Task.isCancelled { return }
            }
            update(id) { $0.phase = .uploading(0) }
            switch try await api.createSlot(size: size, contentType: sendType, useAudio: entry(id)?.useAudio ?? false, sha256: hash, filmed: entry(id)?.captured) {
            case .duplicate(let clip): finish(id, clip)
            case .slot(let sid, let url, let fields, let left):
                if let left { leftToday = left } else { leftToday = max(0, (leftToday ?? 1) - 1) }
                update(id) { $0.serverID = sid }
                let box = ProgressBox()
                try await uploader.upload(file: file, to: url, fields: fields, contentType: sendType) { [weak self] f in
                    let pct = Int(f * 100)
                    guard box.changed(pct) else { return }
                    Task { @MainActor in self?.update(id) { if case .uploading = $0.phase { $0.phase = .uploading(f) } } }
                }
                update(id) { $0.phase = .analysing(slow: false) }
                gate.release(); held = false   // preparing on the server does not hold an upload place
                let first = try await api.analyse(id: sid)
                if first.status != "analysing" && first.status != "pending" { finish(id, first); return }
                await poll(id, sid)
            }
        } catch is CancellationError { return }
        catch { fail(id, VideoClipRules.failure(for: error)) }
    }

    private final class ProgressBox: @unchecked Sendable {
        private let lock = NSLock(); private var last = -1
        func changed(_ p: Int) -> Bool { lock.lock(); defer { lock.unlock() }; if p == last { return false }; last = p; return true }
    }

    private func poll(_ id: String, _ serverID: String) async {
        guard let api else { return }
        let started = timing.now(); var errors = 0
        while !Task.isCancelled {
            let elapsed = timing.now() - started
            if elapsed > VideoClipRules.slowAfter { update(id) { if case .analysing(false) = $0.phase { $0.phase = .analysing(slow: true) } } }
            do { try await timing.sleep(VideoClipRules.pollInterval(elapsed: elapsed)) } catch { return }
            do {
                // R192: the give-up is judged AFTER a status call, never before it: a phone that slept through the wait (or the app in the background) comes back, asks once more, and finds the clip ready
                let s = try await api.status(id: serverID); errors = 0
                if s.status != "analysing" && s.status != "pending" { finish(id, s); return }
                if timing.now() - started > VideoClipRules.giveUp { fail(id, ClipFailure(.stalled)); return }   // asked just now and still not decided: only then
            } catch is CancellationError { return }
            catch let r as ClipRefusal { fail(id, VideoClipRules.failure(for: r)); return }
            catch { errors += 1; if errors >= VideoClipRules.maxStatusErrors { fail(id, ClipFailure(.stalled)); return } }
        }
    }

    private func finish(_ id: String, _ clip: ClipInfo) {
        clipBytes[id] = nil; reportBytes()
        if clip.ready { update(id) { $0.phase = .ready; if !clip.id.isEmpty { $0.serverID = clip.id }; $0.info = clip }; if let e = entry(id) { onReady?(e) } }
        else if clip.status == "rejected" || clip.code == "rejected" { fail(id, ClipFailure(.rejected)) }
        else { fail(id, ClipFailure(.prepFailed, serverMessage: clip.message)) }
    }

    /// Try again after a failure that allows it (a fresh upload; it does not count against today's clips when the server could not check).
    public func retry(_ id: String) {
        guard let e = entry(id), case .failed(let f) = e.phase, f.problem.canRetry else { return }
        let old = e.serverID
        uncut[id] = nil   // try again means cutting again
        update(id) { $0.phase = .preparing; $0.serverID = nil; $0.info = nil }
        tasks[id]?.cancel()
        tasks[id] = Task { [weak self] in
            guard let self else { return }
            if let old, f.problem == .prepFailed, let api { try? await api.delete(id: old) }
            await run(id)
        }
    }

    /// "Upload anyway" after a failed cut, only offered when the original is within the cap: the untouched file goes up and the server trims it.
    public func uploadAnyway(_ id: String) {
        guard let e = entry(id), case .failed(let f) = e.phase, f.problem == .cutFailed, f.uploadAnyway, uncut[id] != nil else { return }
        update(id) { $0.phase = .preparing; $0.serverID = nil; $0.info = nil }
        tasks[id]?.cancel()
        tasks[id] = Task { [weak self] in await self?.run(id) }   // `uncut[id]` set: run() skips the cut
    }

    /// "Keep waiting" after a stall: look at the same clip again.
    public func keepWaiting(_ id: String) {
        guard let e = entry(id), case .failed(let f) = e.phase, f.problem == .stalled, let sid = e.serverID else { return }
        update(id) { $0.phase = .analysing(slow: false) }
        tasks[id]?.cancel()
        tasks[id] = Task { [weak self] in await self?.poll(id, sid) }
    }

    /// The grid sheet removed clips: they leave the screen at once, but nothing stops and nothing is deleted while the Undo window is open (`unhide` puts them back where they were).
    @discardableResult public func hide(_ ids: [String]) -> [(Int, String)] {
        var moved: [(Int, String)] = []
        for id in ids { if let i = entries.firstIndex(where: { $0.id == id }) { held[id] = (entries[i], i); entries.remove(at: i); moved.append((i, id)) } }
        return moved
    }
    public func unhide(_ ids: [String]) {
        let back = ids.compactMap { id in held.removeValue(forKey: id).map { ($0.index, $0.entry) } }
        entries = reinsert(entries, back)
    }
    /// The Undo window ended: now they are removed for real (as `remove`).
    public func commitRemove(_ ids: [String]) {
        for id in ids {
            let e = held.removeValue(forKey: id)?.entry ?? entry(id)
            tasks[id]?.cancel(); tasks[id] = nil; types[id] = nil; uncut[id] = nil; clipBytes[id] = nil; reportBytes()
            if let f = files.removeValue(forKey: id) { try? FileManager.default.removeItem(at: f) }
            entries.removeAll { $0.id == id }
            if let sid = e?.serverID, let api { Task { try? await api.delete(id: sid) } }
        }
    }

    /// Take a clip out: everything for it stops, its private copy goes, and the server is asked to delete its record (a clip a made video uses keeps its own copy).
    public func remove(_ id: String) {
        let e = entry(id)
        tasks[id]?.cancel(); tasks[id] = nil; types[id] = nil; uncut[id] = nil; clipBytes[id] = nil; identities.forget(id); reportBytes()
        if let f = files.removeValue(forKey: id) { try? FileManager.default.removeItem(at: f) }
        entries.removeAll { $0.id == id }
        if let sid = e?.serverID, let api { Task { try? await api.delete(id: sid) } }
    }

    /// Asks the server about clips of an earlier request ("Edit and send again"): the ones still ready (at most the video's room) come back on the draft as ready; returns how many were left out.
    public func restore(_ previous: [ClipEntry]) async -> Int {
        let known = Set(entries.compactMap(\.serverID))
        let api = self.api
        let r = await AttachRestore.clips(previous.filter { $0.serverID.map { !known.contains($0) } ?? false }, room: max(0, VideoCap.room(attached: counted + libraryVideos + photosAttached))) { sid in
            guard let api else { return .unknown }
            return await AttachRestore.ask { try await api.status(id: sid) }
        }
        entries.append(contentsOf: r.entries.map { ClipEntry(id: UUID().uuidString, name: $0.name, phase: .ready, useAudio: $0.useAudio, hasAudio: $0.hasAudio, duration: $0.duration, width: $0.width, height: $0.height, thumbnail: $0.thumbnail, serverID: $0.serverID, info: $0.info) })
        return r.gone
    }

    /// The clip left the screen but its record stays (the library keeps it now): only the local copy goes, the server is not asked to delete anything.
    public func forget(_ id: String) {
        tasks[id]?.cancel(); tasks[id] = nil; types[id] = nil; uncut[id] = nil; clipBytes[id] = nil; reportBytes()
        if let f = files.removeValue(forKey: id) { try? FileManager.default.removeItem(at: f) }
        entries.removeAll { $0.id == id }
        identities.forget(id)
    }

    /// After a video was started: the clips belong to it. Local copies go; the server records stay.
    public func clearAfterSend() {
        tasks.values.forEach { $0.cancel() }; tasks = [:]; types = [:]; uncut = [:]; clipBytes = [:]; reportBytes()
        files.values.forEach { try? FileManager.default.removeItem(at: $0) }; files = [:]
        entries = []; identities.reset(); duplicatesSkipped = 0
    }

    /// Discard the draft: stop, delete local copies and the server records of the clips (nothing used them).
    public func discard() { for id in entries.map(\.id) { remove(id) } }

    /// An app start removes what a killed process left.
    public func wipe() { clearAfterSend(); try? FileManager.default.removeItem(at: directory) }

    public var filesOnDisk: Int { files.values.filter { FileManager.default.fileExists(atPath: $0.path) }.count }

    #if DEBUG
    public func debugSet(_ list: [ClipEntry]) { entries = list }
    #endif
}
