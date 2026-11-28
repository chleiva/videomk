import AVFoundation
import PhotosUI
import SwiftUI
import VideoMKCore

/// What the Photos picker hands over for a video: the file copied once into our own private folder under a random name (the person's file name is never kept on disk).
struct PickedMovie: Transferable {
    let url: URL
    static var directory: URL { FileManager.default.temporaryDirectory.appendingPathComponent("VMKClips", isDirectory: true) }
    static var transferRepresentation: some TransferRepresentation {
        FileRepresentation(contentType: .movie) { movie in SentTransferredFile(movie.url) } importing: { received in
            try FileManager.default.createDirectory(at: PickedMovie.directory, withIntermediateDirectories: true)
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

    func trim(_ src: URL, to dst: URL, seconds: Double, keepAudio: Bool) async -> Bool {
        let asset = AVURLAsset(url: src)
        let comp = AVMutableComposition()
        let range = CMTimeRange(start: .zero, duration: CMTime(seconds: seconds, preferredTimescale: 600))
        guard let video = (try? await asset.loadTracks(withMediaType: .video))?.first,
              let vt = comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid) else { return false }
        do {
            let full = try await asset.load(.duration)
            let cut = CMTimeRange(start: .zero, duration: CMTimeMinimum(range.duration, full))
            try vt.insertTimeRange(cut, of: video, at: .zero)
            vt.preferredTransform = (try? await video.load(.preferredTransform)) ?? .identity
            if keepAudio, let audio = (try? await asset.loadTracks(withMediaType: .audio))?.first, let at = comp.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid) {
                try at.insertTimeRange(cut, of: audio, at: .zero)
            }
        } catch { return false }
        guard let session = AVAssetExportSession(asset: comp, presetName: AVAssetExportPresetPassthrough) else { return false }
        try? FileManager.default.removeItem(at: dst)
        session.outputURL = dst; session.outputFileType = .mp4
        nonisolated(unsafe) let box = session
        await withCheckedContinuation { (c: CheckedContinuation<Void, Never>) in box.exportAsynchronously { c.resume() } }
        return box.status == .completed
    }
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
    private var busy: Bool { switch entry.phase { case .preparing, .uploading, .analysing, .askSound, .inspecting: true; default: false } }
    private var chip: String { tr(entry.longer && width >= 88 ? "vclip.chip.first5" : "vclip.chip.5s") }
    private var soundText: String { tr(entry.soundOn ? "vclip.sound.on" : "vclip.sound.off") }

    private var spoken: String {
        switch entry.phase {
        case .ready: tr("vclip.a11y.ready", chip, soundText)
        case .uploading(let f): tr("vclip.a11y.uploading", Int(f * 100))
        case .preparing, .inspecting: tr("vclip.a11y.preparing")
        case .analysing: tr("vclip.a11y.checking")
        case .failed(let f): tr("vclip.a11y.failed", f.title)
        case .askSound: tr("vclip.a11y.asking")
        }
    }

    var body: some View {
        Button(action: onTap) {
            ZStack {
                if failed { Theme.dangerContainer }
                else if let data = entry.thumbnail, let img = UIImage(data: data) { Image(uiImage: img).resizable().scaledToFill().frame(width: width, height: 62).clipped() }
                else { Theme.surfaceRaised }
                if busy { Color.black.opacity(0.42) }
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
                .frame(width: 28, height: 28).accessibilityHidden(true)
        case .preparing, .inspecting, .analysing: ClipSpinner().accessibilityHidden(true)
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
        case .failed: Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 22)).foregroundStyle(Theme.danger).accessibilityHidden(true)
        case .askSound: Image(systemName: "video.fill").font(.system(size: 18)).foregroundStyle(Theme.onMedia).accessibilityHidden(true)
        }
    }
}

/// The calm turning arc on a clip being prepared or checked (the same family as the dictation and request-check feedback). Reduce Motion: still.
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

/// Under the strip, only where something needs saying: a clip getting ready, uploading, being checked, taking long, or one that did not work (with its one action and Remove).
struct ClipStatus: View {
    let clips: ClipsModel
    let maxMB: Int

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            ForEach(clips.entries) { e in row(e) }
        }
    }

    @ViewBuilder private func row(_ e: ClipEntry) -> some View {
        switch e.phase {
        case .preparing: line(tr("vclip.status.preparing"), spinner: true)
        case .uploading(let f): line(tr("vclip.status.uploading", Int(f * 100)), spinner: false)
        case .analysing(let slow): line(tr(slow ? "vclip.status.slow" : "vclip.status.checking"), spinner: true)
        case .ready where e.info?.soundDropped == true: line(tr("vclip.status.dropped"), spinner: false)
        case .failed(let f): failure(e.id, f)
        default: EmptyView()
        }
    }

    private func line(_ text: String, spinner: Bool) -> some View {
        HStack(spacing: Theme.Space.s) {
            if spinner { LiveSpinner(size: 16) }
            Text(text).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
        }
        .accessibilityElement(children: .combine).accessibilityLabel(text).accessibilityIdentifier("clipStatusLine")
    }

    private func failure(_ id: String, _ f: ClipFailure) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(f.title).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text)
            Text(f.body(maxMB: maxMB)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: Theme.Space.s) {
                if f.problem == .stalled { Button(tr("vclip.keep_checking")) { clips.keepWaiting(id) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("clipKeepWaiting") }
                else if f.problem.canRetry { Button(tr("vclip.try_again")) { clips.retry(id) }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("clipRetry") }
                Button(tr("vclip.remove")) { clips.remove(id) }.buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("clipRemoveText")
            }
        }
        .padding(.horizontal, Theme.Space.m).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
        .accessibilityElement(children: .contain).accessibilityIdentifier("clipFailure")
        .onAppear { UIAccessibility.post(notification: .announcement, argument: f.title + ". " + f.body(maxMB: maxMB)) }
    }
}

/// "n clips per video" and, once, what happens to them. Quiet text under the strip.
struct ClipCaption: View {
    let perVideo: Int
    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(tr("vclip.count", perVideo)).font(.role(.footnote).monospacedDigit()).foregroundStyle(Theme.textSecondary).accessibilityIdentifier("clipCaption")
            Text(tr("vclip.usage")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("clipUsage")
        }
    }
}

// MARK: the sound question

/// Pick, then at once: "Use this clip's sound?". Both answers are equal in weight; neither is preselected for a new clip.
struct ClipSoundSheet: View {
    let clips: ClipsModel
    let entry: ClipEntry
    @Environment(\.dismiss) private var dismiss

    private var current: Bool? { entry.info != nil ? entry.soundOn : nil }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.m) {
                HStack(spacing: Theme.Space.m) {
                    if let data = entry.thumbnail, let img = UIImage(data: data) {
                        Image(uiImage: img).resizable().scaledToFill().frame(width: min(max(52 * entry.aspect, 44), 80), height: 52).clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous)).accessibilityHidden(true)
                    }
                    Text(tr("vclip.sheet.title")).font(.role(.title)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 0)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Label { Text(tr("vclip.notice.first")).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "clock").foregroundStyle(Theme.textSecondary) }
                        .accessibilityIdentifier("clipNotice")
                    if let n = VideoClipRules.longerSeconds(entry.duration) {
                        Text(tr("vclip.notice.longer", n)).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).padding(.leading, 28).accessibilityIdentifier("clipNoticeLonger")
                    }
                }
                .padding(Theme.Space.m).frame(maxWidth: .infinity, alignment: .leading).background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
                choice("speaker.wave.2.fill", "vclip.sheet.keep", "vclip.sheet.keep_help", selected: current == true, id: "clipKeepSound") { answer(true) }
                choice("speaker.slash.fill", "vclip.sheet.none", "vclip.sheet.none_help", selected: current == false, id: "clipNoSound") { answer(false) }
                Text(tr("vclip.privacy")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.l).padding(.bottom, Theme.Space.l)
        }
        .presentationDetents([.large]).presentationDragIndicator(.visible)
        .accessibilityIdentifier("clipSoundSheet")
    }

    private func answer(_ keep: Bool) { Haptics.play(.selection); clips.answer(entry.id, keepSound: keep) }

    private func choice(_ symbol: String, _ title: String, _ help: String, selected: Bool, id: String, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: Theme.Space.m) {
                Image(systemName: symbol).font(.role(.headline)).foregroundStyle(Theme.primary).frame(width: 30)
                VStack(alignment: .leading, spacing: 2) {
                    Text(tr(title)).font(.role(.headline)).foregroundStyle(Theme.text)
                    Text(tr(help)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                if selected { Image(systemName: "checkmark").font(.role(.headline)).foregroundStyle(Theme.primary) }
            }
            .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.m).frame(maxWidth: .infinity, minHeight: Theme.minTouch + 20, alignment: .leading)
            .background(selected ? Theme.primaryContainer : Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .combine).accessibilityLabel("\(tr(title)). \(tr(help))")
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton).accessibilityIdentifier(id)
    }
}

/// The video picker (system Photos picker, videos only, no permission prompt), the sound question and the "Clip ready" announcement, as one modifier so the Create screen stays light.
struct ClipAttachments: ViewModifier {
    let create: CreateModel
    @Binding var showingPicker: Bool
    @State private var items: [PhotosPickerItem] = []

    func body(content: Content) -> some View {
        content
            .photosPicker(isPresented: $showingPicker, selection: $items, maxSelectionCount: 1, matching: .videos, photoLibrary: .shared())
            .onChange(of: items) { _, picked in
                guard let item = picked.first else { return }
                items = []
                Task {
                    guard let movie = try? await item.loadTransferable(type: PickedMovie.self) else { create.clips.addUnreadable(); return }
                    if create.clips.add(file: movie.url) { Haptics.play(.selection) } else { try? FileManager.default.removeItem(at: movie.url); Haptics.play(.warning) }
                }
            }
            .sheet(isPresented: Binding(get: { create.clips.asking != nil }, set: { if !$0, let id = create.clips.asking?.id { create.clips.dismissSheet(id) } })) {
                if let e = create.clips.asking { ClipSoundSheet(clips: create.clips, entry: e) }
            }
            .onChange(of: create.clips.asking?.id) { _, id in if id != nil { UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil) } }      // the keyboard of the prompt never covers the question
            .onChange(of: create.clips.readyCount) { old, new in
                if new > old { Haptics.play(.uploadDone); UIAccessibility.post(notification: .announcement, argument: tr("vclip.announce.ready")) }
            }
    }
}
