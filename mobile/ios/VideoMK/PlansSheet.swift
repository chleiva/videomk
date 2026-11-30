import SwiftUI
import VideoMKCore

/// The plans screen of Apple in-app purchase (R281, design 4.1 and 4.2, docs/PAYMENTS_SLICE3_2026-11-30.md). A sheet from the Credits sheet, drawn only when the server says Apple purchases are on.
/// Free is shown as the current state, never as a purchase. Monthly or Yearly; Pro and Max with the store's own price (the full price charged is the large one; a yearly plan's month is small and quiet);
/// one primary button; then Apple's required subscription disclosure (title, length, price, what each period includes, auto-renewal, how to cancel); Restore purchases; Manage subscription (Apple's own
/// sheet); Terms of Use and Privacy Policy. No timers, no urgency, no pre-ticked upsell, a close button that is always there. Every state has words and a way on. Nothing here names another way to pay.
struct PlansSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        FittedSheet {
            SheetHeader(title: tr("pay.title"), closeID: "plansClose") { dismiss() }
        } content: {
            if let plans = model.plans { PlansContent(plans: plans) } else { Text(tr("pay.unavailable")).font(.role(.body)).foregroundStyle(Theme.text).accessibilityIdentifier("plansUnavailable") }
        }
    }
}

private struct PlansContent: View {
    let plans: PlansController
    @Environment(\.openURL) private var openURL
    private var s: PlansUIState { plans.state }

    var body: some View {
        VStack(alignment: .leading, spacing: Theme.Space.l) {
            message
            switch s.phase {
            case .loading:
                LiveSpinner().frame(maxWidth: .infinity, minHeight: 120).accessibilityLabel(tr("pay.loading"))
            case .unavailable, .off:
                note(tr("pay.unavailable"), "plansUnavailable")
            case .pricesFailed:
                note(tr("pay.prices_failed"), "plansPricesFailed")
                Button(tr("pay.try_again")) { Task { await plans.load() } }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("plansRetry")
            case .elsewhere:
                note(tr("pay.elsewhere"), "plansElsewhere")
            case .ready:
                ready
            }
            footer
        }
        .task { await plans.load() }
        .onChange(of: s.flow) { _, f in if let text = PlansText.message(f) { AccessibilityNotification.Announcement(text).post() } }      // a screen reader hears the state change
    }

    private func note(_ text: String, _ id: String) -> some View {
        Text(text).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier(id)
    }

    /// The one line about what is happening: never colour alone, never a dead end.
    @ViewBuilder private var message: some View {
        if let text = PlansText.message(s.flow) {
            VStack(alignment: .leading, spacing: Theme.Space.xs) {
                HStack(alignment: .firstTextBaseline, spacing: Theme.Space.s) {
                    if s.flow == .verifying { LiveSpinner(size: 16).accessibilityHidden(true) }
                    Text(text).font(.role(.body)).foregroundStyle(Theme.text).fixedSize(horizontal: false, vertical: true)
                }
                if case .failed(let code) = s.flow, code != "belongs_to_another_account" {
                    Button(tr("pay.try_again")) { Task { await plans.restore() } }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("plansMessageRetry")
                }
                switch s.flow {
                case .done, .nothingFound, .refundSent, .downgradeScheduled, .failed(code: "belongs_to_another_account"):
                    Button(tr("pay.dismiss")) { plans.dismissMessage() }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("plansMessageDismiss")
                default: EmptyView()
                }
            }
            .accessibilityElement(children: .contain).accessibilityIdentifier("plansMessage")
        }
    }

    @ViewBuilder private var ready: some View {
        Picker("", selection: Binding(get: { s.interval }, set: { plans.selectInterval($0) })) {
            Text(tr("pay.interval_monthly")).tag(PayInterval.monthly)
            Text(tr("pay.interval_yearly")).tag(PayInterval.yearly)
        }
        .pickerStyle(.segmented).accessibilityIdentifier("plansInterval")
        VStack(spacing: 0) {
            freeRow
            ForEach(PayPlan.allCases, id: \.self) { p in
                Divider().overlay(Theme.outline)
                if let product = s.product(p) { planRow(p, product) }
            }
        }
        Text(tr("pay.includes")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true).accessibilityIdentifier("plansIncludes")
        buyButton
        if let product = s.selectedProduct { disclosure(product) }
        actions
    }

    /// Free is the current state, never something to buy.
    private var freeRow: some View {
        HStack(alignment: .firstTextBaseline, spacing: Theme.Space.m) {
            VStack(alignment: .leading, spacing: 2) {
                Text(tr("pay.plan_free")).font(.role(.headline)).foregroundStyle(Theme.text)
                Text(tr("pay.free_includes")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary)
            }
            Spacer(minLength: Theme.Space.s)
            if s.current == nil { Text(tr("pay.your_plan")).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.textSecondary) }
        }
        .padding(.vertical, Theme.Space.m).frame(minHeight: 64).accessibilityElement(children: .combine).accessibilityIdentifier("planFree")
    }

    /// One selectable plan row: the name, the store's full price (large), and for a yearly plan the month in small quiet text.
    private func planRow(_ p: PayPlan, _ product: StoreProduct) -> some View {
        let on = s.selected == p
        let full = PlansText.fullPrice(product), month = PlansText.perMonth(product)
        let spoken = tr("pay.a11y_row", PlansText.planName(p), [full, month].compactMap { $0 }.joined(separator: ", "))
        return Button { plans.selectPlan(p) } label: {
            HStack(alignment: .center, spacing: Theme.Space.m) {
                Image(systemName: on ? "largecircle.fill.circle" : "circle").font(.role(.title)).foregroundStyle(on ? Theme.primary : Theme.textSecondary).accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(PlansText.planName(p)).font(.role(.headline)).foregroundStyle(Theme.text)
                    if s.current?.plan == p { Text(tr("pay.your_plan")).font(.role(.footnote)).foregroundStyle(Theme.textSecondary) }
                }
                Spacer(minLength: Theme.Space.s)
                VStack(alignment: .trailing, spacing: 2) {
                    Text(full).font(.role(.headline)).foregroundStyle(Theme.text)
                    if let month { Text(month).font(.role(.footnote)).foregroundStyle(Theme.textSecondary) }
                }
            }
            .padding(.vertical, Theme.Space.m).frame(minHeight: 64).contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(spoken + (on ? ", " + tr("pay.a11y_selected") : ""))
        .accessibilityAddTraits(on ? [.isButton, .isSelected] : .isButton)
        .accessibilityIdentifier("plan_" + p.rawValue)
    }

    private var buyButton: some View {
        let name = PlansText.planName(s.selected)
        let title = s.isCurrentSelection ? tr("pay.button_current") : (s.current != nil ? tr("pay.button_change", name) : tr("pay.button_choose", name))
        return PrimaryButton(title: title, identifier: "plansBuy") { Task { await plans.buy() } }.disabled(!s.canBuy)
    }

    /// Apple's required block, in plain words, under the button and before the purchase: the title and length of the subscription, the price charged for each period (the store's own string), what each period
    /// includes, that it renews until cancelled, how payment is charged and how to cancel.
    private func disclosure(_ product: StoreProduct) -> some View {
        VStack(alignment: .leading, spacing: Theme.Space.s) {
            Text(PlansText.title(product)).font(.role(.footnote, weight: .semibold)).foregroundStyle(Theme.text)
            ForEach(Array(PlansText.disclosure(product).dropFirst().enumerated()), id: \.offset) { _, line in
                Text(line).font(.role(.footnote)).foregroundStyle(Theme.textSecondary).fixedSize(horizontal: false, vertical: true)
            }
        }
        .accessibilityElement(children: .combine).accessibilityIdentifier("plansDisclosure")
    }

    private var actions: some View {
        VStack(alignment: .leading, spacing: 0) {
            Button(tr("pay.restore")) { Task { await plans.restore() } }.buttonStyle(TextButtonStyle()).disabled(s.busy).accessibilityIdentifier("plansRestore")
            if s.current != nil {
                Button(tr("pay.manage")) { Task { await plans.showManage() } }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("plansManage")
                Button(tr("pay.refund")) { Task { await plans.requestRefund() } }.buttonStyle(TextButtonStyle()).disabled(s.busy).accessibilityIdentifier("plansRefund")
            }
        }
    }

    private var footer: some View {
        HStack(spacing: Theme.Space.xl) {
            Button(tr("pay.terms")) { if let u = URL(string: tr("legal.terms_url")) { openURL(u) } }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("plansTerms")
            Button(tr("pay.privacy")) { if let u = URL(string: tr("legal.privacy_url")) { openURL(u) } }.buttonStyle(TextButtonStyle()).accessibilityIdentifier("plansPrivacy")
        }
    }
}
