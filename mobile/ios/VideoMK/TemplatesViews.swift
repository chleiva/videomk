import SwiftUI
import VideoMKCore

// Templates on Create (R387, docs/TEMPLATES_R387.md; the web's Templates.tsx and Android's TemplatesUi.kt): the quiet "Start from a template" link, the gallery sheet (a grid of cards, then the template's detail),
// the "Started from" strip with its "Change this" rows and Remove, the dashed slot tiles, the one suggestion line and the one notes line. Pure drawing: `CreateModel` (CreateModelTemplates.swift) owns the state
// and every rule is in VideoMKCore `TemplateRules`. Nothing here is drawn unless the server lists templates and the redesigned Create is on.

// MARK: words

enum TemplateWords {
    static func lengthText(_ l: TemplateRules.Length) -> String {
        switch l {
        case .recording: tr("tpl.len_recording")
        case .media: tr("tpl.len_media")
        case .deck: tr("tpl.len_deck")
        case .auto: tr("tpl.len_auto")
        case .about(let t): tr("tpl.len_about", t)
        }
    }

    static func fieldLabel(_ field: String) -> String {
        switch field {
        case "look": tr("tpl.field_look")
        case "ingredients": tr("tpl.field_ingredients")
        case "sketch_style": tr("tpl.field_sketch_style")
        case "layout": tr("tpl.field_layout")
        case "cutout": tr("tpl.field_cutout")
        case "voice_polish": tr("tpl.field_voice_polish")
        case "aspect": tr("tpl.field_aspect")
        case "length": tr("tpl.field_length")
        case "music": tr("tpl.field_music")
        case "captions": tr("tpl.field_captions")
        default: tr("tpl.field_own_media_only")
        }
    }

    static func valueText(_ row: TemplateRules.SettingRow, aspectName: (String) -> String) -> String {
        let v = row.value
        if let l = row.length { return lengthText(l) }
        if v.hasPrefix("aspect:") { return aspectName(String(v.dropFirst("aspect:".count))) }
        if row.field == "look" {
            let base: String
            switch v { case "sketchboard": base = tr("tpl.val_sketchboard"); case "real": base = tr("tpl.val_real"); case "cartoon": base = tr("tpl.val_cartoon"); default: base = tr("tpl.val_auto") }
            guard let style = row.style else { return base }
            let s: String
            switch style { case "neon": s = tr("tpl.val_neon"); case "paper": s = tr("tpl.val_paper"); default: s = tr("tpl.val_night") }
            return "\(base) · \(s)"
        }
        switch v {
        case "own_media": return tr("tpl.val_own_media")
        case "split": return tr("tpl.val_split")
        case "person": return tr("tpl.val_person")
        case "key": return tr("tpl.val_key")
        case "polished": return tr("tpl.val_polished")
        case "on": return tr("tpl.val_on")
        case "off": return tr("tpl.val_off")
        default: return tr("tpl.val_auto")
        }
    }

    /// "A video of you talking is needed. Nothing is charged until then." / "Fill in [audience], then create."
    static func blockLine(_ b: TemplateRules.Block) -> String {
        switch b {
        case .placeholder(let token): return tr("tpl.fill_in", token)
        case .slot(let slot, let have, let need): return have > 0 && need > 1 ? tr("tpl.need_more", slot.label, have, need) : tr("tpl.need_slot", slot.label)
        }
    }

    /// The suggestion line for a local rule, in the app's language (the server's quote brings its own line).
    static func suggestionLine(rule: String, name: String) -> String {
        switch rule { case "A1": tr("tpl.sug_a1", name); case "A2": tr("tpl.sug_a2", name); case "A3": tr("tpl.sug_a3", name); default: tr("tpl.sug_t1", name) }
    }
}

// MARK: art

/// A placeholder drawing per template id (the server's real still replaces it). Decorative: the name is next to it. Drawn, so it works in light and dark and needs no image.
struct TemplateArt: View {
    let item: TplItem
    var body: some View {
        if !item.preview.placeholder, let s = item.preview.image, let url = URL(string: s) {
            AsyncImage(url: url) { phase in
                if let image = phase.image { image.resizable().scaledToFill() } else { drawn }
            }
            .accessibilityHidden(true)
        } else { drawn.accessibilityHidden(true) }
    }

    private var drawn: some View {
        Canvas { ctx, size in
            let w = size.width, h = size.height
            func bar(_ x: CGFloat, _ y: CGFloat, _ bw: CGFloat, _ bh: CGFloat, _ c: Color) { ctx.fill(Path(roundedRect: CGRect(x: x * w, y: y * h, width: bw * w, height: bh * h), cornerRadius: h * 0.03), with: .color(c)) }
            let ink = Theme.primary, soft = Theme.primaryContainer, text = Theme.textSecondary
            ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(Theme.surfaceRaised))
            switch item.id {
            case "lightboard":
                ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(.black))
                ctx.fill(Path(ellipseIn: CGRect(x: w * 0.26 - h * 0.14, y: h * 0.36 - h * 0.14, width: h * 0.28, height: h * 0.28)), with: .color(Color(white: 0.62)))
                bar(0.12, 0.55, 0.28, 0.45, Color(white: 0.62))
                var p = Path(); p.move(to: CGPoint(x: w * 0.52, y: h * 0.7)); p.addQuadCurve(to: CGPoint(x: w * 0.74, y: h * 0.55), control: CGPoint(x: w * 0.62, y: h * 0.15)); p.addQuadCurve(to: CGPoint(x: w * 0.92, y: h * 0.3), control: CGPoint(x: w * 0.82, y: h * 0.8))
                ctx.stroke(p, with: .color(Color(red: 1, green: 0.24, blue: 0.85).opacity(0.4)), style: StrokeStyle(lineWidth: h * 0.08, lineCap: .round))
                ctx.stroke(p, with: .color(Color(red: 0.22, green: 0.94, blue: 1)), style: StrokeStyle(lineWidth: h * 0.035, lineCap: .round))
            case "family_trip":
                let cols: [Color] = [soft, ink.opacity(0.35), soft, ink.opacity(0.2), soft, ink.opacity(0.45)]
                for i in 0..<6 { bar(0.08 + CGFloat(i % 3) * 0.30, 0.14 + CGFloat(i / 3) * 0.40, 0.26, 0.34, cols[i]) }
            case "slides":
                bar(0.2, 0.12, 0.6, 0.76, .white); bar(0.28, 0.22, 0.26, 0.1, ink)
                let grey = Color(white: 0.8)
                bar(0.28, 0.42, 0.44, 0.06, grey); bar(0.28, 0.54, 0.44, 0.06, grey); bar(0.28, 0.66, 0.3, 0.06, grey)
            case "explainer":
                ctx.fill(Path(CGRect(origin: .zero, size: size)), with: .color(Color(red: 0.98, green: 0.96, blue: 0.93)))
                var p = Path(); p.move(to: CGPoint(x: w * 0.12, y: h * 0.7)); p.addQuadCurve(to: CGPoint(x: w * 0.46, y: h * 0.55), control: CGPoint(x: w * 0.28, y: h * 0.15)); p.addQuadCurve(to: CGPoint(x: w * 0.78, y: h * 0.3), control: CGPoint(x: w * 0.6, y: h * 0.85))
                let pen = Color(white: 0.17)
                ctx.stroke(p, with: .color(pen), style: StrokeStyle(lineWidth: h * 0.03, lineCap: .round))
                ctx.stroke(Path(ellipseIn: CGRect(x: w * 0.82 - h * 0.13, y: h * 0.62 - h * 0.13, width: h * 0.26, height: h * 0.26)), with: .color(pen), lineWidth: h * 0.03)
            case "quick_tips":
                for i in 0..<3 { let f = CGFloat(i); bar(0.14, 0.12 + f * 0.28, 0.12, 0.2, ink); bar(0.32, 0.16 + f * 0.28, 0.52, 0.05, text); bar(0.32, 0.26 + f * 0.28, 0.34, 0.05, text.opacity(0.5)) }
            case "promo":
                bar(0.33, 0.08, 0.34, 0.84, soft); bar(0.39, 0.16, 0.22, 0.32, ink.opacity(0.5)); bar(0.39, 0.58, 0.22, 0.08, ink)
            default:
                ctx.fill(Path(ellipseIn: CGRect(x: w / 2 - h * 0.18, y: h / 2 - h * 0.18, width: h * 0.36, height: h * 0.36)), with: .color(ink.opacity(0.5)))
            }
        }
    }
}

// MARK: the entry, strip, tiles and lines

/// The quiet link under the prompt: opens the gallery. 44 pt tall, a real button for VoiceOver.
struct TemplateStartLink: View {
    let action: () -> Void
    var body: some View {
        Button(action: action) {
            HStack(spacing: Theme.Space.s) {
                Image(systemName: "sparkle").font(.role(.footnote, weight: .semibold)).accessibilityHidden(true)
                Text(tr("tpl.start")).font(.role(.subhead, weight: .semibold)).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
            }
            .foregroundStyle(Theme.primary).padding(.horizontal, Theme.Space.s).frame(minHeight: Theme.minTouch, alignment: .leading).contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityLabel(tr("tpl.start_desc")).accessibilityIdentifier("tplStart")
    }
}

/// "Started from Talking head on black [Experimental]  Remove template", then "Change this" with at most three rows (each opens the settings sheet at its section).
struct TemplateStrip: View {
    let item: TplItem
    let experimental: String
    let onChange: (String) -> Void
    let onRemove: () -> Void
    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous)
        VStack(alignment: .leading, spacing: Theme.Space.xs) {
            HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
                Image(systemName: "sparkle").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.primary).accessibilityHidden(true)
                WrapLayout(spacing: Theme.Space.s) {
                    Text(tr("tpl.started_from", item.name)).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                    if item.experimental { TemplateTag(text: experimental) }
                }
                .accessibilityElement(children: .ignore).accessibilityLabel(item.experimental ? tr("tpl.name_exp_a11y", tr("tpl.started_from", item.name), experimental) : tr("tpl.started_from", item.name))
            }
            Text(TemplateRules.soundText(item)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("tplSoundLine")      // R411: "Music: Off · Background: Black with neon drawings"
            WrapLayout(spacing: Theme.Space.s) {
                if !item.changeable.isEmpty { Text(tr("tpl.change_this")).font(.role(.footnote, weight: .medium)).foregroundStyle(Theme.textSecondary).frame(minHeight: Theme.minTouch) }
                ForEach(item.changeable, id: \.self) { f in
                    FixChip(title: TemplateWords.fieldLabel(f)) { onChange(f) }.accessibilityLabel(tr("tpl.change_row_a11y", TemplateWords.fieldLabel(f))).accessibilityIdentifier("tplChg-\(f)")
                }
                Button(tr("tpl.remove"), action: onRemove).buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("tplRemove")
            }
            .accessibilityElement(children: .contain).accessibilityIdentifier("tplChange")
        }
        .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: shape).overlay(shape.strokeBorder(Theme.outline, lineWidth: 1))
        .accessibilityElement(children: .contain).accessibilityIdentifier("tplStrip")
    }
}

/// The small "Experimental" tag (the app's own tag shape).
struct TemplateTag: View {
    let text: String
    var body: some View {
        Text(text).font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.primary).lineLimit(1).fixedSize()
            .padding(.horizontal, Theme.Space.s).padding(.vertical, 2).background(Theme.primaryContainer, in: Capsule()).accessibilityHidden(true)
    }
}

/// The dashed tiles for the required things not attached yet ("A video of you talking"): a tap opens the one attach control.
struct TemplateSlotTiles: View {
    let slots: [TplSlot]
    let onAdd: (TplSlot) -> Void
    var body: some View {
        VStack(spacing: Theme.Space.s) {
            ForEach(slots, id: \.id) { s in
                let shape = RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous)
                Button { onAdd(s) } label: {
                    HStack(spacing: Theme.Space.m) {
                        Image(systemName: s.kind == "deck" ? "doc.badge.plus" : "photo.badge.plus").font(.role(.body)).foregroundStyle(Theme.primary).accessibilityHidden(true)
                        Text(s.label).font(.role(.body)).foregroundStyle(Theme.text).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                        Spacer(minLength: 0)
                    }
                    .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, minHeight: 56, alignment: .leading)
                    .overlay(shape.strokeBorder(Theme.outline, style: StrokeStyle(lineWidth: 1.5, dash: [6, 5]))).contentShape(shape)
                }
                .buttonStyle(.plain).accessibilityLabel(tr("tpl.slot_add", s.label)).accessibilityIdentifier("tplSlot-\(s.id)")
            }
        }
        .accessibilityElement(children: .contain).accessibilityIdentifier("tplSlots")
    }
}

/// The one suggestion line: "Looks like a presentation. Use Slides to video?  Use  No thanks". A polite status that never takes focus and applies nothing until Use is tapped.
struct TemplateSuggestionLine: View {
    let line: String
    let onUse: () -> Void
    let onNo: () -> Void
    @Environment(\.dynamicTypeSize) private var typeSize
    var body: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous)
        let words = Text(line).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
        let actions = HStack(spacing: Theme.Space.xs) {
            Button(tr("tpl.sug_use"), action: onUse).buttonStyle(TextButtonStyle()).accessibilityIdentifier("tplSugUse")
            Button(tr("tpl.sug_no"), action: onNo).buttonStyle(TextButtonStyle(tint: Theme.textSecondary)).accessibilityIdentifier("tplSugNo")
        }
        Group {
            if typeSize.isAccessibilitySize { VStack(alignment: .leading, spacing: Theme.Space.xs) { words; actions } }
            else { HStack(spacing: Theme.Space.s) { words.frame(maxWidth: .infinity, alignment: .leading); actions } }
        }
        .padding(.horizontal, Theme.Space.l).padding(.vertical, Theme.Space.xs).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: shape).overlay(shape.strokeBorder(Theme.outline, lineWidth: 1))
        .accessibilityElement(children: .contain).accessibilityLabel(tr("tpl.sug_desc", line)).accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier("tplSuggest")
    }
}

/// One quiet line: a server note such as `template_hard_kept`, what is missing (a block) or a refusal.
struct TemplateNoteLine: View {
    let text: String
    let id: String
    var body: some View {
        Text(text).font(.role(.footnote)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
            .accessibilityAddTraits(.updatesFrequently).accessibilityIdentifier(id)
    }
}

/// Everything the Create dock shows about templates except the gallery: the strip, the dashed slot tiles, what is missing, the server's note, a refusal and the one suggestion (600 ms after typing stops).
/// `offeredLink`: the quiet "Start from a template" link may be drawn (not while the screen is locked or a deck is being read).
struct TemplateDock: View {
    /// The dock level (1 everything ... 4 the least): the strip, what is missing and a refusal stay at every level; the dashed tiles go at 4.
    let level: Int
    @Bindable var create: CreateModel
    let offeredLink: Bool
    let uploading: Bool
    let onAdd: (TplSlot) -> Void
    let onChange: (String) -> Void
    @State private var typed = ""

    var body: some View {
        if let caps = create.templatesCaps {
            let item = create.templateItem
            let sug = item == nil ? create.templateSuggestion(typed: typed, changedCount: create.v2ChangedCount, uploading: uploading, line: { TemplateWords.suggestionLine(rule: $0, name: $1) }) : nil
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                if let item {
                    TemplateStrip(item: item, experimental: ExperimentalRules.label(create.caps.experimentalLooks), onChange: onChange, onRemove: { Haptics.play(.selection); create.removeTemplate() })
                    if level <= 3 { TemplateSlotTiles(slots: create.templateEmptySlots, onAdd: onAdd) }
                    if let b = create.templateBlock { TemplateNoteLine(text: TemplateWords.blockLine(b), id: "tplBlock") }
                    if let note = create.quoteView.result?.template?.line ?? create.templateNote { TemplateNoteLine(text: note, id: "tplNote") }
                }
                if let e = create.templateError { TemplateNoteLine(text: e, id: "tplError") }
                if let sug, let s = caps.find(sug.id) {
                    TemplateSuggestionLine(line: sug.line, onUse: { Haptics.play(.selection); create.chooseTemplate(s) }, onNo: { Haptics.play(.selection); create.dismissTemplateSuggestion(sug.id) })
                }
                if item == nil, offeredLink, sug == nil { TemplateStartLink { create.showTemplates = true } }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .task(id: create.form.text) { try? await Task.sleep(for: .milliseconds(600)); if !Task.isCancelled { typed = create.form.text } }
        }
    }
}

// MARK: the gallery

/// The gallery: a grid of cards (real buttons whose name is the template and its promise), then the detail of the one tapped (what you need, what it sets, an example, Use this template).
struct TemplateGallerySheet: View {
    @Bindable var create: CreateModel
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var openID: String?

    private var items: [TplItem] { create.templatesCaps?.items ?? [] }
    private var experimental: String { ExperimentalRules.label(create.caps.experimentalLooks) }

    var body: some View {
        let open = items.first { $0.id == openID }
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.m) {
                SheetHeader(title: open?.name ?? tr("tpl.gallery_title"), closeLabel: tr("tpl.cancel"), closeID: "tplDone") { dismiss() }
                if let open { detail(open) } else { grid }
            }
            .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.xxl).frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollBounceBehavior(.basedOnSize)
        .presentationDetents([.fraction(0.88), .large]).presentationDragIndicator(.visible).presentationBackground(Theme.surface)
        .accessibilityIdentifier("tplSheet")
    }

    private var grid: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            Text(tr("tpl.gallery_intro")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            let columns = typeSize.isAccessibilitySize ? [GridItem(.flexible())] : [GridItem(.flexible(), spacing: Theme.Space.m), GridItem(.flexible(), spacing: Theme.Space.m)]
            LazyVGrid(columns: columns, spacing: Theme.Space.m) {
                ForEach(items) { i in card(i) }
            }
            .accessibilityLabel(tr("tpl.list_a11y")).accessibilityIdentifier("tplGrid")
        }
    }

    private func card(_ item: TplItem) -> some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous)
        return Button { Haptics.play(.selection); openID = item.id } label: {
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                TemplateArt(item: item).aspectRatio(1.6, contentMode: .fit).frame(maxWidth: .infinity).clipShape(RoundedRectangle(cornerRadius: Theme.Radii.thumb, style: .continuous))
                VStack(alignment: .leading, spacing: 2) {
                    WrapLayout(spacing: Theme.Space.s) {
                        Text(item.name).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                        if item.experimental { TemplateTag(text: experimental) }
                    }
                    Text(item.promise).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, Theme.Space.xs)
                Spacer(minLength: 0)
            }
            .padding(Theme.Space.s).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            .background(Theme.surfaceRaised, in: shape).contentShape(shape)
        }
        .buttonStyle(.plain)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel([tr("tpl.card_a11y", item.name, item.promise), item.experimental ? experimental : nil].compactMap { $0 }.joined(separator: ", "))
        .accessibilityAddTraits(.isButton).accessibilityIdentifier("tplCard-\(item.id)")
    }

    private func detail(_ item: TplItem) -> some View {
        let rows = TemplateRules.rows(item)
        return VStack(alignment: .leading, spacing: Theme.Space.m) {
            Button(tr("tpl.back")) { Haptics.play(.selection); openID = nil }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("tplBack")
            ZStack(alignment: .topLeading) {
                TemplateArt(item: item).aspectRatio(1.9, contentMode: .fit).frame(maxWidth: .infinity).clipShape(RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
                Text(tr(item.preview.placeholder ? "tpl.preview_soon" : "tpl.preview_badge")).font(.role(.caption, weight: .semibold)).foregroundStyle(Theme.text)
                    .padding(.horizontal, Theme.Space.s).padding(.vertical, 2).background(Theme.surface, in: Capsule()).padding(Theme.Space.s).accessibilityHidden(true)
            }
            .accessibilityElement(children: .ignore).accessibilityLabel(tr("tpl.preview_a11y", item.name))
            HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
                Text(item.promise).font(.role(.headline, weight: .regular)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                if item.experimental { TemplateTag(text: experimental) }
            }
            PrimaryButton(title: tr("tpl.use"), identifier: "tplUse") { create.chooseTemplate(item); Haptics.play(.selection); dismiss() }
            SectionLabel(tr("tpl.you_need"))
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                ForEach(item.slots.filter { $0.kind != "number" }, id: \.id) { s in
                    Text("• " + (s.required ? s.label : tr("tpl.slot_optional", s.label))).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                }
            }
            .accessibilityIdentifier("tplNeeds")
            if !rows.isEmpty {
                SectionLabel(tr("tpl.it_sets"))
                VStack(spacing: Theme.Space.xs) {
                    ForEach(rows, id: \.field) { r in
                        let label = TemplateWords.fieldLabel(r.field), value = TemplateWords.valueText(r) { create.caps.aspectName($0) }
                        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
                            Text(label).font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(maxWidth: .infinity, alignment: .leading)
                            Text(value).font(.role(.body)).foregroundStyle(Theme.text).multilineTextAlignment(.trailing).frame(maxWidth: .infinity, alignment: .trailing)
                        }
                        .frame(minHeight: 32).accessibilityElement(children: .ignore).accessibilityLabel(tr("tpl.row_a11y", label, value))
                    }
                }
                .accessibilityIdentifier("tplSets")
            }
            Text(tr("tpl.change_note")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            if !item.scaffold.trimmingCharacters(in: .whitespaces).isEmpty {
                SectionLabel(tr("tpl.example"))
                Text("“\(item.scaffold)”").font(.role(.body)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("tplExample")
            }
            Button(tr("tpl.cancel")) { dismiss() }.buttonStyle(TonalButtonStyle()).accessibilityIdentifier("tplCancel")
        }
    }
}

// MARK: the settings sheet

/// The top of the Video settings sheet while a template is chosen: "Started from X" and "Reset to the template".
struct TemplateSheetTop: View {
    let item: TplItem
    let onReset: () -> Void
    var body: some View {
        HStack(alignment: .center, spacing: Theme.Space.s) {
            Text(tr("tpl.started_from", item.name)).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading).accessibilityAddTraits(.isHeader)
            Button(tr("tpl.reset"), action: onReset).buttonStyle(TextButtonStyle()).accessibilityIdentifier("tplReset")
        }
        .accessibilityElement(children: .contain).accessibilityIdentifier("tplTop")
    }
}

/// A switch row with the small Experimental tag beside its title (Polish my voice, Soften skin), at least 56 pt, the whole row is the target. `nested`: the sub-switch under Polish (indented).
/// VoiceOver reads the title, "Experimental", the one line and On or Off.
struct ExperimentalSwitchRow: View {
    let title: String
    let hint: String
    @Binding var isOn: Bool
    var experimental: String?
    var nested = false
    var symbol: String?
    var identifier = ""
    var body: some View {
        Toggle(isOn: $isOn) {
            HStack(alignment: .top, spacing: Theme.Space.m) {
                if let symbol { Image(systemName: symbol).font(.role(.body)).foregroundStyle(Theme.textSecondary).frame(width: 24).accessibilityHidden(true) }
                VStack(alignment: .leading, spacing: 2) {
                    WrapLayout(spacing: Theme.Space.s) {
                        Text(title).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                        if let experimental { TemplateTag(text: experimental) }
                    }
                    Text(hint).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                }
            }
        }
        .tint(Theme.primary).frame(minHeight: 56).padding(.leading, nested ? Theme.Space.xl : 0)
        .accessibilityLabel([title, experimental, hint].compactMap { $0 }.joined(separator: ", ")).accessibilityIdentifier(identifier)
    }
}
