#if DEBUG
import Foundation
import VideoMKCore

// R289: debug-only stand-ins so a folder of generated videos can go down the real "From your phone" road in the simulator (the system picker cannot be driven from outside). Compiled out of Beta and Release.

/// A picked video: the file is copied to a throw-away place first (as the system's picker hands over a file it deletes afterwards), then goes through the same `PickedMovie.ingest` as a real pick.
struct DebugFileSource: PickedMovieSource {
    let file: URL
    func loadMovie() async throws -> URL {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("VMKPickerFake", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let copy = dir.appendingPathComponent("\(UUID().uuidString).\(file.pathExtension)")
        try FileManager.default.copyItem(at: file, to: copy)
        defer { try? FileManager.default.removeItem(at: copy) }
        return try await PickedMovie.ingest(copy).url
    }
}

/// The clip server of the debug runs: every slot is granted and every clip is ready at once.
struct DebugClipAPI: ClipServing {
    func createSlot(size: Int, contentType: String, useAudio: Bool, sha256: String?) async throws -> ClipSlotAnswer {
        .slot(id: "dbg-" + UUID().uuidString.prefix(8).lowercased(), url: URL(string: "https://fake.invalid/up")!, fields: ["key": "k"], clipsLeftToday: nil)
    }
    func analyse(id: String) async throws -> ClipInfo { ClipInfo(id: id, status: "ready", useAudio: true, duration: 15, sourceDuration: 15, trimmed: true, hasAudio: true, audioUsed: true, width: 1920, height: 1080) }
    func status(id: String) async throws -> ClipInfo { try await analyse(id: id) }
    func delete(id: String) async throws {}
}

/// "Uploads" like the real one up to the network: writes a body file to disk, waits a moment, deletes it.
struct DebugClipUploader: ClipUploading {
    func upload(file: URL, to url: URL, fields: [String: String], contentType: String, progress: @escaping @Sendable (Double) -> Void) async throws {
        let body = file.deletingLastPathComponent().appendingPathComponent("\(UUID().uuidString).body")
        defer { try? FileManager.default.removeItem(at: body) }
        try FileManager.default.copyItem(at: file, to: body)      // the real uploader writes the form body to disk as well
        for i in 1...4 { try await Task.sleep(for: .milliseconds(150)); progress(Double(i) / 4) }
    }
}
#endif
