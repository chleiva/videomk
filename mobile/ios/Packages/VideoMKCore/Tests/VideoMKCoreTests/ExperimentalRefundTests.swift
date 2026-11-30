import Foundation
import Testing
@testable import VideoMKCore

/// R277 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): the one-time goodwill refund. The server decides; the app reads its status, draws ONE calm row and one confirmation, and says the exact words
/// in English and Spanish. Nothing is offered without the server's refund block (the switch is off), nothing after the account used it.
@Suite struct ExperimentalRefundTests {
    private let base = #""aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p"}]"#
    private func caps(_ extra: String) throws -> CreateCapabilities { try JSONDecoder().decode(CreateCapabilities.self, from: Data("{\(base)\(extra)}".utf8)) }
    private func item(_ extra: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: Data(#"{"video_id":"v1","status":"COMPLETED","experimental":true\#(extra)}"#.utf8)) }
    private let used = RefundUsed(at: "2026-12-01T09:30:00Z", credits: 3)

    @Test func capabilitiesCarryTheRefundBlockAbsentMeansOff() throws {
        #expect(try caps("").experimentalLooks.refund == nil)
        #expect(try caps(#","experimental":{"looks":["cartoon"]}"#).experimentalLooks.refund == nil)
        #expect(try caps(#","experimental":{"looks":["cartoon"],"refund":{"days":14,"used":null}}"#).experimentalLooks.refund == RefundCaps(days: 14, used: nil))
        #expect(try caps(#","experimental":{"looks":["cartoon"],"refund":{"days":14,"used":{"at":"2026-12-01T09:30:00Z","credits":3}}}"#).experimentalLooks.refund == RefundCaps(days: 14, used: used))
        #expect(try caps(#","experimental":{"looks":["cartoon"],"refund":{"days":14,"used":{"at":"yesterday","credits":3}}}"#).experimentalLooks.refund?.used == nil)
    }

    @Test func theVideoRecordCarriesTheOfferOrTheRefundedState() throws {
        #expect(try item(#","experimental_refund":{"state":"offer","credits":3,"until":"2026-12-14T10:00:00Z"}"#).experimentalRefund == .offer(credits: 3, until: "2026-12-14T10:00:00Z"))
        #expect(try item(#","experimental_refund":{"state":"refunded","credits":3,"at":"2026-12-01T09:30:00Z"}"#).experimentalRefund == .refunded(credits: 3, at: "2026-12-01T09:30:00Z"))
        for bad in ["", #","experimental_refund":null"#, #","experimental_refund":"offer""#, #","experimental_refund":{"state":"offer"}"#, #","experimental_refund":{"state":"offer","credits":0}"#,
                    #","experimental_refund":{"state":"refunded","credits":3}"#, #","experimental_refund":{"state":"x","credits":3}"#] {
            #expect(try item(bad).experimentalRefund == nil, "\(bad)")
        }
    }

    @Test func oneRuleForTheRow() {
        let c = RefundCaps(days: 14, used: nil), offer = VideoRefund.offer(credits: 3, until: nil)
        #expect(ExperimentalRefundRules.view(experimental: true, caps: c, video: offer) == .offer(credits: 3))
        #expect(ExperimentalRefundRules.view(experimental: false, caps: c, video: offer) == nil)         // not an experimental video
        #expect(ExperimentalRefundRules.view(experimental: true, caps: nil, video: offer) == nil)        // the switch is off
        #expect(ExperimentalRefundRules.view(experimental: true, caps: c, video: nil) == nil)            // not on offer for this video
        #expect(ExperimentalRefundRules.view(experimental: true, caps: RefundCaps(days: 14, used: used), video: offer) == .used(at: used.at))
        #expect(ExperimentalRefundRules.view(experimental: true, caps: RefundCaps(days: 14, used: used), video: nil) == .used(at: used.at))
        #expect(ExperimentalRefundRules.view(experimental: true, caps: c, video: offer, local: used) == .used(at: used.at))   // what this phone just did counts at once
        #expect(ExperimentalRefundRules.view(experimental: true, caps: c, video: .refunded(credits: 3, at: "2026-12-02T00:00:00Z")) == .used(at: "2026-12-02T00:00:00Z"))
        #expect(ExperimentalRefundRules.view(experimental: false, caps: RefundCaps(days: 14, used: used), video: nil) == nil)
    }

    @Test func whatTheCallAnswered() {
        func r(_ status: Int, _ json: String) -> RefundResult { ExperimentalRefundRules.result(status: status, body: Data(json.utf8)) }
        #expect(r(200, #"{"ok":true,"credits":3,"at":"2026-12-01T09:30:00Z","already":true}"#) == .done(credits: 3, at: "2026-12-01T09:30:00Z"))
        #expect(r(409, #"{"code":"already_used","message":"m"}"#) == .refused(message: "m", used: true))
        #expect(r(409, #"{"code":"window_over","message":"m"}"#) == .refused(message: "m", used: false))
        #expect(r(404, #"{"code":"not_found","message":"m"}"#) == .refused(message: "m", used: false))
        #expect(r(403, "") == .unsupported); #expect(r(404, "") == .unsupported)
        Localization.$override.withValue(.en) { #expect(r(500, "") == .refused(message: "That did not go through. Please try again.", used: false)) }
    }

    @Test func theLineUnderThePickerShowsOnlyForAnExperimentalLookAfterTheRefundWasUsedAndOnlyAFewTimes() {
        let c = RefundCaps(days: 14, used: used)
        #expect(ExperimentalRefundRules.showLine(experimental: true, caps: c, local: nil, seen: 0))
        #expect(!ExperimentalRefundRules.showLine(experimental: false, caps: c, local: nil, seen: 0))
        #expect(!ExperimentalRefundRules.showLine(experimental: true, caps: RefundCaps(days: 14, used: nil), local: nil, seen: 0))
        #expect(!ExperimentalRefundRules.showLine(experimental: true, caps: nil, local: used, seen: 0))
        #expect(ExperimentalRefundRules.showLine(experimental: true, caps: RefundCaps(days: 14, used: nil), local: used, seen: 0))
        #expect(!ExperimentalRefundRules.showLine(experimental: true, caps: c, local: nil, seen: ExperimentalRefundRules.lineShows))
    }

    @Test func englishWordsExactly() {
        Localization.$override.withValue(.en) {
            #expect(tr("xref.title") == "Not what you hoped for?")
            #expect(tr("xref.body") == "Cartoon is still experimental. We will give you the credits for this video back, one time.")
            #expect(tr("xref.action") == "Get my credits back")
            #expect(tr("xref.confirm_title", 3) == "Get 3 credits back?"); #expect(tr("xref.confirm_title", 1) == "Get 1 credit back?")
            #expect(tr("xref.confirm_body") == "This is a one-time courtesy for the experimental Cartoon style. Your video stays in your library. After this, Cartoon videos use credits like any other video.")
            #expect(tr("xref.confirm") == "Get my credits back"); #expect(tr("xref.keep") == "Keep as is")
            #expect(tr("xref.done", 3) == "Done. 3 credits are back in your balance. Thank you for trying Cartoon while we improve it.")
            #expect(tr("xref.done", 1) == "Done. 1 credit is back in your balance. Thank you for trying Cartoon while we improve it.")
            #expect(tr("xref.used", "1 Dec 2026") == "One-time Cartoon refund used on 1 Dec 2026.")
            #expect(tr("xref.line") == "You have used your one-time Cartoon refund. From here, Cartoon videos use credits like any other video. We keep improving it.")
        }
    }

    @Test func spanishWordsExactlyTheStyleIsAnimado() {
        Localization.$override.withValue(.es) {
            #expect(tr("xref.title") == "¿No salió como esperabas?")
            #expect(tr("xref.body") == "Animado todavía es experimental. Te devolvemos los créditos de este video, una sola vez.")
            #expect(tr("xref.action") == "Recuperar mis créditos")
            #expect(tr("xref.confirm_title", 3) == "¿Recuperar 3 créditos?"); #expect(tr("xref.confirm_title", 1) == "¿Recuperar 1 crédito?")
            #expect(tr("xref.confirm_body") == "Es un gesto de una sola vez por el estilo Animado, que es experimental. Tu video se queda en tu biblioteca. Después, los videos Animado usan créditos como cualquier otro video.")
            #expect(tr("xref.confirm") == "Recuperar mis créditos"); #expect(tr("xref.keep") == "Dejarlo así")
            #expect(tr("xref.done", 3) == "Listo. 3 créditos volvieron a tu saldo. Gracias por probar Animado mientras lo mejoramos.")
            #expect(tr("xref.done", 1) == "Listo. 1 crédito volvió a tu saldo. Gracias por probar Animado mientras lo mejoramos.")
            #expect(tr("xref.used", "1 dic 2026") == "Devolución única de Animado usada el 1 dic 2026.")
            #expect(tr("xref.line") == "Ya usaste tu devolución única de Animado. Desde ahora, los videos Animado usan créditos como cualquier otro video. Seguimos mejorándolo.")
        }
    }

    @Test func neverBlamesNeverSaysNoRefundsNoDashesAsPunctuation() throws {
        let banned = try NSRegularExpression(pattern: "[—–]| - |cost is on you|won't refund|will not refund|already know the quality|no refunds|no hay reembolsos|corre por tu cuenta|ya conoces la calidad", options: [.caseInsensitive])
        for lang in [AppLanguage.en, .es] {
            Localization.$override.withValue(lang) {
                let all = ["xref.title", "xref.body", "xref.action", "xref.confirm_body", "xref.confirm", "xref.keep", "xref.error", "xref.line"].map { tr($0) } + [tr("xref.used", "x")]
                    + (1...3).flatMap { [tr("xref.confirm_title", $0), tr("xref.done", $0)] }
                for w in all { #expect(banned.firstMatch(in: w, range: NSRange(w.startIndex..., in: w)) == nil, "\(w)") }
            }
        }
    }
}
