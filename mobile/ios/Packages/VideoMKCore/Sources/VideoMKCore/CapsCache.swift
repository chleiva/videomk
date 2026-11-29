import Foundation

/// R207: the last capabilities answer the server gave, kept on this phone (one file per account and language). Create opens with what the server said last time
/// instead of the bare "16:9 and 1080p" fallback, so a slow or failed request never turns Shorts, Instagram or the looks into "coming soon". Only the raw answer is
/// stored (no token, no prompt); a different account or language never reads it.
public struct CapsCache: Sendable {
    public let directory: URL
    public init(directory: URL = CapsCache.defaultDirectory) { self.directory = directory }

    public static var defaultDirectory: URL { FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0].appendingPathComponent("VideoMKCreateCaps", isDirectory: true) }

    private struct Entry: Codable { var userID: String; var locale: String; var savedAt: Date; var body: Data }

    private func file(_ userID: String, _ locale: String) -> URL {
        let safe = (userID + "-" + locale).map { $0.isLetter || $0.isNumber || $0 == "-" ? $0 : "_" }
        return directory.appendingPathComponent(String(safe) + ".json")
    }

    /// Keeps `body` when it still decodes as capabilities with at least one aspect (a broken answer never replaces a good one).
    @discardableResult public func save(_ body: Data, userID: String, locale: String, now: Date = Date()) -> Bool {
        guard let caps = try? JSONDecoder().decode(CreateCapabilities.self, from: body), !caps.aspects.isEmpty,
              let data = try? JSONEncoder().encode(Entry(userID: userID, locale: locale, savedAt: now, body: body)) else { return false }
        do { try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true); try data.write(to: file(userID, locale), options: .atomic); return true } catch { return false }
    }

    public func load(userID: String, locale: String) -> CreateCapabilities? {
        guard let data = try? Data(contentsOf: file(userID, locale)), let e = try? JSONDecoder().decode(Entry.self, from: data), e.userID == userID, e.locale == locale,
              let caps = try? JSONDecoder().decode(CreateCapabilities.self, from: e.body), !caps.aspects.isEmpty else { return nil }
        return caps
    }

    public func clear() { try? FileManager.default.removeItem(at: directory) }
}
