import SwiftUI
import UIKit
import VideoMKCore

/// The share sheet (R349, docs/SHARE_LINK_R349.md): three choices, "Share link" first and recommended, "Share video file", "Download" (the owner's own; saves to Photos).
/// The link panel shows the warning in plain words BEFORE a link is made and in every state, and shows whether the link is on or off every time the sheet opens
/// (the model reads the server on appear). Turning the link off asks once, with a way back that is just as easy. Logic: ShareLinkModel (VideoMKCore).
struct ShareSheet: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @State private var model: ShareLinkModel
    @State private var choice: ShareChoice
    @State private var copied = false
    @State private var line = ""
    let title: String
    let playbackURL: URL?
    let owner: Bool
    let linkAvailable: Bool
    let saveState: VideoDetailView.SaveState
    let onSave: () -> Void
    let onFileShared: () -> Void

    init(model: ShareLinkModel, title: String, playbackURL: URL?, owner: Bool, linkAvailable: Bool, saveState: VideoDetailView.SaveState, onSave: @escaping () -> Void, onFileShared: @escaping () -> Void) {
        _model = State(initialValue: model)
        _choice = State(initialValue: ShareLinkChoices.available(linkAvailable: linkAvailable, owner: owner)[0])
        self.title = title; self.playbackURL = playbackURL; self.owner = owner; self.linkAvailable = linkAvailable; self.saveState = saveState; self.onSave = onSave; self.onFileShared = onFileShared
    }

    private var choices: [ShareChoice] { ShareLinkChoices.available(linkAvailable: linkAvailable, owner: owner) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                SheetHeader(title: tr("share.title"), closeLabel: tr("common.close"), closeID: "shareClose") { dismiss() }
                if choices.count > 1 { chooser }
                switch choice {
                case .link: if linkAvailable { linkPanel }
                case .file: filePanel
                case .download: downloadPanel
                }
                Text(line).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    .accessibilityHidden(line.isEmpty).accessibilityIdentifier("shareLine")
            }
            .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.l)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task { if linkAvailable { await model.load() } }           // the link's state is read EVERY time the sheet opens
        .onChange(of: model.stage) { _, stage in
            switch stage {
            case .failed(let f, _): AccessibilityNotification.Announcement(message(f)).post()
            case .off(wasOn: true): line = tr("share.off_done"); AccessibilityNotification.Announcement(tr("share.off_done")).post()
            case .on: line = ""
            default: break
            }
        }
        .presentationBackground(Theme.surface).presentationDragIndicator(.visible)
    }

    // MARK: choices

    private var chooser: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            ForEach(choices, id: \.self) { c in
                Button { choice = c; line = ""; Haptics.play(.selection) } label: { row(c) }
                    .buttonStyle(.plain)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel([name(c), c == .link ? tr("share.recommended") : nil, hint(c)].compactMap { $0 }.joined(separator: ". "))
                    .accessibilityAddTraits(choice == c ? [.isButton, .isSelected] : .isButton)
                    .accessibilityIdentifier("shareChoice_\(c.rawValue)")
            }
        }
        .accessibilityElement(children: .contain)
    }

    private func row(_ c: ShareChoice) -> some View {
        let on = choice == c
        return HStack(alignment: on ? .top : .center, spacing: Theme.Space.m) {
            Image(systemName: on ? "largecircle.fill.circle" : "circle").font(.role(.headline)).foregroundStyle(on ? Theme.primary : Theme.textSecondary).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: Theme.Space.s) {
                    Text(name(c)).font(.role(.body, weight: .bold)).foregroundStyle(Theme.text)
                    if c == .link { Text(tr("share.recommended")).font(.role(.footnote, weight: .bold)).foregroundStyle(Theme.success).padding(.horizontal, Theme.Space.s).padding(.vertical, 2).background(Theme.successContainer, in: Capsule()) }
                }
                if on { Text(hint(c)).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true) }   // only the chosen one explains itself: three paragraphs push the link off the screen
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, Theme.Space.m).padding(.vertical, Theme.Space.s).frame(maxWidth: .infinity, minHeight: Theme.minTouch, alignment: .leading)
        .background(on ? Theme.primaryContainer : Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous).strokeBorder(on ? Theme.primary : .clear, lineWidth: 1.5))
        .contentShape(Rectangle())
    }

    // literal keys (the catalog check reads them; a built key could not be found)
    private func name(_ c: ShareChoice) -> String { switch c { case .link: tr("share.opt_link"); case .file: tr("share.opt_file"); case .download: tr("share.opt_download") } }
    private func hint(_ c: ShareChoice) -> String { switch c { case .link: tr("share.opt_link_hint"); case .file: tr("share.opt_file_hint"); case .download: tr("share.opt_download_hint") } }

    // MARK: link

    private var shownStage: ShareLinkModel.Stage { if case .failed(_, let back) = model.stage { return back }; return model.stage }

    @ViewBuilder private var linkPanel: some View {
        notice
        switch shownStage {
        case .loading: HStack(spacing: Theme.Space.s) { ProgressView(); Text(tr("share.checking")).font(.role(.body)).foregroundStyle(Theme.textSecondary) }.accessibilityElement(children: .combine)
        case .off(let wasOn): statusRow(on: false); createButton(creating: false, wasOn: wasOn)
        case .creating: statusRow(on: false); createButton(creating: true, wasOn: false)
        case .on(let u): statusRow(on: true); linkActions(u, busy: false)
        case .turningOff(let u): statusRow(on: true); linkActions(u, busy: true)
        case .confirmOff: statusRow(on: true); confirm
        case .failed: EmptyView()
        }
        if case .failed(let f, _) = model.stage {
            VStack(alignment: .leading, spacing: Theme.Space.s) {
                Label { Text(message(f)).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "exclamationmark.circle") }.font(.role(.subhead)).foregroundStyle(Theme.text)
                if f != .notReady { Button(tr("share.retry")) { Task { await model.retry() } }.buttonStyle(TonalButtonStyle(fullWidth: false)).accessibilityIdentifier("shareRetry") }
            }
            .padding(Theme.Space.m).frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous)).accessibilityElement(children: .contain).accessibilityIdentifier("shareError")
        }
    }

    private func message(_ f: ShareLinkModel.Failure) -> String {
        switch f { case .load: tr("share.err_load"); case .create: tr("share.err_create"); case .turnOff: tr("share.err_turnoff"); case .notReady: tr("share.err_notready") }
    }

    private var notice: some View {
        HStack(alignment: .top, spacing: Theme.Space.m) {
            Image(systemName: "info.circle").font(.role(.headline)).foregroundStyle(Theme.warning).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 4) {
                Text(tr("share.notice_title")).font(.role(.subhead, weight: .bold)).foregroundStyle(Theme.text)
                Text(tr("share.notice")).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(Theme.Space.m).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .accessibilityElement(children: .combine).accessibilityIdentifier("shareNotice")
    }

    private func statusRow(on: Bool) -> some View {
        HStack(spacing: Theme.Space.s) {
            Circle().fill(on ? Theme.success : Theme.textSecondary).frame(width: 10, height: 10).accessibilityHidden(true)
            Text(on ? tr("share.status_on") : tr("share.status_off")).font(.role(.body, weight: .bold)).foregroundStyle(on ? Theme.success : Theme.textSecondary)
        }
        .accessibilityElement(children: .combine).accessibilityIdentifier("shareStatus")
    }

    private func createButton(creating: Bool, wasOn: Bool) -> some View {
        Button { Task { await model.create() } } label: {
            if creating { HStack(spacing: Theme.Space.s) { ProgressView().tint(Theme.textSecondary); Text(tr("share.creating")) } }
            else { Text(wasOn ? tr("share.create_new") : tr("share.create")) }
        }
        .buttonStyle(PrimaryButtonStyle()).disabled(creating).accessibilityIdentifier("shareCreate")
    }

    private func linkActions(_ u: URL, busy: Bool) -> some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(u.absoluteString).font(.role(.subhead)).foregroundStyle(Theme.text).lineLimit(2).truncationMode(.middle).textSelection(.enabled)
                .padding(Theme.Space.m).frame(maxWidth: .infinity, minHeight: Theme.minTouch, alignment: .leading)
                .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.field, style: .continuous))
                .accessibilityLabel(tr("share.link_label")).accessibilityValue(u.absoluteString).accessibilityIdentifier("shareURL")
            ViewThatFits(in: .horizontal) {
                HStack(spacing: Theme.Space.s) { copyButton(u, busy); shareButton(u, busy) }
                VStack(spacing: Theme.Space.s) { copyButton(u, busy); shareButton(u, busy) }
            }
            Button { model.askTurnOff() } label: {
                if busy { HStack(spacing: Theme.Space.s) { ProgressView().tint(Theme.textSecondary); Text(tr("share.turning_off")) } } else { Text(tr("share.turn_off")) }
            }
            .buttonStyle(TextButtonStyle(tint: Theme.danger)).frame(maxWidth: .infinity, minHeight: Theme.minTouch).disabled(busy).accessibilityIdentifier("shareTurnOff")
        }
    }

    private func copyButton(_ u: URL, _ busy: Bool) -> some View {
        Button {
            UIPasteboard.general.string = u.absoluteString; copied = true; Haptics.play(.selection)
            AccessibilityNotification.Announcement(tr("share.copied")).post()
            Task { try? await Task.sleep(for: .seconds(2.5)); copied = false }
        } label: { Text(copied ? tr("share.copied") : tr("share.copy")) }
        .buttonStyle(TonalButtonStyle()).disabled(busy).accessibilityLabel(tr("share.copy_a11y")).accessibilityIdentifier("shareCopy")
    }

    private func shareButton(_ u: URL, _ busy: Bool) -> some View {
        ShareLink(item: u, subject: Text(title), message: Text(tr("share.notice")), preview: SharePreview(title)) { Text(tr("share.share_btn")).font(.role(.headline)).foregroundStyle(Theme.primary).frame(maxWidth: .infinity, minHeight: Theme.primaryHeight - 6).background(Theme.primaryContainer, in: Capsule()) }
            .disabled(busy).accessibilityLabel(tr("share.share_a11y")).accessibilityIdentifier("shareLinkSystem")
    }

    /// Not a trap: both answers are plain buttons of the same size, "Keep link on" first, and the sentence says what happens and that a new link can be made.
    private var confirm: some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(tr("share.confirm_title")).font(.role(.headline, weight: .bold)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
            Text(tr("share.confirm_body")).font(.role(.body)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            ViewThatFits(in: .horizontal) {
                HStack(spacing: Theme.Space.s) { keepButton; offButton }
                VStack(spacing: Theme.Space.s) { keepButton; offButton }
            }
        }
        .padding(Theme.Space.m).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .accessibilityElement(children: .contain).accessibilityIdentifier("shareConfirm")
    }
    private var keepButton: some View { Button(tr("share.keep_on")) { model.keepOn() }.buttonStyle(TonalButtonStyle()).accessibilityIdentifier("shareKeepOn") }
    private var offButton: some View {
        Button(tr("share.turn_off")) { Task { await model.confirmTurnOff() } }
            .buttonStyle(TonalButtonStyle()).tint(Theme.danger).foregroundStyle(Theme.danger).accessibilityIdentifier("shareConfirmOff")
    }

    // MARK: file and download

    @ViewBuilder private var filePanel: some View {
        if let playbackURL {
            ShareLink(item: SharedVideo(remoteURL: playbackURL, name: title, onShared: { Task { @MainActor in onFileShared() } }), preview: SharePreview(title)) {
                Text(tr("share.opt_file")).font(.role(.headline)).foregroundStyle(Theme.primary).frame(maxWidth: .infinity, minHeight: Theme.primaryHeight - 6).background(Theme.primaryContainer, in: Capsule())
            }
            .accessibilityIdentifier("shareFile")
        } else { Text(tr("share.err_notready")).font(.role(.body)).foregroundStyle(Theme.textSecondary) }
    }

    @ViewBuilder private var downloadPanel: some View {
        Button { onSave() } label: {
            if saveState == .saving { HStack(spacing: Theme.Space.s) { ProgressView().tint(Theme.textSecondary); Text(tr("detail.save")) } } else { Text(saveState == .saved ? tr("detail.saved") : tr("detail.save")) }
        }
        .buttonStyle(TonalButtonStyle()).disabled(playbackURL == nil || saveState == .saving).accessibilityIdentifier("shareDownload")
    }
}
