import Foundation
import Testing
@testable import VideoMKCore

private func json(_ s: String) -> Data { Data(s.utf8) }
private func item(_ s: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: json(s)) }
private func inSpanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private let now = Date(timeIntervalSince1970: 1_790_000_000)

/// R199, the client side of the non-retryable failures contract: a failed video carries `can_retry`, `retry_kind` (try_again | continue | edit | none) and a friendly `user_message`.
/// The card offers exactly one action for each kind, only Remove for none, shows the friendly sentence instead of the generic one, never shows raw server text, and an older server
/// (none of the three fields) keeps today's behaviour. A retry refused with a friendly sentence says it and hides the action.
@Suite struct RetryContractTests {
    private func failed(_ extra: String = "") throws -> VideoItem {
        try item(#"{"video_id":"v1","status":"FAILED","title_or_preview":"Why octopuses are so clever","charged":false,"failed_stage":"producing","resumable":true,"can_retry":true\#(extra)}"#)
    }
    private func card(_ v: VideoItem, recovery: Bool = true, refused: Bool = false) -> FailedCardPresentation {
        FailedCardPresentation.make(v, recoveryAvailable: recovery, resumeRefused: false, localBrief: nil, localMinutes: nil, now: now, retryRefused: refused)
    }

    // MARK: decoding

    @Test func theThreeFieldsAreRead() throws {
        let v = try failed(#","retry_kind":"continue","user_message":"  The last part did not finish.  ""#)
        #expect(v.retryKind == .continue && v.userMessage == "The last part did not finish.")
        for (word, kind) in [("try_again", RetryKind.tryAgain), ("continue", .continue), ("edit", .edit), ("none", RetryKind.none)] { #expect(try failed(#","retry_kind":"\#(word)""#).retryKind == kind) }
        #expect(try item(#"{"video_id":"v","status":"FAILED","can_retry":false}"#).canRetry == false)
    }

    @Test func anOlderServerSendsNoneOfThem() throws {
        let v = try item(#"{"video_id":"v1","status":"FAILED","title":"Bees"}"#)
        #expect(v.retryKind == nil && v.userMessage == nil && !v.gateFailed)
    }

    @Test func aWordTheAppDoesNotKnowMeansNothingIsOfferedAWrongTypeMeansNotSaid() throws {
        #expect(try failed(#","retry_kind":"reboot""#).retryKind == RetryKind.none)
        #expect(try failed(#","retry_kind":7"#).retryKind == nil && (try failed(#","retry_kind":"""#).retryKind) == nil)
        #expect(try failed(#","user_message":"  ""#).userMessage == nil && (try failed(#","user_message":4"#).userMessage) == nil)
    }

    // MARK: one action for each kind

    @Test func tryAgainOffersTryAgainAndNothingElse() throws {
        let p = card(try failed(#","retry_kind":"try_again""#))
        #expect(p.primary == .startAgain && p.primaryLabel == "Try again" && p.primarySub == nil)
    }

    @Test func continueOffersContinueFromWhereItStopped() throws {
        let p = card(try failed(#","retry_kind":"continue""#), recovery: false)      // the capability does not matter: the server named the action
        #expect(p.primary == .resume && p.primaryLabel == "Continue from where it stopped")
    }

    @Test func editOffersEditAndSendAgain() throws {
        let p = card(try failed(#","retry_kind":"edit""#))
        #expect(p.primary == .edit && p.primaryLabel == "Edit and send again" && p.primarySub == "Opens Create with your words")
    }

    @Test func noneOffersNothingButRemove() throws {
        let p = card(try failed(#","retry_kind":"none""#))
        #expect(p.primary == .none && p.primaryLabel == nil && p.primarySub == nil)
        // not Continue even though the video says it is resumable, not Try again even though can_retry is true
        #expect(card(try item(#"{"video_id":"v","status":"FAILED","resumable":true,"can_retry":true,"retry_kind":"none"}"#)).primary == .none)
    }

    @Test func canRetryFalseLeavesOnlyRemoveWhateverTheKindSays() throws {
        for kind in ["try_again", "continue", "edit"] { #expect(card(try item(#"{"video_id":"v","status":"FAILED","can_retry":false,"retry_kind":"\#(kind)"}"#)).primary == .none) }
    }

    @Test func anUnknownKindOffersNothing() throws { #expect(card(try failed(#","retry_kind":"surprise""#)).primary == .none) }

    @Test func aRefusedRetryHidesTheAction() throws {
        for kind in ["try_again", "continue", "edit"] { #expect(card(try failed(#","retry_kind":"\#(kind)""#), refused: true).primary == .none) }
    }

    // MARK: the words

    @Test func theFriendlySentenceReplacesTheGenericLine() throws {
        let p = card(try failed(#","retry_kind":"edit","user_message":"This request is not something we can make. Change it and try again.""#))
        #expect(p.whatStopped == "This request is not something we can make. Change it and try again.")
        #expect([p.whatStopped, p.chargedLine].compactMap { $0 } == [p.whatStopped, "You weren’t charged."])
        #expect(!p.spoken.contains("didn’t work"))
    }

    @Test func withoutTheSentenceTheGenericLineStaysNeverRawServerText() throws {
        let p = card(try failed(#","retry_kind":"try_again","reject_reason":"Traceback: KeyError 'plan_key'""#))
        #expect(p.whatStopped == "Making the scenes didn’t work" && !p.spoken.contains("Traceback"))
    }

    @Test func theSentenceComesAsTheServerWroteItTheButtonsInTheAppLanguage() throws {
        try inSpanish {
            let p = card(try failed(#","retry_kind":"continue","user_message":"La última parte no terminó.""#))
            #expect(p.whatStopped == "La última parte no terminó." && p.primaryLabel == "Continuar desde donde se quedó")
            #expect(card(try failed(#","retry_kind":"edit""#)).primaryLabel == "Editar y enviar de nuevo")
            #expect(card(try failed(#","retry_kind":"try_again""#)).primaryLabel == "Inténtalo de nuevo")
        }
    }

    @Test func theFirstVideoGateSaysTheFreeVideoIsBack() throws {
        let p = card(try item(#"{"video_id":"v","status":"FAILED","gate_failed":true,"charged":false,"resumable":false}"#))
        #expect(p.whatStopped == "We could not make this one good enough. Your free video is back, please try another idea.")
        inSpanish { #expect((try? card(item(#"{"video_id":"v","status":"FAILED","gate_failed":true}"#)).whatStopped.hasPrefix("No logramos")) == true) }
        #expect(card(try item(#"{"video_id":"v","status":"FAILED","gate_failed":true,"user_message":"The server’s own sentence wins"}"#)).whatStopped == "The server’s own sentence wins")
    }

    // MARK: an older server: as today

    @Test func noFieldsAtAllBehaveExactlyAsBefore() throws {
        let old = try item(#"{"video_id":"v1","status":"FAILED","can_retry":true,"resumable":true,"failed_stage":"finishing","charged":false}"#)
        #expect(card(old).primary == .resume && card(old).whatStopped == "Finishing the video didn’t work")
        #expect(card(old, recovery: false).primary == .startAgain)
        #expect(card(try item(#"{"video_id":"v1","status":"FAILED","can_retry":false}"#)).primary == .none)
    }

    // MARK: the answer to a retry

    private let friendly = #"{"code":"not_retryable","message":"internal: plan_key missing","user_message":"This one can’t be sent again. Edit it and send it as a new video."}"#

    @Test func a409Or422WithAFriendlySentenceIsShownNotTheRawTextAndEndsTheRetry() throws {
        for status in [409, 422] {
            #expect(try RetryRules.result(status: status, body: json(friendly)) == .refused(code: "not_retryable", message: "This one can’t be sent again. Edit it and send it as a new video.", friendly: true))
            #expect(try ResumeRules.result(status: status, body: json(friendly)) == .refused(code: "not_retryable", message: "This one can’t be sent again. Edit it and send it as a new video.", friendly: true))
        }
        #expect(try ResumeRules.result(status: 409, body: json(#"{"code":"resume_limit","user_message":"Nothing more to continue.","message":"raw"}"#)) == .cannotContinue(message: "Nothing more to continue.", friendly: true))
    }

    @Test func aRefusalWithoutTheFriendlySentenceKeepsTodaysBehaviour() throws {
        #expect(try RetryRules.result(status: 409, body: json(#"{"code":"not_failed","message":"It is running."}"#)) == .refused(code: "not_failed", message: "It is running.", friendly: false))
        #expect(try ResumeRules.result(status: 409, body: json(#"{"code":"resume_limit","message":"Continued 3 times."}"#)) == .cannotContinue(message: "Continued 3 times.", friendly: false))
        #expect(RetryRefusal.isFinal(userMessage: "  ") == false && RetryRefusal.isFinal(userMessage: nil) == false && RetryRefusal.isFinal(userMessage: "x"))
    }
}
