import Foundation
import Observation

// "Share link" (R349, docs/SHARE_LINK_R349.md): the person makes a link that lets ANYONE with it watch the video in a browser (no download), sees it, copies or shares it, and can turn it
// off at any time. The share service is its own small API (AppConfig.shareBase; empty = no link is offered): POST/GET/DELETE users/{id}/videos/{id}/share. The server refuses to create a
// link unless the body says the warning was shown (`notice`), so a client that skips the warning cannot make a public link.
// The twin of the web sheet (lib/shareSheet.ts) and Android's ShareLinkFlow.

public enum ShareLinkNotice {
    /// The version of the warning this build shows ("Anyone with this link can watch this video. They can't download it. You can turn the link off at any time."). Sent with every create.
    public static let version = "v1"
}

public struct ShareLinkInfo: Equatable, Sendable {
    public let url: URL
    public let createdAt: Date?
    public init(url: URL, createdAt: Date? = nil) { self.url = url; self.createdAt = createdAt }
}

public enum ShareLinkError: Error, Equatable, Sendable { case network, unauthorized, notReady, notice, server, unavailable }

public protocol ShareLinkAPI: Sendable {
    /// The live link of this video, or nil when there is none.
    func state(videoID: String) async throws -> ShareLinkInfo?
    /// Makes the link (only after the warning was shown). `replace`: turn the old link off first.
    func create(videoID: String, replace: Bool) async throws -> ShareLinkInfo
    /// Turns the link off. Safe to repeat.
    func revoke(videoID: String) async throws
}

public enum ShareLinkRules {
    /// A share address is only ever https with a 22 character token (never anything else a server might say).
    public static func isShareURL(_ s: String) -> Bool {
        guard let u = URL(string: s), u.scheme == "https", let host = u.host, !host.isEmpty, u.query == nil, u.fragment == nil, u.user == nil else { return false }
        let parts = u.path.split(separator: "/", omittingEmptySubsequences: true)
        guard parts.count == 1, u.path.hasPrefix("/"), !u.path.dropFirst().contains("/") else { return false }
        let token = parts[0]
        return token.count == 22 && token.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "_" || $0 == "-") }
    }

    /// The server's answer to GET/POST: the live link, nil for "no link", or a typed failure.
    public static func parse(status: Int, body: Data) throws -> ShareLinkInfo? {
        let j = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any]
        switch status {
        case 200:
            if j?["shared"] as? Bool == false { return nil }
            guard j?["shared"] as? Bool == true, let s = j?["url"] as? String, isShareURL(s), let url = URL(string: s) else { throw ShareLinkError.server }
            let created = (j?["created_at"] as? Double).map { Date(timeIntervalSince1970: $0) }
            return ShareLinkInfo(url: url, createdAt: created)
        case 400 where j?["code"] as? String == "notice_required": throw ShareLinkError.notice
        case 401, 403: throw ShareLinkError.unauthorized
        case 409: throw ShareLinkError.notReady
        default: throw ShareLinkError.server
        }
    }

    /// The body of a create: the warning's version, and `replace` only when asked.
    public static func createBody(replace: Bool) -> [String: Any] {
        var b: [String: Any] = ["notice": ShareLinkNotice.version]
        if replace { b["replace"] = true }
        return b
    }
}

/// The live client: the same sign-in and headers as every other call, pointed at the share service.
public struct ShareLinkClient: ShareLinkAPI {
    private let api: APIClient
    public init?(api: APIClient?, base: URL?) {
        guard let api, let base, base.scheme == "https" else { return nil }
        self.api = api.withBase(base)
    }
    public func state(videoID: String) async throws -> ShareLinkInfo? {
        let (d, h) = try await api.perform("GET", ["videos", videoID, "share"])
        return try ShareLinkRules.parse(status: h.statusCode, body: d)
    }
    public func create(videoID: String, replace: Bool) async throws -> ShareLinkInfo {
        let body = try JSONSerialization.data(withJSONObject: ShareLinkRules.createBody(replace: replace))
        let (d, h) = try await api.perform("POST", ["videos", videoID, "share"], body: body)
        guard let info = try ShareLinkRules.parse(status: h.statusCode, body: d) else { throw ShareLinkError.server }
        return info
    }
    public func revoke(videoID: String) async throws {
        let (d, h) = try await api.perform("DELETE", ["videos", videoID, "share"])
        guard h.statusCode == 200, ((try? JSONSerialization.jsonObject(with: d)) as? [String: Any])?["shared"] as? Bool == false else {
            if h.statusCode == 401 || h.statusCode == 403 { throw ShareLinkError.unauthorized }
            throw ShareLinkError.server
        }
    }
}

public enum ShareChoice: String, CaseIterable, Sendable { case link, file, download }

public enum ShareLinkChoices {
    /// The choices in order: the link first (the default, recommended) where the service exists; the file; Download for the owner only.
    public static func available(linkAvailable: Bool, owner: Bool) -> [ShareChoice] {
        (linkAvailable ? [.link] : []) + [.file] + (owner ? [.download] : [])
    }
}

/// The sheet's link logic (UI-free, tested with a fake API). The warning is shown in EVERY stage (the view puts it above everything), so it is always on screen before a link is made.
@MainActor @Observable public final class ShareLinkModel {
    public enum Failure: Equatable, Sendable { case load, create, turnOff, notReady }
    public indirect enum Stage: Equatable, Sendable {
        case loading
        case off(wasOn: Bool)               // wasOn: the person turned a link off in this sheet ("Create new link" instead of "Create link")
        case creating
        case on(URL)
        case confirmOff(URL)
        case turningOff(URL)
        case failed(Failure, back: Stage)
    }

    public let videoID: String
    public private(set) var stage: Stage = .loading
    private let api: (any ShareLinkAPI)?

    public init(videoID: String, api: (any ShareLinkAPI)?) { self.videoID = videoID; self.api = api }

    /// The link shown (also while asking or turning off), nil otherwise.
    public var url: URL? {
        switch stage {
        case .on(let u), .confirmOff(let u), .turningOff(let u): return u
        case .failed(_, let back): if case .on(let u) = back { return u } else { return nil }
        default: return nil
        }
    }
    public var isOn: Bool { url != nil }
    public var isBusy: Bool { stage == .creating || { if case .turningOff = stage { return true } else { return false } }() }

    /// Read on EVERY open of the sheet: the link's state is never assumed.
    public func load() async {
        guard let api else { stage = .failed(.load, back: .off(wasOn: false)); return }
        stage = .loading
        do { stage = try await api.state(videoID: videoID).map { .on($0.url) } ?? .off(wasOn: false) }
        catch { stage = .failed(.load, back: .off(wasOn: false)) }
    }

    /// Tap on Create link (only from off). The call carries the warning's version.
    public func create() async {
        guard case .off = stage, let api else { return }
        stage = .creating
        do { stage = .on(try await api.create(videoID: videoID, replace: false).url) }
        catch ShareLinkError.notReady { stage = .failed(.notReady, back: .off(wasOn: false)) }
        catch { stage = .failed(.create, back: .off(wasOn: false)) }
    }

    /// "Turn off link" asks once; nothing is revoked until `confirmTurnOff`.
    public func askTurnOff() { if case .on(let u) = stage { stage = .confirmOff(u) } }
    public func keepOn() { if case .confirmOff(let u) = stage { stage = .on(u) } }
    public func confirmTurnOff() async {
        guard case .confirmOff(let u) = stage, let api else { return }
        stage = .turningOff(u)
        do { try await api.revoke(videoID: videoID); stage = .off(wasOn: true) }
        catch { stage = .failed(.turnOff, back: .on(u)) }   // never pretend it worked: the link stays shown as ON
    }
    /// Try again / dismiss: back to where the person was (a failed load reloads).
    public func retry() async {
        guard case .failed(let f, let back) = stage else { return }
        if f == .load { await load() } else { stage = back }
    }
}
