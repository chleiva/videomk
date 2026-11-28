import AVFoundation
import Foundation

/// The first seconds of a video clip as an MP4, for the clips a person adds (docs/VIDEO_UPLOAD_2026-11-28.md section 12). Highest fidelity first:
/// 1. `AVAssetExportPresetPassthrough`: the original samples, no re-encode (H.264 or HEVC, 4K, 10-bit, HDR and the orientation pass through);
/// 2. `AVAssetExportPresetHighestQuality` over the same range when the first fails or yields something implausible (a re-encode that keeps the orientation).
/// Without `keepAudio` the sound is left out in both. Pure AVFoundation, so it is tested on the Mac with real 4K files (`ClipCutterTests`).
public enum ClipCutter {
    public static func cut(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool {
        for preset in [AVAssetExportPresetPassthrough, AVAssetExportPresetHighestQuality] {
            if await export(src, to: dst, seconds: seconds, keepAudio: keepAudio, preset: preset), await plausible(dst, seconds: seconds) { return true }
            try? FileManager.default.removeItem(at: dst)
        }
        return false
    }

    private static func export(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool, preset: String) async -> Bool {
        let asset = AVURLAsset(url: src)
        let comp = AVMutableComposition()
        guard let video = (try? await asset.loadTracks(withMediaType: .video))?.first,
              let vt = comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid) else { return false }
        do {
            let full = try await asset.load(.duration)
            let cut = CMTimeRange(start: .zero, duration: CMTimeMinimum(CMTime(seconds: seconds, preferredTimescale: 600), full))
            try vt.insertTimeRange(cut, of: video, at: .zero)
            vt.preferredTransform = (try? await video.load(.preferredTransform)) ?? .identity
            if keepAudio, let audio = (try? await asset.loadTracks(withMediaType: .audio))?.first, let at = comp.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid) {
                try at.insertTimeRange(cut, of: audio, at: .zero)
            }
        } catch { return false }
        guard let session = AVAssetExportSession(asset: comp, presetName: preset) else { return false }
        try? FileManager.default.removeItem(at: dst)
        session.outputURL = dst; session.outputFileType = .mp4
        nonisolated(unsafe) let box = session
        await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in box.exportAsynchronously { c.resume() } }
        return box.status == .completed
    }

    /// A cut that opens, has a picture and lasts about as long as asked (never nothing, never far more).
    public static func plausible(_ file: URL, seconds: Double) async -> Bool {
        let asset = AVURLAsset(url: file)
        guard let d = try? await asset.load(.duration), d.isNumeric, d.seconds > 0.3, d.seconds <= seconds + 2.5,
              (try? await asset.loadTracks(withMediaType: .video))?.isEmpty == false else { return false }
        return true
    }
}
