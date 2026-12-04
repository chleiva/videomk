import Foundation

// AI flow slice 5 (docs/UNDERSTOOD_LINES.md) and slice 7 (docs/SCRIPT_MODE.md): what the creator SEES of the request. The iPhone twin of the web's `lib/understood.ts`.
//   Before Create: the review answer's `understood` list, at most four quiet lines inside the credit card ("No music", "Cartoon is chosen from Style"), at most one offer
//     ("Make it for TikTok (9:16)?" with Use) and at most one question ("Use your text as written?" with its two answers). Nobody has to reply to a line; the card waits for a question.
//   On the finished video: the `delivery` list of `GET video`, as "What we did with your request".
// Pure: no network, no screen. Anything missing or malformed means "nothing to show", never an error. The server words every line; the app never builds one.

/// The creator's answer to "Use your text as written?": sent as `script_mode` with the review, the quote and Create. `auto` (not answered) sends nothing.
public enum ScriptAnswer: String, Sendable, Equatable, Codable { case auto, asWritten = "as_written", about }

public struct UnderstoodLine: Sendable, Equatable, Identifiable {
    public enum Kind: String, Sendable, Equatable { case applied, noted, setting, notAvailable = "not_available", offer, ask }
    /// An offer's form change: the platform and/or the shape (never the length or the quality).
    public struct Change: Sendable, Equatable { public var platform: String?; public var aspect: String?
        public init(platform: String? = nil, aspect: String? = nil) { self.platform = platform; self.aspect = aspect } }
    public struct Answer: Sendable, Equatable, Identifiable { public let id: ScriptAnswer; public let label: String
        public init(id: ScriptAnswer, label: String) { self.id = id; self.label = label } }
    public let code: String
    public let kind: Kind
    public let line: String
    public let fromForm: Bool
    public var action: String?
    public var apply: Change?
    public var answers: [Answer] = []
    public var id: String { code }
    public init(code: String, kind: Kind, line: String, fromForm: Bool = false, action: String? = nil, apply: Change? = nil, answers: [Answer] = []) {
        self.code = code; self.kind = kind; self.line = line; self.fromForm = fromForm; self.action = action; self.apply = apply; self.answers = answers
    }
}

public enum Understood {
    public static let maxLines = 4

    private static func short(_ v: Any?, _ max: Int) -> String {
        guard let s = v as? String else { return "" }
        return String(s.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ").prefix(max))
    }

    /// The review's `understood` as the card uses it, exactly the web's `parseUnderstood`: known kinds only, one line per code, at most four, at most ONE offer (with its
    /// change and its button word) and at most ONE question (with exactly its two known answers).
    public static func parse(_ raw: Any?) -> [UnderstoodLine] {
        guard let list = raw as? [Any] else { return [] }
        var out: [UnderstoodLine] = []
        for r in list {
            guard let x = r as? [String: Any] else { continue }
            let code = short(x["code"], 60), line = short(x["line"], 90)
            guard !code.isEmpty, !line.isEmpty, let kind = (x["kind"] as? String).flatMap(UnderstoodLine.Kind.init(rawValue:)), !out.contains(where: { $0.code == code }) else { continue }
            var base = UnderstoodLine(code: code, kind: kind, line: line, fromForm: (x["source"] as? String) == "form")
            var answers: [UnderstoodLine.Answer] = []
            for a in (x["answers"] as? [Any]) ?? [] {
                guard let y = a as? [String: Any] else { continue }
                let raw = (y["id"] as? String) ?? ((y["apply"] as? [String: Any])?["script_mode"] as? String)
                let label = short(y["label"], 32)
                guard let id = raw.flatMap(ScriptAnswer.init(rawValue:)), id != .auto, !label.isEmpty, !answers.contains(where: { $0.id == id }) else { continue }
                answers.append(.init(id: id, label: label))
            }
            switch kind {
            case .ask:
                guard answers.count == 2, !out.contains(where: { $0.kind == .ask || !$0.answers.isEmpty }) else { continue }
                base.answers = answers; out.append(base)
            case _ where code == "script.too_long":      // the one way on is "Make a video about it" (Create refuses the text as written)
                if answers.count == 1, answers[0].id == .about, !out.contains(where: { !$0.answers.isEmpty }) { base.answers = answers }
                out.append(base)
            case .offer:
                let a = x["apply"] as? [String: Any] ?? [:]
                let p = short(a["platform"], 24), s = short(a["aspect"], 8), action = short(x["action"], 20)
                guard !action.isEmpty, !(p.isEmpty && s.isEmpty), !out.contains(where: { $0.kind == .offer }) else { continue }
                base.action = action; base.apply = .init(platform: p.isEmpty ? nil : p, aspect: s.isEmpty ? nil : s); out.append(base)
            default: out.append(base)
            }
            if out.count == maxLines { break }
        }
        return out
    }

    /// The form after the offer's tap, or nil when it would change nothing here (the platform or shape is not offered, or the form already says it).
    /// Only the platform and the shape move: the length and the quality the person chose stay.
    public static func applyOffer(_ f: CreateForm, caps: CreateCapabilities, change: UnderstoodLine.Change?) -> CreateForm? {
        guard let change else { return nil }
        func ready(_ id: String) -> Bool { caps.readyAspects.contains { $0.id == id } }
        var next = f
        if let pid = change.platform {
            let known = caps.platforms.first { $0.id == pid } ?? CreateCapabilities.platformDefaults.first { $0.id == pid }
            guard let p = known, p.id != "other", ready(p.aspect) else { return nil }
            next.platform = p.id; next.aspect = p.aspect
            next.normalize(caps)
            guard next.platform == p.id, next.aspect == p.aspect else { return nil }
        } else if let a = change.aspect {
            guard ready(a) else { return nil }
            next.aspect = a
            next.normalize(caps)
            guard next.aspect == a else { return nil }
        } else { return nil }
        return next.platform != f.platform || next.aspect != f.aspect ? next : nil
    }

    /// The lines worth showing for THIS form: an offer whose tap would change nothing is dropped.
    public static func usable(_ lines: [UnderstoodLine], form: CreateForm, caps: CreateCapabilities) -> [UnderstoodLine] {
        lines.filter { $0.kind != .offer || applyOffer(form, caps: caps, change: $0.apply) != nil }
    }

    /// The card waits for the answer while a question is shown: the countdown never ends a question by itself (no silent rewrite of the creator's text).
    public static func waitsForAnswer(_ lines: [UnderstoodLine]) -> Bool { lines.contains { !$0.answers.isEmpty } }
    /// The answers the waiting card shows, in the card's order: the filled one LAST (on a phone it is drawn first, full width).
    public static func cardAnswers(_ lines: [UnderstoodLine]) -> [UnderstoodLine.Answer] { Array((lines.first { !$0.answers.isEmpty }?.answers ?? []).reversed()) }
    /// The countdown gets one more second per line shown (5 s with none, 9 s with four).
    public static func confirmSeconds(lines: Int) -> Double { ConfirmCountdown.defaultSeconds + Double(max(0, min(maxLines, lines))) }
    /// The caption "We understood" is not drawn when the question is the only line.
    public static func showsCaption(_ lines: [UnderstoodLine]) -> Bool { lines.contains { $0.kind != .ask } }
}

// MARK: the finished video: "What we did with your request"

public struct DeliveryRow: Sendable, Equatable, Identifiable {
    public enum Status: String, Sendable, Equatable { case applied, adapted, notAvailable = "not_available", notChecked = "not_checked", ignored }
    public let status: Status
    public let title: String
    public let line: String?
    public var id: String { status.rawValue + "|" + title + "|" + (line ?? "") }
    public var changed: Bool { status == .adapted || status == .notAvailable }
    public init(status: Status, title: String, line: String?) { self.status = status; self.title = title; self.line = line }
}

public struct DeliveryView: Sendable, Equatable {
    public enum State: String, Sendable, Equatable { case asAsked = "as_asked", adapted }
    public let state: State
    public let rows: [DeliveryRow]
    public static let maxRows = 8

    /// The video body's `delivery` as rows (the web's `parseDelivery`): applied rows show the title only; a row without a title uses its line; duplicates once; changed rows first, then applied,
    /// then information; at most eight. nil when there is no record or nothing in it can be said plainly: the section is then not drawn at all.
    public static func parse(_ body: Any?) -> DeliveryView? {
        guard let raw = (body as? [String: Any])?["delivery"] as? [Any], !raw.isEmpty else { return nil }
        func short(_ v: Any?, _ max: Int) -> String { (v as? String).map { String($0.split(whereSeparator: { $0.isWhitespace }).joined(separator: " ").prefix(max)) } ?? "" }
        var rows: [DeliveryRow] = []
        for r in raw {
            guard let x = r as? [String: Any], let status = (x["status"] as? String).flatMap(DeliveryRow.Status.init(rawValue:)) else { continue }
            let title = short(x["title"], 80), line = short(x["line"], 240)
            let row: DeliveryRow?
            if status == .applied { row = title.isEmpty ? nil : DeliveryRow(status: status, title: title, line: nil) }
            else if title.isEmpty && line.isEmpty { row = nil }
            else { row = DeliveryRow(status: status, title: title.isEmpty ? line : title, line: !title.isEmpty && !line.isEmpty ? line : nil) }
            if let row, !rows.contains(where: { $0.title == row.title && $0.line == row.line }) { rows.append(row) }
        }
        guard !rows.isEmpty else { return nil }
        func rank(_ s: DeliveryRow.Status) -> Int { s == .adapted || s == .notAvailable ? 0 : s == .applied ? 1 : 2 }
        let shown = rows.enumerated().sorted { (rank($0.element.status), $0.offset) < (rank($1.element.status), $1.offset) }.map(\.element).prefix(maxRows)
        return DeliveryView(state: shown.contains(where: \.changed) ? .adapted : .asAsked, rows: Array(shown))
    }
    public static func parse(data: Data) -> DeliveryView? { parse(try? JSONSerialization.jsonObject(with: data)) }
}
