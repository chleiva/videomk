import Foundation

// R216 (docs/MEDIA_LARGE_VIDEO_UPLOAD_2026-11-29.md): the size of a file in plain words, the speed the line really did and the metered rule. Pure logic, no UIKit. R252: the confirmation sheet this once fed is gone.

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

/// Sizes in plain words ("6.4 GB") for the messages about a file (R252: there is no question before an upload any more, so nothing here advises; the size is only information).
public enum RawUploadAdvice {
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

/// The one gate every way of adding videos goes through (after the files are on the phone and their sizes are known): what is too big is refused at once, the rest goes into the queue.
public enum RawPickGate {
    public struct Outcome: Sendable, Equatable {
        public let ok: [RawItem]
        public let tooBig: [RawItem]
    }

    public static func decide(_ picks: [RawItem], maxBytes: Int) -> Outcome {
        Outcome(ok: picks.filter { $0.size <= maxBytes }, tooBig: picks.filter { $0.size > maxBytes })
    }
}
