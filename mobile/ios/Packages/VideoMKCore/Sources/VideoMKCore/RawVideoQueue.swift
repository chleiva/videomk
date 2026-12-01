import Foundation

/// The storage refused the bytes (HTTP 4xx): the link has expired or was never valid. A fresh link is asked for.
public struct RawUploadRefused: Error, Sendable, Equatable { public init() {} }
/// The phone's file could not be read any more.
public struct RawSourceGone: Error, Sendable, Equatable { public init() {} }

/// Sends the bytes. The real one (`BackgroundRawUploader` in the app) uses a background URLSession so the transfer goes on while the app is not in front;
/// tests use a script. Throws `LibraryAPIError.network` when the connection fails, `RawUploadRefused` on a 4xx from storage, `RawSourceGone` when the file is not there.
public protocol RawUploading: Sendable {
    /// One presigned POST: the fields first, the file last. `progress` gets the bytes sent so far.
    func post(item: RawItem, file: URL, url: URL, fields: [String: String], progress: @escaping @Sendable (Int) -> Void) async throws
    /// One presigned PUT of `length` bytes of `file` from `offset`; returns the `ETag` header.
    func putPart(item: RawItem, n: Int, file: URL, offset: Int, length: Int, url: URL, progress: @escaping @Sendable (Int) -> Void) async throws -> String
}

/// The queue of videos going into My media. Logic over ports (`LibraryAPI`, `RawUploading`, the folder), so every rule is tested without a phone. Same rules as Android's `RawVideoQueue`:
///  - slots are asked for in bulks of up to 50, one answer per video; a refused one fails ALONE, the others go on;
///  - `parallel` videos go up at a time, one part at a time each; each is completed the moment it has arrived;
///  - one poll call (every 2 s) follows every video the server is working on;
///  - the state is saved at every step: a restart carries on from the last part that arrived (`parts_done` from the server fills in what the phone lost);
///  - nothing is ever dropped silently: a failed video stays with its own sentence until Try again or Remove;
///  - (R216) a video the person chose to add "when on Wi-Fi" waits while the path is metered (no slot, no byte), and the queue is not "active" for it; `networkChanged()` lets it go;
///  - (R216) a pick above the largest size fails at once, before any call; a slot answered `batch_full` is asked for again in the next pass; part offsets follow the slot's `part_size`.
public actor RawVideoQueue {
    public typealias Observer = @Sendable ([RawItem], RawBatch) -> Void

    private let directory: URL
    private let api: any LibraryAPI
    private let uploader: any RawUploading
    private let hasher: @Sendable (URL) async throws -> String
    /// R271: above this size a video is not hashed in full: it is sent with its sampled fingerprint (12 MiB read) as its same-file key.
    private let hashLimit: Int
    private let wait: @Sendable (Double) async -> Void
    private let now: @Sendable () -> Double
    private let parallel: Int, tries: Int, batchSize: Int
    private let backoff: @Sendable (Int) -> Double
    private let network: any RawNetworkState
    private let speed: any UploadSpeedStoring
    private var items: [RawItem] = []
    private var batchTotal = 0, batchDone = 0, batchDuplicates = 0
    private var observer: Observer?
    private var running = false, kick = false
    /// R315 (Android R253): the phone videos attached to ONE Create: sent with `transient: true`, and a video longer than `maxSeconds` is refused at once.
    private let transient: Bool
    /// R315: finished videos stay in the saved state (with their library id) until `acknowledge`d: a Create that is waiting for one finds it again after the app was killed.
    private let keepDone: Bool
    /// R315 (Android R294): a failure a retry can fix is not shown as failed: the video waits for its next automatic try on the growing ladder (`UploadBackoff`), keeping what already arrived.
    private let ladder: Bool
    private let jitter: @Sendable () -> Double
    /// Told when a video leaves the queue by `remove` or `clear` (the app deletes a transient copy from the server then).
    private var onDiscard: (@Sendable (RawItem) -> Void)?
    private var sleeper: Task<Void, Never>?

    public init(directory: URL, api: any LibraryAPI, uploader: any RawUploading,
                hasher: @escaping @Sendable (URL) async throws -> String = { url in try await Task.detached { try VideoClipRules.sha256(of: url) }.value },
                hashLimit: Int = RawVideoRules.hashLimitBytes,
                wait: @escaping @Sendable (Double) async -> Void = { try? await Task.sleep(for: .seconds($0)) },
                now: @escaping @Sendable () -> Double = { Date().timeIntervalSince1970 },
                parallel: Int = RawVideoRules.parallel, tries: Int = 3, backoff: @escaping @Sendable (Int) -> Double = { 0.5 * Double($0) }, batchSize: Int = RawVideoRules.batch,
                network: any RawNetworkState = AlwaysUnmetered(), speed: any UploadSpeedStoring = MemorySpeedStore(),
                transient: Bool = false, keepDone: Bool = false, ladder: Bool = false, jitter: @escaping @Sendable () -> Double = { Double.random(in: 0...1) }) {
        self.network = network; self.speed = speed; self.transient = transient; self.keepDone = keepDone; self.ladder = ladder; self.jitter = jitter
        self.directory = directory; self.api = api; self.uploader = uploader; self.hasher = hasher; self.hashLimit = hashLimit; self.wait = wait; self.now = now
        self.parallel = max(1, parallel); self.tries = tries; self.backoff = backoff; self.batchSize = min(batchSize, RawVideoRules.batch)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        if let data = try? Data(contentsOf: directory.appendingPathComponent("raw-queue.json")), let saved = try? JSONDecoder().decode([RawItem].self, from: data) {
            // Whatever was in flight when the app closed goes back in line; a file that vanished is failed (never silently dropped).
            items = saved.map { i in
                var x = i
                if x.phase == .uploading { x.phase = .waiting }
                if (x.phase == .waiting || x.phase == .failed) && !x.uploaded && !FileManager.default.fileExists(atPath: directory.appendingPathComponent(x.file).path) { x.phase = .failed; x.failure = RawFailure(.fileGone) }
                return x
            }
            batchTotal = items.count
        }
    }

    public func setObserver(_ f: Observer?) { observer = f; if f != nil { publish() } }
    public func setOnDiscard(_ f: (@Sendable (RawItem) -> Void)?) { onDiscard = f }
    public func snapshot() -> [RawItem] { marked(items) }
    public func batch() -> RawBatch { currentBatch() }
    /// Something to do right now (a video that only waits for Wi-Fi is not work: the caller must not loop on it).
    public func hasWork() -> Bool { items.contains { $0.phase.isActive && !isHeld($0) } }
    /// The connection changed (Wi-Fi came or went): videos waiting for Wi-Fi are looked at again by the next `run()`, and the screen learns who waits.
    public func networkChanged() { kick = true; publish() }
    /// The last observed upload speed in bytes per second (nil until one part of at least 8 MiB went up).
    public func observedSpeed() -> Double? { speed.bytesPerSecond }
    public func fileURL(_ item: RawItem) -> URL { directory.appendingPathComponent(item.file) }
    public func posterURL(_ item: RawItem) -> URL? { item.posterFile.map { directory.appendingPathComponent($0) } }

    // MARK: state

    private func isHeld(_ x: RawItem) -> Bool { x.wifiOnly && x.phase == .waiting && !x.uploaded && network.isMetered() }

    private func marked(_ list: [RawItem]) -> [RawItem] {
        guard list.contains(where: { $0.wifiOnly }) else { return list }
        let metered = network.isMetered()
        return list.map { x in var y = x; y.held = metered && x.wifiOnly && x.phase == .waiting && !x.uploaded; return y }
    }

    private func currentBatch() -> RawBatch {
        let held = items.filter { isHeld($0) }.count
        return RawBatch(total: max(batchTotal, items.count), done: batchDone, failed: items.filter { $0.phase == .failed }.count, duplicates: batchDuplicates,
                        active: items.contains { $0.phase.isActive && !isHeld($0) }, held: held)
    }

    private func publish() { observer?(marked(items), currentBatch()) }

    private func save() {
        let keep = keepDone ? items : items.filter { $0.phase != .ready && $0.phase != .duplicate }
        guard let data = try? JSONEncoder().encode(keep) else { return }
        try? data.write(to: directory.appendingPathComponent("raw-queue.json"), options: .atomic)
    }

    private func mutate(persist: Bool = true, _ f: (inout [RawItem]) -> Void) {
        f(&items)
        if items.isEmpty { batchTotal = 0; batchDone = 0; batchDuplicates = 0 }
        if persist { save() }
        publish()
    }

    private func get(_ id: String) -> RawItem? { items.first { $0.id == id } }
    private func set(_ id: String, persist: Bool = true, _ f: (inout RawItem) -> Void) { mutate(persist: persist) { l in if let i = l.firstIndex(where: { $0.id == id }) { f(&l[i]) } } }

    // MARK: what the screen asks for

    /// New videos: each one is a waiting tile at once. One above `maxBytes` (the server's `max_file_bytes`, else the default 20 GB) is a failed tile at once with the plain words:
    /// nothing is asked of the server and nothing is sent. `wifiOnly`: the person chose to add them when on Wi-Fi.
    /// R315: in the queue of whole videos for Create a video longer than `maxSeconds` (`whole_file_limits.max_seconds`) fails the same way, with its own plain words.
    public func enqueue(_ list: [RawItem], maxBytes: Int = RawVideoRules.defaultMaxFileBytes, wifiOnly: Bool = false, maxSeconds: Int = RawVideoRules.defaultMaxSeconds) {
        guard !list.isEmpty else { return }
        if !items.contains(where: { $0.phase.isActive || $0.phase == .failed }) { batchTotal = 0; batchDone = 0; batchDuplicates = 0 }
        batchTotal += list.count
        let marked = list.map { x -> RawItem in
            var y = x
            if transient { y.transient = true }
            if y.size > maxBytes { y.phase = .failed; y.failure = RawFailure(.tooBig, serverText: RawVideoRules.tooBigText(size: y.size, max: maxBytes)) }
            else if transient, (y.duration ?? 0) > Double(maxSeconds) { y.phase = .failed; y.failure = RawFailure(.tooLong, serverText: WholeRules.tooLongText(seconds: y.duration ?? 0, max: maxSeconds)) }
            else if wifiOnly { y.wifiOnly = true }
            return y
        }
        mutate { $0 += marked }
        kick = true
    }

    /// Videos not yet sent that were chosen to wait for Wi-Fi (or not): "Add now" on a metered path.
    public func setWifiOnly(_ on: Bool, ids: [String]) {
        let s = Set(ids)
        mutate { l in for i in l.indices where s.contains(l[i].id) && l[i].phase == .waiting { l[i].wifiOnly = on } }
        kick = true
    }

    /// The phone's own poster and length for a waiting tile (found after the tile appeared).
    public func annotate(_ id: String, posterFile: String?, duration: Double?, hasAudio: Bool) {
        guard get(id) != nil else { return }
        set(id) { $0.posterFile = posterFile ?? $0.posterFile; $0.duration = duration ?? $0.duration; $0.hasAudio = hasAudio }
    }

    /// A picked video that could not be read at all: a failed tile with its own sentence (no file).
    public func addUnreadable(count: Int = 1) {
        guard count > 0 else { return }
        for _ in 0..<count {
            var x = RawItem(file: "none-" + UUID().uuidString, size: 0, mime: "video/mp4"); x.phase = .failed; x.failure = RawFailure(.unsupported)
            batchTotal += 1
            mutate { $0.append(x) }
        }
    }

    /// Try again on one failed video: it carries on from where it stopped (a fresh link when the old one is old).
    public func retry(_ id: String) {
        guard let it = get(id), it.phase == .failed, let f = it.failure, f.problem.retry else { return }
        let t = now()
        set(id) { x in x.phase = .waiting; x.failure = nil; if let p = x.plan, t - x.slotAt >= RawVideoRules.linkFresh { _ = p; x.plan = nil }; x.processingSince = 0; x.tries = 0; x.failSince = 0; x.retryAt = 0 }
        kick = true; wake()
    }

    /// R315 (Android R294): "Try now" (`id` nil: every video that is waiting for its next automatic try): the wait is skipped and the try starts at once. Returns how many.
    @discardableResult public func tryNow(_ id: String? = nil) -> Int {
        let ids = Set(items.filter { $0.backingOff && (id == nil || $0.id == id) }.map(\.id))
        guard !ids.isEmpty else { return 0 }
        mutate { l in for i in l.indices where ids.contains(l[i].id) { l[i].retryAt = 0 } }
        kick = true; wake()
        return ids.count
    }

    /// Ends the one sleep of a run that only has videos waiting for their next automatic try.
    private func wake() { sleeper?.cancel() }

    /// Try again on every failed video that can be retried (`problem` nil: all of them; else only that problem). Returns how many were put back.
    @discardableResult public func retryAll(_ problem: RawProblem? = nil) -> Int {
        let ids = items.filter { $0.phase == .failed && $0.failure?.problem.retry == true && (problem == nil || $0.failure?.problem == problem) }.map(\.id)
        ids.forEach { retry($0) }
        return ids.count
    }

    /// The connection came back: videos that failed only for want of it carry on by themselves.
    @discardableResult public func retryOffline() -> Int { retryAll(.offline) + tryNow() }

    /// Takes one video out (a failed one, or one still waiting); its private copy goes with it.
    public func remove(_ id: String) {
        let gone = get(id)
        if let x = gone { drop(files: x) }
        mutate { $0.removeAll { $0.id == id } }
        if let gone { onDiscard?(gone) }
        wake()
    }

    /// The grid showed these (ready or already there): their tiles go.
    public func acknowledge(_ ids: [String]) {
        guard !ids.isEmpty else { return }
        let s = Set(ids)
        for x in items where s.contains(x.id) && (x.phase == .ready || x.phase == .duplicate) { drop(files: x) }
        mutate { $0.removeAll { s.contains($0.id) && ($0.phase == .ready || $0.phase == .duplicate) } }
    }

    /// Everything goes (account deletion, sign-out).
    public func clear() {
        let all = items
        for x in items { drop(files: x) }
        mutate { $0 = [] }
        if let onDiscard { all.forEach(onDiscard) }
        wake()
    }

    private func drop(files x: RawItem) {
        try? FileManager.default.removeItem(at: directory.appendingPathComponent(x.file))
        if let p = x.posterFile { try? FileManager.default.removeItem(at: directory.appendingPathComponent(p)) }
    }

    // MARK: the work

    /// Runs until nothing is waiting, uploading or being finished by the server. A second call while running only asks the first to look again. Safe to call at any time.
    public func run() async {
        kick = true
        guard !running else { return }
        running = true
        while kick { kick = false; await cycle() }
        running = false
    }

    private var uploadsDone = false

    private func cycle() async {
        uploadsDone = false
        await withTaskGroup(of: Void.self) { group in
            group.addTask { await self.pollLoop() }
            await uploadLoop()
            uploadsDone = true
            await group.waitForAll()
        }
    }

    private var deferred = 0, noProgress = 0

    private func uploadLoop() async {
        while true {
            deferred = 0
            if !(await slotPass()) { return }
            let t = now()
            let ready = items.filter { $0.phase == .waiting && !isHeld($0) && $0.retryAt <= t && ($0.plan != nil || $0.uploaded) }.map(\.id)
            if ready.isEmpty, deferred == 0, let due = items.filter({ $0.phase == .waiting && !isHeld($0) && $0.retryAt > t }).map(\.retryAt).min() {
                // R315 (Android R294): only videos waiting for their next automatic try are left: ONE sleep until the first is due (Try now, the connection back and Remove end it)
                await sleepUntil(due); continue
            }
            if ready.isEmpty {
                // answered `batch_full` and nothing else went through: ask again (the server always lets the first of a bulk through; three passes without progress is a fault, not a queue)
                guard deferred > 0 else { return }
                noProgress += 1
                if noProgress >= 3 { noProgress = 0; for x in items where x.phase == .waiting && x.plan == nil && !x.uploaded && !isHeld(x) { fail(x.id, RawFailure(.other)) }; return }
                continue
            }
            noProgress = 0
            _ = await boundedMap(ready, concurrency: parallel) { _, id in await self.uploadOne(id) }
        }
    }

    /// One sleep until `at`, cut short by `wake()`. Uses the injected `wait`, so tests run in virtual time.
    private func sleepUntil(_ at: Double) async {
        let seconds = max(0.001, at - now()), wait = self.wait
        let t = Task { await wait(seconds) }
        sleeper = t
        await t.value
        sleeper = nil
    }

    /// Asks for the links of every video that has none, up to 50 at a time. False when the session is over (nothing more can be done).
    private func slotPass() async -> Bool {
        var need: [String] = []
        let t0 = now()
        for x in items.filter({ $0.phase == .waiting && $0.plan == nil && !$0.uploaded && !isHeld($0) && $0.retryAt <= t0 }) {
            // R216: a slot that already exists (a stale plan, expired links, a restart) gets fresh links by its id: the same space, the parts that arrived, no hash, no second slot
            guard x.serverID != nil else { need.append(x.id); continue }
            switch await refresh(x.id) {
            case .renewed, .settled: continue
            case .gone: need.append(x.id)                        // the server does not know it any more: a new slot, the old way
            case .failed(let e):
                if case LibraryAPIError.unauthorized = e { return false }
                fail(x.id, RawFailure.of(error: e))              // offline and the like: retryable, and never a reason to read 20 GB
            }
        }
        var start = 0
        while start < need.count {
            let chunk = Array(need[start..<min(start + batchSize, need.count)]); start += batchSize
            var live: [RawItem] = []
            for id in chunk { if let x = await withHash(id) { live.append(x) } }
            if live.isEmpty { continue }
            let answers: [RawSlot]
            do { answers = try await api.rawInit(live.map { $0.toInit() }) }
            catch is CancellationError { return false }
            catch LibraryAPIError.unauthorized { return false }
            catch { let f = RawFailure.of(error: error); for x in live { fail(x.id, f) }; continue }
            for (i, x) in live.enumerated() {
                switch i < answers.count ? answers[i] : nil {
                case .upload(let sid, let plan, let done)?:
                    let t = now()
                    set(x.id) { $0.serverID = sid; $0.plan = plan; $0.slotAt = t; $0.etags = done; $0.uploaded = false; $0.sent = Self.sent(plan, done) }
                case .duplicate(let item)?: finishItem(x.id, .duplicate, item)
                case .processing(let sid)?: let t = now(); set(x.id) { $0.serverID = sid; $0.uploaded = true; $0.plan = nil; $0.phase = .processing; $0.processingSince = t; $0.sent = $0.size }
                case .failed(let sid)?: set(x.id) { $0.serverID = sid; $0.uploaded = true; $0.plan = nil; $0.sent = $0.size }      // the file is there: only "finish" again
                case .refused(code: "batch_full", _)?: deferred += 1                                  // too many large videos for one answer: nothing was reserved, it is asked for again in the next pass
                case .refused(let code, let message)?: fail(x.id, RawFailure(.of(code: code), serverText: message))
                case nil: fail(x.id, RawFailure(.other))
                }
            }
        }
        return true
    }

    private enum Refresh { case renewed, settled, gone, failed(Error) }
    private var refreshTried: [String: Double] = [:]

    /// Fresh links for the slot this video already has (`rawLinks`). Restores what arrived (`parts_done`) and keeps the id. `.gone`: the server does not know it (ids are cleared).
    private func refresh(_ id: String) async -> Refresh {
        guard let x = get(id), let sid = x.serverID else { return .gone }
        do {
            switch try await withNet({ try await self.api.rawLinks(id: sid) }) {
            case .upload(let plan, let done):
                let t = now()
                set(id) { $0.plan = plan; $0.slotAt = t; $0.etags = done; $0.uploaded = false; $0.sent = Self.sent(plan, done) }
                return .renewed
            case .state(let p):
                if p.status == .failed { set(id) { $0.uploaded = true; $0.plan = nil; $0.sent = $0.size } }       // the file is there: only "finish" again
                else { apply(id, RawPoll(id: sid, status: p.status, item: p.item, code: p.code, message: p.message)) }
                return .settled
            }
        } catch LibraryAPIError.notFound {
            set(id) { $0.serverID = nil; $0.plan = nil; $0.etags = [:]; $0.sent = 0; $0.uploaded = false }
            return .gone
        } catch { return .failed(error) }
    }

    /// Before a part: links older than 100 minutes are renewed by id (not a reslot: it does not count against `maxReslots`). True when the caller must start over with what changed; a renewal
    /// that fails keeps the old links (a 4xx then asks again), and is not tried again for five minutes.
    private func refreshIfStale(_ id: String) async -> Bool {
        guard let x = get(id), x.serverID != nil, !x.uploaded, x.plan != nil else { return false }
        let t = now()
        guard t - x.slotAt > RawVideoRules.linkFresh, t - (refreshTried[id] ?? -1e12) > 300 else { return false }
        refreshTried[id] = t
        if case .failed = await refresh(id) { return false }
        return true
    }

    private static func sent(_ plan: RawPlan, _ done: [Int: String]) -> Int {
        if case .multipart(_, let parts) = plan { return parts.filter { done[$0.n] != nil }.reduce(0) { $0 + $1.bytes } }
        return 0
    }

    /// A video of a size worth hashing is hashed now (a known duplicate then costs no byte); a bigger one gets its sampled fingerprint (12 MiB read, R271), never a full hash (R216).
    private func withHash(_ id: String) async -> RawItem? {
        guard let it = get(id) else { return nil }
        if it.sha != nil { return it }
        if it.size > hashLimit { await sample(id, it); return get(id) }
        let url = directory.appendingPathComponent(it.file)
        guard FileManager.default.fileExists(atPath: url.path) else { fail(id, RawFailure(.fileGone)); return nil }
        if let h = try? await hasher(url) { set(id) { $0.sha = h } }
        return get(id)
    }

    /// R271: the sampled fingerprint of a big video (12 MiB read). A file that is not there, or not the size it was said to be, simply gets no key (the server fingerprints it after the upload, as before).
    private func sample(_ id: String, _ it: RawItem) async {
        let url = directory.appendingPathComponent(it.file)
        guard FileManager.default.fileExists(atPath: url.path) else { return }
        if let h = await Task.detached(operation: { try? VideoClipRules.fingerprint(of: url) }).value { set(id) { $0.sha = h } }
    }

    private func withNet<T>(_ block: () async throws -> T) async throws -> T {
        var attempt = 0
        while true {
            do { return try await block() }
            catch LibraryAPIError.network { attempt += 1; if attempt >= tries { throw LibraryAPIError.network }; await wait(backoff(attempt)) }
        }
    }

    private func uploadOne(_ id: String) async {
        guard let start = get(id), start.phase == .waiting else { return }
        if !start.uploaded {
            if await refreshIfStale(id) { return }               // the next pass of the upload loop starts it again with the fresh links
            guard let plan = get(id)?.plan else { return }
            let file = directory.appendingPathComponent(start.file)
            guard FileManager.default.fileExists(atPath: file.path) else { fail(id, RawFailure(.fileGone)); return }
            set(id) { $0.phase = .uploading; $0.failure = nil; $0.retryAt = 0 }
            do {
                switch plan {
                case .post(let url, let fields):
                    guard let u = URL(string: url) else { throw RawUploadRefused() }
                    let t0 = now()
                    try await withNet { try await self.uploader.post(item: start, file: file, url: u, fields: fields) { sent in Task { await self.progress(id, sent) } } }
                    UploadSpeed.record(bytes: start.size, seconds: now() - t0, into: speed)
                case .multipart(let partSize, let parts):
                    for p in parts {
                        if get(id)?.etags[p.n] != nil { continue }
                        // "Add when on Wi-Fi": the path turned metered between two parts: the video waits where it is (the parts that arrived stay) and goes on with Wi-Fi
                        if let cur = get(id), cur.wifiOnly, network.isMetered() { set(id) { $0.phase = .waiting }; return }
                        if await refreshIfStale(id) { if get(id)?.phase == .uploading { set(id) { $0.phase = .waiting } }; return }
                        guard let u = URL(string: p.url) else { throw RawUploadRefused() }
                        let offset = (p.n - 1) * partSize      // the slot's own part size (32 MiB, or 64 MiB for a file over 2 GiB): never a constant
                        let t0 = now()
                        let etag = try await withNet { try await self.uploader.putPart(item: start, n: p.n, file: file, offset: offset, length: p.bytes, url: u) { sent in Task { await self.progress(id, offset + sent) } } }
                        UploadSpeed.record(bytes: p.bytes, seconds: now() - t0, into: speed)
                        set(id) { $0.etags[p.n] = etag; $0.sent = max($0.sent, offset + p.bytes); $0.tries = 0; $0.failSince = 0 }      // a part arrived: the streak of failures is over
                    }
                }
            } catch is CancellationError { set(id) { $0.phase = .waiting }; return }
            catch is RawUploadRefused { reslot(id); return }
            catch is RawSourceGone { fail(id, RawFailure(.fileGone)); return }
            catch LibraryAPIError.network { fail(id, RawFailure(.offline)); return }
            catch { fail(id, RawFailure(.upload)); return }
            set(id) { $0.uploaded = true; $0.sent = $0.size; $0.tries = 0; $0.failSince = 0 }
        }
        await finish(id)
    }

    /// The links are not good any more: a fresh slot is asked for (the same hash gives the same id and what already arrived). Not forever.
    private func reslot(_ id: String) {
        guard let x = get(id) else { return }
        if x.reslots >= RawVideoRules.maxReslots { fail(id, RawFailure(.upload)); return }
        set(id) { $0.phase = .waiting; $0.plan = nil; $0.uploaded = false; $0.etags = [:]; $0.sent = 0; $0.reslots += 1 }      // the server id stays: fresh links are asked for by it
    }

    private func progress(_ id: String, _ sent: Int) {
        guard let cur = get(id), cur.phase == .uploading else { return }
        let p = cur.size <= 0 ? 0 : Int(Double(sent) * 100 / Double(cur.size))
        if p != cur.percent { set(id, persist: false) { $0.sent = sent } }
    }

    /// Every byte arrived: tell the server (idempotent), then it works and the poll follows.
    private func finish(_ id: String) async {
        guard let cur = get(id) else { return }
        guard let sid = cur.serverID else { fail(id, RawFailure(.other)); return }
        let parts = cur.etags.sorted { $0.key < $1.key }.map { RawPart(n: $0.key, etag: $0.value) }
        let poll: RawPoll
        do { poll = try await withNet { try await self.api.rawComplete(id: sid, parts: parts) } }
        catch is CancellationError { set(id) { $0.phase = .waiting }; return }
        catch LibraryAPIError.rawRefused(let code, let message) {
            if code == "unfinished" { reslot(id); return }                      // the file did not fully arrive: send it again from a fresh link
            fail(id, code == "unsupported" ? RawFailure(.rejected) : RawFailure(.of(code: code), serverText: message)); return
        }
        catch LibraryAPIError.notFound { set(id) { $0.serverID = nil; $0.plan = nil; $0.uploaded = false; $0.etags = [:]; $0.sent = 0 }; fail(id, RawFailure(.other)); return }
        catch LibraryAPIError.network { fail(id, RawFailure(.offline)); return }
        catch LibraryAPIError.unauthorized { fail(id, RawFailure(.other)); return }
        catch { let f = RawFailure.of(error: error); fail(id, f.problem == .other ? RawFailure(.server) : f); return }
        apply(id, RawPoll(id: poll.id.isEmpty ? sid : poll.id, status: poll.status, item: poll.item, code: poll.code, message: poll.message))
    }

    private func pollLoop() async {
        while true {
            let proc = items.filter { $0.phase == .processing && $0.serverID != nil }
            if proc.isEmpty {
                if uploadsDone { return }
                await wait(0.3); await Task.yield(); continue
            }
            var start = 0
            while start < proc.count { await pollOnce(Array(proc[start..<min(start + batchSize, proc.count)])); start += batchSize }
            await wait(RawVideoRules.pollSeconds); await Task.yield()
        }
    }

    private func pollOnce(_ chunk: [RawItem]) async {
        let answers: [RawPoll]
        do { answers = try await api.rawPoll(ids: chunk.compactMap(\.serverID)) }
        catch {
            // a missed poll is just asked again; only one that has waited far too long is offered again
            let t = now()
            for x in chunk where t - x.processingSince > RawVideoRules.processingGiveUp { fail(x.id, RawFailure(.server)) }
            return
        }
        let byID = Dictionary(answers.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let t = now()
        for x in chunk {
            guard let a = x.serverID.flatMap({ byID[$0] }) else { if t - x.processingSince > RawVideoRules.processingGiveUp { fail(x.id, RawFailure(.server)) }; continue }
            if a.status == .processing, t - x.processingSince > RawVideoRules.processingGiveUp { fail(x.id, RawFailure(.server)) } else { apply(x.id, a) }
        }
    }

    private func apply(_ id: String, _ p: RawPoll) {
        let t = now()
        switch p.status {
        case .ready: finishItem(id, .ready, p.item)
        case .duplicate: finishItem(id, .duplicate, p.item)
        case .processing: set(id) { $0.processingSince = ($0.phase == .processing && $0.processingSince > 0) ? $0.processingSince : t; $0.phase = .processing; $0.uploaded = true; $0.sent = $0.size }
        case .uploading: set(id) { $0.phase = .waiting; $0.uploaded = false }                  // the server has not seen the end: ask it to finish again
        case .failed: set(id) { $0.uploaded = true }; fail(id, RawFailure(.server))      // everything is there: the next try only asks the server to finish
        case .rejected: fail(id, RawFailure(p.code == "too_long" ? .tooLong : p.code == "too_big" ? .tooBig : .rejected, serverText: p.message))
        case .notFound, .error: set(id) { $0.serverID = nil; $0.plan = nil; $0.uploaded = false; $0.etags = [:]; $0.sent = 0 }; fail(id, RawFailure(.other))
        }
    }

    private func finishItem(_ id: String, _ phase: RawPhase, _ item: LibraryPhoto?) {
        guard let before = get(id) else { return }
        if before.phase != phase { if phase == .duplicate { batchDuplicates += 1 } else { batchDone += 1 } }
        let lib = item?.id ?? (phase == .ready ? before.serverID : nil)
        set(id) { $0.phase = phase; $0.item = item; $0.failure = nil; $0.sent = $0.size; $0.libID = lib ?? $0.libID; $0.owned = item?.transient == true; $0.tries = 0; $0.failSince = 0; $0.retryAt = 0 }
        // the original is on the server (or was there already): the private copy is not needed any more (the poster stays until the grid has taken over the tile)
        try? FileManager.default.removeItem(at: directory.appendingPathComponent(before.file))
    }

    /// R315 (Android R294): with the ladder on, a failure a retry can fix (the connection, a time-out or hiccup, an expired link, a refused part) is NOT shown as failed: the video waits for its next
    /// automatic try, keeping what already arrived. Only a failure a retry cannot fix, or an hour of them in a row, becomes the person's.
    private func fail(_ id: String, _ f: RawFailure) {
        if ladder, let cur = get(id), case .retry(let at, let failures, let since) = UploadBackoff.decide(retryable: UploadBackoff.autoRetry(f.problem), failures: cur.tries, since: cur.failSince, now: now(), unit: jitter()) {
            set(id) { $0.phase = .waiting; $0.failure = nil; $0.tries = failures; $0.failSince = since; $0.retryAt = at; $0.reslots = 0 }
            kick = true
            return
        }
        set(id) { $0.phase = .failed; $0.failure = f; $0.retryAt = 0 }
    }
}
