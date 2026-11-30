import AVFoundation
import VideoMKCore

/// Watches one AVPlayer and tells the rating logic when the video was really watched to the end (rule in `PlaybackCompletion`).
/// Also keeps `model.isPlayingVideo` honest so the system review request is never asked over playback.
@MainActor final class PlaybackWatcher {
    private weak var player: AVPlayer?
    private var token: Any?
    private var endObserver: NSObjectProtocol?
    private var statusObserver: NSKeyValueObservation?
    private var completion = PlaybackCompletion()
    private let onComplete: () -> Void
    private let onPlaying: (Bool) -> Void

    init(player: AVPlayer, onPlaying: @escaping (Bool) -> Void, onComplete: @escaping () -> Void) {
        self.player = player; self.onComplete = onComplete; self.onPlaying = onPlaying
        token = player.addPeriodicTimeObserver(forInterval: CMTime(seconds: 0.5, preferredTimescale: 600), queue: .main) { [weak self] time in
            MainActor.assumeIsolated { self?.sample(time.seconds) }
        }
        endObserver = NotificationCenter.default.addObserver(forName: .AVPlayerItemDidPlayToEndTime, object: player.currentItem, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { if let d = self?.duration { self?.sample(d) } }
        }
        statusObserver = player.observe(\.timeControlStatus, options: [.initial, .new]) { [weak self] p, _ in
            let playing = p.timeControlStatus != .paused
            Task { @MainActor in self?.onPlaying(playing) }
        }
    }

    private var duration: Double? { player?.currentItem?.duration.seconds }

    private func sample(_ position: Double) {
        guard !completion.isComplete, let d = duration else { return }
        if completion.observe(position: position, duration: d) { onComplete() }
    }

    func stop() {
        if let token, let player { player.removeTimeObserver(token) }
        token = nil
        if let endObserver { NotificationCenter.default.removeObserver(endObserver) }
        endObserver = nil; statusObserver = nil
        onPlaying(false)
    }
}
