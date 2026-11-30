import Foundation
import Network
import VideoMKCore

/// R252 (spec 3.6): the ONE network rule of the uploads on this phone, with the phone's own connection behind it. `UploadGate` (VideoMKCore) holds the rule; this watches `NWPathMonitor`:
/// offline = wait; metered (`isExpensive`: cellular or a hotspot, `isConstrained`: Low Data Mode) with more than 100 MB still to send = wait for Wi-Fi unless the person tapped "Use mobile data" this session
/// or chose "Always upload" in Settings. No modal, ever.
final class UploadCenter: @unchecked Sendable {
    static let shared = UploadCenter()
    let gate: UploadGate
    private let monitor = NWPathMonitor()
    private let state = Box()

    private final class Box: @unchecked Sendable {
        private let lock = NSLock(); private var n = UploadNet(online: true, metered: false)
        var value: UploadNet { get { lock.withLock { n } } set { lock.withLock { n = newValue } } }
    }

    private init() {
        let box = state
        gate = UploadGate(net: { box.value }, policy: { MobilePolicy.load() })
        #if DEBUG
        // screenshots: `VMK_DEBUG_NET=wifi` (on mobile data with 150 MB still to send: "Waiting for Wi-Fi"), `offline` ("Waiting for connection")
        switch ProcessInfo.processInfo.environment["VMK_DEBUG_NET"] {
        case "wifi": box.value = UploadNet(online: true, metered: true); gate.report("debug", bytes: 150 * 1024 * 1024); return
        case "offline": box.value = UploadNet(online: false, metered: false); return
        default: break
        }
        #endif
        monitor.pathUpdateHandler = { [weak self] path in
            guard let self else { return }
            self.state.value = UploadNet(online: path.status == .satisfied, metered: path.isExpensive || path.isConstrained)
            self.gate.bump()
        }
        monitor.start(queue: DispatchQueue(label: "com.videomk.app.uploadcenter.path"))
    }

    /// The Settings row changed.
    func policyChanged() { gate.bump() }
}
