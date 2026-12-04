import Foundation
import Observation

// R351 consents (docs/R351_CODE_NOTES.md): photo and video time and place (OFF until the person says yes), the Terms and age line at sign-in (proof only) and news and offers by email (OFF until
// chosen). The same record mechanism as the AI data consent: the server keeps {version, at, platform, app_version} per account and kind, and the SERVER also drops time and place for an
// account without the photo consent, so an app bug cannot leak a location. Contract, on the same resource as the AI consent, told apart by `kind` (under /users/{userId}/ai-consent):
//   GET    ?kind=all                      -> {photo_meta, terms, marketing: {version, granted, at, platform, withdrawn_at}, terms.min_age, privacy_url}
//   PUT    {kind, version, platform:"ios", app_version, confirmed?}  -> the same | 409 {code:"consent_version", version}
//   DELETE ?kind=photo_meta|marketing     -> the same (withdrawn; the server keeps the proof of the grant)
// The same block comes in `capabilities.consents`. Everything is off until the server says it was given: unknown is OFF.

public enum ConsentKind: String, Sendable, CaseIterable { case photoMeta = "photo_meta", terms, marketing }

public struct ConsentBlock: Equatable, Sendable {
    public var version: Int
    public var granted: Bool
    /// When the person agreed (ISO 8601, from the server); nil when not granted.
    public var at: String?
    public var withdrawnAt: String?
    public init(version: Int = 1, granted: Bool = false, at: String? = nil, withdrawnAt: String? = nil) { self.version = version; self.granted = granted; self.at = at; self.withdrawnAt = withdrawnAt }
}

public struct ConsentsStatus: Equatable, Sendable {
    public var photoMeta = ConsentBlock(), terms = ConsentBlock(), marketing = ConsentBlock()
    public init(photoMeta: ConsentBlock = ConsentBlock(), terms: ConsentBlock = ConsentBlock(), marketing: ConsentBlock = ConsentBlock()) { self.photoMeta = photoMeta; self.terms = terms; self.marketing = marketing }

    private static func block(_ j: AnyJSON?) -> ConsentBlock {
        guard case .object(let o)? = j else { return ConsentBlock() }
        var b = ConsentBlock()
        if case .number(let v)? = o["version"], v.isFinite, v >= 1, v < 100_000 { b.version = Int(v) }
        if case .bool(let g)? = o["granted"] { b.granted = g }
        if b.granted, case .string(let s)? = o["at"], !s.isEmpty { b.at = String(s.prefix(40)) }
        if case .string(let s)? = o["withdrawn_at"], !s.isEmpty { b.withdrawnAt = String(s.prefix(40)) }
        return b
    }

    /// Lenient: anything that is not an object with a `photo_meta` object (an older server answers the AI status here) is "not known".
    public init?(json: AnyJSON?) {
        guard case .object(let o)? = json, case .object? = o["photo_meta"] else { return nil }
        self.init(photoMeta: Self.block(o["photo_meta"]), terms: Self.block(o["terms"]), marketing: Self.block(o["marketing"]))
    }
    public init?(data: Data) {
        guard let json = try? JSONDecoder().decode(AnyJSON.self, from: data) else { return nil }
        self.init(json: json)
    }
}

public enum ConsentsFailure: Error, Equatable, Sendable {
    case network, unauthorized, server, versionChanged, unsupported
    public var message: String {
        switch self {
        case .network: tr("consent.err.network")
        case .unauthorized: tr("err.session_expired")
        case .versionChanged: tr("consent.err.changed")
        case .server, .unsupported: tr("consent.err.server")
        }
    }
}

public enum ConsentsRules {
    /// The version of each wording this build shows. The server refuses (409) another one; raise it together with the server's `consents.WORDING`.
    public static func wording(_ kind: ConsentKind) -> Int { kind == .photoMeta ? 2 : 1 }   // photo_meta 2: the R462 wording (4 Dec 2026)

    public static func result(status: Int, body: Data) throws -> ConsentsStatus {
        let o = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any]
        switch status {
        case 200..<300:
            guard let s = ConsentsStatus(data: body) else { throw ConsentsFailure.unsupported }   // 200 without the block: a server that has not shipped R351 yet
            return s
        case 401: throw ConsentsFailure.unauthorized
        case 409 where o?["code"] as? String == "consent_version": throw ConsentsFailure.versionChanged
        case 403 where (o?["message"] as? String)?.contains("Missing Authentication Token") == true: throw ConsentsFailure.unsupported
        case 404, 405: throw ConsentsFailure.unsupported
        case 403: throw ConsentsFailure.unauthorized
        default: throw ConsentsFailure.server
        }
    }

    public static func giveBody(_ kind: ConsentKind, appVersion: String) -> [String: Any] {
        var b: [String: Any] = ["kind": kind.rawValue, "version": wording(kind), "platform": "ios", "app_version": String(appVersion.prefix(32))]
        if kind == .terms { b["confirmed"] = true }
        return b
    }
}

public protocol ConsentsAPI: Sendable {
    func consents() async throws -> ConsentsStatus
    func give(_ kind: ConsentKind, appVersion: String) async throws -> ConsentsStatus
    func withdraw(_ kind: ConsentKind) async throws -> ConsentsStatus
}

extension APIClient: ConsentsAPI {
    private func call(_ method: String, kind: String, body: Data? = nil) async throws -> ConsentsStatus {
        let http: HTTPURLResponse, data: Data
        do { (data, http) = try await perform(method, ["ai-consent"], query: [URLQueryItem(name: "kind", value: kind)], body: body) }
        catch is CancellationError { throw CancellationError() }
        catch let e as APIError { throw e == .unauthorized ? ConsentsFailure.unauthorized : ConsentsFailure.network }
        catch { throw ConsentsFailure.network }
        return try ConsentsRules.result(status: http.statusCode, body: data)
    }
    public func consents() async throws -> ConsentsStatus { try await call("GET", kind: "all") }
    public func give(_ kind: ConsentKind, appVersion: String) async throws -> ConsentsStatus {
        try await call("PUT", kind: kind.rawValue, body: try JSONSerialization.data(withJSONObject: ConsentsRules.giveBody(kind, appVersion: appVersion)))
    }
    public func withdraw(_ kind: ConsentKind) async throws -> ConsentsStatus { try await call("DELETE", kind: kind.rawValue) }
}

/// What the phone remembers (nothing secret): that the first-upload question was answered ("Not now" too), per account, and the sign-in line that waits to be recorded.
public struct ConsentsLocalStore: Sendable {
    nonisolated(unsafe) private let defaults: UserDefaults
    public static let askedKey = "photoMeta.asked.v1", pendingKey = "terms.pending.v1"
    public init(defaults: UserDefaults = .standard) { self.defaults = defaults }
    public func asked(user: String?) -> Bool { guard let user else { return false }; return ((defaults.stringArray(forKey: Self.askedKey)) ?? []).contains(user) }
    public func markAsked(user: String?) { guard let user else { return }; var a = defaults.stringArray(forKey: Self.askedKey) ?? []; if !a.contains(user) { a.append(user) }; defaults.set(a, forKey: Self.askedKey) }
    public var termsPending: Bool { get { defaults.bool(forKey: Self.pendingKey) } nonmutating set { defaults.set(newValue, forKey: Self.pendingKey) } }
}

/// The state behind the first-upload sheet and the two Settings switches. UI-free, tested with a fake API.
@MainActor @Observable public final class ConsentsModel {
    public enum Phase: Equatable { case idle, working, failed(String) }

    public private(set) var status: ConsentsStatus?
    public private(set) var phase: Phase = .idle
    @ObservationIgnored private var api: (any ConsentsAPI)?
    @ObservationIgnored private let local: ConsentsLocalStore
    @ObservationIgnored private let defaults: UserDefaults
    @ObservationIgnored private let appVersion: String
    @ObservationIgnored public var userID: String?

    public init(api: (any ConsentsAPI)? = nil, appVersion: String, userID: String? = nil, defaults: UserDefaults = .standard) {
        self.api = api; self.appVersion = appVersion; self.userID = userID; self.defaults = defaults; self.local = ConsentsLocalStore(defaults: defaults)
    }
    public func attach(api: (any ConsentsAPI)?) { self.api = api }

    /// Unknown is OFF. The phone's mirror (`PhotoMetaSettings`) follows the server so the upload code can read it synchronously.
    public var photoMeta: Bool { status?.photoMeta.granted ?? false }
    public var marketing: Bool { status?.marketing.granted ?? false }
    public var photoMetaLine: String {
        guard photoMeta else { return tr("settings.photo_meta.off") }
        return AIConsentCopy.agreedLine(status?.photoMeta.at).map { tr("settings.photo_meta.on_since", $0) } ?? tr("settings.photo_meta.on")
    }
    public var marketingLine: String { marketing ? tr("settings.marketing.on") : tr("settings.marketing.off") }

    private func adopt(_ s: ConsentsStatus) { status = s; PhotoMetaSettings.setGranted(s.photoMeta.granted, defaults) }
    /// From `capabilities.consents` (only when nothing newer is known).
    public func adoptIfUnknown(_ s: ConsentsStatus?) { guard status == nil, let s else { return }; adopt(s) }
    public func refresh() async { guard let api else { return }; if let s = try? await api.consents() { adopt(s) } }
    public func ensureKnown() async { if status == nil { await refresh() } }

    private func set(_ kind: ConsentKind, on: Bool) async -> Bool {
        guard phase != .working else { return false }
        guard let api else { phase = .failed(ConsentsFailure.server.message); return false }
        phase = .working
        do {
            adopt(on ? try await api.give(kind, appVersion: appVersion) : try await api.withdraw(kind))
            if kind == .photoMeta { local.markAsked(user: userID) }
            phase = .idle; return true
        } catch let e as ConsentsFailure { phase = .failed(e.message); return false }
        catch { phase = .failed(ConsentsFailure.network.message); return false }
    }
    public func setPhotoMeta(_ on: Bool) async -> Bool { await set(.photoMeta, on: on) }
    public func setMarketing(_ on: Bool) async -> Bool { await set(.marketing, on: on) }
    public func clearFailure() { if case .failed = phase { phase = .idle } }

    /// True when the first-upload question must be shown now: not allowed, never answered, never withdrawn. Asked once; after any answer the person changes it in Settings.
    public func needsFirstAsk() async -> Bool {
        await ensureKnown()
        if photoMeta { return false }
        return !local.asked(user: userID) && status?.photoMeta.withdrawnAt == nil
    }
    /// "Not now": remembered on the phone, nothing is stored on the server.
    public func declineFirstAsk() { local.markAsked(user: userID) }

    // MARK: the sign-in line (light clickwrap: continuing IS the acceptance; no gate, no popup)
    /// Called when the person taps a sign-in button under the line "By continuing you confirm you are 18 or older and accept the Terms and Privacy Policy".
    public func termsLineShown() { local.termsPending = true }
    /// Called when signed in: records the acceptance (once) only for a person who passed the line. An existing session is never interrupted.
    public func flushTerms() async {
        guard local.termsPending, let api else { return }
        do { _ = try await api.give(.terms, appVersion: appVersion); local.termsPending = false }
        catch ConsentsFailure.versionChanged { local.termsPending = false }
        catch ConsentsFailure.unsupported { local.termsPending = false }
        catch {}   // a network failure stays pending for the next start
    }

    /// Sign out or account deletion: nothing about the account stays in memory (the phone's mirror is wiped with the preferences).
    public func reset() { status = nil; phase = .idle; PhotoMetaSettings.setGranted(false, defaults) }
}
