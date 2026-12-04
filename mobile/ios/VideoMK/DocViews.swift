import SwiftUI
import UniformTypeIdentifiers
import VideoMKCore

/// R407 / R408: the attached text of a video as ONE quiet card: what it is, how it will be used (a switch between "Use as script" and "Use as notes"), preview, edit (a pasted text), remove.
/// Nothing here blocks Create and nothing asks a question: the defaults just work (the text is the story, the photos are the pictures). The journey is `create.docs` (the presentation flow with text types).
struct DocCard: View {
    let create: CreateModel
    let onChooseOther: () -> Void
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var open: Panel = .none
    @State private var draft = ""
    enum Panel { case none, preview, edit }

    private var journey: DeckJourney { create.docs }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            switch journey.state {
            case .idle: EmptyView()
            case .uploading(let f): uploading(f)
            case .processing: processing
            case .ready(let r): ready(r)
            case .failed(let p): failed(p)
            }
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radii.videoCard, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radii.videoCard, style: .continuous).stroke(isProblem ? Theme.warning.opacity(0.7) : Theme.outline, lineWidth: 1))
        .accessibilityElement(children: .contain).accessibilityIdentifier("docCard")
        .onChange(of: create.pastedText) { _, new in draft = new ?? ""; open = .none }
    }

    private var isProblem: Bool { if case .failed = journey.state { true } else { false } }

    private var title: String {
        if create.pastedText != nil { return tr("deck.doc.pasted", (create.pastedText ?? "").count.formatted()) }
        return journey.fileName ?? ""
    }

    private func header(_ symbol: String, tint: Color = Theme.primary, container: Color = Theme.primaryContainer, subtitle: String? = nil) -> some View {
        HStack(spacing: 12) {
            Image(systemName: symbol).font(.role(.headline, weight: .regular)).foregroundStyle(tint).dynamicTypeSize(...DynamicTypeSize.xxxLarge).frame(width: 40, height: 40)
                .background(container, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(.role(.body, weight: .bold)).foregroundStyle(Theme.text).lineLimit(typeSize.isAccessibilitySize ? 4 : 2).truncationMode(.middle).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("docName")
                if let subtitle { Text(subtitle).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }
            }
            Spacer(minLength: 0)
        }
    }

    // reading

    private func uploading(_ fraction: Double) -> some View {
        let pct = Int((fraction * 100).rounded())
        return VStack(alignment: .leading, spacing: 10) {
            header("doc.text")
            ProgressView(value: fraction).tint(Theme.primary).accessibilityHidden(true)
            Text(tr("deck.uploading")).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityLabel(tr("deck.uploading_a11y", pct)).accessibilityIdentifier("docUploading")
            quietButton(tr("common.cancel"), id: "docCancel") { create.removeDoc() }
        }
    }

    private var processing: some View {
        VStack(alignment: .leading, spacing: 10) {
            header("doc.text")
            HStack(alignment: .center, spacing: 10) {
                ProgressView()
                Text(tr("deck.doc.reading")).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("docProcessing")
            }
            quietButton(tr("common.cancel"), id: "docCancel") { create.removeDoc() }
        }
    }

    // ready

    private func ready(_ r: DeckReady) -> some View {
        let info = r.doc
        let pages = info?.pages ?? 1, words = info?.words ?? 0, credits = info?.credits ?? 0
        let shown: DocMode = create.docMode == .auto ? (create.docResolvedMode == "verbatim" ? .verbatim : .brief) : create.docMode
        let body = create.pastedText ?? create.docPreview
        return VStack(alignment: .leading, spacing: 10) {
            header("checkmark.circle.fill", tint: Theme.success, container: Theme.successContainer, subtitle: tr("deck.doc.facts", words.formatted(), pages.formatted()))
            VStack(alignment: .leading, spacing: 6) {
                Text(tr("deck.doc.mode_label")).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
                HStack(spacing: 8) {
                    modeButton(tr("deck.doc.script"), mode: .verbatim, shown: shown, id: "docModeScript")
                    modeButton(tr("deck.doc.notes"), mode: .brief, shown: shown, id: "docModeNotes")
                }
                .accessibilityElement(children: .contain).accessibilityLabel(tr("deck.doc.mode_label"))
            }
            Text(tr(shown == .verbatim ? "deck.doc.script_hint" : "deck.doc.notes_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("docHint")
            Text(credits > 0 ? tr("deck.doc.cost", pages.formatted(), credits.formatted()) : tr("deck.doc.included", pages.formatted())).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("docCost")
            if open == .preview, let body, !body.isEmpty {
                Text(DocRules.preview(body, 600)).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).padding(10).frame(maxWidth: .infinity, alignment: .leading)
                    .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).accessibilityIdentifier("docPreview")
            }
            if open == .edit, create.pastedText != nil {
                TextEditor(text: $draft).font(.role(.body)).frame(minHeight: 160).scrollContentBackground(.hidden).padding(8)
                    .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).accessibilityLabel(tr("deck.doc.edit_label")).accessibilityIdentifier("docEditor")
                Button(tr("deck.doc.save")) { open = .none; create.saveDocText(draft) }.buttonStyle(TonalButtonStyle()).disabled(draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty).accessibilityIdentifier("docSave")
            }
            ViewThatFits(in: .horizontal) { actions(r, body: body); VStack(alignment: .leading, spacing: 0) { actions(r, body: body) } }
        }
        .onAppear { if draft.isEmpty { draft = create.pastedText ?? "" } }
    }

    @ViewBuilder private func actions(_ r: DeckReady, body: String?) -> some View {
        HStack(spacing: 4) {
            if let body, !body.isEmpty, open != .edit { quietButton(open == .preview ? tr("deck.doc.hide") : tr("deck.doc.preview"), id: "docPreviewButton") { open = open == .preview ? .none : .preview } }
            if create.pastedText != nil, open != .edit { quietButton(tr("deck.doc.edit"), id: "docEdit") { draft = create.pastedText ?? ""; open = .edit } }
            if r.slides > 0, r.doc?.canDeck == true, create.attachedCount == 0, !create.deck.isActive { quietButton(tr("deck.doc.as_slides"), id: "docAsSlides") { create.docToSlides() } }
            Spacer(minLength: 0)
            quietButton(tr("deck.doc.remove"), id: "docRemove", role: .destructive) { create.removeDoc() }
        }
    }

    private func modeButton(_ text: String, mode: DocMode, shown: DocMode, id: String) -> some View {
        let on = shown == mode
        return Button { Haptics.play(.selection); create.docMode = mode } label: {
            Text(text).font(.role(.subhead, weight: .semibold)).foregroundStyle(on ? Theme.onPrimary : Theme.primary).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
                .padding(.horizontal, 12).frame(maxWidth: .infinity, minHeight: Theme.minTouch)
                .background(on ? Theme.primary : Theme.primaryContainer, in: Capsule())
        }
        .buttonStyle(.plain).accessibilityAddTraits(on ? .isSelected : []).accessibilityIdentifier(id)
    }

    // problem

    private func failed(_ p: DeckProblem) -> some View {
        let action = p.action(hasLocalFile: journey.hasLocalFile)
        return VStack(alignment: .leading, spacing: 10) {
            header("exclamationmark.triangle", tint: Theme.warning, container: Theme.warningContainer)
            Text(DocRules.problemMessage(p)).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("docErrorMessage")
            Text(tr("create.nothing_charged")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            if action == .retry || action == .checkAgain {
                Button(action == .retry ? tr("common.try_again") : tr("deck.action.check_again")) { Haptics.play(.selection); journey.perform(action) }.buttonStyle(TonalButtonStyle()).accessibilityIdentifier("docAction")
            }
            HStack(spacing: 4) {
                quietButton(tr("deck.choose_another"), id: "docChoose", action: onChooseOther)
                Spacer(minLength: 0)
                quietButton(tr("deck.doc.remove"), id: "docRemove", role: .destructive) { create.removeDoc() }
            }
        }
    }

    private func quietButton(_ title: String, id: String, role: ButtonRole? = nil, action: @escaping () -> Void) -> some View {
        Button(role: role, action: action) {
            Text(title).font(.role(.subhead, weight: .semibold)).foregroundStyle(role == .destructive ? Theme.danger : Theme.primary).multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
                .frame(minHeight: Theme.minTouch, alignment: .leading).contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityIdentifier(id)
    }
}

/// The file types the Files picker offers for documents: the formats the server lists (docx, txt, md, rtf, pdf).
func documentContentTypes(_ caps: DocumentCaps?) -> [UTType] {
    guard let caps else { return [] }
    var out: [UTType] = []
    for f in caps.formats {
        let t: UTType?
        switch f {
        case "docx": t = UTType("org.openxmlformats.wordprocessingml.document") ?? UTType(filenameExtension: "docx")
        case "txt": t = .plainText
        case "md": t = UTType("net.daringfireball.markdown") ?? UTType(filenameExtension: "md")
        case "rtf": t = .rtf
        case "pdf": t = .pdf
        default: t = UTType(filenameExtension: f)
        }
        if let t, !out.contains(t) { out.append(t) }
    }
    return out
}

/// R475 (docs/WEB_ADDRESS_INPUT.md section 10): a link pasted on its own is this ONE quiet card. Reading (the site, a spinner), then "Use this page" with the page title, the site and the word
/// count (and what the long page costs), or one plain reason with "Nothing was charged". One remove button. No question, no script/notes switch for a page: it is always retold.
struct LinkCard: View {
    let create: CreateModel
    var onRemoved: () -> Void = {}
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            switch create.link {
            case .idle: EmptyView()
            case .reading(_, let site): reading(site)
            case .ready(let r): ready(r)
            case .failed(_, let site, let code): failed(site: site, code: code)
            }
        }
        .padding(14).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radii.videoCard, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radii.videoCard, style: .continuous).stroke(isProblem ? Theme.warning.opacity(0.7) : Theme.outline, lineWidth: 1))
        .accessibilityElement(children: .contain).accessibilityIdentifier("linkCard")
    }

    private var isProblem: Bool { if case .failed = create.link { true } else { false } }

    private func row(symbol: String, tint: Color, container: Color, kicker: String, title: String, subtitle: String?) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: symbol).font(.role(.headline, weight: .regular)).foregroundStyle(tint).dynamicTypeSize(...DynamicTypeSize.xxxLarge).frame(width: 40, height: 40)
                .background(container, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous)).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(kicker).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary)
                Text(title).font(.role(.body, weight: .bold)).foregroundStyle(Theme.text).lineLimit(typeSize.isAccessibilitySize ? 5 : 2).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("linkTitle")
                if let subtitle { Text(subtitle).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("linkFacts") }
            }
            Spacer(minLength: 0)
            removeButton
        }
    }

    private var removeButton: some View {
        Button { Haptics.play(.selection); create.removeLink(); onRemoved() } label: {
            Image(systemName: "xmark").font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.textSecondary).frame(width: Theme.minTouch, height: Theme.minTouch).contentShape(Rectangle())
        }
        .buttonStyle(.plain).accessibilityLabel(tr("deck.link.remove")).accessibilityIdentifier("linkRemove")
    }

    private func reading(_ site: String) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            row(symbol: "globe", tint: Theme.primary, container: Theme.primaryContainer, kicker: tr("deck.link.label"), title: tr("deck.link.reading"), subtitle: site.isEmpty ? nil : site)
            ProgressView().progressViewStyle(.linear).tint(Theme.primary).accessibilityHidden(true)
        }
        .accessibilityElement(children: .combine).accessibilityLabel(tr("deck.link.a11y_reading", site)).accessibilityIdentifier("linkReading")
    }

    private func ready(_ r: LinkReady) -> some View {
        let facts = tr("deck.link.facts", r.source.site, tr("deck.link.words", r.words))
        return VStack(alignment: .leading, spacing: 8) {
            row(symbol: "checkmark.circle.fill", tint: Theme.success, container: Theme.successContainer, kicker: tr("deck.link.use"), title: r.source.title.isEmpty ? r.source.site : r.source.title, subtitle: facts)
            if r.credits > 0 {
                Text(tr("deck.link.cost", tr("deck.link.pages", r.pages), tr("credits.count", r.credits))).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    .accessibilityIdentifier("linkCost")
            }
            Text(tr("deck.link.hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private func failed(site: String, code: String) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            row(symbol: "exclamationmark.triangle", tint: Theme.warning, container: Theme.warningContainer, kicker: tr("deck.link.label"), title: site.isEmpty ? tr("deck.link.label") : site, subtitle: nil)
            Text(tr(WebLink.problemKey(code))).font(.role(.subhead)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("linkProblem")
            Text(tr("create.nothing_charged")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            if WebLink.canRetry(code) {
                Button(tr("common.try_again")) { Haptics.play(.selection); create.retryLink() }.buttonStyle(TonalButtonStyle(fullWidth: false)).accessibilityIdentifier("linkRetry")
            }
        }
        .accessibilityIdentifier("linkFailed")
    }
}
