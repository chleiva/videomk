import Foundation
import Testing
@testable import VideoMKCore

// R252: Create is ONE flow (docs/CREATE_EXPERIENCE_DESIGN_2026-11-30.md, docs/IOS_CREATE_ONE_FLOW_2026-11-30.md). These mirror the Android tests of R245 and R249 (CreateAttachTest, QuoteTest): the counter, the status, the
// trailing action, the estimate, the pick note, the grid selection with Undo, the look gate flag, what is sendable, the quote and its state machine, the network rule.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }

private func photo(_ id: String, _ state: ItemState = .ready, seq: Int? = nil, origin: ItemOrigin = .phonePhoto) -> AttachedItem { AttachedItem(id: id, kind: .photo, origin: origin, state: state, seq: seq) }
private func video(_ id: String, _ state: ItemState = .ready, seconds: Double? = 14, seq: Int? = nil, origin: ItemOrigin = .phoneVideo) -> AttachedItem { AttachedItem(id: id, kind: .video, origin: origin, state: state, seconds: seconds, seq: seq) }

@Suite struct CreateAttachRulesTests {
    @Test func oneCounterSaysPhotosAndVideosTogetherInEnglishAndSpanish() {
        func text(_ p: Int, _ v: Int) -> String? { CreateAttach.counterText(.init(photos: p, videos: v)) }
        #expect(text(0, 0) == nil)
        #expect(text(1, 0) == "1 photo" && text(75, 0) == "75 photos" && text(0, 22) == "22 videos" && text(0, 1) == "1 video")
        #expect(text(75, 22) == "75 photos · 22 videos")
        spanish { #expect(text(75, 22) == "75 fotos · 22 videos" && text(1, 1) == "1 foto · 1 video") }
        #expect(CreateAttach.counts([photo("a"), video("b"), photo("c")]) == .init(photos: 2, videos: 1))
    }

    @Test func theCounterSwitchesToNOfMFromNinetyPercentOfTheCapAndSaysFullAtTheCapNeverWithoutTheServersNumber() {
        #expect(CreateAttach.capText(total: 449, cap: 500) == nil && CreateAttach.capText(total: 450, cap: 500) == "450 of 500")
        #expect(CreateAttach.capText(total: 500, cap: 500) == "500 of 500 · Full")
        #expect(CreateAttach.capText(total: 500, cap: nil) == nil && CreateAttach.capText(total: 5, cap: 0) == nil)
        #expect(CreateAttach.capText(total: 27, cap: 30) == "27 of 30")
        spanish { #expect(CreateAttach.capText(total: 500, cap: 500) == "500 de 500 · Lleno") }
    }

    @Test func atMostOneStatusAtATimeInTheOrderOfWhatCanBeActedOn() {
        #expect(CreateAttach.status([photo("a"), video("b")]) == .none)
        let going: [AttachedItem] = [photo("a"), photo("b", .sending(percent: -1)), photo("c", .waiting), video("d", .sending(percent: 50))]
        #expect(CreateAttach.status(going) == .uploading(percent: 37), "one of four is up, the video is half: (100 + 50) / 4, never more than one status")
        let mixed: [AttachedItem] = going + [photo("e", .failed(canRetry: true))]
        #expect(CreateAttach.status(mixed) == .failed(count: 1), "what did not upload comes before what is on its way")
        #expect(CreateAttach.status(mixed + [photo("f", .held(wifi: false))]) == .failed(count: 1))
        #expect(CreateAttach.status(mixed + [photo("f", .held(wifi: true))]) == .waitingWifi, "the one that has a button first")
        #expect(CreateAttach.status([photo("a", .held(wifi: false))]) == .waitingConnection)
        #expect(CreateAttach.status([photo("a")], preparingDone: 12, preparingTotal: 40) == .preparing(done: 12, total: 40))
        #expect(CreateAttach.status([photo("a", .sending(percent: -1))], preparingDone: 1, preparingTotal: 3) == .uploading(percent: 0))
    }

    @Test func theStatusWordsAreInBothLanguages() {
        #expect(CreateAttach.Status.uploading(percent: 61).text == "Uploading 61%" && CreateAttach.Status.waitingWifi.text == "Waiting for Wi-Fi" && CreateAttach.Status.waitingConnection.text == "Waiting for connection")
        #expect(CreateAttach.Status.failed(count: 2).text == "2 didn't upload" && CreateAttach.Status.failed(count: 1).text == "1 didn't upload" && CreateAttach.Status.preparing(done: 3, total: 40).text == "Preparing 3 of 40")
        spanish {
            #expect(CreateAttach.Status.uploading(percent: 61).text == "Subiendo 61%" && CreateAttach.Status.waitingWifi.text == "Esperando Wi-Fi" && CreateAttach.Status.waitingConnection.text == "Esperando conexión")
            #expect(CreateAttach.Status.failed(count: 1).text == "1 no se subió" && CreateAttach.Status.failed(count: 2).text == "2 no se subieron")
            #expect(CreateAttach.trailingTitle(.useMobileData) == "Usar tus datos" && CreateAttach.trailingTitle(.tryAgain) == "Reintentar")
        }
        #expect(CreateAttach.trailingTitle(.useMobileData) == "Use mobile data" && CreateAttach.trailingTitle(.tryAgain) == "Try again" && CreateAttach.trailingTitle(.none) == nil)
    }

    @Test func theTrailingActionIsUseMobileDataThenTryAgainThenTrimWithExactlyOneVideoNeverTwo() {
        #expect(CreateAttach.trailing([photo("a", .held(wifi: true)), photo("b", .failed(canRetry: true))]) == .useMobileData)
        #expect(CreateAttach.trailing([photo("a", .failed(canRetry: true)), video("v")], trimmable: { _ in true }) == .tryAgain)
        #expect(CreateAttach.trailing([photo("a", .failed(canRetry: false))]) == .none, "a file that is gone cannot be retried")
        #expect(CreateAttach.trailing([photo("a"), video("v")], trimmable: { _ in true }) == .trim)
        #expect(CreateAttach.trailing([video("v"), video("w")], trimmable: { _ in true }) == .none && CreateAttach.trailing([video("v")]) == .none)
    }

    @Test func aTileIsReadByVoiceOverWithItsKindLengthAndState() {
        #expect(CreateAttach.describe(photo("a"), index: 2, total: 97) == "Photo 3 of 97")
        #expect(CreateAttach.describe(video("v", .sending(percent: 72), seconds: 14), index: 0, total: 97) == "Video, 14 seconds, uploading 72 percent")
        #expect(CreateAttach.describe(video("v", .failed(canRetry: true), seconds: 20), index: 0, total: 3) == "Video, 20 seconds, did not upload. Double tap to try again")
        #expect(CreateAttach.describe(video("v", .failed(canRetry: false), seconds: nil), index: 0, total: 3) == "Video, did not upload")
        #expect(CreateAttach.describe(photo("a", .held(wifi: true)), index: 0, total: 5) == "Photo 1 of 5, waiting for Wi-Fi")
        #expect(CreateAttach.describe(photo("a", .held(wifi: false)), index: 0, total: 5) == "Photo 1 of 5, waiting for connection")
        #expect(CreateAttach.describe(photo("a", .waiting), index: 0, total: 5, selected: true) == "Photo 1 of 5, waiting its turn, selected")
        #expect(CreateAttach.describe(photo("a"), index: 2, total: 97, selected: false) == "Photo 3 of 97, not selected")
        spanish { #expect(CreateAttach.describe(photo("a"), index: 2, total: 97, selected: true) == "Foto 3 de 97, seleccionado") }
    }

    @Test func theItemsKeepTheTrueOrderOfAttachingAcrossKinds() {
        let list = [photo("p3", seq: 3), video("v1", seq: 1), photo("p0", seq: 0), video("v2", seq: 2), photo("late"), photo("later")]
        #expect(CreateAttach.inAttachOrder(list).map(\.id) == ["p0", "v1", "v2", "p3", "late", "later"], "items with no place come last, in arrival order")
    }

    @Test func theEstimateFollowsTheRoundingTableOneValueHiddenUnderThreeMinutes() {
        func line(_ s: Double?) -> String? { CreateAttach.estimateLine(maxSeconds: s) }
        #expect(line(nil) == nil && line(0) == nil && line(179) == nil && line(.nan) == nil)
        #expect(line(180) == "Takes about 3 min. You can leave the app.")
        #expect(line(181) == "Takes about 4 min. You can leave the app." && line(420) == "Takes about 7 min. You can leave the app." && line(600) == "Takes about 10 min. You can leave the app.")
        #expect(line(601) == "Takes about 15 min. You can leave the app." && line(1380) == "Takes about 25 min. You can leave the app." && line(3500) == "Takes about 60 min. You can leave the app." || line(3500) == "Takes about 1 h. You can leave the app.")
        #expect(CreateAttach.estimate(maxSeconds: 3600) == .hours(1, 0) && CreateAttach.estimate(maxSeconds: 3601) == .hours(1, 15) && CreateAttach.estimate(maxSeconds: 7200) == .hours(2, 0))
        #expect(line(4500) == "Takes about 1 h 15 min. You can leave the app." && line(7200) == "Takes about 2 h. You can leave the app.")
        spanish { #expect(line(4500) == "Tarda unos 1 h 15 min. Puedes salir de la app." && line(420) == "Tarda unos 7 min. Puedes salir de la app.") }
    }

    @Test func threeExamplesTypeThemselvesInOnlyWhileMediaIsAttachedAndTheFieldIsEmpty() {
        #expect(CreateAttach.showMediaExamples(mediaAttached: true, textEmpty: true, typing: false, listening: false, locked: false))
        for off in [(false, true, false, false, false), (true, false, false, false, false), (true, true, true, false, false), (true, true, false, true, false), (true, true, false, false, true)] {
            #expect(!CreateAttach.showMediaExamples(mediaAttached: off.0, textEmpty: off.1, typing: off.2, listening: off.3, locked: off.4))
        }
        #expect(CreateAttach.exampleKeys.count == 3)
        #expect(CreateAttach.exampleKeys.map { tr($0) } == ["Tell the story of our trip", "Cartoon friends react to my videos", "The best moments, with music"])
        spanish { #expect(CreateAttach.exampleKeys.map { tr($0) }.first == "Cuenta la historia de nuestro viaje") }
        #expect(!CreateAttach.exampleKeys.map { tr($0) }.contains { $0.lowercased().contains("summar") })
    }

    @Test func aPickThatDoesNotFitSaysTheRealCapOnceAndTheSystemsOwnNumberIsNeverACap() {
        #expect(CreateAttach.pickNote(picked: 150, room: 120, platformMax: 0, cap: 500) == "Added 120. 500 is the most in one video.", "acceptance 9: 150 picked, room for 120")
        #expect(CreateAttach.pickNote(picked: 40, room: 25, platformMax: 0, cap: 30, planName: "free") == "Your Free plan allows 30 in one video.")
        #expect(CreateAttach.pickNote(picked: 100, room: 400, platformMax: 100, cap: 500) == "Added 100. Add more any time.", "a system that stops at its own maximum with room left")
        #expect(CreateAttach.pickNote(picked: 60, room: 400, platformMax: 100, cap: 500) == nil && CreateAttach.pickNote(picked: 3, room: 400, platformMax: 0, cap: 500) == nil)
        spanish { #expect(CreateAttach.pickNote(picked: 150, room: 120, platformMax: 0, cap: 500) == "Se agregaron 120. 500 es el máximo en un video.") }
    }

    @Test func theGridFiltersByKindWithCounts() {
        let list = [photo("a"), photo("b"), video("c"), photo("d"), video("e")]
        #expect(CreateAttach.filter(list, .all).count == 5 && CreateAttach.filter(list, .photos).map(\.id) == ["a", "b", "d"] && CreateAttach.filter(list, .videos).map(\.id) == ["c", "e"])
        #expect(CreateAttach.filterTitle(.all, count: 97) == "All 97" && CreateAttach.filterTitle(.photos, count: 75) == "Photos 75" && CreateAttach.filterTitle(.videos, count: 22) == "Videos 22")
        spanish { #expect(CreateAttach.filterTitle(.all, count: 97) == "Todo 97" && CreateAttach.filterTitle(.photos, count: 75) == "Fotos 75") }
        #expect(CreateAttach.gridColumns(accessibilitySize: false) == 4 && CreateAttach.gridColumns(accessibilitySize: true) == 3)
    }

    @Test func selectionStartsWithSelectATapTogglesSelectAllTakesTheFilterAndDoneEndsIt() {
        var s = GridSelection()
        #expect(!s.active && s.count == 0)
        s.begin(); #expect(s.active)
        s.toggle("a"); s.toggle("b"); #expect(s.selected == ["a", "b"])
        s.toggle("a"); #expect(s.selected == ["b"] && !s.contains("a"))
        s.selectAll(["x", "y", "z"]); #expect(s.selected == ["x", "y", "z"] && s.allSelected(["x", "y", "z"]) && !s.allSelected(["x", "q"]) && !s.allSelected([]))
        s.prune(alive: ["y"]); #expect(s.selected == ["y"])
        s.done(); #expect(!s.active && s.count == 0)
        var tap = GridSelection(); tap.toggle("m"); #expect(tap.active, "a touch-and-hold or a first tap starts it")
    }

    @Test func undoPutsTheRemovedItemsBackWhereTheyWereEvenAfterTheListChanged() {
        let list = ["a", "b", "c", "d", "e", "f"]
        let removed: [(Int, String)] = [(1, "b"), (4, "e")]
        let after = list.enumerated().filter { i, _ in !removed.contains { $0.0 == i } }.map(\.element)
        #expect(after == ["a", "c", "d", "f"] && reinsert(after, removed) == list)
        #expect(reinsert(["a"], [(5, "z"), (0, "y")]) == ["y", "a", "z"], "an old place past the end is clamped")
        #expect(reinsert([String](), [(2, "q")]) == ["q"])
    }
}

@Suite struct LookGateFlagTests {
    @Test func capabilitiesCarryLooksWithMediaTopLevelOrInsideLooksAndAnOlderServerHasNeither() throws {
        let looksJSON = #""looks":{"look":{"param":"look","options":[{"id":"auto","label":"Auto","with_photos":true},{"id":"whiteboard","label":"Whiteboard","with_photos":false}]}}"#
        func caps(_ extra: String, inside: Bool = false) throws -> CreateCapabilities {
            let looks = inside ? looksJSON.replacingOccurrences(of: #""looks":{"#, with: #""looks":{"looks_with_media":true,"#) : looksJSON
            return try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{"aspects":[{"id":"16:9","label":"Landscape","ready":true}],\#(looks)\#(extra)}"#.utf8))
        }
        #expect(try caps("").looksWithMedia == false)
        #expect(try caps(#","looks_with_media":true"#).looksWithMedia && (try caps(#","looks_with_media":true"#)).looks?.withMedia == true)
        #expect(try caps("", inside: true).looksWithMedia)
        #expect(try caps(#","looks_with_media":"yes""#).looksWithMedia == false, "anything but a real true is false")
    }

    @Test func mediaRestrictsLooksOnlyUntilTheServerSaysLooksWithMediaAndAPresentationAlwaysDoes() {
        var looks = LookCapabilities.fake
        let photos = LookRules.Attached(photos: true)
        #expect(LookRules.tiles(looks, attached: photos).map(\.blocked) == [nil, nil, .photos, .photos], "today: Whiteboard and Cartoon are dimmed with photos")
        #expect(LookRules.normalized(LookChoice(look: "cartoon"), caps: looks, attached: photos).reset == .photos)
        looks.withMedia = true
        #expect(LookRules.tiles(looks, attached: photos).map(\.blocked) == [nil, nil, nil, nil], "every style stays selectable with media")
        #expect(LookRules.normalized(LookChoice(look: "cartoon"), caps: looks, attached: photos) == (LookChoice(look: "cartoon"), nil), "a chosen look is never reset")
        #expect(LookRules.select("cartoon", in: LookChoice(), caps: looks, attached: photos) == LookChoice(look: "cartoon"))
        #expect(LookRules.tiles(looks, attached: .init(photos: true, deck: true)).map(\.blocked) == [nil, nil, .deck, .deck], "a presentation still restricts")
    }

    @Test func aLookChosenBeforeAttachingSurvivesAttachingAndRemoving() {
        var caps = CreateCapabilities.fallback.withLooks(.fake).withLooksWithMedia()
        var form = CreateForm()
        form.selectLook("cartoon", caps: caps, attached: .nothing)
        #expect(form.lookChoice.look == "cartoon")
        #expect(form.reconcileLook(caps, attached: .init(photos: true)) == nil && form.lookChoice.look == "cartoon", "attaching changes nothing")
        #expect(form.reconcileLook(caps, attached: .nothing) == nil && form.lookChoice.look == "cartoon", "removing changes nothing")
        caps = caps.withLooksWithMedia(false)
        #expect(form.reconcileLook(caps, attached: .init(photos: true)) != nil && form.lookChoice.look == LookChoice.auto, "an older server still resets, as it always did")
    }
}

@Suite struct SendableWithMediaTests {
    @Test func theWordsAreOptionalWithMediaAndOnlyATooLongOneIsRefused() {
        let ok = "A video about my trip to the mountains"
        #expect(Brief.sendable("", hasMedia: true) && Brief.sendable("hi", hasMedia: true) && Brief.sendable(ok, hasMedia: true))
        #expect(!Brief.sendable(String(repeating: "x", count: Brief.maxLength + 1), hasMedia: true))
        #expect(!Brief.sendable("", hasMedia: false) && !Brief.sendable("hi", hasMedia: false) && Brief.sendable(ok, hasMedia: false))
    }

    @Test func createIsActiveWithMediaAndNoDescriptionAndInactiveWithNeither() {
        let o = CreateOptions(minutes: 1)
        let withMedia = ComposerPlan.status(text: "", balance: 40, options: o, hasMedia: true)
        #expect(withMedia.canSend && withMedia.kind == .ready, "acceptance 4")
        let short = ComposerPlan.status(text: "hi", balance: 40, options: o, hasMedia: true)
        #expect(short.canSend && short.kind != .tooShort, "no \"add a few more words\" with media")
        let none = ComposerPlan.status(text: "", balance: 40, options: o, hasMedia: false)
        #expect(!none.canSend && none.kind == .price)
        #expect(!ComposerPlan.status(text: "hi", balance: 40, options: o, hasMedia: false).canSend)
    }

    @Test func theServersOnePriceReplacesThePhonesNumberWhenKnown() {
        let o = CreateOptions(minutes: 3)
        #expect(o.credits == 3)
        let s = ComposerPlan.status(text: "A video about my trip to the mountains", balance: 6, options: o, price: 9)
        #expect(s.kind == .notAffordable && !s.canSend, "the balance is held against the server's 9, not the phone's 3")
        #expect(ComposerPlan.status(text: "A video about my trip to the mountains", balance: 6, options: o, price: 5).canSend)
    }
}

// MARK: the quote

private let quoteJSON = #"""
{"credits":8,"balance":40,"enough":true,"unlimited":false,"minutes":3,"model":"v1","credit_scale":1,
 "eta_seconds":{"low":300,"high":450},"capacity":{"fits_all":false,"photos_fit":25,"clips_fit":4,"would_leave_out":72,"suggested_minutes":5},
 "limits":{"max_total":30,"plan":"free","max_minutes":1.5},"attachments":{"photos":75,"videos":22,"not_ready":["a","b"]},
 "allowed":false,"issues":[{"code":"plan_photos","message":"Pro lets you use up to 200","plan":"free","limit":{"photos_per_video":30},"can_upgrade":true}],
 "price_token":"q1.abc.def"}
"""#

private func result(_ json: String = quoteJSON) -> QuoteResult { QuoteResult(data: Data(json.utf8))! }
private func price(_ r: QuoteResult?, loading: Bool = false, failed: Bool = false, caps: CreateCapabilities = CreateCapabilities.fallback.withQuote(), local: Int = 3) -> QuoteRules.Price {
    QuoteRules.price(caps: caps, view: QuoteView(result: r, loading: loading, failed: failed), local: local)
}

@Suite struct QuoteRulesTests {
    @Test func theAnswerIsReadFieldByFieldTheNumberTheBalanceTheTimeTheFitTheLimitsAndTheToken() {
        let r = result()
        #expect(r.credits == 8 && r.balance == 40 && r.enough == true && !r.unlimited && r.minutes == 3 && r.model == "v1" && r.creditScale == 1)
        #expect(r.etaLowSeconds == 300 && r.etaHighSeconds == 450)
        #expect(r.capacity == QuoteCapacity(fitsAll: false, photosFit: 25, clipsFit: 4, wouldLeaveOut: 72, suggestedMinutes: 5))
        #expect(r.limits == QuoteLimits(maxTotal: 30, plan: "free", maxMinutes: 1.5) && r.notReady == 2 && !r.allowed)
        #expect(r.issues == [QuoteIssue(code: "plan_photos", message: "Pro lets you use up to 200", plan: "free", maxItems: 30, canUpgrade: true)] && r.priceToken == "q1.abc.def")
    }

    @Test func aThinOrOddAnswerNeverBreaksTheScreen() {
        #expect(QuoteResult(data: Data(#"{"credits":2}"#.utf8))?.etaHighSeconds == nil && QuoteResult(data: Data(#"{"credits":2}"#.utf8))?.capacity == nil)
        #expect(QuoteResult(data: Data(#"{"credits":2}"#.utf8))?.allowed == true && QuoteResult(data: Data(#"{"credits":2,"price_token":""}"#.utf8))?.priceToken == nil)
        #expect(QuoteResult(data: Data(#"{"balance":2}"#.utf8)) == nil, "no credits is no quote: the screen falls back to the phone's own price")
        #expect(QuoteResult(data: Data(#"{"credits":-1}"#.utf8)) == nil && QuoteResult(data: Data("not json".utf8)) == nil)
        #expect(QuoteResult(data: Data(#"{"credits":"7","eta_seconds":{"high":"90"},"capacity":{"suggested_minutes":null}}"#.utf8))?.credits == 7)
    }

    @Test func capabilitiesCarryTheQuoteFlagAndThePricingBlockAndAnOlderServerHasNeither() throws {
        let base = #""aspects":[{"id":"16:9","label":"Landscape","ready":true}]"#
        let old = try JSONDecoder().decode(CreateCapabilities.self, from: Data("{\(base)}".utf8))
        #expect(!old.quote && old.pricing == nil)
        let new = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{\#(base),"quote":true,"pricing":{"model":"v2","credit_scale":10,"quote_required":true,"quote_path":"/videos/quote/","token_ttl_s":600,"show":"credits"}}"#.utf8))
        #expect(new.quote && new.pricing == PricingCaps(model: "v2", creditScale: 10, quoteRequired: true, quotePath: "videos/quote", tokenTTLSeconds: 600))
        let thin = try JSONDecoder().decode(CreateCapabilities.self, from: Data(#"{\#(base),"quote":true,"pricing":{}}"#.utf8))
        #expect(thin.pricing == PricingCaps() && thin.pricing?.quoteRequired == false)
    }

    @Test func theRequestCarriesTheLengthTheResolutionMyMediaIdsReadyVideosAndTheDeclaredRestNothingElse() throws {
        var o = CreateOptions(minutes: 2, resolution: "1080p")
        let q = QuoteRules.inputs(options: o, libraryIDs: ["L1", "L2"], libraryChoices: ["L1": LibraryChoice(start: 0, sound: true), "gone": LibraryChoice()], readyClipIDs: ["c1"], phonePhotos: 75, pendingVideoSeconds: [4, nil, 99], usedSeconds: 15)
        let j = q.json
        #expect(Set(j.keys) == ["target_minutes", "resolution", "library_media", "video_assets", "declared"])
        #expect(j["target_minutes"] as? Double == 2 && j["resolution"] as? String == "1080p" && j["video_assets"] as? [String] == ["c1"])
        let lib = try #require(j["library_media"] as? [Any])
        #expect(lib.count == 2 && (lib[0] as? [String: Any])?["id"] as? String == "L1" && lib[1] as? String == "L2", "a choice is sent only for an id that is in the request")
        let declared = try #require(j["declared"] as? [String: Any])
        #expect(declared["photos"] as? Int == 75 && declared["videos"] as? [Double] == [4, 15, 15], "a video is declared at most the seconds that are used; an unknown length counts as used")
        #expect(Set(QuoteRules.inputs(options: o, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 15).json.keys) == ["target_minutes", "resolution"])
        o.lookChoice = LookChoice(look: "cartoon")
        #expect(QuoteRules.inputs(options: o, libraryIDs: [], libraryChoices: [:], readyClipIDs: [], phonePhotos: 0, pendingVideoSeconds: [], usedSeconds: 15).json["style"] as? String == "cartoon", "the look is for the time only")
    }

    @Test func withoutTheQuoteThePriceIsThePhonesOwnWithItTheServersAndAFailureFallsBackSilently() {
        let off = CreateCapabilities.fallback
        #expect(price(nil, caps: off) == QuoteRules.Price(credits: 3, fromServer: false, pending: false, needsRetry: false, result: nil))
        #expect(price(result()).credits == 8 && price(result()).fromServer && !price(result()).needsRetry)
        #expect(price(nil, loading: true).credits == 3 && price(nil, loading: true).pending, "v1: the same number while the first answer comes, nothing flickers")
        #expect(price(result(), loading: true).credits == 8 && price(result(), loading: true).pending, "the last good answer stays while the next is on its way")
        let failed = price(result(), failed: true)
        #expect(failed.credits == 3 && !failed.fromServer && !failed.needsRetry, "a failure never shows the old number and falls back silently")
    }

    @Test func whereTheServerNeedsItsQuoteThereIsNoPhoneNumberThreeDotsWhileItComesTheHonestRetryWhenItCannot() {
        let required = CreateCapabilities.fallback.withQuote(PricingCaps(model: "v2", creditScale: 10, quoteRequired: true))
        #expect(price(nil, loading: true, caps: required) == QuoteRules.Price(credits: nil, fromServer: false, pending: true, needsRetry: false, result: nil))
        #expect(price(nil, caps: required).credits == nil)
        let failed = price(nil, failed: true, caps: required)
        #expect(failed.credits == nil && failed.needsRetry && failed.blocksCreate)
        #expect(price(result(), caps: required).credits == 8 && !price(result(), caps: required).blocksCreate)
    }

    @Test func enoughCreditsComesFromTheServersOwnAnswerTheWalletIsTheFallback() {
        #expect(QuoteRules.enough(price(result()), localBalance: 1, localCredits: 8) == true, "the server's own enough wins")
        var r = result(); r = QuoteResult(credits: 8, balance: 5, enough: nil)
        #expect(QuoteRules.enough(price(r), localBalance: 99, localCredits: 8) == false, "no enough: its own balance against its own credits")
        #expect(QuoteRules.enough(price(QuoteResult(credits: 8)), localBalance: 99, localCredits: 8) == true)
        #expect(QuoteRules.enough(price(nil, caps: .fallback), localBalance: 2, localCredits: 3) == false && QuoteRules.enough(price(nil, caps: .fallback), localBalance: nil, localCredits: 3) == nil)
    }

    @Test func theTimeLineIsMadeFromEtaHighNeverTheOptimisticEnd() {
        #expect(QuoteRules.etaSeconds(price(result())) == 450 && QuoteRules.etaSeconds(price(nil)) == nil)
        #expect(CreateAttach.estimateLine(maxSeconds: QuoteRules.etaSeconds(price(result()))) == "Takes about 8 min. You can leave the app.")
        #expect(CreateAttach.estimateLine(maxSeconds: QuoteRules.etaSeconds(price(QuoteResult(credits: 1, etaHighSeconds: 150)))) == nil)
    }

    @Test func theFitLineShowsOnlyWhenSomethingWouldBeLeftOutWithItsSuggestedLengthWhenThePlanMakesIt() {
        let all: (Double) -> Bool = { _ in true }
        #expect(QuoteRules.fit(price(result()), minutes: 2, dismissedFor: nil, lengthAllowed: all) == .tooMuch(forMinutes: 2, useMinutes: 5))
        #expect(QuoteRules.fit(price(result()), minutes: 2, dismissedFor: nil, lengthAllowed: { $0 <= 3 }) == .tooMuch(forMinutes: 2, useMinutes: nil), "the line is still true; its button is not offered")
        #expect(QuoteRules.fit(price(result()), minutes: 2, dismissedFor: 2, lengthAllowed: all) == .none, "once per length choice")
        #expect(QuoteRules.fit(price(result()), minutes: 3, dismissedFor: 2, lengthAllowed: all) != .none)
        #expect(QuoteRules.fit(price(QuoteResult(credits: 1, capacity: QuoteCapacity(fitsAll: true))), minutes: 2, dismissedFor: nil, lengthAllowed: all) == .none)
        #expect(QuoteRules.fit(price(QuoteResult(credits: 1)), minutes: 2, dismissedFor: nil, lengthAllowed: all) == .none && QuoteRules.fit(price(nil), minutes: 2, dismissedFor: nil, lengthAllowed: all) == .none)
        #expect(QuoteRules.fitText(forMinutes: 2) == "That's a lot for 2 min. Some won't make it in." && QuoteRules.fitUseLabel(6) == "Use 6 min")
        spanish { #expect(QuoteRules.fitText(forMinutes: 2) == "Es mucho para 2 min. Parte no cabrá." && QuoteRules.fitUseLabel(6) == "Usar 6 min") }
    }

    @Test func limitsComeFromTheQuoteThePlansItemCountInTheSpecsWordsOtherLimitsInTheServersThenTheBalance() {
        #expect(QuoteRules.limit(price(result()), balanceLocal: nil) == .planItems(plan: "free", max: 30, canUpgrade: true))
        #expect(QuoteRules.limitText(.planItems(plan: "free", max: 30, canUpgrade: true)) == "Your Free plan allows 30 in one video.")
        spanish { #expect(QuoteRules.limitText(.planItems(plan: "free", max: 30, canUpgrade: false)) == "Tu plan Free permite 30 en un video.") }
        let length = QuoteResult(credits: 5, issues: [QuoteIssue(code: "plan_length", message: "Free makes videos up to 1:30.", canUpgrade: false)])
        #expect(QuoteRules.limit(price(length), balanceLocal: nil) == .message("Free makes videos up to 1:30.", canUpgrade: false))
        let poor = QuoteResult(credits: 12, balance: 5, enough: false)
        #expect(QuoteRules.limit(price(poor), balanceLocal: nil) == .credits(needed: 12, have: 5) && QuoteRules.limitText(.credits(needed: 12, have: 5)) == "You need 12 credits and have 5.")
        spanish { #expect(QuoteRules.limitText(.credits(needed: 12, have: 5)) == "Necesitas 12 créditos y tienes 5.") }
        #expect(QuoteRules.limit(price(QuoteResult(credits: 1, balance: 9, enough: true)), balanceLocal: nil) == .none && QuoteRules.limit(price(nil), balanceLocal: nil) == .none)
        #expect(QuoteRules.limit(price(nil, caps: .fallback), balanceLocal: 0) == .none, "without the quote nothing here speaks")
    }

    @Test func theCreditsWordsFollowTheServersScaleAndModelAndTheLengthMenuToo() {
        #expect(QuoteRules.explainer(nil) == .standard && QuoteRules.explainer(PricingCaps()) == .standard)
        #expect(QuoteRules.explainer(PricingCaps(model: "v1", creditScale: 10)) == .scaled(10) && QuoteRules.explainer(PricingCaps(model: "v2")) == .perAttachment)
        #expect(tr("cx.cost.scaled", 10) == "Each video uses credits. The exact number depends on its length, look and quality, and you see it before you start: you only pay when you say go.")   // owner decision 4 Dec 2026: no credits-per-minute rate
        let v1 = CreateCapabilities.fallback, scaled = v1.withQuote(PricingCaps(creditScale: 10)), v2 = v1.withQuote(PricingCaps(model: "v2"))
        #expect(QuoteRules.lengthRowCredits(caps: v1, localCredits: 3, attached: true) == 3 && QuoteRules.lengthRowCredits(caps: scaled, localCredits: 3, attached: true) == 30)
        #expect(QuoteRules.lengthRowCredits(caps: v2, localCredits: 3, attached: true) == nil && QuoteRules.lengthRowCredits(caps: v2, localCredits: 3, attached: false) == 3)
    }
}

// MARK: the state machine

private actor FetchLog {
    var asked: [QuoteInputs] = []
    var waiters: [CheckedContinuation<QuoteResult, Error>] = []
    func ask(_ i: QuoteInputs) async throws -> QuoteResult { asked.append(i); return try await withCheckedThrowingContinuation { waiters.append($0) } }
    func answer(_ n: Int, _ r: QuoteResult) { if n < waiters.count { waiters[n].resume(returning: r) } }
    func fail(_ n: Int) { if n < waiters.count { waiters[n].resume(throwing: APIError.network) } }
    var count: Int { asked.count }
    func list() -> [QuoteInputs] { asked }
}

private func qi(_ minutes: Double, photos: Int = 0) -> QuoteInputs { QuoteInputs(minutes: minutes, resolution: "1080p", declaredPhotos: photos) }
@MainActor private func settleQuote(_ done: () async -> Bool) async { for _ in 0..<400 where !(await done()) { try? await Task.sleep(for: .milliseconds(5)) } }

@MainActor @Suite struct QuoteControllerTests {
    private func machine(_ log: FetchLog, changes: Box = Box()) -> QuoteController {
        QuoteController(debounce: .milliseconds(10), wait: { try await Task.sleep(for: $0) }, fetch: { try await log.ask($0) }, onChange: { changes.views.append($0) })
    }
    final class Box { var views: [QuoteView] = [] }

    @Test func aBurstOfChangesAsksOnceAfterTheLastOne() async {
        let log = FetchLog(); let q = machine(log)
        q.ask(qi(1)); q.ask(qi(2)); q.ask(qi(3))
        await settleQuote { await log.count >= 1 }
        try? await Task.sleep(for: .milliseconds(60))
        let asked1 = await log.list(); let n1 = await log.count
        #expect(n1 == 1 && q.calls == 1 && asked1.first == qi(3))
        #expect(q.view.loading)
        await log.answer(0, QuoteResult(credits: 3))
        await settleQuote { q.view.result != nil }
        #expect(q.view.result?.credits == 3 && !q.view.loading && !q.view.failed)
    }

    @Test func theSameQuestionAsksNothingAndAnAnswerToAnOldQuestionIsNeverShown() async {
        let log = FetchLog(); let q = machine(log)
        q.ask(qi(1)); await settleQuote { await log.count == 1 }
        q.ask(qi(1)); try? await Task.sleep(for: .milliseconds(40))
        let nSame = await log.count
        #expect(nSame == 1, "equal inputs are the same question")
        q.ask(qi(2)); await settleQuote { await log.count == 2 }
        await log.answer(0, QuoteResult(credits: 1))     // the answer to the OLD question arrives late
        try? await Task.sleep(for: .milliseconds(40))
        #expect(q.view.result == nil, "never shown")
        await log.answer(1, QuoteResult(credits: 2))
        await settleQuote { q.view.result != nil }
        #expect(q.view.result?.credits == 2)
    }

    @Test func theLastGoodAnswerStaysWhileTheNextIsOnItsWayAndAFailureSaysFailedThenRefreshAsksAtOnce() async {
        let log = FetchLog(); let q = machine(log)
        q.ask(qi(1)); await settleQuote { await log.count == 1 }; await log.answer(0, QuoteResult(credits: 1)); await settleQuote { q.view.result != nil }
        q.ask(qi(2))
        #expect(q.view.result?.credits == 1 && q.view.loading, "the old answer stays on screen")
        await settleQuote { await log.count == 2 }; await log.fail(1)
        await settleQuote { q.view.failed }
        #expect(q.view.failed && !q.view.loading, "no retry loop")
        q.refresh(); await settleQuote { await log.count == 3 }
        let asked3 = await log.list(); let n3 = await log.count
        #expect(n3 == 3 && asked3.last == qi(2) && q.view.loading && !q.view.failed, "the same question, at once (no debounce)")
        await log.answer(2, QuoteResult(credits: 2)); await settleQuote { q.view.result?.credits == 2 }
        #expect(q.view.result?.credits == 2)
    }

    @Test func switchingTheQuoteOffForgetsTheAnswerAndCancelsWhatWasOnItsWay() async {
        let log = FetchLog(); let q = machine(log)
        q.ask(qi(1)); await settleQuote { await log.count == 1 }; await log.answer(0, QuoteResult(credits: 1)); await settleQuote { q.view.result != nil }
        q.ask(nil)
        #expect(q.view == QuoteView())
        q.ask(qi(5)); q.ask(nil)
        try? await Task.sleep(for: .milliseconds(60))
        let nOff = await log.count
        #expect(nOff == 1, "asked, then switched off before the quiet time ended: nothing was sent")
    }
}

// MARK: Create with the price token, and the quote call

extension CoreTests {
    @Test func theQuoteIsOnePostToVideosQuoteWithTheBodyAboveAndItsAnswerIsTheContracts() async throws {
        nonisolated(unsafe) var path = "", body: [String: Any] = [:]
        StubProtocol.handler = { req in path = req.url?.path ?? ""; body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (200, Data(quoteJSON.utf8)) }
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        let r = try await api.quote(QuoteInputs(minutes: 3, resolution: "1080p", declaredPhotos: 75, declaredVideos: [4]))
        #expect(path.hasSuffix("/users/user-1/videos/quote") && body["target_minutes"] as? Double == 3 && (body["declared"] as? [String: Any])?["photos"] as? Int == 75)
        #expect(r.credits == 8 && r.priceToken == "q1.abc.def")
        _ = try await api.quote(QuoteInputs(minutes: 1, resolution: "720p"), path: "videos/quote2")
        #expect(path.hasSuffix("/videos/quote2"), "the path is the server's `quote_path`")
    }

    @Test func everyQuoteFailureIsAnErrorTheScreenFallsBackFromAMissingRouteARefusalAHiccup() async {
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        for code in [404, 400, 500, 429] {
            StubProtocol.handler = { _ in (code, Data(#"{"message":"x"}"#.utf8)) }
            await #expect(throws: (any Error).self) { _ = try await api.quote(QuoteInputs(minutes: 1, resolution: "1080p")) }
        }
        StubProtocol.handler = { _ in (200, Data(#"{"nothing":1}"#.utf8)) }
        await #expect(throws: APIError.server) { _ = try await api.quote(QuoteInputs(minutes: 1, resolution: "1080p")) }
    }

    @Test func createSendsThePriceTokenAndReadsA409PriceChangedAsTheNewPriceNotAnErrorToShow() async throws {
        nonisolated(unsafe) var body: [String: Any] = [:]
        StubProtocol.handler = { req in body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (202, Data(#"{"video_id":"abc"}"#.utf8)) }
        let api = APIClient(config: config, auth: FixedAuth(), session: stubSession())
        _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r", priceToken: "q1.abc.def")
        #expect(body["price_token"] as? String == "q1.abc.def")
        _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r2")
        #expect(body["price_token"] == nil, "without a token the server charges the price at that moment, as for a released app")
        _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r3", priceToken: String(repeating: "x", count: 601))
        #expect(body["price_token"] == nil, "only a real token is sent")
        StubProtocol.handler = { _ in (409, Data(#"{"code":"price_changed","credits":9,"quoted":8,"reason":"changed"}"#.utf8)) }
        await #expect(throws: APIError.priceChanged(credits: 9)) { _ = try await api.startVideo(prompt: "A day out with the family", clientRequestID: "r4", priceToken: "q1.abc.def") }
        // R340: never "The price is now N credits", and never a terminal ("Didn't finish") verdict: the request is reviewed again silently
        #expect(!APIError.priceChanged(credits: 9).message.contains("9") && !APIError.priceChanged(credits: 9).message.lowercased().contains("price"))
        #expect(QueueVerdict.of(.priceChanged(credits: 9), uploading: false) == .priceChanged)
    }

    @Test func aQueuedCreateKeepsItsTokenAndTheIdsOfPhotosThatWentUpAtAttach() async throws {
        let store = MemoryCreateQueueStore()
        let transport = RecordingTransport()
        let runner = CreateQueueRunner(store: store, transport: transport, owner: { "me" })
        let job = QueuedCreate(id: "job1", brief: "A day out", options: CreateOptions(), priceToken: "q1.t")
        _ = try await runner.enqueue(job, photos: [Data([1]), Data([2]), Data([3])], metas: [], serverIDs: ["up-1", nil, "up-3"])
        let r = await runner.run("job1")
        guard case .accepted = r else { Issue.record("expected accepted, got \(r)"); return }
        #expect(transport.uploadedKeys.count == 1, "only the photo that was not up is sent again")
        #expect(transport.mediaSent == ["up-1", "new-0", "up-3"] && transport.tokenSent == "q1.t")
    }
}

private final class RecordingTransport: CreateQueueTransport, @unchecked Sendable {
    private let lock = NSLock()
    private var keys: [String] = [], media: [String] = [], token: String?
    var uploadedKeys: [String] { lock.withLock { keys } }
    var mediaSent: [String] { lock.withLock { media } }
    var tokenSent: String? { lock.withLock { token } }
    func uploadPhoto(key: String, data: Data, waiting: @escaping @Sendable () -> Void) async throws -> String { lock.withLock { keys.append(key); return "new-\(keys.count - 1)" } }
    func startVideo(_ job: QueuedCreate, media: [String], mediaMeta: [String: PhotoMeta]) async throws -> StartedVideo { lock.withLock { self.media = media; token = job.priceToken }; return StartedVideo(videoID: "v1") }
}
