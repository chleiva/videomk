import AVFoundation
import Foundation
import Testing
@testable import VideoMKCore

/// R289: the cut of the first seconds on the real AVFoundation for every file of a folder (`VMK_STRESS_DIR`), one after the other as the picker hands them over, with the time and the size of each cut.
/// Skipped unless the variable is set (the files are made by hand with ffmpeg: a 10 minute video, a 4K HEVC clip, many 1080p ones). Peak memory is read from outside (`/usr/bin/time -l`).
private let stressDir = ProcessInfo.processInfo.environment["VMK_STRESS_DIR"]

@Suite(.serialized, .enabled(if: stressDir != nil)) struct ClipCutterStressTests {
    @Test func everyFileIsCutToItsFirstSeconds() async throws {
        let dir = URL(fileURLWithPath: try #require(stressDir))
        let files = try FileManager.default.contentsOfDirectory(at: dir, includingPropertiesForKeys: nil).filter { ["mp4", "mov"].contains($0.pathExtension) }.sorted { $0.path < $1.path }
        let out = FileManager.default.temporaryDirectory.appendingPathComponent("stress-cuts", isDirectory: true)
        try? FileManager.default.removeItem(at: out); try FileManager.default.createDirectory(at: out, withIntermediateDirectories: true)
        var failed = 0
        for f in files {
            let dst = out.appendingPathComponent(UUID().uuidString + ".mp4")
            let t0 = Date()
            let ok = await ClipCutter.cut(f, to: dst, seconds: 15, keepAudio: true)
            let bytes = (try? dst.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
            print("STRESS \(f.lastPathComponent) ok=\(ok) cut_bytes=\(bytes) secs=\(String(format: "%.2f", Date().timeIntervalSince(t0)))")
            if !ok { failed += 1 }
            try? FileManager.default.removeItem(at: dst)
        }
        try? FileManager.default.removeItem(at: out)
        #expect(failed == 0)
    }
}
