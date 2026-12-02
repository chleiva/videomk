import AVFoundation
import PhotosUI
import SwiftUI
import VideoMKCore

/// What the Photos picker hands over for a video: a private file under a random name in our own folder (the person's file name is never kept on disk).
/// R207: only the first seconds of a clip are used (R252: the server's `video_upload.used_seconds`), so a BIG original (a long video, 4K) is never copied whole into the temp folder (disk is tight, a 30 minute
/// video is gigabytes): its first seconds are cut straight from the file the picker handed over, and that small file is the clip. A small original is copied as before. When the cut cannot be made the
/// original is copied only if it is small enough to be a clip; otherwise `PickedMovieError(.cutFailed)` says so in plain words.
struct PickedMovie: Transferable {
    let url: URL
    /// R296: when the ORIGINAL was filmed, read BEFORE any cut (the cut's own creation time is the moment of the cut, never the filming). Nil without a believable time or with the Settings switch for dates off.
    var filmed: VideoWhen? = nil
    static var directory: URL { FileManager.default.temporaryDirectory.appendingPathComponent("VMKClips", isDirectory: true) }
    /// Above this the original is cut, not copied: the first seconds never need more.
    static let copyWholeUpTo = 40 * 1024 * 1024
    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(contentType: .movie) { movie in SentTransferredFile(movie.url) } importing: { received in
            try await PickedMovie.ingest(received.file)
        }
    }

    /// What the picker's callback does with the file the system hands over (it is deleted by the system when the callback returns): a small one is copied, a big one is cut. Its own function so
    /// the debug runs of R289 take exactly the same road as a real pick.
    static func ingest(_ file: URL) async throws -> PickedMovie {
        try FileManager.default.createDirectory(at: PickedMovie.directory, withIntermediateDirectories: true)
        var filmed: VideoWhen?
        if PhotoMetaSettings.dates() { filmed = await RawProbe.filmed(AVURLAsset(url: file), locations: PhotoMetaSettings.locations()) }      // R352: the place too, from the ORIGINAL before any cut (the cut drops it)      // header only, off the original
        let size = (try? file.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
        if size > PickedMovie.copyWholeUpTo {
            let cut = PickedMovie.directory.appendingPathComponent("\(UUID().uuidString).mp4")
            if await ClipCutter.cut(file, to: cut, seconds: Double(VideoClipRules.usedSeconds), keepAudio: true) { return PickedMovie(url: cut, filmed: filmed) }
            guard size <= 150 * 1024 * 1024 else { throw PickedMovieError(.cutFailed) }      // too big to be a clip as it is, and the first seconds could not be cut
        }
        let ext = file.pathExtension.isEmpty ? "mov" : file.pathExtension.lowercased()
        let dest = PickedMovie.directory.appendingPathComponent("\(UUID().uuidString).\(ext)")
        try FileManager.default.copyItem(at: file, to: dest)
        return PickedMovie(url: dest, filmed: filmed)
    }
}

/// AVFoundation: read a clip, cut its first seconds without re-encoding, take a poster frame.
struct AVClipMedia: ClipMediaTools {
    func probe(_ file: URL) async -> ClipProbe? {
        let asset = AVURLAsset(url: file)
        guard let duration = try? await asset.load(.duration), duration.isNumeric,
              let video = (try? await asset.loadTracks(withMediaType: .video))?.first else { return nil }
        let audio = (try? await asset.loadTracks(withMediaType: .audio)) ?? []
        let size = (try? await video.load(.naturalSize)) ?? .zero
        let transform = (try? await video.load(.preferredTransform)) ?? .identity
        let upright = size.applying(transform)
        return ClipProbe(duration: duration.seconds, hasAudio: !audio.isEmpty, width: Int(abs(upright.width)), height: Int(abs(upright.height)), thumbnail: await Self.poster(asset, duration: duration.seconds))
    }

    func thumbnail(_ file: URL) async -> Data? {
        let asset = AVURLAsset(url: file)
        guard let d = try? await asset.load(.duration) else { return nil }
        return await Self.poster(asset, duration: d.seconds)
    }

    /// A frame about half a second in (the first one for a very short clip), at most 384 px.
    private static func poster(_ asset: AVAsset, duration: Double) async -> Data? {
        let gen = AVAssetImageGenerator(asset: asset)
        gen.appliesPreferredTrackTransform = true
        gen.maximumSize = CGSize(width: 384, height: 384)
        let at = CMTime(seconds: duration > 1.2 ? 0.5 : 0, preferredTimescale: 600)
        var frame = try? await gen.image(at: at).image
        if frame == nil { frame = try? await gen.image(at: .zero).image }
        guard let image = frame else { return nil }
        return UIImage(cgImage: image).jpegData(compressionQuality: 0.82)
    }

    /// The first `seconds` as an MP4, highest fidelity first (see `ClipCutter`).
    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool { await ClipCutter.cut(src, to: dst, seconds: seconds, keepAudio: keepAudio) }
}


/// A video from the system picker, as the pick flow needs it (the file is copied into our own private folder inside the callback, see `PickedMovie`).
struct PickerMovieSource: PickedMovieSource, @unchecked Sendable {
    let item: PhotosPickerItem
    func loadMovie() async throws -> URL {
        guard let movie = try await item.loadTransferable(type: PickedMovie.self) else { throw CocoaError(.fileReadUnknown) }
        return movie.url
    }
    func loadMovieWithTime() async throws -> (url: URL, filmed: VideoWhen?) {
        guard let movie = try await item.loadTransferable(type: PickedMovie.self) else { throw CocoaError(.fileReadUnknown) }
        return (movie.url, movie.filmed)
    }
}

/// R371: a video chosen in Files, as the clip road needs it: copied to a private file first, then read and cut exactly like a picked one; the copy is removed.
struct FileMovieSource: PickedMovieSource, @unchecked Sendable {
    let url: URL
    func loadMovie() async throws -> URL { try await loadMovieWithTime().url }
    func loadMovieWithTime() async throws -> (url: URL, filmed: VideoWhen?) {
        let staged = try FileMovieStage.copy(url)
        defer { try? FileManager.default.removeItem(at: staged) }
        let movie = try await PickedMovie.ingest(staged)
        return (movie.url, movie.filmed)
    }
}

/// The videos of one "From your phone" pick (the picker returns photos and videos together; the photos go the photo way): the tiles appear at once; the picker copies the files one
/// after the other, each is cut to the server's first seconds and goes up by itself, with no question. Clips and VideoMK library videos share the one total, enforced by `allowance`.
/// R207: whatever does not go in is said in one plain sentence under the strip (never only to VoiceOver, never nothing).
@MainActor func attachPickedVideos(_ picked: [PhotosPickerItem], to create: CreateModel, seqs: [Int?] = []) {
    guard !picked.isEmpty else { return }
    Haptics.play(.selection)
    Task {
        let say: @MainActor (String) -> Void = { message in Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: message); create.photos.say(message) }
        // R315: where the server takes whole files, a video longer than the light threshold is NOT cut: it goes up whole; a short one keeps the clip road (the road is chosen as each file arrives)
        if let whole = create.whole, create.caps.videoUpload?.wholeFile == true { await whole.start(); await whole.attach(picked, seqs: seqs, clips: create.clips, say: say) }
        else { await VideoPick.attach(picked.map(PickerMovieSource.init), to: create.clips, seqs: seqs, say: say) }
    }
}

/// R371: the same for videos chosen in Files (same road choice: whole or clip, same R357 de-duplication, same messages).
@MainActor func attachFileVideos(_ files: [URL], to create: CreateModel, seqs: [Int?] = []) {
    guard !files.isEmpty else { return }
    Haptics.play(.selection)
    Task {
        let say: @MainActor (String) -> Void = { message in Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: message); create.photos.say(message) }
        if let whole = create.whole, create.caps.videoUpload?.wholeFile == true { await whole.start(); await whole.attach(files: files, seqs: seqs, clips: create.clips, say: say) }
        else { await VideoPick.attach(files.map(FileMovieSource.init), to: create.clips, seqs: seqs, say: say) }
    }
}

/// The "Clip ready" announcement, as one modifier so the Create screen stays light.
struct ClipAttachments: ViewModifier {
    let create: CreateModel

    func body(content: Content) -> some View {
        content
            .onChange(of: create.clips.readyCount) { old, new in
                if new > old { Haptics.play(.uploadDone) }
            }
    }
}
