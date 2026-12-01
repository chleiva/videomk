import Foundation
import Testing
@testable import VideoMKCore

private let tok = "AbCdEfGhIjKlMnOpQrSt_-"
private let link = URL(string: "https://share.example.com/\(tok)")!

@Suite struct ShareLinkRulesTests {
    @Test func onlyARealShareAddressIsAccepted() {
        #expect(ShareLinkRules.isShareURL("https://share.example.com/\(tok)"))
        for bad in ["http://share.example.com/\(tok)", "https://share.example.com/short", "https://share.example.com/\(tok)/x", "https://share.example.com/\(tok)?a=1", "https://u:p@share.example.com/\(tok)",
                    "javascript:alert(1)", "https:///\(tok)", "", "https://share.example.com/\(tok)#x", "https://share.example.com/ab cdefghijklmnopqrst"] {
            #expect(!ShareLinkRules.isShareURL(bad), "\(bad)")
        }
    }

    @Test func parsesTheServersAnswers() throws {
        func body(_ j: [String: Any]) -> Data { try! JSONSerialization.data(withJSONObject: j) }
        let on = try ShareLinkRules.parse(status: 200, body: body(["shared": true, "token": tok, "url": link.absoluteString, "created_at": 1_764_590_000]))
        #expect(on?.url == link && on?.createdAt == Date(timeIntervalSince1970: 1_764_590_000))
        #expect(try ShareLinkRules.parse(status: 200, body: body(["shared": false])) == nil)
        #expect(throws: ShareLinkError.server) { try ShareLinkRules.parse(status: 200, body: body(["shared": true, "url": "https://evil.example/x"])) }
        #expect(throws: ShareLinkError.notice) { try ShareLinkRules.parse(status: 400, body: body(["code": "notice_required"])) }
        #expect(throws: ShareLinkError.notReady) { try ShareLinkRules.parse(status: 409, body: body(["code": "not_ready"])) }
        #expect(throws: ShareLinkError.unauthorized) { try ShareLinkRules.parse(status: 403, body: body([:])) }
        #expect(throws: ShareLinkError.server) { try ShareLinkRules.parse(status: 500, body: Data()) }
    }

    @Test func everyCreateCarriesTheWarningVersionAndReplaceOnlyWhenAsked() {
        #expect(ShareLinkNotice.version == "v1")
        #expect(ShareLinkRules.createBody(replace: false) as NSDictionary == ["notice": "v1"] as NSDictionary)
        #expect(ShareLinkRules.createBody(replace: true) as NSDictionary == ["notice": "v1", "replace": true] as NSDictionary)
    }

    @Test func theChoicesAreLinkFileDownloadInThatOrder() {
        #expect(ShareLinkChoices.available(linkAvailable: true, owner: true) == [.link, .file, .download])
        #expect(ShareLinkChoices.available(linkAvailable: true, owner: false) == [.link, .file])
        #expect(ShareLinkChoices.available(linkAvailable: false, owner: true) == [.file, .download])
    }

    @Test func noShareAddressInTheConfigMeansNoLinkAndOnlyHttpsCounts() {
        let a = URL(string: "https://api.example.com/prod")!, d = URL(string: "https://auth.example.com")!
        #expect(AppConfig(apiBase: a, authDomain: d, clientID: "c").shareBase == nil)
        #expect(AppConfig(apiBase: a, authDomain: d, clientID: "c", shareBase: URL(string: "http://x.example")).shareBase == nil)
        #expect(AppConfig(apiBase: a, authDomain: d, clientID: "c", shareBase: URL(string: "https://s.example")).shareBase?.host == "s.example")
    }
}

@Suite @MainActor struct ShareLinkModelTests {
    final class Fake: ShareLinkAPI, @unchecked Sendable {
        var live: ShareLinkInfo?; var failState: Error?; var failCreate: Error?; var failRevoke: Error?
        var created: [Bool] = [], revoked = 0, states = 0
        func state(videoID: String) async throws -> ShareLinkInfo? { states += 1; if let failState { throw failState }; return live }
        func create(videoID: String, replace: Bool) async throws -> ShareLinkInfo { created.append(replace); if let failCreate { throw failCreate }; live = ShareLinkInfo(url: link); return live! }
        func revoke(videoID: String) async throws { if let failRevoke { throw failRevoke }; revoked += 1; live = nil }
    }

    @Test func opensOnOrOffFromTheServerEveryTime() async {
        let api = Fake(), m = ShareLinkModel(videoID: "v1", api: api)
        #expect(m.stage == .loading)
        await m.load(); #expect(m.stage == .off(wasOn: false) && !m.isOn)
        api.live = ShareLinkInfo(url: link)
        await m.load(); #expect(m.stage == .on(link) && m.isOn && api.states == 2)       // read again on every open, never assumed
    }

    @Test func aFailedLoadOffersTryAgainAndReloads() async {
        let api = Fake(); api.failState = ShareLinkError.network
        let m = ShareLinkModel(videoID: "v1", api: api)
        await m.load(); #expect(m.stage == .failed(.load, back: .off(wasOn: false)))
        api.failState = nil; api.live = ShareLinkInfo(url: link)
        await m.retry(); #expect(m.stage == .on(link))
    }

    @Test func createsOnlyFromOffAndOnlyOnce() async {
        let api = Fake(), m = ShareLinkModel(videoID: "v1", api: api)
        await m.create(); #expect(api.created.isEmpty, "not before the sheet has read the state")
        await m.load(); await m.create()
        #expect(m.stage == .on(link) && api.created == [false])
        await m.create(); #expect(api.created == [false], "a second tap on a live link makes nothing")
    }

    @Test func aFailedCreateKeepsTheLinkOffAndAVideoNotReadyIsSaidSo() async {
        let api = Fake(), m = ShareLinkModel(videoID: "v1", api: api)
        await m.load(); api.failCreate = ShareLinkError.network
        await m.create(); #expect(m.stage == .failed(.create, back: .off(wasOn: false)))
        await m.retry(); #expect(m.stage == .off(wasOn: false))
        api.failCreate = ShareLinkError.notReady
        await m.create(); #expect(m.stage == .failed(.notReady, back: .off(wasOn: false)))
    }

    @Test func turningOffAsksFirstAndRevokesOnlyOnTheSecondTap() async {
        let api = Fake(); api.live = ShareLinkInfo(url: link)
        let m = ShareLinkModel(videoID: "v1", api: api)
        await m.load()
        await m.confirmTurnOff(); #expect(api.revoked == 0 && m.stage == .on(link), "no confirmation, no revoke")
        m.askTurnOff(); #expect(m.stage == .confirmOff(link))
        m.keepOn(); #expect(m.stage == .on(link) && api.revoked == 0)
        m.askTurnOff(); await m.confirmTurnOff()
        #expect(api.revoked == 1 && m.stage == .off(wasOn: true) && !m.isOn)
    }

    @Test func aFailedTurnOffNeverPretendsItWorked() async {
        let api = Fake(); api.live = ShareLinkInfo(url: link); api.failRevoke = ShareLinkError.network
        let m = ShareLinkModel(videoID: "v1", api: api)
        await m.load(); m.askTurnOff(); await m.confirmTurnOff()
        #expect(m.stage == .failed(.turnOff, back: .on(link)) && m.isOn, "the link is still shown as ON")
        api.failRevoke = nil
        await m.retry(); #expect(m.stage == .on(link))
    }

    @Test func aTurnedOffLinkMakesANewOneWithAnotherAddress() async {
        let api = Fake(); api.live = ShareLinkInfo(url: link)
        let m = ShareLinkModel(videoID: "v1", api: api)
        await m.load(); m.askTurnOff(); await m.confirmTurnOff()
        #expect(m.stage == .off(wasOn: true))
        await m.create(); #expect(m.stage == .on(link) && api.created == [false])
    }

    @Test func noShareServiceIsAFailedLoadNotACrash() async {
        let m = ShareLinkModel(videoID: "v1", api: nil)
        await m.load(); #expect(m.stage == .failed(.load, back: .off(wasOn: false)))
        await m.create(); #expect(m.stage == .failed(.load, back: .off(wasOn: false)))
    }
}
