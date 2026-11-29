import AVFoundation
import SwiftUI
import VideoMKCore

// A video of My media used in a new video (docs/MEDIA_VIDEOS_RAW_2026-11-29.md section 6): once per video, "Which 5 seconds?" (default from the start) and the sound (off by default), with
// "use for all" for a batch. The tile in the strip says what the server is doing (preparing the cut) and a tap changes the choice. Wording: never check, scan, verify, safe or review.

// MARK: the strip

/// A My media video in the Create strip: 62 pt tall at its own shape, the play badge, the length of the cut ("5 s") and the sound mark once prepared, a quiet shimmer while the server cuts it.
struct LibraryClipTile: View {
    let photo: LibraryPhoto
    let entry: LibraryClip?
    let media: MediaModel?
    var showRemove = true
    let onRemove: () -> Void
    let onTap: () -> Void
    @State private var image: UIImage?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var width: CGFloat { min(max(62 * videoAspect(photo, fallback: 1), 70), 104) }
    private var failed: Bool { if case .failed? = entry?.phase { true } else { false } }
    private var stalled: Bool { if case .failed(let f)? = entry?.phase { f.problem == .stalled } else { false } }
    private var preparing: Bool { switch entry?.phase { case .preparing?, .needsChoice?: true; default: stalled } }

    var body: some View {
        Button(action: onTap) {
            ZStack {
                Group { if let image { Image(uiImage: image).resizable().scaledToFill() } else { Theme.surfaceRaised } }
                    .frame(width: width, height: 62).clipped()
                if preparing { Color.black.opacity(0.32); LibraryPrepShimmer() }
                overlay
            }
            .frame(width: width, height: 62)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
        }
        .buttonStyle(.plain)
        .disabled(!(entry?.isReady == true || failed))
        .overlay(alignment: .topTrailing) { if showRemove { RemoveX(label: tr("attach.remove_label", tr("mvid.attached.video")), action: onRemove) } }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(entry.map(LibraryClipWords.tile) ?? MediaGrouping.accessibilityLabel(photo))
        .accessibilityHint(entry?.isReady == true ? tr("mvid.prep.change") : "")
        .accessibilityIdentifier("attachedLibraryVideo")
        .task(id: photo.id) { if image == nil { image = await media?.thumbnail(for: photo) } }
    }

    @ViewBuilder private var overlay: some View {
        if failed && !stalled {
            Theme.mediaInk.opacity(0.5)
            Image(systemName: "arrow.clockwise").font(.role(.headline, weight: .semibold)).foregroundStyle(Theme.onMedia).accessibilityHidden(true)
        } else if entry?.isReady == true {
            Image(systemName: "play.fill").font(.vmk(11, weight: .bold)).foregroundStyle(Theme.onMedia).frame(width: 24, height: 24).background(Theme.mediaInk.opacity(0.5), in: Circle()).accessibilityHidden(true)
            VStack { HStack {
                Image(systemName: entry?.choice?.sound == true ? "speaker.wave.2.fill" : "speaker.slash.fill").font(.system(size: 10, weight: .bold)).foregroundStyle(Theme.onMedia)
                    .frame(width: 20, height: 20).background(Theme.mediaInk.opacity(0.6), in: Circle()).accessibilityIdentifier(entry?.choice?.sound == true ? "clipSoundOn" : "clipSoundOff")
                Spacer() }
                Spacer()
                HStack {
                    Text(DurationFormat.clock(Double(VideoClipRules.usedSeconds))).font(.system(size: 10, weight: .semibold).monospacedDigit()).foregroundStyle(Theme.onMedia).padding(.horizontal, 6).padding(.vertical, 2)
                        .background(Theme.mediaInk.opacity(0.6), in: Capsule()).accessibilityIdentifier("clipChip")
                    Spacer() }
            }.padding(4).accessibilityHidden(true)
        } else if !preparing {
            Image(systemName: "play.fill").font(.vmk(11, weight: .bold)).foregroundStyle(Theme.onMedia).frame(width: 24, height: 24).background(Theme.mediaInk.opacity(0.5), in: Circle()).accessibilityHidden(true)
        }
    }
}

/// A soft light that sweeps across a tile while its cut is being prepared. Reduce Motion: a faint still wash.
private struct LibraryPrepShimmer: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    var body: some View {
        if reduceMotion { Color.white.opacity(0.10).accessibilityHidden(true) } else {
            TimelineView(.animation(minimumInterval: 1 / 30)) { ctx in
                GeometryReader { g in
                    let t = ctx.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 1.5) / 1.5
                    let w = g.size.width
                    LinearGradient(colors: [.clear, Color.white.opacity(0.30), .clear], startPoint: .leading, endPoint: .trailing).frame(width: w * 0.7).offset(x: -w * 0.7 + (w * 1.7) * t)
                }
            }.clipped().accessibilityHidden(true)
        }
    }
}

/// Under the strip, only where something needs saying: ONE line while videos are being prepared, and a row for each video that could not be prepared (Try again, Remove).
struct LibraryClipStatus: View {
    let clips: LibraryClipsModel
    let onRemove: (String) -> Void

    var body: some View {
        let preparing = clips.entries.filter { if case .preparing = $0.phase { true } else { false } }
        let failed = clips.entries.filter { if case .failed(let f) = $0.phase { f.problem != .stalled } else { false } }
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            if !preparing.isEmpty {
                HStack(spacing: Theme.Space.s) {
                    LiveSpinner(size: 16)
                    Text(LibraryClipWords.preparingLine(preparing.count)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                }
                .accessibilityElement(children: .combine).accessibilityIdentifier("libraryPrepLine")
            }
            ForEach(failed) { e in
                if case .failed(let f) = e.phase {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(LibraryClipWords.failure(f)).font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                        HStack(spacing: Theme.Space.s) {
                            if f.problem.canRetry { Button(tr("mvid.tile.retry")) { clips.retry(e.id) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("libraryClipRetry") }
                            Button(tr("mvid.adding.remove")) { onRemove(e.id) }.buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("libraryClipRemove")
                        }
                    }
                    .padding(.horizontal, Theme.Space.m).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, alignment: .leading)
                    .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
                    .accessibilityElement(children: .contain).accessibilityIdentifier("libraryClipFailure")
                    .onAppear { UIAccessibility.post(notification: .announcement, argument: LibraryClipWords.failure(f)) }
                }
            }
        }
    }
}

// MARK: the question

/// "Which 5 seconds?": the frame at the chosen moment, a slider over the whole video, the sound switch (off by default), and "use for all" when several videos are waiting.
/// Closing it without an answer uses the first 5 seconds with no sound. Both questions are asked once per video.
struct LibraryCutSheet: View {
    let clips: LibraryClipsModel
    let media: MediaModel?
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var startFor: [String: Double] = [:]
    @State private var soundFor: [String: Bool] = [:]
    @State private var frames: [String: UIImage] = [:]
    @State private var playable: [String: URL] = [:]
    @State private var frameTask: Task<Void, Never>?

    private var entry: LibraryClip? { clips.asking.first }
    private var many: Int { clips.asking.count }

    var body: some View {
        ScrollView {
            if let e = entry { content(e) }
        }
        .presentationDetents([.fraction(0.78), .large]).presentationDragIndicator(.visible)
        .accessibilityIdentifier("libraryCutSheet")
    }

    @ViewBuilder private func content(_ e: LibraryClip) -> some View {
        let v = e.video
        let canChoose = LibraryCut.canChoose(duration: v.duration)
        let maxStart = LibraryCut.maxStart(duration: v.duration)
        let start = Binding(get: { LibraryCut.clamp(startFor[v.id] ?? e.choice?.start ?? 0, duration: v.duration) }, set: { startFor[v.id] = $0 })
        let sound = Binding(get: { soundFor[v.id] ?? e.choice?.sound ?? false }, set: { soundFor[v.id] = $0 })
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(tr("mvid.pick.title")).font(.role(.title)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader).fixedSize(horizontal: false, vertical: true)
                    if clips.entries.count > 1, let n = clips.entries.firstIndex(where: { $0.id == v.id }) {
                        Text(tr("mvid.pick.position", n + 1, clips.entries.count)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).accessibilityIdentifier("libraryCutPosition")
                    }
                }
                Spacer(minLength: 0)
                // closing without an answer uses the first 5 seconds with no sound: said out loud for VoiceOver
                Button { clips.dismiss() } label: { Image(systemName: "xmark.circle.fill").font(.vmk(24)).foregroundStyle(Theme.textSecondary).frame(width: Theme.minTouch, height: Theme.minTouch).contentShape(Rectangle()) }
                    .buttonStyle(.plain).accessibilityLabel(tr("mvid.pick.close")).accessibilityIdentifier("libraryCutClose")
            }
            frame(v, start: start.wrappedValue)
            if canChoose {
                VStack(alignment: .leading, spacing: Theme.Space.xs) {
                    HStack {
                        Text(tr("mvid.pick.range", DurationFormat.clock(start.wrappedValue), DurationFormat.clock(min(start.wrappedValue + Double(VideoClipRules.usedSeconds), v.duration ?? start.wrappedValue + 5))))
                            .font(.role(.headline).monospacedDigit()).foregroundStyle(Theme.text)
                        Spacer(minLength: 0)
                        Text(tr("mvid.pick.of_length", DurationFormat.clock(v.duration))).font(.role(.footnote).monospacedDigit()).foregroundStyle(Theme.textSecondary)
                    }
                    Slider(value: start, in: 0...maxStart, step: 0.5) { Text(tr("mvid.pick.slider")) } onEditingChanged: { editing in if !editing { loadFrame(v, at: start.wrappedValue) } }
                        .tint(Theme.primary).frame(minHeight: Theme.minTouch)
                        .accessibilityLabel(tr("mvid.pick.slider")).accessibilityValue(tr("mvid.pick.slider_desc", LibraryCut.range(start: start.wrappedValue, duration: v.duration)))
                        .accessibilityIdentifier("libraryCutSlider")
                        .onChange(of: start.wrappedValue) { _, new in if reduceMotion { loadFrame(v, at: new) } else { scheduleFrame(v, at: new) } }
                }
            } else {
                Label { Text(tr("mvid.pick.whole")).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "clock").foregroundStyle(Theme.textSecondary) }
                    .accessibilityIdentifier("libraryCutWhole")
            }
            if v.hasAudio {
                Toggle(isOn: sound) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(tr("mvid.pick.sound")).font(.role(.headline)).foregroundStyle(Theme.text)
                        Text(tr("mvid.pick.sound_help")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .tint(Theme.primary).frame(minHeight: Theme.minTouch + 12).accessibilityIdentifier("libraryCutSound")
            } else {
                Label { Text(tr("mvid.pick.no_sound")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary) } icon: { Image(systemName: "speaker.slash").foregroundStyle(Theme.textSecondary) }
                    .accessibilityIdentifier("libraryCutNoSound")
            }
            Text(tr("mvid.pick.note")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            VStack(spacing: Theme.Space.s) {
                Button {
                    Haptics.play(.selection)
                    clips.choose(v.id, LibraryChoice(start: start.wrappedValue, sound: v.hasAudio && sound.wrappedValue))
                } label: { Text(tr("mvid.pick.use")) }
                    .buttonStyle(PrimaryButtonStyle()).accessibilityIdentifier("libraryCutUse")
                if many > 1 {
                    Button {
                        Haptics.play(.selection)
                        clips.chooseAll(LibraryChoice(start: start.wrappedValue, sound: sound.wrappedValue))
                    } label: { Text(tr("mvid.pick.use_all", many)).multilineTextAlignment(.center) }
                        .buttonStyle(TonalButtonStyle()).accessibilityIdentifier("libraryCutAll")
                }
            }
        }
        .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.l).padding(.bottom, Theme.Space.l)
        .task(id: v.id) { await prepareFrame(v, start: start.wrappedValue) }
    }

    /// The frame at the chosen moment (the poster until it arrives).
    private func frame(_ v: LibraryPhoto, start: Double) -> some View {
        let a = min(1.8, max(0.56, videoAspect(v, fallback: 16.0 / 9)))
        return ZStack {
            Theme.mediaInk
            if let img = frames[v.id] ?? posters[v.id] { Image(uiImage: img).resizable().scaledToFill().transition(.opacity) }
        }
        .aspectRatio(a, contentMode: .fit).frame(maxHeight: 280).frame(maxWidth: .infinity)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .accessibilityHidden(true)
        .task(id: v.id) { if posters[v.id] == nil { posters[v.id] = await media?.thumbnail(for: v) } }
    }

    @State private var posters: [String: UIImage] = [:]

    private func prepareFrame(_ v: LibraryPhoto, start: Double) async {
        guard playable[v.id] == nil, let media, let item = await media.fullItem(v), let url = media.playableURL(item.url) else { return }
        playable[v.id] = url
        if start > 0 { loadFrame(v, at: start) }
    }

    private func scheduleFrame(_ v: LibraryPhoto, at t: Double) {
        frameTask?.cancel()
        frameTask = Task { try? await Task.sleep(for: .milliseconds(250)); if !Task.isCancelled { loadFrame(v, at: t) } }
    }

    private func loadFrame(_ v: LibraryPhoto, at t: Double) {
        guard let url = playable[v.id] else { return }
        let id = v.id
        Task {
            let gen = AVAssetImageGenerator(asset: AVURLAsset(url: url))
            gen.appliesPreferredTrackTransform = true
            gen.maximumSize = CGSize(width: 720, height: 720)
            gen.requestedTimeToleranceBefore = .positiveInfinity; gen.requestedTimeToleranceAfter = .positiveInfinity
            if let cg = try? await gen.image(at: CMTime(seconds: t, preferredTimescale: 600)).image {
                withAnimation(reduceMotion ? nil : .easeOut(duration: 0.15)) { frames[id] = UIImage(cgImage: cg) }
            }
        }
    }
}
