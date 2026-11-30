import AVFoundation
import PhotosUI
import SwiftUI
import VideoMKCore

// Videos in My media (R185, docs/MEDIA_VIDEOS_2026-11-28.md section 11). The screens here: the All | Photos | Videos control, the single Add menu, the video tile marks,
// the muted peek on long-press, the viewer page, the "Adding" tiles and the empty states. Wording rule: never check, scan, verify, safe, safety, review or moderation.

// MARK: the control under the search bar

/// All | Photos | Videos with counts. The system segmented control (HIG) while the text is small; at accessibility sizes a menu that names the chosen kind in full
/// (a segmented bar would cut the words).
struct KindFilterBar: View {
    let media: MediaModel
    let counts: MediaCounts?
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        if KindSegments.isVisible(media.summary) {
            let segments = KindSegments.segments(counts: counts)
            let choice = Binding(get: { media.kindFilter }, set: { new in if new != media.kindFilter { Haptics.play(.selection); media.kindFilter = new } })
            Group {
                if typeSize.isAccessibilitySize {
                    Picker(tr("mvid.filter.a11y"), selection: choice) { ForEach(segments) { s in Text(s.label).tag(s.kind).accessibilityLabel(s.spoken) } }
                        .pickerStyle(.menu).tint(Theme.primary).frame(maxWidth: .infinity, minHeight: Theme.minTouch, alignment: .leading)
                } else {
                    Picker(tr("mvid.filter.a11y"), selection: choice) { ForEach(segments) { s in Text(s.label).tag(s.kind).accessibilityLabel(s.spoken) } }
                        .pickerStyle(.segmented).controlSize(.large)
                }
            }
            .padding(.horizontal, Theme.gutter)
            .accessibilityIdentifier("kindFilter")
        }
    }
}

// MARK: Add

/// The one Add control. With videos offered it is one "Add" button (the phone's picker shows photos and videos together, R203); otherwise it stays the old "Add photos" button.
/// The picker belongs to the screen (`photosPicker(isPresented:)`), so the button only raises a flag.
struct AddMediaMenu: View {
    let media: MediaModel
    @Binding var pickerItems: [PhotosPickerItem]
    let onPhotos: () -> Void
    let onVideos: () -> Void
    var prominent = false

    var body: some View {
        let entry = media.videoEntry
        VStack(spacing: Theme.Space.xs) {
            if entry.showsVideos {
                // R203: ONE tap opens the phone's picker with photos and videos together (a video is told apart by its play badge and length); a video the plan cannot take is answered after the pick
                Button(action: onPhotos) {
                    HStack(spacing: Theme.Space.s) { Image(systemName: "plus").accessibilityHidden(true); Text(tr("mvid.add")) }
                        .font(.role(.headline)).foregroundStyle(prominent ? Theme.onPrimary : Theme.primary)
                        .frame(maxWidth: prominent ? nil : .infinity, minHeight: Theme.primaryHeight - 6)
                        .padding(.horizontal, prominent ? Theme.Space.xxl : Theme.Space.xl)
                        .background(prominent ? AnyShapeStyle(Theme.gradient) : AnyShapeStyle(Theme.primaryContainer), in: Capsule())
                        .contentShape(Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(tr("mvid.add")).accessibilityHint(tr("mvid.add.hint")).accessibilityIdentifier("addToLibraryButton")
                if entry == .paused {
                    Label { Text(tr("mvid.add.paused")).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "pause.circle") }
                        .font(.role(.footnote)).foregroundStyle(Theme.textSecondary).frame(maxWidth: .infinity, alignment: .leading).padding(.horizontal, Theme.Space.s)
                        .accessibilityIdentifier("videosPausedNote")
                }
            } else {
                if prominent {
                    Button(action: onPhotos) { Label(tr("media.add_photos"), systemImage: "photo.badge.plus") }
                        .buttonStyle(PrimaryButtonStyle(fullWidth: false))
                        .accessibilityHint(tr("media.add_photos_to_your_library")).accessibilityIdentifier("addToLibraryButton")
                } else {
                    Button(action: onPhotos) { Label(tr("media.add_photos"), systemImage: "photo.badge.plus") }
                        .buttonStyle(TonalButtonStyle())
                        .accessibilityHint(tr("media.add_photos_to_your_library")).accessibilityIdentifier("addToLibraryButton")
                }
            }
        }
    }
}

// MARK: tile marks

/// What marks a video tile: a small play badge in the middle, the length at the bottom left (with a muted speaker when the sound was dropped). Nothing else; photo tiles stay clean.
struct VideoTileMarks: View {
    let photo: LibraryPhoto
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        ZStack {
            Image(systemName: "play.fill").font(.vmk(12, weight: .bold)).foregroundStyle(Theme.onMedia)
                .frame(width: 28, height: 28).background(Theme.mediaInk.opacity(0.5), in: Circle())
                .overlay(Circle().strokeBorder(Theme.onMedia.opacity(0.35), lineWidth: 0.5))
            VStack { Spacer(minLength: 0)
                HStack(spacing: 4) {
                    HStack(spacing: 3) {
                        if VideoLabels.showsMutedMark(photo) { Image(systemName: "speaker.slash.fill").font(.vmk(9, weight: .bold)).accessibilityIdentifier("videoMuted") }
                        else if VideoLabels.showsSoundMark(photo) { Image(systemName: "speaker.wave.2.fill").font(.vmk(9, weight: .bold)).accessibilityIdentifier("videoSound") }
                        Text(DurationFormat.clock(photo.duration)).font(.vmk(12, weight: .semibold).monospacedDigit()).accessibilityIdentifier("videoDuration")
                    }
                    .foregroundStyle(Theme.onMedia).padding(.horizontal, 6).frame(height: 20)
                    .background(Theme.mediaInk.opacity(0.6), in: Capsule())
                    Spacer(minLength: 0)
                }
            }
            .padding(5)
        }
        .dynamicTypeSize(...DynamicTypeSize.xLarge)
        .accessibilityHidden(true)           // the tile's own label says it all
        .allowsHitTesting(false)
    }
}

// MARK: playing

/// A muted or sounded loop of one short clip. `player` appears when it starts.
@MainActor @Observable
final class LoopingPlayer {
    private(set) var player: AVQueuePlayer?
    private(set) var isPlaying = false
    private(set) var progress = 0.0
    @ObservationIgnored private var looper: AVPlayerLooper?
    @ObservationIgnored private var observer: Any?
    @ObservationIgnored private var length = 5.0

    /// `limit`: loop only the first seconds (the peek of a video kept whole: a few seconds of it, never all of a long file).
    func start(url: URL, duration: Double?, muted: Bool = true, limit: Double? = nil) {
        stop()
        length = max(0.5, min(duration ?? 5, limit ?? .infinity))
        let queue = AVQueuePlayer()
        queue.isMuted = muted
        let range = limit.map { CMTimeRange(start: .zero, duration: CMTime(seconds: $0, preferredTimescale: 600)) } ?? .invalid
        looper = AVPlayerLooper(player: queue, templateItem: AVPlayerItem(url: url), timeRange: range)
        observer = queue.addPeriodicTimeObserver(forInterval: CMTime(seconds: 0.1, preferredTimescale: 600), queue: .main) { [weak self] t in
            let seconds = t.seconds
            MainActor.assumeIsolated { guard let self else { return }; if seconds.isFinite { self.progress = min(1, max(0, seconds.truncatingRemainder(dividingBy: self.length) / self.length)) } }
        }
        player = queue
        queue.play(); isPlaying = true
    }

    func toggle() { guard let p = player else { return }; if isPlaying { p.pause() } else { p.play() }; isPlaying.toggle() }
    func pause() { player?.pause(); isPlaying = false }
    func resume() { player?.play(); isPlaying = player != nil }

    func stop() {
        if let observer, let p = player { p.removeTimeObserver(observer) }
        observer = nil
        player?.pause(); looper?.disableLooping(); looper = nil; player = nil; isPlaying = false; progress = 0
    }
}

/// The picture of an AVPlayer, nothing else (our own controls sit over it).
struct PlayerLayerView: UIViewRepresentable {
    let player: AVPlayer?
    var fill = false

    func makeUIView(context: Context) -> PlayerLayerUIView {
        let v = PlayerLayerUIView()
        v.playerLayer.player = player; v.playerLayer.videoGravity = fill ? .resizeAspectFill : .resizeAspect
        return v
    }
    func updateUIView(_ v: PlayerLayerUIView, context: Context) {
        if v.playerLayer.player !== player { v.playerLayer.player = player }
        v.playerLayer.videoGravity = fill ? .resizeAspectFill : .resizeAspect
    }
}

final class PlayerLayerUIView: UIView {
    override class var layerClass: AnyClass { AVPlayerLayer.self }
    var playerLayer: AVPlayerLayer { layer as! AVPlayerLayer }
}

func videoAspect(_ p: LibraryPhoto, fallback: CGFloat = 9.0 / 16) -> CGFloat {
    p.w > 0 && p.h > 0 ? CGFloat(p.w) / CGFloat(p.h) : fallback
}

/// The long-press preview of a video tile: the poster, then the stored copy playing muted on a loop. Reduce Motion (or no link): the poster with a play mark, never autoplay.
struct VideoPeek: View {
    let media: MediaModel
    let photo: LibraryPhoto
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var poster: UIImage?
    @State private var looping = LoopingPlayer()
    @State private var showPoster = true

    private var shape: CGSize {
        let a = min(1.8, max(0.56, videoAspect(photo, fallback: 0.75)))
        return CGSize(width: 300, height: 300 / a)
    }

    var body: some View {
        ZStack {
            Theme.mediaInk
            if let p = looping.player { PlayerLayerView(player: p, fill: true) }
            if let poster, showPoster || reduceMotion { Image(uiImage: poster).resizable().scaledToFill().transition(.opacity) }
            if reduceMotion {
                Image(systemName: "play.fill").font(.vmk(20, weight: .bold)).foregroundStyle(Theme.onMedia).frame(width: 52, height: 52).background(Theme.mediaInk.opacity(0.5), in: Circle())
            }
        }
        .frame(width: shape.width, height: shape.height).clipped()
        .task {
            poster = await media.thumbnail(for: photo)
            guard !reduceMotion else { return }
            guard let item = await media.fullItem(photo), let url = media.playableURL(item.url) else { return }
            looping.start(url: url, duration: photo.duration, muted: true, limit: photo.original ? Double(VideoClipRules.usedSeconds) : nil)
            try? await Task.sleep(for: .milliseconds(450))
            withAnimation(.easeOut(duration: 0.2)) { showPoster = false }
        }
        .onDisappear { looping.stop() }
        .accessibilityLabel(tr("mvid.preview.a11y")).accessibilityIdentifier("videoPeek")
    }
}

// MARK: the viewer page

/// One video in the full-screen viewer: the stored copy on a loop (tap for the play control), and under it what the clip shows, second by second.
/// The stored copy has no sound track in the link the server gives (the kept sound is a separate file), so it plays silent. Reduce Motion: poster and a play button.
struct VideoPage: View {
    let media: MediaModel
    let photo: LibraryPhoto
    let active: Bool
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var detail: LibraryPhoto?
    @State private var poster: UIImage?
    @State private var looping = LoopingPlayer()
    @State private var controls = false
    @State private var showPoster = true
    @State private var unavailable = false
    @State private var linesOpen = false
    @State private var hide: Task<Void, Never>?
    /// A video stored as it is plays as itself (its own sound, the system's controls); only a kept 5 second cut loops silently.
    @State private var original: AVPlayer?

    private var item: LibraryPhoto { detail ?? photo }
    private var isOriginal: Bool { item.original || photo.original }
    private var playing: Bool { isOriginal ? (original?.timeControlStatus != .paused && original != nil) : looping.isPlaying }

    var body: some View {
        GeometryReader { geo in
            ScrollView {
                VStack(alignment: .leading, spacing: Theme.Space.l) {
                    stage(width: geo.size.width - Theme.gutter * 2, maxHeight: geo.size.height * 0.58)
                        .frame(maxWidth: .infinity)
                    info
                }
                .padding(.top, 76).padding(.horizontal, Theme.gutter).padding(.bottom, 150)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
        .task(id: photo.id) {
            poster = await media.thumbnail(for: photo)
            if let d = await media.fullItem(photo) { detail = d } else { unavailable = true }
            sync()
        }
        .onChange(of: active) { _, _ in sync() }
        .onDisappear { looping.stop(); original?.pause(); original = nil; showPoster = true }
    }

    private func stage(width: CGFloat, maxHeight: CGFloat) -> some View {
        let a = videoAspect(photo)
        let h = max(120, min(maxHeight, width / a)), w = min(width, h * a)
        return ZStack {
            Theme.mediaInk
            if let o = original { InlinePlayer(player: o, landscape: a > 1) }
            else if let p = looping.player { PlayerLayerView(player: p) }
            if let poster, showPoster { Image(uiImage: poster).resizable().scaledToFit().transition(.opacity).allowsHitTesting(false) }
            if unavailable {
                Text(tr("mvid.cannot_play")).font(.role(.subhead)).foregroundStyle(Theme.onMedia).multilineTextAlignment(.center).padding(Theme.Space.l)
            }
            if original == nil, controls || (reduceMotion && !playing) || (!unavailable && looping.player == nil && reduceMotion) {
                Button { tapPlay() } label: {
                    Image(systemName: playing ? "pause.fill" : "play.fill").font(.vmk(22, weight: .bold)).foregroundStyle(Theme.onMedia)
                        .frame(width: 60, height: 60).background(Theme.mediaInk.opacity(0.55), in: Circle()).frame(width: Theme.minTouch + 16, height: Theme.minTouch + 16).contentShape(Circle())
                }
                .buttonStyle(.plain).transition(.opacity)
                .accessibilityLabel(playing ? tr("mvid.pause") : tr("mvid.play")).accessibilityIdentifier("videoPlayPause")
            }
            if !isOriginal { VStack { Spacer()
                Capsule().fill(Theme.onMedia.opacity(0.25)).frame(height: 3).overlay(alignment: .leading) { GeometryReader { g in Capsule().fill(Theme.onMedia).frame(width: g.size.width * looping.progress) } }
                    .padding(.horizontal, Theme.Space.m).padding(.bottom, Theme.Space.s).opacity(looping.player == nil ? 0 : 1)
            } }
        }
        .frame(width: w, height: h)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .contentShape(Rectangle())
        .onTapGesture { if original == nil { toggleControls() } }
        .accessibilityElement(children: original == nil ? .ignore : .contain)
        .accessibilityLabel(MediaGrouping.accessibilityLabel(photo))
        .accessibilityAddTraits(.startsMediaSession)
        .accessibilityAction(named: Text(playing ? tr("mvid.pause") : tr("mvid.play"))) { tapPlay() }
        .accessibilityIdentifier("videoStage")
    }

    @ViewBuilder private var info: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            if isOriginal {
                // the video is kept whole; a new video uses a part of it, chosen when it is made
                Label { Text(tr("mvid.viewer.used_note", item.usedSeconds ?? VideoClipRules.usedSeconds)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "clock").foregroundStyle(Theme.textSecondary) }
                    .accessibilityIdentifier("videoUsedNote")
            }
            if let d = item.descriptionText, !d.isEmpty {
                Text(d).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("videoDescription")
            }
            if !item.lines.isEmpty {
                DisclosureGroup(isExpanded: $linesOpen) {
                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        ForEach(Array(item.lines.enumerated()), id: \.offset) { i, line in
                            HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                                Text(DurationFormat.clock(Double(i + 1))).font(.role(.footnote).monospacedDigit()).foregroundStyle(Theme.textSecondary).frame(minWidth: 34, alignment: .leading)
                                Text(line).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                            }
                            .accessibilityElement(children: .combine)
                        }
                    }
                    .padding(.top, Theme.Space.s)
                } label: { Text(tr("mvid.what_happens")).font(.role(.headline)).foregroundStyle(Theme.text).frame(minHeight: Theme.minTouch, alignment: .leading) }
                .tint(Theme.text).accessibilityIdentifier("videoLines")
            }
        }
    }

    private func tapPlay() {
        if isOriginal {
            if let o = original { if o.timeControlStatus == .paused { o.play() } else { o.pause() }; Haptics.play(.selection) } else { startNow() }
            return
        }
        if looping.player == nil { startNow() } else { looping.toggle(); Haptics.play(.selection) }
        scheduleHide()
    }

    private func toggleControls() {
        withAnimation(.easeOut(duration: 0.18)) { controls.toggle() }
        if controls { scheduleHide() }
    }

    private func scheduleHide() {
        hide?.cancel()
        withAnimation(.easeOut(duration: 0.18)) { controls = true }
        hide = Task { try? await Task.sleep(for: .seconds(2.5)); if !Task.isCancelled, looping.isPlaying { withAnimation(.easeOut(duration: 0.25)) { controls = false } } }
    }

    private func startNow() {
        guard let url = media.playableURL(detail?.url) else { unavailable = detail != nil; return }
        if isOriginal {
            PlaybackAudio.prepare()
            let p = AVPlayer(url: url)
            original = p; p.play()
            Task { try? await Task.sleep(for: .milliseconds(450)); withAnimation(.easeOut(duration: 0.2)) { showPoster = false } }
            return
        }
        looping.start(url: url, duration: item.duration, muted: true)
        Task { try? await Task.sleep(for: .milliseconds(450)); withAnimation(.easeOut(duration: 0.2)) { showPoster = false } }
    }

    /// The page in view plays (unless Reduce Motion); a page swiped away stops.
    private func sync() {
        if !active { looping.stop(); original?.pause(); original = nil; showPoster = true; return }
        guard !reduceMotion, detail != nil else { return }
        if isOriginal { if original == nil { startNow() } } else if looping.player == nil { startNow() } else { looping.resume() }
    }
}

// MARK: Adding

/// The videos on their way into the library, over the month grid: a tile at once (the phone's own poster and the real length), ONE status line for the whole batch ("Adding 25 videos,
/// 7 done"), a ring while bytes move, a quiet shimmer while the server finishes, and for each video that did not go in its own sentence with Try again and Remove. One failure never
/// stops the others. Nothing here says check, scan, verify, safe or review.
struct RawVideosSection: View {
    let media: MediaModel
    @Environment(\.horizontalSizeClass) private var sizeClass
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    private var columns: [GridItem] { Array(repeating: GridItem(.flexible(), spacing: 2), count: sizeClass == .regular ? 4 : 3) }

    var body: some View {
        let raw = media.raw
        let batch = raw.shownBatch
        if !raw.isEmpty {
            VStack(spacing: 0) {
                statusLine(batch, count: raw.items.count)
                LazyVGrid(columns: columns, spacing: 2) {
                    ForEach(raw.items) { x in
                        RawVideoTile(item: x, poster: raw.poster(for: x), onRetry: { raw.retry(x.id) }, onRemove: { raw.remove(x.id) })
                    }
                    ForEach(0..<raw.picking, id: \.self) { _ in RawPlaceholderTile() }
                }
                ForEach(raw.failedItems) { x in failure(x, raw) }
            }
            .padding(.bottom, 4)
            .animation(reduceMotion ? nil : .snappy, value: raw.items.map(\.phase))
        }
    }

    @ViewBuilder private func statusLine(_ b: RawBatch, count: Int) -> some View {
        let text: String? = b.active ? RawWords.status(b) : (RawWords.heldLine(b) ?? RawWords.settled(b) ?? (b.failed > 0 ? RawWords.failedLine(b.failed) : nil))
        if let text {
            HStack(spacing: Theme.Space.s) {
                if b.active { LiveSpinner(size: 16) }
                Text(text).font(.role(.body, weight: .bold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, Theme.gutter).padding(.vertical, 10)
            .accessibilityElement(children: .ignore).accessibilityLabel(text).accessibilityAddTraits(.isHeader).accessibilityIdentifier("videoAddingHeader")
        }
    }

    /// One calm card for a video that did not go in: what failed in plain words, then its own way out.
    private func failure(_ x: RawItem, _ raw: RawUploadsModel) -> some View {
        let f = x.failure ?? RawFailure(.other)
        return HStack(alignment: .top, spacing: Theme.Space.m) {
            RawThumb(poster: raw.poster(for: x)).frame(width: 44, height: 44).clipShape(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous)).saturation(0.4).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(f.text).font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                HStack(spacing: Theme.Space.s) {
                    if f.problem.retry { Button(tr("mvid.tile.retry")) { Haptics.play(.selection); raw.retry(x.id) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("videoAddRetry") }
                    Button(tr("mvid.adding.remove")) { raw.remove(x.id) }.buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("videoAddRemove")
                }
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, Theme.Space.m).padding(.vertical, Theme.Space.s)
        .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
        .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.s)
        .accessibilityElement(children: .contain).accessibilityIdentifier("videoAddFailure")
        .onAppear { UIAccessibility.post(notification: .announcement, argument: f.text) }
    }
}

/// The phone's own picture of a video (or a calm square while there is none).
struct RawThumb: View {
    let poster: UIImage?
    var body: some View {
        ZStack {
            Rectangle().fill(Theme.surfaceRaised)
            if let poster { Image(uiImage: poster).resizable().scaledToFill() }
        }
        .clipped()
    }
}

/// A pick whose file is still being moved in: a quiet tile that says it waits.
struct RawPlaceholderTile: View {
    var body: some View {
        Color.clear.aspectRatio(1, contentMode: .fit)
            .overlay { ZStack { Rectangle().fill(Theme.surfaceRaised); ProcessingShimmer() }.clipped() }
            .accessibilityElement(children: .ignore).accessibilityLabel(tr("mvid.raw.a11y.waiting", tr("mvid.a11y.video"))).accessibilityIdentifier("videoAddingTile")
    }
}

struct RawVideoTile: View {
    let item: RawItem
    let poster: UIImage?
    let onRetry: () -> Void
    let onRemove: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var canRetry: Bool { item.phase == .failed && (item.failure?.problem.retry ?? true) }

    var body: some View {
        Color.clear.aspectRatio(1, contentMode: .fit)
            .overlay {
                ZStack {
                    RawThumb(poster: poster)
                    overlay
                    duration
                }
                .clipped()
            }
            .clipped()
            .saturation(item.phase == .failed ? 0.4 : 1)
            .contentShape(Rectangle())
            .onTapGesture { if canRetry { Haptics.play(.selection); onRetry() } }
            .contextMenu { Button(role: .destructive, action: onRemove) { Label(tr("mvid.adding.remove"), systemImage: "xmark") } }
            .accessibilityElement(children: .ignore)
            .accessibilityLabel(RawWords.tile(item))
            .accessibilityAddTraits(canRetry ? .isButton : [])
            .accessibilityAction(named: Text(tr("mvid.adding.remove"))) { onRemove() }
            .accessibilityIdentifier("videoAddingTile")
    }

    /// The real length, bottom left, on every tile (the same chip as a finished video).
    @ViewBuilder private var duration: some View {
        if let d = item.duration, d > 0 {
            VStack { Spacer(minLength: 0)
                HStack {
                    Text(DurationFormat.clock(d)).font(.vmk(12, weight: .semibold).monospacedDigit()).foregroundStyle(Theme.onMedia).padding(.horizontal, 6).frame(height: 20)
                        .background(Theme.mediaInk.opacity(0.6), in: Capsule())
                    Spacer(minLength: 0)
                }
            }
            .padding(5).dynamicTypeSize(...DynamicTypeSize.xLarge).accessibilityHidden(true)
        }
    }

    @ViewBuilder private var overlay: some View {
        switch item.phase {
        case .waiting:
            Theme.mediaInk.opacity(0.3)
            VStack(spacing: 4) {
                Image(systemName: item.held ? "wifi" : "clock").font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.onMedia).frame(width: 34, height: 34).background(Theme.mediaInk.opacity(0.35), in: Circle())
                if item.held { Text(tr("mvid.raw.waiting_wifi")).font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.onMedia).lineLimit(2).multilineTextAlignment(.center).minimumScaleFactor(0.7).dynamicTypeSize(...DynamicTypeSize.xLarge).padding(.horizontal, 4) }
            }
        case .uploading:
            Theme.mediaInk.opacity(0.38)
            ZStack {
                Circle().fill(Theme.mediaInk.opacity(0.3))
                Circle().stroke(Theme.onMedia.opacity(0.3), lineWidth: 3)
                Circle().trim(from: 0, to: max(0.03, item.fraction)).stroke(Theme.onMedia, style: StrokeStyle(lineWidth: 3, lineCap: .round)).rotationEffect(.degrees(-90))
                    .animation(reduceMotion ? nil : .linear(duration: 0.3), value: item.sent)
                Text(verbatim: "\(item.percent)%").font(.vmk(12, weight: .bold).monospacedDigit()).foregroundStyle(Theme.onMedia)
            }
            .frame(width: 46, height: 46)
        case .processing:
            Theme.mediaInk.opacity(0.22)
            ProcessingShimmer()
        case .ready, .duplicate:
            Theme.mediaInk.opacity(0.1)
            Image(systemName: "checkmark").font(.role(.caption, weight: .bold)).foregroundStyle(Theme.success).frame(width: 24, height: 24).background(Theme.onMedia, in: Circle())
        case .failed:
            Theme.mediaInk.opacity(0.55)
            VStack(spacing: 6) {
                Image(systemName: canRetry ? "arrow.clockwise" : "exclamationmark").font(.role(.headline, weight: .semibold)).foregroundStyle(Theme.onMedia)
                    .frame(width: 44, height: 44).background(Theme.onMedia.opacity(0.22), in: Circle())
                if canRetry { Text(tr("mvid.tile.retry")).font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.onMedia).lineLimit(1).minimumScaleFactor(0.7).dynamicTypeSize(...DynamicTypeSize.xLarge) }
            }
        }
    }
}

// MARK: empty states

/// An empty kind: a calm picture, what it means, and the one thing to do.
struct KindEmptyState: View {
    let symbol: String
    let title: String
    var text: String?
    var button: String?
    var buttonSymbol = "plus"
    var identifier = "kindEmpty"
    var action: () -> Void = {}
    var body: some View {
        VStack(spacing: Theme.Space.m) {
            Image(systemName: symbol).font(.vmk(48)).foregroundStyle(Theme.gradient).accessibilityHidden(true)
            Text(title).textRole(.title).foregroundStyle(Theme.text).multilineTextAlignment(.center)
            if let text { Text(text).font(.role(.subhead)).multilineTextAlignment(.center).foregroundStyle(Theme.textSecondary) }
            if let button { Button(action: action) { Label(button, systemImage: buttonSymbol) }.buttonStyle(PrimaryButtonStyle(fullWidth: false)).padding(.top, Theme.Space.s).accessibilityIdentifier(identifier + "Action") }
        }
        .padding(Theme.Space.xxl).frame(maxWidth: .infinity)
        .accessibilityElement(children: .contain).accessibilityIdentifier(identifier)
    }
}

// MARK: Keep in my media (Create)

/// Under the clips of the composer: "Keep in my media" (one tap, all ready clips), then "In My media". Where the library has no room it says so calmly.
struct KeepInMediaRow: View {
    let clips: ClipsModel
    let keeper: LibraryKeeper

    var body: some View {
        let ready = clips.entries.filter { $0.isReady && $0.serverID != nil }
        if !ready.isEmpty {
            let pending = ready.filter { !keeper.isKept($0.serverID, info: $0.info) }
            let keeping = ready.contains { keeper.state(of: $0.serverID) == .keeping }
            let failure: LibraryAPIError? = ready.compactMap { e -> LibraryAPIError? in if case .failed(let err)? = keeper.state(of: e.serverID) { err } else { nil } }.first
            VStack(alignment: .leading, spacing: 2) {
                if pending.isEmpty {
                    Label(tr("mvid.kept"), systemImage: "checkmark.circle.fill").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.success)
                        .frame(minHeight: Theme.minTouch, alignment: .leading).accessibilityIdentifier("clipKept")
                } else {
                    Button {
                        Haptics.play(.selection)
                        Task { for e in pending { if let sid = e.serverID { await keeper.keep(clipID: sid, info: e.info, taken: e.captured?.taken) } } }
                    } label: {
                        HStack(spacing: Theme.Space.s) {
                            if keeping { LiveSpinner(size: 16) } else { Image(systemName: "square.and.arrow.down").accessibilityHidden(true) }
                            Text(tr(keeping ? "mvid.keeping" : "mvid.keep"))
                        }
                    }
                    .buttonStyle(TextButtonStyle()).disabled(keeping).accessibilityHint(tr("mvid.keep.hint")).accessibilityIdentifier("clipKeep")
                }
                if let failure { Text(failure.message).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("clipKeepNote") }
            }
        }
    }
}
