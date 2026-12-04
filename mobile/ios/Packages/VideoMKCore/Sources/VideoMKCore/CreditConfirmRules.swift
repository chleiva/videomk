import Foundation

// R340 (docs/CREDIT_CONFIRM_R340.md): the credits come from the first review, never from a guess before it. Pure parts only: what the review's `credits` block means and the
// countdown state machine. The view only draws this state; the screen decides what happens at "start" and "cancel". Nothing here stops a video because the person did not answer.

/// The director's extra scenes inside the total ("7 + 2 for extra scenes. Refunded if none are needed.").
public struct ExtraScenes: Sendable, Equatable {
    public let credits: Int, baseCredits: Int, refundIfNone: Bool
    public init(credits: Int, baseCredits: Int, refundIfNone: Bool) { self.credits = credits; self.baseCredits = baseCredits; self.refundIfNone = refundIfNone }
}

/// The `credits` block of the review. `token` is what Create takes: the number shown is the number charged.
public struct ReviewCredits: Sendable, Equatable {
    public let credits: Int
    public let baseCredits: Int
    public let extra: ExtraScenes?
    public let balance: Int?
    public let enough: Bool?
    public let unlimited: Bool
    public let token: String?
    /// AI flow slices 5 and 7: the review's `understood` lines (parsed leniently by `Understood.parse`); shown inside the card. Empty from an older server or with nothing to say.
    public var understood: [UnderstoodLine] = []
    public init(credits: Int, baseCredits: Int? = nil, extra: ExtraScenes? = nil, balance: Int? = nil, enough: Bool? = nil, unlimited: Bool = false, token: String? = nil) {
        self.credits = credits; self.baseCredits = baseCredits ?? credits; self.extra = extra; self.balance = balance; self.enough = enough; self.unlimited = unlimited; self.token = token
    }

    private static func whole(_ v: Any?) -> Int? {
        guard let n = Quote.num(v), n >= 0, n.isFinite, n < 1_000_000 else { return nil }
        return Int(n.rounded(.up))
    }

    /// Lenient, like the web's `parseReviewCredits`: without a usable `credits` there is nothing to confirm and Create simply goes on (an older server, or a price that could not be worked out).
    public static func parse(_ raw: Any?) -> ReviewCredits? {
        guard let o = raw as? [String: Any], let credits = whole(o["credits"]) else { return nil }
        var extra: ExtraScenes?
        if let x = o["extra_scenes"] as? [String: Any], let e = whole(x["credits"]), e > 0 {
            extra = ExtraScenes(credits: e, baseCredits: whole(x["base_credits"]) ?? max(0, credits - e), refundIfNone: (x["refund_if_none"] as? Bool) == true)
        }
        let token = (o["price_token"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        return ReviewCredits(credits: credits, baseCredits: extra?.baseCredits ?? credits, extra: extra, balance: Quote.int(o["balance"]), enough: o["enough"] as? Bool, unlimited: (o["unlimited"] as? Bool) == true, token: token)
    }

    /// Not enough credits, decided by the review (never for an unlimited account).
    public var isShort: Bool { !unlimited && enough == false }
}

/// The countdown before the video starts by itself. No timers inside: the screen feeds it elapsed time.
public struct ConfirmCountdown: Sendable, Equatable {
    public enum Phase: Sendable, Equatable { case counting, paused, started, cancelled }
    public enum Why: Sendable, Equatable { case timer, now, left }
    public static let defaultSeconds = 5.0
    public static let assistiveSeconds = 10.0

    public private(set) var phase: Phase
    public private(set) var totalMs: Int
    public private(set) var remainingMs: Int
    public private(set) var why: Why?

    /// A screen reader gets at least 10 s: the countdown is never a timing trap.
    public static func seconds(assistive: Bool, base: Double = defaultSeconds) -> Double { assistive ? max(assistiveSeconds, base) : base }

    public init(seconds: Double = ConfirmCountdown.defaultSeconds) {
        let ms = max(1, Int((seconds * 1000).rounded()))
        phase = .counting; totalMs = ms; remainingMs = ms; why = nil
    }

    private var settled: Bool { phase == .started || phase == .cancelled }

    public mutating func tick(_ dtMs: Int) {
        guard phase == .counting else { return }
        remainingMs = max(0, remainingMs - max(0, dtMs))
        if remainingMs == 0 { phase = .started; why = .timer }
    }
    public mutating func pause() { if phase == .counting { phase = .paused } }
    public mutating func resume() { if phase == .paused { phase = .counting } }
    public mutating func startNow() { guard !settled else { return }; phase = .started; why = .now }
    /// The app was left while the countdown ran: the video starts right away (never lost).
    public mutating func leftApp() { guard !settled else { return }; phase = .started; why = .left }
    /// A late Cancel after Start is a no-op.
    public mutating func cancel() { guard !settled else { return }; phase = .cancelled }

    /// Whole seconds left, rounded up: "5" until the first tenth is gone, never "0" while it still runs.
    public var secondsLeft: Int { Int((Double(remainingMs) / 1000).rounded(.up)) }
    /// 1 at the start, 0 at the end: the bar's width (it drains).
    public var drained: Double { totalMs > 0 ? min(1, max(0, Double(remainingMs) / Double(totalMs))) : 0 }
}

/// How a 409 `price_changed` is answered: at most 2 silent re-reviews per tap, then the generic line on the form. Never an error text with the number.
public enum ReReviewBudget {
    public static let max = 2
    public static func allows(_ done: Int) -> Bool { done < max }
}
