import Foundation

// Continue a failed video from where it stopped (docs/VIDEO_RECOVERY_2026-11-29.md): the capability, the answers of `POST .../videos/{id}/resume`, and what a
// failed or in-progress card says. Pure and unit-tested: the views only draw what `FailedCardPresentation` and `VideoCardInfo` hand them.

/// `capabilities.video_recovery`. Lenient; absent or `available: false` is an older server (or the switch is off): the app then shows the old "Try again" only.
public struct VideoRecoveryCapabilities: Codable, Sendable, Equatable {
    public let available: Bool
    public let maxResumes: Int

    enum CodingKeys: String, CodingKey { case available, maxResumes = "max_resumes" }

    public init(available: Bool = true, maxResumes: Int = 3) { self.available = available; self.maxResumes = maxResumes }
    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        available = (try? c.decode(Bool.self, forKey: .available)) ?? false
        maxResumes = (try? c.decode(Int.self, forKey: .maxResumes)) ?? 3
    }
}

/// The answer to `POST .../videos/{id}/resume`.
public enum ResumeResult: Equatable, Sendable {
    /// 202: the same video is being made again (`resumesLeft` continues remain, when the server says).
    case resumed(resumesLeft: Int?)
    /// 200: a second tap, it already runs. Handled like `.resumed`.
    case alreadyRunning
    /// 409 `not_resumable` or `resume_limit`: it cannot continue; show the server's words and offer Start again instead.
    case cannotContinue(message: String, friendly: Bool)
    /// 409 `not_failed`, 404 `not_found` and any other refusal that carries a code: show the words, then read the list again.
    case refused(code: String, message: String, friendly: Bool)
    /// A bare 403/404/405: API Gateway saying the server has no such route.
    case unsupported
}

public enum ResumeRules {
    private struct Body: Decodable { let code: String?; let message: String?; let user_message: String?; let resumes_left: Int? }

    /// Never a 402: a continue is not charged. 503 (maintenance) and anything unexpected throw `APIError.server`, as for Try again.
    public static func result(status: Int, body: Data) throws -> ResumeResult {
        let r = try? JSONDecoder().decode(Body.self, from: body)
        let fallback = tr("err.server")
        let sentence = RetryRefusal.sentence(userMessage: r?.user_message, message: r?.message ?? fallback)
        let friendly = RetryRefusal.isFinal(userMessage: r?.user_message)
        switch status {
        case 202: return .resumed(resumesLeft: r?.resumes_left)
        case 200: return .alreadyRunning
        case 401: throw APIError.unauthorized
        case 409, 422:
            switch r?.code {
            case "not_resumable", "resume_limit": return .cannotContinue(message: sentence, friendly: friendly)
            default: return .refused(code: r?.code ?? "refused", message: sentence, friendly: friendly)
            }
        case 403, 404, 405:
            guard let code = r?.code else { return .unsupported }
            return .refused(code: code, message: sentence, friendly: friendly)
        default: throw APIError.server
        }
    }
}

/// What a video card says it is: its name and a few small facts. The same for a failed card and for a card being made.
public struct VideoCardInfo: Equatable, Sendable {
    public let title: String
    /// Length, shape, and when it was asked for, in that order; a fact the server did not say is left out (never invented).
    public let chips: [String]

    /// Longest start of the person's own request shown as a name when the server sent nothing better.
    static let previewLimit = 80

    /// The title (`title_or_preview`, else `title`, else the person's own words kept on the phone), never the words "Untitled video"; only when nothing at all is known "Your video".
    public static func title(of item: VideoItem, localBrief: String? = nil) -> String {
        if let t = item.titleOrPreview?.trimmed, !t.isEmpty { return t }
        if let t = item.title?.trimmed, !t.isEmpty { return t }
        if let t = localBrief?.trimmed, !t.isEmpty { return preview(t) }
        return tr("videos.card_fallback_title")
    }

    /// The first words of a request on one line, cut at a word and ended with an ellipsis.
    static func preview(_ text: String) -> String {
        let one = text.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
        guard one.count > previewLimit else { return one }
        let cut = String(one.prefix(previewLimit))
        let head = cut.lastIndex(of: " ").map { String(cut[..<$0]) } ?? cut
        return head + "…"
    }

    /// "3 min": the real length of a finished video, else what was asked for (`localMinutes`: what the phone remembers asking for, only when the server did not say).
    static func lengthChip(_ item: VideoItem, localMinutes: Double?) -> String? {
        if let d = item.durationSeconds, d > 0 { return LengthLabel.chip(d / 60) }
        if let m = item.requestedMinutes ?? localMinutes, m > 0 { return LengthLabel.chip(m) }
        return nil
    }

    /// "Landscape 16:9", "Vertical 9:16": the shape asked for (`requested_aspect`), else the one the video has.
    public static func shapeChip(_ aspect: String?) -> String? {
        guard let a = aspect, !a.isEmpty else { return nil }
        switch a {
        case "16:9": return "\(tr("aspect.landscape")) \(a)"
        case "9:16": return "\(tr("aspect.vertical")) \(a)"
        case "1:1": return "\(tr("aspect.square")) \(a)"
        case "4:5": return "\(tr("aspect.portrait")) \(a)"
        default: return a
        }
    }

    public static func make(_ item: VideoItem, localBrief: String? = nil, localMinutes: Double? = nil, now: Date = .now) -> VideoCardInfo {
        let chips = [lengthChip(item, localMinutes: localMinutes), shapeChip(item.requestedAspect ?? item.aspect), item.createdAt.map { Localization.shared.relativeShort($0, now: now) }]
        return VideoCardInfo(title: title(of: item, localBrief: localBrief), chips: chips.compactMap { $0 })
    }
}

private extension String { var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) } }

/// The failed card, as words and one decision. Plain words, no jargon (docs/I18N.md): what the video is, what stopped, whether the person was charged, and what the
/// main button does (`resume`: continue from where it stopped, free; `startAgain`: make it all again, charged like a new video).
public struct FailedCardPresentation: Equatable, Sendable {
    /// `edit`: R199 `retry_kind: edit`: Create opens with the person's words (the same request would fail the same way).
    public enum Primary: Equatable, Sendable { case resume, startAgain, edit, none }

    public let info: VideoCardInfo
    public var title: String { info.title }
    public var chips: [String] { info.chips }
    /// "Making the scenes didn't work", or "This video didn't finish" when the server did not say which part.
    public let whatStopped: String
    /// "You weren't charged." (nil when the server says the video was charged, so nothing false is shown).
    public let chargedLine: String?
    public let primary: Primary
    /// Catalog keys: the button's label and the short line under it.
    public let primaryLabelKey: String?
    public let primarySubKey: String?
    public var primaryLabel: String? { primaryLabelKey.map { tr($0) } }
    public var primarySub: String? { primarySubKey.map { tr($0) } }

    /// - Parameters:
    ///   - recoveryAvailable: `capabilities.video_recovery.available`; false shows the old Try again (and never Continue).
    ///   - resumeRefused: the server answered `not_resumable` or `resume_limit` for this video in this session: Start again, whatever the list says.
    public static func make(_ item: VideoItem, recoveryAvailable: Bool, resumeRefused: Bool = false, localBrief: String? = nil, localMinutes: Double? = nil, now: Date = .now, retryRefused: Bool = false) -> FailedCardPresentation {
        let info = VideoCardInfo.make(item, localBrief: localBrief, localMinutes: localMinutes, now: now)
        // R199: the server's friendly sentence replaces the generic "what stopped" line; the first-video gate has its own sentence (the free video is back)
        let stopped: String = item.userMessage ?? (item.gateFailed ? tr("first.gate_failed") : {
            switch item.failedStage {
            case .planning?: tr("failed.stage.planning")
            case .producing?: tr("failed.stage.producing")
            case .finishing?: tr("failed.stage.finishing")
            case nil: tr("failed.stage.unknown")
            }
        }())
        // refunded failures say so; an older server that does not say keeps the line the app always showed for a failed video
        let charged: String? = item.charged == false ? tr("failed.not_charged") : item.charged == nil ? tr("videos.no_credits_were_used") : nil
        func card(_ p: Primary, _ label: String?, _ sub: String?) -> FailedCardPresentation { FailedCardPresentation(info: info, whatStopped: stopped, chargedLine: charged, primary: p, primaryLabelKey: label, primarySubKey: sub) }
        // R199: a server that names the retry kind decides what the card offers, and nothing else is: no kind, a refused retry or `can_retry: false` leave only Remove
        if let kind = item.retryKind {
            if retryRefused || item.canRetry == false || kind == RetryKind.none { return card(.none, nil, nil) }
            switch kind {
            case .tryAgain: return card(.startAgain, "common.try_again", nil)
            case .continue: return card(.resume, "failed.resume", "failed.resume_sub")
            case .edit: return card(.edit, "reject.edit_send", "reject.edit_send_sub")
            case .none: return card(.none, nil, nil)
            }
        }
        let canContinue = recoveryAvailable && item.resumable == true && !resumeRefused && (item.resumesLeft ?? 1) > 0
        if canContinue { return card(.resume, "failed.resume", "failed.resume_sub") }
        if item.canRetry == false || retryRefused { return card(.none, nil, nil) }
        // an older server (or recovery off): the old words; otherwise Start again, with what it does
        return card(.startAgain, recoveryAvailable ? "failed.start_again" : "common.try_again", recoveryAvailable ? "failed.start_again_sub" : nil)
    }

    /// One line for VoiceOver: what it is, what stopped, the charge.
    public var spoken: String { [title, whatStopped, chargedLine].compactMap { $0 }.joined(separator: ". ") }
}
