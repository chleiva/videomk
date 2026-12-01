import SwiftUI
import UIKit
import VideoMKCore

/// The question before the first upload with time or place data (R351, docs/R351_CODE_NOTES.md). The owner's question, one plain paragraph on what it is used for and what we do not do, two buttons
/// of equal weight ("Allow", "Not now"), the privacy page. Nothing is ticked, nothing is hidden, and swiping the sheet away is "Not now". The app works fully without it.
struct PhotoMetaSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openURL) private var openURL
    let finish: (Bool) -> Void
    private var consents: ConsentsModel { model.consents }
    private var working: Bool { consents.phase == .working }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                Text(tr("consent.photo.title")).font(.role(.title, weight: .bold)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader).accessibilityIdentifier("photoMetaTitle").padding(.top, Theme.Space.xl)
                VStack(alignment: .leading, spacing: Theme.Space.m) {
                    Text(tr("consent.photo.ask")).font(.role(.body, weight: .semibold)).accessibilityIdentifier("photoMetaAsk")
                    Text(tr("consent.photo.why")).accessibilityIdentifier("photoMetaWhy")
                    Text(tr("consent.photo.not")).accessibilityIdentifier("photoMetaNot")
                    Text(tr("consent.photo.works"))
                }
                .font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                if let url = URL(string: tr("legal.privacy_url")) {
                    Button { openURL(url) } label: { Text(tr("consent.privacy_link")).font(.role(.body, weight: .medium)).multilineTextAlignment(.leading) }
                        .buttonStyle(TextButtonStyle()).accessibilityAddTraits(.isLink).accessibilityIdentifier("photoMetaPrivacy")
                }
                if case .failed(let message) = consents.phase {
                    Label { Text(message).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "exclamationmark.circle") }
                        .font(.role(.subhead)).foregroundStyle(Theme.text).padding(14).frame(maxWidth: .infinity, alignment: .leading)
                        .background(Theme.warningContainer, in: RoundedRectangle(cornerRadius: Theme.Radii.card, style: .continuous)).accessibilityIdentifier("photoMetaError")
                }
            }
            .padding(.horizontal, Theme.gutter).padding(.bottom, Theme.Space.l)
            .frame(maxWidth: 640, alignment: .leading).frame(maxWidth: .infinity)
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            VStack(spacing: Theme.Space.s) {
                // two equal buttons: the same style, the same size (no pale "Not now" next to a bright "Allow")
                Button { Task { if await consents.setPhotoMeta(true) { Haptics.play(.selection); finish(true) } } } label: {
                    if working { HStack(spacing: Theme.Space.s) { ProgressView().tint(Theme.textSecondary); Text(tr("consent.working")) } } else { Text(tr("consent.photo.allow")) }
                }
                .buttonStyle(PrimaryButtonStyle()).disabled(working).accessibilityIdentifier("photoMetaAllow")
                Button { consents.declineFirstAsk(); finish(false) } label: { Text(tr("consent.not_now")) }
                    .buttonStyle(PrimaryButtonStyle()).disabled(working).accessibilityIdentifier("photoMetaNotNow")
            }
            .padding(.horizontal, Theme.gutter).padding(.vertical, Theme.Space.m).background(Theme.surface)
        }
        .presentationBackground(Theme.surface).presentationDragIndicator(.visible)
        .onChange(of: consents.phase) { _, phase in if case .failed(let m) = phase { AccessibilityNotification.Announcement(m).post() } }
        .onDisappear { consents.clearFailure() }
    }
}

/// Presents the sheet over whatever is on top (the Create screen is a full screen cover, Settings and the Add sheet are sheets). Swiping it away is "Not now".
@MainActor enum PhotoMetaPresenter {
    private final class Delegate: NSObject, UIAdaptivePresentationControllerDelegate {
        let onDismissed: () -> Void
        init(_ onDismissed: @escaping () -> Void) { self.onDismissed = onDismissed }
        func presentationControllerDidDismiss(_ presentationController: UIPresentationController) { onDismissed() }
    }
    private static var delegate: Delegate?

    static func present(model: AppModel, decided: @escaping (Bool) -> Void) {
        guard let top = topController() else { decided(false); return }
        var done = false
        let finish: (Bool) -> Void = { allowed in
            guard !done else { return }
            done = true; delegate = nil
            if !allowed { model.consents.declineFirstAsk() }
            decided(allowed)
        }
        let host = UIHostingController(rootView: AnyView(EmptyView()))
        host.rootView = AnyView(PhotoMetaSheet { allowed in host.dismiss(animated: true) { finish(allowed) } }.environment(model))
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
