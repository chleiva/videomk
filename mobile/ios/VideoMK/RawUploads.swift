import AVFoundation
import Network
import Observation
import PhotosUI
import SwiftUI
import UniformTypeIdentifiers
import VideoMKCore

// Raw videos in My media (R186, docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 11). Adding a video stores it exactly as it is: the picker's file is moved (never re-encoded, never cut) into the
// queue's own private folder, and `RawVideoQueue` (VideoMKCore) does the rest. The bytes travel through a URLSession with a BACKGROUND configuration, so a transfer goes on while the app
// is not in front; the queue is saved to disk, so it survives a restart. Wording rule: never check, scan, verify, safe or review.

// MARK: the picker's file

/// What the Photos picker hands over for a video here: the file MOVED once into the queue's folder under a random name (the person's file name is never kept; nothing is re-encoded).
struct PickedRawMovie: Transferable {
    let url: URL
    static var directory: URL { RawUploadsModel.directory }
    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(contentType: .movie) { movie in SentTransferredFile(movie.url) } importing: { received in
            try FileManager.default.createDirectory(at: PickedRawMovie.directory, withIntermediateDirectories: true)
            let ext = received.file.pathExtension.isEmpty ? "mov" : received.file.pathExtension.lowercased()
            let dest = PickedRawMovie.directory.appendingPathComponent("\(UUID().uuidString).\(ext)")
            do { try FileManager.default.moveItem(at: received.file, to: dest) }          // no second copy of a big file on the phone
            catch { try FileManager.default.copyItem(at: received.file, to: dest) }
            return PickedRawMovie(url: dest)
        }
    }
}

// MARK: the background transfer

/// Sends parts through a background URLSession. The system keeps the transfer going when the app is suspended; when the app is woken (or relaunched) for it, the finished parts are matched
/// to their video by `taskDescription` ("<video id>|<part number>"; 0 is the one form POST), so a result that arrived while nobody was waiting is not lost.
final class BackgroundRawUploader: NSObject, RawUploading, URLSessionTaskDelegate, @unchecked Sendable {
    static let identifier = "com.videomk.app.rawupload"
    static let shared = BackgroundRawUploader()

    private let lock = NSLock()
    private var waiters: [String: CheckedContinuation<Result<String, Error>, Never>] = [:]
    private var results: [String: Result<String, Error>] = [:]
    private var reports: [String: @Sendable (Int) -> Void] = [:]
    private var lastReport: [String: Date] = [:]
    private var systemCompletion: (() -> Void)?
    private let scratch: URL

    private lazy var session: URLSession = {
        let c = URLSessionConfiguration.background(withIdentifier: Self.identifier)
        c.sessionSendsLaunchEvents = true
        c.isDiscretionary = false
        c.waitsForConnectivity = true            // a lost connection waits for the network instead of failing
        c.allowsCellularAccess = true
        return URLSession(configuration: c, delegate: self, delegateQueue: nil)
    }()

    private override init() {
        scratch = RawUploadsModel.directory.appendingPathComponent("parts", isDirectory: true)
        try? FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: true)
        super.init()
        _ = session            // created at once: the system hands finished tasks back to a session with this identifier
    }

    // MARK: RawUploading

    func post(item: RawItem, file: URL, url: URL, fields: [String: String], progress: @escaping @Sendable (Int) -> Void) async throws {
        let key = "\(item.id)|0"
        _ = try await run(key: key, progress: progress) { [scratch] in
            guard FileManager.default.fileExists(atPath: file.path) else { throw RawSourceGone() }
            let boundary = "vmk-" + UUID().uuidString
            let body = scratch.appendingPathComponent(Self.fileName(key) + ".body")
            try await Task.detached(priority: .utility) { try Self.writeForm(to: body, fields: fields, file: file, mimeType: item.mime, boundary: boundary) }.value
            var req = URLRequest(url: url); req.httpMethod = "POST"
            Self.limit(&req, wifiOnly: item.wifiOnly)
            req.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
            // deliberately no Authorization header: the presigned fields are the credential
            let task = self.session.uploadTask(with: req, fromFile: body)
            task.taskDescription = key
            return task
        }
    }

    func putPart(item: RawItem, n: Int, file: URL, offset: Int, length: Int, url: URL, progress: @escaping @Sendable (Int) -> Void) async throws -> String {
        let key = "\(item.id)|\(n)"
        return try await run(key: key, progress: progress) { [scratch] in
            guard FileManager.default.fileExists(atPath: file.path) else { throw RawSourceGone() }
            let part = scratch.appendingPathComponent(Self.fileName(key) + ".part")
            try await Task.detached(priority: .utility) { try Self.copyRange(of: file, offset: offset, length: length, to: part) }.value
            var req = URLRequest(url: url); req.httpMethod = "PUT"
            Self.limit(&req, wifiOnly: item.wifiOnly)
            let task = self.session.uploadTask(with: req, fromFile: part)
            task.taskDescription = key
            return task
        }
    }

    /// "Add when on Wi-Fi": the request itself may not use mobile data or a constrained path (the queue also holds the video, this is the belt on top of the braces).
    nonisolated static func limit(_ req: inout URLRequest, wifiOnly: Bool) {
        guard wifiOnly else { return }
        req.allowsCellularAccess = false
        req.allowsExpensiveNetworkAccess = false
        req.allowsConstrainedNetworkAccess = false
    }

    private func run(key: String, progress: @escaping @Sendable (Int) -> Void, make: () async throws -> URLSessionUploadTask) async throws -> String {
        if let r = lock.withLock({ results.removeValue(forKey: key) }) { return try r.get() }
        // a task of this part may still be running (the app was relaunched): wait for that one, never start a second
        let existing = await session.allTasks.first { $0.taskDescription == key }
        let fresh: URLSessionUploadTask? = existing == nil ? try await make() : nil
        let result: Result<String, Error> = await withCheckedContinuation { c in
            let early: Result<String, Error>? = lock.withLock {
                if let r = results.removeValue(forKey: key) { return r }
                waiters[key] = c; reports[key] = progress
                return nil
            }
            if let early { c.resume(returning: early); fresh?.cancel(); return }
            fresh?.resume()
        }
        return try result.get()
    }

    // MARK: stopping

    /// A video that was removed: its transfers stop and nothing of it stays on disk.
    func cancel(itemID: String) {
        session.getAllTasks { tasks in tasks.filter { $0.taskDescription?.hasPrefix(itemID + "|") == true }.forEach { $0.cancel() } }
        lock.withLock { for k in results.keys where k.hasPrefix(itemID + "|") { results[k] = nil } }
        if let names = try? FileManager.default.contentsOfDirectory(atPath: scratch.path) {
            for n in names where n.hasPrefix(Self.fileName(itemID + "|")) { try? FileManager.default.removeItem(at: scratch.appendingPathComponent(n)) }
        }
    }

    func cancelAll() {
        session.getAllTasks { $0.forEach { $0.cancel() } }
        lock.withLock { results = [:] }
        try? FileManager.default.removeItem(at: scratch)
        try? FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: true)
    }

    // MARK: the system calls back

    /// Called from `AppDelegate.application(_:handleEventsForBackgroundURLSession:)`. The system's handler is called once the finished parts were handled (a few seconds later, so the
    /// next part of each video can be started while the app still has time to run).
    func attachSystemCompletion(_ handler: @escaping () -> Void) { lock.withLock { systemCompletion = handler } }

    func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64, totalBytesSent: Int64, totalBytesExpectedToSend: Int64) {
        guard let key = task.taskDescription else { return }
        let report: (@Sendable (Int) -> Void)? = lock.withLock {
            guard let r = reports[key] else { return nil }
            let now = Date()
            if let last = lastReport[key], now.timeIntervalSince(last) < 0.25, totalBytesSent < totalBytesExpectedToSend { return nil }
            lastReport[key] = now
            return r
        }
        report?(Int(totalBytesSent))
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let key = task.taskDescription else { return }
        let result: Result<String, Error>
        if let error {
            result = (error as? URLError)?.code == .cancelled ? .failure(CancellationError()) : .failure(LibraryAPIError.network)
        } else if let http = task.response as? HTTPURLResponse {
            switch http.statusCode {
            case 200..<300: result = .success(http.value(forHTTPHeaderField: "ETag") ?? "")
            case 400..<500: result = .failure(RawUploadRefused())            // the link expired or was never valid: a fresh one is asked for
            default: result = .failure(LibraryAPIError.server)
            }
        } else { result = .failure(LibraryAPIError.network) }
        for ext in ["part", "body"] { try? FileManager.default.removeItem(at: scratch.appendingPathComponent(Self.fileName(key) + "." + ext)) }
        lock.withLock {
            reports[key] = nil; lastReport[key] = nil
            if let c = waiters.removeValue(forKey: key) { c.resume(returning: result) } else if case .failure(let e) = result, e is CancellationError {} else { results[key] = result }
        }
    }

    func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        guard let done = lock.withLock({ () -> (() -> Void)? in let d = systemCompletion; systemCompletion = nil; return d }) else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { done() }
    }

    // MARK: files

    private static func fileName(_ key: String) -> String { key.replacingOccurrences(of: "|", with: "-") }

    nonisolated static func copyRange(of source: URL, offset: Int, length: Int, to dest: URL) throws {
        try? FileManager.default.removeItem(at: dest)
        FileManager.default.createFile(atPath: dest.path, contents: nil)
        let input = try FileHandle(forReadingFrom: source), out = try FileHandle(forWritingTo: dest)
        defer { try? input.close(); try? out.close() }
        try input.seek(toOffset: UInt64(offset))
        var left = length
        while left > 0 {
            guard let chunk = try input.read(upToCount: min(left, 4 << 20)), !chunk.isEmpty else { break }
            try out.write(contentsOf: chunk); left -= chunk.count
        }
    }

    nonisolated static func writeForm(to url: URL, fields: [String: String], file: URL, mimeType: String, boundary: String) throws {
        try? FileManager.default.removeItem(at: url)
        FileManager.default.createFile(atPath: url.path, contents: nil)
        let out = try FileHandle(forWritingTo: url), input = try FileHandle(forReadingFrom: file)
        defer { try? out.close(); try? input.close() }
        for (name, value) in fields.sorted(by: { $0.key < $1.key }) {
            try out.write(contentsOf: Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(name)\"\r\n\r\n\(value)\r\n".utf8))
        }
        // the file name inside the form is generic: the real name is never sent anywhere. The file is the LAST part, as S3 requires.
        try out.write(contentsOf: Data("--\(boundary)\r\nContent-Disposition: form-data; name=\"file\"; filename=\"video\"\r\nContent-Type: \(mimeType)\r\n\r\n".utf8))
        while let chunk = try input.read(upToCount: 1 << 20), !chunk.isEmpty { try out.write(contentsOf: chunk) }
        try out.write(contentsOf: Data("\r\n--\(boundary)--\r\n".utf8))
    }
}

/// The app woke for finished background transfers: the model that owns the queue carries on (it may not exist yet when the system wakes the app: the wake is kept until it does).
@MainActor enum RawUploadWake {
    private static var handler: (@MainActor () -> Void)?
    private static var pending = false
    static func register(_ h: @escaping @MainActor () -> Void) { handler = h; if pending { pending = false; h() } }
    static func fire() { if let handler { handler() } else { pending = true } }
}

// MARK: the connection

/// `NWPathMonitor` behind the queue's `RawNetworkState`: metered = expensive or constrained. `onChange` fires on every path update (the queue then looks again at what waits for Wi-Fi).
final class PathMeter: RawNetworkState, @unchecked Sendable {
    private let monitor = NWPathMonitor()
    private let lock = NSLock()
    private var metered = false
    private var satisfied = true
    private var handler: (@Sendable (_ satisfied: Bool) -> Void)?

    init() {
        monitor.pathUpdateHandler = { [weak self] path in
            guard let self else { return }
            let h: (@Sendable (Bool) -> Void)? = self.lock.withLock {
                self.metered = RawNetworkRule.metered(expensive: path.isExpensive, constrained: path.isConstrained)
                self.satisfied = path.status == .satisfied
                return self.handler
            }
            h?(path.status == .satisfied)
        }
        monitor.start(queue: DispatchQueue(label: "vmk.raw.path"))
    }

    func isMetered() -> Bool { lock.withLock { metered } }
    func onChange(_ h: @escaping @Sendable (Bool) -> Void) { lock.withLock { handler = h } }
}

/// Picks that wait for the person's answer (the size reached `RawVideoRules.confirmBytes`): the files are already inside the queue's folder, nothing was sent or asked of the server.
struct RawOffer: Identifiable {
    let id = UUID()
    var items: [RawItem]
    var advice: RawUploadAdvice
}

// MARK: the model

/// The raw uploads of the Media tab for one session: the queue, what the tiles show, and the steps a person takes (pick, Try again, Remove).
@MainActor @Observable
final class RawUploadsModel {
    /// Where the private copies, their posters and the saved queue live: Application Support (never purged by the system), out of device backups.
    nonisolated static var directory: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("VMKRawVideos", isDirectory: true)
        try? FileManager.default.createDirectory(at: base, withIntermediateDirectories: true)
        var v = URLResourceValues(); v.isExcludedFromBackup = true
        var d = base; try? d.setResourceValues(v)
        return base
    }

    let queue: RawVideoQueue
    private let uploader: BackgroundRawUploader?
    private(set) var items: [RawItem] = []
    private(set) var batch = RawBatch.empty
    /// Videos picked whose file is still being moved in: one quiet "waiting" tile each.
    private(set) var picking = 0
    @ObservationIgnored var onSettled: (@MainActor (_ ready: [String]) async -> Void)?
    /// The one line for a batch that finished with nothing failed ("Added 25 videos"): the tiles hand over to the grid, so the line is said once, as a toast.
    @ObservationIgnored var onSummary: (@MainActor (String) -> Void)?
    @ObservationIgnored private var runner: Task<Void, Never>?
    @ObservationIgnored private var started = false
    @ObservationIgnored private var posters: [String: UIImage] = [:]
    @ObservationIgnored private let meter: PathMeter?
    @ObservationIgnored private let speed: any UploadSpeedStoring
    @ObservationIgnored private var hosts: [String] = []
    @ObservationIgnored private var settledBatch = false
    @ObservationIgnored private var announced = false

    /// The largest file the server takes (`summary.videos.max_file_bytes`, else 20 GB); set by the Media model when the summary arrives.
    @ObservationIgnored var maxFileBytes = RawVideoRules.defaultMaxFileBytes
    /// Set when the person has to answer "Add 2 videos? 6.4 GB": the screen shows the question; `accept` and `decline` end it.
    private(set) var offer: RawOffer?

    init(api: any LibraryAPI, fake: Bool = false) {
        let dir = fake ? FileManager.default.temporaryDirectory.appendingPathComponent("VMKRawFake-\(UUID().uuidString)", isDirectory: true) : Self.directory
        if fake {
            uploader = nil; meter = nil; speed = MemorySpeedStore()
            queue = RawVideoQueue(directory: dir, api: api, uploader: FakeRawUploader())
        } else {
            let m = PathMeter(), s = DefaultsSpeedStore()
            uploader = .shared; meter = m; speed = s
            queue = RawVideoQueue(directory: dir, api: api, uploader: BackgroundRawUploader.shared, network: m, speed: s)
        }
        directoryURL = dir
    }
    let directoryURL: URL

    /// What the tiles and the status line show: the queue's batch plus the picks still being moved in.
    var shownBatch: RawBatch { RawBatch(total: batch.total + picking, done: batch.done, failed: batch.failed, duplicates: batch.duplicates, active: batch.active || picking > 0, held: batch.held) }
    var isEmpty: Bool { items.isEmpty && picking == 0 }
    var failedItems: [RawItem] { items.filter { $0.phase == .failed } }

    func start() async {
        guard !started else { await queue.networkChanged(); kick(); return }
        started = true
        await queue.setObserver { [weak self] items, batch in Task { @MainActor in self?.apply(items, batch) } }
        RawUploadWake.register { [weak self] in self?.kick() }
        meter?.onChange { [weak self] satisfied in
            // the connection is back, or Wi-Fi came or went: what only waited for it carries on, and videos that wait for Wi-Fi are looked at again
            Task { @MainActor in guard let self else { return }; if satisfied { _ = await self.queue.retryOffline() }; await self.queue.networkChanged(); self.kick() }
        }
        kick()
    }

    /// Runs the queue (a second call while it runs only asks it to look again).
    func kick() {
        guard runner == nil else { Task { await queue.run() }; return }
        runner = Task { [weak self] in
            guard let self else { return }
            await queue.run()
            runner = nil
            if await queue.hasWork() { kick() }
        }
    }

    // MARK: the picker

    /// The system picker's videos, in the order chosen: a quiet tile at once for each; each file is moved in and read for its length and poster. Then ONE gate (`RawPickGate`): a video above
    /// the largest size is refused at once in plain words; small picks go up straight away; from 1 GB together the person is asked once (size, time, Wi-Fi only). Every way of adding
    /// videos ends here.
    func add(_ picked: [PhotosPickerItem]) async {
        guard !picked.isEmpty else { return }
        picking += picked.count; settledBatch = false; announced = false
        let dates = PhotoMetaSettings.dates()
        var unreadable = 0
        var moved: [RawItem] = []
        for item in picked {
            defer { picking = max(0, picking - 1) }
            guard let movie = try? await item.loadTransferable(type: PickedRawMovie.self) else { unreadable += 1; continue }
            let probe = await RawProbe.read(movie.url, dates: dates)
            guard let size = (try? movie.url.resourceValues(forKeys: [.fileSizeKey]).fileSize), size > 0 else { try? FileManager.default.removeItem(at: movie.url); unreadable += 1; continue }
            var poster: String?
            if let data = probe.poster { let name = movie.url.deletingPathExtension().lastPathComponent + ".jpg"; try? data.write(to: directoryURL.appendingPathComponent(name)); poster = name }
            let ext = movie.url.pathExtension
            moved.append(RawItem(file: movie.url.lastPathComponent, size: size, mime: RawVideoRules.contentType(mime: UTType(filenameExtension: ext)?.preferredMIMEType, ext: ext), taken: probe.taken,
                                 duration: probe.duration, posterFile: poster, hasAudio: probe.hasAudio))
        }
        if unreadable > 0 { await queue.addUnreadable(count: unreadable) }
        await gate(moved)
    }

    private func gate(_ moved: [RawItem]) async {
        guard !moved.isEmpty else { return }
        let out = RawPickGate.decide(moved + (offer?.items ?? []), maxBytes: maxFileBytes, metered: meter?.isMetered() ?? false, bytesPerSecond: speed.bytesPerSecond)
        if !out.tooBig.isEmpty { await queue.enqueue(out.tooBig, maxBytes: maxFileBytes); kick() }          // the plain refusal, no call, no byte
        guard !out.ok.isEmpty else { offer = nil; return }
        if out.needsConfirm { offer = RawOffer(items: out.ok, advice: out.advice); UIAccessibility.post(notification: .announcement, argument: out.advice.title); return }
        offer = nil
        await queue.enqueue(out.ok, maxBytes: maxFileBytes); kick()
    }

    /// The answer "Add" or "Add when on Wi-Fi" / "Add now": the videos go into the queue (`wifiOnly`: not over mobile data).
    func accept(wifiOnly: Bool) {
        guard let o = offer else { return }
        offer = nil
        Task { await queue.enqueue(o.items, maxBytes: maxFileBytes, wifiOnly: wifiOnly); kick() }
    }

    /// "Cancel": nothing was sent, so nothing is left behind (the private copies and posters go).
    func decline() {
        guard let o = offer else { return }
        offer = nil
        for x in o.items {
            try? FileManager.default.removeItem(at: directoryURL.appendingPathComponent(x.file))
            if let p = x.posterFile { try? FileManager.default.removeItem(at: directoryURL.appendingPathComponent(p)) }
        }
    }

    /// The screens that can show the question register while they are visible; only the one on top asks (a sheet over the Media tab, not both).
    func registerHost(_ id: String) { hosts.removeAll { $0 == id }; hosts.append(id) }
    func unregisterHost(_ id: String) { hosts.removeAll { $0 == id } }
    func isHost(_ id: String) -> Bool { hosts.last == id }

    // MARK: what the tiles do

    func retry(_ id: String) { Task { await queue.retry(id); kick() } }
    func remove(_ id: String) { uploader?.cancel(itemID: id); posters[id] = nil; Task { await queue.remove(id) } }

    /// The grid shows these now: their tiles go.
    func acknowledge(_ ids: [String]) { Task { await queue.acknowledge(ids) } }

    /// The poster of a tile: the phone's own, small, decoded once.
    func poster(for item: RawItem) -> UIImage? {
        if let hit = posters[item.id] { return hit }
        guard let name = item.posterFile, let data = try? Data(contentsOf: directoryURL.appendingPathComponent(name)), let img = UIImage(data: data) else { return nil }
        posters[item.id] = img
        return img
    }

    /// Sign-out or a deleted account: everything goes, on the phone and in the system's transfers.
    func wipe() async {
        uploader?.cancelAll()
        await queue.clear()
        runner?.cancel(); runner = nil
        posters = [:]; picking = 0; offer = nil
        if let names = try? FileManager.default.contentsOfDirectory(atPath: directoryURL.path) { for n in names where n != "parts" { try? FileManager.default.removeItem(at: directoryURL.appendingPathComponent(n)) } }
    }

    private func apply(_ list: [RawItem], _ b: RawBatch) {
        let before = Set(items.filter { $0.phase == .ready || $0.phase == .duplicate }.map(\.id))
        items = list; batch = b
        if list.isEmpty { settledBatch = false }
        let nowDone = list.filter { $0.phase == .ready || $0.phase == .duplicate }.map(\.id).filter { !before.contains($0) }
        if !nowDone.isEmpty { let ready = list.filter { $0.phase == .ready || $0.phase == .duplicate }.map(\.id); Task { await onSettled?(ready) } }
        if !announced, b.active, b.total > 0 { announced = true; UIAccessibility.post(notification: .announcement, argument: RawWords.status(shownBatch)) }
        if !b.active, picking == 0, !settledBatch, let line = RawWords.settled(b) {
            settledBatch = true
            Haptics.play(.uploadDone)
            UIAccessibility.post(notification: .announcement, argument: line)
            onSummary?(line)
        }
    }

    #if DEBUG
    /// Screenshots: a state of the tiles without any network.
    func debugShow(_ list: [RawItem], batch b: RawBatch) { items = list; batch = b }
    #endif
}

/// The fake library's upload: a short pause per part.
private struct FakeRawUploader: RawUploading {
    func post(item: RawItem, file: URL, url: URL, fields: [String: String], progress: @escaping @Sendable (Int) -> Void) async throws { try await Task.sleep(for: .milliseconds(300)); progress(item.size) }
    func putPart(item: RawItem, n: Int, file: URL, offset: Int, length: Int, url: URL, progress: @escaping @Sendable (Int) -> Void) async throws -> String { try await Task.sleep(for: .milliseconds(200)); progress(length); return "\"fake-\(n)\"" }
}

// MARK: reading the file

/// What the phone can say about a video without sending it: its length, whether it has sound, a poster frame and the time it was taken.
enum RawProbe {
    struct Facts { var duration: Double?; var hasAudio = false; var poster: Data?; var taken: String? }

    static func read(_ file: URL, dates: Bool) async -> Facts {
        let asset = AVURLAsset(url: file)
        var f = Facts()
        if let d = try? await asset.load(.duration), d.isNumeric { f.duration = d.seconds }
        f.hasAudio = !((try? await asset.loadTracks(withMediaType: .audio)) ?? []).isEmpty
        let gen = AVAssetImageGenerator(asset: asset)
        gen.appliesPreferredTrackTransform = true
        gen.maximumSize = CGSize(width: 480, height: 480)
        var frame = try? await gen.image(at: CMTime(seconds: (f.duration ?? 0) > 1.2 ? 0.5 : 0, preferredTimescale: 600)).image
        if frame == nil { frame = try? await gen.image(at: .zero).image }
        f.poster = frame.flatMap { UIImage(cgImage: $0).jpegData(compressionQuality: 0.8) }
        if dates, let item = try? await asset.load(.creationDate) {
            // "2024-07-14T10:12:03+0200": the wall-clock time as the phone wrote it (the server keeps local time, never converted)
            if let s = try? await item.load(.stringValue), s.count >= 19 { f.taken = String(s.prefix(19)) }
            else if let d = try? await item.load(.dateValue) {
                let fmt = DateFormatter(); fmt.locale = Locale(identifier: "en_US_POSIX"); fmt.timeZone = .current; fmt.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
                f.taken = fmt.string(from: d)
            }
        }
        return f
    }
}

// MARK: the question before a big add

/// "Add 2 videos?  6.4 GB · About 25 min on this connection" with the choice of Wi-Fi only. Shown only from 1 GB together (small picks never ask). On Wi-Fi: Add / Cancel. On mobile data
/// (expensive or constrained): the first button is "Add when on Wi-Fi", then "Add now", then Cancel. A native confirmation dialog: Dynamic Type, VoiceOver and the 44 pt targets come with it.
private struct RawOfferDialog: ViewModifier {
    let raw: RawUploadsModel?
    let host: String

    private var shown: Binding<Bool> {
        Binding(get: { raw?.offer != nil && raw?.isHost(host) == true }, set: { on in if !on { raw?.decline() } })   // a tap outside is Cancel; after a button the offer is already gone
    }

    func body(content: Content) -> some View {
        content
            .onAppear { raw?.registerHost(host) }
            .onDisappear { raw?.unregisterHost(host) }
            .confirmationDialog(raw?.offer?.advice.title ?? "", isPresented: shown, titleVisibility: .visible, presenting: raw?.offer) { o in
                if o.advice.metered {
                    Button(tr("mvid.advice.wifi")) { Haptics.play(.selection); raw?.accept(wifiOnly: true) }
                    Button(tr("mvid.advice.now")) { Haptics.play(.selection); raw?.accept(wifiOnly: false) }
                } else {
                    Button(tr("mvid.advice.add")) { Haptics.play(.selection); raw?.accept(wifiOnly: false) }
                }
                Button(tr("mvid.advice.cancel"), role: .cancel) { raw?.decline() }
            } message: { o in
                Text([o.advice.body, o.advice.mobileDataLine].compactMap { $0 }.joined(separator: "\n"))
            }
    }
}

extension View {
    /// The question before a big add; `host` names the screen (only the one on top asks).
    func rawOfferDialog(_ raw: RawUploadsModel?, host: String) -> some View { modifier(RawOfferDialog(raw: raw, host: host)) }
}
