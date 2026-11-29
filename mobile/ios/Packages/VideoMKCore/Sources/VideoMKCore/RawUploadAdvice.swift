import Foundation

// R216 (docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md): what a person is told before a big video goes up. Pure logic, no UIKit: the size in plain words, the time it should take on
// THIS connection (only when we have really seen its speed: a number is never invented), and, on mobile data, how much it will use. The sheet is shown only from `RawVideoRules.confirmBytes`.

/// The connection as the queue sees it. The app wraps `NWPathMonitor` (`isExpensive || isConstrained` = metered); tests use a fake.
public protocol RawNetworkState: Sendable {
    func isMetered() -> Bool
}

public struct AlwaysUnmetered: RawNetworkState { public init() {}; public func isMetered() -> Bool { false } }

/// Where the last observed upload speed lives (bytes per second). The app keeps it in UserDefaults; tests in memory.
public protocol UploadSpeedStoring: Sendable {
    var bytesPerSecond: Double? { get }
    func save(_ bytesPerSecond: Double)
}

public final class MemorySpeedStore: UploadSpeedStoring, @unchecked Sendable {
    private let lock = NSLock(); private var value: Double?
    public init(_ initial: Double? = nil) { value = initial }
    public var bytesPerSecond: Double? { lock.withLock { value } }
    public func save(_ bytesPerSecond: Double) { lock.withLock { value = bytesPerSecond } }
}

public final class DefaultsSpeedStore: UploadSpeedStoring, @unchecked Sendable {
    private let defaults: UserDefaults, key: String
    public init(defaults: UserDefaults = .standard, key: String = "vmk.raw.upload_bps") { self.defaults = defaults; self.key = key }
    public var bytesPerSecond: Double? { let v = defaults.double(forKey: key); return v > 0 ? v : nil }
    public func save(_ bytesPerSecond: Double) { defaults.set(bytesPerSecond, forKey: key) }
}

/// The exponential moving average of what the line really did (alpha 0.3: a few parts settle it, one slow part does not dominate).
public enum UploadSpeed {
    public static let alpha = 0.3
    public static func blend(old: Double?, sample: Double) -> Double { old.map { (1 - alpha) * $0 + alpha * sample } ?? sample }

    /// Records one finished part or POST. Small transfers (under `speedSampleBytes`) say nothing about the speed and are ignored, and so is a zero or negative time.
    @discardableResult public static func record(bytes: Int, seconds: Double, into store: any UploadSpeedStoring) -> Double? {
        guard bytes >= RawVideoRules.speedSampleBytes, seconds > 0 else { return nil }
        let next = blend(old: store.bytesPerSecond, sample: Double(bytes) / seconds)
        store.save(next)
        return next
    }
}

public struct RawUploadAdvice: Sendable, Equatable {
    /// True from `RawVideoRules.confirmBytes` of picks together: below it, videos are added without a question.
    public let needsConfirm: Bool
    /// "6.4 GB" (all the picks together).
    public let sizeText: String
    /// "About 25 min on this connection"; nil when the speed was never seen.
    public let estimateText: String?
    /// On mobile data: "You are on mobile data. This will use 6.4 GB."
    public let mobileDataLine: String?
    public let metered: Bool
    public let count: Int

    /// "Add 1 video?" / "Add 3 videos?"
    public var title: String { tr(count == 1 ? "mvid.advice.title.one" : "mvid.advice.title.n", count) }
    /// "6.4 GB · About 25 min on this connection" (the time is left out when unknown).
    public var body: String { [sizeText, estimateText].compactMap { $0 }.joined(separator: " · ") }

    public static func make(totalBytes: Int, count: Int, metered: Bool, bytesPerSecond: Double?) -> RawUploadAdvice {
        let size = sizeText(totalBytes)
        return RawUploadAdvice(needsConfirm: totalBytes >= RawVideoRules.confirmBytes, sizeText: size,
                               estimateText: bytesPerSecond.flatMap { $0 > 0 ? estimate(seconds: Double(totalBytes) / $0) : nil },
                               mobileDataLine: metered ? tr("mvid.advice.mobile", size) : nil, metered: metered, count: count)
    }

    /// Decimal units, one decimal for gigabytes unless whole: "20 GB", "6.4 GB", "24.8 GB"; "640 MB". (The meter's own format rounds from 10 GB, which would hide "12.4".)
    public static func sizeText(_ bytes: Int) -> String {
        let b = Double(max(0, bytes)), loc = Localization.shared.locale
        if b >= 1e9 {
            let tenths = (b / 1e8).rounded() / 10
            return (tenths == tenths.rounded() ? Int(tenths).formatted(.number.locale(loc)) : tenths.formatted(.number.precision(.fractionLength(1)).locale(loc))) + " GB"
        }
        if b >= 1e6 { return Int((b / 1e6).rounded()).formatted(.number.locale(loc)) + " MB" }
        return Int((b / 1e3).rounded()).formatted(.number.locale(loc)) + " KB"
    }

    /// "Under a minute", "About 25 min", "About 2 h 10 min", "About 3 h" (always "on this connection", except under a minute).
    public static func estimate(seconds: Double) -> String {
        let minutes = Int((max(0, seconds) / 60).rounded())
        if seconds < 60 || minutes < 1 { return tr("mvid.advice.est.under") }
        if minutes < 60 { return tr("mvid.advice.est.min", minutes) }
        let h = minutes / 60, m = minutes % 60
        return m == 0 ? tr("mvid.advice.est.h", h) : tr("mvid.advice.est.hmin", h, m)
    }
}

/// Metered = the system says the path is expensive (mobile data, personal hotspot) or constrained (Low Data Mode). The app feeds `NWPath` into this.
public enum RawNetworkRule {
    public static func metered(expensive: Bool, constrained: Bool) -> Bool { expensive || constrained }
}

/// The one gate every way of adding videos goes through (after the files are on the phone and their sizes are known): what is too big is refused at once, the rest is added
/// directly when small, or offered with the advice when the picks together reach `RawVideoRules.confirmBytes`.
public enum RawPickGate {
    public struct Outcome: Sendable, Equatable {
        public let ok: [RawItem]
        public let tooBig: [RawItem]
        public let advice: RawUploadAdvice
        public var needsConfirm: Bool { advice.needsConfirm && !ok.isEmpty }
    }

    public static func decide(_ picks: [RawItem], maxBytes: Int, metered: Bool, bytesPerSecond: Double?) -> Outcome {
        let big = picks.filter { $0.size > maxBytes }, ok = picks.filter { $0.size <= maxBytes }
        return Outcome(ok: ok, tooBig: big, advice: .make(totalBytes: ok.reduce(0) { $0 + $1.size }, count: ok.count, metered: metered, bytesPerSecond: bytesPerSecond))
    }
}
