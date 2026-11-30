import Foundation

// R277 (docs/EXPERIMENTAL_REFUND_ONCE_2026-11-30.md): the one-time goodwill refund of an experimental video. The server decides everything (the switch, the days, whether this account used its
// one refund); this file reads what it says and draws one calm row in the video's Info sheet. There is no new route: the refund is `POST .../videos/{id}/cancel` with {"action": "experimental_refund"}.
// Same rules as the Android app (`ExperimentalRefund.kt`) and the web (`lib/experimentalRefund.ts`).

public struct RefundUsed: Sendable, Equatable {
    public var at: String
    public var credits: Int
    public init(at: String, credits: Int) { self.at = at; self.credits = credits }
}

/// `capabilities.experimental.refund`: absent while the server's switch is off; `used` is set once this account took its one refund.
public struct RefundCaps: Sendable, Equatable {
    public var days: Int
    public var used: RefundUsed?
    public init(days: Int, used: RefundUsed? = nil) { self.days = days; self.used = used }

    init?(json: AnyJSON?) {
        guard case .object(let o)? = json else { return nil }
        var used: RefundUsed?
        if case .object(let u)? = o["used"], case .string(let at)? = u["at"], ExperimentalRefundRules.isISO(at) { used = RefundUsed(at: at, credits: u["credits"]?.count ?? 0) }
        self.init(days: (o["days"]?.count).flatMap { $0 > 0 ? $0 : nil } ?? 14, used: used)
    }
}

/// The video record's `experimental_refund`: an offer for this video, or the fact that it was refunded.
public enum VideoRefund: Sendable, Equatable {
    case offer(credits: Int, until: String?)
    case refunded(credits: Int, at: String)

    init?(json: AnyJSON?) {
        guard case .object(let o)? = json, case .string(let state)? = o["state"] else { return nil }
        let credits = (o["credits"]?.count).flatMap { $0 > 0 ? $0 : nil }
        switch state {
        case "offer":
            guard let credits else { return nil }
            if case .string(let u)? = o["until"], ExperimentalRefundRules.isISO(u) { self = .offer(credits: credits, until: u) } else { self = .offer(credits: credits, until: nil) }
        case "refunded":
            guard case .string(let at)? = o["at"], ExperimentalRefundRules.isISO(at) else { return nil }
            self = .refunded(credits: credits ?? 0, at: at)
        default: return nil
        }
    }
}

/// What the Info sheet shows: the offer row, the "used on {date}" line, or nothing (nil).
public enum RefundView: Sendable, Equatable {
    case offer(credits: Int)
    case used(at: String)
}

public enum RefundResult: Sendable, Equatable {
    case done(credits: Int, at: String?)
    /// Another video used the one refund (or this one is not on offer any more): the server's own sentence.
    case refused(message: String, used: Bool)
    case unsupported
}

public enum ExperimentalRefundRules {
    /// How many times the "used" line shows under the picker after the refund was used (then it stays quiet: the person was told).
    public static let lineShows = 3

    static func isoDate(_ s: String) -> Date? { let f = ISO8601DateFormatter(); f.formatOptions = [.withInternetDateTime]; return f.date(from: s) }   // made per call: the formatter is not Sendable
    static func isISO(_ s: String) -> Bool { isoDate(s) != nil }

    /// One rule for the row. Nothing unless the video is experimental AND the server sent the refund block (the switch is on). The refunded video shows its own date; an account that already used its refund
    /// shows "used on {date}" on every experimental video; an offer only while the server still offers THIS video. `local` is what this phone just did (the capabilities are cached for a minute).
    public static func view(experimental: Bool, caps: RefundCaps?, video: VideoRefund?, local: RefundUsed? = nil) -> RefundView? {
        guard experimental, let caps else { return nil }
        if case .refunded(_, let at)? = video { return .used(at: at) }
        if let used = caps.used ?? local { return .used(at: used.at) }
        if case .offer(let credits, _)? = video { return .offer(credits: credits) }
        return nil
    }

    /// What the call answered. 200 (also a second tap of the same video) is success.
    public static func result(status: Int, body: Data) -> RefundResult {
        let o = (try? JSONSerialization.jsonObject(with: body)) as? [String: Any]
        let message = o?["message"] as? String
        let code = o?["code"] as? String
        switch status {
        case 200 where (o?["ok"] as? Bool) == true:
            let at = (o?["at"] as? String).flatMap { isISO($0) ? $0 : nil }
            return .done(credits: (o?["credits"] as? Int) ?? 0, at: at)
        case 409 where code == "already_used": return .refused(message: message ?? tr("xref.error"), used: true)
        case 404 where code == "not_found": return .refused(message: message ?? tr("xref.error"), used: false)
        case 409: return .refused(message: message ?? tr("xref.error"), used: false)
        case 403, 404, 405: return .unsupported
        default: return .refused(message: tr("xref.error"), used: false)
        }
    }

    /// True while the line under the picker should show: an experimental look is chosen, the account used its refund, and it was shown fewer than `lineShows` times.
    public static func showLine(experimental: Bool, caps: RefundCaps?, local: RefundUsed?, seen: Int) -> Bool {
        experimental && (caps?.used != nil || (caps != nil && local != nil)) && seen < lineShows
    }

    /// "1 Dec 2026" / "1 dic 2026": the date in the app's language.
    public static func date(_ iso: String) -> String {
        guard let d = isoDate(iso) else { return String(iso.prefix(10)) }
        let f = DateFormatter(); f.locale = Localization.shared.locale; f.dateStyle = .medium; f.timeStyle = .none
        return f.string(from: d)
    }
}
