import Foundation

// R315 (part of R314): the iPhone uploads a person's whole video recording exactly as Android does (Android R253/R294/R315: core/RawVideos.kt `WholeRules`, core/UploadBackoff.kt, core/MediaWaits.kt).
// Where the server says `capabilities.video_upload.whole_file`, a phone video longer than `whole_file_limits.light_seconds` (or of unknown length) is NOT cut to its first seconds: it goes up whole as a
// transient My media upload (`transient: true`: not shown in My media) through the same queue as My media videos (`RawVideoQueue`), and Create sends it as a `library_media` entry `{id, start: 0, sound}`.
// A request can be saved while such a video is still uploading or being prepared: it is a `MediaWait` of the request, and the saved-request queue sends generate when every wait is ready.
// Pure Swift: every rule here runs in `swift test`.

/// `capabilities.video_upload.whole_file_limits`. Lenient: a missing or invalid number takes the default.
public struct WholeFileLimits: Codable, Sendable, Equatable {
    public var maxBytes: Int, maxSeconds: Int, lightSeconds: Int, transientDays: Int, transientBytes: Int
    enum CodingKeys: String, CodingKey { case maxBytes = "max_bytes", maxSeconds = "max_seconds", lightSeconds = "light_seconds", transientDays = "transient_days", transientBytes = "transient_bytes" }
    public static let standard = WholeFileLimits(maxBytes: RawVideoRules.defaultMaxFileBytes, maxSeconds: RawVideoRules.defaultMaxSeconds, lightSeconds: 20, transientDays: 7, transientBytes: 20_000_000_000)
    public init(maxBytes: Int, maxSeconds: Int, lightSeconds: Int, transientDays: Int, transientBytes: Int) {
        self.maxBytes = maxBytes; self.maxSeconds = maxSeconds; self.lightSeconds = lightSeconds; self.transientDays = transientDays; self.transientBytes = transientBytes
    }
    public init(from d: Decoder) throws {
        let c = try d.container(keyedBy: CodingKeys.self), s = WholeFileLimits.standard
        func n(_ k: CodingKeys, _ fallback: Int) -> Int { (try? c.decode(Double.self, forKey: k)).flatMap { $0 > 0 && $0 < 9e15 ? Int($0) : nil } ?? fallback }
        maxBytes = n(.maxBytes, s.maxBytes); maxSeconds = n(.maxSeconds, s.maxSeconds); lightSeconds = n(.lightSeconds, s.lightSeconds)
        transientDays = n(.transientDays, s.transientDays); transientBytes = n(.transientBytes, s.transientBytes)
    }
}

/// Which road a picked phone video takes.
public enum VideoRoute: Sendable, Equatable { case whole, clip }

public enum WholeRules {
    /// Does this phone video go up whole? Only where the server says `whole_file`, and only when it is longer than the light threshold (an unknown length goes whole too: it cannot be cut on the phone either).
    public static func isWhole(_ caps: VideoUploadCapabilities?, duration: Double?) -> Bool {
        guard let caps, caps.wholeFile else { return false }
        guard let duration else { return true }
        return duration > Double(caps.whole.lightSeconds)
    }

    /// The road of one pick. A short video keeps the clip road, unless the clip road has no room left (`clipRoom` 0: today's clips are used): it then goes up whole too, it is never refused for that.
    public static func route(_ caps: VideoUploadCapabilities?, duration: Double?, clipRoom: Int) -> VideoRoute {
        guard let caps, caps.wholeFile else { return .clip }
        return isWhole(caps, duration: duration) || clipRoom <= 0 ? .whole : .clip
    }

    /// "2 min", "1 h", "4 h 10 min": whole minutes, rounded up, never less than one.
    public static func lengthText(_ seconds: Double) -> String {
        let minutes = max(1, Int((max(0, seconds) / 60).rounded(.up)))
        let h = minutes / 60, m = minutes % 60
        return h == 0 ? tr("cx.eta.min", m) : m == 0 ? tr("cx.eta.h", h) : tr("cx.eta.h_min", h, m)
    }

    /// "This video is 5 h. The most we can use is 4 h."
    public static func tooLongText(seconds: Double, max: Int) -> String { tr("cx.wf.too_long", lengthText(seconds), lengthText(Double(max))) }

    /// The room the phone must still have before a whole video is taken in: the picker's own copy is MOVED (no second copy), but each part on its way is a file of the slot's part size (64 MiB for
    /// a file over 2 GiB; a video up to 100 MB is one form of its own size), three videos at a time.
    public static let minFreeBytes = 600 * 1024 * 1024
    public static func hasRoom(freeBytes: Int?) -> Bool { freeBytes.map { $0 >= minFreeBytes } ?? true }
}

/// R315 (Android R294, `UploadBackoff`): the automatic tries of an upload that failed in a way a retry can fix: 5 s, 15 s, 30 s, 1, 2, 5, 10 min, then every 15 min (each plus or minus 20 %), and after an
/// hour of failures in a row the person is asked.
public enum UploadBackoff {
    public static let ladder: [Double] = [5, 15, 30, 60, 120, 300, 600]
    public static let tail: Double = 900
    public static let giveUp: Double = 3600
    public static let spread = 0.2

    /// The wait before try number `failures` + 1, without the spread (`failures` 1 = the first failure just happened).
    public static func base(failures: Int) -> Double { failures <= 0 ? 0 : failures <= ladder.count ? ladder[failures - 1] : tail }
    /// The wait with its spread; `unit` is a 0...1 random number (0.5 = no change).
    public static func delay(failures: Int, unit: Double) -> Double { base(failures: failures) * (1 - spread + 2 * spread * min(1, max(0, unit))) }

    /// Problems a retry can fix: the connection, a time-out or a server hiccup, an expired link, a part the storage refused, the server pausing for a while, or a failure nobody could name.
    public static func autoRetry(_ p: RawProblem) -> Bool { switch p { case .offline, .upload, .server, .paused, .other: true; default: false } }

    public enum Decision: Sendable, Equatable { case retry(at: Double, failures: Int, since: Double), giveUp }

    /// `failures` and `since` are the streak so far (0 and 0: none).
    public static func decide(retryable: Bool, failures: Int, since: Double, now: Double, unit: Double) -> Decision {
        guard retryable else { return .giveUp }
        let start = since > 0 ? since : now
        if now - start >= giveUp { return .giveUp }
        let n = failures + 1
        return .retry(at: now + delay(failures: n, unit: unit), failures: n, since: start)
    }
}

// MARK: the videos a saved request waits for

/// One whole phone video the request is waiting for. `id` is the id the draft knew it by (the whole-video queue's item).
public struct MediaWait: Codable, Sendable, Equatable {
    public var id: String
    public var seconds: Double?
    public var sound: Bool
    public var bytes: Int
    public init(id: String, seconds: Double? = nil, sound: Bool = false, bytes: Int = 0) { self.id = id; self.seconds = seconds; self.sound = sound; self.bytes = bytes }
}

/// What became of a `MediaWait`.
public enum WaitState: Sendable, Equatable {
    /// Done: `serverID` is the library item the request sends.
    case ready(serverID: String)
    /// On its way: `percent` 0...100.
    case busy(percent: Int)
    /// Held by the network rule: `wifi` true = waiting for Wi-Fi, false = waiting for a connection. It goes on by itself.
    case held(wifi: Bool)
    /// It failed in a way a retry can fix and the app tries again by itself: not a failure the person has to act on.
    case backoff(percent: Int)
    /// It did not make it. `canRetry`: Try again can help. `text`: the reason in plain words.
    case failed(canRetry: Bool, text: String?)
    /// Nobody knows it any more.
    case lost
}

/// The device side of the waits (the whole-video queue).
public protocol MediaSource: Sendable {
    func state(_ w: MediaWait) async -> WaitState
    /// Try again on a wait that failed.
    func retry(_ w: MediaWait) async
    /// The request has taken this wait's result: what the phone kept for it can go (the uploaded copy stays: the video uses it).
    func release(_ w: MediaWait) async
    /// The request was removed: it stops uploading and everything kept for it goes (a transient copy on the server too).
    func cancel(_ w: MediaWait) async
}

/// How the whole-video queue reads as `WaitState`s (pure).
public enum WaitMapping {
    public static func ofRaw(_ i: RawItem?) -> WaitState {
        guard let i else { return .lost }
        switch i.phase {
        case .ready, .duplicate: return (i.libID ?? i.item?.id ?? (i.phase == .ready ? i.serverID : nil)).map { .ready(serverID: $0) } ?? .failed(canRetry: false, text: nil)
        case .failed:
            guard let f = i.failure else { return .failed(canRetry: true, text: nil) }
            return f.problem == .offline ? .held(wifi: false) : .failed(canRetry: f.problem.retry, text: f.text)
        case .processing: return .busy(percent: 99)
        case .uploading: return .busy(percent: min(99, i.percent))
        case .waiting: return i.held ? .held(wifi: true) : i.retryAt > 0 ? .backoff(percent: min(99, i.percent)) : .busy(percent: min(99, i.percent))
        }
    }

    /// How a whole video reads on its tile in Create.
    public static func itemState(_ i: RawItem) -> ItemState {
        switch ofRaw(i) {
        case .ready: .ready
        case .busy(let p), .backoff(let p): i.phase == .waiting && i.sent == 0 && i.retryAt == 0 ? .waiting : .sending(percent: p)
        case .held(let wifi): .held(wifi: wifi)
        case .failed(let canRetry, _): .failed(canRetry: canRetry)
        case .lost: .failed(canRetry: false)
        }
    }
}

/// What the card of a request that waits for videos says.
public enum VideoNote: Codable, Sendable, Equatable { case uploading(percent: Int), wifi, offline }

/// What a request that waits for videos looks like, from the states of its waits.
public struct WaitView: Sendable, Equatable {
    public var total = 0, ready = 0, busy = 0, heldWifi = 0, heldOffline = 0, backoff = 0, failed = 0, lost = 0, retryable = 0, percent = 100
    /// The one reason of a single failed video, in plain words.
    public var text: String?
    public var finished: Bool { ready == total }
    public var countFailed: Int { failed + lost }
    /// Something went wrong and only the person can decide.
    public var blocked: Bool { failed + lost > 0 && busy + heldWifi + heldOffline + backoff == 0 }
    public var note: VideoNote { heldWifi > 0 && busy == 0 ? .wifi : heldOffline > 0 && busy == 0 && backoff == 0 ? .offline : .uploading(percent: percent) }
}

public enum MediaWaits {
    public static func view(_ states: [WaitState]) -> WaitView {
        var v = WaitView(); var sum = 0; var texts: [String?] = []
        v.total = states.count
        for s in states {
            switch s {
            case .ready: v.ready += 1; sum += 100
            case .busy(let p): v.busy += 1; sum += min(100, max(0, p))
            case .backoff(let p): v.backoff += 1; sum += min(100, max(0, p))
            case .held(let wifi): if wifi { v.heldWifi += 1 } else { v.heldOffline += 1 }
            case .failed(let canRetry, let text): v.failed += 1; if canRetry { v.retryable += 1 }; texts.append(text)
            case .lost: v.lost += 1; texts.append(nil)
            }
        }
        v.percent = states.isEmpty ? 100 : sum / states.count
        v.text = texts.count == 1 ? texts[0] : nil
        return v
    }

    /// The request with every wait that is ready moved in: a whole video is a library id with `{start 0, sound}`. Returns the waits that were taken (the source is told after the caller saved).
    public static func take(_ job: QueuedCreate, states: [WaitState]) -> (QueuedCreate, [MediaWait]) {
        let waits = job.waits ?? []
        guard !waits.isEmpty, states.count == waits.count else { return (job, []) }
        var j = job, taken: [MediaWait] = [], left: [MediaWait] = []
        for (w, s) in zip(waits, states) {
            guard case .ready(let sid) = s else { left.append(w); continue }
            if !j.library.contains(sid) { j.library.append(sid) }
            j.choices[sid] = LibraryChoice(start: 0, sound: w.sound)
            taken.append(w)
        }
        j.waits = left.isEmpty ? nil : left
        return (j, taken)
    }

    /// The words of a request whose videos did not upload: "1 video didn't upload. <the reason>".
    public static func failedText(_ v: WaitView) -> String {
        let head = tr("queue.videos_failed", max(1, v.countFailed))
        guard v.countFailed == 1, let t = v.text?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty else { return head }
        return head + ". " + t
    }
}

/// R315: a recording that is attached is never left out of the video because Create was tapped early, and the request check is never told "nothing attached" about it.
public enum CreateHold {
    /// The most `videos_pending` the server takes (it reads a larger number as none, so it is capped here).
    public static let maxPending = 100

    /// Attached and still on its way: uploading, being prepared, held by the network rule, waiting for its next automatic try, or failed in a way "Try again" can fix. Not: ready, failed for good, or lost.
    public static func pending(_ s: WaitState) -> Bool {
        switch s { case .busy, .held, .backoff: true; case .failed(let canRetry, _): canRetry; case .ready, .lost: false }
    }

    /// `videos_pending` of the request check: the phone videos of the draft that have no id to send yet (`states`: every whole video; `clipsBusy`: clips still being cut, sent or prepared) and the picks
    /// still being read (`arriving`).
    public static func videosPending(_ states: [WaitState], clipsBusy: Int = 0, arriving: Int = 0) -> Int {
        min(maxPending, max(0, states.filter(pending).count + max(0, clipsBusy) + max(0, arriving)))
    }

    /// What Create does when it is tapped. `.hold`: a picked video is still being read (or a short clip is still on its way): Create waits on the screen and goes on by itself when it is a tile.
    /// `.remove`: a video did not upload and is still on the draft: the person removes it (or tries it again) first; nothing is left out without a word. `.go`: the request is saved now; whole
    /// videos still uploading go with it as waits and generate is sent when they are ready.
    public enum Decision: Sendable, Equatable { case go, hold, remove }
    public static func decide(clips: VideoClipRules.CreateGate, whole: [WaitState], arriving: Int) -> Decision {
        if arriving > 0 || clips == .wait { return .hold }
        if clips == .remove || whole.contains(where: { s in switch s { case .failed, .lost: true; default: false } }) { return .remove }
        return .go
    }
}

/// The whole-video queue as the saved requests see it.
public struct RawQueueMediaSource: MediaSource {
    let queue: RawVideoQueue
    let kick: @Sendable () -> Void
    public init(queue: RawVideoQueue, kick: @escaping @Sendable () -> Void = {}) { self.queue = queue; self.kick = kick }
    public func state(_ w: MediaWait) async -> WaitState { WaitMapping.ofRaw(await queue.snapshot().first { $0.id == w.id }) }
    public func retry(_ w: MediaWait) async { await queue.retry(w.id); await queue.tryNow(w.id); kick() }
    public func release(_ w: MediaWait) async { await queue.acknowledge([w.id]) }
    public func cancel(_ w: MediaWait) async { await queue.remove(w.id) }
}
