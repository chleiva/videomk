import StoreKit
import UIKit
import VideoMKCore

/// StoreKit 2 behind `StoreGateway` (R282, docs/PAYMENTS_SLICE3_2026-11-30.md). The only file of the app that imports StoreKit, and it holds no purchase rules: those are `PlansController` in VideoMKCore.
/// Nothing in here runs unless the server said `purchases.apple` is on (AppModel makes this object only then): with it off the app asks StoreKit for nothing.
/// Names were checked against the iOS 26.5 StoreKit swiftinterface: `Product.products(for:)`, `Product.purchase(confirmIn:options:)` (iOS 17, the scene variant), `Product.PurchaseOption.appAccountToken`,
/// `Transaction.updates`, `.unfinished`, `.currentEntitlements`, `AppStore.sync()`, `AppStore.showManageSubscriptions(in:)`, `Transaction.beginRefundRequest(for:in:)`.
final class StoreKitGateway: StoreGateway, @unchecked Sendable {
    private let lock = NSLock()
    private var products: [String: Product] = [:]
    private var open: [UInt64: Transaction] = [:]      // the live Transaction objects, to call finish() on after our server accepted them

    var canMakePayments: Bool { AppStore.canMakePayments }

    // MARK: transactions

    private func remember(_ result: VerificationResult<Transaction>) -> StoreTransaction? {
        guard case .verified(let t) = result else { return nil }      // unverified: nothing is granted, nothing is sent, nothing is finished
        lock.withLock { open[t.id] = t }
        return StoreTransaction(id: t.id, originalID: t.originalID, productID: t.productID, jws: result.jwsRepresentation)
    }

    func updates() -> AsyncStream<StoreTransaction> {
        AsyncStream { continuation in
            let task = Task.detached { [self] in
                for await result in Transaction.unfinished { if let t = remember(result) { continuation.yield(t) } }      // left over from an earlier run
                for await result in Transaction.updates { if let t = remember(result) { continuation.yield(t) } }        // Ask to Buy approved, other devices, renewals
                continuation.finish()
            }
            continuation.onTermination = { _ in task.cancel() }
        }
    }

    func currentEntitlements() async -> [StoreTransaction] {
        var out: [StoreTransaction] = []
        for await result in Transaction.currentEntitlements { if let t = remember(result) { out.append(t) } }
        return out
    }

    func finish(_ t: StoreTransaction) async {
        let live = lock.withLock { open.removeValue(forKey: t.id) }
        if let live { await live.finish(); return }
        for await result in Transaction.unfinished {      // not seen in this process: find it in the store's own queue
            if case .verified(let u) = result, u.id == t.id { await u.finish(); return }
        }
    }

    // MARK: products and purchase

    func products() async -> [StoreProduct]? {
        do {
            let list = try await Product.products(for: PaySkus.allIDs)
            lock.withLock { products = Dictionary(uniqueKeysWithValues: list.map { ($0.id, $0) }) }
            return list.compactMap { p -> StoreProduct? in
                guard p.type == .autoRenewable, let sub = p.subscription else { return nil }
                let unit: StoreProduct.PeriodUnit
                switch sub.subscriptionPeriod.unit {
                case .day: unit = .day
                case .week: unit = .week
                case .month: unit = .month
                case .year: unit = .year
                @unknown default: return nil
                }
                let style = p.priceFormatStyle      // the store's own currency and locale
                return StoreProduct(id: p.id, displayPrice: p.displayPrice, price: p.price, currencyCode: style.currencyCode, periodUnit: unit, periodCount: sub.subscriptionPeriod.value, formatPerMonth: { style.format($0) })
            }
        } catch { return nil }
    }

    @MainActor func purchase(_ product: StoreProduct, accountToken: UUID) async -> StorePurchaseResult {
        guard let p = lock.withLock({ products[product.id] }), let scene = Self.scene() else { return .failed(unverified: false) }
        do {
            switch try await p.purchase(confirmIn: scene, options: [.appAccountToken(accountToken)]) {
            case .success(let result):
                guard let t = remember(result) else { return .failed(unverified: true) }
                return .success(t)
            case .pending: return .pending
            case .userCancelled: return .cancelled
            @unknown default: return .failed(unverified: false)
            }
        } catch StoreKitError.userCancelled { return .cancelled }
        catch { return .failed(unverified: false) }
    }

    // MARK: restore, manage, refund (always from a tap)

    func sync() async -> StoreSyncResult {
        do { try await AppStore.sync(); return .ok }
        catch StoreKitError.userCancelled { return .cancelled }
        catch { return .failed }
    }

    @MainActor func showManageSubscriptions() async {
        guard let scene = Self.scene() else { return }
        try? await AppStore.showManageSubscriptions(in: scene)
    }

    @MainActor func requestRefund(transactionID: UInt64) async -> StoreRefundResult {
        guard let scene = Self.scene() else { return .failed }
        do {
            switch try await Transaction.beginRefundRequest(for: transactionID, in: scene) {
            case .success: return .sent
            case .userCancelled: return .cancelled
            @unknown default: return .failed
            }
        } catch { return .failed }
    }

    @MainActor private static func scene() -> UIWindowScene? {
        let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
        return scenes.first { $0.activationState == .foregroundActive } ?? scenes.first
    }
}
