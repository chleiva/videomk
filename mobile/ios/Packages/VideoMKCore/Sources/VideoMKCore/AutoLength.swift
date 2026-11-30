import Foundation

// R283: Auto length (docs/AUTO_LENGTH_2026-11-30.md), the iPhone twin of Android's core/AutoLength.kt. A length choice next to the presets: the SERVER picks the number (the quote answers `auto` for
// `target_minutes: "auto"`); the phone only decides whether to offer it, whether it is the choice now, and what it says. Pure, so every rule runs in `swift test`.

/// `auto` of a quote that asked for `target_minutes: "auto"`: the length the server picked and why. `cappedBy`: nil, "plan", "max", "setting", "balance" or "price_limit".
public struct AutoQuote: Sendable, Equatable {
    public let minutes: Double, seconds: Int
    public let reason: String
    public let cappedBy: String?
    public let askedSeconds: Int?
    public init(minutes: Double, seconds: Int? = nil, reason: String = "media", cappedBy: String? = nil, askedSeconds: Int? = nil) {
        self.minutes = minutes; self.seconds = seconds ?? Quote.roundedInt(minutes * 60); self.reason = reason; self.cappedBy = cappedBy; self.askedSeconds = askedSeconds
    }
    /// Nil when the answer has no usable `minutes`.
    init?(json o: [String: Any]?) {
        guard let o, let m = Quote.num(o["minutes"]), m > 0 else { return nil }
        let cap = (o["capped_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.init(minutes: m, seconds: Quote.int(o["seconds"]), reason: (o["reason"] as? String) ?? "media", cappedBy: cap, askedSeconds: Quote.int(o["asked_seconds"]))
    }
}

public enum AutoLength {
    /// Offered only where the server says so (`lengths.auto`, the knob `auto_length_on`) AND the quote exists (Auto has no number without it). An older server has no field: hidden.
    public static func offered(_ caps: CreateCapabilities) -> Bool { caps.lengths.auto && caps.quote }

    /// Auto is the default once something is attached (a photo or a video); with nothing attached the preset stays. A choice made by hand (`pick`: true Auto, false a preset) always wins.
    public static func selected(offered: Bool, pick: Bool?, attached: Int) -> Bool { offered && (pick ?? (attached > 0)) }

    /// The minutes the screen works with: Auto's number once the server said it (the last good answer stays while a new one is on its way), else the form's own length.
    public static func minutes(on: Bool, result: QuoteResult?, fallback: Double) -> Double { on ? (result?.auto?.minutes ?? fallback) : fallback }

    /// The options as Create sends them: with Auto the request says `auto` (the server resolves it with the function the quote used); `minutes` stays the number shown.
    public static func forRequest(_ o: CreateOptions, on: Bool, minutes: Double) -> CreateOptions {
        guard on else { return o }
        var out = o; out.minutes = minutes; out.autoLength = true
        return out
    }

    /// A length as Auto names it: "45 s", "2 min", and "2:15 min" between whole minutes (the server's steps are 5 s and 15 s: 2.25 is not "2 min").
    public static func length(_ minutes: Double) -> String {
        let s = Quote.roundedInt(minutes * 60)
        if s < 60 { return "\(s) s" }
        return s % 60 == 0 ? "\(s / 60) min" : String(format: "%d:%02d min", s / 60, s % 60)
    }

    /// What the Length pill says: "Auto · about 2 min" once the number is in, plain "Auto" before it.
    public static func pill(_ result: QuoteResult?) -> String { result?.auto.map { tr("len.auto_about", length($0.minutes)) } ?? tr("len.auto") }
    /// The row in the Length menu: "about 2 min" (nil until the first answer).
    public static func menuDetail(_ result: QuoteResult?) -> String? { result?.auto.map { tr("len.auto_menu", length($0.minutes)) } }

    /// The line under the pills while Auto is chosen: what it does, or the one thing that held it back.
    public static func note(_ result: QuoteResult?, planMaxMinutes: Double?) -> String {
        let a = result?.auto
        if a?.reason == "asked", let s = a?.askedSeconds { return tr("len.auto_asked", length(Double(s) / 60)) }
        if a?.cappedBy == "balance" { return tr("len.auto_balance") }
        if a?.cappedBy == "plan", let a { return tr("len.auto_plan", length(planMaxMinutes ?? a.minutes)) }
        return tr("len.auto_note")
    }
}
