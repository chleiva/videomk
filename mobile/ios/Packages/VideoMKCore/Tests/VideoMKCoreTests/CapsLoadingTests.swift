import Foundation
import Testing
@testable import VideoMKCore

// R218 (29 Nov 2026): QA's capabilities Lambda could not start (an import error, HTTP 502) for about nine hours and the apps said "Check your connection". Android got the true reason, a quiet
// automatic retry and a line that ends by itself in R217; these tests pin the same behaviour on iOS without a phone, a network or a clock (the waits are scripted).

private let good = FakeCreateAPI.richCapabilities
private let kept = FakeCreateAPI.richCapabilities

/// The screen's side of the loader: what it was told, in order.
@MainActor private final class Screen {
    var caps = CreateCapabilities.fallback
    var phases: [CapsPhase] = []
    var problems: [CapsProblem?] = []
    var fresh = 0
    var waits: [Double] = []
    var onWait: (Double) -> Void = { _ in }
    var calls = 0
    var script: [() throws -> CreateCapabilities]
    var cache: CreateCapabilities?
    var firstTry = 0
    init(_ script: [() throws -> CreateCapabilities]) { self.script = script }

    func io() -> CapsLoaderIO {
        CapsLoaderIO(cached: { self.cache },
                     fetch: { self.calls += 1; let step = self.script.count > 1 ? self.script.removeFirst() : self.script[0]; return try step() },
                     hasAnswer: { self.caps.fromServer },
                     showCached: { self.caps = $0 },
                     apply: { self.caps = $0; self.fresh += 1 },
                     setState: { self.phases.append($0) },
                     setProblem: { self.problems.append($0) },
                     freshAnswers: { self.fresh },
                     firstTryDone: { self.firstTry += 1 })
    }

    func run(slow: [Double] = []) async {
        let loader = CapsLoader(slow: slow, wait: { self.waits.append($0); self.onWait($0) })
        await loader.load(io())
    }
}

@MainActor @Suite struct CapsLoadingTests {
    // MARK: what a failure means

    @Test func classifySaysWhatHappenedInsteadOfAlwaysBlamingTheConnection() {
        #expect(CapsLoading.classify(APIError.network) == .connection)
        #expect(CapsLoading.classify(URLError(.timedOut)) == .connection)
        #expect(CapsLoading.classify(AuthError.failed) == .connection)           // the token request did not come back: offline or the sign-in server is down
        #expect(CapsLoading.classify(APIError.server) == .server)               // HTTP 502 from a Lambda that could not start (QA, 2026-11-29): the person's Wi-Fi was fine
        #expect(CapsLoading.classify(APIError.quota("busy")) == .server)
        #expect(CapsLoading.classify(APIError.notFound) == .server)
        #expect(CapsLoading.classify(DecodingError.dataCorrupted(.init(codingPath: [], debugDescription: "x"))) == .server)     // a 200 whose body cannot be read
        #expect(CapsLoading.classify(APIError.unauthorized) == .signIn)          // APIClient already refreshed the token once and tried again
        #expect(CapsLoading.classify(AuthError.signedOut) == .signIn)
    }

    @Test func theLineIsTheTrueSentenceAndNeverBlamesTheConnectionForOurServer() {
        #expect(CapsNotice.make(phase: .failed, fromServer: false, problem: .connection)?.stringKey == "create.caps_failed")
        #expect(CapsNotice.make(phase: .failed, fromServer: true, problem: .connection)?.stringKey == "create.caps_failed_kept")
        #expect(CapsNotice.make(phase: .failed, fromServer: false, problem: .server)?.stringKey == "create.caps_failed_server")
        #expect(CapsNotice.make(phase: .failed, fromServer: true, problem: .server)?.stringKey == "create.caps_failed_server_kept")
        #expect(CapsNotice.make(phase: .failed, fromServer: true, problem: .signIn)?.stringKey == "create.caps_failed_signin")
        #expect(CapsNotice.make(phase: .failed, fromServer: false, problem: .signIn)?.stringKey == "create.caps_failed_signin")
        #expect(CapsNotice.make(phase: .ready, fromServer: true, problem: nil) == nil)
        #expect(CapsNotice.make(phase: .failed, fromServer: false, problem: .server)?.offersTryAgain == true)
    }

    @Test func loadingOptionsIsTheLineOnlyWhileAQuietTryIsOutAfterAFailure() {
        #expect(CapsNotice.make(phase: .loading, fromServer: false, problem: nil) == nil, "the first request is covered by the pills themselves")
        let quiet = CapsNotice.make(phase: .loading, fromServer: false, problem: .server)
        #expect(quiet?.stringKey == "create.caps_loading" && quiet?.offersTryAgain == false)
        #expect(CapsNotice.make(phase: .loading, fromServer: true, problem: .server) == nil, "with a good answer on screen nothing flashes over it")
    }

    @Test func everySentenceExistsInEnglishAndSpanishWithTheTrueReason() {
        let keys = ["create.caps_loading", "create.caps_failed", "create.caps_failed_kept", "create.caps_failed_server", "create.caps_failed_server_kept", "create.caps_failed_signin", "create.caps_try_again"]
        let cat = LocalizationCatalog.shared
        for k in keys { #expect(cat.entries[k]?["en"] != nil && cat.entries[k]?["es"] != nil, "missing en or es: \(k)") }
        func text(_ k: String, _ l: String) -> String { cat.entries[k]?[l]?.value ?? "" }
        for l in ["en", "es"] {
            #expect(!text("create.caps_failed_server", l).lowercased().contains("check your connection") && !text("create.caps_failed_server", l).lowercased().contains("revisa tu conexión"))
            #expect(!text("create.caps_failed_signin", l).lowercased().contains("onnect") && !text("create.caps_failed_signin", l).lowercased().contains("conexi"))
            #expect(text("create.caps_failed_server", l).lowercased().contains(l == "en" ? "not your connection" : "no tu conexión"))
            #expect(text("create.caps_failed_server_kept", l).lowercased().contains(l == "en" ? "last ones we have" : "últimas que tenemos"))
        }
        #expect(text("create.caps_failed", "en") == "We couldn't load the options. Check your connection, then tap Try again.")
        #expect(text("create.caps_try_again", "es") == "Reintentar")      // the sentences say "toca Reintentar": the button says the same
        #expect(text("create.caps_failed_signin", "en") == "Please sign in again to load the options.")
    }

    // MARK: the loader

    @Test func aServerThatKeepsAnsweringWithAnErrorIsAServerProblemNotAConnectionOne() async {
        let s = Screen([{ throw APIError.server }]); await s.run()
        #expect(s.phases.last == .failed && s.problems.last == .server && s.waits == [2, 5, 12])
        #expect(CapsNotice.make(phase: .failed, fromServer: s.caps.fromServer, problem: s.problems.last ?? nil)?.stringKey == "create.caps_failed_server")
        #expect(s.firstTry == 1 && !s.caps.fromServer, "nothing was replaced by a guess")
    }

    @Test func aRefusedSessionSaysSignInAtOnceWithoutWaitingThroughTheRetriesAndKeepsTheGoodAnswer() async {
        let s = Screen([{ throw APIError.unauthorized }]); s.caps = good
        await s.run(slow: [30])
        #expect(s.calls == 1 && s.waits.isEmpty)       // nothing to wait for: APIClient refreshed the token and tried once more already
        #expect(s.phases.last == .failed && s.problems.last == .signIn && s.caps.fromServer)
    }

    @Test func afterTheQuickTriesItKeepsAskingByItselfShowsLoadingWhileATryIsOutAndEndsTheLineWhenOneWorks() async {
        let s = Screen([{ throw APIError.server }, { throw APIError.server }, { throw APIError.server }, { throw APIError.server }, { throw APIError.network }, { good }])
        await s.run(slow: [30, 30, 60])
        #expect(s.waits == [2, 5, 12, 30, 30], "the 60 s gap was never needed")
        #expect(s.calls == 6 && s.caps == good && s.phases.last == .ready && s.problems.last == .some(nil))
        #expect(s.phases == [.loading, .failed, .loading, .failed, .loading, .ready])     // the line, "Loading options…", the line, "Loading options…", gone
        #expect(s.problems[s.problems.count - 2] == .connection, "the last failed try was a network one: the line followed what happened")
    }

    @Test func withAGoodAnswerOnScreenTheQuietTriesDoNotFlashLoadingOverIt() async {
        let s = Screen([{ throw APIError.server }, { throw APIError.server }, { throw APIError.server }, { throw APIError.server }, { good }]); s.caps = good
        await s.run(slow: [30])
        #expect(!s.phases.contains(.loading) && s.phases.last == .ready)
    }

    @Test func theKeptCopyIsShownAtOnceAndTheLineSaysTheseAreTheLastOnes() async {
        let s = Screen([{ throw APIError.server }]); s.cache = kept
        await s.run()
        #expect(s.caps == kept && s.phases.first == .ready && s.phases.last == .failed)
        #expect(CapsNotice.make(phase: .failed, fromServer: s.caps.fromServer, problem: .server)?.stringKey == "create.caps_failed_server_kept")
        #expect(s.fresh == 0, "the copy kept on the phone is not a fresh answer")
    }

    @Test func theQuietTriesAreFiniteAndTheLineStaysWhenTheyAllFail() async {
        let s = Screen([{ throw APIError.server }]); await s.run(slow: [30, 60])
        #expect(s.calls == 4 + 2 && s.phases.last == .failed && s.problems.last == .server)
    }

    @Test func aFreshAnswerAnotherScreenGotMeanwhileEndsTheLineAndStopsTheQuietTries() async {
        let s = Screen([{ throw APIError.server }])
        s.onWait = { if $0 == 30 { s.fresh += 1 } }       // Library or Media got the options while this load was failing
        await s.run(slow: [30, 60])
        #expect(s.calls == 4 && s.phases.last == .ready && s.problems.last == .some(nil))
        // and a failure that ends while another screen's answer is already in is not shown at all
        let late = Screen([{ throw APIError.network }])
        late.onWait = { if $0 == 12 { late.fresh += 1 } }
        await late.run()
        #expect(late.phases.last == .ready)
    }

    @Test func aCancelledLoadEndsWithoutAWordAndALoadThatWasReplacedDoesNotTouchTheScreen() async {
        let s = Screen([{ throw CancellationError() }]); await s.run()
        #expect(s.phases == [.loading] && s.problems.isEmpty && s.firstTry == 1)
        let old = Screen([{ throw APIError.server }])
        var io = old.io(); io.isCurrent = { false }
        await CapsLoader(wait: { _ in }).load(io)
        #expect(old.calls == 0 && old.problems.isEmpty)
    }

    // MARK: one load at a time, in its own task

    @Test func aNewLoadEndsTheOlderOneAndTheCallerGoesOnAfterTheFirstTry() async {
        let first = Screen([{ throw APIError.server }])
        // quick tries of an hour: the first load is parked in its first wait while the caller has already been released by the first failure
        let slowQuick = CapsRunner(loader: CapsLoader(quick: [3600], slow: [], wait: { try await Task.sleep(for: .seconds($0)) }))
        await slowQuick.start(first.io())
        #expect(first.calls == 1 && first.firstTry == 1 && slowQuick.isRunning, "start returns after the first try, the rest goes on in the background")
        let second = Screen([{ good }])
        await slowQuick.start(second.io())
        #expect(second.caps == good && second.phases.last == .ready)
        for _ in 0..<50 where slowQuick.isRunning { await Task.yield() }
        #expect(!slowQuick.isRunning && first.phases.last != .ready && first.calls == 1, "the older load never touched the screen again")
    }

    @Test func stopEndsTheLoadingForGood() async {
        let runner = CapsRunner(loader: CapsLoader(quick: [3600], slow: [], wait: { try await Task.sleep(for: .seconds($0)) }))
        let s = Screen([{ throw APIError.server }])
        await runner.start(s.io())
        #expect(runner.isRunning)
        runner.stop()
        #expect(!runner.isRunning)
        for _ in 0..<20 { await Task.yield() }
        #expect(s.calls == 1)
    }
}

// MARK: the wire: what the real client throws for each answer

private final class CapsStub: URLProtocol, @unchecked Sendable {
    nonisolated(unsafe) static var handler: (@Sendable (URLRequest) throws -> (Int, Data))?
    nonisolated(unsafe) static var seen = 0
    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        Self.seen += 1
        do {
            let (code, data) = try Self.handler?(request) ?? (500, Data())
            client?.urlProtocol(self, didReceive: HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: nil)!, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: data)
            client?.urlProtocolDidFinishLoading(self)
        } catch { client?.urlProtocol(self, didFailWithError: error) }
    }
    override func stopLoading() {}
}

private struct RefreshingAuth: AuthorizationProviding {
    func authorization() async throws -> (idToken: String, userID: String) { ("tok", "user-1") }
    func refreshNow() async throws -> Bool { true }
}

@Suite(.serialized) struct CapsWireTests {
    private func client() -> APIClient {
        let c = URLSessionConfiguration.ephemeral; c.protocolClasses = [CapsStub.self]; CapsStub.seen = 0
        return APIClient(config: AppConfig(apiBase: URL(string: "https://api.test/prod")!, authDomain: URL(string: "https://auth.test")!, clientID: "cid"), auth: RefreshingAuth(), session: URLSession(configuration: c), locale: { "en" })
    }
    private func problem(_ api: APIClient) async -> CapsProblem? {
        do { _ = try await api.capabilitiesWithBody(); return nil } catch { return CapsLoading.classify(error) }
    }

    @Test func aTokenThatIsStillRefusedAfterTheOneRefreshIsASignInProblem() async {
        CapsStub.handler = { _ in (401, Data(#"{"message":"Unauthorized"}"#.utf8)) }
        let api = client()
        #expect(await problem(api) == .signIn)
        #expect(CapsStub.seen == 2, "one refresh, one more request, then it says so")
    }

    @Test func aTokenThatTheRefreshFixesIsNoProblem() async {
        let ok = #"{"aspects":[{"id":"16:9","label":"Landscape","ready":true}],"resolutions":[{"id":"1080p"}]}"#
        CapsStub.handler = { _ in CapsStub.seen == 1 ? (401, Data()) : (200, Data(ok.utf8)) }
        #expect(await problem(client()) == nil)
    }

    @Test func aBadGatewayAndAnUnreadableBodyAreServerProblems() async {
        CapsStub.handler = { _ in (502, Data(#"{"message":"Internal server error"}"#.utf8)) }
        #expect(await problem(client()) == .server)
        CapsStub.handler = { _ in (429, Data()) }
        #expect(await problem(client()) == .server)
        CapsStub.handler = { _ in (404, Data()) }
        #expect(await problem(client()) == .server)
        CapsStub.handler = { _ in (200, Data("<html>not the options</html>".utf8)) }
        #expect(await problem(client()) == .server)
        CapsStub.handler = { _ in (200, Data(#"{"aspects":[],"resolutions":[]}"#.utf8)) }
        #expect(await problem(client()) == .server, "an answer without a single format is not the options")
    }

    @Test func noNetworkIsAConnectionProblem() async {
        CapsStub.handler = { _ in throw URLError(.notConnectedToInternet) }
        #expect(await problem(client()) == .connection)
    }
}
