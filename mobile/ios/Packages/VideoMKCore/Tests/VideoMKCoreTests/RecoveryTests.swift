import Foundation
import Testing
@testable import VideoMKCore

private func json(_ s: String) -> Data { Data(s.utf8) }
private func item(_ s: String) throws -> VideoItem { try JSONDecoder().decode(VideoItem.self, from: json(s)) }
private func inSpanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private let now = Date(timeIntervalSince1970: 1_790_000_000)
private func iso(_ ago: TimeInterval) -> String { ISO8601DateFormatter().string(from: now.addingTimeInterval(-ago)) }

@Suite struct RecoveryDecodingTests {
    @Test func theNewFieldsAreReadFromAFailedItem() throws {
        let v = try item(#"{"video_id":"v1","status":"FAILED","title_or_preview":"Why octopuses are so clever","charged":false,"requested_minutes":3,"requested_aspect":"9:16","resumable":true,"failed_stage":"finishing","resumes_left":2,"can_retry":true}"#)
        #expect(v.titleOrPreview == "Why octopuses are so clever" && v.charged == false && v.requestedMinutes == 3 && v.requestedAspect == "9:16")
        #expect(v.resumable == true && v.failedStage == .finishing && v.resumesLeft == 2 && v.canRetry == true)
    }

    @Test func anOlderServerOmitsThemAll() throws {
        let v = try item(#"{"video_id":"v1","status":"FAILED","title":"Bees"}"#)
        #expect(v.titleOrPreview == nil && v.charged == nil && v.requestedMinutes == nil && v.requestedAspect == nil)
        #expect(v.resumable == nil && v.failedStage == nil && v.resumesLeft == nil)
    }

    @Test func aWrongTypeOrUnknownWordNeverFailsTheVideo() throws {
        let v = try item(#"{"video_id":"v1","status":"FAILED","title_or_preview":"  ","charged":"no","requested_minutes":"3","requested_aspect":7,"resumable":"yes","failed_stage":"cooling","resumes_left":"x"}"#)
        #expect(v.titleOrPreview == nil && v.charged == nil && v.requestedMinutes == nil && v.requestedAspect == nil)
        #expect(v.resumable == nil && v.failedStage == nil && v.resumesLeft == nil)
        #expect(v.id == "v1" && v.status == .failed)
        #expect(try item(#"{"video_id":"v2","status":"FAILED","requested_minutes":0}"#).requestedMinutes == nil)
    }

    @Test func eachFailedStageIsKnown() throws {
        for (word, stage) in [("planning", FailedStage.planning), ("producing", .producing), ("finishing", .finishing)] {
            #expect(try item(#"{"video_id":"v","status":"FAILED","failed_stage":"\#(word)"}"#).failedStage == stage)
        }
    }

    @Test func aChangedFieldCountsAsAVisibleChange() throws {
        let a = try item(#"{"video_id":"v1","status":"FAILED","resumable":true,"failed_stage":"finishing"}"#)
        let b = try item(#"{"video_id":"v1","status":"FAILED","resumable":false,"failed_stage":"finishing"}"#)
        #expect(a.visiblyEqual(a) && !a.visiblyEqual(b))
    }

    @Test func capabilitiesSayWhetherRecoveryIsOn() throws {
        let on = try JSONDecoder().decode(CreateCapabilities.self, from: json(#"{"aspects":[],"resolutions":[],"platforms":[],"video_recovery":{"available":true,"max_resumes":3}}"#))
        let off = try JSONDecoder().decode(CreateCapabilities.self, from: json(#"{"aspects":[],"resolutions":[],"platforms":[],"video_recovery":{"available":false}}"#))
        let old = try JSONDecoder().decode(CreateCapabilities.self, from: json(#"{"aspects":[],"resolutions":[],"platforms":[]}"#))
        let bad = try JSONDecoder().decode(CreateCapabilities.self, from: json(#"{"aspects":[],"resolutions":[],"platforms":[],"video_recovery":"yes"}"#))
        #expect(on.videoRecovery == VideoRecoveryCapabilities(available: true, maxResumes: 3))
        #expect(off.videoRecovery?.available == false && old.videoRecovery == nil && bad.videoRecovery == nil)
    }
}

@Suite struct ResumeResultTests {
    @Test func startedAndAlreadyRunning() throws {
        #expect(try ResumeRules.result(status: 202, body: json(#"{"message":"resumed","video_id":"v1","status":"ASSETS_CREATION","resumes":1,"resumes_left":2,"failed_stage":"producing"}"#)) == .resumed(resumesLeft: 2))
        #expect(try ResumeRules.result(status: 202, body: Data()) == .resumed(resumesLeft: nil))
        #expect(try ResumeRules.result(status: 200, body: json(#"{"message":"already running","video_id":"v1"}"#)) == .alreadyRunning)
    }

    @Test func cannotContinueCarriesTheServersWords() throws {
        #expect(try ResumeRules.result(status: 409, body: json(#"{"code":"not_resumable","message":"Nothing to continue from."}"#)) == .cannotContinue(message: "Nothing to continue from.", friendly: false))
        #expect(try ResumeRules.result(status: 409, body: json(#"{"code":"resume_limit","message":"Continued 3 times."}"#)) == .cannotContinue(message: "Continued 3 times.", friendly: false))
    }

    @Test func otherRefusalsAreShownAndTheListIsReadAgain() throws {
        #expect(try ResumeRules.result(status: 409, body: json(#"{"code":"not_failed","message":"It is running."}"#)) == .refused(code: "not_failed", message: "It is running.", friendly: false))
        #expect(try ResumeRules.result(status: 404, body: json(#"{"code":"not_found","message":"No such video."}"#)) == .refused(code: "not_found", message: "No such video.", friendly: false))
        #expect(try ResumeRules.result(status: 409, body: Data()) == .refused(code: "refused", message: tr("err.server"), friendly: false))
    }

    @Test func aServerWithoutTheRouteIsUnsupported() throws {
        #expect(try ResumeRules.result(status: 403, body: json(#"{"message":"Missing Authentication Token"}"#)) == .unsupported)
        #expect(try ResumeRules.result(status: 404, body: Data()) == .unsupported)
    }

    @Test func sessionAndMaintenanceAreThrown() {
        #expect(throws: APIError.unauthorized) { try ResumeRules.result(status: 401, body: Data()) }
        #expect(throws: APIError.server) { try ResumeRules.result(status: 503, body: json(#"{"message":"maintenance"}"#)) }
        #expect(throws: APIError.server) { try ResumeRules.result(status: 500, body: Data()) }
    }
}

@Suite struct FailedCardPresentationTests {
    private func failed(stage: String?, resumable: Bool?, charged: Bool?, canRetry: Bool = true, extra: String = "") throws -> VideoItem {
        var f = #"{"video_id":"v1","status":"FAILED","can_retry":\#(canRetry),"title_or_preview":"Why octopuses are so clever","requested_minutes":3,"requested_aspect":"16:9","created_at":"\#(iso(3 * 3600))""#
        if let stage { f += #","failed_stage":"\#(stage)""# }
        if let resumable { f += #","resumable":\#(resumable)"# }
        if let charged { f += #","charged":\#(charged)"# }
        return try item(f + extra + "}")
    }

    @Test func whatStoppedIsSaidInPlainWordsForEachStage() throws {
        let want: [(String?, String)] = [("planning", "Writing the story didn’t work"), ("producing", "Making the scenes didn’t work"), ("finishing", "Finishing the video didn’t work"), (nil, "This video didn’t finish")]
        for (stage, line) in want {
            #expect(FailedCardPresentation.make(try failed(stage: stage, resumable: true, charged: false), recoveryAvailable: true, now: now).whatStopped == line)
        }
    }

    @Test func everyStageResumableChargedCombination() throws {
        for stage in ["planning", "producing", "finishing", nil] as [String?] {
            for resumable in [true, false] {
                for charged in [false, true, nil] as [Bool?] {
                    let p = FailedCardPresentation.make(try failed(stage: stage, resumable: resumable, charged: charged), recoveryAvailable: true, now: now)
                    #expect(p.primary == (resumable ? .resume : .startAgain))
                    #expect(p.primaryLabelKey == (resumable ? "failed.resume" : "failed.start_again"))
                    #expect(p.primarySubKey == (resumable ? "failed.resume_sub" : "failed.start_again_sub"))
                    #expect(p.chargedLine == (charged == false ? "You weren’t charged." : charged == nil ? tr("videos.no_credits_were_used") : nil))
                    #expect(p.title == "Why octopuses are so clever")
                }
            }
        }
    }

    @Test func theButtonsSayWhatTheyDo() throws {
        let c = FailedCardPresentation.make(try failed(stage: "finishing", resumable: true, charged: false), recoveryAvailable: true, now: now)
        #expect(c.primaryLabel == "Continue from where it stopped" && c.primarySub == "Uses what is already made. No new charge.")
        let s = FailedCardPresentation.make(try failed(stage: "planning", resumable: false, charged: false), recoveryAvailable: true, now: now)
        #expect(s.primaryLabel == "Start again" && s.primarySub?.contains("credits") == true)
    }

    @Test func spanishWords() throws {
        inSpanish {
            let c = FailedCardPresentation.make((try? failed(stage: "finishing", resumable: true, charged: false))!, recoveryAvailable: true, now: now)
            #expect(c.primaryLabel == "Continuar desde donde se quedó" && c.primarySub == "Usa lo que ya está hecho. Sin nuevo cargo.")
            #expect(c.whatStopped == "No se pudo terminar el video" && c.chargedLine == "No se te cobró.")
            let s = FailedCardPresentation.make((try? failed(stage: "planning", resumable: false, charged: false))!, recoveryAvailable: true, now: now)
            #expect(s.primaryLabel == "Empezar de nuevo" && s.whatStopped == "No se pudo escribir la historia")
            #expect(FailedCardPresentation.make((try? failed(stage: "producing", resumable: false, charged: true))!, recoveryAvailable: true, now: now).whatStopped == "No se pudieron crear las escenas")
        }
    }

    @Test func anOlderServerKeepsTheOldTryAgain() throws {
        // recovery off: `resumable` is ignored, never Continue; the old words
        let p = FailedCardPresentation.make(try failed(stage: "finishing", resumable: true, charged: nil), recoveryAvailable: false, now: now)
        #expect(p.primary == .startAgain && p.primaryLabelKey == "common.try_again" && p.primarySubKey == nil && p.primaryLabel == "Try again")
        // and with nothing new in the item at all
        let old = FailedCardPresentation.make(try item(#"{"video_id":"v","status":"FAILED","title":"Bees"}"#), recoveryAvailable: false, now: now)
        #expect(old.title == "Bees" && old.primary == .startAgain && old.whatStopped == "This video didn’t finish" && old.chargedLine == tr("videos.no_credits_were_used"))
    }

    @Test func noRetryOfferedWhenTheServerSaysNo() throws {
        let p = FailedCardPresentation.make(try failed(stage: "planning", resumable: false, charged: false, canRetry: false), recoveryAvailable: true, now: now)
        #expect(p.primary == .none && p.primaryLabel == nil)
        // but a video that can continue still offers Continue
        #expect(FailedCardPresentation.make(try failed(stage: "finishing", resumable: true, charged: false, canRetry: false), recoveryAvailable: true, now: now).primary == .resume)
    }

    @Test func aRefusedContinueOrNoContinuesLeftOffersStartAgain() throws {
        let v = try failed(stage: "finishing", resumable: true, charged: false)
        #expect(FailedCardPresentation.make(v, recoveryAvailable: true, resumeRefused: true, now: now).primary == .startAgain)
        let none = try failed(stage: "finishing", resumable: true, charged: false, extra: #","resumes_left":0"#)
        #expect(FailedCardPresentation.make(none, recoveryAvailable: true, now: now).primary == .startAgain)
        let some = try failed(stage: "finishing", resumable: true, charged: false, extra: #","resumes_left":1"#)
        #expect(FailedCardPresentation.make(some, recoveryAvailable: true, now: now).primary == .resume)
    }

    @Test func chipsSayLengthShapeAndWhen() throws {
        let p = FailedCardPresentation.make(try failed(stage: "finishing", resumable: true, charged: false), recoveryAvailable: true, now: now)
        #expect(p.chips.count == 3 && p.chips[0] == "3 min" && p.chips[1] == "Landscape 16:9" && p.chips[2].contains("3") && p.chips[2].contains("ago"))
        inSpanish {
            let es = FailedCardPresentation.make((try? failed(stage: "finishing", resumable: true, charged: false))!, recoveryAvailable: true, now: now)
            #expect(es.chips[1] == "Horizontal 16:9" && es.chips[2].contains("hace"))
        }
    }

    @Test func lengthPrefersTheRealDurationThenTheRequestedMinutes() throws {
        #expect(VideoCardInfo.make(try item(#"{"video_id":"v","status":"COMPLETE","duration_s":62,"requested_minutes":3}"#), now: now).chips == ["1 min"])
        #expect(VideoCardInfo.make(try item(#"{"video_id":"v","status":"FAILED","duration_s":30}"#), now: now).chips == ["30 s"])
        #expect(VideoCardInfo.make(try item(#"{"video_id":"v","status":"FAILED","requested_minutes":0.75,"requested_aspect":"9:16"}"#), now: now).chips == ["45 s", "Vertical 9:16"])
        // nothing known: no chips, nothing invented
        #expect(VideoCardInfo.make(try item(#"{"video_id":"v","status":"FAILED"}"#), now: now).chips.isEmpty)
        // what the phone remembers asking for, only when the server did not say
        #expect(VideoCardInfo.make(try item(#"{"video_id":"v","status":"FAILED"}"#), localMinutes: 2, now: now).chips == ["2 min"])
        #expect(VideoCardInfo.make(try item(#"{"video_id":"v","status":"FAILED","requested_minutes":5}"#), localMinutes: 2, now: now).chips == ["5 min"])
    }

    @Test func shapeNamesAndAnUnknownShape() {
        #expect(VideoCardInfo.shapeChip("9:16") == "Vertical 9:16" && VideoCardInfo.shapeChip("1:1") == "Square 1:1" && VideoCardInfo.shapeChip("4:5") == "Portrait 4:5")
        #expect(VideoCardInfo.shapeChip("21:9") == "21:9" && VideoCardInfo.shapeChip(nil) == nil && VideoCardInfo.shapeChip("") == nil)
    }

    @Test func theTitleIsNeverUntitledVideo() throws {
        let untitled = tr("video.untitled")
        // the preview wins, then the title, then the person's own words on the phone, then "Your video"
        #expect(VideoCardInfo.title(of: try item(#"{"video_id":"v","status":"FAILED","title_or_preview":"A calm tour of Lisbon","title":"Lisbon"}"#)) == "A calm tour of Lisbon")
        #expect(VideoCardInfo.title(of: try item(#"{"video_id":"v","status":"FAILED","title":"Lisbon"}"#)) == "Lisbon")
        #expect(VideoCardInfo.title(of: try item(#"{"video_id":"v","status":"FAILED"}"#), localBrief: "  A calm tour\nof Lisbon ") == "A calm tour of Lisbon")
        #expect(VideoCardInfo.title(of: try item(#"{"video_id":"v","status":"FAILED"}"#)) == "Your video")
        #expect(VideoCardInfo.title(of: try item(#"{"video_id":"v","status":"FAILED","title":""}"#)) != untitled)
        inSpanish { #expect(VideoCardInfo.title(of: (try? item(#"{"video_id":"v","status":"FAILED"}"#))!) == "Tu video") }
    }

    @Test func aLongRequestIsCutAtAWordWithAnEllipsis() {
        let text = String(repeating: "lighthouse keeper ", count: 12)
        let p = VideoCardInfo.preview(text)
        #expect(p.hasSuffix("…") && p.count <= 81 && !p.contains("  ") && !p.dropLast().hasSuffix(" "))
        #expect(VideoCardInfo.preview("Short one") == "Short one")
    }

    @Test func aVideoBeingMadeShowsItsPreviewAndFacts() throws {
        let running = try item(#"{"video_id":"v","status":"ASSETS_CREATION","title_or_preview":"A calm tour of the old town in Lisbon","requested_minutes":2,"requested_aspect":"16:9","created_at":"\#(iso(300))"}"#)
        let info = VideoCardInfo.make(running, now: now)
        #expect(running.status.isRunning && info.title == "A calm tour of the old town in Lisbon" && info.chips.count == 3 && info.chips[0] == "2 min")
    }

    @Test func spokenLineHasTheWholeStory() throws {
        let p = FailedCardPresentation.make(try failed(stage: "producing", resumable: true, charged: false), recoveryAvailable: true, now: now)
        #expect(p.spoken == "Why octopuses are so clever. Making the scenes didn’t work. You weren’t charged.")
    }
}

@Suite(.serialized) struct ResumeRouteTests {
    final class Stub: URLProtocol, @unchecked Sendable {
        nonisolated(unsafe) static var seen: [String] = []
        nonisolated(unsafe) static var status = 202
        nonisolated(unsafe) static var body = #"{"message":"resumed","resumes_left":2}"#
        override class func canInit(with request: URLRequest) -> Bool { true }
        override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
        override func startLoading() {
            Self.seen.append("\(request.httpMethod ?? "") \(request.url?.path ?? "") \(request.value(forHTTPHeaderField: "X-Locale") ?? "-") \(request.httpBody?.count ?? 0)")
            client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: Self.status, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: Data(Self.body.utf8))
            client?.urlProtocolDidFinishLoading(self)
        }
        override func stopLoading() {}
    }
    struct Auth: AuthorizationProviding { func authorization() async throws -> (idToken: String, userID: String) { ("t", "u1") } }

    @Test func postsToTheResumeRouteWithNoBodyAndTheLocale() async throws {
        Stub.seen = []; Stub.status = 202; Stub.body = #"{"message":"resumed","resumes_left":2}"#
        let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [Stub.self]
        let api = APIClient(config: AppConfig(apiBase: URL(string: "https://platform.test/prod")!, authDomain: URL(string: "https://auth.test")!, clientID: "cid"), auth: Auth(), session: URLSession(configuration: c))
        #expect(try await api.resumeVideo(videoID: "v1") == .resumed(resumesLeft: 2))
        #expect(Stub.seen.count == 1 && Stub.seen[0].hasPrefix("POST /prod/users/u1/videos/v1/resume ") && Stub.seen[0].hasSuffix(" 0"), "\(Stub.seen)")
        Stub.status = 409; Stub.body = #"{"code":"resume_limit","message":"Continued 3 times."}"#
        #expect(try await api.resumeVideo(videoID: "v1") == .cannotContinue(message: "Continued 3 times.", friendly: false))
    }
}
