import Foundation

// R218: Create's options (GET /capabilities) on iOS, the way Android has them since R217: the line says WHY they did not load, the app keeps asking by itself, and the line ends the moment
// one try works. On 2026-11-29 QA's capabilities Lambda could not start (an import error: HTTP 502) for about nine hours and the apps told the owner "Check your connection".

/// What Create knows about its options. `loading`: nothing yet. `ready`: shown. `failed`: said in one line with Try again.
public enum CapsPhase: Sendable, Equatable { case loading, ready, failed }

/// WHY the options could not be loaded, so the line says the true thing.
/// `connection`: no network or a timeout ("check your connection"). `server`: the server answered with an error or something unusable (5xx, 429, 404, a body that is not the options):
/// our side, the person's connection is fine, we keep trying. `signIn`: the session is no longer accepted even after the token was refreshed once, or it cannot be renewed.
public enum CapsProblem: Sendable, Equatable { case connection, server, signIn }

/// The one line under the pills while the options are not (all) there. `kept`: an earlier good answer is on screen. Nil from `make` when nothing needs saying.
public struct CapsNotice: Sendable, Equatable {
    public let phase: CapsPhase
    public let kept: Bool
    public let problem: CapsProblem

    public init(phase: CapsPhase, kept: Bool, problem: CapsProblem = .connection) { self.phase = phase; self.kept = kept; self.problem = problem }

    /// `problem` is the reason of the failure that is still open (nil before any failure and after a success). "Loading options…" is the line only while a quiet try is out after
    /// a failure (the first request of a screen is covered by the pills themselves, which say the same, so no row jumps in for a request that normally takes a moment).
    public static func make(phase: CapsPhase, fromServer: Bool, problem: CapsProblem?) -> CapsNotice? {
        switch phase {
        case .loading: return problem != nil && !fromServer ? CapsNotice(phase: .loading, kept: false) : nil
        case .failed: return CapsNotice(phase: .failed, kept: fromServer, problem: problem ?? .connection)
        case .ready: return nil
        }
    }

    /// The Localizable key of the sentence. A server or sign-in problem never says "check your connection".
    public var stringKey: String {
        if phase == .loading { return "create.caps_loading" }
        switch problem {
        case .signIn: return "create.caps_failed_signin"
        case .server: return kept ? "create.caps_failed_server_kept" : "create.caps_failed_server"
        case .connection: return kept ? "create.caps_failed_kept" : "create.caps_failed"
        }
    }

    /// Try again is offered whenever something failed (also during the quiet tries: a tap restarts the load at once).
    public var offersTryAgain: Bool { phase == .failed }
}

public enum CapsLoading {
    /// The quick tries after a failure: 2, 5 and 12 seconds.
    public static let quickDelays: [Double] = [2, 5, 12]
    /// Then it goes on asking by itself, quietly (about 10 minutes in all), ending the line the moment one works.
    public static let slowDelays: [Double] = [30, 30, 30, 60, 60, 60, 120, 120, 120]

    /// What a failed try means. A 401 is `signIn` only after `APIClient` refreshed the token once and tried again (`APIError.unauthorized`). No network, a timeout or an auth server
    /// that could not be reached (`AuthError.failed`: the token request did not come back) is `connection`. Everything else the server did is `server`.
    public static func classify(_ error: Error) -> CapsProblem {
        if let e = error as? APIError {
            switch e {
            case .unauthorized: return .signIn
            case .network: return .connection
            default: return .server       // 5xx, 429, "not found", a 200 whose body is not the options
            }
        }
        if let e = error as? AuthError { return e == .signedOut ? .signIn : .connection }
        if error is URLError { return .connection }
        return .server
    }
}

/// Everything the loader touches, as closures, so the rules run in a unit test without a phone, a network or a clock.
@MainActor public struct CapsLoaderIO {
    /// The copy kept on the phone for this account and language (nil: none).
    public var cached: () -> CreateCapabilities?
    /// Asks the server once. Throws what went wrong.
    public var fetch: () async throws -> CreateCapabilities
    /// Is a server answer (fresh or kept) on screen already.
    public var hasAnswer: () -> Bool
    /// Puts the kept copy on screen (not a fresh answer).
    public var showCached: (CreateCapabilities) -> Void
    /// Puts a fresh server answer on screen (and keeps it on the phone).
    public var apply: (CreateCapabilities) -> Void
    public var setState: (CapsPhase) -> Void
    /// Why a failed state failed; nil whenever the options are fine.
    public var setProblem: (CapsProblem?) -> Void
    /// How many fresh server answers any caller got so far: when one arrived while this load was failing, the failure is not shown (the screen is fine).
    public var freshAnswers: () -> Int
    /// False once a newer load started or the model was reset: this one stops without touching anything.
    public var isCurrent: () -> Bool
    /// Called once, after the first try ended (an answer or a failure): callers waiting for "the options are known or known to be missing" go on.
    public var firstTryDone: () -> Void

    public init(cached: @escaping () -> CreateCapabilities?, fetch: @escaping () async throws -> CreateCapabilities, hasAnswer: @escaping () -> Bool,
                showCached: @escaping (CreateCapabilities) -> Void, apply: @escaping (CreateCapabilities) -> Void, setState: @escaping (CapsPhase) -> Void,
                setProblem: @escaping (CapsProblem?) -> Void = { _ in }, freshAnswers: @escaping () -> Int = { 0 }, isCurrent: @escaping () -> Bool = { true },
                firstTryDone: @escaping () -> Void = {}) {
        self.cached = cached; self.fetch = fetch; self.hasAnswer = hasAnswer; self.showCached = showCached; self.apply = apply; self.setState = setState
        self.setProblem = setProblem; self.freshAnswers = freshAnswers; self.isCurrent = isCurrent; self.firstTryDone = firstTryDone
    }
}

/// Loads the capabilities the way a phone on a bad network needs it: the last good answer is shown AT ONCE, the server is asked, a failure is tried again after 2, 5 and 12 seconds,
/// and when it still fails the state says so (`.failed`, with the true `CapsProblem`) while whatever was on screen STAYS; then it keeps asking by itself until one answer works.
/// A refused session (401 after the one token refresh) says so at once and stops: asking again in seconds cannot help.
@MainActor public struct CapsLoader {
    public var quick: [Double]
    public var slow: [Double]
    /// Throws when the task is cancelled (the loader then ends without a word).
    public var wait: (Double) async throws -> Void

    public init(quick: [Double] = CapsLoading.quickDelays, slow: [Double] = CapsLoading.slowDelays, wait: @escaping (Double) async throws -> Void = { try await Task.sleep(for: .seconds($0)) }) {
        self.quick = quick; self.slow = slow; self.wait = wait
    }

    public func load(_ io: CapsLoaderIO) async {
        var firstDone = false
        func firstTry() { if !firstDone { firstDone = true; io.firstTryDone() } }
        defer { firstTry() }       // however it ends, nobody waits for a first try that will never come

        let cached = io.cached()
        if let cached, !io.hasAnswer() { io.showCached(cached) }
        io.setState(io.hasAnswer() || cached != nil ? .ready : .loading)
        let fresh0 = io.freshAnswers()
        var last = CapsProblem.connection

        func succeeded(_ c: CreateCapabilities) { io.apply(c); io.setProblem(nil); io.setState(.ready) }
        /// Never leave the error line up over a screen that has since been answered.
        func fail(_ why: CapsProblem) {
            if io.freshAnswers() != fresh0 { io.setProblem(nil); io.setState(.ready) } else { io.setProblem(why); io.setState(.failed) }
        }

        // the quick tries
        var tries = 0
        while true {
            guard io.isCurrent(), !Task.isCancelled else { return }
            do { succeeded(try await io.fetch()); return }
            catch is CancellationError { return }
            catch {
                guard io.isCurrent(), !Task.isCancelled else { return }
                last = CapsLoading.classify(error)
                if last == .signIn { fail(last); return }       // the session is not accepted (after the one refresh): say so now
                firstTry()
                if tries >= quick.count { break }
                do { try await wait(quick[tries]) } catch { return }
                tries += 1
            }
        }
        // still failing: say so (with Try again) and keep asking by itself, so a server that recovers fixes the screen without a tap
        fail(last)
        for gap in slow {
            do { try await wait(gap) } catch { return }
            guard io.isCurrent(), !Task.isCancelled else { return }
            if io.freshAnswers() != fresh0 { io.setProblem(nil); io.setState(.ready); return }
            if !io.hasAnswer() { io.setState(.loading) }        // visible: "Loading options…" while this try is out, then the line again if it fails
            do { succeeded(try await io.fetch()); return }
            catch is CancellationError { return }
            catch {
                guard io.isCurrent(), !Task.isCancelled else { return }
                last = CapsLoading.classify(error)
                fail(last)
                if last == .signIn { return }
            }
        }
    }
}

/// Runs ONE capabilities load at a time, in a task of its own (leaving the screen that asked does not stop it): a new `start` (language change, Try again) ends the older load, and
/// `stop` ends it (sign-out). `start` returns when the first try has ended (an answer or a failure); the quiet tries go on in the background.
@MainActor public final class CapsRunner {
    private var run = 0
    private var task: Task<Void, Never>?
    private let loader: CapsLoader

    public init(loader: CapsLoader = CapsLoader()) { self.loader = loader }

    /// True while a load (its quiet tries included) is running.
    public var isRunning: Bool { task != nil }

    public func start(_ io: CapsLoaderIO) async {
        run += 1
        let mine = run
        task?.cancel()
        var io = io
        let baseCurrent = io.isCurrent, baseFirst = io.firstTryDone
        io.isCurrent = { [weak self] in baseCurrent() && self?.run == mine }
        let gate = FirstTryGate()
        io.firstTryDone = { baseFirst(); gate.open() }
        let loader = self.loader
        let work = io
        await withCheckedContinuation { (waiter: CheckedContinuation<Void, Never>) in
            gate.waiter = waiter
            task = Task { [weak self] in
                await loader.load(work)
                gate.open()
                if self?.run == mine { self?.task = nil }
            }
        }
    }

    public func stop() { run += 1; task?.cancel(); task = nil }

    /// Lets the caller of `start` go on exactly once.
    @MainActor private final class FirstTryGate {
        var waiter: CheckedContinuation<Void, Never>?
        func open() { waiter?.resume(); waiter = nil }
    }
}
