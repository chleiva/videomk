import Foundation

// R252 (spec 3.6): the network rule of every upload on the phone, as ONE small object the photo queue and the phone videos ask (the Android twin is core/UploadGate.kt).
//   * No connection: "Waiting for connection"; it resumes by itself when one is back. Never a failure.
//   * Mobile data (metered: NWPath.isExpensive or isConstrained): an upload waits for Wi-Fi when MORE THAN 100 MB are still to send in total ("Waiting for Wi-Fi"), unless the person tapped
//     "Use mobile data" (this session, for what is queued) or chose "Always upload" in Settings. Less than that just goes. No dialog, no sheet, no toast, ever.

/// What the phone's connection is right now.
public struct UploadNet: Sendable, Equatable {
    public var online: Bool, metered: Bool
    public init(online: Bool, metered: Bool) { self.online = online; self.metered = metered }
}

/// The Settings row "Uploads on mobile data".
public enum MobilePolicy: String, Sendable, Equatable, CaseIterable {
    case waitForWifi, always
    public static let defaultsKey = "vmk_uploads_mobile"
    public static func load(_ d: UserDefaults = .standard) -> MobilePolicy { d.string(forKey: defaultsKey).flatMap(MobilePolicy.init(rawValue:)) ?? .waitForWifi }
    public func save(_ d: UserDefaults = .standard) { d.set(rawValue, forKey: Self.defaultsKey) }
}

public enum UploadRules {
    /// "More than 100 MB still to send in total" (spec 3.6).
    public static let bigBytes: Int64 = 100 * 1024 * 1024

    public enum Hold: Sendable, Equatable { case none, offline, wifi }

    /// Why an upload must wait right now, or `.none`. `bytesLeft` is everything still to send (photos and clips together). `mobileOK`: "Use mobile data" was tapped.
    public static func hold(net: UploadNet, bytesLeft: Int64, policy: MobilePolicy, mobileOK: Bool) -> Hold {
        if !net.online { return .offline }
        if net.metered, policy == .waitForWifi, !mobileOK, bytesLeft > bigBytes { return .wifi }
        return .none
    }
}

/// The shared rule object. Every sender `report`s how many bytes it still has to send (under its own key), asks `hold()` before it starts a part, and waits in `awaitOpen`. A change of connection, of
/// policy or of the bytes left wakes the waiting ones. `useMobileData()` applies to what is queued now: it is forgotten as soon as nothing is left to send.
public final class UploadGate: @unchecked Sendable {
    private let lock = NSLock()
    private var left: [String: Int64] = [:]
    private var mobileOK = false
    private var version = 0
    private var waiters: [CheckedContinuation<Void, Never>] = []
    private var observers: [UUID: @Sendable () -> Void] = [:]
    private let net: @Sendable () -> UploadNet
    private let policy: @Sendable () -> MobilePolicy

    public init(net: @escaping @Sendable () -> UploadNet, policy: @escaping @Sendable () -> MobilePolicy = { .waitForWifi }) { self.net = net; self.policy = policy }

    /// Bumps on every change that can lift or start a hold (the connection, the policy, the bytes left, "Use mobile data"). Wakes everyone who waits and tells the observers.
    public func bump() {
        let (w, o): ([CheckedContinuation<Void, Never>], [@Sendable () -> Void]) = lock.withLock { version += 1; let w = waiters; waiters = []; return (w, Array(observers.values)) }
        w.forEach { $0.resume() }
        o.forEach { $0() }
    }

    /// `key` has `bytes` still to send (0 or less: nothing).
    public func report(_ key: String, bytes: Int64) {
        let changed: Bool = lock.withLock {
            let before = left[key]
            if bytes <= 0 { left[key] = nil } else { left[key] = bytes }
            if left.isEmpty { mobileOK = false }
            return before != left[key]
        }
        if changed { bump() }
    }

    public func totalLeft() -> Int64 { lock.withLock { left.values.reduce(0, +) } }
    public func current() -> UploadNet { net() }
    public var mobileDataAllowed: Bool { lock.withLock { mobileOK } }

    public func hold() -> UploadRules.Hold { UploadRules.hold(net: net(), bytesLeft: totalLeft(), policy: policy(), mobileOK: mobileDataAllowed) }

    /// "Use mobile data": send what is queued now.
    public func useMobileData() { lock.withLock { mobileOK = true }; bump() }

    /// Calls `f` after every change that can lift or start a hold. Returns a token for `unobserve`.
    @discardableResult public func observe(_ f: @escaping @Sendable () -> Void) -> UUID { let id = UUID(); lock.withLock { observers[id] = f }; return id }
    public func unobserve(_ id: UUID) { lock.withLock { observers[id] = nil } }

    /// Returns when nothing holds; while something does, `onHold` says what (again whenever it changes).
    public func awaitOpen(onHold: @Sendable (UploadRules.Hold) -> Void = { _ in }) async {
        while !Task.isCancelled {
            let v = lock.withLock { version }
            let h = hold()
            if h == .none { return }
            onHold(h)
            await withTaskCancellationHandler {
                await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in
                    let resumeNow: Bool = lock.withLock { if version != v || Task.isCancelled { return true }; waiters.append(c); return false }
                    if resumeNow { c.resume() }
                }
            } onCancel: { [self] in
                let w = lock.withLock { let w = waiters; waiters = []; return w }
                w.forEach { $0.resume() }      // a cancelled waiter must not stay parked until the next change
            }
        }
    }
}
