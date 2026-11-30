import Foundation
import Observation

// AI data consent (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; App Review 5.1.2(i)). Before anything of the person's goes to an outside AI provider the app says what is sent,
// to whom and why, and asks. Contract (all under /users/{userId}, same token and headers as every call):
//   GET    ai-consent                       -> 200 {required, version, consented, consent: {version, at, platform, app_version} | null, providers: [{id, name, what}], privacy_url}
//   PUT    ai-consent {version, platform:"ios", app_version} -> 200 the same status | 409 {code:"ai_consent_version", version}
//   DELETE ai-consent                       -> 200 the same status (withdrawn)
// The same block comes in `capabilities.ai_consent`, so no extra call is needed at start. With `required` on, generate / retry / resume, Better dictation and the video analysis answer
// 403 {code:"ai_consent_required"} until the account agreed to the current `version`. The provider list lives on the server; `AIConsentCopy.fallbackProviders` is the bundled copy.

public struct AIProvider: Equatable, Sendable {
    public let id: String
    public let name: String
    public let what: String
    public init(id: String, name: String, what: String) { self.id = id; self.name = name; self.what = what }
}

public struct AIConsentStatus: Equatable, Sendable {
    public var required: Bool
    public var version: Int
    public var consented: Bool
    /// When the person agreed (ISO 8601, from the server), nil when not.
    public var consentedAt: String?
    public var providers: [AIProvider]
    public var privacyURL: String?

    public init(required: Bool = false, version: Int = 1, consented: Bool = false, consentedAt: String? = nil, providers: [AIProvider] = [], privacyURL: String? = nil) {
        self.required = required; self.version = max(1, version); self.consented = consented; self.consentedAt = consentedAt; self.providers = providers; self.privacyURL = privacyURL
    }

    /// Lenient: anything that is not an object with a version and a `consented` flag is "not known" (the app then asks the server, or uses the bundled copy).
    public init?(json: AnyJSON?) {
        guard case .object(let o)? = json, case .number(let v)? = o["version"], v.isFinite, v >= 1, v < 100_000, case .bool(let consented)? = o["consented"] else { return nil }
        var required = false
        if case .bool(let r)? = o["required"] { required = r }
        var at: String?
        if consented, case .object(let c)? = o["consent"], case .string(let s)? = c["at"], !s.isEmpty { at = String(s.prefix(40)) }
        var list: [AIProvider] = []
        if case .array(let items)? = o["providers"] {
            for item in items.prefix(12) {
                guard case .object(let p) = item, case .string(let id)? = p["id"], case .string(let name)? = p["name"], case .string(let what)? = p["what"], !name.isEmpty, !what.isEmpty else { continue }
                list.append(AIProvider(id: id, name: name, what: what))
            }
        }
        var url: String?
        if case .string(let u)? = o["privacy_url"], u.hasPrefix("https://") { url = u }
        self.init(required: required, version: Int(v), consented: consented, consentedAt: at, providers: list, privacyURL: url)
    }

    public init?(data: Data) {
        guard let json = try? JSONDecoder().decode(AnyJSON.self, from: data) else { return nil }
        self.init(json: json)
    }

    /// What the sheet lists: the server's providers, or the bundled copy while the server has not said.
    public var shownProviders: [AIProvider] { providers.isEmpty ? AIConsentCopy.fallbackProviders : providers }
}

public enum AIConsentCopy {
    /// The bundled copy of the provider list (what the server's list says today); used only until the server's own list is known.
    public static var fallbackProviders: [AIProvider] { [
        AIProvider(id: "aws", name: "Amazon Web Services", what: tr("consent.p.aws")),
        AIProvider(id: "openai", name: "OpenAI", what: tr("consent.p.openai")),
        AIProvider(id: "tavily", name: "Tavily", what: tr("consent.p.tavily")),
    ] }

    /// "Agreed on 30 November 2026", or nil when the date is unknown.
    public static func agreedLine(_ iso: String?, locale: Locale = Localization.shared.locale, timeZone: TimeZone = .current) -> String? {
        guard let iso, let date = ISO8601DateFormatter().date(from: iso) else { return nil }
        let f = DateFormatter()
        f.locale = locale; f.timeZone = timeZone; f.dateStyle = .long; f.timeStyle = .none
        return tr("consent.settings.agreed_on", f.string(from: date))
    }
}

public enum AIConsentFailure: Error, Equatable, Sendable {
    case network, unauthorized, server
    /// The text the person agreed to is not the current one (409 `ai_consent_version`): the sheet shows again with the current text.
    case versionChanged
    /// An older server without the route: the app asks anyway and keeps the answer on the phone.
    case unsupported

    public var message: String {
        switch self {
        case .network: tr("consent.err.network")
        case .unauthorized: tr("err.session_expired")
        case .versionChanged: tr("consent.err.changed")
        case .server, .unsupported: tr("consent.err.server")
        }
    }
}

public enum AIConsentRules {
    /// What the server answered to GET / PUT / DELETE ai-consent (pure).
    public static func result(status: Int, body: Data) throws -> AIConsentStatus {
        let o = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any]
        switch status {
        case 200..<300:
            guard let s = AIConsentStatus(data: body) else { throw AIConsentFailure.server }
            return s
        case 401: throw AIConsentFailure.unauthorized
        case 409 where o?["code"] as? String == "ai_consent_version": throw AIConsentFailure.versionChanged
        // a bare 403 / 404 / 405 is API Gateway saying the server has no such route ("Missing Authentication Token")
        case 403 where (o?["message"] as? String)?.contains("Missing Authentication Token") == true: throw AIConsentFailure.unsupported
        case 404, 405: throw AIConsentFailure.unsupported
        case 403: throw AIConsentFailure.unauthorized
        default: throw AIConsentFailure.server
        }
    }

    /// The body of PUT: the version the sheet showed, the platform and the app version.
    public static func giveBody(version: Int, appVersion: String) -> [String: Any] { ["version": version, "platform": "ios", "app_version": String(appVersion.prefix(32))] }

    /// True when a refusal of a request is the consent one (403 with this code).
    public static func isRefusal(status: Int, body: Data?) -> Bool {
        guard status == 403, let body, let o = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any] else { return false }
        return o["code"] as? String == "ai_consent_required"
    }
}

public protocol AIConsentAPI: Sendable {
    func consentStatus() async throws -> AIConsentStatus
    func giveConsent(version: Int, appVersion: String) async throws -> AIConsentStatus
    func withdrawConsent() async throws -> AIConsentStatus
}

extension APIClient: AIConsentAPI {
    private func consentCall(_ method: String, body: Data? = nil) async throws -> AIConsentStatus {
        let http: HTTPURLResponse, data: Data
        do { (data, http) = try await perform(method, ["ai-consent"], body: body) }
        catch is CancellationError { throw CancellationError() }
        catch let e as APIError { throw e == .unauthorized ? AIConsentFailure.unauthorized : AIConsentFailure.network }
        catch { throw AIConsentFailure.network }
        return try AIConsentRules.result(status: http.statusCode, body: data)
    }
    public func consentStatus() async throws -> AIConsentStatus { try await consentCall("GET") }
    public func giveConsent(version: Int, appVersion: String) async throws -> AIConsentStatus {
        try await consentCall("PUT", body: try JSONSerialization.data(withJSONObject: AIConsentRules.giveBody(version: version, appVersion: appVersion)))
    }
    public func withdrawConsent() async throws -> AIConsentStatus { try await consentCall("DELETE") }
}

/// The agreement of a person on a server that has no consent route yet: kept on the phone, per account and version, so the sheet still shows only once.
public struct AIConsentLocalStore: Sendable {
    nonisolated(unsafe) private let defaults: UserDefaults
    public static let key = "vmk.aiconsent.local"
    public init(defaults: UserDefaults = .standard) { self.defaults = defaults }
    private func read() -> [String: Int] { (defaults.dictionary(forKey: Self.key) as? [String: Int]) ?? [:] }
    public func agreed(user: String?, version: Int) -> Bool { user.map { (read()[$0] ?? 0) >= version } ?? false }
    public func record(user: String?, version: Int) { guard let user else { return }; var d = read(); d[user] = version; defaults.set(d, forKey: Self.key) }
    public func forget(user: String?) { guard let user else { return }; var d = read(); d[user] = nil; defaults.set(d, forKey: Self.key) }
}

/// The state behind the consent sheet and the Settings row. UI-free, tested with a fake API. `status` is what the server last said (from `capabilities.ai_consent` or a call);
/// `isGranted` is the one question every entry point asks before anything is sent.
@MainActor @Observable public final class AIConsentModel {
    public enum Phase: Equatable { case idle, working, failed(String) }

    public private(set) var status: AIConsentStatus?
    public private(set) var phase: Phase = .idle
    /// The server has no consent route (an older one): the answer is kept on the phone.
    public private(set) var unsupported = false
    @ObservationIgnored private var api: (any AIConsentAPI)?
    @ObservationIgnored private let local: AIConsentLocalStore
    @ObservationIgnored private let appVersion: String
    /// The signed-in account (the phone-side answer for an older server is kept per account).
    @ObservationIgnored public var userID: String?

    public init(api: (any AIConsentAPI)? = nil, appVersion: String, userID: String? = nil, local: AIConsentLocalStore = AIConsentLocalStore()) {
        self.api = api; self.appVersion = appVersion; self.userID = userID; self.local = local
    }

    /// The call is known once the app has its configuration.
    public func attach(api: (any AIConsentAPI)?) { self.api = api }

    public var version: Int { status?.version ?? 1 }
    public var providers: [AIProvider] { (status ?? AIConsentStatus()).shownProviders }
    public var privacyURL: String? { status?.privacyURL }
    public var agreedLine: String? { status?.consented == true ? AIConsentCopy.agreedLine(status?.consentedAt) : nil }

    /// Agreed to the current text. Unknown (nothing loaded yet) is NOT agreed: the entry point asks `ensureKnown()` first.
    public var isGranted: Bool {
        if let status { return status.consented }
        return unsupported && local.agreed(user: userID, version: 1)
    }
    /// True once the server (or the phone, for an older server) has said something.
    public var isKnown: Bool { status != nil || unsupported }

    /// From `capabilities.ai_consent`.
    public func adopt(_ s: AIConsentStatus?) { guard let s else { return }; status = s; unsupported = false }
    /// From a fresh capabilities answer: only when nothing is known yet (a later answer may be a minute old; what a call said last is newer).
    public func adoptIfUnknown(_ s: AIConsentStatus?) { guard !isKnown else { return }; adopt(s) }

    /// Asks the server when nothing is known yet (a failed capabilities load, an older server). A network failure leaves it unknown: the sheet then asks and says if saving fails.
    public func ensureKnown() async {
        guard !isKnown, let api else { return }
        do { status = try await api.consentStatus(); unsupported = false }
        catch AIConsentFailure.unsupported { unsupported = true }
        catch {}
    }

    /// Reads the status again (the Settings screen, and after a version change).
    public func refresh() async {
        guard let api else { return }
        do { status = try await api.consentStatus(); unsupported = false }
        catch AIConsentFailure.unsupported { unsupported = true }
        catch {}
    }

    /// "Agree and continue". True when it is saved. The sheet stays open on any failure, with one plain line.
    public func agree() async -> Bool {
        guard phase != .working else { return false }
        guard let api else { phase = .failed(AIConsentFailure.server.message); return false }
        phase = .working
        do {
            status = try await api.giveConsent(version: version, appVersion: appVersion); unsupported = false
            phase = .idle; return true
        } catch AIConsentFailure.unsupported {
            local.record(user: userID, version: 1); unsupported = true; status = nil; phase = .idle; return true
        } catch AIConsentFailure.versionChanged {
            await refresh(); phase = .failed(AIConsentFailure.versionChanged.message); return false
        } catch let e as AIConsentFailure { phase = .failed(e.message); return false }
        catch { phase = .failed(AIConsentFailure.network.message); return false }
    }

    /// "Withdraw permission". True when the server (or the phone) no longer holds the agreement.
    public func withdraw() async -> Bool {
        guard phase != .working else { return false }
        phase = .working
        if unsupported { local.forget(user: userID); phase = .idle; return true }
        guard let api else { phase = .failed(AIConsentFailure.server.message); return false }
        do { status = try await api.withdrawConsent(); phase = .idle; return true }
        catch AIConsentFailure.unsupported { local.forget(user: userID); unsupported = true; status = nil; phase = .idle; return true }
        catch let e as AIConsentFailure { phase = .failed(e.message); return false }
        catch { phase = .failed(AIConsentFailure.network.message); return false }
    }

    /// The server refused a request for the consent (403 `ai_consent_required`): what the phone believed is wrong (agreement withdrawn elsewhere, a new version); the next action asks again.
    public func serverRefused() {
        if var s = status { s.consented = false; s.consentedAt = nil; status = s }
        local.forget(user: userID)
        Task { await refresh() }
    }

    public func clearFailure() { if case .failed = phase { phase = .idle } }

    /// Sign out or account deletion: nothing about the account stays in memory.
    public func reset() { status = nil; unsupported = false; phase = .idle }
}
