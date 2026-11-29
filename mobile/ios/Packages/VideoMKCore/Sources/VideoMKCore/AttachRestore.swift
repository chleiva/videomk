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
    public init(library: [LibraryPhoto] = [], libraryChoices: [String: LibraryChoice] = [:], clips: [ClipEntry] = [], photos: [RestoredPhoto] = []) {
        self.library = library; self.libraryChoices = libraryChoices; self.clips = clips; self.photos = photos
    }
    public var isEmpty: Bool { library.isEmpty && clips.isEmpty && photos.isEmpty }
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

    public struct Library: Sendable, Equatable { public var items: [LibraryPhoto]; public var gone: Int }

    /// The snapshot's library items that still exist, in their order; the item the server sends back replaces the old copy (fresh thumbnail link).
    public static func library(_ items: [LibraryPhoto], lookup: @Sendable (String) async -> RestoreCheck<LibraryPhoto>) async -> Library {
        var gone = 0, kept: [LibraryPhoto] = [], seen = Set<String>()
        for item in items where seen.insert(item.id).inserted {
            switch await lookup(item.id) {
            case .found(let fresh): kept.append(fresh.id == item.id ? fresh : item)
            case .unknown: kept.append(item)
            case .gone: gone += 1
            }
        }
        return Library(items: kept, gone: gone)
    }

    public struct Clips: Sendable, Equatable { public var entries: [ClipEntry]; public var gone: Int }

    /// The clips that are still ready on the server, at most `room` of them (the video's room); the rest are counted as left out.
    public static func clips(_ previous: [ClipEntry], room: Int, status: @Sendable (String) async -> RestoreCheck<ClipInfo>) async -> Clips {
        var gone = 0, kept: [ClipEntry] = [], seen = Set<String>()
        for e in previous {
            guard let sid = e.serverID, seen.insert(sid).inserted else { continue }
            if kept.count >= room { gone += 1; continue }
            switch await status(sid) {
            case .found(let info): if info.status == "ready" { var c = e; c.phase = .ready; c.info = info; kept.append(c) } else { gone += 1 }
            case .unknown: var c = e; c.phase = .ready; kept.append(c)
            case .gone: gone += 1
            }
        }
        return Clips(entries: kept, gone: gone)
    }
}
