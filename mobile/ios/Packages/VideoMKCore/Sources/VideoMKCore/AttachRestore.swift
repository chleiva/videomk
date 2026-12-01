import Foundation

// "Edit and send again" brings back what the request was made with, not only its words (R194 client; the gap R191 left): the VideoMK library items and the ready clips of
// the refused or failed request. Each is asked about once; one that is gone (deleted, expired) is left out and the person is told in one line. A question that cannot be
// answered (no connection) keeps the item: Create asks the server again anyway. Pure and injectable (AttachRestoreTests).

/// A photo from the phone that was still in memory (a request that failed before the server took it).
public struct RestoredPhoto: Sendable, Equatable {
    public var data: Data
    public var meta: PhotoMeta?
    public init(data: Data, meta: PhotoMeta? = nil) { self.data = data; self.meta = meta }
}

public struct RestoreSnapshot: Sendable, Equatable {
    public var library: [LibraryPhoto]
    public var libraryChoices: [String: LibraryChoice]
    /// The ready clips of the request (their server ids); the phone files are not needed any more.
    public var clips: [ClipEntry]
    public var photos: [RestoredPhoto]
    /// R287: the request as it was SAVED on the phone: its options (the Auto length included) and its dictation ids, and the id of that saved request. A card that failed before the server took the request
    /// brings all of it back, also after the app was killed or updated (memory is empty then). `pendingID` is the saved request Create keeps asking to replace: it is deleted only when the new request is
    /// safely saved (`AppModel.submit(replacing:)`), never at the tap.
    public var options: CreateOptions?
    public var dictationIDs: [String]
    public var pendingID: String?
    /// R315: the whole phone videos the saved request was still waiting for (ids in the whole-video queue): they are the draft's again.
    public var whole: [String] = []
    public init(library: [LibraryPhoto] = [], libraryChoices: [String: LibraryChoice] = [:], clips: [ClipEntry] = [], photos: [RestoredPhoto] = [], options: CreateOptions? = nil, dictationIDs: [String] = [], pendingID: String? = nil) {
        self.library = library; self.libraryChoices = libraryChoices; self.clips = clips; self.photos = photos; self.options = options; self.dictationIDs = dictationIDs; self.pendingID = pendingID
    }
    public var isEmpty: Bool { library.isEmpty && clips.isEmpty && photos.isEmpty && options == nil && dictationIDs.isEmpty && whole.isEmpty }
}

/// R287: how long "Edit and send again" may take. A request has up to 500 items and each is asked about on its own: the time grows with the number (never a fixed minute that drops the end of a big
/// selection), and an ask that hangs is given up on alone (the item is kept: Create asks the server again anyway). The Android twin is `RestoreLimits`.
public enum RestoreLimits {
    /// One question to the server: after this the item is kept as "could not be checked".
    public static let perAskSeconds = 15.0
    /// How many items are asked about at the same time.
    public static let parallel = 8
    /// All questions together: 60 s, or 30 s plus a quarter second per item (500 items: 155 s).
    public static func overallSeconds(count: Int) -> Double { max(60, 30 + Double(max(0, count)) * 0.25) }
}

/// R287: what "Edit and send again" brings back for a request that failed before the server took it, built from the request SAVED on the phone (`QueuedCreate`, the authority: it holds everything, also after
/// the app was killed or updated) and, where this app session still remembers more about an item (its picture, a clip's details), from `memory`. Pure.
public enum SavedRequest {
    public static func snapshot(job: QueuedCreate, photos: [RestoredPhoto], memory: RestoreSnapshot?) -> RestoreSnapshot {
        let remembered = Dictionary((memory?.library ?? []).map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        var choices = memory?.libraryChoices ?? [:]
        for (k, v) in job.choices { choices[k] = v }
        // the saved ids in their order, then what only this session knows; an item the session knows keeps its details, any other is a stand-in that the check replaces with the server's own copy
        // (a video is known by its start/sound choice)
        var ids: [String] = [], seen = Set<String>()
        for id in job.library + (memory?.library ?? []).map(\.id) where seen.insert(id).inserted { ids.append(id) }
        let library = ids.map { id in remembered[id] ?? LibraryPhoto(id: id, kind: choices[id] != nil ? "video" : "photo") }
        let known = Dictionary((memory?.clips ?? []).compactMap { c in c.serverID.map { ($0, c) } }, uniquingKeysWith: { a, _ in a })
        var clipIDs: [String] = [], seenClips = Set<String>()
        for sid in job.clips + (memory?.clips ?? []).compactMap(\.serverID) where seenClips.insert(sid).inserted { clipIDs.append(sid) }
        let clips = clipIDs.map { sid in known[sid] ?? ClipEntry(id: sid, phase: .ready, serverID: sid) }
        var s = RestoreSnapshot(library: library, libraryChoices: choices.filter { seen.contains($0.key) }, clips: clips, photos: photos, options: job.options, dictationIDs: job.dictation, pendingID: job.id)
        s.whole = (job.waits ?? []).map(\.id)
        return s
    }

    /// The same for a card whose saved request cannot be read (it was not saved yet): only what this session remembers, and the options the card shows.
    public static func fromMemory(id: String, memory: RestoreSnapshot?, options: CreateOptions, photos: [RestoredPhoto]) -> RestoreSnapshot {
        var s = memory ?? RestoreSnapshot()
        s.photos = photos; s.options = options; s.pendingID = id
        return s
    }
}

/// What asking about one item came back with.
public enum RestoreCheck<T: Sendable>: Sendable {
    case found(T), gone, unknown
}

public enum AttachRestore {
    /// Runs one question to the server and sorts the answer: found, gone (the server says there is no such item or it is not usable) or unknown (anything else: keep it).
    public static func ask<T: Sendable>(_ block: @Sendable () async throws -> T?) async -> RestoreCheck<T> {
        do { if let v = try await block() { return .found(v) } else { return .gone } }
        catch { return isGone(error) ? .gone : .unknown }
    }

    public static func isGone(_ error: Error) -> Bool {
        if let e = error as? LibraryAPIError { if case .notFound = e { return true }; if case .clipNotReady = e { return true } }
        if let r = error as? ClipRefusal { return r.http == 404 || r.http == 410 }
        return false
    }

    public struct Library: Sendable, Equatable { public var items: [LibraryPhoto]; public var gone: Int; public var unchecked: Int }

    /// Runs `body`, or gives up after `seconds` (nil). The body is cancelled when the time is up.
    static func within<T: Sendable>(_ seconds: Double, _ body: @escaping @Sendable () async -> T) async -> T? {
        await withTaskGroup(of: T?.self) { group in
            group.addTask { await body() }
            group.addTask { try? await Task.sleep(for: .seconds(seconds)); return nil }
            let first = await group.next() ?? nil
            group.cancelAll()
            return Task.isCancelled ? nil : first      // a body cut short by cancellation answers nothing true
        }
    }

    /// The snapshot's library items that still exist, in their order; the item the server sends back replaces the old copy (fresh thumbnail link).
    /// R287: asked `RestoreLimits.parallel` at a time; each ask has its own limit and all together the limit that grows with the count; an item whose ask is not answered in time is KEPT, never dropped:
    /// losing part of a selection of hundreds without a word is the failure this guards against.
    public static func library(_ items: [LibraryPhoto], overallSeconds: Double? = nil, perAskSeconds: Double = RestoreLimits.perAskSeconds, parallel: Int = RestoreLimits.parallel,
                               lookup: @escaping @Sendable (String) async -> RestoreCheck<LibraryPhoto>) async -> Library {
        var unique: [LibraryPhoto] = [], seen = Set<String>()
        for item in items where seen.insert(item.id).inserted { unique.append(item) }
        let distinct = unique
        let ids = distinct.map(\.id)
        let total = overallSeconds ?? RestoreLimits.overallSeconds(count: distinct.count)
        let answers = Answers<LibraryPhoto>(count: distinct.count)
        _ = await within(total) {
            await withTaskGroup(of: Void.self) { group in
                var next = 0
                while next < min(max(1, parallel), ids.count) { let i = next; next += 1; let id = ids[i]
                    group.addTask { guard !Task.isCancelled else { return }; let c = await within(perAskSeconds) { await lookup(id) } ?? .unknown; if !Task.isCancelled { answers.set(i, c) } } }
                while await group.next() != nil {
                    guard next < ids.count else { continue }
                    let i = next; next += 1; let id = ids[i]
                    group.addTask { guard !Task.isCancelled else { return }; let c = await within(perAskSeconds) { await lookup(id) } ?? .unknown; if !Task.isCancelled { answers.set(i, c) } }
                }
            }
            return true
        }
        var gone = 0, unchecked = 0, kept: [LibraryPhoto] = []
        let got = answers.all()
        for (i, item) in distinct.enumerated() {
            switch got[i] {
            case .found(let fresh)?: kept.append(fresh.id == item.id ? fresh : item)
            case .gone?: gone += 1
            case .unknown?: kept.append(item)
            case nil: kept.append(item); unchecked += 1      // the overall limit came first: kept as it was
            }
        }
        return Library(items: kept, gone: gone, unchecked: unchecked)
    }

    private final class Answers<T: Sendable>: @unchecked Sendable {
        private let lock = NSLock(); private var list: [RestoreCheck<T>?]
        init(count: Int) { list = Array(repeating: nil, count: count) }
        func set(_ i: Int, _ c: RestoreCheck<T>) { lock.withLock { if list.indices.contains(i) { list[i] = c } } }
        func all() -> [RestoreCheck<T>?] { lock.withLock { list } }
    }

    public struct Clips: Sendable, Equatable { public var entries: [ClipEntry]; public var gone: Int }

    /// The clips that are still ready on the server, at most `room` of them (the video's room); the rest are counted as left out.
    public static func clips(_ previous: [ClipEntry], room: Int, perAskSeconds: Double = RestoreLimits.perAskSeconds, status: @escaping @Sendable (String) async -> RestoreCheck<ClipInfo>) async -> Clips {
        var gone = 0, kept: [ClipEntry] = [], seen = Set<String>()
        for e in previous {
            guard let sid = e.serverID, seen.insert(sid).inserted else { continue }
            if kept.count >= room { gone += 1; continue }
            switch await within(perAskSeconds, { await status(sid) }) ?? .unknown {
            case .found(let info): if info.status == "ready" { var c = e; c.phase = .ready; c.info = info; kept.append(c) } else { gone += 1 }
            case .unknown: var c = e; c.phase = .ready; kept.append(c)
            case .gone: gone += 1
            }
        }
        return Clips(entries: kept, gone: gone)
    }
}
