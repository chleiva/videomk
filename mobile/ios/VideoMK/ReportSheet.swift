import SwiftUI
import UIKit
import VideoMKCore

/// "Report this video" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; App Review 1.2). One question (what is the problem, nothing chosen beforehand), an optional line of detail, Send pinned
/// above the keyboard, a calm thank-you that says a person reviews it within 2 working days. A failure keeps what was typed and offers Try again.
struct ReportSheet: View {
    @Environment(\.dismiss) private var dismiss
    @Environment(\.dynamicTypeSize) private var typeSize
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var composer: ReportComposer
    @FocusState private var focused: Bool

    init(composer: ReportComposer) { _composer = State(initialValue: composer) }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                SheetHeader(title: tr("report.title"), closeLabel: composer.phase == .sent ? tr("common.close") : tr("common.cancel"), closeID: "reportCancel") { dismiss() }
                if composer.phase == .sent { thanks } else { form }
            }
            .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.l)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollDismissesKeyboard(.interactively)
        .safeAreaInset(edge: .bottom, spacing: 0) { bottomBar }
        .sensoryFeedback(.success, trigger: composer.phase == .sent)
        .onChange(of: composer.phase) { _, phase in
            if case .failed(let e) = phase { AccessibilityNotification.Announcement(e.reportMessage).post() }
            if phase == .sent { AccessibilityNotification.Announcement(tr("report.thanks_title")).post() }
        }
        .presentationBackground(Theme.surface).presentationDragIndicator(.visible)
    }

    // MARK: form

    @ViewBuilder private var form: some View {
        Text(tr("report.intro")).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("reportIntro")
        VStack(alignment: .leading, spacing: 8) {
            Text(tr("report.why")).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityAddTraits(.isHeader)
            VStack(alignment: .leading, spacing: 8) {     // one under the other: four chips with these words never fit one row, and a column reads as a plain list
                ForEach(ReportReason.allCases, id: \.self) { chip($0) }
            }
            .accessibilityElement(children: .contain)
        }
        VStack(alignment: .leading, spacing: 6) {
            ZStack(alignment: .topLeading) {
                TextEditor(text: $composer.text)
                    .font(.role(.body)).foregroundStyle(Theme.text)
                    .scrollContentBackground(.hidden)
                    .focused($focused)
                    .frame(minHeight: 96)
                    .padding(.horizontal, 10).padding(.vertical, 8)
                    .disabled(composer.isSending)
                    .accessibilityLabel(tr("report.field_label"))
                    .accessibilityIdentifier("reportField")
                if composer.text.isEmpty {
                    Text(tr("report.placeholder")).font(.role(.body)).foregroundStyle(Theme.textTertiary)
                        .padding(.horizontal, 15).padding(.vertical, 16).allowsHitTesting(false).accessibilityHidden(true)
                }
            }
            .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
            HStack {
                Spacer(minLength: 8)
                Text(tr("feedback.counter", composer.count, ReportRules.maxLength)).font(.role(.footnote)).monospacedDigit()
                    .foregroundStyle(composer.count >= ReportRules.maxLength - 100 ? Theme.warning : Theme.textSecondary)
                    .accessibilityLabel(tr("feedback.counter_a11y", composer.count, ReportRules.maxLength))
            }
        }
        if case .failed(let e) = composer.phase {
            Label { Text(e.reportMessage).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "exclamationmark.circle") }
                .font(.role(.subhead)).foregroundStyle(Theme.text)
                .padding(14).frame(maxWidth: .infinity, alignment: .leading)
                .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
                .accessibilityIdentifier("reportError")
        }
    }

    private func label(_ r: ReportReason) -> String {
        switch r { case .harmful: tr("report.reason.harmful"); case .misleading: tr("report.reason.misleading"); case .privacy: tr("report.reason.privacy"); case .other: tr("report.reason.other") }
    }

    private func chip(_ r: ReportReason) -> some View {
        ChoiceChip(title: label(r), selected: composer.reason == r, fullWidth: true, identifier: "reportReason_\(r.rawValue)") { composer.choose(r); Haptics.play(.selection) }
            .disabled(composer.isSending)
    }

    // MARK: thanks

    private var thanks: some View {
        VStack(spacing: 14) {
            Image(systemName: "checkmark.circle.fill").font(.vmk(56)).foregroundStyle(Theme.success).accessibilityHidden(true)
                .transition(reduceMotion ? .opacity : .scale.combined(with: .opacity))
            Text(tr("report.thanks_title")).font(.role(.title, weight: .bold)).foregroundStyle(Theme.text).accessibilityAddTraits(.isHeader)
            Text(tr("report.thanks_body")).font(.role(.body)).foregroundStyle(Theme.textSecondary).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity).padding(.top, 40)
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("reportThanks")
    }

    // MARK: bottom

    private var bottomBar: some View {
        Group {
            if composer.phase == .sent {
                Button(tr("common.done")) { dismiss() }.buttonStyle(PrimaryButtonStyle()).accessibilityIdentifier("reportDone")
            } else {
                VStack(spacing: 6) {
                    Button { Task { await composer.send() } } label: {
                        if composer.isSending { HStack(spacing: Theme.Space.s) { ProgressView().tint(Theme.textSecondary); Text(tr("feedback.sending")) } }
                        else { Text(retry ? tr("common.try_again") : tr("report.send")).multilineTextAlignment(.center) }
                    }
                    .buttonStyle(PrimaryButtonStyle()).disabled(!composer.canSend).accessibilityIdentifier("reportSend")
                    if composer.reason == nil { Text(tr("report.pick_hint")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).multilineTextAlignment(.center) }
                }
            }
        }
        .padding(.horizontal, Theme.gutter).padding(.vertical, Theme.Space.m)
        .background(Theme.surface)
    }

    private var retry: Bool { if case .failed = composer.phase { true } else { false } }
}
