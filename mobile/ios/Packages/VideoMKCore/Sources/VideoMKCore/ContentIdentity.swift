import Foundation
import CryptoKit

// R357: the Create tray never holds the same file twice. A picker hands over a private copy with a new name each time, so neither the URI nor the file name says it is the same recording: the file's
// CONTENT does. The identity is the size plus a hash of the first and the last chunk (cheap even for a 4 GB video; two different recordings of the same size differ in their first or last
// 64 KiB). Pure: `of(size:read:)` takes a reader, so tests need no file.

public enum ContentIdentity {
    public static let chunk = 64 * 1024

    /// `read(offset, length)` returns up to `length` bytes. Nil for an empty or unreadable file (nothing is ever treated as a duplicate on a guess).
    public static func of(size: Int, read: (Int, Int) throws -> Data) -> String? {
        guard size > 0 else { return nil }
        var hasher = SHA256()
        hasher.update(data: Data("ci1|\(size)|".utf8))
        do {
            let head = min(size, chunk)
            let a = try read(0, head)
            guard a.count == head else { return nil }
            hasher.update(data: a)
            if size > chunk {
                let tail = min(chunk, size - chunk)
                let b = try read(size - tail, tail)
                guard b.count == tail else { return nil }
                hasher.update(data: b)
            }
        } catch { return nil }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    public static func of(file: URL) -> String? {
        guard let size = (try? FileManager.default.attributesOfItem(atPath: file.path)[.size] as? NSNumber)?.intValue, size > 0,
              let h = try? FileHandle(forReadingFrom: file) else { return nil }
        defer { try? h.close() }
        return of(size: size) { off, len in try h.seek(toOffset: UInt64(off)); return try h.read(upToCount: len) ?? Data() }
    }
}

/// What the tray remembers: which identity each item has, and how many repeats were skipped (for the small note "N duplicates skipped").
public struct TrayIdentities: Sendable, Equatable {
    public private(set) var byItem: [String: String] = [:]
    public private(set) var skipped = 0
    public init() {}

    /// True when another item of the tray already has this identity (a nil identity is never a repeat).
    public func isRepeat(_ key: String?, except id: String? = nil, also: Set<String> = []) -> Bool {
        guard let key else { return false }
        return also.contains(key) || byItem.contains { $0.key != id && $0.value == key }
    }
    public mutating func remember(_ id: String, _ key: String?) { if let key { byItem[id] = key } }
    public mutating func forget(_ id: String) { byItem[id] = nil }
    public mutating func skipOne() { skipped += 1 }
    public mutating func reset() { byItem = [:]; skipped = 0 }
    public var values: Set<String> { Set(byItem.values) }

    /// "1 duplicate skipped" / "3 duplicates skipped"; nil when nothing was skipped.
    public static func note(_ n: Int) -> String? { n > 0 ? tr("attach.duplicates_skipped", n) : nil }
}
