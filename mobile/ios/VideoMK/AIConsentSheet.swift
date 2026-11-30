import SwiftUI
import UIKit
import VideoMKCore

/// "Your content and AI" (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md; App Review 5.1.2(i)). Four plain lines (what is sent, to whom, for what, what we promise), the privacy policy,
/// "Agree and continue" and "Not now". Nothing is ticked beforehand and nothing is hidden: Not now is as easy to reach as Agree, and sends nothing.
/// `.ask` is the sheet that opens at the first action that would send content; `.settings` is the same text with the status and "Withdraw permission".
struct AIConsentSheet: View {
    enum Mode { case ask, settings }
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    @Environment(\.dynamicTypeSize) private var typeSize
    let mode: Mode
    /// `.ask`: true when the person agreed, false for Not now. `.settings`: closes the sheet (the value is ignored).
    let finish: (Bool) -> Void
    @State private var confirmWithdraw = false

    private var consent: AIConsentModel { model.aiConsent }
    private var working: Bool { consent.phase == .working }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                if mode == .settings {
                    SheetHeader(title: tr("consent.settings.title"), closeLabel: tr("common.done"), closeID: "consentDone") { finish(false) }
                } else {
                    Text(tr("consent.title")).font(.role(.title, weight: .bold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                        .accessibilityAddTraits(.isHeader).accessibilityIdentifier("consentTitle").padding(.top, Theme.Space.xl)
                }
                if mode == .settings { status }
                lines
                if case .failed(let message) = consent.phase { failure(message) }
            }
            .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.l)
            .frame(maxWidth: 640, alignment: .leading).frame(maxWidth: .infinity)
        }
        .safeAreaInset(edge: .bottom, spacing: 0) { bottomBar }
        .presentationBackground(Theme.surface).presentationDragIndicator(.visible)
        .confirmationDialog(tr("consent.withdraw.title"), isPresented: $confirmWithdraw, titleVisibility: .visible) {
            Button(tr("consent.withdraw"), role: .destructive) { Task { _ = await consent.withdraw(); Haptics.play(.selection); AccessibilityNotification.Announcement(tr("consent.settings.off")).post() } }
            Button(tr("common.cancel"), role: .cancel) {}
        } message: { Text(tr("consent.withdraw.message")) }
        .onChange(of: consent.phase) { _, phase in if case .failed(let m) = phase { AccessibilityNotification.Announcement(m).post() } }
        .onDisappear { consent.clearFailure() }
        .task { if mode == .settings { await model.refreshAIConsent() } }
    }

    // MARK: the four lines

    @ViewBuilder private var lines: some View {
        VStack(alignment: .leading, spacing: Theme.Space.m) {
            Text(tr("consent.what")).accessibilityIdentifier("consentWhat")
            Text(tr("consent.who", names)).accessibilityIdentifier("consentWho")
            DisclosureGroup {
                VStack(alignment: .leading, spacing: Theme.Space.m) {
                    ForEach(consent.providers, id: \.id) { p in
                        VStack(alignment: .leading, spacing: 2) {
                            Text(verbatim: p.name).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.text)
                            Text(verbatim: p.what).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                        }
                        .accessibilityElement(children: .combine)
                    }
                }
                .padding(.top, Theme.Space.s)
            } label: { Text(tr("consent.who_details")).font(.role(.subhead, weight: .semibold)).foregroundStyle(Theme.primary) }
                .tint(Theme.primary).accessibilityIdentifier("consentDetails")
            Text(tr("consent.why")).accessibilityIdentifier("consentWhy")
            Text(tr("consent.control")).accessibilityIdentifier("consentControl")
        }
        .font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
        if let url = privacyURL {
            Button { openURL(url) } label: { Text(tr("consent.privacy_link")).font(.role(.body, weight: .medium)).multilineTextAlignment(.leading) }
                .buttonStyle(TextButtonStyle()).accessibilityAddTraits(.isLink).accessibilityIdentifier("consentPrivacy")
        }
    }

    private var names: String {
        let f = ListFormatter(); f.locale = Localization.shared.locale
        return f.string(from: consent.providers.map(\.name)) ?? consent.providers.map(\.name).joined(separator: ", ")
    }

    private var privacyURL: URL? { URL(string: consent.privacyURL ?? tr("legal.privacy_url")) }

    // MARK: Settings status

    private var status: some View {
        let on = consent.isGranted
        return HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
            Image(systemName: on ? "checkmark.circle.fill" : "circle.dashed").foregroundStyle(on ? Theme.success : Theme.textSecondary).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(tr(on ? "consent.settings.on" : "consent.settings.off")).font(.role(.headline)).foregroundStyle(Theme.text)
                Text(on ? (consent.agreedLine ?? "") : tr("consent.settings.not_agreed")).font(.role(.subhead)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                    .opacity(on && consent.agreedLine == nil ? 0 : 1)
            }
        }
        .padding(Theme.Space.l).frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceRaised, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
        .accessibilityElement(children: .combine).accessibilityIdentifier("consentStatus")
    }

    private func failure(_ message: String) -> some View {
        Label { Text(message).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "exclamationmark.circle") }
            .font(.role(.subhead)).foregroundStyle(Theme.text)
            .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous))
            .accessibilityIdentifier("consentError")
    }

    // MARK: the buttons

    private var bottomBar: some View {
        VStack(spacing: Theme.Space.s) {
            switch mode {
            case .ask:
                Button { Task { if await consent.agree() { Haptics.play(.selection); finish(true) } } } label: { agreeLabel(tr("consent.agree")) }
                    .buttonStyle(PrimaryButtonStyle()).disabled(working).accessibilityIdentifier("consentAgree")
                Button { finish(false) } label: { Text(tr("consent.not_now")).frame(maxWidth: .infinity) }
                    .buttonStyle(TextButtonStyle()).disabled(working).accessibilityIdentifier("consentNotNow")
            case .settings:
                if consent.isGranted {
                    Button { confirmWithdraw = true } label: { Text(tr("consent.withdraw")).frame(maxWidth: .infinity) }
                        .buttonStyle(TextButtonStyle(tint: Theme.danger)).disabled(working).accessibilityIdentifier("consentWithdraw")
                } else {
                    Button { Task { if await consent.agree() { Haptics.play(.selection) } } } label: { agreeLabel(tr("consent.agree_settings")) }
                        .buttonStyle(PrimaryButtonStyle()).disabled(working).accessibilityIdentifier("consentAgree")
                }
            }
        }
        .padding(.horizontal, Theme.gutter).padding(.vertical, Theme.Space.m)
        .background(Theme.surface)
    }

    @ViewBuilder private func agreeLabel(_ title: String) -> some View {
        if working { HStack(spacing: Theme.Space.s) { ProgressView().tint(Theme.textSecondary); Text(tr("consent.working")) } } else { Text(title) }
    }
}

/// Presents the consent sheet over whatever is on top (the Create screen is a full screen cover, Settings and the Add sheet are sheets): from UIKit, so there is exactly one sheet
/// whichever screen asked. Swiping it away is "Not now".
@MainActor enum AIConsentPresenter {
    private final class Delegate: NSObject, UIAdaptivePresentationControllerDelegate {
        let onDismissed: () -> Void
        init(_ onDismissed: @escaping () -> Void) { self.onDismissed = onDismissed }
        func presentationControllerDidDismiss(_ presentationController: UIPresentationController) { onDismissed() }
    }
    private static var delegate: Delegate?

    static func present(model: AppModel, decided: @escaping (Bool) -> Void) {
        guard let top = topController() else { decided(false); return }
        var done = false
        let finish: (Bool) -> Void = { agreed in
            guard !done else { return }
            done = true; delegate = nil
            decided(agreed)
        }
        let host = UIHostingController(rootView: AnyView(EmptyView()))
        host.rootView = AnyView(AIConsentSheet(mode: .ask) { agreed in
            host.dismiss(animated: true) { finish(agreed) }
        }.environment(model))
        host.modalPresentationStyle = .pageSheet
        if let sheet = host.sheetPresentationController { sheet.detents = [.large()]; sheet.prefersGrabberVisible = true }
        let d = Delegate { finish(false) }
        delegate = d
        host.presentationController?.delegate = d
        top.present(host, animated: true)
    }

    private static func topController() -> UIViewController? {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        guard let window = scenes.first(where: { $0.activationState == .foregroundActive })?.windows.first(where: \.isKeyWindow) ?? scenes.first?.windows.first else { return nil }
        var vc = window.rootViewController
        while let next = vc?.presentedViewController, !next.isBeingDismissed { vc = next }
        return vc
    }
}
