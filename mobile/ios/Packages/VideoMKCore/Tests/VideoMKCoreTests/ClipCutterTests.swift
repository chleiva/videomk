import AVFoundation
import Foundation
import Testing
@testable import VideoMKCore

/// The first-5-seconds cut on the real AVFoundation with the big clips the owner's phone makes: 4K HEVC 10-bit (HDR colour tags), 4K H.264 60 fps with rotation, a vertical 1080p. The
/// fixtures are made with ffmpeg in the test's own temporary folder (nothing committed, nothing large in the repository); the suite is skipped where there is no ffmpeg.
private let ffmpeg: String? = ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/usr/bin/ffmpeg"].first { FileManager.default.isExecutableFile(atPath: $0) }

private func make(_ name: String, _ args: [String]) throws -> URL {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("clipcut-fixtures", isDirectory: true)
    try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    let out = dir.appendingPathComponent(name)
    if FileManager.default.fileExists(atPath: out.path) { return out }
    let p = Process(); p.executableURL = URL(fileURLWithPath: ffmpeg!)
    p.arguments = ["-hide_banner", "-loglevel", "error", "-y"] + args + [out.path]
    try p.run(); p.waitUntilExit()
    #expect(p.terminationStatus == 0)
    return out
}

private func hevc() throws -> URL {
    try make("hevc10_4k_7s.mp4", ["-f", "lavfi", "-i", "testsrc2=size=3840x2160:rate=30", "-f", "lavfi", "-i", "sine=frequency=440", "-t", "7", "-c:v", "libx265", "-preset", "ultrafast", "-b:v", "40M",
        "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1", "-x265-params", "log-level=error:colorprim=bt2020:transfer=smpte2084:colormatrix=bt2020nc", "-c:a", "aac", "-shortest"])
}

private struct Facts { var seconds: Double, width: Int, height: Int, hasAudio: Bool, codec: String }
private func facts(_ url: URL) async throws -> Facts {
    let a = AVURLAsset(url: url)
    let v = try #require(try await a.loadTracks(withMediaType: .video).first)
    let size = try await v.load(.naturalSize), t = try await v.load(.preferredTransform)
    let up = size.applying(t)
    let fmt = try await v.load(.formatDescriptions).first
    let sub = fmt.map { CMFormatDescriptionGetMediaSubType($0) } ?? 0
    let codec = String(bytes: [UInt8((sub >> 24) & 255), UInt8((sub >> 16) & 255), UInt8((sub >> 8) & 255), UInt8(sub & 255)], encoding: .ascii) ?? "?"
    return Facts(seconds: try await a.load(.duration).seconds, width: Int(abs(up.width)), height: Int(abs(up.height)), hasAudio: !(try await a.loadTracks(withMediaType: .audio)).isEmpty, codec: codec)
}
private func size(_ u: URL) -> Int { (try? u.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0 }

@Suite(.serialized, .enabled(if: ffmpeg != nil)) struct ClipCutterTests {
    private func dst(_ n: String) -> URL { FileManager.default.temporaryDirectory.appendingPathComponent("cut-\(n)-\(UUID().uuidString).mp4") }

    @Test func fourKHevcTenBitWithSoundKeepsPictureCodecAndSound() async throws {
        let src = try hevc()
        let out = dst("hevc")
        #expect(await ClipCutter.cut(src, to: out, seconds: 5, keepAudio: true))
        let f = try await facts(out)
        #expect(f.seconds > 4.5 && f.seconds < 5.6 && f.width == 3840 && f.height == 2160 && f.hasAudio && f.codec == "hvc1")   // passthrough: still HEVC 4K, no re-encode
        #expect(size(out) < size(src))
    }

    @Test func withoutSoundTheSoundIsLeftOut() async throws {
        let src = try hevc()
        let out = dst("silent")
        #expect(await ClipCutter.cut(src, to: out, seconds: 5, keepAudio: false))
        #expect(try await !facts(out).hasAudio)
    }

    @Test func fourKH264At60fpsKeepsTheRotation() async throws {
        let flat = try make("h264_4k60_flat.mp4", ["-f", "lavfi", "-i", "testsrc2=size=3840x2160:rate=60", "-f", "lavfi", "-i", "sine=frequency=330", "-t", "7", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "60M",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"])
        let rotated = FileManager.default.temporaryDirectory.appendingPathComponent("clipcut-fixtures/h264_4k60_rot90_7s.mp4")
        if !FileManager.default.fileExists(atPath: rotated.path) {
            let p = Process(); p.executableURL = URL(fileURLWithPath: ffmpeg!)
            p.arguments = ["-hide_banner", "-loglevel", "error", "-y", "-display_rotation", "90", "-i", flat.path, "-c", "copy", rotated.path]; try p.run(); p.waitUntilExit()
        }
        let before = try await facts(rotated)
        #expect(before.width == 2160 && before.height == 3840)   // displayed upright: portrait
        let out = dst("rot")
        #expect(await ClipCutter.cut(rotated, to: out, seconds: 5, keepAudio: true))
        let f = try await facts(out)
        #expect(f.width == 2160 && f.height == 3840 && f.seconds > 4.5 && f.seconds < 5.6 && f.codec == "avc1")
    }

    @Test func verticalFullHdCutsAndAClipShorterThanFiveSecondsIsKeptWhole() async throws {
        let src = try make("v1080_8s.mp4", ["-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30", "-f", "lavfi", "-i", "sine=frequency=220", "-t", "8", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "12M", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"])
        let out = dst("v")
        #expect(await ClipCutter.cut(src, to: out, seconds: 5, keepAudio: true))
        let f = try await facts(out); #expect(f.width == 1080 && f.height == 1920 && f.seconds > 4.5 && f.seconds < 5.6)
        let short = try make("v1080_3s.mp4", ["-f", "lavfi", "-i", "testsrc2=size=1080x1920:rate=30", "-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"])
        let out2 = dst("short")
        #expect(await ClipCutter.cut(short, to: out2, seconds: 5, keepAudio: false))
        #expect(try await facts(out2).seconds > 2.8)
    }

    @Test func aFileThatIsNotAVideoFailsCleanlyForTheCutFailedMessage() async throws {
        let junk = FileManager.default.temporaryDirectory.appendingPathComponent("junk-\(UUID().uuidString).mp4")
        try Data(count: 5000).write(to: junk)
        #expect(await ClipCutter.cut(junk, to: dst("junk"), seconds: 5, keepAudio: true) == false)
    }
}
