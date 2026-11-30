import Foundation
import Observation

// "Report this video" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; App Review 1.2). Posts through the existing feedback route:
// POST /users/{userId}/feedback {"kind":"content_report","video_id","reason":"harmful|misleading|privacy|other","text"?:<=1000,"app":"ios","version","locale","context":"video_menu"} -> 202.
// A person reads every report within 2 working days.

public enum ReportReason: String, CaseIterable, Sendable { case harmful, misleading, privacy, other }

public struct ContentReport: Equatable, Sendable {
    public let videoID: String
    public let reason: ReportReason
    public init(videoID: String, reason: ReportReason) { self.videoID = videoID; self.reason = reason }
}

public enum ReportRules {
    public static let maxLength = 1000
    public static func trimmed(_ s: String) -> String { s.trimmingCharacters(in: .whitespacesAndNewlines) }
    /// What the field keeps: a long paste is cut, not refused.
    public static func clamp(_ s: String) -> String { s.count > maxLength ? String(s.prefix(maxLength)) : s }
}

/// The sheet's logic: the reason chips (one, required), the optional text, sending and the end states. UI-free, tested with a fake API. The reason is never pre-selected.
@MainActor @Observable public final class ReportComposer {
    public enum Phase: Equatable { case editing, sending, sent, failed(FeedbackError) }

    public let videoID: String
    public var reason: ReportReason?
    public var text: String { didSet { if text != oldValue { text = ReportRules.clamp(text) } } }
    public private(set) var phase: Phase = .editing
    private let api: (any FeedbackAPI)?
    private let version: String
    private let locale: @Sendable () -> String

    public init(videoID: String, api: (any FeedbackAPI)?, version: String, locale: @escaping @Sendable () -> String = { Localization.shared.headerValue }) {
        self.videoID = videoID; self.api = api; self.version = version; self.locale = locale; text = ""
    }

    public var count: Int { text.count }
    public var canSend: Bool { reason != nil && phase != .sending && phase != .sent }
    public var isSending: Bool { phase == .sending }
    /// Chips behave like radio buttons: choosing the chosen one again keeps it (a report always has a reason).
    public func choose(_ r: ReportReason) { reason = r }

    public func send() async {
        guard canSend, let reason else { return }
        guard let api else { phase = .failed(.server); return }
        phase = .sending
        let request = FeedbackRequest(text: ReportRules.trimmed(text), kind: nil, version: version, locale: locale(), context: .videoMenu, report: ContentReport(videoID: videoID, reason: reason))
        do { try await api.sendFeedback(request); phase = .sent }
        catch let e as FeedbackError { phase = .failed(e) }
        catch { phase = .failed(.network) }
    }
}

public extension FeedbackError {
    /// The same failures as feedback, in the words of a report (nothing is saved on the phone for a report: the sheet keeps what was typed while it is open).
    var reportMessage: String {
        switch self {
        case .network: tr("report.err.network")
        case .rateLimited: tr("report.err.rate_limited")
        case .invalid: tr("report.err.invalid")
        case .unauthorized: tr("report.err.unauthorized")
        case .server: tr("report.err.server")
        }
    }
}
