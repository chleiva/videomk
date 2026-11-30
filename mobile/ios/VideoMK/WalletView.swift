import SwiftUI
import VideoMKCore

/// Credits: the balance, when the next free ones arrive, and (only when there is something to list) where the credits came from.
/// There is nothing to buy yet, so the sheet answers "when do I get more?" in one line instead of offering a dead end.
struct WalletView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var showPlans = false

    var body: some View {
        FittedSheet {
            VStack(alignment: .leading, spacing: Theme.Space.l) {
                SheetHeader(title: tr("wallet.title"), closeID: "walletClose") { dismiss() }
                if let w = model.wallet {
                    WalletHero(balance: w.balance, unlimited: w.unlimited)
                    if !w.unlimited, let next = Self.nextLine(w) {
                        Label { Text(next).font(.role(.headline)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true) } icon: { Image(systemName: "gift").font(.role(.headline)).foregroundStyle(Theme.primary) }
                            .accessibilityIdentifier("walletNextFree")
                    }
                    if !w.buckets.isEmpty {
                        VStack(spacing: 0) {
                            ForEach(Array(w.buckets.enumerated()), id: \.offset) { i, b in
                                if i > 0 { Divider().overlay(Theme.outline) }
                                bucketRow(b)
                            }
                        }
                    }
                    Text(Self.rules(fourKMultiplier: model.createModel.caps.fourKMultiplier, pricing: model.createModel.caps.pricing)).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("walletInfo")
                    if PlansEntry.visible(model.createModel.caps.purchases), model.plans != nil, !w.unlimited {      // R282: only when the server says Apple purchases are on
                        Button { showPlans = true } label: {
                            HStack(spacing: Theme.Space.m) {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(tr("pay.entry_title")).font(.role(.headline)).foregroundStyle(Theme.text)
                                    Text(tr("pay.entry_sub")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
                                }
                                Spacer(minLength: Theme.Space.s)
                                Image(systemName: "chevron.right").font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary).accessibilityHidden(true)
                            }
                            .padding(.vertical, Theme.Space.m).frame(minHeight: Theme.minTouch).contentShape(Rectangle())
                        }
                        .buttonStyle(.plain).accessibilityElement(children: .combine).accessibilityAddTraits(.isButton).accessibilityIdentifier("walletPlans")
                    }
                } else {
                    LiveSpinner().frame(maxWidth: .infinity).padding(.vertical, Theme.Space.xxxl)
                }
            }
        }
        .task { await model.refreshWallet() }
        .sheet(isPresented: $showPlans) { PlansSheet() }
    }

    /// "1 minute costs 1 credit." and, only when the server offers 4K, "4K costs 3x." (the server's multiplier, never a number kept here).
    /// R252: the words follow the server's `pricing` (never "1 credit per minute" written into the app once the ledger is x10 or v2): today's sentence, the same with the credit scale, or one sentence for v2.
    static func rules(fourKMultiplier n: Int?, pricing: PricingCaps? = nil) -> String {
        let base: String
        switch QuoteRules.explainer(pricing) {
        case .standard: base = tr("wallet.rules_short")
        case .scaled(let scale): base = tr("cx.cost.scaled", scale)
        case .perAttachment: return tr("cx.cost.v2")
        }
        guard let n else { return base }
        return base + " " + tr("wallet.rules_4k", n)
    }

    /// "1 free credit tomorrow" (the server's `next_free_credit_at` and `next_free_credits`, said in the phone's own day). Hidden when the server
    /// says no free credits are coming; then, with nothing left, one honest line instead of a dead end.
    static func nextLine(_ w: WalletInfo) -> String? {
        guard let next = w.nextFree else { return w.balance > 0 ? nil : tr("wallet.none") }
        if let at = next.at { return tr("wallet.next_free_n", next.credits, Localization.shared.nextFree(at)) }
        return tr("wallet.daily_short", next.credits)
    }

    private func bucketRow(_ b: WalletBucket) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
            VStack(alignment: .leading, spacing: 2) {
                Text(Self.title(b.kind)).font(.role(.body)).foregroundStyle(Theme.text)
                if let d = Self.expiry(b) { Text(d).font(.role(.footnote)).foregroundStyle(Theme.textSecondary) }
            }
            Spacer(minLength: Theme.Space.s)
            Text(Localization.shared.number(b.remaining)).font(.role(.headline).monospacedDigit()).foregroundStyle(Theme.text)
        }
        .padding(.vertical, Theme.Space.m).frame(minHeight: Theme.minTouch).accessibilityElement(children: .combine)
    }

    static func title(_ k: WalletBucket.Kind) -> String {
        switch k {
        case .daily: tr("wallet.bucket.daily")
        case .signup: tr("wallet.bucket.signup")
        case .paid: tr("wallet.bucket.paid")
        case .refund: tr("wallet.bucket.refund")
        case .other: tr("wallet.bucket.other")
        }
    }

    static func expiry(_ b: WalletBucket) -> String? {
        guard let d = b.expiresAt else { return tr("wallet.never_expire") }
        if b.kind == .daily { return tr("wallet.expire_tonight") }
        return tr("wallet.expire_on", Localization.shared.abbreviatedDate(d))
    }
}
