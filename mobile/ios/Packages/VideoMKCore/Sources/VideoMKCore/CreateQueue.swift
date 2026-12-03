import Foundation

// R205, durable Create (docs/CREATE_FIRE_AND_FORGET_DESIGN.md, WP3), the iPhone half; the Android half is `CreateQueue.kt` and the two behave the same.
//
// Tapping Create writes the whole request to the phone at once (words, options, the photos as files, the My media choices). `CreateQueueRunner` then uploads what has no server id yet and
// calls generate with the request's own id. Every step is saved, so a lost connection, a killed app or a restart only means "continue from the last saved step" (the app resumes the queue
// when it opens, when iOS wakes it for a finished background transfer, and when iOS grants a background refresh). A lost connection is never a failure: the card says it is paused and the
// work goes on by itself; only a server that keeps failing (not the network) ends in "Couldn't send", with Try again and Remove.

public enum QueueStatus: String, Codable, Sendable { case waiting, sending, paused, accepted, failed }

/// R340: the review of a saved request said the balance cannot pay for it. Not an error: the card says "Needs credits" with Get credits, and the request goes on by itself once credits are there.
public struct NeedsCredits: Codable, Sendable, Equatable {
    public var needed: Int, balance: Int
    public init(needed: Int, balance: Int) { self.needed = needed; self.balance = balance }
}

/// R340: what the silent re-review (after a 409 `price_changed`) answered.
public enum PriceRefresh: Sendable, Equatable {
    /// The review priced it again: Create is sent once more with this token.
    case token(String)
    case needsCredits(needed: Int, balance: Int)
    /// The review could not answer (offline, slow, an older server): Create goes on without a token, as it always allowed.
    case unavailable
}

/// One photo of the request: where it is saved on the phone, what was read from it, and its id on the server once it is up.
public struct QueuedFile: Codable, Sendable, Equatable {
    public var ref: String
    public var taken: String?
    public var lat: Double?
    public var lon: Double?
    public var serverID: String?
    /// R296: where `taken` came from and its zone; optional, an older saved request has neither.
    public var src: String?
    public var tz: String?
    public init(ref: String, taken: String? = nil, lat: Double? = nil, lon: Double? = nil, serverID: String? = nil, src: String? = nil, tz: String? = nil) { self.ref = ref; self.taken = taken; self.lat = lat; self.lon = lon; self.serverID = serverID; self.src = src; self.tz = tz }
    public var meta: PhotoMeta? { let m = PhotoMeta(taken: taken, lat: lat, lon: lon, src: src, tz: tz); return m.isEmpty ? nil : m }
}

public struct QueuedCreate: Codable, Sendable, Equatable {
    /// The request id: the key the server makes the video's id from, so a replay can never make or charge a second video.
    public var id: String
    /// The account that asked: a request is only ever sent by that account.
    public var owner: String?
    public var brief: String
    /// What the card calls it when the request has no words (a presentation: its file name); `brief` is what is shown.
    public var shownTitle: String
    public var options: CreateOptions
    public var files: [QueuedFile]
    public var library: [String]
    public var choices: [String: LibraryChoice]
    public var intake: [String: String]?
    public var deckID: String?
    /// R408: the attached text (a pasted text, a text file, a PDF read as text): sent as the typed `documents` field. Optional: an older saved request has none.
    public var documents: [DocRef]?
    /// What the person typed next to a presentation (the card may show the file name instead).
    public var deckPrompt: String?
    public var deckSendsMinutes: Bool
    public var dictation: [String]
    public var clips: [String]
    /// R252: the price the person was shown (`price_token` of the quote); sent with the request, so the price charged is never above it.
    public var priceToken: String?
    /// R340: set while the review says the balance is short. Optional: an older saved request has none.
    public var needsCredits: NeedsCredits?
    /// R340: silent re-reviews already made after a 409 `price_changed` (at most `ReReviewBudget.max` per run of the request).
    public var priceAttempts: Int?
    /// R340: the Create screen is still open on this request (held start): a 409 hands the new number back to its confirmation card instead of re-sending by itself.
    public var holdOnPriceChange: Bool?
    public var createdAt: Date
    public var status: QueueStatus
    /// Tries that failed for a reason other than the network (the server answered with a hiccup): `QueueBackoff.maxTries` of them end it.
    public var attempts: Int
    /// Tries in a row that could not reach the server: they only lengthen the wait (to 30 minutes) and never end the request.
    public var networkFailures: Int
    public var nextAttemptAt: Date?
    public var message: String?
    public var editable: Bool
    public var videoID: String?
    public var firstVideo: Bool
    public var note: String?
    /// R315 (Android R253): whole phone videos of the request that have no library id yet (still uploading or being prepared). The request waits on the phone and generate is sent when none is left.
    /// Optional: an older saved request has none.
    public var waits: [MediaWait]?
    /// R315: what the card says while the request waits for its videos.
    public var videoNote: VideoNote?

    public init(id: String = UUID().uuidString, owner: String? = nil, brief: String, shownTitle: String? = nil, options: CreateOptions, files: [QueuedFile] = [], library: [String] = [], choices: [String: LibraryChoice] = [:], intake: [String: String]? = nil,
                deckID: String? = nil, deckPrompt: String? = nil, deckSendsMinutes: Bool = true, dictation: [String] = [], clips: [String] = [], priceToken: String? = nil, documents: [DocRef] = [], createdAt: Date = .now, status: QueueStatus = .waiting) {
        self.documents = documents.isEmpty ? nil : documents
        self.id = id; self.owner = owner; self.brief = brief; self.shownTitle = shownTitle ?? brief; self.options = options; self.files = files; self.library = library; self.choices = choices; self.intake = intake
        self.deckID = deckID; self.deckPrompt = deckPrompt; self.deckSendsMinutes = deckSendsMinutes; self.dictation = dictation; self.clips = clips; self.priceToken = priceToken; self.createdAt = createdAt; self.status = status
        attempts = 0; networkFailures = 0; nextAttemptAt = nil; message = nil; editable = false; videoID = nil; firstVideo = false; note = nil
    }

    public var filesDone: Int { files.filter { $0.serverID != nil }.count }
    /// R315: the card of a request whose photos are up and whose videos are not: their share, or what holds them.
    var videoState: PendingVideo.State? {
        guard !(waits ?? []).isEmpty, let videoNote else { return nil }
        switch videoNote { case .uploading(let p): return .uploadingVideos(percent: p); case .wifi: return .waitingWifi; case .offline: return .paused }
    }
    public var filesLeft: Bool { files.contains { $0.serverID == nil } }

    /// What the Videos card shows for this request.
    public func toPending() -> PendingVideo {
        let state: PendingVideo.State
        switch status {
        case .waiting where needsCredits != nil: state = .needsCredits(needed: needsCredits?.needed ?? 0, balance: needsCredits?.balance ?? 0)
        case .waiting: state = (!files.isEmpty && filesLeft && filesDone > 0) ? .uploading(done: filesDone, total: files.count) : videoState ?? .waiting
        case .sending: state = (!files.isEmpty && filesLeft) ? .uploading(done: filesDone, total: files.count) : videoState ?? .sending
        case .paused: state = filesLeft ? .paused : videoState ?? .paused
        case .accepted: state = .accepted(videoID: videoID ?? "")
        case .failed: state = .failed(message ?? "")
        }
        var p = PendingVideo(id: id, brief: shownTitle, options: options, photoCount: files.count, state: state, createdAt: createdAt)
        p.editable = status == .failed && editable
        return p
    }
}

/// How long to wait before the next try: 15 s, 30 s, 1 min, 2, 5, 10, 20, then 30 minutes for as long as it takes.
public enum QueueBackoff {
    static let steps: [TimeInterval] = [15, 30, 60, 120, 300, 600, 1200, 1800]
    public static let maxTries = 5
    public static let parallelFiles = 3
    public static func delay(failures: Int) -> TimeInterval { steps[min(max(failures - 1, 0), steps.count - 1)] }
}

/// What an error means for a queued request. Pure.
public enum QueueVerdict: Equatable, Sendable {
    /// No connection (or the connection broke): wait, never fail.
    case network
    /// The server had a hiccup: try again later, and give up after `QueueBackoff.maxTries`.
    case transient
    case signedOut
    /// Sending the same request again would be refused again (`editable`: edit it first) or needs the person (credits, a plan).
    case terminal(message: String, editable: Bool)
    /// R340: a 409 `price_changed`: nothing was charged; review again silently (see `CreateQueueRunner`).
    case priceChanged

    /// `uploading`: the error came while a photo went up (a refused photo post is a hiccup of the storage link, which a fresh link fixes).
    public static func of(_ e: APIError, uploading: Bool) -> QueueVerdict {
        switch e {
        case .network: return .network
        case .server: return .transient
        case .priceChanged: return .priceChanged      // R340: never an error row: the request is reviewed again by itself
        case .unauthorized: return .signedOut
        case .invalid(let m): return uploading ? .transient : terminal(e, message: m)
        default: return terminal(e, message: e.message)
        }
    }

    private static func terminal(_ e: APIError, message: String) -> QueueVerdict {
        // a refusal of the request itself (not a lost connection or a server hiccup) is read in plain words and edited, never sent again as it was
        let plain = RejectText.plain(e.message)
        var deterministic = plain.editable
        switch e { case .blocked, .paused, .firstVideoBudget, .tooManyVideos: deterministic = true; default: break }
        return .terminal(message: plain.editable ? (plain.text ?? e.message) : e.message, editable: deterministic)
    }
}

/// Saves requests on the phone. Photos are separate files (a request can have a hundred).
public protocol CreateQueueStore: Sendable {
    func all() -> [QueuedCreate]
    func load(_ id: String) -> QueuedCreate?
    func save(_ job: QueuedCreate) throws
    /// The request, its photos and everything else it saved.
    func delete(_ id: String)
    /// Only the photos (the server has the request: they are not needed any more).
    func deleteFiles(_ id: String)
    /// Saves a photo; the returned reference is what `readFile` takes.
    func putFile(id: String, index: Int, data: Data) throws -> String
    func readFile(_ ref: String) -> Data?
}

/// One JSON file per request (written atomically, so a kill never leaves half a request) and a folder of photos beside it. Unknown or broken files read as nothing.
public final class FileCreateQueueStore: CreateQueueStore, @unchecked Sendable {
    private let dir: URL
    private let lock = NSLock()
    public init(directory: URL) { dir = directory }

    private func safe(_ id: String) -> Bool { !id.isEmpty && id.allSatisfy { $0.isLetter || $0.isNumber || $0 == "-" || $0 == "_" } }
    private func jobURL(_ id: String) -> URL { dir.appendingPathComponent("\(id).json") }
    private static let encoder: JSONEncoder = { let e = JSONEncoder(); e.dateEncodingStrategy = .secondsSince1970; return e }()
    private static let decoder: JSONDecoder = { let d = JSONDecoder(); d.dateDecodingStrategy = .secondsSince1970; return d }()

    public func all() -> [QueuedCreate] {
        lock.withLock {
            let names = (try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []
            return names.filter { $0.hasSuffix(".json") }.compactMap { n in (try? Data(contentsOf: dir.appendingPathComponent(n))).flatMap { try? Self.decoder.decode(QueuedCreate.self, from: $0) } }
        }
    }
    public func load(_ id: String) -> QueuedCreate? {
        guard safe(id) else { return nil }
        return lock.withLock { (try? Data(contentsOf: jobURL(id))).flatMap { try? Self.decoder.decode(QueuedCreate.self, from: $0) } }
    }
    public func save(_ job: QueuedCreate) throws {
        guard safe(job.id) else { throw CocoaError(.fileWriteInvalidFileName) }
        try lock.withLock {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            try Self.encoder.encode(job).write(to: jobURL(job.id), options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])   // readable by a background wake after the first unlock
        }
    }
    public func delete(_ id: String) { guard safe(id) else { return }; lock.withLock { try? FileManager.default.removeItem(at: jobURL(id)) }; deleteFiles(id) }
    public func deleteFiles(_ id: String) { guard safe(id) else { return }; lock.withLock { try? FileManager.default.removeItem(at: dir.appendingPathComponent(id, isDirectory: true)) } }
    public func putFile(id: String, index: Int, data: Data) throws -> String {
        guard safe(id) else { throw CocoaError(.fileWriteInvalidFileName) }
        return try lock.withLock {
            let folder = dir.appendingPathComponent(id, isDirectory: true)
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            try data.write(to: folder.appendingPathComponent("p\(index).jpg"), options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
            return "\(id)/p\(index).jpg"
        }
    }
    public func readFile(_ ref: String) -> Data? {
        guard !ref.contains(".."), !ref.hasPrefix("/") else { return nil }
        return lock.withLock { try? Data(contentsOf: dir.appendingPathComponent(ref)) }
    }
}

/// For tests and previews.
public final class MemoryCreateQueueStore: CreateQueueStore, @unchecked Sendable {
    private let lock = NSLock()
    private var jobs: [String: QueuedCreate] = [:]
    private var order: [String] = []
    private var files: [String: Data] = [:]
    public init() {}
    public func all() -> [QueuedCreate] { lock.withLock { order.compactMap { jobs[$0] } } }
    public func load(_ id: String) -> QueuedCreate? { lock.withLock { jobs[id] } }
    public func save(_ job: QueuedCreate) throws { lock.withLock { if jobs[job.id] == nil { order.append(job.id) }; jobs[job.id] = job } }
    public func delete(_ id: String) { lock.withLock { jobs[id] = nil; order.removeAll { $0 == id } }; deleteFiles(id) }
    public func deleteFiles(_ id: String) { lock.withLock { for k in files.keys where k.hasPrefix(id + "/") { files[k] = nil } } }
    public func putFile(id: String, index: Int, data: Data) throws -> String { lock.withLock { let ref = "\(id)/p\(index).jpg"; files[ref] = data; return ref } }
    public func readFile(_ ref: String) -> Data? { lock.withLock { files[ref] } }
    public var fileCount: Int { lock.withLock { files.count } }
}

/// What the runner needs from the network: one photo up (resumable behind the scenes), and the generate call.
public protocol CreateQueueTransport: Sendable {
    /// Uploads one photo and returns its id on the server. `key` is stable for the photo (the same one on every try), so a transfer that is already running or already finished is picked up, not repeated.
    /// `waiting` is called when the transfer is held back by a missing connection (the system keeps it and goes on by itself): the card then says "Paused: no connection".
    func uploadPhoto(key: String, data: Data, waiting: @escaping @Sendable () -> Void) async throws -> String
    func startVideo(_ job: QueuedCreate, media: [String], mediaMeta: [String: PhotoMeta]) async throws -> StartedVideo
    /// R340: after a 409 `price_changed` (nothing was charged, no row exists): review the saved request again and answer with the new token. Default: no review available.
    func refreshPrice(_ job: QueuedCreate, media: [String]) async -> PriceRefresh
}

public extension CreateQueueTransport {
    func refreshPrice(_ job: QueuedCreate, media: [String]) async -> PriceRefresh { .unavailable }
}

/// What was told to the app about the queue (the Videos list listens).
public enum QueueEvent: Sendable, Equatable {
    case changed(QueuedCreate)
    /// The server took the request; `started` has what its answer said, when this process got it.
    case accepted(QueuedCreate, StartedVideo?)
    case removed(String)
}

/// Plans the next run when the app may not be around (a background refresh); nothing in tests.
public protocol CreateQueueScheduling: Sendable {
    func schedule(after seconds: TimeInterval)
}

/// A local notification when a send that went on while the app was away ended, either way (until there is push).
public protocol CreateQueueNotifying: Sendable {
    func sent(_ job: QueuedCreate)
    func couldNotSend(_ job: QueuedCreate)
}

public enum QueueRunResult: Sendable, Equatable {
    case accepted(QueuedCreate)
    /// Not done: `after` seconds from now it tries again by itself (or sooner when the connection is back).
    case retry(QueuedCreate, after: TimeInterval)
    /// It will not go on by itself. `error` is what stopped it, when this run saw it.
    case terminal(QueuedCreate, APIError?)
    /// Nobody is signed in (or the session ended): nothing was lost, it goes on after the next sign-in.
    case signedOut
    case gone
}

/// Runs queued requests. One run per request at a time (a second asker joins the run in progress); every step is saved before the next, so a run that dies anywhere is simply continued by the
/// next one: files that have a server id are never uploaded again, and generate is always called with the request's own id.
public actor CreateQueueRunner {
    private let store: any CreateQueueStore
    private let transport: any CreateQueueTransport
    private let owner: @Sendable () -> String?
    private let now: @Sendable () -> Date
    private let replayDelay: Duration
    private let maxTries: Int
    private let parallelFiles: Int
    private let scheduler: (any CreateQueueScheduling)?
    private let notifier: (any CreateQueueNotifying)?
    /// R315: the whole phone videos a request may be waiting for, and how often their state is looked at while it waits.
    private let media: (any MediaSource)?
    private let waitPoll: Duration
    private var listener: (@Sendable (QueueEvent) -> Void)?
    private var running: [String: Task<QueueRunResult, Never>] = [:]

    public init(store: any CreateQueueStore, transport: any CreateQueueTransport, owner: @escaping @Sendable () -> String?, now: @escaping @Sendable () -> Date = { .now },
                replayDelay: Duration = .milliseconds(1500), maxTries: Int = QueueBackoff.maxTries, parallelFiles: Int = QueueBackoff.parallelFiles,
                scheduler: (any CreateQueueScheduling)? = nil, notifier: (any CreateQueueNotifying)? = nil, media: (any MediaSource)? = nil, waitPoll: Duration = .seconds(2)) {
        self.media = media; self.waitPoll = waitPoll
        self.store = store; self.transport = transport; self.owner = owner; self.now = now; self.replayDelay = replayDelay; self.maxTries = maxTries; self.parallelFiles = max(1, parallelFiles)
        self.scheduler = scheduler; self.notifier = notifier
    }

    public func setListener(_ l: (@Sendable (QueueEvent) -> Void)?) { listener = l }
    private func emit(_ e: QueueEvent) { listener?(e) }

    /// The requests of the signed-in account (finished ones the app has not yet taken over included), newest first.
    public func jobs() -> [QueuedCreate] { let me = owner(); return store.all().filter { $0.owner == nil || $0.owner == me }.sorted { $0.createdAt > $1.createdAt } }
    public func job(_ id: String) -> QueuedCreate? { store.load(id) }
    public func photos(of job: QueuedCreate) -> [RestoredPhoto] { job.files.compactMap { f in store.readFile(f.ref).map { RestoredPhoto(data: $0, meta: f.meta) } } }

    /// Saves a new request (its photos as files). The card is already on screen: this only makes it durable.
    @discardableResult public func enqueue(_ job: QueuedCreate, photos: [Data], metas: [PhotoMeta?], serverIDs: [String?] = []) throws -> QueuedCreate {
        var saved = job
        saved.owner = job.owner ?? owner()
        saved.files = try photos.enumerated().map { i, data in
            let ref = try store.putFile(id: job.id, index: i, data: data)
            let m = metas.indices.contains(i) ? metas[i] : nil
            return QueuedFile(ref: ref, taken: m?.taken, lat: m?.lat, lon: m?.lon, serverID: serverIDs.indices.contains(i) ? serverIDs[i] : nil, src: m?.src, tz: m?.tz)      // R252: a photo that went up at attach keeps its id
        }
        try store.save(saved)
        emit(.changed(saved))
        scheduler?.schedule(after: 15 * 60)   // if the app is killed before its own first try ends, iOS is asked to look again
        return saved
    }

    public func run(_ id: String) async -> QueueRunResult {
        if let t = running[id] { return await t.value }
        let task = Task { await self.runLocked(id) }
        running[id] = task
        let r = await task.value
        running[id] = nil
        return r
    }

    /// Try again now (the person tapped it, the app came back, the connection is back): the wait is cancelled and the counters start again; what is already up stays up.
    public func retryNow(_ id: String) async -> QueueRunResult {
        guard var j = store.load(id) else { return .gone }
        if j.status == .accepted { return .accepted(j) }
        if j.status == .failed {
            for w in j.waits ?? [] { await media?.retry(w) }      // R315: videos that did not upload carry on from the last part that arrived
            j.status = .waiting; j.attempts = 0; j.networkFailures = 0; j.nextAttemptAt = nil; j.message = nil; j.editable = false; _ = try? save(j)
        }
        return await run(id)
    }

    /// Runs every unfinished request of the signed-in account whose time has come (`ignoreWait`: the connection is back, or the app is on screen: do not wait). Failed ones wait for the person.
    public func resumeAll(ignoreWait: Bool) async {
        let due = jobs().filter { $0.status != .accepted && $0.status != .failed && (ignoreWait || ($0.nextAttemptAt ?? .distantPast) <= now()) }
        await withTaskGroup(of: Void.self) { g in for j in due { g.addTask { _ = await self.run(j.id) } } }
    }

    /// True while an unfinished request exists (the app asks iOS for a later look only then).
    public func hasUnfinished() -> Bool { jobs().contains { $0.status != .accepted && $0.status != .failed } }

    /// The person removed it (or edited it back into Create): everything saved for it goes. R315: `cancelWaits`: the videos it was still waiting for stop uploading and their transient copies on the
    /// server go; false when the request was replaced by an edited one (that one, or the draft, has the videos now).
    public func remove(_ id: String, cancelWaits: Bool = true) async {
        running[id]?.cancel(); watchers[id]?.cancel()
        let waits = cancelWaits ? store.load(id)?.waits ?? [] : []
        store.delete(id); emit(.removed(id))
        for w in waits { await media?.cancel(w) }
    }

    /// The ids of the whole phone videos the saved requests are waiting for (the draft never shows these as its own).
    public func waitingVideoIDs(except: String? = nil) -> Set<String> { Set(jobs().filter { $0.id != except && $0.status != .accepted }.flatMap { ($0.waits ?? []).map(\.id) }) }

    /// The server lists this request's video now: the saved record has done its job.
    public func forget(_ id: String) { store.delete(id) }

    private func save(_ job: QueuedCreate) throws -> QueuedCreate {
        guard store.load(job.id) != nil else { throw QueueGone() }   // removed while it was running
        try store.save(job)
        emit(.changed(job))
        return job
    }

    private struct QueueGone: Error {}

    private func runLocked(_ id: String) async -> QueueRunResult {
        guard var job = store.load(id) else { return .gone }
        guard let me = owner() else { return .signedOut }
        if let o = job.owner, o != me { return .gone }      // another account's request: left alone, never sent from this one
        switch job.status { case .accepted: return .accepted(job); case .failed: return .terminal(job, nil); default: break }
        var uploading = job.filesLeft
        do {
            job.status = .sending; job.nextAttemptAt = nil
            job = try save(job)
            job = try await uploadFiles(job)
            uploading = false
            let videos = try await takeVideos(job)
            job = videos.job
            if videos.waiting { watch(id); return .retry(job, after: 2) }      // R315: generate waits for the whole videos; the watcher runs the request again when one is ready
            if job.files.isEmpty, job.library.isEmpty, job.deckID == nil, (job.documents ?? []).isEmpty, job.clips.isEmpty, job.brief.isEmpty { return fail(job, message: tr("queue.nothing_left"), editable: false, error: nil) }
            let ids = job.files.map { $0.serverID ?? "" }
            var meta: [String: PhotoMeta] = [:]
            for (f, id) in zip(job.files, ids) { if let m = f.meta { meta[id] = m } }
            if job.needsCredits != nil { job.needsCredits = nil; job = try save(job) }
            var snapshot = job
            // A dropped answer does not mean a dropped request: ask once more with the SAME request id (safe: the server returns the video it already started).
            // R340: a 409 `price_changed` is not an error row: the request is reviewed again silently and sent once more with the new token (at most `ReReviewBudget.max` times).
            var started: StartedVideo
            while true {
                do {
                    do { started = try await transport.startVideo(snapshot, media: ids, mediaMeta: meta) }
                    catch let e as APIError where e == .network { try await Task.sleep(for: replayDelay); started = try await transport.startVideo(snapshot, media: ids, mediaMeta: meta) }
                    break
                } catch let e as APIError {
                    guard case .priceChanged = e else { throw e }
                    if job.holdOnPriceChange == true { return stopQuietly(job, e) }      // the Create screen is open: it shows the new number in its confirmation
                    guard ReReviewBudget.allows(job.priceAttempts ?? 0) else {
                        job.priceAttempts = 0; job.status = .waiting; job.nextAttemptAt = now().addingTimeInterval(60); job.message = nil
                        guard let waiting = try? save(job) else { return .gone }
                        scheduler?.schedule(after: 60)
                        return .retry(waiting, after: 60)
                    }
                    job.priceAttempts = (job.priceAttempts ?? 0) + 1
                    switch await transport.refreshPrice(job, media: ids) {
                    case .token(let t): job.priceToken = t
                    case .unavailable: job.priceToken = nil
                    case .needsCredits(let needed, let balance):
                        job.needsCredits = NeedsCredits(needed: needed, balance: balance); job.status = .waiting; job.nextAttemptAt = nil; job.message = nil; job.priceAttempts = 0
                        guard let waiting = try? save(job) else { return .gone }
                        return .retry(waiting, after: 3600)
                    }
                    job = try save(job); snapshot = job
                }
            }
            job.priceAttempts = nil
            job.status = .accepted; job.videoID = started.videoID; job.firstVideo = started.firstVideo; job.note = started.note; job.message = nil; job.nextAttemptAt = nil
            let done = try save(job)
            store.deleteFiles(id)      // the server has everything: the photos on the phone are only the person's own
            emit(.accepted(done, started))
            notifier?.sent(done)
            return .accepted(done)
        } catch is CancellationError {
            return .gone
        } catch is QueueGone {
            return .gone
        } catch let b as VideosBlocked {
            guard let current = store.load(id) else { return .gone }
            // R315: a video did not upload and only the person can decide: nothing is sent without it. One that can be tried again: "Try again"; one that cannot: "Edit and send again" (the person removes it there).
            return fail(current, message: MediaWaits.failedText(b.view), editable: b.view.retryable < b.view.countFailed, error: nil)
        } catch let e as APIError {
            guard let current = store.load(id) else { return .gone }
            return handle(current, e, uploading: uploading)
        } catch {
            guard let current = store.load(id) else { return .gone }
            return handle(current, .server, uploading: uploading)
        }
    }

    private struct VideosBlocked: Error { let view: WaitView }
    private var watchers: [String: Task<Void, Never>] = [:]

    private func videoStates(_ job: QueuedCreate) async -> [WaitState] {
        var states: [WaitState] = []
        for w in job.waits ?? [] { states.append(await media?.state(w) ?? .lost) }
        return states
    }

    /// R315 (Android R253): one look at the whole phone videos the request waits for. Each one that is ready moves into the request as a library id (saved at once, so a kill never loses it) and the
    /// phone's copy is let go; the card follows the share that is up. Nil when none is left (generate can be sent); else the request as it waits. A video that failed for good ends the wait
    /// (`VideosBlocked`): nothing is ever sent without an attached recording.
    private func takeVideos(_ start: QueuedCreate) async throws -> (job: QueuedCreate, waiting: Bool) {
        var job = start
        guard !(job.waits ?? []).isEmpty else { return (job, false) }
        let states = await videoStates(job)
        let (next, taken) = MediaWaits.take(job, states: states)
        if !taken.isEmpty {
            job = try save(next)
            for w in taken { await media?.release(w) }
        }
        if (job.waits ?? []).isEmpty { if job.videoNote != nil { job.videoNote = nil; job = try save(job) }; return (job, false) }
        let view = MediaWaits.view(states.filter { if case .ready = $0 { false } else { true } })
        if view.blocked { job.videoNote = nil; _ = try save(job); throw VideosBlocked(view: view) }
        job.videoNote = view.note; job.status = .waiting; job.nextAttemptAt = nil
        return (try save(job), true)
    }

    /// While a request waits for its videos, their state is looked at every `waitPoll`: the card follows the share that is up, and the moment one is ready (or failed for good) the request runs again.
    private func watch(_ id: String) {
        guard watchers[id] == nil else { return }
        watchers[id] = Task { await self.watchLoop(id) }
    }

    private func watchLoop(_ id: String) async {
        defer { watchers[id] = nil }
        while !Task.isCancelled {
            do { try await Task.sleep(for: waitPoll) } catch { return }
            guard var job = store.load(id), job.status != .accepted, job.status != .failed, !(job.waits ?? []).isEmpty, owner() != nil else { return }
            let states = await videoStates(job)
            let view = MediaWaits.view(states)
            if view.ready > 0 || view.blocked { _ = await run(id); continue }
            if job.videoNote != view.note, running[id] == nil, store.load(id) != nil { job.videoNote = view.note; try? store.save(job); emit(.changed(job)) }
        }
    }

    /// Uploads every photo that has no server id yet (a few at a time); each success is saved at once. A lost connection stops the rest; any other failure lets the others finish first.
    private func uploadFiles(_ start: QueuedCreate) async throws -> QueuedCreate {
        var job = start
        let todo = job.files.filter { $0.serverID == nil }.map(\.ref)
        guard !todo.isEmpty else { return job }
        var firstError: APIError?
        var offline = false
        var next = 0
        try await withThrowingTaskGroup(of: (String, Result<String?, APIError>).self) { g in
            while next < min(parallelFiles, todo.count) { g.addTask(operation: self.upload(todo[next], job: job.id)); next += 1 }
            while let (ref, result) = try await g.next() {
                switch result {
                case .success(let id?):
                    if let i = job.files.firstIndex(where: { $0.ref == ref }) { job.files[i].serverID = id }
                    job.networkFailures = 0; job.status = .sending      // (it was paused while the transfer waited for a connection)
                    job = try save(job)
                case .success(nil):
                    job.files.removeAll { $0.ref == ref }
                    job = try save(job)
                case .failure(let e):
                    if e == .network { offline = true }
                    if firstError == nil || e == .unauthorized { firstError = e }
                }
                if next < todo.count, !offline { g.addTask(operation: self.upload(todo[next], job: job.id)); next += 1 }
            }
        }
        if let e = firstError { throw offline ? APIError.network : e }
        return job
    }

    /// One photo up: its bytes from the phone's folder, then the transport. Gone from the phone = the request goes on without it.
    private nonisolated func upload(_ ref: String, job: String) -> @Sendable () async throws -> (String, Result<String?, APIError>) {
        { [store, transport] in
            guard let data = store.readFile(ref) else { return (ref, .success(nil)) }
            do { return (ref, .success(try await transport.uploadPhoto(key: ref, data: data, waiting: { Task { await self.noteWaiting(job) } }))) }
            catch let e as APIError { return (ref, .failure(e)) }
            catch is CancellationError { throw CancellationError() }
            catch { return (ref, .failure(.network)) }
        }
    }

    /// A transfer is held back by a missing connection: the card says so (no try is counted: the system goes on by itself when the connection is back).
    private func noteWaiting(_ id: String) {
        guard var j = store.load(id), j.status == .sending else { return }
        j.status = .paused
        _ = try? save(j)
    }

    private func handle(_ job: QueuedCreate, _ e: APIError, uploading: Bool) -> QueueRunResult {
        var job = job
        switch QueueVerdict.of(e, uploading: uploading) {
        case .network:
            job.networkFailures += 1
            let wait = QueueBackoff.delay(failures: job.networkFailures)
            job.status = .paused; job.nextAttemptAt = now().addingTimeInterval(wait); job.message = nil
            guard let paused = try? save(job) else { return .gone }
            scheduler?.schedule(after: wait)
            return .retry(paused, after: wait)
        case .transient:
            job.attempts += 1
            if job.attempts >= maxTries { return fail(job, message: tr("queue.failed_tries", job.attempts), editable: false, error: e) }
            let wait = QueueBackoff.delay(failures: job.attempts)
            job.status = .waiting; job.nextAttemptAt = now().addingTimeInterval(wait); job.message = nil
            guard let waiting = try? save(job) else { return .gone }
            scheduler?.schedule(after: wait)
            return .retry(waiting, after: wait)
        case .signedOut:
            job.status = .waiting
            _ = try? save(job)
            return .signedOut
        case .terminal(let message, let editable):
            return fail(job, message: message, editable: editable, error: e)
        case .priceChanged:
            // R340: a 409 outside the generate call (it is handled there); wait a little and try again, never an error row
            job.status = .waiting; job.nextAttemptAt = now().addingTimeInterval(60); job.message = nil
            guard let waiting = try? save(job) else { return .gone }
            scheduler?.schedule(after: 60)
            return .retry(waiting, after: 60)
        }
    }

    /// R340: a held request whose price changed: marked so the open Create screen takes over (no notification, no message: it is not a failure to show).
    private func stopQuietly(_ job: QueuedCreate, _ e: APIError) -> QueueRunResult {
        var job = job
        job.status = .failed; job.message = ""; job.editable = false; job.nextAttemptAt = nil
        guard let stopped = try? save(job) else { return .gone }
        return .terminal(stopped, e)
    }

    private func fail(_ job: QueuedCreate, message: String, editable: Bool, error: APIError?) -> QueueRunResult {
        var job = job
        job.status = .failed; job.message = message; job.editable = editable; job.nextAttemptAt = nil
        guard let failed = try? save(job) else { return .gone }
        notifier?.couldNotSend(failed)
        return .terminal(failed, error)
    }
}
