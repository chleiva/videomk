import Foundation
import Testing
@testable import VideoMKCore

private func suite() -> UserDefaults { UserDefaults(suiteName: "aic-\(UUID().uuidString)")! }

private let serverBody = """
{"required": true, "version": 2, "consented": true, "consent": {"version": 2, "at": "2026-11-30T10:11:12Z", "platform": "ios", "app_version": "1.0"},
 "providers": [{"id": "aws", "name": "Amazon Web Services", "what": "Writes the script."}, {"id": "openai", "name": "OpenAI", "what": "Speech to text."}],
 "privacy_url": "https://videomk.com/privacy"}
"""

@Suite struct AIConsentStatusTests {
    @Test func readsTheServerBlock() throws {
        let s = try #require(AIConsentStatus(data: Data(serverBody.utf8)))
        #expect(s.required && s.version == 2 && s.consented && s.consentedAt == "2026-11-30T10:11:12Z")
        #expect(s.providers.map(\.name) == ["Amazon Web Services", "OpenAI"] && s.privacyURL == "https://videomk.com/privacy")
        #expect(s.shownProviders == s.providers)
    }

    @Test func notConsentedHasNoDate() throws {
        let s = try #require(AIConsentStatus(data: Data(#"{"required": false, "version": 1, "consented": false, "consent": null, "providers": []}"#.utf8)))
        #expect(!s.required && !s.consented && s.consentedAt == nil)
    }

    @Test func aMalformedBlockIsNotKnownAndNeverBreaksCapabilities() {
        for bad in ["[]", "{}", #"{"version": 0, "consented": true}"#, #"{"version": "1", "consented": true}"#, #"{"version": 1}"#, "null", #"{"version": 1, "consented": "yes"}"#] {
            #expect(AIConsentStatus(data: Data(bad.utf8)) == nil, "\(bad)")
        }
        let odd = AIConsentStatus(data: Data(#"{"version": 3, "consented": false, "providers": [{"id": 1}, {"id": "x", "name": "", "what": "y"}, "z"], "privacy_url": "http://x"}"#.utf8))
        #expect(odd?.providers.isEmpty == true && odd?.privacyURL == nil)
    }

    @Test func theBundledProvidersStandInUntilTheServerSays() {
        let s = AIConsentStatus()
        #expect(s.shownProviders.map(\.id) == ["aws", "openai", "tavily"] && s.shownProviders.allSatisfy { !$0.what.hasPrefix("consent.") })
    }

    @Test func capabilitiesCarryTheBlockLeniently() throws {
        let json = #"{"aspects": [{"id": "16:9"}], "ai_consent": \#(serverBody)}"#
        let caps = try JSONDecoder().decode(CreateCapabilities.self, from: Data(json.utf8))
        #expect(caps.aiConsent?.version == 2 && caps.aiConsent?.consented == true)
        let none = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects": [{"id": "16:9"}], "ai_consent": "nope"}"#.utf8))
        #expect(none.aiConsent == nil && none.aspects.count == 1)
        #expect(try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects": []}"#.utf8)).aiConsent == nil)
    }

    @Test func theAgreedLineIsInThePersonsLanguageAndTimeZone() {
        let en = Localization.$override.withValue(.en) { AIConsentCopy.agreedLine("2026-11-30T10:11:12Z", locale: Locale(identifier: "en"), timeZone: TimeZone(identifier: "UTC")!) }
        let es = Localization.$override.withValue(.es) { AIConsentCopy.agreedLine("2026-11-30T10:11:12Z", locale: Locale(identifier: "es"), timeZone: TimeZone(identifier: "UTC")!) }
        #expect(en == "You allowed this on November 30, 2026." && es == "Lo permitiste el 30 de noviembre de 2026.")
        #expect(AIConsentCopy.agreedLine(nil) == nil && AIConsentCopy.agreedLine("soon") == nil)
    }
}

@Suite struct AIConsentRulesTests {
    @Test func mapsTheServerAnswers() throws {
        #expect(try AIConsentRules.result(status: 200, body: Data(serverBody.utf8)).version == 2)
        func fails(_ status: Int, _ body: String) -> AIConsentFailure? { do { _ = try AIConsentRules.result(status: status, body: Data(body.utf8)); return nil } catch { return error as? AIConsentFailure } }
        #expect(fails(401, "{}") == .unauthorized)
        #expect(fails(409, #"{"code": "ai_consent_version", "version": 3}"#) == .versionChanged)
        #expect(fails(403, #"{"message": "Missing Authentication Token"}"#) == .unsupported)   // an older server without the route
        #expect(fails(404, "{}") == .unsupported && fails(405, "{}") == .unsupported)
        #expect(fails(403, #"{"message": "Forbidden"}"#) == .unauthorized)
        #expect(fails(500, "{}") == .server && fails(200, "[]") == .server)
    }

    @Test func theRequestBodyIsTheContract() {
        let b = AIConsentRules.giveBody(version: 2, appVersion: "1.0.3")
        #expect(b["version"] as? Int == 2 && b["platform"] as? String == "ios" && b["app_version"] as? String == "1.0.3")
        #expect((AIConsentRules.giveBody(version: 1, appVersion: String(repeating: "9", count: 80))["app_version"] as? String)?.count == 32)
    }

    @Test func recognisesTheConsentRefusalOnly() {
        #expect(AIConsentRules.isRefusal(status: 403, body: Data(#"{"code": "ai_consent_required", "version": 1}"#.utf8)))
        #expect(!AIConsentRules.isRefusal(status: 403, body: Data(#"{"code": "plan_photos"}"#.utf8)) && !AIConsentRules.isRefusal(status: 400, body: Data(#"{"code": "ai_consent_required"}"#.utf8)) && !AIConsentRules.isRefusal(status: 403, body: nil))
    }

    @Test func aRefusedRequestIsNeverASignOutOrAFailureOfTheDictation() {
        #expect(BetterDictationFailure.from(status: 403, body: Data(#"{"code": "ai_consent_required"}"#.utf8)) == .consent)
        #expect(BetterDictationFailure.consent.messageKey == nil && !BetterDictationFailure.consent.isRetryable)
        #expect(BetterDictationFailure.from(status: 403, body: nil) == .auth)
        #expect(!APIError.consentRequired.message.hasPrefix("consent."))
    }
}

@Suite @MainActor struct AIConsentModelTests {
    final class Fake: AIConsentAPI, @unchecked Sendable {
        var current = AIConsentStatus(required: true, version: 1, consented: false, providers: [])
        var failure: Error?
        var calls: [String] = []
        func consentStatus() async throws -> AIConsentStatus { calls.append("get"); if let failure { throw failure }; return current }
        func giveConsent(version: Int, appVersion: String) async throws -> AIConsentStatus {
            calls.append("put \(version) \(appVersion)"); if let failure { throw failure }
            current.consented = true; current.consentedAt = "2026-11-30T10:00:00Z"; return current
        }
        func withdrawConsent() async throws -> AIConsentStatus { calls.append("delete"); if let failure { throw failure }; current.consented = false; current.consentedAt = nil; return current }
    }
    private func make(_ api: Fake, d: UserDefaults = suite(), user: String? = "u1") -> AIConsentModel { AIConsentModel(api: api, appVersion: "1.0.3", userID: user, local: AIConsentLocalStore(defaults: d)) }

    @Test func nothingKnownIsNotGrantedAndTheServerIsAskedOnce() async {
        let api = Fake(), m = make(api)
        #expect(!m.isGranted && !m.isKnown)
        await m.ensureKnown(); await m.ensureKnown()
        #expect(m.isKnown && !m.isGranted && api.calls == ["get"])
    }

    @Test func capabilitiesAnswerWithoutACall() async {
        let api = Fake(), m = make(api)
        m.adopt(AIConsentStatus(required: false, version: 1, consented: true, consentedAt: "2026-11-30T10:00:00Z"))
        await m.ensureKnown()
        #expect(m.isGranted && api.calls.isEmpty)
        m.adopt(nil); #expect(m.isGranted, "no block from an older server changes nothing already known")
    }

    @Test func agreeingSendsTheShownVersionAndTheAppVersion() async {
        let api = Fake(); api.current.version = 3
        let m = make(api); m.adopt(api.current)
        let ok = await m.agree()
        #expect(ok && m.isGranted && api.calls == ["put 3 1.0.3"] && m.phase == .idle && m.agreedLine != nil)
    }

    @Test func aFailedSaveKeepsTheSheetOpenWithOnePlainLine() async {
        let api = Fake(); api.failure = AIConsentFailure.network
        let m = make(api); m.adopt(api.current)
        let ok = await m.agree()
        #expect(!ok && !m.isGranted && m.phase == .failed(AIConsentFailure.network.message))
        api.failure = nil
        #expect(await m.agree() && m.isGranted && m.phase == .idle, "the same button works again")
    }

    @Test func aNewVersionAsksAgainWithTheNewText() async {
        let api = Fake(); api.current.version = 1
        let m = make(api); m.adopt(api.current)
        api.current.version = 2; api.failure = AIConsentFailure.versionChanged   // the server's text moved on while the sheet was open
        api.failure = AIConsentFailure.versionChanged
        let ok = await m.agree()
        #expect(!ok && m.phase == .failed(AIConsentFailure.versionChanged.message))
        api.failure = nil
        await m.refresh()
        #expect(m.version == 2 && !m.isGranted)
        #expect(await m.agree() && api.calls.last == "put 2 1.0.3" && m.isGranted)
    }

    @Test func withdrawingRemovesIt() async {
        let api = Fake(), m = make(api); m.adopt(api.current)
        _ = await m.agree()
        #expect(await m.withdraw() && !m.isGranted && api.calls.last == "delete" && m.agreedLine == nil)
        _ = await m.agree()
        api.failure = AIConsentFailure.network
        #expect(!(await m.withdraw()) && m.isGranted, "a failed withdrawal changes nothing")
    }

    @Test func anOlderServerKeepsTheAnswerOnThePhonePerAccount() async {
        let api = Fake(); api.failure = AIConsentFailure.unsupported
        let d = suite(), m = make(api, d: d)
        await m.ensureKnown()
        #expect(m.unsupported && !m.isGranted)
        #expect(await m.agree() && m.isGranted)
        #expect(make(api, d: d).isGranted == false, "a new model has not asked yet")
        let again = make(api, d: d); await again.ensureKnown()
        #expect(again.isGranted && !make(api, d: d, user: "u2").isGranted)
        #expect(await again.withdraw() && !again.isGranted)
    }

    @Test func aRefusalFromTheServerMakesTheNextActionAskAgain() async {
        let api = Fake(), m = make(api)
        m.adopt(AIConsentStatus(required: true, version: 1, consented: true, consentedAt: "2026-11-30T10:00:00Z"))
        m.serverRefused()
        #expect(!m.isGranted)
    }

    @Test func signOutForgetsEverything() async {
        let api = Fake(), m = make(api); m.adopt(AIConsentStatus(consented: true))
        m.reset()
        #expect(!m.isGranted && !m.isKnown)
    }

    @Test func noServerIsAPlainFailureNotACrash() async {
        let m = AIConsentModel(api: nil, appVersion: "1")
        #expect(!(await m.agree()) && !m.isGranted)
        if case .failed(let line) = m.phase { #expect(!line.isEmpty) } else { Issue.record("expected a failure line") }
    }

    @Test func textsExistInBothLanguagesWithoutDashes() {
        let keys = ["consent.title", "consent.what", "consent.who", "consent.who_details", "consent.why", "consent.control", "consent.agree", "consent.not_now", "consent.agree_settings", "consent.privacy_link",
                    "consent.settings.title", "consent.settings.on", "consent.settings.off", "consent.settings.not_agreed", "consent.withdraw", "consent.withdraw.title", "consent.withdraw.message",
                    "consent.err.network", "consent.err.server", "consent.err.changed", "consent.err.required", "consent.p.aws", "consent.p.openai", "consent.p.tavily"]
        for k in keys {
            let en = Localization.$override.withValue(.en) { tr(k) }, es = Localization.$override.withValue(.es) { tr(k) }
            #expect(en != k && es != k && en != es, "\(k)")
            #expect(!(en + es).contains(" - ") && !(en + es).contains("—") && !(en + es).contains("–"), "\(k) has a dash as punctuation")
        }
    }

    @Test func theSheetSaysWhatIsSentToWhomForWhatAndAboutTraining() {
        let en = Localization.$override.withValue(.en) { [tr("consent.what"), tr("consent.who", "A"), tr("consent.why"), tr("consent.control")] }
        #expect(en[0].contains("type or say") && en[0].contains("photos") && en[0].contains("pictures and sound of your videos"))
        #expect(en[1] == "The services we use are A." && en[2].contains("narrate") && en[2].contains("safe"))
        #expect(en[3].contains("do not use your content to train AI models") && en[3].contains("Settings"))
        #expect(Localization.$override.withValue(.en) { tr("consent.agree") } == "Agree and continue" && Localization.$override.withValue(.en) { tr("consent.not_now") } == "Not now")
    }
}
