import Foundation
import ImageIO
import Testing
import UniformTypeIdentifiers
@testable import VideoMKCore

// R434 (owner, 3 Dec 2026: "Apple iOS crashed after selecting photos from phone to make a new video"; TestFlight crash of 30 Nov, build 57, EXC_BREAKPOINT in `dispatch_assert_queue_fail`):
// the photo picker's intake (`PhotoAttachments.drain`) ran `boundedMap(..., onEach:)` from the main actor and `onEach` appended the prepared photo to the main-actor `PhotoUploadQueue`. `onEach` is documented to run
// on the caller's actor, but the loop of the task group was NOT isolated (a closure is isolated to an actor parameter only when it captures it), so it ran on a cooperative-pool thread and the queue's
// runtime isolation check trapped on the FIRST photo. These tests run the same shape (fake providers instead of PhotosPickerItem, the real preparation and the real queue) with 1, 50 and 500 items.

private func onMainThread() -> Bool { pthread_main_np() == 1 }

private func smallJPEG(_ n: Int) -> Data {
    let ctx = CGContext(data: nil, width: 64, height: 48, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    ctx.setFillColor(CGColor(red: CGFloat(n % 255) / 255, green: 0.4, blue: 0.7, alpha: 1)); ctx.fill(CGRect(x: 0, y: 0, width: 64, height: 48))
    let out = NSMutableData()
    let dest = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(dest, ctx.makeImage()!, nil)
    precondition(CGImageDestinationFinalize(dest))
    return out as Data
}

/// What the picker's items are: something that hands over the original bytes (or nothing: an unreadable or iCloud-failed item).
private typealias FakeProvider = @Sendable () async -> Data?

@MainActor private final class FakeIntake {
    let queue: PhotoUploadQueue
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("intake-\(UUID().uuidString)", isDirectory: true)
    var offMainEach = 0, eachCalls = 0, loading = 0
    private(set) var attached: [String] = []

    init() {
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        queue = PhotoUploadQueue(send: { key, _ in "id-" + key }, gate: UploadGate(net: { UploadNet(online: true, metered: false) }), retryWait: { _ in }, offlineLook: { try? await Task.sleep(for: .milliseconds(20)) })
    }

    /// The shape of `PhotoAttachments.drain`: a bounded, detached preparation, each result appended to the main-actor queue as it finishes.
    func drain(_ providers: [FakeProvider]) async -> Int {
        loading = providers.count
        let dir = self.dir
        let prepared: [String?] = await boundedMap(providers, concurrency: PhotoLimits.prepareParallelism, onEach: { [self] _, id in
            eachCalls += 1; loading -= 1
            if !onMainThread() { offMainEach += 1 }
            if let id { attached.append(id); queue.add(DraftPhoto(id: id, file: dir.appendingPathComponent("\(id).jpg"), bytes: 10)) }   // the call that trapped
        }) { i, provider in
            guard let raw = await provider() else { return nil }
            return await Task.detached(priority: .userInitiated) { () -> String? in
                guard let jpeg = PhotoPrep.jpeg(from: raw) else { return nil }
                let id = "p\(i)"
                try? jpeg.write(to: dir.appendingPathComponent("\(id).jpg"))
                return id
            }.value
        }
        return prepared.compactMap { $0 }.count
    }
}

@MainActor @Suite struct PhotoIntakeIsolationTests {
    @Test func onEachRunsOnTheCallersActorWhenTheCallerIsTheMainActor() async {
        var seen = 0, off = 0
        let out = await boundedMap(Array(0..<60), concurrency: 3, onEach: { _, _ in seen += 1; if !onMainThread() { off += 1 } }) { _, v in
            try? await Task.sleep(for: .milliseconds(Int.random(in: 0...3)))
            return v
        }
        #expect(out == Array(0..<60) && seen == 60 && off == 0, "onEach must run on the main thread: it touches main-actor state")
    }

    @Test(arguments: [1, 50, 500]) func aPickOfNPhotosIsPreparedAndAppendedToTheMainActorQueueWithoutTrapping(n: Int) async {
        let intake = FakeIntake()
        let providers: [FakeProvider] = (0..<n).map { i in { i % 7 == 3 ? nil : smallJPEG(i) } }   // some items cannot be read
        let ok = await intake.drain(providers)
        let expected = (0..<n).filter { $0 % 7 != 3 }.count
        #expect(ok == expected && intake.attached.count == expected)
        #expect(intake.eachCalls == n && intake.offMainEach == 0 && intake.loading == 0)
        #expect(intake.queue.ids.count == expected, "every prepared photo is in the queue, in the order its result arrived")
        for _ in 0..<600 where !intake.queue.idle { try? await Task.sleep(for: .milliseconds(5)) }
        #expect(intake.queue.idle)
        try? FileManager.default.removeItem(at: intake.dir)
    }
}
