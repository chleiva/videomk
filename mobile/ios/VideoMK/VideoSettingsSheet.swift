import SwiftUI
import VideoMKCore

// R362 / R363 Alt A: ONE chip on Create and ONE Video settings sheet (docs/CREATE_UX_R362.md), behind the flag `create_settings_v2` (CreateV2App). Sections in this order: Look, Your recording
// (only with a video attached), Size and length, Sound, Extras. A control that cannot change the video is hidden; one blocked by something the person can fix is dimmed with the reason spoken.
// No credit number anywhere here: 4K and the cut-out say "uses more credits" and the number is only on the countdown card (R340). All rules live in VideoMKCore `CreateV2.swift`.

// MARK: words

enum V2Words {
    static func tileName(_ t: V2Rules.Tile) -> String {
        switch t { case .auto: tr("v2.tile_auto"); case .real: tr("v2.tile_real"); case .sketch: tr("v2.tile_sketch"); case .mix: tr("v2.tile_mix"); case .cartoon: tr("v2.tile_cartoon") }
    }
    static func tileNote(_ t: V2Rules.Tile) -> String {
        switch t { case .auto: tr("v2.note_auto"); case .real: tr("v2.note_real"); case .sketch: tr("v2.note_sketch"); case .mix: tr("v2.note_mix"); case .cartoon: tr("v2.note_cartoon") }
    }
    static func styleName(_ id: String) -> String { switch id { case "night": tr("v2.style_night"); case "neon": tr("v2.style_neon"); default: tr("v2.style_paper") } }
    static func ingredientName(_ o: IngredientOption) -> String {
        guard o.label == o.id else { return o.label }      // the server's own words when it sent them
        switch o.id { case V2Rules.stockVideo: return tr("v2.ing_stock_video"); case V2Rules.stockPhoto: return tr("v2.ing_stock_photo"); case V2Rules.ownMedia: return tr("v2.ing_own_media"); default: return tr("v2.ing_sketch") }
    }
    static func cutoutName(_ id: String) -> String { switch id { case "key": tr("v2.cutout_key"); case "person": tr("v2.cutout_person"); default: tr("v2.cutout_off") } }
}

extension CreateModel {
    /// Short words only: "Shorts", never "Shorts · Reels · TikTok" (a platform name is never cut on the chip).
    func platformShortName(_ chip: PlatformChip) -> String {
        switch chip.id { case "other": tr("pill.video"); case "shorts": tr("pill.shorts"); default: chip.label }
    }

    /// The one line the chip says: "Shorts · about 30 s", "YouTube · 2 min · Sketch neon", "Shorts · about 30 s · Mix paper · 2 changed".
    var v2SummaryText: String {
        let format = form.isCustom(caps) ? tr("create.custom") : (form.chip(caps).map(platformShortName) ?? tr("pill.video"))
        let length: String
        if let t = templateLengthText { length = t }      // a chosen template says its own length until the person picks one
        else if form.usesSuggestedLength { length = tr("v2.length_suggested") }
        else if autoOn { length = AutoLength.menuDetail(quoteView.result) ?? tr("len.auto") }
        else { length = LengthLabel.chip(form.minutes) }
        let own = v2Env.ownAttached
        let styleLabel = form.v2.sketchStyle.map { id in caps.v2.sketchStyle?.options.first { $0.id == id }?.label ?? V2Words.styleName(id) }
        let shows = V2Rules.showsStyle(form.lookChoice, form.v2, caps: caps.v2, ownAttached: own)
        let look = V2Rules.lookPart(tile, tileLabel: V2Words.tileName(tile), style: shows ? styleLabel : nil)
        let n = v2ChangedCount
        return V2Rules.summary(format: format, length: length, look: look, changed: n > 0 ? tr("v2.chip_changed", n) : nil)
    }
}

// MARK: the chip on Create

/// The chip on Create: options glyph, the live summary (two lines at most, the platform name is never cut), chevron. 48 pt tall at least; one sheet opens.
struct V2SummaryChip: View {
    let summary: String
    var enabled = true
    let action: () -> Void
    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous)
        Button(action: action) {
            HStack(spacing: Theme.Space.m) {
                Image(systemName: "slider.horizontal.3").font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.primary).accessibilityHidden(true)
                Text(summary).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).lineLimit(V2Layout.chipMaxLines).multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
                Image(systemName: "chevron.right").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).flipsForRightToLeftLayoutDirection(true).accessibilityHidden(true)
            }
            .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: 48)
            .background(Theme.surfaceRaised, in: shape).overlay(shape.strokeBorder(Theme.outline, lineWidth: 1)).contentShape(shape)
        }
        .buttonStyle(.plain).opacity(enabled ? 1 : 0.5)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(tr("v2.chip_desc", V2Rules.spoken(summary))).accessibilityHint(tr("v2.chip_hint")).accessibilityAddTraits(.isButton)
        .accessibilityIdentifier("summaryChip")
    }
}

// MARK: the sheet

struct VideoSettingsSheet: View {
    @Bindable var create: CreateModel
    let attached: LookRules.Attached
    /// Photos or videos of the person's own are attached ("Only use my media").
    let ownMediaAttached: Bool
    @Environment(\.dismiss) private var dismiss
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.dynamicTypeSize) private var typeSize
    @AccessibilityFocusState private var titleFocused: Bool
    @AppStorage(OwnMediaPreference.key) private var ownMediaOnly = true
    @State private var blocked: V2Rules.Blocked?
    @State private var showCast = false
    @State private var lengthLine: String?
    /// R476 / R477: ONE sample player for the whole sheet (stopped when the sheet closes or the app leaves the front).
    @State private var samples = SamplePlayer()
    @Environment(\.scenePhase) private var scenePhase

    private var form: CreateForm { create.form }
    private var caps: CreateCapabilities { create.caps }
    private var own: Bool { create.v2Env.ownAttached }
    private var video: Bool { create.v2Env.video }
    private var tile: V2Rules.Tile { create.tile }
    private var animation: Animation? { reduceMotion ? nil : Theme.Motion.select }

    var body: some View {
        ScrollViewReader { proxy in
            VStack(spacing: 0) {
                header
                jumpChips(proxy)
                Divider().overlay(Theme.outline).padding(.top, Theme.Space.xs)
                ScrollView {
                    VStack(alignment: .leading, spacing: Theme.Space.xxl) {
                        if let item = create.templateItem { TemplateSheetTop(item: item) { create.resetToTemplate(); Haptics.play(.selection) } }      // Templates (R387): "Started from X", Reset to the template
                        lookSection.id("look")
                        if video { recordingSection.id("recording") }
                        sizeSection.id("size")
                        soundSection.id("sound")
                        extrasSection.id("extras")
                    }
                    .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.l).padding(.bottom, Theme.Space.xxl)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .scrollBounceBehavior(.basedOnSize)
            }
            .task { await jumpIfAsked(proxy) }
        }
        .presentationDetents([.fraction(0.88), .large]).presentationDragIndicator(.visible).presentationBackground(Theme.surface)
        .sheet(isPresented: $showCast) { CharactersSheet(create: create) }
        .onChange(of: ownMediaOnly) { _, now in      // Templates (R387): a change of "Only use my media" that differs from the template's own value is the person's choice (HARD)
            if let own = create.templateItem?.flag("own_media_only"), own != now { create.touchTemplate("own_media_only") }
        }
        .onAppear { create.dismissLookNotice(); Task { try? await Task.sleep(for: .milliseconds(350)); titleFocused = true } }
        .accessibilityIdentifier("videoSettingsSheet")
        .onDisappear { samples.stop() }
        .onChange(of: scenePhase) { _, p in if p != .active { samples.stop() } }
    }

    /// "Change this" on a template opens the sheet at that setting's section (read once).
    private func jumpIfAsked(_ proxy: ScrollViewProxy) async {
        guard let key = create.settingsJump else { return }
        create.settingsJump = nil
        try? await Task.sleep(for: .milliseconds(250))
        let target = key == "recording" && !video ? "look" : key
        if reduceMotion { proxy.scrollTo(target, anchor: .top) } else { withAnimation(Theme.Motion.select) { proxy.scrollTo(target, anchor: .top) } }
    }

    // MARK: header

    private var header: some View {
        VStack(alignment: .leading, spacing: Theme.Space.xs) {
            HStack(alignment: .center, spacing: Theme.Space.m) {
                Text(tr("v2.title")).textRole(.title).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader).accessibilityFocused($titleFocused).accessibilityIdentifier("sheetTitle")
                Spacer(minLength: Theme.Space.s)
                Button { dismiss() } label: { Text(tr("common.done")).font(.role(.body, weight: .semibold)).foregroundStyle(Theme.primary).frame(minWidth: Theme.minTouch, minHeight: Theme.minTouch).contentShape(Rectangle()) }
                    .buttonStyle(.plain).accessibilityIdentifier("videoSettingsDone")
            }
            // the live summary: what the chip will say (polite: VoiceOver hears a change without losing its place)
            Text(tr("v2.summary_live", create.v2SummaryText)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                .accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("settingsSummary")
        }
        .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.xl).frame(maxWidth: .infinity, alignment: .leading)
    }

    private func jumpChips(_ proxy: ScrollViewProxy) -> some View {
        let jumps: [(String, String)] = [("look", tr("v2.jump_look"))] + (video ? [("recording", tr("v2.jump_recording"))] : []) + [("size", tr("v2.jump_size")), ("sound", tr("v2.jump_sound")), ("extras", tr("v2.jump_extras"))]
        return WrapLayout(spacing: Theme.Space.s) {
            ForEach(jumps, id: \.0) { key, title in
                Button {
                    Haptics.play(.selection)
                    if reduceMotion { proxy.scrollTo(key, anchor: .top) } else { withAnimation(Theme.Motion.select) { proxy.scrollTo(key, anchor: .top) } }
                } label: {
                    Text(title).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.primary).padding(.horizontal, Theme.Space.l).padding(.vertical, 8)
                        .background(Theme.primaryContainer, in: Capsule()).frame(minHeight: Theme.minTouch).contentShape(Capsule())
                }
                .buttonStyle(.plain).accessibilityIdentifier("jump-\(key)")
            }
        }
        .padding(.horizontal, Theme.gutter).padding(.top, Theme.Space.xs)
    }

    // MARK: Look

    @ViewBuilder private var lookSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            SectionLabel(tr("v2.sec_look"))
            if let n = create.capsNotice {
                HStack(spacing: Theme.Space.m) {
                    Text(tr(n.stringKey)).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: Theme.Space.xs)
                    if n.offersTryAgain { FixChip(title: tr("create.caps_try_again")) { create.retryCapabilities(userID: create.userID) } }
                }
            }
            if let looks = caps.looks { tiles(looks) }
            let sections = OptionsRules.sections(form.lookChoice, caps: caps.looks, attached: attached)
            BackdropTiles(create: create)      // R485/R511: the Background picture, right under Characters (draws nothing unless the server offers it)
            if sections.colors { colorsControl }
            if sections.background { backgroundControl }
        }
    }

    private func tiles(_ looks: LookCapabilities) -> some View {
        let all = LookRules.tiles(looks, attached: attached)
        func base(_ id: String) -> LookRules.Tile? { all.first { $0.id == id } }
        let ing = caps.v2.ingredients
        let mixOK = ing != nil && ing?.mixAvailable == true && base("real")?.locked == false && base("whiteboard")?.locked == false && ing?.option(V2Rules.sketch)?.available != false
        var entries: [(V2Rules.Tile, LookRules.Tile)] = []
        if let t = base("auto") { entries.append((.auto, t)) }
        if let t = base("real") { entries.append((.real, t)) }
        if let t = base("whiteboard") { entries.append((.sketch, t)) }
        if ing != nil, let t = base("real"), base("whiteboard") != nil { entries.append((.mix, t)) }
        if let t = base("cartoon") { entries.append((.cartoon, t)) }
        let row = typeSize.isAccessibilitySize
        let columns = typeSize >= .xLarge ? 2 : 3
        let experimental = caps.experimentalLooks
        return VStack(alignment: .leading, spacing: Theme.Space.m) {
            if row {
                VStack(spacing: Theme.Space.m) { ForEach(entries, id: \.0) { t, b in tileView(t, b, dimmed: dimmed(t, b, mixOK: mixOK), mixOK: mixOK, row: true, tagged: tagged(t, ing, experimental), experimental: experimental) } }
            } else {
                LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: Theme.Space.m, alignment: .top), count: columns), alignment: .leading, spacing: Theme.Space.l) {
                    ForEach(entries, id: \.0) { t, b in tileView(t, b, dimmed: dimmed(t, b, mixOK: mixOK), mixOK: mixOK, row: false, tagged: tagged(t, ing, experimental), experimental: experimental) }
                }
                .padding(.top, 4)      // room for the ring of a chosen tile in the first row
            }
            // one line under the tiles that says what the choice means
            Text(V2Words.tileNote(tile)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("v2LookNote")
            if ing != nil, entries.contains(where: { $0.0 == .mix }), !mixOK { Text(tr("v2.mix_unavailable")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("v2MixUnavailable") }
            if ExperimentalRules.lookTagsShown, tile == .mix, ing?.mixExperimental == true, let note = ing?.mixNote { Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("v2MixNote") }
            ExperimentalLine(look: form.lookChoice.look, looks: looks, experimental: experimental)
            // the length was moved for the look ("Length changed to 45 s. Cartoon needs 45 s or more.")
            if let line = create.lookNotice { Text(line).font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("lookNotice") }
            if let ing, tile == .real || tile == .sketch || tile == .mix { ingredientsBlock(ing) }
            if tile == .cartoon, create.lookHasCast { charactersRow(looks) }
        }
    }

    private func dimmed(_ t: V2Rules.Tile, _ b: LookRules.Tile, mixOK: Bool) -> Bool { b.locked || (t == .mix && !mixOK) }
    private func tagged(_ t: V2Rules.Tile, _ ing: IngredientCaps?, _ exp: ExperimentalCaps) -> Bool { ExperimentalRules.lookTagsShown && ((t == .cartoon && exp.isExperimental("cartoon")) || (t == .mix && ing?.mixExperimental == true)) }      // R511: the switch covers both tiles (&& binds tighter than ||)

    private func tileView(_ t: V2Rules.Tile, _ b: LookRules.Tile, dimmed: Bool, mixOK: Bool, row: Bool, tagged: Bool, experimental: ExperimentalCaps) -> some View {
        let label = V2Words.tileName(t), selected = tile == t
        var option = b.option; option.label = label
        if t == .mix { option = LookCapabilities.Option(id: "mix", label: label) }
        let reason: String? = t == .mix && !mixOK && !b.locked ? tr("v2.mix_dimmed_desc") : lockReason(b)
        let words = HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
            Text(label).font(.role(.headline)).foregroundStyle(Theme.text).multilineTextAlignment(.leading).lineLimit(1).minimumScaleFactor(0.7).fixedSize(horizontal: false, vertical: true)   // R511: one line, never "Cart-oon"
            if tagged { ExperimentalTag(experimental: experimental) }
        }
        let face = Group {
            if row { HStack(alignment: .center, spacing: Theme.Space.m) { LookPicture(option: option, selected: selected, row: true); words } }
            else { VStack(alignment: .leading, spacing: Theme.Space.s) { LookPicture(option: option, selected: selected, row: false); words } }
        }
        .frame(maxWidth: .infinity, alignment: .topLeading).contentShape(Rectangle())
        let spoken = ExperimentalRules.spoken(label, experimental: tagged, caps: experimental)
        return Group {
            if dimmed {
                // "you cannot have this" has one look: in place, dimmed, with its reason spoken; a tap answers softly and changes nothing
                face.opacity(0.4)
                    .accessibilityElement(children: .ignore).accessibilityLabel(spoken).accessibilityValue(reason ?? "").accessibilityAddTraits(.isButton)
                    .disabled(true).onTapGesture { Haptics.play(.selection) }
            } else {
                Button { pick(t) } label: { face }
                    .buttonStyle(TilePress())
                    .accessibilityElement(children: .ignore).accessibilityLabel(spoken).accessibilityValue(V2Words.tileNote(t))
                    .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
            }
        }
        .accessibilityIdentifier("v2Tile-\(t.rawValue)")
    }

    private func lockReason(_ t: LookRules.Tile) -> String? {
        switch t.blocked {
        case .plan: t.option.requiresPlan.map { tr("looks.plan", $0) } ?? tr("looks.plan_none")
        case .photos: tr("looks.no_photos")
        case .deck: tr("looks.no_deck")
        case nil: nil
        }
    }

    private func pick(_ t: V2Rules.Tile) {
        Haptics.play(.selection)
        blocked = nil
        let nudge = withAnimation(animation) { create.pickTile(t, attached: attached) }
        if let nudge { create.sayAboutLook(LookWords.moved(nudge, form: create.form, caps: create.caps)) }
    }

    // MARK: ingredients and sketch style

    private func blockedText(_ b: V2Rules.Blocked?) -> String? {
        switch b { case .last: tr("v2.ing_last"); case .needMedia: tr("v2.ing_need_media"); case .locked: tr("v2.ing_locked"); default: nil }
    }

    private func ingredientsBlock(_ ing: IngredientCaps) -> some View {
        let on = V2Rules.effective(form.lookChoice, form.v2, caps: caps.v2, ownAttached: own)
        return VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(ing.title ?? tr("v2.ing_title"))
            WrapLayout(spacing: Theme.Space.s) {
                ForEach(ing.options.filter { V2Rules.all.contains($0.id) }, id: \.id) { opt in
                    let dim: String? = !opt.available ? tr("v2.mix_unavailable") : (opt.id == V2Rules.ownMedia && !own ? tr("v2.ing_need_media") : nil)
                    V2Chip(title: V2Words.ingredientName(opt), selected: on.contains(opt.id), dim: dim, checkbox: true, identifier: "v2Ing-\(opt.id)") {
                        let r = create.toggleIngredient(opt.id)
                        blocked = r
                        if let line = blockedText(r) { UIAccessibility.post(notification: .announcement, argument: line) }
                    }
                }
            }
            if let line = blockedText(blocked) { Text(line).font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("v2IngNote") }
            if let note = ing.note { Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
            if V2Rules.showsStyle(form.lookChoice, form.v2, caps: caps.v2, ownAttached: own) { styleBlock }
        }
    }

    @ViewBuilder private var styleBlock: some View {
        if let styles = caps.v2.sketchStyle, !styles.options.isEmpty {
            let shown = form.v2.sketchStyle ?? styles.defaultStyle
            let shownOption = styles.options.first { $0.id == shown }
            let layout = typeSize.isAccessibilitySize ? AnyLayout(VStackLayout(alignment: .leading, spacing: Theme.Space.m)) : AnyLayout(HStackLayout(alignment: .top, spacing: Theme.Space.s))
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                SectionLabel(styles.title ?? tr("v2.style_title")).padding(.top, Theme.Space.s)
                layout {
                    ForEach(styles.options, id: \.id) { st in
                        let selected = form.v2.sketchStyle == st.id
                        let label = st.label == st.id ? V2Words.styleName(st.id) : st.label
                        Button {
                            // tapping the chosen swatch again hands the choice back to the agent (untouched = nothing sent)
                            var v = form.v2; v.sketchStyle = selected ? nil : st.id; create.setV2(v); Haptics.play(.selection)
                        } label: {
                            VStack(spacing: 4) {
                                StylePreview(style: st.id).aspectRatio(1.6, contentMode: .fit).clipShape(RoundedRectangle(cornerRadius: Theme.Radii.thumb - 2, style: .continuous)).padding(selected ? 3 : 1)
                                    .overlay(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous).strokeBorder(selected ? Theme.primary : Theme.outline, lineWidth: selected ? 2.5 : 1))
                                HStack(spacing: 4) {
                                    if selected { Image(systemName: "checkmark").font(.role(.footnote, weight: .bold)).foregroundStyle(Theme.primary).accessibilityHidden(true) }
                                    Text(label).font(.role(.subhead, weight: .semibold)).foregroundStyle(selected ? Theme.primary : Theme.text).multilineTextAlignment(.center)
                                }
                            }
                            .frame(maxWidth: .infinity, minHeight: Theme.minTouch).contentShape(Rectangle())
                        }
                        .buttonStyle(TilePress())
                        .accessibilityElement(children: .ignore).accessibilityLabel([label, st.note].compactMap { $0 }.joined(separator: ", ")).accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
                        .accessibilityIdentifier("v2Style-\(st.id)")
                    }
                }
                // the larger preview of the chosen (or the agent's default) style
                StylePreview(style: shown).aspectRatio(16.0 / 7.0, contentMode: .fit).clipShape(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous).strokeBorder(Theme.outline, lineWidth: 1))
                    .accessibilityElement(children: .ignore).accessibilityLabel(tr("v2.style_preview_desc", shownOption.map { $0.label == $0.id ? V2Words.styleName($0.id) : $0.label } ?? V2Words.styleName(shown)))
                    .accessibilityIdentifier("v2StylePreview")
                if let note = shownOption?.note { Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
            }
        }
    }

    // MARK: characters (Cartoon)

    private func charactersRow(_ looks: LookCapabilities) -> some View {
        let choice = form.lookChoice
        let faces = choice.cast.compactMap { looks.cast?.member($0) }
        let value = faces.isEmpty ? tr("look.auto") : Localization.shared.list(faces.map(\.name))
        return Button { showCast = true; Haptics.play(.selection) } label: {
            HStack(spacing: Theme.Space.m) {
                // build 67: the decorative icon is left out at the largest sizes (it overlapped the title and pushed it to "Charac-ters")
                if !typeSize.isAccessibilitySize { Image(systemName: "person.2").font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(width: 28).accessibilityHidden(true) }
                if typeSize.isAccessibilitySize {
                    // build 67: at the largest sizes the chosen names go under the title (beside it they were pushed out)
                    VStack(alignment: .leading, spacing: 2) {
                        Text(tr("looks.cast")).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                        Text(value).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    }
                    Spacer(minLength: Theme.Space.s)
                } else {
                    // R511: the label keeps its one line (Android showed "Char / acter / s" while the names took the width); the names get what is left, truncated
                    Text(tr("looks.cast")).font(.role(.body)).foregroundStyle(Theme.text).lineLimit(1).fixedSize(horizontal: true, vertical: false).layoutPriority(1)
                    Spacer(minLength: Theme.Space.s)
                    Text(value).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).lineLimit(1).truncationMode(.tail)
                }
                Image(systemName: "chevron.right").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).flipsForRightToLeftLayoutDirection(true).accessibilityHidden(true)
            }
            .frame(minHeight: 52).contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityElement(children: .ignore).accessibilityLabel(tr("looks.cast")).accessibilityValue(value).accessibilityAddTraits(.isButton).accessibilityIdentifier("v2Characters")
    }

    // MARK: Colors and Background (the server's older rows for how it looks)

    private var wishes: [LookCapabilities.Wish] { caps.looks?.wishes ?? [] }

    private var colorsControl: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("create.colors"))
            WrapLayout(spacing: Theme.Space.s) {
                ForEach([nil] + VideoLook.allCases.map(Optional.some), id: \.self) { l in
                    V2Chip(title: l?.title ?? tr("look.auto"), selected: form.look == l, identifier: "colors-\(l?.rawValue ?? "auto")") {
                        let r = OptionsRules.pickColors(l, wish: form.backgroundWish, wishes: wishes)
                        create.form.look = l; create.form.backgroundWish = r.wish
                        Haptics.play(.selection)
                        if r.reset { UIAccessibility.post(notification: .announcement, argument: tr("create.background_reset")) }
                    }
                }
            }
        }
    }

    private var backgroundControl: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            SectionLabel(tr("create.background"))
            WrapLayout(spacing: Theme.Space.s) {
                V2Chip(title: tr("look.auto"), selected: form.backgroundWish == nil, identifier: "wish-auto") { create.form.backgroundWish = nil; Haptics.play(.selection) }
                ForEach(OptionsRules.fit(wishes, colors: form.look)) { w in
                    V2Chip(title: w.label, selected: form.backgroundWish == w.say, identifier: "wish-\(w.id)") { create.form.backgroundWish = w.say; Haptics.play(.selection) }
                }
            }
        }
    }

    // MARK: Your recording

    @ViewBuilder private var recordingSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            SectionLabel(tr("v2.sec_recording"))
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                Toggle(isOn: $create.soundOfVideos) { Label(tr("cx.opt.sound"), systemImage: "speaker.wave.2").font(.role(.body)).foregroundStyle(Theme.text) }
                    .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("soundOfVideosToggle")
                Text(tr("cx.opt.sound_help")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            }
            if V2Rules.showsCutout(form.lookChoice, form.v2, caps: caps.v2, ownAttached: own, video: true) {
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    Text(tr("v2.cutout_title")).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
                    WrapLayout(spacing: Theme.Space.s) {
                        ForEach(V2Rules.cutouts, id: \.self) { c in
                            V2Chip(title: V2Words.cutoutName(c), selected: form.v2.cutout == c, tag: caps.v2.experimentalCutouts.contains(c) ? ExperimentalRules.label(caps.experimentalLooks) : nil, identifier: "v2Cutout-\(c)") {
                                var v = form.v2; v.cutout = c; create.setV2(v); Haptics.play(.selection)
                            }
                        }
                    }
                    if form.v2.cutout != "off" {
                        Text(tr("v2.cutout_more")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("v2CutoutMore")
                        if caps.v2.experimentalCutouts.contains(form.v2.cutout), let note = caps.v2.cutoutNote { Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
                    }
                }
                Toggle(isOn: Binding(get: { form.v2.split }, set: { on in var v = form.v2; v.split = on; create.setV2(v) })) { Label(tr("v2.split"), systemImage: "rectangle.split.2x1").font(.role(.body)).foregroundStyle(Theme.text) }
                    .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("v2Split")
            }
            polishRows
        }
    }

    /// R378 / R388 / R392: "Polish my voice" (with the sub-switch "Trim pauses and fillers") and "Soften skin": Experimental, free, OFF unless chosen, only with the person's own recording
    /// (Polish also needs its sound kept) and only where the server lists them.
    @ViewBuilder private var polishRows: some View {
        let tag = ExperimentalRules.label(caps.experimentalLooks)
        let polishShown = V2Rules.polishShown(caps.v2, video: video, soundKept: create.soundOfVideos)
        let softenShown = V2Rules.softenShown(caps.v2, video: video)
        if polishShown || softenShown {
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                if polishShown {
                    ExperimentalSwitchRow(title: caps.v2.polish?.title ?? tr("v2.polish_title"), hint: caps.v2.polish?.note ?? tr("v2.polish_hint"),
                                          isOn: Binding(get: { form.v2.polish }, set: { on in var v = form.v2; v.polish = on; if !on { v.tighten = false }; create.setV2(v); Haptics.play(.selection) }),
                                          experimental: tag, symbol: "waveform", identifier: "v2Polish")
                    if V2Rules.tightenShown(caps.v2, video: video, soundKept: create.soundOfVideos, polishOn: form.v2.polish) {
                        ExperimentalSwitchRow(title: caps.v2.polish?.tightenTitle ?? tr("v2.tighten_title"), hint: caps.v2.polish?.tightenNote ?? tr("v2.tighten_hint"),
                                              isOn: Binding(get: { form.v2.tighten }, set: { on in var v = form.v2; v.tighten = on; create.setV2(v); Haptics.play(.selection) }), nested: true, identifier: "v2Tighten")
                    }
                }
                if softenShown {
                    ExperimentalSwitchRow(title: caps.v2.soften?.title ?? tr("v2.soften_title"), hint: caps.v2.soften?.note ?? tr("v2.soften_hint"),
                                          isOn: Binding(get: { form.v2.soften }, set: { on in var v = form.v2; v.soften = on; create.setV2(v); Haptics.play(.selection) }),
                                          experimental: tag, symbol: "face.smiling", identifier: "v2Soften")
                }
            }
        }
    }

    // MARK: Size and length

    private var formatChips: [PlatformChip] {
        let all = PlatformChips.make(caps)
        let ready = all.filter(\.supported)
        return ready.isEmpty ? all : ready
    }

    @ViewBuilder private var sizeSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            SectionLabel(tr("v2.sec_size"))
            Text(tr("v2.size_format")).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
            let current = form.chip(caps)
            LazyVGrid(columns: [GridItem(.adaptive(minimum: typeSize.isAccessibilitySize ? 150 : 96), spacing: Theme.Space.s, alignment: .top)], alignment: .leading, spacing: Theme.Space.s) {
                ForEach(formatChips) { chip in
                    let selected = current?.id == chip.id && !form.isCustom(caps)
                    let name = create.platformShortName(chip)
                    Button {
                        if chip.supported { create.form.select(chip); Haptics.play(.selection) } else { Haptics.play(.warning) }
                    } label: {
                        VStack(spacing: 4) {
                            AspectGlyph(ratio: chip.aspect).foregroundStyle(selected ? Theme.primary : Theme.textSecondary).frame(width: 30, height: 30)
                            Text(name).font(.role(.subhead, weight: .semibold)).foregroundStyle(selected ? Theme.primary : Theme.text).multilineTextAlignment(.center).lineLimit(2).fixedSize(horizontal: false, vertical: true)
                            Text(chip.aspect).font(.role(.caption).monospacedDigit()).foregroundStyle(Theme.textSecondary)
                        }
                        .padding(Theme.Space.m).frame(maxWidth: .infinity, minHeight: 84)
                        .background(selected ? Theme.primaryContainer : Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(TilePress()).opacity(chip.supported ? 1 : 0.4)
                    .accessibilityElement(children: .ignore).accessibilityLabel(tr("v2.format_desc", name, chip.aspect)).accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
                    .accessibilityIdentifier("platform-\(chip.id)")
                }
            }
            Text(tr("v2.size_length")).font(.role(.headline)).foregroundStyle(Theme.text).padding(.top, Theme.Space.s).accessibilityAddTraits(.isHeader)
            lengthChips
        }
    }

    @ViewBuilder private var lengthChips: some View {
        let max = form.chip(caps)?.maxMinutes
        let auto = create.autoOn, result = create.quoteView.result
        WrapLayout(spacing: Theme.Space.s) {
            if form.hasDeck, let p = form.deckPrice {      // a presentation has its own suggested length
                V2Chip(title: tr("v2.length_suggested") + " · " + LengthLabel.chip(p.suggestedMinutes), selected: form.usesSuggestedLength, identifier: "length-suggested") { create.form.useSuggestedLength(); Haptics.play(.selection) }
            }
            if AutoLength.offered(caps) && !form.hasDeck {      // R283: Auto first; its number is known once the quote has answered
                let title = [tr("len.auto"), auto ? AutoLength.menuDetail(result) : nil].compactMap { $0 }.joined(separator: " · ")
                V2Chip(title: title, selected: auto, identifier: "length-auto") { create.form.setAuto(); Haptics.play(.selection) }
            }
            ForEach(caps.lengthPresets, id: \.self) { m in
                let over = max.map { m > $0 + 1e-9 } ?? false
                let reason: String? = over ? tr("create.max_length", form.chip(caps)?.label ?? "", LengthLabel.clock(max ?? m)) : nil
                V2Chip(title: LengthLabel.chip(m), spoken: LengthLabel.spoken(m), selected: !auto && !form.usesSuggestedLength && form.minutes == m, dim: reason, identifier: "length-\(m < 1 ? "\(Int((m * 60).rounded()))s" : "\(Int(m))")") {
                    if !over { create.form.setMinutes(m); Haptics.play(.selection) }
                }
            }
        }
        // a one-line note when the platform limits the length, or what Auto does
        if let chip = form.chip(caps), let max { Text(tr("create.max_length", chip.label, LengthLabel.clock(max))).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("v2LengthNote") }
        else if auto, !form.hasDeck { Text(AutoLength.note(result, planMaxMinutes: result?.limits?.maxMinutes)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("v2LengthNote") }
    }

    // MARK: Sound

    @ViewBuilder private var soundSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            SectionLabel(tr("v2.sec_sound"))
            languageRow
            if caps.sound != nil { VoicePicker(create: create, player: samples) }      // R476 / slice 8: the Voice list (No narration last) and Pace, when the server offers them
            else if let v = caps.v2.voice {      // Voice: chosen for you (read only: an older server)
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: Theme.Space.m) {
                        Image(systemName: "waveform").font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(width: 28).accessibilityHidden(true)
                        Text(v.title ?? tr("v2.voice_title")).font(.role(.body)).foregroundStyle(Theme.text)
                        Spacer(minLength: Theme.Space.s)
                        Text(tr("v2.voice_chosen")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary)
                    }
                    if let note = v.note { Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).padding(.leading, 28 + Theme.Space.m) }
                }
                .frame(minHeight: 44).accessibilityElement(children: .combine).accessibilityIdentifier("v2Voice")
            }
            if let m = caps.v2.music {      // Music: Auto or Off (`music: off` is sent only when Off)
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    Text(m.title ?? tr("v2.music_title")).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
                    WrapLayout(spacing: Theme.Space.s) {
                        ForEach(m.options.filter { $0.id == "auto" || $0.id == "off" }, id: \.id) { opt in
                            let off = opt.id == "off"
                            V2Chip(title: opt.label == opt.id ? tr(off ? "v2.music_off" : "v2.music_auto") : opt.label, selected: form.v2.musicOff == off, identifier: "v2Music-\(opt.id)") {
                                var v = form.v2; v.musicOff = off; create.setV2(v); Haptics.play(.selection)
                            }
                        }
                    }
                    if let note = m.options.first(where: { $0.id == (form.v2.musicOff ? "off" : "auto") })?.note {
                        Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("v2MusicNote")
                    }
                }
            }
            MoodPicker(create: create, player: samples)      // R477: Mood and Track, only while Music is Auto and the server lists them
            if let motion = caps.v2.motion { motionRow(motion) }      // R341: only where the server says `capabilities.motion_style.available`
        }
    }

    /// R341: `Motion: Calm / Dynamic` (default Calm: nothing is sent). With the phone's Reduce Motion on, Dynamic is kept as the person's wish but the video is made calm (`reduced_motion: true` is sent), and one line says so.
    private func motionRow(_ motion: MotionCaps) -> some View {
        let dynamic = form.v2.motionDynamic
        let note = dynamic ? motion.dynamicNote : motion.calmNote
        return VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(tr("v2.motion_title")).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
            WrapLayout(spacing: Theme.Space.s) {
                V2Chip(title: motion.calmLabel ?? tr("v2.motion_calm"), selected: !dynamic, identifier: "v2Motion-calm") { var v = form.v2; v.motionDynamic = false; create.setV2(v); Haptics.play(.selection) }
                V2Chip(title: motion.dynamicLabel ?? tr("v2.motion_dynamic"), selected: dynamic, dim: create.reducedMotion ? tr("v2.motion_reduced") : nil, identifier: "v2Motion-dynamic") { var v = form.v2; v.motionDynamic = true; create.setV2(v); Haptics.play(.selection) }
            }
            .accessibilityElement(children: .contain).accessibilityLabel(tr("v2.motion_title"))
            if let note { Text(note).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("v2MotionNote") }
            if create.reducedMotion {   // R530: greyed (dim) with the reason whenever the phone asks for reduced motion, the one case Dynamic cannot apply
                Text(tr("v2.motion_reduced")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("v2MotionReduced")
            }
        }
        .onAppear { create.watchReducedMotion() }
    }

    private var languageRow: some View {
        Menu {
            Button { create.form.language = "auto" } label: { if form.language == "auto" { Label(tr("create.same_as_my_description"), systemImage: "checkmark") } else { Text(tr("create.same_as_my_description")) } }
            ForEach(caps.languages, id: \.id) { l in Button { create.form.language = l.id } label: { if form.language == l.id { Label(l.label, systemImage: "checkmark") } else { Text(l.label) } } }
        } label: {
            HStack {
                Label(tr("create.language"), systemImage: "globe").font(.role(.body)).foregroundStyle(Theme.text)
                Spacer(minLength: Theme.Space.s)
                Text(form.language == "auto" ? tr("create.look_auto") : (caps.languages.first { $0.id == form.language }?.label ?? form.language)).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).lineLimit(1)
                Image(systemName: "chevron.up.chevron.down").font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
            }
            .frame(minHeight: 52).contentShape(Rectangle())
        }
        .accessibilityIdentifier("languageRow")
    }

    // MARK: Extras

    @ViewBuilder private var extrasSection: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            SectionLabel(tr("v2.sec_extras"))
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
                if create.caps.brand?.exists == true {      // R474: only for an account with a saved brand; on by default; `brand: false` only when off
                    Divider().overlay(Theme.outline)
                    Toggle(isOn: $create.form.brandOn) {
                        VStack(alignment: .leading, spacing: 2) {
                            Label(tr("create.brand_title"), systemImage: "paintpalette").font(.role(.body)).foregroundStyle(Theme.text)
                            Text(tr("create.brand_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("brandToggle")
                }
                if ownMediaAttached {
                    Divider().overlay(Theme.outline)
                    VStack(alignment: .leading, spacing: Theme.Space.xs) {
                        Toggle(isOn: $ownMediaOnly) { Label(tr("create.own_media"), systemImage: "photo.on.rectangle.angled").font(.role(.body)).foregroundStyle(Theme.text) }
                            .tint(Theme.primary).frame(minHeight: 52).accessibilityIdentifier("ownMediaToggle")
                        Text(tr(ownMediaOnly ? "create.own_media_on" : "create.own_media_off")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            // Quality: the server's list; a higher one says "uses more credits" and never a number (R340)
            let choices = form.resolutionChoices(caps)
            if choices.count > 1 {
                VStack(alignment: .leading, spacing: Theme.Space.s) {
                    Text(tr("create.quality")).font(.role(.headline)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
                    WrapLayout(spacing: Theme.Space.s) {
                        ForEach(choices, id: \.id) { r in
                            V2Chip(title: r.label, selected: form.resolution == r.id, identifier: "resolution-\(r.id)") { create.form.setResolution(r.id); Haptics.play(.selection) }
                        }
                    }
                    if choices.contains(where: { $0.creditsMultiplier > 1 }) {
                        Text(tr("v2.quality_4k")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("v2Quality4k")
                    }
                }
            }
            // the way back: everything in this sheet to what is suggested
            Button { create.resetSettings(); blocked = nil; Haptics.play(.selection) } label: { Text(tr("v2.reset")) }
                .buttonStyle(TextButtonStyle()).frame(maxWidth: .infinity).accessibilityIdentifier("v2Reset")
        }
    }
}

// MARK: chips and previews

/// One choice among a few, or one ingredient among several: a pill; chosen = tonal fill + tick (never colour alone). `dim`: shown, cannot be changed, its reason is spoken.
private struct V2Chip: View {
    let title: String
    var spoken: String?
    var selected = false
    var dim: String?
    var tag: String?
    var checkbox = false
    var identifier = ""
    let action: () -> Void

    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.minTouch / 2, style: .continuous)
        let label = spoken ?? title
        Button(action: action) {
            HStack(spacing: 6) {
                if selected { Image(systemName: "checkmark").font(.role(.footnote, weight: .bold)).accessibilityHidden(true) }
                Text(title).font(.role(.subhead, weight: .semibold)).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                if let tag { Text(tag).font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.primary).lineLimit(1).fixedSize().padding(.horizontal, Theme.Space.s).padding(.vertical, 2).background(Theme.primaryContainer, in: Capsule()).accessibilityHidden(true) }
            }
            .foregroundStyle(selected ? Theme.primary : Theme.text)
            .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(minHeight: Theme.minTouch)
            .background(selected ? Theme.primaryContainer : Theme.surfaceRaised, in: shape)
            .opacity(dim != nil ? 0.4 : 1).contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(dim.map { tr("v2.ing_dimmed_desc", label, $0) } ?? [label, tag].compactMap { $0 }.joined(separator: ", "))
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
        .accessibilityIdentifier(identifier)
    }
}

/// Invented preview of a sketch style: paper (dark marker on cream), night (light ink on a dark board), neon (glowing lines on black). Drawn, so it works dark and light and needs no image.
struct StylePreview: View {
    let style: String
    var body: some View {
        let bg: Color, ink: Color, glow: Color?
        switch style {
        case "night": (bg, ink, glow) = (Color(red: 0.078, green: 0.106, blue: 0.227), Color(red: 0.902, green: 0.918, blue: 1.0), nil)
        case "neon": (bg, ink, glow) = (Color.black, Color(red: 0.224, green: 0.941, blue: 1.0), Color(red: 1.0, green: 0.239, blue: 0.855))
        default: (bg, ink, glow) = (Color(red: 0.98, green: 0.965, blue: 0.933), Color(red: 0.169, green: 0.169, blue: 0.169), nil)
        }
        return Canvas { ctx, size in
            let w = size.width, h = size.height
            func strokes(_ color: Color, _ width: CGFloat, _ alpha: Double) {
                let s = StrokeStyle(lineWidth: width, lineCap: .round)
                var p = Path()
                p.move(to: CGPoint(x: w * 0.10, y: h * 0.70))
                p.addQuadCurve(to: CGPoint(x: w * 0.46, y: h * 0.55), control: CGPoint(x: w * 0.28, y: h * 0.15))
                p.addQuadCurve(to: CGPoint(x: w * 0.78, y: h * 0.30), control: CGPoint(x: w * 0.60, y: h * 0.85))
                ctx.stroke(p, with: .color(color.opacity(alpha)), style: s)
                ctx.stroke(Path(ellipseIn: CGRect(x: w * 0.80 - h * 0.16, y: h * 0.62 - h * 0.16, width: h * 0.32, height: h * 0.32)), with: .color(color.opacity(alpha)), style: s)
                var l = Path(); l.move(to: CGPoint(x: w * 0.12, y: h * 0.88)); l.addLine(to: CGPoint(x: w * 0.55, y: h * 0.88))
                ctx.stroke(l, with: .color(color.opacity(alpha)), style: s)
            }
            if let glow { strokes(glow, h * 0.10, 0.25); strokes(glow, h * 0.05, 0.5) }
            strokes(ink, h * 0.028, 1)
        }
        .background(bg)
        .accessibilityHidden(true)
    }
}
