import Foundation
import Observation

// R252, slice C7 (the photo half): photos go up WHEN THEY ARE ATTACHED (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md section 3.6), a few at a time, in the order attached (Android twin: core/PhotoUploads.kt).
//
// A prepared photo is a small JPEG FILE of the draft (never bytes held for the draft: 500 photos used to be 100 to 500 MB of memory). The queue reads one file only when its upload starts (at most three at a
// time) and forgets the bytes at once. Its state is saved in a journal beside the files, so a killed app finds its draft photos and the ids the server already gave them, and carries on (a photo whose id is
// older than `staleAfter` is simply sent again: the server removes unused uploads after two days). The draft belongs to the account that made it: another account never finds it, never sends it, and its
// files are removed.
//
// Rules (all tested without the network): order of attaching, three at a time, the shared network rule (`UploadGate`: Wi-Fi hold, no connection), three tries per photo before "didn't upload" (a lost
// connection is never a try), Try again, removal cancels and deletes the local file, and a Create takes the photos over with the ids already got.

/// One photo of the draft: its prepared file, what was read from the original, and the id the server gave it once it is up (`uploadedAt` is when).
public struct DraftPhoto: Sendable, Equatable, Identifiable {
    public let id: String
    public let file: URL
    public let bytes: Int64
    public var meta: PhotoMeta?
    public var serverID: String?
    public var uploadedAt: Date?
    public var seq: Int?
    public init(id: String = UUID().uuidString, file: URL, bytes: Int64, meta: PhotoMeta? = nil, serverID: String? = nil, uploadedAt: Date? = nil, seq: Int? = nil) {
        self.id = id; self.file = file; self.bytes = bytes; self.meta = meta; self.serverID = serverID; self.uploadedAt = uploadedAt; self.seq = seq
    }
}

public enum PhotoUp: Sendable, Equatable {
    /// Waiting for its turn.
    case queued
    /// Held by the network rule: no connection, or mobile data with a lot still to send.
    case waiting(UploadRules.Hold)
    case uploading
    case done(serverID: String)
    /// Three tries failed (or the file is gone): "didn't upload", Try again. `canRetry` false when the file itself is gone.
    case failed(canRetry: Bool)
}

/// Where the queue saves its state between runs.
public protocol PhotoJournal: Sendable {
    func load() -> [DraftPhoto]
    func save(_ entries: [DraftPhoto])
}

/// One JSON file in the draft folder, written atomically (a kill never leaves half of it). Unreadable or unknown content reads as an empty draft. The draft belongs to the account that made it.
public final class FilePhotoJournal: PhotoJournal, @unchecked Sendable {
    private let dir: URL
    private let owner: @Sendable () -> String?
    public init(directory: URL, owner: @escaping @Sendable () -> String? = { nil }) { dir = directory; self.owner = owner }
    private var file: URL { dir.appendingPathComponent("journal.json") }

    public func load() -> [DraftPhoto] {
        guard let data = try? Data(contentsOf: file), let o = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else { return [] }
        let me = owner()
        if let stored = o["owner"] as? String, let me, stored != me {      // another account's draft: never found, never sent, its files removed
            if let names = try? FileManager.default.contentsOfDirectory(atPath: dir.path) { for n in names { try? FileManager.default.removeItem(at: dir.appendingPathComponent(n)) } }
            return []
        }
        return ((o["photos"] as? [Any]) ?? []).compactMap { e -> DraftPhoto? in
            guard let p = e as? [String: Any], let id = p["id"] as? String, let name = p["file"] as? String, !name.contains("/"), !name.contains("..") else { return nil }
            let url = dir.appendingPathComponent(name)
            let meta = PhotoMeta(taken: p["taken"] as? String, lat: Quote.num(p["lat"]), lon: Quote.num(p["lon"]), src: p["src"] as? String, tz: p["tz"] as? String)
            let bytes = Quote.num(p["bytes"]).map { Int64($0) } ?? Int64((try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0)
            return DraftPhoto(id: id, file: url, bytes: bytes, meta: meta.isEmpty ? nil : meta, serverID: p["server"] as? String, uploadedAt: Quote.num(p["at"]).map { Date(timeIntervalSince1970: $0) }, seq: Quote.int(p["seq"]))
        }
    }

    public func save(_ entries: [DraftPhoto]) {
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let photos: [[String: Any]] = entries.map { d in
            var p: [String: Any] = ["id": d.id, "file": d.file.lastPathComponent, "bytes": d.bytes]
            if let t = d.meta?.taken { p["taken"] = t }
            if let lat = d.meta?.lat { p["lat"] = lat }
            if let lon = d.meta?.lon { p["lon"] = lon }
            if let src = d.meta?.src { p["src"] = src }; if let tz = d.meta?.tz { p["tz"] = tz }      // R296: new optional keys; an older build ignores them
            if let s = d.serverID { p["server"] = s }
            if let a = d.uploadedAt { p["at"] = a.timeIntervalSince1970 }
            if let q = d.seq { p["seq"] = q }
            return p
        }
        var o: [String: Any] = ["v": 1, "photos": photos]
        if let me = owner() { o["owner"] = me }
        if let data = try? JSONSerialization.data(withJSONObject: o) { try? data.write(to: file, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication]) }
    }
}

public final class MemoryPhotoJournal: PhotoJournal, @unchecked Sendable {
    private let lock = NSLock()
    private var entries: [DraftPhoto] = []
    public init(_ entries: [DraftPhoto] = []) { self.entries = entries }
    public func load() -> [DraftPhoto] { lock.withLock { entries } }
    public func save(_ e: [DraftPhoto]) { lock.withLock { entries = e } }
}

@MainActor @Observable
public final class PhotoUploadQueue {
    public static let parallel = 3
    public static let tries = 3
    /// A server id older than this is not trusted (the server removes unused uploads after two days): the photo is sent again.
    public static let staleAfter: TimeInterval = 36 * 3600

    private final class Item {
        var entry: DraftPhoto
        var state: PhotoUp
        var failures = 0
        var task: Task<Void, Never>?
        init(_ e: DraftPhoto, _ s: PhotoUp) { entry = e; state = s }
    }

    /// The state of every photo that is shown (hidden ones, waiting for an Undo window to end, are not in it).
    public private(set) var states: [String: PhotoUp] = [:]
    /// The photos shown, in the order attached.
    public private(set) var ids: [String] = []

    @ObservationIgnored private var items: [String: Item] = [:]
    @ObservationIgnored private var order: [String] = []
    @ObservationIgnored private var hidden: Set<String> = []
    @ObservationIgnored private var inFlight = 0
    @ObservationIgnored private var closed = false
    @ObservationIgnored private var gateToken: UUID?
    /// The most uploads that ran at the same time (a test reads it: it must never exceed `parallel`).
    @ObservationIgnored public private(set) var peakInFlight = 0
    /// The photos in the order their uploads were STARTED (the queue's order; the calls themselves may overlap in any order).
    @ObservationIgnored public private(set) var startOrder: [String] = []
    @ObservationIgnored private let send: @Sendable (String, Data) async throws -> String
    @ObservationIgnored private let gate: UploadGate
    @ObservationIgnored private let journal: (any PhotoJournal)?
    @ObservationIgnored private let now: @Sendable () -> Date
    @ObservationIgnored private let parallel: Int
    @ObservationIgnored private let tries: Int
    @ObservationIgnored private let retryWait: @Sendable (Int) async -> Void
    @ObservationIgnored private let offlineLook: @Sendable () async -> Void
    @ObservationIgnored private let staleAfter: TimeInterval
    @ObservationIgnored private let gateKey = "photos"
    /// Called when an item's file should leave the disk (the app deletes the draft's JPEG; tests count).
    @ObservationIgnored public var onFileRemoved: (@Sendable (URL) -> Void)?
    /// Called after a photo's upload was started again from nothing (a background transfer is cancelled by the app's transport).
    @ObservationIgnored public var onCancelled: (@Sendable (String) -> Void)?

    /// `send(key, data)` sends one prepared photo and answers its id on the server; it throws `APIError` (a lost connection is `.network`). `key` is stable for the photo (the same one on every try).
    public init(send: @escaping @Sendable (String, Data) async throws -> String, gate: UploadGate, journal: (any PhotoJournal)? = nil, now: @escaping @Sendable () -> Date = { .now },
                parallel: Int = PhotoUploadQueue.parallel, tries: Int = PhotoUploadQueue.tries, staleAfter: TimeInterval = PhotoUploadQueue.staleAfter,
                retryWait: @escaping @Sendable (Int) async -> Void = { try? await Task.sleep(for: .milliseconds(1500 * $0)) },
                offlineLook: @escaping @Sendable () async -> Void = { try? await Task.sleep(for: .seconds(20)) }) {
        self.send = send; self.gate = gate; self.journal = journal; self.now = now; self.parallel = max(1, parallel); self.tries = max(1, tries); self.staleAfter = staleAfter; self.retryWait = retryWait; self.offlineLook = offlineLook
        gateToken = gate.observe { [weak self] in Task { @MainActor in self?.holdChanged() } }
    }

    // MARK: reading

    public var size: Int { ids.count }
    public var failedCount: Int { ids.filter { if case .failed = states[$0] { true } else { false } }.count }
    /// Photos still to go up (waiting, held or on their way).
    public var pending: Int { ids.filter { switch states[$0] { case .done?, .failed?: false; default: true } }.count }
    public var idle: Bool { pending == 0 }
    public func entry(_ id: String) -> DraftPhoto? { items[id]?.entry }
    /// The id the server gave this photo when it is up and the id is still trusted; nil otherwise (the request then sends the file).
    public func readyID(_ id: String) -> String? {
        guard let it = items[id], case .done(let sid) = it.state, fresh(it.entry) else { return nil }
        return sid
    }
    private func fresh(_ e: DraftPhoto) -> Bool { e.serverID != nil && (e.uploadedAt.map { now().timeIntervalSince($0) < staleAfter } ?? false) }

    // MARK: the draft

    /// A new photo of the draft: appended, saved, and started when a place is free.
    public func add(_ d: DraftPhoto) {
        guard items[d.id] == nil, !closed else { return }
        let it = Item(d, .queued)
        items[d.id] = it; order.append(d.id)
        publish(); persist(); pump()
    }

    /// A killed app finds its draft again: photos with an id that is still trusted are up, the rest go up again; a file that is gone is dropped.
    public func restore() {
        guard let journal else { return }
        for d in journal.load() where items[d.id] == nil && FileManager.default.fileExists(atPath: d.file.path) {
            var e = d
            let trusted = e.serverID != nil && (e.uploadedAt.map { now().timeIntervalSince($0) < staleAfter } ?? false)
            if !trusted { e.serverID = nil; e.uploadedAt = nil }
            items[e.id] = Item(e, trusted ? .done(serverID: e.serverID ?? "") : .queued); order.append(e.id)
        }
        publish(); persist(); pump()
    }

    /// Try again for one that did not upload.
    public func retry(_ id: String) {
        guard let it = items[id], case .failed(true) = it.state else { return }
        it.failures = 0; it.state = .queued
        publish(); pump()
    }

    public func retryAll() { for id in order { retry(id) } }

    /// Take items off the screen while an Undo window is open: nothing is cancelled or deleted, uploads go on. Returns where they were.
    @discardableResult public func hide(_ remove: [String]) -> [(Int, String)] {
        let positions = remove.compactMap { id in ids.firstIndex(of: id).map { ($0, id) } }
        hidden.formUnion(remove)
        publish()
        return positions
    }

    /// Undo: the items are back at their old places.
    public func unhide(_ restored: [String]) { hidden.subtract(restored); publish() }

    /// The Undo window ended (or removal is final): uploads are cancelled and the files are deleted.
    public func commit(_ removed: [String]) {
        for id in removed {
            guard let it = items.removeValue(forKey: id) else { continue }
            it.task?.cancel(); order.removeAll { $0 == id }; hidden.remove(id)
            onCancelled?(id)
            delete(it.entry.file)
        }
        publish(); persist(); reportBytes()
    }

    public func remove(_ id: String) { commit([id]) }

    /// The Create tap took the photos over: nothing is cancelled and no server copy is touched; the files are the request's to copy and then `clearAfterSend` removes them.
    public func clearAfterSend() {
        for it in items.values { it.task?.cancel() }
        let all = items.values.map(\.entry)
        items = [:]; order = []; hidden = []; inFlight = 0
        publish(); persist(); reportBytes()
        for e in all { delete(e.file) }
    }

    /// Discard the draft: stop every upload and delete every file.
    public func discard() {
        for id in order { onCancelled?(id) }
        clearAfterSend()
    }

    /// The screen is gone for good (sign-out): uploads stop, the journal stays for the next start of the same account.
    public func close() { closed = true; for it in items.values { it.task?.cancel() }; if let gateToken { gate.unobserve(gateToken) }; gateToken = nil }

    private func delete(_ url: URL) { if let f = onFileRemoved { f(url) } else { try? FileManager.default.removeItem(at: url) } }

    // MARK: running

    private func publish() {
        let shown = order.filter { !hidden.contains($0) }
        ids = shown
        var s: [String: PhotoUp] = [:]
        for id in shown { if let it = items[id] { s[id] = it.state } }
        states = s
    }

    private func persist() { journal?.save(order.compactMap { items[$0]?.entry }) }

    private func reportBytes() {
        let left = items.values.filter { switch $0.state { case .done, .failed: false; default: true } }.reduce(Int64(0)) { $0 + $1.entry.bytes }
        gate.report(gateKey, bytes: left)
    }

    /// The network rule changed: waiting items show why (or go back to queued) and the pump looks again.
    private func holdChanged() {
        let h = gate.hold()
        var changed = false
        for it in items.values {
            switch it.state {
            case .queued where h != .none: it.state = .waiting(h); changed = true
            case .waiting where h == .none: it.state = .queued; changed = true
            case .waiting(let was) where was != h: it.state = .waiting(h); changed = true
            default: break
            }
        }
        if changed { publish() }
        pump()
    }

    private func pump() {
        guard !closed else { return }
        reportBytes()
        while inFlight < parallel, let id = order.first(where: { id in
            guard let it = items[id], it.task == nil else { return false }
            switch it.state { case .queued, .waiting: return true; default: return false }
        }), let it = items[id] {
            inFlight += 1; peakInFlight = max(peakInFlight, inFlight); startOrder.append(id)
            it.task = Task { [weak self] in await self?.run(id) }
        }
    }

    private func set(_ id: String, _ s: PhotoUp) {
        guard let it = items[id], it.state != s else { return }
        it.state = s
        publish()
    }

    private func finish(_ id: String) {
        inFlight = max(0, inFlight - 1)
        items[id]?.task = nil
        pump()
    }

    private func run(_ id: String) async {
        defer { finish(id) }
        while !Task.isCancelled {
            await gate.awaitOpen { hold in Task { @MainActor [weak self] in if let it = self?.items[id], case .uploading = it.state { return }; self?.set(id, .waiting(hold)) } }
            if Task.isCancelled { return }
            guard let it = items[id] else { return }
            guard let data = try? Data(contentsOf: it.entry.file), !data.isEmpty else { set(id, .failed(canRetry: false)); reportBytes(); return }
            set(id, .uploading)
            do {
                let sid = try await send("draft/\(id)", data)
                guard let it = items[id] else { return }
                it.entry.serverID = sid; it.entry.uploadedAt = now()
                set(id, .done(serverID: sid))
                persist(); reportBytes()
                return
            } catch is CancellationError {
                return
            } catch let e as APIError where e == .network {
                set(id, .waiting(.offline))          // a lost connection is never a try: it waits and looks again by itself
                await offlineLook()
            } catch {
                guard let it = items[id] else { return }
                it.failures += 1
                if it.failures >= tries { set(id, .failed(canRetry: true)); reportBytes(); return }
                set(id, .queued)
                await retryWait(it.failures)
            }
        }
    }
}
