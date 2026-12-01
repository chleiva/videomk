import SwiftUI
import VideoMKCore

/// The one Options sheet of Create (docs/UX_2026_REDESIGN.md 4.2): everything the pills do not carry. Quality, Subtitles, Language and the Format tiles.
/// The platform and the look are the pills on the dock and are not repeated here (two ways to set one thing is how "Auto" gets confusing). R207: like Android, Colors (the colour
/// theme, which is not the look) and Background are here, only for a look that can show them (R197).
/// Formats the account cannot use are hidden, not dimmed.
struct CreateOptionsSheet: View {
    @Bindable var create: CreateModel
    /// "Presentation to video": a presentation is not a row of the attach menu (that is two words), it is here. Nil where the server does not offer it or one is attached.
    var onPresentation: (() -> Void)?
    /// R194: something of the person's own (photos, clips, library items) is attached: "Only use my media" is shown, and the presentation row is not (they exclude each other).
    var ownMediaAttached = false
    /// What is attached decides the sections (the person's own pictures or slides keep a still background, so there is no Background with them).
    var attached = LookRules.Attached.nothing
    /// R252: a video is attached (from the phone or from VideoMK): the one switch "Use the sound of my videos" is shown (default on; no per-video question anywhere).
    var videosAttached = false
    @AppStorage(OwnMediaPreference.key) private var ownMediaOnly = true
    @Environment(\.dismiss) private var dismiss
    private var form: CreateForm { create.form }

    var body: some View {
        FittedSheet {
            VStack(alignment: .leading, spacing: Theme.Space.xl) {
                SheetHeader(title: tr("create.options"), closeLabel: tr("common.done"), closeID: "optionsDone") { dismiss() }
                if ownMediaAttached {
                    // the Source group: inputs of the video. The last explicit choice is kept on this phone and is the default of the next video.
                    VStack(alignment: .leading, spacing: Theme.Space.xs) {
                        Toggle(isOn: $ownMediaOnly) { Label(tr("create.own_media"), systemImage: "photo.on.rectangle.angled").font(.role(.body)).foregroundStyle(Theme.text) }
                            .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("ownMediaToggle")
                        Text(tr(ownMediaOnly ? "create.own_media_on" : "create.own_media_off")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    }
                    Divider().overlay(Theme.outline)
                } else if let onPresentation {
                    Button(action: onPresentation) {
                        HStack(spacing: Theme.Space.m) {
                            Image(systemName: "rectangle.on.rectangle").font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(width: 28).accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(tr("create.presentation_row")).font(.role(.body)).foregroundStyle(Theme.text)
                                Text(tr("create.presentation_row_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary)
                            }
                            Spacer(minLength: 0)
                            Image(systemName: "chevron.right").font(.role(.footnote)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
                        }
                        .frame(minHeight: Theme.minTouch).contentShape(Rectangle())
                    }
                    .buttonStyle(.plain).accessibilityElement(children: .combine).accessibilityIdentifier("deckButton")
                    Divider().overlay(Theme.outline)
                }
                if videosAttached {
                    VStack(alignment: .leading, spacing: Theme.Space.xs) {
                        Toggle(isOn: $create.soundOfVideos) { Label(tr("cx.opt.sound"), systemImage: "speaker.wave.2").font(.role(.body)).foregroundStyle(Theme.text) }
                            .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("soundOfVideosToggle")
                        Text(tr("cx.opt.sound_help")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    }
                    Divider().overlay(Theme.outline)
                }
                colorsControl
                backgroundControl
                resolutionControl
                VStack(spacing: 0) {
                    Toggle(isOn: $create.form.captions) { Label(tr("create.subtitles"), systemImage: "captions.bubble").font(.role(.body)).foregroundStyle(Theme.text) }
                        .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("subtitlesToggle")
                    Divider().overlay(Theme.outline)
                    Toggle(isOn: $create.form.coldOpen) {
                        VStack(alignment: .leading, spacing: 2) {
                            Label(tr("create.cold_open"), systemImage: "bolt").font(.role(.body)).foregroundStyle(Theme.text)
                            Text(tr("create.cold_open_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("coldOpenToggle")
                    Divider().overlay(Theme.outline)
                    languageRow
                }
                betterDictationRow
                if readyFormats.count > 1 { group(tr("create.format")) { formatTiles }.id("format") }
                if let note = footnote { Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("optionsFootnote") }
            }
        }
    }

    /// "Better dictation" on or off (on by default where the plan has it); a small line about Pro where it does not. Never a nag: no button, no badge.
    @AppStorage(BetterDictationPreference.key) private var betterOn = true
    @ViewBuilder private var betterDictationRow: some View {
        if let d = create.caps.dictation, d.isUsable {
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                Toggle(isOn: $betterOn) { Label(tr("better.title"), systemImage: "waveform").font(.role(.body)).foregroundStyle(Theme.text) }
                    .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("betterDictationToggle")
                Text(tr("better.hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            }
        } else if let d = create.caps.dictation, d.showsUpgradeHint {
            Text(tr("better.pro")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).accessibilityIdentifier("betterDictationPro")
        }
    }

    private func group<C: View>(_ title: String, @ViewBuilder content: () -> C) -> some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) { SectionLabel(title); content() }
    }

    // colors and background (R197, R207)

    private var sections: OptionsRules.Sections { OptionsRules.sections(form.lookChoice, caps: create.caps.looks, attached: attached) }
    private var wishes: [LookCapabilities.Wish] { create.caps.looks?.wishes ?? [] }

    private var footnote: String? {
        switch sections.footnote { case .whiteboard: tr("create.note_whiteboard"); case .cartoon: tr("create.note_cartoon"); case nil: nil }
    }

    /// Auto, Midnight, Paper, Sunrise: the colours of the video's text, captions and closing card. Not the look (that is the pill).
    @ViewBuilder private var colorsControl: some View {
        if sections.colors {
            group(tr("create.colors")) {
                WrapLayout(spacing: Theme.Space.s) {
                    ForEach([nil] + VideoLook.allCases.map(Optional.some), id: \.self) { l in
                        ChoiceChip(title: l?.title ?? tr("look.auto"), selected: form.look == l, identifier: "colors-\(l?.rawValue ?? "auto")") {
                            let r = OptionsRules.pickColors(l, wish: form.backgroundWish, wishes: wishes)
                            create.form.look = l; create.form.backgroundWish = r.wish
                            Haptics.play(.selection)
                            // a Background that does not fit the new Colors goes back to Auto, and is said aloud (the chips below narrow to the ones that fit)
                            if r.reset { UIAccessibility.post(notification: .announcement, argument: tr("create.background_reset")) }
                        }
                    }
                }
            }
        }
    }

    /// A wish in the server's own words ("Purple 3D gas"); with Colors chosen only the loops that fit them.
    @ViewBuilder private var backgroundControl: some View {
        if sections.background {
            group(tr("create.background")) {
                WrapLayout(spacing: Theme.Space.s) {
                    ChoiceChip(title: tr("look.auto"), selected: form.backgroundWish == nil, identifier: "wish-auto") { create.form.backgroundWish = nil; Haptics.play(.selection) }
                    ForEach(OptionsRules.fit(wishes, colors: form.look)) { w in
                        ChoiceChip(title: w.label, selected: form.backgroundWish == w.say, identifier: "wish-\(w.id)") { create.form.backgroundWish = w.say; Haptics.play(.selection) }
                    }
                }
            }
        }
    }

    // quality

    /// 720p, 1080p, 4K as chips; 4K says what it costs, and its one sentence sits under the row while it is chosen.
    @ViewBuilder private var resolutionControl: some View {
        let choices = form.resolutionChoices(create.caps)
        if choices.count > 1 {
            group(tr("create.quality")) {
                WrapLayout(spacing: Theme.Space.s) {
                    ForEach(choices, id: \.id) { r in
                        ChoiceChip(title: r.creditsMultiplier > 1 ? "\(r.label) · \(tr("create.credits_multiplier", r.creditsMultiplier))" : r.label, selected: form.resolution == r.id,
                                   spoken: r.creditsMultiplier > 1 ? tr("create.credits_multiplier_a11y", r.label, r.creditsMultiplier) : r.label, identifier: "resolution-\(r.id)") { create.form.setResolution(r.id); Haptics.play(.selection) }
                    }
                }
                if let note = form.resolutionNote(create.caps), form.creditsMultiplier > 1 {
                    Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("resolutionNote")
                }
            }
        }
    }

    // language

    private var languageRow: some View {
        Menu {
            Button { create.form.language = "auto" } label: { if form.language == "auto" { Label(tr("create.same_as_my_description"), systemImage: "checkmark") } else { Text(tr("create.same_as_my_description")) } }
            ForEach(create.caps.languages, id: \.id) { l in Button { create.form.language = l.id } label: { if form.language == l.id { Label(l.label, systemImage: "checkmark") } else { Text(l.label) } } }
        } label: {
            HStack {
                Label(tr("create.language"), systemImage: "globe").font(.role(.body)).foregroundStyle(Theme.text)
                Spacer(minLength: Theme.Space.s)
                Text(form.language == "auto" ? tr("create.look_auto") : (create.caps.languages.first { $0.id == form.language }?.label ?? form.language)).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).lineLimit(1)
                Image(systemName: "chevron.up.chevron.down").font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
            }.frame(minHeight: 52).contentShape(Rectangle())
        }
        .accessibilityIdentifier("languageRow")
    }

    // format: the shape is the label

    private var readyFormats: [(id: String, name: String, symbol: String)] {
        [("16:9", tr("aspect.landscape"), "rectangle"), ("9:16", tr("aspect.vertical"), "rectangle.portrait"), ("1:1", tr("aspect.square"), "square"), ("4:5", tr("aspect.portrait"), "rectangle.portrait")]
            .filter { f in create.caps.readyAspects.contains { $0.id == f.0 } }.map { (id: $0.0, name: $0.1, symbol: $0.2) }
    }

    /// Every tile always says its ratio (two upright rectangles look alike without it).
    private var formatTiles: some View {
        HStack(alignment: .top, spacing: Theme.Space.s) {
            ForEach(readyFormats, id: \.id) { f in
                let selected = form.aspect == f.id
                Button { create.form.aspect = f.id; create.form.normalize(create.caps); Haptics.play(.selection) } label: {
                    VStack(spacing: Theme.Space.xs) {
                        AspectGlyph(ratio: f.id).foregroundStyle(selected ? Theme.primary : Theme.textSecondary).frame(width: 30, height: 30)
                        Text(f.id).font(.role(.footnote, weight: .semibold).monospacedDigit()).foregroundStyle(selected ? Theme.primary : Theme.text).lineLimit(1)
                    }
                    .padding(.vertical, Theme.Space.m).frame(maxWidth: .infinity, minHeight: 88)
                    .background(selected ? Theme.primaryContainer : Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
                    .overlay(alignment: .topTrailing) { if selected { Image(systemName: "checkmark.circle.fill").font(.role(.footnote)).foregroundStyle(Theme.primary).padding(6).accessibilityHidden(true) } }
                }
                .buttonStyle(.plain)
                .accessibilityLabel("\(f.name) \(f.id)").accessibilityAddTraits(selected ? .isSelected : []).accessibilityIdentifier("aspect-\(f.id)")
            }
        }
        .dynamicTypeSize(...DynamicTypeSize.accessibility1)
    }
}

/// The frame shape, drawn to its real proportions (16:9, 9:16, 1:1 and 4:5 are told apart at a glance).
struct AspectGlyph: View {
    let ratio: String
    var line: CGFloat = 2
    var radius: CGFloat = 4
    var body: some View {
        let parts = ratio.split(separator: ":").compactMap { Double($0) }
        let r = parts.count == 2 && parts[1] > 0 ? parts[0] / parts[1] : 16.0 / 9.0
        RoundedRectangle(cornerRadius: radius, style: .continuous).strokeBorder(lineWidth: line).aspectRatio(r, contentMode: .fit).accessibilityHidden(true)
    }
}
