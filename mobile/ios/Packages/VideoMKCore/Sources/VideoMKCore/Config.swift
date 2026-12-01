import Foundation

/// Where the app talks to. Values come from the app's Info.plist (set per build configuration), never from code.
public struct AppConfig: Sendable, Equatable {
    public let apiBase: URL
    public let authDomain: URL
    public let clientID: String
    public let redirectURI: String
    public let callbackScheme: String
    /// The registered logout URL of the mobile client (hosted-UI `/logout` returns here).
    public let signOutURI: String
    /// R349: the share-link service (its own small API, docs/SHARE_LINK_R349.md). nil = no link is offered; sharing the video file keeps working.
    public let shareBase: URL?

    public init(apiBase: URL, authDomain: URL, clientID: String, redirectURI: String = "com.videomk.app://auth/callback", shareBase: URL? = nil) {
        self.apiBase = apiBase
        self.authDomain = authDomain
        self.clientID = clientID
        self.redirectURI = redirectURI
        self.callbackScheme = URL(string: redirectURI)?.scheme ?? "com.videomk.app"
        self.signOutURI = "\(callbackScheme)://auth/signout"
        self.shareBase = shareBase.flatMap { $0.scheme == "https" ? $0 : nil }   // only https, like the web build
    }

    public static func fromBundle(_ bundle: Bundle = .main) -> AppConfig? {
        func value(_ key: String) -> String? {
            guard let s = bundle.object(forInfoDictionaryKey: key) as? String, !s.isEmpty, !s.hasPrefix("$(") else { return nil }
            return s
        }
        guard let api = value("VMKApiBase").flatMap(URL.init(string:)),
              let auth = value("VMKAuthDomain").flatMap(URL.init(string:)),
              let client = value("VMKClientID") else { return nil }
        return AppConfig(apiBase: api, authDomain: auth, clientID: client, shareBase: value("VMKShareApiBase").flatMap(URL.init(string:)))
    }
}
