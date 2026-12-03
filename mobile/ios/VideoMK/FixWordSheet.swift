import SwiftUI
import UIKit
import VideoMKCore

/// R406: "A word or name is wrong" on a finished video (docs/FIX_A_WORD_R406.md). One short sheet: two fields (Wrong, Right), the note about capitals, the "Remember this spelling" switch (OFF), then a preview
/// of how many places change and what it costs before the person confirms. After Fix it: "Done" with Undo. The saved spellings are listed and can be deleted. The server decides; nothing is charged by a preview.
struct FixWordSheet: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var model: FixWordModel
    @FocusState private var focus: Field?
    enum Field { case wrong, right }

    init(model: FixWordModel) { _model = State(initialValue: model) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                SheetHeader(title: tr("fix.title"), closeLabel: model.step == .edit ? tr("fix.cancel") : tr("common.close"), closeID: "fixClose") { dismiss() }
                switch model.step {
                case .edit: edit
                case .preview: preview
                case .done, .undone: done
                }
                if let key = model.errorKey { notice(tr(key), id: "fixError") }
            }
            .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.l)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollDismissesKeyboard(.interactively)
        .safeAreaInset(edge: .bottom, spacing: 0) { bottomBar }
        .task { await model.loadSpellings() }
        .onChange(of: model.errorKey) { _, k in if let k { AccessibilityNotification.Announcement(tr(k)).post() } }
        .onChange(of: model.step) { _, s in
            if s == .done { AccessibilityNotification.Announcement(tr("fix.started")).post() }
            if s == .undone { AccessibilityNotification.Announcement(tr("fix.undone")).post() }
        }
        .presentationBackground(Theme.surface).presentationDragIndicator(.visible)
    }

    // MARK: edit

    @ViewBuilder private var edit: some View {
        Text(tr("fix.intro")).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
        field(tr("fix.wrong_label"), prompt: tr("fix.wrong_ph"), text: $model.wrong, which: .wrong, id: "fixWrong", error: model.fieldError(model.wrong))
        field(tr("fix.right_label"), prompt: tr("fix.right_ph"), text: $model.right, which: .right, id: "fixRight", error: model.fieldError(model.right) ?? model.sameError)
        Text(tr("fix.case_note")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("fixCaseNote")
        Toggle(isOn: $model.remember) {
            VStack(alignment: .leading, spacing: 4) {
                Text(tr("fix.remember")).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                Text(tr("fix.remember_note")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            }
        }
        .tint(Theme.primary).accessibilityIdentifier("fixRemember")
        if !model.mine.isEmpty { saved }
    }

    private func field(_ title: String, prompt: String, text: Binding<String>, which: Field, id: String, error: String?) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
            TextField("", text: text, prompt: Text(prompt).foregroundStyle(Theme.textTertiary))
                .font(.role(.body)).foregroundStyle(Theme.text)
                .textInputAutocapitalization(.never).autocorrectionDisabled(true).textContentType(.name)      // a name: no autocorrect, no capitals added for the person, no spell check
                .keyboardType(.default).submitLabel(which == .wrong ? .next : .done)
                .focused($focus, equals: which)
                .onSubmit { if which == .wrong { focus = .right } else { focus = nil } }
                .padding(.horizontal, 14).frame(minHeight: Theme.minTouch)
                .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
                .overlay(RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous).stroke(error == nil ? .clear : Theme.warning, lineWidth: 1))
                .accessibilityLabel(title).accessibilityIdentifier(id)
                .onChange(of: text.wrappedValue) { _, v in if v.count > FixWordRules.maxTerm + 5 { text.wrappedValue = String(v.prefix(FixWordRules.maxTerm + 5)) } }
            if let error { Text(tr(error)).font(.role(.footnote)).foregroundStyle(Theme.warning).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("\(id)Error") }
        }
    }

    private var saved: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(tr("fix.spellings_title")).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityAddTraits(.isHeader)
            ForEach(model.mine, id: \SavedSpelling.wrong) { (m: SavedSpelling) in
                HStack(spacing: 8) {
                    Text("\(m.wrong) → \(m.right)").font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                    Spacer(minLength: 8)
                    Button { Task { await model.removeSpelling(m.wrong) } } label: {
                        Image(systemName: "xmark.circle.fill").font(.role(.headline, weight: .regular)).foregroundStyle(Theme.textSecondary).frame(minWidth: Theme.minTouch, minHeight: Theme.minTouch)
                    }
                    .buttonStyle(.plain).accessibilityLabel(tr("fix.spellings_delete", m.wrong)).accessibilityIdentifier("fixDelete")
                }
            }
            if model.mine.count > 1 {
                Button(tr("fix.spellings_clear")) { Task { await model.clearSpellings() } }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("fixClear")
            }
        }
        .accessibilityElement(children: .contain)
    }

    // MARK: preview

    @ViewBuilder private var preview: some View {
        if let p = model.preview {
            Text("\(p.wrong) → \(p.right)").font(.role(.headline, weight: .bold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("fixPair")
            Text(FixWordRules.placesLine(total: p.total, places: p.places)).font(.role(.body, weight: .semibold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("fixPlaces")
            if p.audioKept { muted(tr("fix.sound_kept")) }
            if !p.audioKept && p.revoiceLines > 0 { muted(tr("fix.voice_lines", p.revoiceLines)) }
            if !p.audioKept && p.revoiceLines == 0 { muted(tr("fix.voice_kept")) }
            if p.warnings.contains("dub_not_changed") { muted(tr("fix.dub_note")) }
            Text(p.free ? (p.freeLeft > 0 ? tr("fix.free_left", p.freeLeft) : tr("fix.free_last")) : tr("fix.price", p.credits)).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("fixPrice")
            if model.remember { muted(tr("fix.remember")) }
        }
    }

    private func muted(_ t: String) -> some View { Text(t).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }

    // MARK: done

    @ViewBuilder private var done: some View {
        Text(model.step == .done ? tr("fix.started") : tr("fix.undone")).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("fixDone")
        if model.step == .done && model.saved { muted(tr("fix.saved")) }
    }

    private func notice(_ text: String, id: String) -> some View {
        Label { Text(text).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "exclamationmark.circle") }
            .font(.role(.subhead)).foregroundStyle(Theme.text)
            .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
            .accessibilityIdentifier(id)
    }

    // MARK: the bottom bar

    private func primary(_ title: String, enabled: Bool, id: String, action: @escaping () -> Void) -> some View {
        PrimaryButton(title: title, identifier: id, action: action).disabled(!enabled)
    }

    private var bottomBar: some View {
        VStack(spacing: Theme.Space.s) {
            switch model.step {
            case .edit:
                primary(model.busy ? tr("fix.working") : tr("fix.preview"), enabled: model.canPreview && !model.busy, id: "fixPreview") { focus = nil; Task { await model.look() } }
            case .preview:
                if let p = model.preview {
                    primary(p.free ? tr("fix.confirm") : tr("fix.confirm_paid", p.credits), enabled: !model.busy, id: "fixConfirm") { Task { await model.go() } }
                    Button(tr("fix.back")) { model.backToEdit() }.buttonStyle(TextButtonStyle()).disabled(model.busy).accessibilityIdentifier("fixBack")
                }
            case .done:
                primary(tr("common.done"), enabled: true, id: "fixFinish") { dismiss() }
                Button(tr("fix.undo")) { Task { await model.undo() } }.buttonStyle(TextButtonStyle()).disabled(model.busy).accessibilityIdentifier("fixUndo")
            case .undone:
                primary(tr("common.done"), enabled: true, id: "fixFinish") { dismiss() }
            }
        }
        .padding(.horizontal, Theme.gutter).padding(.vertical, Theme.Space.s)
        .background(Theme.surface)
    }
}

extension FixWordModel: Identifiable { public nonisolated var id: ObjectIdentifier { ObjectIdentifier(self) } }
