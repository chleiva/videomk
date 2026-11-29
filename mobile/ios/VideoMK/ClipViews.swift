import AVFoundation
import PhotosUI
import SwiftUI
import VideoMKCore

/// What the Photos picker hands over for a video: a private file under a random name in our own folder (the person's file name is never kept on disk).
/// R207: only the first seconds of a clip are used, so a BIG original (a long video, 4K) is never copied whole into the temp folder (disk is tight, a 30 minute video is gigabytes):
/// its first 5 seconds are cut straight from the file the picker handed over, and that small file is the clip. A small original is copied as before. When the cut cannot be made the
/// original is copied only if it is small enough to be a clip; otherwise `PickedMovieError(.cutFailed)` says so in plain words.
struct PickedMovie: Transferable {
    let url: URL
    static var directory: URL { FileManager.default.temporaryDirectory.appendingPathComponent("VMKClips", isDirectory: true) }
    /// Above this the original is cut, not copied: a 5 second clip never needs more.
    static let copyWholeUpTo = 40 * 1024 * 1024
    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(contentType: .movie) { movie in SentTransferredFile(movie.url) } importing: { received in
            try FileManager.default.createDirectory(at: PickedMovie.directory, withIntermediateDirectories: true)
            let size = (try? received.file.resourceValues(forKeys: [.fileSizeKey]).fileSize) ?? 0
            if size > PickedMovie.copyWholeUpTo {
                let cut = PickedMovie.directory.appendingPathComponent("\(UUID().uuidString).mp4")
                if await ClipCutter.cut(received.file, to: cut, seconds: Double(VideoClipRules.usedSeconds), keepAudio: true) { return PickedMovie(url: cut) }
                guard size <= 150 * 1024 * 1024 else { throw PickedMovieError(.cutFailed) }      // too big to be a clip as it is, and the first seconds could not be cut
            }
            let ext = received.file.pathExtension.isEmpty ? "mov" : received.file.pathExtension.lowercased()
            let dest = PickedMovie.directory.appendingPathComponent("\(UUID().uuidString).\(ext)")
            try FileManager.default.copyItem(at: received.file, to: dest)
            return PickedMovie(url: dest)
        }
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

// MARK: the strip

/// A clip in the strip: 62 pt tall at its own shape, a play badge, the length chip, the sound mark and a remove button. A tap changes the sound (or tries again).
struct ClipTile: View {
    let entry: ClipEntry
    var showRemove = true
    let onRemove: () -> Void
    let onTap: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var width: CGFloat { min(max(62 * entry.aspect, 70), 104) }
    private var failed: Bool { if case .failed = entry.phase { true } else { false } }
    /// Only slow, never an error: the red triangle is for real failures.
    private var stalled: Bool { if case .failed(let f) = entry.phase { f.problem == .stalled } else { false } }
    private var realFailure: Bool { failed && !stalled }
    private var busy: Bool { switch entry.phase { case .preparing, .queued, .uploading, .analysing, .askSound, .inspecting: true; default: stalled } }
    private var chip: String { tr(entry.longer && width >= 88 ? "vclip.chip.first5" : "vclip.chip.5s") }
    private var soundText: String { tr(entry.soundOn ? "vclip.sound.on" : "vclip.sound.off") }

    private var spoken: String {
        switch entry.phase {
        case .ready: tr("vclip.a11y.ready", chip, soundText)
        case .uploading(let f): tr("vclip.a11y.uploading", Int(f * 100))
        case .preparing, .inspecting, .analysing: tr("vclip.a11y.preparing")
        case .queued: tr("vclip.a11y.waiting")
        case .failed(let f): f.problem == .stalled ? tr("vclip.a11y.preparing") : tr("vclip.a11y.failed", f.title)
        case .askSound: tr("vclip.a11y.asking")
        }
    }

    var body: some View {
        Button(action: onTap) {
            ZStack {
                if realFailure { Theme.dangerContainer }
                else if let data = entry.thumbnail, let img = UIImage(data: data) { Image(uiImage: img).resizable().scaledToFill().frame(width: width, height: 62).clipped() }
                else { Theme.surfaceRaised }
                if busy { Color.black.opacity({ if case .uploading = entry.phase { 0.42 } else { 0.32 } }()) }
                overlay
            }
            .frame(width: width, height: 62)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
        }
        .buttonStyle(.plain)
        .disabled(!(entry.isReady || failed))
        .overlay(alignment: .topTrailing) { if showRemove { RemoveX(label: tr("vclip.remove"), action: onRemove) } }
        .accessibilityElement(children: .contain)
        .accessibilityLabel(spoken)
        .accessibilityIdentifier("clipTile")
    }

    @ViewBuilder private var overlay: some View {
        switch entry.phase {
        case .uploading(let f):
            ZStack { Circle().stroke(Color.white.opacity(0.3), lineWidth: 3); Circle().trim(from: 0, to: max(0.03, f)).stroke(Color.white, style: StrokeStyle(lineWidth: 3, lineCap: .round)).rotationEffect(.degrees(-90)) }
                .frame(width: 28, height: 28).animation(reduceMotion ? nil : .linear(duration: 0.35), value: f).accessibilityHidden(true)      // smooth between the steps the upload reports
        case .preparing, .analysing: PrepShimmer().accessibilityHidden(true)
        case .inspecting: ClipSpinner().accessibilityHidden(true)
        case .queued: Image(systemName: "hourglass").font(.system(size: 16, weight: .semibold)).foregroundStyle(Theme.onMedia.opacity(0.9)).accessibilityHidden(true)
        case .ready:
            Image(systemName: "play.fill").font(.system(size: 12, weight: .bold)).foregroundStyle(Theme.onMedia).frame(width: 26, height: 26).background(Theme.mediaInk.opacity(0.55), in: Circle()).accessibilityHidden(true)
            VStack { HStack {
                Image(systemName: entry.soundOn ? "speaker.wave.2.fill" : "speaker.slash.fill").font(.system(size: 10, weight: .bold)).foregroundStyle(Theme.onMedia)
                    .frame(width: 20, height: 20).background(Theme.mediaInk.opacity(0.6), in: Circle()).accessibilityIdentifier(entry.soundOn ? "clipSoundOn" : "clipSoundOff")
                Spacer() }
                Spacer()
                HStack { Text(chip).font(.system(size: 10, weight: .semibold)).foregroundStyle(Theme.onMedia).lineLimit(1).padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Theme.mediaInk.opacity(0.6), in: Capsule()).accessibilityIdentifier("clipChip"); Spacer() }
            }.padding(4).accessibilityHidden(true)
        case .failed:
            if stalled { PrepShimmer().accessibilityHidden(true); Image(systemName: "hourglass").font(.system(size: 16, weight: .semibold)).foregroundStyle(Theme.onMedia.opacity(0.9)).accessibilityHidden(true) }
            else { Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 22)).foregroundStyle(Theme.danger).accessibilityHidden(true) }
        case .askSound: Image(systemName: "video.fill").font(.system(size: 18)).foregroundStyle(Theme.onMedia).accessibilityHidden(true)
        }
    }
}

/// A soft light that sweeps across a tile while its clip is being prepared (there is no number to show, so no bar). Reduce Motion: a faint still wash.
private struct PrepShimmer: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    var body: some View {
        if reduceMotion { Color.white.opacity(0.10) } else {
            TimelineView(.animation(minimumInterval: 1 / 30)) { ctx in
                GeometryReader { g in
                    let t = ctx.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 1.5) / 1.5
                    let w = g.size.width
                    LinearGradient(colors: [.clear, Color.white.opacity(0.30), .clear], startPoint: .leading, endPoint: .trailing)
                        .frame(width: w * 0.7).offset(x: -w * 0.7 + (w * 1.7) * t)
                }
            }.clipped()
        }
    }
}

/// The calm turning arc on a clip being read from the library. Reduce Motion: still.
private struct ClipSpinner: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    var body: some View {
        ZStack {
            Circle().stroke(Color.white.opacity(0.3), lineWidth: 3)
            if reduceMotion { arc } else {
                TimelineView(.animation(minimumInterval: 1 / 30)) { ctx in arc.rotationEffect(.degrees(ctx.date.timeIntervalSinceReferenceDate.truncatingRemainder(dividingBy: 1.1) / 1.1 * 360)) }
            }
        }.frame(width: 28, height: 28)
    }
    private var arc: some View { Circle().trim(from: 0, to: 0.28).stroke(Color.white, style: StrokeStyle(lineWidth: 3, lineCap: .round)) }
}

/// Under the strip, only where something needs saying: ONE line for the clips on their way ("Uploading 42%", "Preparing 3 clips"), one calm hint when some are slow,
/// and a row for each clip that did not work (with its one action and Remove).
struct ClipStatus: View {
    let clips: ClipsModel
    let maxMB: Int

    private var sending: [ClipEntry] { clips.entries.filter { switch $0.phase { case .queued, .preparing, .uploading: true; default: false } } }
    private var finishing: [ClipEntry] { clips.entries.filter { if case .analysing = $0.phase { true } else { false } } }
    private var slowCount: Int { clips.entries.filter { if case .analysing(true) = $0.phase { true } else { false } }.count }
    private var stalled: [ClipEntry] { clips.entries.filter { if case .failed(let f) = $0.phase { f.problem == .stalled } else { false } } }
    private var failures: [ClipEntry] { clips.entries.filter { if case .failed(let f) = $0.phase { f.problem != .stalled } else { false } } }

    /// One clip says its own words (with its percent); several say how many are on their way.
    private var groupLine: (text: String, spinner: Bool)? {
        let all = sending + finishing
        // when the only thing going on is a slow preparation, its hint says it: no second line saying the same
        if all.isEmpty || (slowCount > 0 && sending.isEmpty) { return nil }
        if all.count == 1, let e = all.first {
            switch e.phase {
            case .uploading(let f): return (tr("vclip.status.uploading", Int(f * 100)), false)
            case .queued: return (tr("vclip.status.waiting"), false)
            default: return (tr("vclip.status.preparing"), true)
            }
        }
        let uploading = sending.contains { if case .uploading = $0.phase { true } else { false } }
        return (tr(uploading ? "vclip.status.uploading_many" : "vclip.status.preparing_many", all.count), !uploading)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            if let g = groupLine { line(g.text, spinner: g.spinner) }
            else if clips.entries.contains(where: { $0.isReady && $0.info?.soundDropped == true }) { line(tr("vclip.status.dropped"), spinner: false) }
            if slowCount > 0 { calmNote(tr("vclip.status.slow", slowCount)).accessibilityIdentifier("clipSlowHint") }
            ForEach(stalled) { e in
                calmNote(tr("vclip.err.stalled.title") + ". " + tr("vclip.err.stalled.body")) {
                    HStack(spacing: Theme.Space.s) {
                        Button(tr("vclip.keep_waiting")) { clips.keepWaiting(e.id) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("clipKeepWaiting")
                        Button(tr("vclip.remove")) { clips.remove(e.id) }.buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("clipRemoveText")
                    }
                }.accessibilityIdentifier("clipStalled")
            }
            ForEach(failures) { e in if case .failed(let f) = e.phase { failure(e.id, f) } }
        }
    }

    private func line(_ text: String, spinner: Bool) -> some View {
        HStack(spacing: Theme.Space.s) {
            if spinner { LiveSpinner(size: 16) }
            Text(text).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine).accessibilityLabel(text).accessibilityIdentifier("clipStatusLine")
    }

    /// An info note: neutral surface, a calm hourglass, never the colours of an error.
    private func calmNote(_ text: String) -> some View { calmNote(text) { EmptyView() } }
    private func calmNote<A: View>(_ text: String, @ViewBuilder actions: () -> A) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
                Image(systemName: "hourglass").font(.role(.footnote)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
                Text(text).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            }
            actions()
        }
        .padding(.horizontal, Theme.Space.m).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
        .accessibilityElement(children: .contain)
    }

    private func failure(_ id: String, _ f: ClipFailure) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(f.title).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text)
            Text(f.body(maxMB: maxMB)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: Theme.Space.s) {
                if f.problem.canRetry { Button(tr("vclip.try_again")) { clips.retry(id) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("clipRetry") }
                if f.uploadAnyway { Button(tr("vclip.upload_anyway")) { clips.uploadAnyway(id) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("clipUploadAnyway") }
                Button(tr("vclip.remove")) { clips.remove(id) }.buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("clipRemoveText")
            }
        }
        .padding(.horizontal, Theme.Space.m).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
        .accessibilityElement(children: .contain).accessibilityIdentifier("clipFailure")
        .onAppear { UIAccessibility.post(notification: .announcement, argument: f.title + ". " + f.body(maxMB: maxMB)) }
    }
}

// MARK: the sound question

/// Pick, then at once ONE question: "Use this clip's sound?" for one clip, "Use these clips' sound?" for a batch (one answer for all of them: "use for all").
/// A single clip tapped later reopens it with its own answer marked. Both answers are equal in weight; neither is preselected for a new clip.
struct ClipSoundSheet: View {
    let clips: ClipsModel
    let entries: [ClipEntry]
    @Environment(\.dismiss) private var dismiss

    private var entry: ClipEntry { entries[0] }
    private var many: Bool { entries.count > 1 }
    private var current: Bool? { !many && entry.info != nil ? entry.soundOn : nil }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.m) {
                HStack(spacing: Theme.Space.m) {
                    HStack(spacing: 4) {
                        ForEach(entries.prefix(4)) { e in
                            if let data = e.thumbnail, let img = UIImage(data: data) {
                                Image(uiImage: img).resizable().scaledToFill().frame(width: many ? 36 : min(max(52 * e.aspect, 44), 80), height: 52).clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous)).accessibilityHidden(true)
                            }
                        }
                    }
                    Text(tr("vclip.sheet.title", entries.count)).font(.role(.title)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Label { Text(tr("vclip.notice.first")).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "clock").foregroundStyle(Theme.textSecondary) }
                        .accessibilityIdentifier("clipNotice")
                    if !many, let n = VideoClipRules.longerSeconds(entry.duration) {
                        Text(tr("vclip.notice.longer", n)).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).padding(.leading, 28).accessibilityIdentifier("clipNoticeLonger")
                    }
                    Text(tr("vclip.usage")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).padding(.leading, 28).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("clipUsage")
                }
                .padding(Theme.Space.m).frame(maxWidth: .infinity, alignment: .leading).background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
                choice("speaker.wave.2.fill", "vclip.sheet.keep", "vclip.sheet.keep_help", selected: current == true, id: "clipKeepSound") { answer(true) }
                choice("speaker.slash.fill", "vclip.sheet.none", "vclip.sheet.none_help", selected: current == false, id: "clipNoSound") { answer(false) }
                Text(tr("vclip.privacy")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.l).padding(.bottom, Theme.Space.l)
        }
        .presentationDetents([.fraction(0.66), .large]).presentationDragIndicator(.visible)
        .accessibilityIdentifier("clipSoundSheet")
    }

    private func answer(_ keep: Bool) { Haptics.play(.selection); clips.answerAll(keepSound: keep) }

    private func choice(_ symbol: String, _ title: String, _ help: String, selected: Bool, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: Theme.Space.m) {
                Image(systemName: symbol).font(.role(.headline)).foregroundStyle(Theme.primary).frame(width: 30)
                VStack(alignment: .leading, spacing: 2) {
                    Text(tr(title)).font(.role(.headline)).foregroundStyle(Theme.text)
                    Text(tr(help, entries.count)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                if selected { Image(systemName: "checkmark").font(.role(.headline)).foregroundStyle(Theme.primary) }
            }
            .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.m).frame(maxWidth: .infinity, minHeight: Theme.minTouch + 20, alignment: .leading)
            .background(selected ? Theme.primaryContainer : Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine).accessibilityLabel("\(tr(title)). \(tr(help, entries.count))")
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton).accessibilityIdentifier(id)
    }
}

/// A video from the system picker, as the pick flow needs it (the file is copied into our own private folder inside the callback, see `PickedMovie`).
struct PickerMovieSource: PickedMovieSource, @unchecked Sendable {
    let item: PhotosPickerItem
    func loadMovie() async throws -> URL {
        guard let movie = try await item.loadTransferable(type: PickedMovie.self) else { throw CocoaError(.fileReadUnknown) }
        return movie.url
    }
}

/// The videos of one "From your phone" pick (the picker returns photos and videos together; the photos go the photo way): the tiles appear at once; the picker copies the files one
/// after the other, and a silent clip starts its upload while the next is still being copied. Clips and VideoMK library videos share one cap (`VideoCap`), enforced by `allowance`.
/// R207: whatever does not go in is said in one plain sentence under the strip (never only to VoiceOver, never nothing).
@MainActor func attachPickedVideos(_ picked: [PhotosPickerItem], to create: CreateModel) {
    guard !picked.isEmpty else { return }
    Haptics.play(.selection)
    Task {
        await VideoPick.attach(picked.map(PickerMovieSource.init), to: create.clips) { message in
            Haptics.play(.warning); UIAccessibility.post(notification: .announcement, argument: message); create.photos.say(message)
        }
    }
}

/// The one sound question for the batch, and the "Clip ready" announcement, as one modifier so the Create screen stays light.
struct ClipAttachments: ViewModifier {
    let create: CreateModel

    func body(content: Content) -> some View {
        content
            .sheet(isPresented: Binding(get: { !create.clips.asking.isEmpty }, set: { if !$0, !create.clips.asking.isEmpty { create.clips.dismissAsking() } })) {
                let asking = create.clips.asking
                if !asking.isEmpty { ClipSoundSheet(clips: create.clips, entries: asking) }
            }
            .onChange(of: create.clips.asking.isEmpty) { _, empty in if !empty { UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil) } }      // the keyboard of the prompt never covers the question
            .onChange(of: create.clips.readyCount) { old, new in
                if new > old { Haptics.play(.uploadDone); UIAccessibility.post(notification: .announcement, argument: tr("vclip.announce.ready")) }
            }
    }
}
