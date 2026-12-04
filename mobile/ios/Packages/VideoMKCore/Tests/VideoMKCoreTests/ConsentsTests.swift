import Foundation
import Testing
@testable import VideoMKCore

// R351 (docs/R351_CODE_NOTES.md): photo time and place (OFF by default), the Terms/age line (proof only), marketing e-mail (opt-in), withdrawal, and the strings.
private func suite() -> UserDefaults { UserDefaults(suiteName: "consents-\(UUID().uuidString)")! }

private let body = """
{"photo_meta": {"version": 1, "granted": true, "at": "2026-12-01T10:00:00Z", "platform": "ios", "withdrawn_at": null},
 "terms": {"version": 1, "granted": false, "min_age": 18, "accepted": false},
 "marketing": {"version": 1, "granted": false, "at": "2026-01-01T00:00:00Z", "withdrawn_at": "2026-12-02T10:00:00Z"}, "privacy_url": "https://videomk.com/privacy"}
"""

@Suite struct ConsentsStatusTests {
    @Test func readsTheBlocksAndKeepsADateOnlyForAGrantedOne() throws {
        let s = try #require(ConsentsStatus(data: Data(body.utf8)))
        #expect(s.photoMeta.granted && s.photoMeta.at == "2026-12-01T10:00:00Z" && !s.terms.granted && !s.marketing.granted)
        #expect(s.marketing.at == nil && s.marketing.withdrawnAt == "2026-12-02T10:00:00Z")
    }
    @Test func theAIStatusOrJunkIsNotKnownAndEverythingIsOff() {
        for bad in ["[]", "{}", "null", #"{"version": 1, "consented": true, "providers": []}"#] { #expect(ConsentsStatus(data: Data(bad.utf8)) == nil, "\(bad)") }
        #expect(!ConsentsStatus().photoMeta.granted && !ConsentsStatus().marketing.granted && !ConsentsStatus().terms.granted)
    }
    @Test func mapsTheServerAnswersAndTheBodies() throws {
        #expect(try ConsentsRules.result(status: 200, body: Data(body.utf8)).photoMeta.granted)
        func fails(_ s: Int, _ b: String) -> ConsentsFailure? { do { _ = try ConsentsRules.result(status: s, body: Data(b.utf8)); return nil } catch { return error as? ConsentsFailure } }
        #expect(fails(401, "{}") == .unauthorized && fails(409, #"{"code": "consent_version"}"#) == .versionChanged)
        #expect(fails(403, #"{"message": "Missing Authentication Token"}"#) == .unsupported && fails(200, #"{"providers": []}"#) == .unsupported && fails(500, "{}") == .server)
        let p = ConsentsRules.giveBody(.photoMeta, appVersion: "1.0.3")
        #expect(p["kind"] as? String == "photo_meta" && p["platform"] as? String == "ios" && p["version"] as? Int == 2 && p["confirmed"] == nil)
        #expect(ConsentsRules.giveBody(.terms, appVersion: "1")["confirmed"] as? Bool == true)
        #expect((ConsentsRules.giveBody(.marketing, appVersion: String(repeating: "9", count: 80))["app_version"] as? String)?.count == 32)
    }
}

@Suite struct PhotoMetaDefaultsTests {
    @Test func offByDefaultAndTheOldDefaultOnSwitchesAreNotConsent() {
        let d = suite()
        #expect(!PhotoMetaSettings.granted(d) && !PhotoMetaSettings.dates(d) && !PhotoMetaSettings.locations(d))
        d.set(true, forKey: "usePhotoDates"); d.set(true, forKey: "usePhotoLocations")
        #expect(!PhotoMetaSettings.dates(d) && !PhotoMetaSettings.locations(d))
    }
}

@Suite @MainActor struct ConsentsModelTests {
    final class Fake: ConsentsAPI, @unchecked Sendable {
        var current = ConsentsStatus()
        var failure: Error?
        var calls: [String] = []
        func consents() async throws -> ConsentsStatus { calls.append("get"); if let failure { throw failure }; return current }
        func give(_ kind: ConsentKind, appVersion: String) async throws -> ConsentsStatus {
            calls.append("put \(kind.rawValue) \(appVersion)"); if let failure { throw failure }
            let b = ConsentBlock(granted: true, at: "2026-12-01T10:00:00Z")
            switch kind { case .photoMeta: current.photoMeta = b; case .terms: current.terms = b; case .marketing: current.marketing = b }
            return current
        }
        func withdraw(_ kind: ConsentKind) async throws -> ConsentsStatus {
            calls.append("delete \(kind.rawValue)"); if let failure { throw failure }
            let b = ConsentBlock(granted: false, withdrawnAt: "2026-12-02T10:00:00Z")
            switch kind { case .photoMeta: current.photoMeta = b; case .terms: break; case .marketing: current.marketing = b }
            return current
        }
    }
    private func make(_ api: Fake, d: UserDefaults) -> ConsentsModel { ConsentsModel(api: api, appVersion: "1.0.3", userID: "u1", defaults: d) }

    @Test func aNewAccountHasNothingOnAndIsAskedOnce() async {
        let d = suite(), api = Fake(), m = make(api, d: d)
        #expect(!m.photoMeta && !m.marketing)
        #expect(await m.needsFirstAsk())
        m.declineFirstAsk()                                   // "Not now": remembered, nothing stored on the server
        #expect(!(await m.needsFirstAsk()) && api.calls == ["get"] && !PhotoMetaSettings.granted(d))
    }
    @Test func allowSavesFirstThenTheUploadCodeReadsIt() async {
        let d = suite(), api = Fake(), m = make(api, d: d)
        #expect(await m.setPhotoMeta(true))
        #expect(m.photoMeta && PhotoMetaSettings.dates(d) && PhotoMetaSettings.locations(d) && api.calls == ["put photo_meta 1.0.3"])
        #expect(!(await m.needsFirstAsk()))
    }
    @Test func withdrawingSwitchesTheMirrorOffAndTheQuestionDoesNotComeBack() async {
        let d = suite(), api = Fake(), m = make(api, d: d)
        _ = await m.setPhotoMeta(true)
        #expect(await m.setPhotoMeta(false))
        #expect(!m.photoMeta && !PhotoMetaSettings.granted(d) && api.calls.last == "delete photo_meta")
        #expect(!(await m.needsFirstAsk()))
    }
    @Test func aFailedSaveLeavesItOffAndSaysSo() async {
        let d = suite(), api = Fake(); api.failure = ConsentsFailure.network
        let m = make(api, d: d)
        #expect(!(await m.setPhotoMeta(true)))
        #expect(!m.photoMeta && !PhotoMetaSettings.granted(d) && m.phase == .failed(ConsentsFailure.network.message))
        m.clearFailure(); #expect(m.phase == .idle)
    }
    @Test func marketingIsOffUntilChosenAndWithdrawalIsRecordedByTheServer() async {
        let d = suite(), api = Fake(), m = make(api, d: d)
        #expect(!m.marketing)
        #expect(await m.setMarketing(true) && m.marketing && api.calls == ["put marketing 1.0.3"])
        #expect(await m.setMarketing(false) && !m.marketing && api.current.marketing.withdrawnAt != nil)
    }
    @Test func theSignInLineIsRecordedOnceAndOnlyForAPersonWhoPassedIt() async {
        let d = suite(), api = Fake(), m = make(api, d: d)
        await m.flushTerms(); #expect(api.calls.isEmpty)       // an existing session: nothing recorded, no popup
        m.termsLineShown()
        await m.flushTerms(); #expect(api.calls == ["put terms 1.0.3"])
        await m.flushTerms(); #expect(api.calls == ["put terms 1.0.3"])
        let api2 = Fake(); api2.failure = ConsentsFailure.network
        let m2 = make(api2, d: suite()); m2.termsLineShown(); await m2.flushTerms()
        api2.failure = nil; await m2.flushTerms()
        #expect(api2.calls == ["put terms 1.0.3", "put terms 1.0.3"])    // a network failure stays pending
    }
    @Test func signOutForgetsEverything() async {
        let d = suite(), api = Fake(), m = make(api, d: d)
        _ = await m.setPhotoMeta(true); m.reset()
        #expect(!m.photoMeta && !PhotoMetaSettings.granted(d) && m.status == nil)
    }
}

@Suite struct ConsentsWordsTests {
    @Test func theQuestionTheReasonsAndTheSignInLineAreInBothLanguages() {
        for l in [AppLanguage.en, .es] {
            Localization.$override.withValue(l) {
                for k in ["consent.photo.title", "consent.photo.ask", "consent.photo.why", "consent.photo.not", "consent.photo.works", "consent.photo.allow", "settings.photo_meta", "settings.photo_meta.off", "settings.marketing", "settings.marketing.off", "signin.terms_md"] {
                    #expect(!tr(k).isEmpty && tr(k) != k, "\(k)")
                }
                #expect(tr("signin.terms_md").contains("18"))
            }
        }
        Localization.$override.withValue(.en) { #expect(tr("consent.photo.ask").contains("your video can tell the story day by day and name the places you visited") && tr("consent.photo.title") == "Use the time and place of your photos?" && tr("consent.photo.not").contains("never sell")) }
    }
}

@Suite struct ConsentsInCapabilitiesTests {
    @Test func capabilitiesCarryTheBlockLeniently() throws {
        let caps = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects": [{"id": "16:9"}], "consents": \#(body)}"#.utf8))
        #expect(caps.consents?.photoMeta.granted == true)
        let none = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects": [{"id": "16:9"}], "consents": "nope"}"#.utf8))
        #expect(none.consents == nil && none.aspects.count == 1)
    }
}
