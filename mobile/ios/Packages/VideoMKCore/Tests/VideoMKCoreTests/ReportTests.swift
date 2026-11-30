import Foundation
import Testing
@testable import VideoMKCore

@Suite @MainActor struct ReportComposerTests {
    final class Fake: FeedbackAPI, @unchecked Sendable {
        var result: Error?; var sent: [FeedbackRequest] = []
        func sendFeedback(_ r: FeedbackRequest) async throws { sent.append(r); if let result { throw result } }
    }
    private func make(_ api: Fake) -> ReportComposer { ReportComposer(videoID: "20261130T101010-abcd1234", api: api, version: "1.2", locale: { "es" }) }

    @Test func aReasonIsRequiredAndNeverPreselected() async {
        let api = Fake(), c = make(api)
        #expect(c.reason == nil && !c.canSend)
        await c.send(); #expect(api.sent.isEmpty && c.phase == .editing)
        c.choose(.privacy); #expect(c.canSend)
        c.choose(.privacy); #expect(c.reason == .privacy, "a report always has a reason")
    }

    @Test func sendsTheContentReportBody() async throws {
        let api = Fake(), c = make(api)
        c.choose(.misleading); c.text = "  The second scene has the wrong facts.  "
        await c.send()
        #expect(c.phase == .sent)
        let j = try #require(api.sent.first).json
        #expect(j["kind"] as? String == "content_report" && j["video_id"] as? String == "20261130T101010-abcd1234" && j["reason"] as? String == "misleading")
        #expect(j["text"] as? String == "The second scene has the wrong facts." && j["app"] as? String == "ios" && j["version"] as? String == "1.2" && j["locale"] as? String == "es" && j["context"] as? String == "video_menu")
    }

    @Test func theTextIsOptionalAndLimited() async throws {
        let api = Fake(), c = make(api)
        c.choose(.harmful); await c.send()
        let first = try #require(api.sent.first)
        #expect(c.phase == .sent && first.json["text"] as? String == "")
        let d = make(Fake()); d.text = String(repeating: "x", count: 1500)
        #expect(d.count == ReportRules.maxLength && ReportRules.maxLength == 1000)
    }

    @Test func aFailureKeepsWhatWasTypedAndRetryWorks() async {
        let api = Fake(), c = make(api)
        c.choose(.other); c.text = "Something is off"
        for e in [FeedbackError.network, .rateLimited, .server, .invalid] {
            api.result = e; await c.send()
            #expect(c.phase == .failed(e) && c.text == "Something is off" && c.reason == .other && c.canSend)
        }
        api.result = nil; await c.send(); #expect(c.phase == .sent && !c.canSend, "no second report from the same sheet")
    }

    @Test func aPlainFeedbackBodyIsUnchanged() {
        let j = FeedbackRequest(text: "abc", kind: .idea, version: "1", locale: "en", context: .settings).json
        #expect(j["kind"] as? String == "idea" && j["video_id"] == nil && j["reason"] == nil)
        #expect(FeedbackContext.videoMenu.rawValue == "video_menu")
    }

    @Test func textsExistInBothLanguagesWithoutDashes() {
        var keys = ["report.title", "report.intro", "report.why", "report.field_label", "report.placeholder", "report.pick_hint", "report.send", "report.thanks_title", "report.thanks_body"]
        keys += ReportReason.allCases.map { "report.reason.\($0.rawValue)" }
        for e in [FeedbackError.network, .rateLimited, .invalid, .unauthorized, .server] {
            let en = Localization.$override.withValue(.en) { e.reportMessage }, es = Localization.$override.withValue(.es) { e.reportMessage }
            #expect(!en.hasPrefix("report.") && !es.hasPrefix("report.") && en != es && !en.contains("saved on this phone"))
        }
        for k in keys {
            let en = Localization.$override.withValue(.en) { tr(k) }, es = Localization.$override.withValue(.es) { tr(k) }
            #expect(en != k && es != k && (en != es || k == "report.thanks_title"), "\(k)")
            #expect(!(en + es).contains(" - ") && !(en + es).contains("—"), "\(k)")
        }
        #expect(Localization.$override.withValue(.en) { tr("report.intro") }.contains("2 working days"))
    }
}
