import AVFoundation
import SwiftUI
import VideoMKCore

// R476 / R477 (docs/VOICE_MUSIC_PICKER.md section 9) and AI flow slice 8 (docs/NARRATION_PACE.md section 8): the Voice row (with "No narration" last), Pace, and the Mood / Track row of the
// Video settings sheet, Sound section. Rows open IN PLACE (no sheet on the sheet). Samples are the bundled files (`previews/`, a folder reference of frontend/public/previews), played
// by ONE player for the whole sheet: a new sample stops the old one, the same button stops it, closing a row or the sheet or leaving the app stops it. Rules: VideoMKCore/SoundChoice.swift.

@MainActor @Observable
final class SamplePlayer: NSObject, AVAudioPlayerDelegate {
    private(set) var playing: String?
    private(set) var failed: String?
    @ObservationIgnored private var player: AVAudioPlayer?

    /// `previews/<path>` inside the app bundle; nil when the file is not bundled (then no sample button is drawn).
    static func url(_ path: String?) -> URL? {
        guard let path, let base = Bundle.main.resourceURL else { return nil }
        let u = base.appendingPathComponent("previews").appendingPathComponent(path)
        return FileManager.default.fileExists(atPath: u.path) ? u : nil
    }

    func toggle(_ id: String, path: String?) {
        if playing == id { stop(); return }
        stop()
        failed = nil
        guard let url = Self.url(path) else { failed = id; return }
        do {
            try AVAudioSession.sharedInstance().setCategory(.ambient, mode: .default)      // respects the silent switch; never ducks other audio for long
            try AVAudioSession.sharedInstance().setActive(true)
            let p = try AVAudioPlayer(contentsOf: url)
            p.delegate = self
            guard p.play() else { failed = id; return }
            player = p; playing = id
        } catch { failed = id }
    }

    func stop() { player?.stop(); player = nil; playing = nil }

    nonisolated func audioPlayerDidFinishPlaying(_ p: AVAudioPlayer, successfully flag: Bool) {
        let id = ObjectIdentifier(p)
        Task { @MainActor in if let cur = self.player, ObjectIdentifier(cur) == id { self.player = nil; self.playing = nil } }
    }
}

struct SoundPickers {
    /// Screenshots: `VMK_DEBUG_OPEN_ROW=voice,mood` opens those rows.
    static func debugOpen(_ row: String) -> Bool {
        #if DEBUG
        return (ProcessInfo.processInfo.environment["VMK_DEBUG_OPEN_ROW"] ?? "").split(separator: ",").contains { $0 == row }
        #else
        return false
        #endif
    }
    /// The voice row's value: "Chosen for you", a voice's name, or "No narration".
    static func voiceValue(_ live: SoundRules.Live, caps: SoundCaps, list: [SoundCaps.Voice]) -> String {
        if live.voice == SoundCaps.none { return caps.noNarration?.label ?? tr("cx2.sound.none") }
        return list.first { $0.id == live.voice }?.name ?? (caps.voiceAuto ?? tr("cx2.sound.voice_auto"))
    }
}

/// One disclosure row: the title, the value at the trailing edge, a chevron that turns. 52 pt high; the whole row is the button.
struct DisclosureRow: View {
    let symbol: String
    let title: String
    let value: String
    let open: Bool
    var identifier = ""
    let action: () -> Void
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        Button(action: action) {
            HStack(spacing: Theme.Space.m) {
                Image(systemName: symbol).font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(width: 28).accessibilityHidden(true)
                if typeSize.isAccessibilitySize {
                    VStack(alignment: .leading, spacing: 2) { Text(title).font(.role(.body)).foregroundStyle(Theme.text); Text(value).font(.role(.subhead)).foregroundStyle(Theme.textSecondary) }
                    Spacer(minLength: Theme.Space.s)
                } else {
                    Text(title).font(.role(.body)).foregroundStyle(Theme.text)
                    Spacer(minLength: Theme.Space.s)
                    Text(value).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).lineLimit(1)
                }
                Image(systemName: "chevron.down").font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.textSecondary).rotationEffect(.degrees(open ? 180 : 0)).accessibilityHidden(true)
            }
            .frame(minHeight: 52).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore).accessibilityLabel(title).accessibilityValue(value)
        .accessibilityHint(tr(open ? "common.expanded" : "common.collapsed")).accessibilityAddTraits(.isButton)
        .accessibilityIdentifier(identifier)
    }
}

/// One single-choice item of an open list: a radio mark (never colour alone), the name, one quiet line, and an optional sample button (44 pt).
struct PickItem: View {
    let title: String
    var detail: String?
    let selected: Bool
    var sampleID: String?
    var sampleName: String?
    var player: SamplePlayer?
    var identifier = ""
    var playIdentifier = ""
    let action: () -> Void

    var body: some View {
        HStack(spacing: Theme.Space.s) {
            Button(action: action) {
                HStack(spacing: Theme.Space.m) {
                    Image(systemName: selected ? "largecircle.fill.circle" : "circle").font(.role(.body)).foregroundStyle(selected ? Theme.primary : Theme.textSecondary).accessibilityHidden(true)
                    VStack(alignment: .leading, spacing: 1) {
                        Text(title).font(.role(.body, weight: selected ? .semibold : .regular)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                        if let detail, !detail.isEmpty { Text(detail).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
                    }
                    Spacer(minLength: 0)
                }
                .frame(minHeight: Theme.minTouch).contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityElement(children: .ignore).accessibilityLabel([title, detail].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: ", "))
            .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton).accessibilityIdentifier(identifier)
            if let sampleID, let player, let name = sampleName {
                let on = player.playing == sampleID
                Button { player.toggle(sampleID, path: samplePath) } label: {
                    Image(systemName: on ? "stop.fill" : "play.fill").font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.primary)
                        .frame(width: 36, height: 36).background(Theme.primaryContainer, in: Circle())
                        .frame(width: Theme.minTouch, height: Theme.minTouch).contentShape(Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(tr(on ? "cx2.sound.sample_stop" : "cx2.sound.sample_play", name)).accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
                .accessibilityIdentifier(playIdentifier)
            }
        }
    }
    var samplePath: String?
    init(title: String, detail: String? = nil, selected: Bool, sample: (id: String, name: String, path: String?)? = nil, player: SamplePlayer? = nil, identifier: String = "", playIdentifier: String = "", action: @escaping () -> Void) {
        self.title = title; self.detail = detail; self.selected = selected; self.player = player; self.identifier = identifier; self.playIdentifier = playIdentifier; self.action = action
        if let sample, SamplePlayer.url(sample.path) != nil { sampleID = sample.id; sampleName = sample.name; samplePath = sample.path }
    }
}

/// Voice (with No narration) and Pace, under the language row. A language with fewer than two voices keeps today's plain line.
struct VoicePicker: View {
    @Bindable var create: CreateModel
    let player: SamplePlayer
    @State private var open = SoundPickers.debugOpen("voice")
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        if let caps = create.caps.sound {
            let lang = create.voiceLanguage
            let list = SoundRules.voices(caps, language: lang)
            let live = SoundRules.live(create.form.sound, caps: caps, language: lang)
            if !list.isEmpty {
                VStack(alignment: .leading, spacing: Theme.Space.xs) {
                    DisclosureRow(symbol: "waveform", title: tr("cx2.sound.voice"), value: SoundPickers.voiceValue(live, caps: caps, list: list), open: open, identifier: "voiceRow") {
                        if reduceMotion { open.toggle() } else { withAnimation(Theme.Motion.select) { open.toggle() } }
                        if !open { player.stop() }
                    }
                    if open {
                        VStack(alignment: .leading, spacing: 0) {
                            PickItem(title: caps.voiceAuto ?? tr("cx2.sound.voice_auto"), selected: live.voice == SoundCaps.auto, identifier: "voiceOption_auto") { choose(nil) }
                            ForEach(list) { v in
                                PickItem(title: v.name, detail: v.label, selected: live.voice == v.id, sample: (v.id, v.name, v.preview), player: player, identifier: "voiceOption_\(v.id)", playIdentifier: "voicePlay_\(v.id)") { choose(v.id) }
                            }
                            if let nn = caps.noNarration {
                                PickItem(title: nn.label, detail: nn.note, selected: live.voice == SoundCaps.none, identifier: "voiceOption_none") { choose(SoundCaps.none); player.stop() }
                            }
                        }
                        .padding(.leading, 28 + Theme.Space.m - 4)
                        hint(live, lang: lang, caps: caps)
                        if let id = player.failed, list.contains(where: { $0.id == id }) {
                            Text(tr("cx2.sound.sample_error")).font(.role(.footnote)).foregroundStyle(Theme.danger).padding(.leading, 28 + Theme.Space.m).accessibilityIdentifier("sampleError")
                        }
                    }
                    if let pace = caps.pace, live.voice != SoundCaps.none { paceRow(pace, live: live) }
                }
                .onDisappear { player.stop() }
            } else { plainRow(caps) }
        }
    }

    private func choose(_ id: String?) { var s = create.form.sound; s.voice = id; create.form.sound = s; Haptics.play(.selection) }

    @ViewBuilder private func hint(_ live: SoundRules.Live, lang: String, caps: SoundCaps) -> some View {
        let name = create.caps.languages.first { $0.id == lang }?.label ?? Locale.current.localizedString(forLanguageCode: lang) ?? lang
        let text = live.voice == SoundCaps.none ? tr("cx2.sound.none_hint") : (create.form.language == "auto" ? tr("cx2.sound.voice_hint_auto", name) : tr("cx2.sound.voice_hint_exact", name))
        Text(text).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).padding(.leading, 28 + Theme.Space.m)
            .accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("voiceHint")
    }

    /// Slower / Normal / Faster: the system's segmented control (the same height as Music Auto / Off chips' row).
    private func paceRow(_ pace: SoundCaps.Pace, live: SoundRules.Live) -> some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(pace.title).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
            Picker(pace.title, selection: Binding(get: { live.pace }, set: { v in var s = create.form.sound; s.pace = v == SoundCaps.normal ? nil : v; create.form.sound = s; Haptics.play(.selection) })) {
                ForEach(pace.options) { o in Text(o.label).tag(o.id).accessibilityIdentifier("pace_\(o.id)") }
            }
            .pickerStyle(.segmented).accessibilityIdentifier("paceRow")
        }
        .padding(.top, Theme.Space.s)
    }

    /// Today's line: "Voice ... Chosen for you" (a language without a list, e.g. Finnish).
    private func plainRow(_ caps: SoundCaps) -> some View {
        HStack(spacing: Theme.Space.m) {
            Image(systemName: "waveform").font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(width: 28).accessibilityHidden(true)
            Text(create.caps.v2.voice?.title ?? tr("v2.voice_title")).font(.role(.body)).foregroundStyle(Theme.text)
            Spacer(minLength: Theme.Space.s)
            Text(tr("v2.voice_chosen")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary)
        }
        .frame(minHeight: 44).accessibilityElement(children: .combine).accessibilityIdentifier("v2Voice")
    }
}

/// Mood (only while Music is Auto) and, once a mood is chosen, its tracks with samples.
struct MoodPicker: View {
    @Bindable var create: CreateModel
    let player: SamplePlayer
    @State private var open = SoundPickers.debugOpen("mood")
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        if let caps = create.caps.sound, !caps.moods.isEmpty, !create.form.v2.musicOff {
            let live = SoundRules.live(create.form.sound, caps: caps, language: create.voiceLanguage)
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                DisclosureRow(symbol: "music.note", title: caps.moodTitle ?? tr("cx2.sound.mood"), value: SoundRules.moodValue(live, caps: caps, any: tr("cx2.sound.mood_any")), open: open, identifier: "moodRow") {
                    if reduceMotion { open.toggle() } else { withAnimation(Theme.Motion.select) { open.toggle() } }
                    if !open { player.stop() }
                }
                if open {
                    VStack(alignment: .leading, spacing: Theme.Space.s) {
                        WrapLayout(spacing: Theme.Space.s) {
                            MoodChip(title: caps.moodAuto ?? tr("cx2.sound.mood_any"), selected: live.mood == SoundCaps.auto, identifier: "mood_auto") { pick(SoundCaps.auto, caps) }
                            ForEach(caps.moods) { m in MoodChip(title: m.label, selected: live.mood == m.id, identifier: "mood_\(m.id)") { pick(m.id, caps) } }
                        }
                        .accessibilityElement(children: .contain).accessibilityLabel(caps.moodTitle ?? tr("cx2.sound.mood"))
                        Text(tr(live.mood == SoundCaps.auto ? "cx2.sound.mood_hint_any" : "cx2.sound.mood_hint_mood")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        let tracks = SoundRules.tracks(caps, mood: live.mood)
                        if !tracks.isEmpty {
                            Text(caps.trackTitle ?? tr("cx2.sound.track")).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader).padding(.top, Theme.Space.xs)
                            VStack(alignment: .leading, spacing: 0) {
                                PickItem(title: caps.trackAuto ?? tr("cx2.sound.track_auto"), selected: live.track == SoundCaps.auto, identifier: "trackOption_auto") { track(nil) }
                                ForEach(tracks) { t in
                                    PickItem(title: t.title, selected: live.track == t.id, sample: (t.id, t.title, t.preview), player: player, identifier: "trackOption_\(t.id)", playIdentifier: "trackPlay_\(t.id)") { track(t.id) }
                                }
                            }
                            if let id = player.failed, tracks.contains(where: { $0.id == id }) {
                                Text(tr("cx2.sound.sample_error")).font(.role(.footnote)).foregroundStyle(Theme.danger).accessibilityIdentifier("sampleError")
                            }
                        }
                    }
                    .padding(.leading, 28 + Theme.Space.m)
                }
            }
        }
    }

    private func pick(_ mood: String, _ caps: SoundCaps) { create.form.sound = SoundRules.chooseMood(create.form.sound, mood: mood, caps: caps); player.stop(); Haptics.play(.selection) }
    private func track(_ id: String?) { var s = create.form.sound; s.track = id; create.form.sound = s; Haptics.play(.selection) }
}

private struct MoodChip: View {
    let title: String
    let selected: Bool
    var identifier = ""
    let action: () -> Void
    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.minTouch / 2, style: .continuous)
        Button(action: action) {
            HStack(spacing: 6) {
                if selected { Image(systemName: "checkmark").font(.role(.footnote, weight: .bold)).accessibilityHidden(true) }
                Text(title).font(.role(.subhead, weight: .semibold))
            }
            .foregroundStyle(selected ? Theme.primary : Theme.text)
            .padding(.horizontal, Theme.Space.l).frame(minHeight: Theme.minTouch)
            .background(selected ? Theme.primaryContainer : Theme.surfaceRaised, in: shape).contentShape(shape)
        }
        .buttonStyle(.plain).accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton).accessibilityIdentifier(identifier)
    }
}
