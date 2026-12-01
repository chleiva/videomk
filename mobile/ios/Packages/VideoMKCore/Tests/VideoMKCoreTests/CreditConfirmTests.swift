import Foundation
import Testing
@testable import VideoMKCore

// R340 (docs/CREDIT_CONFIRM_R340.md): the credits come from the first review. Parsing of the review's credits block, the countdown state machine, the brief request and answers, the queue's
// silent re-review after a 409, and the strings. Neutral invented fixtures only. USD 0: nothing here calls a server (URLProtocol stubs) or a model.

private func spanish<T>(_ body: () throws -> T) rethrows -> T { try Localization.$override.withValue(.es, operation: body) }
private func json(_ s: String) -> Any? { try? JSONSerialization.jsonObject(with: Data(s.utf8)) }

@Suite struct ReviewCreditsParsingTests {
    @Test func readsTheCreditsBlockAndTheTokenTheCreateCallTakes() {
        let c = ReviewCredits.parse(json(#"{"credits":9,"base_credits":7,"extra_scenes":{"credits":2,"base_credits":7,"refund_if_none":true},"balance":40,"enough":true,"unlimited":false,"price_token":"q1.abc.def"}"#))
        #expect(c == ReviewCredits(credits: 9, baseCredits: 7, extra: ExtraScenes(credits: 2, baseCredits: 7, refundIfNone: true), balance: 40, enough: true, unlimited: false, token: "q1.abc.def"))
        #expect(c?.isShort == false)
    }
    @Test func roundsUpAndTreatsAMissingTokenAsNone() {
        let c = ReviewCredits.parse(json(#"{"credits":2.2}"#))
        #expect(c?.credits == 3 && c?.token == nil && c?.extra == nil && c?.baseCredits == 3)
        #expect(ReviewCredits.parse(json(#"{"credits":2,"price_token":""}"#))?.token == nil)
    }
    @Test func aBlockWithoutUsableCreditsIsNothingToConfirm() {
        #expect(ReviewCredits.parse(nil) == nil && ReviewCredits.parse(json(#"{"balance":4}"#)) == nil && ReviewCredits.parse(json(#"{"credits":-1}"#)) == nil && ReviewCredits.parse(json(#"{"credits":"x"}"#)) == nil)
        #expect(ReviewCredits.parse(json(#"{"credits":true}"#)) == nil, "a JSON true is not the number 1")
    }
    @Test func extraScenesWithoutTheirOwnBaseDeriveIt() {
        let c = ReviewCredits.parse(json(#"{"credits":9,"extra_scenes":{"credits":2}}"#))
        #expect(c?.extra == ExtraScenes(credits: 2, baseCredits: 7, refundIfNone: false) && c?.baseCredits == 7)
        #expect(ReviewCredits.parse(json(#"{"credits":9,"extra_scenes":{"credits":0}}"#))?.extra == nil)
    }
    @Test func shortOnlyWhenTheServerSaysNotEnoughAndNeverForUnlimited() {
        #expect(ReviewCredits(credits: 9, balance: 4, enough: false).isShort)
        #expect(!ReviewCredits(credits: 9, balance: 4, enough: false, unlimited: true).isShort)
        #expect(!ReviewCredits(credits: 9).isShort)
    }
}

@Suite struct ConfirmCountdownTests {
    @Test func startsAtFiveSecondsAndEndsByItself() {
        var c = ConfirmCountdown()
        #expect(c.secondsLeft == 5 && c.drained == 1 && c.phase == .counting)
        c.tick(100); #expect(c.secondsLeft == 5, "5 until the first tenth is gone... and the whole second after it")
        c.tick(900); #expect(c.secondsLeft == 4)
        c.tick(3_999); #expect(c.secondsLeft == 1 && c.phase == .counting, "never 0 while it still runs")
        c.tick(1); #expect(c.phase == .started && c.why == .timer && c.secondsLeft == 0 && c.drained == 0)
    }
    @Test func theBarDrainsLinearly() {
        var c = ConfirmCountdown()
        c.tick(2_500); #expect(abs(c.drained - 0.5) < 1e-9)
    }
    @Test func pauseHoldsTheClockAndResumeGoesOn() {
        var c = ConfirmCountdown()
        c.tick(1_000); c.pause(); c.tick(60_000)
        #expect(c.phase == .paused && c.secondsLeft == 4)
        c.resume(); c.tick(4_000)
        #expect(c.phase == .started)
    }
    @Test func startNowNeedsNoWait() { var c = ConfirmCountdown(); c.startNow(); #expect(c.phase == .started && c.why == .now) }
    @Test func startNowWorksWhilePaused() { var c = ConfirmCountdown(); c.pause(); c.startNow(); #expect(c.phase == .started) }
    @Test func cancelEndsItAndNothingStartsAfterwards() {
        var c = ConfirmCountdown()
        c.cancel(); c.tick(10_000); c.startNow(); c.leftApp()
        #expect(c.phase == .cancelled && c.why == nil)
    }
    @Test func aLateCancelAfterStartIsANoOp() { var c = ConfirmCountdown(); c.startNow(); c.cancel(); #expect(c.phase == .started) }
    @Test func leavingTheAppStartsAtOnce() { var c = ConfirmCountdown(); c.tick(500); c.leftApp(); #expect(c.phase == .started && c.why == .left) }
    @Test func aScreenReaderGetsAtLeastTenSeconds() {
        #expect(ConfirmCountdown.seconds(assistive: false) == 5 && ConfirmCountdown.seconds(assistive: true) == 10 && ConfirmCountdown.seconds(assistive: true, base: 20) == 20)
        #expect(ConfirmCountdown(seconds: ConfirmCountdown.seconds(assistive: true)).secondsLeft == 10)
    }
    @Test func aNegativeTickChangesNothing() { var c = ConfirmCountdown(); c.tick(-500); #expect(c.secondsLeft == 5 && c.remainingMs == 5_000) }
    @Test func twoSilentReReviewsPerTapAtMost() { #expect(ReReviewBudget.allows(0) && ReReviewBudget.allows(1) && !ReReviewBudget.allows(2)) }
}

/// Its own stub (the shared one is rewritten by suites that run at the same time).
private final class ReviewStub: URLProtocol, @unchecked Sendable {
    nonisolated(unsafe) static var handler: (@Sendable (URLRequest) -> (Int, Data))?
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        let (code, data) = Self.handler?(request) ?? (500, Data())
        client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: [:])!, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}
private func reviewSession() -> URLSession { let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [ReviewStub.self]; return URLSession(configuration: c) }

@Suite(.serialized) struct ReviewAnswerTests {
    @Test func theBriefAnswerCarriesTheCreditsBlock() {
        let ok = BriefResponse.decode(Data(#"{"status":"ok","brief":{"tone":"calm"},"credits":{"credits":6,"enough":true,"balance":40,"price_token":"q1.t"}}"#.utf8))
        #expect(ok == .ok(brief: ["tone": "calm"], credits: ReviewCredits(credits: 6, balance: 40, enough: true, token: "q1.t")))
    }
    @Test func anOlderServerAnswersWithoutCredits() {
        #expect(BriefResponse.decode(Data(#"{"status":"ok","brief":{"tone":"calm"}}"#.utf8)) == .ok(brief: ["tone": "calm"], credits: nil))
    }
    @Test func needsCreditsIsItsOwnAnswerWithNeededAndBalance() {
        let r = BriefResponse.decode(Data(#"{"status":"needs_credits","message":"m","needed":9,"balance":4,"credits":{"credits":9,"enough":false,"balance":4}}"#.utf8))
        guard case .needsCredits(let needed, let balance, let credits)? = r else { Issue.record("expected needs_credits, got \(String(describing: r))"); return }
        #expect(needed == 9 && balance == 4 && credits?.isShort == true)
        #expect(BriefResponse.decode(Data(#"{"status":"needs_credits","credits":{"credits":9,"balance":2}}"#.utf8)) == .needsCredits(needed: 9, balance: 2, credits: ReviewCredits(credits: 9, balance: 2)))
        #expect(BriefResponse.decode(Data(#"{"status":"needs_credits"}"#.utf8)) == nil)
    }
    @Test func theCheckerTurnsThemIntoOutcomes() async {
        let ok = await CreateChecker(api: FakeCreateAPI(responses: [.ok(brief: ["a": "b"], credits: ReviewCredits(credits: 3, token: "q1.x"))])).check(BriefRequest(prompt: "A long enough prompt", options: CreateOptions(), mediaCount: 0))
        #expect(ok == .proceed(brief: ["a": "b"], credits: ReviewCredits(credits: 3, token: "q1.x")))
        let short = await CreateChecker(api: FakeCreateAPI(responses: [.needsCredits(needed: 9, balance: 4)])).check(BriefRequest(prompt: "A long enough prompt", options: CreateOptions(), mediaCount: 0))
        #expect(short == .needsCredits(needed: 9, balance: 4))
    }
    @Test func theBriefRequestAsksForCreditsWithTheQuoteBodyAndOnlyWhenAsked() async throws {
        nonisolated(unsafe) var body: [String: Any] = [:]
        ReviewStub.handler = { req in body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (200, Data(#"{"status":"ok","brief":{}}"#.utf8)) }
        let api = APIClient(config: config, auth: FixedAuth(), session: reviewSession())
        let ask = QuoteInputs(minutes: 1, resolution: "1080p", libraryIDs: ["lib1"], declaredPhotos: 2)
        var req = BriefRequest(prompt: "A long enough prompt", options: CreateOptions(), mediaCount: 2)
        _ = try await api.checkRequest(req)
        #expect(body["credits_for"] == nil && body["prompt"] as? String == "A long enough prompt", "a request that does not ask is sent as it always was")
        req.creditsFor = ask
        _ = try await api.checkRequest(req)
        #expect(NSDictionary(dictionary: body["credits_for"] as? [String: Any] ?? [:]).isEqual(to: ask.json), "credits_for is the quote's own body")
        #expect(body["media_count"] as? Int == 2)
    }
    @Test func coldOpenIsSentToTheReviewOnlyWhenOn() async throws {
        nonisolated(unsafe) var body: [String: Any] = [:]
        ReviewStub.handler = { req in body = (try? JSONSerialization.jsonObject(with: req.bodyData ?? Data()) as? [String: Any]) ?? [:]; return (200, Data(#"{"status":"ok","brief":{}}"#.utf8)) }
        let api = APIClient(config: config, auth: FixedAuth(), session: reviewSession())
        _ = try await api.checkRequest(BriefRequest(prompt: "A long enough prompt", options: CreateOptions(), mediaCount: 0))
        #expect((body["options"] as? [String: Any])?["cold_open"] == nil)
        _ = try await api.checkRequest(BriefRequest(prompt: "A long enough prompt", options: CreateOptions(coldOpen: false), mediaCount: 0))
        #expect((body["options"] as? [String: Any])?["cold_open"] == nil, "never sent as false")
        _ = try await api.checkRequest(BriefRequest(prompt: "A long enough prompt", options: CreateOptions(coldOpen: true), mediaCount: 0))
        #expect((body["options"] as? [String: Any])?["cold_open"] as? Bool == true)
    }
}

// MARK: the queue

private final class PriceTransport: CreateQueueTransport, @unchecked Sendable {
    private let lock = NSLock()
    private var priceErrors: Int
    private var refreshes: [PriceRefresh]
    private var _tokens: [String?] = [], _refreshCalls = 0
    init(priceErrors: Int, refreshes: [PriceRefresh]) { self.priceErrors = priceErrors; self.refreshes = refreshes }
    var tokens: [String?] { lock.withLock { _tokens } }
    var refreshCalls: Int { lock.withLock { _refreshCalls } }
    func uploadPhoto(key: String, data: Data, waiting: @escaping @Sendable () -> Void) async throws -> String { "m" }
    func startVideo(_ job: QueuedCreate, media: [String], mediaMeta: [String: PhotoMeta]) async throws -> StartedVideo {
        try lock.withLock {
            _tokens.append(job.priceToken)
            if priceErrors > 0 { priceErrors -= 1; throw APIError.priceChanged(credits: 9) }
            return StartedVideo(videoID: "v1")
        }
    }
    func refreshPrice(_ job: QueuedCreate, media: [String]) async -> PriceRefresh { lock.withLock { _refreshCalls += 1; return refreshes.isEmpty ? .unavailable : refreshes.removeFirst() } }
}

private final class Tell: @unchecked Sendable, CreateQueueNotifying {
    private let lock = NSLock(); private var _failed = 0
    var failed: Int { lock.withLock { _failed } }
    func sent(_ job: QueuedCreate) {}
    func couldNotSend(_ job: QueuedCreate) { lock.withLock { _failed += 1 } }
}

private func queued(token: String? = "q1.old", hold: Bool? = nil) -> QueuedCreate {
    var j = QueuedCreate(id: "req-0001", owner: "me", brief: "A walk around the old harbour at sunrise", options: CreateOptions(), priceToken: token, createdAt: Date(timeIntervalSince1970: 1_800_000_000))
    j.holdOnPriceChange = hold
    return j
}

@Suite struct QueuePriceChangedTests {
    @Test func aPriceChangedIsNeverTerminal() {
        if case .terminal = QueueVerdict.of(.priceChanged(credits: 9), uploading: false) { Issue.record("a 409 price_changed must never end the request as Didn't finish") }
        #expect(QueueVerdict.of(.priceChanged(credits: 9), uploading: true) == .priceChanged)
    }
    @Test func reReviewsOnceAndSendsAgainWithTheNewToken() async throws {
        let store = MemoryCreateQueueStore(), t = PriceTransport(priceErrors: 1, refreshes: [.token("q1.new")]), tell = Tell()
        let runner = CreateQueueRunner(store: store, transport: t, owner: { "me" }, replayDelay: .milliseconds(1), notifier: tell)
        try await runner.enqueue(queued(), photos: [], metas: [])
        guard case .accepted(let j) = await runner.run("req-0001") else { Issue.record("expected accepted"); return }
        #expect(t.tokens == ["q1.old", "q1.new"] && t.refreshCalls == 1 && j.priceToken == "q1.new" && j.priceAttempts == nil && tell.failed == 0)
    }
    @Test func aReviewThatCannotAnswerSendsWithoutATokenAsCreateAlwaysAllowed() async throws {
        let store = MemoryCreateQueueStore(), t = PriceTransport(priceErrors: 1, refreshes: [.unavailable])
        let runner = CreateQueueRunner(store: store, transport: t, owner: { "me" }, replayDelay: .milliseconds(1))
        try await runner.enqueue(queued(), photos: [], metas: [])
        guard case .accepted = await runner.run("req-0001") else { Issue.record("expected accepted"); return }
        #expect(t.tokens == ["q1.old", nil])
    }
    @Test func notEnoughCreditsIsANeedsCreditsCardNeverAFailureAndSendsNothingMore() async throws {
        let store = MemoryCreateQueueStore(), t = PriceTransport(priceErrors: 1, refreshes: [.needsCredits(needed: 9, balance: 4)]), tell = Tell()
        let runner = CreateQueueRunner(store: store, transport: t, owner: { "me" }, replayDelay: .milliseconds(1), notifier: tell)
        try await runner.enqueue(queued(), photos: [], metas: [])
        guard case .retry(let j, _) = await runner.run("req-0001") else { Issue.record("expected a wait"); return }
        #expect(j.status == .waiting && j.needsCredits == NeedsCredits(needed: 9, balance: 4) && tell.failed == 0)
        #expect(j.toPending().state == .needsCredits(needed: 9, balance: 4))
        if case .failed = j.toPending().state { Issue.record("never Didn't finish") }
        #expect(t.tokens.count == 1, "nothing was started")
        // credits arrive: the next run sends it and the card clears
        let t2 = PriceTransport(priceErrors: 0, refreshes: [])
        let again = CreateQueueRunner(store: store, transport: t2, owner: { "me" }, replayDelay: .milliseconds(1))
        guard case .accepted(let done) = await again.run("req-0001") else { Issue.record("expected accepted"); return }
        #expect(done.needsCredits == nil)
    }
    @Test func atMostTwoSilentAttemptsThenItWaitsAsWaitingToStart() async throws {
        let store = MemoryCreateQueueStore(), t = PriceTransport(priceErrors: 10, refreshes: [.token("q1.a"), .token("q1.b"), .token("q1.c")]), tell = Tell()
        let runner = CreateQueueRunner(store: store, transport: t, owner: { "me" }, replayDelay: .milliseconds(1), notifier: tell)
        try await runner.enqueue(queued(), photos: [], metas: [])
        guard case .retry(let j, let after) = await runner.run("req-0001") else { Issue.record("expected a wait"); return }
        #expect(t.refreshCalls == 2 && t.tokens.count == 3 && after > 0 && j.status == .waiting && tell.failed == 0)
        #expect(j.toPending().state == .waiting)
    }
    @Test func aHeldRequestHandsTheNewNumberBackToTheOpenCreateScreen() async throws {
        let store = MemoryCreateQueueStore(), t = PriceTransport(priceErrors: 1, refreshes: [.token("q1.new")]), tell = Tell()
        let runner = CreateQueueRunner(store: store, transport: t, owner: { "me" }, replayDelay: .milliseconds(1), notifier: tell)
        try await runner.enqueue(queued(hold: true), photos: [], metas: [])
        guard case .terminal(_, let e) = await runner.run("req-0001") else { Issue.record("expected the screen to take over"); return }
        #expect(e == .priceChanged(credits: 9) && t.refreshCalls == 0 && tell.failed == 0, "no silent send behind the screen, no failure notification")
    }
}

// MARK: strings

@Suite struct CreditConfirmStringsTests {
    private let keys = ["create.confirm.title", "create.confirm.starts_in", "create.confirm.paused", "create.confirm.cancel", "create.confirm.pause", "create.confirm.resume", "create.confirm.start_now",
                        "create.confirm.extra_refund", "create.confirm.short_body", "create.confirm.short_edit", "create.confirm.ready", "create.confirm.recheck_failed"]
    @Test func englishUsesCreditsWords() {
        #expect(tr("create.confirm.title", 9) == "This video will use 9 credits" && tr("create.confirm.title", 1) == "This video will use 1 credit")
        #expect(tr("create.confirm.starts_in", 5) == "Starts in 5 s" && tr("create.confirm.paused") == "Paused")
        #expect(tr("create.confirm.short_title", tr("credits.count", 9), 4) == "You need 9 credits and have 4")
        #expect(tr("create.confirm.extra", 7, 2) == "7 + 2 for extra scenes." && tr("create.confirm.extra_refund") == "Refunded if none are needed.")
    }
    @Test func spanishHasEveryString() {
        spanish {
            #expect(tr("create.confirm.title", 9) == "Este video usará 9 créditos" && tr("create.confirm.title", 1) == "Este video usará 1 crédito")
            #expect(tr("create.confirm.starts_in", 5) == "Empieza en 5 s" && tr("create.confirm.start_now") == "Empezar ya" && tr("create.confirm.cancel") == "Cancelar")
            #expect(tr("create.confirm.short_title", tr("credits.count", 9), 4) == "Necesitas 9 créditos y tienes 4")
            #expect(tr("create.confirm.extra", 7, 2) == "7 + 2 por escenas extra.")
        }
    }
    @Test func noPriceOrCostWordsInTheCopy() {
        for lang in [AppLanguage.en, AppLanguage.es] {
            Localization.$override.withValue(lang) {
                for k in keys { let t = tr(k, 3).lowercased(); #expect(!t.contains("price") && !t.contains("cost") && !t.contains("precio") && !t.contains("costo"), "\(k): \(t)") }
            }
        }
    }
    @Test func theOldPriceChangedLineIsGone() {
        #expect(tr("cx.price.changed", 9) != "The price is now 9 credits. Tap Create to go on.")
    }
}
